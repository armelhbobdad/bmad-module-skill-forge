#!/usr/bin/env python3
"""A skill brief SKF 1.x wrote, closed by a trailing `---` (#679).

YAML reads that closing marker as a second, empty document, which
`yaml.safe_load` refuses, so every 3.0 helper that read a brief with it
refused every 1.x brief. skf-resolve-authoritative-files.py's
parse_brief_yaml reads the stream, skips a document that holds no value
(empty, or an explicit null) and refuses more than one document that holds
a value.

The parser's rows first, then the scripts that read a brief with it, each
given a 1.x brief (accepted), a brief of two documents (refused through the
script's own error, the text naming "a single document") and one that is not
YAML (refused the same way, by the line's number and without its text, which
can hold the login of an address). The last test
finds those scripts by the functions they call (READ_NAMES), so one that
parses a brief in another way is not checked here.
"""

from __future__ import annotations

import ast
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml


REPO = Path(__file__).resolve().parent.parent
SHARED = REPO / "skills" / "bmod-skf" / "scripts"
RESOLVER = SHARED / "skf-resolve-authoritative-files.py"
VALIDATOR = SHARED / "skf-validate-brief-schema.py"
QUICK_BATCH = SHARED / "skf-quick-batch.py"
GAP_DISPATCH = SHARED / "skf-provenance-gap-dispatch.py"
ASSEMBLY_SHAPE = SHARED / "skf-derive-assembly-shape.py"
WRITER = SHARED / "skf-write-skill-brief.py"
EXTRACTOR = SHARED / "skf-extract-public-api.py"
CLASSIFIER = SHARED / "skf-classify-changed-files.py"
REGISTRY = SHARED / "skf-detect-registry.py"
SOURCE_TREE = SHARED / "skf-source-tree.py"
COUNT_IMPORTS = SHARED / "skf-count-imports.py"
COVERAGE_INPUTS = REPO / "skills" / "skf-test-skill" / "scripts" / "load-coverage-inputs.py"


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


resolver = _load(RESOLVER, "skf_resolve_authoritative_files")


BRIEF = {
    "name": "my-skill",
    "version": "1.0.0",
    "source_repo": "https://github.com/foo/bar",
    "language": "python",
    "description": "Compiles things from sources.",
    "forge_tier": "Forge",
    "created": "2026-05-15",
    "created_by": "armel",
    "scope": {"type": "public-api", "include": ["src/**"], "exclude": ["**/test_*"], "notes": ""},
}
BODY = yaml.safe_dump(BRIEF, sort_keys=False)
# What SKF 1.x wrote: the brief between a leading and a trailing marker.
LEGACY = "---\n" + BODY + "---\n"
# A second document that holds something: no reader can tell which is the brief.
TWO_DOCUMENTS = "---\n" + BODY + "---\nname: other-skill\n"
SINGLE = "a single document"
# The quote of its third line is not closed: that line is where the problem starts, and it holds a login, as each address
# of a brief of 14.6.1 or older can.
NOT_YAML = BODY.replace("https://github.com/foo/bar", '"https://jane:s3cr-3t@git.example.test/foo/bar')
REFUSED = {"two-documents": SINGLE, "not-yaml": "while scanning a quoted scalar at line 3, found unexpected end of stream at line "
           f"{BODY.count(chr(10)) + 1}"}


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return path


def _source(tmp_path: Path) -> Path:
    """A source tree the brief's scope cuts: one file in scope, one excluded."""
    root = tmp_path / "source"
    _write(root / "src" / "pkg" / "__init__.py", "def hello(x: int) -> int:\n    return x\n")
    _write(root / "src" / "pkg" / "test_hello.py", "def test_hello():\n    pass\n")
    return root


def _run(script: Path, *args: str, stdin: str = "") -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(script), *args], input=stdin, capture_output=True,
                          text=True, encoding="utf-8", timeout=120, check=False)


def _says(kind: str, said: str) -> bool:
    """Whether `said` gives the parser's reason for a brief of that kind, and no part of the line that is not YAML."""
    return REFUSED[kind] in said and "s3cr" not in said and "example.test" not in said


def _refused(proc: subprocess.CompletedProcess, code: int, wording: str, kind: str = "two-documents") -> None:
    """The script's own YAML error, with its exit code, and the parser's reason."""
    assert proc.returncode == code, (proc.returncode, proc.stderr)
    assert wording in proc.stderr and REFUSED[kind] in proc.stderr and _says(kind, proc.stdout + proc.stderr), proc.stderr


@pytest.fixture(params=["legacy", *REFUSED])
def brief(request, tmp_path: Path) -> tuple[str, Path]:
    text = {"legacy": LEGACY, "two-documents": TWO_DOCUMENTS, "not-yaml": NOT_YAML}[request.param]
    return request.param, _write(tmp_path / "brief" / "skill-brief.yaml", text)


# --------------------------------------------------------------------------
# parse_brief_yaml: the rows of the spec's matrix
# --------------------------------------------------------------------------


@pytest.mark.parametrize("text", [LEGACY, "---\n" + BODY, BODY], ids=["1.x", "3.x-marker", "3.x-bare"])
def test_a_brief_of_one_document_is_its_mapping(text):
    assert resolver.parse_brief_yaml(text) == BRIEF


@pytest.mark.parametrize("text", ["---\n---\n" + BODY, BODY + "---\n~\n", BODY + "---\nnull\n"],
                         ids=["leading-empty", "trailing-tilde", "trailing-null"])
def test_a_document_that_holds_no_value_is_skipped_wherever_it_stands(text):
    assert resolver.parse_brief_yaml(text) == BRIEF


def test_more_than_one_document_that_holds_a_value_is_refused():
    with pytest.raises(yaml.YAMLError, match=SINGLE):
        resolver.parse_brief_yaml("a: 1\n---\nb: 2\n")


@pytest.mark.parametrize("text", ["---\n---\n", ""], ids=["markers-only", "empty"])
def test_a_brief_of_no_document_is_none(text):
    assert resolver.parse_brief_yaml(text) is None


@pytest.mark.parametrize("text, said", [
    (NOT_YAML, REFUSED["not-yaml"]),
    ("scope: [unclosed\n", "while parsing a flow sequence at line 1, expected ',' or ']', but got '<stream end>' at line 2"),
    ("a: 1\nb: 'x' https://jane:s3cr-3t@h.test\n",
     "while parsing a block mapping at line 1, expected <block end>, but found '<scalar>' at line 2"),
    ("a: 1\nb: https://jane:s3cr-3t@h.test: x\n", "mapping values are not allowed here at line 2"),
    # What PyYAML quotes: one character and the name of a token stay, and a name that the text gives goes.
    ("a: 1\nb: !https://jane:s3cr-3t@h.test/x y\n", "could not determine a constructor for the tag at line 2"),
    ("a: !s3'cr-3t y\n", "could not determine a constructor for the tag at line 1"),
    ("a: *s3cr-3t\n", "found undefined alias at line 1"),
    ("a: &s3cr-3t 1\nb: 2\nc: &s3cr-3t 1\n", "found duplicate anchor; first occurrence at line 1, second occurrence at line 3"),
    ("%TAG !s3cr! x\n%TAG !s3cr! x\n--- a\n", "duplicate tag handle at line 2"),
    ("a: @s3cr\n", "while scanning for the next token, found character '@' that cannot start any token at line 1"),
    ('a: "\\s3cr"\n', "while scanning a double-quoted scalar at line 1, found unknown escape character 's' at line 1"),
    ('a: "\\x\n3cr"\n', "while scanning a double-quoted scalar at line 1, "
     "expected escape sequence of 2 hexadecimal numbers, but found '\\n' at line 1"),
    # A character that YAML takes nowhere is given by its place in the whole text.
    ("a: 1\n\nb: s3cr\x07\n", "unacceptable character #x0007: special characters are not allowed at line 3"),
    ("\x07s3cr\n", "unacceptable character #x0007: special characters are not allowed at line 1")])
def test_text_that_is_not_yaml_is_a_yaml_error_that_quotes_none_of_it(text, said):
    with pytest.raises(yaml.YAMLError) as caught:
        resolver.parse_brief_yaml(text)
    assert str(caught.value) == said and caught.value.__cause__ is None and caught.value.__suppress_context__


@pytest.mark.parametrize("error, said", [
    # PyYAML gives no line of the problem for a number of base 60 with too many places, and could give none at all.
    (yaml.MarkedYAMLError("in a number", yaml.Mark("", 0, 2, 0, "s3cr", 0), "too many places"),
     "in a number at line 3, too many places"),
    (yaml.MarkedYAMLError(None, None, "too many places"), "too many places"),
    (yaml.MarkedYAMLError(None, None, "can't read '\\x07', '\\u2028', '\\U000e0001' or 's3cr'"),
     "can't read '\\x07', '\\u2028', '\\U000e0001' or"),
    (yaml.YAMLError("too many documents"), "too many documents")])
def test_an_error_is_named_by_what_it_has(error, said):
    assert resolver.yaml_problem(error, "") == said


def test_load_brief_reads_a_legacy_brief(tmp_path):
    assert resolver.load_brief(_write(tmp_path / "skill-brief.yaml", LEGACY)) == BRIEF


# --------------------------------------------------------------------------
# Scripts that read a skill brief
# --------------------------------------------------------------------------


def test_resolve_authoritative_files(brief, tmp_path):
    kind, path = brief
    proc = _run(RESOLVER, "resolve", "--source-root", str(_source(tmp_path)), "--brief", str(path))
    if kind == "legacy":
        assert proc.returncode == 0, proc.stderr
        assert json.loads(proc.stdout)["status"] == "no-candidates"
    else:
        _refused(proc, 1, "is not valid YAML", kind)


def test_validate_brief_schema(brief):
    kind, path = brief
    proc = _run(VALIDATOR, str(path))
    envelope = json.loads(proc.stdout)
    if kind == "legacy":
        assert proc.returncode == 0, proc.stdout
        assert envelope["valid"] is True and envelope["brief"] == BRIEF
    else:
        assert proc.returncode == 1
        assert envelope["halt_reason"] == "brief-malformed"
        message = envelope["errors"][0]["message"]
        assert message.startswith("Brief is not valid YAML") and _says(kind, message) and _says(kind, proc.stdout + proc.stderr)


def test_validate_brief_schema_keeps_its_empty_error_for_markers_only(tmp_path):
    proc = _run(VALIDATOR, str(_write(tmp_path / "skill-brief.yaml", "---\n---\n")))
    envelope = json.loads(proc.stdout)
    assert proc.returncode == 1 and envelope["halt_reason"] == "brief-malformed"
    assert envelope["errors"][0]["message"] == "Brief is empty"


def test_quick_batch_start_briefs(brief, tmp_path):
    kind, path = brief
    proc = _run(QUICK_BATCH, "start", "--briefs", str(path), "--run-root", str(tmp_path / "run"))
    assert proc.returncode == 0, proc.stderr
    rejected = json.loads(proc.stdout)["rejected"]
    if kind == "legacy":
        assert rejected == []
    else:
        assert [r["error_code"] for r in rejected] == ["brief-malformed"]
        assert rejected[0]["message"].startswith("Brief is not valid YAML") and _says(kind, rejected[0]["message"])
        assert _says(kind, proc.stdout + proc.stderr)


def test_provenance_gap_dispatch(brief, tmp_path):
    kind, path = brief
    forge = tmp_path / "forge"
    _write(forge / "my-skill" / "1.0.0" / "drift-report-A.md",
           "---\nstepsCompleted: ['init', 'report']\n---\n"
           "# Report\n\n## Out-of-Scope Observations\n- `src/new.py` - 1 export\n")
    proc = _run(GAP_DISPATCH, "dispatch", "--skill-name", "my-skill", "--baseline-version", "1.0.0",
                "--forge-data-folder", str(forge), "--brief", str(path))
    if kind == "legacy":
        assert proc.returncode == 0, proc.stderr
        assert json.loads(proc.stdout)["status"] == "candidates-found"
    else:
        _refused(proc, 1, "is not valid YAML", kind)


def test_derive_assembly_shape(brief):
    kind, path = brief
    proc = _run(ASSEMBLY_SHAPE, str(path))
    if kind == "legacy":
        assert proc.returncode == 0, proc.stderr
        assert json.loads(proc.stdout) == {"assembly_shape": "standard", "gate_signal": None, "doc_urls": []}
    else:
        _refused(proc, 2, "Brief is not valid YAML", kind)


def test_write_skill_brief_base_brief(brief, tmp_path):
    kind, path = brief
    target = tmp_path / "out" / "skill-brief.yaml"
    proc = _run(WRITER, "write", "--target", str(target), "--base-brief", str(path))
    if kind == "legacy":
        assert proc.returncode == 0, proc.stderr
        # The rewrite keeps the leading marker only, so it holds one document.
        written = target.read_text(encoding="utf-8")
        assert written.startswith("---\n") and not written.rstrip().endswith("---")
        assert yaml.safe_load(written)["scope"] == BRIEF["scope"]
    else:
        _refused(proc, 1, "is not YAML", kind)
        assert not target.exists()


def test_write_skill_brief_amend(brief):
    kind, path = brief
    entry = {"path": "llms.txt", "action": "skipped", "category": "auth-doc", "reason": "r",
             "date": "2026-10-07", "workflow": "skf-create-skill"}
    proc = _run(WRITER, "amend", "--target", str(path), stdin=json.dumps({"amendments": [entry]}))
    if kind == "legacy":
        assert proc.returncode == 0, proc.stderr
        assert yaml.safe_load(path.read_text(encoding="utf-8"))["scope"]["amendments"] == [entry]
    else:
        _refused(proc, 1, "is not a YAML brief", kind)
        assert path.read_text(encoding="utf-8") == {"two-documents": TWO_DOCUMENTS, "not-yaml": NOT_YAML}[kind]


# Which ast-grep the real runs expect: package.json's test:python pin, or
# ast-grep's minimum under SKF_AST_GREP_AT_MINIMUM=1 (test/ast_grep_pin.py).
_AST_GREP_PIN_SPEC = importlib.util.spec_from_file_location("ast_grep_pin", REPO / "test" / "ast_grep_pin.py")
AST_GREP_PIN = importlib.util.module_from_spec(_AST_GREP_PIN_SPEC)
_AST_GREP_PIN_SPEC.loader.exec_module(AST_GREP_PIN)


def _pinned_ast_grep() -> bool:
    """True when the ast-grep on PATH is the version the real runs use."""
    return AST_GREP_PIN.binary() is not None


@pytest.mark.skipif(not _pinned_ast_grep(), reason="no ast-grep of the version package.json pins")
def test_extract_public_api_full_mode_applies_a_legacy_briefs_scope(tmp_path):
    path = _write(tmp_path / "skill-brief.yaml", LEGACY)
    proc = _run(EXTRACTOR, "--mode", "full", "--source-root", str(_source(tmp_path)), "--brief", str(path),
                "--tier", "Forge", "--head-cap", "0")
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout)
    assert out["status"] == "ok"
    assert (out["scope"]["include"], out["scope"]["exclude"]) == (["src/**"], ["**/test_*"])
    assert out["scope"]["type"] == "public-api" and out["scope"]["languages"] == ["python"]
    assert out["files_in_scope"] == 1, "the brief's exclude leaves the test file out"


def test_extract_public_api_full_mode_refuses_two_documents(tmp_path):
    path = _write(tmp_path / "skill-brief.yaml", TWO_DOCUMENTS)
    proc = _run(EXTRACTOR, "--mode", "full", "--source-root", str(_source(tmp_path)), "--brief", str(path))
    _refused(proc, 2, "is not valid YAML")
    assert proc.stdout == ""


def test_load_coverage_inputs_surface(brief, tmp_path):
    kind, path = brief
    per_file = _write(tmp_path / "per-file-1.json", json.dumps(
        {"file": "src/pkg/__init__.py", "exports_found": ["hello"], "signature_mismatches": []}))
    proc = _run(COVERAGE_INPUTS, "surface", "--per-file", str(per_file), "--name", "unplaced", "--brief", str(path))
    if kind == "legacy":
        assert proc.returncode == 0, proc.stderr
        assert json.loads(proc.stdout)["sets"] == {"all": ["hello", "unplaced"], "scope.include": ["hello"]}
    else:
        _refused(proc, 1, "is not valid YAML", kind)


def test_load_coverage_inputs_without_the_shared_parser_is_an_input_error(tmp_path, monkeypatch):
    module = _load(COVERAGE_INPUTS, "load_coverage_inputs_legacy_brief")
    monkeypatch.setattr(module, "SHARED_SCRIPTS", tmp_path)
    monkeypatch.setattr(module, "_SIBLINGS", {})
    with pytest.raises(module.InputError, match="skf-resolve-authoritative-files.py not found"):
        module.read_brief(str(_write(tmp_path / "skill-brief.yaml", LEGACY)))


def test_read_command_surface_without_the_shared_parser_is_an_input_error(tmp_path, monkeypatch):
    module = _load(TEST_SKILL / "read-command-surface.py", "read_command_surface_legacy_brief")
    monkeypatch.setattr(module._coverage_inputs(), "SHARED_SCRIPTS", tmp_path)
    with pytest.raises(module.InputError, match="skf-resolve-authoritative-files.py not found"):
        module.brief_surface(str(_write(tmp_path / "skill-brief.yaml", LEGACY)))


def test_classify_changed_files(brief, tmp_path):
    kind, path = brief
    proc = _run(CLASSIFIER, "classify", "--source-root", str(_source(tmp_path)), "--brief", str(path))
    if kind == "legacy":
        assert proc.returncode == 0, proc.stderr
        out = json.loads(proc.stdout)
        assert out["mode"] == "full"
        assert out["category_a"]["modified"] == ["src/pkg/__init__.py"]
    else:
        _refused(proc, 1, "is not valid YAML", kind)


def test_source_tree_resolve(brief, tmp_path):
    """A local source, so the call ends once it has read the brief."""
    kind, path = brief
    proc = _run(SOURCE_TREE, "resolve", "--source-repo", str(_source(tmp_path)), "--brief", str(path))
    if kind == "legacy":
        assert proc.returncode == 0, proc.stderr
        assert json.loads(proc.stdout)["skip_reason"] == "not-remote"
    else:
        _refused(proc, 1, "is not valid YAML", kind)


def test_count_imports_count(brief, tmp_path):
    """Create Skill's co-import count, less the files the brief's scope.exclude globs match: `**/test_*` takes out a file
    that the count would keep."""
    kind, path = brief
    root = _source(tmp_path)
    for name in ("a.ts", "test_a.ts"):
        _write(root / "src" / "pkg" / name, "import 'yaml';\n")
    proc = _run(COUNT_IMPORTS, "count", str(root), "--deps", str(_write(tmp_path / "deps.json", '["yaml"]')),
                "--brief", str(path))
    if kind == "legacy":
        assert proc.returncode == 0, proc.stderr
        [dependency] = json.loads(proc.stdout)["dependencies"]
        assert [entry["path"] for entry in dependency["files"]] == ["src/pkg/a.ts"]
    else:
        _refused(proc, 1, "is not valid YAML", kind)


def test_detect_registry_demo(brief, tmp_path):
    kind, path = brief
    proc = _run(REGISTRY, "demo", "--source-root", str(_source(tmp_path)), "--brief", str(path))
    if kind == "legacy":
        assert proc.returncode == 0, proc.stderr
        out = json.loads(proc.stdout)
        assert (out["files_listed"], out["files_scanned"]) == (2, 1)
    else:
        _refused(proc, 2, "is not valid YAML", kind)


# --------------------------------------------------------------------------
# The other scripts that read one, by the function they call for it
# --------------------------------------------------------------------------

# The functions that read a skill brief, by the names the scripts give them: parse_brief_yaml, and each one that calls it
# for another script.
READ_NAMES = {"parse_brief_yaml", "load_brief", "load_brief_text", "load_scope", "read_brief", "_parse_brief"}
TEST_SKILL = REPO / "skills" / "skf-test-skill" / "scripts"
UPDATE_SKILL = REPO / "skills" / "skf-update-skill" / "scripts"
CREATE_SKILL = REPO / "skills" / "skf-create-skill" / "scripts"
ENTRY = {"export_name": "hello", "export_type": "function", "source_file": "src/pkg/__init__.py", "source_line": 1,
         "confidence": "T1", "signature_source": "T1"}
# (script, its arguments, its stdin, the exit code of a brief of two documents). `{t}` is the test's folder, whose files
# the test writes, `{b}` the brief.
READS = [
    (SHARED / "skf-load-provenance.py", "baseline --metadata {t}/metadata.json --current-tier Forge --brief {b}", "", 0),
    (SHARED / "skf-merge-doc-urls.py", "--existing-brief {b}", "", 2),
    (SHARED / "skf-extraction-inventory.py", "metadata --inventory {t}/inventory.json --brief {b} --stats {t}/stats.json "
     "--skf-root {t} --target {t}/written.json", '{"language": "python", "qmd_version": null, "version": "1.0.0", '
     '"source_root": null, "source_commit": null, "source_ref": null}', 1),
    (SHARED / "skf-verify-provenance-completeness.py", "classify-stale --names {t}/names.json --provenance {t}/map.json "
     "--source-root {t}/source --brief {b}", "", 2),
    (SHARED / "skf-fetch-temporal.py", "repo --brief {b}", "", 2),
    (SHARED / "skf-detect-scripts-assets.py", "detect {t}/source --brief {b}", "", 1),
    (SHARED / "skf-compare-file-hashes.py", "compare {t}/map.json {t}/source --brief {b}", "", 0),
    (SHARED / "skf-build-change-manifest.py", "gap-records --plan --manifest {t}/changes.json --provenance-map {t}/map.json "
     "--source-root {t}/source --brief {b}", "", 1),
    (UPDATE_SKILL / "skf-new-file-diff.py", "{t}/map.json --brief {b}", '{"scripts": [], "assets": []}', 2),
    (CREATE_SKILL / "scan-doc-rot.py", "--brief {b} {t}/SKILL.md", "", 1),
    (TEST_SKILL / "stage-helper-payload.py", "detect-workspaces --source-root {t}/source --brief {b}", "", 1),
    (TEST_SKILL / "read-command-surface.py", "read --source-root {t}/source --brief {b} --output {t}/surface.json", "", 1),
    (TEST_SKILL / "read-command-surface.py", "select --commands {t}/commands.json --brief {b} --output {t}/choice.json", "", 1),
]


@pytest.mark.parametrize(("script", "arguments", "stdin", "code"), READS, ids=[f"{row[0].stem}-{n}" for n, row in enumerate(READS)])
def test_each_other_reader(brief, tmp_path, script, arguments, stdin, code):
    """A 1.x brief is read, and the other two are refused by the parser's own message."""
    kind, path = brief
    _source(tmp_path)
    _write(tmp_path / "SKILL.md", "---\nname: my-skill\ndescription: Compiles things.\n---\n# my-skill\n")
    for name, content in (("metadata.json", {"name": "my-skill", "version": "1.0.0"}), ("map.json", {"entries": [ENTRY]}),
                          ("names.json", ["hello"]), ("inventory.json", {"exports": []}), ("stats.json", {"stats": {}, "confidence_distribution": {}}),
                          ("changes.json", {"entries": []}), ("commands.json", {"commands": []})):
        _write(tmp_path / name, json.dumps(content))
    argv = [word.replace("{t}", tmp_path.as_posix()).replace("{b}", path.as_posix()) for word in arguments.split()]
    proc = _run(script, *argv, stdin=stdin)
    said = proc.stdout + proc.stderr
    assert proc.returncode == (0 if kind == "legacy" else code), said
    assert not any(reason in said for reason in REFUSED.values()) if kind == "legacy" else _says(kind, said), said


def test_the_drafts_script_finds_a_legacy_brief(brief, tmp_path):
    """`briefs` lists the finished briefs of a target, and leaves out a file it cannot read as one."""
    kind, path = brief
    _write(tmp_path / "forge" / "my-skill" / "skill-brief.yaml", path.read_text(encoding="utf-8"))
    proc = _run(SHARED / "skf-brief-drafts.py", "briefs", "--forge-data", str(tmp_path / "forge"), stdin=BRIEF["source_repo"])
    assert proc.returncode == 0, proc.stderr
    assert [found["name"] for found in json.loads(proc.stdout)] == (["my-skill"] if kind == "legacy" else [])


def test_the_repository_probe_reads_the_source_repo_of_a_legacy_brief(brief):
    """In this process: the script itself goes on to ask GitHub."""
    kind, path = brief
    module = _load(SHARED / "skf-github-probe.py", "skf_github_probe_legacy_brief")
    if kind == "legacy":
        assert module._recorded(str(path), None) == (BRIEF["source_repo"], None)
    else:
        with pytest.raises(ValueError) as caught:
            module._recorded(str(path), None)
        assert _says(kind, str(caught.value))


def test_the_documentation_detector_reads_the_source_repo_of_a_legacy_brief(brief):
    """In this process: the script itself goes on to ask GitHub."""
    kind, path = brief
    module = _load(SHARED / "skf-detect-docs.py", "skf_detect_docs_legacy_brief")
    if kind == "legacy":
        assert module.brief_source_repo(str(path)) == BRIEF["source_repo"]
    else:
        with pytest.raises(ValueError) as caught:
            module.brief_source_repo(str(path))
        assert _says(kind, str(caught.value))


def test_every_script_that_calls_one_of_these_functions_is_in_this_file():
    """Built from the scripts under skills/: a new reader needs a row here."""
    calling = {path for path in (REPO / "skills").rglob("*.py") for node in ast.walk(ast.parse(path.read_bytes()))
               if (node.attr if isinstance(node, ast.Attribute) else getattr(node, "id", None)) in READ_NAMES}
    assert calling == {RESOLVER, VALIDATOR, QUICK_BATCH, GAP_DISPATCH, ASSEMBLY_SHAPE, WRITER, EXTRACTOR, CLASSIFIER, REGISTRY,
                       SOURCE_TREE, COUNT_IMPORTS, COVERAGE_INPUTS, SHARED / "skf-brief-drafts.py",
                       SHARED / "skf-detect-docs.py", SHARED / "skf-github-probe.py", *(row[0] for row in READS)}
