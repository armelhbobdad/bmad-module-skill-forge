"""Which ast-grep the tests that run a real ast-grep binary expect.

package.json's test:python pins ast-grep-cli (`--with ast-grep-cli==<version>`),
and a test that runs the binary runs only when the ast-grep on PATH is that
version: another version, or none, skips it.

With SKF_AST_GREP_AT_MINIMUM=1 those tests expect ast-grep's minimum in
skills/bmod-skf/scripts/shared/tool-requirements.yaml instead, so the minimum
keeps a run behind it while the pin is newer. The quality workflow's python
job runs every file that loads this module so, after the Python tests, with
`--with ast-grep-cli==<minimum>`. In that mode an ast-grep of another version,
or none, raises WrongAstGrep instead of skipping, so the run cannot pass with
every real run skipped. test/test-ast-grep-pin.py checks that the workflow
step names exactly the files that load this module, at the minimum, and that
a file whose own text runs ast-grep loads it; a file that runs ast-grep only
through an SKF script it cannot see, so review checks that.

Not a test file (no test- prefix, so pytest does not collect it): the test
files under test/ and tests/ load it by path with importlib, as they load the
helpers they test.
"""

from __future__ import annotations

import functools
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PACKAGE_JSON = REPO / "package.json"
TOOL_REQUIREMENTS = REPO / "skills" / "bmod-skf" / "scripts" / "shared" / "tool-requirements.yaml"
AT_MINIMUM_ENV = "SKF_AST_GREP_AT_MINIMUM"
PIN_RE = re.compile(r"--with ast-grep-cli==([\w.]+)")


class WrongAstGrep(RuntimeError):
    """A run on ast-grep's minimum found another ast-grep on PATH, or none."""


def pinned_version() -> str:
    """The ast-grep-cli version package.json's test:python installs."""
    scripts = json.loads(PACKAGE_JSON.read_text(encoding="utf-8"))["scripts"]
    match = PIN_RE.search(scripts["test:python"])
    if match is None:
        raise ValueError("package.json test:python pins no ast-grep-cli version")
    return match.group(1)


def minimum_version() -> str:
    """ast-grep's minimum in tool-requirements.yaml. PyYAML is imported here,
    so a run on the pin needs only the standard library."""
    import yaml

    tools = yaml.safe_load(TOOL_REQUIREMENTS.read_text(encoding="utf-8"))["tools"]
    return tools["ast_grep"]["minimum"]


def at_minimum(env=None) -> bool:
    """True when SKF_AST_GREP_AT_MINIMUM=1 asks for the run on the minimum."""
    return (os.environ if env is None else env).get(AT_MINIMUM_ENV) == "1"


def expected_version(env=None) -> str:
    """The ast-grep version the real runs use: the minimum or the pin."""
    return minimum_version() if at_minimum(env) else pinned_version()


@functools.lru_cache(maxsize=None)
def installed_version(exe: str) -> str | None:
    """The version `<exe> --version` prints (its last word), or None. Cached,
    since a test file can gate many tests on it."""
    try:
        out = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=30, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    words = out.stdout.split()
    return words[-1] if out.returncode == 0 and words else None


def binary(env=None, which=shutil.which, version_of=installed_version) -> str | None:
    """The ast-grep on PATH when it is expected_version(), else None.

    Under SKF_AST_GREP_AT_MINIMUM=1 a missing ast-grep, or another version,
    raises WrongAstGrep instead of returning None.
    """
    expected = expected_version(env)
    exe = which("ast-grep")
    found = version_of(exe) if exe else None
    if found == expected:
        return exe
    if at_minimum(env):
        raise WrongAstGrep(
            f"{AT_MINIMUM_ENV}=1, but the ast-grep on PATH is {found or 'missing'}, not ast-grep's "
            f"minimum {expected}: run with --with ast-grep-cli=={expected}")
    return None


def skip_reason(env=None) -> str:
    """Why a real run is skipped: no ast-grep of the expected version."""
    return f"no ast-grep {expected_version(env)} binary on PATH"
