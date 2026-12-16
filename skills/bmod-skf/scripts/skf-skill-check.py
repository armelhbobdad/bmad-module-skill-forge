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
(the same data, each alias naming the same list: moving the name key past an
anchor name used twice, so that an alias names another list, is not applied,
where 1.2.0 renames the anchors) and writes atomically (a fresh temp file named .skf-<12 hex digits>.tmp beside
the real file, its mode kept).
It changes `description` only with --fix-description. A symlinked SKILL.md is
written through when its real path is inside a scanned root (a SKILL.md given
as the target is its own root); one whose real path is outside every root, or
a read-only file, is kept as is and listed in `fixes` as not applied, with the
reason. Each file is read again just before it is fixed, as 1.2.0 does, so two
paths to one file see each other's fix, and it is written only if it still
holds the bytes the fix was built from. On POSIX the write goes through the
folder's descriptor, opened one part at a time without following a link: a
file or folder swapped for a symlink meanwhile makes the fix not applied,
never a write outside the root. On Windows, and for a folder the port cannot
read on a POSIX system without O_PATH, the write goes by path: the file read
back must be the file checked (Windows cannot refuse a link when it opens
one), but a folder swapped back and forth around the last check can still
take the write, and a temporary file can be left in a folder moved
meanwhile.

Differences from skill-check 1.2.0 that hold in both profiles:
  - a `skill-check.config.json` in the current folder is read only when
    --config names it;
  - file paths in the output use `/` on every platform, and found files are
    sorted by that form (1.2.0 sorts path.resolve's output, backslash paths
    on Windows, where skills/s1200 sorts before skills/s1);
  - JavaScript plugins, the security scan, remote targets, html/github/share
    output, --interactive, split-body, new, watch, init and report are not
    ported;
  - extglobs and (a|b) groups in any pattern, and POSIX classes in include
    and exclude patterns, are refused with exit 2 (1.2.0's picomatch misreads
    POSIX classes; the allowlist, read by minimatch, accepts them); so is, in
    an include or exclude, a "|" or a double quote outside a bracket, and an
    escape such as "\\d", "\\b", "\\n" or "\\1" inside a bracket or out,
    which picomatch passes into its regex as alternation, quoting, a class
    or a control character ("\\a" stays the letter, as in JavaScript, and so
    does "\\B" inside a bracket);
  - a symlink back to a folder already on the walk is not followed again
    (fast-glob follows it until the system refuses the path: on Linux 41
    copies of each skill below it, or exit 2 with "ELOOP: too many symbolic
    links encountered" and nothing on stdout);
  - a brace expansion that gives more than 100000 patterns in an include or
    exclude is refused with exit 2 (1.2.0 stops near 130000 with "Maximum
    call stack size exceeded");
  - UNC and drive-letter link targets are reported as broken without a
    lookup, so Windows never opens a network path;
  - text output (`check --format text`) is the port's own layout, one header
    per file; it and `diff --format text` escape control characters from
    skill files, which 1.2.0 prints raw (U+FFFD for a lone surrogate);
  - --fix keeps a read-only SKILL.md as is and exits by the diagnostics
    (1.2.0 stops with exit 2, "EACCES: permission denied, open ...", and
    prints nothing); it keeps a writable SKILL.md in a read-only folder as is
    ("the folder is read-only"), where 1.2.0 writes it in place; and it
    replaces a hard-linked SKILL.md with a new file, so the file's other
    names keep the old text, where 1.2.0 writes through every name; a
    bind-mounted SKILL.md (a single-file container volume) cannot be
    replaced, so its fix is not applied ("write failed: Device or resource
    busy"), where 1.2.0 writes it in place;
  - output.reportPath is written the same way: in a read-only folder that
    already holds the report, 1.2.0 writes it in place and the port exits 2;
    a hard-linked report is replaced, not written through; a bind-mounted
    report (EBUSY) is exit 2, and so is a device such as /dev/null, a FIFO
    or /dev/stdout on a pipe ("it is not a regular file"), where 1.2.0
    writes into them; when the
    report cannot be written, 1.2.0 prints it on stdout and then exits 2,
    the port prints nothing (exit 2 never prints on stdout); after a report
    it wrote, 1.2.0 prints "Wrote <path>" on stdout, and the port prints
    nothing after the report; and a report longer than V8's string limit
    (2**29 - 24 code units), which 1.2.0 cannot build ("Invalid string
    length", exit 2), is written;
  - YAML read by PyYAML rather than the yaml package:
    - a lone CR inside the frontmatter is a line break, where 1.2.0 reads it
      as content, so text that holds one can fail in either tool: 1.2.0 gives
      frontmatter.required ("Nested mappings are not allowed in compact
      mappings") when the CR separates two keys, the port when the CR sits
      inside a scalar, a comment or a key;
    - an anchor or alias name takes only ASCII letters, digits, "-" and "_";
      "&a.b" or "&\u00fc" is frontmatter.required, where 1.2.0 takes any
      character but a space, a line break and ",[]{}";
    - block, compact and flow collections nested deeper than about 320
      levels, in a value or in a key, are frontmatter.required ("maximum
      recursion depth exceeded"), where 1.2.0 reads them up to 600 to 1000
      levels;
    - a core tag on a node of the wrong kind (!!str, !!int, !!float, !!bool
      or !!null on a list or mapping, !!seq on a scalar or on nothing, !!map
      on a list, a scalar or nothing, and !!binary, !!timestamp, !!set,
      !!omap or !!pairs on the wrong kind) in a value is
      frontmatter.required, where yaml keeps the plain value with a warning
      (inside a key it is no error: the key is named, see below); !!binary
      with unpadded or invalid base64 is frontmatter.required, where yaml
      decodes it leniently; and !!timestamp on text that is not a date is
      read as text, where 1.2.0 gives frontmatter.required;
    - String() of a value tagged !!binary, !!timestamp, !!set or !!omap is
      "[object Object]" (an !!omap joins its pairs), where 1.2.0 decodes the
      binary as UTF-8 and gives a local date, "[object Set]" or "[object
      Map]", so duplicates.name and duplicates.description group such skills
      differently; a !!timestamp key is named "[object Object]" too;
    - a list or mapping used as a key is named from its source as yaml
      prints it, except for the comments inside it (PyYAML keeps none), blank
      lines between its items, the non-specific tag "!" on a list or mapping
      ("!!seq" in yaml), tags written with %-escapes or a %TAG handle, which
      the port prints resolved, !!binary and !!timestamp scalars ("[object
      Object]"), a core tag on text it does not match ("!!null x", "!!bool
      yes") or on the wrong kind of node, !!omap and !!pairs items that are
      not single pairs, and !!set entries written with a null value; only
      the frontmatter.unknown_fields or metadata message changes;
    - a name or description whose lists reach back through aliases to one
      that holds them, each list held by different lists (a braid), is
      joined by String() once per path in both tools: the time grows
      exponentially with the depth, faster in the port (20 levels: 8 s
      against 1.3 s; 22 levels: 31 s against 3.7 s); repeated aliases within
      one list are joined once, and a braid in any other field costs nothing
      (--fix compares the fields it did not change pair by pair, in time
      linear in the frontmatter);
    - a few hand-made flow shapes are read differently: a ":" with no key
      before it ("[: v]", "{:}"), a sequence or mapping key over two lines
      in a flow collection ("[[a]" or "[{a: 1}" and ": b" on the next line)
      or a tag or anchor right after a quoted scalar ("{'q'!t }") is
      frontmatter.required in the port only; a "#" that ends the line right
      after a bracket, a comma or a quoted scalar ("[a]#b", "[a,#b",
      "['a'#b"), a "-" alone in a flow collection, and a flow collection
      continued on a line indented no deeper than the key that holds it (or
      closed left of the column of a nested key that holds it) are
      frontmatter.required in 1.2.0 only ("?" and ":" inside or at the
      start of a plain flow scalar, as in "[what is X?]" or
      "[:rocket:, fast]", are read as yaml reads them);
    - NUL and the other characters PyYAML refuses are carried by stand-in
      characters the frontmatter does not use; a frontmatter that leaves
      fewer than four of the about 858000 candidates unused (3.4 MB) is
      frontmatter.required ("no stand-in left") where 1.2.0 reads it;
    - the parser's own wording after "invalid YAML frontmatter: " differs;
  - when two folders cannot be read, 1.2.0 stops at whichever of its
    concurrent reads fails first, the port at the first in walk order, so
    the folder named in the exit 2 message can differ;
  - a bracket that holds a backslash ("[\\q]") matches only its class, where
    picomatch also matches the bracket's own text with JavaScript's escape
    read ("[q]"); and a "[" that picomatch never closes ("skills/[]/**",
    since "[]" opens a class) turns the rest of its pattern into raw
    regular-expression text, which matches nothing or lets "*" repeat the
    character before it, where the port reads the rest as glob text;
  - brace expansion follows its own grammar: braces inside "[...]" or after
    "$" are expanded, and checked against the range limit, where 1.2.0 keeps
    them as text; "+1", " 1", "0x.." and mixed letter and digit ranges stay
    text where 1.2.0 expands them; an escaped comma still splits; an escaped
    "}" in an option that is not the last ("{e\\},a}") ends the braces; a
    comma inside a bracket inside braces ("{a,[b,c]}") splits, where braces
    keeps the bracket whole; options whose first starts with ".." ("{..a,b}",
    "{..,a}") are expanded, where braces keeps them as text and picomatch
    then reads "{..,a}" as a character range from "," to "a" that drops part
    of the segment ("skills/{..,a}/**" excludes "skills/?" and "skills/["
    in 1.2.0); a range with a
    trailing ".." ("{a..b..}") stays text, where braces expands it; and in
    the allowlist minimatch also expands braces inside brackets and stops at
    100000 results, which the port does not;
  - a "!" left at the start of an exclude ("!x" in exclude, "!!x" in
    include) is a literal character, where fast-glob drops one "!" and reads
    a second as negation; "(x)" with no "|" is literal text, where picomatch
    reads it as a group; a "$" before more text or a ")" before "?", "*"
    or "+" is literal text, where picomatch passes it into its regex (an end
    of text, a quantifier); and "?" or a bracket matches one code point,
    where JavaScript matches one UTF-16 code unit (half of an emoji);
  - diagnostics are ordered as localeCompare orders them only for printable
    ASCII and precomposed Latin letters; a tab, line break or other
    whitespace control in a folder name sorts first in 1.2.0, other control
    characters are ignored by its collation, and the port sorts them all
    after the letters; other characters (emoji, fullwidth letters, "\u00df",
    "\u00e6", symbols) sort after them by code point;
  - an include and an exclude that both start with "//", the exclude's
    last segment before "/**" ending in "*" ("//<abs>/skills/a*/**",
    "//<abs>/skills/*/**"), skip the folders the exclude names, where 1.2.0
    checks them (an exclude such as "a?/**" or "*b/**" skips them in
    both): fast-glob's walk prunes a folder only when picomatch's regex
    matches it without an entry below, and its file check compares
    path.resolve's single-slash path;
  - on POSIX a folder whose name holds a backslash is checked under its own
    name, where fast-glob turns the backslash into "/": 1.2.0 reads
    "skills/\\a/SKILL.md" as "skills/a/SKILL.md", so it checks that file
    instead, or exits 2 with ENOENT when there is none;
  - a current folder whose name is not valid UTF-8 is used as it is, where
    Node's process.cwd() holds U+FFFD for the bad bytes, so 1.2.0 finds no
    skills from there.
Like 1.2.0, the parity profile writes output.reportPath through a symlink
planted there, creates only the folders of reportPath itself (a folder it
cannot make is Node's mkdir error, as MKDirpSync words it: ENOENT for a
link there to a folder that does not exist, ELOOP for a link loop, EEXIST
for a file, exit 2), and words a report it cannot write as 1.2.0 does
(EISDIR for a folder, EACCES for a read-only folder or report file, EROFS on
a read-only mount, ELOOP for a link loop; a NUL in reportPath gets Node's
"must be a string ... without null bytes" and the path as Node shows it: the
folder alone when the NUL is in it, else the whole path once the folders are
made). It treats an argument or a config file that is not valid UTF-8 as
Node does: the bad bytes become U+FFFD, one for each maximal invalid
sequence (--skill-dir-name is refused instead, exit 2); a lone surrogate
escape in reportPath becomes U+FFFD too.
The skf profile also: walks each real folder once, its own path before any
link to it, keeps one path per real file and names the links it skipped on
stderr; reports an unreadable folder as skf.unreadable_path and goes on
(1.2.0 stops with exit 2); names on stderr a folder it skips because its name
is not valid UTF-8; refuses an output.reportPath that resolves outside the
current folder before it fixes anything, and says so plainly when the report
path is a folder, a read-only folder or a read-only file (exit 2); requires
every root and both diff targets to exist; and reads the config key
`frontmatter.extraKnownFields`, which 1.2.0 rejects.
"""

from __future__ import annotations

import argparse
import bisect
import errno
import json
import math
import ntpath
import os
import re
import stat
import sys
import time
import unicodedata
from collections import deque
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


def js_number(value: float | int) -> float | int:
    """The IEEE double JavaScript holds for a number: an integer past 2**53
    loses precision, and one past the largest double becomes Infinity."""
    if isinstance(value, int) and not isinstance(value, bool) and abs(value) > 2**53:
        try:
            return float(value)
        except OverflowError:
            return math.inf if value > 0 else -math.inf
    return value


def js_number_string(value: float | int) -> str:
    """Number.prototype.toString() for a JavaScript number (an IEEE double)."""
    if isinstance(value, bool):
        return "true" if value else "false"
    value = js_number(value)
    if isinstance(value, int):
        return str(value)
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


# V8's String::kMaxLength on 64-bit hosts: a longer string throws RangeError
# "Invalid string length", which 1.2.0's CLI prints before it exits 2.
JS_MAX_STRING_LENGTH = (1 << 29) - 24


class _Fold:
    """Fold a value made of YAML lists and mappings, children first, without
    recursion (a chain of a thousand nested aliases is fine). An alias makes
    one container appear many times, and a container met again while it is
    being folded (a cycle) gives cycle(), so a container's result can depend
    on which containers are being folded when it is reached. It can only
    depend on those that both reach it and are reached from it: the
    containers of its strongly connected component. A result computed while
    none of them was being folded is the same wherever that holds again, so
    it is kept for the whole fold; any other result is kept while the
    container holding it is folded, for its other appearances there. Shared
    shapes and cycles private to one container are folded once; a cycle that
    runs through many holders, such as lists that each reach back to the
    outermost one, is folded once per path, as String() folds it in
    JavaScript: its time grows exponentially with its depth, in both tools.
    A subclass says which values are containers and how results combine."""

    def __init__(self) -> None:
        self.memo: dict[int, Any] = {}

    def is_container(self, value: Any) -> bool:
        raise NotImplementedError

    def children(self, value: Any) -> list[tuple[str, Any]]:
        raise NotImplementedError

    def leaf(self, value: Any) -> Any:
        raise NotImplementedError

    def cycle(self) -> Any:
        """The result for a container met again while it is being folded."""
        raise NotImplementedError

    def start(self, value: Any) -> Any:
        raise NotImplementedError

    def add(self, acc: Any, label: str, result: Any) -> Any:
        raise NotImplementedError

    def finish(self, acc: Any, value: Any) -> Any:
        raise NotImplementedError

    def _components(self, root: Any) -> tuple[dict[int, list], dict[int, int]]:
        """The children of every container under root, and the strongly
        connected component each belongs to (Tarjan's algorithm, iterative)."""
        kids: dict[int, list] = {}
        order: dict[int, int] = {}
        low: dict[int, int] = {}
        component: dict[int, int] = {}
        stack: list[int] = []
        on_stack: set[int] = set()

        def open_(value: Any) -> list:
            key = id(value)
            order[key] = low[key] = len(order)
            stack.append(key)
            on_stack.add(key)
            kids[key] = self.children(value)
            return [value, 0]

        frames = [open_(root)]
        while frames:
            frame = frames[-1]
            value, index = frame
            key = id(value)
            children = kids[key]
            while index < len(children):
                child = children[index][1]
                index += 1
                if not self.is_container(child):
                    continue
                if id(child) not in order:
                    frame[1] = index
                    frames.append(open_(child))
                    break
                if id(child) in on_stack:
                    low[key] = min(low[key], order[id(child)])
            else:
                frames.pop()
                if frames:
                    parent = id(frames[-1][0])
                    low[parent] = min(low[parent], low[key])
                if low[key] == order[key]:
                    while True:
                        member = stack.pop()
                        on_stack.discard(member)
                        component[member] = key  # named after its root
                        if member == key:
                            break
        return kids, component

    def run(self, root: Any) -> Any:
        if not self.is_container(root):
            return self.leaf(root)
        kids, component = self._components(root)
        active: set[int] = set()  # ids of the containers being folded
        busy: dict[int, int] = {}  # component -> how many of its containers are being folded
        # A frame: [value, children, next child, accumulator, folded with none of its component
        #           being folded, results of children that depend on the containers around them]
        frames: list[list] = []

        def visit(value: Any, parent: list | None) -> tuple[Any] | None:
            if not self.is_container(value):
                return (self.leaf(value),)
            key = id(value)
            if key in active:
                return (self.cycle(),)
            group = component[key]
            fresh = not busy.get(group)
            if fresh and key in self.memo:
                return (self.memo[key],)
            if parent is not None and key in parent[5]:
                return (parent[5][key],)
            active.add(key)
            busy[group] = busy.get(group, 0) + 1
            frames.append([value, kids[key], 0, self.start(value), fresh, {}])
            return None

        visit(root, None)
        while frames:
            frame = frames[-1]
            value, children, index, acc, fresh, _ = frame
            if index < len(children):
                label, child = children[index]
                frame[2] = index + 1
                result = visit(child, frame)
                if result is not None:
                    frame[3] = self.add(acc, label, result[0])
                continue
            frames.pop()
            key = id(value)
            active.discard(key)
            busy[component[key]] -= 1
            result = self.finish(acc, value)
            if not frames:
                return result
            parent = frames[-1]
            if fresh:
                self.memo[key] = result
            else:
                parent[5][key] = result
            parent[3] = self.add(parent[3], parent[1][parent[2] - 1][0], result)
        raise AssertionError("unreachable")


class _StringParts:
    """A string being built from parts, with its length in UTF-16 code units
    checked against V8's limit as each part is added."""

    __slots__ = ("parts", "length")

    def __init__(self, length: int = 0) -> None:
        self.parts: list[str] = []
        self.length = length

    def add(self, text: str, length: int) -> None:
        self.parts.append(text)
        self.length += length
        if self.length > JS_MAX_STRING_LENGTH:
            raise CliError("Invalid string length")


class _JsJoin(_Fold):
    """String(list), as Array.prototype.join builds it: items joined with ",",
    null as "", a list already being joined as "" (a recursive alias), and a
    text past V8's string length limit is an error ("Invalid string length")
    raised before it is built."""

    def is_container(self, value: Any) -> bool:
        return isinstance(value, list)

    def children(self, value: Any) -> list[tuple[str, Any]]:
        return [("", item) for item in value]

    def leaf(self, value: Any) -> tuple[str, int]:
        text = "" if value is None else js_string(value)
        return text, js_len(text)

    def cycle(self) -> tuple[str, int]:
        return "", 0

    def start(self, value: Any) -> _StringParts:
        return _StringParts(max(len(value) - 1, 0))

    def add(self, acc: _StringParts, label: str, result: tuple[str, int]) -> _StringParts:
        acc.add(result[0], result[1])
        return acc

    def finish(self, acc: _StringParts, value: Any) -> tuple[str, int]:
        return ",".join(acc.parts), acc.length


_JS_STRING_CACHE: dict[int, tuple[list, str]] = {}


def js_string(value: Any) -> str:
    """String(value) for a value YAML.parse produced. Like Array.prototype.join,
    a list that contains itself (a recursive alias) joins as "". A list whose
    text would pass V8's string length limit raises CliError("Invalid string
    length") at once, as 1.2.0 stops with that message (exit 2). A list's text
    is kept (with the list, so its id stays unique), so the rules and the
    duplicates check that both need it expand it once."""
    if value is None:
        return "null"
    if isinstance(value, str):
        return value
    if isinstance(value, (bool, int, float)):
        return js_number_string(value)
    if isinstance(value, list):
        cached = _JS_STRING_CACHE.get(id(value))
        if cached is not None and cached[0] is value:
            return cached[1]
        text = _JsJoin().run(value)[0]
        _JS_STRING_CACHE[id(value)] = (value, text)
        return text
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

    Like the yaml package: control characters, DEL, C1 controls and
    U+FFFE/U+FFFF are accepted (PyYAML's YAML 1.1 reader rejects them); an
    anchor may be defined again; and alias expansion is capped as yaml's
    maxAliasCount (100) caps it, so a small file cannot expand into an
    exponential structure ("Excessive alias count indicates a resource
    exhaustion attack").
    """

    def check_printable(self, data: str) -> None:
        return None

    def compose_document(self):
        # Anchored nodes as they open and aliases as they are read, in
        # document order: the order the yaml package converts the document
        # in, which is when it counts aliases.
        self._events: list = []
        # id(collection node) -> its items: ("node", node, None) or ("alias", the node it names, its name)
        self._children: dict[int, list[tuple[str, Any, str | None]]] = {}
        self._alias_keys: dict[tuple[int, int], str] = {}  # (id(mapping), pair index) -> alias name of the key
        self._anchor_of: dict[int, str] = {}  # id(node) -> its anchor
        self._tag_of: dict[int, str] = {}  # id(node) -> its explicit tag
        self._no_value: set[int] = set()  # ids of the empty values of keys written with no value
        node = super().compose_document()
        if node is not None:
            self._check_unique_keys(node)
        self._count_aliases()
        return node

    def compose_node(self, parent, index):
        items = self._children.setdefault(id(parent), []) if parent is not None else None
        event = self.peek_event()
        if isinstance(event, yaml.AliasEvent):
            node = super().compose_node(parent, index)  # the node the alias names (or an error)
            self._events.append(("alias", node))
            if items is not None:
                if isinstance(parent, yaml.MappingNode) and index is None:
                    self._alias_keys[(id(parent), len(parent.value))] = event.anchor
                items.append(("alias", node, event.anchor))
            return node
        name = getattr(event, "anchor", None)
        slot = None
        if name is not None:
            self.anchors.pop(name, None)  # YAML lets an anchor be defined again; the last one wins
            slot = len(self._events)
            self._events.append(None)
        node = super().compose_node(parent, index)
        if slot is not None:
            self._events[slot] = ("node", node)
            self._anchor_of[id(node)] = name
        if getattr(event, "tag", None) is not None:
            self._tag_of[id(node)] = event.tag
        if getattr(event, "no_value", False):
            self._no_value.add(id(node))
        if items is not None:
            items.append(("node", node, None))
        return node

    def compose_scalar_node(self, anchor):
        # The non-specific tag "!" makes a scalar a string, as in the yaml
        # package; PyYAML resolves it by its text (`! 123` a number). The
        # tag itself stays recorded for naming keys.
        explicit = self.peek_event().tag == "!"
        node = super().compose_scalar_node(anchor)
        if explicit:
            node.tag = "tag:yaml.org,2002:str"
        return node

    # A key written with no value (`? a`, or `a` alone in a flow mapping) gets
    # an empty value, as from `a:`; yaml keeps no value for it, which changes
    # how a mapping holding it is printed as a key name.
    def parse_block_mapping_value(self):
        return self._mark_no_value(super().parse_block_mapping_value, yaml.tokens.ValueToken)

    def parse_flow_mapping_value(self):
        return self._mark_no_value(super().parse_flow_mapping_value, yaml.tokens.ValueToken)

    def parse_flow_sequence_entry_mapping_value(self):
        return self._mark_no_value(super().parse_flow_sequence_entry_mapping_value, yaml.tokens.ValueToken)

    def parse_flow_mapping_empty_value(self):
        return self._mark_no_value(super().parse_flow_mapping_empty_value, None)

    def _mark_no_value(self, parse, value_token):
        no_value = value_token is None or not self.check_token(value_token)
        event = parse()
        if no_value:
            event.no_value = True
        return event

    def _check_unique_keys(self, root: yaml.Node) -> None:
        """yaml's uniqueKeys check, a parse error the yaml package raises
        before it converts anything: two keys of one mapping are the same
        when both are scalars with equal values. A key written as an alias is
        never a duplicate (yaml compares key nodes, and an alias is not a
        scalar). Mappings are checked in document order."""
        seen: set[int] = set()
        stack: list[tuple[str, Any]] = [("visit", root)]
        while stack:
            step, item = stack.pop()
            if step == "check":
                mapping, index, identities = item
                key_node = mapping.value[index][0]
                if (id(mapping), index) in self._alias_keys or not isinstance(key_node, yaml.ScalarNode):
                    continue
                identity = _key_identity(self.construct_object(key_node, deep=True))
                if identity is None:
                    continue
                if identity in identities:
                    raise yaml.constructor.ConstructorError(
                        None, None, "Map keys must be unique", key_node.start_mark
                    )
                identities.add(identity)
                continue
            if id(item) in seen:
                continue
            seen.add(id(item))
            if isinstance(item, yaml.SequenceNode):
                stack.extend(("visit", child) for child in reversed(item.value))
            elif isinstance(item, yaml.MappingNode):
                identities: set = set()
                for index in range(len(item.value) - 1, -1, -1):
                    key_node, value_node = item.value[index]
                    stack.append(("visit", value_node))
                    stack.append(("check", (item, index, identities)))
                    stack.append(("visit", key_node))

    def _count_aliases(self) -> None:
        """yaml's maxAliasCount check, replayed in document order. Each
        anchored node counts its aliases (from 1, for itself); while its
        weight is 0 an alias weighs the whole node with the counts so far, as
        getAliasCount does when the yaml package converts the alias, and
        count times weight may not pass 100."""
        data: dict[int, list[int]] = {}  # id(anchored node) -> [count, alias count]
        fixed: dict[int, int] = {}  # weights of nodes that hold no alias
        for kind, node in self._events:
            if kind == "node":
                data[id(node)] = [1, 0]
                continue
            entry = data[id(node)]
            entry[0] += 1
            if entry[1] == 0:
                entry[1] = self._alias_weight(node, data, fixed)
            if entry[0] * entry[1] > MAX_ALIAS_COUNT:  # yaml's message, which has no position
                raise yaml.YAMLError("Excessive alias count indicates a resource exhaustion attack")

    def _alias_weight(self, node: yaml.Node, data: dict[int, list[int]], fixed: dict[int, int]) -> int:
        """yaml's getAliasCount: 1 for a scalar; for a collection the largest
        weight of its items, an alias weighing its anchor's count times its
        anchor's weight at this moment (0 for an anchor not yet reached)."""
        if isinstance(node, yaml.ScalarNode):
            return 1
        if id(node) in fixed:
            return fixed[id(node)]
        best, has_alias = 0, False
        for kind, item, _ in self._children.get(id(node), ()):
            if kind == "alias":
                has_alias = True
                entry = data.get(id(item))
                weight = entry[0] * entry[1] if entry else 0
            else:
                weight = self._alias_weight(item, data, fixed)
                if not isinstance(item, yaml.ScalarNode) and id(item) not in fixed:
                    has_alias = True
            best = max(best, weight)
        if not has_alias:
            fixed[id(node)] = best
        return best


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


_YAML_SPACE = "\0 \t\r\n\x85  "
_YAML_FLOW_INDICATORS = ",[]{}"


def _scan_plain(self):
    """PyYAML's scan_plain, except that in a flow collection a plain scalar
    ends only at , [ ] { } and at a ':' before a space or one of those, as in
    the yaml package: PyYAML also ends it at '?', so `[what is X?]` or
    `{url: https://x.io/?q=1}` failed to parse."""
    chunks = []
    start_mark = self.get_mark()
    end_mark = start_mark
    indent = self.indent + 1
    spaces = []
    while True:
        length = 0
        if self.peek() == "#":
            break
        while True:
            ch = self.peek(length)
            if (
                ch in _YAML_SPACE
                or (ch == ":" and self.peek(length + 1)
                    in _YAML_SPACE + (_YAML_FLOW_INDICATORS if self.flow_level else ""))
                or (self.flow_level and ch in _YAML_FLOW_INDICATORS)
            ):
                break
            length += 1
        if length == 0:
            break
        self.allow_simple_key = False
        chunks.extend(spaces)
        chunks.append(self.prefix(length))
        self.forward(length)
        end_mark = self.get_mark()
        spaces = self.scan_plain_spaces(indent, start_mark)
        if not spaces or self.peek() == "#" or (not self.flow_level and self.column < indent):
            break
    if not chunks:  # check_plain let in a character this scan stops at: an empty token would repeat forever
        raise yaml.scanner.ScannerError("while scanning a plain scalar", start_mark,
                                        "found unexpected character %r" % self.peek(), self.get_mark())
    return yaml.tokens.ScalarToken("".join(chunks), True, start_mark, end_mark)


def _check_key(self) -> bool:
    """'?' starts an explicit key before a space, a line break or the end, and
    in a flow collection also before , [ ] { }, as in the yaml package
    (PyYAML takes any '?' in a flow collection for one)."""
    return self.peek(1) in _YAML_SPACE + (_YAML_FLOW_INDICATORS if self.flow_level else "")


def _check_value(self) -> bool:
    """':' is a value indicator before a space, a line break or the end, and
    in a flow collection also before , [ ] { } or right after a quoted
    scalar or a closed collection (a JSON-like key, `{"a":b}`), as in the
    yaml package; any other ':' in a flow collection starts a plain scalar
    (`[:rocket:, fast]`), where PyYAML takes every ':' there for one."""
    if not self.flow_level:
        return self.peek(1) in _YAML_SPACE
    return self._flow_key or self.peek(1) in _YAML_SPACE + _YAML_FLOW_INDICATORS


def _check_plain(self) -> bool:
    """PyYAML's check_plain, except that a '?' or ':' that is not an
    indicator starts a plain scalar in a flow collection too (`[?a]` is the
    text "?a", `[:a]` the text ":a")."""
    ch = self.peek()
    if ch not in _YAML_SPACE + "-?:,[]{}#&*!|>'\"%@`":
        return True
    following = self.peek(1)
    if following in _YAML_SPACE:
        return False
    if ch == "-" or (not self.flow_level and ch in "?:"):
        return True
    return bool(self.flow_level) and ch in "?:" and following not in _YAML_FLOW_INDICATORS


def _tracking_flow_key(fetch: Any, flow_key: bool) -> Any:
    """A fetch method that records whether the token it reads can be a
    JSON-like key: the yaml lexer's flowKey."""
    def tracked(self, *args, **kwargs):
        fetch(self, *args, **kwargs)
        self._flow_key = flow_key
    return tracked


Yaml12CoreLoader._flow_key = False
for _name, _flow_key in (("fetch_flow_collection_start", False), ("fetch_flow_collection_end", True),
                         ("fetch_flow_entry", False), ("fetch_key", False), ("fetch_value", False),
                         ("fetch_block_entry", False), ("fetch_flow_scalar", True), ("fetch_plain", False)):
    setattr(Yaml12CoreLoader, _name, _tracking_flow_key(getattr(yaml.scanner.Scanner, _name), _flow_key))
Yaml12CoreLoader.scan_to_next_token = _scan_to_next_token  # type: ignore[assignment]
Yaml12CoreLoader.scan_plain_spaces = _scan_plain_spaces  # type: ignore[assignment]
Yaml12CoreLoader.scan_plain = _scan_plain  # type: ignore[assignment]
Yaml12CoreLoader.check_key = _check_key  # type: ignore[assignment]
Yaml12CoreLoader.check_value = _check_value  # type: ignore[assignment]
Yaml12CoreLoader.check_plain = _check_plain  # type: ignore[assignment]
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


MAX_ALIAS_COUNT = 100  # the yaml package's default maxAliasCount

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
    try:
        return int(text, 10)
    except ValueError:  # past Python's int digit limit: Number() gives Infinity
        return float(text)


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
    """An unknown tag keeps the plain value of its node, as the yaml package
    does. A list or mapping is made empty first and filled later, as PyYAML
    makes an untagged one, so it can hold an alias to itself."""
    if isinstance(node, yaml.ScalarNode):
        yield loader.construct_scalar(node)
    elif isinstance(node, yaml.SequenceNode):
        items: list = []
        yield items
        items.extend(loader.construct_sequence(node))
    else:
        data: dict = {}
        yield data
        data.update(_construct_mapping(loader, node))


def _construct_pairs(loader: Yaml12CoreLoader, node: yaml.Node):
    """!!omap and !!pairs keep their list of single-pair mappings, filled
    after it is made, so it can hold an alias to itself."""
    items: list = []
    yield items
    items.extend(loader.construct_sequence(node))


def _key_identity(key: Any) -> tuple | None:
    """What makes two keys equal for yaml's uniqueKeys check (JavaScript ===)."""
    if key is None:
        return ("null",)
    if isinstance(key, bool):
        return ("bool", key)
    if isinstance(key, (int, float)):
        if isinstance(key, float) and math.isnan(key):
            return None
        return ("number", js_number(key))  # JavaScript ===: 2**53 + 1 equals 2**53
    if isinstance(key, str):
        return ("string", key)
    return None  # a collection key is never equal to another node


def _js_json_quote(text: str) -> str:
    """JSON.stringify of a string: lone surrogates escaped as \\udXXX."""
    return _SURROGATE_RE.sub(
        lambda m: f"\\u{ord(m.group()):04x}", json.dumps(join_surrogate_pairs(text), ensure_ascii=False)
    )


def _trampoline(gen: Any) -> Any:
    """Run a generator that yields the generators it calls and gets their
    results back: a call chain as deep as the data, without recursion."""
    stack = [gen]
    value = None
    while True:
        try:
            child = stack[-1].send(value)
        except StopIteration as stop:
            stack.pop()
            if not stack:
                return stop.value
            value = stop.value
            continue
        stack.append(child)
        value = None


# yaml 2.9.1's stringifier, as stringifyKey runs it on a key that is a list or
# a mapping (src/stringify/*.ts): flow style, 80 columns, 2-space indent.
_KEY_LINE_WIDTH = 80
_KEY_MIN_CONTENT_WIDTH = 20
_KEY_INDENT_STEP = "  "
_KEY_DQ_MIN_MULTILINE = 40
_KEY_STYLES = {None: "PLAIN", "'": "QUOTE_SINGLE", '"': "QUOTE_DOUBLE", "|": "BLOCK_LITERAL", ">": "BLOCK_FOLDED"}
_KEY_FORCE_DOUBLE = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\ud800-\udfff]")
_KEY_DOC_MARKER = re.compile("(?:\\A|(?<=[\n\r  ]))(?:%|---|\\.\\.\\.)")
_KEY_FLOW_INDICATOR = re.compile(r"[\[\]{},]")
_KEY_PLAIN_REFUSED = re.compile(
    r"\A[\n\t ,\[\]{}#&*!|>'\"%@`]|\A[?-]\Z|\A[?-][ \t]|[\n:][ \t]|[ \t]\n|[\n\t ]#|[\n\t :]\Z"
)
_KEY_NULL_SOURCE = re.compile(r"(?:~|[Nn]ull|NULL)?")
# The core schema's tests other than str's: a plain string they match would
# read back as another type, so yaml quotes it (stringifyString's actualString).
_KEY_OTHER_TYPES = re.compile(
    r"(?:~|[Nn]ull|NULL)?|[Tt]rue|TRUE|[Ff]alse|FALSE|0o[0-7]+|[-+]?[0-9]+|0x[0-9a-fA-F]+"
    r"|[-+]?\.(?:inf|Inf|INF)|\.nan|\.NaN|\.NAN"
    r"|[-+]?(?:\.[0-9]+|[0-9]+(?:\.[0-9]*)?)[eE][-+]?[0-9]+|[-+]?(?:\.[0-9]+|[0-9]+\.[0-9]*)"
)
_KEY_BOOL_SOURCE = re.compile(r"(?:[Tt]rue|TRUE|[Ff]alse|FALSE)")
_KEY_OCT = re.compile(r"0o[0-7]+")
_KEY_HEX = re.compile(r"0x[0-9a-fA-F]+")
_KEY_EXP = re.compile(r"[-+]?(?:\.[0-9]+|[0-9]+(?:\.[0-9]*)?)[eE][-+]?[0-9]+")
_KEY_DOUBLE_ESCAPES = {"0000": "\\0", "0007": "\\a", "000b": "\\v", "001b": "\\e",
                       "0085": "\\N", "00a0": "\\_", "2028": "\\L", "2029": "\\P"}
_KEY_TAG_ESCAPES = {"!": "%21", ",": "%2C", "[": "%5B", "]": "%5D", "{": "%7B", "}": "%7D"}


def _utf16_units(text: str) -> str:
    """The text with each astral character split into its surrogate pair, so
    indexes count UTF-16 code units as JavaScript's do."""
    if all(ord(ch) < 0x10000 for ch in text):
        return text
    return "".join(
        ch if ord(ch) < 0x10000 else chr(0xD7C0 + (ord(ch) >> 10)) + chr(0xDC00 + (ord(ch) & 0x3FF)) for ch in text
    )


def _fold_flow_lines(text: str, indent: str, quoted: bool, indent_at_start: int | None) -> str:
    """yaml's foldFlowLines in its flow and quoted modes."""
    t = _utf16_units(text)
    n = len(t)
    min_content = _KEY_MIN_CONTENT_WIDTH
    end_step = max(1 + min_content, 1 + _KEY_LINE_WIDTH - len(indent))
    if n <= end_step:
        return text
    folds: list[int] = []
    escaped: set[int] = set()
    end = _KEY_LINE_WIDTH - len(indent)
    if indent_at_start is not None:
        if indent_at_start > _KEY_LINE_WIDTH - max(2, min_content):
            folds.append(0)
        else:
            end = _KEY_LINE_WIDTH - indent_at_start
    split = None
    prev = None
    i = -1
    esc_start = esc_end = -1
    while True:
        i += 1
        if i >= n:
            break
        ch = t[i]
        if quoted and ch == "\\":
            esc_start = i
            following = t[i + 1] if i + 1 < n else None
            i += {"x": 3, "u": 5, "U": 9}.get(following, 1)
            esc_end = i
        if ch == "\n":
            end = i + len(indent) + end_step
            split = None
        else:
            if ch == " " and prev and prev not in " \n\t":
                following = t[i + 1] if i + 1 < n else None
                if following and following not in " \n\t":
                    split = i
            if i >= end:
                if split:
                    folds.append(split)
                    end = split + end_step
                    split = None
                elif quoted:
                    while prev in (" ", "\t"):
                        prev = ch
                        i += 1
                        ch = t[i] if 0 <= i < n else None
                    j = i - 2 if i > esc_end + 1 else esc_start - 1
                    if j in escaped:
                        return text
                    folds.append(j)
                    escaped.add(j)
                    end = j + end_step
                    split = None
        prev = ch
    if not folds:
        return text
    res = t[: folds[0]]
    for k, fold in enumerate(folds):
        stop = (folds[k + 1] if k + 1 < len(folds) else 0) or n
        if fold == 0:
            res = f"\n{indent}{t[:stop]}"
        else:
            if quoted and fold in escaped:  # text[fold] past either end is undefined in JavaScript
                res += f"{t[fold] if 0 <= fold < n else 'undefined'}\\"
            res += f"\n{indent}{t[fold + 1:stop]}"
    return join_surrogate_pairs(res)


def _key_double_quoted(value: str, ctx: dict) -> str:
    text = _js_json_quote(value)
    implicit = ctx["implicitKey"]
    indent = ctx["indent"] or ("  " if _KEY_DOC_MARKER.search(value) else "")
    out: list[str] = []
    start = 0
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == " " and text[i + 1:i + 2] == "\\" and text[i + 2:i + 3] == "n":
            out.append(text[start:i] + "\\ ")  # a space before a line break is escaped so folding keeps it
            i += 1
            start = i
            ch = "\\"
        if ch == "\\":
            following = text[i + 1:i + 2]
            if following == "u":
                out.append(text[start:i])
                code = text[i + 2:i + 6]
                if code in _KEY_DOUBLE_ESCAPES:
                    out.append(_KEY_DOUBLE_ESCAPES[code])
                elif code[:2] == "00":
                    out.append("\\x" + code[2:])
                else:
                    out.append(text[i:i + 6])
                i += 5
                start = i + 1
            elif following == "n":
                if implicit or text[i + 2:i + 3] == '"' or js_len(text) < _KEY_DQ_MIN_MULTILINE:
                    i += 1
                else:  # folding eats the first line break
                    out.append(text[start:i] + "\n\n")
                    while text[i + 2:i + 3] == "\\" and text[i + 3:i + 4] == "n" and text[i + 4:i + 5] != '"':
                        out.append("\n")
                        i += 2
                    out.append(indent)
                    if text[i + 2:i + 3] == " ":
                        out.append("\\")
                    i += 1
                    start = i + 1
            else:
                i += 1
        i += 1
    result = "".join(out) + text[start:] if start else text
    return result if implicit else _fold_flow_lines(result, indent, True, ctx["indentAtStart"])


def _key_single_quoted(value: str, ctx: dict) -> str:
    if (ctx["implicitKey"] and "\n" in value) or re.search(r"[ \t]\n|\n[ \t]", value):
        return _key_double_quoted(value, ctx)
    indent = ctx["indent"] or ("  " if _KEY_DOC_MARKER.search(value) else "")
    text = "'" + re.sub(r"\n+", lambda m: f"{m.group()}\n{indent}", value.replace("'", "''")) + "'"
    return text if ctx["implicitKey"] else _fold_flow_lines(text, indent, False, ctx["indentAtStart"])


def _key_quoted(value: str, ctx: dict) -> str:
    if "'" in value and '"' not in value:
        return _key_double_quoted(value, ctx)
    if '"' in value and "'" not in value:
        return _key_single_quoted(value, ctx)
    return _key_double_quoted(value, ctx)


def _key_plain(value: str, ctx: dict) -> str:
    implicit, indent = ctx["implicitKey"], ctx["indent"]
    if (implicit and "\n" in value) or _KEY_FLOW_INDICATOR.search(value) or _KEY_PLAIN_REFUSED.search(value):
        return _key_quoted(value, ctx)  # in flow, a plain scalar that would not read back is quoted
    if _KEY_DOC_MARKER.search(value) and implicit and indent == _KEY_INDENT_STEP:
        return _key_quoted(value, ctx)
    text = re.sub(r"\n+", lambda m: f"{m.group()}\n{indent}", value)
    if _KEY_OTHER_TYPES.fullmatch(text):
        return _key_quoted(value, ctx)
    return text if implicit else _fold_flow_lines(text, indent, False, ctx["indentAtStart"])


def _key_string(value: str, style: str | None, ctx: dict) -> str:
    kind = _KEY_STYLES.get(style, "PLAIN")
    if kind != "QUOTE_DOUBLE" and _KEY_FORCE_DOUBLE.search(value):
        kind = "QUOTE_DOUBLE"
    if kind in ("BLOCK_LITERAL", "BLOCK_FOLDED"):
        return _key_quoted(value, ctx)  # block scalars are not valid in flow
    if kind == "QUOTE_DOUBLE":
        return _key_double_quoted(value, ctx)
    if kind == "QUOTE_SINGLE":
        return _key_single_quoted(value, ctx)
    return _key_plain(value, ctx)


def _js_to_exponential(value: float) -> str:
    """Number.prototype.toExponential() with no argument: the shortest digits."""
    if value == 0:
        return "0e+0"
    sign = "-" if value < 0 else ""
    _, digit_tuple, exponent = Decimal(repr(abs(value))).as_tuple()
    digits = "".join(map(str, digit_tuple)).lstrip("0")
    while len(digits) > 1 and digits.endswith("0"):
        digits, exponent = digits[:-1], exponent + 1
    e = len(digits) + exponent - 1
    return sign + digits[0] + ("." + digits[1:] if len(digits) > 1 else "") + "e" + ("+" if e >= 0 else "-") + str(abs(e))


def _key_number(source: str, value: int | float, tag: str) -> str:
    """yaml's int and float stringifiers: hex and octal kept, an exponent
    written as toExponential() writes it, and a float's trailing zeros kept."""
    number = js_number(value)
    if isinstance(number, int):
        try:
            number = float(number)
        except OverflowError:
            number = math.inf if number > 0 else -math.inf
    if math.isnan(number):
        return ".nan"
    if math.isinf(number):
        return "-.inf" if number < 0 else ".inf"
    if number == 0 and source.startswith("-"):
        number = -0.0
    if tag == "tag:yaml.org,2002:int" and number >= 0 and number.is_integer():
        if _KEY_OCT.fullmatch(source):
            return "0o" + format(int(number), "o")
        if _KEY_HEX.fullmatch(source):
            return "0x" + format(int(number), "x")
    if tag == "tag:yaml.org,2002:float" and _KEY_EXP.fullmatch(source):
        return _js_to_exponential(number)
    text = "-0" if number == 0 and math.copysign(1, number) < 0 else js_number_string(number)
    dot = source.find(".")
    if tag == "tag:yaml.org,2002:float" and dot != -1 and source.endswith("0") and re.match(r"-?\d", text) and "e" not in text:
        digits = len(source) - dot - 1
        point = text.find(".")
        if point < 0:
            point = len(text)
            text += "."
        text += "0" * (digits - (len(text) - point - 1))
    return text


def _key_tag(tag: str) -> str:
    """Directives.tagString: !! for the core tags, local tags as written."""
    prefix = "tag:yaml.org,2002:"
    if tag.startswith(prefix):
        return "!!" + re.sub(r"[!,\[\]{}]", lambda m: _KEY_TAG_ESCAPES[m.group()], tag[len(prefix):])
    return tag if tag.startswith("!") else f"!<{tag}>"


_KEY_PAIRS_TAGS = ("tag:yaml.org,2002:omap", "tag:yaml.org,2002:pairs")


class _KeyName:
    """The name a JavaScript object gives a key that is a list or a mapping,
    as yaml's stringifyKey makes it: the key's nodes printed in flow style, an
    alias as *name, anchors and explicit tags kept, scalars in their source
    style, long lines folded at 80 columns. The name is bounded by the key's
    source and its nesting, whatever its aliases expand to. PyYAML keeps no
    comments, so a comment inside such a key is not printed."""

    def __init__(self, loader: "Yaml12CoreLoader") -> None:
        self.loader = loader

    def name(self, node: yaml.Node) -> str:
        ctx = {"indent": "", "inFlow": True, "implicitKey": False, "allNullValues": False, "indentAtStart": None}
        text = _trampoline(self._collection(node, ctx))
        if js_len(text) > JS_MAX_STRING_LENGTH:
            raise CliError("Invalid string length")
        return text

    def _scalar(self, node: yaml.ScalarNode, ctx: dict) -> str:
        source = self.loader.construct_scalar(node)
        value = self.loader.construct_object(node)
        if isinstance(value, bool):
            if source and _KEY_BOOL_SOURCE.fullmatch(source) and (source[0] in "tT") == value:
                return source
            return "true" if value else "false"
        if value is None:
            return source if _KEY_NULL_SOURCE.fullmatch(source) else "null"
        if isinstance(value, (int, float)):
            return _key_number(source, value, node.tag)
        if isinstance(value, str):
            return _key_string(value, node.style, ctx)
        return js_string(value)  # !!binary, !!timestamp: see the difference list

    def _stringify(self, item: tuple, ctx: dict):
        kind, node, alias = item
        if kind == "alias":
            return f"*{alias} " if ctx["implicitKey"] else f"*{alias}"
        props = []
        anchor = self.loader._anchor_of.get(id(node))
        if anchor is not None:
            props.append("&" + anchor)
        tag = self.loader._tag_of.get(id(node))
        if tag is not None:
            props.append(_key_tag(tag))
        prefix = " ".join(props)
        if prefix:
            ctx["indentAtStart"] = (ctx["indentAtStart"] or 0) + js_len(prefix) + 1
        if isinstance(node, yaml.ScalarNode):
            text = self._scalar(node, ctx)
        else:
            text = yield self._collection(node, ctx)
        if not prefix:
            return text
        if isinstance(node, yaml.ScalarNode) or text.startswith(("{", "[")):
            return f"{prefix} {text}"
        return f"{prefix}\n{ctx['indent']}{text}"

    def _collection(self, node: yaml.Node, ctx: dict):
        items = self.loader._children.get(id(node), [])
        if isinstance(node, yaml.SequenceNode):
            start, end = "[", "]"
            item_indent = (ctx["indent"] or "") + "  "
            entries = [("item", item) for item in items]
            if node.tag in _KEY_PAIRS_TAGS:  # yaml holds these items as pairs, not single-pair maps
                for k, (kind, item, _) in enumerate(items):
                    kids = self.loader._children.get(id(item), []) if kind == "node" else []
                    if isinstance(item, yaml.MappingNode) and len(kids) == 2:
                        entries[k] = ("pair", (kids[0], kids[1]))
        else:
            start, end = "{", "}"
            pairs = [(items[k], items[k + 1]) for k in range(0, len(items), 2)]
            if not ctx["allNullValues"] and all(self._no_value(value) for _, value in pairs):
                ctx = dict(ctx, allNullValues=True)
            item_indent = ctx["indent"] or ""
            entries = [("pair", pair) for pair in pairs]
        indent = ctx["indent"]
        item_ctx = dict(ctx, indent=item_indent + _KEY_INDENT_STEP, inFlow=True)
        new_line = False
        lines: list[str] = []
        for k, (kind, entry) in enumerate(entries):
            text = yield (self._pair(entry, item_ctx) if kind == "pair" else self._stringify(entry, item_ctx))
            new_line = new_line or "\n" in text
            if k < len(entries) - 1:
                text += ","
            lines.append(text)
        if not lines:
            return start + end
        if not new_line:
            new_line = sum(js_len(line) + 2 for line in lines) + 2 > _KEY_LINE_WIDTH
        if not new_line:
            return f"{start} {' '.join(lines)} {end}"
        parts = [start]
        parts.extend(f"\n{_KEY_INDENT_STEP}{indent}{line}" if line else "\n" for line in lines)
        parts.append(f"\n{indent}{end}")
        return "".join(parts)

    def _no_value(self, item: tuple) -> bool:
        return item[0] != "alias" and id(item[1]) in self.loader._no_value

    def _pair(self, pair: tuple, ctx: dict):
        key, value = pair
        all_null, indent = ctx["allNullValues"], ctx["indent"]
        explicit = key[0] == "alias" or not isinstance(key[1], yaml.ScalarNode) or key[1].style in ("|", ">")
        ctx = dict(ctx, allNullValues=False, implicitKey=not explicit and not all_null,
                   indent=indent + _KEY_INDENT_STEP)
        text = yield self._stringify(key, ctx)
        if all_null or self._no_value(value):
            return "?" if text == "" else (f"? {text}" if explicit else text)
        text = f"? {text}\n{indent}:" if explicit else f"{text}:"
        ctx["implicitKey"] = False
        value_node = None if value[0] == "alias" else value[1]
        if not explicit and isinstance(value_node, yaml.ScalarNode):
            ctx["indentAtStart"] = js_len(text) + 1
        value_text = yield self._stringify(value, ctx)
        space = " "
        if not explicit and value_node is not None and not isinstance(value_node, yaml.ScalarNode):
            line_end = value_text.find("\n")
            if line_end != -1:
                props_line = False
                if value_text[:1] in ("&", "!"):
                    gap = value_text.find(" ")
                    if value_text[:1] == "&" and gap != -1 and gap < line_end and value_text[gap + 1:gap + 2] == "!":
                        gap = value_text.find(" ", gap + 1)
                    props_line = gap == -1 or line_end < gap
                if not props_line:
                    space = "\n" + ctx["indent"]
        elif value_text == "" or value_text.startswith("\n"):
            space = ""
        return text + space + value_text


def _key_property_name(loader: Yaml12CoreLoader, mapping: yaml.MappingNode, index: int) -> str:
    """The property name a JavaScript object gets for a mapping's key, as
    yaml's stringifyKey gives it: a scalar's String() ("" for null), an alias
    of a list or mapping as *name, and a list or mapping printed from its
    nodes. A collection key is never built as a value, so its aliases are not
    expanded and a key holding a cycle is named like any other."""
    key_node = mapping.value[index][0]
    alias = loader._alias_keys.get((id(mapping), index))
    if isinstance(key_node, yaml.ScalarNode):
        value = loader.construct_object(key_node, deep=True)
        if isinstance(value, (dict, list)):
            if alias is not None:
                return f"*{alias}"
            if key_node.tag == "tag:yaml.org,2002:binary":  # a Buffer: its bytes read as UTF-8
                return bytes(value.values()).decode("utf-8", "replace")
            return js_string(value)
        if value is None:
            return ""
        return value if isinstance(value, str) else js_number_string(value)
    if alias is not None:
        return f"*{alias}"
    return _KeyName(loader).name(key_node)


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
    pairs: list[tuple[str, Any]] = []
    for index, (_, value_node) in enumerate(node.value):  # keys were found unique when the document was composed
        pairs.append((_key_property_name(loader, node, index), loader.construct_object(value_node, deep=deep)))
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
    Yaml12CoreLoader.add_constructor(_tag, _construct_pairs)
Yaml12CoreLoader.add_constructor(None, _construct_unknown)
Yaml12CoreLoader.construct_mapping = _construct_mapping  # type: ignore[assignment]


# YAML 1.2 dropped NEL, LS and PS from the line breaks; PyYAML (YAML 1.1)
# still breaks lines on them, and it reads NUL as the end of its input. Each is
# swapped for a stand-in (a noncharacter or private-use character the text does
# not hold) while parsing and swapped back in every scalar.
_SWAPPED = "\x00\x85\u2028\u2029"
# Noncharacters first, then private-use and unassigned planes: over 800000
# code points; only a frontmatter of about 3.4 MB built to hold every one of
# them leaves none free ("no stand-in left").
_STAND_IN_RANGES = ((0xFDD0, 0xFDF0), (0xF8F0, 0xF900), (0xE000, 0xF8F0), (0xF0000, 0xFFFFE),
                    (0x100000, 0x10FFFE), (0x30000, 0xE0000))


def _stand_ins(text: str) -> str:
    present = set(text)
    found = []
    for start, stop in _STAND_IN_RANGES:
        for code in range(start, stop):
            if chr(code) not in present:
                found.append(chr(code))
                if len(found) == len(_SWAPPED):
                    return "".join(found)
    raise ValueError("no stand-in left: the frontmatter holds every candidate character")


def _prepare_yaml(text: str) -> tuple[str, dict | None]:
    """The text PyYAML should read, and the table that undoes the swap."""
    unswap = None
    if any(ch in text for ch in _SWAPPED):
        stand_ins = _stand_ins(text)
        text = text.translate(str.maketrans(_SWAPPED, stand_ins))
        unswap = str.maketrans(stand_ins, _SWAPPED)
    if not text.endswith(("\n", "\r")):
        text += "\n"
    return text, unswap


_SURROGATE_RE = re.compile("[\ud800-\udfff]")
_SURROGATE_RUN_RE = re.compile("[\ud800-\udfff]+")


def join_surrogate_pairs(text: str) -> str:
    """Join escaped surrogate pairs ("\\ud83d\\ude00") into one character, as
    UTF-16 strings do in JavaScript. A lone surrogate stays as it is."""
    if not _SURROGATE_RE.search(text):
        return text
    return text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "surrogatepass")


def _construct_scalar(self, node):
    value = yaml.constructor.BaseConstructor.construct_scalar(self, node)
    unswap = getattr(self, "unswap", None)
    if unswap is not None:
        value = value.translate(unswap)
    return join_surrogate_pairs(value)


Yaml12CoreLoader.construct_scalar = _construct_scalar  # type: ignore[assignment]


def _yaml_error(exc: BaseException) -> ValueError:
    if isinstance(exc, yaml.MarkedYAMLError):
        mark = exc.problem_mark or exc.context_mark
        problem = exc.problem or exc.context or "invalid YAML"
        where = f" at line {mark.line + 1}, column {mark.column + 1}" if mark else ""
        return ValueError(f"{problem}{where}")
    return ValueError(str(exc) or exc.__class__.__name__)


def load_yaml(text: str) -> Any:
    """Parse one YAML document with the 1.2 core loader. Raises ValueError.

    Input that does not end in a line break gets one, since the yaml package
    reads the end of input as one (a last `key: |` block keeps its newline).
    """
    loader = None
    try:
        prepared, unswap = _prepare_yaml(text)
        loader = Yaml12CoreLoader(prepared)
        loader.unswap = unswap
        return loader.get_single_data()
    except (yaml.YAMLError, RecursionError, ValueError, OverflowError, TypeError) as exc:
        raise _yaml_error(exc) from None
    finally:
        if loader is not None:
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
    loader = None
    try:
        prepared, unswap = _prepare_yaml(raw)
        loader = Yaml12CoreLoader(prepared)
        root = loader.get_single_node()
    except (yaml.YAMLError, RecursionError, ValueError):
        return []
    finally:
        if loader is not None:
            loader.dispose()
    if not isinstance(root, yaml.MappingNode):
        return []
    keys = [k.value for k, _ in root.value if isinstance(k, yaml.ScalarNode)]
    return [join_surrogate_pairs(k.translate(unswap) if unswap else k) for k in keys]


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


def read_skill_bytes(file_path: str) -> tuple[str, bool, bytes]:
    """A skill file's text, decoded as Node decodes it (U+FFFD for bytes that
    are not UTF-8), whether it was valid UTF-8, and the bytes it was read from."""
    with open(file_path, "rb") as handle:
        raw_bytes = handle.read()
    try:
        return raw_bytes.decode("utf-8"), True, raw_bytes
    except UnicodeDecodeError:
        return raw_bytes.decode("utf-8", errors="replace"), False, raw_bytes


def read_skill_text(file_path: str) -> tuple[str, bool]:
    content, utf8_valid, _ = read_skill_bytes(file_path)
    return content, utf8_valid


def build_skill(file_path: str, config: "Config") -> Skill:
    abs_path = os.path.abspath(file_path)
    content, utf8_valid = read_skill_text(abs_path)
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


_BRACE_RANGE_RE = re.compile(r"^(-?\d+|[a-zA-Z])\.\.(-?\d+|[a-zA-Z])(?:\.\.(-?\d+))?$")
_BRACE_RANGE_LIMIT = 1000  # braces' rangeLimit, as fast-glob expands patterns
_BRACE_RANGE_MESSAGE = (
    "expanded array length exceeds range limit. Use options.rangeLimit to increase or disable the limit."
)
# brace-expansion's EXPANSION_MAX: minimatch (the allowlist) keeps this many
# results and drops the rest. fast-glob has no such cap, but its stack gives
# out near 130000 patterns ("Maximum call stack size exceeded", exit 2), so
# the port refuses more than this many patterns from one include or exclude.
_BRACE_EXPANSION_MAX = 100_000


def _brace_range(body: str, fast_glob: bool) -> list[str] | None:
    """{1..3}, {a..c}, {01..10}, {1..9..2}: brace sequences.

    For include and exclude patterns (fast_glob) the braces package refuses a
    numeric range without a step whose end minus its start is 1000 or more;
    a reversed range or one with an explicit step is never refused. For the
    allowlist (minimatch) no range is refused and at most 100000 values are
    kept."""
    match = _BRACE_RANGE_RE.match(body)
    if not match:
        return None
    first, last, step_text = match.groups()
    step = abs(int(step_text)) if step_text else 1
    step = step or 1
    if first.lstrip("-").isdigit() != last.lstrip("-").isdigit():
        return None
    numeric = first.lstrip("-").isdigit()
    lo, hi = (int(first), int(last)) if numeric else (ord(first), ord(last))
    if fast_glob and numeric and step_text is None and hi - lo >= _BRACE_RANGE_LIMIT:
        raise CliError(_BRACE_RANGE_MESSAGE)
    count = abs(hi - lo) // step + 1
    if count > _BRACE_EXPANSION_MAX:
        if fast_glob:
            raise CliError(_too_many_patterns(f"{{{body}}}"))
        hi = lo + (_BRACE_EXPANSION_MAX - 1) * step if lo <= hi else lo - (_BRACE_EXPANSION_MAX - 1) * step
    values = range(lo, hi + 1, step) if lo <= hi else range(lo, hi - 1, -step)
    if numeric:
        padded = re.match(r"^-?0\d", first) or re.match(r"^-?0\d", last)
        width = max(len(first), len(last)) if padded else 0
        return [f"{v:0{width}d}" if width else str(v) for v in values]
    return [chr(v) for v in values]


def _too_many_patterns(what: str) -> str:
    return (
        f"Brace expansion {what} gives more than {_BRACE_EXPANSION_MAX} patterns; skf-skill-check refuses it "
        "(skill-check 1.2.0 stops near 130000 with \"Maximum call stack size exceeded\"). Use smaller ranges."
    )


def _split_braces(body: str, fast_glob: bool = False) -> list[str] | None:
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
    if len(parts) > 1:
        return parts
    return _brace_range(body, fast_glob)


# POSIX bracket classes as picomatch and minimatch read them (ASCII).
_POSIX_CLASSES = {
    "alnum": "a-zA-Z0-9", "alpha": "a-zA-Z", "ascii": "\\x00-\\x7f", "blank": " \\t", "cntrl": "\\x00-\\x1f\\x7f",
    "digit": "0-9", "graph": "\\x21-\\x7e", "lower": "a-z", "print": "\\x20-\\x7e",
    "punct": "!-/:-@\\[-`{-~", "space": " \\t\\r\\n\\v\\f", "upper": "A-Z", "word": "a-zA-Z0-9_", "xdigit": "0-9A-Fa-f",
}


def _bracket(pattern: str, i: int, picomatch: bool = True) -> tuple[str, int] | None:
    """The regex class for the bracket expression at pattern[i] == "[" and the
    index after it, or None when the bracket is not closed (a literal "[").

    A "-" is a range only between two members, as JavaScript reads the class
    picomatch builds and as minimatch parses it; anywhere else (first, last,
    right after a range) it is the character. Every member is escaped, so
    the "/" a negated class gets never joins a range. A range out of order
    makes picomatch's whole regex invalid (re.error here too); minimatch
    drops that range, and a class it leaves empty matches nothing."""
    n, j = len(pattern), i + 1
    negated = j < n and pattern[j] in "!^"
    if negated:
        j += 1
    members: list[tuple[str, str]] = []  # ("char", c), ("dash", "-") or ("set", POSIX class text)
    while True:
        if j >= n:
            return None
        ch = pattern[j]
        if ch == "]" and members:
            break
        if ch == "[" and pattern.startswith("[:", j):
            end = pattern.find(":]", j + 2)
            name = pattern[j + 2:end] if end != -1 else ""
            if name in _POSIX_CLASSES:
                members.append(("set", _POSIX_CLASSES[name]))
                j = end + 2
                continue
        if ch == "\\" and j + 1 < n:
            members.append(("char", pattern[j + 1]))
            j += 2
        else:
            members.append(("dash" if ch == "-" else "char", ch))
            j += 1
    parts: list[str] = []
    k = 0
    while k < len(members):
        kind, low = members[k]  # a "-" with no member after it (before "]") is the character
        if kind == "set" or k + 2 >= len(members) or members[k + 1][0] != "dash":
            parts.append(low if kind == "set" else re.escape(low))
            k += 1
            continue
        high_kind, high = members[k + 2]
        k += 3
        if high_kind == "set":  # minimatch: "[a-[:alpha:]]" matches nothing (refused for picomatch)
            return "(?!)", j + 1
        if low == high:
            parts.append(re.escape(low))
        elif low < high or picomatch:  # out of order: re.error, as picomatch's regex is invalid
            parts.append(re.escape(low) + "-" + re.escape(high))
    if not parts:
        return "(?!)", j + 1
    slash = "/" if negated and "/" not in pattern[i + 1:j] else ""  # picomatch's negated class never matches "/"
    return "[" + ("^" if negated else "") + "".join(parts) + slash + "]", j + 1


# JavaScript's "." (no s flag): any character but a line terminator.
_JS_DOT = "[^\\n\\r\\u2028\\u2029]"
# picomatch's REGEX_SPECIAL_CHARS: a bracket holding none of them also matches its own text.
_PICOMATCH_SPECIAL = re.compile(r"[-*+?.^${}(|)\[\]]")


def _glob_source(pattern: str, picomatch: bool = True) -> str:
    """A glob as a regex: picomatch's reading for fast-glob patterns,
    minimatch's for the allowlist (no bracket matches its own text there)."""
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
                    out.append(_JS_DOT + "*")
                    i = j
                else:
                    out.append(f"(?:{_JS_DOT}*/)?")
                    i = j + 1
                continue
            out.append("[^/]*")
            i = j
        elif ch == "?":
            out.append("[^/]")
            i += 1
        elif ch == "[":
            bracket = _bracket(pattern, i, picomatch)
            if bracket is None:
                out.append(re.escape(ch))
                i += 1
                continue
            content = pattern[i + 1:bracket[1] - 1]
            if picomatch and not (content.startswith("!") or "\\" in content or _PICOMATCH_SPECIAL.search(content)):
                # picomatch's "match both": [x] is the class or the text "[x]" (a leading "!" is "^",
                # special; a backslash goes through JavaScript's escapes, not ported: class only)
                out.append("(?:" + re.escape(pattern[i:bracket[1]]) + "|" + bracket[0] + ")")
            else:
                out.append(bracket[0])
            i = bracket[1]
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
            out.append("(?:" + "|".join(_glob_source(opt, picomatch) for opt in options) + ")")
            i = j + 1
        elif ch == "\\" and i + 1 < n:
            out.append(re.escape(pattern[i + 1]))
            i += 2
        else:
            out.append(re.escape(ch))
            i += 1
    return "".join(out)


_NEVER = re.compile(r"(?!)")
_DUPLICATE_SLASHES = re.compile(r"(?!^)/{2,}")  # fast-glob's removeDuplicateSlashes


def _unclosed_brace(pattern: str) -> bool:
    """Whether picomatch leaves a "{" open (outside a bracket, not escaped):
    its regex then holds an unbalanced "(" and matches nothing."""
    depth, i, n = 0, 0, len(pattern)
    while i < n:
        ch = pattern[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "[" and "]" in pattern[i + 1:]:
            j = i + 1
            if j < n and pattern[j] in "!^":
                j += 1
            if j < n and pattern[j] == "]":  # a "]" first is part of the class
                j += 1
            while j < n and pattern[j] != "]":
                j += 2 if pattern[j] == "\\" else 1
            i = j + 1
            continue
        if ch == "{":
            depth += 1
        elif ch == "}" and depth:
            depth -= 1
        i += 1
    return depth > 0


def glob_regex(pattern: str, picomatch: bool = True) -> re.Pattern:
    if pattern.startswith("./"):
        pattern = pattern[2:]
    pattern = _DUPLICATE_SLASHES.sub("/", pattern)  # a leading "//" stays, as fast-glob keeps it
    if picomatch and _unclosed_brace(pattern):
        return _NEVER
    try:  # "**" stops at a line break in a name, "*" and "?" match one, as in picomatch
        return re.compile("^(?:" + _glob_source(pattern, picomatch) + ")\\Z")
    except re.error:  # an invalid class such as [z-a] matches nothing, as in picomatch
        return _NEVER


def glob_match(path_text: str, pattern: str) -> bool:
    negate = False
    while pattern.startswith("!") and not pattern.startswith("!("):
        negate, pattern = not negate, pattern[1:]
    return bool(glob_regex(pattern, picomatch=False).match(path_text)) != negate


# fast-glob's tests for a pattern with glob characters (utils/pattern.js).
_DYNAMIC_RES = (
    re.compile(r"[*?]|^!"),
    re.compile(r"\[[^\[]*\]"),
    re.compile(r"(?:^|[^!*+?@])\([^(]*\|[^|]*\)"),
    re.compile(r"[!*+?@]\([^(]*\)"),
)
# Extglobs (!(x), +(x), *(x), ?(x), @(x)) and regex groups ((a|b)) were not ported.
_UNSUPPORTED_GLOB_RES = (re.compile(r"[!*+?@]\("), re.compile(r"(?:^|[^!*+?@])\([^(]*\|[^|]*\)"))


# Escapes that mean something else than their letter in a JavaScript regular
# expression without the u flag: classes, boundaries, control characters,
# \c, \x and \u sequences and octal escapes ("\a" or "\8" is the letter).
_JS_REGEX_ESCAPES = frozenset("bBdDsSwWfnrtvcxu01234567")
# Inside a class "\B" is the letter, and "\b" a backspace.
_JS_CLASS_ESCAPES = _JS_REGEX_ESCAPES - {"B"}


def _raw_regex_text(pattern: str) -> str | None:
    """The first text that picomatch passes into its regex as
    regular-expression syntax: outside a bracket a "|" (alternation over the
    whole pattern) or a '"' (its quoting), and anywhere a backslash escape
    JavaScript reads as something else than the character (\\d, \\s, \\b,
    \\1 and the like); None when there is none."""
    i, n = 0, len(pattern)
    while i < n:
        ch = pattern[i]
        if ch == "\\":
            if i + 1 < n and pattern[i + 1] in _JS_REGEX_ESCAPES:
                return pattern[i:i + 2]
            i += 2
            continue
        if ch == "[":
            bracket = _bracket(pattern, i)
            if bracket is not None:
                j = i + 1
                while j < bracket[1] - 1:
                    if pattern[j] == "\\" and pattern[j + 1] in _JS_CLASS_ESCAPES:
                        return pattern[j:j + 2]
                    j += 2 if pattern[j] == "\\" else 1
                i = bracket[1]
                continue
        if ch in '|"':
            return ch
        i += 1
    return None


def check_globs(patterns: list[str], where: str) -> None:
    """Refuse a glob feature the port does not implement (exit 2), rather than
    match it differently from skill-check 1.2.0.

    POSIX classes ([[:alpha:]]) are refused in include and exclude patterns:
    the picomatch 2.3.2 under 1.2.0's fast-glob drops text after them
    ("[[:alpha:]]x/SKILL.md" compiles to "[a-zA-Z]x/.md"), a bug not worth
    copying. The allowlist goes through minimatch, which reads them right.
    """
    for pattern in patterns:
        if any(rx.search(pattern) for rx in _UNSUPPORTED_GLOB_RES):
            raise CliError(
                f'Unsupported {where} pattern "{pattern}": extglobs such as !(...), +(...), @(...) and '
                "(a|b) groups are not supported by skf-skill-check; use {a,b} braces instead."
            )
        raw = _raw_regex_text(pattern) if where != "allowlist" else None
        if raw is not None:
            what = {"|": 'a "|"', '"': "a double quote"}.get(raw, f'"{raw}"')
            raise CliError(
                f'Unsupported {where} pattern "{pattern}": skill-check 1.2.0 reads {what} there as '
                "regular-expression syntax, which skf-skill-check does not support; use {a,b} braces for "
                "alternatives, or a bracket such as [|] for the character itself."
            )
        if where != "allowlist" and "[[:" in pattern:
            raise CliError(
                f'Unsupported {where} pattern "{pattern}": POSIX classes such as [[:alpha:]] are not supported '
                "in include and exclude patterns (skill-check 1.2.0 misreads them); use a range such as [a-zA-Z]."
            )


def _has_brace_expansion(pattern: str) -> bool:
    """fast-glob's hasBraceExpansion: the first "{...}" holds "," or ".."."""
    start = pattern.find("{")
    end = pattern.find("}", start + 1) if start != -1 else -1
    return end != -1 and ("," in pattern[start:end] or ".." in pattern[start:end])


def _is_dynamic(pattern: str) -> bool:
    """fast-glob's isDynamicPattern: whether a pattern (or one segment of it)
    holds glob characters, so it must be matched rather than looked up."""
    if pattern == "":
        return False
    return "\\" in pattern or any(rx.search(pattern) for rx in _DYNAMIC_RES) or _has_brace_expansion(pattern)


_IS_GLOB_CLOSERS = {"{": "}", "(": ")", "[": "]"}
_EXTGLOB_RE = re.compile(r"(\\)[^\n\r\u2028\u2029]|([@?!+*]\([^\n\r\u2028\u2029]*\))")


def _is_extglob(text: str) -> bool:
    """is-extglob 2.1.1."""
    while True:
        match = _EXTGLOB_RE.search(text)
        if match is None:
            return False
        if match.group(2):
            return True
        text = text[match.end():]


def _is_glob(text: str) -> bool:
    """is-glob 4.0.3 in its strict mode, on UTF-16 code units, as glob-parent
    calls it."""
    if not text:
        return False
    if _is_extglob(text) or text[0] == "!":
        return True
    n = len(text)

    def at(k: int) -> str:
        return text[k] if 0 <= k < n else ""

    index, pipe, close_square, close_curly, close_paren, backslash = 0, -2, -2, -2, -2, -2
    while index < n:
        ch = text[index]
        if ch == "*":
            return True
        if at(index + 1) == "?" and ch in "].+)":
            return True
        if close_square != -1 and ch == "[" and at(index + 1) != "]":
            if close_square < index:
                close_square = text.find("]", index)
            if close_square > index:
                if backslash == -1 or backslash > close_square:
                    return True
                backslash = text.find("\\", index)
                if backslash == -1 or backslash > close_square:
                    return True
        if close_curly != -1 and ch == "{" and at(index + 1) != "}":
            close_curly = text.find("}", index)
            if close_curly > index:
                backslash = text.find("\\", index)
                if backslash == -1 or backslash > close_curly:
                    return True
        if (close_paren != -1 and ch == "(" and at(index + 1) == "?" and at(index + 2) != ""
                and at(index + 2) in ":!=" and at(index + 3) != ")"):
            close_paren = text.find(")", index)
            if close_paren > index:
                backslash = text.find("\\", index)
                if backslash == -1 or backslash > close_paren:
                    return True
        if pipe != -1 and ch == "(" and at(index + 1) != "|":
            if pipe < index:
                pipe = text.find("|", index)
            if pipe != -1 and at(pipe + 1) != ")":
                close_paren = text.find(")", pipe)
                if close_paren > pipe:
                    backslash = text.find("\\", pipe)
                    if backslash == -1 or backslash > close_paren:
                        return True
        if ch == "\\":
            close = _IS_GLOB_CLOSERS.get(at(index + 1))
            index += 2
            if close:
                end = text.find(close, index)
                if end != -1:
                    index = end + 1
            if at(index) == "!":
                return True
        else:
            index += 1
    return False


def _posix_dirname(path: str) -> str:
    """Node's path.posix.dirname."""
    if not path:
        return "."
    has_root = path[0] == "/"
    end, matched_slash = -1, True
    for k in range(len(path) - 1, 0, -1):
        if path[k] == "/":
            if not matched_slash:
                end = k
                break
        else:
            matched_slash = False
    if end == -1:
        return "/" if has_root else "."
    if has_root and end == 1:
        return "//"
    return path[:end]


_GLOB_PARENT_ENCLOSURE = re.compile("[{\\[][^\n\r\u2028\u2029]*[}\\]]\\Z")
_GLOB_PARENT_GLOBBY = re.compile(r"(?:^|[^\\])(?:[{\[]|\([^)]+\Z)")
_GLOB_PARENT_ESCAPED = re.compile(r"\\([!*?|\[\](){}])")


def glob_parent(pattern: str) -> str:
    """glob-parent 5.1.2 as fast-glob calls it (backslashes kept): the folder
    a pattern's walk starts from, its escapes of glob characters removed."""
    text = _utf16_units(pattern)
    if _GLOB_PARENT_ENCLOSURE.search(text):
        text += "/"
    text += "a"
    while True:
        text = _posix_dirname(text)
        if not (_is_glob(text) or _GLOB_PARENT_GLOBBY.search(text)):
            break
    return join_surrogate_pairs(_GLOB_PARENT_ESCAPED.sub(r"\1", text))


def glob_tasks(patterns: list[str]) -> list[tuple[str, list[str], bool]]:
    """fast-glob's tasks (managers/tasks.js) for brace-expanded include
    patterns: (base folder, patterns, dynamic). A dynamic task walks from its
    base; a static one (no glob characters) looks each pattern up. Patterns
    are grouped by base, those starting with ".." apart; when one base inside
    the current folder is ".", every pattern inside it shares that task."""
    tasks: list[tuple[str, list[str], bool]] = []
    for dynamic in (False, True):
        kind = [p for p in patterns if _is_dynamic(p) == dynamic]
        outside = [p for p in kind if p.startswith(("..", "./.."))]
        inside = [p for p in kind if not p.startswith(("..", "./.."))]
        for group in (outside, inside):
            bases: dict[str, list[str]] = {}
            for pattern in group:
                bases.setdefault(glob_parent(pattern), []).append(pattern)
            if group is inside and "." in bases:
                bases = {".": inside}
            tasks.extend((base, members, dynamic) for base, members in bases.items())
    return tasks


def _strip_dot_segment(path_text: str) -> str:
    """fast-glob's removeLeadingDotSegment: one leading "./" (or ".\\") goes."""
    return path_text[2:] if path_text[:1] == "." and path_text[1:2] in ("/", "\\") else path_text


def expand_braces(pattern: str) -> list[str]:
    """The patterns a brace expression stands for, as fast-glob expands every
    pattern before it reads one ("skills/{a,b}" is "skills/a" and "skills/b")."""
    out: dict[str, None] = {}
    for expanded in _expand_braces(pattern):
        out[expanded] = None
        if len(out) > _BRACE_EXPANSION_MAX:
            raise CliError(_too_many_patterns(f'in "{pattern}"'))
    return list(out)


def _expand_braces(pattern: str):
    i, n = 0, len(pattern)
    while i < n:
        ch = pattern[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "{":
            depth, j = 0, i
            while j < n:
                if pattern[j] == "\\":
                    j += 2
                    continue
                if pattern[j] == "{":
                    depth += 1
                elif pattern[j] == "}":
                    depth -= 1
                    if depth == 0:
                        break
                j += 1
            options = _split_braces(pattern[i + 1:j], fast_glob=True) if j < n else None
            if options is not None:
                head, tail = pattern[:i], pattern[j + 1:]
                for option in options:
                    yield from _expand_braces(head + option + tail)
                return
        i += 1
    yield pattern


def _prunes_directories(pattern: str) -> bool:
    """fast-glob's isAffectDepthOfReadingPattern: an ignore pattern stops the
    walk at a matching folder when it ends in /** or its last segment is static."""
    return pattern.endswith("/**") or not _is_dynamic(pattern.rstrip("/").rsplit("/", 1)[-1])


# libuv's messages, which Node's errors carry, where they differ from the C library's.
_LIBUV_TEXTS = {
    "EACCES": "permission denied", "EBUSY": "resource busy or locked", "EEXIST": "file already exists",
    "EINVAL": "invalid argument", "EIO": "i/o error", "EISDIR": "illegal operation on a directory",
    "ELOOP": "too many symbolic links encountered", "EMFILE": "too many open files",
    "ENAMETOOLONG": "name too long", "ENOENT": "no such file or directory", "ENOSPC": "no space left on device",
    "ENOTDIR": "not a directory", "ENOTEMPTY": "directory not empty", "EPERM": "operation not permitted",
    "EROFS": "read-only file system", "ETXTBSY": "text file is busy", "EXDEV": "cross-device link not permitted",
}


def _node_text(code: str, exc: OSError) -> str:
    return _LIBUV_TEXTS.get(code) or (exc.strerror or "error").lower()


def _node_error(exc: OSError, syscall: str = "scandir") -> str:
    """An OSError as Node words it: "EACCES: permission denied, scandir '<path>'"."""
    code = errno.errorcode.get(exc.errno or 0, "EIO")
    return f"{code}: {_node_text(code, exc)}, {syscall} '{exc.filename}'"


def _has_bad_utf8(path_text: str) -> bool:
    """A name that is not valid UTF-8 (os.walk decodes it with surrogateescape)."""
    return bool(_SURROGATE_RE.search(path_text))


def _pattern_parts(pattern: str) -> list[str]:
    """A pattern's path segments, as fast-glob's getPatternParts takes them from
    picomatch 2.3.2's scan: a backslash hides the next character, and a "/"
    inside a bracket expression, a brace or a parenthesis does not split. A
    bracket ends at its first "]", without nesting; one never closed, like a
    brace, runs to the end. A leading "./" is dropped."""
    n = len(pattern)
    last = n - 1
    index, start, braces, brace_escaped = -1, 0, 0, False
    code = prev = ""
    slashes: list[int] = []

    def advance() -> str:  # "" past the end; a NUL ends a loop too, as charCode 0 does in JavaScript
        nonlocal index
        index += 1
        return pattern[index] if index < n else ""

    while index < last:
        prev, code = code, advance()
        if code == "\\":
            prev, code = code, advance()
            if code == "{":
                brace_escaped = True
            continue
        if brace_escaped or code == "{":
            braces += 1
            while index < last:
                prev, code = code, advance()
                if code in ("", "\0"):
                    break
                if code == "\\":
                    prev, code = code, advance()
                    continue
                if code == "{":
                    braces += 1
                    continue
                if not brace_escaped and code == ".":
                    prev, code = code, advance()
                    if code == ".":
                        continue
                if not brace_escaped and code == ",":
                    continue
                if code == "}":
                    braces -= 1
                    if braces == 0:
                        brace_escaped = False
                        break
            continue
        if code == "/":
            slashes.append(index)
            if prev == "." and index == start + 1:
                start += 2
            continue
        if code in "+@*?!" and index + 1 < n and pattern[index + 1] == "(":  # an extglob
            while index < last:
                prev, code = code, advance()
                if code in ("", "\0"):
                    break
                if code == "\\":
                    prev, code = code, advance()
                    continue
                if code == ")":
                    break
            continue
        if code == "[":
            while index < last:
                nxt = advance()  # like scan, code keeps the "["
                prev = code
                if nxt in ("", "\0"):
                    break
                if nxt == "\\":
                    advance()
                    continue
                if nxt == "]":
                    break
            continue
        if code == "!" and index == start:
            start += 1
            continue
        if code == "(":
            while index < last:
                prev, code = code, advance()
                if code in ("", "\0"):
                    break
                if code == "(":  # scan's own quirk: a "(" hides the next character
                    prev, code = code, advance()
                    continue
                if code == ")":
                    break
            continue
    parts: list[str] = []
    prev_index = 0
    for idx, slash in enumerate(slashes):
        value = pattern[prev_index + 1 if prev_index else start:slash]
        if idx != 0 or value != "":
            parts.append(value)
        prev_index = slash
    if prev_index and prev_index + 1 < n:
        parts.append(pattern[prev_index + 1:])
    if not parts:  # fast-glob's fix-ups for picomatch#58
        parts = [pattern]
    if parts[0].startswith("/"):
        parts[0:1] = ["", parts[0][1:]]
    return parts


def _segment_regex(part: str) -> re.Pattern:
    """A pattern segment as picomatch's makeRe reads it on its own: a "!"
    at its start (not "!(") negates the rest, so "!*" matches no name and
    "!n" every name but "n" (and none holding a line break)."""
    negated = False
    while part.startswith("!") and not part.startswith("!("):
        negated, part = not negated, part[1:]
    rx = glob_regex(part)
    return re.compile("(?!" + rx.pattern + ")" + _JS_DOT + "*\\Z") if negated else rx


class _PartialMatcher:
    """fast-glob's PartialMatcher: whether any include pattern can still match
    something under a folder. fast-glob reads only such folders, so a folder
    no pattern can reach is never read (nor reported when it cannot be)."""

    def __init__(self, patterns: list[str]) -> None:
        self.patterns = []
        for pattern in patterns:
            segments = []
            for part in _pattern_parts(_DUPLICATE_SLASHES.sub("/", pattern)):
                dynamic = _is_dynamic(part)
                segments.append((dynamic, part, _segment_regex(part) if dynamic else None))
            first = next((i for i, seg in enumerate(segments) if seg[0] and "**" in seg[1]), None)
            # (complete, segments, length of the part before the first globstar)
            self.patterns.append((first is None, segments, len(segments) if first is None else first))

    def match(self, rel_dir: str) -> bool:
        parts = rel_dir.split("/")
        levels = len(parts)
        for complete, segments, section in self.patterns:
            if complete and len(segments) <= levels:
                continue
            if not complete and levels > section:
                return True
            if all(
                (seg[2].match(part) is not None) if seg[0] else seg[1] == part
                for part, seg in zip(parts, segments)
            ):
                return True
        return False


def _node_is_absolute(pattern: str) -> bool:
    """Node's path.isAbsolute, which fast-glob uses to split excludes."""
    if _IS_WINDOWS:
        return pattern[:1] in ("/", "\\") or (len(pattern) > 2 and pattern[1] == ":" and pattern[2] in "/\\")
    return pattern.startswith("/")


def _node_resolve(root: str, path_text: str) -> str:
    """Node's path.resolve(root, path_text): absolute and normalized, a
    leading "//" made one "/" on POSIX (where os.path keeps it)."""
    full = os.path.abspath(os.path.join(root, path_text))
    if not _IS_WINDOWS and full.startswith("//"):
        full = "/" + full.lstrip("/")
    return full


def discover_skill_files(config: "Config") -> tuple[list[str], list[dict]]:
    """SKILL.md files under the roots, as fast-glob finds them (dot: true, links
    followed), and the diagnostics discovery itself raises (skf profile).

    The include patterns become fast-glob's tasks: a pattern with no glob
    characters is looked up, the others are walked from their base folder
    (glob_tasks). Folders are read breadth first, as fast-glob reads them, and
    only those an include pattern can still reach. Each path is checked as
    found: a skill folder reached through a symlink is checked once per path,
    as 1.2.0 does, except that a link back to a folder already on the walk (a
    cycle) is not followed again; a folder's listing is read once whatever the
    number of paths to it. The skf profile walks each real folder once instead,
    its own path before any link to it, keeps one path per real file and says
    so on stderr. A folder that cannot be read ends the run with exit 2, as in
    1.2.0; the skf profile reports it as skf.unreadable_path and goes on. A
    name that is not valid UTF-8 is skipped, as Node cannot open it either (the
    skf profile names it on stderr).
    """
    # Each path keeps the text it is sorted by, in UTF-16 code units: its "/"
    # form on every platform, a root that is a file too, so the order is the
    # goldens' order on Windows as well. (1.2.0 sorts path.resolve's output,
    # backslash paths on Windows, where skills/s1200 sorts before skills/s1.)
    found: dict[str, str] = {}
    problems: list[dict] = []
    skf = config.profile == "skf"
    include = [p for p in config.include if not p.startswith("!")]
    exclude = list(config.exclude) + [p[1:] for p in config.include if p.startswith("!")]
    exclude_res: list[re.Pattern] = []  # relative excludes: matched against the path from the root
    absolute_res: list[re.Pattern] = []  # absolute excludes: against the path resolved from the root
    folder_notes: list[tuple[str, str, str]] = []  # (skipped folder, its real path, folder checked)
    listings: dict[str, list[tuple[str, bool, bool, bool]] | OSError] = {}
    link_targets: dict[tuple[str, str], str] = {}
    reported: set[str] = set()

    def listing(real_dir: str) -> list[tuple[str, bool, bool, bool]] | OSError:
        """(name, is folder, is file, is symlink) for each entry, links followed."""
        cached = listings.get(real_dir)
        if cached is None:
            try:
                entries = []
                with os.scandir(real_dir) as scan:
                    for entry in scan:
                        try:
                            is_link = entry.is_symlink()
                            is_dir, is_file = entry.is_dir(), entry.is_file()
                        except OSError:
                            is_link, is_dir, is_file = False, False, False
                        entries.append((entry.name, is_dir, is_file, is_link))
                entries.sort()
                cached = entries
            except OSError as exc:
                cached = exc
            listings[real_dir] = cached
        return cached

    def unreadable(exc: OSError, dirpath: str, real: str, syscall: str = "scandir") -> None:
        if isinstance(exc, FileNotFoundError):  # missing, or gone since it was listed; fast-glob skips it too
            return
        exc = OSError(exc.errno, exc.strerror, dirpath)
        if not skf:
            raise CliError(_node_error(exc, syscall))
        if real in reported:
            return
        reported.add(real)
        rel = relative_path(config.cwd, dirpath)
        what = "folder" if syscall == "scandir" else "path"
        sys.stderr.write(f"skf-skill-check: cannot read {safe_text(rel)}: {exc.strerror}\n")
        problems.append(make_diagnostic(
            "skf.unreadable_path", "error",
            Finding(f"cannot read {what}: {rel} ({exc.strerror})",
                    "Fix the folder's permissions, or exclude it with --exclude."),
            rel,
        ))

    def look_up(root: str, pattern: str, include_res: list[re.Pattern]) -> None:
        """A static task: the pattern is a path, stat()ed as fast-glob does."""
        path = os.path.normpath(os.path.join(root, pattern))
        syscall = "lstat"
        try:
            info = os.lstat(path)
            if stat.S_ISLNK(info.st_mode):
                syscall = "stat"
                info = os.stat(path)
        except OSError as exc:
            unreadable(exc, path, path, syscall)
            return
        rel = _strip_dot_segment(pattern)
        if stat.S_ISREG(info.st_mode) and any(rx.match(rel) for rx in include_res) and not excluded(root, rel):
            path = _node_resolve(root, path)
            found.setdefault(path, to_posix(path))

    def excluded(root: str, matched: str) -> bool:
        """fast-glob's EntryFilter: a relative exclude matches the path as
        found, an absolute one the path resolved from the root."""
        if any(rx.match(matched) for rx in exclude_res):
            return True
        return bool(absolute_res) and any(rx.match(to_posix(_node_resolve(root, matched))) for rx in absolute_res)

    for root in config.roots_abs:
        if os.path.isfile(root):
            if os.path.basename(root) == "SKILL.md":
                found.setdefault(os.path.abspath(root), to_posix(os.path.abspath(root)))
            continue
        if not os.path.isdir(root):
            continue
        # fast-glob expands every pattern's braces first (and may refuse a range),
        # then reads and matches with the expanded patterns.
        expanded_include = [_DUPLICATE_SLASHES.sub("/", e) for pattern in include for e in expand_braces(pattern)]
        expanded_exclude = [e for pattern in exclude for e in expand_braces(pattern)]
        exclude_res[:] = [glob_regex(p) for p in expanded_exclude if not _node_is_absolute(p)]
        absolute_res[:] = [glob_regex(p) for p in expanded_exclude if _node_is_absolute(p)]
        prune_res = [glob_regex(p[:-3] if p.endswith("/**") else p) for p in expanded_exclude if _prunes_directories(p)]
        for base, patterns, dynamic in glob_tasks(expanded_include):
            include_res = [glob_regex(p) for p in patterns]
            if not dynamic:
                for pattern in patterns:
                    look_up(root, pattern, include_res)
                continue
            matcher = _PartialMatcher(patterns)
            start = root if base == "." else os.path.normpath(os.path.join(root, base))
            start_real = os.path.realpath(start)
            # (path, path from the root as fast-glob gives it, real path, real paths on the way,
            #  reached through a link)
            queue = deque([(start, "" if base == "." else base, start_real, frozenset([start_real]), False)])
            later: deque = deque()  # skf: folders reached through a link wait for the real tree
            walked: dict[str, str] = {}  # skf: real folder -> the path it was walked as
            while queue or later:
                dirpath, rel_dir, real, chain, via_link = queue.popleft() if queue else later.popleft()
                if skf:
                    if real in walked:
                        folder_notes.append((dirpath, real, walked[real]))
                        continue
                    walked[real] = dirpath
                entries = listing(real)
                if isinstance(entries, OSError):
                    unreadable(entries, dirpath, real)
                    continue
                prefix = rel_dir + "/" if rel_dir else ""
                for name, is_dir, is_file, is_link in entries:
                    if _has_bad_utf8(name):
                        if skf:
                            shown = name.encode("utf-8", "surrogateescape").decode("utf-8", "replace")
                            sys.stderr.write(
                                f"skf-skill-check: skipped {safe_text(prefix + shown)}: the name is not valid UTF-8\n"
                            )
                        continue
                    rel = prefix + name
                    matched = _strip_dot_segment(rel)
                    if is_dir:
                        if not matcher.match(matched) or any(rx.match(matched) for rx in prune_res):
                            continue
                        path = os.path.join(dirpath, name)
                        if is_link or _IS_WINDOWS:  # resolved once per real folder, however many paths lead to it
                            child_real = link_targets.get((real, name))
                            if child_real is None:
                                child_real = link_targets[(real, name)] = os.path.realpath(os.path.join(real, name))
                        else:
                            child_real = os.path.join(real, name)
                        if child_real in chain:  # a link back to a folder on this walk: do not loop
                            continue
                        child = (path, rel, child_real, chain | {child_real}, via_link or is_link)
                        (later if skf and child[4] else queue).append(child)
                    elif is_file:
                        if any(rx.match(matched) for rx in include_res) and not excluded(root, matched):
                            path = _node_resolve(root, os.path.join(dirpath, name))
                            found.setdefault(path, to_posix(path))
    files = sorted(found, key=lambda path: js_sort_key(found[path]))
    if skf:
        files = _one_path_per_real_file(files, config)
        reals = [os.path.realpath(path) for path in files]
        for dirpath, real, first in folder_notes:
            if any(_is_within(file_real, real) for file_real in reals):
                sys.stderr.write(
                    f"skf-skill-check: {safe_text(relative_path(config.cwd, dirpath))} is the same folder as "
                    f"{safe_text(relative_path(config.cwd, first))}; checked once (skf profile)\n"
                )
    return files, problems


def _link_below_root(path: str, roots_abs: list[str]) -> bool:
    """Whether a folder or file between the root and `path` is a symlink."""
    for root in roots_abs:
        try:
            rel = os.path.relpath(path, root)
        except ValueError:  # another drive on Windows
            continue
        if rel == os.pardir or rel.startswith(os.pardir + os.sep) or os.path.isabs(rel):
            continue
        current = root
        for part in rel.split(os.sep):
            current = os.path.join(current, part)
            if os.path.islink(current):
                return True
        return False
    return False


def _one_path_per_real_file(files: list[str], config: "Config") -> list[str]:
    """skf profile: keep one path per real file, preferring a path with no
    symlink below its root, else the first in order; name the others on stderr."""
    by_real: dict[str, list[str]] = {}
    for path in files:
        by_real.setdefault(os.path.normcase(os.path.realpath(path)), []).append(path)
    keep: set[str] = set()
    for paths in by_real.values():
        direct = [p for p in paths if not _link_below_root(p, config.roots_abs)]
        kept = (direct or paths)[0]
        keep.add(kept)
        for other in paths:
            if other != kept:
                sys.stderr.write(
                    f"skf-skill-check: {safe_text(relative_path(config.cwd, other))} is the same file as "
                    f"{safe_text(relative_path(config.cwd, kept))}; checked once (skf profile)\n"
                )
    return [p for p in files if p in keep]


# ---------------------------------------------------------------------------
# 5. Markdown links
# ---------------------------------------------------------------------------

_LINK_RE = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
_FENCE_RE = re.compile(r"^(```+|~~~+)")
_TITLED_RE = re.compile(
    f"^([^{JS_WS_CLASS}]+)[{JS_WS_CLASS}]+[\"'(]{_JS_NOT_LINE_TERMINATOR}*\\Z"
)
_EDGE_QUOTE_RE = re.compile(r"^['\"]|['\"]\Z")
_EXTERNAL_RE = re.compile(r"^(?:https?:|mailto:|tel:|data:|javascript:)", re.IGNORECASE | re.ASCII)
_CODE_SPAN_RE = re.compile(r"(?<!`)(`+)(?!`)((?:(?!\n[ \t]*\n).)+?)(?<!`)\1(?!`)", re.DOTALL)


def _fence_ranges(content: str) -> list[tuple[int, int]]:
    """Fenced blocks as inclusive UTF-16 offset ranges. Like skill-check, each
    line advances the offset by its length plus 1 even when it ended in CRLF."""
    ranges, offset, active = [], 0, None
    for line in js_split_lines(content):
        match = _FENCE_RE.match(line.lstrip(JS_WS_CHARS))
        if match:
            marker = match.group(1)[0]
            if active is None:
                active = (marker, offset)
            elif active[0] == marker:
                ranges.append((active[1], offset + js_len(line)))
                active = None
        offset += js_len(line) + 1
    if active is not None:
        ranges.append((active[1], js_len(content)))
    return ranges


def _code_span_ranges(content: str) -> list[tuple[int, int]]:
    return [(m.start(), m.end()) for m in _CODE_SPAN_RE.finditer(content)]


def normalize_target(raw_target: str) -> str:
    target = js_trim(raw_target)
    if not target:
        return ""
    if target.startswith("<") and target.endswith(">"):
        target = js_trim(target[1:-1])
    titled = _TITLED_RE.match(target)
    if titled:
        target = titled.group(1)
    return js_trim(_EDGE_QUOTE_RE.sub("", target))


def is_local_resolvable(target: str) -> bool:
    if not target or target.startswith("#") or target.startswith("/"):
        return False
    if "{" in target or "}" in target:
        return False
    return not _EXTERNAL_RE.match(target)


def strip_query_and_fragment(target: str) -> str:
    return js_trim(target.split("#")[0].split("?")[0])


@dataclass
class MarkdownLink:
    raw_target: str
    target: str
    line: int
    column: int


def extract_links(content: str, skip_code_spans: bool = False) -> list[MarkdownLink]:
    fences = _fence_ranges(content)
    spans = _code_span_ranges(content) if skip_code_spans else []
    # skill-check splits the text before each link on \r?\n; a table of line
    # starts gives the same line and column without re-reading the text.
    line_starts = [0] + [m.end() for m in re.finditer("\n", content)]
    links, consumed_cp, consumed_u16 = [], 0, 0
    for match in _LINK_RE.finditer(content):
        index = match.start()
        consumed_u16 += js_len(content[consumed_cp:index])
        consumed_cp = index
        if any(start <= consumed_u16 <= end for start, end in fences):
            continue
        if any(start <= index < end for start, end in spans):
            continue
        line = bisect.bisect_right(line_starts, index)
        column = js_len(content[line_starts[line - 1]:index]) + 1
        links.append(MarkdownLink(match.group(1), normalize_target(match.group(1)), line, column))
    return links


def resolve_local_target(file_path: str, target: str) -> str:
    return os.path.normpath(os.path.join(os.path.dirname(file_path), strip_query_and_fragment(target)))


# ---------------------------------------------------------------------------
# 6. Rules: the registry
# ---------------------------------------------------------------------------

SPEC_FIELDS = ("name", "description", "license", "compatibility", "metadata", "allowed-tools")
# Claude Code skill frontmatter fields (its changelog names each one, and its
# skills page lists when_to_use, arguments and shell in its field table). The
# skf profile knows them, so harness fields stop tripping
# frontmatter.unknown_fields.
SKF_EXTRA_KNOWN_FIELDS = (
    "argument-hint", "disable-model-invocation", "user-invocable", "model", "effort", "context",
    "agent", "hooks", "paths", "disallowed-tools", "display-name", "default-enabled", "fallback",
    "background", "when_to_use", "arguments", "shell",
)
DEFAULT_LIMITS = {
    "maxDescriptionChars": 1024,
    "maxBodyLines": 500,
    "minDescriptionChars": 50,
    "maxBodyTokens": 5000,
    "maxNameChars": 64,
    "maxCompatibilityChars": 500,
}
DEFAULT_INCLUDE = ["**/SKILL.md"]
DEFAULT_EXCLUDE = [
    "**/node_modules/**", "**/.git/**", "**/dist/**", "**/build/**", "**/.next/**", "**/coverage/**",
    "**/fixtures/**",
]
SCORE_WEIGHTS = {"frontmatter": 30, "description": 30, "body": 20, "links": 10, "file": 10}
DESCRIPTION_PADDING = " Include clear triggers, constraints, and expected outcomes."


@dataclass
class Finding:
    message: str
    suggestion: str | None = None
    line: int | None = None
    column: int | None = None
    severity: str | None = None


@dataclass(frozen=True)
class Rule:
    """One rule. Adding a rule is one evaluate function plus one entry in RULES.

    category: the score category ("frontmatter", "description", "body",
    "links", "file") or None for no score weight (every skf.* rule for now).
    fixable: whether --fix has an edit for it (see FIX_ORDER).
    profiles: the profiles that run it. cross_skill: evaluated over all
    skills by `check` after the engine (duplicates.*), not per skill.
    """

    id: str
    description: str
    default_severity: str
    category: str | None
    evaluate: Callable[[Skill, "Config"], list[Finding]] | None
    fixable: bool = False
    profiles: tuple[str, ...] = PROFILES
    cross_skill: bool = False


def _normalize_name(name: Any) -> str:
    if not isinstance(name, str):
        return ""
    return js_trim(_EDGE_QUOTE_RE.sub("", name))


def _get_description(skill: Skill) -> str:
    if not skill.frontmatter:
        return ""
    value = skill.frontmatter.get("description")
    return js_trim(value) if isinstance(value, str) else ""


def _num(value: float | int) -> str:
    return js_number_string(value)


def r_frontmatter_required(skill: Skill, config: "Config") -> list[Finding]:
    if skill.frontmatter is not None:
        return []
    return [Finding(
        skill.parse_error or "missing or invalid YAML frontmatter (--- ... ---)",
        "Add YAML frontmatter at the top: ---\\nname: my-skill\\ndescription: Use when ...\\n---",
        1, 1,
    )]


def r_name_required(skill: Skill, config: "Config") -> list[Finding]:
    if skill.frontmatter is None or js_truthy(skill.frontmatter.get("name")):
        return []
    return [Finding('missing frontmatter "name"', f'Add "name: {skill.slug}" to frontmatter.', 1, 1)]


def r_description_required(skill: Skill, config: "Config") -> list[Finding]:
    if skill.frontmatter is None or js_truthy(skill.frontmatter.get("description")):
        return []
    return [Finding(
        'missing frontmatter "description"',
        'Add a "description:" field. Start with "Use when" to explain triggers.',
        1, 1,
    )]


def _nfkc(text: str) -> str:
    return unicodedata.normalize("NFKC", text)


def r_name_matches_directory(skill: Skill, config: "Config") -> list[Finding]:
    if skill.frontmatter is None:
        return []
    name = _normalize_name(skill.frontmatter.get("name"))
    if not name:
        return []
    same = _nfkc(name) == _nfkc(skill.slug) if config.profile == "skf" else name == skill.slug
    if same:
        return []
    return [Finding(
        f'name "{name}" does not match directory "{skill.slug}"',
        f'Rename to "name: {skill.slug}" or rename the directory to "{name}".',
    )]


_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*\Z")


def _skills_ref_name_ok(name: str) -> bool:
    """The skills-ref rule (skf profile): NFKC, lowercase, Unicode letters and
    digits and single inner hyphens."""
    name = _nfkc(name)
    return (
        name == name.lower()
        and not name.startswith("-")
        and not name.endswith("-")
        and "--" not in name
        and all(ch.isalnum() or ch == "-" for ch in name)
    )


def r_name_slug_format(skill: Skill, config: "Config") -> list[Finding]:
    if skill.frontmatter is None:
        return []
    name = _normalize_name(skill.frontmatter.get("name"))
    if not name:
        return []
    ok = _skills_ref_name_ok(name) if config.profile == "skf" else bool(_SLUG_RE.match(name))
    if ok:
        return []
    return [Finding(
        "name must use lowercase letters, numbers, and hyphens only",
        f'Use "name: {skill.slug}" (derived from directory name).',
    )]


def r_name_max_length(skill: Skill, config: "Config") -> list[Finding]:
    if skill.frontmatter is None:
        return []
    name = _normalize_name(skill.frontmatter.get("name"))
    if not name:
        return []
    limit = config.limits["maxNameChars"]
    if js_len(name) <= limit:
        return []
    return [Finding(
        f"name length {js_len(name)} exceeds max {_num(limit)}",
        f"Shorten the name to {_num(limit)} characters or fewer.",
    )]


def _field_order_wrong(skill: Skill, config: "Config") -> bool:
    if config.profile == "skf":
        keys = top_level_key_order(skill.frontmatter_raw) if skill.frontmatter is not None else []
        return "name" in keys and "description" in keys and keys.index("name") > keys.index("description")
    raw = skill.frontmatter_raw
    if not raw:
        return False
    name_idx, desc_idx = raw.find("name:"), raw.find("description:")
    return name_idx != -1 and desc_idx != -1 and name_idx >= desc_idx


def r_field_order(skill: Skill, config: "Config") -> list[Finding]:
    if not _field_order_wrong(skill, config):
        return []
    return [Finding(
        "frontmatter field order should be: name, description",
        'Reorder so "name:" comes before "description:" in frontmatter.',
    )]


def r_unknown_fields(skill: Skill, config: "Config") -> list[Finding]:
    if skill.frontmatter is None:
        return []
    known = set(SPEC_FIELDS) | set(config.extra_known_fields)
    if config.profile == "skf":
        known |= set(SKF_EXTRA_KNOWN_FIELDS)
    unknown = [key for key in skill.frontmatter if key not in known]
    if not unknown:
        return []
    plural = "field" if len(unknown) == 1 else "fields"
    return [Finding(
        f"unknown frontmatter {plural}: {', '.join(unknown)}",
        f"The spec defines: {', '.join(SPEC_FIELDS)}. Remove or rename unrecognized fields.",
    )]


def r_compatibility_max_length(skill: Skill, config: "Config") -> list[Finding]:
    if skill.frontmatter is None:
        return []
    value = skill.frontmatter.get("compatibility")
    if not isinstance(value, str):
        return []
    limit = config.limits["maxCompatibilityChars"]
    length = js_len(js_trim(value))
    if length <= limit:
        return []
    return [Finding(
        f"compatibility length {length} exceeds max {_num(limit)}",
        f"Shorten the compatibility field to {_num(limit)} characters or fewer.",
    )]


def r_metadata_string_values(skill: Skill, config: "Config") -> list[Finding]:
    if skill.frontmatter is None:
        return []
    metadata = skill.frontmatter.get("metadata")
    if metadata is None:
        return []
    if not isinstance(metadata, dict):
        return [Finding(
            "metadata must be a key-value object",
            "Use metadata as a YAML mapping, e.g. metadata:\\n  author: example-org",
        )]
    non_string = [key for key, value in metadata.items() if not isinstance(value, str)]
    if not non_string:
        return []
    return [Finding(
        f"metadata values must be strings; non-string keys: {', '.join(non_string)}",
        'Convert metadata values to strings, e.g. version: "1.0" instead of version: 1.0',
    )]


def r_allowed_tools_format(skill: Skill, config: "Config") -> list[Finding]:
    if skill.frontmatter is None:
        return []
    value = skill.frontmatter.get("allowed-tools")
    if value is None or isinstance(value, str):
        return []
    return [Finding(
        "allowed-tools must be a string (space-delimited tool list)",
        "Use a space-delimited string, e.g. allowed-tools: Bash(git:*) Read",
    )]


def r_description_non_empty(skill: Skill, config: "Config") -> list[Finding]:
    if skill.frontmatter is None:
        return []
    raw = skill.frontmatter.get("description")
    if raw is None:
        return []
    if js_trim(js_string(raw)):
        return []
    return [Finding(
        "description is empty or whitespace-only",
        'Provide a meaningful description. Start with "Use when" to help agents match this skill.',
    )]


def r_description_max_length(skill: Skill, config: "Config") -> list[Finding]:
    description = _get_description(skill)
    if not description:
        return []
    limit = config.limits["maxDescriptionChars"]
    if js_len(description) <= limit:
        return []
    return [Finding(
        f"description length {js_len(description)} exceeds max {_num(limit)}",
        f"Shorten description to {_num(limit)} characters or fewer.",
    )]


USE_WHEN_RE = re.compile(f"\\buse[{JS_WS_CLASS}]+when\\b", re.IGNORECASE | re.ASCII)


def r_use_when_phrase(skill: Skill, config: "Config") -> list[Finding]:
    description = _get_description(skill)
    if not description or USE_WHEN_RE.search(description):
        return []
    return [Finding(
        'description should contain "Use when" phrasing',
        'Start description with "Use when" to help agents match this skill to user intent.',
    )]


def r_min_recommended_length(skill: Skill, config: "Config") -> list[Finding]:
    description = _get_description(skill)
    if not description:
        return []
    minimum = config.limits["minDescriptionChars"]
    if js_len(description) >= minimum:
        return []
    return [Finding(
        f"description is short ({js_len(description)} chars), recommended min is {_num(minimum)}",
        "Add more detail about when and why an agent should use this skill.",
    )]


def r_body_max_lines(skill: Skill, config: "Config") -> list[Finding]:
    lines = len(js_split_lines(skill.body))
    limit = config.limits["maxBodyLines"]
    if lines <= limit:
        return []
    if config.profile == "skf":
        suggestion = (
            'Move the largest "## Full ..." sections into references/*.md with SKF\'s '
            "skf-shard-body.py, or trim the body by hand."
        )
    else:
        suggestion = (
            'Run "npx skill-check split-body <skill-dir-or-file>" to preview section-based extraction '
            'into references/*.md, then re-run with "--write". For editorial cleanup, use '
            "docs/skills/split-into-references/SKILL.md "
            "(https://github.com/thedaviddias/skill-check/blob/main/docs/skills/split-into-references/SKILL.md)."
        )
    return [Finding(f"body lines {lines} exceeds max {_num(limit)}", suggestion)]


def r_body_max_tokens(skill: Skill, config: "Config") -> list[Finding]:
    tokens = js_word_count(skill.body)
    limit = config.limits["maxBodyTokens"]
    if tokens <= limit:
        return []
    return [Finding(
        f"body token estimate {tokens} exceeds max {_num(limit)}",
        f"Reduce body to ~{_num(limit)} tokens or fewer. Token count is a whitespace-split approximation.",
    )]


def r_trailing_newline(skill: Skill, config: "Config") -> list[Finding]:
    content = skill.content
    if not content.endswith("\n"):
        return [Finding("file should end with a newline", "Add a single newline at the end of the file.")]
    extra = content.endswith("\n\n") or (config.profile == "skf" and content.endswith("\n\r\n"))
    if extra:
        return [Finding(
            "file has multiple trailing newlines; use a single newline",
            "Remove extra blank lines at the end of the file.",
        )]
    return []


def _link_target(link: MarkdownLink, config: "Config") -> str:
    target = link.target
    if config.profile == "skf" and target.startswith("./references/"):
        target = target[2:]
    return target


def _may_probe(target: str) -> bool:
    """A target to look up on disk: not a UNC path (\\\\host\\share, which Windows
    would open over the network) nor a drive path (C:\\...). These are reported
    as broken without a lookup, as skill-check reports them on Linux."""
    path_text = strip_query_and_fragment(target)
    return not (path_text.startswith("\\") or ntpath.splitdrive(path_text)[0])


def _broken_links(skill: Skill, config: "Config", references: bool) -> list[tuple[MarkdownLink, str]]:
    out = []
    for link in extract_links(skill.content, skip_code_spans=config.profile == "skf"):
        target = _link_target(link, config)
        if not is_local_resolvable(target) or target.startswith("references/") != references:
            continue
        if not _may_probe(link.target) or not os.path.exists(resolve_local_target(skill.file_path, link.target)):
            out.append((link, link.target))
    return out


def r_local_markdown_resolves(skill: Skill, config: "Config") -> list[Finding]:
    return [
        Finding(
            f"broken local link: {link.raw_target}",
            f"Create the file at {target} or fix the link path.",
            link.line, link.column,
        )
        for link, target in _broken_links(skill, config, references=False)
    ]


def r_references_resolve(skill: Skill, config: "Config") -> list[Finding]:
    return [
        Finding(
            f"broken references link: {link.raw_target}",
            f"Create {target} in the skill directory or remove the link.",
            link.line, link.column,
        )
        for link, target in _broken_links(skill, config, references=True)
    ]


def r_skf_description_angle_brackets(skill: Skill, config: "Config") -> list[Finding]:
    if skill.frontmatter is None:
        return []
    value = skill.frontmatter.get("description")
    if not isinstance(value, str) or not js_trim(value):
        return []
    count = value.count("<") + value.count(">")
    if not count:
        return []
    return [Finding(
        f"description contains {count} angle bracket(s) ('<' or '>'); "
        "the Claude platform does not accept XML tags in a skill description",
        "Remove the angle brackets, or spell a placeholder without them (NAME, not <name>).",
    )]


RULES: tuple[Rule, ...] = (
    Rule("frontmatter.required", "SKILL.md must have valid YAML frontmatter.", "error", "frontmatter",
         r_frontmatter_required, fixable=True),
    Rule("frontmatter.name_required", "Frontmatter must include name.", "error", "frontmatter",
         r_name_required, fixable=True),
    Rule("frontmatter.description_required", "Frontmatter must include description.", "error", "frontmatter",
         r_description_required, fixable=True),
    Rule("frontmatter.name_matches_directory", "Frontmatter name must match skill directory slug.", "error",
         "frontmatter", r_name_matches_directory, fixable=True),
    Rule("frontmatter.name_slug_format", "Frontmatter name must match slug spec.", "error", "frontmatter",
         r_name_slug_format, fixable=True),
    Rule("frontmatter.name_max_length", "Frontmatter name must not exceed 64 characters.", "error",
         "frontmatter", r_name_max_length),
    Rule("frontmatter.field_order", "Frontmatter should list name before description.", "error",
         "frontmatter", r_field_order, fixable=True),
    Rule("frontmatter.unknown_fields",
         "Frontmatter should only contain spec-defined fields (name, description, license, compatibility, "
         "metadata, allowed-tools).", "warn", "frontmatter", r_unknown_fields),
    Rule("frontmatter.compatibility_max_length",
         "Compatibility field must not exceed 500 characters when provided.", "warn", "frontmatter",
         r_compatibility_max_length),
    Rule("frontmatter.metadata_string_values", "Metadata field must be a map of string keys to string values.",
         "warn", "frontmatter", r_metadata_string_values),
    Rule("frontmatter.allowed_tools_format", "allowed-tools field must be a space-delimited string.", "warn",
         "frontmatter", r_allowed_tools_format),
    Rule("description.non_empty", "Description must not be empty or whitespace-only.", "error", "description",
         r_description_non_empty),
    Rule("description.max_length", "Description must be within configured max length.", "error", "description",
         r_description_max_length),
    Rule("description.use_when_phrase", 'Description should include "Use when" phrasing.', "warn",
         "description", r_use_when_phrase, fixable=True),
    Rule("description.min_recommended_length", "Description should meet recommended minimum length.", "warn",
         "description", r_min_recommended_length, fixable=True),
    Rule("body.max_lines", "Body should stay within configured line limit.", "error", "body", r_body_max_lines),
    Rule("body.max_tokens", "Body should stay within configured token limit.", "warn", "body", r_body_max_tokens),
    Rule("file.trailing_newline_single", "File should end with exactly one trailing newline.", "warn", "file",
         r_trailing_newline, fixable=True),
    Rule("links.local_markdown_resolves", "Local markdown links should resolve.", "warn", "links",
         r_local_markdown_resolves),
    Rule("links.references_resolve", "references/* links should resolve within skill directory.", "warn", "links",
         r_references_resolve),
    Rule("duplicates.name", "Skills should have unique names (check only).", "warn", "file", None,
         cross_skill=True),
    Rule("duplicates.description", "Skills should have distinct descriptions (check only).", "warn", "file", None,
         cross_skill=True),
    Rule("skf.description_angle_brackets",
         "Description must hold no angle brackets: the Claude platform rejects XML tags there.", "error", None,
         r_skf_description_angle_brackets, profiles=("skf",)),
    Rule("skf.unreadable_path",
         "Every folder under a root must be readable: skf reports one it cannot read and goes on (1.2.0 stops).",
         "error", None, None, profiles=("skf",), cross_skill=True),
)
RULES_BY_ID = {rule.id: rule for rule in RULES}


def score_category(rule_id: str) -> str | None:
    rule = RULES_BY_ID.get(rule_id)
    if rule is not None:
        return rule.category
    for prefix in ("frontmatter", "description", "body", "links"):
        if rule_id.startswith(prefix + "."):
            return prefix
    return None if rule_id.startswith("skf.") else "file"


# ---------------------------------------------------------------------------
# 7. Config and engine
# ---------------------------------------------------------------------------


@dataclass
class Config:
    cwd: str
    roots: list[str]
    roots_abs: list[str]
    include: list[str]
    exclude: list[str]
    limits: dict
    rules: dict
    allowlist: list[str]
    output_format: str
    report_path: str | None
    fail_on_warning: bool
    strict: bool
    lenient: bool
    profile: str = "parity"
    skill_dir_name: str | None = None
    extra_known_fields: list[str] = field(default_factory=list)


_CONFIG_KEYS = ("roots", "include", "exclude", "limits", "rules", "allowlist", "plugins", "output")
_SKF_CONFIG_KEYS = _CONFIG_KEYS + ("frontmatter",)


def _is_string_list(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def read_config_file(path: str, profile: str = "parity") -> dict:
    """Read and validate a skill-check.config.json (same checks and messages as
    skill-check 1.2.0). The skf profile also reads `frontmatter.extraKnownFields`
    (from skill-check PR #5); 1.2.0, and so the parity profile, rejects that key."""
    if not os.path.exists(path):
        raise CliError(f"Config file not found: {path}")
    try:  # bytes that are not UTF-8 become U+FFFD, as Node's readFileSync(path, "utf8") reads them
        with open(path, "rb") as handle:
            data = json.loads(handle.read().decode("utf-8", "replace"))
    except (OSError, ValueError) as exc:
        raise CliError(f"Invalid JSON in {path}: {exc}") from None
    where = f" ({path})"
    if not isinstance(data, dict):
        raise CliError(f"Invalid config{where}: config must be an object")
    for key in data:
        if key not in (_SKF_CONFIG_KEYS if profile == "skf" else _CONFIG_KEYS):
            raise CliError(f'Invalid config{where}: unknown key "{key}"')
    for key in ("roots", "include", "exclude", "allowlist", "plugins"):
        if key in data and not _is_string_list(data[key]):
            raise CliError(f"Invalid config{where}: {key} must be string[]")
    if data.get("plugins"):
        raise CliError(f"Invalid config{where}: plugins are not supported (JavaScript plugins were not ported)")
    limits = data.get("limits")
    if limits is not None:
        if not isinstance(limits, dict):
            raise CliError(f"Invalid config{where}: limits must be an object")
        for key, value in limits.items():
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
                raise CliError(f"Invalid config{where}: limits.{key} must be a positive number")
    rules = data.get("rules")
    if rules is not None:
        if not isinstance(rules, dict):
            raise CliError(f"Invalid config{where}: rules must be an object")
        if any(value not in ("off", "warn", "error") for value in rules.values()):
            raise CliError(f"Invalid config{where}: rules values must be off|warn|error")
    output = data.get("output")
    if output is not None:
        if not isinstance(output, dict):
            raise CliError(f"Invalid config{where}: output must be an object")
        if "format" in output and output["format"] not in ("text", "json", "sarif", "html", "github"):
            raise CliError(f"Invalid config{where}: output.format must be text|json|sarif|html|github")
        if "reportPath" in output and not isinstance(output["reportPath"], str):
            raise CliError(f"Invalid config{where}: output.reportPath must be string")
    front = data.get("frontmatter")
    if front is not None:
        if not isinstance(front, dict) or set(front) - {"extraKnownFields"}:
            raise CliError(f"Invalid config{where}: frontmatter must be an object with extraKnownFields only")
        if "extraKnownFields" in front and not _is_string_list(front["extraKnownFields"]):
            raise CliError(f"Invalid config{where}: frontmatter.extraKnownFields must be string[]")
    return data


def _normalize_list(values: list[str] | None, fallback: list[str]) -> list[str]:
    if not values:
        return list(fallback)
    return [js_trim(v) for v in values if js_trim(v)]


def resolve_config(cwd: str, target: str | None, opts: argparse.Namespace) -> Config:
    if getattr(opts, "strict", False) and getattr(opts, "lenient", False):
        raise CliError("Cannot use --strict and --lenient together.")
    file_config: dict = {}
    if getattr(opts, "config", None):
        file_config = read_config_file(os.path.abspath(os.path.join(cwd, opts.config)),
                                       getattr(opts, "profile", None) or "parity")
    include = getattr(opts, "include", None) or file_config.get("include")
    exclude = getattr(opts, "exclude", None) or file_config.get("exclude")
    limits = dict(DEFAULT_LIMITS)
    limits.update(file_config.get("limits") or {})
    if getattr(opts, "max_body_lines", None) is not None:
        limits["maxBodyLines"] = opts.max_body_lines
    if getattr(opts, "max_description_chars", None) is not None:
        limits["maxDescriptionChars"] = opts.max_description_chars
    output = dict(file_config.get("output") or {})
    fmt = getattr(opts, "format", None) or output.get("format") or "text"
    if fmt not in FORMATS:
        raise CliError(f'Invalid format "{fmt}". Use json|sarif|text.')
    rules = dict(file_config.get("rules") or {})
    if getattr(opts, "lenient", False):
        rules["frontmatter.name_matches_directory"] = "off"
    roots = [target] if target else _normalize_list(file_config.get("roots"), ["."])
    include_list = _normalize_list(include, DEFAULT_INCLUDE)
    exclude_list = _normalize_list(exclude, DEFAULT_EXCLUDE)
    allowlist = list(file_config.get("allowlist") or [])
    check_globs(include_list, "include")
    check_globs(exclude_list, "exclude")
    check_globs(allowlist, "allowlist")
    extra = list((file_config.get("frontmatter") or {}).get("extraKnownFields") or [])
    extra += [f for f in (getattr(opts, "known_field", None) or []) if f]
    report_path = output.get("reportPath")
    return Config(
        cwd=cwd,
        roots=roots,
        roots_abs=[os.path.abspath(os.path.join(cwd, r)) for r in roots],
        include=include_list,
        exclude=exclude_list,
        limits=limits,
        rules=rules,
        allowlist=allowlist,
        output_format=fmt,
        # A lone surrogate (a JSON escape) is U+FFFD in the path, as Node encodes it.
        report_path=(os.path.abspath(os.path.join(cwd, _SURROGATE_RE.sub("\ufffd", report_path)))
                     if report_path else None),
        fail_on_warning=bool(getattr(opts, "fail_on_warning", False) or getattr(opts, "strict", False)),
        strict=bool(getattr(opts, "strict", False)),
        lenient=bool(getattr(opts, "lenient", False)),
        profile=getattr(opts, "profile", None) or "parity",
        skill_dir_name=getattr(opts, "skill_dir_name", None) or None,
        extra_known_fields=extra,
    )


def is_allowlisted(skill_id: str, allowlist: list[str]) -> bool:
    return any(pattern == skill_id or glob_match(skill_id, pattern) for pattern in allowlist)


def active_rules(profile: str) -> list[Rule]:
    return [rule for rule in RULES if profile in rule.profiles and not rule.cross_skill]


def make_diagnostic(rule_id: str, severity: str, finding: Finding, file: str) -> dict:
    diag = {
        "ruleId": rule_id,
        "severity": severity,
        "message": finding.message,
        "file": file,
        "line": finding.line if finding.line is not None else 1,
        "column": finding.column if finding.column is not None else 1,
    }
    if finding.suggestion is not None:
        diag["suggestion"] = finding.suggestion
    return diag


def run_engine(skills: list[Skill], config: Config) -> list[dict]:
    diagnostics: list[dict] = []
    for skill in skills:
        allowlisted = is_allowlisted(skill.id, config.allowlist)
        for rule in active_rules(config.profile):
            level = config.rules.get(rule.id) or rule.default_severity
            if level == "off":
                continue
            findings = rule.evaluate(skill, config) if rule.evaluate else []
            if not findings or allowlisted:
                continue
            for finding in findings:
                severity = finding.severity or ("error" if level == "error" else "warn")
                if config.strict and severity == "warn":
                    severity = "error"
                diagnostics.append(make_diagnostic(rule.id, severity, finding, skill.relative_path))
    diagnostics.sort(key=_diagnostic_order)
    return diagnostics


def _diagnostic_order(diag: dict) -> tuple:
    return (locale_key(diag["file"]), diag["line"], diag["column"], locale_key(diag["ruleId"]))


@dataclass
class Analysis:
    config: Config
    skills: list[Skill]
    diagnostics: list[dict]


def analyze(config: Config) -> Analysis:
    files, problems = discover_skill_files(config)
    skills = [build_skill(path, config) for path in files]
    diagnostics = run_engine(skills, config)
    level = config.rules.get("skf.unreadable_path") or "error"
    if problems and level != "off":
        for diag in problems:
            diag["severity"] = "error" if level == "error" or config.strict else "warn"
        diagnostics = sorted(diagnostics + problems, key=_diagnostic_order)
    return Analysis(config, skills, diagnostics)


def summarize(skill_count: int, diagnostics: list[dict]) -> dict:
    return {
        "skillCount": skill_count,
        "errorCount": sum(1 for d in diagnostics if d["severity"] == "error"),
        "warningCount": sum(1 for d in diagnostics if d["severity"] == "warn"),
    }


# ---------------------------------------------------------------------------
# 8. Duplicates, score, baseline
# ---------------------------------------------------------------------------


def _duplicate(rule_id: str, message: str, suggestion: str, skill: Skill) -> dict:
    return {
        "ruleId": rule_id,
        "severity": "warn",
        "message": message,
        "suggestion": suggestion,
        "file": skill.relative_path,
        "line": 1,
        "column": 1,
    }


def detect_duplicates(skills: list[Skill]) -> list[dict]:
    out: list[dict] = []
    by_name: dict[str, list[Skill]] = {}
    for skill in skills:
        if skill.frontmatter and js_truthy(skill.frontmatter.get("name")):
            by_name.setdefault(js_string(skill.frontmatter["name"]), []).append(skill)
    for name, group in by_name.items():
        if len(group) > 1:
            for skill in group:
                others = ", ".join(s.relative_path for s in group if s is not skill)
                out.append(_duplicate(
                    "duplicates.name", f'duplicate skill name "{name}" shared with: {others}',
                    "Ensure each skill has a unique name.", skill,
                ))
    by_desc: dict[str, list[Skill]] = {}
    for skill in skills:
        if skill.frontmatter and js_truthy(skill.frontmatter.get("description")):
            desc = js_trim(js_string(skill.frontmatter["description"])).lower()
            if js_len(desc) >= 20:
                by_desc.setdefault(desc, []).append(skill)
    for group in by_desc.values():
        if len(group) > 1:
            for skill in group:
                others = ", ".join(s.relative_path for s in group if s is not skill)
                out.append(_duplicate(
                    "duplicates.description", f"identical description shared with: {others}",
                    "Write distinct descriptions so agents can differentiate skills.", skill,
                ))
    return out


def compute_scores(skills: list[Skill], diagnostics: list[dict]) -> list[dict]:
    by_file: dict[str, list[dict]] = {}
    for diag in diagnostics:
        by_file.setdefault(diag["file"], []).append(diag)
    scores = []
    for skill in skills:
        penalties = dict.fromkeys(SCORE_WEIGHTS, 0.0)
        for diag in by_file.get(skill.relative_path, []):
            category = score_category(diag["ruleId"])
            if category is not None:
                penalties[category] += 1 if diag["severity"] == "error" else 0.5
        breakdown = {cat: js_round(max(0, w - penalties[cat] * w)) for cat, w in SCORE_WEIGHTS.items()}
        scores.append({
            "skillId": skill.id,
            "relativePath": skill.relative_path,
            "score": min(100, max(0, sum(breakdown.values()))),
            "breakdown": breakdown,
        })
    return scores


def _baseline_key(diag: dict) -> str:
    """`${file}|${ruleId}|${line}|${column}|${message}` as a JavaScript template builds it."""
    return "|".join(
        "undefined" if key not in diag else js_string(diag[key])
        for key in ("file", "ruleId", "line", "column", "message")
    )


def load_baseline(path: str) -> list[dict]:
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as exc:
        raise CliError(f"Cannot read baseline {path}: {exc}") from None
    if not isinstance(data, dict):
        raise CliError(f"Invalid baseline {path}: expected a JSON object with diagnostics[]")
    diagnostics = data.get("diagnostics")
    if diagnostics is None:
        return []
    if not isinstance(diagnostics, list) or not all(isinstance(d, dict) for d in diagnostics):
        raise CliError(f"Invalid baseline {path}: diagnostics must be an array of objects")
    return diagnostics


def diff_baseline(current: list[dict], baseline: list[dict]) -> dict:
    base_keys = {_baseline_key(d) for d in baseline}
    current_keys = {_baseline_key(d) for d in current}
    return {
        "new": sum(1 for d in current if _baseline_key(d) not in base_keys),
        "fixed": sum(1 for d in baseline if _baseline_key(d) not in current_keys),
        "unchanged": sum(1 for d in current if _baseline_key(d) in base_keys),
    }


# ---------------------------------------------------------------------------
# 9. --fix: surgical line edits, verified, written atomically
# ---------------------------------------------------------------------------

NAME_RULES = (
    "frontmatter.required", "frontmatter.name_required", "frontmatter.name_matches_directory",
    "frontmatter.name_slug_format",
)
DESCRIPTION_RULES = (
    "frontmatter.description_required", "description.use_when_phrase", "description.min_recommended_length",
)
FIX_ORDER = NAME_RULES + DESCRIPTION_RULES + ("frontmatter.field_order", "file.trailing_newline_single")
NEEDS_FIX_DESCRIPTION = "description changes need --fix-description (SKF descriptions are user-approved)"

_PLAIN_UNSAFE_START = set("-?:,[]{}#&*!|>'\"%@`")


def _resolves_to_string(text: str) -> bool:
    for first in {text[:1], ""}:
        for _, regexp in Yaml12CoreLoader.yaml_implicit_resolvers.get(first, []):
            if regexp.match(text):
                return False
    return True


def render_scalar(text: str) -> str:
    """A YAML scalar for `text`: plain when that reads back as the same string,
    else double-quoted (a JSON string is a valid YAML double-quoted scalar)."""
    plain_ok = (
        text != ""
        and text == text.strip(" ")
        and text[0] not in _PLAIN_UNSAFE_START
        and not re.search(r":(?:\s|$)|\s#|[\x00-\x1f\x7f\u0085  ﻿\ud800-\udfff]", text)
        and not text.startswith(("---", "..."))
        and _resolves_to_string(text)
    )
    if plain_ok:
        return text
    # A lone surrogate (from a YAML "\ud800" escape) goes back as that escape,
    # as the yaml package writes it, so the file stays valid UTF-8.
    return _js_json_quote(text)


def ensure_use_when(description: str) -> str:
    trimmed = js_trim(description)
    if not trimmed or USE_WHEN_RE.search(trimmed):
        return trimmed
    first = trimmed[0]
    if ord(first) > 0xFFFF:  # JavaScript's trimmed[0] is half a surrogate pair: unchanged
        return f"Use when {trimmed}"
    return f"Use when {first.lower()}{trimmed[1:]}"


def ensure_min_length(description: str, minimum: float) -> str:
    value = js_trim(description)
    while js_len(value) < minimum:
        value += DESCRIPTION_PADDING
    return value


def default_description(slug: str) -> str:
    return f"Use when {slug} should be selected for a task based on explicit user intent and clear context."


@dataclass
class _Line:
    text: str
    sep: str | None  # the line break after it, None when the line is new


class FrontmatterEditor:
    """The frontmatter block as lines, edited in place."""

    def __init__(self, content: str, raw_start: int, raw_end: int, eol: str):
        self.head, self.tail, self.eol = content[:raw_start], content[raw_end:], eol
        pieces = re.split(r"(\r?\n)", content[raw_start:raw_end])
        self.lines = [_Line(pieces[i], pieces[i + 1] if i + 1 < len(pieces) else None)
                      for i in range(0, len(pieces), 2)]

    def render(self) -> str:
        out = []
        for idx, line in enumerate(self.lines):
            out.append(line.text)
            if idx < len(self.lines) - 1:
                out.append(line.sep or self.eol)
        return self.head + "".join(out) + self.tail

    def entry(self, key: str) -> tuple[int, int] | None:
        """[start, end) of a top-level key's lines: its key line, then every
        indented or blank line up to the next column-0 line (trailing blanks out)."""
        key_re = re.compile(rf"^(?:{re.escape(key)}|\"{re.escape(key)}\"|'{re.escape(key)}')[ \t]*:(?:[ \t]|$)")
        for start, line in enumerate(self.lines):
            if key_re.match(line.text):
                end = start + 1
                while end < len(self.lines) and (self.lines[end].text == "" or self.lines[end].text[0] in " \t"):
                    end += 1
                while end > start + 1 and self.lines[end - 1].text.strip() == "":
                    end -= 1
                return start, end
        return None

    def set_scalar(self, key: str, value: str, insert_at: int = 0, keep_block: bool = False) -> bool:
        """Give `key` the string `value`; returns whether the text changed.
        With keep_block, a block scalar (| or >) keeps its header and gets
        the value as one indented line."""
        span = self.entry(key)
        if span is None:
            if all(line.text.strip() == "" for line in self.lines):
                self.lines = [_Line(f"{key}: {render_scalar(value)}", None)]
            else:
                self.lines.insert(min(insert_at, len(self.lines)), _Line(f"{key}: {render_scalar(value)}", None))
            return True
        start, end = span
        line = self.lines[start]
        key_part, _, rest = line.text.partition(":")
        new_text = None
        if end - start == 1:
            new_text = self._replace_inline_value(key_part, rest, value)
        if new_text is None:
            block = re.match(r"^[ \t]*([|>])([-+]?[1-9]?|[1-9]?[-+]?)[ \t]*(?:#.*)?$", rest)
            if keep_block and block and "\n" not in value and end - start > 1:
                indent = re.match(r"^[ \t]*", self.lines[start + 1].text).group(0) or "  "
                replacement = [_Line(line.text, line.sep), _Line(indent + value, self.lines[end - 1].sep)]
                self.lines[start:end] = replacement
                return True
            new_text = f"{key_part}: {render_scalar(value)}"
            sep = self.lines[end - 1].sep
            self.lines[start:end] = [_Line(new_text, sep)]
            return True
        changed = new_text != line.text
        self.lines[start] = _Line(new_text, line.sep)
        return changed

    @staticmethod
    def _replace_inline_value(key_part: str, rest: str, value: str) -> str | None:
        """The key line with a new one-line value, its comment kept; None when
        the old value is not a one-line plain or quoted scalar."""
        stripped = rest.lstrip(" \t")
        spacing = rest[: len(rest) - len(stripped)] or " "
        if not stripped or stripped.startswith("#"):
            comment = " " + stripped if stripped else ""
            return f"{key_part}:{spacing}{render_scalar(value)}{comment}"
        if stripped[0] in "|>[{&!*":
            return None
        if stripped[0] in "\"'":
            pattern = r'^"(?:[^"\\]|\\.)*"' if stripped[0] == '"' else r"^'(?:[^']|'')*'"
            match = re.match(pattern, stripped)
            if not match:
                return None
            after = stripped[match.end():]
        else:
            comment_at = re.search(r"[ \t]+#", stripped)
            after = stripped[comment_at.start():] if comment_at else ""
        if after.strip() and not re.match(r"^[ \t]+#", after):
            return None
        return f"{key_part}:{spacing}{render_scalar(value)}{after.rstrip()}"

    def move_to_top(self, key: str) -> bool:
        span = self.entry(key)
        if span is None or span[0] == 0:
            return False
        start, end = span
        block = self.lines[start:end]
        if block[-1].sep is None:
            block[-1] = _Line(block[-1].text, self.eol)
        del self.lines[start:end]
        if start == len(self.lines) and self.lines:
            self.lines[-1] = _Line(self.lines[-1].text, None)
        self.lines[0:0] = block
        return True


def _leaf_identity(item: Any) -> tuple:
    """What makes two YAML leaves the same data: type and value, NaN equal to
    NaN; an unhashable tagged value is compared by its text."""
    if isinstance(item, float) and math.isnan(item):
        return ("nan",)
    try:
        hash(item)
    except TypeError:
        return ("repr", type(item).__name__, repr(item))
    return (type(item).__name__, item)


def _same_data(first: Any, second: Any, limit: int | None = None) -> bool:
    """Whether two YAML values are the same data: the same leaves in the same
    lists and mappings, mapping keys in the same order, and the same sharing.
    The values are walked side by side and each list or mapping is paired
    with one partner for good (an isomorphism): one met again with its
    partner is not walked twice, so aliases and cycles, a braid included,
    cost one visit each, and one met with another partner is a difference
    (a ring of 7 lists is not a ring of 11, and String() can tell an alias
    to one from an alias to the other). With a limit, a walk that pairs more
    lists and mappings than that gives False."""
    forward: dict[int, int] = {}
    backward: dict[int, int] = {}
    stack = [(first, second)]
    while stack:
        a, b = stack.pop()
        a_box, b_box = isinstance(a, (dict, list)), isinstance(b, (dict, list))
        if not (a_box or b_box):
            if _leaf_identity(a) != _leaf_identity(b):
                return False
            continue
        if not (a_box and b_box) or isinstance(a, dict) != isinstance(b, dict) or len(a) != len(b):
            return False
        a_id, b_id = id(a), id(b)
        if a_id in forward or b_id in backward:
            if forward.get(a_id) != b_id or backward.get(b_id) != a_id:
                return False
            continue
        forward[a_id], backward[b_id] = b_id, a_id
        if limit is not None and len(forward) > limit:
            return False
        if isinstance(a, dict):
            if list(a) != list(b):
                return False
            stack.extend((a[key], b[key]) for key in reversed(list(a)))
        else:
            stack.extend(zip(reversed(a), reversed(b)))
    return True


@dataclass
class FixOutcome:
    content: str
    applied: dict[str, bool]
    reasons: dict[str, str]


def _fix_frontmatter(skill: Skill, content: str, rule_ids: set[str], config: Config,
                     fix_description: bool, outcome_reasons: dict[str, str]) -> tuple[str, set[str]]:
    """Apply the frontmatter group of fixes; returns (content, applied rule ids)."""
    eol = "\r\n" if "\r\n" in content else "\n"
    wanted_fm = rule_ids & set(NAME_RULES + DESCRIPTION_RULES + ("frontmatter.field_order",))
    desc_rules = wanted_fm & set(DESCRIPTION_RULES)
    if desc_rules and not fix_description:
        for rule_id in desc_rules:
            outcome_reasons[rule_id] = NEEDS_FIX_DESCRIPTION
        wanted_fm -= desc_rules
    if not wanted_fm:
        return content, set()

    def refuse(reason: str) -> tuple[str, set[str]]:
        for rule_id in wanted_fm:
            outcome_reasons.setdefault(rule_id, reason)
        return content, set()

    match = FRONTMATTER_RE.match(content)
    parsed = parse_frontmatter(content)
    applied: set[str] = set()
    if match is None:
        if content.startswith("﻿"):
            return refuse("the file starts with a byte order mark, which hides its frontmatter; remove it by hand")
        if content.startswith("---"):
            return refuse("the frontmatter block is not closed by a --- line; fix it by hand")
        lines = [f"name: {render_scalar(skill.slug)}"]
        if fix_description:
            lines.append(f"description: {render_scalar(default_description(skill.slug))}")
            applied |= wanted_fm & set(DESCRIPTION_RULES)
        body = content
        if body and not body.startswith("\n") and not body.startswith("\r\n"):
            body = eol + body
        new_content = "---" + eol + eol.join(lines) + eol + "---" + eol + body
        applied |= wanted_fm & set(NAME_RULES)
        expected_name, expected_desc = skill.slug, default_description(skill.slug) if fix_description else None
        before: dict = {}
    else:
        if parsed.error and parsed.error != "frontmatter must be a YAML object":
            return refuse("the frontmatter is not valid YAML; it is kept as is: fix it by hand")
        before = parsed.frontmatter if parsed.frontmatter is not None else {}
        if parsed.frontmatter is None:
            try:
                value = load_yaml(parsed.raw or "")
            except ValueError:
                value = "invalid"
            if value is not None:
                return refuse("the frontmatter is not a YAML mapping; it is kept as is: fix it by hand")
        editor = FrontmatterEditor(content, match.start(1), match.end(1), eol)
        expected_name = before.get("name")
        name_wanted = wanted_fm & set(NAME_RULES)
        if name_wanted:
            editor.set_scalar("name", skill.slug, insert_at=0)
            expected_name = skill.slug
            applied |= name_wanted
        expected_desc = before.get("description")
        if fix_description and (desc_rules or (applied and not js_truthy(before.get("description")))):
            current = before.get("description")
            description = js_trim(current) if isinstance(current, str) else ""
            if not description:
                description = default_description(skill.slug)
            if "description.use_when_phrase" in rule_ids:
                description = ensure_use_when(description)
            if "description.min_recommended_length" in rule_ids:
                description = ensure_min_length(description, config.limits["minDescriptionChars"])
            name_span = editor.entry("name")
            editor.set_scalar("description", description, insert_at=name_span[1] if name_span else 0,
                              keep_block=True)
            expected_desc = description
            applied |= desc_rules
        if "frontmatter.field_order" in wanted_fm:
            # skill-check's order: name, then description, then the rest as written.
            editor.move_to_top("description")
            if editor.move_to_top("name"):
                applied.add("frontmatter.field_order")
            elif editor.entry("name") is None:
                outcome_reasons["frontmatter.field_order"] = "no top-level name key to move; fix it by hand"
        new_content = editor.render()

    if new_content == content:
        return content, set()
    check = parse_frontmatter(new_content)
    ok = check.frontmatter is not None and check.body == (parsed.body if match else check.body)
    if ok:
        after = check.frontmatter
        # The two parses come from nearly the same text, so each list or
        # mapping pairs with its twin: more pairs than characters means the
        # edit changed what the aliases name.
        limit = len(content) + len(new_content)
        if not _same_data(after.get("name"), expected_name, limit):
            ok = False
        got_desc = after.get("description")
        if expected_desc is not before.get("description"):
            ok = ok and isinstance(got_desc, str) and js_trim(got_desc) == expected_desc
        elif not _same_data(got_desc, expected_desc, limit):
            ok = False
        rest_after = {k: v for k, v in after.items() if k not in ("name", "description")}
        rest_before = {k: v for k, v in before.items() if k not in ("name", "description")}
        if not _same_data(rest_after, rest_before, limit):
            ok = False
        if ok and "frontmatter.field_order" in applied:
            probe = Skill(**{**skill.__dict__, "frontmatter": check.frontmatter, "frontmatter_raw": check.raw})
            if _field_order_wrong(probe, config):
                applied.discard("frontmatter.field_order")
                outcome_reasons["frontmatter.field_order"] = "moving the name key did not fix the order"
    if not ok:
        return refuse("the edit could not be verified by parsing it back; the file is kept as is")
    return new_content, applied


def normalize_trailing_newline(content: str) -> str:
    eol = "\r\n" if "\r\n" in content else "\n"
    return re.sub(r"(?:\r?\n)+\Z", "", content) + eol


def fix_skill(skill: Skill, rule_ids: set[str], config: Config, fix_description: bool) -> FixOutcome:
    reasons: dict[str, str] = {}
    if not skill.utf8_valid:
        for rule_id in rule_ids:
            reasons[rule_id] = "the file is not valid UTF-8; it is kept as is"
        return FixOutcome(skill.content, dict.fromkeys(rule_ids, False), reasons)
    content, applied = _fix_frontmatter(skill, skill.content, rule_ids, config, fix_description, reasons)
    if "file.trailing_newline_single" in rule_ids:
        normalized = normalize_trailing_newline(content)
        if normalized != content:
            content = normalized
            applied.add("file.trailing_newline_single")
    for rule_id in rule_ids:
        if rule_id not in applied and rule_id not in reasons:
            reasons[rule_id] = "nothing to change"
    return FixOutcome(content, {r: r in applied for r in rule_ids}, reasons)


def _current_umask() -> int:
    mask = os.umask(0)
    os.umask(mask)
    return mask


class WriteRefused(Exception):
    """A write the port declines; the message is the reason given in fixes[]."""


# On POSIX the write is made relative to the folder's open descriptor, so a
# folder or file swapped for a symlink after the root check cannot redirect it.
_DIR_FD_WRITES = (
    not _IS_WINDOWS and hasattr(os, "O_DIRECTORY") and hasattr(os, "O_NOFOLLOW")
    and {os.open, os.rename, os.unlink, os.stat} <= os.supports_dir_fd
)
# O_PATH (Linux) opens a folder that can be searched but not read.
_O_PATH = getattr(os, "O_PATH", 0)
_PROC_FDS = "/proc/self/fd"
_FOLDER_CHANGED = "the folder changed while it was written; the file is kept as is"
_FILE_CHANGED = "the file was replaced while it was written; it is kept as is"
_FOLDER_READ_ONLY = "the folder is read-only; the file is kept as is"


class _WriteByPath(Exception):
    """The folder cannot be opened without read permission here: write by path."""


def _temp_name() -> str:
    """A temporary file's name: unpredictable, and the same length whatever
    the target's, so a name near the system's limit can still be written."""
    return f".skf-{os.urandom(6).hex()}.tmp"


def _write_all(fd: int, data: bytes) -> None:
    view = memoryview(data)
    while view:
        view = view[os.write(fd, view):]
    os.fsync(fd)


def _target_mode(stat_result: os.stat_result | None) -> int:
    if stat_result is None:
        return 0o666 & ~_current_umask()
    if not stat.S_ISREG(stat_result.st_mode):  # a link or a folder now stands at the checked path
        raise WriteRefused(_FILE_CHANGED)
    return stat.S_IMODE(stat_result.st_mode)


def _holds(fd: int, expected: bytes) -> bool:
    """Whether the regular file open as fd holds exactly the expected bytes."""
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        return False
    parts, size = [], 0
    while size <= len(expected):
        chunk = os.read(fd, max(len(expected) + 1 - size, 1 << 16))
        if not chunk:
            break
        parts.append(chunk)
        size += len(chunk)
    return b"".join(parts) == expected


def atomic_write_text(real_target: str, text: str, real_roots: list[str] | None = None,
                      expected: bytes | None = None) -> None:
    """Write text to real_target through a temporary file, fsync, then rename it
    over the target (SKF's atomic-write idiom).

    real_target is a path whose links the caller has already resolved and
    checked: it is not resolved again. With real_roots, the target must still
    lie inside one of them (a root may be the file itself). With expected,
    the file must still hold those bytes, the ones the new text was built
    from, just before the temporary file is made, or it is kept as is.

    On POSIX the folder is opened one part at a time from the file system
    root, never through a link, and where /proc is mounted the descriptor's
    own path must still be the folder; every later step (reading the file
    back without following a link, the temporary file, the rename, the
    clean-up) works relative to that descriptor. So a file or folder swapped
    for a symlink meanwhile cannot move the write. Where a folder can only be
    opened with read permission (no O_PATH) and has none, and on Windows, the
    write goes by path: the folder is checked again after the temporary file
    is made, but a folder swapped after that check can still take the write,
    and a temporary file the system will not remove can be left behind.

    The temporary file gets an unpredictable name and is created
    exclusively, so nothing planted beside the target can redirect the write,
    and it is removed when the write fails, unless the folder itself can no
    longer be written. The target's mode is copied, so
    the umask cannot change it; a new file gets 0o666 minus the umask.
    Raises WriteRefused with the reason when the folder is read-only or the
    folder or file changed.
    """
    data = text.encode("utf-8")
    if real_roots is not None and not any(_is_within(real_target, root) for root in real_roots):
        raise WriteRefused(_FOLDER_CHANGED)
    folder, name = os.path.split(real_target)
    if _DIR_FD_WRITES:
        try:
            _atomic_write_at(folder, name, data, expected)
            return
        except _WriteByPath:
            pass
    _atomic_write_by_path(folder, name, data, real_roots, expected)


def _open_folder(folder: str) -> int:
    """folder (a real path) opened one part at a time from the file system
    root, never through a link: a part swapped for a symlink fails the open."""
    flags = (_O_PATH or os.O_RDONLY) | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)
    fd = os.open(os.sep, flags)
    try:
        for part in folder.split(os.sep):
            if part:
                child = os.open(part, flags, dir_fd=fd)
                os.close(fd)
                fd = child
        # A folder moved while the parts were opened is no longer at its path.
        if os.path.isdir(_PROC_FDS) and os.readlink(f"{_PROC_FDS}/{fd}") != folder:
            raise WriteRefused(_FOLDER_CHANGED)
    except BaseException:
        os.close(fd)
        raise
    return fd


def _atomic_write_at(folder: str, name: str, data: bytes, expected: bytes | None) -> None:
    try:
        dir_fd = _open_folder(folder)
    except OSError as exc:
        if exc.errno in (errno.ELOOP, errno.ENOTDIR, errno.ENOENT):
            raise WriteRefused(_FOLDER_CHANGED) from exc
        if exc.errno == errno.EACCES and not _O_PATH:
            raise _WriteByPath from exc
        raise
    try:
        try:
            mode = _target_mode(os.stat(name, dir_fd=dir_fd, follow_symlinks=False))
        except FileNotFoundError:
            if expected is not None:
                raise WriteRefused(_FILE_CHANGED) from None
            mode = _target_mode(None)
        if expected is not None:
            try:  # O_NONBLOCK: a FIFO swapped in must not block the read
                fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0)
                             | getattr(os, "O_CLOEXEC", 0), dir_fd=dir_fd)
            except OSError as exc:
                raise WriteRefused(_FILE_CHANGED) from exc
            try:
                if not _holds(fd, expected):
                    raise WriteRefused(_FILE_CHANGED)
            finally:
                os.close(fd)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)
        for _ in range(100):
            tmp = _temp_name()
            try:
                fd = os.open(tmp, flags, 0o600, dir_fd=dir_fd)
                break
            except FileExistsError:
                continue
            except PermissionError as exc:
                raise WriteRefused(_FOLDER_READ_ONLY) from exc
        else:
            raise WriteRefused("no free temporary file name beside the file; it is kept as is")
        try:
            try:
                _write_all(fd, data)
                os.fchmod(fd, mode)
            finally:
                os.close(fd)
            os.rename(tmp, name, src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
        except BaseException:
            try:
                os.unlink(tmp, dir_fd=dir_fd)
            except OSError:
                pass
            raise
    finally:
        os.close(dir_fd)


def _atomic_write_by_path(folder: str, name: str, data: bytes, real_roots: list[str] | None,
                          expected: bytes | None) -> None:
    target = os.path.join(folder, name)
    try:
        before: os.stat_result | None = os.lstat(target)
    except FileNotFoundError:
        if expected is not None:
            raise WriteRefused(_FILE_CHANGED) from None
        before = None
    mode = _target_mode(before)
    if expected is not None:
        try:
            fd = os.open(target, os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
                         | getattr(os, "O_NONBLOCK", 0))
        except OSError as exc:
            raise WriteRefused(_FILE_CHANGED) from exc
        try:  # the file read back is the one checked (Windows has no O_NOFOLLOW to refuse a link)
            if not os.path.samestat(before, os.fstat(fd)) or not _holds(fd, expected):
                raise WriteRefused(_FILE_CHANGED)
        finally:
            os.close(fd)
    flags = (os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
             | getattr(os, "O_NOINHERIT", 0) | getattr(os, "O_CLOEXEC", 0))
    for _ in range(100):
        tmp = os.path.join(folder, _temp_name())
        try:
            fd = os.open(tmp, flags, 0o600)
            break
        except FileExistsError:
            continue
        except PermissionError as exc:
            raise WriteRefused(_FOLDER_READ_ONLY) from exc
    else:
        raise WriteRefused("no free temporary file name beside the file; it is kept as is")
    try:
        try:
            _write_all(fd, data)
        finally:
            os.close(fd)
        real_folder = os.path.realpath(os.path.dirname(tmp))
        if os.path.normcase(real_folder) != os.path.normcase(folder) or (
            real_roots is not None
            and not any(_is_within(os.path.join(real_folder, name), root) for root in real_roots)
        ):
            raise WriteRefused(_FOLDER_CHANGED)
        os.chmod(tmp, mode)
        deadline = time.monotonic() + _REPLACE_WAIT_SECONDS
        while True:
            try:
                os.replace(tmp, target)
                break
            except PermissionError:
                if not _IS_WINDOWS or time.monotonic() >= deadline:
                    raise
                time.sleep(0.05)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _is_within(path: str, root: str) -> bool:
    try:
        common = os.path.commonpath([path, root])
    except ValueError:  # another drive on Windows
        return False
    return os.path.normcase(common) == os.path.normcase(root)


def _write_refusal(skill: Skill, real_roots: list[str]) -> tuple[str | None, str]:
    """(why --fix must not write this skill's file, or None; its real path).
    A file is written only when its real path (links resolved) lies inside
    the real path of a scanned root, and only when it is writable. The real
    path returned is the one checked, and the one written."""
    real = os.path.realpath(skill.file_path)
    if not any(_is_within(real, root) for root in real_roots):
        return "its real path is outside the scanned root; the file is kept as is", real
    if not os.path.lexists(real):  # removed since it was read
        return _FILE_CHANGED, real
    if not os.access(real, os.W_OK):
        return "the file is read-only; it is kept as is", real
    return None, real


def _reread_skill(skill: Skill) -> tuple[Skill, bytes]:
    """The skill as its file reads now, and the bytes it was read from: 1.2.0
    reads the file again before it fixes it, so when two scanned paths lead
    to one file the second fix starts from what the first one wrote."""
    content, utf8_valid, raw_bytes = read_skill_bytes(skill.file_path)
    if content == skill.content:
        return skill, raw_bytes
    parsed = parse_frontmatter(content)
    return Skill(**{
        **skill.__dict__, "content": content, "body": parsed.body, "frontmatter": parsed.frontmatter,
        "frontmatter_raw": parsed.raw, "parse_error": parsed.error, "utf8_valid": utf8_valid,
    }), raw_bytes


def apply_fixes(analysis: Analysis, fix_description: bool) -> tuple[list[dict], list[str]]:
    by_file: dict[str, list[str]] = {}
    skills = {skill.relative_path: skill for skill in analysis.skills}
    for diag in analysis.diagnostics:
        rule = RULES_BY_ID.get(diag["ruleId"])
        if rule is None or not rule.fixable or diag["file"] not in skills:
            continue
        ids = by_file.setdefault(diag["file"], [])
        if diag["ruleId"] not in ids:
            ids.append(diag["ruleId"])
    fixes, updated = [], []
    real_roots = [os.path.realpath(root) for root in analysis.config.roots_abs]
    for rel, ids in by_file.items():
        try:
            skill, read_bytes = _reread_skill(skills[rel])
        except OSError as exc:
            outcome = FixOutcome("", dict.fromkeys(ids, False),
                                 dict.fromkeys(ids, f"read failed: {exc.strerror or exc}; the file is kept as is"))
        else:
            outcome = fix_skill(skill, set(ids), analysis.config, fix_description)
            if outcome.content != skill.content:
                refusal, real = _write_refusal(skill, real_roots)
                if refusal is None:
                    try:
                        atomic_write_text(real, outcome.content, real_roots, read_bytes)
                        updated.append(rel)
                    except WriteRefused as exc:
                        refusal = str(exc)
                    except OSError as exc:
                        refusal = f"write failed: {exc.strerror or exc}"
                if refusal is not None:
                    outcome.applied = dict.fromkeys(ids, False)
                    outcome.reasons = dict.fromkeys(ids, refusal)
        for rule_id in sorted(ids, key=FIX_ORDER.index):
            entry = {"ruleId": rule_id, "file": rel, "applied": outcome.applied[rule_id]}
            if not entry["applied"]:
                entry["reason"] = outcome.reasons.get(rule_id, "nothing to change")
            fixes.append(entry)
    return fixes, updated


# ---------------------------------------------------------------------------
# 10. Output formats
# ---------------------------------------------------------------------------


def skf_version() -> str:
    """The [bmod] version of SKF's record, bmod-skf/bmod.toml: the one beside this scripts folder (a checkout's, a
    plugin's or an agent's skills folder), else, when this scripts folder is an install's module root,
    <project>/_bmad/skf/scripts/, which `bmad setup skf` fills without the record, the first that gives one in the
    project's agent skills folders (<project>/.<agent>/skills/, by name), then in the home folder's, where
    `npx skills add -g` puts it; "unknown" without one."""
    try:
        import tomllib
    except ImportError:
        return "unknown"

    here = Path(__file__).resolve().parent
    records = [here.parent / "bmod.toml"]
    if here.parent.name == "skf" and here.parent.parent.name == "_bmad":
        # The folders skf-health-check-seen.py's skills_folders and record_version search, in the same order, written
        # out here since this script loads no sibling.
        project = here.parents[2]
        try:
            home = Path.home()
        except (RuntimeError, KeyError, OSError):
            home = None
        bases = [project]
        if home is not None:
            try:
                same = home.resolve() == project.resolve()
            except (OSError, RuntimeError):
                same = home == project
            if not same:
                bases.append(home)
        for base in bases:
            try:
                records += sorted(base.glob(".*/skills/bmod-skf/bmod.toml"))
            except OSError:
                continue
    for record in records:
        try:
            data = tomllib.loads(record.read_text(encoding="utf-8-sig")).get("bmod")
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError, RecursionError):
            continue
        version = data.get("version") if isinstance(data, dict) else None
        if isinstance(version, str) and version.strip() and version.strip() != "unknown":
            return version.strip()
    return "unknown"


def tool_block(profile: str) -> dict:
    return {"name": TOOL_NAME, "version": skf_version(), "parity": PARITY_TARGET, "profile": profile}


def to_json_text(data: Any) -> str:
    """JSON.stringify(data, null, 2) plus a newline. Like JSON.stringify, a lone
    surrogate (from a YAML "\\ud800" escape) is written as a \\udXXXX escape, so
    the output is always valid UTF-8."""
    text = join_surrogate_pairs(json.dumps(data, indent=2, ensure_ascii=False))
    return _SURROGATE_RE.sub(lambda m: f"\\u{ord(m.group()):04x}", text) + "\n"


# Characters a terminal acts on: C0 controls but tab, DEL, C1 controls, the
# bidirectional overrides and isolates, and lone surrogates.
_UNSAFE_TEXT_RE = re.compile("[\x00-\x08\x0a-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069\ud800-\udfff]")


def safe_text(text: str) -> str:
    """Text from a skill file, made safe to print: escape sequences cannot
    reach the terminal (\\x1b is printed as those four characters)."""
    text = join_surrogate_pairs(text)
    return _UNSAFE_TEXT_RE.sub(
        lambda m: f"\\x{ord(m.group()):02x}" if ord(m.group()) <= 0xFF else f"\\u{ord(m.group()):04x}", text
    )


def to_sarif(diagnostics: list[dict], profile: str) -> dict:
    rules: dict[str, dict] = {}
    for diag in diagnostics:
        rules.setdefault(diag["ruleId"], {"id": diag["ruleId"], "shortDescription": {"text": diag["ruleId"]}})
    return {
        "version": "2.1.0",
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "runs": [{
            "tool": {"driver": {
                "name": TOOL_NAME,
                "informationUri": "https://github.com/armelhbobdad/bmad-module-skill-forge",
                "version": skf_version(),
                "rules": list(rules.values()),
            }},
            "results": [{
                "ruleId": diag["ruleId"],
                "level": "error" if diag["severity"] == "error" else "warning",
                "message": {"text": diag["message"]},
                "locations": [{"physicalLocation": {
                    "artifactLocation": {"uri": diag["file"]},
                    "region": {"startLine": diag["line"], "startColumn": diag["column"]},
                }}],
            } for diag in diagnostics],
        }],
    }


def render_text(summary: dict, diagnostics: list[dict], scores: list[dict], fixes: list[dict],
                baseline: dict | None, profile: str) -> str:
    out = [f"SKF Skill Check (port of {PARITY_TARGET}, profile {profile})", ""]
    if fixes:
        done = sum(1 for f in fixes if f["applied"])
        out.append(f"Auto-fix: {done} of {len(fixes)} fixable finding(s) fixed")
        for fix in fixes:
            state = "fixed  " if fix["applied"] else "skipped"
            reason = f" ({safe_text(fix['reason'])})" if "reason" in fix else ""
            out.append(f"  {state} {safe_text(fix['file'])} {fix['ruleId']}{reason}")
        out.append("")
    # One header per file: the duplicates findings come after the sorted ones,
    # so group them under the file's first header (a stable sort keeps the
    # engine's order of files and each file's own order).
    first_seen: dict[str, int] = {}
    for index, diag in enumerate(diagnostics):
        first_seen.setdefault(diag["file"], index)
    current = None
    for diag in sorted(diagnostics, key=lambda d: first_seen[d["file"]]):
        if diag["file"] != current:
            current = diag["file"]
            out.append(safe_text(current))
        level = "ERR" if diag["severity"] == "error" else "WRN"
        out.append(f"  {diag['line']}:{diag['column']} {level} {diag['ruleId']} {safe_text(diag['message'])}")
        if "suggestion" in diag:
            out.append(f"      {safe_text(diag['suggestion'])}")
    if diagnostics:
        out.append("")
    for score in scores:
        parts = " ".join(f"{k} {v}" for k, v in score["breakdown"].items())
        out.append(f"Score {score['score']:>3}  {safe_text(score['relativePath'])}  ({parts})")
    if scores:
        overall = js_round(sum(s["score"] for s in scores) / len(scores))
        out.append(f"Overall score: {overall}")
    out.append(
        f"Skills: {summary['skillCount']}  Errors: {summary['errorCount']}  Warnings: {summary['warningCount']}"
    )
    if baseline is not None:
        out.append(f"Baseline: {baseline['fixed']} fixed {baseline['new']} new {baseline['unchanged']} unchanged")
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------------------
# 11. Commands
# ---------------------------------------------------------------------------


def require_roots(config: Config) -> None:
    """skf profile: a root that does not exist is an error (exit 2). 1.2.0, and
    so the parity profile, skips it silently and reports zero skills."""
    if config.profile != "skf":
        return
    for root, root_abs in zip(config.roots, config.roots_abs):
        if not os.path.exists(root_abs):
            raise CliError(f"Target not found: {root}")


def _js_str_escape(text: str) -> str:
    """Node's strEscape: the text in single quotes, or double quotes or
    backticks when that spares escaping a "'", with control characters (C1
    included), the quote, the backslash and a lone surrogate escaped."""
    quote = "'"
    if "'" in text:
        if '"' not in text:
            quote = '"'
        elif "`" not in text and "${" not in text:
            quote = "`"
    named = {"\b": "\\b", "\t": "\\t", "\n": "\\n", "\f": "\\f", "\r": "\\r", "\\": "\\\\", quote: "\\" + quote}
    out = []
    for ch in text:
        code = ord(ch)
        if ch in named:
            out.append(named[ch])
        elif code < 0x20 or 0x7F <= code <= 0x9F:
            out.append(f"\\x{code:02X}")
        elif 0xD800 <= code <= 0xDFFF:
            out.append(f"\\u{code:x}")
        else:
            out.append(ch)
    return quote + "".join(out) + quote


def _js_invalid_arg_text(value: str) -> str:
    """The "Received ..." text of Node's ERR_INVALID_ARG_VALUE for a string:
    util.inspect splits one longer than 76 UTF-16 units after each line
    break into quoted pieces joined by " +" and a new line, and the error
    keeps its first 128 units followed by "..." (half a surrogate pair cut
    there is written as U+FFFD). Each piece is then made safe to print."""
    pieces = [value]
    if js_len(value) > 76:
        pieces = [piece for piece in re.split("(?<=\n)", value) if piece]
    inspected = " +\n  ".join(_js_str_escape(piece) for piece in pieces)
    units = _utf16_units(inspected)
    if len(units) > 128:
        cut = join_surrogate_pairs(units[:128])
        if 0xD800 <= ord(cut[-1]) <= 0xDBFF:
            cut = cut[:-1] + "\ufffd"
        inspected = cut + "..."
    return "\n".join(safe_text(line) for line in inspected.split("\n"))


def _refuse_nul(path: str) -> None:
    """A NUL in a path given to Node's fs: it refuses the path before any call."""
    if "\0" in path:
        raise CliError("The argument 'path' must be a string, Uint8Array, or URL without null bytes. "
                       f"Received {_js_invalid_arg_text(path)}")


def check_report_path(config: Config) -> None:
    """skf profile: refuse an output.reportPath that resolves outside the
    current folder, directly or through a symlink (exit 2). It depends only
    on the config, so cmd_check runs it before any fix is written."""
    if config.profile != "skf" or not config.report_path:
        return
    _refuse_nul(os.path.dirname(config.report_path))
    _refuse_nul(config.report_path)
    if not _is_within(os.path.realpath(config.report_path), os.path.realpath(config.cwd)):
        raise CliError(
            f"output.reportPath resolves outside the current folder: "
            f"{safe_text(relative_path(config.cwd, config.report_path))} (skf profile)."
        )


def write_report(config: Config, text: str) -> None:
    """Write the report to output.reportPath. Like 1.2.0's mkdirSync and
    writeFileSync, it creates the folders of reportPath itself, never those
    of a symlink's target, and the parity profile follows a symlink planted
    there. The skf profile writes the report only inside the current folder."""
    report = config.report_path
    shown = safe_text(report)
    _refuse_nul(os.path.dirname(report))  # 1.2.0's mkdirSync(dirname) is given the folder first
    check_report_path(config)
    roots = [os.path.realpath(config.cwd)] if config.profile == "skf" else None
    _make_report_folders(os.path.dirname(report))
    _refuse_nul(report)  # then writeFileSync the whole path, once the folders are made
    try:
        real = os.path.realpath(report)
        try:  # what the path names, through its links as open() follows them (ELOOP for a loop)
            found: os.stat_result | None = os.stat(report)
        except FileNotFoundError:
            found = None
        if found is not None and stat.S_ISDIR(found.st_mode):
            if config.profile == "skf":
                raise CliError(f"Cannot write the report {shown}: it is a folder.")
            raise CliError(f"EISDIR: illegal operation on a directory, open '{shown}'")
        if found is not None and not stat.S_ISREG(found.st_mode):  # a device, a FIFO, a pipe as /dev/stdout
            raise CliError(f"Cannot write the report {shown}: it is not a regular file.")
        if found is None and not os.path.isdir(os.path.dirname(real)):  # a link to a folder that does not exist
            raise FileNotFoundError(errno.ENOENT, "No such file or directory")
        if found is not None:
            _open_report_for_writing(real, shown, config.profile)
        atomic_write_text(real, text, roots)
    except WriteRefused as exc:
        if str(exc) == _FOLDER_READ_ONLY and config.profile != "skf":
            raise CliError(f"EACCES: permission denied, open '{shown}'") from exc
        raise CliError(f"Cannot write the report {shown}: {exc}") from exc
    except OSError as exc:
        code = errno.errorcode.get(exc.errno or 0, "EIO")
        raise CliError(f"{code}: {_node_text(code, exc)}, open '{shown}'") from exc


def _open_report_for_writing(real: str, shown: str, profile: str) -> None:
    """Open the existing report for writing, as 1.2.0's writeFileSync does,
    without truncating it, so a refusal carries the system's own code
    (EACCES for a read-only file, EROFS on a read-only mount)."""
    try:
        fd = os.open(real, os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
                     | getattr(os, "O_BINARY", 0) | getattr(os, "O_CLOEXEC", 0))
    except PermissionError as exc:
        if profile == "skf":
            raise CliError(f"Cannot write the report {shown}: it is read-only.") from exc
        raise
    os.close(fd)


def _mkdirp(folder: str) -> int | None:
    """Node's MKDirpSync (mkdirSync with recursive: true): the errno it
    fails with, or None. A folder that cannot be made for another reason
    than EACCES, ENOSPC, ENOTDIR, EPERM or ENOENT is looked at: stat's own
    error is the answer (ELOOP for a link loop, EACCES behind a closed
    folder, ENOENT for a link to nothing), and EEXIST when it is no folder."""
    pending = [folder]
    while pending:
        path = pending.pop()
        try:
            os.mkdir(path)
            continue
        except OSError as exc:
            code = exc.errno
        if code in (errno.EACCES, errno.ENOSPC, errno.ENOTDIR, errno.EPERM):
            return code
        if code == errno.ENOENT:
            cut = max(path.rfind(os.sep), path.rfind(os.altsep) if os.altsep else -1)
            parent = path[:cut] if cut >= 0 else path
            if parent != path:
                pending += [path, parent]
                continue
            if pending:
                continue
            code = errno.EEXIST
        try:
            found = os.stat(path)
        except OSError as exc:
            return exc.errno
        if not stat.S_ISDIR(found.st_mode):
            return errno.ENOTDIR if code == errno.EEXIST and pending else errno.EEXIST
    return None


def _make_report_folders(folder: str) -> None:
    """The report's folders, made as Node's mkdirSync(folder, {recursive:
    true}) makes them, and its failure worded as Node words it, with the
    folder asked for."""
    failed = _mkdirp(folder)
    if failed is not None:
        code = errno.errorcode.get(failed, "EIO")
        text = _LIBUV_TEXTS.get(code) or os.strerror(failed).lower()
        raise CliError(f"{code}: {text}, mkdir '{safe_text(folder)}'")


def cmd_check(opts: argparse.Namespace) -> int:
    cwd = os.getcwd()
    config = resolve_config(cwd, opts.target, opts)
    require_roots(config)
    if config.output_format in ("json", "sarif"):
        check_report_path(config)
    if opts.fix_description and not opts.fix:
        raise CliError("--fix-description requires --fix.")
    analysis = analyze(config)
    fixes: list[dict] = []
    files_updated: list[str] = []
    if opts.fix:
        fixes, files_updated = apply_fixes(analysis, opts.fix_description)
        if files_updated:
            analysis = analyze(config)
    diagnostics = analysis.diagnostics + detect_duplicates(analysis.skills)
    summary = summarize(len(analysis.skills), diagnostics)
    scores = compute_scores(analysis.skills, diagnostics)
    baseline = None
    if opts.baseline:
        baseline = diff_baseline(diagnostics, load_baseline(os.path.abspath(os.path.join(cwd, opts.baseline))))
    if config.output_format == "json":
        data: dict[str, Any] = {
            "summary": summary,
            "diagnostics": diagnostics,
            "metadata": {
                "roots": config.roots, "include": config.include, "exclude": config.exclude,
                "format": config.output_format,
            },
            "scores": scores,
        }
        if baseline is not None:
            data["baseline"] = baseline
        data["fixes"] = fixes
        data["filesUpdated"] = files_updated
        data["tool"] = tool_block(config.profile)
        text = to_json_text(data)
    elif config.output_format == "sarif":
        text = to_json_text(to_sarif(diagnostics, config.profile))
    else:
        text = render_text(summary, diagnostics, scores, fixes, baseline, config.profile)
    if config.report_path and config.output_format in ("json", "sarif"):
        write_report(config, text)
    sys.stdout.write(text)
    if summary["errorCount"] > 0 or (config.fail_on_warning and summary["warningCount"] > 0):
        return 1
    return 0


def cmd_diff(opts: argparse.Namespace) -> int:
    cwd = os.getcwd()
    results = []
    configs = [resolve_config(cwd, target, opts) for target in (opts.a, opts.b)]
    for config in configs:
        require_roots(config)
    for config in configs:
        results.append(analyze(config).diagnostics)

    def key(diag: dict) -> str:
        return f"{diag['ruleId']}|{diag['message']}"

    keys_a, keys_b = {key(d) for d in results[0]}, {key(d) for d in results[1]}
    only_a = [d for d in results[0] if key(d) not in keys_b]
    only_b = [d for d in results[1] if key(d) not in keys_a]
    shared = [d for d in results[0] if key(d) in keys_b]
    if opts.format == "json":
        sys.stdout.write(to_json_text({
            "a": opts.a,
            "b": opts.b,
            "counts": {"onlyA": len(only_a), "onlyB": len(only_b), "shared": len(shared)},
            "onlyA": only_a,
            "onlyB": only_b,
            "shared": shared,
            "tool": tool_block(opts.profile or "parity"),
        }))
        return 0
    a, b = safe_text(opts.a), safe_text(opts.b)
    out = [
        f"Diff: {a} vs {b}",
        f"  Only in {a}: {len(only_a)} diagnostic(s)",
        f"  Only in {b}: {len(only_b)} diagnostic(s)",
        f"  Shared: {len(shared)} diagnostic(s)",
    ]
    for label, group in ((a, only_a), (b, only_b)):
        if group:
            out.append("")
            out.append(f"Only in {label}:")
            out.extend(
                f"  {'ERR' if d['severity'] == 'error' else 'WRN'} {d['ruleId']} {safe_text(d['message'])}" for d in group
            )
    sys.stdout.write("\n".join(out) + "\n")
    return 0


def _rule_json(rule: Rule) -> dict:
    return {
        "id": rule.id,
        "description": rule.description,
        "defaultSeverity": rule.default_severity,
        "category": rule.category,
        "fixable": rule.fixable,
        "profiles": list(rule.profiles),
        "crossSkill": rule.cross_skill,
    }


def cmd_rules(opts: argparse.Namespace) -> int:
    profile = opts.profile or "parity"
    # One rule set per profile, the same in text and JSON: parity lists and
    # finds the 20 core rules 1.2.0's `rules` knows (not the two duplicates
    # checks); skf lists and finds all of its rules, cross-skill ones included.
    listed = [r for r in RULES if profile in r.profiles and (profile == "skf" or not r.cross_skill)]
    if opts.rule_id:
        rule = {r.id: r for r in listed}.get(opts.rule_id)
        if rule is None:
            sys.stderr.write(f"Unknown rule: {opts.rule_id}\n")
            return 2
        if opts.format == "json":
            sys.stdout.write(to_json_text(_rule_json(rule)))
            return 0
        sys.stdout.write(
            f"{rule.id}\n  Severity : {rule.default_severity}\n  Fixable  : {'yes' if rule.fixable else 'no'}\n"
            f"  {rule.description}\n"
        )
        return 0
    if opts.format == "json":
        sys.stdout.write(to_json_text({"rules": [_rule_json(r) for r in listed], "tool": tool_block(profile)}))
        return 0
    lines = ["Built-in rules:\n"]
    for rule in listed:
        lines.append(f"  {rule.id} ({rule.default_severity}){' [fixable]' if rule.fixable else ''}")
        lines.append(f"    {rule.description}")
    sys.stdout.write("\n".join(lines) + "\n")
    return 0


# ---------------------------------------------------------------------------
# 12. Command line
# ---------------------------------------------------------------------------

COMMANDS = ("check", "diff", "rules")


def _positive_number(value: str) -> float | int:
    """skill-check's parseNumber: JavaScript Number(), finite and above 0."""
    text = js_trim(value)
    try:
        if text == "":
            number: float = 0.0
        elif re.match(r"^0[xX][0-9a-fA-F]+$", text):
            number = int(text[2:], 16)
        elif re.match(r"^0[oO][0-7]+$", text):
            number = int(text[2:], 8)
        elif re.match(r"^0[bB][01]+$", text):
            number = int(text[2:], 2)
        elif re.match(r"^[-+]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][-+]?[0-9]+)?$", text):
            number = float(text)
        else:
            raise ValueError
    except ValueError:
        number = math.nan
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError(f'Expected a positive number, got "{value}".')
    return int(number) if float(number).is_integer() else number


def _comma_list(values: list[str] | None) -> list[str] | None:
    if not values:
        return None
    out = [part.strip() for value in values for part in value.split(",")]
    return [part for part in out if part] or None


class _Parser(argparse.ArgumentParser):
    def error(self, message: str):  # usage errors exit 2, message on stderr
        self.print_usage(sys.stderr)
        raise CliError(f"{self.prog}: error: {message}")


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(
        prog="skf-skill-check.py",
        description="SKF Skill Check: a Python port of skill-check 1.2.0 (lint, score and fix SKILL.md files).",
        allow_abbrev=False,
    )
    sub = parser.add_subparsers(dest="command", required=True, parser_class=_Parser)

    def common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--profile", choices=PROFILES, default="parity",
                       help="parity (default) reproduces skill-check 1.2.0; skf fixes its quirks")
        p.add_argument("--config", help="skill-check.config.json to read (no config file is read without it)")
        p.add_argument("--no-security-scan", action="store_true",
                       help="accepted for skill-check compatibility; no effect (this port runs no security scan)")
        p.add_argument("--skip-security", action="store_true", help="the same as --no-security-scan")

    check = sub.add_parser("check", help="validate, score and optionally fix skills", allow_abbrev=False)
    check.add_argument("target", nargs="?", help="a skill folder, a SKILL.md, or a folder of skills")
    common(check)
    check.add_argument("--format", choices=FORMATS)
    check.add_argument("--fix", action="store_true", help="apply safe line edits for fixable findings")
    check.add_argument("--fix-description", action="store_true",
                       help="with --fix, also rewrite description (use_when_phrase, min length, missing)")
    check.add_argument("--skill-dir-name", help="the skill's folder name, for name_matches_directory")
    check.add_argument("--known-field", action="append", default=[], help="an extra known frontmatter field")
    check.add_argument("--strict", action="store_true", help="treat warnings as errors")
    check.add_argument("--lenient", action="store_true", help="turn frontmatter.name_matches_directory off")
    check.add_argument("--fail-on-warning", action="store_true", help="exit 1 when any warning is reported")
    check.add_argument("--max-body-lines", type=_positive_number)
    check.add_argument("--max-description-chars", type=_positive_number)
    check.add_argument("--include", action="append", help="include glob(s), comma-separated; replace the defaults")
    check.add_argument("--exclude", action="append", help="exclude glob(s), comma-separated; replace the defaults")
    check.add_argument("--baseline", help="a previous JSON report to count new, fixed and unchanged findings")
    check.set_defaults(func=cmd_check)

    diff = sub.add_parser("diff", help="compare the diagnostics of two skill folders", allow_abbrev=False)
    diff.add_argument("a")
    diff.add_argument("b")
    common(diff)
    diff.add_argument("--format", choices=("text", "json"), default="text")
    diff.set_defaults(func=cmd_diff)

    rules = sub.add_parser("rules", help="list the rules or show one", allow_abbrev=False)
    rules.add_argument("rule_id", nargs="?")
    rules.add_argument("--profile", choices=PROFILES, default="parity")
    rules.add_argument("--format", choices=("text", "json"), default="text")
    rules.set_defaults(func=cmd_rules)
    return parser


def normalize_argv(argv: list[str]) -> list[str]:
    """skill-check's root form: no arguments or leading options mean `check .`,
    a leading path means `check <path>`."""
    if not argv:
        return ["check", "."]
    first = argv[0]
    if first in COMMANDS or first in ("-h", "--help"):
        return argv
    if first.startswith("-"):
        return ["check", ".", *argv]
    return ["check", *argv]


def _node_argv(arg: str) -> str:
    """An argument as Node's process.argv holds it: bytes that are not UTF-8
    (which Python keeps as surrogate escapes) become U+FFFD, one for each
    maximal invalid sequence, as Node's decoder counts them."""
    def replace(match: re.Match) -> str:
        run = match.group()
        if all("\udc80" <= ch <= "\udcff" for ch in run):
            return run.encode("utf-8", "surrogateescape").decode("utf-8", "replace")
        return "\ufffd" * len(run)

    return _SURROGATE_RUN_RE.sub(replace, arg) if _SURROGATE_RE.search(arg) else arg


def _check_skill_dir_name(args: list[str]) -> None:
    """--skill-dir-name becomes the name --fix writes: refuse one that is not
    valid UTF-8 rather than write U+FFFD into the file."""
    for index, arg in enumerate(args):
        value = None
        if arg == "--skill-dir-name" and index + 1 < len(args):
            value = args[index + 1]
        elif arg.startswith("--skill-dir-name="):
            value = arg.split("=", 1)[1]
        if value is not None and _SURROGATE_RE.search(value):
            raise CliError("--skill-dir-name must be valid UTF-8.")


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    try:
        _check_skill_dir_name(args)
        args = [_node_argv(arg) for arg in args]
        opts = build_parser().parse_args(normalize_argv(args))
        if getattr(opts, "command", None) == "check":
            opts.include = _comma_list(opts.include)
            opts.exclude = _comma_list(opts.exclude)
        return opts.func(opts)
    except CliError as exc:
        sys.stderr.write(f"{exc}\n")
        return 2
    except SystemExit as exc:  # --help
        return int(exc.code or 0) if isinstance(exc.code, int) else 2
    except Exception as exc:  # noqa: BLE001 (an internal error is exit 2, never a traceback on stdout)
        sys.stderr.write(f"skf-skill-check: internal error: {exc.__class__.__name__}: {exc}\n")
        return 2


def _force_utf8(*streams) -> None:
    """Reconfigure stdout and stderr to UTF-8 with LF line ends, keeping each
    stream's error handler (as the sibling helpers do). A Windows pipe is
    otherwise cp1252, which cannot print every path or name, and CRLF."""
    for stream in streams:
        if hasattr(stream, "reconfigure"):
            errors = getattr(stream, "errors", None)
            if errors is None:
                stream.reconfigure(encoding="utf-8", newline="\n")
            else:
                stream.reconfigure(encoding="utf-8", errors=errors, newline="\n")


if __name__ == "__main__":
    _force_utf8(sys.stdout, sys.stderr)
    sys.exit(main())
