#!/usr/bin/env python3
"""Analyze Source's step-by-step chain: one opening question, one gate per
step, a shared [D] handler, units deferred by the stated goal, each unit's
own project path and ref carried into its brief, and the customization
surface (#602, #594, #596, #599, #600).

Step prose is not executed by any test, so these checks pin the prose and
run the commands it documents, filled in as an agent fills them:

- init asks at most one opening question, reads the invocation first,
  binds --target-ref and resolves each path's ref once into `refs`;
  generate-briefs writes each unit's ref and project path into its brief
  through the brief writer, and an [auto] run that falls back keeps its pin.
- scan-root.md makes each project path's scan root: a shorthand is cloned
  over https, and a package folder of a local repository with a ref is read
  from a copy at the ref (the documented commands run on a fixture).
- identify-units lets skf-disqualify-candidates.py list each boundary's
  files under the project path's scan root and hands each unit's list to
  skf-detect-language.py by file: the documented commands run on a fixture.
- Each unit's scope patterns come from skf-detect-language.py
  scope-patterns, a composite's from the union of its constituents', and
  reach the recommendation card and the brief; Step E counts the demo files
  and scores the registry candidates with skf-detect-registry.py (#1125).
- #1126: identify-units saves Step A's records and Step C's names to the
  run folder, and section 3's skf-disqualify-candidates.py units call
  merges them with the model's judgments into the units file, with each
  unit's language and scope patterns, and prints the unit tables;
  map-and-detect reads that file and builds each project path's units JSON
  with skf-count-imports.py units-from, and the import matrix and the
  scan catalogs are helper output: the documented calls run on fixtures, and
  no unit, catalog or matrix table is typed. Step A prints no record shape,
  Step B points at the heuristics' rules 3 and 4, map-and-detect section 2
  is one sentence, and continue.md sends a report without a units file back
  to identify-units.
- Every step-by-step gate keeps one menu and records its headless default
  in the run sink; each documented decision passes the envelope schema's
  gate enum through the emitter and reaches `headless_decisions`.
- Both [D] handlers load discover-additional-source.md, which declares the
  `<stem>Helper` path of every helper it calls, maps units through the same
  map-unit-exports.md as map-and-detect, and leaves map-and-detect's
  sections for its own section 7 to write.
- An interactive run defers the units outside the stated goal; a headless
  run never does.
- step-auto-scope.md loads its coexistence, split and corpora branches
  from their own files, and honours the hints.
- customize.toml keeps only the settings a stage reads.
- #1127: generate-briefs section 3b checks names and sources with one
  helper call and no longer checks the forge tier or a language list,
  and its headless halt stays.
- #1128: the Invocation Contract table lives in
  references/invocation-contract.md, which SKILL.md points headless
  callers to, and step-shape-detect.md no longer restates the shape
  detection call or the corpora rule step-auto-scope.md owns.
"""

from __future__ import annotations

import json
import re
import shlex
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

REPO = Path(__file__).resolve().parent.parent
SRC = REPO / "skills"
AN = SRC / "skf-analyze-source"
REFS = AN / "references"
SCRIPTS = SRC / "bmod-skf" / "scripts"
EMITTER = SCRIPTS / "skf-emit-result-envelope.py"
WRITER = SCRIPTS / "skf-write-skill-brief.py"
DISQUALIFY = SCRIPTS / "skf-disqualify-candidates.py"
REGISTRY = SCRIPTS / "skf-detect-registry.py"
INVENTORY = SCRIPTS / "skf-skill-inventory.py"
SCHEMA = json.loads((SCRIPTS / "schemas" / "skf-analyze-result-envelope.v1.json").read_text(encoding="utf-8"))
GATE_ENUM = SCHEMA["properties"]["headless_decisions"]["items"]["properties"]["gate"]["enum"]
PREFIX = "SKF_ANALYZE_RESULT_JSON: "

SKILL = AN / "SKILL.md"
CONTRACT = REFS / "invocation-contract.md"
CUSTOMIZE = AN / "customize.toml"
INIT = REFS / "init.md"
SCAN = REFS / "scan-project.md"
SCAN_ROOT = REFS / "scan-root.md"
UNIT_EXPORTS = REFS / "map-unit-exports.md"
IDENTIFY = REFS / "identify-units.md"
MAP = REFS / "map-and-detect.md"
RECOMMEND = REFS / "recommend.md"
GENERATE = REFS / "generate-briefs.md"
DISCOVER = REFS / "discover-additional-source.md"
HEURISTICS = REFS / "unit-detection-heuristics.md"
AUTO = REFS / "step-auto-scope.md"
COEXIST = REFS / "step-auto-scope-coexistence.md"
SPLIT = REFS / "step-auto-scope-split.md"
CORPORA = REFS / "step-auto-scope-corpora.md"
HEADLESS = REFS / "headless-contract.md"
CHAIN = [SCAN, IDENTIFY, MAP, RECOMMEND, GENERATE]
RECORD = 'uv run {emitEnvelopeHelper} record --workflow skf-analyze-source --run-dir "{run_dir}" --decision < "{run_dir}/decision.json"'
HALT = 'uv run {emitEnvelopeHelper} emit-halt --workflow skf-analyze-source --run-dir "{run_dir}" --target stderr < "{run_dir}/halt.json"'


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _section(text: str, start: str, end: str | None) -> str:
    assert text.count(start) == 1, f"expected exactly one {start!r}"
    body = text[text.index(start):]
    if end is not None:
        assert end in body, f"marker {end!r} missing after {start!r}"
        body = body[:body.index(end)]
    return body


def _frontmatter(text: str) -> str:
    return text.split("\n---\n", 1)[0]


def _bash_lines(text: str) -> list[str]:
    lines = []
    for m in re.finditer(r"^( *)```bash\n(.*?)^\1```", text, flags=re.M | re.S):
        lines += [line.strip() for line in m.group(2).split("\n") if line.strip()]
    return lines


def _argv(command: str, values: dict) -> list[str]:
    words = []
    for word in shlex.split(re.sub(r"\{([\w-]+)\}", r"@@\1@@", command)):
        words.append(re.sub(r"@@([\w-]+)@@", lambda m: values[m.group(1)], word))
    assert words[:2] == ["uv", "run"], words
    return [sys.executable, *words[2:]]


def _run(command: str, values: dict, stdin: bytes | None = None) -> subprocess.CompletedProcess:
    command, _, source = command.partition(" < ")
    if source:
        path = re.sub(r"\{([\w-]+)\}", lambda m: values[m.group(1)], source.strip().strip('"'))
        stdin = Path(path).read_bytes()
    return subprocess.run(_argv(command, values), input=stdin, capture_output=True, timeout=120)


def _run_dir(tmp_path: Path) -> Path:
    run_dir = tmp_path / "_bmad-output" / ".skf-run" / "skf-analyze-source-Ab3dE5gH"
    run_dir.mkdir(parents=True)
    return run_dir


# --------------------------------------------------------------------------
# One opening question (#602 item 4); the ref pins reach the briefs (#594)
# --------------------------------------------------------------------------


def test_init_asks_at_most_one_opening_question():
    opening = _section(_read(INIT), "### 3. Opening Question", "### 4. Validate the Inputs")
    for needle in ("Read the invocation first", "A flag wins over the message", "ask at most one question",
                   "**A path and a goal:** ask nothing", "a headless run never reads one from the message",
                   'HARD HALT (exit code 2, `halt_reason: "input-missing"`, phase `init:3`)'):
        assert needle in opening, needle
    assert opening.count("Wait for the answer") == 1
    text = _read(INIT)
    for gone in ("What are you hoping to get out of this analysis?", "Do you have scope hints to narrow",
                 "### 4. Collect Optional Scope Hints", "Otherwise prompt as today"):
        assert gone not in text, gone
    # The stale-report check asks the same question, once.
    assert "ask section 3's opening question now" in _section(text, "### 1.", "### 2. Verify")


def test_target_ref_is_bound_validated_and_persisted():
    text = _read(INIT)
    pins = _section(text, "**Ref pins:**", "### 5.")
    assert "`target_ref` ← it" in pins and "mutually exclusive" in pins
    assert "Resolve each project path's **ref** once, here: its `--target-refs` entry, else `target_ref`, else none" in pins
    assert "Every later step reads a path's ref from `refs` alone" in pins
    frontmatter = _section(text, "### 6. Create Analysis Report", "### 7.")
    assert "target_ref: '{target_ref, or empty}'" in frontmatter
    assert "refs: {each project path with a ref: its ref}" in frontmatter
    assert "project_paths[0]" not in "".join(_read(p) for p in REFS.glob("*.md"))


def test_the_ref_rule_is_stated_once():
    """init resolves each path's ref into `refs`; the later steps read it there."""
    for path in REFS.glob("*.md"):
        text = _read(path)
        assert "`constituent_refs` entry" not in text, path.name
        if path != INIT:
            assert "else `target_ref`" not in text, path.name
    for path in (SCAN, RECOMMEND, GENERATE, SCAN_ROOT, DISCOVER):
        assert "`refs`" in _read(path), path.name


def test_an_auto_run_that_falls_back_keeps_its_pin():
    text = _read(AUTO)
    exit1 = next(line for line in text.splitlines() if line.startswith("- **Exit 1 (unknown shape):**"))
    assert "`target_ref: '{pinned_ref}'`" in exit1 and "`refs: {each project path: '{pinned_ref}'}`" in exit1
    assert '`{pinned_ref_type}` is `"tag"` or `"branch"`' in exit1
    assert exit1.index("refs:") < exit1.index("execute `references/scan-project.md`")


@pytest.mark.parametrize("ref", ["v2.1.0", "release/next", None], ids=["tag", "branch", "no-ref"])
def test_each_brief_gets_its_unit_ref_and_project_path(tmp_path, ref):
    """generate-briefs' context carries the unit's ref and source; the writer keeps them."""
    text = _read(GENERATE)
    mapping = _section(text, "**Field mapping:**", "Write each unit's context")
    assert "| source_repo | The unit's project path" in mapping
    assert "| target_ref | The unit's ref: its project path's entry in `refs`, else null" in mapping
    [template] = re.findall(r"```json\n(\{.*?\})\n```", _section(text, "### 2. Build Each Brief's Context", "### 3."),
                            flags=re.S)
    values = {"unit-name": "auth", "the unit's ref, or null": ref, "version, or null": None,
              "source_repo": "https://github.com/acme/mono", "language": "typescript",
              "description": "Auth helpers. Use when signing users in.", "forge_tier": "Forge",
              "current_date": "2026-10-01", "author_name": "armel", "scope.type": "full-library",
              "scope.include": "packages/auth/**", "scope.exclude": "**/tests/**", "scope.notes": "Auth package."}
    filled = re.sub(r'"\{([^{}"]+)\}"', lambda m: json.dumps(values[m.group(1)]), template)
    context = json.loads(filled)
    run_dir = _run_dir(tmp_path)
    (run_dir / "brief-auth.json").write_bytes(json.dumps(context).encode("utf-8"))
    target = tmp_path / "forge" / "auth" / "skill-brief.yaml"
    proc = subprocess.run([sys.executable, str(WRITER), "write", "--target", str(target), "--from-flat"],
                          input=(run_dir / "brief-auth.json").read_bytes(), capture_output=True, timeout=60)
    assert proc.returncode == 0, proc.stderr
    brief = target.read_text(encoding="utf-8")
    assert "source_repo: https://github.com/acme/mono" in brief
    assert ("target_ref:" in brief) is (ref is not None)
    if ref:
        assert ref in brief


# --------------------------------------------------------------------------
# Each unit is listed and named under its own project path (W3 handoffs)
# --------------------------------------------------------------------------


def _fill(text: str, values: dict) -> str:
    return re.sub(r"\{([\w-]+)\}", lambda m: values[m.group(1)], text)


def _run_saved(call: str, values: dict, stdin: bytes | None = None) -> subprocess.CompletedProcess:
    """Run a documented `<command> > "<file>" [<<'HEREDOC']` line, `stdin` the heredoc, and save its stdout
    where the line sends it."""
    command, _, out = call.partition(" <<")[0].partition(" > ")
    proc = _run(command, values, stdin=stdin)
    assert proc.returncode == 0, proc.stderr
    target = Path(_fill(out.strip().strip('"'), values))
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(proc.stdout)
    return proc


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
def test_the_documented_step_a_naming_and_units_calls_run_on_a_scan_root(tmp_path):
    """#1126: identify-units Step A saves each boundary's record (listed under the scan root), Step C saves
    the names, and §3's call merges them with the judgments into the units file, with the unit's language
    and scope patterns from its tree_file, and prints its row: no file list, record or row is typed."""
    text = _read(IDENTIFY)
    lines = _bash_lines(text)
    [step_a] = [line for line in lines if "{disqualifyCandidatesHelper} filter" in line]
    [naming] = [line for line in lines if "{skillInventoryHelper} derive-name" in line]
    [units_call] = [line for line in lines if "{disqualifyCandidatesHelper} units" in line]
    scan_root = tmp_path / "source-1"
    for rel, data in {"packages/auth/package.json": b'{"name": "@acme/auth"}\n',
                      "packages/auth/tsconfig.json": b"{}\n",
                      "packages/auth/src/a.ts": b"export const a = 1;\n" * 40,
                      "packages/auth/src/b.ts": b"export const b = 2;\n" * 40,
                      "packages/auth/src/c.ts": b"export const c = 3;\n" * 40,
                      "packages/auth/docs/package.json": b'{"name": "docs", "private": true}\n'}.items():
        (scan_root / rel).parent.mkdir(parents=True, exist_ok=True)
        (scan_root / rel).write_bytes(data)
    subprocess.run(["git", "init", "-q"], cwd=scan_root, check=True, capture_output=True, timeout=60)
    run_dir = _run_dir(tmp_path)
    values = {"disqualifyCandidatesHelper": str(DISQUALIFY), "scan_root": str(scan_root),
              "run_dir": str(run_dir), "i": "1", "skillInventoryHelper": str(INVENTORY),
              "detectRegistryHelper": str(REGISTRY), "project_path": "https://github.com/acme/mono",
              "unitsFile": str(tmp_path / "forge" / "analyze-source-units-mono.json")}
    _run_saved(step_a, values, stdin=json.dumps([{"name": "auth", "path": "packages/auth"}]).encode("utf-8"))
    envelope = json.loads((run_dir / "filter-1.json").read_text(encoding="utf-8"))
    assert envelope["project_path"] == "https://github.com/acme/mono"
    [record] = envelope["kept"]
    assert record["manifest"]["name"] == "@acme/auth" and record["files_count"] == 3
    # Step C names it from its record, into the file §3 reads.
    entry = {"target": record["path"], "manifest_name": record["manifest"]["name"],
             "private": record["manifest"]["private"]}
    _run_saved(naming, values, stdin=json.dumps([entry]).encode("utf-8"))
    assert json.loads((run_dir / "unit-names.json").read_text(encoding="utf-8"))["names"][0]["name"] == "acme-auth"
    # §3: the judgment, then the merge. The language and the scope patterns come from the record's tree_file.
    judgment = {"project_path": values["project_path"], "path": "packages/auth", "status": "new",
                "boundary_type": "package", "scope_type": "full-library", "confidence": "high",
                "rationale": "strong: 2; demo 0/6"}
    (run_dir / "unit-judgments.json").write_bytes(json.dumps([judgment]).encode("utf-8"))
    proc = _run(units_call, values)
    assert proc.returncode == 0, proc.stderr
    [unit] = json.loads(Path(values["unitsFile"]).read_text(encoding="utf-8"))["units"]
    assert (unit["name"], unit["language"], unit["language_detection"]["confidence"]) == ("acme-auth", "typescript",
                                                                                         "high")
    assert unit["scope"]["include"] == ["packages/auth/src/**/*.ts"]
    assert "**/*.test.ts" in unit["scope"]["exclude"]
    rows = proc.stdout.decode("utf-8").splitlines()
    assert ("| acme-auth | https://github.com/acme/mono | packages/auth | package | full-library | 3 | "
            "packages/auth/package.json (@acme/auth, npm) | strong: 2; demo 0/6 | high | new |") in rows
    assert any(row.startswith("| acme-auth | typescript | typescript | high | packages/auth/src/**/*.ts |")
               for row in rows)
    calls = [line.replace("{the unit's tree_file}", record["tree_file"]) for line in lines
             if "{detectRegistryHelper}" in line]
    # Step E counts the demo files and scores the registry candidates of the same list.
    demo_call, registry_call = [line for line in calls if "{detectRegistryHelper}" in line]
    demo = _run(demo_call, values)
    assert demo.returncode == 0, demo.stderr
    assert (json.loads(demo.stdout)["files_listed"], json.loads(demo.stdout)["excluded"]) == (6, 0)
    registry = _run(registry_call, values)
    assert registry.returncode == 0, registry.stderr
    assert (json.loads(registry.stdout)["candidates"], json.loads(registry.stdout)["selected"]) == ([], None)


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
def test_the_documented_discover_calls_add_the_new_path_to_the_units_file(tmp_path):
    """#1126: [D] section 3 saves the new path's records and names, its units call adds the new units to the
    units file, which keeps the report's other units, and section 4's units-from builds the new path's units
    JSON from it, with its import graph run only for a new unit that is not deferred."""
    text = _read(DISCOVER)
    lines = _bash_lines(_section(text, "### 3. Classify and Name the New Units", "### 4."))
    [filter_call] = [line for line in lines if "{disqualifyCandidatesHelper} filter" in line]
    [naming] = [line for line in lines if "{skillInventoryHelper} derive-name" in line]
    [units_call] = [line for line in lines if "{disqualifyCandidatesHelper} units" in line]
    graph = _section(text, "### 4. Map the New Units", "### 5.")
    [units_from] = [line for line in _bash_lines(graph) if " units-from " in line]
    assert "Run this block only when §3 kept a new unit that is not deferred" in graph
    scan_root = tmp_path / "source-2"
    for rel, data in {"packages/web/package.json": b'{"name": "@acme/web"}\n',
                      "packages/web/tsconfig.json": b"{}\n",
                      **{f"packages/web/src/{n}.ts": b"export const x = 1;\n" * 40 for n in "abc"}}.items():
        (scan_root / rel).parent.mkdir(parents=True, exist_ok=True)
        (scan_root / rel).write_bytes(data)
    subprocess.run(["git", "init", "-q"], cwd=scan_root, check=True, capture_output=True, timeout=60)
    run_dir = _run_dir(tmp_path)
    units_file = tmp_path / "forge" / "analyze-source-units-mono.json"
    units_file.parent.mkdir(parents=True)
    earlier = {"name": "core", "project_path": "/r", "path": ".", "status": "new", "manifest": None}
    units_file.write_bytes(json.dumps({"units": [earlier], "dropped": []}).encode("utf-8"))
    values = {"disqualifyCandidatesHelper": str(DISQUALIFY), "skillInventoryHelper": str(INVENTORY),
              "countImportsHelper": str(SCRIPTS / "skf-count-imports.py"), "scan_root": str(scan_root),
              "run_dir": str(run_dir), "i": "2", "project_path": "https://github.com/acme/web",
              "unitsFile": str(units_file)}
    _run_saved(filter_call, values, stdin=json.dumps([{"name": "web", "path": "packages/web"}]).encode("utf-8"))
    envelope = json.loads((run_dir / "filter-2.json").read_text(encoding="utf-8"))
    assert envelope["project_path"] == values["project_path"]
    [record] = envelope["kept"]
    entry = {"target": record["path"], "manifest_name": record["manifest"]["name"],
             "private": record["manifest"]["private"]}
    _run_saved(naming, values, stdin=json.dumps([entry]).encode("utf-8"))
    judgment = {"project_path": values["project_path"], "path": "packages/web", "status": "new",
                "boundary_type": "package", "scope_type": "full-library", "confidence": "high",
                "rationale": "strong: 2; demo 0/5"}
    (run_dir / "discover-2-judgments.json").write_bytes(json.dumps([judgment]).encode("utf-8"))
    proc = _run(units_call, values)
    assert proc.returncode == 0, proc.stderr
    data = json.loads(units_file.read_text(encoding="utf-8"))
    assert [(u["project_path"], u["name"]) for u in data["units"]] == [
        ("/r", "core"), ("https://github.com/acme/web", "acme-web")]
    assert data["units"][1]["language"] == "typescript"
    assert any(row.startswith("| acme-web | https://github.com/acme/web | packages/web |")
               for row in proc.stdout.decode("utf-8").splitlines())
    _run_saved(units_from, values)
    assert json.loads((run_dir / "discover-2-units.json").read_text(encoding="utf-8")) == {"units": [
        {"name": "acme-web", "path": "packages/web", "manifest_name": "@acme/web", "ecosystem": "npm"}]}


def test_a_composite_card_holds_the_union_of_its_constituents_patterns(tmp_path):
    """#1125: two crates' scope patterns, from the documented units call on each one's file list (#1126), and
    the composite's patterns as map-and-detect section 5 states them: both includes, the shared exclude once."""
    [call] = [line for line in _bash_lines(_read(IDENTIFY)) if "{disqualifyCandidatesHelper} units" in line]
    run_dir = _run_dir(tmp_path)
    records = []
    for crate in ("a", "b"):
        tree_file = run_dir / f"boundary-{crate}.txt"
        tree_file.write_bytes("".join(f"crates/{crate}/{rel}\n" for rel in (
            "Cargo.toml", "src/lib.rs", "src/parse.rs", "tests/it.rs")).encode("utf-8"))
        records.append({"name": crate, "path": f"crates/{crate}", "files_count": 2, "loc_total": 200,
                        "generated_files": [], "generated_ratio": 0.0, "signals": {}, "tree_file": tree_file.as_posix(),
                        "manifest": {"path": f"crates/{crate}/Cargo.toml", "ecosystem": "rust",
                                     "name": f"crate-{crate}", "private": False}})
    (run_dir / "filter-1.json").write_bytes(json.dumps({"project_path": "/w", "kept": records, "dropped": []}).encode())
    (run_dir / "unit-names.json").write_bytes(json.dumps({"names": [
        {"target": f"crates/{c}", "manifest_name": f"crate-{c}", "name": f"crate-{c}"} for c in "ab"]}).encode())
    (run_dir / "unit-judgments.json").write_bytes(json.dumps([
        {"project_path": "/w", "path": f"crates/{c}", "status": "new", "boundary_type": "package",
         "scope_type": "full-library", "confidence": "high", "rationale": "strong: 1"} for c in "ab"]).encode())
    units_file = tmp_path / "units.json"
    proc = _run(call, {"disqualifyCandidatesHelper": str(DISQUALIFY), "run_dir": str(run_dir), "i": "1",
                       "unitsFile": str(units_file)})
    assert proc.returncode == 0, proc.stderr
    scopes = [u["scope"] for u in json.loads(units_file.read_text(encoding="utf-8"))["units"]]
    assert [u["language"] for u in json.loads(units_file.read_text(encoding="utf-8"))["units"]] == ["rust", "rust"]
    assert [s["include"] for s in scopes] == [["crates/a/src/**/*.rs"], ["crates/b/src/**/*.rs"]]
    assert scopes[0]["exclude"] == scopes[1]["exclude"]
    rule = next(line for line in _read(MAP).splitlines() if line.startswith("   - **Scope patterns:**"))
    assert "each pattern once, in constituent order" in rule
    include = list(dict.fromkeys(g for s in scopes for g in s["include"]))
    exclude = list(dict.fromkeys(g for s in scopes for g in s["exclude"]))
    assert include == ["crates/a/src/**/*.rs", "crates/b/src/**/*.rs"]
    assert exclude == scopes[0]["exclude"], "the exclude the constituents share is listed once"


def test_each_unit_takes_its_scope_patterns_and_its_component_library_evidence_from_helpers():
    """#1125 determinism-3 and -6: the card and the brief carry the patterns
    scope-patterns computed, a composite their union, and Step E cites the
    demo count and the scored registry candidates, which the heuristics name."""
    units_call = ('uv run {disqualifyCandidatesHelper} units --filter "{run_dir}/filter-{i}.json" '
                  '--names "{run_dir}/%s" --judgments "{run_dir}/%s" --out "{unitsFile}"')
    for path, section, end, call in (
            (IDENTIFY, "### 3. Build Unit Classification Table", "### 5.",
             units_call % ("unit-names.json", "unit-judgments.json")),
            (DISCOVER, "### 3. Classify and Name the New Units", "### 4.",
             units_call % ("discover-{i}-names.json", "discover-{i}-judgments.json") + " --add")):
        body = _section(_read(path), section, end)
        assert call in _bash_lines(body), path.name
        assert "passes `unknown`" in body, path.name
        assert "{detectLanguageHelper}" not in _read(path) and "scope-patterns" not in _read(path), path.name
        frontmatter = _frontmatter(_read(path))
        assert "unitsFile: '{forge_data_folder}/analyze-source-units-{project_name}.json'" in frontmatter, path.name
        assert "detectLanguageHelper" not in frontmatter, path.name
        assert "detectRegistryHelper: '{project-root}/_bmad/skf/scripts/skf-detect-registry.py'" \
            in frontmatter.splitlines(), path.name
        text = _read(path)
        for call in ('uv run {detectRegistryHelper} demo --files-from "{the unit\'s tree_file}"',
                     'uv run {detectRegistryHelper} registry --files-from "{the unit\'s tree_file}" '
                     '--source-root "{scan_root}"'):
            assert call in _bash_lines(text), (path.name, call)
    identify = _read(IDENTIFY)
    assert ("`{disqualifyCandidatesHelper}`, `{skillInventoryHelper}` and `{detectRegistryHelper}` are SKF's "
            "`skf-disqualify-candidates.py`, `skf-skill-inventory.py` and `skf-detect-registry.py` helpers under the "
            "module root.") in identify
    step_e = next(line for line in identify.splitlines() if line.startswith("Cite in the Signals column"))
    for needle in ("`demo {excluded}/{files_listed}`", "`qualifies` is true", "`score`"):
        assert needle in step_e, needle
    assert "each unit's `tree_file` and scope patterns (`include` and `exclude`)" in identify
    # A unit §6 adds, restores or gives another language takes its patterns too.
    other = next(line for line in identify.splitlines() if line.startswith("- IF Any other:"))
    for needle in ("adds or restores from the Disqualification table takes its language and scope patterns by §4",
                   "its demo and registry counts by Step E",
                   "its name by Step C's call run again with its entry added to the others",
                   "a unit given another language takes its scope patterns again for that language"):
        assert needle in other, needle
    heuristics = _section(_read(HEURISTICS), "### Component Library Boundary", "### Composite Boundary")
    assert "a `skf-detect-registry.py registry` candidate that `qualifies`" in heuristics
    assert "`skf-detect-registry.py demo`'s `excluded` over 30% of its `files_listed`" in heuristics
    # A composite's patterns are the union of its constituents'.
    mapping = _read(MAP)
    assert ("   - **Scope patterns:** the union of its constituents' `include` patterns and the union of their "
            "`exclude` patterns, each pattern once") in mapping
    assert "its scope patterns (the union above)" in mapping
    assert "the union of its constituents' `include` patterns and of their `exclude` patterns" in _read(DISCOVER)
    # The card shows both, and the brief takes both from it.
    recommend = _read(RECOMMEND)
    assert "{suggested glob patterns}" not in recommend
    for line in ("- scope.include: {the unit's include patterns}", "- scope.exclude: {the unit's exclude patterns}"):
        assert line in recommend, line
    assert "- `scope_hint` from frontmatter" in recommend
    assert "Change them only to apply `scope_hint`" in recommend
    assert "include or exclude patterns" in recommend
    generate = _read(GENERATE)
    assert "Inferred from heuristics" not in generate
    assert "confirmed_composites" not in generate
    rows = {line.split("|")[1].strip(): line.split("|")[2].strip() for line in generate.splitlines()
            if line.startswith("| scope.include |") or line.startswith("| scope.exclude |")}
    assert rows["scope.include"].startswith("The `scope.include` patterns of the step 05 recommendation card")
    assert rows["scope.exclude"] == "The `scope.exclude` patterns of the step 05 recommendation card"


def test_the_scan_roots_are_recorded_once_and_read_by_every_step():
    scan = _read(SCAN)
    assert "scan_roots: {each project path: its scan root}" in scan
    assert 'phase `scan-project:2`, path `{path}`' in scan
    assert 'uv run {scanManifestsHelper} scan "{scan_root}"' in scan
    assert "**Per-path ref resolution:**" not in scan, "one rule for every path"
    # One statement of the scan root, which every step that makes one loads.
    for path in (SCAN, IDENTIFY, MAP, DISCOVER, GENERATE):
        text = _read(path)
        assert "scanRootFile: 'references/scan-root.md'" in _frontmatter(text), path.name
        assert "by {scanRootFile}" in text or "Load {scanRootFile}" in text, path.name
        assert "git clone" not in text, path.name
    # A session that resumed without its earlier run folder makes a vanished copy again, the brief
    # step too before it scans a path's manifests (#1124).
    for path, phase, end in ((IDENTIFY, "identify-units:1", "Load {heuristicsFile}"),
                             (MAP, "map-and-detect:1", "Load {heuristicsFile}"),
                             (GENERATE, "generate-briefs:2", "The brief writer renders")):
        gone = _section(_read(path), "**A scan root that is gone.**", end)
        assert gone.startswith("**A scan root that is gone.** A session that resumed this report without its "
                               "earlier run folder works in a new one, without the copies that folder held."), path.name
        assert "no longer exists" in gone and "update `scan_roots`" in gone, path.name
        assert "by {scanRootFile} into this run's `{run_dir}/source-{i}`" in gone, path.name
        assert f"phase `{phase}`, path `{{path}}`" in gone, path.name
    generate = _read(GENERATE)
    gone = _section(generate, "**A scan root that is gone.**", "The brief writer renders")
    assert "its `{run_dir}/manifests-{i}.json` is missing" in gone, "a manifest scan already there fetches nothing"
    # The batch check needs the scan root of every path a brief names, a path whose units have no
    # manifest of their own (no version lookup) too (#1124 lane review).
    assert ("For each project path a confirmed unit was found under whose recorded scan root no longer exists, "
            "make it again") in gone
    assert "§3b checks each brief's `source_repo` against it" in gone
    assert "When the version row below needs" not in gone
    assert generate.index("**A scan root that is gone.**") < generate.index("| version |")
    assert "`scan_roots`" in _section(generate, "### 1. Load Context", "### 2.")
    assert "identify-units, map-and-detect and generate-briefs make one again" in _read(SCAN_ROOT)
    assert "steps 3, 4 and 6 make one again" in _read(SKILL)
    assert "step 3 §1, step 4 §1 and step 6 §2" in _read(HEADLESS)
    # A session that took the earlier run folder over finds its manifest scans: only one without it lacks them.
    without = "as in a session that resumed the report without its earlier run folder"
    assert without in _section(_read(MAP), "### 3. Map Import Graph", "### 4.")
    row = next(line for line in generate.splitlines() if line.startswith("| version |"))
    assert f"When that file is missing, {without}, run" in row, row
    contract = _read(HEADLESS)
    decisions = next(line for line in contract.splitlines() if line.startswith("- `headless_decisions`"))
    assert decisions.endswith("A run that resumed an unfinished report also carries the decisions the sessions "
                              "before it recorded."), decisions
    warnings = next(line for line in contract.splitlines() if line.startswith("- `warnings`"))
    assert warnings == ("- `warnings`: present when the run recorded at least one. A run that resumed an unfinished "
                        "report also carries the warnings the sessions before it recorded, or a "
                        "`resumed-without-run-folder` warning when their run folder is not there."), warnings
    assert ("A halt writes no result file and keeps `{run_dir}`: a session that resumes the step-by-step report "
            "whose `run_dir` names it takes it over, and without it the resumed run's result carries "
            "`resumed-without-run-folder` in place of the decisions and warnings recorded before. Any other kept "
            "folder, such as that of a halt before init wrote the report or of a report init archives, stays in "
            "`_bmad-output/.skf-run/`.") in _section(contract, "## Halt Envelope", "## Exit Codes")


@pytest.mark.parametrize("target", ["acme/mono", "github.com/acme/mono"], ids=["shorthand", "host-path"])
def test_a_remote_shorthand_is_cloned_over_https(target):
    """git reads `acme/mono` as a local folder: the clone gets the URL the
    helper gives, which the [auto] path reads too (step 5b determinism-4)."""
    text = _read(SCAN_ROOT)
    assert "git clone --quiet --depth 1 {ref_flag} '{clone_url}' \"{run_dir}/source-{i}\"" in text
    assert "path}' \"{run_dir}/source-{i}\"" not in text and "{url}" not in text
    assert "skillInventoryHelper:" in _frontmatter(text)
    [call] = [line for line in _bash_lines(text) if "{skillInventoryHelper}" in line]
    assert call == "uv run {skillInventoryHelper} derive-name --target '{project_path}' --probe-git"
    proc = _run(call, {"skillInventoryHelper": str(INVENTORY), "project_path": target})
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout)
    # A remote target is never probed: only a docs one runs git (gate run 7 determinism-1).
    assert (out["kind"], out["clone_url"], out["git_probe"], out["halt_message"]) == (
        "remote", "https://github.com/acme/mono", None, None)
    # The rule lives in the helper: neither path restates it.
    for path in (SCAN_ROOT, AUTO):
        assert "for the `owner/repo` shorthand" not in _read(path), path.name
    assert "derive-name and git take the entry as the user typed it. Everywhere else, in `project_paths[]`," in text


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(["git", "-c", "user.email=a@b.c", "-c", "user.name=a", "-c", "commit.gpgsign=false",
                           "-c", "tag.gpgsign=false", *args], cwd=cwd,
                          capture_output=True, timeout=60)
    assert proc.returncode == 0, proc.stderr
    return proc.stdout.decode("utf-8")


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
@pytest.mark.parametrize("folder", ["packages/auth", "."], ids=["package-folder", "top-folder"])
def test_a_local_path_with_a_ref_is_read_at_the_ref(tmp_path, folder):
    """A package folder of a monorepo given with --target-ref: the documented
    commands copy the repository at the ref and point inside the copy."""
    mono = tmp_path / "mono"
    (mono / "packages" / "auth").mkdir(parents=True)
    (mono / "packages" / "auth" / "old.ts").write_bytes(b"export const v = 1;\n")
    _git(mono, "init", "-q")
    _git(mono, "add", "-A")
    _git(mono, "commit", "-qm", "v1")
    _git(mono, "tag", "v1.0.0")
    (mono / "packages" / "auth" / "new.ts").write_bytes(b"export const v = 2;\n")
    _git(mono, "add", "-A")
    _git(mono, "commit", "-qm", "v2")
    local = _section(_read(SCAN_ROOT), "- **A local path with a ref:**", "- **A remote path**")
    show, clone = _bash_lines(local)
    # The clone first deletes a copy a session cut short left behind (#1124); this run folder holds none.
    clear, _, clone = clone.partition(" && ")
    assert clear == 'rm -rf "{run_dir}/source-{i}"', clear
    run_dir = _run_dir(tmp_path)
    path = (mono / folder).as_posix()
    printed = subprocess.run(shlex.split(show.replace("{project_path}", path)), capture_output=True, timeout=60)
    assert printed.returncode == 0, printed.stderr
    top, prefix = (printed.stdout.decode("utf-8").splitlines() + [""])[:2]
    clone = (clone.replace("{ref}", "v1.0.0").replace("{the first line it printed}", top)
             .replace("{run_dir}", run_dir.as_posix()).replace("{i}", "1"))
    proc = subprocess.run(shlex.split(clone), capture_output=True, timeout=60)
    assert proc.returncode == 0, proc.stderr
    assert "followed by the second line without its trailing slash" in local
    scan_root = run_dir / "source-1" / prefix.rstrip("/") if prefix else run_dir / "source-1"
    auth = scan_root / "old.ts" if folder != "." else scan_root / "packages" / "auth" / "old.ts"
    assert auth.is_file() and not (auth.parent / "new.ts").exists()


# --------------------------------------------------------------------------
# One gate per step, and every headless default is recorded (#599, #594)
# --------------------------------------------------------------------------


@pytest.mark.parametrize("path", CHAIN, ids=[p.stem for p in CHAIN])
def test_each_step_keeps_one_gate(path):
    text = _read(path)
    assert text.count("**GATE [default:") == 1, path.name
    for gone in ("Wait for user feedback", "Wait for explicit final confirmation", "This is your final confirmation",
                 "Save scan results", "Save classifications", "Save findings", "Save recommendations"):
        assert gone not in text, (path.name, gone)


GATE_DECISION = re.compile(r'stage `\{run_dir\}/decision\.json` as `(\{"gate": "([a-z.-]+)".*?\})`, then run')


def _decision(path: Path) -> tuple[str, str]:
    text = _read(path)
    m = GATE_DECISION.search(text)
    assert m, f"{path.name}: the gate records no decision"
    assert RECORD in [line for line in _bash_lines(text)], path.name
    return m.group(2), m.group(1)


def _fill_decision(template: str) -> dict:
    text = re.sub(r"\[<[^<>]+>\]", '["x"]', template)
    text = re.sub(r"<[^<>]+>", "1", text)
    return json.loads(text)


def test_every_gate_decision_reaches_the_envelope(tmp_path):
    """Each documented decision passes the schema's gate enum (the emitter
    checks it with --workflow) and a later halt still reports it."""
    run_dir = _run_dir(tmp_path)
    gates = []
    for path in CHAIN:
        gate, template = _decision(path)
        decision = _fill_decision(template)
        assert decision["reason"].startswith("headless: "), path.name
        (run_dir / "decision.json").write_bytes(json.dumps(decision).encode("utf-8"))
        proc = _run(RECORD, {"emitEnvelopeHelper": str(EMITTER), "run_dir": str(run_dir)})
        assert proc.returncode == 0, (path.name, proc.stderr)
        gates.append(gate)
    (run_dir / "halt.json").write_bytes(json.dumps(
        {"phase": "generate-briefs:5", "reason": "x", "halt_reason": "write-failed"}).encode("utf-8"))
    proc = _run(HALT, {"emitEnvelopeHelper": str(EMITTER), "run_dir": str(run_dir)})
    [line] = proc.stderr.decode("utf-8").splitlines()
    envelope = json.loads(line[len(PREFIX):])
    assert not list(Draft202012Validator(SCHEMA).iter_errors(envelope))
    assert [d["gate"] for d in envelope["headless_decisions"]] == gates


def test_a_gate_the_schema_does_not_know_is_refused(tmp_path):
    run_dir = _run_dir(tmp_path)
    (run_dir / "decision.json").write_bytes(json.dumps(
        {"gate": "recommend.final-confirmation", "default_action": "C", "taken_action": "C",
         "reason": "headless: x"}).encode("utf-8"))
    proc = _run(RECORD, {"emitEnvelopeHelper": str(EMITTER), "run_dir": str(run_dir)})
    assert proc.returncode != 0


def test_the_gate_enum_is_the_set_of_gates_the_steps_record():
    named = set()
    for path in REFS.glob("*.md"):
        named |= set(re.findall(r'\{"gate": "([a-z.-]+)"', _read(path)))
    assert named == set(GATE_ENUM)
    contract = next(line for line in _read(HEADLESS).splitlines() if line.startswith("- `headless_decisions`"))
    for gate in GATE_ENUM:
        assert f"`{gate}`" in contract, gate


def test_recommend_takes_every_decision_before_its_one_menu():
    text = _read(RECOMMEND)
    assert "Do not proceed without explicit confirmation for each unit" not in text
    headless = _section(text, "**Headless** (`{headless_mode}` true)", '"**Recommendations for')
    assert "Take the §7 GATE default now" in headless and "continue at §6" in headless
    menu = _section(text, "### 7. Present MENU OPTIONS", None)
    assert menu.index("**Confirmed for brief generation:**") < menu.index("**Select an Option:**")
    for option in ("- IF A:", "- IF P:", "- IF D:"):
        line = next(line for line in menu.splitlines() if line.startswith(option))
        assert "redo §6" in line or "as [A] does" in line, option
    # Only [C] marks the step complete: a run cancelled at the menu resumes here.
    save = _section(text, "### 6. Append to Report", "### 7.")
    assert "stepsCompleted" not in save and "only once" not in save
    leave = next(line for line in menu.splitlines() if line.startswith("- IF C:"))
    assert "append `recommend`" in leave and "then execute {nextStepFile}" in leave
    rules = _section(_read(GENERATE), "## Rules", "## MANDATORY SEQUENCE")
    assert "re-ask for confirmations" not in rules
    assert "the §4 preview confirms only the write" in rules


def test_the_stages_table_states_the_gates():
    skill = _read(SKILL)
    row = next(line for line in skill.splitlines() if line.startswith("| 1b |"))
    assert "| Always |" not in row
    # #1128 architecture-5: the contract table lives beside the stages, and SKILL.md points to it.
    assert ("Headless callers: the inputs, flags, gates, outputs and exit codes live in "
            "`references/invocation-contract.md`. Interactive runs do not need it.") in skill
    for gone in ("| **Gates** |", "| **Exit codes** |", "Shape detection reference", "holds prompt content"):
        assert gone not in skill, gone
    text = _read(CONTRACT)
    assert "| **Exit codes** |" in text
    gates = next(line for line in text.splitlines() if line.startswith("| **Gates** |"))
    assert "one per step" in gates and "`headless_decisions`" in gates
    assert "None in auto mode" not in gates
    assert "Auto mode: only the step 1a coexistence gate (default [A]longside)" in gates
    assert "| **Headless** |" not in text
    inputs = next(line for line in text.splitlines() if line.startswith("| **Headless inputs** |"))
    assert "written into every brief; not `[auto]`, which pins with `--pin`" in inputs
    assert "not with `--target-ref`, and not `[auto]`" in inputs


def test_every_interactive_menu_can_cancel():
    """Step 4 offers [X] like steps 2, 3 and 5, and the exit-6 row says so."""
    menu = _section(_read(MAP), "### 6. Present the Findings and Confirm", "### 7.")
    assert "| [X] Cancel and exit" in menu
    assert '- IF X: HARD HALT (exit code 6, `halt_reason: "user-cancelled"`, phase `map-and-detect:6`)' in menu
    row = next(line for line in _read(HEADLESS).splitlines() if line.startswith("| 6 "))
    assert "steps 2/3/4/5/6" in row


def test_a_headless_brief_failing_a_batch_check_halts():
    """No one corrects a 3b failure in a headless run: it halts as 3a does. The batch checks names and
    sources only (#1127): no forge tier match, which a tier_override failed on a correct headless run,
    no language list, and no aside on the scope.include rule the 3a gate owns."""
    checks = _section(_read(GENERATE), "**3b. Batch checks.**", "### 4.")
    line = next(line for line in checks.splitlines() if line.startswith("- In headless mode"))
    assert 'HARD HALT (exit code 4, `halt_reason: "write-failed"`, phase `generate-briefs:3`' in line
    assert "a brief still failing a 3b check" in line
    for gone in ("Forge tier match", "forge_tier", "Language recognized", "language", "scope.include",
                 "Semantic cross-checks"):
        assert gone not in checks, gone


# --------------------------------------------------------------------------
# [D] loads one file that declares its own helpers (#602 item 2)
# --------------------------------------------------------------------------


def test_both_d_handlers_load_the_discover_file():
    for path in (MAP, RECOMMEND):
        text = _read(path)
        assert "discoverFile: 'references/discover-additional-source.md'" in _frontmatter(text), path.name
        [handler] = [line for line in text.splitlines() if line.startswith("- IF D:")]
        assert "execute {discoverFile}" in handler, path.name
    for path in REFS.glob("*.md"):
        text = _read(path)
        for by_number in ("from step 02", "from step 03", "same logic as step 04", "subset of steps"):
            assert by_number not in text, (path.name, by_number)


def test_the_discover_file_declares_every_helper_it_calls():
    text = _read(DISCOVER)
    declared = set(re.findall(r"^([A-Za-z]+)Helper: '\{project-root\}/_bmad/skf/scripts/[^'/]+'$",
                              _frontmatter(text), flags=re.M))
    assert "ProbeOrder" not in _frontmatter(text)
    called = {m for m in re.findall(r"\{([A-Za-z]+)Helper\}", text.split("\n---\n", 1)[1])} - {"emitEnvelope"}
    assert called == declared, (called ^ declared)
    for needle in ("derive-name --from -", '--tree-dir "{run_dir}/unit-trees/{i}"', "{countImportsHelper} count",
                   "{findCyclesHelper} find", "{pairIntersectHelper} intersect", "SKF_COMPOSITE_NAMES",
                   "Return to the menu that loaded this file", "a headless run never takes [D]"):
        assert needle in text, needle


def test_one_statement_of_the_per_unit_export_mapping():
    """map-and-detect and [D] run the same export mapping from one file, so
    the discovered units get the same API surface and extras."""
    for path in (MAP, DISCOVER):
        text = _read(path)
        assert "unitExportsFile: 'references/map-unit-exports.md'" in _frontmatter(text), path.name
        assert "execute {unitExportsFile}" in text, path.name
    contract = '"ccc_signals": {"top_files": [], "available": <bool>}'
    holders = [p.name for p in REFS.glob("*.md") if contract in _read(p)]
    assert holders == [UNIT_EXPORTS.name], holders
    shared = _read(UNIT_EXPORTS)
    for needle in ("**What is left to read** (`to_read`)", "- `entry-point` or `unit-sources`:",
                   "entry_point_diff.extraction_gaps[]", "file_issues[]",
                   "**Tier-aware extras:**", "**Graceful degradation.**",
                   "{checkUnitRecordsHelper} from-extract",
                   'uv run {checkUnitRecordsHelper} --dir "{run_dir}/unit-records"',
                   "`files_count` is the unit's file count the loading file gave"):
        assert needle in shared, needle
    # #1125: the parent writes every record by script and delegates only what is left to read.
    for needle in ("the parent runs §2's line itself", "only for a unit whose printed `to_read` is not empty, or "
                   "for every unit when `tools.ccc` is true", "edits the record the line printed (`record`) in place"):
        assert needle in shared, needle
    assert "the `files_count` of its §3 record" in _read(DISCOVER)
    assert "its language from §3" in _read(DISCOVER)
    assert "its scope type, language and file count from {unitsFile}" in _read(MAP)
    assert "from {unitsFile}" in _section(_read(DISCOVER), "### 4. Map the New Units", "**Import graph.**")


def test_no_unit_is_surveyed_for_scripts_and_assets():
    """No brief reads a per-unit scripts/assets survey (every brief leaves
    scripts_intent and assets_intent null and create-skill detects them at
    extraction), so analyze-source neither runs nor shows one: no file of the
    skill (references, templates, SKILL.md) names the record key, the column
    or the survey bullet, in any case."""
    for path in sorted(AN.rglob("*.md")):
        text = _read(path).lower()
        for gone in ("scripts_assets", "scripts/assets", "script/asset", "scripts+assets"):
            assert gone not in text, (path.relative_to(AN).as_posix(), gone)


def test_the_discover_file_leaves_map_and_detect_sections_to_its_section_7():
    """From map-and-detect the placeholders are still there: §7 writes both
    sections with the new units; from recommend the rows are appended."""
    merge = _section(_read(DISCOVER), "### 6. Merge Into the Report and Return", None)
    by_map = next(line for line in merge.splitlines() if line.startswith("- **Loaded by map-and-detect:**"))
    by_recommend = next(line for line in merge.splitlines() if line.startswith("- **Loaded by recommend:**"))
    assert "write nothing more" in by_map and "§7 writes both sections" in by_map
    assert "Export Map" in by_recommend and "Integration Points" in by_recommend
    assert "refs: {add {project_path}: its ref, when §1 gave it one}" in merge
    handler = next(line for line in _read(MAP).splitlines() if line.startswith("- IF D:"))
    assert "§7 writes the Export Map and Integration Points with them" in handler


def test_no_unit_catalog_or_matrix_table_is_typed():
    """#1126 determinism-7: the unit tables, the catalogs and the matrix are helper output, and no units JSON
    is written in a heredoc: map-and-detect and [D] build it with units-from from the units file."""
    for path in (SCAN, IDENTIFY, MAP, DISCOVER):
        text = _read(path)
        for gone in ("| {name} | {imports_from} |", "| 1 | {name} | {its project path} |", "| {path} | {manifest_type} |",
                     "| {path} | {config_type} |", "| {path} | {disqualification reason} |", "| # | Unit Name",
                     "SKF_UNITS", "Language Indicator", "from its Identified Units row",
                     "**Build cross-reference matrix:**"):
            assert gone not in text, (path.name, gone)
    for path, start, end, units, imports in (
            (MAP, "### 3. Map Import Graph", "### 4.", "units-{i}.json", "imports-{i}.json"),
            (DISCOVER, "### 4. Map the New Units", "### 5.", "discover-{i}-units.json", "discover-{i}-imports.json")):
        lines = _bash_lines(_section(_read(path), start, end))
        assert lines[0] == (f'uv run {{countImportsHelper}} units-from --units-file "{{unitsFile}}" '
                            f'--project-path=\'{{project_path}}\' > "{{run_dir}}/{units}"'), path.name
        assert f'uv run {{countImportsHelper}} summary "{{run_dir}}/{imports}" --format markdown' in lines, path.name
        assert "--module='<unit name>=<import name>'" in _section(_read(path), start, end), path.name
    graph = _section(_read(MAP), "### 3. Map Import Graph", "### 4.")
    assert "the second `summary` line's table, as printed" in graph
    assert "per project path with a qualifying unit" in graph
    front = _frontmatter(_read(MAP))
    assert "unitsFile: '{forge_data_folder}/analyze-source-units-{project_name}.json'" in front
    load = _section(_read(MAP), "### 1. Load Context", "### 2.")
    assert "Read {unitsFile} to obtain the qualifying units" in load and "Identified Units section" not in load


def test_step_a_shows_no_record_and_map_and_detect_section_2_is_one_sentence():
    """#1126 leanness-8 and leanness-7."""
    identify = _read(IDENTIFY)
    step_a = _section(identify, "**Step A: Run the disqualification helper (script).**", "**Step B:")
    assert "```json" not in step_a and "1. The script" not in step_a and "**Stash the results**" not in step_a
    assert "Each `kept[]` and `dropped[]` record gives `files_count`" in step_a
    assert "Read the file: its `kept[]` is the candidate pool" in step_a
    step_b = _section(identify, "**Step B: Judge what the script cannot.**", "**Step C:")
    assert "{heuristicsFile}'s Disqualification Rules 3 and 4" in step_b
    for gone in ("**Pure configuration**", "**Test-only**", "LLM-judged"):
        assert gone not in step_b, gone
    assert "Each drop and each restore here is a judgment §3 records" in step_b
    mapping = _read(MAP)
    assert "do not shortcut" not in mapping and "Subagent fan-out protocol" not in mapping
    rules = _section(mapping, "## Rules", "## MANDATORY SEQUENCE")
    assert "- Delegate per-unit deep analysis to a subagent when available" in rules
    fan_out = _section(mapping, "### 2. Map Export Surfaces Per Unit (Subagent Fan-Out)",
                       "**Per-unit export summary")
    assert re.search(r"^\d\. ", fan_out, flags=re.M) is None, "no numbered protocol"
    assert ("Load, read the entire file, then execute {unitExportsFile} for the qualifying units, leaving out the "
            "deferred units, each with `{scan_root}` the scan root of its project path, `{unit_root}` its path under "
            "it, and its scope type, language and file count from {unitsFile}: its checked records are `per_unit_findings[]`, which "
            "sections 3 to 6 read.") in fan_out
    for gone in ("recommend.md, generate-briefs.md", "Aggregate."):
        assert gone not in mapping, gone


def test_a_report_without_a_units_file_goes_back_to_identify_units():
    """#1126: no fallback reads the Identified Units table; identify-units section 7 rewrites it. An
    older report past map-and-detect or recommend goes back too, since recommend and generate-briefs
    read the scope patterns an older SKF never wrote, and the steps after it replace their sections
    (#1125 and #1126 lane review)."""
    text = _read(REFS / "continue.md")
    assert "unitsFile: '{forge_data_folder}/analyze-source-units-{project_name}.json'" in _frontmatter(text)
    route = _section(text, "### 4. Determine Next Step", "### 5.")
    assert ("A report whose last completed step is identify-units, map-and-detect or recommend and that has no "
            "{unitsFile} beside it (an older SKF wrote it, without the scope patterns recommend and generate-briefs "
            "read) goes back to identify-units, whose §7 then replaces what its Identified Units section holds, as "
            "map-and-detect §7 and recommend §6 then replace what theirs hold.") in route
    mapped = _section(_read(MAP), "### 7. Append to Report and Continue", None)
    assert ("under Export Map in {outputFile} (or, when continue.md sent back a report without {unitsFile}, what that "
            "section holds) with:") in mapped
    assert "under Integration Points (or what that section holds, as above) with:" in mapped
    assert "or in a session that resumed this report) replaces what the earlier one wrote" in _read(
        REFS / "recommend.md")
    write = _section(_read(IDENTIFY), "### 7. Append to Report and Continue", None)
    assert "when continue.md sent back a report without {unitsFile}, what its Identified Units section holds" in write
    assert "The three tables §3's call printed last, as printed" in write
    outputs = next(line for line in _read(CONTRACT).splitlines() if line.startswith("| **Outputs** |"))
    assert "`analyze-source-units-{project_name}.json`" in outputs


def test_the_discover_file_leaves_out_an_aggregating_root():
    """One candidate rule, which the scan applies (its `candidates[]`), for scan-project and [D] alike."""
    rule = _section(_read(HEURISTICS), "## Candidate Boundaries", "## Boundary Classification")
    assert "are the `candidates[]` of its `skf-scan-manifests.py` scan, which applies the rule itself" in rule
    for path, end in ((DISCOVER, "### 3."), (SCAN, "**Document each detected boundary with:**")):
        start = "### 2. Scan It" if path == DISCOVER else "### 3. Detect Service Boundaries"
        assert "`candidates[]` ({heuristicsFile}'s **Candidate Boundaries**)" in _section(_read(path), start, end)
        for gone in ("only gathers the member folders", "stays a candidate only when"):
            assert gone not in _read(path), (path.name, gone)


# --------------------------------------------------------------------------
# scan-project lists the candidates from the helpers (step 5b determinism-3)
# and keeps no tier extra that nothing reads (step 5b leanness-1)
# --------------------------------------------------------------------------


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
def test_the_project_scan_runs_its_documented_commands_on_a_scan_root(tmp_path):
    """The file list, the snapshot, the manifest scan and the service list come from the
    commands scan-project documents, so the same tree always proposes the same candidates."""
    text = _section(_read(SCAN), "### 2. Scan Directory Structure", "### 3.")
    scan_root = tmp_path / "source-1"
    for rel, data in {"package.json": b'{"name": "root", "private": true, "workspaces": ["packages/*"]}\n',
                      "packages/auth/package.json": b'{"name": "@acme/auth"}\n',
                      "packages/auth/src/index.ts": b"export const a = 1;\n",
                      "packages/web/package.json": b'{"name": "@acme/web", "private": true}\n',
                      "packages/web/src/main.ts": b"export const b = 2;\n",
                      "services/api/Dockerfile": b"FROM node:20\n",
                      "services/api/server.py": b"print(1)\n",
                      "deploy/docker-compose.yaml": b"services: {}\n",
                      "README.md": b"# mono\n"}.items():
        (scan_root / rel).parent.mkdir(parents=True, exist_ok=True)
        (scan_root / rel).write_bytes(data)
    subprocess.run(["git", "init", "-q"], cwd=scan_root, check=True, capture_output=True, timeout=60)
    subprocess.run(["git", "add", "-A"], cwd=scan_root, check=True, capture_output=True, timeout=60)
    run_dir = _run_dir(tmp_path)
    values = {"scan_root": scan_root.as_posix(), "run_dir": run_dir.as_posix(), "i": "1",
              "detectWorkspacesHelper": str(SCRIPTS / "skf-detect-workspaces.py"),
              "scanManifestsHelper": str(SCRIPTS / "skf-scan-manifests.py")}
    lines = _bash_lines(text)
    listing, walk = [line for line in lines if line.endswith('> "{run_dir}/tree-{i}.txt"')]
    assert listing.startswith('git -C "{scan_root}" -c core.quotePath=false ls-files --cached --others '
                              '--exclude-standard') and "find . -type f" in walk
    filled = re.sub(r"\{(\w+)\}", lambda m: values.get(m.group(1), m.group(0)), listing)
    subprocess.run(filled, shell=True, check=True, capture_output=True, timeout=60)
    [snapshot] = [line for line in lines if "{detectWorkspacesHelper}" in line]
    [manifests] = [line for line in lines if "{scanManifestsHelper}" in line]
    for call in (snapshot, manifests):
        command, _, out = call.partition(" > ")
        proc = _run(command, values)
        assert proc.returncode == 0, proc.stderr
        Path(re.sub(r"\{(\w+)\}", lambda m: values[m.group(1)], out.strip('"'))).write_bytes(proc.stdout)
    snap = json.loads((run_dir / "snapshot-1.json").read_text(encoding="utf-8"))
    assert {w["path"] for w in snap["workspaces"]} == {"packages/auth", "packages/web"}
    envelope = json.loads((run_dir / "manifests-1.json").read_text(encoding="utf-8"))
    assert [f["path"] for f in envelope["folders"]] == [".", "packages/auth", "packages/web"]
    assert envelope["services"] == ["deploy/docker-compose.yaml", "services/api/Dockerfile"]
    # The workspace root holds no code of its own, so it is no candidate; membership is reported.
    members = {c["path"]: c["workspace_member"] for c in envelope["candidates"]}
    assert members == {"deploy": False, "packages/auth": True, "packages/web": True, "services/api": False}
    assert not any(line.startswith("grep ") for line in lines), "the scan lists the service definitions"
    # #1126: section 4's catalogs are the helper's tables, as printed.
    catalog = _section(_read(SCAN), "### 4. Catalog Manifests and Service Configurations", "### 5.")
    [call] = _bash_lines(catalog)
    assert call == 'uv run {scanManifestsHelper} scan "{scan_root}" --format markdown'
    proc = _run(call, values)
    assert proc.returncode == 0, proc.stderr
    rows = proc.stdout.decode("utf-8").splitlines()
    for row in ("| packages/auth/package.json | npm | @acme/auth | no |", "| package.json | npm | root | yes |",
                "| deploy/docker-compose.yaml | compose |", "| services/api/Dockerfile | docker |"):
        assert row in rows, row
    assert "Language Indicator" not in catalog and "| {path} |" not in catalog


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
def test_the_listing_falls_back_to_the_walk_inside_an_ignored_folder(tmp_path):
    """A scan root an outer work tree ignores lists nothing through git: the walk lists it."""
    outer = tmp_path / "outer"
    scan_root = outer / "vendor" / "lib"
    (scan_root / "src").mkdir(parents=True)
    (scan_root / "src" / "index.ts").write_bytes(b"export const a = 1;\n")
    (outer / ".gitignore").write_bytes(b"vendor/\n")
    subprocess.run(["git", "init", "-q"], cwd=outer, check=True, capture_output=True, timeout=60)
    run_dir = _run_dir(tmp_path)
    values = {"scan_root": scan_root.as_posix(), "run_dir": run_dir.as_posix(), "i": "1"}
    text = _section(_read(SCAN), "### 2. Scan Directory Structure", "### 3.")
    listing, walk = [line for line in _bash_lines(text) if line.endswith('> "{run_dir}/tree-{i}.txt"')]
    tree = run_dir / "tree-1.txt"
    fill = lambda command: re.sub(r"\{(\w+)\}", lambda m: values.get(m.group(1), m.group(0)), command)  # noqa: E731
    subprocess.run(fill(listing), shell=True, check=True, capture_output=True, timeout=60)
    assert tree.read_bytes().strip() == b"", "git lists nothing in a folder its work tree ignores"
    assert "when the first fails or writes an empty file" in text
    if sys.platform != "win32":  # the walk is a POSIX shell pipeline
        subprocess.run(fill(walk), shell=True, check=True, capture_output=True, timeout=60)
        assert tree.read_text(encoding="utf-8").split() == ["src/index.ts"]


def test_the_candidates_come_from_the_scan_envelope():
    """One service rule: the scan's `services[]`, which skf-disqualify-candidates.py's
    signal reads too, and one candidate rule, the scan's `candidates[]`, on both the scan and [D] paths."""
    rule = _section(_read(HEURISTICS), "## Candidate Boundaries", "## Boundary Classification")
    assert "`candidates[]`" in rule and "Docker, compose or serverless file" in rule
    assert "`candidates[]`" in _section(_read(DISCOVER), "### 2. Scan It", "### 3.")
    scan = _section(_read(SCAN), "### 2. Scan Directory Structure", "### 4.")
    assert "`services[]` (each Docker, compose or serverless file" in scan
    assert '--workspaces-file "{run_dir}/snapshot-{i}.json"' in scan
    assert "its `workspace_member`" in scan and "one of the snapshot's `workspaces`" not in scan
    assert "SERVICE_DEFINITION_NAMES" not in _read(DISQUALIFY)


def test_the_project_scan_walks_no_tree_by_hand():
    text = _read(SCAN)
    front = _frontmatter(text)
    assert "detectWorkspacesHelper:" in front and "scanManifestsHelper:" in front
    for gone in ("Map the top-level directory tree", "Identify workspace configuration files",
                 "Locate entry point files", "Delegate per-file scanning to subagents",
                 "**If subprocess unavailable:**", "Tier-aware scanning depth", "Deep tier additional scanning",
                 "QMD", "ast-grep -p", "**Entry points found:**"):
        assert gone not in text, gone
    kept = next(line for line in text.splitlines() if line.startswith("Keep, per project path,"))
    for key in ("`manifests[]`", "`services[]`", "`candidates[]`", "structure overview"):
        assert key in kept, key
    assert "Return structured findings" not in text and "beyond manifest files and entry points" not in text
    assert "grep " not in text
    assert "Judge only each candidate's boundary type and confidence" in text
    heuristics = _read(HEURISTICS)
    assert "Workspace membership is reported too" in heuristics and "are judged: workspace membership" not in heuristics


def test_no_tier_extra_without_a_reader():
    """step 5b leanness-1: the Deep-tier QMD and ast-grep extras fed no report section, brief or record."""
    for path in (SCAN, UNIT_EXPORTS, HEURISTICS, SKILL):
        text = _read(path)
        for gone in ("QMD", "Deep adds", "## Tier-Aware Scanning Depth", "semantic relationships between exports"):
            assert gone not in text, (path.name, gone)
    extras = next(line for line in _read(UNIT_EXPORTS).splitlines() if line.startswith("**Tier-aware extras:**"))
    for needle in ("`tools.ccc` is true", "`ccc_signals.top_files`", "`available: false`"):
        assert needle in extras, needle


# --------------------------------------------------------------------------
# The goal defers units before the fan-out, interactively only (#602 item 5)
# --------------------------------------------------------------------------


def test_an_interactive_run_defers_what_the_goal_leaves_out():
    defer = _section(_read(IDENTIFY), "### 5. Defer What the Goal Leaves Out", "### 6.")
    for needle in ("Interactive runs only", "`intent_hint` is not empty", "`deferred`",
                   "A headless run defers nothing", "stay in the classification table"):
        assert needle in defer, needle
    menu = _section(_read(IDENTIFY), "### 6. Present the Classifications and Confirm", "### 7.")
    assert "restore any unit" in menu and "restoring a deferred unit" in menu
    fan_out = _section(_read(MAP), "### 1. Load Context", "### 3.")
    assert "is not analyzed here" in fan_out and "leaving out the deferred units" in fan_out
    row = next(line for line in _read(CONTRACT).splitlines() if line.startswith("| **Headless inputs** |"))
    assert "a headless run never" in row and "`--intent-hint <text>`" in row
    assert ("`--intent-hint <text>` (the goal: ranks the step 5 recommendations; an interactive run also defers "
            "the units outside it, a headless run never)") in row


# --------------------------------------------------------------------------
# step-auto-scope carved, hints honoured, warnings recorded (#600, #594, W4)
# --------------------------------------------------------------------------


def test_the_auto_branches_load_from_their_own_files():
    text = _read(AUTO)
    front = _frontmatter(text)
    for key, path in (("coexistenceFile", COEXIST), ("splitFile", SPLIT), ("corporaFile", CORPORA)):
        assert f"{key}: 'references/{path.name}'" in front, key
        assert f"execute {{{key}}}" in text, key
        assert path.exists()
    for gone in ("### 6b.", "### 4a.", "### 5a.", "### 6a.", "languageCorporaHelper", "[A]longside \u2014 ",
                 "## Companion Corpora", "Decomposition ({N} skills)"):
        assert gone not in text, gone
    for path in (COEXIST, SPLIT, CORPORA):
        assert path.name in _read(SKILL), path.name


def test_the_auto_path_reads_the_hints():
    init = _section(_read(INIT), "### 2b. Auto Mode Check", "### 3.")
    assert "intent_hint: '{intent_hint}'" in init and "scope_hint: '{scope_hint}'" in init
    text = _read(AUTO)
    assert "`scope_hint` (the folders or packages to focus on or skip) and `intent_hint`" in text
    assert "**Apply `scope_hint`** when it is not empty" in text
    assert "the facets it names are the ones in scope" in text
    assert "worded toward `intent_hint`" in text and "worded toward `intent_hint`" in _read(SPLIT)
    assert "outside the folders `scope_hint` focuses on" in _read(SPLIT)


def test_the_auto_routing_reads_the_target_kind():
    """step 5b determinism-4: section 0 routes on the helper's `kind`, and the pin check
    and the manifest fetch use its `clone_url`, so a host path or a shorthand is cloned."""
    text = _read(AUTO)
    assert "~/" not in text
    for row in ("| `docs` | Documentation URL |", "| `local` | Local filesystem path |",
                "| `remote` | Repo URL, cloned from `clone_url` |"):
        assert row in text, row
    for gone in ("Starts with `/`", "or is an existing directory", "a bare hostname", "{path}' \"{run_dir}/clone-{i}\""):
        assert gone not in text, gone
    assert text.count('--repo-url=\'{clone_url}\'') == 2 and "--repo-url {project_path}" not in text
    clone = ("git clone --filter=blob:none --no-checkout --depth 1 {pinned_branch_flag} '{clone_url}' "
             '"{run_dir}/clone-1"')
    assert clone in text
    assert "- **`kind` is `local`:** scan it directly." in text and "- **`kind` is `remote`:**" in text


def test_the_auto_warnings_reach_the_run_sink():
    text = _read(AUTO)
    exit2 = next(line for line in text.splitlines() if line.startswith("- **Exit 2**: write `pin_unresolved"))
    assert "write `pin_unresolved: <the helper message>` to `{run_dir}/warning.txt` with a file write" in exit2 and "Log warning" not in text
    split = _read(SPLIT)
    assert "--warning 'coexistence: {name} exists, forging {name}-wiki alongside'" in split


def test_shape_detection_reads_the_scan_envelope_by_file():
    text = _read(AUTO)
    [call] = [line for line in _bash_lines(text) if "{shapeDetectHelper}" in line]
    assert call == ('uv run {shapeDetectHelper} --repo-url=\'{project_path}\' --manifests-file '
                    '"{run_dir}/manifests-1.json" --manifest-dir "{scan_root}" --tree-file "{run_dir}/tree.txt"')
    assert "comma-joined" not in text and "<comma_separated_manifest_paths>" not in text


def test_no_pointer_to_the_carved_section_6b():
    """The corpora block lives in step-auto-scope-corpora.md now."""
    for path in [*REFS.glob("*.md"), SCRIPTS / "skf-derive-assembly-shape.py"]:
        text = _read(path)
        assert "step-auto-scope.md §6b" not in text, path.name
    assert "load, read fully, then execute {corporaFile} now" in _section(_read(AUTO), "### 6. Build Scope", "### 7.")


# --------------------------------------------------------------------------
# customize.toml keeps only what a stage reads (#596)
# --------------------------------------------------------------------------


def test_the_customization_surface_is_what_the_stages_read():
    settings = tomllib.loads(_read(CUSTOMIZE))["workflow"]
    assert set(settings) == {"activation_steps_prepend", "activation_steps_append", "persistent_facts",
                             "analysis_report_template_path", "on_complete"}
    assert (AN / settings["analysis_report_template_path"]).is_file(), "the default names the bundled file"
    every = "".join(_read(p) for p in [SKILL, *REFS.glob("*.md")])
    for gone in ("brief_schema_path", "unit_detection_heuristics_path", "briefSchemaPath",
                 "unitDetectionHeuristicsPath"):
        assert gone not in every, gone
    comments = _read(CUSTOMIZE)
    assert '--result-path="<forge_data_folder>/analyze-source-result-latest.json"' in comments
    assert "workflow_warnings" not in comments and "never fails the run" in comments
    assert "right after the customization resolve" in comments
    assert "before the standard activation (uv probe, config load)" not in comments


def test_a_low_unit_language_names_both_causes_the_detector_gives_it():
    """Review round 1 of PR #1329: the detector now also gives `low` when a unit's top folder holds manifests of
    several languages that its source files do not settle, so "the extension-frequency fallback fired" no longer
    covers every low result. The sentence names both causes and points at `detection_source`."""
    import importlib.util
    text = _read(IDENTIFY)
    start = text.index("When `language_detection.confidence` is low")
    low = text[start:text.index("\n", start)]
    assert "extension-frequency fallback fired" not in low
    for needle in ("with the cause `language_detection.detection_source` gives",
                   # Review round 2: rule 11 counts extensions, not languages, and finds none in some trees.
                   "no manifest matched and no single file extension holds half of the source files (or there is "
                   "none)",
                   # A tie may sit below the unit's root, and the unit may hold no source file of its own.
                   "the shallowest folder that holds a manifest, the unit's own or one below it, holds manifests of "
                   "several languages that the unit's own source files do not settle",
                   "two language families tie", "no family holds half of them",
                   "the family that does is none of those manifests' languages",
                   "no source file is the project's own"):
        assert needle in low, needle
    spec = importlib.util.spec_from_file_location("skf_detect_language_identify_units",
                                                  SCRIPTS / "skf-detect-language.py")
    detector = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(detector)
    no_manifest = detector.detect({"tree": ["a.py", "b.js", "c.go"]})
    assert (no_manifest["confidence"], no_manifest["fallback_to_extension_frequency"]) == ("low", True)
    tie = detector.detect({"tree": ["package.json", "pyproject.toml", "a.py", "b.js"]})
    assert (tie["confidence"], tie["fallback_to_extension_frequency"]) == ("low", False)
    assert "manifests side by side" in tie["detection_source"]
    no_extension = detector.detect({"tree": ["README.md", "Makefile"]})
    assert (no_extension["confidence"], no_extension["fallback_to_extension_frequency"]) == ("low", True)
    below = detector.detect({"tree": ["core/package.json", "core/pyproject.toml", "core/a.py", "core/b.js",
                                      "README.md"]})
    assert below["confidence"] == "low" and "manifests side by side" in below["detection_source"]
    none_own = detector.detect({"tree": ["package.json", "pyproject.toml", "tests/t.py", "docs/conf.py"]})
    assert none_own["confidence"] == "low" and "no source file of the project's own" in none_own["detection_source"]


def test_source_language_is_described_as_the_most_common_extension_and_a_settle_wins_over_it():
    """Review round 3 of PR #1329: `.source_language` is rule 11's count by single extension, not "the language most of
    the files are written in". When the source files settled manifests side by side, `.language` counts the project's
    own files by family, so every place that would fall back to `.source_language` takes `.language` instead."""
    import importlib.util
    settled = "`.language` when `.detection_source` says the source files settled manifests side by side"
    described = "`.source_language`, the language of the single most common source extension"
    for path in (REFS / "step-auto-scope.md", IDENTIFY, DISCOVER):
        text = _read(path)
        assert "language most of" not in text, path.name
        assert settled in text, path.name
        assert described in text or "`.source_language` (the language of the single most common source extension)" \
            in text, path.name
    spec = importlib.util.spec_from_file_location("skf_detect_language_source_language",
                                                  SCRIPTS / "skf-detect-language.py")
    detector = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(detector)
    tree = ["README.md", "backend/pyproject.toml", "frontend/package.json", "frontend/tsconfig.json",
            *[f"frontend/src/a{i}.ts" for i in range(30)], *[f"frontend/src/b{i}.tsx" for i in range(30)],
            *[f"backend/app/m{i}.py" for i in range(35)]]
    result = detector.detect({"tree": tree})
    assert "the language of 60 of the 95 source files" in result["detection_source"]
    assert (result["language"], result["source_language"]) == ("typescript", "python")
