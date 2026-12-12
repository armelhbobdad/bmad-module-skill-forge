#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml"]
# ///
#
# SKF Skill Check, a Python port of skill-check 1.2.0
# (https://github.com/thedaviddias/skill-check).
#
# The rule set, rule messages and suggestions, defaults, quality score and
# auto-fix rules are ported from skill-check 1.2.0, which carries this notice:
#
#   MIT License
#
#   Copyright (c) 2026 David Dias
#
#   Permission is hereby granted, free of charge, to any person obtaining a copy
#   of this software and associated documentation files (the "Software"), to deal
#   in the Software without restriction, including without limitation the rights
#   to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
#   copies of the Software, and to permit persons to whom the Software is
#   furnished to do so, subject to the following conditions:
#
#   The above copyright notice and this permission notice shall be included in all
#   copies or substantial portions of the Software.
#
#   THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
#   IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
#   FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
#   AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
#   LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
#   OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
#   SOFTWARE.
#
# SKF's own parts (the Python port, the YAML 1.2 loader, surgical --fix, the
# skf profile and its skf.* rules) are part of Skill Forge, MIT License,
# Copyright (c) 2025 BMad Code, LLC; see the LICENSE file of Skill Forge.
"""SKF Skill Check: lint SKILL.md files, score them and fix what has one answer.

A Python port of skill-check 1.2.0 for Skill Forge: no Node, no network, one
file, pyyaml only. The default `parity` profile reproduces skill-check 1.2.0's
diagnostics and quality scores (golden tests in
test/fixtures/skill-check-1.2.0 prove it); the `skf` profile fixes upstream
quirks and adds `skf.*` rules that carry no score weight.

Commands (JSON on stdout unless --format text; nothing printed after it):

  check [<target>] [--format json|sarif|text] [--fix] [--fix-description]
        [--profile parity|skf] [--skill-dir-name NAME] [--known-field F]...
        [--config FILE] [--strict] [--lenient] [--fail-on-warning]
        [--max-body-lines N] [--max-description-chars N]
        [--include GLOB]... [--exclude GLOB]... [--baseline FILE]
  diff <a> <b> [--format text|json] [--profile parity|skf] [--config FILE]
  rules [<rule-id>] [--format text|json] [--profile parity|skf]

  A bare `skf-skill-check.py <target>` means `check <target>`.
  `--no-security-scan` and `--skip-security` are accepted and ignored: this
  port has no security scan (security never feeds the quality score).

check JSON (skill-check 1.2.0's keys first, in its order):
  summary {skillCount, errorCount, warningCount}, diagnostics[], metadata
  {roots, include, exclude, format}, scores[] {skillId, relativePath, score,
  breakdown}, baseline {new, fixed, unchanged} (only with --baseline), then
  fixes[] {ruleId, file, applied, reason?}, filesUpdated[] and tool {name,
  version, parity, profile}.

Exit codes: 0 no error; 1 errorCount > 0 (or any warning with --strict or
--fail-on-warning); 2 usage, config or internal error (message on stderr,
nothing on stdout).

--fix edits lines in place: it never re-serializes the frontmatter, never
discards frontmatter it cannot parse, verifies each edit by parsing the result
and writes atomically. It changes `description` only with --fix-description.

Differences from skill-check 1.2.0 that hold in both profiles:
  - a `skill-check.config.json` in the current folder is read only when
    --config names it;
  - file paths in the output use `/` on every platform;
  - JavaScript plugins, the security scan, remote targets, html/github/share
    output, --interactive, split-body, new, watch, init and report are not
    ported.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import stat
import sys
import time
import unicodedata
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable

import yaml

TOOL_NAME = "skf-skill-check"
PARITY_TARGET = "skill-check@1.2.0"
PROFILES = ("parity", "skf")
FORMATS = ("json", "sarif", "text")
_IS_WINDOWS = os.name == "nt"
_REPLACE_WAIT_SECONDS = 5.0


class CliError(Exception):
    """A usage, config or internal error: message on stderr, exit 2."""


# ---------------------------------------------------------------------------
# 1. JavaScript parity primitives
# ---------------------------------------------------------------------------

# JavaScript's `\s` (and what String.prototype.trim strips): tab, LF, VT, FF,
# CR, space, U+00A0, U+1680, U+2000-U+200A, U+2028, U+2029, U+202F, U+205F,
# U+3000 and U+FEFF. Python's str.split() and str.strip() differ: they also
# take U+001C-U+001F and U+0085, and never U+FEFF.
JS_WS_CLASS = "\t\n\v\f\r    -     　﻿"
JS_WS_CHARS = (
    "\t\n\v\f\r   "
    + "".join(chr(c) for c in range(0x2000, 0x200B))
    + "    　﻿"
)
_JS_WS_RUN = re.compile(f"[{JS_WS_CLASS}]+")
_LINE_BREAK = re.compile(r"\r?\n")
# JavaScript's `.` (without the s flag) stops at these line terminators.
_JS_NOT_LINE_TERMINATOR = "[^\n\r  ]"


def js_trim(text: str) -> str:
    return text.strip(JS_WS_CHARS)


def js_len(text: str) -> int:
    """String length in UTF-16 code units, as JavaScript's `.length` counts it."""
    return len(text.encode("utf-16-le", "surrogatepass")) // 2


def js_split_lines(text: str) -> list[str]:
    """`text.split(/\\r?\\n/)`; unlike str.splitlines() it keeps a last empty part."""
    return _LINE_BREAK.split(text)


def js_word_count(text: str) -> int:
    """`text.split(/\\s+/).filter(Boolean).length` with JavaScript's `\\s`."""
    return sum(1 for part in _JS_WS_RUN.split(text) if part)


def js_round(value: float) -> int:
    """Math.round: halves round up (toward +infinity), not to even."""
    return int(math.floor(value + 0.5))


def js_number_string(value: float | int) -> str:
    """Number.prototype.toString() for a JavaScript number (an IEEE double)."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        if abs(value) <= 2**53:
            return str(value)
        value = float(value)
    if math.isnan(value):
        return "NaN"
    if math.isinf(value):
        return "Infinity" if value > 0 else "-Infinity"
    if value == 0:
        return "0"
    sign = "-" if value < 0 else ""
    # repr() gives the shortest digits that round-trip, as JavaScript does.
    _, digit_tuple, exponent = Decimal(repr(abs(value))).as_tuple()
    digits = "".join(map(str, digit_tuple)).lstrip("0")
    while len(digits) > 1 and digits.endswith("0"):
        digits, exponent = digits[:-1], exponent + 1
    point = len(digits) + exponent
    k, n = len(digits), point
    if k <= n <= 21:
        out = digits + "0" * (n - k)
    elif 0 < n <= 21:
        out = digits[:n] + "." + digits[n:]
    elif -6 < n <= 0:
        out = "0." + "0" * (-n) + digits
    else:
        e = n - 1
        out = digits[0] + ("." + digits[1:] if k > 1 else "") + "e" + ("+" if e >= 0 else "-") + str(abs(e))
    return sign + out


def js_truthy(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return not (value == 0 or (isinstance(value, float) and math.isnan(value)))
    if isinstance(value, str):
        return value != ""
    return True  # arrays and objects are truthy in JavaScript, even empty ones


def js_string(value: Any) -> str:
    """String(value) for a value YAML.parse produced."""
    if value is None:
        return "null"
    if isinstance(value, str):
        return value
    if isinstance(value, (bool, int, float)):
        return js_number_string(value)
    if isinstance(value, list):
        return ",".join("" if item is None else js_string(item) for item in value)
    return "[object Object]"


def js_sort_key(text: str) -> bytes:
    """Array.prototype.sort's default order: UTF-16 code units."""
    return text.encode("utf-16-be", "surrogatepass")


# String.prototype.localeCompare (ICU root collation, as Node's en-US uses) for
# printable ASCII: primary groups in collation order, each listing the
# lowercase form first. A precomposed accented letter sorts with its base
# letter, its accents compared at a second level (ICU's secondary weights,
# approximated by code point); other characters sort after ASCII by code point.
_LOCALE_GROUPS = [
    " ", "_", "-", ",", ";", ":", "!", "?", ".", "'", '"', "(", ")", "[", "]", "{", "}", "@",
    "*", "/", "\\", "&", "#", "%", "`", "^", "+", "<", "=", ">", "|", "~", "$",
    "0", "1", "2", "3", "4", "5", "6", "7", "8", "9",
] + [chr(c) + chr(c).upper() for c in range(ord("a"), ord("z") + 1)]
_LOCALE_PRIMARY = {ch: rank for rank, group in enumerate(_LOCALE_GROUPS) for ch in group}
_LOCALE_TERTIARY = {ch: idx for group in _LOCALE_GROUPS for idx, ch in enumerate(group)}


def _collation_element(ch: str) -> tuple[int, int, int]:
    if ch in _LOCALE_PRIMARY:
        return _LOCALE_PRIMARY[ch], 0, _LOCALE_TERTIARY[ch]
    decomposed = unicodedata.normalize("NFD", ch)
    if len(decomposed) > 1 and decomposed[0] in _LOCALE_PRIMARY:
        base = decomposed[0]
        return _LOCALE_PRIMARY[base], sum(ord(m) for m in decomposed[1:]), _LOCALE_TERTIARY[base]
    return 1000 + ord(ch), 0, 0


def locale_key(text: str) -> tuple:
    elements = [_collation_element(ch) for ch in text]
    return tuple(tuple(e[level] for e in elements) for level in range(3))


def to_posix(path_text: str) -> str:
    return path_text.replace(os.sep, "/") if os.sep != "/" else path_text


# ---------------------------------------------------------------------------
# 2. YAML 1.2 core loader and the frontmatter split
# ---------------------------------------------------------------------------


class Yaml12CoreLoader(yaml.SafeLoader):
    """PyYAML with the YAML 1.2 core schema the `yaml` npm package (v2) uses.

    Booleans are only true/True/TRUE/false/False/FALSE (`on`, `yes` stay
    strings); null is ~/null/Null/NULL or empty; ints are decimal, 0o octal or
    0x hex (no sexagesimal, no `_`); no implicit timestamps (dates stay
    strings); `<<` is an ordinary key. A repeated key in any mapping raises
    "Map keys must be unique". Mappings load as JavaScript objects would:
    keys become strings and array-index keys come first.
    """


def _scan_to_next_token(self) -> None:
    """PyYAML's scanner, except that a tab after a token on the same line is
    separation whitespace (YAML 1.2), while a tab that indents a line stays
    an error, as in the yaml package ("Tabs are not allowed as indentation")."""
    if self.index == 0 and self.peek() == "\ufeff":
        self.forward()
    inline = self.column > 0
    while True:
        if not inline:  # a line holding only spaces and tabs is blank, not indented
            length = 0
            while self.peek(length) in " \t":
                length += 1
            if self.peek(length) in "\0\r\n\x85\u2028\u2029" and "\t" in self.prefix(length):
                self.forward(length)
        while self.peek() == " " or (inline and self.peek() == "\t"):
            self.forward()
        if self.peek() == "#":
            while self.peek() not in "\0\r\n\x85\u2028\u2029":
                self.forward()
        if self.scan_line_break():
            inline = False
            if not self.flow_level:
                self.allow_simple_key = True
        else:
            return


def _scan_plain_spaces(self, indent, start_mark):
    """PyYAML's scan_plain_spaces, with tabs kept inside a plain scalar on its line (YAML 1.2)."""
    chunks = []
    length = 0
    while self.peek(length) in " \t":
        length += 1
    whitespaces = self.prefix(length)
    self.forward(length)
    ch = self.peek()
    if ch in "\r\n\x85\u2028\u2029":
        line_break = self.scan_line_break()
        self.allow_simple_key = True
        prefix = self.prefix(3)
        if prefix in ("---", "...") and self.peek(3) in "\0 \t\r\n\x85\u2028\u2029":
            return None
        breaks = []
        while self.peek() in " \r\n\x85\u2028\u2029":
            if self.peek() == " ":
                self.forward()
            else:
                breaks.append(self.scan_line_break())
                prefix = self.prefix(3)
                if prefix in ("---", "...") and self.peek(3) in "\0 \t\r\n\x85\u2028\u2029":
                    return None
        if line_break != "\n":
            chunks.append(line_break)
        elif not breaks:
            chunks.append(" ")
        chunks.extend(breaks)
    elif whitespaces:
        chunks.append(whitespaces)
    return chunks


Yaml12CoreLoader.scan_to_next_token = _scan_to_next_token  # type: ignore[assignment]
Yaml12CoreLoader.scan_plain_spaces = _scan_plain_spaces  # type: ignore[assignment]
Yaml12CoreLoader.yaml_implicit_resolvers = {}
Yaml12CoreLoader.add_implicit_resolver(
    "tag:yaml.org,2002:null", re.compile(r"^(?:~|null|Null|NULL|)$"), ["~", "n", "N", ""]
)
Yaml12CoreLoader.add_implicit_resolver(
    "tag:yaml.org,2002:bool", re.compile(r"^(?:true|True|TRUE|false|False|FALSE)$"), list("tTfF")
)
Yaml12CoreLoader.add_implicit_resolver(
    "tag:yaml.org,2002:int", re.compile(r"^(?:[-+]?[0-9]+|0o[0-7]+|0x[0-9a-fA-F]+)$"), list("-+0123456789")
)
Yaml12CoreLoader.add_implicit_resolver(
    "tag:yaml.org,2002:float",
    re.compile(
        r"^(?:[-+]?(?:\.[0-9]+|[0-9]+(?:\.[0-9]*)?)(?:[eE][-+]?[0-9]+)?"
        r"|[-+]?\.(?:inf|Inf|INF)|\.nan|\.NaN|\.NAN)$"
    ),
    list("-+.0123456789"),
)


_INT_RE = re.compile(r"^(?:[-+]?[0-9]+|0o[0-7]+|0x[0-9a-fA-F]+)$")
_FLOAT_RE = re.compile(
    r"^(?:[-+]?\.(?:inf|Inf|INF)|\.nan|\.NaN|\.NAN"
    r"|[-+]?(?:\.[0-9]+|[0-9]+(?:\.[0-9]*)?)[eE][-+]?[0-9]+|[-+]?(?:\.[0-9]+|[0-9]+\.[0-9]*))$"
)
_BOOL_RE = re.compile(r"^(?:true|True|TRUE|false|False|FALSE)$")
_NULL_RE = re.compile(r"^(?:~|null|Null|NULL|)$")


# An explicit tag (`!!int '12'`) applies only when the text has that tag's
# form; otherwise the yaml package keeps the string (`!!float '1'` is "1").
def _construct_int(loader: Yaml12CoreLoader, node: yaml.ScalarNode) -> int | str:
    text = loader.construct_scalar(node)
    if not _INT_RE.match(text):
        return text
    if text.startswith("0o"):
        return int(text[2:], 8)
    if text.startswith("0x"):
        return int(text[2:], 16)
    return int(text, 10)


def _construct_float(loader: Yaml12CoreLoader, node: yaml.ScalarNode) -> float | str:
    text = loader.construct_scalar(node)
    if not _FLOAT_RE.match(text):
        return text
    lowered = text.lower()
    if lowered.endswith(".inf"):
        return -math.inf if text.startswith("-") else math.inf
    if lowered == ".nan":
        return math.nan
    return float(text)


def _construct_bool(loader: Yaml12CoreLoader, node: yaml.ScalarNode) -> bool | str:
    text = loader.construct_scalar(node)
    return text.lower() == "true" if _BOOL_RE.match(text) else text


def _construct_null(loader: Yaml12CoreLoader, node: yaml.ScalarNode) -> None | str:
    text = loader.construct_scalar(node)
    return None if _NULL_RE.match(text) else text


def _construct_binary(loader: Yaml12CoreLoader, node: yaml.ScalarNode) -> dict:
    """!!binary becomes a Uint8Array: an object whose keys are the byte indexes."""
    data = yaml.constructor.SafeConstructor.construct_yaml_binary(loader, node)
    return {str(i): b for i, b in enumerate(data)}


def _construct_opaque(loader: Yaml12CoreLoader, node: yaml.Node) -> dict:
    """!!timestamp (a Date) and !!set (a Set): objects with no enumerable keys."""
    return {}


def _construct_unknown(loader: Yaml12CoreLoader, node: yaml.Node):
    """An unknown tag keeps the plain value of its node, as the yaml package does."""
    if isinstance(node, yaml.ScalarNode):
        return loader.construct_scalar(node)
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node, deep=True)
    return _construct_mapping(loader, node, deep=True)


def _key_identity(key: Any) -> tuple | None:
    """What makes two keys equal for yaml's uniqueKeys check (JavaScript ===)."""
    if key is None:
        return ("null",)
    if isinstance(key, bool):
        return ("bool", key)
    if isinstance(key, (int, float)):
        if isinstance(key, float) and math.isnan(key):
            return None
        return ("number", key)
    if isinstance(key, str):
        return ("string", key)
    return None  # a collection key is never equal to another node


def _js_property_name(key: Any) -> str:
    """The property name a JavaScript object gets for a YAML key."""
    if isinstance(key, str):
        return key
    if key is None:
        return ""
    if isinstance(key, (bool, int, float)):
        return js_number_string(key)
    if isinstance(key, list):
        return "[ " + ", ".join(_js_property_name(item) for item in key) + " ]"
    if isinstance(key, dict):
        return "{ " + ", ".join(f"{k}: {_js_property_name(v)}" for k, v in key.items()) + " }"
    return str(key)


_ARRAY_INDEX = re.compile(r"^(?:0|[1-9][0-9]*)$")


def _is_array_index(name: str) -> bool:
    return bool(_ARRAY_INDEX.match(name)) and int(name) < 2**32 - 1


def js_object(pairs: list[tuple[str, Any]]) -> dict:
    """Assign pairs to a JavaScript object: a repeated name keeps its first
    position and takes the last value; array-index names come first, ascending."""
    obj: dict[str, Any] = {}
    for name, value in pairs:
        obj[name] = value
    indexes = sorted((n for n in obj if _is_array_index(n)), key=int)
    if not indexes:
        return obj
    ordered = {n: obj[n] for n in indexes}
    ordered.update((n, v) for n, v in obj.items() if not _is_array_index(n))
    return ordered


def _construct_mapping(loader: Yaml12CoreLoader, node: yaml.MappingNode, deep: bool = False) -> dict:
    if not isinstance(node, yaml.MappingNode):
        raise yaml.constructor.ConstructorError(
            None, None, f"expected a mapping node, but found {node.id}", node.start_mark
        )
    seen: set = set()
    pairs: list[tuple[str, Any]] = []
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=True)
        identity = _key_identity(key)
        if identity is not None:
            if identity in seen:
                raise yaml.constructor.ConstructorError(
                    None, None, "Map keys must be unique", key_node.start_mark
                )
            seen.add(identity)
        pairs.append((_js_property_name(key), loader.construct_object(value_node, deep=deep)))
    return js_object(pairs)


def _construct_map(loader: Yaml12CoreLoader, node: yaml.MappingNode):
    data: dict = {}
    yield data
    data.update(_construct_mapping(loader, node))


Yaml12CoreLoader.add_constructor("tag:yaml.org,2002:int", _construct_int)
Yaml12CoreLoader.add_constructor("tag:yaml.org,2002:float", _construct_float)
Yaml12CoreLoader.add_constructor("tag:yaml.org,2002:bool", _construct_bool)
Yaml12CoreLoader.add_constructor("tag:yaml.org,2002:map", _construct_map)
Yaml12CoreLoader.add_constructor("tag:yaml.org,2002:null", _construct_null)
Yaml12CoreLoader.add_constructor("tag:yaml.org,2002:binary", _construct_binary)
Yaml12CoreLoader.add_constructor("tag:yaml.org,2002:timestamp", _construct_opaque)
Yaml12CoreLoader.add_constructor("tag:yaml.org,2002:set", _construct_opaque)
for _tag in ("tag:yaml.org,2002:omap", "tag:yaml.org,2002:pairs"):
    Yaml12CoreLoader.add_constructor(_tag, lambda loader, node: loader.construct_sequence(node, deep=True))
Yaml12CoreLoader.add_constructor(None, _construct_unknown)
Yaml12CoreLoader.construct_mapping = _construct_mapping  # type: ignore[assignment]


# YAML 1.2 dropped NEL, LS and PS from the line breaks; PyYAML (YAML 1.1)
# still breaks lines on them. They are swapped for private-use stand-ins
# while parsing and swapped back in every scalar.
_BREAKS_1_1 = "\x85\u2028\u2029"
_STAND_INS = "\uf8f0\uf8f1\uf8f2"
_TO_STAND_IN = str.maketrans(_BREAKS_1_1, _STAND_INS)
_FROM_STAND_IN = str.maketrans(_STAND_INS, _BREAKS_1_1)


def _construct_scalar(self, node):
    value = yaml.constructor.BaseConstructor.construct_scalar(self, node)
    return value.translate(_FROM_STAND_IN) if getattr(self, "swap_breaks", False) else value


Yaml12CoreLoader.construct_scalar = _construct_scalar  # type: ignore[assignment]


def load_yaml(text: str) -> Any:
    """Parse one YAML document with the 1.2 core loader. Raises ValueError.

    Input that does not end in a line break gets one, since the yaml package
    reads the end of input as one (a last `key: |` block keeps its newline).
    """
    swap = any(ch in text for ch in _BREAKS_1_1) and not any(ch in text for ch in _STAND_INS)
    if swap:
        text = text.translate(_TO_STAND_IN)
    if not text.endswith(("\n", "\r")):
        text += "\n"
    loader = Yaml12CoreLoader(text)
    loader.swap_breaks = swap
    try:
        return loader.get_single_data()
    except yaml.MarkedYAMLError as exc:
        mark = exc.problem_mark or exc.context_mark
        problem = exc.problem or exc.context or "invalid YAML"
        where = f" at line {mark.line + 1}, column {mark.column + 1}" if mark else ""
        raise ValueError(f"{problem}{where}") from None
    except (yaml.YAMLError, RecursionError, ValueError, OverflowError, TypeError) as exc:
        raise ValueError(str(exc) or exc.__class__.__name__) from None
    finally:
        loader.dispose()


FRONTMATTER_RE = re.compile(r"^---\r?\n([\s\S]*?)\r?\n---(?:\r?\n|\Z)")


@dataclass
class ParsedFrontmatter:
    frontmatter: dict | None
    raw: str | None
    body: str
    error: str | None = None


def parse_frontmatter(content: str) -> ParsedFrontmatter:
    match = FRONTMATTER_RE.match(content)
    if not match:
        return ParsedFrontmatter(None, None, content)
    raw = match.group(1)
    body = content[match.end():]
    try:
        parsed = load_yaml(raw)
    except ValueError as exc:
        return ParsedFrontmatter(None, raw, body, f"invalid YAML frontmatter: {exc}")
    if not isinstance(parsed, dict):
        return ParsedFrontmatter(None, raw, body, "frontmatter must be a YAML object")
    return ParsedFrontmatter(parsed, raw, body)


def top_level_key_order(raw: str | None) -> list[str]:
    """Top-level keys in source order (before JavaScript's index-first order)."""
    if raw is None:
        return []
    try:
        root = yaml.compose(raw, Loader=Yaml12CoreLoader)
    except (yaml.YAMLError, RecursionError):
        return []
    if not isinstance(root, yaml.MappingNode):
        return []
    return [k.value for k, _ in root.value if isinstance(k, yaml.ScalarNode)]


# ---------------------------------------------------------------------------
# 3. Skill artifacts
# ---------------------------------------------------------------------------


@dataclass
class Skill:
    id: str
    category: str
    slug: str
    file_path: str
    relative_path: str
    content: str
    body: str
    frontmatter: dict | None
    frontmatter_raw: str | None
    parse_error: str | None
    utf8_valid: bool


def derive_category_and_slug(file_path: str) -> tuple[str, str]:
    """skill-check 1.2.0: the segments around the LAST `skills` segment of the
    absolute path, anywhere in it; else the skill folder and its parent."""
    parts = [p for p in os.path.abspath(file_path).split(os.sep) if p]
    if "skills" in parts:
        idx = len(parts) - 1 - parts[::-1].index("skills")
        if idx > 0 and idx + 1 < len(parts):
            return parts[idx - 1], parts[idx + 1]
    folder = os.path.dirname(file_path)
    return os.path.basename(os.path.dirname(folder)), os.path.basename(folder)


def relative_path(cwd: str, abs_path: str) -> str:
    try:
        return to_posix(os.path.relpath(abs_path, cwd))
    except ValueError:  # another drive on Windows: Node keeps the absolute path
        return to_posix(abs_path)


def build_skill(file_path: str, config: "Config") -> Skill:
    abs_path = os.path.abspath(file_path)
    with open(abs_path, "rb") as handle:
        raw_bytes = handle.read()
    try:
        content = raw_bytes.decode("utf-8")
        utf8_valid = True
    except UnicodeDecodeError:
        content = raw_bytes.decode("utf-8", errors="replace")
        utf8_valid = False
    parsed = parse_frontmatter(content)
    category, slug = derive_category_and_slug(abs_path)
    if config.profile == "skf":
        folder = os.path.dirname(abs_path)
        category, slug = os.path.basename(os.path.dirname(folder)), os.path.basename(folder)
    if config.skill_dir_name:
        slug = config.skill_dir_name
    return Skill(
        id=f"{category}/{slug}",
        category=category,
        slug=slug,
        file_path=abs_path,
        relative_path=relative_path(config.cwd, abs_path),
        content=content,
        body=parsed.body,
        frontmatter=parsed.frontmatter,
        frontmatter_raw=parsed.raw,
        parse_error=parsed.error,
        utf8_valid=utf8_valid,
    )


# ---------------------------------------------------------------------------
# 4. Discovery and globs (fast-glob and minimatch semantics, dot: true)
# ---------------------------------------------------------------------------


def _split_braces(body: str) -> list[str] | None:
    parts, depth, start = [], 0, 0
    for idx, ch in enumerate(body):
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append(body[start:idx])
            start = idx + 1
    parts.append(body[start:])
    return parts if len(parts) > 1 else None


def _glob_source(pattern: str) -> str:
    out, i, n = [], 0, len(pattern)
    while i < n:
        ch = pattern[i]
        if ch == "*":
            j = i
            while j < n and pattern[j] == "*":
                j += 1
            seg_start = i == 0 or pattern[i - 1] == "/"
            seg_end = j == n or pattern[j] == "/"
            if j - i >= 2 and seg_start and seg_end:
                if j == n:
                    out.append(".*")
                    i = j
                else:
                    out.append("(?:.*/)?")
                    i = j + 1
                continue
            out.append("[^/]*")
            i = j
        elif ch == "?":
            out.append("[^/]")
            i += 1
        elif ch == "[":
            end = pattern.find("]", i + 2)
            if end == -1:
                out.append(re.escape(ch))
                i += 1
                continue
            inner = pattern[i + 1:end]
            if inner[:1] in ("!", "^"):
                inner = "^" + inner[1:]
            out.append("[" + inner.replace("\\", "\\\\") + "]")
            i = end + 1
        elif ch == "{":
            depth, j = 0, i
            while j < n:
                if pattern[j] == "{":
                    depth += 1
                elif pattern[j] == "}":
                    depth -= 1
                    if depth == 0:
                        break
                j += 1
            options = _split_braces(pattern[i + 1:j]) if j < n else None
            if options is None:
                out.append(re.escape(ch))
                i += 1
                continue
            out.append("(?:" + "|".join(_glob_source(opt) for opt in options) + ")")
            i = j + 1
        elif ch == "\\" and i + 1 < n:
            out.append(re.escape(pattern[i + 1]))
            i += 2
        else:
            out.append(re.escape(ch))
            i += 1
    return "".join(out)


def glob_regex(pattern: str) -> re.Pattern:
    if pattern.startswith("./"):
        pattern = pattern[2:]
    return re.compile("^(?:" + _glob_source(pattern) + ")$", re.DOTALL)


def glob_match(path_text: str, pattern: str) -> bool:
    negate = False
    while pattern.startswith("!"):
        negate, pattern = not negate, pattern[1:]
    return bool(glob_regex(pattern).match(path_text)) != negate


def discover_skill_files(config: "Config") -> list[str]:
    found: dict[str, None] = {}
    include = [p for p in config.include if not p.startswith("!")]
    exclude = list(config.exclude) + [p[1:] for p in config.include if p.startswith("!")]
    include_res = [glob_regex(p) for p in include]
    exclude_res = [glob_regex(p) for p in exclude]
    prune_res = [glob_regex(p[:-3]) for p in exclude if p.endswith("/**")]
    for root in config.roots_abs:
        if os.path.isfile(root):
            if os.path.basename(root) == "SKILL.md":
                found[os.path.abspath(root)] = None
            continue
        if not os.path.isdir(root):
            continue
        visited: set[str] = set()
        for dirpath, dirnames, filenames in os.walk(root, followlinks=True):
            real = os.path.realpath(dirpath)
            if real in visited:
                dirnames[:] = []
                continue
            visited.add(real)
            rel_dir = to_posix(os.path.relpath(dirpath, root))
            rel_dir = "" if rel_dir == "." else rel_dir + "/"
            dirnames[:] = sorted(
                d for d in dirnames if not any(rx.match(rel_dir + d) for rx in prune_res)
            )
            for name in filenames:
                rel = rel_dir + name
                full = os.path.join(dirpath, name)
                if not os.path.isfile(full):
                    continue
                if any(rx.match(rel) for rx in include_res) and not any(rx.match(rel) for rx in exclude_res):
                    found[os.path.abspath(full)] = None
    return sorted(found, key=js_sort_key)
