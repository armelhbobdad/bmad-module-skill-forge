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

import errno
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
import threading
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
    return (parsed.frontmatter if parsed.frontmatter is not None else parsed.error), parsed.body


def same_skill(mine: str, expected: str) -> bool:
    """The same frontmatter data (aliases and cycles compared pair by pair) and the same body."""
    (mine_fm, mine_body), (expected_fm, expected_body) = split_skill(mine), split_skill(expected)
    return mine_body == expected_body and sc._same_data(mine_fm, expected_fm)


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
# Two paths in folders named differently lead to one file: each run renames it
# for the path fixed last, in 1.2.0 as in the port, so no run is the last.
FLIPS_EACH_RUN = {"fix-two-paths-one-file"}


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
        assert same_skill(mine, text), rel
    assert not list(root.rglob(".skf-*.tmp"))  # no temporary file is left, whatever its random name
    if entry["id"] in FLIPS_EACH_RUN:
        return
    # A second run finds nothing left to fix, leaves every byte alone and adds no file.
    after = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
    again = json.loads(run(port_args(entry), root)[1])
    assert again["filesUpdated"] == [] and {p: p.read_bytes() for p in root.rglob("*") if p.is_file()} == after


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
    assert err == "skf-skill-check: skills/alias is the same folder as skills/real; checked once (skf profile)\n"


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
@pytest.mark.parametrize("profile", ["parity", "skf"])
def test_name_that_is_not_utf8_is_skipped(tmp_path, profile):
    skill(tmp_path, "ok", f"name: ok\ndescription: {GOOD}")
    bad = os.path.join(os.fsencode(tmp_path / "skills"), b"bad\xff")
    os.makedirs(bad)
    with open(os.path.join(bad, b"SKILL.md"), "wb") as handle:
        handle.write(b"---\nname: bad\n---\n")
    code, out, err = run(["check", "skills", "--format", "json", "--profile", profile], tmp_path)
    assert code == 0 and json.loads(out)["summary"]["skillCount"] == 1
    # 1.2.0 skips it silently; the skf profile says so.
    assert err == ("" if profile == "parity" else "skf-skill-check: skipped bad\ufffd: the name is not valid UTF-8\n")


@pytest.mark.skipif(os.name == "nt", reason="POSIX arguments are bytes")
@pytest.mark.skipif(sys.platform == "darwin", reason="APFS refuses a file name that is not UTF-8 (EILSEQ)")
@pytest.mark.parametrize("profile", ["parity", "skf"])
def test_target_that_is_not_utf8_reads_as_node_reads_it(tmp_path, profile):
    skill(tmp_path / "caf\udce9", "x", f"name: x\ndescription: {GOOD}")  # the folder exists as caf\xe9
    code, out, err = run(["check", "caf\udce9", "--format", "json", "--profile", profile], tmp_path)
    if profile == "parity":  # Node turns the byte into U+FFFD: that folder does not exist
        assert code == 0 and err == ""
        report = json.loads(out)
        assert report["summary"]["skillCount"] == 0 and report["metadata"]["roots"] == ["caf\ufffd"]
        assert out.encode("utf-8")
    else:
        assert (code, out, err) == (2, "", "Target not found: caf\ufffd\n")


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


def test_link_positions_are_computed_in_linear_time(tmp_path, cpu_growth):
    for root, count in (("short", 2500), ("long", 20000)):
        lines = [f"line {i} [l{i}](missing-{i}.md)" for i in range(count)]
        skill(tmp_path / root, "a", f"name: a\ndescription: {GOOD}", body="\n" + "\r\n".join(lines) + "\n")
    reports = {}

    def check(root):
        reports[root.name] = check_json(root, "skills")[1]

    assert cpu_growth(check, tmp_path / "short", tmp_path / "long") < 24
    report = reports["long"]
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


def test_skf_profile_knows_every_claude_code_field(tmp_path):
    """The field table of Claude Code's skills page (when_to_use, arguments and shell among them): the skf
    profile flags none of them, and the parity profile, as skill-check 1.2.0, flags each one."""
    fields = {"when_to_use": "Use when a harness field test runs.", "argument-hint": "[name]",
              "arguments": "name format", "disable-model-invocation": "true", "user-invocable": "false",
              "disallowed-tools": "AskUserQuestion", "model": "inherit", "effort": "low", "context": "fork",
              "agent": "general-purpose", "background": "false", "hooks": "{}", "paths": "'src/**'",
              "shell": "bash"}
    skill(tmp_path, "harness", "name: harness\ndescription: Use when Claude Code fields are present in frontmatter.\n"
          + "\n".join(f"{key}: {value}" for key, value in fields.items()))
    assert set(fields) <= set(sc.SKF_EXTRA_KNOWN_FIELDS)
    _, skf = check_json(tmp_path, "skills", "--profile", "skf")
    assert skf["diagnostics"] == []
    _, parity = check_json(tmp_path, "skills")
    assert parity["diagnostics"][0]["message"] == "unknown frontmatter fields: " + ", ".join(fields)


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


@pytest.mark.parametrize("dir_fd", [True, False] if sc._DIR_FD_WRITES else [False])
def test_fix_write_is_atomic(tmp_path, monkeypatch, dir_fd):
    path = skill(tmp_path, "fixme", FM.format("wrong"))
    os.chmod(path, 0o640)
    original = path.read_bytes()

    def boom(*args, **kwargs):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(sc, "_DIR_FD_WRITES", dir_fd)
    monkeypatch.setattr(sc.os, "replace", boom)
    monkeypatch.setattr(sc.os, "rename", boom)
    report = fix(tmp_path)
    assert path.read_bytes() == original
    assert not list(path.parent.glob(".skf-*.tmp"))
    assert report["filesUpdated"] == [] and report["fixes"][0]["reason"] == "write failed: No space left on device"
    monkeypatch.undo()
    fix(tmp_path)
    assert b"name: fixme\n" in path.read_bytes() and not list(path.parent.glob(".skf-*.tmp"))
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
    monkeypatch.setattr(sc, "_DIR_FD_WRITES", False)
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
    planted = ("SKILL.md.skf-tmp", "SKILL.md.tmp", ".SKILL.md.skf-tmp", ".skf-000000000000.tmp", ".skf-.tmp")
    for name in planted:
        symlink_or_skip("../../../home/victim.txt", path.parent / name)
    report = fix(tmp_path / "repo")
    assert victim.read_bytes() == b"precious user data\n"
    assert not path.is_symlink() and path.read_bytes().endswith(b"# B\n")
    assert report["filesUpdated"] == ["skills/evil/SKILL.md"]
    assert sorted(p.name for p in path.parent.iterdir()) == sorted((*planted, "SKILL.md"))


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
    symlink_or_skip("../victim.txt", tmp_path / "out" / ".skf-000000000000.tmp")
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


# --------------------------------------------------------------------------- review of #1323, round 2


CHILD_MEMORY = 2 << 30  # address space a bounded child may use (POSIX)


def _limit_child_memory() -> None:
    import resource

    try:
        resource.setrlimit(resource.RLIMIT_AS, (CHILD_MEMORY, CHILD_MEMORY))
    except (ValueError, OSError):
        # macOS refuses an address-space limit: there the timeout alone bounds the child.
        if sys.platform != "darwin":
            raise


def _bounded(cmd: list[str], cwd: Path | None, timeout: float) -> subprocess.CompletedProcess:
    """A child process with a timeout (killed, not asked to stop) and, on
    POSIX, an address-space limit, so a regression to an exponential case
    fails instead of hanging the suite or eating the machine's memory."""
    return subprocess.run(cmd, cwd=cwd, capture_output=True, timeout=timeout,
                          preexec_fn=_limit_child_memory if os.name == "posix" else None)


def run_bounded(args: list[str], cwd: Path, timeout: float = 120) -> tuple[int, str, str, float]:
    """Run the port in a bounded child process."""
    started = time.monotonic()
    proc = _bounded([sys.executable, str(SCRIPT), *args], cwd, timeout)
    return (proc.returncode, proc.stdout.decode("utf-8"), proc.stderr.decode("utf-8"),
            time.monotonic() - started)


def check_in_child(code: str, timeout: float = 60) -> None:
    """Run test code against the module (bound as `sc`) in a bounded child process."""
    prelude = (
        "import importlib.util, math, sys, time\n"
        f"spec = importlib.util.spec_from_file_location('sc', {str(SCRIPT)!r})\n"
        "sc = importlib.util.module_from_spec(spec)\n"
        "sys.modules['sc'] = sc\n"
        "spec.loader.exec_module(sc)\n"
    )
    proc = _bounded([sys.executable, "-c", prelude + code], None, timeout)
    assert proc.returncode == 0, proc.stderr.decode("utf-8", "replace")[-3000:]


ALIAS_ERROR = "invalid YAML frontmatter: Excessive alias count indicates a resource exhaustion attack"


@pytest.mark.parametrize("aliases, error", [(32, None), (33, ALIAS_ERROR)])
def test_redefined_anchor_keeps_the_weight_of_aliases_made_before(aliases, error):
    # y was built from the first x (3 by then); redefining x must not make y weigh 0.
    fm = "metadata:\n  a: &x [1]\n  b: &y [*x, *x]\n  c: &x [2]\n  d: [" + ", ".join(["*y"] * aliases) + "]"
    assert sc.parse_frontmatter(f"---\n{fm}\n---\n").error == error


def test_alias_bomb_built_through_redefined_anchors_is_rejected_quickly(tmp_path):
    levels = "".join(f"l{i}: &a{i} [" + ", ".join([f"*a{i - 1}"] * 9) + f"]\nr{i}: &a{i - 1} z\n" for i in range(1, 10))
    skill(tmp_path, "bomb", "name: bomb\nl0: &a0 lol\n" + levels + "description: *a9")
    code, out, err, seconds = run_bounded(["check", "skills", "--format", "json"], tmp_path, timeout=60)
    assert seconds < 15 and (code, err) == (1, "")
    assert [d["message"] for d in json.loads(out)["diagnostics"]] == [ALIAS_ERROR]


def empty_alias_levels(levels: int, width: int = 100) -> str:
    lines = ["e0: &e0 []"]
    lines += [f"e{i}: &e{i} [" + ",".join([f"*e{i - 1}"] * width) + "]" for i in range(1, levels + 1)]
    return "\n".join(lines) + f"\ndescription: *e{levels}"


def test_aliases_of_empty_lists_are_joined_once(tmp_path):
    # 1.2.0 takes about 26 s here: String() of a 10**8-character list.
    skill(tmp_path, "x", "name: x\n" + empty_alias_levels(4))
    code, out, err, seconds = run_bounded(["check", "skills", "--format", "json"], tmp_path)
    assert seconds < 30 and (code, err) == (0, "")
    assert [d["ruleId"] for d in json.loads(out)["diagnostics"]] == ["frontmatter.unknown_fields"]


def test_text_past_the_javascript_string_limit_stops_as_1_2_0_does(tmp_path):
    # 10**10 characters: V8 throws "Invalid string length" and 1.2.0 exits 2.
    skill(tmp_path, "x", "name: x\n" + empty_alias_levels(5))
    code, out, err, seconds = run_bounded(["check", "skills", "--format", "json"], tmp_path)
    assert seconds < 30 and (code, out, err) == (2, "", "Invalid string length\n")


def test_js_string_joins_shared_lists_once_and_keeps_array_join_cycles():
    check_in_child("""
level = []
for _ in range(5):
    level = [level] * 100
try:
    sc.js_string(level)
    raise AssertionError("no error past the string limit")
except sc.CliError as exc:
    assert str(exc) == "Invalid string length"
three = [[[[]] * 100] * 100] * 100
assert sc.js_string(three) == "," * 999_999
loop = ["a"]
loop.append(loop)
shared = [loop, loop, [loop]]
assert sc.js_string(shared) == "a,,a,,a,"  # each inner loop joins itself as ""
assert sc.js_string(sc.load_yaml("&d [a, [b, *d]]")) == "a,b,"
""", timeout=30)


def test_same_data_compares_shared_structure_once():
    check_in_child(f"""
level = []
for _ in range(6):
    level = [level] * 100
started = time.monotonic()
assert sc._same_data(level, sc.load_yaml({empty_alias_levels(6).replace("description", "z")!r})["z"])
assert time.monotonic() - started < 5
assert sc._same_data({{"a": [1, 2]}}, {{"a": [1, 2]}}) and not sc._same_data({{"a": [1, 2]}}, {{"a": [1, "2"]}})
assert not sc._same_data({{"a": 1, "b": 2}}, {{"b": 2, "a": 1}})  # key order is data
assert not sc._same_data([True], [1]) and sc._same_data(float("nan"), float("nan"))
assert not sc._same_data([1], [[1]]) and not sc._same_data([], {{}}) and not sc._same_data([1], [1, 1])
assert sc._same_data(sc.load_yaml("!!set {{a: null}}"), sc.load_yaml("!!set {{a: null}}"))
loop, other = ["a"], ["a"]
loop.append(loop)
other.append(other)
assert sc._same_data(loop, other) and not sc._same_data(loop, ["a", ["b"]])
# cycles of coprime lengths hold the same leaves forever but are not the same data
ring = lambda n: (lambda cells: [cells[i].append(cells[(i + 1) % n]) for i in range(n)] and cells[0])([[] for _ in range(n)])
assert not sc._same_data(ring(7), ring(11)) and not sc._same_data(ring(11), ring(7)) and sc._same_data(ring(7), ring(7))
assert not sc._same_data(ring(7), ring(7), limit=6) and sc._same_data(ring(7), ring(7), limit=7)
# one list met with two partners, from either side: the sharing differs
shared = ["a"]
assert not sc._same_data([shared, shared], [["a"], ["a"]]) and not sc._same_data([["a"], ["a"]], [shared, shared])
""", timeout=30)


def test_fix_reads_the_file_again_before_each_path(tmp_path):
    shared = write(tmp_path / "shared" / "SKILL.md", NEEDS_FIX.format("linked"))
    symlink_or_skip("../../shared/SKILL.md", tmp_path / "skills" / "linked" / "SKILL.md")
    code, out, _ = run(["check", ".", "--fix", "--format", "json"], tmp_path)
    report = json.loads(out)
    # shared/ is fixed first (name and newline); linked/ then starts from that, as in 1.2.0.
    assert shared.read_bytes().startswith(b"---\nname: shared\n") and shared.read_bytes().endswith(b"# B\n")
    assert [(f["file"], f["ruleId"], f["applied"]) for f in report["fixes"]] == [
        ("shared/SKILL.md", "frontmatter.name_matches_directory", True),
        ("shared/SKILL.md", "file.trailing_newline_single", True),
        ("skills/linked/SKILL.md", "file.trailing_newline_single", False),
    ]
    assert ("skills/linked/SKILL.md", "frontmatter.name_matches_directory") in {
        (d["file"], d["ruleId"]) for d in report["diagnostics"]}
    assert ("shared/SKILL.md", "frontmatter.name_matches_directory") not in {
        (d["file"], d["ruleId"]) for d in report["diagnostics"]}
    assert code == 1


def _swap_folder(work: Path) -> None:
    os.rename(work / "root" / "skills" / "x", work / "root" / "skills" / "x.old")
    os.symlink(os.path.join("..", "..", "outside"), work / "root" / "skills" / "x")


def _swap_file(work: Path) -> None:
    path = work / "root" / "skills" / "x" / "SKILL.md"
    os.rename(path, path.with_name("SKILL.md.orig"))
    os.symlink(os.path.join("..", "..", "..", "outside", "SKILL.md"), path)


@pytest.mark.skipif(os.name == "nt", reason="POSIX symlinks swapped during a write")
@pytest.mark.parametrize("proc", [True, False])
@pytest.mark.parametrize("dir_fd", [True, False] if sc._DIR_FD_WRITES else [False])
@pytest.mark.parametrize("when, swap", [
    ("after-check", "file"), ("after-check", "folder"), ("before-rename", "file"), ("before-rename", "folder"),
])
def test_fix_write_cannot_be_moved_outside_the_root_by_a_swap(tmp_path, monkeypatch, dir_fd, when, swap, proc):
    """A file or folder swapped for a symlink to outside the root, after the
    root check or while the temporary file is written, never redirects the
    write: the victim outside keeps its bytes. No temporary file is left,
    except by the by-path write (Windows) when the folder moved after the
    temporary file was made: it stays in the moved folder. Without /proc
    (macOS, the BSDs) the folder opened one part at a time decides."""
    write(tmp_path / "root" / "skills" / "x" / "SKILL.md", NEEDS_FIX.format("x"))
    victim = write(tmp_path / "outside" / "SKILL.md", "VICTIM DATA\n")
    do_swap = (lambda: _swap_file(tmp_path)) if swap == "file" else (lambda: _swap_folder(tmp_path))
    monkeypatch.setattr(sc, "_DIR_FD_WRITES", dir_fd)
    if not proc:
        monkeypatch.setattr(sc, "_PROC_FDS", str(tmp_path / "no-proc"))
    fired: list[bool] = []
    if when == "after-check":
        checked = sc._write_refusal

        def hooked(skill_, roots):
            result = checked(skill_, roots)
            fired.append(True)
            do_swap()
            return result

        monkeypatch.setattr(sc, "_write_refusal", hooked)
    else:
        write_all = sc._write_all

        def hooked_write(fd, data):
            write_all(fd, data)
            fired.append(True)
            do_swap()

        monkeypatch.setattr(sc, "_write_all", hooked_write)
    code, out, err = run(["check", "root", "--fix", "--format", "json"], tmp_path)
    report = json.loads(out)
    assert fired and code in (0, 1) and err == ""
    assert victim.read_bytes() == b"VICTIM DATA\n"
    assert not list(tmp_path.rglob(".skf-*.tmp")) or (not dir_fd and swap == "folder" and when == "before-rename")
    (entry,) = report["fixes"]
    if not entry["applied"]:
        assert entry["reason"] in ("the folder changed while it was written; the file is kept as is",
                                   "the file was replaced while it was written; it is kept as is")
    if when == "after-check" and dir_fd:  # the check and the write see the same folder, or nothing is written
        assert entry["applied"] is False


@pytest.mark.skipif(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0),
                    reason="POSIX folder modes; root writes anywhere")
@pytest.mark.parametrize("dir_fd", [True, False] if sc._DIR_FD_WRITES else [False])
def test_fix_in_a_read_only_folder_gives_a_fixed_reason(tmp_path, monkeypatch, dir_fd):
    path = write(tmp_path / "skills" / "fixme" / "SKILL.md", NEEDS_FIX.format("fixme"))
    original = path.read_bytes()
    monkeypatch.setattr(sc, "_DIR_FD_WRITES", dir_fd)
    os.chmod(path.parent, 0o555)
    try:
        report = fix(tmp_path)
    finally:
        os.chmod(path.parent, 0o755)
    assert path.read_bytes() == original and report["filesUpdated"] == []
    assert report["fixes"] == [{"ruleId": "file.trailing_newline_single", "file": "skills/fixme/SKILL.md",
                                "applied": False, "reason": "the folder is read-only; the file is kept as is"}]
    assert sorted(p.name for p in path.parent.iterdir()) == ["SKILL.md"]


def test_fix_writes_a_lone_surrogate_back_as_its_escape(tmp_path):
    path = skill(tmp_path, "lone", 'name: lone\ndescription: "Short \\ud800 one"')
    code, out, err = run(["check", "skills", "--fix", "--fix-description", "--format", "json"], tmp_path)
    assert (code, err) == (0, "") and json.loads(out)["filesUpdated"] == ["skills/lone/SKILL.md"]
    text = path.read_bytes().decode("utf-8")  # valid UTF-8
    assert ('description: "Use when short \\ud800 one Include clear triggers, constraints, and expected '
            'outcomes."\n') in text
    assert sc.render_scalar("a\ud800") == '"a\\ud800"' and sc.render_scalar("a\U0001F600") == "a\U0001F600"
    assert sc.load_yaml(f"k: {sc.render_scalar('x' + chr(0xDC00) + 'y')}") == {"k": "x\udc00y"}


def test_skill_dir_name_that_is_not_utf8_is_refused(tmp_path):
    skill(tmp_path, "x", "name: wrong\ndescription: " + GOOD)
    for args in (["--skill-dir-name", "caf\udce9"], ["--skill-dir-name=caf\udce9"]):
        assert run(["check", "skills", "--fix", *args], tmp_path) == (
            2, "", "--skill-dir-name must be valid UTF-8.\n")


@pytest.mark.parametrize("profile", ["parity", "skf"])
def test_report_path_outside_the_folder(tmp_path, profile):
    project = tmp_path / "project"
    skill(project, "ok", f"name: ok\ndescription: {GOOD}")
    write(project / "out.json", json.dumps({"output": {"reportPath": "../report.json"}}))
    code, out, err = run(["check", "skills", "--config", "out.json", "--format", "json", "--profile", profile], project)
    if profile == "skf":
        assert (code, out, err) == (
            2, "", "output.reportPath resolves outside the current folder: ../report.json (skf profile).\n")
        assert not (tmp_path / "report.json").exists()
    else:  # 1.2.0 writes wherever reportPath points
        assert code == 0 and (tmp_path / "report.json").read_text(encoding="utf-8") == out


@pytest.mark.parametrize("profile", ["parity", "skf"])
def test_report_path_through_a_planted_link(tmp_path, profile):
    project = tmp_path / "project"
    skill(project, "ok", f"name: ok\ndescription: {GOOD}")
    victim = write(tmp_path / "victim.txt", "keep\n")
    symlink_or_skip("../../victim.txt", project / "out" / "report.json")
    write(project / "c.json", json.dumps({"output": {"reportPath": "out/report.json"}}))
    code, out, err = run(["check", "skills", "--config", "c.json", "--format", "json", "--profile", profile], project)
    if profile == "skf":
        assert (code, out) == (2, "") and "resolves outside the current folder" in err
        assert victim.read_text(encoding="utf-8") == "keep\n"
    else:  # 1.2.0's writeFileSync follows the link, and so does parity
        assert code == 0 and victim.read_text(encoding="utf-8") == out
        assert (project / "out" / "report.json").is_symlink()


@pytest.mark.parametrize("profile, rule_id", [
    (profile, rule_id) for profile in ("parity", "skf")
    for rule_id in ("duplicates.name", "duplicates.description", "skf.unreadable_path", "frontmatter.required")
])
def test_rules_lookup_agrees_in_text_and_json(tmp_path, profile, rule_id):
    text = run(["rules", rule_id, "--profile", profile], tmp_path)
    as_json = run(["rules", rule_id, "--profile", profile, "--format", "json"], tmp_path)
    assert text[0] == as_json[0] and text[2] == as_json[2]
    listed_text = run(["rules", "--profile", profile], tmp_path)[1]
    listed_json = {r["id"] for r in json.loads(run(["rules", "--profile", profile, "--format", "json"], tmp_path)[1])["rules"]}
    assert (f"  {rule_id} (" in listed_text) == (rule_id in listed_json) == (text[0] == 0)
    expected_found = rule_id == "frontmatter.required" or profile == "skf"
    assert (text[0] == 0) == expected_found


@pytest.mark.skipif(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0),
                    reason="POSIX folder modes; root reads anything")
def test_unreadable_folder_that_no_include_reaches_is_never_read(tmp_path):
    skill(tmp_path, "a", f"name: a\ndescription: {GOOD}")
    locked = [tmp_path / "other" / "locked", tmp_path / "deep" / "x" / "locked3"]
    for folder in locked:
        folder.mkdir(parents=True)
        os.chmod(folder, 0)
    try:
        for include in ("skills/*/SKILL.md", "skills/**/SKILL.md", "*/a/SKILL.md", "deep/*/SKILL.md"):
            for profile in ("parity", "skf"):
                code, out, err = run(["check", ".", "--include", include, "--format", "json",
                                      "--profile", profile], tmp_path)
                assert (code, err) == (0, ""), (include, profile)
                assert not [d for d in json.loads(out)["diagnostics"] if d["ruleId"] == "skf.unreadable_path"]
        # Every folder is reachable: fast-glob reads breadth first, so the shallow one fails first.
        code, out, err = run(["check", ".", "--format", "json"], tmp_path)
        assert (code, out) == (2, "") and err == f"EACCES: permission denied, scandir '{locked[0]}'\n"
        code, out, err = run(["check", ".", "--include", "deep/x/*/SKILL.md", "--format", "json"], tmp_path)
        assert (code, out) == (2, "") and err == f"EACCES: permission denied, scandir '{locked[1]}'\n"
    finally:
        for folder in locked:
            os.chmod(folder, 0o755)


def test_brace_ranges_are_refused_only_where_1_2_0_refuses_them():
    assert len(sc.expand_braces("s{1001..1}")) == 1001  # reversed: braces never trips
    assert len(sc.expand_braces("s{1..1500..1}")) == 1500  # an explicit step: never either
    assert len(sc.expand_braces("s{0..999}")) == 1000 and len(sc.expand_braces("s{a..z}")) == 26
    for pattern in ("s{1..1001}", "s{0..1000}", "s{-1..999}"):
        with pytest.raises(sc.CliError, match="^expanded array length exceeds range limit. Use options.rangeLimit"):
            sc.expand_braces(pattern)
    for pattern in ("s{200000..1}", "s{1..300}{1..400}"):  # 1.2.0's stack gives out near 130000
        with pytest.raises(sc.CliError, match="more than 100000 patterns"):
            sc.expand_braces(pattern)
    # The allowlist goes through minimatch: no range limit, at most 100000 values.
    assert sc.glob_match("brace/s1500", "brace/s{1..1500}") and sc.glob_match("b/s9", "b/s{1..1500..2}")
    assert len(sc._brace_range("1..200000", fast_glob=False)) == 100_000


@pytest.mark.skipif(os.name == "nt", reason="many symlinks; Windows needs a privilege for each")
@pytest.mark.parametrize("profile", ["parity", "skf"])
def test_link_fan_out_is_walked_without_repeating_work(tmp_path, profile):
    # d0 -> 2 links -> d1 -> 2 links ... d16: 2**16 paths to d16.
    skill(tmp_path, "s", f"name: s\ndescription: {GOOD}")
    for i in range(16):
        for name in ("x", "y"):
            symlink_or_skip(f"../d{i + 1}", tmp_path / "skills" / f"d{i}" / name, is_dir=True)
    write(tmp_path / "skills" / "d16" / "README.md", "d\n")
    # Each of the 19 folders is listed once; a walk that repeats work lists d16 2**16 times.
    check_in_child(f"""
import io, os
from contextlib import redirect_stdout
real, calls = os.scandir, []
def counting(path="."):
    calls.append(path)
    if len(calls) > 200:
        raise SystemExit("more than 200 scandir calls")
    return real(path)
sc.os.scandir = counting
os.chdir({str(tmp_path)!r})
with redirect_stdout(io.StringIO()) as out:
    assert sc.main(["check", "skills", "--format", "json", "--profile", {profile!r}]) == 0
assert '"skillCount": 1' in out.getvalue()
assert len(calls) == 19, len(calls)
""")


@pytest.mark.skipif(os.name == "nt", reason="symlinks")
def test_skf_walks_a_real_folder_once_and_prefers_its_own_path(tmp_path):
    skill(tmp_path, "tool", f"name: tool\ndescription: {GOOD}")
    symlink_or_skip("../skills", tmp_path / ".claude" / "skills", is_dir=True)
    symlink_or_skip("tool", tmp_path / "skills" / "again", is_dir=True)
    code, out, err = run(["check", ".", "--profile", "skf", "--format", "json"], tmp_path)
    report = json.loads(out)
    assert code == 0 and [s["relativePath"] for s in report["scores"]] == ["skills/tool/SKILL.md"]
    assert err == (  # in walk order: .claude sorts before skills
        "skf-skill-check: .claude/skills is the same folder as skills; checked once (skf profile)\n"
        "skf-skill-check: skills/again is the same folder as skills/tool; checked once (skf profile)\n"
    )


def test_nul_never_ends_the_frontmatter_even_when_old_stand_ins_are_taken():
    # The first 48 stand-ins all appear in the text: the swap draws further ones.
    taken = "".join(chr(c) for c in (*range(0xFDD0, 0xFDF0), *range(0xF8F0, 0xF900)))
    parsed = sc.parse_frontmatter(f'---\nname: x\nnote: "{taken}"\ndescription: a\x00b\nfoo: bar\nn: a\x85b\n---\n')
    assert parsed.error is None and parsed.frontmatter["foo"] == "bar"
    assert parsed.frontmatter["description"] == "a\x00b" and parsed.frontmatter["n"] == "a\x85b"
    assert parsed.frontmatter["note"] == taken


# ---------------------------------------------------------------------------
# review of #1323, round 3: YAML and String()
# ---------------------------------------------------------------------------

DESC_OK = "description: Use when testing the alias weights in a simple way for this demo skill."


def _alias_list(alias: str, count: int) -> str:
    return "[" + ", ".join([alias] * count) + "]"


@pytest.mark.parametrize("aliases, error", [(49, None), (50, ALIAS_ERROR)])
def test_alias_to_an_open_node_weighs_the_whole_node(aliases, error):
    # *a is read while a is open: yaml weighs a over all its items (*b counts 51), not those read so far.
    fm = f"name: demo\n{DESC_OK}\nb: &b x\nc: {_alias_list('*b', aliases)}\na: &a [*a, *b]"
    assert sc.parse_frontmatter(f"---\n{fm}\n---\n").error == error


@pytest.mark.parametrize("later, error", [(8, None), (9, ALIAS_ERROR)])
def test_alias_weight_is_fixed_when_the_alias_is_converted(later, error):
    # a weighs 10 when *a is converted; later aliases of a must not re-weigh it with newer counts.
    fm = f"name: demo\n{DESC_OK}\nb: &b x\nc: {_alias_list('*b', 9)}\na: &a [*a, *b]\nd: {_alias_list('*a', later)}"
    assert sc.parse_frontmatter(f"---\n{fm}\n---\n").error == error


def test_self_referencing_alias_bomb_is_rejected_quickly(tmp_path):
    lines = ["a0: &a0 [y, *a0]"]
    lines += [f"a{i}: &a{i} [y, *a{i}, " + ", ".join([f"*a{i - 1}"] * 98) + "]" for i in range(1, 5)]
    skill(tmp_path, "bomb", "\n".join(lines) + f"\nname: *a4\n{DESC_OK}")
    code, out, err, seconds = run_bounded(["check", "skills", "--format", "json"], tmp_path, timeout=60)
    assert code == 1 and seconds < 30, err
    assert [d["message"] for d in json.loads(out)["diagnostics"]] == [ALIAS_ERROR]


@pytest.mark.parametrize("keys", ["*k : 1\n*k : 2", "x: 1\n*k : 2", "m: {*k : 1, *k : 2}"])
def test_a_key_written_as_an_alias_is_never_a_duplicate(keys):
    parsed = sc.parse_frontmatter(f"---\nname: demo\n{DESC_OK}\na: &k x\n{keys}\n---\n")
    assert parsed.error is None
    duplicate = sc.parse_frontmatter("---\n&k x: 1\nx: 2\n---\n").error
    assert duplicate.startswith("invalid YAML frontmatter: Map keys must be unique")


def test_duplicate_key_is_reported_before_an_alias_bomb():
    # yaml checks keys while it parses and counts aliases only when it converts.
    bomb = "".join(f"a{i}: &a{i} [" + ", ".join([f"*a{i - 1}"] * 9) + "]\n" for i in range(1, 6))
    parsed = sc.parse_frontmatter(f"---\na0: &a0 x\n{bomb}a1: dup\n---\n")
    assert parsed.error.startswith("invalid YAML frontmatter: Map keys must be unique")


def test_a_deep_alias_chain_is_joined_without_recursion(tmp_path):
    chain = "\n".join(["a0: &a0 []"] + [f"a{k}: &a{k} [*a{k - 1}]" for k in range(1, 3001)])
    skill(tmp_path, "deep", f"name: deep\n{chain}\ndescription: *a3000")
    skill(tmp_path, "good", "name: good\ndescription: xxx")
    code, out, err, seconds = run_bounded(["check", "skills", "--format", "json"], tmp_path, timeout=60)
    assert code == 1 and "internal error" not in err, err
    files = {d["file"] for d in json.loads(out)["diagnostics"]}
    assert files == {"skills/deep/SKILL.md", "skills/good/SKILL.md"}


def test_string_of_mutually_recursive_lists_follows_the_active_lists():
    b: list = []
    x: list = []
    b += [x, "b"]
    x += [b, "x"]
    assert sc.js_string([b, x]) == ",x,b,,b,x"  # V8; the old memo gave ",x,b,,x,b,x"
    a, b3, c = [], [], []
    a += [b3, "a"]
    b3 += [c, "b"]
    c += [a, "c"]
    assert sc.js_string([a, b3, c]) == ",c,b,a,,a,c,b,,b,a,c"
    assert sc.js_string(sc.load_yaml("[ &B [ &X [ *B, x ], b ], *X ]")) == ",x,b,,b,x"
    assert sc._same_data([b, x], [b, x]) and not sc._same_data([b, x], [x, b])


def test_lists_that_reach_the_outermost_list_are_joined_in_linear_time(tmp_path):
    def cyclic(levels: int, width: int) -> str:
        inner = f"&L{levels - 1} [ *L0 ]"
        for i in range(levels - 2, -1, -1):
            inner = f"&L{i} [ {inner}" + "".join(f", *L{i + 1}" for _ in range(width - 1)) + " ]"
        return f"name: x\nz: {inner}\ndescription: *L0"

    skill(tmp_path, "x", cyclic(5, 100))  # 1.2.0 takes about 40 s
    code, out, err, seconds = run_bounded(["check", "skills", "--format", "json"], tmp_path, timeout=60)
    assert code == 0 and seconds < 20, err
    skill(tmp_path, "x", cyclic(6, 100))  # past V8's string limit: 1.2.0 stops after about a minute
    code, out, err, seconds = run_bounded(["check", "skills", "--format", "json"], tmp_path, timeout=60)
    assert (code, out, err) == (2, "", "Invalid string length\n") and seconds < 20


def key_dag(levels: int, width: int) -> str:
    parts = ["&e0 []"] + [f"&e{k} [" + ", ".join([f"*e{k - 1}"] * width) + "]" for k in range(1, levels + 1)]
    return f"name: x\n{DESC_OK}\n? [" + ", ".join(parts) + "]\n: v"


def wide_key_name(levels: int, width: int) -> str:
    """yaml 2.9.1's name for key_dag(levels, width) once its lists pass 80 columns."""
    rows = ["&e0 []"] + [f"&e{k} [\n" + ",\n".join([f"      *e{k - 1}"] * width) + "\n    ]" for k in range(1, levels + 1)]
    return "[\n" + ",\n".join(f"  {row}" for row in rows) + "\n]"


@pytest.mark.parametrize("width", [85, 100])
def test_a_key_of_shared_lists_is_named_from_its_source(tmp_path, width):
    # its value runs past V8's string limit (2 GB and more to name it from the value); yaml names it in 4 KB
    skill(tmp_path, "x", key_dag(4, width))
    code, out, err, seconds = run_bounded(["check", "skills", "--format", "json"], tmp_path, timeout=60)
    (message,) = [d["message"] for d in json.loads(out)["diagnostics"]]
    assert (code, err) == (0, "") and seconds < 20 and len(out) < 20000
    assert message == "unknown frontmatter field: " + wide_key_name(4, width)


# (frontmatter, the name yaml 2.9.1 gives its key that is a list or a mapping)
KEY_NAMES = [
    ("? &k [a, *k]\n: v", "[ a, *k ]"),
    ("? [a, &b [*b]]\n: v", "[ a, &b [ *b ] ]"),
    ("? {x: &m {y: *m}}\n: v", "{ x: &m { y: *m } }"),
    ("l: &l [x]\n? [*l]\n: v", "[ *l ]"),
    ("a: [&l [x]]\n? [*l]\n: v", "[ *l ]"),
    ("? !!omap [a: 1]\n: v", "[ a: 1 ]"),
    ("? !!pairs [a: 1]\n: v", "[ a: 1 ]"),
    ("? !!binary aGVsbG8=\n: v", "hello"),
    ("? !!set {a}\n: v", "{ a }"),
    ("? {a, b: }\n: v", "{ a, b: }"),
    ("? [{k: v}, &x {}, *x]\n: v", "[ { k: v }, &x {}, *x ]"),
    ("? [? a : b]\n: v", "[ { a: b } ]"),
    ("? {[a]: 1}\n: v", "{\n  ? [ a ]\n  : 1\n}"),
    ('? [!!str 12, +12, "|", Null, 007, NULL]\n: v', '[ !!str "12", 12, "|", Null, 7, NULL ]'),
    ('? [-.Inf, "\\0nul", 0xff, &an a, +12]\n: v', '[ -.inf, "\\0nul", 0xff, &an a, 12 ]'),
    ("? ['---x', 1.5E-4, \" lead\", .5, 'a #b']\n: v", "[ '---x', 1.5e-4, \" lead\", 0.5, 'a #b' ]"),
    ("? [NULL, \">\", 1e3, 0x1fffffffffffffff, 'q', true]\n: v", "[ NULL, \">\", 1e+3, 0x2000000000000000, 'q', true ]"),
    ("? [a b, \"" + "x" * 120 + "\", null]\n: v",
     "[\n  a b,\n  \"" + "x" * 74 + "\\\n    " + "x" * 46 + "\",\n  null\n]"),
    ("? [" + ", ".join(f"word{k}" for k in range(30)) + "]\n: v", "[\n" + ",\n".join(f"  word{k}" for k in range(30)) + "\n]"),
    ("? " + "[" * 20 + '"' + "a" * 30 + '"' + "]" * 20 + "\n: v", None),  # deep_quoted_key_name()
    ("? [! 1]\n: v", '[ ! "1" ]'),  # the non-specific tag keeps a scalar a string
]


def deep_quoted_key_name(levels: int = 20) -> str:
    """yaml 2.9.1's name for 20 lists around a 30-character quoted string: the
    indent passes 80 columns, so the first fold index falls before the text
    and JavaScript prints text[-2] as "undefined"."""
    opens = "[" + "".join("\n" + " " * (4 * k - 2) + "[" for k in range(1, levels))
    pad = " " * (4 * levels - 2)
    text = f'\n{pad}"' + "a" * 29 + "undefined\\\n" + pad + "  a\\\n" + pad + "  " + "a" * 13 + '"'
    return opens + text + "".join("\n" + " " * (4 * k - 4) + "]" for k in range(levels, 0, -1))


@pytest.mark.parametrize("frontmatter, name", KEY_NAMES)
def test_a_collection_key_is_named_as_yaml_prints_it(frontmatter, name):
    assert [k for k in sc.load_yaml(frontmatter) if k not in ("l", "a")] == [name or deep_quoted_key_name()]


def test_key_of_shared_lists_keeps_its_aliases(tmp_path):
    rows = ["&e0 []"] + [f"&e{k} [ " + ", ".join([f"*e{k - 1}"] * 10) + " ]" for k in range(1, 4)]
    assert list(sc.load_yaml(key_dag(3, 10)))[2] == "[\n" + ",\n".join(f"  {row}" for row in rows) + "\n]"


def pbraid(levels: int) -> str:
    """Lists that each hold a private cycle back to themselves, braided: every
    list has two holders and nothing reaches the outermost list."""
    def a(k: int) -> str:
        return f"&A{k} [&C{k} [*A{k}]]" if k == levels else f"&A{k} [&C{k} [*A{k}], {a(k + 1)}, {b(k + 1)}]"

    def b(k: int) -> str:
        return f"&B{k} [&D{k} [*B{k}]]" if k == levels else f"&B{k} [&D{k} [*B{k}], *A{k + 1}, *B{k + 1}]"

    return f"name: wrong\n{DESC_OK}\nz: [{a(1)}, {b(1)}]"


def test_fix_checks_a_braid_of_self_cycles_in_linear_time(tmp_path):
    # the --fix parse-back guard folds every list; round 3 took 146 s here, 1.2.0 about 1 s
    path = skill(tmp_path, "x", pbraid(22))
    code, out, err, seconds = run_bounded(["check", "skills", "--fix", "--format", "json"], tmp_path, timeout=60)
    assert (code, err) == (0, "") and seconds < 20
    assert json.loads(out)["filesUpdated"] == ["skills/x/SKILL.md"] and "\nname: x\n" in path.read_text()


# ---------------------------------------------------------------------------
# review of #1323, round 3: writes
# ---------------------------------------------------------------------------

POSIX_MODES = pytest.mark.skipif(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0),
                                 reason="POSIX folder modes; root writes anywhere")
FIXED_REASONS = ("the folder changed while it was written; the file is kept as is",
                 "the file was replaced while it was written; it is kept as is")


@pytest.mark.parametrize("profile", ["parity", "skf"])
def test_fix_a_skill_file_given_as_the_target(tmp_path, profile):
    path = write(tmp_path / "skills" / "fixme" / "SKILL.md", NEEDS_FIX.format("wrong"))
    code, out, err = run(["check", "skills/fixme/SKILL.md", "--fix", "--format", "json", "--profile", profile],
                         tmp_path)
    report = json.loads(out)
    assert (code, err) == (0, "") and report["filesUpdated"] == ["skills/fixme/SKILL.md"]
    assert path.read_bytes().startswith(b"---\nname: fixme\n") and path.read_bytes().endswith(b"# B\n")


def test_atomic_write_checks_the_target_against_the_roots(tmp_path):
    root = tmp_path / "root"
    outside = write(tmp_path / "outside" / "f.txt", "keep\n")
    with pytest.raises(sc.WriteRefused, match="the folder changed"):
        sc.atomic_write_text(str(outside), "new\n", [str(root)])
    assert outside.read_text(encoding="utf-8") == "keep\n"
    target = write(root / "a" / "SKILL.md", "old\n")
    sc.atomic_write_text(str(target), "new\n", [str(target)])  # a root may be the file itself
    assert target.read_text(encoding="utf-8") == "new\n"


@pytest.mark.parametrize("dir_fd", [True, False] if sc._DIR_FD_WRITES else [False])
def test_fix_keeps_a_file_that_changed_after_it_was_read(tmp_path, monkeypatch, dir_fd):
    path = write(tmp_path / "skills" / "x" / "SKILL.md", NEEDS_FIX.format("x"))
    monkeypatch.setattr(sc, "_DIR_FD_WRITES", dir_fd)
    checked = sc._write_refusal

    def hooked(skill_, roots):
        result = checked(skill_, roots)
        path.write_bytes(b"CHANGED\n")  # the fix was built from the bytes read before
        return result

    monkeypatch.setattr(sc, "_write_refusal", hooked)
    report = fix(tmp_path)
    assert path.read_bytes() == b"CHANGED\n" and report["filesUpdated"] == []
    assert {f["reason"] for f in report["fixes"]} == {FIXED_REASONS[1]}


def test_fix_reports_a_file_removed_after_it_was_read(tmp_path, monkeypatch):
    path = write(tmp_path / "skills" / "x" / "SKILL.md", NEEDS_FIX.format("x"))
    reread = sc._reread_skill

    def hooked(skill_):
        result = reread(skill_)
        path.unlink()
        return result

    monkeypatch.setattr(sc, "_reread_skill", hooked)
    report = fix(tmp_path)
    assert {f["reason"] for f in report["fixes"]} == {FIXED_REASONS[1]} and not path.exists()


@pytest.mark.skipif(not os.path.isdir("/proc/self/fd") or not sc._DIR_FD_WRITES, reason="Linux /proc")
def test_fix_refuses_a_folder_moved_out_after_it_was_opened(tmp_path, monkeypatch):
    write(tmp_path / "root" / "skills" / "x" / "SKILL.md", NEEDS_FIX.format("x"))
    (tmp_path / "outside").mkdir()
    real_readlink = os.readlink

    def moved_first(path, *args, **kwargs):
        if str(path).startswith("/proc/self/fd/") and not (tmp_path / "outside" / "x").exists():
            os.rename(tmp_path / "root" / "skills" / "x", tmp_path / "outside" / "x")
        return real_readlink(path, *args, **kwargs)

    monkeypatch.setattr(sc.os, "readlink", moved_first)
    code, out, err = run(["check", "root", "--fix", "--format", "json"], tmp_path)
    (entry,) = json.loads(out)["fixes"]
    assert entry["applied"] is False and entry["reason"] == FIXED_REASONS[0]
    assert (tmp_path / "outside" / "x" / "SKILL.md").read_text(encoding="utf-8") == NEEDS_FIX.format("x")


@pytest.mark.skipif(os.name == "nt", reason="POSIX symlinks swapped during a write")
@pytest.mark.parametrize("proc", [True, False])
@pytest.mark.parametrize("dir_fd", [True, False] if sc._DIR_FD_WRITES else [False])
@pytest.mark.parametrize("when", ["after-check", "before-rename"])
def test_fix_write_cannot_follow_a_parent_folder_swapped_for_a_link(tmp_path, monkeypatch, dir_fd, when, proc):
    write(tmp_path / "root" / "skills" / "x" / "SKILL.md", NEEDS_FIX.format("x"))
    # The same bytes outside, so the check that the file is unchanged cannot catch the swap.
    victim = write(tmp_path / "outside" / "skills" / "x" / "SKILL.md", NEEDS_FIX.format("x"))

    def swap():
        os.rename(tmp_path / "root" / "skills", tmp_path / "root" / "skills.old")
        os.symlink(os.path.join("..", "outside", "skills"), tmp_path / "root" / "skills")

    monkeypatch.setattr(sc, "_DIR_FD_WRITES", dir_fd)
    if not proc:  # no /proc (macOS, the BSDs): the folder opened one part at a time decides
        monkeypatch.setattr(sc, "_PROC_FDS", str(tmp_path / "no-proc"))
    if when == "after-check":
        checked = sc._write_refusal

        def hooked(skill_, roots):
            result = checked(skill_, roots)
            swap()
            return result

        monkeypatch.setattr(sc, "_write_refusal", hooked)
    else:
        write_all = sc._write_all

        def hooked_write(fd, data):
            write_all(fd, data)
            swap()

        monkeypatch.setattr(sc, "_write_all", hooked_write)
    code, out, err = run(["check", "root", "--fix", "--format", "json"], tmp_path)
    (entry,) = json.loads(out)["fixes"]
    assert victim.read_text(encoding="utf-8") == NEEDS_FIX.format("x")
    assert not list((tmp_path / "outside").rglob(".skf-*.tmp"))
    if when == "before-rename" and dir_fd:  # the folder opened is the one inside the tree, wherever it moved
        assert entry["applied"] is True
        assert (tmp_path / "root" / "skills.old" / "x" / "SKILL.md").read_bytes().startswith(b"---\nname: x\n")
    else:
        assert entry["applied"] is False and entry["reason"] in FIXED_REASONS


@POSIX_MODES
@pytest.mark.parametrize("dir_fd", [True, False] if sc._DIR_FD_WRITES else [False])
def test_fix_writes_in_a_folder_it_can_search_but_not_read(tmp_path, monkeypatch, dir_fd):
    real = write(tmp_path / "x" / "b" / "SKILL.md", NEEDS_FIX.format("wrong"))
    symlink_or_skip("../../x/b/SKILL.md", tmp_path / "skills" / "a" / "SKILL.md")
    monkeypatch.setattr(sc, "_DIR_FD_WRITES", dir_fd)
    os.chmod(real.parent, 0o300)
    try:
        code, out, err = run(["check", ".", "--include", "skills/*/SKILL.md", "--fix", "--format", "json"],
                             tmp_path)
    finally:
        os.chmod(real.parent, 0o755)
    assert (code, err) == (0, "") and json.loads(out)["filesUpdated"] == ["skills/a/SKILL.md"]
    assert real.read_bytes().startswith(b"---\nname: a\n")


@POSIX_MODES
@pytest.mark.skipif(not sc._DIR_FD_WRITES, reason="folder descriptors")
def test_fix_without_o_path_falls_back_to_the_path_for_a_folder_it_cannot_read(tmp_path, monkeypatch):
    # macOS and the BSDs have no O_PATH: opening a 0300 folder fails, so the write goes by path.
    real = write(tmp_path / "x" / "b" / "SKILL.md", NEEDS_FIX.format("wrong"))
    symlink_or_skip("../../x/b/SKILL.md", tmp_path / "skills" / "a" / "SKILL.md")
    monkeypatch.setattr(sc, "_O_PATH", 0)
    by_path = sc._atomic_write_by_path
    used: list[str] = []

    def spy(folder, *args):
        used.append(folder)
        return by_path(folder, *args)

    monkeypatch.setattr(sc, "_atomic_write_by_path", spy)
    os.chmod(real.parent, 0o300)
    try:
        code, out, err = run(["check", ".", "--include", "skills/*/SKILL.md", "--fix", "--format", "json"],
                             tmp_path)
    finally:
        os.chmod(real.parent, 0o755)
    assert (code, err) == (0, "") and json.loads(out)["filesUpdated"] == ["skills/a/SKILL.md"]
    assert used == [os.path.realpath(real.parent)] and real.read_bytes().startswith(b"---\nname: a\n")


@pytest.mark.parametrize("profile", ["parity", "skf"])
def test_report_path_that_is_a_folder(tmp_path, profile):
    skill(tmp_path, "ok", f"name: ok\ndescription: {GOOD}")
    (tmp_path / "r.json").mkdir()
    write(tmp_path / "c.json", json.dumps({"output": {"reportPath": "r.json"}}))
    code, out, err = run(["check", "skills", "--config", "c.json", "--format", "json", "--profile", profile], tmp_path)
    where = str(tmp_path / "r.json")
    assert (code, out) == (2, "")
    assert err == (f"Cannot write the report {where}: it is a folder.\n" if profile == "skf"
                   else f"EISDIR: illegal operation on a directory, open '{where}'\n")


@POSIX_MODES
@pytest.mark.parametrize("profile", ["parity", "skf"])
def test_report_path_in_a_read_only_folder(tmp_path, profile):
    skill(tmp_path, "ok", f"name: ok\ndescription: {GOOD}")
    (tmp_path / "out").mkdir()
    write(tmp_path / "c.json", json.dumps({"output": {"reportPath": "out/r.json"}}))
    os.chmod(tmp_path / "out", 0o555)
    try:
        code, out, err = run(["check", "skills", "--config", "c.json", "--format", "json", "--profile", profile],
                             tmp_path)
    finally:
        os.chmod(tmp_path / "out", 0o755)
    where = str(tmp_path / "out" / "r.json")
    assert (code, out) == (2, "") and not (tmp_path / "out" / "r.json").exists()
    assert err == (f"Cannot write the report {where}: the folder is read-only; the file is kept as is\n"
                   if profile == "skf" else f"EACCES: permission denied, open '{where}'\n")


@pytest.mark.skipif(os.name == "nt", reason="POSIX symlinks")
@pytest.mark.parametrize("target", ["../out/new/r.json", "../missing/r.json"])
def test_report_path_link_to_a_missing_folder_creates_nothing(tmp_path, target):
    project = tmp_path / "project"
    skill(project, "ok", f"name: ok\ndescription: {GOOD}")
    symlink_or_skip(target, project / "p" / "r.json")
    (tmp_path / "out").mkdir()
    write(project / "c.json", json.dumps({"output": {"reportPath": "p/r.json"}}))
    code, out, err = run(["check", "skills", "--config", "c.json", "--format", "json"], project)
    assert (code, out) == (2, "")
    assert err == f"ENOENT: no such file or directory, open '{project / 'p' / 'r.json'}'\n"
    assert sorted(p.name for p in tmp_path.rglob("*")) == sorted(
        ["project", "out", "skills", "ok", "SKILL.md", "c.json", "p", "r.json"])


def test_report_path_creates_the_folders_of_the_path_itself(tmp_path):
    skill(tmp_path, "ok", f"name: ok\ndescription: {GOOD}")
    write(tmp_path / "c.json", json.dumps({"output": {"reportPath": "a/b/r.json"}}))
    code, out, err = run(["check", "skills", "--config", "c.json", "--format", "json"], tmp_path)
    assert (code, err) == (0, "") and (tmp_path / "a" / "b" / "r.json").read_text(encoding="utf-8") == out


def test_skf_refuses_an_outside_report_path_before_any_fix(tmp_path):
    project = tmp_path / "project"
    path = write(project / "skills" / "x" / "SKILL.md", NEEDS_FIX.format("wrong"))
    write(project / "c.json", json.dumps({"output": {"reportPath": "../r.json"}}))
    code, out, err = run(["check", "skills", "--config", "c.json", "--fix", "--format", "json", "--profile", "skf"],
                         project)
    assert (code, out) == (2, "") and "resolves outside the current folder" in err
    assert path.read_text(encoding="utf-8") == NEEDS_FIX.format("wrong") and not (tmp_path / "r.json").exists()


# ---------------------------------------------------------------------------
# review of #1323, round 3: discovery
# ---------------------------------------------------------------------------

# fast-glob's getPatternParts (picomatch 2.3.2 scan) on each pattern, as Node gave them.
PATTERN_PARTS = {
    "skills/[[]x/SKILL.md": ["skills", "[[]x", "SKILL.md"],
    "skills/\\[x/SKILL.md": ["skills", "\\[x", "SKILL.md"],
    "skills/[a/b]/x": ["skills", "[a/b]", "x"],
    "skills/[x/SKILL.md": ["skills", "[x/SKILL.md"],
    "skills/[]x]/y": ["skills", "[]x]", "y"],
    "x/[a\\]/b]/c": ["x", "[a\\]/b]", "c"],
    "a/{b/c}/d": ["a", "{b/c}", "d"],
    "a/\\{b/c}/d": ["a", "\\{b/c}", "d"],
    "a/(b/c)/d": ["a", "(b/c)", "d"],
    "a/{b/c/d": ["a", "{b/c/d"],
    "./a/b": ["a", "b"],
    "a/./b": ["a", ".", "b"],
    "a/b/": ["a", "b"],
    "/abs/x/y": ["", "abs", "x", "y"],
    "a": ["a"],
    "**/SKILL.md": ["**", "SKILL.md"],
}


@pytest.mark.parametrize("pattern", PATTERN_PARTS)
def test_pattern_parts_follow_picomatch_scan(pattern):
    assert sc._pattern_parts(pattern) == PATTERN_PARTS[pattern]


def test_argument_bytes_become_one_replacement_per_maximal_invalid_sequence():
    arg = b"skills/\xe2\x82x/\xff\xfe/\xf0\x9f\x98".decode("utf-8", "surrogateescape")
    assert sc._node_argv(arg) == "skills/\ufffdx/\ufffd\ufffd/\ufffd"  # as Node's decoder gives it
    assert sc._node_argv("a\ud800b") == "a\ufffdb"


# ---------------------------------------------------------------------------
# review of #1323, round 4: discovery
# ---------------------------------------------------------------------------


def skill_tree(root: Path, *folders: str) -> Path:
    for folder in folders:
        write(root / folder / "SKILL.md", f"---\nname: {Path(folder).name}\ndescription: {GOOD}\n---\n\n# T\n")
    return root


def found_paths(cwd: Path, include: list[str] | None = None, exclude: list[str] | None = None,
                *args: str) -> tuple[int, list[str] | None, str]:
    config: dict = {}
    if include is not None:
        config["include"] = include
    if exclude is not None:
        config["exclude"] = exclude
    cfg = write(cwd.parent / f"{cwd.name}-config.json", json.dumps(config))
    code, out, err = run(["check", ".", "--format", "json", "--config", str(cfg), *args], cwd)
    return code, ([s["relativePath"] for s in json.loads(out)["scores"]] if out else None), err


ESCAPED_BRACES = {  # include -> what 1.2.0 finds
    "skills/\\{draft\\}/SKILL.md": ["skills/{draft}/SKILL.md"],
    "skills/\\{a,b\\}/SKILL.md": ["skills/{a,b}/SKILL.md"],
    "skills/\\{e/SKILL.md": ["skills/{e/SKILL.md"],
    "skills/x/\\{a\\}/SKILL.md": ["skills/x/{a}/SKILL.md"],
    "skills/\\{a\\}b/SKILL.md": ["skills/{a}b/SKILL.md"],
    "skills/{a}/SKILL.md": ["skills/{a}/SKILL.md"],
    "skills/{e/SKILL.md": [],  # picomatch leaves the brace open: its regex matches nothing
}


@pytest.mark.parametrize("include", ESCAPED_BRACES)
def test_an_include_with_escaped_braces_walks_from_its_base(tmp_path, include):
    root = skill_tree(tmp_path / "p", "skills/{draft}", "skills/{a}", "skills/{a}b", "skills/x/{a}", "skills/{a,b}",
                      "skills/{e", "skills/a", "skills/b")
    code, paths, err = found_paths(root, [include])
    assert err == "" and paths == ESCAPED_BRACES[include]


STATIC_INCLUDES = {  # an include with no glob characters is looked up, as fast-glob does
    "skills/[x/SKILL.md": ["skills/[x/SKILL.md"],
    "skills/[/SKILL.md": ["skills/[/SKILL.md"],
    "skills/./a/SKILL.md": ["skills/a/SKILL.md"],
    "skills/../skills/a/SKILL.md": ["skills/a/SKILL.md"],
    "skills/a/./SKILL.md": ["skills/a/SKILL.md"],
    "skills/a/SKILL.md/": ["skills/a/SKILL.md"],
    "skills/a": [],
    "skills/missing/SKILL.md": [],
}


@pytest.mark.parametrize("include", STATIC_INCLUDES)
def test_an_include_without_glob_characters_is_looked_up(tmp_path, include):
    root = skill_tree(tmp_path / "p", "skills/[x", "skills/[", "skills/a", "skills/x")
    code, paths, err = found_paths(root, [include])
    assert err == "" and paths == STATIC_INCLUDES[include]


@pytest.mark.skipif(os.name == "nt", reason="names with a backslash or a ?")
@pytest.mark.parametrize("include, expected", [
    ("skills/\\a/SKILL.md", []),  # glob-parent keeps the backslash in the base folder
    ("skills/a\\ b/SKILL.md", []),
    ("skills/?/SKILL.md", ["skills/?/SKILL.md"]),  # "?" is no glob for glob-parent: the base is skills/?
])
def test_an_include_walks_from_the_base_glob_parent_gives(tmp_path, include, expected):
    root = skill_tree(tmp_path / "p", "skills/a", "skills/a b", "skills/?", "skills/b")
    code, paths, err = found_paths(root, [include])
    assert err == "" and paths == expected


@pytest.mark.parametrize("exclude", [["**/b"], ["skills"]])
def test_an_exclude_that_names_the_base_does_not_prune_it(tmp_path, exclude):
    root = skill_tree(tmp_path / "p", "skills/b", "skills/b/c", "skills/a")
    code, paths, err = found_paths(root, ["skills/b/**/SKILL.md"], exclude)
    assert err == "" and paths == ["skills/b/SKILL.md", "skills/b/c/SKILL.md"]


def test_includes_outside_the_root_or_absolute_are_walked(tmp_path):
    root = skill_tree(tmp_path / "p", "skills/a", "skills/b")
    skill_tree(tmp_path, "outside/o1")
    code, paths, err = found_paths(root, ["../outside/*/SKILL.md", "skills/a/SKILL.md"])
    assert err == "" and paths == ["../outside/o1/SKILL.md", "skills/a/SKILL.md"]
    absolute = str(root / "skills").replace(os.sep, "/")
    code, paths, err = found_paths(root, [absolute + "/*/SKILL.md"])
    assert err == "" and paths == ["skills/a/SKILL.md", "skills/b/SKILL.md"]


@POSIX_MODES
def test_a_folder_above_the_base_is_not_read(tmp_path):
    root = skill_tree(tmp_path / "p", "locked/skills/s")
    os.chmod(root / "locked", 0o111)
    try:
        code, paths, err = found_paths(root, ["locked/skills/*/SKILL.md"])
    finally:
        os.chmod(root / "locked", 0o755)
    assert (code, err) == (0, "") and paths == ["locked/skills/s/SKILL.md"]


@POSIX_MODES
@pytest.mark.parametrize("profile", ["parity", "skf"])
def test_a_static_include_under_an_unreadable_folder(tmp_path, profile):
    root = skill_tree(tmp_path / "p", "noperm/a", "skills/a")
    os.chmod(root / "noperm", 0)
    try:
        code, paths, err = found_paths(root, ["skills/*/SKILL.md", "noperm/a/SKILL.md"], None, "--profile", profile)
    finally:
        os.chmod(root / "noperm", 0o755)
    where = root / "noperm" / "a" / "SKILL.md"
    if profile == "parity":
        assert (code, paths, err) == (2, None, f"EACCES: permission denied, lstat '{where}'\n")
    else:
        assert code == 1 and paths == ["skills/a/SKILL.md"]
        assert err == "skf-skill-check: cannot read noperm/a/SKILL.md: Permission denied\n"


@pytest.mark.skipif(os.name == "nt", reason="POSIX ENOTDIR")
def test_a_static_include_through_a_file_stops_as_in_1_2_0(tmp_path):
    root = skill_tree(tmp_path / "p", "skills/a")
    code, paths, err = found_paths(root, ["skills/a/SKILL.md/x"])
    assert (code, err) == (2, f"ENOTDIR: not a directory, lstat '{root / 'skills' / 'a' / 'SKILL.md' / 'x'}'\n")


NEXT_APP = ("app/[locale]/skills/s1", "app/[slug]/s2", "app/l/s3", "skills/a")


@pytest.mark.parametrize("include, exclude, expected", [
    # picomatch reads [locale] as the class or as the text "[locale]"
    (["app/[locale]/**/SKILL.md"], None, ["app/[locale]/skills/s1/SKILL.md", "app/l/s3/SKILL.md"]),
    (None, ["app/[locale]/**"], ["app/[slug]/s2/SKILL.md", "skills/a/SKILL.md"]),
    (["app/[!x]/**/SKILL.md"], None, ["app/l/s3/SKILL.md"]),  # a negated class is only a class
])
def test_a_bracket_matches_its_class_or_its_own_text(tmp_path, include, exclude, expected):
    root = skill_tree(tmp_path / "p", *NEXT_APP)
    code, paths, err = found_paths(root, include, exclude)
    assert err == "" and paths == expected


def test_the_allowlist_reads_a_bracket_as_a_class_only():
    assert sc.glob_regex("skills/[x]/SKILL.md").match("skills/[x]/SKILL.md")
    assert sc.glob_match("a/x", "a/[x]") and not sc.glob_match("a/[x]", "a/[x]")  # minimatch


@pytest.mark.skipif(os.name == "nt", reason="a line break in a folder name")
def test_a_folder_name_with_a_line_break_is_not_matched(tmp_path):
    root = skill_tree(tmp_path / "p", "skills/a\nb", "skills/c")
    code, paths, err = found_paths(root, ["**/SKILL.md"])
    assert err == "" and paths == ["skills/c/SKILL.md"]
    assert not sc.glob_regex("**/SKILL.md").match("skills/c/SKILL.md\n")


GLOB_PARENTS = {  # pattern -> fast-glob's getBaseDirectory (glob-parent 5.1.2), as Node gave them
    "skills/\\{draft\\}/SKILL.md": "skills/{draft}",
    "**/SKILL.md": ".",
    "skills/*/SKILL.md": "skills",
    "skills/[x/SKILL.md": "skills",
    "skills/\\a/SKILL.md": "skills/\\a",
    "skills/?/SKILL.md": "skills/?",
    "./skills/*/SKILL.md": "./skills",
    "../x/*/SKILL.md": "../x",
    "skills/{a}/SKILL.md": "skills",
    "app/[locale]/**/SKILL.md": "app",
    "a/{b,c}": "a",
    "a/b{c": "a",
    "a/(b|c)/d": "a",
    "a/\\(b|c\\)/d": "a/(b|c)",
    "/abs/x/*": "/abs/x",
    "a/b/": "a/b",
    "a\\*b/c": "a*b",
    "{a,b}/c": ".",
}


@pytest.mark.parametrize("pattern", GLOB_PARENTS)
def test_glob_parent_matches_node(pattern):
    assert sc.glob_parent(pattern) == GLOB_PARENTS[pattern]


def test_glob_tasks_group_patterns_as_fast_glob_does():
    assert sc.glob_tasks(["**/SKILL.md", "skills/a/SKILL.md"]) == [
        ("skills/a", ["skills/a/SKILL.md"], False), (".", ["**/SKILL.md"], True)]
    assert sc.glob_tasks(["skills/*/SKILL.md", "x/*/SKILL.md", "../o/*/SKILL.md", "skills/b/*/SKILL.md"]) == [
        ("../o", ["../o/*/SKILL.md"], True), ("skills", ["skills/*/SKILL.md"], True),
        ("x", ["x/*/SKILL.md"], True), ("skills/b", ["skills/b/*/SKILL.md"], True)]
    assert sc.glob_tasks(["*/SKILL.md", "x/*/SKILL.md"]) == [(".", ["*/SKILL.md", "x/*/SKILL.md"], True)]


# ---------------------------------------------------------------------------
# review of #1323, round 4: writes
# ---------------------------------------------------------------------------


def _open_spy(monkeypatch, victim: Path) -> list[str]:
    """Record every open of the victim file, whatever path led to it."""
    real_open, victim_stat = os.open, os.stat(victim)
    opened: list[str] = []

    def spy(path, flags, *args, **kwargs):
        fd = real_open(path, flags, *args, **kwargs)
        if os.path.samestat(os.fstat(fd), victim_stat):
            opened.append(str(path))
        return fd

    monkeypatch.setattr(sc.os, "open", spy)
    return opened


@pytest.mark.skipif(os.name == "nt", reason="POSIX symlinks swapped during a write")
@pytest.mark.parametrize("dir_fd", [True, False] if sc._DIR_FD_WRITES else [False])
def test_fix_read_back_never_follows_a_file_swapped_for_a_link(tmp_path, monkeypatch, dir_fd):
    path = write(tmp_path / "root" / "skills" / "x" / "SKILL.md", NEEDS_FIX.format("x"))
    # the same bytes outside, so the check that the file is unchanged cannot catch the swap
    victim = write(tmp_path / "outside" / "SKILL.md", NEEDS_FIX.format("x"))
    monkeypatch.setattr(sc, "_DIR_FD_WRITES", dir_fd)
    target_mode = sc._target_mode

    def swapped(stat_result):  # between the stat and the read-back
        mode = target_mode(stat_result)
        os.rename(path, path.with_name("SKILL.md.orig"))
        os.symlink(os.path.join("..", "..", "..", "outside", "SKILL.md"), path)
        return mode

    monkeypatch.setattr(sc, "_target_mode", swapped)
    opened = _open_spy(monkeypatch, victim)
    code, out, err = run(["check", "root", "--fix", "--format", "json"], tmp_path)
    (entry,) = json.loads(out)["fixes"]
    assert (entry["applied"], entry["reason"]) == (False, FIXED_REASONS[1])
    assert path.is_symlink() and victim.read_text(encoding="utf-8") == NEEDS_FIX.format("x")
    assert opened == []  # the file outside the tree is never opened


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="FIFOs")
@pytest.mark.parametrize("dir_fd", [True, False] if sc._DIR_FD_WRITES else [False])
def test_fix_read_back_does_not_block_on_a_fifo_swapped_in(tmp_path, monkeypatch, dir_fd):
    path = write(tmp_path / "root" / "skills" / "x" / "SKILL.md", NEEDS_FIX.format("x"))
    monkeypatch.setattr(sc, "_DIR_FD_WRITES", dir_fd)
    target_mode = sc._target_mode
    done = threading.Event()

    def unblock() -> None:  # a read that blocked is released after 5 s, so a regression fails, not hangs
        deadline = time.monotonic() + 5
        while not done.wait(0.05):
            if time.monotonic() > deadline:
                try:
                    os.close(os.open(path, os.O_WRONLY | os.O_NONBLOCK))
                except OSError:
                    continue
                return

    def swapped(stat_result):
        mode = target_mode(stat_result)
        os.rename(path, path.with_name("SKILL.md.orig"))
        os.mkfifo(path)
        return mode

    monkeypatch.setattr(sc, "_target_mode", swapped)
    helper = threading.Thread(target=unblock, daemon=True)
    helper.start()
    started = time.monotonic()
    try:
        code, out, err = run(["check", "root", "--fix", "--format", "json"], tmp_path)
    finally:
        done.set()
        helper.join(10)
    (entry,) = json.loads(out)["fixes"]
    assert (entry["applied"], entry["reason"]) == (False, FIXED_REASONS[1]) and time.monotonic() - started < 3


@pytest.mark.skipif(os.name == "nt", reason="POSIX symlinks; Windows itself runs this write without O_NOFOLLOW")
def test_fix_by_path_without_o_nofollow_refuses_a_file_swapped_for_a_link(tmp_path, monkeypatch):
    # Windows has no O_NOFOLLOW: the file read back must still be the file checked.
    path = write(tmp_path / "root" / "skills" / "x" / "SKILL.md", NEEDS_FIX.format("x"))
    victim = write(tmp_path / "outside" / "SKILL.md", NEEDS_FIX.format("x"))
    monkeypatch.setattr(sc, "_DIR_FD_WRITES", False)
    monkeypatch.delattr(os, "O_NOFOLLOW")
    target_mode = sc._target_mode

    def swapped(stat_result):
        mode = target_mode(stat_result)
        os.rename(path, path.with_name("SKILL.md.orig"))
        os.symlink(os.path.join("..", "..", "..", "outside", "SKILL.md"), path)
        return mode

    monkeypatch.setattr(sc, "_target_mode", swapped)
    code, out, err = run(["check", "root", "--fix", "--format", "json"], tmp_path)
    (entry,) = json.loads(out)["fixes"]
    assert (entry["applied"], entry["reason"]) == (False, FIXED_REASONS[1])
    assert path.is_symlink() and victim.read_text(encoding="utf-8") == NEEDS_FIX.format("x")


@pytest.mark.skipif(os.name == "nt", reason="names near NAME_MAX past Windows' MAX_PATH")
@pytest.mark.parametrize("dir_fd", [True, False] if sc._DIR_FD_WRITES else [False])
def test_fix_and_report_write_names_near_the_system_limit(tmp_path, monkeypatch, dir_fd):
    monkeypatch.setattr(sc, "_DIR_FD_WRITES", dir_fd)
    path = write(tmp_path / "skills" / "x" / ("s" * 245 + ".md"), NEEDS_FIX.format("x"))
    code, out, err = run(["check", "skills", "--include", "**/*.md", "--fix", "--format", "json"], tmp_path)
    assert (code, err) == (0, "") and json.loads(out)["filesUpdated"] == [f"skills/x/{path.name}"]
    assert path.read_bytes().endswith(b"# B\n")
    report = "r" * 245 + ".json"
    cfg = write(tmp_path / "c.json", json.dumps({"output": {"reportPath": report}}))
    code, out, err = run(["check", "skills", "--config", str(cfg), "--format", "json"], tmp_path)
    assert (code, err) == (0, "") and (tmp_path / report).read_text(encoding="utf-8") == out


@POSIX_MODES
@pytest.mark.parametrize("profile", ["parity", "skf"])
def test_a_read_only_report_file_is_refused(tmp_path, profile):
    skill(tmp_path, "ok", f"name: ok\ndescription: {GOOD}")
    report = write(tmp_path / "r.json", "old\n")
    os.chmod(report, 0o444)
    write(tmp_path / "c.json", json.dumps({"output": {"reportPath": "r.json"}}))
    code, out, err = run(["check", "skills", "--config", "c.json", "--format", "json", "--profile", profile], tmp_path)
    assert (code, out) == (2, "") and report.read_text(encoding="utf-8") == "old\n"
    assert err == (f"Cannot write the report {report}: it is read-only.\n" if profile == "skf"
                   else f"EACCES: permission denied, open '{report}'\n")


@pytest.mark.parametrize("escape", ["\\ud800", "\\udce9"])
def test_a_lone_surrogate_in_the_report_path_is_a_replacement_character(tmp_path, escape):
    skill(tmp_path, "ok", f"name: ok\ndescription: {GOOD}")
    (tmp_path / "c.json").write_text('{"output": {"reportPath": "r' + escape + '.json"}}', encoding="utf-8")
    code, out, err = run(["check", "skills", "--config", "c.json", "--format", "json"], tmp_path)
    assert (code, err) == (0, "") and (tmp_path / "r�.json").read_text(encoding="utf-8") == out


@pytest.mark.skipif(os.name == "nt", reason="POSIX links and folder modes")
@pytest.mark.parametrize("case", ["dangling", "file", "under-dangling", "under-file", "read-only", "read-only-deep",
                                  "loop", "link-behind-closed"])
def test_a_report_folder_that_cannot_be_made_is_worded_as_node_does(tmp_path, case):
    skill(tmp_path, "ok", f"name: ok\ndescription: {GOOD}")
    report, folder, expected = {
        "dangling": ("out/r.json", "out", "ENOENT: no such file or directory"),
        "file": ("out/r.json", "out", "EEXIST: file already exists"),
        "under-dangling": ("out/sub/r.json", "out/sub", "ENOENT: no such file or directory"),
        "under-file": ("out/sub/r.json", "out/sub", "ENOTDIR: not a directory"),
        "read-only": ("ro/new/r.json", "ro/new", "EACCES: permission denied"),
        "read-only-deep": ("ro/new/sub/r.json", "ro/new/sub", "EACCES: permission denied"),
        "loop": ("out/r.json", "out", "ELOOP: too many symbolic links encountered"),
        "link-behind-closed": ("out/r.json", "out", "EACCES: permission denied"),
    }[case]
    if "dangling" in case:
        os.symlink("missing", tmp_path / "out")
    elif "file" in case:
        write(tmp_path / "out", "x\n")
    elif case == "loop":
        os.symlink("out", tmp_path / "out")
    else:
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            pytest.skip("root writes anywhere")
        if case == "link-behind-closed":  # a link into a folder that cannot be searched
            (tmp_path / "ro").mkdir(mode=0o000)
            os.symlink("ro/d", tmp_path / "out")
        else:
            (tmp_path / "ro").mkdir(mode=0o555)
    write(tmp_path / "c.json", json.dumps({"output": {"reportPath": report}}))
    try:
        code, out, err = run(["check", "skills", "--config", "c.json", "--format", "json"], tmp_path)
    finally:
        if (tmp_path / "ro").exists():
            os.chmod(tmp_path / "ro", 0o755)
    assert (code, out, err) == (2, "", f"{expected}, mkdir '{tmp_path / folder}'\n")


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="FIFOs")
@pytest.mark.parametrize("profile", ["parity", "skf"])
def test_a_report_path_that_is_not_a_regular_file_gets_a_plain_reason(tmp_path, profile):
    skill(tmp_path, "ok", f"name: ok\ndescription: {GOOD}")
    os.mkfifo(tmp_path / "r.json")  # never opened, so nothing blocks
    write(tmp_path / "c.json", json.dumps({"output": {"reportPath": "r.json"}}))
    code, out, err = run(["check", "skills", "--config", "c.json", "--format", "json", "--profile", profile], tmp_path)
    assert (code, out, err) == (2, "", f"Cannot write the report {tmp_path / 'r.json'}: it is not a regular file.\n")


# ---------------------------------------------------------------------------
# review of #1323, round 5
# ---------------------------------------------------------------------------

# (frontmatter, what yaml 2.9.1 reads as x)
FLOW_MARKS = [
    ("x: [what is X?, how to Y?]", ["what is X?", "how to Y?"]),
    ("x: {homepage: https://example.com/docs?page=1}", {"homepage": "https://example.com/docs?page=1"}),
    ("x: [?a, a ?b, a?b]", ["?a", "a ?b", "a?b"]),
    ("x: {q: why?}", {"q": "why?"}),
    ("x: {? a : b}", {"a": "b"}),
    ("x: [:rocket:, fast]", [{":rocket": None}, "fast"]),
    ("x: {k: :a, j: [:b]}", {"k": ":a", "j": [":b"]}),
    ('x: {"a":b}', {"a": "b"}),
    ("x: [a:b, 'q':c]", ["a:b", {"q": "c"}]),
    ("x: [a, ?]", ["a", {"": None}]),
    ("x: ! 12", "12"),
    ("x: [! true, ! ~]", ["true", "~"]),
]


def test_question_marks_and_colons_in_flow_are_read_as_yaml_reads_them():
    # in a child: a scanner that stops on a character it cannot consume loops and grows without bound
    check_in_child(f"""
for text, value in {FLOW_MARKS!r}:
    assert sc.load_yaml(text)["x"] == value, (text, sc.load_yaml(text)["x"])
""", timeout=30)


def test_a_tagged_list_or_mapping_can_hold_itself():
    data = sc.load_yaml("a: &a !t [*a]\nb: &b !t {k: *b}\nc: &c !!omap [k: *c]\nd: &d !!pairs [k: *d]\n")
    assert data["a"][0] is data["a"] and data["b"]["k"] is data["b"]
    assert sc.js_string(data["a"]) == "" and set(data) == {"a", "b", "c", "d"}


def fixbraid(levels: int) -> str:
    """Two lists at each level, each holding both lists below it, down to the
    outer list again: the paths through it double with every level."""
    def a(k: int) -> str:
        return f"&A{k} [*R]" if k == levels else f"&A{k} [{a(k + 1)}, {b(k + 1)}]"

    def b(k: int) -> str:
        return f"&B{k} [*R]" if k == levels else f"&B{k} [*B{k + 1}, *A{k + 1}]"

    return f"name: wrong\n{DESC_OK}\nz: &R [{a(1)}, {b(1)}]"


def test_fix_compares_a_braid_pair_by_pair(tmp_path):
    # round 4 unfolded every path to check the fields --fix did not change: 44 s here, 1.2.0 0.3 s
    path = skill(tmp_path, "x", fixbraid(22))
    code, out, err, seconds = run_bounded(["check", "skills", "--fix", "--format", "json"], tmp_path, timeout=60)
    assert (code, err) == (0, "") and seconds < 5
    assert json.loads(out)["filesUpdated"] == ["skills/x/SKILL.md"] and "\nname: x\n" in path.read_text()


def test_fix_bounds_the_comparison_by_the_source(tmp_path, monkeypatch):
    # two look-alike graphs could pair every list with every other: the walk stops at one pair per character
    path = skill(tmp_path, "x", fixbraid(4))
    content, same_data, limits = path.read_text(encoding="utf-8"), sc._same_data, []

    def spy(first, second, limit=None):
        limits.append(limit)
        return same_data(first, second, limit)

    monkeypatch.setattr(sc, "_same_data", spy)
    assert fix(tmp_path)["filesUpdated"] == ["skills/x/SKILL.md"]
    fixed = path.read_text(encoding="utf-8")
    assert limits and all(limit == len(content) + len(fixed) for limit in limits)


def _taken_temp_names(monkeypatch, folder: Path, victim: Path) -> list[str]:
    """The first two temporary names are taken: a link to the victim, then a file."""
    os.symlink(os.path.relpath(victim, folder), folder / ".skf-taken-link.tmp")
    write(folder / ".skf-taken-file.tmp", "planted\n")
    taken, given, real = iter([".skf-taken-link.tmp", ".skf-taken-file.tmp"]), [], sc._temp_name

    def name() -> str:
        given.append(next(taken, None) or real())
        return given[-1]

    monkeypatch.setattr(sc, "_temp_name", name)
    return given


def _temp_open_flags(monkeypatch) -> list[int]:
    real_open, seen = os.open, []

    def spy(path, flags, *args, **kwargs):
        if os.path.basename(str(path)).startswith(".skf-"):
            seen.append(flags)
        return real_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(sc.os, "open", spy)
    return seen


@pytest.mark.skipif(os.name == "nt", reason="POSIX symlinks")
@pytest.mark.parametrize("target", ["fix", "report"])
@pytest.mark.parametrize("dir_fd", [True, False] if sc._DIR_FD_WRITES else [False])
def test_a_taken_temporary_name_is_left_alone_and_the_next_is_tried(tmp_path, monkeypatch, dir_fd, target):
    monkeypatch.setattr(sc, "_DIR_FD_WRITES", dir_fd)
    victim = write(tmp_path / "victim.txt", "keep\n")
    if target == "fix":
        path = write(tmp_path / "skills" / "x" / "SKILL.md", NEEDS_FIX.format("x"))
        args = ["--fix"]
    else:
        skill(tmp_path, "ok", f"name: ok\ndescription: {GOOD}")
        path = tmp_path / "out" / "r.json"
        path.parent.mkdir()
        write(tmp_path / "c.json", json.dumps({"output": {"reportPath": "out/r.json"}}))
        args = ["--config", "c.json"]
    given = _taken_temp_names(monkeypatch, path.parent, victim)
    flags = _temp_open_flags(monkeypatch)
    code, out, err = run(["check", "skills", *args, "--format", "json"], tmp_path)
    assert (code, err) == (0, "")
    assert victim.read_text(encoding="utf-8") == "keep\n" and (path.parent / ".skf-taken-link.tmp").is_symlink()
    assert (path.parent / ".skf-taken-file.tmp").read_text(encoding="utf-8") == "planted\n"
    assert given[:2] == [".skf-taken-link.tmp", ".skf-taken-file.tmp"] and len(given) == 3
    if target == "fix":
        assert json.loads(out)["filesUpdated"] == ["skills/x/SKILL.md"] and path.read_bytes().endswith(b"# B\n")
    else:
        assert path.read_text(encoding="utf-8") == out
    exclusive = os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    assert len(flags) == 3 and all(f & exclusive == exclusive and not f & os.O_TRUNC for f in flags)


@pytest.mark.parametrize("dir_fd", [True, False] if sc._DIR_FD_WRITES else [False])
def test_no_free_temporary_name_keeps_the_file(tmp_path, monkeypatch, dir_fd):
    monkeypatch.setattr(sc, "_DIR_FD_WRITES", dir_fd)
    path = write(tmp_path / "skills" / "x" / "SKILL.md", NEEDS_FIX.format("x"))
    write(path.parent / ".skf-taken.tmp", "planted\n")
    calls: list[int] = []
    monkeypatch.setattr(sc, "_temp_name", lambda: calls.append(1) or ".skf-taken.tmp")
    report = fix(tmp_path)
    assert path.read_text(encoding="utf-8") == NEEDS_FIX.format("x") and len(calls) == 100
    assert (path.parent / ".skf-taken.tmp").read_text(encoding="utf-8") == "planted\n"
    (entry,) = report["fixes"]
    assert (entry["applied"], entry["reason"]) == (False, "no free temporary file name beside the file; it is kept as is")


@pytest.mark.parametrize("profile", ["parity", "skf"])
@pytest.mark.parametrize("code_name, text", [("EROFS", "read-only file system"), ("ETXTBSY", "text file is busy")])
def test_a_report_on_a_read_only_mount_keeps_the_system_code(tmp_path, monkeypatch, profile, code_name, text):
    # a read-only mount, or a report path that names a running program (libuv's wording)
    skill(tmp_path, "ok", f"name: ok\ndescription: {GOOD}")
    report = write(tmp_path / "r.json", "old\n")
    write(tmp_path / "c.json", json.dumps({"output": {"reportPath": "r.json"}}))
    real_open, number = os.open, getattr(errno, code_name)

    def refusing_open(path, flags, *args, **kwargs):  # the report opens for writing as the system refuses it
        if os.path.basename(str(path)) == "r.json" and flags & (os.O_WRONLY | os.O_RDWR):
            raise OSError(number, os.strerror(number), str(path))
        return real_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(sc.os, "open", refusing_open)
    code, out, err = run(["check", "skills", "--config", "c.json", "--format", "json", "--profile", profile], tmp_path)
    assert (code, out, err) == (2, "", f"{code_name}: {text}, open '{report}'\n")
    assert report.read_text(encoding="utf-8") == "old\n"


@pytest.mark.skipif(os.name == "nt", reason="POSIX symlinks")
@pytest.mark.parametrize("profile", ["parity", "skf"])
def test_a_report_path_that_is_a_link_loop_is_eloop(tmp_path, profile):
    skill(tmp_path, "ok", f"name: ok\ndescription: {GOOD}")
    os.symlink("r.json", tmp_path / "r.json")
    write(tmp_path / "c.json", json.dumps({"output": {"reportPath": "r.json"}}))
    code, out, err = run(["check", "skills", "--config", "c.json", "--format", "json", "--profile", profile], tmp_path)
    assert (code, out, err) == (2, "", f"ELOOP: too many symbolic links encountered, open '{tmp_path / 'r.json'}'\n")


def node_received(shown: str) -> str:
    """Node's text for an ASCII path with no quote or line break, already escaped: the quoted
    path, cut at 128 characters with "..." as ERR_INVALID_ARG_VALUE cuts util.inspect's text
    (a long temporary folder reaches the cut)."""
    inspected = f"'{shown}'"
    if len(inspected) > 128:
        inspected = inspected[:128] + "..."
    return f"The argument 'path' must be a string, Uint8Array, or URL without null bytes. Received {inspected}\n"


@pytest.mark.parametrize("profile", ["parity", "skf"])
def test_a_nul_in_the_report_path_gets_the_node_message(tmp_path, profile):
    skill(tmp_path, "ok", f"name: ok\ndescription: {GOOD}")
    write(tmp_path / "c.json", '{"output": {"reportPath": "r\\u0000.json"}}')
    code, out, err = run(["check", "skills", "--config", "c.json", "--format", "json", "--profile", profile], tmp_path)
    shown = str(tmp_path / "r").replace("\\", "\\\\") + "\\x00.json"  # Node's util.inspect of the path
    assert (code, out) == (2, "") and not list(tmp_path.glob("r*"))
    assert err == node_received(shown)


def test_a_config_file_that_is_not_utf8_is_read_as_node_reads_it(tmp_path):
    skill(tmp_path, "ok", f"name: ok\ndescription: {GOOD}")
    (tmp_path / "c.json").write_bytes(b'{"output": {"reportPath": "r\xe9.json"}}')
    code, out, err = run(["check", "skills", "--config", "c.json", "--format", "json"], tmp_path)
    assert (code, err) == (0, "") and (tmp_path / "r�.json").read_text(encoding="utf-8") == out


def test_a_negated_class_never_matches_a_slash(tmp_path):
    skill_tree(tmp_path, "x/y", "xby")
    assert found_paths(tmp_path, ["**/x[!a]y/SKILL.md"])[:2] == (0, ["xby/SKILL.md"])
    assert found_paths(tmp_path, None, ["**/x[!a]y/**"])[1] == ["x/y/SKILL.md"]


@pytest.mark.skipif(os.name == "nt", reason="POSIX absolute paths")
def test_an_absolute_exclude_matches_the_absolute_path(tmp_path):
    root = skill_tree(tmp_path / "root", "skills/a", "skills/b", "skills/c")
    exclude = [(root / "skills" / "b").as_posix() + "/**", (root / "skills" / "c" / "SKILL.md").as_posix()]
    assert found_paths(root, None, exclude)[1] == ["skills/a/SKILL.md"]
    assert found_paths(root, ["skills/c/SKILL.md"], exclude)[1] == []  # a static include too


@pytest.mark.skipif(os.name == "nt", reason="POSIX absolute paths")
def test_an_include_that_starts_with_two_slashes_keeps_them(tmp_path):
    root = skill_tree(tmp_path / "root", "skills/a", "skills/b")
    assert found_paths(root, ["/" + root.as_posix() + "/skills/*/SKILL.md"])[1] == ["skills/a/SKILL.md", "skills/b/SKILL.md"]
    assert found_paths(root, ["/" + root.as_posix() + "/skills/a/SKILL.md"])[1] == ["skills/a/SKILL.md"]


def test_a_segment_that_starts_with_a_bang_is_negated_while_walking(tmp_path):
    # fast-glob tests each folder against the segment alone, where picomatch reads "!" as "not"
    skill_tree(tmp_path, "skills/!n", "skills/n", "skills/m")
    assert found_paths(tmp_path, ["skills/!*/SKILL.md"])[1] == []
    assert found_paths(tmp_path, ["skills/!n*/SKILL.md"])[1] == ["skills/!n/SKILL.md"]
    assert found_paths(tmp_path, ["skills/!(n)/SKILL.md"])[0] == 2  # an extglob stays refused


@pytest.mark.parametrize("where", ["include", "exclude"])
@pytest.mark.parametrize("pattern, what", [
    ("skills/a|b/SKILL.md", 'a "|"'), ('skills/"q"/SKILL.md', "a double quote"), ("skills/\\d/SKILL.md", '"\\d"'),
    ("skills/a/\\S*.md", '"\\S"'), ("skills/[\\d]/SKILL.md", '"\\d"'), ("skills/[!\\w-]*/SKILL.md", '"\\w"'),
])
def test_regular_expression_text_in_a_pattern_is_refused(tmp_path, where, pattern, what):
    skill_tree(tmp_path, "skills/a")
    code, found, err = found_paths(tmp_path, *([[pattern]] if where == "include" else [None, [pattern]]))
    assert (code, found) == (2, None)
    assert err == (f'Unsupported {where} pattern "{pattern}": skill-check 1.2.0 reads {what} there as regular-expression'
                   " syntax, which skf-skill-check does not support; use {a,b} braces for alternatives, or a bracket"
                   " such as [|] for the character itself.\n")


@pytest.mark.skipif(os.name == "nt", reason='"|" and \'"\' in folder names')
def test_a_bracket_or_an_escape_keeps_the_character_itself(tmp_path):
    skill_tree(tmp_path, "skills/a|b", 'skills/"q"', "skills/a")
    assert found_paths(tmp_path, ["skills/a[|]b/SKILL.md"])[1] == ["skills/a|b/SKILL.md"]
    assert found_paths(tmp_path, ['skills/["]q["]/SKILL.md'])[1] == ['skills/"q"/SKILL.md']
    assert found_paths(tmp_path, ["skills/*/S*.md"], ["skills/a\\|b/**"])[1] == [
        'skills/"q"/SKILL.md', "skills/a/SKILL.md"]  # an escaped "|" is the character itself, as in picomatch


@pytest.mark.parametrize("profile", ["parity", "skf"])
def test_an_include_that_leaves_the_folder_never_fixes_outside(tmp_path, profile):
    outside = write(tmp_path / "outside" / "o" / "SKILL.md", NEEDS_FIX.format("o"))
    (tmp_path / "repo").mkdir()
    cfg = write(tmp_path / "c.json", json.dumps({"include": ["../outside/*/SKILL.md"]}))
    code, out, err = run(["check", ".", "--fix", "--format", "json", "--config", str(cfg), "--profile", profile],
                         tmp_path / "repo")
    report = json.loads(out)
    assert outside.read_text(encoding="utf-8") == NEEDS_FIX.format("o") and report["filesUpdated"] == []
    assert [(f["applied"], f["reason"]) for f in report["fixes"]] == [
        (False, "its real path is outside the scanned root; the file is kept as is")]


# review of #1323, round 6: brackets, --fix comparison, report errors

DASH_FOLDERS = ("_draft", "-wip", "alpha", "+plus", ",x", ".hidden", "9lives")
DASH_CLASSES = {  # include -> the folders 1.2.0 finds (picomatch compiles "[!_-]" to "[^_\-/]")
    "skills/[!_-]*/SKILL.md": ["+plus", ",x", ".hidden", "9lives", "alpha"],
    "skills/[!.-]*/SKILL.md": ["+plus", ",x", "9lives", "_draft", "alpha"],
    "skills/[!+-]*/SKILL.md": [",x", ".hidden", "9lives", "_draft", "alpha"],
    "skills/[!a-z0-9-]*/SKILL.md": ["+plus", ",x", ".hidden", "_draft"],
    "skills/[!-]*/SKILL.md": ["+plus", ",x", ".hidden", "9lives", "_draft", "alpha"],
    "skills/[!-_]*/SKILL.md": ["+plus", ",x", ".hidden", "9lives", "alpha"],
    "skills/[+--]*/SKILL.md": ["+plus", ",x", "-wip"],
    "skills/[!_\\-]*/SKILL.md": ["+plus", ",x", ".hidden", "9lives", "alpha"],
}


@pytest.mark.parametrize("include", DASH_CLASSES)
def test_a_dash_is_a_range_only_between_two_members(tmp_path, include):
    skill_tree(tmp_path, *(f"skills/{folder}" for folder in DASH_FOLDERS))
    code, found, err = found_paths(tmp_path, [include])
    assert err == "" and sorted(found) == sorted(f"skills/{folder}/SKILL.md" for folder in DASH_CLASSES[include])


def test_a_dash_at_the_end_of_a_negated_class_in_an_exclude_and_the_allowlist(tmp_path):
    skill_tree(tmp_path, *(f"skills/{folder}" for folder in DASH_FOLDERS))
    assert sorted(found_paths(tmp_path, None, ["skills/[!_-]*/**"])[1]) == ["skills/-wip/SKILL.md", "skills/_draft/SKILL.md"]
    # minimatch reads the allowlist the same way: "-" last is the character
    assert [sc.glob_match(f"t/{folder}", "t/[!_-]*") for folder in DASH_FOLDERS] == [
        False, False, True, True, True, True, True]
    assert sc.glob_match("t/-x", "t/[!a-z0-9-]*") is False and sc.glob_match("t/,x", "t/[!+-]*") is True


def test_a_range_out_of_order_is_dropped_by_minimatch_and_fails_picomatch():
    assert sc.glob_match("t/_x", "t/[z-a_]*") and sc.glob_match("t/b", "t/[z-ab]*") and not sc.glob_match("t/z", "t/[z-ab]*")
    assert not sc.glob_match("t/a", "t/[z-a]*") and not sc.glob_match("t/a", "t/[!z-a]*")  # nothing left: no match
    assert not sc.glob_match("t/a", "t/[a-[:alpha:]]*")  # minimatch: a range to a POSIX class poisons the glob
    assert sc.glob_regex("t/[z-ab]*") is sc._NEVER  # picomatch: the whole regex is invalid


def test_a_bracket_compiles_without_a_python_warning():
    import uuid
    import warnings
    tag = uuid.uuid4().hex  # a fresh pattern each run, past re's cache
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        for pattern in ("x[!a--]y", "x[+--]y", "x[&&]y", "x[~~]y", "x[||]y", "x[!---]y", "x[[[]y", "x[z--]y"):
            sc.glob_regex(f"{pattern}{tag}")
            sc.glob_regex(f"{pattern}{tag}", picomatch=False)


def test_an_escape_inside_a_bracket_that_javascript_reads_otherwise_is_refused():
    for pattern, what in (("skills/[\\d]/SKILL.md", "\\d"), ("skills/[\\b]/SKILL.md", "\\b"),
                          ("skills/[a\\0]/SKILL.md", "\\0"), ("skills/[\\x41]/SKILL.md", "\\x"),
                          ("skills/[!\\s]/SKILL.md", "\\s")):
        assert sc._raw_regex_text(pattern) == what
    for pattern in ("skills/[\\B]/SKILL.md", "skills/[\\-a]/SKILL.md", "skills/[\\]]/SKILL.md",
                    "skills/[\\q]/SKILL.md", "skills/[\\\\d]/SKILL.md", "skills/[\\8]/SKILL.md"):
        assert sc._raw_regex_text(pattern) is None, pattern  # the character itself in JavaScript too


REBIND_FIXES = {  # frontmatter -> whether --fix moves the name key (field_order)
    # the moved name's anchor makes *a in description name [p, [p, *a]]: String() "p,p," for "p,"
    "z: &a [p, *a]\ndescription: *a\nname: &a [p, [p, *a]]": False,
    # the same in a field --fix keeps (w)
    "description: Use when the frontmatter of a skill must be fixed by the tool.\nz: &a [p, *a]\n"
    "name: &a [p, [p, *a]]\nw: *a": False,
    # the alias names a list of the same shape: the same data
    "z: &a [p, [p, *a]]\ndescription: *a\nname: &a [p, [p, *a]]": True,
}


@pytest.mark.parametrize("frontmatter", REBIND_FIXES)
def test_fix_keeps_a_file_where_the_moved_name_rebinds_an_alias(tmp_path, frontmatter):
    path = skill(tmp_path, "x", frontmatter, "\n# B\n")
    before = path.read_text(encoding="utf-8")
    # in a bounded child: a comparison that pairs lists loosely can walk two cycles forever
    code, out, err, _ = run_bounded(["check", "skills", "--fix", "--format", "json"], tmp_path, timeout=60)
    assert out, err
    report = json.loads(out)
    assert code == (0 if REBIND_FIXES[frontmatter] else 1)  # a field_order not fixed stays an error
    field_order = [f for f in report["fixes"] if f["ruleId"] == "frontmatter.field_order"]
    if REBIND_FIXES[frontmatter]:
        assert report["filesUpdated"] == ["skills/x/SKILL.md"] and field_order[0]["applied"]
        assert path.read_text(encoding="utf-8").startswith("---\nname: &a [p, [p, *a]]\ndescription: *a\n")
    else:
        assert report["filesUpdated"] == [] and path.read_text(encoding="utf-8") == before
        assert [(f["applied"], f["reason"]) for f in field_order] == [
            (False, "the edit could not be verified by parsing it back; the file is kept as is")]


@pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0, reason="POSIX folder modes, not as root")
@pytest.mark.parametrize("profile", ["parity", "skf"])
def test_the_report_probe_opens_the_report_without_truncating_it(tmp_path, monkeypatch, profile):
    skill(tmp_path, "ok", f"name: ok\ndescription: {GOOD}")
    report = write(tmp_path / "out" / "r.json", "old\n")
    write(tmp_path / "c.json", json.dumps({"output": {"reportPath": "out/r.json"}}))
    real_open, flags = os.open, []

    def spy(path, flag, *args, **kwargs):
        if os.path.basename(str(path)) == "r.json":
            flags.append(flag)
        return real_open(path, flag, *args, **kwargs)

    monkeypatch.setattr(sc.os, "open", spy)
    report.parent.chmod(0o555)  # the report can be opened, but no temporary file made beside it
    try:
        code, out, err = run(["check", "skills", "--config", "c.json", "--format", "json", "--profile", profile],
                             tmp_path)
    finally:
        report.parent.chmod(0o755)
    assert (code, out) == (2, "") and report.read_text(encoding="utf-8") == "old\n"
    assert err == (f"EACCES: permission denied, open '{report}'\n" if profile == "parity" else
                   f"Cannot write the report {report}: the folder is read-only; the file is kept as is\n")
    (probe,) = flags
    assert probe & os.O_ACCMODE == os.O_WRONLY and probe & os.O_NONBLOCK and probe & os.O_NOFOLLOW
    assert not probe & (os.O_TRUNC | os.O_CREAT)


NUL_SHOWN = [  # a path with a NUL -> Node 26's "Received" text (ERR_INVALID_ARG_VALUE, util.inspect)
    ("/tmp/nx/r\x85\x9f\0.json", "'/tmp/nx/r\\x85\\x9F\\x00.json'"),
    ("/tmp/nx/" + "a" * 150 + "\0.json", "'/tmp/nx/" + "a" * 119 + "..."),
    ("/tmp/nx/" + "b" * 60 + "\n" + "c" * 60 + "\0.json", "'/tmp/nx/" + "b" * 60 + "\\n' +\n  '" + "c" * 50 + "..."),
    ("/tmp/nx/r\n\0.json", "'/tmp/nx/r\\n\\x00.json'"),
    ("/tmp/nx/a'\n" + "q" * 80 + '"`\n\0.json', "\"/tmp/nx/a'\\n\" +\n  '" + "q" * 80 + "\"`\\n' +\n  '\\x00.json'"),
    ("/tmp/nx/" + "\U0001F600" * 70 + "\0.json", "'/tmp/nx/" + "\U0001F600" * 59 + "\ufffd..."),
    ("/tmp/nx/r'\0.json", "\"/tmp/nx/r'\\x00.json\""),
    ("/tmp/nx/r\ud800\0.json", "'/tmp/nx/r\\ud800\\x00.json'"),
    ("/tmp/nx/\ud800" + "a" * 150 + "\0.json", "'/tmp/nx/\\ud800" + "a" * 113 + "..."),  # escaped before the cut
    ("/tmp/nx/" + "\x01" * 40 + "\0.json", "'/tmp/nx/" + "\\x01" * 29 + "\\x0..."),
]


@pytest.mark.parametrize("path, shown", NUL_SHOWN, ids=range(len(NUL_SHOWN)))
def test_a_path_with_a_nul_is_shown_as_node_inspects_it(path, shown):
    with pytest.raises(sc.CliError) as refused:
        sc._refuse_nul(path)
    assert str(refused.value) == f"The argument 'path' must be a string, Uint8Array, or URL without null bytes. Received {shown}"


@pytest.mark.skipif(os.name == "nt", reason="POSIX paths in the message")
@pytest.mark.parametrize("profile", ["parity", "skf"])
@pytest.mark.parametrize("report_path, refused_rel, shown_rel", [
    ("out/a\u0000b/r.json", "out/a\u0000b", "out/a\\x00b"),
    ("out/sub/r\u0000.json", "out/sub/r\u0000.json", "out/sub/r\\x00.json")])
def test_a_nul_in_the_report_folder_names_the_folder_and_one_in_the_name_comes_after_it(
        tmp_path, monkeypatch, profile, report_path, refused_rel, shown_rel):
    skill(tmp_path, "ok", f"name: ok\ndescription: {GOOD}")
    write(tmp_path / "c.json", json.dumps({"output": {"reportPath": report_path}}))
    shown_paths = []  # the path refused, whole: a long temporary folder pushes its end past Node's cut
    real_text = sc._js_invalid_arg_text
    monkeypatch.setattr(sc, "_js_invalid_arg_text", lambda value: shown_paths.append(value) or real_text(value))
    code, out, err = run(["check", "skills", "--config", "c.json", "--format", "json", "--profile", profile], tmp_path)
    shown = f"{tmp_path}/{shown_rel}"
    assert (code, out) == (2, "")
    assert shown_paths == [f"{tmp_path}/{refused_rel}"]
    assert err == node_received(shown)
    # 1.2.0 makes the report's folders before writeFileSync refuses the name; skf refuses before anything
    assert (tmp_path / "out" / "sub").is_dir() == ("sub" in report_path and profile == "parity")


# --------------------------------------------------------------------------- tool.version: SKF's record

_hc_spec = importlib.util.spec_from_file_location(
    "skf_health_check_seen_for_skill_check", REPO / "skills" / "bmod-skf" / "scripts" / "skf-health-check-seen.py")
health_check = importlib.util.module_from_spec(_hc_spec)
_hc_spec.loader.exec_module(health_check)


def _skf_record(skills: Path, version: str | None = None, text: str | None = None) -> None:
    """SKF's record, bmod-skf/bmod.toml, in the skills folder `skills`, as the skills CLI installs it."""
    write(skills / "bmod-skf" / "bmod.toml",
          text if text is not None else f'[bmod]\nname = "bmod-skf"\nversion = "{version}"\n')


def _run_copy(scripts: Path, cwd: Path, home: Path, fmt: str) -> dict:
    """Run a copy of the script placed in `scripts` from `cwd`, with `home` as the home folder; its parsed output."""
    scripts.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(SCRIPT, scripts / SCRIPT.name)
    home.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "HOME": str(home), "USERPROFILE": str(home)}
    proc = subprocess.run([sys.executable, str(scripts / SCRIPT.name), "check", "skills", "--format", fmt],
                          cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def test_tool_version_in_a_project_install_is_the_record_in_the_agent_skills_folder(tmp_path):
    """`bmad setup skf` copies the script into <project>/_bmad/skf/scripts/ without the record, which the skills CLI
    put in the project's agent skills folder: the check names that version, not "unknown"."""
    project = tmp_path / "project"
    skill(project, "ok")
    _skf_record(project / ".claude" / "skills", "13.1.0")
    scripts = project / "_bmad" / "skf" / "scripts"
    report = _run_copy(scripts, project, tmp_path / "home", "json")
    assert report["tool"]["version"] == "13.1.0"
    sarif = _run_copy(scripts, project, tmp_path / "home", "sarif")
    assert sarif["runs"][0]["tool"]["driver"]["version"] == "13.1.0"


def test_tool_version_in_the_source_tree_is_the_record_beside_the_scripts_folder(tmp_path):
    """A checkout's, a plugin's or an agent's skills folder holds the record beside scripts/: only that one counts."""
    skill(tmp_path, "ok")
    _skf_record(tmp_path / "src" / "skills", "9.9.9")
    _skf_record(tmp_path / ".claude" / "skills", "13.1.0")  # a project record, not this script's
    report = _run_copy(tmp_path / "src" / "skills" / "bmod-skf" / "scripts", tmp_path, tmp_path / "home", "json")
    assert report["tool"]["version"] == "9.9.9"


def test_tool_version_of_the_checkout_is_its_record():
    import tomllib

    record = tomllib.loads((SCRIPT.parent.parent / "bmod.toml").read_text(encoding="utf-8"))
    assert sc.skf_version() == record["bmod"]["version"]


@pytest.mark.parametrize("layout", ["project", "home", "both", "none", "broken-first", "sorted", "home-is-project"])
def test_tool_version_finds_the_record_skf_health_check_seen_finds(tmp_path, monkeypatch, layout):
    """skf_version searches the folders skf-health-check-seen.py's record_version searches, in the same order."""
    project, home = tmp_path / "project", tmp_path / "home"
    scripts = project / "_bmad" / "skf" / "scripts"
    scripts.mkdir(parents=True)
    home.mkdir()
    if layout in ("project", "both"):
        _skf_record(project / ".claude" / "skills", "13.1.0")
    if layout in ("home", "both"):
        _skf_record(home / ".agents" / "skills", "13.0.9")
    if layout == "broken-first":
        _skf_record(project / ".a" / "skills", text="[bmod\nversion = 1\n")
        _skf_record(project / ".b" / "skills", "13.1.1")
    if layout == "sorted":
        _skf_record(project / ".claude" / "skills", "13.1.0")
        _skf_record(project / ".agents" / "skills", "13.0.0")
    if layout == "home-is-project":
        _skf_record(project / ".claude" / "skills", "13.1.0")
        home = project
    monkeypatch.setattr(sc, "__file__", str(scripts / SCRIPT.name))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    expected = {"project": "13.1.0", "home": "13.0.9", "both": "13.1.0", "none": "unknown",
                "broken-first": "13.1.1", "sorted": "13.0.0", "home-is-project": "13.1.0"}[layout]
    assert sc.skf_version() == expected
    assert (health_check.record_version(scripts, home=home) or "unknown") == expected
