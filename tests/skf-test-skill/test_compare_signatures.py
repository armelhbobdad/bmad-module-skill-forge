#!/usr/bin/env python3
"""Tests for compare-signatures.py, the signature comparator in shadow. Its step in report.md has a file of its own,
test/test-skf-test-skill-signature-shadow.py.

The script compares each documented signature with the extracted one beside the judges and changes nothing they
decided. These tests pin: the names it takes from score-signatures.py; the table of answers in
test/fixtures/signature-comparator/answers.json, one row per undecided code among them; planted errors that must never
stay a match; that it writes the shadow file and the report section and nothing else; that it never halts a run (every
failure exits 1 with one line and leaves the report as it was); the judgeUnsure cell; and that hostile text cannot
break the section or the file."""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import os
import random
import re
import shutil
import signal
import stat
import subprocess
import sys
import time
import unicodedata
import warnings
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


def _write_sources(root, decls):
    """Each declaration's source file under `root`, holding its signature with a body: the script reads the file
    (an unreadable one gives `undecided`), so a test that gives no source text gets this one."""
    files = {}
    for d in decls:
        if d and d.get("export_type") != "re-export":
            sig = d["signature"].rstrip()
            body = "\n    pass\n" if sig.endswith(":") else "\n}\n" if sig.endswith("{") else "\n"
            files.setdefault(d["source_file"], []).append(sig + body)
    for file, texts in files.items():
        path = Path(root) / file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(texts), encoding="utf-8")


def _decide(form, decls, root):
    _write_sources(root, decls)
    return cs.decide(form, [dict(d) for d in decls], str(root))

# The names the comparator takes from score-signatures.py. A rename there must fail here, not in a run.
TAKEN = ("load_results", "plan_left_out", "_form_index", "_form_text", "_parameters", "_parameter_difference", "_type_key",
         "_types_match", "TS_JS_EXTENSIONS", "LOWERCASE_TYPES", "TYPE_NAME_RE", "ELLIPSES", "_group", "_split",
         "_source_lines", "_extension", "_path", "_compact", "_states_return", "_gives_usage")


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
    elif decl is not None:
        _write_sources(tmp_path, [decl])
    answer, code, _ = cs.decide(row["form"], [dict(decl)] if decl else [], str(tmp_path))
    assert (answer, code if answer == "undecided" else "") == (row["expected"], row["code"]), row["cause"]


def test_a_decided_answer_has_no_code_and_says_the_fact(tmp_path):
    decl = {"export_name": "f", "source_file": "a.py", "export_type": "function", "signature": "def f(a, b):",
            "params": [{"name": "a"}, {"name": "b"}], "return_type": None}
    assert _decide({"usage_signature": "f(1, 2, 3)"}, [dict(decl)], tmp_path) == (
        "mismatch", "", "the call passes 3 positional arguments, the source takes 2")
    assert _decide({"params": "a, b"}, [dict(decl)], tmp_path) == ("match", "", "")


def test_the_table_holds_a_row_for_each_undecided_code_but_the_two_no_form_gives():
    """`method` comes from the plan's check and `out-of-time` from the clock, so a row cannot give either."""
    codes = {row["code"] for row in _rows() if row["expected"] == "undecided"}
    assert set(cs.CODES) - codes == {"method", "out-of-time"}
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
    assert _decide(right, [dict(decl)], tmp_path)[0] == "match"
    answers = [(form, _decide(form, [dict(decl)], tmp_path)[0]) for form in wrong]
    assert [form for form, answer in answers if answer == "match"] == []
    assert [form for form, answer in answers if answer != "mismatch"] == []


# --------------------------------------------------------------------------
# A small run: one Python function, its plan, its extraction and one judge result
# --------------------------------------------------------------------------


SHADOW = "signature-shadow-20261221T000000Z-abcd1234.json"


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
            "--report", str(report), "--output", str(version / SHADOW)]


def _cli(args, cwd=None, env=None):
    return subprocess.run([sys.executable, "-I", str(SCRIPT), *args], capture_output=True, text=True, timeout=120, cwd=cwd,
                          env=env)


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
    shadow = version / SHADOW
    assert set(after) - set(before) == {str(shadow)}
    assert {p for p in before if before[p] != after[p]} == {str(report)}
    data = json.loads(shadow.read_text(encoding="utf-8"))
    assert "skill" not in data and data["comparator"] == cs.COMPARATOR and len(data["rules"]) == 12
    assert data["schema_version"] == 1 and data["run_id"] == "20261221T000000Z-abcd1234" and data["rules"] == cs.rules_hash()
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
    data = json.loads((version / SHADOW).read_text(encoding="utf-8"))
    assert [f[2] for f in data["forms"]] == ["bothMismatch", "scriptOnly"]
    assert [(i["cell"], i["script"], i["judge"]) for i in data["items"]] == [
        ("bothMismatch", "the documented list writes 1 parameter, the source 2 parameters", "the judge's reason"),
        ("scriptOnly", "the call passes 3 positional arguments, the source takes 2", "")]


def test_a_name_the_judge_left_open_is_no_agreement(tmp_path):
    item = {"export": "f", "at": "pkg/m.py:1", "rule": "the sentence the judge quotes", "reading": "r", "other_gap": "none"}
    run, src, version, report = _run_dir(tmp_path, undecided=[item])
    assert _cli(_args(run, src, version, report)).returncode == 0
    data = json.loads((version / SHADOW).read_text(encoding="utf-8"))
    assert data["counts"]["judgeUnsure"] == 1 and data["counts"]["bothMatch"] == 0
    assert data["items"][0]["cell"] == "judgeUnsure" and data["items"][0]["judge"] == "the sentence the judge quotes"


def test_a_method_s_check_is_undecided(tmp_path):
    forms, items = cs.compare({"files": [{"file": "pkg/m.py", "checks": [
        {"name": "Owner.f", "member": "f", "line": 1, "documented": {"params": "a"}}]}]}, [], [], str(tmp_path))
    assert forms[0][2:] == ["undecided", "method"] and items == []


@pytest.mark.parametrize("item,cell", [({"at": "pkg/m.py:1", "rule": "r"}, "bothMatch"),
                                       ({"export": 5, "rule": "r"}, "bothMatch"), ("f", "bothMatch"),
                                       ({"export": " f ", "rule": "r"}, "judgeUnsure")],
                         ids=["no export", "a number", "a text", "blanks around the name"])
def test_an_undecided_item_counts_only_when_it_names_an_export(item, cell, tmp_path):
    """The scorer drops an item that names no export with a warning, so the comparator may not stop on one."""
    run, src, version, report = _run_dir(tmp_path, undecided=[item])
    done = _cli(_args(run, src, version, report))
    assert done.returncode == 0, done.stderr
    assert json.loads((version / SHADOW).read_text(encoding="utf-8"))["forms"][0][2] == cell


@pytest.mark.parametrize("name", ["./pkg/m.py", "pkg\\m.py", "pkg/../pkg/m.py"])
def test_a_result_names_its_file_however_the_path_is_written(name, tmp_path):
    run, src, version, report = _run_dir(tmp_path)
    (run / "signatures-1.txt").write_text(json.dumps({"file": name, "signature_mismatches": []}), encoding="utf-8")
    done = _cli(_args(run, src, version, report))
    assert done.returncode == 0, done.stderr


HOSTILE = "line one\n## Not A Heading\n<!-- open\n# Title\n`tick` \u202e\x00 | bar"


def test_hostile_text_cannot_break_the_section_or_the_file(tmp_path):
    run, src, version, report = _run_dir(tmp_path, mismatches=[_mismatch(issue=HOSTILE)])
    assert _cli(_args(run, src, version, report)).returncode == 0
    text = report.read_text(encoding="utf-8")
    tail = text[text.index(cs.HEADING):]
    assert [line for line in tail.splitlines() if line.startswith("#")] == [cs.HEADING]
    assert "<!--" not in tail and "\u202e" not in tail and "\x00" not in tail
    data = json.loads((version / SHADOW).read_text(encoding="utf-8"))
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
    elif how in ("no judge result", "no judge result, no batches"):
        (run / "signatures-1.txt").write_text(json.dumps({"file": "pkg/other.py", "signature_mismatches": []}),
                                              encoding="utf-8")
        if how.endswith("no batches"):                  # a plan of no batches: only the files the results name say
            plan = json.loads((run / "signature-plan.json").read_text(encoding="utf-8"))
            (run / "signature-plan.json").write_text(json.dumps(plan | {"batches": []}), encoding="utf-8")
    elif how == "plan's batches are an object":       # as many keys as results would pass a count
        plan = json.loads((run / "signature-plan.json").read_text(encoding="utf-8"))
        (run / "signature-plan.json").write_text(json.dumps(plan | {"batches": {"1": [], "2": []}}), encoding="utf-8")
    elif how == "no results flag":
        results = []
    elif how == "plan is a list":
        (run / "signature-plan.json").write_text("[]", encoding="utf-8")
    elif how == "plan's files are an object":
        (run / "signature-plan.json").write_text(json.dumps({"files": {}}), encoding="utf-8")
    elif how == "plan's files are a text":
        (run / "signature-plan.json").write_text(json.dumps({"files": ""}), encoding="utf-8")
    elif how == "no report":
        report.unlink()
    elif how == "report not utf-8":
        report.write_bytes(b"\xff\xfe#")
    elif how == "output is a folder":
        (version / SHADOW).mkdir()
    elif how == "extraction is a list":
        (run / "extract-full.json").write_text("[]", encoding="utf-8")
    elif how == "no exports list":
        (run / "extract-full.json").write_text(json.dumps({"exports": {}}), encoding="utf-8")
    elif how == "schema beside a good one":
        (run / "signatures-2.txt").write_text(json.dumps({"file": "pkg/m.py", "signature_mismatches": [{"name": 1}]}),
                                              encoding="utf-8")
        results = [run / "signatures-1.txt", run / "signatures-2.txt"]
    return run, src, version, report, results


@pytest.mark.parametrize("how", ["missing plan", "broken json", "not utf-8", "schema", "schema beside a good one",
                                 "no judge result", "no judge result, no batches", "plan's batches are an object",
                                 "no results flag", "plan is a list",
                                 "no exports list",
                                 "plan's files are an object", "plan's files are a text", "no report",
                                 "report not utf-8", "output is a folder", "extraction is a list"])
def test_it_never_halts_a_run_and_leaves_the_report_as_it_was(how, tmp_path):
    run, src, version, report, results = _broken(tmp_path, how)
    old = _tree(tmp_path)
    args = _args(run, src, version, report, results or None)
    if results == []:
        args = [a for i, a in enumerate(args) if a != "--results" and (i == 0 or args[i - 1] != "--results")]
    done = _cli(args)
    assert done.returncode == 1 and done.stdout == ""
    assert len(done.stderr.strip().splitlines()) == 1 and done.stderr.startswith("error: ")
    says = {"schema": "a judge result breaks the schema: ", "schema beside a good one": "a judge result breaks the schema: ",
            "plan's files are an object": "has no `files` list", "plan's files are a text": "has no `files` list",
            "plan is a list": "has no `files` list", "no exports list": "has no `exports` list",
            "no judge result": "a judge result leaves out a file of its batch: batches[1]",
            "no judge result, no batches": "no judge result names `pkg/m.py`",
            "plan's batches are an object": "no `batches` list of file lists", "no report": "--report ", "report not utf-8": "--report ",
            "missing plan": "cannot be read as JSON", "broken json": "cannot be read as JSON",
            "not utf-8": "cannot be read as JSON", "extraction is a list": "has no `exports` list"}
    assert says.get(how, "") in done.stderr, done.stderr
    assert _tree(tmp_path) == old, "nothing is written, changed or left behind"


PROMPT_LINE = "Read {skill-root}/{signatureJudgeFile} and follow it. Batch: b."


def test_the_rules_hash_is_over_both_files_and_the_prompt_line_a_judge_reads(tmp_path, monkeypatch):
    references = SCRIPTS.parent / "references"
    assert cs.RULES_FILES == (references / "signature-comparison-rules.md", references / "signature-judge.md")
    assert cs.PROMPT_FILE == references / "coverage-check.md"
    [line] = cs.PROMPT.findall(cs.PROMPT_FILE.read_bytes().decode("utf-8").replace("\r\n", "\n"))
    assert line.endswith("Rules: {skill-root}/{signatureRulesFile}. Write {run_dir}/signatures-<n>.txt, then return that "
                         "path."), "the line coverage-check.md §2 gives each judge"
    rules, judge, prompt = (tmp_path / name for name in ("signature-comparison-rules.md", "signature-judge.md",
                                                         "coverage-check.md"))
    rules.write_bytes(b"rules\n")              # bytes: write_text would write \r\n on Windows
    judge.write_bytes(b"judge\n")
    fenced = f"# Coverage\n\n```\n{PROMPT_LINE}\n```\n\nMore.\n".encode()
    prompt.write_bytes(fenced)
    monkeypatch.setattr(cs, "RULES_FILES", (rules, judge))
    monkeypatch.setattr(cs, "PROMPT_FILE", prompt)
    both = cs.rules_hash()
    assert both == hashlib.sha256(b"rules\n\0judge\n\0" + PROMPT_LINE.encode()).hexdigest()[:12]
    for path in (rules, judge, prompt):
        path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    assert cs.rules_hash() == both, "a checkout with \\r\\n line ends reads as the same rules"
    prompt.write_bytes(fenced.replace(b"More.", b"Other text, which no judge is given."))
    assert cs.rules_hash() == both, "only the line a judge is given counts"
    for path, edited in ((rules, b"edited\n"), (judge, b"edited\n"), (prompt, fenced.replace(b"Batch: b.", b"Batch: c."))):
        kept = path.read_bytes()
        path.write_bytes(edited)
        assert cs.rules_hash() != both, path.name
        path.unlink()
        with pytest.raises(FileNotFoundError, match=path.name):
            cs.rules_hash()
        path.write_bytes(kept)
    assert cs.rules_hash() == both
    for count, text in ((0, b"# Coverage\n"), (2, fenced + fenced)):
        prompt.write_bytes(text)
        with pytest.raises(ValueError, match=f"holds {count} prompt lines of a signature judge, not one"):
            cs.rules_hash()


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
            if _decide(form, [dict(decl)], tmp_path)[0] == "mismatch":
                false_mismatch.append((decl["signature"], form))
        for form in wrong:
            if _decide(form, [dict(decl)], tmp_path)[0] == "match":
                false_match.append((decl["signature"], form))
    assert false_mismatch == [] and false_match == []


# --------------------------------------------------------------------------
# The rule itself: what is on no list of the script is undecided, whatever source it might fit
# --------------------------------------------------------------------------

VALUES = {
    "py": ["a", "1", "-2.5", "'x'", "f'{a}, b'", "None", "True", "a.b", "g(1, [b])", "lambda x: x", "[1, 2]", "[a, 1]", "[]",
           "{'k': [b]}", "{}", "(a, b)", "'a[, b]'", "g(x or y)", "b'x'", "{1, 2}", "[*b, 1]", "[1, *b]", "[g(1)]", "{**b}", "(1, *b)", "'it\\'s, b'"],
    "ts": ["a", "1", "-2.5", "'x'", "`${a}, b`", "null", "true", "undefined", "this", "a.b", "g(1, { b })", "x => x.id",
           "(a, b) => { return a[b, 1]; }", "async (x: string): Promise<A> => g(x)", "function (a) { return [a]; }", "[1, 2]",
           "['a', b]", "[]", "{ k: [b], ...c }", "{}", "new Foo(1)", "g<string>()", "'a[, b]'", '"// b"',
           "{ [k]: 1, 'b-c': 2, 3: d }", "async () => 1", "async x => x", "function* g(a = [b]) { return 1; }",
           "(a = 1, { b }, ...c) => ({ a })", "() => [b]", "new a.B", "g(...b)", "g(b, [1])", "0x1F", "1.5e-3", "10n", "1_000",
           "[...b, ...c]", "[b, g(1)]", "[[1]]",
           "{ a, b: 1 }", "{ k: [b, ] }", "new Foo<string>(1)", "[null]", "[undefined]", "[this]", ".5", "2.5",
           "'it\\'s, b'", '"a \\", b"', "`a \\`, b`", "`$a, b`"],
}
VALUES["js"] = [v for v in VALUES["ts"] if "string" not in v]
# An argument spoiled in one place: {v} a value, {n} a name. No line of a language is a value there.
SPOILED = ["[{v}", "{v}]", "({v}", "{v})", "{v}[", "]{v}", "{v}[, b]", "{v}[, b", "[, {v}]", "[{n}]", "[{n}, b]", "[b, ...{n}]",
           "[{n},] b", "{n}[0]", "{n}[b]", "[b] {n}", "{v} the", "the {v}", "string {n}", "{v} if", "{v} + 1", "+ {v}", "{v} * 2",
           "{v} % 2", "{v} && b", "{v} ^ 2", "~ {v}", "{v} == 2", "{v} @", "@ {n}", "{v} $", "{v} ;", "{v} \\", "` {n}", "' {n}",
           "{v} >", "< {n}", "{v} : : b", "{v} !", "{v}, , b", ", {v}", "{n} = = 1", "{v} ? ?"]
SPOILED_BY = {
    "py": ["{v}  # one, two\n", "# one\n{v}", "{v} or b", "{v} and b", "not {v}", "{v} if b else c", "[x for x in {n}]",
           "(x for x in {n})", "{v} // 2", "{v} < 2", "{n}: str", "int", "str, {v}", "await {n}", "{n}?", "?{n}", "{n} := 1",
           "{n}=1 or 2", "{n}=b[0]", "{n}=None[, b]", "-{n}", "[{v} or b]", "[{n}, *b]", "g(1)({v})", "', '.join({n})", "b[0].{n}",
           "{v} | b", "{v} & b", "'{n}\nb'", "{n}=1  # b\n"],
    "ts": ["{v} /* one, two */", "/* one */ {v}", "{v} // one, two\n", "// one\n{v}", "/{n},b/", "/{n}/g", "{v} || b", "{v} ?? b",
           "! {v}", "{v} ? b : c", "{v} < 2", "{n} = 1", "{n} = {v}", "...{n}", "{n}...", "{n}, ...", "{n}, …", "{n}?.b", "{n}!",
           "typeof {n}", "await {n}", "{v} as Foo", "string", "number, {v}", "({v})", "<b>{n}</b>", "[{n}, , b]", "[ , {v}]",
           "[{v}, ]", "{n}: string[, b: number]", "{n}: string[, b", "{n}?: string[, b?: number]", "{n}: [string", "{n}: string string",
           "{n}: string = ", "{n}: string /* one */", "{n}: string // one\n", "{n}: string; b: number", "{n}: { x: string",
           "{ {n} }: Props[, b]", "{ {n} }?[, b]", "{n}: string == 1", ": string", "{n} string", "{n}: string[b]", "{n}: string+",
           "{n}: ", "{n}?, {n}: ", "() => { return {n}", "() => { return /}/; }", "() => { return [1); }", "this?: Foo",
           "() => { return /x/; }", "() => { return b", "(...) => 1", "(b, …) => 1", "{n}: (...) => void",
           "{ +: 1 }", "() => { return #x; }", "() => { return 'x; }", "new null()", "new string()", "new delete", "-{n}",
           "function ({n}", "function g { }", "{ [{n}: 1 }", "{ {n}: 1", "{ : 1 }", "new Foo(1", "g<>()", "() =>", "x =>",
           "{v} | b", "{v} & b", "{v} ? b", "{ {n} = 1 }", "^{v}", "'{n}\nb'", "{n}\u00b2", "\u0661", "{v} - b", "{v} > b"],
}
SPOILED_BY["js"] = SPOILED_BY["ts"]
PARAMETERS = {"py": ["a", "a: int", "a=1", "a: int = 1", "a: Foo", "a: list[int]", "a: 'int'"],
              "ts": ["a", "a: string", "a?: string", "a = 1", "a: string = 'x'", "a: Foo", "a: Foo<string>", "a: string[]"]}
PARAMETERS["js"] = PARAMETERS["ts"]
# A call whose arguments are values on the list, spoiled around it: a comment with text after it, a second statement, or
# a word before it. The tree of the text, or the reader, sees no part of that.
SPOILED_CALL = {
    "py": ["f({v})  # one\nf(1, 2, 3)", "f({v})  # one\nf()", "x = f({v})  # one\nx = f(1, 2, 3)", "f({v}); f(1, 2, 3)",
           "f({v})\nf(1, 2, 3)", "# one\nf({v})", "return f({v})", "yield f({v})", "x = f({v})  # one\nprint(x)", "f({v}) + 1",
           "x: int = f({v})", "x = y = f({v})", "x.y = f({v})", "f({v})  # one\n  # two"],
    "ts": ["f({v}) // one\nf(1, 2, 3)", "f({v}); // one\nf()", "const x = f({v}) /* one */", "f({v}); f(1, 2, 3)",
           "f({v})\nf(1, 2, 3)", "// one\nf({v})", "return f({v})", "yield f({v})", "f({v}) + 1", "f({v});;g()",
           "const { a = f(1, 2, 3) } = f({v})", "const [, b] = f({v})", "let x: number = f({v})", "x.y = f({v})", "await new f({v})"],
}
SPOILED_CALL["js"] = SPOILED_CALL["ts"]
# The same for one item of a documented list, {p} a parameter.
SPOILED_ITEM = ["[{p}", "{p}]", "({p}", "{p})", "{p}[", "{p}[, b]", "{p}[, b: int]", "{p}[, b", "{p} [, b=1]", "[, {p}]", "[{p}]",
                "[{p},] b", "<{p}>", "{p} b", "the {p}", "{p} + 1", "+ {p}", "@{p}", "#{p}", "{p}!", "{p} ..", "{p}, , b", ", {p}",
                "{p}; b", "{p} = = 2", "{p}: : b", "{p} =>", "`{p}", "'{p}", "\\{p}", "{p} if b", "{p} ? ?", "b.{p}", "2 {p}",
                "{p}) -> (b", "{p}): (b", "a: ", "a = ", "a: list<int", "a: [int", "a: int int"]
SPOILED_ITEM_BY = {
    "py": ["{p}  # one, two\n", "# one\n{p}", "a?", "a?: int", "a: list<int>", "a: int[b]", "a: {int}", "a: int = 1 or 2",
           "a=b[0]", "a: int & b", "a: Foo()", "a: g(1)[int]", "a: Foo[()]", "a: Foo[int or b]", "a: Foo[int, int or b]",
           "a: Foo[1]", "a: Callable[[int, int or b], int]", "a: (int or b) | int", "a: int | (int or b)", "a: Literal[()]",
           "a: Literal[int or b]", "a: Literal['x', int or b]", "a: 'int / str'", "a: 'int or b'", "a: 'int[b]'", "*a, *b", "a, /, /", "/, a", "**a, b",
           "a: (int, str)", "a: [int]", "a: {int: str}", "a: int + str", "a: int  # b\n", "a: 'int  # b'", "{p}): pass  # b",
           "{p}): return 1  # b", "a: int) | (str", "a: int if b else str"],
    "ts": ["{p} /* one, two */", "/* one */ {p}", "{p} // one, two\n", "// one\n{p}", "a: string[b]", "a: dict[str, int]", "*a",
           "a = 1 + 2", "a = b[0]", "a: () =>", "a: string, ,", "[a]", "a: Foo[b", "a: string = b ? 1 : 2", "a? = 1", "a?: string = 'x'", "a: readonly string", "a: { [null: string]: b }",
           "a: { +: string }", "a: { : string }", "a: { ?: string }", "a: { +b: string }", "a: typeof string", "a: typeof null", "a: typeof class", "a: [string, ]",
           "a: string<b>", "a: Foo<>", "a: string /", "a: | ", "a: { x }", "a: x is string", "a: { x: string  y: b }",
           "a\u00b2", "a\u00b2: string"],
}
SPOILED_ITEM_BY["js"] = SPOILED_ITEM_BY["ts"]
SOURCES = {"py": ["a: int", "a: int, b: int = 1", "a: int, b: int", "a: int = 1", "a: Foo", "a: list[int]", "a, *args, **kwargs"],
           "ts": ["a: string", "a: string, b?: number", "a: string, b: number", "a?: string", "a: Foo", "a: string[]",
                  "a: string, ...rest: number[]"],
           "js": ["a", "a, b = 1", "a, b", "a = 1", "a, ...rest"]}


def _taking(lang, params):
    """The declaration of a function `f` with this list, its parameters as the scorer reads them, with nothing to say
    about the types beside them (the extraction's own records are in the table's rows)."""
    sig = {"py": f"def f({params}):", "ts": f"export function f({params}): void {{", "js": f"export function f({params}) {{"}[lang]
    names = [{"name": p["name"]} for p in cs.ss._parameters(sig, Path(EXTS[lang]).suffix)]
    return {"export_name": "f", "source_file": EXTS[lang], "export_type": "function", "signature": sig, "params": names,
            "return_type": None}


def _fill(template, **texts):
    for key, text in texts.items():
        template = template.replace("{%s}" % key, text)
    return template


@pytest.mark.parametrize("lang", ["py", "ts", "js"])
def test_text_on_no_list_is_undecided_whatever_source_it_might_fit(lang, tmp_path):
    beside = random.Random(f"beside-{lang}")
    # in Python what follows a lambda is its body, and a word before a tuple calls it, so neither is spoiled
    values = [v for v in VALUES[lang] if lang != "py" or not v.startswith(("lambda", "("))]
    calls = {_fill(template, v=v, n=n) for template in SPOILED + SPOILED_BY[lang] for v in beside.sample(values, 9)
             for n in ("a", "opts.b")}
    forms = [{"usage_signature": beside.choice(["f(%s)", "lib.f(%s)", "f(%s, 2)", "f(1, %s)", "x = f(%s)", "return f(%s)"]) % text}
             for text in sorted(calls)]
    forms += [{"usage_signature": _fill(template, v=v)} for template in SPOILED_CALL[lang] for v in beside.sample(values, 6)]
    lists = {_fill(template, p=p) for template in SPOILED_ITEM + SPOILED_ITEM_BY[lang] for p in PARAMETERS[lang]}
    forms += [{"params": text} for text in sorted(lists)] + [{"params": f"{text}, c"} for text in sorted(lists)]
    assert len({str(form) for form in forms}) >= 1050
    sources = [_taking(lang, params) for params in SOURCES[lang]]
    (tmp_path / EXTS[lang]).write_text("\n", encoding="utf-8")
    decided = [(form, source["signature"], answer[0]) for form in forms
               for source in (sources if "params" in form else [*sources[:2], sources[-1]])
               if (answer := cs.decide(form, [dict(source)], str(tmp_path)))[0] != "undecided"]
    assert decided == []


@pytest.mark.parametrize("lang", ["py", "ts", "js"])
def test_values_on_the_list_are_counted(lang, tmp_path):
    (tmp_path / EXTS[lang]).write_text("\n", encoding="utf-8")
    one, two = (_taking(lang, params) for params in ("a", "a, b"))
    wrong = []
    for v in VALUES[lang]:
        for w in VALUES[lang]:
            for source, expected in ((one, "mismatch"), (two, "match")):
                answer = cs.decide({"usage_signature": f"f({v}, {w})"}, [dict(source)], str(tmp_path))
                if answer[0] != expected:
                    wrong.append((v, w, source["signature"], answer))
    assert wrong == []


@pytest.mark.parametrize("lang,ext", [("py", ".py"), ("ts", ".ts")])
def test_two_builtin_types_are_a_mismatch_only_when_their_kinds_differ(lang, ext, tmp_path):
    kinds = cs.KINDS[lang]
    (tmp_path / EXTS[lang]).write_text("\n", encoding="utf-8")
    wrong = []
    for source in kinds:
        decl = dict(_taking(lang, f"a: {source}"), return_type=source)
        for documented in kinds:
            expected = "match" if documented == source else "undecided" if kinds[documented] == kinds[source] else "mismatch"
            for form in ({"params": f"a: {documented}"}, {"params": "a", "return_type": documented}):
                answer = cs.decide(form, [dict(decl)], str(tmp_path))
                if answer[0] != expected or answer[1] not in ("", "type-name"):
                    wrong.append((form, decl["signature"], answer))
    assert wrong == []


TYPE_TEXTS = {
    "py": ["Foo", "mod.Foo", "None", "'Foo'", "'list[Foo]'", "int | None", "'int | None'", "list[int]", "dict[str, list[Foo]]", "Foo[int]",
           "tuple[int, ...]", "Callable[[int, str], Foo]", "Callable[..., Foo]", "Literal['a, b', -1, True]", "t.Literal[Color.RED]",
           "Annotated[int, None]", "str / None", "type[Foo]", "set[int]", "frozenset[str]"],
    "ts": ["Foo", "ns.Foo", "null", "'a, b' | \"c\" | `d`", "1 | -1", "| A | B", "string / null", "string[]", "string[][]", "readonly string[]",
           "readonly [a: string]", "Foo<string, A | B>", "Map<string, Array<Array<number>>>", "(A | B)[]", "[string, number?]", "[a: string, b?: number]",
           "[string, ...number[]]", "[first: string, ...rest: Foo[]]", "() => void", "(e: Event, n?: number, ...r: A[]) => void",
           "({ a, b }: Props) => void", "new (a: string) => Foo", "((a: string) => void) | null", "(a: string) => (b: number) => void",
           "readonly string[] | null", "[]", "{}", "{ a: string; b?: number }", "{ a: string, readonly b: number, }", "{ readonly: string }", "{ readonly?: string }",
           "{ [key: string]: Foo }", "{ [K in keyof T]: T[K] }", "{ run(a: string): void; 'b-c': Foo; 1: Foo }", "{ (a: string): void }",
           "{ readonly(a: string): void }", "keyof Foo", "keyof typeof foo", "typeof foo.bar", "Foo['a']", "Foo['a']['b'][]", "A & B", "A & { a: string } & C",
           "true", "unknown", "Foo<`a`>"],
}


@pytest.mark.parametrize("lang,typ", [(lang, typ) for lang, types in TYPE_TEXTS.items() for typ in types])
def test_a_type_on_the_list_is_read_whole(lang, typ, tmp_path):
    """The list beside it differs from the source's (its default), so the script reads it; the type is one text."""
    (tmp_path / EXTS[lang]).write_text("\n", encoding="utf-8")
    decl = _taking(lang, f"a: {typ}, n: int = 1" if lang == "py" else f"a: {typ}, n: number = 1")
    documented = f"a: {typ}, n: int = 2" if lang == "py" else f"a: {typ}, n?: number"
    assert len(cs.ss._parameters(decl["signature"], Path(EXTS[lang]).suffix)) == 2
    assert cs.decide({"params": documented}, [dict(decl)], str(tmp_path)) == ("match", "", "")
    assert cs.decide({"params": "a", "return_type": f" {typ}"}, [dict(decl, return_type=typ)], str(tmp_path))[0] == "match"
    wrong = documented.replace("a:", "c:", 1) + (", zz: int" if lang == "py" else ", zz: number")
    assert cs.decide({"params": wrong}, [dict(decl)], str(tmp_path))[0] == "mismatch"


@pytest.mark.parametrize("one,other", [("A & B[]", "(A & B)[]"), ("B", "() => A | B"), ("() => A", "() => A | B"), ("A", "A['b']"),
                                       ("A[]", "A['b'][]"), ("A", "A<keyof B>"), ("A<B>", "A<B['c']>"), ("keyof A", "keyof A | B"),
                                       ("typeof a", "typeof a | B"), ("(A & B)[]", "(A & B)[] | C"), ("A | B", "A['b'] | B"),
                                       ("Map<A, B>", "Map<A, B['c']>"), ("(() => A)[]", "(() => A)[] | B")])
def test_types_the_scorer_splits_in_the_wrong_place_match_only_as_written(one, other, tmp_path):
    """score-signatures.py's _type_key reads `() => A | B` as a union and `A['b']` as `A`."""
    (tmp_path / "a.ts").write_text("\n", encoding="utf-8")
    match = cs.ss._types_match
    assert any(match(cs.ss._type_key(x, ".ts"), cs.ss._type_key(y, ".ts"), subset=True) for x, y in ((one, other), (other, one)))
    for documented, source in ((one, other), (other, one), (one, one), (other, other)):
        decl = dict(_taking("ts", f"a: {source}"), return_type=source)
        for form in ({"params": f"a: {documented}"}, {"params": "a", "return_type": documented}):
            expected = ("match", "") if documented == source else ("undecided", "type-name")
            answer = cs.decide(form, [dict(decl)], str(tmp_path))
            assert answer[:2] == expected and bool(answer[2]) == (documented != source), (documented, source)


def test_the_reader_s_blanks_are_exactly_those_of_js():
    """JS's white space (tab, vertical tab, form feed, the byte order mark and Unicode's Zs spaces) and its line ends:
    `\\s` takes more, which TypeScript rejects."""
    spaces = {chr(c) for c in range(0x110000) if unicodedata.category(chr(c)) == "Zs"}
    assert sorted(cs.BLANKS) == sorted(spaces | set("\t\v\f\ufeff\n\r\u2028\u2029"))
    assert len(cs.BLANKS) == len(set(cs.BLANKS)) == 25


def test_the_table_of_kinds_is_exactly_this():
    """Each name here gives a decided mismatch against each name of another line, so a new one needs its own reason."""
    lines = {"py": ["str", "bool int float complex", "bytes bytearray memoryview", "list", "tuple", "set frozenset", "dict",
                    "None"],
             "ts": ["string", "number", "bigint", "boolean", "symbol", "Array ReadonlyArray", "Map", "undefined null void"]}
    for lang, kinds in cs.KINDS.items():
        held = {}
        for name, kind in kinds.items():
            held.setdefault(kind, []).append(name)
        assert [" ".join(names) for names in held.values()] == lines[lang]


# Words of TypeScript and JavaScript that name nothing, so none of them is an argument, a parameter or a function's name.
KEYWORDS = ("async await break case catch class const continue debugger default delete do else enum export extends finally "
            "for function if import in instanceof let new return static super switch throw try typeof var while with yield").split()


def test_a_word_of_the_language_is_no_name(tmp_path):
    (tmp_path / "a.ts").write_text("\n", encoding="utf-8")
    decl = _taking("ts", "a: Foo")
    types = "string number boolean bigint symbol object any unknown never void".split()
    texts = [f"f({w})" for w in KEYWORDS + types] + [f"f({{ {w} }})" for w in [*KEYWORDS, *types, "this", "null", "true"]] + [
        f"f({w} => 1)" for w in [*KEYWORDS, "this", "null"] if w != "async"] + [f"f({w}.b)" for w in KEYWORDS + types]
    forms = [{"usage_signature": text} for text in texts] + [
        {"params": f"{w}: string"} for w in [*KEYWORDS, "null", "undefined", "true", "false", "void"]] + [
        {"params": f"a: {w}"} for w in KEYWORDS if w != "import"]
    assert [(form, answer[:2]) for form in forms
            if (answer := cs.decide(form, [dict(decl)], str(tmp_path)))[:2] != ("undecided", "unreadable-form")] == []


@pytest.mark.parametrize("lang,text", [("ts", "[" * 3000 + "]" * 3000), ("ts", "a: " + "(" * 3000 + "A" + ")" * 3000),
                                       ("py", "[" * 3000 + "]" * 3000), ("py", "a: " + "A | " * 5000 + "A")])
def test_text_nested_too_deeply_costs_its_own_answer_only(lang, text, tmp_path):
    (tmp_path / EXTS[lang]).write_text("\n", encoding="utf-8")
    decl = dict(_taking(lang, "a"), return_type="A")
    for form in ({"usage_signature": f"f({text})"}, {"params": text}, {"params": "a", "return_type": text.removeprefix("a: ")}):
        assert cs.decide(form, [dict(decl)], str(tmp_path))[0] == "undecided"


def test_a_documented_list_two_readers_read_otherwise_is_not_read(tmp_path, monkeypatch):
    """The scorer splits a documented list too, and the comparison is its own: it must see the names this script sees."""
    decl = _taking("ts", "a: string, b: number")
    form = {"params": "a: string,  b: number"}
    listed = {"params": "a: string, b: number = 2"}
    assert [_decide(f, [dict(decl)], tmp_path)[0] for f in (form, listed)] == ["match", "mismatch"]
    real = cs.ss._parameters
    monkeypatch.setattr(cs.ss, "_parameters", lambda text, ext: [
        dict(p, name=p["name"] + ("x" if "= 2" in text else "")) for p in real(text, ext)])
    assert [_decide(f, [dict(decl)], tmp_path)[:2] for f in (form, listed)] == [
        ("match", ""), ("undecided", "unreadable-form")]


@pytest.mark.parametrize("form,source,ret,text,why", [
    ({"params": "a: str"}, "a: dict", None, "dict = str", "the source file binds `dict` itself"),
    ({"params": "a: str"}, "a: Foo", None, "", "parameter 1: `a` is typed `str` in the documented list, `Foo` in the source"),
    ({"params": "a: Foo"}, "a: Foo", None, "from b import Bar as Foo", "the source file binds `Foo` itself"),
    ({"params": "a: str"}, "a: dict", None, "def (", "Python %d.%d cannot parse the source file" % sys.version_info[:2]),
    ({"params": "a", "return_type": "str"}, "a", "dict", "dict = str", "the source file binds `dict` itself"),
    ({"params": "a", "return_type": "str"}, "a", "Foo", "", "returns `str` documented, `Foo` declared"),
    ({"params": "a", "return_type": "str"}, "a", "int", "", "returns `str` documented, `int` declared")])
def test_the_reason_names_the_fact_or_the_name_that_hides_it(form, source, ret, text, why, tmp_path):
    (tmp_path / "a.py").write_text(text + "\n", encoding="utf-8")
    assert cs.decide(form, [dict(_taking("py", source), return_type=ret)], str(tmp_path))[2] == why


def test_a_source_list_the_extraction_reads_otherwise_is_not_read(tmp_path):
    """The two readers of the source, the scorer's of the text and the extraction's of the syntax tree, must agree."""
    decl = {"export_name": "f", "source_file": "a.ts", "export_type": "function", "return_type": None,
            "signature": "export function f(a: string, b?: number): void {"}
    a = {"name": "a", "type": "string", "default": None, "optional": False}
    b = {"name": "b", "type": "number", "default": None, "optional": True}
    form = {"params": "a: string, b?: number"}
    assert _decide(form, [dict(decl, params=[a, b])], tmp_path)[0] == "match"
    assert _decide(form, [dict(decl, params=[{"name": "a"}, {"name": "b"}])], tmp_path)[0] == "match"
    for params in ([a], [b, a], [a, b, b], [a, dict(b, name="c")], [a, dict(b, type="string")], [a, dict(b, type=None)],
                   [a, dict(b, optional=False)], ["a", "b"], "a, b", {"a": 1}, 5):
        assert _decide(form, [dict(decl, params=params)], tmp_path) == (
            "undecided", "unreadable-form", "the script cannot read the source's parameter list"), params


@pytest.mark.parametrize("sig", ["def f(a, b) -> int int:", "class f(a, b):"])
def test_a_python_signature_that_is_no_function_s_is_not_read(sig, tmp_path):
    decl = {"export_name": "f", "source_file": "a.py", "export_type": "function", "return_type": None, "signature": sig,
            "params": [{"name": "a"}, {"name": "b"}]}
    assert _decide({"usage_signature": "f(1, 2)"}, [decl], tmp_path) == ("undecided", "unreadable-form", "f(1, 2)")


HOSTILE_NAME = "f\n## Injected\n<!-- `x` \u202e"


def test_a_hostile_declaration_cannot_break_the_section_or_the_file(tmp_path):
    run, src, version, report = _run_dir(tmp_path, forms=[{"params": "c: int"}])
    plan = json.loads((run / "signature-plan.json").read_text(encoding="utf-8"))
    plan["files"][0]["checks"][0]["name"] = HOSTILE_NAME
    (run / "signature-plan.json").write_text(json.dumps(plan), encoding="utf-8")
    hostile_sig = 'def f(a: int, b: str = "x\n## Not A Heading\n<!-- `tick` \u202e\x00") -> bool:'
    extraction = {"exports": [{**_decl("pkg/m.py", hostile_sig, ["a", "b"], "bool"), "export_name": HOSTILE_NAME}]}
    (run / "extract-full.json").write_text(json.dumps(extraction), encoding="utf-8")
    done = _cli(_args(run, src, version, report))
    assert done.returncode == 0, done.stderr
    text = report.read_text(encoding="utf-8")
    tail = text[text.index(cs.HEADING):]
    assert [line for line in tail.splitlines() if line.startswith("#")] == [cs.HEADING]
    assert "<!--" not in tail and "\u202e" not in tail and "\x00" not in tail
    data = json.loads((version / SHADOW).read_text(encoding="utf-8"))
    assert data["forms"][0][2] == "scriptOnly" and data["items"][0]["name"] == HOSTILE_NAME
    assert data["items"][0]["source"] == hostile_sig


# --------------------------------------------------------------------------
# compare() and the section, without a run
# --------------------------------------------------------------------------


def _fn(name, file, sig, names, ret=None, kind="function"):
    return {"export_name": name, "source_file": file, "export_type": kind, "signature": sig,
            "params": [{"name": n} for n in names], "return_type": ret}


def test_a_form_takes_the_best_answer_over_its_declarations(tmp_path):
    form = {"params": "a: int"}
    wrong, right = _fn("f", "a.py", "def f(b: int):", ["b"]), _fn("f", "b.py", "def f(a: int):", ["a"])
    odd = _fn("f", "c.py", "def f(a: Foo):", ["a"])
    assert _decide(form, [dict(wrong), dict(right)], tmp_path)[0] == "match"
    assert _decide(form, [dict(right), dict(wrong)], tmp_path)[0] == "match"
    assert _decide(form, [dict(wrong), dict(odd)], tmp_path)[:2] == ("undecided", "type-name")
    assert _decide(form, [dict(odd), dict(right)], tmp_path)[0] == "match"


def _plan(*checks, file="pkg/m.py"):
    return {"files": [{"file": file, "checks": list(checks)}]}


def test_each_form_gets_its_kind_and_its_key(tmp_path):
    exports = [_fn("f", "pkg/m.py", "def f(a: int) -> bool:", ["a"], "bool"),
               _fn("g", "pkg/w.ts", "export function g(a: number): void {", ["a"], "void"),
               _fn("h", "pkg/x.go", "func h(a int) error {", ["a"], "error")]
    plan = {"files": [
        {"file": "pkg/m.py", "checks": [{"name": "f", "line": 1, "documented": {"params": "a: int"},
                                         "alternatives": [{"params": "a"}, {"return_type": "bool"}, {"usage_signature": "f(1)"}]}]},
        {"file": "pkg/w.ts", "checks": [{"name": "g", "line": 1, "documented": {"usage_signature": "g(1)"}}]},
        {"file": "pkg/x.go", "checks": [{"name": "h", "line": 1, "documented": {"params": "a int"}}]}]}
    _write_sources(tmp_path, exports)
    forms, _ = cs.compare(plan, exports, [], str(tmp_path))
    assert [f[1] for f in forms] == ["py/signature", "py/names", "py/return", "py/call", "ts/call", "other/names"]
    assert forms[-1][2:] == ["undecided", "language"]
    text = cs.ss._form_text({"params": "a: int"})
    assert forms[0][0] == hashlib.sha256("\0".join([text, cs.ss._compact("def f(a: int) -> bool:"), ".py"]).encode()).hexdigest()[:16]


def test_a_mismatch_only_the_judge_reports_is_judge_only(tmp_path):
    exports = [_fn("f", "pkg/m.py", PY_SOURCE, ["a", "b"], "bool")]
    plan = _plan({"name": "f", "line": 1, "documented": {"params": 'a: int, b: str = "x"'}})
    _write_sources(tmp_path, exports)
    forms, items = cs.compare(plan, exports, [{"file": "pkg/m.py", "signature_mismatches": [_mismatch()]}], str(tmp_path))
    assert forms[0][2] == "judgeOnly"
    said = [{"file": "pkg/m.py", "signature_mismatches": [_mismatch(difference="omitted-optional")]}]
    assert cs.compare(plan, exports, said, str(tmp_path))[1][0]["difference"] == "omitted-optional"
    assert items == [{"key": forms[0][0], "name": "f", "form": 0, "cell": "judgeOnly", "code": "", "at": "pkg/m.py:1",
                      "documented": '(a: int, b: str = "x")', "source": PY_SOURCE, "script": "",
                      "judge": "the judge's reason", "difference": None}]


def test_a_re_export_and_a_check_with_no_form_are_left_out(tmp_path):
    exports = [_fn("f", "pkg/m.py", "def f(a: int):", ["a"]), {**_fn("f", "pkg/m.py", "from x import f", []), "export_type": "re-export"}]
    plan = _plan({"name": "f", "line": 1, "documented": {"params": "b: int"}}, {"name": "g", "line": 2, "documented": None})
    _write_sources(tmp_path, exports)
    forms, _ = cs.compare(plan, exports, [], str(tmp_path))
    assert [f[2] for f in forms] == ["scriptOnly"]


def test_a_blank_name_the_judge_left_open_says_nothing(tmp_path):
    exports = [_fn("f", "pkg/m.py", "def f(a: int):", ["a"])]
    plan = _plan({"name": "f", "line": 1, "documented": {"params": "a: int"}})
    results = [{"file": "pkg/m.py", "signature_mismatches": [], "undecided": [{"export": "  ", "rule": "r"}, {"export": "Owner.f", "rule": "s"}]}]
    _write_sources(tmp_path, exports)
    forms, items = cs.compare(plan, exports, results, str(tmp_path))
    assert forms[0][2] == "judgeUnsure" and items[0]["judge"] == "s"
    results[0]["undecided"] = [{"export": "  ", "rule": "r"}, {"export": "other", "rule": "s"}]
    _write_sources(tmp_path, exports)
    assert cs.compare(plan, exports, results, str(tmp_path))[0][0][2] == "bothMatch"


def test_a_bound_form_is_compared_at_its_bound_file_and_its_candidates(tmp_path):
    exports = [_fn("f", "pkg/m.py", "def f(b: int):", ["b"]), _fn("f", "pkg/n.py", "def f(a: int):", ["a"])]
    check = {"name": "f", "line": 1, "documented": {"params": "a: int"}, "alternatives": [{"params": "a: int"}],
             "bound": [{"form": 0, "file": "pkg/o.py", "line": 1, "candidates": [{"file": "pkg/n.py", "line": 1}]},
                       {"form": 1, "file": "pkg/m.py", "line": 1}]}
    _write_sources(tmp_path, exports)
    forms, items = cs.compare(_plan(check, file=""), exports, [], str(tmp_path))
    assert [f[2] for f in forms] == ["bothMatch", "scriptOnly"]
    assert items[0]["at"] == "pkg/m.py:1" and items[0]["source"] == "def f(b: int):"


def test_a_judge_mismatch_is_the_written_form_s_it_names(tmp_path):
    """The judge's `form` names one of the check's written forms, and its mismatch is that form's, not the first's."""
    decl = _fn("f", "pkg/m.py", "def f(a: int):", ["a"])
    _write_sources(tmp_path, [decl])
    check = {"name": "f", "line": 1, "documented": {"params": "a: int"}, "alternatives": [{"params": "a: int, b"}]}
    results = [{"file": "pkg/m.py", "signature_mismatches": [_mismatch(documented_sig="a: int, b", form=1)]}]
    forms, items = cs.compare(_plan(check), [decl], results, str(tmp_path))
    assert [f[2] for f in forms] == ["bothMatch", "bothMismatch"]
    assert [(i["form"], i["cell"], i["judge"]) for i in items] == [(1, "bothMismatch", "the judge's reason")]


def test_an_unbound_form_is_compared_at_its_check_s_candidates(tmp_path):
    exports = [_fn("f", "pkg/m.py", "def f(b: int):", ["b"]), _fn("f", "pkg/n.py", "def f(a: int):", ["a"])]
    _write_sources(tmp_path, exports)
    check = {"name": "f", "line": 1, "documented": {"params": "a: int"}}
    both = [{"file": "pkg/m.py", "line": 1}, {"file": "pkg/n.py", "line": 1}]
    assert cs.compare(_plan(check), exports, [], str(tmp_path))[0][0][2] == "scriptOnly"
    assert cs.compare(_plan({**check, "candidates": both}), exports, [], str(tmp_path))[0][0][2] == "bothMatch"


def test_a_path_is_one_file_however_the_plan_and_the_extraction_write_it(tmp_path):
    """A recorded path may hold `\\` (Windows) or a leading `./`; neither may cost a declaration."""
    decl = _fn("f", "pkg/m.py", "def f(a: int):", ["a"])
    _write_sources(tmp_path, [decl])
    check = {"name": "f", "line": 1, "documented": {"params": "a: int"}}
    for planned, extracted in (("pkg\\m.py", "pkg/m.py"), ("pkg/m.py", "pkg\\m.py"), ("./pkg/m.py", "pkg/m.py")):
        plan = _plan(check, file=planned)
        assert cs.compare(plan, [{**decl, "source_file": extracted}], [], str(tmp_path))[0][0][2] == "bothMatch"
        assert cs._missing_judge(plan, [{"file": "pkg/m.py"}]) is None
        bound = _plan({**check, "bound": [{"form": 0, "file": planned, "line": 1}]}, file="")
        assert cs._missing_judge(bound, [{"file": "pkg/m.py"}]) is None


def test_a_declaration_with_no_signature_or_an_unreadable_form_stops_nothing(tmp_path):
    decl = {**_fn("f", "pkg/m.py", "def f(a: int):", ["a"]), "signature": None}
    _write_sources(tmp_path, [_fn("f", "pkg/m.py", "def f(a: int):", ["a"])])
    plan = _plan({"name": "f", "line": 1, "documented": {"params": "(a"}, "alternatives": [{"params": "a: int"}]})
    forms, items = cs.compare(plan, [decl], [{"file": "pkg/m.py", "undecided": [{"export": "g"}]}], str(tmp_path))
    assert [f[1:] for f in forms] == [["py/names", "undecided", "unreadable-form"], ["py/signature", "undecided", "unreadable-form"]]
    assert items == []


def test_an_export_that_is_no_record_or_names_no_file_is_passed_over(tmp_path):
    exports = [5, None, {"export_name": "f", "source_file": None}, _fn("f", "pkg/m.py", "def f(a: int):", ["a"])]
    _write_sources(tmp_path, exports[3:])
    plan = _plan({"name": "f", "line": 1, "documented": {"params": "a: int"}})
    assert cs.compare(plan, exports, [], str(tmp_path))[0][0][2] == "bothMatch"


def test_a_rule_the_judge_left_out_is_blank(tmp_path):
    exports = [_fn("f", "pkg/m.py", "def f(a: int):", ["a"])]
    _write_sources(tmp_path, exports)
    plan = _plan({"name": "f", "line": 1, "documented": {"params": "a: int"}})
    items = cs.compare(plan, exports, [{"file": "pkg/m.py", "undecided": [{"export": "f"}]}], str(tmp_path))[1]
    assert [(i["cell"], i["judge"], i["script"], i["code"]) for i in items] == [("judgeUnsure", "", "", "")]


def test_a_member_and_its_owner_are_one_name_and_a_longer_name_is_not():
    assert cs._same_name("f", "Owner.f") and cs._same_name("Owner.f", "f") and cs._same_name("f", "f")
    assert not cs._same_name("gf", "f") and not cs._same_name("f", "gf")


def test_the_alias_it_names_is_the_same_on_every_run(tmp_path):
    """Two runs over one tree give the same bytes: the first name in order, not in a set's."""
    names = [f"Kind{letter}" for letter in "HGFEDCBA"]
    decl = _fn("f", "pkg/m.py", f"def f(a: {' | '.join(names)}):", ["a"])
    _write_sources(tmp_path, [decl])
    source = "".join(f"{n} = int\n" for n in names) + decl["signature"] + "\n    pass\n"
    (tmp_path / "pkg" / "m.py").write_text(source, encoding="utf-8")
    assert cs.decide({"params": f"a: {' | '.join(names)}"}, [dict(decl)], str(tmp_path)) == (
        "undecided", "type-name", "the source file binds `KindA` itself")


def test_a_run_writes_no_bytecode_beside_the_scripts(tmp_path):
    skill = tmp_path / "skf-test-skill"
    shutil.copytree(SCRIPTS, skill / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
    (skill / "references").mkdir()
    for name in ("signature-comparison-rules.md", "signature-judge.md", "coverage-check.md"):
        shutil.copy(SCRIPTS.parent / "references" / name, skill / "references")
    run, src, version, report = _run_dir(tmp_path)
    before = _tree(skill)
    done = subprocess.run([sys.executable, "-I", str(skill / "scripts" / SCRIPT.name), *_args(run, src, version, report)],
                          capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    assert _tree(skill) == before


def test_a_missing_judge_names_the_file_and_a_group_of_no_record_names_its_bound_file():
    check = {"name": "f", "line": 1, "documented": {"params": "a"}, "bound": [{"form": 0, "file": "pkg/n.py", "line": 1}]}
    plan = {"files": [{"file": "", "checks": [check]}, {"file": "pkg/q.py", "checks": [{"name": "g", "documented": None}]}]}
    assert cs._missing_judge(plan, [{"file": "pkg/n.py"}]) is None
    assert cs._missing_judge(plan, [{"file": "pkg/other.py"}]) == "pkg/n.py"
    assert cs._missing_judge({"files": [{"file": "pkg/m.py", "checks": [check]}]}, [{"file": "pkg/n.py"}]) is None
    assert cs._missing_judge({"files": [{"file": "pkg/z.py", "checks": [check]}]}, []) == "pkg/z.py"
    assert cs._missing_judge({"files": [{"file": "", "checks": [{**check, "bound": []}]}]}, []) == ""
    assert cs._missing_judge({"files": [{"file": "pkg/m.py"}]}, []) is None
    assert cs.compare({"files": [{"file": "pkg/m.py"}]}, [], [], ".") == ([], [])


def test_the_section_says_the_counts_the_codes_and_at_most_ten_disagreements():
    forms = [["k", "py/names", "undecided", "type-name"]] * 2 + [["k", "py/names", "undecided", c] for c in ("method", "class")]
    forms += [["k", "py/signature", "bothMatch"]] * 3 + [["k", "py/signature", "scriptOnly"]] * 11 + [["k", "py/call", "judgeOnly"]]
    items = [{"cell": "judgeOnly", "name": "j", "at": "a.py:1", "judge": "judge says", "script": ""}]
    items += [{"cell": "scriptOnly", "name": f"s{i}", "at": "a.py:2", "judge": "", "script": "script says"} for i in range(11)]
    items += [{"cell": "judgeUnsure", "name": "u", "at": "a.py:3", "judge": "open", "script": ""},
              {"cell": "undecided", "code": "type-name", "name": "t", "at": "a.py:4", "judge": "j", "script": "s"}]
    text = cs.section({"counts": cs.tally(forms), "forms": forms, "items": items})
    lines = text.splitlines()
    assert lines[0] == cs.HEADING and text.endswith("\n")
    assert lines[4] == ("Decided 15 of 19 forms. Judge and script both say match on 3 and mismatch on 0. Only the judge "
                        "says mismatch on 1, only the script on 11. The judge left 0 of them open, and says mismatch "
                        "on 1 the script did not decide.")
    assert lines[5] == "Not decided: type-name 2, class 1, method 1."
    assert lines[7] == "- `j` (a.py:1): only the judge says mismatch: judge says"
    assert lines[8] == "- `s0` (a.py:2): only the script says mismatch: script says"
    assert lines[16:] == ["- `s8` (a.py:2): only the script says mismatch: script says", "- 2 more are in the file."]
    for count, more in ((10, []), (11, ["- 1 more are in the file."])):
        odd = [{"cell": "scriptOnly", "name": "s", "at": "a.py:2", "judge": "", "script": "x"}] * count
        rows = [["k", "py/signature", "scriptOnly"]] * count
        tail = cs.section({"counts": cs.tally(rows), "forms": rows, "items": odd}).splitlines()
        assert tail[-1 - len(more):] == ["- `s` (a.py:2): only the script says mismatch: x", *more]
    quiet = cs.section({"counts": cs.tally(forms[4:7]), "forms": forms[4:7], "items": []}).splitlines()
    assert len(quiet) == 5 and not any(line.startswith(("Not decided", "- ")) for line in quiet)


def test_a_long_or_odd_text_becomes_one_short_line():
    assert cs._safe("x" * 250) == "x" * 197 + "..."
    assert cs._safe("x" * 200) == "x" * 200
    assert cs._safe("a\r\n\tb\u2028c `d` <e>") == "a b c 'd' &lt;e>"
    assert cs._safe("a\u2029b\ud83dc") == "a b c"


@pytest.mark.parametrize("old,new", [
    ("", "S\n"),
    ("x", "x\n\nS\n"),
    ("x\n", "x\n\nS\n"),
    ("x\n\n", "x\n\nS\n"),
    (f"x\n\n{cs.HEADING}\nold\n### kept inside\nold\n", "x\n\nS\n"),
    (f"x\n\n{cs.HEADING}\nold\n# Next\ny\n", "x\n\nS\n\n# Next\ny\n"),
    (f"x\n\n{cs.HEADING}\n## Next\n", "x\n\nS\n\n## Next\n"),
    (f"x\n\n{cs.HEADING}\r\nold\r\n## Next\r\n", "x\n\nS\n\n## Next\r\n"),
])
def test_the_section_is_appended_or_replaces_its_own(old, new):
    assert cs.with_section(old, "S\n") == new


OVERLOADS = ("from typing import overload\n\n\n@overload\ndef parse(text: str) -> str: ...\n\n\n@overload\n"
             "def parse(text: bytes, encoding: str) -> str: ...\n\n\ndef parse(text, encoding=None):\n    return text\n")


def test_a_source_file_the_script_cannot_read_decides_nothing(tmp_path):
    decl = _fn("parse", "pkg/m.py", "def parse(text: str) -> str: ...", ["text"], "str")
    form = {"params": "text: bytes, encoding: str", "return_type": "str"}
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "m.py").write_text(OVERLOADS, encoding="utf-8")
    assert cs.decide(form, [dict(decl)], str(tmp_path))[:2] == ("undecided", "overload")
    assert cs.decide(form, [dict(decl, source_file="pkg\\m.py")], str(tmp_path))[:2] == ("undecided", "overload")
    assert cs.decide(form, [dict(decl, source_file="./pkg/m.py")], str(tmp_path))[:2] == ("undecided", "overload")
    for root, file in ((tmp_path, "pkg/gone.py"), (tmp_path / "nowhere", "pkg/m.py"), (tmp_path, "../m.py")):
        assert cs.decide(form, [dict(decl, source_file=file)], str(root)) == (
            "undecided", "no-declaration", "the source file cannot be read")


def test_a_source_root_that_is_no_folder_exits_1(tmp_path):
    run, src, version, report = _run_dir(tmp_path)
    old = report.read_bytes()
    for root in (tmp_path / "nowhere", run / "signature-plan.json"):
        args = _args(run, src, version, report)
        args[args.index("--source-root") + 1] = str(root)
        done = _cli(args)
        assert done.returncode == 1 and "is no folder: pass the local source tree the judges read" in done.stderr
        assert report.read_bytes() == old and not list(version.glob("signature-shadow-*"))


def test_an_empty_source_root_exits_1(tmp_path, monkeypatch):
    run, src, version, report = _run_dir(tmp_path)
    old = report.read_bytes()
    monkeypatch.chdir(src)                              # where `Path("")` would be a folder that holds the sources
    for root in ("", "  "):
        args = _args(run, src, version, report)
        args[args.index("--source-root") + 1] = root
        done = _cli(args)
        assert done.returncode == 1 and "is no folder: pass the local source tree the judges read" in done.stderr
        assert report.read_bytes() == old and not list(version.glob("signature-shadow-*"))


def test_a_judge_that_is_unsure_keeps_the_mismatch_it_reports(tmp_path):
    exports = [_fn("f", "pkg/m.py", "def f(a: int):", ["a"]), _fn("g", "pkg/m.py", "def g(a: int):", ["a"])]
    plan = _plan(*({"name": n, "line": 1, "documented": {"params": "a: int"}} for n in ("f", "g")))
    _write_sources(tmp_path, exports)
    result = {"file": "pkg/m.py", "signature_mismatches": [_mismatch(name="f", issue="a is gone")],
              "undecided": [{"export": n, "rule": "the import rule"} for n in ("f", "g")]}
    _, items = cs.compare(plan, exports, [result], str(tmp_path))
    assert [(i["cell"], i["judge"], i["judge_issue"]) for i in items] == [
        ("judgeUnsure", "the import rule", "a is gone"), ("judgeUnsure", "the import rule", "")]
    _, items = cs.compare(plan, exports, [dict(result, undecided=[])], str(tmp_path))
    assert [(i["cell"], i["judge"], "judge_issue" in i) for i in items] == [("judgeOnly", "a is gone", False)]


def test_a_judge_s_mismatch_on_an_undecided_form_keeps_an_item(tmp_path):
    exports = [_fn("run_tasks_parallel", "pkg/m.py", "def run_tasks_parallel(tasks: list[Task]) -> Callable[[Any], Any]:",
                   ["tasks"], "Callable[[Any], Any]")]
    plan = _plan({"name": "run_tasks_parallel", "line": 1, "documented": {"params": "tasks: list[Task]", "return_type": "Task"}},
                 {"name": "other", "line": 9, "documented": {"params": "a"}})
    judge = _mismatch(name="run_tasks_parallel", issue="annotation-contradicted: it returns a function")
    _write_sources(tmp_path, exports)
    forms, items = cs.compare(plan, exports, [{"file": "pkg/m.py", "signature_mismatches": [judge]}], str(tmp_path))
    assert [f[2:] for f in forms] == [["undecided", "type-name"], ["undecided", "no-declaration"]]
    assert len(items) == 1 and {k: items[0][k] for k in ("cell", "code", "judge")} == {
        "cell": "undecided", "code": "type-name", "judge": "annotation-contradicted: it returns a function"}
    assert items[0]["script"].startswith("returns `Task` documented")
    line = cs.section({"counts": cs.tally(forms), "forms": forms, "items": items}).splitlines()[4]
    assert line.endswith("and says mismatch on 1 the script did not decide.")


# --------------------------------------------------------------------------
# What it writes, and what it reads
# --------------------------------------------------------------------------

@pytest.mark.parametrize("change, message", [
    (lambda args: [], "the following arguments are required: command"),
    (lambda args: args[:-2], "the following arguments are required: --output"),
    (lambda args: [*args, "--two", "lines\nof it"], "unrecognized arguments: --two lines of it"),
])
def test_a_wrong_command_line_ends_as_any_other_error_does(tmp_path, change, message):
    """Exit 1 and one line, not argparse's exit 2 with its usage text."""
    run, src, version, report = _run_dir(tmp_path)
    old = report.read_bytes()
    done = _cli(change(_args(run, src, version, report)))
    assert (done.returncode, done.stdout, done.stderr) == (1, "", f"error: ValueError: {message}\n")
    assert report.read_bytes() == old and not (version / SHADOW).exists()


def test_a_file_at_the_old_fixed_temporary_name_is_left_alone(tmp_path):
    run, src, version, report = _run_dir(tmp_path)
    mine = [version / f"{SHADOW}.skf-tmp", version / f"{report.name}.skf-tmp"]
    for path in mine:
        path.write_text("another writer's", encoding="utf-8")
    assert _cli(_args(run, src, version, report)).returncode == 0
    assert [path.read_text(encoding="utf-8") for path in mine] == ["another writer's"] * 2
    assert sorted(version.glob("*.skf-tmp")) == sorted(mine)


def test_a_temporary_name_another_writer_holds_is_neither_written_nor_removed(tmp_path, monkeypatch, capsys):
    run, src, version, report = _run_dir(tmp_path)
    old = report.read_bytes()
    monkeypatch.setattr(cs.secrets, "token_hex", lambda n: "0" * 2 * n)
    held = version / f"{SHADOW}.{cs.os.getpid()}-00000000.skf-tmp"
    held.write_text("another writer's", encoding="utf-8")
    assert cs.main(_args(run, src, version, report)) == 1
    assert "FileExistsError" in capsys.readouterr().err
    assert held.read_text(encoding="utf-8") == "another writer's" and report.read_bytes() == old
    assert not (version / SHADOW).exists()


@pytest.mark.parametrize("call,name", [("fsync", None), ("replace", "output"), ("replace", "report")])
def test_a_failed_write_leaves_no_file_of_its_own_and_the_report_as_it_was(call, name, tmp_path, monkeypatch, capsys):
    """The report's temporary file cannot be written, the shadow file cannot be put in place, or the report cannot."""
    run, src, version, report = _run_dir(tmp_path)
    before, real, calls = _tree(tmp_path), getattr(cs.os, call), []

    def failing(*args):
        calls.append(args)
        if len(calls) == 2 if name is None else Path(args[1]).name == {"output": SHADOW, "report": report.name}[name]:
            raise PermissionError("the write failed")
        return real(*args)

    monkeypatch.setattr(cs.os, call, failing)
    assert cs.main(_args(run, src, version, report)) == 1
    out = capsys.readouterr()
    assert out.out == "" and out.err == "error: PermissionError: the write failed\n"
    assert _tree(tmp_path) == before


@pytest.mark.parametrize("links", ["", "no hard links", "no links"])
@pytest.mark.parametrize("name", ["output", "report"])
@pytest.mark.parametrize("link", ["", "a file", "nothing"])
def test_a_failed_second_run_puts_the_first_run_s_file_back(links, name, link, tmp_path, monkeypatch, capsys):
    run, src, version, report = _run_dir(tmp_path)
    assert cs.main(_args(run, src, version, report)) == 0
    shadow = version / SHADOW
    if link:
        shadow.rename(tmp_path / ("elsewhere.json" if link == "a file" else "moved.json"))
        try:
            shadow.symlink_to(tmp_path / "elsewhere.json")
        except OSError:
            pytest.skip("this account may not make a link")
    first, before, real, failed = shadow.exists() and shadow.read_bytes(), _tree(tmp_path), cs.os.replace, []
    (run / "extract-full.json").write_text(json.dumps({"exports": []}), encoding="utf-8")     # another answer
    before[str(run / "extract-full.json")] = _tree(run)[str(run / "extract-full.json")]

    def failing(source, target):
        if not failed and Path(target).name == {"output": SHADOW, "report": report.name}[name]:
            failed.append(target)
            raise PermissionError("held open by another program")
        return real(source, target)

    def refused(*args, **kwargs):
        raise OSError("this file system makes no such link")

    monkeypatch.setattr(cs.os, "replace", failing)
    if links:                                           # the earlier file is copied, or else moved aside
        monkeypatch.setattr(cs.os, "link", refused)
    if links == "no links":
        monkeypatch.setattr(cs.os, "symlink", refused)
    capsys.readouterr()
    assert cs.main(_args(run, src, version, report)) == 1 and failed
    assert capsys.readouterr().err == "error: PermissionError: held open by another program\n"
    assert _tree(tmp_path) == before and shadow.is_symlink() is bool(link)
    assert (shadow.exists() and shadow.read_bytes()) == first
    monkeypatch.setattr(cs.os, "replace", real)
    assert cs.main(_args(run, src, version, report)) == 0
    assert shadow.read_bytes() != first and not list(version.glob("*.skf-tmp"))


@pytest.mark.parametrize("link", ["", "a file", "no hard links"])
def test_a_second_run_only_ever_replaces_the_first_run_s_file(link, tmp_path, monkeypatch):
    """The first run's file keeps a second name while the second run puts its own in place: a reader beside the run
    never finds the output missing, since it is replaced and never moved away or removed. On a file system with no
    hard links the second name is a copy."""
    run, src, version, report = _run_dir(tmp_path)
    assert cs.main(_args(run, src, version, report)) == 0
    shadow, seen, replace, unlink = version / SHADOW, [], cs.os.replace, cs.os.unlink
    def refused(*args, **kwargs):
        raise OSError("this file system makes no hard link")

    if link == "no hard links":
        monkeypatch.setattr(cs.os, "link", refused)
    elif link:
        shadow.rename(tmp_path / "elsewhere.json")
        try:
            shadow.symlink_to(tmp_path / "elsewhere.json")
        except OSError:
            pytest.skip("this account may not make a link")
    monkeypatch.setattr(cs.os, "replace", lambda a, b: (seen.append((Path(a).name, Path(b).name, shadow.exists())), replace(a, b))[1])
    monkeypatch.setattr(cs.os, "unlink", lambda p, *a, **k: (
        Path(p).exists() and seen.append((Path(p).name, "removed", shadow.exists())), unlink(p, *a, **k))[1])
    assert cs.main(_args(run, src, version, report)) == 0
    assert [b for a, b, _ in seen] == [SHADOW, report.name, "removed"] and all(there for *_, there in seen)
    assert SHADOW not in [a for a, _, _ in seen] and not list(version.glob("*.skf-tmp"))
    assert not shadow.is_symlink() and json.loads(shadow.read_text(encoding="utf-8"))["counts"]["forms"] == 1


def test_both_temporary_files_are_synced_before_either_target_changes(tmp_path, monkeypatch):
    run, src, version, report = _run_dir(tmp_path)
    order, sync, replace, sizes = [], cs.os.fsync, cs.os.replace, []
    monkeypatch.setattr(cs.os, "fsync", lambda fd: (order.append("fsync"), sizes.append(cs.os.fstat(fd).st_size), sync(fd))[2])
    monkeypatch.setattr(cs.os, "replace", lambda a, b: (order.append(Path(b).name), replace(a, b))[1])
    assert cs.main(_args(run, src, version, report)) == 0
    assert order == ["fsync", "fsync", SHADOW, report.name]
    assert sizes == [(version / SHADOW).stat().st_size, report.stat().st_size], "synced before all of it was written"


# Values of another type than the contract's, one at a time in every field the run reads.
WRONG = [{}, [], [{}], [None], [1], [[]], 0, -1, 1.5, True, False, None, "", "x", {"a": 1}]


def _fields(value, at=()):
    yield at
    if isinstance(value, dict):
        for key, inner in value.items():
            yield from _fields(inner, (*at, key))
    elif isinstance(value, list):
        for i, inner in enumerate(value):
            yield from _fields(inner, (*at, i))


def _swept(at):
    """Whether the sweep gives `at` another value: a field of `f`'s check, of its extraction row or of the judge's result,
    never one of `g`'s, a list that holds `g`'s, or a field of a mismatch, which the scorer's schema checks."""
    return at[:5] == ("plan", "files", 0, "checks", 0) or at[:2] == ("exports", 0) or (
        at[:2] == ("results", 0) and len(at) > 2 and not (at[2] == "signature_mismatches" and len(at) > 4))


@pytest.mark.parametrize("file", ["pkg/m.py", "pkg/w.ts"])
def test_a_value_of_a_wrong_type_in_any_field_costs_its_own_form_alone(file, tmp_path):
    """The run goes on whatever value of another type a field holds, and `g`, written beside `f` everywhere, keeps the
    answers of its two forms. A result that breaks the scorer's schema ends the run: the scorer refuses it too."""
    py = file.endswith(".py")
    sig = {n: f"def {n}(a: int) -> bool:" if py else f"export function {n}(a: number): boolean {{" for n in "fg"}
    _write_sources(tmp_path, [_fn(n, file, sig[n], ["a"]) for n in "fg"])

    def check(n):
        return {"name": n, "line": 1, "signatureLine": 1, "member": False, "candidates": [{"file": file, "line": 1}],
                "documented": {"params": "a", "return_type": None, "usage_signature": None, "signature_form": "partial"},
                "alternatives": [{"usage_signature": [f"{n}(1)"]}],
                "bound": [{"form": 0, "file": file, "line": 1, "candidates": [{"file": file, "line": 1}]}]}

    world = {"plan": _plan(check("f"), check("g"), file=file),
             "exports": [{**_fn(n, file, sig[n], [], "bool" if py else "boolean"), "source_line": 1,
                          "params": [{"name": "a", "type": "int" if py else "number", "default": None, "optional": False}]}
                         for n in "fg"],
             "results": [{"file": file, "undecided": [{"export": "z", "at": "x", "rule": "r", "reading": "q"}],
                          "unrecorded": [{"name": "z", "file": file, "line": 1}],
                          "signature_mismatches": [_mismatch(documented_sig="f(1)", form=1)]}]}
    g = [f[2:] for f in cs.compare(world["plan"], world["exports"], world["results"], str(tmp_path))[0][2:]]
    assert g == [["bothMatch"], ["bothMatch"]]
    tried = 0
    for at in filter(_swept, _fields(world)):
        for wrong in WRONG:
            w = copy.deepcopy(world)
            inner = w
            for key in at[:-1]:
                inner = inner[key]
            inner[at[-1]] = wrong
            cs._missing_judge(w["plan"], w["results"])
            forms = cs.compare(w["plan"], w["exports"], w["results"], str(tmp_path))[0]
            assert [f[2:] for f in forms[-2:]] == g, (at, wrong)
            tried += 1
    assert tried > 800


def test_an_invalid_escape_in_a_call_or_a_default_raises_no_warning(tmp_path):
    decl = _fn("find", "pkg/m.py", 'def find(pattern: str = "\\d+", text: str = "") -> list:', ["pattern", "text"], "list")
    _write_sources(tmp_path, [decl])
    with warnings.catch_warnings(record=True) as seen:
        warnings.simplefilter("always")
        answer = cs.decide({"usage_signature": 'find("\\w+", text)'}, [dict(decl)], str(tmp_path))
    assert answer[0] == "match" and [str(w.message) for w in seen] == []


@pytest.mark.parametrize("where", ["issue", "form", "signature", "name"])
def test_half_a_character_pair_is_written_as_an_escape(where, tmp_path):
    """A judge that writes half a pair, or a file name that is no UTF-8, loses no run."""
    half = "\ud83d"
    form = {"params": f'c: int = "{half}"' if where == "form" else "c: int"}
    run, src, version, report = _run_dir(tmp_path, forms=[form], mismatches=[_mismatch(issue=half)] if where in ("issue", "form") else ())
    extraction = json.loads((run / "extract-full.json").read_text(encoding="utf-8"))
    plan = json.loads((run / "signature-plan.json").read_text(encoding="utf-8"))
    if where == "signature":
        extraction["exports"][0]["signature"] = f'def f(a: int, b: str = "{half}") -> bool:'
    if where == "name":
        extraction["exports"][0]["export_name"] = plan["files"][0]["checks"][0]["name"] = f"f{half}"
    (run / "extract-full.json").write_text(json.dumps(extraction), encoding="utf-8")
    (run / "signature-plan.json").write_text(json.dumps(plan), encoding="utf-8")
    done = _cli(_args(run, src, version, report))
    assert done.returncode == 0, done.stderr
    raw = (version / SHADOW).read_bytes().decode("utf-8")
    item = json.loads(raw)["items"][0]
    assert "\\ud83d" in raw
    assert half in {"issue": item["judge"], "form": item["documented"], "signature": item["source"], "name": item["name"]}[where]
    assert cs.HEADING in report.read_bytes().decode("utf-8")


@pytest.mark.parametrize("name", ["signature-plan.json", "extract-full.json"])
def test_an_input_with_a_byte_order_mark_is_read(name, tmp_path):
    run, src, version, report = _run_dir(tmp_path)
    (run / name).write_bytes(b"\xef\xbb\xbf" + (run / name).read_bytes())
    done = _cli(_args(run, src, version, report))
    assert done.returncode == 0, done.stderr


def test_a_list_that_writes_a_type_for_some_member_is_a_signature():
    assert [cs._kind({"params": text}, ".py") for text in ("a: int, b", "a, b=1", "a, b", "")] == [
        "py/signature", "py/signature", "py/names", "py/names"]


def test_a_long_name_and_place_are_cut_in_the_section():
    item = {"cell": "scriptOnly", "name": "n" * 200, "at": "p" * 200, "script": "s" * 300, "judge": ""}
    out = {"counts": cs.tally([["k", "py/call", "scriptOnly"]]), "forms": [["k", "py/call", "scriptOnly"]], "items": [item]}
    line = next(line for line in cs.section(out).splitlines() if line.startswith("- "))
    assert line == (f"- `{'n' * 117}...` ({'p' * 157}...): only the script says mismatch: {'s' * 197}...")


# --------------------------------------------------------------------------
# The first review of #1457: a judge left out, a run that ends on its own, the modes kept, a parent gone, no folder named.


def _two_batches(tmp_path):
    """Two batches, the second's form bound to the file the first batch's judge reads: `_missing_judge` alone finds a
    result for it in either batch."""
    run, src, version, report = _run_dir(tmp_path)
    g = "def g(a: int) -> bool:"
    with (src / "pkg" / "m.py").open("a", encoding="utf-8") as fh:
        fh.write(f"\n\n{g}\n    return True\n")
    extraction = json.loads((run / "extract-full.json").read_text(encoding="utf-8"))
    extraction["exports"].append({**_decl("pkg/m.py", g, ["a"], "bool"), "export_name": "g", "line": 5})
    (run / "extract-full.json").write_text(json.dumps(extraction), encoding="utf-8")
    plan = json.loads((run / "signature-plan.json").read_text(encoding="utf-8"))
    plan["files"].append({"file": "pkg/n.py", "checks": [{"name": "g", "line": 1, "documented": {"params": "a: int"},
                                                          "bound": [{"form": 0, "file": "pkg/m.py", "line": 5}]}]})
    plan["batches"].append({"files": ["pkg/n.py"], "checks": 1})
    (run / "signature-plan.json").write_text(json.dumps(plan), encoding="utf-8")
    (run / "signatures-2.txt").write_text(json.dumps({"file": "pkg/n.py", "signature_mismatches": [
        _mismatch(name="g", source_sig=g, documented_sig="a: int")]}), encoding="utf-8")
    return run, src, version, report


@pytest.mark.parametrize("numbers,says", [((1, 2), ""), ((1,), "1 --results for the plan's 2 batches"),
                                          ((2,), "1 --results for the plan's 2 batches"),
                                          ((1, 2, 2), "3 --results for the plan's 2 batches"),
                                          ((1, 1), "a judge result leaves out a file of its batch: batches[2]"),
                                          ((2, 2), "a judge result leaves out a file of its batch: batches[1]"),
                                          ((2, 1), "a judge result leaves out a file of its batch: batches[1]")])
def test_a_batch_left_out_or_given_twice_is_never_read_as_agreement(numbers, says, tmp_path):
    """The second judge says mismatch on a form bound to the first batch's file: with its result left out, the form
    would be a match on which both agree."""
    run, src, version, report = _two_batches(tmp_path)
    before = _tree(tmp_path)
    done = _cli(_args(run, src, version, report, [run / f"signatures-{n}.txt" for n in numbers]))
    if not says:
        assert done.returncode == 0, done.stderr
        assert json.loads((version / SHADOW).read_text(encoding="utf-8"))["counts"]["judgeOnly"] == 1
        return
    assert (done.returncode, done.stdout) == (1, "") and says in done.stderr, done.stderr
    assert _tree(tmp_path) == before


def test_a_plan_of_no_batches_is_the_fallback_scan_s_and_is_not_counted(tmp_path):
    """The fallback per-file scan writes a plan whose `batches` is empty: the run never gets this far, and the count
    asks for nothing; a plan with no `batches` at all is no plan of the scorer's."""
    run, src, version, report = _run_dir(tmp_path)
    plan = json.loads((run / "signature-plan.json").read_text(encoding="utf-8"))
    (run / "signature-plan.json").write_text(json.dumps(plan | {"batches": []}), encoding="utf-8")
    assert _cli(_args(run, src, version, report)).returncode == 0
    del plan["batches"]
    (run / "signature-plan.json").write_text(json.dumps(plan), encoding="utf-8")
    done = _cli(_args(run, src, version, report))
    assert done.returncode == 1 and "no `batches` list of file lists" in done.stderr


def test_a_form_past_the_budget_is_left_undecided_and_the_run_still_writes(tmp_path, monkeypatch, capsys):
    run, src, version, report = _run_dir(tmp_path, forms=[{"params": "a"}, {"return_type": "bool"}])
    monkeypatch.setattr(cs, "BUDGET", -1)
    assert cs.main(_args(run, src, version, report)) == 0
    assert [form[2:] for form in json.loads((version / SHADOW).read_text(encoding="utf-8"))["forms"]] == [
        ["undecided", "out-of-time"]] * 2
    assert "out-of-time" in report.read_text(encoding="utf-8").partition(cs.HEADING)[2]
    assert json.loads(capsys.readouterr().out)["forms"] == 2


def test_a_method_past_the_budget_is_still_a_method(tmp_path, monkeypatch):
    """`method` comes from the check, not from comparing, so the budget leaves it as it is: the counts by reason keep
    the methods apart from the forms the script did not reach."""
    exports = [_fn("f", "pkg/m.py", "def f(a: int):", ["a"]), _fn("g", "pkg/m.py", "def g(a: int):", ["a"])]
    _write_sources(tmp_path, exports)
    plan = _plan({"name": "f", "line": 1, "documented": {"params": "a: int"}},
                 {"name": "g", "line": 2, "member": True, "documented": {"params": "a: int"}})
    monkeypatch.setattr(cs, "BUDGET", -1)
    assert [f[2:] for f in cs.compare(plan, exports, [], str(tmp_path))[0]] == [["undecided", "out-of-time"],
                                                                                 ["undecided", "method"]]


def test_the_budget_leaves_the_step_s_timeout_room_to_read_and_write():
    assert 0 < cs.BUDGET <= 30, "half of the step's 60 s at most: the rest reads the files and writes"


def test_a_big_file_is_read_once_for_all_its_forms(tmp_path):
    """The review's file: many types, then many functions, no semicolons. Each form once read the whole file for each
    of its names, so the time grew with the square of the file; now the file's names are read once."""
    n = 300
    sig = [f"export function fn{k}(a: string, b: Map<string, number>, c?: Array<Item>): Promise<Result>" for k in range(n)]
    text = "".join(f"import {{ T{k} as U{k} }} from './t{k}'\nexport interface I{k} {{\n  field: string\n}}\n" for k in range(n))
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "big.ts").write_text(text + "".join(f"{s} {{\n  return x\n}}\n" for s in sig), encoding="utf-8")
    params = [{"name": "a", "type": "string"}, {"name": "b", "type": "Map<string, number>"},
              {"name": "c", "type": "Array<Item>", "optional": True}]
    exports = [{**_fn(f"fn{k}", "pkg/big.ts", sig[k] + " {", "abc", "Promise<Result>"), "params": params} for k in range(n)]
    plan = _plan(*[{"name": f"fn{k}", "line": 1, "documented": {"params": "a: string, b: Map<string, number>, c?: Item[]",
                                                               "return_type": "Promise<Result>"}} for k in range(n)],
                 file="pkg/big.ts")
    cs._ts_bound.cache_clear()
    cs._declared.cache_clear()
    began = time.process_time()
    forms, _ = cs.compare(plan, exports, [], str(tmp_path))
    took = time.process_time() - began
    assert len(forms) == n and {form[2] for form in forms} == {"bothMatch"}
    assert cs._ts_bound.cache_info().misses <= 2 and cs._declared.cache_info().misses == 1
    assert took < 15, f"{took:.1f} s of CPU time for {n} forms of one file"


BINDS = [  # (text, how, name, found): each way of the per-name search, in one reading
    ("import type X = require('x')", "renamed", "X", True),     # at its `type`
    ("import * as X from 'x'", "renamed", "X", True), ("import * as X from 'x'", "declared", "X", True),
    ("export * as X from 'x'", "renamed", "X", True), ("export * as X from 'x'", "declared", "X", False),
    ("import type X from 'x'", "declared", "X", True), ("import type * as X from 'x'", "declared", "X", True),
    ("import type { A as B } from 'x'", "renamed", "B", True), ("import type { A as B } from 'x'", "declared", "A", True),
    ("import type A, { B as C } from 'x'", "renamed", "C", True),   # TypeScript rejects it; read as before all the same
    ("import A, * as X from 'x'", "declared", "A", True), ("export type { A as B }", "renamed", "B", True),
    ("export { A as B }", "renamed", "B", True), ("export { A as B }", "declared", "A", False),
    ("import { \"a-b\" as C } from 'x'", "renamed", "C", True), ("import { 'a-b' as C } from 'x'", "renamed", "C", True),
    ("import { 'as D' as E } from 'x'", "renamed", "D", False), ("import { \"as D\" as E } from 'x'", "renamed", "D", False),
    ("import { 'as D' as E } from 'x'", "renamed", "E", True)]


@pytest.mark.parametrize("text, how, name, found", BINDS)
def test_one_reading_finds_each_way_a_ts_file_binds_a_name(text, how, name, found):
    assert cs._ts_binds(name, text, how) is found


@pytest.mark.skipif(os.name == "nt", reason="the modes of POSIX")
@pytest.mark.parametrize("mode", [0o600, 0o640, 0o444])
def test_both_files_keep_the_modes_they_had(mode, tmp_path):
    """As check-claims.py's _write_atomic does for the same report earlier in §4c."""
    run, src, version, report = _run_dir(tmp_path)
    shadow = version / SHADOW
    shadow.write_text("{}", encoding="utf-8")
    for path in (report, shadow):
        path.chmod(mode)
    assert _cli(_args(run, src, version, report)).returncode == 0
    assert [stat.S_IMODE(path.stat().st_mode) for path in (report, shadow)] == [mode, mode]
    assert json.loads(shadow.read_text(encoding="utf-8"))["counts"]["forms"] == 1


def test_it_writes_nothing_once_the_process_that_started_it_has_ended(tmp_path, monkeypatch, capsys):
    run, src, version, report = _run_dir(tmp_path)
    (version / SHADOW).write_text("an earlier pass's", encoding="utf-8")
    before = _tree(tmp_path)
    monkeypatch.setattr(cs, "PARENT", -1)
    assert cs.main(_args(run, src, version, report)) == 1
    assert capsys.readouterr().err == ("error: RuntimeError: the process that started the script has ended, so it "
                                       "writes nothing\n")
    assert _tree(tmp_path) == before and not list(version.glob("*.skf-tmp"))


@pytest.mark.skipif(not hasattr(os, "mkfifo") or sys.platform == "win32", reason="a FIFO holds the script")
def test_a_script_whose_uv_was_killed_writes_nothing(tmp_path):
    """The review's case: `uv` killed by the step's timeout while its child waits on a file, and the run goes on. The
    child, given another parent, reads on and stops before it writes."""
    run, src, version, report = _run_dir(tmp_path)
    fifo = run / "extract-full.json"
    extraction = fifo.read_bytes()
    fifo.unlink()
    os.mkfifo(fifo)
    before = _tree(tmp_path)
    wrapper = subprocess.Popen(
        [sys.executable, "-I", "-c", "import subprocess, sys\nchild = subprocess.Popen(sys.argv[1:])\n"
         "print(child.pid, flush=True)\nchild.wait()", sys.executable, "-I", str(SCRIPT), *_args(run, src, version, report)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    child = int(wrapper.stdout.readline())
    try:
        deadline, fd = time.monotonic() + 60, None
        while fd is None:                               # opens once the child has opened the FIFO to read it
            try:
                fd = os.open(fifo, os.O_WRONLY | os.O_NONBLOCK)
            except OSError:
                assert time.monotonic() < deadline and wrapper.poll() is None, "the child never read the extraction"
                time.sleep(0.05)
        wrapper.kill()
        wrapper.wait()
        os.set_blocking(fd, True)
        os.write(fd, extraction)
        os.close(fd)
        out, err = wrapper.communicate(timeout=60)      # the child holds both pipes, so they end when it does
    finally:
        try:
            os.kill(child, signal.SIGKILL)
        except OSError:
            pass
    assert out == "" and err == "error: RuntimeError: the process that started the script has ended, so it writes nothing\n"
    assert _tree(tmp_path) == before


def test_an_error_names_no_folder_of_this_machine(tmp_path, monkeypatch):
    """Its line goes into the report, which is committed with the forge data: a path is named from the project root,
    the source tree, the skill's folder or the home folder, as init.md §6c names the skill's folder."""
    project, src = tmp_path / "project", tmp_path / "elsewhere" / "src"
    for folder in (project, src):
        folder.mkdir(parents=True)
    for home in ("HOME", "USERPROFILE"):                # the project lies in the home folder, the longer root first
        monkeypatch.setenv(home, str(tmp_path))
    monkeypatch.setenv("PWD", str(tmp_path / "other"))  # a shell started in another folder: it is not the root
    monkeypatch.chdir(project)
    sep, top = os.sep, Path(os.path.abspath(os.sep + "top"))     # a folder of the drive's root: two parts
    cases = [(f"--plan {project / 'a.json'} cannot be read", f"--plan .{sep}a.json cannot be read", str(src)),
             (f"in {src / 'pkg' / 'm.py'}: no", f"in {{source_path}}{sep}pkg{sep}m.py: no", str(src)),
             (f"at {cs.HERE / 'x.py'}", f"at {{skill-root}}{sep}scripts{sep}x.py", str(src)),
             (f"near {tmp_path / 'other' / 'c.json'}", f"near ~{sep}other{sep}c.json", str(src)),
             (f"in {top / 'x.py'}", f"in {{source_path}}{sep}x.py", str(top)),
             (f"at {project / 'a.json'} with no source", f"at .{sep}a.json with no source", ""),
             (f"at {str(project).upper()}{sep}a.json",         # Windows names a folder in any case, POSIX does not
              f"at .{sep}a.json" if os.name == "nt" else f"at {str(project).upper()}{sep}a.json", str(src))]
    for given, said, source in cases:
        assert cs._error_line(ValueError(given), source) == f"error: ValueError: {said}\n"
    link = tmp_path / "link"
    try:
        link.symlink_to(project, target_is_directory=True)
    except OSError:                                     # Windows without the right to make links
        pass
    else:
        monkeypatch.setenv("PWD", str(link))            # a shell started in the link spells the folder so
        assert cs._error_line(ValueError(f"under {link / 'b.json'}"), str(src)) == f"error: ValueError: under .{sep}b.json\n"
    near = cs._error_line(ValueError(f"{project}-old{sep}a.json and {project}"), str(src))
    assert near.endswith(" and .\n") and f".-old{sep}" not in near, "a folder named like the root is another folder"
    odd = tmp_path / ("pro\\ject" if sep == "/" else "quoted")    # repr() doubles a `\` of a POSIX name too
    odd.mkdir()
    monkeypatch.chdir(odd)
    quoted = cs._error_line(FileNotFoundError(2, "No such file", str(odd / "a.json")), "")
    assert quoted == f"error: FileNotFoundError: [Errno 2] No such file: '.{repr(sep)[1:-1]}a.json'\n", quoted
    assert cs._error_line(ValueError("/ and / again"), "/") == "error: ValueError: / and / again\n", "never a bare root"
    assert len(cs._error_line(ValueError("x" * 600))) == 501, "one line of 500 characters at most"


@pytest.mark.parametrize("name", ["my project two  blanks", "tab\tname"])
def test_an_error_names_a_root_whose_name_holds_two_blanks_or_a_tab(name, tmp_path, monkeypatch):
    """The folders are put in before the blanks are joined, as written and as repr() writes them, so a run of blanks or
    a tab in a folder's name still names the root."""
    if os.name == "nt" and "\t" in name:
        pytest.skip("Windows allows no tab in a folder's name")
    project, sep = tmp_path / name, os.sep
    project.mkdir()
    for home in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(home, str(tmp_path / "home"))
    monkeypatch.setenv("PWD", str(project))
    monkeypatch.chdir(project)
    plan, inner = project / "_bmad-output" / "plan.json", repr(sep)[1:-1]
    assert cs._error_line(ValueError(f"--plan {plan} cannot be read"), "") == (
        f"error: ValueError: --plan .{sep}_bmad-output{sep}plan.json cannot be read\n")
    assert cs._error_line(ValueError(f"--plan {str(plan)!r} cannot be read"), "") == (
        f"error: ValueError: --plan '.{inner}_bmad-output{inner}plan.json' cannot be read\n")


def test_an_error_line_is_written_where_no_home_or_no_current_folder_resolves(tmp_path, monkeypatch):
    """No home folder resolves where `HOME` is unset for an account the system does not name, and the folder the script
    runs in may be gone: the line is still one line, and it names the folders it can."""
    project, src, sep = tmp_path / "project", tmp_path / "src", os.sep
    for folder in (project, src):
        folder.mkdir()
    for home in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(home, str(tmp_path / "home"))
    monkeypatch.setenv("PWD", str(project))
    monkeypatch.chdir(project)
    with monkeypatch.context() as m:
        m.setattr(cs.os.path, "expanduser", lambda path: path)     # `~` comes back as `~`, and is no folder
        assert cs._error_line(ValueError(f"--plan {project / 'a.json'} or {project / '~' / 'b.json'}"), str(src)) == (
            f"error: ValueError: --plan .{sep}a.json or .{sep}~{sep}b.json\n")

    def gone(*args, **kwargs):          # the folder it runs in was removed
        raise FileNotFoundError(2, "No such file or directory")

    def absolute_only(spell):           # so no path relative to it can be spelled
        return lambda path, *args, **kwargs: spell(path, *args, **kwargs) if os.path.isabs(path) else gone()

    with monkeypatch.context() as m:    # as on Windows, whose abspath() needs no getcwd() for a path that is absolute
        m.setattr(cs.os, "getcwd", gone)
        m.setattr(cs.os.path, "abspath", absolute_only(os.path.abspath))
        m.setattr(cs.os.path, "realpath", gone)     # Windows' asks getcwd() first, whatever the path
        line = cs._error_line(ValueError(f"in {src / 'm.py'} and {project / 'a.json'}"), str(src))
    assert line == f"error: ValueError: in {{source_path}}{sep}m.py and {project / 'a.json'}\n"


def test_a_failed_run_says_where_from_the_project_root(tmp_path):
    run, src, version, report = _run_dir(tmp_path)
    report.unlink()
    done = _cli(_args(run, src, version, report), cwd=tmp_path)
    assert done.returncode == 1 and str(tmp_path) not in done.stderr and tmp_path.as_posix() not in done.stderr
    assert done.stderr.startswith(f"error: ValueError: --report .{os.sep}forge{os.sep}"), done.stderr


def test_a_failed_run_names_the_source_tree_as_its_binding(tmp_path):
    """A `--source-root` outside the project and the home folder that is no folder: the line says `{source_path}`."""
    run, src, version, report = _run_dir(tmp_path)
    project, home, elsewhere = tmp_path / "project", tmp_path / "home", tmp_path / "srv" / "acme-src" / "lib"
    project.mkdir()
    home.mkdir()
    args = _args(run, src, version, report)
    args[args.index("--source-root") + 1] = str(elsewhere)
    done = _cli(args, cwd=project, env={**os.environ, "HOME": str(home), "USERPROFILE": str(home), "PWD": str(project)})
    assert done.returncode == 1 and str(elsewhere) not in done.stderr and elsewhere.as_posix() not in done.stderr
    assert done.stderr.startswith("error: ValueError: --source-root '{source_path}' is no folder"), done.stderr
