#!/usr/bin/env python3
"""Tests for compare-signatures.py, the signature comparator in shadow (design-142 comparator, pull request 1).

The script compares each documented signature with the extracted one beside the judges and changes nothing they
decided. These tests pin: the names it takes from score-signatures.py; the table of answers in
test/fixtures/signature-comparator/answers.json, one row per undecided code among them; planted errors that must never
stay a match; that it writes the shadow file and the report section and nothing else; that it never halts a run (every
failure exits 1 with one line and leaves the report as it was); the judgeUnsure cell; and that hostile text cannot
break the section or the file."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import random
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = REPO_ROOT / "skills" / "skf-test-skill" / "scripts"
SCRIPT = SCRIPTS / "compare-signatures.py"
ANSWERS = REPO_ROOT / "test" / "fixtures" / "signature-comparator" / "answers.json"

sys.dont_write_bytecode = True
_spec = importlib.util.spec_from_file_location("compare_signatures", SCRIPT)
cs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cs)
cs._load()

# The names the comparator takes from score-signatures.py. A rename there must fail here, not in a run.
TAKEN = ("load_results", "_form_index", "_form_text", "_parameters", "_parameter_difference", "_type_key",
         "_types_match", "TS_JS_EXTENSIONS", "LOWERCASE_TYPES", "TYPE_NAME_RE", "ELLIPSES", "_group", "_split",
         "_after_parens", "_source_lines", "_extension", "_path", "_compact", "_states_return", "_gives_usage")


def test_the_names_taken_from_the_scorer_are_exactly_these_and_each_still_exists():
    assert cs.IMPORTED == TAKEN
    spec = importlib.util.spec_from_file_location("score_signatures_names", SCRIPTS / "score-signatures.py")
    scorer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(scorer)
    assert [name for name in TAKEN if not hasattr(scorer, name)] == []
    used = set(re.findall(r"\bss\.(\w+)", SCRIPT.read_text(encoding="utf-8")))
    assert used <= set(TAKEN), f"the script uses names it does not declare: {sorted(used - set(TAKEN))}"
    assert all(name in cs.__doc__ for name in TAKEN)


def _rows():
    return json.loads(ANSWERS.read_text(encoding="utf-8"))["rows"]


def test_the_table_s_comparator_is_the_script_s():
    assert json.loads(ANSWERS.read_text(encoding="utf-8"))["comparator"] == cs.COMPARATOR


@pytest.mark.parametrize("row", _rows(), ids=lambda row: row["case"])
def test_each_answer_of_the_table(row, tmp_path):
    decl = row["declaration"]
    if decl is not None and row["source"] is not None:
        path = tmp_path / decl["source_file"]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(row["source"], encoding="utf-8")
    answer, code, _ = cs.decide(row["form"], [dict(decl)] if decl else [], str(tmp_path))
    assert (answer, code if answer == "undecided" else "") == (row["expected"], row["code"]), row["cause"]


def test_the_table_holds_a_row_for_each_undecided_code_but_method():
    codes = {row["code"] for row in _rows() if row["expected"] == "undecided"}
    assert set(cs.CODES) - codes == {"method"}
    assert codes <= set(cs.CODES)


PY_SOURCE = 'def f(a: int, b: str = "x") -> bool:'
TS_SOURCE = "export function f(a: number, b?: string): boolean {"


def _decl(file, sig, names, ret):
    return {"export_name": "f", "source_file": file, "export_type": "function", "signature": sig,
            "params": [{"name": n} for n in names], "return_type": ret}


PLANTED = [
    ("py", PY_SOURCE, "a.py", "bool", {"params": 'a: int, b: str = "x"', "return_type": "bool"}, [
        {"params": 'c: int, b: str = "x"'},                       # rename
        {"params": 'b: str = "x"'},                               # drop a required parameter
        {"params": 'a: int, b: str = "x", c: int'},               # add
        {"params": 'b: str = "x", a: int'},                       # swap
        {"params": 'a: str, b: str = "x"'},                       # a builtin type
        {"usage_signature": "f(1, 2, 3)"},                        # a call argument too many
        {"usage_signature": "f(b='y')"},                          # a call that leaves out the required one
        {"params": "a, c"},                                       # a bare name the source lacks
    ]),
    ("ts", TS_SOURCE, "a.ts", "boolean", {"params": "a: number, b?: string", "return_type": "boolean"}, [
        {"params": "a: number, c?: string"},
        {"params": "b?: string"},
        {"params": "a: number, b?: string, c: number"},
        {"params": "b?: string, a: number"},
        {"params": "a: string, b?: string"},
        {"usage_signature": "f(1, 'x', 2)"},
        {"usage_signature": "f()"},
    ]),
]


@pytest.mark.parametrize("lang,source,file,ret,right,wrong", PLANTED, ids=[p[0] for p in PLANTED])
def test_a_planted_error_never_stays_a_match(lang, source, file, ret, right, wrong, tmp_path):
    decl = _decl(file, source, ["a", "b"], ret)
    assert cs.decide(right, [dict(decl)], str(tmp_path))[0] == "match"
    answers = [(form, cs.decide(form, [dict(decl)], str(tmp_path))[0]) for form in wrong]
    assert [form for form, answer in answers if answer == "match"] == []
    assert [form for form, answer in answers if answer != "mismatch"] == []


# --------------------------------------------------------------------------
# A small run: one Python function, its plan, its extraction and one judge result
# --------------------------------------------------------------------------


def _run_dir(tmp_path, mismatches=(), undecided=None, forms=None, source=PY_SOURCE):
    run, src, version = tmp_path / "run", tmp_path / "src", tmp_path / "forge" / "skill" / "1.0.0"
    for folder in (run, src / "pkg", version):
        folder.mkdir(parents=True)
    (src / "pkg" / "m.py").write_text(source + "\n    return True\n", encoding="utf-8")
    documented = forms or [{"params": 'a: int, b: str = "x"', "return_type": "bool"}]
    check = {"name": "f", "line": 1, "signatureLine": 1, "documented": documented[0]}
    if documented[1:]:
        check["alternatives"] = documented[1:]
    (run / "signature-plan.json").write_text(json.dumps({"compared": 1, "files": [{"file": "pkg/m.py", "checks": [check]}],
                                                         "batches": [{"files": ["pkg/m.py"], "checks": 1}]}), encoding="utf-8")
    (run / "extract-full.json").write_text(json.dumps({"exports": [{**_decl("pkg/m.py", source, ["a", "b"], "bool"), "line": 1}]}),
                                           encoding="utf-8")
    result = {"file": "pkg/m.py", "signature_mismatches": list(mismatches)}
    if undecided is not None:
        result["undecided"] = undecided
    (run / "signatures-1.txt").write_text(json.dumps(result), encoding="utf-8")
    report = version / "test-report-skill.md"
    report.write_text("---\nscore: 99\n---\n# Test Report\n\n## Claim Checks (advisory)\n\nNone.\n", encoding="utf-8")
    return run, src, version, report


def _args(run, src, version, report, results=None):
    return ["run", "--plan", str(run / "signature-plan.json"), "--extraction", str(run / "extract-full.json"),
            "--source-root", str(src), "--run-id", "20261221T000000Z-abcd1234",
            *[x for r in (results or [run / "signatures-1.txt"]) for x in ("--results", str(r))],
            "--report", str(report), "--output", str(version / "signature-shadow-20261221T000000Z-abcd1234.json")]


def _cli(args):
    return subprocess.run([sys.executable, "-I", str(SCRIPT), *args], capture_output=True, text=True, timeout=120)


def _mismatch(**more):
    return {"name": "f", "line": 1, "source_sig": PY_SOURCE, "documented_sig": 'a: int, b: str = "x"',
            "issue": "the judge's reason", **more}


def _tree(*folders):
    return {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for f in folders for p in sorted(f.rglob("*")) if p.is_file()}


def test_a_run_writes_the_file_and_the_section_and_nothing_else(tmp_path):
    run, src, version, report = _run_dir(tmp_path)
    before = _tree(tmp_path)
    done = _cli(_args(run, src, version, report))
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    assert set(out) == {"status", "forms", "output"} and out["forms"] == 1
    after = _tree(tmp_path)
    shadow = version / "signature-shadow-20261221T000000Z-abcd1234.json"
    assert set(after) - set(before) == {str(shadow)}
    assert {p for p in before if before[p] != after[p]} == {str(report)}
    data = json.loads(shadow.read_text(encoding="utf-8"))
    assert "skill" not in data and data["comparator"] == cs.COMPARATOR and len(data["rules"]) == 12
    assert data["counts"] == {"forms": 1, "bothMatch": 1, "bothMismatch": 0, "judgeOnly": 0, "scriptOnly": 0,
                              "judgeUnsure": 0, "undecided": 0}
    assert data["forms"][0][1:] == ["py/signature", "bothMatch"]


def test_the_section_is_appended_and_a_second_run_replaces_it(tmp_path):
    run, src, version, report = _run_dir(tmp_path)
    old = report.read_text(encoding="utf-8")
    assert _cli(_args(run, src, version, report)).returncode == 0
    once = report.read_text(encoding="utf-8")
    assert once.startswith(old) and once.count(cs.HEADING) == 1
    report.write_text(once + "\n## Later Section\n\nkept\n", encoding="utf-8")
    assert _cli(_args(run, src, version, report)).returncode == 0
    twice = report.read_text(encoding="utf-8")
    assert twice.startswith(old) and twice.count(cs.HEADING) == 1 and twice.endswith("## Later Section\n\nkept\n")


def test_every_mismatch_still_prints_three_keys_and_no_verdict(tmp_path):
    forms = [{"params": "c: int"}, {"usage_signature": "f(1, 2, 3)"}]
    run, src, version, report = _run_dir(tmp_path, forms=forms, mismatches=[_mismatch(documented_sig="c: int")])
    done = _cli(_args(run, src, version, report))
    assert done.returncode == 0, done.stderr
    assert set(json.loads(done.stdout)) == {"status", "forms", "output"}
    data = json.loads((version / "signature-shadow-20261221T000000Z-abcd1234.json").read_text(encoding="utf-8"))
    assert [f[2] for f in data["forms"]] == ["bothMismatch", "scriptOnly"]


def test_a_name_the_judge_left_open_is_no_agreement(tmp_path):
    item = {"export": "f", "at": "pkg/m.py:1", "rule": "the sentence the judge quotes", "reading": "r", "other_gap": "none"}
    run, src, version, report = _run_dir(tmp_path, undecided=[item])
    assert _cli(_args(run, src, version, report)).returncode == 0
    data = json.loads((version / "signature-shadow-20261221T000000Z-abcd1234.json").read_text(encoding="utf-8"))
    assert data["counts"]["judgeUnsure"] == 1 and data["counts"]["bothMatch"] == 0
    assert data["items"][0]["cell"] == "judgeUnsure" and data["items"][0]["judge"] == "the sentence the judge quotes"


def test_a_method_s_check_is_undecided(tmp_path):
    forms, items = cs.compare({"files": [{"file": "pkg/m.py", "checks": [
        {"name": "Owner.f", "member": "f", "line": 1, "documented": {"params": "a"}}]}]}, [], [], str(tmp_path))
    assert forms[0][2:] == ["undecided", "method"] and items == []


HOSTILE = "line one\n## Not A Heading\n<!-- open\n# Title\n`tick` \u202e\x00 | bar"


def test_hostile_text_cannot_break_the_section_or_the_file(tmp_path):
    run, src, version, report = _run_dir(tmp_path, mismatches=[_mismatch(issue=HOSTILE)])
    assert _cli(_args(run, src, version, report)).returncode == 0
    text = report.read_text(encoding="utf-8")
    tail = text[text.index(cs.HEADING):]
    assert [line for line in tail.splitlines() if line.startswith("#")] == [cs.HEADING]
    assert "<!--" not in tail and "\u202e" not in tail and "\x00" not in tail
    data = json.loads((version / "signature-shadow-20261221T000000Z-abcd1234.json").read_text(encoding="utf-8"))
    assert data["items"][0]["judge"] == HOSTILE


def _broken(tmp_path, how):
    run, src, version, report = _run_dir(tmp_path)
    results = None
    if how == "missing plan":
        (run / "signature-plan.json").unlink()
    elif how == "broken json":
        (run / "extract-full.json").write_text("{", encoding="utf-8")
    elif how == "not utf-8":
        (run / "signature-plan.json").write_bytes(b"\xff\xfe{}")
    elif how == "schema":
        (run / "signatures-1.txt").write_text(json.dumps({"file": "pkg/m.py", "signature_mismatches": [{"name": 1}]}),
                                              encoding="utf-8")
    elif how == "no judge result":
        (run / "signatures-1.txt").write_text(json.dumps({"file": "pkg/other.py", "signature_mismatches": []}),
                                              encoding="utf-8")
    elif how == "no results flag":
        results = []
    return run, src, version, report, results


@pytest.mark.parametrize("how", ["missing plan", "broken json", "not utf-8", "schema", "no judge result", "no results flag"])
def test_it_never_halts_a_run_and_leaves_the_report_as_it_was(how, tmp_path):
    run, src, version, report, results = _broken(tmp_path, how)
    old = report.read_bytes()
    args = _args(run, src, version, report)
    if results == []:
        args = [a for i, a in enumerate(args) if a != "--results" and (i == 0 or args[i - 1] != "--results")]
    done = _cli(args)
    assert done.returncode == 1 and done.stdout == ""
    assert len(done.stderr.strip().splitlines()) == 1 and done.stderr.startswith("error: ")
    assert report.read_bytes() == old
    assert not list(version.glob("signature-shadow-*")) and not list(version.glob("*.skf-tmp"))


def test_the_rules_hash_takes_the_judge_file_once_it_exists(tmp_path, monkeypatch):
    rules, judge = tmp_path / "signature-comparison-rules.md", tmp_path / "signature-judge.md"
    rules.write_text("rules\n", encoding="utf-8")
    monkeypatch.setattr(cs, "RULES_FILES", (rules, judge))
    alone = cs.rules_hash()
    assert alone == hashlib.sha256(b"rules\n").hexdigest()[:12]
    judge.write_text("judge\n", encoding="utf-8")
    assert cs.rules_hash() != alone


# --------------------------------------------------------------------------
# A generator with an oracle: forms right by construction never give a mismatch, and a planted count, name, order,
# optionality or builtin type never gives a match
# --------------------------------------------------------------------------

TYPES = {"py": ["int", "str", "bool", "float", "bytes"], "ts": ["number", "string", "boolean"], "js": [None]}
DEFAULTS = {"int": "0", "str": '"x"', "bool": "False", "float": "1.5", "bytes": 'b""', "number": "0",
            "string": "'x'", "boolean": "false", None: "1"}
EXTS = {"py": "a.py", "ts": "a.ts", "js": "a.js"}


def _gen_params(rng, lang):
    names = rng.sample(["alpha", "beta", "gamma", "delta", "eps", "zeta", "eta"], rng.randint(1, 5))
    required = rng.randint(0, len(names))
    return [{"name": n, "type": rng.choice(TYPES[lang]), "optional": i >= required} for i, n in enumerate(names)]


def _write(params, lang, typed=True, default_for=()):
    out = []
    for p in params:
        typ = p["type"] if typed and p["type"] else None
        opt = p["optional"] or p["name"] in default_for
        if lang == "py":
            out.append(p["name"] + (f": {typ}" if typ else "") + (f" = {DEFAULTS[p['type']]}" if opt else ""))
        elif lang == "ts" and typ:
            out.append(p["name"] + ("?" if opt else "") + f": {typ}")
        else:
            out.append(p["name"] + (f" = {DEFAULTS[p['type']]}" if opt else ""))
    return ", ".join(out)


def _source(params, lang, ret):
    if lang == "py":
        return f"def f({_write(params, lang)}) -> {ret}:"
    if lang == "ts":
        return f"export function f({_write(params, lang)}): {ret} {{"
    return f"export function f({_write(params, lang)}) {{"


def _case(rng, lang):
    params = _gen_params(rng, lang)
    ret = {"py": "int", "ts": "number", "js": None}[lang]
    decl = {"export_name": "f", "source_file": EXTS[lang], "export_type": "function",
            "signature": _source(params, lang, ret), "params": [{"name": p["name"]} for p in params], "return_type": ret}
    required = [p for p in params if not p["optional"]]
    trailing = rng.randint(0, len(params) - len(required))
    shown = required + [p for p in params if p["optional"]][:trailing]
    right = [{"params": _write(params, lang)}, {"params": ", ".join(p["name"] for p in shown)},
             {"usage_signature": "f(" + ", ".join(["1"] * len(shown)) + ")"}]
    if lang != "js":
        right.append({"params": _write(params, lang), "return_type": ret})
    wrong = []
    full = list(params)
    extra = {"name": "omega", "type": params[0]["type"], "optional": False}
    wrong.append({"params": _write(full + [extra], lang)})                                    # count
    renamed = [dict(p) for p in full]
    renamed[rng.randrange(len(renamed))]["name"] = "renamed"
    wrong.append({"params": _write(renamed, lang)})                                           # name
    if len(full) > 1 and full[0]["optional"] == full[1]["optional"] and full[0]["type"] == full[1]["type"]:
        wrong.append({"params": _write([full[1], full[0], *full[2:]], lang)})                 # order
    if required and lang != "js":
        wrong.append({"params": _write(full, lang, default_for={required[0]["name"]})})        # optionality
    if lang != "js":
        retyped = [dict(p) for p in full]
        k = rng.randrange(len(retyped))
        retyped[k]["type"] = next(t for t in TYPES[lang] if t != retyped[k]["type"])
        wrong.append({"params": _write(retyped, lang)})                                       # builtin type
    wrong.append({"usage_signature": "f(" + ", ".join(["1"] * (len(full) + 1)) + ")"})        # an argument too many
    return decl, right, wrong


@pytest.mark.parametrize("lang", ["py", "ts", "js"])
def test_generated_forms_follow_the_oracle(lang, tmp_path):
    rng = random.Random(f"comparator-{lang}")
    false_mismatch, false_match = [], []
    for _ in range(300):
        decl, right, wrong = _case(rng, lang)
        for form in right:
            if cs.decide(form, [dict(decl)], str(tmp_path))[0] == "mismatch":
                false_mismatch.append((decl["signature"], form))
        for form in wrong:
            if cs.decide(form, [dict(decl)], str(tmp_path))[0] == "match":
                false_match.append((decl["signature"], form))
    assert false_mismatch == [] and false_match == []
