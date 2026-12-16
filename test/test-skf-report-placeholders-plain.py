"""Report placeholders write no em dash (14.1, D7).

The project writes no em dash in anything a user reads, and the reports and
skill bodies SKF generates are read by users. Templates once spelled the
dash in words, `{tool_name, or an em dash}` or `{an em dash}` between two
fields, which the em-dash lint could not see. Each now says `none` (a
props table's Default cell stays empty, which Test Skill reads as no
default, where `none` could read as Python's None), or joins its fields
with a colon or a new sentence, and the prose that named
the template's dash names its `none`. The context snippet's IMPORTANT line
is not a placeholder of this kind: changing it rewrites every managed
section, which 15.0 does.
"""

from __future__ import annotations

import pathlib
import re

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
SKILLS = REPO_ROOT / "skills"
PLACEHOLDER = re.compile(r"\{[^{}]*\ban em dash\}")
DASH_NAME = re.compile(r"no-fire dash|the dash the `Triggering tool`")


def _text_files():
    for path in sorted(SKILLS.rglob("*")):
        if path.is_file() and path.suffix in {".md", ".yaml", ".yml", ".toml", ".json", ".txt", ".py"}:
            yield path


def test_no_template_asks_for_an_em_dash():
    found = [f"{path.relative_to(REPO_ROOT)}:{number}"
             for path in _text_files()
             for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
             if PLACEHOLDER.search(line) or DASH_NAME.search(line)]
    assert found == []


def _read(*parts: str) -> str:
    return SKILLS.joinpath(*parts).read_text(encoding="utf-8")


def test_each_former_placeholder_has_its_plain_form():
    sections = _read("bmod-skf", "scripts", "shared", "references", "skill-sections.md")
    assert "- Triggering tool: {tool_name, or none}" in sections
    assert "- Notes: {one-sentence detail, or none}" in sections
    assert "as the no-fire `none` the template above shows" in sections
    assert "all hold the template's no-fire `none`" in _read("bmod-skf", "scripts", "shared", "references",
                                                            "description-guard-protocol.md")
    write = _read("skf-update-skill", "references", "write.md")
    assert write.count("- Notes: {one-sentence detail, or none}") == 2
    assert "- Triggers fired: {list, or none}" in write
    assert "each of the other three fields is the `none` the `Triggering tool` and `Notes` placeholders offer" in \
        _read("skf-update-skill", "references", "verify-publish.md")
    library = _read("skf-create-skill", "references", "assembly-component-library.md")
    assert "| {prop} | {type} | {default, or empty} | {yes/no} |" in library
    assert "| {prop} | {type} | {default} | {JSDoc description, or none} |" in library
    reference_app = _read("skf-create-skill", "references", "assembly-reference-app.md")
    assert "1. **{Step name}:** {one-line description}" in reference_app
    assert "2. **{Step name}:** {one-line description}" in reference_app
    whole = _read("skf-create-skill", "references", "assembly-whole-language.md")
    assert "no Language-Guide prose was retained: assembled as a standard library skill." in whole
    assert "toolchain. Most consumers want the Language Guide above, not these." in whole
    assert ('- Workspace: {tessl_workspace, or "none"} · tessl {tessl_version, or "unknown"} · '
            'Run: {tessl_run_id, or "none"}') in _read("skf-create-skill", "references", "tessl-review-collect.md")
    # Create Skill now names a refused restore in Update Skill's words.
    refused = "`Notes: guard refused: empty captured snapshot (empty-capture)`"
    assert refused in _read("skf-create-skill", "references", "validate.md")
    assert refused.rstrip("`").replace("`Notes", "Notes") in _read("skf-update-skill", "references",
                                                                   "verify-publish.md")
    assert "| {skill_names, or none} |" in _read("skf-verify-stack", "references", "requirements.md")
