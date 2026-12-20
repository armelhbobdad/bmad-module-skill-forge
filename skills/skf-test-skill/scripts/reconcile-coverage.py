#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# ///
"""Deterministic Documented-vs-Source coverage reconciliation.

Set-reconciliation helper for the SKF test-skill workflow (coverage-check.md
§2c). Distinct from compute-score.py (which owns weight tables, redistribution,
and the INCONCLUSIVE floor): this script performs the coverage *numerator*
arithmetic that §2c calls the "Deterministic Intersection", turning two
already-extracted name lists (the §1 documented inventory and the §2 source
barrel) into a reproducible {documented, missing, stale, exportCoverage}
result, so the numerator no longer swings between runs on split-body skills.

It covers the four branches §2c enumerates:

  * "barrel"  (enumerated path): intersect documented_set against the source
    barrel_set: Documented = |documented_set ∩ barrel_set|,
    Missing = barrel_set − documented_set, Export Coverage = |Documented| /
    |barrel_set| * 100, Stale = documented_set − (barrel_set ∪ `allSet`),
    a name the inventory documents only as a `command` or a `tool` left out
    (an interface, not an export: interface_names).
    `allSet` is the whole public surface: the `all` set and every name on
    the surface's export records, since a nested Python entry's names leave
    `all` but keep their records. So a documented name the counted set
    leaves out but the source exports (a Tier B name) is neither counted nor
    stale. Without `allSet`, Stale = documented_set − barrel_set.

  * "scalar"  (§2b's scalar branch, stats.effective_denominator): the
    denominator is effective_denominator, Missing = max(0, denominator −
    Documented), Export Coverage = min(100, Documented / denominator * 100).
    The numerator's set: when the surface counts its named set S
    (`setCounted`, the surface's `denominator.setCounted`: a scope set, not
    `all`, each of whose names sits at the file that defines it, read
    whole), Documented = |documented_set ∩ S| (`numeratorSource`
    "surface"; the doc-text lookup and `verifiedNumerator` are not read),
    `missing` = S − documented_set, and a warning when |S| differs from the
    denominator. Otherwise (`all`, a set read by eye or from an incomplete
    extraction, no surface, or an empty S, which warns): look each
    documented name up in SKILL.md ∪ references/*.md, Documented = count
    present, or `verifiedNumerator`; `missing` lists no name. On a surface
    read from CommonJS modules both count only the names the surface holds.
    Stale: on a surface read from the source (`sourceRead`, its
    `guards.deflation.applicable`, or a counted set), documented_set − (S ∪
    `allSet`, the whole public surface, as on the barrel branch), so a
    documented name outside S that the source exports is neither counted
    nor stale, nor is a documented command or tool; else not enumerable
    (empty).

  * "stack"   (skill_type == "stack", empty source barrel): look each
    composition-surface name (provenance-map cited contracts, ::-excluded, or
    libraries + integration_pairs, from load-coverage-inputs.py) up in
    SKILL.md ∪ references/*.md; denominator = stack_denominator,
    Missing = max(0, denominator − Documented), Stale not enumerable,
    Export Coverage = min(100, Documented / stack_denominator * 100).
    On a `provenance` basis (`compositionBasis`, the loader's `stack.basis`)
    with the inventory's `exports` given, a cited name counts only when the
    inventory gives it an entry (validate-inventory.py's `listed_names`, so
    `cognee.add` has the entry of `add`) and the text writes it, as
    verify-declared-numerator.py counts (#1068): a name the skill writes only
    as a mention, bare in running text, a bullet list or a description cell,
    only in a type position, only in a sentence saying it does not cover it,
    only as a local import alias or a name it says the source does not export,
    or only in a form marked removed or from an earlier version is missing. A
    name `moduleNames` holds (the provenance map types it `module` or
    `package`, which the inventory may list only as a `constant`, or not at
    all) counts when the text writes it. On a `composition` basis the names are
    libraries and `a + b` integration pairs, which name no export, so no
    inventory entry lists them: they are looked up in the text alone.

  * "docsOnly" (a skill whose citations are all [EXT:...], or no source
    access): no source to compare against, so Export Coverage measures
    documentation completeness: complete items / documented items * 100,
    one item per name and kind of the §1 inventory, complete when it has a
    description and, for a function or method, params and a return type,
    for a command, params or a usage synopsis and no return type
    (validate-inventory.py's rule).

Where a branch counts a named set, the surface's `leftOut` names the packages
that look not to be the project's own (a dependency, an example, a test
fixture) and the names only they give (skf-extract-public-api.py's
`entry_points.left_out`): such a name the skill does not document is neither
missing nor counted, and a documented one counts as any other. The scalar
denominator goes down by as many names, never below the project's own names
in the set. A set with no name of the project's own is counted whole.

The two lookup branches (and a scalar set larger than its stored count)
bound their outputs because the numerator and the denominator are
independent measures of different sets: the lookup count can
exceed a consumer-surface denominator without either being wrong. Unbounded,
that produced a negative Missing and a >100% coverage that compute-score.py
rejects as out of range. `documented` is left as the true count (it is reported
verbatim as "Documented in SKILL.md"); the derived ratio is what gets bounded,
and `numeratorSurplus` / `coverageUncapped` / `coverageCapped` report the
overshoot so a deflated denominator stays visible instead of being swallowed.

A name counts as written when SKILL.md or a .md file directly in references/
holds it as a fixed string, case-sensitive, never inside a longer identifier
(`get` is not found in `target` or `getAll`): the rule validate-inventory.py
defines, which this script loads from beside it.

CLI usage:
  uv run reconcile-coverage.py --denominator-source <source> [file flags] --output <file>
  uv run reconcile-coverage.py '<JSON>'                  # JSON literal positional
  uv run reconcile-coverage.py --json-input '<JSON>'     # explicit flag form
  cat input.json | uv run reconcile-coverage.py --stdin  # piped input

File flags read the inputs from the run folder instead of a JSON payload;
each sets the input field it names and wins over the same field in the JSON:
  --denominator-source  denominatorSource
  --denominator-value   denominatorValue (scalar), when no --coverage-inputs
                        file gives it
  --skill-dir           skillPackagePath (scalar, stack)
  --inventory PATH      exports: the validated inventory validate-inventory.py
                        wrote with --output; and its `undecided`, when it
                        gives one
  --surface PATH        barrelSet: one name set of load-coverage-inputs.py
                        surface, chosen by --surface-set (default "all");
                        allSet, the whole surface both branches find a
                        stale name against (its `all` set and every name on
                        its `exports` records, a nested entry's included);
                        otherNames, members, classMembers and commonjs, its
                        `extraction`'s;
                        and what the scalar branch reads: surfaceSet (that
                        name), sourceRead (its
                        `guards.deflation.applicable`) and setCounted (its
                        `denominator.setCounted`, when --surface-set names
                        its `denominator.surfaceSet`)
  --coverage-inputs PATH  load-coverage-inputs.py metadata output: for the
                        scalar branch, denominatorValue from its
                        `effectiveDenominator` (stats.effective_denominator);
                        for the stack branch, compositionNames,
                        compositionBasis (its `basis`) and
                        denominatorValue from its `stack` object, and
                        moduleNames from its own `moduleNames`
  --verified PATH       scalar: verify-declared-numerator.py's result; when it
                        found the declared count inflated, its `verified`
                        count is the numerator (not on a counted set)
  --output PATH         write the result to this file (UTF-8 JSON) and print
                        only its summary; a refused input removes a file
                        left there earlier

Input schema (one object):
  {
    "denominatorSource": "barrel" | "scalar" | "stack" | "docsOnly",  # required
    "exports": [ {"name": "...", "kind": "..."}, ... ],    # §1 inventory
    "barrelSet": ["a", "b", ...],                          # barrel, scalar: resolved name set
    "perFileResults": [ {"exports_found": ["a", ...]} ],   # barrel: union'd if no barrelSet
    "surfaceSet": "tier_a_include",                        # scalar: barrelSet's name (null or "" is "all")
    "allSet": ["a", "b", "c", ...],                        # barrel, scalar: the whole public surface (stale)
    "leftOut": [{"folder", "kind", "names": ["d", ...]}],  # barrel, scalar counting its set: --surface's
    "otherNames": {"a": ["a2", ...]},                      # the other names of a CommonJS module's one value
    "members": ["a2.b", ...],                              # that module's names, as members of the value
    "classMembers": ["a2.c", ...],                         # the members its class shows: no gap for one documented
    "commonjs": {"sourceRoot", "commonjs", "unresolved", "packages", "stars"},  # a CommonJS reading: sourceSearch
    "runFolders": ["/path/to/run", ...],                   # folders of the source tree sourceSearch leaves out
    "sourceRead": <bool>,                                  # scalar: the surface was read from the source
    "setCounted": <bool>,                                  # scalar: count barrelSet (a trusted scope set)
    "denominatorValue": <int>,                             # scalar/stack: resolved denominator
    "compositionNames": ["connect", ...],                  # stack: names to look up
    "compositionBasis": "provenance" | "composition",      # stack: stack.basis (null: no basis given)
    "moduleNames": ["connectors.localfs", ...],            # stack: names the map types module or package
    "skillPackagePath": "/path/to/skill",                  # scalar/stack: SKILL.md ∪ references
    "verifiedNumerator": <int>,                            # scalar: overrides the lookup count
    "verifiedNames": ["a", ...],                           # scalar: the names it counts (read on a CommonJS surface)
    "undecided": [ {"export", "at", "rule", "reading", "other_gap"} ]  # any branch: the inventory's open readings
  }

Output (stdout, one object):
  {
    "branch": "enumerated" | "scalar" | "stack" | "docsOnly",
    "denominatorSource": "barrel" | "scalar" | "stack" | "docsOnly",
    "denominator": <int>,
    "documented": <int>,
    "documentedNames": [names],  # enumerated, scalar counting its set: the documented names the numerator counts
    "countedAs": {name: name},   # when not empty: a documented name -> the CommonJS name it counts as
    "sourceSearch": {"files": <int>, "unread": [paths], "absent": [{"name", "why", "at"}],
                     "unchecked": [{"name", "at"}]},  # when a CommonJS surface lacks a documented name: how many
                                 # JavaScript and TypeScript files of the source tree were searched for it, those
                                 # that could not be, each name none of them holds (`why`: the sign that the package
                                 # may export it all the same, else null; `at`: a member's place), and each member
                                 # of the module's one value that one of them holds
    "missing": [names],          # enumerated, scalar counting its set: source names not documented; others: []
    "leftOut": [{"folder", "kind", "names"}],  # when not empty: the undocumented names not counted, by package
    "missingCount": <int>,       # always present; never negative
    "stale": [names],            # enumerated, scalar on a source-read surface: documented names not in source
    "staleCount": <int>,         # always present
    "staleApplicable": <bool>,   # true for enumerated and scalar on a source-read surface
    "exportCoverage": <float>,   # scalar/stack: capped at 100
    "numeratorSurplus": <int>,   # scalar/stack only: max(0, documented − denominator)
    "coverageUncapped": <float>, # scalar/stack only: the ratio before the cap
    "coverageCapped": <bool>,    # scalar/stack only: true when the cap bound the ratio
    "numeratorSource": "lookup" | "verified" | "surface",  # scalar only
    "surfaceSet": "<name>",      # scalar counting its set: the set it counted
    "surfaceSetSize": <int>,     # scalar counting its set: |S|
    "warnings": [str],           # scalar on a source-read surface: an empty S, or |S| unlike the denominator
    "incomplete": [{"name", "kind", "missing"}],  # docsOnly only: the incomplete items
    "undecided": [{...}]         # any branch, when the input gives a non-empty one: copied unchanged (#1021)
  }
  With --output the file holds that object and stdout is its summary: each
  field as the file gives it, a list as its length, and "output": the
  --output path (#1063). A refused input prints its error object either way.

Exit codes:
  0  reconciliation emitted successfully
  1  no input, input that does not parse as JSON, or an input file that cannot be read
  2  input parsed but schema/semantics invalid (error object emitted as JSON)

Subcommand render (coverage-check.md §5 writes its output unchanged):
  uv run reconcile-coverage.py render --coverage <coverage.json>
      [--surface <surface.json>] [--signatures <signatures.json>]
      [--coverage-inputs <coverage-inputs.json>]

prints the Markdown of the Coverage Analysis section that follows its
header lines, from the run files:
  **Denominator:**     the denominator record (#1186), then the --surface
                       fold summary (`canonical.summary`) when it has one,
                       the Denominator Candidates block, and a blank line.
                       Its annotation: `docs-only completeness` on the
                       docsOnly branch; on the stack
                       branch `stack composition (N cited contracts)` or
                       `(N libraries + integration pairs)` by
                       --coverage-inputs `stack.basis` (a stack without
                       --coverage-inputs exits 1); else the --surface
                       `denominator.clause`'s (DENOMINATOR_ANNOTATIONS),
                       its counts from `candidates` (`absent` for a null
                       one), with ` ({absentSet} set absent: all set
                       used)` when the surface lacked its set,
                       `; effective_denominator used unverified: ...` on
                       the scalar branch of a surface not read from the
                       source (`guards.deflation.applicable` not true), and
                       `; reference app: this set is counted, not its N
                       documented pattern surfaces` when --coverage-inputs
                       `scopeType` is `reference-app` (N its
                       `patternSurfacesDocumented`, left out when it is
                       null): no clause counts those surfaces yet, so the
                       line names the set the coverage counts.
                       A stratified-scope or multi-entry clause adds the
                       Denominator Candidates block, its chosen count
                       marked. No line without a --surface `denominator`
                       on the enumerated or scalar branch.
  **Files Analyzed:**  the distinct files the --surface export records name
                       (N/A without --surface: a docs-only run has none)
  ### Export Coverage  on the enumerated branch, one row per name the
                       denominator counts, per stale name and per name whose
                       signature mismatches, by name:
      Type             the first kind the surface records for the name, else -
      Documented       no for a missing name, else yes
      Signature        no for a Critical mismatch, yes (Low) or yes (Info)
                       for a name whose mismatches score-signatures.py
                       graded Low or Info alone (they count as matching;
                       Low when it has both), yes for a compared name that
                       matches, unverified for a documented name when no
                       --signatures was given, - otherwise
      Source Location  for a name whose signature mismatches, the file:line
                       of its most severe mismatch (the declaration it was
                       compared with); else the file:line the surface
                       records for the name, a record with a line preferred
                       (gap-ledger.py's rule for a missing export's
                       Source), else -
      Status           FAIL for a Critical signature mismatch (a mismatch
                       with no `severity`, from an older signatures.json,
                       counts as one), WARN for a missing or stale name or
                       a mismatch graded Low or Info alone, PASS otherwise
                       A scalar result with `documentedNames` (a counted
                       set) gets the same table. The stack branch, and the
                       scalar one with no set, count without naming the
                       exports, and a docs-only run has no source
                       surface: one line says so instead (NO_TABLE).
  ### Coverage Summary the --coverage counts and warnings, its `leftOut`
                       names and their folders, the
                       --signatures count of
                       Critical mismatches (with the Low and Info ones,
                       counted as matching, beside it when there are any)
                       and warnings, the numerator surplus when the ratio
                       was capped, for names read from CommonJS modules
                       (`extraction.commonjs`) that this reading may lack
                       one, with the runner's warnings, in place of the
                       stale count, the names no file of the source holds
                       (`sourceSearch`) and each documented name that
                       counts under the source's (`countedAs`), and the
                       names the --surface leaves out
                       or puts back: `excluded.outsideScope` (scoped out
                       by the brief), `excluded.nestedEntries` (a nested
                       Python entry point's names) and
                       `guards.staleScope.restored`, and the names no
                       recipe found (`extractionGaps`, each at its file
                       and line, one with no file listed as not located,
                       #1048), each line only when it names one
  ### Category Scores  Export Coverage, and Signature Accuracy and Type
                       Coverage from --signatures (N/A without it)
  Borderline Calls     a Coverage Summary line after the warnings, only
                       when one is given (#1021): each `undecided` item of
                       --coverage (the inventory reader's), then of
                       --signatures (the signature judges'), with its
                       export, place, reading, the rule that leaves it open
                       and what the other reading gives
Exit 0 when it printed; 1 when an input cannot be read or is not the
result of the script that writes it (one line on stderr); 2 a usage error.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import math
import os
import re
import sys
from pathlib import Path

# Shipped scripts are consumer files, not a place for interpreter caches.
sys.dont_write_bytecode = True

VALID_SOURCES = ("barrel", "scalar", "stack", "docsOnly", "command")
# A word of a documented command's name that names a command: not a flag, a placeholder or a value
# (`qmd collection add <path> --name N` gives `qmd`, `collection`, `add`).
COMMAND_WORD_RE = re.compile(r"[A-Za-z0-9][\w.:-]*")
# load-coverage-inputs.py metadata's `stack.basis`: the provenance map's cited export names, or the libraries
# and integration pairs the stack composes.
STACK_BASES = ("provenance", "composition")
# validate-inventory.py's INTERFACE_KINDS: the inventory kinds that document a command or a tool, not an export.
INTERFACE_KINDS = ("command", "tool")
# What search_source reads for a documented name a CommonJS reading lacks: these files up to this size, never in
# these folders.
SCRIPT_SUFFIXES = {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts"}
MAX_SEARCHED_BYTES = 32 * 1024 * 1024
UNSEARCHED_DIRS = {"node_modules", ".git"}
# The package.json keys that name the files a package's user loads.
ENTRY_KEYS = ("main", "types", "typings", "exports")
# How many folders the Not Counted line names.
MAX_FOLDERS = 10
# The grades score-signatures.py gives a caller-invisible signature difference, most severe first.
NON_BLOCKING_MISMATCH = ("Low", "Info")

_INVENTORY_MODULE = None


def _inventory():
    """validate-inventory.py beside this script: the name match and completeness rules live there."""
    global _INVENTORY_MODULE
    if _INVENTORY_MODULE is None:
        sibling = Path(__file__).resolve().parent / "validate-inventory.py"
        spec = importlib.util.spec_from_file_location("skf_validate_inventory", sibling)
        if spec is None or spec.loader is None or not sibling.is_file():
            raise ImportError(f"validate-inventory.py not found beside {Path(__file__).name}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _INVENTORY_MODULE = module
    return _INVENTORY_MODULE


def round2(value):
    """Round to 2 decimals with JS-compatible half-up rounding (matches compute-score.py)."""
    return math.floor(value * 100 + 0.5) / 100


def make_error(message):
    return {"error": message, "code": "INVALID_INPUT"}


# --- Documented-set derivation ---------------------------------------------


def build_documented_set(exports):
    """De-duplicated set of `name` from the §1 inventory, excluding kind:"method".

    Methods are members of an already-counted class/type, not top-level barrel
    exports (coverage-check.md §2c step 1).
    """
    names = set()
    for entry in exports or []:
        if not isinstance(entry, dict):
            continue
        if entry.get("kind") == "method":
            continue
        name = entry.get("name")
        if isinstance(name, str) and name:
            names.add(name)
    return names


def interface_names(exports):
    """The names every §1 inventory entry of which documents an interface, not an export: a `command` (a
    command-line command) or a `tool` (a tool a server exposes to an agent), validate-inventory.py's
    INTERFACE_KINDS. The source declares no export for one, so the export reconciliation never finds one stale: a
    command the skill documents is no stale documentation of an export. A name another entry gives an
    export kind (a `function` `scan` beside the command `scan`) is not one.

    >>> sorted(interface_names([{"name": "qmd search", "kind": "command"}, {"name": "query", "kind": "tool"},
    ...                         {"name": "scan", "kind": "command"}, {"name": "scan", "kind": "function"}]))
    ['qmd search', 'query']
    """
    interface, other = set(), set()
    for entry in exports or []:
        if not isinstance(entry, dict) or not isinstance(entry.get("name"), str) or not entry["name"]:
            continue
        (interface if entry.get("kind") in INTERFACE_KINDS else other).add(entry["name"])
    return interface - other


def build_stale_candidates(exports):
    """The documented names the export reconciliation can find stale: build_documented_set less interface_names."""
    return build_documented_set(exports) - interface_names(exports)


def _counted_names(inp, whole, counted):
    """(validate-inventory.py's counted_names over the surface `whole`, the stale candidates among them as the surface
    names them, and {name: the source's name} of each one the set `counted` counts under another, as `countedAs`)."""
    names = _inventory().counted_names(inp.get("exports"), inp.get("otherNames"), inp.get("members") or (), whole)
    candidates = {names[name] for name in build_stale_candidates(inp.get("exports"))}
    other = {name: source for name, source in sorted(names.items()) if source != name and source in counted}
    return names, candidates, {"countedAs": other} if other else {}


def _plain(name):
    """A name without case or separators, so that `js-tokens`, `jsTokens` and `JSTokens` are one.

    >>> _plain("@scope/js-tokens"), _plain("JSTokens")
    ('scopejstokens', 'jstokens')
    """
    return re.sub(r"[\W_]", "", name).lower()


def _package_json(path):
    """A package.json's object, {} for one that cannot be read or holds none."""
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _last_word(name):
    """The last identifier of a name: the name itself, but for one its module or its owner qualifies.

    >>> [_last_word(name) for name in ("$merge", "format.json", "semver/functions/inc", "*")]
    ['$merge', 'json', 'inc', '*']
    """
    return (re.findall(r"[\w$]+", name) or [name])[-1]


def search_source(root, names, skip=()):
    """(how many JavaScript and TypeScript files of the source tree `root` were searched, the ones that could not be,
    {each of `names` none of them holds as a whole word: the first other file that holds it, else None}).

    Every such file is searched, in or out of the brief's scope, but for UNSEARCHED_DIRS. A name a module or an owner
    qualifies is searched by its last word, and the package's own name, however it is written, counts as held: whoever
    requires a module names its value. The other files (a README, a source of another language) are read only for a
    name left over, less those of a hidden folder, of a folder that holds a skill and of `skip`, the folders the run
    writes to."""
    base, scripts, others, unread = Path(root).resolve(), [], [], []
    skip = {Path(folder).resolve() for folder in skip}

    def inside(path):
        target = path.resolve()
        return target.exists() and target.is_relative_to(base) and UNSEARCHED_DIRS.isdisjoint(
            target.relative_to(base).parts)

    def read(path):
        try:
            data = path.read_bytes() if path.stat().st_size <= MAX_SEARCHED_BYTES else None
        except OSError:
            return None
        return None if data is None or b"\0" in data else data  # UTF-16, or no text at all

    def take(data):
        """Take each name `data` holds out of `left`, the cheap test first."""
        held = [name for name, word in left.items() if word.encode("utf-8", "replace") in data
                and _inventory().name_pattern(word).search(data.decode("utf-8", "replace"))]
        for name in held:
            del left[name]
        return held

    for folder, dirs, files in os.walk(base, onerror=lambda error: unread.append(Path(error.filename))):
        dirs[:] = sorted(set(dirs) - UNSEARCHED_DIRS)
        # what a link inside the searched tree leads to is read there
        unread += [path for name in dirs if (path := Path(folder, name)).is_symlink() and not inside(path)]
        below = [p for p in (Path(folder), *Path(folder).parents) if p != base and p.is_relative_to(base)]
        aside = any(p in skip or p.name.startswith(".") or (p / "SKILL.md").exists() for p in below)
        for path in (Path(folder, name) for name in sorted(files)):
            if path.suffix.lower() in SCRIPT_SUFFIXES:
                if not path.is_symlink():
                    scripts.append(path)
                elif not inside(path):
                    unread.append(path)
            elif not aside and not path.is_symlink():
                others.append(path)
    left, searched = {name: _last_word(name) for name in names}, 0
    for path in scripts:
        data = read(path)
        if data is None:
            unread.append(path)
            continue
        searched += 1
        take(data)
    absent, packages = dict.fromkeys(left), set()
    for path in others if left else []:
        data = read(path) or b""
        if path.name == "package.json":
            own = str(_package_json(path).get("name") or "")
            packages |= {_plain(own), _plain(own.rpartition("/")[2])}
        absent.update({name: path.relative_to(base).as_posix() for name in take(data)})
    return searched, [path.relative_to(base).as_posix() for path in unread], {
        name: where for name, where in absent.items() if _plain(name) not in packages}


def _missing_entry(root, packages):
    """The first file a package.json of `packages` (folders of `root`) names as an entry point that the tree lacks,
    such as one a build writes, as (package.json, the file); None when it holds them all."""
    def files(value):
        if isinstance(value, (dict, list)):
            for item in value.values() if isinstance(value, dict) else value:
                yield from files(item)
        elif isinstance(value, str) and "*" not in value:
            yield value

    for package in packages:
        manifest = Path(root, package, "package.json")
        data = _package_json(manifest)
        for file in files([data.get(key) for key in ENTRY_KEYS]):
            if not any(Path(f"{manifest.parent / file}{end}").exists() for end in ("", *SCRIPT_SUFFIXES, ".json",
                                                                                   ".node")):
                return manifest.relative_to(root).as_posix(), file
    return None


def _source_search(inp, stale, documented):
    """{"sourceSearch": {"files", "unread", "absent": [{"name", "why", "at"}], "unchecked": [{"name", "at"}]}}: the
    documented names a CommonJS reading lacks that stand in no JavaScript or TypeScript file of the source tree
    (search_source), with the number of files searched and the ones that could not be; {} on any other surface, when
    the reading lacks no name or with no source tree to search.

    `why` names the first sign that the package may export the name all the same, None with none. That proves nothing:
    the runner judges only the modules an entry point leads to. A documented member of the one function or class a
    module exports (`micromatch.bogus`) is no stale name, so it has an `at`, its place in the inventory, and one that
    stands in a file is `unchecked`. One its class shows (`classMembers`) is in neither list, nor is one that is a
    stale name too."""
    read = inp.get("commonjs") if isinstance(inp.get("commonjs"), dict) else {}
    root, values = read.get("sourceRoot"), inp.get("otherNames") or {}
    called = {name for source, others in values.items() for name in (source, *others)}
    entries = [e for e in inp.get("exports") or [] if isinstance(e, dict) and isinstance(e.get("name"), str)]
    known = {*(inp.get("members") or ()), *(inp.get("classMembers") or ()), *stale}
    members = {full: e.get("at") for e in entries if e.get("kind") == "method" and isinstance(e.get("owner"), str)
               and e["owner"] in called and (full := f"{e['owner']}.{e['name']}") not in known}
    if not (stale or members) or not isinstance(root, str) or not Path(root).is_dir():
        return {}
    files, unread, absent = search_source(root, [*stale, *members], inp.get("runFolders") or ())
    stars = [s["file"] for s in read.get("stars") or [] if isinstance(s, dict) and s.get("file")]
    entry, unnamed = _missing_entry(root, read.get("packages") or ()), sorted(set(values) - documented)
    open_to = ("the runner did not read all that sets the package's exports, as the report's CommonJS Names line says"
               if read.get("commonjs") else
               f"the runner could not follow `{read['unresolved'][0]}`" if read.get("unresolved") else
               f"`{stars[0]}` passes on another package's names" if stars else
               "a file that could not be searched may hold it" if unread else
               f"`{entry[0]}` names `{entry[1]}`, which the source tree lacks" if entry else
               f"the code that requires a module names its one value, and the skill documents `{unnamed[0]}` under no "
               "name SKF knows" if unnamed else None)
    types = {e["name"] for e in entries if e.get("kind") in ("type", "interface")}
    unchecked = [{"name": name, "at": at} for name, at in sorted(members.items()) if name not in absent]
    return {"sourceSearch": {"files": files, "unread": unread, "unchecked": unchecked, "absent": [
        {"name": name, "why": f"`{where}` holds it" if where else
         "what it is a member of may get it from another package" if name != _last_word(name) else
         "another package may declare the type" if name in types else open_to,
         **({"at": members[name]} if name in members else {})} for name, where in sorted(absent.items())]}}


def build_barrel_set(inp):
    """barrel_set = explicit `barrelSet` if given, else union of exports_found[]."""
    if inp.get("barrelSet") is not None:
        return {n for n in inp["barrelSet"] if isinstance(n, str) and n}
    barrel = set()
    for result in inp.get("perFileResults") or []:
        if not isinstance(result, dict):
            continue
        for name in result.get("exports_found") or []:
            if isinstance(name, str) and name:
                barrel.add(name)
    return barrel


# --- Documented-name lookup ---------------------------------------------------


def load_doc_text(skill_package_path):
    """SKILL.md ∪ references/*.md text, as validate-inventory.py reads it."""
    return _inventory().load_doc_text(skill_package_path)


def names_present(names, doc_text):
    """The sorted, de-duplicated `names` the doc text writes (validate-inventory.py's match)."""
    return _inventory().names_present(names, doc_text)


# --- Core reconciliation ----------------------------------------------------


def _validate(inp):
    if inp is None or not isinstance(inp, dict):
        return "Input must be a JSON object"
    source = inp.get("denominatorSource")
    if source not in VALID_SOURCES:
        return (
            "Missing or invalid required field: denominatorSource "
            f"(must be one of: {', '.join(VALID_SOURCES)})"
        )
    if inp.get("undecided") is not None and not isinstance(inp["undecided"], list):
        return "`undecided` must be a list (the inventory's open readings) when present"
    if source == "command":
        if not isinstance(inp.get("commands"), list):
            return "command branch requires `commands` (read-command-surface.py read's list, or --commands)"
        if not isinstance(inp.get("exports"), list):
            return "command branch requires the §1 inventory `exports` (or --inventory)"
        return None
    if source == "barrel":
        if inp.get("barrelSet") is None and inp.get("perFileResults") is None:
            return "barrel branch requires either `barrelSet` or `perFileResults`"
        all_set = inp.get("allSet")
        if all_set is not None and not isinstance(all_set, list):
            return "barrel branch: `allSet` must be a list of names"
    elif source == "docsOnly":
        if not isinstance(inp.get("exports"), list):
            return "docsOnly branch requires the §1 inventory `exports` (or --inventory)"
    else:  # scalar / stack
        dv = inp.get("denominatorValue")
        if not isinstance(dv, int) or isinstance(dv, bool) or dv < 0:
            return f"{source} branch requires integer `denominatorValue` >= 0"
        if not inp.get("skillPackagePath"):
            return f"{source} branch requires `skillPackagePath` to read SKILL.md ∪ references"
        if source == "stack" and inp.get("compositionNames") is None:
            return "stack branch requires `compositionNames` (composition-surface names to look up)"
        if source == "stack" and inp.get("compositionBasis") not in STACK_BASES + (None,):
            return f"stack branch: `compositionBasis` must be one of {', '.join(STACK_BASES)} or null"
        if source == "stack" and inp.get("compositionBasis") == "provenance":
            if inp.get("exports") is not None and not isinstance(inp["exports"], list):
                return "stack branch: `exports` must be a list (the validated inventory's entries) when present"
            if inp.get("moduleNames") is not None and not isinstance(inp["moduleNames"], list):
                return "stack branch: `moduleNames` must be a list (names the map types module or package) when present"
        verified = inp.get("verifiedNumerator")
        if verified is not None and (not isinstance(verified, int) or isinstance(verified, bool) or verified < 0):
            return "verifiedNumerator must be an integer >= 0"
        if source == "scalar" and inp.get("barrelSet") is not None:
            if not isinstance(inp["barrelSet"], list):
                return "scalar branch: `barrelSet` must be a list of names"
            set_name = _surface_set_name(inp)
            if set_name is None:
                return "scalar branch: `surfaceSet` must be a set name (a string)"
            all_set = inp.get("allSet")
            if all_set is not None and not isinstance(all_set, list):
                return "scalar branch: `allSet` must be a list of names"
            if all_set is None and set_name != "all" and _reads_surface(inp):
                return ("scalar branch on a surface read from the source requires `allSet` (the surface's "
                        "`all` set) to find the stale names")
    return None


def _surface_set_name(inp):
    """`surfaceSet`, normalized once: null or empty is `all`; None for a value that is not a string.

    >>> [_surface_set_name({"surfaceSet": v}) for v in (None, "", "tier_a_include", 3)]
    ['all', 'all', 'tier_a_include', None]
    """
    name = inp.get("surfaceSet")
    if name is None or name == "":
        return "all"
    return name if isinstance(name, str) else None


def _forgiven(inp, counted, documented):
    """(the names of `counted` that are not missing though undocumented, `leftOut`'s rows with those names alone):
    the names only the packages of `leftOut` give, which look not to be the project's own. None when `counted`
    holds no name of the project itself: there is nothing else to measure the skill against.

    >>> rows = [{"folder": "examples/demo", "kind": "example", "names": ["demo", "shown"]}]
    >>> _forgiven({"leftOut": rows}, {"core", "demo", "shown"}, {"core", "shown"})
    ({'demo'}, [{'folder': 'examples/demo', 'kind': 'example', 'names': ['demo']}])
    >>> _forgiven({"leftOut": rows}, {"demo", "shown"}, {"shown"}), _forgiven({}, {"core"}, set())
    ((set(), []), (set(), []))
    """
    rows = inp.get("leftOut") or []
    listed = {name for row in rows for name in row["names"]}
    names = (counted & listed) - documented if counted - listed else set()
    rows = [{**row, "names": [n for n in row["names"] if n in names]} for row in rows]
    return names, [row for row in rows if row["names"]]


def _reads_surface(inp):
    """True when the scalar branch reads its surface: a `barrelSet` read from the source (a counted set is)."""
    return inp.get("barrelSet") is not None and (inp.get("sourceRead") is True or inp.get("setCounted") is True)


def _whole(inp, named):
    """The whole source surface both branches find a stale name against: the counted set `named` and `allSet`
    (from --surface, the `all` set and every name on the surface's export records, so a nested Python entry's
    names count though they leave `all`). The counted set is always part of it.

    >>> sorted(_whole({"allSet": ["alpha", "tierB", "nested", "", 3]}, {"alpha", "scoped"}))
    ['alpha', 'nested', 'scoped', 'tierB']
    >>> sorted(_whole({}, {"alpha"}))
    ['alpha']
    """
    return named | {n for n in inp.get("allSet") or [] if isinstance(n, str) and n}


def _scalar_surface(inp, denominator):
    """What the scalar branch reads from a surface read from the source: the stale names, the documented names
    the whole surface (`_whole`: S and `allSet`) lacks, and, when it counts its named set S (`setCounted`, a
    non-empty scope set), the documented names S holds, the names of S the skill does not document and the
    set's size, with the warnings. The denominator stays the stored count."""
    named = {n for n in inp["barrelSet"] if isinstance(n, str) and n}
    set_name = _surface_set_name(inp)
    whole = _whole(inp, named)
    names, candidates, counted_as = _counted_names(inp, whole, named)
    documented_set = set(names.values())
    warnings = []
    counted = inp.get("setCounted") is True and set_name != "all"
    if counted and not named:
        # An empty set would read 0% by construction: the lookup counts instead.
        warnings.append(f"the `{set_name}` set names no export: the numerator is looked up in the skill instead")
        counted = False
    out = {"counted": counted, "stale": sorted(candidates - whole), "warnings": warnings, "names": names,
           "countedAs": {**counted_as, **_source_search(inp, sorted(candidates - whole), documented_set)}}
    if counted:
        forgiven, rows = _forgiven(inp, named, documented_set)
        if len(named) != denominator:
            less = f" less the {len(forgiven)} names not counted" if forgiven else ""
            warnings.append(
                f"the `{set_name}` set holds {len(named)} names and the stored count "
                f"(`stats.effective_denominator`) is {denominator}: the denominator stays the stored count{less}, so "
                "`missing` and `missingCount` can differ")
        out.update({"documentedNames": sorted(documented_set & named),
                    "missing": sorted(named - documented_set - forgiven),
                    "surfaceSet": set_name, "surfaceSetSize": len(named), "leftOut": rows,
                    "forgiven": len(forgiven)})
    return out


def _docs_only(inp):
    tally = _inventory().completeness(inp["exports"])
    total = tally["total"]
    if total == 0:
        return make_error(
            "docsOnly branch: the inventory documents no item, so Export Coverage is "
            "undefined; the §2b docs-only guard should HALT"
        )
    return {
        "branch": "docsOnly",
        "denominatorSource": "docsOnly",
        "denominator": total,
        "documented": tally["complete"],
        "missing": [],
        "missingCount": total - tally["complete"],
        "stale": [],
        "staleCount": 0,
        "staleApplicable": False,
        "exportCoverage": round2(tally["complete"] / total * 100),
        "incomplete": tally["incomplete"],
    }


def command_words(name):
    """The words of a command name that name a command (COMMAND_WORD_RE), in order.

    >>> command_words("qmd collection add <path> [--name N]")
    ['qmd', 'collection', 'add']
    >>> command_words("check [target]")
    ['check']
    """
    return [w for w in name.split() if COMMAND_WORD_RE.fullmatch(w)]


def _names_command(words, path, parent_unknown=False):
    """Whether a documented command's `words` name the declared command `path` (its words): the path opens
    them, or follows their first word, the program's name (`qmd collection add` names `collection add`, and
    `collection`, its parent, which it documents a subcommand of; it names no `add` of the root). A command whose
    parents the reader could not see (`parentKnown` false: a group another module defines) is also named by words
    that end with its path (`tool db migrate` names such a `migrate`)."""
    k = len(path)
    return bool(path) and (words[:k] == path or words[1:1 + k] == path
                           or (parent_unknown and len(words) >= k and words[len(words) - k:] == path))


def _ends_with(longer, shorter):
    return len(longer) >= len(shorter) and longer[len(longer) - len(shorter):] == shorter


def _declared_paths(command):
    """Each word list a declared command answers to: its name, and its name with an alias for its last word."""
    words = command["name"].split()
    paths = [words]
    for alias in command.get("aliases") or []:
        if isinstance(alias, str) and alias.strip():
            paths.append(words[:-1] + alias.split())
    return paths


def _command_label(command, homonyms):
    """A declared command's name, with its place when another file declares the same name."""
    name = command["name"]
    return f"{name} ({command['file']}:{command['line']})" if name in homonyms else name


def _command_citations(entry, doc_lines, places):
    """The `[AST:]` and `[SRC:]` citations a documented command's place writes (validate-inventory.py's
    form_citations), those with a line only: a citation of a whole file would name every command it declares."""
    at = _inventory().parse_at(entry.get("at"))
    if at is None:
        return set()
    path, line = at
    lines = doc_lines(path)
    others = {other for where, other in places.get(entry["name"], ()) if where == path and other != line}
    return {c for c in _inventory().form_citations(lines, line, entry["name"], others) if c[1] is not None}


def _command_surface(inp, doc_text=None):
    """The command branch: the commands the source declares (read-command-surface.py read) as the denominator,
    each documented when a documented `command` entry's own citations name its declaration (the queue's rule:
    `[AST:src/cli.py:L40]` at the place of `tool deploy`) or the entry's name names it (`qmd collection add`
    names `collection add`, an alias included; see _names_command for a command whose parents are unknown).
    Stale is not judged: a documented command the reader did not find may sit in a framework it does not read.
    The commands `read` left out (hidden ones, the program itself) are listed as `notCounted`, never counted."""
    declared = [c for c in inp["commands"] if isinstance(c, dict) and isinstance(c.get("name"), str)
                and c["name"].strip() and isinstance(c.get("file"), str)]
    if not declared:
        return make_error(
            "command branch: the source declares no command (read-command-surface.py found none), so the "
            "command surface is empty; coverage-check.md §2b should not pick it")
    entries = [e for e in inp["exports"] if isinstance(e, dict) and e.get("kind") == "command"
               and isinstance(e.get("name"), str) and e["name"].strip()]
    root = inp.get("skillPackagePath")
    texts = {}

    def doc_lines(path):
        if path not in texts:
            try:
                # on newlines only, as validate-inventory.py counts the lines of an `at`
                texts[path] = (Path(root) / path).read_bytes().decode("utf-8").split("\n") if root else []
            except (OSError, UnicodeDecodeError):
                texts[path] = []
        return texts[path]

    places = {}
    for entry in entries:
        at = _inventory().parse_at(entry.get("at"))
        if at is not None:
            places.setdefault(entry["name"], []).append(at)
    counts = {}
    for c in declared:
        counts[c["name"]] = counts.get(c["name"], 0) + 1
    homonyms = {name for name, n in counts.items() if n > 1}
    # A command whose parents the reader could not see is named by its own words, which another declared command
    # may end with (a cobra `create` in each package no `AddCommand` the reader resolved adds): a documented name
    # cannot tell those apart, so only a citation binds them. Commands whose full paths are known are told apart
    # by their paths; two that declare one path (two entry points) are both named by it.
    paths = [_declared_paths(c) for c in declared]
    unsure = set()
    for i, c in enumerate(declared):
        if c.get("parentKnown") is not False:
            continue
        if any(j != i and any(_ends_with(other, own) for other in paths[j] for own in paths[i])
               for j in range(len(declared))):
            unsure.add(i)
    # each entry's words and own citations, read once
    read = [(entry, command_words(entry["name"]), _command_citations(entry, doc_lines, places) if root else set())
            for entry in entries]
    bindings, bound_entries = [], set()
    for i, c in enumerate(declared):
        parent_unknown = c.get("parentKnown") is False
        lines = [v for v in (c.get("line"), c.get("functionLine")) if isinstance(v, int) and not isinstance(v, bool)]
        start = min(lines) if lines else None
        end = c["end"] if isinstance(c.get("end"), int) and start is not None and c["end"] >= start else start
        by, named_by = set(), []
        for entry, words, citations in read:
            hit = False
            if i not in unsure and any(_names_command(words, p, parent_unknown) for p in paths[i]):
                by.add("name")
                hit = True
            if start is not None and citations and _inventory().cites_declaration(citations, c["file"], start, end):
                by.add("citation")
                hit = True
            if hit:
                named_by.append(entry["name"])
                bound_entries.add(entry["name"])
        if by:
            bindings.append({"command": _command_label(c, homonyms), "file": c["file"], "line": c.get("line"),
                             "by": sorted(by), "entries": sorted(set(named_by))})
    bound = {b["command"] for b in bindings}
    labels = [_command_label(c, homonyms) for c in declared]
    missing = [{"name": label, "file": c["file"], "line": c.get("line")}
               for label, c in zip(labels, declared) if label not in bound]
    denominator, documented = len(declared), len(bound)
    return {
        "branch": "command",
        "denominatorSource": "command",
        "denominator": denominator,
        "documented": documented,
        "documentedNames": sorted(bound),
        "missing": sorted(m["name"] for m in missing),
        "missingCount": len(missing),
        "missingCommands": sorted(missing, key=lambda m: m["name"]),
        "stale": [],
        "staleCount": 0,
        "staleApplicable": False,
        "exportCoverage": round2(documented / denominator * 100),
        "bindings": sorted(bindings, key=lambda b: b["command"]),
        "unbound": sorted({e["name"] for e in entries} - bound_entries),
        "frameworks": inp.get("commandFrameworks") or {},
        "commandFiles": sorted({c["file"] for c in declared}),
        "notCounted": [{k: n.get(k) for k in ("name", "file", "line", "why")}
                       for n in inp.get("commandNotCounted") or []
                       if isinstance(n, dict) and isinstance(n.get("name"), str)],
    }


def reconcile(inp, doc_text=None):
    """Pure reconciliation. `doc_text` may be injected (tests); else loaded from disk. The inventory's open
    readings, a non-empty `undecided` (#1021), ride along unchanged in every branch's result, for render."""
    result = _reconcile(inp, doc_text)
    if result.get("code") != "INVALID_INPUT" and inp.get("undecided"):
        result["undecided"] = inp["undecided"]
    return result


def _reconcile(inp, doc_text=None):
    """The branch `denominatorSource` picks (reconcile)."""
    err = _validate(inp)
    if err:
        return make_error(err)

    source = inp["denominatorSource"]

    if source == "docsOnly":
        return _docs_only(inp)

    if source == "command":
        return _command_surface(inp, doc_text)

    if source == "barrel":
        barrel_set = build_barrel_set(inp)
        if not barrel_set:
            return make_error(
                "barrel branch: barrel_set is empty (denominator 0). "
                "Export Coverage is undefined; upstream §2b zero-exports guard should HALT"
            )
        whole = _whole(inp, barrel_set)
        names, candidates, counted_as = _counted_names(inp, whole, barrel_set)
        documented_set = set(names.values())
        documented_names = documented_set & barrel_set
        forgiven, left_out = _forgiven(inp, barrel_set, documented_set)
        missing = sorted(barrel_set - documented_set - forgiven)
        # A documented name the counted set leaves out but the whole surface holds is neither counted nor stale,
        # and neither is a documented command or tool, which declares no export (build_stale_candidates).
        stale = sorted(candidates - whole)
        denominator = len(barrel_set - forgiven)
        documented = len(documented_names)
        return {
            "branch": "enumerated",
            "denominatorSource": source,
            "denominator": denominator,
            "documented": documented,
            "documentedNames": sorted(documented_names),
            "missing": missing,
            "missingCount": len(missing),
            "stale": stale,
            "staleCount": len(stale),
            "staleApplicable": True,
            "exportCoverage": round2(documented / denominator * 100),
            **({"leftOut": left_out} if left_out else {}),
            **counted_as,
            **_source_search(inp, stale, documented_set),
        }

    # scalar / stack: looked-up numerator against SKILL.md ∪ references
    denominator = inp["denominatorValue"]
    if denominator == 0:
        return make_error(
            f"{source} branch: denominatorValue is 0. Export Coverage is undefined; "
            "upstream §2b guard should HALT before reconciliation"
        )

    numerator_source = "lookup"
    surface = _scalar_surface(inp, denominator) if source == "scalar" and _reads_surface(inp) else None
    counts_as = surface["names"] if surface is not None else {}
    # a name a CommonJS reading lacks is no export the stored count can hold, so it stands for none of them
    held = _whole(inp, set(inp["barrelSet"])) if surface is not None and "commonjs" in inp else None
    if surface is not None and surface["counted"]:
        # The named set the surface counts: the numerator counts only its documented names, so a documented
        # extra never offsets an undocumented export. Neither the doc-text lookup nor §2b's verified count is
        # read: both count names without knowing which the set holds.
        documented = len(surface["documentedNames"])
        numerator_source = "surface"
        if surface["forgiven"]:
            # The stored count may not hold the forgiven names: it never goes below the project's own names, and
            # never up.
            own = documented + len(surface["missing"])
            denominator = min(denominator, max(denominator - surface["forgiven"], own))
    elif source == "scalar" and inp.get("verifiedNumerator") is not None:
        # §2b's numerator ground truth found the declared count padded: its
        # verified count is authoritative and replaces the lookup.
        documented = inp["verifiedNumerator"]
        numerator_source = "verified"
        if held is not None and inp.get("verifiedNames") is not None:
            documented = len({counts_as.get(name, name) for name in inp["verifiedNames"]} & held)
    else:
        if doc_text is None:
            doc_text = load_doc_text(inp["skillPackagePath"])
        if source == "scalar":
            candidates = sorted(build_documented_set(inp.get("exports")) | set(counts_as))
        else:  # stack
            candidates = [n for n in inp["compositionNames"] if isinstance(n, str) and n]
            if inp.get("compositionBasis") == "provenance" and isinstance(inp.get("exports"), list):
                # #1068: a cited export name counts only when the inventory gives it an entry, as §2b's
                # numerator check counts. Library and pair names (`composition`) name no export, so the
                # inventory never lists them and the text alone decides.
                candidates = _inventory().listed_names(candidates, inp["exports"], inp.get("moduleNames"))
        present = {counts_as.get(name, name) for name in names_present(candidates, doc_text)}
        documented = len(present if held is None else present & held)

    # The numerator and the resolved denominator can measure different sets,
    # so `documented` can legitimately exceed `denominator`: a looked-up
    # numerator counts every documented name the skill writes, migration
    # aliases, re-exported sibling symbols and other extras included, against
    # a consumer-surface denominator, and a counted set can hold more names
    # than the stored count. Left unbounded that yields a negative Missing and
    # >100% coverage (which compute-score.py then rejects outright as out of
    # range).
    #
    # `documented` stays the true count: it is reported as "Documented in
    # SKILL.md", so capping it would print a number that was never measured.
    # The derived ratio is what gets bounded, and the surplus is surfaced rather
    # than swallowed so a deflated denominator stays visible.
    surplus = max(0, documented - denominator)
    coverage_uncapped = round2(documented / denominator * 100)
    result = {
        "branch": source,
        "denominatorSource": source,
        "denominator": denominator,
        "documented": documented,
        "missing": [],
        "missingCount": max(0, denominator - documented),
        "numeratorSurplus": surplus,
        "stale": [],
        "staleCount": 0,
        "staleApplicable": False,
        "exportCoverage": min(100.0, coverage_uncapped),
        "coverageUncapped": coverage_uncapped,
        "coverageCapped": surplus > 0,
    }
    if source == "scalar":
        result["numeratorSource"] = numerator_source
    if surface is not None:
        # Stale is valid against the whole surface whether or not the branch counts its set.
        result.update({"stale": surface["stale"], "staleCount": len(surface["stale"]), "staleApplicable": True})
        if surface["counted"]:
            result.update({key: surface[key] for key in ("documentedNames", "missing", "surfaceSet",
                                                         "surfaceSetSize")})
            if surface["leftOut"]:
                result["leftOut"] = surface["leftOut"]
        result.update(warnings=surface["warnings"], **surface["countedAs"])
    return result


# --- The Coverage Analysis section (render) -----------------------------------

BRANCHES = ("enumerated", "scalar", "stack", "docsOnly", "command")
# Why a branch names no export: the line it writes in place of the table, and its stale count.
NO_NAMES = {
    "scalar": "the scalar denominator (`stats.effective_denominator`) counts the exports without naming them",
    "stack": "the stack denominator counts the composition surface without naming each export",
    "docsOnly": "a docs-only run has no source surface",
}
NO_TABLE = {
    "scalar": f"No per-export table: {NO_NAMES['scalar']}. The summary below gives the counts.",
    "stack": f"No per-export table: {NO_NAMES['stack']}. The summary below gives the counts.",
    "docsOnly": f"No per-export table: {NO_NAMES['docsOnly']} to compare against. The summary below gives its "
                "documentation completeness.",
}

_GAP_LEDGER_MODULE = None


class RenderError(Exception):
    """A render input that is not the result of the script that writes it."""


def _gap_ledger():
    """gap-ledger.py beside this script: its rule for a missing export's Source gives the Source Location."""
    global _GAP_LEDGER_MODULE
    if _GAP_LEDGER_MODULE is None:
        sibling = Path(__file__).resolve().parent / "gap-ledger.py"
        spec = importlib.util.spec_from_file_location("skf_gap_ledger_render", sibling)
        if spec is None or spec.loader is None or not sibling.is_file():
            raise RenderError(f"gap-ledger.py not found beside {Path(__file__).name}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _GAP_LEDGER_MODULE = module
    return _GAP_LEDGER_MODULE


def _pct(value):
    """A score as the report writes it.

    >>> _pct(60.0), _pct(66.67), _pct(None)
    ('60%', '66.67%', 'N/A')
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return "N/A"
    return f"{int(value)}%" if float(value).is_integer() else f"{value}%"


def _cell(text):
    """A table cell: a `|` would end it."""
    return str(text).replace("|", "\\|")


def _string_list(data, key, label):
    value = data.get(key)
    if value is None:
        return []
    if not isinstance(value, list):
        raise RenderError(f"{label}: `{key}` is not a list")
    return [v for v in value if isinstance(v, str) and v]


def _incomplete(item):
    """A docs-only item and the fields it lacks.

    >>> _incomplete({"name": "load", "kind": "function", "missing": ["params", "return_type"]})
    '`load` (function) lacks `params`, `return_type`'
    """
    fields = ", ".join(f"`{field}`" for field in item.get("missing") or [])
    return f"`{item.get('name')}` ({item.get('kind')}) lacks {fields}"


def _borderline(item, who):
    """One reading the rules leave open (#1021), as Borderline Calls lists it: each field on one line, a closing
    period dropped.

    >>> print(_borderline({"export": "run", "at": "SKILL.md:9", "rule": "Own code.", "reading": "a form",
    ...                    "other_gap": "no gap"}, "inventory reader"))
    `run` (SKILL.md:9), inventory reader: a form; left open by: Own code; the other reading gives: no gap
    >>> print(_borderline({"export": "x", "at": None, "rule": "r ...", "reading": "a", "other_gap": "g"}, "judge"))
    `x`, judge: a; left open by: r ...; the other reading gives: g
    """
    def text(field):
        value = " ".join(str(item.get(field) or "").split())
        return value[:-1] if value.endswith(".") and not value.endswith("..") else value

    place = f" ({text('at')})" if text("at") else ""
    return (f"`{text('export')}`{place}, {who}: {text('reading')}; left open by: {text('rule')}; "
            f"the other reading gives: {text('other_gap')}")


def _left_out(surface):
    """The Coverage Summary lines for the names the surface leaves out or puts back, and for the names no recipe
    found (one the runner's trace placed in no file is not located), each only when it names one.

    >>> for line in _left_out({
    ...         "excluded": {"outsideScope": [{"name": "gen", "file": "src/gen.ts"}],
    ...                      "nestedEntries": [{"entry": "pkg/api/__init__.py", "within": "pkg/__init__.py",
    ...                                         "names": ["router"]}]},
    ...         "guards": {"staleScope": {"restored": [{"name": "old", "file": "src/old.ts", "line": 4}]}},
    ...         "extractionGaps": [{"name": "fn", "file": "src/fn.ts", "line": 3},
    ...                            {"name": "Lance", "file": None, "line": None}]}):
    ...     print(line)
    - **Scoped Out by the Brief:** `gen` (src/gen.ts)
    - **Nested Entry Points:** `pkg/api/__init__.py` inside `pkg/__init__.py`: `router`
    - **Restored by the Stale-Scope Guard:** `old` (src/old.ts:4)
    - **Extraction Gaps:** `fn` (src/fn.ts:3), `Lance` (not located)
    >>> _left_out({"excluded": {"outsideScope": [], "nestedEntries": []}, "guards": None, "extractionGaps": []})
    []
    """
    def items(value):
        return [i for i in value if isinstance(i, dict)] if isinstance(value, list) else []

    def where(item):
        file, line = item.get("file"), item.get("line")
        if not isinstance(file, str) or not file:
            return ""
        return f" ({file}:{line})" if isinstance(line, int) and not isinstance(line, bool) else f" ({file})"

    excluded = surface.get("excluded") if isinstance(surface.get("excluded"), dict) else {}
    guards = surface.get("guards") if isinstance(surface.get("guards"), dict) else {}
    stale_scope = guards.get("staleScope") if isinstance(guards.get("staleScope"), dict) else {}
    lines = []
    scoped = [f"`{i['name']}`{where(i)}" for i in items(excluded.get("outsideScope"))
              if isinstance(i.get("name"), str)]
    if scoped:
        lines.append(f"- **Scoped Out by the Brief:** {', '.join(scoped)}")
    nested = [f"`{i['entry']}` inside `{i.get('within')}`: "
              + ", ".join(f"`{n}`" for n in i.get("names") or [] if isinstance(n, str))
              for i in items(excluded.get("nestedEntries")) if isinstance(i.get("entry"), str)]
    if nested:
        lines.append(f"- **Nested Entry Points:** {'; '.join(nested)}")
    restored = [f"`{i['name']}`{where(i)}" for i in items(stale_scope.get("restored"))
                if isinstance(i.get("name"), str)]
    if restored:
        lines.append(f"- **Restored by the Stale-Scope Guard:** {', '.join(restored)}")
    # A name no recipe found is on the surface: the signature plan judges it when documented, and no step reads it
    # by eye, so the summary lists it (#1048).
    gaps = [f"`{i['name']}`{where(i) or ' (not located)'}" for i in items(surface.get("extractionGaps"))
            if isinstance(i.get("name"), str)]
    if gaps:
        lines.append(f"- **Extraction Gaps:** {', '.join(gaps)}")
    return lines


# The denominator record (#1186): the annotation of each `denominator.clause` load-coverage-inputs.py picks,
# filled from the surface's `candidates` ({X} the set word below, {F} and {U} the files and union of its set).
DENOMINATOR_ANNOTATIONS = {
    "standard-barrel": "barrel",
    "empty-barrel": "Empty barrel, denominator: scope.include union ({scopeIncludeUnion} exports)",
    "stratified-scope": "Stratified scope, denominator: {X} ({F} {files_wording}, {U} exports union)",
    "pattern-reference": "Pattern-reference, denominator: {pattern_set} ({pattern_count} pattern surfaces)",
    "specific-modules": ("Specific-modules subset, denominator: in-scope reachable barrel ({scopeIncludeUnion} items "
                         "from {scopeIncludeFiles} files, after scope.include/exclude filtering)"),
    "multi-entry": ("Multi-entry (exports-map), denominator: {X} ({subpathEntries} subpath entry points, "
                    "{subpathUnion} exports union; root barrel: {rootBarrel})"),
}
# A clause's set, as its annotation names it.
SET_WORDS = {"tier_a_include": "tier_a_include union", "scope.include": "scope.include union",
             "subpaths": "subpath union", "all": "all set"}
# The clauses whose candidates the Denominator Candidates block compares, and its bullets: (label, the
# `candidates` field, the `surfaceSet` that chooses it).
AUDITED_CLAUSES = ("stratified-scope", "multi-entry")
CANDIDATE_BULLETS = (
    ("`stats.effective_denominator`", "statsEffectiveDenominator", None),
    ("`scope.tier_a_include` union", "tierAIncludeUnion", "tier_a_include"),
    ("`scope.include` union", "scopeIncludeUnion", "scope.include"),
    ("exports-map subpath union", "subpathUnion", "subpaths"),
)
UNVERIFIED = "; effective_denominator used unverified: no source access to re-derive the barrel"


def _n(value):
    """A count as the denominator record writes it: `absent` for a null one.

    >>> _n(12), _n(0), _n(None), _n(True)
    ('12', '0', 'absent', 'absent')
    """
    return str(value) if isinstance(value, int) and not isinstance(value, bool) else "absent"


def _clause_annotation(surface, picked):
    """The `Denominator:` annotation of a clause-picked denominator, with its suffixes."""
    clause, chosen, absent = picked.get("clause"), picked.get("surfaceSet"), picked.get("absentSet")
    if clause not in DENOMINATOR_ANNOTATIONS:
        raise RenderError(f"--surface `denominator.clause` {clause!r} is no clause load-coverage-inputs.py picks")
    scalar = picked.get("branch") == "scalar"
    counts = surface.get("candidates") if isinstance(surface.get("candidates"), dict) else {}
    of_set = {"tier_a_include": ("tierAIncludeFiles", "tierAIncludeUnion"),
              "scope.include": ("scopeIncludeFiles", "scopeIncludeUnion")}.get(chosen, (None, None))
    inputs = surface.get("inputs") if isinstance(surface.get("inputs"), dict) else {}
    canonical = surface.get("canonical") if isinstance(surface.get("canonical"), dict) else {}
    # over the tier A set when the surface has it, else the canonicalized provenance map the --fold rerun counted
    over_tier_a = chosen == "tier_a_include"
    fields = {key: _n(value) for key, value in counts.items()}
    fields |= {
        "X": "effective_denominator" if scalar else SET_WORDS.get(absent or chosen, str(absent or chosen)),
        "F": _n(counts.get(of_set[0])) if of_set[0] else "absent",
        "U": _n(counts.get(of_set[1])) if of_set[1] else "absent",
        # A name read by eye, or a quick name, sits at its entry file, not the file that defines it.
        "files_wording": "files define its names" if inputs.get("extraction") else "files its names sit at",
        "pattern_set": "tier_a_include union" if over_tier_a else "canonicalized provenance-map count",
        "pattern_count": _n(counts.get("tierAIncludeUnion") if over_tier_a else canonical.get("canonical")),
    }
    for name in ("scopeIncludeUnion", "scopeIncludeFiles", "subpathEntries", "subpathUnion", "rootBarrel"):
        fields.setdefault(name, "absent")
    text = DENOMINATOR_ANNOTATIONS[clause].format(**fields)
    if absent:
        text += f" ({absent} set absent: all set used)"
    guards = surface.get("guards") if isinstance(surface.get("guards"), dict) else {}
    deflation = guards.get("deflation") if isinstance(guards.get("deflation"), dict) else {}
    if scalar and deflation.get("applicable") is not True:
        text += UNVERIFIED
    return text


def _candidates_block(surface, picked):
    """The Denominator Candidates block of a stratified-scope or multi-entry clause, its chosen count marked."""
    counts = surface.get("candidates") if isinstance(surface.get("candidates"), dict) else {}
    scalar = picked.get("branch") == "scalar"
    lines = [f"**Denominator Candidates** ({picked['clause']} audit trail):"]
    for label, field, chosen_by in CANDIDATE_BULLETS:
        chosen = (chosen_by is None) if scalar else (chosen_by is not None and chosen_by == picked.get("surfaceSet"))
        lines.append(f"- {label}: {_n(counts.get(field))}" + (" ← chosen" if chosen else ""))
    lines.append(f"- root barrel: {_n(counts.get('rootBarrel'))} "
                 "(secondary candidate: root-barrel-vs-subpath-union audit)")
    return lines


def denominator_record(coverage, surface=None, inputs=None):
    """The denominator record's lines, ending in a blank one, or [] when there is none (see the module docstring).

    >>> denominator_record({"branch": "docsOnly"})
    ['**Denominator:** docs-only completeness', '']
    >>> denominator_record({"branch": "stack", "denominator": 7}, None, {"stack": {"basis": "composition"}})
    ['**Denominator:** stack composition (7 libraries + integration pairs)', '']
    >>> denominator_record({"branch": "enumerated"}, {"exports": [], "denominator": {
    ...     "clause": "empty-barrel", "branch": "barrel", "surfaceSet": "scope.include"},
    ...     "candidates": {"scopeIncludeUnion": 14}})
    ['**Denominator:** Empty barrel, denominator: scope.include union (14 exports)', '']
    >>> denominator_record({"branch": "enumerated"}, {"exports": []})
    []
    """
    branch = coverage.get("branch")
    if inputs is not None and not (isinstance(inputs, dict) and "stack" in inputs):
        raise RenderError("--coverage-inputs is not load-coverage-inputs.py metadata's result (no `stack` key)")
    picked = surface.get("denominator") if isinstance(surface, dict) else None
    if branch == "docsOnly":
        annotation = "docs-only completeness"
    elif branch == "stack":
        if inputs is None:
            raise RenderError("a stack's denominator is named by `stack.basis`: pass --coverage-inputs")
        stack = inputs.get("stack") if isinstance(inputs.get("stack"), dict) else {}
        unit = {"provenance": "cited contracts", "composition": "libraries + integration pairs"}.get(
            stack.get("basis"))
        if unit is None:
            raise RenderError("--coverage-inputs holds no stack `basis` (provenance or composition)")
        annotation = f"stack composition ({_n(coverage.get('denominator'))} {unit})"
    elif isinstance(picked, dict):
        annotation = _clause_annotation(surface, picked)
        if inputs is not None and inputs.get("scopeType") == "reference-app":
            # No clause counts a reference app's pattern surfaces yet: the line says which set it counted instead.
            count = inputs.get("patternSurfacesDocumented")
            documented = f"{count} " if isinstance(count, int) and not isinstance(count, bool) else ""
            annotation += f"; reference app: this set is counted, not its {documented}documented pattern surfaces"
    else:
        return []
    lines = [f"**Denominator:** {annotation}"]
    canonical = surface.get("canonical") if isinstance(surface, dict) else None
    if isinstance(canonical, dict) and isinstance(canonical.get("summary"), str) and canonical["summary"].strip():
        lines.append(canonical["summary"])
    # The clause's audit trail.
    if isinstance(picked, dict) and picked.get("clause") in AUDITED_CLAUSES:
        lines += _candidates_block(surface, picked)
    return lines + [""]


def _rows(coverage, surface, signatures):
    """The Export Coverage table of the enumerated branch."""
    if "documentedNames" not in coverage:
        raise RenderError("--coverage has no `documentedNames`: write it again with this reconcile-coverage.py")
    documented = set(_string_list(coverage, "documentedNames", "--coverage"))
    missing = set(_string_list(coverage, "missing", "--coverage"))
    stale = set(_string_list(coverage, "stale", "--coverage"))
    mismatched, critical, compared, graded, compared_at = set(), set(), set(), {}, {}
    if signatures is not None:
        named = [m for m in signatures.get("mismatches") or []
                 if isinstance(m, dict) and isinstance(m.get("name"), str)]
        mismatched = {m["name"] for m in named}
        # A Low or an Info mismatch (a caller-invisible difference) warns; any other fails.
        critical = {m["name"] for m in named if m.get("severity") not in NON_BLOCKING_MISMATCH}
        # The more severe non-blocking grade of each name: Low over Info.
        for severity in reversed(NON_BLOCKING_MISMATCH):
            graded.update({m["name"]: severity for m in named if m.get("severity") == severity})
        compared = set(_string_list(signatures, "comparedNames", "--signatures"))
        # A mismatched name sits at the declaration its most severe mismatch was compared with, which the
        # surface's first record of a name it records in several files need not be.
        for m in sorted(named, key=lambda m: (NON_BLOCKING_MISMATCH.index(m["severity"]) + 1
                                              if m.get("severity") in NON_BLOCKING_MISMATCH else 0)):
            if isinstance(m.get("file"), str) and m["file"] and isinstance(m.get("line"), int):
                compared_at.setdefault(m["name"], f"{m['file']}:{m['line']}")
    kinds, sources = {}, {}
    if surface is not None:
        for record in surface["exports"]:
            if isinstance(record, dict) and isinstance(record.get("name"), str) and record.get("kind"):
                kinds.setdefault(record["name"], str(record["kind"]))
        sources = _gap_ledger()._surface_sources(surface)
    sources.update(compared_at)
    rows = ["| Export | Type | Documented | Signature | Source Location | Status |",
            "|--------|------|------------|-----------|-----------------|--------|"]
    for name in sorted(documented | missing | stale | mismatched):
        if name in critical:
            signature = "no"
        elif name in mismatched:
            signature = f"yes ({graded[name]})"
        elif name in compared:
            signature = "yes"
        elif signatures is None and name not in missing:
            signature = "unverified"
        else:
            signature = "-"
        status = ("FAIL" if name in critical
                  else "WARN" if name in mismatched or name in missing or name in stale else "PASS")
        rows.append(f"| `{_cell(name)}` | {_cell(kinds.get(name, '-'))} | {'no' if name in missing else 'yes'} "
                    f"| {signature} | {_cell(sources.get(name, '-'))} | {status} |")
    return rows


def _not_counted(rows):
    """The Coverage Summary line for the names _forgiven leaves out of the count.

    >>> print(_not_counted([{"folder": "examples/demo", "kind": "example", "names": ["demo", "shown"]}]))
    - **Not Counted:** 2 undocumented names of packages that look like dependencies, examples or test fixtures: \
`examples/demo` (2). To count a folder, name it in the brief's `scope.include`.
    """
    shown = ", ".join(f"`{row['folder']}` ({len(row['names'])})" for row in rows[:MAX_FOLDERS])
    rest = f" and {len(rows) - MAX_FOLDERS} more" if len(rows) > MAX_FOLDERS else ""
    count = len({name for row in rows for name in row["names"]})
    return (f"- **Not Counted:** {count} undocumented name{'' if count == 1 else 's'} of packages that look like "
            f"dependencies, examples or test fixtures: {shown}{rest}. To count a folder, name it in the brief's "
            "`scope.include`.")


def render(coverage, surface=None, signatures=None, inputs=None):
    """The Coverage Analysis section after its header lines, as Markdown (see the module docstring); `inputs` is
    load-coverage-inputs.py metadata's result (coverage-inputs.json)."""
    if not isinstance(coverage, dict) or coverage.get("branch") not in BRANCHES:
        raise RenderError("--coverage is not reconcile-coverage.py's result (no known `branch`)")
    if surface is not None and not (isinstance(surface, dict) and isinstance(surface.get("exports"), list)):
        raise RenderError("--surface is not load-coverage-inputs.py surface's result (no `exports` list)")
    if signatures is not None and not (isinstance(signatures, dict) and signatures.get("valid") is True):
        raise RenderError("--signatures is not score-signatures.py score's result (no `valid: true`)")
    branch = coverage["branch"]
    docs_only = branch == "docsOnly"
    if branch == "command":
        return render_command(coverage, signatures)

    if surface is None:
        files = "N/A: no source surface"
    else:
        files = len({r["file"] for r in surface["exports"]
                     if isinstance(r, dict) and isinstance(r.get("file"), str) and r["file"]})
    lines = denominator_record(coverage, surface, inputs)
    lines += [f"**Files Analyzed:** {files}", "", "### Export Coverage", ""]
    # A scalar result that counts its set names its exports as the enumerated branch does.
    named = branch == "enumerated" or (branch == "scalar" and "documentedNames" in coverage)
    lines += _rows(coverage, surface, signatures) if named else [NO_TABLE[branch]]

    denominator, documented = coverage.get("denominator"), coverage.get("documented")
    missing_count, coverage_pct = coverage.get("missingCount"), _pct(coverage.get("exportCoverage"))
    lines += ["", "### Coverage Summary", ""]
    if docs_only:
        incomplete = [_incomplete(item) for item in coverage.get("incomplete") or [] if isinstance(item, dict)]
        lines += [f"- **Exports Found:** {denominator} documented items",
                  f"- **Documented:** {documented} complete ({coverage_pct})",
                  f"- **Missing Documentation:** {missing_count} incomplete"
                  + (f": {'; '.join(incomplete)}" if incomplete else "")]
    else:
        capped = coverage.get("coverageCapped")
        floored = " (a floored residual: the numerator exceeds the denominator)" if capped else ""
        lines += [f"- **Exports Found:** {denominator}",
                  f"- **Documented:** {documented} ({coverage_pct})",
                  f"- **Missing Documentation:** {missing_count}{floored}"]
        if coverage.get("leftOut"):
            lines.append(_not_counted(coverage["leftOut"]))
    mismatches = signatures.get("mismatches") if signatures is not None else None
    if isinstance(mismatches, list):
        named = [m for m in mismatches if isinstance(m, dict)]
        lenient = sum(1 for m in named if m.get("severity") in NON_BLOCKING_MISMATCH)
        lines.append(f"- **Signature Mismatches:** {len(named) - lenient}"
                     + (f", plus {lenient} graded Low or Info and counted as matching" if lenient else ""))
    else:
        lines.append("- **Signature Mismatches:** N/A")
    extraction = surface.get("extraction") if surface is not None else None
    commonjs = extraction.get("commonjs") if isinstance(extraction, dict) else None
    if isinstance(commonjs, list):
        # the runner ran none of the code, so a documented name the reading lacks may well be an export
        # one the brief scopes out was read, and has its own gap
        outside = _gap_ledger()._outside_scope(surface) or {}
        searched = coverage.get("sourceSearch") or {}
        gone = [item["name"] for item in searched.get("absent") or []]
        unchecked = sum(1 for n in coverage.get("stale") or []
                        if n not in gone and (n not in outside or not _gap_ledger()._scoped_out_by(outside[n])))
        unchecked += len(searched.get("unchecked") or [])
        lines.append("- **Stale Documentation:** N/A: the CommonJS names may be incomplete"
                     + (f", so {unchecked} documented {'name' if unchecked == 1 else 'names'} they lack "
                        f"{'was' if unchecked == 1 else 'were'} not checked by script" if unchecked else ""))
        if gone:
            lines.append(f"- **Not Found in the Source:** {', '.join(f'`{n}`' for n in gone)}: none of the "
                         f"{searched['files']} JavaScript and TypeScript files searched holds the word"
                         f"{'' if len(gone) == 1 else 's'}{_gap_ledger()._unsearched(searched)}; the gap of each says "
                         "what to check")
        lines.append("- **CommonJS Names:** read from the source without running it, so a name set at run time or by "
                     "another module may be missing from the exports counted here"
                     + (". The runner did not read:" if commonjs else ""))
        lines += [f"  - {w}" for w in commonjs if isinstance(w, str)]
        compared = _string_list(signatures, "comparedNames", "--signatures") if signatures is not None else []
        as_member = {n.rpartition(".")[2] for n in compared if "." in n}  # a method's check names its owner
        lines += [f"- **Counted Under Another Name:** `{other}` as "
                  + ("the module's `default`" if name == "default" else
                     f"`{name}`, the source's name for the one value that module exports")
                  + ("" if other in as_member else "; its signature was not compared")
                  for other, name in (coverage.get("countedAs") or {}).items()]
    elif coverage.get("staleApplicable"):
        lines.append(f"- **Stale Documentation:** {coverage.get('staleCount')}, documented extras included")
    else:
        lines.append(f"- **Stale Documentation:** N/A: {NO_NAMES.get(branch, 'the denominator names no stale export')}")
    noted = _string_list(coverage, "warnings", "--coverage")
    if noted:
        lines.append("- **Coverage Warnings:**")
        lines += [f"  - {w}" for w in noted]
    warnings = _string_list(signatures, "warnings", "--signatures") if signatures is not None else []
    if warnings:
        lines.append("- **Scoring Warnings:**")
        lines += [f"  - {w}" for w in warnings]
    # The readings the rules leave open that this verdict rests on (#1021): the inventory reader's, then the judges'.
    calls = [_borderline(item, who) for data, who in ((coverage, "inventory reader"), (signatures, "signature judge"))
             if data is not None and isinstance(data.get("undecided"), list)
             for item in data["undecided"] if isinstance(item, dict)]
    if calls:
        lines.append("- **Borderline Calls:**")
        lines += [f"  - {call}" for call in calls]
    if coverage.get("coverageCapped"):
        lines.append(f"- **Numerator Surplus:** {coverage.get('numeratorSurplus')}, uncapped coverage "
                     f"{_pct(coverage.get('coverageUncapped'))}")
    if surface is not None:
        lines += _left_out(surface)

    scores = signatures or {}
    lines += ["", "### Category Scores", "", "| Category | Score |", "|----------|-------|",
              f"| Export Coverage | {coverage_pct} |",
              f"| Signature Accuracy | {_pct(scores.get('signatureAccuracy'))} |",
              f"| Type Coverage | {_pct(scores.get('typeCoverage'))} |"]
    return "\n".join(lines) + "\n"


def _frameworks(coverage):
    found = coverage.get("frameworks") if isinstance(coverage.get("frameworks"), dict) else {}
    return ", ".join(f"{name} {count}" for name, count in sorted(found.items()))


def render_command(coverage, signatures=None):
    """The Coverage Analysis section of a run the command surface decides (the command branch): the Denominator
    line, a table of the commands the source declares, the summary and the category scores. A missing command is
    a WARN row, as a missing export is."""
    files = _string_list(coverage, "commandFiles", "--coverage")
    denominator, documented = coverage.get("denominator"), coverage.get("documented")
    framework = _frameworks(coverage)
    lines = [f"**Denominator:** command surface ({denominator} commands the source declares, read statically from "
             f"{len(files)} {'file' if len(files) == 1 else 'files'}" + (f": {framework}" if framework else "") + ")",
             "", f"**Files Analyzed:** {len(files)}", "", "### Command Coverage", "",
             "| Command | Documented | Bound By | Source Location | Status |",
             "|---------|------------|----------|-----------------|--------|"]
    bindings = {b["command"]: b for b in coverage.get("bindings") or [] if isinstance(b, dict)
                and isinstance(b.get("command"), str)}
    rows = [(b["command"], "yes", ", ".join(b.get("by") or []) or "-", b.get("file"), b.get("line"), "PASS")
            for b in bindings.values()]
    rows += [(m["name"], "no", "-", m.get("file"), m.get("line"), "WARN")
             for m in coverage.get("missingCommands") or [] if isinstance(m, dict) and isinstance(m.get("name"), str)]
    for name, doc, by, file, line, status in sorted(rows):
        where = f"{file}:{line}" if file and isinstance(line, int) else (file or "-")
        lines.append(f"| `{name}` | {doc} | {by} | {where} | {status} |")
    unbound = _string_list(coverage, "unbound", "--coverage")
    lines += ["", "### Coverage Summary", "",
              f"- **Commands Found:** {denominator}",
              f"- **Documented:** {documented} ({_pct(coverage.get('exportCoverage'))})",
              f"- **Missing Documentation:** {coverage.get('missingCount')}"]
    mismatches = signatures.get("mismatches") if signatures is not None else None
    if isinstance(mismatches, list):
        named = [m for m in mismatches if isinstance(m, dict)]
        lenient = sum(1 for m in named if m.get("severity") in NON_BLOCKING_MISMATCH)
        lines.append(f"- **Signature Mismatches:** {len(named) - lenient}"
                     + (f", plus {lenient} graded Low or Info and counted as matching" if lenient else ""))
    else:
        lines.append("- **Signature Mismatches:** N/A")
    lines.append("- **Stale Documentation:** N/A: a documented command the static reader did not find may be "
                 "declared in a form it does not read")
    if unbound:
        lines.append("- **Documented Commands That Name No Declared Command:** "
                     + ", ".join(f"`{name}`" for name in unbound))
    left_out = [n for n in coverage.get("notCounted") or [] if isinstance(n, dict) and isinstance(n.get("name"), str)]
    if left_out:
        why = {"hidden": "hidden", "program": "the program itself"}
        lines.append("- **Declared, Not Counted:** " + ", ".join(
            f"`{n['name']}` ({why.get(n.get('why'), n.get('why'))})" for n in left_out))
    calls = [_borderline(item, who) for data, who in ((coverage, "inventory reader"), (signatures, "signature judge"))
             if data is not None and isinstance(data.get("undecided"), list)
             for item in data["undecided"] if isinstance(item, dict)]
    if calls:
        lines.append("- **Borderline Calls:**")
        lines += [f"  - {call}" for call in calls]
    scores = signatures or {}
    lines += ["", "### Category Scores", "", "| Category | Score |", "|----------|-------|",
              f"| Export Coverage (command surface) | {_pct(coverage.get('exportCoverage'))} |",
              f"| Signature Accuracy | {_pct(scores.get('signatureAccuracy'))} |",
              f"| Type Coverage | {_pct(scores.get('typeCoverage'))} |"]
    return "\n".join(lines) + "\n"


def _render_main(argv):
    parser = argparse.ArgumentParser(
        prog="reconcile-coverage render",
        description="Print the Coverage Analysis section's Markdown from the run files (coverage-check.md §5).",
    )
    parser.add_argument("--coverage", required=True, metavar="PATH", help="this script's result (coverage.json)")
    parser.add_argument("--surface", metavar="PATH", help="load-coverage-inputs.py surface output (surface.json)")
    parser.add_argument("--signatures", metavar="PATH", help="score-signatures.py score output (signatures.json)")
    parser.add_argument("--coverage-inputs", metavar="PATH",
                        help="load-coverage-inputs.py metadata output (coverage-inputs.json): a stack's basis, "
                             "and a reference app's scope type and pattern-surface count for its Denominator line")
    args = parser.parse_args(argv)
    try:
        text = render(_read_json_file(args.coverage, "--coverage"),
                      _read_json_file(args.surface, "--surface") if args.surface else None,
                      _read_json_file(args.signatures, "--signatures") if args.signatures else None,
                      _read_json_file(args.coverage_inputs, "--coverage-inputs") if args.coverage_inputs else None)
    except (InputFileError, RenderError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    sys.stdout.write(text)
    return 0


# --- Run-folder inputs --------------------------------------------------------


class InputFileError(Exception):
    """A file flag names a file that cannot be read or does not hold what it should."""


def _read_json_file(path, flag):
    try:
        return json.loads(Path(path).read_bytes().decode("utf-8-sig"))
    except (OSError, UnicodeDecodeError) as exc:
        raise InputFileError(f"cannot read {flag} {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise InputFileError(f"{flag} {path} is not JSON: {exc.msg}") from exc


def apply_file_inputs(inp, args):
    """Fill the input object from the file flags; each flag wins over the JSON field."""
    if args.denominator_source is not None:
        inp["denominatorSource"] = args.denominator_source
    if args.denominator_value is not None:
        inp["denominatorValue"] = args.denominator_value
    if args.skill_dir is not None:
        inp["skillPackagePath"] = args.skill_dir
    if args.inventory is not None:
        data = _read_json_file(args.inventory, "--inventory")
        if isinstance(data, dict) and isinstance(data.get("inventory"), dict):
            data = data["inventory"]  # validate-inventory.py's whole result
        if not isinstance(data, dict) or not isinstance(data.get("exports"), list):
            raise InputFileError(f"--inventory {args.inventory} holds no `exports` list")
        inp["exports"] = data["exports"]
        if data.get("undecided") is not None:
            inp["undecided"] = data["undecided"]
    if args.surface is not None:
        data = _read_json_file(args.surface, "--surface")
        sets = data.get("sets") if isinstance(data, dict) else None
        names = sets.get(args.surface_set) if isinstance(sets, dict) else None
        if not isinstance(names, list):
            raise InputFileError(f"--surface {args.surface} has no name set `{args.surface_set}`")
        inp["barrelSet"] = names
        if data.get("leftOut"):
            inp["leftOut"] = data["leftOut"]
        # The scalar branch counts the set only when the surface trusts it (`denominator.setCounted`, for the set
        # it picked). Both branches find a stale name against the whole public surface (`allSet`), not the set
        # they count: the `all` set and every name on an `exports` record, since a nested Python entry's names
        # leave `all` but keep their records (score-signatures.py's `signature_universe` rule). A scoped-out
        # name has no record, so it stays stale.
        inp["surfaceSet"] = args.surface_set
        if isinstance(sets.get("all"), list):
            records = data.get("exports") if isinstance(data.get("exports"), list) else []
            on_records = [r.get("name") for r in records if isinstance(r, dict)]
            inp["allSet"] = sorted({n for n in sets["all"] + on_records if isinstance(n, str) and n})
        extraction = data.get("extraction")
        if isinstance(extraction, dict) and isinstance(extraction.get("otherNames"), dict):
            inp.update({key: extraction.get(key) for key in ("otherNames", "members", "classMembers")})
            inp["commonjs"] = {**extraction, "stars": data.get("unresolvedStars")}
            brief = (data.get("inputs") or {}).get("brief")
            inp["runFolders"] = [os.path.dirname(path) or "." for path in (args.inventory, brief) if path]
        guards = data.get("guards")
        deflation = guards.get("deflation") if isinstance(guards, dict) else None
        inp["sourceRead"] = isinstance(deflation, dict) and deflation.get("applicable") is True
        picked = data.get("denominator") if isinstance(data.get("denominator"), dict) else {}
        inp["setCounted"] = picked.get("setCounted") is True and picked.get("surfaceSet") == args.surface_set
    if args.coverage_inputs is not None:
        data = _read_json_file(args.coverage_inputs, "--coverage-inputs")
        if not isinstance(data, dict):
            raise InputFileError(f"--coverage-inputs {args.coverage_inputs} is not a JSON object")
        if inp.get("denominatorSource") == "scalar":
            if args.denominator_value is None:
                if data.get("effectiveDenominator") is None:
                    raise InputFileError(f"--coverage-inputs {args.coverage_inputs} has no "
                                         "`effectiveDenominator`: metadata.json has no stats.effective_denominator")
                inp["denominatorValue"] = data["effectiveDenominator"]
        else:
            stack = data.get("stack")
            if not isinstance(stack, dict):
                raise InputFileError(f"--coverage-inputs {args.coverage_inputs} has no `stack` object")
            inp["compositionNames"] = stack.get("compositionNames")
            inp["compositionBasis"] = stack.get("basis")
            inp["moduleNames"] = data.get("moduleNames")
            if args.denominator_value is None:
                inp["denominatorValue"] = stack.get("denominator")
    if args.commands is not None:
        data = _read_json_file(args.commands, "--commands")
        if not isinstance(data, dict) or not isinstance(data.get("commands"), list):
            raise InputFileError(f"--commands {args.commands} is not read-command-surface.py read's result "
                                 "(no `commands` list)")
        inp["commands"] = data["commands"]
        inp["commandFrameworks"] = data.get("frameworks") if isinstance(data.get("frameworks"), dict) else {}
        inp["commandNotCounted"] = data.get("notCounted") if isinstance(data.get("notCounted"), list) else []
    if args.verified is not None:
        data = _read_json_file(args.verified, "--verified")
        if not isinstance(data, dict):
            raise InputFileError(f"--verified {args.verified} is not a verify-declared-numerator.py result")
        if data.get("inflated") is True:
            inp["verifiedNumerator"], inp["verifiedNames"] = data.get("verified"), data.get("present")
    return inp


# --- CLI --------------------------------------------------------------------


def _build_parser():
    parser = argparse.ArgumentParser(
        prog="reconcile-coverage",
        description=(
            "Deterministic Documented-vs-Source coverage reconciliation "
            "(coverage-check.md §2c). Consumes the §1 documented inventory and "
            "the §2 source surface (or a resolved scalar/stack denominator + the "
            "skill package path, or the inventory alone for a docs-only skill) and "
            "emits {documented, missing, stale, exportCoverage} so the coverage "
            "numerator is reproducible."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Example (barrel branch):\n"
            "  uv run reconcile-coverage.py --denominator-source barrel "
            "--inventory run/inventory.json --surface run/surface.json --output run/coverage.json\n"
            "Render the Coverage Analysis section (see `render --help`):\n"
            "  uv run reconcile-coverage.py render --coverage run/coverage.json "
            "[--surface run/surface.json] [--signatures run/signatures.json]"
        ),
    )
    src = parser.add_mutually_exclusive_group()
    src.add_argument(
        "json_input",
        nargs="?",
        help="JSON object as a positional argument (single-quote it on the shell).",
    )
    src.add_argument(
        "--json-input",
        dest="json_input_flag",
        help="JSON object passed via flag (overrides positional).",
    )
    src.add_argument(
        "--stdin",
        action="store_true",
        help="Read the JSON object from stdin.",
    )
    files = parser.add_argument_group("inputs read from files (each wins over the same JSON field)")
    files.add_argument("--denominator-source", choices=VALID_SOURCES, help="the §2c branch")
    files.add_argument("--denominator-value", type=int, metavar="N",
                       help="the resolved scalar denominator")
    files.add_argument("--skill-dir", metavar="DIR", help="the skill package: SKILL.md and references/")
    files.add_argument("--inventory", metavar="PATH", help="the validated inventory file")
    files.add_argument("--surface", metavar="PATH", help="load-coverage-inputs.py surface output")
    files.add_argument("--surface-set", default="all", metavar="NAME",
                       help="the name set of --surface the barrel or scalar branch counts (default: all)")
    files.add_argument("--coverage-inputs", metavar="PATH",
                       help="load-coverage-inputs.py metadata output (scalar and stack branches)")
    files.add_argument("--commands", metavar="PATH",
                       help="read-command-surface.py read output: the command branch's declared commands")
    files.add_argument("--verified", metavar="PATH",
                       help="verify-declared-numerator.py output (scalar branch)")
    parser.add_argument("--output", metavar="PATH", help="write the result to this file and print only its summary")
    return parser


FILE_FLAGS = ("denominator_source", "denominator_value", "skill_dir", "inventory", "surface",
              "coverage_inputs", "verified", "commands")


def _resolve_input(args):
    if args.stdin:
        return sys.stdin.read()
    if args.json_input_flag is not None:
        return args.json_input_flag
    if args.json_input is not None:
        return args.json_input
    return ""


def _write_output(path, result):
    target = Path(path)
    if result.get("code") == "INVALID_INPUT":
        target.unlink(missing_ok=True)
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes((json.dumps(result, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))


def _summary(result, output):
    """What main prints when --output holds the result: each field as the file gives it, a list as its length, and
    the file's path as `output`. coverage-check reads every name list from the file (#1063)."""
    return {**{key: len(value) if isinstance(value, list) else value for key, value in result.items()},
            "output": output}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ["render"]:
        return _render_main(argv[1:])
    parser = _build_parser()
    args = parser.parse_args(argv)
    raw = _resolve_input(args)
    from_files = any(getattr(args, flag) is not None for flag in FILE_FLAGS)
    if not raw.strip() and not from_files:
        parser.print_usage(file=sys.stderr)
        print(
            "error: no input provided (positional arg, --json-input, --stdin or the file flags)",
            file=sys.stderr,
        )
        return 1

    data = {}
    if raw.strip():
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            print(json.dumps(make_error(f"Invalid JSON: {exc.msg}"), indent=2))
            return 1

    if isinstance(data, dict):
        try:
            data = apply_file_inputs(data, args)
        except InputFileError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1

    result = reconcile(data)
    refused = isinstance(result, dict) and result.get("code") == "INVALID_INPUT"
    if args.output:
        _write_output(args.output, result)
    print(json.dumps(result if refused or not args.output else _summary(result, args.output), indent=2))
    return 2 if refused else 0


def _force_utf8(*streams) -> None:
    """Reconfigure stdout and stderr to UTF-8, keeping each stream's error handler.

    A Windows console pipes them as cp1252, which cannot print every character
    of the --help text, so --help would stop with UnicodeEncodeError.
    """
    for stream in streams:
        if hasattr(stream, "reconfigure"):
            errors = getattr(stream, "errors", None)
            if errors is None:
                stream.reconfigure(encoding="utf-8")
            else:
                stream.reconfigure(encoding="utf-8", errors=errors)


if __name__ == "__main__":
    _force_utf8(sys.stdout, sys.stderr)
    raise SystemExit(main())
