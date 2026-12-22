#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""The signature comparator, in shadow: a script compares each documented signature with the extracted one, beside
the judges, and changes nothing they decided. report.md §4c runs it last, once no step of the run starts a judge
any more.

  run    the signature plan, the extraction and the judges' saved results -> {forge_version}/signature-shadow-{run_id}.json
         and the report's `## Signature Comparator (shadow)` section

Usage:
  uv run compare-signatures.py run --plan FILE --extraction FILE --source-root DIR --run-id ID \\
      --results FILE [--results FILE ...] --report FILE --output FILE

It decides plain functions in Python, TypeScript and JavaScript files. Each documented form gets one cell:
`bothMatch`, `bothMismatch`, `judgeOnly` (only the judge reports a mismatch), `scriptOnly` (only the script),
`judgeUnsure` (the script decided, and a judge result lists the name in `undecided`: no agreement) or `undecided`
with one code of CODES. A judge reports a mismatch for a form when a saved result has one for it (score-signatures.py's
_form_index), at any severity; silence is a match.

The script lists what it can read, and everything else is `undecided`: it never adds a rule to
signature-comparison-rules.md, and never decides on text it reads only in part.
- A usage is one call read whole as it is written, an assignment and `await` (or `new`) before it allowed: one
  statement, and no comment with anything after it, since a comment may say what the text beside it means. JavaScript
  has no type arguments, so `f(a < b, c > (d))` there passes two comparisons, which are no values.
- A call's argument is a value: a name, a number, a string, a call or `new` of a name, a function, an object or an array
  (_Reader.value; _py_value for Python). An array that holds only names (`[options]`) may mark optional arguments, so it
  is none. A TS/JS usage that writes a type or a `?` is read as a parameter list.
- A documented parameter is a name with its marks, a type and a default, each read whole (_Reader.parameter; Python's own
  grammar with _py_type and _py_value). The source's list is read when the extraction, a reader of its own, records the
  same parameters.
- Two types match when both are read whole and score-signatures.py matches them, or when they are one text. They are a
  mismatch only when both hold nothing but names of KINDS and are of two kinds, none of which takes the other: text,
  number, bytes, list, tuple, set, mapping, nothing, and in TS/JS truth value, bigint and symbol (in Python a truth value
  is a number). A name the source file binds itself is not the builtin, but one it imports from typing as itself.
- Two types written apart that score-signatures.py matches (a name with or without its path, `List` for `list`,
  `Array<T>` for `T[]`) match only while the source file binds none of their names itself and a path before typing's
  spelling of a builtin is typing's: which declaration an import or a path reaches is not followed. A string written
  with other blanks on the two sides is no match either, since the scorer drops the blanks.
- A function defined more than once outside a class or a function (under `if` and `else`, `try` and `except`), or
  bound there again by an assignment or an import (`f = wrap(f)`), is an overload: the extraction records one of them.
- Any other `mismatch` is a fact of two lists read whole: a count, a name, an order or an optionality.

It compares for BUDGET seconds at most, each file's bindings and declarations read once: a form not reached by then is
`undecided` (`out-of-time`), so the script ends on its own where a timeout cannot stop it (SIGTERM blocked).

The file: {"schema_version", "run_id", "comparator", "rules", "counts", "forms": [[key, kind, cell(, code)]], "items":
[each form where either side says mismatch, an undecided one the judge calls a mismatch included (with the script's code
and why), and each judgeUnsure form, `judge` the rule left open and `judge_issue` the mismatch reported all the same]}.
`key` is the first 16 hex digits of the SHA-256 of the form text, the extracted declaration and the file extension;
`rules` the first 12 of the SHA-256 of signature-comparison-rules.md, signature-judge.md and the prompt line
coverage-check.md §2 gives each subagent judge (PROMPT), with LF line ends whatever the checkout wrote. Other text a
judge reads is not counted: the last sentence §2 puts in that line's place when an old answer is still there, the
`violations[]` a judge sent again gets, the sentence a host with no subagents follows to compare in the main thread
(which never reads the prompt line), the binding that names the judge's file (the two files are counted by their paths
here), and the files they send a judge to (inventory-contract.md, validate-inventory.py's form_citations), which say how
a form is recorded and which the plan has already read. An edit to those keeps the count going. `comparator` is
COMPARATOR, which counts from the pull request that put the script into report.md (no run wrote a file before it) and
is raised whenever an answer of the table test changes. Two files are added up only when both are equal, so an edit to
any of the three texts, or a changed answer, starts a new count. One key can be `undecided` in one run and decided in
another: a Python file is read only by a Python that knows its syntax, and `uv` picks the Python. The skill's name and
version are the two parent folders of the file, never written in it. The file, its keys, its codes and the section are
internal: their shape may change in any release.

It builds everything in memory, then writes the file and the report, both or neither: each whole to a new `.skf-tmp`
file beside it, and only then do both replace their targets. The shadow file of an earlier run of the same id keeps a
second name meanwhile (a hard link, or a copy), so it is only ever replaced, and it is put back when the report cannot
be. Both keep the modes they had. It writes nothing once the process that started it has ended: a `uv` that was killed
leaves the run going on without the script, and only the instant between that check and the two renames is left (Windows
gives no orphan another parent, so there the check finds nothing). A value of a wrong type in any field of a form, a
plan's check, an extraction row or a judge result's `undecided` ends no run: it touches its own form alone. It writes
nothing else, appends the section to the report or replaces its own earlier section, and changes no score, gap, verdict,
warning or exit code of the run. stdout is {"status": "ok", "forms": N, "output": FILE}, with no verdict or count per
cell. Any error exits 1 with one line on stderr, the report as it was, naming no folder of this machine (_error_line).
Among them: other than one `--results` per batch of the plan, a result that leaves out a file of its batch
(score-signatures.py's plan_left_out), or no judge result for a planned check, so a judge left out never reads as
agreement.

It loads score-signatures.py beside it by path, writing no bytecode, and takes from it exactly the names in IMPORTED,
so it reads forms and types as the scorer does: load_results, plan_left_out, _form_index, _form_text, _parameters,
_parameter_difference, _type_key, _types_match (the design's list), and TS_JS_EXTENSIONS, LOWERCASE_TYPES,
TYPE_NAME_RE, ELLIPSES, _group, _split, _source_lines, _extension, _path, _compact, _states_return and
_gives_usage. It changes none of them."""
from __future__ import annotations

import argparse
import ast
import collections
import contextlib
import functools
import hashlib
import importlib.util
import io
import json
import os
import re
import secrets
import shutil
import stat
import sys
import time
import tokenize
import unicodedata
import warnings
from pathlib import Path
from types import SimpleNamespace

sys.dont_write_bytecode = True

COMPARATOR = 1
HEADING = "## Signature Comparator (shadow)"
CELLS = ("bothMatch", "bothMismatch", "judgeOnly", "scriptOnly", "judgeUnsure", "undecided")
# the undecided codes, in the order they are checked; the list is closed and the table test holds one row for each
CODES = ("method", "out-of-time", "no-declaration", "language", "class", "no-parameter-list", "overload",
         "unreadable-form", "annotated-const", "component", "destructured", "framework-default", "shared-text", "type-name",
         "call-or-signature")
IMPORTED = ("load_results", "plan_left_out", "_form_index", "_form_text", "_parameters", "_parameter_difference",
            "_type_key", "_types_match", "TS_JS_EXTENSIONS", "LOWERCASE_TYPES", "TYPE_NAME_RE", "ELLIPSES", "_group", "_split",
            "_source_lines", "_extension", "_path", "_compact", "_states_return", "_gives_usage")
BUDGET = 30                                     # seconds of comparing, after which every form left is `out-of-time`
PARENT = os.getppid()                           # the process that started the script, `uv` in a run
HERE = Path(__file__).resolve().parent
RULES_FILES = (HERE.parent / "references" / "signature-comparison-rules.md",
               HERE.parent / "references" / "signature-judge.md")
PROMPT_FILE = HERE.parent / "references" / "coverage-check.md"
PROMPT = re.compile(r"^```\n(Read \{skill-root\}/\{signatureJudgeFile\} and follow it\.[^\n]*)\n```$", re.M)
PY = frozenset({".py", ".pyi"})
JS = frozenset({".js", ".jsx", ".mjs", ".cjs"})
ANNOTATED_CONST = re.compile(r"(?:export\s+)?(?:default\s+)?const\s+[\w$]+\s*:")
FRAMEWORK = re.compile(r"(?:\w+\.)*(?:Field|Option|Argument|Query|Path|Body|Header|Cookie|Form|File|Depends|Security)"
                       r"\s*\(")
# The builtin types two of which are a mismatch, by language, each with its kind: no type of one kind takes a type of
# another. A pair of one kind is left open (an `int` for a `float` is a valid call, `undefined` one for `void`), and so is
# each name that is not here: one that takes others (`Any`, `object`, `Iterable`, `Record`), one that holds values
# (`Literal`), one a file often gives another meaning (`Path`, `Date`), and `Promise`, which no rule speaks of.
KINDS = {"py": {"str": "text", "bool": "number", "int": "number", "float": "number", "complex": "number",
                "bytes": "bytes", "bytearray": "bytes", "memoryview": "bytes", "list": "list", "tuple": "tuple",
                "set": "set", "frozenset": "set", "dict": "mapping", "None": "nothing"},
         "ts": {"string": "text", "number": "number", "bigint": "bigint", "boolean": "truth value", "symbol": "symbol",
                "Array": "list", "ReadonlyArray": "list", "Map": "mapping", "undefined": "nothing", "null": "nothing",
                "void": "nothing"}}
GENERIC = frozenset({"list", "dict", "tuple", "set", "frozenset", "type"})      # Python's builtins that take `[...]`
# What declares the name after it in a TS/JS file, though a `<`, a `(` or a `.` follows the name.
DECLARES = frozenset({"class", "interface", "type", "function", "namespace", "module"})
# A name wherever a type writes one, with its path and its last part: `models.User` is `User`.
LAST_PART = re.compile(r"(?:[A-Za-z_$][\w$]*\.)*([A-Za-z_$][\w$]*)")
# What two types may write differently and still match: each stands for a builtin or a union of them.
SPELLINGS = {"py": frozenset({"List", "Dict", "Tuple", "Set", "FrozenSet", "Type", "Optional", "Union"}) | GENERIC,
             "ts": frozenset({"Array", "ReadonlyArray"})}
TYPING = frozenset({"typing", "typing_extensions", "builtins"})
STRING = re.compile(r"""'(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*"|`(?:[^`\\]|\\.)*`""", re.S)
# A comment of a TS/JS file, or a string, which may hold what looks like one. A `//` comment ends where JS ends a line.
COMMENT = re.compile(r"""('(?:[^'\\\n]|\\.)*'|"(?:[^"\\\n]|\\.)*"|`(?:[^`\\]|\\.)*`)|//[^\n\r\u2028\u2029]*|/\*.*?\*/""",
                     re.S)
# The blanks of TS/JS, its white space and its line ends: `\s` takes more (`\x1c`, `\x85`), which JS reads as no blank.
BLANKS = "\t\n\v\f\r \u00a0\u1680" + "".join(map(chr, range(0x2000, 0x200b))) + "\u2028\u2029\u202f\u205f\u3000\ufeff"
# The tokens _Reader reads. A comment, a regular expression, a template that holds another one and any other sign match
# none, so the text is not read.
TOKEN = re.compile(f"[{BLANKS}]*" r"""(?:(?P<text>'(?:[^'\\\n]|\\.)*'|"(?:[^"\\\n]|\\.)*"|"""
                   r"""`(?:[^`\\$]|\\.|\$(?!\{)|\$\{[^`{}]*\})*`)"""
                   r"""|(?P<number>(?:0[xXoObB][0-9a-fA-F_]+|(?:[0-9][0-9_]*(?:\.[0-9]+)?|\.[0-9]+)"""
                   r"""(?:[eE][-+]?[0-9]+)?)n?)"""
                   r"""|(?P<name>[A-Za-z_$][\w$]*)|(?P<sign>=>|\.{3}|…|[][(){}<>,:;=?|&.+*!%-]|/(?![/*])))""")
INSIDE = re.compile(r"""(?:[^{}'"]|'[^'\n]*'|"[^"\n]*")*""")     # the braces of an import or export
QUOTED = re.compile(r''''[^'\n]*'|"[^"\n]*"''')
DECLARED = (r"(?m)^{indent}(?:export\s+)?(?:default\s+)?(?:declare\s+)?(?:async\s+)?(?:def|function)\s+"
            r"{name}(?![\w$])")                          # a function's declaration, at the start of a line
PAIRS = {"(": ")", "[": "]", "{": "}"}
CONSTANTS = frozenset({"true", "false", "null", "undefined"})
TYPE_WORDS = frozenset({"string", "number", "boolean", "bigint", "symbol", "object", "any", "unknown", "never", "void"})
RESERVED = frozenset({
    "async", "await", "break", "case", "catch", "class", "const", "continue", "debugger", "default", "delete", "do",
    "else", "enum", "export", "extends", "finally", "for", "function", "if", "import", "in", "instanceof", "let", "new",
    "return", "static", "super", "switch", "throw", "try", "typeof", "var", "while", "with", "yield"})
NO_WORD = RESERVED | CONSTANTS | {"this"}                 # none of them names anything
NO_VALUE = NO_WORD | TYPE_WORDS

ss = None


def _load() -> SimpleNamespace:
    """score-signatures.py beside this script, as the names in IMPORTED alone."""
    global ss
    if ss is None:
        path = HERE / "score-signatures.py"
        spec = importlib.util.spec_from_file_location("skf_score_signatures_for_comparator", path)
        if spec is None or spec.loader is None or not path.is_file():
            raise ImportError(f"score-signatures.py not found beside {Path(__file__).name}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        missing = [name for name in IMPORTED if not hasattr(module, name)]
        if missing:
            raise ImportError(f"score-signatures.py has no {', '.join(missing)}")
        ss = SimpleNamespace(**{name: getattr(module, name) for name in IMPORTED})
    return ss


# ---- what the script can read: TypeScript and JavaScript


class _Unread(Exception):
    """The text holds something that is on no list of _Reader."""


class _Reader:
    """TS/JS text read token by token by the closed grammar below: a call's values, a parameter list and its types.
    Each method reads one thing and steps past it, or raises _Unread at the first token that has no place in it."""

    def __init__(self, text: str, ext: str = ""):
        self.text, self.ext, self.end, self.table = text, ext, 0, True    # `table`: a `/` may join a union's members
        self.step()

    def step(self) -> None:
        m = TOKEN.match(self.text, self.end)
        self.kind, self.word, self.start = (m.lastgroup, m[m.lastgroup], m.start(m.lastgroup)) if m else (
            "unread" if self.text[self.end:].strip(BLANKS) else "end", "", self.end)
        if self.kind == "name" and not self.word.replace("$", "_").isidentifier():
            self.kind, self.word = "unread", ""         # `path²`: `\w` takes a footnote's digit, the language does not
        self.end = m.end() if m else self.end

    def take(self, word: str) -> bool:
        if self.word != word:
            return False
        self.step()
        return True

    def need(self, word: str) -> None:
        if not self.take(word):
            raise _Unread

    def of(self, kind: str) -> str:
        """The word of a token of `kind`, which must come next."""
        word = self.word
        if self.kind != kind:
            raise _Unread
        self.step()
        return word

    def attempt(self, read, *args):
        """What `read` gives, or None, back where it began, when it cannot read the text."""
        before = self.kind, self.word, self.start, self.end
        try:
            return read(*args)
        except _Unread:
            self.kind, self.word, self.start, self.end = before
            return None

    def items(self, close: str, read, trailing: bool = True) -> list:
        """What `read` gives for each item up to `close`, a comma between two; `trailing` lets one stand at the end."""
        out = []
        while not self.take(close):
            out.append(read())
            if not self.take(","):
                self.need(close)
                break
            if not trailing and self.word == close:
                raise _Unread
        return out

    def balanced(self, close: str) -> None:
        """Past the `close` of a pair whose inside is not looked at, but for its brackets and strings."""
        stack = [close]
        while stack:
            if self.kind in ("end", "unread") or self.take("/"):
                raise _Unread
            if self.word in PAIRS:
                stack.append(PAIRS[self.word])
            elif self.word in PAIRS.values() and self.word != stack.pop():
                raise _Unread
            self.step()

    def dotted(self, barred: frozenset) -> str:
        """A name, with the names after its dots; the first is none of `barred`."""
        first = self.of("name")
        if first in barred:
            raise _Unread
        last = first
        while self.take("."):
            last = self.of("name")
        return last

    # -- values: what an argument or a default may be

    def value(self) -> str:
        """One value: "name" for a name, dotted or not, else "value"."""
        if self.kind in ("text", "number"):
            self.step()
        elif self.take("-"):
            self.of("number")
        elif self.take("{"):
            self.items("}", self.member_of_object)
        elif self.take("["):
            held = self.items("]", self.element, trailing=False)
            if held and set(held[:-1]) <= {"name"} and held[-1] != "value":
                raise _Unread                           # `[options]`, `[a, ...rest]`: arguments that may be left out
        elif self.take("new"):
            self.dotted(RESERVED | CONSTANTS | TYPE_WORDS)
            self.type_arguments()
            if self.take("("):
                self.items(")", self.argument)
        elif self.word in ("(", "async", "function"):
            self.function()
        elif self.word in CONSTANTS:
            self.step()
        elif self.attempt(self.short_arrow) is None:
            this = self.word == "this"
            self.dotted(RESERVED | TYPE_WORDS)
            called = self.attempt(self.called)
            return "name" if called is None and not this else "value"
        return "value"

    def given(self) -> None:
        """What stands after an `=` or a `:`: a value, and `[name]` too, which marks nothing there."""
        if self.take("["):
            self.items("]", self.element)
        else:
            self.value()

    def called(self) -> bool:
        self.type_arguments()
        self.need("(")
        self.items(")", self.argument)
        return True

    def type_arguments(self) -> None:
        """Those of a call. JavaScript has none: `f(a < b, c > (d))` passes two comparisons there."""
        if self.take("<") and (self.ext in JS or not self.items(">", self.type)):
            raise _Unread

    def before_call(self) -> bool:
        """What may stand before a call, an assignment and then `await` or `new`; whether `await` does."""
        self.attempt(self.target)
        return self.take("await") or self.take("new") and False

    def target(self) -> None:
        """`const x =`, `{ a, b: c } =` or `[a, b] =`: a default in it could hold a call that is not looked at."""
        self.take("const") or self.take("let") or self.take("var")
        if self.word in ("{", "["):
            close = PAIRS[self.word]
            self.step()
            self.items(close, self.bound_name)
        elif self.of("name") in NO_WORD:
            raise _Unread
        self.need("=")

    def bound_name(self) -> None:
        self.take("...")
        self.of("name")
        if self.take(":"):
            self.of("name")

    def argument(self) -> str:
        """An argument of a call inside a value, whose count nothing rests on: a spread is let through."""
        self.take("...")
        return self.value()

    def element(self) -> str:
        return "spread" if self.take("...") and self.value() else self.value()

    def member_of_object(self) -> None:
        if self.take("..."):
            self.value()
            return
        if self.take("["):
            self.value()
            self.need("]")
        elif self.kind == "name":
            word = self.of("name")
            if self.word in (",", "}") and word not in NO_VALUE:       # `{ title }`
                return
        elif self.kind in ("text", "number"):
            self.step()
        else:
            raise _Unread
        self.need(":")
        self.given()

    def short_arrow(self) -> bool:
        """`x => x.id`"""
        if self.of("name") in NO_WORD:
            raise _Unread
        self.need("=>")
        self.body()
        return True

    def function(self) -> None:
        table, self.table = self.table, False           # a value's types are the language's: `string / 1` is none
        try:
            self.function_body()
        finally:
            self.table = table

    def function_body(self) -> None:
        self.take("async")
        if self.take("function"):
            self.take("*")
            if self.kind == "name":
                self.step()
            self.parameters()
            self.need("{")
            self.balanced("}")
        elif self.attempt(self.short_arrow) is None:
            self.parameters()
            self.need("=>")
            self.body()

    def parameters(self) -> None:
        self.need("(")
        self.items(")", self.declared)
        if self.take(":"):
            self.type()

    def body(self) -> None:
        if self.take("{"):
            self.balanced("}")
        elif self.attempt(lambda: self.given() or True) is None:
            self.need("(")
            self.value()
            self.need(")")

    # -- a parameter list and its types

    def parameter(self) -> tuple[str, bool, str, bool]:
        """(name, whether a `?` or a default marks it optional, type), as score-signatures.py's _parameters gives
        them, and whether it writes what no call does: a type or a `?`."""
        begin, mark = self.start, self.word
        if self.take("…") or self.take("...") and self.word in (",", ")"):
            return mark, False, "", False
        if self.word in ("{", "[") and mark != "...":
            close = PAIRS[self.word]
            self.step()
            self.balanced(close)
        elif self.of("name") in RESERVED | CONSTANTS | {"void"}:
            raise _Unread
        name, typ = self.text[begin:self.start], ""
        optional = asked = self.take("?")
        if name == "...this" or name == "this" and asked:
            raise _Unread
        if self.take(":"):
            at = self.start
            self.type()
            typ = self.text[at:self.start]
        if not optional and self.take("="):
            optional = True
            self.given()
        return ss._compact(name), optional, ss._compact(typ), asked or bool(typ)

    def declared(self) -> None:
        """A parameter of a function inside a value or a type, which leaves none out."""
        if self.parameter()[0] in ss.ELLIPSES:
            raise _Unread

    def type(self) -> bool:
        """One type; whether score-signatures.py's _type_key reads it: a union of names with their type arguments,
        literals, objects, tuples and arrays of them. It splits any other (a function's, `A & B`, `keyof A`, `A['b']`) in
        the wrong place, so such a type is compared only as written."""
        if self.attempt(self.function_type):
            return False
        self.take("|")
        plain = self.union_member()
        while self.take("|") or self.table and self.take("/"):     # a table writes `string / null`
            plain = self.union_member() and plain
        return plain

    def union_member(self) -> bool:
        plain, keyword = True, self.word in TYPE_WORDS | CONSTANTS
        if self.take("readonly"):
            plain = self.union_member()
            if not self.text[:self.start].rstrip().endswith("]"):
                raise _Unread                           # it stands before an array or a tuple only
            return plain
        if self.take("keyof"):
            self.union_member()
            return False
        if self.take("typeof"):
            self.dotted(RESERVED | CONSTANTS | TYPE_WORDS)
            return False
        if self.take("("):
            plain = self.type()
            self.need(")")
        elif self.take("{"):
            while not self.take("}"):
                if self.member_of_type() == "mapped":   # `{ [K in T]: U }` holds that member alone
                    self.take(";")
                    self.need("}")
                    break
                if not (self.take(";") or self.take(",")):
                    self.need("}")
                    break
        elif self.take("["):
            self.items("]", self.tuple_member, trailing=False)
        elif self.kind in ("text", "number"):
            self.step()
        elif self.take("-"):
            self.of("number")
        elif keyword:
            self.step()                                 # `null.a` is no type
        else:
            self.dotted(RESERVED | {"this"})
            if self.take("<"):
                held = self.items(">", self.type)
                if not held:
                    raise _Unread
                plain = all(held)
        while self.take("["):
            if not self.take("]"):
                if keyword:
                    raise _Unread                       # `string[b]` is no type of the language
                self.type()
                self.need("]")
                plain = False
        if self.take("&"):
            self.union_member()
            plain = False
        return plain

    def function_type(self) -> bool:
        self.take("new")
        self.need("(")
        self.items(")", self.declared)
        self.need("=>")
        self.type()
        return True

    def member_of_type(self) -> str:
        """`x?: T`, `[key: string]: T`, `[K in T]: U`, `run(a: A): T` or `(a: A): T`; "mapped" for the third."""
        self.attempt(self.readonly)
        kind = "member"
        if self.take("["):
            if self.of("name") in NO_WORD:
                raise _Unread
            kind = "index" if self.take(":") else self.need("in") or "mapped"
            self.type()
            self.need("]")
            if kind == "index" and self.word == "?":
                raise _Unread                           # an index signature is never optional
        elif self.kind in ("name", "text", "number"):
            self.step()
        elif self.word != "(":
            raise _Unread
        self.take("?")
        if self.take("("):
            self.items(")", self.declared)
        self.need(":")
        self.type()
        return kind

    def readonly(self) -> None:
        self.need("readonly")
        if self.word in (":", "?"):
            raise _Unread                               # a member of that name

    def tuple_member(self) -> None:
        self.take("...")
        self.attempt(self.label)
        self.type()
        self.take("?")

    def label(self) -> None:
        self.of("name")
        self.take("?")
        self.need(":")


def _ts_read(text: str, read, ext: str = "") -> object | None:
    """What `read` gives for the whole of `text`, None when some of it is on no list."""
    reader = _Reader(text, ext)
    got = reader.attempt(read, reader)
    return got if reader.kind == "end" else None


# ---- what the script can read: Python, whose own grammar says where each thing ends


def _dotted(node) -> bool:
    while isinstance(node, ast.Attribute):
        node = node.value
    return isinstance(node, ast.Name)


def _last(node) -> str:
    """The last part of a dotted name."""
    return getattr(node, "attr", getattr(node, "id", ""))


def _py_value(node, given: bool = False) -> bool:
    """Whether an argument is a value on the list: a literal, a name, a call of a name, a lambda, or a list, tuple, set
    or dict of such values. A list of names alone (`[options]`) may mark arguments that may be left out, but not after a
    `=` (`given`)."""
    if isinstance(node, ast.UnaryOp):
        return isinstance(node.op, ast.USub) and isinstance(node.operand, ast.Constant)
    if isinstance(node, (ast.Tuple, ast.Set, ast.List)):
        *first, last = node.elts or [None]
        names = all(_dotted(e) for e in first) and (_dotted(last) or isinstance(last, ast.Starred))
        return all(_py_value(e.value if isinstance(e, ast.Starred) else e) for e in node.elts) and not (
            names and not given and isinstance(node, ast.List))
    return isinstance(node, (ast.Constant, ast.JoinedStr, ast.Lambda, ast.Dict)) or _dotted(node) or (
        isinstance(node, ast.Call) and _dotted(node.func))


def _py_type(node) -> bool:
    """Whether an annotation is a type on the list: names with their type arguments, `None`, a quoted type, and unions
    of them (`|`, or the `/` a table writes)."""
    if isinstance(node, ast.Constant):
        return node.value is None or isinstance(node.value, str) and "/" not in node.value and _plain(node.value, ".py")
    if isinstance(node, ast.BinOp):
        return isinstance(node.op, (ast.BitOr, ast.Div)) and _py_type(node.left) and _py_type(node.right)
    if not isinstance(node, ast.Subscript):
        return _dotted(node)
    base = _last(node.value)
    if not _dotted(node.value) or base in ss.LOWERCASE_TYPES[".py"] - GENERIC:
        return False                                    # `str[b]` is no type of the language
    held = node.slice.elts if isinstance(node.slice, ast.Tuple) else [node.slice]
    if base == "Literal":
        return bool(held) and all(_py_value(e) for e in held)
    return bool(held) and all(
        all(_py_type(x) for x in e.elts) if isinstance(e, ast.List) else
        _py_type(e) or isinstance(e, ast.Constant) and e.value is Ellipsis for e in held)


def _py_parse(text: str, mode: str = "exec"):
    """The tree of Python text, None when it is none."""
    try:
        with warnings.catch_warnings():                 # an invalid escape (`"\d"`) warns on Python 3.12 and later
            warnings.simplefilter("ignore")
            return ast.parse(text, mode=mode).body
    except (SyntaxError, ValueError, MemoryError, RecursionError):
        return None


def _py_comments(text: str) -> list[bool] | None:
    """For each comment of Python text, whether anything but blanks comes after it; None when the text is no tokens."""
    out = []
    try:
        for token in tokenize.generate_tokens(io.StringIO(text).readline):
            if out and token.string.strip():
                out[-1] = True
            if token.type == tokenize.COMMENT:          # Python ends it at `\n` or `\r` only; a reader may end it sooner
                out.append(len(token.string.splitlines()) > 1)
    except (tokenize.TokenError, SyntaxError):
        return None
    return out


def _py_expression(text: str):
    """The expression Python text is, None when it is none, holds a comment (a newline would end it inside the type), or
    closes a bracket it did not open (`A) | (B`)."""
    node = _py_parse(f"({text}\n)", "eval")
    return node if node and (node.lineno, node.col_offset) != (1, 0) and _py_comments(text) == [] else None


def _py_def(head: str) -> ast.FunctionDef | None:
    """The function that `head`, a `def` up to its colon, declares, None when it holds more than that: the `pass`
    written after it must be its only statement and end the text, so no comment or colon of `head` hides some of it."""
    text = re.sub(r"\r\n?", "\n", head) + ": pass"
    body = _py_parse(text) or [None]
    fn, lines = body[0], text.split("\n")
    whole = isinstance(fn, ast.FunctionDef) and [type(n) for n in fn.body] == [ast.Pass]
    return fn if whole and (fn.end_lineno, fn.end_col_offset) == (len(lines), len(lines[-1].encode())) else None


def _py_statement(text: str):
    """The one statement Python text is, read as it is written. None when it holds more than one, or a comment with
    anything after it: the tree shows no comment, and one may say what the text beside it means."""
    body, comments = _py_parse(text), _py_comments(text)
    return body[0] if body and len(body) == 1 and comments is not None and not any(comments) else None


def _py_parameter(item: str) -> tuple[str, bool] | None:
    """(name with its stars, whether a default marks it optional) of one item of a documented list."""
    if item in ss.ELLIPSES:
        return item, False
    fn = _py_def(f"def f({item})") if _py_comments(item) == [] else None     # a comment could hide some of the list
    if not fn or fn.returns:
        return None
    a = fn.args
    held = [*a.args, *filter(None, (a.vararg, a.kwarg))]
    if len(held) != 1 or held[0].annotation and not _py_type(held[0].annotation) or not all(
            _py_value(d, True) for d in a.defaults):
        return None
    return ("*" if a.vararg else "**" if a.kwarg else "") + held[0].arg, bool(a.defaults)


# ---- both languages


def _plain(text: str, ext: str) -> bool:
    """Whether score-signatures.py's _type_key reads this type as the language does."""
    if ext not in PY:
        return bool(_ts_read(text, _Reader.type))
    return _py_type(_py_expression(text))


def _list_read(text: str, ext: str) -> list[dict] | None:
    """The parameters of a documented list (the text between its parentheses), as score-signatures.py's _parameters
    gives them, None when some item is not read whole or the two readings differ."""
    params = ss._parameters(f"({text})", ext)
    if ext not in PY:
        got = _ts_read(f"({text})", lambda r: r.need("(") or r.items(")", r.parameter))
        same = got is not None and [g[:3] for g in got] == [
            (p["name"], p["optional"], p["type"]) for p in params or ()]
        return params if same else None
    items = [item.strip() for item in ss._split(text, ",", ext)]
    if items[-1] == "":                                 # no item at all, or the comma after the last
        items.pop()
    got = [_py_parameter(item) for item in items if item not in ("*", "/")]
    if params is None or got != [(p["name"], p["optional"]) for p in params]:
        return None
    # the order of the markers is Python's to say: `*, ` alone, or a `/` with nothing before it, is no list
    names = [item if item in ("*", "/") else f"_{n}" if item in ss.ELLIPSES else _py_parameter(item)[0]
             for n, item in enumerate(items)]
    return params if _py_def(f"def f({', '.join(names)})") else None


def _source_read(decl: dict, sig: str, ext: str) -> list[dict] | None:
    """The source's own parameters, None unless the extraction, which reads the syntax tree, records the same ones. It
    leaves out TypeScript's `this`, and writes the `self` of a Python method, which is no plain function."""
    own, recorded = ss._parameters(sig, ext), decl["params"]
    if own is None or not isinstance(recorded, list) or not all(isinstance(p, dict) for p in recorded):
        return None
    recorded = [p for p in recorded if p.get("name") not in ("*", "/")]
    taken = [p for p in own if not p["receiver"]]
    same = [ss._compact(str(p.get("name"))) for p in recorded] == [p["name"] for p in taken] and all(
        ("type" not in r or ss._compact(r["type"] or "") == p["type"])
        and ("optional" not in r or bool(r["optional"]) == (p["optional"] or p["variadic"]))
        for r, p in zip(recorded, taken))
    return own if same else None


@functools.lru_cache(maxsize=512)
def _py_binds(text: str) -> SimpleNamespace | None:
    """What the names of a Python file mean, None when this Python cannot parse it. `bound`: each name it binds (`*` for
    a star import), but one it imports from typing or the builtins as itself; `renamed`: those it binds to something
    else, by an assignment or an import `as` another name, a type variable and what a function binds for itself aside;
    `typing`: those that stand for one of the modules of TYPING; `defined`: how often each name is bound outside a class
    or a function, by a `def`, an assignment that gives it a value or an import, both branches of an `if` or a `try`
    counted."""
    body = _py_parse(text)
    if body is None:
        return None
    bound, renamed, aside, typing, own = set(), set(), set(), set(), set()
    for node in ast.walk(ast.Module(body, [])):         # a node comes before those inside it
        if isinstance(node, ast.Import):
            typing |= {a.asname for a in node.names if a.name in TYPING and a.asname}     # TYPING itself is known
        elif isinstance(node, ast.ImportFrom) and node.module in TYPING and not node.level:
            own |= {id(a) for a in node.names if a.asname in (None, a.name) and a.name != "*"}
        if isinstance(node, ast.alias):
            if id(node) not in own:
                bound.add(node.asname or node.name.split(".")[0])
            if node.asname != node.name.split(".")[-1] and id(node) not in aside:
                renamed.add(node.asname)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            bound.add(node.id)
            if id(node) not in aside:
                renamed.add(node.id)
        elif isinstance(getattr(node, "name", None), str):
            bound.add(node.name)                        # a class, a function, a type variable of `def f[T]`
        elif isinstance(node, ast.Assign) and isinstance(node.value, ast.Call) and _last(
                node.value.func) in ("TypeVar", "ParamSpec", "TypeVarTuple"):
            aside |= {id(t) for t in node.targets}
        elif isinstance(node, ast.AnnAssign) and node.value is None:
            aside.add(id(node.target))                  # `x: int` gives `x` no value
        elif isinstance(node, ast.Global):
            renamed.update(node.names)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            aside |= {id(n) for n in ast.walk(node)}
    defined, todo = collections.Counter(), list(body)
    while todo:
        node = todo.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            defined[node.name] += 1
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            defined.update(a.asname or a.name.split(".")[0] for a in node.names)
        elif not isinstance(node, (ast.ClassDef, ast.expr)):
            todo += ast.iter_child_nodes(node)
            if isinstance(node, (ast.Assign, ast.AugAssign)) or isinstance(node, ast.AnnAssign) and node.value:
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]       # `f = wrap(f)`
                defined.update(n.id for target in targets for n in ast.walk(target)
                               if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store))
    return SimpleNamespace(bound=bound, renamed=renamed, typing=typing, defined=defined)


@functools.lru_cache(maxsize=512)
def _ts_texts(text: str) -> tuple[str, str]:
    """A TS/JS file as it is written, and without its comments, any of which could stand inside a binding. A regular
    expression may look like a comment, so a name is looked for in both."""
    return text, COMMENT.sub(lambda m: m[1] or " ", text)


def _ts_binds(name: str, text: str, how: str) -> bool:
    """Whether the file binds `name`: in any way ("builtin", for a name of KINDS), to something else ("renamed": an
    alias, an import or export `as` it), or as a type or an import of its own ("declared")."""
    return name in _ts_bound(text)[how]


@functools.lru_cache(maxsize=512)
def _ts_bound(text: str) -> dict[str, set[str]]:
    """Each name _ts_binds finds in a file, by how, from one reading of it however many names its forms hold. Every
    pattern is tried at every place (a lookahead), and each way an import's clause may be read (`import type A, {`) is
    a pattern of its own, so no name hides behind another its pattern took first. Inside the braces of an import or
    export, whose names may be quoted, a quoted text holds no name."""
    found = {"builtin": {n for n in ("Array", "ReadonlyArray", "Map") if any(     # any other name of KINDS is a word
        m[2] not in ("<", ".", "(") or m[1] in DECLARES                            # of the language
        for m in re.finditer(rf"(?:\b(\w+)\s+)?(?<![\w$]){n}(?![\w$])\s*(.?)", text))},
        "renamed": set(), "declared": set()}

    def every(how: str, pattern: str) -> None:
        found[how].update(m[1] for m in re.finditer(f"(?={pattern})", text))

    every("renamed", r"\btype\s+([\w$]+)\s*[<=]")
    every("renamed", r"\bimport\s+([\w$]+)\s*=")         # `import type N =` is `type N =`, found at its `type`
    # `type` too: "renamed" finds `type N =` only, not `opaque type N: B = T;`, `declare type N;` or `{ type N }`
    every("declared", r"\b(?:class|interface|type|enum|namespace|module)\s+([\w$]+)")
    for clause in (r"\s*", r"\s*type\b\s*", r"\s*[\w$]+\s*,\s*", r"\s*type\b\s*[\w$]+\s*,\s*"):
        every("renamed", rf"\b(?:import|export)\b{clause}\*\s*as\s+([\w$]+)")
        every("declared", rf"\bimport\b{clause}\*\s*as\s+([\w$]+)")
        every("declared", rf"\bimport\b{clause}([\w$]+)")
        for m in re.finditer(rf"(?=\b(import|export)\b{clause}\{{())", text):
            braces = QUOTED.sub(lambda q: "#" * len(q[0]), text[m.end(2):INSIDE.match(text, m.end(2)).end()])
            found["renamed"].update(re.findall(r"(?=\bas\s+([\w$]+))", braces))
            if m[1] == "import":
                found["declared"].update(re.findall(r"[\w$]+", braces))
    return found


def _rebound(names: set[str], text: str, ext: str, how: str) -> str:
    """Why one of `names` may be another type than it says in the source file, "" when none is (`how`: _ts_binds)."""
    if ext in PY:
        binds = _py_binds(text)
        if binds is None:
            return "Python %d.%d cannot parse the source file" % sys.version_info[:2]
        found = names & (binds.renamed if how == "renamed" else binds.bound) or (
            names if how != "renamed" and "*" in binds.bound else set())
    else:
        found = {n for n in names if any(_ts_binds(n, t, how) for t in _ts_texts(text))}
    return f"the source file binds `{min(found)}` itself" if found else ""


def _no_builtin(names: set[str], text: str, ext: str) -> str:
    """Why one of `names`, each with its path, is not the builtin it is spelled as, "" when none says so: a path before
    one of SPELLINGS is typing's, or the name is another module's (`ast.Dict`)."""
    binds = _py_binds(text) if ext in PY else None
    known = TYPING | (binds.typing if binds else set())
    for name in sorted(names):
        path, _, last = name.rpartition(".")
        if path and last in SPELLINGS["py" if ext in PY else "ts"] and (path not in known or ext not in PY):
            return f"`{name}` is no builtin"
    return ""


def _spelled_apart(documented: str, source: str, text: str, ext: str) -> str:
    """Why two types that match but are not written alike may still be two, "" when nothing says so. A name matches with
    or without its path, `List` matches `list` and `Array<T>` `T[]`: only while the source file binds none of these
    names itself. Which declaration an import or a path reaches is not followed, so such a name is left open."""
    one, two = ({m[0] for m in LAST_PART.finditer(t)} for t in (documented, source))
    builtin = SPELLINGS["py" if ext in PY else "ts"]
    odd = {n for n in one ^ two if n.rpartition(".")[2] in builtin} | {
        n for x in one for y in two if x != y and ss._types_match(ss._type_key(x, ext), ss._type_key(y, ext))
        for n in (x, y)}                                # both on both sides may still change places
    return _no_builtin(odd, text, ext) or _rebound(odd & builtin, text, ext, "builtin") or _rebound(
        {n.rpartition(".")[2] for n in odd} - builtin, text, ext, "declared")


def _blanks_differ(typ: str, raw: str) -> bool:
    """Whether a string of the type is written with other blanks elsewhere in `raw`, the texts as they are written: the
    scorer's reading of a type drops them, and `Literal["a, b"]` is not `Literal["a,b"]`."""
    seen, typ = {}, ss._compact(typ)
    for m in STRING.finditer(raw):
        key = ss._compact(m[0])[1:-1]
        if seen.setdefault(key, m[0][1:-1]) != m[0][1:-1] and key in typ:
            return True
    return False


def _one_text(one: str, other: str) -> bool:
    """Whether two texts are one but for their blanks: those between two words are kept (`typeof a` is not `typeofa`), and
    a string written with other blanks is another string (_blanks_differ)."""
    def key(text: str) -> str:
        return re.sub(r"(?<![\w$]) | (?![\w$])", "", " ".join(text.split()))
    return key(one) == key(other)


def _names(key) -> set[str]:
    out = set()
    for base, args in key:
        out.add(base if ss.TYPE_NAME_RE.fullmatch(base) else "?")
        for arg in args or ():
            out |= _names(arg)
    return out


def _apart(one, other, kinds: dict) -> bool:
    """Whether two types never take each other: two kinds, or one kind and as many type arguments, two of them apart."""
    (a, x), (b, y) = one, other
    return kinds[a] != kinds[b] or bool(x and y) and len(x) == len(y) and any(
        all(_apart(m, n, kinds) for m in p for n in q) for p, q in zip(x, y))


def _types(documented: str, source: str, ext: str, subset: bool, text: str, raw: str) -> tuple[str, str]:
    """(match, mismatch or undecided; why it is undecided, "" for the pair itself). `subset` is a parameter's reading:
    the documented type may name some members of the source's union. `text` is the source file, `raw` the two texts the
    types were taken from, as they are written."""
    written = _one_text(documented, source)
    if not written and not (_plain(documented, ext) and _plain(source, ext)):
        return "undecided", ""
    d, s = ss._type_key(documented, ext), ss._type_key(source, ext)
    if ss._types_match(d, s, subset=subset):
        other = _rebound(set(LAST_PART.findall(documented)), text, ext, "renamed") or (
            "" if written else _spelled_apart(documented, source, text, ext)) or (
            "a string of the type is written with other blanks" if _blanks_differ(documented, raw) else "")
        return ("undecided", other) if other else ("match", "")
    kinds = KINDS["py" if ext in PY else "ts"]
    if not _names(d) | _names(s) <= kinds.keys():
        return "undecided", ""
    given = [m for m in d if not subset or kinds[m[0]] != "nothing"] or d   # `a?: string | undefined` is left open
    if not (any(all(_apart(m, n, kinds) for n in s) for m in given)
            or not subset and any(all(_apart(m, n, kinds) for m in d) for n in s)):
        return "undecided", ""
    both = f"{documented} {source}"
    # a path reaches KINDS when the scorer strips it (`collections.abc.Set[int]` is `set`, `React.Array` `Array`)
    other = _no_builtin({m[0] for m in LAST_PART.finditer(both)}, text, ext) or _rebound(
        set(LAST_PART.findall(both)), text, ext, "builtin")
    return ("undecided", other) if other else ("mismatch", "")


def _py_call(text: str, source: str, name: str):
    """Why a Python call does not fit `source`, None when it does, False when the script cannot read it."""
    call = _py_statement(text.strip().replace("…", "..."))
    if isinstance(call, ast.Expr) or isinstance(call, ast.Assign) and [type(t) for t in call.targets] == [ast.Name]:
        call = call.value                               # `x = f(1)`
    if isinstance(call, ast.Await):
        call = call.value
    fn = _py_def(re.sub(r"^async\s+", "", source.strip()).removesuffix(":"))
    if not isinstance(call, ast.Call) or not _dotted(call.func) or not fn:
        return False
    if _last(call.func) != name:
        return False                                    # `asyncio.run(add("x"))` is no call of `add`'s own list
    a = fn.args

    def dots(node):
        return isinstance(node, ast.Constant) and node.value is Ellipsis

    if not all(_py_value(arg.value if isinstance(arg, ast.Starred) else arg) and not (
            isinstance(arg, ast.Name) and arg.id in ss.LOWERCASE_TYPES[".py"]) for arg in call.args) or not all(
            _py_value(kw.value, True) for kw in call.keywords):
        return False
    pos, only = [p.arg for p in a.posonlyargs + a.args], {p.arg for p in a.posonlyargs}
    need = set(pos[:len(pos) - len(a.defaults)]) | {k.arg for k, d in zip(a.kwonlyargs, a.kw_defaults) if d is None}
    names = (set(pos) - only) | {k.arg for k in a.kwonlyargs}
    got, i, star, dstar, elided = set(), 0, False, False, False
    for arg in call.args:
        if dots(arg):
            elided = True
        elif isinstance(arg, ast.Starred):
            star = True
        elif i < len(pos):
            got.add(pos[i])
            i += 1
        elif not a.vararg:
            return f"the call passes {i + 1} positional arguments, the source takes {len(pos)}"
    for kw in call.keywords:
        if kw.arg is None:
            dstar = True
            continue
        elided = elided or dots(kw.value)               # `name=...` leaves out nothing, whichever parameter takes it
        if kw.arg in got:
            return f"the call passes `{kw.arg}` twice"
        elif kw.arg in names:
            got.add(kw.arg)
        elif not a.kwarg:
            return f"the source takes no `{kw.arg}`"
    if star and not a.vararg and not set(pos) - got:    # every one before it is passed, so what is left comes after
        return "the call unpacks `*` arguments the source has no parameter left for"
    if dstar and not a.kwarg and not names - got:
        return "the call unpacks `**` arguments the source has no parameter left for"
    left = set() if elided else need - got - (set(pos[i:]) if star else set()) - (names if dstar else set())
    return f"the required `{sorted(left)[0]}` is not passed" if left else None


def _ts_call(t: str, params: list[dict], name: str, ext: str):
    """The same for TS/JS, by the count of the arguments, each a value on the list; ("list", text of the group) when an
    argument writes a type or a `?` (`parse(src: string, opts?)`): no call writes one, so the group is a parameter
    list."""
    def group(reader: _Reader, read) -> tuple[list, int]:
        reader.before_call()
        if reader.dotted(frozenset()) != name:
            raise _Unread
        reader.type_arguments()
        begin = reader.end
        reader.need("(")
        held = reader.items(")", read)
        while reader.take(";"):
            pass
        return held, begin

    args = _ts_read(t, lambda r: group(r, r.value), ext)
    if args is None:
        listed = _ts_read(t, lambda r: group(r, r.parameter), ext)
        return ("list", t[listed[1]:t.rindex(")")]) if listed and any(p[3] for p in listed[0]) else False
    count, params = len(args[0]), [p for p in params if not p["receiver"]]
    if count > len(params) and not (params and params[-1]["variadic"]):
        return f"the call passes {count} arguments, the source takes {len(params)}"
    left = [p["name"] for p in params[count:] if not (p["optional"] or p["variadic"])]
    return f"the required `{left[0]}` is not passed" if left else None


@functools.lru_cache(maxsize=512)
def _declared(text: str, indent: str) -> collections.Counter:
    """How often the file declares each name at the start of a line, read once for all its forms."""
    return collections.Counter(re.findall(DECLARED.format(indent=indent, name=r"([\w$]+)"), text))


def _text(decl: dict, root: str) -> str | None:
    """The declaration's source file under `root`, None when it cannot be read (gone, unreadable or outside root)."""
    if "_text" not in decl:
        lines = ss._source_lines(str(root), ss._path(decl.get("source_file") or ""))
        decl["_text"] = None if lines is None else "\n".join(lines)
    return decl["_text"]


def _undecided(code: str, why: str = "") -> tuple[str, str, str]:
    return "undecided", code, why


def _compare_list(t: str, sig: str, own: list[dict], ext: str, text: str) -> tuple[str, str, str] | None:
    """A documented parameter list against the source signature and its parameters `own`: the answer when it differs or
    the script cannot tell, None when it finds no difference."""
    t = t.strip()
    if t.startswith("(") and t.endswith(")"):           # `(a), (b)` is read no better without its ends
        t = t[1:-1]
    if len(ss._split(t, ";", ext)) > 1:
        return _undecided("shared-text", t)
    group, source, why = ss._group(sig, ext), {p["key"]: p for p in own}, None
    dst = ss._parameters(f"({t})", ext)
    if dst is None or not _one_text(t, sig[group[0] + 1:group[1]]):    # the source's own text is read already
        dst = _list_read(t, ext)
        if dst is None:
            return _undecided("unreadable-form", t)
        if any(p["name"].startswith(("{", "[")) for p in dst):
            return _undecided("destructured", t)
        if any((p["name"] in ss.LOWERCASE_TYPES[ext] or p["name"][:1].isupper()) and p["key"] not in source for p in dst):
            return _undecided("unreadable-form", "a type is written where a name stands")
        why = ss._parameter_difference(f"({t})", sig, ext)
    if why:
        m = re.search(r"is typed `(.*)` in the documented list, `(.*)` in the source", why)
        if "is typed" in why:
            answer, more = _types(m[1], m[2], ext, True, text, f"{t} {sig}")
            if answer != "mismatch":
                return _undecided("type-name", more or why)
        if any(p["name"] in {s["name"].lstrip("*.") for s in own if s["variadic"]} for p in dst):
            return _undecided("unreadable-form", "a variadic parameter is written without its marker")
        if dst and all(p["default"] is not None and not p["type"] for p in dst):
            return _undecided("call-or-signature", why)         # `forget(memory_only=True)`: only the reader can tell
        return "mismatch", "", why
    for d in dst:
        s = source.get(d["key"])
        if s and d["type"] and s["type"]:
            answer, more = _types(d["type"], s["type"], ext, True, text, f"{t} {sig}")
            if answer != "match":
                return _undecided(
                    "type-name", more or f"`{d['name']}` is typed `{d['type']}`, `{s['type']}` in the source")
    return None


def _decide_one(form: dict, decl: dict, root: str) -> tuple[str, str, str]:
    """(answer, code, why) for one declaration: the code is that of CODES for `undecided`, else empty."""
    ext, sig, kind = ss._extension(decl.get("source_file") or ""), decl.get("signature") or "", decl.get("export_type")
    sig = re.sub(r";\s*$", "", sig)                     # a bodiless declaration (`.d.ts`, ambient) ends in `;`
    name = decl.get("export_name") or ""
    if ext not in PY | ss.TS_JS_EXTENSIONS:
        return _undecided("language", ext)
    if kind == "class":
        return _undecided("class", "a class is compared with its constructor, which the extraction does not record")
    if kind != "function" or decl.get("params") is None:
        return _undecided("no-parameter-list", f"the extraction records a {kind} with no parameter list")
    text = _text(decl, root)
    if text is None:
        return _undecided("no-declaration", "the source file cannot be read")
    binds = _py_binds(text) if ext in PY else None
    indent = r"[ \t]*" if ext in PY and binds is None else ""     # under an `if` too, when Python cannot count them
    count = _declared(text, indent)[name]               # `def` and `function` declare a word, never another name
    if count > 1 or binds and binds.defined[name] > 1:
        return _undecided("overload", "the file binds the name more than once; the extraction records one of them")
    own = _source_read(decl, sig, ext)
    if own is None:
        return _undecided("unreadable-form", "the script cannot read the source's parameter list")
    if ANNOTATED_CONST.match(sig):
        return _undecided("annotated-const", "the const's annotation declares the parameters, not the arrow")
    component = name[:1].isupper() and ext not in PY
    if component and own:
        return _undecided("component", "a component is compared by its props")
    if any(p["name"].lstrip(".").startswith(("{", "[")) for p in own):
        return _undecided("destructured", "the source destructures a parameter, whose members its type declares")
    if ext in PY and any(p["default"] and FRAMEWORK.match(p["default"]) for p in own):
        return _undecided("framework-default", "a framework call is the default: it says whether the parameter is required")
    params, ret, usage = form.get("params"), form.get("return_type"), form.get("usage_signature")
    params, ret = (", ".join(v) if isinstance(v, list) and all(isinstance(x, str) for x in v) else v
                   for v in (params, ret))              # as _form_text does
    usages = [u for u in (usage if isinstance(usage, list) else [usage]) if u is not None]
    if not all(v is None or isinstance(v, str) for v in (params, ret)) or not all(
            isinstance(u, str) for u in usages) or ss._gives_usage(form) and params is not None:
        return _undecided("unreadable-form", "the form is no text, or writes both a usage and a parameter list")
    usages, awaited = [u for u in usages if u.strip()], False
    if not usages and params is None and not ss._states_return(ret, ext):
        return _undecided("unreadable-form", "the form states nothing")
    for u in usages:
        why = _py_call(u, sig, name) if ext in PY else _ts_call(u, own, name, ext)
        awaited = awaited or ext not in PY and _Reader(u).before_call()
        if isinstance(why, tuple):                      # TS/JS text that writes a type or a `?` is a list, not a call
            answer = _compare_list(why[1], sig, own, ext, text)
            if answer:
                return answer
        elif why is False:
            return _undecided("unreadable-form", u)
        elif why:
            return "mismatch", "", why
    if params is not None:
        answer = _compare_list(params, sig, own, ext, text)
        if answer:
            return answer
    returns = decl.get("return_type")
    if ss._states_return(ret, ext) and returns:
        answer, more = _types(ret, returns, ext, False, text, f"{ret} {returns}")
        if awaited and "Promise" in LAST_PART.findall(returns) and ss._compact(ret) != ss._compact(returns):
            answer, more = "undecided", "no rule says what the return beside an awaited call states"
        if answer != "match":
            why = more or f"returns `{ret}` documented, `{returns}` declared"
            if component:
                return _undecided("component", "a component's return type is not compared")
            return ("mismatch", "", why) if answer == "mismatch" else _undecided("type-name", why)
    return "match", "", ""


def decide(form: dict, decls: list[dict], root: str) -> tuple[str, str, str]:
    """A form against every declaration it may be compared with: match when it matches any, else undecided before
    mismatch."""
    _load()
    if not decls:
        return _undecided("no-declaration", "the extraction records no declaration at this place")
    answers = []
    for d in decls:
        try:
            answers.append(_decide_one(form, d, root))
        except RecursionError:                          # one text of thousands of brackets costs its own answer only
            answers.append(_undecided("unreadable-form", "the text is nested too deeply to read"))
        except Exception as exc:                        # and so does a value of a wrong type, in a form or a record
            answers.append(_undecided("unreadable-form", f"the script cannot read it: {type(exc).__name__}: {exc}"))
    return next(a for want in ("match", "undecided", "mismatch") for a in answers if a[0] == want)


def _kind(form: dict, ext: str) -> str:
    lang = "py" if ext in PY else "ts" if ext in ss.TS_JS_EXTENSIONS else "other"
    if ss._gives_usage(form):
        return f"{lang}/call"
    if form.get("params") is None:
        return f"{lang}/return"
    params = ss._parameters(ss._form_text(form), ext) or []
    return f"{lang}/{'names' if not any(p['type'] or p['optional'] for p in params) else 'signature'}"


def _same_name(a: str, b: str) -> bool:
    return a == b or a.endswith("." + b) or b.endswith("." + a)


def _dicts(value: object) -> list[dict]:
    """The objects of a list: a value of a wrong type says nothing, and ends no run."""
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def _str(value: object) -> str:
    return value if isinstance(value, str) else ""


def _missing_judge(plan: dict, results: list[dict]) -> str | None:
    """The first planned file with a compared check that no result names."""
    judged = {ss._path(r["file"]) for r in _dicts(results) if _str(r.get("file"))}
    for group in _dicts(plan["files"]):
        checks = [c for c in _dicts(group.get("checks")) if c.get("documented")]
        if not checks:
            continue
        files = {ss._path(_str(group.get("file")))} | {
            ss._path(b["file"]) for c in checks for b in _dicts(c.get("bound")) if _str(b.get("file"))}
        if not files & judged:
            return _str(group.get("file")) or (sorted(files - {""}) or [""])[0]
    return None


def compare(plan: dict, exports: list[dict], results: list[dict], root: str) -> tuple[list, list]:
    at = collections.defaultdict(list)
    for d in _dicts(exports):
        if d.get("export_type") != "re-export" and isinstance(d.get("source_file"), str) and _str(d.get("export_name")):
            at[(ss._path(d["source_file"]), d["export_name"])].append(d)
    said, unsure = collections.defaultdict(list), []
    for r in _dicts(results):
        for m in _dicts(r.get("signature_mismatches")):
            said[_str(m.get("name"))].append(m)
        for u in _dicts(r.get("undecided")):
            if isinstance(u.get("export"), str):
                unsure.append((u["export"].strip(), str(u.get("rule") or "")))
    forms, items, deadline = [], [], time.monotonic() + BUDGET
    for group in _dicts(plan["files"]):
        for c in _dicts(group.get("checks")):
            if not c.get("documented"):
                continue
            name, more = _str(c.get("name")), c.get("alternatives")
            written = [f if isinstance(f, dict) else {}
                       for f in [c["documented"], *(more if isinstance(more, list) else [])]]
            bound, judged = {b["form"]: b for b in _dicts(c.get("bound")) if isinstance(b.get("form"), int)}, {}
            for m in said[name] if name else []:
                judged.setdefault(ss._form_index(name, m, written)[0], m)
            rules = [rule for export, rule in unsure if _same_name(export, name)]
            for i, form in enumerate(written):
                b = bound.get(i)
                places = [p for p in ([b, *_dicts(b.get("candidates"))] if b else _dicts(c.get("candidates")))
                          if isinstance(p.get("file"), str)] or [
                    {"file": _str(group.get("file")), "line": c.get("line")}]
                decls = [d for p in {ss._path(p["file"]): p for p in places}.values()
                         for d in at[(ss._path(p["file"]), name)]]
                if c.get("member"):
                    answer, code, why = _undecided("method")
                elif time.monotonic() > deadline:
                    answer, code, why = _undecided("out-of-time", f"the script compares for {BUDGET} seconds at most")
                else:
                    answer, code, why = decide(form, decls, root)
                j = judged.get(i)
                if answer == "undecided":
                    cell = "undecided"
                elif rules:
                    cell = "judgeUnsure"
                elif answer == "mismatch":
                    cell = "bothMismatch" if j else "scriptOnly"
                else:
                    cell = "judgeOnly" if j else "bothMatch"
                ext = ss._extension(places[0]["file"])
                source = _str(decls[0].get("signature")) if decls else ""
                text = ss._form_text(form)
                key = hashlib.sha256("\0".join([text, ss._compact(source), ext]).encode("utf-8", "backslashreplace")).hexdigest()[:16]
                forms.append([key, _kind(form, ext), cell] + ([code] if cell == "undecided" else []))
                if j or cell in ("scriptOnly", "judgeUnsure"):
                    item = {"key": key, "name": name, "form": i, "cell": cell, "code": code,
                            "at": f"{places[0]['file']}:{places[0].get('line')}", "documented": text,
                            "source": source, "script": why,
                            "judge": " | ".join(rules) if cell == "judgeUnsure" else (j or {}).get("issue") or "",
                            "difference": (j or {}).get("difference")}
                    if cell == "judgeUnsure":
                        item["judge_issue"] = (j or {}).get("issue") or ""
                    items.append(item)
    return forms, items


def tally(forms: list) -> dict:
    return {"forms": len(forms), **{c: sum(f[2] == c for f in forms) for c in CELLS}}


def _safe(text: object, limit: int = 200) -> str:
    """Text as one line of the section: no control or format character, no `<` or backtick that could open markup."""
    text = "".join(" " if unicodedata.category(ch) in ("Cc", "Cf", "Cs") else ch for ch in str(text))
    text = " ".join(text.split()).replace("<", "&lt;").replace("`", "'")
    return text if len(text) <= limit else text[:limit - 3] + "..."


def section(out: dict) -> str:
    n = out["counts"]
    und = collections.Counter(f[3] for f in out["forms"] if f[2] == "undecided")
    lines = [HEADING, "", "A script compared the documented signatures beside the judges. The judges decided this run: "
             "nothing here changes a score, a gap or the verdict.", "",
             f"Decided {n['forms'] - n['undecided']} of {n['forms']} forms. Judge and script both say match on "
             f"{n['bothMatch']} and mismatch on {n['bothMismatch']}. Only the judge says mismatch on {n['judgeOnly']}, "
             f"only the script on {n['scriptOnly']}. The judge left {n['judgeUnsure']} of them open, and says mismatch on "
             f"{sum(i['cell'] == 'undecided' for i in out['items'])} the script did not decide."]
    if und:
        lines.append("Not decided: " + ", ".join(f"{code} {count}" for code, count in
                                                  sorted(und.items(), key=lambda kv: (-kv[1], kv[0]))) + ".")
    odd = [i for i in out["items"] if i["cell"] in ("judgeOnly", "scriptOnly")]
    if odd:
        lines.append("")
    for i in odd[:10]:
        who, why = ("judge", i["judge"]) if i["cell"] == "judgeOnly" else ("script", i["script"])
        lines.append(f"- `{_safe(i['name'], 120)}` ({_safe(i['at'], 160)}): only the {who} says mismatch: {_safe(why)}")
    if len(odd) > 10:
        lines.append(f"- {len(odd) - 10} more are in the file.")
    return "\n".join(lines) + "\n"


def _write_both(output: Path, shadow: str, report: Path, text: str) -> None:
    """Write the shadow file and the report, both or neither. Each is written whole to a temporary file of its own
    beside it (a new one, never another writer's), and only then do both replace their targets. When the report
    cannot be replaced, the output is again what it was: an earlier run's file, kept under a second name meanwhile and
    put back, or nothing, since a file whose section reached no report would still be counted."""
    def beside(path: Path) -> Path:
        return path.with_name(f"{path.name}.{os.getpid()}-{secrets.token_hex(4)}.skf-tmp")

    staged, earlier = [], None
    try:
        for path, content in ((output, shadow), (report, text)):
            tmp = beside(path)
            with open(tmp, "xb") as fh:
                staged.append(tmp)
                # half of a character pair, as in a file name that is no UTF-8, is written as a JSON escape
                fh.write(content.encode("utf-8", "backslashreplace"))
                fh.flush()
                os.fsync(fh.fileno())
            with contextlib.suppress(FileNotFoundError):    # the file keeps the mode it had, as check-claims.py's do
                os.chmod(tmp, stat.S_IMODE(path.stat().st_mode))
        if os.getppid() != PARENT:                      # `uv` was killed and the run went on without the script
            raise RuntimeError("the process that started the script has ended, so it writes nothing")
        if output.is_file() or output.is_symlink():
            earlier = beside(output)
            _second_name(output, earlier)
        try:
            os.replace(staged[0], output)
            os.replace(staged[1], report)
        except BaseException:
            kept, earlier = earlier, None               # should it not go back, it stays beside the output
            if kept:
                os.replace(kept, output)
                earlier = kept                          # a hard link of the output stays: rename(2) does nothing
            elif not staged[0].exists():                # it is in place as the output
                output.unlink()
            raise
    finally:
        for tmp in filter(None, (*staged, earlier)):    # none is there any more but a second name, and what failed
            with contextlib.suppress(OSError):
                tmp.unlink()


def _second_name(path: Path, second: Path) -> None:
    """The file or link at `path` under a second name too, so that `path` itself is only ever replaced: a run beside
    this one, or a kill, never finds it missing."""
    try:
        if path.is_symlink():
            os.symlink(os.readlink(path), second)
            return
        try:
            os.link(path, second)
        except OSError:                                 # a file system with no hard links
            shutil.copy2(path, second)
    except OSError:                                     # a link this account may not make: moved aside, as it has to be
        os.replace(path, second)


def with_section(old: str, text: str) -> str:
    """The report with `text` appended, or in place of its own earlier section (up to the next `#` or `##` heading)."""
    lines = old.splitlines(keepends=True)
    start = next((i for i, line in enumerate(lines) if line.rstrip("\r\n") == HEADING), None)
    if start is None:
        return old + ("" if not old or old.endswith("\n\n") else "\n" if old.endswith("\n") else "\n\n") + text
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith(("# ", "## "))), len(lines))
    return "".join(lines[:start]) + text + ("\n" + "".join(lines[end:]) if lines[end:] else "")


def rules_hash() -> str:
    """Over the two rules files and the prompt line coverage-check.md §2 gives a subagent judge, each with LF line ends;
    the module's docstring names what is left out."""
    prompts = PROMPT.findall(PROMPT_FILE.read_bytes().decode("utf-8").replace("\r\n", "\n"))
    if len(prompts) != 1:
        raise ValueError(f"coverage-check.md holds {len(prompts)} prompt lines of a signature judge, not one")
    return hashlib.sha256(b"\0".join([*(f.read_bytes().replace(b"\r\n", b"\n") for f in RULES_FILES),
                                      prompts[0].encode("utf-8")])).hexdigest()[:12]


def _read_json(path: str, what: str):
    try:
        return json.loads(Path(path).read_bytes().decode("utf-8-sig"))      # a BOM is let through, as in the scorer
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"{what} {path} cannot be read as JSON: {exc}") from None


def cmd_run(a) -> None:
    _load()
    plan = _read_json(a.plan, "--plan")
    if not isinstance(plan, dict) or not isinstance(plan.get("files"), list):
        raise ValueError(f"--plan {a.plan} has no `files` list")
    if not (a.source_root.strip() and Path(a.source_root).is_dir()):    # `Path("")` is the current folder
        raise ValueError(f"--source-root {a.source_root!r} is no folder: pass the local source tree the judges read")
    extraction = _read_json(a.extraction, "--extraction")
    exports = extraction.get("exports") if isinstance(extraction, dict) else None
    if not isinstance(exports, list):
        raise ValueError(f"--extraction {a.extraction} has no `exports` list")
    try:
        report = Path(a.report).read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ValueError(f"--report {a.report} cannot be read: {exc}") from None
    results, violations, responses = ss.load_results(a.results)
    if violations:
        raise ValueError(f"a judge result breaks the schema: {violations[0]}")
    batches = plan.get("batches")
    if isinstance(batches, list) and batches and len(a.results) != len(batches):
        raise ValueError(f"{len(a.results)} --results for the plan's {len(batches)} batches: pass one per batch, "
                         "in batch order")
    left_out = ss.plan_left_out(a.plan, responses)
    if left_out:
        raise ValueError(f"a judge result leaves out a file of its batch: {left_out[0]}")
    missing = _missing_judge(plan, results)
    if missing is not None:
        raise ValueError(f"no judge result names `{missing}`, which the plan gives compared checks")
    forms, items = compare(plan, exports, results, a.source_root)
    out = {"schema_version": 1, "run_id": a.run_id, "comparator": COMPARATOR, "rules": rules_hash(),
           "counts": tally(forms), "forms": forms, "items": items}
    body = json.dumps({**out, "forms": []}, indent=2, ensure_ascii=False)
    rows = ",\n".join("    " + json.dumps(f, ensure_ascii=False) for f in forms)
    text = body.replace('"forms": [],', f'"forms": [\n{rows}\n  ],', 1) if forms else body
    _write_both(Path(a.output), text + "\n", Path(a.report), with_section(report, section(out)))
    print(json.dumps({"status": "ok", "forms": len(forms), "output": a.output}))


def _error_line(exc: Exception, source_root: str = "") -> str:
    """One line, which the report may quote: it names no folder of this machine. A path in the folder the script runs
    in, the project root, is named from there (`./`), the source tree as `{source_path}`, the skill's own folder as
    `{skill-root}` and the home folder as `~`, each as the system spells it, its links followed or not, and as repr()
    writes it (a tab as `\\t`, a Windows `\\` doubled). The folders are put in before the blanks are joined, so a name
    with two blanks or a tab is found too. It never raises: a folder the system cannot give is left out, such as the
    home folder where `HOME` is unset for an account the system does not name."""
    def spelled(path) -> set[str]:
        """The ways the system spells `path`, its links followed or not, each tried on its own: one it cannot give is
        left out (the folder the script runs in is gone, which Windows asks for to follow the links of any path, or a
        name holds a NUL)."""
        ways = set()
        for spell in (os.path.abspath, os.path.realpath):
            try:
                ways.add(spell(path))
            except (OSError, ValueError):
                pass
        return ways

    line, roots, here = f"error: {type(exc).__name__}: {exc}", {}, spelled("")
    home = os.path.expanduser("~")                      # Path.home() raises where no home folder resolves
    shell = os.environ.get("PWD", "")                   # the shell's spelling of the folder, through a link
    for path, label in ((home if home != "~" else "", "~"), (HERE.parent, "{skill-root}"), (source_root, "{source_path}"),
                        (shell if spelled(shell) & here else "", "."),
                        ("", ".")):                     # last: an empty path is the current folder, and it is `.`
        for one in spelled(path):
            if len(Path(one).parts) > 1:                # never a bare `/`
                roots[one] = roots[repr(one)[1:-1]] = label
    for root in sorted(roots, key=len, reverse=True):
        line = re.sub(r"(?<![\w.\-/\\])" + re.escape(root) + r"(?=[/\\'\"\s:,;)]|$)", lambda _: roots[root], line,
                      flags=re.I if os.name == "nt" else 0)  # Windows names a folder in any case
    return " ".join(line.split())[:500] + "\n"


class _Parser(argparse.ArgumentParser):
    def error(self, message):                               # a wrong command line ends as any other error does
        self.exit(1, _error_line(ValueError(message)))


def main(argv: list[str] | None = None) -> int:
    parser = _Parser(prog="compare-signatures", add_help=False)
    sub = parser.add_subparsers(dest="command", required=True, parser_class=_Parser)
    run = sub.add_parser("run", add_help=False)
    for flag in ("--plan", "--extraction", "--source-root", "--run-id", "--report", "--output"):
        run.add_argument(flag, required=True)
    run.add_argument("--results", action="append", required=True)
    args = parser.parse_args(argv)
    try:
        cmd_run(args)
    except Exception as exc:                            # nothing it meets may stop the run: one line, exit 1
        sys.stderr.write(_error_line(exc, args.source_root))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
