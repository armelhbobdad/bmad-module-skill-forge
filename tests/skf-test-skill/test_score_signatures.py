#!/usr/bin/env python3
"""Tests for score-signatures.py (skf-test-skill coverage-check.md §2 and §2b; #613 item 1).

Signature Accuracy and Type Coverage used to be divided by hand from
unchecked subagent JSON, with `total_types` defined nowhere. The script:
  - plans the comparisons: each documented signature the source surface
    lists (its `all` set and every name on its export records, so a nested
    Python top's names keep their checks, #677), grouped by file, with its
    source line and documented signature; without a surface, the signature
    map coverage-check-tiers.md's fallback per-file scan hands each subagent
  - schema-checks every subagent result (fence stripped), and refuses one
    that breaks the contract with violations[] and exit 2
  - scores Signature Accuracy (matching over compared, on the whole
    surface) and Type Coverage (documented types over the interfaces, type
    aliases, enums and classes of the denominator set --surface-set picks),
    with compute-score.py's rounding; a restored name with no kind is named
    in a warning, never counted (#913)
  - writes each mismatch of a compared name as a ledger record, which
    gap-ledger.py append accepts as it is; a mismatch for any other name is
    a warning, never a gap
  - grades each mismatch (#793, #816): Critical `signature-mismatch`, except
    a judge's `parameter-name` difference in a TS/JS, Vue, Go or Rust file
    (Low) and an `omitted-optional` difference on an inventory entry marked
    `signature_form: "partial"` (an Info `observation`); both still match.
    The script checks the extension and the inventory flag itself, so the
    tag alone never lowers a grade
  - reports a return annotation the body contradicts (#835 follow-up): an
    `annotation-contradicted` mismatch names its `evidence_line`, which the
    script checks comes after the declaration and, with --source-root,
    holds a `return` or an arrow function's expression body; then it is an
    Info `observation` titled `Annotation contradicted: {name}` that asks
    for no change to the skill, else a Critical one with a warning that
    says why; the script checks that both signatures write the same
    parameters as the comparison rules read them (6.0.0 release gate): a
    `def` keyword, a decorator, a Go receiver, a leading `self` the source
    writes, a type only one side writes or a common equivalent spelling of
    one, a default's value and
    the names of `*args` and `**kwargs` never refuse the tag, a list of bare
    names or one with an ellipsis need not write every parameter, while a
    name, the order, a type both write, an optionality the documented list
    states, type parameters both write, a TS/JS literal default's type and a
    caller's shifted positions do
  - plans each check at the declaration the skill cites (#781): for a name
    the surface records in several files, `plan --skill-dir` picks the one
    file the skill cites on a line naming it (a table row's in its own
    cells, never in the next row, #1066), and hands the judge every
    file as `candidates` when the citations do not settle it; a record with
    no file never wins, and a mismatch found at a candidate names its `file`;
    end to end (#830), the runner and the surface give a name two monorepo
    packages define one record per file, so the cited one is compared
  - binds a documented form to the one declaration of its name its own
    citations name (#918), read at the place the inventory's `at` gives: a
    surface record, or a same-named declaration no entry point exports (the
    surface's `otherDeclarations`); the judge compares a bound form with it
    alone (with both, for a form citing a JavaScript declaration that the
    declaration file beside it types, #1354) and score takes its
    mismatch there, while a form bound to nothing is planned as before and a
    plan with no binding is byte for byte the one before; such a declaration
    is never the planned record, a candidate only as a declaration file that
    types a JavaScript record (#1354), and joins no name, set or count; a
    neighbouring line that is
    another place of the name never lends a form its citations
  - compares a signature documented with no argument (#794): `params` of
    `""` or `[]` is a signature, and of a name listed twice the entry with
    non-empty `params` or a usage form (#826) is compared
  - offers a name's other documented forms that list members, or state a
    return type (#914), as its check's `alternatives` (#826), one form per
    meaning, grades each mismatch against the form its `form` names, by that
    form's own label when its `documented_sig` quotes that form, and keeps
    every form's mismatch, at its own form when it quotes none (#919); with
    --plan the forms are the plan's; and compares a component `constant`
    the inventory gives a usage form (#837)
  - checks a `method` that gives an `owner` as `{owner}.{name}` (#1088),
    never merged with a function of its bare name, at its owner's surface
    record with its bare name as `member`, binds its forms among the
    owner's declarations, counts it only where the plan checks it, and
    takes a bound one's mismatch at the member's line, and one the judge
    reads in a file no declaration of its owner is in at that file
  - compares a documented extra (#1087), a name no entry point exports
    that the extraction declares in a scoped-in file: the surface's
    `internalDeclarations` stand in for the records it lacks, so plan
    files its check at its declaration and score counts it in Signature
    Accuracy, never in Type Coverage, and so does a method it owns
  - hands a Deep-tier judge the skill's import lines of each name and its
    documented members (#1084, plan --doc-errors), a name documented only
    by them in a check `compared` never counts, and records each
    `doc_errors` item the judge returns as an Info `Not checked by script:
    {name}` observation at the documenting line, a malformed one dropped
    with a warning; no score reads them
The surface fixture is load-coverage-inputs.py surface output built from a
--mode full extraction, so a recipe's internal match is compared only as a
documented extra.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

# Which ast-grep the real runs expect: package.json's test:python pin, or
# ast-grep's minimum under SKF_AST_GREP_AT_MINIMUM=1 (test/ast_grep_pin.py).
_AST_GREP_PIN_SPEC = importlib.util.spec_from_file_location("ast_grep_pin", REPO_ROOT / "test" / "ast_grep_pin.py")
AST_GREP_PIN = importlib.util.module_from_spec(_AST_GREP_PIN_SPEC)
_AST_GREP_PIN_SPEC.loader.exec_module(AST_GREP_PIN)

SCRIPTS = REPO_ROOT / "skills" / "skf-test-skill" / "scripts"
SCRIPT = SCRIPTS / "score-signatures.py"
GAP_LEDGER = SCRIPTS / "gap-ledger.py"
HARD_GATE = SCRIPTS / "hard-gate.py"
LOADER = SCRIPTS / "load-coverage-inputs.py"
EXTRACTOR = REPO_ROOT / "skills" / "bmod-skf" / "scripts" / "skf-extract-public-api.py"

spec = importlib.util.spec_from_file_location("score_signatures", SCRIPT)
mod = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(mod)

INVENTORY = {"exports": [
    {"name": "fetchData", "kind": "function", "params": "url: string", "return_type": "Promise<string>",
     "description": "Fetches."},
    {"name": "helper", "kind": "function", "params": "x: number", "return_type": "number", "description": "Help."},
    {"name": "Options", "kind": "interface", "description": "Options."},
    {"name": "Mode", "kind": "type", "description": "Mode."},
    {"name": "Client.run", "kind": "method", "params": "", "return_type": "void", "description": "Runs."},
    {"name": "stale", "kind": "function", "params": "", "return_type": "void", "description": "Gone."},
    {"name": "useThing", "kind": "hook", "usage_signature": "useThing(): Thing", "description": "Hook."},
], "cross_check_mismatches": []}

# load-coverage-inputs.py surface output for an extraction: internalThing was
# a recipe match no entry point exports, so no export record lists it, and the
# inventory does not document it, so its `internalDeclarations` entry is left
# out here.
SURFACE = {
    "exports": [
        {"name": "Extra", "kind": "class", "file": "src/extra.ts", "line": 1, "signatureLine": "export class Extra {",
         "origin": "extraction"},
        {"name": "Level", "kind": "enum", "file": "src/extra.ts", "line": 2, "signatureLine": "export enum Level {",
         "origin": "extraction"},
        {"name": "Mode", "kind": "type", "file": "src/index.ts", "line": 4, "signatureLine": "export type Mode =",
         "origin": "extraction"},
        {"name": "Options", "kind": "interface", "file": "src/index.ts", "line": 2,
         "signatureLine": "export interface Options {", "origin": "extraction"},
        {"name": "fetchData", "kind": "function", "file": "src/index.ts", "line": 1,
         "signatureLine": "export function fetchData(url: string): Promise<string> {", "origin": "extraction"},
        {"name": "helper", "kind": "function", "file": "src/helper.ts", "line": 1,
         "signatureLine": "export function helper(x: number): number {", "origin": "extraction"},
    ],
    "sets": {"all": ["Extra", "Level", "Mode", "Options", "fetchData", "helper"],
             "root": ["Mode", "Options", "fetchData", "helper"]},
}

MISMATCH = {"name": "helper", "line": 1, "source_sig": "(x: number, y?: number) => number",
            "documented_sig": "(x: number) => number", "issue": "missing optional parameter 'y'"}


def _write(path: Path, payload) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = payload if isinstance(payload, str) else json.dumps(payload)
    path.write_bytes(text.encode("utf-8"))
    return str(path)


def _files(tmp_path: Path) -> tuple[str, str]:
    return _write(tmp_path / "inventory.json", INVENTORY), _write(tmp_path / "surface.json", SURFACE)


def _run(*args: str, cwd: Path | None = None, timeout: float | None = None) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, encoding="utf-8",
                          cwd=cwd, timeout=timeout)


# --------------------------------------------------------------------------
# plan
# --------------------------------------------------------------------------


def test_the_plan_compares_each_documented_signature_on_the_surface(tmp_path):
    inventory, surface = _files(tmp_path)
    out_path = tmp_path / "signature-plan.json"
    proc = _run("plan", "--inventory", inventory, "--surface", surface, "--output", str(out_path))
    assert proc.returncode == 0, proc.stderr
    plan = json.loads(out_path.read_text(encoding="utf-8"))
    assert plan == json.loads(_run("plan", "--inventory", inventory, "--surface", surface).stdout)
    # #1018: the step reads the plan from the file, so stdout gives only its counts and the path; #1188: and
    # the number of batches, one judge each
    assert json.loads(proc.stdout) == {"compared": 2, "files": 2, "checks": 2, "batches": 1, "documented": 4,
                                       "output": str(out_path), "judgeFiles": [str(out_path.parent / "judge-1.json")],
                                       "warnings": []}
    assert plan["batches"] == [{"files": ["src/helper.ts", "src/index.ts"], "checks": 2}]
    assert plan["compared"] == 2  # stale and useThing are not on the surface; a method never is
    assert plan["files"] == [
        {"file": "src/helper.ts", "checks": [{"name": "helper", "line": 1,
                                              "signatureLine": "export function helper(x: number): number {",
                                              "documented": {"params": "x: number", "return_type": "number"}}]},
        {"file": "src/index.ts", "checks": [{"name": "fetchData", "line": 1,
                                             "signatureLine": "export function fetchData(url: string): Promise<string> {",
                                             "documented": {"params": "url: string",
                                                            "return_type": "Promise<string>"}}]},
    ]
    assert set(plan["documentedSignatures"]) == {"fetchData", "helper", "stale", "useThing"}


def test_the_plan_without_a_surface_is_the_signature_map(tmp_path):
    inventory, _ = _files(tmp_path)
    plan = json.loads(_run("plan", "--inventory", inventory).stdout)
    assert plan["files"] == [] and plan["batches"] == [] and plan["compared"] == 0 and plan["notCompared"] == []
    assert plan["documentedSignatures"]["useThing"] == {"usage_signature": "useThing(): Thing"}


def test_the_plan_with_output_prints_only_a_summary(tmp_path):
    """#1018: with --output the plan goes to the file alone and stdout is its summary, so the step's run files hold
    the one copy. The fallback scan's plan has no surface, hence no files and no checks: `documented` counts the
    signature map it sends each subagent. Without --output stdout is the plan, as before."""
    inventory, _ = _files(tmp_path)
    out_path = tmp_path / "run" / "signature-plan.json"
    proc = _run("plan", "--inventory", inventory, "--output", str(out_path))
    assert proc.returncode == 0, proc.stderr
    summary = json.loads(proc.stdout)
    assert summary == {"compared": 0, "files": 0, "checks": 0, "batches": 0, "documented": 4,
                       "output": str(out_path), "judgeFiles": [], "warnings": []}
    assert "documentedSignatures" not in proc.stdout and "useThing" not in proc.stdout
    plan = json.loads(out_path.read_text(encoding="utf-8"))
    assert plan == json.loads(_run("plan", "--inventory", inventory).stdout)
    assert len(plan["documentedSignatures"]) == summary["documented"]


def _groups(*sizes: tuple[str, int]) -> list[dict]:
    """A plan's files[] entries: each file with that many checks."""
    return [{"file": file, "checks": [{"name": f"{file}-{n}"} for n in range(count)]} for file, count in sizes]


def test_the_plan_batches_its_files_under_a_check_budget():
    """#1188: one judge takes a batch, where coverage-check §2 delegated one per file: the files[] entries in
    order, at most 10 files and 25 checks a batch; the entry "" (no file to read) and an entry of more than 25
    checks each sit alone and close the batch before them."""
    assert (mod.BATCH_CHECKS, mod.BATCH_FILES) == (25, 10)
    files = _groups(("", 1), ("a", 3), ("b", 30), *((f"c{n}", 1) for n in range(1, 13)))
    assert mod.batches(files) == [
        {"files": [""], "checks": 1}, {"files": ["a"], "checks": 3}, {"files": ["b"], "checks": 30},
        {"files": [f"c{n}" for n in range(1, 11)], "checks": 10}, {"files": ["c11", "c12"], "checks": 2}]
    # A batch takes checks up to 25 and no more; 25 checks alone is no oversized entry.
    assert mod.batches(_groups(("a", 20), ("b", 5), ("c", 1), ("d", 25), ("e", 26))) == [
        {"files": ["a", "b"], "checks": 25}, {"files": ["c"], "checks": 1}, {"files": ["d"], "checks": 25},
        {"files": ["e"], "checks": 26}]
    assert mod.batches([]) == []


def _many_files(tmp_path: Path, count: int) -> tuple[str, str]:
    """An inventory and a surface of `count` one-check files, `src/f01.ts` and on."""
    names = [f"f{n:02d}" for n in range(1, count + 1)]
    inventory = {"exports": [{"name": n, "kind": "function", "params": "x: number", "return_type": "number",
                              "description": "Runs."} for n in names], "cross_check_mismatches": []}
    surface = {"exports": [{"name": n, "kind": "function", "file": f"src/{n}.ts", "line": 1,
                            "signatureLine": f"export function {n}(x: number): number {{", "origin": "extraction"}
                           for n in names], "sets": {"all": names}}
    return _write(tmp_path / "inventory.json", inventory), _write(tmp_path / "surface.json", surface)


def test_a_plan_of_forty_files_sends_four_judges_whose_arrays_score_as_one(tmp_path):
    """#1188: forty one-check files make four batches, the summary names their number, and `score` reads the four
    `signatures-<n>.txt` arrays, one object per file, as it read forty single results. Without a surface the plan
    has no batch."""
    inventory, surface = _many_files(tmp_path, 40)
    out_path = tmp_path / "signature-plan.json"
    proc = _run("plan", "--inventory", inventory, "--surface", surface, "--output", str(out_path))
    assert proc.returncode == 0, proc.stderr
    plan = json.loads(out_path.read_text(encoding="utf-8"))
    assert [batch["files"] for batch in plan["batches"]] == [
        [group["file"] for group in plan["files"][i:i + 10]] for i in range(0, 40, 10)]
    assert json.loads(proc.stdout) == {"compared": 40, "files": 40, "checks": 40, "batches": 4, "documented": 40,
                                       "output": str(out_path), "judgeFiles": [
                                           str(out_path.parent / f"judge-{n}.json") for n in range(1, 5)],
                                       "warnings": []}
    results = []
    for n, batch in enumerate(plan["batches"], 1):
        objects = [{"file": file, "signature_mismatches": []} for file in batch["files"]]
        if n == 2:
            objects[3]["signature_mismatches"] = [{
                "name": "f14", "line": 1, "source_sig": "(x: number) => number", "documented_sig": "(x: string) => number",
                "issue": "parameter type"}]
        results += ["--results", _write(tmp_path / f"signatures-{n}.txt", "```json\n" + json.dumps(objects) + "\n```\n")]
    proc = _run("score", "--inventory", inventory, "--surface", surface, "--plan", str(out_path), *results)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads(proc.stdout)
    assert (out["matchingSignatures"], out["totalDocumented"]) == (39, 40)
    assert [(m["name"], m["file"], m["severity"]) for m in out["mismatches"]] == [("f14", "src/f14.ts", "Critical")]
    assert json.loads(_run("plan", "--inventory", inventory).stdout)["batches"] == []


def test_a_batch_result_that_breaks_the_schema_names_its_object(tmp_path):
    """A two-object `--results` file scores as two results; a breach in its second object is named `[1]`, so the
    judge of that batch is re-dispatched with it."""
    inventory, surface = _files(tmp_path)
    pair = [{"file": "src/helper.ts", "signature_mismatches": [MISMATCH]},
            {"file": "src/index.ts", "signature_mismatches": []}]
    proc = _run("score", "--inventory", inventory, "--surface", surface,
                "--results", _write(tmp_path / "signatures-1.txt", pair))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads(proc.stdout)
    assert (out["matchingSignatures"], out["totalDocumented"], out["comparedNames"]) == (1, 2, ["fetchData", "helper"])
    pair[1]["signature_mismatches"] = "none"
    proc = _run("score", "--inventory", inventory, "--surface", surface,
                "--results", _write(tmp_path / "signatures-2.txt", pair))
    assert proc.returncode == 2
    violations = json.loads(proc.stdout)["violations"]
    assert violations and all(v.startswith("signatures-2.txt[1]") for v in violations), violations


def test_a_batch_whose_response_leaves_out_a_file_is_refused(tmp_path):
    """#1188 review: a judge takes a batch of files, so its array can leave one out, and that file's checks would
    count as matching (12 of 12, Signature Accuracy 100, with batch 1 holding 5 of its 10 objects or none). With
    --plan, `score` exits 2 as for a schema breach, writes no file, and names each left-out file with its batch,
    `batches[1]` as coverage-check §2 numbers `signatures-1.txt`, so that batch's judge is re-dispatched. The
    fallback scan's plan, made without --surface, has no files[] entry, so it checks none: `surface --batches`
    checks that scan's batches instead."""
    inventory, surface = _many_files(tmp_path, 12)
    plan_path = tmp_path / "signature-plan.json"
    assert _run("plan", "--inventory", inventory, "--surface", surface, "--output", str(plan_path)).returncode == 0
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    first, second = (batch["files"] for batch in plan["batches"])
    assert (len(first), len(second)) == (10, 2)
    output, gaps = tmp_path / "signatures.json", tmp_path / "signature-gaps.json"
    results = ["--results", str(tmp_path / "signatures-1.txt"), "--results", str(tmp_path / "signatures-2.txt")]
    _write(tmp_path / "signatures-2.txt", [{"file": file, "signature_mismatches": []} for file in second])
    for kept in (5, 0):  # 5 of batch 1's 10 objects, then an empty array
        _write(tmp_path / "signatures-1.txt", [{"file": file, "signature_mismatches": []} for file in first[:kept]])
        _write(output, {"stale": True})
        proc = _run("score", "--inventory", inventory, "--surface", surface, "--plan", str(plan_path), *results,
                    "--output", str(output), "--gaps-output", str(gaps))
        assert proc.returncode == 2, proc.stdout + proc.stderr
        assert json.loads(proc.stdout) == {"valid": False, "violations": [
            f"batches[1] ({results[1]}): no result object names `{file}`, a file the batch gave its judge"
            for file in first[kept:]]}
        assert not output.exists() and not gaps.exists()
        # Without --plan nothing says which files were given, so nothing is checked.
        assert _run("score", "--inventory", inventory, "--surface", surface, *results).returncode == 0
    # The judge re-dispatched returns every file of its batch: scored, and a path written `./src/...` names its file.
    _write(tmp_path / "signatures-1.txt", [{"file": "./" + file, "signature_mismatches": []} for file in first])
    proc = _run("score", "--inventory", inventory, "--surface", surface, "--plan", str(plan_path), *results)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads(proc.stdout)
    assert (out["matchingSignatures"], out["totalDocumented"]) == (12, 12)
    fallback = tmp_path / "fallback" / "signature-plan.json"  # a plan removes the answers beside it
    fallback.parent.mkdir()
    assert _run("plan", "--inventory", inventory, "--output", str(fallback)).returncode == 0
    assert json.loads(fallback.read_text(encoding="utf-8"))["batches"] == []
    _write(tmp_path / "signatures-1.txt", [])
    proc = _run("score", "--inventory", inventory, "--surface", surface, "--plan", str(fallback), *results)
    assert proc.returncode == 0, proc.stdout + proc.stderr


def _twelve(tmp_path: Path) -> tuple[list[str], Path, list[str], list[str]]:
    """Twelve one-check files planned in two batches: (the inventory and surface arguments, the plan, batch 1's
    files, batch 2's files)."""
    inventory, surface = _many_files(tmp_path, 12)
    plan = tmp_path / "signature-plan.json"
    assert _run("plan", "--inventory", inventory, "--surface", surface, "--output", str(plan)).returncode == 0
    first, second = (batch["files"] for batch in json.loads(plan.read_text(encoding="utf-8"))["batches"])
    return ["--inventory", inventory, "--surface", surface, "--plan", str(plan)], plan, first, second


def _objects(files: list[str]) -> list[dict]:
    """A judge's response naming each of `files`, with no mismatch."""
    return [{"file": file, "signature_mismatches": []} for file in files]


def test_each_batch_s_response_answers_for_its_own_files_alone(tmp_path):
    """#1188 review loop 2: the nth --results file is batch n's response, so another batch's response never names a
    file for it. Batch 1's array naming batch 2's files beside a batch 2 `[]` is refused for batch 2, naming
    `batches[2]`, the path given at its position and each file, with no file written; the same objects saved
    batch by batch score."""
    args, _, first, second = _twelve(tmp_path)
    one, two = _write(tmp_path / "signatures-1.txt", _objects(first + second)), _write(
        tmp_path / "signatures-2.txt", [])
    output = tmp_path / "signatures.json"
    _write(output, {"stale": True})
    proc = _run("score", *args, "--results", one, "--results", two, "--output", str(output))
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert json.loads(proc.stdout) == {"valid": False, "violations": [
        f"batches[2] ({two}): no result object names `{file}`, a file the batch gave its judge" for file in second]}
    assert not output.exists()
    _write(tmp_path / "signatures-1.txt", _objects(first))
    _write(tmp_path / "signatures-2.txt", _objects(second))
    proc = _run("score", *args, "--results", one, "--results", two)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert (json.loads(proc.stdout)["matchingSignatures"], json.loads(proc.stdout)["totalDocumented"]) == (12, 12)


def _batch_files(folder: Path) -> list[list[dict]]:
    """The `judge-<n>.json` files beside a plan, in batch order, each as the JSON list it holds."""
    names = sorted((f for f in folder.iterdir() if mod.JUDGE_FILE.fullmatch(f.name) and f.is_file()),
                   key=lambda f: int(mod.JUDGE_FILE.fullmatch(f.name).group(1)))
    assert [f.name for f in names] == [f"judge-{n}.json" for n in range(1, len(names) + 1)]
    return [json.loads(f.read_text(encoding="utf-8")) for f in names]


def test_each_judge_reads_its_batch_from_a_file_of_its_own(tmp_path):
    """Pull request 3 of the faster Test Skill: `plan --output` writes `judge-<n>.json` beside the plan for each
    batch, numbered as coverage-check.md numbers `signatures-<n>.txt`: that batch's `files[]` entries, unchanged.
    Together they hold each planned check once and nothing else; the entry "" has a file of its own. The plan file
    and its batches are as before, and nothing else is written."""
    inventory, surface = _many_files(tmp_path / "forty", 40)
    run = tmp_path / "forty" / "run"
    proc = _run("plan", "--inventory", inventory, "--surface", surface, "--output", str(run / "signature-plan.json"))
    assert proc.returncode == 0, proc.stderr
    planned = json.loads((run / "signature-plan.json").read_text(encoding="utf-8"))
    assert planned == json.loads(_run("plan", "--inventory", inventory, "--surface", surface).stdout)
    assert sorted(f.name for f in run.iterdir()) == sorted(["signature-plan.json", *(f"judge-{n}.json" for n in
                                                                                    range(1, 5))])
    files = _batch_files(run)
    assert [[entry["file"] for entry in batch] for batch in files] == [b["files"] for b in planned["batches"]]
    assert [entry for batch in files for entry in batch] == planned["files"]
    checks = [(entry["file"], check["name"]) for batch in files for entry in batch for check in entry["checks"]]
    assert len(checks) == len(set(checks)) == json.loads(proc.stdout)["checks"] == 40
    assert json.loads(proc.stdout)["judgeFiles"] == [str(run / f"judge-{n}.json") for n in range(1, 5)]
    # The entry "" (a check whose record names no file) alone in batch 1, as `batches` has it.
    compose = {"name": "composeStory", "kind": "function", "params": "story: Story", "return_type": "Story",
               "at": "SKILL.md:5"}
    _write(tmp_path / "skill" / "SKILL.md",
           f"# Demo\n\n`createTest(story, annotations?)` builds a test [AST:{PORTABLE}:L319].\n\n"
           f"`composeStory(story)` composes one [AST:{PORTABLE}:L100].\n")
    inventory = _write(tmp_path / "inventory.json", {"exports": [CREATE_TEST, compose], "cross_check_mismatches": []})
    surface = _write(tmp_path / "surface.json", {
        **FILELESS, "exports": [*FILELESS["exports"], {
            "name": "composeStory", "kind": "function", "file": PORTABLE, "line": 100,
            "signatureLine": "export function composeStory(", "origin": "extraction"}],
        "sets": {"all": ["composeStory", "createTest"]}})
    plan = tmp_path / "run" / "signature-plan.json"
    proc = _run("plan", "--inventory", inventory, "--surface", surface, "--skill-dir", str(tmp_path / "skill"),
                "--output", str(plan))
    assert proc.returncode == 0, proc.stderr
    planned = json.loads(plan.read_text(encoding="utf-8"))
    assert [b["files"] for b in planned["batches"]] == [[""], [PORTABLE]]
    assert _batch_files(plan.parent) == [[planned["files"][0]], [planned["files"][1]]]
    assert planned["files"][0]["file"] == "" and planned["files"][0]["checks"][0]["name"] == "createTest"


def test_a_rerun_removes_the_batch_files_a_smaller_plan_no_longer_has(tmp_path):
    """A plan of four batches, then one of one in the same folder: `judge-2.json` to `judge-4.json` go, and so does
    a `judge-7.json` an older plan left, while every other name stays: other numbers' spellings, other extensions,
    another case, a folder of that name and a file of no batch name. A batch file elsewhere is not touched."""
    inventory, surface = _many_files(tmp_path / "forty", 40)
    run = tmp_path / "run"
    keep = ["judge-05.json", "judge-0.json", "judge-5.json.bak", "judge-5.txt", "Judge-6.json", "judge-x.json",
            "notes.txt", "judge-3.json.tmp"]
    for name in [*keep, "judge-7.json"]:
        _write(run / name, "[]")
    (run / "judge-9.json").mkdir()
    (run / "judge-10.json").mkdir()  # sorts before every stale name: the scan goes on past a name it skips
    _write(tmp_path / "judge-3.json", "elsewhere")
    assert _run("plan", "--inventory", inventory, "--surface", surface,
                "--output", str(run / "signature-plan.json")).returncode == 0
    assert len(_batch_files(run)) == 4 and not (run / "judge-7.json").exists()
    inventory, surface = _many_files(tmp_path / "five", 5)
    proc = _run("plan", "--inventory", inventory, "--surface", surface, "--output", str(run / "signature-plan.json"))
    assert proc.returncode == 0, proc.stderr
    planned = json.loads((run / "signature-plan.json").read_text(encoding="utf-8"))
    assert _batch_files(run) == [planned["files"]]
    assert sorted(f.name for f in run.iterdir()) == sorted([*keep, "judge-1.json", "judge-9.json", "judge-10.json",
                                                            "signature-plan.json"])
    assert all((run / name).read_text(encoding="utf-8") == "[]" for name in keep)
    assert (tmp_path / "judge-3.json").read_text(encoding="utf-8") == "elsewhere"
    assert json.loads(proc.stdout)["warnings"] == []
    # A plan with no batch (the fallback scan's) removes them all.
    proc = _run("plan", "--inventory", inventory, "--output", str(run / "signature-plan.json"))
    assert proc.returncode == 0, proc.stderr
    assert (json.loads(proc.stdout)["judgeFiles"], _batch_files(run)) == ([], [])



def test_a_stale_link_plan_cannot_follow_is_removed_and_the_plan_stands(tmp_path):
    """No stat error of the stale scan ends plan: a stale `judge-<n>.json` link into a folder plan may not search,
    or to a name too long to look up (Python 3.11 to 3.13 raise either error from is_dir), is removed like any stale
    link, and its target is untouched."""
    if os.name == "nt":
        pytest.skip("no search permission to take away, and no link without a privilege, on Windows")
    inventory, surface = _many_files(tmp_path / "five", 5)
    run, locked = tmp_path / "run", tmp_path / "locked"
    _write(locked / "x.json", "keep")
    run.mkdir()
    (run / "judge-9.json").symlink_to(locked / "x.json")
    (run / "judge-8.json").symlink_to("x" * 300)
    locked.chmod(0o600)
    try:
        try:
            (run / "judge-9.json").stat()
        except PermissionError:
            pass
        else:
            pytest.skip("this user may search any folder")
        proc = _run("plan", "--inventory", inventory, "--surface", surface,
                    "--output", str(run / "signature-plan.json"))
    finally:
        locked.chmod(0o700)
    assert proc.returncode == 0, proc.stderr
    summary = json.loads(proc.stdout)
    assert (summary["judgeFiles"], summary["warnings"]) == ([str(run / "judge-1.json")], [])
    assert not (run / "judge-9.json").is_symlink() and not (run / "judge-8.json").is_symlink()
    assert (locked / "x.json").read_text(encoding="utf-8") == "keep"


def test_an_answer_to_an_earlier_plan_never_stands_for_this_one(tmp_path):
    """#1451 review: a run resumed after a closed session reads its inventory again and plans again in the same
    folder. The answer the first session's judge left there scored the second plan at 100 when the second judge wrote
    nothing: `plan` removes it, so the file is absent until this plan's judge, or the step, writes it."""
    first = {"name": "inc", "kind": "function", "params": "v: string", "return_type": "string", "at": "SKILL.md:3"}
    second = {"name": "parse", "kind": "function", "at": "SKILL.md:5"}
    surface = _write(tmp_path / "surface.json", {
        "exports": [{"name": "inc", "kind": "function", "file": "src/a.ts", "line": 1,
                     "signatureLine": "export function inc(v: string): string {", "origin": "extraction"},
                    {"name": "parse", "kind": "function", "file": "src/a.ts", "line": 5,
                     "signatureLine": "export function parse(text: string, strict: boolean): string {",
                     "origin": "extraction"}], "sets": {"all": ["inc", "parse"]}, "denominator": {}})
    before = _write(tmp_path / "before.json", {"exports": [first, second], "cross_check_mismatches": []})
    after = _write(tmp_path / "after.json", {"cross_check_mismatches": [], "exports": [
        first, {**second, "params": "text: string", "return_type": "string"}]})
    plan, answer = tmp_path / "run" / "signature-plan.json", tmp_path / "run" / "signatures-1.txt"

    def score(inventory: str) -> subprocess.CompletedProcess:
        return _run("score", "--inventory", inventory, "--surface", surface, "--surface-set", "all", "--plan",
                    str(plan), "--results", str(answer))

    assert _run("plan", "--inventory", before, "--surface", surface, "--output", str(plan)).returncode == 0
    clean = [{"file": "src/a.ts", "signature_mismatches": [], "undecided": [], "unrecorded": []}]
    _write(answer, clean)
    assert score(before).returncode == 0
    proc = _run("plan", "--inventory", after, "--surface", surface, "--output", str(plan))
    assert (proc.returncode, json.loads(proc.stdout)["warnings"], answer.exists()) == (0, [], False)
    assert score(after).returncode == 1
    # The second judge's sentence is then saved, as it is when no session closed, and refused: the judge runs again.
    _write(answer, "I could not finish.")
    assert score(after).returncode == 2
    _write(answer, clean)
    assert json.loads(score(after).stdout)["matchingSignatures"] == 2


def test_plan_removes_every_old_answer_and_nothing_else(tmp_path):
    """Each `signatures-<n>.txt` in the plan's folder, of a batch it has or not, and no other name. A link of such a
    name is removed and what it names stays; a folder stays, a warning when this plan has a batch of that number,
    since the answer of its judge cannot go there."""
    inventory, surface = _many_files(tmp_path / "forty", 40)
    run = tmp_path / "run"
    keep = ["signatures-05.txt", "signatures-0.txt", "signatures-1.txt.bak", "signatures-1.json", "Signatures-6.txt",
            "signatures-x.txt", "signatures.json", "per-file-1.txt", "my-signatures-1.txt"]
    for name in [*keep, "signatures-1.txt", "signatures-4.txt", "signatures-7.txt"]:
        _write(run / name, "[]")
    _write(tmp_path / "signatures-1.txt", "elsewhere")
    _write(tmp_path / "outside" / "own.txt", "keep")
    links = []
    for name in ("signatures-2.txt", "signatures-9.txt"):
        try:
            (run / name).symlink_to(tmp_path / "outside" / "own.txt")
        except OSError:
            continue  # Windows, with no right to make links
        links.append(name)
    for name in ("signatures-3.txt", "signatures-8.txt"):
        _write(run / name / "note.txt", "keep")
    proc = _run("plan", "--inventory", inventory, "--surface", surface, "--output", str(run / "signature-plan.json"))
    assert proc.returncode == 0, proc.stderr
    summary = json.loads(proc.stdout)
    assert summary["judgeFiles"] == [str(run / f"judge-{n}.json") for n in range(1, 5)]
    assert summary["warnings"] == [
        f"{run / 'signatures-3.txt'}: not removed (it is a folder): it is no answer to this plan, so batch 3's judge "
        "returns its array, to be saved over it"]
    assert sorted(f.name for f in run.iterdir()) == sorted([
        *keep, "signatures-3.txt", "signatures-8.txt", "signature-plan.json", *(f"judge-{n}.json" for n in range(1, 5))])
    assert not any((run / name).is_symlink() for name in links)
    for kept in (tmp_path / "outside" / "own.txt", run / "signatures-3.txt" / "note.txt",
                 run / "signatures-8.txt" / "note.txt"):
        assert kept.read_text(encoding="utf-8") == "keep"
    assert (tmp_path / "signatures-1.txt").read_text(encoding="utf-8") == "elsewhere"
    # Without --output there is no folder of the plan's, and nothing is removed.
    _write(run / "signatures-1.txt", "[]")
    assert _run("plan", "--inventory", inventory, "--surface", surface, cwd=run).returncode == 0
    assert (run / "signatures-1.txt").is_file()
    # The help says what goes.
    assert ("It removes each `judge-<n>.json` there whose <n> the plan no longer has, and every `signatures-<n>.txt`, "
            "a judge's answer to an earlier plan, and no other file: a link of such a name is removed and never "
            "followed, a folder is left.") in " ".join(mod.__doc__.split())


def test_an_old_answer_that_cannot_be_removed_is_a_warning_and_the_plan_stands(tmp_path, monkeypatch):
    """Policy D1: no new halt. The plan and its batch files are written, and the warning says what the step does: that
    batch's judge returns its array, which is saved over the old answer, as every judge's was before batch files. The
    plan itself is never removed, whatever its name."""
    run = tmp_path / "run"
    for n in (1, 2, 5):
        _write(run / f"signatures-{n}.txt", "[]")
    real = Path.unlink

    def refuse(self, missing_ok=False):
        if self.name in ("signatures-1.txt", "signatures-5.txt"):
            raise PermissionError("held open")
        return real(self, missing_ok=missing_ok)

    monkeypatch.setattr(mod.Path, "unlink", refuse)
    paths, warnings = mod.write_judge_files(str(run / "signature-plan.json"), {
        "files": [{"file": "a.ts", "checks": []}, {"file": "b.ts", "checks": []}],
        "batches": [{"files": ["a.ts"], "checks": 0}, {"files": ["b.ts"], "checks": 0}]})
    assert paths == [str(run / "judge-1.json"), str(run / "judge-2.json")]
    assert warnings == [
        f"{run / 'signatures-1.txt'}: not removed (held open): it is no answer to this plan, so batch 1's judge returns "
        "its array, to be saved over it",
        f"{run / 'signatures-5.txt'}: not removed (held open): no batch of this plan has that number"]
    assert sorted(f.name for f in run.iterdir()) == ["judge-1.json", "judge-2.json", "signatures-1.txt",
                                                     "signatures-5.txt"]
    # In a folder that cannot be listed, this plan's own numbers still go: they are known by name.
    monkeypatch.setattr(mod.Path, "unlink", real)

    def unlisted(self):
        raise PermissionError("not listed")

    monkeypatch.setattr(mod.Path, "iterdir", unlisted)
    _paths, warnings = mod.write_judge_files(str(run / "signature-plan.json"), {
        "files": [{"file": "a.ts", "checks": []}], "batches": [{"files": ["a.ts"], "checks": 0}]})
    assert warnings == [f"{run}: not read (not listed): a file of an earlier plan's batch may be left"]
    assert not (run / "signatures-1.txt").exists()
    monkeypatch.undo()
    inventory, surface = _many_files(tmp_path / "five", 5)
    out = tmp_path / "own" / "signatures-1.txt"
    proc = _run("plan", "--inventory", inventory, "--surface", surface, "--output", str(out))
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)["warnings"] == [
        f"{out}: not removed (it is the --output file): it is no answer to this plan, so batch 1's judge returns its "
        "array, to be saved over it"]
    assert "batches" in json.loads(out.read_text(encoding="utf-8"))


def test_a_batch_file_that_cannot_be_written_is_a_warning_and_the_plan_stands(tmp_path, monkeypatch):
    """Nothing that finished before halts now: a batch file plan cannot write is null in `judgeFiles` with a
    warning, the plan exits 0, and the step gives that judge its entries in its prompt. A file of that name an
    earlier plan left is removed, so it never stands for this batch; and a batch file is never the plan itself."""
    inventory, surface = _many_files(tmp_path / "forty", 40)
    run = tmp_path / "run"
    (run / "judge-2.json").mkdir(parents=True)  # no file can be written there
    proc = _run("plan", "--inventory", inventory, "--surface", surface, "--output", str(run / "signature-plan.json"))
    assert proc.returncode == 0, proc.stderr
    summary = json.loads(proc.stdout)
    assert summary["judgeFiles"] == [str(run / "judge-1.json"), None, str(run / "judge-3.json"),
                                     str(run / "judge-4.json")]
    [warning] = summary["warnings"]
    assert warning.startswith(f"{run / 'judge-2.json'}: not written (") and warning.endswith(
        "): batch 2's judge is given its entries in its prompt")
    planned = json.loads((run / "signature-plan.json").read_text(encoding="utf-8"))
    assert len(planned["batches"]) == 4 and (run / "judge-2.json").is_dir()
    # The plan's own path is never a batch file's.
    out = tmp_path / "own" / "judge-1.json"
    inventory, surface = _many_files(tmp_path / "five", 5)
    proc = _run("plan", "--inventory", inventory, "--surface", surface, "--output", str(out))
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)["judgeFiles"] == [None]
    assert json.loads(proc.stdout)["warnings"] == [
        f"{out}: not written (it is the --output file): batch 1's judge is given its entries in its prompt"]
    assert "batches" in json.loads(out.read_text(encoding="utf-8"))
    # Nor is it a stale batch file: a plan named `judge-3.json` with one batch stays.
    out = tmp_path / "own3" / "judge-3.json"
    proc = _run("plan", "--inventory", inventory, "--surface", surface, "--output", str(out))
    assert proc.returncode == 0, proc.stderr
    assert (json.loads(proc.stdout)["warnings"], "batches" in json.loads(out.read_text(encoding="utf-8"))) == ([], True)
    assert (out.parent / "judge-1.json").is_file()
    # A write that fails removes the stale file of that number, and its temporary file.
    folder = tmp_path / "stale"
    _write(folder / "judge-1.json", "[\"an older plan\"]")
    real = os.replace

    sources = []

    def refuse(source, target):
        sources.append(Path(source))
        if Path(target).name == "judge-1.json":
            raise OSError("disk full")
        return real(source, target)

    monkeypatch.setattr(mod.os, "replace", refuse)
    paths, warnings = mod.write_judge_files(str(folder / "signature-plan.json"), {
        "files": [{"file": "a.ts", "checks": []}, {"file": "b.ts", "checks": []}],
        "batches": [{"files": ["a.ts"], "checks": 0}, {"files": ["b.ts"], "checks": 0}]})
    assert paths == [None, str(folder / "judge-2.json")]
    assert warnings == [(f"{folder / 'judge-1.json'}: not written (disk full): batch 1's judge is given its entries "
                         "in its prompt")]
    assert sorted(f.name for f in folder.iterdir()) == ["judge-2.json"]
    # The temporary name itself is no batch file's, so no later plan takes one a crash left for a stale file.
    assert len(sources) == 2 and all(f.parent == folder and not mod.JUDGE_FILE.fullmatch(f.name) for f in sources)



def test_a_batch_file_replaces_whatever_had_its_name_and_never_the_plan(tmp_path):
    """A batch file is written to a temporary name and moved onto its name: a hard link to a file elsewhere, a FIFO
    and a read-only stale file of that name are replaced, never written through or waited on, and a temporary name
    a crash left is no batch file. Windows refuses to replace a read-only file: a warning there, and the file is left
    as it was. The plan is known by its identity, whatever path names it: a hard link to it, a
    relative --output and one through a linked folder all leave it whole, with a warning."""
    inventory, surface = _many_files(tmp_path / "forty", 40)
    run, outside = tmp_path / "run", tmp_path / "outside"
    _write(outside / "keep.json", "keep")
    run.mkdir()
    os.link(outside / "keep.json", run / "judge-1.json")
    _write(run / "judge-3.json", "[\"an older plan\"]")
    (run / "judge-3.json").chmod(0o444)
    _write(run / ".judge-2.json.1.00ff00ff.tmp", "left by a crash")
    fifo = hasattr(os, "mkfifo")
    if fifo:
        os.mkfifo(run / "judge-2.json")
    proc = _run("plan", "--inventory", inventory, "--surface", surface, "--output", str(run / "signature-plan.json"),
                timeout=60)
    assert proc.returncode == 0, proc.stderr
    planned = json.loads((run / "signature-plan.json").read_text(encoding="utf-8"))
    summary = json.loads(proc.stdout)
    written = {n: planned["files"][10 * (n - 1):10 * n] for n in range(1, 5)}
    if os.name == "nt":
        [warning] = summary["warnings"]
        assert warning.startswith(f"{run / 'judge-3.json'}: not written (")
        written[3] = ["an older plan"]
    else:
        assert summary["warnings"] == []
    assert summary["judgeFiles"] == [None if os.name == "nt" and n == 3 else str(run / f"judge-{n}.json")
                                     for n in written]
    assert {n: json.loads((run / f"judge-{n}.json").read_text(encoding="utf-8")) for n in written} == written
    (run / "judge-3.json").chmod(0o644)  # the runs below write it on every system
    assert (outside / "keep.json").read_text(encoding="utf-8") == "keep"
    assert (run / ".judge-2.json.1.00ff00ff.tmp").read_text(encoding="utf-8") == "left by a crash"
    assert sorted(f.name for f in run.iterdir() if f.suffix == ".tmp") == [".judge-2.json.1.00ff00ff.tmp"]
    assert str(run / ".judge-2.json.1.00ff00ff.tmp") not in summary["judgeFiles"]
    # The plan, hard-linked as judge-1.json, reached by a relative path, or through a linked folder.
    linked = tmp_path / "linked"
    try:
        linked.symlink_to(run, target_is_directory=True)
    except OSError:
        linked = None
    shapes = [(tmp_path / "hard", "signature-plan.json", None), (run, "judge-1.json", run)]
    if linked:
        shapes.append((run, str(linked / "judge-1.json"), None))
    for folder, output, cwd in shapes:
        folder.mkdir(exist_ok=True)
        for name in ("judge-1.json", "signature-plan.json"):
            (folder / name).unlink(missing_ok=True)
        if output == "signature-plan.json":
            _write(folder / output, "{}")
            os.link(folder / output, folder / "judge-1.json")
            output = str(folder / output)
        proc = _run("plan", "--inventory", inventory, "--surface", surface, "--output", output, cwd=cwd, timeout=60)
        assert proc.returncode == 0, proc.stderr
        summary = json.loads(proc.stdout)
        assert summary["judgeFiles"][0] is None, output
        assert summary["warnings"] == [f"{Path(output).parent / 'judge-1.json'}: not written (it is the --output "
                                       "file): batch 1's judge is given its entries in its prompt"]
        assert "batches" in json.loads((folder / "judge-1.json").read_text(encoding="utf-8"))


def test_a_batch_file_goes_beside_the_output_path_as_given(tmp_path, monkeypatch):
    """The batch files go in the folder of --output as given and `judgeFiles` names them that way: a relative path
    stays relative and a linked run folder stays linked. An --output that is itself a link into another folder
    leaves that folder's `judge-<n>.json` alone, and a judge file linked to the plan is kept, with a warning. Where
    the file system gives no inode, the plan is still known by its resolved path."""
    inventory, surface = _many_files(tmp_path / "forty", 40)
    names = [f"judge-{n}.json" for n in range(1, 5)]
    run = tmp_path / "run"
    proc = _run("plan", "--inventory", inventory, "--surface", surface,
                "--output", str(Path("run") / "signature-plan.json"), cwd=tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)["judgeFiles"] == [str(Path("run") / name) for name in names]
    linked, elsewhere = tmp_path / "linked", tmp_path / "elsewhere"
    try:
        linked.symlink_to(run, target_is_directory=True)
        (tmp_path / "probe").symlink_to(inventory)
    except OSError:
        pytest.skip("no symlinks here")
    proc = _run("plan", "--inventory", inventory, "--surface", surface, "--output", str(linked / "signature-plan.json"))
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)["judgeFiles"] == [str(linked / name) for name in names]
    # --output a link into another folder, which holds a batch file of no batch of this plan.
    other = tmp_path / "other"
    other.mkdir()
    _write(elsewhere / "judge-5.json", "theirs")
    (other / "signature-plan.json").symlink_to(elsewhere / "judge-1.json")
    proc = _run("plan", "--inventory", inventory, "--surface", surface, "--output", str(other / "signature-plan.json"))
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)["judgeFiles"] == [str(other / name) for name in names]
    assert sorted(f.name for f in elsewhere.iterdir()) == ["judge-1.json", "judge-5.json"]
    assert (elsewhere / "judge-5.json").read_text(encoding="utf-8") == "theirs"
    assert "batches" in json.loads((elsewhere / "judge-1.json").read_text(encoding="utf-8"))
    # A judge file that links to the plan is kept: the plan is never replaced.
    (run / "judge-1.json").unlink()
    (run / "judge-1.json").symlink_to(run / "signature-plan.json")
    proc = _run("plan", "--inventory", inventory, "--surface", surface, "--output", str(run / "signature-plan.json"))
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)["judgeFiles"][0] is None
    assert (run / "judge-1.json").is_symlink() and "batches" in json.loads(
        (run / "signature-plan.json").read_text(encoding="utf-8"))
    # No inode: the plan named judge-1.json and given by a relative path is still the plan.
    monkeypatch.setattr(mod, "_identity", lambda path: None)
    monkeypatch.chdir(run)
    (run / "judge-1.json").unlink()
    _write(run / "judge-1.json", "{\"batches\": []}")
    paths, warnings = mod.write_judge_files("judge-1.json", {
        "files": [{"file": "a.ts", "checks": []}], "batches": [{"files": ["a.ts"], "checks": 0}]})
    assert (paths, warnings) == ([None], ["judge-1.json: not written (it is the --output file): batch 1's judge is "
                                          "given its entries in its prompt"])
    assert (run / "judge-1.json").read_text(encoding="utf-8") == "{\"batches\": []}"

def test_a_batch_file_is_written_in_the_folder_never_through_a_link(tmp_path):
    """A `judge-<n>.json` that is a link is replaced by the batch file: the file it pointed at keeps its bytes."""
    inventory, surface = _many_files(tmp_path / "five", 5)
    run = tmp_path / "run"
    run.mkdir()
    outside = tmp_path / "outside.json"
    outside.write_text("keep", encoding="utf-8")
    try:
        (run / "judge-1.json").symlink_to(outside)
    except OSError:
        pytest.skip("this host makes no symbolic link")
    proc = _run("plan", "--inventory", inventory, "--surface", surface, "--output", str(run / "signature-plan.json"))
    assert proc.returncode == 0, proc.stderr
    assert outside.read_text(encoding="utf-8") == "keep"
    assert not (run / "judge-1.json").is_symlink() and len(_batch_files(run)) == 1
    # A link loop of that name (Python 3.11 cannot resolve one) is replaced too, and a link to a folder named as a
    # stale batch file is a link, so it goes, while the folder stays.
    (run / "judge-1.json").unlink()
    (run / "judge-1.json").symlink_to(run / "judge-1.json")
    folder = tmp_path / "folder"
    folder.mkdir()
    linked = os.name != "nt"  # a link to a folder needs rmdir on Windows; the rule is the same
    if linked:
        (run / "judge-9.json").symlink_to(folder, target_is_directory=True)
    proc = _run("plan", "--inventory", inventory, "--surface", surface, "--output", str(run / "signature-plan.json"))
    assert proc.returncode == 0, proc.stderr
    assert (json.loads(proc.stdout)["warnings"], len(_batch_files(run))) == ([], 1)
    assert not (run / "judge-1.json").is_symlink() and folder.is_dir()
    assert not (run / "judge-9.json").is_symlink() and not (run / "judge-9.json").exists()


def test_a_batch_file_holds_its_entries_as_indented_utf_8_json(tmp_path, monkeypatch):
    """The judge reads the file as text: two-space indented JSON, characters as they are (not escaped), one final
    newline. A folder plan cannot list, and a stale batch file it cannot remove, are warnings, never errors."""
    folder = tmp_path / "run"
    folder.mkdir()  # the plan, written first, made it
    paths, warnings = mod.write_judge_files(str(folder / "signature-plan.json"), {
        "files": [{"file": "src/caf\u00e9.ts", "checks": []}], "batches": [{"files": ["src/caf\u00e9.ts"], "checks": 0}]})
    assert (paths, warnings) == ([str(folder / "judge-1.json")], [])
    assert (folder / "judge-1.json").read_bytes() == '[\n  {\n    "file": "src/caf\u00e9.ts",\n    "checks": []\n  }\n]\n'.encode()
    _write(folder / "judge-7.json", "[]")
    real = Path.unlink

    def refuse(self, missing_ok=False):
        if self.name == "judge-7.json":
            raise OSError("busy")
        return real(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", refuse)
    assert mod.write_judge_files(str(folder / "signature-plan.json"), {"files": [], "batches": []}) == (
        [], [f"{folder / 'judge-7.json'}: not removed (busy): no batch of this plan has that number"])
    monkeypatch.setattr(Path, "iterdir", lambda self: (_ for _ in ()).throw(OSError("gone")))
    assert mod.write_judge_files(str(folder / "signature-plan.json"), {"files": [], "batches": []}) == (
        [], [f"{folder}: not read (gone): a file of an earlier plan's batch may be left"])
    # A name that cannot be resolved (a link loop raises OSError on some systems, RuntimeError on Python 3.11) is not
    # the plan file.
    for error in (OSError("loop"), RuntimeError("loop")):
        monkeypatch.setattr(Path, "resolve", lambda self, strict=False, error=error: (_ for _ in ()).throw(error))
        assert mod._is_file(folder / "judge-1.json", folder / "judge-1.json") is False


def test_the_entry_with_no_file_is_answered_by_its_own_batch(tmp_path):
    """#1188 review loop 2, the #918 shape: `createTest`'s record has no file, so its check sits in the entry "",
    alone in batch 1, bound to portable-stories.ts, which `composeStory`'s entry, batch 2, also names. A batch 1 `[]`
    beside a batch 2 response naming that file is refused for batch 1, where its unjudged check scored as matching,
    naming `batches[1]`, `signatures-1.txt` and the bound file."""
    compose = {"name": "composeStory", "kind": "function", "params": "story: Story", "return_type": "Story",
               "at": "SKILL.md:5"}
    _write(tmp_path / "skill" / "SKILL.md",
           f"# Demo\n\n`createTest(story, annotations?)` builds a test [AST:{PORTABLE}:L319].\n\n"
           f"`composeStory(story)` composes one [AST:{PORTABLE}:L100].\n")
    inventory = _write(tmp_path / "inventory.json", {"exports": [CREATE_TEST, compose], "cross_check_mismatches": []})
    surface = _write(tmp_path / "surface.json", {
        **FILELESS, "exports": [*FILELESS["exports"], {
            "name": "composeStory", "kind": "function", "file": PORTABLE, "line": 100,
            "signatureLine": "export function composeStory(", "origin": "extraction"}],
        "sets": {"all": ["composeStory", "createTest"]}})
    plan = tmp_path / "signature-plan.json"
    proc = _run("plan", "--inventory", inventory, "--surface", surface, "--skill-dir", str(tmp_path / "skill"),
                "--output", str(plan))
    assert proc.returncode == 0, proc.stderr
    planned = json.loads(plan.read_text(encoding="utf-8"))
    assert planned["batches"] == [{"files": [""], "checks": 1}, {"files": [PORTABLE], "checks": 1}]
    assert planned["files"][0]["checks"][0]["bound"][0]["file"] == PORTABLE
    one = _write(tmp_path / "signatures-1.txt", [])
    two = _write(tmp_path / "signatures-2.txt", _objects([PORTABLE]))
    output, gaps = tmp_path / "signatures.json", tmp_path / "signature-gaps.json"
    proc = _run("score", "--inventory", inventory, "--surface", surface, "--plan", str(plan), "--results", one,
                "--results", two, "--output", str(output), "--gaps-output", str(gaps))
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert json.loads(proc.stdout)["violations"] == [
        f'batches[1] ({one}): no result object names `{PORTABLE}` (the files[] entry "", by its first check\'s '
        "first `bound` file), a file the batch gave its judge"]
    assert not output.exists() and not gaps.exists()
    _write(tmp_path / "signatures-1.txt", _objects([PORTABLE]))
    proc = _run("score", "--inventory", inventory, "--surface", surface, "--plan", str(plan), "--results", one,
                "--results", two)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert json.loads(proc.stdout)["comparedNames"] == ["composeStory", "createTest"]


def test_a_schema_breach_and_a_left_out_file_are_refused_in_one_run(tmp_path):
    """#1188 review loop 2: a response that breaks the schema gets its schema violations alone, and every other batch
    is still checked, so one exit 2 lists both and coverage-check §2 re-dispatches both judges once, where the
    left-out file waited for the rerun, which counts as the second failure."""
    args, _, first, second = _twelve(tmp_path)
    one = _write(tmp_path / "signatures-1.txt", [{"file": file} for file in first])
    two = _write(tmp_path / "signatures-2.txt", _objects(second[:1]))
    output = tmp_path / "signatures.json"
    proc = _run("score", *args, "--results", one, "--results", two, "--output", str(output))
    assert proc.returncode == 2, proc.stdout + proc.stderr
    violations = json.loads(proc.stdout)["violations"]
    assert [v for v in violations if v.startswith("signatures-1.txt[")] == [
        f"signatures-1.txt[{i}]: `signature_mismatches` must be present and a list (may be empty)" for i in range(10)]
    assert violations[10:] == [
        f"batches[2] ({two}): no result object names `{second[1]}`, a file the batch gave its judge"]
    assert not output.exists()


def test_a_batch_with_no_response_and_a_response_with_no_batch_are_refused(tmp_path):
    """#1188 review loop 2: one --results per batch, in batch order. A plan of two batches given one --results
    leaves out each of batch 2's files; a third --results has no batch and is named once."""
    args, _, first, second = _twelve(tmp_path)
    one = _write(tmp_path / "signatures-1.txt", _objects(first))
    output = tmp_path / "signatures.json"
    proc = _run("score", *args, "--results", one, "--output", str(output))
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert json.loads(proc.stdout)["violations"] == [
        f"batches[2] (no --results file at position 2): no result object names `{file}`, a file the batch gave its "
        "judge" for file in second]
    assert not output.exists()
    two = _write(tmp_path / "signatures-2.txt", _objects(second))
    three = _write(tmp_path / "signatures-3.txt", _objects(second))
    proc = _run("score", *args, "--results", one, "--results", two, "--results", three)
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert json.loads(proc.stdout)["violations"] == [
        f"{three}: --results file 3 has no batch (the plan lists 2): pass one --results per batch, in batch order"]
    assert _run("score", *args, "--results", one, "--results", two).returncode == 0


@pytest.mark.parametrize("batches", [None, "files", [{"files": "src/a.ts"}], [{"files": ["src/a.ts", 3]}]],
                         ids=["absent", "no-list", "files-no-list", "a-path-no-string"])
def test_a_plan_with_no_batch_list_is_an_input_error(tmp_path, batches):
    """#1188 review loop 2: `score` reads each batch from the plan's `batches[]`, so a plan without that list of
    file lists exits 1, as a plan without `files` does."""
    args, plan, first, second = _twelve(tmp_path)
    data = json.loads(plan.read_text(encoding="utf-8"))
    data.pop("batches")
    if batches is not None:
        data["batches"] = batches
    _write(plan, data)
    one = _write(tmp_path / "signatures-1.txt", _objects(first + second))
    proc = _run("score", *args, "--results", one)
    assert proc.returncode == 1 and proc.stdout == "", proc.stdout
    assert "`batches`" in proc.stderr and len(proc.stderr.splitlines()) == 1


# --------------------------------------------------------------------------
# score
# --------------------------------------------------------------------------


def test_scores_and_gap_records(tmp_path):
    inventory, surface = _files(tmp_path)
    results = _write(tmp_path / "signatures-1.txt",
                     "```json\n" + json.dumps({"file": "src/helper.ts", "signature_mismatches": [MISMATCH]}) + "\n```\n")
    clean = _write(tmp_path / "signatures-2.txt", json.dumps({"file": "src/index.ts", "signature_mismatches": []}))
    out_path, gaps_path = tmp_path / "signatures.json", tmp_path / "signature-gaps.json"
    proc = _run("score", "--inventory", inventory, "--surface", surface, "--results", results, "--results", clean,
                "--output", str(out_path), "--gaps-output", str(gaps_path))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads(out_path.read_text(encoding="utf-8"))
    assert json.loads(proc.stdout)["output"] == str(out_path)  # #1063: stdout is the summary, the file the scores
    assert (out["matchingSignatures"], out["totalDocumented"], out["signatureAccuracy"]) == (1, 2, 50.0)
    # the names compared, which the gap ledger reads (#678)
    assert out["comparedNames"] == ["fetchData", "helper"]
    # Types on the surface: Extra (class), Level (enum), Mode (type), Options (interface).
    assert (out["documentedTypes"], out["totalTypes"], out["typeCoverage"]) == (2, 4, 50.0)
    assert out["missingTypes"] == ["Extra", "Level"]
    # #793: each mismatch carries the judge's difference (none here) and the severity the script graded
    assert out["mismatches"] == [{**MISMATCH, "file": "src/helper.ts", "difference": None, "severity": "Critical"}]
    record = json.loads(gaps_path.read_text(encoding="utf-8"))
    assert record == out["gapRecords"] and len(record) == 1
    gap = record[0]
    assert (gap["severity"], gap["category"], gap["title"], gap["source"], gap["export"]) == (
        "Critical", "signature-mismatch", "Signature mismatch: helper", "src/helper.ts:1", "helper")
    assert "(x: number) => number" in gap["remediation"] and "src/helper.ts:1" in gap["remediation"]


def test_score_with_output_prints_only_a_summary(tmp_path):
    """#1063: with --output the scores go to the file alone and stdout gives each field, a list as its length, and
    the path, since coverage-check reads every count, name list and score from the file. The file and the
    --gaps-output records are those of the same run without --output, whose stdout is the whole result; with
    --gaps-output alone stdout is still the whole result."""
    inventory, surface = _files(tmp_path)
    results = [_write(tmp_path / "signatures-1.txt", {"file": "src/helper.ts", "signature_mismatches": [MISMATCH]}),
               _write(tmp_path / "signatures-2.txt", {"file": "src/index.ts", "signature_mismatches": []})]
    args = ["score", "--inventory", inventory, "--surface", surface, "--results", results[0], "--results", results[1]]
    out_path, gaps_path = tmp_path / "run" / "signatures.json", tmp_path / "run" / "signature-gaps.json"
    proc = _run(*args, "--output", str(out_path), "--gaps-output", str(gaps_path))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert json.loads(proc.stdout) == {
        "valid": True, "signatureAccuracy": 50.0, "matchingSignatures": 1, "totalDocumented": 2, "comparedNames": 2,
        "typeCoverage": 50.0, "documentedTypes": 2, "totalTypes": 4, "missingTypes": 2, "mismatches": 1,
        "gapRecords": 1, "warnings": 0, "undecided": 0, "output": str(out_path)}
    plain = _run(*args)
    assert plain.returncode == 0, plain.stdout + plain.stderr
    whole = json.loads(plain.stdout)
    assert json.loads(out_path.read_text(encoding="utf-8")) == whole
    assert json.loads(gaps_path.read_text(encoding="utf-8")) == whole["gapRecords"]
    gaps_only = _run(*args, "--gaps-output", str(tmp_path / "gaps-only.json"))
    assert json.loads(gaps_only.stdout) == whole


def test_the_gap_records_append_to_the_ledger(tmp_path):
    inventory, surface = _files(tmp_path)
    results = _write(tmp_path / "s.txt", json.dumps({"file": "src/helper.ts", "signature_mismatches": [MISMATCH]}))
    gaps = tmp_path / "signature-gaps.json"
    assert _run("score", "--inventory", inventory, "--surface", surface, "--results", results,
                "--gaps-output", str(gaps)).returncode == 0
    ledger = tmp_path / "test-findings-20260101T000000Z-abcdef12.json"
    proc = subprocess.run([sys.executable, str(GAP_LEDGER), "append", "--ledger", str(ledger), "--stage",
                           "coverage-check", "--input", str(gaps)], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout
    assert json.loads(proc.stdout)["appended"] == ["GAP-001"]


def test_a_mismatch_for_a_name_never_compared_is_a_warning_not_a_gap(tmp_path):
    """Only a planned check can block the hard gate: a subagent that reports
    an undocumented name, or one the surface lacks, gets no ledger record."""
    inventory, surface = _files(tmp_path)
    extra = {**MISMATCH, "name": "Extra"}  # on the surface, documented without a signature
    absent = {**MISMATCH, "name": "stale", "line": 9}  # documented, not on the surface
    results = _write(tmp_path / "s.txt", json.dumps({"file": "src/helper.ts",
                                                     "signature_mismatches": [MISMATCH, extra, absent]}))
    gaps = tmp_path / "signature-gaps.json"
    out = json.loads(_run("score", "--inventory", inventory, "--surface", surface, "--results", results,
                          "--gaps-output", str(gaps)).stdout)
    assert [m["name"] for m in out["mismatches"]] == ["helper"]
    assert [g["export"] for g in json.loads(gaps.read_text(encoding="utf-8"))] == ["helper"]
    assert (out["matchingSignatures"], out["totalDocumented"]) == (1, 2)
    assert any("`Extra`" in w for w in out["warnings"]) and any("`stale`" in w for w in out["warnings"])


def test_the_surface_set_picks_the_types_type_coverage_counts(tmp_path):
    """A stratified skill's Tier B types are left out of Type Coverage, as they
    are out of the Export Coverage denominator; signatures still compare on
    the whole surface."""
    inventory, surface = _files(tmp_path)
    results = _write(tmp_path / "s.txt", json.dumps({"file": "src/helper.ts", "signature_mismatches": [MISMATCH]}))
    out = json.loads(_run("score", "--inventory", inventory, "--surface", surface, "--surface-set", "root",
                          "--results", results).stdout)
    # root holds Mode and Options (both documented), not Extra and Level.
    assert (out["documentedTypes"], out["totalTypes"], out["typeCoverage"]) == (2, 2, 100.0)
    assert (out["matchingSignatures"], out["totalDocumented"]) == (1, 2), "helper is not in root, still compared"


def test_a_class_under_the_package_s_name_is_a_documented_type(tmp_path):
    """code-texts-1: fast-fifo documented as `fastFifo` had an Export Coverage of 100 and a Type Coverage of 0: a FAIL."""
    def inventory_of(*entries: dict) -> str:
        return _write(tmp_path / "inventory.json", {"exports": list(entries), "cross_check_mismatches": []})
    inventory = inventory_of({"name": "fastFifo", "kind": "class"})
    results = _write(tmp_path / "r.txt", "[]")

    def types(*named: str, **extraction) -> tuple:
        surface = _write(tmp_path / "surface.json", {
            "exports": [{"name": "FastFIFO", "kind": "class", "file": "index.js", "line": 3}],
            "sets": {"all": ["FastFIFO"], "root": ["FastFIFO"]}, **extraction})
        out = json.loads(_run("score", "--inventory", inventory, "--surface", surface, *named, "--results", results).stdout)
        return out["documentedTypes"], out["totalTypes"], out["missingTypes"]
    read = {"commonjs": [], "otherNames": {"FastFIFO": ["fastFifo"]}}
    for named in ([], ["--surface-set", "all"], ["--surface-set", "root"]):
        assert types(*named, extraction=read) == (1, 1, [])
        for extraction in ({"extraction": {"commonjs": [], "otherNames": {"FastFIFO": []}}}, {"extraction": None}, {}):
            assert types(*named, **extraction) == (0, 1, ["FastFIFO"])
    es = {"otherNames": {"FastFIFO": ["fastFifo"]}}  # an ES module's default class
    assert types(extraction=es) == (1, 1, [])
    inventory_of({"name": "fastFifo", "kind": "command"})  # the command is no class of an ES module
    assert (types(extraction=es), types(extraction={**read, "members": []})) == ((0, 1, ["FastFIFO"]), (1, 1, []))
    # a class the module exports beside it, which the inventory gives as a member of it
    inventory_of({"name": "FastFIFO", "kind": "method", "owner": "fifo"})
    for members, counted in ((["fifo.FastFIFO"], (1, 1, [])), (["fifo.other"], (0, 1, ["FastFIFO"])), (None, (0, 1, ["FastFIFO"]))):
        assert types(extraction={"commonjs": [], "otherNames": {"run": ["fifo"]}, "members": members}) == counted


def test_a_nested_top_name_off_the_all_set_keeps_its_signature_check(tmp_path):
    """#677: load-coverage-inputs.py keeps a nested Python top's names out of
    `all` but on the export records. A documented one is still planned and
    scored, and its wrong signature is a gap; Type Coverage stays over `all`,
    so a nested class is no missing type."""
    inventory = _write(tmp_path / "inventory.json", {"exports": [
        {"name": "add", "kind": "function", "params": "data", "return_type": "None"},
        {"name": "get_add_router", "kind": "function", "return_type": "Router"},
    ], "cross_check_mismatches": []})
    surface = _write(tmp_path / "surface.json", {
        "exports": [
            {"name": "RouterConfig", "kind": "class", "file": "pkg/api/routers/config.py", "line": 1,
             "signatureLine": "class RouterConfig:", "origin": "extraction"},
            {"name": "Task", "kind": "class", "file": "pkg/task.py", "line": 1, "signatureLine": "class Task:",
             "origin": "extraction"},
            {"name": "add", "kind": "function", "file": "pkg/add.py", "line": 1, "signatureLine": "def add(data):",
             "origin": "extraction"},
            {"name": "get_add_router", "kind": "function", "file": "pkg/api/routers/add.py", "line": 3,
             "signatureLine": "def get_add_router():", "origin": "extraction"},
        ],
        "sets": {"all": ["Task", "add"], "root": ["Task", "add"]},
        "excluded": {"outsideScope": [], "nestedEntries": [
            {"entry": "pkg/api/routers/__init__.py", "within": "pkg/__init__.py",
             "names": ["RouterConfig", "get_add_router"]}]},
    })
    plan = json.loads(_run("plan", "--inventory", inventory, "--surface", surface).stdout)
    assert plan["compared"] == 2
    assert plan["files"] == [
        {"file": "pkg/add.py", "checks": [{"name": "add", "line": 1, "signatureLine": "def add(data):",
                                           "documented": {"params": "data", "return_type": "None"}}]},
        {"file": "pkg/api/routers/add.py", "checks": [{"name": "get_add_router", "line": 3,
                                                       "signatureLine": "def get_add_router():",
                                                       "documented": {"return_type": "Router"}}]},
    ]
    mismatch = {"name": "get_add_router", "line": 3, "source_sig": "() -> APIRouter", "documented_sig": "() -> Router",
                "issue": "wrong return type"}
    results = _write(tmp_path / "s.txt", json.dumps({"file": "pkg/api/routers/add.py",
                                                     "signature_mismatches": [mismatch]}))
    out = json.loads(_run("score", "--inventory", inventory, "--surface", surface, "--results", results).stdout)
    assert (out["matchingSignatures"], out["totalDocumented"]) == (1, 2)
    assert [g["export"] for g in out["gapRecords"]] == ["get_add_router"] and out["warnings"] == []
    assert (out["documentedTypes"], out["totalTypes"], out["missingTypes"]) == (0, 1, ["Task"])
    # A narrower set changes Type Coverage only: the signatures still compare over the whole universe.
    out = json.loads(_run("score", "--inventory", inventory, "--surface", surface, "--surface-set", "root",
                          "--results", results).stdout)
    assert (out["matchingSignatures"], out["totalDocumented"], out["totalTypes"]) == (1, 2, 1)


def test_nothing_to_compare_scores_100_with_a_warning(tmp_path):
    inventory = _write(tmp_path / "inventory.json", {"exports": [{"name": "x", "kind": "constant"}],
                                                     "cross_check_mismatches": []})
    surface = _write(tmp_path / "surface.json", {"exports": [], "sets": {"all": ["y"]}})
    out = json.loads(_run("score", "--inventory", inventory, "--surface", surface).stdout)
    assert out["signatureAccuracy"] == 100.0 and out["typeCoverage"] == 100.0
    assert len(out["warnings"]) == 2


NO_TYPES = ("the source surface has no interface, type alias, enum or class: Type Coverage has nothing to cover "
            "and scores 100")
KINDLESS = ("Type Coverage leaves out each name the stale-scope guard restored or the extraction recorded with no "
            "kind, such as an extraction gap (the provenance map, when one is given, gives it no kind Type Coverage "
            "reads at its file): ")


def _restored(name: str, kind: str | None, origin: str = "restored") -> dict:
    return {"name": name, "kind": kind, "file": f"pkg/{name.lower()}.py", "line": 1, "signatureLine": None,
            "origin": origin}


def test_a_restored_name_with_no_kind_is_named_not_counted(tmp_path):
    """#913: Type Coverage cannot tell whether a restored name with no kind
    is a type, so it leaves the name out and names it in a warning, in place
    of the one that says the surface has no type; the score never drops. A
    name with a kind on any record (a restored one the provenance map typed,
    or an extraction record beside a kindless restored one) counts. #1020:
    an extraction record with no kind (an extraction gap) is named too, but
    a per-file one alone is not: a fallback scan's name outside its
    types_found is no type."""
    inventory = _write(tmp_path / "inventory.json", {"exports": [
        {"name": "Cls", "kind": "class", "params": "", "return_type": "Cls"},
    ], "cross_check_mismatches": []})
    surface = _write(tmp_path / "surface.json", {
        "exports": [_restored("Both", None), _restored("Both", "class", "extraction"), _restored("Cls", "class"),
                    _restored("Old", None), _restored("Val", "const"), _restored("Fn", "function")],
        "sets": {"all": ["Both", "Cls", "Fn", "Old", "Val"], "root": ["Both", "Cls"]}})
    out = json.loads(_run("score", "--inventory", inventory, "--surface", surface).stdout)
    assert (out["documentedTypes"], out["totalTypes"], out["typeCoverage"], out["missingTypes"]) == (
        1, 2, 50.0, ["Both"])
    assert out["warnings"] == [KINDLESS + "`Old`"]
    # Over a set that leaves `Old` out, there is nothing to name.
    out = json.loads(_run("score", "--inventory", inventory, "--surface", surface, "--surface-set", "root").stdout)
    assert (out["totalTypes"], out["warnings"]) == (2, [])
    # A surface whose names are all restored with no kind scores 100, with that warning alone.
    surface = _write(tmp_path / "kindless.json", {"exports": [_restored("Cls", None), _restored("Old", None)],
                                                  "sets": {"all": ["Cls", "Old"]}})
    out = json.loads(_run("score", "--inventory", inventory, "--surface", surface).stdout)
    assert (out["typeCoverage"], out["totalTypes"], out["signatureAccuracy"]) == (100.0, 0, 100.0)
    assert out["warnings"] == [KINDLESS + "`Cls`, `Old`"]
    # A restored name with no kind is named even beside another record of it with no kind.
    surface = _write(tmp_path / "mixed.json", {"exports": [_restored("Cls", None), _restored("Cls", None, "per-file")],
                                               "sets": {"all": ["Cls"]}})
    out = json.loads(_run("score", "--inventory", inventory, "--surface", surface).stdout)
    assert out["warnings"] == [KINDLESS + "`Cls`"]
    # An extraction gap with no kind is named beside a restored one; a per-file name with no kind alone is not.
    surface = _write(tmp_path / "gaps.json", {
        "exports": [_restored("Gap", None, "extraction"), _restored("Old", None), _restored("Fn", None, "per-file"),
                    _restored("Cls", "class", "extraction")],
        "sets": {"all": ["Cls", "Fn", "Gap", "Old"]}})
    out = json.loads(_run("score", "--inventory", inventory, "--surface", surface).stdout)
    assert (out["documentedTypes"], out["totalTypes"], out["warnings"]) == (1, 1, [KINDLESS + "`Gap`, `Old`"])
    surface = _write(tmp_path / "per-file.json", {"exports": [_restored("Fn", None, "per-file")],
                                                  "sets": {"all": ["Fn"]}})
    out = json.loads(_run("score", "--inventory", inventory, "--surface", surface).stdout)
    assert [w for w in out["warnings"] if "Type Coverage" in w] == [NO_TYPES]
    # With no record, the surface still has no type.
    surface = _write(tmp_path / "bare.json", {"exports": [], "sets": {"all": ["Cls", "y"]}})
    out = json.loads(_run("score", "--inventory", inventory, "--surface", surface).stdout)
    assert out["warnings"] == [NO_TYPES]


def test_a_fallback_scan_reports_its_own_names_and_types(tmp_path):
    inventory, _ = _files(tmp_path)
    surface = _write(tmp_path / "surface.json", {"exports": [], "sets": {"all": []}})
    per_file = _write(tmp_path / "per-file-1.txt", json.dumps({
        "file": "src/index.ts", "exports_found": ["fetchData", "Options", "Hidden"], "types_found": ["Options", "Hidden"],
        "signature_mismatches": []}))
    out = json.loads(_run("score", "--inventory", inventory, "--surface", surface, "--results", per_file).stdout)
    assert (out["documentedTypes"], out["totalTypes"]) == (1, 2)
    assert (out["matchingSignatures"], out["totalDocumented"]) == (1, 1)


def test_rounding_matches_compute_score(tmp_path):
    inventory = {"exports": [{"name": f"f{i}", "kind": "function", "params": "", "return_type": "void"}
                             for i in range(3)], "cross_check_mismatches": []}
    surface = {"exports": [{"name": f"f{i}", "kind": "function", "file": "a.ts", "line": i + 1} for i in range(3)],
               "sets": {"all": ["f0", "f1", "f2"]}}
    results = [{"file": "a.ts", "signature_mismatches": [
        {"name": "f0", "line": 1, "source_sig": "(a)", "documented_sig": "()", "issue": "missing a"}]}]
    out = mod.score(inventory["exports"], surface["sets"]["all"], surface["exports"], results)
    assert out["signatureAccuracy"] == 66.67


# --------------------------------------------------------------------------
# grading a mismatch (#793, #816)
# --------------------------------------------------------------------------

RENAME = {"name": "helper", "line": 1, "source_sig": "(value: number) => number",
          "documented_sig": "(x: number) => number", "issue": "the parameter is named 'value' in the source",
          "difference": "parameter-name"}
POSITIONAL = (".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs", ".go", ".rs", ".java", ".c", ".h", ".cc",
              ".cpp", ".cxx", ".hpp")


def _append_and_gate(tmp_path: Path, gaps: Path) -> dict:
    """Append the gap records to a ledger, as coverage-check §5b does, and run the hard gate on it."""
    ledger = tmp_path / "test-findings-20260101T000000Z-abcdef12.json"
    proc = subprocess.run([sys.executable, str(GAP_LEDGER), "append", "--ledger", str(ledger), "--stage",
                           "coverage-check", "--input", str(gaps)], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout
    proc = subprocess.run([sys.executable, str(HARD_GATE), "check", "--ledger", str(ledger), "--skill-name", "demo",
                           "--report-path", str(tmp_path / "report.md"), "--require-stage", "coverage-check"],
                          capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout
    return json.loads(proc.stdout)


def test_a_ts_parameter_rename_is_a_low_gap_that_still_matches(tmp_path):
    """#793 (oms-uitripled GAP-001): a TS caller passes arguments by position, so a renamed parameter is a
    Low gap: the hard gate lets the run through, and Signature Accuracy counts the signature as matching."""
    inventory, surface = _files(tmp_path)
    results = _write(tmp_path / "s.txt", json.dumps({"file": "src/helper.ts", "signature_mismatches": [RENAME]}))
    gaps = tmp_path / "signature-gaps.json"
    proc = _run("score", "--inventory", inventory, "--surface", surface, "--results", results,
                "--gaps-output", str(gaps))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads(proc.stdout)
    assert (out["matchingSignatures"], out["totalDocumented"], out["signatureAccuracy"]) == (2, 2, 100.0)
    assert out["mismatches"] == [{**RENAME, "file": "src/helper.ts", "severity": "Low"}]
    [gap] = json.loads(gaps.read_text(encoding="utf-8"))
    assert (gap["severity"], gap["category"], gap["title"], gap["source"], gap["export"]) == (
        "Low", "signature-mismatch", "Signature mismatch: helper", "src/helper.ts:1", "helper")
    assert "(value: number) => number" in gap["remediation"]
    gate = _append_and_gate(tmp_path, gaps)
    assert (gate["gate"], gate["blocking_count"], gate["counts"]["Low"]) == ("passed", 0, 1)


@pytest.mark.parametrize("file, severity", [
    *[(f"src/helper{ext}", "Low") for ext in POSITIONAL],
    ("src\\Helper.TSX", "Low"),
    # Python has keyword arguments, and the script cannot see which parameters a caller must pass by position
    ("pkg/a.py", "Critical"),
    ("pkg/a.pyi", "Critical"),
    # a Vue component's documented parameters are props callers set by name
    ("src/Helper.vue", "Critical"),
    # these name arguments at the call
    ("src/Helper.kt", "Critical"),
    ("src/Helper.cs", "Critical"),
    ("src/Helper.swift", "Critical"),
    ("src/Helper.scala", "Critical"),
    ("src/helper.ts.bak", "Critical"),
], ids=lambda v: v if isinstance(v, str) and v not in ("Low", "Critical") else None)
def test_a_rename_is_low_only_in_a_language_without_keyword_arguments(file, severity):
    inventory = [{"name": "helper", "kind": "function", "params": "x: number", "return_type": "number"}]
    surface = [{"name": "helper", "kind": "function", "file": file, "line": 1}]
    out = mod.score(inventory, ["helper"], surface, [{"file": file, "signature_mismatches": [RENAME]}])
    assert [(m["difference"], m["severity"]) for m in out["mismatches"]] == [("parameter-name", severity)]
    assert [(g["severity"], g["category"]) for g in out["gapRecords"]] == [(severity, "signature-mismatch")]
    assert out["matchingSignatures"] == (1 if severity == "Low" else 0)


def test_a_rename_is_graded_at_the_file_the_surface_records():
    """The extension is the planned file's, the one the surface records for the export: a Python export the judge
    reports under a `.ts` path stays Critical, and so does a TS export reported at another file."""
    inventory = [{"name": "helper", "kind": "function", "params": "x", "return_type": "int"}]
    surface = [{"name": "helper", "kind": "function", "file": "pkg/helper.py", "line": 1}]
    out = mod.score(inventory, ["helper"], surface, [{"file": "pkg/helper.ts", "signature_mismatches": [RENAME]}])
    assert [(m["file"], m["severity"]) for m in out["mismatches"]] == [("pkg/helper.ts", "Critical")]
    assert out["matchingSignatures"] == 0
    surface = [{"name": "helper", "kind": "function", "file": "src/helper.ts", "line": 1}]
    out = mod.score(inventory, ["helper"], surface, [{"file": "src/other.ts", "signature_mismatches": [RENAME]}])
    assert [m["severity"] for m in out["mismatches"]] == ["Critical"]
    # the same path written with `\` is the planned file
    out = mod.score(inventory, ["helper"], surface, [{"file": "src\\helper.ts", "signature_mismatches": [RENAME]}])
    assert [m["severity"] for m in out["mismatches"]] == ["Low"]


RETURN_TYPE = {"name": "helper", "line": 1, "source_sig": "(value: number) => string",
               "documented_sig": "(x: number) => number", "issue": "the return type is string in the source"}


@pytest.mark.parametrize("entries", [[RENAME, RETURN_TYPE], [RETURN_TYPE, RENAME]],
                         ids=["tagged-first", "untagged-first"])
def test_one_declaration_reported_twice_keeps_its_most_severe_grade(tmp_path, entries):
    """A judge that reports a rename and a return-type difference of one declaration as two entries: every entry
    is graded and the Critical one wins, whichever comes first and whether one result file or two holds them."""
    inventory, surface = _files(tmp_path)
    one = _write(tmp_path / "one.txt", json.dumps({"file": "src/helper.ts", "signature_mismatches": entries}))
    first = _write(tmp_path / "first.txt", json.dumps({"file": "src/helper.ts", "signature_mismatches": entries[:1]}))
    second = _write(tmp_path / "second.txt", json.dumps({"file": "src/helper.ts",
                                                         "signature_mismatches": entries[1:]}))
    for results in ([one], [first, second]):
        args = [arg for path in results for arg in ("--results", path)]
        out = json.loads(_run("score", "--inventory", inventory, "--surface", surface, *args).stdout)
        assert [(m["name"], m["severity"], m["difference"]) for m in out["mismatches"]] == [
            ("helper", "Critical", None)]
        assert (out["matchingSignatures"], out["signatureAccuracy"]) == (1, 50.0)
        assert [g["severity"] for g in out["gapRecords"]] == ["Critical"]
    # a Low and an Info entry of one declaration keep the Low one
    partial = [{**e, "signature_form": "partial"} if e["name"] == "helper" else e for e in INVENTORY["exports"]]
    omitted = {**RETURN_TYPE, "difference": "omitted-optional"}
    for pair in ([omitted, RENAME], [RENAME, omitted]):
        out = mod.score(partial, SURFACE["sets"]["all"], SURFACE["exports"],
                        [{"file": "src/helper.ts", "signature_mismatches": pair}])
        assert [m["severity"] for m in out["mismatches"]] == ["Low"]


@pytest.mark.parametrize("mismatch", [
    {k: v for k, v in RENAME.items() if k != "difference"},
    {**RENAME, "difference": None},
], ids=["absent", "null"])
def test_a_mismatch_with_no_difference_stays_critical(mismatch):
    """Without the judge's tag nothing is lowered: not in a TS file, not on a form the skill labels partial."""
    inventory = [{"name": "helper", "kind": "function", "params": "x: number", "return_type": "number",
                  "signature_form": "partial"}]
    surface = [{"name": "helper", "kind": "function", "file": "src/helper.ts", "line": 1}]
    out = mod.score(inventory, ["helper"], surface, [{"file": "src/helper.ts", "signature_mismatches": [mismatch]}])
    assert [(m["difference"], m["severity"]) for m in out["mismatches"]] == [(None, "Critical")]
    assert [g["severity"] for g in out["gapRecords"]] == ["Critical"]
    assert (out["matchingSignatures"], out["signatureAccuracy"]) == (0, 0.0)


CANVAS = {"name": "Canvas", "kind": "function", "params": "{ of, children }", "return_type": "JSX.Element",
          "description": "Props (simplified)."}
CANVAS_SURFACE = {"exports": [{"name": "Canvas", "kind": "function", "file": "code/blocks/Canvas.tsx", "line": 12,
                               "signatureLine": "export const Canvas: FC<CanvasProps> = (props) => {",
                               "origin": "extraction"}],
                  "sets": {"all": ["Canvas"]}}
OMITTED = {"name": "Canvas", "line": 12, "source_sig": "(props: { of?: Export; children?: ReactNode; layout?: Layout })"
           " => JSX.Element", "documented_sig": "({ of, children }) => JSX.Element",
           "issue": "the documented props leave out the optional 'layout'", "difference": "omitted-optional"}


def test_an_optional_member_a_partial_form_leaves_out_is_an_info_observation(tmp_path):
    """#816 (storybook GAP-002): the skill labels its form of Canvas's props partial, and the judge finds only
    an optional prop left out: an Info observation, no Critical gap, and Signature Accuracy 100."""
    inventory = _write(tmp_path / "inventory.json", {"exports": [{**CANVAS, "signature_form": "partial"}],
                                                     "cross_check_mismatches": []})
    surface = _write(tmp_path / "surface.json", CANVAS_SURFACE)
    plan = json.loads(_run("plan", "--inventory", inventory, "--surface", surface).stdout)
    assert plan["files"][0]["checks"][0]["documented"]["signature_form"] == "partial"
    results = _write(tmp_path / "s.txt", json.dumps({"file": "code/blocks/Canvas.tsx",
                                                     "signature_mismatches": [OMITTED]}))
    gaps = tmp_path / "signature-gaps.json"
    proc = _run("score", "--inventory", inventory, "--surface", surface, "--results", results,
                "--gaps-output", str(gaps))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads(proc.stdout)
    assert (out["matchingSignatures"], out["totalDocumented"], out["signatureAccuracy"]) == (1, 1, 100.0)
    assert [(m["difference"], m["severity"]) for m in out["mismatches"]] == [("omitted-optional", "Info")]
    [gap] = json.loads(gaps.read_text(encoding="utf-8"))
    assert (gap["severity"], gap["category"], gap["title"], gap["source"], gap["export"]) == (
        "Info", "observation", "Partial signature: Canvas", "code/blocks/Canvas.tsx:12", "Canvas")
    assert gap["remediation"].startswith("No change:")
    gate = _append_and_gate(tmp_path, gaps)
    assert (gate["gate"], gate["counts"]["Critical"], gate["counts"]["Info"]) == ("passed", 0, 1)


@pytest.mark.parametrize("form", [{}, {"signature_form": "full"}], ids=["no-form", "full"])
def test_an_optional_member_a_full_form_leaves_out_stays_critical(tmp_path, form):
    """A form the skill does not label partial is held to the source: the same omission stays Critical,
    whatever the judge tagged it."""
    inventory = _write(tmp_path / "inventory.json", {"exports": [{**CANVAS, **form}], "cross_check_mismatches": []})
    surface = _write(tmp_path / "surface.json", CANVAS_SURFACE)
    plan = json.loads(_run("plan", "--inventory", inventory, "--surface", surface).stdout)
    assert plan["files"][0]["checks"][0]["documented"] == {"params": "{ of, children }",
                                                           "return_type": "JSX.Element", **form}
    results = _write(tmp_path / "s.txt", json.dumps({"file": "code/blocks/Canvas.tsx",
                                                     "signature_mismatches": [OMITTED]}))
    out = json.loads(_run("score", "--inventory", inventory, "--surface", surface, "--results", results).stdout)
    assert [(m["difference"], m["severity"]) for m in out["mismatches"]] == [("omitted-optional", "Critical")]
    assert [(g["severity"], g["category"]) for g in out["gapRecords"]] == [("Critical", "signature-mismatch")]
    assert (out["matchingSignatures"], out["signatureAccuracy"]) == (0, 0.0)


@pytest.mark.parametrize("entries, compared", [
    ([{**CANVAS, "signature_form": "partial", "params": "{ of }"}, CANVAS], CANVAS),
    ([CANVAS, {**CANVAS, "signature_form": "partial", "params": "{ of }"}], CANVAS),
    ([{**CANVAS, "signature_form": "partial", "params": "{ of }"}, {**CANVAS, "signature_form": "full"}],
     {**CANVAS, "signature_form": "full"}),
    ([{**CANVAS, "signature_form": "partial", "params": "{ of }"}, {**CANVAS, "signature_form": "partial"}],
     {**CANVAS, "signature_form": "partial", "params": "{ of }"}),
], ids=["partial-then-full", "full-then-partial", "partial-then-marked-full", "two-partial"])
def test_a_name_with_several_entries_is_compared_with_its_full_form(entries, compared):
    """The plan's `documented` prefers a full entry when a name has several, so a form the skill also gives
    in full is held to it, and a partial one only stands when no full form exists."""
    expected = {f: compared[f] for f in ("params", "return_type", "signature_form") if f in compared}
    assert mod.documented_signatures(entries) == {"Canvas": expected}
    out = mod.score(entries, ["Canvas"], CANVAS_SURFACE["exports"],
                    [{"file": "code/blocks/Canvas.tsx", "signature_mismatches": [OMITTED]}])
    assert [m["severity"] for m in out["mismatches"]] == ["Info" if expected.get("signature_form") == "partial"
                                                           else "Critical"]


# --------------------------------------------------------------------------
# a return annotation the body contradicts (#835 follow-up)
# --------------------------------------------------------------------------

VIZ_FILE = "cognee/api/v1/visualize/start_visualization_server.py"
VIZ_LINES = [f"# line {n}" for n in range(1, 25)]
VIZ_LINES[11] = "def visualization_server(port: int = 8001) -> Callable[[], Callable[[], None]]:"
VIZ_LINES[18] = "    return start_visualization_server(port)"
VIZ = {"name": "visualization_server", "kind": "function", "params": "port: int = 8001",
       "return_type": "Callable[[], None]"}
VIZ_SURFACE = {"exports": [{"name": "visualization_server", "kind": "function", "file": VIZ_FILE, "line": 12,
                            "signatureLine": VIZ_LINES[11], "origin": "extraction"}],
               "sets": {"all": ["visualization_server"]}}
CONTRADICTED = {"name": "visualization_server", "line": 12,
                "source_sig": "(port: int = 8001) -> Callable[[], Callable[[], None]]",
                "documented_sig": "(port: int = 8001) -> Callable[[], None]",
                "issue": "the declaration annotates a function that returns a function; the body returns the server's "
                         "stop function", "difference": "annotation-contradicted", "evidence_line": 19}


VIZ_TEXT = "\n".join(VIZ_LINES) + "\n"


def _contradiction_run(tmp_path: Path, mismatch: dict, text: str | None = VIZ_TEXT, source_root: bool = True,
                       entry: dict = VIZ, surface_records: list[dict] | None = None,
                       file: str = VIZ_FILE) -> tuple[subprocess.CompletedProcess, Path]:
    """score over one annotation-contradicted mismatch reported at `file`, whose source `text` sits there under the
    source tree, given as --source-root when asked."""
    root = tmp_path / "source"
    if text is not None:
        (root / file).parent.mkdir(parents=True, exist_ok=True)
        (root / file).write_bytes(text.encode("utf-8"))
    inventory = _write(tmp_path / "inventory.json", {"exports": [entry], "cross_check_mismatches": []})
    surface = _write(tmp_path / "surface.json", {**VIZ_SURFACE, **(
        {"exports": surface_records} if surface_records is not None else {})})
    results = _write(tmp_path / "s.txt", json.dumps({"file": file, "signature_mismatches": [mismatch]}))
    gaps = tmp_path / "signature-gaps.json"
    args = ["score", "--inventory", inventory, "--surface", surface, "--results", results, "--gaps-output", str(gaps)]
    if source_root:
        root.mkdir(parents=True, exist_ok=True)
        args += ["--source-root", str(root)]
    return _run(*args), gaps


@pytest.mark.parametrize("mark", ["\u2028", "\u2029", "\x85", "\x0c", "\x0b", "\r"],
                         ids=["U+2028", "U+2029", "U+0085", "form-feed", "vertical-tab", "lone-cr"])
def test_the_evidence_line_counts_newlines_only(tmp_path, mark):
    """str.splitlines() also ends a line at these characters, where the judge and the runner do not: one of them
    above the function put the `return` a line off, and the Info observation became a Critical gap."""
    proc, _ = _contradiction_run(tmp_path, CONTRADICTED, VIZ_TEXT.replace("# line 1\n", f"# line{mark}1\n", 1))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads(proc.stdout)
    assert [m["severity"] for m in out["mismatches"]] == ["Info"], out["warnings"]


@pytest.mark.parametrize("source_root", [True, False], ids=["checked-in-the-source", "no-source-root"])
def test_a_return_annotation_the_body_contradicts_is_an_info_observation(tmp_path, source_root):
    """#835 follow-up (cognee visualization_server): the skill documents what the body returns, and the source's
    annotation says otherwise. The judge reports it tagged with the body line; the script checks that line comes
    after the declaration and, with --source-root, holds the `return`, then grades an Info observation that asks
    for no change to the skill, so the source's contradiction is visible and the gate still passes."""
    proc, gaps = _contradiction_run(tmp_path, CONTRADICTED, source_root=source_root)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads(proc.stdout)
    assert (out["matchingSignatures"], out["totalDocumented"], out["signatureAccuracy"]) == (1, 1, 100.0)
    assert out["mismatches"] == [{**CONTRADICTED, "file": VIZ_FILE, "severity": "Info"}]
    assert not any("annotation-contradicted" in w for w in out["warnings"])
    [gap] = json.loads(gaps.read_text(encoding="utf-8"))
    assert (gap["severity"], gap["category"], gap["title"], gap["source"], gap["export"]) == (
        "Info", "observation", "Annotation contradicted: visualization_server", f"{VIZ_FILE}:12",
        "visualization_server")
    assert f"`{VIZ_FILE}:19`" in gap["issue"] and CONTRADICTED["source_sig"] in gap["issue"]
    assert gap["remediation"].startswith("No change to the skill:") and "upstream" in gap["remediation"]
    assert f"`{VIZ_FILE}:12`" in gap["remediation"]
    gate = _append_and_gate(tmp_path, gaps)
    assert (gate["gate"], gate["counts"]["Critical"], gate["counts"]["Info"]) == ("passed", 0, 1)


def test_an_annotation_contradicted_call_with_an_elided_value_stays_an_info_observation(tmp_path):
    """PR 1383 round 1 (D1): a call that elides one value and passes another real one,
    `visualization_server(port=..., host='localhost')`, writes the same parameters as the source, as it did before
    the elision rule. So the annotation-contradicted mismatch on it stays Info and the hard gate passes."""
    lines = list(VIZ_LINES)
    lines[11] = "def visualization_server(port: int = 8001, host: str = '0.0.0.0') -> Callable[[], Callable[[], None]]:"
    lines[18] = "    return start_visualization_server(port, host)"
    entry = {**VIZ, "params": "port=..., host='localhost'"}
    mismatch = {**CONTRADICTED, "source_sig": "(port: int = 8001, host: str = '0.0.0.0') -> Callable[[], Callable[[], None]]",
                "documented_sig": "visualization_server(port=..., host='localhost') -> Callable[[], None]"}
    surface = [{**VIZ_SURFACE["exports"][0], "signatureLine": lines[11]}]
    proc, gaps = _contradiction_run(tmp_path, mismatch, text="\n".join(lines) + "\n", entry=entry,
                                    surface_records=surface)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads(proc.stdout)
    assert [(m["difference"], m["severity"]) for m in out["mismatches"]] == [("annotation-contradicted", "Info")]
    assert out["signatureAccuracy"] == 100.0
    assert not any("annotation-contradicted" in w for w in out["warnings"]), out["warnings"]
    gate = _append_and_gate(tmp_path, gaps)
    assert (gate["gate"], gate["counts"]["Critical"], gate["counts"]["Info"]) == ("passed", 0, 1)


LATER_FUNCTION = {"name": "stop_server", "kind": "function", "file": VIZ_FILE, "line": 16,
                  "signatureLine": "def stop_server():", "origin": "extraction"}


@pytest.mark.parametrize("mismatch, text, kwargs, fact", [
    ({**CONTRADICTED, "evidence_line": 15}, VIZ_TEXT, {}, "evidence_line 15 does not start with `return`"),
    ({**CONTRADICTED, "evidence_line": 5}, VIZ_TEXT, {}, "evidence_line 5 is before the declaration"),
    ({**CONTRADICTED, "evidence_line": 12}, VIZ_TEXT, {},
     "evidence_line 12, the declaration line, has no expression body after its parameters"),
    ({**CONTRADICTED, "evidence_line": 90}, VIZ_TEXT, {}, "evidence_line 90 is past the end of the file (24 lines)"),
    (CONTRADICTED, None, {}, "evidence_line 19 is in no readable file under --source-root"),
    (CONTRADICTED, "\n".join([*VIZ_LINES[:18], "    # return start_visualization_server(port)"]), {},
     "evidence_line 19 does not start with `return`"),
    # the `return` belongs to a later function: the next surface record in the file bounds the evidence line
    (CONTRADICTED, VIZ_TEXT, {"surface_records": [*VIZ_SURFACE["exports"], LATER_FUNCTION]},
     "evidence_line 19 is not before the next declaration in the file, at line 16"),
    # a parameter difference is no annotation the body contradicts: a type both sides write
    ({**CONTRADICTED, "documented_sig": "(port: str = 8001) -> Callable[[], None]"}, VIZ_TEXT, {},
     "its parameters differ: documented `(port: str = 8001)`, source `(port: int = 8001)`"),
    # ... the count, a name, an optionality the documented list states, a name after a `*` marker
    ({**CONTRADICTED, "documented_sig": "(a, b) -> X", "source_sig": "(a) -> Y"}, VIZ_TEXT, {},
     "its parameters differ: documented `(a, b)`, source `(a)`"),
    ({**CONTRADICTED, "documented_sig": "(a, c) -> X", "source_sig": "(a, b) -> Y"}, VIZ_TEXT, {},
     "its parameters differ: documented `(a, c)`, source `(a, b)`"),
    ({**CONTRADICTED, "documented_sig": "(a, b=1) -> X", "source_sig": "(a=0, b=1) -> Y"}, VIZ_TEXT, {},
     "its parameters differ: documented `(a, b=1)`, source `(a=0, b=1)`: parameter 1: `a` is required in the "
     "documented list, optional in the source"),
    ({**CONTRADICTED, "documented_sig": "(width: int, height: int) -> X",
      "source_sig": "def f(height: int, width: int) -> Y"}, VIZ_TEXT, {},
     "its parameters differ: documented `(width: int, height: int)`, source `def f(height: int, width: int)`: "
     "parameter 1 is `width` in the documented list, `height` in the source"),
    ({**CONTRADICTED, "documented_sig": "(a, *, c, b) -> X", "source_sig": "(a, *, b, d) -> Y"}, VIZ_TEXT, {},
     "its parameters differ: documented `(a, *, c, b)`, source `(a, *, b, d)`"),
    # a signature with no parameter group keeps the text comparison
    ({**CONTRADICTED, "documented_sig": "make -> X", "source_sig": "make() -> Y"}, VIZ_TEXT, {},
     "its parameters differ: documented `make`, source `make()`: the documented signature has no parameter group"),
    # a documented entry that states no return type claims none, so nothing contradicts it
    ({**CONTRADICTED, "documented_sig": "(port: int = 8001)"}, VIZ_TEXT,
     {"entry": {k: v for k, v in VIZ.items() if k != "return_type"}},
     "the documented signature states no return type"),
    # ... nor does one whose return names values (#957), after the arrow or in `return_type`
    ({**CONTRADICTED, "documented_sig": "(port: int = 8001) → (server, stop)"}, VIZ_TEXT,
     {"entry": {k: v for k, v in VIZ.items() if k != "return_type"}},
     "the documented signature states no return type"),
    ({**CONTRADICTED, "documented_sig": "(port: int = 8001) → [server, stop]"}, VIZ_TEXT,
     {"entry": {k: v for k, v in VIZ.items() if k != "return_type"}},
     "the documented signature states no return type"),
    ({**CONTRADICTED, "documented_sig": "(port: int = 8001)"}, VIZ_TEXT,
     {"entry": {**VIZ, "return_type": "(server, stop)"}},
     "the documented signature states no return type"),
], ids=["line-not-a-return", "line-before-the-declaration", "the-declaration-line", "past-the-end", "no-such-file",
        "a-comment", "a-return-in-a-later-function", "a-parameter-difference", "a-parameter-count", "a-parameter-name",
        "an-optionality-the-list-states", "typed-parameters-swapped", "a-name-after-a-star-marker",
        "no-parameter-group", "no-documented-return-type", "a-value-name-list", "a-bracketed-value-name-list",
        "a-value-name-return-type"])
def test_a_contradiction_whose_facts_do_not_check_is_critical(tmp_path, mismatch, text, kwargs, fact):
    """The tag alone never lowers a grade: a documented entry with no return type (none at all, or, #957, a list of
    value names after the arrow or in `return_type`), a parameter difference the rules compare (a type both sides
    write, the count, a name, an optionality the documented list states, or, for a signature with no parameter
    group, its text before the return), an evidence line before the declaration or past the next one, or, with
    --source-root, one that does not start with `return` (a comment does not) or that the file lacks, is graded as
    an untagged mismatch, and a warning names the fact that failed (for the parameters, both texts before the
    return and why they differ) at the declaration's line."""
    proc, gaps = _contradiction_run(tmp_path, mismatch, text, **kwargs)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads(proc.stdout)
    assert [(m["difference"], m["severity"]) for m in out["mismatches"]] == [("annotation-contradicted", "Critical")]
    assert (out["matchingSignatures"], out["signatureAccuracy"]) == (0, 0.0)
    [gap] = json.loads(gaps.read_text(encoding="utf-8"))
    assert (gap["severity"], gap["category"], gap["title"]) == (
        "Critical", "signature-mismatch", "Signature mismatch: visualization_server")
    [warning] = [w for w in out["warnings"] if "annotation-contradicted" in w]
    assert warning.startswith(f"{VIZ_FILE}:12: "), "the warning names the declaration's line, its fact no other"
    assert fact in warning and "tagged annotation-contradicted" in warning and "(Critical)" in warning, warning


@pytest.mark.parametrize("text, extension, states", [
    ("(nodes, edges)", ".py", False), ("(nodes)", ".py", False), ("[state, setState]", ".ts", False),
    ("{ data, error }", ".tsx", False),
    ("str", ".py", True), ("(str, int)", ".py", True), ("(int, error)", ".go", True), ("[string, number]", ".ts", True),
    ("result", ".py", True), ("(nodes: list[Node], edges)", ".py", True), ("HTML str", ".py", True),
    ("[S, Dispatch<SetStateAction<S>>]", ".ts", True), ("{ data: T; error: E }", ".ts", True),
    ("(a, b)[0]", ".py", True),
    ("(usize, usize)", ".rs", True), ("(boolean, boolean)", ".java", True), ("(data, error)", ".java", False),
    ("(decimal, decimal)", ".cs", True),
    # a TS/JS table also reads the script of a .vue, .svelte or .astro file, where Go's `error` names a value
    ("{ data, error }", ".vue", False),
    # a file of a language with no table, or none, checks every table: Go's `error` keeps the list a stated return
    ("{ data, error }", "", True), ("{ data, error }", ".kt", True),
    ("", ".py", False), ("   ", ".py", False), (None, ".py", False), (["nodes", "edges"], ".py", False),
], ids=["parenthesized-names", "one-name-in-parentheses", "bracketed-names", "braced-names", "a-type", "a-type-list",
        "a-go-result-list", "a-ts-tuple", "a-single-name", "a-typed-name-among-names", "a-description-and-a-type",
        "a-generic-tuple", "an-object-type-literal", "an-indexed-list", "a-rust-tuple", "a-c-family-list",
        "a-go-type-name-in-a-c-family-file", "a-cs-tuple", "a-vue-file", "no-file", "a-language-with-no-table",
        "blank", "whitespace", "none", "not-text"])
def test_a_return_written_as_value_names_states_none(text, extension, states):
    """#957: signature-comparison-rules.md (Annotations) reads a parenthesized, bracketed or braced list of value
    names as no return type, and so does the script: a list reads as names of values only when each item is a bare
    name that starts lowercase and is no builtin type name of the file's language (every language's, for a file of
    none). A type alone or in a list, a single name, a list that writes a type among its names, a description
    followed by a type and any other text state one; a blank return, or no text, states none, as before."""
    assert mod._states_return(text, extension) is states


@pytest.mark.parametrize("documented_sig", [
    "(port: int = 8001) -> (str, int)", "(port: int = 8001) -> result",
    "(port: int = 8001) -> (nodes: list[Node], edges)", "(port: int = 8001) -> HTML str",
], ids=["a-type-list", "a-single-name", "a-typed-name-among-names", "a-description-and-a-type"])
def test_a_contradiction_whose_return_writes_a_type_keeps_its_facts(tmp_path, documented_sig):
    """#957: a return that writes a type (or a single name) still states one, so with no `return_type` the
    contradiction's facts check and `score` grades it Info, with no warning, as before."""
    mismatch = {**CONTRADICTED, "documented_sig": documented_sig}
    assert mod.contradiction_fact(mismatch, {}, VIZ_FILE, 12) is None
    proc, _ = _contradiction_run(tmp_path, mismatch, entry={k: v for k, v in VIZ.items() if k != "return_type"})
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads(proc.stdout)
    assert [(m["difference"], m["severity"]) for m in out["mismatches"]] == [("annotation-contradicted", "Info")]
    assert not any("annotation-contradicted" in w for w in out["warnings"]), out["warnings"]


@pytest.mark.parametrize("documented_sig, source_sig, file, severity", [
    ("(key: string) => { data, error }", "(key: string) => Promise<X>", "src/use-fetch.tsx", "Critical"),
    ("(init: S): [state, setState]", "(init: S): [S, Dispatch<SetStateAction<S>>]", "src/use-state.ts", "Critical"),
    ("(init: S): [string, number]", "(init: S): [S, number]", "src/use-state.ts", "Info"),
    ("Start(port int) (int, error)", "Start(port int) error", "pkg/s.go", "Info"),
], ids=["a-braced-list-in-a-tsx-file", "a-bracketed-list-in-a-ts-file", "a-ts-tuple", "a-go-result-list"])
def test_the_mismatch_s_file_says_how_its_language_reads_a_return(tmp_path, documented_sig, source_sig, file,
                                                                  severity):
    """#957, end to end: the file a mismatch is reported at gives the return check its language. In a TS file a
    braced or bracketed list of value names states no return type, so the tag is refused and the mismatch is
    Critical, while a list of the language's types (`[string, number]`, Go's `(int, error)`) states one and stays
    an Info observation."""
    record = {**VIZ_SURFACE["exports"][0], "file": file}
    proc, _ = _contradiction_run(tmp_path, {**CONTRADICTED, "documented_sig": documented_sig, "source_sig": source_sig},
                                 surface_records=[record], file=file,
                                 entry={k: v for k, v in VIZ.items() if k != "return_type"})
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads(proc.stdout)
    assert [m["severity"] for m in out["mismatches"]] == [severity], out["warnings"]
    if severity == "Critical":
        assert any("the documented signature states no return type" in w and "(Critical)" in w
                   for w in out["warnings"]), out["warnings"]
    else:
        assert not any("annotation-contradicted" in w for w in out["warnings"]), out["warnings"]


def test_a_return_stated_in_either_place_keeps_a_contradiction_s_facts():
    """#957: the documented entry states a return type when its `return_type` or its signature's return does, so a
    list of value names in one place and a type in the other keeps the facts. `return_type` is read in the file's
    language too: in a TSX file `{ data, error }` there names values."""
    assert mod.contradiction_fact({**CONTRADICTED, "documented_sig": "(port: int = 8001) -> (str, int)"},
                                  {"return_type": "(server, stop)"}, VIZ_FILE, 12) is None
    assert mod.contradiction_fact({**CONTRADICTED, "documented_sig": "(port: int = 8001) -> (server, stop)"},
                                  {"return_type": "Server"}, VIZ_FILE, 12) is None
    assert mod.contradiction_fact({**CONTRADICTED, "documented_sig": "(key: string)",
                                   "source_sig": "(key: string) => Promise<X>"}, {"return_type": "{ data, error }"},
                                  "src/use-fetch.tsx", 12) == "the documented signature states no return type"


RUN_PARALLEL_FILE ="cognee/modules/pipelines/operations/run_parallel.py"
RUN_PARALLEL_LINES = [f"# line {n}" for n in range(1, 20)]
RUN_PARALLEL_LINES[7] = "def run_tasks_parallel(tasks: list[Task]) -> Callable[[Any], Generator[Any, Any, Any]]:"
RUN_PARALLEL_LINES[14] = "    return Task(parallel_run)"
# The 6.0.0 release gate's two contradictions (oms-cognee), their signatures as the judges wrote them.
RELEASE_GATE = {
    "visualization_server": (
        {**CONTRADICTED, "documented_sig": "visualization_server(port) -> shutdown() callable",
         "source_sig": "def visualization_server(port) -> Callable[[], Callable[[], None]]"},
        VIZ_TEXT, {}),
    "run_tasks_parallel": (
        {"name": "run_tasks_parallel", "line": 8, "documented_sig": "run_tasks_parallel(tasks) -> Task",
         "source_sig": "def run_tasks_parallel(tasks: list[Task]) -> Callable[[Any], Generator[Any, Any, Any]]",
         "issue": "the declaration annotates a Callable; the body returns Task(parallel_run)",
         "difference": "annotation-contradicted", "evidence_line": 15},
        "\n".join(RUN_PARALLEL_LINES) + "\n",
        {"entry": {"name": "run_tasks_parallel", "kind": "function", "params": "tasks", "return_type": "Task"},
         "surface_records": [{"name": "run_tasks_parallel", "kind": "function", "file": RUN_PARALLEL_FILE, "line": 8,
                              "signatureLine": RUN_PARALLEL_LINES[7], "origin": "extraction"}],
         "file": RUN_PARALLEL_FILE}),
}


@pytest.mark.parametrize("name", list(RELEASE_GATE))
def test_the_release_gate_contradictions_are_info_observations(tmp_path, name):
    """6.0.0 release gate (oms-cognee): the judge tagged both annotations correctly, and `score` refused each tag
    because the two texts before the return differed where the rules compare nothing, a `def` keyword before
    `visualization_server(port)` and a type (`list[Task]`) the documented `run_tasks_parallel(tasks)` does not
    write. The parameters are compared as the rules read them, so each is an Info observation that still
    matches, and the gate passes."""
    mismatch, text, kwargs = RELEASE_GATE[name]
    proc, gaps = _contradiction_run(tmp_path, mismatch, text, **kwargs)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads(proc.stdout)
    assert [(m["name"], m["severity"]) for m in out["mismatches"]] == [(name, "Info")], out["warnings"]
    assert (out["matchingSignatures"], out["signatureAccuracy"]) == (1, 100.0)
    assert not any("annotation-contradicted" in w for w in out["warnings"]), out["warnings"]
    assert [g["title"] for g in json.loads(gaps.read_text(encoding="utf-8"))] == [f"Annotation contradicted: {name}"]
    gate = _append_and_gate(tmp_path, gaps)
    assert (gate["gate"], gate["counts"]["Critical"]) == ("passed", 0)


@pytest.mark.parametrize("documented_sig, source_sig", [
    ("(a, b) -> X", "(a, b=1) -> Y"),
    ("async def f(self, a: typing.List[int]) -> X", "def f(self, a: List[int]) -> Y"),
    ("(*args, **kw) -> X", "(*items, **options) -> Y"),
    ("(a, *, c, b) -> X", "(a, *, b, c) -> Y"),
    ("(cb: (x: A, y: B) => void, n: Record<string, number>) => X",
     "(cb: (x: A, y: B) => void, n: Record<string, number>) => Y"),
    ("(cb, n) => X", "(cb: (x: A, y: B) => void, n: Record<string, number>) => Y"),
    ("(port: int = 9000) -> X", "(port: int = 8001) -> Y"),
    ("(a, b) -> X", "(a, b, /) -> Y"),
    ("make -> X", "make -> Y"),
], ids=["no-optionality-stated", "a-keyword-self-and-a-typing-prefix", "the-names-of-args-and-kwargs",
        "by-name-after-a-star-marker", "commas-inside-nested-brackets-and-arrows", "a-type-only-the-source-writes",
        "a-default-s-value", "a-positional-only-marker", "no-parameter-group-and-the-same-text"])
def test_what_the_rules_leave_uncompared_never_refuses_a_contradiction(tmp_path, documented_sig, source_sig):
    """`documented_sig` and `source_sig` write the same parameters as signature-comparison-rules.md reads them, not
    as text: an optionality the documented list states for no member, a `def` or `async def` keyword before the
    group, a leading `self` both sides write, a `typing.` prefix, the names of `*args` and `**kwargs`, the order
    after a `*` marker, a type only one side writes, a default's value and a `/` marker are never compared, and a
    comma inside a callback's parameters or a type's arguments splits no parameter. A signature with no parameter
    group agrees by its text before the return. Each is an Info observation."""
    proc, _ = _contradiction_run(tmp_path, {**CONTRADICTED, "documented_sig": documented_sig,
                                            "source_sig": source_sig})
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads(proc.stdout)
    assert [m["severity"] for m in out["mismatches"]] == ["Info"], out["warnings"]


@pytest.mark.parametrize("documented_sig, source_sig, file, severity", [
    ("(pageSize?: string) => X", "(pageSize = 20) => Y", "src/table.ts", "Critical"),
    ("(pageSize?: number) => X", "(pageSize = 20) => Y", "src/table.ts", "Info"),
    ("(str, end) => X", "(str: string, start?: number, end?: number) => Y", "src/slice.ts", "Critical"),
    ("(s, end) -> X", "(s: str, start: int = 0, end: int = -1) -> Y", "pkg/slice.py", "Info"),
], ids=["a-ts-literal-default-s-type", "the-same-ts-literal-type", "a-ts-positional-shift", "no-shift-in-python"])
def test_the_mismatch_s_file_says_how_its_language_reads_the_parameters(tmp_path, documented_sig, source_sig, file,
                                                                       severity):
    """End to end, the file a mismatch is reported at gives contradiction_fact its language: in a TS/JS file a
    source parameter with no type and a literal default has that literal's type, and a list of bare names that
    leaves out an optional parameter before one it writes shifts a caller's positions, which Python's keyword
    arguments do not."""
    record = {**VIZ_SURFACE["exports"][0], "file": file}
    proc, _ = _contradiction_run(tmp_path, {**CONTRADICTED, "documented_sig": documented_sig, "source_sig": source_sig},
                                 surface_records=[record], file=file)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads(proc.stdout)
    assert [m["severity"] for m in out["mismatches"]] == [severity], out["warnings"]


def _parameter_fact(documented_sig: str, source_sig: str, extension: str = ".py") -> str | None:
    """contradiction_fact for a mismatch at a file of `extension` whose facts other than its parameters check, on a
    form that lists parameters, so `documented_sig` is the text compared (#1025)."""
    entry = {"documented_sig": documented_sig, "source_sig": source_sig, "evidence_line": 19}
    return mod.contradiction_fact(entry, {"params": "x", "return_type": "X"}, f"src/viz{extension}", 12)


def _check_parameters(documented_sig: str, source_sig: str, extension: str, reason: str | None) -> None:
    """The parameter fact agrees (`reason` None), or refuses with today's prefix and then `reason`."""
    fact = _parameter_fact(documented_sig, source_sig, extension)
    if reason is None:
        assert fact is None, fact
    else:
        assert fact is not None and fact.startswith("its parameters differ: documented `") and reason in fact, fact


@pytest.mark.parametrize("sig, extension, parameters", [
    ("(path, size=1 << 20, mode)", ".py",
     [("path", "", False, False), ("size", "", True, False), ("mode", "", False, False)]),
    ("def f(a=x<3, b=1)", ".py", [("a", "", True, False), ("b", "", True, False)]),
    ("def f(a: int = 0 if n < 2 else 1, b: int = 2)", ".py", [("a", "int", True, False), ("b", "int", True, False)]),
    ("def f(a=g(x < 3), b=1) -> X", ".py", [("a", "", True, False), ("b", "", True, False)]),
    ("(a: boolean = x < y, b: Map<string, number>)", ".ts",
     [("a", "boolean", True, False), ("b", "Map<string,number>", False, False)]),
    ("(m: Map<string, number>, n)", ".ts", [("m", "Map<string,number>", False, False), ("n", "", False, False)]),
    ("(m: Map<(k: K) => V, string>, n: number) => X", ".ts",
     [("m", "Map<(k:K)=>V,string>", False, False), ("n", "number", False, False)]),
    ("(cb: (x: A, y: B) => void, n: Record<string, number>, sep: str = \", \") => X", ".ts",
     [("cb", "(x:A,y:B)=>void", False, False), ("n", "Record<string,number>", False, False),
      ("sep", "str", True, False)]),
    ("(props: Omit<P, 'on-change'>, n: number) => X", ".ts",
     [("props", "Omit<P,'on-change'>", False, False), ("n", "number", False, False)]),
    ("(props: Omit<P, 'a,b'>, n: number) => X", ".ts",
     [("props", "Omit<P,'a,b'>", False, False), ("n", "number", False, False)]),
    ("(r: Record<'on off', number>, n: number) => X", ".ts",
     [("r", "Record<'on off',number>", False, False), ("n", "number", False, False)]),
    ("fn f<'a>(x: &'a str, t: impl Tr + 'a) -> &'a str", ".rs",
     [("x", "&'a str", False, False), ("t", "impl Tr+'a", False, False)]),
    ("export function f<T extends (a: X, b: Y) => Z>(x: T, y?: number): T", ".ts",
     [("x", "T", False, False), ("y", "number", True, False)]),
    ("def f(cls, a: typing.Optional[int] = None, *args, key, **kw) -> X", ".py",
     [("cls", "", False, False), ("a", "typing.Optional[int]", True, False), ("*", "", False, False),
      ("key", "", False, True), ("**", "", False, True)]),
    ("def f(a, /, b, *, c, d=1)", ".py", [("a", "", False, False), ("b", "", False, False), ("c", "", False, True),
                                          ("d", "", True, True)]),
], ids=["a-shift-operator", "a-less-than", "a-conditional-default", "a-less-than-inside-a-call",
        "a-less-than-after-a-space", "a-generic-s-comma", "a-callback-inside-a-generic",
        "nested-commas-and-a-string-default", "a-string-literal-type", "a-string-literal-with-a-comma",
        "a-string-literal-with-a-space", "rust-lifetimes", "type-parameters-before-the-group",
        "a-leading-cls-and-star-parameters", "the-markers"])
def test_a_parameter_list_is_split_at_its_top_level_commas(sig, extension, parameters):
    """The group splits only at a comma outside every bracket pair and string: a callback's parameters, a type's
    arguments or a default's string stays one parameter. A `<` opens a pair only when it follows a name, a `.`, a
    `]` or a `>` with no space between and a `>` closes it before the pair around it does, so a shift, a
    less-than or a conditional in a default nests nothing; an arrow's `>` closes no `<`; a `'` opens a string
    (`'on-change'`, `'a,b'`, `'on off'`) unless it is a Rust lifetime in a `.rs` file (`&'a`, `+ 'a`). Each
    parameter is its key (`*` and `**` for any `*args` and `**kwargs`), the type it writes, compacted, whether a
    default or a `?` marks it optional, and whether it comes after a `*` marker, a bare `*` or `*args`; a `/` and
    a bare `*` are none, and a leading `cls` is kept, as a receiver."""
    params = mod._parameters(sig, extension)
    assert [(p["key"], p["type"], p["optional"], p["by_name"]) for p in params] == parameters
    assert [p["receiver"] for p in params] == [p[0] == "cls" for p in parameters]


def test_a_rust_lifetime_is_read_only_in_a_rust_file():
    """A `'` starts a lifetime only in a `.rs` file: anywhere else it opens a string, which here runs to the end,
    so the group never closes and the signature has no parameter list."""
    sig = "fn f<'a>(x: &'a str, n: usize) -> X"
    assert [p["key"] for p in mod._parameters(sig, ".rs")] == ["x", "n"]
    assert mod._parameters(sig, ".py") is None and mod._parameters(sig, ".ts") is None


@pytest.mark.parametrize("sig", ["make -> X", "make -> f(x)", "f(a, b", "<Canvas of={X} />"],
                         ids=["no-parentheses", "parentheses-after-the-return-arrow", "a-group-that-does-not-close",
                              "a-component-usage"])
def test_a_signature_with_no_parameter_group_is_compared_as_text(sig):
    """No `(` before the return arrow, or a group that does not close, is no parameter list: contradiction_fact
    compares such a signature by its text before the return, and says which side has no group."""
    assert mod._parameters(sig) is None
    _check_parameters(sig, "make() -> Y", ".py", "the documented signature has no parameter group, so the texts "
                                                 "before the return are compared")
    _check_parameters("make() -> X", sig, ".py", "the source signature has no parameter group")


@pytest.mark.parametrize("sig", [
    "each with x=A(); f(a, b) -> X",
    "f(a: int) -> X; f(a: str) -> X",
    "useA(x); useA(x, y)",
])
def test_a_semicolon_joined_text_has_no_parameter_list(sig):
    """A `;` outside every bracket pair and string (shared text before a name's own members, an overload set or a
    usage list) leaves no parameter list to read, so its first group, which may be a call inside the shared text,
    is never compared as the parameters: the texts before the return decide, and a refusal says so."""
    assert mod._parameters(sig) is None
    _check_parameters(sig, "def f() -> Y", ".py", "the documented signature has no parameter group")
    assert mod._parameters("(a: { x: number; y: string }, b) => X", ".ts") is not None


@pytest.mark.parametrize("documented_sig, source_sig, reason", [
    ("make -> X", "build -> Y", "neither signature has a parameter group"),
    ("make -> X", "make -> Y", None),
], ids=["different-texts", "the-same-text"])
def test_two_signatures_with_no_parameter_group_are_compared_as_text(documented_sig, source_sig, reason):
    """When neither side has a parameter group, the texts before the return decide, and a refusal says so."""
    _check_parameters(documented_sig, source_sig, ".py", reason)


@pytest.mark.parametrize("sig, keys", [
    ("func (s *Server) Start(port string, x int) error", ["port string", "x int"]),
    ("func Start(port int) (int, error)", ["port int"]),
    ("@lru_cache(maxsize=None) def f(x)", ["x"]),
    ('@Annotation(value="x") public void f(int x)', ["int x"]),
    ("R operator()(int x) const", ["int x"]),
    ("void f(int x) noexcept(true)", ["int x"]),
    ("void f(int x) throw()", ["int x"]),
    ("void f(int x) __attribute__((nonnull))", ["int x"]),
    ("template<class T> void f(T x) requires(Small<T>)", ["T x"]),
    ("auto f(int x) decltype(g(x))", ["int x"]),
], ids=["a-go-receiver", "a-go-result-list", "a-decorator", "a-java-annotation", "a-cpp-call-operator",
        "noexcept", "throw", "attribute", "requires", "decltype"])
def test_the_parameter_group_is_no_prefix_group(sig, keys):
    """The parameter group is the first top-level group that a decorator or a Java annotation does not write (no
    `@name` before it) and that no other `(` follows directly, nor a name and a `(` after whitespace: a Go
    receiver, a decorator's arguments and C++'s `operator()` are passed over, while a Go result list after a space
    is the return, and a C or C++ qualifier that takes arguments (`noexcept`, `throw`, `__attribute__`, `requires`,
    `decltype`) leaves the group before it the parameter group."""
    assert [p["key"] for p in mod._parameters(sig)] == keys


@pytest.mark.parametrize("documented_sig, source_sig, extension, reason", [
    ("func (s *Server) Start(port string, x int) error", "func (s *Server) Start(port int) error", ".go",
     "`port string` is not a source parameter"),
    ("Start(port int) -> error", "func (s *Server) Start(port int) error", ".go", None),
    ("Start(port int) -> (int, error)", "func Start(port int) (int, error)", ".go", None),
    ("f(x) -> X", "@lru_cache(maxsize=None) def f(x) -> Y", ".py", None),
    ("f(x, y) -> X", "@lru_cache(maxsize=None) def f(x) -> Y", ".py", "`y` is not a source parameter"),
    ("operator()(int x) -> R", "R operator()(int x) const", ".cpp", None),
    ("operator()(int x, int y) -> R", "R operator()(int x) const", ".cpp", "`int y` is not a source parameter"),
    ("f(int x) -> void", '@Annotation(value="x") public void f(int x)', ".java", None),
    ("f(int x) -> void", "void f(int y) noexcept(true)", ".cpp", "`int x` is not a source parameter"),
    ("f(int x) -> void", "void f(int x) noexcept(true)", ".cpp", None),
], ids=["a-go-receiver-s-method-refuses", "a-go-receiver-s-method-agrees", "a-go-result-list", "a-decorator-agrees",
        "a-decorator-refuses", "a-cpp-call-operator-agrees", "a-cpp-call-operator-refuses", "a-java-annotation",
        "a-qualifier-keeps-the-group-and-refuses", "a-qualifier-keeps-the-group-and-agrees"])
def test_a_prefix_group_is_never_compared_as_the_parameters(documented_sig, source_sig, extension, reason):
    """A Go receiver, a decorator's or annotation's arguments and C++'s `operator()` are never the parameters,
    so a method whose parameters differ refuses the tag even when both write one receiver, and one whose
    parameters agree keeps it whatever writes the prefix."""
    _check_parameters(documented_sig, source_sig, extension, reason)


@pytest.mark.parametrize("documented_sig, source_sig, reason", [
    ("f<T extends string>(x: T) => X", "f<T extends number>(x: T) => Y",
     "the type parameters differ: documented `T extends string`, source `T extends number`"),
    ("f<T extends string>(x: T) => X", "function f<T extends string>(x: T): Y", None),
    ("f(x: T) => X", "function f<T>(x: T): Y", None),
    ("<T,>(x: T) => X", "<T>(x: T) => Y", None),
    ("def f[T: int](x: T) -> X", "def f[T: str](x: T) -> Y", "the type parameters differ"),
], ids=["a-different-constraint", "the-same-type-parameters", "only-the-source-writes-them", "a-trailing-comma",
        "python-type-parameters"])
def test_type_parameters_both_sides_write_are_compared(documented_sig, source_sig, reason):
    """Type parameters between the name and the group (`<...>`, Python's `[...]`) are compared, compacted and
    without a trailing comma, when both sides write them, and not when only one does."""
    _check_parameters(documented_sig, source_sig, ".ts", reason)


@pytest.mark.parametrize("sig, parts", [
    ("export function f<T extends (a: X) => Z>(x: T)", ("export function f<T extends (a: X) => Z>(x: T)", "")),
    ("func Start(port int) (int, error)", ("func Start(port int)", "(int, error)")),
    ("func (s *Server) Start(port int) error", ("func (s *Server) Start(port int)", "error")),
    ("make -> X", ("make", "X")),
], ids=["a-group-inside-type-parameters", "a-go-result-list", "a-go-receiver", "no-group"])
def test_the_head_and_the_return_are_read_from_the_parameter_group(sig, parts):
    """_signature_parts reads the head and the return from the group _parameters reads, so a `(` inside type
    parameters is not the group and a refusal quotes the head that was compared."""
    assert mod._signature_parts(sig) == parts


def test_a_group_inside_type_parameters_states_no_return_type():
    """A `(` inside the type parameters is no group, so a form with no return after its group states none, and a
    refusal quotes each head up to the group's `)`."""
    entry = {"documented_sig": "export function f<T extends (a: X) => Z>(x: T)",
             "source_sig": "export function f<T extends (a: X) => Z>(x: T): Z", "evidence_line": 19}
    assert mod.contradiction_fact(entry, {}, "src/f.ts", 12) == "the documented signature states no return type"
    _check_parameters("f<T extends (a: X) => Z>(x: T) => R", "f<T extends (a: X) => Z>(x: T, y: U) => R", ".ts",
                      "documented `f<T extends (a: X) => Z>(x: T)`, source `f<T extends (a: X) => Z>(x: T, y: U)`: "
                      "the documented list writes 1 parameter, the source 2")


@pytest.mark.parametrize("documented_sig, source_sig, reason", [
    ("(a: typing.Any) -> X", "(a: Any) -> Y", None),
    ("(a: collections.abc.Sequence[int]) -> X", "(a: Sequence[int]) -> Y", None),
    ("(children: ReactNode) => X", "(children: React.ReactNode) => Y", None),
    ("(a: typing_extensions.Self) -> X", "(a: Self) -> Y", None),
    ("(e: Environment) -> X", "(e: environment.Environment) -> Y", None),
    ('(df: "pd.DataFrame") -> X', "(df: DataFrame) -> Y", None),
    ("(s: ZodType) => X", "(s: z.ZodType) => Y", None),
    ("(a: np.ndarray[Any]) -> X", "(a: ndarray[Any]) -> Y", None),
    ("(a: t.List[int]) -> X", "(a: list[int]) -> Y", None),
    ("(a: models.Foo) -> X", "(a: models.Bar) -> Y",
     "`a` is typed `models.Foo` in the documented list, `models.Bar` in the source"),
    ("(a: models.Foo) -> X", "(a: other.Foo) -> Y",
     "`a` is typed `models.Foo` in the documented list, `other.Foo` in the source"),
    ("(o: Chart.Options) => X", "(o: Axis.Options) => Y", "`o` is typed `Chart.Options`"),
    ("(a: Literal['config.yaml']) -> X", "(a: Literal['settings.yaml']) -> Y", "`a` is typed `Literal['config.yaml']`"),
    ("(a: Literal[Color.RED]) -> X", "(a: Literal['RED']) -> Y", "`a` is typed `Literal[Color.RED]`"),
    ('(a: Literal["a"]) -> X', "(a: Literal['a']) -> Y", None),
    ("(a: 'a.b') => X", "(a: 'c.b') => Y", "`a` is typed `'a.b'` in the documented list, `'c.b'` in the source"),
    ("(cb: (n: React.ReactNode) => void) => X", "(cb: (n: ReactNode) => void) => Y", None),
    ("(cb: (e: env.Environment) => void) => X", "(cb: (e: Environment) => void) => Y",
     "`cb` is typed `(e:env.Environment)=>void`"),
    ("(p: std::path::PathBuf) -> X", "(p: PathBuf) -> Y", "`p` is typed `std::path::PathBuf`"),
    ("(a: Optional[int]) -> X", "(a: int | None) -> Y", None),
    ("(a: Union[int, None]) -> X", "(a: int | None) -> Y", None),
    ("(a: Optional[int]) -> X", "(a: str | None) -> Y", "`a` is typed `Optional[int]`"),
    ("(a: Union[A, B]) -> X", "(a: A | B) -> Y", None),
    ("(a: B | A) -> X", "(a: A | B) -> Y", None),
    ("(a: str / list[str] / None) -> X", "(a: str | list[str] | None) -> Y", None),
    ("(a: string / number) => X", "(a: number | string) => Y", None),
    ("(a: list[str / int]) -> X", "(a: list[int | str]) -> Y", None),
    ("(a: str / None, /) -> X", "(a: str | None, /) -> Y", None),
    ("(a: str / None) -> X", "(a: int | None) -> Y",
     "`a` is typed `str/None` in the documented list, `int|None` in the source"),
    ("(a: Literal['x/y']) -> X", "(a: Literal['y/x']) -> Y", "`a` is typed `Literal['x/y']`"),
    ("(a: Annotated[int, 'a/b']) -> X", "(a: Annotated[int, 'b/a']) -> Y", "`a` is typed `Annotated[int,'a/b']`"),
    ("(a: 'x/y') => X", "(a: 'x' | 'y') => Y", "`a` is typed `'x/y'` in the documented list"),
    ("(a: Pydantic BaseModel) -> X", "(a: BaseModel) -> Y", "`a` is typed `Pydantic BaseModel`"),
    ("(a: List[int]) -> X", "(a: list[int]) -> Y", None),
    ("(a: Dict[str, int]) -> X", "(a: dict[str, int]) -> Y", None),
    ("(a: Tuple[int, str]) -> X", "(a: tuple[int, str]) -> Y", None),
    ("(a: Set[int]) -> X", "(a: set[int]) -> Y", None),
    ("(a: FrozenSet[int]) -> X", "(a: frozenset[int]) -> Y", None),
    ("(a: Type[T]) -> X", "(a: type[T]) -> Y", None),
    ("(a: List[int]) -> X", "(a: list[str]) -> Y", "`a` is typed `List[int]`"),
    ("(a: Dict) -> X", "(a: dict) -> Y", None),
    ("(a: (int | None)) -> X", "(a: int | None) -> Y", None),
    ('(a: "Node") -> X', "(a: Node) -> Y", None),
    ("(a: Array<T>) => X", "(a: T[]) => Y", None),
    ("(a: ReadonlyArray<T>) => X", "(a: readonly T[]) => Y", None),
    ("(a: Array<T>) => X", "(a: readonly T[]) => Y", "`a` is typed `Array<T>`"),
    ("(a: dict) -> X", "(a: dict[str, Any]) -> Y", None),
    ("(a: dict[str, Any]) -> X", "(a: dict) -> Y", None),
    ("(a: list[dict]) -> X", "(a: list[dict[str, Any]]) -> Y", None),
    ("(a: dict[str, int]) -> X", "(a: dict[str, str]) -> Y", "`a` is typed `dict[str,int]`"),
    ("(schema: VectorSchemaProvider) -> X", "(schema: VectorSchemaProvider | MultiVectorSchemaProvider) -> Y", None),
    ("(schema: A | B) -> X", "(schema: A) -> Y", "`schema` is typed `A|B` in the documented list, `A` in the source"),
    ("(a: T) -> X", "(a: U) -> Y", "`a` is typed `T` in the documented list, `U` in the source"),
], ids=["a-typing-prefix", "a-collections-abc-prefix", "a-react-prefix", "a-typing-extensions-prefix",
        "a-module-the-source-imports", "a-module-alias-in-a-forward-reference", "a-namespace-import",
        "a-module-alias-before-type-arguments", "a-module-alias-of-typing", "another-final-name-is-compared",
        "two-paths-to-one-final-name-are-compared", "two-namespaces-to-one-final-name-are-compared",
        "a-literal-string-is-no-path", "a-literal-member-is-no-forward-reference", "a-literal-string-in-either-quote",
        "a-string-literal-type-is-no-path", "a-react-prefix-inside-a-callable",
        "a-module-path-inside-a-callable-is-compared", "a-rust-path-is-compared", "optional-and-a-none-union", "union-with-none", "optional-of-another-type", "union-and-a-bar",
        "a-union-in-any-order", "a-slash-union", "a-slash-union-in-ts", "a-slash-union-in-type-arguments",
        "a-slash-union-beside-the-positional-only-marker", "a-slash-union-of-another-type",
        "a-slash-in-a-string-is-no-union", "a-slash-in-a-quoted-argument-is-no-union",
        "a-slash-in-a-string-literal-type-is-no-union",
        "a-type-written-as-a-description-is-compared-as-its-text",
        "typing-list", "typing-dict", "typing-tuple", "typing-set", "typing-frozenset",
        "typing-type", "a-list-of-another-type", "a-bare-typing-alias", "a-parenthesized-union",
        "a-forward-reference", "array-and-brackets",
        "readonly-array-and-readonly-brackets", "an-array-is-no-readonly-array", "type-arguments-the-form-leaves-out",
        "type-arguments-the-source-leaves-out", "nested-type-arguments-left-out", "type-arguments-both-write-differ",
        "a-documented-member-of-the-source-s-union", "a-documented-union-wider-than-the-source-s",
        "a-renamed-type-variable"])
def test_types_both_sides_write_are_compared_by_the_rules_equivalent_spellings(documented_sig, source_sig, reason):
    """A type both sides write is compared as Equivalent spellings and Annotations read it: a type's name by its
    final name, with or without the module or namespace path it is written through on one side (#999: `typing.`,
    `typing_extensions.`, `environment.`, `z.`, `np.`, in a quoted forward reference too), while two different
    paths stay two names, a `Literal[...]` argument is a value (a string in either quote alike) and a string literal
    type is no path, and a type read as one text (a callable's arrow) drops only a `typing.`, `collections.abc.` or
    `React.` prefix, so another module path there, like a Rust `::` path, stays a difference; `Optional` and
    `Union` against `|`, a union in any order, `typing`'s aliases against the builtins, a quoted forward reference, `Array<T>` against
    `T[]` and `ReadonlyArray<T>` against `readonly T[]`, and type arguments one side leaves out; a documented type
    that names some of the source's union members agrees, one wider than the source's does not, and a renamed type
    variable stays a difference. #1003: a `/` between types is a `|`, as a table's Type cell writes a union, in type
    arguments and beside a positional-only `/` marker too, but not inside a string, and a type written as a
    description (`Pydantic BaseModel`) is compared as its text, on the strict side."""
    _check_parameters(documented_sig, source_sig, ".ts" if "=>" in documented_sig else ".py", reason)


@pytest.mark.parametrize("documented_sig, source_sig, extension, reason", [
    ("(pageSize?: string) => X", "(pageSize = 20) => Y", ".ts",
     "`pageSize` is typed `string` in the documented list, `number` in the source"),
    ("(pageSize?: number) => X", "(pageSize = 20) => Y", ".ts", None),
    ("(sep?: number) => X", '(sep = ", ") => Y', ".js", "`number` in the documented list, `string` in the source"),
    ("(s?: string) => X", "(s = `x${y}`) => Y", ".tsx", None),
    ("(flag?: boolean) => X", "(flag = true) => Y", ".mjs", None),
    ("(n?: bigint) => X", "(n = 123n) => Y", ".ts", None),
    ("(n?: number) => X", "(n = 123n) => Y", ".ts", "`bigint` in the source"),
    ("(page_size: str = 'a') -> X", "(page_size=20) -> Y", ".py", None),
], ids=["a-number-literal-refuses", "a-number-literal-agrees", "a-string-literal", "a-template-literal",
        "a-boolean-literal", "a-bigint-literal", "a-bigint-is-no-number", "no-literal-type-in-python"])
def test_a_ts_js_literal_default_has_its_literal_s_type(documented_sig, source_sig, extension, reason):
    """In a TS/JS file a source parameter with no type and a literal default has that literal's type (a number,
    a string or template literal, a boolean, a bigint), as Annotations says, so a documented type that differs
    from it refuses the tag; in Python a default gives no type."""
    _check_parameters(documented_sig, source_sig, extension, reason)


SEARCH = "async def search(query_text: str, node_name: list[str] | None = None, top_k: int = 10) -> list"


@pytest.mark.parametrize("documented_sig, reason", [
    ("search(node_name=...) -> X", None),
    ("search(node_name=\u2026) -> X", None),
    ("search(query_text, node_name=...) -> X", None),
    ("search(top_k=..., node_name=...) -> X", None),
    ("search(node_type=...) -> X", "`node_type` is not a source parameter"),
    ("search(node_name=x) -> X", "the documented list writes 1 parameter, the source 3 parameters"),
    ("search(query_text: str, node_name: list[str] = ...) -> X",
     "the documented list writes 2 parameters, the source 3 parameters"),
    ("search(query_text, node_name=..., top_k=5) -> X", None),
    ("search(node_name=..., top_k=5) -> X", None),
], ids=["an-ellipsis-value", "a-unicode-ellipsis-value", "beside-a-positional-argument", "two-in-another-order",
        "a-name-the-source-lacks", "a-real-value-is-still-a-default", "a-typed-default-is-a-default",
        "beside-a-real-value", "a-real-value-and-no-required-argument"])
def test_an_ellipsis_written_as_an_argument_s_value_is_never_a_value(documented_sig, reason):
    """OMS cognee 1.6.14: `search(node_name=...)` flipped judges, read once as an elision and once as the value of
    `node_name` in a call that leaves out the required `query_text` (2 Critical and 2 High on unchanged text). A
    bare ellipsis is never a value: in a list with no type, a call's, the member is passed by name and the list
    claims nothing about the parameters it does not show. A call's `name=value` beside it passes a value and claims
    no optionality, so no member's optionality is compared (PR 1383 round 1: `node_name` read as required against
    the source's optional one turned a match into a mismatch). In a typed signature `= ...` stays a default."""
    assert mod._parameter_difference(documented_sig, SEARCH, ".py") == reason


@pytest.mark.parametrize("documented_sig, source_sig", [
    ("f(a, b=..., c=0) -> X", "def f(a, b=None, c=0) -> Y"),
    ("f(a, b=..., c=0, ...) -> X", "def f(a, b=None, c=0, d=1) -> Y"),
    ("ChromaDB(collection_name, ..., tenant=..., database=..., hnsw_config=None) -> X",
     "def __init__(self, collection_name: str, client=None, tenant: str = 'default', database: str = 'default', "
     "hnsw_config: dict | None = None) -> Y"),
], ids=["an-elided-value-beside-a-real-one", "and-an-ellipsis-member", "an-oms-chromadb-call"])
def test_an_elided_value_beside_a_real_one_compares_no_optionality(documented_sig, source_sig):
    """PR 1383 round 1 (D1): before the elision rule these calls matched, a `name=...` read as a default beside
    the real one, so a list claiming every member optional matched the source's optional parameters. Read as
    passed, the elided member must not then be compared as required against the source's optional one."""
    assert mod._parameter_difference(documented_sig, source_sig, ".py") is None


@pytest.mark.parametrize("documented_sig, source_sig, extension, reason", [
    ("(a) -> X", "(a, b=1) -> Y", ".py", None),
    ("(a) -> X", "(a, b) -> Y", ".py", "the required source parameter `b` is left out"),
    ("(a, b) -> X", "(a) -> Y", ".py", "`b` is not a source parameter"),
    ("(b, a) -> X", "(a, b) -> Y", ".py", "`a` comes before `b` in the source, after it in the documented list"),
    ("(str, end) => X", "(str: string, start?: number, end?: number) => Y", ".ts",
     "the optional `start`, left out before `end`, shifts a caller's positions in a `.ts` file"),
    ("(s, end) -> X", "(s: str, start: int = 0, end: int = -1) -> Y", ".py", None),
    ("(a, b, c) -> X", "(a, *, c, b) -> Y", ".py", None),
    ("(a, *args, c, b) -> X", "(a, *args, b, c) -> Y", ".py", None),
    ("(tasks, data, ...) -> X", "(tasks, data, dataset, user=None) -> Y", ".py", None),
    ("(tasks, …) -> X", "(tasks, data, dataset) -> Y", ".py", None),
    ("(...) -> X", "(tasks, data) -> Y", ".py", None),
    ("(tasks, other, ...) -> X", "(tasks, data, dataset) -> Y", ".py", "`other` is not a source parameter"),
    ("(data, tasks, ...) -> X", "(tasks, data) -> Y", ".py", "`tasks` comes before `data` in the source"),
    ("(tasks: str, ...) -> X", "(tasks: list[Task], data) -> Y", ".py", "`tasks` is typed `str`"),
    ("(...items) => X", "(...rest) => Y", ".ts", "`...items` is not a source parameter"),
    ("Settings(**config) -> X", "(self, host: str, port: int) -> Y", ".py", "`**config` is not a source parameter"),
    ("(a: int) -> X", "(a: int, b: int = 1) -> Y", ".py", "the documented list writes 1 parameter, the source 2"),
], ids=["bare-names-leave-out-an-optional", "bare-names-leave-out-a-required", "bare-names-write-one-too-many",
        "bare-names-out-of-order", "a-positional-shift-in-ts", "no-positional-shift-in-python",
        "positional-names-against-keyword-only", "by-name-after-args", "an-ellipsis", "a-unicode-ellipsis",
        "an-ellipsis-alone", "an-ellipsis-with-a-name-the-source-lacks", "an-ellipsis-out-of-order",
        "an-ellipsis-with-a-typed-member-that-differs", "a-rest-is-no-ellipsis",
        "a-call-s-unpacking-is-still-refused", "a-typed-list-claims-to-be-complete"])
def test_a_form_that_claims_no_complete_list_need_not_write_every_parameter(documented_sig, source_sig, extension,
                                                                            reason):
    """Reading a form: a list of bare names need not write an optional source parameter, but each name it writes
    must be one, in the source's order (by name alone after a `*` marker), and it may not leave out a required one,
    nor, in a language without keyword arguments, an optional one before a name it writes. A list holding an
    ellipsis claims nothing about what it stands for; the members it writes are still checked. A TS/JS rest is no
    ellipsis, and a list that writes a type, a default or a `?` must write every parameter. A Python call's
    `**config` is read as a `**kwargs` the source must declare (#1024), on the strict side, where the rules read
    it as passing `host` and `port`."""
    _check_parameters(documented_sig, source_sig, extension, reason)


@pytest.mark.parametrize("documented_sig, source_sig, extension, reason", [
    ("log(name): String", "fun log(name: String, vararg args: Any): Any", ".kt", None),
    ("log(name, vararg args): String", "fun log(name: String, vararg args: Any): Any", ".kt", None),
    ("log(name): String", "fun log(name: String, level: Int): Any", ".kt",
     "the required source parameter `level` is left out"),
    ("f(): X", "X f(...)", ".cpp", None),
    ("(...) -> X", "(a, b) -> Y", ".py", None),
], ids=["a-kotlin-vararg-left-out", "a-kotlin-vararg-written", "a-required-kotlin-parameter-left-out",
        "a-c-plus-plus-variadic-left-out", "a-documented-ellipsis-still-stands-for-members"])
def test_another_language_s_variadic_is_optional_to_a_list_of_bare_names(documented_sig, source_sig, extension,
                                                                          reason):
    """Coherence review of #1023: Difference tags make a Kotlin `vararg` and a C or C++ `...` optional, so a list
    of bare names may leave either out, but the scorer read `vararg args` as one required name and a source's `...`
    as a required member, so an annotation-contradicted mismatch on such a form failed its parameter fact and
    stayed Critical where the rules grade it Info. Both are now optional, while a required Kotlin parameter left
    out still fails and a documented `...` still stands for the members it does not show."""
    _check_parameters(documented_sig, source_sig, extension, reason)
    vararg = mod._parameters("fun log(name: String, vararg args: Any)", ".kt")[1]
    assert (vararg["name"], vararg["type"], vararg["variadic"], vararg["optional"]) == ("vararg args", "Any", True,
                                                                                        False)
    fact = mod.contradiction_fact({"documented_sig": "log(name): String", "evidence_line": 3,
                                   "source_sig": "fun log(name: String, vararg args: Any): Any"},
                                  {"params": ["name"], "return_type": "String"}, "src/Log.kt", 1)
    assert fact is None and mod.grade(mod.CONTRADICTED, "src/Log.kt", {"params": ["name"]}, contradiction=fact) == (
        "Info")


@pytest.mark.parametrize("documented_sig, source_sig, extension, reason", [
    ("get(key) -> X", "def get(self, key) -> Y", ".py", None),
    ("get(self, key) -> X", "def get(self, key) -> Y", ".py", None),
    ("(self, a) -> X", "def f(a) -> Y", ".py", "`self` is not a source parameter"),
    ("(self: Self, a: int) -> X", "def f(a: int) -> Y", ".py", "the documented list writes 2 parameters, the source 1"),
    ("len(&self) -> usize", "fn len(&self) -> usize", ".rs", None),
    ("create(name) -> X", "def create(cls, name) -> Y", ".py", None),
    ("get(key) -> X", "def get(self, key, other) -> Y", ".py", "the required source parameter `other` is left out"),
    ("len() -> usize", "fn len(&self) -> usize", ".rs", None),
    ("push(x: T) -> ()", "fn push(&mut self, x: T)", ".rs", None),
    ("into_inner() -> T", "fn into_inner(mut self) -> T", ".rs", None),
    ("(x: number) => X", "function f(this: Window, x: number): Y", ".ts", None),
], ids=["self", "self-on-both-sides", "a-documented-self-the-source-lacks", "a-typed-documented-self",
        "rust-ref-self-on-both-sides", "cls", "self-and-a-required-parameter-left-out", "rust-ref-self",
        "rust-ref-mut-self", "rust-mut-self", "a-ts-this-parameter"])
def test_a_leading_receiver_is_dropped_where_the_source_writes_one(documented_sig, source_sig, extension, reason):
    """A leading `self`, `cls`, `&self`, `&mut self`, `mut self` or TS `this: T` the source writes is dropped, so a
    method documented without its receiver keeps the tag; the documented list's own is dropped only when the
    source leads with one too, so a documented `self` the source does not take is a parameter it lacks. The
    parameters after it are still compared."""
    _check_parameters(documented_sig, source_sig, extension, reason)


@pytest.mark.parametrize("documented_sig, source_sig, reason", [
    ("(width: int, height: int) -> X", "def f(height: int, width: int) -> Y",
     "parameter 1 is `width` in the documented list, `height` in the source"),
    ("(a: int, *, key: str) -> X", "def f(a: int, *, key: int) -> Y",
     "`key` is typed `str` in the documented list, `int` in the source"),
    ("(a: int, *, kee: int) -> X", "def f(a: int, *, key: int) -> Y",
     "`kee`, written after a `*` marker, is not a source parameter"),
    ("(a: int, b: int, c: int) -> X", "def f(a: int, *, c: int, b: int) -> Y", None),
    ("(a: int, *, b: int, b: int) -> X", "def f(a: int, *, b: int, c: int) -> Y", "a parameter is written twice"),
], ids=["swapped-in-order", "a-keyword-only-type", "a-keyword-only-name", "positional-against-keyword-only",
        "a-name-written-twice"])
def test_a_list_that_claims_to_be_complete_is_paired_in_order_then_by_name(documented_sig, source_sig, reason):
    """A typed list pairs its parameters with the source's in order up to the first either writes after a `*`
    marker, then by name: two typed parameters swapped differ at their position, a keyword-only parameter differs
    by its type or its name, positional parameters pair with keyword-only ones by name, and a name written twice
    after the marker is a difference."""
    _check_parameters(documented_sig, source_sig, ".py", reason)


@pytest.mark.parametrize("documented_sig, source_sig, extension, reason", [
    ("(kind: string) => X", "(kind: 'string') => Y", ".ts",
     "`kind` is typed `string` in the documented list, `'string'` in the source"),
    ('(a: "Node") => X', "(a: Node) => Y", ".ts", '`a` is typed `"Node"`'),
    ('(a: "Node") -> X', "(a: Node) -> Y", ".py", None),
    ("(kind: 'string') => X", "(kind: 'string') => Y", ".ts", None),
], ids=["a-ts-string-literal-type", "a-ts-quoted-type", "a-python-forward-reference", "the-same-literal-type"])
def test_a_quoted_type_is_a_forward_reference_only_outside_ts_js(documented_sig, source_sig, extension, reason):
    """Outside TS/JS a quoted type is a forward reference to the type it quotes; in a TS/JS file it is a string
    literal type, so it differs from the type its text names."""
    _check_parameters(documented_sig, source_sig, extension, reason)


def test_a_less_than_after_a_space_nests_no_parameter():
    """A `<` after a space is an operator, so a comparison in a default does not swallow the comma before a
    generic parameter: the documented bare names find both source parameters."""
    _check_parameters("(a, b) => X", "(a: boolean = x < y, b: Map<string, number>) => Y", ".ts", None)
    _check_parameters("(a, c) => X", "(a: boolean = x < y, b: Map<string, number>) => Y", ".ts",
                      "`c` is not a source parameter")


FETCH_FULL = {"name": "fetch", "kind": "function",
              "params": "url: str, method: str = 'GET', timeout: float | None = None, retries: int = 0",
              "return_type": "Response", "description": "Fetches."}
FETCH_SHARED = {"name": "fetch", "kind": "function", "params": "each takes timeout=None, retries=0; url, method='GET'",
                "return_type": "Response", "signature_form": "partial", "description": "Fetches."}
FETCH_SURFACE = [{"name": "fetch", "kind": "function", "file": "pkg/http.py", "line": 3,
                  "signatureLine": "def fetch(url, method='GET', timeout=None, retries=0, verify=True) -> Response:",
                  "origin": "extraction"}]


def test_a_partial_form_in_the_shared_text_shape_keeps_its_label():
    """A name with two forms, its second a partial form in the shared-text shape (inventory-contract.md: the
    shared text, `; `, then its own members): an `omitted-optional` mismatch reported for that form, quoting its
    text with its return, is graded by that form's label, an Info `Partial signature`, with no warning that the
    mismatch quotes another form. A `;` in a form is read as written."""
    mismatch = {"name": "fetch", "line": 3, "form": 1, "difference": "omitted-optional",
                "documented_sig": "each takes timeout=None, retries=0; url, method='GET' -> Response",
                "source_sig": "def fetch(url, method='GET', timeout=None, retries=0, verify=True) -> Response",
                "issue": "leaves out the optional 'verify'"}
    out = mod.score([FETCH_FULL, FETCH_SHARED], ["fetch"], FETCH_SURFACE,
                    [{"file": "pkg/http.py", "signature_mismatches": [mismatch]}])
    assert [m["severity"] for m in out["mismatches"]] == ["Info"], out["warnings"]
    assert [g["title"] for g in out["gapRecords"]] == ["Partial signature: fetch (form 2 of 2)"]
    assert not any("whose text its `documented_sig` is not" in w for w in out["warnings"]), out["warnings"]


def test_an_entry_in_the_shared_text_shape_is_valid_and_planned_whole(tmp_path):
    """validate-inventory.py accepts an entry whose `params` is the shared-text shape the contract gives, and
    `plan` hands the judge the whole text as the check's documented form, shared text included."""
    shared = "each with the base fields id, scope=Scope(); content, title=None"
    response = _write(tmp_path / "inventory-response.txt", {"exports": [
        {"name": "Note", "kind": "class", "params": shared, "description": "A note.", "at": "SKILL.md:1"}],
        "references": [], "cross_check_mismatches": []})
    inventory = tmp_path / "inventory.json"
    proc = subprocess.run([sys.executable, str(SCRIPTS / "validate-inventory.py"), "--input", response,
                           "--output", str(inventory)], capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0 and json.loads(proc.stdout)["valid"] is True, proc.stdout + proc.stderr
    surface = _write(tmp_path / "surface.json", {"exports": [
        {"name": "Note", "kind": "class", "file": "pkg/notes.py", "line": 5, "signatureLine": "class Note(Record):",
         "origin": "extraction"}], "sets": {"all": ["Note"]}})
    proc = _run("plan", "--inventory", str(inventory), "--surface", surface)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    [group] = json.loads(proc.stdout)["files"]
    assert [check["documented"] for check in group["checks"]] == [{"params": shared}]


def test_without_a_source_root_only_the_line_order_is_checked(tmp_path):
    """No --source-root: a line after the declaration and before the next one is the one line fact checked, so a
    line that holds no `return` still grades Info, while one before the declaration, or the declaration line
    itself (only the file can show its expression body), stays Critical."""
    proc, _ = _contradiction_run(tmp_path, {**CONTRADICTED, "evidence_line": 15}, source_root=False)
    assert [m["severity"] for m in json.loads(proc.stdout)["mismatches"]] == ["Info"]
    for line, fact in ((5, "evidence_line 5 is before the declaration"),
                       (12, "evidence_line 12 is the declaration line, which only --source-root can check")):
        proc, _ = _contradiction_run(tmp_path, {**CONTRADICTED, "evidence_line": line}, source_root=False)
        out = json.loads(proc.stdout)
        assert [m["severity"] for m in out["mismatches"]] == ["Critical"]
        assert any(fact in w for w in out["warnings"]), out["warnings"]


@pytest.mark.parametrize("line, returns", [
    ("  return x;", True),
    ("    return", True),
    ("return start(port)", True),
    ("  callback: () => void,", False),
    ("  type F = () => void;", False),
    ("    Some(x) => x,", False),
    ('  log("return value")', False),
    ("  x = 1  # return later", False),
    ("  if (ok) return x;", False),
    ("  // return x", False),
    ('  "return x"', False),
    ("  generator.return(x);", False),
    ("  returns = x", False),
    ("  return_value = x", False),
    ("  startServer(port);", False),
    ("", False),
], ids=["return", "a-bare-return", "unindented", "a-callback-parameter", "a-type-arrow", "a-match-arm", "a-string",
        "a-comment-after-code", "a-return-after-code", "a-line-comment", "a-string-line", "a-method-named-return",
        "a-longer-name", "a-name-starting-with-return", "an-arrow-body-on-a-later-line", "blank"])
def test_a_line_after_the_declaration_returns_only_when_it_starts_with_return(line, returns):
    """A body line returns only when its text starts with the `return` keyword: a type arrow, a callback parameter,
    a match arm, a string or a comment never does, nor does an arrow's expression body on a line of its own."""
    lines = ["export const make = (port: number) =>", line]
    assert mod._returns(lines, 2, 1) is returns


@pytest.mark.parametrize("line, returns", [
    ("export const make = (port: number) => startServer(port);", True),
    ("export const make = async (port: number): Promise<Stop> => startServer(port);", True),
    ("const make = <T,>(port: T): Stop => startServer(port)", True),
    ("export default (port) => startServer(port);", True),
    ("def make(port: int) -> Stop: return start(port)", True),
    ("async def make(port): return await start(port)", True),
    ("export const make = (port: number) => {", False),
    ("export const make = (port: number) =>", False),
    ("type F = () => void;", False),
    ("export type F = (port: number) => Stop;", False),
    ("  callback: () => void,", False),
    ("    Some(x) => x,", False),
    ("def make(port: int) -> Stop:", False),
    ("def make(port: int) -> Stop: pass  # return later", False),
    ("function make(port) {", False),
    ("fun make(port: Int) = start(port)", False),
], ids=["an-arrow", "an-async-arrow", "a-generic-arrow", "a-default-arrow", "a-one-line-def", "an-async-def",
        "an-arrow-block", "an-arrow-body-on-the-next-line", "a-type-arrow", "an-exported-type-arrow",
        "a-callback-parameter", "a-match-arm", "a-def", "a-def-with-another-body", "a-function-block",
        "a-kotlin-expression-body"])
def test_the_declaration_line_returns_only_with_its_own_expression_body(line, returns):
    """The declaration line itself returns when its expression body follows its parameters there: an arrow
    function's `=> expr` or a Python `def ...: return x`. A block body, a type arrow, a callback parameter, a match
    arm or another language's expression body does not."""
    assert mod._returns([line], 1, 1) is returns


ONE_LINERS = {
    "arrow": ("src/make.ts", "export const make = (port: number): Stop => startServer(port);",
              "(port: number) => Server", "(port: number) => Stop"),
    "def": ("pkg/make.py", "def make(port: int) -> Server: return start_server(port)",
            "(port: int) -> Server", "(port: int) -> Stop"),
}


@pytest.mark.parametrize("kind", list(ONE_LINERS))
def test_a_one_line_declaration_whose_body_returns_the_documented_type_is_info(tmp_path, kind):
    """A one-line arrow or `def` returns on its declaration line, so `evidence_line` may be that line, once
    --source-root shows the expression body after the parameters."""
    file, text, source_sig, documented_sig = ONE_LINERS[kind]
    entry = {"name": "make", "kind": "function", "params": "port", "return_type": "Stop"}
    record = {"name": "make", "kind": "function", "file": file, "line": 1, "signatureLine": text,
              "origin": "extraction"}
    mismatch = {"name": "make", "line": 1, "source_sig": source_sig, "documented_sig": documented_sig,
                "issue": "the annotation says Server; the body returns a Stop", "difference": "annotation-contradicted",
                "evidence_line": 1}
    proc, gaps = _contradiction_run(tmp_path, mismatch, text + "\n", entry=entry, surface_records=[record], file=file)
    out = json.loads(proc.stdout)
    assert [m["severity"] for m in out["mismatches"]] == ["Info"], out["warnings"]
    assert [g["title"] for g in json.loads(gaps.read_text(encoding="utf-8"))] == ["Annotation contradicted: make"]


@pytest.mark.parametrize("line, evidence, severity", [(30, 33, "Info"), (12, 33, "Critical")],
                         ids=["the-later-declaration", "the-earlier-declaration"])
def test_a_name_declared_twice_in_one_file_is_checked_at_the_declaration_the_mismatch_names(tmp_path, line, evidence,
                                                                                          severity):
    """Of two records of the name in the mismatch's file, the closest at or before its `line` is the declaration,
    and the other bounds it: a `return` after the second declaration belongs to it, not to the first."""
    lines = [f"# line {n}" for n in range(1, 40)]
    lines[11], lines[29], lines[32] = VIZ_LINES[11], VIZ_LINES[11], VIZ_LINES[18]
    records = [VIZ_SURFACE["exports"][0], {**VIZ_SURFACE["exports"][0], "line": 30}]
    proc, _ = _contradiction_run(tmp_path, {**CONTRADICTED, "line": line, "evidence_line": evidence},
                                 "\n".join(lines) + "\n", surface_records=records)
    out = json.loads(proc.stdout)
    assert [(m["line"], m["severity"]) for m in out["mismatches"]] == [(line, severity)]
    if severity == "Critical":
        assert any("evidence_line 33 is not before the next declaration in the file, at line 30" in w
                   for w in out["warnings"]), out["warnings"]


def test_a_name_declared_in_two_files_is_checked_at_the_mismatch_file(tmp_path):
    """A check with candidates: the mismatch found at the second file is checked at that file's declaration (line
    40), not at the first file's (line 50), and against that file's text."""
    other = "cognee/api/v2/visualize.py"
    lines = [f"# line {n}" for n in range(1, 50)]
    lines[39], lines[42] = VIZ_LINES[11], VIZ_LINES[18]
    records = [{**VIZ_SURFACE["exports"][0], "line": 50}, {**VIZ_SURFACE["exports"][0], "file": other, "line": 40}]
    proc, _ = _contradiction_run(tmp_path, {**CONTRADICTED, "line": 40, "evidence_line": 43},
                                 "\n".join(lines) + "\n", surface_records=records, file=other)
    out = json.loads(proc.stdout)
    assert [(m["file"], m["severity"]) for m in out["mismatches"]] == [(other, "Info")], out["warnings"]


def test_a_file_outside_the_source_root_is_never_read(tmp_path):
    """A mismatch whose file leaves --source-root (`../outside.py`) is not checked there, even when that file holds
    the `return`."""
    _write(tmp_path / "outside.py", VIZ_TEXT)
    proc, _ = _contradiction_run(tmp_path, CONTRADICTED, None, file="../outside.py",
                                 surface_records=[{**VIZ_SURFACE["exports"][0], "file": "../outside.py"}])
    out = json.loads(proc.stdout)
    assert [m["severity"] for m in out["mismatches"]] == ["Critical"]
    assert any("evidence_line 19 is in no readable file under --source-root" in w for w in out["warnings"])


@pytest.mark.parametrize("newline", ["\r\n", "\r"], ids=["crlf", "cr-only"])
def test_lines_are_counted_whatever_ends_them(tmp_path, newline):
    """A CRLF or a CR-only file has its `return` at the line an editor shows."""
    proc, _ = _contradiction_run(tmp_path, CONTRADICTED, newline.join(VIZ_LINES) + newline)
    out = json.loads(proc.stdout)
    assert [m["severity"] for m in out["mismatches"]] == ["Info"], out["warnings"]


def test_the_declaration_line_falls_back_to_the_mismatch_line():
    """With no surface record of the name at the mismatch's file (a fallback scan's name), the declaration line is
    the mismatch's own `line`; with records there but none at or before it, the first record's."""
    out = mod.score([VIZ], ["visualization_server"], VIZ_SURFACE["exports"],
                    [{"file": VIZ_FILE, "signature_mismatches": [{**CONTRADICTED, "line": 3, "evidence_line": 9}]}])
    assert [m["severity"] for m in out["mismatches"]] == ["Critical"], "line 9 is before the record's line 12"
    out = mod.score([VIZ], ["visualization_server"], [],
                    [{"file": VIZ_FILE, "exports_found": ["visualization_server"],
                      "signature_mismatches": [{**CONTRADICTED, "line": 3, "evidence_line": 9}]}])
    assert [m["severity"] for m in out["mismatches"]] == ["Info"]


def test_a_source_root_that_is_no_folder_exits_1_before_the_results_are_read(tmp_path):
    """A bad --source-root is refused (exit 1) before any result is read, so a result that breaks the schema does
    not turn it into exit 2."""
    inventory = _write(tmp_path / "inventory.json", {"exports": [VIZ], "cross_check_mismatches": []})
    surface = _write(tmp_path / "surface.json", VIZ_SURFACE)
    bad = _write(tmp_path / "bad.txt", "not json")
    for root in (str(tmp_path / "absent"), ""):
        proc = _run("score", "--inventory", inventory, "--surface", surface, "--source-root", root, "--results", bad)
        assert proc.returncode == 1 and "--source-root" in proc.stderr and proc.stdout == ""


# --------------------------------------------------------------------------
# the declaration a check reads (#781) and zero-argument entries (#794)
# --------------------------------------------------------------------------

DEFINE_MAIN = {"name": "defineMain", "kind": "function", "params": "config: StorybookConfig",
               "return_type": "StorybookConfig", "description": "Types the main config."}
ANGULAR = "code/frameworks/angular/src/node/index.ts"
REACT_VITE = "code/frameworks/react-vite/src/node/index.ts"
NAMESAKES = {"exports": [
    {"name": "defineMain", "kind": "function", "file": ANGULAR, "line": 3,
     "signatureLine": "export function defineMain(config: AngularConfig): AngularConfig {", "origin": "extraction"},
    {"name": "defineMain", "kind": "function", "file": REACT_VITE, "line": 3,
     "signatureLine": "export function defineMain(config: StorybookConfig): StorybookConfig {",
     "origin": "extraction"},
], "sets": {"all": ["defineMain"]}}


@pytest.mark.parametrize("tree", [
    {"SKILL.md": f"# Demo\n\n`defineMain(config)` types the main config [AST:{REACT_VITE}:L3].\n"},
    {"SKILL.md": "# Demo\n\nSee references.\n",
     "references/deep/frameworks.md": f"## defineMain\n\n[SRC:./{REACT_VITE}:L3-L9]\n\nTypes the config.\n"},
], ids=["skill-md", "a-heading-then-its-citation"])
def test_the_check_is_planned_at_the_declaration_the_skill_cites(tmp_path, tree):
    """#781 (storybook): the surface records `defineMain` in two framework packages, and angular's sorts first.
    The skill cites react-vite's, so the judge reads react-vite's declaration and no other."""
    for rel, text in tree.items():
        _write(tmp_path / "skill" / rel, text)
    inventory = _write(tmp_path / "inventory.json", {"exports": [DEFINE_MAIN], "cross_check_mismatches": []})
    surface = _write(tmp_path / "surface.json", NAMESAKES)
    proc = _run("plan", "--inventory", inventory, "--surface", surface, "--skill-dir", str(tmp_path / "skill"))
    assert proc.returncode == 0, proc.stderr
    plan = json.loads(proc.stdout)
    assert plan["compared"] == 1
    assert plan["files"] == [{"file": REACT_VITE, "checks": [{
        "name": "defineMain", "line": 3,
        "signatureLine": "export function defineMain(config: StorybookConfig): StorybookConfig {",
        "documented": {"params": "config: StorybookConfig", "return_type": "StorybookConfig"}}]}]


COMPOSE = {"name": "composeStories", "kind": "function", "params": "csfExports, projectAnnotations?",
           "return_type": "ComposedStories"}
REACT = "code/renderers/react/src/portable-stories.tsx"
VUE = "code/renderers/vue3/src/portable-stories.ts"
COMPOSE_RECORDS = [
    {"name": "composeStories", "kind": "function", "file": VUE, "line": 12,
     "signatureLine": "export function composeStories<T>(csfExports: T, projectAnnotations?: Annotations) {",
     "origin": "extraction"},
    {"name": "composeStories", "kind": "function", "file": REACT, "line": 40,
     "signatureLine": "export function composeStories<T>(csfExports: T, projectAnnotations?: Annotations) {",
     "origin": "extraction"},
]
CANDIDATES = [{"file": REACT, "line": 40, "signatureLine": COMPOSE_RECORDS[1]["signatureLine"]},
              {"file": VUE, "line": 12, "signatureLine": COMPOSE_RECORDS[0]["signatureLine"]}]


@pytest.mark.parametrize("skill_md", [
    f"# Demo\n\n`composeStories` for React [AST:{REACT}:L40] and for Vue [AST:{VUE}:L12].\n",
    f"# Demo\n\n`composeStories(csfExports)` composes.\n\nIt returns stories.\n\n`render` [AST:{REACT}:L40]\n",
    None,
], ids=["both-cited", "neither-cited", "no-skill-dir"])
def test_a_check_the_citations_do_not_settle_hands_the_judge_every_candidate(tmp_path, skill_md):
    """Two files cited, none, or no --skill-dir: the check stays at the first record and lists every record
    with a file, for the judge to read each."""
    args = []
    if skill_md is not None:
        _write(tmp_path / "skill" / "SKILL.md", skill_md)
        args = ["--skill-dir", str(tmp_path / "skill")]
    inventory = _write(tmp_path / "inventory.json", {"exports": [COMPOSE], "cross_check_mismatches": []})
    surface = _write(tmp_path / "surface.json", {"exports": COMPOSE_RECORDS, "sets": {"all": ["composeStories"]}})
    proc = _run("plan", "--inventory", inventory, "--surface", surface, *args)
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)["files"] == [{"file": REACT, "checks": [{
        "name": "composeStories", "line": 40, "signatureLine": COMPOSE_RECORDS[1]["signatureLine"],
        "documented": {"params": "csfExports, projectAnnotations?", "return_type": "ComposedStories"},
        "candidates": CANDIDATES}]}]


def test_a_record_with_no_file_never_wins_over_one_with_a_file():
    """A by-eye record with no file (or a blank one) sorted first and sent the check, and its grade, nowhere: the
    record with a file is the planned one, with no candidate, and a rename reported there is graded at it."""
    inventory = [{"name": "helper", "kind": "function", "params": "x: number", "return_type": "number"}]
    surface = [
        {"name": "helper", "kind": "function", "file": None, "line": None, "signatureLine": None, "origin": "metadata"},
        {"name": "helper", "kind": "function", "file": "  ", "line": None, "signatureLine": None, "origin": "per-file"},
        {"name": "helper", "kind": "function", "file": "src/helper.ts", "line": 1,
         "signatureLine": "export function helper(value: number): number {", "origin": "extraction"},
    ]
    assert mod.plan(inventory, ["helper"], surface)["files"] == [{"file": "src/helper.ts", "checks": [{
        "name": "helper", "line": 1, "signatureLine": "export function helper(value: number): number {",
        "documented": {"params": "x: number", "return_type": "number"}}]}]
    out = mod.score(inventory, ["helper"], surface, [{"file": "src/helper.ts", "signature_mismatches": [RENAME]}])
    assert [m["severity"] for m in out["mismatches"]] == ["Low"]


def test_a_mismatch_found_at_a_candidate_is_recorded_there(tmp_path):
    """The judge read both candidates of the check planned at React's file and matched neither: the mismatch it
    gives Vue's `file` is recorded at Vue's declaration, the same one Vue's own result reports, and a rename
    there is graded at Vue's file."""
    inventory = _write(tmp_path / "inventory.json", {"exports": [COMPOSE], "cross_check_mismatches": []})
    surface = _write(tmp_path / "surface.json", {"exports": COMPOSE_RECORDS, "sets": {"all": ["composeStories"]}})
    mismatch = {"name": "composeStories", "line": 12, "source_sig": "(csfExports: T, annotations?: Annotations)",
                "documented_sig": "(csfExports, projectAnnotations?)", "issue": "the second parameter is renamed"}
    at_react = _write(tmp_path / "s1.txt", json.dumps({"file": REACT, "signature_mismatches": [{**mismatch,
                                                                                               "file": VUE}]}))
    at_vue = _write(tmp_path / "s2.txt", json.dumps({"file": VUE, "signature_mismatches": [mismatch]}))
    gaps = tmp_path / "signature-gaps.json"
    proc = _run("score", "--inventory", inventory, "--surface", surface, "--results", at_react, "--results", at_vue,
                "--gaps-output", str(gaps))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads(proc.stdout)
    assert [(m["file"], m["line"], m["severity"]) for m in out["mismatches"]] == [(VUE, 12, "Critical")]
    [gap] = json.loads(gaps.read_text(encoding="utf-8"))
    assert (gap["source"], gap["export"]) == (f"{VUE}:12", "composeStories") and f"`{VUE}:12`" in gap["remediation"]
    renamed = {**mismatch, "file": VUE, "difference": "parameter-name"}
    out = mod.score([COMPOSE], ["composeStories"], COMPOSE_RECORDS,
                    [{"file": REACT, "signature_mismatches": [renamed]}])
    assert [(m["file"], m["severity"]) for m in out["mismatches"]] == [(VUE, "Low")]


def test_an_export_documented_with_no_argument_is_compared(tmp_path):
    """#794: `params` of `""` (the inventory contract's own form) or `[]` with no return type is a signature: both
    are planned, counted and compared, so a component documented as taking nothing is held to its source."""
    inventory = _write(tmp_path / "inventory.json", {"exports": [
        {"name": "noArgs", "kind": "function", "params": "", "description": "Takes none."},
        {"name": "noArgsList", "kind": "function", "params": [], "description": "Takes none."},
    ], "cross_check_mismatches": []})
    surface = _write(tmp_path / "surface.json", {"exports": [
        {"name": "noArgs", "kind": "function", "file": "src/a.tsx", "line": 1,
         "signatureLine": "export function noArgs(props: Props) {", "origin": "extraction"},
        {"name": "noArgsList", "kind": "function", "file": "src/a.tsx", "line": 5,
         "signatureLine": "export function noArgsList() {", "origin": "extraction"},
    ], "sets": {"all": ["noArgs", "noArgsList"]}})
    plan = json.loads(_run("plan", "--inventory", inventory, "--surface", surface).stdout)
    assert plan["compared"] == 2
    assert [(c["name"], c["documented"]) for c in plan["files"][0]["checks"]] == [
        ("noArgs", {"params": ""}), ("noArgsList", {"params": []})]
    results = _write(tmp_path / "s.txt", json.dumps({"file": "src/a.tsx", "signature_mismatches": [
        {"name": "noArgs", "line": 1, "source_sig": "(props: Props)", "documented_sig": "()",
         "issue": "the source takes props"}]}))
    out = json.loads(_run("score", "--inventory", inventory, "--surface", surface, "--results", results).stdout)
    assert (out["matchingSignatures"], out["totalDocumented"], out["comparedNames"]) == (
        1, 2, ["noArgs", "noArgsList"])
    assert [(g["export"], g["severity"]) for g in out["gapRecords"]] == [("noArgs", "Critical")]


HELPER = {"name": "helper", "kind": "function", "params": "x: number", "return_type": "number"}


@pytest.mark.parametrize("entries, compared", [
    ([{"name": "helper", "kind": "function", "params": ""}, HELPER], HELPER),
    ([{"name": "helper", "kind": "function", "return_type": "number"}, HELPER], HELPER),
    ([{"name": "helper", "kind": "function", "params": "", "return_type": "number"}, HELPER], HELPER),
    ([HELPER, {"name": "helper", "kind": "function", "params": [], "return_type": "void"}], HELPER),
    ([{"name": "helper", "kind": "function", "params": "", "signature_form": "full"},
      {**HELPER, "signature_form": "partial"}], {**HELPER, "signature_form": "partial"}),
    ([{"name": "helper", "kind": "function", "params": ""},
      {"name": "helper", "kind": "function", "params": [], "return_type": "void"}], {"params": ""}),
], ids=["empty-then-full", "no-params-then-full", "empty-with-a-return-type-then-full", "full-then-empty-list", "empty-full-then-partial",
        "two-empty"])
def test_a_name_listed_twice_is_compared_with_the_entry_that_lists_its_parameters(entries, compared):
    """An entry with empty or no `params` and no usage form never hides one with parameters, whichever comes first
    and whatever its form; of two empty ones the first stands."""
    expected = {f: compared[f] for f in ("params", "return_type", "signature_form") if f in compared}
    assert mod.documented_signatures(entries) == {"helper": expected}


AVATAR_EMPTY = {"name": "Avatar", "kind": "function", "params": ""}
AVATAR_USAGE = {"name": "Avatar", "kind": "function",
                "usage_signature": "React.forwardRef<HTMLSpanElement, P>((props, ref) => ...)"}
X_PARTIAL = {"name": "X", "kind": "function", "params": "a", "signature_form": "partial"}
BLANK_USAGES = {"empty-list": {"name": "X", "kind": "hook", "usage_signature": []},
                "blank-in-a-list": {"name": "X", "kind": "hook", "usage_signature": [""]},
                "blank-string": {"name": "X", "kind": "function", "params": "", "usage_signature": "  "}}
BLANK_ROWS = [(pair, {"params": "a", "signature_form": "partial"})
              for blank in BLANK_USAGES.values() for pair in ([X_PARTIAL, blank], [blank, X_PARTIAL])]
BLANK_IDS = [f"partial-params-and-{key}-usage-{order}" for key in BLANK_USAGES for order in ("after", "before")]


@pytest.mark.parametrize("entries, compared", [
    ([AVATAR_EMPTY, AVATAR_USAGE], {"usage_signature": AVATAR_USAGE["usage_signature"]}),
    ([AVATAR_USAGE, AVATAR_EMPTY], {"usage_signature": AVATAR_USAGE["usage_signature"]}),
    ([{"name": "X", "kind": "function", "params": "a, b"},
      {"name": "X", "kind": "function", "usage_signature": "X(a)"}], {"params": "a, b"}),
    ([{"name": "X", "kind": "function", "usage_signature": "X(a)"},
      {"name": "X", "kind": "function", "params": "a, b"}], {"params": "a, b"}),
    ([{"name": "X", "kind": "function", "params": "a", "signature_form": "partial"},
      {"name": "X", "kind": "function", "usage_signature": "X(a, b)"}], {"usage_signature": "X(a, b)"}),
    ([{"name": "X", "kind": "function", "params": ""},
      {"name": "X", "kind": "function", "usage_signature": ["X(a)"]}], {"usage_signature": ["X(a)"]}),
    *BLANK_ROWS,
    ([{"name": "X", "kind": "function", "params": ""}], {"params": ""}),
], ids=["empty-then-usage", "usage-then-empty", "params-then-usage", "usage-then-params",
        "partial-params-then-full-usage", "empty-then-list-usage", *BLANK_IDS, "empty-alone"])
def test_a_usage_form_ranks_with_an_entry_that_lists_its_parameters(entries, compared):
    """#826: a forwardRef component the inventory records both with empty `params` and with its usage form is
    planned with the usage form in either order, so `Avatar()` is never compared with a forwardRef that takes
    props. Entries rank: one that lists parameters or gives a usage form (an empty or blank usage form gives none),
    then a full form before a partial one, then, of two full or two partial forms, one that lists parameters before
    one that gives only a usage form, then inventory order."""
    name = entries[0]["name"]
    assert mod.documented_signatures(entries) == {name: compared}
    plan = mod.plan(entries, [name], [{"name": name, "kind": "function", "file": "src/avatar.tsx", "line": 1}])
    assert [(c["name"], c["documented"]) for c in plan["files"][0]["checks"]] == [(name, compared)]


@pytest.mark.parametrize("line, planned", [
    # a citation of a file the surface does not record for the name settles nothing
    ("`defineMain(config)` [AST:code/frameworks/vue3-vite/src/node/index.ts:L3]", None),
    # a citation of the record file beside an unrelated one settles it
    (f"`defineMain(config)` [AST:{REACT_VITE}:L3] [SRC:code/core/src/types.ts:L40]", REACT_VITE),
], ids=["only-an-unrecorded-file", "the-record-file-and-an-unrelated-one"])
def test_only_a_cited_file_the_surface_records_settles_the_check(tmp_path, line, planned):
    _write(tmp_path / "skill" / "SKILL.md", f"# Demo\n\n{line}\n")
    inventory = _write(tmp_path / "inventory.json", {"exports": [DEFINE_MAIN], "cross_check_mismatches": []})
    surface = _write(tmp_path / "surface.json", NAMESAKES)
    proc = _run("plan", "--inventory", inventory, "--surface", surface, "--skill-dir", str(tmp_path / "skill"))
    assert proc.returncode == 0, proc.stderr
    [group] = json.loads(proc.stdout)["files"]
    [check] = group["checks"]
    if planned is None:
        assert group["file"] == ANGULAR and [c["file"] for c in check["candidates"]] == [ANGULAR, REACT_VITE]
    else:
        assert group["file"] == planned and "candidates" not in check


@pytest.mark.parametrize("rows, planned", [
    # an uncited row, then another export's row that cites react-vite: nothing settles the check
    (["| `defineMain` | function | Types the main config. |",
      f"| `defineConfig` | function | [AST:{REACT_VITE}:L9] |"], None),
    # a row that cites react-vite, then another export's row that cites angular: react-vite settles it
    ([f"| `defineMain` | function | [AST:{REACT_VITE}:L3] |",
      f"| `defineConfig` | function | [AST:{ANGULAR}:L9] |"], REACT_VITE),
], ids=["an-uncited-row-then-another-export-s-row", "a-cited-row-then-another-export-s-row"])
def test_a_table_row_s_cited_file_is_in_its_cells(tmp_path, rows, planned):
    """#1066 (oms-cocoindex `Settings`): a table row's cited file is in its own cells, so the next row, which
    documents another export, never places the check at its file or turns a settled check into candidates."""
    table = "\n".join(["| Export | Kind | Source |", "| --- | --- | --- |", *rows])
    _write(tmp_path / "skill" / "SKILL.md", f"# Demo\n\n{table}\n")
    inventory = _write(tmp_path / "inventory.json", {"exports": [DEFINE_MAIN], "cross_check_mismatches": []})
    surface = _write(tmp_path / "surface.json", NAMESAKES)
    proc = _run("plan", "--inventory", inventory, "--surface", surface, "--skill-dir", str(tmp_path / "skill"))
    assert proc.returncode == 0, proc.stderr
    [group] = json.loads(proc.stdout)["files"]
    [check] = group["checks"]
    if planned is None:
        assert group["file"] == ANGULAR and [c["file"] for c in check["candidates"]] == [ANGULAR, REACT_VITE]
    else:
        assert group["file"] == planned and "candidates" not in check


# #830: two monorepo packages that define composeStories, both in scope. Core's `./preview-api` subpath re-exports
# its own by name, so the runner's public row is core's; react's root entry point passes react's on through
# `export *`, an other definition.
CORE_PORTABLE = "code/core/src/preview-api/portable.ts"
REACT_PORTABLE = "code/renderers/react/src/portable.ts"
REACT_SIG = "export function composeStories(csfExports: ReactExports, projectAnnotations?: ReactAnnotations) {"
STORYBOOK_TREE = {
    "code/core/package.json": '{"name": "@sb/core", "exports": {"./preview-api": "./src/preview-api/index.ts"}}\n',
    "code/core/src/preview-api/index.ts": "export { composeStories } from './portable';\n",
    CORE_PORTABLE: ("export function composeStories(csfExports: CoreExports, projectAnnotations?: CoreAnnotations) {\n"
                    "  return csfExports;\n}\n"),
    "code/renderers/react/package.json": '{"name": "@sb/react", "exports": {".": "./src/index.ts"}}\n',
    "code/renderers/react/src/index.ts": "export * from './portable';\nexport type StoryObj = { args: object };\n",
    REACT_PORTABLE: REACT_SIG + "\n  return csfExports;\n}\n",
}


@pytest.mark.skipif(AST_GREP_PIN.binary() is None, reason=AST_GREP_PIN.skip_reason())
def test_a_name_two_monorepo_packages_define_is_compared_with_the_cited_declaration(tmp_path):
    """#830 (oms-storybook composeStories): the runner holds core's composeStories as the public row and react's
    as an other definition, the surface gives each a record, and the plan compares the skill's react form with
    the react declaration it cites, not with core's, which sorts first."""
    source = tmp_path / "src"
    for rel, text in STORYBOOK_TREE.items():
        _write(source / rel, text)
    extraction, surface = tmp_path / "extract-full.json", tmp_path / "surface.json"
    proc = subprocess.run([sys.executable, str(EXTRACTOR), "--mode", "full", "--source-root", str(source),
                           "--include", "code/core/**", "--include", "code/renderers/react/**", "--tier", "Forge",
                           "--head-cap", "0", "--output", str(extraction)], capture_output=True, text=True,
                          timeout=600)
    if proc.returncode == 3:
        pytest.skip("the extractor found no ast-grep it can run")
    assert proc.returncode == 0, proc.stderr
    proc = subprocess.run([sys.executable, str(LOADER), "surface", "--extraction", str(extraction), "--output",
                           str(surface)], capture_output=True, text=True, timeout=600)
    assert proc.returncode == 0, proc.stderr
    records = [r for r in json.loads(surface.read_text(encoding="utf-8"))["exports"] if r["name"] == "composeStories"]
    assert [r["file"] for r in records] == [CORE_PORTABLE, REACT_PORTABLE]
    _write(tmp_path / "skill" / "SKILL.md",
           f"# Demo\n\n`composeStories(csfExports, projectAnnotations?)` composes the stories "
           f"[AST:{REACT_PORTABLE}:L1].\n")
    inventory = _write(tmp_path / "inventory.json", {"exports": [COMPOSE], "cross_check_mismatches": []})
    proc = _run("plan", "--inventory", inventory, "--surface", str(surface), "--skill-dir", str(tmp_path / "skill"))
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)["files"] == [{"file": REACT_PORTABLE, "checks": [{
        "name": "composeStories", "line": 1, "signatureLine": REACT_SIG,
        "documented": {"params": "csfExports, projectAnnotations?", "return_type": "ComposedStories"}}]}]


@pytest.mark.parametrize("skill_dir", ["missing", "", "no-skill-md"])
def test_a_skill_dir_without_skill_md_exits_1(tmp_path, skill_dir):
    """A --skill-dir that is empty, absent or holds no SKILL.md is refused, as validate-inventory.py refuses its
    --skill-package: an empty one would read the working directory."""
    (tmp_path / "no-skill-md").mkdir()
    inventory = _write(tmp_path / "inventory.json", {"exports": [DEFINE_MAIN], "cross_check_mismatches": []})
    surface = _write(tmp_path / "surface.json", NAMESAKES)
    target = str(tmp_path / skill_dir) if skill_dir else ""
    proc = _run("plan", "--inventory", inventory, "--surface", surface, "--skill-dir", target)
    assert proc.returncode == 1 and "--skill-dir" in proc.stderr and proc.stdout == ""


def test_a_mismatch_file_the_plan_did_not_offer_is_not_taken(tmp_path):
    """The plan settled `defineMain` at react-vite's declaration, the one the skill cites. A mismatch the judge
    names angular's file for (or a file nowhere on the surface) is a warning and stays at the result's file,
    so no gap sits at a declaration the judge was never sent to, and a rename there is never Low at angular."""
    _write(tmp_path / "skill" / "SKILL.md", f"# Demo\n\n`defineMain(config)` [AST:{REACT_VITE}:L3]\n")
    inventory = _write(tmp_path / "inventory.json", {"exports": [DEFINE_MAIN], "cross_check_mismatches": []})
    surface = _write(tmp_path / "surface.json", NAMESAKES)
    plan = tmp_path / "signature-plan.json"
    assert _run("plan", "--inventory", inventory, "--surface", surface, "--skill-dir", str(tmp_path / "skill"),
                "--output", str(plan)).returncode == 0
    renamed = {"name": "defineMain", "line": 3, "source_sig": "(cfg: AngularConfig) => AngularConfig",
               "documented_sig": "(config: StorybookConfig) => StorybookConfig", "issue": "the parameter is renamed",
               "difference": "parameter-name"}
    for named in (ANGULAR, "nowhere/else.ts"):
        results = _write(tmp_path / "s.txt", json.dumps({"file": REACT_VITE, "signature_mismatches": [
            {**renamed, "file": named}]}))
        out = json.loads(_run("score", "--inventory", inventory, "--surface", surface, "--plan", str(plan),
                              "--results", results).stdout)
        assert [(m["file"], m["line"]) for m in out["mismatches"]] == [(REACT_VITE, 3)]
        assert any(f"`{named}`, no file the plan offered its check at" in w for w in out["warnings"])
    # without the plan, the surface's records are the files offered: a file it lacks is still refused
    out = mod.score([DEFINE_MAIN], ["defineMain"], NAMESAKES["exports"],
                    [{"file": REACT_VITE, "signature_mismatches": [{**renamed, "file": "nowhere/else.ts"}]}])
    assert [m["file"] for m in out["mismatches"]] == [REACT_VITE]
    assert sum("no file the plan offered its check at" in w for w in out["warnings"]) == 1


def test_a_mismatch_file_is_compared_however_it_is_written():
    """`./code/...` and `code\\...` name the same candidate: one declaration, one gap, graded at that file."""
    renamed = {"name": "composeStories", "line": 12, "source_sig": "(csfExports: T, annotations?: Annotations)",
               "documented_sig": "(csfExports, projectAnnotations?)", "issue": "the second parameter is renamed",
               "difference": "parameter-name"}
    results = [{"file": REACT, "signature_mismatches": [{**renamed, "file": "./" + VUE}]},
               {"file": VUE.replace("/", "\\"), "signature_mismatches": [renamed]}]
    out = mod.score([COMPOSE], ["composeStories"], COMPOSE_RECORDS, results)
    assert [(m["file"], m["line"], m["severity"]) for m in out["mismatches"]] == [(VUE, 12, "Low")]
    assert [g["source"] for g in out["gapRecords"]] == [f"{VUE}:12"]
    assert not any("no file the plan offered" in w for w in out["warnings"])


def test_one_mismatch_per_candidate_keeps_the_closest():
    """A judge that reports the documented signature against each candidate gives one check one mismatch: the
    least severe, the candidate it is closest to."""
    far = {"name": "composeStories", "line": 40, "source_sig": "(csfExports: T, globalConfig: Config)",
           "documented_sig": "(csfExports, projectAnnotations?)", "issue": "a required second parameter",
           "file": REACT}
    near = {"name": "composeStories", "line": 12, "source_sig": "(csfExports: T, annotations?: Annotations)",
            "documented_sig": "(csfExports, projectAnnotations?)", "issue": "the second parameter is renamed",
            "difference": "parameter-name", "file": VUE}
    out = mod.score([COMPOSE], ["composeStories"], COMPOSE_RECORDS,
                    [{"file": REACT, "signature_mismatches": [far, near]}])
    assert [(m["file"], m["severity"]) for m in out["mismatches"]] == [(VUE, "Low")]
    assert (out["matchingSignatures"], out["totalDocumented"]) == (1, 1)
    out = mod.score([COMPOSE], ["composeStories"], COMPOSE_RECORDS,
                    [{"file": REACT, "signature_mismatches": [far, {**near, "difference": None}]}])
    assert [(m["file"], m["severity"]) for m in out["mismatches"]] == [(REACT, "Critical")], "first on a tie"


# #918: cognee's two run_pipeline functions. The surface records the orchestrator once, as a `pipelines` namespace
# member; the lightweight runner, which a lazy `__getattr__` passes on and no entry point exports, is an other
# declaration. The skill documents both, and a form whose own citations, at the place the inventory's `at` gives,
# name one of them is bound to it.
ORCHESTRATOR = "cognee/modules/pipelines/operations/pipeline.py"
LIGHTWEIGHT = "cognee/modules/pipelines/operations/run_pipeline.py"
ORCHESTRATOR_RECORD = {"name": "run_pipeline", "kind": "function", "file": ORCHESTRATOR, "line": 53,
                       "signatureLine": "async def run_pipeline(", "origin": "extraction"}
LIGHTWEIGHT_DECLARATION = {"name": "run_pipeline", "kind": "function", "file": LIGHTWEIGHT, "line": 37,
                           "signatureLine": "async def run_pipeline("}
HOMONYMS = {"exports": [ORCHESTRATOR_RECORD], "otherDeclarations": [LIGHTWEIGHT_DECLARATION],
            "sets": {"all": ["run_pipeline"]}}
ORCHESTRATOR_FORM = "`run_pipeline(tasks=None, data=None, datasets=None)` runs a pipeline"
ORCHESTRATOR_LINE = f"{ORCHESTRATOR_FORM} [AST:{ORCHESTRATOR}:L53]."
LIGHTWEIGHT_LINE = (f"`from cognee.pipelines import run_pipeline` gives the lightweight runner "
                    f"`run_pipeline(steps, *, data=None, context=None) -> list` [AST:{LIGHTWEIGHT}:L37].")
# A line between two forms: a form's own citations are those of its line and the next non-blank one.
APART = "The two functions differ."
# SKILL.md's lines 3 and 7 write the two forms.
HOMONYM_SKILL = f"# Demo\n\n{ORCHESTRATOR_LINE}\n\n{APART}\n\n{LIGHTWEIGHT_LINE}\n"


def _run_pipeline(orchestrator_at: str | None = "SKILL.md:3", lightweight_at: str | None = "SKILL.md:7") -> list:
    """The two forms the skill documents, each entry at its place (no `at` for None)."""
    entries = [{"name": "run_pipeline", "kind": "function", "params": "tasks=None, data=None, datasets=None",
                "description": "The dataset-aware orchestrator.", "at": orchestrator_at},
               {"name": "run_pipeline", "kind": "function", "params": "steps, *, data=None, context=None",
                "return_type": "list", "description": "The lightweight runner.", "at": lightweight_at}]
    return [{k: v for k, v in e.items() if v is not None} for e in entries]


RUN_PIPELINE = _run_pipeline()
ORCHESTRATOR_BOUND = {"form": 0, "file": ORCHESTRATOR, "line": 53, "signatureLine": "async def run_pipeline("}
LIGHTWEIGHT_BOUND = {"form": 1, "file": LIGHTWEIGHT, "line": 37, "signatureLine": "async def run_pipeline("}


def _homonym_plan(tmp_path: Path, tree: dict[str, str] | None, surface: dict = HOMONYMS,
                  inventory: list | None = None, output: Path | None = None) -> subprocess.CompletedProcess:
    """plan over `inventory` (RUN_PIPELINE) and `surface`, with the skill `tree` as --skill-dir (none when None)."""
    args = []
    if tree is not None:
        for rel, text in tree.items():
            _write(tmp_path / "skill" / rel, text)
        args = ["--skill-dir", str(tmp_path / "skill")]
    if output is not None:
        args += ["--output", str(output)]
    entries = RUN_PIPELINE if inventory is None else inventory
    path = _write(tmp_path / "inventory.json", {"exports": entries, "cross_check_mismatches": []})
    proc = _run("plan", "--inventory", path, "--surface", _write(tmp_path / "surface.json", surface), *args)
    assert proc.returncode == 0, proc.stderr
    return proc


def _homonym_check(plan: dict) -> dict:
    """The run_pipeline check, which stays at the orchestrator's record with no candidates."""
    assert plan["compared"] == 1
    [group] = plan["files"]
    [check] = group["checks"]
    assert (group["file"], check["line"]) == (ORCHESTRATOR, 53), "the planned record is the surface's record"
    assert "candidates" not in check, "an other declaration is never a candidate"
    assert check["documented"] == {"params": "tasks=None, data=None, datasets=None"}
    assert check["alternatives"] == [{"params": "steps, *, data=None, context=None", "return_type": "list"}]
    return check


LIGHTWEIGHT_BLOCK = "```python\nasync def run_pipeline(\n    steps,\n) -> list\n```\n"


@pytest.mark.parametrize("tree, lightweight_at, bound", [
    ({"SKILL.md": HOMONYM_SKILL}, "SKILL.md:7", [ORCHESTRATOR_BOUND, LIGHTWEIGHT_BOUND]),
    ({"SKILL.md": f"# Demo\n\n{ORCHESTRATOR_FORM}.\n\n{APART}\n\n{LIGHTWEIGHT_LINE}\n"}, "SKILL.md:7",
     [LIGHTWEIGHT_BOUND]),
    ({"SKILL.md": f"# Demo\n\n{ORCHESTRATOR_LINE}\n",
      "references/pipelines.md": f"### Lightweight runner: run_pipeline\n\n[SRC:./{LIGHTWEIGHT}:L37-L45]\n"},
     "references/pipelines.md:1", [ORCHESTRATOR_BOUND, LIGHTWEIGHT_BOUND]),
    ({"SKILL.md": f"# Demo\n\n{ORCHESTRATOR_LINE}\n\n{APART}\n\n`run_pipeline(steps)` and its loop "
                  f"[SRC:{LIGHTWEIGHT}:L30-50].\n"}, "SKILL.md:7", [ORCHESTRATOR_BOUND, LIGHTWEIGHT_BOUND]),
    ({"SKILL.md": f"# Demo\n\n{ORCHESTRATOR_LINE}\n\n{LIGHTWEIGHT_BLOCK}\n`[AST:{LIGHTWEIGHT}:L37]`\n"},
     "SKILL.md:6", [ORCHESTRATOR_BOUND, LIGHTWEIGHT_BOUND]),
    ({"SKILL.md": f"# Demo\n\n{ORCHESTRATOR_LINE}\n\n```python\n# [AST:{LIGHTWEIGHT}]\n"
                  "async def run_pipeline(\n    steps,\n) -> list\n```\n"},
     "SKILL.md:7", [ORCHESTRATOR_BOUND, LIGHTWEIGHT_BOUND]),
], ids=["both-cited", "only-the-other-declaration-cited", "a-heading-then-its-citation", "a-range-that-holds-it",
        "the-line-after-its-fenced-block", "a-comment-heading-its-fenced-block"])
def test_a_form_whose_own_citation_names_a_declaration_is_bound_to_it(tmp_path, tree, lightweight_at, bound):
    """#918 (oms-cognee run_pipeline): each form whose own citations name one declaration of the name, the
    orchestrator's surface record or the lightweight runner's other declaration, is bound to it, so the judge
    compares it with that declaration alone. The check stays at the surface's record and offers no candidate: an
    other declaration reaches the judge only through a binding, and is never the planned record, even when the
    skill cites only it."""
    plan = json.loads(_homonym_plan(tmp_path, tree, inventory=_run_pipeline(lightweight_at=lightweight_at)).stdout)
    assert _homonym_check(plan)["bound"] == bound


@pytest.mark.parametrize("tree, inventory", [
    ({"SKILL.md": f"# Demo\n\n{ORCHESTRATOR_FORM}.\n\n`run_pipeline(steps, *, data=None, context=None)`.\n"}, None),
    ({"SKILL.md": f"# Demo\n\n{ORCHESTRATOR_FORM}.\n\n{APART}\n\n`run_pipeline(steps, *, data=None, context=None)`."
                  f"\n\n{APART}\n\nThe steps run in order [AST:{LIGHTWEIGHT}:L37].\n"}, None),
    ({"SKILL.md": f"# Demo\n\n{ORCHESTRATOR_FORM}.\n\n{APART}\n\n`run_pipeline(steps)` needs its imports "
                  f"[SRC:{LIGHTWEIGHT}:L12] [SRC:{LIGHTWEIGHT}:L20].\n"}, None),
    ({"SKILL.md": f"# Demo\n\n{ORCHESTRATOR_FORM}.\n\n{APART}\n\n`run_pipeline(steps)` imports its helpers first "
                  f"[SRC:{LIGHTWEIGHT}:L1-36].\n"}, None),
    ({"SKILL.md": f"# Demo\n\n{ORCHESTRATOR_FORM} [AST:{ORCHESTRATOR}:L53] [AST:{LIGHTWEIGHT}:L37].\n"},
     _run_pipeline("SKILL.md:3", "SKILL.md:3")),
    ({"SKILL.md": HOMONYM_SKILL}, _run_pipeline(None, None)),
    ({"SKILL.md": HOMONYM_SKILL}, _run_pipeline("references/gone.md:3", "SKILL.md:99")),
    (None, None),
], ids=["not-cited", "cited-at-another-place", "its-file-cited-above-its-declaration", "a-range-that-stops-before-it",
        "both-declarations-named", "no-at", "a-place-the-skill-lacks", "no-skill-dir"])
def test_a_form_bound_to_nothing_is_planned_as_before(tmp_path, tree, inventory):
    """#918: a form whose own citations name no declaration of the name, or two, is bound to nothing, and a plan
    with no binding is byte for byte the plan of a surface with no `otherDeclarations` and an inventory with no
    `at`: the check at the record, with no candidate. A citation of the runner's file at lines above its
    declaration (its imports), or a citation at a place that is not the form's, names nothing; one in its body
    names it (test_a_citation_in_a_declaration_s_body_names_it)."""
    plan = _homonym_plan(tmp_path / "with", tree, inventory=inventory)
    bare = [{k: v for k, v in e.items() if k != "at"} for e in (RUN_PIPELINE if inventory is None else inventory)]
    without = _homonym_plan(tmp_path / "without", tree, {k: v for k, v in HOMONYMS.items()
                                                         if k != "otherDeclarations"}, bare)
    assert plan.stdout == without.stdout
    assert "bound" not in _homonym_check(json.loads(plan.stdout))


def test_a_surface_whose_other_declarations_are_null_plans_as_one_with_none(tmp_path):
    """#1026: a surface no runner extraction built (the fallback per-file scan's) writes `otherDeclarations` as
    null, never looked for. plan reads it as an empty list: byte for byte the plan of the same surface with [], the
    orchestrator's form bound to its record and the lightweight form, whose citation names no declaration plan
    knows, unbound."""
    tree = {"SKILL.md": HOMONYM_SKILL}
    plans = [_homonym_plan(tmp_path / key, tree, {**HOMONYMS, "otherDeclarations": others}).stdout
             for key, others in (("null", None), ("empty", []))]
    assert plans[0] == plans[1]
    assert _homonym_check(json.loads(plans[0]))["bound"] == [ORCHESTRATOR_BOUND]


def test_a_form_whose_place_validation_drops_is_planned_unbound(tmp_path):
    """#918: an `at` validate-inventory.py finds bad never refuses the inventory; it drops it with a warning. The
    lightweight form's `at` names the line after its form, which does not write `run_pipeline` but cites the
    lightweight runner: read as given, plan would bind the form there. Validated, the inventory keeps the entry
    without that `at`, and plan leaves the form unbound, byte for byte the plan of an inventory with no `at`."""
    tree = {"SKILL.md": f"# Demo\n\n{ORCHESTRATOR_FORM}.\n\n{APART}\n\n"
                        f"`run_pipeline(steps, *, data=None, context=None)`.\n\n{APART}\n\n"
                        f"The steps run in order [AST:{LIGHTWEIGHT}:L37].\n"}
    misplaced = _run_pipeline(lightweight_at="SKILL.md:11")
    raw = json.loads(_homonym_plan(tmp_path / "raw", tree, inventory=misplaced).stdout)
    assert _homonym_check(raw)["bound"] == [LIGHTWEIGHT_BOUND], "the bad place, read as given, binds"
    skill = tmp_path / "skill"
    for rel, text in tree.items():
        _write(skill / rel, text)
    response = _write(tmp_path / "inventory-response.txt", {"exports": misplaced, "cross_check_mismatches": []})
    inventory = tmp_path / "inventory.json"
    proc = subprocess.run([sys.executable, str(SCRIPTS / "validate-inventory.py"), "--input", response,
                           "--skill-package", str(skill), "--output", str(inventory)], capture_output=True,
                          text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert json.loads(proc.stdout)["warnings"] == [
        "exports[1] (`run_pipeline`): `at` \"SKILL.md:11\" is a line that does not write `run_pipeline`; it is "
        "dropped and the form is compared as one whose citations name no declaration"]
    validated = json.loads(inventory.read_bytes())["exports"]
    assert [e.get("at") for e in validated] == ["SKILL.md:3", None]
    plan = _homonym_plan(tmp_path / "validated", tree, inventory=validated)
    assert "bound" not in _homonym_check(json.loads(plan.stdout))
    without = _homonym_plan(tmp_path / "without", tree, inventory=_run_pipeline(None, None))
    assert plan.stdout == without.stdout


def test_a_form_is_bound_to_one_of_two_surface_records(tmp_path):
    """#918 with #830's candidates: composeStories has records in react and vue3. Each form's own citation names
    one of them, so each is bound to its own, while the check, whose citations name both files, keeps every record
    as a candidate for a form bound to none. A form whose own citation names a record the file-level citations do
    not settle on is still bound to it: the check sits at vue3's record and the fenced form is bound to react's."""
    usage = {"name": "composeStories", "kind": "function", "usage_signature": "composeStories(stories)"}
    react_line = f"`composeStories(csfExports, projectAnnotations?)` [AST:{REACT}:L40]"
    vue_line = f"`composeStories(stories)` [AST:{VUE}:L12]"
    surface = {"exports": COMPOSE_RECORDS, "sets": {"all": ["composeStories"]}}
    tree = {"SKILL.md": f"# Demo\n\n{react_line}\n\n{APART}\n\n{vue_line}\n"}
    plan = json.loads(_homonym_plan(tmp_path / "two", tree, surface,
                                    [{**COMPOSE, "at": "SKILL.md:3"}, {**usage, "at": "SKILL.md:7"}]).stdout)
    [group] = plan["files"]
    [check] = group["checks"]
    assert group["file"] == REACT and [(c["file"], c["line"]) for c in check["candidates"]] == [(REACT, 40), (VUE, 12)]
    assert [(b["form"], b["file"], b["line"]) for b in check["bound"]] == [(0, REACT, 40), (1, VUE, 12)]
    block = (f"# Demo\n\n```ts\nexport function composeStories(csfExports, projectAnnotations?)\n```\n\n"
             f"`[AST:{REACT}:L40]`\n\n{vue_line}\n")
    plan = json.loads(_homonym_plan(tmp_path / "settled", {"SKILL.md": block}, surface,
                                    [{**COMPOSE, "at": "SKILL.md:4"}, {**usage, "at": "SKILL.md:9"}]).stdout)
    [group] = plan["files"]
    [check] = group["checks"]
    assert group["file"] == VUE and "candidates" not in check
    assert [(b["form"], b["file"], b["line"]) for b in check["bound"]] == [(0, REACT, 40), (1, VUE, 12)]
    # a citation of a file with no line names every declaration in it: two records in one file bind nothing
    twice = {"exports": [*COMPOSE_RECORDS, {**COMPOSE_RECORDS[1], "line": 90}], "sets": {"all": ["composeStories"]}}
    tree = {"SKILL.md": f"# Demo\n\n`composeStories(x)` [AST:{REACT}]\n"}
    plan = json.loads(_homonym_plan(tmp_path / "whole-file", tree, twice, [{**COMPOSE, "at": "SKILL.md:3"}]).stdout)
    assert "bound" not in plan["files"][0]["checks"][0]


# Two forms of the name written next to each other, each test's orchestrator form first: its own citations are never
# the other form's.
FENCED_TWO = ("```python\nasync def run_pipeline(tasks=None, data=None, datasets=None): ...\n"
              "async def run_pipeline(steps, *, data=None, context=None) -> list: ...\n```\n")


@pytest.mark.parametrize("text, at, bound", [
    (f"# Demo\n\n{ORCHESTRATOR_LINE}\n{LIGHTWEIGHT_LINE}\n", ("SKILL.md:3", "SKILL.md:4"),
     [ORCHESTRATOR_BOUND, LIGHTWEIGHT_BOUND]),
    ("# Demo\n\n| Export | Signature |\n| --- | --- |\n| `run_pipeline` | `(tasks=None, data=None, datasets=None)` |\n"
     f"| `run_pipeline` | `(steps, *, data=None, context=None) -> list` [AST:{LIGHTWEIGHT}:L37] |\n",
     ("SKILL.md:5", "SKILL.md:6"), [LIGHTWEIGHT_BOUND]),
    (f"# Demo\n\n{FENCED_TWO}\n`[AST:{LIGHTWEIGHT}:L37]`\n", ("SKILL.md:4", "SKILL.md:5"), []),
    (f"# Demo\n\nTwo functions share the name:\n\n```python\n# [AST:{ORCHESTRATOR}:L53]\n"
     "async def run_pipeline(tasks=None, data=None, datasets=None): ...\n\n"
     f"# [AST:{LIGHTWEIGHT}:L37]\nasync def run_pipeline(steps, *, data=None, context=None) -> list: ...\n```\n",
     ("SKILL.md:7", "SKILL.md:10"), [ORCHESTRATOR_BOUND, LIGHTWEIGHT_BOUND]),
    ("# Demo\n\n```python\nasync def run_pipeline(tasks=None, data=None, datasets=None): ...\n```\n\n"
     "`cognee.pipelines` declares its own `run_pipeline`, the lightweight runner "
     f"`run_pipeline(steps, *, data=None, context=None) -> list` [AST:{LIGHTWEIGHT}:L37].\n",
     ("SKILL.md:4", "SKILL.md:7"), [LIGHTWEIGHT_BOUND]),
], ids=["adjacent-lines-each-cited", "an-uncited-row-then-a-cited-row", "one-block-of-both-then-a-citation",
        "one-block-of-both-each-under-its-comment", "a-fenced-form-then-a-note-on-the-other"])
def test_a_neighbouring_place_s_citation_never_binds_a_form(tmp_path, text, at, bound):
    """#918 review: a form whose own line cites nothing is never bound by the citation of a neighbouring line that is
    another place of the name. The next table row, a note after the block that names the name and cites the other
    declaration, and the line after a block that holds both forms are not its own, so the orchestrator's correct
    form stays compared with its surface record, as before, never strictly with the lightweight runner; and in one
    block that declares both, each declaration's own comment just above it binds it."""
    inventory = _run_pipeline(*at)
    plan = json.loads(_homonym_plan(tmp_path, {"SKILL.md": text}, inventory=inventory).stdout)
    assert _homonym_check(plan).get("bound", []) == bound


# #998: cocoindex's two Settings classes. The surface records the exported one in `_internal/setting.py`; the
# `cocoindex.setting` module declares a twin, whose span runs past the next row's export, `ServerSettings`.
SETTINGS = "python/cocoindex/_internal/setting.py"
SETTINGS_TWIN = "python/cocoindex/setting.py"
SETTINGS_SURFACE = {"exports": [{"name": "Settings", "kind": "class", "file": SETTINGS, "line": 56,
                                 "signatureLine": "class Settings:", "origin": "extraction"}],
                    "otherDeclarations": [{"name": "Settings", "kind": "class", "file": SETTINGS_TWIN, "line": 40,
                                           "signatureLine": "class Settings:"}],
                    "sets": {"all": ["Settings"]}}


@pytest.mark.parametrize("own, bound", [
    (f" [AST:{SETTINGS}:L56]", [{"form": 0, "file": SETTINGS, "line": 56, "signatureLine": "class Settings:"}]),
    ("", []),
], ids=["a-row-that-cites-its-declaration", "a-row-that-cites-none"])
def test_the_next_row_s_citation_never_binds_a_row(tmp_path, own, bound):
    """#998 (oms-cocoindex SKILL.md `Settings` row): the next row documents another export, `ServerSettings`, and
    cites a line in the twin's span. A row's own citations are in its cells, so a row that cites its declaration
    is bound to it, not left unbound between two, and a row that cites none is bound to nothing, never to the
    twin."""
    text = ("# Demo\n\n| Export | Signature | Source |\n| --- | --- | --- |\n"
            f"| `Settings` | `Settings(app_namespace='')` |{own} |\n"
            f"| `ServerSettings` | `ServerSettings(address)` | [AST:{SETTINGS_TWIN}:L93] |\n")
    inventory = [{"name": "Settings", "kind": "class", "params": "app_namespace=''", "description": "",
                  "at": "SKILL.md:5"}]
    plan = json.loads(_homonym_plan(tmp_path, {"SKILL.md": text}, SETTINGS_SURFACE, inventory).stdout)
    [group] = plan["files"]
    [check] = group["checks"]
    assert (group["file"], check["line"]) == (SETTINGS, 56) and "candidates" not in check
    assert check.get("bound", []) == bound


@pytest.mark.parametrize("second", [
    {"name": "run_pipeline", "kind": "function", "params": "", "description": "Takes none."},
    {"name": "run_pipeline", "kind": "function", "description": "Named, with no form."},
], ids=["a-form-the-plan-drops", "an-entry-with-no-form"])
def test_every_place_the_inventory_gives_the_name_shares_a_block(tmp_path, second):
    """A block's own citations belong to its one place of the name, counted over every entry of the name with an
    `at`: one whose form the plan drops (it lists no member, after one that does) and one with no form too."""
    _write(tmp_path / "skill" / "SKILL.md", f"# Demo\n\n{FENCED_TWO}\n`[AST:{LIGHTWEIGHT}:L37]`\n")
    inventory = [_run_pipeline("SKILL.md:4")[0], {**second, "at": "SKILL.md:5"}]
    plan = mod.plan(inventory, ["run_pipeline"], [ORCHESTRATOR_RECORD], str(tmp_path / "skill"),
                    [LIGHTWEIGHT_DECLARATION])
    [check] = plan["files"][0]["checks"]
    assert "alternatives" not in check and "bound" not in check
    plan = mod.plan(inventory[:1], ["run_pipeline"], [ORCHESTRATOR_RECORD], str(tmp_path / "skill"),
                    [LIGHTWEIGHT_DECLARATION])
    assert plan["files"][0]["checks"][0]["bound"] == [{**LIGHTWEIGHT_BOUND, "form": 0}], "alone in its block"


def test_one_declaration_recorded_twice_binds_a_form(tmp_path):
    """A declaration the surface records twice, at one file and line (as a namespace member and as an export), is one
    declaration: a form whose citation names it is bound to it, not left unbound as naming two."""
    twice = {**HOMONYMS, "exports": [ORCHESTRATOR_RECORD, {**ORCHESTRATOR_RECORD, "origin": "namespace"}]}
    plan = json.loads(_homonym_plan(tmp_path, {"SKILL.md": HOMONYM_SKILL}, twice).stdout)
    assert _homonym_check(plan)["bound"] == [ORCHESTRATOR_BOUND, LIGHTWEIGHT_BOUND]


# #921: after a `readByEye` rerun of `surface`, a name has the extraction's record and a per-file (by-eye) record with
# no line in one file. The extraction's line wins there: the check, its candidates and its bindings use it, and a
# record with no line stands in only for a file the extraction gave no line for.
CONFIG = "src/pkg/config.py"
LEGACY = "src/pkg/legacy.py"
CONFIGURE_SIG = "def configure(path, *, strict=False):"
CONFIGURE_RECORD = {"name": "configure", "kind": "function", "file": CONFIG, "line": 132,
                    "signatureLine": CONFIGURE_SIG, "origin": "extraction"}
CONFIGURE_BY_EYE = {"name": "configure", "kind": None, "file": CONFIG, "line": None, "signatureLine": None,
                    "origin": "per-file"}
LEGACY_RECORD = {"name": "configure", "kind": "function", "file": LEGACY, "line": 20,
                 "signatureLine": "def configure(path):", "origin": "extraction"}
# A `--name` record: no file, no line.
CONFIGURE_NAMED = {"name": "configure", "kind": None, "file": None, "line": None, "signatureLine": None,
                   "origin": "by-eye"}
CONFIGURE_FORM = {"name": "configure", "kind": "function", "params": "path, *, strict=False"}
CONFIGURE_FORMS = [{**CONFIGURE_FORM, "at": "SKILL.md:3"},
                   {"name": "configure", "kind": "function", "params": "path", "at": "SKILL.md:7"}]
# SKILL.md's line 3 writes the first form and cites its file with no line; its line 7 writes the second and cites
# the legacy declaration at its line.
CONFIGURE_SKILL = (f"# Demo\n\n`configure(path, *, strict=False)` reads the settings [AST:{CONFIG}].\n\n{APART}\n\n"
                   f"`configure(path)` is the legacy reader [AST:{LEGACY}:L20].\n")


def test_a_record_with_a_line_sorts_before_a_line_less_one_of_its_file():
    """#921: of a name's records in one file, the extraction's, with a line, comes before a by-eye one with none, in
    either input order, and a record with no file (or a blank one) stays last. A line that is no line number sorts
    as none, so it never breaks the sort."""
    blank = {**CONFIGURE_BY_EYE, "file": "  "}
    for exports in ([CONFIGURE_BY_EYE, CONFIGURE_RECORD, CONFIGURE_NAMED, blank],
                    [CONFIGURE_NAMED, blank, CONFIGURE_RECORD, CONFIGURE_BY_EYE]):
        assert mod._records_by_name(exports)["configure"] == [CONFIGURE_RECORD, CONFIGURE_BY_EYE,
                                                               CONFIGURE_NAMED, blank]
    textual = {**CONFIGURE_RECORD, "line": "132"}
    assert mod._records_by_name([textual, CONFIGURE_RECORD])["configure"] == [CONFIGURE_RECORD, textual]


@pytest.mark.parametrize("exports, at, candidates", [
    ([CONFIGURE_RECORD, CONFIGURE_BY_EYE], (CONFIG, 132, CONFIGURE_SIG), []),
    ([CONFIGURE_BY_EYE, CONFIGURE_RECORD], (CONFIG, 132, CONFIGURE_SIG), []),
    ([{**CONFIGURE_BY_EYE, "file": f"./{CONFIG}"}, CONFIGURE_RECORD], (CONFIG, 132, CONFIGURE_SIG), []),
    ([CONFIGURE_BY_EYE, CONFIGURE_RECORD, LEGACY_RECORD], (CONFIG, 132, CONFIGURE_SIG),
     [(CONFIG, 132), (LEGACY, 20)]),
    ([CONFIGURE_RECORD, {**CONFIGURE_BY_EYE, "file": LEGACY}], (CONFIG, 132, CONFIGURE_SIG),
     [(CONFIG, 132), (LEGACY, None)]),
    ([CONFIGURE_BY_EYE], (CONFIG, None, None), []),
    ([CONFIGURE_BY_EYE, {**CONFIGURE_RECORD, "line": 300}, CONFIGURE_RECORD], (CONFIG, 132, CONFIGURE_SIG), []),
    ([CONFIGURE_NAMED, {**CONFIGURE_BY_EYE, "file": "  "}, CONFIGURE_BY_EYE], (CONFIG, None, None), []),
], ids=["extraction-then-by-eye", "by-eye-then-extraction", "a-by-eye-path-spelled-with-dot-slash",
        "a-homonym-the-skill-does-not-settle", "a-line-less-record-alone-in-its-file", "a-by-eye-record-alone",
        "two-lines-of-one-file", "records-with-no-file"])
def test_the_extraction_s_line_wins_in_its_file(tmp_path, exports, at, candidates):
    """#921: a by-eye record with no line sorted before the extraction's record of its file, so the check was
    planned at it with `line` and `signatureLine` null, and the judge had to find the declaration by hand; beside a
    homonym it was also a candidate with no line. The check now sits at the extraction's record, however either
    writes the file's path, and the candidates of a name the skill's citations do not settle are its declarations.
    A line-less record still stands in for a file no record gives a line (it stays a candidate, or alone is the
    check), and a record with no file is never planned over one with a file."""
    tree = {"SKILL.md": f"# Demo\n\n`configure` reads the settings [AST:{CONFIG}:L132] or the legacy ones "
                        f"[AST:{LEGACY}:L20].\n"}
    plan = _plan_in(tmp_path, tree, [CONFIGURE_FORM], exports)
    assert plan["compared"] == 1
    [group] = plan["files"]
    [check] = group["checks"]
    assert (group["file"], check["line"], check["signatureLine"]) == at
    assert [(c["file"], c["line"]) for c in check.get("candidates", [])] == candidates


def test_a_by_eye_record_alone_plans_no_line_and_is_scored_at_the_judge_s(tmp_path):
    """#1022: a name read by eye alone in its file has a per-file record, which lists names only, so plan writes its
    check, and a form bound to it, with `line` and `signatureLine` null, as the module docstring's plan output says.
    coverage-check.md section 2 tells the judge to find the declaration in that file and give its line on the
    mismatch: score records it there, bound or not. A mismatch that copies the null `line` breaks the schema."""
    doc = " ".join(mod.__doc__.split())
    assert ("`line` and `signatureLine` are null on a check, a candidate or a `bound` entry whose surface record has "
            "no line: a name read by eye alone in its file, whose per-file result lists names only, or a record "
            "with no file.") in doc
    # A check whose record has no file names no file to read, so the docstring never says a judge finds it there,
    # and its judge names a bound file as its result's `file`, since score refuses a blank one (#1061).
    assert ("The judge finds a declaration that has a file in that `file` and gives its mismatch the line it found "
            "there (#1022). A check whose record has no file has a bound form and sits under the `files[]` entry \"\", "
            "which names no file to read: a judge compares only its `bound` forms, each at its bound declaration, and "
            "its `imports` and `members`, each `members` item at the bound declaration it gives (plan leaves out one "
            "with none), and gives its result the first check's first `bound` file as `file`, which score refuses "
            "blank. A name "
            "that no surface record locates in a file and none of whose forms is bound gets no check (#1061): "
            "`notCompared` lists it, and score with --plan leaves it out of Signature Accuracy and names it in "
            "`warnings`.") in doc
    _write(tmp_path / "skill" / "SKILL.md", f"# Demo\n\n`configure(path, *, strict=False)` reads [AST:{CONFIG}].\n")
    inventory = _write(tmp_path / "inventory.json", {"exports": [CONFIGURE_FORMS[0]], "cross_check_mismatches": []})
    surface = _write(tmp_path / "surface.json", {"exports": [CONFIGURE_BY_EYE], "sets": {"all": ["configure"]}})
    found = {"name": "configure", "line": 132, "source_sig": "(path)", "documented_sig": "(path, *, strict=False)",
             "issue": "the source takes no `strict`"}
    for skill in (["--skill-dir", str(tmp_path / "skill")], []):
        plan = tmp_path / "signature-plan.json"
        proc = _run("plan", "--inventory", inventory, "--surface", surface, *skill, "--output", str(plan))
        assert proc.returncode == 0, proc.stderr
        [check] = json.loads(plan.read_bytes())["files"][0]["checks"]
        assert (check["line"], check["signatureLine"]) == (None, None)
        assert check.get("bound", []) == ([{"form": 0, "file": CONFIG, "line": None, "signatureLine": None}]
                                          if skill else [])
        for line, code in ((132, 0), (None, 2)):
            results = _write(tmp_path / "s.txt", json.dumps({"file": CONFIG, "signature_mismatches": [
                {**found, "line": line}]}))
            proc = _run("score", "--inventory", inventory, "--surface", surface, "--plan", str(plan),
                        "--results", results)
            assert proc.returncode == code, proc.stdout + proc.stderr
            out = json.loads(proc.stdout)
            if code:
                assert out["violations"] == ["s.txt.signature_mismatches[0]: `line` must be a line number (an "
                                             "integer from 1)"]
            else:
                assert [(m["file"], m["line"]) for m in out["mismatches"]] == [(CONFIG, 132)]


@pytest.mark.parametrize("exports", [
    [{**CONFIGURE_BY_EYE, "file": f"./{CONFIG}"}, CONFIGURE_RECORD, LEGACY_RECORD],
    [CONFIGURE_BY_EYE, CONFIGURE_RECORD, LEGACY_RECORD],
], ids=["a-by-eye-path-spelled-with-dot-slash", "a-by-eye-record-of-the-same-spelling"])
def test_the_cited_file_s_check_keeps_the_extraction_s_line(tmp_path, exports):
    """#921: of a homonym's files, the skill cites only the extraction's on a line that names it, so the check sits
    in that file, at the extraction's record there, not at a by-eye record of it with no line (one whose `./`
    spelling sorts first by raw path included), and lists no candidates."""
    tree = {"SKILL.md": f"# Demo\n\n`configure` reads the settings [AST:{CONFIG}:L132].\n"}
    plan = _plan_in(tmp_path, tree, [CONFIGURE_FORM], exports)
    [group] = plan["files"]
    [check] = group["checks"]
    assert (group["file"], check["line"], check["signatureLine"]) == (CONFIG, 132, CONFIGURE_SIG)
    assert "candidates" not in check


@pytest.mark.parametrize("exports, bound", [
    ([CONFIGURE_BY_EYE, CONFIGURE_RECORD], [(0, CONFIG, 132)]),
    ([{**CONFIGURE_BY_EYE, "file": f"./{CONFIG}"}, CONFIGURE_RECORD], [(0, CONFIG, 132)]),
    ([CONFIGURE_BY_EYE, CONFIGURE_RECORD, LEGACY_RECORD], [(0, CONFIG, 132), (1, LEGACY, 20)]),
    ([CONFIGURE_BY_EYE, {**CONFIGURE_RECORD, "line": 300}, CONFIGURE_RECORD], []),
], ids=["a-file-only-citation", "a-file-only-citation-beside-a-dot-slash-record", "a-homonym-each-form-cited",
        "two-lines-of-one-file"])
def test_a_by_eye_record_beside_the_extraction_s_is_no_other_declaration(tmp_path, exports, bound):
    """#921 with #918: a by-eye record with no line beside the extraction's record of its file counted as a second
    declaration there, so a form whose citation names that file with no line named two and was bound to nothing,
    beside a homonym too. It is now the one declaration the extraction records there, so the form is bound to it, at
    its line. A file the extraction records at two lines still has two declarations a citation of the file names,
    and binds nothing."""
    plan = _plan_in(tmp_path, {"SKILL.md": CONFIGURE_SKILL}, CONFIGURE_FORMS, exports)
    assert _bound(plan, "configure") == bound


def test_two_entries_of_one_form_bind_it_by_all_their_places(tmp_path):
    """Two entries that say the same thing are one form: its own citations are those of both places, so one place
    that names the runner binds it, and a second place that names the orchestrator leaves it bound to neither. A
    second place that is the orchestrator form's own line writes two forms that differ, so its citation binds
    neither of them: the orchestrator's form, written only there, is left unbound, and the runner's is bound by
    its other place."""
    tree = {"SKILL.md": f"{HOMONYM_SKILL}\n`run_pipeline(steps)`.\n"}
    lightweight = _run_pipeline()[1]
    plan = json.loads(_homonym_plan(tmp_path / "one", tree, inventory=[
        _run_pipeline()[0], lightweight, {**lightweight, "at": "SKILL.md:9"}]).stdout)
    assert _homonym_check(plan)["bound"] == [ORCHESTRATOR_BOUND, LIGHTWEIGHT_BOUND]
    cited = {"SKILL.md": f"{HOMONYM_SKILL}\n`run_pipeline(steps)` [AST:{ORCHESTRATOR}:L53].\n"}
    plan = json.loads(_homonym_plan(tmp_path / "two", cited, inventory=[
        _run_pipeline()[0], lightweight, {**lightweight, "at": "SKILL.md:9"}]).stdout)
    assert _homonym_check(plan)["bound"] == [ORCHESTRATOR_BOUND]
    plan = json.loads(_homonym_plan(tmp_path / "shared", tree, inventory=[
        _run_pipeline()[0], lightweight, {**lightweight, "at": "SKILL.md:3"}]).stdout)
    assert _homonym_check(plan)["bound"] == [LIGHTWEIGHT_BOUND]


def _plan_in(tmp_path: Path, tree: dict[str, str], inventory: list[dict], exports: list[dict],
             others: list[dict] | None = None, names: list[str] | None = None,
             internal: list[dict] | None = None) -> dict:
    """mod.plan over `inventory`, the surface `exports`, `others` and `internal` (its `internalDeclarations`), with the
    skill `tree` as its skill_dir."""
    for rel, text in tree.items():
        _write(tmp_path / "skill" / rel, text)
    names = names if names is not None else sorted({e["name"] for e in inventory})
    return mod.plan(inventory, names, exports, str(tmp_path / "skill"), others, internal)


def _bound(plan: dict, name: str) -> list[tuple]:
    """(form, file, line) of each form plan bound for `name`'s check."""
    [check] = [c for group in plan["files"] for c in group["checks"] if c["name"] == name]
    return [(b["form"], b["file"], b["line"]) for b in check.get("bound", [])]


def _without_the_edge_rules(monkeypatch) -> None:
    """plan as it read a form's citations before the shared-place and body-span rules: every place's citations,
    and a declaration named at its line alone."""
    monkeypatch.setattr(mod, "_shared_places", lambda inventory: {})
    monkeypatch.setattr(mod, "_span_end", lambda located, file, line: None)


# #918, a place shared by two forms (oms-storybook-react-vite references/core-api.md:102): a table row documents
# core's composeStories and quotes React's form as a contrast, citing only core's declaration.
CORE = "code/core/src/preview-api/modules/store/csf/portable-stories.ts"
CORE_COMPOSE_RECORDS = [
    {"name": "composeStories", "kind": "function", "file": CORE, "line": 274,
     "signatureLine": "export function composeStories<TModule extends Store_CSFExports>(", "origin": "extraction"},
    {"name": "composeStories", "kind": "function", "file": REACT, "line": 148,
     "signatureLine": "export function composeStories<TModule extends Store_CSFExports<ReactRenderer, any>>(",
     "origin": "extraction"},
]
CORE_FORM = {"name": "composeStories", "kind": "function",
             "params": "storiesImport: TModule, globalConfig: ProjectAnnotations<Renderer>, "
                       "composeStoryFn: ComposeStoryFn = defaultComposeStory"}
REACT_FORM = {"name": "composeStories", "kind": "function", "params": "csfExports, projectAnnotations?"}
CONTRAST_ROW = ("| `composeStories` | function | Core's renderer-agnostic form: `composeStories("
                "storiesImport: TModule, globalConfig: ProjectAnnotations<Renderer>, "
                "composeStoryFn: ComposeStoryFn = defaultComposeStory)`. "
                "Story authors on React+Vite import `composeStories(csfExports, projectAnnotations?)` from "
                f"`@storybook/react-vite` instead. | `[AST:{CORE}:L274]` |")
# references/core-api.md's line 3 is the contrast row; its line 5, no place of a form, cites React's declaration, so
# the skill cites both files on a line that names composeStories and the check offers both as candidates (#830).
CORE_API = (f"| Export | Kind | Description | Source |\n| --- | --- | --- | --- |\n{CONTRAST_ROW}\n\n"
            f"Story authors import `composeStories` from `@storybook/react-vite` `[AST:{REACT}:L148]`.\n")
# SKILL.md's line 3 is a row of React's form alone.
REACT_ROW = ("| Export | Import | Description | Source |\n| --- | --- | --- | --- |\n"
             "| `composeStories` | `@storybook/react-vite` | `composeStories(csfExports, projectAnnotations?)`: render "
             f"stories in Vitest | `[AST:{REACT}:L148]` |\n")


def test_a_place_that_writes_two_forms_binds_neither(tmp_path, monkeypatch):
    """#918 (oms-storybook-react-vite composeStories): the contrast row writes core's form and React's, and cites
    core's declaration alone. Read for both forms, its citation bound React's form to core's declaration, where
    the judge found core's required `globalConfig` missing: a Critical false positive. A place that writes two
    forms of the name that differ gives none of them a citation, so each is compared as one with no own citation:
    byte for byte the plan of an inventory with no `at`, the check at the first record with both records as
    candidates, React's form matching the one it was written for."""
    tree = {"references/core-api.md": CORE_API}
    at = "references/core-api.md:3"
    inventory = [{**CORE_FORM, "at": at}, {**REACT_FORM, "at": at}]
    plan = _plan_in(tmp_path, tree, inventory, CORE_COMPOSE_RECORDS)
    assert _bound(plan, "composeStories") == []
    [check] = plan["files"][0]["checks"]
    assert [(c["file"], c["line"]) for c in check["candidates"]] == [(CORE, 274), (REACT, 148)]
    bare = [{k: v for k, v in e.items() if k != "at"} for e in inventory]
    assert plan == _plan_in(tmp_path / "bare", tree, bare, CORE_COMPOSE_RECORDS)
    _without_the_edge_rules(monkeypatch)
    assert _bound(_plan_in(tmp_path / "before", tree, inventory, CORE_COMPOSE_RECORDS), "composeStories") == [
        (0, CORE, 274), (1, CORE, 274)], "the false positive: React's form bound to core's declaration"


def test_a_form_at_a_shared_place_is_bound_by_its_other_places(tmp_path):
    """#918: React's form is also written in SKILL.md's row, which cites React's declaration alone. Its own
    citations are those of its other places, as for any form written at several places, so it is bound to
    React's declaration; core's form, written only at the shared row, stays unbound and keeps the candidates."""
    tree = {"references/core-api.md": CORE_API, "SKILL.md": REACT_ROW}
    inventory = [{**CORE_FORM, "at": "references/core-api.md:3"}, {**REACT_FORM, "at": "references/core-api.md:3"},
                 {**REACT_FORM, "at": "SKILL.md:3"}]
    plan = _plan_in(tmp_path, tree, inventory, CORE_COMPOSE_RECORDS)
    assert _bound(plan, "composeStories") == [(1, REACT, 148)]
    assert "candidates" in plan["files"][0]["checks"][0]


@pytest.mark.parametrize("entries, bound", [
    ([REACT_FORM, REACT_FORM], [(0, CORE, 274)]),
    ([REACT_FORM, {**REACT_FORM, "signature_form": "partial"}], [(0, CORE, 274)]),
    ([REACT_FORM, {"name": "composeStories", "kind": "function", "description": "Named, with no form."}],
     [(0, CORE, 274)]),
    ([REACT_FORM, {"name": "composeStory", "kind": "function", "params": "story, componentAnnotations"}],
     [(0, CORE, 274)]),
    ([REACT_FORM, {"name": "composeStories", "kind": "method", "owner": "portable", "params": "stories"}],
     [(0, CORE, 274)]),
    ([{**REACT_FORM, "params": "csfExports"}, {**REACT_FORM, "params": "csfExports, projectAnnotations"},
      {**REACT_FORM, "params": "csfExports, projectAnnotations, composeStoryFn"}], []),
], ids=["one-form-written-twice", "one-form-and-its-partial-label", "an-entry-with-no-form",
        "another-name-s-form", "a-method-of-the-name", "overloads-of-one-declaration"])
def test_only_two_forms_of_the_name_that_differ_share_a_place(tmp_path, entries, bound):
    """#918: entries that say the same thing at one place (the partial label aside) are one form, and their place
    still binds it; an entry with no form writes no form there, another name's form is no form of this name, and
    neither is a `method` of the name (a method, never compared as the name's form). A row of several overloads of
    one of the name's two declarations writes forms that differ, so it binds none of them: each is compared as one
    with no own citation, as before #918 bound any."""
    inventory = [{**entry, "at": "references/core-api.md:3"} for entry in entries]
    exports = [*CORE_COMPOSE_RECORDS, {"name": "composeStory", "kind": "function", "file": CORE, "line": 90,
                                       "signatureLine": "export function composeStory(", "origin": "extraction"}]
    plan = _plan_in(tmp_path, {"references/core-api.md": CORE_API}, inventory, exports, names=["composeStories"])
    assert _bound(plan, "composeStories") == bound


CORE_PER_FILE = {"name": "composeStories", "kind": None, "file": CORE, "line": None, "signatureLine": None,
                 "origin": "per-file"}


@pytest.mark.parametrize("exports, others, bound", [
    (CORE_COMPOSE_RECORDS[:1], None, [(0, CORE, 274), (1, CORE, 274)]),
    ([CORE_PER_FILE, *CORE_COMPOSE_RECORDS[:1]], None, [(0, CORE, 274), (1, CORE, 274)]),
    ([*CORE_COMPOSE_RECORDS[:1], {**CORE_COMPOSE_RECORDS[0], "line": 300}], None, []),
    (CORE_COMPOSE_RECORDS[:1], CORE_COMPOSE_RECORDS[1:], []),
    ([*CORE_COMPOSE_RECORDS[:1], {**CORE_PER_FILE, "file": REACT}], None, []),
], ids=["one-declaration", "a-per-file-record-beside-it", "two-lines-of-one-file", "an-other-declaration-elsewhere",
        "a-per-file-record-in-another-file"])
def test_a_shared_place_of_a_name_declared_once_still_binds(tmp_path, exports, others, bound):
    """#918 (oms-storybook-react-vite actions, mocked and spyOn): a row of a name's overloads writes forms that
    differ, but a name declared once, in one file and at one line there (a per-file record with no line beside it
    is no other declaration), has no other declaration its citation could bind a form to. Its shared place keeps
    its citations, so each form is bound to that declaration, at its line, where the check of mocked and spyOn
    gave none before #921. A name declared at two lines of one file, or in two files (an `otherDeclarations` entry or a
    per-file record with no line included), gives a shared place's forms no citation."""
    at = "references/core-api.md:3"
    inventory = [{**CORE_FORM, "at": at}, {**REACT_FORM, "at": at}]
    plan = _plan_in(tmp_path, {"references/core-api.md": CORE_API}, inventory, exports, others)
    assert _bound(plan, "composeStories") == bound
    if exports[0] is CORE_PER_FILE:
        assert plan["files"][0]["checks"][0]["line"] == 274, "the extraction's line wins in its file (#921)"


# #918, a citation in a declaration's body (oms-cognee references/pipelines-and-datapoints.md): the extraction
# records no declaration's last line, so a declaration's span runs from its line to the line before the next
# declaration the surface records in its file, of any name, or to the end of the file.
TYPED_ORCHESTRATOR = ("```python\nasync def run_pipeline(\n    tasks: list[Task] | None = None,\n    data=None,\n"
                      "    datasets: list[str] | None = None,\n)\n```\n")
LIGHTWEIGHT_USAGE = ("```python\nfrom cognee.pipelines import task, run_pipeline\n\nresults = await run_pipeline(\n"
                     "    [classify(), extract(graph_model=KnowledgeGraph)],\n    data=raw_input,\n)\n```\n")
# SKILL.md: the typed orchestrator block's `def` line is 4, the line after it cites the orchestrator's body (11);
# the usage block's call is line 16, the line after it cites the runner's body (21).
BODY_SKILL = (f"# Demo\n\n{TYPED_ORCHESTRATOR}\n`tasks` is a task list or a resolver. "
              f"[SRC:{ORCHESTRATOR}:L70-L79]\n\n{LIGHTWEIGHT_USAGE}\n- Each step receives the previous step's "
              f"output. [SRC:{LIGHTWEIGHT}:L46-L61]\n")
TYPED_ORCHESTRATOR_FORM = {"name": "run_pipeline", "kind": "function",
                           "params": "tasks: list[Task] | None = None, data=None, datasets: list[str] | None = None",
                           "at": "SKILL.md:4"}
LIGHTWEIGHT_USAGE_FORM = {"name": "run_pipeline", "kind": "function",
                          "usage_signature": "run_pipeline([classify(), extract(graph_model=KnowledgeGraph)], "
                                             "data=raw_input)", "at": "SKILL.md:16"}


def test_a_citation_in_a_declaration_s_body_names_it(tmp_path, monkeypatch):
    """#918 (oms-cognee run_pipeline): the typed orchestrator block is followed by a citation of pipeline.py's
    L70-L79, inside the orchestrator declared at its L53, and the lightweight usage block by one of
    run_pipeline.py's L46-L61, inside the runner declared at its L37. Neither range holds a `def` line, so read at
    its line alone neither named a declaration and both forms were compared with the surface's record. A citation
    of a declaration's body names it: each form is bound to its own function."""
    inventory = [TYPED_ORCHESTRATOR_FORM, LIGHTWEIGHT_USAGE_FORM]
    plan = _plan_in(tmp_path, {"SKILL.md": BODY_SKILL}, inventory, [ORCHESTRATOR_RECORD], [LIGHTWEIGHT_DECLARATION])
    assert _bound(plan, "run_pipeline") == [(0, ORCHESTRATOR, 53), (1, LIGHTWEIGHT, 37)]
    _without_the_edge_rules(monkeypatch)
    plan = _plan_in(tmp_path / "before", {"SKILL.md": BODY_SKILL}, inventory, [ORCHESTRATOR_RECORD],
                    [LIGHTWEIGHT_DECLARATION])
    assert _bound(plan, "run_pipeline") == []


RUN_STEPS = {"name": "run_steps", "kind": "function", "file": LIGHTWEIGHT, "line": 80,
             "signatureLine": "async def run_steps(", "origin": "extraction"}


@pytest.mark.parametrize("cited, exports, others, bound", [
    ("L82", [ORCHESTRATOR_RECORD, RUN_STEPS], [LIGHTWEIGHT_DECLARATION], []),
    ("L82", [ORCHESTRATOR_RECORD], [LIGHTWEIGHT_DECLARATION, {**RUN_STEPS, "name": "run_steps_now"}], []),
    ("L60-L85", [ORCHESTRATOR_RECORD, RUN_STEPS], [LIGHTWEIGHT_DECLARATION], [(0, LIGHTWEIGHT, 37)]),
    ("L79", [ORCHESTRATOR_RECORD, RUN_STEPS], [LIGHTWEIGHT_DECLARATION], [(0, LIGHTWEIGHT, 37)]),
    ("L82", [ORCHESTRATOR_RECORD], [LIGHTWEIGHT_DECLARATION], [(0, LIGHTWEIGHT, 37)]),
    ("L36", [ORCHESTRATOR_RECORD], [LIGHTWEIGHT_DECLARATION], []),
], ids=["past-the-next-declaration", "past-another-name-s-other-declaration", "a-range-that-reaches-into-it",
        "its-last-line", "no-declaration-follows-it", "the-line-above-it"])
def test_a_declaration_s_span_ends_before_the_next_one_in_its_file(tmp_path, cited, exports, others, bound):
    """#918: a declaration's span ends on the line before the next declaration the surface records in its file,
    of any name, an exported one or an other declaration, and runs to the end of the file when none follows.
    A citation past it names nothing, one that reaches into it names it."""
    tree = {"SKILL.md": f"# Demo\n\n`run_pipeline(steps)` hands each step on [SRC:{LIGHTWEIGHT}:{cited}].\n"}
    inventory = [{"name": "run_pipeline", "kind": "function", "params": "steps", "at": "SKILL.md:3"}]
    plan = _plan_in(tmp_path, tree, inventory, exports, others, names=["run_pipeline"])
    assert _bound(plan, "run_pipeline") == bound


@pytest.mark.parametrize("cited, bound", [
    (f"[AST:{REACT}:L60-L70]", [(0, REACT, 40)]),
    (f"[AST:{REACT}:L95]", [(0, REACT, 90)]),
    (f"[AST:{REACT}:L90]", [(0, REACT, 90)]),
    (f"[AST:{REACT}:L89]", [(0, REACT, 40)]),
    (f"[AST:{REACT}:L80-L95]", []),
    (f"[AST:{REACT}:L60] [AST:{REACT}:L95]", []),
], ids=["the-first-one-s-body", "the-second-one-s-body", "the-second-one-s-line", "the-first-one-s-last-line",
        "a-range-over-both", "a-line-of-each"])
def test_a_citation_of_two_declarations_bodies_names_both(tmp_path, cited, bound):
    """#918: two declarations of the name in one file each span up to the next: the first ends on the line before
    the second's, which names the second alone. A citation names each one it holds a line of, and a form whose
    citations name both is bound to neither."""
    twice = [*COMPOSE_RECORDS, {**COMPOSE_RECORDS[1], "line": 90}]
    tree = {"SKILL.md": f"# Demo\n\n`composeStories(x)` {cited}\n"}
    plan = _plan_in(tmp_path, tree, [{**COMPOSE, "at": "SKILL.md:3"}], twice)
    assert _bound(plan, "composeStories") == bound


def test_the_edge_rules_change_nothing_else(tmp_path, monkeypatch):
    """#918: on a skill where no place writes two forms of a name and no citation reads a declaration's body
    without its line (citations at a `def` line, a range that holds it, a file with no line, the lines above a
    declaration, one form written twice at one place), plan is what it was before the shared-place and body-span
    rules, the check, its candidates and its `bound` alike."""
    skill = (f"# Demo\n\n{ORCHESTRATOR_LINE}\n\n{APART}\n\n{LIGHTWEIGHT_LINE}\n\n"
             f"`run_pipeline(steps)` and its loop [SRC:{LIGHTWEIGHT}:L30-50].\n\n"
             f"`run_pipeline(steps, data)` imports its helpers first [SRC:{LIGHTWEIGHT}:L1-36].\n\n"
             f"`composeStories(csfExports, projectAnnotations?)` [AST:{REACT}:L40]\n\n{APART}\n\n"
             f"`composeStories(stories)` [AST:{VUE}]\n")
    inventory = [*_run_pipeline("SKILL.md:3", "SKILL.md:7"),
                 {"name": "run_pipeline", "kind": "function", "usage_signature": "run_pipeline(steps)",
                  "at": "SKILL.md:9"},
                 {"name": "run_pipeline", "kind": "function", "params": "steps, data", "at": "SKILL.md:11"},
                 {**COMPOSE, "at": "SKILL.md:13"}, {**COMPOSE, "at": "SKILL.md:13"},
                 {"name": "composeStories", "kind": "function", "usage_signature": "composeStories(stories)",
                  "at": "SKILL.md:17"}]
    exports = [ORCHESTRATOR_RECORD, *COMPOSE_RECORDS]
    plan = _plan_in(tmp_path, {"SKILL.md": skill}, inventory, exports, [LIGHTWEIGHT_DECLARATION])
    assert _bound(plan, "run_pipeline") == [(0, ORCHESTRATOR, 53), (1, LIGHTWEIGHT, 37), (3, LIGHTWEIGHT, 37)]
    assert _bound(plan, "composeStories") == [(0, REACT, 40), (1, VUE, 12)]
    _without_the_edge_rules(monkeypatch)
    assert plan == _plan_in(tmp_path / "before", {"SKILL.md": skill}, inventory, exports, [LIGHTWEIGHT_DECLARATION])


LIGHTWEIGHT_MISMATCH = {"name": "run_pipeline", "line": 37, "file": LIGHTWEIGHT, "form": 1,
                        "source_sig": "(steps: list[BoundTask], *, data: Any = None, context: dict | None = None) "
                                      "-> list",
                        "documented_sig": "(steps, *, data=None, context=None) -> list[Any]",
                        "issue": "the return type is `list`, not `list[Any]`"}


def _homonym_score(tmp_path: Path, mismatches: list[dict], tree: dict | None = None, plan: bool = True) -> dict:
    """score of `mismatches`, reported from the orchestrator's group, with the plan of `tree` (HOMONYM_SKILL)."""
    output = tmp_path / "signature-plan.json"
    _homonym_plan(tmp_path, {"SKILL.md": HOMONYM_SKILL} if tree is None else tree, output=output)
    results = _write(tmp_path / "s.txt", json.dumps({"file": ORCHESTRATOR, "signature_mismatches": mismatches}))
    gaps = tmp_path / "signature-gaps.json"
    args = ["--plan", str(output)] if plan else []
    proc = _run("score", "--inventory", str(tmp_path / "inventory.json"), "--surface", str(tmp_path / "surface.json"),
                *args, "--results", results, "--gaps-output", str(gaps))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return {**json.loads(proc.stdout), "gaps": json.loads(gaps.read_text(encoding="utf-8"))}


def test_a_bound_form_s_mismatch_is_taken_at_its_declaration(tmp_path):
    """#918: the judge compared the lightweight form with the runner alone and reports its mismatch there, from
    the orchestrator's group: it is recorded at the runner's file and line, with no warning, its gap titled by its
    form as before. The bound declaration is no name, set or count. Without the plan its file is no file the check
    offered, as before: a warning, at the result's file."""
    out = _homonym_score(tmp_path, [LIGHTWEIGHT_MISMATCH])
    assert [(m["file"], m["line"], m["severity"]) for m in out["mismatches"]] == [(LIGHTWEIGHT, 37, "Critical")]
    assert not any("run_pipeline" in w for w in out["warnings"]), out["warnings"]
    [gap] = out["gaps"]
    assert (gap["source"], gap["title"]) == (f"{LIGHTWEIGHT}:37", "Signature mismatch: run_pipeline (form 2 of 2)")
    assert (out["comparedNames"], out["totalDocumented"], out["totalTypes"]) == (["run_pipeline"], 1, 0)
    out = _homonym_score(tmp_path / "no-plan", [LIGHTWEIGHT_MISMATCH], plan=False)
    assert [(m["file"], m["line"]) for m in out["mismatches"]] == [(ORCHESTRATOR, 37)]
    assert any(f"`{LIGHTWEIGHT}`, no file the plan offered its check at" in w for w in out["warnings"])


@pytest.mark.parametrize("named", [ORCHESTRATOR, None, "./" + ORCHESTRATOR], ids=["another-file", "none", "dotted"])
def test_a_bound_form_s_mismatch_named_elsewhere_is_taken_at_its_declaration(tmp_path, named):
    """#918: a judge that reports the bound lightweight form at the orchestrator (or names no file, from the
    orchestrator's group) is listed in `warnings`, and the mismatch is taken at the declaration the form is bound
    to, at its line, never at the orchestrator."""
    mismatch = {**LIGHTWEIGHT_MISMATCH, "file": named, "line": 53}
    out = _homonym_score(tmp_path, [mismatch])
    assert [(m["file"], m["line"]) for m in out["mismatches"]] == [(LIGHTWEIGHT, 37)]
    assert [g["source"] for g in out["gaps"]] == [f"{LIGHTWEIGHT}:37"]
    assert [w for w in out["warnings"] if "run_pipeline" in w] == [
        f"{ORCHESTRATOR}:53: a signature mismatch for `run_pipeline` names `{ORCHESTRATOR}`, but its form 1 is "
        f"bound to the declaration at {LIGHTWEIGHT}:37: recorded there"]


def test_an_unbound_form_is_never_recorded_at_an_other_declaration(tmp_path):
    """#918: the orchestrator's form is bound to nothing (its prose cites nothing), so a mismatch the judge names
    the runner's file for is no file the plan offered its check at: a warning, at the result's file."""
    tree = {"SKILL.md": f"# Demo\n\n{ORCHESTRATOR_FORM}.\n\n{APART}\n\n{LIGHTWEIGHT_LINE}\n"}
    mismatch = {**LIGHTWEIGHT_MISMATCH, "form": 0, "documented_sig": "(tasks=None, data=None, datasets=None)",
                "source_sig": "(steps, *, data=None, context=None) -> list", "issue": "another function"}
    out = _homonym_score(tmp_path, [mismatch], tree)
    assert [(m["file"], m["line"]) for m in out["mismatches"]] == [(ORCHESTRATOR, 37)]
    assert any(f"`{LIGHTWEIGHT}`, no file the plan offered its check at" in w for w in out["warnings"])


@pytest.mark.parametrize("documented_sig", ["steps, data -> list[Any]", "run_pipeline(steps, data) -> list[Any]"],
                         ids=["bare", "with-the-name"])
def test_a_misquoted_bound_form_stays_at_its_declaration(tmp_path, documented_sig):
    """#919: the judge compared the lightweight form, bound to the runner, but wrote a `documented_sig` that quotes
    no form. The mismatch was moved to form 0 and recorded at the orchestrator's declaration, `(form 1 of 2)`; it
    now keeps form 1, so it is recorded at the runner's declaration, titled by its own form, with a warning."""
    out = _homonym_score(tmp_path, [{**LIGHTWEIGHT_MISMATCH, "documented_sig": documented_sig}])
    assert [(m["file"], m["line"], m["severity"]) for m in out["mismatches"]] == [(LIGHTWEIGHT, 37, "Critical")]
    [gap] = out["gaps"]
    assert (gap["source"], gap["title"]) == (f"{LIGHTWEIGHT}:37", "Signature mismatch: run_pipeline (form 2 of 2)")
    assert gap["issue"].endswith("(documented form 2 of 2: `(steps, *, data=None, context=None) -> list`)")
    assert [w for w in out["warnings"] if "run_pipeline" in w] == [
        f"{LIGHTWEIGHT}:37: a signature mismatch for `run_pipeline` names `form` 1, whose text its `documented_sig` "
        "is not, nor any other form's: graded against form 1 as a full form"]


CONTRADICTED_RUNNER = {**LIGHTWEIGHT_MISMATCH, "difference": "annotation-contradicted",
                       "source_sig": "(steps, *, data=None, context=None) -> list",
                       "issue": "the annotation says `list`; the body returns the steps' results"}


@pytest.mark.parametrize("line, evidence, bound, severity, fact", [
    # the declaration line is the bound one, 37, whatever line the judge gives, so a body line after it holds it
    (40, 38, {"run_pipeline": {0: {"file": LIGHTWEIGHT, "line": 37}}}, "Info", None),
    (40, 38, {}, "Critical", "evidence_line 38 is before the declaration"),
    # another form bound in that file, at 60, bounds the first one's body
    (37, 62, {"run_pipeline": {0: {"file": LIGHTWEIGHT, "line": 37}}, "run_tasks": {0: {"file": LIGHTWEIGHT,
                                                                                      "line": 60}}},
     "Critical", "evidence_line 62 is not before the next declaration in the file, at line 60"),
    (37, 62, {"run_pipeline": {0: {"file": LIGHTWEIGHT, "line": 37}}}, "Info", None),
], ids=["declaration-line-from-the-binding", "unbound", "next-declaration-from-a-binding", "no-later-binding"])
def test_a_bound_declaration_locates_the_lines_a_record_would(line, evidence, bound, severity, fact):
    """#918: a bound form's declaration line is its bound declaration's, and a bound declaration bounds the body
    of the one before it in its file as a surface record does (no --source-root: the line order alone)."""
    offered = {"run_pipeline": [ORCHESTRATOR]}
    mismatch = {**CONTRADICTED_RUNNER, "line": line, "evidence_line": evidence, "form": 0}
    out = mod.score([_run_pipeline()[1]], ["run_pipeline"], [ORCHESTRATOR_RECORD],
                    [{"file": ORCHESTRATOR, "signature_mismatches": [mismatch]}], offered=offered, bound=bound)
    assert [(m["file"], m["severity"]) for m in out["mismatches"]] == [
        (LIGHTWEIGHT if bound else ORCHESTRATOR, severity)]
    found = [w for w in out["warnings"] if "tagged annotation-contradicted" in w]
    assert (len(found) == 1 and fact in found[0]) if fact else found == [], found


def test_a_bound_form_is_graded_at_its_declaration_and_keeps_its_own_mismatch():
    """#918: a bound form's file is the one it is graded at, so a parameter-name difference at a TS declaration is
    Low there; and of a check that offered several files, an unbound form keeps one mismatch, its closest, while a
    bound form keeps the one at its declaration."""
    renamed = {"name": "composeStories", "line": 40, "source_sig": "(csfExports: T, annotations?: Annotations)",
               "documented_sig": "(csfExports, projectAnnotations?)", "issue": "the second parameter is renamed",
               "difference": "parameter-name"}
    usage = {"name": "composeStories", "kind": "function", "usage_signature": "composeStories(stories)"}
    wrong = {"name": "composeStories", "line": 12, "source_sig": "(csfExports: T, annotations?: Annotations)",
             "documented_sig": "composeStories(stories)", "issue": "a call", "form": 1}
    offered = {"composeStories": [REACT, VUE]}
    out = mod.score([COMPOSE, usage], ["composeStories"], COMPOSE_RECORDS, [{"file": REACT, "signature_mismatches": [
        renamed, {**wrong, "file": VUE}, {**wrong, "file": REACT, "line": 40, "difference": "parameter-name"}]}],
                    offered=offered, bound={"composeStories": {0: {"file": VUE, "line": 12}}})
    assert [(m["file"], m["line"], m["severity"], m["documented_sig"]) for m in out["mismatches"]] == [
        (REACT, 40, "Low", "composeStories(stories)"), (VUE, 12, "Low", "(csfExports, projectAnnotations?)")]
    assert any(f"names `{REACT}`, but its form 0 is bound to the declaration at {VUE}:12" in w
               for w in out["warnings"]), out["warnings"]


def test_the_plan_s_bindings_are_read_by_form(tmp_path):
    """load_plan_bound reads each check's `bound`, by name then form index; an item with no index or no file
    binds nothing."""
    plan = {"files": [{"file": ORCHESTRATOR, "checks": [{"name": "run_pipeline", "bound": [
        ORCHESTRATOR_BOUND, LIGHTWEIGHT_BOUND, {"form": True, "file": LIGHTWEIGHT, "line": 1},
        {"form": 2, "file": "", "line": 1}, {"form": -1, "file": LIGHTWEIGHT}, "x"]}, {"name": "other"}]}]}
    assert mod.load_plan_bound(_write(tmp_path / "plan.json", plan)) == {
        "run_pipeline": {0: {"file": ORCHESTRATOR, "line": 53}, 1: {"file": LIGHTWEIGHT, "line": 37}}}


# #918 with a record that has no file: storybook's `createTest`, which an entry point passes on through a star
# re-export the runner gives no file. The declaration it reaches is an other declaration of the name.
PORTABLE = "code/core/src/preview-api/modules/store/csf/portable-stories.ts"
PORTABLE_COPY = "code/core/template/stories/portable-stories.ts"
CREATE_TEST = {"name": "createTest", "kind": "function", "params": "story: Story, annotations?: Annotations",
               "return_type": "Test", "at": "SKILL.md:3"}
FILELESS = {"exports": [{"name": "createTest", "kind": None, "file": None, "line": None, "signatureLine": None,
                         "origin": "extraction"}],
            "otherDeclarations": [
                {"name": "createTest", "kind": "function", "file": PORTABLE_COPY, "line": 5,
                 "signatureLine": "export function createTest("},
                {"name": "createTest", "kind": "function", "file": PORTABLE, "line": 319,
                 "signatureLine": "export function createTest("}],
            "sets": {"all": ["createTest"]}}


def test_a_form_of_a_record_with_no_file_is_bound_to_the_declaration_it_cites(tmp_path):
    """#918: the check of a name whose only record has no file stays at that record, in the "" group, and binds its
    form to the other declaration its citation names at its line, never the copy the skill cites elsewhere. A
    mismatch the judge finds there is recorded there, and that line bounds the evidence of an
    annotation-contradicted one. The judge's result names the bound file as its `file`, as coverage-check.md section
    2 says, since one that echoes the "" entry breaks the schema and score exits 2 (#1061). Without --skill-dir no form is bound, so no judge has a file to read: the name gets
    no check and `notCompared` lists it (#1061)."""
    _write(tmp_path / "skill" / "SKILL.md",
           f"# Demo\n\n`createTest(story, annotations?)` builds a test [AST:{PORTABLE}:L319].\n\n"
           f"The template's createTest is a copy [SRC:{PORTABLE_COPY}:L40].\n")
    inventory = _write(tmp_path / "inventory.json", {"exports": [CREATE_TEST], "cross_check_mismatches": []})
    surface = _write(tmp_path / "surface.json", FILELESS)
    plan = tmp_path / "signature-plan.json"
    proc = _run("plan", "--inventory", inventory, "--surface", surface, "--skill-dir", str(tmp_path / "skill"),
                "--output", str(plan))
    assert proc.returncode == 0, proc.stderr
    documented = {"params": "story: Story, annotations?: Annotations", "return_type": "Test"}
    planned = json.loads(plan.read_text(encoding="utf-8"))
    assert planned["files"] == [{"file": "", "checks": [{
        "name": "createTest", "line": None, "signatureLine": None, "documented": documented,
        "bound": [{"form": 0, "file": PORTABLE, "line": 319, "signatureLine": "export function createTest("}]}]}]
    assert planned["notCompared"] == []
    without = json.loads(_run("plan", "--inventory", inventory, "--surface", surface).stdout)
    assert (without["files"], without["compared"], without["notCompared"]) == ([], 0, ["createTest"])
    mismatch = {"name": "createTest", "line": 325, "file": PORTABLE, "difference": "annotation-contradicted",
                "evidence_line": 322, "source_sig": "(story: Story, annotations?: Annotations): void",
                "documented_sig": "(story: Story, annotations?: Annotations): Test",
                "issue": "the annotation says `void`; the body returns the test"}
    echoed = _write(tmp_path / "echoed.txt", json.dumps({"file": "", "signature_mismatches": [mismatch]}))
    proc = _run("score", "--inventory", inventory, "--surface", surface, "--plan", str(plan), "--results", echoed)
    assert proc.returncode == 2 and "`file` must be a non-empty string" in proc.stdout, proc.stdout + proc.stderr
    results = _write(tmp_path / "s.txt", json.dumps({"file": PORTABLE, "signature_mismatches": [mismatch]}))
    proc = _run("score", "--inventory", inventory, "--surface", surface, "--plan", str(plan), "--results", results)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads(proc.stdout)
    # the declaration line is the bound one, 319, so the evidence at 322 is in its body
    assert [(m["file"], m["line"], m["severity"]) for m in out["mismatches"]] == [(PORTABLE, 319, "Info")]
    # No warning says the judge named another file; the extraction record has no kind, so Type Coverage names it
    # (#1020).
    assert out["warnings"] == [KINDLESS + "`createTest`"]
    assert (out["comparedNames"], out["totalDocumented"]) == (["createTest"], 1)
    out = json.loads(_run("score", "--inventory", inventory, "--surface", surface, "--results", results).stdout)
    assert [(m["file"], m["severity"]) for m in out["mismatches"]] == [(PORTABLE, "Critical")]
    assert any("evidence_line 322 is before the declaration" in w for w in out["warnings"]), out["warnings"]
    # #1188 review: the entry "" is named by an object that names its first check's first `bound` file, the `file` its
    # judge gives, so a response naming another file leaves it out and is refused.
    elsewhere = _write(tmp_path / "copy.txt", json.dumps({"file": PORTABLE_COPY, "signature_mismatches": []}))
    proc = _run("score", "--inventory", inventory, "--surface", surface, "--plan", str(plan), "--results", elsewhere)
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert json.loads(proc.stdout)["violations"] == [
        f'batches[1] ({elsewhere}): no result object names `{PORTABLE}` (the files[] entry "", by its first '
        "check's first `bound` file), a file the batch gave its judge"]


def test_a_form_bound_to_an_other_declaration_is_graded_at_its_file():
    """#918 review: a form bound to an other declaration is graded at that declaration's file. createTest's only
    record has no file, so the plan offers its check at none; bound to the TS declaration it cites, a renamed
    parameter there is Low, as at a TS file the plan offered. Unbound, the same mismatch is graded at the record's
    blank file: Critical."""
    renamed = {"name": "createTest", "line": 330, "file": PORTABLE, "difference": "parameter-name",
               "source_sig": "(story: Story, projectAnnotations?: Annotations): Test",
               "documented_sig": "(story: Story, annotations?: Annotations): Test",
               "issue": "the second parameter is `projectAnnotations`"}
    results = [{"file": PORTABLE, "signature_mismatches": [renamed]}]
    out = mod.score([CREATE_TEST], ["createTest"], FILELESS["exports"], results, offered={"createTest": [""]},
                    bound={"createTest": {0: {"file": PORTABLE, "line": 319}}})
    assert [(m["file"], m["line"], m["severity"]) for m in out["mismatches"]] == [(PORTABLE, 319, "Low")]
    assert (out["matchingSignatures"], out["totalDocumented"]) == (1, 1)
    out = mod.score([CREATE_TEST], ["createTest"], FILELESS["exports"], results, offered={"createTest": [""]})
    assert [m["severity"] for m in out["mismatches"]] == ["Critical"]


# #1061: a documented name no surface record locates in a file and none of whose forms is bound, such as
# oms-cocoindex's `LanceAsyncConnection`, an extraction gap the runner did not locate. Its check used to sit under the
# files[] entry "", which names no file: a judge result for "" breaks the schema, so score exits 2, and with no result
# score counted the name compared and matching.
LANCE = "LanceAsyncConnection"
LANCE_ENTRY = {"name": LANCE, "kind": "class", "params": "uri: str, *, read_consistency_interval=None",
               "at": "SKILL.md:3"}
LANCE_GAP = {"name": LANCE, "kind": None, "file": None, "line": None, "signatureLine": None, "origin": "extraction"}
NOT_COMPARED = ("Signature Accuracy leaves out each documented name the plan gave no check, since no surface record "
                "of it, or of a method's owner, names a file and no form of it is bound to a declaration (such as an "
                "extraction gap the runner did not locate): ")


def _lance(tmp_path: Path, records: list[dict]) -> tuple[str, str]:
    """An inventory documenting LanceAsyncConnection and helper, and a surface with `records` of the first and
    helper's at src/helper.ts:1."""
    inventory = _write(tmp_path / "inventory.json", {"exports": [LANCE_ENTRY, INVENTORY["exports"][1]],
                                                     "cross_check_mismatches": []})
    helper = next(r for r in SURFACE["exports"] if r["name"] == "helper")
    surface = _write(tmp_path / "surface.json", {"exports": [*records, helper], "sets": {"all": [LANCE, "helper"]}})
    return inventory, surface


@pytest.mark.parametrize("records, skill", [
    ([LANCE_GAP], False),
    ([LANCE_GAP], True),
    ([{**LANCE_GAP, "file": "  "}], False),
    ([], False),
], ids=["not-located-gap", "not-located-gap-with-skill-dir", "blank-file", "no-record"])
def test_a_name_no_record_locates_and_no_form_binds_gets_no_check(tmp_path, records, skill):
    """#1061: a documented name none of whose surface records names a file (an extraction gap the runner did not
    locate, a record whose file is blank, or a name of the `all` set with no record) and none of whose forms is bound
    gets no check, since no judge has a file to read: the plan files nothing under the files[] entry "", lists the
    name in `notCompared` and leaves it out of `compared`. With --skill-dir a citation that names no declaration of the
    name binds nothing. Its forms stay in the fallback scan's map, and the --output summary keeps its five keys."""
    _write(tmp_path / "skill" / "SKILL.md", f"# Demo\n\n`{LANCE}(uri)` connects [AST:src/lance.py:L10].\n")
    inventory, surface = _lance(tmp_path, records)
    path = tmp_path / "signature-plan.json"
    skill_dir = ["--skill-dir", str(tmp_path / "skill")] if skill else []
    proc = _run("plan", "--inventory", inventory, "--surface", surface, *skill_dir, "--output", str(path))
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout) == {"compared": 1, "files": 1, "checks": 1, "batches": 1, "documented": 2,
                                       "output": str(path), "judgeFiles": [str(path.parent / "judge-1.json")],
                                       "warnings": []}
    plan = json.loads(path.read_text(encoding="utf-8"))
    assert [(group["file"], [c["name"] for c in group["checks"]]) for group in plan["files"]] == [
        ("src/helper.ts", ["helper"])]
    assert (plan["compared"], plan["notCompared"]) == (1, [LANCE])
    assert plan["documentedSignatures"][LANCE] == {"params": LANCE_ENTRY["params"]}


def test_a_name_with_a_filed_record_beside_a_fileless_one_keeps_its_check(tmp_path):
    """#1061: a name one of whose records names a file keeps its check at that record, as before, whichever record the
    surface lists first: it is compared, and `notCompared` is empty."""
    filed = {"name": LANCE, "kind": "class", "file": "src/lance.py", "line": 10,
             "signatureLine": "class LanceAsyncConnection:", "origin": "extraction"}
    inventory, surface = _lance(tmp_path, [LANCE_GAP, filed])
    plan = json.loads(_run("plan", "--inventory", inventory, "--surface", surface).stdout)
    assert [(group["file"], [(c["name"], c["line"]) for c in group["checks"]]) for group in plan["files"]] == [
        ("src/helper.ts", [("helper", 1)]), ("src/lance.py", [(LANCE, 10)])]
    assert (plan["compared"], plan["notCompared"]) == (2, [])


def test_a_name_given_no_check_is_left_out_of_signature_accuracy_and_named(tmp_path):
    """#1061, end to end: plan gives the not-located LanceAsyncConnection no check, so no judge is sent to a files[]
    entry "" and score, reading src/helper.ts's result alone, exits 0. With --plan it leaves the name out of Signature
    Accuracy and names it in one warning. Without --plan score is unchanged: the name counts as compared and
    matching."""
    inventory, surface = _lance(tmp_path, [LANCE_GAP])
    path = tmp_path / "signature-plan.json"
    proc = _run("plan", "--inventory", inventory, "--surface", surface, "--output", str(path))
    assert proc.returncode == 0, proc.stderr
    assert [group["file"] for group in json.loads(path.read_text(encoding="utf-8"))["files"]] == ["src/helper.ts"]
    results = _write(tmp_path / "signatures-1.txt", json.dumps({"file": "src/helper.ts", "signature_mismatches": []}))
    proc = _run("score", "--inventory", inventory, "--surface", surface, "--plan", str(path), "--results", results)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads(proc.stdout)
    assert (out["comparedNames"], out["totalDocumented"], out["matchingSignatures"], out["signatureAccuracy"]) == (
        ["helper"], 1, 1, 100.0)
    # The extraction record has no kind, so Type Coverage names it too (#1020).
    assert out["warnings"] == [NOT_COMPARED + f"`{LANCE}`", KINDLESS + f"`{LANCE}`"]
    out = json.loads(_run("score", "--inventory", inventory, "--surface", surface, "--results", results).stdout)
    assert (out["comparedNames"], out["totalDocumented"], out["matchingSignatures"]) == ([LANCE, "helper"], 2, 2)
    assert out["warnings"] == [KINDLESS + f"`{LANCE}`"]


def test_signature_accuracy_with_every_name_left_out_has_nothing_to_compare():
    """#1061: when the plan gave no check to every name score would compare, Signature Accuracy scores 100. The
    warning that names them comes right after the plan-differs warnings and before the one that says the category has
    nothing to compare; a `notCompared` name score would not compare anyway is named in none."""
    planned = {LANCE: [{"params": "uri: str"}]}
    out = mod.score([LANCE_ENTRY], [LANCE], [LANCE_GAP], [], planned=planned, not_compared={LANCE, "Unknown"})
    assert (out["comparedNames"], out["totalDocumented"], out["matchingSignatures"], out["signatureAccuracy"]) == (
        [], 0, 0, 100.0)
    assert out["warnings"] == [
        f"`{LANCE}`: the plan offered different forms than the inventory gives: graded against the plan's",
        NOT_COMPARED + f"`{LANCE}`",
        "no documented signature is on the source surface: Signature Accuracy has nothing to compare and scores 100",
        KINDLESS + f"`{LANCE}`"]


def test_a_mismatch_for_a_name_given_no_check_grades_nothing():
    """#1061: a mismatch a result still reports for a name the plan gave no check grades nothing: no mismatch, no gap,
    and the name stays out of the compared and matching counts, whatever order score drops it in."""
    helper = next(r for r in SURFACE["exports"] if r["name"] == "helper")
    mismatch = {"name": LANCE, "line": 10, "source_sig": "(uri: str)", "documented_sig": LANCE_ENTRY["params"],
                "issue": "missing keyword parameter 'read_consistency_interval'"}
    out = mod.score([LANCE_ENTRY, INVENTORY["exports"][1]], [LANCE, "helper"], [LANCE_GAP, helper],
                    [{"file": "src/lance.py", "signature_mismatches": [mismatch]}], not_compared={LANCE})
    assert (out["mismatches"], out["gapRecords"]) == ([], [])
    assert (out["comparedNames"], out["totalDocumented"], out["matchingSignatures"], out["signatureAccuracy"]) == (
        ["helper"], 1, 1, 100.0)
    assert out["warnings"][0] == NOT_COMPARED + f"`{LANCE}`"
    assert out["warnings"][1].startswith(f"src/lance.py:10: a signature mismatch for `{LANCE}`")
    assert out["warnings"][1].endswith(": not scored, no gap")


def test_a_method_of_a_name_no_record_locates_is_left_out_and_named(tmp_path):
    """#1061 with #1088: a method is checked at its owner's record, so a method of LanceAsyncConnection, whose only
    record is a not-located extraction gap, gets no check either, and `notCompared` lists
    `LanceAsyncConnection.connect` beside its owner. score --plan leaves both out of Signature Accuracy and names
    both in its one warning, where it dropped the method unnamed, since a method counts only where the plan checks
    it. Without --plan both count, as any name the plan gave no check does."""
    connect = {"name": "connect", "kind": "method", "owner": LANCE, "params": "uri: str", "description": "Connects.",
               "at": "SKILL.md:5"}
    _, surface = _lance(tmp_path, [LANCE_GAP])
    inventory = _write(tmp_path / "inventory.json", {"exports": [LANCE_ENTRY, connect, INVENTORY["exports"][1]],
                                                     "cross_check_mismatches": []})
    path = tmp_path / "signature-plan.json"
    assert _run("plan", "--inventory", inventory, "--surface", surface, "--output", str(path)).returncode == 0
    plan = json.loads(path.read_text(encoding="utf-8"))
    assert [group["file"] for group in plan["files"]] == ["src/helper.ts"]
    assert (plan["compared"], plan["notCompared"]) == (1, [LANCE, f"{LANCE}.connect"])
    results = _write(tmp_path / "signatures-1.txt", json.dumps({"file": "src/helper.ts", "signature_mismatches": []}))
    out = json.loads(_run("score", "--inventory", inventory, "--surface", surface, "--plan", str(path),
                          "--results", results).stdout)
    assert (out["comparedNames"], out["totalDocumented"], out["matchingSignatures"]) == (["helper"], 1, 1)
    assert out["warnings"] == [NOT_COMPARED + f"`{LANCE}`, `{LANCE}.connect`", KINDLESS + f"`{LANCE}`"]
    out = json.loads(_run("score", "--inventory", inventory, "--surface", surface, "--results", results).stdout)
    assert out["comparedNames"] == [LANCE, f"{LANCE}.connect", "helper"]


@pytest.mark.parametrize("value, names", [
    (None, set()),
    (LANCE, set()),
    ({LANCE: True}, set()),
    ([1, None, True, [LANCE], LANCE], {LANCE}),
], ids=["absent", "a-string", "an-object", "items-that-are-no-string"])
def test_the_plan_s_not_compared_names_are_read_as_strings(tmp_path, value, names):
    """#1061: load_plan_not_compared reads the plan's `notCompared`: an older plan without it, a value that is no list
    and an item that is no string leave nothing out, and score with such a plan exits 0, counting LanceAsyncConnection
    compared unless a string item names it."""
    inventory, surface = _lance(tmp_path, [LANCE_GAP])
    plan = json.loads(_run("plan", "--inventory", inventory, "--surface", surface).stdout)
    # An older plan, written before `notCompared`, had no `overSurface` either (provenance-fold).
    plan.pop("notCompared", None)
    plan.pop("overSurface", None)
    if value is not None:
        plan["notCompared"] = value
    path = _write(tmp_path / "plan.json", plan)
    assert mod.load_plan_not_compared(path) == names
    results = _write(tmp_path / "s.txt", json.dumps({"file": "src/helper.ts", "signature_mismatches": []}))
    proc = _run("score", "--inventory", inventory, "--surface", surface, "--plan", path, "--results", results)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert json.loads(proc.stdout)["comparedNames"] == sorted({LANCE, "helper"} - names)


# #1087: oms-cocoindex's documented extras. pkg/__init__.py exports `run` alone, from pkg/core.py; pkg/text.py declares
# detect_code_language at line 4 and RecursiveSplitter at line 8, which no entry point exports. The surface records
# neither and lists both in `internalDeclarations`; the skill documents all three. Without that key the plan checked
# `run` alone and score answered a judge's mismatch for detect_code_language with "not scored, no gap".
TEXT_PY = "pkg/text.py"
CORE_PY = "pkg/core.py"
RUN_RECORD = {"name": "run", "kind": "function", "file": CORE_PY, "line": 1, "signatureLine": "def run(flow):",
              "origin": "extraction"}
DETECT_SIG = "def detect_code_language(*, filename: str) -> str | None:"
DETECT = {"name": "detect_code_language", "kind": "function", "file": TEXT_PY, "line": 4, "signatureLine": DETECT_SIG}
SPLITTER = {"name": "RecursiveSplitter", "kind": "class", "file": TEXT_PY, "line": 8,
            "signatureLine": "class RecursiveSplitter:"}
EXTRAS = {"exports": [RUN_RECORD], "otherDeclarations": [], "internalDeclarations": [SPLITTER, DETECT],
          "sets": {"all": ["run"], "root": ["run"]}}
RUN_ENTRY = {"name": "run", "kind": "function", "params": "flow", "description": "Runs a flow."}
DETECT_ENTRY = {"name": "detect_code_language", "kind": "function", "params": "filename: str, content: str",
                "return_type": "str", "description": "Guesses a file's language."}
SPLITTER_ENTRY = {"name": "RecursiveSplitter", "kind": "class", "params": "chunk_size: int",
                  "description": "Splits text."}
EXTRA_INVENTORY = [RUN_ENTRY, DETECT_ENTRY, SPLITTER_ENTRY]
DETECT_MISMATCH = {"name": "detect_code_language", "line": 4, "source_sig": "(*, filename: str) -> str | None",
                   "documented_sig": "(filename: str, content: str) -> str",
                   "issue": "the source takes `filename` by keyword alone and no `content`"}


def _check_rows(plan: dict) -> list[tuple]:
    """(file, name, line, signatureLine) of each check of a plan, by group."""
    return [(group["file"], c["name"], c["line"], c["signatureLine"]) for group in plan["files"]
            for c in group["checks"]]


def test_a_documented_extra_is_planned_at_its_declaration(tmp_path):
    """#1087 (oms-cocoindex): a documented name no entry point exports, which the extraction declares in a scoped-in
    file, is checked at that declaration, with its line and signature line, and counted in `compared`, never in
    `notCompared`. An internal declaration whose name the skill does not document (RecursiveSplitter here) gets
    no check, and a surface without the key plans `run` alone, as before."""
    inventory = _write(tmp_path / "inventory.json", {"exports": [RUN_ENTRY, DETECT_ENTRY],
                                                     "cross_check_mismatches": []})
    plan = json.loads(_run("plan", "--inventory", inventory, "--surface",
                           _write(tmp_path / "surface.json", EXTRAS)).stdout)
    assert _check_rows(plan) == [(CORE_PY, "run", 1, "def run(flow):"),
                                 (TEXT_PY, "detect_code_language", 4, DETECT_SIG)]
    [extra] = plan["files"][1]["checks"]
    assert extra == {"name": "detect_code_language", "line": 4, "signatureLine": DETECT_SIG,
                     "documented": {"params": "filename: str, content: str", "return_type": "str"}}
    assert (plan["compared"], plan["notCompared"]) == (2, [])
    bare = {k: v for k, v in EXTRAS.items() if k != "internalDeclarations"}
    plan = json.loads(_run("plan", "--inventory", inventory, "--surface",
                           _write(tmp_path / "bare.json", bare)).stdout)
    assert _check_rows(plan) == [(CORE_PY, "run", 1, "def run(flow):")]
    assert (plan["compared"], plan["notCompared"]) == (1, [])


OLD_TEXT_PY = "pkg/text_v1.py"


@pytest.mark.parametrize("cited, planned, candidates", [
    (OLD_TEXT_PY, OLD_TEXT_PY, None),
    (TEXT_PY, TEXT_PY, None),
    (None, TEXT_PY, [TEXT_PY, OLD_TEXT_PY]),
], ids=["cites-the-second", "cites-the-first", "cites-neither"])
def test_a_documented_extra_declared_in_two_files_is_planned_where_the_skill_cites_it(tmp_path, cited, planned,
                                                                                     candidates):
    """#1087: a documented extra the extraction declares in two scoped-in files is checked, as a name the surface
    records in two files is (#781): at the one the skill cites on a line that names it, else at the first, with
    both as `candidates`."""
    twice = {**EXTRAS, "internalDeclarations": [SPLITTER, DETECT, {**DETECT, "file": OLD_TEXT_PY, "line": 2}]}
    citation = f" [AST:{cited}:L1]" if cited else ""
    _write(tmp_path / "skill" / "SKILL.md", f"# Demo\n\n`detect_code_language(filename, content)` guesses{citation}.\n")
    inventory = _write(tmp_path / "inventory.json", {"exports": [DETECT_ENTRY], "cross_check_mismatches": []})
    proc = _run("plan", "--inventory", inventory, "--surface", _write(tmp_path / "surface.json", twice),
                "--skill-dir", str(tmp_path / "skill"))
    assert proc.returncode == 0, proc.stderr
    [group] = json.loads(proc.stdout)["files"]
    [check] = group["checks"]
    assert (group["file"], check["line"]) == (planned, 2 if planned == OLD_TEXT_PY else 4)
    assert [c["file"] for c in check.get("candidates", [])] == (candidates or [])


@pytest.mark.parametrize("with_plan", [True, False], ids=["with-the-plan", "without-the-plan"])
def test_a_documented_extra_s_critical_mismatch_counts_against_signature_accuracy(tmp_path, with_plan):
    """#1087 (oms-cocoindex Signature Accuracy 100 over 42 of 67 documented signatures): a Critical mismatch a judge
    reports for a documented extra at its declaration is scored, with --plan or without it: the extra is compared,
    counted wrong, and its gap is at that declaration, so the hard gate can fail on it. Type Coverage reads the export
    records alone: RecursiveSplitter, a class, counts no type."""
    inventory = _write(tmp_path / "inventory.json", {"exports": EXTRA_INVENTORY, "cross_check_mismatches": []})
    surface = _write(tmp_path / "surface.json", EXTRAS)
    args = []
    if with_plan:
        plan = tmp_path / "signature-plan.json"
        assert _run("plan", "--inventory", inventory, "--surface", surface, "--output", str(plan)).returncode == 0
        args = ["--plan", str(plan)]
    # #1188: the judge returns an object for each file its batch was given, run's file included.
    results = _write(tmp_path / "signatures-1.txt", json.dumps([{"file": TEXT_PY, "signature_mismatches": [
        {**DETECT_MISMATCH, "file": TEXT_PY}]}, {"file": CORE_PY, "signature_mismatches": []}]))
    gaps = tmp_path / "gaps.json"
    proc = _run("score", "--inventory", inventory, "--surface", surface, *args, "--results", results,
                "--gaps-output", str(gaps))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads(proc.stdout)
    assert out["comparedNames"] == ["RecursiveSplitter", "detect_code_language", "run"]
    assert (out["matchingSignatures"], out["totalDocumented"], out["signatureAccuracy"]) == (2, 3, 66.67)
    assert [(m["name"], m["file"], m["line"], m["severity"]) for m in out["mismatches"]] == [
        ("detect_code_language", TEXT_PY, 4, "Critical")]
    [gap] = json.loads(gaps.read_text(encoding="utf-8"))
    assert (gap["severity"], gap["category"], gap["source"], gap["export"]) == (
        "Critical", "signature-mismatch", f"{TEXT_PY}:4", "detect_code_language")
    assert (out["totalTypes"], out["typeCoverage"]) == (0, 100.0)
    assert not any("not scored" in w or "no file the plan offered" in w for w in out["warnings"]), out["warnings"]


# A method of RecursiveSplitter, a documented extra declared at pkg/text.py:8, whose member the judge reads at line 12.
SPLIT_ENTRY = {"name": "split", "kind": "method", "owner": "RecursiveSplitter", "params": "text: str",
               "return_type": "list[str]", "description": "Splits a text.", "at": "SKILL.md:3"}
SPLIT_MISMATCH = {"name": "RecursiveSplitter.split", "line": 12, "file": TEXT_PY,
                  "source_sig": "(self, text: str, *, overlap: int) -> list[str]",
                  "documented_sig": "(text: str) -> list[str]", "issue": "the source requires the keyword `overlap`"}


@pytest.mark.parametrize("with_plan", [True, False], ids=["with-the-plan", "without-the-plan"])
def test_a_method_of_a_documented_extra_is_checked_at_its_declaration(tmp_path, with_plan):
    """#1087 with #1088: a method checked at its owner's record, of an owner that is a documented extra (no entry
    point exports RecursiveSplitter; `internalDeclarations` declares it at pkg/text.py:8), is checked at that
    declaration as `RecursiveSplitter.split`, as plan reads an extra's declarations as its records. score counts
    it, with --plan or without it, and takes its Critical mismatch at the member's line in that file: without a plan
    it offers the method its owner's records as plan reads them, where it read the export records alone, so the
    method was never compared and its mismatch scored nothing. Without the key the owner has no record and the
    method is neither checked nor counted."""
    inventory = _write(tmp_path / "inventory.json", {"exports": [RUN_ENTRY, SPLIT_ENTRY],
                                                     "cross_check_mismatches": []})
    surface = _write(tmp_path / "surface.json", EXTRAS)
    path = tmp_path / "signature-plan.json"
    assert _run("plan", "--inventory", inventory, "--surface", surface, "--output", str(path)).returncode == 0
    plan = json.loads(path.read_text(encoding="utf-8"))
    assert _check_rows(plan) == [(CORE_PY, "run", 1, "def run(flow):"),
                                 (TEXT_PY, "RecursiveSplitter.split", 8, "class RecursiveSplitter:")]
    assert plan["files"][1]["checks"][0]["member"] == "split"
    assert (plan["compared"], plan["notCompared"]) == (2, [])
    results = _write(tmp_path / "signatures-1.txt", json.dumps([{"file": TEXT_PY,
                                                                 "signature_mismatches": [SPLIT_MISMATCH]},
                                                                {"file": CORE_PY, "signature_mismatches": []}]))
    gaps = tmp_path / "gaps.json"
    proc = _run("score", "--inventory", inventory, "--surface", surface, *(["--plan", str(path)] if with_plan else []),
                "--results", results, "--gaps-output", str(gaps))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads(proc.stdout)
    assert out["comparedNames"] == ["RecursiveSplitter.split", "run"]
    assert (out["matchingSignatures"], out["totalDocumented"], out["signatureAccuracy"]) == (1, 2, 50.0)
    assert [(m["name"], m["file"], m["line"], m["severity"]) for m in out["mismatches"]] == [
        ("RecursiveSplitter.split", TEXT_PY, 12, "Critical")]
    [gap] = json.loads(gaps.read_text(encoding="utf-8"))
    assert (gap["severity"], gap["source"], gap["export"]) == ("Critical", f"{TEXT_PY}:12", "RecursiveSplitter.split")
    assert not any("not scored" in w or "no file the plan offered" in w for w in out["warnings"]), out["warnings"]
    bare = {k: v for k, v in EXTRAS.items() if k != "internalDeclarations"}
    plan = json.loads(_run("plan", "--inventory", inventory, "--surface",
                           _write(tmp_path / "bare.json", bare)).stdout)
    assert _check_rows(plan) == [(CORE_PY, "run", 1, "def run(flow):")]


MERGE = {"name": "merge_flows", "kind": "function", "file": CORE_PY, "line": 10,
         "signatureLine": "def merge_flows(a, b):"}


@pytest.mark.parametrize("internal, bound", [
    ([], [(0, CORE_PY, 1)]),
    ([MERGE], []),
], ids=["no-declaration-follows-it", "an-internal-declaration-follows-it"])
def test_an_internal_declaration_ends_the_span_of_the_one_before_it(tmp_path, internal, bound):
    """#1087: an internal declaration is one the extraction records in its file, so it ends the span of the
    declaration before it as a surface record does: a citation of pkg/core.py:L12 names `run`, declared at L1, only
    while no declaration follows it there."""
    _write(tmp_path / "skill" / "SKILL.md", f"# Demo\n\n`run(flow)` runs it [SRC:{CORE_PY}:L12].\n")
    inventory = [{**RUN_ENTRY, "at": "SKILL.md:3"}]
    plan = mod.plan(inventory, ["run"], [RUN_RECORD], str(tmp_path / "skill"), [], internal)
    assert _bound(plan, "run") == bound


RUN_CONTRADICTED = {"name": "run", "line": 1, "source_sig": "(flow) -> None", "documented_sig": "(flow) -> Result",
                    "issue": "the annotation says None; the body returns the result",
                    "difference": "annotation-contradicted", "evidence_line": 12}
DETECT_CONTRADICTED = {"name": "detect_code_language", "line": 6, "source_sig": "(*, filename: str) -> None",
                       "documented_sig": "(*, filename: str) -> str", "issue": "the annotation says None",
                       "difference": "annotation-contradicted", "evidence_line": 5}


@pytest.mark.parametrize("entry, mismatch, internal, severity, fact", [
    ({**RUN_ENTRY, "return_type": "Result"}, RUN_CONTRADICTED, [], "Info", None),
    ({**RUN_ENTRY, "return_type": "Result"}, RUN_CONTRADICTED, [MERGE], "Critical",
     "evidence_line 12 is not before the next declaration in the file, at line 10"),
    # the extra's own declaration line is its internal declaration's, 4, whatever line the judge gives
    ({**DETECT_ENTRY, "params": "*, filename: str"}, DETECT_CONTRADICTED, [DETECT, SPLITTER], "Info", None),
    ({**DETECT_ENTRY, "params": "*, filename: str"}, {**DETECT_CONTRADICTED, "evidence_line": 9},
     [DETECT, SPLITTER], "Critical", "evidence_line 9 is not before the next declaration in the file, at line 8"),
], ids=["a-record-with-nothing-after-it", "a-record-an-internal-declaration-follows",
        "an-extra-s-body-line", "past-the-next-internal-declaration"])
def test_an_internal_declaration_locates_the_lines_a_record_would(entry, mismatch, internal, severity, fact):
    """#1087: score reads an internal declaration as a surface record when it locates an annotation-contradicted
    mismatch's lines (no --source-root: the line order alone): it ends the body of the declaration before it in its
    file, and it is a documented extra's declaration line."""
    result = {"file": CORE_PY if mismatch["name"] == "run" else TEXT_PY, "signature_mismatches": [mismatch]}
    out = mod.score([entry], ["run"], [RUN_RECORD], [result], internal=internal)
    assert [(m["name"], m["severity"]) for m in out["mismatches"]] == [(mismatch["name"], severity)]
    found = [w for w in out["warnings"] if "tagged annotation-contradicted" in w]
    assert (len(found) == 1 and fact in found[0]) if fact else found == [], found


def test_a_documented_extra_declared_in_two_files_keeps_its_closest_mismatch_without_the_plan():
    """#1087: without --plan, score offers a documented extra's check at each file its internal declarations name,
    as at each file a surface name's records name, so a judge's mismatch at each of its two declaring files is one
    mismatch per form, the least severe (the closest candidate): an Info one at pkg/text_v1.py:2, never a Critical
    one at pkg/text.py:4 beside it, and the extra still counts as matching."""
    entry = {**DETECT_ENTRY, "params": "*, filename: str"}
    critical = {**DETECT_CONTRADICTED, "line": 4, "issue": "the source returns None"}
    del critical["difference"], critical["evidence_line"]
    results = [{"file": TEXT_PY, "signature_mismatches": [critical]},
               {"file": OLD_TEXT_PY, "signature_mismatches": [{**DETECT_CONTRADICTED, "line": 2, "evidence_line": 3}]}]
    out = mod.score([entry], ["run"], [RUN_RECORD], results, internal=[DETECT, {**DETECT, "file": OLD_TEXT_PY,
                                                                                  "line": 2}])
    assert [(m["name"], m["file"], m["line"], m["severity"]) for m in out["mismatches"]] == [
        ("detect_code_language", OLD_TEXT_PY, 2, "Info")]
    assert [g["severity"] for g in out["gapRecords"]] == ["Info"]
    assert (out["comparedNames"], out["signatureAccuracy"]) == (["detect_code_language"], 100.0)


@pytest.mark.parametrize("value", [
    "absent", None, "pkg/text.py", {"name": "detect_code_language", "file": TEXT_PY},
    [1, None, "x", {"file": TEXT_PY, "line": 4}, {"name": "", "file": TEXT_PY}, {"name": 7, "file": TEXT_PY},
     {"name": "detect_code_language"}, {"name": "detect_code_language", "file": "  ", "line": 4}],
], ids=["absent", "null", "a-string", "an-object", "items-with-no-name-or-file"])
def test_an_odd_internal_declarations_value_is_ignored(tmp_path, value):
    """#1087: load_internal_declarations keeps the items with a non-empty string name and a file: an older surface
    without the key, a null (no runner extraction looked), a value that is no list and items with no name or file
    give none, and plan and score with such a surface exit 0 as with no key at all."""
    inventory = _write(tmp_path / "inventory.json", {"exports": EXTRA_INVENTORY, "cross_check_mismatches": []})
    bare = {k: v for k, v in EXTRAS.items() if k != "internalDeclarations"}
    odd = bare if value == "absent" else {**bare, "internalDeclarations": value}
    surface, plain = _write(tmp_path / "odd.json", odd), _write(tmp_path / "bare.json", bare)
    assert mod.load_internal_declarations(surface) == []
    results = _write(tmp_path / "s.txt", json.dumps({"file": TEXT_PY, "signature_mismatches": [DETECT_MISMATCH]}))
    for command in (["plan"], ["score", "--results", results]):
        procs = [_run(command[0], "--inventory", inventory, "--surface", path, *command[1:])
                 for path in (surface, plain)]
        assert [p.returncode for p in procs] == [0, 0], [p.stderr for p in procs]
        assert procs[0].stdout == procs[1].stdout
    out = json.loads(procs[0].stdout)
    assert out["comparedNames"] == ["run"]
    assert any("for `detect_code_language`, which is no documented signature" in w for w in out["warnings"])


# #918 end to end: the cognee shape, a namespace member and a lazy `__getattr__` re-export of a same-named function,
# each declared at its line in cognee 1.6.2 (pipeline.py:53, run_pipeline.py:37).
HOMONYM_TREE = {
    "cognee/__init__.py": "from .modules import pipelines\n",
    "cognee/modules/__init__.py": "",
    "cognee/modules/pipelines/__init__.py": "from .operations.pipeline import run_pipeline\n",
    "cognee/modules/pipelines/operations/__init__.py": "",
    ORCHESTRATOR: "import asyncio\n" + "\n" * 51 + "async def run_pipeline(tasks=None, data=None, datasets=None):\n"
                  "    yield tasks\n",
    LIGHTWEIGHT: "import asyncio\n" + "\n" * 35 + "async def run_pipeline(steps, *, data=None, context=None) -> list:\n"
                 "    return [data]\n",
    "cognee/pipelines/__init__.py": ("def __getattr__(name):\n    if name == \"run_pipeline\":\n"
                                     "        from cognee.modules.pipelines.operations.run_pipeline import run_pipeline\n"
                                     "        return run_pipeline\n    raise AttributeError(name)\n"),
}
# The skill, shaped as oms-cognee 1.6.2 writes run_pipeline: a usage form citing the orchestrator, a prose form of
# the lightweight runner citing it (full-api-reference.md:264), the orchestrator's prose form citing it
# (full-api-reference.md:269), its fenced block, then the runner's fenced block followed by the citation the fix
# proposes (pipelines-and-datapoints.md:155 and :208) and its usage, which cites a range of the runner's body.
HOMONYM_SKILL_TREE = {
    "SKILL.md": (f"# Demo\n\n`async for _ in run_pipeline(tasks=tasks, data=text): pass` [SRC:{ORCHESTRATOR}:L53-L57]\n"),
    "references/api.md": (f"# API\n\n{LIGHTWEIGHT_LINE}\n\n"
                          "- `Task(executable)` wraps a callable [AST:cognee/modules/pipelines/tasks/task.py:L188]\n"
                          f"- `run_pipeline(tasks=None, data=None, datasets=None)`: the orchestrator "
                          f"[AST:{ORCHESTRATOR}:L53]\n"),
    "references/pipelines.md": ("## run_pipeline\n\n```python\nasync def run_pipeline(\n    tasks=None,\n"
                                "    data=None,\n    datasets=None,\n)\n```\n\n"
                                "Top-level async generator.\n\n"
                                "### Lightweight runner\n\n```python\nasync def run_pipeline(\n    steps,\n    *,\n"
                                "    data=None,\n    context=None,\n) -> list\n```\n\n"
                                f"`[AST:{LIGHTWEIGHT}:L37]`\n\n"
                                "```python\nresults = await run_pipeline([step()], data=raw)\n```\n\n"
                                f"- Each step gets the last one's output [SRC:{LIGHTWEIGHT}:L46-L61]\n"),
}
HOMONYM_INVENTORY = [
    {"name": "run_pipeline", "kind": "function", "usage_signature": "run_pipeline(tasks=tasks, data=text)",
     "description": "The orchestrator.", "at": "SKILL.md:3"},
    {"name": "run_pipeline", "kind": "function", "params": "steps, *, data=None, context=None", "return_type": "list",
     "description": "The lightweight runner.", "at": "references/api.md:3"},
    {"name": "run_pipeline", "kind": "function", "params": "tasks=None, data=None, datasets=None",
     "description": "The orchestrator.", "at": "references/api.md:6"},
    {"name": "run_pipeline", "kind": "function", "params": "tasks=None, data=None, datasets=None,",
     "description": "The orchestrator.", "at": "references/pipelines.md:4"},
    {"name": "run_pipeline", "kind": "function", "params": "steps, *, data=None, context=None,", "return_type": "list",
     "description": "The lightweight runner.", "at": "references/pipelines.md:16"},
    {"name": "run_pipeline", "kind": "function", "usage_signature": "run_pipeline([step()], data=raw)",
     "description": "The lightweight runner.", "at": "references/pipelines.md:27"},
]


@pytest.mark.skipif(AST_GREP_PIN.binary() is None, reason=AST_GREP_PIN.skip_reason())
def test_a_function_only_a_lazy_re_export_reaches_is_compared_where_its_form_cites_it(tmp_path):
    """#918 (oms-cognee run_pipeline) end to end: the runner gives the orchestrator as the `pipelines` namespace's
    member and records the lightweight runner only in exports[]; the surface lists it as an other declaration. The
    inventory gives each of the six forms its place, which validate-inventory.py checks against the skill, and the
    plan binds the three lightweight forms to run_pipeline.py:37 (the usage by its citation of the runner's body,
    L46-L61) and the orchestrator's cited forms to pipeline.py:53, while the check stays at the orchestrator. A
    mismatch the judge reports for a lightweight form is taken at run_pipeline.py:37."""
    source = tmp_path / "src"
    for rel, text in HOMONYM_TREE.items():
        _write(source / rel, text)
    extraction, surface = tmp_path / "extract-full.json", tmp_path / "surface.json"
    proc = subprocess.run([sys.executable, str(EXTRACTOR), "--mode", "full", "--source-root", str(source),
                           "--scope-type", "public-api", "--tier", "Forge", "--head-cap", "0", "--output",
                           str(extraction)], capture_output=True, text=True, timeout=600)
    if proc.returncode == 3:
        pytest.skip("the extractor found no ast-grep it can run")
    assert proc.returncode == 0, proc.stderr
    proc = subprocess.run([sys.executable, str(LOADER), "surface", "--extraction", str(extraction), "--output",
                           str(surface)], capture_output=True, text=True, timeout=600)
    assert proc.returncode == 0, proc.stderr
    data = json.loads(surface.read_text(encoding="utf-8"))
    assert [(r["name"], r["file"], r["line"]) for r in data["exports"]] == [("run_pipeline", ORCHESTRATOR, 53)]
    assert [(d["name"], d["file"], d["line"]) for d in data["otherDeclarations"]] == [
        ("run_pipeline", LIGHTWEIGHT, 37)]
    skill = tmp_path / "skill"
    for rel, text in HOMONYM_SKILL_TREE.items():
        _write(skill / rel, text)
    response = _write(tmp_path / "inventory-response.txt", {
        "exports": HOMONYM_INVENTORY, "references": ["references/api.md", "references/pipelines.md"],
        "cross_check_mismatches": []})
    inventory = tmp_path / "inventory.json"
    proc = subprocess.run([sys.executable, str(SCRIPTS / "validate-inventory.py"), "--input", response,
                           "--skill-package", str(skill), "--output", str(inventory)], capture_output=True,
                          text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert json.loads(proc.stdout)["warnings"] == [], "each of the six places writes the name"
    plan = tmp_path / "signature-plan.json"
    proc = _run("plan", "--inventory", str(inventory), "--surface", str(surface), "--skill-dir", str(skill),
                "--output", str(plan))
    assert proc.returncode == 0, proc.stderr
    [group] = json.loads(plan.read_text(encoding="utf-8"))["files"]
    [check] = group["checks"]
    assert (group["file"], check["line"], "candidates" in check) == (ORCHESTRATOR, 53, False)
    forms = [check["documented"], *check["alternatives"]]
    texts = [f.get("params") or f.get("usage_signature") for f in forms]
    assert texts == ["steps, *, data=None, context=None", "tasks=None, data=None, datasets=None",
                     "tasks=None, data=None, datasets=None,", "steps, *, data=None, context=None,",
                     "run_pipeline(tasks=tasks, data=text)", "run_pipeline([step()], data=raw)"]
    assert [(b["form"], b["file"], b["line"]) for b in check["bound"]] == [
        (0, LIGHTWEIGHT, 37), (1, ORCHESTRATOR, 53), (3, LIGHTWEIGHT, 37), (4, ORCHESTRATOR, 53), (5, LIGHTWEIGHT, 37)]
    mismatch = {**LIGHTWEIGHT_MISMATCH, "form": 3, "file": None, "line": 53,
                "documented_sig": "(steps, *, data=None, context=None,) -> list"}
    results = _write(tmp_path / "s.txt", json.dumps({"file": ORCHESTRATOR, "signature_mismatches": [mismatch]}))
    out = json.loads(_run("score", "--inventory", str(inventory), "--surface", str(surface), "--plan", str(plan),
                          "--results", results).stdout)
    assert [(m["file"], m["line"]) for m in out["mismatches"]] == [(LIGHTWEIGHT, 37)]
    assert [g["title"] for g in out["gapRecords"]] == ["Signature mismatch: run_pipeline (form 4 of 6)"]


# #1087 end to end: the oms-cocoindex shape, an entry point that exports one name and a module of documented extras.
EXTRAS_TREE = {
    "pkg/__init__.py": "from .core import run\n",
    CORE_PY: "def run(flow):\n    return flow\n",
    TEXT_PY: (f"import re\n\n\n{DETECT_SIG}\n    return None\n\n\nclass RecursiveSplitter:\n"
              "    def __init__(self, chunk_size: int) -> None:\n        self.chunk_size = chunk_size\n"),
}


@pytest.mark.skipif(AST_GREP_PIN.binary() is None, reason=AST_GREP_PIN.skip_reason())
def test_a_documented_extra_is_compared_end_to_end(tmp_path):
    """#1087 (oms-cocoindex detect_code_language) end to end: the runner lists the two names pkg/text.py declares as
    `internal`, the surface lists their declarations, the plan files both under pkg/text.py at their lines, and a
    Critical mismatch a judge reports for detect_code_language is scored: three names compared, two matching, the
    gap at pkg/text.py:4, and no type counted."""
    source = tmp_path / "src"
    for rel, text in EXTRAS_TREE.items():
        _write(source / rel, text)
    extraction, surface = tmp_path / "extract-full.json", tmp_path / "surface.json"
    proc = subprocess.run([sys.executable, str(EXTRACTOR), "--mode", "full", "--source-root", str(source),
                           "--scope-type", "public-api", "--tier", "Forge", "--head-cap", "0", "--output",
                           str(extraction)], capture_output=True, text=True, timeout=600)
    if proc.returncode == 3:
        pytest.skip("the extractor found no ast-grep it can run")
    assert proc.returncode == 0, proc.stderr
    proc = subprocess.run([sys.executable, str(LOADER), "surface", "--extraction", str(extraction), "--output",
                           str(surface)], capture_output=True, text=True, timeout=600)
    assert proc.returncode == 0, proc.stderr
    data = json.loads(surface.read_text(encoding="utf-8"))
    assert [(r["name"], r["file"], r["line"]) for r in data["exports"]] == [("run", CORE_PY, 1)]
    assert data["internalDeclarations"] == [SPLITTER, DETECT]
    inventory = _write(tmp_path / "inventory.json", {"exports": EXTRA_INVENTORY, "cross_check_mismatches": []})
    plan = tmp_path / "signature-plan.json"
    proc = _run("plan", "--inventory", inventory, "--surface", str(surface), "--output", str(plan))
    assert proc.returncode == 0, proc.stderr
    planned = json.loads(plan.read_text(encoding="utf-8"))
    assert _check_rows(planned) == [(CORE_PY, "run", 1, "def run(flow):"),
                                    (TEXT_PY, "RecursiveSplitter", 8, "class RecursiveSplitter:"),
                                    (TEXT_PY, "detect_code_language", 4, DETECT_SIG)]
    assert (planned["compared"], planned["notCompared"]) == (3, [])
    # #1188: the plan's one batch, whose judge returns one array.
    assert planned["batches"] == [{"files": [CORE_PY, TEXT_PY], "checks": 3}]
    results = _write(tmp_path / "signatures-1.txt", json.dumps([
        {"file": CORE_PY, "signature_mismatches": []},
        {"file": TEXT_PY, "signature_mismatches": [DETECT_MISMATCH]}]))
    gaps = tmp_path / "signature-gaps.json"
    proc = _run("score", "--inventory", inventory, "--surface", str(surface), "--plan", str(plan),
                "--results", results, "--gaps-output", str(gaps))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads(proc.stdout)
    assert out["comparedNames"] == ["RecursiveSplitter", "detect_code_language", "run"]
    assert (out["signatureAccuracy"], out["totalTypes"]) == (66.67, 0)
    assert [(g["severity"], g["source"]) for g in json.loads(gaps.read_text(encoding="utf-8"))] == [
        ("Critical", f"{TEXT_PY}:4")]


# #1084: oms-cognee 1.6.2's member-only names. The skill imports SearchType and run from pkg.search in a Python fence
# (SKILL.md:4) and documents run's form and SearchType's fields at SKILL.md:7. A Deep-tier plan gave a judge only each
# check's forms, so no one held an import line or a member beside the source, and SearchType, documented only by its
# fields, got no check at all.
SEARCH_PY = "pkg/search.py"
TYPES_PY = "pkg/types.py"
DOC_RUN = {"name": "run", "kind": "function", "file": SEARCH_PY, "line": 10,
           "signatureLine": "def run(query: str) -> list:", "origin": "extraction"}
DOC_SEARCH_TYPE = {"name": "SearchType", "kind": "class", "file": TYPES_PY, "line": 3,
                   "signatureLine": "class SearchType(Enum):", "origin": "extraction"}
DOC_SURFACE = {"exports": [DOC_RUN, DOC_SEARCH_TYPE], "sets": {"all": ["SearchType", "run"]}}
DOC_RUN_ENTRY = {"name": "run", "kind": "function", "params": "query: str", "return_type": "list",
                 "description": "Runs a search.", "at": "SKILL.md:7"}
DOC_TYPE_ENTRY = {"name": "SearchType", "kind": "type", "fields": ["GRAPH_COMPLETION", "CHUNKS"],
                  "description": "The search kinds.", "at": "SKILL.md:7"}
DOC_SKILL = ("# Demo\n\n```python\nfrom pkg.search import SearchType, run\n```\n\n"
             "`run(query: str) -> list` searches; `SearchType` holds `GRAPH_COMPLETION` and `CHUNKS`.\n")
DOC_IMPORT = {"at": "SKILL.md:4", "statement": "from pkg.search import SearchType, run"}
DOC_MEMBERS = {"at": "SKILL.md:7", "fields": ["GRAPH_COMPLETION", "CHUNKS"]}
DOC_ERROR = {"name": "SearchType", "at": "SKILL.md:4", "source": "pkg/search.py:1",
             "issue": "pkg/search.py does not bind `SearchType`; pkg/types.py declares it"}
DOC_ERROR_REMEDIATION = "Correct the documentation to match the source; no script checks this."


def _doc_plan(tmp_path: Path, *flags: str, skill: str = DOC_SKILL, entries: list[dict] | None = None,
              surface: dict | None = None) -> tuple[subprocess.CompletedProcess, Path, str, str]:
    """plan over a skill that writes `skill`, an inventory of `entries` (run's form and SearchType's fields by
    default) and `surface` (DOC_SURFACE), with `flags`: (the process, the plan file, the inventory, the surface)."""
    _write(tmp_path / "skill" / "SKILL.md", skill)
    inventory = _write(tmp_path / "inventory.json", {"exports": entries if entries is not None
                                                     else [DOC_RUN_ENTRY, DOC_TYPE_ENTRY],
                                                     "cross_check_mismatches": []})
    surface_path = _write(tmp_path / "surface.json", surface if surface is not None else DOC_SURFACE)
    path = tmp_path / "signature-plan.json"
    proc = _run("plan", "--inventory", inventory, "--surface", surface_path, "--skill-dir", str(tmp_path / "skill"),
                *flags, "--output", str(path))
    return proc, path, inventory, surface_path


@pytest.mark.parametrize("surface", [
    DOC_SURFACE,
    {"exports": [DOC_RUN], "internalDeclarations": [DOC_SEARCH_TYPE], "sets": {"all": ["run"]}},
    {**DOC_SURFACE, "sets": {"all": ["run"]}},
], ids=["in-all", "documented-extra", "record-outside-all"])
def test_a_deep_tier_plan_checks_a_name_documented_only_by_members(tmp_path, surface):
    """#1084 (oms-cognee SearchType): with --doc-errors a documented name with no compared form but with members
    gets a check of its own at its record, with `members` and the skill's import lines of it and no `documented`,
    and run's check carries its import line too. `compared` still counts run alone, while the summary's `checks`
    counts both. The name is of the signature universe whether `all` holds it, only `internalDeclarations` declares
    it (a documented extra) or only an export record outside `all` names it (a nested Python top's name)."""
    proc, path, _, _ = _doc_plan(tmp_path, "--doc-errors", surface=surface)
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout) == {"compared": 1, "files": 2, "checks": 2, "batches": 1, "documented": 1,
                                       "output": str(path), "judgeFiles": [str(path.parent / "judge-1.json")],
                                       "warnings": []}
    plan = json.loads(path.read_text(encoding="utf-8"))
    assert plan["files"] == [
        {"file": SEARCH_PY, "checks": [{"name": "run", "line": 10, "signatureLine": "def run(query: str) -> list:",
                                        "documented": {"params": "query: str", "return_type": "list"},
                                        "imports": [DOC_IMPORT]}]},
        {"file": TYPES_PY, "checks": [{"name": "SearchType", "line": 3, "signatureLine": "class SearchType(Enum):",
                                       "imports": [DOC_IMPORT], "members": [DOC_MEMBERS]}]},
    ]
    assert (plan["compared"], plan["notCompared"]) == (1, [])
    assert list(plan["documentedSignatures"]) == ["run"]


def test_a_doc_check_joins_its_file_s_group_in_name_order_with_its_candidates(tmp_path):
    """#1084: a doc check sits in its file's group between the checks whose names sort around it, and keeps the
    `candidates` _check_at gives a name the surface records in two files the skill cites neither of. `members` lists
    each entry's filled `fields`, `properties` and `methods` as given, once per distinct item, in inventory order: a
    blank string, an empty list and an entry with a bad `at` add none, and a `method` entry is no member of the
    name."""
    records = [
        {**DOC_SEARCH_TYPE, "name": "alpha", "kind": "function", "line": 1, "signatureLine": "def alpha():"},
        {**DOC_SEARCH_TYPE, "name": "omega", "kind": "function", "line": 20, "signatureLine": "def omega():"},
        {**DOC_SEARCH_TYPE, "name": "kinds", "line": 8, "signatureLine": "class kinds:"},
        {**DOC_SEARCH_TYPE, "name": "kinds", "file": "pkg/types_v1.py", "line": 2, "signatureLine": "class kinds:"},
    ]
    entries = [
        {"name": "alpha", "kind": "function", "params": "", "description": "", "at": "SKILL.md:7"},
        {"name": "omega", "kind": "function", "params": "", "description": "", "at": "SKILL.md:7"},
        {"name": "kinds", "kind": "class", "methods": ["get(key)"], "properties": "  ", "description": "",
         "at": "SKILL.md:7"},
        {"name": "kinds", "kind": "class", "methods": ["get(key)"], "description": "", "at": "SKILL.md:7"},
        {"name": "kinds", "kind": "class", "fields": [], "properties": "size: int", "description": "",
         "at": "references/api.md:3"},
        {"name": "kinds", "kind": "class", "fields": ["lost"], "description": "", "at": "SKILL.md"},
        {"name": "kinds", "kind": "method", "fields": ["method"], "description": "", "at": "SKILL.md:7"},
    ]
    surface = {"exports": records, "sets": {"all": ["alpha", "kinds", "omega"]}}
    proc, path, _, _ = _doc_plan(tmp_path, "--doc-errors", entries=entries, surface=surface)
    assert proc.returncode == 0, proc.stderr
    [group] = [g for g in json.loads(path.read_text(encoding="utf-8"))["files"] if g["file"] == TYPES_PY]
    assert [c["name"] for c in group["checks"]] == ["alpha", "kinds", "omega"]
    kinds = group["checks"][1]
    assert kinds == {"name": "kinds", "line": 8, "signatureLine": "class kinds:",
                     "candidates": [{"file": TYPES_PY, "line": 8, "signatureLine": "class kinds:"},
                                    {"file": "pkg/types_v1.py", "line": 2, "signatureLine": "class kinds:"}],
                     "members": [{"at": "SKILL.md:7", "methods": ["get(key)"]},
                                 {"at": "references/api.md:3", "properties": "size: int"}]}
    assert "imports" not in group["checks"][0] and "members" not in group["checks"][0]


def test_a_method_s_owner_gets_its_doc_check_beside_the_method_s_check(tmp_path):
    """#1084 with #1088: a method's check is keyed `{owner}.{name}`, a key no documented name has (a `method` entry
    documents no name), so with --doc-errors SearchType, documented by its fields and import line alone, still gets
    a doc check of its own at its record, before `SearchType.get` in its file's group, and the method's check carries
    neither `imports` nor `members`: a method is never imported by its own name, and its entry is no member of its
    owner. score drops a `doc_errors` item a judge gives under the method's key, with --plan or without it."""
    get = {"name": "get", "kind": "method", "owner": "SearchType", "params": "key: str", "description": "",
           "at": "SKILL.md:7"}
    proc, path, inventory, surface = _doc_plan(tmp_path, "--doc-errors", entries=[DOC_RUN_ENTRY, DOC_TYPE_ENTRY, get])
    assert proc.returncode == 0, proc.stderr
    plan = json.loads(path.read_text(encoding="utf-8"))
    [group] = [g for g in plan["files"] if g["file"] == TYPES_PY]
    assert group["checks"] == [
        {"name": "SearchType", "line": 3, "signatureLine": "class SearchType(Enum):", "imports": [DOC_IMPORT],
         "members": [DOC_MEMBERS]},
        {"name": "SearchType.get", "member": "get", "line": 3, "signatureLine": "class SearchType(Enum):",
         "documented": {"params": "key: str"}}]
    assert plan["compared"] == 2
    item = {**DOC_ERROR, "name": "SearchType.get", "at": "SKILL.md:7"}
    results = _write(tmp_path / "signatures-1.txt", json.dumps([{"file": TYPES_PY, "signature_mismatches": [],
                                                                 "doc_errors": [item]},
                                                                {"file": SEARCH_PY, "signature_mismatches": []}]))
    for plan_args in (["--plan", str(path)], []):
        out = json.loads(_run("score", "--inventory", inventory, "--surface", surface, *plan_args,
                              "--results", results).stdout)
        assert out["gapRecords"] == []
        assert any("doc_errors[0]" in w and "SearchType.get" in w for w in out["warnings"]), out["warnings"]


# Review of #1084 with #918 (probe e): Config is exported at pkg/client.py:3 and declared again at pkg/loader.py:5;
# the skill documents each with its own citation and fields, so the form at SKILL.md:5 is bound to loader.py:5 while
# the check sits at client.py:3.
CLIENT_PY, LOADER_PY = "pkg/client.py", "pkg/loader.py"
CONFIG_HOMONYM_SKILL = (
    f"# Demo\n\n`Config(host: str)` is the client config. [SRC:{CLIENT_PY}:L3] Fields: `host: str`.\n\n"
    f"`Config(path: str)` is the loader config. [SRC:{LOADER_PY}:L5] Fields: `path: str`.\n\n"
    "`Config` also holds `debug: bool`.\n")
CONFIG_HOMONYM_ENTRIES = [
    {"name": "Config", "kind": "class", "params": "host: str", "fields": ["host: str"], "description": "",
     "at": "SKILL.md:3"},
    {"name": "Config", "kind": "class", "params": "path: str", "fields": ["path: str"], "description": "",
     "at": "SKILL.md:5"},
    {"name": "Config", "kind": "class", "fields": ["debug: bool"], "description": "", "at": "SKILL.md:7"}]
CONFIG_HOMONYM_SURFACE = {
    "exports": [{"name": "Config", "kind": "class", "file": CLIENT_PY, "line": 3, "signatureLine": "class Config:",
                 "origin": "extraction"}],
    "otherDeclarations": [{"name": "Config", "kind": "class", "file": LOADER_PY, "line": 5,
                           "signatureLine": "class Config:"}],
    "internalDeclarations": [], "sets": {"all": ["Config"]}}


def test_a_members_item_at_a_bound_form_s_place_names_that_declaration(tmp_path):
    """Review of #1084 with #918 (probe e): the check's `members` item at SKILL.md:5, the place of the form bound to
    the loader's Config, carried no link to that declaration, so a judge compared `path: str` with the client's
    Config, the check's, and returned a false `Not checked by script: Config`. Each item at a place of a bound form
    now gives that form's bound `file` and `line`, which the rules compare it with, and an item at no bound form's
    place (SKILL.md:7) gives none, so it is compared with the check's declaration as before."""
    proc, path, _, _ = _doc_plan(tmp_path, "--doc-errors", skill=CONFIG_HOMONYM_SKILL, entries=CONFIG_HOMONYM_ENTRIES,
                                 surface=CONFIG_HOMONYM_SURFACE)
    assert proc.returncode == 0, proc.stderr
    [group] = json.loads(path.read_text(encoding="utf-8"))["files"]
    [check] = group["checks"]
    assert (group["file"], [(b["form"], b["file"], b["line"]) for b in check["bound"]]) == (
        CLIENT_PY, [(0, CLIENT_PY, 3), (1, LOADER_PY, 5)])
    assert check["members"] == [
        {"at": "SKILL.md:3", "fields": ["host: str"], "file": CLIENT_PY, "line": 3},
        {"at": "SKILL.md:5", "fields": ["path: str"], "file": LOADER_PY, "line": 5},
        {"at": "SKILL.md:7", "fields": ["debug: bool"]}]
    doc = " ".join(mod.__doc__.split())
    assert ('"members": [{"at", "fields", "properties", "methods", "file", "line" (only when `at` is a place of a '
            "bound form: its bound declaration)}]") in doc


def test_a_check_with_no_file_keeps_only_the_members_items_it_can_compare(tmp_path):
    """Review of #1061 with #1084: createTest's only record has no file, so its check sits under the `files[]` entry
    "" for the form bound to the declaration its citation names. With --doc-errors it carries its `imports` and
    `members` too, which coverage-check.md §2 now says its judge compares beside the bound forms: a `members` item at
    the bound form's place gives that declaration, and one at no bound form's place, which that judge has no
    declaration to compare with, is left out. An import needs no declaration, so it stays."""
    skill = (f"# Demo\n\n`createTest(story, annotations?)` builds a test [AST:{PORTABLE}:L319].\n\n"
             f"The template's createTest is a copy [SRC:{PORTABLE_COPY}:L40].\n\n"
             "```ts\nimport { createTest } from \"@storybook/test\";\n```\n")
    entries = [CREATE_TEST,
               {"name": "createTest", "kind": "function", "fields": ["story: Story"], "description": "",
                "at": "SKILL.md:3"},
               {"name": "createTest", "kind": "function", "fields": ["template: Story"], "description": "",
                "at": "SKILL.md:5"}]
    proc, path, _, _ = _doc_plan(tmp_path, "--doc-errors", skill=skill, entries=entries, surface=FILELESS)
    assert proc.returncode == 0, proc.stderr
    [group] = json.loads(path.read_text(encoding="utf-8"))["files"]
    [check] = group["checks"]
    assert (group["file"], check["bound"][0]["file"]) == ("", PORTABLE)
    assert check["imports"] == [{"at": "SKILL.md:8", "statement": 'import { createTest } from "@storybook/test";'}]
    assert check["members"] == [{"at": "SKILL.md:3", "fields": ["story: Story"], "file": PORTABLE, "line": 319}]
    # with only the unbound item, the check carries no `members` at all
    proc, path, _, _ = _doc_plan(tmp_path / "unbound", "--doc-errors", skill=skill, entries=[CREATE_TEST, entries[2]],
                                 surface=FILELESS)
    assert proc.returncode == 0, proc.stderr
    [group] = json.loads(path.read_text(encoding="utf-8"))["files"]
    assert "members" not in group["checks"][0] and group["checks"][0]["imports"]


# Each import statement an import reader takes, by the fence it sits in; the skill documents SearchType (fields at
# SKILL.md:7 in DOC_SKILL's layout), run, Mode, Options and Opts, Opts imported only as an alias.
IMPORTS_SKILL = ("# Demo\n\n```python\nfrom pkg.search import SearchType, run\nfrom pkg import (\n"
                 "    SearchType as ST,  # the kinds\n    # run,\n)\n```\n\n```ts\nimport {\n"
                 "  type Mode, Options as Opts,\n} from \"pkg\";\n```\n")
IMPORTS_TYPED = {"at": "SKILL.md:12", "statement": "import { type Mode, Options as Opts, } from \"pkg\";"}


def test_each_check_lists_the_import_statements_that_import_its_name(tmp_path):
    """#1084: a one-line Python import, a parenthesized one over several lines (a comment in it read past, so the
    commented-out `run` is none of its names, and an `as` alias read by the name it imports) and a TS import over
    three lines (`type` before a name read past, `Options as Opts` importing Options) each give every check of a name
    they import their statement once, at their first line, on one line with whitespace runs as one. Opts, which only
    an alias spells, gets no import and, with no form or member, no check."""
    record = {**DOC_SEARCH_TYPE, "kind": "type"}
    surface = {"exports": [DOC_RUN, DOC_SEARCH_TYPE, *({**record, "name": n, "line": i} for n, i in
                                                       (("Mode", 9), ("Options", 12), ("Opts", 15)))],
               "sets": {"all": ["Mode", "Options", "Opts", "SearchType", "run"]}}
    entries = [DOC_RUN_ENTRY, DOC_TYPE_ENTRY,
               *({"name": n, "kind": "type", "description": ""} for n in ("Mode", "Options", "Opts"))]
    proc, path, _, _ = _doc_plan(tmp_path, "--doc-errors", skill=IMPORTS_SKILL, entries=entries, surface=surface)
    assert proc.returncode == 0, proc.stderr
    checks = {c["name"]: c for g in json.loads(path.read_text(encoding="utf-8"))["files"] for c in g["checks"]}
    assert set(checks) == {"Mode", "Options", "SearchType", "run"}
    assert checks["run"]["imports"] == [DOC_IMPORT]
    assert checks["SearchType"]["imports"] == [
        DOC_IMPORT, {"at": "SKILL.md:5", "statement": "from pkg import ( SearchType as ST, )"}]
    assert checks["Mode"]["imports"] == checks["Options"]["imports"] == [IMPORTS_TYPED]
    assert "members" not in checks["Mode"] and "documented" not in checks["Mode"]


@pytest.mark.parametrize("fence, imported", [
    ("```\nfrom pkg import run\n```", True),
    ("```python\nfrom pkg import run, run  # twice\n```", True),
    ("```js\nimport Default, { run } from 'pkg'\n```", True),
    ("```python\nfrom .x import run\n```", False),
    ("```python\nimport pkg\n```", False),
    ("```python\n# from pkg import run\n```", False),
    ("```ts\nimport * as p from \"pkg\";\n```", False),
    ("```ts\nimport run from \"pkg\";\n```", False),
    ("```ts\nimport { run } from \"./run\";\n```", False),
    ("```ts\nimport { run } from \"/abs/run\";\n```", False),
    ("```ts\n// import { run } from \"pkg\";\n```", False),
    ("```ts\nfrom pkg import run\n```", False),
    ("```python\nimport { run } from \"pkg\";\n```", False),
    ("```json\nfrom pkg import run\n```", False),
    ("```bash\nfrom pkg import run\n```", False),
    ("from pkg import run", False),
    ("```ts\nimport type { run } from \"pkg\";\n```", True),
    ("```ts\nimport { /* x */ run } from \"pkg\";\n```", True),
    ("```python\nfrom pkg import run; run('q')\n```", True),
], ids=["untagged", "named-twice", "default-beside-named", "relative-python", "import-module", "python-comment",
        "namespace", "default", "relative-ts", "absolute-ts", "ts-comment", "python-in-ts", "ts-in-python", "json",
        "bash", "prose", "type-only", "inline-block-comment", "python-semicolon"])
def test_only_a_fenced_import_of_the_name_by_its_own_name_is_listed(tmp_path, fence, imported):
    """#1084: an import line names a check's name only in a fenced Python, TS/JS or untagged block, past the
    frontmatter, by the name itself, from a module that is not relative; a relative module, an `import M`, a default
    or namespace import, a commented-out line, another language's grammar, a data or shell fence and running text give
    none. A statement that names the name twice is listed once, and a TS `import type`, an inline `/* */` comment and a
    Python statement a `;` ends are read as imports."""
    skill = f"---\nname: demo\n---\n\n{fence}\n\n`run(query: str) -> list` searches.\n"
    proc, path, _, _ = _doc_plan(tmp_path, "--doc-errors", skill=skill, entries=[DOC_RUN_ENTRY])
    assert proc.returncode == 0, proc.stderr
    [check] = [c for g in json.loads(path.read_text(encoding="utf-8"))["files"] for c in g["checks"]]
    assert ("imports" in check) is imported
    if imported:
        [item] = check["imports"]
        assert item["at"] == "SKILL.md:6"


def _without_doc_lists(plan: dict) -> dict:
    """`plan` less each check's `imports` and `members`, and less each check with no `documented` and each group that
    holds no other, its batches taken again over the groups left (#1188)."""
    files = []
    for group in plan["files"]:
        checks = [{k: v for k, v in c.items() if k not in ("imports", "members")} for c in group["checks"]
                  if "documented" in c]
        if checks:
            files.append({**group, "checks": checks})
    return {**plan, "files": files, "batches": mod.batches(files)}


def test_without_doc_errors_the_plan_is_the_one_before(tmp_path):
    """#1084: only a Deep-tier plan carries `imports` and `members`: without --doc-errors no check holds either and
    no check lacks `documented`, and a Deep-tier plan less them is that plan, so the Forge tier's checks, judge work
    and records are unchanged: the plan without the flag is the one the script wrote before --doc-errors existed."""
    proc, path, _, _ = _doc_plan(tmp_path, "--doc-errors", skill=IMPORTS_SKILL)
    assert proc.returncode == 0, proc.stderr
    deep = json.loads(path.read_text(encoding="utf-8"))
    proc, path, _, _ = _doc_plan(tmp_path, skill=IMPORTS_SKILL)
    assert proc.returncode == 0, proc.stderr
    forge = json.loads(path.read_text(encoding="utf-8"))
    assert _without_doc_lists(deep) == forge != deep
    assert "imports" not in path.read_text(encoding="utf-8") and "members" not in path.read_text(encoding="utf-8")
    documented = {"params": "query: str", "return_type": "list"}
    assert forge == {"compared": 1, "files": [{"file": SEARCH_PY, "checks": [
        {"name": "run", "line": 10, "signatureLine": "def run(query: str) -> list:", "documented": documented}]}],
        "batches": [{"files": [SEARCH_PY], "checks": 1}],
        "notCompared": [], "overSurface": True, "documentedSignatures": {"run": documented},
        "documentedAlternatives": {}}
    assert json.loads(proc.stdout)["checks"] == 1


def test_doc_errors_without_a_skill_dir_exits_1(tmp_path):
    """#1084: --doc-errors reads the skill's import lines, so without --skill-dir plan exits 1, naming both flags."""
    inventory = _write(tmp_path / "inventory.json", {"exports": [DOC_RUN_ENTRY, DOC_TYPE_ENTRY]})
    surface = _write(tmp_path / "surface.json", DOC_SURFACE)
    proc = _run("plan", "--inventory", inventory, "--surface", surface, "--doc-errors")
    assert proc.returncode == 1 and proc.stdout == ""
    assert "--doc-errors" in proc.stderr and "--skill-dir" in proc.stderr


@pytest.mark.parametrize("skill, entries, surface", [
    ("# Demo\n\n`run(query: str) -> list` searches.\n", [DOC_RUN_ENTRY, {**DOC_TYPE_ENTRY, "fields": []}],
     DOC_SURFACE),
    (DOC_SKILL, [DOC_RUN_ENTRY, DOC_TYPE_ENTRY],
     {**DOC_SURFACE, "exports": [DOC_RUN, {**DOC_SEARCH_TYPE, "file": None}]}),
    (DOC_SKILL, [DOC_RUN_ENTRY, DOC_TYPE_ENTRY],
     {**DOC_SURFACE, "exports": [DOC_RUN, {**DOC_SEARCH_TYPE, "file": " "}]}),
    (DOC_SKILL, [DOC_RUN_ENTRY, DOC_TYPE_ENTRY], {"exports": [DOC_RUN], "sets": {"all": ["run"]}}),
    (DOC_SKILL, [DOC_RUN_ENTRY], DOC_SURFACE),
], ids=["no-members-and-no-import", "fileless-record", "blank-file", "off-universe", "undocumented"])
def test_a_name_with_no_file_or_nothing_to_compare_gets_no_doc_check(tmp_path, skill, entries, surface):
    """#1084: a documented name with no compared form gets no check when it has no member and the skill imports it
    nowhere, when its record has no file (and it is not in `notCompared`, which lists only names with a form), when
    it is off the signature universe, or when the skill imports a name it does not document."""
    proc, path, _, _ = _doc_plan(tmp_path, "--doc-errors", skill=skill, entries=entries, surface=surface)
    assert proc.returncode == 0, proc.stderr
    plan = json.loads(path.read_text(encoding="utf-8"))
    assert [c["name"] for g in plan["files"] for c in g["checks"]] == ["run"]
    assert (plan["compared"], plan["notCompared"]) == (1, [])
    assert json.loads(proc.stdout)["checks"] == 1


def test_a_fallback_plan_with_doc_errors_is_the_signature_map(tmp_path):
    """#1084: the fallback per-file scan's plan has no surface, hence no checks: --doc-errors (with --skill-dir)
    adds none and leaves its maps as they are."""
    _write(tmp_path / "skill" / "SKILL.md", DOC_SKILL)
    inventory = _write(tmp_path / "inventory.json", {"exports": [DOC_RUN_ENTRY, DOC_TYPE_ENTRY]})
    flagged = _run("plan", "--inventory", inventory, "--skill-dir", str(tmp_path / "skill"), "--doc-errors")
    assert flagged.returncode == 0, flagged.stderr
    plan = json.loads(flagged.stdout)
    assert (plan["files"], plan["compared"], plan["notCompared"]) == ([], 0, [])
    assert plan == json.loads(_run("plan", "--inventory", inventory).stdout)


def _doc_score(tmp_path: Path, *results: dict, plan: bool = True, flags: tuple[str, ...] = ("--doc-errors",)) -> dict:
    """score over the plan of DOC_SKILL made with `flags` (a Deep-tier plan by default), with `results` (the result
    objects of its one batch's judge, saved as one array, #1188) and, unless `plan` is false, --plan."""
    proc, path, inventory, surface = _doc_plan(tmp_path, *flags)
    assert proc.returncode == 0, proc.stderr
    assert len(json.loads(path.read_text(encoding="utf-8"))["batches"]) == 1
    file = _write(tmp_path / "signatures-1.txt", json.dumps(list(results)))
    proc = _run("score", "--inventory", inventory, "--surface", surface, *(["--plan", str(path)] if plan else []),
                "--results", file)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return json.loads(proc.stdout)


def _doc_record(issue: str, at: str = "SKILL.md:4", name: str = "SearchType") -> dict:
    return {"severity": "Info", "category": "observation", "title": f"Not checked by script: {name}", "source": at,
            "export": name, "issue": f"the skill documents `{name}` at `{at}` otherwise than the source: {issue}",
            "remediation": DOC_ERROR_REMEDIATION}


def test_a_judge_s_doc_error_is_an_info_observation_that_changes_no_count(tmp_path):
    """#1084: a `doc_errors` item at a place an `imports` or `members` item of its name's check gives is an Info
    `Not checked by script: {name}` observation at that line, after the mismatch records, asking for the
    documentation to match the source. Signature Accuracy, `totalDocumented`, `comparedNames`, `mismatches` and the
    warnings are those of the same results without it."""
    mismatch = {"name": "run", "line": 10, "source_sig": "(query: str, *, top_k: int) -> list",
                "documented_sig": "(query: str) -> list", "issue": "missing keyword parameter 'top_k'"}
    clean = [{"file": SEARCH_PY, "signature_mismatches": [mismatch]}, {"file": TYPES_PY, "signature_mismatches": []}]
    flagged = [clean[0], {**clean[1], "doc_errors": [DOC_ERROR], "undecided": []}]
    without, out = _doc_score(tmp_path / "a", *clean), _doc_score(tmp_path / "b", *flagged)
    assert [g["title"] for g in out["gapRecords"]] == ["Signature mismatch: run", "Not checked by script: SearchType"]
    assert out["gapRecords"][1] == _doc_record(f"{DOC_ERROR['issue']} (`pkg/search.py:1`)")
    assert out["gapRecords"][0] == without["gapRecords"][0]
    assert {k: v for k, v in out.items() if k != "gapRecords"} == {k: v for k, v in without.items()
                                                                   if k != "gapRecords"}
    assert (out["signatureAccuracy"], out["totalDocumented"], out["comparedNames"]) == (0.0, 1, ["run"])


def test_doc_errors_at_one_place_are_one_record(tmp_path):
    """#1084: the items of one name at one place, however its path is written and from whichever result, are one
    record, in result order, their issues joined with `; ` and an item repeated word for word once; a member error at
    the members' place is another record of the name."""
    other = {**DOC_ERROR, "at": "./SKILL.md:4", "source": "pkg/types.py:3", "issue": "SearchType lives in pkg.types"}
    member = {**DOC_ERROR, "at": "SKILL.md:7", "source": "pkg/types.py:3", "issue": "SearchType has no CHUNKS member"}
    out = _doc_score(tmp_path, {"file": SEARCH_PY, "signature_mismatches": [], "doc_errors": [DOC_ERROR, other]},
                     {"file": TYPES_PY, "signature_mismatches": [], "doc_errors": [member, DOC_ERROR]})
    assert out["gapRecords"] == [
        _doc_record(f"{DOC_ERROR['issue']} (`pkg/search.py:1`); SearchType lives in pkg.types (`pkg/types.py:3`)"),
        _doc_record("SearchType has no CHUNKS member (`pkg/types.py:3`)", at="SKILL.md:7")]
    assert out["warnings"] == []


@pytest.mark.parametrize("value, problem", [
    ("none", "`doc_errors` must be a list when present (may be empty), not \"none\"; the list is dropped"),
    ({"name": "SearchType"}, "`doc_errors` must be a list when present"),
    ([3], "doc_errors[0] is not an object; the item is dropped"),
    ([{**DOC_ERROR, "issue": " "}], "doc_errors[0] must give `issue` as a non-empty string; the item is dropped"),
    ([{k: v for k, v in DOC_ERROR.items() if k != "source"}], "doc_errors[0] must give `source` as a non-empty"),
    ([{**DOC_ERROR, "name": 7, "at": None}], "doc_errors[0] must give `name`, `at` as a non-empty string"),
    ([{**DOC_ERROR, "at": "SKILL.md"}], "doc_errors[0] gives `at` \"SKILL.md\", no `<path>:<line>` place"),
    ([{**DOC_ERROR, "at": "SKILL.md:5"}], "doc_errors[0] puts `SearchType` at `SKILL.md:5`, which no `imports` or "
                                          "`members` item of the plan's check of the name gives"),
    ([{**DOC_ERROR, "name": "run", "at": "SKILL.md:7"}], "doc_errors[0] puts `run` at `SKILL.md:7`"),
], ids=["a-string", "an-object", "no-object", "blank-issue", "no-source", "two-blank", "bad-at", "unplanned-at",
        "another-name-s-place"])
def test_a_malformed_doc_error_is_dropped_with_a_warning(tmp_path, value, problem):
    """#1084: `doc_errors` grades nothing, so a value that is no list, an item that is no object, leaves `name`, `at`,
    `source` or `issue` blank, gives an `at` that is no place or one no `imports` or `members` item of that name's
    check gives (run's check carries no `members`) is dropped with one warning naming the result's file, never a
    schema breach: score exits 0 and records none of it."""
    out = _doc_score(tmp_path, {"file": TYPES_PY, "signature_mismatches": [], "doc_errors": value},
                     {"file": SEARCH_PY, "signature_mismatches": []})
    assert out["gapRecords"] == []
    [warning] = out["warnings"]
    assert warning.startswith(f"the result for `{TYPES_PY}`: ") and problem in warning, warning


@pytest.mark.parametrize("name, file", [("run", SEARCH_PY), ("SearchType", TYPES_PY)])
def test_a_plan_without_doc_errors_drops_every_doc_error(tmp_path, name, file):
    """#1084: a Forge-tier plan (no --doc-errors) gives no check an `imports` or `members` item, so with it a
    `doc_errors` item a judge returns stray, for a documented name with a check or for one with none, is dropped
    with a warning and recorded nowhere: --plan is not the same as no plan."""
    item = {**DOC_ERROR, "name": name}
    out = _doc_score(tmp_path, {"file": file, "signature_mismatches": [], "doc_errors": [item]},
                     {"file": SEARCH_PY, "signature_mismatches": []}, flags=())
    assert out["gapRecords"] == []
    assert [w for w in out["warnings"] if "doc_errors" in w] == [
        f"the result for `{file}`: doc_errors[0] puts `{name}` at `SKILL.md:4`, which no `imports` or `members` item "
        "of the plan's check of the name gives; the item is dropped"]


def test_without_the_plan_a_doc_error_of_a_documented_name_stands(tmp_path):
    """#1084: without --plan any place that parses will do, but the name must be one the skill documents: an
    undocumented name's item is dropped with a warning, a documented one's recorded; an absent or null list is
    none."""
    stranger = {**DOC_ERROR, "name": "Stranger"}
    out = _doc_score(tmp_path, {"file": TYPES_PY, "signature_mismatches": [], "doc_errors": [stranger, DOC_ERROR]},
                     {"file": SEARCH_PY, "signature_mismatches": [], "doc_errors": None}, plan=False)
    assert out["gapRecords"] == [_doc_record(f"{DOC_ERROR['issue']} (`pkg/search.py:1`)")]
    assert out["warnings"] == [f"the result for `{TYPES_PY}`: doc_errors[0] names `Stranger`, which the skill does "
                               "not document; the item is dropped"]


def test_the_plan_s_doc_places_are_read_from_its_imports_and_members(tmp_path):
    """#1084: load_plan_doc_places reads each check's `imports` and `members` places as parse_at reads them, and a
    plan without --doc-errors gives none, so with it every `doc_errors` item is dropped."""
    proc, path, _, _ = _doc_plan(tmp_path, "--doc-errors")
    assert proc.returncode == 0, proc.stderr
    assert mod.load_plan_doc_places(str(path)) == {"run": {("SKILL.md", 4)},
                                                   "SearchType": {("SKILL.md", 4), ("SKILL.md", 7)}}
    proc, path, _, _ = _doc_plan(tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert mod.load_plan_doc_places(str(path)) == {}


def test_empty_params_on_a_kind_that_takes_none_is_no_signature():
    """#794 is for a function documented as taking nothing: a `type` or `constant` entry with `params: ""` and no
    other field documents no signature, so it is not planned."""
    inventory = [{"name": "Mode", "kind": "type", "params": ""}, {"name": "VERSION", "kind": "constant", "params": ""}]
    surface = [{"name": "Mode", "kind": "type", "file": "src/a.ts", "line": 1},
               {"name": "VERSION", "kind": "constant", "file": "src/a.ts", "line": 2}]
    assert mod.documented_signatures(inventory) == {}
    assert mod.plan(inventory, ["Mode", "VERSION"], surface)["compared"] == 0


# --------------------------------------------------------------------------
# every documented form of a name (#826) and a component constant's form (#837)
# --------------------------------------------------------------------------

BRIEF = {"name": "Canvas", "kind": "function", "params": "{ of }", "description": "SKILL.md's quick form."}
# A typed props list claims it is complete: an optional prop it leaves out is an `omitted-optional` difference.
DETAILED = {"name": "Canvas", "kind": "function",
            "params": "{ of?: Export; meta?: Meta; sourceState?: SourceState; layout?: Layout }",
            "description": "The reference file's props."}
CANVAS_USAGE = {"name": "Canvas", "kind": "function", "usage_signature": "<Canvas of={Primary} />",
                "description": "SKILL.md's usage."}
# Storybook 7 renamed the prop `story` to `of`: a usage that still sets `story` really mismatches.
CANVAS_STORY = {"name": "Canvas", "kind": "function", "usage_signature": "<Canvas story={Primary} />",
                "description": "SKILL.md's usage, from Storybook 6."}
CANVAS_SOURCE_SIG = ("(props: { of?: Export; meta?: Meta; sourceState?: SourceState; layout?: Layout; "
                     "className?: string })")
# The detailed form, form 1, leaves out an optional prop of the source.
OMITS_CLASSNAME = {"name": "Canvas", "line": 12, "form": 1, "difference": "omitted-optional",
                   "source_sig": CANVAS_SOURCE_SIG, "documented_sig": f"({DETAILED['params']})",
                   "issue": "the typed props list leaves out the optional 'className'"}
# The usage, form 0, sets a prop the source does not declare.
SETS_STORY = {"name": "Canvas", "line": 12, "form": 0, "source_sig": CANVAS_SOURCE_SIG,
              "documented_sig": "<Canvas story={Primary} />", "issue": "the usage sets 'story', a prop Canvas lacks"}


@pytest.mark.parametrize("entries, alternatives", [
    ([BRIEF, DETAILED], [{"params": DETAILED["params"]}]),
    ([BRIEF, {**BRIEF, "description": "Repeated in a reference file."}], None),
    ([BRIEF], None),
], ids=["two-forms", "two-identical-forms", "one-form"])
def test_every_documented_form_of_a_name_is_offered_as_an_alternative(tmp_path, entries, alternatives):
    """#826 (storybook Canvas): SKILL.md writes `{ of }`, a reference file the full props list. Only the first was
    planned. The check keeps `{ of }` as `documented` and offers the other as `alternatives`, and the fallback scan
    gets it in `documentedAlternatives`; a name with one distinct form gets neither, and `documentedSignatures` is
    unchanged."""
    inventory = _write(tmp_path / "inventory.json", {"exports": entries, "cross_check_mismatches": []})
    surface = _write(tmp_path / "surface.json", CANVAS_SURFACE)
    plan = json.loads(_run("plan", "--inventory", inventory, "--surface", surface).stdout)
    [check] = plan["files"][0]["checks"]
    assert check["documented"] == {"params": "{ of }"}
    assert plan["documentedSignatures"] == {"Canvas": {"params": "{ of }"}}
    fallback = json.loads(_run("plan", "--inventory", inventory).stdout)
    assert fallback["documentedSignatures"] == plan["documentedSignatures"]
    if alternatives is None:
        assert "alternatives" not in check and fallback["documentedAlternatives"] == {}
    else:
        assert list(check) == ["name", "line", "signatureLine", "documented", "alternatives"]
        assert check["alternatives"] == alternatives
        assert fallback["documentedAlternatives"] == {"Canvas": alternatives}
    # a check that offers files and forms lists its alternatives before its candidates
    [check] = mod.plan([COMPOSE, {**COMPOSE, "params": "csfExports"}], ["composeStories"],
                       COMPOSE_RECORDS)["files"][0]["checks"]
    assert list(check) == ["name", "line", "signatureLine", "documented", "alternatives", "candidates"]
    assert check["alternatives"] == [{"params": "csfExports", "return_type": "ComposedStories"}]


@pytest.mark.parametrize("entries, forms", [
    ([BRIEF, {**BRIEF, "signature_form": "full"}], [{"params": "{ of }"}]),
    ([{**BRIEF, "signature_form": "full"}, BRIEF], [{"params": "{ of }", "signature_form": "full"}]),
    ([{**BRIEF, "params": ["a", "b"]}, {**BRIEF, "params": "a, b"}], [{"params": ["a", "b"]}]),
    ([{**BRIEF, "params": "{ of,\n  meta }"}, {**BRIEF, "params": "{ of, meta }"}], [{"params": "{ of,\n  meta }"}]),
    ([{**DETAILED, "signature_form": "partial"}, DETAILED], [{"params": DETAILED["params"]}]),
    ([DETAILED, {**DETAILED, "signature_form": "partial"}], [{"params": DETAILED["params"]}]),
    ([{**BRIEF, "signature_form": "partial"}, {**BRIEF, "params": "{ of, meta }"}, BRIEF],
     [{"params": "{ of, meta }"}, {"params": "{ of }"}]),
    ([{**BRIEF, "return_type": "JSX.Element"}, {**BRIEF, "return_type": "JSX.Element", "usage_signature": None}],
     [{"params": "{ of }", "return_type": "JSX.Element"}]),
    ([BRIEF, {**BRIEF, "usage_signature": [], "return_type": "  "}], [{"params": "{ of }"}]),
    ([{"name": "Canvas", "kind": "function", "return_type": "JSX.Element"},
      {"name": "Canvas", "kind": "function", "params": "", "return_type": "JSX.Element"}],
     [{"params": "", "return_type": "JSX.Element"}]),
    ([{"name": "Canvas", "kind": "function", "params": [], "return_type": "JSX.Element"},
      {"name": "Canvas", "kind": "function", "params": None, "return_type": "JSX.Element"}],
     [{"params": [], "return_type": "JSX.Element"}]),
], ids=["full-label-and-none", "none-and-full-label", "list-and-joined-string", "whitespace", "partial-then-full",
        "full-then-partial", "partial-full-pair-around-another", "a-null-key", "an-empty-list-and-a-blank-key",
        "no-params-then-empty-params", "empty-params-then-null-params"])
def test_entries_that_say_the_same_thing_are_one_form(entries, forms):
    """Two entries that differ only by a `full` label, a list against its items joined, or spacing are one form, so
    no copy of a form is offered as its own alternative. Of two that differ only by the partial label, the full one
    stands, where the rank would have put it: a partial copy never lowers a full form's grade. Of two that differ
    only by a blank `params` against none (absent or null), the blank one stands in either order (#1025): it claims
    the export takes none, where the other claims nothing about parameters."""
    assert mod.documented_forms(entries) == {"Canvas": forms}
    assert mod.documented_signatures(entries) == {"Canvas": forms[0]}


def test_the_form_helpers_are_the_validators():
    """#888: validate-inventory.py's floor check reads a floor origin's form as this script tells two entries
    apart, so the helpers and the signature field list live there and this script reads them from it."""
    inventory = mod._inventory()
    assert "SIGNATURE_FIELDS = " not in SCRIPT.read_text(encoding="utf-8") and not hasattr(mod, "SIGNATURE_FIELDS")
    entry = {"name": "f", "kind": "function", "params": "a", "return_type": "R", "usage_signature": "f(a)",
             "description": "x", "signature_form": "partial"}
    assert list(mod._form(entry)) == [*inventory.SIGNATURE_FIELDS, "signature_form"]
    for value in (None, "a,\n  b", ["a", {"b": 1}], {"x": 2}, 3):
        assert mod._field_text(value) == inventory.field_text(value)
    fields = {"params": ["a", "b"], "return_type": "  ", "usage_signature": None, "signature_form": "partial"}
    assert mod._form_key(fields) == inventory.form_key(fields) == (("params", "a, b"),)


@pytest.mark.parametrize("entries, forms", [
    ([{"name": "helper", "kind": "function", "params": ""}, HELPER], [HELPER]),
    ([{"name": "helper", "kind": "function", "return_type": "number"}, HELPER], [HELPER, {"return_type": "number"}]),
    ([{"name": "helper", "kind": "function", "params": "", "return_type": "number"}, HELPER],
     [HELPER, {"params": "", "return_type": "number"}]),
    ([HELPER, {"name": "helper", "kind": "function", "params": [], "return_type": "void"}],
     [HELPER, {"params": [], "return_type": "void"}]),
    ([{"name": "helper", "kind": "function", "params": "", "signature_form": "full"},
      {**HELPER, "signature_form": "partial"}], [{**HELPER, "signature_form": "partial"}]),
    ([{"name": "helper", "kind": "function", "params": ""},
      {"name": "helper", "kind": "function", "params": [], "return_type": "void"}],
     [{"params": ""}, {"params": [], "return_type": "void"}]),
    ([HELPER, {"name": "helper", "kind": "function", "return_type": "(nodes, edges)"}], [HELPER]),
    ([HELPER, {"name": "helper", "kind": "function", "params": "", "return_type": "  "}], [HELPER]),
], ids=["empty-then-full", "no-params-then-full", "empty-with-a-return-type-then-full", "full-then-empty-list",
        "empty-full-then-partial", "two-empty", "a-value-name-return", "a-blank-return"])
def test_a_form_that_lists_no_members_is_an_alternative_only_when_it_states_a_return(entries, forms):
    """A form with empty or no `params` and no usage form says nothing of what the name takes: a declaration that
    takes none would match it and hide a wrong parameter list. So it never stands as `documented` beside a form
    that lists members, and the rank test above keeps each row's `documented` form. It is an alternative only when
    it states a return type (#914), after every form that lists members, so the return it states is compared too;
    a blank return, or one written as names of values, states none, and such a form is never offered."""
    expected = [{f: form[f] for f in ("params", "return_type", "signature_form") if f in form} for form in forms]
    assert mod.documented_forms(entries) == {"helper": expected}
    assert mod.documented_signatures(entries) == {"helper": expected[0]}
    [check] = mod.plan(entries, ["helper"], [{"name": "helper", "kind": "function", "file": "src/helper.ts",
                                              "line": 1}])["files"][0]["checks"]
    assert check["documented"] == expected[0]
    assert check.get("alternatives") == (expected[1:] or None)


DEFAULT_ENV_USAGE = {"name": "default_env", "kind": "function", "usage_signature": "coco.default_env()",
                     "description": "SKILL.md's call example."}
DEFAULT_ENV_RETURN = {"name": "default_env", "kind": "function", "params": "", "return_type": "Environment",
                      "description": "The reference file's signature."}
DEFAULT_ENV_SURFACE = {"exports": [{"name": "default_env", "kind": "function", "file": "coco/env.py", "line": 12,
                                    "signatureLine": "def default_env() -> EnvironmentSettings:",
                                    "origin": "extraction"}],
                       "sets": {"all": ["default_env"]}}


def test_a_no_parameter_form_that_states_a_return_is_compared(tmp_path):
    """#914: a skill gives `coco.default_env()` as a call example and, in a reference file, `params: ""` with
    `return_type: "Environment"`. The plan held the call example alone, so the documented return type was never
    compared and a wrong one passed. The return-stating form is now offered after it, and its mismatch, however the
    judge writes the form (bare, with the name or the receiver before its group, or as its return alone), is one
    Critical gap of form 2, with no `form` warning."""
    inventory = _write(tmp_path / "inventory.json", {"exports": [DEFAULT_ENV_USAGE, DEFAULT_ENV_RETURN],
                                                     "cross_check_mismatches": []})
    surface = _write(tmp_path / "surface.json", DEFAULT_ENV_SURFACE)
    plan_path = tmp_path / "signature-plan.json"
    proc = _run("plan", "--inventory", inventory, "--surface", surface, "--output", str(plan_path))
    assert proc.returncode == 0, proc.stderr
    [check] = json.loads(plan_path.read_text(encoding="utf-8"))["files"][0]["checks"]
    assert check["documented"] == {"usage_signature": "coco.default_env()"}
    assert check["alternatives"] == [{"params": "", "return_type": "Environment"}]
    for sig in ("() -> Environment", "default_env() -> Environment", "coco.default_env() -> Environment",
                "-> Environment"):
        mismatch = {"name": "default_env", "line": 12, "form": 1, "source_sig": "() -> EnvironmentSettings",
                    "documented_sig": sig, "issue": "the source returns `EnvironmentSettings`"}
        results = _write(tmp_path / "s.txt", json.dumps({"file": "coco/env.py", "signature_mismatches": [mismatch]}))
        proc = _run("score", "--inventory", inventory, "--surface", surface, "--plan", str(plan_path),
                    "--results", results)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        out = json.loads(proc.stdout)
        [gap] = out["gapRecords"]
        assert (gap["severity"], gap["title"]) == ("Critical", "Signature mismatch: default_env (form 2 of 2)"), sig
        assert gap["issue"].endswith("(documented form 2 of 2: `() -> Environment`)"), gap["issue"]
        assert (out["matchingSignatures"], out["totalDocumented"]) == (0, 1)
        assert not any("`form`" in w for w in out["warnings"]), out["warnings"]
    # the call example written without its receiver still quotes form 0: each form keeps its own gap
    results = [{"file": "coco/env.py", "signature_mismatches": [
        {"name": "default_env", "line": 12, "form": 0, "source_sig": "() -> EnvironmentSettings",
         "documented_sig": "default_env()", "issue": "`coco` does not export `default_env`"},
        {"name": "default_env", "line": 12, "form": 1, "source_sig": "() -> EnvironmentSettings",
         "documented_sig": "() -> Environment", "issue": "the source returns `EnvironmentSettings`"}]}]
    out = mod.score([DEFAULT_ENV_USAGE, DEFAULT_ENV_RETURN], ["default_env"], DEFAULT_ENV_SURFACE["exports"], results)
    assert [g["title"] for g in out["gapRecords"]] == ["Signature mismatch: default_env (form 1 of 2)",
                                                       "Signature mismatch: default_env (form 2 of 2)"]
    assert not any("`form`" in w for w in out["warnings"]), out["warnings"]
    # a form with no `params` key is written by its return alone
    no_params = mod.documented_forms([HELPER, {"name": "helper", "kind": "function", "return_type": "number"}])
    assert [mod._form_text(f) for f in no_params["helper"]] == ["(x: number) -> number", "-> number"]
    assert mod._form_text({"return_type": "number"}) == "-> number"


DELETE_DATASET_PARAMS = {"name": "delete_dataset", "kind": "function", "params": "dataset_id, user=None",
                         "description": "The reference file's signature."}
DELETE_DATASET_USAGE = {"name": "delete_dataset", "kind": "function",
                        "usage_signature": ".delete_dataset(dataset_id, force=True)", "signature_form": "partial",
                        "description": "A Key params cell's call, its bare leading `.` kept."}
DELETE_DATASET_SURFACE = [{"name": "delete_dataset", "kind": "function", "file": "pkg/datasets.py", "line": 7,
                           "signatureLine": "def delete_dataset(dataset_id, user=None, force=False):",
                           "origin": "extraction"}]


def test_a_usage_quoted_without_its_bare_leading_dot_quotes_its_form():
    """#1073: the contract keeps a bare leading `.` before a Key params cell's call as its receiver
    (`.delete_dataset(dataset_id, force=True)`), and a judge may write the call without it. _quotes read only a
    dotted receiver, so that text quoted no form: a mismatch naming `form` 0 stayed on form 1 of 2, graded as a full
    form (an `omitted-optional` Critical), with no note. The bare `.` is now read as the receiver, so the mismatch is
    filed against the usage it quotes, form 2 of 2, its partial label giving Info, with the note that names it."""
    forms = mod.documented_forms([DELETE_DATASET_PARAMS, DELETE_DATASET_USAGE])["delete_dataset"]
    assert forms == [{"params": "dataset_id, user=None"},
                     {"usage_signature": ".delete_dataset(dataset_id, force=True)", "signature_form": "partial"}]
    mismatch = {"name": "delete_dataset", "line": 7, "form": 0, "source_sig": "(dataset_id, user=None, force=False)",
                "documented_sig": "delete_dataset(dataset_id, force=True)", "difference": "omitted-optional",
                "issue": "the call leaves out the optional `user`"}
    out = mod.score([DELETE_DATASET_PARAMS, DELETE_DATASET_USAGE], ["delete_dataset"], DELETE_DATASET_SURFACE,
                    [{"file": "pkg/datasets.py", "signature_mismatches": [mismatch]}])
    [gap] = out["gapRecords"]
    assert (gap["severity"], gap["title"]) == ("Info", "Partial signature: delete_dataset (form 2 of 2)")
    assert gap["issue"].endswith(
        "(documented form 2 of 2: `.delete_dataset(dataset_id, force=True)`)"), gap["issue"]
    assert [w for w in out["warnings"] if "`form`" in w] == [
        "pkg/datasets.py:7: a signature mismatch for `delete_dataset` names `form` 0, whose text its "
        "`documented_sig` is not: graded against form 1, the one it quotes"], out["warnings"]


DEFAULT_ENV_LINES = [f"# line {n}" for n in range(1, 20)]
DEFAULT_ENV_LINES[11] = DEFAULT_ENV_SURFACE["exports"][0]["signatureLine"]
DEFAULT_ENV_LINES[15] = "    return env"


@pytest.mark.parametrize("form", [{"return_type": "Environment"}, {"params": "", "return_type": "Environment"}],
                         ids=["no-params", "empty-params"])
@pytest.mark.parametrize("documented_sig", ["-> Environment", "() -> Environment"],
                         ids=["its-return-alone", "an-empty-group"])
def test_a_contradicted_return_on_a_form_that_lists_no_parameter_is_info(tmp_path, form, documented_sig):
    """#1025: the #914 alternative states only a return type, with no `params` key or a blank one, and the body
    returns the type it states where the declaration annotates another. The parameter fact was checked on the text
    the judge wrote, so `-> Environment` (as _form_text writes the form) had no parameter group and the tagged
    mismatch was Critical, while `() -> Environment` was Info. It is read from the form: one with no `params` claims
    nothing about parameters, and a blank one claims none against a declaration that takes none, so each writing is
    an Info observation, with no warning."""
    (tmp_path / "coco").mkdir()
    (tmp_path / "coco" / "env.py").write_bytes(("\n".join(DEFAULT_ENV_LINES) + "\n").encode("utf-8"))
    entries = [DEFAULT_ENV_USAGE, {"name": "default_env", "kind": "function", **form}]
    assert mod.documented_forms(entries)["default_env"] == [{"usage_signature": "coco.default_env()"}, form]
    mismatch = {"name": "default_env", "line": 12, "form": 1, "source_sig": "() -> EnvironmentSettings",
                "documented_sig": documented_sig, "difference": "annotation-contradicted", "evidence_line": 16,
                "issue": "the annotation says `EnvironmentSettings`; the body returns the environment"}
    out = mod.score(entries, ["default_env"], DEFAULT_ENV_SURFACE["exports"],
                    [{"file": "coco/env.py", "signature_mismatches": [mismatch]}], source_root=str(tmp_path))
    assert [m["severity"] for m in out["mismatches"]] == ["Info"], out["warnings"]
    assert (out["matchingSignatures"], out["signatureAccuracy"]) == (1, 100.0)
    assert not any("annotation-contradicted" in w or "`form`" in w for w in out["warnings"]), out["warnings"]
    assert [g["title"] for g in out["gapRecords"]] == ["Annotation contradicted: default_env (form 2 of 2)"]


def test_quotes_reads_a_name_before_the_group_and_an_empty_list():
    """#919: a judge writes the form it compared as the rules read a `documented_sig`, often with the name, or a
    dotted receiver and the name, before the parameters; and a form with blank or absent `params` reads as `()`.
    Each such text quotes its form, while `()` never quotes a form that gives only a usage, and a keyword, type
    parameters or a path before the group are no name: such a text quotes nothing. #1073: a usage also reads without
    one bare leading `.`, never without a run of dots (`..f(a)`, a spread's `...rest(a)`)."""
    empty = {"params": "", "return_type": "Environment"}
    rows = [
        ("Client.run(tasks, data)", {"params": "tasks, data"}, True),
        ("run_pipeline(tasks=None, data=None, datasets=None)", {"params": "tasks=None, data=None, datasets=None"},
         True),
        ("Canvas({ of })", {"params": "{ of }"}, True),
        ("Canvas({ of?: Export })", {"params": "{ of?: Export }", "signature_form": "partial"}, True),
        ("()", empty, True),
        ("() -> Environment", empty, True),
        ("default_env() -> Environment", empty, True),
        ("coco.default_env() -> Environment", empty, True),
        ("-> Environment", empty, True),
        ("()", {"return_type": "number"}, True),
        ("()", {"params": []}, True),
        ("coco.default_env()", {"usage_signature": "coco.default_env()"}, True),
        ("default_env()", {"usage_signature": "coco.default_env()"}, True),
        ("f(a)", {"usage_signature": "mod.f(a)"}, True),
        ("f(a)", {"usage_signature": ".f(a)"}, True),
        (".f(a)", {"usage_signature": ".f(a)"}, True),
        ("g(a)", {"usage_signature": ".f(a)"}, False),
        ("f(a)", {"usage_signature": "..f(a)"}, False),
        ("rest(a)", {"usage_signature": "...rest(a)"}, False),
        ("()", {"usage_signature": "coco.default_env()"}, False),
        ("()", {"params": "", "usage_signature": "coco.default_env()"}, False),
        ("def f(a)", {"params": "a"}, False),
        ("f<T>(a)", {"params": "a"}, False),
        ("Type::new(a)", {"params": "a"}, False),
        ("run_pipeline(steps, data)", {"params": "steps, *, data=None, context=None"}, False),
    ]
    assert [(sig, mod._quotes(sig, form)) for sig, form, _ in rows] == [(sig, quotes) for sig, _, quotes in rows]
    # #1073: only the one leading `.` stands without a name, so a usage of spaced dots never backtracks exponentially
    spaced = ". " * 24 + "x"
    start = time.perf_counter()
    assert mod.CALL_RECEIVER_RE.sub("", spaced, count=1) == spaced
    assert time.perf_counter() - start < 1, "CALL_RECEIVER_RE reads spaced dots in linear time"


@pytest.mark.parametrize("first, label, severity", [
    (CANVAS_USAGE, "partial", "Info"),
    (BRIEF, "partial", "Info"),
    (BRIEF, "full", "Critical"),
], ids=["usage-then-partial-props", "brief-then-partial-props", "brief-then-full-props"])
def test_a_mismatch_is_graded_against_the_form_it_names(tmp_path, first, label, severity):
    """#826 fixture (a): SKILL.md's form matches the declaration, which takes only optional props. The reference's
    typed props list, form 1, leaves out the optional `className`, so the judge reports it for form 1 and `score`
    grades it by that form's own label: partial, an Info observation (the gate passes, Signature Accuracy 100); full,
    Critical. With no `form`, or `form` 0, the same mismatch quotes form 1's text as its `documented_sig`, so it is
    graded against form 1 all the same, with a warning."""
    entries = [first, {**DETAILED, "signature_form": label}]
    inventory = _write(tmp_path / "inventory.json", {"exports": entries, "cross_check_mismatches": []})
    surface = _write(tmp_path / "surface.json", CANVAS_SURFACE)
    plan = json.loads(_run("plan", "--inventory", inventory, "--surface", surface).stdout)
    [check] = plan["files"][0]["checks"]
    assert check["documented"] == mod._form(first)
    assert check["alternatives"] == [{"params": DETAILED["params"], "signature_form": label}]
    results = _write(tmp_path / "s.txt", json.dumps({"file": "code/blocks/Canvas.tsx",
                                                     "signature_mismatches": [OMITS_CLASSNAME]}))
    gaps = tmp_path / "signature-gaps.json"
    proc = _run("score", "--inventory", inventory, "--surface", surface, "--results", results,
                "--gaps-output", str(gaps))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads(proc.stdout)
    assert [(m["difference"], m["severity"]) for m in out["mismatches"]] == [("omitted-optional", severity)]
    assert "form" not in out["mismatches"][0], "the mismatches[] keys the render reads are unchanged"
    category = "observation" if severity == "Info" else "signature-mismatch"
    [gap] = out["gapRecords"]
    assert (gap["severity"], gap["category"]) == (severity, category)
    assert gap["issue"].endswith(f"(documented form 2 of 2: `({DETAILED['params']})`)"), gap["issue"]
    assert gap["title"].endswith(" (form 2 of 2)"), gap["title"]
    assert out["signatureAccuracy"] == (100.0 if severity == "Info" else 0.0)
    assert not any("`form`" in w for w in out["warnings"]), out["warnings"]
    if severity == "Info":
        gate = _append_and_gate(tmp_path, gaps)
        assert (gate["gate"], gate["counts"]["Critical"], gate["counts"]["Info"]) == ("passed", 0, 1)
    unnamed = {k: v for k, v in OMITS_CLASSNAME.items() if k != "form"}
    for mismatch in (unnamed, {**unnamed, "form": None}, {**unnamed, "form": 0}):
        out = mod.score(entries, ["Canvas"], CANVAS_SURFACE["exports"],
                        [{"file": "code/blocks/Canvas.tsx", "signature_mismatches": [mismatch]}])
        assert [m["severity"] for m in out["mismatches"]] == [severity]
        assert "names `form` 0, whose text its `documented_sig` is not: graded against form 1, the one it quotes" in \
            "\n".join(out["warnings"])


@pytest.mark.parametrize("order", ["documented-first", "alternative-first"])
def test_each_form_that_does_not_match_is_reported(tmp_path, order):
    """A usage that sets a prop Canvas lacks (form 0) beside a typed list that leaves out an optional prop (form 1,
    labelled partial): each form is graded by its own label and each mismatch stands, two gaps whose title and Issue
    name the form, counted from 1, in one result file or two. The Info one never hides the Critical one, and two
    Critical ones at one declaration are two ledger records."""
    entries = [CANVAS_STORY, {**DETAILED, "signature_form": "partial"}]
    pair = [SETS_STORY, OMITS_CLASSNAME] if order == "documented-first" else [OMITS_CLASSNAME, SETS_STORY]
    for results in ([{"file": "code/blocks/Canvas.tsx", "signature_mismatches": pair}],
                    [{"file": "code/blocks/Canvas.tsx", "signature_mismatches": [m]} for m in pair]):
        out = mod.score(entries, ["Canvas"], CANVAS_SURFACE["exports"], results)
        assert [(m["documented_sig"], m["severity"]) for m in out["mismatches"]] == [
            ("<Canvas story={Primary} />", "Critical"), (f"({DETAILED['params']})", "Info")]
        assert (out["matchingSignatures"], out["totalDocumented"], out["signatureAccuracy"]) == (0, 1, 0.0)
        assert [(g["title"], g["issue"][g["issue"].rindex("(documented form"):]) for g in out["gapRecords"]] == [
            ("Signature mismatch: Canvas (form 1 of 2)", "(documented form 1 of 2: `<Canvas story={Primary} />`)"),
            ("Partial signature: Canvas (form 2 of 2)", f"(documented form 2 of 2: `({DETAILED['params']})`)")]
    gaps = _write(tmp_path / "signature-gaps.json", out["gapRecords"])
    ledger = tmp_path / "test-findings-20260101T000000Z-abcdef12.json"
    proc = subprocess.run([sys.executable, str(GAP_LEDGER), "append", "--ledger", str(ledger), "--stage",
                           "coverage-check", "--input", gaps], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout
    assert json.loads(proc.stdout)["appended"] == ["GAP-001", "GAP-002"]
    # one form reported twice keeps its most severe grade, and the other form's mismatch still stands
    out = mod.score(entries, ["Canvas"], CANVAS_SURFACE["exports"], [{"file": "code/blocks/Canvas.tsx",
                    "signature_mismatches": [OMITS_CLASSNAME, {**OMITS_CLASSNAME, "difference": None}, SETS_STORY]}])
    assert [m["severity"] for m in out["mismatches"]] == ["Critical", "Critical"]
    # two Critical gaps at one declaration: each form's title tells them apart, so the ledger keeps both
    assert [g["title"] for g in out["gapRecords"]] == ["Signature mismatch: Canvas (form 1 of 2)",
                                                       "Signature mismatch: Canvas (form 2 of 2)"]
    gaps = _write(tmp_path / "critical-gaps.json", out["gapRecords"])
    ledger = tmp_path / "test-findings-20260101T000000Z-bcdef123.json"
    proc = subprocess.run([sys.executable, str(GAP_LEDGER), "append", "--ledger", str(ledger), "--stage",
                           "coverage-check", "--input", gaps], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout
    assert (json.loads(proc.stdout)["appended"], json.loads(proc.stdout)["duplicates"]) == (["GAP-001", "GAP-002"], [])


TYPED_FULL = {"name": "Canvas", "kind": "function", "params": "{ of?: Export; meta?: Meta }"}
TYPED_PARTIAL = {"name": "Canvas", "kind": "function", "params": "{ of?: Export }", "signature_form": "partial"}
# Two partial forms: the typed list, form 0 (it lists parameters), then the usage.
PARTIAL_FIRST = [{**TYPED_FULL, "signature_form": "partial"}, {**CANVAS_USAGE, "signature_form": "partial"}]


@pytest.mark.parametrize("form, sig, severity", [
    (1, "({ of?: Export; meta?: Meta })", "Critical"),
    (1, "({  of?: Export  })", "Info"),
    (0, "{ of?: Export }", "Info"),
    (1, "Canvas({ of?: Export })", "Info"),
], ids=["index-of-the-partial-quoting-the-full-form", "honest-index", "index-of-the-full-quoting-the-partial-form",
        "name-before-the-group"])
def test_a_form_label_lowers_a_grade_only_for_the_form_the_mismatch_quotes(form, sig, severity):
    """A judge that compared the full typed list but names `form` 1, the partial one (counting from 1, say), would
    turn a Critical into an Info by the index alone. The partial label lowers the grade only when the mismatch's
    `documented_sig` is that form's text (whitespace runs as one, outer parentheses off, the name before the
    group left off, #919); otherwise a warning, and the mismatch is graded against the form it quotes."""
    mismatch = {"name": "Canvas", "line": 12, "form": form, "difference": "omitted-optional",
                "source_sig": "(props: { of?: Export; meta?: Meta; className?: string })", "documented_sig": sig,
                "issue": "the typed list leaves out the optional 'className'"}
    out = mod.score([TYPED_FULL, TYPED_PARTIAL], ["Canvas"], CANVAS_SURFACE["exports"],
                    [{"file": "code/blocks/Canvas.tsx", "signature_mismatches": [mismatch]}])
    assert [m["severity"] for m in out["mismatches"]] == [severity]
    honest = (form == 1) == (severity == "Info")
    assert any("whose text its `documented_sig` is not" in w for w in out["warnings"]) is not honest


# Six forms of one name, in rank order: four full lists, then two partial ones.
SIX_FORMS = [{"name": "run_pipeline", "kind": "function", "params": params} for params in (
    "tasks=None, data=None, datasets=None", "steps, *, data=None, context=None", "tasks, data", "tasks")] + [
    {"name": "run_pipeline", "kind": "function", "params": params, "signature_form": "partial"}
    for params in ("steps, *, data=None", "steps")]


def _misquote(form: int, documented_sig: str, difference: str | None = None) -> dict:
    """A mismatch of SIX_FORMS' form `form` at the orchestrator's declaration."""
    return {"name": "run_pipeline", "line": 53, "form": form, "source_sig": "(tasks: list[Task], data=None)",
            "documented_sig": documented_sig, "difference": difference, "issue": f"form {form} differs"}


def test_a_mismatch_that_quotes_no_form_keeps_its_form(tmp_path):
    """#919: two forms of one name misquoted at one declaration (the judge wrote each with the name, and left out
    what it read as optional) were both moved to form 0, titled `(form 1 of 6)`, and the gap ledger, which tells
    gaps apart by title, Source and `export`, kept one. A mismatch whose `documented_sig` quotes no form now keeps
    the form its `form` names, with a warning, and is graded as a full form: a partial label never lowers what the
    text does not quote, while the same mismatch that quotes its partial form is an Info. A misquoted `documented`
    form that is full is graded as before, with no warning."""
    assert [len(f) for f in mod.documented_forms(SIX_FORMS).values()] == [6]
    mismatches = [_misquote(1, "run_pipeline(steps, data)"),
                  _misquote(4, "run_pipeline(steps, *, data)", "omitted-optional")]
    out = mod.score(SIX_FORMS, ["run_pipeline"], [ORCHESTRATOR_RECORD],
                    [{"file": ORCHESTRATOR, "signature_mismatches": mismatches}])
    assert [(m["documented_sig"], m["severity"]) for m in out["mismatches"]] == [
        ("run_pipeline(steps, data)", "Critical"), ("run_pipeline(steps, *, data)", "Critical")]
    gap_forms = [(g["source"], g["title"], g["issue"][g["issue"].rindex("(documented form"):])
                 for g in out["gapRecords"]]
    assert gap_forms == [
        (f"{ORCHESTRATOR}:53", "Signature mismatch: run_pipeline (form 2 of 6)",
         "(documented form 2 of 6: `(steps, *, data=None, context=None)`)"),
        (f"{ORCHESTRATOR}:53", "Signature mismatch: run_pipeline (form 5 of 6)",
         "(documented form 5 of 6: `(steps, *, data=None)`)")]
    assert [w for w in out["warnings"] if "`form`" in w] == [
        f"{ORCHESTRATOR}:53: a signature mismatch for `run_pipeline` names `form` {k}, whose text its "
        f"`documented_sig` is not, nor any other form's: graded against form {k} as a full form" for k in (1, 4)]
    gaps = _write(tmp_path / "signature-gaps.json", out["gapRecords"])
    ledger = tmp_path / "test-findings-20260101T000000Z-abcdef12.json"
    proc = subprocess.run([sys.executable, str(GAP_LEDGER), "append", "--ledger", str(ledger), "--stage",
                           "coverage-check", "--input", gaps], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert (json.loads(proc.stdout)["appended"], json.loads(proc.stdout)["duplicates"]) == (["GAP-001", "GAP-002"], [])
    # the same omission, quoting its partial form, is an Info; a misquoted full `documented` form warns of nothing
    for mismatch, severity, title in (
            (_misquote(4, "run_pipeline(steps, *, data=None)", "omitted-optional"), "Info",
             "Partial signature: run_pipeline (form 5 of 6)"),
            (_misquote(0, "run_pipeline(tasks, data, datasets)"), "Critical",
             "Signature mismatch: run_pipeline (form 1 of 6)")):
        out = mod.score(SIX_FORMS, ["run_pipeline"], [ORCHESTRATOR_RECORD],
                        [{"file": ORCHESTRATOR, "signature_mismatches": [mismatch]}])
        assert [(m["severity"], g["title"]) for m, g in zip(out["mismatches"], out["gapRecords"])] == [
            (severity, title)]
        assert not any("`form`" in w for w in out["warnings"]), out["warnings"]


@pytest.mark.parametrize("sig, severity, title", [
    ("({ of?: Export })", "Critical", "Signature mismatch: Canvas (form 1 of 2)"),
    ("({ of?: Export; meta?: Meta })", "Info", "Partial signature: Canvas (form 1 of 2)"),
], ids=["quotes-no-form", "quotes-form-0"])
def test_a_mismatch_of_a_partial_documented_form_that_quotes_no_form_is_graded_as_full(sig, severity, title):
    """#919: `documented` is partial and the mismatch names it, `form` 0, but its `documented_sig` quotes no form:
    it stays at form 0 and is graded as a full form, with a warning, so the partial label never lowers what the
    text does not quote. The same omission quoting form 0 is an Info, with no warning."""
    assert mod.documented_forms(PARTIAL_FIRST)["Canvas"] == [mod._form(f) for f in PARTIAL_FIRST]
    mismatch = {"name": "Canvas", "line": 12, "form": 0, "difference": "omitted-optional",
                "source_sig": "(props: { of?: Export; meta?: Meta; className?: string })", "documented_sig": sig,
                "issue": "the typed list leaves out the optional 'className'"}
    out = mod.score(PARTIAL_FIRST, ["Canvas"], CANVAS_SURFACE["exports"],
                    [{"file": "code/blocks/Canvas.tsx", "signature_mismatches": [mismatch]}])
    assert [(m["severity"], g["title"]) for m, g in zip(out["mismatches"], out["gapRecords"])] == [(severity, title)]
    expected = [] if severity == "Info" else [
        "code/blocks/Canvas.tsx:12: a signature mismatch for `Canvas` names `form` 0, whose text its "
        "`documented_sig` is not, nor any other form's: graded against form 0 as a full form"]
    assert [w for w in out["warnings"] if "`form`" in w] == expected


def test_each_usage_of_a_list_is_a_form_of_its_own():
    """Two usages of one `usage_signature` list that both fail at one declaration are two mismatches: the
    `documented_sig` each quotes is part of the declaration's key."""
    entries = [{"name": "Canvas", "kind": "function", "usage_signature": ["<Canvas story={A} />",
                                                                           "<Canvas source={B} />"]}, TYPED_FULL]
    [usages] = [i for i, f in enumerate(mod.documented_forms(entries)["Canvas"]) if "usage_signature" in f]
    results = [{"file": "code/blocks/Canvas.tsx", "signature_mismatches": [
        {"name": "Canvas", "line": 12, "form": usages, "source_sig": "(props: { of?: Export })",
         "documented_sig": usage, "issue": f"sets a prop Canvas lacks: {usage}"}
        for usage in ("<Canvas story={A} />", "<Canvas source={B} />")]}]
    out = mod.score(entries, ["Canvas"], CANVAS_SURFACE["exports"], results)
    assert sorted(m["documented_sig"] for m in out["mismatches"]) == ["<Canvas source={B} />", "<Canvas story={A} />"]
    assert not any("whose text its `documented_sig` is not" in w for w in out["warnings"])


def test_naming_a_partial_alternative_never_lowers_a_critical():
    """A partial copy of the full form is the full form (the stricter label stands), so it offers no alternative a
    judge could name to turn the full form's Critical into an Info: the `form` is one the check never offered, a
    warning, and the mismatch is graded against the full form."""
    entries = [DETAILED, {**DETAILED, "signature_form": "partial", "description": "Props (simplified)."}]
    assert mod.documented_forms(entries) == {"Canvas": [{"params": DETAILED["params"]}]}
    out = mod.score(entries, ["Canvas"], CANVAS_SURFACE["exports"],
                    [{"file": "code/blocks/Canvas.tsx", "signature_mismatches": [OMITS_CLASSNAME]}])
    assert [m["severity"] for m in out["mismatches"]] == ["Critical"]
    assert (out["matchingSignatures"], out["signatureAccuracy"]) == (0, 0.0)
    assert any("names `form` 1, no form its check offered (0 to 0)" in w for w in out["warnings"])


@pytest.mark.parametrize("form", [2, 5])
def test_a_form_the_check_did_not_offer_is_a_warning(form):
    """A `form` past the forms the check offered names nothing the script can grade by: `warnings` names it, and
    the mismatch is graded against `documented` (full here, so Critical, where the partial alternative would have
    made it Info)."""
    entries = [BRIEF, {**DETAILED, "signature_form": "partial"}]
    mismatch = {**OMITS_CLASSNAME, "form": form, "documented_sig": "({ of, meta })"}  # the text of no form
    out = mod.score(entries, ["Canvas"], CANVAS_SURFACE["exports"],
                    [{"file": "code/blocks/Canvas.tsx", "signature_mismatches": [mismatch]}])
    assert [m["severity"] for m in out["mismatches"]] == ["Critical"]
    assert [w for w in out["warnings"] if "`form`" in w] == [
        f"code/blocks/Canvas.tsx:12: a signature mismatch for `Canvas` names `form` {form}, no form its check offered "
        "(0 to 1): graded against `documented`"]


def test_a_form_the_check_did_not_offer_names_the_judges_form_in_each_warning():
    """A `form` past the forms the check offered, against a partial `documented` form its text does not quote: both
    warnings name the `form` the judge wrote, never the `documented` form it is graded against."""
    mismatch = {"name": "Canvas", "line": 12, "form": 5, "difference": "omitted-optional",
                "source_sig": "(props: { of?: Export; meta?: Meta; className?: string })",
                "documented_sig": "({ of?: Export })", "issue": "the typed list leaves out the optional 'className'"}
    out = mod.score(PARTIAL_FIRST, ["Canvas"], CANVAS_SURFACE["exports"],
                    [{"file": "code/blocks/Canvas.tsx", "signature_mismatches": [mismatch]}])
    assert [m["severity"] for m in out["mismatches"]] == ["Critical"]
    assert [w for w in out["warnings"] if "`form`" in w] == [
        "code/blocks/Canvas.tsx:12: a signature mismatch for `Canvas` names `form` 5, no form its check offered "
        "(0 to 1): graded against `documented`",
        "code/blocks/Canvas.tsx:12: a signature mismatch for `Canvas` names `form` 5, whose text its "
        "`documented_sig` is not, nor any other form's: graded against form 0 as a full form"]


def test_two_declarations_in_one_file_each_keep_their_mismatch():
    """A name with several forms declared twice in one file (a check with no candidates): a mismatch at each
    declaration stands, whatever form each names; nothing collapses across declarations."""
    entries = [CANVAS_USAGE, {**DETAILED, "signature_form": "partial"}]
    records = [*CANVAS_SURFACE["exports"], {**CANVAS_SURFACE["exports"][0], "line": 30}]
    second = {**OMITS_CLASSNAME, "line": 30, "difference": None, "issue": "the second declaration takes no `of`"}
    for later in (second, {**second, "form": 0}):
        out = mod.score(entries, ["Canvas"], records,
                        [{"file": "code/blocks/Canvas.tsx", "signature_mismatches": [OMITS_CLASSNAME, later]}])
        assert [(m["line"], m["severity"]) for m in out["mismatches"]] == [(12, "Info"), (30, "Critical")]
        assert [g["source"] for g in out["gapRecords"]] == ["code/blocks/Canvas.tsx:12", "code/blocks/Canvas.tsx:30"]


def test_a_check_with_candidates_and_alternatives_keeps_the_closest_candidate_of_each_form():
    """A name the citations do not settle (candidates) and documented in two forms: of each form's mismatches at the
    candidates, the least severe stands (a form matches when it matches any candidate), and each form keeps its
    own."""
    entries = [COMPOSE, {**COMPOSE, "params": "csfExports"}]
    far = {"name": "composeStories", "line": 40, "source_sig": "(csfExports: T, globalConfig: Config)",
           "documented_sig": "(csfExports, projectAnnotations?)", "issue": "a required second parameter",
           "file": REACT}
    near = {**far, "line": 12, "file": VUE, "source_sig": "(csfExports: T, annotations?: Annotations)",
            "issue": "the second parameter is renamed", "difference": "parameter-name"}
    brief = [{**m, "form": 1, "documented_sig": "(csfExports)", "difference": None,
              "issue": "leaves out a required parameter"} for m in (far, near)]
    out = mod.score(entries, ["composeStories"], COMPOSE_RECORDS,
                    [{"file": REACT, "signature_mismatches": [far, near, *brief]}])
    assert [(m["file"], m["documented_sig"], m["severity"]) for m in out["mismatches"]] == [
        (REACT, "(csfExports)", "Critical"), (VUE, "(csfExports, projectAnnotations?)", "Low")]
    assert (out["matchingSignatures"], out["totalDocumented"]) == (0, 1)


def test_an_annotation_contradicted_mismatch_is_checked_against_its_form(tmp_path):
    """The facts of an `annotation-contradicted` mismatch are the named form's: form 0 states a return type, so the
    tag checks and the mismatch is an Info observation; form 1 states none, so the same mismatch reported for it
    is Critical, with the warning that names the fact that failed."""
    (tmp_path / VIZ_FILE).parent.mkdir(parents=True)
    (tmp_path / VIZ_FILE).write_bytes(VIZ_TEXT.encode("utf-8"))
    entries = [VIZ, {"name": "visualization_server", "kind": "function", "params": "port"}]
    for form, sig, severity in ((0, "(port: int = 8001)", "Info"), (1, "(port)", "Critical")):
        out = mod.score(entries, ["visualization_server"], VIZ_SURFACE["exports"],
                        [{"file": VIZ_FILE, "signature_mismatches": [{**CONTRADICTED, "form": form,
                                                                      "documented_sig": sig}]}],
                        source_root=str(tmp_path))
        assert [m["severity"] for m in out["mismatches"]] == [severity]
        failed = [w for w in out["warnings"] if "the documented signature states no return type" in w]
        assert len(failed) == (1 if form == 1 else 0), out["warnings"]


G_LINES = ["def g(a: int) -> bytes:", "    text = str(a)", "    return text"]


@pytest.mark.parametrize("form, documented_sig, severity", [
    ({"return_type": "str"}, "-> str", "Info"),
    ({"return_type": "str"}, "() -> str", "Info"),
    ({"return_type": "str"}, "(a: int) -> str", "Info"),
    ({"params": None, "return_type": "str"}, "() -> str", "Info"),
    ({"params": "", "return_type": "str"}, "-> str", "Critical"),
    ({"params": "", "return_type": "str"}, "() -> str", "Critical"),
    ({"params": "", "return_type": "str"}, "(a: int) -> str", "Critical"),
    ({"params": [], "return_type": "str"}, "(a: int) -> str", "Critical"),
    ({"params": "a: int", "return_type": "str"}, "(a: int) -> str", "Info"),
    ({"params": "a: int", "return_type": "str"}, "() -> str", "Critical"),
    ({"usage_signature": "g()", "return_type": "str"}, "() -> str", "Critical"),
    ({"params": "", "usage_signature": "g(a)", "return_type": "str"}, "g(a) -> str", "Info"),
], ids=["no-params-its-return-alone", "no-params-an-empty-group", "no-params-the-source-s-parameters",
        "null-params", "empty-params-its-return-alone", "empty-params-an-empty-group",
        "empty-params-the-source-s-parameters", "an-empty-params-list", "listed-params", "listed-params-misquoted",
        "no-params-beside-a-usage", "empty-params-beside-a-usage"])
def test_a_contradicted_return_s_parameters_are_the_ones_its_form_claims(tmp_path, form, documented_sig, severity):
    """#1025: against `def g(a: int) -> bytes:`, whose body returns a `str`, a form with no `params` (absent or null)
    and no usage form claims nothing about parameters, so its tagged mismatch is Info however the judge writes it,
    the source's parameters copied or not. A blank `params` (`""` or `[]`) claims the export takes none, so it is
    Critical however the judge writes it, `()` quoted in the warning, where a `documented_sig` that copied `(a: int)`
    was Info. A form that lists parameters, or gives a usage form beside no or a blank `params`, keeps the check of
    the parameters `documented_sig` writes."""
    (tmp_path / "g.py").write_bytes(("\n".join(G_LINES) + "\n").encode("utf-8"))
    record = {"name": "g", "kind": "function", "file": "g.py", "line": 1, "signatureLine": G_LINES[0],
              "origin": "extraction"}
    mismatch = {"name": "g", "line": 1, "source_sig": "(a: int) -> bytes", "documented_sig": documented_sig,
                "issue": "the annotation says `bytes`; the body returns a `str`",
                "difference": "annotation-contradicted", "evidence_line": 3}
    out = mod.score([{"name": "g", "kind": "function", **form}], ["g"], [record],
                    [{"file": "g.py", "signature_mismatches": [mismatch]}], source_root=str(tmp_path))
    assert [m["severity"] for m in out["mismatches"]] == [severity], out["warnings"]
    found = [w for w in out["warnings"] if "annotation-contradicted" in w]
    if severity == "Info":
        assert found == [], found
    else:
        assert found == ["g.py:1: the mismatch for `g` is tagged annotation-contradicted, but its parameters differ: "
                         "documented `()`, source `(a: int)`: the required source parameter `a` is left out: graded "
                         "as an untagged mismatch (Critical)"]


@pytest.mark.parametrize("order", [(0, 1), (1, 0)], ids=["no-params-first", "empty-params-first"])
def test_a_blank_and_a_missing_params_are_one_form_graded_alike_in_either_order(tmp_path, order):
    """#1025: a skill writes `g() -> str` in one place (`params: ""`) and only its return in another (no `params`).
    The two say the same thing as _form_key reads them, so they are one form, and the one that stood was the first:
    with the return-only entry first, the tagged mismatch `() -> str` against `def g(a: int)` was Info and the
    skill's claim that `g` takes no argument was never compared. The blank one, the stronger claim, now stands in
    either order, so the mismatch is Critical whichever entry the inventory gives first."""
    (tmp_path / "g.py").write_bytes(("\n".join(G_LINES) + "\n").encode("utf-8"))
    entries = [{"name": "g", "kind": "function", "return_type": "str"},
               {"name": "g", "kind": "function", "params": "", "return_type": "str"}]
    inventory = [entries[i] for i in order]
    assert mod.documented_forms(inventory) == {"g": [{"params": "", "return_type": "str"}]}
    record = {"name": "g", "kind": "function", "file": "g.py", "line": 1, "signatureLine": G_LINES[0],
              "origin": "extraction"}
    mismatch = {"name": "g", "line": 1, "source_sig": "(a: int) -> bytes", "documented_sig": "() -> str",
                "issue": "the annotation says `bytes`; the body returns a `str`",
                "difference": "annotation-contradicted", "evidence_line": 3}
    out = mod.score(inventory, ["g"], [record], [{"file": "g.py", "signature_mismatches": [mismatch]}],
                    source_root=str(tmp_path))
    assert [m["severity"] for m in out["mismatches"]] == ["Critical"], out["warnings"]
    assert (out["matchingSignatures"], out["signatureAccuracy"]) == (0, 0.0)


@pytest.mark.parametrize("order", [(0, 1), (1, 0)], ids=["no-params-first", "empty-params-first"])
@pytest.mark.parametrize("labels", [(None, "partial"), ("partial", None)],
                         ids=["a-partial-blank-params", "a-partial-return-only-form"])
def test_a_blank_params_stands_for_both_entries_whatever_their_labels(order, labels):
    """Coherence review of #1025: the blank `params` stood only when both entries gave the same label. A full
    return-only `{return_type: R}` beside a partial `{params: "", return_type: R}` kept the return-only form, in
    either order, so the plan never offered `()` and the skill's claim that `g` takes no argument was never
    compared, though a partial label softens only an `omitted-optional` difference. The blank one now stands for
    both whatever either's label, keeping its own label, while of two that differ only by the label the full one
    still stands."""
    entries = [{"name": "g", "kind": "function", "return_type": "str"},
               {"name": "g", "kind": "function", "params": "", "return_type": "str"}]
    for entry, label in zip(entries, labels):
        if label:
            entry["signature_form"] = label
    blank = {key: value for key, value in entries[1].items() if key not in ("name", "kind")}
    assert mod.documented_forms([entries[i] for i in order]) == {"g": [blank]}
    full = [{"name": "g", "kind": "function", "params": "", "return_type": "str"}, entries[1]]
    assert mod.documented_forms([full[i] for i in order]) == {"g": [{"params": "", "return_type": "str"}]}
    # A blank `params` is an empty list of bare names: an optional parameter it leaves out is no difference.
    assert mod._parameter_difference("()", "(host='localhost', port=5432)", ".py") is None
    assert mod._parameter_difference("()", "(a: int)", ".py") == "the required source parameter `a` is left out"


def test_score_grades_by_the_forms_the_plan_offered(tmp_path):
    """With --plan, `score` grades by the forms the plan offered the judge, and warns when the inventory it is given
    holds others: here the plan offered the partial typed list as form 1, the inventory no longer does."""
    planned = _write(tmp_path / "planned.json", {"exports": [BRIEF, {**DETAILED, "signature_form": "partial"}],
                                                  "cross_check_mismatches": []})
    surface = _write(tmp_path / "surface.json", CANVAS_SURFACE)
    plan = tmp_path / "signature-plan.json"
    assert _run("plan", "--inventory", planned, "--surface", surface, "--output", str(plan)).returncode == 0
    inventory = _write(tmp_path / "inventory.json", {"exports": [BRIEF], "cross_check_mismatches": []})
    results = _write(tmp_path / "s.txt", json.dumps({"file": "code/blocks/Canvas.tsx",
                                                     "signature_mismatches": [OMITS_CLASSNAME]}))
    out = json.loads(_run("score", "--inventory", inventory, "--surface", surface, "--plan", str(plan),
                          "--results", results).stdout)
    assert [m["severity"] for m in out["mismatches"]] == ["Info"]
    assert "`Canvas`: the plan offered 2 documented form(s), not the 1 the inventory gives: graded against the " \
           "plan's" in out["warnings"]
    assert mod.load_plan_forms(str(plan)) == {"Canvas": [{"params": "{ of }"},
                                                         {"params": DETAILED["params"], "signature_form": "partial"}]}
    # the plan of the inventory it is given: no warning
    assert _run("plan", "--inventory", inventory, "--surface", surface, "--output", str(plan)).returncode == 0
    out = json.loads(_run("score", "--inventory", inventory, "--surface", surface, "--plan", str(plan),
                          "--results", results).stdout)
    assert not any("the plan offered" in w for w in out["warnings"]), out["warnings"]


AVATAR_CONSTANT = {"name": "Avatar", "kind": "constant", "description": "A forwardRef component.",
                   "usage_signature": "React.forwardRef<HTMLSpanElement, AvatarProps>((props, ref) => ...)"}
TABS_ALIAS = {"name": "Tabs", "kind": "constant", "usage_signature": '<Tabs defaultValue="account" />',
              "description": "const Tabs = TabsPrimitive.Root"}
BADGE_VARIANTS = {"name": "badgeVariants", "kind": "constant", "description": "The badge's cva classes."}


def test_a_component_constant_with_a_usage_signature_is_compared(tmp_path):
    """#837 (uitripled): the inventory contract records a `const` holding a component (a `forwardRef` call, an alias
    of another component) as a `constant` with the form the skill writes as `usage_signature`, and a data constant
    with none: the components are planned and scored, the data constant is not, so a mismatch reported for it is a
    warning and no gap."""
    inventory = _write(tmp_path / "inventory.json", {"exports": [AVATAR_CONSTANT, TABS_ALIAS, BADGE_VARIANTS],
                                                     "cross_check_mismatches": []})
    surface = _write(tmp_path / "surface.json", {"exports": [
        {"name": "Avatar", "kind": "constant", "file": "src/avatar.tsx", "line": 8,
         "signatureLine": "const Avatar = React.forwardRef<HTMLSpanElement, AvatarProps>(", "origin": "extraction"},
        {"name": "badgeVariants", "kind": "constant", "file": "src/badge.tsx", "line": 3,
         "signatureLine": "const badgeVariants = cva(", "origin": "extraction"},
        {"name": "Tabs", "kind": "constant", "file": "src/tabs.tsx", "line": 5,
         "signatureLine": "const Tabs = TabsPrimitive.Root", "origin": "extraction"},
    ], "sets": {"all": ["Avatar", "Tabs", "badgeVariants"]}})
    plan = json.loads(_run("plan", "--inventory", inventory, "--surface", surface).stdout)
    assert plan["compared"] == 2
    assert [(c["name"], c["documented"]) for g in plan["files"] for c in g["checks"]] == [
        ("Avatar", {"usage_signature": AVATAR_CONSTANT["usage_signature"]}),
        ("Tabs", {"usage_signature": TABS_ALIAS["usage_signature"]})]
    results = _write(tmp_path / "s.txt", json.dumps([
        {"file": "src/avatar.tsx", "signature_mismatches": [
            {"name": "Avatar", "line": 8, "source_sig": "(props: AvatarProps & { size: Size })",
             "documented_sig": AVATAR_CONSTANT["usage_signature"], "issue": "leaves out the required prop 'size'"}]},
        {"file": "src/badge.tsx", "signature_mismatches": [
            {"name": "badgeVariants", "line": 3, "source_sig": "cva(...)", "documented_sig": "badgeVariants",
             "issue": "a data constant"}]},
    ]))
    out = json.loads(_run("score", "--inventory", inventory, "--surface", surface, "--results", results).stdout)
    assert out["comparedNames"] == ["Avatar", "Tabs"]
    assert [(g["export"], g["severity"]) for g in out["gapRecords"]] == [("Avatar", "Critical")]
    assert any("`badgeVariants`, which is no documented signature" in w for w in out["warnings"])


def test_a_function_valued_constant_with_params_and_a_return_type_is_compared(tmp_path):
    """#970 (oms-storybook): the inventory contract records a `const` whose value is a function as a `constant`
    carrying the function form the skill writes for it as `params` and `return_type`, wherever the skill writes it
    (a description cell included), with `at` its place. This script and validate-inventory.py already compare such a
    form, whatever its kind, so the fix is the contract's wording alone; this pins that no script change was needed:
    `withActions` is planned with both fields and is a form whose place the validator checks, and a data constant
    beside it is not planned."""
    with_actions = {"name": "withActions", "kind": "constant", "params": "storyFn: PartialStoryFn<T>",
                    "return_type": "T['storyResult']", "at": "SKILL.md:5",
                    "description": "Wraps a story so the actions its args fire are logged."}
    version = {"name": "VERSION", "kind": "constant", "description": "The package version."}
    inventory = _write(tmp_path / "inventory.json", {"exports": [with_actions, version], "cross_check_mismatches": []})
    surface = _write(tmp_path / "surface.json", {"exports": [
        {"name": "VERSION", "kind": "constant", "file": "src/index.ts", "line": 2,
         "signatureLine": 'export const VERSION = "1.0";', "origin": "extraction"},
        {"name": "withActions", "kind": "constant", "file": "src/decorator.ts", "line": 4,
         "signatureLine": "export const withActions: <T extends Renderer>(storyFn: PartialStoryFn<T>) => "
                          "T['storyResult'] = (storyFn) => {", "origin": "extraction"},
    ], "sets": {"all": ["VERSION", "withActions"]}})
    plan = json.loads(_run("plan", "--inventory", inventory, "--surface", surface).stdout)
    assert plan["compared"] == 1
    assert [(c["name"], c["documented"]) for g in plan["files"] for c in g["checks"]] == [
        ("withActions", {"params": "storyFn: PartialStoryFn<T>", "return_type": "T['storyResult']"})]
    assert mod._inventory().compared_form(with_actions)
    assert not mod._inventory().compared_form(version)
    assert not mod._has_signature(version)


def test_a_function_valued_constant_that_takes_no_arguments_is_planned_and_bound(tmp_path):
    """#970, amended in review: a function-valued `const` that takes no arguments records `params: []`, never `""`.
    An empty `params` string is the form of one that takes none only for a function or method (SIGNATURE_KINDS):
    on a `constant` it is no form `at` binds, so its form would be compared unbound, or not at all without a
    `return_type`. `[]` is planned with its `return_type` and bound to the declaration its row cites."""
    get_theme = {"name": "getTheme", "kind": "constant", "params": [], "return_type": "Theme", "at": "SKILL.md:5",
                 "description": "Returns the current theme."}
    _write(tmp_path / "skill" / "SKILL.md", "# Demo\n\n| Export | Kind | Description |\n|---|---|---|\n"
                                            "| `getTheme` | const | `() => Theme`, the current theme "
                                            "[AST:src/theme.ts:L4] |\n")
    inventory = _write(tmp_path / "inventory.json", {"exports": [get_theme], "cross_check_mismatches": []})
    declaration = "export const getTheme: () => Theme = () => current;"
    surface = _write(tmp_path / "surface.json", {"exports": [
        {"name": "getTheme", "kind": "constant", "file": "src/theme.ts", "line": 4, "signatureLine": declaration,
         "origin": "extraction"}], "sets": {"all": ["getTheme"]}})
    proc = _run("plan", "--inventory", inventory, "--surface", surface, "--skill-dir", str(tmp_path / "skill"))
    assert proc.returncode == 0, proc.stderr
    plan = json.loads(proc.stdout)
    assert plan["compared"] == 1
    [check] = [c for g in plan["files"] for c in g["checks"]]
    assert check["documented"] == {"params": [], "return_type": "Theme"}
    assert check["bound"] == [{"form": 0, "file": "src/theme.ts", "line": 4, "signatureLine": declaration}]
    assert mod._inventory().compared_form(get_theme)
    # the empty string a function takes for none is no bound form on a constant
    assert not mod._inventory().compared_form({**get_theme, "params": ""})
    assert not mod._has_signature({k: v for k, v in get_theme.items() if k != "return_type"} | {"params": ""})


@pytest.mark.parametrize("payload, needle", [
    ("not json", "not valid JSON"),
    ({"signature_mismatches": []}, "`file` must be a non-empty string"),
    ({"file": "a.ts"}, "`signature_mismatches` must be present"),
    ({"file": "a.ts", "signature_mismatches": [{"name": "x"}]}, "missing field(s)"),
    ({"file": "a.ts", "signature_mismatches": [{**MISMATCH, "line": "1"}]}, "`line` must be a line number"),
    ({"file": "a.ts", "exports_found": "x", "signature_mismatches": []}, "`exports_found` must be a list"),
    # #793: a difference outside the enum is refused, the field named
    ({"file": "a.ts", "signature_mismatches": [{**MISMATCH, "difference": "bogus"}]},
     'signature_mismatches[0]: `difference` must be one of parameter-name, omitted-optional, annotation-contradicted '
     'when present, not "bogus"'),
    # #835: an annotation-contradicted mismatch names the body line that returns the documented type, and only it
    ({"file": "a.ts", "signature_mismatches": [{**MISMATCH, "difference": "annotation-contradicted"}]},
     "signature_mismatches[0]: `evidence_line` must be a line number (an integer from 1) with `difference` "
     "annotation-contradicted, not null"),
    ({"file": "a.ts", "signature_mismatches": [{**MISMATCH, "difference": "annotation-contradicted",
                                                "evidence_line": "19"}]},
     '`evidence_line` must be a line number (an integer from 1) with `difference` annotation-contradicted, not "19"'),
    ({"file": "a.ts", "signature_mismatches": [{**MISMATCH, "difference": "annotation-contradicted",
                                                "evidence_line": 0}]},
     "`evidence_line` must be a line number (an integer from 1) with `difference` annotation-contradicted, not 0"),
    ({"file": "a.ts", "signature_mismatches": [{**MISMATCH, "difference": "annotation-contradicted",
                                                "evidence_line": True}]},
     "`evidence_line` must be a line number (an integer from 1) with `difference` annotation-contradicted, not true"),
    ({"file": "a.ts", "signature_mismatches": [{**MISMATCH, "difference": "omitted-optional", "evidence_line": 19}]},
     'signature_mismatches[0]: `evidence_line` is given only with `difference` annotation-contradicted, '
     'not "omitted-optional"'),
    ({"file": "a.ts", "signature_mismatches": [{**MISMATCH, "evidence_line": 19}]},
     "`evidence_line` is given only with `difference` annotation-contradicted, not null"),
    # #781: a mismatch's candidate `file`, when given, is a path
    ({"file": "a.ts", "signature_mismatches": [{**MISMATCH, "file": ""}]},
     'signature_mismatches[0]: `file` must be a non-empty string when present, not ""'),
    ({"file": "a.ts", "signature_mismatches": [{**MISMATCH, "file": 3}]},
     "signature_mismatches[0]: `file` must be a non-empty string when present, not 3"),
    # #826: a mismatch's `form`, when given, is the index of the documented form it was graded against
    ({"file": "a.ts", "signature_mismatches": [{**MISMATCH, "form": "1"}]},
     'signature_mismatches[0]: `form` must be an index (an integer from 0) when present, not "1"'),
    ({"file": "a.ts", "signature_mismatches": [{**MISMATCH, "form": -1}]},
     "signature_mismatches[0]: `form` must be an index (an integer from 0) when present, not -1"),
    ({"file": "a.ts", "signature_mismatches": [{**MISMATCH, "form": True}]},
     "signature_mismatches[0]: `form` must be an index (an integer from 0) when present, not true"),
], ids=["not-json", "no-file", "no-mismatches", "missing-fields", "line-not-int", "exports-not-list",
        "bad-difference", "contradicted-without-evidence-line", "evidence-line-not-int", "evidence-line-zero",
        "evidence-line-bool", "evidence-line-on-another-tag", "evidence-line-untagged", "empty-mismatch-file",
        "mismatch-file-not-a-string", "form-not-int", "form-negative", "form-bool"])
def test_a_result_that_breaks_the_schema_exits_2(tmp_path, payload, needle):
    inventory, surface = _files(tmp_path)
    bad = _write(tmp_path / "bad.txt", payload)
    stale = tmp_path / "signatures.json"
    stale.write_bytes(b"{}")
    proc = _run("score", "--inventory", inventory, "--surface", surface, "--results", bad, "--output", str(stale))
    assert proc.returncode == 2
    out = json.loads(proc.stdout)
    assert out["valid"] is False and any(needle in v for v in out["violations"]), out["violations"]
    assert not stale.exists(), "a refused run leaves no score file for step 5 to read"


# A reading the signature rules leave open (#1021), as a judge records it.
JUDGED = {"export": "helper", "at": "src/helper.ts:1",
          "rule": "A list of bare names need not write an optional parameter",
          "reading": "`y?` is optional, so leaving it out is `omitted-optional`",
          "other_gap": "a Critical `signature-mismatch`"}


@pytest.mark.parametrize("undecided, needle, kept", [
    ("helper", '`undecided` must be a list when present (may be empty), not "helper"; the list is dropped', []),
    ([3, JUDGED], "undecided[0] is not an object; the item is dropped", [JUDGED]),
    ([{**JUDGED, "reading": ""}], "undecided[0]: `reading` must be a non-empty string; the item is dropped", []),
    ([{k: v for k, v in JUDGED.items() if k != "rule"}],
     "undecided[0]: `rule` must be a non-empty string; the item is dropped", []),
    ([{**JUDGED, "at": 1}], "undecided[0]: `at` must be a non-empty string when present, not 1; the item is dropped",
     []),
], ids=["string", "item-not-an-object", "blank-reading", "no-rule", "at-not-a-string"])
def test_a_judge_s_malformed_undecided_item_is_dropped_with_a_warning(tmp_path, undecided, needle, kept):
    """#1021: a judge's `undecided` is checked as the inventory's is (validate-inventory.py's drop_undecided): a
    malformed item is dropped and named in `warnings`, the well-formed ones kept, and the scores are those of the
    same result without the list. It grades nothing, so it never sends the judge back or halts the run."""
    inventory, surface = _files(tmp_path)
    bad = _write(tmp_path / "bad.txt", {"file": "src/helper.ts", "signature_mismatches": [], "undecided": undecided})
    proc = _run("score", "--inventory", inventory, "--surface", surface, "--results", bad)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads(proc.stdout)
    assert f"the result for `src/helper.ts`: {needle}" in out["warnings"], out["warnings"]
    assert out["undecided"] == kept
    plain = _write(tmp_path / "plain.txt", {"file": "src/helper.ts", "signature_mismatches": []})
    without = json.loads(_run("score", "--inventory", inventory, "--surface", surface, "--results", plain).stdout)
    assert out["signatureAccuracy"] == without["signatureAccuracy"]


def test_score_carries_each_judge_s_undecided_reading(tmp_path):
    """#1021: each reading the signature rules leave open that a judge's result rests on reaches signatures.json's
    `undecided`, once each, in result order, for render's Borderline Calls. It grades nothing: the scores are those
    of the same results without it."""
    inventory, surface = _files(tmp_path)
    other = {**JUDGED, "export": "fetchData", "at": None}
    mismatch = {**MISMATCH, "difference": "omitted-optional"}
    first = _write(tmp_path / "signatures-1.txt",
                   {"file": "src/helper.ts", "signature_mismatches": [mismatch], "undecided": [JUDGED]})
    second = _write(tmp_path / "signatures-2.txt",
                    {"file": "src/index.ts", "signature_mismatches": [], "undecided": [other, JUDGED]})
    out_path = tmp_path / "signatures.json"
    proc = _run("score", "--inventory", inventory, "--surface", surface, "--results", first, "--results", second,
                "--output", str(out_path))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads(out_path.read_text(encoding="utf-8"))
    assert out["undecided"] == [JUDGED, other]
    bare = [_write(tmp_path / "bare-1.txt", {"file": "src/helper.ts", "signature_mismatches": [mismatch]}),
            _write(tmp_path / "bare-2.txt", {"file": "src/index.ts", "signature_mismatches": []})]
    without = json.loads(_run("score", "--inventory", inventory, "--surface", surface, "--results", bare[0],
                              "--results", bare[1]).stdout)
    assert without["undecided"] == []
    assert {k: v for k, v in without.items() if k != "undecided"} == {k: v for k, v in out.items() if k != "undecided"}


def test_an_unreadable_input_exits_1(tmp_path):
    _, surface = _files(tmp_path)
    proc = _run("score", "--inventory", str(tmp_path / "absent.json"), "--surface", surface)
    assert proc.returncode == 1 and "cannot read --inventory" in proc.stderr


def test_a_surface_without_the_set_exits_1(tmp_path):
    inventory, surface = _files(tmp_path)
    proc = _run("score", "--inventory", inventory, "--surface", surface, "--surface-set", "subpaths")
    assert proc.returncode == 1 and "no name set `subpaths`" in proc.stderr


# --------------------------------------------------------------------------
# a method's form, checked at its owner (#1088)
# --------------------------------------------------------------------------

# oms-storybook-react-vite references/story-types.md: `ReactMeta.story`'s three overloads, each a `method` entry of
# its owner `ReactMeta`, beside a function of the same bare name the skill documents too.
PREVIEW = "src/preview.tsx"
REACT_META = {"name": "ReactMeta", "kind": "interface", "file": PREVIEW, "line": 10,
              "signatureLine": "export interface ReactMeta<T, MetaInput> extends Meta<T, MetaInput> {",
              "origin": "extraction"}
STORY_RECORD = {"name": "story", "kind": "function", "file": "src/story.ts", "line": 3,
                "signatureLine": "export function story(x: number): void {", "origin": "extraction"}
STORY_FUNCTION = {"name": "story", "kind": "function", "params": "x: number", "description": "A story."}
STORY_FORMS = ["story: StoryAnnotations<T, T['args']>", "story: () => ReactTypes['storyResult']",
               "story: StoryAnnotations<T, T['args']> & { render: () => ReactTypes['storyResult'] }"]
STORY_METHODS = [{"name": "story", "kind": "method", "owner": "ReactMeta", "params": params,
                  "return_type": "ReactStory<T>", "description": "A story of the meta."} for params in STORY_FORMS]
STORY_MISMATCH = {"name": "ReactMeta.story", "line": 42, "documented_sig": f"({STORY_FORMS[0]}) -> ReactStory<T>",
                  "source_sig": "story<TInput extends StoryAnnotations<T, T['args']>>(story?: TInput): ReactStory<T>",
                  "issue": "the source's `story` parameter is optional"}


def _method_plan(inventory: list[dict], exports: list[dict], names: list[str] | None = None) -> dict:
    return mod.plan(inventory, sorted({e["name"] for e in exports}) if names is None else names, exports)


def _checks(plan: dict) -> dict[str, tuple[str, dict]]:
    return {c["name"]: (group["file"], c) for group in plan["files"] for c in group["checks"]}


def test_a_method_that_gives_an_owner_is_checked_at_its_owner(tmp_path):
    """#1088: plan skipped every `method` entry, so a strict oms-storybook-react-vite run scored Signature Accuracy
    170/170 without comparing one of its 23 method forms. A method that gives an `owner` is checked as
    `{owner}.{name}`, its bare name as `member`, at its owner's surface record, and plan counts it; the fallback
    scan's map leaves it out, since that scan's judges compare the names a file exports."""
    plan = _method_plan(STORY_METHODS[:1], [REACT_META])
    assert plan["compared"] == 1
    assert plan["files"] == [{"file": PREVIEW, "checks": [{
        "name": "ReactMeta.story", "member": "story", "line": 10, "signatureLine": REACT_META["signatureLine"],
        "documented": {"params": STORY_FORMS[0], "return_type": "ReactStory<T>"}}]}]
    assert list(plan["files"][0]["checks"][0])[:2] == ["name", "member"]
    assert plan["documentedSignatures"] == {} and plan["documentedAlternatives"] == {}


def test_a_method_never_merges_with_a_function_of_its_bare_name():
    """#1088: the method is keyed by its owner, so a function `story` keeps its own check at its own record, and
    neither's form is offered to the other."""
    plan = _method_plan([STORY_FUNCTION, *STORY_METHODS[:1]], [REACT_META, STORY_RECORD])
    checks = _checks(plan)
    assert plan["compared"] == 2 and set(checks) == {"story", "ReactMeta.story"}
    assert checks["story"] == ("src/story.ts", {"name": "story", "line": 3, "signatureLine": STORY_RECORD["signatureLine"],
                                                "documented": {"params": "x: number"}})
    assert checks["ReactMeta.story"][0] == PREVIEW and "alternatives" not in checks["ReactMeta.story"][1]
    assert set(plan["documentedSignatures"]) == {"story"}
    assert plan["documentedSignatures"]["story"] == {"params": "x: number"}


def test_a_method_s_overloads_are_one_check_with_alternatives():
    """#1088: the three `ReactMeta.story` entries are three forms of one key: one check, the first `documented`
    and the other two `alternatives`, ranked as any name's are."""
    plan = _method_plan(STORY_METHODS, [REACT_META])
    [(file, check)] = _checks(plan).values()
    assert file == PREVIEW and check["name"] == "ReactMeta.story"
    assert check["documented"]["params"] == STORY_FORMS[0]
    assert [f["params"] for f in check["alternatives"]] == STORY_FORMS[1:]


@pytest.mark.parametrize("exports, names", [
    ([STORY_RECORD], None),
    ([STORY_RECORD], ["ReactMeta", "story"]),
    ([{**REACT_META, "name": "Meta"}, STORY_RECORD], None),
], ids=["owner-off-the-surface", "owner-in-all-with-no-record", "another-owner"])
def test_a_method_whose_owner_has_no_surface_record_is_not_checked(exports, names):
    """#1088: a method is checked only where its owner's own check would be, at its owner's surface record: with
    none (the owner outside the universe, or a name in `all` with no record), no check and no count, as before."""
    plan = _method_plan([STORY_FUNCTION, *STORY_METHODS], exports, names)
    assert set(_checks(plan)) == {"story"} and plan["compared"] == 1


def test_a_method_with_no_owner_is_never_compared(tmp_path):
    """#1088: a `method` with no `owner` (or a blank one) has no key, so it is neither checked, counted, nor a form
    of a function of its bare name; the validator asks it for no `at`."""
    bare = [{**STORY_METHODS[0], "owner": owner} for owner in (None, "", ["ReactMeta"])]
    bare.append({k: v for k, v in STORY_METHODS[0].items() if k != "owner"})
    plan = _method_plan([STORY_FUNCTION, *bare], [REACT_META, STORY_RECORD])
    assert [(c["name"], c["documented"]) for _, c in _checks(plan).values()] == [("story", {"params": "x: number"})]
    assert mod.method_keys(bare) == {}
    assert not any(mod._inventory().compared_form(e) for e in bare)


def _method_run(tmp_path: Path, inventory: list[dict], exports: list[dict], results: list[dict],
                plan: str | None = "surface", tree: dict[str, str] | None = None) -> dict:
    """plan (with the surface, without it for "fallback", none for None), then score over `results`, by the CLI: the
    result objects of the plan's one batch (none for the fallback scan's plan), saved as one array (#1188)."""
    inv = _write(tmp_path / "inventory.json", {"exports": inventory, "cross_check_mismatches": []})
    surface = _write(tmp_path / "surface.json", {
        "exports": exports, "sets": {"all": sorted({e["name"] for e in exports})}})
    args = []
    if plan is not None:
        output = tmp_path / "signature-plan.json"
        skill = ["--skill-dir", str(tmp_path / "skill")] if tree is not None else []
        for rel, text in (tree or {}).items():
            _write(tmp_path / "skill" / rel, text)
        proc = _run("plan", "--inventory", inv, *(["--surface", surface] if plan == "surface" else []), *skill,
                    "--output", str(output))
        assert proc.returncode == 0, proc.stderr
        assert len(json.loads(output.read_text(encoding="utf-8"))["batches"]) == (plan == "surface")
        args = ["--plan", str(output)]
    file = _write(tmp_path / "signatures-1.txt", list(results))
    gaps = tmp_path / "signature-gaps.json"
    proc = _run("score", "--inventory", inv, "--surface", surface, *args, "--results", file,
                "--gaps-output", str(gaps))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return {**json.loads(proc.stdout), "gaps": json.loads(gaps.read_text(encoding="utf-8"))}


def test_a_wrong_method_form_lowers_signature_accuracy(tmp_path):
    """#1088, the acceptance run: a function `story` and `ReactMeta.story`'s three overloads, `ReactMeta` and
    `story` on the surface. The judge of `src/preview.tsx` reports the first overload's mismatch under the check's
    name, at the member's line: `ReactMeta.story` is compared beside `story`, its Critical mismatch lowers Signature
    Accuracy to 50, and its gap names its form, at the owner's file and the member's line."""
    out = _method_run(tmp_path, [STORY_FUNCTION, *STORY_METHODS], [REACT_META, STORY_RECORD], [
        {"file": PREVIEW, "signature_mismatches": [STORY_MISMATCH]},
        {"file": "src/story.ts", "signature_mismatches": []}])
    assert out["comparedNames"] == ["ReactMeta.story", "story"]
    assert (out["signatureAccuracy"], out["matchingSignatures"], out["totalDocumented"]) == (50.0, 1, 2)
    [gap] = out["gaps"]
    assert (gap["title"], gap["source"], gap["severity"], gap["export"]) == (
        "Signature mismatch: ReactMeta.story (form 1 of 3)", f"{PREVIEW}:42", "Critical", "ReactMeta.story")
    assert not any("ReactMeta.story" in w for w in out["warnings"]), out["warnings"]


@pytest.mark.parametrize("plan, exports, compared", [
    ("surface", [REACT_META], ["ReactMeta.story"]),
    (None, [REACT_META], ["ReactMeta.story"]),
    ("fallback", [REACT_META], []),
    (None, [{**REACT_META, "name": "Meta"}], []),
], ids=["with-the-plan", "without-a-plan", "the-fallback-scan-s-plan", "without-a-plan-or-the-owner"])
def test_a_method_is_counted_only_where_the_plan_checks_it(tmp_path, plan, exports, compared):
    """#1088: with --plan, a method key counts only when the plan holds its check, so the fallback scan's plan (no
    surface, no checks), whose judges never see a method, never counts one as matching unjudged. Without a plan it
    counts by plan's rule: its owner has a surface record."""
    out = _method_run(tmp_path, STORY_METHODS, exports, [{"file": PREVIEW, "signature_mismatches": [STORY_MISMATCH]}],
                      plan)
    assert out["comparedNames"] == compared
    if compared:
        assert [(g["title"], g["source"]) for g in out["gaps"]] == [
            ("Signature mismatch: ReactMeta.story (form 1 of 3)", f"{PREVIEW}:42")]
        assert out["signatureAccuracy"] == 0.0
    else:
        assert out["gaps"] == [] and out["signatureAccuracy"] == 100.0
        assert any("`ReactMeta.story`, which is no documented signature on the source surface" in w
                   for w in out["warnings"]), out["warnings"]


# `ReactMeta` declared in two files; SKILL.md's line 3 writes the first overload and cites a line of the member, in
# the span of PREVIEW's declaration.
VUE_META = {**REACT_META, "file": "src/vue.tsx", "line": 5, "signatureLine": "export interface ReactMeta {"}
MEMBER_SKILL = f"# Demo\n\n`meta.story({STORY_FORMS[0]})` [AST:{PREVIEW}:L42]\n"


@pytest.mark.parametrize("named", [PREVIEW, "src/vue.tsx"], ids=["the-bound-file", "another-file"])
def test_a_bound_method_form_is_taken_at_the_member_s_line(tmp_path, named):
    """#1088: a method's form is bound among its owner's declarations, by the citations of its place that name the
    member: SKILL.md cites line 42, in the span of PREVIEW's `ReactMeta`, so the form is bound to that declaration.
    The judge reports it at the member's line, 42, and score takes it at the bound file and that line, never the
    owner's line 10. A judge that names another file is listed in `warnings`, as any bound form's is, and (#1088
    review) its mismatch is taken at that file and line, the member's as the judge read it, never at the bound file
    with a line of another file."""
    inventory = [{**STORY_METHODS[0], "at": "SKILL.md:3"}]
    plan = _plan_in(tmp_path / "plan", {"SKILL.md": MEMBER_SKILL}, inventory, [REACT_META, VUE_META],
                    names=["ReactMeta"])
    [(file, check)] = _checks(plan).values()
    assert (file, check["member"]) == (PREVIEW, "story")
    assert check["bound"] == [{"form": 0, "file": PREVIEW, "line": 10, "signatureLine": REACT_META["signatureLine"]}]
    assert [c["file"] for c in check["candidates"]] == [PREVIEW, "src/vue.tsx"]
    out = _method_run(tmp_path, inventory, [REACT_META, VUE_META],
                      [{"file": PREVIEW, "signature_mismatches": [{**STORY_MISMATCH, "file": named}]}],
                      tree={"SKILL.md": MEMBER_SKILL})
    assert [(m["file"], m["line"]) for m in out["mismatches"]] == [(named, 42)]
    assert [g["source"] for g in out["gaps"]] == [f"{named}:42"]
    held = [w for w in out["warnings"] if "ReactMeta.story" in w]
    if named == PREVIEW:
        assert held == []
    else:
        assert held == [f"{PREVIEW}:42: a signature mismatch for `ReactMeta.story` names `src/vue.tsx`, but its form 0 "
                        f"is bound to its owner's declaration in {PREVIEW}: recorded at src/vue.tsx:42"]


# `Client` declared in pkg/client.py and pkg/aio.py, each over `BaseClient`, which pkg/client.py declares first, its
# member `send` at line 2.
BASE_CLIENT = {"name": "BaseClient", "kind": "class", "file": "pkg/client.py", "line": 1,
               "signatureLine": "class BaseClient:", "origin": "extraction"}
SYNC_CLIENT = {"name": "Client", "kind": "class", "file": "pkg/client.py", "line": 10,
               "signatureLine": "class Client(BaseClient):", "origin": "extraction"}
AIO_CLIENT = {**SYNC_CLIENT, "file": "pkg/aio.py", "line": 5}
SEND = {"name": "send", "kind": "method", "owner": "Client", "params": "msg: str", "description": "Sends.",
        "at": "SKILL.md:3"}


def test_a_bound_method_mismatch_read_at_another_owner_declaration_s_file_keeps_that_file(tmp_path):
    """#1088 review: SKILL.md binds `client.send` to pkg/aio.py's `Client`, and the judge reads the member its base
    declares at pkg/client.py:2, a file that holds the owner's other declaration. score took the bound file with the
    judge's line, `pkg/aio.py:2`, a line of another file, though the gap's Source is to be the member's file and
    line. It is taken at the judge's file and line, `pkg/client.py:2`, with the warning that the form is bound to
    the owner's declaration in pkg/aio.py."""
    skill = "# Demo\n\n`client.send(msg: str)` [SRC:pkg/aio.py:L5]\n"
    mismatch = {"name": "Client.send", "file": "pkg/client.py", "line": 2, "documented_sig": "send(msg: str)",
                "source_sig": "def send(self, msg: bytes) -> None", "issue": "msg is bytes in the source"}
    out = _method_run(tmp_path, [SEND], [BASE_CLIENT, SYNC_CLIENT, AIO_CLIENT],
                      [{"file": "pkg/aio.py", "signature_mismatches": [mismatch]}], tree={"SKILL.md": skill})
    assert [(m["file"], m["line"], m["severity"]) for m in out["mismatches"]] == [("pkg/client.py", 2, "Critical")]
    [gap] = out["gaps"]
    assert (gap["title"], gap["source"]) == ("Signature mismatch: Client.send", "pkg/client.py:2")
    assert "the signature the source defines at `pkg/client.py:2`" in gap["remediation"]
    assert [w for w in out["warnings"] if "Client.send" in w] == [
        "pkg/aio.py:2: a signature mismatch for `Client.send` names `pkg/client.py`, but its form 0 is bound to its "
        "owner's declaration in pkg/aio.py: recorded at pkg/client.py:2"]


@pytest.mark.parametrize("cited", ["[AST:src/index.js:L1]", ""], ids=["bound-to-the-javascript-class", "unbound"])
def test_a_method_mismatch_at_its_class_s_declaration_file_raises_no_warning(tmp_path, cited):
    """L232: the form of `client.get` cites the JavaScript class, so it is bound to the class and to the one the
    declaration file beside it types (#1354), and the judge reports the member of src/index.d.ts. Up to 14.1.4 the
    gap stood there, as it should, beside a warning that the form is bound to its owner's declaration in
    src/index.js, though the plan had offered both. Another file of the owner is still named."""
    js = {"name": "Client", "kind": "class", "file": "src/index.js", "line": 1, "signatureLine": "class Client {"}
    typed, other = {**js, "file": "src/index.d.ts", "line": 2}, {**js, "file": "src/legacy.ts", "line": 4}
    form = {"name": "get", "kind": "method", "owner": "Client", "params": "url: string", "at": "SKILL.md:3"}
    mismatch = {"name": "Client.get", "line": 5, "source_sig": "get(url: number)", "documented_sig": "(url: string)",
                "issue": "the type of url"}
    for exports, file in (([js, typed], "src/index.d.ts"), ([js, typed, other], "src/legacy.ts")):
        out = _method_run(tmp_path, [form], exports, [
            {"file": f, "signature_mismatches": [{**mismatch, "file": file}] if f == exports[0]["file"] else []}
            for f in sorted({"src/index.js", "src/index.d.ts"})], tree={"SKILL.md": f"# D\n\n`client.get` {cited}\n"})
        assert [(g["severity"], g["source"]) for g in out["gaps"]] == [("Critical", f"{file}:5")]
        named = [w for w in out["warnings"] if "a signature mismatch for `Client.get`" in w]
        assert len(named) == (1 if file == "src/legacy.ts" and cited else 0), named


def test_a_method_mentioned_with_no_form_is_never_compared(tmp_path):
    """#1088: a `method` that gives an `owner` but no form (a mention) has no form of its key, so plan makes no check
    of it, even with its owner on the surface, and score counts nothing for it: no crash on a key with no form."""
    mention = {"name": "get", "kind": "method", "owner": "ReactMeta", "description": "Gets."}
    assert mod.method_keys([mention]) == {}
    plan = _method_plan([STORY_FUNCTION, mention], [REACT_META, STORY_RECORD])
    assert set(_checks(plan)) == {"story"} and plan["compared"] == 1
    out = _method_run(tmp_path, [STORY_FUNCTION, mention], [REACT_META, STORY_RECORD],
                      [{"file": "src/story.ts", "signature_mismatches": []}])
    assert out["comparedNames"] == ["story"] and out["signatureAccuracy"] == 100.0


def test_a_method_s_check_sits_at_the_owner_file_the_skill_cites(tmp_path):
    """#1088: a method's check is placed as its owner's would be (_check_at over the owner's records): with the owner
    declared in two files, a skill line that names the owner and cites one of them places the check there, with no
    candidates, so a form that matches only the other file's namesake is never counted as matching."""
    skill = f"# Demo\n\n## ReactMeta [AST:src/vue.tsx:L5]\n\n`meta.story({STORY_FORMS[0]})`\n"
    plan = _plan_in(tmp_path, {"SKILL.md": skill}, [{**STORY_METHODS[0], "at": "SKILL.md:5"}],
                    [REACT_META, VUE_META], names=["ReactMeta"])
    [(file, check)] = _checks(plan).values()
    assert (file, check["line"], check["member"]) == ("src/vue.tsx", 5, "story")
    assert "candidates" not in check


def test_a_method_form_binds_to_its_owner_s_other_declaration(tmp_path):
    """#1088: a method's forms are bound among its owner's declarations, its `otherDeclarations` included: an owner
    the surface records only at a re-export, with its declaration in another file, binds a form whose citation names
    a line of that declaration's span to it."""
    reexport = {**REACT_META, "file": "src/index.ts", "line": 3, "signatureLine": "export { ReactMeta } from './preview';"}
    plan = _plan_in(tmp_path, {"SKILL.md": MEMBER_SKILL}, [{**STORY_METHODS[0], "at": "SKILL.md:3"}], [reexport],
                    others=[REACT_META], names=["ReactMeta"])
    [(file, check)] = _checks(plan).values()
    assert (file, check["line"]) == ("src/index.ts", 3)
    assert check["bound"] == [{"form": 0, "file": PREVIEW, "line": 10, "signatureLine": REACT_META["signatureLine"]}]


@pytest.mark.parametrize("exports, bound", [
    ([REACT_META, VUE_META], []),
    ([REACT_META], [(0, PREVIEW, 10), (1, PREVIEW, 10)]),
], ids=["owner-declared-in-two-files", "owner-declared-once"])
def test_a_place_that_writes_two_of_a_method_s_forms_binds_none_of_them(tmp_path, exports, bound):
    """#1088: a place that writes two differing forms of `{owner}.{name}` is shared (_shared_places keys a method by
    its owner), so with the owner declared in two files its citation binds neither form, and the Vue form is never
    compared with the React declaration alone; with the owner declared once, the place still binds both."""
    row = f"| `meta.story({STORY_FORMS[0]})` / `meta.story({STORY_FORMS[1]})` [AST:{PREVIEW}:L42] |\n"
    inventory = [{**entry, "at": "SKILL.md:3"} for entry in STORY_METHODS[:2]]
    plan = _plan_in(tmp_path, {"SKILL.md": f"# Demo\n\n{row}"}, inventory, exports, names=["ReactMeta"])
    [(_, check)] = _checks(plan).values()
    assert [(b["form"], b["file"], b["line"]) for b in check.get("bound", [])] == bound


# cocoindex 1.4.0's two `FilePath` classes, each with a `resolve`: the surface records the exported one, and the base
# class it extends is an other declaration. The skill documents both, each in a block of its own.
LOCAL_PATH, BASE_PATH = "connectors/localfs/_common.py", "resources/file.py"
LOCAL_RECORD = {"name": "FilePath", "kind": "class", "file": LOCAL_PATH, "line": 12,
                "signatureLine": "class FilePath(file.FilePath[pathlib.Path]):", "origin": "extraction"}
BASE_DECLARATION = {"name": "FilePath", "kind": "class", "file": BASE_PATH, "line": 319,
                    "signatureLine": "class FilePath(Generic[ResolvedPathT]):"}
PATH_SKILL = {
    "references/files.md": f"# Files\n\n`FilePath` [AST:{LOCAL_PATH}:L12]\n\n```python\nclass FilePath:\n"
                           "    def resolve(self) -> pathlib.Path\n```\n\nThe base class is `file.FilePath`. It adds "
                           f"`path` and `name` [SRC:{BASE_PATH}:L330].\n",
    "references/resources.md": "# Resources\n\n```python\nclass FilePath(Generic[ResolvedPathT]):\n"
                               "    def resolve(self) -> ResolvedPathT: ...\n```\n"
                               f"[AST:{BASE_PATH}:L319] \u00b7 `path` [SRC:{BASE_PATH}:L367] \u00b7 `resolve` "
                               f"[SRC:{BASE_PATH}:L359]\n",
    "SKILL.md": "# Demo\n"}
RESOLVE = [{"name": "resolve", "kind": "method", "owner": "FilePath", "params": "", "return_type": returned,
            "description": "", "at": at} for returned, at in (("pathlib.Path", "references/files.md:7"),
                                                              ("ResolvedPathT", "references/resources.md:5"))]


def _compared(plan: dict, name: str) -> dict[int, list[tuple]]:
    """{form: the (file, line) of each declaration `name`'s check compares it with}."""
    [(file, check)] = [(g["file"], c) for g in plan["files"] for c in g["checks"] if c["name"] == name]
    items = {item["form"]: [item, *item.get("candidates", [])] for item in check.get("bound", [])}
    offered = check.get("candidates") or [{"file": file, "line": check["line"]}] * bool(file)
    return {form: list(dict.fromkeys((at["file"], at["line"]) for at in items.get(form, offered)))
            for form in range(1 + len(check.get("alternatives", [])))}


def _without_captions(monkeypatch) -> None:
    """plan as it compared a form before its captions were read."""
    monkeypatch.setattr(mod._inventory(), "form_captions", lambda *args: set())


def test_two_classes_of_one_name_each_keep_their_own_method(tmp_path, monkeypatch):
    """The strict test of oms-cocoindex 1.4.0 raised two false Criticals on `FilePath.resolve`, whose remediation would
    have swapped two right signatures: the prose after the first block, about the base class, bound its form there,
    and the second block's citation line, which writes `resolve`, was skipped, so that form was compared with the
    exported class. Each is now compared with the class its caption cites too."""
    def plan():
        return _plan_in(tmp_path, PATH_SKILL, RESOLVE, [LOCAL_RECORD], [BASE_DECLARATION], names=["FilePath"])
    local, base = (LOCAL_PATH, 12), (BASE_PATH, 319)
    [(file, check)] = _checks(plan()).values()
    assert (file, check["line"]) == local and "candidates" not in check
    here, there = ({"file": record["file"], "line": record["line"], "signatureLine": record["signatureLine"]}
                   for record in (LOCAL_RECORD, BASE_DECLARATION))
    assert check["bound"] == [{"form": 0, **there, "candidates": [there, {**here, "caption": True}]},
                              {"form": 1, **here, "candidates": [here, {**there, "caption": True}]}]
    _without_captions(monkeypatch)
    assert _compared(plan(), "FilePath.resolve") == {0: [base], 1: [local]}


def _py(*lines: str) -> str:
    return "```python\n" + "\n".join(lines) + "\n```"


A, B, MCP = "pkg/a.py", "pkg/b.py", "pkg/mcp.py"


def _form(text: str, needle: str, params: str, returned: str, owner: str | None = None, nth: int = 0) -> dict:
    """The entry of the form whose line is the `nth` one of `text` that holds `needle`."""
    line = [n for n, row in enumerate(text.split("\n"), 1) if needle in row][nth]
    return {"name": needle.split()[-1], "kind": "method" if owner else "function", "params": params,
            "return_type": returned, "description": "", "at": f"SKILL.md:{line}", **({"owner": owner} if owner else {})}


def _record(name: str, file: str, line: int, signature: str) -> dict:
    return {"name": name, "kind": "class" if signature.startswith("class") else "function", "file": file,
            "line": line, "signatureLine": signature, "origin": "extraction"}


PATHS = ([_record("FilePath", A, 12, "class FilePath:")], [_record("FilePath", B, 319, "class FilePath:")])
CONNECTS = ([_record("connect", A, 12, "def connect(host: str, port: int) -> Socket:"),
             _record("close", A, 40, "def close(sock: Socket) -> None:")],
            [_record("connect", B, 9, "def connect(url: str) -> Pool:")])
CONNS = ([_record("Conn", A, 12, "class Conn:"), _record("Conn", B, 319, "class Conn:")], [])
SEARCHES = ([_record("search", A, 12, "def search(q: str, limit: int) -> list:"),
             _record("search", B, 9, "def search(q: str) -> Hits:"),
             _record("build_server", MCP, 40, "def build_server() -> Server:")], [])
READ_BLOCK = _py("class FilePath:", "    def read(self) -> bytes")
LOCAL_RESOLVE = _py("class FilePath:", "    def resolve(self) -> pathlib.Path")
BASE_RESOLVE = _py("class FilePath:", "    def resolve(self) -> ResolvedPathT")
STAT_BLOCK = _py("class FilePath:", "    def stat(self) -> A")
CLOSE_BLOCK = _py("class Conn:", "    def close(self) -> None")
OPEN_BLOCK = _py("class Conn:", "    def open(self) -> None")
SOCKET = _py("def connect(host: str, port: int) -> Socket")
POOL = _py("def connect(url: str) -> Pool")
ONE_RESOLVE = [("def resolve", "", "pathlib.Path", "FilePath")]
TWO_RESOLVES = [*ONE_RESOLVE, ("def resolve", "", "ResolvedPathT", "FilePath", 1)]
READ_AND_RESOLVE = [("def read", "", "bytes", "FilePath"), ("def resolve", "", "ResolvedPathT", "FilePath")]
TWO_CLOSES = [("def close", "", "None", "Conn"), ("def close", "", "None", "Conn", 1)]
ONE_CONNECT = [("def connect", "host: str, port: int", "Socket")]
TWO_CONNECTS = [*ONE_CONNECT, ("def connect", "url: str", "Pool", None, 1)]


@pytest.mark.parametrize("text, forms, surface, name, added", [
    (f"{READ_BLOCK}\n`FilePath` [AST:{A}:L12]\n\n{BASE_RESOLVE}\n`FilePath` [AST:{B}:L319]",
     [("def read", "", "bytes", "FilePath"), ("def resolve", "", "ResolvedPathT", "FilePath")], PATHS,
     "FilePath.resolve", {}),
    (f"{_py('def close(sock: Socket) -> None')}\n`close` [AST:{A}:L40] closes what `connect` [AST:{A}:L12] opened.\n\n"
     f"{POOL}\n[AST:{B}:L9]", [("def close", "sock: Socket", "None"), ("def connect", "url: str", "Pool")], CONNECTS,
     "connect", {}),
    (f"`Conn` [AST:{A}:L12]\n\n{CLOSE_BLOCK}\n\n## Other\n\n{CLOSE_BLOCK}\n`Conn` [AST:{B}:L319]", TWO_CLOSES, CONNS,
     "Conn.close", {0: [(A, 12)]}),
    (f"{CLOSE_BLOCK}\n`Conn` [AST:{A}:L12]\n\n## Other\n\n{CLOSE_BLOCK}\n`Conn` [AST:{B}:L319]", TWO_CLOSES, CONNS,
     "Conn.close", {}),
    (f"`Conn` [AST:{A}:L12]\n\n{CLOSE_BLOCK}\n\n## Other\n\n`Conn` [AST:{B}:L319]\n\n{CLOSE_BLOCK}", TWO_CLOSES, CONNS,
     "Conn.close", {}),
    (f"`FilePath` here extends the base `FilePath` [SRC:{B}:L319] for local files.\n\n{LOCAL_RESOLVE}", ONE_RESOLVE,
     PATHS, "FilePath.resolve", {}),
    (f"{LOCAL_RESOLVE}\n\nOverrides the base `FilePath` [AST:{B}:L319], whose `resolve` returns the backend's path.",
     ONE_RESOLVE, PATHS, "FilePath.resolve", {}),
    (f"Unlike `connect` [AST:{B}:L9], this one opens a single socket.\n\n{SOCKET}", ONE_CONNECT, CONNECTS,
     "connect", {}),
    (f"`search` [AST:{A}:L12] as an MCP tool:\n\n{_py('async def search(query: str) -> str')}\n[SRC:{MCP}:L60]",
     [("def search", "query: str", "str")], SEARCHES, "search", {}),
    (f"The MCP tool wraps `search` [AST:{A}:L12]:\n\n{_py('async def search(query: str) -> str')}\n[SRC:{MCP}:L60]",
     [("def search", "query: str", "str")], SEARCHES, "search", {}),
    (f"`search` [SRC:{MCP}:L60]\n\n{_py('async def search(query: str) -> str')}",
     [("def search", "query: str", "str")], SEARCHES, "search", {}),
    (f"`FilePath` [AST:{A}:L12]\n\n{LOCAL_RESOLVE}\n\n`FilePath` [AST:{B}:L319]\n\n{BASE_RESOLVE}", TWO_RESOLVES, PATHS,
     "FilePath.resolve", {0: [(A, 12)], 1: [(B, 319)]}),
    (f"`FilePath` [AST:{A}:L12]\n\n{LOCAL_RESOLVE}\n\n`FilePath`, the base class [AST:{B}:L319]\n\n{BASE_RESOLVE}",
     TWO_RESOLVES, PATHS, "FilePath.resolve", {0: [(A, 12)]}),
    (f"{READ_BLOCK}\n\n`FilePath` [AST:{B}:L319]\n\n{BASE_RESOLVE}",
     [("def read", "", "bytes", "FilePath"), ("def resolve", "", "ResolvedPathT", "FilePath")], PATHS,
     "FilePath.read", {}),
    (f"`connect` [AST:{A}:L12]\n\n{SOCKET}\n\n`connect` [AST:{B}:L9]\n\n{POOL}", TWO_CONNECTS, CONNECTS,
     "connect", {1: [(B, 9)]}),
    (f"## A\n`connect` [AST:{A}:L12]\n\n{SOCKET}\n\n## B\n`connect` [AST:{B}:L9]\n\n{POOL}", TWO_CONNECTS, CONNECTS,
     "connect", {1: [(B, 9)]}),
    (f"`Conn` [AST:{A}:L12]\n\n{CLOSE_BLOCK}\n[AST:{B}:L319]\n\n## Other\n\n{CLOSE_BLOCK}\n`Conn` [AST:{B}:L319]",
     TWO_CLOSES, CONNS, "Conn.close", {0: [(A, 12)]}),
    (f"`Conn` [AST:{A}:L12]\n\n{CLOSE_BLOCK}\n[AST:{B}:L319]\n\n## Other\n\n`Conn` [AST:{B}:L319]\n\n{CLOSE_BLOCK}",
     TWO_CLOSES, CONNS, "Conn.close", {0: [(A, 12)]}),
    (f"`FilePath` [AST:pkg/c.py:L5]\n\n{READ_BLOCK}\n\n`FilePath` [AST:{B}:L319]\n\n{BASE_RESOLVE}",
     [("def read", "", "bytes", "FilePath"), ("def resolve", "", "ResolvedPathT", "FilePath")], PATHS,
     "FilePath.read", {}),
    (f"`Conn` [AST:{A}:L12]\n\n{CLOSE_BLOCK}\n[AST:{A}:L12] [AST:{B}:L319]", TWO_CLOSES[:1], CONNS,
     "Conn.close", {}),
    (f"`search` [SRC:{MCP}:L60]\n\n{_py('async def search(query: str) -> str')}\nExample: [SRC:examples/demo.py]",
     [("def search", "query: str", "str")], SEARCHES, "search", {}),
    (f"{CLOSE_BLOCK}\n`Conn` [AST:{A}:L12]\n\n## Other\n\n{CLOSE_BLOCK}\n\n## Third\n\n{CLOSE_BLOCK}\n"
     f"`Conn` [AST:{B}:L319]", [*TWO_CLOSES, ("def close", "", "None", "Conn", 2)], CONNS,
     "Conn.close", {}),
    (f"{CLOSE_BLOCK}\n[SRC:{MCP}:L60]", TWO_CLOSES[:1], ([*CONNS[0], SEARCHES[0][2]], []), "Conn.close", {}),
    (f"{READ_BLOCK}\n\n`FilePath` [AST:{A}:L12]\n\n{BASE_RESOLVE}\n\n`FilePath` [AST:{B}:L319]", READ_AND_RESOLVE,
     PATHS, "FilePath.resolve", {0: [(A, 12)]}),
    (f"{READ_BLOCK}\n\n`FilePath` [AST:{A}:L12]\n\n{BASE_RESOLVE}\n\n`FilePath` [AST:{B}:L319]\n\n{STAT_BLOCK}\n\n"
     f"`FilePath` [AST:{A}:L12]", [*READ_AND_RESOLVE, ("def stat", "", "A", "FilePath")], PATHS,
     "FilePath.resolve", {0: [(A, 12)]}),
    (f"{READ_BLOCK}\n\n`FilePath` [AST:{A}:L12]\n\n{LOCAL_RESOLVE}\n\n`FilePath` [AST:{B}:L319]\n\n{STAT_BLOCK}\n\n"
     f"`FilePath` [AST:{A}:L12]", [READ_AND_RESOLVE[0], *ONE_RESOLVE, ("def stat", "", "A", "FilePath")], PATHS,
     "FilePath.resolve", {0: [(A, 12)]}),
    (f"{SOCKET}\n\n`connect` [AST:{A}:L12]\n\n{POOL}\n\n`connect` [AST:{B}:L9]", TWO_CONNECTS,
     ([CONNECTS[0][0], *CONNECTS[1]], []), "connect", {}),
    (f"`Conn` [AST:{A}:L12]\n\n{CLOSE_BLOCK}\n\n`Conn` [AST:{B}:L319]\n\n{CLOSE_BLOCK}", TWO_CLOSES, CONNS,
     "Conn.close", {0: [(A, 12)]}),
    (f"`Conn` [AST:{A}:L12]\n\n{CLOSE_BLOCK}\n\n`Conn` [AST:{B}:L319]\n\n{CLOSE_BLOCK}", TWO_CLOSES,
     (CONNS[0][:1], CONNS[0][1:]), "Conn.close", {0: [(A, 12)]}),
    (f"### `Conn` [AST:{A}:L12]\n\n{CLOSE_BLOCK}\n\n### `Conn` [AST:{B}:L319]\n\n{CLOSE_BLOCK}", TWO_CLOSES, CONNS,
     "Conn.close", {0: [(A, 12)]}),
    (f"`Conn` [AST:{A}:L12]\n\n{CLOSE_BLOCK}\n\n`Conn` [AST:{B}:L319]\n\n{OPEN_BLOCK}\n\n## Other\n\n{CLOSE_BLOCK}\n"
     f"`Conn` [AST:{A}:L12]", [*TWO_CLOSES, ("def open", "", "None", "Conn")], CONNS,
     "Conn.close", {}),
    (f"`search` [AST:{A}:L12]\n\n{_py('def search(q: str) -> Hits')}\n\n`query` [SRC:{MCP}:L60]\n\n"
     f"{_py('def query(q: str) -> str')}\n\n## Other\n\n`search` [AST:{B}:L9]\n\n{_py('def search(q: str) -> Hits')}",
     [("def search", "q: str", "Hits"), ("def search", "q: str", "Hits", None, 1), ("def query", "q: str", "str")],
     SEARCHES, "search", {}),
    (f"`fetch` [AST:{A}:L10]\n\n{_py('def fetch(u: str) -> str')}\n[AST:{A}:L18]", [("def fetch", "u: str", "str")],
     ([_record("fetch", B, 9, "def fetch(q: Q) -> R:")],
      [_record("fetch", A, n, "def fetch(u)") for n in (10, 14, 18)]), "fetch", {0: [(A, 10)]}),
    (f"{SOCKET}\n\nOpens it.\n\n`connect` [AST:{A}:L12]\n\n{POOL}\n\nOpens it.\n\n`connect` [AST:{B}:L9]",
     TWO_CONNECTS, CONNECTS, "connect", {}),
    (f"{_py('pool = connect(url)')}\n\n`connect` [AST:{B}:L9]\n\n{SOCKET}", ONE_CONNECT, CONNECTS, "connect",
     {0: [(B, 9)]}),
    (f"### `connect` [AST:{A}:L12]\n\n{SOCKET}\n\n`connect` [AST:{A}:L12]\n\n{POOL}\n\n`connect` [AST:{B}:L9]",
     TWO_CONNECTS, CONNECTS, "connect", {}),
    (f"{SOCKET}\n\n`Socket` [AST:{A}:L30]\n\n`connect` [AST:{A}:L12]\n\n{POOL}\n\n`Pool` [AST:{B}:L30]\n\n"
     f"`connect` [AST:{B}:L9]", TWO_CONNECTS, CONNECTS, "connect", {1: [(A, 12)]}),
    (f"`connect` [AST:{B}:L9]\n\n{SOCKET}\n\n## Other\n\n{POOL}\n[AST:{B}:L9]", TWO_CONNECTS, CONNECTS, "connect",
     {0: [(B, 9)]}),
    (f"`connect` [SRC:{B}:L12]\n\n{SOCKET}", ONE_CONNECT, CONNECTS, "connect", {0: [(B, 9)]}),
    (f"`connect` [AST:{B}:L30]\n\n{SOCKET}", ONE_CONNECT,
     ([*CONNECTS[0], _record("drain", B, 20, "def drain() -> None:")], CONNECTS[1]), "connect", {}),
    (f"`connect` [AST:{B}:L30]\n\n{SOCKET}", ONE_CONNECT,
     (CONNECTS[0], [*CONNECTS[1], _record("drain", B, 20, "def drain() -> None:")]), "connect", {}),
    (f"`connect` [AST:{B}:L30]\n\n{SOCKET}", ONE_CONNECT,
     (*CONNECTS, [_record("drain", B, 20, "def drain() -> None:")]), "connect", {}),
    (f"`connect` [AST:{B}]\n\n{SOCKET}\n[AST:{A}:L12]", ONE_CONNECT,
     ([*CONNECTS[0], *CONNECTS[1], {**CONNECTS[1][0], "line": None}], []), "connect", {0: [(B, 9)]}),
    (f"`connect` [AST:{B}:L9]\n\n{POOL}\n[SRC:{MCP}:L60]", [("def connect", "url: str", "Pool")],
     ([*CONNECTS[0], SEARCHES[0][2]], CONNECTS[1]), "connect", {0: [(B, 9)]}),
    (f"`Conn` [AST:{B}:L319]\n\n{CLOSE_BLOCK}\n[SRC:{MCP}:L60]", TWO_CLOSES[:1],
     ([CONNS[0][0], SEARCHES[0][2]], CONNS[0][1:]), "Conn.close", {0: [(B, 319)]}),
], ids=["1a-the-citation-of-the-block-above", "1c-a-sentence-of-the-block-above",
        "2a-another-place-keeps-its-binding", "2b-both-cited-below", "2c-both-cited-above", "3a-a-sentence-above",
        "3b-a-sentence-below", "3c-a-sentence-about-the-other-function", "4-a-caption-beside-an-unrecorded-one",
        "4-a-sentence-beside-one", "4-a-caption-of-an-unrecorded-one", "5a-two-classes-in-a-row",
        "5a-words-between-the-name-and-its-citation", "one-caption-between-two-blocks-of-a-class",
        "5b-two-functions-in-a-row", "5c-headings-between", "a-place-apart-and-one-that-binds",
        "a-place-apart-and-a-caption", "a-caption-that-names-no-declaration", "a-caption-beside-both",
        "a-caption-beside-a-file-that-declares-nothing", "a-place-that-cites-nothing",
        "a-method-cited-in-another-declaration", "t1-each-cited-below-itself", "t2-three-cited-below-themselves",
        "t2b-the-same-with-a-wrong-form", "t3-two-functions-cited-below-themselves",
        "t9-one-form-under-two-captions", "t9b-one-of-them-not-exported", "t9c-as-headings",
        "a-caption-and-a-place-that-agree", "under-the-caption-of-another-function",
        "t5b-two-overloads-of-one-function", "h1-a-sentence-before-the-citation-below",
        "h2b-under-a-usage-block-cited-below", "h3b-cited-above-and-below", "h13c-two-citations-below",
        "a-caption-before-a-form-that-cites-its-own", "a-caption-of-a-line-in-the-body",
        "a-caption-of-the-declaration-after-it", "a-caption-of-an-unexported-declaration-after-it",
        "a-caption-of-an-internal-declaration-after-it",
        "a-caption-with-no-line-beside-a-record-with-none",
        "a-caption-of-a-function-exported-once-cited-in-another-declaration",
        "a-caption-of-a-method-cited-in-another-declaration"])
def test_a_caption_only_adds_to_what_a_form_is_compared_with(tmp_path, monkeypatch, text, forms, surface, name, added):
    """The cases of #1424's reviews. A caption that bound a form failed a correct skill in one layout or another, since
    the line above a block can also be the citation of the block before it. So it takes nothing away: each form is
    compared with everything it was compared with before captions were read, and also with each recorded declaration
    of its name that its caption cites (`added`). A check with nothing to add is the one it was, byte for byte."""
    text = f"# Demo\n\n{text}\n"

    def plan():
        return _plan_in(tmp_path, {"SKILL.md": text}, [_form(text, *form) for form in forms], *surface[:2],
                        internal=[record for records in surface[2:] for record in records])
    now = plan()
    _without_captions(monkeypatch)
    was = plan()
    assert _compared(now, name) == {form: [*before, *added.get(form, [])]
                                    for form, before in _compared(was, name).items()}
    [check] = [c for g in now["files"] for c in g["checks"] if c["name"] == name]
    assert [item["form"] for item in check.get("bound", [])] == sorted(item["form"] for item in check.get("bound", []))
    assert (json.dumps(now) == json.dumps(was)) == all(
        _compared(now, c["name"]) == _compared(was, c["name"]) for g in was["files"] for c in g["checks"])


@pytest.mark.parametrize("text, form, documented, right_for", [
    (f"`connect` [AST:{B}:L9]\n\n{POOL}\n\n{POOL}\n\n`connect` [AST:{A}:L12]", ("url: str", "Pool"), (A, 12), (B, 9)),
    (f"{SOCKET}\n\n`connect` [AST:{A}:L12]\n\n{SOCKET}\n[AST:{B}:L9]", ("host: str, port: int", "Socket"), (B, 9),
     (A, 12)),
], ids=["cited-above", "r1b-cited-below"])
def test_known_limit_a_form_right_for_the_declaration_its_caption_cites_has_no_gap(
        tmp_path, monkeypatch, text, form, documented, right_for):
    """A known limit, held here so that a change of it is seen: one form, word for word at two places that cite
    different functions, is judged once. A caption cites the function it is right for, so the mistake at the other
    place has no gap. Without captions the form was compared with that place's function alone, and the mistake showed. The second
    is what a skill becomes when a gap asks for the signature of the block above, so a gap must never ask for it
    (test_a_tie_names_the_declaration_the_form_was_compared_with_before)."""
    text = f"# Demo\n\n{text}\n"
    forms = [_form(text, "def connect", *form), _form(text, "def connect", *form, None, 1)]
    plan = _plan_in(tmp_path, {"SKILL.md": text}, forms, *CONNECTS)
    assert _compared(plan, "connect") == {0: [documented, right_for]}
    _without_captions(monkeypatch)
    assert _compared(_plan_in(tmp_path, {"SKILL.md": text}, forms, *CONNECTS), "connect") == {0: [documented]}


@pytest.mark.parametrize("text, forms, compared", [
    (f"{POOL}\n[AST:{B}:L9]\n\n## Other\n\n`connect` [AST:{B}:L9]\n\n{SOCKET}",
     [("def connect", "url: str", "Pool"), ("def connect", "host: str, port: int", "Socket", None, 1)],
     {0: [(B, 9)], 1: []}),
    (f"{_py('pool = connect(url)')}\n\n`connect` [AST:{B}:L9]\n\n{SOCKET}\n[SRC:{MCP}:L60]", ONE_CONNECT,
     {0: [(MCP, 40)]}),
    (f"`connect` [AST:{A}:L5]\n\n{POOL}\n[AST:{B}:L9]", [("def connect", "url: str", "Pool")], {0: [(B, 9), (A, 5)]}),
], ids=["bound-to-nothing", "u1-cited-in-a-body-that-declares-no-such-name", "bound-to-a-declaration"])
def test_a_form_compared_with_nothing_gets_nothing_from_its_caption(tmp_path, text, forms, compared):
    """No surface record of `connect` names a file, so its check is the entry "" whose judge reads bound forms alone. A
    form bound to nothing is compared with nothing there and cannot fail, and neither can one whose citation is in the
    body of `build_server` when that body declares no `connect`; a caption must not change that. One bound to a
    declaration is compared with it, so its caption adds to that as elsewhere."""
    text = f"# Demo\n\n{text}\n"
    plan = _plan_in(tmp_path, {"SKILL.md": text}, [_form(text, *form) for form in forms],
                    [{"name": "connect"}, SEARCHES[0][2]],
                    [*CONNECTS[1], _record("connect", A, 5, "def connect() -> None:")])
    assert _compared(plan, "connect") == compared


@pytest.mark.parametrize("caption, files", [
    ("src/index.js", ["src/index.js", "src/index.d.ts"]),
    ("src/index.d.ts", ["src/index.d.ts"]),
], ids=["of-the-javascript-file", "of-the-declaration-file"])
def test_a_caption_of_a_typed_pair_adds_nothing_the_check_offers(tmp_path, caption, files):
    """The check of `uid` offers `src/index.js` with the `src/index.d.ts` that types it (#1354), or that file alone when
    the skill cites no other, so a caption of either adds nothing. A form its own citation binds to the declaration
    file alone is compared with the cited one too."""
    records = [{"name": "uid", "kind": "function", "file": f"src/index{ext}", "line": 3, "signatureLine": "uid",
                "origin": "extraction"} for ext in (".js", ".d.ts")]
    entry = {"name": "uid", "kind": "function", "params": "length", "description": "", "at": "SKILL.md:6"}
    text = f"# Demo\n\n`uid` [AST:{caption}:L3]\n\n```js\nuid(length)\n```\n"
    assert _compared(_plan_in(tmp_path, {"SKILL.md": text}, [entry], records), "uid") == {0: [(f, 3) for f in files]}
    plan = _plan_in(tmp_path, {"SKILL.md": text + "\n[AST:src/index.d.ts:L3]\n"}, [entry], records)
    assert [f for f, _ in _compared(plan, "uid")[0]] == list(dict.fromkeys(["src/index.d.ts", caption]))


def test_a_form_bound_to_a_typed_pair_keeps_both_beside_what_its_caption_adds(tmp_path):
    records = [{"name": "uid", "kind": "function", "file": file, "line": 3, "signatureLine": "uid",
                "origin": "extraction"} for file in ("src/index.js", "src/index.d.ts", "src/other.js")]
    entry = {"name": "uid", "kind": "function", "params": "length", "description": "", "at": "SKILL.md:6"}
    text = "# Demo\n\n`uid` [AST:src/other.js:L3]\n\n```js\nuid(length)\n```\n[AST:src/index.js:L3]\n"
    plan = _plan_in(tmp_path, {"SKILL.md": text}, [entry], records)
    assert [f for f, _ in _compared(plan, "uid")[0]] == ["src/index.js", "src/index.d.ts", "src/other.js"]


@pytest.mark.parametrize("note", [
    f"[AST:{ORCHESTRATOR}:L53] is the other `run_pipeline`.",
    f"`run_pipeline` is also the orchestrator [AST:{ORCHESTRATOR}:L53].",
    f"[AST:{ORCHESTRATOR}:L53] \u00b7 `run_pipeline`",
], ids=["cited-before-the-name", "cited-after-the-name", "cited-as-a-method-s-class-is"])
def test_a_note_after_a_function_s_block_that_writes_its_name_binds_nothing(tmp_path, note):
    """Only a method reads the line after its block up to its own name: for a function, as in oms-uitripled's
    `UILibrary` note, that line may be about the other declaration."""
    tree = {"SKILL.md": f"# Demo\n\n{LIGHTWEIGHT_BLOCK}\n{note}\n"}
    plan = json.loads(_homonym_plan(tmp_path, tree, inventory=[{**RUN_PIPELINE[1], "at": "SKILL.md:4"}]).stdout)
    assert _bound(plan, "run_pipeline") == []


def _score_captioned(tmp_path: Path, text: str, forms: list[dict], surface: tuple, results: list[dict]) -> dict:
    """plan then score over a skill of one file `text`, with one results file per batch from `results`, its objects."""
    out = {"exports": surface[0], "otherDeclarations": surface[1], "sets": {"all": [r["name"] for r in surface[0]]}}
    _homonym_plan(tmp_path, {"SKILL.md": text}, out, forms, tmp_path / "plan.json")
    plan = json.loads((tmp_path / "plan.json").read_text(encoding="utf-8"))
    by_file = {r["file"]: r for r in results}
    args = [arg for n, batch in enumerate(plan["batches"]) for arg in ("--results", _write(
        tmp_path / f"r{n}.txt", [by_file.get(f, {"file": f, "signature_mismatches": []}) for f in batch["files"]]))]
    proc = _run("score", "--inventory", str(tmp_path / "inventory.json"), "--surface", str(tmp_path / "surface.json"),
                "--plan", str(tmp_path / "plan.json"), *args)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return json.loads(proc.stdout)


def _differs(name: str, file: str | None, line: int, difference: str | None = None) -> dict:
    return {"name": name, **({"file": file} if file else {}), "line": line, "source_sig": f"{name}(source)",
            "documented_sig": f"{name}(documented)", "issue": "another signature", "form": 0,
            **({"difference": difference} if difference else {})}


def test_score_takes_a_mismatch_at_the_declaration_a_caption_cites(tmp_path):
    """A form that differs from the exported function and from the one its caption cites is one gap, at the least severe
    of the two, and no warning says the judge named a file it was not given. Right for either, it has no gap."""
    text = f"# Demo\n\n`connect` [AST:{B}:L9]\n\n{POOL}\n"
    forms, go = [_form(text, "def connect", "url: str", "Pool")], "pkg/b.go"
    out = _score_captioned(tmp_path, text, forms, CONNECTS, [])
    assert (out["signatureAccuracy"], out["mismatches"], out["warnings"][:-1]) == (100.0, [], [])
    both = [{"file": A, "signature_mismatches": [_differs("connect", A, 12), _differs("connect", B, 9)]}]
    out = _score_captioned(tmp_path, text, forms, CONNECTS, both)
    assert [(m["file"], m["line"], m["severity"]) for m in out["mismatches"]] == [(A, 12, "Critical")]
    assert out["signatureAccuracy"] == 0.0 and not [w for w in out["warnings"] if "a signature mismatch for" in w]
    text = text.replace(B, go)
    low = [{"file": A, "signature_mismatches": [_differs("connect", A, 12),
                                                _differs("connect", go, 9, "parameter-name")]}]
    out = _score_captioned(tmp_path, text, forms, (CONNECTS[0], [{**CONNECTS[1][0], "file": go}]), low)
    assert [(m["file"], m["line"], m["severity"]) for m in out["mismatches"]] == [(go, 9, "Low")]
    assert out["signatureAccuracy"] == 100.0


UID = [{"name": "uid", "kind": "function", "file": file, "line": 3, "signatureLine": "uid", "origin": "extraction"}
       for file in ("src/index.js", "src/index.d.ts", "src/a.js")]


@pytest.mark.parametrize("text, forms, surface, judged, kept", [
    (f"{SOCKET}\n\n`connect` [AST:{A}:L12]\n\n{POOL}\n[AST:{B}:L9]", TWO_CONNECTS, CONNECTS, [(A, 12), (B, 9)], (B, 9)),
    (f"{OPEN_BLOCK}\n\n`Conn` [AST:{A}:L12]\n\n{CLOSE_BLOCK}\n\n`Conn` [AST:{B}:L319]",
     [("def open", "", "None", "Conn"), TWO_CLOSES[0]], (CONNS[0][:1], CONNS[0][1:]), [(A, 20), (B, 340)], (B, 340)),
    (f"`connect` [AST:{A}:L5]\n\n{SOCKET}", ONE_CONNECT,
     (CONNECTS[0], [_record("connect", A, 5, "def connect(url: str) -> Pool:")]), [(A, 5), (A, 12)], (A, 12)),
    (f"`Conn` [AST:{A}:L12]\n\n{CLOSE_BLOCK}\n[AST:{A}:L60]", TWO_CLOSES[:1],
     ([CONNS[0][0], _record("Conn", A, 60, "class Conn:")], []), [(A, 20), (A, 70)], (A, 70)),
    (f"{SOCKET}\n\n`connect` [AST:{A}:L12]\n\n{POOL}\n[AST:{B}:L9]", TWO_CONNECTS,
     ([{**record, "file": "./" + A} for record in CONNECTS[0]], CONNECTS[1]), [(A, 12), (B, 9)], (B, 9)),
    ("`uid` [AST:src/a.js:L3]\n\n```js\nuid(length)\n```\n[AST:src/index.js:L3]", [("uid(", "length", "string")],
     (UID, []), [("src/index.js", 3), ("src/index.d.ts", 3), ("src/a.js", 3)], ("src/index.d.ts", 3)),
    (f"`connect` [AST:{A}]\n\n{SOCKET}\n[AST:{B}:L9]", ONE_CONNECT,
     (CONNECTS[1], [{**CONNECTS[0][0], "line": None}]), [(A, 12), (B, 9)], (B, 9)),
], ids=["r1-a-function-under-the-citation-of-the-block-before", "r2-a-method-of-blocks-cited-below-themselves",
        "two-functions-of-one-file", "two-classes-of-one-file", "a-file-spelled-another-way", "a-typed-pair", "a-record-with-no-line"])
def test_a_tie_names_the_declaration_the_form_was_compared_with_before(tmp_path, text, forms, surface, judged, kept):
    """Review round 3 of PR #1424. A form that matches none of its declarations is one gap, whose remediation asks for
    the signature of the one it names. The line above a block can be the citation of the block before it, so when a
    caption's declaration is as far from the form as the others, the gap names one of the others: after the other
    class's signature is written, as the gap asked, the form matches what its caption cites and no gap is left."""
    text = f"# Demo\n\n{text}\n"
    entries = [_form(text, *form) for form in forms]
    if forms[0][0] == "uid(":
        entries = [{**entries[0], "name": "uid"}]
    plan = _plan_in(tmp_path, {"SKILL.md": text}, entries, *surface)
    name = entries[-1]["name"] if "owner" not in entries[-1] else "Conn.close"
    [(file, check)] = [(g["file"], c) for g in plan["files"] for c in g["checks"] if c["name"] == name]
    documented = [check["documented"], *check.get("alternatives", [])]
    index = next(n for n, f in enumerate(documented) if f["params"] == entries[-1]["params"])
    mismatches = [{"name": name, "file": f, "line": line, "source_sig": f"{name}(of {f}:{line})", "form": index,
                   "documented_sig": f"({entries[-1]['params']}) -> {entries[-1]['return_type']}", "issue": "another"}
                  for f, line in judged]
    out = _score_captioned(tmp_path, text, entries, surface, [{"file": file, "signature_mismatches": mismatches}])
    assert [(m["file"], m["line"], m["severity"]) for m in out["mismatches"]] == [(*kept, "Critical")]
    [gap] = [g for g in out["gapRecords"] if g["severity"] == "Critical"]
    assert gap["source"] == f"{kept[0]}:{kept[1]}" and f"{name}(of {kept[0]}:{kept[1]})" in gap["remediation"]


@pytest.mark.parametrize("above, below, lines, kept", [
    (55, "", (12, 55), 12), (55, "", (13, 56), 12), (55, "", (40, 70), 12), (55, "", (11, 55), 12),
    (12, "[AST:pkg/a.go:L55]", (11,), 55),
], ids=["exact", "one-past", "in-the-bodies", "before-both", "before-both-the-first-below"])
def test_a_line_near_one_of_two_candidates_in_a_file_is_the_closest_one_s(tmp_path, above, below, lines, kept):
    """L1 of the same review: the check's `load` and the one the caption cites are in one file, so a mismatch is told by
    its line which of the two it is at. One with the line of a parameter or of the body is taken at the closest one
    at or before it, as for a surface record, and one before both at the one the form was compared with before."""
    go, text = "pkg/a.go", f"# Demo\n\n`load` [AST:pkg/a.go:L{above}]\n\n```go\nfunc load(path) A\n```\n{below}\n"
    surface = ([_record("load", go, 12, "func load(p) A"), _record("load", go, 55, "func load(x, y) B")], [])
    near = [{"file": go, "signature_mismatches": [
        _differs("load", go, line, difference) for line, difference in zip(lines, ("parameter-name", None))]}]
    out = _score_captioned(tmp_path, text, [_form(text, "func load", "path", "A")], surface, near)
    assert [(m["file"], m["line"], m["severity"]) for m in out["mismatches"]] == [(go, kept, "Low")]
    assert out["signatureAccuracy"] == 100.0


def test_score_names_no_other_class_for_a_method_at_the_class_its_caption_cites(tmp_path):
    """A method's mismatch stands at its member's line, at each class it is compared with, and the least severe is
    kept. The judge names both classes because the plan gave it both: no warning says it named the wrong one."""
    text = f"# Demo\n\n`Conn` [AST:{B}:L319]\n\n{CLOSE_BLOCK}\n[AST:{A}:L12]\n"
    both = [{"file": B, "signature_mismatches": [_differs("Conn.close", A, 20), _differs("Conn.close", B, 340)]}]
    out = _score_captioned(tmp_path, text, [_form(text, *TWO_CLOSES[0])], CONNS, both)
    assert [(m["file"], m["line"], m["severity"]) for m in out["mismatches"]] == [(A, 20, "Critical")]
    assert not [w for w in out["warnings"] if "a signature mismatch for" in w]


HTTP, TCP, IMPL, APP = "src/http.ts", "src/tcp.ts", "src/impl.ts", "src/app.ts"
IN_A_BODY = (f"`search` [AST:{A}:L12]\n\n{_py('async def search(query: str) -> str')}\n[SRC:{MCP}:L60]",
             ("def search", "query: str", "str"), SEARCHES)


@pytest.mark.parametrize("text, form, surface, judged, kept, warned", [
    (*IN_A_BODY, [(MCP, 61, None)], [(MCP, 61, "Critical")], False),
    (*IN_A_BODY, [(None, 61, None)], [(MCP, 61, "Critical")], True),
    (*IN_A_BODY, [(A, 12, None)], [(A, 12, "Critical")], True),
    (f"`connect` [AST:{HTTP}:L3]\n\n```ts\nconnect(url: string, tls: boolean): Pool\n```\n[SRC:{APP}:L3]\n\n"
     f"`connect` [AST:{TCP}:L3] opens a socket.", ("connect(", "url: string, tls: boolean", "Pool"),
     ([_record("connect", HTTP, 3, "connect(url: string): Pool"), _record("buildApp", APP, 2, "buildApp(): App"),
       _record("connect", TCP, 3, "connect(host: string, port: number): Socket")], []),
     [(HTTP, 3, None), (TCP, 3, None)], [(HTTP, 3, "Critical")], True),
    (f"`createClient` [AST:{IMPL}:L7]\n\n```ts\ncreateClient(uri: string, cookies: object): Client\n```\n"
     f"[SRC:{APP}:L3]", ("createClient(", "uri: string, cookies: object", "Client"),
     ([_record("createClient", IMPL, 3, "createServerClient(url: string, cookies: object): Client"),
       _record("createClient", IMPL, 7, "createBrowserClient(url: string): Client"),
       _record("buildApp", APP, 2, "buildApp(): App")], []),
     [(IMPL, 3, "parameter-name")], [(IMPL, 3, "Low")], True),
], ids=["judged-in-the-body", "judged-at-no-file", "judged-at-the-one-the-caption-cites",
        "e2e3-the-caption-cites-the-check-s-own", "e2e2-the-caption-cites-another-of-the-file"])
def test_a_form_cited_in_another_declaration_s_body_gets_nothing_from_its_caption(
        tmp_path, monkeypatch, text, form, surface, judged, kept, warned):
    """About a function with several surface records: one with a single record, and a method, still get the declaration
    their caption cites when cited so (rows of test_a_caption_only_adds_to_what_a_form_is_compared_with).
    Here the form is compared with the name's declaration in that body or, when the body declares none, with the
    check's own, and only the judge reads which. A caption's declaration beside either took the place of one of the
    check's (review round 4 of PR #1424): the gap named the other module's `connect`, and a renamed parameter of
    `createClient` was graded at the other function of the file. So it is planned and scored as without a caption. A
    form that matches neither of the check's own is one gap, as for a form bound to nothing."""
    text = f"# Demo\n\n{text}\n"
    entries = [{**_form(text, *form), "name": form[0].split()[-1].rstrip("(")}]
    name = entries[0]["name"]
    plan = _plan_in(tmp_path, {"SKILL.md": text}, entries, *surface)
    [(file, check)] = [(g["file"], c) for g in plan["files"] for c in g["checks"]]
    assert [(item["unrecorded"], "candidates" in item) for item in check["bound"]] == [(True, False)]
    out = _score_captioned(tmp_path, text, entries, surface, [
        {"file": file, "signature_mismatches": [_differs(name, *place) for place in judged]}])
    assert [(m["file"], m["line"], m["severity"]) for m in out["mismatches"]] == kept
    assert bool([w for w in out["warnings"] if "a signature mismatch for" in w]) == warned
    _without_captions(monkeypatch)
    assert json.dumps(_plan_in(tmp_path, {"SKILL.md": text}, entries, *surface)) == json.dumps(plan)


# The next surface record in PREVIEW after `ReactMeta`: it ends the owner's span, as any declaration's.
REACT_PREVIEW = {"name": "ReactPreview", "kind": "interface", "file": PREVIEW, "line": 80,
                 "signatureLine": "export interface ReactPreview {", "origin": "extraction"}


@pytest.mark.parametrize("evidence, severity", [(45, "Info"), (20, "Critical"), (85, "Critical")],
                         ids=["after-the-member", "before-the-member", "past-the-next-declaration"])
def test_an_annotation_contradicted_method_mismatch_reads_its_evidence_from_the_member(evidence, severity):
    """#1088: a method key has no surface record of its own, so an annotation-contradicted mismatch's `evidence_line`
    is checked from the judge's line, the member's, to the next surface record in the file: a line before the member
    (inside the owner, above it) or past that record grades the mismatch as an untagged one."""
    entry = {**STORY_MISMATCH, "difference": "annotation-contradicted", "evidence_line": evidence,
             "documented_sig": f"({STORY_FORMS[0]}): ReactStory<T>", "source_sig": f"story({STORY_FORMS[0]}): any"}
    out = mod.score(STORY_METHODS[:1], ["ReactMeta", "ReactPreview"], [REACT_META, REACT_PREVIEW],
                    [{"file": PREVIEW, "signature_mismatches": [entry]}])
    assert [(m["line"], m["severity"]) for m in out["mismatches"]] == [(42, severity)]
    assert out["signatureAccuracy"] == (100.0 if severity == "Info" else 0.0)


@pytest.mark.parametrize("plan", ["surface", None], ids=["with-the-plan", "without-a-plan"])
def test_an_unbound_method_mismatch_keeps_its_closest_candidate(tmp_path, plan):
    """#1088: an unbound method's mismatch is offered its owner's files (the plan's check and candidates, else the
    owner's surface records): with the owner declared in two files, a parameter-name difference at one (Low in a
    .tsx file) and a Critical mismatch at the other keep the closest, so the method still matches."""
    renamed = {**STORY_MISMATCH, "documented_sig": "(s: StoryAnnotations<T, T['args']>) -> ReactStory<T>",
               "difference": "parameter-name"}
    other = {**{k: v for k, v in renamed.items() if k != "difference"}, "file": "src/vue.tsx", "line": 7,
             "source_sig": "story(x: number): void"}
    inventory = [{**STORY_METHODS[0], "params": "s: StoryAnnotations<T, T['args']>"}]
    out = _method_run(tmp_path, inventory, [REACT_META, VUE_META],
                      [{"file": PREVIEW, "signature_mismatches": [renamed, other]}], plan)
    assert [(m["file"], m["line"], m["severity"]) for m in out["mismatches"]] == [(PREVIEW, 42, "Low")]
    assert out["comparedNames"] == ["ReactMeta.story"] and out["signatureAccuracy"] == 100.0
    assert not any("no file the plan offered" in w for w in out["warnings"]), out["warnings"]


# A Go method kept in another file than its receiver type: `Client` at client.go, `func (c *Client) Do` at
# client_do.go.
CLIENT = {"name": "Client", "kind": "struct", "file": "client.go", "line": 5, "signatureLine": "type Client struct {",
          "origin": "extraction"}
CLIENT_DO = {"name": "Do", "kind": "method", "owner": "Client", "params": "req *Request",
             "return_type": "(*Response, error)", "description": "Sends a request."}
DO_MISMATCH = {"name": "Client.Do", "file": "client_do.go", "line": 12,
               "documented_sig": "(req *Request) -> (*Response, error)",
               "source_sig": "func (c *Client) Do(ctx context.Context, req *Request) (*Response, error)",
               "issue": "the source's `Do` takes `ctx` first"}


@pytest.mark.parametrize("plan", ["surface", None], ids=["with-the-plan", "without-a-plan"])
@pytest.mark.parametrize("difference, severity", [(None, "Critical"), ("parameter-name", "Low")],
                         ids=["untagged", "parameter-name"])
def test_a_method_mismatch_read_in_another_file_is_taken_there(tmp_path, plan, difference, severity):
    """#1088 review: the rules send the judge to a member outside its owner's file (a Go method of its receiver type,
    a base class, a function the owner binds through an import), but score offered a method check only its owner's
    files, so a mismatch the judge read at client_do.go:12 was recorded at client.go:12, a line of another file, and
    the gap's Source sent the reader there. A file that holds no declaration of the owner is the member's own: the
    mismatch is taken at that file and line, graded there (a parameter-name difference in a .go file is Low), with no
    warning."""
    entry = {**DO_MISMATCH, **({"difference": difference} if difference else {})}
    out = _method_run(tmp_path, [CLIENT_DO], [CLIENT], [{"file": "client.go", "signature_mismatches": [entry]}], plan)
    assert out["comparedNames"] == ["Client.Do"]
    assert [(m["file"], m["line"], m["severity"]) for m in out["mismatches"]] == [("client_do.go", 12, severity)]
    if severity == "Critical":
        [gap] = out["gaps"]
        assert (gap["title"], gap["source"]) == ("Signature mismatch: Client.Do", "client_do.go:12")
        assert "the signature the source defines at `client_do.go:12`" in gap["remediation"]
    assert not any("Client.Do" in w for w in out["warnings"]), out["warnings"]


# loguru: `logger` is a module constant bound to an instance of `_Logger`, a class another file declares.
LOGGER = {"name": "logger", "kind": "const", "file": "loguru/__init__.py", "line": 20,
          "signatureLine": "logger = _Logger(core=_Core(), exception=None, depth=0)", "origin": "extraction"}
LOGGER_ADD = {"name": "add", "kind": "method", "owner": "logger", "params": 'sink, *, level="DEBUG"',
              "return_type": "int", "description": "Adds a sink.", "at": "SKILL.md:3"}


def test_an_object_owner_s_method_is_checked_at_the_object_and_taken_at_its_class(tmp_path):
    """#1088 review: an owner bound to an instance (loguru's `logger = _Logger(...)`) declares no member, and the rules
    read only an owner's body, bindings and bases, so `logger.add` was left uncompared while plan checked it at
    `logger`'s record and score counted it as matching. signature-comparison-rules.md now reads such an owner as its
    class, as a call to an instance is compared with its class's `__call__`; the code it relies on is pinned here:
    the check stays at the object's record, and a mismatch the judge reads in `_Logger`'s file is taken there."""
    [(file, check)] = _checks(_method_plan([LOGGER_ADD], [LOGGER])).values()
    assert (file, check["name"], check["member"], check["line"]) == ("loguru/__init__.py", "logger.add", "add", 20)
    mismatch = {"name": "logger.add", "file": "loguru/_logger.py", "line": 245,
                "documented_sig": 'add(sink, *, level="DEBUG") -> int',
                "source_sig": "def add(self, sink, *, level=_defaults.LOGURU_LEVEL, format=..., filter=None) -> int",
                "issue": "`level` takes no string default in the source"}
    out = _method_run(tmp_path, [LOGGER_ADD], [LOGGER],
                      [{"file": "loguru/__init__.py", "signature_mismatches": [mismatch]}])
    assert out["comparedNames"] == ["logger.add"] and out["signatureAccuracy"] == 0.0
    assert [(g["title"], g["source"]) for g in out["gaps"]] == [
        ("Signature mismatch: logger.add", "loguru/_logger.py:245")]
    assert not any("logger.add" in w for w in out["warnings"]), out["warnings"]


def test_a_bound_method_form_read_in_another_file_is_taken_there(tmp_path):
    """#1088 review: a bound method form's mismatch the judge reads in a file no declaration of its owner is in (the
    member a base class declares, say) is taken at that file and the judge's line, not at the bound declaration's
    file; one that names the owner's other declaration is taken at that file too, with the warning (above)."""
    inventory = [{**STORY_METHODS[0], "at": "SKILL.md:3"}]
    out = _method_run(tmp_path, inventory, [REACT_META, VUE_META],
                      [{"file": PREVIEW, "signature_mismatches": [{**STORY_MISMATCH, "file": "src/base.tsx",
                                                                   "line": 7}]}],
                      tree={"SKILL.md": MEMBER_SKILL})
    assert [(m["file"], m["line"]) for m in out["mismatches"]] == [("src/base.tsx", 7)]
    assert [g["source"] for g in out["gaps"]] == ["src/base.tsx:7"]
    assert not any("ReactMeta.story" in w for w in out["warnings"]), out["warnings"]


# --------------------------------------------------------------------------
# A form that cites a declaration the surface does not record (cited-nested-declaration)
# --------------------------------------------------------------------------

MCP_SERVER = "src/cocoindex_code/server.py"
MCP_CLIENT = "src/cocoindex_code/client.py"
MCP_CLI = "src/cocoindex_code/cli.py"
MCP_EXPORTS = [
    {"name": "search", "kind": "function", "file": MCP_CLI, "line": 701, "signatureLine": "def search("},
    {"name": "search", "kind": "function", "file": MCP_CLIENT, "line": 407, "signatureLine": "def search("},
    {"name": "create_mcp_server", "kind": "function", "file": MCP_SERVER, "line": 60,
     "signatureLine": "def create_mcp_server("},
]
MCP_LATER = {"name": "serve_forever", "kind": "function", "file": MCP_SERVER, "line": 200,
             "signatureLine": "def serve_forever("}
MCP_FORM = {"name": "search", "kind": "function", "params": "query: str, limit: int = 5",
            "return_type": "SearchResultModel", "description": "the MCP search tool",
            "at": "references/pattern-mcp-server.md:3"}
MCP_REFERENCE = ("# MCP server\n\n"
                 f"### The `search` tool [SRC:{MCP_SERVER}:L74] [SRC:{MCP_SERVER}:L91-L123]\n\n"
                 "| Parameter | Type | Default |\n|---|---|---|\n| `query` | str | required |\n")
MCP_TREE = {"SKILL.md": "# Demo\n\nThe MCP server registers `search` as a tool.\n",
            "references/pattern-mcp-server.md": MCP_REFERENCE}
MCP_UNRECORDED = {"form": 0, "file": MCP_SERVER, "line": 60, "signatureLine": None, "unrecorded": True}
MCP_HELPER = {"name": "_helper", "kind": "function", "file": MCP_SERVER, "line": 20, "signatureLine": "def _helper():"}


def _mcp_plan(tmp_path: Path) -> tuple[str, str, Path]:
    """plan over the cocoindex-code-cli shape: the MCP tool `search`, an `async def` nested in
    create_mcp_server, which the recipes do not record, beside top-level `search` functions in cli.py and
    client.py. Returns the inventory, the surface and the plan's path."""
    for rel, text in MCP_TREE.items():
        _write(tmp_path / "skill" / rel, text)
    inventory = _write(tmp_path / "inventory.json", {"exports": [MCP_FORM], "cross_check_mismatches": []})
    surface = _write(tmp_path / "surface.json", {"exports": MCP_EXPORTS, "sets": {"all": ["search"]},
                                                  "otherDeclarations": [], "internalDeclarations": []})
    plan = tmp_path / "signature-plan.json"
    proc = _run("plan", "--inventory", inventory, "--surface", surface, "--skill-dir", str(tmp_path / "skill"),
                "--output", str(plan))
    assert proc.returncode == 0, proc.stderr
    return inventory, surface, plan


def test_a_form_citing_a_nested_declaration_is_bound_to_the_declaration_it_cites(tmp_path):
    """cited-nested-declaration (13.0.0 dogfood, cocoindex-code-cli): the form's own citations cite server.py, where
    the surface records no `search`, since the recipes skip a function nested in another. It was bound to
    nothing and compared with the same-named functions of cli.py and client.py, a false Critical. It is now bound to
    the file it cites as an unrecorded declaration, at the line of the declaration whose body it cites
    (create_mcp_server, review of #1334: a citation of the nested function's body alone is still in reach), so
    the judge compares it there alone; the check keeps its record and candidates for any form bound to nothing."""
    _, _, plan = _mcp_plan(tmp_path)
    [group] = json.loads(plan.read_bytes())["files"]
    [check] = group["checks"]
    assert (group["file"], check["line"]) == (MCP_CLI, 701)
    assert [c["file"] for c in check["candidates"]] == [MCP_CLI, MCP_CLIENT]
    assert check["bound"] == [MCP_UNRECORDED]


@pytest.mark.parametrize("mismatches, recorded, warned", [
    ([], [], None),
    ([{"name": "search", "file": MCP_SERVER, "line": 90, "source_sig": "(query: str, limit: int = 10)",
       "documented_sig": "(query: str, limit: int = 5)", "issue": "default of limit"}], [(MCP_SERVER, 90)], None),
    ([{"name": "search", "file": MCP_CLIENT, "line": 407, "source_sig": "(self, query: str)",
       "documented_sig": "(query: str, limit: int = 5)", "issue": "no search in that body"}],
     [(MCP_CLIENT, 407)], "an unrecorded declaration in the body at"),
    ([{"name": "search", "file": "src/cocoindex_code/daemon.py", "line": 12, "source_sig": "(self, query: str)",
       "documented_sig": "(query: str, limit: int = 5)", "issue": "another function"}], [(MCP_CLI, 701)],
     f"recorded at the check's location, {MCP_CLI}:701"),
    ([{"name": "search", "line": 74, "source_sig": "(query: str, limit: int = 10)",
       "documented_sig": "(query: str, limit: int = 5)", "issue": "default of limit"}], [(MCP_SERVER, 74)],
     f"names no file, and its form 0 is bound to an unrecorded declaration in the body at {MCP_SERVER}:60"),
    ([{"name": "search", "line": 701, "source_sig": "(query: str)",
       "documented_sig": "(query: str, limit: int = 5)", "issue": "no search in that body"}], [(MCP_CLI, 701)],
     "an unrecorded declaration in the body at"),
], ids=["matches", "differs-where-the-judge-found-it", "no-such-name-in-the-body-judged-at-a-candidate",
        "judged-at-a-file-nothing-offers", "no-file-at-a-line-no-record-holds", "no-file-at-the-check-s-line"])
def test_an_unrecorded_declaration_s_mismatch_is_taken_where_the_judge_found_it(tmp_path, mismatches, recorded,
                                                                               warned):
    """cited-nested-declaration: with no mismatch the name matches, with no gap. A mismatch the judge found in the
    cited file is recorded at the line it found the declaration at (an unrecorded declaration's line is the
    enclosing declaration's, not its own). One the judge names at a file the plan offered the check at (its location
    or a candidate) is the judge's comparison of a body that declares no such name, made as for a form bound to
    nothing (review of #1334), so it is taken there, with a warning that names the bound body, since a judge that
    never read it reports the same way. One it names at a file nothing offers (a private namesake the body calls)
    is taken at the check's location, its record's line, never at the enclosing declaration's line (review round 2,
    SIG-R1-C). A mismatch that names no file is the check's only at the line of its record or a candidate's in the
    result's file; at any other line it stays in the bound file, at the judge's line, as round 0 kept it (SIG-R1-F).
    Each of these is named in a warning."""
    inventory, surface, plan = _mcp_plan(tmp_path)
    results = _write(tmp_path / "signatures-1.txt", json.dumps([{"file": MCP_CLI,
                                                                  "signature_mismatches": mismatches}]))
    gaps = tmp_path / "signature-gaps.json"
    proc = _run("score", "--inventory", inventory, "--surface", surface, "--plan", str(plan), "--results", results,
                "--gaps-output", str(gaps))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads(proc.stdout)
    assert [(m["file"], m["line"]) for m in out["mismatches"]] == recorded
    assert [g["source"] for g in json.loads(gaps.read_text(encoding="utf-8"))] == [f"{f}:{n}" for f, n in recorded]
    assert (out["totalDocumented"], out["matchingSignatures"]) == (1, 0 if recorded else 1)
    assert [w for w in out["warnings"] if "a signature mismatch for `search`" in w] == (
        [] if warned is None else [next(w for w in out["warnings"] if warned in w)])


@pytest.mark.parametrize("cited, exports, bound", [
    (f"[SRC:{MCP_CLIENT}:L300]", MCP_EXPORTS, []),
    (f"[SRC:{MCP_SERVER}:L90] [SRC:src/cocoindex_code/daemon.py:L12]", MCP_EXPORTS, []),
    (f"[SRC:{MCP_SERVER}]", MCP_EXPORTS, []),
    (f"[SRC:{MCP_SERVER}:L50]", MCP_EXPORTS, []),
    (f"[SRC:{MCP_SERVER}:L60]", MCP_EXPORTS, []),
    (f"[SRC:{MCP_SERVER}:L90]", MCP_EXPORTS[:2], []),
    (f"[SRC:{MCP_SERVER}:L120-L95] [SRC:{MCP_SERVER}:L130]", MCP_EXPORTS, [(0, MCP_SERVER, 60)]),
    (f"[SRC:{MCP_SERVER}:L88-L120]", MCP_EXPORTS, [(0, MCP_SERVER, 60)]),
    (f"[SRC:{MCP_SERVER}:L70] [SRC:{MCP_SERVER}:L210]", MCP_EXPORTS + [MCP_LATER], []),
    ("", MCP_EXPORTS, []),
    (f"[SRC:{MCP_SERVER}:L60-L120]", MCP_EXPORTS + [MCP_HELPER], [(0, MCP_SERVER, 60)]),
    (f"[SRC:{MCP_SERVER}:L59-L120]", MCP_EXPORTS + [MCP_HELPER], [(0, MCP_SERVER, 60)]),
    (f"[SRC:{MCP_SERVER}:L40-L80]", MCP_EXPORTS + [MCP_HELPER], []),
    (f"[SRC:{MCP_SERVER}:L150-L210]", MCP_EXPORTS + [MCP_LATER], []),
], ids=["a-stale-line-of-a-file-that-declares-it", "two-files-neither-declares", "a-file-with-no-line",
        "above-every-declaration-of-the-file", "at-another-declaration-s-first-line", "no-enclosing-declaration",
        "the-enclosing-declaration-s-line", "a-body-range-below-the-nested-def", "the-bodies-of-two-declarations",
        "no-citation", "a-range-from-the-enclosing-declaration-s-line", "a-range-from-its-decorator-line",
        "a-range-over-two-declarations", "a-range-that-reaches-the-next-declaration"])
def test_only_a_form_citing_one_file_that_declares_none_of_its_name_is_bound_unrecorded(tmp_path, cited, exports,
                                                                                       bound):
    """cited-nested-declaration: a citation of a file that holds a declaration of the name, at a line no span of
    it holds, stays the record's to compare (a stale line); citations of two files that hold none bind nothing,
    as two named declarations do. Only a line inside the body of another declaration the surface records there
    is the place of a nested one: a citation with no line, one above every declaration of the file, one at another
    declaration's first line (it cites that declaration) and one in a file the surface records nothing of bind
    nothing, nor do citations in the bodies of two declarations. The line bound is the enclosing declaration's, so a
    range that cites only the nested function's body, below its own `def` (review of #1334), still has it in reach.
    A range is read over all its lines, not its first alone (review round 2, SIG-R1-B): one whose lines after its
    first one span holds is that declaration's, so a range from the factory's own line or from its decorator line
    (the line before it, in the span before) binds it, and one that reaches a second declaration binds nothing. A
    form with no citation binds nothing."""
    tree = {"SKILL.md": f"# Demo\n\n`search(query: str, limit: int = 5)` runs the query {cited}\n"}
    form = {**MCP_FORM, "at": "SKILL.md:3"}
    plan = _plan_in(tmp_path, tree, [form], exports)
    assert _bound(plan, "search") == bound


def test_a_name_with_no_located_declaration_still_gets_no_check(tmp_path):
    """#1061 with cited-nested-declaration: a name none of whose records names a file is left out (`notCompared`)
    whatever its form cites: there is no same-named declaration elsewhere to keep it from."""
    tree = {"SKILL.md": f"# Demo\n\n`search(query: str)` runs the query [SRC:{MCP_SERVER}:L90]\n"}
    form = {**MCP_FORM, "at": "SKILL.md:3"}
    plan = _plan_in(tmp_path, tree, [form], [{"name": "search", "kind": None, "file": None, "line": None}])
    assert (plan["files"], plan["notCompared"]) == ([], ["search"])


# Review of #1334 (round 0, signatures F1 and F3): reviewer scenarios s1, s2, s3, s6 and s7.
ONE_SEARCH = {"name": "search", "kind": "function", "file": MCP_CLIENT, "line": 407,
              "signatureLine": "def search(query: str) -> list[Result]:"}
CLI_MAIN = {"name": "main", "kind": "function", "file": MCP_CLI, "line": 100, "signatureLine": "def main():"}


@pytest.mark.parametrize("cited, exports, internal, bound", [
    ("[SRC:src/index.ts:L30]",
     [{"name": "search", "kind": "function", "file": "src/search.ts", "line": 10,
       "signatureLine": "export function search(query: string): Result[] {"},
      {"name": "createClient", "kind": "function", "file": "src/index.ts", "line": 5,
       "signatureLine": "export function createClient() {"}], [], []),
    (f"[SRC:{MCP_CLI}:L120]", [ONE_SEARCH], [CLI_MAIN], []),
    (f"[SRC:{MCP_CLI}:L300]", [ONE_SEARCH], [CLI_MAIN], []),
    (f"[SRC:{MCP_SERVER}:L88-L120]", [ONE_SEARCH, MCP_EXPORTS[2]], [], []),
    (f"[SRC:{MCP_SERVER}:L60]",
     MCP_EXPORTS + [{"name": "_helper", "kind": "function", "file": MCP_SERVER, "line": 20,
                     "signatureLine": "def _helper():"}], [], []),
], ids=["s1-a-re-export-in-a-barrel", "s2-a-call-site", "s6-module-level-code-after-the-last-def",
        "s7-a-name-declared-once", "s3-a-declaration-s-first-line-after-another"])
def test_a_name_declared_once_or_a_declaration_s_first_line_binds_nothing_unrecorded(tmp_path, cited, exports,
                                                                                   internal, bound):
    """Review of #1334, signatures F1: a form citing a call site (s2), a barrel's re-export (s1) or module-level code
    after a file's last declaration (s6) was bound to the citing file, though the name's one recorded declaration
    elsewhere is the one it documents, and the judge, told to compare it there alone, lost a real mismatch. A name
    declared once keeps its declaration (s7 too): only a name declared other than once, the dogfood's ambiguity, is
    bound unrecorded. F3: a citation at a declaration's own first line (s3, create_mcp_server at L60 after an
    undocumented `_helper`) is that declaration's, never read as the inside of the one before it."""
    tree = {"SKILL.md": f"# Demo\n\n`search(query: str, limit: int = 5) -> list[Result]` runs the query {cited}\n"}
    form = {**MCP_FORM, "at": "SKILL.md:3"}
    for rel, text in tree.items():
        _write(tmp_path / "skill" / rel, text)
    plan = mod.plan([form], ["search"], exports, str(tmp_path / "skill"), [], internal)
    assert _bound(plan, "search") == bound
    [group] = [g for g in plan["files"] if any(c["name"] == "search" for c in g["checks"])]
    assert group["file"] == next(e["file"] for e in exports if e["name"] == "search")


def test_a_mismatch_of_a_name_declared_once_is_taken_at_its_declaration(tmp_path):
    """Review of #1334, signatures F1, scenario s2: the form cites the CLI's call of `search` (cli.py:120, inside the
    undocumented `main`); `search` is declared once, at client.py:407, which lacks the documented `limit`. The plan
    binds nothing, so the judge's mismatch at client.py gives a Critical there and Signature Accuracy 0, as on
    main; the branch before this fix bound the form to cli.py:120 and lost it."""
    _write(tmp_path / "skill" / "SKILL.md",
           f"# Demo\n\n`search(query: str, limit: int = 5) -> list[Result]` the CLI calls it [SRC:{MCP_CLI}:L120]\n")
    inventory = _write(tmp_path / "inventory.json", {"exports": [{**MCP_FORM, "at": "SKILL.md:3"}],
                                                     "cross_check_mismatches": []})
    surface = _write(tmp_path / "surface.json", {"exports": [ONE_SEARCH], "sets": {"all": ["search"]},
                                                  "otherDeclarations": [], "internalDeclarations": [CLI_MAIN]})
    plan = tmp_path / "signature-plan.json"
    proc = _run("plan", "--inventory", inventory, "--surface", surface, "--skill-dir", str(tmp_path / "skill"),
                "--output", str(plan))
    assert proc.returncode == 0, proc.stderr
    mismatch = {"name": "search", "file": MCP_CLIENT, "line": 407, "source_sig": "def search(query: str)",
                "documented_sig": "search(query: str, limit: int = 5)", "issue": "documents a parameter limit"}
    results = _write(tmp_path / "signatures-1.txt", json.dumps([{"file": MCP_CLIENT,
                                                                  "signature_mismatches": [mismatch]}]))
    gaps = tmp_path / "signature-gaps.json"
    proc = _run("score", "--inventory", inventory, "--surface", surface, "--plan", str(plan), "--results", results,
                "--gaps-output", str(gaps))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads(proc.stdout)
    assert (out["signatureAccuracy"], out["matchingSignatures"]) == (0.0, 0)
    assert [(g["severity"], g["source"]) for g in json.loads(gaps.read_text(encoding="utf-8"))] == [
        ("Critical", f"{MCP_CLIENT}:407")]
    assert not any("bound to" in w for w in out["warnings"])


def test_a_name_with_no_declaration_cited_in_an_undocumented_body_is_bound_there(tmp_path):
    """Review of #1334: a name with no declaration that names a file is declared other than once too, so a form that
    cites inside the body of an undocumented declaration (a nested function the recipes skip) is bound there and
    compared, where it was left out (`notCompared`) with no file for a judge to read."""
    tree = {"SKILL.md": f"# Demo\n\n`search(query: str)` runs the query [SRC:{MCP_SERVER}:L90]\n"}
    form = {**MCP_FORM, "at": "SKILL.md:3"}
    plan = _plan_in(tmp_path, tree, [form], [{"name": "search", "kind": None, "file": None, "line": None},
                                             MCP_EXPORTS[2]], names=["search"])
    assert (_bound(plan, "search"), plan["notCompared"]) == ([(0, MCP_SERVER, 60)], [])


def test_an_other_declaration_does_not_count_toward_a_name_declared_other_than_once(tmp_path):
    """Review round 2, SIG-R1-C (scenario n2c): `search` is exported once (client.py:407) and has a private namesake
    (`otherDeclarations`, _compat.py:12), which is never a check's location or candidate. Counted, it made the name
    one declared twice, so a form citing the CLI's call of `search` was bound to the call site again. Only the
    surface records count: the form stays the one declaration's to compare."""
    tree = {"SKILL.md": f"# Demo\n\n`search(query: str, limit: int = 5)` the CLI calls it [SRC:{MCP_CLI}:L120]\n"}
    form = {**MCP_FORM, "at": "SKILL.md:3"}
    for rel, text in tree.items():
        _write(tmp_path / "skill" / rel, text)
    compat = {"name": "search", "kind": "function", "file": "src/cocoindex_code/_compat.py", "line": 12,
              "signatureLine": "def search(q):"}
    plan = mod.plan([form], ["search"], [ONE_SEARCH], str(tmp_path / "skill"), [compat], [CLI_MAIN])
    assert _bound(plan, "search") == []


# Review round 2, SIG-R1-A: a name with no declaration that names a file, its form bound to an unrecorded declaration
# in the body it cites (create_mcp_server at server.py:60), whose judge has nothing else to compare it with.
NO_FILE_SEARCH = {"name": "search", "kind": None, "file": None, "line": None}
FOUND_MISMATCH = {"name": "search", "file": MCP_SERVER, "line": 74, "source_sig": "(query: str, limit: int = 10)",
                  "documented_sig": "(query: str, limit: int = 5)", "issue": "default of limit"}


@pytest.mark.parametrize("result, compared, gaps, note", [
    ({"signature_mismatches": []}, 0, [], None),
    ({"signature_mismatches": [], "undecided": [{
        "export": "search", "at": None, "rule": "unrecorded declaration",
        "reading": "the body of create_mcp_server declares no search", "other_gap": "no file to compare"}]},
     0, [], None),
    ({"signature_mismatches": [], "unrecorded": [{"name": "search", "file": MCP_SERVER, "line": 74}]}, 1, [], None),
    ({"signature_mismatches": [FOUND_MISMATCH],
      "unrecorded": [{"name": "search", "file": MCP_SERVER, "line": 74}]}, 1, [f"{MCP_SERVER}:74"], None),
    ({"signature_mismatches": [FOUND_MISMATCH]}, 1, [f"{MCP_SERVER}:74"], None),
    ({"signature_mismatches": [], "unrecorded": [{"name": "search", "file": MCP_CLI, "line": 74}]}, 0, [],
     f"names `{MCP_CLI}`, where no form of `search` is bound to an unrecorded declaration: dropped"),
    ({"signature_mismatches": [], "unrecorded": [{"name": "search", "file": MCP_SERVER}]}, 0, [],
     'unrecorded[0] is no {"name", "file", "line"} object with a line number: dropped'),
], ids=["nothing-reported", "undecided-only", "found-and-matching", "found-and-differing", "a-mismatch-alone",
        "found-in-another-file", "found-with-no-line"])
def test_an_unrecorded_declaration_no_judge_found_is_left_out(tmp_path, result, compared, gaps, note):
    """Review round 2, SIG-R1-A (scenarios n4d, v-lance): `search` has no declaration that names a file, and its
    form cites the body of create_mcp_server, so it is bound there and its check, at no file, has nothing else to
    compare with. A judge that finds no `search` in that body reports nothing, or an `undecided` item, and score
    counted the name as matching unjudged, the outcome #1061 left out. It now counts the name only when the judge
    says it found the declaration: a mismatch of it, or an `unrecorded` item at the bound file with its line. Without
    either, the name is left out and named in a warning, as main leaves it out; a malformed item, or one at a file
    no form is bound in, is dropped with a note."""
    _write(tmp_path / "skill" / "SKILL.md",
           f"# Demo\n\n`search(query: str, limit: int = 5)` runs the query [SRC:{MCP_SERVER}:L74]\n")
    inventory = _write(tmp_path / "inventory.json", {"exports": [{**MCP_FORM, "at": "SKILL.md:3"}],
                                                     "cross_check_mismatches": []})
    surface = _write(tmp_path / "surface.json", {"exports": [NO_FILE_SEARCH, MCP_EXPORTS[2]],
                                                  "sets": {"all": ["search"]}, "otherDeclarations": [],
                                                  "internalDeclarations": []})
    plan = tmp_path / "signature-plan.json"
    proc = _run("plan", "--inventory", inventory, "--surface", surface, "--skill-dir", str(tmp_path / "skill"),
                "--output", str(plan))
    assert proc.returncode == 0, proc.stderr
    assert [g["file"] for g in json.loads(plan.read_bytes())["files"]] == [""]
    results = _write(tmp_path / "signatures-1.txt", json.dumps([{"file": MCP_SERVER, **result}]))
    gap_file = tmp_path / "signature-gaps.json"
    proc = _run("score", "--inventory", inventory, "--surface", surface, "--plan", str(plan), "--results", results,
                "--gaps-output", str(gap_file))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads(proc.stdout)
    assert (out["totalDocumented"], out["comparedNames"]) == (compared, ["search"] if compared else [])
    assert [g["source"] for g in json.loads(gap_file.read_text(encoding="utf-8"))] == gaps
    left_out = [w for w in out["warnings"] if "whose judge found no declaration of it" in w]
    assert left_out == ([] if compared else [left_out[0]]) and (compared or left_out[0].endswith("`search`"))
    assert note is None or any(note in w for w in out["warnings"]), out["warnings"]


@pytest.mark.parametrize("named, more, compared, gap", [
    ("src/cocoindex_code/query.py", {}, 0, None),
    ("src/cocoindex_code/query.py", {"unrecorded": [{"name": "search", "file": MCP_SERVER, "line": 74}]}, 1,
     f"{MCP_SERVER}:60"),
    (MCP_SERVER, {}, 1, f"{MCP_SERVER}:12"),
    (f"/work/repo/{MCP_SERVER}", {}, 1, f"{MCP_SERVER}:60"),
    ("server.py", {}, 1, f"{MCP_SERVER}:60"),
    (None, {}, 1, f"{MCP_SERVER}:12"),
], ids=["a-namesake-elsewhere", "found-in-the-body-too", "the-cited-file", "its-absolute-path", "its-bare-name",
        "no-file"])
def test_a_private_namesake_a_judge_follows_is_not_the_name_s_declaration(tmp_path, named, more, compared, gap):
    """L39: `search` has no declaration that names a file, and its form cites the body of create_mcp_server. A judge
    that followed a call there to `_search` of query.py, a file no check offered, reported that function's parameters
    as a mismatch, and score recorded a Critical at create_mcp_server's own line: the gap told its reader to copy a
    private function's signature. Nobody compared `search`, so it leaves the count, as a name whose judge found
    nothing does, with a warning at the judge's own file and line that gives what it read there, so its reader can
    tell a private function from the one the skill documents. A mismatch at the cited file, however its path is
    written, or one that names no file, still counts."""
    _write(tmp_path / "skill" / "SKILL.md",
           f"# Demo\n\n`search(query: str, limit: int = 5)` runs the query [SRC:{MCP_SERVER}:L74]\n")
    inventory = _write(tmp_path / "inventory.json", {"exports": [{**MCP_FORM, "at": "SKILL.md:3"}],
                                                     "cross_check_mismatches": []})
    surface = _write(tmp_path / "surface.json", {"exports": [NO_FILE_SEARCH, MCP_EXPORTS[2]], "sets": {"all": ["search"]},
                                                 "otherDeclarations": [], "internalDeclarations": []})
    plan = tmp_path / "signature-plan.json"
    assert _run("plan", "--inventory", inventory, "--surface", surface, "--skill-dir", str(tmp_path / "skill"),
                "--output", str(plan)).returncode == 0
    entry = {**FOUND_MISMATCH, "line": 12, "file": named, "source_sig": "_search(\n  q: str\n)",
             "issue": "the source takes\n`q`"}
    results = _write(tmp_path / "signatures-1.txt", json.dumps([{"file": MCP_SERVER, "signature_mismatches": [entry],
                                                                 **more}]))
    proc = _run("score", "--inventory", inventory, "--surface", surface, "--plan", str(plan), "--results", results)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads(proc.stdout)
    assert (out["totalDocumented"], [g["source"] for g in out["gapRecords"]]) == (compared, [gap] if gap else [])
    followed = [w for w in out["warnings"] if "no file a form of it cites: not scored, no gap" in w]
    assert followed == ([] if compared else [
        f"{named}:12: a signature mismatch for `search` names no file a form of it cites: not scored, no gap. The judge "
        "read `_search( q: str )` there: the source takes `q`"])


@pytest.mark.parametrize("second, at, counted, judged, formless", [
    ("`search(q: str)` is the short form [SRC:src/query.py:L12]", 5, True, "src/query.py", False),
    ("`search(q: str)` is the short form [SRC:src/query.py]", 5, True, "src/query.py", False),
    ("`search` [SRC:src/query.py:L12]\n\n```python\nsearch(q: str)\n```", 8, True, "src/query.py", False),
    ("`search(q: str)` is the short form [SRC:src/query.py]", 5, True, "/w/repo/src/query.py", False),
    ("`search(q: str)` is the short form [SRC:src/query.py]", 5, True, "query.py", False),
    ("`search` is also in [SRC:src/query.py:L12]", 5, True, "src/query.py", True),
    ("`search` [SRC:src/query.py:L12]\n\n```python\nsearch\n```", 8, True, "src/query.py", True),
    ("`search(q: str)` is the short form [SRC:src/other.py:L12]", 5, False, "src/query.py", False),
    ("`search(q: str)` is the short form\n\nText.\n\n`find` [SRC:src/query.py:L12]", 5, False, "src/query.py", False),
], ids=["with-a-line", "the-whole-file", "in-its-caption", "judged-by-an-absolute-path", "judged-by-a-bare-name",
        "an-entry-with-no-form", "an-entry-with-no-form-under-its-caption", "another-file", "cited-for-another-name"])
def test_a_mismatch_in_a_file_another_form_of_the_name_cites_keeps_the_name_in_the_count(tmp_path, second, at,
                                                                                         counted, judged, formless):
    """L39, re-check of PR #1438: `search` has no located declaration, its first form cites the body of
    create_mcp_server and its second one src/query.py, where no recorded declaration holds the line, so that form is
    bound to nothing and score did not know of its citation. A judge that compared the first form with the function in
    src/query.py read code the skill cites for `search`, so the name stays in the count with the gap 14.1.6 gives. In
    a file no form of the name cites, it is a namesake's. The judge may name the file as written in the source tree
    or by its basename, and an entry of the name with no form gives its citation and its caption too."""
    _write(tmp_path / "skill" / "SKILL.md",
           f"# Demo\n\n`search(query: str, limit: int = 5)` runs the query [SRC:{MCP_SERVER}:L74]\n\n{second}\n")
    other = ({"name": "search", "kind": "function", "description": "the search tool", "at": f"SKILL.md:{at}"}
             if formless else {**MCP_FORM, "params": "q: str", "at": f"SKILL.md:{at}"})
    inventory = _write(tmp_path / "inventory.json", {"exports": [{**MCP_FORM, "at": "SKILL.md:3"}, other],
                                                     "cross_check_mismatches": []})
    surface = _write(tmp_path / "surface.json", {"exports": [NO_FILE_SEARCH, MCP_EXPORTS[2]],
                                                 "sets": {"all": ["search"]}, "otherDeclarations": [],
                                                 "internalDeclarations": []})
    plan = tmp_path / "signature-plan.json"
    assert _run("plan", "--inventory", inventory, "--surface", surface, "--skill-dir", str(tmp_path / "skill"),
                "--output", str(plan)).returncode == 0
    [group] = json.loads(plan.read_bytes())["files"]
    assert [b["form"] for b in group["checks"][0]["bound"]] == [0]
    results = _write(tmp_path / "signatures-1.txt", json.dumps([{"file": MCP_SERVER, "signature_mismatches": [
        {**FOUND_MISMATCH, "line": 12, "file": judged, "source_sig": "(q: str)"}]}]))
    out = json.loads(_run("score", "--inventory", inventory, "--surface", surface, "--plan", str(plan), "--results",
                          results).stdout)
    assert (out["comparedNames"], [(g["severity"], g["source"]) for g in out["gapRecords"]]) == (
        (["search"], [("Critical", f"{MCP_SERVER}:60")]) if counted else ([], []))
    assert any("no file a form of it cites" in w for w in out["warnings"]) is not counted


@pytest.mark.parametrize("cited", [None, [], {"search": "src/query.py"}, {"search": [7, None]},
                                   {"find": ["src/query.py"]}])
def test_a_plan_with_no_list_of_cited_files_for_a_name_gives_none(tmp_path, cited):
    """An older plan has no `citedFiles`, and a malformed one names no file: neither keeps a name in the count."""
    plan = _write(tmp_path / "plan.json", {"files": [], **({} if cited is None else {"citedFiles": cited})})
    assert mod.load_plan_cited_files(str(plan)).get("search", []) == []


def test_a_method_form_citing_another_file_is_not_bound_unrecorded(tmp_path):
    """cited-nested-declaration: a method is bound among its owner's declarations, and a member declared in a file
    no declaration of its owner is in (a base class, a Go method) is the judge's to find, so a method's form that
    cites another file is never bound to an unrecorded declaration."""
    tree = {"SKILL.md": f"# Demo\n\n`client.search(query: str)` runs the query [SRC:src/base.py:L12]\n"}
    form = {"name": "search", "kind": "method", "owner": "Client", "params": "query: str", "description": "",
            "at": "SKILL.md:3"}
    owner = {"name": "Client", "kind": "class", "file": MCP_CLIENT, "line": 20, "signatureLine": "class Client:"}
    plan = _plan_in(tmp_path, tree, [form], [owner], names=["Client"])
    assert _bound(plan, "Client.search") == []


@pytest.mark.parametrize("documented, bound", [
    ([], [(0, MCP_SERVER, 60)]),
    ([{"name": "create_mcp_server", "kind": "function", "params": "", "description": "the factory",
       "at": "SKILL.md:3"}], []),
    ([{"name": "create_mcp_server", "kind": "function", "params": "", "description": "the factory",
       "at": "SKILL.md:7"}], [(0, MCP_SERVER, 60)]),
    ([{"name": "create_mcp_server", "kind": "function", "params": "", "description": "the factory"}],
     [(0, MCP_SERVER, 60)]),
], ids=["an-undocumented-factory", "a-factory-documented-on-the-same-line", "a-factory-documented-on-its-own-line",
        "a-factory-documented-with-no-place"])
def test_a_citation_in_a_documented_declaration_s_body_is_that_name_s(tmp_path, documented, bound):
    """cited-nested-declaration: a line that documents two names, one cited in its declaration's body, gives both
    forms that citation, so a citation inside the body of a declaration of a name documented at the form's own
    place is that name's, never the place of a nested declaration of the other. A factory the skill documents at
    another place (review round 2, SIG-R1-E: the MCP server skill that documents `create_mcp_server()` and its
    tools apart) leaves its body to the tools nested in it."""
    tree = {"SKILL.md": f"# Demo\n\n`search(query: str, limit: int = 5)` runs the query [SRC:{MCP_SERVER}:L74]\n"
                        f"\n## The server\n\n`create_mcp_server()` builds it [SRC:{MCP_SERVER}:L60]\n"}
    plan = _plan_in(tmp_path, tree, [{**MCP_FORM, "at": "SKILL.md:3"}, *documented], MCP_EXPORTS,
                    names=["search"])
    assert _bound(plan, "search") == bound


def test_a_cli_command_entry_is_never_compared_with_a_declaration(tmp_path):
    """cli-command-entry (13.0.0 dogfood): a `command` entry's synopsis is no form of a source declaration, so
    plan gives it no check even when a function of the same name is on the surface, and score counts it in neither
    Signature Accuracy nor its documented total; the function's own form is still compared."""
    command = {"name": "search", "kind": "command", "description": "Searches.",
               "usage_signature": "ccc search <query> [--limit N]"}
    function = {**MCP_FORM, "at": "SKILL.md:3"}
    tree = {"SKILL.md": f"# Demo\n\n`search(query: str, limit: int = 5)` runs the query [SRC:{MCP_CLIENT}:L407]\n"
                        "\n`ccc search <query> [--limit N]` searches from the shell.\n"}
    alone = _plan_in(tmp_path / "alone", tree, [command], MCP_EXPORTS, names=["search"])
    assert (alone["files"], alone["notCompared"]) == ([], [])
    both = _plan_in(tmp_path / "both", tree, [command, function], MCP_EXPORTS, names=["search"])
    [check] = [c for group in both["files"] for c in group["checks"]]
    assert check["documented"] == mod.documented_signatures([function])["search"]
    assert "alternatives" not in check



def test_an_mcp_tool_entry_is_never_compared_with_a_declaration(tmp_path):
    """14.0.2 re-baseline (qmd-cli): an MCP tool recorded as a `function` could be compared with an unrelated
    same-named source function. A `tool` entry gets no check, as a `command` does."""
    tool = {"name": "search", "kind": "tool", "description": "Searches.", "params": "query: string",
            "return_type": "Result[]"}
    tree = {"SKILL.md": "# Demo\n\n| Tool | Inputs |\n|---|---|\n| `search` | `query: string` |\n"}
    plan = _plan_in(tmp_path, tree, [tool], MCP_EXPORTS, names=["search"])
    assert (plan["files"], plan["notCompared"]) == ([], [])


# provenance-fold (13.0.0 dogfood): §2 plans over surface.json, then §2b's provenance-fold rerun writes surface.json
# again, from the provenance map alone, and score reads that one.
FOLD_FORMS = [{"name": n, "kind": "function", "params": "x: int", "return_type": "int", "description": n.upper(),
               "at": "SKILL.md:3"} for n in ("alpha", "beta", "gamma", "delta")]


def _fold_surface(names: list[str]) -> dict:
    records = [{"name": n, "kind": "function", "file": f"src/{n}.py", "line": 1, "signatureLine": f"def {n}(x: int):"}
               for n in names]
    return {"exports": records, "sets": {"all": names}, "otherDeclarations": [], "internalDeclarations": []}


@pytest.mark.parametrize("over_surface, compared, warned", [
    (True, ["alpha", "beta"], True),
    (None, ["alpha", "beta", "delta", "gamma"], False),
], ids=["a-plan-over-a-surface", "an-older-plan"])
def test_a_name_the_surface_gained_after_the_plan_is_not_counted(tmp_path, over_surface, compared, warned):
    """provenance-fold (13.0.0 dogfood): the plan was built over the surface §2 wrote (alpha and beta), the fold
    rerun rewrote surface.json with gamma and delta too, and score counted those two as matching although no judge
    read them, raising Signature Accuracy. A plan built over a surface now says so (`overSurface`), and score leaves
    out each name it holds no check for, named in a warning; an older plan, with no such key, counts as before."""
    inventory = _write(tmp_path / "inventory.json", {"exports": FOLD_FORMS, "cross_check_mismatches": []})
    planned_over = _write(tmp_path / "surface-first.json", _fold_surface(["alpha", "beta"]))
    plan = json.loads(_run("plan", "--inventory", inventory, "--surface", planned_over).stdout)
    assert plan["overSurface"] is True and plan["compared"] == 2
    if over_surface is None:
        plan.pop("overSurface")
    plan_path = _write(tmp_path / "signature-plan.json", plan)
    folded = _write(tmp_path / "surface.json", _fold_surface(["alpha", "beta", "gamma", "delta"]))
    results = _write(tmp_path / "s.txt", json.dumps([{"file": "src/alpha.py", "signature_mismatches": []},
                                                     {"file": "src/beta.py", "signature_mismatches": []}]))
    proc = _run("score", "--inventory", inventory, "--surface", folded, "--plan", plan_path, "--results", results)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads(proc.stdout)
    assert out["comparedNames"] == compared
    assert (out["matchingSignatures"], out["totalDocumented"]) == (len(compared), len(compared))
    unplanned = [w for w in out["warnings"] if "the plan holds no check for" in w]
    assert bool(unplanned) is warned
    if warned:
        assert unplanned[0].endswith(": `delta`, `gamma`")


@pytest.mark.parametrize("over_surface, compared, accuracy, gaps", [
    (True, ["alpha", "beta", "gamma"], 66.67, ["Signature mismatch: alpha"]),
    (None, ["delta", "gamma"], 100.0, []),
], ids=["a-plan-over-a-surface", "an-older-plan"])
def test_a_name_the_fold_drops_after_the_plan_keeps_its_comparison(tmp_path, over_surface, compared, accuracy, gaps):
    """L29 (14.1.0): the judges compared alpha, beta and gamma, then the fold rebuilt surface.json without alpha and
    beta, which the provenance map lacks. alpha's Critical mismatch was dropped with a warning, and Signature Accuracy
    read 100. A name the plan holds a check for stays compared, its mismatch a gap, whatever the rebuilt surface
    holds, as a method's does; delta, which the fold added, is still left out. An older plan counts as before."""
    inventory = _write(tmp_path / "inventory.json", {"exports": FOLD_FORMS, "cross_check_mismatches": []})
    planned_over = _write(tmp_path / "surface-first.json", _fold_surface(["alpha", "beta", "gamma"]))
    plan = json.loads(_run("plan", "--inventory", inventory, "--surface", planned_over).stdout)
    if over_surface is None:
        plan.pop("overSurface")
    plan_path = _write(tmp_path / "signature-plan.json", plan)
    wrong = {"name": "alpha", "line": 1, "source_sig": "(x: str) -> int", "documented_sig": "(x: int) -> int",
             "issue": "x is a str"}
    results = _write(tmp_path / "s.txt", json.dumps([{"file": "src/alpha.py", "signature_mismatches": [wrong, wrong]},
                                                     {"file": "src/beta.py", "signature_mismatches": []},
                                                     {"file": "src/gamma.py", "signature_mismatches": []}]))
    outs = {}
    for label, names in (("first", ["alpha", "beta", "gamma"]), ("folded", ["delta", "gamma"])):
        surface = _write(tmp_path / f"surface-{label}.json", _fold_surface(names))
        proc = _run("score", "--inventory", inventory, "--surface", surface, "--plan", plan_path, "--results", results)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        outs[label] = json.loads(proc.stdout)
    assert (outs["first"]["signatureAccuracy"], outs["first"]["totalDocumented"]) == (66.67, 3)
    out = outs["folded"]
    assert out["comparedNames"] == compared
    assert (out["signatureAccuracy"], [g["title"] for g in out["gapRecords"]]) == (accuracy, gaps)
    dropped = [w for w in out["warnings"] if "which is no documented signature on the source surface" in w]
    assert len(dropped) == (over_surface is None), "one warning for a mismatch given twice"
    if over_surface:
        assert out["gapRecords"] == outs["first"]["gapRecords"], "the gap is the one the first surface gives"
        assert out["gapRecords"][0]["severity"] == "Critical"


# The two files of 1406r0-fold-1 and 1406r0-fold-3: create_app's body returns a dict at line 9 whatever its
# annotation says, and `alpha` has two records in src/a.py and a form that cites a body in src/c.py (no alpha there).
WIRE = ("def connect(url: str) -> int:\n    return 1\n\n\ndef create_app(name: str) -> None:\n    def health(x):\n"
        "        return x\n    app = {'h': health}\n    return app\n\n\ndef teardown(app: dict) -> int:\n    return 0\n")
CREATE_APP = {"name": "create_app", "kind": "function", "params": "name: str", "return_type": "dict",
              "description": "app", "at": "SKILL.md:3"}
CONTRADICTED_APP = {"name": "create_app", "line": 5, "source_sig": "(name: str) -> None",
                    "documented_sig": "(name: str) -> dict", "issue": "annotated None",
                    "difference": "annotation-contradicted", "evidence_line": 9}
ALPHA_CITES_C = "# Demo\n\n- `alpha(x: int) -> int` [AST:src/c.py:L3]\n"
WRONG_ALPHA = {"name": "alpha", "line": 10, "source_sig": "(x: str) -> int", "documented_sig": "(x: int) -> int",
               "issue": "x is a str"}


def _at(name: str, file: str, line: int) -> dict:
    return {"name": name, "kind": "function", "file": file, "line": line, "signatureLine": None}


APP_AT = [_at("create_app", "wire.py", 5), _at("teardown", "wire.py", 12)]
ALPHA_AT = [_at("alpha", "src/a.py", 10), _at("alpha", "src/a.py", 20), _at("outer", "src/c.py", 1)]
# {id: (the entry, its SKILL.md, the first surface, the rebuilt one, the mismatch, the gap's severity and source)}
KEPT = {
    "D-the-map-holds-a-nested-name": (CREATE_APP, None, APP_AT,
                                      [_at("health", "wire.py", 6), _at("teardown", "wire.py", 12)],
                                      CONTRADICTED_APP, ("Info", "wire.py:5")),
    "G-the-map-line-of-another-name-drifted": (CREATE_APP, None, APP_AT, [_at("teardown", "wire.py", 8)],
                                               CONTRADICTED_APP, ("Info", "wire.py:5")),
    "C-the-judge-gives-the-return-line": (CREATE_APP, None, APP_AT, [_at("connect", "wire.py", 1)],
                                          {**CONTRADICTED_APP, "line": 9}, ("Info", "wire.py:9")),
    "23b-no-file-named": (FOLD_FORMS[0], ALPHA_CITES_C, ALPHA_AT, ALPHA_AT[2:], WRONG_ALPHA,
                          ("Critical", "src/a.py:10")),
    "23c-a-file-nothing-offered": (FOLD_FORMS[0], ALPHA_CITES_C, ALPHA_AT, ALPHA_AT[2:],
                                   {**WRONG_ALPHA, "line": 7, "file": "src/zzz.py"}, ("Critical", "src/a.py:10")),
    "21c-evidence-in-an-undocumented-neighbour": (CREATE_APP, None, APP_AT, [_at("connect", "wire.py", 1)],
                                                  {**CONTRADICTED_APP, "evidence_line": 13},
                                                  ("Critical", "wire.py:5")),
    # A name's record stands before its internal declaration of the same name, as on the first surface.
    "an-internal-namesake-above": (CREATE_APP, None, [*APP_AT, {**_at("create_app", "wire.py", 2), "internal": True}],
                                   [_at("connect", "wire.py", 1)], {**CONTRADICTED_APP, "line": 4},
                                   ("Info", "wire.py:4")),
    "evidence-in-an-internal-namesake": (
        CREATE_APP, None, [APP_AT[0], {**_at("create_app", "wire.py", 12), "internal": True}],
        [_at("connect", "wire.py", 1)], {**CONTRADICTED_APP, "line": 12, "evidence_line": 13},
        ("Critical", "wire.py:12")),
    # A documented extra, which only `internalDeclarations` holds: its line there corrects the judge's return line.
    "an-extra-only-internal": (CREATE_APP, None, [{**APP_AT[0], "internal": True}, APP_AT[1]],
                               [_at("connect", "wire.py", 1)], {**CONTRADICTED_APP, "line": 9},
                               ("Info", "wire.py:9")),
}


# No check holds the line of an undocumented neighbour or an internal namesake, so these two need a plan over a surface
# marked for a rebuild.
@pytest.mark.parametrize("case, marked", [(case, marked) for case in KEPT for marked in (True, False)
                                          if marked or not case.startswith(("21c", "evidence-in-an-internal"))])
def test_a_name_the_fold_drops_is_graded_where_its_judge_read_it(tmp_path, case, marked):
    """1406r0-fold-1, 1406r0-fold-3: a name kept after the fold was graded against the rebuilt surface's lines, which
    are the map's. A nested name or a drifted line inside the body turned a correct skill's Info into a Critical gap,
    and other gaps cited the wrong file or line, or fell from Critical to Info. Its declaration and the next one are
    the plan's: each check's line and its candidates', and, over a surface marked for a rebuild (`denominator.rebuild`),
    each declaration that surface records (`declarations`), an undocumented neighbour's included, which no check
    holds, its internal ones marked so. So both surfaces give one result."""
    entry, skill, first, folded, mismatch, gap = KEPT[case]
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "wire.py").write_text(WIRE, encoding="utf-8")
    inventory = _write(tmp_path / "inventory.json", {"exports": [entry], "cross_check_mismatches": []})
    both = [{**_fold_surface([]), "exports": [r for r in records if "internal" not in r],
             "internalDeclarations": [{k: v for k, v in r.items() if k != "internal"} for r in records
                                      if "internal" in r],
             "sets": {"all": sorted({r["name"] for r in records if "internal" not in r})},
             "denominator": {"rebuild": rebuild if marked else None}}
            for records, rebuild in ((first, "provenance-fold"), (folded, None))]
    args = []
    if skill:
        (tmp_path / "skill").mkdir()
        (tmp_path / "skill" / "SKILL.md").write_text(skill, encoding="utf-8")
        args = ["--skill-dir", tmp_path / "skill"]
    surfaces = [_write(tmp_path / f"surface-{n}.json", surface) for n, surface in enumerate(both)]
    plan = json.loads(_run("plan", "--inventory", inventory, "--surface", surfaces[0], *args).stdout)
    assert ("declarations" in plan) is marked
    if marked:
        assert plan.pop("declarations") == [{key: r[key] for key in ("name", "file", "line", "internal") if key in r}
                                            for r in sorted(first, key=lambda r: "internal" in r)]
        bare = _write(tmp_path / "bare.json", {k: v for k, v in both[0].items() if k != "denominator"})
        assert plan == json.loads(_run("plan", "--inventory", inventory, "--surface", bare, *args).stdout), "no more"
        plan = json.loads(_run("plan", "--inventory", inventory, "--surface", surfaces[0], *args).stdout)
    plan_path = _write(tmp_path / "plan.json", plan)
    results = _write(tmp_path / "s.txt", json.dumps([
        {"file": group["file"], "signature_mismatches": [mismatch] if group["checks"][0]["name"] == entry["name"] else []}
        for group in plan["files"]]))
    outs = []
    for surface in surfaces:
        proc = _run("score", "--inventory", inventory, "--surface", surface, "--plan", plan_path, "--source-root",
                    tmp_path / "src", "--results", results)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        outs.append(json.loads(proc.stdout))
    for out in outs:
        assert [(g["severity"], g["source"]) for g in out["gapRecords"]] == [gap]
        assert out["signatureAccuracy"] == (0 if gap[0] == "Critical" else 100)
    for key in ("gapRecords", "mismatches", "comparedNames", "warnings"):
        assert outs[0][key] == outs[1][key], key


@pytest.mark.parametrize("entry, records, rebuild, older, gaps", [
    (CREATE_APP, [APP_AT[0], _at("health", "wire.py", 6), APP_AT[1]], "provenance-fold", False, ["Info", "Info"]),
    (CREATE_APP, [APP_AT[0], _at("health", "wire.py", 6), APP_AT[1]], "provenance-fold", True, ["Info", "Critical"]),
    (CREATE_APP, [APP_AT[0], _at("health", "wire.py", 6), APP_AT[1]], None, False, ["Info", "Critical"]),
    (CREATE_APP, [APP_AT[0]], "provenance-fold", False, ["Info", "Info"]),
    (CREATE_APP, [_at("create_app", "wire.py", 10), APP_AT[1]], "provenance-fold", False, ["Info", "Info"]),
], ids=["a-name-nested-in-its-body", "an-older-plan", "a-plan-over-no-rebuilt-surface", "nothing-nested",
        "a-map-with-its-own-line-for-it"])
def test_a_contradicted_annotation_holds_at_the_lines_its_judge_read(tmp_path, entry, records, rebuild, older, gaps):
    """1406r1-graded-1, case F: the provenance fold rebuilt surface.json after the plan, with `health`, a function
    nested in create_app's body, at line 6. `create_app` is still on the surface, so its annotation-contradicted
    mismatch was checked at the rebuilt lines alone: its evidence, at line 9, came after the next declaration, and
    the Info became a Critical that failed a correct skill. The fact now holds when it does at the rebuilt surface's
    lines or at the plan's `declarations`, the lines the judge read. A plan with none is read as before."""
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "wire.py").write_text(WIRE, encoding="utf-8")
    inventory = _write(tmp_path / "inventory.json", {"exports": [entry], "cross_check_mismatches": []})
    results = _write(tmp_path / "s.txt", json.dumps([{"file": "wire.py", "signature_mismatches": [CONTRADICTED_APP]}]))
    plan, got = tmp_path / "plan.json", []
    for held, mark in ((APP_AT, rebuild), (records, None)):
        surface = _write(tmp_path / "surface.json", {**_fold_surface([]), "exports": held, "sets": {
            "all": sorted(r["name"] for r in held)}, "denominator": {"rebuild": mark}})
        if not got:
            assert _run("plan", "--inventory", inventory, "--surface", surface, "--output", plan).returncode == 0
            if older:
                _write(plan, {k: v for k, v in json.loads(plan.read_bytes()).items() if k != "declarations"})
        out = json.loads(_run("score", "--inventory", inventory, "--surface", surface, "--plan", plan, "--source-root",
                              tmp_path / "src", "--results", results).stdout)
        assert [g["source"] for g in out["gapRecords"]] == ["wire.py:5"]
        got += [g["severity"] for g in out["gapRecords"]]
        assert out["signatureAccuracy"] == (100 if got[-1] == "Info" else 0)
    assert got == gaps


@pytest.mark.parametrize("planned, rebuilt, evidence, cited, rooted, gaps", [
    (APP_AT, [_at("health", "wire.py", 6)], 9, " [AST:wire.py:L5]", True, ["Info", "Info"]),
    (APP_AT, [_at("health", "wire.py", 6)], 13, "", True, ["Critical", "Critical"]),
    (APP_AT[:1], [APP_AT[1]], 13, "", True, ["Info", "Critical"]),
    (APP_AT[:1], [_at("health", "wire.py", 6), APP_AT[1]], 13, "", True, ["Info", "Critical"]),
    (APP_AT[:1], [APP_AT[1]], 9, "", True, ["Info", "Info"]),
    (APP_AT, [_at("health", "wire.py", 6)], 9, "", False, ["Info", "Critical"]),
    (APP_AT, [_at("health", "wire.py", 6), _at("gone", "wire.py", 99)], 9, "", True, ["Info", "Info"]),
    (APP_AT, [_at("health", "wire.py", 6)], 7, "", True, ["Info", "Critical"]),
], ids=["a-bound-form", "in-the-next-function", "in-a-function-the-fold-adds",
        "in-a-function-the-fold-adds-after-a-nested-one", "before-a-function-the-fold-adds", "with-no-source",
        "past-the-file-s-end", "in-the-nested-function"])
def test_a_contradicted_annotation_s_evidence_stays_in_its_body(tmp_path, planned, rebuilt, evidence, cited, rooted,
                                                                gaps):
    """1406r1-graded-1, what the plan's lines may not settle: an `evidence_line` in the next function is in neither
    body, and one in a function the fold adds after create_app, which the plan did not list, is that function's. Only
    a declaration nested in the body, indented deeper in the source, that has ended before the evidence line is read
    past, so with no source nothing is, and neither is `health` for its own return."""
    _write(tmp_path / "src" / "wire.py", WIRE)
    _write(tmp_path / "skill" / "SKILL.md", f"# D\n\n`create_app(name: str) -> dict`{cited}\n")
    inventory = _write(tmp_path / "inventory.json", {"exports": [CREATE_APP], "cross_check_mismatches": []})
    results = _write(tmp_path / "s.txt", json.dumps([{"file": "wire.py", "signature_mismatches": [
        {**CONTRADICTED_APP, "evidence_line": evidence}]}]))
    plan, got = str(tmp_path / "plan.json"), []
    root = ["--source-root", str(tmp_path / "src")] if rooted else []
    for held, mark in ((planned, "provenance-fold"), ([*planned, *rebuilt], None)):
        surface = _write(tmp_path / "surface.json", {**_fold_surface([]), "exports": held, "sets": {
            "all": sorted({r["name"] for r in held})}, "denominator": {"rebuild": mark}})
        if mark:
            assert _run("plan", "--inventory", inventory, "--surface", surface, "--skill-dir", str(tmp_path / "skill"),
                        "--output", plan).returncode == 0
        proc = _run("score", "--inventory", inventory, "--surface", surface, "--plan", plan, *root, "--results", results)
        assert proc.returncode == 0, proc.stderr
        got += [g["severity"] for g in json.loads(proc.stdout)["gapRecords"]]
    assert got == gaps


@pytest.mark.parametrize("file, source, nested, evidence", [
    ("app.py", "def make(a):\n    def one(x):\n        return x\n\n    def two(\n        y,\n    ):\n        return y\n"
     "    if a:\n        return {}\n", [2, 5], {3: "Critical", 8: "Critical", 10: "Info"}),
    ("app.ts", "function make(a) {\n  function one({\n    x,\n  }: Props) {\n    return x\n  }\n  return { one }\n}\n",
     [2], {5: "Critical", 7: "Info"}),
    ("flat.py", "def make(a):\n    def one(x): return x\n    return {}\n", [2], {3: "Info"}),
    ("gap.py", "def make(a):\n    def one(x):\n        y = x\n\n        return y\n    return {}\n", [2],
     {5: "Critical", 6: "Info"}),
    ("cls.py", "def make(a):\n    class One:\n        pass\n    return dict(\n        a=1)\n", [2], {4: "Info"}),
    ("beside.py", "def make(a):\n    return {}\n\ndef one(x):\n    return x\n\ndef two(y):\n    return y\n", [4],
     {2: "Info", 8: "Critical"}),
], ids=["python", "typescript", "one-line", "a-blank-line-in-it", "with-no-parameters", "one-beside-it"])
def test_a_nested_function_s_return_is_no_evidence_for_the_one_around_it(tmp_path, file, source, nested, evidence):
    """what-it-hides-3 (review of PR #1438): after the fold lists the functions nested in `make`, a `return` of one of
    them passed as `make`'s own, so a wrong return type was an Info. A nested function has ended once a line after its
    parameter list, which may take several, is indented no deeper than it; only then is a `return` `make`'s. One that
    is indented as `make` is stands beside it, and what comes after is not `make`'s."""
    _write(tmp_path / "src" / file, source)
    form = {"name": "make", "kind": "function", "params": "a", "return_type": "dict", "description": "", "at": "SKILL.md:3"}
    inventory = _write(tmp_path / "inventory.json", {"exports": [form], "cross_check_mismatches": []})
    surfaces = []
    for held, mark in (([_at("make", file, 1)], "provenance-fold"),
                       ([_at("make", file, 1), *(_at(f"in{n}", file, n) for n in nested)], None)):
        surfaces.append(_write(tmp_path / f"surface-{len(surfaces)}.json", {
            **_fold_surface([]), "exports": held, "sets": {"all": sorted(r["name"] for r in held)},
            "denominator": {"rebuild": mark}}))
    plan = str(tmp_path / "plan.json")
    assert _run("plan", "--inventory", inventory, "--surface", surfaces[0], "--output", plan).returncode == 0
    got = {}
    for line in evidence:
        results = _write(tmp_path / "s.txt", json.dumps([{"file": file, "signature_mismatches": [
            {**CONTRADICTED_APP, "name": "make", "line": 1, "source_sig": "(a) -> None", "documented_sig": "(a) -> dict",
             "evidence_line": line}]}]))
        proc = _run("score", "--inventory", inventory, "--surface", surfaces[1], "--plan", plan, "--source-root",
                    str(tmp_path / "src"), "--results", results)
        assert proc.returncode == 0, proc.stderr
        [got[line]] = [g["severity"] for g in json.loads(proc.stdout)["gapRecords"]]
    assert got == evidence


def test_a_plan_lists_the_declarations_of_the_files_its_checks_read(tmp_path):
    """1406r1-graded-3: `declarations` holds each record and internal declaration of a check's file, its candidates'
    and its bound forms', which are all score grades a kept name at, and no other file's. The written plan gives each
    one line, since the step opens that file. A surface that is not rebuilt (`rebuild` null) gets no list."""
    (tmp_path / "skill").mkdir()
    (tmp_path / "skill" / "SKILL.md").write_text(ALPHA_CITES_C, encoding="utf-8")
    read = [_at("alpha", "src/a.py", 10), _at("alpha", "./src/b.py", 20), _at("outer", "src/c.py", 1)]
    inside = [_at("near", "src/b.py", 30)]
    inventory = _write(tmp_path / "inventory.json", {"exports": [FOLD_FORMS[0]], "cross_check_mismatches": []})
    texts = {}
    for rebuild in ("provenance-fold", None):
        surface = _write(tmp_path / "surface.json", {
            **_fold_surface([]), "exports": [*read, _at("far", "src/far.py", 3)], "sets": {"all": ["alpha", "far", "outer"]},
            "internalDeclarations": [*inside, _at("hidden", "src/far.py", 9)], "denominator": {"rebuild": rebuild}})
        args = ("plan", "--inventory", inventory, "--surface", surface, "--skill-dir", tmp_path / "skill")
        assert _run(*args, "--output", tmp_path / "plan.json").returncode == 0
        texts[rebuild] = (tmp_path / "plan.json").read_text(encoding="utf-8")
        assert json.loads(texts[rebuild]) == json.loads(_run(*args).stdout)
    plan = json.loads(texts["provenance-fold"])
    listed = plan.pop("declarations")
    assert listed == [{"name": r["name"], "file": r["file"], "line": r["line"]} for r in read] + [
        {"name": "near", "file": "src/b.py", "line": 30, "internal": True}]
    rows = [line.strip().rstrip(",") for line in texts["provenance-fold"].splitlines() if line.startswith("    {\"name\"")]
    assert [json.loads(row) for row in rows] == listed
    assert json.loads(texts[None]) == plan


def test_a_fallback_plan_is_over_no_surface(tmp_path):
    """provenance-fold: the fallback scan's plan has no surface, so its judges' exports_found names stay compared."""
    inventory = _write(tmp_path / "inventory.json", {"exports": FOLD_FORMS[:1], "cross_check_mismatches": []})
    plan = json.loads(_run("plan", "--inventory", inventory).stdout)
    assert plan["overSurface"] is False and plan["files"] == []


# --------------------------------------------------------------------------
# Where a mismatch stands (signature-places)
# --------------------------------------------------------------------------

# L35: `load` declared in three files, one of them of a language whose callers pass arguments by position, and a body
# at pkg/d.py its form may cite.
LOAD_AT = [_at("load", "pkg/a.py", 12), _at("load", "pkg/b.go", 9), _at("load", "pkg/c.py", 7), _at("build", "pkg/d.py", 4)]
LOAD_FORM = {"name": "load", "kind": "function", "params": "a", "description": "Loads.", "at": "SKILL.md:3"}
IN_THE_BODY = "# D\n\n`load(a)` [SRC:pkg/d.py:L6]\n"
BOUND_TO_B = "# D\n\n`load(a)` [SRC:pkg/b.go:L9]\n\n`load` [SRC:pkg/a.py:L12] [SRC:pkg/c.py:L7]\n"


def _load_at(line: int, file: str | None = None, **more) -> dict:
    return {"name": "load", "line": line, "source_sig": "load(x)", "documented_sig": "(a)", "issue": f"line {line}",
            **({"file": file} if file else {}), **more}


@pytest.mark.parametrize("skill, mismatches, more, gaps, read_as", [
    (IN_THE_BODY, [_load_at(7)], {}, [("Critical", "pkg/c.py:7")], "pkg/c.py"),
    ("# D\n\n`load(a)`\n", [_load_at(7)], {}, [("Critical", "pkg/c.py:7")], "pkg/c.py"),
    (IN_THE_BODY, [_load_at(8)], {}, [("Critical", "pkg/d.py:8")], None),
    (IN_THE_BODY, [_load_at(7, "pkg/d.py")], {}, [("Critical", "pkg/d.py:7")], None),
    (IN_THE_BODY, [_load_at(7)], {"unrecorded": [{"name": "load", "file": "pkg/d.py", "line": 7}]},
     [("Critical", "pkg/d.py:7")], None),
    ("# D\n\n`load(a)`\n", [_load_at(12)], {}, [("Critical", "pkg/a.py:12")], None),
    ("# D\n\n`load(a)`\n", [_load_at(7), _load_at(7, "pkg/c.py", documented_sig="load(a)")], {},
     [("Critical", "pkg/a.py:7")], None),
    ("# D\n\n`load(a)`\n", [_load_at(9, difference="parameter-name")], {}, [("Low", "pkg/b.go:9")], "pkg/b.go"),
    (BOUND_TO_B, [_load_at(7)], {}, [("Critical", "pkg/b.go:9")], None),
    (BOUND_TO_B, [_load_at(9, "pkg/b.go"), _load_at(9, source_sig="load(y)")], {},
     [("Critical", "pkg/b.go:9")], None),
], ids=["a-form-bound-to-a-body", "a-form-bound-to-nothing", "no-declaration-at-the-line", "the-judge-names-the-body",
        "the-judge-found-one-at-the-line-in-the-body", "the-result-s-own-declaration", "that-file-has-its-own",
        "a-positional-language", "a-candidate-its-form-is-not-compared-with", "a-second-report-of-its-one-declaration"])
def test_a_mismatch_with_no_file_is_taken_at_the_one_declaration_offered_at_its_line(tmp_path, skill, mismatches,
                                                                                     more, gaps, read_as):
    """L35: the plan sends `load`'s check to pkg/a.py, with candidates in pkg/b.go and pkg/c.py, and the judge gives
    one result, pkg/a.py's. A mismatch it found at line 7 and gave no `file` was recorded at line 7 of the body the
    form cites, or of pkg/a.py, where no `load` stands: the gap sent its reader to a line of another function, and a
    renamed Go parameter was graded as a Python one. It is taken at pkg/c.py, the one declaration offered at that
    line, with a warning. A line no offered declaration, or the result's own, stands at moves nothing, and neither
    does one the judge lists in `unrecorded` for the body, or one beside a mismatch that names the same file. A form
    bound to one declaration is compared with no other, so its mismatch stays there, once."""
    out = _method_run(tmp_path, [LOAD_FORM], LOAD_AT, [{"file": "pkg/a.py", "signature_mismatches": mismatches, **more}],
                      tree={"SKILL.md": skill})
    assert [(g["severity"], g["source"]) for g in out["gaps"]] == gaps
    said = [w for w in out["warnings"] if "names no file: read as" in w]
    assert said == ([] if read_as is None else [
        f"pkg/a.py:{mismatches[0]['line']}: a signature mismatch for `load` names no file: read as {read_as}'s, the one "
        f"declaration offered for its form 0 at line {mismatches[0]['line']}"])


def test_a_mismatch_with_no_file_stays_where_its_result_s_file_has_the_name(tmp_path):
    """L35: the form is bound to pkg/b.go:9 and its caption offers pkg/c.py:12. pkg/a.py, whose judge gives the
    mismatch, declares `load` at line 12 too, so the line does not say pkg/c.py. A method's line is its own, in its
    class: line 9 of src/a.py is no mark of the other `Client`, declared at line 9 of src/b.py."""
    skill = "# D\n\n`load` [AST:pkg/c.py:L12]\n\n```go\nfunc load(a)\n```\n\n[AST:pkg/b.go:L9]\n\n`load` [AST:pkg/a.py:L12]\n"
    out = _method_run(tmp_path / "caption", [{**LOAD_FORM, "at": "SKILL.md:6"}],
                      [*LOAD_AT[:2], _at("load", "pkg/c.py", 12)],
                      [{"file": "pkg/a.py", "signature_mismatches": [_load_at(12)]}], tree={"SKILL.md": skill})
    assert [(g["severity"], g["source"]) for g in out["gaps"]] == [("Critical", "pkg/b.go:9")]
    method = {"name": "get", "kind": "method", "owner": "Client", "params": "url", "at": "SKILL.md:3"}
    classes = [{**_at("Client", file, line), "kind": "class"} for file, line in (("src/a.py", 5), ("src/b.py", 9))]
    wrong = {**_load_at(9), "name": "Client.get"}
    method_out = _method_run(tmp_path / "method", [method], classes, [{"file": "src/a.py", "signature_mismatches": [wrong]}],
                             tree={"SKILL.md": "# D\n\n`get(url)` reads\n"})
    assert [g["source"] for g in method_out["gaps"]] == ["src/a.py:9"]
    assert not [w for w in out["warnings"] + method_out["warnings"] if "names no file: read as" in w]


def test_a_line_two_offered_declarations_stand_at_names_no_file(tmp_path):
    """L35: two candidates at one line say nothing of the file, so the mismatch stays in its result's."""
    out = _method_run(tmp_path, [LOAD_FORM], [*LOAD_AT, _at("load", "pkg/e.py", 7)],
                      [{"file": "pkg/a.py", "signature_mismatches": [_load_at(7)]}], tree={"SKILL.md": "# D\n\n`load(a)`\n"})
    assert [g["source"] for g in out["gaps"]] == ["pkg/a.py:7"]


@pytest.mark.parametrize("exports, mismatches, gaps", [
    ([_at("load", "pkg/a.go", 12), _at("load", "pkg/c.go", 7), _at("load", "pkg/e.go", 7)],
     [(12, None, ""), (7, None, ""), (7, "parameter-name", "load(y)")], [("Low", "pkg/a.go:7")]),
    ([_at("load", "pkg/a.go", 12), _at("load", "pkg/c.go", 7)],
     [(12, "parameter-name", ""), (7, None, ""), (7, None, "load(y)")], [("Low", "pkg/a.go:12")]),
    ([_at("load", "pkg/a.go", 12)], [(12, None, ""), (12, "parameter-name", "load(y)")], [("Critical", "pkg/a.go:12")]),
], ids=["two-files-hold-the-line", "one-file-holds-it", "one-declaration-reported-twice"])
def test_a_mismatch_of_another_declaration_is_no_second_report_of_the_one_it_stands_at(tmp_path, exports, mismatches,
                                                                                      gaps):
    """L35: a declaration reported twice keeps its most severe grade. Two mismatches with no `file` at line 7, where
    pkg/c.go and pkg/e.go both declare `load`, are no such pair, though both stay in pkg/a.go's result: the least
    severe stands, as it does when the judge names the files. One declaration reported twice is graded as before."""
    reported = [{**_load_at(line, **({"difference": tag} if tag else {})), **({"source_sig": source} if source else {})}
                for line, tag, source in mismatches]
    out = _method_run(tmp_path, [LOAD_FORM], exports, [{"file": "pkg/a.go", "signature_mismatches": reported}],
                      tree={"SKILL.md": "# D\n\n`load(a)`\n"})
    assert [(g["severity"], g["source"]) for g in out["gaps"]] == gaps


def test_one_declaration_the_judge_names_twice_keeps_its_most_severe_grade(tmp_path):
    """The other side of the test above: the judge names pkg/c.go in both mismatches at line 7, so they are two reports
    of one declaration, in two texts, and the Critical one is its grade, however many declarations were offered."""
    out = _method_run(tmp_path, [LOAD_FORM], [_at("load", "pkg/a.go", 12), _at("load", "pkg/c.go", 7)], [
        {"file": "pkg/a.go", "signature_mismatches": [
            _load_at(12, "pkg/a.go"), _load_at(7, "pkg/c.go"),
            _load_at(7, "pkg/c.go", difference="parameter-name", source_sig="load(y)")]}],
        tree={"SKILL.md": "# D\n\n`load(a)`\n"})
    assert [(g["severity"], g["source"]) for g in out["gaps"]] == [("Critical", "pkg/a.go:12")]


def test_two_lines_in_a_typed_pair_are_two_declarations(tmp_path):
    """The form is bound to lib/index.js:4 and the declaration file that types it. The judge gives both mismatches with
    no file and one `source_sig`, the second a line off, so both are recorded at lib/index.js:4. Their own lines tell
    them apart, and the least severe stands. One key for the two kept the Critical one."""
    exports = [_at("load", "lib/index.js", 4), _at("load", "lib/index.d.ts", 20)]
    out = _method_run(tmp_path, [LOAD_FORM], exports, [{"file": "lib/index.js", "signature_mismatches": [
        _load_at(4, difference="parameter-name"), _load_at(21)]}],
        tree={"SKILL.md": "# D\n\n`load(a)` [SRC:lib/index.js:L4]\n"})
    assert [(g["severity"], g["source"]) for g in out["gaps"]] == [("Low", "lib/index.js:4")]


def test_two_contradicted_annotations_at_one_line_are_two_declarations(tmp_path):
    """a.py and b.py both declare `make` at line 1, annotated None, and return a dict, at line 3 and at line 2. The
    judge gives both with no file, in one text. Only the evidence line tells them apart: line 2 of a.py returns
    nothing, so under one key the mismatch of b.py made a Critical of the Info that a.py's body proves."""
    _write(tmp_path / "src" / "a.py", "def make(a) -> None:\n    b = {}\n    return b\n")
    _write(tmp_path / "src" / "b.py", "def make(a) -> None:\n    return {}\n")
    form = {"name": "make", "kind": "function", "params": "a", "return_type": "dict", "description": "", "at": "SKILL.md:3"}
    inventory = _write(tmp_path / "inventory.json", {"exports": [form], "cross_check_mismatches": []})
    surface = _write(tmp_path / "surface.json", {"exports": [_at("make", "a.py", 1), _at("make", "b.py", 1)],
                                                 "sets": {"all": ["make"]}})
    plan = str(tmp_path / "plan.json")
    assert _run("plan", "--inventory", inventory, "--surface", surface, "--output", plan).returncode == 0
    results = _write(tmp_path / "s.txt", json.dumps([{"file": "a.py", "signature_mismatches": [
        {**CONTRADICTED_APP, "name": "make", "line": 1, "source_sig": "(a) -> None", "documented_sig": "(a) -> dict",
         "evidence_line": line} for line in (3, 2)]}]))
    proc = _run("score", "--inventory", inventory, "--surface", surface, "--plan", plan, "--source-root",
                str(tmp_path / "src"), "--results", results)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads(proc.stdout)
    assert [(g["severity"], g["source"]) for g in out["gapRecords"]] == [("Info", "a.py:1")]
    assert out["signatureAccuracy"] == 100


def test_another_form_s_mismatch_in_a_file_leaves_this_one_s_line_its_meaning(tmp_path):
    """L35: the judge names pkg/b.go for the first form and leaves the file out for the second, compared with pkg/a.go
    and pkg/b.go as well. The second form's line 9 is still pkg/b.go's."""
    forms = [{**LOAD_FORM, "params": "p"}, {**LOAD_FORM, "params": "q", "at": "SKILL.md:4"}]
    exports = [_at("load", "pkg/a.go", 12), _at("load", "pkg/b.go", 9)]
    found = [_load_at(9, "pkg/b.go", documented_sig="(p)", form=0), _load_at(12, documented_sig="(p)", form=0),
             _load_at(12, documented_sig="(q)", form=1, difference="parameter-name"),
             _load_at(9, documented_sig="(q)", form=1)]
    out = _method_run(tmp_path, forms, exports, [{"file": "pkg/a.go", "signature_mismatches": found}],
                      tree={"SKILL.md": "# D\n\n- `load(p)`\n- `load(q)`\n"})
    assert [(g["severity"], g["source"], g["title"][-13:]) for g in out["gaps"]] == [
        ("Critical", "pkg/a.go:12", "(form 1 of 2)"), ("Low", "pkg/a.go:12", "(form 2 of 2)")]
    assert [w for w in out["warnings"] if "names no file: read as" in w] == [
        "pkg/a.go:9: a signature mismatch for `load` names no file: read as pkg/b.go's, the one declaration offered for "
        "its form 1 at line 9"]


def test_a_renamed_parameter_low_at_its_form_s_declaration_stays_there(tmp_path):
    """L35, only adds: the form is bound to pkg/b.go:9, where a renamed parameter is Low, and its caption offers
    pkg/c.py:7, where it is Critical. The judge of pkg/a.py gives line 7 and no `file`: the gap stays at pkg/b.go."""
    skill = "# D\n\n`load` [AST:pkg/c.py:L7]\n\n```go\nfunc load(a)\n```\n\n[AST:pkg/b.go:L9]\n\n`load` [AST:pkg/a.py:L12]\n"
    out = _method_run(tmp_path, [{**LOAD_FORM, "at": "SKILL.md:6"}], LOAD_AT, [
        {"file": "pkg/a.py", "signature_mismatches": [_load_at(7, difference="parameter-name")]}],
        tree={"SKILL.md": skill})
    assert [(g["severity"], g["source"]) for g in out["gaps"]] == [("Low", "pkg/b.go:9")]


def test_a_caption_s_two_declarations_each_take_their_own_mismatch_with_no_file(tmp_path):
    """The second half of only-adds-4 (#1424): the form is bound to pkg/b.go:9, and its caption offers pkg/a.py:12
    beside it. The judge of pkg/a.py compared it with both and gave neither mismatch a `file`, so both were taken at
    pkg/a.py, where a renamed parameter is Critical, though in the Go function its form is bound to it is Low. Each
    now stands at its own declaration, and the least severe one is kept."""
    skill = "# D\n\n`load` [AST:pkg/a.py:L12]\n\n```go\nfunc load(a)\n```\n\n[AST:pkg/b.go:L9]\n"
    renamed = [_load_at(line, difference="parameter-name") for line in (12, 9)]
    out = _method_run(tmp_path, [{**LOAD_FORM, "at": "SKILL.md:6"}], LOAD_AT[:2],
                      [{"file": "pkg/a.py", "signature_mismatches": renamed}, {"file": "pkg/b.go", "signature_mismatches": []}],
                      tree={"SKILL.md": skill})
    assert [(g["severity"], g["source"]) for g in out["gaps"]] == [("Low", "pkg/b.go:9")]
    assert out["signatureAccuracy"] == 100


@pytest.mark.parametrize("a_line, gap", [(9, ("Info", "pkg/c.py:9")), (None, ("Critical", "pkg/a.py:9"))],
                         ids=["the-body-line-holds-there", "it-does-not"])
def test_a_mismatch_with_no_file_never_gets_worse_where_its_line_puts_it(tmp_path, a_line, gap):
    """L35, only adds: a renamed parameter Low in pkg/b.go stays there though its line is pkg/c.py's, where it would
    be Critical, and an annotation-contradicted mismatch moves only to a file whose body holds its evidence line."""
    skill = {"SKILL.md": "# D\n\n`load(a)`\n"}
    out = _method_run(tmp_path / "low", [LOAD_FORM], [_at("load", "pkg/b.go", 9), _at("load", "pkg/c.py", 7)],
                      [{"file": "pkg/b.go", "signature_mismatches": [_load_at(7, difference="parameter-name")]}], tree=skill)
    assert [(g["severity"], g["source"]) for g in out["gaps"]] == [("Low", "pkg/b.go:7")]
    body = "def load(a: int) -> str:\n    return 1\n" if a_line else "def load(a: int) -> str:\n    pass\n"
    _write(tmp_path / "src" / "pkg" / "c.py", "\n" * 8 + body)
    _write(tmp_path / "src" / "pkg" / "a.py", "\n" * 11 + "def load(a: int) -> str:\n    pass\n")
    records = [_at("load", "pkg/a.py", 12), _at("load", "pkg/c.py", 9)]
    form = {**LOAD_FORM, "params": "a: int", "return_type": "int"}
    _write(tmp_path / "skill" / "SKILL.md", skill["SKILL.md"])
    inventory = _write(tmp_path / "inventory.json", {"exports": [form], "cross_check_mismatches": []})
    surface = _write(tmp_path / "surface.json", {"exports": records, "sets": {"all": ["load"]}})
    plan = tmp_path / "plan.json"
    assert _run("plan", "--inventory", inventory, "--surface", surface, "--skill-dir", tmp_path / "skill", "--output",
                plan).returncode == 0
    entry = {**_load_at(9, difference="annotation-contradicted", evidence_line=10), "source_sig": "(a: int) -> str",
             "documented_sig": "(a: int) -> int"}
    results = _write(tmp_path / "s.txt", json.dumps([{"file": "pkg/a.py", "signature_mismatches": [entry]}]))
    out = json.loads(_run("score", "--inventory", inventory, "--surface", surface, "--plan", plan, "--source-root",
                          tmp_path / "src", "--results", results).stdout)
    assert [(g["severity"], g["source"]) for g in out["gapRecords"]] == [gap]


def test_two_results_that_give_one_line_move_neither_mismatch(tmp_path):
    """only-adds-5: two result objects each give a mismatch at line 9 with no `file`. One declaration cannot be both,
    so neither is read as pkg/b.go's, the one offered at that line, and the least severe stands where it was given,
    also when both results are for one file. Nor is one when the result of pkg/b.go gives a mismatch of its own, at
    whatever line."""
    exports = [_at("load", "pkg/a.go", 12), _at("load", "pkg/b.go", 9), _at("load", "pkg/c.go", 20)]
    renamed = _load_at(9, difference="parameter-name", source_sig="load(y)")
    for file in ("pkg/a.go", "pkg/c.go"):
        out = _method_run(tmp_path, [LOAD_FORM], exports, [
            {"file": "pkg/a.go", "signature_mismatches": [_load_at(9)]},
            {"file": file, "signature_mismatches": [renamed]}], tree={"SKILL.md": "# D\n\n`load(a)`\n"})
        assert [(g["severity"], g["source"]) for g in out["gaps"]] == [("Low", f"{file}:9")]
        assert not [w for w in out["warnings"] if "names no file: read as" in w]
    beside = _method_run(tmp_path, [LOAD_FORM], exports, [
        {"file": "pkg/a.go", "signature_mismatches": [_load_at(9)]},
        {"file": "pkg/b.go", "signature_mismatches": [_load_at(10)]}], tree={"SKILL.md": "# D\n\n`load(a)`\n"})
    assert [(g["severity"], g["source"]) for g in beside["gaps"]] == [("Critical", "pkg/a.go:9")]
    assert not [w for w in beside["warnings"] if "names no file: read as" in w]


@pytest.mark.parametrize("folder, marked", [("dist", True), ("types", False)])
@pytest.mark.parametrize("cite", ["", " [SRC:lib/app.js:L14]"], ids=["uncited", "cites-a-caller"])
@pytest.mark.parametrize("named, dts_line", [(True, 3), (False, 3), (False, 4)],
                         ids=["files-named", "no-file", "no-file-at-one-line"])
def test_a_form_that_cites_a_caller_has_one_gap_at_the_check_s_declarations(tmp_path, folder, marked, cite, named,
                                                                            dts_line):
    """only-adds-1 (review of PR #1438): `uid(size)` cites the place that calls `uid`, a body that declares none, so the
    judge compares it with the check's declarations, two JavaScript ones and the declaration file the map cites in
    dist/ (or one in types/, which 14.1.6 offers too and got wrong). Each mismatch there was a gap of its own: the form
    is Low against the JavaScript, and the declaration file it differs from more was a Critical beside it. The least
    severe stands, as for the same form with no citation."""
    typed = {**_at("uid", f"{folder}/index.d.ts", dts_line), **({"cited": True} if marked else {})}
    js = [_at("uid", "lib/index.js", 4), _at("uid", "lib/secure.js", 6), _at("app", "lib/app.js", 10)]
    form = {"name": "uid", "kind": "function", "params": "size: number", "return_type": "string", "description": "",
            "at": "SKILL.md:3"}
    _write(tmp_path / "skill" / "SKILL.md", f"# D\n\n`uid(size: number): string` makes an id{cite}\n")
    inventory = _write(tmp_path / "inventory.json", {"exports": [form], "cross_check_mismatches": []})
    surface = _write(tmp_path / "surface.json", {"exports": js, "sets": {"all": ["app", "uid"]}, "otherDeclarations": [typed],
                                                 "internalDeclarations": []})
    plan = str(tmp_path / "plan.json")
    assert _run("plan", "--inventory", inventory, "--surface", surface, "--skill-dir", str(tmp_path / "skill"), "--output",
                plan).returncode == 0
    found = [{"name": "uid", "line": r["line"], "documented_sig": "uid(size: number): string", "issue": "differs",
              "source_sig": sig, **({"file": r["file"]} if named else {}), **tag}
             for r, sig, tag in ((js[0], "uid(len)", {"difference": "parameter-name"}),
                                 (js[1], "uid(n)", {"difference": "parameter-name"}),
                                 (typed, "uid(length: number, prefix: string): string", {}))]
    results = _write(tmp_path / "s.txt", json.dumps([{"file": "lib/index.js", "signature_mismatches": found}]))
    proc = _run("score", "--inventory", inventory, "--surface", surface, "--plan", plan, "--results", results)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads(proc.stdout)
    assert [(g["severity"], g["source"]) for g in out["gapRecords"]] == [("Low", "lib/index.js:4")]
    assert out["signatureAccuracy"] == 100


@pytest.mark.parametrize("line, tag, gap", [
    (7, None, ("Critical", "pkg/c.py:7")), (8, None, ("Critical", "pkg/c.py:8")),
    (7, "parameter-name", ("Critical", "pkg/c.py:7")), (8, "parameter-name", ("Low", "pkg/d.go:8")),
], ids=["at-its-line", "a-line-off", "renamed-at-its-line", "renamed-a-line-off"])
def test_a_result_for_a_candidate_s_file_is_that_candidate_s(tmp_path, line, tag, gap):
    """only-adds-1: the judge of a form that cites a caller gives pkg/c.py, a candidate, a result object of its own and
    names no `file` in it. The mismatch was recorded in the body the form cites. It is the candidate's, at whatever
    line. One off its line that would be graded worse in pkg/c.py than in the body, a renamed parameter, stays in the
    body, where 14.1.6 records it."""
    exports = [*LOAD_AT[:3], _at("build", "pkg/d.go", 4)]
    out = _method_run(tmp_path, [LOAD_FORM], exports, [
        {"file": "pkg/a.py", "signature_mismatches": []},
        {"file": "pkg/c.py", "signature_mismatches": [_load_at(line, **({"difference": tag} if tag else {}))]}],
        tree={"SKILL.md": IN_THE_BODY.replace("d.py", "d.go")})
    assert [(g["severity"], g["source"]) for g in out["gaps"]] == [gap]


@pytest.mark.parametrize("stray, other, gap", [
    ("Low", "Critical", ("Low", "pkg/d.go:8")), ("Low", "Low", ("Low", "pkg/b.go:9")),
    ("Critical", "Critical", ("Critical", "pkg/b.go:9")), ("Critical", "Low", ("Low", "pkg/b.go:9")),
])
def test_a_mismatch_recorded_in_the_body_for_want_of_a_file_can_be_the_check_s_own(tmp_path, stray, other, gap):
    """only-adds-1, found by the generator: the judge names no file for a declaration of the check and is off by a few
    lines, so the mismatch is recorded in the body the form cites, as on 14.1.6. Either of the two can be at one that
    14.1.6 does not offer (a declaration file in dist/ the map cites), and stood as a Critical of its own beside the
    Low the form has there. The judge compares a form with the body or with the check's declarations, never with both,
    so the two are one gap, the least severe."""
    tag = {"Low": {"difference": "parameter-name"}, "Critical": {}}
    exports = [_at("load", "pkg/a.go", 12), _at("load", "pkg/b.go", 9), _at("build", "pkg/d.go", 4)]
    out = _method_run(tmp_path, [LOAD_FORM], exports, [
        {"file": "pkg/a.go", "signature_mismatches": [_load_at(8, **tag[stray])]},
        {"file": "pkg/b.go", "signature_mismatches": [_load_at(9, "pkg/b.go", **tag[other])]}],
        tree={"SKILL.md": IN_THE_BODY.replace("d.py", "d.go")})
    assert [(g["severity"], g["source"]) for g in out["gaps"]] == [gap]


@pytest.mark.parametrize("second", [8, 10], ids=["one-line", "two-lines"])
def test_two_mismatches_recorded_in_the_body_for_want_of_a_file_are_one_gap(tmp_path, second):
    """only-adds-1: as above, with no `file` in either mismatch and both lines off. The Critical one can be at a
    declaration 14.1.6 does not offer, so it does not stand beside the Low one, nor take its place at one line."""
    exports = [_at("load", "pkg/a.go", 12), _at("load", "pkg/b.go", 9), _at("build", "pkg/d.go", 4)]
    out = _method_run(tmp_path, [LOAD_FORM], exports, [{"file": "pkg/a.go", "signature_mismatches": [
        _load_at(8, difference="parameter-name"), _load_at(second, source_sig="load(x, y)")]}],
        tree={"SKILL.md": IN_THE_BODY.replace("d.py", "d.go")})
    assert [(g["severity"], g["source"]) for g in out["gaps"]] == [("Low", "pkg/d.go:8")]


@pytest.mark.parametrize("off, listed, gaps", [
    (0, [6, 8], [("Critical", "pkg/d.go:6"), ("Low", "pkg/d.go:8")]),
    (0, [], [("Low", "pkg/d.go:8")]), (1, [6, 8], [("Low", "pkg/d.go:9")]),
], ids=["at-the-lines-it-lists", "none-listed", "a-line-off"])
def test_a_body_that_declares_the_name_twice_keeps_both_mismatches_at_the_lines_listed(tmp_path, off, listed, gaps):
    """The body the form cites declares `load` twice, the form is wrong for the first and has another parameter name
    than the second, and the judge gives both mismatches with no file. Each is at a line where it lists a declaration
    it found in that body, so each stands, as on 14.1.6. With none listed, or with the lines off, they can be at two
    of the check's declarations, and the closest stands."""
    exports = [_at("load", "pkg/a.go", 32), _at("load", "pkg/b.go", 49), _at("build", "pkg/d.go", 4)]
    out = _method_run(tmp_path, [LOAD_FORM], exports, [{"file": "pkg/a.go", "signature_mismatches": [
        _load_at(6 + off, source_sig="load(x, y)"), _load_at(8 + off, difference="parameter-name")],
        "unrecorded": [{"name": "load", "file": "./pkg/d.go", "line": n} for n in listed]}],
        tree={"SKILL.md": IN_THE_BODY.replace("d.py", "d.go")})
    assert [(g["severity"], g["source"]) for g in out["gaps"]] == gaps


def test_a_mismatch_in_the_result_for_the_cited_file_is_the_body_s_with_no_file_and_none_listed(tmp_path):
    """pkg/d.go has a check of its own, `build`, so its judge gives a result for it, and puts there what it found in
    the body `load(a)` cites, with no file and nothing in `unrecorded`. The result's file says where it was found: it
    stands beside the Low at the check's declaration, as on 14.1.6."""
    exports = [_at("load", "pkg/a.go", 32), _at("load", "pkg/b.go", 49), _at("build", "pkg/d.go", 4)]
    build = {"name": "build", "kind": "function", "params": "q", "description": "Builds.", "at": "SKILL.md:5"}
    out = _method_run(tmp_path, [LOAD_FORM, build], exports, [
        {"file": "pkg/a.go", "signature_mismatches": [_load_at(49, "pkg/b.go", difference="parameter-name")]},
        {"file": "pkg/d.go", "signature_mismatches": [_load_at(7, source_sig="load(x, y)")]}],
        tree={"SKILL.md": "# D\n\n`load(a)` [SRC:pkg/d.go:L6]\n\n`build(q)`\n"})
    assert [(g["severity"], g["source"]) for g in out["gaps"]] == [("Low", "pkg/b.go:49"), ("Critical", "pkg/d.go:7")]


@pytest.mark.parametrize("listed, named, gaps", [
    ([8], True, [("Low", "pkg/b.go:49"), ("Critical", "pkg/d.go:8")]), ([], True, [("Low", "pkg/b.go:49")]),
    ([6], False, [("Critical", "pkg/b.go:8")]),
], ids=["listed", "none-listed", "another-line-listed"])
def test_a_mismatch_at_a_listed_line_stands_in_the_result_for_a_candidate_s_file_too(tmp_path, listed, named, gaps):
    """Re-check of PR #1438, case H3b: the judge lists a declaration it found at line 8 of the body `load(a)` cites and
    gives its mismatch, with no file, in the result for pkg/b.go, a candidate. It was taken as pkg/b.go's, so the Low
    there took the place of the Critical 14.1.6 gives. The line it lists says where the mismatch is; one at any other
    line is the candidate's."""
    exports = [_at("load", "pkg/a.go", 32), _at("load", "pkg/b.go", 49), _at("build", "pkg/d.go", 4)]
    out = _method_run(tmp_path, [LOAD_FORM], exports, [
        {"file": "pkg/a.go", "signature_mismatches": [_load_at(49, "pkg/b.go", difference="parameter-name")][:named],
         "unrecorded": [{"name": "load", "file": "pkg/d.go", "line": n} for n in listed]},
        {"file": "pkg/b.go", "signature_mismatches": [_load_at(8, source_sig="load(x, y)")]}],
        tree={"SKILL.md": IN_THE_BODY.replace("d.py", "d.go")})
    assert [(g["severity"], g["source"]) for g in out["gaps"]] == gaps


@pytest.mark.parametrize("apart", [False, True], ids=["in-the-check-s-result", "in-a-candidate-s-result"])
def test_a_line_listed_in_the_body_of_another_form_says_nothing_of_this_one(tmp_path, apart):
    """`load(a)` cites a call in pkg/d.go and `load(b, c)` a body in pkg/e.go that declares `load` at line 8. The judge
    gives the first form's mismatch at line 8 with no file: that line is listed in the other form's body, so the
    mismatch can still be the check's own, and the closest stands. In the result for a candidate's file, the warning
    says it was taken there."""
    exports = [_at("load", "pkg/a.go", 32), _at("load", "pkg/b.go", 49), _at("build", "pkg/d.go", 4),
               _at("make", "pkg/e.go", 4)]
    bad, low = _load_at(8, source_sig="load(x, y)"), _load_at(49, "pkg/b.go", difference="parameter-name")
    listed = {"unrecorded": [{"name": "load", "file": "pkg/e.go", "line": 8}]}
    results = ([{"file": "pkg/a.go", "signature_mismatches": [low], **listed},
                {"file": "pkg/b.go", "signature_mismatches": [bad]}] if apart
               else [{"file": "pkg/a.go", "signature_mismatches": [bad, low], **listed}])
    out = _method_run(tmp_path, [LOAD_FORM, {**LOAD_FORM, "params": "b, c", "at": "SKILL.md:5"}], exports, results,
                      tree={"SKILL.md": "# D\n\n`load(a)` [SRC:pkg/d.go:L6]\n\n`load(b, c)` [SRC:pkg/e.go:L9]\n"})
    assert [(g["severity"], g["source"]) for g in out["gaps"]] == [("Low", "pkg/b.go:49")]
    bound = "its form 0 is bound to an unrecorded declaration in the body at pkg/d.go:4"
    taken = (f"a signature mismatch for `load` names `pkg/b.go`, though {bound}: taken at `pkg/b.go`, as for a body "
             "that declares no `load`")
    assert [w for w in out["warnings"] if bound in w] == (
        [f"pkg/a.go:49: {taken}", f"pkg/b.go:8: {taken}"] if apart else
        [f"pkg/a.go:8: a signature mismatch for `load` names no file, and {bound}: recorded at pkg/d.go:8",
         f"pkg/a.go:49: {taken}"])


def test_a_mismatch_in_the_cited_body_stands_beside_the_one_at_the_check_s_declarations(tmp_path):
    """only-adds-1: only a mismatch at the check's declarations is one of several the form was offered. One the judge
    reports in the body the form cites is that declaration's, and it stands whatever the others are."""
    renamed = _load_at(9, "pkg/b.go", difference="parameter-name")
    out = _method_run(tmp_path, [LOAD_FORM], LOAD_AT, [
        {"file": "pkg/a.py", "signature_mismatches": [_load_at(7, "pkg/d.py"), _load_at(12, "pkg/a.py"), renamed]}],
        tree={"SKILL.md": IN_THE_BODY})
    assert [(g["severity"], g["source"]) for g in out["gaps"]] == [("Low", "pkg/b.go:9"), ("Critical", "pkg/d.py:7")]


# --------------------------------------------------------------------------
# A JavaScript export typed by a declaration file the package ships (Phase C PC-5, campaign C7 on lukeed/uid v2.0.2)
# --------------------------------------------------------------------------

UID_JS_SIG = "export function uid(len) {"
UID_DTS_SIG = "export function uid(length?: number): string;"
UID_JS = {"name": "uid", "kind": "function", "file": "src/index.js", "line": 4, "signatureLine": UID_JS_SIG,
          "origin": "extraction"}
UID_DTS = {"name": "uid", "kind": "function", "file": "src/index.d.ts", "line": 6, "signatureLine": UID_DTS_SIG}
# The surface of the uid run: the entry point's src/index.js is the record; the other modes' files and every
# declaration file are other declarations.
UID_OTHERS = [
    UID_DTS,
    {"name": "uid", "kind": "function", "file": "src/secure.d.ts", "line": 6, "signatureLine": UID_DTS_SIG},
    {"name": "uid", "kind": "function", "file": "src/secure.js", "line": 6, "signatureLine": UID_JS_SIG},
    {"name": "uid", "kind": "function", "file": "src/single.d.ts", "line": 6, "signatureLine": UID_DTS_SIG},
    {"name": "uid", "kind": "function", "file": "src/single.js", "line": 4, "signatureLine": UID_JS_SIG},
]
# SKILL.md's line of the uid skill (skills/uid/2.0.2/uid/SKILL.md:105): the declaration file's form, then the
# implementation's, each with its citation, so the line names both declarations of the pair and binds its form to
# the pair (#1354 review F1).
UID_LINE = (f"`{UID_DTS_SIG}` [AST:src/index.d.ts:L6], implemented as `export function uid(len)` "
            "[AST:src/index.js:L4]")
UID_SKILL = f"# uid\n\n## uid (default mode)\n\n{UID_LINE}\n"
UID_FORM = {"name": "uid", "kind": "function", "params": "length?: number", "return_type": "string",
            "at": "SKILL.md:5"}


def _uid_check(plan: dict) -> tuple[str, dict]:
    [group] = plan["files"]
    [check] = group["checks"]
    return group["file"], check


def test_a_javascript_export_typed_by_a_declaration_file_offers_it_as_a_candidate(tmp_path):
    """PC-5 (test-report-uid-20261215T012754Z, hc-skf-test-skill-20261215-013752): the skill documents
    `uid(length?: number): string` from the package's hand-written src/index.d.ts, and the check sat at
    src/index.js alone, `uid(len)`, so the judge read the `?` as a Critical optionality mismatch and the hard gate
    failed a correct skill. The declaration file beside the JavaScript one (never the other modes') is now a
    candidate too: a form that matches either is no mismatch."""
    plan = _plan_in(tmp_path, {"SKILL.md": UID_SKILL}, [UID_FORM], [UID_JS], UID_OTHERS)
    file, check = _uid_check(plan)
    assert file == "src/index.js"
    assert check["candidates"] == [{"file": "src/index.js", "line": 4, "signatureLine": UID_JS_SIG},
                                   {"file": "src/index.d.ts", "line": 6, "signatureLine": UID_DTS_SIG}]
    # the line cites both files of the pair, so its form is bound to the pair, at the JavaScript one (#1354 F1)
    assert check["bound"] == [{"form": 0, "file": "src/index.js", "line": 4, "signatureLine": UID_JS_SIG,
                               "candidates": check["candidates"]}]


@pytest.mark.parametrize("declaration", ["index.d.ts", "types/index.d.ts", "types/index.d.mts", "lib/index.D.TS"])
def test_a_declaration_file_not_beside_the_javascript_is_a_candidate_when_none_is(tmp_path, declaration):
    """A package whose declaration file sits elsewhere (dequal's root index.d.ts for src/index.js, a types/
    folder): with none beside the JavaScript file, each declaration file of the name is a candidate."""
    typed = {**UID_DTS, "file": declaration, "line": 1}
    plan = _plan_in(tmp_path, {"SKILL.md": UID_SKILL.replace("src/index.d.ts:L6", f"{declaration}:L1")},
                    [UID_FORM], [UID_JS], [typed])
    _, check = _uid_check(plan)
    assert check["candidates"] == [{"file": "src/index.js", "line": 4, "signatureLine": UID_JS_SIG},
                                   {"file": declaration, "line": 1, "signatureLine": UID_DTS_SIG}]


def test_a_javascript_export_with_no_declaration_file_keeps_its_one_declaration(tmp_path):
    """The other direction stays strict: with no declaration file of the name, the check sits at the JavaScript
    declaration alone, so a form that marks a required parameter optional (no default, no `?`) is compared with
    `uid(len)` and is a mismatch, as before."""
    plan = _plan_in(tmp_path, {"SKILL.md": "# uid\n\n## uid\n\n`uid(length?: number): string` [AST:src/index.js:L4]\n"},
                    [UID_FORM], [UID_JS], [o for o in UID_OTHERS if not o["file"].endswith(".d.ts")])
    file, check = _uid_check(plan)
    assert (file, "candidates" in check) == ("src/index.js", False)


@pytest.mark.parametrize("record", [
    {**UID_JS, "file": "src/index.ts", "signatureLine": "export function uid(len: number): string {"},
    {**UID_DTS, "origin": "extraction"},
], ids=["typescript-source", "declaration-file-record"])
def test_a_check_at_a_typed_declaration_takes_no_declaration_file_candidate(tmp_path, record):
    """Only a JavaScript declaration takes the declaration file as a candidate: a TypeScript source, or a check
    that already sits at the declaration file, keeps the plan it had."""
    others = [o for o in UID_OTHERS if o["file"] != record["file"]]
    plan = _plan_in(tmp_path, {"SKILL.md": f"# uid\n\n## uid\n\n`uid(length?: number): string`\n"}, [UID_FORM],
                    [record], others)
    file, check = _uid_check(plan)
    assert (file, "candidates" in check) == (record["file"], False)


UID_JS_CANDIDATE = {"file": "src/index.js", "line": 4, "signatureLine": UID_JS_SIG}
UID_DTS_CANDIDATE = {"file": "src/index.d.ts", "line": 6, "signatureLine": UID_DTS_SIG}
UID_PAIR = [UID_JS_CANDIDATE, UID_DTS_CANDIDATE]


def test_a_form_citing_the_javascript_declaration_is_compared_with_its_declaration_file_too(tmp_path):
    """#1354 review F1: a JavaScript declaration and the declaration file beside it that types it are one
    declaration for binding (#918). A form whose own citation names src/index.js alone is bound to it with
    src/index.d.ts as its `candidates`, as a form bound to an overload set is compared with the whole set, so
    `uid(length?: number): string` has a declaration it matches. It used to be bound to `uid(len)` alone, and the
    `?` was a Critical."""
    tree = {"SKILL.md": "# uid\n\n## uid\n\n`uid(length?: number): string` [AST:src/index.js:L4]\n"}
    plan = _plan_in(tmp_path, tree, [UID_FORM], [UID_JS], UID_OTHERS)
    file, check = _uid_check(plan)
    assert file == "src/index.js"
    assert check == {"name": "uid", "line": 4, "signatureLine": UID_JS_SIG,
                     "documented": {"params": "length?: number", "return_type": "string"},
                     "candidates": UID_PAIR, "bound": [{"form": 0, **UID_JS_CANDIDATE, "candidates": UID_PAIR}]}


# The uid skill of review-1354/prose/uid1, as Create Skill writes it: a Quick Start line citing the declaration
# file (L10), a Key API Summary row citing the JavaScript file and writing `uid(length?)` (L16), and a Full API line
# that writes both forms and cites both files (L22).
UID1_SKILL = (
    "---\nname: uid\ndescription: Generates fixed-length random ID strings with uid.\n---\n\n# uid\n\n"
    "## Quick Start\n\n- `uid(length?: number): string` [AST:src/index.d.ts:L6]\n\n## Key API Summary\n\n"
    "| Function | Kind | Purpose | Key parameters |\n|---|---|---|---|\n"
    "| `uid` | function | Random hexadecimal ID [AST:src/index.js:L4] | `uid(length?)` |\n\n"
    "## Full API Reference\n\n### uid\n\n"
    "`export function uid(length?: number): string;` [AST:src/index.d.ts:L6], implemented as "
    "`export function uid(len)` [AST:src/index.js:L4]\n")
UID1_FORMS = [
    {"name": "uid", "kind": "function", "params": "length?: number", "return_type": "string", "at": "SKILL.md:10"},
    {"name": "uid", "kind": "function", "params": "length?", "at": "SKILL.md:16"},
    {"name": "uid", "kind": "function", "params": "length?: number", "return_type": "string", "at": "SKILL.md:22"},
    {"name": "uid", "kind": "function", "params": "len", "at": "SKILL.md:22"},
]


def test_each_form_of_the_single_entry_uid_skill_has_a_declaration_it_matches(tmp_path):
    """#1354 review F1 (repro review-1354/prose/uid1): the row's `uid(length?)` (form 1) cites src/index.js alone
    and was bound to `uid(len)` alone, a Critical. It is now bound to the pair, compared with src/index.d.ts too.
    `uid(length?: number): string` (form 0) cites the declaration file alone on the Quick Start line and stays
    bound to it alone, as on main (round 2, R1-REG-1). The Full API line writes two forms (a shared place) and the
    name has two declarations, so that line lends no citation, as on main, and `uid(len)` (form 2), written only
    there, is bound to nothing: it is compared with the check's candidates, the pair."""
    plan = _plan_in(tmp_path, {"SKILL.md": UID1_SKILL}, UID1_FORMS, [UID_JS], [UID_DTS])
    _, check = _uid_check(plan)
    assert (check["documented"], check["alternatives"]) == (
        {"params": "length?: number", "return_type": "string"}, [{"params": "length?"}, {"params": "len"}])
    assert check["candidates"] == UID_PAIR
    assert check["bound"] == [{"form": 0, **UID_DTS_CANDIDATE},
                              {"form": 1, **UID_JS_CANDIDATE, "candidates": UID_PAIR}]


def test_a_form_citing_only_the_declaration_file_is_bound_to_it_alone(tmp_path):
    """#1354 round 2, R1-REG-1: a form whose own citations name the declaration file alone is bound to it alone, as
    on main, so its types are checked against the file it cites. Bound to the pair, it also matched the untyped
    `uid(len)`, whose parameters carry no type to compare, and a wrong type passed."""
    tree = {"SKILL.md": "# uid\n\n## uid\n\n`uid(length?: number): string` [AST:src/index.d.ts:L6]\n"}
    plan = _plan_in(tmp_path, tree, [UID_FORM], [UID_JS], [UID_DTS])
    _, check = _uid_check(plan)
    assert check["bound"] == [{"form": 0, **UID_DTS_CANDIDATE}]


def test_a_form_written_only_at_a_shared_place_of_a_pair_is_bound_to_nothing(tmp_path):
    """#1354 round 2: a JavaScript declaration and the declaration file beside it are two declarations of the name
    when a place writes two differing forms of it (a shared place), as on main, so that place lends no citation and
    its forms are bound to nothing: compared with the check's candidates, the pair, never with the declaration file
    alone, which main never did for them."""
    tree = {"SKILL.md": "# uid\n\n## uid\n\n`uid(len: string)` or `uid(length?: number): string` "
                        "[AST:src/index.d.ts:L6]\n"}
    forms = [{"name": "uid", "kind": "function", "params": "len: string", "at": "SKILL.md:5"},
             {"name": "uid", "kind": "function", "params": "length?: number", "return_type": "string",
              "at": "SKILL.md:5"}]
    plan = _plan_in(tmp_path, tree, forms, [UID_JS], [UID_DTS])
    _, check = _uid_check(plan)
    assert check["candidates"] == UID_PAIR
    assert "bound" not in check


def test_a_javascript_declaration_typed_elsewhere_is_bound_alone(tmp_path):
    """Only the declaration file beside the JavaScript one (the same path less its extension) joins it for binding:
    a form citing src/index.js in a package whose types sit in a root index.d.ts is bound to `uid(len)` alone, as
    before, and so is a form citing src/single.js beside which no declaration file lies."""
    root = {**UID_DTS, "file": "index.d.ts", "line": 1}
    tree = {"SKILL.md": "# uid\n\n## uid\n\n`uid(length?: number): string` [AST:src/index.js:L4]\n"}
    plan = _plan_in(tmp_path, tree, [UID_FORM], [UID_JS], [root])
    _, check = _uid_check(plan)
    assert check["bound"] == [{"form": 0, **UID_JS_CANDIDATE}]


def _score_uid(tmp_path: Path, skill: str, forms: list[dict], others: list[dict],
               mismatches: list[dict]) -> dict:
    """plan, then score with one judge result that reports `mismatches` at src/index.js's group, over the uid surface
    (src/index.js the record, `others` its other declarations): score's JSON."""
    _write(tmp_path / "skill" / "SKILL.md", skill)
    inventory = _write(tmp_path / "inventory.json", {"exports": forms, "cross_check_mismatches": []})
    surface = _write(tmp_path / "surface.json", {"exports": [UID_JS], "sets": {"all": ["uid"]},
                                                  "otherDeclarations": others, "internalDeclarations": []})
    plan = tmp_path / "signature-plan.json"
    proc = _run("plan", "--inventory", inventory, "--surface", surface, "--skill-dir", str(tmp_path / "skill"),
                "--output", str(plan))
    assert proc.returncode == 0, proc.stderr
    results = _write(tmp_path / "signatures-1.txt", json.dumps([{"file": "src/index.js",
                                                                  "signature_mismatches": mismatches}]))
    proc = _run("score", "--inventory", inventory, "--surface", surface, "--plan", str(plan), "--results", results)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return json.loads(proc.stdout)


# review-1354/prose/uid3/closest: `uid(length: string): string` differs from `uid(len)` by a parameter name alone
# (Low: the JavaScript declares no type) and from the declaration file by a type (Critical).
CLOSEST_AT_JS = {"name": "uid", "file": "src/index.js", "line": 4, "source_sig": "(len)",
                 "documented_sig": "(length: string) => string",
                 "issue": "parameter named 'length' where the source names it 'len'", "difference": "parameter-name"}
CLOSEST_AT_DTS = {"name": "uid", "file": "src/index.d.ts", "line": 6, "source_sig": "(length?: number) => string",
                  "documented_sig": "(length: string) => string",
                  "issue": "parameter type 'string' where the declaration file declares 'number'"}


@pytest.mark.parametrize("cited", ["", " [AST:src/index.js:L4]"], ids=["unbound", "bound-to-the-javascript"])
def test_a_form_that_matches_neither_declaration_keeps_its_least_severe_mismatch(tmp_path, cited):
    """#1354 review F6 (repro review-1354/prose/uid3/closest): `uid(length: string)` is Low against `uid(len)` (a
    parameter name: it passed on 13.0.1) and Critical against the declaration file. The judge reports a form that
    matches no declaration it is offered at each one it differs from, and score keeps the least severe, so the
    verdict never turns on which declaration a judge calls closest: Low, at src/index.js, unbound or bound to
    the pair by its citation of the JavaScript file."""
    form = {"name": "uid", "kind": "function", "params": "length: string", "return_type": "string",
            "at": "SKILL.md:5"}
    skill = f"# uid\n\n## uid\n\n`uid(length: string): string`{cited}\n"
    out = _score_uid(tmp_path, skill, [form], [UID_DTS], [CLOSEST_AT_DTS, CLOSEST_AT_JS])
    assert [(m["file"], m["line"], m["severity"]) for m in out["mismatches"]] == [("src/index.js", 4, "Low")]
    assert out["signatureAccuracy"] == 100
    assert not [w for w in out["warnings"] if "`uid`" in w], out["warnings"]


@pytest.mark.parametrize("cited, reported", [(" [AST:src/index.js:L4]", 2), (" [AST:src/index.d.ts:L6]", 1)],
                         ids=["bound-to-the-pair", "bound-to-the-declaration-file"])
def test_a_bound_form_that_matches_neither_declaration_is_still_critical(tmp_path, cited, reported):
    """The strict direction, for a form bound to the pair: `uid(len?: number)` where both files declare `len`
    required differs from each by its `?`, an untagged Critical at each, so the Critical stands, once, at the
    declaration the judge reported it at first by file and line. A form citing the declaration file alone is bound
    to it alone, and its judge reports it there."""
    strict = {**UID_DTS, "signatureLine": "export function uid(len: number): string;"}
    form = {"name": "uid", "kind": "function", "params": "len?: number", "return_type": "string", "at": "SKILL.md:5"}
    skill = f"# uid\n\n## uid\n\n`uid(len?: number): string`{cited}\n"
    issue = "documented optional ('?') where the source declares 'len' required"
    mismatches = [{"name": "uid", "file": "src/index.js", "line": 4, "source_sig": "(len)",
                   "documented_sig": "(len?: number) => string", "issue": issue},
                  {"name": "uid", "file": "src/index.d.ts", "line": 6, "source_sig": "(len: number) => string",
                   "documented_sig": "(len?: number) => string", "issue": issue}][-reported:]
    out = _score_uid(tmp_path, skill, [form], [strict], mismatches)
    assert [(m["file"], m["line"], m["severity"]) for m in out["mismatches"]] == [("src/index.d.ts", 6, "Critical")]
    assert out["signatureAccuracy"] == 0
    assert not [w for w in out["warnings"] if "`uid`" in w], out["warnings"]


def test_a_form_citing_only_the_declaration_file_keeps_its_types_checked(tmp_path):
    """#1354 round 2, R1-REG-1 (repro review-1354/recheck-r1/regress/cases/X3): `uid(length: string): string`
    citing src/index.d.ts alone differs from that file by a type, a Critical, as on main. Bound to the pair it took
    the Low its judge reported at `uid(len)`, which declares no type, and a wrong type passed: SA 100. A report at
    the JavaScript file is now taken at the declaration the form is bound to, as for any bound form, and the most
    severe of the two stands there."""
    form = {"name": "uid", "kind": "function", "params": "length: string", "return_type": "string",
            "at": "SKILL.md:5"}
    skill = "# uid\n\n## uid\n\n`uid(length: string): string` [AST:src/index.d.ts:L6]\n"
    out = _score_uid(tmp_path, skill, [form], [UID_DTS], [CLOSEST_AT_DTS, CLOSEST_AT_JS])
    assert [(m["file"], m["line"], m["severity"]) for m in out["mismatches"]] == [("src/index.d.ts", 6, "Critical")]
    assert out["signatureAccuracy"] == 0


@pytest.mark.parametrize("at_js, at_dts", [
    ("(length: string) => string", "uid(length: string): string"),
    ("(length: string): string", "(length: string) => string"),
], ids=["with-the-name", "colon-or-arrow"])
def test_a_form_its_judge_writes_two_ways_keeps_its_least_severe_mismatch(tmp_path, at_js, at_dts):
    """#1354 round 2, R1-bucket-split (repro review-1354/recheck-r1/fixcheck/cases/f6, gts): a judge that reports a
    form at each candidate may write it one way at one and another way at the other, with its name or without, a
    `: string` or a `=> string` return. score keeps one mismatch per form of a check that offered several files,
    its least severe, whatever text the judge wrote it in, so the Critical at the declaration file no longer stands
    beside the Low at `uid(len)`."""
    form = {"name": "uid", "kind": "function", "params": "length: string", "return_type": "string",
            "at": "SKILL.md:5"}
    skill = "# uid\n\n## uid\n\n`uid(length: string): string`\n"
    mismatches = [{**CLOSEST_AT_DTS, "documented_sig": at_dts}, {**CLOSEST_AT_JS, "documented_sig": at_js}]
    out = _score_uid(tmp_path, skill, [form], [UID_DTS], mismatches)
    assert [(m["file"], m["line"], m["severity"]) for m in out["mismatches"]] == [("src/index.js", 4, "Low")]
    assert out["signatureAccuracy"] == 100


def test_a_form_reported_twice_at_one_declaration_keeps_its_most_severe_there(tmp_path):
    """#1354 round 3, R2-REG-1(a) (repro review-1354/recheck-r2/check/cases/new/twoatone): one form reported twice
    at one declaration, in two texts (a Low parameter name, and a Critical written with its name), keeps its most
    severe grade there, as any declaration reported twice against one form does; only then is the least severe
    across the declarations it was offered kept. Here both are Critical: SA 0, as on main. Keyed by form alone, the
    Low at src/index.js stood for all three."""
    form = {"name": "uid", "kind": "function", "params": "length: string", "return_type": "string",
            "at": "SKILL.md:5"}
    skill = "# uid\n\n## uid\n\n`uid(length: string): string`\n"
    second = {**CLOSEST_AT_JS, "documented_sig": "uid(length: string): string", "difference": None,
              "issue": "returns string | undefined where the source returns a string (a second difference there)"}
    out = _score_uid(tmp_path, skill, [form], [UID_DTS], [CLOSEST_AT_JS, second, CLOSEST_AT_DTS])
    assert [(m["file"], m["line"], m["severity"]) for m in out["mismatches"]] == [("src/index.d.ts", 6, "Critical")]
    assert out["signatureAccuracy"] == 0


@pytest.mark.parametrize("cited", ["", " [AST:src/index.js:L4]"], ids=["unbound", "bound-to-the-javascript"])
def test_a_report_that_quotes_no_form_is_kept_apart_from_form_0(tmp_path, cited):
    """#1354 round 3, R2-REG-1(b) (repro review-1354/recheck-r2/check/cases/new/uid2f-*): a name with two forms whose
    judge gives no `form` and writes the second as `(seed: Object, extra: Number)`, a text that quotes no form, is
    graded against form 0; keyed by form alone, its Critical at both declarations fell behind form 0's Low. A text
    that quotes no form of a name with several keeps its own least severe pick: a Critical, SA 0, as on main."""
    forms = [{"name": "uid", "kind": "function", "params": "length: string", "return_type": "string",
              "at": "SKILL.md:5"},
             {"name": "uid", "kind": "function", "params": "seed: object, extra: number", "return_type": "string",
              "at": "SKILL.md:7"}]
    skill = (f"# uid\n\n## uid\n\n`uid(length: string): string`{cited}\n\n"
             f"`uid(seed: object, extra: number): string`{cited}\n")
    seed = "(seed: Object, extra: Number): string"
    mismatches = [{**CLOSEST_AT_JS, "documented_sig": "(length: string): string"},
                  {**CLOSEST_AT_DTS, "documented_sig": "(length: string): string"},
                  {"name": "uid", "file": "src/index.js", "line": 4, "source_sig": "(len)", "documented_sig": seed,
                   "issue": "two parameters where the source declares one"},
                  {"name": "uid", "file": "src/index.d.ts", "line": 6, "source_sig": "(length?: number): string",
                   "documented_sig": seed, "issue": "two parameters where the declaration file declares one"}]
    out = _score_uid(tmp_path, skill, forms, [UID_DTS], mismatches)
    assert [(m["file"], m["line"], m["severity"], m["documented_sig"]) for m in out["mismatches"]] == [
        ("src/index.d.ts", 6, "Critical", seed), ("src/index.js", 4, "Low", "(length: string): string")]
    assert out["signatureAccuracy"] == 0


def test_each_usage_of_a_list_keeps_its_own_least_severe_mismatch(tmp_path):
    """Each usage of a `usage_signature` list is a form of its own: the least severe pick keeps one mismatch per
    usage, the usage its text quotes (with its name or without), so a Low for one usage never hides a Critical for
    another."""
    form = {"name": "uid", "kind": "function", "usage_signature": ["uid(length: string)", "uid(seed: object)"],
            "at": "SKILL.md:5"}
    skill = "# uid\n\n## uid\n\n`uid(length: string)` or `uid(seed: object)`\n"
    first_js = {**CLOSEST_AT_JS, "documented_sig": "(length: string)"}
    first_dts = {**CLOSEST_AT_DTS, "documented_sig": "uid(length: string)"}
    second = {**CLOSEST_AT_DTS, "documented_sig": "uid(seed: object)",
              "issue": "parameter type 'object' where the declaration file declares 'number'"}
    out = _score_uid(tmp_path, skill, [form], [UID_DTS], [first_dts, first_js, second])
    assert sorted((m["file"], m["line"], m["severity"], m["documented_sig"]) for m in out["mismatches"]) == [
        ("src/index.d.ts", 6, "Critical", "uid(seed: object)"), ("src/index.js", 4, "Low", "(length: string)")]


def test_a_bound_form_s_mismatch_at_its_declaration_file_is_recorded_there(tmp_path):
    """A form bound to the pair by its citation of src/index.js whose judge reports it at src/index.d.ts alone is
    recorded at src/index.d.ts:6, one of the declarations it was bound to, with no warning; one that names a file
    outside the pair is still taken at its bound declaration, with a warning, as for any bound form."""
    form = {"name": "uid", "kind": "function", "params": "length: string", "return_type": "string",
            "at": "SKILL.md:5"}
    skill = "# uid\n\n## uid\n\n`uid(length: string): string` [AST:src/index.js:L4]\n"
    out = _score_uid(tmp_path, skill, [form], [UID_DTS], [CLOSEST_AT_DTS])
    assert [(m["file"], m["line"], m["severity"]) for m in out["mismatches"]] == [("src/index.d.ts", 6, "Critical")]
    assert not [w for w in out["warnings"] if "`uid`" in w], out["warnings"]
    elsewhere = {**CLOSEST_AT_DTS, "file": "src/other.js", "line": 2}
    out = _score_uid(tmp_path / "elsewhere", skill, [form], [UID_DTS], [elsewhere])
    assert [(m["file"], m["line"]) for m in out["mismatches"]] == [("src/index.js", 4)]
    assert [w for w in out["warnings"] if "is bound to the declaration at src/index.js:4" in w], out["warnings"]


def test_a_mismatch_at_the_declaration_file_candidate_is_recorded_there(tmp_path):
    """A form that matches neither declaration is still a mismatch: the judge reports it at the closest candidate,
    the declaration file, and score records it there, an untagged Critical, as for any candidate (`uid(len: number)`
    declared required in both files, documented `uid(len?: number)`)."""
    strict_sig = "export function uid(len: number): string;"
    others = [{**UID_DTS, "signatureLine": strict_sig}]
    _write(tmp_path / "skill" / "SKILL.md", UID_SKILL)
    inventory = _write(tmp_path / "inventory.json", {"exports": [{**UID_FORM, "params": "len?: number"}],
                                                     "cross_check_mismatches": []})
    surface = _write(tmp_path / "surface.json", {"exports": [UID_JS], "sets": {"all": ["uid"]},
                                                  "otherDeclarations": others, "internalDeclarations": []})
    plan = tmp_path / "signature-plan.json"
    proc = _run("plan", "--inventory", inventory, "--surface", surface, "--skill-dir", str(tmp_path / "skill"),
                "--output", str(plan))
    assert proc.returncode == 0, proc.stderr
    mismatch = {"name": "uid", "file": "src/index.d.ts", "line": 6, "source_sig": "(len: number) => string",
                "documented_sig": "(len?: number) => string",
                "issue": "documented optional ('?') where both declarations declare 'len' required"}
    results = _write(tmp_path / "signatures-1.txt", json.dumps([{"file": "src/index.js",
                                                                  "signature_mismatches": [mismatch]}]))
    proc = _run("score", "--inventory", inventory, "--surface", surface, "--plan", str(plan), "--results", results)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads(proc.stdout)
    assert [(m["file"], m["line"], m["severity"]) for m in out["mismatches"]] == [("src/index.d.ts", 6, "Critical")]
    assert out["signatureAccuracy"] == 0
    assert not [w for w in out["warnings"] if "no file the plan offered" in w], out["warnings"]


UID_TREE = {
    "package.json": ('{"name": "uid", "version": "2.0.2", "module": "dist/index.mjs", "main": "dist/index.js", '
                     '"types": "index.d.ts", "exports": {".": {"types": "./index.d.ts", "import": "./dist/index.mjs", '
                     '"require": "./dist/index.js"}}}\n'),
    "src/index.js": ("var IDX=256, HEX=[], SIZE=256, BUFFER;\nwhile (IDX--) HEX[IDX] = (IDX + 256).toString(16)"
                     ".substring(1);\n\nexport function uid(len) {\n\tvar i=0, tmp=(len || 11);\n"
                     "\treturn BUFFER.substring(IDX, IDX++ + tmp);\n}\n"),
    "src/index.d.ts": ("/**\n * Produce a UID of desired length.\n * @NOTE Relies on a hexadecimal alphabet (A-E, 0-9).\n"
                       " * @param {number} [length] Defaults to `11`\n */\n" + UID_DTS_SIG + "\n"),
    "src/pick.js": "export function pick(list) {\n\treturn list[0];\n}\n",
}


@pytest.mark.skipif(AST_GREP_PIN.binary() is None, reason=AST_GREP_PIN.skip_reason())
def test_the_uid_package_is_planned_against_its_declaration_file(tmp_path):
    """PC-5 end to end, on a copy of uid's layout: the runner records src/index.js and src/index.d.ts, the surface
    keeps the JavaScript file as the record and the declaration file as an other declaration, and the plan offers
    both, so the skill's `uid(length?: number): string` has a declaration it matches. `pick(list)`, which no
    declaration file types, keeps its one declaration, so `pick(list?)` is still compared with `(list)`."""
    source = tmp_path / "src-repo"
    for rel, text in UID_TREE.items():
        _write(source / rel, text)
    extraction, surface = tmp_path / "extract-full.json", tmp_path / "surface.json"
    proc = subprocess.run([sys.executable, str(EXTRACTOR), "--mode", "full", "--source-root", str(source),
                           "--tier", "Forge", "--head-cap", "0", "--output", str(extraction)],
                          capture_output=True, text=True, timeout=600)
    if proc.returncode == 3:
        pytest.skip("the extractor found no ast-grep it can run")
    assert proc.returncode == 0, proc.stderr
    proc = subprocess.run([sys.executable, str(LOADER), "surface", "--extraction", str(extraction), "--output",
                           str(surface)], capture_output=True, text=True, timeout=600)
    assert proc.returncode == 0, proc.stderr
    data = json.loads(surface.read_text(encoding="utf-8"))
    assert [(r["name"], r["file"]) for r in data["exports"] if r["name"] == "uid"] == [("uid", "src/index.js")]
    assert ("uid", "src/index.d.ts") in [(r["name"], r["file"]) for r in data["otherDeclarations"]]
    _write(tmp_path / "skill" / "SKILL.md",
           f"{UID_SKILL}\n## pick\n\n`pick(list?: unknown[])` [AST:src/pick.js:L1]\n")
    pick = {"name": "pick", "kind": "function", "params": "list?: unknown[]", "at": "SKILL.md:9"}
    inventory = _write(tmp_path / "inventory.json", {"exports": [UID_FORM, pick], "cross_check_mismatches": []})
    proc = _run("plan", "--inventory", inventory, "--surface", str(surface), "--skill-dir", str(tmp_path / "skill"))
    assert proc.returncode == 0, proc.stderr
    checks = {c["name"]: (g["file"], c) for g in json.loads(proc.stdout)["files"] for c in g["checks"]}
    file, check = checks["uid"]
    assert file == "src/index.js"
    assert [(c["file"], c["line"]) for c in check["candidates"]] == [("src/index.js", 4), ("src/index.d.ts", 6)]
    file, check = checks["pick"]
    assert file == "src/pick.js" and "candidates" not in check


def _decl(name: str, file: str, line: int, sig: str, origin: bool = False) -> dict:
    return {"name": name, "kind": "function", "file": file, "line": line, "signatureLine": sig,
            **({"origin": "extraction"} if origin else {})}


PARSE_INDEX = _decl("parse", "src/index.js", 1, "export function parse(input) {", True)
PARSE_LEGACY_DTS = _decl("parse", "src/legacy.d.ts", 1, "export function parse(a?: string, b?: number): string;")
PARSE_LEGACY_JS = _decl("parse", "src/legacy.js", 1, "export function parse(a, b) {")
PARSE_SKILL = ("# pa\n\n## parse\n\n`parse(a?: string, b?: number): string` parses input [SRC:README.md:L3]\n\n"
               "## parse cited\n\n`parse(input?: string)` [AST:src/index.js:L1]\n")
PARSE_FORM = {"name": "parse", "kind": "function", "params": "a?: string, b?: number", "return_type": "string",
              "at": "SKILL.md:5"}
FORMAT_SKILL = "# pi\n\n## format\n\n`format(value: number, precision?: number, locale?: string): string`\n"
FORMAT_FORM = {"name": "format", "kind": "function", "params": "value: number, precision?: number, locale?: string",
               "return_type": "string", "at": "SKILL.md:5"}
CREATE_SKILL = ("# pmi\n\n## create\n\n`create(port?: number, host?: string): object`\n\n"
                "The client factory `create` [AST:lib/client.js:L1].\n")
CREATE_FORM = {"name": "create", "kind": "function", "params": "port?: number, host?: string",
               "return_type": "object", "at": "SKILL.md:5"}
CREATE_CLIENT_DTS = _decl("create", "types/client.d.ts", 1, "export function create(options?: object): object;")
CREATE_SERVER_DTS = _decl("create", "types/server.d.ts", 1,
                          "export function create(port?: number, host?: string): object;")
CREATE_CLIENT = _decl("create", "lib/client.js", 1, "export function create(options) {", True)
CREATE_SERVER = _decl("create", "lib/server.js", 1, "export function create(port, host) {", True)
SPLIT_SKILL = "# ab\n\n## go\n\n`go(n?: number)`\n"
SPLIT_FORM = {"name": "go", "kind": "function", "params": "n?: number", "at": "SKILL.md:5"}


@pytest.mark.parametrize("skill, form, exports, others, expected", [
    # A: an entry point's src/legacy.js and its src/legacy.d.ts type another `parse` than src/index.js's
    (PARSE_SKILL, PARSE_FORM, [PARSE_INDEX, {**PARSE_LEGACY_DTS, "origin": "extraction"},
                               {**PARSE_LEGACY_JS, "origin": "extraction"}], [], None),
    # A2: the same, legacy no entry point
    (PARSE_SKILL, PARSE_FORM, [PARSE_INDEX], [PARSE_LEGACY_DTS, PARSE_LEGACY_JS], None),
    # I: lib/utils.d.ts types lib/utils.js, not src/utils.js, though the basenames match
    (FORMAT_SKILL, FORMAT_FORM, [_decl("format", "src/utils.js", 1, "export function format(value) {", True)],
     [_decl("format", "lib/utils.d.ts", 1,
            "export function format(value: number, precision?: number, locale?: string): string;"),
      _decl("format", "lib/utils.js", 1, "export function format(value, precision, locale) {")], None),
    # B2: a vendored copy's declaration file
    ("# pb\n\n## parse\n\n`parse(src?: string, opts?: object)` parses YAML\n",
     {"name": "parse", "kind": "function", "params": "src?: string, opts?: object", "at": "SKILL.md:5"},
     [_decl("parse", "src/index.js", 2, "export function parse(text) {", True)],
     [_decl("parse", "vendor/yaml-lite/index.d.ts", 1, "export function parse(src?: string, opts?: object): unknown;"),
      _decl("parse", "vendor/yaml-lite/index.js", 1, "export function parse(src, opts) { return src; }")], None),
    # C: an example's declaration file
    ("# pc\n\n## create\n\n`create(port?: number, host?: string): Server`\n",
     {"name": "create", "kind": "function", "params": "port?: number, host?: string", "return_type": "Server",
      "at": "SKILL.md:5"},
     [_decl("create", "src/index.js", 1, "export function create(options) {", True)],
     [_decl("create", "examples/plugin/index.d.ts", 1,
            "export function create(port?: number, host?: string): Server;")], None),
    # MI: the citation settles lib/client.js, which types/client.d.ts types, never types/server.d.ts
    (CREATE_SKILL, CREATE_FORM,
     [CREATE_CLIENT, CREATE_SERVER, {**CREATE_CLIENT_DTS, "origin": "extraction"},
      {**CREATE_SERVER_DTS, "origin": "extraction"}], [],
     [("lib/client.js", 1), ("types/client.d.ts", 1)]),
    # MI2: types/server.d.ts types lib/server.js, so lib/client.js, with no declaration file of its own, takes none
    (CREATE_SKILL, CREATE_FORM, [CREATE_CLIENT, CREATE_SERVER, {**CREATE_SERVER_DTS, "origin": "extraction"}], [],
     None),
    # two JavaScript records the skill does not settle: each one's declaration file beside it is a candidate
    (SPLIT_SKILL, SPLIT_FORM, [_decl("go", "src/a.js", 1, "export function go(n) {", True),
                               _decl("go", "src/b.js", 1, "export function go(n) {", True)],
     [_decl("go", "src/a.d.ts", 1, "export function go(n?: number): void;"),
      _decl("go", "src/b.d.ts", 1, "export function go(n?: number): void;")],
     [("src/a.js", 1), ("src/b.js", 1), ("src/a.d.ts", 1), ("src/b.d.ts", 1)]),
], ids=["A", "A2", "I", "B2", "C", "MI", "MI2", "two-records"])
def test_a_declaration_file_that_types_another_declaration_is_no_candidate(tmp_path, skill, form, exports, others,
                                                                           expected):
    """#1354 review scorer F1 and prose F3 (cases review-1354/scorer/cases): with no declaration file beside the
    JavaScript record, plan offered every declaration file of the name, one typing a different same-named function
    too, so a form copied from it matched. Now a declaration file is left out when it sits beside another JavaScript
    declaration of the name or shares its basename (it types that one), or in a folder classify-stale's lookup
    skips (vendored, examples, fixtures); one with the record's basename comes first, and each JavaScript candidate
    takes the declaration file beside it."""
    plan = _plan_in(tmp_path, {"SKILL.md": skill}, [form], exports, others)
    [group] = plan["files"]
    [check] = group["checks"]
    got = [(c["file"], c["line"]) for c in check["candidates"]] if "candidates" in check else None
    assert got == expected


@pytest.mark.parametrize("folder", ["esm", "dist", "types"])
def test_a_declaration_file_the_surface_exports_is_a_candidate_in_any_folder(tmp_path, folder):
    """#1354 round 2, sidenote-dts-elsewhere (repro review-1354/recheck-r1/fixcheck/cases/sidenote/L2-lib-esm): the
    folder rule (a folder the source walk skips) leaves out an other declaration only. A declaration file the
    surface records as one of the package's exports, its types entry in esm/ or dist/, is a candidate for the
    JavaScript record another citation settles the check at."""
    typed = {**UID_DTS, "file": f"{folder}/index.d.ts", "origin": "extraction"}
    record = {**UID_JS, "file": "lib/index.js"}
    skill = "# lx\n\n## uid\n\n`uid(length?: number): string`\n\nImplemented in `uid` [AST:lib/index.js:L4]\n"
    plan = _plan_in(tmp_path, {"SKILL.md": skill}, [UID_FORM], [typed, record], [])
    file, check = _uid_check(plan)
    assert file == "lib/index.js"
    assert [(c["file"], c["line"]) for c in check["candidates"]] == [("lib/index.js", 4), (f"{folder}/index.d.ts", 6)]
    assert "bound" not in check


UID_LIB = {**UID_JS, "file": "lib/index.js"}


@pytest.mark.parametrize("folder", ["dist", "esm", "build"])
@pytest.mark.parametrize("cited, marked, offered", [
    ("", False, False),
    ("[AST:lib/index.js:L4]", False, False),
    ("[AST:lib/index.js:L4] [AST:{0}/index.d.ts:L6]", False, True),
    ("[SRC:./{0}/index.d.ts]", False, True),
    ("[AST:lib/index.js:L4]", True, True),
    ("", True, True),
], ids=["uncited", "only-the-javascript-cited", "both-cited", "the-whole-file-cited", "the-map-cites-it",
        "only-the-map-cites-it"])
def test_a_declaration_file_the_skill_cites_is_a_candidate_in_any_folder(tmp_path, folder, cited, marked, offered):
    """L234: the types of a JavaScript package often lie in dist/ or esm/, which the source walk skips, and the
    entry point may not export them. plan never offered such a declaration file, even when the skill cited it, so a
    form copied from it was compared with the untyped JavaScript alone. A file a form's own citation names, or the
    provenance map does (the surface's `cited`), is now a candidate beside the JavaScript one; any other file of
    such a folder stays out."""
    typed = {**UID_DTS, "file": f"{folder}/index.d.ts", **({"cited": True} if marked else {})}
    stray = {**UID_DTS, "file": f"{folder}/legacy.d.ts", "line": 9}
    skill = f"# lx\n\n## uid\n\n`uid(length?: number): string` {cited.format(folder)}\n"
    plan = _plan_in(tmp_path, {"SKILL.md": skill}, [UID_FORM], [UID_LIB], [typed, stray])
    file, check = _uid_check(plan)
    assert file == "lib/index.js"
    got = [(c["file"], c["line"]) for c in check.get("candidates", [])]
    assert got == ([("lib/index.js", 4), (f"{folder}/index.d.ts", 6)] if offered else [])


@pytest.mark.parametrize("folder, offered", [("dist", []), ("types", ["lib/client.js", "types/client.d.ts"])])
def test_a_cited_declaration_file_in_a_build_folder_is_no_candidate_of_a_method(tmp_path, folder, offered):
    """Re-check of PR #1438, case H8: the class of lib/client.js binds `get` at run time, so its judge leaves the
    method uncompared, while dist/client.d.ts, which the map cites for `Client`, declares it. Offered there, a form
    14.1.6 passes got a Critical gap. A method is planned as on 14.1.6, at the files its owner's check took there,
    whether the map cites the file or a form of the method does. The class's own form takes the cited file."""
    owner = {"name": "Client", "kind": "class", "file": "lib/client.js", "line": 4, "signatureLine": "class Client {"}
    typed = {**owner, "file": f"{folder}/client.d.ts", "line": 3, "cited": True}
    method = {"name": "get", "kind": "method", "owner": "Client", "params": "url: string, retries: number",
              "return_type": "string", "at": "SKILL.md:3"}
    made = {"name": "Client", "kind": "class", "params": "base: string", "at": "SKILL.md:5"}
    plan = _plan_in(tmp_path, {"SKILL.md": "# D\n\n`client.get(url: string, retries: number): string` reads a page "
                                           f"[AST:{folder}/client.d.ts:L90]\n\n`new Client(base: string)`\n"},
                    [method, made], [owner], [typed, {"name": "zed", "file": f"{folder}/client.d.ts", "line": 80}])
    checks = {c["name"]: [x["file"] for x in c.get("candidates", [])] for g in plan["files"] for c in g["checks"]}
    assert checks == {"Client.get": offered, "Client": ["lib/client.js", f"{folder}/client.d.ts"]}
    assert "citedFiles" not in plan  # for a name no record locates alone


CLIENT_FORM = {"name": "Client", "kind": "class", "params": "url: string", "description": "d", "at": "SKILL.md:3"}


@pytest.mark.parametrize("record, folder, cite, reported, offered, gaps", [
    ({"name": "Client", "kind": "class", "signatureLine": "export class Client extends Base {"}, "dist", "", False,
     [], []),
    ({"name": "Client", "kind": "class", "signatureLine": "export class Client extends Base {"}, "dist", "", True,
     [], []),
    ({"name": "Client", "kind": "class", "signatureLine": "class Client extends EventEmitter {}"}, "dist", "", True,
     [], []),
    ({"name": "Client", "kind": "class", "signatureLine": "export class Client extends mixin(EventEmitter) {"}, "dist",
     "", True, [], []),
    ({"name": "uid", "kind": "const", "signatureLine": "export const uid = nanoid.uid;"}, "dist", "", True, [], []),
    ({"name": "uid", "kind": "variable", "signatureLine": "export var uid = nanoid.uid;"}, "dist", "", True, [], []),
    ({"name": "uid", "kind": "const", "signatureLine": "export const uid = nanoid.uid;"}, "types", "", True,
     ["lib/index.js", "types/index.d.ts"], [("Critical", "types/index.d.ts:3")]),
    ({"name": "uid", "kind": "const", "signatureLine": "export const uid = nanoid.uid;"}, "dist",
     " [AST:dist/index.d.ts:L3]", True, [], [("Critical", "dist/index.d.ts:3")]),
    ({"name": "Client", "kind": "class", "signatureLine": "export class Client {"}, "dist", "", False,
     ["lib/index.js", "dist/index.d.ts"], []),
    ({"name": "uid", "kind": "const", "signatureLine": "export const uid = (len) => {"}, "dist", "", False,
     ["lib/index.js", "dist/index.d.ts"], []),
    ({"name": "uid", "kind": "const", "signatureLine": "export const uid = function (len) {"}, "dist", "", False,
     ["lib/index.js", "dist/index.d.ts"], []),
    ({"name": "uid", "kind": "const", "signatureLine": "export const uid = len => len;"}, "dist", "", False,
     ["lib/index.js", "dist/index.d.ts"], []),
    ({"name": "uid", "kind": "function", "signatureLine": "export function uid(len) {"}, "dist", "", False,
     ["lib/index.js", "dist/index.d.ts"], []),
    ({"name": "uid", "kind": "function", "signatureLine": "export function uid"}, "dist", "", False,
     ["lib/index.js", "dist/index.d.ts"], []),
    ({"name": "uid", "kind": "const", "signatureLine": None}, "dist", "", False,
     ["lib/index.js", "dist/index.d.ts"], []),
], ids=["a-class-that-extends-another-the-judge-keeps-the-rules", "the-same-the-judge-reports-the-d-ts",
        "a-class-that-extends-another-with-an-empty-body", "a-class-that-extends-a-call",
        "a-const-bound-to-another-value", "the-same-as-a-variable",
        "in-types-as-14-1-6-does", "its-own-citation-names-the-d-ts", "a-class-that-extends-nothing",
        "an-arrow-function", "a-function-expression", "an-arrow-function-with-no-brackets", "a-function",
        "a-function-whose-parameters-start-on-the-next-line", "no-signature-line"])
def test_a_javascript_declaration_whose_line_writes_no_parameters_takes_no_cited_declaration_file(
        tmp_path, record, folder, cite, reported, offered, gaps):
    """Re-check of PR #1438, opening (a): a class that extends another can take its constructor from the base, and a
    const bound to another value (`export const uid = nanoid.uid;`) writes no parameters, so by the rules the
    JavaScript declaration counts as matching. A `.d.ts` in dist/ that the map cites could only add a gap there: a
    judge that reports it all the same gave a Critical 14.1.6 does not give. Such a declaration is planned as on
    14.1.6, a `.d.ts` in types/ and one its own citation names included; one whose line writes its parameters, an
    arrow function's too, still takes the cited file, and so does a declaration with no signature line."""
    name = record["name"]
    form = CLIENT_FORM if name == "Client" else {**UID_FORM, "at": "SKILL.md:3"}
    shown = "new Client(url: string)" if name == "Client" else "uid(length?: number): string"
    _write(tmp_path / "skill" / "SKILL.md", f"# D\n\n`{shown}` makes one{cite}\n")
    inventory = _write(tmp_path / "inventory.json", {"exports": [form], "cross_check_mismatches": []})
    typed = {"name": name, "kind": record["kind"], "file": f"{folder}/index.d.ts", "line": 3, "signatureLine": None,
             **({"cited": True} if folder == "dist" and not cite else {})}
    surface = _write(tmp_path / "surface.json", {
        "exports": [{**record, "file": "lib/index.js", "line": 4}], "sets": {"all": [name]},
        "otherDeclarations": [typed], "internalDeclarations": []})
    plan = tmp_path / "signature-plan.json"
    assert _run("plan", "--inventory", inventory, "--surface", surface, "--skill-dir", str(tmp_path / "skill"),
                "--output", str(plan)).returncode == 0
    [group] = json.loads(plan.read_bytes())["files"]
    [check] = group["checks"]
    assert [x["file"] for x in check.get("candidates", [])] == offered
    handed = {x["file"] for x in [*check.get("candidates", []), *check.get("bound", [])]}
    # A judge that reports the .d.ts it is handed, though the JavaScript declaration counts as matching.
    found = [{"name": name, "file": typed["file"], "line": 3, "source_sig": "(url: number)",
              "documented_sig": "(url: string)", "issue": "type of url"}] if reported and typed["file"] in handed else []
    results = _write(tmp_path / "signatures-1.txt", json.dumps([{"file": group["file"],
                                                                 "signature_mismatches": found}]))
    out = json.loads(_run("score", "--inventory", inventory, "--surface", surface, "--plan", str(plan), "--results",
                          results).stdout)
    assert [(g["severity"], g["source"]) for g in out["gapRecords"]] == gaps


@pytest.mark.parametrize("function_first", [False, True], ids=["in-file-order", "the-function-listed-first"])
def test_two_javascript_declarations_of_a_name_in_one_file_are_each_read_at_their_own_line(tmp_path, function_first):
    """Opening (a): lib/index.js binds `uid` to another value at line 4 and declares it as a function at line 20.
    Alone, the check sits at line 4, whose line writes no parameters, so the `.d.ts` in dist/ that the map cites is
    not offered, in whatever order the surface lists the two. With lib/b.js binding it too, the check offers the
    three, and the function at line 20 takes the cited file."""
    first = {"name": "uid", "kind": "const", "file": "lib/index.js", "line": 4,
             "signatureLine": "export const uid = nanoid.uid;"}
    second = {**first, "kind": "function", "line": 20, "signatureLine": "export function uid(len) {"}
    typed = {**UID_DTS, "file": "dist/index.d.ts", "line": 3, "cited": True}
    tree, form = {"SKILL.md": "# D\n\n`uid(length?: number): string` makes an id\n"}, [{**UID_FORM, "at": "SKILL.md:3"}]
    plan = _plan_in(tmp_path / "a", tree, form, [second, first] if function_first else [first, second], [typed])
    file, check = _uid_check(plan)
    assert (file, check["line"], check.get("candidates")) == ("lib/index.js", 4, None)
    third = {**first, "file": "lib/b.js", "line": 9}
    plan = _plan_in(tmp_path / "b", tree, form, [third, second, first] if function_first else [first, second, third],
                    [typed])
    _, check = _uid_check(plan)
    assert [(x["file"], x["line"]) for x in check["candidates"]] == [
        ("lib/b.js", 9), ("lib/index.js", 4), ("lib/index.js", 20), ("dist/index.d.ts", 3)]


def test_a_cited_declaration_file_that_types_another_javascript_declaration_stays_out(tmp_path):
    """L234: a citation lifts the folder rule alone. dist/server.d.ts types lib/server.js, another declaration of
    the name, so it is no candidate for lib/client.js though the map cites it; a cited file comes after the one
    beside the JavaScript declaration, which alone is offered when nothing cites the other; and a file another
    name's entry cites is not this name's."""
    client, server = {**UID_LIB, "file": "lib/client.js"}, {**UID_LIB, "file": "lib/server.js"}
    typed = {**UID_DTS, "file": "dist/server.d.ts", "cited": True}
    skill = "# lx\n\n## uid\n\n`uid(length?: number): string`\n\nImplemented in `uid` [AST:lib/client.js:L4]\n"
    file, check = _uid_check(_plan_in(tmp_path / "a", {"SKILL.md": skill}, [UID_FORM], [client, server], [typed]))
    assert file == "lib/client.js" and "candidates" not in check
    beside, far = {**UID_DTS, "file": "lib/index.d.ts"}, {**UID_DTS, "file": "dist/index.d.ts"}
    for mark, last in (({}, []), ({"cited": True}, ["dist/index.d.ts"])):
        plain = {"SKILL.md": "# lx\n\n## uid\n\n`uid(length?: number): string`\n"}
        _, check = _uid_check(_plan_in(tmp_path / f"b{len(last)}", plain, [UID_FORM], [UID_LIB],
                                       [beside, {**far, **mark}]))
        assert [c["file"] for c in check["candidates"]] == ["lib/index.js", "lib/index.d.ts", *last]
    _, check = _uid_check(_plan_in(tmp_path / "own", plain, [UID_FORM], [{**UID_LIB, "file": "dist/index.js"}],
                                   [{**far, "cited": True}]))
    assert [c["file"] for c in check["candidates"]] == ["dist/index.js", "dist/index.d.ts"]  # beside it: once
    other = "# lx\n\n## uid\n\n`uid(length?: number): string`\n\n## other\n\n`other()` [AST:dist/index.d.ts:L6]\n"
    _, check = _uid_check(_plan_in(tmp_path / "c", {"SKILL.md": other}, [UID_FORM], [UID_LIB],
                                   [{**UID_DTS, "file": "dist/index.d.ts"}]))
    assert "candidates" not in check


def test_a_citation_lifts_the_folder_rule_for_its_own_form_s_declaration_file_alone(tmp_path):
    """L234: only a form's own citation lifts the folder rule. One that heads a block of two forms of the name is
    neither's, as for the declaration a form is bound to; over a block of one it is that form's."""
    typed = [{**UID_DTS, "file": "dist/index.d.ts"}]
    heads = ("# lx\n\n```ts\n// [AST:dist/index.d.ts:L6]\n\nuid(length?: number): string\n{}\n```\n")
    for folder, last, files in (("two", "uid(n: number): string", []), ("one", "", ["lib/index.js", "dist/index.d.ts"])):
        forms = [{**UID_FORM, "at": "SKILL.md:6"}, {**UID_FORM, "params": "n: number", "at": "SKILL.md:7"}]
        _, check = _uid_check(_plan_in(tmp_path / folder, {"SKILL.md": heads.format(last)}, forms[:1 + bool(last)],
                                       [UID_LIB], typed))
        assert [c["file"] for c in check.get("candidates", [])] == files


def test_a_deep_tier_doc_check_takes_the_declaration_file_candidate_too(tmp_path):
    """#1354 review prose F7: a Deep-tier check of a name documented only by its members, at a JavaScript class
    the declaration file beside it types, lists that file among its candidates, as a form's check does."""
    record = {"name": "Client", "kind": "class", "file": "src/index.js", "line": 1,
              "signatureLine": "export class Client {", "origin": "extraction"}
    typed = {"name": "Client", "kind": "class", "file": "src/index.d.ts", "line": 1,
             "signatureLine": "export declare class Client {"}
    entry = {"name": "Client", "kind": "class", "properties": ["host: string"], "at": "SKILL.md:5"}
    _write(tmp_path / "skill" / "SKILL.md", "# c\n\n## Client\n\n`Client` holds `host: string`.\n")
    plan = mod.plan([entry], ["Client"], [record], str(tmp_path / "skill"), [typed], None, True)
    [group] = plan["files"]
    [check] = group["checks"]
    assert check["candidates"] == [{"file": "src/index.js", "line": 1, "signatureLine": "export class Client {"},
                                   {"file": "src/index.d.ts", "line": 1,
                                    "signatureLine": "export declare class Client {"}]


_ONLY_LISTED = "Signature Accuracy leaves out `default`, which only an export list in a `.js` file names"
_LISTS = "import createFoo from './src/core.js';\nexport { createFoo as default };\n"
_TAKES = "(options, callback) {}\n"
# {case: (package foo-bar's files, the file and line a signature documented under `createFoo` is compared at, or None)}
LISTED_DEFAULTS = {
    "declared-as-default": ({"index.js": _LISTS, "src/core.js": f"export default function createFoo{_TAKES}"}, ("src/core.js", 1)),
    "a-named-export": ({"index.js": "export { createFoo as default } from './src/core.js';\n",
                        "src/core.js": f"const a = 1;\nexport function createFoo{_TAKES}"}, ("src/core.js", 2)),
    "in-the-list-alone": ({"index.js": f"function createFoo{_TAKES}export {{ createFoo as default }};\n"}, None),
    "another-file-s-default-beside-it": ({"index.js": f"function createFoo{_TAKES}export {{ createFoo as default }};\n",
                                         "src/core.js": "export default function createBar(name) {}\n"}, None),
}


def _planned(plan):
    return [(check["name"], group["file"], check["line"]) for group in plan["files"] for check in group["checks"]]


def _from_source(tmp_path, tree, documented, entry="index.js", *flags, cites=None):
    """(plan, score, the inventory's path, the surface's) of a skill that documents `{name: its parameters}` for the
    package foo-bar of `tree`, each form citing the line of the entry point that lists the default, or `cites`, and every
    check of the plan answered with a mismatch."""
    for rel, text in {"package.json": json.dumps({"name": "foo-bar", "main": f"./{entry}"}), **tree}.items():
        _write(tmp_path / "src" / rel, text)
    extraction, surface = str(tmp_path / "extract-full.json"), str(tmp_path / "surface.json")
    proc = subprocess.run([sys.executable, str(EXTRACTOR), "--mode", "full", "--source-root", str(tmp_path / "src"),
                           "--head-cap", "0", "--output", extraction], capture_output=True, text=True, timeout=600)
    if proc.returncode == 3:
        pytest.skip("the extractor found no ast-grep it can run")
    proc = subprocess.run([sys.executable, str(LOADER), "surface", "--extraction", extraction, "--output", surface],
                          capture_output=True, text=True, timeout=600)
    assert proc.returncode == 0, proc.stderr
    _write(tmp_path / "skill" / "SKILL.md", "# D\n\n" + "".join(
        f"`{name}({params})` makes one [SRC:{cites or entry + ':L1'}]\n" for name, params in documented.items()))
    inventory = _write(tmp_path / "inventory.json", {"cross_check_mismatches": [], "exports": [
        {"name": name, "kind": "function", "params": params, "description": "makes one", "at": f"SKILL.md:{n}"}
        for n, (name, params) in enumerate(documented.items(), 3)]})
    path = str(tmp_path / "signature-plan.json")
    proc = _run("plan", "--inventory", inventory, "--surface", surface, "--skill-dir", str(tmp_path / "skill"), *flags, "--output", path)
    assert proc.returncode == 0, proc.stderr
    plan = json.loads(Path(path).read_text(encoding="utf-8"))
    results = _write(tmp_path / "signatures.txt", json.dumps([{"file": file, "signature_mismatches": [
        {"name": name, "line": line, "source_sig": "(options, callback)", "documented_sig": "(opts)", "issue": "no `callback`"}]}
        for name, file, line in _planned(plan)]))
    out = json.loads(_run("score", "--inventory", inventory, "--surface", surface, "--plan", path, "--results", results,
                          "--gaps-output", str(tmp_path / "gaps.json")).stdout)
    return plan, out, inventory, surface


@pytest.mark.skipif(AST_GREP_PIN.binary() is None, reason=AST_GREP_PIN.skip_reason())
@pytest.mark.parametrize("beside", ["export const one = 1;\n", ""], ids=["beside-a-name", "alone"])
@pytest.mark.parametrize("case", LISTED_DEFAULTS)
def test_a_listed_default_leaves_the_check_of_the_name_its_file_gives_it(tmp_path, case, beside):
    """End to end, for a default a `.js` file names in an export list: a signature documented under the name its own file
    gives it is compared where it was before the default was found, at that export. Under the package's name none is, nor
    one of a default no file exports under a name. Coverage counts the documented names once, as the default."""
    tree, at = LISTED_DEFAULTS[case]
    tree = {rel: text + (beside if rel == "index.js" else "") for rel, text in tree.items()}
    plan, out, inventory, surface = _from_source(tmp_path, tree, {"createFoo": "opts", "fooBar": "opts"})
    assert json.loads(Path(surface).read_text(encoding="utf-8"))["extraction"]["otherNames"] == {"default": ["createFoo", "fooBar"]}
    checks = _planned(plan)
    assert (checks, plan["notCompared"]) == ([("createFoo", *at)] if at else [], [])
    assert [(g["severity"], g["title"]) for g in out["gapRecords"]] == [("Critical", "Signature mismatch: createFoo")] * len(checks)
    proc = subprocess.run([sys.executable, str(SCRIPTS / "reconcile-coverage.py"), "--denominator-source", "barrel",
                           "--surface", surface, "--inventory", inventory, "--skill-dir", str(tmp_path / "skill")],
                          capture_output=True, text=True, timeout=600)
    coverage = json.loads(proc.stdout)
    missing = ["one"] if beside else []
    assert (coverage["documented"], coverage["missing"], coverage["stale"]) == (1, missing, []), coverage


@pytest.mark.skipif(AST_GREP_PIN.binary() is None, reason=AST_GREP_PIN.skip_reason())
@pytest.mark.parametrize("flags, cites", [((), None), (("--doc-errors",), None), ((), "src/core.js:L1"), ((), "src/core.js:L2")],
                         ids=["forge", "deep", "citing-its-line", "citing-a-line-with-none"])
@pytest.mark.parametrize("beside", [{}, {"one": "a"}], ids=["alone", "beside-a-name"])
@pytest.mark.parametrize("params, typings", [
    ("options, callback", ""), ("nope", ""),
    ("options: Options, callback?: Done", "declare function createFoo(options: Options, callback?: Done): Foo;\nexport default createFoo;\n"),
], ids=["right", "wrong", "typed-beside-it"])
def test_a_signature_documented_under_a_listed_default_is_not_compared(tmp_path, params, typings, beside, flags, cites):
    """Only the list gives the name, as no release before read it: no check, no gap, and the score of the other names
    alone. The plan lists the name, and score says why. A citation of the file that defines it gives it no check either."""
    tree = {"index.js": _LISTS + "export function one(a) {}\n", "src/core.js": f"export default function createFoo{_TAKES}",
            **({"index.d.ts": typings} if typings else {})}
    plan, out, *_ = _from_source(tmp_path, tree, {"default": params, **beside}, "index.js", *flags, cites=cites)
    assert (_planned(plan), plan["notCompared"]) == ([("one", "index.js", 3)] * len(beside), ["default"])
    assert (out["totalDocumented"], out["signatureAccuracy"]) == ((1, 0.0) if beside else (0, 100.0))
    assert [g["title"] for g in out["gapRecords"]] == ["Signature mismatch: one"] * len(beside)
    assert [w for w in out["warnings"] if "leaves out" in w] == [_ONLY_LISTED]


_TYPED = "(options: Options, callback?: Done): Foo;\n"


@pytest.mark.skipif(AST_GREP_PIN.binary() is None, reason=AST_GREP_PIN.skip_reason())
@pytest.mark.parametrize("cites", ["index.js:L1", "index.d.ts:L1", "src/core.js:L1"])
@pytest.mark.parametrize("params", ["options, callback", "nope", "options: Options, callback?: Done"],
                         ids=["right", "wrong", "typed"])
@pytest.mark.parametrize("beside", [{}, {"one": "a"}], ids=["alone", "beside-a-name"])
@pytest.mark.parametrize("typings, line, internal", [
    ("// types\nexport { default } from './src/core.js';\n", 2, False),
    (f"declare function createFoo{_TYPED}export {{ createFoo as default }};\n", 1, True),
], ids=["passed-on", "listed"])
def test_a_default_an_index_d_ts_gives_too_is_compared_at_that_file(tmp_path, typings, line, internal, beside, params, cites):
    """remark-gfm and rehype-raw: every release read the `default` of the `index.d.ts` beside the `.js` file that lists
    it, and compares a signature with it. Beside another public name only a declaration is read, and no name passed on."""
    tree = {"index.js": _LISTS + ("export function one(a) {}\n" if beside else ""), "index.d.ts": typings,
            "src/core.js": f"export default function createFoo{_TAKES}"}
    plan, out, _, surface = _from_source(tmp_path, tree, {"default": params, **beside}, cites=cites)
    compared = internal or not beside
    checks = [("default", "index.d.ts", line)] * compared + [("one", "index.js", 3)] * len(beside)
    assert (sorted(_planned(plan)), plan["notCompared"]) == (checks, [] if compared else ["default"])
    assert (out["totalDocumented"], out["matchingSignatures"]) == (len(checks), 0)
    assert sorted(g["title"] for g in out["gapRecords"]) == [f"Signature mismatch: {name}" for name, *_ in checks]
    assert (_ONLY_LISTED in out["warnings"]) is not compared
    read = json.loads(Path(surface).read_text(encoding="utf-8"))
    assert sorted((r["file"], r["origin"]) for r in read["exports"] if r["name"] == "default") == [
        ("index.d.ts", "extraction")] * (not beside) + [("src/core.js", "listed-default")]
    assert read["sets"]["all"] == ["default", *beside]


@pytest.mark.skipif(AST_GREP_PIN.binary() is None, reason=AST_GREP_PIN.skip_reason())
def test_a_default_listed_in_the_typescript_file_it_is_traced_to_is_compared_there(tmp_path):
    tree = {"index.js": "export { default } from './src/core.ts';\nexport function one(a) {}\n",
            "src/core.ts": f"function createFoo{_TYPED.strip()[:-1]} {{}}\nexport {{ createFoo as default }};\n"}
    plan, out, *_ = _from_source(tmp_path, tree, {"default": "nope"})
    assert (_planned(plan), plan["notCompared"], len(out["gapRecords"])) == ([("default", "src/core.ts", 1)], [], 1)


_PASSED = "export { default } from '%s';\n"


@pytest.mark.skipif(AST_GREP_PIN.binary() is None, reason=AST_GREP_PIN.skip_reason())
@pytest.mark.parametrize("more, at, records, internal", [
    ({"types/index.d.ts": _PASSED % "../src/core.js"}, "types/index.d.ts", ["types/index.d.ts"], []),
    ({"index.d.ts": _PASSED % "./src/core.js", "types/index.d.ts": _PASSED % "../src/core.js"}, "index.d.ts", ["index.d.ts"], []),
    ({"index.d.ts": _PASSED % "./src/core.js", "a.py": "def default(x):\n    return x\n"}, "a.py", ["a.py", "index.d.ts"], []),
    ({"index.d.ts": _PASSED % "./src/core.js", "z.py": "def other(x):\n    return x\n"}, "index.d.ts", ["index.d.ts"], []),
    ({"index.d.ts": _PASSED % "./src/core.js", "src/old.js": "export function createFoo(opts) {}\n"}, "index.d.ts",
     ["index.d.ts"], []),
    ({"index.js": _LISTS + "export const one = 1;\n", "index.d.ts": f"declare function createFoo{_TYPED}export {{ createFoo as default }};\n"},
     "index.d.ts", [], ["index.d.ts"]),
], ids=["in-a-later-file", "in-two-files", "beside-a-python-default", "beside-a-python-name", "beside-a-namesake", "beside-a-name"])
def test_a_default_other_files_give_too_is_read_as_if_none_were_listed(tmp_path, more, at, records, internal):
    """What every release reads for `default` in such a library, beside the record of the listed one."""
    tree = {"index.js": _LISTS, "src/core.js": f"function createFoo{_TAKES}export {{ createFoo as default }};\n", **more}
    plan, *_, surface = _from_source(tmp_path, tree, {"default": "nope"})
    assert ([(name, file) for name, file, _ in _planned(plan)], plan["notCompared"]) == ([("default", at)], [])
    read = json.loads(Path(surface).read_text(encoding="utf-8"))
    assert [r["file"] for r in read["exports"] if r["name"] == "default" and r["origin"] == "extraction"] == records
    assert [d["file"] for d in read["internalDeclarations"] if d["name"] == "default"] == internal
    assert [d["file"] for d in read["otherDeclarations"] if d["name"] == "default"] == []


@pytest.mark.skipif(AST_GREP_PIN.binary() is None, reason=AST_GREP_PIN.skip_reason())
def test_a_listed_default_has_no_other_declaration(tmp_path):
    """Split-Body Sources sets two forms of `default` against its records and other declarations: a namesake of the name
    its file gives it is neither, so it settles no pair."""
    tree = {"index.js": _LISTS, "src/core.js": f"export default function createFoo{_TAKES}",
            "src/old.js": "export function createFoo(opts) {}\n"}
    *_, surface = _from_source(tmp_path, tree, {"default": "opts"})
    read = json.loads(Path(surface).read_text(encoding="utf-8"))
    assert [d for d in read["otherDeclarations"] + read["internalDeclarations"] if d["name"] == "default"] == []


@pytest.mark.skipif(AST_GREP_PIN.binary() is None, reason=AST_GREP_PIN.skip_reason())
@pytest.mark.parametrize("entry, text, at", [
    ("index.js", f"export default function createFoo{_TAKES}", 1),
    ("index.ts", f"function createFoo{_TAKES}export {{ createFoo as default }};\n", 1)], ids=["declared", "listed-in-typescript"])
def test_any_other_default_is_compared_as_before(tmp_path, entry, text, at):
    plan, out, *_ = _from_source(tmp_path, {entry: text}, {"default": "nope"}, entry)
    assert (_planned(plan), plan["notCompared"], out["signatureAccuracy"]) == ([("default", entry, at)], [], 0.0)
    assert _ONLY_LISTED not in out["warnings"]


_LISTED = {"name": "default", "kind": "class", "file": "index.js", "line": 1, "signatureLine": "class Client {", "origin": "listed-default"}


def _over(tmp_path, exports, inventory, results=()):
    surface = _write(tmp_path / "surface.json", {"exports": exports, "sets": {"all": sorted({e["name"] for e in exports})}})
    inventory = _write(tmp_path / "inventory.json", {"cross_check_mismatches": [], "exports": inventory})
    path = str(tmp_path / "plan.json")
    assert _run("plan", "--inventory", inventory, "--surface", surface, "--output", path).returncode == 0
    answers = _write(tmp_path / "signatures.txt", json.dumps([*results]))
    return json.loads(Path(path).read_text(encoding="utf-8")), [json.loads(_run(
        "score", "--inventory", inventory, "--surface", surface, *more, "--surface-set", "all", "--results", answers).stdout)
        for more in (("--plan", path), ())]


def test_a_listed_default_s_class_gives_no_method_check_and_no_type(tmp_path):
    """Type Coverage and a documented method of the class read no record of it, with a plan or without one."""
    plan, scores = _over(tmp_path, [_LISTED], [
        {"name": "default", "kind": "class", "params": "a", "description": "d", "at": "SKILL.md:3"},
        {"name": "connect", "owner": "default", "kind": "method", "params": "b", "description": "d", "at": "SKILL.md:4"}])
    assert (_planned(plan), plan["notCompared"]) == ([], ["default"])
    for out in scores:
        assert (out["totalDocumented"], out["totalTypes"], _ONLY_LISTED in out["warnings"]) == (0, 0, True)


def test_a_default_another_language_declares_beside_it_is_compared(tmp_path):
    """A Python function called `default` is a declaration of its own."""
    other = {"name": "default", "kind": "function", "file": "a.py", "line": 2, "signatureLine": "def default(a):", "origin": "extraction"}
    plan, scores = _over(tmp_path, [_LISTED, other], [
        {"name": "default", "kind": "function", "params": "a", "description": "d", "at": "SKILL.md:3"}],
        [{"file": "a.py", "signature_mismatches": []}])
    assert (_planned(plan), plan["notCompared"]) == ([("default", "a.py", 2)], [])
    for out in scores:
        assert (out["totalDocumented"], out["matchingSignatures"], _ONLY_LISTED in out["warnings"]) == (1, 1, False)


def test_a_listed_default_is_named_in_order_with_a_name_no_record_places(tmp_path):
    placeless = {"name": "abacus", "kind": "function", "file": None, "line": None, "signatureLine": None, "origin": "provenance"}
    plan, scores = _over(tmp_path, [_LISTED, placeless, {**placeless, "name": "zip"}], [
        {"name": name, "kind": "function", "params": "a", "description": "d", "at": f"SKILL.md:{n}"}
        for n, name in enumerate(("zip", "default", "abacus"), 3)])
    assert (_planned(plan), plan["notCompared"]) == ([], ["abacus", "default", "zip"])
    assert all(_ONLY_LISTED in out["warnings"] for out in scores)


def test_a_listed_default_no_signature_documents_is_named_nowhere(tmp_path):
    plan, scores = _over(tmp_path, [_LISTED], [{"name": "default", "kind": "class", "description": "d", "at": "SKILL.md:3"}])
    assert (plan["notCompared"], [_ONLY_LISTED in out["warnings"] for out in scores]) == ([], [False, False])
