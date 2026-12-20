# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml"]
# ///
"""SKF Drift Sentinel: what changed in a library's public names between two extractions.

A skill documents a library at one commit. This file compares two full
extractions of that library, one at that commit and one at a later one, both
made by the installed skf-extract-public-api.py (--mode full --head-cap 0)
with the skill's current brief, and says which public names are new, gone or
declared differently, and which of them the skill documents. A caller extracts
both sides without `--commonjs` first, and only when one has no public names
extracts both once more with it. This file reads the two and the skill's
folder, with no network, git or model. Nothing calls it yet.

  compare(pinned, upstream, package) -> (result, None) or (None, reason)

`package` is the skill's folder, the one that holds SKILL.md; one of its files
that is there and cannot be read is an OSError. The result:

  {"counts": {"new": 8, "new_outside_scope": 1, "documented_removed": 1,
              "documented_changed": 16, "unread": 8, "unread_outside_scope": 6},
   "names": {
     "added":   [{"name", "at"}],
     "removed": [{"name", "covered", "documented", "pinned_at"}],
     "changed": [{"name", "covered", "documented", "pinned_at", "at"}],
     "unread":  [{"name", "covered", "documented", "pinned_at", "at"}]},
   "not_followed": [{"entry", "from", "side"}],
   "unmatched_include": [{"pattern", "side"}]}

`added`, `removed` and `changed` hold only what both extractions show. A name
they do not settle is in `unread`, and what a whole side did not follow or
read is in the last two lists. So a result with every count 0 and every list
empty says that nothing changed, less the limits under "Not compared".

`at` and `pinned_at` are `<file>:<line>` upstream and at the pin, with `/` on
every system, null when the extractor found no definition (a name passed on
from another package) and left out on a side without the name. `documented` is
the `<file>:<line>` in the skill that first writes the name as code, or null.
`covered` says the brief covers the name on a side that has it. `added` lists
the covered new names and `new_outside_scope` counts the others. `removed`
and `changed` list the names that are covered or documented. `unread` lists
the covered ones, and `unread_outside_scope` counts the documented ones the
brief leaves outside. A name that is neither covered nor documented, and is
not new, is in no list and no count. `side` is `pinned`, `upstream` or `both`.
Every list is sorted, whatever order the extractions list files in.

Public names
------------

The public names of a side are the `public` and `other_definitions` rows of
its `entry_point_diff`, with the members of each namespace the extractor read;
in a language with no entry point, every record of `exports`. A name is
covered when one of its definitions is in a file the brief covers, by the rule
of the extractor's own `effective_denominator` (scope.include less
scope.exclude, narrowed by scope.tier_a_include when that is the count's
basis), so the covered names are exactly that many. The name of a namespace
that an entry point itself gives is compared too, and never covered: that
number counts its members. A name is new when only upstream has it, and gone
when only the pin has it, though its definition may stay in its file.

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
  moved                   not counted: a declaration's file is not where its users import it from,
                          but in a language with no entry point, see "Not compared". A moved
                          declaration is compared, so a change in it counts
  ambiguous_names         not counted: several definitions left their file, so none can be
                          paired. In `unread`, when no other definition of the name was paired
  label_changes           not counted: how the extraction was made, not what it says
  signature_unverified    not counted: a part that one side alone holds says nothing
  not_public, no_source_file, folded_variants
                          never filled: an extraction lacks the marks they read

What the diff is given is the declaration as a user of the name sees it, so
how the source is written is no change: no comment, no body, no constant's
value, no name of its own (`Old as Client` may become `New as Client`), no
difference of spacing or of a last comma, `function f(a) {` and
`const f = (a) =>` read alike, and an `export { a, b }` list is read at the
declaration it names. A constant that states its type is that type alone. A
re-export has no declaration of its own and is left out: `'./constants'`
becoming `'./constants.ts'` is no change.

`unread`
--------

  - a name public on both sides with no declaration on one of them, or with none
    for a definition that stayed in its file: the file is out of the brief's
    scope, another package gives the name, no recipe records it, such as a
    Python constant or a `_private` function under a public name, or it is a
    constant whose value starts on the next line;
  - one whose declaration was not read to its end, with no difference in what
    was: a function's parameters (an `export { f }` list gives one line of
    them), what a class or an interface extends when its `{` is not on the
    line, a constant's stated type, or a type one side goes on with;
  - one that is a value on one side and a type on the other: a TypeScript file
    may hold both under one name, and an extraction holds the first;
  - one that only one side has, while the other did not read what may give it:
    an `export *` in the same entry point that only the first side could follow,
    a subpath with no file, a namespace with its members unread, a file or barrel
    with `syntax-errors`, or a package it read nothing of, where an include
    pattern that matches files in scope in that package's folder does so on the
    first side alone (in Go and in a language with no entry point, where only files
    in scope are read, a file whose include pattern matches on the first side alone).

`not_followed` names each entry point and the module in it that a side could
not follow (an `export *` or a namespace of another package, or null for a
subpath with no file). Names behind one that neither side followed are in no
other list, and a name that moved behind it is gone. `unmatched_include` names
each include pattern that only the other side's files match: correct the brief.

Not compared
------------

No list has a change of these: the members of a class, and of an interface, an
enum or an object type written over several lines; the lines of a type after
its first; a second definition in one file (an overload, the other arm of an
`if` or a `cfg`); decorators; constant values; what a body does (a default set
there included); Rust `where` clauses and the comma of a tuple of one; a
TypeScript `this` parameter; one quote character for the other; an anonymous
default export; deprecations and behavior; the name of a namespace inside a
namespace, whose members stand in the outer one; and which entry point a name
comes through. An extraction holds one for each name, so a name that leaves one
entry point, subpath or namespace and stays public through another is not seen,
nor is a renamed subpath or package whose names stay public, nor, in a language
with no entry point, a renamed file.

A name can look gone, or new, that is not: a Python package that begins to
load names lazily; a star the extractor does not record (Python's of another
package, Rust's inside a module, one in a module of a namespace), and a change
behind such a star is not seen either; a Go function that moved to a file of
its package the brief does not cover; a file out of scope that is broken or
not UTF-8; a broken barrel that is neither the entry point nor the module it
names, or that is reached by `..` or `.` alone; or a package whose files all
left the scope while the include pattern still matches those of another. A name
can look changed when one side did not read its package and another package
gives the same name there. When the tier A list matches files on one side only,
the other side covers the whole scope. A code block in a quote is prose to
`documented`.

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
                        entry point status `empty-barrel`
  entry-points-differ   a language has entry points on one side and none on the other, where
                        every exported name is public: the two lists do not compare

A file with `syntax-errors` is no reason to refuse: the parser reads on, and
valid source can have one. Nor is a warning about the brief: `unmatched_include`
has the one that can hide a name.
"""

from __future__ import annotations

import importlib.util
import posixpath
import re
import sys
from collections.abc import Callable, Iterator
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

# The scripts the answer depends on, beside the extractions and the skill: a saved result is out of date when one changes.
ANSWER_SCRIPTS = (
    "skf-detect-docs.py",
    "skf-drift-sentinel.py",
    "skf-extract-public-api.py",
    "skf-extraction-inventory.py",
    "skf-names-present.py",
    "skf-resolve-authoritative-files.py",
    "skf-structural-diff.py",
)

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


def _rows(extraction: dict) -> Iterator[tuple[int, dict]]:
    """(rank, row) of each definition of a public name: the `public` rows, the
    `other_definitions`, and in a language with no entry point, where `public`
    holds one definition of a name and there are no others, the exports."""
    for rank, key in enumerate(("public", "other_definitions")):
        for row in extraction["entry_point_diff"][key]:
            yield rank, row
    statuses = extraction["entry_points"]["by_language"]
    family_of = _sibling("skf-extract-public-api.py").FAMILY_OF
    for export in extraction["exports"]:
        if statuses.get(family_of.get(export["language"])) == "no-entry-point":
            yield 2, {"name": export["export_name"], "entry": None, "file": export["source_file"],
                      "line": export["source_line"]}


_MODULE_RE = re.compile(r"(?:/index)?(?:\.(?:d\.)?[cm]?[jt]sx?)?$")


def _module(path: str) -> tuple[str, str]:
    """A JavaScript file as an import names it: `src/a.ts` and `src/a/index.ts` are both `src/a`."""
    return "module", _MODULE_RE.sub("", posixpath.normpath(path), count=1)


def public_names(extraction: dict) -> dict[str, dict]:
    """{name: {covered, definitions, at, through, namespace}} of the names the entry points give.

    `definitions` holds the (file, name there) of each; `at` is the first of them
    by file and line, a covered one before any other and the `public` row's
    before the rest; `through` holds where the name comes out: its entry point's
    file, package and subpath, the module that one takes it from, and its
    namespace; `namespace` says the name is one. A namespace is never covered:
    the extractor counts its members.
    """
    covers, subpaths = _covers(extraction), _subpaths(extraction)
    names: dict[str, dict] = {}
    best: dict[str, tuple] = {}

    def held(name: str, through: set[tuple], place: tuple | None) -> dict:
        one = names.setdefault(name, {"covered": False, "definitions": set(), "at": None, "through": set(),
                                      "namespace": False})
        one["through"] |= through
        if place and (name not in best or place < best[name]):
            best[name] = place
            one["at"] = f"{place[2]}:{place[3]}"
        return one

    for rank, row in _rows(extraction):
        through = {("entry", row["entry"]), *subpaths.get(row["entry"], ())}
        if re.match(r"\.\.?/", row.get("from") or ""):
            through.add(_module(posixpath.join(posixpath.dirname(row["entry"]), row["from"])))
        items = [row]
        if row.get("via") == "namespace":
            at = (True, 3, row["file"], row.get("line") or 1) if row.get("file") else None
            held(row["name"], through, at)["namespace"] = True
            if isinstance(row.get("members"), list):
                items, through = row["members"], {*through, ("namespace", row["name"])}
        for item in items:
            file = item.get("file")
            covered = bool(file) and covers(file)
            one = held(item["name"], through, (not covered, rank, file, item.get("line") or 1) if file else None)
            if file:
                one["covered"] |= covered and rank < 2  # the extractor counts no other row
                one["definitions"].add((file, item.get("local") or item["name"]))
    return names


# --------------------------------------------------------------------------
# What a side did not read
# --------------------------------------------------------------------------


def _unfollowed(extraction: dict) -> dict[tuple, tuple]:
    """{(a place names come out of, what the extractor could not follow there):
    (entry, module) to show for it}, for each that may give more names than it
    found: a subpath with no file, a namespace whose members it did not read, an
    `export *` from another package."""
    subpaths = _subpaths(extraction)
    places: dict[tuple, tuple] = {}
    for row in extraction["entry_point_diff"]["public"]:
        if row.get("via") == "namespace" and not isinstance(row.get("members"), list):
            places[("namespace", row["name"]), None] = (row["entry"], row.get("from"))
    for item in extraction["entry_points"]["unresolved"]:
        if "subpath" in item:
            shown = (posixpath.normpath(posixpath.join(item["package"], item["subpath"] or "")), None)
            places[("subpath", item["package"], item["subpath"]), None] = shown
        elif item["name"] == "*":
            for place in {("entry", item["entry"]), *subpaths.get(item["entry"], ())}:
                places[place, item["from"]] = (item["entry"], item["from"])
    return places


def _not_followed(pinned: dict, upstream: dict) -> list[dict]:
    """Each entry and module that a side could not follow, with the side or sides."""
    here, there = (set(_unfollowed(side).values()) for side in (pinned, upstream))
    return [{"entry": entry, "from": source, "side": "both" if (entry, source) in here & there
             else "pinned" if (entry, source) in here else "upstream"}
            for entry, source in sorted(here | there, key=lambda shown: (shown[0] or "", shown[1] or ""))]


def _lost_patterns(extraction: dict, other: dict) -> list[str]:
    """The include patterns that match no file here and some on the other side."""
    return sorted(set(extraction["scope"].get("unmatched_include") or ())
                  - set(other["scope"].get("unmatched_include") or ()))


def _may_hold(extraction: dict, other: dict) -> Callable[[dict], bool]:
    """Whether a name that only `other` shows may be public in `extraction` too,
    in what it did not read."""
    glob_match = _sibling("skf-resolve-authoritative-files.py").glob_match
    places = {place for place, _ in _unfollowed(extraction).keys() - _unfollowed(other).keys()}
    half_read = {place[1] for place in places if place[0] == "subpath"}  # packages with a subpath, or a pattern, of no file
    doors = {door for subpaths in _subpaths(extraction).values() for door in subpaths}
    packages = {door[1] for door in doors}
    lost = _lost_patterns(extraction, other)
    missed = {file for file in other["files_in_scope_list"] if any(glob_match(file, pattern) for pattern in lost)}
    broken = {item["file"] for item in extraction["file_issues"] if item["issue"] == "syntax-errors"}
    behind = places | {place for file in broken for place in (("entry", file), _module(file))}

    def may_hold(held: dict) -> bool:
        through, files = held["through"], {file for file, _ in held["definitions"]}
        inside = {place[1] for place in through if place[0] == "subpath"}
        if through & behind or files & broken or (inside & half_read and not through & doors):
            return True
        if inside:  # the extractor reads the entry points of a package only when it has a file in scope
            return any(package == "." or file.startswith(f"{package}/") for package in inside - packages for file in missed)
        return bool(files & missed)

    return may_hold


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
# A function's header that ends so is cut in the middle.
_GOES_ON_RE = re.compile(r"(?:=>|[=|&?:,.]|\b(?:extends|keyof|typeof|infer|readonly|is|in))\s*$")
_WITHIN_WORD_RE = re.compile(r"(?<=[\w$])(?=[\w$])")
# The others are JavaScript's family, where a header may go on over lines with no bracket open.
_ONE_LINE_OR_BRACKETS = frozenset({"python", "go"})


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
    """`text` less its comments. The extractor drops Python's itself, and leaves
    the backslash of a line that goes on."""
    if language == "python":
        return text.replace("\\ ", " ")
    strings = _STRINGS.get(language, _JS_STRING)
    return re.sub(rf"({strings})|/\*.*?(?:\*/|$)|//.*$", lambda m: m.group(1) or " ", text)


def _plain(text: str, language: str) -> str:
    """`text` with no space beside a punctuation mark and no comma before a
    closing bracket, outside its strings. In JavaScript's family a comma and a
    semicolon are a space: either may stand between a type's members, or neither
    when each has a line of its own."""
    strings = _STRINGS.get(language, _JS_STRING)
    space, comma = (r"[\s;]", ",") if language in ("python", "go", "rust") else (r"[\s;,]", "")
    text = re.sub(rf"({strings})|{space}*([\[\]{{}}()<>:|&=?{comma}]){space}*|{space}+",
                  lambda m: m.group(1) or m.group(2) or " ", text).strip()
    return re.sub(rf"({strings})|,(?=[\]}})>])", lambda m: m.group(1) or "", text)


def _shown(kind: str, language: str, words: list[str], rest: str, cut: bool = False, open_: bool = False) -> dict:
    """The declaration that reads `words` and `rest`. `cut`: it may go on past
    what was read. `open_`: and what is missing is none of the limits the module
    docstring lists."""
    return {"type": kind, "language": language, "signature": _plain(" ".join([*words, rest]), language), "params": None,
            "return_type": None, "text": _plain(" ".join([*words, kind, rest]), language).replace('"', "'"),
            "cut": cut or open_, "open": open_}


def _function(language: str, form: str, words: list[str], rest: str) -> dict:
    """The declaration of a function: `rest` is what follows its name, or a
    constant's `=`, from the type parameters on, and `form` what makes a line of
    it the extractor's signature_parts reads."""
    arrow = form.endswith("=")
    if language == "rust":
        rest = re.sub(r"\bmut\s+(?=\w+\s*:)", "", rest)  # `mut x: u8` says nothing to a caller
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
        return _shown("function", language, words, head + listed + tail,
                      open_=not whole or opened or _GOES_ON_RE.search(tail) is not None)
    before = {"python": "->", "rust": "->", "go": " "}.get(language, ":")
    shown = _shown("function", language, words, head + listed + (before + returns if returns else ""))
    return {**shown, "signature": _plain(" ".join([*words, head]), language),
            "params": [{key: _plain(value, language) if isinstance(value, str) else value
                        for key, value in param.items()} for param in params],
            "return_type": _plain(returns or "", language)}


def _declaration(export: dict) -> dict | None:
    """What a user of the name sees of a record's declaration, or None when the
    record holds none: {type, signature, params, return_type, language}, as
    skf-structural-diff.py takes them, with `text`, all that was read of it, and
    _shown's `cut` and `open`.

    A function whose parameters and return type the extractor's reader can read
    has in `signature` only what those two leave out (`async`, the type
    parameters); any other declaration has its `text` there.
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
    may_go_on = language not in _ONE_LINE_OR_BRACKETS
    if keyword in ("const", "let", "var"):
        at, _ = _first(rest, ("=", ";"), language)
        stated, value = rest[:at], rest[at + 1:].strip()
        if stated.strip():  # its type says all a user sees, whatever the value is
            return _shown("const", language, words, stated, open_=may_go_on and at == len(rest))
        if at < len(rest) and not value:  # it stands on the next line, and may be a function
            return None
        written = _FUNCTION_VALUE_RE.match(value)
        if kind != "function" and not written["function"]:
            return _shown(kind, language, words, "")
        words += ["async"] if written["async"] else []
        words += ["*"] if written["many"] else []
        return _function(language, f"function {_NAMED}" if written["function"] else f"const {_NAMED} =", words,
                         value[written.end():])
    if kind == "function":
        words += ["*"] if keyword.endswith("*") else []
        return _function(language, f"{keyword} {_NAMED}", words, rest)
    if kind in ("class", "interface", "enum"):
        at, _ = _first(rest, ("{",), language)
        open_ = may_go_on and at == len(rest)  # what it extends may stand on the next lines
        if kind == "class":
            return _shown(kind, language, words, rest[:at] if rest.strip() != "()" else "", open_=open_)  # `class A():`
        return _shown(kind, language, words, rest, cut=_first(rest, (), language)[1], open_=open_)
    return _shown(kind, language, words, rest,
                  cut=_first(rest, (), language)[1] or (may_go_on and not rest.rstrip().endswith(";")))


def _declarations(extraction: dict, names: dict[str, dict], wanted: set[str]) -> dict[tuple[str, str], dict]:
    """{(name, file): declaration} of the public definitions of `wanted`, each
    under its public name."""
    exports = {(e["source_file"], e["export_name"]): e for e in extraction["exports"]}
    held: dict[tuple[str, str], dict] = {}
    for name in sorted(wanted):
        for file, local in sorted(names[name]["definitions"]):
            export = exports.get((file, local))
            if export is None and f"{local} as {name}" in exports.get((file, name), {"signature": ""})["signature"]:
                export = exports[file, name]  # `export { local as name }`
            declaration = _declaration(export) if export else None
            if declaration is not None:
                held.setdefault((name, file), {"name": name, "file": file, "line": export["source_line"],
                                               **declaration})
    return held


def _differ(a: dict, b: dict) -> bool:
    """Whether what was read of two declarations shows them to differ: one that
    was cut may go on as the other does."""
    if a["params"] is not None and b["params"] is not None:
        return a["signature"] != b["signature"]
    short, long = sorted((a["text"], b["text"]), key=len)
    cut = any(side["cut"] and side["text"] == short for side in (a, b))
    return short != long and not (cut and long.startswith(short) and not _WITHIN_WORD_RE.match(long, len(short)))


def _two_of_one_name(a: dict, b: dict) -> bool:
    """Whether one side's declaration is a value and the other's a type. A
    TypeScript file may hold both under one name (`const A` and `type A`), and
    an extraction holds only the first of the two, so this says nothing."""
    return len({kind in ("interface", "type") for kind in (a["type"], b["type"])}) == 2


def _settled(a: dict, b: dict) -> bool:
    """Whether two declarations that show no difference were read far enough to say that there is none."""
    read = a["params"] is not None and b["params"] is not None
    return read or (a["text"] == b["text"] and not a["open"] and not b["open"])


def changed_definitions(pinned: dict, upstream: dict, pinned_names: dict[str, dict],
                        upstream_names: dict[str, dict]) -> tuple[set[str], set[str]]:
    """(the names public on both sides that are declared differently, those
    the extractions do not settle: a definition has no declaration on both
    sides, or two that were compared may differ in what was not read)."""
    both = pinned_names.keys() & upstream_names.keys()
    before = _declarations(pinned, pinned_names, both)
    after = _declarations(upstream, upstream_names, both)
    diff = _sibling("skf-structural-diff.py")
    found = diff.diff_inventories(list(before.values()), list(after.values()),
                                  signature_format=diff.SIGNATURE_FORMAT)
    pairs = {key: (before[key], after[key]) for key in before.keys() & after.keys()}
    pairs |= {(row["name"], row["current_file"]): (before[row["name"], row["previous_file"]],
                                                   after[row["name"], row["current_file"]]) for row in found["moved"]}
    changed = set()
    for row in found["changed"]:
        pair = pairs[row["name"], row["file"]] if row["field"] in DECLARATION_FIELDS else None
        if pair and not _two_of_one_name(*pair) and (row["field"] != "signature" or _differ(*pair)):
            changed.add(row["name"])
    compared = {name for name, _ in pairs} - {name for (name, _), pair in pairs.items() if not _settled(*pair)}
    compared -= {name for name in both for file, _ in pinned_names[name]["definitions"] & upstream_names[name]["definitions"]
                 if (name, file) not in pairs}
    # A namespace's members are compared, and it has no declaration of its own.
    spaces = {name for name in both if all(side[name]["namespace"] and not side[name]["definitions"]
                                           for side in (pinned_names, upstream_names))}
    return changed, both - changed - compared - spaces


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
    None. Prose does not count: "load-bearing" is not the function `load`. A
    file that is there and cannot be read is an OSError, which names it inside
    the package."""
    written = _sibling("skf-names-present.py").name_written
    code: list[tuple[str, str]] = []
    file = "references"
    try:
        listed = (package / file).iterdir() if (package / file).is_dir() else ()
        references = sorted(f"{file}/{path.name}" for path in listed if path.suffix == ".md" and not path.is_dir())
        for file in ("SKILL.md", *references):
            code.append((file, _code((package / file).read_text(encoding="utf-8-sig"))))
    except (OSError, UnicodeDecodeError) as error:
        why = error.strerror if isinstance(error, OSError) else "it is not UTF-8"
        raise OSError(f"cannot read {file} of the skill: {why}") from None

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
    for names, held, may_hold in ((new, after, _may_hold(pinned, upstream)), (gone, before, _may_hold(upstream, pinned))):
        hidden = {name for name in names if may_hold(held[name])}
        names -= hidden
        unread |= hidden

    lookup = documented(Path(package))

    def listed(names: set[str]) -> list[dict]:
        """A row for each of `names` that the brief covers on a side that has it, or that the skill documents."""
        rows = []
        for name in sorted(names):
            sides = {key: side[name] for key, side in (("pinned_at", before), ("at", after)) if name in side}
            rows.append({"name": name, "covered": any(held["covered"] for held in sides.values()),
                         "documented": lookup(name), **{key: held["at"] for key, held in sides.items()}})
        return [row for row in rows if row["covered"] or row["documented"]]

    added = [{"name": name, "at": after[name]["at"]} for name in sorted(new) if after[name]["covered"]]
    removed, different, unsettled = listed(gone), listed(changed), listed(unread)
    inside = [row for row in unsettled if row["covered"]]
    return {
        "counts": {
            "new": len(added),
            "new_outside_scope": len(new) - len(added),
            "documented_removed": sum(row["documented"] is not None for row in removed),
            "documented_changed": sum(row["documented"] is not None for row in different),
            "unread": len(inside),
            "unread_outside_scope": len(unsettled) - len(inside),
        },
        "names": {"added": added, "removed": removed, "changed": different, "unread": inside},
        "not_followed": _not_followed(pinned, upstream),
        "unmatched_include": [{"pattern": pattern, "side": side}
                              for side, patterns in (("pinned", _lost_patterns(pinned, upstream)),
                                                     ("upstream", _lost_patterns(upstream, pinned)))
                              for pattern in patterns],
    }, None
