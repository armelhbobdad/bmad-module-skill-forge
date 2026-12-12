#!/usr/bin/env python3
"""Tests for skf-skill-check.py, SKF's Python port of skill-check 1.2.0.

Two layers:

1. Parity: every golden in test/fixtures/skill-check-1.2.0/goldens was
   captured from the real `npx -y skill-check@1.2.0` (see the README
   there). The `parity` profile must reproduce each one with zero diff: JSON
   byte for byte (the golden's text, then the port's additive keys `fixes`,
   `filesUpdated` and `tool`), SARIF byte for byte after normalizing the tool
   driver, text output of `diff` and `rules`, exit codes, and the files
   `--fix` leaves (frontmatter equal as YAML, body byte-equal, a second run
   changes nothing). In a YAML parse-error diagnostic only the parser's own
   words are masked, since they come from a different parser; its rule id
   and position (always 1:1) are compared. `_javascript.json` holds
   JavaScript's own answers (the yaml package's parse, localeCompare order,
   Number and String conversions) that the port's primitives must match.
2. Units: each rule, each JavaScript-parity hazard, hostile YAML (control
   characters, alias bombs, cycles, huge integers, surrogates), surrogate-safe
   UTF-8 output, discovery (symlinks, pruning, unreadable folders), surgical
   --fix (byte-exact output, the parse-back guard, atomic and link-safe
   writes, unparseable frontmatter kept), diff, rules, SARIF, exit codes,
   config and the skf profile.
"""

from __future__ import annotations

import importlib.util
import io
import json
import math
import os
import re
import shutil
import stat
import subprocess
import sys
import time
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "skills" / "bmod-skf" / "scripts" / "skf-skill-check.py"
FIXTURES = REPO / "test" / "fixtures" / "skill-check-1.2.0"

spec = importlib.util.spec_from_file_location("skf_skill_check", SCRIPT)
sc = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = sc  # dataclasses look their module up while the file loads
spec.loader.exec_module(sc)

MANIFEST = json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))["goldens"]
JS = json.loads((FIXTURES / "goldens" / "_javascript.json").read_text(encoding="utf-8"))
ADDITIVE_KEYS = ("fixes", "filesUpdated", "tool")
EM_DASH = chr(0x2014)  # spelled without the character itself


# --------------------------------------------------------------------------- helpers


def build_corpus(dest: Path) -> Path:
    """The capture's corpus: upstream/, synthetic.json, then the symlinks of
    symlinks.json. Where symlinks cannot be made (Windows without the
    privilege), dest/.no-symlinks is written and the symlink goldens skip."""
    shutil.copytree(FIXTURES / "upstream", dest / "upstream")
    synthetic = json.loads((FIXTURES / "synthetic.json").read_text(encoding="utf-8"))
    for rel, content in synthetic.items():
        path = dest / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content.encode("utf-8"))
    for rel, target in json.loads((FIXTURES / "symlinks.json").read_text(encoding="utf-8")).items():
        link = dest / rel
        link.parent.mkdir(parents=True, exist_ok=True)
        try:
            # Windows resolves a relative link target only with its own separator.
            os.symlink(target.replace("/", os.sep), link, target_is_directory=(link.parent / target).is_dir())
        except (OSError, NotImplementedError):
            (dest / ".no-symlinks").write_text("symlinks are not available here\n", encoding="utf-8")
            break
    return dest


def skip_without_symlinks(entry: dict, root: Path) -> None:
    if entry.get("symlinks") and (root / ".no-symlinks").exists():
        pytest.skip("symlinks are not available here")


def run(args: list[str], cwd: Path) -> tuple[int, str, str]:
    """Run the port in-process from `cwd`; returns (exit code, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    old = os.getcwd()
    os.chdir(cwd)
    try:
        with redirect_stdout(out), redirect_stderr(err):
            code = sc.main(args)
    finally:
        os.chdir(old)
    return code, out.getvalue(), err.getvalue()


def write(path: Path, content: str | bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content.encode("utf-8") if isinstance(content, str) else content)
    return path


def skill(root: Path, slug: str, frontmatter: str | None = None, body: str = "\n# Title\n\nBody.\n") -> Path:
    if frontmatter is None:
        frontmatter = f"name: {slug}\ndescription: Use when testing {slug} with a description long enough."
    return write(root / "skills" / slug / "SKILL.md", f"---\n{frontmatter}\n---\n{body}")


def check_json(root: Path, *args: str) -> tuple[int, dict]:
    code, out, err = run(["check", *args, "--format", "json"], root)
    assert out, err
    return code, json.loads(out)


def rule_ids(report: dict) -> list[str]:
    return [d["ruleId"] for d in report["diagnostics"]]


def normalize_report(data: dict) -> dict:
    data = {k: v for k, v in data.items() if k not in ADDITIVE_KEYS}
    for diag in data.get("diagnostics", []):
        if diag["message"].startswith("invalid YAML frontmatter:"):
            diag["message"] = "invalid YAML frontmatter: <parser message>"
    return data


# The parser's own words after "invalid YAML frontmatter: " differ (PyYAML is
# not the yaml package), so they are masked; the rest is compared as bytes.
_PARSER_MESSAGE_RE = re.compile(r'"invalid YAML frontmatter: (?:[^"\\]|\\.)*"')


def mask_parser_messages(text: str) -> str:
    return _PARSER_MESSAGE_RE.sub('"invalid YAML frontmatter: <parser message>"', text)


def normalize_sarif(data: dict) -> dict:
    for run_ in data["runs"]:
        run_["tool"]["driver"] = {"rules": run_["tool"]["driver"]["rules"]}
    return data


def split_skill(text: str) -> tuple[object, str]:
    parsed = sc.parse_frontmatter(text)
    return (sc._canon(parsed.frontmatter) if parsed.frontmatter is not None else parsed.error), parsed.body


@pytest.fixture(scope="session")
def corpus(tmp_path_factory) -> Path:
    return build_corpus(tmp_path_factory.mktemp("skill-check-corpus"))


# --------------------------------------------------------------------------- parity goldens


def golden(entry: dict) -> dict:
    return json.loads((FIXTURES / "goldens" / f"{entry['id']}.json").read_text(encoding="utf-8"))


def port_args(entry: dict) -> list[str]:
    args = list(entry["args"])
    if entry.get("fix"):
        args.append("--fix-description")  # skill-check's --fix also rewrites description
    return args


KEEPS_FRONTMATTER = {"fix-bad-yaml", "fix-bom", "fix-unclosed"}


def test_manifest_and_goldens_agree():
    ids = [e["id"] for e in MANIFEST]
    assert len(ids) == len(set(ids))
    on_disk = {p.stem for p in (FIXTURES / "goldens").glob("*.json") if not p.stem.startswith("_")}
    assert on_disk == set(ids)
    assert {e["id"] for e in MANIFEST if e.get("deviation")} == KEEPS_FRONTMATTER | {"fix-no-blank-line"}
    cases = json.loads((FIXTURES / "js_cases.json").read_text(encoding="utf-8"))
    assert [c["src"] for c in JS["yaml"]] == cases["yaml"]
    assert sorted(JS["localeSort"]) == sorted(cases["locale"]) and len(JS["numbers"]) == len(cases["numbers"])


_WINDOWS_RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}


def test_corpus_paths_can_exist_on_windows():
    """Windows refuses device names (nul, con...), some characters, and a
    segment ending in a dot or a space; the corpus must build there too."""
    paths = list(json.loads((FIXTURES / "synthetic.json").read_text(encoding="utf-8")))
    paths += list(json.loads((FIXTURES / "symlinks.json").read_text(encoding="utf-8")))
    for path in paths:
        for segment in path.split("/"):
            assert segment.split(".")[0].lower() not in _WINDOWS_RESERVED, path
            assert not set(segment) & set('<>:"|?*\\') and not segment.endswith((".", " ")), path


def test_corpus_holds_no_em_dash():
    for path in FIXTURES.rglob("*"):
        if path.is_file():
            assert EM_DASH not in path.read_bytes().decode("utf-8", errors="replace"), path


@pytest.mark.parametrize("entry", [e for e in MANIFEST if not e.get("fix")], ids=lambda e: e["id"])
def test_parity_golden(entry, corpus):
    skip_without_symlinks(entry, corpus)
    gold = golden(entry)
    code, out, _ = run(port_args(entry), corpus)
    assert code == gold["exitCode"]
    compare = entry.get("compare", "json")
    if compare == "exit":
        assert out == "" and gold["stdout"] == ""
        return
    if compare == "text":
        assert out == gold["stdout"]
        return
    expected = json.loads(gold["stdout"])
    # The port's serializer reproduces JSON.stringify(data, null, 2) byte for byte.
    assert sc.to_json_text(expected) == gold["stdout"]
    actual = json.loads(out)
    if "--format" in entry["args"] and entry["args"][entry["args"].index("--format") + 1] == "sarif":
        assert sc.to_json_text(normalize_sarif(actual)) == sc.to_json_text(normalize_sarif(expected))
        return
    # Byte for byte: the port's stdout is the golden's up to its closing brace,
    # then the port's additive keys (fixes, filesUpdated, tool).
    assert list(actual)[-3:] == list(ADDITIVE_KEYS)
    assert gold["stdout"].endswith("\n}\n")
    assert mask_parser_messages(out).startswith(mask_parser_messages(gold["stdout"][:-3]) + ',\n  "fixes": ')


@pytest.mark.parametrize("entry", [e for e in MANIFEST if e.get("fix")], ids=lambda e: e["id"])
def test_parity_fix_golden(entry, tmp_path):
    gold = golden(entry)
    root = build_corpus(tmp_path / "corpus")
    skip_without_symlinks(entry, root)
    target = root / entry["args"][1]
    before = {p: p.read_bytes() for p in target.rglob("*") if p.is_file()}
    code, out, _ = run(port_args(entry), root)
    report = json.loads(out)
    if entry["id"] in KEEPS_FRONTMATTER:
        # Documented deviation: skill-check replaced frontmatter it could not
        # read; the port leaves the file as it was and says why.
        assert gold["files"] and all(gold["files"][k] != before[root / k].decode("utf-8") for k in gold["files"])
        assert {p: p.read_bytes() for p in before} == before
        refused = next(f for f in report["fixes"] if f["ruleId"] == "frontmatter.required")
        assert refused["applied"] is False and refused["reason"]
        assert report["filesUpdated"] == []
        return
    assert code == gold["exitCode"]
    assert normalize_report(report) == normalize_report(json.loads(gold["stdout"]))
    for rel, text in gold["files"].items():
        mine = (root / rel).read_bytes().decode("utf-8")
        if entry["id"] == "fix-no-blank-line":
            # Documented deviation: skill-check also adds a blank line before the body.
            fm, body = split_skill(text)
            assert body.startswith("\n")
            text = text.replace("---\n\n", "---\n", 1)
        assert split_skill(mine) == split_skill(text), rel
        assert (root / rel).with_name((root / rel).name + ".skf-tmp").exists() is False
    # A second run finds nothing left to fix and leaves every byte alone.
    after = {p: p.read_bytes() for p in target.rglob("*") if p.is_file()}
    again = json.loads(run(port_args(entry), root)[1])
    assert again["filesUpdated"] == [] and {p: p.read_bytes() for p in after} == after


# --------------------------------------------------------------------------- JavaScript semantics


def encode(value, _active: frozenset = frozenset()) -> dict:
    """The capture's enc(): the same shape for a Python value, cycles included."""
    if value is None:
        return {"t": "null"}
    if isinstance(value, (list, dict)):
        if id(value) in _active:
            return {"t": "cycle"}
        active = _active | {id(value)}
        if isinstance(value, list):
            return {"t": "list", "v": [encode(v, active) for v in value]}
        return {"t": "map", "v": [[k, encode(v, active)] for k, v in value.items()]}
    if isinstance(value, bool):
        return {"t": "bool", "v": value}
    if isinstance(value, (int, float)):
        return {"t": "num", "v": sc.js_number_string(value)}
    return {"t": "str", "v": value}


# Inputs where the port knowingly differs from the yaml package. A `%YAML 1.1`
# directive switches the yaml package to its YAML 1.1 schema; the port always
# reads YAML 1.2 core. A frontmatter block can hold a directive only when a
# later `---` line carries more text, which no SKILL.md does in practice.
YAML_DEVIATIONS = {"%YAML 1.1\n---\na: yes": {"a": "yes"}}


@pytest.mark.parametrize("case", JS["yaml"], ids=lambda c: repr(c["src"])[:40])
def test_yaml_loader_matches_the_yaml_package(case):
    if case["src"] in YAML_DEVIATIONS:
        assert sc.load_yaml(case["src"]) == YAML_DEVIATIONS[case["src"]]
        return
    try:
        value = sc.load_yaml(case["src"])
    except ValueError:
        assert not case["ok"], "the yaml package parsed this"
        return
    assert case["ok"], f"the yaml package rejects this, the port parsed {value!r}"
    assert encode(value) == case["value"]


def test_locale_compare_order():
    assert sorted(JS["localeSort"], key=sc.locale_key) == JS["localeSort"]


def test_default_sort_is_utf16_code_units():
    assert sorted(JS["codeUnitSort"], key=sc.js_sort_key) == JS["codeUnitSort"]


@pytest.mark.parametrize("pair", JS["numbers"], ids=lambda p: p[0])
def test_number_to_string(pair):
    source, expected = pair
    value = float(source)
    if value.is_integer() and "e" not in source.lower() and "." not in source and abs(int(source)) <= 2**53:
        value = int(source)
    assert sc.js_number_string(value) == expected


@pytest.mark.parametrize("pair", JS["strings"], ids=lambda p: p[0])
def test_string_conversion_of_yaml_values(pair):
    source, expected = pair
    assert sc.js_string(sc.load_yaml(source)) == expected


def test_js_primitives():
    assert sc.js_len("\U0001F600") == 2 and sc.js_len("abc") == 3
    assert sc.js_split_lines("a\r\nb\nc\r") == ["a", "b", "c\r"]
    assert sc.js_split_lines("a\x0bb\x85c d") == ["a\x0bb\x85c d"]
    assert sc.js_split_lines("x\n") == ["x", ""]
    assert sc.js_word_count("a﻿b c\x1cd\x85e") == 3
    assert sc.js_trim("﻿  x 　") == "x"
    assert sc.js_trim("\x85x\x1c") == "\x85x\x1c"
    assert [sc.js_round(v) for v in (0.5, 1.5, 2.5, -0.5, 14.999)] == [1, 2, 3, 0, 15]
    assert sc.js_truthy([]) and sc.js_truthy({}) and not sc.js_truthy(0) and not sc.js_truthy(math.nan)
    assert not sc.js_truthy("") and sc.js_truthy("0") and not sc.js_truthy(None)


def test_use_when_regex_is_ascii_word_boundary_and_js_whitespace():
    rx = sc.USE_WHEN_RE
    assert rx.search("Use when x") and rx.search("éuse when x") and rx.search("USE WHEN")
    assert not rx.search("Use whenever") and not rx.search("Reuse when") and not rx.search("Use\u0085when")
    assert not rx.search("use_when") and not rx.search("Use​when")


# --------------------------------------------------------------------------- rules (units)


def test_rule_registry_shape():
    ids = [r.id for r in sc.RULES]
    assert len(ids) == len(set(ids))
    parity = [r for r in sc.RULES if "parity" in r.profiles]
    assert len(parity) == 22
    assert sorted(r.id for r in sc.RULES if r.fixable) == sorted(sc.FIX_ORDER)
    for rule in sc.RULES:
        assert rule.default_severity in ("error", "warn")
        assert rule.category in (None, *sc.SCORE_WEIGHTS)
        assert rule.cross_skill == (rule.evaluate is None)
        if rule.id.startswith("skf."):
            assert rule.category is None and rule.profiles == ("skf",)


def test_each_engine_rule_fires(tmp_path):
    skill(tmp_path, "no-fm").write_text("# body only\n")
    skill(tmp_path, "nameless", "description: Validates things that need a long description here.")
    skill(tmp_path, "Bad_Slug", "description: tiny\nname: Bad_Slug\nextra: 1\ncompatibility: " + "c" * 501
          + "\nmetadata: [x]\nallowed-tools: [Read]")
    skill(tmp_path, "empty-desc", 'name: empty-desc\ndescription: ""')
    skill(tmp_path, "long", "name: long\ndescription: Use when " + "y" * 1020, "\n" + "w\n" * 600 + "[x](nope.md) [r](references/nope.md)\n\n")
    write(tmp_path / "skills" / "toolong" / "SKILL.md", "---\nname: " + "a" * 65 + "\ndescription: Use when a very long name is checked properly.\n---\n\nx")
    code, report = check_json(tmp_path, "skills")
    fired = set(rule_ids(report))
    engine = {r.id for r in sc.RULES if "parity" in r.profiles and not r.cross_skill} - {"body.max_tokens"}
    assert engine <= fired
    assert code == 1


def test_body_max_tokens_and_duplicates(tmp_path):
    for slug in ("one", "two"):
        skill(tmp_path, slug, "name: same\ndescription: Use when duplicates are detected across skill folders.",
              "\n" + "w " * 5001 + "\n")
    _, report = check_json(tmp_path, "skills")
    ids = rule_ids(report)
    assert ids.count("body.max_tokens") == 2 and ids.count("duplicates.name") == 2
    assert ids.count("duplicates.description") == 2
    dup = next(d for d in report["diagnostics"] if d["ruleId"] == "duplicates.name")
    assert list(dup) == ["ruleId", "severity", "message", "suggestion", "file", "line", "column"]


def test_score_algorithm():
    skills = [sc.Skill("c/s", "c", "s", "/x", "s/SKILL.md", "", "", {}, "", None, True)]
    diag = lambda rule, sev: {"ruleId": rule, "severity": sev, "file": "s/SKILL.md"}  # noqa: E731
    cases = [
        ([], 100),
        ([diag("description.use_when_phrase", "warn")], 85),
        ([diag("body.max_lines", "error")], 80),
        ([diag("frontmatter.unknown_fields", "warn"), diag("file.trailing_newline_single", "warn")], 80),
        ([diag("links.x", "warn")] * 3, 90),
        ([diag("duplicates.name", "warn")], 95),
        ([diag("plugin.rule", "error")], 90),
        ([diag("skf.description_angle_brackets", "error")], 100),
    ]
    for diags, expected in cases:
        score = sc.compute_scores(skills, diags)[0]
        assert score["score"] == expected
        assert all(isinstance(v, int) for v in score["breakdown"].values())
        assert list(score["breakdown"]) == ["frontmatter", "description", "body", "links", "file"]


def test_allowlist_and_rule_levels(tmp_path):
    skill(tmp_path, "warned", "name: warned\ndescription: Lacks the phrase but is long enough for the minimum.")
    cfg = write(tmp_path / "cfg.json", json.dumps({"rules": {"description.use_when_phrase": "error"}}))
    code, report = check_json(tmp_path, "skills", "--config", str(cfg))
    assert code == 1 and report["diagnostics"][0]["severity"] == "error"
    cfg.write_text(json.dumps({"allowlist": [f"{tmp_path.name}/warn*"]}))  # matched on the skill id
    code, report = check_json(tmp_path, "skills", "--config", str(cfg))
    assert code == 0 and report["diagnostics"] == [] and report["scores"][0]["score"] == 100
    cfg.write_text(json.dumps({"rules": {"description.use_when_phrase": "off"}}))
    assert check_json(tmp_path, "skills", "--config", str(cfg))[1]["diagnostics"] == []


def test_strict_turns_warnings_into_errors_and_fail_on_warning(tmp_path):
    skill(tmp_path, "warned", "name: warned\ndescription: Lacks the phrase but is long enough for the minimum.")
    assert check_json(tmp_path, "skills")[0] == 0
    assert check_json(tmp_path, "skills", "--fail-on-warning")[0] == 1
    code, report = check_json(tmp_path, "skills", "--strict")
    assert code == 1 and report["summary"] == {"skillCount": 1, "errorCount": 1, "warningCount": 0}


STAGED = "skills/proj/_bmad-output/.skf-stage/my-skill/SKILL.md"


def test_slug_comes_from_the_last_skills_segment_in_parity(tmp_path):
    path = write(tmp_path / STAGED, "---\nname: my-skill\ndescription: Use when a staged skill is checked in place by the forge.\n---\n\nx\n")
    _, report = check_json(tmp_path, str(path.parent))
    assert rule_ids(report) == ["frontmatter.name_matches_directory"]
    assert report["scores"][0]["skillId"] == f"{tmp_path.name}/proj"
    _, report = check_json(tmp_path, str(path.parent), "--skill-dir-name", "my-skill")
    assert report["diagnostics"] == [] and report["scores"][0]["skillId"] == f"{tmp_path.name}/my-skill"


# --------------------------------------------------------------------------- hostile and unusual YAML


GOOD = "Use when testing the thing that matters a lot here"


@pytest.mark.parametrize("char", ["\x1b", "\x0c", "\x7f", "\x92", "\ufffe", "\uffff", "\x01", "\x00"],
                         ids=["esc", "ff", "del", "c1", "fffe", "ffff", "soh", "nul"])
def test_control_characters_lint_like_the_yaml_package(tmp_path, char):
    skill(tmp_path, "ok", f"name: ok\ndescription: {GOOD}")
    skill(tmp_path, "ctl", f"name: ctl\ndescription: {GOOD} {char}tail\nfoo: 1")
    code, report = check_json(tmp_path, "skills")
    assert report["summary"]["skillCount"] == 2
    assert [(d["ruleId"], d["message"]) for d in report["diagnostics"]] == [
        ("frontmatter.unknown_fields", "unknown frontmatter field: foo")]  # NUL does not cut the block short
    assert code == 0


def test_alias_bomb_is_rejected_quickly_as_the_yaml_package_does(tmp_path):
    levels = "".join(f"a{i}: &a{i} [" + ", ".join([f"*a{i - 1}"] * 9) + "]\n" for i in range(1, 9))
    skill(tmp_path, "bomb", "name: bomb\na0: &a0 [" + ", ".join(['"lol"'] * 9) + "]\n" + levels + "description: *a8")
    skill(tmp_path, "ok", f"name: ok\ndescription: {GOOD}")
    started = time.monotonic()
    code, report = check_json(tmp_path, "skills")
    assert time.monotonic() - started < 5
    assert code == 1 and report["summary"]["skillCount"] == 2
    assert [(d["ruleId"], d["message"]) for d in report["diagnostics"]] == [(
        "frontmatter.required",
        "invalid YAML frontmatter: Excessive alias count indicates a resource exhaustion attack",
    )]


def test_recursive_alias_joins_like_array_join(tmp_path):
    skill(tmp_path, "rec", "name: rec\ndescription: &d [Use when recursion happens in a description list, *d]")
    code, report = check_json(tmp_path, "skills")
    assert code == 0 and report["diagnostics"] == []
    assert sc.js_string(sc.load_yaml("&d [a, [b, *d]]")) == "a,b,"
    path = skill(tmp_path / "fixit", "rec", "name: wrong\ndescription: " + GOOD + "\ntags: &t [a, *t]")
    fixed = fix(tmp_path / "fixit")
    assert fixed["filesUpdated"] == ["skills/rec/SKILL.md"] and b"name: rec\n" in path.read_bytes()


def test_huge_integers_are_javascript_numbers(tmp_path):
    skill(tmp_path, "big", "name: big\ndescription: 1" + "0" * 400)
    skill(tmp_path, "key", f"name: key\ndescription: {GOOD}\n1" + "0" * 400 + ": x\nlicense: " + "1" * 5000)
    code, report = check_json(tmp_path, "skills")
    assert code == 0
    assert [(d["file"], d["message"]) for d in report["diagnostics"]] == [
        ("skills/key/SKILL.md", "unknown frontmatter field: Infinity")]
    assert sc.js_number_string(10**400) == "Infinity" and sc.js_number_string(-(10**400)) == "-Infinity"
    assert sc.js_number_string(2**53 + 1) == "9007199254740992"


def test_surrogate_pair_escapes_join_into_one_character(tmp_path):
    skill(tmp_path, "emo", 'name: "emo-\\ud83d\\ude00"\ndescription: "Use when \\ud83d\\ude00 testing the thing that matters"')
    code, report = check_json(tmp_path, "skills")
    assert code == 1
    messages = {d["ruleId"]: d["message"] for d in report["diagnostics"]}
    assert messages["frontmatter.name_matches_directory"] == 'name "emo-\U0001F600" does not match directory "emo"'
    path = skill(tmp_path / "f", "short", 'name: short\ndescription: "Short \\ud83d\\ude00"')
    fixed = fix(tmp_path / "f", "--fix-description")
    assert all(f["applied"] for f in fixed["fixes"])
    assert "description: Use when short \U0001F600 Include clear triggers" in path.read_text(encoding="utf-8")


def test_an_anchor_may_be_defined_again(tmp_path):
    assert sc.load_yaml("a: &x 1\nb: &x 2\nc: *x") == {"a": 1, "b": 2, "c": 2}
    skill(tmp_path, "anchors", f"name: &n anchors\ndescription: {GOOD}\nmetadata:\n  a: &n x\n  b: *n")
    assert check_json(tmp_path, "skills")[1]["diagnostics"] == []


# --------------------------------------------------------------------------- discovery


def test_symlinked_skill_folder_is_checked_per_path_in_parity_and_once_in_skf(tmp_path):
    skill(tmp_path, "real", f"name: real\ndescription: {GOOD}")
    symlink_or_skip("real", tmp_path / "skills" / "alias", is_dir=True)
    code, report = check_json(tmp_path, "skills")
    assert report["summary"]["skillCount"] == 2 and code == 1  # fast-glob lists both paths
    assert ("skills/alias/SKILL.md", "frontmatter.name_matches_directory") in {
        (d["file"], d["ruleId"]) for d in report["diagnostics"]}
    code, out, err = run(["check", "skills", "--profile", "skf", "--format", "json"], tmp_path)
    report = json.loads(out)
    assert report["summary"]["skillCount"] == 1 and code == 0 and report["diagnostics"] == []
    assert [s["relativePath"] for s in report["scores"]] == ["skills/real/SKILL.md"]
    assert err == ("skf-skill-check: skills/alias/SKILL.md is the same file as skills/real/SKILL.md; "
                   "checked once (skf profile)\n")


def test_symlink_cycle_is_not_followed_forever(tmp_path):
    skill(tmp_path, "a", f"name: a\ndescription: {GOOD}")
    symlink_or_skip("..", tmp_path / "skills" / "a" / "loop", is_dir=True)
    started = time.monotonic()
    code, report = check_json(tmp_path, "skills")
    assert time.monotonic() - started < 5
    assert code == 0 and [s["relativePath"] for s in report["scores"]] == ["skills/a/SKILL.md"]


@pytest.mark.parametrize("pattern, found", [
    ("skills/b", False), ("**/b", False), ("skills/b/**", False), ("**/b/**", False),
    ("**/b*", True),  # a dynamic last segment does not stop the walk; no file matches it
    ("skills/[b]", True),
])
def test_exclude_that_matches_a_folder_prunes_it(tmp_path, pattern, found):
    skill(tmp_path, "a", f"name: a\ndescription: {GOOD}")
    skill(tmp_path, "b", f"name: b\ndescription: {GOOD} too")
    code, report = check_json(tmp_path, ".", "--exclude", pattern)
    assert [s["relativePath"] for s in report["scores"]] == ["skills/a/SKILL.md"] + (["skills/b/SKILL.md"] * found)


@pytest.mark.parametrize("pattern", ["**/!(x)/SKILL.md", "**/+(a|b)/SKILL.md", "**/@(a)/SKILL.md", "**/(a|b)/SKILL.md"])
def test_extglobs_are_refused(tmp_path, pattern):
    skill(tmp_path, "a")
    for flag in ("--include", "--exclude"):
        code, out, err = run(["check", ".", flag, pattern], tmp_path)
        assert (code, out) == (2, "") and f'Unsupported {flag[2:]} pattern "{pattern}"' in err


@pytest.mark.parametrize("pattern, matches", [
    ("skills/a{1..3}/SKILL.md", ["a1", "a2", "a3"]),
    ("skills/a{3..1..2}/SKILL.md", ["a1", "a3"]),
    ("skills/{a..b}1/SKILL.md", ["a1", "b1"]),
    ("skills/[a-z][0-9]/SKILL.md", ["a1", "a2", "a3", "b1"]),
    ("skills//a1/SKILL.md", ["a1"]),
    ("skills/[z-a]1/SKILL.md", []),
])
def test_glob_ranges_classes_and_slashes(tmp_path, pattern, matches):
    for slug in ("a1", "a2", "a3", "b1"):
        skill(tmp_path, slug)
    code, report = check_json(tmp_path, ".", "--include", pattern)
    assert [s["relativePath"] for s in report["scores"]] == [f"skills/{m}/SKILL.md" for m in matches]


def test_posix_classes_are_refused_in_include_and_exclude_only(tmp_path):
    skill(tmp_path, "a")
    for flag in ("--include", "--exclude"):
        code, out, err = run(["check", ".", flag, "**/[[:alpha:]]/SKILL.md"], tmp_path)
        assert (code, out) == (2, "") and "POSIX classes" in err
    assert sc.glob_match("cat/a1", "cat/[[:alpha:]][[:digit:]]") and not sc.glob_match("cat/11", "cat/[[:alpha:]]1")


def test_brace_range_past_the_limit_is_refused(tmp_path):
    skill(tmp_path, "a")
    code, out, err = run(["check", ".", "--include", "skills/{1..5000}/SKILL.md"], tmp_path)
    assert (code, out) == (2, "") and "exceeds range limit" in err


@pytest.mark.skipif(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0),
                    reason="needs POSIX permissions that bind the user")
def test_unreadable_folder_stops_parity_and_is_reported_in_skf(tmp_path):
    skill(tmp_path, "ok", f"name: ok\ndescription: {GOOD}")
    locked = tmp_path / "skills" / "locked"
    write(locked / "inner" / "SKILL.md", f"---\nname: inner\ndescription: {GOOD}\n---\n")
    locked.chmod(0)
    try:
        code, out, err = run(["check", "skills", "--format", "json"], tmp_path)
        assert (code, out) == (2, "") and err == f"EACCES: permission denied, scandir '{locked}'\n"
        code, out, err = run(["check", "skills", "--format", "json", "--profile", "skf"], tmp_path)
        report = json.loads(out)
        assert code == 1 and report["summary"]["skillCount"] == 1
        assert [(d["ruleId"], d["file"]) for d in report["diagnostics"]] == [("skf.unreadable_path", "skills/locked")]
        assert err == "skf-skill-check: cannot read skills/locked: Permission denied\n"
    finally:
        locked.chmod(0o755)


@pytest.mark.skipif(sys.platform != "linux", reason="needs a file system that takes any bytes as a name")
def test_name_that_is_not_utf8_is_skipped_with_a_warning(tmp_path):
    skill(tmp_path, "ok", f"name: ok\ndescription: {GOOD}")
    bad = os.path.join(os.fsencode(tmp_path / "skills"), b"bad\xff")
    os.makedirs(bad)
    with open(os.path.join(bad, b"SKILL.md"), "wb") as handle:
        handle.write(b"---\nname: bad\n---\n")
    code, out, err = run(["check", "skills", "--format", "json"], tmp_path)
    assert code == 0 and json.loads(out)["summary"]["skillCount"] == 1
    assert err == "skf-skill-check: skipped bad\ufffd: the name is not valid UTF-8\n"


@pytest.mark.parametrize("profile", ["parity", "skf"])
def test_missing_roots_and_diff_targets(tmp_path, profile):
    skill(tmp_path, "a")
    cfg = write(tmp_path / "c.json", json.dumps({"roots": ["skills", "gone"]}))
    code, out, err = run(["check", "--config", str(cfg), "--profile", profile, "--format", "json"], tmp_path)
    code_diff, out_diff, err_diff = run(["diff", "skills", "gone", "--profile", profile], tmp_path)
    if profile == "skf":
        assert (code, out, err) == (2, "", "Target not found: gone\n")
        assert (code_diff, out_diff, err_diff) == (2, "", "Target not found: gone\n")
    else:  # 1.2.0 skips a missing root
        assert code == 0 and json.loads(out)["summary"]["skillCount"] == 1
        assert code_diff == 0 and "Only in skills: 0 diagnostic(s)" in out_diff


# --------------------------------------------------------------------------- links


def test_unc_and_drive_link_targets_are_reported_without_a_lookup(tmp_path, monkeypatch):
    skill(tmp_path, "a", f"name: a\ndescription: {GOOD}",
          body="\n# A\n\n[x](\\\\host\\share\\x.md) [y](C:\\docs\\y.md) [z](c:/z.md) [w](\\w.md)\n")
    probed: list[str] = []
    real_exists = os.path.exists
    monkeypatch.setattr(os.path, "exists", lambda p: probed.append(str(p)) or real_exists(p))
    code, report = check_json(tmp_path, "skills")
    assert [d["message"].split(": ", 1)[1] for d in report["diagnostics"]] == [
        "\\\\host\\share\\x.md", "C:\\docs\\y.md", "c:/z.md", "\\w.md"]
    assert not [p for p in probed if "host" in p or "docs" in p or "z.md" in p or "w.md" in p]


def test_link_positions_are_computed_in_linear_time(tmp_path):
    lines = [f"line {i} [l{i}](missing-{i}.md)" for i in range(20000)]
    skill(tmp_path, "a", f"name: a\ndescription: {GOOD}", body="\n" + "\r\n".join(lines) + "\n")
    started = time.monotonic()
    code, report = check_json(tmp_path, "skills")
    assert time.monotonic() - started < 20
    positions = [(d["line"], d["column"]) for d in report["diagnostics"] if d["ruleId"].startswith("links.")]
    assert len(positions) == 20000 and positions[0] == (6, 8) and positions[-1] == (20005, 12)


# --------------------------------------------------------------------------- the skf profile


def test_skf_profile_takes_the_slug_from_the_skill_folder(tmp_path):
    path = write(tmp_path / STAGED, "---\nname: my-skill\ndescription: Use when a staged skill is checked in place by the forge.\n---\n\nx\n")
    _, report = check_json(tmp_path, str(path.parent), "--profile", "skf")
    assert report["diagnostics"] == []
    assert report["scores"][0]["skillId"] == ".skf-stage/my-skill"
    assert report["tool"] == {"name": "skf-skill-check", "version": report["tool"]["version"],
                              "parity": "skill-check@1.2.0", "profile": "skf"}


def test_skf_profile_field_order_is_key_aware(tmp_path):
    skill(tmp_path, "keyed", "display_name: K\ndescription: Use when field order is read from the keys, not text.\nname: keyed")
    skill(tmp_path, "texty", "metadata:\n  short-description: x\nname: texty\ndescription: Use when a substring fools the text search here.")
    _, parity = check_json(tmp_path, "skills", "--known-field", "display_name")
    _, skf = check_json(tmp_path, "skills", "--profile", "skf", "--known-field", "display_name")
    by_file = lambda r: {(d["file"].split("/")[1], d["ruleId"]) for d in r["diagnostics"]}  # noqa: E731
    assert ("texty", "frontmatter.field_order") in by_file(parity)
    assert ("keyed", "frontmatter.field_order") not in by_file(parity)
    assert ("keyed", "frontmatter.field_order") in by_file(skf)
    assert ("texty", "frontmatter.field_order") not in by_file(skf)


def test_skf_profile_flags_crlf_double_newline(tmp_path):
    path = skill(tmp_path, "crlf")
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n") + b"\r\n")
    assert check_json(tmp_path, "skills")[1]["diagnostics"] == []
    assert rule_ids(check_json(tmp_path, "skills", "--profile", "skf")[1]) == ["file.trailing_newline_single"]


def test_skf_profile_skips_links_in_code_spans_and_reads_dot_references(tmp_path):
    skill(tmp_path, "links", body="\nSee `[x](missing.md)` and [r](./references/gone.md).\n")
    _, parity = check_json(tmp_path, "skills")
    _, skf = check_json(tmp_path, "skills", "--profile", "skf")
    assert rule_ids(parity) == ["links.local_markdown_resolves", "links.local_markdown_resolves"]
    assert rule_ids(skf) == ["links.references_resolve"]


def test_skf_profile_known_fields_and_known_field_flag(tmp_path):
    skill(tmp_path, "harness", "name: harness\ndescription: Use when harness fields are present in frontmatter.\n"
          "disable-model-invocation: true\nargument-hint: x\nallowed_tools: Read")
    _, parity = check_json(tmp_path, "skills")
    assert parity["diagnostics"][0]["message"] == (
        "unknown frontmatter fields: disable-model-invocation, argument-hint, allowed_tools")
    _, skf = check_json(tmp_path, "skills", "--profile", "skf")
    assert skf["diagnostics"][0]["message"] == "unknown frontmatter field: allowed_tools"
    assert check_json(tmp_path, "skills", "--profile", "skf", "--known-field", "allowed_tools")[1]["diagnostics"] == []
    cfg = write(tmp_path / "c.json", json.dumps({"frontmatter": {"extraKnownFields": ["allowed_tools"]}}))
    assert check_json(tmp_path, "skills", "--config", str(cfg), "--profile", "skf")[1]["diagnostics"] == []
    # 1.2.0 has no frontmatter key, so the parity profile rejects it as 1.2.0 does.
    code, out, err = run(["check", "skills", "--config", str(cfg), "--format", "json"], tmp_path)
    assert (code, out) == (2, "")
    assert err == f'Invalid config ({cfg}): unknown key "frontmatter"\n'


@pytest.mark.parametrize("name", ["My-Skill", "a--b", "-lead", "trail-", "a_b", "a.b", "a b"])
def test_skf_profile_name_rule_rejects_what_skills_ref_rejects(tmp_path, name):
    skill(tmp_path, name, f"name: '{name}'\ndescription: Use when the skills-ref name rule is checked here.")
    code, report = check_json(tmp_path, "skills", "--profile", "skf")
    assert rule_ids(report) == ["frontmatter.name_slug_format"] and code == 1


def test_skf_profile_compares_names_after_nfkc(tmp_path):
    nfd = "cafe\u0301"  # a decomposed name, as macOS writes it, in a folder spelled composed
    skill(tmp_path, "caf\u00e9", f'name: "{nfd}"\ndescription: Use when a decomposed name sits in a composed folder.')
    assert rule_ids(check_json(tmp_path, "skills")[1]) == [
        "frontmatter.name_matches_directory", "frontmatter.name_slug_format"]
    assert check_json(tmp_path, "skills", "--profile", "skf")[1]["diagnostics"] == []


def test_diff_matches_on_rule_and_message(tmp_path):
    for side, name in (("a", "wrong"), ("b", "other")):
        write(tmp_path / side / "skills" / "x" / "SKILL.md", f"---\nname: {name}\ndescription: Short and shared.\n---\n")
    code, out, _ = run(["diff", "a", "b", "--format", "json"], tmp_path)
    data = json.loads(out)
    assert code == 0 and data["counts"] == {"onlyA": 1, "onlyB": 1, "shared": 2}
    assert data["onlyA"][0]["message"] == 'name "wrong" does not match directory "x"'
    assert data["onlyB"][0]["message"] == 'name "other" does not match directory "x"'
    assert [d["file"] for d in data["shared"]] == ["a/skills/x/SKILL.md"] * 2  # shared copies come from a


def test_skf_angle_brackets_rule_has_no_score_weight(tmp_path):
    skill(tmp_path, "angles", "name: angles\ndescription: Use when a <placeholder> sits in the description text.")
    assert check_json(tmp_path, "skills")[1]["diagnostics"] == []
    code, report = check_json(tmp_path, "skills", "--profile", "skf")
    assert rule_ids(report) == ["skf.description_angle_brackets"] and code == 1
    assert "2 angle bracket(s)" in report["diagnostics"][0]["message"]
    assert report["scores"][0]["score"] == 100


def test_skf_profile_name_rule_follows_skills_ref(tmp_path):
    skill(tmp_path, "café", "name: café\ndescription: Use when a Unicode name is checked by the skills-ref rule.")
    assert rule_ids(check_json(tmp_path, "skills")[1]) == ["frontmatter.name_slug_format"]
    assert check_json(tmp_path, "skills", "--profile", "skf")[1]["diagnostics"] == []


def test_skf_profile_body_suggestion_and_missing_target(tmp_path):
    skill(tmp_path, "big", body="\n" + "x\n" * 600)
    _, report = check_json(tmp_path, "skills", "--profile", "skf")
    assert "skf-shard-body.py" in report["diagnostics"][0]["suggestion"]
    code, out, err = run(["check", "nowhere", "--profile", "skf", "--format", "json"], tmp_path)
    assert code == 2 and out == "" and "Target not found" in err
    code, report = check_json(tmp_path, "nowhere")
    assert code == 0 and report["summary"]["skillCount"] == 0


# --------------------------------------------------------------------------- --fix (units)


def fix(root: Path, *args: str) -> dict:
    code, out, err = run(["check", "skills", "--fix", "--format", "json", *args], root)
    assert out, err
    return json.loads(out)


FM = "name: {}\ndescription: Use when the frontmatter of a skill must be fixed by the tool."


@pytest.mark.parametrize("before, after", [
    ("---\nname: wrong\ndescription: Use when the frontmatter of a skill must be fixed by the tool.\n---\n\n# B\n",
     "---\nname: fixme\ndescription: Use when the frontmatter of a skill must be fixed by the tool.\n---\n\n# B\n"),
    ("---\n# keep me\nname: wrong # was wrong\ndescription: Use when the frontmatter of a skill must be fixed by the tool.\n---\n\n# B\n",
     "---\n# keep me\nname: fixme # was wrong\ndescription: Use when the frontmatter of a skill must be fixed by the tool.\n---\n\n# B\n"),
    ("---\nname: 'Wrong One'\ndescription: >\n  Use when a folded description\n  is kept as it was written.\n---\n# B\n",
     "---\nname: fixme\ndescription: >\n  Use when a folded description\n  is kept as it was written.\n---\n# B\n"),
    ("---\ndescription: Use when the frontmatter of a skill must be fixed by the tool.\nlicense: MIT\nname: fixme\n---\n\n# B\n",
     "---\nname: fixme\ndescription: Use when the frontmatter of a skill must be fixed by the tool.\nlicense: MIT\n---\n\n# B\n"),
    ("---\ndescription: Use when the frontmatter of a skill must be fixed by the tool.\n---\n\n# B\n",
     "---\nname: fixme\ndescription: Use when the frontmatter of a skill must be fixed by the tool.\n---\n\n# B\n"),
    ("---\nname:\ndescription: Use when the frontmatter of a skill must be fixed by the tool.\n---\n\n# B",
     "---\nname: fixme\ndescription: Use when the frontmatter of a skill must be fixed by the tool.\n---\n\n# B\n"),
    ("---\r\nname: wrong\r\ndescription: Use when the frontmatter of a skill must be fixed by the tool.\r\n---\r\n\r\n# B\r\n\r\n",
     "---\r\nname: fixme\r\ndescription: Use when the frontmatter of a skill must be fixed by the tool.\r\n---\r\n\r\n# B\r\n\r\n"),
    ("# body only\n", "---\nname: fixme\n---\n\n# body only\n"),
    ("---\n\n---\n\n# B\n", "---\nname: fixme\n---\n\n# B\n"),
    ("---\nname: wrong # keep this note\n\ndescription: Use when a blank line follows the name key in the frontmatter.\n---\n\n# B\n",
     "---\nname: fixme # keep this note\n\ndescription: Use when a blank line follows the name key in the frontmatter.\n---\n\n# B\n"),
    ("---\r\ndescription: Use when a CRLF file has no name key in its frontmatter yet.\r\n---\r\n\r\n# B\r\n",
     "---\r\nname: fixme\r\ndescription: Use when a CRLF file has no name key in its frontmatter yet.\r\n---\r\n\r\n# B\r\n"),
    ("---\nname: fixme\ndescription: Use when the frontmatter of a skill must be fixed by the tool.\n---\n\n# B\n\n\n",
     "---\nname: fixme\ndescription: Use when the frontmatter of a skill must be fixed by the tool.\n---\n\n# B\n"),
    ("---\nname: Fix_Me\ndescription: Use when the frontmatter of a skill must be fixed by the tool.\n---\n\n# B\n",
     "---\nname: fixme\ndescription: Use when the frontmatter of a skill must be fixed by the tool.\n---\n\n# B\n"),
], ids=["name", "comments-kept", "folded-kept", "order", "name-missing", "name-empty-and-newline", "crlf", "no-frontmatter",
        "empty-frontmatter", "blank-line-after-name", "crlf-name-inserted", "trailing-many", "slug"])
def test_fix_is_surgical_and_byte_exact(tmp_path, before, after):
    path = write(tmp_path / "skills" / "fixme" / "SKILL.md", before)
    report = fix(tmp_path)
    assert path.read_bytes().decode("utf-8") == after
    assert report["filesUpdated"] == ["skills/fixme/SKILL.md"]
    assert all(f["applied"] for f in report["fixes"] if not f["ruleId"].startswith("frontmatter.description")), report["fixes"]
    if "\r\n" not in before:
        assert b"\r\n" not in path.read_bytes()
    again = fix(tmp_path)
    assert again["filesUpdated"] == [] and path.read_bytes().decode("utf-8") == after


def test_fix_inserts_a_missing_description_after_name(tmp_path):
    path = write(tmp_path / "skills" / "fixme" / "SKILL.md", "---\nname: fixme\nlicense: MIT\n---\n\n# B\n")
    report = fix(tmp_path, "--fix-description")
    assert path.read_bytes().decode("utf-8") == (
        "---\nname: fixme\ndescription: Use when fixme should be selected for a task based on explicit user intent"
        " and clear context.\nlicense: MIT\n---\n\n# B\n")
    assert [(f["ruleId"], f["applied"]) for f in report["fixes"]] == [("frontmatter.description_required", True)]


@pytest.mark.parametrize("content", [
    '---\n{name: wrong, description: "Use when a flow mapping holds the frontmatter of this skill."}\n---\n\n# B\n',
    "---\nname: &n wrong\ndescription: Use when an anchor on the name is reused by another key here.\n"
    "metadata:\n  title: *n\n---\n\n# B\n",
], ids=["flow-mapping", "anchored-name"])
def test_fix_refuses_an_edit_it_cannot_parse_back(tmp_path, content):
    path = write(tmp_path / "skills" / "fixme" / "SKILL.md", content)
    report = fix(tmp_path)
    assert path.read_bytes() == content.encode("utf-8") and report["filesUpdated"] == []
    assert [(f["applied"], f["reason"]) for f in report["fixes"]] == [
        (False, "the edit could not be verified by parsing it back; the file is kept as is")]


@pytest.mark.parametrize("corrupt", [
    lambda text: text.replace("# B", "# C"),
    lambda text: text.replace("name: fixme", "name: fixmf"),
    lambda text: text.replace("license: MIT\n", ""),
    lambda text: text.replace("description: Use when", "description: Used when"),
], ids=["body", "name", "other-key", "description"])
def test_parse_back_guard_catches_each_kind_of_bad_edit(tmp_path, monkeypatch, corrupt):
    """Each check of the guard on its own: a faulty editor must never reach the disk."""
    content = "---\nname: wrong\ndescription: Short one.\nlicense: MIT\n---\n\n# B\n"
    path = write(tmp_path / "skills" / "fixme" / "SKILL.md", content)
    render = sc.FrontmatterEditor.render
    monkeypatch.setattr(sc.FrontmatterEditor, "render", lambda self: corrupt(render(self)))
    report = fix(tmp_path, "--fix-description")
    assert path.read_bytes() == content.encode("utf-8") and report["filesUpdated"] == []
    assert all(not f["applied"] and "parsing it back" in f["reason"] for f in report["fixes"])


def test_parse_back_guard_checks_the_field_order_it_claims(tmp_path, monkeypatch):
    content = "---\ndescription: Use when the frontmatter of a skill must be fixed by the tool.\nname: fixme\n---\n\n# B\n"
    path = write(tmp_path / "skills" / "fixme" / "SKILL.md", content)
    monkeypatch.setattr(sc.FrontmatterEditor, "render", lambda self: content.replace("---\n", "---\n# note\n", 1))
    report = fix(tmp_path)
    assert [(f["ruleId"], f["applied"], f.get("reason")) for f in report["fixes"]] == [
        ("frontmatter.field_order", False, "moving the name key did not fix the order")]


def test_skf_profile_fixes_a_crlf_double_newline(tmp_path):
    path = write(tmp_path / "skills" / "crlf" / "SKILL.md", "---\r\nname: crlf\r\ndescription: Use when CRLF files"
                 " end in two line breaks after the body text.\r\n---\r\n\r\n# B\r\n\r\n")
    report = fix(tmp_path, "--profile", "skf")
    assert path.read_bytes().endswith(b"# B\r\n") and not path.read_bytes().endswith(b"\r\n\r\n")
    assert report["fixes"] == [{"ruleId": "file.trailing_newline_single", "file": "skills/crlf/SKILL.md", "applied": True}]


def test_fix_never_touches_description_without_the_flag(tmp_path):
    path = skill(tmp_path, "desc", "name: desc\ndescription: Tiny.")
    original = path.read_bytes()
    report = fix(tmp_path)
    assert path.read_bytes() == original and report["filesUpdated"] == []
    assert {f["ruleId"]: f["applied"] for f in report["fixes"]} == {
        "description.use_when_phrase": False, "description.min_recommended_length": False}
    assert all("--fix-description" in f["reason"] for f in report["fixes"])
    report = fix(tmp_path, "--fix-description")
    text = path.read_text(encoding="utf-8")
    assert "description: Use when tiny. Include clear triggers, constraints, and expected outcomes.\n" in text
    assert report["diagnostics"] == [] and all(f["applied"] for f in report["fixes"])


def test_fix_description_keeps_a_block_scalar_header(tmp_path):
    path = skill(tmp_path, "blocky", "name: blocky\ndescription: >\n  Validates frontmatter\n  across files before they ship.")
    fix(tmp_path, "--fix-description")
    assert path.read_text(encoding="utf-8").startswith(
        "---\nname: blocky\ndescription: >\n  Use when validates frontmatter across files before they ship.\n---")


@pytest.mark.parametrize("content, reason", [
    ("---\nname: bad\nname: twice\ndescription: x\n---\n\n# B\n", "not valid YAML"),
    ("﻿---\nname: fixme\ndescription: Use when a byte order mark hides the frontmatter.\n---\n", "byte order mark"),
    ("---\nname: fixme\ndescription: never closed\n\n# B\n", "not closed"),
    ("---\n- a list\n---\n\n# B\n", "not a YAML mapping"),
], ids=["invalid-yaml", "bom", "unclosed", "list"])
def test_fix_keeps_frontmatter_it_cannot_parse(tmp_path, content, reason):
    path = write(tmp_path / "skills" / "fixme" / "SKILL.md", content)
    report = fix(tmp_path, "--fix-description")
    assert path.read_bytes() == content.encode("utf-8")
    entry = next(f for f in report["fixes"] if f["ruleId"] == "frontmatter.required")
    assert entry["applied"] is False and reason in entry["reason"]


def test_fix_refuses_invalid_utf8(tmp_path):
    path = write(tmp_path / "skills" / "fixme" / "SKILL.md", b"---\nname: wrong\ndescription: x\xff\n---\n")
    report = fix(tmp_path)
    assert path.read_bytes() == b"---\nname: wrong\ndescription: x\xff\n---\n"
    assert all(not f["applied"] and "UTF-8" in f["reason"] for f in report["fixes"])


def test_fix_write_is_atomic(tmp_path, monkeypatch):
    path = skill(tmp_path, "fixme", FM.format("wrong"))
    os.chmod(path, 0o640)
    original = path.read_bytes()

    def boom(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr(sc.os, "replace", boom)
    report = fix(tmp_path)
    assert path.read_bytes() == original
    assert not list(path.parent.glob("*.skf-tmp"))
    assert report["filesUpdated"] == [] and "write failed" in report["fixes"][0]["reason"]
    monkeypatch.undo()
    fix(tmp_path)
    assert b"name: fixme\n" in path.read_bytes() and not list(path.parent.glob("*.skf-tmp"))
    if os.name != "nt":
        assert stat.S_IMODE(path.stat().st_mode) == 0o640


def test_fix_retries_a_windows_permission_error(tmp_path, monkeypatch):
    path = skill(tmp_path, "fixme", FM.format("wrong"))
    real_replace, calls = os.replace, []

    def flaky(src, dst):
        calls.append(src)
        if len(calls) == 1:
            raise PermissionError("[WinError 5] Access is denied")
        real_replace(src, dst)

    monkeypatch.setattr(sc, "_IS_WINDOWS", True)
    monkeypatch.setattr(sc.os, "replace", flaky)
    fix(tmp_path)
    assert len(calls) == 2 and b"name: fixme" in path.read_bytes()


def test_fix_scalars_are_quoted_when_plain_would_not_read_back(tmp_path):
    for slug in ("123", "true", "null", "1e3", "-x", "a: b", "x #y"):
        assert sc.load_yaml(f"k: {sc.render_scalar(slug)}") == {"k": slug}
    assert sc.render_scalar("my-skill") == "my-skill"
    path = skill(tmp_path, "123", FM.format("wrong"))
    fix(tmp_path)
    assert 'name: "123"\n' in path.read_text(encoding="utf-8")


def test_fix_reports_in_json_order(tmp_path):
    skill(tmp_path, "fixme", FM.format("wrong")).write_text(
        "---\ndescription: Tiny.\nname: wrong\n---\n\n# B", encoding="utf-8")
    report = fix(tmp_path)
    assert list(report)[-3:] == ["fixes", "filesUpdated", "tool"]
    assert [f["ruleId"] for f in report["fixes"]] == [
        "frontmatter.name_matches_directory", "description.use_when_phrase", "description.min_recommended_length",
        "frontmatter.field_order", "file.trailing_newline_single"]


# --------------------------------------------------------------------------- --fix: where and how it writes


def symlink_or_skip(target: str, link: Path, is_dir: bool = False) -> None:
    """A relative link, written with the platform's separator (Windows leaves a
    target spelled with / unresolved), or a skip where links cannot be made."""
    link.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.symlink(target.replace("/", os.sep), link, target_is_directory=is_dir)
    except (OSError, NotImplementedError) as exc:  # Windows without the symlink privilege
        pytest.skip(f"symlinks are not available here: {exc}")


NEEDS_FIX = "---\nname: {}\ndescription: Use when the frontmatter of a skill must be fixed by the tool.\n---\n\n# B\n\n\n"


def test_fix_ignores_a_planted_temp_file_symlink(tmp_path):
    victim = write(tmp_path / "home" / "victim.txt", "precious user data\n")
    path = write(tmp_path / "repo" / "skills" / "evil" / "SKILL.md", NEEDS_FIX.format("evil"))
    for name in ("SKILL.md.skf-tmp", "SKILL.md.tmp", ".SKILL.md.skf-tmp"):
        symlink_or_skip("../../../home/victim.txt", path.parent / name)
    report = fix(tmp_path / "repo")
    assert victim.read_bytes() == b"precious user data\n"
    assert not path.is_symlink() and path.read_bytes().endswith(b"# B\n")
    assert report["filesUpdated"] == ["skills/evil/SKILL.md"]
    assert sorted(p.name for p in path.parent.iterdir()) == [".SKILL.md.skf-tmp", "SKILL.md", "SKILL.md.skf-tmp", "SKILL.md.tmp"]


def test_fix_writes_through_a_symlinked_skill_file(tmp_path):
    store = write(tmp_path / "store" / "linked.md", NEEDS_FIX.format("linked"))
    link = tmp_path / "skills" / "linked" / "SKILL.md"
    symlink_or_skip("../../store/linked.md", link)
    code, out, _ = run(["check", ".", "--fix", "--format", "json"], tmp_path)
    report = json.loads(out)
    assert link.is_symlink() and os.readlink(link) == os.path.join("..", "..", "store", "linked.md")
    assert store.read_bytes().endswith(b"# B\n") and not store.read_bytes().endswith(b"\n\n")
    assert report["filesUpdated"] == ["skills/linked/SKILL.md"] and code == 0


def test_fix_never_writes_outside_the_scanned_root(tmp_path):
    store = write(tmp_path / "store" / "linked.md", NEEDS_FIX.format("linked"))
    symlink_or_skip("../../store/linked.md", tmp_path / "skills" / "linked" / "SKILL.md")
    victim = write(tmp_path / "other" / "skills" / "victim" / "SKILL.md", NEEDS_FIX.format("wrong-name"))
    symlink_or_skip("../other", tmp_path / "skills" / "up", is_dir=True)
    before = {p: p.read_bytes() for p in (store, victim)}
    report = fix(tmp_path)
    assert {p: p.read_bytes() for p in before} == before
    assert report["filesUpdated"] == []
    reasons = {(f["file"], f["applied"], f.get("reason")) for f in report["fixes"]}
    outside = "its real path is outside the scanned root; the file is kept as is"
    assert reasons == {
        ("skills/linked/SKILL.md", False, outside),
        ("skills/up/skills/victim/SKILL.md", False, outside),
    }


@pytest.mark.skipif(os.name == "nt", reason="POSIX file modes")
@pytest.mark.parametrize("mode", [0o664, 0o755, 0o600])
def test_fix_keeps_the_file_mode_whatever_the_umask(tmp_path, mode):
    path = write(tmp_path / "skills" / "fixme" / "SKILL.md", NEEDS_FIX.format("fixme"))
    os.chmod(path, mode)
    old = os.umask(0o077)
    try:
        report = fix(tmp_path)
    finally:
        os.umask(old)
    assert report["filesUpdated"] == ["skills/fixme/SKILL.md"]
    assert stat.S_IMODE(path.stat().st_mode) == mode


@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root can write a read-only file")
def test_fix_refuses_a_read_only_file(tmp_path):
    path = write(tmp_path / "skills" / "fixme" / "SKILL.md", NEEDS_FIX.format("fixme"))
    original = path.read_bytes()
    os.chmod(path, 0o444)
    try:
        report = fix(tmp_path)
    finally:
        os.chmod(path, 0o644)
    assert path.read_bytes() == original and report["filesUpdated"] == []
    assert report["fixes"] == [{"ruleId": "file.trailing_newline_single", "file": "skills/fixme/SKILL.md",
                                "applied": False, "reason": "the file is read-only; it is kept as is"}]


def test_report_path_write_ignores_a_planted_temp_file(tmp_path):
    skill(tmp_path, "ok")
    victim = write(tmp_path / "victim.txt", "keep\n")
    symlink_or_skip("../victim.txt", tmp_path / "out" / "report.json.skf-tmp")
    cfg = write(tmp_path / "c.json", json.dumps({"output": {"reportPath": "out/report.json"}}))
    code, out, _ = run(["check", "skills", "--config", str(cfg), "--format", "json"], tmp_path)
    assert code == 0 and victim.read_text(encoding="utf-8") == "keep\n"
    assert (tmp_path / "out" / "report.json").read_text(encoding="utf-8") == out


# --------------------------------------------------------------------------- formats, commands, exit codes


def test_check_json_without_fix_has_empty_fix_lists(tmp_path):
    skill(tmp_path, "ok")
    code, report = check_json(tmp_path, "skills")
    assert code == 0 and report["fixes"] == [] and report["filesUpdated"] == []
    assert list(report) == ["summary", "diagnostics", "metadata", "scores", "fixes", "filesUpdated", "tool"]


def test_sarif_shape(tmp_path):
    skill(tmp_path, "bad", "name: wrong\ndescription: x")
    code, out, _ = run(["check", "skills", "--format", "sarif"], tmp_path)
    data = json.loads(out)
    assert code == 1 and data["version"] == "2.1.0"
    driver = data["runs"][0]["tool"]["driver"]
    assert driver["name"] == "skf-skill-check" and {r["id"] for r in driver["rules"]} == {
        r["ruleId"] for r in data["runs"][0]["results"]}
    result = data["runs"][0]["results"][0]
    assert result["level"] in ("error", "warning")
    assert result["locations"][0]["physicalLocation"]["artifactLocation"]["uri"] == "skills/bad/SKILL.md"


def test_text_format(tmp_path):
    skill(tmp_path, "bad", "name: wrong\ndescription: Use when the text format prints this skill's findings.")
    code, out, _ = run(["check", "skills", "--format", "text"], tmp_path)
    assert code == 1 and "frontmatter.name_matches_directory" in out and "Score " in out


def test_diff_json(tmp_path):
    skill(tmp_path / "a", "x", "name: x\ndescription: tiny")
    skill(tmp_path / "b", "x", "name: x\ndescription: Use when the second copy is longer and phrased right.")
    code, out, _ = run(["diff", "a", "b", "--format", "json"], tmp_path)
    data = json.loads(out)
    assert code == 0 and data["counts"] == {"onlyA": 2, "onlyB": 0, "shared": 0}
    assert [d["ruleId"] for d in data["onlyA"]] == ["description.min_recommended_length", "description.use_when_phrase"]
    assert list(data) == ["a", "b", "counts", "onlyA", "onlyB", "shared", "tool"]


def test_rules_command(tmp_path):
    code, out, _ = run(["rules"], tmp_path)
    assert code == 0 and out.count(" [fixable]") == 9
    assert len([line for line in out.splitlines() if line.startswith("  ") and not line.startswith("   ")]) == 20
    code, out, _ = run(["rules", "--format", "json", "--profile", "skf"], tmp_path)
    data = json.loads(out)["rules"]
    assert len(data) == 24 and {r["id"] for r in data if r["crossSkill"]} == {
        "duplicates.name", "duplicates.description", "skf.unreadable_path"}
    code, out, err = run(["rules", "nope"], tmp_path)
    assert code == 2 and out == "" and "Unknown rule: nope" in err


@pytest.mark.parametrize("rule_id, profile, found", [
    ("skf.description_angle_brackets", "parity", False),
    ("skf.description_angle_brackets", "skf", True),
    ("duplicates.name", "parity", False),  # 1.2.0 looks among its 20 core rules only
    ("frontmatter.name_required", "skf", True),
])
def test_rules_lookup_honours_the_profile(tmp_path, rule_id, profile, found):
    code, out, err = run(["rules", rule_id, "--profile", profile], tmp_path)
    if found:
        assert code == 0 and out.startswith(rule_id + "\n") and err == ""
    else:
        assert (code, out, err) == (2, "", f"Unknown rule: {rule_id}\n")


@pytest.mark.parametrize("args, message", [
    (["check", ".", "--strict", "--lenient"], "Cannot use --strict and --lenient together."),
    (["check", ".", "--max-body-lines", "-3"], 'Expected a positive number, got "-3".'),
    (["check", ".", "--fix-description"], "--fix-description requires --fix."),
    (["check", ".", "--format", "html"], "invalid choice"),
    (["check", ".", "--config", "nope.json"], "Config file not found"),
    (["bogus-flag-only", "--nope"], "unrecognized arguments"),
])
def test_usage_errors_exit_2_with_nothing_on_stdout(tmp_path, args, message):
    code, out, err = run(args, tmp_path)
    assert code == 2 and out == "" and message in err


def test_internal_error_exits_2(tmp_path, monkeypatch):
    monkeypatch.setattr(sc, "analyze", lambda config: 1 / 0)
    code, out, err = run(["check", "."], tmp_path)
    assert code == 2 and out == "" and "internal error" in err


def test_root_forms_and_ignored_security_flags(tmp_path):
    skill(tmp_path, "ok")
    for args in (["skills", "--format", "json"], ["--format", "json"],
                 ["check", "skills", "--format", "json", "--no-security-scan", "--skip-security"]):
        code, out, _ = run(args, tmp_path)
        assert code == 0 and json.loads(out)["summary"]["skillCount"] == 1


def test_stray_config_is_ignored_without_the_flag(tmp_path):
    skill(tmp_path, "ok")
    write(tmp_path / "skill-check.config.json", json.dumps({"rules": {"frontmatter.required": "warn"}, "bogus": 1}))
    assert check_json(tmp_path, "skills")[0] == 0


def test_config_plugins_and_report_path(tmp_path):
    skill(tmp_path, "ok")
    cfg = write(tmp_path / "c.json", json.dumps({"plugins": ["./p.js"]}))
    code, out, err = run(["check", "skills", "--config", str(cfg)], tmp_path)
    assert code == 2 and "plugins are not supported" in err
    cfg.write_text(json.dumps({"output": {"reportPath": "out/report.json"}}))
    code, out, _ = run(["check", "skills", "--config", str(cfg), "--format", "json"], tmp_path)
    assert code == 0 and out.endswith("}\n") and (tmp_path / "out" / "report.json").read_text(encoding="utf-8") == out


def test_baseline_counts(tmp_path):
    skill(tmp_path, "w", "name: w\ndescription: Lacks the phrase but is long enough for the minimum.")
    _, first = check_json(tmp_path, "skills")
    base = write(tmp_path / "base.json", json.dumps({"diagnostics": first["diagnostics"] + [
        {"file": "x", "ruleId": "y", "line": 1, "column": 1, "message": "z"}]}))
    _, report = check_json(tmp_path, "skills", "--baseline", str(base))
    assert report["baseline"] == {"new": 0, "fixed": 1, "unchanged": 1}
    assert list(report)[:5] == ["summary", "diagnostics", "metadata", "scores", "baseline"]
    base.write_text("[]")
    assert run(["check", "skills", "--baseline", str(base)], tmp_path)[0] == 2


def test_output_paths_use_forward_slashes(tmp_path):
    skill(tmp_path / "deep" / "er", "x", "name: y\ndescription: Use when paths are printed with forward slashes only.")
    _, report = check_json(tmp_path, "deep")
    assert report["diagnostics"][0]["file"] == "deep/er/skills/x/SKILL.md"
    assert report["scores"][0]["relativePath"] == "deep/er/skills/x/SKILL.md"


def test_cli_runs_as_a_script(tmp_path):
    skill(tmp_path, "ok")
    proc = subprocess.run([sys.executable, str(SCRIPT), "check", "skills", "--format", "json"],
                          cwd=tmp_path, capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0 and json.loads(proc.stdout)["tool"]["name"] == "skf-skill-check"


def test_lone_surrogate_is_escaped_as_json_stringify_does(tmp_path):
    skill(tmp_path, "tool", f'name: "tool\\ud800"\ndescription: {GOOD}')
    code, out, _ = run(["check", "skills", "--format", "json"], tmp_path)
    assert code == 1
    out.encode("utf-8")  # no raw surrogate left
    assert '"message": "name \\"tool\\ud800\\" does not match directory \\"tool\\"",' in out
    for fmt in ("sarif", "text"):
        code, out, _ = run(["check", "skills", "--format", fmt], tmp_path)
        assert code == 1 and "\\ud800" in out
        out.encode("utf-8")


@pytest.mark.parametrize("fmt", ["json", "text"])
def test_cli_writes_utf8_with_lf_on_a_legacy_code_page(tmp_path, fmt):
    write(tmp_path / "skills" / "\u5de5\u5177" / "SKILL.md",
          f"---\nname: tool\ndescription: {GOOD}\n---\n\nBody\n")
    env = {**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"}
    proc = subprocess.run([sys.executable, str(SCRIPT), "check", "skills", "--format", fmt],
                          cwd=tmp_path, capture_output=True, env=env)
    assert proc.returncode == 1, proc.stderr
    text = proc.stdout.decode("utf-8")
    assert b"\r\n" not in proc.stdout
    assert "skills/\u5de5\u5177/SKILL.md" in text
    if fmt == "json":
        assert json.loads(text)["diagnostics"][0]["message"] == 'name "tool" does not match directory "\u5de5\u5177"'


def test_text_output_escapes_terminal_sequences(tmp_path):
    skill(tmp_path, "a", f'name: "a\\e]0;pwned\\a\\e[2J"\ndescription: {GOOD}\n"x\\e[31m": 1',
          body="\n# A\n\nSee [doc](\x1b[31mred\x1b[0m.md) and \u202ereversed.\n")
    code, out, _ = run(["check", "skills", "--format", "text"], tmp_path)
    assert code == 1
    assert "\x1b" not in out and "\x07" not in out
    assert "\\x1b]0;pwned\\x07\\x1b[2J" in out and "\\x1b[31m" in out
    write(tmp_path / "b" / "skills" / "a" / "SKILL.md", f"---\nname: a\ndescription: {GOOD}\n---\n\nBody\n")
    code, out, _ = run(["diff", "skills", "b/skills"], tmp_path)
    assert code == 0 and "\x1b" not in out and "\\x1b" in out


def test_text_output_groups_each_file_once(tmp_path):
    for slug in ("b", "a"):
        skill(tmp_path, slug, "name: a\ndescription: Use when two skills share a name and the same description.")
    code, out, _ = run(["check", "skills", "--format", "text"], tmp_path)
    headers = [line for line in out.splitlines() if line.startswith("skills/")]
    assert headers == ["skills/b/SKILL.md", "skills/a/SKILL.md"]  # b has the first, sorted, finding
    assert out.count("duplicates.name") == 2 and code == 1


def test_header_carries_both_licenses():
    head = SCRIPT.read_text(encoding="utf-8")[:4000]
    assert "SKF Skill Check, a Python port of skill-check 1.2.0" in head
    assert "Copyright (c) 2026 David Dias" in head
    assert "The above copyright notice and this permission notice shall be included in all" in head
    assert "Copyright (c) 2025 BMad Code, LLC" in head
    assert 'dependencies = ["pyyaml"]' in head and 'requires-python = ">=3.11"' in head
