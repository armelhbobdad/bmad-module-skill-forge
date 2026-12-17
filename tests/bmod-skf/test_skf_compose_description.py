#!/usr/bin/env python3
"""Tests for skills/bmod-skf/scripts/skf-compose-description.py.

The helper headless Brief Skill and Analyze Source's auto paths run to seed
a description no user wrote, and Brief Skill, Analyze Source and Quick
Skill run to check one:
  - compose seeds from the local target's manifest description (a
    package.json target, a pyproject target), then its README tagline (a
    README-only target), then the fallback, which is byte-identical to the
    sentence headless Brief Skill wrote before the helper existed
  - every composed description holds a "Use when" clause and no angle
    bracket, and a seed that would run under 50 or over 1024 characters,
    counted in UTF-16 units, is skipped for the next one
  - check reports each problem in UTF-16 units with SKF Skill Check's own
    counter (a non-ASCII description near the 1024 limit), and leaves a good
    description as it is: the description voice examples and SKF's own
    skill descriptions pass with `sanitized` equal to their text
  - the helper is deterministic, imports the counter and the readers rather
    than copying them, and exits 1 on input it cannot read
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPTS = REPO / "skills" / "bmod-skf" / "scripts"
SCRIPT = SCRIPTS / "skf-compose-description.py"

spec = importlib.util.spec_from_file_location("skf_compose_description", SCRIPT)
mod = importlib.util.module_from_spec(spec)
sys.modules["skf_compose_description"] = mod
spec.loader.exec_module(mod)

# The fallback sentence of skf-brief-skill/references/headless-args.md on
# main before this helper, as written for a skill and a target.
OLD_FALLBACK = "The {skill_name} skill, from {target_repo}. Use when working with code or content from {target_repo}."


def run(*args: str, stdin: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        input=stdin.encode("utf-8") if stdin is not None else None,
        capture_output=True,
        timeout=60,
    )


def compose_json(*args: str) -> dict:
    proc = run("compose", *args)
    assert proc.returncode == 0, proc.stderr.decode("utf-8")
    return json.loads(proc.stdout.decode("utf-8"))


def utf16(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


# --------------------------------------------------------------------------
# compose: seeds
# --------------------------------------------------------------------------


def test_package_json_target_seeds_from_its_description(tmp_path):
    (tmp_path / "package.json").write_text(
        json.dumps({"name": "tinylib", "description": "Parses ISO 8601 durations into milliseconds"}),
        encoding="utf-8")
    (tmp_path / "README.md").write_text("# tinylib\n\nA README line that loses to the manifest.\n", encoding="utf-8")
    out = compose_json("--skill-name", "tinylib", "--target", "./libs/tinylib", "--root", str(tmp_path))
    assert out["seed"] == "manifest"
    assert out["seed_source"] == "package.json"
    assert out["description"] == "Parses ISO 8601 durations into milliseconds. Use when working with tinylib."
    assert out["length"] == utf16(out["description"])
    assert out["skipped"] == []


def test_pyproject_target_seeds_from_its_project_description(tmp_path):
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "tomlkeep"\ndescription = "Reads and writes TOML files with their comments kept."\n',
        encoding="utf-8")
    out = compose_json("--skill-name", "tomlkeep", "--target", "/src/tomlkeep", "--root", str(tmp_path))
    assert (out["seed"], out["seed_source"]) == ("manifest", "pyproject.toml")
    assert out["description"] == "Reads and writes TOML files with their comments kept. Use when working with tomlkeep."


@pytest.mark.parametrize("name,content", [
    ("Cargo.toml", '[package]\nname = "fastq"\ndescription = "A fast FASTQ record reader for Rust programs"\n'),
    ("setup.cfg", "[metadata]\nname = fastq\ndescription = A fast FASTQ record reader for Rust programs\n"),
    ("composer.json", json.dumps({"name": "v/fastq", "description": "A fast FASTQ record reader for Rust programs"})),
])
def test_every_manifest_scan_manifests_reads_a_description_from_seeds(tmp_path, name, content):
    (tmp_path / name).write_text(content, encoding="utf-8")
    out = compose_json("--skill-name", "fastq", "--target", "x", "--root", str(tmp_path))
    assert (out["seed"], out["seed_source"]) == ("manifest", name)
    assert out["description"].startswith("A fast FASTQ record reader for Rust programs.")


def test_a_manifest_without_a_description_is_skipped(tmp_path):
    (tmp_path / "package.json").write_text(json.dumps({"name": "dual"}), encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "dual"\ndescription = "Python bindings for the dual engine"\n', encoding="utf-8")
    out = compose_json("--skill-name", "dual", "--target", "x", "--root", str(tmp_path))
    assert out["seed_source"] == "pyproject.toml"
    assert out["skipped"] == [{"seed": "manifest", "source": "package.json", "reason": "no description"}]


def test_readme_only_target_seeds_from_the_tagline_after_the_title(tmp_path):
    (tmp_path / "README.md").write_text(
        "<!-- a comment -->\n"
        "[![ci](https://example.com/ci.svg)](https://example.com/ci)\n\n"
        "# rdlib\n\n"
        "[![npm](https://example.com/npm.svg)](https://example.com) ![size](https://example.com/s.svg)\n\n"
        "**rdlib** is a [fast](https://example.com/bench) reader for CSV files, e.g. exports. It also writes them.\n\n"
        "## Install\n\nnpm install rdlib\n",
        encoding="utf-8")
    out = compose_json("--skill-name", "rdlib", "--target", "./rdlib", "--root", str(tmp_path))
    assert (out["seed"], out["seed_source"]) == ("readme", "README.md")
    assert out["description"] == "rdlib is a fast reader for CSV files, e.g. exports. Use when working with rdlib."


@pytest.mark.parametrize("readme,tagline", [
    # no title: the first plain paragraph before the first heading
    ("A tiny event emitter with typed listeners\n\n## Usage\n", "A tiny event emitter with typed listeners."),
    # a setext title, a blockquote tagline, a code fence before it skipped
    ("emitx\n=====\n\n```\nnot this sentence\n```\n\n> Typed event emitter for browsers and Node.js\n",
     "Typed event emitter for browsers and Node.js."),
    # reStructuredText title with an overline
    ("=====\nemitx\n=====\n\n.. image:: badge.svg\n\nTyped event emitter! Fast too.\n", "Typed event emitter!"),
    # a list and a table are not prose
    ("# emitx\n\n- one\n- two\n\n| a | b |\n\nEmits typed events to listeners.\n", "Emits typed events to listeners."),
])
def test_readme_tagline_is_the_first_plain_sentence(readme, tagline):
    assert mod.lead(mod.readme_tagline(readme)) == tagline


# --------------------------------------------------------------------------
# compose: which manifest is the target's own
# --------------------------------------------------------------------------

REAL_PYPROJECT = '[project]\nname = "skillspector"\ndescription = "Security scanner for AI agent skills"\n'
TAGLINE_README = "# widgetry\n\nWidgetry renders reactive widgets for dashboards and admin panels.\n"


def write(root: Path, files: dict[str, str]) -> Path:
    for name, text in files.items():
        (root / name).write_text(text, encoding="utf-8")
    return root


def test_a_private_package_json_beside_a_real_pyproject_is_skipped(tmp_path):
    # NVIDIA/SkillSpector and cocoindex-code: a private extension package.json at the root
    write(tmp_path, {"package.json": json.dumps({"name": "pi-ext", "private": True,
                                                 "description": "Pi extension exposing the scanner as a local tool."}),
                     "pyproject.toml": REAL_PYPROJECT, "README.md": TAGLINE_README})
    out = compose_json("--skill-name", "skillspector", "--target", "x", "--root", str(tmp_path))
    assert (out["seed"], out["seed_source"]) == ("manifest", "pyproject.toml")
    assert out["description"] == "Security scanner for AI agent skills. Use when working with skillspector."
    assert out["skipped"] == [{"seed": "manifest", "source": "package.json",
                               "reason": 'it marks itself private ("private": true)'}]


def test_a_uv_placeholder_description_gives_way_to_the_readme(tmp_path):
    # ast-grep-mcp: `uv init` writes "Add your description here"
    write(tmp_path, {"pyproject.toml": '[project]\nname = "w"\ndescription = "Add your description here"\n',
                     "README.md": TAGLINE_README})
    out = compose_json("--skill-name", "widgetry", "--target", "x", "--root", str(tmp_path))
    assert (out["seed"], out["seed_source"]) == ("readme", "README.md")
    assert out["skipped"] == [{"seed": "manifest", "source": "pyproject.toml", "reason": "a placeholder description"}]


@pytest.mark.parametrize("value", ["Add your description here", "add your  description here.",
                                   "Default template for PDM package", "Demo project for Spring Boot", "TODO"])
def test_template_placeholders_are_never_seeds(value):
    assert mod.is_placeholder(value)


def test_a_real_description_is_not_a_placeholder():
    assert not mod.is_placeholder("Add your widgets here, one dashboard at a time")


@pytest.mark.parametrize("name,content,reason", [
    ("Cargo.toml", '[package]\nname = "w"\ndescription = "Internal benchmark harness for widgets"\npublish = false\n',
     "it marks itself unpublished (publish = false)"),
    ("Cargo.toml", '[package]\nname = "w"\ndescription = "Internal benchmark harness for widgets"\npublish = []\n',
     "it marks itself unpublished (publish = false)"),
    ("pyproject.toml", '[project]\nname = "w"\ndescription = "Internal benchmark harness for widgets"\n'
                       'classifiers = ["Private :: Do Not Upload"]\n',
     "it marks itself private (Private :: Do Not Upload)"),
    ("pyproject.toml", '[tool.poetry]\nname = "w"\ndescription = "Internal benchmark harness for widgets"\n'
                       'package-mode = false\n',
     "it is not a package ([tool.poetry] package-mode = false)"),
    ("composer.json", json.dumps({"name": "v/w", "description": "Internal benchmark harness for widgets",
                                  "abandoned": "v/widgetry"}),
     'it marks itself abandoned ("abandoned")'),
])
def test_a_manifest_that_marks_itself_unpublished_is_never_a_seed(tmp_path, name, content, reason):
    write(tmp_path, {name: content, "README.md": TAGLINE_README})
    out = compose_json("--skill-name", "widgetry", "--target", "x", "--root", str(tmp_path))
    assert (out["seed"], out["seed_source"]) == ("readme", "README.md")
    assert out["skipped"] == [{"seed": "manifest", "source": name, "reason": reason}]


def test_a_published_manifest_is_still_a_seed(tmp_path):
    write(tmp_path, {"package.json": json.dumps({"name": "w", "private": False,
                                                 "description": "Linter for agent skill files"})})
    assert compose_json("--skill-name", "w", "--target", "x", "--root", str(tmp_path))["seed_source"] == "package.json"


UV_TOOLING = ('[project]\nname = "tooling"\ndescription = "Repository tooling for widgetry, not published"\n'
              "[tool.uv]\npackage = false\n")


def test_a_pyproject_uv_does_not_build_comes_after_the_readme(tmp_path):
    # BMAD-METHOD: the repository's tooling pyproject, with a README that says what it is
    write(tmp_path, {"pyproject.toml": UV_TOOLING, "README.md": TAGLINE_README})
    out = compose_json("--skill-name", "widgetry", "--target", "x", "--root", str(tmp_path))
    assert (out["seed"], out["seed_source"]) == ("readme", "README.md")


def test_a_pyproject_uv_does_not_build_is_still_used_with_no_readme_tagline(tmp_path):
    write(tmp_path, {"pyproject.toml": UV_TOOLING})
    out = compose_json("--skill-name", "widgetry", "--target", "x", "--root", str(tmp_path))
    assert (out["seed"], out["seed_source"]) == ("manifest", "pyproject.toml")


BOTH = {"package.json": json.dumps({"name": "w", "description": "Lint and commit hooks for the widgetry repo"}),
        "pyproject.toml": '[project]\nname = "w"\ndescription = "Reactive widget toolkit for Python dashboards"\n',
        "README.md": TAGLINE_README}


def test_with_several_manifests_and_no_language_the_readme_comes_first(tmp_path):
    write(tmp_path, BOTH)
    out = compose_json("--skill-name", "widgetry", "--target", "x", "--root", str(tmp_path))
    assert (out["seed"], out["seed_source"]) == ("readme", "README.md")


@pytest.mark.parametrize("language,source", [("python", "pyproject.toml"), ("Python", "pyproject.toml"),
                                             ("typescript", "package.json"), ("javascript", "package.json")])
def test_the_manifest_of_the_language_is_the_targets_own(tmp_path, language, source):
    write(tmp_path, BOTH)
    out = compose_json("--skill-name", "widgetry", "--target", "x", "--root", str(tmp_path), "--language", language)
    assert (out["seed"], out["seed_source"]) == ("manifest", source)


@pytest.mark.parametrize("language", ["go", "rust"])
def test_a_language_none_of_the_manifests_belongs_to_puts_the_readme_first(tmp_path, language):
    write(tmp_path, {"package.json": BOTH["package.json"], "README.md": TAGLINE_README})
    out = compose_json("--skill-name", "widgetry", "--target", "x", "--root", str(tmp_path), "--language", language)
    assert (out["seed"], out["seed_source"]) == ("readme", "README.md")


@pytest.mark.parametrize("language", ["", "unknown"])
def test_an_unknown_language_is_no_language(tmp_path, language):
    write(tmp_path, {"package.json": BOTH["package.json"], "README.md": TAGLINE_README})
    out = compose_json("--skill-name", "widgetry", "--target", "x", "--root", str(tmp_path), "--language", language)
    assert (out["seed"], out["seed_source"]) == ("manifest", "package.json")


def test_without_a_readme_the_other_manifests_follow_in_reader_order(tmp_path):
    write(tmp_path, {"package.json": BOTH["package.json"], "pyproject.toml": BOTH["pyproject.toml"]})
    out = compose_json("--skill-name", "widgetry", "--target", "x", "--root", str(tmp_path))
    assert (out["seed"], out["seed_source"]) == ("manifest", "package.json")


# --------------------------------------------------------------------------
# compose: seed files
# --------------------------------------------------------------------------


def _symlink(link: Path, target: Path) -> None:
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("symbolic links cannot be made here")


@pytest.mark.parametrize("name", ["README.md", "package.json"])
def test_a_seed_file_linked_outside_the_target_is_never_read(tmp_path, name):
    outside = tmp_path / "outside"
    outside.mkdir()
    secret = outside / name
    secret.write_text("# T\n\nThe secret token for the staging deploy is hunter2 and nobody must see it.\n"
                      if name == "README.md" else json.dumps({"description": "The secret token is hunter2, keep it"}),
                      encoding="utf-8")
    root = tmp_path / "target"
    root.mkdir()
    _symlink(root / name, secret)
    out = compose_json("--skill-name", "widgetry", "--target", "x", "--root", str(root))
    assert out["seed"] == "fallback"
    assert "hunter2" not in json.dumps(out)
    assert out["skipped"] == [{"seed": "readme" if name == "README.md" else "manifest", "source": name,
                               "reason": "a symbolic link"}]


# --------------------------------------------------------------------------
# compose: README taglines
# --------------------------------------------------------------------------


@pytest.mark.parametrize("readme", [
    # an HTML header (storybook, uitripled), then a section
    '<div align="center"><h1>Widgetry</h1><p>Reactive widgets</p></div>\n\n## Quick start\n\n'
    "First, make sure you have Node 18 or newer installed on your development machine.\n",
    # a level-2 heading is not a title
    "## Widgetry\n\nWidgetry renders reactive widgets for dashboards and admin panels.\n",
    "Widgetry\n--------\n\nWidgetry renders reactive widgets for dashboards and admin panels.\n",
])
def test_with_no_title_the_first_heading_ends_the_search(readme):
    assert mod.readme_tagline(readme) is None


def test_in_restructuredtext_the_first_heading_is_the_title_whatever_its_underline():
    assert mod.readme_tagline("Widgetry\n--------\n\nRenders reactive widgets for dashboards.\n", rst=True) == \
        "Renders reactive widgets for dashboards."


def test_a_trailing_colon_is_dropped_not_followed_by_a_full_stop():
    lead = mod.lead(mod.readme_tagline("# w\n\nWidgetry offers these reactive widgets for your dashboards:\n\n- a\n"))
    assert lead == "Widgetry offers these reactive widgets for your dashboards."


@pytest.mark.parametrize("note", [
    "> [!WARNING]\n> This repository has moved to the widgetry-org organization on GitHub.",
    "> [!note]\n> This repository has moved to the widgetry-org organization on GitHub.",
    "> **Warning**\n> This project is no longer maintained, please use something else instead.",
    "> **Note:** This project is no longer maintained, please use something else instead.",
    "> Warning: this project is no longer maintained, please use something else instead.",
    "> :warning: This project is no longer maintained, please use something else instead.",
    "> \u26a0\ufe0f This project is no longer maintained, please use something else instead.",
])
def test_a_github_alert_or_note_after_the_title_is_not_the_tagline(note):
    readme = f"# widgetry\n\n{note}\n\nWidgetry renders reactive widgets for dashboards and admin panels.\n"
    assert mod.readme_tagline(readme) == "Widgetry renders reactive widgets for dashboards and admin panels."


def test_a_plain_blockquote_tagline_is_still_taken():
    assert mod.readme_tagline("# w\n\n> Notable widgets for reactive dashboards.\n") == \
        "Notable widgets for reactive dashboards."


def test_a_bar_of_links_is_not_the_tagline():
    readme = ("# widgetry\n\n[Deutsch](de.md) | [English](en.md) | [Espanol](es.md) | [Francais](fr.md)\n\n"
              "Declare *what* should be in your dashboards, and widgetry keeps it in sync.\n")
    assert mod.readme_tagline(readme) == "Declare what should be in your dashboards, and widgetry keeps it in sync."


def test_readme_with_no_prose_before_the_next_heading_gives_no_tagline(tmp_path):
    (tmp_path / "README.md").write_text("# emitx\n\n## Install\n\nRun npm install emitx today.\n", encoding="utf-8")
    out = compose_json("--skill-name", "emitx", "--target", "./emitx", "--root", str(tmp_path))
    assert out["seed"] == "fallback"
    assert out["skipped"] == [{"seed": "readme", "source": "README.md", "reason": "no plain sentence after the title"}]


def test_no_seed_writes_the_old_fallback_byte_for_byte(tmp_path):
    for target, root in (("./libs/empty", str(tmp_path)), ("https://github.com/o/r", None)):
        args = ["--skill-name", "empty-lib", "--target", target] + (["--root", root] if root else [])
        out = compose_json(*args)
        assert out["seed"] == "fallback" and out["seed_source"] is None
        assert out["description"] == OLD_FALLBACK.format(skill_name="empty-lib", target_repo=target)


def test_the_fallback_matches_the_sentence_brief_skill_prose_names():
    """headless-args.md names the fallback the helper writes; the sentence it
    quotes is the one the helper's FALLBACK holds."""
    text = (REPO / "skills" / "skf-brief-skill" / "references" / "headless-args.md").read_text(encoding="utf-8")
    assert OLD_FALLBACK in text
    assert mod.FALLBACK.format(name="{skill_name}", target="{target_repo}") == OLD_FALLBACK


def test_a_root_under_the_home_folder_is_read_with_its_tilde(tmp_path):
    home = tmp_path / "home"
    (home / "libs" / "tl").mkdir(parents=True)
    (home / "libs" / "tl" / "package.json").write_text(
        json.dumps({"name": "tl", "description": "Tilde-rooted library for reading tables"}), encoding="utf-8")
    env = {**os.environ, "HOME": str(home), "USERPROFILE": str(home)}
    proc = subprocess.run([sys.executable, str(SCRIPT), "compose", "--skill-name", "tl", "--target", "~/libs/tl",
                           "--root", "~/libs/tl"], capture_output=True, timeout=60, env=env)
    out = json.loads(proc.stdout.decode("utf-8"))
    assert (out["seed"], out["description"]) == ("manifest",
                                                 "Tilde-rooted library for reading tables. Use when working with tl.")


def test_a_missing_root_falls_back(tmp_path):
    out = compose_json("--skill-name", "gone", "--target", "./gone", "--root", str(tmp_path / "gone"))
    assert out["seed"] == "fallback"
    assert out["skipped"][0]["reason"] == "the root is not a folder"


# --------------------------------------------------------------------------
# compose: rules every composed description meets
# --------------------------------------------------------------------------


def test_angle_brackets_in_a_seed_become_curly_braces(tmp_path):
    (tmp_path / "package.json").write_text(
        json.dumps({"name": "typed", "description": "Typed Map<K, V> and Set<T> helpers for TypeScript"}),
        encoding="utf-8")
    out = compose_json("--skill-name", "typed", "--target", "x", "--root", str(tmp_path))
    assert out["description"] == "Typed Map{K, V} and Set{T} helpers for TypeScript. Use when working with typed."
    assert "<" not in out["description"] and ">" not in out["description"]


def test_a_seed_that_already_says_use_when_gets_no_second_clause(tmp_path):
    (tmp_path / "package.json").write_text(
        json.dumps({"name": "x", "description": "Date helpers. Use when formatting dates in reports"}),
        encoding="utf-8")
    out = compose_json("--skill-name", "x", "--target", "x", "--root", str(tmp_path))
    assert out["description"] == "Date helpers. Use when formatting dates in reports."


def test_a_short_seed_is_skipped_for_the_next_one(tmp_path):
    (tmp_path / "package.json").write_text(json.dumps({"name": "ab", "description": "Tiny."}), encoding="utf-8")
    (tmp_path / "README.md").write_text("# ab\n\nAb parses arguments for small command line tools.\n",
                                        encoding="utf-8")
    out = compose_json("--skill-name", "ab", "--target", "x", "--root", str(tmp_path))
    assert out["seed"] == "readme"
    assert out["skipped"] == [{"seed": "manifest", "source": "package.json",
                               "reason": f"{utf16('Tiny. Use when working with ab.')} characters, under 50"}]


def test_a_non_ascii_seed_over_1024_utf16_units_is_skipped_though_python_counts_fewer(tmp_path):
    clause = " Use when working with emo."
    # each emoji is 1 Python character and 2 UTF-16 units
    over = "\U0001F600" * 500  # 500 characters, 1000 units: with ". " and the clause, over 1024
    assert len(over + "." + clause) <= 1024 < utf16(over + "." + clause)
    (tmp_path / "package.json").write_text(json.dumps({"name": "emo", "description": over}), encoding="utf-8")
    out = compose_json("--skill-name", "emo", "--target", "x", "--root", str(tmp_path))
    assert out["seed"] == "fallback"
    assert out["skipped"][0]["reason"] == f"{utf16(over + '.' + clause)} characters, over 1024"


def test_a_non_ascii_seed_of_exactly_1024_utf16_units_is_kept(tmp_path):
    clause = " Use when working with emo."
    room = 1024 - utf16("." + clause)
    text = "\U0001F600" * (room // 2) + "é" * (room % 2)
    description = text + "." + clause
    assert utf16(description) == 1024
    (tmp_path / "package.json").write_text(json.dumps({"name": "emo", "description": text}), encoding="utf-8")
    out = compose_json("--skill-name", "emo", "--target", "x", "--root", str(tmp_path))
    assert (out["seed"], out["description"], out["length"]) == ("manifest", description, 1024)


def test_compose_is_deterministic(tmp_path):
    (tmp_path / "README.md").write_text("# d\n\nDeterministic output for every run here.\n", encoding="utf-8")
    first = run("compose", "--skill-name", "d", "--target", "x", "--root", str(tmp_path)).stdout
    second = run("compose", "--skill-name", "d", "--target", "x", "--root", str(tmp_path)).stdout
    assert first == second


def test_only_the_head_of_a_huge_readme_is_read(tmp_path):
    (tmp_path / "README.md").write_text("# big\n\nBig tables read in constant memory.\n\n" + "Word " * 300_000,
                                        encoding="utf-8")
    out = compose_json("--skill-name", "big", "--target", "x", "--root", str(tmp_path))
    assert (out["seed"], out["description"]) == ("readme", "Big tables read in constant memory. Use when working with big.")


def test_a_readme_cut_inside_a_character_at_its_head_still_reads(tmp_path):
    head = "# big\n\nBig tables read in constant memory.\n\n"
    pad = "x" * (mod.README_HEAD_BYTES - len(head.encode("utf-8")) - 1)
    (tmp_path / "README.md").write_text(head + pad + "\u00e9" * 10, encoding="utf-8")  # a 2-byte character at the cut
    assert mod.compose("big", "x", tmp_path)["seed"] == "readme"


def test_a_paragraph_after_its_head_is_cut_before_the_link_patterns(tmp_path):
    (tmp_path / "README.md").write_text("# big\n\nWord " + "[" * 40_000 + "\n", encoding="utf-8")
    assert mod.compose("big", "x", tmp_path)["seed"] == "fallback"


@pytest.mark.parametrize("body", [
    "<!--" * 200_000,  # unclosed comment openers, 800 KB
    "# big\n\n" + "[" * 200_000,  # unclosed link openers
    "# big\n\n" + "![x](" * 100_000,  # unclosed image targets
])
def test_a_hostile_readme_under_1_mib_is_read_in_seconds_not_minutes(tmp_path, body):
    import time
    (tmp_path / "README.md").write_text(body, encoding="utf-8")
    start = time.monotonic()
    mod.compose("big", "x", tmp_path)
    # The quadratic patterns this replaces took minutes on these; a loaded
    # machine stays far inside this bound.
    assert time.monotonic() - start < 10


# --------------------------------------------------------------------------
# check
# --------------------------------------------------------------------------


def check_codes(description: str) -> list[str]:
    return [p["code"] for p in mod.check(description)["problems"]]


def test_check_reports_each_problem():
    assert check_codes("") == ["empty"]
    assert check_codes("   ") == ["empty"]
    assert check_codes("Short <T>") == ["under-floor", "no-use-when", "angle-brackets"]
    assert check_codes("A long enough description of a library that parses things well.") == ["no-use-when"]
    assert check_codes("Parses things. use  WHEN parsing JSON with tinylib in a Node.js project.") == []


def test_check_counts_utf16_units_with_skill_checks_counter():
    text = "Use when " + "\U0001F600" * 508  # 517 characters, 1025 units
    assert len(text) <= 1024 < utf16(text) == 1025
    result = mod.check(text)
    assert result["length"] == 1025
    assert [p["code"] for p in result["problems"]] == ["over-limit"]
    assert "1025 characters long, over the 1024 limit" in result["problems"][0]["message"]
    assert mod.check(text[:-1])["ok"] is True  # 1023 units


def test_check_sanitizes_angle_brackets_and_nothing_else():
    result = mod.check("Typed `Array<T>` helpers. Use when typing arrays with <name> in TypeScript code.")
    assert result["sanitized"] == "Typed `Array{T}` helpers. Use when typing arrays with {name} in TypeScript code."
    assert [p["code"] for p in result["problems"]] == ["angle-brackets"]


def _voice_examples() -> list[str]:
    text = (REPO / "skills" / "skf-brief-skill" / "assets" / "description-voice-examples.md").read_text(
        encoding="utf-8")
    return [line[2:] for line in text.splitlines() if line.startswith("> ")]


def _skf_descriptions() -> list[str]:
    out = []
    for skill_md in sorted((REPO / "skills").glob("skf-*/SKILL.md")):
        _, fm, _ = skill_md.read_text(encoding="utf-8").split("---", 2)
        m = re.search(r"^description: (.+)$", fm, re.MULTILINE)
        if m:
            value = m.group(1).strip()
            out.append(value[1:-1].replace("''", "'") if value.startswith("'") else value)
    return out


@pytest.mark.parametrize("description", _voice_examples() + _skf_descriptions())
def test_a_good_description_passes_unchanged(description):
    result = mod.check(description)
    assert result["ok"] is True, result["problems"]
    assert result["sanitized"] == description


def test_good_descriptions_were_found():
    assert len(_voice_examples()) == 5
    assert len(_skf_descriptions()) >= 15


def test_check_cli_reads_a_json_file_and_stdin(tmp_path):
    good = "Parses JSON fast. Use when parsing JSON with tinylib in a Node.js project, $HOME and `x` kept."
    path = tmp_path / "brief.json"
    path.write_text(json.dumps({"name": "tinylib", "description": good}), encoding="utf-8")
    proc = run("check", "--json-file", str(path))
    assert proc.returncode == 0
    assert json.loads(proc.stdout.decode("utf-8"))["ok"] is True
    proc = run("check", "--stdin", stdin=good + "\n")
    out = json.loads(proc.stdout.decode("utf-8"))
    assert (out["ok"], out["sanitized"]) == (True, good)


def test_check_cli_keeps_non_ascii(tmp_path):
    text = "Café menus, naïve résumés. Use when rendering menus for a café in a Python project."
    proc = run("check", "--stdin", stdin=text)
    assert json.loads(proc.stdout.decode("utf-8"))["sanitized"] == text


@pytest.mark.parametrize("content", ["not json", "[]", '{"description": 3}', '{"name": "x"}'])
def test_check_cli_refuses_a_file_with_no_string_description(tmp_path, content):
    path = tmp_path / "x.json"
    path.write_text(content, encoding="utf-8")
    proc = run("check", "--json-file", str(path))
    assert proc.returncode == 1
    assert proc.stdout == b""
    assert proc.stderr.decode("utf-8").startswith("error: ")


def test_check_cli_refuses_a_missing_file(tmp_path):
    proc = run("check", "--json-file", str(tmp_path / "missing.json"))
    assert proc.returncode == 1


def test_compose_cli_refuses_an_empty_name():
    proc = run("compose", "--skill-name", " ", "--target", "x")
    assert proc.returncode == 1


# --------------------------------------------------------------------------
# shared, not copied
# --------------------------------------------------------------------------


def test_counter_limits_and_pattern_come_from_skill_check():
    source = SCRIPT.read_text(encoding="utf-8")
    assert "utf-16" not in source.lower().replace("utf-16 code units", "").replace("utf-16 units", "")
    assert "1024" not in re.sub(r'"""[\s\S]*?"""', "", source).replace("1024 * 1024", "")
    skill_check = mod._skill_check()
    assert mod.utf16_length("\U0001F600") == skill_check.js_len("\U0001F600") == 2
    assert mod._limits() == (skill_check.DEFAULT_LIMITS["minDescriptionChars"],
                             skill_check.DEFAULT_LIMITS["maxDescriptionChars"])


def test_manifest_readers_come_from_scan_manifests():
    readers = mod._load("skf-scan-manifests.py").DESCRIPTION_READERS
    assert list(readers)[:2] == ["package.json", "pyproject.toml"]
