# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml"]
# ///
"""SKF Drift Sentinel: has a skill's library moved on, and which public names came, went or changed?

CLI:

  uv run skf-drift-sentinel.py check --project-root <folder> [--skill <name>]... [--sarif <file>]
  uv run skf-drift-sentinel.py line --project-root <folder> [--skill <name>]...

`check` asks the repository of each skill what its newest commit is, compares
the library there with the one the skill was made from, saves the result and
prints one line for each skill. It alone uses the network, so a person or their
scheduled job starts it, never a workflow. `line` prints the same lines from the
saved results, with no git and no network, without what only a check says: why
it failed, and the names of the modules a version did not follow (`Not
followed:`), of which a line keeps the count of those only one version has.
Neither reads with a model, or changes a score, a verdict or an exit code;
Export Skill names the skills to audit in its next steps. Both take every skill
of the project with a metadata.json of Skill Forge's and an active version, or
the ones --skill names, and print first those with the most documented names
gone or changed. Exit codes: 0 every skill has an answer, whatever it says; 1 at
least one check failed (`This check failed:` ends its line), or stdout could not
take the lines, though not when its reader closed it; 2 a usage error, an
unknown --skill and a project that is not set up included; 128 and the signal's
number when one stops a check, whose finished skills stay saved.

A check of one skill
--------------------

  1. A stack, a docs-only skill, a local folder and a skill that records no
     commit or ref are `not applicable`: nothing is asked or saved.
  2. skf-check-workspace-drift.py `upstream`, Audit Skill's rule, says whether
     the remote moved: one `git ls-remote`, from an empty repository. When it
     did not, `up-to-date` is saved.
  3. A saved comparison of the same two commits whose `inputs_sha256` still
     holds is saved again with a new `checked_at`. Nothing is downloaded.
  4. Else skf-source-tree.py `resolve` reads each commit into a tree of its
     own, from SKF's clone when that holds it, which is never moved; a tree of
     another commit is refused. skf-extract-public-api.py (--mode full
     --head-cap 0) extracts both with the skill's current brief, without
     --commonjs first, and only when one has no public names both once more
     with it. compare() says what came, went or changed, unless only one side
     was read as CommonJS: the extractor reads it only where it finds no export.

Everything but the result stands in one folder of the run's own under SKF's
workspace, which a second process removes once the run has ended, also when it
was killed. On Windows, where git runs in a process group of its own, Ctrl-C
stops the run only once the git call it waits for has ended, within that call's
time limit. A run never asks for a password, since nobody may be there: git gets
no terminal prompt and starts no GIT_ASKPASS, SSH_ASKPASS or core.askPass
program, not even one that answers by itself, so git must find the login of a
private library without asking: a credential helper, an ssh agent, ~/.netrc or a
token in the git config. A check that fails leaves the saved result as it is,
but for one thing: when a newer upstream is known and could not be read,
`not-compared` is saved for it, unless a comparison with that same commit is
there.

The saved file
--------------

`{forge_data_folder}/<skill>/<version>/drift-sentinel-result-latest.json`, a
name Rename Skill and Drop Skill take for SKF's own:

  schema_version     1
  checked_at         when the upstream was asked, in UTC
  status             "up-to-date" | "compared" | "not-compared"
  reason             null, or for `not-compared` a key of REASONS
  pinned, upstream   {"ref", "commit"}, as metadata.json and `upstream` name them
  inputs_sha256      one hash of all else the answer depends on: the brief, the skill's
                     Markdown, ANSWER_SCRIPTS, the ast-grep recipes and the ast-grep version,
                     and the Python version when a side holds a module this Python could not
                     parse. Null when no comparison was made, so the next check tries again
  commonjs           whether both sides were read as CommonJS, null when not read; when only
                     one was, false and the reason `commonjs-differs`
  counts, names, not_followed, unmatched_include
                     compare()'s, null unless `compared` (`unmatched_include`: unless read)

`line` takes a file that is missing, broken, of another schema or of another pin,
or whose counts are not those of its names, as `not checked`. The command, the
file and its fields can still change in 14.x.

SARIF
-----

`check --sarif <file>` also writes one SARIF 2.1.0 file with the results of
every skill of the run whose library moved, from its saved result. A file with
no result is a whole file too, and a scanner closes the alerts it does not hold:
so a skill the run leaves out loses its alerts, and one whose newer upstream
could not be compared keeps only its upstream-moved, also when the command exits
0. One whose check failed can lose them until the next good check: its saved
comparison gives way to a newer upstream that could not be read, or there is
none. The file then says that the run failed, with `executionSuccessful` false
and one `toolExecutionNotifications` entry for each such skill, and the command
exits 1. Upload only the file of a full run that exits 0.

It is written in one step, like a saved result, once every skill is checked, and
not when a signal stops the run; when the path is a link, at the file the link
names. A path that cannot be written (a folder, a missing folder, no right to
write there), one that is no regular file, a file of the active version of one
of the project's skills, its brief, its saved result and the file stdout or
stderr goes to are a usage error before any remote is asked; a file that could
not be written at the end leaves the saved results, and the check exits 1. Its
rules, never `error`, which could fail a pipeline over somebody else's release:

  api-removed     warning  a name the skill documents that is gone
  api-changed     warning  a name the skill documents that is declared differently
  upstream-moved  note     a skill whose library moved, compared or not

A result stands in the user's project, where the fix goes: at the line of the
skill's file that first writes the name, looked up when the file is built, or
line 1 of its SKILL.md for upstream-moved, as a URI relative to the project
root, with `/` and each part percent-encoded as its UTF-8 bytes. When the
skill's text cannot be read, the place is the saved one, or line 1 of SKILL.md
when that file or line is gone. A skill outside the project gives results with
no place. A documented name the skill no longer writes gives no result. The
library's files are named in the text.
upstream-moved says the skill's line without its age, then up to SARIF_NAMES of
its new names and of the names it could not compare, each with its place, what
`check` says after `Not followed:`, and the include patterns to correct; the
names not followed and the patterns have no rule of their own. The results of a
skill whose check failed say how old they are. Each result has the same partial
fingerprint under each key of FINGERPRINTS, the first 16 hex digits of the
SHA-256 of `<skill>|<rule>|<name>` (an empty name for upstream-moved), so an
alert is the same one each time the two versions are compared, whatever the
upstream, the pin or the line. A file that cannot be built fails like one that
cannot be written.

The comparison
--------------

  compare(pinned, upstream, package) -> (result, None) or (None, reason)

It reads the two extractions and the skill's folder, with no network, git or
model.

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
    line, a constant's stated type, a type one side goes on with, or, on a line
    of more than 10,000 characters, a parameter list the extraction could not read;
  - one that is a value on one side and a type on the other: a TypeScript file
    may hold both under one name, and an extraction holds the first;
  - one that only one side has, while the other did not read what may give it:
    an `export *` in the same entry point that only the first side could follow,
    a subpath with no file, a namespace with its members unread, a file or barrel
    with `syntax-errors`, or a package it read nothing of, where an include
    pattern that matches files in scope in that package's folder does so on the
    first side alone (in Go and in a language with no entry point, where only files
    in scope are read, a file whose include pattern matches on the first side alone);
  - a `default` that one side lists but leaves out: the brief does not cover it there, an
    entry point gives a whole module, or no file there gives it (the extractor's `default_left_out`).

`not_followed` names each entry point and the module in it that a side could not
follow (an `export *` or a namespace of another package, or null for a subpath
with no file), and what a warning of MISSING_WARNINGS names in a file, without
its line: the module of a star, `__getattr__`, or `export default`. That last
warning names the first entry point alone and counts the others: each of them is
a row at the same file, `export default of entry point <n>`, and these rows pair
by their number, whatever the file. Names behind one
that neither side followed are in no other list, and a name that moved behind it
is gone. `unmatched_include` names each include pattern that only the other
side's files match: correct the brief.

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

A name can look gone, or new, that is not: a Python package that begins to load
names lazily; a star the extractor does not record (Python's of another package,
Rust's inside a module, one in a module of a namespace), and a change behind
such a star is not seen either; a Go function that moved to a file of its
package the brief does not cover; a file out of scope that is broken; a broken
barrel that is neither the entry point nor the module it names, or that is
reached by `..` or `.` alone; or a package whose files all left the scope while
the include pattern still matches those of another. A name can look changed when
one side did not read its package and another package gives the same name there.
Where the extractor warns that a module may give names its list leaves out
(MISSING_WARNINGS: a lazy load, a star of no file it finds, an `export default`
with no name), `not_followed` names the file and what it names there, so a line
counts such a warning that one version alone has. The `export default` warning
names the first such entry point alone and counts the others, so the rows of the
two sides pair by their number: one more on a side is a row of that side, and an
entry point swapped for another, with the same count, gives none. When the tier A list matches files on one side
only, the other side covers the whole scope. A code block in a quote is prose to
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
  no-public-names       for either side: `effective_denominator` is 0
  entry-point-without-names
                        else, for either side: a language has the entry point status
                        `empty-barrel`
  entry-points-differ   a language has entry points on one side and none on the other, where
                        every exported name is public: the two lists do not compare

A file with `syntax-errors` is no reason to refuse: the parser reads on, and
valid source can have one. Nor is a warning about the brief: `unmatched_include`
has the one that can hide a name.
"""

from __future__ import annotations

import argparse
import contextlib
import errno
import hashlib
import importlib.util
import io
import json
import os
import posixpath
import re
import secrets
import signal
import stat
import subprocess
import sys
import tempfile
import time
import unicodedata
import urllib.parse
from collections.abc import Callable, Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import ModuleType
from typing import NamedTuple

sys.dont_write_bytecode = True  # Shipped scripts are consumer files, not a place for interpreter caches.

RESULT_FILE = "drift-sentinel-result-latest.json"
RESULT_BYTES = 8_000_000  # the most `line` reads of one, a hundred times the largest seen
SCHEMA_VERSION = 1
UP_TO_DATE, COMPARED, NOT_COMPARED = "up-to-date", "compared", "not-compared"
EXTRACTION_FAILED = "extraction-failed"
NO_PUBLIC_NAMES = "no-public-names"
ENTRY_POINT_WITHOUT_NAMES = "entry-point-without-names"
ENTRY_POINTS_DIFFER = "entry-points-differ"
NO_BRIEF = "no-brief"
SOURCE_UNAVAILABLE = "source-unavailable"
COMMONJS_DIFFERS = "commonjs-differs"
# Why two commits were not compared, with the words of the line.
REASONS = {
    NO_PUBLIC_NAMES: "the brief covers no public name Skill Forge can read",
    ENTRY_POINT_WITHOUT_NAMES:
        "the entry points of one of the brief's languages give no public name Skill Forge can read",
    ENTRY_POINTS_DIFFER: "only one of the two versions declares its entry points",
    EXTRACTION_FAILED: "Skill Forge could not read all of the source",
    NO_BRIEF: "the skill has no brief",
    SOURCE_UNAVAILABLE: "the source could not be read",
    COMMONJS_DIFFERS: "only one of the two versions was read as CommonJS",
}
COUNTS = ("new", "new_outside_scope", "documented_removed", "documented_changed", "unread", "unread_outside_scope")
NAME_LISTS = ("added", "removed", "changed", "unread")
MOST = 10**9  # more of anything than a saved result can hold
# The extraction's languages that can hold CommonJS modules.
JAVASCRIPT = frozenset({"javascript", "typescript", "tsx"})
CLEAN_UP = "_clean-up"  # the second process of a check
CLEAN_UP_SECONDS = 60
STOP_SIGNALS = [getattr(signal, name) for name in ("SIGINT", "SIGTERM", "SIGHUP", "SIGBREAK") if hasattr(signal, name)]
SHOWN_CHARACTERS = 100  # the most of one module or file a line shows

# A remote's `user:password@`: after a scheme, and where git names a host it could not look up (git://). It ends
# before the first `/`, `?` or `#`, as git ends it: https://esm.sh/react@18.2.0 holds none.
_USER_RE = re.compile(r"(://|\blook up )[^\s'\"/?#]*@")
# The user part of a skill's own repository address, with or without a scheme, and what may follow its path. A
# password may hold a `/`: the part then ends at the last `@` that no `/` stands before, as one of a scope does.
_LOGIN_RE = re.compile(r"\s*(?P<scheme>[A-Za-z][A-Za-z0-9+.-]*://)?+(?P<user>[^/]*@|[^/]*:.*[^/]@)", re.DOTALL)
_AFTER_PATH_RE = re.compile(r"[?#;].{3,}", re.DOTALL)
_SECRETS: set[str] = set()  # what _remember found in the addresses of the run's skills, cut wherever it stands
# Characters of no width or no mark of their own, beside those of the category Cf, that hide text.
_HIDDEN_RE = re.compile("[\u034f\u115f\u1160\u17b4\u17b5\u180b-\u180f\u2065\u3164\ufe00-\ufe0f\uffa0\ufff0-\ufff8"
                        "\U000e0000-\U000e0fff]")

# The fields of the structural diff's changed rows that say a name is declared
# differently. A closed list: a field or a list it gains later counts for nothing here.
DECLARATION_FIELDS = frozenset({"type", "signature", "params", "return_type"})

# The warning of a module this Python could not parse, which another Python may: the answer then depends on it.
PARSED_IN_PART = "this Python cannot parse it"
PYTHON = f"{sys.version_info.major}.{sys.version_info.minor}"
# What the extractor's warnings say when names may be missing from the entry points' list.
UNREAD_WARNINGS = (
    PARSED_IN_PART,  # a module read from its text, where an assigned name is not seen
    "its entry points are the index files",  # a package.json that cannot be read
    "full mode does not read",  # CommonJS: a use, a value or a module it did not follow
    "gives no name for it",  # CommonJS: a function or class exported with no name
    "read the names it exports, if any, by eye",  # CommonJS: an entry point that gave nothing
)
UNREAD_FILES = frozenset({"missing", "not-utf8", "unreadable"})
# The extractor's warnings that an entry point may give names its list leaves out: the file, and what it names
# there as a row's `from`. The line is left out, so a warning that only moved still pairs with the other side's.
MISSING_WARNINGS = tuple(re.compile(r"(?P<file>.+?) line \d+: " + what) for what in (
    r"`from (?P<module>\S+) import \*` names no file the trace finds",
    r"`export \* from '(?P<module>.*)'` names no file the trace finds",
    r"`(?P<tag>__getattr__)` can give names at run time",
    # It names the first entry point alone, and counts the others.
    r"`(?P<tag>export default)` exports a value with no name of its own(?: \(the first of (?P<count>\d+) such)?",
))

# The scripts an extraction and a comparison load: a saved result is out of date when one changes.
ANSWER_SCRIPTS = (
    "skf-detect-docs.py",
    "skf-detect-workspaces.py",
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
        sys.modules[name] = module  # skf-skill-check.py's dataclasses look the module up while it loads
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
    `export *` from another package, and what a warning of MISSING_WARNINGS names in a file."""
    subpaths = _subpaths(extraction)
    places: dict[tuple, tuple] = {}
    for row in extraction["entry_point_diff"]["public"]:
        if row.get("via") == "namespace" and not isinstance(row.get("members"), list):
            places[("namespace", row["name"]), None] = (row["entry"], row.get("from"))
    for warning in extraction.get("warnings") or ():
        for named in filter(None, (form.match(warning) for form in MISSING_WARNINGS)):
            what = named["module"] if "module" in named.re.groupindex else named["tag"]
            for number in range(2, int(named.groupdict().get("count") or 1) + 1):
                places[("warning", named["file"], number), what] = (named["file"], f"{what} of entry point {number}")
            places[("warning", named["file"]), what] = (named["file"], what)
    for item in extraction["entry_points"]["unresolved"]:
        if "subpath" in item:
            shown = (posixpath.normpath(posixpath.join(item["package"], item["subpath"] or "")), None)
            places[("subpath", item["package"], item["subpath"]), None] = shown
        elif item["name"] == "*":
            for place in {("entry", item["entry"]), *subpaths.get(item["entry"], ())}:
                places[place, item["from"]] = (item["entry"], item["from"])
    return places


_DEFAULT_RE = re.compile(r"export default(?: of entry point (\d+))?")


def _not_followed(pinned: dict, upstream: dict) -> list[dict]:
    """Each entry and module that a side could not follow, with the side or sides. The extractor names the first
    entry point whose `export default` has no name and counts the others, so those rows pair by their number and
    not by the file, which changes with the first: the first rows of the side with more are `both` with upstream's
    place, and the rest are that side's own. The sides pair by the module as the source writes it, and here alone,
    where every row is made, it loses the password of an address."""
    here, there = (set(_unfollowed(side).values()) for side in (pinned, upstream))
    rows = [(entry, source, "both" if (entry, source) in here & there else "pinned" if (entry, source) in here
             else "upstream") for entry, source in here | there if not _DEFAULT_RE.fullmatch(source or "")]
    defaults = [sorted((shown for shown in side if _DEFAULT_RE.fullmatch(shown[1] or "")),
                       key=lambda shown: int(_DEFAULT_RE.fullmatch(shown[1])[1] or 1)) for side in (here, there)]
    paired = min(map(len, defaults))
    rows += [(*shown, "both") for shown in defaults[1][:paired]]
    rows += [(*shown, side) for side, shown_rows in zip(("pinned", "upstream"), defaults, strict=True)
             for shown in shown_rows[paired:]]
    return [{"entry": entry, "from": source and _without_user(source), "side": side}
            for entry, source, side in sorted(rows, key=lambda row: (row[0] or "", row[1] or ""))]


def _lost_patterns(extraction: dict, other: dict) -> list[str]:
    """The include patterns that match no file here and some on the other side."""
    return sorted(set(extraction["scope"].get("unmatched_include") or ())
                  - set(other["scope"].get("unmatched_include") or ()))


def _unmatched(pinned: dict, upstream: dict) -> list[dict]:
    """Each include pattern that only the other side's files match, with the side it matches nothing on."""
    return [{"pattern": pattern, "side": side} for side, one, other in (("pinned", pinned, upstream),
                                                                        ("upstream", upstream, pinned))
            for pattern in _lost_patterns(one, other)]


def _may_hold(extraction: dict, other: dict) -> Callable[[str, dict], bool]:
    """Whether a name that only `other` shows may be public in `extraction` too,
    in what it did not read, or is a default left out of it (`default_left_out`)."""
    glob_match = _sibling("skf-resolve-authoritative-files.py").glob_match
    places = {place for place, _ in _unfollowed(extraction).keys() - _unfollowed(other).keys()}
    half_read = {place[1] for place in places if place[0] == "subpath"}  # packages with a subpath, or a pattern, of no file
    doors = {door for subpaths in _subpaths(extraction).values() for door in subpaths}
    packages = {door[1] for door in doors}
    lost = _lost_patterns(extraction, other)
    missed = {file for file in other["files_in_scope_list"] if any(glob_match(file, pattern) for pattern in lost)}
    broken = {item["file"] for item in extraction["file_issues"] if item["issue"] == "syntax-errors"}
    behind = places | {place for file in broken for place in (("entry", file), _module(file))}

    def may_hold(name: str, held: dict) -> bool:
        if name == "default" and extraction["entry_points"].get("default_left_out"):
            return True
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


def _function(language: str, form: str, words: list[str], rest: str, known: tuple | None) -> dict:
    """The declaration of a function: `rest` is what follows its name, or a
    constant's `=`, from the type parameters on, and `form` what makes a line of
    it the extractor's signature_parts reads. `known`: the parameters and the
    return type of its record, when `rest` does not reach their end."""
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
    params, returns = known or _sibling("skf-extract-public-api.py").signature_parts(line, language, _NAMED)
    if known and (params is None or at == len(rest)):  # the type parameters go on past what was kept
        return {**_shown("function", language, [], "", open_=True), "text": ""}  # it may be any other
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


def _source(export: dict) -> str | None:
    """The text of a record that holds its declaration."""
    listed = export.get("ast_node_type") == "export_specifier"  # its own signature is the `export { ... }` list
    return export.get("declaration_signature_line") if listed else export["signature"]


def _beside_a_cut(export: dict) -> dict | None:
    """_declaration of a name of whose line one side, or both, holds a part: a
    bundler's line of many declarations, as a rule, so it is read from the
    name's own on. A function has the parameters and the return type of its
    record, which were read from the whole line. A declaration the part does not
    reach the end of is compared by `line_hash`, the hash of the line."""
    source, runner, name = _source(export), _sibling("skf-extract-public-api.py"), export["export_name"]
    if not isinstance(source, str):
        return None
    if export.get("ast_node_type") == "export_specifier":
        local = re.search(rf"([\w$]+)\s+as\s+{re.escape(name)}(?![\w$])", export["signature"])
        name = local[1] if local else name
    mark, language = runner.CUT_MARK_RE.search(source), export["language"]
    kept = source[:mark.start()] if mark else source
    own = next((found.start() for found in _DECLARES_RE.finditer(kept) if found["name"] == name), 0)
    params = export["params"] and [{key: _without_comments(value, language) if isinstance(value, str) else value
                                    for key, value in param.items()} for param in export["params"]]
    shown = _declaration({**export, "signature": kept[own:], "ast_node_type": None},
                         (params, _without_comments(export["return_type"] or "", language)))
    said = mark[1] if mark else runner.line_hash(source)
    if shown and shown["type"] != "function" and (shown["open"] or shown["type"] not in ("class", "const")):
        shown = _shown(shown["type"], language, [], said)
    return shown and {**shown, "line_hash": said}


def _declaration(export: dict, known: tuple | None = None) -> dict | None:
    """What a user of the name sees of a record's declaration, or None when the
    record holds none: {type, signature, params, return_type, language}, as
    skf-structural-diff.py takes them, with `text`, all that was read of it, and
    _shown's `cut` and `open`.

    A function whose parameters and return type the extractor's reader can read
    has in `signature` only what those two leave out (`async`, the type
    parameters); any other declaration has its `text` there. `known`: _function's.
    """
    language, kind, source = export["language"], export["export_type"], _source(export)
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
                         value[written.end():], known)
    if kind == "function":
        words += ["*"] if keyword.endswith("*") else []
        return _function(language, f"{keyword} {_NAMED}", words, rest, known)
    if kind in ("class", "interface", "enum"):
        at, _ = _first(rest, ("{",), language)
        open_ = may_go_on and at == len(rest)  # what it extends may stand on the next lines
        if kind == "class":
            return _shown(kind, language, words, rest[:at] if rest.strip() != "()" else "", open_=open_)  # `class A():`
        return _shown(kind, language, words, rest, cut=_first(rest, (), language)[1], open_=open_)
    return _shown(kind, language, words, rest,
                  cut=_first(rest, (), language)[1] or (may_go_on and not rest.rstrip().endswith(";")))


def _declarations(extraction: dict, names: dict[str, dict], wanted: set[str],
                  cut: set[str]) -> dict[tuple[str, str], dict]:
    """{(name, file): declaration} of the public definitions of `wanted`, each
    under its public name. `cut`: the exports of whose line a side holds a part."""
    exports = {(e["source_file"], e["export_name"]): e for e in extraction["exports"]}
    held: dict[tuple[str, str], dict] = {}
    for name in sorted(wanted):
        for file, local in sorted(names[name]["definitions"]):
            export = exports.get((file, local))
            if export is None and f"{local} as {name}" in exports.get((file, name), {"signature": ""})["signature"]:
                export = exports[file, name]  # `export { local as name }`
            read = _beside_a_cut if export and export["export_name"] in cut else _declaration
            declaration = read(export) if export else None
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
    same = a["text"] == b["text"] and not a["open"] and not b["open"]
    return read or same or a.get("line_hash") == b.get("line_hash") is not None


def changed_definitions(pinned: dict, upstream: dict, pinned_names: dict[str, dict],
                        upstream_names: dict[str, dict]) -> tuple[set[str], set[str]]:
    """(the names public on both sides that are declared differently, those
    the extractions do not settle: a definition has no declaration on both
    sides, or two that were compared may differ in what was not read)."""
    both = pinned_names.keys() & upstream_names.keys()
    mark = _sibling("skf-extract-public-api.py").CUT_MARK_RE
    cut = {e["export_name"] for side in (pinned, upstream) for e in side["exports"] if mark.search(_source(e) or "")}
    before = _declarations(pinned, pinned_names, both, cut)
    after = _declarations(upstream, upstream_names, both, cut)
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


def _name(path: Path) -> str:
    """A file's name as its bytes say in UTF-8, whatever the locale decoded them as: the same in a citation and in
    the hash on every system."""
    return os.fsencode(path.name).decode("utf-8", "surrogateescape")


def _markdown(package: Path) -> list[tuple[str, str]]:
    """(file, text) of SKILL.md and then references/*.md by file name. A file
    that is there and cannot be read is an OSError, which names it inside the
    package."""
    texts, file = [], "references"
    try:
        listed = (package / file).iterdir() if (package / file).is_dir() else ()
        references = sorted((f"{file}/{_name(path)}", path) for path in listed
                            if path.suffix == ".md" and not path.is_dir())
        for file, path in (("SKILL.md", package / "SKILL.md"), *references):
            texts.append((file, path.read_text(encoding="utf-8-sig")))
    except (OSError, UnicodeDecodeError) as error:
        why = error.strerror if isinstance(error, OSError) else "it is not UTF-8"
        raise OSError(f"cannot read {file} of the skill: {why}") from None
    return texts


def documented(package: Path) -> Callable[[str], str | None]:
    """A lookup: the `<file>:<line>` that first writes a name as code, inline or
    in a fenced block, in the skill's _markdown, or None. Prose does not count:
    "load-bearing" is not the function `load`."""
    written = _sibling("skf-names-present.py").name_written
    code = [(file, _code(text)) for file, text in _markdown(package)]

    def lookup(name: str) -> str | None:
        for file, text in code:
            if name and name in text and written(name, text):
                return next((f"{file}:{n}" for n, line in enumerate(text.split("\n"), start=1) if written(name, line)),
                            None)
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
    if any(not side["counts"]["effective_denominator"] for side in sides):
        return NO_PUBLIC_NAMES
    if any("empty-barrel" in status.values() for status in statuses):
        return ENTRY_POINT_WITHOUT_NAMES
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
        hidden = {name for name in names if may_hold(name, held[name])}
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
        "unmatched_include": _unmatched(pinned, upstream),
    }, None


# --------------------------------------------------------------------------
# The skills of a project
# --------------------------------------------------------------------------


class _UsageError(Exception):
    """Exit 2: the project or a --skill cannot be read as asked."""


class Skill(NamedTuple):
    """One skill of the project, at its active version."""

    name: str
    package: Path  # the folder that holds its SKILL.md
    brief: Path
    result: Path  # its saved result
    metadata: dict


def skills_of(project_root: Path, wanted: list[str]) -> list[Skill]:
    """The skills Skill Forge made in the project, or those of `wanted`, by name."""
    preflight, root = _sibling("skf-preflight.py"), project_root.resolve()
    # load_config reads these tables too, and runs git for the author's name, which `line` must not.
    tables, halt = preflight.resolve_config_tables(root)
    if halt:
        raise _UsageError(halt["error"])
    folders = []
    for key in ("skills_output_folder", "forge_data_folder"):
        value = tables[preflight.SKF_TABLE].get(key)
        folder, placeholder = preflight.resolve_folder(value if isinstance(value, str) else "", root)
        if placeholder or not folder:
            raise _UsageError(f"{key} is not a folder in [modules.skf]. {preflight.SETUP_REMEDY}")
        folders.append(Path(folder))
    skills_folder, forge_folder = folders
    inventory = _sibling("skf-skill-inventory.py")
    entries = inventory.scan_inventory(skills_folder).get("skills", [])  # no folder yet: no skill
    skills = {}
    for entry in entries:
        if entry["skf_skill"] and entry["active_version"]:
            name, version, package = entry["name"], entry["active_version"], Path(entry["active_path"])
            metadata = inventory.read_json_file(package / "metadata.json")[0]
            forge = forge_folder / name
            skills[name] = Skill(name, package, forge / "skill-brief.yaml",
                                 (forge if version == "flat" else forge / version) / RESULT_FILE,
                                 metadata if isinstance(metadata, dict) else {})
    for name in wanted:
        if name not in skills:
            raise _UsageError(f"no skill {name} with an active version that Skill Forge made is in {skills_folder}")
    return [skills[name] for name in sorted(set(wanted) or skills)]


def _remember(repo: str) -> None:
    """Have the secrets of a skill's repository address cut from all that is shown: a login that _USER_RE would not
    find (with no scheme before it, or with a quote, a blank, a `/`, a `?` or a `#` in it), and a token after the path.
    git may show either as the address writes it or with its %XX decoded."""
    login = _LOGIN_RE.match(repo)
    if login and re.search(r"[:\s'\"/?#]" if login["scheme"] else ":", urllib.parse.unquote(login["user"])):
        _SECRETS.update((login["user"], urllib.parse.unquote(login["user"])))
    if token := _AFTER_PATH_RE.search(repo, login.end() if login else 0):
        _SECRETS.update((token[0], urllib.parse.unquote(token[0])))


def source_of(metadata: dict) -> tuple[dict | None, str | None]:
    """({"repo", "ref", "commit"} the skill was made from, None), or (None,
    why no upstream can be asked for it)."""
    repo, ref, commit = (value.strip() if isinstance(value := metadata.get(f"source_{key}"), str) else ""
                         for key in ("repo", "ref", "commit"))
    _remember(repo)
    if metadata.get("skill_type") == "stack":
        return None, "a stack has no single source"
    if "docs-only" in (metadata.get("scope_type"), metadata.get("source_type")):
        return None, "the source is documentation only"
    if "local" in (ref.lower(), commit.lower()):
        return None, "the source is a local folder"
    if repo and _sibling("skf-source-tree.py").parse_remote(repo) is None:
        # A scheme (but file:), a transport or `user@host:` says that the address is a remote's, of a form not read.
        remote = re.match(r"(?!file:)[A-Za-z][A-Za-z0-9+.-]*://|[^/\\@\s]+@[^/\\:\s]+:|\w+::", repo, re.IGNORECASE)
        return None, "Skill Forge cannot read its repository address" if remote else "the source is a local folder"
    if not repo or ref.lower() in ("", "null", "none") or not re.fullmatch(r"[0-9A-Fa-f]{7,40}", commit):
        return None, "its metadata.json does not record which repository and commit it was made from"
    return {"repo": repo, "ref": ref, "commit": commit}, None


# --------------------------------------------------------------------------
# The saved result
# --------------------------------------------------------------------------


def _pin(source: dict) -> dict:
    return {"ref": source["ref"], "commit": source["commit"]}


# Where a skill writes a name, as documented() gives it: SKILL.md or a file of references/, whose name may hold all
# but a `/` on Linux and macOS, and its line. No file name has the surrogates left out: _name gives a byte that is no
# UTF-8 as one of U+DC80 to U+DCFF.
_DOCUMENTED_RE = re.compile(r"(?:SKILL\.md|references/[^/\ud800-\udc7f\udd00-\udfff]+\.md):[1-9][0-9]{0,8}")


def _names_hold(names: object, counts: dict) -> bool:
    """Whether a comparison's `names` has its four lists, of rows whose places are text or null, and the counts
    that compare() takes from them."""
    if not isinstance(names, dict) or not all(isinstance(names.get(key), list) for key in NAME_LISTS):
        return False
    for row in (row for key in NAME_LISTS for row in names[key]):
        if not isinstance(row, dict) or not isinstance(row.get("name"), str) or not all(
                isinstance(row.get(part), (str, type(None))) for part in ("documented", "at", "pinned_at")):
            return False
        if row.get("documented") is not None and not _DOCUMENTED_RE.fullmatch(row["documented"]):
            return False
    documented = [sum(row.get("documented") is not None for row in names[key]) for key in ("removed", "changed")]
    return [counts["new"], counts["unread"], *documented] == [
        len(names["added"]), len(names["unread"]), counts["documented_removed"], counts["documented_changed"]]


def _is_result(saved: object) -> bool:
    """Whether a value read from a file has all that a line or the SARIF file reads in it, as compare() and
    check() write it. Anyone may have written the file."""
    if not isinstance(saved, dict) or type(saved.get("schema_version")) is not int or (
            saved["schema_version"] != SCHEMA_VERSION):
        return False
    for key in ("pinned", "upstream"):
        ref = saved.get(key)
        if not isinstance(ref, dict) or not all(isinstance(ref.get(part), str) and ref[part]
                                                for part in ("ref", "commit")):
            return False
    for key, parts in (("unmatched_include", ("pattern", "side")), ("not_followed", ("entry", "side"))):
        rows = saved.get(key)
        if rows is not None and not (isinstance(rows, list) and all(
                isinstance(row, dict) and all(isinstance(row.get(part), str) for part in parts)
                and isinstance(row.get("from"), (str, type(None))) for row in rows)):
            return False
    if _days_since(saved.get("checked_at")) is None:
        return False
    counts, reason = saved.get("counts"), saved.get("reason")
    if saved.get("status") == COMPARED:
        return (isinstance(counts, dict) and all(type(counts.get(key)) is int and 0 <= counts[key] < MOST
                                                 for key in COUNTS) and _names_hold(saved.get("names"), counts))
    return (saved.get("status") == UP_TO_DATE and saved["upstream"] == saved["pinned"]) or (
        saved.get("status") == NOT_COMPARED and isinstance(reason, str) and reason in REASONS)


def read_result(skill: Skill, source: dict) -> dict | None:
    """The saved result of the skill's present pin, or None when there is none that can be read."""
    try:
        with open(skill.result, "rb") as file:
            saved = json.loads(file.read(RESULT_BYTES))
    except (OSError, ValueError, RecursionError):  # cut at RESULT_BYTES, it is no JSON
        return None
    return saved if _is_result(saved) and saved["pinned"] == _pin(source) else None


def _write_result(skill: Skill, result: dict, run: _Run) -> dict:
    """Save `result` in one step: another run of the same skill sees it whole, or the one before it. Not for a
    skill that is no longer there: its forge folder would come back, and stop a rename to its name."""
    if not skill.package.is_dir():
        raise _CheckFailed("the skill is no longer there: it was dropped or renamed while the check ran")
    skill.result.parent.mkdir(parents=True, exist_ok=True)
    _write_whole(skill.result, json.dumps(result, indent=2) + "\n", run)
    return result


def _temporary(target: Path) -> Path:
    """Where `target` is written before it takes its place: a name of its own, so two runs never share one."""
    return target.with_name(f"{target.name}.skf-tmp-{secrets.token_hex(4)}")


def _write_whole(target: Path, text: str, run: _Run) -> None:
    """Write `text` at `target` in one step: a reader sees it whole, or the file before it. The second process
    knows the temporary file."""
    temporary = _temporary(target)
    run.will_leave(temporary)
    try:
        with open(temporary, "w", encoding="utf-8", newline="\n") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        for wait in (0.02, 0.05, 0.1, 0.2, 0.4, 0.8, 1.6, None):
            try:
                os.replace(temporary, target)
                break
            except PermissionError:  # Windows, while another process reads the file
                if os.name != "nt" or wait is None:
                    raise
                time.sleep(wait)
    finally:
        temporary.unlink(missing_ok=True)


# --------------------------------------------------------------------------
# The lines
# --------------------------------------------------------------------------


def _days_since(checked_at: object) -> int | None:
    """Days by the calendar here, 0 for a time up to a day ahead (another machine's clock), or None when
    `checked_at` is no time, or one later than that."""
    try:
        then, now = datetime.fromisoformat(checked_at).astimezone(), datetime.now().astimezone()
        if then > now + timedelta(days=1):
            return None
    except (TypeError, ValueError, OverflowError):
        return None
    return max(0, (now.date() - then.date()).days)


def _without_user(text: str) -> str:
    """`text` with no `user:password@` of an address, and no secret of a skill's own."""
    for secret in sorted(_SECRETS, key=len, reverse=True):
        text = text.replace(secret, "")
    return _USER_RE.sub(r"\1", text)


def _homes() -> list[str]:
    """The forms of the user's home folder a text may hold, the longest first: as the system gives it and through
    its links, with `/` and with a backslash written once or twice (an OSError doubles it). Empty when there is no
    home to find."""
    try:
        home = str(Path.home())
    except (RuntimeError, KeyError, OSError):  # no HOME, and no entry of the user's in the password file
        return []
    forms = {one.replace("\\", sep) for one in {home, os.path.realpath(home)} for sep in ("\\", "/", r"\\")}
    return sorted(forms - {"", "/", "\\", r"\\"}, key=len, reverse=True)


def _one_line(text: str) -> str:
    """Text from git, a remote or a file as one line to print: no control character and no mark that turns or hides
    text, and no `user:password@`. A result names paths of the library alone, so no home folder of the user's."""
    text = _sibling("skf-skill-check.py").safe_text(" ".join(_without_user(text).split()))
    return _without_user("".join(map(_shown_character, text)))


def _clean(text: str) -> str:
    """_one_line, for a text that may name a path of this machine: with `~` for the user's home folder."""
    text = _one_line(text)
    for form in _homes():
        # Only where a path starts: a home of /root is no part of `cmd/root.go`. One with a drive starts there anyway.
        start = r"(?:(?<![\w.~/\\-])|(?<=://))" if form[0] in "/\\" else r"(?<!\w)"
        text = re.sub(start + re.escape(form) + r"(?![\w-])", "~", text, flags=re.IGNORECASE if os.name == "nt" else 0)
    return text


def _shown_character(ch: str) -> str:
    """A character, or its escape when it turns or hides text."""
    if unicodedata.category(ch) != "Cf" and not _HIDDEN_RE.match(ch):
        return ch
    return f"\\u{ord(ch):04x}" if ord(ch) < 0x10000 else f"\\U{ord(ch):08x}"


def _cut(text: str) -> str:
    """At most SHOWN_CHARACTERS of a text a library wrote, with no `user:password@`."""
    text = _without_user(text)
    return text if len(text) <= SHOWN_CHARACTERS else text[:SHOWN_CHARACTERS - 3] + "..."


def _quoted(text: str) -> str:
    """A module, a file or a name a library writes, as code in a line: _cut, then no backtick of its own, so that
    Markdown reads no link and no emphasis in it."""
    return "`" + _cut(text).replace("`", "'") + "`"


def _one_begins_the_other(ref: str, commit: str) -> bool:
    ref, commit = ref.lower(), commit.lower()
    return commit.startswith(ref) or ref.startswith(commit)


def _ref(one: dict, other: dict | None = None) -> str:
    """How a line names a ref: by its commit too when the name alone does not say which."""
    ref, at = one["ref"], one["commit"][:8]
    if ref.lower() == "head":
        return f"the default branch at {at}"
    if re.fullmatch(r"[0-9A-Fa-f]{7,40}", ref) and _one_begins_the_other(ref, one["commit"]):
        return ref[:8]  # the commit itself, and not a tag of hex digits such as 20241220120000
    return f"{ref} at {at}" if other and other["ref"] == ref else ref


def _some(number: int, one: str, many: str) -> str:
    return f"{number or 'no'} {many if number > 1 else one}"


def _compared(counts: dict) -> str:
    """What a comparison found, then what it could not compare. It never reads as "no change" when it left
    names unsettled: their count stands beside it."""
    news, touched = counts["new"], counts["documented_removed"] + counts["documented_changed"]
    unread = counts["unread"] + counts["unread_outside_scope"]
    scope = " in the brief's scope" if counts["new_outside_scope"] and not news else ""
    limit = f"; {_some(unread, 'name', 'names')} could not be compared" if unread else ""
    return (f" with {_some(news, 'new name', 'new names')}{scope}; {_some(touched, 'name', 'names')} this skill "
            f"documents changed or went{limit}")


def _one_sided(saved: dict) -> str:
    """What one version alone could not follow: a name may have come or gone there unseen. What neither could
    is `check`'s to say."""
    rows = sum(row["side"] in ("pinned", "upstream") for row in saved.get("not_followed") or ())
    return (f"; {_some(rows, 'module that one version takes names from', 'modules that one version takes names from')}"
            " could not be read" if rows else "")


def _age(saved: dict) -> str:
    days = _days_since(saved["checked_at"])
    return "today" if days == 0 else "yesterday" if days == 1 else f"{days} days ago"


def describe(saved: dict | None, why_not: str | None = None, aged: bool = True) -> str:
    """The line of one skill, after its name; without `(checked <age>)` when not `aged`."""
    if why_not:
        return f"not applicable, {why_not}."
    if saved is None:
        return "not checked. Ask Ferris to check upstream."
    pinned, upstream = saved["pinned"], saved["upstream"]
    if saved["status"] == UP_TO_DATE:
        said = f"up to date with {_ref(pinned)}"
    else:
        said = f"pinned to {_ref(pinned, upstream)}, upstream is {_ref(upstream, pinned)}"
        said += (_compared(saved["counts"]) + _one_sided(saved) if saved["status"] == COMPARED
                 else f", names not compared: {REASONS[saved['reason']]}")
    lost = sum(row["side"] == "upstream" for row in saved.get("unmatched_include") or ())
    patterns = _some(lost, "include pattern of its brief no longer matches",
                     "include patterns of its brief no longer match")
    return f"{said}{f' (checked {_age(saved)})' if aged else ''}." + (
        f" {patterns} a file upstream: correct the brief." if lost else "")


def _drop(stream: object) -> None:
    """Point a stream that cannot be written at the null device, so that the interpreter's last flush of it at
    exit raises nothing (an exit code of 120)."""
    with contextlib.suppress(OSError, ValueError, AttributeError):
        null = os.open(os.devnull, os.O_WRONLY)
        os.dup2(null, stream.fileno())
        os.close(null)


def _say(text: str) -> None:
    """Tell the user on stderr, if it can be written: the run's work does not depend on it."""
    if sys.stderr is None:  # closed: print would write on stdout
        return
    try:
        print(_clean(text), file=sys.stderr, flush=True)
    except (OSError, ValueError):
        _drop(sys.stderr)


def _print_lines(shown: list[tuple[str, dict | None, str]]) -> int:
    """Print (skill, its saved result, its line), the ones with the most documented names gone or changed first.
    0, or 1 when stdout could not take them, but for a reader that closed it, as `| head -1` does."""
    def order(one: tuple[str, dict | None, str]) -> tuple[int, str]:
        counts = one[1]["counts"] if one[1] and one[1]["status"] == COMPARED else {}
        return -counts.get("documented_removed", 0) - counts.get("documented_changed", 0), one[0]

    try:
        for name, _, text in sorted(shown, key=order):
            print(_one_line(f"{name}: {text}"))
        if sys.stdout is not None:
            sys.stdout.flush()
    except (OSError, ValueError) as error:
        _drop(sys.stdout)
        return 0 if _closed_by_its_reader(error) else 1
    return 0


def _closed_by_its_reader(error: Exception, windows: bool = os.name == "nt") -> bool:
    """Whether a write failed only because the reader of a pipe closed it. Windows gives EINVAL there, not EPIPE:
    its C runtime has no errno for the pipe's ERROR_NO_DATA."""
    return isinstance(error, BrokenPipeError) or (
        windows and isinstance(error, OSError) and error.errno == errno.EINVAL)


# --------------------------------------------------------------------------
# One run's folder, and how it ends
# --------------------------------------------------------------------------


class _CheckFailed(Exception):
    """One skill's check failed, and the next one goes on. `reason`: a newer
    upstream is known all the same, and this is why it was not compared."""

    def __init__(self, message: str, reason: str | None = None) -> None:
        super().__init__(message)
        self.reason = reason


class _Stopped(subprocess.TimeoutExpired):
    """A signal stopped the run. The scripts this one runs git and ast-grep
    through stop a command, and all it started, on a TimeoutExpired."""


def _apart() -> dict:
    """How the second process starts: a process group of its own, which Ctrl-C does not reach, and on Windows no
    console, whose closing would end it with this one."""
    if os.name == "nt":
        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW}
    return {"start_new_session": True}


class _Run:
    """The folder that holds all a check makes but the saved results, with a
    second process that removes it, and a result left half written, once this
    one has ended, however it did."""

    def __init__(self) -> None:
        self.trees = _sibling("skf-source-tree.py")
        self.extractor_trees: ModuleType | None = None  # the extractor's own skf-source-tree.py
        self.stopped: int | None = None  # the signal that stopped the run
        self.ending = False

    def __enter__(self) -> _Run:
        self.cleaner = subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), CLEAN_UP], stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **_apart())
        # Should the second process fail too, any later run of a workflow removes a folder of this name after a week.
        self.folder = self.trees._new_run_dir([])
        if self.folder is None:
            self.cleaner.communicate()
            raise OSError("no folder could be made in Skill Forge's workspace or the system temp folder")
        self.will_leave(self.folder)
        self.before = {number: signal.signal(number, self._stop) for number in STOP_SIGNALS
                       if signal.getsignal(number) != signal.SIG_IGN}  # an ignored one stays ignored
        return self

    def _stop(self, number: int, _frame: object) -> None:
        """The first signal ends the run; none cuts its end short. A script may take it for a time limit of its
        own and go on to its next step: after it, no git call with a time limit of skf-source-tree.py starts,
        none of upstream() (_Asking), and nothing of the extractor's (_stoppable)."""
        if self.stopped is None:
            self.stopped = number
            for trees in filter(None, (self.trees, self.extractor_trees)):
                trees._start_clock(0)
            if not self.ending:
                raise _Stopped("check", 0)

    def go_on(self) -> None:
        """Called after each step: a script may have read _Stopped as a time limit of its own."""
        if self.stopped is not None:
            raise _Stopped("check", 0)

    def will_leave(self, path: Path) -> None:
        """Have `path` removed at the end, if it is still there."""
        with contextlib.suppress(OSError):  # the second process is gone: __exit__ does its work
            self.cleaner.stdin.write(json.dumps(str(path)).encode("ascii") + b"\n")
            self.cleaner.stdin.flush()

    def __exit__(self, *_: object) -> None:
        self.ending = True
        with contextlib.suppress(OSError):
            self.cleaner.stdin.close()
        with contextlib.suppress(subprocess.TimeoutExpired):
            self.cleaner.wait(timeout=CLEAN_UP_SECONDS)
        if os.path.lexists(self.folder):
            self.trees._rmtree(self.folder)
        for number, handler in self.before.items():
            # After a stop, a later signal does nothing to the process's exit, interpreter's shutdown included: it
            # puts back the default of a signal a Python function handles, and leaves one ignored as it is.
            signal.signal(number, handler if self.stopped is None else signal.SIG_IGN)


@contextlib.contextmanager
def _no_password_program() -> Iterator[None]:
    """git and ssh with no program to ask for a password, for this run alone: skf-source-tree.py, whose git calls take
    their environment from this process, leaves them to the other workflows. An empty GIT_ASKPASS keeps git from
    core.askPass and SSH_ASKPASS too, and ssh reads the last itself, unless SSH_ASKPASS_REQUIRE is never."""
    asking = {"GIT_ASKPASS": "", "SSH_ASKPASS": None, "SSH_ASKPASS_REQUIRE": "never"}
    kept = {name: os.environ.get(name) for name in asking}

    def put(values: dict[str, str | None]) -> None:
        for name, value in values.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value

    put(asking)
    try:
        yield
    finally:
        put(kept)


def _clean_up() -> int:
    """What _Run's second process does: wait for the first to end, which closes
    stdin, then remove each path it named there. A git the first left behind
    may still write in one, so it looks again."""
    paths = []
    for named in sys.stdin.buffer:
        with contextlib.suppress(ValueError):  # cut where the first process died
            paths.append(json.loads(named))
    trees, until = _sibling("skf-source-tree.py"), time.monotonic() + CLEAN_UP_SECONDS
    while (paths := [path for path in paths if os.path.lexists(path)]) and time.monotonic() < until:
        for path in paths:
            with contextlib.suppress(OSError):
                trees._rmtree(path) if os.path.isdir(path) else os.unlink(path)
        time.sleep(0.2)
    return 0


# --------------------------------------------------------------------------
# One skill's check
# --------------------------------------------------------------------------


class _Asking:
    """skf-source-tree.py as upstream() runs git through it, which reads no time limit: a call that _stop's clock
    leaves no time for does not start, and upstream() takes it for one its own limit stopped."""

    def __init__(self, trees: ModuleType) -> None:
        self.trees = trees

    def __getattr__(self, name: str) -> object:
        return getattr(self.trees, name)

    def _run(self, argv: list[str], timeout: float) -> tuple[int | None, bytes, bytes, bool]:
        if self.trees._cap(timeout) is None:
            return None, b"", b"", False
        return self.trees._run(argv, timeout)


def _ask(source: dict, run: _Run) -> dict:
    """What `upstream` answers for the pin, asked from an empty repository whose origin is the library's."""
    trees, asking = run.trees, run.folder / "asking"
    trees._start_clock(None)  # the last resolve's time limit is not for these
    remote = trees.remote_of(source["repo"])
    made = trees._ok(trees._git(run.folder, "init", "--quiet", "--template=", asking.name))
    drift = _sibling("skf-check-workspace-drift.py")
    drift._SOURCE_TREE = _Asking(trees)
    first = None
    while True:
        _remember(remote.url)
        made = made and trees._ok(trees._git(asking, "config", "remote.origin.url", remote.url))
        run.go_on()
        if not made:
            raise _CheckFailed("git could not make an empty repository to ask from")
        answer = drift.upstream(asking, baseline_commit=source["commit"], baseline_ref=source["ref"])
        run.go_on()
        first = first or answer
        if answer["status"] != "fetch-failed":
            break
        if not trees.another_login_may_read(first["fetch_error"]) or not remote.next():
            raise _CheckFailed(first["fetch_error"] + trees.login_remedy(first["fetch_error"], source["repo"]))
    if answer["status"] == "skipped":
        lost = answer["skip_reason"] == "baseline-ref-missing"
        raise _CheckFailed(f"the remote no longer has {source['ref']}" if lost
                           else f"the upstream check was skipped ({answer['skip_reason']})")
    return answer


def _tree(repo: str, ref: str, commit: str, run: _Run) -> Path:
    """A tree of `repo` at `commit`, read by `ref` when the commit is a short one, or when the remote does not give
    a commit by its id: a server of git protocol 0 gives only the tips of its refs, and the commit an annotated tag
    names is none."""
    trees = run.trees
    wanted = commit.lower()
    if len(wanted) < 40 and re.fullmatch(r"[0-9A-Fa-f]{7,39}", ref) and _one_begins_the_other(ref, wanted):
        raise _CheckFailed(f"metadata.json records only the short commit {commit}, which a remote cannot be asked for",
                           SOURCE_UNAVAILABLE)
    clone = trees.clone_path(trees.parse_remote(repo))  # Skill Forge's own, which resolve only reads
    workspace = os.environ.get("SKF_WORKSPACE")
    os.environ["SKF_WORKSPACE"] = str(run.folder)  # where resolve makes its trees
    try:
        for target in dict.fromkeys([wanted if len(wanted) == 40 else ref, ref]):
            answer = trees.resolve(trees._build_parser().parse_args(
                ["resolve", f"--source-repo={repo}", f"--source-root={clone}", "--timeout=600",
                 f"--target-ref={target}"]))[1]
            run.go_on()
            if answer["status"] == "ready" or answer["reason"] != "fetch-failed" or ref.lower() == "head":
                break
    finally:
        if workspace is None:
            del os.environ["SKF_WORKSPACE"]
        else:
            os.environ["SKF_WORKSPACE"] = workspace
    run.go_on()
    if answer["status"] != "ready":
        raise _CheckFailed(answer["message"] or f"the source could not be read ({answer['skip_reason']})",
                           SOURCE_UNAVAILABLE)
    if answer["tag_resolution"]["status"] != "target-ref" or not answer["source_commit"].startswith(wanted):
        raise _CheckFailed(f"{ref} of the remote is no longer commit {commit}", SOURCE_UNAVAILABLE)
    return Path(answer["tree"])


def _extract(tree: Path, brief: Path, commonjs: bool, run: _Run) -> dict:
    """The full extraction of a tree. One that was cut short is the check's failure, and one that says
    it read a source in part is compare()'s to refuse."""
    out, said = run.folder / "extraction.json", io.StringIO()
    out.unlink(missing_ok=True)  # the other side's is never read for this one
    asked = ["--mode", "full", "--source-root", str(tree), "--brief", str(brief), "--head-cap", "0", "-o", str(out)]
    extractor = _sibling("skf-extract-public-api.py")
    with _stoppable(extractor, run), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(said):
        code = extractor.main([*asked, *(["--commonjs"] if commonjs else [])])
    run.go_on()
    if code == 2:
        raise _CheckFailed(said.getvalue().strip() or "the extractor failed", EXTRACTION_FAILED)
    extraction = json.loads(out.read_text(encoding="utf-8"))
    if extraction["status"] != "ok" or extraction["errors"]:
        error = (extraction["errors"] or [{"detail": extraction["status"]}])[0]
        raise _CheckFailed(f"the source was not read to its end: {error['detail']}", EXTRACTION_FAILED)
    return extraction


@contextlib.contextmanager
def _stoppable(extractor: ModuleType, run: _Run) -> Iterator[None]:
    """The extractor as a stop ends it, which reads a signal in a call as that call's time limit and would go on to
    the next: once the run is stopped, its clock has no time left, so no ast-grep scan starts, and no ast-grep
    --version and no git call of its own either. Its scratch folder stands in the run's folder, which the second
    process removes also after a kill."""
    clock, ast_grep, before = extractor._Clock, extractor._ast_grep, tempfile.tempdir

    class Stoppable(clock):
        def left(self) -> float:
            return 0.0 if run.stopped is not None else super().left()

    run.extractor_trees = extractor._sibling("skf-source-tree.py")
    run.extractor_trees._start_clock(None)
    extractor._Clock = Stoppable
    extractor._ast_grep = lambda: (None, None, None) if run.stopped is not None else ast_grep()
    tempfile.tempdir = str(run.folder)
    try:
        yield
    finally:
        extractor._Clock, extractor._ast_grep, tempfile.tempdir = clock, ast_grep, before


def _inputs(skill: Skill) -> str:
    """One hash of what the answer depends on beside the two commits. A line end
    is none of it: git may write another one on another system."""
    extractor = _sibling("skf-extract-public-api.py")
    executable, version, _ = extractor._ast_grep()
    if executable is None:
        raise _CheckFailed("no ast-grep Skill Forge can run is on PATH, so no source can be read", EXTRACTION_FAILED)
    parts = [("ast-grep", (version or "").encode()), ("brief", skill.brief.read_bytes())]
    parts += [(file, text.encode()) for file, text in _markdown(skill.package)]
    parts += [(file.name, file.read_bytes()) for file in
              (*(Path(__file__).resolve().with_name(script) for script in ANSWER_SCRIPTS), extractor.RECIPES_FILE)]
    digest = hashlib.sha256()
    for name, data in parts:
        data = data.replace(b"\r\n", b"\n")
        digest.update(f"{name}\0{len(data)}\0".encode("utf-8", "surrogateescape") + data)
    return digest.hexdigest()


def _with_python(inputs: str) -> str:
    """The hash of the inputs of a comparison of which a side holds a module this Python could not parse: on
    another Python, the answer may be another one."""
    return hashlib.sha256(f"{inputs}\0python {PYTHON}".encode()).hexdigest()


def _compare_commits(skill: Skill, source: dict, upstream: dict, run: _Run) -> tuple[dict, bool]:
    """(The fields of the result that a comparison of the two commits gives, whether a side holds a module this
    Python could not parse)."""
    trees: list[Path] = []
    try:
        for ref, commit in ((source["ref"], source["commit"]), (upstream["ref"], upstream["commit"])):
            trees.append(_tree(source["repo"], ref, commit, run))
        for commonjs in (False, True):
            sides = [_extract(tree, skill.brief, commonjs, run) for tree in trees]
            found, reason = compare(*sides, skill.package)
            if reason != NO_PUBLIC_NAMES or not any(JAVASCRIPT & side["files_by_language"].keys() for side in sides):
                break
        # The extractor reads CommonJS only on a side with no export at all, so the flag may read one side alone so.
        read = [side["entry_points"].get("commonjs") is True for side in sides]
        if read[0] != read[1]:
            found, reason = None, COMMONJS_DIFFERS
    finally:
        for tree in trees:
            run.trees.close(argparse.Namespace(tree=str(tree)))
    run.go_on()
    parsed_in_part = any(PARSED_IN_PART in warning for side in sides for warning in side.get("warnings") or ())
    return {"status": COMPARED if found else NOT_COMPARED, "reason": reason, "commonjs": all(read),
            **(found or {"unmatched_include": _unmatched(*sides)})}, parsed_in_part


def check(skill: Skill, source: dict, saved: dict | None, run: _Run) -> tuple[dict, str | None]:
    """(the result now saved for the skill, None or why its check failed). A
    failure that leaves the saved result as it was is a _CheckFailed."""
    answer = _ask(source, run)
    pin = _pin(source)
    result = {"schema_version": SCHEMA_VERSION,
              "checked_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
              "status": UP_TO_DATE, "reason": None, "pinned": pin, "upstream": pin, "inputs_sha256": None,
              "commonjs": None, "counts": None, "names": None, "not_followed": None, "unmatched_include": None}
    if answer["status"] == "unchanged":
        return _write_result(skill, result, run), None
    upstream = {"ref": answer["upstream_ref"], "commit": answer["upstream_commit"]}
    result |= {"status": NOT_COMPARED, "upstream": upstream}
    if not skill.brief.is_file():
        return _write_result(skill, result | {"reason": NO_BRIEF}, run), None
    compared = saved is not None and saved["upstream"] == upstream and saved.get("inputs_sha256") is not None
    try:
        inputs = _inputs(skill)
        run.go_on()  # ast-grep --version takes a signal for its own time limit
        if compared and saved["inputs_sha256"] in (inputs, _with_python(inputs)):
            return _write_result(skill, saved | {"checked_at": result["checked_at"]}, run), None
        _say(f"{skill.name}: reading {_ref(pin, upstream)} and {_ref(upstream, pin)}")
        compared_now, parsed_in_part = _compare_commits(skill, source, upstream, run)
        result |= compared_now | {"inputs_sha256": _with_python(inputs) if parsed_in_part else inputs}
    except _CheckFailed as failure:
        if compared:
            raise
        return _write_result(skill, result | {"reason": failure.reason}, run), str(failure)
    return _write_result(skill, result, run), None


# --------------------------------------------------------------------------
# SARIF
# --------------------------------------------------------------------------

# (rule id, level, what it says in short, in full, and what to do). Never `error`: that could fail a pipeline over
# somebody else's release.
SARIF_RULES = (
    ("api-removed", "warning", "A name the skill documents is gone from its library upstream",
     "The skill's text writes a public name of its library as code, and the newer version of the library no longer "
     "gives that name, so an agent that follows the skill calls what is not there.",
     "Run Audit Skill on the skill, then Update Skill. The message says where the name stood in the library."),
    ("api-changed", "warning", "A name the skill documents is declared differently in its library upstream",
     "The skill's text writes a public name of its library as code, and the newer version of the library declares it "
     "differently: its parameters, its return type or its type.",
     "Compare the two places in the library that the message names, then run Audit Skill on the skill."),
    ("upstream-moved", "note", "The skill's library has moved on since the skill was made",
     "The repository of the skill's library has a newer version than the one the skill was made from. The message "
     "says how many public names came, went or changed, or why the two versions were not compared.",
     "When documented names changed or went, run Audit Skill on the skill. When there are only new names, run Update "
     "Skill if the skill should cover them. The note goes once the skill is made from the newer version."),
)
SARIF_NAMES = 20  # the most new names, and names not compared, that upstream-moved lists
# The key of its own, and the one a scanner may read alone, and else fill from the text of the line, which several
# names may share.
FINGERPRINTS = ("skfDriftName/v1", "primaryLocationLineHash")


def _fingerprint(skill: str, rule: str, name: str) -> dict:
    """The same alert for the same name of the same skill, whatever the version, the line or the pin. A saved name
    may hold any surrogate, as JSON can."""
    digest = hashlib.sha256(f"{skill}|{rule}|{name}".encode("utf-8", "surrogatepass")).hexdigest()
    return dict.fromkeys(FINGERPRINTS, digest[:16])


def _uri(package: str, file: str, root: str, paths: ModuleType = os.path) -> str | None:
    """A file of a skill, named as _markdown names it, as a URI reference relative to the project root: each part
    percent-encoded as its bytes, joined by `/`. None for a skill outside the project, or on another drive: a
    scanner has no such file, and the way there may name the user's home folder."""
    try:
        relative = paths.relpath(package, root)
    except ValueError:
        return None
    if relative.split(paths.sep)[0] == paths.pardir:
        return None
    parts = [os.fsencode(part) for part in relative.split(paths.sep)]
    parts += [part.encode("utf-8", "surrogateescape") for part in file.split("/")]
    return "/".join(urllib.parse.quote(part, safe="") for part in parts)


def _place(at: str | None, version: str = "") -> str:
    """Where a name stands in the library, cut in the middle, so that the file's name and the line stay; with the
    version, when the reader could take it for the other's."""
    if not at:
        return ""
    at = _without_user(at)
    if len(at) > SHOWN_CHARACTERS:
        at = f"{at[:30]}...{at[33 - SHOWN_CHARACTERS:]}"
    return f" ({f'in {version}: ' if version else ''}{at})"


def _some_of(texts: list[str]) -> str:
    """Up to SARIF_NAMES of `texts`, then how many more there are."""
    more = len(texts) - SARIF_NAMES
    return ", ".join(texts[:SARIF_NAMES]) + (f" and {more} more" if more > 0 else "")


def _written(skill: Skill) -> Callable[[dict], str | None]:
    """Where the skill now writes the name of a saved row, or None when it does not: after a failed check, the text may
    be a later one than the saved result's. When it cannot be read, the row's own place, or line 1 of SKILL.md when
    that file or line is gone."""
    def saved_place(row: dict) -> str | None:
        file, _, line = (row.get("documented") or "").rpartition(":")
        try:
            gone = file and len((skill.package / file).read_bytes().splitlines()) < int(line)
        except OSError:
            gone = not os.path.isfile(skill.package / file)
        return "SKILL.md:1" if gone else row.get("documented")

    try:
        lookup = documented(skill.package)
    except OSError:
        return saved_place
    return lambda row: lookup(row["name"])


def _sarif_results(skill: Skill, saved: dict | None, root: Path, failure: str | None = None) -> list[dict]:
    """The results of one skill's saved result: none when it is up to date or has none. When this run's check failed,
    each says how old it is."""
    if saved is None or saved["status"] == UP_TO_DATE:
        return []
    pinned, upstream, names = saved["pinned"], saved["upstream"], saved["names"] if saved["status"] == COMPARED else {}
    pin, up = _ref(pinned, upstream), _ref(upstream, pinned)

    def result(rule: str, text: str, place: str, name: str) -> dict:
        file, _, line = place.rpartition(":")
        uri = _uri(str(skill.package), file, str(root))
        where = {"locations": [{"physicalLocation": {"artifactLocation": {"uri": uri},
                                                     "region": {"startLine": int(line)}}}]} if uri else {}
        if name:
            text += "" if uri else f" The skill writes it at {place}."
            text += "" if failure is None else f" Checked {_age(saved)}."
        level = next(level for rule_id, level, *_ in SARIF_RULES if rule_id == rule)
        return {"ruleId": rule, "level": level, "message": {"text": _one_line(f"{skill.name}: {text}")}, **where,
                "partialFingerprints": _fingerprint(skill.name, rule, name)}

    def at(row: dict) -> str:
        return _place(row["at"]) if row.get("at") else _place(row.get("pinned_at"), pin)

    text = describe(saved, aged=failure is not None)
    news, unread = ([_quoted(row["name"]) + at(row) for row in names.get(key) or ()] for key in ("added", "unread"))
    text += f" New names: {_some_of(news)}." if news else ""
    outside = saved["counts"]["unread_outside_scope"] if names else 0
    beside = [f"{outside} outside the brief's scope"] if outside else []
    text += f" Not compared: {', and '.join(([_some_of(unread)] if unread else []) + beside)}." if unread or beside else ""
    text += _not_followed_text(saved)
    lost = [_quoted(row["pattern"]) for row in saved.get("unmatched_include") or () if row["side"] == "upstream"]
    text += f" Patterns to correct: {_some_of(lost)}." if lost else ""
    results, written = [result("upstream-moved", text, "SKILL.md:1", "")], _written(skill)
    for rule, rows in (("api-removed", names.get("removed")), ("api-changed", names.get("changed"))):
        for row in rows or ():
            place, name = written(row), _quoted(row["name"])
            if place is None:  # the user's project has no place for it
                continue
            said = (f"{name} is gone in {up}: it was public in {pin}{_place(row.get('pinned_at'))}."
                    if rule == "api-removed" else
                    f"{name} is declared differently in {up}{_place(row.get('at'))} than in {pin}"
                    f"{_place(row.get('pinned_at'))}.")
            results.append(result(rule, said, place, row["name"]))
    return results


def to_sarif(checked: list[tuple[Skill, dict | None, str | None]], root: Path) -> dict:
    """The SARIF 2.1.0 log of a check: its three rules, the results of each skill's saved result, and whether every
    check went well, with why each of the others failed (a skill, its saved result, its failure)."""
    failed = [_one_line(f"{skill.name}:{_failure_text(failure)}") for skill, _, failure in checked if failure is not None]
    return {
        "version": "2.1.0",
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "runs": [{
            "tool": {"driver": {
                "name": "skf-drift-sentinel",
                "informationUri": "https://github.com/armelhbobdad/bmad-module-skill-forge",
                "version": _sibling("skf-skill-check.py").skf_version(),
                "rules": [{"id": rule, "shortDescription": {"text": short}, "fullDescription": {"text": full},
                           "help": {"text": to_do}, "defaultConfiguration": {"level": level}}
                          for rule, level, short, full, to_do in SARIF_RULES],
            }},
            "invocations": [{"executionSuccessful": not failed, "toolExecutionNotifications": [
                {"level": "error", "message": {"text": text}} for text in failed]}],
            "results": [result for skill, saved, failure in checked
                        for result in _sarif_results(skill, saved, root, failure)],
        }],
    }


def _same_file(one: Path, other: Path) -> bool:
    """Whether two paths name one file, or would when it is there."""
    with contextlib.suppress(OSError):
        return os.path.samefile(one, other)
    return os.path.normcase(os.path.realpath(one)) == os.path.normcase(os.path.realpath(other))


def _is_stream(path: Path, stream: object) -> bool:
    with contextlib.suppress(OSError, ValueError, AttributeError):  # closed, or no file of the system's
        return os.path.samestat(os.stat(path), os.fstat(stream.fileno()))
    return False


def _sarif_target(path: Path, skills: list[Skill]) -> Path:
    """The --sarif file, or the one its link names, once it is sure that it can be written: a usage error otherwise,
    before any remote is asked, whatever the system says of it (is_dir() raises for a folder that may not be searched).
    A file of one of the project's `skills`, or the one the lines go to, would be lost."""
    try:
        target = Path(os.path.realpath(path))
        try:
            mode = os.stat(path).st_mode  # not target's: /dev/stdout leads to no path when it is a pipe
        except FileNotFoundError:
            mode = None
        if mode is not None and stat.S_ISDIR(mode):
            raise _UsageError(f"--sarif {path} is a folder")
        if mode is not None and not stat.S_ISREG(mode):
            raise _UsageError(f"--sarif {path} is no regular file")
        if any(_is_stream(path, stream) for stream in (sys.stdout, sys.stderr)):
            raise _UsageError(f"--sarif {path} is where this command's own lines go")
        if not target.parent.is_dir():
            raise _UsageError(f"--sarif {path}: no folder {target.parent} to write it in")
        for skill in skills:
            if any(_same_file(folder, skill.package) for folder in target.parents) or any(
                    _same_file(target, own) for own in (skill.brief, skill.result)):
                raise _UsageError(f"--sarif {path} is a file of the skill {skill.name}")
        # Not one of tempfile's: before Python 3.14 it tries again for hours when Windows refuses the folder.
        probe = _temporary(target)
        try:
            with open(probe, "xb"):
                pass
        finally:
            probe.unlink(missing_ok=True)
    except OSError as error:
        raise _UsageError(f"--sarif {path} cannot be written: {error.strerror or error}") from None
    return target


# --------------------------------------------------------------------------
# The commands
# --------------------------------------------------------------------------


def _what(source: str) -> str:
    """What a side could not follow in a file: a warning's own words, or the module it names, as code."""
    tag = re.fullmatch(r"(export default|__getattr__)( of entry point \d+)?", source)
    return f"`{tag[1]}`{tag[2] or ''}" if tag else _quoted(source)


def _not_followed_text(saved: dict | None) -> str:
    """What `check` says of the modules a side could not follow: `line` leaves them to the saved file."""
    rows = (saved or {}).get("not_followed") or []
    if not rows:
        return ""
    first = ", ".join(f"{_what(row['from'])} in {_quoted(row['entry'])}" if row.get("from") else _quoted(row["entry"])
                      for row in rows[:3])
    left = len(rows) - 3
    more = f" and {left} more, listed in the saved result" if left > 0 else ""
    return f" Not followed: {first}{more}."


def _error_text(error: Exception) -> str:
    return str(error) if isinstance(error, OSError) else f"{type(error).__name__}: {error}"


def _failure_text(failure: str | None) -> str:
    """What `check` says at the end of the line of a skill whose check failed."""
    return "" if failure is None else f" This check failed: {_clean(failure)}"


def run_line(skills: list[Skill]) -> int:
    shown = []
    for skill in skills:
        source, why_not = source_of(skill.metadata)
        saved = read_result(skill, source) if source else None
        shown.append((skill.name, saved, describe(saved, why_not)))
    return _print_lines(shown)


def run_check(skills: list[Skill], sarif: Path | None = None, root: Path | None = None) -> int:
    shown, failed, checked, unwritten = [], False, [], None
    run = _Run()
    try:
        with _no_password_program(), run:
            for skill in skills:
                source, why_not = source_of(skill.metadata)
                saved, failure = read_result(skill, source) if source else None, None
                if source:
                    try:
                        saved, failure = check(skill, source, saved, run)
                    except _CheckFailed as error:
                        failure = str(error)
                    except Exception as error:  # noqa: BLE001 - one skill's failure never stops the others
                        run.go_on()
                        failure = _error_text(error)
                said = describe(saved, why_not) + _not_followed_text(saved)
                shown.append((skill.name, saved, said + _failure_text(failure)))
                checked.append((skill, saved, failure))
                failed |= failure is not None
            if sarif is not None:
                run.go_on()  # a signal after the last check stops the run before the file, as during one
                try:
                    _write_whole(sarif, json.dumps(to_sarif(checked, root or Path.cwd()), indent=2) + "\n", run)
                except Exception as error:  # noqa: BLE001 - the lines and the saved results stand without the file
                    run.go_on()  # _Stopped too comes here
                    unwritten = _error_text(error)
    except _Stopped:
        pass  # run.stopped says so, also when the signal came while the run was ending
    except OSError as error:
        _say(f"the check could not start: {error}")
        return 1
    if run.stopped is not None:
        _say(f"stopped: {len(shown)} of {len(skills)} skills were checked, and their results are saved")
        return 128 + run.stopped
    if unwritten is not None:
        _say(f"the SARIF file could not be written, and the results are saved: {unwritten}")
    return _print_lines(shown) or int(failed or unwritten is not None)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv == [CLEAN_UP]:
        return _clean_up()
    parser = argparse.ArgumentParser(
        prog="skf-drift-sentinel", description="Say which skills' libraries moved on, and which public names changed.")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in (("check", "ask each library's repository over the network, compare and save the result"),
                       ("line", "print the saved results, with no network and no git")):
        command = commands.add_parser(name, help=text, description=text)
        command.add_argument("--project-root", required=True, type=Path, help="the folder that holds _bmad/")
        command.add_argument("--skill", action="append", default=[], metavar="NAME",
                             help="only this skill, repeatable (default: all)")
        if name == "check":
            command.add_argument("--sarif", type=Path, metavar="FILE",
                                 help="also write one SARIF 2.1.0 file for every skill of the run")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")  # a name may hold what the console cannot show
    try:
        skills, sarif = skills_of(args.project_root, args.skill), None
        if getattr(args, "sarif", None) is not None:
            sarif = _sarif_target(args.sarif, skills_of(args.project_root, []))
    except _UsageError as error:
        _say(str(error))
        return 2
    if args.command == "line":
        return run_line(skills)
    return run_check(skills, sarif, args.project_root.resolve())


if __name__ == "__main__":
    raise SystemExit(main())
