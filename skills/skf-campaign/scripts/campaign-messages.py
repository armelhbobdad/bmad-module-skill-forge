# /// script
# requires-python = ">=3.11"
# dependencies = []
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
                     logins in it: in_message of skf-source-root.py.
  yaml_problem(exc)  a YAML error's problem and the number of its line, in
                     the words parse_brief_yaml has for a broken brief:
                     PyYAML's own message quotes the line. Any other error
                     comes back as its text.

Without that helper beside them (a partial install), address and quoted
leave out all that stands before an `@`, so no message is lost.
"""

from __future__ import annotations

import functools
import importlib.util
import re
import sys
from pathlib import Path
from typing import Any

# Shipped scripts are consumer files, not a place for interpreter caches.
sys.dont_write_bytecode = True

SOURCE_ROOT_SCRIPT = Path(__file__).resolve().parent.parent.parent / "bmod-skf" / "scripts" / "skf-source-root.py"


@functools.cache
def _rules() -> Any:
    spec = importlib.util.spec_from_file_location("skf_source_root", SOURCE_ROOT_SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _before_at_left_out(text: str) -> str:
    return re.sub(r"[^\s'\"`<>]+@", "", text)


def address(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    try:
        return _rules().without_login(value, page=False)
    except Exception:  # noqa: BLE001 - nothing about the form of an address stops a campaign
        return _before_at_left_out(value)


def quoted(text: str) -> str:
    try:
        return _rules().in_message(text)
    except Exception:  # noqa: BLE001 - as above
        return _before_at_left_out(text)


def yaml_problem(exc: Exception) -> str:
    mark = getattr(exc, "problem_mark", None) or getattr(exc, "context_mark", None)
    problem = getattr(exc, "problem", None) or getattr(exc, "context", None)
    if not problem:
        return str(exc)
    return quoted(problem) + (f" at line {mark.line + 1}" if mark else "")
