#!/usr/bin/env python3
"""Tests for test/ast_grep_pin.py, which decides the ast-grep version the
tests that run a real ast-grep binary expect, and for the quality workflow
step that runs those tests on ast-grep's minimum.

- The pin is package.json test:python's `--with ast-grep-cli==<version>`,
  and the minimum is ast-grep's in tool-requirements.yaml.
- Without SKF_AST_GREP_AT_MINIMUM=1 an ast-grep of another version, or none,
  gives no binary, so the real runs skip. With it the runs expect the
  minimum, and another version, or none, raises WrongAstGrep, so they fail.
- The python job's step that sets SKF_AST_GREP_AT_MINIMUM=1 installs
  ast-grep's minimum, runs test:python's command otherwise, and names exactly
  the test files that load test/ast_grep_pin.py: a new test file that loads
  it is run on the minimum too.
- Each pytest run of the python job is in parallel (`-n auto`), and
  test:python itself is not.
- A test file whose own text names ast-grep as a run (a PATH lookup, an
  ast-grep scan or run argv, an ast-grep-cli pin) loads test/ast_grep_pin.py,
  and no test file reads the pin from package.json on its own.

What this file cannot see: most of the files that run a real ast-grep run it
through an SKF script (the extractor, the verifier), so ast-grep is not in
their argv, and it does not check that a file gates those tests on
AST_GREP_PIN.binary(). Review checks those; it only catches a file that names
ast-grep in its own text without loading the helper, and a helper-loading
file left off the run on the minimum.
"""

from __future__ import annotations

import importlib.util
import json
import platform
import re
import shlex
import sys
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parent.parent
THIS_FILE = Path(__file__).resolve().relative_to(REPO).as_posix()
HELPER = "test/ast_grep_pin.py"
WORKFLOW = REPO / ".github" / "workflows" / "quality.yaml"
LOADER = 'spec_from_file_location("ast_grep_pin"'
PARALLEL = ["-n", "auto"]  # what the python job adds to test:python's command
# How a test file's own text shows it runs a real ast-grep: it looks it up on
# PATH, runs a search with it, or pins ast-grep-cli itself. A bare
# ["ast-grep"] list is data (a missing-tools list, a mocked argv), so it does
# not count. A run through an SKF script does not show here (see above).
REAL_AST_GREP = re.compile(r"""which\(\s*["']ast-grep["']|\[\s*["']ast-grep["']\s*,\s*["'](?:scan|run)["']|ast-grep-cli==""")

_SPEC = importlib.util.spec_from_file_location("ast_grep_pin", REPO / HELPER)
pin = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(pin)

AT_MINIMUM = {pin.AT_MINIMUM_ENV: "1"}
NOT_AT_MINIMUM: dict[str, str] = {}


def _test_python() -> list[str]:
    return shlex.split(json.loads((REPO / "package.json").read_text(encoding="utf-8"))["scripts"]["test:python"])


def _minimum() -> str:
    tools = yaml.safe_load((REPO / "skills/bmod-skf/scripts/shared/tool-requirements.yaml").read_text(encoding="utf-8"))
    return tools["tools"]["ast_grep"]["minimum"]


def _found(version):
    """A which/version_of pair: an ast-grep on PATH printing `version`, or
    none when version is None."""
    return (lambda name: f"/bin/{name}" if version else None), (lambda exe: version)


# --------------------------------------------------------------------------
# The helper
# --------------------------------------------------------------------------


def test_the_pin_is_test_pythons_ast_grep_cli():
    words = [w for w in _test_python() if w.startswith("ast-grep-cli==")]
    assert words == [f"ast-grep-cli=={pin.pinned_version()}"]


def test_the_minimum_is_tool_requirements_ast_grep_minimum():
    assert pin.minimum_version() == _minimum()


def test_only_the_value_1_asks_for_the_minimum():
    assert pin.expected_version(AT_MINIMUM) == pin.minimum_version()
    for env in (NOT_AT_MINIMUM, {pin.AT_MINIMUM_ENV: "0"}, {pin.AT_MINIMUM_ENV: "true"}):
        assert pin.expected_version(env) == pin.pinned_version()


def test_the_pinned_ast_grep_is_the_binary():
    which, version_of = _found(pin.pinned_version())
    assert pin.binary(NOT_AT_MINIMUM, which, version_of) == "/bin/ast-grep"


@pytest.mark.parametrize("version", [None, "0.0.1"])
def test_another_ast_grep_or_none_skips_the_runs(version):
    which, version_of = _found(version)
    assert pin.binary(NOT_AT_MINIMUM, which, version_of) is None
    assert pin.skip_reason(NOT_AT_MINIMUM) == f"no ast-grep {pin.pinned_version()} binary on PATH"


def test_a_run_on_the_minimum_takes_the_minimum():
    which, version_of = _found(pin.minimum_version())
    assert pin.binary(AT_MINIMUM, which, version_of) == "/bin/ast-grep"


@pytest.mark.parametrize("version, shown", [(None, "missing"), ("0.0.1", "0.0.1")])
def test_a_run_on_the_minimum_fails_on_another_ast_grep_or_none(version, shown):
    which, version_of = _found(version)
    with pytest.raises(pin.WrongAstGrep) as raised:
        pin.binary(AT_MINIMUM, which, version_of)
    message = str(raised.value)
    assert f"is {shown}, not ast-grep's minimum {pin.minimum_version()}" in message
    assert f"--with ast-grep-cli=={pin.minimum_version()}" in message


def test_the_pinned_version_fails_on_the_minimum_run():
    """The pin is newer than the minimum, so a run on the minimum with the
    pinned ast-grep installed fails instead of quietly using the pin."""
    if pin.pinned_version() == pin.minimum_version():
        pytest.skip("test:python pins the minimum itself")
    which, version_of = _found(pin.pinned_version())
    with pytest.raises(pin.WrongAstGrep):
        pin.binary(AT_MINIMUM, which, version_of)


def test_installed_version_is_the_last_word_of_version(tmp_path):
    # `python --version` prints "Python <version>", as ast-grep prints "ast-grep <version>".
    assert pin.installed_version(sys.executable) == platform.python_version()
    assert pin.installed_version(str(tmp_path / "no-such-binary")) is None


# --------------------------------------------------------------------------
# The quality workflow's run on the minimum
# --------------------------------------------------------------------------


def _pytest_at(words: list[str]) -> int:
    """Where the pytest command starts, after uv run's `--with pytest`."""
    return next(i for i, w in enumerate(words) if w == "pytest" and words[i - 1] != "--with")


def _python_job_steps() -> list[dict]:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]["python"]["steps"]


def _floor_step() -> list[str]:
    runs = [s for s in _python_job_steps() if (s.get("env") or {}).get(pin.AT_MINIMUM_ENV) == "1"]
    assert len(runs) == 1, f"the python job has {len(runs)} steps setting {pin.AT_MINIMUM_ENV}=1, not 1"
    return shlex.split(runs[0]["run"])


def _test_files(root: Path = REPO) -> list[tuple[str, str]]:
    """(path, text) of every Python file under test/ and tests/, but for the
    helper and this file."""
    files = []
    for folder in ("test", "tests"):
        for path in (root / folder).rglob("*.py"):
            rel = path.relative_to(root).as_posix()
            if rel not in (HELPER, THIS_FILE):
                files.append((rel, path.read_text(encoding="utf-8")))
    return sorted(files)


def _loaders(root: Path = REPO) -> list[str]:
    """The test files that load test/ast_grep_pin.py, but for this one."""
    return [rel for rel, text in _test_files(root) if LOADER in text]


def _unpinned_runs(root: Path = REPO) -> list[str]:
    """The test files whose own text names an ast-grep run, but that do not load the helper."""
    return [rel for rel, text in _test_files(root) if REAL_AST_GREP.search(text) and LOADER not in text]


def test_the_run_on_the_minimum_installs_the_minimum():
    assert f"ast-grep-cli=={_minimum()}" in _floor_step()


def test_the_run_on_the_minimum_is_test_pythons_command_on_its_files():
    words = _floor_step()
    at = _pytest_at(words)
    files = []
    for word in words[at + 1:]:
        if word.startswith("-"):
            break
        files.append(word)
    script = _test_python()
    script_at = _pytest_at(script)
    assert script[script_at + 1:script_at + 3] == ["test", "tests"]
    expected_head = [f"ast-grep-cli=={_minimum()}" if w.startswith("ast-grep-cli==") else w for w in script[:script_at]]
    assert words[:at] == expected_head
    assert words[at + 1 + len(files):] == [*script[script_at + 3:], *PARALLEL]
    assert files == _loaders(), (
        "the run on ast-grep's minimum in .github/workflows/quality.yaml must name, in this order, "
        f"every test file that loads {HELPER}")


def test_the_python_job_runs_test_python_in_parallel_and_its_other_callers_do_not():
    """Both runs of the whole suite pass the flag; the script, which `npm test` runs too, holds none of its own."""
    runs = [shlex.split(s["run"]) for s in _python_job_steps() if "test:python" in s.get("run", "")]
    assert runs == [["npm", "run", "test:python", "--", *PARALLEL]] * 2
    script = _test_python()
    assert "pytest-xdist" in script and not [w for w in script if w.startswith(("-n", "--numprocesses", "--dist"))]


def test_the_helper_finds_the_files_that_run_a_real_ast_grep():
    for rel in ("test/test-skf-create-skill-recipes.py", "tests/bmod-skf/test_skf_extract_public_api.py",
                "tests/skf-test-skill/test_score_signatures.py", "test/test-skf-update-source-tree-prose.py"):
        assert rel in _loaders(), rel


@pytest.mark.parametrize("text", ['shutil.which("ast-grep")', "which( 'ast-grep' )", '["ast-grep", "scan", "-r", rule]',
                                  "['ast-grep', 'run', '-p', pattern]", "--with ast-grep-cli==0.45.3"])
def test_a_lookup_a_search_or_a_pin_runs_a_real_ast_grep(text):
    assert REAL_AST_GREP.search(text)


@pytest.mark.parametrize("text", ['"missing_tools": ["ast-grep"]', 'extraction_method=["ast-grep"]',
                                  'mod._run(["ast-grep", "--version"])', '"ast-grep scan"', "ast-grep 0.45.3"])
def test_data_that_names_ast_grep_is_no_run(text):
    assert not REAL_AST_GREP.search(text)


def test_every_test_file_that_names_an_ast_grep_run_loads_the_helper():
    assert _unpinned_runs() == [], (
        f"load {HELPER} and gate the real runs on AST_GREP_PIN.binary() (see test-skf-create-skill-recipes.py), "
        "then add the file to the run on ast-grep's minimum in .github/workflows/quality.yaml")


def test_a_new_file_that_names_an_ast_grep_run_without_the_helper_is_found(tmp_path):
    for rel, body in (("test/test-new-lookup.py", 'X = shutil.which("ast-grep")\n'),
                      ("tests/x/test_new_search.py", 'subprocess.run(["ast-grep", "scan", "-r", "r.yml"])\n'),
                      ("tests/x/test_new_pin.py", 'PIN = re.compile(r"--with ast-grep-cli==([\\w.]+)")\n'),
                      ("test/test-new-loader.py", f'{LOADER}, REPO / "test" / "ast_grep_pin.py")\nshutil.which("ast-grep")\n'),
                      ("test/test-new-data.py", 'MISSING = ["ast-grep"]\n')):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(body, encoding="utf-8")
    assert _unpinned_runs(tmp_path) == ["test/test-new-lookup.py", "tests/x/test_new_pin.py", "tests/x/test_new_search.py"]
    assert _loaders(tmp_path) == ["test/test-new-loader.py"]


def test_no_other_test_file_reads_the_pin_itself():
    readers = [rel for rel, text in _test_files() if "ast-grep-cli==([" in text]
    assert readers == [], f"read the pin through {HELPER} instead: {readers}"
