# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml"]
# ///
"""SKF Drift Sentinel: what changed in a library's public names between two extractions.

A skill documents a library at one commit. This file compares two full
extractions of that library, one at that commit and one at a later one, both
made by the installed skf-extract-public-api.py (--mode full --head-cap 0)
with the skill's current brief, and says which public names are new, which
are gone and which are declared differently, and which of the last two the
skill documents. It reads two parsed extractions and the skill's folder: no
network, no git, no model. It has no command yet and nothing calls it.

  compare(pinned, upstream, package) -> (result, None) or (None, reason)

`package` is the skill's folder, the one that holds SKILL.md. The result:

  {"counts": {"new": 8, "new_outside_scope": 1,
              "documented_removed": 1, "documented_changed": 16, "unread": 4},
   "names": {
     "added":   [{"name", "at"}],
     "removed": [{"name", "covered", "documented", "pinned_at"}],
     "changed": [{"name", "covered", "documented", "pinned_at", "at"}]}}

`at` and `pinned_at` are `<file>:<line>` upstream and at the pin, with `/` on
every system, or null when the extractor found no definition (a name passed
on from another package). `documented` is the `<file>:<line>` in the skill
that first writes the name as code, or null. `covered` says the brief covers
the name. `added` lists the covered new names and `new_outside_scope` counts
the others. `removed` and `changed` list the names that are covered or
documented. Every list is sorted by name, and the same two extractions and
skill give the same result whatever order the extractions list files in.

Public names
------------

The public names of a side are the `public` and `other_definitions` rows of
its `entry_point_diff`, a namespace counted as its members when the extractor
read them. A name is covered when one of its definitions is in a file the
brief covers, by the rule of the extractor's own `effective_denominator`
(scope.include less scope.exclude, narrowed by scope.tier_a_include when that
is the count's basis), so the covered names are exactly that many. A name is
new when only upstream has it, gone when only the pin has it: one that stays
in its file but leaves the entry points is gone. A name that only moved to
another file is neither, and is not listed.

Changed
-------

skf-structural-diff.py compares the declarations of the names that are public
on both sides, as Audit Skill has it do. It is given each name's public
definitions alone, under the public name, so an internal function of the same
name elsewhere changes nothing, and a second definition that came or went is
no change. Of what it returns, a name counts as changed only for a `changed`
row whose field is `type`, `signature`, `params` or `return_type`. The rest:

  changed, field `line`   not counted: the declaration only stands elsewhere
  added, removed          not counted: the public names above say which came and went
  moved                   not counted: its users import the name from the same entry point
                          (a moved declaration is compared, so a change in it counts)
  ambiguous_names         not counted: several definitions left their file, so none can be
                          paired. In `unread`, when no other definition of the name was paired
  label_changes           not counted: how the extraction was made, not what it says
  signature_unverified    not counted: a part that one side alone holds says nothing
  not_public, no_source_file, folded_variants
                          never filled here: they read marks of an audit snapshot and of a
                          provenance map, which an extraction does not have

What the diff is given is the declaration as a user of the name sees it, so
how the source is written is no change: no comment, no body, no constant's
value, no name of its own (`Old as Client` may become `New as Client`), no
difference of spacing or of a last comma, `function f(a) {` and
`const f = (a) =>` read alike, and an `export { a, b }` list is read at the
declaration it names. A re-export has no declaration of its own and is left
out: `'./constants'` becoming `'./constants.ts'` is no change.

An extraction holds a declaration up to the line its parameter list closes
on. Where the shorter of two declarations stops in the middle and the longer
one starts with it, they agree as far as they were read, and that is no
change.

Not compared, so never reported: the members of a class, those of an
interface, an enum or an object type written over several lines, the lines of
a type after its first, overloads after the first, constant values, what a
body does (a default set there included), Rust `where` clauses, deprecations
and behavior.

`unread`
--------

How many names, covered or documented, the two extractions do not hold enough
of to settle, so that a result with no change does not read as more than it
is. No list has them:

  - a name public on both sides with no declaration on one of them: its file is
    out of the brief's scope, another package gives it, or no recipe records it,
    such as a Python constant or a `_private` function under a public name;
  - one whose declarations show no difference, but a function's parameters go on
    past what was read (an `export { f }` list gives one line of it), or one
    side has a value and the other a type (a TypeScript file may hold both
    under one name, and an extraction holds the first);
  - a name only one side has, while the other could not follow something in the
    same place that may give it: an `export *` from another package in that entry
    point, that subpath with no file, that namespace with its members unread.

When it gives no counts
-----------------------

compare returns a reason in place of a result, and never "nothing changed",
when a whole side cannot be trusted:

  extraction-failed     for either side: `status` is not `ok` or `errors` is not empty
                        (no ast-grep, a timeout), the extraction is not a full one, it is
                        `truncated`, a file in scope could not be read (`file_issues` of
                        missing, not-utf8 or unreadable), or one of its `warnings` says that
                        names were read in part or not at all (UNREAD_WARNINGS)
  no-public-names       for either side: `effective_denominator` is 0, or a language has the
                        entry point status `empty-barrel` (a CommonJS package, for one)
  entry-points-differ   a language has entry points on one side and none on the other: there
                        every exported name is public, here those the entry points give, and
                        the two lists do not compare

A file with `syntax-errors` is no reason to refuse: the parser goes on past
what it could not read, the entry points are read all the same, and a
declaration that was lost is in `unread`. Nor are the warnings about the
brief (a pattern that matches no file, an entry point out of scope, a tier A
list that counts nothing): they say what is covered, not that a name is
missing.
"""

from __future__ import annotations

import importlib.util
import re
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

sys.dont_write_bytecode = True  # Shipped scripts are consumer files, not a place for interpreter caches.

EXTRACTION_FAILED = "extraction-failed"
NO_PUBLIC_NAMES = "no-public-names"
ENTRY_POINTS_DIFFER = "entry-points-differ"

# The fields of the structural diff's changed rows that say a name is declared
# differently. A closed list: a field or a list it gains later counts for nothing here.
DECLARATION_FIELDS = frozenset({"type", "signature", "params", "return_type"})

# What the extractor's warnings say when names may be missing from the entry points' list.
UNREAD_WARNINGS = (
    "this Python cannot parse it",  # a module read from its text, where an assigned name is not seen
    "its entry points are the index files",  # a package.json that cannot be read
    "full mode does not read",  # CommonJS: a use, a value or a module it did not follow
    "gives no name for it",  # CommonJS: a function or class exported with no name
    "read the names it exports, if any, by eye",  # CommonJS: an entry point that gave nothing
)
UNREAD_FILES = frozenset({"missing", "not-utf8", "unreadable"})

_SIBLINGS: dict[str, ModuleType] = {}


def _sibling(filename: str) -> ModuleType:
    """A script installed beside this one, loaded once as a module."""
    module = _SIBLINGS.get(filename)
    if module is None:
        path = Path(__file__).resolve().with_name(filename)
        name = "skf_drift_sentinel_" + filename.removeprefix("skf-").removesuffix(".py").replace("-", "_")
        spec = importlib.util.spec_from_file_location(name, path)
        if spec is None or spec.loader is None:
            raise ImportError(f"cannot load {path}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _SIBLINGS[filename] = module
    return module


# --------------------------------------------------------------------------
# Public names
# --------------------------------------------------------------------------


def _covers(extraction: dict) -> Callable[[str], bool]:
    """Whether the brief covers a file, as the extractor's effective_denominator counts it."""
    glob_match = _sibling("skf-resolve-authoritative-files.py").glob_match
    scope = extraction["scope"]
    narrowed = extraction["counts"]["effective_denominator_basis"] == "tier_a_include"
    wanted = [globs for globs in (scope["include"], scope["tier_a_include"] if narrowed else None) if globs]
    known: dict[str, bool] = {}

    def covers(file: str) -> bool:
        if file not in known:
            known[file] = (all(any(glob_match(file, g) for g in globs) for globs in wanted)
                           and not any(glob_match(file, g) for g in scope["exclude"] or []))
        return known[file]

    return covers


def _subpaths(extraction: dict) -> dict[str, set[tuple]]:
    """{entry point file: the ("subpath", package, subpath) it answers}."""
    subpaths: dict[str, set[tuple]] = {}
    for entry in extraction["entry_points"]["files"]:
        subpaths.setdefault(entry["file"], set()).add(("subpath", entry["package"], entry["subpath"]))
    return subpaths


def public_names(extraction: dict) -> dict[str, dict]:
    """{name: {covered, definitions, at, through}} of the names the entry points give.

    `definitions` holds the (file, name there) of each; `at` is the first of them
    by file and line, a covered one before any other and the `public` row's
    before those of `other_definitions`; `through` holds where the name comes
    out: its entry point's file, package and subpath, and its namespace.
    """
    covers, subpaths = _covers(extraction), _subpaths(extraction)
    names: dict[str, dict] = {}
    best: dict[str, tuple] = {}
    for rank, key in enumerate(("public", "other_definitions")):
        for row in extraction["entry_point_diff"][key]:
            through = {("entry", row["entry"]), *subpaths.get(row["entry"], ())}
            items = [row]
            if row.get("via") == "namespace":
                through.add(("namespace", row["name"]))
                items = row["members"] if isinstance(row.get("members"), list) else items
            for item in items:
                held = names.setdefault(item["name"], {"covered": False, "definitions": set(), "at": None,
                                                       "through": set()})
                held["through"] |= through
                file = item.get("file")
                if not file:
                    continue
                covered, line = covers(file), item.get("line") or 1
                held["covered"] = held["covered"] or covered
                held["definitions"].add((file, item.get("local") or item["name"]))
                place = (not covered, rank, file, line)
                if item["name"] not in best or place < best[item["name"]]:
                    best[item["name"]] = place
                    held["at"] = f"{file}:{line}"
    return names


def _unseen(extraction: dict) -> set[tuple]:
    """(a place names come out of, what the extractor could not follow there),
    for each that may give more names than it found: a subpath with no file, a
    namespace whose members it did not read, an `export *` from another package."""
    subpaths = _subpaths(extraction)
    unseen: set[tuple] = {(("namespace", row["name"]), None) for row in extraction["entry_point_diff"]["public"]
                          if row.get("via") == "namespace" and not isinstance(row.get("members"), list)}
    for item in extraction["entry_points"]["unresolved"]:
        if "subpath" in item:
            unseen.add((("subpath", item["package"], item["subpath"]), None))
        elif item["name"] == "*":
            places = {("entry", item["entry"]), *subpaths.get(item["entry"], ())}
            unseen |= {(place, item["from"]) for place in places}
    return unseen


def _hidden(through: set[tuple], unseen: set[tuple]) -> bool:
    """Whether a name that came `through` these places on one side may still
    come out of what the other side could not follow. A subpath with no file
    may be a pattern (`./*`)."""
    places = {place for place, _ in unseen}
    if places & through:
        return True
    patterns = [(place[1], re.escape(place[2]).replace(r"\*", ".*")) for place in places
                if place[0] == "subpath" and "*" in (place[2] or "")]
    return any(place[0] == "subpath" and place[1] == package and re.fullmatch(pattern, place[2] or "")
               for place in through for package, pattern in patterns)


# --------------------------------------------------------------------------
# Declarations
# --------------------------------------------------------------------------

_JS_STRING = r"""'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*"|`(?:\\.|[^`\\])*`"""
_STRINGS = {"rust": r'"(?:\\.|[^"\\])*"'}  # a Rust `'a` is a lifetime
_QUOTES = {"rust": '"'}
_DECLARES_RE = re.compile(
    r"(?P<before>(?:(?:export|default|declare|abstract|async|unsafe|const(?=\s+(?:enum|fn|unsafe|async|extern)\b)"
    r"|pub(?:\([^)]*\))?|extern(?:\s+\"[^\"]*\")?)\s+)*)"
    r"(?P<keyword>function\s*\*?|class|interface|type|enum|const|let|var|def|fn|func)\s+(?P<name>[\w$]+)"
)
# Words before a declaration that its user cannot see in it.
_UNSEEN_WORDS = frozenset({"export", "default", "declare", "pub"})
# What a constant's value that is a function starts with, before its type parameters.
_FUNCTION_VALUE_RE = re.compile(
    r"(?:(?P<async>async)(?![\w$])\s*)?(?P<function>function(?![\w$])\s*(?P<many>\*)?\s*(?:[\w$]+)?)?")
_NAMED = "f"  # the name _function gives the line it has the extractor's reader read
# What may stand on the lines the extraction does not hold, after a declaration cut in the middle (anything), one cut
# before its body's `{`, and a type that ends in no semicolon.
_ANY_RE = re.compile("")
_HERITAGE_RE = re.compile(r"\s?(?:extends\b|implements\b|\{)")
_TYPE_RE = re.compile(r"\s?(?:[|&?:]|extends\b)")
# A declaration that ends so is cut in the middle.
_GOES_ON_RE = re.compile(r"(?:=>|[=|&?:,.]|\b(?:extends|implements|keyof|typeof|infer|readonly|is|in))$")


def _first(text: str, marks: tuple[str, ...], language: str) -> tuple[int, bool]:
    """(where the first of `marks` stands in `text` outside every bracket and
    string, else its length, whether a bracket or a string is open there).
    A `<` with a space after it compares, so it opens nothing."""
    quotes = _QUOTES.get(language, "'\"`")
    angles = language not in ("python", "go")
    opened: list[str] = []
    quote, i = None, 0
    while i < len(text):
        ch, two = text[i], text[i:i + 2]
        if quote:
            if ch == "\\":
                i += 1
            elif ch == quote:
                quote = None
        elif two in ("=>", "->", "=="):
            if not opened and two in marks:
                return i, False
            i += 1
        elif not opened and ch in marks:
            return i, False
        elif ch in quotes:
            quote = ch
        elif ch in "([{" or (angles and ch == "<" and two not in ("< ", "<=")):
            opened.append(ch)
        elif ch in ")]}":
            while opened and opened.pop() == "<":
                pass
        elif ch == ">" and opened and opened[-1] == "<":
            opened.pop()
        i += 1
    return len(text), bool(opened or quote)


def _without_comments(text: str, language: str) -> str:
    """`text` less its comments. The extractor drops Python's itself."""
    if language == "python":
        return text
    strings = _STRINGS.get(language, _JS_STRING)
    return re.sub(rf"({strings})|/\*.*?(?:\*/|$)|//.*$", lambda m: m.group(1) or " ", text)


def _plain(text: str, language: str) -> str:
    """`text` with no space beside a punctuation mark, no comma before a closing
    bracket and a space for each semicolon (a type's members on lines of their
    own may have none), outside its strings."""
    strings = _STRINGS.get(language, _JS_STRING)
    text = re.sub(rf"({strings})|[\s;]*([\[\]{{}}()<>,:|&=?])[\s;]*|[\s;]+",
                  lambda m: m.group(1) or m.group(2) or " ", text).strip()
    return re.sub(rf"({strings})|,(?=[\]}})>])", lambda m: m.group(1) or "", text)


def _goes_on(text: str) -> bool:
    return _GOES_ON_RE.search(text.rstrip()) is not None


def _shown(kind: str, language: str, words: list[str], rest: str, cut: bool,
           more: re.Pattern[str] | None = None) -> dict:
    """The declaration that reads `words` and `rest`, cut in the middle, or with `more` able to follow it."""
    text = _plain(" ".join([*words, rest]), language)
    return {"type": kind, "language": language, "signature": text, "params": None, "return_type": None,
            "text": text, "more": _ANY_RE if cut else more}


def _function(language: str, form: str, words: list[str], given: str, rest: str) -> dict:
    """The declaration of a function: `rest` is what follows its name, or a
    constant's `=`, from the type parameters on, `form` what makes a line of it
    the extractor's signature_parts reads, and `given` the type the constant
    states."""
    arrow = form.endswith("=")
    at, _ = _first(rest, ("(", "=>") if arrow else ("(",), language)
    bare = rest.startswith("=>", at)  # x => ...
    if bare:
        head, listed, after, whole = "", f"({rest[:at].strip()})", "", True
    else:
        end = at + 1 + _first(rest[at + 1:], (")",), language)[0]
        head, listed, after, whole = rest[:at], rest[at:end + 1], rest[end + 1:], end < len(rest)
    line = f"{form} {rest}" + (":" if language == "python" else "")
    params, returns = _sibling("skf-extract-public-api.py").signature_parts(line, language, _NAMED)
    if params is None:  # the list or the return type goes on past what was read, or has a form that reader does not parse
        stop, opened = _first(after, ("=>",) if arrow else ("{",), language)
        tail = after[:stop]
        return _shown("function", language, words, given + head + listed + tail,
                      not whole or opened or _goes_on(tail))
    before = {"python": "->", "rust": "->", "go": " "}.get(language, ":")
    shown = _shown("function", language, words, given + head + listed + (before + returns if returns else ""), False)
    return {**shown, "signature": _plain(" ".join([*words, given + head]), language),
            "params": [{key: _plain(value, language) if isinstance(value, str) else value
                        for key, value in param.items()} for param in params],
            "return_type": _plain(returns or "", language)}


def _declaration(export: dict) -> dict | None:
    """What a user of the name sees of a record's declaration, or None when the
    record holds none: {type, signature, params, return_type, language}, as
    skf-structural-diff.py takes them, with `text`, all that was read of it, and
    `more`, what may follow on lines that were not read, None when nothing does.

    A function whose parameters and return type the extractor's reader can read
    has in `signature` only what those two leave out (`async`, the type
    parameters, the type a constant function is given); any other declaration
    has its `text` there.
    """
    language, kind = export["language"], export["export_type"]
    listed = export.get("ast_node_type") == "export_specifier"  # its own signature is the `export { ... }` list
    source = export.get("declaration_signature_line") if listed else export["signature"]
    if kind == "re-export" or not isinstance(source, str):
        return None
    source = _without_comments(source, language).strip()
    if language == "python":
        source = source[:_first(source, (":",), language)[0]]  # less the body a line may hold after it
    declares = _DECLARES_RE.match(source)
    if declares is None:
        return None
    keyword, rest = declares["keyword"], source[declares.end():]
    words = [word for word in declares["before"].split() if word.split("(")[0] not in _UNSEEN_WORDS]
    if keyword in ("const", "let", "var"):
        at, opened = _first(rest, ("=", ";"), language)
        given, value = rest[:at], rest[at + 1:].strip()
        written = _FUNCTION_VALUE_RE.match(value)
        if kind != "function" and not written["function"]:
            return _shown(kind, language, words, given, opened or (at == len(rest) and _goes_on(given)))
        words += ["async"] if written["async"] else []
        words += ["*"] if written["many"] else []
        form = f"function {_NAMED}" if written["function"] else f"const {_NAMED} ="
        return _function(language, form, words, given, value[written.end():])
    if kind == "function":
        words += ["*"] if keyword.endswith("*") else []
        return _function(language, f"{keyword} {_NAMED}", words, "", rest)
    at, opened = _first(rest, ("{",) if kind == "class" else (), language)
    if kind == "class":
        heritage = rest[:at] if rest.strip() != "()" else ""  # Python's `class A():`
        unread = language != "python" and at == len(rest)
        return _shown(kind, language, words, heritage, opened or _goes_on(heritage), _HERITAGE_RE if unread else None)
    if kind in ("interface", "enum"):
        return _shown(kind, language, words, rest, opened or _goes_on(rest), None if "{" in rest else _HERITAGE_RE)
    definition = rest[_first(rest, ("=",), language)[0]:]
    cut = opened or _goes_on(rest) or (" extends " in definition and "?" not in definition)
    return _shown(kind, language, words, rest.rstrip("; "), cut, None if rest.endswith(";") else _TYPE_RE)


def _declarations(extraction: dict, names: dict[str, dict], wanted: set[str]) -> dict[tuple[str, str], dict]:
    """{(name, file): declaration} of the public definitions of `wanted`, each
    under its public name."""
    exports = {(e["source_file"], e["export_name"]): e for e in extraction["exports"]}
    held: dict[tuple[str, str], dict] = {}
    for name in sorted(wanted):
        for file, local in sorted(names[name]["definitions"]):
            export = exports.get((file, local)) or exports.get((file, name))
            declaration = _declaration(export) if export else None
            if declaration is not None:
                held.setdefault((name, file), {"name": name, "file": file, "line": export["source_line"],
                                               **declaration})
    return held


def _agree(a: dict, b: dict) -> bool:
    """Whether two declarations are the same as far as both were read."""
    if a["params"] is not None and b["params"] is not None:
        return a["signature"] == b["signature"]
    quotes = str.maketrans('"', "'")
    short, long = sorted((a, b), key=lambda side: len(side["text"]))
    start, text = short["text"].translate(quotes), long["text"].translate(quotes)
    if start == text:
        return True
    # A code base that writes no semicolons ends no type in one, so a lack of it says nothing there.
    more = None if short["more"] is _TYPE_RE and long["more"] is not None else short["more"]
    return more is not None and text.startswith(start) and more.match(text, len(start)) is not None


def _two_of_one_name(a: dict, b: dict) -> bool:
    """Whether one side's declaration is a value and the other's a type. A
    TypeScript file may hold both under one name (`const A` and `type A`), and
    an extraction holds only the first of the two, so this says nothing."""
    return len({kind in ("interface", "type") for kind in (a["type"], b["type"])}) == 2


def _open_ended(a: dict, b: dict) -> bool:
    """Whether two declarations that show no difference may still differ in
    what the extractions do not hold: a function's parameters that go on past
    what was read, or the other declaration of their name."""
    return _two_of_one_name(a, b) or any(side["type"] == "function" and side["more"] is not None for side in (a, b))


def changed_definitions(pinned: dict, upstream: dict, pinned_names: dict[str, dict],
                        upstream_names: dict[str, dict]) -> tuple[set[str], set[str]]:
    """(the names public on both sides that are declared differently, those
    the extractions do not settle: no definition has a declaration on both
    sides, or the two that were compared may differ in what was not read)."""
    both = pinned_names.keys() & upstream_names.keys()
    before = _declarations(pinned, pinned_names, both)
    after = _declarations(upstream, upstream_names, both)
    diff = _sibling("skf-structural-diff.py")
    found = diff.diff_inventories(list(before.values()), list(after.values()),
                                  signature_format=diff.SIGNATURE_FORMAT)
    pairs = {key: (before[key], after[key]) for key in before.keys() & after.keys()}
    pairs |= {(row["name"], row["current_file"]): (before[row["name"], row["previous_file"]],
                                                   after[row["name"], row["current_file"]]) for row in found["moved"]}
    open_ended = {key for key, pair in pairs.items() if _open_ended(*pair)}
    changed = set()
    for row in found["changed"]:
        key = (row["name"], row["file"])
        if row["field"] not in DECLARATION_FIELDS or (row["field"] == "signature" and _agree(*pairs[key])):
            continue
        if not _two_of_one_name(*pairs[key]):
            changed.add(row["name"])
    settled = {name for name, _ in pairs.keys() - open_ended} - {name for name, _ in open_ended}
    return changed, both - changed - settled


# --------------------------------------------------------------------------
# What the skill documents
# --------------------------------------------------------------------------


_FENCE_RE = re.compile(r"[^`~]*?(?:`{3,}|~{3,})")
_RUN_RE = re.compile(r"`+")


def _code(markdown: str) -> str:
    """`markdown`, line for line, with all but its code blanked: the lines of a
    fenced block and the text of each code span stay. Which those are is what
    skf-detect-docs.py's _outside_code says: it empties a fenced line, leaves a
    fence's opening line its info string alone, and puts one space where each
    backtick run that opens or closes a span stood."""
    docs = _sibling("skf-detect-docs.py")
    out = []
    in_span = False
    for line, outside in zip(markdown.split("\n"), docs._outside_code(markdown).split("\n"), strict=True):
        if not outside:
            out.append(line)
            continue
        fence = _FENCE_RE.match(line)
        if fence and outside == docs._blank_code_spans(line[fence.end():]):
            out.append("")
            continue
        kept, i = [], 0
        for ch in outside:
            if line[i] == "`" and ch != "`":
                in_span = not in_span
                i = _RUN_RE.match(line, i).end()
                kept.append(" ")
            else:
                kept.append(line[i] if in_span else " ")
                i += 1
        out.append("".join(kept))
    return "\n".join(out)


def documented(package: Path) -> Callable[[str], str | None]:
    """A lookup: the `<file>:<line>` that first writes a name as code, inline or
    in a fenced block, in SKILL.md and then references/*.md by file name, or
    None. Prose does not count: "load-bearing" is not the function `load`."""
    written = _sibling("skf-names-present.py").name_written
    references = package / "references"
    files = [package / "SKILL.md"]
    if references.is_dir():
        files += sorted((p for p in references.iterdir() if p.suffix == ".md" and p.is_file()), key=lambda p: p.name)
    code = [(file.relative_to(package).as_posix(), _code(file.read_text(encoding="utf-8", errors="replace")))
            for file in files]

    def lookup(name: str) -> str | None:
        for file, text in code:
            if name in text and written(name, text):
                return next(f"{file}:{n}" for n, line in enumerate(text.split("\n"), start=1) if written(name, line))
        return None

    return lookup


# --------------------------------------------------------------------------
# The comparison
# --------------------------------------------------------------------------


def _failed(extraction: object) -> bool:
    """Whether an extraction is not one whole reading of its source (see the
    module docstring)."""
    if not isinstance(extraction, dict) or extraction.get("status") != "ok":
        return True
    if extraction.get("errors") or extraction.get("truncated"):
        return True
    if not all(isinstance(extraction.get(key), dict) for key in ("counts", "entry_point_diff", "entry_points")):
        return True
    return (any(item.get("issue") in UNREAD_FILES for item in extraction.get("file_issues") or [])
            or any(sign in warning for warning in extraction.get("warnings") or [] for sign in UNREAD_WARNINGS))


def _refusal(pinned: object, upstream: object) -> str | None:
    """Why the two extractions give no counts, or None when they do."""
    sides = (pinned, upstream)
    if any(_failed(side) for side in sides):
        return EXTRACTION_FAILED
    statuses = [side["entry_points"]["by_language"] for side in sides]
    if any(not side["counts"]["effective_denominator"] for side in sides) or any(
            "empty-barrel" in status.values() for status in statuses):
        return NO_PUBLIC_NAMES
    if any(statuses[0][language] != statuses[1][language] for language in statuses[0].keys() & statuses[1].keys()):
        return ENTRY_POINTS_DIFFER
    return None


def compare(pinned: dict, upstream: dict, package: Path) -> tuple[dict | None, str | None]:
    """(what changed in the public names, None), or (None, the reason the two
    extractions cannot say). See the module docstring for both."""
    reason = _refusal(pinned, upstream)
    if reason is not None:
        return None, reason
    before, after = public_names(pinned), public_names(upstream)
    changed, unread = changed_definitions(pinned, upstream, before, after)
    new, gone = after.keys() - before.keys(), before.keys() - after.keys()

    # A module whose members only one side read is public on both.
    for names, other in ((new, pinned), (gone, upstream)):
        still = names & {row["name"] for row in other["entry_point_diff"]["public"] if row.get("via") == "namespace"}
        names -= still
        unread |= still
    pin_unseen, up_unseen = _unseen(pinned), _unseen(upstream)
    for names, held, unseen in ((new, after, pin_unseen - up_unseen), (gone, before, up_unseen - pin_unseen)):
        hidden = {name for name in names if _hidden(held[name]["through"], unseen)}
        names -= hidden
        unread |= hidden

    lookup = documented(Path(package))

    def row(name: str) -> dict:
        held = after.get(name) or before[name]
        return {"name": name, "covered": held["covered"], "documented": lookup(name)}

    def listed(names: set[str]) -> list[dict]:
        return [item for item in map(row, sorted(names)) if item["covered"] or item["documented"]]

    added = [{"name": name, "at": after[name]["at"]} for name in sorted(new) if after[name]["covered"]]
    removed = [{**item, "pinned_at": before[item["name"]]["at"]} for item in listed(gone)]
    different = [{**item, "pinned_at": before[item["name"]]["at"], "at": after[item["name"]]["at"]}
                 for item in listed(changed)]
    return {
        "counts": {
            "new": len(added),
            "new_outside_scope": len(new) - len(added),
            "documented_removed": sum(item["documented"] is not None for item in removed),
            "documented_changed": sum(item["documented"] is not None for item in different),
            "unread": len(listed(unread)),
        },
        "names": {"added": added, "removed": removed, "changed": different},
    }, None
