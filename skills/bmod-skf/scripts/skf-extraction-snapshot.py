# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""SKF Extraction Snapshot: audit-skill's current export inventory, built by script.

audit-skill's step 2 (re-index.md) re-extracts the files the provenance map
covers and writes `extraction-snapshot.json`, which step 3 diffs against the
map. The recipe runner (skf-extract-public-api.py --mode full) does the
extraction; this helper gives it the files to read and turns its JSON, with
the exports the step read by eye, into the snapshot, so no step opens the
runner's JSON, copies hundreds of exports by hand or decides by eye whether
every file was read.

CLI:

  uv run skf-extraction-snapshot.py scan-list <provenance-map> -o <files.json>
  uv run skf-extraction-snapshot.py build --source-root <dir> --tier <tier> \\
      --date <timestamp> [--source-path <recorded root>] [--project-root <dir>] \\
      [--provenance-map <map>] [--extraction <runner.json>] \\
      [--details <by-eye.json>]... [--scope-type <type>] \\
      -o <extraction-snapshot.json>
  uv run skf-extraction-snapshot.py relocation-candidates \\
      --diff <structural-diff.json> --source-root <dir> \\
      --scan-list <scan-files.json> [--ccc] -o <candidates.json>
  uv run skf-extraction-snapshot.py relocate <extraction-snapshot.json> \\
      --diff <structural-diff.json> --extraction <runner.json> \\
      [--source-root <dir>] [--provenance-map <map>]

scan-list

  Writes the bounded scan list, the files the provenance map covers (the
  union of `entries[].source_file` and `file_entries[].source_file`, sorted,
  with forward slashes: skf-load-provenance.py's `bounded_scan_files`), as a
  JSON list of paths, the form the runner's --files-from reads. Prints
  {"status": "ok", "output": <file>, "files": N}.

build

  The files in scope are the bounded scan list with --provenance-map (every
  audit passes it), else every file the runner or the details name. Each
  gets one status, in this order of precedence:

    missing        not a file under --source-root
    hash-tracked   only `file_entries[]` names it (a script, an asset or a
                   promoted doc): step 3 compares its content hash, so
                   nothing reads it for exports
    read-by-eye    the details name it in `files` (the step read it)
    parse-failed   the runner listed it in `file_issues` (a syntax error,
                   not UTF-8, unreadable, or a language no recipe reads):
                   read it by eye
    unread         no runner result, a runner that could not run
                   (`no-ast-grep`), or an incomplete run that names it as
                   unread (`errors[].unread`) or found no export in it
    extracted      the runner read it

  `complete` is true when no file is `parse-failed` or `unread`: step 2
  reads those by eye, adds them to the details and builds again. A file
  carries `fallback: true` when the runner ran and left it `parse-failed`
  or `unread`: read by eye after an ast-grep failure.

  Exports: the runner's exports of the files in scope (each T1, with the
  declaration on one line as `signature`), then each export of the details
  (`name` or `export_name`, `file` or `source_file`, `line` or
  `source_line`, `type` or `export_type`, `signature`; T1-low and
  `source-read` unless it says otherwise). A details export with the name
  and file of a runner export fills only the fields that one lacks; any
  other is added. An export of a file outside the files in scope, or of a
  `hash-tracked` one (the map records no export there, so it would read
  as added), is left out, with a warning. With --provenance-map, each export of a file the
  map gives a library (`source_library_by_file`) carries it as
  `source_library`, which step 3's `--group-by source_library` diff reads.

  Public surface (--scope-type public-api, in any case). Each export of a
  language family whose entry points are a barrel is marked `public`, true
  or false, by skf-extraction-inventory.py's public-surface rule
  (`public_surface` over the runner's JSON, with the scope type this flag
  gives, and `public(name, file, language)`, the language of the runner's
  export of that name and file, else the file's extension): the rule
  create-skill keeps a public-api skill's provenance map to, and
  update-skill's change manifest too. Every export stays in the snapshot,
  so a map entry off the surface is never reported removed; step 3's diff
  lists an export marked false that pairs with no map entry under
  `not_public[]`, not `added[]`. With no surface the rule can read (no
  runner JSON, as at Quick tier, a runner that could not run, an
  incomplete run, one with errors, or an entry point item the runner could
  not trace that hides which names a module passes on, such as a star
  import; one that names one name blocks nothing) nothing is marked, and
  `public_surface.problem` says why. Any
  other scope type, and no flag, mark nothing and give `public_surface`
  null; only --scope-type public-api loads skf-extraction-inventory.py,
  from beside this script.

  A default no earlier release read. The runner marks `listed_default` the
  public name it gives the default export a .js file names in an export
  list (`export { f as default }`). Each export the snapshot holds only
  through it carries `listed_default: true`: its own record, one read by
  eye for a gap it gave and, with --scope-type public-api, one that is
  public through it alone (f's own, say), which keeps the `public: false`
  an earlier release gave it. That the map lacks such an export says
  nothing of the source, so step 3's diff lists it under `not_recorded[]`,
  not `added[]`; one the map holds is compared as any other. While the map
  holds no `default`, it makes no row of `outside_scope` either.

  Bookkeeping variants (with --provenance-map). An older map can hold one
  export twice, the second time under a variant of its name that no source
  declares: `X_def`, `X_exact` or `a11y_X` (the verifier's `fold_base`).
  `variants` lists each such entry with the `base` it stands for, and step
  3's diff compares it as that base instead of reporting it removed. An
  entry is one only on proof: its file, Python or TS/JS, is read and holds
  no export of its name, the snapshot holds the base at that file, and the
  same file at the map's `source_commit`, read with `git cat-file` from
  --source-root or --source-path, names the base and never the entry's own
  name. So a real `flow_def` that the source dropped or renamed to `flow`
  is no variant. A source not read from a clone SKF keeps of the
  remote repository the map names (a local folder, whose map may hold
  uncommitted edits) proves nothing, nor does a file whose text does not
  hold every name it gives: a star import or export, a CommonJS module
  exported whole, or a name made at run time (`globals()`, `setattr`,
  `exports[name]`). One warning then names the entries that may be
  variants, and at any commit but the map's own they stay removed. A dotted
  name is never one of these. At any other commit than the map's own
  `variants` also lists an entry of a Python file that is named with its
  module's path (`ops.text.Splitter` in ops/text.py), with the plain name
  as its base, when the snapshot holds that name there and the file at the
  map's commit declares it at its margin. The word before the plain name
  has to be the file's own module: no package that passes the name on, and
  no class or value of the file.

  Same declarations (with --provenance-map). A `const` or `component` map
  entry the runner reads as a `function` may be the same declaration read
  by eye, or one that changed. `same_declarations` lists the ones step 3's
  diff may take as one kind: the file at the map's `source_commit`, read as
  above, declares the name once at its top level, and so does the file
  today, with the signature the runner gives, spacing aside, which reaches
  the function's body (a return type or a type annotation cut short proves
  nothing). That signature holds what the declaration's line holds of the
  body, so a change there keeps the entry off the list too. A body that
  opens with no brace has to be the same to its end: the whole statement as
  it is written, up to the comments before the next one. TS/JS only. At any
  other commit than the map's own `same_declarations` also lists an entry
  of any kind, in Python or TS/JS, when the statements at the top level of
  its file that hold the name are the same at both commits, each one whole
  and all in the same order, less comments, docstrings and spacing. An
  import or a list of exports counts as one statement for each name. The
  same has to hold of another file of this source that a statement takes
  the name from, or a star may, of each name a `try` takes by a relative
  import, and of `b` in `a = b`, a bare name alone: nothing looks behind
  another value. Never listed is a name from a package, a member of what
  an import gives (`a = b.c`), a default export, or a name defined inside
  a function, made at run time, or passed on in a circle or through more
  than about 200 files (400, of both commits together).

  Declarations (with --provenance-map). For a function the map holds with
  `params`, in Python, TypeScript, JavaScript, Rust or Go, `declared_then`
  and `declared_now` give what its file declares at the map's
  `source_commit` and in the source read, as the recipe runner's rules read
  it: step 3's diff compares the two and grades what they prove. Git reads
  the older files, all at once and with nothing fetched, from --source-root
  or --source-path, a local folder's too: the diff proves nothing unless the
  map says what the older declaration says. They list only the functions
  that differ between the two, or from the map's entry or the export's
  signature, and each one the map has in another file than the source, which
  may have moved. An entry of `declared_then` that git could not read has
  `unread` (`commit-not-read`) in place of its parts. A function that is not
  declared on exactly one line (at the margin, or else anywhere), or whose
  declaration is on a line too long to keep, shares its line with the body
  (Python), holds a block comment (elsewhere) or is a JS/TS constant that
  states its type, has `forms`: what each line that declares it says, and
  its parts only when one line does and the rules read it.
  `doubt` marks a Python or Rust one whose declaration may not say what a
  caller passes or gets: `decorated` (a decorator, or a Rust attribute that
  is not inert, may give a parameter or take others, and so may a later line
  outside any function or class that binds its name again), `not-parsed`
  (Python's parser reads no function there, so it may be decorated) or
  `generator` (an `async def` nobody awaits). Both keys are absent when a
  helper that reads a declaration cannot load.

  Entries with no source file (with --provenance-map, when another entry
  names one). No file is read for such an entry, so nothing the snapshot
  holds says what became of its export. `unsourced` lists the ones the
  source proves it did not drop, each with `held_at_commit`: false when no
  file of the repository at the map's `source_commit` holds the name as a
  word (nor the base of a bookkeeping variant), so the entry never named
  anything there; true when some do and each is the same today. Step 3's
  diff then names the entry as the map's to fix instead of reporting it
  removed. Both are read with git from --source-root or --source-path, as
  above, with nothing fetched. A name a file that changed held, one that is
  not a single word (`App.run`) and a commit git cannot read whole prove
  nothing: at any commit but the map's own, the entry stays removed. So does
  one whose name the source may have given without holding it, which
  `unseen_names` lists with the first `file` and `line` at that commit that
  may do so: in any Python or TS/JS file a star import or export of a
  package that is not the repository's own, and in a file the map names, an
  `__init__.py` or an `index.*` a line that makes names at run time or
  passes on a CommonJS module whole. A
  Python package is the repository's own when a folder that is not itself a
  package holds it, and that folder stands above the importing file or is
  the first such one above a file the map names; one that has the name of a
  standard library module never is. The file that holds the import never
  counts as that package, and for `from X import *`, though not for
  `from X.sub import *`, neither does the folder whose own `__init__.py`
  holds it. Each line is read by itself, so
  `module.exports = require('x')` split over several is not seen.

  The map's own commit (with --provenance-map). When --source-root is the
  map's `source_commit` with no change of its own, the source gained and
  lost nothing since the skill was built. `files_at_map_commit` then lists
  the files in scope that commit holds, and each export of theirs the map
  does not record carries `exported_at_commit: true`: step 3's diff lists
  it under `not_recorded[]`, not `added[]`, and reports nothing of those
  files as removed, changed or moved. A file git does not hold as it is, a
  link, a generated file or one git was told not to look at, is not listed.
  An entry of `extraction_gaps` or `unchecked` in such a file carries
  `at_map_commit: true`, since step 3 does not report it removed either,
  and so does a row of `outside_scope`, whose names are then not new.
  At any other commit none of these is written. That a file declared a name
  at the map's commit does not say the name was public then: another file
  can make it so later.
  The map's source has to be the clone SKF keeps of its repository, or the
  web address of that repository, as Quick tier records it. An address
  names no folder: the skill was read from that commit, so a tree at the
  same whole commit id holds what it was built from. A local folder is left
  out at its own commit too: the skill can have been built from files that
  were never committed, and no commit id says so.

  Warnings of the runner. Its `warnings` join the snapshot's, the public
  entry points outside the files in scope as one line: the bounded scan
  list decides what an audit reads, so there is no scope to widen.

  Details file: {"files": [paths read by eye], "exports": [export objects]}
  (either key may be absent). Give --details once per file: one per worker.

  Output (-o), the snapshot step 3 reads:

    {
      "extraction_date": "<--date; a YYYYMMDD-HHMMSS run stamp, which is
                          UTC, as YYYY-MM-DDTHH:MM:SSZ>",
      "confidence_tier": "<--tier>",
      "source_root": "<--source-path, else --source-root, in the form
                      skf-source-root.py records: relative to
                      --project-root inside it, else ~/... under the home
                      folder, else as given>",
      "files_at_map_commit"?: [the files in scope, and those relocate adds,
                               the map's `source_commit` holds; only when
                               --source-root is that commit with no change
                               of its own],
      "bounded_scan": true | false,
      "bounded_scan_source": "provenance-map" | "source-tree-fallback",
      "runner_status": "ok" | "incomplete" | "no-ast-grep" | null,
      "runner_errors": [the runner's errors[]],
      "files_scanned": N,
      "complete": bool,
      "files": [{"file", "status", "issue": <the runner's issue> | null,
                 "fallback": bool, "exports": N}, ...],
      "files_by_status": {"extracted": N, "read-by-eye": N,
                          "hash-tracked": N, "missing": N,
                          "parse-failed": N, "unread": N},
      "ast_fallback_files": ["<file>", ...],
      "extraction_gaps": [{"name", "file", "line", "entry",
                           "export_type"?, "at_map_commit"?}, ...],
      "unchecked": [{"name", "file", "export_type",
                     "at_map_commit"?}, ...],
      "variants": [{"name", "base", "file"}, ...],
      "same_declarations": [{"name", "file"}, ...],
      "declared_then"?, "declared_now"?: [{"name", "file", "params",
                "return_type", "async", "doubt"?}, ...],
      "unsourced": [{"name", "held_at_commit": bool}, ...],
      "unseen_names": [{"name", "file", "line"}, ...],
      "found_in_several": [{"name", "files": [...]}, ...],   # relocate's
      "truncated": bool,               # a recipe hit the runner's head cap
      "cap_hits": ["<recipe id>", ...],
      "outside_scope": [{"path": "<file>", "names": [...],
                         "entries": [...], "at_map_commit"?}, ...],
      "counts": {"exports": N, "by_type": {"<type>": N, ...},
                 "t1": N, "t1_low": N},
      "exports": [{"name", "type", "signature", "file", "line",
                   "confidence", "extraction_method", "ast_node_type",
                   "declared"?, "source_library"?, "public"?,
                   "exported_at_commit"?, "listed_default"?}, ...],
      "public_surface": {"problem": "<why no surface was read>" | null,
                         "marked_not_public": N} | null,
      "relocations": [{"name", "file", "line"}, ...],   # relocate's
      "warnings": ["..."]
    }

  `declared` stands on an export whose `signature` the runner cut, since its
  line is too long: the `params` and `return_type` it read from the whole
  line, both null when it read none. Nothing can read them out of a cut text.

  `ast_fallback_files` names the files read after an ast-grep failure (the
  `fallback` ones) when the runner ran; when it did not, it is
  ["all files (ast-grep unavailable)"], and [] at the Quick tier.
  `extraction_gaps` lists the names a package entry point exports that no
  recipe found (the runner's `entry_point_diff.extraction_gaps`), less the
  ones an export of the snapshot now holds, then, with --provenance-map,
  the baseline gaps: each entry of the map the snapshot lacks whose file
  still declares it (the runner leaves out a Python or Rust underscore
  name such as `__version__`, a module, and a class member such as
  `App.update`), which would otherwise read as removed. A baseline gap
  gives the line that declares the name and `entry` null. Every gap the
  map has an entry for gives that one's `export_type`. A baseline gap
  whose `export_type` is `module` or `package` (in any case), found at
  line 1 of the file that is that module or package (the verifier's
  `_module_name` gives its name for the file: `pipelines` for
  `pkg/pipelines/__init__.py`, `utils` for `src/utils/index.ts`), is no
  gap: it joins the exports, with its name, its `export_type` as `type`,
  its file, the line the map records for it (a module has no line of its
  own; line 1 when the map gives none, or one past the file's end) and its
  file's `source_library`, the signature
  `module` and the file's path without its extension or a final
  `__init__` (Python) or `index` (TS/JS), dotted for Python (`module
  pkg.pipelines`) and with forward slashes for TS/JS (`module
  src/utils`), T1-low, `source-read` and `ast_node_type` null; the
  counts and its file's `exports` count it, and --scope-type public-api
  marks it as it marks the rest. A gap of those types found anywhere
  else (a declaration on another line, or in another module's file)
  stays a gap. It is checked only
  for an entry whose file is `extracted` or `read-by-eye`, and that the
  snapshot holds neither under its name nor under its `reexported_as`
  target at that file, nor, for a module-level name the map writes with a
  prefix (`ops.text.Splitter`), under its plain name there. The selection
  and the declaration are skf-verify-provenance-completeness.py's
  (`baseline_gaps`, by `declared_line`, and for a dotted name by the class
  that declares the member), loaded from beside this script, the rule
  update-skill's Category B applies through skf-build-change-manifest.py
  baseline-gaps: a line at column 0 of a Python or TS/JS file that the
  definition-line rules match with imports left out (an alias that
  renames counts; a plain or star import and a re-export never do),
  and for a `module` or `package` entry the module or package so named
  (at its line 1). An entry no rule can check (its file neither Python
  nor TS/JS, a file the lookup does not read, such as a test file or one
  with a symlink on its path, a dotted `module` or `package` name its
  file's path does not end in, or a class member its file neither
  declares nor proves gone, as when its class has a base from another
  file) is listed in `unchecked`, with no
  line, and named in one warning, as `name (file)`. Each name and file is
  listed once, and each file is read once. Read them by eye, and record an
  `unchecked` entry only when it is still declared.
  `outside_scope` groups the runner's `entry_point_diff.outside_scope` by
  the file that defines each name: public API a package entry point exports
  from a file the skill does not cover, which the drift report lists under
  Out-of-Scope New Public API for update-skill's scope reconciliation.

  Prints {"status": "ok", "output", "runner_status", "complete",
  "to_read": [{"file", "status", "issue"}, ...] (the `parse-failed` and
  `unread` files), "extraction_gaps", "unchecked", "ast_fallback_files",
  "files_by_status", "counts", "public_surface", "warnings"} on stdout:
  what step 2 acts on, so it never opens the runner's JSON.

relocation-candidates

  Step 3's relocation search: the files under --source-root that may hold
  a name of the diff's `removed[]` or `no_source_file[]` (each `name`
  string, once, sorted).
  Without --ccc, one `git -C <source-root> grep --no-full-name -z -l -w
  -F -f -` with the names on stdin lists the files of the work tree that
  hold one as a word (git's exit 1 is no match). With --ccc, one `ccc
  search --json --limit 5 <name>` per name, run in --source-root, and each
  result's `file_path` rebased from ccc's index root onto --source-root
  (a path outside it is dropped): the nearest folder at or above
  --source-root whose `.cocoindex_code/settings.yml` is a file, as ccc
  itself finds it.
  The paths, relative to --source-root with forward slashes, once each
  and sorted, less the files --scan-list names (step 2 extracted those),
  are written to -o as a JSON list, the runner's --files-from. With no
  such name it writes [] and searches nothing. Prints {"status": "ok",
  "output", "names": N, "candidates": N, "searched_with": "git grep" |
  "ccc"}. Errors: an input it cannot read, no `git` or `ccc` to run (an
  error that starts `cannot run git` or `cannot run ccc`), a search that
  fails (a git exit other than 0 or 1, a ccc result whose `success` is
  not true, no `.cocoindex_code/settings.yml` at or above --source-root)
  or an output it cannot write; nothing is written then.

relocate

  Step 3's relocation check: --extraction is the runner's JSON over the
  files that hold a name the diff reports removed, or names no file for,
  outside the bounded scan list. Each export the runner found there under a
  name of the diff's `removed[]` or `no_source_file[]`, in a file outside
  the snapshot's files in scope, joins the snapshot's exports (T1, with the
  entry's `source_library` when it has one) and `relocations`; the counts
  are recounted and the snapshot is written back in place. A name whose
  entries all name no source file (in a map where others do) is added only
  when the snapshot and the runner hold it in one file between them: with
  more, nothing says which the entry is, so `found_in_several` lists the
  name and the files, and no export joins. When the snapshot was read at
  the map's own commit, a file that commit holds (asked of --source-root,
  with the commit of --provenance-map) joins `files_at_map_commit`, and its
  export is marked as build marks one. With --source-root, `declared_now`
  gains the declaration of each that joins and `declared_then` holds. Prints {"status": "ok",
  "output", "added": N, "names": [...], "in_several_places": N}; with both
  counts 0 nothing changes.

Exit codes: 0 the file was written (or relocate found nothing to add); 2
an input that cannot be read or parsed, a helper beside this script that
cannot be loaded (one that only `variants`, `same_declarations`,
`declared_then` or `declared_now` needs proves nothing instead), a relocation search that cannot run or fails, or an
output that cannot be written ({"status": "error", "error"} on stdout),
or a usage error (argparse, on stderr).
"""

from __future__ import annotations

import argparse
import ast
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import warnings
from bisect import bisect_left, bisect_right
from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import Callable

# Shipped scripts are consumer files, not a place for interpreter caches.
sys.dont_write_bytecode = True

STATUSES = ("extracted", "read-by-eye", "hash-tracked", "missing", "parse-failed", "unread")
TO_READ = ("parse-failed", "unread")
RUNNER_READ = frozenset({"ok", "incomplete"})
LISTED_RECIPE = "skf-listed-default"  # the runner's `ast_recipe` of a default a .js file names in an export list
# The files whose provenance entries a baseline gap checks: the ones read.
BASELINE_GAP_STATUSES = ("extracted", "read-by-eye")
AST_GREP_UNAVAILABLE = "all files (ast-grep unavailable)"
# The scope type whose exports are marked by the public-surface rule.
PUBLIC_API = "public-api"
# A baseline gap of these export types joins the exports, read from its path.
MODULE_TYPES = ("module", "package")
PYTHON_SUFFIXES = (".py",)
TSJS_SUFFIXES = (".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs")
# The file that marks a ccc index root, and how many results one name takes.
CCC_INDEX = ".cocoindex_code"
CCC_SETTINGS = "settings.yml"
CCC_LIMIT = 5
# Seconds one relocation search may take.
SEARCH_TIMEOUT = 600
# Seconds git may take to print one file of the map's commit.
BLOB_TIMEOUT = 60
# The runner's warning for a public entry point the files in scope leave out, and how many of them one line names.
ENTRY_OUTSIDE_RE = re.compile(r"public entry point (?P<file>.+?) \(subpath .*\) is outside the files in scope")
ENTRIES_NAMED = 3
COMMIT_RE = re.compile(r"[0-9a-fA-F]{7,64}")
WHOLE_COMMIT = (40, 64)  # the digits of a whole id: SHA-1, SHA-256
# A star import or export, a CommonJS module passed on whole, or a name made at
# run time: the file gives names its text does not hold.
UNSEEN_NAMES_RE = re.compile(
    r"(?:^|[;}])[ \t]*(?:from\s+\S+\s+import\s*\*|export\s*(?:type\s*)?\*)"
    r"|^(?=.*\bexports\b).*\brequire\s*\("
    r"|(?<![.\w$])(?:(?:builtins|__builtins__|window|globalThis)\s*\.\s*)*(?:globals|locals|vars|exec|eval)\s*\(|\bsetattr\s*\(|__getattr__|__dict__|\bsys\.modules\b"
    r"|\bexports\s*\[|\bObject\s*\.\s*(?:assign|definePropert(?:y|ies))\s*\(\s*(?:module\s*\.\s*)?exports\b", re.M)
# The package whose names a star import or export passes on (no relative path and no path alias), and the lines git
# finds for it and for the names above.
PACKAGE_STAR_RE = re.compile(
    r"(?:^|[;}])[ \t]*(?:from[ \t]+(?P<python>\w+)(?P<below>(?:\.\w+)*)[ \t]+import[ \t]*\*"
    r"|export\s*(?:type\s*)?\*\s*from\s*['\"](?![./~#]|@/)(?P<js>(?:@[^/'\"]+/)?[^/'\"]+))")
UNSEEN_LINES = (r"import[[:space:]]*\*|export[[:space:]]*(type[[:space:]]*)?\*"
                r"|globals|locals|vars|exec|eval|setattr|__getattr__|__dict__|modules|exports")
# The file a package's own exports pass through.
PACKAGE_FILE_RE = re.compile(r"(?:^|/)(?:__init__\.py|index\.[cm]?[jt]sx?)$")
# A name git can look for as a word, which a dotted or a path-like one is not.
PLAIN_NAME_RE = re.compile(r"[\w$]+")
# The start of a TS/JS statement no expression goes on with, and the end of a line one goes on from.
NEXT_STATEMENT_RE = re.compile(r"(?:export|import|const|let|var|function|class|interface|type|enum|namespace|module"
                               r"|declare|abstract|async\s+function)\s+[\w$*{'\"]")
GOES_ON_RE = re.compile(r"(?:=>|[=?:,&|+\-%<!~^.(\[{]|\b(?:new|await|typeof|void))$")
STRING_RE = re.compile(r"'(?:\\.|[^'\\])*'" r'|"(?:\\.|[^"\\])*"|`(?:\\.|[^`\\])*`')
# The kinds a map entry read by eye may give what the runner calls a function.
DECLARED_KINDS = ("const", "component")
JS_LANGUAGES = ("typescript", "tsx", "javascript")
# A TS/JS statement, less its comments and its spacing, that takes names in or passes them on: its verb, `type` mark,
# default name, star or list, and module; one name of it; a statement that gives a name a second name; one of the first
# kind that stands behind another; and one that loads a module.
JS_PASSES_RE = re.compile(r"(import|export)( type(?! ?from))? ?(?:([\w$]+)(?:,|(?= from ?['\"])))?"
                          r"(\*(?:as [\w$]+)?|\{[^{}]*\})?(?: ?from ?(['\"])(.+?)\5)?")
JS_ITEM_RE = re.compile(r"(type )?([\w$]+|\*)(?: ?as ([\w$]+))?")
JS_SECOND_RE = re.compile(r"(?:export )?(?:const|let|var) ([\w$]+)(?::.+)?=(?!(?:true|false|null|undefined)\b|\d)"
                          r"([\w$]+)((?:\.[\w$]+)*);?")
JS_HIDDEN_RE = re.compile(r"(?:^|[;}]|\*/) ?(?:import|export)\b[^=(;'\"]*from ?['\"]")
JS_LOADS_RE = re.compile(r"\b(?:import|require) ?\(")
WORD_RE = re.compile(r"[\w$]+")
MOST_FILES = 400  # that one name is followed through, both sides together
# A row whose comments cannot be told from its code for sure: a template literal, or a `//` or `/*` that may stand in
# a string, a regular expression or the text of an element.
JS_UNSURE_RE = re.compile(r"`|[^\s(,;{]/[/*]|(?:^|[(,=:\[!&|?{};>]|\breturn)\s*/(?![/*]).*/[/*]|//.*(?:</|/>)")
# The run's timestamp, which audit-skill stamps in UTC.
RUN_STAMP_RE = re.compile(r"(\d{4})(\d{2})(\d{2})-(\d{2})(\d{2})(\d{2})")
EXIT_ERROR = 2


class SnapshotError(Exception):
    """An input or output the helper cannot use (exit 2)."""


_SIBLINGS: dict[str, object] = {}


def _sibling(filename: str, *needs: str):
    """A script installed beside this one, loaded once. Any failure to load
    it, or a script without each name `needs` lists, is a SnapshotError
    (exit 2)."""
    if filename not in _SIBLINGS:
        path = Path(__file__).resolve().parent / filename
        try:
            spec = importlib.util.spec_from_file_location(filename[:-3].replace("-", "_"), path)
            if spec is None or spec.loader is None:
                raise ImportError(f"no loader for {path}")
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
        except Exception as exc:  # whatever the script raises, the build reports it
            raise SnapshotError(f"cannot load {filename} beside {Path(__file__).name}: {exc}") from exc
        missing = [need for need in needs if getattr(module, need, None) is None]
        if missing:
            raise SnapshotError(f"cannot load {filename} beside {Path(__file__).name}: "
                                f"it has no {', '.join(missing)}")
        _SIBLINGS[filename] = module
    return _SIBLINGS[filename]


def _provenance():
    """skf-load-provenance.py, for the scan list and the libraries (the
    verifier's `baseline_gaps` reads the re-export map itself)."""
    return _sibling("skf-load-provenance.py", "bounded_scan_files", "source_library_by_file")


def _verifier():
    """skf-verify-provenance-completeness.py, for its baseline gaps
    (`baseline_gaps`, by its declaration rule `declared_line`), the module
    a file is (`_module_name`) and the files a module can be, the names an
    entry may give for it, the base of a variant name (`fold_base`) and the
    lines of a TS/JS file outside every bracket (`_js_line_depths`)."""
    return _sibling("skf-verify-provenance-completeness.py", "baseline_gaps", "declared_line", "_module_name",
                    "fold_base", "_js_line_depths", "_js_code_lines", "_py_module", "unprefixed", "module_entry",
                    "_python_module_paths", "_tsjs_module_paths")


def _runner_rules():
    """skf-extract-public-api.py, for the rules it writes and reads a
    declaration's signature by."""
    return _sibling("skf-extract-public-api.py", "_joined_declaration", "_file_language", "_read_text",
                    "_split_top", "_blank", "_close", "_RUST_CHAR_RE", "CUT_MARK_RE", "cut_line", "signature_parts",
                    "signature_async")


def _source_root():
    """skf-source-root.py, for the form of the recorded source root and the folder it names."""
    return _sibling("skf-source-root.py", "record", "resolve", "is_url")


def _public_api(scope_type: str | None) -> bool:
    return isinstance(scope_type, str) and scope_type.strip().lower() == PUBLIC_API


def _public_surface(runner: dict, scope_type: str):
    """(surface, problem) by skf-extraction-inventory.py's `public_surface` over the runner's JSON with the scope
    type --scope-type gives (an empty one when no runner ran, so the rule names its own problem)."""
    scope = runner.get("scope") if isinstance(runner.get("scope"), dict) else {}
    extraction = {**runner, "scope": {**scope, "type": scope_type}}
    return _sibling("skf-extraction-inventory.py", "public_surface").public_surface(extraction)


def _mark_public(exports: list[dict], runner: dict, scope_type: str | None) -> dict | None:
    """Mark each export `public` by the public-surface rule for a public-api scope type; the snapshot's
    `public_surface` (None for any other scope type)."""
    if not _public_api(scope_type):
        return None
    surface, problem = _public_surface(runner, scope_type)
    if surface is not None:
        languages = {(e.get("export_name"), _posix(str(e.get("source_file") or ""))): e.get("language")
                     for e in runner.get("exports") or [] if isinstance(e, dict)}
        for record in exports:
            mark = surface.public(record["name"], record["file"], languages.get((record["name"], record["file"])))
            if mark is not None:
                record["public"] = mark
    return {"problem": problem}


def _mark_listed_default(exports: list[dict], runner: dict, scope_type: str | None) -> None:
    """Mark `listed_default` each export the snapshot holds only through the default a .js file names in an export list
    (the runner's `listed_default` row), which no earlier release read: its own record, one read by eye for a gap it
    gave and, for a public-api scope type, each export that is public through it alone, whose `public` is then the
    false it was."""
    diff = _entry_point_diff(runner)
    rows = {key: [row for row in diff.get(key) or [] if isinstance(row, dict)]
            for key in ("public", "other_definitions", "extraction_gaps")}
    if not any(row.get("listed_default") for row in rows["public"]):
        return
    marked = {(e.get("export_name"), _posix(str(e.get("source_file") or ""))) for e in runner.get("exports") or []
              if isinstance(e, dict) and e.get("ast_recipe") == LISTED_RECIPE}
    marked |= {(row.get("name"), _posix(str(row.get("file") or ""))) for row in rows["extraction_gaps"]
               if row.get("listed_default")}
    before = {key: [row for row in found if not row.get("listed_default")] for key, found in rows.items()}
    surface = None
    # with no other name at an entry point, every export was public before
    if _public_api(scope_type) and any(row.get("language") == "javascript" for row in before["public"]):
        surface, _ = _public_surface({**runner, "entry_point_diff": {**diff, **before}}, scope_type)
    for record in exports:
        if (record["name"], record["file"]) in marked:
            record["listed_default"] = True
        elif surface is not None and record.get("public") and surface.public(record["name"], record["file"]) is False:
            record.update(public=False, listed_default=True)


def _posix(path: str) -> str:
    """A path as the scan list writes it: forward slashes, no leading `./`."""
    rel = path.strip().replace("\\", "/")
    while rel.startswith("./"):
        rel = rel[2:]
    return rel


def _read_json(path: Path, what: str) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise SnapshotError(f"cannot read {what} {path}: {exc.strerror or exc}") from exc
    except (UnicodeDecodeError, ValueError) as exc:
        raise SnapshotError(f"{what} {path} is not JSON: {exc}") from exc


def _read_object(path: Path, what: str) -> dict:
    data = _read_json(path, what)
    if not isinstance(data, dict):
        raise SnapshotError(f"{what} {path} must be a JSON object")
    return data


def _write(path: Path, data: object) -> None:
    try:
        path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    except OSError as exc:
        raise SnapshotError(f"cannot write {path}: {exc.strerror or exc}") from exc


def _first(entry: dict, *keys: str) -> object:
    for key in keys:
        if entry.get(key) is not None:
            return entry[key]
    return None


# --------------------------------------------------------------------------
# Building the snapshot
# --------------------------------------------------------------------------


def _runner_export(export: dict) -> dict:
    return {
        "name": export.get("export_name"),
        "type": export.get("export_type"),
        "signature": _first(export, "signature", "signature_line"),
        "file": _posix(str(export.get("source_file") or "")),
        "line": export.get("source_line"),
        "confidence": export.get("confidence") or "T1",
        "extraction_method": export.get("extraction_method") or "ast-grep",
        "ast_node_type": export.get("ast_node_type"),
        **({"declared": {part: export.get(part) for part in ("params", "return_type")}}
           if export.get("signature_cut") else {}),
    }


def _details_export(export: dict) -> dict | None:
    name, file = _first(export, "name", "export_name"), _first(export, "file", "source_file")
    if not isinstance(name, str) or not name.strip() or not isinstance(file, str) or not file.strip():
        return None
    return {
        "name": name.strip(),
        "type": _first(export, "type", "export_type"),
        "signature": export.get("signature"),
        "file": _posix(file),
        "line": _first(export, "line", "source_line"),
        "confidence": export.get("confidence") or "T1-low",
        "extraction_method": export.get("extraction_method") or "source-read",
        "ast_node_type": export.get("ast_node_type"),
    }


def _details(path: Path) -> tuple[list[str], list[dict]]:
    data = _read_object(path, "details file")
    files, exports = data.get("files", []), data.get("exports", [])
    if not isinstance(files, list) or not all(isinstance(f, str) for f in files):
        raise SnapshotError(f"details file {path}: `files` must be a list of paths")
    if not isinstance(exports, list) or not all(isinstance(e, dict) for e in exports):
        raise SnapshotError(f"details file {path}: `exports` must be a list of objects")
    return [_posix(f) for f in files], exports


def _entry_point_diff(runner: dict) -> dict:
    diff = runner.get("entry_point_diff")
    return diff if isinstance(diff, dict) else {}


def _outside_scope(runner: dict, provenance: dict | None, held: set[str]) -> list[dict]:
    """The runner's names in files out of scope, by file. A `listed_default` one is no new API while the map holds no
    `default`, since no earlier release read it; when the map does, the row says where that default is now."""
    grouped: dict[str, dict] = {}
    entries = (provenance or {}).get("entries")
    known = isinstance(entries, list) and any(isinstance(e, dict) and e.get("export_name") == "default" for e in entries)
    for item in _entry_point_diff(runner).get("outside_scope") or []:
        if not isinstance(item, dict) or not isinstance(item.get("file"), str) or not item.get("name") \
                or (item.get("listed_default") and not known):
            continue
        group = grouped.setdefault(_posix(item["file"]), {"names": [], "entries": []})
        if item["name"] not in group["names"]:
            group["names"].append(item["name"])
        entry = item.get("entry")
        if isinstance(entry, str) and entry not in group["entries"]:
            group["entries"].append(entry)
    return [{"path": path, "names": sorted(g["names"]), "entries": sorted(g["entries"]),
             **({"at_map_commit": True} if path in held else {})} for path, g in sorted(grouped.items())]


def _extraction_gaps(runner: dict, exports: list[dict]) -> list[dict]:
    """The runner's extraction gaps no export of the snapshot holds yet, one
    per name and file."""
    held = {(e["name"], e["file"]) for e in exports}
    names = {e["name"] for e in exports}
    gaps: dict[tuple, dict] = {}
    for item in _entry_point_diff(runner).get("extraction_gaps") or []:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str) or not item["name"]:
            continue
        file = _posix(item["file"]) if isinstance(item.get("file"), str) else None
        if (item["name"], file) in held or (file is None and item["name"] in names):
            continue
        gaps.setdefault((item["name"], file),
                        {"name": item["name"], "file": file, "line": item.get("line"), "entry": item.get("entry")})
    return list(gaps.values())


def _baseline_gaps(provenance: dict, source_root: Path, statuses: dict[str, str], exports: list[dict],
                   listed: set[tuple]) -> tuple[list[dict], list[str]]:
    """The provenance entries the snapshot lacks whose cited file still
    declares them, and the entries no rule can check, by the verifier's
    `baseline_gaps` (the selection and the declaration rule both live
    there, beside `declared_line`, for update-skill's `baseline-gaps` too):
    the entries of the files `extracted` or `read-by-eye`, against the
    snapshot's exports, less the gaps `listed` already holds."""
    files = {file for file, status in statuses.items() if status in BASELINE_GAP_STATUSES}
    held = {(e["name"], e["file"]) for e in exports}
    return _verifier().baseline_gaps(provenance, source_root, held, files, listed)


def _module_type(gap: dict) -> bool:
    """True for a `module` or `package` baseline gap found at line 1 of the
    file that is that module or package (the verifier's `_module_name`):
    the record the build writes for it. Any other gap of those types was
    found at a declaration and stays a gap."""
    kind, file = gap.get("export_type"), gap.get("file")
    return (isinstance(kind, str) and kind.strip().lower() in MODULE_TYPES and gap.get("line") == 1
            and isinstance(file, str)
            and _verifier()._module_name(tuple(file.split("/"))) == _verifier().module_entry(gap["name"], file))


def _module_signature(file: str) -> str:
    """`module` and the file's path without its extension or a final
    `__init__` (Python) or `index` (TS/JS), dotted for Python."""
    parts = file.split("/")
    stem, dot, suffix = parts[-1].rpartition(".")
    suffix = f".{suffix.lower()}" if dot else ""
    parts[-1] = stem if dot else parts[-1]
    python = suffix in PYTHON_SUFFIXES
    package = "__init__" if python else "index" if suffix in TSJS_SUFFIXES else None
    if package is not None and parts[-1] == package and len(parts) > 1:
        parts.pop()
    return "module " + (".".join(parts) if python else "/".join(parts))


def _module_lines(provenance: dict, source_root: Path, modules: list[dict]) -> dict[tuple[str, str], int]:
    """(name, file) -> the line the map records for each of `modules`, less
    one past its file's end. A module is its whole file, so whatever line
    the map cites for it is as good as line 1."""
    wanted = {(gap["name"], gap["file"]) for gap in modules}
    lines: dict[tuple[str, str], int] = {}
    for name, file, entry in _map_entries(provenance) if modules else ():
        key, line = (name, file), entry.get("source_line")
        if key not in wanted or key in lines or not isinstance(line, int) or isinstance(line, bool) or line < 1:
            continue
        try:
            length = len((source_root / file).read_bytes().splitlines())
        except OSError:
            continue
        if line <= length:
            lines[key] = line
    return lines


def _module_export(gap: dict, line: int) -> dict:
    """The snapshot export for a `module` or `package` baseline gap."""
    return {
        "name": gap["name"],
        "type": gap["export_type"],
        "signature": _module_signature(gap["file"]),
        "file": gap["file"],
        "line": line,
        "confidence": "T1-low",
        "extraction_method": "source-read",
        "ast_node_type": None,
    }


def _commit(provenance: dict) -> str | None:
    """The one commit the map records, None for none and for a stack's."""
    commit = provenance.get("source_commit")
    return commit.strip() if isinstance(commit, str) and COMMIT_RE.fullmatch(commit.strip()) else None


def _repository(provenance: dict, address: object) -> list[str] | None:
    """The host, owner and name of the remote repository `address` names, without their case. None for any other value,
    for a map of a local folder, and when the helper that reads a remote cannot load."""
    try:
        parsed = _sibling("skf-source-tree.py", "parse_remote").parse_remote(address) \
            if isinstance(address, str) else None
    except SnapshotError:
        return None
    if parsed is None or str(provenance.get("source_ref") or "").strip().lower() == "local":
        return None
    return [part.casefold() for part in (parsed[0], *parsed[1], parsed[2])]


def _cloned(provenance: dict, recorded_root: Path) -> bool:
    """True when the map's source was read from a clone SKF keeps of the
    remote repository it names (`repos/<host>/<owner>/<repo>`): a local
    folder's map may hold uncommitted edits that no commit shows. False
    too when the helper that reads a remote cannot load."""
    named = _repository(provenance, provenance.get("source_repo"))
    if named is None:
        return False
    tail = ["repos", *named]
    return [part.casefold() for part in Path(os.path.normpath(recorded_root)).parts][-len(tail):] == tail


def _read_at_its_address(provenance: dict, address: str | None) -> bool:
    """True when the map's source is the web address of the repository it names: a skill read from there, never from a
    folder that may hold edits, so the tree an audit opens at its commit is what it was built from."""
    if address is None or not _source_root().is_url(address):
        return False
    named = _repository(provenance, address)
    return named is not None and named == _repository(provenance, provenance.get("source_repo"))


class _Pinned:
    """The files of the map's source at the commit the map records, each
    read once by git from the first of `roots` (the last is the one the map
    records) whose repository holds it. Nothing is fetched: a clone without
    the commit's blobs proves nothing, and neither does a local folder."""

    def __init__(self, provenance: dict, roots: list[Path], address: str | None = None) -> None:
        commit = _commit(provenance)
        self.commit = commit if commit is not None and _cloned(provenance, roots[-1]) else None
        # The commit files_read compares with. No folder ties the tree read to an address: only a whole id counts there.
        self.own = self.commit or (commit if commit is not None and len(commit) in WHOLE_COMMIT
                                   and _read_at_its_address(provenance, address) else None)
        self.roots = roots
        self.recorded_commit = commit
        self.texts: dict[str, str | None] = {}

    def text(self, file: str) -> str | None:
        """`file` (relative to a root) at that commit, None when it cannot be read there."""
        if self.commit is not None and file not in self.texts:
            self.texts[file] = next((text for root in self.roots if (text := self._blob(root, file)) is not None), None)
        return self.texts.get(file)

    def recorded(self, files: list[str]) -> dict[str, str]:
        """{file: text} of each of `files` git reads at the commit the map records, all in one process: of a local
        folder's too, which `text` never reads, since no commit shows an edit the map may hold. A caller checks that
        the map says what the text says. A commit named as a branch is (`deadbeef`) gives none."""
        found: dict[str, str] = {}
        for root in self.roots if self.recorded_commit is not None else []:
            asked = [file for file in files if file not in found and "\n" not in file]
            if not asked:
                break
            named = [f"{self.recorded_commit}^{{commit}}", *(f"{self.recorded_commit}:./{file}" for file in asked)]
            code, out, _ = self._run(root, "cat-file", "--batch", given="".join(f"{name}\n" for name in named))
            if code != 0:
                continue
            at, blobs = 0, []
            for _ in named:  # `<id> <type> <size>`, the object and a line end, or `<name> missing`
                end = out.find(b"\n", at)
                head = out[at:end].split(b" ")
                at, blob = end + 1, None
                if len(head) == 3 and head[2].isdigit():  # a folder's too, which the next answer comes after
                    at, blob = at + int(head[2]) + 1, (head, out[at:at + int(head[2])])
                blobs.append(blob)
            if blobs[0] is not None and blobs[0][0][0].startswith(self.recorded_commit.lower().encode()):
                found.update((file, blob[1].decode("utf-8", "replace")) for file, blob in zip(asked, blobs[1:])
                             if blob is not None and blob[0][1] == b"blob")
        if self.commit is not None:
            self.texts.update(found)
        return found

    def files_read(self) -> set[str]:
        """The files the source read (the first root) has as that commit holds them."""
        return self.files_at(self.roots[0], self.own) if self.own is not None else set()

    @staticmethod
    def files_at(root: Path, commit: str) -> set[str]:
        """The files `root` has as `commit` holds them: none unless it is that commit with no change of its own. `git
        status`, since `git diff` rewrites the index of a clone other runs read too. It is silent on a file marked
        assume-unchanged or skip-worktree, which `ls-files -v` lists by another letter, and on what a link points to:
        `-s` gives a file's mode, 100644 or 100755, and 120000 for a link."""
        git, quiet = _Pinned._git, ("-c", "core.fsmonitor=")
        if (not git(root, "rev-parse", "--verify", "HEAD")[1].lower().startswith(commit.lower())
                or git(root, *quiet, "status", "--porcelain", "--untracked-files=no")[:2] != (0, "")):
            return set()
        listed = git(root, *quiet, "ls-files", "-v", "-s", "-z")[1]
        return {row.partition("\t")[2] for row in listed.split("\0") if row.startswith("H 100")}

    def holders(self, words: set[str]) -> list[str] | None:
        """The files of the whole repository that hold one of `words` as a
        word at that commit, None when git cannot read them all: it then
        says so and exits as for no match."""
        return self._grep("\0", "-l", "-w", "-F", *(arg for word in sorted(words) for arg in ("-e", word)))

    def unseen_in(self, mapped: set[str]) -> tuple[str, int] | None:
        """The (file, line) of the first line at that commit that may give
        names no file need hold: a star import or export of a package the
        repository does not hold, or a line of the `mapped` files or of a
        package's own index that makes or passes on names otherwise. None
        when there is none, ("", 0) when git cannot read them all."""
        rows = self._grep("\n", "-n", "-E", UNSEEN_LINES, paths=[f"*{s}" for s in PYTHON_SUFFIXES + TSJS_SUFFIXES])
        manifests = self._grep("\n", "-h", "-E", '"name"[[:space:]]*:', paths=["*package.json"])
        if rows is None or manifests is None:
            return "", 0
        packages = set(re.findall(r'"name"\s*:\s*"([^"]+)"', "\n".join(manifests)))
        own = lru_cache(lambda: self._own_packages(mapped))  # only a Python star import needs the list of files
        for file, at, line in (row.split("\0", 2) for row in rows if row.count("\0") > 1):
            star = PACKAGE_STAR_RE.search(line)
            if star and (star["js"] not in packages if star["js"] else not own()(file, star["python"], star["below"])):
                return file, int(at)
            if any(not made[0].endswith("*") for made in UNSEEN_NAMES_RE.finditer(line)) and (
                    PACKAGE_FILE_RE.search(file) or any(f"/{file}".endswith(f"/{own}") for own in mapped)):
                return file, int(at)
        return None

    def _own_packages(self, mapped: set[str]) -> Callable[[str, str, str], bool]:
        """Whether the package `name` a Python `file` star imports (or the module `below` it) is the repository's
        own at that commit: a `.py` file, or a folder with one below it, in a folder that is not itself a package and
        stands above `file` or is the first such one above a `mapped` file. A name of the standard library never is.
        `file` itself is none, and for `from X import *`, though not for `from X.sub import *`, neither is the folder
        whose `__init__.py` it is: a package does not take its names from itself."""
        files: set[Path] = set()
        for root in self.roots:
            code, out, _ = self._git(root, "ls-tree", "-r", "-z", "--name-only", "--full-tree", self.commit)
            if code == 0:
                files = {Path(file) for file in out.split("\0") if file.endswith(".py")}
                start = self._git(root, "rev-parse", "--show-prefix")[1].strip()
                mapped = {start + file for file in mapped}
                break
        folders = {folder for file in files for folder in file.parents}
        tops = {file: [folder for folder in file.parents if folder / "__init__.py" not in files] for file in files}
        sources = {tops[file][0] for file in map(Path, mapped) if tops.get(file)}

        def own(file: str, name: str, below: str) -> bool:
            here = Path(file)
            itself = here.parent if here.name == "__init__.py" and not below else None
            return name not in sys.stdlib_module_names and any(
                top / f"{name}.py" in files and top / f"{name}.py" != here or top / name in folders and top / name != itself
                for top in sources.union(tops.get(here, [])))
        return own

    def _grep(self, end: str, *args: str, paths: list[str] | None = None) -> list[str] | None:
        """The rows, each with its `end`, git finds at that commit in `paths` of the whole repository."""
        for root in self.roots if self.commit is not None else []:
            code, out, said = self._git(root, "grep", "--full-name", "--no-color", "--no-column", "-z", *args,
                                        self.commit, "--", *(f":/{path}" for path in paths or [""]))
            if code in (0, 1) and not said:
                return [row.removeprefix(f"{self.commit}:") for row in out.split(end) if row]
        return None

    def unchanged(self, files: list[str]) -> bool:
        """True when each of `files`, as `holders` gives them, is today what
        it was at that commit. By its blob: the tree an audit reads may be a
        fetch of a newer commit alone, which holds nothing older."""
        for root in self.roots:
            code, out, _ = self._git(root, "ls-tree", "-r", "-z", "--full-tree", self.commit, "--", *files)
            if code == 0:
                rows = (row.split("\t", 1) for row in out.split("\0") if row)
                then = {path: entry.split()[2] for entry, path in rows}
                code, now, _ = self._git(self.roots[0], "hash-object", "--", *then)
                return code == 0 and len(then) == len(files) and now.split() == list(then.values())
        return False

    def _blob(self, root: Path, file: str) -> str | None:
        code, out, _ = self._git(root, "cat-file", "blob", f"{self.commit}:./{file}")
        return out if code == 0 else None

    @staticmethod
    def _git(root: Path, *args: str) -> tuple[int | None, str, str]:
        """(git's exit code, None when it did not run; its output; what it said on stderr)."""
        code, out, said = _Pinned._run(root, *args)
        return code, out.decode("utf-8", "replace"), said.decode("utf-8", "replace").strip()

    @staticmethod
    def _run(root: Path, *args: str, given: str = "") -> tuple[int | None, bytes, bytes]:
        """_git's answer in bytes, `given` on git's stdin."""
        try:
            result = subprocess.run(["git", "-C", str(root), *args], input=given.encode("utf-8", "replace"),
                                    capture_output=True, check=False, timeout=BLOB_TIMEOUT, env={
                                        **os.environ, "GIT_NO_LAZY_FETCH": "1", "GIT_TERMINAL_PROMPT": "0",
                                        "GIT_OPTIONAL_LOCKS": "0"})
        except (OSError, subprocess.TimeoutExpired):
            return None, b"", b""
        return result.returncode, result.stdout, result.stderr


def _names(text: str, name: str) -> bool:
    """True when `text` holds `name` as a whole identifier."""
    return re.search(rf"(?<![\w$]){re.escape(name)}(?![\w$])", text) is not None


def _map_entries(provenance: dict):
    """(name, file, entry) of each map entry that names an export and its file."""
    entries = provenance.get("entries")
    for entry in entries if isinstance(entries, list) else []:
        if isinstance(entry, dict) and isinstance(entry.get("export_name"), str) \
                and isinstance(entry.get("source_file"), str):
            yield entry["export_name"].strip(), _posix(entry["source_file"]), entry


def _variants(provenance: dict, pinned: _Pinned, statuses: dict[str, str],
              exports: list[dict]) -> tuple[list[dict], list[dict]]:
    """(variants, unproven): the map entries that stand for an export of the
    snapshot under a bookkeeping variant of its name, each {name, base,
    file}, and those that may, when the file at the map's commit does not
    settle it (see the module docstring)."""
    held = {(e["name"], e["file"]) for e in exports}
    variants: dict[tuple[str, str], dict] = {}
    unproven: dict[tuple[str, str], dict] = {}
    for name, file, _ in _map_entries(provenance):
        base = None if "." in name else _verifier().fold_base(name)
        if base is None or (name, file) in held or (base, file) not in held \
                or statuses.get(file) not in BASELINE_GAP_STATUSES \
                or Path(file).suffix.lower() not in PYTHON_SUFFIXES + TSJS_SUFFIXES:
            continue
        text, item = pinned.text(file), {"name": name, "base": base, "file": file}
        if text is None or (not _names(text, name) and UNSEEN_NAMES_RE.search(text)):
            unproven.setdefault((name, file), item)
        elif _names(text, base) and not _names(text, name):
            variants.setdefault((name, file), item)
    return list(variants.values()), list(unproven.values())


def _unsourced(provenance: dict, pinned: _Pinned) -> tuple[list[dict], list[dict]]:
    """(proven, unseen): {name, held_at_commit} of each map entry that names
    no source file and that the source proves it did not drop: no file at
    the map's commit holds its name, or the base a bookkeeping variant
    stands for, or each one that does is the same today. When a line there
    may give names that no file need hold, that proves nothing, and each is
    a {name, file, line} of `unseen` instead."""
    proven: dict[str, bool] = {}
    entries = provenance.get("entries")
    for entry in entries if isinstance(entries, list) else []:
        name = entry.get("export_name") if isinstance(entry, dict) else None
        if not isinstance(name, str) or str(_first(entry, "file", "source_file") or "").strip() \
                or not PLAIN_NAME_RE.fullmatch(name.strip()):
            continue
        name = name.strip()
        files = None if name in proven else pinned.holders({name, _verifier().fold_base(name) or name})
        if files is not None and (not files or pinned.unchanged(files)):
            proven[name] = bool(files)
    seen = pinned.unseen_in({file for _, file, _ in _map_entries(provenance)}) if proven else None
    return ([{"name": name, "held_at_commit": held} for name, held in proven.items()] if seen is None else [],
            [{"name": name, "file": seen[0], "line": seen[1]} for name in proven] if seen and seen[0] else [])


def _less_comments(rows: list[str], top: list[int], first: int, end: int) -> str:
    """The statement in rows[first:end], as written, less the blank rows and the comments after its last row of
    code. Only a row of `top` opens a comment: any other may stand in a template literal."""
    while end > first + 1:
        row, opened = rows[end - 1].strip(), top[bisect_left(top, end) - 1]
        if not row or (opened == end - 1 and row.startswith("//") and not re.search(r"</|/>", row)):  # no JSX text
            end -= 1
        elif rows[opened].lstrip().startswith("/*") and row.endswith("*/") \
                and "\n".join(rows[opened:end]).count("*/") == 1:
            end = opened
        else:
            break
    return "\n".join(rows[first:end]).rstrip()


def _goes_on(statement: str) -> bool:
    """True when the last row of a TS/JS statement leaves it open, so that the next row belongs to it."""
    # A comment may end the last row, and ` //` may stand in a string: read both with the strings emptied and without.
    row = statement.rsplit("\n", 1)[-1]
    return any(GOES_ON_RE.search(re.sub(r"\s+//.*", "", text)) for text in (STRING_RE.sub("''", row), row))


@lru_cache(maxsize=4)
def _top_rows(text: str) -> tuple[list[str], list[int]]:
    """(the lines of a TS/JS text, the index of each one that starts outside
    every bracket, string and comment; none when the text cannot be read so).
    Kept for the few texts read last: one file can hold many entries."""
    rows = text.replace("\r\n", "\n").split("\n")
    depths = _verifier()._js_line_depths(rows)
    return rows, [at for at, (_, depth) in enumerate(zip(rows, depths or [])) if depth == 0]


def _said(signature: object) -> object:
    """A signature less its spacing; of one the runner cut, the hash it gives of all of it."""
    mark = _runner_rules().CUT_MARK_RE.search(signature) if isinstance(signature, str) else None
    return mark[1] if mark else _sibling("skf-severity-classify.py", "_squash")._squash(signature)


def _declaration(text: str | None, name: str, language: str) -> tuple[str, str] | None:
    """(the signature, less its spacing, of the one declaration of `name` at
    the top level of a TS/JS text, written as the runner writes one; the
    whole statement, as it is written, when it is an arrow whose body opens
    with no brace, up to the comments before the next statement or the
    text's end). None when the text declares the name more than once there
    (overloads, a type or a namespace beside the value) or not at all, when
    the signature stops before the function's body, so that more of the
    declaration follows it, and when the statement's end is not found."""
    runner, squash = _runner_rules(), _sibling("skf-severity-classify.py", "_squash")._squash
    rows, top = _top_rows(text or "")
    opens = re.compile(r"(?:(?:export|default|declare|async|abstract)\s+)*(?:function\s*\*\s*|(?:function|const|let|var"
                       rf"|class|interface|type|enum|namespace|module)\s+){re.escape(name)}(?![\w$])")
    found = [at for at in top if opens.match(rows[at])]
    if len(found) != 1:
        return None
    signature, wide = runner._joined_declaration(rows, found[0], language)
    params, returned = runner.signature_parts(signature, language, name)
    if params is None or any(comment.count("(") != comment.count(")")  # which may close the list too early
                             for comment in re.findall(r"/\*.*?\*/", signature, re.S)):
        return None
    squashed = _said(runner.cut_line(signature, opens.match(rows[found[0]]).end() - len(name), wide))
    returned = squash(returned or "")
    function = re.match(r"(?:\w+\s+)*function\b", signature) is not None
    value = signature[opens.match(signature).end() if function else len(runner._split_top(signature, "=")[0]) + 1:]
    rest = re.sub(r"\A\s*(?:async\b\s*)?", "", value)
    if rest.startswith("<"):
        rest = rest[runner._close(rest, 0) + 1:].lstrip()
    if (function or rest.startswith("(")) and not squash(rest[runner._close(rest, 0) + 1:]).startswith(
            (f":{returned}" if returned else "") + ("{" if function else "=>")):
        return None  # a `)` in a comment or a regular expression closed the list, or the type goes on
    if function:
        return squashed, ""
    body = runner._split_top(value, "=>")[1:2]
    if not body or returned.endswith(")"):  # a type that ends in `)` may be a function type cut at its own `=>`
        return None
    if body[0].lstrip().startswith("{"):
        return squashed, ""
    end = next((at for at in top if at > found[0] and NEXT_STATEMENT_RE.match(rows[at])), len(rows))
    statement = _less_comments(rows, top, found[0], end)
    return None if _goes_on(statement) else (squashed, statement)


class _Unproven(Exception):
    """The source cannot show that a name stayed the same."""


class _Alike:
    """Whether the source says the same of a name at the map's commit (side 0) and today (side 1). Nothing here judges
    which statement gives the name: each one at the top level of its file that holds it counts, whole and in order. A
    name from another file needs the same there, and so does each file whose names a star passes on."""

    def __init__(self, pinned: _Pinned, source_root: Path) -> None:
        self.pinned, self.root, self.left = pinned, source_root, 0
        self.files, self.modules, self.said, self.numbers = {}, {}, {}, {}

    def text(self, side: int, file: str) -> str | None:
        """`file` on that side, None when it is not there or is not UTF-8."""
        if side:
            return _runner_rules()._read_text(self.root, file)
        then = self.pinned.text(file)
        return None if then is None or "\ufffd" in then else then.removeprefix("\ufeff").replace("\r\n", "\n")

    def declaration(self, name: str, file: str) -> bool:
        """True when `file` says something of `name`, and the same on both sides."""
        self.left = MOST_FILES
        try:
            then = self.says(0, file, name)
            return then is not None and then == self.says(1, file, name)
        except (_Unproven, RecursionError):
            return False

    def says(self, side: int, file: str, name: str) -> int | None:
        """A number for all that `file` says of `name`, equal for the same on either side; None when it says nothing."""
        key = side, file, name
        if key not in self.said:
            self.said[key], self.left = _Unproven, self.left - 1  # as it stays when this raises, so in a circle too
            if self.left < 0 or name == "default":
                raise _Unproven
            statements, holds = self.statements(side, file)
            mine, said, given = holds.get(name, []), [], name in holds
            listed = any(statements[at][0] in ("export", "export type") for at in mine)  # which wins over any star
            for text, _, takes in (statements[at] for at in sorted({*mine, *(() if listed else holds.get("*", ()))})):
                said += [text] if text else []
                for local, source, module in takes:
                    if local not in (name, "*", None) or (source, module) == (name, None):
                        continue
                    if local == name and source in ("default", "*"):
                        raise _Unproven
                    behind = self.behind(side, file, module) if module else file
                    there = self.says(side, behind, name if local == "*" else source)
                    if there is not None:
                        said, given = [*said, (source, behind, there)], given or local is not None
                    elif local == name:
                        raise _Unproven
            self.said[key] = self.numbers.setdefault(tuple(said), len(self.numbers)) if given else None
        if self.said[key] is _Unproven:
            raise _Unproven
        return self.said[key]

    def statements(self, side: int, file: str) -> tuple[list[tuple], dict[str, list[int]]]:
        """(each statement at the top level of the file, which of them hold each word). A statement is its text, less
        comments, docstrings and spacing; its words, "*" for one that counts for every name; and the (local name, its
        name there, module) of each name it takes from elsewhere. An import or a list of exports is one per name."""
        if (side, file) not in self.files:
            self.files[side, file] = made, holds = [], {}
            text, suffix = self.text(side, file) or "", Path(file).suffix.lower()
            if all(unseen[0].endswith("*") for unseen in UNSEEN_NAMES_RE.finditer(text)):
                made += (_python_statements(text, Path(file).parent.name if Path(file).stem == "__init__" else None)
                         if suffix in PYTHON_SUFFIXES
                         else _js_statements(text) if suffix in TSJS_SUFFIXES else [])
            for at, (_, words, _) in enumerate(made):
                for word in words:
                    holds.setdefault(word, []).append(at)
        if not self.files[side, file][0]:
            raise _Unproven
        return self.files[side, file]

    def behind(self, side: int, file: str, module: str) -> str:
        """The file a relative `module` names from `file` on that side: not a package's, and not one of two that are
        there (`x.ts` and `x/index.ts`). The files of all modules `file` names are looked up at once."""
        if (side, file) not in self.modules:
            tried = {each: _module_files(file, each) for _, _, takes in self.statements(side, file)[0]
                     for *_, each in takes if each and each.startswith(".")}
            paths = [path for each in tried.values() for path in each]
            there = {path for path in paths if os.path.isfile(self.root / path)} if side else self.pinned.recorded(paths)
            self.modules[side, file] = {each: [path for path in tried[each] if path in there] for each in tried}
        found = self.modules[side, file].get(module, ())
        if len(found) != 1:
            raise _Unproven
        return found[0]


def _module_files(file: str, module: str) -> list[str]:
    """Each file a relative `module` can name from `file`; none when it has more dots than `file` has folders."""
    folder, below = file.split("/")[:-1], module.lstrip(".")
    if Path(file).suffix.lower() in PYTHON_SUFFIXES:
        up = len(module) - len(below) - 1
        here = [*folder[:len(folder) - up], *filter(None, below.split("."))]
        paths = _verifier()._python_module_paths(tuple(here), named=bool(below)) if up <= len(folder) else []
    else:
        here = os.path.normpath("/".join([*folder, module])).replace("\\", "/").split("/")
        paths = _verifier()._tsjs_module_paths(tuple(part for part in here if part != "."))
    return ["/".join(path) for path in paths]


def _python_statements(text: str, package: str | None) -> list[tuple[str, set[str], list[tuple]]]:
    tree, made, functions = _parsed(text) or ast.Module([], []), [], (ast.FunctionDef, ast.AsyncFunctionDef)
    imported = {item.asname or item.name.split(".")[0] for at in ast.walk(tree)
                if isinstance(at, (ast.Import, ast.ImportFrom)) for item in at.names}
    for node in ast.walk(tree):
        if isinstance(node, (*functions, ast.ClassDef, ast.Module)) and ast.get_docstring(node, False) is not None:
            node.body = node.body[1:] or [ast.Pass()]
    for node in tree.body:
        takes = [(item.asname or item.name.split(".")[0], "*", item.name) if isinstance(at, ast.Import) else
                 (item.asname or item.name, item.name, "." * at.level + (at.module or ""))
                 for at in ast.walk(node) if isinstance(at, (ast.Import, ast.ImportFrom)) for item in at.names]
        if not isinstance(node, (*functions, ast.ClassDef)) and any(isinstance(at, ast.Try) for at in ast.walk(node)):
            takes += [(None, *take[1:]) for take in takes if take[2].startswith(".")]  # its fallback runs without them
        if isinstance(node, functions):  # whether it still runs, and so declares what stands in it, nothing here tells
            takes += [(at.name, "*", None) for at in ast.walk(node) if at is not node
                      and isinstance(at, (*functions, ast.ClassDef))]
        if isinstance(node, (ast.Assign, ast.AnnAssign)):  # a second name of another, or of what an import gives
            first = node.value
            while isinstance(first, ast.Attribute):
                first = first.value
            if isinstance(first, ast.Name) and (first is node.value or first.id in imported):
                takes += [(at.id, first.id if first is node.value else "*", None)
                          for at in getattr(node, "targets", None) or [node.target] if isinstance(at, ast.Name)]
        own = re.compile(rf"(?:{re.escape(package or '')})?\.(\w+)")  # a module of `package`, whose name that binds too
        for below in {at[1] for take in takes if package is not None and (at := own.match(take[2] or ""))}:
            made += [each for each in [("module", {below}, [])] if each not in made]
        said = ast.unparse(node)
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            made += [("" if take[0] == "*" else "import", {take[0]}, [take]) for take in takes]
        elif said.startswith("__all__"):  # each name it lists, and the rest for every name
            made += [(re.sub(rf"{STRING_RE.pattern}|[,\s]", "", said), {"*"}, []),
                     ("listed", {*WORD_RE.findall(said)}, [])]
        else:
            made.append((said, {*WORD_RE.findall(said), *(take[0] for take in takes if take[0])}, takes))
    return made


def _js_statements(text: str) -> list[tuple[str, set[str], list[tuple]]]:
    rows, top = _top_rows(text)
    code, squash = _verifier()._js_code_lines(rows), _sibling("skf-severity-classify.py", "_squash")._squash
    starts = [at for at in top if at == top[0] or rows[at].startswith("@") or NEXT_STATEMENT_RE.match(rows[at])]
    if not all(code[at] for at in starts[1:]):  # a `/*` in a template literal, which only one of the two readers knows
        return []
    made, first = [], None
    for at, end in zip(starts, [*starts[1:], len(rows)]):
        first = at if first is None else first
        written = _less_comments(rows, top, first, end)
        if end < len(rows) and (rows[at].startswith("@") or _goes_on(written)):
            continue
        said = squash(written if any(map(JS_UNSURE_RE.search, rows[first:end])) else "\n".join(code[first:end]))
        first = None
        while (passes := JS_PASSES_RE.match(said)) and (passes[4] or passes[6]):
            verb, typed, default, listed, _, module = passes.groups()
            for item in filter(None, [f"default as {default}" * bool(default), *(listed or "").strip("{}").split(",")]):
                if (name := JS_ITEM_RE.fullmatch(item)) is None:
                    return []
                local, mark = name[3] or name[2], " type" * bool(typed or name[1])
                made.append(("" if local == "*" else verb + mark, {local},
                             [(local, name[2] + mark * (local == "*"), module)]))
            said = said[passes.end():].lstrip("; ")
        if JS_HIDDEN_RE.search(said):
            return []
        words = {*WORD_RE.findall(said)}
        made += [(said, words, [(word, "*", None) for word in words] if JS_LOADS_RE.search(said) else [])] if said else []
    imported = {word for said, words, _ in made if re.match(r"import\b", said) or JS_LOADS_RE.search(said) for word in words}
    for at, (said, words, _) in enumerate(made):  # a second name of another, or of what an import gives
        second = JS_SECOND_RE.fullmatch(re.sub(r"/\*.*?\*/|//.*", "", said))
        if second and (not second[3] or second[2] in imported):
            made[at] = said, words, [(second[1], "*" if second[3] else second[2], None)]
    return made


def _module_pairs(provenance: dict, alike: _Alike, statuses: dict[str, str], exports: list[dict]) -> list[dict]:
    """{name, base, file} of each entry of a Python file that the map names with the module's path
    (`ops.text.Splitter`), when the snapshot holds the plain name there and the file declared it at its margin at the
    map's commit. The word before the plain name is the file's own module: no package (`ops.Splitter` in ops/_text.py),
    and no class or value of the file."""
    held = {(e["name"], e["file"]) for e in exports}
    pairs: dict[tuple[str, str], dict] = {}
    read = lru_cache(lambda file: _verifier()._py_module((alike.text(0, file) or "").split("\n")))
    for name, file, entry in _map_entries(provenance):
        kind, (path, _, plain) = str(_first(entry, "type", "export_type")).strip().lower(), name.rpartition(".")
        owner = path.rpartition(".")[2]
        if not path or (name, file) in held or (plain, file) not in held or kind in MODULE_TYPES \
                or statuses.get(file) not in BASELINE_GAP_STATUSES or Path(file).suffix.lower() not in PYTHON_SUFFIXES \
                or owner != _verifier()._module_name(tuple(file.split("/"))) \
                or plain not in _verifier().unprefixed(name, file):
            continue
        classes, imported, assigned, bound = read(file) or ([], {}, {}, {None: {}})
        if plain in bound[None] and owner not in {*assigned, *(at.name for at in classes)} \
                and imported.get(owner, {owner}) == {owner}:  # `import text` binds a module, and no class
            pairs.setdefault((name, file), {"name": name, "base": plain, "file": file})
    return list(pairs.values())


def _same_declarations(provenance: dict, pinned: _Pinned, alike: _Alike, variants: list[dict],
                       exports: list[dict], runner_exports: list[dict], at_commit: bool) -> list[dict]:
    """The {name, file} of each export a map entry, or a proven second name
    of it, stands for with another type word, whose declaration is the same
    at the map's commit and today. Of a `const` or `component` the runner
    reads as a function, its signature is enough, as the runner read it, and
    only those are asked for when the source is that commit (`at_commit`).
    None when a helper that reads a declaration cannot load: it proves
    nothing then, and the build goes on."""
    try:
        runner = _runner_rules()
        _sibling("skf-severity-classify.py", "_squash")
    except SnapshotError:
        return []
    bases = {(item["name"], item["file"]): item["base"] for item in variants}
    functions = {(e["name"], e["file"]): e["signature"] for e in runner_exports if e["type"] == "function"}
    types = {(e["name"], e["file"]): e["type"] for e in exports}
    same: dict[tuple[str, str], None] = {}
    for name, file, entry in _map_entries(provenance):
        key, language = (bases.get((name, file), name), file), runner._file_language(file)
        kind = _first(entry, "type", "export_type")
        if kind is None or key in same or types.get(key) in (None, kind):
            continue
        then = _declaration(pinned.text(file), key[0], language) \
            if kind in DECLARED_KINDS and key in functions and language in JS_LANGUAGES else None
        if (then is not None and then[0] == _said(functions[key])
                and then == _declaration(alike.text(1, file), key[0], language)) \
                or not at_commit and alike.declaration(key[0], file):
            same[key] = None
    return [{"name": name, "file": file} for name, file in same]


# The line that declares a function, or binds a name that may hold one, and that name; and a JS/TS one that states the
# type of what it binds, which is what a caller sees.
_JS_DECLARES = r"\s*(?:(?:export|default|declare|async)\s+)*(?:function(?:\s*\*\s*|\s+)|(?:const|let|var)\s+)([\w$]+)"
DECLARES_RE = {"python": re.compile(r"\s*(?:async\s+)?def\s+(\w+)"),
               **dict.fromkeys(JS_LANGUAGES, re.compile(_JS_DECLARES)),
               "rust": re.compile(r"\s*(?:pub(?:\s*\([^)]*\))?\s+)?"
                                  r"(?:(?:const|async|unsafe|default|extern(?:\s+\"[^\"]*\")?)\s+)*fn\s+(\w+)"),
               "go": re.compile(r"func\s+(\w+)")}
STATED_TYPE_RE = re.compile(r"\s*(?:(?:export|default|declare)\s+)*(?:const|let|var)\s+[\w$]+\s*:")


class _Declarations:
    """What each of a source's functions declares, as the recipe runner's own rules read it from the text."""

    def __init__(self, text: str | None, language: str) -> None:
        self.language = language
        self._doubts: dict[int, str | None] | None = None
        self.rows = (text or "").removeprefix("\ufeff").split("\n")
        self.at: dict[str, list[int]] = {}
        for index, row in enumerate(self.rows):
            if declares := DECLARES_RE[language].match(row):
                self.at.setdefault(declares[1], []).append(index)

    def _line(self, name: str) -> int | None:
        """The one line that declares `name`, at the margin or else anywhere, None for none or several: nothing says
        which of several overloads, or arms of an `if`, a map entry stands for."""
        at = self.at.get(name, [])
        at = [index for index in at if not self.rows[index][:1].isspace()] or at
        return at[0] + 1 if len(at) == 1 else None

    def read(self, name: str, line: object = None) -> dict | None:
        """{params (the map's typed form), return_type, async} of the function `name`, None unless one line declares
        it, which `line`, when it is a number, is. None too for a declaration on a line too long to keep, for one
        outside Python that holds a block comment, which the runner does not take out, and for a JS/TS constant that
        states its type."""
        runner, declared_at = _runner_rules(), self._line(name)
        if declared_at is None or (isinstance(line, int) and line != declared_at):
            return None
        signature, wide = runner._joined_declaration(self.rows, declared_at - 1, self.language)
        if wide or (self.language != "python" and "/*" in signature) \
                or (self.language in JS_LANGUAGES and STATED_TYPE_RE.match(signature)):
            return None
        params, return_type = runner.signature_parts(signature, self.language, name)
        if params is None:
            return None
        return {"params": _differ()._typed_params(params, self.language), "return_type": return_type,
                "async": runner.signature_async(signature, self.language, name)}

    def said(self, name: str) -> dict:
        """{forms} of a function that is not one plain declaration (read): what each line that declares it says, of the
        ones at the margin or else of all, [] for a name no line declares. One form also has its `params` and
        `return_type` when the runner reads them."""
        runner, at, forms, parts = _runner_rules(), self.at.get(name, []), [], {}
        for index in [index for index in at if not self.rows[index][:1].isspace()] or at:
            text, wide = runner._joined_declaration(self.rows, index, self.language)
            if self.language == "python":
                text = _header(text)
            elif self.language in JS_LANGUAGES and STATED_TYPE_RE.match(text):
                text = runner._split_top(text, "=")[0].strip()
            params, return_type = runner.signature_parts(text, self.language, name)
            if params is None:
                forms.append(runner.cut_line(text, 0, wide))
                continue
            parts = {"params": _differ()._typed_params(params, self.language), "return_type": return_type,
                     "async": runner.signature_async(text, self.language, name)}
            forms.append(_differ().declared_form(name, parts, self.language))
        return {"forms": forms, **(parts if len(forms) == 1 else {})}

    def doubt(self, name: str) -> dict:
        """{doubt} for a Python or Rust function whose declaration may not tell what a caller passes or gets:
        `decorated`, by a decorator, a later line outside any function or class that binds its name again, or a Rust
        attribute that is not one of RUST_INERT; `generator`, an `async def` that holds a `yield`, which nobody awaits;
        `not-parsed` where Python's parser reads no function, in a file it cannot read or inside a string: nothing says
        whether it is decorated. {} for any other."""
        if self._doubts is None:
            read = {"python": _python_doubts, "rust": _rust_doubts}.get(self.language)
            self._doubts = read(self.rows) if read else {}
        found = self._doubts.get(self._line(name), "not-parsed" if self.language == "python" else None)
        return {"doubt": found} if found else {}


def _parsed(text: str) -> ast.Module | None:
    """Python's parse of `text`, None when it cannot read it."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # a string such as '\\d' makes the parser warn on stderr
            return ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None


def _header(text: str) -> str:
    """A Python declaration, which stands on one line, less the body that stands on it too (`def f(a): return a`)."""
    tree = _parsed(text)
    if tree is None or not tree.body or not isinstance(tree.body[0], (ast.FunctionDef, ast.AsyncFunctionDef)):
        return text
    return text.encode("utf-8")[:tree.body[0].body[0].col_offset].decode("utf-8").rstrip()


_PYTHON_SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda, ast.comprehension)


def _python_doubts(rows: list[str]) -> dict[int, str | None]:
    """{line: its doubt} of each `def` of a file, by Python's own parser, from one parse and one walk; {} for a file it
    cannot read."""
    tree = _parsed("\n".join(rows))
    if tree is None:
        return {}
    functions, yields, nodes = [], [], [(tree, True)]
    bound: dict[str, int] = {}
    while nodes:
        node, in_module = nodes.pop()  # False inside a function, a class or a comprehension: what it binds stays there
        names: list[str] = []
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            functions.append(node)
            names = [node.name]
        elif isinstance(node, (ast.Yield, ast.YieldFrom)):
            yields.append(node.lineno)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            names = [node.id]
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [(alias.asname or alias.name).split(".")[0] for alias in node.names]
        elif isinstance(node, ast.ClassDef):
            names = [node.name]
        for name in names if in_module else []:
            bound[name] = max(bound.get(name, 0), node.lineno)
        in_module = in_module and not isinstance(node, _PYTHON_SCOPES)
        nodes += [(child, in_module) for child in ast.iter_child_nodes(node)]
    yields.sort()
    doubts: dict[int, str | None] = {}
    for node in functions:
        held = bisect_left(yields, node.lineno) < bisect_right(yields, node.end_lineno)
        doubts[node.lineno] = ("decorated" if node.decorator_list or bound.get(node.name, 0) > node.lineno else
                               "generator" if held and isinstance(node, ast.AsyncFunctionDef) else None)
    return doubts


# The Rust attributes that change nothing of what a caller passes or gets.
RUST_INERT = frozenset({"doc", "allow", "warn", "deny", "forbid", "expect", "must_use", "inline", "cold", "deprecated",
                        "cfg", "track_caller"})
_RUST_ATTRIBUTE_RE = re.compile(r"#\s*(\[)\s*([\w:]*)")
_SPACE_RE = re.compile(r"\s*")


def _rust_doubts(rows: list[str]) -> dict[int, str | None]:
    """{line: `decorated`} of each `fn` with an attribute above it that is not one of RUST_INERT, such as
    `#[tokio::main]` or `#[pyfunction]`: a macro may give a parameter itself, or make another function of it. So is
    each `fn` after an attribute that never closes, since nothing says what that one marks."""
    runner, declares = _runner_rules(), DECLARES_RE["rust"]
    # no string, character or comment holds a bracket now
    code = runner._RUST_CHAR_RE.sub("' '", runner._blank("\n".join(rows), "rust"))
    doubts, above, line, counted = {}, set(), 1, 0
    found = _RUST_ATTRIBUTE_RE.search(code)
    while found:
        close = runner._close(code, found.start(1), angle=False, quotes="")
        if close is None:
            first = code.count("\n", 0, found.start(1))
            return doubts | {at + 1: "decorated" for at in range(first, len(rows)) if declares.match(rows[at])}
        above.add(found[2])
        following = _RUST_ATTRIBUTE_RE.match(code, _SPACE_RE.match(code, close + 1).end())
        if following is None:  # the last one above what they all mark
            if above - RUST_INERT and (marked := declares.match(code, close + 1)):
                line, counted = line + code.count("\n", counted, marked.start(1)), marked.start(1)
                doubts[line] = "decorated"
            above = set()
        found = following or _RUST_ATTRIBUTE_RE.search(code, close + 1)
    return doubts


def _differ():
    """skf-structural-diff.py, for the form it compares a signature in."""
    return _sibling("skf-structural-diff.py", "signature_form", "legacy_signatures", "declared_form", "_typed_params")


def _declared(provenance: dict, pinned: _Pinned, source_root: Path, variants: list[dict], exports: list[dict],
              held: set[str]) -> dict[str, list[dict]]:
    """{declared_then, declared_now}: what each function the map holds with parameters declares at the map's commit
    and in the source read, {name, file, params, return_type, async, doubt?} by its export's name, for step 3.
    Only the ones that differ, from each other or from what the map or the export says: for any other, the map's
    entry and the export's signature say it. One git cannot read at that commit has `unread` in place of its parts,
    and one that is not one plain declaration (_Declarations.read) what _Declarations.said gives. {} when a helper
    that reads a declaration cannot load: step 3 then compares no signature."""
    try:
        runner, form = _runner_rules(), _differ().signature_form
        legacy = _differ().legacy_signatures(provenance.get("signature_format"))
    except SnapshotError:
        return {}
    bases = {(item["name"], item["file"]): item["base"] for item in variants}
    signed: dict[tuple[str, str], list[dict]] = {}
    for name, file, entry in _map_entries(provenance):
        if entry.get("params") is not None and runner._file_language(file) in DECLARES_RE:
            signed.setdefault((bases.get((name, file), name), file), []).append(entry)
    today: dict[str, _Declarations] = {}
    old = {file: _Declarations(text, runner._file_language(file)) for file, text in pinned.recorded(
        sorted({file for _, file in signed if file not in held})).items()}

    def source(file: str) -> _Declarations:
        if file not in today:
            today[file] = _Declarations(runner._read_text(source_root, file), runner._file_language(file))
        return today[file]

    def row(key: tuple[str, str], parts: dict, read_in: _Declarations | None) -> dict:
        """One item: nothing proves what one that is not one plain declaration does, so it has no doubt of its own."""
        plain = read_in is not None and "forms" not in parts
        return {"name": key[0], "file": key[1], **parts, **(read_in.doubt(key[0]) if plain else {})}

    exported = {(e["name"], e["file"]): e for e in exports if runner._file_language(e["file"]) in DECLARES_RE}
    then_rows, now_rows, gone = [], [], set()
    for key, entries in signed.items():
        name, file = key
        now = source(file).read(name, exported[key]["line"]) if key in exported else None
        before = source(file) if file in held else old.get(file)
        then = before.read(name) if before is not None else {"unread": "commit-not-read"}
        if key not in exported:
            gone.add(name)
            then = then or before.said(name)
        elif now is None or then is None:
            # one that is not one plain declaration, now or then: its lines are compared, and nothing proves a change
            now = now or source(file).said(name)
            if before is not None:
                then = {**(then or {}), **before.said(name)}
                if then["forms"] == source(file).said(name)["forms"]:
                    continue
        elif now == then:
            shown = form(now["params"], now["return_type"], file, legacy)
            said = [form(entry["params"], entry.get("return_type"), file, legacy) for entry in entries]
            parts = runner.signature_parts(str(exported[key]["signature"]), runner._file_language(file), name)
            if all(params == shown[0] and (None in (returned, shown[1]) or returned == shown[1])
                   for params, returned in said) \
                    and form(*parts, file, legacy) == shown:
                continue
        then_rows.append(row(key, then, before))
        if now is not None:
            now_rows.append(row(key, now, source(file)))
    for key, export in exported.items():  # where one the map has in another file may have moved to
        if key[0] in gone and key not in signed:
            now = source(key[1]).read(key[0], export["line"]) or source(key[1]).said(key[0])
            now_rows.append(row(key, now, source(key[1])))
    return {"declared_then": then_rows, "declared_now": now_rows}


def _mark_exported_then(exports: list[dict], provenance: dict, held: set[str]) -> None:
    """Mark each export of a `held` file (_Pinned.files_read) that the map does not record."""
    recorded = {(name, file) for name, file, _ in _map_entries(provenance)}
    for export in exports:
        if export["file"] in held and (export["name"], export["file"]) not in recorded:
            export["exported_at_commit"] = True


def _by_proof(entries: list[dict], held: set[str]):
    """Map entries the snapshot lacks, in the two parts step 3 tells apart: (the entries, what it does and may do with
    them, `it` or `them`) of those in no `held` file, then of the others. No empty part."""
    for at_commit, says in ((False, ("reports {} removed", "report {} removed")),
                            (True, ("lists {} as read differently from the map",
                                    "list {} as read differently from the map"))):
        part = [entry for entry in entries if (entry["file"] in held) is at_commit]
        if part:
            yield part, says, "it" if len(part) == 1 else "them"


def _runner_warnings(runner: dict) -> list[str]:
    """The runner's warnings, the entry points outside the files in scope as one."""
    said = [w for w in runner.get("warnings") or [] if isinstance(w, str)]
    outside = list(dict.fromkeys(m["file"] for m in map(ENTRY_OUTSIDE_RE.match, said) if m))  # a file, not a subpath
    kept = [w for w in said if not ENTRY_OUTSIDE_RE.match(w)]
    if outside:
        more = f" and {len(outside) - ENTRIES_NAMED} more" if len(outside) > ENTRIES_NAMED else ""
        one = len(outside) == 1
        kept.append(f"{len(outside)} public entry point{'' if one else 's'} of the source {'is' if one else 'are'} "
                    "not in the provenance map, so this audit does not read what "
                    f"{'it declares' if one else 'they declare'}: {', '.join(outside[:ENTRIES_NAMED])}{more}")
    return kept


def _run_date(date: str) -> str:
    """The run's timestamp with its zone: audit-skill's `YYYYMMDD-HHMMSS`
    stamp is UTC, so it is written as `YYYY-MM-DDTHH:MM:SSZ`; any other
    value as it is."""
    stamp = RUN_STAMP_RE.fullmatch(date)
    return "{}-{}-{}T{}:{}:{}Z".format(*stamp.groups()) if stamp else date


def _ordered(exports) -> list[dict]:
    return sorted(exports, key=lambda e: (e["file"], e["line"] if isinstance(e["line"], int) else 0, e["name"]))


def _counts(exports: list[dict]) -> dict:
    by_type = Counter(str(e["type"]) for e in exports if e.get("type") is not None)
    t1 = sum(1 for e in exports if e.get("confidence") == "T1")
    return {"exports": len(exports), "by_type": dict(sorted(by_type.items())), "t1": t1,
            "t1_low": len(exports) - t1}


def build(source_root: Path, tier: str, date: str, provenance: dict | None, runner: dict | None,
          details_files: list[str], details_exports: list[dict], root_text: str | None = None,
          scope_type: str | None = None, recorded_root: Path | None = None) -> dict:
    """The snapshot (see the module docstring). recorded_root is the source
    root the map records, when it is not `source_root`: the two places the
    map's commit is looked for, and whether it is a clone SKF keeps."""
    warnings: list[str] = []
    runner = runner or {}
    runner_status = runner.get("status") if runner else None
    ran = runner_status in RUNNER_READ
    issues = {_posix(i["file"]): i.get("issue") for i in runner.get("file_issues") or []
              if isinstance(i, dict) and isinstance(i.get("file"), str)}
    unread = {_posix(f) for e in runner.get("errors") or [] if isinstance(e, dict)
              for f in e.get("unread") or [] if isinstance(f, str)}
    runner_exports = [_runner_export(e) for e in runner.get("exports") or []
                      if isinstance(e, dict) and e.get("export_name")] if ran else []
    extra = [x for x in (_details_export(e) for e in details_exports) if x is not None]
    if len(extra) < len(details_exports):
        warnings.append(f"{len(details_exports) - len(extra)} details export(s) name no export or no file: "
                        "left out")

    if provenance is not None:
        scope = list(_provenance().bounded_scan_files(provenance))
        # the files a code entry names; any other is a file_entries[] row
        code_files = set(_provenance().bounded_scan_files({"entries": provenance.get("entries")}))
        libraries = _provenance().source_library_by_file(provenance)
    else:
        named = [e["file"] for e in runner_exports + extra] + list(issues) + list(unread) + details_files
        scope = sorted(set(f for f in named if f))
        code_files = set(scope)
        libraries = {}
    in_scope = set(scope)

    exports: dict[tuple[str, str], dict] = {}
    hashed = Counter()
    for record in runner_exports + extra:
        if record["file"] not in in_scope:
            warnings.append(f"{record['name']} in {record['file']}: the file is outside the files in scope, "
                            "left out")
            continue
        if record["file"] not in code_files:
            hashed[record["file"]] += 1
            continue
        key = (record["name"], record["file"])
        held = exports.get(key)
        if held is None:
            exports[key] = record
        else:
            for field, value in record.items():
                if held.get(field) is None and value is not None:
                    held[field] = value
    warnings += [f"{count} export(s) in {file}: only file_entries[] names the file, which step 3 compares "
                 "by hash, left out" for file, count in sorted(hashed.items())]
    per_file = Counter(file for _, file in exports)

    files = []
    read_by_eye = set(details_files)
    for rel in scope:
        issue = issues.get(rel)
        if not (source_root / rel).is_file():
            runner_said = "missing"
        elif rel not in code_files:
            runner_said = "hash-tracked"
        elif ran and issue is not None and issue != "missing":
            runner_said = "parse-failed"
        elif not ran or (runner_status == "incomplete" and (rel in unread or not per_file[rel])):
            runner_said = "unread"
        else:
            runner_said = "extracted"
        by_eye = rel in read_by_eye and runner_said not in ("missing", "hash-tracked")
        status = "read-by-eye" if by_eye else runner_said
        files.append({"file": rel, "status": status,
                      "issue": issue if runner_said in ("parse-failed", "hash-tracked") else None,
                      "fallback": ran and runner_said in TO_READ, "exports": per_file[rel]})

    ordered = _ordered(exports.values())
    for record in ordered:
        library = libraries.get(record["file"])
        if library is not None:
            record["source_library"] = library
    by_status = Counter(f["status"] for f in files)
    recipes = [r for r in runner.get("recipes") or [] if isinstance(r, dict)]
    cap_hits = [r.get("id") for r in recipes if r.get("truncated")]
    if ran:
        fallback_files = [f["file"] for f in files if f["fallback"]]
    else:
        fallback_files = [] if tier.strip().lower() == "quick" else [AST_GREP_UNAVAILABLE]
    gaps = _extraction_gaps(runner, ordered) if ran else []
    unchecked: list[dict] = []
    variants: list[dict] = []
    same: list[dict] = []
    unsourced: list[dict] = []
    unseen: list[dict] = []
    held: set[str] = set()
    if provenance is not None:
        statuses = {f["file"]: f["status"] for f in files}
        pinned = _Pinned(provenance, [source_root] + ([recorded_root] if recorded_root not in (None, source_root)
                                                      else []), root_text)
        held = pinned.files_read()
        variants, unproven = _variants(provenance, pinned, statuses, ordered)
        alike = _Alike(pinned, source_root)
        if not held:  # at the map's own commit each row stays in read_differently[], which grades none
            variants += _module_pairs(provenance, alike, statuses, ordered)
        same = _same_declarations(provenance, pinned, alike, variants, ordered, runner_exports, bool(held))
        unsourced, unseen = _unsourced(provenance, pinned) if code_files else ([], [])
        listed = {(item["name"], item["file"]) for item in gaps + variants}
        baseline, unchecked = _baseline_gaps(provenance, source_root, statuses, ordered, listed)
        found = [g for g in baseline if _module_type(g)]
        lines = _module_lines(provenance, source_root, found)
        modules = [_module_export(g, lines.get((g["name"], g["file"]), 1)) for g in found]
        gaps += [g for g in baseline if not _module_type(g)]
        kinds = {(name, file): _first(entry, "type", "export_type") for name, file, entry in _map_entries(provenance)}
        named = Counter(name for name, _ in kinds)
        kinds.update({(name, None): kind for (name, _), kind in kinds.items() if named[name] == 1})
        for gap in gaps:
            if gap.get("export_type") is None and kinds.get((gap["name"], gap["file"])) is not None:
                gap["export_type"] = kinds[gap["name"], gap["file"]]
        for item in gaps + unchecked:
            if held and (not item.get("file") or item["file"] in held):
                item["at_map_commit"] = True
        for part, (does, _), them in _by_proof(unproven, held):
            warnings.append(f"{len(part)} map entr{'y' if len(part) == 1 else 'ies'} may be another name of an export "
                            f"the snapshot holds, but the source at the map's commit does not prove it (the commit "
                            f"cannot be read, the skill was built from a local folder, or the file makes or passes "
                            f"on names it does not hold), so step 3 {does.format(them)}: "
                            + ", ".join(f"{u['name']} for {u['base']} ({u['file']})" for u in part))
        if modules:
            for record in modules:
                library = libraries.get(record["file"])
                if library is not None:
                    record["source_library"] = library
            ordered = _ordered(ordered + modules)
            per_file = Counter(e["file"] for e in ordered)
            for entry in files:
                entry["exports"] = per_file[entry["file"]]
        for part, (_, may), them in _by_proof(unchecked, held):
            warnings.append(f"{len(part)} map entr{'y' if len(part) == 1 else 'ies'} the snapshot "
                            f"lacks that no rule can check (in a file neither Python nor TS/JS, a file the "
                            f"declaration lookup does not read, a dotted module name its file's path does not end in, "
                            f"or a class member its file neither declares nor proves gone), so step 3 may "
                            f"{may.format(them)}: "
                            + ", ".join(f"{u['name']} ({u['file']})" for u in part))
    surface_state = _mark_public(ordered, runner, scope_type)
    if ran:
        _mark_listed_default(ordered, runner, scope_type)
    declared = _declared(provenance, pinned, source_root, variants, ordered, held) if provenance is not None else {}
    if held:
        _mark_exported_then(ordered, provenance, held)
    at_commit = [f["file"] for f in files if f["file"] in held]
    warnings += _runner_warnings(runner)
    return {
        "extraction_date": _run_date(date),
        "confidence_tier": tier,
        "source_root": root_text if root_text is not None else str(source_root),
        **({"files_at_map_commit": at_commit} if held else {}),
        "bounded_scan": provenance is not None,
        "bounded_scan_source": "provenance-map" if provenance is not None else "source-tree-fallback",
        "runner_status": runner_status,
        "runner_errors": [e for e in runner.get("errors") or [] if isinstance(e, dict)],
        "files_scanned": len(scope),
        "complete": not any(by_status[status] for status in TO_READ),
        "files": files,
        "files_by_status": {status: by_status[status] for status in STATUSES},
        "ast_fallback_files": fallback_files,
        "extraction_gaps": gaps,
        "unchecked": unchecked,
        "variants": variants,
        "same_declarations": same,
        **declared,
        "unsourced": unsourced,
        "unseen_names": unseen,
        "found_in_several": [],
        "truncated": bool(runner.get("truncated")) or bool(cap_hits),
        "cap_hits": cap_hits,
        "outside_scope": _outside_scope(runner, provenance, held) if ran else [],
        "counts": _counts(ordered),
        "exports": ordered,
        "public_surface": surface_state and {
            **surface_state, "marked_not_public": sum(e.get("public") is False for e in ordered)},
        "relocations": [],
        "warnings": warnings,
    }


# --------------------------------------------------------------------------
# The relocation search
# --------------------------------------------------------------------------


def _unfound(diff: dict) -> list[dict]:
    """The diff's entries a search may find elsewhere: `removed[]`, and
    `no_source_file[]`, whose file no entry says."""
    return [item for field in ("removed", "no_source_file") for item in diff.get(field) or []
            if isinstance(item, dict) and isinstance(item.get("name"), str)]


def removed_names(diff: dict) -> list[str]:
    """The names of `_unfound`, once each and sorted (a name with a line
    break, which no export has, would be two search patterns)."""
    return sorted({item["name"] for item in _unfound(diff)
                   if item["name"].strip() and not any(brk in item["name"] for brk in "\r\n")})


def _git_grep(names: list[str], root: Path) -> list[str]:
    """The files of the work tree at `root` that hold one of `names` as a
    word, relative to `root`: one `git grep` with the names on stdin."""
    try:
        result = subprocess.run(["git", "-C", str(root), "grep", "--no-full-name", "-z", "-l", "-w", "-F", "-f", "-"],
                                input="".join(f"{name}\n" for name in names).encode("utf-8"),
                                capture_output=True, check=False, timeout=SEARCH_TIMEOUT)
    except subprocess.TimeoutExpired as exc:
        raise SnapshotError(f"git grep failed in {root}: no answer in {SEARCH_TIMEOUT}s") from exc
    except OSError as exc:
        raise SnapshotError(f"cannot run git: {exc}") from exc
    if result.returncode not in (0, 1):
        detail = result.stderr.decode("utf-8", "replace").strip().splitlines()
        raise SnapshotError(f"git grep failed in {root} (exit {result.returncode})"
                            + (f": {detail[0]}" if detail else ""))
    return [path for path in result.stdout.decode("utf-8", "replace").split("\0") if path]


def _ccc_index(root: Path) -> Path:
    """The nearest folder at or above `root` that holds a ccc index: its
    `.cocoindex_code/settings.yml` is a file, the marker ccc's own project
    lookup walks up for (`~/.cocoindex_code`, ccc's user settings, holds
    none)."""
    for folder in (root, *root.parents):
        if (folder / CCC_INDEX / CCC_SETTINGS).is_file():
            return folder
    raise SnapshotError(f"ccc search failed: no {CCC_INDEX} index at or above {root}")


def _ccc_search(name: str, root: Path) -> list[dict]:
    """The results of `ccc search --json` for one name, run in `root`."""
    exe = shutil.which("ccc")
    if exe is None:
        raise SnapshotError("cannot run ccc: no ccc executable on PATH")
    try:
        result = subprocess.run([exe, "search", "--json", "--limit", str(CCC_LIMIT), name], cwd=str(root),
                                capture_output=True, check=False, timeout=SEARCH_TIMEOUT)
    except subprocess.TimeoutExpired as exc:
        raise SnapshotError(f"ccc search failed for {name}: no answer in {SEARCH_TIMEOUT}s") from exc
    except OSError as exc:
        raise SnapshotError(f"cannot run ccc: {exc}") from exc
    try:
        data = json.loads(result.stdout.decode("utf-8", "replace"))
    except ValueError:
        data = None
    if not isinstance(data, dict) or data.get("success") is not True:
        detail = data.get("message") if isinstance(data, dict) else None
        detail = detail or (result.stderr.decode("utf-8", "replace").strip().splitlines() or [None])[0]
        raise SnapshotError(f"ccc search failed for {name} (exit {result.returncode})"
                            + (f": {detail}" if detail else ""))
    return [r for r in data.get("results") or [] if isinstance(r, dict)]


def _rebased(path: str, prefix: tuple[str, ...]) -> str | None:
    """A path relative to the index root, relative to the source root that
    `prefix` (its folders below the index root) names; None outside it."""
    parts = [part for part in _posix(path).split("/") if part not in ("", ".")]
    if ".." in parts or path.startswith(("/", "\\")) or parts[:len(prefix)] != list(prefix):
        return None
    rest = parts[len(prefix):]
    return "/".join(rest) if rest else None


def relocation_candidates(diff: dict, root: Path, scan_list: list[str], ccc: bool) -> tuple[list[str], int]:
    """(candidates, names): the files under `root` that may hold one of
    `removed_names` of `diff`, outside `scan_list`, and how many names were
    searched."""
    names = removed_names(diff)
    if not names:
        return [], 0
    if ccc:
        index = _ccc_index(root)
        prefix = root.relative_to(index).parts
        found = []
        for name in names:
            for result in _ccc_search(name, root):
                path = result.get("file_path")
                rebased = _rebased(path, prefix) if isinstance(path, str) else None
                if rebased is not None:
                    found.append(rebased)
    else:
        found = _git_grep(names, root)
    scanned = {_posix(f) for f in scan_list}
    return sorted({_posix(f) for f in found} - scanned), len(names)


def relocate(snapshot: dict, diff: dict, runner: dict, at_commit: set[str] = frozenset(),
             source_root: Path | None = None) -> list[dict]:
    """Add to `snapshot` each export `runner` found under one of the
    `removed_names` of `diff` in a file outside the snapshot's scope; the
    exports added. A name whose entries all name no file takes the export
    that is the only one of its name: with more than one nothing says which
    it was, so they go to the snapshot's `found_in_several`. `at_commit`:
    the files the map's own commit holds, when the snapshot was read there.
    From `source_root`, what each function the map holds with parameters
    declares there goes to the snapshot's `declared_now`."""
    removed: dict[str, dict] = {}
    located = set()
    for item in _unfound(diff):
        removed.setdefault(item["name"], item)
        if str(item.get("file") or "").strip():
            located.add(item["name"])
    exports = snapshot.get("exports")
    if not isinstance(exports, list) or not all(isinstance(e, dict) for e in exports):
        raise SnapshotError("the snapshot's `exports` must be a list of objects")
    scope = {f.get("file") for f in snapshot.get("files") or [] if isinstance(f, dict)}
    held = {(e.get("name"), e.get("file")) for e in exports}
    found: dict[str, dict[str, dict]] = {}
    if runner.get("status") in RUNNER_READ:
        for export in runner.get("exports") or []:
            if not isinstance(export, dict) or export.get("export_name") not in removed:
                continue
            record = _runner_export(export)
            if export.get("ast_recipe") == LISTED_RECIPE:
                if record["name"] not in located:  # an entry with no file may be another file's default
                    continue
                record["listed_default"] = True
            if record["file"] not in scope and (record["name"], record["file"]) not in held:
                found.setdefault(record["name"], {}).setdefault(record["file"], record)
    added, several = [], []
    for name, records in found.items():
        places = sorted({file for other, file in held if other == name and file} | set(records))
        if scope and name not in located and len(places) > 1:
            several.append({"name": name, "files": places})
            continue
        library = removed[name].get("source_library")
        for record in records.values():
            if isinstance(library, str):
                record["source_library"] = library
            if record["file"] in at_commit:
                record["exported_at_commit"] = True
            added.append(record)
    if several:
        snapshot["found_in_several"] = several
    if added:
        proven = {e["file"] for e in added if e["file"] in at_commit}
        if proven:
            snapshot["files_at_map_commit"] = sorted(proven.union(snapshot.get("files_at_map_commit") or []))
        snapshot["exports"] = _ordered(exports + added)
        snapshot["counts"] = _counts(snapshot["exports"])
        then = {row.get("name") for row in snapshot.get("declared_then") or []}
        sources: dict[str, _Declarations] = {}
        for export in added if source_root is not None else []:
            name, file, language = export["name"], export["file"], _runner_rules()._file_language(export["file"])
            if name in then and language in DECLARES_RE:
                if file not in sources:
                    sources[file] = _Declarations(_runner_rules()._read_text(source_root, file), language)
                plain = sources[file].read(name, export["line"])
                snapshot["declared_now"].append({"name": name, "file": file, **(
                    {**plain, **sources[file].doubt(name)} if plain else sources[file].said(name))})
        snapshot["relocations"] = list(snapshot.get("relocations") or []) + [
            {"name": e["name"], "file": e["file"], "line": e["line"]} for e in added]
    return added


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def _cmd_scan_list(args: argparse.Namespace) -> dict:
    provenance = _read_object(Path(args.provenance_map), "provenance map")
    files = list(_provenance().bounded_scan_files(provenance))
    _write(Path(args.output), files)
    return {"status": "ok", "output": args.output, "files": len(files)}


def _cmd_build(args: argparse.Namespace) -> dict:
    root = Path(args.source_root)
    if not root.is_dir():
        raise SnapshotError(f"source root not found: {args.source_root}")
    provenance = _read_object(Path(args.provenance_map), "provenance map") if args.provenance_map else None
    runner = _read_object(Path(args.extraction), "runner result") if args.extraction else None
    details_files: list[str] = []
    details_exports: list[dict] = []
    for path in args.details or []:
        files, exports = _details(Path(path))
        details_files += files
        details_exports += exports
    root_text = _source_root().record(args.source_path or args.source_root, args.project_root)
    recorded = Path(_source_root().resolve(args.source_path, args.project_root)) if args.source_path else None
    snapshot = build(root, args.tier, args.date, provenance, runner, details_files, details_exports,
                     root_text=root_text, scope_type=args.scope_type, recorded_root=recorded)
    _write(Path(args.output), snapshot)
    return {"status": "ok", "output": args.output, "runner_status": snapshot["runner_status"],
            "complete": snapshot["complete"],
            "to_read": [{"file": f["file"], "status": f["status"], "issue": f["issue"]}
                        for f in snapshot["files"] if f["status"] in TO_READ],
            "extraction_gaps": snapshot["extraction_gaps"], "unchecked": snapshot["unchecked"],
            "ast_fallback_files": snapshot["ast_fallback_files"],
            "files_by_status": snapshot["files_by_status"], "counts": snapshot["counts"],
            "public_surface": snapshot["public_surface"], "warnings": snapshot["warnings"]}


def _cmd_relocation_candidates(args: argparse.Namespace) -> dict:
    diff = _read_object(Path(args.diff), "structural diff")
    scan_list = _read_json(Path(args.scan_list), "scan list")
    if not isinstance(scan_list, list) or not all(isinstance(f, str) for f in scan_list):
        raise SnapshotError(f"scan list {args.scan_list} must be a JSON list of paths")
    root = Path(args.source_root)
    if not root.is_dir():
        raise SnapshotError(f"source root not found: {args.source_root}")
    candidates, names = relocation_candidates(diff, root.resolve(), scan_list, args.ccc)
    _write(Path(args.output), candidates)
    return {"status": "ok", "output": args.output, "names": names, "candidates": len(candidates),
            "searched_with": "ccc" if args.ccc else "git grep"}


def _cmd_relocate(args: argparse.Namespace) -> dict:
    path = Path(args.snapshot)
    snapshot = _read_object(path, "snapshot")
    before = snapshot.get("found_in_several") or []
    at_commit: set[str] = set()
    if "files_at_map_commit" in snapshot and args.source_root and args.provenance_map:
        commit = _commit(_read_object(Path(args.provenance_map), "provenance map"))
        at_commit = _Pinned.files_at(Path(args.source_root), commit) if commit is not None else set()
    added = relocate(snapshot, _read_object(Path(args.diff), "structural diff"),
                     _read_object(Path(args.extraction), "runner result"), at_commit,
                     Path(args.source_root) if args.source_root else None)
    several = snapshot.get("found_in_several") or []
    if added or several != before:
        _write(path, snapshot)
    return {"status": "ok", "output": args.snapshot, "added": len(added),
            "names": sorted({e["name"] for e in added}), "in_several_places": len(several)}


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="skf-extraction-snapshot",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="cmd", required=True)
    scan = sub.add_parser("scan-list", help="write the files the provenance map covers as a JSON list")
    scan.add_argument("provenance_map", help="path to provenance-map.json")
    scan.add_argument("-o", "--output", required=True, help="the JSON list to write")
    scan.set_defaults(func=_cmd_scan_list)
    snap = sub.add_parser("build", help="build extraction-snapshot.json")
    snap.add_argument("--source-root", required=True, help="the source tree the runner read")
    snap.add_argument("--source-path",
                      help="the source root the provenance map records, written as the snapshot's source_root "
                           "(default: --source-root)")
    snap.add_argument("--project-root", default=None,
                      help="the project root: a source_root inside it is recorded relative to it, and any other "
                           "under the home folder as ~/... (the snapshot is committed with the forge data)")
    snap.add_argument("--tier", required=True, help="the forge tier the re-index ran at")
    snap.add_argument("--date", required=True,
                      help="the run's timestamp, recorded as extraction_date (YYYYMMDD-HHMMSS is read as UTC)")
    snap.add_argument("--provenance-map", help="the provenance map: its files are the files in scope")
    snap.add_argument("--extraction", help="the JSON skf-extract-public-api.py --mode full wrote")
    snap.add_argument("--details", action="append",
                      help="the exports read by eye: {\"files\": [...], \"exports\": [...]}; repeat per file")
    snap.add_argument("--scope-type",
                      help="the skill's scope type: public-api marks each export `public` by the public-surface "
                           "rule; any other marks nothing")
    snap.add_argument("-o", "--output", required=True, help="the snapshot to write")
    snap.set_defaults(func=_cmd_build)
    find = sub.add_parser("relocation-candidates",
                          help="list the files outside the scan list that may hold a name the diff did not find")
    find.add_argument("--diff", required=True, help="the structural diff whose removed[] and no_source_file[] names to "
                                                     "search for")
    find.add_argument("--source-root", required=True, help="the source tree to search")
    find.add_argument("--scan-list", required=True, help="the scan list step 2 wrote: its files are left out")
    find.add_argument("--ccc", action="store_true",
                      help="search each name with `ccc search` instead of one `git grep`")
    find.add_argument("-o", "--output", required=True, help="the JSON list of candidate files to write")
    find.set_defaults(func=_cmd_relocation_candidates)
    move = sub.add_parser("relocate", help="add the exports the runner found under removed names elsewhere")
    move.add_argument("snapshot", help="extraction-snapshot.json, rewritten in place")
    move.add_argument("--diff", required=True, help="the structural diff whose removed[] and no_source_file[] names to "
                                                     "look for")
    move.add_argument("--extraction", required=True, help="the runner's JSON over the candidate files")
    move.add_argument("--source-root", help="the source tree the snapshot was read from")
    move.add_argument("--provenance-map", help="the provenance map: with --source-root, for a snapshot read at the "
                                               "map's own commit")
    move.set_defaults(func=_cmd_relocate)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        result = args.func(args)
    except SnapshotError as exc:
        print(json.dumps({"status": "error", "error": str(exc)}))
        return EXIT_ERROR
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
