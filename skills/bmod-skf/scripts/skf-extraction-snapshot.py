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
      --diff <structural-diff.json> --extraction <runner.json>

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
    use-checked    only uses of a stack's libraries cite it (see Uses): it
                   is read for their names, never for exports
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
  variants, and they stay removed. A dotted name is never one.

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
  it is written, up to the comments before the next one. TS/JS only. Any other entry is compared
  as written, and no warning says so.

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
  nothing: the entry stays removed. So does one whose name the source may
  have given without holding it, which `unseen_names` lists with the first
  `file` and `line` at that commit that may do so: in any Python or TS/JS
  file a star import or export of a package that is not the repository's
  own, and in a file the map names, an `__init__.py` or an `index.*` a line
  that makes names at run time or passes on a CommonJS module whole. A
  Python package is the repository's own when a folder that is not itself a
  package holds it, and that folder stands above the importing file or is
  the first such one above a file the map names; one that has the name of a
  standard library module never is. The file that holds the import never
  counts as that package, and for `from X import *`, though not for
  `from X.sub import *`, neither does the folder whose own `__init__.py`
  holds it. Each line is read by itself, so
  `module.exports = require('x')` split over several is not seen.

  Uses (with the --provenance-map of a code-mode stack). Such a map holds
  two kinds of entry and does not say which is which: a definition, in the
  library's own source, and a use, in a file of the project that only imports
  or calls the library. No recipe finds a use, so it is checked by its name
  instead and listed in `uses`. An entry leaves step 3's comparison only when
  something proves it is a use. It is, by the first rule that says so:

    1. a definition when the snapshot accounts for it (an export, a gap or a
       variant of its name at its file) or a line of its file declares the
       name. A project file that defines the name of the library export it
       calls falls here;
    2. a definition when its file belongs to the library, asked before the
       name is looked for: it lies in a folder that installs or vendors
       packages (`node_modules`, `site-packages`, `vendor`, ...), where a
       stack records no use; it is part of an installed copy by the rules
       that label a stack's records (skf-render-stack-metadata.py's, loaded
       from beside this script), or its folder holds another file the
       library's install record lists; or the nearest manifest above it that
       names a package (package.json; pyproject.toml, setup.cfg or the
       literal `name=` of a setup.py, read as text; go.mod; Cargo.toml)
       names the library. A test or a sample below that manifest belongs to
       it unless it imports the library. A file that is gone belongs to it
       while a manifest anywhere in the project names the library. The two
       rules on an install record's folder and on the nearest go.mod or
       Cargo.toml are this script's own: no label of a stack uses them;
    3. what its file was at the map's `source_commit`, when git finds the
       file there from --source-root or --source-path (a stack's map gives a
       commit per repository, often its libraries' and not the project's:
       each is tried, nothing is fetched): a definition when it declares the
       name there, else a use when it names it and, in a file that is neither
       Python nor TS/JS, whose declarations are found by fewer rules, also
       imports the library;
    4. a use when the file imports the library, or is a Python or TS/JS file
       that has been read. An import proves no use in a Java, Kotlin, Scala
       or PHP file whose own package or namespace lies under the library's
       import name, nor in a Ruby or Swift one below a folder of that name;
    5. else nothing shows which it is: `unchecked`, and it stays in the list
       `unchecked` too, to be read by eye.

  A definition is in no list here: step 3 diffs it as any other export.

  The `state` of an entry of `uses`, with the `reason` in words:

    still-named    the file holds the name on a line of code, bare or behind
                   a name its import of the library gives (`yaml.safe_load`):
                   `line` is that line, the one nearest to `recorded_line`,
                   or `recorded_line` itself when the entry cites the line
                   of the import, or a line that did not hold the name at the
                   map's commit either, so that is no move.
                   Not that the call is the same: neither its arguments nor
                   the library's version is read
    gone           the file is gone; it does not import the library any more
                   (with no commit to read, only when the library's import
                   name is known, not a guess); or the name it held at the
                   map's commit is on no line, or on an import alone
    unchecked      nothing shows which: rule 5; a name the file does not
                   hold, with no commit that shows it ever did (a call that
                   is gone while its import stays, a chained call, an
                   alias); a file that cannot be read (a pipe or a device is
                   never opened); a file that is gone or no longer imports
                   the library, when a folder on its path is named like it;
                   a name in a language whose comments nothing here can
                   tell from code (Groovy); or, with no commit to read, a
                   name the file holds only behind the library's
                   (`axios.get` for `get`), or that no import of the library
                   brings, while the line the entry cites does not hold it or
                   defines a function, or another module gives it: a call may
                   have moved, or the project's own `get` be gone

  Comments do not count, nor does what a Python triple-quoted string or any
  Go or Rust string holds; an import is found by skf-count-imports.py's
  rules. A file is `use-checked` when every entry that cites it is a use. The
  exports of such a file, and of one whose entries are all uses or
  unchecked, are the project's own, so they are left out; a file with one
  entry compared as a definition keeps them all, under that entry's library.
  Every other map has no `uses`, no `use-checked` file and the same snapshot
  as without this rule. One warning names the unchecked entries.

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
                          "parse-failed": N, "unread": N,
                          "use-checked"?: N},     # only when a file has it
      "ast_fallback_files": ["<file>", ...],
      "extraction_gaps": [{"name", "file", "line", "entry",
                           "export_type"?}, ...],
      "unchecked": [{"name", "file", "export_type"}, ...],
      "variants": [{"name", "base", "file"}, ...],
      "same_declarations": [{"name", "file"}, ...],
      "unsourced": [{"name", "held_at_commit": bool}, ...],
      "unseen_names": [{"name", "file", "line"}, ...],
      "found_in_several": [{"name", "files": [...]}, ...],   # relocate's
      "truncated": bool,               # a recipe hit the runner's head cap
      "cap_hits": ["<recipe id>", ...],
      "outside_scope": [{"path": "<file>", "names": [...],
                         "entries": [...]}, ...],
      "counts": {"exports": N, "by_type": {"<type>": N, ...},
                 "t1": N, "t1_low": N},
      "exports": [{"name", "type", "signature", "file", "line",
                   "confidence", "extraction_method", "ast_node_type",
                   "source_library"?, "public"?}, ...],
      "public_surface": {"problem": "<why no surface was read>" | null,
                         "marked_not_public": N} | null,
      "relocations": [{"name", "file", "line"}, ...],   # relocate's
      "uses"?: [{"name", "source_library", "file", "recorded_line",
                 "state": "still-named" | "gone" | "unchecked",
                 "line": N | null, "reason"}, ...],     # a stack's, when any
      "warnings": ["..."]
    }

  `ast_fallback_files` names the files read after an ast-grep failure (the
  `fallback` ones) when the runner ran; when it did not, it is
  ["all files (ast-grep unavailable)"], and [] at the Quick tier.
  `extraction_gaps` lists the names a package entry point exports that no
  recipe found (the runner's `entry_point_diff.extraction_gaps`), less the
  ones an export of the snapshot now holds, then, with --provenance-map,
  the baseline gaps: each entry of the map the snapshot lacks whose file
  still declares it (the runner leaves out a Python or Rust underscore
  name such as `__version__`, a module, and a class member such as
  `App.update`), which would otherwise read as removed. A baseline gap gives the line that declares the name, `entry`
  null and, when the entry has one, its `export_type`. A baseline gap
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
  with a symlink on its path, a dotted `module` or `package` name, or a
  class member its file neither declares nor proves gone, as when its
  class has a base from another file) is listed in `unchecked`, with no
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
  "files_by_status", "counts", "public_surface", "uses" (with any: how many
  in each state), "warnings"} on stdout: what step 2 acts on, so it never
  opens the runner's JSON.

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
  name and the files, and no export joins. Prints {"status": "ok",
  "output", "added": N, "names": [...], "in_several_places": N}; with both
  counts 0 nothing changes.

Exit codes: 0 the file was written (or relocate found nothing to add); 2
an input that cannot be read or parsed, a helper beside this script that
cannot be loaded (one that only `variants` or `same_declarations` needs
proves nothing instead), a relocation search that cannot run or fails, or an
output that cannot be written ({"status": "error", "error"} on stdout),
or a usage error (argparse, on stderr).
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from bisect import bisect_left
from collections import Counter
from functools import cached_property, lru_cache
from pathlib import Path, PurePosixPath
from typing import Callable

# Shipped scripts are consumer files, not a place for interpreter caches.
sys.dont_write_bytecode = True

STATUSES = ("extracted", "read-by-eye", "hash-tracked", "missing", "parse-failed", "unread")
TO_READ = ("parse-failed", "unread")
RUNNER_READ = frozenset({"ok", "incomplete"})
# The files whose provenance entries a baseline gap checks: the ones read.
BASELINE_GAP_STATUSES = ("extracted", "read-by-eye")
# The status of a file of a stack's project that only uses of its libraries
# cite: read for those names, never for exports. In `files_by_status` only
# when a file has it.
USE_CHECKED = "use-checked"
# What became of a use a code-mode stack's map records.
NAMED, GONE, UNCHECKED = "still-named", "gone", "unchecked"
# The extraction_method of a compose-mode stack's entries, which cite skills.
COMPOSE_METHOD = "compose-from-skill"
AST_GREP_UNAVAILABLE = "all files (ast-grep unavailable)"
# The scope type whose exports are marked by the public-surface rule.
PUBLIC_API = "public-api"
# A baseline gap of these export types joins the exports, read from its path.
MODULE_TYPES = ("module", "package")
PYTHON_SUFFIXES = (".py",)
TSJS_SUFFIXES = (".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs")
# Python's source files, stubs included: an install record lists both.
PYTHON_FILES = (".py", ".pyi")
# The file that marks a ccc index root, and how many results one name takes.
CCC_INDEX = ".cocoindex_code"
CCC_SETTINGS = "settings.yml"
CCC_LIMIT = 5
# Seconds one relocation search may take.
SEARCH_TIMEOUT = 600
# Seconds git may take to print one file of the map's commit.
BLOB_TIMEOUT = 60
COMMIT_RE = re.compile(r"[0-9a-fA-F]{7,64}")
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
# The run's timestamp, which audit-skill stamps in UTC.
WORD_RE = re.compile(r"[\w$]+")
# What stands right before a qualified name, read backwards from it so that a long line is not searched for its end:
# `yaml.`, `pkg::`, `a?.`, or `).`, which nothing names (`by` is None). A spread (`...name`) qualifies nothing.
QUALIFIED_RE = re.compile(r"\s*(?:\.(?!\.)|::|>-)(?:\??\s*(?P<by>[\w$]+))?")
QUALIFIER_LENGTH = 200
# What stands before a Python or TS/JS name that is only called there (`return `, `x = `, `(`), so that the row
# declares it in no way.
CALLED_RE = re.compile(r"(?:[=(\[!+?&|]|=>|(?<![\w$.])(?:return|await|yield|new|throw|typeof|and|or|not|in|if))\s*$")
# The same of a name an import statement gives the file for something else, or a type in an import list.
RENAMED_RE = re.compile(r"(?<![\w$.])(?:as|type)\s+$")
RUST_IMPORT_RE = re.compile(r"\s*(?:pub(?:\s*\([^)]*\))?\s+)?(?:use|extern\s+crate)\b")
# A line that defines a name, in the languages the verifier has no rule for: a definition keyword before it (a Go
# receiver may stand between), or a method behind a modifier. Then a Go name in a `const (`, `var (` or `type (` group.
DEFINITION = (r"(?<![\w$.])(?:class|interface|enum|record|struct|trait|union|object|protocol|actor|module|mod|namespace"
              r"|def|func|fun|fn|function|macro_rules!|type|typealias|const|static|var|val|let)\s+(?:\([^)]*\)\s*|self\.)?"
              r"{0}(?![\w$])|^\s*(?:public|protected|private|internal|open|static|final)\b[^=;(]*\s{0}\s*[(=;]")
GO_GROUP_OPENS_RE = re.compile(r"(?:const|var|type)\s*\(\s*$")
GO_GROUP = r"\s+{0}(?:\s*,\s*\w+)*(?:\s*$|\s[^=:(]*=[^=]|\s+(?:struct|interface|func|map|\*|\[|[\w.]+\s*$))"
# A row that defines a function, whatever its name: `def f(`, `func (c *C) f(`, `f = (a) =>`, `f = lambda`, or a method
# with its body on its row.
FUNCTION_ROW_RE = re.compile(
    r"(?<![\w$.])(?:def|func|fun|fn|function)\b\s*\*?\s*(?:\([^)]*\)\s*)?[\w$]"
    r"|[\w$]\s*(?::[^=]*)?=\s*(?:async\b\s*)?(?:function\b|lambda\b|(?:\([^()]*\)|[\w$]+)\s*(?::[^=]+)?=>)"
    r"|^\s*(?!(?:if|for|while|switch|catch|with|return)\b)(?:[\w$<>\[\],.?]+\s+)*[\w$]+\s*\([^()]*\)[^;(){}=]*\{")
GO_MODULE_RE = re.compile(r'^\s*module\s+"?(?P<name>[^\s"]+)', re.M)
# The first literal `name=` after `setup(` in a setup.py.
SETUP_NAME_RE = re.compile(r"^[^#\n]*?\bname\s*=\s*(?P<quote>['\"])(?P<name>[\w.-]+)(?P=quote)", re.M)
PHP_NAMESPACE_RE = re.compile(r"^\s*namespace\s+(?P<name>[A-Za-z_]\w*(?:\\\w+)*)", re.M)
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
    return _sibling("skf-load-provenance.py", "bounded_scan_files", "source_library_by_file", "detect_stack_flags",
                    "extract_reexport_map")


def _verifier():
    """skf-verify-provenance-completeness.py, for its baseline gaps
    (`baseline_gaps`, by its declaration rule `declared_line`), the module
    a file is (`_module_name`), the base of a variant name (`fold_base`) and
    the lines of a TS/JS file outside every bracket (`_js_line_depths`)."""
    return _sibling("skf-verify-provenance-completeness.py", "baseline_gaps", "declared_line", "_module_name",
                    "fold_base", "_js_line_depths", "_cited_parts", "_walk_skips_folder",
                    "_VENDORED_SEGMENTS", "TEST_FOLDERS", "LOOKUP_WALK_FOLDERS")


def _runner_rules():
    """skf-extract-public-api.py, for the rules it writes and reads a
    declaration's signature by."""
    return _sibling("skf-extract-public-api.py", "_blank", "_js_regex_end", "_declaration_signature",
                    "_file_language", "_read_text", "_split_top", "signature_parts")


def _source_root():
    """skf-source-root.py, for the form of the recorded source root and the folder it names."""
    return _sibling("skf-source-root.py", "record", "resolve")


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
    marked_not_public = 0
    if surface is not None:
        languages = {(e.get("export_name"), _posix(str(e.get("source_file") or ""))): e.get("language")
                     for e in runner.get("exports") or [] if isinstance(e, dict)}
        for record in exports:
            mark = surface.public(record["name"], record["file"], languages.get((record["name"], record["file"])))
            if mark is not None:
                record["public"] = mark
                if mark is False:
                    marked_not_public += 1
    return {"problem": problem, "marked_not_public": marked_not_public}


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


def _outside_scope(runner: dict) -> list[dict]:
    grouped: dict[str, dict] = {}
    for item in _entry_point_diff(runner).get("outside_scope") or []:
        if not isinstance(item, dict) or not isinstance(item.get("file"), str) or not item.get("name"):
            continue
        group = grouped.setdefault(_posix(item["file"]), {"names": [], "entries": []})
        if item["name"] not in group["names"]:
            group["names"].append(item["name"])
        entry = item.get("entry")
        if isinstance(entry, str) and entry not in group["entries"]:
            group["entries"].append(entry)
    return [{"path": path, "names": sorted(g["names"]), "entries": sorted(g["entries"])}
            for path, g in sorted(grouped.items())]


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
            and isinstance(file, str) and _verifier()._module_name(tuple(file.split("/"))) == gap.get("name"))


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


def _cloned(provenance: dict, recorded_root: Path) -> bool:
    """True when the map's source was read from a clone SKF keeps of the
    remote repository it names (`repos/<host>/<owner>/<repo>`): a local
    folder's map may hold uncommitted edits that no commit shows. False
    too when the helper that reads a remote cannot load."""
    repo = provenance.get("source_repo")
    try:
        parsed = _sibling("skf-source-tree.py", "parse_remote").parse_remote(repo) if isinstance(repo, str) else None
    except SnapshotError:
        return False
    if parsed is None or str(provenance.get("source_ref") or "").strip().lower() == "local":
        return False
    tail = [part.casefold() for part in ("repos", parsed[0], *parsed[1], parsed[2])]
    return [part.casefold() for part in Path(os.path.normpath(recorded_root)).parts][-len(tail):] == tail


class _Pinned:
    """The files of the map's source at the commit the map records, each
    read once by git from the first of `roots` (the last is the one the map
    records) whose repository holds it. Nothing is fetched: a clone without
    the commit's blobs proves nothing, and neither does a local folder."""

    def __init__(self, provenance: dict, roots: list[Path]) -> None:
        commit = provenance.get("source_commit")
        self.commit = commit.strip() if isinstance(commit, str) and COMMIT_RE.fullmatch(commit.strip()) \
            and _cloned(provenance, roots[-1]) else None
        self.roots = roots
        self.texts: dict[str, str | None] = {}

    def text(self, file: str) -> str | None:
        """`file` (relative to a root) at that commit, None when it cannot be read there."""
        if self.commit is not None and file not in self.texts:
            self.texts[file] = next((text for root in self.roots if (text := self._blob(root, file)) is not None), None)
        return self.texts.get(file)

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
        try:
            result = subprocess.run(["git", "-C", str(root), *args], stdin=subprocess.DEVNULL, capture_output=True,
                                    check=False, timeout=BLOB_TIMEOUT, env=_git_env())
        except (OSError, subprocess.TimeoutExpired):
            return None, "", ""
        return (result.returncode, result.stdout.decode("utf-8", "replace"),
                result.stderr.decode("utf-8", "replace").strip())


def _git_env() -> dict[str, str]:
    """What git runs with: it fetches nothing, asks nothing and takes no lock."""
    return {**os.environ, "GIT_NO_LAZY_FETCH": "1", "GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0"}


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


@lru_cache(maxsize=4)
def _top_rows(text: str) -> tuple[list[str], list[int]]:
    """(the lines of a TS/JS text, the index of each one that starts outside
    every bracket, string and comment; none when the text cannot be read so).
    Kept for the few texts read last: one file can hold many entries."""
    rows = text.replace("\r\n", "\n").split("\n")
    depths = _verifier()._js_line_depths(rows)
    return rows, [at for at, (_, depth) in enumerate(zip(rows, depths or [])) if depth == 0]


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
    signature = runner._declaration_signature(rows, found[0], language)
    params, returned = runner.signature_parts(signature, language, name)
    if params is None or any(comment.count("(") != comment.count(")")  # which may close the list too early
                             for comment in re.findall(r"/\*.*?\*/", signature, re.S)):
        return None
    squashed, returned = squash(signature), squash(returned or "")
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
    # A comment may end the last row, and ` //` may stand in a string: read both with the strings emptied and without.
    row = statement.rsplit("\n", 1)[-1]
    return None if any(GOES_ON_RE.search(re.sub(r"\s+//.*", "", text)) for text in (STRING_RE.sub("''", row), row)) \
        else (squashed, statement)


def _same_declarations(provenance: dict, pinned: _Pinned, source_root: Path, variants: list[dict],
                       functions: dict[tuple[str, str], object]) -> list[dict]:
    """The {name, file} of each export a `const` or `component` map entry,
    or a proven second name of it, stands for, whose declaration at the
    map's commit is the one the runner reads today as a function
    (`functions`: (name, file) -> its signature). None when a helper that
    reads a declaration cannot load: it proves nothing then, and the build
    goes on."""
    try:
        runner, squash = _runner_rules(), _sibling("skf-severity-classify.py", "_squash")._squash
    except SnapshotError:
        return []
    bases = {(item["name"], item["file"]): item["base"] for item in variants}
    same: dict[tuple[str, str], bool] = {}
    today: dict[str, str | None] = {}
    for name, file, entry in _map_entries(provenance):
        key, language = (bases.get((name, file), name), file), runner._file_language(file)
        if _first(entry, "type", "export_type") not in DECLARED_KINDS or key in same or key not in functions \
                or language not in JS_LANGUAGES:
            continue
        then = _declaration(pinned.text(file), key[0], language)
        if then is not None and file not in today:
            today[file] = runner._read_text(source_root, file)
        same[key] = then is not None and then[0] == squash(functions[key]) \
            and then == _declaration(today[file], key[0], language)
    return [{"name": name, "file": file} for (name, file), proven in same.items() if proven]


# --------------------------------------------------------------------------
# The uses a code-mode stack records (see the module docstring)
# --------------------------------------------------------------------------


def _import_rules():
    """skf-count-imports.py, for the import statements of a file and the
    names a library is imported by: the rules that chose a stack's files."""
    return _sibling("skf-count-imports.py", "extract_records", "candidates", "import_names", "_lines", "_py_code", "_key",
                    "_pep503", "_JVM_PACKAGE", "LANGUAGE_EXTENSIONS", "ECOSYSTEM_LANGUAGE", "SEPARATORS")


def _file_rules():
    """skf-render-stack-metadata.py, for the rules that say a file is a
    library's own: a package of the project, or an installed copy."""
    return _sibling("skf-render-stack-metadata.py", "_in_project_package", "_in_installed_copy", "_recorded_files",
                    "_package_name", "_INSTALL_FOLDERS", "_COPY_AND_SAMPLE_FOLDERS")


def _stack_records(provenance: dict) -> dict[tuple[str, str, str], dict]:
    """(name, library, file) -> its entry, for each entry of a code-mode
    stack's map that names a library and a file inside the source root; {}
    for any other map. Of a repeated one, the entry on the first line, the
    one step 3's diff takes."""
    is_stack, legacy = _provenance().detect_stack_flags(provenance)
    if not is_stack or legacy or isinstance(provenance.get("constituents"), list):
        return {}
    records: dict[tuple[str, str, str], dict] = {}
    for name, file, entry in _map_entries(provenance):
        library = entry.get("source_library")
        if not name or not isinstance(library, str) or not library.strip() \
                or entry.get("extraction_method") == COMPOSE_METHOD \
                or _verifier()._cited_parts(file) != tuple(file.split("/")):
            continue
        key, line = (name, library.strip(), file), _line(entry)
        held = records.get(key)
        if held is None or (line is not None and (_line(held) is None or line < _line(held))):
            records[key] = entry
    return records


def _line(entry: dict) -> int | None:
    line = _first(entry, "line", "source_line")
    return line if isinstance(line, int) and not isinstance(line, bool) and line > 0 else None


class _Syntax:
    """How a language writes comments and strings: `line` (a pattern that
    starts a comment up to the end of its line), `blocks` ((open, close) of
    each block comment, both patterns; `nested` when one may hold another),
    `strings` ((quote, True when it may span lines, True when a backslash
    escapes)), `code` ((open, close) of the code a string may hold),
    `heredoc` (what stands before the tag of a text up to a line that starts
    with that tag) and `outside` (text that is no code at all)."""

    def __init__(self, line: str, blocks: tuple = ((r"/\*", r"\*/"),), nested: bool = False,
                 strings: tuple = (('"', False, True), ("'", False, True)), code: tuple | None = None,
                 heredoc: str | None = None, outside: str | None = None) -> None:
        self.line, self.opens, self.nested, self.quotes = line, blocks, nested, strings
        self.code, self.heredoc, self.outside = code, heredoc, outside

    # Each pattern is compiled for the first file of its language.
    @cached_property
    def blocks(self) -> list[re.Pattern]:
        """What closes each block comment and, when they nest, what opens another (`open`)."""
        return [re.compile(f"(?P<open>{opened})|{closed}" if self.nested else closed, re.M)
                for opened, closed in self.opens]

    @cached_property
    def strings(self) -> dict[str, tuple[bool, re.Pattern]]:
        """quote -> (True when it may span lines, what to stop at in it)."""
        return {quote: (across, re.compile("|".join(filter(None, (
            f"(?P<code>{re.escape(self.code[0])})" if self.code and quote != "'" else None,
            r"\\." if escapes else None, f"(?P<end>{re.escape(quote)})", r"(?P<line>\n)" if not across else None))),
            re.S)) for quote, across, escapes in self.quotes}

    @cached_property
    def token(self) -> re.Pattern:
        """What a text is read for outside its comments and strings."""
        quotes = "|".join(re.escape(quote) for quote in sorted(self.strings, key=len, reverse=True))
        return re.compile("|".join((
            f"(?P<outside>{self.outside or '(?!)'})",
            rf"{self.heredoc or '(?!)'}(?P<mark>['\"`]?)(?P<tag>[A-Za-z_]\w*)(?P=mark)",
            *(f"(?P<block{number}>{opened})" for number, (opened, _) in enumerate(self.opens)),
            f"(?P<line>{self.line})", f"(?P<quote>{quotes})", r"(?P<brace>[{}()/])")), re.M | re.S)


_C_STRINGS = (('"""', True, True), ('"', False, True), ("'", False, True))
_JS_LINE = r"(?<!http:)(?<!https:)//"  # the `//` of a URL in JSX text starts no comment
_JS_STRINGS = (("`", True, True), ('"', False, True), ("'", False, True))
# By suffix. A language whose comments no entry reads (Groovy, whose /.../ strings may hold `//`) has none, and a
# name such a file holds is never said to be still named. Python, Go and Rust are read by the helpers beside this one.
SYNTAX = {
    **dict.fromkeys((".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts"),
                    _Syntax(_JS_LINE, strings=_JS_STRINGS, code=("${", "}"))),
    **dict.fromkeys((".vue", ".svelte", ".astro"),
                    _Syntax(_JS_LINE, ((r"/\*", r"\*/"), ("<!--", "-->")), strings=_JS_STRINGS, code=("${", "}"))),
    ".java": _Syntax("//", strings=_C_STRINGS),
    **dict.fromkeys((".kt", ".kts", ".scala"), _Syntax("//", nested=True, code=("${", "}"), strings=(
        ('"""', True, False), ('"', False, True), ("'", False, True)))),
    ".swift": _Syntax("//", nested=True, strings=(('"""', True, True), ('"', False, True)), code=("\\(", ")")),
    ".php": _Syntax(r"//[^\n]*?(?=\?>)|#(?!\[)[^\n]*?(?=\?>)|//|#(?!\[)", code=("{$", "}"), strings=(
        ('"', True, True), ("'", True, True)), heredoc=r"<<<[ \t]*", outside=r"(?:\A|\?>).*?(?:<\?(?:php\b|=)|\Z)"),
    # A `#` right after anything else is one of a pattern or a string: `/[^#]/`, `%q(a#b)`.
    ".rb": _Syntax(r"(?<![^\s;,)\]}])#(?!\{)", ((r"^=begin\b", r"^=end\b[^\n]*"), (r"^__END__$", r"\Z")),
                   strings=(('"', False, True), ("'", False, True), ("`", False, True)), code=("#{", "}"),
                   heredoc=r"<<[~-]?(?=['\"`A-Z_])"),
}


def _without_comments(text: str, syntax: _Syntax, js: bool) -> str:
    """`text` with its comments turned into spaces, its lines and strings
    kept: a `//` in a string starts no comment, code in one (`${...}`) is
    read as code, and a quote its line does not close (an apostrophe in JSX
    text) opens no string. In TS/JS a regular expression literal is stepped
    over by the runner's rule."""
    out, at, size = list(text), 0, len(text)
    # The strings whose code is being read, innermost last: [quote, how many brackets that code has open].
    inside: list[list] = []
    unclosed: set[str] = set()  # the heredoc tags no later line holds

    def string(quote: str, start: int) -> int:
        """Where to go on after the part of a string that starts at `start`."""
        across, ends = syntax.strings[quote]
        found = ends.search(text, start)
        while found is not None and not (kind := found.lastgroup):
            found = ends.search(text, found.end())
        if found is None:
            return size if across else start
        if kind == "code":
            inside.append([quote, 0])
        return start if kind == "line" else found.end()

    while at < size and (token := syntax.token.search(text, at)) is not None:
        start = token.start()
        if token["quote"]:
            at = string(token["quote"], token.end())
        elif token["brace"]:
            at, brace = token.end(), token["brace"]
            if brace == "/":
                end = _runner_rules()._js_regex_end(text, out, start) if js else None
                at = at if end is None else end + 1
            elif inside and brace in "({" and brace == syntax.code[0][-1]:
                inside[-1][1] += 1
            elif inside and brace == syntax.code[1]:
                inside[-1][1] -= 1
                if inside[-1][1] < 0:
                    at = string(inside.pop()[0], at)
        elif token["outside"] is not None:
            at = token.end()
        elif (tag := token["tag"]) is not None:
            closes = None if tag in unclosed else re.compile(rf"^[ \t]*{tag}\b", re.M).search(text, token.end())
            if closes is None:
                unclosed.add(tag)
            at = token.end() if closes is None else closes.end()
        else:
            block = next((n for n in range(len(syntax.opens)) if token[f"block{n}"] is not None), None)
            if block is None:
                end = token.end() if token.end() - start > 2 else text.find("\n", start)
                end = size if end < 0 else end
            else:
                end, depth, closes = token.end(), 1, syntax.blocks[block]
                while depth:
                    found = closes.search(text, end)
                    end = size if found is None else found.end()
                    depth = 0 if found is None else depth + (1 if syntax.nested and found["open"] else -1)
            out[start:end] = [char if char == "\n" else " " for char in text[start:end]]
            at = end
        at = max(at, start + 1)
    return "".join(out)


class _CitedText:
    """One text of a cited file, read for the uses of a library it holds.
    `rows` are its lines less the comments, `readable` False when nothing
    here tells its language's comments."""

    def __init__(self, file: str, text: str) -> None:
        rules, suffix = _import_rules(), Path(file).suffix
        self.language = next((language for language, suffixes in rules.LANGUAGE_EXTENSIONS.items()
                              if suffix in suffixes), None)
        self.records = rules.extract_records(self.language, text, file) if self.language else []
        self.lines = rules._lines(text)
        joined, self.readable = "\n".join(self.lines), True
        if self.language == "python":  # what a triple-quoted string holds goes too
            self.rows, quote = [], None
            for line in self.lines:
                code, quote = rules._py_code(line, quote)
                self.rows.append(code)
        elif self.language in ("go", "rust"):  # what any string holds goes too
            self.rows = _runner_rules()._blank(joined, self.language).split("\n")
        elif suffix in SYNTAX:
            self.rows = _without_comments(joined, SYNTAX[suffix], self.language == "js").split("\n")
        else:
            self.rows, self.readable = self.lines, False
        # The package or namespace a JVM or PHP file says it is part of.
        own = {"jvm": rules._JVM_PACKAGE, "php": PHP_NAMESPACE_RE}.get(self.language)
        own = own.search("\n".join(self.rows)) if own else None
        self.package = own["name"] if own else None
        # The rows of its import statements. A Rust path (`serde_json::to_string(...)`) counts as an import of its
        # crate and is a use.
        self.import_rows: set[int] = set()
        for number in {number for number, _, _ in self.records}:
            if self.language != "rust" or RUST_IMPORT_RE.match(self.rows[number - 1]):
                self.import_rows |= self._statement(number)
        # word -> the rows that hold it, so that a name is looked for on its own rows only
        self.words: dict[str, list[int]] = {}
        for number, row in enumerate(self.rows, 1):
            for word in set(WORD_RE.findall(row)):
                self.words.setdefault(word, []).append(number)
        self._imported: dict[tuple, set[int]] = {}
        self._brought: dict[tuple, set[str]] = {}

    def _statement(self, number: int) -> set[int]:
        """The rows of the import statement recorded at `number`: down to
        where its brackets close. A TS/JS one is recorded at its `from` or
        its call, so what follows is no part of it, and its rows go up from a
        `}` that starts that row to where it opens."""
        up = self.language == "js"
        if up and not self.rows[number - 1].lstrip().startswith("}"):
            return {number}
        depth, last = 0, number
        while True:
            row = self.rows[last - 1]
            depth += (sum(row.count(c) for c in "([{") - sum(row.count(c) for c in ")]}")) * (-1 if up else 1)
            if last == (1 if up else len(self.rows)) or (depth <= 0 and (up or not row.rstrip().endswith("\\"))):
                return set(range(min(number, last), max(number, last) + 1))
            last += -1 if up else 1

    def _wanted(self, names: tuple[str, ...]) -> set[str]:
        return {_import_rules()._key(self.language, name) for name in names} if self.language else set()

    def imported(self, names: tuple[str, ...]) -> set[int]:
        """The rows that import a library of these import names."""
        if names not in self._imported:
            wanted = self._wanted(names)
            self._imported[names] = {number for number, kind, value in self.records if kind == "module"
                                     and wanted.intersection(_import_rules().candidates(self.language, value))}
        return self._imported[names]

    def brought(self, names: tuple[str, ...]) -> set[str]:
        """The words that stand for the library in this file: those of its
        import statements and of its import names."""
        if names not in self._brought:
            rows = {row for number in self.imported(names) & self.import_rows for row in self._statement(number)}
            self._brought[names] = {word for text in (*(self.lines[row - 1] for row in rows), *names)
                                    for word in WORD_RE.findall(text)}
        return self._brought[names]

    def inside(self, names: tuple[str, ...]) -> bool:
        """True when the file's own package lies under one of the library's
        import names: what it imports there may be its own library."""
        return self.package is not None and bool(
            self._wanted(names).intersection(_import_rules().candidates(self.language, self.package)))

    def _found(self, name: str):
        """(row, its match there, what qualifies it) for each place that holds `name` as a whole word: the word before
        its `.` or `::`, "" when that is no word, None when nothing qualifies it."""
        words = WORD_RE.findall(name)
        whole = _whole(name)
        for number in min((self.words.get(word, []) for word in words), key=len) if words else []:
            row = self.rows[number - 1]
            for found in whole.finditer(row):
                start = found.start()
                qualified = QUALIFIED_RE.match(row[max(start - QUALIFIER_LENGTH, 0):start][::-1])
                yield number, found, (qualified["by"] or "")[::-1] if qualified else None

    def named(self, name: str, names: tuple[str, ...]) -> list[int]:
        """The rows that hold `name`: bare, or after a qualifier that stands
        for the library (`yaml.safe_load`, never `other.safe_load`)."""
        own = self.brought(names)
        return sorted({number for number, _, qualified in self._found(name) if qualified is None or qualified in own})

    def declares(self, name: str, names: tuple[str, ...]) -> bool:
        """True when a row declares `name` with a definition keyword or
        behind a modifier or, in Go, in a `const (`, `var (` or `type (`
        group. Of a dotted or a `::` name that is its last part, unless what
        stands before it is the library: a `func New` is no `uuid.New` where
        the file imports uuid."""
        *before, last = [part for part in re.split(r"\.|::", name) if part] or [name]
        if before and self.imported(names) and before[-1] in self.brought(names):
            return False
        keyword, group = _definition(last)
        return any(number not in self.import_rows and (
            keyword.search(self.rows[number - 1]) or number in self.go_groups and group.match(self.rows[number - 1]))
            for number in self.words.get(last, []))

    def may_declare(self, name: str) -> bool:
        """False when every row of a Python or TS/JS file that holds the last
        part of `name` only calls it (`x = name(`), takes it from something
        else (`lib.name(`) or imports it as it is, so that no rule can find
        it declared. The verifier reads the whole file for each name it is
        asked about."""
        for number, found, qualified in self._found(re.split(r"\.|::", name)[-1]):
            row, start, end = self.rows[number - 1], *found.span()
            before, after = row[max(start - 20, 0):start], row[end:end + QUALIFIER_LENGTH].lstrip()[:1]
            if qualified is not None:
                other = after in ("", *"(),.;")
            elif after == "(":
                other = CALLED_RE.search(before)
            else:
                other = number in self.import_rows and after in ("", *"),}") and not RENAMED_RE.search(before)
            if not other:
                return True
        return False

    @cached_property
    def go_groups(self) -> set[int]:
        """The rows right inside a Go `const (`, `var (` or `type (` group: no field of a struct, no code."""
        rows, depth = set(), None
        for number, row in enumerate(self.rows, 1) if self.language == "go" else ():
            if depth is None:
                depth = 0 if GO_GROUP_OPENS_RE.match(row) else None
                continue
            if depth == 0:
                if row.startswith(")"):
                    depth = None
                    continue
                rows.add(number)
            depth += sum(row.count(c) for c in "([{") - sum(row.count(c) for c in ")]}")
        return rows


@lru_cache(maxsize=None)
def _whole(name: str) -> re.Pattern:
    """`name` as a whole word; `a.b` also finds `a?.b`."""
    return re.compile(r"(?<![\w$])" + re.escape(name).replace(r"\.", r"\??\.") + r"(?![\w$])")


@lru_cache(maxsize=None)
def _definition(name: str) -> tuple[re.Pattern, re.Pattern]:
    return re.compile(DEFINITION.format(re.escape(name))), re.compile(GO_GROUP.format(re.escape(name)))


def _at_build(provenance: dict, roots: list[Path], files: set[str]) -> dict[str, bytes]:
    """Each of `files` git can read at the commit the map records: from the
    first of `roots` that holds the commit and the file. A stack's map gives
    one commit per repository, so each is looked for in the project's own.
    Nothing is fetched, and all the calls share one time limit. A map may
    hold edits no commit shows, so a name the file does not hold there
    proves nothing."""
    recorded = provenance.get("source_commit")
    commits = list(dict.fromkeys(
        commit.strip() for commit in (recorded.values() if isinstance(recorded, dict) else [recorded])
        if isinstance(commit, str) and COMMIT_RE.fullmatch(commit.strip())))
    held: dict[str, bytes] = {}
    ends = time.monotonic() + BLOB_TIMEOUT
    for root in roots if commits else ():
        found = _git_objects(root, "--batch-check", [f"{commit}^{{commit}}" for commit in commits], ends)
        for commit in (commit for commit, kind in zip(commits, found) if kind is not None):
            wanted = sorted(file for file in files if file not in held and "\n" not in file)
            blobs = _git_objects(root, "--batch", [f"{commit}:./{file}" for file in wanted], ends) if wanted else []
            held.update((file, blob) for file, blob in zip(wanted, blobs) if blob is not None)
    return held


def _git_objects(root: Path, mode: str, names: list[str], ends: float) -> list[bytes | None]:
    """What one `git cat-file <mode>` says of each object name: its content
    with `--batch`, an empty text with `--batch-check`, None for one it does
    not hold. All None when git does not run or is not done at `ends`."""
    try:
        done = subprocess.run(["git", "-C", str(root), "cat-file", mode], input="".join(f"{name}\n" for name in names)
                              .encode("utf-8", "surrogateescape"), capture_output=True, check=False, env=_git_env(),
                              timeout=max(ends - time.monotonic(), 0.01))
    except (OSError, subprocess.TimeoutExpired):
        return [None] * len(names)
    said: list[bytes | None] = []
    at, out = 0, done.stdout
    while at < len(out) and len(said) < len(names):
        end = out.find(b"\n", at)
        header, at = out[at:end], end + 1
        # `<object> <type> <size>`, else `<name> missing`, `<name> ambiguous`
        found = re.fullmatch(rb"[0-9a-f]{40,64} (\w+) (\d+)", header)
        if found is None:
            said.append(None)
        elif mode == "--batch-check":
            said.append(b"")
        else:
            size = int(found[2])
            said.append(out[at:at + size] if found[1] == b"blob" else None)
            at += size + 1
    return said + [None] * (len(names) - len(said))


class _Ownership:
    """Whether a file under `root` belongs to a library, by its path and by
    the manifests of the project: asked before its text is."""

    def __init__(self, root: Path) -> None:
        self.root, self.rules, self.counts = root, _file_rules(), _import_rules()
        lines = _verifier()
        self.installs = lines._VENDORED_SEGMENTS | self.rules._INSTALL_FOLDERS
        self.samples = self.rules._COPY_AND_SAMPLE_FOLDERS | lines.TEST_FOLDERS | lines.LOOKUP_WALK_FOLDERS
        self.recorded = lru_cache(None)(
            lambda folder, library: self.rules._recorded_files(folder, library, self.counts))
        self.copy = lru_cache(None)(self._copy)
        self.manifest = lru_cache(None)(self._manifest)
        self.names = lru_cache(None)(self._names)
        self.package = lru_cache(None)(self._package)

    def _names(self, library: str, file: str) -> tuple[tuple[str, ...], bool]:
        """(the names the file's language imports `library` by, True when they are no guess)."""
        language = next((key for key, suffixes in self.counts.LANGUAGE_EXTENSIONS.items()
                         if Path(file).suffix in suffixes), None)
        ecosystem = next((key for key, value in self.counts.ECOSYSTEM_LANGUAGE.items() if value == language), None)
        if ecosystem is None:
            return (), False
        names, resolution = self.counts.import_names(library, ecosystem, self.root)
        return tuple(names), resolution in ("exact", "mapped")

    def _manifests(self, file: str) -> tuple[str, ...]:
        """The files that name a package in the language of `file`, the first that names one deciding for its folder."""
        suffix = Path(file).suffix
        if suffix in PYTHON_FILES:
            return "pyproject.toml", "setup.cfg", "setup.py"
        if suffix in self.counts.LANGUAGE_EXTENSIONS["js"]:
            return ("package.json",)
        return {".go": ("go.mod",), ".rs": ("Cargo.toml",)}.get(suffix, ())

    def _package(self, path: Path) -> str | None:
        """The package the manifest at `path` names, or None. A setup.py is read as text, never run."""
        if path.name in ("package.json", "pyproject.toml"):
            return self.rules._package_name(path) if path.is_file() else None
        text = _regular_text(path)
        if text is None:
            return None
        if path.name == "Cargo.toml":
            import tomllib  # here, as configparser below: few runs meet such a file
            try:
                package = tomllib.loads(text).get("package")
            except (tomllib.TOMLDecodeError, RecursionError):
                return None
            name = package.get("name") if isinstance(package, dict) else None
            return name if isinstance(name, str) else None
        if path.name == "setup.cfg":
            import configparser
            config = configparser.RawConfigParser(strict=False)
            try:
                config.read_string(text)
            except configparser.Error:
                return None
            return config.get("metadata", "name", fallback=None) or None
        found = GO_MODULE_RE.search(text) if path.name == "go.mod" else SETUP_NAME_RE.search(
            re.split(r"\bsetup\s*\(", text, maxsplit=1)[-1])
        return found["name"] if found else None

    def _names_it(self, folder: PurePosixPath, manifest: str, library: str, file: str) -> bool:
        """True when the `manifest` in `folder` names `library`, or a Go
        module that has it as a package whose folder holds `file`."""
        package = self.package(self.root / folder / manifest)
        if not package:
            return False
        if manifest == "go.mod":
            inner = library.removeprefix(package)
            return library.startswith(package) and (not inner or inner.startswith("/")) and (
                not inner or PurePosixPath(file).is_relative_to(folder / inner[1:]))
        fold = {"package.json": str, "Cargo.toml": lambda name: name.replace("-", "_")}.get(
            manifest, self.counts._pep503)
        return fold(package) == fold(library)

    def _manifest(self, library: str, file: str) -> PurePosixPath | None:
        """The folder of the nearest manifest above `file` that names a package, when it names `library`."""
        for folder in PurePosixPath(file).parents:
            for manifest in self._manifests(file):
                if self.package(self.root / folder / manifest):
                    return folder if self._names_it(folder, manifest, library, file) else None
        return None

    @cached_property
    def packages(self) -> list[tuple[PurePosixPath, str]]:
        """(folder, manifest) of each manifest of the project, outside installs, samples and tests."""
        kinds = {"package.json", "pyproject.toml", "setup.cfg", "setup.py", "go.mod", "Cargo.toml"}
        skipped, held = self.installs | self.samples, []
        for folder, inner, files in os.walk(self.root):
            inner[:] = [name for name in inner if name.lower() not in skipped and not name.startswith(".")]
            below = PurePosixPath(Path(folder).relative_to(self.root).as_posix())
            held += [(below, name) for name in sorted(kinds.intersection(files))]
        return held

    def _copy(self, library: str, file: str) -> bool:
        """True when `file` lies in a folder that installs or vendors
        packages, where a stack records no use, is the library's own by the
        rule that labels a stack's records, or lies beside a file an install
        record of the library lists, which an upgrade may have dropped."""
        if self.installs.intersection(part.lower() for part in PurePosixPath(file).parent.parts):
            return True
        if self.rules._in_project_package(file, library, set(self.names(library, file)[0]), self.root, self.counts,
                                          _verifier()) \
                or self.rules._in_installed_copy(file, library, self.root, self.recorded):
            return True
        above = list(PurePosixPath(file).parents) if Path(file).suffix in PYTHON_FILES else []
        for at, folder in enumerate(above):
            beside = {os.path.normpath(self.root / inner).casefold() for inner in above[:at]}
            if beside and beside.intersection(map(os.path.dirname, self.recorded(self.root / folder, library))):
                return True
        return False

    def belongs(self, library: str, file: str, text: _CitedText | None) -> bool:
        """True when `file` belongs to `library`. A sample or a test of a
        package that imports it is a use of it like any other."""
        if self.copy(library, file):
            return True
        if not os.path.lexists(self.root / file):
            return any(manifest in self._manifests(file) and self._names_it(folder, manifest, library, file)
                       for folder, manifest in self.packages)
        folder = self.manifest(library, file)
        if folder is None:
            return False
        below = PurePosixPath(file).relative_to(folder).parent.parts
        sample = bool(self.samples.intersection(part.lower() for part in PurePosixPath(file).parent.parts)) or (
            self._manifests(file) == ("package.json",) and any(
                _verifier()._walk_skips_folder(part, True) for part in below[:1]))
        return not (sample and text is not None and text.imported(self.names(library, file)[0]))

    def like(self, library: str, file: str) -> bool:
        """True when `file` is, or lies in, a folder named as `library` is
        imported: a copy of it, or the project's own code named like it."""
        parts = PurePosixPath(file).with_suffix("").parts
        runs = [tuple(re.split(r"[./\\]|::", name)) for name in self.names(library, file)[0]]
        return any(parts[at:at + len(run)] == run for run in runs for at in range(len(parts)))


def _regular_text(path: Path) -> str | None:
    """The UTF-8 text of `path`, or None: a pipe, a device or a link to one is never opened."""
    try:
        return path.read_bytes().decode("utf-8-sig") if path.is_file() else None
    except (OSError, UnicodeDecodeError):
        return None


def _declared(keys: set[tuple[str, str, str]], records: dict[tuple[str, str, str], dict], root: Path,
              texts: dict[str, _CitedText | None], unread: set[str],
              ownership: _Ownership) -> set[tuple[str, str, str]]:
    """The `keys` whose file below `root` declares the name: by the
    verifier's `baseline_gaps` in a Python or TS/JS file, and by
    `_CitedText.declares` in any other and in one of `unread`."""
    keys = {key for key in keys if texts.get(key[2]) is not None}
    kinds = {key: _first(records[key], "type", "export_type") for key in keys}
    entries = [{"export_name": name, "source_file": file, "export_type": kinds[name, library, file]}
               for name, library, file in sorted(keys)
               # What needs no row of its own: a module, a default export, and a variant's base name.
               if texts[file].may_declare(name) or kinds[name, library, file] in ("module", "package")
               or name == "default" or _verifier().fold_base(name)]
    gaps, _ = _verifier().baseline_gaps({"entries": entries}, root, set(), {entry["source_file"] for entry in entries})
    held = {(gap["name"], gap["file"]) for gap in gaps}
    return {(name, library, file) for name, library, file in keys if (name, file) in held or (
        (file in unread or Path(file).suffix not in PYTHON_FILES + TSJS_SUFFIXES)
        and texts[file].declares(name, ownership.names(library, file)[0]))}


def _state_since(name: str, library: str, line: int | None, now: _CitedText, then: _CitedText,
                 names: tuple[str, ...]) -> tuple[str, int | None, str]:
    """(state, the line it is named on today, why) of a use the map's commit
    proves: `then` is the file there, `now` the one of today."""
    at, was = now.named(name, names), then.named(name, names)
    if not now.imported(names) and then.imported(names):
        return GONE, None, f"the file does not import {library}"
    if not at:
        return GONE, None, "the file no longer names it"
    if line not in then.import_rows and any(number not in then.import_rows for number in was):
        at = [number for number in at if number not in now.import_rows]
        if not at:
            return GONE, None, "only an import still names it"
    # A line that never named it moved nowhere.
    return NAMED, line if line in at or line not in was else _nearest(at, line), "still named in the file"


def _state_today(name: str, library: str, line: int | None, now: _CitedText, names: tuple[str, ...],
                 known: bool, read: bool) -> tuple[str, int | None, str]:
    """The same of a use only today's file can prove, by its import of the
    library. `known` is True when `names` are no guess, and `read` when git
    could read the file at the map's commit, which did not name it."""
    at, imported = now.named(name, names), now.imported(names)
    if not imported:
        if at:
            return UNCHECKED, None, f"the file names it, but no import of {library} was found there"
        return (GONE, None, f"the file does not import {library}") if known else (
            UNCHECKED, None, f"the file does not name it, nor an import known to be {library}")
    if not at:
        return UNCHECKED, None, "the file does not name it, " + (
            "nor did it at the map's commit" if read else "and the source at the map's commit cannot be read")
    if line in imported or line in now.import_rows and line in at:
        return NAMED, line, "still named in the file"  # the record cites the import: no call to compare its line with
    calls = [number for number in at if number not in now.import_rows]
    if not calls:
        return UNCHECKED, None, "only an import still names it"
    # A name the library's import brings is the library's. Any other may be the project's own `get`, now gone, while
    # `axios.get` is still called or `get` comes from another module: only the cited line can show a use of it.
    if re.split(r"\.|::", name)[0] not in now.brought(names) and (
            line not in at or FUNCTION_ROW_RE.search(now.rows[line - 1][:1000])
            or any(number in now.import_rows - imported for number in at)):
        return UNCHECKED, None, f"nothing shows whether the name the file holds is {library}'s or was the file's own"
    # Nothing shows whether the record cited the import or a call, so the nearest of both, a call before an import.
    return NAMED, line if line in at else _nearest(calls + at, line), "still named in the file"


def _nearest(rows: list[int], line: int | None) -> int:
    return rows[0] if line is None else min(rows, key=lambda number: abs(number - line))


def _uses(provenance: dict, source_root: Path, roots: list[Path], held: set[tuple[str, str]],
          unread: set[str]) -> tuple[list[dict], set[str]]:
    """(uses, project_files). `uses` holds every entry of a code-mode stack's
    map that something proves to be a use of its library in the project's
    own code, with what became of it, and every one nothing proves to be a
    use or a definition (`settled` false). `held` holds the (name, file) of
    each entry the snapshot already accounts for, and `unread` the files
    step 2 still has to read by eye, where only an import shows a use.
    `project_files` holds each file that no entry is compared in: its
    exports are the project's, no library's."""
    records = _stack_records(provenance)
    renamed = _provenance().extract_reexport_map(provenance)
    left = {key for key in records if (key[0], key[2]) not in held and (renamed.get(key[0]), key[2]) not in held}
    if not left:
        return [], set()
    ownership = _Ownership(source_root)

    def read(root: Path, files: set[str]) -> dict[str, _CitedText | None]:
        texts = {file: _regular_text(root / file) for file in files}
        return {file: None if text is None else _CitedText(file, text) for file, text in texts.items()}

    now = read(source_root, {file for _, _, file in left})
    left -= _declared(left, records, source_root, now, unread, ownership)
    left = {(name, library, file) for name, library, file in left if not ownership.belongs(library, file, now[file])}
    blobs = _at_build(provenance, roots, {file for _, _, file in left}) if left else {}
    with tempfile.TemporaryDirectory(prefix="skf-stack-uses-") as folder:
        for file, blob in blobs.items():
            (Path(folder) / file).parent.mkdir(parents=True, exist_ok=True)
            (Path(folder) / file).write_bytes(blob)
        then = read(Path(folder), set(blobs))
        left -= _declared(left, records, Path(folder), then, set(), ownership)

    uses = []
    for name, library, file in sorted(left):
        text, before, line = now[file], then.get(file), _line(records[name, library, file])
        names, known = ownership.names(library, file)
        # What the file imports proves a use, unless it may be the library's own package that imports its neighbours.
        ruled = file not in unread and Path(file).suffix in (*PYTHON_FILES, *_import_rules().LANGUAGE_EXTENSIONS["js"])
        own = any(at is not None and at.inside(names) for at in (text, before)) or (
            Path(file).suffix in (".rb", ".swift") and ownership.like(library, file))
        proven = not own and before is not None and bool(before.named(name, names)) and (
            ruled or bool(before.imported(names)))
        settled = proven or ruled or (not own and text is not None and bool(text.imported(names)))
        if not settled:
            state = UNCHECKED, None, f"nothing shows whether the file defines it or uses {library}"
        elif not (source_root / file).exists():
            state = GONE, None, "the file is gone"
        elif text is None:
            state = UNCHECKED, None, "the file cannot be read"
        elif proven:
            state = _state_since(name, library, line, text, before, names)
        else:
            state = _state_today(name, library, line, text, names, known, before is not None)
        if state[0] == GONE and not proven and ownership.like(library, file):
            state = UNCHECKED, None, f"{state[2]}, and nothing shows whether the file defined it or used {library}"
        elif state[0] == NAMED and not text.readable:
            state = UNCHECKED, None, "the file names it, but nothing here tells a comment from code in its language"
        uses.append({"name": name, "source_library": library, "file": file, "recorded_line": line, "state": state[0],
                     "line": state[1], "reason": state[2], "settled": settled})
    keys = {(use["name"], use["source_library"], use["file"]) for use in uses}
    compared = {file for name, file, entry in _map_entries(provenance)
                if (name, str(entry.get("source_library") or "").strip(), file) not in keys}
    return uses, {use["file"] for use in uses} - compared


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
    recipes = [r for r in runner.get("recipes") or [] if isinstance(r, dict)]
    cap_hits = [r.get("id") for r in recipes if r.get("truncated")]
    gaps = _extraction_gaps(runner, ordered) if ran else []
    unchecked: list[dict] = []
    uses: list[dict] = []
    variants: list[dict] = []
    same: list[dict] = []
    unsourced: list[dict] = []
    unseen: list[dict] = []
    if provenance is not None:
        statuses = {f["file"]: f["status"] for f in files}
        pinned = _Pinned(provenance, [source_root] + ([recorded_root] if recorded_root not in (None, source_root)
                                                      else []))
        variants, unproven = _variants(provenance, pinned, statuses, ordered)
        same = _same_declarations(provenance, pinned, source_root, variants, {
            (e["name"], e["file"]): e["signature"] for e in runner_exports if e["type"] == "function"})
        unsourced, unseen = _unsourced(provenance, pinned) if code_files else ([], [])
        listed = {(item["name"], item["file"]) for item in gaps + variants}
        baseline, unchecked = _baseline_gaps(provenance, source_root, statuses, ordered, listed)
        found = [g for g in baseline if _module_type(g)]
        lines = _module_lines(provenance, source_root, found)
        modules = [_module_export(g, lines.get((g["name"], g["file"]), 1)) for g in found]
        gaps += [g for g in baseline if not _module_type(g)]
        uses, project_files = _uses(provenance, source_root, pinned.roots, {
            (item["name"], item["file"]) for item in ordered + gaps + modules + variants},
            {file for file, status in statuses.items() if status in TO_READ})
        if uses:
            keys = {(use["name"], use["source_library"], use["file"]) for use in uses}
            cited = {(use["name"], use["file"]) for use in uses}
            unproven = [u for u in unproven if (u["name"], u["file"]) not in cited]
            unsettled = {(use["name"], use["file"]) for use in uses if not use["settled"]}
            unchecked = [u for u in unchecked if (u["name"], u["file"]) not in cited - unsettled]
            ordered = [e for e in ordered if e["file"] not in project_files]
            gaps = [g for g in gaps if g["file"] not in project_files]
            libraries = _provenance().source_library_by_file({"entries": [
                entry for name, file, entry in _map_entries(provenance)
                if (name, str(entry.get("source_library") or "").strip(), file) not in keys]})
            per_file = Counter(e["file"] for e in ordered)
            for record in ordered:
                record.pop("source_library", None)
                if record["file"] in libraries:
                    record["source_library"] = libraries[record["file"]]
            for entry in files:
                entry["exports"] = per_file[entry["file"]]
                if entry["file"] in project_files - {use["file"] for use in uses if not use["settled"]} \
                        and entry["status"] in ("extracted", *TO_READ):
                    entry.update(status=USE_CHECKED, issue=None, fallback=False)
            left = [use for use in uses if use["state"] == UNCHECKED]
            if left:
                warnings.append(f"{len(left)} record{'' if len(left) == 1 else 's'} of the stack's map could not be "
                                "checked (a use of a library or a definition), so step 3 lists "
                                f"{'it' if len(left) == 1 else 'them'} under Records Not Checked, neither gone nor "
                                "still named: "
                                + "; ".join(f"{use['name']} ({use['file']}: {use['reason']})" for use in left))
        if unproven:
            one = len(unproven) == 1
            warnings.append(f"{len(unproven)} map entr{'y' if one else 'ies'} may be another name of an export the "
                            f"snapshot holds, but the source at the map's commit does not prove it (the commit "
                            f"cannot be read, the skill was built from a local folder, or the file makes or passes "
                            f"on names it does not hold), so step 3 reports "
                            f"{'it' if one else 'them'} removed: "
                            + ", ".join(f"{u['name']} for {u['base']} ({u['file']})" for u in unproven))
        if modules:
            for record in modules:
                library = libraries.get(record["file"])
                if library is not None:
                    record["source_library"] = library
            ordered = _ordered(ordered + modules)
            per_file = Counter(e["file"] for e in ordered)
            for entry in files:
                entry["exports"] = per_file[entry["file"]]
        # step 3 reports an entry nothing settles as unchecked, never as removed
        removable = [u for u in unchecked if (u["name"], u["file"]) not in {(use["name"], use["file"]) for use in uses}]
        if removable:
            warnings.append(f"{len(removable)} map entr{'y' if len(removable) == 1 else 'ies'} the snapshot "
                            f"lacks that no rule can check (in a file neither Python nor TS/JS, a file the "
                            f"declaration lookup does not read, a dotted module name, or a class member its file "
                            f"neither declares nor proves gone), so step 3 may report "
                            f"{'it' if len(removable) == 1 else 'them'} removed: "
                            + ", ".join(f"{u['name']} ({u['file']})" for u in removable))
    if ran:
        fallback_files = [f["file"] for f in files if f["fallback"]]
    else:
        fallback_files = [] if tier.strip().lower() == "quick" else [AST_GREP_UNAVAILABLE]
    by_status = Counter(f["status"] for f in files)
    surface_state = _mark_public(ordered, runner, scope_type)
    return {
        "extraction_date": _run_date(date),
        "confidence_tier": tier,
        "source_root": root_text if root_text is not None else str(source_root),
        "bounded_scan": provenance is not None,
        "bounded_scan_source": "provenance-map" if provenance is not None else "source-tree-fallback",
        "runner_status": runner_status,
        "runner_errors": [e for e in runner.get("errors") or [] if isinstance(e, dict)],
        "files_scanned": len(scope),
        "complete": not any(by_status[status] for status in TO_READ),
        "files": files,
        "files_by_status": {status: by_status[status] for status in STATUSES} | (
            {USE_CHECKED: by_status[USE_CHECKED]} if by_status[USE_CHECKED] else {}),
        "ast_fallback_files": fallback_files,
        "extraction_gaps": gaps,
        "unchecked": unchecked,
        "variants": variants,
        "same_declarations": same,
        "unsourced": unsourced,
        "unseen_names": unseen,
        "found_in_several": [],
        "truncated": bool(runner.get("truncated")) or bool(cap_hits),
        "cap_hits": cap_hits,
        "outside_scope": _outside_scope(runner) if ran else [],
        "counts": _counts(ordered),
        "exports": ordered,
        "public_surface": surface_state,
        "relocations": [],
        **({"uses": [{key: use[key] for key in ("name", "source_library", "file", "recorded_line", "state", "line",
                                                "reason")} for use in uses]} if uses else {}),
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


def relocate(snapshot: dict, diff: dict, runner: dict) -> list[dict]:
    """Add to `snapshot` each export `runner` found under one of the
    `removed_names` of `diff` in a file outside the snapshot's scope; the
    exports added. A name whose entries all name no file takes the export
    that is the only one of its name: with more than one nothing says which
    it was, so they go to the snapshot's `found_in_several`."""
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
            added.append(record)
    if several:
        snapshot["found_in_several"] = several
    if added:
        snapshot["exports"] = _ordered(exports + added)
        snapshot["counts"] = _counts(snapshot["exports"])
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
            "public_surface": snapshot["public_surface"],
            **({"uses": dict(Counter(use["state"] for use in snapshot["uses"]))} if "uses" in snapshot else {}),
            "warnings": snapshot["warnings"]}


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
    added = relocate(snapshot, _read_object(Path(args.diff), "structural diff"),
                     _read_object(Path(args.extraction), "runner result"))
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
