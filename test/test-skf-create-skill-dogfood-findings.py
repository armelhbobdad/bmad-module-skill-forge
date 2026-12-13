#!/usr/bin/env python3
"""Create Skill findings from SKF's own 13.0.0 dogfood run, pinned in the step prose.

- ccc-discover.md §3 builds the discovery query from the brief's `scope` object
  (`scope.type` and the `scope.include` patterns), never from the object itself,
  and its worked example renders as the rule says.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
CS = REPO / "skills" / "skf-create-skill"
REFS = CS / "references"
BRIEF_SCHEMA = REPO / "skills" / "bmod-skf" / "scripts" / "schemas" / "skill-brief.v1.json"

GLOB_CHARS = set("*?[{")


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _slice(text: str, start: str, end: str) -> str:
    head = text.index(start)
    return text[head:text.index(end, head + len(start))]


def _scope_words(scope: dict) -> str:
    """ccc-discover.md §3's `{scope_words}`, as its Where list defines it."""
    terms: list[str] = []
    for pattern in scope["include"]:
        plain = [part for part in pattern.split("/") if part and not GLOB_CHARS & set(part)]
        if not plain:
            continue
        term = plain[-1].rsplit(".", 1)[0] if "." in plain[-1] else plain[-1]
        if term not in terms:
            terms.append(term)
    return " ".join([scope["type"].replace("-", " "), *terms])


def test_the_discovery_query_reads_the_scope_object():
    section = _slice(_read(REFS / "ccc-discover.md"), "### 3. Construct Semantic Query", "### 4.")
    assert "{brief.scope}" not in section
    assert "trim `brief.scope`" not in section
    assert '**Primary query:** `"{brief.name} {scope_words}"`' in section
    assert "`{scope_words}` is `scope.type` with its hyphens as spaces" in section
    assert "one term for each `scope.include` pattern, in brief order, each term once" in section
    assert "drop include terms from the end until the query fits" in section
    assert "If `{scope_words}` is under 10 characters, append terms from `brief.description`" in section
    # The schema the rule reads: scope is an object whose type is an enum and include a list.
    scope = json.loads(_read(BRIEF_SCHEMA))["properties"]["scope"]
    assert scope["type"] == "object"
    assert {"type", "include"} <= set(scope["required"])
    assert "full-library" in scope["properties"]["type"]["enum"]


def test_the_worked_example_renders_as_the_rule_says():
    section = _slice(_read(REFS / "ccc-discover.md"), "### 3. Construct Semantic Query", "### 4.")
    match = re.search(r"a brief with `name: (\S+)`, `scope\.type: (\S+)` and `scope\.include: (\[.*?\])` "
                      r'gives the query `"(.*?)"`', section)
    assert match, section
    name, scope_type, include, query = match.groups()
    rendered = f"{name} {_scope_words({'type': scope_type, 'include': yaml.safe_load(include)})}"
    assert rendered == query == "tinylib specific modules core plugins"
    assert len(query) <= 80
    # A pattern made only of globs adds no term; a file pattern adds its folder's name.
    assert _scope_words({"type": "public-api", "include": ["**/*.py", "pkg/server/*.py"]}) == "public api server"
