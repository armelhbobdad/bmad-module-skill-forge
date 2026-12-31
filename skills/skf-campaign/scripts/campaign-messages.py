# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml"]
# ///
"""Campaign Messages: what a campaign script says of an address or of broken YAML, with no login in it.

The other campaign scripts load this file from beside them; it has no
command line. A brief, a manifest, a directive or a state can hold the
address of a repository with a login or a key in it, and what a script
prints is shown, and in part logged.

  address(value)     a repository's address without its login and its key:
                     without_login of skf-source-root.py. Any other value
                     comes back as it is.
  quoted(text)       a message that quotes what somebody typed, without the
                     logins in it: in_message of skf-source-root.py. A key
                     behind a `?` stays, but in an address given as `known`,
                     a pair (as it was written, address of it).
  load_yaml(text)    yaml.safe_load, whose error gives what is wrong and in
                     which line, in the words of yaml_problem of
                     skf-resolve-authoritative-files.py: PyYAML's own
                     message quotes the line, a tag or an alias.

Without those helpers beside them (a partial install), address and quoted
leave out what stands between `://` and an `@` and a `<user>:<password>@`,
address the `?...` and the `#...` too, and load_yaml gives the number of the
line alone, so no message is lost.
"""

from __future__ import annotations

import functools
import importlib.util
import re
import sys
from pathlib import Path
from typing import Any

import yaml

# Shipped scripts are consumer files, not a place for interpreter caches.
sys.dont_write_bytecode = True

SHARED_SCRIPTS = Path(__file__).resolve().parent.parent.parent / "bmod-skf" / "scripts"
ADDRESS_SCRIPT = "skf-source-root.py"
BRIEF_SCRIPT = "skf-resolve-authoritative-files.py"
# An address that was given as a file: a Path keeps one slash of its `//`, a backslash on Windows, two in a repr.
_AS_PATH_RE = re.compile(r"\b((?:https?|ftps?):)[\\/]{1,2}(?=[^\s'\"`<>/?#\\]+@)", re.IGNORECASE)
# The logins the partial install knows. `git@` is none, nor are a drive, a port, `npm:@scope` and `https://<host>/@user`.
_LOGIN_RE = re.compile(r"(?<=://)(?!git@)[^\s'\"`<>/?#]*@|(?<![^\s'\"`<>/])(?![A-Za-z]:[\\/])[^\s'\"`<>/:@]+:(?!//|\d+/)"
                       r"[^\s'\"`<>]*[^\s'\"`<>/]@")


@functools.cache
def _helper(name: str) -> Any:
    spec = importlib.util.spec_from_file_location(Path(name).stem.replace("-", "_"), SHARED_SCRIPTS / name)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def address(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    try:
        return _helper(ADDRESS_SCRIPT).without_login(value, page=False)
    except Exception:  # noqa: BLE001 - nothing about the form of an address stops a campaign
        return re.split("[?#]", _LOGIN_RE.sub("", value), maxsplit=1)[0]


def quoted(text: str, *known: tuple[str, str]) -> str:
    text = _AS_PATH_RE.sub(r"\1//", text)
    try:
        return _helper(ADDRESS_SCRIPT).in_message(text, *known)
    except Exception:  # noqa: BLE001 - as above
        for written, clean in known:
            text = text.replace(written, clean)
        return _LOGIN_RE.sub("", text)


def load_yaml(text: str) -> Any:
    """yaml.safe_load, whose error quotes nothing of `text`."""
    try:
        return yaml.safe_load(text)
    except yaml.YAMLError as exc:
        error = exc
    try:
        problem = _helper(BRIEF_SCRIPT).yaml_problem(error, text)
    except Exception:  # noqa: BLE001 - as above
        mark = getattr(error, "problem_mark", None) or getattr(error, "context_mark", None)
        problem = f"it cannot be read at line {mark.line + 1}" if mark else "it cannot be read"
    raise yaml.YAMLError(problem)
