# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml"]
# ///
"""SKF Extract Public API: one package's public surface, by parser or by recipe.

Four modes:

  --mode quick   (the default) A pure parser: takes one logical package (one
                 manifest, one or more entry-point files) and emits its
                 package name, version, description, public exports,
                 declared dependencies and (for Maven/Gradle) sub-modules.
                 The files come as a JSON payload on stdin, or by path with
                 --manifest-file and --entry-file, which the script reads
                 from disk (the caller stages them first: skf-github-fetch.py
                 raw fetches into a folder, or a local checkout), so a file's
                 text never passes through the model or a shell string.
                 --follow also reads the modules an `export *` chain passes
                 names on from, fetching them first with --repo, and
                 --resolve-version looks up a version the manifest does
                 not state, and --package-name picks the file it reads
                 the version from. Multi-module monorepos are caller-orchestrated:
                 invoke once per module, aggregate.
  --mode full    The ast-grep recipe runner (skf-create-skill and the
                 workflows that extract as it does): runs the recipes in
                 skills/bmod-skf/scripts/shared/data/ast-grep-recipes.yaml over a source tree
                 and emits every export with its exact file, line, name and
                 node kind, the export surface the package's entry points
                 declare, and the counts compile needs. See "Full mode" below.
  --mode entries The files quick mode reads for one package, found in the
                 repository's file listing with full mode's entry-point
                 rules, so no caller derives an entry file from a
                 distribution name or reads a manifest by eye. See "Entries
                 mode" below.
  --mode denominator
                 Full mode's counts and effective_denominator decision for
                 public names counted without its diff (by quick mode or by
                 eye), and its scope facts with no recipe run. See
                 "Denominator mode" below.

Quick mode
----------

Supported languages (the payload's `language`, or --language; first listed
is preferred):

  js, ts, javascript, typescript    package.json     index.{js,ts}, src/index.{js,ts}
  python                            pyproject.toml   __init__.py / setup.py / setup.cfg
  rust                              Cargo.toml       src/lib.rs
  go                                go.mod           top-level *.go
  java                              pom.xml          src/main/java/**/*.java
  kotlin                            build.gradle*    src/main/kotlin/**/*.kt
  swift                             Package.swift    Sources/<target>/*.swift

Top-level exports only, read from the entry files. Quick mode reads no other
file (--follow aside, below), so a name an entry file passes on from another
module without naming it is not an export here: a warning names each such
statement, and an `unlisted[]` record gives its file, line, statement,
specifier and `module_file`, so the caller can pass that module as a
--follow-file, or have --follow read it (a module_file), or read it by eye
(none). A warning also names
each statement below whose names the file holds in a form quick mode does
not read (an anonymous default export, a destructuring declaration, an
assignment inside a block).

  JavaScript / TypeScript  read with comments, strings and regular
      expressions blanked: column-0 `export` declarations (`const`, `let`
      and `var`, every declarator of the statement, `function`,
      `function*`, `async function`, `class`, `abstract class`,
      `interface`, `type`, `enum`, `const enum`, `namespace`, each may be
      `default` or `declare`), typed by keyword; `export { ... }` and
      `export type { ... }` lists (`re-export`); `export * as ns from`
      (`namespace`); `export default <name>` (the type of that local
      declaration, else `re-export`); TypeScript's `export = <value>`, read
      as `module.exports = <value>` is; and CommonJS: each `exports.<name> =`
      and `module.exports.<name> =` (each name of a chain such as tsc's
      `exports.a = exports.b = void 0`), the keys of a `module.exports =
      { ... }` object, and the one name of `module.exports = <name>`
      (`exports = module.exports = <name>` included), a named function or a
      named class (`function`, `class`, or the local declaration's type,
      else `variable`). Warned: `export * from`, `module.exports =
      require(...)`, a spread in the `module.exports` object, a
      `module.exports` or `export =` that is anonymous or an expression, an
      `export default` that is anonymous or an expression, an `export const`
      that destructures, and a `module.exports`, `exports` or
      `exports.<name>` assignment that does not open its line (in an `if`, a
      block or a function, so which one runs the file alone cannot tell).
      The same forms are read at the top level of a column-0 ambient
      `declare module '<name>' { ... }` block whose name is the package's
      own (the manifest's `name`), each statement without its indent, so a
      `.d.ts` that declares the package's API in such a block gives its
      names (`export = <name>` included, typed by the block's own
      declaration of it); a block that names another module (an
      augmentation) gives none, and with no manifest name a warning names
      each block.
  Python  with `__all__` (literal lists and tuples, however the module
      builds it, read as full mode reads it), every public name it lists,
      typed by what binds it in the file: `def` (async def included),
      `class`, `variable` (an assignment), `module` (`import x`),
      `re-export` (an import, or no binding in the file); a part that is no
      literal (another module's `__all__`) is warned. Without `__all__`, the
      public def, async def and class names, and the names imported from
      the package itself (`re-export`: `from .x import Y`, or, in an
      `__init__.py`, an absolute import that names the package by any
      trailing run of its folders: `storage`, `cloud.storage` or
      `acme.cloud.storage` for acme/cloud/storage/__init__.py); a star
      import from the package is warned. Imports under `if TYPE_CHECKING:`
      do not count. A module this Python cannot parse is read from its
      text, with a warning.
  Rust  column-0 unrestricted `pub` items, qualifiers included (`const`,
      `async`, `unsafe`, `extern "C"`: `pub const fn f` is the fn `f`),
      typed by item keyword; each `#[macro_export]` `macro_rules!` macro
      (`macro`); and each name a column-0 `pub use` brings in (`re-export`,
      under its alias when it has one); a glob `pub use x::*` is warned. An
      indented `pub` item is a method or sits in an inline module, not a
      top-level export.
  Go  capitalized top-level func, type, var and const names.
  Java  public classes, interfaces, enums and records, and the classes a
      Spring or Jakarta annotation marks.
  Kotlin  declarations not marked internal or private.
  Swift  public and open declarations.

Input: a JSON payload on stdin,

  {
    "language": "python",
    "manifest": {"path": "pyproject.toml", "content": "..."},
    "entries":  [{"path": "src/foo/__init__.py", "content": "...",
                  "followed": false}, ...],
    "mode":     "quick"
  }

or the files, read from disk (stdin is then never read):

  --mode quick --language <language> [--source-root <dir>]
      [--manifest-file <path>] [--entry-file <path>]... [--all-sources]
      [--entries-file <entries.json>] [--units-file <units.json> --unit <name>]
      [--follow-file <path>]... [--tree-file <listing>] [--fetch-list <file>]
      [--follow] [--resolve-version] [--repo <owner/repo> [--ref <ref>]]
      [--envelope-on-error]

or, for the source's version alone, the version file picked under
--source-root:

  --mode quick --language <language> --source-root <dir> --resolve-version
      --package-name <name> [--brief <skill-brief.yaml>]
      [--entry-file <path>]... [--envelope-on-error]

or no file at all:

  --mode quick --language <language> --empty-envelope <reason>

--empty-envelope prints the envelope of a package no file was read for:
the language lowercased, every list empty, each count 0, no package name,
version or description, and <reason> as its one warning.
--envelope-on-error prints that envelope, the error message as its one
warning, where a call with file inputs or --package-name fails (exit 1 or
2), so a caller that redirects stdout to a file never leaves it empty;
with --package-name it also holds `version_source`, `manifest_file` and
`rule`, each null, as a run that finds no version file does.

--all-sources (java, kotlin or swift, whose public declarations are public
in whatever file they sit, with --source-root) reads as entries, after any
--entry-file and each once, every file under --source-root (listed as full
mode lists a tree) that skf-detect-language.py scope-patterns includes for
the language over that listing and no exclude glob of it matches, in path
order: the package's sources less its tests, with no --entry-file per file.
A warning says when it finds none. Another mode or language, or no
--source-root, is an input error (exit 2).

--entries-file <file> (with --source-root, in place of --manifest-file and
--entry-file) reads the files entries mode's JSON names, its `manifest`
(null: none) and its `entry_files`, so no caller types a path the
repository chose. A caller that picks the files itself writes a JSON
object with the same two keys. With --repo, a listed file that is not
under --source-root (its fetch could not read it) is left out with a
warning; when that leaves none, and without --repo, it is an input error
(exit 2), as it is for --entry-file.

--units-file <file> --unit <name> (quick and full mode, with --source-root
the folder the units were found in) read the folder of one unit of Analyze
Source's units file (skf-disqualify-candidates.py units): its `path` under
--source-root stands for --source-root.

An entry with `followed` true (a --follow-file) is a module an `unlisted[]`
record named, read as an entry is, less a JS/TS `export default`, which
`export *` does not pass on.

--follow (with --tree-file and --source-root) reads those modules itself,
so no caller loops over the files: while `unlisted[]` names a module_file
not tried yet, at most 5 rounds, each one is read as one more --follow-file
and the files are parsed again, so an `export *` chain is read to its end.
With --repo, each is first fetched into --source-root at --ref (HEAD by
default) by skf-github-fetch.py, which reads it from
raw.githubusercontent.com and through gh only for a private repository;
without it, each is read where --source-root holds it (a local checkout).
A module that cannot be fetched or read stays in `unlisted[]`, and a
warning names it and why. The output then also lists `followed`, the
modules read this way, in the order they were read.

--resolve-version (with --source-root) looks up a version the manifest does
not state, in this order, and names where it came from in `version_source`:

  python  the `__version__` literal of an entry `__init__.py`, then of the
          `_version.py` beside it, then the `version=` literal of the
          setup.py beside the manifest (a dynamic version, `attr:` or
          `file:`, or a version setup.py computes)
  rust    the `[workspace.package] version` of the workspace root, the
          nearest Cargo.toml at or above the manifest's folder that holds
          a `[workspace]` table (`version.workspace = true`)
  any     the release tag: with --repo, skf-github-probe.py's tag listing
          at --ref (the newest tag whose name is a release version, X.Y.Z,
          at the default branch; the pinned tag itself at a tag; none at a
          branch or a commit); without, the tag `git describe --tags
          --abbrev=0` names in --source-root, when its name is a version

A file the lookups read is read under --source-root; with --repo and
--tree-file, one the listing holds is fetched there first, at --ref. A
version a file gives must start with a digit and be no placeholder (a
`workspace:` protocol, a semantic-release sentinel such as
`0.0.0-development`, a version whose every number is 0 such as `0.0.0`,
`0.0.0-dev` or `0.0.0.dev0`, or one such as `999.0.0` whose major is three
or more nines and every other number 0), and one a tag gives drops a
leading `v`. For JavaScript and TypeScript read
with --repo at the default branch, a manifest pre-release (`-alpha`,
`-beta`, `-rc`, `-next`, `-canary`) gives way to the newest release, with
a warning. When nothing gives a version, a warning says so. A version the
manifest or a version file states that holds a character SKF does not take in
a version (a space, a quote, a backtick, `$`, `\\`, `;`, `&`, `|`, `<`, `>`,
a parenthesis or a control character, as in pom.xml's `${revision}`) is not
used, and none is looked up in its place: `version` is null, with a
warning. White space around a version is dropped first.

--package-name <name> (with --resolve-version and --source-root, and no
--manifest-file) picks the version file under --source-root itself, so no
caller chooses which manifest names the version, and reads it as
--manifest-file would:

  python  pyproject.toml, else setup.py, else setup.cfg, at the root
  rust    the root Cargo.toml
  js, ts  among the package.json files skf-scan-manifests.py's
          find_manifests lists (excluded and hidden folders left out), the
          one whose `name` is <name> or gives it as a skill name
          (skf-skill-inventory.py's _manifest_skill_name), whole or without
          its `@scope/` (`@acme/foo` matches `acme-foo` and `foo`), else,
          with --brief, that of the package that holds the brief's files,
          else the first of these that states a version SKF can use: the
          root one when it is not `private`, one with a `bin` field that is
          not private, the root one, one with a `bin` field; when none
          does, one with a `bin` field (one that is not private first),
          else the root one. A tie goes to the shallowest, then to path
          order

--brief <skill-brief.yaml> (with --package-name; JavaScript and TypeScript
only) tells which packages hold the skill's files. Only a public package
counts, one with a `name` that is not `private`: for each JavaScript or
TypeScript file the brief's scope takes, the nearest one above it that
states a version SKF can use; when none does, the nearest package.json
above the nearest public one that does, such as a private root. A file with
no public package above it says nothing, and a package in a folder named
build, out, target, vendor or dist is not seen. When all of them state the
same version, it is the skill's, and when none states one, no other
package's stands in for it (`rule` is `scope` either way); otherwise they
decide nothing. Of several packages <name> fits, the first of them is
picked, else the first that is the nearest one above such a file. When the
brief covers a public package and the version picked is not one of theirs, a
warning says so; a brief that cannot be read is a warning too, and the
version is picked as without it.

The output then also holds `manifest_file`, the file picked (relative to
--source-root, with `/`), and `rule`: `name`, `scope`, `bin` or `root`. With
no file (another language, or none of them present) both are null, the release tag
is not looked up, and `version` is null with a warning. stdin is never
read.

With --source-root, each Python, JavaScript and TypeScript export also
carries `defined_in`: the file that defines it, traced as full mode traces
an entry point (through each import, re-export, `export *` and star import
to the end of its chain, a cycle cut), so a name an entry file only passes
on names its own module. It reads only files under --source-root (the
files full mode lists there, never the --tree-file listing) and needs no
ast-grep: Python with full mode's module reader, JavaScript and TypeScript
from each module's text as quick mode reads an entry file. It is null when
the trace finds no file, as for a name passed on from another package or a
module --source-root does not hold. `source_file` stays the file read.

Each path is relative to --source-root, the folder the files were staged in
laid out like the repository (or a local checkout), else to the current
folder, and is the `path` the output names (`source_file`), written with
`/`. A path under --source-root may not be absolute or lead outside it. A
file's text is read as UTF-8 (a byte order mark dropped, an invalid byte
replaced), so a quote or an apostrophe in it reaches the parser as it is.
An entry named twice is read once (a file both an --entry-file and a
--follow-file is an entry). Without --manifest-file the package metadata is
empty, as for a payload whose manifest `content` is empty. A python
manifest is read by its name: setup.py and setup.cfg by their own parsers,
any other as pyproject.toml.

Output JSON shape (stdout):

  {
    "language":    "python",
    "package_name": "foo",
    "version":      "1.2.3",                      (the manifest's literal
                                                   version, else null: a
                                                   go.mod, a dynamic or
                                                   workspace-inherited one,
                                                   a placeholder, one with
                                                   a character a shell
                                                   acts on; with
                                                   --resolve-version, the
                                                   one it looked up)
    "version_source": "manifest" | "file:<path>" | "tag:<tag>" | null,
                                                  (--resolve-version only)
    "description":  "...",
    "exports":      [{"name": "Bar", "type": "class", "source_file": "...",
                      "defined_in": "..."}, ...],      (defined_in: Python,
                                                   JS and TS, with
                                                   --source-root)
    "export_count": 12,                           (the distinct names of
                                                   `exports`: a name two
                                                   files export counts once;
                                                   for java, kotlin and
                                                   swift, whose public
                                                   declarations are public
                                                   in whatever file they
                                                   sit, every export, as
                                                   skf-check-unit-records.py
                                                   from-extract counts them)
    "dependencies": ["requests", "pydantic", ...],
    "dependency_count": 2,                        (the length of
                                                   `dependencies`)
    "modules":      ["server", "client"],         (Maven/Gradle only)
    "module_folders": ["server", "client"],       (each module's folder in
                                                   the repository)
    "extra":        {"group_id": "com.example"}, (Maven only)
    "warnings":     ["..."],                       (parse failures, fallbacks)
    "unlisted":     [{"file", "line", "statement", "specifier",
                      "module_file"}, ...],
    "followed":     ["src/core.ts", ...],              (--follow only)
    "reexport_files": ["src/core.ts", ...],       (the files the entry
                                                   files pass names on
                                                   from: each export's
                                                   defined_in, else, for a
                                                   name passed on, the
                                                   file the same trace
                                                   reaches over --source-root
                                                   and the --tree-file
                                                   listing, each
                                                   `followed` module and
                                                   each `unlisted`
                                                   module_file, less
                                                   the --entry-file files,
                                                   sorted; [] without
                                                   --source-root and for
                                                   a language with no
                                                   defined_in)
    "manifest_file": "packages/foo/package.json",     (--package-name only;
    "rule":          "name" | "scope" | "bin" | "root"
                                                   both null with no file)
  }

`unlisted` holds one record per statement whose names come from a module
quick mode did not read: `export * from`, `module.exports = require(...)`
(and such an assignment in a block), a spread in the `module.exports`
object, a Python star import from the package and a Rust `pub use x::*`.
`module_file` is the file of the listing (--tree-file, or a payload's
`tree`) that module is, found as full mode finds it (resolve_js_module, a
NodeNext `./x.js` naming x.ts, and _py_module_file); null without a
listing, and for a package import, a spread, a Rust glob, a module the
listing does not hold or an absolute star import of the package's own
that a followed Python module other than an __init__.py holds, which
--follow does not read. A statement whose module_file is already an entry
file is left out, with its warning: its names are read. --fetch-list
writes each module_file still to read, one per line, so a caller fetches
them, passes them as more --follow-file and runs again until the list is
empty, which --follow does itself. `module_folders` gives each of
`modules` as a folder of the repository: the manifest's folder joined with
the module (a Gradle `core:api` read as `core/api`).

Exit codes (quick):

  0    success
  1    payload-level error (a language quick mode does not parse)
  2    input error: stdin, argparse or JSON-decode error, --language missing
       or given twice with the file inputs, a --manifest-file, --entry-file
       or --follow-file that cannot be read or leads outside --source-root,
       an --entries-file or a --units-file that is not the JSON it takes, an
       --entries-file that names no file it can read, a --unit the units file
       does not list once,
       a --tree-file that cannot be read or a --fetch-list that cannot be
       written, --follow without --tree-file and --source-root,
       --resolve-version without --source-root, --repo or --ref without
       --follow or --resolve-version (--ref without --repo), a --repo or
       --ref skf-github-fetch.py does not accept, or --package-name in
       another mode, empty, with --manifest-file, or without
       --resolve-version and --source-root. A module --follow could
       not read, and a version --resolve-version could not find, change no
       exit code.

  --empty-envelope exits 0; --envelope-on-error keeps exit 1 and the exit 2
  of a file input it cannot read (with --package-name, of a --source-root
  that is not a folder) and prints the empty envelope on stdout (a usage
  error still prints nothing).

Entries mode
------------

  --mode entries --language <language> --tree-file <listing>
      --source-root <dir> [--scope <folder>] [--fetch-list <file>]

The entry files of the one package at --scope (the repository root
without it), read from the listing (skf-github-probe.py tree output, or any
listing skf-detect-language.py's --tree-file reads). The package's manifest
is read from --source-root, the folder it was fetched into (a folder not
made yet holds none):

  js, ts       the files its package.json exports map, else its
               types/module/main/browser fields, name (a build output not
               committed mapped back to its source: dist/index.js ->
               src/index.ts), else index.* or src/index.* (_js_entries),
               else the CommonJS module a main with no extension names (a
               file that is not there yet is named whatever it holds)
  python       the top __init__.py of each package among its .py files
               (_py_entries), less those under a top folder named test*,
               docs, examples or benchmarks, the one whose folder is the
               manifest name as Python imports it preferred; with no
               package, <name>.py or src/<name>.py (a single-module
               package such as six). The name is the first one the
               manifests give, read in the order pyproject.toml ([project]
               or [tool.poetry]), setup.py, setup.cfg ([metadata]), and
               `manifest` is the one that gave it (else the first listed)
  rust         the crate root, `[lib] path` else src/lib.rs (_rust_entries)
  go           the .go files directly in the folder, less *_test.go
  java         src/main/java/<groupId as a path>/*.java (the pom's groupId,
               else its parent's)
  kotlin       src/main/kotlin/**/*.kt

Go, Java and Kotlin read the first 5 files in path order, and no language
more than 25. Output (stdout):

  {
    "mode":        "entries",
    "language":    "python",
    "scope":       "." | "<folder>",
    "manifest":    "<path in the listing>" | null,
    "entry_files": ["src/PIL/__init__.py", ...],
    "unresolved":  [{"package", "subpath", "targets"}, ...],
    "warnings":    ["..."]
  }

`manifest` is the manifest the language reads at the folder (null when the
listing has none), `unresolved` names what no listed file answered (a
package.json target, or the paths tried), and --fetch-list writes
`entry_files` one per line. A language quick mode parses but has no rule
here (swift) gives no entry file and a warning.

Exit codes (entries): 0 (an empty `entry_files` included); 1 for a language
quick mode does not parse; 2 for an input error (a --tree-file that cannot
be read, a --source-root that is a file, a --fetch-list that cannot be
written, a flag of another mode).

Full mode
---------

  --mode full --source-root <dir>
      [--brief <skill-brief.yaml>] [--include GLOB]... [--exclude GLOB]...
      [--tier-a-include GLOB]... [--scope-type TYPE] [--language LANG]...
      [--files-from <file> [--default-brief <skill-brief.yaml>]]
      [--recipe-set standard|component-library]
      [--units-file <units.json> --unit <name>]
      [--tier Quick|Forge|Forge+|Deep] [--head-cap N] [--recipes <file>]
      [--commonjs] [--timeout <seconds>] [-o <out.json>
      [--print tier-a-candidates|public-files]]

--print, with -o, prints one file set on stdout once the JSON is written,
one path per line (its --help gives each set's rule), so no caller filters
the JSON by hand.

Which files. The files under --source-root are those git lists there
(tracked, and untracked but not ignored), or every file when it is not in
a git work tree, leaving out hidden entries and symbolic links: the files
ast-grep itself would walk. With --files-from (paths relative to
--source-root: a JSON list when the whole file is one, else one path per
line, so a first path such as `[slug]/page.tsx` is read as a path) only
the files it names are read, and a named file that is missing, or whose
language has no recipe, is listed in `file_issues`. Such a list is no
brief: --default-brief gives the one whose scope says whether a listed
default counts ("A listed default" below), and leaves out no file. A file is in scope when an include glob matches it (every
file when there is none) and no exclude glob does, and when its language
is one the recipes read (python, typescript, tsx, javascript, rust, go and
.vue files) and --language allows it. Globs follow
skf-resolve-authoritative-files.py's rules: `**` spans any number of path
segments, none included, and `*` and `?` stay inside one, so `src/**/*.ts`
matches `src/index.ts` and `**/test_*` matches a top-level `test_x.py`. An
include glob that matches no file (a brief written for an older layout,
say) is named in `warnings` and listed in `scope.unmatched_include`. A
scope.tier_a_include glob is matched against the whole tree under
--source-root, regardless of --files-from and before the excludes: one
that matches no file is named in `warnings` too and listed in
`scope.unmatched_tier_a_include`, and, when scope.include has a glob, one
that matches only files no scope.include glob matches is named in
`warnings`.

--brief supplies scope.include, scope.exclude, scope.tier_a_include,
scope.type and language; --include, --exclude, --tier-a-include,
--scope-type and --language replace the brief's value when given.
--language takes a language family (`typescript`, `javascript`, `ts`,
`js`, `tsx` and `vue` all select .ts, .tsx, .js and .vue files; `python`,
`rust`, `go`).

Which recipes. --recipe-set picks the recipes whose metadata.sets lists it:
`component-library` when the scope type is component-library, else
`standard`. Each recipe runs in the languages its metadata.languages
lists. A Python or Rust match whose name starts with `_` is never an
export, nor public anywhere below: Python's by the Source API Surface
Definition's rule, Rust's because a `_` item is hidden or unnamed (a
`#[doc(hidden)] pub mod __private`, which the runner cannot read, or a
`pub const _`); a TS/JS `_` name is an export like any other. --head-cap
keeps at most N matches of each recipe, in file and line order (0: no
cap); without it the cap is 200, or at Forge+ and Deep tiers 500 for a
full-library scope and 300 for a component-library one. `truncated` is
true when a recipe had more.

Merging. The matches of one name in one file become one export, at the
first line that names it (overload signatures, and a definition in both
branches of an `if`, repeat a name). When several recipes match that line,
the export records the one no other of them lists under
metadata.prefer_over, else the first in the recipe file. Its `source_line`
is the line of `$NAME` (a decorator or an `export` line can come first),
`signature_line` the whole source line holding it (the full list line for
a list item), `signature` the declaration that line opens on one line (the
lines after it joined while a ( or [ it opens is still open, each without
its line comment, and a trailing comma before the closing bracket dropped,
so a parameter list a formatter split one per line reads as its one-line
form; at most 40 lines; otherwise `signature_line`; a line of more than
10,000 characters, as a bundler writes one, is cut in each of these fields
to its first 1,000 and what stands around the name, and then ends in
`[... a line of <n> characters, sha256 <16 digits>]`, the hash of the line
less its spacing and quote characters; a record whose `signature` is cut has
`signature_cut`: read no part of a declaration back out of it, but take
`params` and `return_type`), `ast_node_type` the
kind the recipe declares, and
`export_type` its metadata.export_type (for a list, the declaration
keyword before the name picks one). A function (export_type `function`)
also gets `params`, each parameter read from the uncut `signature` as {name, type,
default, optional} (Python's through its own parser, with its
parameter-kind markers where the def writes them, each a parameter of
that name with no type or default and not optional: `/` after the
positional-only parameters, and a bare `*` before the keyword-only ones
when no `*args` comes first; a rest or variadic parameter, `...rest`,
`*args`, `**kwargs` or Go's `...T`, is optional, and a Go name shares the
type written after it), and `return_type`, the type the declaration
states, null when it states none (the type alone: the body a one-line
function writes after it, `void {}` or `u8 { 1 }`, is no part of it,
while a TypeScript object type, a Go `struct{}` or `interface{}` is). A
function the declaration makes async
(a Python `async def`, a JS/TS `async function` or a const bound to an
`async` arrow or function, unless the const's type annotation gives a
type parameter a default, a Rust `async fn`) also gets `async: true`;
any other export has no `async` key. Both are null for any
other export, and for a signature the reader does not parse (one cut at
the line cap, say), which the caller then reads by eye. An item of a local `export { ... }`
list takes instead the type of the top-level binding it names in its file:
what the recipes record for that declaration exported in place (a const
bound to an arrow function or a function expression is a function), or
`re-export` for an import. When that binding is declared in the file (not
an import or a destructured name), the item also gets `declaration_line`
and `declaration_signature_line`, its `$NAME` line and the source line
holding it (an overload set's first signature); its `source_line`,
`signature_line` and `citation` stay at the list.

Entry points. The export surface each package declares: every subpath of a
package.json `exports` map (committed .d.ts/.d.mts targets outside src/
included, a build output mapped back to its source when the target is not
committed, a pattern subpath's `*` matched against the tree, one entry per
file, less the subpaths a `null` target takes out), else its
types/module/main fields, else index.* or src/index.*; a Python package's
top __init__.py (its __all__ when it has one and every part of it is a
string literal, else the public names it defines or imports from the
package (relatively, or by its name, a namespace package's in full or in
part), and those its star imports give; for `__all__ = _target.__all__
+ ["X"]`, X and the names read the second way, as its literal part alone
would miss _target's); a
crate's lib.rs (its `pub use` items, globs included, and column-0
unrestricted `pub` items); a Go package's capitalized top-level names
outside _test.go, package main and internal/ folders. Each entry point is
`in_scope` when it is one of the files in scope (a warning names each
JS/TS one that is not). Chains are followed to the end, a cycle cut: an
`export *`, a star import or a glob passes on what its module exports,
that module's own chains included; a re-exported name is traced through
each re-export, import and glob between to the file that defines it (a
default export to the name it declares). A Python package's explicit
binding of a name (an import, or a def or class in its __init__.py)
comes before its submodule: `from .x import y` imports the y
x/__init__.py binds, and the submodule x/y.py only when x/__init__.py
binds no y or binds the submodule itself (`from . import y`, `from
pkg.x import y`); a y x/__init__.py binds only through a star import
(`from .impl import *`) is still read as the submodule x/y.py. A
namespace (`export * as ns`, a Python submodule, a Rust `pub mod`)
lists in `members` the names its module passes on, which users reach as
`pkg.ns.name`, each traced to the file that defines it as a public name
is, and in place of a namespace among them its members (each module once,
so a cycle is cut); `members` is null when the trace cannot read the
module (a JavaScript target no file here holds, a Rust inline or
`#[path]` module), and a nested one the trace cannot read is a member
itself. A member re-exported from another package has no file, is no
gap when a recipe found its name, marks its name public, and, unlike the
same form in an entry point, adds no `unresolved` item. What a namespace
makes reachable is not internal: the names its module passes on, the
modules among them in turn, and for Rust every recipe match in the crate
root and in each module file a `pub mod` or `pub use` of a reachable
module names.
A chain the trace cannot follow (a module no file here holds, a `#[path]`
module) is listed in `unresolved`. What may give public names this list
leaves out is named in `warnings`, at its file and line, in these places
alone. In a Python entry point, and in each module its star imports lead
to: `__getattr__` (in such a module only beside an `__all__` the trace
cannot read whole) and an absolute star import that names no file the
trace finds; neither in a module whose `__all__` it reads whole, nor in a
submodule. In JS/TS: an `export *` that names no file the trace finds, in
a module a namespace passes names on from; and an `export default` with no
name of its own at the start of a line of an entry point, when no file of
the same subpath names its default (the first one, and how many there
are). A source file outside the scope that the trace needs and cannot
read as UTF-8 is named there too, without a line. The diff against the
recipe inventory, one language family at a time (JavaScript/TypeScript,
Python, Rust, Go): `public` (the entry points' names, each at the file and line the first
entry point naming it gives, in path order, a JS/TS entry point's own and
named exports all coming before any `export *`, unless that file is out
of scope, or it gives none, and another entry point gives a file in
scope, other than through a star or glob its own export of the name
shadows),
`other_definitions` (each other definition of a public name in a file in
scope, one row per file and `local` name: the file and line an entry
point gives, never a namespace nor one beside a public row that is a
namespace, nor a star or glob through which an entry point passes on a
name it already exports (its own export shadows it), while two exports
of the name by one entry point, such as Rust `pub use` items a `cfg`
gates, are both kept; in every language family, so a name each
framework package of a monorepo defines keeps
each package's file, while a gap and an outside_scope row still go by
name, from `public` alone),
`internal` (names the recipes found that no entry point exports or makes
reachable), `extraction_gaps` (names an entry point exports that no
recipe found, defined in a file in scope or in none the trace reached:
read them by eye) and `outside_scope` (names an entry point exports that
a file out of scope defines, even when a recipe found the name in another
file, which is another definition: widen scope.include to document
them). A namespace with `members` is diffed as its members: each is found
when a recipe found its name, or its `local` one, in its file (one with
no file by its name alone, as a public name is), and has no row of its
own when a public name (or another namespace's member) has its name and
file; a member's own outside_scope row names its namespace (`namespace`),
of several that pass it on the one of its own name when there is one,
else the first the entry points declare; one with null `members`, and a
member that is such a module, is no gap.
In a family with no entry point, or only empty ones, every name the
recipes found is public. A JS/TS module exports, besides the names the
recipes match, those its column-0 `export` statements declare in a form
no recipe matches, read from its text: `export let`, `export declare
const`, `export namespace`, and each name a destructuring pattern that
opens an `export const`, `let` or `var` statement binds (`export const
{ a, b: c } = obj` exports a and c), at the line the name is on. Such a
name that an entry point exports, or passes on through `export *`, is
public and, no recipe having found it, an `extraction_gaps` row
(`outside_scope`, in a file out of scope) at that line. A pattern after
the statement's first declarator (`export const a = 1, { b } = o`), or
one the reader cannot read (one that does not close, or a default
holding a template literal over several lines), binds nothing here and
no warning names it: read it by eye.

A listed default. ast-grep's JavaScript grammar reads the word `default` in
an export list (`export { f as default }`, `export { default } from
'./f.js'`) as a keyword, so in a .js, .mjs, .cjs or .jsx file all of the
above leaves that default out. It stays so, and one thing is added to it:
when no entry point gives a `default`, the one an entry point names in its
own list is public too, traced to the file that defines it. Every other
name keeps the file, line and count it has without it, a default passed on
by another name (`export { default as Button } from`) keeps the file that
lists it, with no line, as before, and a list in any other file is not
reported. The default is added only when the brief covers the file that
lists it and the one that defines it, and its name counts there (in tier A,
when one is given); the first such entry point gives it, and the others' are its `other_definitions`.
None is added when an entry point gives a whole module (`import * as all`, then `export { all as
default }`), which is many names, nor for a component library (by recipe
set or scope type). With --files-from, --default-brief is that brief, and
with none, or one that cannot be read (a warning), every file is covered.
When an entry point lists one and it is left out for the brief, for a whole
module or because no file here gives it, `entry_points.default_left_out` says so.
It gives way to CommonJS names: a run that finds nothing else adds it only
when the CommonJS modules give no name, and with --commonjs when that
found none. Where no entry point gives another name it is the only public
one, in place of every export found. Its record's `ast_recipe` is
`skf-listed-default`, and the rows it gives in `public`,
`other_definitions`, `extraction_gaps` and `outside_scope` hold `listed_default: true`. An export it stands for
stays in `internal` under its own name, so Test Skill still compares a signature documented under that name.

CommonJS. The runner reads ES module exports. With --commonjs, a run
that found no export at all (no entry point's name and no record, in any
language, and no `errors` item) also reads the CommonJS modules of its
JS/TS entry points, and `entry_points.commonjs` says whether it did; any
other run with the flag, and every run without it, is the one the
recipes and the entry points give, and nothing in it lists a name only a
CommonJS module exports. Test Skill passes the flag, for a run it would
stop with no export, and so does the drift sentinel
(skf-drift-sentinel.py), for two versions one of which gives no public
name. One warning apart: a run that gives public names and read no
CommonJS module names up to five names that the CommonJS file of a
package's main entry point gives and the public names lack. In a package with no `exports` map the .js
entry point is then the file Node loads: `main`, with no extension or as
a folder too, else index.js, before a conventional index file and
`browser`. The reader runs the module's top-level statements in order,
without running the code: `exports.<name> =`, `module.exports.<name> =`,
`module.exports = <value>`, `delete`, an `Object.defineProperty(exports,
'<name>', ...)` with a value or a getter that returns a name, and the
same on any name of the exported value (`const api = module.exports =
{}`, then `api.<name> =`), so a later statement takes away what an
earlier one gave. The value of `module.exports` gives the keys of an
object literal, or of a variable that holds one; the name of a function
or a class, and the members set on it; and, for a top-level
`require('./x')`, x's names (`via` `star`). A name whose value a
`require` gives is traced to the declaration x gives it (`re-export`).
`export = <name>` in a `.d.ts` (or in the `declare module` block that
names the package) gives a function or a class, the value members of a
namespace and those of an object type, never a variable's own name, nor
the `_exports` tsc writes. A `.d.ts` entry point's names come before its
.js file's. The one function or class a module exports is one public
name, which its entry point carries as `one_export`: its second name
(`module.exports.default = f`, or its name in the .js file beside a
`.d.ts`) is an `other_definitions` row, and so is the package's own name
in camel case, without its scope, for the module the package's name loads
(split2's `module.exports = function split() {}` is `split2` to its
user). Its `members` are the module's names as a skill may write them,
`split2.<name>`, less each one the file that declares the value shows on its
instances too: a method or field of its class, a name set on `this`,
`X.prototype.<name> =` or a key of `X.prototype = {...}`. A member they
inherit or get in any other way (`Object.assign`, `Object.defineProperty`,
another name for the prototype, a quoted key) is not seen, so it stays. Its
`class_members` are the ones that file shows there, and the static ones of
the class body, written the same way. A module with a `default` and no such
value carries `default` as its `one_export`, since whoever imports it names it
too, and the package's own name alone gives it `members`, unless
`module.exports` is that value too: `exports.default = F` puts none of the
module's names on F. The package's own name tells them apart (`semver.inc`
from `SemVer.inc`), so it keeps them all, unless the source gives the value
that name too. A name a
`require` passes on has one record, at its declaration; the module that
renames it (`exports.loose = require('./eq').eq`), or passes on a name
with no declaration to record, has the `re-export` record of it. A
record's `ast_recipe` is `skf-commonjs`, which is no recipe of
`recipes[]`. It is T1 when ast-grep found the function, class or
variable of that name at its line; a key, a member or a name given
another declaration is read from the text, so it is T1-low, cited
`[SRC:]`, with a null `ast_node_type` (the last has that declaration's
kind, signature, `declaration_line` and `declaration_signature_line`),
as is every record of a file with a line over 5,000 characters. The
reader runs none of the code, so a name set at run time or by another
module may be missing, with or without a warning. `warnings` names the
first use of `exports`, `module.exports` or the exported value it saw in
a file and did not read, and how many there are. A use that only reads a
member, calls the value, compares it or asks its type is none; one that
may set a name or take one away is: the value passed to a call, returned
or held where the reader cannot follow it, a member set in a function, a
block or a condition, `delete`, `exports[...] =`, a pattern, a spread, a
computed key, and a bare `require('./x');` beside a value the module
passes on. It also names a function or class the file gives no name for
(with the `.d.ts` beside it whose `export =` does), a value it cannot
read, a module it cannot follow (in `unresolved` too, named `*`), and an
entry point that gives no name at all.

Counts. `exports_public_api` counts the public names (the package's whole
public API, `outside_scope` names included), each distinct name and file
`public` gives once (`other_definitions` adds none): a namespace with
`members` counts as its members (none for an empty list, and a member
that is also a public name, or another namespace's member, once), one
with null `members` as one. `exports_internal` counts the internal names.
`effective_denominator` counts those public names with a definition file
(the `public` row's, or one of its `other_definitions`') that matches
scope.include (any file when it has no glob), scope.tier_a_include when
given, and no scope.exclude glob: each name once, however many in-scope
files define it, so a type counts once whatever its methods, a barrel
that only re-exports adds nothing of its own, and a name the entry points
pass on from two files (two packages' entry points that each define it,
or a namespace member named like another public name, or like another
namespace's member, at another file) or in two languages counts once,
when any one of its files matches, as Test Skill's sets count it. A tier
A list that counts no public name (each glob matches no file, or only
files scope.exclude drops, that scope.include leaves out or that define
no public name) narrows nothing on a run that counted a public name and
read every file (no `errors` item): the count falls back to scope.include
(else every file), with a warning.
`arms` gives compile's effective_denominator arms:
(a) `monorepo` from skf-detect-workspaces.py over the tree the brief
keeps (its scoped_tree: a member counts only through the files no
scope.exclude glob matches, so excluding its sources drops it, excluding
only its manifest does not, root manifests always stay, and a workspace
with no member left is none), (b) `specific_modules`
(scope type specific-modules on a repository that is not a monorepo) and
(c) `multi_subpath_exports` (an in-scope package.json whose `exports` map
has more than one non-root subpath without a `*`, on a repository that is
not a monorepo).

Store or not. `curated_subset` is true when the files the count's basis
globs list (scope.include's, else every file; a tier A count's, those
among them a tier A glob matches too; under arm (b), less those a
scope.exclude glob matches) leave out a file that defines a counted public
name (an `outside_scope` name's file and an `other_definitions` file
included) or every source file of a
workspace skf-detect-workspaces.py finds over the whole tree
(scope.exclude aside, unlike arm (a): a member the brief drops is still
part of the repository it chose a subset of); a basis of `all-files` lists
none. `effective_denominator_decision` says whether create-skill and
update-skill store `effective_denominator` as stats.effective_denominator,
the brief's scope.notes aside (documenting the stratification is the one
judgment left to them): `store` is true only when none of these holds, and
`reason` names the first that does, else `curated-subset`: `reference-app`
(scope type reference-app: pattern_surfaces_documented is its proxy, which
test-skill names on its Denominator line but does not count yet),
`incomplete-run` (an `errors` item: a file a failed call left unread can
hide a public name, so the count can be 0 or partial), `no-arm` (no arm is
true), `full-library` (scope type full-library), `all-files` (the basis),
`not-curated` (`curated_subset` false) and `zero-count` (a stored 0 is no
denominator: Test Skill reads it as deflation).

Output JSON (stdout, or -o):

  {
    "mode": "full",
    "status": "ok" | "incomplete" | "no-ast-grep",
    "source_root": "<as given>",
    "recipes_file": "<path>",
    "recipe_set": "standard" | "component-library",
    "ast_grep": {"path": "<exe>" | null, "version": "<x.y.z>" | null},
    "scope": {"include": [...], "exclude": [...],
              "tier_a_include": [...] | null, "type": "<type>" | null,
              "languages": [...], "files_from": "<file>" | null,
              "unmatched_include": [...],         # include globs no file matches
              "unmatched_tier_a_include": [...]},  # tier A globs no file matches
    "files_in_scope": N,
    "files_by_language": {"<language>": N, ...},
    "files_without_recipes": {".java": N, ...},  # in scope, no recipe reads them
    "file_issues": [{"file", "issue": "missing" | "no-recipes" | "not-utf8"
                       | "unreadable" | "syntax-errors",
                     "count": N, "line": N}, ...],  # count, line: syntax-errors
    "head_cap": N | null,
    "truncated": bool,
    "recipes": [{"id", "languages": [...], "matches": N, "truncated": bool}, ...],
    "exports": [{"export_name", "source_file", "source_line", "signature_line",
                 "signature", "signature_cut": true,  # only on a cut one
                 "params": [{"name", "type", "default",
                 "optional"}, ...] | null, "return_type": "<type>" | null,
                 "async": true,  # only on an async function
                 "citation": "[AST:<file>:L<line>]", "ast_recipe",
                 "ast_node_type", "export_type", "language",
                 "from": "<module>" | null, "from_file": "<file>" | null,
                 "confidence": "T1", "extraction_method": "ast-grep",
                 # only on a local export list item whose binding is
                 # declared in the file:
                 "declaration_line": N, "declaration_signature_line": "<line>"}, ...],
    "aggregates": {"exports": N, "by_type": {"function": N, ...},
                   "t1": N, "t1_low": N},
    "entry_points": {"status": "barrel" | "empty-barrel" | "no-entry-point"
                               | null,  # null: no-ast-grep
                     "by_language": {"<family>": "<status>", ...},
                     "files": [{"language", "file", "package", "subpath",
                                "resolution": "file" | "source-guess"
                                  | "conventional" | "package",
                                "in_scope": bool,
                                # an ES module's `default` at the package's own subpath: `default`, and the
                                # package's own name in camel case, when it is a JavaScript name
                                "one_export": "default", "other_names": ["<name>"],
                                # only with --commonjs, when the module exports one function or class: its name,
                                # what else it goes by, and, each as `<a name of that value>.<name>`, the module's
                                # other names and the members the file that declares the value shows on the class
                                "one_export": "<name>", "other_names": [...], "members": [...],
                                "class_members": [...]}, ...],
                     "exports_maps": [{"package", "subpaths": [...],
                                       "non_root_subpaths": N,
                                       "wildcard_subpaths": N}, ...],
                     "unresolved": [{"package", "subpath", "targets"}
                                    | {"entry", "name", "from", "file",
                                       "via"}, ...],  # via: namespace or commonjs only
                     "commonjs": true | false,      # only with --commonjs: whether it read CommonJS modules
                     "default_left_out": true},     # only when a listed default is left out
    "entry_point_diff": {
        "public": [{"name", "language", "entry", "via", "from", "local",
                    "file", "line",
                    "members": [{"name", "local", "file", "line"}, ...]
                               | null,         # members: via namespace only
                    "listed_default": true}, ...],  # a listed default only, as in the three below
        "other_definitions": [{"name", "language", "entry", "via", "from",
                               "local", "file", "line", "listed_default"}, ...],  # by name, then file
        "internal": [{"name", "language", "source_file", "source_line"}, ...],
        "extraction_gaps": [{"name", "language", "entry", "file", "line",
                             "listed_default"}, ...],
        "outside_scope": [{"name", "language", "entry", "file", "line",
                           "namespace",  # a member's row only
                           "listed_default"}, ...]},
    "reexport_targets": [{"name", "language", "local", "from", "entry",
                          "file", "line", "via"}, ...],
    "counts": {"exports_public_api": N,  # (family, name, file) keys
               "exports_internal": N,
               "effective_denominator": N,  # names, each once
               "effective_denominator_basis": "tier_a_include" | "scope.include"
                                              | "all-files",  # not tier_a_include when it counts no scope.include name
               "denominator_files": N,
               "curated_subset": bool,
               "effective_denominator_decision": {"store": bool, "reason": "<reason>"}},
    "arms": {"monorepo": bool, "monorepo_kind": "<kind>" | null,
             "specific_modules": bool, "multi_subpath_exports": bool},
    "errors": [{"reason": "ast-grep-error" | "ast-grep-timeout" | "time-limit",
                "files": N, "first_file", "detail",
                "unread": [...]}, ...],      # unread: the files its call(s) may have left unread
    "warnings": ["..."],
    "files_in_scope_list": ["<file>", ...],         # the files files_in_scope counts, in tree order
    "files_without_recipes_list": ["<file>", ...]   # the files files_without_recipes counts
  }

`via` says how an entry point exports a name: `declaration` (defined in the
entry point), `re-export` (from another file, which `file` names, `local`
giving the name it has there when it differs), `star` (through `export *`,
`from .x import *` or `pub use x::*`) or `namespace` (a module: `export *
as ns`, a Python submodule, a Rust module, its names in `members`). `line`
is null where no line defines the name (a module, a name from another
package), and a member's `file` is null for a name from another package.
An `unresolved` item names a subpath whose targets name no file, or a
chain met tracing `entry` that stops at `file`, the module `from` naming
no file here; one that re-exports that module as a whole (a JS/TS
`export * as ns from`) has `via` namespace, since which names it passes
on is unknown.
Without ast-grep the JSON still has the files in scope, the entry points'
`files`, the `exports_maps`, the unresolved subpaths and the `arms`.
`file_issues` lists the files to read by eye: a file ast-grep skips (not
UTF-8), and a file where the parser met code it could not read (an ERROR
node), where a recipe can miss an export. `t1_low` counts the exports read
from a CommonJS module's text and is 0 in any other run: every other
export here comes from a recipe, and an export the caller then reads by
eye (an extraction gap, a Known Limitation #11 form) is T1-low.

Time limit. The ast-grep runs stop once --timeout seconds (540 by default,
under the 10-minute limit an agent's shell call often has) have passed
since the run started: the run going on is stopped, no other starts, and
an `errors[]` item with the reason `time-limit` lists in `unread` the
files left unread (each ast-grep call also stops after 600 seconds,
`ast-grep-timeout`). A call that times out keeps no match; one that exited
keeps the matches it printed before any line that is not JSON, but a kill
can cut a file's matches anywhere, so the item of every failed call lists
all its files in `unread`. The JSON is still written, status "incomplete".

Exit codes (full):

  0    the recipes ran on every file in scope ("ok")
  1    an ast-grep call could not start, exited non-zero, printed other
       than JSON lines or timed out, or the --timeout ran out: the result
       is incomplete ("incomplete"), and each `errors` item lists in
       `unread` the files it may have left unread
  2    input error (no source root, an unreadable brief, file list or
       recipe file, a recipe without its metadata, no PyYAML, an -o file
       that cannot be written, a --timeout not above 0, --print without
       -o), or a failure the runner did not foresee: one line on stderr
       and no JSON
  3    no ast-grep the runner can run ("no-ast-grep"): none on PATH, or
       only an npm .cmd/.bat shim (Windows) with no native ast-grep.exe
       beside it (cmd.exe would read a repository path's `&` as syntax);
       the JSON has the scope and no exports; extract by source reading

Denominator mode
----------------

  --mode denominator [--source-root <dir> | --tree-file <listing>]
      [--brief <skill-brief.yaml>] [--include GLOB]... [--exclude GLOB]...
      [--tier-a-include GLOB]... [--scope-type TYPE] [--language LANG]...
      [--quick <quick.json>]... [--extraction <full.json>] [-o <out.json>]
      < {payload_json}

The counts full mode writes, for public names no runner diff gave: those
a stdin payload lists,

  {"public":  [{"name", "file", "language",
                "members": [{"name", "file"}, ...]}, ...],
   "exports": [{"name", "file", "language"}, ...]}

(`file` relative to --source-root, with `/`; `members` for a submodule
the entry points export by name, which counts as the names its module
passes on), each export of a --quick output at its `defined_in` (else its
`source_file`), and the --extraction runner's `entry_point_diff.public`;
a payload name replaces a --quick or runner one of its family and name.
The runner's `other_definitions` count in `effective_denominator` and
`curated_subset` as full mode counts them, never in `exports_public_api`,
each only while the record kept for its name names the file of the
runner's `public` row (a row whose name has no runner row, or one a
payload or --quick name moves to another file, adds nothing), and none
beside a namespace with members, as in full mode.
`exports_internal` counts the names of the payload's `exports` (the
exports extraction found; Python, Rust and Dart `_` names left out, those
of every other language counted) and of the runner's `internal` that no
public name or member has. `effective_denominator`,
its basis, `curated_subset` and `effective_denominator_decision` follow
full mode's rules, over the tree under --source-root, with the scope and
arms full mode works out there; an --extraction that is `incomplete` is
never stored. A name whose `file` is not in that tree counts in
`exports_public_api` alone, with a warning. With no --source-root (a
remote source read by eye) the tree is the --tree-file listing (a file,
or `-` for stdin, which then holds no payload: JSON with a `tree` list, a
list, or one path per line; one that lists no file is an input error),
else the names' files; the arms are all false, there is no entry point,
and the decision is never to store (`no-source-tree`). An empty payload
(`{}`, or no stdin) gives the scope facts alone, with no recipe run:
`scope`, the two file lists (by full mode's Which files rule, null with
neither a tree nor a listing), `entry_points` (`files`, `exports_maps`)
and `arms`.

`entry_point_diff` replaces a compare by eye, each item {"name",
"language", "file"}: `public`, the names `exports_public_api` counts (a
namespace as its `members`); `other_definitions`, the runner's other
definitions the counts read, by name then file; `internal`, the exports
`exports_internal` counts; `extraction_gaps`, the public names the
payload and --quick give that no export found has (the payload's
`exports`, the --extraction runner's names), to trace (the runner lists
its own gaps).

Output JSON: `mode` "denominator", `source_root`, `scope` (as full mode
writes it), `files_in_scope`, `files_without_recipes`, `entry_points`,
`arms`, `runner_status` (the --extraction's `status`, else null),
`counts` (as full mode writes it), `entry_point_diff`, `warnings`, and
last `files_in_scope_list` and `files_without_recipes_list` (as full
mode writes them), to -o when given (its folder created). Exit 0, or 2
on an input error (a --source-root that is no folder, a brief, --quick,
--extraction or --tree-file that cannot be read, --tree-file beside
--source-root, a payload that is not this shape, a flag of another
mode).

CLI examples:
  uv run skf-extract-public-api.py --mode quick < {payload_json}
  uv run skf-extract-public-api.py --mode entries --language python \\
      --tree-file {tree_json} --source-root {staged_dir} --fetch-list {entries_txt}
  uv run skf-extract-public-api.py --mode quick --language rust \\
      --source-root {staged_dir} --manifest-file Cargo.toml --entry-file src/lib.rs
  uv run skf-extract-public-api.py --mode full --source-root {source_root} \\
      --brief {brief_path} --tier Forge -o {extraction_json}
  uv run skf-extract-public-api.py --mode full --source-root {source_root} \\
      --files-from {scan_list} --head-cap 0
"""

from __future__ import annotations

import argparse
import ast
import bisect
import configparser
import functools
import hashlib
import importlib.util
import json
import os
import posixpath
import re
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from typing import IO, Callable, Iterable, Iterator, NamedTuple

# Shipped scripts are consumer files, not a place for interpreter caches.
sys.dont_write_bytecode = True

# --------------------------------------------------------------------------
# Manifest parsers
# --------------------------------------------------------------------------


def parse_package_json(content: str) -> dict:
    try:
        data = json.loads(content)
    except json.JSONDecodeError as e:
        return {"_parse_error": f"package.json JSON parse error: {e}"}
    if not isinstance(data, dict):
        return {"_parse_error": "package.json root is not an object"}
    return {
        "name": data.get("name"),
        "version": data.get("version"),
        "description": data.get("description"),
        "main": data.get("main"),
        "exports": data.get("exports"),
        "dependencies": list((data.get("dependencies") or {}).keys()),
        "modules": [],
    }


def parse_pyproject_toml(content: str) -> dict:
    try:
        data = tomllib.loads(content)
    except tomllib.TOMLDecodeError as e:
        return {"_parse_error": f"pyproject.toml parse error: {e}"}
    project = data.get("project") or {}
    raw_deps = project.get("dependencies") or []
    dep_names: list[str] = []
    for d in raw_deps:
        if isinstance(d, str):
            m = re.match(r"^([A-Za-z0-9_.\-]+)", d.strip())
            if m:
                dep_names.append(m.group(1))
    return {
        "name": project.get("name"),
        "version": project.get("version"),
        "description": project.get("description"),
        "dependencies": dep_names,
        "modules": [],
    }


def parse_setup_py(content: str) -> dict:
    """Best-effort regex parse of setup.py (does NOT execute the file)."""

    def find_kwarg(name: str) -> str | None:
        m = re.search(rf'\b{name}\s*=\s*["\']([^"\']+)["\']', content)
        return m.group(1) if m else None

    return {
        "name": find_kwarg("name"),
        "version": find_kwarg("version"),
        "description": find_kwarg("description"),
        "dependencies": [],
        "modules": [],
    }


def parse_setup_cfg(content: str) -> dict:
    """setup.cfg's [metadata] (a literal version only) and [options]
    install_requires, read with configparser."""
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        parser.read_string(content)
    except configparser.Error as e:
        return {"_parse_error": f"setup.cfg parse error: {e}"}
    meta = parser["metadata"] if parser.has_section("metadata") else {}
    version = (meta.get("version") or "").strip()
    deps: list[str] = []
    if parser.has_option("options", "install_requires"):
        for line in parser.get("options", "install_requires").splitlines():
            m = re.match(r"^([A-Za-z0-9_.\-]+)", line.strip())
            if m:
                deps.append(m.group(1))
    return {
        "name": (meta.get("name") or "").strip() or None,
        "version": None if not version or version.startswith(("attr:", "file:")) else version,
        "description": (meta.get("description") or "").strip() or None,
        "dependencies": deps,
        "modules": [],
    }


def parse_cargo_toml(content: str) -> dict:
    try:
        data = tomllib.loads(content)
    except tomllib.TOMLDecodeError as e:
        return {"_parse_error": f"Cargo.toml parse error: {e}"}
    pkg = data.get("package") or {}
    return {
        "name": pkg.get("name"),
        "version": pkg.get("version"),
        "description": pkg.get("description"),
        "dependencies": list((data.get("dependencies") or {}).keys()),
        "modules": [],
    }


def parse_go_mod(content: str) -> dict:
    name: str | None = None
    deps: list[str] = []
    in_require_block = False
    for line in content.splitlines():
        s = line.strip()
        if not s or s.startswith("//"):
            continue
        if s.startswith("module "):
            name = s.split(None, 1)[1].strip()
            continue
        if s.startswith("require ("):
            in_require_block = True
            continue
        if s == ")" and in_require_block:
            in_require_block = False
            continue
        if s.startswith("require "):
            parts = s.split(None, 2)
            if len(parts) >= 2:
                deps.append(parts[1])
            continue
        if in_require_block:
            parts = s.split()
            if parts:
                deps.append(parts[0])
    return {
        "name": name,
        "version": None,
        "description": None,
        "dependencies": deps,
        "modules": [],
    }


def _strip_ns(tag: str) -> str:
    return tag.split("}", 1)[1] if "}" in tag else tag


def parse_pom_xml(content: str) -> dict:
    try:
        root = ET.fromstring(content)
    except ET.ParseError as e:
        return {"_parse_error": f"pom.xml parse error: {e}"}

    group_id = artifact_id = version = description = None
    modules: list[str] = []
    deps: list[str] = []

    for child in root:
        tag = _strip_ns(child.tag)
        if tag == "groupId":
            group_id = (child.text or "").strip() or None
        elif tag == "artifactId":
            artifact_id = (child.text or "").strip() or None
        elif tag == "version":
            version = (child.text or "").strip() or None
        elif tag == "description":
            description = (child.text or "").strip() or None
        elif tag == "modules":
            for m in child:
                if _strip_ns(m.tag) == "module":
                    text = (m.text or "").strip()
                    if text:
                        modules.append(text)
        elif tag == "dependencies":
            for d in child:
                d_artifact = None
                for c in d:
                    if _strip_ns(c.tag) == "artifactId":
                        d_artifact = (c.text or "").strip() or None
                if d_artifact:
                    deps.append(d_artifact)

    out = {
        "name": artifact_id,
        "version": version,
        "description": description,
        "dependencies": deps,
        "modules": modules,
    }
    if group_id:
        out["_extra"] = {"group_id": group_id}
    return out


def parse_gradle(content: str) -> dict:
    """Best-effort regex parse of build.gradle / build.gradle.kts."""

    def find_assignment(name: str) -> str | None:
        for pat in (
            rf'\b{name}\s*=\s*["\']([^"\']+)["\']',
            rf'\b{name}\s+["\']([^"\']+)["\']',
            rf'\b{name}\s*\(\s*["\']([^"\']+)["\']',
            rf'\b{name}\s*:\s*["\']([^"\']+)["\']',
        ):
            m = re.search(pat, content)
            if m:
                return m.group(1)
        return None

    return {
        "name": find_assignment("artifactId") or find_assignment("group"),
        "version": find_assignment("version"),
        "description": find_assignment("description"),
        "dependencies": [],
        "modules": [],
    }


def parse_settings_gradle(content: str) -> list[str]:
    """Extract include('...') / include(":a", ":b") entries."""
    modules: list[str] = []
    for m in re.finditer(r"include\s*\(?(.+?)\)?$", content, flags=re.MULTILINE):
        for s in re.findall(r"""['"]:?([^'"]+)['"]""", m.group(1)):
            modules.append(s)
    return modules


def parse_package_swift(content: str) -> dict:
    """Best-effort parse of a SwiftPM Package.swift manifest.

    SwiftPM has no version field in the manifest (versions come from git tags),
    so `version` is always None; a caller reads it from a git tag.
    """
    name_m = re.search(r"\bPackage\s*\(\s*name:\s*['\"]([^'\"]+)['\"]", content, re.DOTALL)
    deps: list[str] = []
    for m in re.finditer(r"\.package\s*\(\s*url:\s*['\"]([^'\"]+)['\"]", content):
        seg = m.group(1).rstrip("/").rsplit("/", 1)[-1]
        if seg.endswith(".git"):
            seg = seg[: -len(".git")]
        if seg:
            deps.append(seg)
    return {
        "name": name_m.group(1).strip() if name_m else None,
        "version": None,
        "description": None,
        "dependencies": deps,
        "modules": [],
    }


# --------------------------------------------------------------------------
# Export scanners
# --------------------------------------------------------------------------

def _note(warnings: list[str] | None, message: str) -> None:
    if warnings is not None:
        warnings.append(message)


def _warn_once(warnings: list[str], message: str) -> None:
    if message not in warnings:
        warnings.append(message)


def _unlisted(source_file: str, line: int, statement: str) -> str:
    """The warning for a statement that exports names quick mode cannot list."""
    return (f"{source_file} line {line}: {statement} passes on names from a module quick mode does not read: "
            "pass that module as an entry too, or read it by eye")


def _note_unlisted(warnings: list[str] | None, unlisted: list[dict] | None, source_file: str, line: int,
                   statement: str, specifier: str | None = None, module: tuple | None = None,
                   shown: str | None = None) -> None:
    """Note a statement whose names come from a module quick mode does not
    read: its warning (_unlisted, naming `shown`, else the statement in
    backticks) and, when `unlisted` collects them, its record. `module` says
    how extract() finds the module's file: ("js", specifier) or ("python",
    level, module, top), `top` the folder of the package for a star import
    that is noted, not followed, else None; None when it cannot (a package
    import, a Rust glob)."""
    message = _unlisted(source_file, line, shown or f"`{statement}`")
    _note(warnings, message)
    if unlisted is not None:
        unlisted.append({"file": source_file, "line": line, "statement": statement, "specifier": specifier,
                         "_module": module, "_warning": message})


def _exports(found: list[tuple[int, str, str]], source_file: str) -> list[dict]:
    """The export records of (offset, name, type) found, in file order, each
    name once (its first form wins)."""
    out: list[dict] = []
    seen: set[str] = set()
    for _, name, kind in sorted(found, key=lambda item: item[0]):
        if name not in seen:
            seen.add(name)
            out.append({"name": name, "type": kind, "source_file": source_file})
    return out


# A column-0 declaration: `export` (with `declare` or `default`) when it is
# exported, its keyword and its name. A generator's `*` may touch the name.
_JS_DECL_RE = re.compile(
    r"^(export\s+(?:declare\s+)?(?:default\s+)?)?(?:declare\s+)?(?:abstract\s+)?(?:async\s+)?"
    r"(const\s+enum|const|let|var|function\s*\*|function|class|interface|type|enum|namespace|module)"
    r"(?:(?<=\*)\s*|\s+)([A-Za-z_$][\w$]*)",
    re.MULTILINE,
)
_JS_LIST_RE = re.compile(r"^export\s+(?:type\s+)?\{([^}]*)\}", re.MULTILINE)
_JS_STAR_RE = re.compile(
    r"^export\s+(?:type\s+)?\*\s*(?:as\s+([A-Za-z_$][\w$]*)\s*)?from\s*(['\"])", re.MULTILINE)
_JS_DEFAULT_RE = re.compile(r"^export\s+default\s+([A-Za-z_$][\w$]*)\s*(?:;|$)", re.MULTILINE)
_JS_ANY_DEFAULT_RE = re.compile(r"^export\s+default\b\s*", re.MULTILINE)
# `export const { a, b } = obj` or `export let [x, y] = pair`
_JS_DESTRUCTURE_RE = re.compile(r"^export\s+(?:declare\s+)?(const|let|var)\s*[{[]", re.MULTILINE)
# A name after a comma of a `const`/`let`/`var` statement: its next declarator.
_JS_DECLARATOR_RE = re.compile(r"\s*([A-Za-z_$][\w$]*)\s*(?:[=,;:!]|$)", re.MULTILINE)
_JS_LEADING_COMMA_RE = re.compile(r"\s*,")
# TypeScript's `export = <value>`, read as `module.exports = <value>` is.
_TS_EXPORT_ASSIGN_RE = re.compile(r"^export\s*=(?![=>])\s*", re.MULTILINE)
_CJS_NAMED_RE = re.compile(r"^(?:module\.)?exports\.([A-Za-z_$][\w$]*)\s*=(?![=>])", re.MULTILINE)
# A column-0 `module.exports =`, also as Express writes it: `exports =
# module.exports = <value>` (or `module.exports = exports = <value>`).
_CJS_MODULE_RE = re.compile(
    r"^(?:exports\s*=\s*)?module\.exports\s*=(?![=>])\s*(?:exports\s*=(?![=>])\s*)?", re.MULTILINE)
# Any `module.exports`, `exports` or `exports.<name>` assignment; the ones
# that do not open their line or follow a chain that does (inside an `if`, a
# block, a function) are warned, since which of them runs the entry file
# alone cannot tell. TypeScript's CommonJS output opens with a chain:
# `exports.a = exports.b = void 0;`.
_CJS_ANY_RE = re.compile(r"(?<![\w$.])(?:module\.exports|exports)(?:\.([A-Za-z_$][\w$]*))?\s*=(?![=>])")
_CJS_CHAIN_RE = re.compile(r"(?:(?:module\.)?exports(?:\.[A-Za-z_$][\w$]*)?\s*=(?![=>])\s*)*")
_JS_NAME_RE = re.compile(r"[A-Za-z_$][\w$]*")
_JS_SPACE_RE = re.compile(r"\s*")
_JS_REQUIRE_RE = re.compile(r"require\s*\(\s*(['\"])")
_JS_NAMED_VALUE_RE = re.compile(r"(?:async\s+)?function\s*\*?\s*([A-Za-z_$][\w$]*)|class\s+([A-Za-z_$][\w$]*)")
_JS_ANONYMOUS_VALUE_RE = re.compile(r"(?:async\s+)?(?:function\b|class\b|\([^()]*\)\s*=>|[A-Za-z_$][\w$]*\s*=>)")
_JS_FUNCTION_VALUE_RE = re.compile(r"\s*(?:async\s+)?(?:function\b|(?:\([^()]*\)|[A-Za-z_$][\w$]*)\s*=>)")
_JS_CLASS_VALUE_RE = re.compile(r"\s*class\b")
_JS_NAME_VALUE_RE = re.compile(r"\s*([A-Za-z_$][\w$]*)\s*(?:[;,})\]]|$)", re.MULTILINE)
_JS_MEMBER_PREFIX_RE = re.compile(r"(?:(?:get|set|static|async)\s+(?=[\w$'\"*\[]))*\*?\s*")
# Words the name patterns can meet that name no export: `class extends
# Base`, `export default true`, and the interop flag compilers set.
_JS_NOT_NAMES = frozenset({
    "extends", "implements", "true", "false", "null", "undefined", "this", "new", "void", "typeof",
    "function", "class", "async", "await", "__esModule",
})


def _js_type(keyword: str) -> str:
    """The export type of a declaration keyword: `function*` and `async
    function` are functions, a `const enum` an enum, a `module` a
    namespace."""
    keyword = " ".join(keyword.split())
    if keyword.startswith("function"):
        return "function"
    return {"const enum": "enum", "module": "namespace"}.get(keyword, keyword)


def _js_string(content: str, code: str, quote: int) -> str:
    """The text of the string literal whose opening quote is at `quote`."""
    close = code.find(code[quote], quote + 1)
    return content[quote + 1: close if close >= 0 else len(content)]


def _js_value_type(code: str, pos: int, declared: dict[str, str]) -> str:
    """The export type of the value assigned at `pos`: a function or class
    expression, the local declaration a name refers to, else a variable."""
    if _JS_FUNCTION_VALUE_RE.match(code, pos):
        return "function"
    if _JS_CLASS_VALUE_RE.match(code, pos):
        return "class"
    name = _JS_NAME_VALUE_RE.match(code, pos)
    return declared.get(name.group(1), "variable") if name else "variable"


def _js_object_members(content: str, code: str, start: int,
                       declared: dict[str, str]) -> tuple[list[tuple[int, str, str]], list[str]]:
    """((offset, key, type) of each member of the object literal whose `{`
    is at `start` in `code`, the spread expressions it holds). A method is
    a function, `key: value` takes the value's type, a shorthand key the
    type of its local declaration; a computed key names nothing."""
    spans: list[tuple[int, int]] = []
    depth, begin = 0, start + 1
    for i in range(start, len(code)):
        ch = code[i]
        if ch in "{[(":
            depth += 1
        elif ch in "}])":
            depth -= 1
            if depth == 0:
                spans.append((begin, i))
                break
        elif ch == "," and depth == 1:
            spans.append((begin, i))
            begin = i + 1
    members: list[tuple[int, str, str]] = []
    spreads: list[str] = []
    for b, e in spans:
        pos = b + len(code[b:e]) - len(code[b:e].lstrip())
        if pos >= e:
            continue
        if code.startswith("...", pos):
            spreads.append(" ".join(content[pos:e].split()))
            continue
        pos = _JS_MEMBER_PREFIX_RE.match(code, pos, e).end()
        if pos >= e:
            continue
        if code[pos] in "'\"":
            close = code.find(code[pos], pos + 1, e)
            if close < 0:
                continue
            key, after = content[pos + 1:close], close + 1
        else:
            ident = _JS_NAME_RE.match(code, pos, e)
            if not ident:
                continue
            key, after = ident.group(0), ident.end()
        rest = code[after:e].lstrip()
        if rest.startswith("("):
            kind = "function"
        elif rest.startswith(":"):
            kind = _js_value_type(code, code.index(":", after, e) + 1, declared)
        else:
            kind = declared.get(key, "variable")
        if key:
            members.append((pos, key, kind))
    return members, spreads


def _js_module_exports(content: str, code: str, match: re.Match, source_file: str, declared: dict[str, str],
                       found: list[tuple[int, str, str]], warnings: list[str] | None,
                       target: str = "module.exports", unlisted: list[dict] | None = None) -> None:
    """Add the names one `module.exports = <value>` (or TypeScript's
    `export = <value>`, the `target`) exports."""
    pos, line = match.end(), _line_of(code, match.start())
    assign = target if target.endswith("=") else f"{target} ="
    if code.startswith("{", pos):
        members, spreads = _js_object_members(content, code, pos, declared)
        found.extend(members)
        for spread in spreads:
            _note_unlisted(warnings, unlisted, source_file, line, spread,
                           shown=f"the `{target}` object's `{spread}`")
        return
    require = _JS_REQUIRE_RE.match(code, pos)
    if require:
        spec = _js_string(content, code, require.end(1) - 1)
        _note_unlisted(warnings, unlisted, source_file, line, f"{assign} require('{spec}')", spec, ("js", spec))
        return
    named = _JS_NAMED_VALUE_RE.match(code, pos)
    if named:
        found.append((pos, named.group(1) or named.group(2), "function" if named.group(1) else "class"))
        return
    if _JS_ANONYMOUS_VALUE_RE.match(code, pos):
        _note(warnings, f"{source_file} line {line}: `{target}` is an anonymous function or class: "
                        "the package's one export has no name here")
        return
    name = _JS_NAME_VALUE_RE.match(code, pos)
    if name and name.group(1) not in _JS_NOT_NAMES:
        found.append((pos, name.group(1), declared.get(name.group(1), "variable")))
        return
    _note(warnings, f"{source_file} line {line}: `{target}` is set to an expression quick mode does not "
                    "read: read the names it exports by eye")


def _js_more_declarators(code: str, pos: int) -> list[tuple[int, str]]:
    """(offset, name) of each declarator after the first of the `const`,
    `let` or `var` statement whose first name ends at `pos`: `export const
    a = 1, b = 2` declares `b` too. The statement ends at a `;`, a bracket
    it did not open, or a line end that no comma joins to the next line."""
    names: list[tuple[int, str]] = []
    depth, last, i = 0, "", pos
    while i < len(code):
        ch = code[i]
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            if depth == 0:
                break
            depth -= 1
        elif depth == 0 and ch == ";":
            break
        elif depth == 0 and ch == "\n":
            if last != "," and not _JS_LEADING_COMMA_RE.match(code, i):
                break
        elif depth == 0 and ch == ",":
            declarator = _JS_DECLARATOR_RE.match(code, i + 1)
            if declarator and declarator.group(1) not in _JS_NOT_NAMES:
                names.append((declarator.start(1), declarator.group(1)))
        if not ch.isspace():
            last = ch
        i += 1
    return names


# A column-0 ambient module declaration, `declare module 'name'`: its
# quote opens the module's name.
_JS_AMBIENT_MODULE_RE = re.compile(r"^declare\s+module\s+(['\"])", re.MULTILINE)


def _ambient_module_blocks(content: str, code: str, package: str | None, source_file: str,
                           warnings: list[str] | None) -> list[tuple[str, str]]:
    """(text, blanked text) of each column-0 `declare module '<package>' {
    ... }` block of a file, the module's own name: the lines at the block's
    top level, each without its indent, and every other line empty, so the
    column-0 readers read the block's statements at the lines they hold. A
    block that names another module adds nothing (it augments that module);
    with no package name, a warning names each block."""
    blocks: list[tuple[str, str]] = []
    for m in _JS_AMBIENT_MODULE_RE.finditer(code):
        quote = m.end(1) - 1
        close = code.find(code[quote], quote + 1)
        brace = _JS_SPACE_RE.match(code, close + 1).end() if close >= 0 else -1
        if brace < 0 or not code.startswith("{", brace):
            continue  # `declare module 'x';`, a shorthand that declares no name
        name = _js_string(content, code, quote)
        if package is None:
            _note(warnings, f"{source_file} line {_line_of(code, m.start())}: `declare module '{name}'` declares "
                            "a module's names, and no manifest names the package, so quick mode does not read "
                            "them: read them by eye")
            continue
        if name != package:
            continue
        end = _close(code, brace, angle=False)
        end = len(code) if end is None else end
        texts: list[str] = []
        codes: list[str] = []
        depth, start = 0, brace + 1
        for code_line in code[start:end].split("\n"):
            text_line = content[start:start + len(code_line)]
            if depth == 0:
                lead = len(code_line) - len(code_line.lstrip())
                texts.append(text_line[lead:])
                codes.append(code_line[lead:])
            else:
                texts.append("")
                codes.append("")
            depth += code_line.count("{") - code_line.count("}")
            start += len(code_line) + 1
        before = "\n" * code.count("\n", 0, brace)
        blocks.append((before + "\n".join(texts), before + "\n".join(codes)))
    return blocks


def scan_exports_js(content: str, source_file: str, warnings: list[str] | None = None,
                    unlisted: list[dict] | None = None, defaults: bool = True,
                    package: str | None = None) -> list[dict]:
    """The names a JS/TS entry file exports (see "Quick mode" above), read
    from its text with comments, string contents and regular expressions
    blanked: its column-0 statements, then those at the top level of each
    ambient `declare module '<package>' { ... }` block that names the
    package itself (a `.d.ts` that declares its API that way). Without
    `defaults` (a module reached through `export *`) its `export default`
    is left out, unread and unwarned."""
    code = _blank(content, "js")
    found = _js_found(content, code, source_file, warnings, unlisted, defaults)
    for block_text, block_code in _ambient_module_blocks(content, code, package, source_file, warnings):
        found.extend(_js_found(block_text, block_code, source_file, warnings, unlisted, defaults))
    return _exports(found, source_file)


def _js_found(content: str, code: str, source_file: str, warnings: list[str] | None,
              unlisted: list[dict] | None, defaults: bool) -> list[tuple[int, str, str]]:
    """(offset, name, type) of each name the column-0 statements of `code`
    (`content` blanked) export: scan_exports_js's reading of one text."""
    declared: dict[str, str] = {}
    found: list[tuple[int, str, str]] = []
    read_defaults: set[int] = set()  # the `export default` statements a name was read from
    for m in _JS_DECL_RE.finditer(code):
        name, kind = m.group(3), _js_type(m.group(2))
        if name in _JS_NOT_NAMES:
            continue
        declared.setdefault(name, kind)
        if m.group(1):
            if "default" in m.group(1).split():
                read_defaults.add(m.start())
                if not defaults:
                    continue
            found.append((m.start(), name, kind))
        if kind in ("const", "let", "var"):
            for offset, more in _js_more_declarators(code, m.end(3)):
                declared.setdefault(more, kind)
                if m.group(1):
                    found.append((offset, more, kind))
    for m in _JS_DESTRUCTURE_RE.finditer(code):
        _note(warnings, f"{source_file} line {_line_of(code, m.start())}: `export {m.group(1)}` destructures, "
                        "and quick mode does not read the names it binds: read them by eye")
    for m in _JS_LIST_RE.finditer(code):
        for piece in m.group(1).split(","):
            # `a`, `a as b`, `type T`, `"a-b" as c`: the exposed name comes last
            words = piece.split()
            if words and _JS_NAME_RE.fullmatch(words[-1]):
                found.append((m.start(), words[-1], "re-export"))
    for m in _JS_STAR_RE.finditer(code):
        if m.group(1):
            found.append((m.start(), m.group(1), "namespace"))
        else:
            spec = _js_string(content, code, m.end(2) - 1)
            _note_unlisted(warnings, unlisted, source_file, _line_of(code, m.start()), f"export * from '{spec}'",
                           spec, ("js", spec))
    for m in _JS_DEFAULT_RE.finditer(code):
        if m.group(1) not in _JS_NOT_NAMES and defaults:
            found.append((m.start(), m.group(1), declared.get(m.group(1), "re-export")))
            read_defaults.add(m.start())
    for m in _JS_ANY_DEFAULT_RE.finditer(code):
        if m.start() in read_defaults or not defaults:
            continue
        line = _line_of(code, m.start())
        if _JS_ANONYMOUS_VALUE_RE.match(code, m.end()):
            _note(warnings, f"{source_file} line {line}: `export default` is an anonymous function or class: "
                            "the module's default export has no name here")
        else:
            _note(warnings, f"{source_file} line {line}: `export default` is set to an expression quick mode "
                            "does not read: read the names it exports by eye")
    for m in _TS_EXPORT_ASSIGN_RE.finditer(code):
        _js_module_exports(content, code, m, source_file, declared, found, warnings, "export =", unlisted)
    for m in _CJS_NAMED_RE.finditer(code):
        if m.group(1) not in _JS_NOT_NAMES:
            found.append((m.start(), m.group(1), _js_value_type(code, m.end(), declared)))
    for m in _CJS_MODULE_RE.finditer(code):
        _js_module_exports(content, code, m, source_file, declared, found, warnings, unlisted=unlisted)
    nested_lines: set[int] = set()
    for m in _CJS_ANY_RE.finditer(code):
        line_start = code.rfind("\n", 0, m.start()) + 1
        if _CJS_CHAIN_RE.fullmatch(code, line_start, m.start()):
            # A statement that opens its line, its first target read above;
            # a later `exports.<name>` of its chain is one more export.
            if m.start() > line_start and m.group(1) and m.group(1) not in _JS_NOT_NAMES:
                found.append((m.start(), m.group(1), _js_value_type(code, m.end(), declared)))
            continue
        line = _line_of(code, m.start())
        if line in nested_lines:
            continue
        nested_lines.add(line)
        target = " ".join(m.group(0).rstrip("=").split())
        require = _JS_REQUIRE_RE.match(code, _JS_SPACE_RE.match(code, m.end()).end())
        if require:
            spec = _js_string(content, code, require.end(1) - 1)
            _note_unlisted(warnings, unlisted, source_file, line, f"{target} = require('{spec}')", spec, ("js", spec))
        else:
            _note(warnings, f"{source_file} line {line}: `{target}` is assigned inside a block or a condition: "
                            "read the names it exports by eye")
    return found


def _py_export_type(binding: dict | None) -> str:
    """The quick-mode type of a name by what binds it in the module."""
    if binding is None or binding["kind"] == "import":
        return "re-export"
    if binding["kind"] == "module-import":
        return "module"
    return binding.get("form", "def")


def _py_all_unread(node: ast.AST | None) -> bool:
    """Whether an `__all__` value holds a part that is no string literal
    (another module's `__all__`, a list built at run time)."""
    if isinstance(node, ast.Constant):
        return not isinstance(node.value, str)
    if isinstance(node, (ast.List, ast.Tuple)):
        return any(_py_all_unread(e) for e in node.elts)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return _py_all_unread(node.left) or _py_all_unread(node.right)
    return True


# The calls that give back the names of the one value they take, in another
# order or container (`sorted` may also take `key` and `reverse`).
_PY_ALL_KEEPING_CALLS = ("sorted", "list", "tuple", "set", "frozenset")


def _py_all_self(node: ast.AST | None, names: list[str]) -> tuple[list[str], bool] | None:
    """How an `__all__` value that reads the module's own `__all__` reads,
    `__all__` holding `names` before it: (the names it holds, whether it
    also holds a part no reader of this file can list). The module's own
    `__all__` gives `names` alone, in `sorted()`, `list()`, `tuple()`,
    `set()` or `frozenset()`, in a comprehension that passes each of its
    names through (an `if` in it can only drop names, so all are kept), or
    as a part of a `+` or a starred element, whose other parts add their
    literal names as `__all__ += ...` would: `__all__ + ["Z"]` holds
    `names` and Z, `__all__ + _x.__all__` holds `names` and a part no
    reader can list. None when the value reads no `__all__` of its own in
    one of these ways."""
    if isinstance(node, ast.Name):
        return (list(names), False) if node.id == "__all__" else None
    if isinstance(node, ast.Call):
        func = node.func.id if isinstance(node.func, ast.Name) else None
        keywords = ("key", "reverse") if func == "sorted" else ()
        if (func in _PY_ALL_KEEPING_CALLS and len(node.args) == 1 and not isinstance(node.args[0], ast.Starred)
                and all(k.arg in keywords for k in node.keywords)):
            return _py_all_self(node.args[0], names)
        return None
    if isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp)):
        loop = node.generators[0]
        if (len(node.generators) == 1 and not loop.is_async and isinstance(loop.target, ast.Name)
                and isinstance(node.elt, ast.Name) and node.elt.id == loop.target.id):
            return _py_all_self(loop.iter, names)
        return None
    # each part: (its reading when it reads the module's own `__all__`, its
    # reading otherwise, as `__all__ += <part>` reads it)
    parts: list[tuple[tuple[list[str], bool] | None, tuple[list[str], bool]]] = []
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        parts = [(_py_all_self(side, names), (_literal_names(side) or [], _py_all_unread(side)))
                 for side in (node.left, node.right)]
    elif isinstance(node, (ast.List, ast.Tuple)) and any(isinstance(e, ast.Starred) for e in node.elts):
        for elt in node.elts:
            if isinstance(elt, ast.Starred):
                parts.append((_py_all_self(elt.value, names), ([], True)))
            elif isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                parts.append((None, ([elt.value], False)))
            else:
                parts.append((None, ([], _py_all_unread(elt))))
    if all(own is None for own, _ in parts):
        return None
    found: list[str] = []
    unread = False
    for own, other in parts:
        got, more = own if own is not None else other
        found += got
        unread = unread or more
    return found, unread


def _py_all_step(node: ast.stmt, names: list[str] | None, dynamic: bool,
                 keep: bool = False) -> tuple[list[str] | None, bool, bool] | None:
    """What a module-level statement does to the module's `__all__`, read so
    far as `names` (None before any) and `dynamic` (whether it holds a part
    no reader of this file can list): (names, dynamic, unread) after it,
    with unread True when this statement adds such a part; None when it
    gives `__all__` no value. A value that reads the module's own
    `__all__` (_py_all_self) keeps the names it had, with those it joins to
    them. With `keep` (quick mode), a value with no literal part that reads
    no `__all__` of its own, such as `_names()`, also leaves the names as
    they were, as 14.0.2 read it; without, `__all__` then holds no name
    this file can list."""
    if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        if node.value is None or "__all__" not in [n for t in targets for n in _target_names(t)]:
            return None
        value, add = node.value, isinstance(node, ast.AugAssign)
    elif (isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)
          and isinstance(node.value.func, ast.Attribute)
          and isinstance(node.value.func.value, ast.Name) and node.value.func.value.id == "__all__"
          and node.value.func.attr in ("extend", "append") and node.value.args):
        value, add = node.value.args[0], True
    else:
        return None
    if not add and names is not None:
        own = _py_all_self(value, names)
        if own is not None:
            return own[0], dynamic or own[1], own[1]
    unread, listed = _py_all_unread(value), _literal_names(value)
    if add:
        return (names or []) + (listed or []), dynamic or unread, unread
    if keep and listed is None and names is not None:
        return names, True, unread
    return listed, unread, unread


def _py_all_unread_line(text: str) -> int | None:
    """The line of the first statement that builds `__all__` from a part
    that is no string literal, whose names no reader of this file alone can
    list (a value that reads only the module's own `__all__`, such as
    `sorted(__all__)` after a list, is no such part: see _py_all_step);
    None when there is none or the module does not parse. It reads
    `__all__` as quick mode does (`keep`)."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return None
    names, dynamic = None, False
    for node in _module_statements(tree.body):
        step = _py_all_step(node, names, dynamic, keep=True)
        if step is not None:
            names, dynamic, unread = step
            if unread:
                return node.lineno
    return None


def scan_exports_python(content: str, source_file: str, warnings: list[str] | None = None,
                        unlisted: list[dict] | None = None, tops: Iterable[str] = ()) -> list[dict]:
    """The names a Python entry file exports (see "Quick mode" above), read
    with full mode's module reader: __all__ when the module has one, else
    its public definitions and the names it imports from its own
    package. `tops`, for a followed module: the folders of the packages it
    was followed from. An absolute star import from one of them is noted,
    not followed, unless the module is an __init__.py that can name its own
    package so. Beside an import that names the package by more of its
    folders it is another library's, as in full mode (`openai` beside
    `llama_index.llms.openai.utils`)."""
    try:
        all_names, bound, stars = _py_bindings(content, whole=False)
    except SyntaxError as exc:
        _note(warnings, f"{source_file}: this Python cannot parse it ({exc.msg}, line {exc.lineno}); "
                        "its names are read from its text")
        all_names, bound, stars = _py_text_bindings(content, whole=False)
    # The package an __init__.py opens, whose own modules its absolute imports
    # can name: by any trailing run of its folders, as a nested or namespace
    # package is imported (storage, cloud.storage, acme.cloud.storage).
    package = posixpath.dirname(source_file) if posixpath.basename(source_file) == "__init__.py" else ""

    def own(module: str | None, level: int) -> bool:
        return level > 0 or bool(_py_own_runs(package, module))

    unread = _py_all_unread_line(content)
    if unread is not None:
        _note(warnings, f"{source_file} line {unread}: `__all__` takes names quick mode cannot read (another "
                        "module's `__all__`, or a list built at run time): read the names it exports by eye")
    if all_names is not None:
        return [{"name": name, "type": _py_export_type(bound.get(name)), "source_file": source_file}
                for name in dict.fromkeys(all_names) if name.isidentifier() and not name.startswith("_")]
    found: list[tuple[int, str, str]] = []
    for name, binding in bound.items():
        if name.startswith("_"):
            continue
        if binding["kind"] == "definition" and binding.get("form", "def") in ("def", "class"):
            found.append((binding["line"], name, binding.get("form", "def")))
        elif binding["kind"] == "import" and own(binding["module"], binding["level"]):
            found.append((binding["line"], name, "re-export"))

    def depth(top: str, module: str) -> int:
        """By how many of its folders at least `module` names a module of the package in `top`, 0 when it names none."""
        return next((run.count(".") + 1 for _, run in _py_own_runs(top, module) if run != module), 0)

    names = {b["module"] for b in (*bound.values(), *stars) if b.get("module") and not b["level"]}
    least = {top: max([1, *(depth(top, name) for name in names if not name.startswith("src."))]) for top in tops}
    for star in stars:
        top = None if own(star["module"], star["level"]) else next(
            (top for top in tops if depth(top, star["module"]) >= least[top]), "")
        if top != "":
            source = "." * star["level"] + (star["module"] or "")
            _note_unlisted(warnings, unlisted, source_file, star["line"], f"from {source} import *", source,
                           ("python", star["level"], star["module"], top))
    return _exports(found, source_file)


# A `#[macro_export]` macro, exported at the crate root wherever it sits;
# other attributes may stand between the two.
_RUST_MACRO_EXPORT_RE = re.compile(
    r"^[ \t]*#\[macro_export\b[^\]]*\](?:\s*#\[[^\]]*\])*\s*macro_rules!\s*((?:r#)?[A-Za-z_]\w*)", re.M)


def scan_exports_rust(content: str, source_file: str, warnings: list[str] | None = None,
                      unlisted: list[dict] | None = None) -> list[dict]:
    """The names a Rust entry file exports (see "Quick mode" above): its
    column-0 unrestricted `pub` items, `#[macro_export]` macros and `pub
    use` names, read with full mode's readers from its text with comments
    and strings blanked."""
    code = _blank(content, "rust")
    found = [(line, name, kind) for name, kind, line in _rust_items(code)]
    found += [(_line_of(code, m.start(1)), m.group(1), "macro") for m in _RUST_MACRO_EXPORT_RE.finditer(code)]
    for use in _RUST_USE_RE.finditer(code):
        line = _line_of(code, use.start())
        for path, alias, glob in _rust_use_leaves(use.group(1)):
            if path and path[-1] == "self" and not glob:
                path = path[:-1]
            if not path or alias == "_":
                continue
            if glob:
                _note_unlisted(warnings, unlisted, source_file, line, f"pub use {'::'.join(path)}::*",
                               "::".join(path))
            else:
                found.append((line, alias or path[-1], "re-export"))
    return _exports(found, source_file)


def scan_exports_go(content: str, source_file: str, warnings: list[str] | None = None,
                    unlisted: list[dict] | None = None) -> list[dict]:
    out: list[dict] = []
    for m in re.finditer(r"^(func|type|var|const)\s+([A-Z]\w*)", content, re.MULTILINE):
        out.append({"name": m.group(2), "type": m.group(1), "source_file": source_file})
    return out


_JAVA_PUBLIC_RE = re.compile(
    r"^\s*public\s+(?:static\s+|final\s+|abstract\s+)*(class|interface|enum|record)\s+(\w+)",
    re.MULTILINE,
)
_JAVA_ANNOTATION_RE = re.compile(
    r"^\s*@(RestController|Service|Component|Configuration|Controller|Repository|Bean)\b",
    re.MULTILINE,
)


def scan_exports_java(content: str, source_file: str, warnings: list[str] | None = None,
                      unlisted: list[dict] | None = None) -> list[dict]:
    out: list[dict] = []
    seen: set[str] = set()
    for m in _JAVA_PUBLIC_RE.finditer(content):
        name = m.group(2)
        if name in seen:
            continue
        seen.add(name)
        out.append({"name": name, "type": m.group(1), "source_file": source_file})
    # Annotation-marked classes (Spring/Jakarta CDI): find the annotation, then
    # the next class/interface/enum/record declaration after it.
    for m in _JAVA_ANNOTATION_RE.finditer(content):
        annotation = m.group(1)
        tail = content[m.end():]
        m2 = re.search(r"\b(class|interface|enum|record)\s+(\w+)", tail)
        if m2:
            name = m2.group(2)
            if name not in seen:
                seen.add(name)
                out.append({"name": name, "type": annotation.lower(), "source_file": source_file})
    return out


_KOTLIN_DECL_RE = re.compile(
    r"^(?!\s*(?:internal|private)\b)"
    r"\s*(?:open\s+|sealed\s+|data\s+|abstract\s+)*"
    r"(fun|class|object|interface)\s+(\w+)",
    re.MULTILINE,
)


def scan_exports_kotlin(content: str, source_file: str, warnings: list[str] | None = None,
                        unlisted: list[dict] | None = None) -> list[dict]:
    """Kotlin defaults to public: omit internal/private declarations."""
    out: list[dict] = []
    seen: set[str] = set()
    for m in _KOTLIN_DECL_RE.finditer(content):
        name = m.group(2)
        if name in seen:
            continue
        seen.add(name)
        out.append({"name": name, "type": m.group(1), "source_file": source_file})
    return out


# Swift declarations are public only when explicitly marked `public`/`open`
# (the default is internal). The lazy `[^\n]*?` skips intervening modifiers
# (final/static/class-method/@attributes) between the access keyword and the
# declaration keyword.
_SWIFT_DECL_RE = re.compile(
    r"^\s*(?:public|open)\b[^\n]*?\b"
    r"(func|class|struct|enum|protocol|actor|typealias|var|let)\s+([A-Za-z_]\w*)",
    re.MULTILINE,
)
_SWIFT_DECL_KEYWORDS = {
    "func", "class", "struct", "enum", "protocol", "actor", "typealias", "var", "let",
}


def scan_exports_swift(content: str, source_file: str, warnings: list[str] | None = None,
                       unlisted: list[dict] | None = None) -> list[dict]:
    """Swift defaults to internal: emit only public/open declarations."""
    out: list[dict] = []
    seen: set[str] = set()
    for m in _SWIFT_DECL_RE.finditer(content):
        name = m.group(2)
        # Guard the rare `public class func foo` case where the lazy skip stops
        # on the `class` modifier and captures the next keyword as the name.
        if name in _SWIFT_DECL_KEYWORDS or name in seen:
            continue
        seen.add(name)
        out.append({"name": name, "type": m.group(1), "source_file": source_file})
    return out


# --------------------------------------------------------------------------
# Orchestrator
# --------------------------------------------------------------------------

ManifestParser = Callable[[str], dict]
# (content, source file, warnings, unlisted): a scanner may note a form it
# cannot list, and record each statement whose names another module gives.
ExportScanner = Callable[[str, str, list[str], list[dict]], list[dict]]

# The languages whose public declarations are public in whatever file they
# sit: --all-sources reads every source file of theirs, and each export is
# one in `export_count` (two packages' `Builder` are two public types).
ALL_SOURCES_LANGUAGES = ("java", "kotlin", "swift")

LANGUAGE_DISPATCH: dict[str, tuple[ManifestParser, ExportScanner]] = {
    "js": (parse_package_json, scan_exports_js),
    "ts": (parse_package_json, scan_exports_js),
    "javascript": (parse_package_json, scan_exports_js),
    "typescript": (parse_package_json, scan_exports_js),
    "python": (parse_pyproject_toml, scan_exports_python),
    "rust": (parse_cargo_toml, scan_exports_rust),
    "go": (parse_go_mod, scan_exports_go),
    "java": (parse_pom_xml, scan_exports_java),
    "kotlin": (parse_gradle, scan_exports_kotlin),
    "swift": (parse_package_swift, scan_exports_swift),
}


def _select_manifest_parser(language: str, manifest_path: str) -> ManifestParser:
    """Pick the right manifest parser, special-casing Python's setup.py and setup.cfg."""
    if language == "python" and manifest_path.endswith("setup.py"):
        return parse_setup_py
    if language == "python" and manifest_path.endswith("setup.cfg"):
        return parse_setup_cfg
    return LANGUAGE_DISPATCH[language][0]


# Release-time placeholder versions that appear in committed manifests but
# resolve to a real version only at publish time. Briefs that silently inherit
# these as the resolved version produce skills tagged with garbage version
# strings; surface them at brief-creation instead.
_PLACEHOLDER_VERSION_PREFIXES = ("workspace:",)
_PLACEHOLDER_VERSION_EXACTS = frozenset({"0.0.0-development", "0.0.0-semantically-released"})
# A version whose every number is 0 (0.0.0, 0.0.0-dev, 0.0.0.dev0, 0.0.0+local) or whose major is three or more
# nines and every other number 0 (999.0.0): what a release workflow replaces, such as the workspace Cargo.toml
# maturin reads for a `dynamic = ["version"]` pyproject.toml, or poetry-dynamic-versioning's 0.0.0.
_PLACEHOLDER_VERSION_RE = re.compile(r"v?(?:0+|9{3,})(?:\.0+){1,3}(?:[-+][0-9a-z.+-]*|\.?[a-z][0-9a-z.+-]*)?")


def _detect_placeholder_version(version: str | None) -> str | None:
    """Return the original placeholder string if `version` is a known release-time sentinel, else None."""
    if not version or not isinstance(version, str):
        return None
    v = version.strip().lower()
    if v in _PLACEHOLDER_VERSION_EXACTS or _PLACEHOLDER_VERSION_RE.fullmatch(v):
        return version
    if any(v.startswith(prefix) for prefix in _PLACEHOLDER_VERSION_PREFIXES):
        return version
    return None


# The repository writes its version, and the steps type it into commands and name folders after it. No release's
# version holds one of these characters, which SKF does not take in a version; pom.xml's `${revision}` does. A shell acts
# on most of them, on some inside quotes and on others outside them; a curly quote and most control characters are plain
# text to it. The set is for a value that stands between quotes: a bare position also needs the characters the docstring
# of _can_be_typed in skf-skill-inventory.py names. White space around a version is no part of it.
_VERSION_SHELL_RE = re.compile(r"[\"'`$\\;&|<>()\s\x00-\x1f\x7f\u2018-\u201f]")


def _unusable_version(version: object) -> bool:
    """True for a version that is stated and cannot be used: it holds a character of _VERSION_SHELL_RE."""
    return isinstance(version, str) and _VERSION_SHELL_RE.search(version.strip()) is not None


def _literal_version(version: object, warnings: list[str]) -> str | None:
    """The version the manifest writes as a literal string, else None.

    A placeholder and a version that is not a string (Cargo's
    `version = { workspace = true }`, which the workspace root's Cargo.toml
    holds) give None with a warning, so the output's `version` is a string
    or null, which --resolve-version looks up. So does a version with a
    character SKF does not take (_unusable_version), in whose place nothing is
    looked up."""
    if version in (None, ""):
        return None
    if not isinstance(version, str):
        if isinstance(version, dict) and version.get("workspace") is True:
            warnings.append(
                "manifest version is inherited from the workspace (version.workspace = true), "
                "which the workspace root's Cargo.toml holds, so the manifest states none"
            )
        else:
            warnings.append(f"manifest version {version!r} is not a string, so the manifest states none")
        return None
    placeholder = _detect_placeholder_version(version)
    if placeholder is not None:
        warnings.append(
            f"manifest version {placeholder!r} is a release-time placeholder "
            f"(workspace protocol, semantic-release sentinel, or a version such as 0.0.0 or 999.0.0 "
            f"that a release replaces) and is not a real version, so the manifest states none"
        )
        return None
    if _unusable_version(version):
        warnings.append(f"manifest version {version!r} holds a character SKF does not take in a version, "
                        f"so it is not used")
        return None
    return version.strip()


def _parse_manifest(language: str, manifest: dict, warnings: list[str]) -> dict:
    """The facts of the payload's manifest, {} with a warning when it has no content or does not parse."""
    path, content = (manifest.get("path") or "").strip(), manifest.get("content") or ""
    if not content:
        warnings.append("no manifest content provided; metadata will be empty")
        return {}
    parsed = _select_manifest_parser(language, path)(content)
    if "_parse_error" in parsed:
        warnings.append(parsed["_parse_error"])
        return {}
    return parsed


def _export_count(language: str, exports: list[dict]) -> int:
    """`export_count`: every export for the ALL_SOURCES_LANGUAGES (each
    scanner lists a name once per file), else the distinct names, a name
    two entry files export counting once."""
    names = [e["name"] for e in exports if isinstance(e.get("name"), str) and e["name"]]
    return len(names) if language in ALL_SOURCES_LANGUAGES else len(set(names))


def extract(payload: dict) -> dict:
    """Orchestrate manifest parse + export scan for one logical package."""
    warnings: list[str] = []
    language = (payload.get("language") or "").lower()
    if language not in LANGUAGE_DISPATCH:
        return {"_error": f"unknown language: {language!r}; expected one of {sorted(LANGUAGE_DISPATCH)}"}

    manifest = payload.get("manifest") or {}
    manifest_path = (manifest.get("path") or "").strip()
    parsed = _parse_manifest(language, manifest, warnings)
    parsed["version"] = _literal_version(parsed.get("version"), warnings)

    _, scanner = LANGUAGE_DISPATCH[language]
    package = parsed.get("name") if isinstance(parsed.get("name"), str) and parsed.get("name") else None
    exports: list[dict] = []
    unlisted: list[dict] = []
    entry_paths: set[str] = set()
    tops = [posixpath.dirname(entry.get("path") or "") for entry in payload.get("entries") or []
            if isinstance(entry, dict) and not entry.get("followed")]
    for entry in payload.get("entries") or []:
        if not isinstance(entry, dict):
            continue
        content = entry.get("content") or ""
        path = entry.get("path") or ""
        entry_paths.add(path)
        if not content:
            continue
        try:
            if scanner is scan_exports_js:
                # `export *` passes on no default export; a `declare module` block of the package's own name
                # declares its names
                exports.extend(scan_exports_js(content, path, warnings, unlisted,
                                               defaults=not entry.get("followed"), package=package))
            elif scanner is scan_exports_python and entry.get("followed"):
                exports.extend(scan_exports_python(content, path, warnings, unlisted,
                                                   [top for top in tops if path.startswith(f"{top}/")]))
            else:
                exports.extend(scanner(content, path, warnings, unlisted))
        except Exception as e:  # noqa: BLE001 (best-effort: scanner errors are warnings, not fatal)
            warnings.append(f"export scan failed for {path}: {e}")

    dependencies = parsed.get("dependencies", [])
    result = {
        "language": language,
        "package_name": parsed.get("name"),
        "version": parsed.get("version"),
        "description": parsed.get("description"),
        "exports": exports,
        "export_count": _export_count(language, exports),
        "dependencies": dependencies,
        "dependency_count": len(dependencies),
        "modules": parsed.get("modules", []),
        "module_folders": [_module_folder(manifest_path, module) for module in parsed.get("modules", [])],
        "warnings": warnings,
        "unlisted": _resolve_unlisted(unlisted, payload.get("tree"), entry_paths, warnings),
        "reexport_files": [],  # set from the files with --source-root (_reexport_files)
    }
    if "_extra" in parsed:
        result["extra"] = parsed["_extra"]
    return result


def _module_folder(manifest_path: str, module: str) -> str:
    """The folder of a Maven or Gradle module in the repository: the
    manifest's folder joined with the module, a Gradle `core:api` read as
    `core/api`."""
    joined = posixpath.join(posixpath.dirname(manifest_path), module.strip(":").replace(":", "/"))
    return posixpath.normpath(joined)


def _resolve_unlisted(unlisted: list[dict], tree: object, entry_paths: set[str],
                      warnings: list[str]) -> list[dict]:
    """The `unlisted` records, each with its `module_file`: the file in the
    listing (`tree`) that the statement's module names, by full mode's
    resolvers (resolve_js_module for `export * from` and `module.exports =
    require(...)`, _py_module_file for a Python star import), else None, as
    it is for a star import that is noted, not followed. A
    record whose module is already an entry file is dropped with its
    warning: its names are read. Without a listing every module_file is
    None, since only the entry files are known."""
    listed = set(tree) if isinstance(tree, list) else None
    known = (listed or set()) | entry_paths
    records = []
    for item in unlisted:
        module, message = item.pop("_module"), item.pop("_warning")
        module_file = None
        if module and module[0] == "js":
            module_file = resolve_js_module(module[1], item["file"], known)
        elif module and module[0] == "python":
            _, level, name, top = module
            module_file = _py_module_file(posixpath.dirname(item["file"]) if top is None else top, level, name, known)
        if module_file is not None and module_file in entry_paths:
            if message in warnings:
                warnings.remove(message)
            continue
        noted_only = bool(module) and module[0] == "python" and module[3] is not None
        item["module_file"] = module_file if listed is not None and not noted_only else None
        records.append(item)
    return records


# --------------------------------------------------------------------------
# Full mode: the ast-grep recipe runner
# --------------------------------------------------------------------------

RECIPES_FILE = Path(__file__).resolve().parent / "shared" / "data" / "ast-grep-recipes.yaml"
RECIPE_SETS = ("standard", "component-library")
RECIPE_LANGUAGES = ("python", "typescript", "tsx", "javascript", "rust", "go")
EXPORT_TYPES = ("function", "class", "const", "interface", "type", "enum", "re-export")
TIERS = ("Quick", "Forge", "Forge+", "Deep")

# A file's extension -> its language here: the ast-grep language its
# recipes run in, or `vue`, a file ast-grep reads as HTML through the
# scratch sgconfig.yml, where the typescript and tsx recipes run in its
# <script> blocks (the Vue note in extraction-patterns-by-hand.md).
EXTENSION_LANGUAGES = {
    ".py": "python",
    ".pyi": "python",
    ".ts": "typescript",
    ".mts": "typescript",
    ".cts": "typescript",
    ".tsx": "tsx",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".rs": "rust",
    ".go": "go",
    ".vue": "vue",
}
JS_FAMILY = ("typescript", "tsx", "javascript", "vue")
# A file language -> the language family whose entry points declare its
# exports: TypeScript, JavaScript and .vue files share package.json barrels.
FAMILY_OF = {
    "python": "python",
    "typescript": "javascript",
    "tsx": "javascript",
    "javascript": "javascript",
    "vue": "javascript",
    "rust": "rust",
    "go": "go",
}
FAMILIES = ("javascript", "python", "rust", "go")
# --language (or a brief's language) -> the file languages it selects.
LANGUAGE_FAMILIES = {
    "python": ("python",),
    "rust": ("rust",),
    "go": ("go",),
    "golang": ("go",),
    **{name: JS_FAMILY for name in ("typescript", "ts", "tsx", "javascript", "js", "jsx", "vue")},
}
# Source files no recipe reads, counted in `files_without_recipes`.
NO_RECIPE_EXTENSIONS = frozenset({
    ".java", ".kt", ".kts", ".swift", ".rb", ".php", ".cs", ".scala", ".c", ".h",
    ".cc", ".cpp", ".hpp", ".m", ".mm", ".dart", ".ex", ".exs", ".lua", ".zig",
})
DEFAULT_HEAD_CAP = 200
# (tier, scope type) -> head cap, as extraction-patterns.md's head cap
# selection sets it; DEFAULT_HEAD_CAP otherwise.
HEAD_CAPS = {
    ("Forge+", "full-library"): 500,
    ("Deep", "full-library"): 500,
    ("Forge+", "component-library"): 300,
    ("Deep", "component-library"): 300,
}
SCAN_TIMEOUT_SEC = 600  # per ast-grep call
# The whole run's limit (--timeout), below the 10-minute cap many agents put
# on one shell call, so the JSON is written before the shell stops the run.
DEFAULT_TIMEOUT_SEC = 540
# The most source lines one export's `signature` spans (a formatter splits a
# long parameter list one parameter per line).
SIGNATURE_MAX_LINES = 40
# The characters of the longest source line an export holds whole: no line a
# person writes is as long, a bundle's one line is, and each of its exports
# would hold all of it. LINE_KEPT are kept of a longer one from its start, and
# as many from LINE_LEAD before the export's name on.
LINE_MAX = 10000
LINE_KEPT = 1000
LINE_LEAD = 100
# Characters of file paths per ast-grep call: Windows caps a whole command
# line at 32,767 characters.
ARGV_BUDGET = 24000
SGCONFIG = 'ruleDirs: []\nlanguageGlobs:\n  html: ["*.vue"]\n'
# Rules a scan runs beside the recipes; a match of one is never an export.
SYNTAX_ERROR_RULE = "skf-syntax-error"
STAR_RULE = "skf-star-reexport"
IMPORT_NAMED_RULE = "skf-import-named"
IMPORT_DEFAULT_RULE = "skf-import-default"
IMPORT_NAMESPACE_RULE = "skf-import-namespace"
IMPORT_RULES = (IMPORT_NAMED_RULE, IMPORT_DEFAULT_RULE, IMPORT_NAMESPACE_RULE)
BINDING_RULE = "skf-binding"  # skf-binding-<form>: a top-level binding a local list names
# The build folders a package.json target can name when the build output is
# not committed (`dist/index.js`): the target maps back to its source.
BUILD_DIRS = frozenset({"dist", "build", "lib", "out", "esm", "cjs", "es", "module", "umd", "types", "typings"})
JS_SOURCE_EXTENSIONS = (".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs")
JS_RESOLVE_EXTENSIONS = (
    ".ts", ".tsx", ".d.ts", ".mts", ".d.mts", ".cts", ".d.cts", ".js", ".jsx", ".mjs", ".cjs",
)
# A `.js` import specifier names its TypeScript source (`./x.js` -> x.ts).
JS_SOURCE_OF = {
    ".js": (".ts", ".tsx", ".d.ts"),
    ".jsx": (".tsx",),
    ".mjs": (".mts", ".d.mts"),
    ".cjs": (".cts", ".d.cts"),
}
JS_TARGET_SUFFIXES = (".d.mts", ".d.cts", ".d.ts", ".mjs", ".cjs", ".jsx", ".js", ".mts", ".cts", ".tsx", ".ts")
PACKAGE_ENTRY_FIELDS = ("types", "typings", "module", "main", "browser")
WORKSPACE_MANIFESTS = ("package.json", "pnpm-workspace.yaml", "lerna.json", "Cargo.toml", "rush.json", "nx.json")
# The arms under which a curated count can be stored as stats.effective_denominator.
DENOMINATOR_ARMS = ("monorepo", "specific_modules", "multi_subpath_exports")


class RunnerError(Exception):
    """An input full mode cannot use (exit 2)."""


class _Clock:
    """The --timeout of one full run: the seconds left before it runs out."""

    def __init__(self, seconds: float):
        self.seconds = seconds
        self.end = time.monotonic() + seconds

    def left(self) -> float:
        return self.end - time.monotonic()


_SIBLINGS: dict[str, object] = {}


def _sibling(filename: str):
    """A helper installed beside this script, loaded once as a module:
    skf-source-tree.py (git without the caller's hooks and git variables,
    and a tool lookup that never takes a shim planted in the current
    folder), skf-resolve-authoritative-files.py (the brief's YAML and glob
    rules), skf-detect-workspaces.py (monorepo detection), and
    skf-scan-manifests.py and skf-skill-inventory.py (--package-name's
    manifests and skill names). Raises RunnerError."""
    module = _SIBLINGS.get(filename)
    if module is None:
        path = Path(__file__).resolve().parent / filename
        name = "skf_" + filename.removeprefix("skf-").removesuffix(".py").replace("-", "_")
        spec = importlib.util.spec_from_file_location(name, path)
        if spec is None or spec.loader is None:
            raise RunnerError(f"cannot load {filename} beside {Path(__file__).name}")
        module = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(module)
        except (OSError, ImportError, SyntaxError) as exc:
            raise RunnerError(f"cannot load {filename} beside {Path(__file__).name}: {exc}") from exc
        _SIBLINGS[filename] = module
    return module


def _yaml():
    try:
        import yaml  # for a brief and the recipes only; `uv run` installs it from the header
    except ImportError as exc:
        raise RunnerError("full mode reads YAML with PyYAML: run the helper with `uv run`") from exc
    return yaml


def _norm(path: object) -> str:
    """A path or glob as the runner compares them: forward slashes, no
    leading `./` or `/`."""
    text = str(path or "").strip().replace("\\", "/")
    while text.startswith("./"):
        text = text[2:]
    return text.lstrip("/")


def _line_of(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


# --------------------------------------------------------------------------
# Recipes
# --------------------------------------------------------------------------


def _recipe_problem(doc: object) -> str | None:
    """Why `doc` is not a recipe the runner can run, or None."""
    if not isinstance(doc, dict) or not isinstance(doc.get("id"), str) or not doc["id"]:
        return "a document that is not a recipe with an id"
    rid, rule, meta = doc["id"], doc.get("rule"), doc.get("metadata")
    if doc.get("language") not in RECIPE_LANGUAGES or not isinstance(rule, dict) or not isinstance(rule.get("kind"), str):
        return f"{rid}: a language the runner does not know, or a rule that names no kind"
    if not isinstance(meta, dict):
        return f"{rid}: no metadata"
    languages, sets = meta.get("languages"), meta.get("sets")
    if (not isinstance(languages, list) or not languages or languages[0] != doc["language"]
            or not all(language in RECIPE_LANGUAGES for language in languages)):
        return f"{rid}: metadata.languages must list its own language first, then other recipe languages"
    if not isinstance(sets, list) or not sets or not all(s in RECIPE_SETS for s in sets):
        return f"{rid}: metadata.sets must list {' or '.join(RECIPE_SETS)}"
    types = meta.get("export_type")
    types = types if isinstance(types, list) else [types]
    if not types or not all(t in EXPORT_TYPES for t in types):
        return f"{rid}: metadata.export_type must be one of {', '.join(EXPORT_TYPES)}, or a list of them"
    prefer = meta.get("prefer_over", [])
    if not isinstance(prefer, list) or not all(isinstance(p, str) for p in prefer):
        return f"{rid}: metadata.prefer_over must be a list of recipe ids"
    return None


def load_recipe_file(path: Path) -> list[dict]:
    """The recipes in `path`, in file order, each checked for the metadata
    the runner reads: the `recipes` list of a YAML mapping (the module's
    data file), a list, or one recipe per YAML document, as kind-at reads
    them. Raises RunnerError."""
    yaml = _yaml()
    try:
        loaded = list(yaml.safe_load_all(path.read_text(encoding="utf-8")))
    except (OSError, UnicodeDecodeError) as exc:
        raise RunnerError(f"cannot read recipes {path}: {exc}") from exc
    except yaml.YAMLError as exc:
        raise RunnerError(f"malformed YAML in recipes {path}: {exc}") from exc
    docs: list[object] = []
    for doc in loaded:
        if isinstance(doc, dict) and isinstance(doc.get("recipes"), list):
            docs.extend(doc["recipes"])
        elif isinstance(doc, list):
            docs.extend(doc)
        elif doc is not None:
            docs.append(doc)
    if not docs:
        raise RunnerError(f"no recipe in {path}")
    seen: set[tuple[str, str]] = set()
    for doc in docs:
        problem = _recipe_problem(doc)
        for language in [] if problem else doc["metadata"]["languages"]:
            if (doc["id"], language) in seen:
                problem = f"{doc['id']} runs in {language} twice"
            seen.add((doc["id"], language))
        if problem is not None:
            raise RunnerError(f"recipes {path}: {problem}")
    return docs


def _forms(recipes: list[dict]) -> dict[tuple[str, str], dict]:
    """(recipe id, language) -> the recipe form that runs in that language."""
    return {(r["id"], language): r for r in recipes for language in r["metadata"]["languages"]}


def _recipe_rules(recipes: list[dict], languages: set[str]) -> list[dict]:
    """One ast-grep rule per recipe form and language it runs in, among
    `languages`, with `language` rewritten and the metadata left out."""
    rules = []
    for recipe in recipes:
        for language in recipe["metadata"]["languages"]:
            if language in languages:
                rule = {k: v for k, v in recipe.items() if k != "metadata"}
                rule["language"] = language
                rules.append(rule)
    return rules


def _syntax_error_rule(language: str) -> dict:
    """An outermost ERROR node: code the parser could not read."""
    return {"id": SYNTAX_ERROR_RULE, "language": language,
            "rule": {"kind": "ERROR", "not": {"inside": {"kind": "ERROR", "stopBy": "end"}}}}


def _trace_rules(language: str) -> list[dict]:
    """A JS/TS file's `export * from` statements and its imported names,
    which one-level re-export tracing follows."""
    source = {"field": "source", "has": {"kind": "string_fragment", "pattern": "$SOURCE"}}
    clause = {"kind": "import_clause",
              "inside": {"kind": "import_statement", "inside": {"kind": "program"}, "has": source}}
    named = {"kind": "import_specifier", "inside": {"kind": "named_imports", "inside": clause},
             "any": [{"has": {"field": "alias", "pattern": "$NAME"}},
                     {"all": [{"not": {"has": {"field": "alias", "regex": "."}}},
                              {"has": {"field": "name", "pattern": "$NAME"}}]}]}
    star = {"kind": "export_statement", "inside": {"kind": "program"}, "has": source,
            "not": {"any": [{"has": {"kind": "export_clause"}}, {"has": {"kind": "namespace_export"}}]}}
    return [
        {"id": STAR_RULE, "language": language, "rule": star},
        {"id": IMPORT_NAMED_RULE, "language": language, "rule": named},
        {"id": IMPORT_DEFAULT_RULE, "language": language,
         "rule": {"kind": "identifier", "pattern": "$NAME", "inside": clause}},
        {"id": IMPORT_NAMESPACE_RULE, "language": language,
         "rule": {"kind": "identifier", "pattern": "$NAME",
                  "inside": {"kind": "namespace_import", "inside": clause}}},
    ]


# A binding's form -> the export type the recipes record for it exported in
# place, most telling first (a const bound to an arrow function or a
# function expression is a function; an import is a re-export).
BINDING_TYPES = {"function": "function", "class": "class", "enum": "enum", "arrow": "function",
                 "const": "const", "interface": "interface", "type": "type", "import": "re-export"}


def _binding_rules(language: str) -> list[dict]:
    """A JS/TS file's top-level bindings (outside every block and class
    body), one rule per form, whose id ends in it: the types a local
    `export { ... }` list's items take. TypeScript only kinds stay out of
    a javascript rule, which ast-grep would refuse."""
    top = {"not": {"inside": {"any": [{"kind": "statement_block"}, {"kind": "class_body"}], "stopBy": "end"}}}
    named = {"has": {"field": "name", "pattern": "$NAME"}}
    ts = language != "javascript"
    kinds = {
        "function": ["function_declaration", "generator_function_declaration"] + (["function_signature"] if ts else []),
        "class": ["class_declaration"] + (["abstract_class_declaration"] if ts else []),
        "interface": ["interface_declaration"] if ts else [],
        "type": ["type_alias_declaration"] if ts else [],
        "enum": ["enum_declaration"] if ts else [],
    }
    rules = [{"id": f"{BINDING_RULE}-{form}", "language": language,
              "rule": {"any": [{"kind": kind} for kind in found], **named, **top}}
             for form, found in kinds.items() if found]
    declarator = {"kind": "variable_declarator",
                  "has": {"field": "name", "kind": "identifier", "pattern": "$NAME"}, **top}
    value = {"has": {"field": "value", "any": [{"kind": "arrow_function"}, {"kind": "function_expression"},
                                               {"kind": "generator_function"}]}}
    rules.append({"id": f"{BINDING_RULE}-arrow", "language": language, "rule": dict(declarator, all=[value])})
    rules.append({"id": f"{BINDING_RULE}-const", "language": language, "rule": declarator})
    return rules + [r for r in _trace_rules(language) if r["id"] in IMPORT_RULES]


def _bindings(matches: list[dict]) -> dict[tuple[str, str], dict]:
    """(file, name) -> the top-level binding `name` has in that file, from
    the matches of _binding_rules: its form, the export type BINDING_TYPES
    gives it (`type`), and the `line` and `signature_line` of its match. Of
    several matches of the winning form (an overload set's signatures), the
    lowest line wins, the line merge_exports keeps for a name."""
    rank = list(BINDING_TYPES)
    best: dict[tuple[str, str], tuple[tuple[int, int], dict]] = {}
    for m in matches:
        form = "import" if m["rule"] in IMPORT_RULES else m["rule"].removeprefix(f"{BINDING_RULE}-")
        if form in BINDING_TYPES and m["name"]:
            key, order = (m["file"], m["name"]), (rank.index(form), m["line"])
            if key not in best or order < best[key][0]:
                best[key] = (order, {"form": form, "type": BINDING_TYPES[form], "line": m["line"],
                                     "signature_line": cut_line(m["signature_line"], m["at"])})
    return {key: binding for key, (_, binding) in best.items()}


# --------------------------------------------------------------------------
# Files in scope
# --------------------------------------------------------------------------


def _hidden(path: str) -> bool:
    return any(part.startswith(".") for part in path.split("/"))


def _git_files(root: Path) -> list[str] | None:
    """The files git lists under `root` (tracked, and untracked but not
    ignored), or None when git is missing or `root` is no work tree."""
    try:
        res = _sibling("skf-source-tree.py")._git(
            root, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    except RunnerError:
        return None
    if res is None or res[0] != 0:
        return None
    files = []
    for raw in res[1].split(b"\0"):
        rel = os.fsdecode(raw).replace("\\", "/") if raw else ""
        if rel and (root / rel).is_file() and not (root / rel).is_symlink():
            files.append(rel)
    return files


def _walked_files(root: Path) -> list[str]:
    files = []
    for dirpath, dirnames, filenames in os.walk(root):
        rel_dir = os.path.relpath(dirpath, root).replace(os.sep, "/")
        rel_dir = "" if rel_dir == "." else rel_dir
        dirnames[:] = sorted(d for d in dirnames
                             if not d.startswith(".") and not os.path.islink(os.path.join(dirpath, d)))
        for name in filenames:
            if not name.startswith(".") and not os.path.islink(os.path.join(dirpath, name)):
                files.append(f"{rel_dir}/{name}" if rel_dir else name)
    return files


def list_tree(root: Path) -> list[str]:
    """The files under `root` a scan may read, as sorted POSIX paths
    relative to it: those git lists when `root` is in a git work tree (so
    .gitignore holds, as in ast-grep's own walk), else every file, as when
    git lists none (a folder the work tree ignores). Hidden entries and
    symbolic links are left out either way."""
    listed = _git_files(root) or _walked_files(root)
    return sorted(p for p in listed if not _hidden(p))


def _file_language(path: str) -> str | None:
    return EXTENSION_LANGUAGES.get(posixpath.splitext(path)[1].lower())


def _rule_languages(file_language: str) -> tuple[str, ...]:
    """The recipe languages that run in a file of `file_language`."""
    return ("typescript", "tsx") if file_language == "vue" else (file_language,)


def _wanted_languages(values: list[str]) -> tuple[set[str], list[str]]:
    """The file languages the --language values select, and the values no
    recipe language family knows. No value selects every language."""
    if not values:
        return set(EXTENSION_LANGUAGES.values()), []
    wanted: set[str] = set()
    unknown = []
    for value in values:
        family = LANGUAGE_FAMILIES.get(str(value).strip().lower())
        if family is None:
            unknown.append(str(value))
        else:
            wanted.update(family)
    return wanted, unknown


def _read_file_list(path: Path) -> list[str]:
    """--files-from: a JSON list of paths when the whole text is one, else
    one path per line, so a first path such as `[slug]/page.tsx` is a path."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise RunnerError(f"cannot read file list {path}: {exc}") from exc
    items = None
    if text.lstrip().startswith("["):
        try:
            value = json.loads(text)
        except ValueError:
            value = None
        if isinstance(value, list) and all(isinstance(item, str) for item in value):
            items = value
    if items is None:
        items = text.split("\n")  # a path may hold a U+2028, where splitlines() would cut it
    return list(dict.fromkeys(rel for rel in (_norm(item) for item in items) if rel))


def _read_brief(path: Path) -> dict:
    """The scope fields and language of a skill brief."""
    yaml = _yaml()
    parse_brief_yaml = _sibling("skf-resolve-authoritative-files.py").parse_brief_yaml
    try:
        data = parse_brief_yaml(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as exc:
        raise RunnerError(f"cannot read brief {path}: {exc}") from exc
    except yaml.YAMLError as exc:
        raise RunnerError(f"brief {path} is not valid YAML: {exc}") from exc
    if not isinstance(data, dict):
        raise RunnerError(f"brief {path} is not a YAML mapping")
    scope = data.get("scope") if isinstance(data.get("scope"), dict) else {}

    def strings(value: object) -> list[str]:
        return [v for v in value if isinstance(v, str)] if isinstance(value, list) else []

    return {
        "language": data.get("language") if isinstance(data.get("language"), str) else None,
        "type": scope.get("type") if isinstance(scope.get("type"), str) else None,
        "include": strings(scope.get("include")),
        "exclude": strings(scope.get("exclude")),
        "tier_a_include": strings(scope.get("tier_a_include")),
    }


# --------------------------------------------------------------------------
# Running ast-grep
# --------------------------------------------------------------------------


def _batches(files: list[str]) -> Iterator[list[str]]:
    batch: list[str] = []
    size = 0
    for rel in files:
        if batch and size + len(rel) + 3 > ARGV_BUDGET:
            yield batch
            batch, size = [], 0
        batch.append(rel)
        size += len(rel) + 3
    if batch:
        yield batch


def _position(node: object) -> int | None:
    """The 1-based line a JSON match (or metavariable) starts on."""
    if not isinstance(node, dict):
        return None
    line = ((node.get("range") or {}).get("start") or {}).get("line")
    return line + 1 if isinstance(line, int) and not isinstance(line, bool) else None


CUT_MARK_RE = re.compile(r" \[\.\.\. a line of \d+ characters, sha256 ([0-9a-f]{16})\]$")


@functools.lru_cache(maxsize=8)  # the exports of one line ask for the same one
def line_hash(line: str) -> str:
    """A hash of what `line` says: spacing and the quote character used are no change of it."""
    said = "".join(line.split()).translate(dict.fromkeys(map(ord, "'\"`")))
    return hashlib.sha256(said.encode("utf-8", "surrogatepass")).hexdigest()[:16]


def cut_line(line: str, at: int, wide: bool = True) -> str:
    """`line` as an export's record holds it: whole up to LINE_MAX characters,
    else its start and what stands around `at`, the place of the export's
    name, with a mark at the end that gives its length and its line_hash, so a
    change past the cut stays visible. A declaration joined from lines of which
    none is over LINE_MAX (not `wide`) is whole at any length."""
    if not wide or len(line) <= LINE_MAX:
        return line
    near, stop = at - LINE_LEAD, at + LINE_KEPT
    kept = line[:stop] if near <= LINE_KEPT else f"{line[:LINE_KEPT]} [...] {line[near:stop]}"
    return f"{kept} [... a line of {len(line)} characters, sha256 {line_hash(line)}]"


_SIGNATURE_QUOTES = {"python": "'\"", "rust": '"'}  # a Rust `'a` is a lifetime


def _code_end(text: str, language: str, depth: int) -> tuple[int, int]:
    """(the bracket depth after `text`, one source line, where its line
    comment starts, else its length): each ( or [ outside a string opens
    one, each ) or ] closes one."""
    quotes = _SIGNATURE_QUOTES.get(language, "'\"`")
    comment = "#" if language == "python" else "//"
    quote = None
    i = 0
    while i < len(text):
        ch = text[i]
        if quote:
            if ch == "\\":
                i += 1
            elif ch == quote:
                quote = None
        elif ch in quotes:
            quote = ch
        elif text.startswith(comment, i):
            return depth, i
        elif ch in "([":
            depth += 1
        elif ch in ")]":
            depth -= 1
        i += 1
    return depth, len(text)


def _declaration_signature(rows: list[str], start: int, language: str) -> str:
    return _joined_declaration(rows, start, language)[0]


def _joined_declaration(rows: list[str], start: int, language: str) -> tuple[str, bool]:
    """The declaration a match names, on one line, and whether one of the
    lines it joins is over LINE_MAX: the source line holding
    `$NAME`, and, while a ( or [ it opens is still open at a line's end (or
    a generic's < that ends the line, outside Python), the lines after it
    (at most SIGNATURE_MAX_LINES), each without its line comment, as is a
    one-line declaration. A parameter list a formatter split one parameter
    per line, its trailing comma included, reads as its one-line form does:
    `def f(a: int, b: str) -> R:`, and so does a destructured parameter
    (`({ a, b }: Props) => {`) or a split generic (`f<T, U>(a: T)`). A {
    adds no depth: it opens a body, an interface or an object as often as a
    parameter, and a ( or [ around it already holds the line open."""
    out, depth, angle, wide = "", 0, 0, False
    for row in rows[start:start + SIGNATURE_MAX_LINES]:
        text = row.strip()
        wide = wide or len(text) > LINE_MAX
        if out and angle and text.startswith(">"):
            angle -= 1
        depth, end = _code_end(text, language, depth)
        piece = text[:end].rstrip()
        if language != "python" and piece.endswith("<"):
            angle += 1
        if not out:
            out = piece
        elif piece:
            if piece[0] in ")]}>" and out.endswith(","):
                out = out[:-1]
            out += piece if out[-1] in "([<" or piece[0] in ")]>" else " " + piece
        if depth <= 0 and angle <= 0:
            break
    return out, wide


@functools.lru_cache(maxsize=8)
def _line_signature(text: str, language: str) -> tuple[str, bool]:
    """_joined_declaration of the first row of `text`, read once for all the matches a line holds."""
    return _joined_declaration(text.split("\n"), 0, language)


def _parse_match(raw: object) -> dict | None:
    """One `--json=stream` match: its rule, language, file, `$NAME`'s line
    (the match's own first line when it binds no `$NAME`), `$NAME`,
    `$SOURCE`, the source line holding `$NAME` (from `lines`, the whole
    lines the match spans, so a list item gives its full line, less the
    byte order mark of a file's first), where in it `$NAME` stands, the
    declaration signature that line opens and whether it joins a line over
    LINE_MAX (_joined_declaration), and the match text. The matches of one
    line share its text."""
    first = _position(raw)
    if first is None:
        return None
    single = (raw.get("metaVariables") or {}).get("single") or {}
    name_var, source_var = single.get("NAME"), single.get("SOURCE")
    name, line = None, first
    if isinstance(name_var, dict):
        name = str(name_var.get("text") or "")
        line = _position(name_var) or first
    text = str(raw.get("text") or "")
    rows = str(raw.get("lines") or text).removeprefix("\ufeff").split("\n")
    row = min(max(line - first, 0), len(rows) - 1)
    column = ((name_var.get("range") or {}).get("start") or {}).get("column") if name is not None else None
    language = str(raw.get("language") or "").lower()
    signature, wide = _line_signature("\n".join(rows[row:row + SIGNATURE_MAX_LINES]), language)
    return {
        "rule": str(raw.get("ruleId") or ""),
        "language": language,
        "file": _norm(raw.get("file")),
        "line": line,
        "start_line": first,
        "name": name,
        "source": (str(source_var.get("text") or "") or None) if isinstance(source_var, dict) else None,
        "signature_line": sys.intern(rows[row].strip()),
        "at": max(0, column - (len(rows[row]) - len(rows[row].lstrip()))) if isinstance(column, int) else 0,
        "signature": signature,
        "wide": wide,
        "text": text,
    }


def _read_matches(stream: IO[bytes], found: list[dict]) -> bool:
    """Add the matches of ast-grep's `stream` to `found` as it prints them, up
    to the first row that is not JSON; False when there is one. The rows after
    it are read too, and dropped, so the call still ends and gives its exit
    code. A row ends at a newline only: str.splitlines() would also cut a
    match at a raw U+0085, U+2028 or U+2029 in the source it quotes."""
    is_json = True
    for raw in stream:
        row = raw.decode("utf-8", errors="replace") if is_json else ""
        if not row.strip():
            continue
        try:
            match = _parse_match(json.loads(row))
        except ValueError:
            is_json = False
            continue
        if match is not None:
            found.append(match)
    return is_json


def _stream(cmd: list[str], cwd: Path, stderr: IO[bytes], limit: float, read: Callable[[IO[bytes]], bool]) \
        -> tuple[int, bool]:
    """(the exit code of `cmd`, what `read` gave for its stdout, which it is
    handed while the command runs). stderr goes to a file, so neither output
    can fill a pipe that nobody empties. Ends as subprocess.run does: a command
    with no answer in `limit` seconds is killed and TimeoutExpired raised, and
    it is killed when anything else ends the wait. `read` has a thread of its
    own, since a process the command started may hold the pipe open after the
    kill: nobody waits for that one."""
    given: list[bool] = []
    raised: list[BaseException] = []

    def reader() -> None:
        try:
            with proc.stdout:
                given.append(read(proc.stdout))
        except BaseException as exc:  # raised below, where the caller sees it
            raised.append(exc)

    end = time.monotonic() + limit
    proc = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=stderr)
    try:
        thread = threading.Thread(target=reader, daemon=True)
        thread.start()
        thread.join(limit)
        if thread.is_alive():
            raise subprocess.TimeoutExpired(cmd, limit)
        if raised:
            raise raised[0]
        return proc.wait(max(0.0, end - time.monotonic())), given[0]
    except BaseException:
        proc.kill()
        proc.wait()
        raise


def _quiet(rule: object) -> object:
    """`rule` with each `inside` that binds nothing asked as "not (not
    inside)". ast-grep prints the whole text of the node an `inside` found,
    twice, with every match, and nothing of a negated one. A recipe that
    says "at the top of the file" so repeated the file for each export:
    2.5 GB in one call on @babel/types 7.29.0, and 44 MB this way. An
    `inside` that holds a variable, or a utility rule that may, stays."""
    if isinstance(rule, list):
        return [_quiet(item) for item in rule]
    if not isinstance(rule, dict):
        return rule
    plain = "inside" in rule and not re.search(r'\$|"matches":', json.dumps(rule["inside"]))
    rest = {key: value if key == "not" else _quiet(value)
            for key, value in rule.items() if not (plain and key == "inside")}
    if plain:
        rest["all"] = [*rest.get("all", []), {"not": {"not": {"inside": rule["inside"]}}}]
    return rest


def _scan(exe: str, root: Path, folder: Path, rules: list[dict], files: list[str],
          errors: list[dict], clock: _Clock | None = None) -> list[dict]:
    """ast-grep's matches of `rules` in `files` (relative to `root`), in
    batches, each read as ast-grep prints it, since a match holds every line
    it spans. The rules go in a file as JSON documents (YAML reads JSON),
    never on the command line. A call that cannot start, times out, exits
    non-zero (its rules carry no severity, so a scan that read every file
    exits 0, matches or not) or prints other than JSON lines adds to
    `errors` an item whose `unread` lists every file of its batch: ast-grep
    prints a file's matches as one block per rule, with other files' blocks
    between them, and a kill can stop it anywhere, so the output cannot show
    which files it printed in full. A call that exited keeps the matches it
    printed before any line that is not JSON; a call that timed out keeps
    none. When `clock` (the run's --timeout) runs out, a call running is
    stopped (its `time-limit` item lists its batch) and no other starts: a
    `time-limit` item lists the files no call read, if any."""
    if not rules or not files:
        return []
    rule_file = folder / "rules.yml"
    rule_file.write_text("\n---\n".join(json.dumps({**r, "rule": _quiet(r["rule"])}, ensure_ascii=False)
                                       for r in rules) + "\n", encoding="utf-8")
    config = folder / "sgconfig.yml"
    config.write_text(SGCONFIG, encoding="utf-8")
    found = []
    batches = list(_batches(files))
    for index, batch in enumerate(batches):
        left = None if clock is None else clock.left()
        if left is not None and left <= 0:
            unread = [rel for rest in batches[index:] for rel in rest]
            errors.append({"reason": "time-limit", "files": len(unread), "first_file": unread[0],
                           "detail": f"the --timeout of {clock.seconds:g}s ran out before ast-grep read them",
                           "unread": unread})
            break
        limit = SCAN_TIMEOUT_SEC if left is None else min(SCAN_TIMEOUT_SEC, left)
        cmd = [exe, "scan", "--config", str(config), "-r", str(rule_file), "--json=stream", "--", *batch]
        failure = None
        matches: list[dict] = []
        try:
            with open(folder / "stderr.txt", "w+b") as said:
                code, is_json = _stream(cmd, root, said, limit, functools.partial(_read_matches, found=matches))
                said.seek(0)
                stderr = said.read().decode("utf-8", errors="replace") if code != 0 else ""
        except subprocess.TimeoutExpired:
            if clock is not None and clock.left() <= 0:
                failure = ("time-limit", f"the --timeout of {clock.seconds:g}s ran out while ast-grep read them")
            else:
                failure = ("ast-grep-timeout", f"no answer in {limit:g}s")
        except (OSError, ValueError) as exc:
            failure = ("ast-grep-error", f"{type(exc).__name__}: {exc}")
        else:
            found += matches
            if code != 0:
                detail = next((ln.strip() for ln in stderr.splitlines() if ln.strip()), "")
                failure = ("ast-grep-error", f"exit {code}: {detail}")
            elif not is_json:
                failure = ("ast-grep-error", "output is not JSON lines")
        if failure is not None:
            errors.append({"reason": failure[0], "files": len(batch), "first_file": batch[0], "detail": failure[1],
                           "unread": list(batch)})
    return found


def _native_ast_grep(exe: str) -> str | None:
    """The executable a scan runs for `exe`, the ast-grep PATH gives: `exe`
    itself, or for an npm `.cmd` or `.bat` shim (Windows) the native
    ast-grep.exe it wraps, which @ast-grep/cli's postinstall puts in its
    package folder (node_modules/@ast-grep/cli beside a global install's
    shim, ../@ast-grep/cli from node_modules/.bin), else its platform
    package's. None when neither holds one: a shim runs through cmd.exe,
    which would read the `&`, `^` and `%` of the repository paths a scan
    passes as its own syntax."""
    if not exe.lower().endswith((".cmd", ".bat")):
        return exe
    shim_dir = Path(exe).parent
    for scope in (shim_dir / "node_modules" / "@ast-grep", shim_dir.parent / "@ast-grep"):
        for package in [scope / "cli", *sorted(scope.glob("cli-win32-*"))]:
            native = package / "ast-grep.exe"
            if native.is_file():
                return str(native)
    return None


def _ast_grep() -> tuple[str | None, str | None, str | None]:
    """(the ast-grep executable a scan runs, its version, the npm shim PATH
    gives when no native binary backs it), each None when unknown."""
    exe = _sibling("skf-source-tree.py")._resolve_outside_cwd("ast-grep")
    if exe is None:
        return None, None, None
    native = _native_ast_grep(exe)
    if native is None:
        return None, None, exe
    try:
        res = subprocess.run([native, "--version"], capture_output=True, text=True, timeout=30, check=False)
    except (OSError, subprocess.SubprocessError):
        return native, None, None
    words = res.stdout.split()
    return native, (words[-1] if res.returncode == 0 and words else None), None


# --------------------------------------------------------------------------
# Merging the matches into exports
# --------------------------------------------------------------------------

_WORD_RE = re.compile(r"[A-Za-z_$][\w$]*")


def _keyword_type(text: str, name: str, choices: list[str]) -> str:
    """The last of `choices` that stands as a word before `name` in the
    match text (`export declare const enum E` -> enum)."""
    picked = choices[0]
    for word in _WORD_RE.findall(text):
        if word == name:
            break
        if word in choices:
            picked = word
    return picked


def _export_record(match: dict, form: dict) -> dict:
    export_type = form["metadata"]["export_type"]
    if isinstance(export_type, list):
        export_type = _keyword_type(match["text"], match["name"], export_type)
    params, return_type = (signature_parts(match["signature"], match["language"], match["name"])
                           if export_type == "function" else (None, None))
    is_async = export_type == "function" and signature_async(match["signature"], match["language"], match["name"])
    signature = cut_line(match["signature"], match.get("at", 0), match.get("wide", False))
    return {
        "export_name": match["name"],
        "source_file": match["file"],
        "source_line": match["line"],
        "signature_line": cut_line(match["signature_line"], match.get("at", 0)),
        "signature": signature,
        **({"signature_cut": True} if signature != match["signature"] else {}),
        "params": params,
        "return_type": return_type,
        **({"async": True} if is_async else {}),
        "citation": f"[AST:{match['file']}:L{match['line']}]",
        "ast_recipe": match["rule"],
        "ast_node_type": form["rule"]["kind"],
        "export_type": export_type,
        "language": match["language"],
        "from": match["source"],
        "from_file": None,
        "confidence": "T1",
        "extraction_method": "ast-grep",
    }


# --------------------------------------------------------------------------
# A function's parameters and return type, read from its one-line signature
# --------------------------------------------------------------------------

_OPENERS = {"(": ")", "[": "]", "{": "}", "<": ">"}


def _split_top(text: str, sep: str, angle: bool = True, quotes: str = "'\"`") -> list[str]:
    """`text` split at each `sep` outside brackets and strings (`<` counts
    as a bracket when `angle`, and the `>` of `=>` or `->` closes none).
    `quotes` are the characters that open a string: only `"` in Rust, whose
    `'a` is a lifetime."""
    parts, depth, quote, start, i = [], 0, None, 0, 0
    while i < len(text):
        ch = text[i]
        if quote:
            if ch == "\\":
                i += 1
            elif ch == quote:
                quote = None
        elif ch in quotes:
            quote = ch
        elif ch in "([{" or (angle and ch == "<"):
            depth += 1
        elif ch in ")]}" or (angle and ch == ">" and text[i - 1:i] not in ("=", "-")):
            depth -= 1
        elif depth == 0 and text.startswith(sep, i) and not (sep == "=" and text[i + 1:i + 2] in ("=", ">")):
            parts.append(text[start:i])
            start = i + len(sep)
            i = start
            continue
        i += 1
    parts.append(text[start:])
    return parts


def _close(text: str, start: int, angle: bool = True, quotes: str = "'\"`") -> int | None:
    """The index of the bracket that closes the one at `start`, else None
    (strings as _split_top reads them)."""
    depth, quote, i = 0, None, start
    while i < len(text):
        ch = text[i]
        if quote:
            if ch == "\\":
                i += 1
            elif ch == quote:
                quote = None
        elif ch in quotes:
            quote = ch
        elif ch in "([{" or (angle and ch == "<"):
            depth += 1
        elif ch in ")]}" or (angle and ch == ">" and text[i - 1:i] not in ("=", "-")):
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return None


# What a TypeScript type literal's `{` follows in a return type: an operator
# or a keyword that takes a type after it. After anything else (a name, a
# `)`, `]`, `>` or `}` that ends a type) a `{` at depth 0 opens the body.
_TS_TYPE_LEADS = ("=>", "|", "&", ",", ":", "?", "(", "<", "[", "=")
_TS_TYPE_LEAD_WORDS = frozenset({"is", "extends", "keyof", "typeof", "readonly", "infer", "asserts", "new"})
# The Go keywords whose `{` opens a type (`struct{}`, `interface{ M() }`).
_GO_TYPE_LITERAL_WORDS = ("struct", "interface")
_BODY_QUOTES = {"rust": '"', "go": '"`'}


def _opens_body(before: str, language: str) -> bool:
    """True when a `{` at depth 0 after `before`, the return type's text
    so far, opens the function's body rather than a type literal."""
    before = before.rstrip()
    words = _WORD_RE.findall(before[-12:])
    if language == "go":
        return not (words and before.endswith(words[-1]) and words[-1] in _GO_TYPE_LITERAL_WORDS)
    if language == "rust":
        return True
    if not before or before.endswith(_TS_TYPE_LEADS):
        return False
    return not (words and before.endswith(words[-1]) and words[-1] in _TS_TYPE_LEAD_WORDS)


def _return_without_body(text: str, language: str) -> str | None:
    """A declared return type (the text after `):`, `->` or a Go
    parameter list) less the body a one-line function writes after it
    (`void {}` -> `void`, `u8 { 1 }` -> `u8`), and less the `{` or `;`
    that ends a declaration line. A `{` at depth 0 opens the body unless
    it opens a type: a TypeScript object type with nothing before it or
    after an operator (`=> { a: T }`, `A | { b: U }`), a Go `struct{}` or
    `interface{}`; Rust writes no type literal. None when a type literal
    the line opens does not close on it (the type goes on, cut)."""
    quotes = _BODY_QUOTES.get(language, "'\"`")
    angle = language != "go"
    depth, quote, i = 0, None, 0
    while i < len(text):
        ch = text[i]
        if quote:
            if ch == "\\":
                i += 1
            elif ch == quote:
                quote = None
        elif ch in quotes:
            quote = ch
        elif ch in "([" or (angle and ch == "<"):
            depth += 1
        elif ch in ")]" or (angle and ch == ">" and text[i - 1:i] not in ("=", "-")):
            depth -= 1
        elif ch == "{":
            if depth == 0 and _opens_body(text[:i], language):
                text = text[:i]
                break
            end = _close(text, i, angle=angle, quotes=quotes)
            if end is None:
                return None
            i = end
        i += 1
    text = text.rstrip()
    return text[:-1].rstrip() if text.endswith(";") else text


def _param(name: str | None, type_: str | None, default: str | None, optional: bool) -> dict:
    return {"name": name or None, "type": type_ or None, "default": default or None, "optional": optional}


def _python_parts(signature: str) -> tuple[list[dict] | None, str | None]:
    """A Python def's parameters and return annotation, through its own
    parser, each as the source writes it. The parameter-kind markers stay
    where the def writes them, each as a parameter of that name with no
    type or default: `/` after the positional-only parameters, and a bare
    `*` before the keyword-only ones when no `*args` comes first."""
    head = signature.strip()
    if head.endswith(":"):
        head = head[:-1]
    source = head + ": pass"
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None, None
    node = tree.body[0] if tree.body else None
    if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return None, None
    a = node.args
    positional = a.posonlyargs + a.args
    defaults = [None] * (len(positional) - len(a.defaults)) + list(a.defaults)
    params, encoded = [], source.encode("utf-8")

    def text(value):
        # the source's own text (`"x"`, `0x10`), never ast.unparse's normal form (`'x'`, `16`)
        if value is None:
            return None
        if value.end_lineno == 1:  # on the first line a place is its offset in the whole, which nothing has to split
            return encoded[value.col_offset:value.end_col_offset].decode("utf-8")
        return ast.get_source_segment(source, value) or ast.unparse(value)

    for place, (arg, default) in enumerate(zip(positional, defaults), start=1):
        params.append(_param(arg.arg, text(arg.annotation), text(default), default is not None))
        if place == len(a.posonlyargs):
            params.append(_param("/", None, None, False))
    if a.vararg is not None:
        params.append(_param("*" + a.vararg.arg, text(a.vararg.annotation), None, True))
    elif a.kwonlyargs:
        params.append(_param("*", None, None, False))
    for arg, default in zip(a.kwonlyargs, a.kw_defaults):
        params.append(_param(arg.arg, text(arg.annotation), text(default), default is not None))
    if a.kwarg is not None:
        params.append(_param("**" + a.kwarg.arg, text(a.kwarg.annotation), None, True))
    return params, text(node.returns)


def _js_param(part: str) -> dict | None:
    """One JS/TS parameter: `name`, `name?: T`, `name: T = d`, `...rest: T[]`
    or a destructuring pattern; None for TypeScript's `this` parameter."""
    part = part.strip()
    default = None
    pieces = _split_top(part, "=")
    if len(pieces) > 1:
        part, default = pieces[0].strip(), "=".join(pieces[1:]).strip()
    typed = _split_top(part, ":")
    name, type_ = typed[0].strip(), (":".join(typed[1:]).strip() if len(typed) > 1 else None)
    optional = default is not None or name.startswith("...")
    if name.endswith("?"):
        name, optional = name[:-1].rstrip(), True
    if name == "this":
        return None
    return _param(name, type_, default, optional)


def _js_parts(signature: str, name: str) -> tuple[list[dict] | None, str | None]:
    """An exported JS/TS function's parameters and return type: a function
    declaration (`function name<T>(...): R {`), or a const bound to an arrow
    function (`const name = async <T>(...): R => ...`, `const name = x => ...`)."""
    # `$` is an identifier character in JS, so `\b` would never bound `$fetch`
    at = re.search(r"(?<![\w$])" + re.escape(name) + r"(?![\w$])", signature)
    if at is None:
        return None, None
    rest = signature[at.end():]
    arrow = re.match(r"\s*(?::[^=]*?)?=\s*(?:async\s+)?", rest)
    if arrow and not re.match(r"\s*\(", rest):
        rest = rest[arrow.end():]
        bare = re.match(r"([A-Za-z_$][\w$]*)\s*=>", rest)
        if bare:
            return [_param(bare.group(1), None, None, False)], None
    else:
        arrow = None
    rest = rest.lstrip()
    if rest.startswith("<"):
        end = _close(rest, 0)
        if end is None:
            return None, None
        rest = rest[end + 1:].lstrip()
    if not rest.startswith("("):
        return None, None
    end = _close(rest, 0)
    if end is None:
        return None, None
    inner = rest[1:end].strip()
    params = [p for p in (_js_param(part) for part in _split_top(inner, ",") if part.strip()) if p is not None]
    tail = rest[end + 1:].strip()
    if not tail.startswith(":"):
        return params, None
    tail = tail[1:].strip()
    if arrow is not None:
        pieces = _split_top(tail, "=>")
        if len(pieces) < 2:
            return None, None
        returns = pieces[0].strip()
    else:
        returns = _return_without_body(tail, "typescript")
    return (params, returns) if returns else (None, None)


def _rust_parts(signature: str, name: str) -> tuple[list[dict] | None, str | None]:
    """A Rust fn's parameters (`self` forms included) and its `->` type."""
    at = re.search(r"\bfn\s+" + re.escape(name) + r"\b", signature)
    if at is None:
        return None, None
    rest = signature[at.end():].lstrip()
    if rest.startswith("<"):
        end = _close(rest, 0, quotes='"')
        if end is None:
            return None, None
        rest = rest[end + 1:].lstrip()
    if not rest.startswith("("):
        return None, None
    end = _close(rest, 0, angle=False, quotes='"')
    if end is None:
        return None, None
    params = []
    for part in _split_top(rest[1:end], ",", quotes='"'):
        part = part.strip()
        if not part:
            continue
        typed = _split_top(part, ":", quotes='"')
        if len(typed) == 1:
            params.append(_param(part, None, None, False))  # self, &self, &mut self
        else:
            params.append(_param(typed[0].strip(), ":".join(typed[1:]).strip(), None, False))
    tail = rest[end + 1:].strip()
    if not tail.startswith("->"):
        return params, None
    returns = _return_without_body(tail[2:].strip(), "rust")
    returns = re.split(r"\s+where\s+", returns, maxsplit=1)[0].strip() if returns else None
    return (params, returns) if returns else (None, None)


_GO_TYPE_WORDS = frozenset({"chan", "func", "map", "struct", "interface"})


def _go_parts(signature: str, name: str) -> tuple[list[dict] | None, str | None]:
    """A Go func's parameters (a type shared by the names before it, as in
    `a, b int`, given to each) and its result list or type."""
    at = re.search(r"\bfunc\s+" + re.escape(name) + r"\b", signature)
    if at is None:
        return None, None
    rest = signature[at.end():].lstrip()
    if rest.startswith("["):
        end = _close(rest, 0, angle=False, quotes='"`')
        if end is None:
            return None, None
        rest = rest[end + 1:].lstrip()
    if not rest.startswith("("):
        return None, None
    end = _close(rest, 0, angle=False, quotes='"`')
    if end is None:
        return None, None
    parts = [p.strip() for p in _split_top(rest[1:end], ",", angle=False, quotes='"`') if p.strip()]
    # `a, b int` names its parameters; `chan int` alone is a type
    named = any(re.match(r"[A-Za-z_]\w*\s+\S", p) and p.split(None, 1)[0] not in _GO_TYPE_WORDS for p in parts)
    params: list[dict] = []
    pending: list[str] = []
    for part in parts:
        if not named:
            params.append(_param(None, part, None, part.startswith("...")))
            continue
        words = part.split(None, 1)
        if len(words) == 1:
            pending.append(words[0])
            continue
        type_ = words[1].strip()
        for waiting in pending + [words[0]]:
            params.append(_param(waiting, type_, None, type_.startswith("...")))
        pending = []
    if pending:
        return None, None
    tail = _return_without_body(rest[end + 1:].strip(), "go")
    return (params, tail or None) if tail is not None else (None, None)


def signature_parts(signature: str, language: str, name: str) -> tuple[list[dict] | None, str | None]:
    """(params, return_type) of an exported function, read from the
    one-line `signature` its recipe matched: each parameter as {name, type,
    default, optional}, and the declared return type, null when the
    declaration states none. (None, None) when the signature is a form this
    reader does not parse, such as a declaration cut at its line cap."""
    if language == "python":
        return _python_parts(signature)
    if language in ("typescript", "tsx", "javascript"):
        return _js_parts(signature, name)
    if language == "rust":
        return _rust_parts(signature, name)
    if language == "go":
        return _go_parts(signature, name)
    return None, None


def signature_async(signature: str, language: str, name: str) -> bool:
    """True when the one-line `signature` of the function `name` declares
    it async: a Python `async def`, a JS/TS `async function` (a generator
    `async function*` included) or a const bound to an `async` arrow or
    function (a type annotation may hold `=>`, not another `=`, such as a
    generic default's), a Rust `async fn` (`async unsafe fn` and an `extern`
    ABI included). Go has no async function."""
    if language == "python":
        return re.match(r"\s*async\s+def\s", signature) is not None
    if language in ("typescript", "tsx", "javascript"):
        at = re.search(r"(?<![\w$])" + re.escape(name) + r"(?![\w$])", signature)
        if at is None:
            return False
        if re.search(r"(?<![\w$])async\s+function\s*\*?\s*$", signature[:at.start()]):
            return True
        return re.match(r"\s*(?::(?:[^=]|=>)*?)?=\s*async(?![\w$])", signature[at.end():]) is not None
    if language == "rust":
        return re.search(r"\basync\s+(?:unsafe\s+)?(?:extern\s*(?:\"[^\"]*\"\s*)?)?fn\s+" + re.escape(name) + r"\b",
                         signature) is not None
    return False


def _preferred(at_line: list[dict], forms: dict, order: dict[str, int]) -> dict:
    """The match an export records among several recipes' matches of one
    name on one line: one that no other lists under prefer_over, then the
    first in the recipe file."""
    ids = {m["rule"] for m in at_line}
    beaten = {loser for m in at_line
              for loser in forms[(m["rule"], m["language"])]["metadata"].get("prefer_over", [])
              if loser in ids and loser != m["rule"]}
    left = [m for m in at_line if m["rule"] not in beaten] or at_line
    return min(left, key=lambda m: (order[m["rule"]], m["language"]))


def _private(family: str | None, name: str) -> bool:
    """A name full mode and denominator mode never count: one that starts
    with `_` in Python (the Source API Surface Definition leaves it out),
    Rust (a `#[doc(hidden)] pub mod __private`, which the runner cannot
    read, or a `pub const _`) or Dart (private to its library). A TS/JS `_`
    name is exported like any other, and Go's recipe reads only a
    capitalized name. Quick mode drops only Python's `_` names."""
    return family in ("python", "rust", "dart") and name.startswith("_")


def merge_exports(matches: list[dict], recipes: list[dict], recipe_set: str,
                  head_cap: int | None) -> tuple[list[dict], list[dict]]:
    """(exports, per-recipe stats) from the matches of one recipe set: at
    most `head_cap` matches of each recipe, in file and line order, merged
    by (file, name) at the first line that names it. A Python or Rust `_`
    name is no export."""
    forms = _forms(recipes)
    order: dict[str, int] = {}
    languages: dict[str, list[str]] = {}
    for recipe in recipes:
        if recipe_set in recipe["metadata"]["sets"]:
            order.setdefault(recipe["id"], len(order))
            langs = languages.setdefault(recipe["id"], [])
            langs.extend(lang for lang in recipe["metadata"]["languages"] if lang not in langs)
    per_recipe: dict[str, list[dict]] = {rid: [] for rid in order}
    for m in matches:
        if (m["rule"] in per_recipe and m["name"] and not _private(FAMILY_OF.get(m["language"]), m["name"])
                and (m["rule"], m["language"]) in forms):
            per_recipe[m["rule"]].append(m)
    stats, kept = [], []
    for rid, found in per_recipe.items():
        found.sort(key=lambda m: (m["file"], m["line"], m["name"]))
        cut = head_cap is not None and len(found) > head_cap
        stats.append({"id": rid, "languages": languages[rid], "matches": len(found), "truncated": cut})
        kept.extend(found[:head_cap] if cut else found)
    groups: dict[tuple[str, str], list[dict]] = {}
    for m in kept:
        groups.setdefault((m["file"], m["name"]), []).append(m)
    exports = []
    for group in groups.values():
        first_line = min(m["line"] for m in group)
        chosen = _preferred([m for m in group if m["line"] == first_line], forms, order)
        exports.append(_export_record(chosen, forms[(chosen["rule"], chosen["language"])]))
    exports.sort(key=lambda e: (e["source_file"], e["source_line"], e["export_name"]))
    return exports, stats


def _syntax_issues(matches: list[dict]) -> list[dict]:
    """One `syntax-errors` issue per file with an outermost ERROR node."""
    per_file: dict[str, tuple[int, int]] = {}
    for m in matches:
        if m["rule"] == SYNTAX_ERROR_RULE:
            count, line = per_file.get(m["file"], (0, m["start_line"]))
            per_file[m["file"]] = (count + 1, min(line, m["start_line"]))
    return [{"file": f, "issue": "syntax-errors", "count": c, "line": ln}
            for f, (c, ln) in sorted(per_file.items())]


def _type_list_items(exe: str, root: Path, folder: Path, matches: list[dict], exports: list[dict],
                     errors: list[dict], clock: _Clock | None = None) -> None:
    """Give each export a local `export { ... }` list names (an
    export_specifier with no `from`) the type of the top-level binding it
    names in its file, as BINDING_TYPES has it; the recipe's own
    export_type stays when no such binding has the name (a destructured
    one). A binding declared in the file (not an import) also gives the
    item `declaration_line` and `declaration_signature_line`, its line and
    source line; the item's own `source_line`, `signature_line` and
    citation stay at the list."""
    items = [e for e in exports if e["ast_node_type"] == "export_specifier" and e["from"] is None]
    if not items:
        return
    local: dict[tuple[str, str, str], str] = {}
    for m in matches:
        if m["name"] and m["source"] is None:
            local.setdefault((m["file"], m["rule"], m["name"]), _specifier_local(m["text"]))
    files = sorted({e["source_file"] for e in items})
    languages = sorted({lang for f in files for lang in _rule_languages(_file_language(f) or "")}
                       & set(RECIPE_LANGUAGES))
    rules = [rule for language in languages for rule in _binding_rules(language)]
    bindings = _bindings(_scan(exe, root, folder, rules, files, errors, clock))
    for e in items:
        name = local.get((e["source_file"], e["ast_recipe"], e["export_name"]), e["export_name"])
        binding = bindings.get((e["source_file"], name))
        if binding is None:
            continue
        e["export_type"] = binding["type"]
        if binding["form"] != "import":
            e["declaration_line"] = binding["line"]
            e["declaration_signature_line"] = binding["signature_line"]


# --------------------------------------------------------------------------
# Comments and strings, blanked for the text readers below
# --------------------------------------------------------------------------

_RUST_RAW_OPEN_RE = re.compile(r'r(#*)"')
_RUST_CHAR_RE = re.compile(r"'(?:\\(?:x[0-9A-Fa-f]{2}|u\{[0-9A-Fa-f]{1,6}\}|.)|[^\\'\n])'")
# What a JavaScript `/` follows when it opens a regular expression literal
# rather than dividing: punctuation no operand ends with, or a keyword.
_JS_REGEX_AFTER = frozenset("(,=:[!&|?{};")
_JS_REGEX_AFTER_WORDS = frozenset({
    "return", "typeof", "case", "do", "else", "in", "of", "instanceof", "new", "delete", "void", "throw",
    "yield", "await",
})


def _js_regex_end(text: str, done: list[str], i: int) -> int | None:
    """The index of the `/` that closes the regular expression literal the
    `/` at `i` opens, or None when that `/` divides. `done` is the text up
    to `i` with its comments and strings blanked; a literal opens a line or
    follows _JS_REGEX_AFTER or a word of _JS_REGEX_AFTER_WORDS (a `}` before
    a JSX `/>` aside), and ends on its line."""
    k = i - 1
    while k >= 0 and done[k] in " \t\r":
        k -= 1
    before = done[k] if k >= 0 else "\n"
    if before == "}" and text.startswith(">", i + 1):
        return None
    if before != "\n" and before not in _JS_REGEX_AFTER:
        end = k + 1
        while k >= 0 and (done[k].isalnum() or done[k] in "_$"):
            k -= 1
        if "".join(done[k + 1:end]) not in _JS_REGEX_AFTER_WORDS or (k >= 0 and done[k] == "."):
            return None
    in_class, j = False, i + 1
    while j < len(text) and text[j] != "\n":
        ch = text[j]
        if ch == "\\":
            j += 2
            continue
        if in_class:
            in_class = ch != "]"
        elif ch == "[":
            in_class = True
        elif ch == "/":
            return j
        j += 1
    return None


def _blank(text: str, language: str) -> str:
    """`text` with its comments, and the insides of its strings, turned into
    spaces, its lines kept: a pattern run over it finds code only.
    JavaScript/TypeScript (`js`): `//`, `/* */` and '...', "..." and `...`
    strings, a string followed within its line (a template literal spanning
    lines is not tracked), and the insides of a regular expression literal
    (`/\\/*$/` opens no comment). Go: `//`, `/* */`, "..." and '...' within a
    line and `...` raw strings across lines. Rust: `//`, nested `/* */`,
    "..." and r#"..."# strings across lines, and char literals."""
    out = list(text)
    n = len(text)

    def blank(start: int, end: int) -> None:
        for k in range(start, min(end, n)):
            if out[k] != "\n":
                out[k] = " "

    quotes = "\"'`" if language in ("js", "go") else '"'
    i = 0
    while i < n:
        if text.startswith("//", i):
            end = text.find("\n", i)
            end = n if end < 0 else end
            blank(i, end)
            i = end
            continue
        if text.startswith("/*", i):
            depth, j = 1, i + 2
            while j < n and depth:
                if language == "rust" and text.startswith("/*", j):
                    depth, j = depth + 1, j + 2
                elif text.startswith("*/", j):
                    depth, j = depth - 1, j + 2
                else:
                    j += 1
            blank(i, j)
            i = j
            continue
        ch = text[i]
        if language == "js" and ch == "/":
            end = _js_regex_end(text, out, i)
            if end is not None:
                blank(i + 1, end)
                i = end + 1
                continue
        if language == "rust":
            raw = _RUST_RAW_OPEN_RE.match(text, i) if ch == "r" else None
            if raw and not (i and (text[i - 1].isalnum() or text[i - 1] == "_")):
                close = '"' + raw.group(1)
                end = text.find(close, raw.end())
                end = n if end < 0 else end
                blank(raw.end(), end)
                i = end + len(close)
                continue
            char = _RUST_CHAR_RE.match(text, i) if ch == "'" else None
            if char:
                i = char.end()
                continue
        if ch in quotes:
            across = language == "rust" or (language == "go" and ch == "`")
            escapes = not (language == "go" and ch == "`")
            j = i + 1
            while j < n and text[j] != ch and (across or text[j] != "\n"):
                j += 2 if escapes and text[j] == "\\" else 1
            blank(i + 1, j)
            i = j + 1 if j < n and text[j] == ch else j
            continue
        i += 1
    return "".join(out)


def _read_text(root: Path, rel: str) -> str | None:
    """A source file's text without its byte order mark, which no reader here takes for the start of a line; None for
    one that is not UTF-8 or cannot be read."""
    try:
        return (root / rel).read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return None


def _trace_text(root: Path, rel: str, surface: _Surface, warnings: list[str]) -> str:
    """The text of a file the entry points' trace reads, "" for one it cannot. `file_issues` names such a file only
    when it is in scope, so a warning names one outside it, but no image or other file that no recipe reads."""
    text = _read_text(root, rel)
    if text is None and _file_language(rel) and surface.in_scope is not None and rel not in surface.in_scope:
        warnings.append(f"{rel}: full mode does not read this file, which is outside the scope and cannot be read as "
                        "UTF-8 text: a name an entry point takes from it may be missing")
    return text or ""


# --------------------------------------------------------------------------
# Entry points: JavaScript and TypeScript
# --------------------------------------------------------------------------

_JS_DECLARATION_RE = re.compile(
    r"^export\s+(?:declare\s+)?(default\s+)?(?:abstract\s+)?(?:async\s+)?"
    r"(?:const\s+enum|const|let|var|function\s*\*?|class|interface|type|enum|namespace|module)"
    r"\s+([A-Za-z_$][\w$]*)",
    re.M,
)
_JS_IMPORT_EQUALS_RE = re.compile(r"^export\s+import()\s+([A-Za-z_$][\w$]*)\s*=", re.M)
_JS_DEFAULT_NAME_RE = re.compile(r"^export\s+default\s+([A-Za-z_$][\w$]*)\s*;?\s*$", re.M)
_JS_DEFAULT_EXPORT_RE = re.compile(r"export\s+default\b")


# Keep identical to _js_pattern_bindings in skf-verify-provenance-completeness.py.
def _js_pattern_bindings(
    text: str, start: int
) -> tuple[list[tuple[str, int]], int | None]:
    """The names the destructuring pattern whose `{` or `[` is at
    `text[start]` binds, each with its offset in `text`, and the offset
    just past the pattern's closing bracket.

    An object pattern's property is `...target`, a shorthand key or
    `key: target` (a key is a name, a string, a number or a computed
    `[...]`, and only a shorthand key binds itself); an array pattern's
    element is `...target`, a target or a hole; a target is a name or a
    nested pattern. A `= default` is skipped to the next comma at the
    pattern's depth, and so is a property or element of any other shape,
    which binds nothing. '...', "..." and `...` strings are skipped
    whole, so no bracket or comma inside one counts. Whitespace, newlines
    included, may sit anywhere between the parts.

    Returns ([], None) when `text[start]` opens no pattern, the pattern
    does not close in `text`, a string in it does not end, or a bracket in
    it closes one it did not open. A pure function of its arguments (no
    module state), so another script can carry a copy of it.
    """
    n = len(text)
    names: list[tuple[str, int]] = []

    def space(i: int) -> int:
        while i < n and text[i].isspace():
            i += 1
        return i

    def name_end(i: int) -> int:
        """The end of the identifier at `i`, `i` itself when none starts there."""
        if i < n and (text[i].isalpha() or text[i] in "_$"):
            i += 1
            while i < n and (text[i].isalnum() or text[i] in "_$"):
                i += 1
        return i

    def string_end(i: int) -> int | None:
        """The offset past the string whose quote is at `i`."""
        quote = text[i]
        i += 1
        while i < n:
            if text[i] == "\\":
                i += 2
            elif text[i] == quote:
                return i + 1
            else:
                i += 1
        return None

    def skip(i: int, to_comma: bool = True) -> int | None:
        """From `i`, the offset of the next comma (unless not `to_comma`)
        or closing bracket at depth 0; with `to_comma` False, `text[i]`
        opens a bracket and the offset past the one closing it."""
        depth = 0
        while i < n:
            ch = text[i]
            if ch in "'\"`":
                end = string_end(i)
                if end is None:
                    return None
                i = end
                continue
            if ch in "([{":
                depth += 1
            elif ch in ")]}":
                if depth == 0:
                    return i
                depth -= 1
                if depth == 0 and not to_comma:
                    return i + 1
            elif ch == "," and depth == 0 and to_comma:
                return i
            i += 1
        return None

    def default(i: int) -> int | None:
        """After a target: past its `= default`, when it has one."""
        i = space(i)
        if i < n and text[i] == "=" and text[i + 1 : i + 2] not in ("=", ">"):
            return skip(i + 1)
        return i

    def bind(i: int, end: int, close: str) -> int | None:
        """The name `text[i:end]` is bound when its property or element
        ends after it or takes a default (any other text: another shape)."""
        after = space(end)
        if after < n and (
            text[after] in (",", close)
            or text[after] == "=" and text[after + 1 : after + 2] not in ("=", ">")
        ):
            names.append((text[i:end], i))
            return default(after)
        return after

    def target(i: int, close: str) -> int | None:
        if i < n and text[i] in "{[":
            end = pattern(i)
            return None if end is None else default(end)
        end = name_end(i)
        return i if end == i else bind(i, end, close)

    def element(i: int, close: str) -> int | None:
        """One property or element at `i`: the offset after it."""
        if text.startswith("...", i):
            return target(space(i + 3), close)
        if close == "]":
            return target(i, close)
        if text[i] in "'\"":
            end = string_end(i)
        elif text[i] == "[":
            end = skip(i, to_comma=False)  # a computed key
        else:
            end = name_end(i)
            if end > i:
                after = space(end)
                if after < n and text[after] == ":":
                    return target(space(after + 1), close)
                return bind(i, end, close)  # a shorthand key
            while end < n and (text[end].isalnum() or text[end] in "._"):
                end += 1  # a number key
        if end is None:
            return None
        after = space(end)
        if end > i and after < n and text[after] == ":":
            return target(space(after + 1), close)
        return after

    def pattern(i: int) -> int | None:
        """The pattern opening at `i`: the offset past its closing bracket."""
        close = "}" if text[i] == "{" else "]"
        i += 1
        while True:
            i = space(i)
            if i >= n:
                return None
            if text[i] == close:
                return i + 1
            if text[i] in ")]}":
                return None
            if text[i] == ",":
                i += 1  # a hole, or a stray comma
                continue
            end = element(i, close)
            if end is None:
                return None
            end = space(end)
            if end < n and text[end] not in (",", close):
                end = skip(end)  # any other shape binds nothing
                if end is None:
                    return None
            i = end + 1 if end < n and text[end] == "," else end

    if not (0 <= start < n and text[start] in "{["):
        return [], None
    end = pattern(start)
    return (names, end) if end is not None else ([], None)


def _js_text_names(text: str) -> tuple[list[tuple[str, int, bool]], list[tuple[str, int]]]:
    """The names a JS/TS file's column-0 `export` declarations bind, read
    from its text for the forms no recipe matches (`export let`, `export
    declare const`, `export namespace`, and each name a destructuring
    pattern that opens an `export const`, `let` or `var` statement binds:
    `export const { a, b: c, ...d } = obj` binds a, c and d), as (name,
    line, is the default export), and its `export default <name>;`
    statements, as (name, line).

    A pattern is read from its `{` or `[` on (`_JS_DESTRUCTURE_RE`) with
    `_js_pattern_bindings`, so it may span lines, and each name it binds
    takes the line the name is on. A pattern after the first declarator
    is not read, and one that does not close, or that nests deeper than
    the interpreter's recursion limit, binds nothing."""
    code = _blank(text, "js")
    declared = [(m.group(2), _line_of(code, m.start(2)), bool(m.group(1)))
                for rx in (_JS_DECLARATION_RE, _JS_IMPORT_EQUALS_RE) for m in rx.finditer(code)]
    for m in _JS_DESTRUCTURE_RE.finditer(code):
        try:
            names, _ = _js_pattern_bindings(code, m.end() - 1)
        except RecursionError:
            continue  # patterns nested past the interpreter's limit: none bound
        declared += [(name, _line_of(code, offset), False) for name, offset in names]
    defaults = [(m.group(1), _line_of(code, m.start(1))) for m in _JS_DEFAULT_NAME_RE.finditer(code)]
    return declared, defaults


def _unnamed_default(text: str) -> int | None:
    """The line of a JS/TS file's first column-0 `export default`, None for none. Its comments and strings are blanked
    as for the CommonJS reader, which follows a template literal over its lines."""
    if not _JS_ANY_DEFAULT_RE.search(text):
        return None
    code = _cjs_code(text)[0]
    found = _JS_ANY_DEFAULT_RE.search(code)
    return _line_of(code, found.start()) if found else None


def resolve_js_module(spec: str | None, from_file: str, tree: set[str]) -> str | None:
    """The file a relative import or re-export names: the path, then with
    each JS/TS extension, then its index file, a `.js` specifier naming its
    TypeScript source first. None for a package name or a path outside the
    root."""
    if not spec or not spec.startswith("."):
        return None
    base = posixpath.normpath(posixpath.join(posixpath.dirname(from_file), spec))
    if base == ".." or base.startswith("../"):
        return None
    base = "" if base == "." else base
    stem, ext = posixpath.splitext(base)
    candidates = [base] if base else []
    candidates += [stem + e for e in JS_SOURCE_OF.get(ext, ())]
    candidates += [base + e for e in JS_RESOLVE_EXTENSIONS]
    candidates += [posixpath.join(base, "index" + e) for e in JS_RESOLVE_EXTENSIONS]
    return next((c for c in candidates if c in tree), None)


def _targets(value: object) -> list[str]:
    """Every target path of a package.json `exports` value, conditions and
    fallbacks included."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [t for item in value for t in _targets(item)]
    if isinstance(value, dict):
        return [t for item in value.values() for t in _targets(item)]
    return []


def exports_subpaths(exports: object) -> dict[str, list[str]]:
    """A package.json `exports` value as {subpath: its target paths}."""
    if isinstance(exports, dict):
        keys = [k for k in exports if isinstance(k, str)]
        if keys and all(k.startswith(".") for k in keys):
            return {k: _targets(exports[k]) for k in keys}
    targets = _targets(exports)
    return {".": targets} if targets else {}


def _source_stems(rel: str) -> list[str]:
    """The stems a build output's source can have, in the order tried: the
    path without its extension, then with one more of its leading build
    folders swapped for `src/` or dropped at each try (`dist/esm/index.js`
    -> dist/esm/index, src/esm/index, esm/index, src/index, index)."""
    stem = next((rel[: -len(s)] for s in JS_TARGET_SUFFIXES if rel.endswith(s)), rel)
    parts = stem.split("/")
    stems = [stem]
    for depth in range(1, len(parts)):
        if parts[depth - 1] not in BUILD_DIRS:
            break
        rest = "/".join(parts[depth:])
        stems += [f"src/{rest}", rest]
    return stems


def _package_target(pkg: str, target: str, tree: set[str]) -> tuple[str | None, str]:
    """(the file a package.json target names, `file`), or, for a build
    output that is not committed, (its source, `source-guess`): each of its
    source stems with each source extension (`dist/esm/index.js` ->
    src/index.ts, `build/lib/util.js` -> lib/util.ts)."""

    def join(rel: str) -> str:
        return f"{pkg}/{rel}" if pkg else rel

    rel = posixpath.normpath(_norm(target))
    if rel in (".", "..") or rel.startswith("../"):
        return None, "unresolved"
    if join(rel) in tree:
        return join(rel), "file"
    for stem in _source_stems(rel):
        for ext in JS_SOURCE_EXTENSIONS:
            if join(stem + ext) in tree:
                return join(stem + ext), "source-guess"
    return None, "unresolved"


def _pattern_files(pkg: str, pattern: str, tree: set[str]) -> dict[str, str]:
    """{what the `*` stands for: file} of the files a path pattern with one
    `*`, which spans folders as in Node, names in package folder `pkg`."""
    head, _, tail = (f"{pkg}/{pattern}" if pkg else pattern).partition("*")
    return {path[len(head): len(path) - len(tail)]: path for path in sorted(tree)
            if path.startswith(head) and path.endswith(tail) and len(path) > len(head) + len(tail)}


def _package_pattern(pkg: str, target: str, tree: set[str]) -> tuple[dict[str, str], str]:
    """A package.json target with one `*` (a subpath pattern's): ({what the
    `*` stands for: file} of the files it names, `file`), else, for a
    build output that is not committed, those of the first source stem
    that names any (`source-guess`)."""
    rel = posixpath.normpath(_norm(target))
    if rel.count("*") != 1 or rel.startswith("../"):
        return {}, "unresolved"
    found = _pattern_files(pkg, rel, tree)
    if found:
        return found, "file"
    for stem in _source_stems(rel):
        for ext in JS_SOURCE_EXTENSIONS:
            for key, file in _pattern_files(pkg, stem + ext, tree).items():
                found.setdefault(key, file)
        if found:
            return found, "source-guess"
    return {}, "unresolved"


def _subpath_excluded(subpath: str, excluded: list[str]) -> bool:
    """Whether a subpath (or subpath pattern) the exports map maps to `null`
    takes `subpath` out of the package's surface."""
    for pattern in excluded:
        head, star, tail = pattern.partition("*")
        if subpath == pattern or (star and subpath.startswith(head) and subpath.endswith(tail)
                                  and len(subpath) >= len(head) + len(tail)):
            return True
    return False


def _owners(files: list[str], manifest: str, tree: list[str]) -> list[str]:
    """The folders ('' for the root) of the nearest `manifest` above each
    file."""
    dirs = {posixpath.dirname(p) for p in tree if posixpath.basename(p) == manifest}
    owners = set()
    for rel in files:
        folder = posixpath.dirname(rel)
        while True:
            if folder in dirs:
                owners.add(folder)
                break
            if not folder:
                break
            folder = posixpath.dirname(folder)
    return sorted(owners)


def _js_entries(root: Path, files: list[str], tree: list[str], tree_set: set[str],
                warnings: list[str]) -> tuple[list[dict], list[dict], list[dict]]:
    """(entry points, exports-map facts, unresolved subpaths) of the
    packages that own the in-scope JS/TS files: the files each subpath of
    an `exports` map names (a pattern subpath, one with `*`, one entry per
    file its target matches, less those a `null` target takes out), else
    the package's types/module/main/browser fields, else its index file."""
    js_files = [f for f in files if _file_language(f) in JS_FAMILY]
    packages = _owners(js_files, "package.json", tree) or ([""] if js_files else [])
    entries: list[dict] = []
    maps: list[dict] = []
    unresolved: list[dict] = []
    for pkg in packages:
        found, facts, missing = _js_package_entries(root, pkg, tree_set, warnings)
        entries += found
        maps += facts
        unresolved += missing
    return entries, maps, unresolved


def _js_package_entries(root: Path, pkg: str, tree_set: set[str],
                        warnings: list[str]) -> tuple[list[dict], list[dict], list[dict]]:
    """(entry points, exports-map facts, unresolved subpaths) of the one
    package in folder `pkg` ("" for the root), by _js_entries's rules, its
    package.json read from `root`."""
    label = pkg or "."
    entries: list[dict] = []
    maps: list[dict] = []
    unresolved: list[dict] = []

    added: set[tuple[str, str]] = set()

    def add(file: str, how: str, subpath: str) -> None:
        if (file, subpath) not in added:
            added.add((file, subpath))
            entries.append({"language": _file_language(file) or "javascript", "file": file,
                            "package": label, "subpath": subpath, "resolution": how})

    manifest: dict = {}
    manifest_path = f"{pkg}/package.json" if pkg else "package.json"
    if manifest_path in tree_set:
        try:
            loaded = json.loads((root / manifest_path).read_text(encoding="utf-8-sig"))
            manifest = loaded if isinstance(loaded, dict) else {}
        except (OSError, UnicodeDecodeError, ValueError) as exc:
            warnings.append(f"{manifest_path}: cannot read ({exc}); its entry points are the index files")
    subpaths = exports_subpaths(manifest.get("exports")) if "exports" in manifest else {}
    if subpaths:
        code = [s for s in subpaths if s != "." and "*" not in s
                and any(t.endswith(JS_TARGET_SUFFIXES) for t in subpaths[s])]
        maps.append({"package": label, "subpaths": sorted(subpaths),
                     "non_root_subpaths": len(code),
                     "wildcard_subpaths": sum(1 for s in subpaths if "*" in s)})
    else:
        fields = [manifest[f] for f in PACKAGE_ENTRY_FIELDS if isinstance(manifest.get(f), str)]
        subpaths = {".": fields} if fields else {}
    excluded = [s for s, targets in subpaths.items() if not targets]
    for subpath, targets in subpaths.items():
        code_targets = [t for t in targets if t.endswith(JS_TARGET_SUFFIXES)]
        found = 0
        for target in code_targets:
            if "*" in target:
                matched, how = _package_pattern(pkg, target, tree_set)
                found += len(matched)
                for key, file in matched.items():
                    named = subpath.replace("*", key, 1)
                    if not _subpath_excluded(named, excluded):
                        add(file, how, named)
                continue
            file, how = _package_target(pkg, target, tree_set)
            if file:
                add(file, how, subpath)
                found += 1
        if code_targets and not found:
            unresolved.append({"package": label, "subpath": subpath, "targets": code_targets})
    if "." in subpaths or not subpaths:
        if not any(e["subpath"] == "." for e in entries):
            folder = f"{pkg}/" if pkg else ""
            conventional = next((f"{folder}{d}index{e}" for d in ("", "src/") for e in JS_SOURCE_EXTENSIONS
                                 if f"{folder}{d}index{e}" in tree_set), None)
            if conventional:
                entries.append({"language": _file_language(conventional), "file": conventional,
                                "package": label, "subpath": ".", "resolution": "conventional"})
                unresolved = [u for u in unresolved if u["subpath"] != "."]
    return entries, maps, unresolved


def _specifier_local(text: str) -> str:
    """The local (or imported) side of an export or import specifier's text:
    `a as b` -> a, `type T` -> T, `"a-b" as c` -> a-b."""
    item = text.strip()
    if item.startswith("type ") or item.startswith("typeof "):
        item = item.split(None, 1)[1]
    return re.split(r"\s+as\s+", item, maxsplit=1)[0].strip().strip("'\"")


def _member(name: str, local: str | None, file: str | None, line: int | None) -> dict:
    """One name a namespace's module passes on, traced to the file that
    defines it (`local` the name it has there when it differs)."""
    return {"name": name, "local": local if local and local != name else None, "file": file, "line": line}


def _flatten(start, direct: Callable[[object], list[tuple[str, str, object]]], family: str) -> list[dict]:
    """The members of the namespace module `start`, of language family
    `family`: what `direct` says it passes on, (name, "member", member) or
    (name, "module", the module), each nested namespace module's members
    spliced in its place (each module once, so a cycle is cut), each
    (name, file) once, and no Python or Rust name that starts with `_`,
    which is never public."""
    out: list[dict] = []
    seen: set[tuple[str, str | None]] = set()
    visited: set = set()

    def walk(module) -> None:
        visited.add(module)
        for name, kind, value in direct(module):
            if not name or _private(family, name):
                continue
            if kind == "module":
                if value not in visited:
                    walk(value)
            elif (value["name"], value["file"]) not in seen:
                seen.add((value["name"], value["file"]))
                out.append(value)

    walk(start)
    return out


class _Surface:
    """The public names the entry points of language family `family`
    declare: {name: info}, the first `add` of a name wins (the JS/TS trace
    adds every entry point's own and named exports before any `export *`),
    unless the file it gives is out of scope (or it gives none) and another
    entry point gives a file in `in_scope`, which then replaces it (one
    entry point never replaces its own, and a star or glob that passes on a
    name its entry point already exports replaces none: an explicit export
    shadows it; with no `in_scope`, the first always wins); `others`,
    {name: [info]}, the other definitions of a held name in files in
    `in_scope` (#830), each an add that does not become the held record,
    is no such shadowed star or glob, is no namespace, beside a held record
    that is none, and gives a file in scope whose (file, `local` or name)
    neither the held record nor an earlier one of `others` gives; the
    names, and the files, a namespace export (a module) makes reachable,
    which are not internal; and the re-exports the trace could not follow.
    A namespace item also carries its `members`, the names its module
    passes on (None when the trace cannot read that module); `opaque` holds
    the (name, file) of each member that is itself a module the trace
    cannot read, which, as such a namespace, is no recipe's target. A
    Python or Rust `_` name is never added."""

    def __init__(self, family: str, in_scope: set[str] | None = None) -> None:
        self.family = family
        self.in_scope = in_scope
        self.names: dict[str, dict] = {}
        self.others: dict[str, list[dict]] = {}
        self._other_at: dict[str, set[tuple[str, str]]] = {}  # name: the (file, local or name) of its others
        # (entry, name) of each add: a star or glob an entry point passes an exported name on through is shadowed
        self._added: set[tuple[str, str]] = set()
        self.reachable: set[str] = set()
        self.reachable_files: set[str] = set()
        self.unresolved: list[dict] = []
        self.opaque: set[tuple[str, str | None]] = set()

    def add(self, name: str, entry: str, via: str, file: str | None, line: int | None,
            source: str | None = None, local: str | None = None,
            members: list[dict] | None = None) -> dict | None:
        if not name or _private(self.family, name):
            return None
        held = self.names.get(name)
        shadowed = via == "star" and (entry, name) in self._added
        self._added.add((entry, name))
        info = {"name": name, "entry": entry, "via": via, "from": source,
                "local": local if local and local != name else None, "file": file, "line": line}
        at = (file, info["local"] or name)
        if held is None or (not shadowed and self.in_scope is not None and file in self.in_scope
                            and entry != held["entry"]
                            and (held["file"] is None or held["file"] not in self.in_scope)):
            self.names[name] = info
            if via == "namespace":
                self.names[name]["members"] = [dict(m) for m in members] if members is not None else None
        elif (not shadowed and via != "namespace" and held["via"] != "namespace" and self.in_scope is not None
              and file in self.in_scope and at != (held["file"], held["local"] or name)
              and at not in self._other_at.get(name, ())):
            self.others.setdefault(name, []).append(info)
            self._other_at.setdefault(name, set()).add(at)
        return self.names[name]

    def unresolve(self, entry: str, name: str, source: str | None, file: str, via: str | None = None) -> None:
        """A re-export in `file`, met tracing `entry`, that names no file here; `via` namespace for a module
        re-exported as a whole."""
        item = {"entry": entry, "name": name, "from": source, "file": file, **({"via": via} if via else {})}
        if item not in self.unresolved:
            self.unresolved.append(item)


def _js_facts(matches: list[dict], text: str, forms: dict, barrel_ids: set[str]) -> dict:
    """What one JS/TS module exports, read from its scan matches (the
    standard export recipes' and the trace rules') and, for the forms no
    recipe matches, its text: {"names": {exposed name: fact}, "stars":
    [(source, line)], "imports": {local name: (imported, source)}}, the
    imported name being `default` for a default import and `*` for a
    namespace import. A fact is {"how", "line", "local", "source"}:
    `declaration` (the module's own binding `local`), `re-export` (name
    `local` of module `source`: a named re-export, or a list item or the
    default export of an imported binding) or `namespace` (module `source`
    as a whole). The default export is the name `default`, `local` naming
    what it declares. Of two facts for one name, a declaration beats a list
    item, which beats a name read from the text, then the first line wins."""
    imports: dict[str, tuple[str, str | None]] = {}
    stars: list[tuple[str | None, int]] = []
    ordered = sorted(matches, key=lambda m: (m["line"], m["name"] or ""))
    for m in ordered:
        if m["rule"] in IMPORT_RULES and m["name"]:
            imported = {IMPORT_DEFAULT_RULE: "default", IMPORT_NAMESPACE_RULE: "*"}.get(m["rule"])
            imports.setdefault(m["name"], (imported or _specifier_local(m["text"]), m["source"]))
        elif m["rule"] == STAR_RULE:
            stars.append((m["source"], m["line"]))
    ranked: dict[str, tuple[tuple[int, int], dict]] = {}

    def put(name: str, rank: int, how: str, line: int | None, local: str | None, source: str | None) -> None:
        key = (rank, line or 0)
        if name and (name not in ranked or key < ranked[name][0]):
            ranked[name] = (key, {"how": how, "line": line, "local": local, "source": source})

    def bound(name: str, local: str, line: int | None, rank: int) -> None:
        """`name` exported for the module's binding `local`, which an import may bind."""
        imported, source = imports.get(local, (None, None))
        if imported == "*":
            put(name, rank, "namespace", line, None, source)
        elif imported is not None:
            put(name, rank, "re-export", line, imported, source)
        else:
            put(name, rank, "declaration", line, local, None)

    for m in ordered:
        if m["rule"] not in barrel_ids or not m["name"]:
            continue
        if forms[(m["rule"], m["language"])]["rule"]["kind"] == "export_specifier":
            if m["source"]:
                put(m["name"], 1, "re-export", m["line"], _specifier_local(m["text"]), m["source"])
            else:
                bound(m["name"], _specifier_local(m["text"]), m["line"], 1)
        elif m["source"]:
            put(m["name"], 0, "namespace", m["line"], None, m["source"])
        elif _JS_DEFAULT_EXPORT_RE.match(m["text"]):
            put("default", 0, "declaration", m["line"], m["name"], None)
        else:
            put(m["name"], 0, "declaration", m["line"], m["name"], None)
    declared, defaults = _js_text_names(text)
    for name, line, is_default in declared:
        put("default" if is_default else name, 2, "declaration", line, name, None)
    for local, line in defaults:
        bound("default", local, line, 2)
    return {"names": {name: fact for name, (_, fact) in ranked.items()}, "stars": stars, "imports": imports}


def _js_surface(root: Path, entries: list[dict], tree_set: set[str], forms: dict,
                barrel_ids: set[str], scan: Callable[[list[str]], dict[str, list[dict]]],
                surface: _Surface, warnings: list[str]) -> None:
    """Add the names the JS/TS entry points export: those each declares,
    re-exports or exports as a namespace, and those its `export *`
    statements pass on through every module they chain to (a default
    export aside). A re-exported name is traced to the module that declares
    it, through each re-export, imported binding and `export *` between (a
    cycle ends the trace); a namespace export makes reachable the names its
    module passes on, traced the same way, and those of the namespaces
    among them. The modules the exports lead to are scanned a level at a
    time."""
    entry_files = sorted({e["file"] for e in entries})
    by_file = dict(scan(entry_files))
    cache: dict[str, dict] = {}

    def facts(file: str) -> dict:
        if file not in cache:
            text = _trace_text(root, file, surface, warnings)
            cache[file] = _js_facts(by_file.get(file, []), text, forms, barrel_ids)
        return cache[file]

    def target(source: str | None, file: str) -> str | None:
        return resolve_js_module(source, file, tree_set)

    seen, level = set(entry_files), entry_files
    while level:
        found: set[str] = set()
        for file in level:
            module = facts(file)
            sources = [s for s, _ in module["stars"]] + [fact["source"] for fact in module["names"].values()]
            found.update(t for t in (target(s, file) for s in sources) if t is not None and t not in seen)
        seen |= found
        level = sorted(found)
        by_file.update(scan(level))

    closures: dict[str, list[str]] = {}
    passed: dict[str, dict[str, str]] = {}

    def closure(file: str) -> list[str]:
        """`file`, then each module its `export *` statements chain to."""
        if file not in closures:
            order: list[str] = []
            stack, visited = [file], set()
            while stack:
                module = stack.pop()
                if module in visited:
                    continue
                visited.add(module)
                order.append(module)
                stack += reversed([t for t in (target(s, module) for s, _ in facts(module)["stars"]) if t])
            closures[file] = order
        return closures[file]

    def passed_on(file: str) -> dict[str, str]:
        """{name: the module that exports it} of what `export * from` the
        module `file` passes on: its own names, then its chain's."""
        if file not in passed:
            out: dict[str, str] = {}
            for module in closure(file):
                for name in facts(module)["names"]:
                    if name != "default":
                        out.setdefault(name, module)
            passed[file] = out
        return passed[file]

    def resolve(file: str, name: str, chain: set[str]) -> tuple[str, str, int | None, dict | None]:
        """(module, its name there, line, fact) of what `name`, as module
        `file` exports it, comes from: a declaration or a namespace export,
        or a re-export from a module no file here holds, where the trace
        stops. The fact and the line are None where no module exports it;
        `chain` collects each name met."""
        visited: set[tuple[str, str]] = set()
        while (file, name) not in visited:
            visited.add((file, name))
            chain.add(name)
            fact = facts(file)["names"].get(name)
            if fact is None:
                owner = passed_on(file).get(name) if name != "default" else None
                if owner is None or owner == file:
                    return file, name, None, None
                file = owner
                continue
            follow = target(fact["source"], file) if fact["how"] == "re-export" else None
            if follow is None:
                return file, fact["local"] or name, fact["line"], fact
            file, name = follow, fact["local"]
        return file, name, None, None

    reached: set[str] = set()

    def reach(file: str | None) -> None:
        """Make reachable what the namespace module `file` passes on."""
        if file is None or file in reached:
            return
        reached.add(file)
        for name, owner in passed_on(file).items():
            chain: set[str] = set()
            where, local, _, fact = resolve(owner, name, chain)
            surface.reachable.update(chain | {local})
            if fact is not None and fact["how"] == "namespace":
                reach(target(fact["source"], where))

    passes: dict[str, list[tuple[str, str, object]]] = {}

    def direct(file: str) -> list[tuple[str, str, object]]:
        """What the namespace module `file` passes on, in order: (name,
        "member", a member traced as publish traces a name) or (name,
        "module", the file of a namespace among them); a namespace whose
        module no file here holds is a member itself, with no file, and so
        is a re-export from another package, which (unlike the same form in
        an entry point) is not unresolved."""
        if file not in passes:
            out: list[tuple[str, str, object]] = []
            for name, owner in passed_on(file).items():
                where, local, line, fact = resolve(owner, name, set())
                how = fact["how"] if fact is not None else None
                namespace = target(fact["source"], where) if how == "namespace" else None
                if namespace is not None:
                    out.append((name, "module", namespace))
                elif how == "namespace":
                    surface.opaque.add((name, None))
                    out.append((name, "member", _member(name, None, None, None)))
                elif how == "re-export":
                    out.append((name, "member", _member(name, local, None, None)))
                else:
                    out.append((name, "member", _member(name, local, where, line)))
            for module in closure(file):
                for source, line in facts(module)["stars"]:
                    if target(source, module) is None:
                        _warn_once(warnings, f"{module} line {line}: `export * from '{source}'` names no file the "
                                             "trace finds, so the members of a namespace leave out the names it "
                                             "gives: read them by eye")
            passes[file] = out
        return passes[file]

    member_lists: dict[str, list[dict]] = {}

    def members(file: str) -> list[dict]:
        if file not in member_lists:
            member_lists[file] = _flatten(file, direct, "javascript")
        return member_lists[file]

    def publish(entry: str, name: str, via: str, module: str, source: str | None) -> None:
        """Add public `name`, which `module` exports, traced to what it is."""
        chain: set[str] = set()
        where, local, line, fact = resolve(module, name, chain)
        surface.reachable.update(chain)
        how = fact["how"] if fact is not None else None
        if how == "namespace":
            namespace = target(fact["source"], where)
            surface.add(name, entry, "namespace", namespace, None, source,
                        members=members(namespace) if namespace is not None else None)
            if namespace is None:
                surface.unresolve(entry, name, fact["source"], where, "namespace")
            reach(namespace)
        elif how == "re-export":
            surface.add(name, entry, via, None, None, source, local)
            surface.unresolve(entry, name, fact["source"], where)
        else:
            surface.add(name, entry, via, where, line, source, local)

    for entry in entry_files:
        for name, fact in facts(entry)["names"].items():
            if fact["how"] == "declaration":
                surface.add(name, entry, "declaration", entry, fact["line"], local=fact["local"])
            else:
                publish(entry, name, "re-export", entry, fact["source"])
    subpaths: dict[str, set[tuple[str, str]]] = {}  # entry point: the subpaths, each of a package, that name it
    for e in entries:
        subpaths.setdefault(e["file"], set()).add((e["package"], e["subpath"]))
    # One file of a subpath that names its default, such as the .d.ts beside a .js, lists it for all of them.
    named = {at for entry in entry_files if "default" in facts(entry)["names"] for at in subpaths[entry]}
    for e in entries:  # whoever imports a `default` names it, often as the package
        own = _own_name(root, e["package"]) if e["subpath"] == "." and (e["package"], ".") in named else ""
        if re.fullmatch(_CJS_NAME, own):
            e.update(one_export="default", other_names=[own])
    unnamed = [(entry, line) for entry in entry_files if subpaths[entry] - named
               and (line := _unnamed_default(_read_text(root, entry) or ""))]
    if unnamed:
        more = f" (the first of {len(unnamed)} such entry points)" if len(unnamed) > 1 else ""
        warnings.append(f"{unnamed[0][0]} line {unnamed[0][1]}: `export default` exports a value with no name of its "
                        f"own{more}, which the public names leave out: read it by eye")
    for entry in entry_files:
        for source, _ in facts(entry)["stars"]:
            start = target(source, entry)
            if start is None:
                surface.unresolve(entry, "*", source, entry)
                continue
            for name, owner in passed_on(start).items():
                publish(entry, name, "star", owner, source)
            for module in closure(start):
                for inner, _ in facts(module)["stars"]:
                    if target(inner, module) is None:
                        surface.unresolve(entry, "*", inner, module)


# --------------------------------------------------------------------------
# Entry points: CommonJS, for a run that found no export without it
# --------------------------------------------------------------------------

CJS_RULE = "skf-commonjs"  # the `ast_recipe` of an export a CommonJS module gives
CJS_SIGNATURE_MAX = 2000  # the characters of a statement or member its signature is read from
# ast-grep repeats the whole line of each match, so it reads no file with a
# longer one (a minified module): its output would grow with the square of it.
CJS_LINE_MAX = 5000
CJS_RULE_NAMES = 500  # the names one rule's regex holds
_JS_DECLARATION_FILE_RE = re.compile(r"\.d\.[cm]?ts$")
_CJS_NAME = r"[A-Za-z_$][\w$]*"
_CJS_PATH = rf"{_CJS_NAME}(?:\s*\.\s*{_CJS_NAME})*"
_CJS_CHAIN = rf"(?:{_CJS_PATH}\s*=(?![=>])\s*)+"
# What ends a whole value: a closing mark, or a line end the next line does not go on from.
_CJS_VALUE_END = r"(?=[ \t]*(?:[;,})\]]|\Z|\n\s*(?![\s.(\[?+*/%&|^<>=:`-])))"
_CJS_LEAD = r"(?:^[ \t]*|[;{}]\s*)"
_CJS_TOKEN_RE = re.compile(
    r"//[^\n]*|/\*.*?(?:\*/|\Z)|'(?:[^'\\\n]|\\.)*'?|\"(?:[^\"\\\n]|\\.)*\"?|[`/()\[\]{}]", re.S)
_CJS_TEMPLATE_RE = re.compile(r"(?:[^`\\$]|\\.|\$(?!\{))*", re.S)
# A regular expression after an operator _js_regex_end takes for the end of a value.
_CJS_REGEX_AFTER_RE = re.compile(r"(?:=>|(?<!\+)\+|(?<!-)-|[*%^~])\s*$")
_CJS_REGEX_RE = re.compile(r"/(?:[^/\\\[\n]|\\.|\[(?:[^\]\\\n]|\\.)*\])+/")
_CJS_STATEMENT_RE = re.compile(
    _CJS_LEAD + rf"(?P<at>(?:(?:const|let|var)\s+(?:{_CJS_NAME}\s*,\s*)*|import\s+)?(?P<chain>{_CJS_CHAIN})"
    r"|(?:const|let|var)\s*\{(?P<picked>[^{}]*)\}\s*=(?![=>])\s*"
    rf"|delete\s+(?P<gone>{_CJS_PATH})"
    rf"|Object\s*\.\s*defineProperty\s*\(\s*(?P<on>{_CJS_PATH})\s*,\s*(?P<quote>['\"]))", re.M)
_CJS_NEXT_RE = re.compile(rf"\s*(?:{_CJS_NAME}\s*,\s*)*(?P<at>(?P<chain>{_CJS_CHAIN}))")
_CJS_PATH_RE = re.compile(_CJS_PATH)
_CJS_DECLARED_RE = re.compile(
    _CJS_LEAD + r"(?P<at>(?:export\s+)?(?:declare\s+)?(?:abstract\s+)?(?:async\s+)?"
    r"(?:const\s+(?=enum\b))?(?P<kind>function|class|enum|namespace|module|const|let|var)(?![\w$])"
    rf"\s*\*?\s*(?P<name>{_CJS_NAME}))", re.M)
_CJS_ANNOTATED_RE = re.compile(r"\s*:\s*")
# A namespace's members no one name declares: an export list, an alias of another name, a destructuring pattern.
_CJS_LISTED_RE = re.compile(r"(?<![\w$.])export\s*(?:\{|\*|import\b|(?:const|let|var)\s*[\[{])")
# The `, b` of `const a: A, b: B;`, never the comma of a type's `<A, B>`.
_CJS_SECOND_RE = re.compile(rf",\s*{_CJS_NAME}\s*(?=[:=;}}]|\n)")
# What a bare `require('./x');` does to a value the module passes on
_CJS_BARE_REQUIRE_RE = re.compile(_CJS_LEAD + r"(?P<at>require\s*\(\s*(?P<quote>['\"]))", re.M)
# `require('./x')`, or a compiler's interop helper around it
_CJS_REQUIRE_RE = re.compile(
    r"(?:\w*(?:[iI]nteropRequire\w*|importDefault|importStar|toESM)\s*\(\s*)?require\s*\(\s*(['\"])")
_CJS_REQUIRED_RE = re.compile(rf"\s*\)(?:(?:\s*,\s*\d+)?\s*\))?(?:\s*\.\s*({_CJS_NAME}))?" + _CJS_VALUE_END)
_CJS_WRITTEN_RE = re.compile(
    rf"(?:async\s+)?(?:(?P<function>function)\s*\*?\s*(?:{_CJS_NAME}\s*)?(?=\()|class(?![\w$]))")
_CJS_OWN_NAME_RE = re.compile(rf"(?:async\s+)?(?:function\s*\*?|class)\s*(?!extends\b)({_CJS_NAME})")
_CJS_ARROW_RE = re.compile(rf"(?:async\s+)?{_CJS_NAME}\s*=>")
_CJS_ASYNC_RE = re.compile(r"(?:async\s*)?(?=\()")
_CJS_ARROW_END_RE = re.compile(r"\s*(?::[^=]*)?=>")
_CJS_VOID_RE = re.compile(r"(?:void\s+0|undefined)" + _CJS_VALUE_END)
_CJS_PATH_VALUE_RE = re.compile(rf"({_CJS_PATH})" + _CJS_VALUE_END)
_CJS_GETTER_RE = re.compile(
    rf"(?<![\w$])get\s*(?::\s*(?:function\s*(?:{_CJS_NAME}\s*)?\(\s*\)\s*\{{\s*return\s+|\(\s*\)\s*=>\s*)"
    rf"|\(\s*\)\s*\{{\s*return\s+)({_CJS_PATH})\s*(?=[;,}}])")
_CJS_MEMBER_RE = re.compile(
    r"(?:readonly\s+(?=[\w$'\"]))?(?:(?P<get>[gs]et)\s+(?=[\w$'\"]))?(?:async\s+(?=[\w$'\"*]))?\*?\s*"
    r"(?:(?P<key>[\w$]+)|(?P<quote>['\"])\s*(?P=quote))")
# An assignment, a compound one included, that follows a name.
_CJS_SETS = r"\s*(?:=(?![=>])|(?:[-+*/%&|^]|\*\*|\|\||&&|\?\?|<<|>>>?)=|\+\+|--)"
_CJS_SET_RE = re.compile(_CJS_SETS)
# What only reads a value where it stands, so that no name comes of it: a member that is not set and defines no other,
# a call, a comparison or a guard after it; a comparison or a question of its type before it.
_CJS_READ_RE = re.compile(
    rf"\s*(?:\??\.\s*(?!__define[GS]etter__(?![\w$])){_CJS_NAME}(?!{_CJS_SETS})(?![\w$])|\(|&&|[=!]==?)")
_CJS_ASKED_RE = re.compile(r"(?:(?<![\w$.])(?:typeof\s*\(?|instanceof|extends)|[=!]==?)\s*$")
_CJS_STEP_RE = re.compile(rf"\s*\.\s*({_CJS_NAME})")
_CJS_CLASS_RE = re.compile(rf"(?<![\w$.])class(?:\s+(?!extends\b){_CJS_NAME})?(?:\s+extends\b[^{{;]*)?\s*\{{")
_CJS_LIST_RE = re.compile(r"(?<![\w$.])(?:const|let|var)\s+(?=[\w$\[{])")
# The words before a member's name, and it, outside the brackets in its body.
_CJS_INSTANCE_RE = re.compile(
    rf"(?:\A|(?<=[;,}}\n]))\s*((?:\w+[ \t]+)*)\*?\s*({_CJS_NAME})(?=\s*[(<?:=;,}}\n])")
_CJS_ON_THIS_RE = re.compile(rf"(?<![\w$.])this\s*\.\s*({_CJS_NAME})\s*=(?![=>])")
# A line end a class's field goes on over.
_CJS_OVER_LINE_RE = re.compile(r"(=>|[=?:&|]|(?<!\+)\+)\s*\n")
_CJS_BINDS_RE = re.compile(r"(?<![\w$.])(?:class|function\s*\*?|namespace)\s*$")
_CJS_ES_RE = re.compile(_CJS_LEAD + r"(?P<at>export\b(?!\s+as\s+namespace\b)(?=\s*[\w$*{]))", re.M)
# A column-0 line these end the line before goes on its statement, as one after `if (x)` does.
_CJS_GOES_ON_RE = re.compile(r"(?:[=,?:&|>]|(?<![\w$.])(?:else|do))$")
_CJS_CONTROL_RE = re.compile(r"(?<![\w$.])(?:if|for(?:\s+await)?|while|with|switch|catch)\s*$")
# What a type goes on after, over a line end.
_CJS_TYPE_GOES_ON_RE = re.compile(r"(?:[=,?:&|<]|=>|(?<![\w$.])(?:keyof|typeof|extends|is|readonly))[ \t]*\Z")
_CJS_ENDED_RE = re.compile(_CJS_VALUE_END)
_CJS_UNNAMED = (None, "exports", "_exports")  # the names TypeScript and webpack give a value that has none
_CJS_NO_EXPORT = frozenset({"", "prototype", "__proto__", "__esModule"})


def _cjs_code(text: str) -> tuple[str, dict[int, int] | None]:
    """(`text` with its comments and the insides of its strings, template
    literals and regular expressions blanked, the line ends of a template
    too, but not the code of its `${ ... }`; {offset of an opening bracket:
    that of the one that closes it}), None for the brackets when they do not
    pair, so no reader can tell the module's top level."""
    out, close, stack = list(text), {}, []
    parts: set[int] = set()  # the offset of the bracket of each open `${`
    paired, pos = True, 0

    def blank(start: int, end: int) -> int:
        out[start:end] = re.sub(r"[^\n]", " ", text[start:end])
        return end

    def template(start: int) -> int:
        """Blank a template's text from `start` to its next `${` or its end, and give the offset after it."""
        end = _CJS_TEMPLATE_RE.match(text, start).end()
        opened = text.startswith("${", end)
        out[start:end] = " " * (end - start)
        if opened:
            stack.append(end + 1)
            parts.add(end + 1)
        return end + (2 if opened else 1)

    while (m := _CJS_TOKEN_RE.search(text, pos)) is not None:
        token, at, pos = m.group(0), m.start(), m.end()
        if token[:2] in ("//", "/*"):
            blank(at, pos)
        elif token[0] in "'\"":
            blank(at + 1, pos - 1 if len(token) > 1 and token[-1] == token[0] else pos)
        elif token == "`":
            pos = template(pos)
        elif token == "/":
            end = _js_regex_end(text, out, at)
            if end is None and _CJS_REGEX_AFTER_RE.search("".join(out[max(0, at - 12):at])):
                literal = _CJS_REGEX_RE.match(text, at)
                end = literal.end() - 1 if literal else None
            pos = pos if end is None else blank(at + 1, end) + 1
        elif token in "([{":
            stack.append(at)
        elif stack and text[stack[-1]] + token in ("()", "[]", "{}"):
            close[stack[-1]] = at
            if stack.pop() in parts:
                pos = template(pos)
        else:
            paired = False
    return "".join(out), close if paired and not stack else None


class _CjsValue:
    """A value a CommonJS module holds: its `kind` (function, class, enum,
    const, object for a literal or the module's own `exports`, namespace, or
    void for a compiler's `exports.a = void 0` placeholder), the `name` a
    function or class expression is written with or, when `at` is set, the
    name the file declares it by at that offset (its statement from `start`
    to `stop`), the (member or None, specifier) `source` of one a require
    gives, the `names` the module sets on it, {name: _CjsPlace}, and the
    offset of each member the reader left `unread`."""

    def __init__(self, kind: str, name: str | None = None, source: tuple[str | None, str] | None = None) -> None:
        self.kind, self.name, self.source = kind, name, source
        self.at: int | None = None
        self.names: dict[str, _CjsPlace] = {}
        self.unread: list[int] = []

    def declare(self, name: str, at: int, start: int, stop: int) -> None:
        if self.at is None:
            self.name, self.at, self.start, self.stop = name, at, start, stop


class _CjsPlace(NamedTuple):
    """Where `module` gives `value` the export name `name` (None for a whole
    value that has none): the name's offset and its statement's or member's."""
    module: _CjsModule
    name: str | None
    at: int
    start: int
    stop: int
    value: _CjsValue

    def line(self) -> int:
        """The line of the declaration of that name, else of the place."""
        own = self.value.at is not None and self.value.name == self.name
        return self.module.line(self.value.at if own else self.at)


class _CjsModule:
    """One CommonJS module (or a declaration file that types one with
    `export = <value>`), read without running it: `whole`, the _CjsPlace of
    what `module.exports` holds once its top-level statements ran in order,
    so a later `module.exports =` or `delete` takes earlier names away and
    every other name of that value (`const api = module.exports = {}`) sets
    names on it too. `unread` lists the offset of each other use of it,
    which may export more; `es` is true for an ES module, which is not read,
    and `paired` false when the top level cannot be told."""

    def __init__(self, text: str, file: str, package: str | None) -> None:
        self.file = file
        self.text = re.sub(r"\A\ufeff?(?:#!.*)?", lambda m: " " * len(m.group(0)), text)
        self.lines = [0] + [m.end() for m in re.finditer("\n", self.text)]
        self.code, close = _cjs_code(self.text)
        self.close = close or {}
        self.open = {end: start for start, end in self.close.items()}
        self.paired = close is not None
        self.unread: list[int] = []
        self.read_at: set[int] = set()
        self.around: dict[int, int] = {}  # {opening bracket: the one it stands in}, _outside's
        self.typed = typed = _JS_DECLARATION_FILE_RE.search(file) is not None
        if self.paired:
            self._enter_ambient(package)
        self.top = self._children(0, len(self.code))
        self.es = file.endswith((".mjs", ".mts")) or any(
            self._direct(self.top, m.start("at")) for m in _CJS_ES_RE.finditer(self.code))
        own = _CjsValue("object")
        # A declaration file sets its value with `export =` alone: an `exports` there is a name it declares.
        self.held = {"module.exports": own} if typed else {"exports": own, "module.exports": own, "this": own}
        self.whole = _CjsPlace(self, None, 0, 0, 0, own)
        if self.paired and not self.es:
            self._declarations(self.top, 0, len(self.code), self._declare)
            self._statements()
            if not typed:
                self.unread = self.uses(self.whole.value)
            if self.whole.value.source is not None:
                # the module passes on a value that another module it runs may add names to
                self.unread += [m.start("at") for m in _CJS_BARE_REQUIRE_RE.finditer(self.code)
                                if self._direct(self.top, m.start("at")) and not self._goes_on(m.start("at"))
                                and self._bare(m)]

    # -- the text ----------------------------------------------------------

    def _enter_ambient(self, package: str | None) -> None:
        """Keep only the package's own `declare module '<package>' { ... }` block, when it types the module."""
        for m in _JS_AMBIENT_MODULE_RE.finditer(self.code):
            brace = self.code.find("{", m.end())
            name = _js_string(self.text, self.code, m.end(1) - 1)
            if brace < 0 or name != package or not re.search(r"\bexport\s*=", self.code[brace:self.close[brace]]):
                continue
            end = self.close[brace]
            self.code = (re.sub(r"[^\n]", " ", self.code[:brace + 1]) + self.code[brace + 1:end]
                         + re.sub(r"[^\n]", " ", self.code[end:]))
            return

    def _children(self, start: int, end: int) -> list[tuple[int, int]]:
        """(opening, closing) offsets of the outermost brackets between two offsets."""
        out, pos = [], start
        while self.close and (m := re.compile(r"[(\[{]").search(self.code, pos, end)) is not None:
            out.append((m.start(), self.close[m.start()]))
            pos = out[-1][1] + 1
        return out

    @staticmethod
    def _direct(children: list[tuple[int, int]], at: int) -> bool:
        """Whether an offset lies in none of `children`."""
        i = bisect.bisect_right(children, (at, at)) - 1
        return i < 0 or at > children[i][1]

    def _skip(self, pos: int) -> int:
        return _JS_SPACE_RE.match(self.code, pos).end()

    def _end(self, pos: int, limit: int | None = None) -> int:
        """The offset of the `,`, `;` or line end that ends the expression at `pos`, `limit` when none is before it."""
        limit = len(self.code) if limit is None else limit
        while (m := re.compile(r"[(\[{}\]),;\n]").search(self.code, pos, limit)) is not None:
            at, ch = m.start(), m.group(0)
            if ch in "([{":
                pos = self.close[at] + 1
            elif ch != "\n":
                return at
            else:
                following = self._skip(at)
                if not (_CJS_GOES_ON_RE.search(self.code[max(0, at - 20):at].rstrip())
                        or self.code[following:following + 1] in tuple(".,?:+*/%&|^<>=([")):
                    return at
                pos = following
        return limit

    def _goes_on(self, at: int) -> bool:
        """Whether the statement before `at` is not over, so what is there may not run: `if (x)`, `else`, `&&`."""
        while at and self.code[at - 1].isspace():
            at -= 1
        if self.code[at - 1:at] == ")":
            opened = self.open[at - 1]
            return _CJS_CONTROL_RE.search(self.code[max(0, opened - 12):opened]) is not None
        return _CJS_GOES_ON_RE.search(self.code[max(0, at - 6):at]) is not None

    def _bare(self, m: re.Match) -> bool:
        """Whether a `require` statement names a module of the package and does nothing with what it gives."""
        quote = self.code.find(m.group("quote"), m.end())
        return (self.text.startswith(".", m.end()) and
                re.compile(r"\s*\)" + _CJS_VALUE_END).match(self.code, quote + 1) is not None)

    # -- what it declares --------------------------------------------------

    def _declarations(self, children: list[tuple[int, int]], start: int, end: int,
                      found: Callable[[re.Match, str, str], None]) -> None:
        """Call `found` with each declaration directly in a region: its match, kind and name."""
        for m in _CJS_DECLARED_RE.finditer(self.code, start, end):
            if self._direct(children, m.start("at")):
                found(m, m.group("kind"), m.group("name"))

    def _declare(self, m: re.Match, kind: str, name: str) -> None:
        if kind in ("namespace", "module"):
            brace = self._skip(m.end())
            if self.code.startswith("{", brace):
                ambient = self.typed or "declare" in m.group("at").split()
                self._namespace(self.held.setdefault(name, _CjsValue("namespace")), brace, ambient)
            return
        if kind in ("const", "let", "var"):
            typed = _CJS_ANNOTATED_RE.match(self.code, m.end())
            if typed is None:
                return  # _statements reads its value
            value = self._typed(typed.end())
        else:
            value = _CjsValue(kind)
        # no `;` need end a function: on one long line the limit keeps the scan of each to its own signature
        value.declare(name, m.start("name"), m.start("at"), self._end(m.end(), m.end() + CJS_SIGNATURE_MAX))
        held = self.held.setdefault(name, value)
        if held.kind == "namespace":  # declared after the namespace merged into it
            value.names, value.unread = {**held.names, **value.names}, held.unread
            self.held[name] = value

    def _typed(self, pos: int) -> _CjsValue:
        """The value the type at `pos` is of: a function for `(a: string) => void` or an object type with a call
        signature, an object whose members an object type lists, else a const."""
        code = self.code
        if code.startswith("{", pos) and _CJS_ENDED_RE.match(code, self.close[pos] + 1):
            value = _CjsValue("object")
            self._members(value, pos, True)
            return value
        arrow = code.startswith("(", pos) and code.startswith("=>", self._skip(self.close[pos] + 1))
        return _CjsValue("function" if arrow or code.startswith("<", pos) else "const")

    def _namespace(self, value: _CjsValue, brace: int, ambient: bool) -> None:
        """Add the value members a namespace exports, each one when it is `ambient` (declared, with no code); its
        types are no export of the module."""
        end = self.close[brace]
        children = self._children(brace + 1, end)

        def member(m: re.Match, kind: str, name: str) -> None:
            if not ambient and not m.group("at").startswith("export"):
                return
            if kind in ("namespace", "module"):
                if name not in value.names:
                    value.unread.append(m.start("at"))
                return
            stop = comma = self._end(m.end(), m.end() + CJS_SIGNATURE_MAX)
            value.names.setdefault(name, _CjsPlace(self, name, m.start("name"), m.start("at"), stop, _CjsValue(kind)))
            while kind in ("const", "let", "var") and self.code.startswith(",", comma):
                if _CJS_SECOND_RE.match(self.code, comma):
                    value.unread.append(m.start("at"))
                comma = self._end(comma + 1, end)

        self._declarations(children, brace, end, member)
        value.unread += [m.start() for m in _CJS_LISTED_RE.finditer(self.code, brace, end)
                        if self._direct(children, m.start())]

    # -- what its statements do --------------------------------------------

    def _split(self, path: str) -> tuple[str, list[str]]:
        """(what holds the value, the members named on it) of a dotted path; TypeScript's `export =` sets
        `module.exports`."""
        parts = re.sub(r"\s", "", path).split(".")
        if parts[:2] == ["module", "exports"]:
            return "module.exports", parts[2:]
        return ("module.exports" if parts == ["export"] else parts[0]), parts[1:]

    def _statements(self) -> None:
        late: list[tuple[_CjsValue, _CjsPlace, str]] = []  # a getter's value: what it names may be set below it
        for m in _CJS_STATEMENT_RE.finditer(self.code):
            at = m.start("at")
            if not self._direct(self.top, at) or self._goes_on(at):
                continue
            if m.group("gone") is not None:
                base, rest = self._split(m.group("gone"))
                if base in self.held and len(rest) == 1 and self.held[base].names.pop(rest[0], None) is not None:
                    self.read_at.add(m.start("gone"))
            elif m.group("on") is not None:
                self._define(m, late)
            elif m.group("picked") is not None:
                value = self._value(m.end(), True)
                for piece in m.group("picked").split(","):
                    key, _, name = piece.partition("=")[0].partition(":")
                    key, name = key.strip(), name.strip() or key.strip()
                    self.held[name] = self._member(value, key) or _CjsValue("const")
            else:
                while m is not None:
                    self._assign(m)
                    stop = self._end(m.end())
                    m = _CJS_NEXT_RE.match(self.code, stop + 1) if self.code.startswith(",", stop) else None
        for value, place, path in late:
            value.names[place.name] = place._replace(value=self._look(path) or _CjsValue("const"))

    def _assign(self, m: re.Match) -> None:
        """One `a = b.c = <value>`, the first target with its `const`, if any. A value stored under a member of
        something the module does not hold (`state.api = exports`) is left for _uses to find, and a literal's members
        are read when a target is a bare name or is held (`window.api = module.exports = { a, b }`)."""
        targets = [(t, *self._split(t.group(0))) for t in _CJS_PATH_RE.finditer(
            self.code, m.start("chain"), m.end("chain"))]
        kept = all(base in self.held for _, base, rest in targets if rest)
        deep = any(not rest or base in self.held for _, base, rest in targets)
        value, start, stop = self._value(m.end(), deep), m.start("at"), self._end(m.end())
        if not kept:
            self.read_at.discard(m.end())
        for target, base, rest in targets:
            self.read_at.add(target.start())
            if not rest:
                if base == "module.exports":
                    self.whole = _CjsPlace(self, None, target.start(), start, stop, value)
                elif base not in ("exports", "this"):
                    value.declare(base, target.start(), start, stop)
                self.held[base] = value
            elif rest[-1] not in _CJS_NO_EXPORT and (on := self._look(".".join([base, *rest[:-1]]))) is not None:
                on.names[rest[-1]] = _CjsPlace(self, rest[-1], target.start(), target.start(), stop, value)

    def _define(self, m: re.Match, late: list) -> None:
        """`Object.defineProperty(exports, '<name>', ...)` with a value, or a getter that returns a name."""
        base, rest = self._split(m.group("on"))
        name = _js_string(self.text, self.code, m.start("quote"))
        call = self.code.index("(", m.start("at"))
        brace = self.code.find("{", m.end(), self.close[call])
        closing = self.code.find(m.group("quote"), m.end())
        if rest or base not in self.held or brace < 0 or not self.code.startswith(",", self._skip(closing + 1)):
            return
        getter = _CJS_GETTER_RE.search(self.code, brace, self.close[brace] + 1)
        value = re.compile(r"(?<![\w$])value\s*:\s*").search(self.code, brace, self.close[brace])
        if name not in _CJS_NO_EXPORT:
            if getter is None and value is None:
                return
            place = _CjsPlace(self, name, m.start("at"), m.start("at"), self.close[call] + 1, _CjsValue("const"))
            if getter is not None:
                self.read_at.add(getter.start(1))
                late.append((self.held[base], place, getter.group(1)))
            else:
                self.held[base].names[name] = place._replace(value=self._value(value.end(), False))
        self.read_at.add(m.start("on"))

    # -- its values --------------------------------------------------------

    def _member(self, value: _CjsValue | None, name: str) -> _CjsValue | None:
        if value is None or name in value.names:
            return value and value.names[name].value
        return _CjsValue("const", source=(name, value.source[1])) if value.source and not value.source[0] else None

    def _look(self, path: str) -> _CjsValue | None:
        """The value a dotted path names, None for one the module does not hold."""
        base, rest = self._split(path)
        value = self.held.get(base)
        for name in rest:
            value = self._member(value, name)
        return value

    def _value(self, pos: int, deep: bool) -> _CjsValue:
        """The value of the expression at `pos`, an object literal's members read when `deep`; a plain `const` for
        one that is no function, class, object, require or name."""
        code = self.code
        required = _CJS_REQUIRE_RE.match(code, pos)
        if required is not None:
            end = code.find(required.group(1), required.end())
            tail = _CJS_REQUIRED_RE.match(code, end + 1)
            return _CjsValue("const", source=(tail.group(1), self.text[required.end():end]) if tail else None)
        if code.startswith("{", pos):
            if not _CJS_ENDED_RE.match(code, self.close[pos] + 1):
                return _CjsValue("const")  # `{ ... }[key]`: what it gives
            value = _CjsValue("object")
            if deep:
                self._members(value, pos)
            return value
        written = _CJS_WRITTEN_RE.match(code, pos)
        if written is not None:
            body = code.find("{", self.close[written.end()]) if written.group("function") else -1
            if body >= 0 and code.startswith(("(", ".", "["), self._skip(self.close[body] + 1)):
                return _CjsValue("const")  # called in place: what it returns
            own = _CJS_OWN_NAME_RE.match(code, pos)
            return _CjsValue(written.group("function") or "class", own and own.group(1))
        params = _CJS_ASYNC_RE.match(code, pos)
        if _CJS_ARROW_RE.match(code, pos) or (
                params is not None and _CJS_ARROW_END_RE.match(code, self.close[params.end()] + 1)):
            return _CjsValue("function")
        if _CJS_VOID_RE.match(code, pos):
            return _CjsValue("void")
        path = _CJS_PATH_VALUE_RE.match(code, pos)
        held = self._look(path.group(1)) if path else None
        if held is not None:
            self.read_at.add(pos)
        return held or _CjsValue("const")

    def _parts(self, brace: int, typed: bool) -> Iterator[tuple[int, int]]:
        """(start, end) of each member of the object literal, or the `typed` object type, at `brace`: they part at a
        `,` and, in a type, at a `;` and a line end the type does not go on from."""
        code, end, angles = self.code, self.close[brace], 0
        pos = stop = self._skip(brace + 1)
        while pos < end:
            ch = code[stop]
            if stop == end or (not angles and (ch == "," or (typed and (ch == ";" or (
                    ch == "\n" and code[self._skip(stop)] not in "|&?:=.,;"
                    and not _CJS_TYPE_GOES_ON_RE.search(code, max(pos, stop - 20), stop)))))):
                yield pos, stop
                pos = stop = self._skip(stop + 1)
                continue
            if typed:  # a type's `<A, B>`
                angles += (ch == "<") - (ch == ">" and code[stop - 1] != "=")
            stop = self.close.get(stop, stop) + 1

    def _members(self, value: _CjsValue, brace: int, typed: bool = False) -> None:
        """Add the keys of the object literal, or the `typed` object type, at `brace`; a spread, a computed key and
        an index or construct signature are unread, and a call signature makes the value a function."""
        code = self.code
        for pos, stop in self._parts(brace, typed):
            m = _CJS_MEMBER_RE.match(code, pos, stop)
            if code[pos] in "(<":
                value.kind = "function"
                continue
            if m is None or (typed and m.group("key") == "new"):
                value.unread.append(pos)
                continue
            key = m.group("key") or self.text[m.start("quote") + 1:m.end() - 1]
            after = self._skip(m.end())
            if code.startswith("?", after):
                after = self._skip(after + 1)
            if code.startswith(":", after):
                after = self._skip(after + 1)
                given = self._typed(after) if typed else self._value(after, False)
            elif code.startswith(("(", "<"), after):
                given = _CjsValue("const" if m.group("get") else "function")
            elif after >= stop:
                given = self.held.get(key) or _CjsValue("const")
            else:
                value.unread.append(pos)
                continue
            if key not in _CJS_NO_EXPORT:  # a getter's line stands before its setter's
                value.names.setdefault(key, _CjsPlace(self, key, m.start("key") if m.group("key") else m.start("quote"),
                                                      pos, stop, given))

    def class_names(self, value: _CjsValue) -> tuple[set[str], set[str]]:
        """The members this file shows on the instances of the class or constructor function `value`: the ones of its
        class body that are not static, the ones set on its own `this` in its body, not on the `this` of a function or
        class in there, a function bound to it with `.bind(this)` or `.call(this)` included, and the ones its prototype
        is given. One they inherit, or get any other way, is not seen. Then the static ones of its class body."""
        code, static, this = self.code, set(), self._functions()[1]
        own = ("|".join(re.escape(n) for n in {value.name, *(n for n, held in self.held.items() if held is value)} if n)
               or r"(?:module\s*\.\s*)?exports\s*\.\s*default")  # `exports.default = class {}` has no name
        proto = rf"(?<![\w$.])(?:{own})\s*\.\s*prototype(?![\w$])"
        found = set(re.findall(rf"{proto}\s*\.\s*({_CJS_NAME})\s*=(?![=>])", code))
        for m in re.finditer(rf"{proto}\s*=\s*\{{|(?<![\w$.])(?:(?:class|function)\s+(?:{own})|(?:{own})\s*=\s*"
                             r"(?:class|function))(?![\w$])(?:[^{;(]|\((?:[^()]|\([^()]*\))*\))*\{", code):
            inner = [(0, m.end()), *self._children(m.end(), self.close[m.end() - 1]), (self.close[m.end() - 1], 0)]
            kind = re.search(r"(?<![\w$.])(?:class|function)(?![\w$])", m.group(0))
            # where its own `this` is: the body, unless it is an object, and each method at the top of one, unless it is
            # a function's
            tops = {self._this(this, m.end())} if kind else set()
            if not kind or kind.group(0) == "class":
                tops.update(opened for opened, _ in inner[1:-1] if code[opened] == "(")
            found.update(n.group(1) for n in _CJS_ON_THIS_RE.finditer(code, m.end(), inner[-1][0])
                         if self._this(this, n.start()) in tops)
            if not kind or kind.group(0) == "class":
                flat = _CJS_OVER_LINE_RE.sub(r"\1 ", "".join(code[a[1]:b[0] + 1] for a, b in zip(inner, inner[1:])))
                for words, n in _CJS_INSTANCE_RE.findall(flat):
                    (static if "static" in words.split() else found).add(n)
        return found, static

    def _this(self, own: dict[int, int], at: int) -> int | None:
        """Where the class or function starts whose `this` an offset reads (`own`: _functions), None for the file's."""
        return next((own[opened] for opened in self._outside(at) if opened in own), None)

    # -- what it leaves ----------------------------------------------------

    def line(self, at: int) -> int:
        return bisect.bisect_right(self.lines, at)

    def quote(self, line: int) -> str:
        return " ".join(self.text[self.lines[line - 1]:][:400].split("\n")[0].split())[:60]

    def _outside(self, at: int) -> Iterator[int]:
        """The opening brackets an offset stands in, the innermost first."""
        if not self.around:
            self.opened, outer = sorted(self.close), -1
            for opened in self.opened:
                while outer >= 0 and self.close[outer] < opened:
                    outer = self.around[outer]
                self.around[opened], outer = outer, opened
        i = bisect.bisect_left(self.opened, at) - 1
        inner = self.opened[i] if i >= 0 else -1
        while inner >= 0:
            if self.close[inner] > at:
                yield inner
            inner = self.around[inner]

    def _functions(self) -> tuple[dict[int, int], dict[int, int]]:
        """{the bracket a function's parameters open with: the function's end}; and, for each bracket in which `this` is
        not the one around it, {it: the bracket its class or function starts with}: the body of a class, the parameters
        and the body of each function but an arrow."""
        code, functions, own = self.code, {}, {}
        for opened, closed in self.close.items():
            body = self._skip(closed + 1) if code[opened] == "(" else -1
            if code.startswith("=>", body):
                functions[opened] = self._end(self._skip(body + 2))
            elif code.startswith("{", body) and not _CJS_CONTROL_RE.search(code[max(0, opened - 12):opened]):
                functions[opened] = self.close[body]
                own[opened] = own[body] = opened
        own.update((m.end() - 1, m.end() - 1) for m in _CJS_CLASS_RE.finditer(code))
        return functions, own

    def _hidden(self, found: list[tuple[int, int, str]]) -> tuple[set[int], dict[str, list[tuple[int, int]]]]:
        """Of the (start, end, name) in `found`, the offsets that declare a name; and {name: the regions where it is
        a function's own variable or parameter}, `this` hidden in each class and each function but an arrow."""
        code, (functions, own) = self.code, self._functions()
        hidden = {"this": [(start, self.close[opened]) for opened, start in own.items()]}
        listed = []  # the (start, end) of each name or pattern a `var a, { b } = c` declares
        for m in _CJS_LIST_RE.finditer(code):
            pos = m.end()
            while True:
                listed.append((pos, self.close.get(pos, pos)))
                end = self._end(pos)
                if not code.startswith(",", end):
                    break
                pos = self._skip(end + 1)
        listed.sort()
        patterns, declares = set(listed), set()
        for at, end, name in found:
            before = code[max(0, at - 16):at]
            if _CJS_BINDS_RE.search(before) or not self._direct(listed, at):
                inner = next((o for o in self._outside(at)
                              if code[o] == "{" and (o, self.close[o]) not in patterns), None)
                span = None if inner is None else (inner, self.close[inner])
            elif code.startswith("=>", self._skip(end)):
                span = (at, self._end(self._skip(self._skip(end) + 2)))
            else:
                inner = next((o for o in self._outside(at) if code[o] == "("), None)
                if inner not in functions or before.rstrip().endswith("="):
                    continue
                span = (inner, functions[inner])
            declares.add(at)
            if span is not None:
                hidden.setdefault(name, []).append(span)
        for name, spans in hidden.items():
            outermost: list[tuple[int, int]] = []
            for span in sorted(spans):
                if not outermost or span[1] > outermost[-1][1]:
                    outermost.append(span)
            hidden[name] = outermost
        return declares, hidden

    def uses(self, whole: _CjsValue) -> list[int]:
        """The offset of each use of the exported value `whole` that no statement above read and that does more than
        read a member of it, call it, compare it or ask its type, so that it may set a name on it or take one away:
        the value passed to a call, returned or held in something else, a member of it set or deleted. Its names are
        each variable that holds it (`module.exports`, `exports` and the top level's `this` among them), each member
        that does (`api.default`) and what holds such a member, and `module` counts as one; a function's own variable
        or parameter of such a name is another value."""
        code = self.code
        leads = {id(value) for value in {id(v): v for v in self.held.values()}.values()
                 if value is whole or any(place.value is whole for place in value.names.values())}
        names = ["module", *(re.escape(name) for name, value in self.held.items() if id(value) in leads)]
        found = [m for m in re.finditer(rf"(?<![\w$.])({'|'.join(names)})(?![\w$]|(?<=\$)\{{)"
                                        r"((?<=module)\s*\.\s*exports(?![\w$]))?", code)]
        declares, hidden = self._hidden([(m.start(), m.end(), m.group(1)) for m in found])
        unread = []
        for m in found:
            at, end = m.span()
            if at in self.read_at or at in declares or not self._direct(hidden.get(m.group(1), []), at):
                continue
            value = self.held["module.exports"] if m.group(2) else self.held.get(m.group(1))
            while value is not None and (step := _CJS_STEP_RE.match(code, end)) is not None:
                place = value.names.get(step.group(1))
                if place is None or id(place.value) not in leads:
                    break
                value, end = place.value, step.end()
            after = self._skip(end)
            if value is not whole and code.startswith((".", "?."), after):
                continue  # another member of what holds the value
            before = code[max(0, at - 16):at].rstrip()
            # `module["exports"]` is the value itself
            member = (m.group(1) != "module" or m.group(2)) and code.startswith("[", after) and not _CJS_SET_RE.match(
                code, self.close[after] + 1)
            key = code.startswith(":", after) and before[-1:] in ("{", ",")
            if not (member or key or _CJS_READ_RE.match(code, end) or _CJS_ASKED_RE.search(before)) or (
                    before.endswith("delete") or self._pattern(at)):
                unread.append(at)
                named = _CJS_STEP_RE.match(code, end)
                place = whole.names.get(named.group(1)) if named else None
                if place is not None and place.value.kind == "void":  # an enum: `(E || (exports.E = E = {}))`
                    whole.names[place.name] = place._replace(at=at)
        return unread

    def _pattern(self, at: int) -> bool:
        """Whether an offset is in a pattern that is assigned to: `[exports.a] = b`."""
        for opened in self._outside(at):
            if self.code[opened] == "(":
                return False
            index = re.search(r"[\w$)\]]\s*$", self.code[max(0, opened - 8):opened])
            if not index and re.compile(r"\s*=(?![=>])").match(self.code, self.close[opened] + 1):
                return True
        return False


def _cjs_file(base: str, tree: set[str]) -> str | None:
    """The file a path names as Node finds it: itself, with `.js` or `.json`, or its index.js."""
    base = posixpath.normpath(base)
    base = "" if base == "." else base
    return next((c for c in (base, base + ".js", base + ".json", posixpath.join(base, "index.js")) if c in tree), None)


def _cjs_target(spec: str, from_file: str, tree: set[str]) -> str | None:
    """The file a `require('<spec>')` in `from_file` loads (a declaration
    file's types, found as resolve_js_module finds them), None for a
    package or a file that holds no JavaScript or TypeScript."""
    found = None
    if spec.startswith(".") and _file_language(from_file) == "javascript":
        found = _cjs_file(posixpath.join(posixpath.dirname(from_file), spec), tree)
    found = found or resolve_js_module(spec, from_file, tree)
    return found if found is not None and _file_language(found) in RECIPE_LANGUAGES else None


def _manifest(root: Path, pkg: str) -> dict:
    """The package.json of folder `pkg` ("" for the root), {} for one that is missing or holds no object."""
    try:
        data = json.loads(_read_text(root, posixpath.join(pkg, "package.json")) or "{}")
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def _own_name(root: Path, pkg: str) -> str:
    """The name of the package in folder `pkg` in camel case, without its scope: what its user may call its one value."""
    return re.sub(r"[-.]+(\w)", lambda m: m.group(1).upper(), str(_manifest(root, pkg).get("name") or "").split("/")[-1])


def _node_main(root: Path, pkg: str, tree: set[str]) -> str | None:
    """The JavaScript file Node loads for the package in folder `pkg` ("" for
    the root) when its package.json has no `exports` map: its `main`, else
    index.js; None when the tree holds no such file."""
    found = _cjs_file(posixpath.join(pkg, _norm(_manifest(root, pkg).get("main"))), tree)
    return found if found is not None and _file_language(found) == "javascript" else None


def _cjs_entries(root: Path, facts: dict) -> list[dict]:
    """The JS/TS entry points as a CommonJS run reads them: in a package with
    no `exports` map, the file Node loads in place of every other but the
    declaration files."""
    entries = list(facts["js_entries"])
    files = [f for f in facts["in_scope"] if _file_language(f) in JS_FAMILY]
    for pkg in _owners(files, "package.json", facts["tree"]):
        label = pkg or "."
        main = None if any(m["package"] == label for m in facts["maps"]) else _node_main(root, pkg, facts["tree_set"])
        if main is not None and not any(e["file"] == main for e in entries):
            entries.append({"language": "javascript", "file": main, "package": label, "subpath": ".",
                            "resolution": "file", "in_scope": main in set(facts["in_scope"])})
        if main is not None:
            entries = [e for e in entries if e["package"] != label or e["file"] == main
                       or _JS_DECLARATION_FILE_RE.search(e["file"])]
    return entries


def _cjs_rules(language: str, names: list[str]) -> list[dict]:
    """The ast-grep rules that find the functions, classes and variables called one of `names`, their ids
    skf-commonjs-<n>-<kind>."""
    kinds = ["function_declaration", "generator_function_declaration", "class_declaration", "variable_declarator"]
    kinds += ["function_signature", "abstract_class_declaration"] if language != "javascript" else []
    return [{"id": f"{CJS_RULE}-{i}-{kind}", "language": language, "rule": {"kind": kind, "has": {
        "field": "name", "pattern": "$NAME",
        "regex": "^(?:" + "|".join(re.escape(name) for name in names[i:i + CJS_RULE_NAMES]) + ")$"}}}
        for i in range(0, len(names), CJS_RULE_NAMES) for kind in kinds]


def _cjs_signature(signature: str, name: str) -> str:
    """`signature` as the declaration of the function `name` that signature_parts and signature_async read:
    `exports.name = function (a) {` and the members `name: function (a) {` and `async name(a) {` read as
    `function name(a) {` does, and an arrow so assigned as a `const`."""
    at = re.search(r"(?<![\w$])" + re.escape(name) + r"(?![\w$])", signature)
    assigned = re.match(rf"['\"]?\s*(?::|=(?![=>]))\s*(?:{_CJS_CHAIN})?", signature[at.end():]) if at else None
    if assigned is None:
        method = re.match(r"\s*async\s*\*?\s*$", signature[:at.start()]) if at else None
        return f"async function {signature[at.start():]}" if method else signature
    value, functions = re.subn(rf"^((?:async\s+)?function)\s*\*?\s*(?:{_CJS_NAME}\s*)?(?=\()",
                               lambda m: f"{m.group(1)} {name}", signature[at.end() + assigned.end():])
    if functions:
        return value
    return f"const {name} = {value}"


def _cjs_record(place: _CjsPlace, found: dict[tuple[str, int, str], dict]) -> dict | None:
    """The export record of one place: T1 at the declaration ast-grep `found`, else T1-low, as the reader gives its
    line. A name given another declaration stays at the line that names it, with that declaration's kind,
    signature, `declaration_line` and `declaration_signature_line`."""
    value, module, line = place.value, place.module, place.line()
    if value.kind == "void":
        return None  # a placeholder's line declares nothing
    language = _file_language(module.file)
    kind = "re-export" if value.source else value.kind if value.kind in ("function", "class", "enum") else "const"

    def read(name: str, start: int, stop: int, line: int) -> dict:
        rows = module.text[start:min(stop, start + CJS_SIGNATURE_MAX)].strip().split("\n")
        return {"rule": CJS_RULE, "language": language, "file": module.file, "line": line, "name": name,
                "source": value.source[1] if value.source else None, "signature_line": rows[0].strip(),
                "signature": _declaration_signature(rows, 0, language), "text": rows[0]}

    match = here = read(place.name, place.start, place.stop, line)
    if value.at is not None and not value.source:
        at = module.line(value.at)
        match = found.get((module.file, at, value.name)) or read(value.name, value.start, value.stop, at)
    record = _export_record(dict(match, name=place.name, line=line, rule=CJS_RULE),
                            {"metadata": {"export_type": kind}, "rule": {"kind": None}})
    if kind == "function":
        signature = _cjs_signature(match["signature"], match["name"])
        record["params"], record["return_type"] = signature_parts(signature, language, match["name"])
        if signature_async(signature, language, match["name"]):
            record["async"] = True
    if match is not here and value.name != place.name:
        record.update(signature_line=here["signature_line"], declaration_line=match["line"],
                      declaration_signature_line=match["signature_line"])
    if "node" in match and value.name == place.name:
        record["ast_node_type"] = match["node"]
    else:
        record.update(citation=f"[SRC:{module.file}:L{line}]", confidence="T1-low", extraction_method="source-read")
    return record


def _cjs_surface(root: Path, entries: list[dict], tree: set[str], surface: _Surface, in_scope: set[str],
                 scan: Callable[[list[str], list[str]], list[dict]], warnings: list[str],
                 modules: dict[str, _CjsModule | None] | None = None) -> list[dict]:
    """Add the names the CommonJS entry points export to `surface`, a
    declaration file's before a .js file's, and return their records, for
    the files in `in_scope`: a run calls it when it found no export at all.

    A value a `require('./x')` gives is followed to the module that holds
    it, so a top-level `module.exports = require('./x')` passes on x's
    names. Such a name has one record, where x declares it; the module that
    requires it gets one too only when it renames it, or when x declares
    none. The one function or class a module exports is one public name
    however many it goes by (`module.exports = f; module.exports.default =
    f`, or another name in the `.d.ts` of the same subpath): the first, the
    others being `others` rows of it, the package's own name in camel case
    among them, since whoever requires the module names its value. Its entry
    points carry that public name as `one_export`, the names it goes by as
    `other_names`, the module's names as `members` of it, and what its class
    shows as `class_members`. A module with no such value has its `default`
    there. Each entry point gives its names, a warning for what the reader
    left, or both. `modules` keeps the modules read for a next call."""
    modules = {} if modules is None else modules
    merged: dict[str, dict[str, tuple[_CjsPlace, str | None]]] = {}
    given: dict[tuple[str, str | None], str] = {}  # a subpath -> the public name of its one value
    places: dict[tuple[str, str | None], _CjsPlace] = {}

    def module(file: str, package: str | None = None) -> _CjsModule | None:
        if file not in modules:
            text = _read_text(root, file)
            modules[file] = None if text is None else _CjsModule(text, file, package)
        return modules[file]

    def steps(place: _CjsPlace) -> list[_CjsPlace]:
        """The places that give a value: `place`, then each one a require leads to."""
        out = [place]
        while out[-1].value.source is not None:
            member, spec = out[-1].value.source
            file = _cjs_target(spec, out[-1].module.file, tree)
            target = module(file) if file is not None else None
            if target is None or target.es or not target.paired:
                break
            step = (names(target).get(member) or (None,))[0] if member is not None else target.whole
            if step is None and member == "default":
                step = target.whole  # an interop helper's `default` of a module that sets none
            if step is None or any(step is seen for seen in out):
                break
            out.append(step)
        return out

    def names(of: _CjsModule) -> dict[str, tuple[_CjsPlace, str | None]]:
        """{name: (its place, the specifier it is passed on from)} of a module, those of what it passes on included."""
        if of.file not in merged:
            merged[of.file] = {}  # what a cycle reads
            trail, out = steps(of.whole), {}
            for i in range(len(trail) - 1, -1, -1):
                spec = trail[0].value.source[1] if i else None
                out.update({name: (place, spec) for name, place in trail[i].value.names.items()})
            merged[of.file] = out
        return merged[of.file]

    def add(name: str, entry: str, via: str, spec: str | None, place: _CjsPlace) -> None:
        surface.add(name, entry, via, place.module.file, place.line(), spec, place.name)
        surface.reachable.add(place.name)  # a second name of the one value is no internal export
        places.setdefault((place.module.file, place.name), place)

    for entry in sorted(entries, key=lambda e: _JS_DECLARATION_FILE_RE.search(e["file"]) is None):
        file, key = entry["file"], (entry["package"], entry["subpath"])
        read = module(file, _manifest(root, key[0]).get("name"))
        if read is None:
            continue
        trail = steps(read.whole)
        last, before = trail[-1], len(warnings)
        one = last.value if last.value.kind in ("function", "class", "enum") else None
        if one is not None and one.name not in _CJS_UNNAMED:
            given.setdefault(key, one.name)
            spec = trail[0].value.source[1] if len(trail) > 1 else None
            add(given[key], file, "star" if spec else "declaration", spec, last._replace(name=one.name))
        for name, (place, passed) in names(read).items():
            end = steps(place)
            if end[-1].value is one:
                if given.setdefault(key, name) != name:
                    surface.add(given[key], file, "declaration", place.module.file, place.line(), None, name)
                    continue
            spec = passed or (place.value.source[1] if place.value.source else None)
            if end[-1].value.source is not None:
                surface.unresolve(file, name, end[-1].value.source[1], end[-1].module.file)
            shown = end[-1] if end[-1].stop else place  # a module with no value of its own has no line to show
            if shown.name is None:  # a whole value goes by its own name, as an ES module's default does
                own = shown.value.name
                shown = shown._replace(name=name if own in _CJS_UNNAMED else own)
            if shown.name != name or shown.value.kind == "void":
                # a rename, or a name with no declaration to record: the place that gives it has the one record
                places.setdefault((place.module.file, name), place)
            add(name, file, "star" if passed else "re-export" if spec else "declaration", spec, shown)
        for place in trail:
            of, line = place.module, place.module.line(place.at)
            at = f"{of.file} line {line}: `{of.quote(line)}`"
            unread = {*of.unread, *place.value.unread}
            if place.value is not of.whole.value:  # a member of x, as `require('./x').y` gives
                unread |= {*of.uses(place.value)}
            whole_unread = place.value.source is None and place.value.kind in ("const", "void")
            if unread and not whole_unread:
                line = of.line(min(unread))
                more = f" (the first of {len(unread)} such places in the file)" if len(unread) > 1 else ""
                warnings.append(f"{of.file} line {line}: full mode does not read what `{of.quote(line)}` does to the "
                                f"module's exports{more}: read any name it adds or takes away by eye")
            if place is last and place.value.source is not None:
                spec = place.value.source[1]
                surface.unresolve(file, "*", spec, of.file, "commonjs")
                warnings.append(f"{at} passes on the names of '{spec}', a module full mode does not read: read it by "
                                "eye")
            elif place is last and one is not None and key not in given:
                beside = re.sub(r"(?<!\.d)\.([cm]?)[jt]s$", r".d.\1ts", of.file)
                typed = module(beside) if beside in tree else None
                given_name = re.search(rf"\bexport\s*=\s*({_CJS_NAME})", typed.code) if typed else None
                where = (f"{beside} has `export = {given_name.group(1)}`"
                         if given_name and given_name.group(1) not in _CJS_UNNAMED else "read it by eye")
                warnings.append(f"{at} exports a function or class, and this file gives no name for it: {where}")
            elif whole_unread:
                warnings.append(f"{at} exports a value full mode does not read: read the names it holds by eye")
        if len(warnings) == before and one is None and not names(read):
            why = ("is an ES module whose exports no recipe reads" if read.es else
                   "holds brackets full mode cannot pair" if not read.paired else "holds no export full mode reads")
            warnings.append(f"{file} {why}: read the names it exports, if any, by eye")
    warnings[:] = dict.fromkeys(warnings)
    for entry in entries:
        key, read = (entry["package"], entry["subpath"]), module(entry["file"])
        if key not in given and read is not None and "default" in names(read):
            # whoever imports a `default` names it, as they name a function or class that is the whole module
            given[key], end = "default", steps(names(read)["default"][0])[-1]
            if end.value.name not in (*_CJS_UNNAMED, "_default"):
                surface.add("default", entry["file"], "declaration", end.module.file, end.line(), None, end.value.name)
        name = given.get(key)
        if name in surface.names:
            entry["one_export"] = name
            own = name if entry["subpath"] != "." else _own_name(root, entry["package"])
            package_s = {own} if entry["subpath"] == "." and re.fullmatch(_CJS_NAME, own) else set()
            if package_s:
                held = surface.names[name]
                surface.add(name, held["entry"], "declaration", held["file"], held["line"], None, own)  # no row for name
            reads = [r for e in entries if (e["package"], e["subpath"]) == (entry["package"], entry["subpath"])
                     and (r := module(e["file"])) is not None]
            ends = [steps(names(r)["default"][0] if name == "default" and name in names(r) else r.whole)[-1]
                    for r in reads]
            called = {name, *(end.value.name for end in ends)} - {*_CJS_UNNAMED, "_default"}
            shown = [end.module.class_names(end.value) for end in ends]
            instance = set().union(*(on_instances for on_instances, _ in shown))
            entry["other_names"] = sorted((package_s | called) - {name})
            # a name its instances have is the module's under the package's own name alone, unless the source gives the
            # value that name too; what `exports.default = F` gives has none of the module's names on it, unless the
            # module is that value as well (`module.exports = F`)
            whole = {steps(r.whole)[-1].value.name for r in reads}
            owners = {own, *called} if name != "default" or called & whole else {own} - called
            entry["members"] = sorted({f"{by}.{n}" for r in reads for n in names(r) for by in owners
                                       if by and (by not in called or n not in instance)})
            # its class goes by each name the module gives that very value too: `module.exports.LRU = Client`
            held = {n for r, end in zip(reads, ends) for n, (place, _) in names(r).items()
                    if steps(place)[-1].value is end.value}
            entry["class_members"] = sorted({f"{by}.{n}" for both in shown for n in set().union(*both)
                                             for by in (own, *called, *held) if by})

    declared = [p for p in places.values() if p.value.at is not None]
    files = {p.module.file: p.module for p in declared}
    asked = sorted(f for f, m in files.items() if max(map(len, m.text.split("\n"))) <= CJS_LINE_MAX)
    matches = scan(asked, sorted({p.value.name for p in declared if p.module.file in asked}))
    found = {(m["file"], m["line"], m["name"]): dict(m, node=m["rule"].split("-", 3)[3]) for m in matches}
    records = [r for p in places.values() if p.module.file in in_scope and (r := _cjs_record(p, found)) is not None]
    for record in records:
        if record["from"]:
            record["from_file"] = _cjs_target(record["from"], record["source_file"], tree)
    return sorted(records, key=lambda r: (r["source_file"], r["source_line"], r["export_name"]))


# --------------------------------------------------------------------------
# Entry points: Python
# --------------------------------------------------------------------------


def _type_checking(node: ast.stmt) -> bool:
    """An `if TYPE_CHECKING:` (or `typing.TYPE_CHECKING`) block: its body
    never runs, so what it imports is no attribute of the module."""
    test = node.test if isinstance(node, ast.If) else None
    return (isinstance(test, ast.Name) and test.id == "TYPE_CHECKING") or (
        isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING"
        and isinstance(test.value, ast.Name) and test.value.id in ("typing", "typing_extensions"))


def _module_statements(body: list) -> Iterator[ast.stmt]:
    """A module's statements, those inside its module-level if, try, with,
    for, while and match blocks included, never a function's or a class's,
    nor those of an `if TYPE_CHECKING:` body (its `else` runs)."""
    for node in body:
        yield node
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        for field in ("orelse",) if _type_checking(node) else ("body", "orelse", "finalbody"):
            inner = getattr(node, field, None)
            if isinstance(inner, list):
                yield from _module_statements(inner)
        for handler in getattr(node, "handlers", None) or []:
            yield from _module_statements(handler.body)
        for case in getattr(node, "cases", None) or []:
            yield from _module_statements(case.body)


def _target_names(node: ast.AST) -> list[str]:
    if isinstance(node, ast.Name):
        return [node.id]
    if isinstance(node, (ast.Tuple, ast.List)):
        return [n for elt in node.elts for n in _target_names(elt)]
    if isinstance(node, ast.Starred):
        return _target_names(node.value)
    return []


def _literal_names(node: ast.AST | None) -> list[str] | None:
    """The strings of a literal `__all__` value (a list, a tuple, a sum of
    them or one string); None when it holds no literal part."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, (ast.List, ast.Tuple)):
        return [e.value for e in node.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)]
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = _literal_names(node.left), _literal_names(node.right)
        if left is None and right is None:
            return None
        return (left or []) + (right or [])
    return None


class _PartialAll(list):
    """The literal part of an `__all__` that also holds a part no reader of
    its file can list (another module's `__all__`, a list built at run
    time): each name it holds is exported, and other names may be."""


def _listed_all(names: list[str] | None) -> list[str] | None:
    """An `__all__` read whole, or None for none or a _PartialAll."""
    return None if names is None or isinstance(names, _PartialAll) else names


def _py_bindings(text: str, whole: bool = True) -> tuple[list[str] | None, dict[str, dict], list[dict]]:
    """A Python module's (__all__ or None, the names it binds at module
    level, its star imports). A binding: {"line", "kind": "definition" |
    "import" | "module-import"}; a definition's "form" (`def` for a def or
    async def, `class`, `variable` for an assignment); an import's
    "module", "level" and "imported" name. __all__ is None when the module
    has none. When the last value it gives `__all__` (or a `+=`,
    `.extend()` or `.append()` after it) holds a part that is no string
    literal, such as `_target.__all__ + ["SignInError"]`, its literal part
    alone is not the list: __all__ is then that part as a _PartialAll, and
    a reader takes it with the names the module binds and those its star
    imports give, as for a module with none. With `whole` False (quick
    mode, which warns of such a part) it is that literal part as a plain
    list. A value that reads the module's own `__all__`, such as
    `sorted(__all__)` or `__all__ + _x.__all__`, keeps the names before it,
    and in quick mode so does a value with no literal part that replaces
    them, such as `_names()` (_py_all_step). Raises SyntaxError."""
    tree = ast.parse(text)
    all_names: list[str] | None = None
    dynamic = False  # the current __all__ holds a part no reader of this file can list
    bound: dict[str, dict] = {}
    stars: list[dict] = []
    for node in _module_statements(tree.body):
        step = _py_all_step(node, all_names, dynamic, keep=not whole)
        if step is not None:
            all_names, dynamic, _ = step
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            form = "class" if isinstance(node, ast.ClassDef) else "def"
            bound.setdefault(node.name, {"line": node.lineno, "kind": "definition", "form": form})
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for name in [n for t in targets for n in _target_names(t)]:
                bound.setdefault(name, {"line": node.lineno, "kind": "definition", "form": "variable"})
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name == "*":
                    stars.append({"module": node.module, "level": node.level, "line": node.lineno})
                else:
                    bound.setdefault(alias.asname or alias.name, {
                        "line": node.lineno, "kind": "import", "module": node.module,
                        "level": node.level, "imported": alias.name})
        elif isinstance(node, ast.Import):
            for alias in node.names:
                bound.setdefault(alias.asname or alias.name.split(".")[0],
                                 {"line": node.lineno, "kind": "module-import"})
    return (_PartialAll(all_names or []) if dynamic and whole else all_names), bound, stars


_PY_ALL_RE = re.compile(r"^__all__\s*\+?=\s*[\[(]([^\])]*)[\])]", re.M)
# another module's `__all__`, which a module that names it builds its own from
_PY_ALL_OTHER_RE = re.compile(r"\b[A-Za-z_][\w.]*\.__all__\b")
_PY_DEF_RE = re.compile(r"^(?:async\s+)?(def|class)\s+(\w+)", re.M)
_PY_FROM_RE = re.compile(r"^from\s+(\.*)([\w.]*)\s+import\s+(\([^)]*\)|[^\n]+)", re.M)


def _py_text_bindings(text: str, whole: bool = True) -> tuple[list[str] | None, dict[str, dict], list[dict]]:
    """_py_bindings read from text, for a module this Python cannot parse
    (newer syntax): __all__, column-0 def and class, from-imports. __all__
    is a _PartialAll when the module names another module's `__all__`,
    unless `whole` is False, as for _py_bindings."""
    all_names = None
    for m in _PY_ALL_RE.finditer(text):
        all_names = (all_names or []) + re.findall(r"""['"]([^'"]+)['"]""", m.group(1))
    if whole and _PY_ALL_OTHER_RE.search(text):
        all_names = _PartialAll(all_names or [])
    bound: dict[str, dict] = {}
    stars: list[dict] = []
    for m in _PY_DEF_RE.finditer(text):
        bound.setdefault(m.group(2), {"line": _line_of(text, m.start(2)), "kind": "definition", "form": m.group(1)})
    for m in _PY_FROM_RE.finditer(text):
        line, level, module = _line_of(text, m.start()), len(m.group(1)), m.group(2) or None
        for item in m.group(3).strip("() \t").split(","):
            parts = item.split()
            if parts == ["*"]:
                stars.append({"module": module, "level": level, "line": line})
            elif parts and re.fullmatch(r"\w+", parts[0]):
                name = parts[2] if len(parts) == 3 and parts[1] == "as" else parts[0]
                bound.setdefault(name, {"line": line, "kind": "import", "module": module,
                                        "level": level, "imported": parts[0]})
    return all_names, bound, stars


def _py_own_runs(pkg_dir: str, module: str | None) -> list[tuple[str, str]]:
    """How the absolute name `module` can name the package in `pkg_dir` or a module of it: by which trailing runs of its
    folders, each with the folder it starts from, the shortest first (storage, cloud.storage, acme.cloud.storage)."""
    folders = [p for p in pkg_dir.split("/") if p and p != "."]
    runs = [("/".join(folders[:i]), ".".join(folders[i:])) for i in reversed(range(len(folders)))]
    return [(base, run) for base, run in runs if f"{module or ''}.".startswith(run + ".")]


def _py_file_from(base: str, module: str | None, tree: set[str]) -> str | None:
    """The file of the dotted `module` below the folder `base`: the package there for no module."""
    path = "/".join(p for p in (base, *(module.split(".") if module else [])) if p)
    candidates = ([f"{path}.py"] if module else []) + [f"{path}/__init__.py" if path else "__init__.py"]
    return next((c for c in candidates if c in tree), None)


def _py_own_base(pkg_dir: str, module: str | None, tree: set[str]) -> str | None:
    """The folder the absolute `module` starts from when it names a file of the package in `pkg_dir`, else None. More
    folders than the package's own count for a namespace package, one of them holding no __init__.py, and for a module
    below the package: `from foo.foo import x` in foo/foo can import from a compiled module the tree lacks as well as
    from the package itself, so it names no file."""
    for base, run in _py_own_runs(pkg_dir, module):
        if "." in run:
            folders = [posixpath.join(base, *run.split(".")[:n + 1]) for n in range(run.count(".") + 1)]
            if module == run or all(f"{folder}/__init__.py" in tree for folder in folders):
                continue
        if _py_file_from(base, module, tree):
            return base
    return None


def _py_module_file(pkg_dir: str, level: int, module: str | None, tree: set[str]) -> str | None:
    """The file of the module `from <level dots><module> import` names, from
    a module of the package in `pkg_dir`: relative imports, or an absolute
    one within that package (_py_own_base)."""
    if not level:
        base = _py_own_base(pkg_dir, module, tree)
        return None if base is None else _py_file_from(base, module, tree)
    base = pkg_dir
    for _ in range(level - 1):
        if not base:
            return None
        base = posixpath.dirname(base)
    return _py_file_from(base, module, tree)


def _py_submodule(folder: str, name: str, tree: set[str]) -> str | None:
    base = f"{folder}/{name}" if folder else name
    return next((c for c in (f"{base}.py", f"{base}/__init__.py") if c in tree), None)


def _py_entries(files: list[str], tree_set: set[str]) -> list[dict]:
    """The top __init__.py of each package that holds an in-scope file."""
    tops = set()
    for rel in files:
        if _file_language(rel) != "python":
            continue
        folder = posixpath.dirname(rel)
        if (f"{folder}/__init__.py" if folder else "__init__.py") not in tree_set:
            continue
        while folder and (f"{posixpath.dirname(folder)}/__init__.py" if posixpath.dirname(folder)
                          else "__init__.py") in tree_set:
            folder = posixpath.dirname(folder)
        tops.add(f"{folder}/__init__.py" if folder else "__init__.py")
    return [{"language": "python", "file": f, "package": posixpath.dirname(f) or ".", "subpath": None,
             "resolution": "file"} for f in sorted(tops)]


def _py_surface(root: Path, entries: list[dict], tree_set: set[str], surface: _Surface,
                warnings: list[str]) -> None:
    """Add the names each package __init__.py exports: its __all__ when it
    has one, else the public names it defines or imports from its package
    and those its star imports give, through every module they chain to.
    Each name is traced to the module that defines it, through each import
    and star import between (a cycle ends the trace); a submodule is a
    namespace, which makes reachable the names it exports, traced the same
    way, and those of the submodules among them."""
    parsed: dict[str, tuple] = {}
    own_bases: dict[tuple[str, str | None], str | None] = {}
    longest: dict[tuple[str, str], str] = {}  # (module, top): the folder its longest own import starts from

    def bindings(rel: str) -> tuple[list[str] | None, dict[str, dict], list[dict]]:
        if rel not in parsed:
            text = _trace_text(root, rel, surface, warnings)
            try:
                parsed[rel] = _py_bindings(text)
            except SyntaxError as exc:
                warnings.append(f"{rel}: this Python cannot parse it ({exc.msg}, line {exc.lineno}); "
                                "its names are read from its text")
                parsed[rel] = _py_text_bindings(text)
        return parsed[rel]

    def own_base(top: str, module: str | None) -> str | None:
        if (top, module) not in own_bases:
            own_bases[(top, module)] = _py_own_base(top, module, tree_set)
        return own_bases[(top, module)]

    def module_file(rel: str, level: int, module: str | None, top: str) -> str | None:
        """The module `from <level dots><module> import` names in module
        `rel`: relative to its package, or absolute within the package in
        folder `top`. Beside an own import by a longer run of `top`'s
        folders, a shorter one names another library: `openai` beside
        `llama_index.llms.openai.utils`. So a module that names its own
        package both ways loses what the shorter one gives, unless the
        longer one starts with `src`, which no library is called."""
        if level:
            return _py_module_file(posixpath.dirname(rel), level, module, tree_set)
        base = own_base(top, module)
        if base is None:
            return None
        if (rel, top) not in longest:
            _, bound, stars = bindings(rel)
            names = {b["module"] for b in (*bound.values(), *stars) if b.get("module") and not b["level"]}
            bases = [own_base(top, name) for name in names if not name.startswith("src.")]
            longest[(rel, top)] = min((b for b in bases if b is not None), key=len, default=top)
        return _py_file_from(base, module, tree_set) if len(base) <= len(longest[(rel, top)]) else None

    def packaged(rel: str, binding: dict, top: str) -> bool:
        """A binding module `rel` defines, or imports from the package in
        folder `top`: an import from another package is not its own."""
        if binding["kind"] == "definition":
            return True
        return binding["kind"] == "import" and (
            binding["level"] > 0 or module_file(rel, 0, binding["module"], top) is not None)

    def warn_unlisted(rel: str, top: str, is_entry: bool) -> None:
        """Name what gives an entry point names this trace cannot list: an absolute star import that names no file the
        trace finds (another package, a compiled module), and a `__getattr__`, which serves names at run time to who
        imports the entry point, or a star import of a module whose `__all__` it cannot read whole. A module whose
        `__all__` it reads whole leaves out none."""
        listed, bound, stars = bindings(rel)
        if _listed_all(listed) is not None:
            return
        if "__getattr__" in bound and (is_entry or listed is not None):
            _warn_once(warnings, f"{rel} line {bound['__getattr__']['line']}: `__getattr__` can give names at run "
                                 "time, which the public names leave out: read them by eye")
        for star in stars:
            if not star["level"] and module_file(rel, 0, star["module"], top) is None:
                _warn_once(warnings, f"{rel} line {star['line']}: `from {star['module']} import *` names no file "
                                     "the trace finds, so the public names leave out the names it gives: read them "
                                     "by eye")

    star_cache: dict[tuple[str, str], dict[str, str]] = {}

    def star_names(rel: str, top: str, missing: list[tuple[str, str]] | None = None) -> dict[str, str]:
        """{name: the module that binds it} of what `from <rel> import *`
        gives: its __all__, else the public names it defines or imports
        (from its own package) and those its own star imports give.
        `missing` collects the (module, source) of each relative star
        import that names no file; with it, what the trace cannot list is
        warned (warn_unlisted)."""
        if missing is None and (rel, top) in star_cache:
            return star_cache[(rel, top)]
        out: dict[str, str] = {}
        stack, visited = [rel], set()
        while stack:
            module = stack.pop()
            if module in visited:
                continue
            visited.add(module)
            listed, bound, stars = bindings(module)
            if missing is not None:
                warn_unlisted(module, top, is_entry=False)
            if _listed_all(listed) is not None:
                for name in listed:
                    out.setdefault(name, module)
                continue
            for name in listed or []:  # the literal part of an __all__ also built from another module's
                out.setdefault(name, module)
            for name, binding in bound.items():
                if packaged(module, binding, top) and not name.startswith("_"):
                    out.setdefault(name, module)
            chained = []
            for star in stars:
                found = module_file(module, star["level"], star["module"], top)
                if found is not None:
                    chained.append(found)
                elif star["level"] and missing is not None:
                    missing.append((module, "." * star["level"] + (star["module"] or "")))
            stack += reversed(chained)
        star_cache[(rel, top)] = out
        return out

    def resolve(rel: str, name: str, top: str, chain: set[str]) -> tuple[str | None, str, int | None, str]:
        """(module, its name there, line, what it is) that `name`, bound in
        module `rel`, comes from, `what` being `definition`, `submodule`
        (the module is it), `module` (an `import x` binding), `import` (from
        outside the package: no module) or `missing` (bound nowhere the
        trace reaches). `chain` collects each name met."""
        visited: set[tuple[str, str]] = set()
        while (rel, name) not in visited:
            visited.add((rel, name))
            chain.add(name)
            _, bound, stars = bindings(rel)
            binding = bound.get(name)
            package = posixpath.dirname(rel) if rel.endswith("__init__.py") else None
            if binding is None or binding["kind"] == "module-import":
                sub = _py_submodule(package, name, tree_set) if package is not None else None
                if sub:
                    return sub, name, None, "submodule"
                if binding is not None:
                    return rel, name, binding["line"], "module"
                owner = None
                for star in stars:
                    found = module_file(rel, star["level"], star["module"], top)
                    owner = star_names(found, top).get(name) if found is not None else None
                    if owner is not None:
                        break
                if owner is None:
                    return rel, name, None, "missing"
                rel = owner
                continue
            if binding["kind"] == "definition":
                return rel, name, binding["line"], "definition"
            found = module_file(rel, binding["level"], binding["module"], top)
            if found is None:
                return None, binding["imported"], None, "import"
            if found.endswith("__init__.py"):
                # Python's own precedence: the package's explicit binding of
                # the name first, the submodule only when it binds none (or
                # binds the submodule itself, `from . import name` or
                # `from pkg.x import name`); a star import is not read here
                inner = bindings(found)[1].get(binding["imported"])
                if inner is None or (inner["kind"] == "import" and inner["imported"] == binding["imported"]
                                     and module_file(found, inner["level"], inner["module"], top) == found):
                    sub = _py_submodule(posixpath.dirname(found), binding["imported"], tree_set)
                    if sub and sub != rel:
                        return sub, binding["imported"], None, "submodule"
            rel, name = found, binding["imported"]
        return rel, name, None, "missing"

    reached: set[str] = set()

    def reach(rel: str, top: str) -> None:
        """Make reachable what the submodule `rel` exports."""
        if rel in reached:
            return
        reached.add(rel)
        for name, owner in star_names(rel, top).items():
            chain: set[str] = set()
            where, local, _, what = resolve(owner, name, top, chain)
            surface.reachable.update(chain | {local})
            if what == "submodule" and where is not None:
                reach(where, top)

    passes: dict[tuple[str, str], list[tuple[str, str, object]]] = {}

    def direct(rel: str, top: str) -> list[tuple[str, str, object]]:
        """What the submodule `rel` passes on (its star_names), in order:
        (name, "member", a member traced by resolve) or (name, "module",
        the file of a submodule among them); a name from another package
        has no file."""
        if (rel, top) not in passes:
            out: list[tuple[str, str, object]] = []
            for name, owner in star_names(rel, top).items():
                where, local, line, what = resolve(owner, name, top, set())
                if what == "submodule" and where is not None:
                    out.append((name, "module", where))
                else:
                    out.append((name, "member", _member(name, local, where, line)))
            passes[(rel, top)] = out
        return passes[(rel, top)]

    member_lists: dict[tuple[str, str], list[dict]] = {}

    def members(rel: str, top: str) -> list[dict]:
        if (rel, top) not in member_lists:
            member_lists[(rel, top)] = _flatten(rel, lambda module: direct(module, top), "python")
        return member_lists[(rel, top)]

    for entry in [e["file"] for e in entries]:
        top = posixpath.dirname(entry)
        all_names, bound, stars = bindings(entry)
        names: dict[str, str | None]  # name -> the star import that gives it, if one does
        if _listed_all(all_names) is not None:
            names = dict.fromkeys(all_names)
        else:
            # the literal part of an __all__ also built from another module's, then what a module with none gives
            names = dict.fromkeys(all_names or [])
            names.update({name: None for name, binding in bound.items()
                          if packaged(entry, binding, top) and name not in names})
            warn_unlisted(entry, top, is_entry=True)
            missing: list[tuple[str, str]] = []
            for star in stars:
                source = "." * star["level"] + (star["module"] or "")
                found = module_file(entry, star["level"], star["module"], top)
                if found is None:
                    if star["level"] > 0:
                        missing.append((entry, source))
                    continue
                for name in star_names(found, top, missing):
                    names.setdefault(name, source)
            for module, source in missing:
                surface.unresolve(entry, "*", source, module)
        for name, star_source in names.items():
            binding = bound.get(name)
            source = star_source
            if binding is not None and binding["kind"] == "import":
                source = "." * binding["level"] + (binding["module"] or "")
            chain: set[str] = set()
            where, local, line, what = resolve(entry, name, top, chain)
            surface.reachable.update(chain)
            if what == "submodule":
                surface.add(name, entry, "namespace", where, None, source, local, members=members(where, top))
                reach(where, top)
            elif what == "import":
                surface.add(name, entry, "re-export", None, None, source, local)
                surface.unresolve(entry, name, source, entry)
            elif binding is not None and binding["kind"] == "definition":
                surface.add(name, entry, "declaration", entry, binding["line"])
            elif binding is not None and binding["kind"] == "import":
                surface.add(name, entry, "re-export", where, line, source, local)
            elif star_source is not None or (what in ("definition", "module") and where != entry):
                surface.add(name, entry, "star", where, line, source, local)
            else:
                # __all__ lists it but nothing binds it, or an `import x`
                surface.add(name, entry, "declaration", None, None)


# --------------------------------------------------------------------------
# Entry points: Rust
# --------------------------------------------------------------------------

_RUST_ITEM_RE = re.compile(
    r'^pub\s+((?:(?:async|const|unsafe|default|extern(?:\s+"[^"]*")?)\s+)*)'
    r"(fn|struct|enum|trait|type|const|static|union|mod)\s+(?:mut\s+)?((?:r#)?[A-Za-z_]\w*)",
    re.M,
)
_RUST_USE_RE = re.compile(r"^pub\s+use\s+([^;]*);", re.M)
_RUST_MOD_RE = re.compile(r"^(?:pub(?:\([^)]*\))?\s+)?mod\s+((?:r#)?[A-Za-z_]\w*)\s*([;{])", re.M)
_RUST_TOKEN_RE = re.compile(r"r#\w+|\w+|::|[{},*]")


def _rust_items(code: str) -> list[tuple[str, str, int]]:
    """(name, kind, line) of each unrestricted column-0 `pub` item."""
    return [(m.group(3), m.group(2), _line_of(code, m.start(3))) for m in _RUST_ITEM_RE.finditer(code)]


def _rust_use_leaves(tree_text: str) -> list[tuple[list[str], str | None, bool]]:
    """Each (path, alias, glob) a `pub use` tree brings in:
    `a::{b, c::D as E, f::*}` -> (a, b), (a, c, D; E), (a, f; glob)."""
    tokens = _RUST_TOKEN_RE.findall(tree_text)
    leaves: list[tuple[list[str], str | None, bool]] = []

    def parse(i: int, prefix: list[str]) -> int:
        segments: list[str] = []
        while i < len(tokens):
            token = tokens[i]
            if token == "::":
                i += 1
            elif token == "{":
                i += 1
                while i < len(tokens) and tokens[i] != "}":
                    i = parse(i, prefix + segments)
                    if i < len(tokens) and tokens[i] == ",":
                        i += 1
                return i + 1
            elif token == "*":
                leaves.append((prefix + segments, None, True))
                return i + 1
            elif token in (",", "}"):
                break
            elif token == "as" and segments and i + 1 < len(tokens):
                leaves.append((prefix + segments, tokens[i + 1], False))
                return i + 2
            else:
                segments.append(token)
                i += 1
        if segments:
            leaves.append((prefix + segments, None, False))
        return i

    parse(0, [])
    return leaves


def _rust_file(lib: str, path: list[str], tree: set[str]) -> str | None:
    """The file of the crate module at `path` (its names from the crate
    root, whose file is `lib`): <name>.rs or <name>/mod.rs at each level;
    None for a module no such file holds (an inline one, a `#[path]` one)."""
    base, current = posixpath.dirname(lib), lib
    for seg in path:
        stem = f"{base}/{seg}" if base else seg
        current = next((c for c in (f"{stem}.rs", f"{stem}/mod.rs") if c in tree), None)
        if current is None:
            return None
        base = stem
    return current


def _rust_use_path(segments: list[str], here: list[str], mods: set[str]) -> list[str] | None:
    """A `use` path written in the module at `here` as a path from the
    crate root: `crate::` starts at the root, `self::` at `here`, each
    `super::` one module up, and a module `here` declares at `here`; None
    for another crate."""
    segs = [s.removeprefix("r#") for s in segments]
    if not segs:
        return None
    if segs[0] == "crate":
        return segs[1:]
    base = list(here)
    if segs[0] == "self":
        return base + segs[1:]
    if segs[0] == "super":
        while segs and segs[0] == "super":
            if not base:
                return None
            base, segs = base[:-1], segs[1:]
        return base + segs
    return base + segs if segs[0] in mods else None


def _rust_entries(root: Path, files: list[str], tree: list[str], tree_set: set[str]) -> list[dict]:
    """The library root (`[lib] path`, else src/lib.rs) of each crate that
    holds an in-scope file."""
    rust_files = [f for f in files if _file_language(f) == "rust"]
    entries = []
    for crate in _owners(rust_files, "Cargo.toml", tree):
        lib = "src/lib.rs"
        try:
            text = (root / (f"{crate}/Cargo.toml" if crate else "Cargo.toml")).read_text(encoding="utf-8-sig")
            manifest = tomllib.loads(text)
            path = (manifest.get("lib") or {}).get("path")
            lib = _norm(path) if isinstance(path, str) and path.strip() else lib
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError, AttributeError):
            pass
        file = posixpath.normpath(f"{crate}/{lib}" if crate else lib)
        if file in tree_set:
            entries.append({"language": "rust", "file": file, "package": crate or ".", "subpath": None,
                            "resolution": "file"})
    return entries


def _rust_surface(root: Path, entries: list[dict], tree_set: set[str], surface: _Surface,
                  warnings: list[str]) -> None:
    """Add the names each crate root exports: its unrestricted column-0
    `pub` items (a `pub mod` is a namespace) and its `pub use` items, each
    traced to the module file that declares it through the `pub use` items
    between (a cycle ends the trace); a glob `pub use m::*` adds what `m`
    exports, its globs included. The crate root, and each module a `pub
    mod` or a `pub use` of a reachable module names, in turn, are reachable
    files: every recipe match in them is reachable (the recipe keeps to the
    `pub mod` blocks within a file), and so is each name they export."""
    parsed: dict[str, dict] = {}

    def module(rel: str) -> dict:
        """A module file's unrestricted column-0 `pub` items, the modules it
        declares ({name: declared with `;`, its body in a file of its own})
        and its `pub use` leaves, with their lines."""
        if rel not in parsed:
            code = _blank(_trace_text(root, rel, surface, warnings), "rust")
            uses = []
            for use in _RUST_USE_RE.finditer(code):
                for path, alias, glob in _rust_use_leaves(use.group(1)):
                    if path and path[-1] == "self" and not glob:
                        path = path[:-1]
                    if path and alias != "_":
                        uses.append((path, alias, glob, _line_of(code, use.start())))
            parsed[rel] = {"items": _rust_items(code), "uses": uses,
                           "mods": {m.group(1).removeprefix("r#"): m.group(2) == ";"
                                    for m in _RUST_MOD_RE.finditer(code)}}
        return parsed[rel]

    def exported(lib: str, here: list[str]) -> list[str]:
        """The names the module at `here` exports: its `pub` items, its
        `pub use` names and what its globs pass on, in that order."""
        out: dict[str, None] = {}
        stack, visited = [list(here)], set()
        while stack:
            path = stack.pop()
            file = _rust_file(lib, path, tree_set)
            if tuple(path) in visited or file is None:
                continue
            visited.add(tuple(path))
            info = module(file)
            out.update(dict.fromkeys(name for name, _, _ in info["items"]))
            globs = []
            for use, alias, glob, _ in info["uses"]:
                if not glob:
                    out.setdefault(alias or use[-1])
                elif (full := _rust_use_path(use, path, set(info["mods"]))) is not None:
                    globs.append(full)
            stack += reversed(globs)
        return list(out)

    def resolve(lib: str, here: list[str], name: str, chain: set[str]) -> tuple:
        """(file, its name there, line, module path, stop) of what `name`,
        as the module at `here` exports it, is: an item of that file, or a
        module (its path, and its file when one holds it). `stop` is the
        (`use` path, file) where the trace ends in another crate, the file
        None with it; the line is None where the trace ends at a module
        that does not export the name, or at a cycle. `chain` collects each
        name met."""
        visited: set[tuple[tuple[str, ...], str]] = set()
        while (tuple(here), name) not in visited:
            visited.add((tuple(here), name))
            chain.add(name)
            file = _rust_file(lib, here, tree_set)
            if file is None:
                return None, name, None, None, None
            info = module(file)
            item = next(((kind, line) for n, kind, line in info["items"] if n == name), None)
            if item is not None:
                if item[0] != "mod":
                    return file, name, item[1], None, None
                sub = [*here, name.removeprefix("r#")]
                sub_file = _rust_file(lib, sub, tree_set)
                return sub_file or file, name, None if sub_file else item[1], sub, None
            mods = set(info["mods"])
            use = next(((path, line) for path, alias, glob, line in info["uses"]
                        if not glob and (alias or path[-1]) == name), None)
            if use is not None:
                path = use[0]
                full = _rust_use_path(path, here, mods)
                if full is None:
                    return None, path[-1], None, None, ("::".join(path), file)
                if not path[-1][:1].isupper() and _rust_file(lib, full, tree_set) is not None:
                    return _rust_file(lib, full, tree_set), path[-1], None, full, None
                here, name = full[:-1], path[-1]
                continue
            owner = next((full for path, _, glob, _ in info["uses"] if glob
                          for full in [_rust_use_path(path, here, mods)]
                          if full is not None and name in exported(lib, full)), None)
            if owner is None:
                return file, name, None, None, None
            here = owner
        return _rust_file(lib, here, tree_set), name, None, None, None

    def reach(lib: str, here: list[str], reached: set[tuple[str, ...]]) -> None:
        """Make reachable the module at `here`: its file and the names it
        exports, then the modules its `pub mod` and `pub use` items name."""
        if tuple(here) in reached:
            return
        reached.add(tuple(here))
        file = _rust_file(lib, here, tree_set)
        if file is None:
            parent = _rust_file(lib, here[:-1], tree_set)
            if here and parent is not None and module(parent)["mods"].get(here[-1]):
                # a `pub mod name;` whose file is not name.rs or name/mod.rs
                surface.unresolve(lib, here[-1], "::".join(["crate", *here]), parent)
            return
        surface.reachable_files.add(file)
        info = module(file)
        for name, kind, _ in info["items"]:
            surface.reachable.add(name)
            if kind == "mod":
                reach(lib, [*here, name.removeprefix("r#")], reached)
        for path, alias, glob, _ in info["uses"]:
            if glob:
                full = _rust_use_path(path, here, set(info["mods"]))
                if full is not None:
                    reach(lib, full, reached)
                continue
            chain: set[str] = set()
            sub = resolve(lib, here, alias or path[-1], chain)[3]
            surface.reachable.update(chain)
            if sub is not None:
                reach(lib, sub, reached)

    passes: dict[tuple[str, tuple[str, ...]], list[tuple[str, str, object]]] = {}

    def direct(lib: str, here: tuple[str, ...]) -> list[tuple[str, str, object]]:
        """What the module at `here` passes on (exported), in order: (name,
        "member", a member traced as publish traces a name) or (name,
        "module", the path of a module among them that a file of its own
        holds); an inline or `#[path]` module is a member itself, at its
        `pub mod`, and a `pub use` of another crate's item one with no file,
        which (unlike the same form in the crate root) is not unresolved."""
        if (lib, here) not in passes:
            out: list[tuple[str, str, object]] = []
            for name in exported(lib, list(here)):
                file, local, line, sub, stop = resolve(lib, list(here), name, set())
                if stop is not None:
                    out.append((name, "member", _member(name, local, None, None)))
                elif sub is not None and _rust_file(lib, sub, tree_set) is not None:
                    out.append((name, "module", tuple(sub)))
                else:
                    if sub is not None:
                        surface.opaque.add((name, file))
                    out.append((name, "member", _member(name, local, file, line)))
            passes[(lib, here)] = out
        return passes[(lib, here)]

    member_lists: dict[tuple[str, tuple[str, ...]], list[dict]] = {}

    def members(lib: str, here: list[str]) -> list[dict] | None:
        """The members of the module at `here`; None when no file of its own holds it."""
        if _rust_file(lib, here, tree_set) is None:
            return None
        key = (lib, tuple(here))
        if key not in member_lists:
            member_lists[key] = _flatten(tuple(here), lambda path: direct(lib, path), "rust")
        return member_lists[key]

    def publish(lib: str, here: list[str], name: str, via: str, source: str | None,
                reached: set[tuple[str, ...]]) -> None:
        """Add public `name`, which the module at `here` exports, traced to
        what it is."""
        chain: set[str] = set()
        file, local, line, sub, stop = resolve(lib, here, name, chain)
        surface.reachable.update(chain)
        if stop is not None:
            surface.add(name, lib, via, None, None, source, local)
            surface.unresolve(lib, name, *stop)
        elif sub is not None:
            surface.add(name, lib, "namespace", file, line, "::".join(sub), members=members(lib, sub))
            reach(lib, sub, reached)
        else:
            surface.add(name, lib, via, file, line, source, local)

    for lib in [e["file"] for e in entries]:
        surface.reachable_files.add(lib)
        reached: set[tuple[str, ...]] = set()
        info = module(lib)
        for name, kind, line in info["items"]:
            if kind != "mod":
                surface.add(name, lib, "declaration", lib, line)
                continue
            sub = [name.removeprefix("r#")]
            sub_file = _rust_file(lib, sub, tree_set)
            surface.add(name, lib, "namespace", sub_file or lib, None if sub_file else line,
                        members=members(lib, sub))
            reach(lib, sub, reached)
        for path, alias, glob, _ in info["uses"]:
            if not glob:
                publish(lib, [], alias or path[-1], "re-export", "::".join(path[:-1]) or None, reached)
                continue
            full = _rust_use_path(path, [], set(info["mods"]))
            if full is None or _rust_file(lib, full, tree_set) is None:
                # another crate's module, or one no file of its own holds
                surface.unresolve(lib, "*", "::".join(path), lib)
                continue
            for name in exported(lib, full):
                publish(lib, full, name, "star", "::".join(path), reached)


# --------------------------------------------------------------------------
# Entry points: Go
# --------------------------------------------------------------------------

_GO_FUNC_RE = re.compile(r"^func\s+([^\W\d]\w*)", re.M)
_GO_DECL_RE = re.compile(r"^(?:type|var|const)\s+([^\W\d]\w*)", re.M)
_GO_GROUP_RE = re.compile(r"^(?:type|var|const)\s*\(\s*$")
_GO_SPEC_RE = re.compile(r"^\t([^\W\d]\w*(?:[ \t]*,[ \t]*[^\W\d]\w*)*)")
_GO_MAIN_RE = re.compile(r"^package\s+main\b", re.M)


def _go_names(code: str) -> list[tuple[str, int]]:
    """(name, line) of each capitalized top-level func (not a method),
    type, var and const, grouped declarations included."""
    found = [(m.group(1), _line_of(code, m.start(1))) for rx in (_GO_FUNC_RE, _GO_DECL_RE)
             for m in rx.finditer(code)]
    lines = code.split("\n")
    i = 0
    while i < len(lines):
        if _GO_GROUP_RE.match(lines[i]):
            i += 1
            while i < len(lines) and not lines[i].startswith(")"):
                spec = _GO_SPEC_RE.match(lines[i])
                if spec:
                    found += [(n, i + 1) for n in re.split(r"[ \t]*,[ \t]*", spec.group(1))]
                i += 1
        i += 1
    return sorted((n, ln) for n, ln in found if n[0].isupper())


def _go_surface(root: Path, files: list[str], surface: _Surface, entries: list[dict]) -> None:
    """Add the capitalized top-level names of the in-scope Go files outside
    _test.go files, package main and internal/ folders."""
    packages: set[str] = set()
    for rel in files:
        if (_file_language(rel) != "go" or rel.endswith("_test.go")
                or "internal" in rel.split("/")[:-1]):
            continue
        code = _blank(_read_text(root, rel) or "", "go")
        if _GO_MAIN_RE.search(code):
            continue
        packages.add(posixpath.dirname(rel) or ".")
        for name, line in _go_names(code):
            surface.add(name, rel, "declaration", rel, line)
    entries.extend({"language": "go", "file": p, "package": p, "subpath": None, "resolution": "package"}
                   for p in sorted(packages))


# --------------------------------------------------------------------------
# The run
# --------------------------------------------------------------------------


def entry_point_diff(exports: list[dict], surfaces: dict[str, _Surface], entries: list[dict],
                     in_scope: set[str]) -> tuple[dict[str, str], dict[tuple[str, str], dict], list[dict],
                                                  list[tuple[str, dict]], list[tuple[str, dict]],
                                                  list[tuple[str, dict]]]:
    """The entry-point diff, one language family at a time: (status by
    family, public names {(family, name): info}, internal export records,
    and (family, info) of the extraction gaps, of the names outside scope
    and of the other in-scope definitions of public names, `_Surface`'s
    `others`, which no gap or outside_scope row reads: those go by name).
    A family whose entry points declare names diffs them with its
    exports: an export no entry point names, nor traces back to, nor makes
    reachable (a name, or any export of a reachable file), is internal. A
    declared name, at the file `_Surface` kept for it (not always the first
    entry point's in path order), is outside scope when a file out of scope
    defines it, even when a recipe found its name in another file (another
    definition: no recipe reads a file out of scope), and a gap when no
    recipe found it and a file in scope defines it (or the trace found no
    file); a module is no recipe's target, so neither: a namespace with
    `members` has each member diffed in its place, found when a recipe
    found its name, or its `local` one, in its file, and given no row of
    its own when a declared name has its name and file, else one row
    however many namespaces pass it on, which names one of them
    (`namespace`, which only an outside_scope row writes out) and takes
    its entry: the namespace of the member's own name when one of them has
    it (#1031), else the first the entry points declare; one whose
    members are unknown (None), or a member that is such a module
    (`opaque`), is no gap. In a family with no entry point, or only empty
    ones, every export is public."""
    statuses: dict[str, str] = {}
    public: dict[tuple[str, str], dict] = {}
    internal: list[dict] = []
    gaps: list[tuple[str, dict]] = []
    outside: list[tuple[str, dict]] = []
    others: list[tuple[str, dict]] = []
    entry_families = {FAMILY_OF[e["language"]] for e in entries}
    families = {FAMILY_OF[e["language"]] for e in exports} | entry_families
    for family in sorted(families | {f for f, s in surfaces.items() if s.names}):
        records = [e for e in exports if FAMILY_OF[e["language"]] == family]
        declared = surfaces[family].names
        if not declared:
            statuses[family] = "empty-barrel" if family in entry_families else "no-entry-point"
            for e in records:
                public.setdefault((family, e["export_name"]), {
                    "name": e["export_name"], "entry": None, "via": "declaration", "from": None,
                    "local": None, "file": e["source_file"], "line": e["source_line"]})
            continue
        statuses[family] = "barrel"
        surface = surfaces[family]
        names = {e["export_name"] for e in records}
        traced = {info["local"] for info in declared.values() if info["local"]} | surface.reachable
        public.update(((family, name), info) for name, info in declared.items())
        others.extend((family, dict(info)) for name in sorted(surface.others) for info in surface.others[name])
        seen: set[str] = set()
        for e in records:
            name = e["export_name"]
            if (name not in declared and name not in traced and name not in seen
                    and e["source_file"] not in surface.reachable_files):
                seen.add(name)
                internal.append(e)
        for name, info in declared.items():
            if info["via"] == "namespace":
                continue
            # A recipe never reads a file out of scope: a name it found elsewhere is another definition.
            if info["file"] is not None and info["file"] not in in_scope:
                outside.append((family, info))
            elif name not in names and (info["local"] or name) not in names:
                gaps.append((family, info))
        # A namespace's members, each by its name (or `local`) and file, or
        # by name alone when it has no file, as a declared name is: a name
        # at a file a declared name already gives counts once. A member
        # several namespaces pass on gets one row, through the namespace of
        # its own name when one of them has it, else through the first, so
        # the entry point's import order does not pick it (#1031).
        found = {(e["export_name"], e["source_file"]) for e in records}
        given = {(info["name"], info["file"]) for info in declared.values() if not _has_members(info)}
        passed: dict[tuple[str, str | None], list[tuple[dict, dict]]] = {}
        for info in declared.values():
            for member in info["members"] if _has_members(info) else []:
                key = (member["name"], member["file"])
                if (key in given or key in found or key in surface.opaque
                        or (member["local"] and (member["local"], member["file"]) in found)
                        or (member["file"] is None and {member["name"], member["local"]} & names)):
                    continue
                passed.setdefault(key, []).append((info, member))
        for (name, file), through in passed.items():
            info, member = next((pair for pair in through if pair[0]["name"] == name), through[0])
            row = {"name": name, "entry": info["entry"], "file": file, "line": member["line"],
                   "namespace": info["name"]}
            (gaps if file is None or file in in_scope else outside).append((family, row))
    return statuses, public, internal, gaps, outside, others


def _has_members(info: dict) -> bool:
    """A namespace item whose module's members the trace read (a list, maybe empty)."""
    return info.get("via") == "namespace" and isinstance(info.get("members"), list)


def _public_keys(public: dict[tuple[str, str], dict]) -> set[tuple[str, str, str | None]]:
    """The (family, name, file) exports_public_api counts: each public name
    but a namespace with members, in its place each member, and so a member
    that is also a declared name (or another namespace's member) once."""
    keys: set[tuple[str, str, str | None]] = set()
    for (family, _), info in public.items():
        if _has_members(info):
            keys.update((family, m["name"], m["file"]) for m in info["members"])
        else:
            keys.add((family, info["name"], info["file"]))
    return keys


def _other_keys(others: list[tuple[str, dict]]) -> set[tuple[str, str, str | None]]:
    """The (family, name, file) of the other in-scope definitions of public
    names (#830), which join the public keys in the set effective_denominator
    and curated_subset read, never exports_public_api: a name still counts
    once, when any of its files matches."""
    return {(family, info["name"], info["file"]) for family, info in others
            if isinstance(info.get("name"), str) and info["name"] and isinstance(info.get("file"), str)
            and info["file"]}


def _head_cap(value: int | None, tier: str | None, scope_type: str | None) -> int | None:
    if value is not None:
        return value or None
    return HEAD_CAPS.get((tier, scope_type), DEFAULT_HEAD_CAP)


def _workspaces(root: Path, tree: list[str], tree_set: set[str]) -> dict:
    """skf-detect-workspaces.py's result over `tree` (its workspaces
    resolved against those paths), with the content of each root manifest
    of WORKSPACE_MANIFESTS that `tree_set` lists. No brief scope applies:
    the monorepo arm reads it through _monorepo."""
    manifests = {}
    for name in WORKSPACE_MANIFESTS:
        if name in tree_set:
            text = _read_text(root, name)
            if text is not None:
                manifests[name] = text
    return _sibling("skf-detect-workspaces.py").detect({"tree": tree, "manifests": manifests})


def _monorepo(root: Path, tree: list[str], excludes: list[str],
              glob_match: Callable[[str, str], bool]) -> tuple[bool, str | None]:
    """Arm (a): (is the source a monorepo, its manifest kind), from
    skf-detect-workspaces.py over the tree the brief keeps, its
    scoped_tree: a workspace member counts only through the files no
    scope.exclude glob matches, every root manifest stays, and a workspace
    with no member left is none (#780)."""
    kept = _sibling("skf-detect-workspaces.py").scoped_tree(tree, excludes, glob_match)
    result = _workspaces(root, kept, set(kept))
    return bool(result.get("is_monorepo")), result.get("manifest_kind")


def _workspace_sources(result: dict, tree: list[str], wanted: set[str]) -> list[set[str]]:
    """The source files (of a language --language selects) under each
    workspace of `result`, one set per workspace that holds any. _scope_facts
    passes the workspaces skf-detect-workspaces.py finds over the whole
    tree, scope.exclude aside (unlike arm (a)): a member the brief drops is
    still part of the repository the brief chose a subset of."""
    sources = []
    for workspace in result.get("workspaces") or [] if result.get("is_monorepo") else []:
        folder = _norm(workspace.get("path") if isinstance(workspace, dict) else "").strip("/")
        files = {f for f in tree if (not folder or f.startswith(folder + "/")) and _file_language(f) in wanted}
        if files:
            sources.append(files)
    return sources


def denominator_count(counted: set[tuple[str, str, str | None]], tree: list[str], includes: list[str],
                      excludes: list[str], tier_a: list[str], glob_match: Callable[[str, str], bool],
                      read_all: bool) -> tuple[int, str, set[str], str | None]:
    """(effective_denominator, its basis, the files it counts, a warning or None)
    over the (family, name, file) keys `counted`: each name once whose file
    matches scope.include (any file with no glob), scope.tier_a_include when
    given (a tier A name counts only in a file scope.include matches too) and
    no scope.exclude glob. A tier A list that counts no name falls back to
    scope.include (else every file) once a name was counted and every file
    was read (`read_all`)."""

    def files_matching(globs: list[str]) -> set[str]:
        return {f for f in tree if (not globs or any(glob_match(f, g) for g in globs))
                and not any(glob_match(f, g) for g in excludes)}

    in_include = files_matching(includes)
    denominator_files = (files_matching(tier_a) & in_include) if tier_a else in_include
    basis = "tier_a_include" if tier_a else ("scope.include" if includes else "all-files")
    warning = None
    if tier_a and counted and read_all and not any(file in denominator_files for _, _, file in counted):
        basis = "scope.include" if includes else "all-files"
        denominator_files = in_include
        counts_what = "scope.include" if includes else "every file"
        warning = f"scope.tier_a_include counts no public name: effective_denominator counts {counts_what}"
    # Each name once, as Test Skill's sets of names count it: a name the entry points pass on
    # from two files, or in two languages, is two keys but one name.
    count = len({name for _, name, file in counted if file in denominator_files})
    return count, basis, denominator_files, warning


def curated_subset(counted: set[tuple[str, str, str | None]], basis: str, tree: list[str], includes: list[str],
                   excludes: list[str], tier_a: list[str], glob_match: Callable[[str, str], bool],
                   arms: dict, workspace_sources: list[set[str]]) -> bool:
    """Whether the files the count read are a curated subset rather than the
    whole workspace (in a single-package repository, the whole package): the
    files the basis globs list (a tier A list's, among those scope.include
    lists; under arm (b), less those scope.exclude drops) leave out a file
    that defines a counted public name or every source file of one of
    `workspace_sources` (the workspaces found over the whole tree,
    scope.exclude aside, so excluding a member the include globs leave out
    anyway changes nothing). A basis of all-files lists none."""
    if basis == "all-files":
        return False
    files = {f for f in tree if not includes or any(glob_match(f, g) for g in includes)}
    if basis == "tier_a_include":
        files = {f for f in files if any(glob_match(f, g) for g in tier_a)}
    if arms.get("specific_modules"):
        files = {f for f in files if not any(glob_match(f, g) for g in excludes)}
    tree_set = set(tree)
    defining = {file for _, _, file in counted if file in tree_set}
    return bool(defining - files) or any(not (sources & files) for sources in workspace_sources)


def effective_denominator_decision(arms: dict, scope_type: str | None, basis: str, curated: bool, count: int,
                                   incomplete: bool) -> dict:
    """Whether create-skill and update-skill store the count as
    stats.effective_denominator, the brief's scope.notes aside: {store, reason},
    the reason naming the first condition that fails."""
    if scope_type == "reference-app":
        reason = "reference-app"
    elif incomplete:
        reason = "incomplete-run"
    elif not any(arms.get(arm) for arm in DENOMINATOR_ARMS):
        reason = "no-arm"
    elif scope_type == "full-library":
        reason = "full-library"
    elif basis == "all-files":
        reason = "all-files"
    elif not curated:
        reason = "not-curated"
    elif count == 0:
        reason = "zero-count"
    else:
        return {"store": True, "reason": "curated-subset"}
    return {"store": False, "reason": reason}


def _select_files(root: Path, candidates: list[str], listed: bool, includes: list[str], excludes: list[str],
                  wanted: set[str], glob_match: Callable[[str, str], bool], issues: list[dict],
                  warnings: list[str]) -> tuple[list[str], list[str], list[str]]:
    """(the files in scope, the in-scope source files no recipe reads, the
    include globs no candidate matches). A file a --files-from list names
    that is missing, or that no recipe reads, is an issue; an include glob
    no candidate matches, a warning too."""
    in_scope: list[str] = []
    without_recipes: list[str] = []
    used = dict.fromkeys(includes, False)
    for rel in candidates:
        hits = [g for g in includes if glob_match(rel, g)]
        used.update(dict.fromkeys(hits, True))
        if (includes and not hits) or any(glob_match(rel, g) for g in excludes):
            continue
        if listed and not (root / rel).is_file():
            issues.append({"file": rel, "issue": "missing"})
            continue
        language = _file_language(rel)
        if language is None or language not in wanted:
            extension = posixpath.splitext(rel)[1].lower()
            if listed:
                issues.append({"file": rel, "issue": "no-recipes"})
            elif extension in NO_RECIPE_EXTENSIONS:
                without_recipes.append(rel)
            continue
        in_scope.append(rel)
    unmatched = [g for g, hit in used.items() if not hit]
    warnings += [f"scope.include pattern {g!r} matches no file" for g in unmatched]
    return in_scope, without_recipes, unmatched


def _by_extension(files: list[str]) -> dict[str, int]:
    """`files_without_recipes`: how many of `files` each extension has."""
    return dict(sorted(Counter(posixpath.splitext(f)[1].lower() for f in files).items()))


def _unmatched_tier_a(tier_a: list[str], includes: list[str], tree: list[str],
                      glob_match: Callable[[str, str], bool], warnings: list[str]) -> list[str]:
    """The tier A globs that match no file of `tree` (the whole tree, regardless
    of --files-from and before the excludes), with a warning for each, and one
    for each that matches only files outside scope.include."""
    unmatched = [g for g in dict.fromkeys(tier_a) if not any(glob_match(f, g) for f in tree)]
    warnings += [f"scope.tier_a_include pattern {g!r} matches no file" for g in unmatched]
    warnings += [f"scope.tier_a_include pattern {g!r} matches only files outside scope.include"
                 for g in dict.fromkeys(tier_a) if includes and g not in unmatched
                 and not any(glob_match(f, g) and any(glob_match(f, i) for i in includes) for f in tree)]
    return unmatched


def _brief_scope(args: argparse.Namespace) -> dict:
    """The scope globs, scope type and languages: the flags', else the brief's."""
    brief = _read_brief(Path(args.brief)) if args.brief else {}
    language_values = args.language or ([brief["language"]] if brief.get("language") else [])
    wanted, unknown_languages = _wanted_languages(language_values)
    return {
        "includes": [g for g in (_norm(v) for v in (args.include or brief.get("include") or [])) if g],
        "excludes": [g for g in (_norm(v) for v in (args.exclude or brief.get("exclude") or [])) if g],
        "tier_a": [g for g in (_norm(v) for v in (args.tier_a_include or brief.get("tier_a_include") or [])) if g],
        "scope_type": args.scope_type or brief.get("type"),
        "wanted": wanted,
        "glob_match": _sibling("skf-resolve-authoritative-files.py").glob_match,
        "warnings": [f"no recipe reads {value} files" for value in unknown_languages],
    }


def _scope_facts(args: argparse.Namespace, root: Path) -> dict:
    """What full mode and denominator mode know before any recipe runs: the
    brief's scope, the files in scope, the entry points and the arms."""
    scope = _brief_scope(args)
    includes, excludes, tier_a = scope["includes"], scope["excludes"], scope["tier_a"]
    scope_type, wanted, glob_match = scope["scope_type"], scope["wanted"], scope["glob_match"]
    warnings: list[str] = scope["warnings"]
    issues: list[dict] = []
    tree = list_tree(root)
    tree_set = set(tree)
    files_from = getattr(args, "files_from", None)
    listed = _read_file_list(Path(files_from)) if files_from else None
    in_scope, without_recipes, unmatched_include = _select_files(
        root, tree if listed is None else listed, listed is not None, includes, excludes, wanted, glob_match,
        issues, warnings)
    # A tier A glob is matched against the whole tree under --source-root (the
    # tree effective_denominator reads).
    unmatched_tier_a = _unmatched_tier_a(tier_a, includes, tree, glob_match, warnings)

    # The entry points and the arms need no ast-grep.
    in_scope_set = set(in_scope)
    surfaces = {family: _Surface(family, in_scope_set) for family in FAMILIES}
    js_entries, maps, unresolved_subpaths = _js_entries(root, in_scope, tree, tree_set, warnings)
    py_entries = _py_entries(in_scope, tree_set)
    rust_entries = _rust_entries(root, in_scope, tree, tree_set)
    go_entries: list[dict] = []
    _go_surface(root, in_scope, surfaces["go"], go_entries)
    entries = js_entries + py_entries + rust_entries + go_entries
    for entry in entries:
        # a Go entry is a package folder, which the files in scope give
        entry["in_scope"] = entry["language"] == "go" or entry["file"] in in_scope_set
        if not entry["in_scope"] and entry["subpath"] is not None:
            warnings.append(f"public entry point {entry['file']} (subpath '{entry['subpath']}' of package "
                            f"{entry['package']}) is outside the files in scope: widen scope.include to document "
                            "the names it exports (entry_point_diff.outside_scope), which effective_denominator "
                            "leaves out")
    monorepo, monorepo_kind = _monorepo(root, tree, excludes, glob_match)
    arms = {
        "monorepo": monorepo,
        "monorepo_kind": monorepo_kind,
        "specific_modules": scope_type == "specific-modules" and not monorepo,
        "multi_subpath_exports": not monorepo and any(m["non_root_subpaths"] > 1 for m in maps),
    }
    return {
        "includes": includes, "excludes": excludes, "tier_a": tier_a, "scope_type": scope_type, "wanted": wanted,
        "glob_match": glob_match, "warnings": warnings, "issues": issues, "tree": tree, "tree_set": tree_set,
        "in_scope": in_scope, "without_recipes": without_recipes, "unmatched_include": unmatched_include,
        "unmatched_tier_a": unmatched_tier_a, "surfaces": surfaces, "js_entries": js_entries, "maps": maps,
        "unresolved_subpaths": unresolved_subpaths, "py_entries": py_entries, "rust_entries": rust_entries,
        "entries": entries, "arms": arms,
        "workspace_sources": _workspace_sources(_workspaces(root, tree, tree_set), tree, wanted),
    }


def _scope_record(args: argparse.Namespace, facts: dict) -> dict:
    """The `scope` object full mode and denominator mode write."""
    return {"include": facts["includes"], "exclude": facts["excludes"], "tier_a_include": facts["tier_a"] or None,
            "type": facts["scope_type"], "languages": sorted(facts["wanted"]),
            "files_from": getattr(args, "files_from", None), "unmatched_include": facts["unmatched_include"],
            "unmatched_tier_a_include": facts["unmatched_tier_a"]}


def _denominator_counts(facts: dict, counted: set[tuple[str, str, str | None]], public_api: int, internal: int,
                        incomplete: bool, warnings: list[str],
                        chooses: set[tuple[str, str, str | None]] | None = None) -> dict:
    """The `counts` object: the two API counts, effective_denominator with its
    basis and files, whether those files are a curated subset, and the
    decision whether to store the count. With `chooses`, those keys pick the
    files, as they do with no default of an export list added, and `counted`
    is counted in them."""
    wanted, counted = counted, counted if chooses is None else chooses
    count, basis, denominator_files, warning = denominator_count(
        counted, facts["tree"], facts["includes"], facts["excludes"], facts["tier_a"], facts["glob_match"],
        not incomplete)
    if chooses is not None:
        count = len({name for _, name, file in wanted if file in denominator_files})
    if warning:
        warnings.append(warning)
    curated = curated_subset(counted, basis, facts["tree"], facts["includes"], facts["excludes"], facts["tier_a"],
                             facts["glob_match"], facts["arms"], facts["workspace_sources"])
    return {
        "exports_public_api": public_api,
        "exports_internal": internal,
        "effective_denominator": count,
        "effective_denominator_basis": basis,
        "denominator_files": len(denominator_files),
        "curated_subset": curated,
        "effective_denominator_decision": effective_denominator_decision(
            facts["arms"], facts["scope_type"], basis, curated, count, incomplete),
    }


# --------------------------------------------------------------------------
# Entry points: the default export a .js file names in an export list
# --------------------------------------------------------------------------

LISTED_RULE = "skf-listed-default"  # the `ast_recipe` of its record
_LISTED_FORM = {"rule": {"kind": "export_specifier"}, "metadata": {"export_type": "const"}}
_SPECIFIER_COMMENT_RE = re.compile(r"""(?P<string>"[^"]*"|'[^']*')|/\*.*?\*/|//[^\n]*""", re.DOTALL)


def _listed_rule() -> dict:
    """The `default` of a .js file's export list (`export { f as default }`, `export { default } from './f.js'`), which
    ast-grep's JavaScript grammar reads as a keyword, so that no recipe's `$NAME` captures it."""
    word = {"regex": "^default$", "pattern": "$$NAME"}
    return {"id": LISTED_RULE, "language": "javascript", "rule": {
        "kind": "export_specifier",
        "inside": {"kind": "export_clause", "inside": {
            "kind": "export_statement", "inside": {"kind": "program"},
            "any": [{"has": {"field": "source", "has": {"kind": "string_fragment", "pattern": "$SOURCE"}}},
                    {"not": {"has": {"field": "source", "regex": "."}}}]}},
        "any": [{"has": {"field": "alias", **word}},
                {"all": [{"not": {"has": {"field": "alias", "regex": "."}}}, {"has": {"field": "name", **word}}]}]}}


def _brief_files(args: argparse.Namespace, facts: dict) -> tuple[set[str], set[str]]:
    """(the files the brief covers, those of them whose names count): what scope.include and scope.exclude keep of the
    tree, and tier A's among them when it is given; no file for a component library. --default-brief gives the scope in
    place of the run's own: with --files-from that holds no glob, and the list is no brief. No glob, or a brief that
    cannot be read, covers every file."""
    globs, brief = [facts["includes"], facts["excludes"], facts["tier_a"]], {}
    if args.default_brief:
        try:
            brief = _read_brief(Path(args.default_brief))
        except RunnerError as exc:
            facts["warnings"].append(f"{exc}; the default export of a .js file's export list counts as in its scope")
        globs = [[g for g in map(_norm, brief.get(key) or []) if g] for key in ("include", "exclude", "tier_a_include")]
    if "component-library" in (args.recipe_set, facts["scope_type"], brief.get("type")):
        return set(), set()
    include, exclude, tier_a = globs
    covered, counted = (denominator_count(set(), facts["tree"], include, exclude, tier, facts["glob_match"], False)[2]
                        for tier in ([], tier_a))
    return covered, counted


def _cjs_names(root: Path, facts: dict, entries: list[dict]) -> Iterator[tuple[dict, set[str]]]:
    """(the entry point as the CommonJS reader left it, the names its module gives) of each of `entries`, read from its
    text alone, each file once however often this is asked."""
    modules = facts.setdefault("cjs_modules", {})
    for entry in entries:
        read, surface = {k: v for k, v in entry.items() if k not in ("one_export", "other_names")}, _Surface("javascript")
        _cjs_surface(root, [read], facts["tree_set"], surface, set(), lambda files, names: [], [], modules)
        yield read, set(surface.names)


class _Defaults(_Surface):
    """In place of the names the JS/TS trace finds, the `default` of each entry point, in their order."""

    def __init__(self, in_scope: set[str]) -> None:
        super().__init__("javascript", in_scope)
        self.given: list[dict] = []

    def add(self, name: str, *traced: object, **more: object) -> None:
        if name == "default":
            self.given.append(_Surface(self.family).add(name, *traced, **more))


def _definitions(default: _Surface) -> list[dict]:
    return [default.names["default"], *default.others.get("default", [])]


def _listed_default(root: Path, args: argparse.Namespace, facts: dict, forms: dict, barrel_ids: set[str],
                    scan: Callable[[list[str]], dict[str, list[dict]]], nothing_found: bool) -> _Surface | None:
    """A surface that holds one name, the `default` an entry point names in its own export list, for a run whose
    surface has no `default`: the first whose two files, the one that lists it and the one that defines it, the brief
    covers, the second in tier A when one is given; `others` holds the other entry points' the brief covers. None when
    one is a whole module or when there is none (`facts["default_left_out"]` then says that an entry point lists one all
    the same), or when the run found nothing at all (`nothing_found`) and the CommonJS modules give names, which a run
    with --commonjs then reads. A file list can hold no export where the brief's files do, so
    there the brief's files say whether nothing was found."""
    listing = scan(sorted({e["file"] for e in facts["js_entries"]}))
    entries = [e for e in facts["js_entries"] if any(m["rule"] == LISTED_RULE for m in listing[e["file"]])]
    covered, counted = _brief_files(args, facts) if entries else (set(), set())
    if not covered:
        return None
    surface, read, warnings = _Defaults(set(facts["in_scope"])), [dict(e) for e in entries], []
    _js_surface(root, read, facts["tree_set"], {**forms, (LISTED_RULE, "javascript"): _LISTED_FORM},
                barrel_ids | {LISTED_RULE}, scan, surface, warnings)
    given = [info for info in surface.given if info["via"] != "namespace" and info["file"] is not None]
    # a whole module (`import * as all`, then `export { all as default }`) is no one name
    if any(info["via"] == "namespace" for info in surface.given):
        facts["default_left_out"] = bool(surface.given)
        return None
    held = [info for info in given if info["entry"] in covered and info["file"] in covered]
    counting = [info for info in held if info["file"] in counted]
    if not counting:
        facts["default_left_out"] = bool(surface.given)
        return None
    if nothing_found and any(names for _, names in _cjs_names(root, facts, _cjs_entries(root, facts))):
        modules = scan([f for f in sorted(covered) if _file_language(f) in JS_FAMILY]) if args.files_from else {}
        if not any(m["rule"] in barrel_ids and m["name"] for rows in modules.values() for m in rows):
            return None
    default = _Surface(surface.family, surface.in_scope)
    for info in [counting[0], *held]:
        default.add("default", *(info[key] for key in ("entry", "via", "file", "line", "from", "local")))
    for info in _definitions(default):
        info["listed_default"] = True
    for entry, own in zip(entries, read):
        if entry["file"] in {info["entry"] for info in held}:
            entry.update(own)
    its_file = f"{default.names['default']['file']}: "
    facts["warnings"] += [w for w in warnings if w.startswith(its_file) and w not in facts["warnings"]]
    return default


def _with_default(default: _Surface, diff: tuple, exports: list[dict], entries: list[dict], in_scope: set[str]) -> tuple:
    """entry_point_diff's result `diff` with the one name of `default` (_listed_default) added: the public name, the
    row it gives; an export it stands for stays internal under its own name. Where no JS/TS entry point gave a name, it
    is the only public one in place of every export found."""
    statuses, public, internal, gaps, outside, others = diff
    info, family = default.names["default"], default.family
    _, own, its_internal, gap, out, more = entry_point_diff(
        [e for e in exports if FAMILY_OF[e["language"]] == family], {family: default},
        [e for e in entries if FAMILY_OF[e["language"]] == family], in_scope)
    if statuses.get(family) == "barrel":
        internal = [e for e in internal if (e["source_file"], e["export_name"]) != (info["file"], "default")]
    else:
        public = {key: row for key, row in public.items() if key[0] != family}
        # the first of that name in any file, as entry_point_diff takes one where no entry point gives a name
        its_own = [e for e in exports if FAMILY_OF[e["language"]] == family and e["export_name"] == info["local"]][:1]
        internal = [e for e in internal if FAMILY_OF[e["language"]] != family] + its_internal + its_own
    return {**statuses, family: "barrel"}, {**public, **own}, internal, gaps + gap, outside + out, others + more


def _mark(row: dict) -> dict:
    return {"listed_default": True} if row.get("listed_default") else {}


def _commonjs_only(root: Path, facts: dict, names: set[str]) -> list[str]:
    """A warning for each main entry point that is a CommonJS module and may hold names `names`, the public ones, lack."""
    said = []
    for entry, held in _cjs_names(root, facts, [
            e for e in _cjs_entries(root, facts) if e["subpath"] == "." and e["in_scope"]
            and _file_language(e["file"]) == "javascript"]):
        more = sorted(held - names - {"default"})  # a default with no name has a warning of its own
        # a function or class that is the whole module is no list of names; names beside a `default` are
        if more and entry.get("one_export", "default") == "default":
            said.append(f"{entry['file']} may export names Skill Forge did not find in the ES modules and type "
                        f"declarations of the package, which the public names leave out: {', '.join(more[:5])}"
                        f"{f' and {len(more) - 5} more' if len(more) > 5 else ''}; read it by eye")
    return said


def run_full(args: argparse.Namespace) -> tuple[dict, int]:
    """Run the recipes over the source tree; (result, exit code)."""
    clock = _Clock(DEFAULT_TIMEOUT_SEC if args.timeout is None else args.timeout)
    root = Path(args.source_root)
    if not root.is_dir():
        raise RunnerError(f"source root not found: {args.source_root}")
    recipes_path = Path(args.recipes) if args.recipes else RECIPES_FILE
    recipes = load_recipe_file(recipes_path)
    facts = _scope_facts(args, root)
    scope_type, warnings, issues = facts["scope_type"], facts["warnings"], facts["issues"]
    tree_set, in_scope = facts["tree_set"], facts["in_scope"]
    in_scope_set = set(in_scope)
    surfaces, js_entries, maps = facts["surfaces"], facts["js_entries"], facts["maps"]
    py_entries, rust_entries, entries = facts["py_entries"], facts["rust_entries"], facts["entries"]
    unresolved_subpaths, arms = facts["unresolved_subpaths"], facts["arms"]
    recipe_set = args.recipe_set or ("component-library" if scope_type == "component-library" else "standard")
    head_cap = _head_cap(args.head_cap, args.tier, scope_type)
    errors: list[dict] = []
    readable = []
    for rel in in_scope:
        try:
            (root / rel).read_bytes().decode("utf-8")
        except OSError:
            issues.append({"file": rel, "issue": "unreadable"})
            continue
        except UnicodeDecodeError:
            issues.append({"file": rel, "issue": "not-utf8"})
            continue
        readable.append(rel)

    exe, version, shim = _ast_grep()
    result: dict = {
        "mode": "full",
        "status": "ok",
        "source_root": args.source_root,
        "recipes_file": recipes_path.as_posix(),
        "recipe_set": recipe_set,
        "ast_grep": {"path": exe, "version": version},
        "scope": _scope_record(args, facts),
        "files_in_scope": len(in_scope),
        "files_by_language": dict(sorted(Counter(_file_language(f) for f in in_scope).items())),
        "files_without_recipes": _by_extension(facts["without_recipes"]),
        "file_issues": issues,
        "head_cap": head_cap,
        "truncated": False,
        "recipes": [],
        "exports": [],
        "aggregates": {"exports": 0, "by_type": {}, "t1": 0, "t1_low": 0},
        "entry_points": {"status": None, "by_language": {}, "files": entries, "exports_maps": maps,
                         "unresolved": unresolved_subpaths},
        "entry_point_diff": None,
        "reexport_targets": [],
        "counts": None,
        "arms": arms,
        "errors": errors,
        "warnings": warnings,
        # Last: only a run without the recipes reads them, and a large tree lists thousands.
        "files_in_scope_list": in_scope,
        "files_without_recipes_list": facts["without_recipes"],
    }
    if exe is None:
        result["status"] = "no-ast-grep"
        result["file_issues"] = sorted(issues, key=lambda i: (i["file"], i["issue"]))
        if shim is None:
            warnings.append("ast-grep is not on PATH: no recipe ran; extract by source reading")
        else:
            warnings.append(f"ast-grep on PATH is the npm shim {shim}, with no native ast-grep.exe beside it: "
                            "a shim runs through cmd.exe, which would read the file paths a scan passes as "
                            "commands, so no recipe ran; extract by source reading, or install a native "
                            "ast-grep (pip install ast-grep-cli)")
        return result, 3

    forms = _forms(recipes)
    set_recipes = [r for r in recipes if recipe_set in r["metadata"]["sets"]]
    barrel_recipes = [r for r in recipes if "standard" in r["metadata"]["sets"]
                      and r["rule"]["kind"] in ("export_statement", "export_specifier")
                      and set(r["metadata"]["languages"]) & set(JS_FAMILY)]
    barrel_ids = {r["id"] for r in barrel_recipes}
    languages = {lang for f in readable for lang in _rule_languages(_file_language(f))}
    with tempfile.TemporaryDirectory(prefix="skf-extract-", ignore_cleanup_errors=True) as tmp:
        folder = Path(tmp)
        rules = _recipe_rules(set_recipes, languages) + [_syntax_error_rule(lang) for lang in sorted(languages)]
        matches = _scan(exe, root, folder, rules, readable, errors, clock)
        issues += _syntax_issues(matches)
        exports, stats = merge_exports(matches, recipes, recipe_set, head_cap)
        _type_list_items(exe, root, folder, matches, exports, errors, clock)

        scanned: dict[str, list[dict]] = {}

        def scan_barrels(files: list[str]) -> dict[str, list[dict]]:
            todo = [f for f in files if f not in scanned and _read_text(root, f) is not None]
            langs = {lang for f in todo for lang in _rule_languages(_file_language(f) or "")}
            barrel_rules = _recipe_rules(barrel_recipes, langs)
            barrel_rules += [r for lang in sorted(langs & set(RECIPE_LANGUAGES)) for r in _trace_rules(lang)]
            barrel_rules += [_listed_rule()] if "javascript" in langs else []
            for f in todo:
                scanned[f] = []
            for m in _scan(exe, root, folder, barrel_rules, todo, errors, clock):
                if m["rule"] == LISTED_RULE:
                    m["text"] = _SPECIFIER_COMMENT_RE.sub(lambda c: c["string"] or " ", m["text"])
                scanned.setdefault(m["file"], []).append(m)
            return {f: scanned.get(f, []) for f in files}

        if js_entries:
            _js_surface(root, js_entries, tree_set, forms, barrel_ids, scan_barrels, surfaces["javascript"], warnings)
        _py_surface(root, py_entries, tree_set, surfaces["python"], warnings)
        _rust_surface(root, rust_entries, tree_set, surfaces["rust"], warnings)

        # CommonJS fills a gap, it never changes a surface: it is read only when nothing else gave an export.
        commonjs: list[dict] = []
        if args.commonjs and not (exports or errors or any(s.names for s in surfaces.values())):
            commonjs = _cjs_entries(root, facts)

            def scan_commonjs(files: list[str], names: list[str]) -> list[dict]:
                langs = sorted({_file_language(f) for f in files})
                return _scan(exe, root, folder, [r for lang in langs for r in _cjs_rules(lang, names)], files,
                             errors, clock)

            exports = _cjs_surface(root, commonjs, tree_set, surfaces["javascript"], in_scope_set, scan_commonjs,
                                   warnings)
            entries = commonjs + [e for e in entries if e not in js_entries]

        # What the run found stays as it is; a `default` a .js file names in an export list joins it when it has none.
        js, default, listed = surfaces["javascript"], None, []
        if js_entries and not errors and "default" not in js.names and not (commonjs and js.names):
            default = _listed_default(root, args, facts, forms, barrel_ids, scan_barrels,
                                      not (exports or any(s.names for s in surfaces.values())))
        if default is not None:
            commonjs, entries = [], facts["entries"]
            for info in _definitions(default):
                listed += [m for m in scan_barrels([info["file"]])[info["file"]]
                           if m["rule"] == LISTED_RULE and m["line"] == info["line"] and m["file"] in in_scope_set][:1]
            records = [_export_record(m, _LISTED_FORM) for m in listed]
            _type_list_items(exe, root, folder, listed, records, errors, clock)
            listed = records
        if not commonjs and (js.names or default is not None):
            warnings += _commonjs_only(root, facts, js.names.keys() | ({"default"} if default is not None else set()))

    for record in exports:
        if record["from"] and not record["from_file"] and record["language"] in JS_FAMILY:
            record["from_file"] = resolve_js_module(record["from"], record["source_file"], tree_set)
    diff, counted_first = entry_point_diff(exports, surfaces, entries, in_scope_set), None
    if default is not None:
        counted_first = _public_keys(diff[1]) | _other_keys(diff[5])
        exports = sorted(exports + listed, key=lambda e: (e["source_file"], e["source_line"], e["export_name"]))
        diff = _with_default(default, diff, exports, entries, in_scope_set)
    statuses, public, internal, gaps, outside, others = diff
    if "barrel" in statuses.values():
        status = "barrel"
    else:
        status = "empty-barrel" if "empty-barrel" in statuses.values() else "no-entry-point"

    # A tier A list that counts no public name (each glob matches no file, or
    # only files an exclude drops, that scope.include leaves out or that
    # define no public name) narrows nothing, once the run counted a name
    # and read every file (no error).
    # Each other in-scope definition of a public name counts its name where any of its files is counted (#830).
    public_keys = _public_keys(public)
    counted = public_keys | _other_keys(others)
    counts = _denominator_counts(facts, counted, len(public_keys), len(internal), bool(errors), warnings, counted_first)

    by_type: Counter = Counter(e["export_type"] for e in exports)
    ordered = sorted(public.items(), key=lambda item: (item[0][1], item[0][0]))
    result.update({
        "truncated": any(s["truncated"] for s in stats),
        "recipes": stats,
        "exports": exports,
        "aggregates": {"exports": len(exports), "by_type": dict(sorted(by_type.items())),
                       "t1": sum(e["confidence"] == "T1" for e in exports),
                       "t1_low": sum(e["confidence"] == "T1-low" for e in exports)},
        "entry_points": {"status": status, "by_language": statuses, "files": entries, "exports_maps": maps,
                         "unresolved": unresolved_subpaths + [u for s in surfaces.values() for u in s.unresolved],
                         **({"commonjs": bool(commonjs)} if args.commonjs else {}),
                         **({"default_left_out": True} if facts.get("default_left_out") else {})},
        "entry_point_diff": {
            "public": [dict(info, language=family) for (family, _), info in ordered],
            "other_definitions": [dict(info, language=family) for family, info in
                                  sorted(others, key=lambda o: (o[1]["name"], o[1]["file"], o[0]))],
            "internal": [{"name": e["export_name"], "language": FAMILY_OF[e["language"]],
                          "source_file": e["source_file"], "source_line": e["source_line"]} for e in internal],
            "extraction_gaps": [{"name": info["name"], "language": family, "entry": info["entry"],
                                 "file": info["file"], "line": info["line"], **_mark(info)}
                                for family, info in sorted(gaps, key=lambda g: (g[1]["name"], g[0]))],
            # a namespace's member names its namespace (#969); a declared name's row keeps five keys
            "outside_scope": [{"name": info["name"], "language": family, "entry": info["entry"],
                               "file": info["file"], "line": info["line"],
                               **({"namespace": info["namespace"]} if isinstance(info.get("namespace"), str)
                                  and info["namespace"] else {}), **_mark(info)}
                              for family, info in sorted(outside, key=lambda g: (g[1]["name"], g[0]))],
        },
        "reexport_targets": [
            {"name": info["name"], "language": family, "local": info["local"], "from": info["from"],
             "entry": info["entry"], "file": info["file"], "line": info["line"], "via": info["via"]}
            for (family, _), info in ordered if info["via"] in ("re-export", "star", "namespace")],
        "counts": counts,
    })
    result["file_issues"] = sorted(issues, key=lambda i: (i["file"], i["issue"]))
    if errors:
        result["status"] = "incomplete"
        return result, 1
    return result, 0


def _full_exit_2(message: str) -> int:
    """Exit 2 of full mode (an input error, a failed -o write or a crash):
    `message` on one stderr line, each line break and the whitespace around
    it joined into one space (a YAML error spans several lines) and every
    other space kept, so a path is quoted as written. Callers quote the line
    as the reason they stop or fall back."""
    sys.stderr.write("error: " + re.sub(r"\s*[\r\n]\s*", " ", message.strip("\r\n")) + "\n")
    return 2


def tier_a_candidates(result: dict) -> list[str]:
    """--print tier-a-candidates: the files that define a name an entry
    point passes on (`reexport_targets`, each `entry_point_diff.public`
    row's `members`, `entry_point_diff.other_definitions`), less the entry
    points (`entry_points.files`) and the files of `outside_scope` names,
    each once, sorted. No diff (no ast-grep) gives none of its rows."""
    diff = result.get("entry_point_diff") or {}
    files = {row.get("file") for row in result.get("reexport_targets") or []}
    files |= {member.get("file") for row in diff.get("public") or [] for member in row.get("members") or []}
    files |= {row.get("file") for row in diff.get("other_definitions") or []}
    entries = {entry.get("file") for entry in (result.get("entry_points") or {}).get("files") or []}
    outside = {row.get("file") for row in diff.get("outside_scope") or []}
    return sorted(f for f in files - entries - outside if f)


def public_files(result: dict) -> list[str]:
    """--print public-files: the file of each `entry_point_diff.public` and
    `other_definitions` row and of each of its `members`, each once,
    sorted. No diff (no ast-grep) gives none."""
    diff = result.get("entry_point_diff") or {}
    files: set[str | None] = set()
    for row in [*(diff.get("public") or []), *(diff.get("other_definitions") or [])]:
        files.add(row.get("file"))
        files.update(member.get("file") for member in row.get("members") or [])
    return sorted(f for f in files if f)


PRINT_SETS = {"tier-a-candidates": tier_a_candidates, "public-files": public_files}


def _main_full(args: argparse.Namespace) -> int:
    if not args.source_root:
        return _full_exit_2("--mode full needs --source-root")
    if args.print is not None and not args.output:
        return _full_exit_2("--print prints its file set once the JSON is written to -o: pass -o")
    if args.head_cap is not None and args.head_cap < 0:
        return _full_exit_2("--head-cap must be 0 (no cap) or more")
    if args.timeout is not None and not args.timeout > 0:
        return _full_exit_2("--timeout must be more than 0 seconds")
    try:
        result, code = run_full(args)
    except RunnerError as exc:
        return _full_exit_2(str(exc))
    except Exception as exc:  # noqa: BLE001 - one stderr line and exit 2, never a traceback
        return _full_exit_2(f"the run failed: {type(exc).__name__}: {exc}")
    text = json.dumps(result, indent=2) + "\n"
    if args.output:
        try:
            Path(args.output).write_text(text, encoding="utf-8")
        except OSError as exc:
            return _full_exit_2(f"cannot write {args.output}: {exc}")
    else:
        sys.stdout.write(text)
    if args.print is not None:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(newline="\n")  # a shell reads the lines: no CR on Windows
        sys.stdout.write("".join(f"{file}\n" for file in PRINT_SETS[args.print](result)))
    return code


# --------------------------------------------------------------------------
# Denominator mode: the counts and the effective_denominator decision of
# names counted without the runner's diff
# --------------------------------------------------------------------------

NO_ARMS = {"monorepo": False, "monorepo_kind": None, "specific_modules": False, "multi_subpath_exports": False}


class DenominatorInputError(Exception):
    """Exit 2 of denominator mode."""


def _name_family(language: object, file: object) -> str:
    """The language family a name counts in: its file's, else its language's."""
    family = FAMILY_OF.get(_file_language(file)) if isinstance(file, str) and file else None
    if family is not None:
        return family
    value = str(language or "").strip().lower()
    selected = LANGUAGE_FAMILIES.get(value)
    return FAMILY_OF[selected[0]] if selected else value


def _payload_names(items: object, where: str) -> list[dict]:
    """The {name, file, language, members} items of a payload list, checked."""
    if items is None:
        return []
    if not isinstance(items, list):
        raise DenominatorInputError(f"{where} is not a list")
    names = []
    for i, item in enumerate(items):
        if not isinstance(item, dict) or not isinstance(item.get("name"), str) or not item["name"].strip():
            raise DenominatorInputError(f"{where}[{i}] is not an object with a name")
        if item.get("file") is not None and not isinstance(item["file"], str):
            raise DenominatorInputError(f"{where}[{i}].file is not a path")
        members = item.get("members")
        if members is not None:
            if not isinstance(members, list):
                raise DenominatorInputError(f"{where}[{i}].members is not a list")
            members = _payload_names(members, f"{where}[{i}].members")
        file = _norm(item["file"]) if item.get("file") else None
        names.append({"name": item["name"].strip(), "file": file, "language": item.get("language"),
                      "members": members})
    return names


def _read_json_file(path: str, flag: str) -> dict:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise DenominatorInputError(f"cannot read {flag} {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise DenominatorInputError(f"{flag} {path} is not a JSON object")
    return data


def run_denominator(args: argparse.Namespace, payload: dict) -> dict:
    """The counts of the public names `payload`, --quick and --extraction
    give, with the effective_denominator decision full mode makes."""
    public: dict[tuple[str, str], dict] = {}
    runner_public: dict[tuple[str, str], dict] = {}
    # The exports found, each key at its file: the payload's and the runner's.
    found: dict[tuple[str, str], str | None] = {}
    internal: set[tuple[str, str]] = set()
    # The runner's other in-scope definitions of its public names (#830), counted where the names are.
    others: list[tuple[str, dict]] = []
    incomplete = False
    runner_status = None
    if args.extraction:
        runner = _read_json_file(args.extraction, "--extraction")
        if runner.get("mode") != "full":
            raise DenominatorInputError(f"--extraction {args.extraction} is not --mode full output")
        runner_status = runner.get("status")
        incomplete = runner_status == "incomplete" or bool(runner.get("errors"))
        diff = runner.get("entry_point_diff") if isinstance(runner.get("entry_point_diff"), dict) else {}
        for info in diff.get("public") or []:
            if isinstance(info, dict) and isinstance(info.get("name"), str):
                key = (str(info.get("language") or ""), info["name"])
                public[key] = runner_public[key] = info
                found[key] = info.get("file")
        others = [(str(info.get("language") or ""), info) for info in diff.get("other_definitions") or []
                  if isinstance(info, dict)]
        for item in diff.get("internal") or []:
            if isinstance(item, dict) and isinstance(item.get("name"), str):
                internal.add((str(item.get("language") or ""), item["name"]))
                found[(str(item.get("language") or ""), item["name"])] = item.get("source_file")
    for path in args.quick or []:
        quick = _read_json_file(path, "--quick")
        if not isinstance(quick.get("exports"), list):
            raise DenominatorInputError(f"--quick {path} is not --mode quick output (no exports list)")
        for item in quick["exports"]:
            if isinstance(item, dict) and isinstance(item.get("name"), str) and item["name"]:
                file = item.get("defined_in") or item.get("source_file")
                file = _norm(file) if isinstance(file, str) and file else None
                public[(_name_family(quick.get("language"), file), item["name"])] = {
                    "name": item["name"], "file": file, "via": "declaration"}
    for item in _payload_names(payload.get("public"), "public"):
        family = _name_family(item["language"], item["file"])
        info = {"name": item["name"], "file": item["file"], "via": "declaration"}
        if item["members"] is not None:
            info.update(via="namespace", members=[{"name": m["name"], "file": m["file"]} for m in item["members"]])
        public[(family, item["name"])] = info
    for item in _payload_names(payload.get("exports"), "exports"):
        key = (_name_family(item["language"], item["file"]), item["name"])
        found.setdefault(key, item["file"])
        if not _private(key[0], item["name"]):
            internal.add(key)
    named = set(public) | {(family, m["name"]) for (family, _), info in public.items() if _has_members(info)
                           for m in info["members"]}
    public_keys = _public_keys(public)
    def still_held(key: tuple[str, str]) -> bool:
        """Whether the record kept for the runner's public name `key` still names the runner row's file, a
        namespace with members in neither (full mode keeps no other definition beside one)."""
        runner_row, kept = runner_public.get(key), public.get(key)
        if runner_row is None or kept is None or _has_members(runner_row) or _has_members(kept):
            return False
        files = [_norm(row["file"]) if isinstance(row.get("file"), str) and row["file"] else None
                 for row in (runner_row, kept)]
        return files[0] == files[1]

    # A runner row counts only while the record kept for its name names the runner's file: an orphan row, or
    # one of a name a payload or --quick record moved to another file, adds nothing.
    others = [(family, info) for family, info in others
              if isinstance(info.get("name"), str) and still_held((family, info["name"]))]
    other_keys = _other_keys(others)
    counted = public_keys | other_keys

    if args.source_root:
        root = Path(args.source_root)
        if not root.is_dir():
            raise RunnerError(f"source root not found: {args.source_root}")
        facts = _scope_facts(args, root)
    else:
        # No local tree (a remote source read by eye): the repository's listing, else the names' files.
        facts = _brief_scope(args)
        in_scope = without_recipes = None
        unmatched_include: list[str] = []
        unmatched_tier_a: list[str] = []
        if args.tree_file is not None:
            try:
                listed, cut = _read_listing(args.tree_file)
            except QuickInputError as exc:
                raise DenominatorInputError(str(exc)) from exc
            tree = sorted(set(listed))
            if cut:
                facts["warnings"].append("the listing was cut short: the file lists can miss files")
            in_scope, without_recipes, unmatched_include = _select_files(
                Path("."), tree, False, facts["includes"], facts["excludes"], facts["wanted"], facts["glob_match"],
                [], facts["warnings"])
            unmatched_tier_a = _unmatched_tier_a(facts["tier_a"], facts["includes"], tree, facts["glob_match"],
                                                 facts["warnings"])
        else:
            tree = sorted({file for _, _, file in counted if file})
        facts.update(tree=tree, in_scope=in_scope, without_recipes=without_recipes,
                     unmatched_include=unmatched_include, unmatched_tier_a=unmatched_tier_a, arms=dict(NO_ARMS),
                     workspace_sources=[], entries=[], maps=[])
    warnings = facts["warnings"]
    tree_set = set(facts["tree"])
    outside_tree = sorted((name, file) for _, name, file in counted if file and file not in tree_set)
    warnings += [f"public name {name} is defined in {file}, which is not in the tree: effective_denominator "
                 "and curated_subset leave it out" for name, file in outside_tree]
    counts = _denominator_counts(facts, counted, len(public_keys), len(internal - named), incomplete, warnings)
    if not args.source_root and counts["effective_denominator_decision"]["reason"] not in ("reference-app",
                                                                                         "incomplete-run"):
        counts["effective_denominator_decision"] = {"store": False, "reason": "no-source-tree"}
    without_recipes = facts["without_recipes"]

    def row(key: tuple[str, str], file: str | None) -> dict:
        return {"name": key[1], "language": key[0], "file": file}

    def by_name(keys):
        return sorted(keys, key=lambda k: (k[1], k[0]))

    # The names the payload and --quick gave (the runner diffed its own), a namespace as its members.
    given: dict[tuple[str, str], str | None] = {}
    for key, info in public.items():
        if info is runner_public.get(key):
            continue
        for member in info["members"] if _has_members(info) else [info]:
            given.setdefault((key[0], member["name"]), member["file"])
    return {
        "mode": "denominator",
        "source_root": args.source_root,
        "scope": _scope_record(args, facts),
        "files_in_scope": None if facts["in_scope"] is None else len(facts["in_scope"]),
        "files_without_recipes": None if without_recipes is None else _by_extension(without_recipes),
        "entry_points": {"files": facts["entries"], "exports_maps": facts["maps"]},
        "arms": facts["arms"],
        "runner_status": runner_status,
        "counts": counts,
        "entry_point_diff": {
            "public": [row((family, name), file)
                       for family, name, file in sorted(public_keys, key=lambda k: (k[1], k[0], k[2] or ""))],
            "other_definitions": [row((family, name), file)
                                  for family, name, file in sorted(other_keys, key=lambda k: (k[1], k[2], k[0]))],
            "internal": [row(key, found.get(key)) for key in by_name(internal - named)],
            "extraction_gaps": [row(key, given[key]) for key in by_name(given) if key not in found],
        },
        "warnings": warnings,
        "files_in_scope_list": facts["in_scope"],
        "files_without_recipes_list": without_recipes,
    }


def _main_denominator(args: argparse.Namespace) -> int:
    if args.source_root and args.tree_file is not None:
        return _full_exit_2("--tree-file stands for a remote source with no --source-root: pass one of them")
    # With `--tree-file -` stdin holds the listing, so there is no payload.
    reads_stdin = args.tree_file != "-" and sys.stdin is not None and not sys.stdin.isatty()
    raw = sys.stdin.read() if reads_stdin else ""
    try:
        payload = json.loads(raw) if raw.strip() else {}
    except ValueError as exc:
        return _full_exit_2(f"stdin is not JSON: {exc}")
    if not isinstance(payload, dict):
        return _full_exit_2("stdin must be a JSON object: {\"public\": [...], \"exports\": [...]}")
    try:
        result = run_denominator(args, payload)
    except (RunnerError, DenominatorInputError) as exc:
        return _full_exit_2(str(exc))
    except Exception as exc:  # noqa: BLE001 - one stderr line and exit 2, never a traceback
        return _full_exit_2(f"the run failed: {type(exc).__name__}: {exc}")
    text = json.dumps(result, indent=2) + "\n"
    if args.output:
        try:
            Path(args.output).parent.mkdir(parents=True, exist_ok=True)
            Path(args.output).write_text(text, encoding="utf-8")
        except OSError as exc:
            return _full_exit_2(f"cannot write {args.output}: {exc}")
    else:
        sys.stdout.write(text)
    return 0


# --------------------------------------------------------------------------
# Entries mode: the files quick mode reads, found in the listing
# --------------------------------------------------------------------------

# The quick languages entries mode finds entry files for, by family.
ENTRY_LANGUAGES = {"js": "javascript", "ts": "javascript", "javascript": "javascript",
                   "typescript": "javascript", "python": "python", "rust": "rust", "go": "go",
                   "java": "java", "kotlin": "kotlin"}
# The manifest of each family at the package folder, the first one listed read
# (Python: the first that names the package, read in this order).
ENTRY_MANIFESTS = {"javascript": ("package.json",), "python": ("pyproject.toml", "setup.py", "setup.cfg"),
                   "rust": ("Cargo.toml",), "go": ("go.mod",), "java": ("pom.xml",),
                   "kotlin": ("build.gradle.kts", "build.gradle")}
# A glob-picked family (Go, Java, Kotlin) reads at most this many files, as
# the fetch's `--limit 5` did; no family reads more than ENTRY_FILE_LIMIT.
ENTRY_GLOB_LIMIT = 5
ENTRY_FILE_LIMIT = 25
# Top folders of a Python tree that hold no package code (test* folders too).
PY_NON_CORE_TOPS = frozenset({"docs", "examples", "benchmarks"})


def _scope_folder(scope: str | None) -> str:
    """The package folder a --scope names, "" for the repository root."""
    folder = _norm(scope or "").strip("/")
    return "" if folder == "." else folder


def _import_name(name: object) -> str:
    """A distribution name the way Python imports it: lower case, each run
    of `-` and `.` read as `_` (`zope.interface` -> zope_interface)."""
    return re.sub(r"[-.]+", "_", name.strip().lower()) if isinstance(name, str) else ""


def _py_quick_entries(folder: str, tree: list[str], tree_set: set[str],
                      name: str | None) -> tuple[list[str], list[str]]:
    """(entry files, the paths tried when there is none) of the Python
    package in `folder`: the top __init__.py of each package full mode finds
    (_py_entries) among its .py files, less those under a top folder named
    test*, docs, examples or benchmarks, the one whose folder is the
    manifest's import name preferred (Pillow's src/PIL/ is kept, as no
    folder is named pillow); with no package at all, the single module
    `<name>.py` or `src/<name>.py` (six.py)."""
    prefix = f"{folder}/" if folder else ""
    files = []
    for path in tree:
        if not path.startswith(prefix) or not path.endswith(".py"):
            continue
        rest = path[len(prefix):]
        top = rest.split("/", 1)[0].lower() if "/" in rest else ""
        if top.startswith(("test", ".")) or top in PY_NON_CORE_TOPS:
            continue
        files.append(path)
    tops = [entry["file"] for entry in _py_entries(files, tree_set)]
    wanted = _import_name(name)
    if tops:
        named = [top for top in tops if posixpath.basename(posixpath.dirname(top)).lower() == wanted]
        return named or tops, []
    tried = [f"{prefix}{wanted}.py", f"{prefix}src/{wanted}.py"] if wanted else []
    return [path for path in tried if path in tree_set][:1], tried


def _py_manifest_name(manifest: str, content: str) -> str | None:
    """The distribution name a Python manifest gives: pyproject.toml's
    [project] or [tool.poetry] `name`, setup.py's `name=`, setup.cfg's
    [metadata] `name`."""
    if manifest.endswith("setup.py"):
        name = parse_setup_py(content).get("name")
    elif manifest.endswith("setup.cfg"):
        name = parse_setup_cfg(content).get("name")
    else:
        try:
            data = tomllib.loads(content)
        except tomllib.TOMLDecodeError:
            return None
        project = data.get("project") if isinstance(data.get("project"), dict) else {}
        tool = data.get("tool") if isinstance(data.get("tool"), dict) else {}
        poetry = tool.get("poetry") if isinstance(tool.get("poetry"), dict) else {}
        name = project.get("name") or poetry.get("name")
    return name.strip() if isinstance(name, str) and name.strip() else None


def _pom_group(content: str) -> str | None:
    """The groupId of a pom.xml (parse_pom_xml's), else the one its <parent> gives."""
    group = (parse_pom_xml(content).get("_extra") or {}).get("group_id")
    if group:
        return group
    try:
        project = ET.fromstring(content)
    except ET.ParseError:
        return None
    for child in project:
        if _strip_ns(child.tag) == "parent":
            for item in child:
                if _strip_ns(item.tag) == "groupId" and (item.text or "").strip():
                    return item.text.strip()
    return None


def _rust_lib_path(content: str | None) -> str:
    """The crate root a Cargo.toml names (`[lib] path`), else src/lib.rs."""
    try:
        path = (tomllib.loads(content or "").get("lib") or {}).get("path")
    except (tomllib.TOMLDecodeError, AttributeError):
        path = None
    return _norm(path) if isinstance(path, str) and path.strip() else "src/lib.rs"


def find_entries(language: str, tree: list[str], root: Path, scope: str | None = None) -> dict:
    """The entry files quick mode reads for the one package at `scope` (the
    repository root by default), found in the listing `tree` with full
    mode's rules, its manifest read from `root` (the folder it was fetched
    into). See "Entries mode" above."""
    lowered = (language or "").lower()
    if lowered not in LANGUAGE_DISPATCH:
        return {"_error": f"unknown language: {language!r}; expected one of {sorted(LANGUAGE_DISPATCH)}"}
    family = ENTRY_LANGUAGES.get(lowered)
    folder = _scope_folder(scope)
    prefix = f"{folder}/" if folder else ""
    label = folder or "."
    tree_set = set(tree)
    warnings: list[str] = []
    out = {"mode": "entries", "language": lowered, "scope": label, "manifest": None,
           "entry_files": [], "unresolved": [], "warnings": warnings}
    if family is None:
        warnings.append(f"no entry-point rule for {lowered}: read its source by eye")
        return out
    listed = [prefix + name for name in ENTRY_MANIFESTS[family] if prefix + name in tree_set]
    contents: dict[str, str] = {}
    for path in listed if family == "python" else listed[:1]:
        try:
            contents[path] = (root / path).read_bytes().decode("utf-8-sig", errors="replace")
        except OSError:
            warnings.append(f"{path} is in the listing but not under --source-root: fetch it first")
    manifest = listed[0] if listed else None
    py_name = None
    if family == "python":
        named = ((path, _py_manifest_name(path, text)) for path, text in contents.items())
        manifest, py_name = next(((path, name) for path, name in named if name), (manifest, None))
    out["manifest"] = manifest
    content = contents.get(manifest) if manifest else None
    files: list[str] = []
    tried: list[str] = []
    if family == "javascript":
        found, maps, out["unresolved"] = _js_package_entries(root, folder, tree_set, warnings)
        main = _node_main(root, folder, tree_set) if not found and not maps else None
        if main is not None and not _CjsModule(_read_text(root, main) or "", main, None).es:
            found, out["unresolved"] = [{"file": main}], []  # a `main` with no extension, as Node finds it
        files = [entry["file"] for entry in found]
        tried = [f"{prefix}index.*", f"{prefix}src/index.*"]
    elif family == "python":
        files, tried = _py_quick_entries(folder, tree, tree_set, py_name)
    elif family == "rust":
        crate = [path for path in tree if path.startswith(prefix) and path.endswith(".rs")]
        files = [entry["file"] for entry in _rust_entries(root, crate, tree, tree_set) if entry["package"] == label]
        tried = [posixpath.normpath(prefix + _rust_lib_path(content))]
    elif family == "go":
        files = sorted(path for path in tree if posixpath.dirname(path) == folder and path.endswith(".go")
                       and not path.endswith("_test.go"))[:ENTRY_GLOB_LIMIT]
        tried = [f"{prefix}*.go"]
    elif family == "java":
        group = _pom_group(content) if content else None
        base = f"{prefix}src/main/java/{group.replace('.', '/')}" if group else None
        if base:
            files = sorted(path for path in tree
                           if posixpath.dirname(path) == base and path.endswith(".java"))[:ENTRY_GLOB_LIMIT]
        tried = [f"{base}/*.java" if base else f"{prefix}src/main/java/<groupId>/*.java"]
    else:
        base = f"{prefix}src/main/kotlin/"
        files = sorted(path for path in tree if path.startswith(base) and path.endswith(".kt"))[:ENTRY_GLOB_LIMIT]
        tried = [f"{base}**/*.kt"]
    if len(files) > ENTRY_FILE_LIMIT:
        warnings.append(f"{len(files)} entry files: quick mode reads the first {ENTRY_FILE_LIMIT}")
        files = files[:ENTRY_FILE_LIMIT]
    if not files and not out["unresolved"]:
        out["unresolved"] = [{"package": label, "subpath": None, "targets": tried}]
    out["entry_files"] = files
    return out


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Extract a package's public-API surface: from manifest and entry-point content on stdin or "
            "in files (quick, a pure parser), or by running the ast-grep recipes over a source tree (full); "
            "or find the entry files quick mode reads in a repository listing (entries)."
        ),
    )
    parser.add_argument(
        "--mode",
        default="quick",
        choices=("quick", "full", "entries", "denominator"),
        help="quick (default): parse the stdin payload, or the --manifest-file and --entry-file files; "
             "full: run the recipes over --source-root; entries: list one package's entry files from "
             "--tree-file; denominator: count the public names a stdin payload, --quick and --extraction give, "
             "and decide whether to store effective_denominator, as full mode does.",
    )
    quick = parser.add_argument_group("quick mode, files read from disk")
    quick.add_argument("--manifest-file", metavar="PATH",
                       help="the package manifest (relative to --source-root when given); needs --language")
    quick.add_argument("--entry-file", action="append", metavar="PATH",
                       help="an entry-point file (relative to --source-root when given), repeatable; needs --language")
    quick.add_argument("--entries-file", metavar="FILE",
                       help="in place of --manifest-file and --entry-file: read the files a JSON object names, its "
                            "`manifest` (or null) and its `entry_files` list, as --mode entries prints it; with "
                            "--repo, one that is not under --source-root is left out with a warning; needs "
                            "--source-root")
    quick.add_argument("--all-sources", action="store_true",
                       help="read as entries every source file under --source-root that skf-detect-language.py "
                            "scope-patterns includes for the language (tests left out); java, kotlin or swift "
                            "only, whose public declarations are public wherever they sit; needs --source-root")
    quick.add_argument("--follow-file", action="append", metavar="PATH",
                       help="a module an unlisted[] record named (a --fetch-list path), read as an entry less "
                            "its JS/TS default export, which `export *` does not pass on; repeatable")
    quick.add_argument("--follow", action="store_true",
                       help=f"read each module an unlisted[] record names as one more --follow-file, round "
                            f"after round (at most {FOLLOW_ROUNDS}), until none is left; needs --tree-file and "
                            f"--source-root")
    quick.add_argument("--resolve-version", action="store_true",
                       help="look up a version the manifest does not state: a version file, a Cargo workspace "
                            "root, then a release tag (of --repo at --ref, else git describe in --source-root); "
                            "needs --source-root")
    quick.add_argument("--package-name", metavar="NAME",
                       help="with --resolve-version and --source-root, in place of --manifest-file: pick the "
                            "version file under --source-root (Python pyproject.toml, setup.py, setup.cfg; Rust "
                            "Cargo.toml; JS/TS the package.json named NAME, whole or without its @scope/, as given "
                            "or as a skill name, else with --brief the public one that holds the scope's files, else the "
                            "root one or one with a bin field that states a version, a private one last; one in a "
                            "folder named build, out, target, vendor or dist is not seen) and report it as "
                            "manifest_file, with the rule that chose it")
    quick.add_argument("--repo", metavar="OWNER/REPO",
                       help="with --follow: fetch each module from this GitHub repository into --source-root "
                            "first (skf-github-fetch.py); with --resolve-version: the repository whose tags "
                            "it reads, and whose files it fetches with --tree-file")
    quick.add_argument("--ref", metavar="REF",
                       help="with --repo: the branch, tag or commit to fetch and read the version at "
                            "(default: the default branch)")
    quick.add_argument("--envelope-on-error", action="store_true",
                       help="when the file inputs or --package-name fail (exit 1, or 2 for a file or --source-root "
                            "that cannot be read), print the --empty-envelope envelope with the error as its one "
                            "warning (with --package-name, also version_source, manifest_file and rule, null), so "
                            "a redirect to a file never leaves it empty; the exit code is kept")
    quick.add_argument("--empty-envelope", metavar="REASON",
                       help="read no file: print the envelope of a package with nothing read, every list empty "
                            "and REASON its one warning, and exit 0; takes one --language and no other flag")
    listing = parser.add_argument_group("entries mode, and the listing quick mode follows chains in")
    listing.add_argument("--tree-file", metavar="PATH",
                         help="the repository's file listing (skf-github-probe.py tree output, JSON, or one "
                              "path per line): entries mode finds the entry files in it, quick mode "
                              "resolves each unlisted[] statement's module_file against it, and denominator "
                              "mode, with no --source-root, takes it as the tree (- reads it from stdin)")
    listing.add_argument("--scope", metavar="FOLDER",
                         help="entries mode: the package folder to read (default: the repository root)")
    listing.add_argument("--fetch-list", metavar="FILE",
                         help="write one path per line for skf-github-fetch.py --patterns-file: the entry "
                              "files (entries mode), or each unlisted[] module_file still to read (quick mode)")
    full = parser.add_argument_group("full mode")
    full.add_argument("--source-root",
                      help="the source tree to extract from (quick mode: the folder the file paths are relative to)")
    full.add_argument("--units-file", metavar="FILE",
                      help="with --unit, in quick mode too: Analyze Source's units file "
                           "(skf-disqualify-candidates.py units); --source-root is the folder its paths are under")
    full.add_argument("--unit", metavar="NAME",
                      help="with --units-file: read the folder of the unit NAME, its `path` under --source-root")
    full.add_argument("--brief", help="a skill-brief.yaml: its scope and language (quick mode takes it with "
                                      "--package-name only: the packages that hold the scope's files)")
    full.add_argument("--include", action="append", metavar="GLOB",
                      help="an include glob, repeatable (replaces the brief's scope.include)")
    full.add_argument("--exclude", action="append", metavar="GLOB",
                      help="an exclude glob, repeatable (replaces the brief's scope.exclude)")
    full.add_argument("--tier-a-include", action="append", metavar="GLOB",
                      help="a tier-A glob for effective_denominator, repeatable (replaces scope.tier_a_include), "
                           "that counts a name only in a file scope.include matches too; one that matches no "
                           "file is listed in scope.unmatched_tier_a_include, one that matches only files "
                           "scope.include leaves out is named in warnings, and a list that counts no public name "
                           "gives way to scope.include (else every file)")
    full.add_argument("--scope-type", help="the scope type (replaces the brief's scope.type)")
    full.add_argument("--language", action="append",
                      help="a language family to extract, repeatable (replaces the brief's language); quick "
                           "mode: the files' language, once")
    full.add_argument("--files-from", metavar="FILE",
                      help="read only these files: one path per line, or a JSON list")
    full.add_argument("--default-brief", metavar="FILE",
                      help="with --files-from: the skill brief whose scope says whether the default export a .js file "
                           "names in an export list counts; it leaves out no file, and one that cannot be read stops "
                           "no run (default: it counts)")
    full.add_argument("--recipe-set", choices=RECIPE_SETS,
                      help="the recipe set to run (default: from the scope type)")
    full.add_argument("--recipes", metavar="FILE", help="the recipe file (default: the module's data file)")
    full.add_argument("--tier", choices=TIERS, help="the forge tier, for the default head cap")
    full.add_argument("--head-cap", type=int, metavar="N",
                      help="the most matches kept per recipe (0: no cap; default: by tier and scope type)")
    full.add_argument("--commonjs", action="store_true", default=None,
                      help="when nothing else gives an export, read the CommonJS modules of the JS/TS entry points")
    full.add_argument("--timeout", type=float, metavar="SECONDS",
                      help=f"stop the ast-grep runs after this many seconds and still write the JSON, "
                           f"status incomplete (default {DEFAULT_TIMEOUT_SEC})")
    full.add_argument("-o", "--output", metavar="FILE", help="write the JSON here instead of stdout")
    full.add_argument("--print", choices=tuple(PRINT_SETS),
                      help="needs -o: once the JSON is written (exit 0, 1 or 3), print one file set on stdout, one "
                           "path per line, sorted, each once (LF on every platform): tier-a-candidates, the files "
                           "that define a name an entry point passes on (reexport_targets, the members of each "
                           "entry_point_diff.public row and entry_point_diff.other_definitions), less the entry "
                           "points (entry_points.files) and the files of entry_point_diff.outside_scope; "
                           "public-files, the file of each entry_point_diff.public and other_definitions row and "
                           "of each of its members")
    denominator = parser.add_argument_group("denominator mode (with --source-root, --brief, the scope flags, "
                                            "--language and -o)")
    denominator.add_argument("--quick", action="append", metavar="FILE",
                             help="a --mode quick output whose exports are public names, each at its defined_in "
                                  "(else its source_file), repeatable")
    denominator.add_argument("--extraction", metavar="FILE",
                             help="a --mode full output whose entry_point_diff public and internal names count "
                                  "too; an incomplete one is never stored")
    return parser


FULL_MODE_FLAGS = ("source_root", "brief", "include", "exclude", "tier_a_include", "scope_type", "language",
                   "files_from", "default_brief", "recipe_set", "recipes", "tier", "head_cap", "commonjs", "timeout", "output",
                   "print")
# The full mode flags quick mode takes with its file inputs, and entries mode always.
QUICK_FILE_FLAGS = ("source_root", "language")
# The full mode flags denominator mode takes, and its own.
DENOMINATOR_FLAGS = ("source_root", "brief", "include", "exclude", "tier_a_include", "scope_type", "language",
                     "output")
DENOMINATOR_OWN_FLAGS = ("quick", "extraction")
# The flags of entries mode; quick mode takes --tree-file and --fetch-list with its file inputs.
LISTING_FLAGS = ("tree_file", "scope", "fetch_list")
# Quick mode's own flags with its file inputs: the chains it follows itself.
FOLLOW_FLAGS = ("follow", "repo", "ref", "resolve_version")
FOLLOW_ROUNDS = 5


class QuickInputError(Exception):
    """A --manifest-file or --entry-file quick mode cannot read (exit 2)."""


def _empty_envelope(language: str, reason: str, named: bool = False) -> dict:
    """The quick envelope of a package no file was read for: every key a
    result that read no file carries, every list empty and `reason` its one
    warning (--empty-envelope, and --envelope-on-error's failed call). With
    `named` (a --package-name call), also `version_source`, `manifest_file`
    and `rule`, null, as a --package-name run that finds no version file."""
    envelope = {"language": language.lower(), "package_name": None, "version": None, "description": None,
                "exports": [], "export_count": 0, "dependencies": [], "dependency_count": 0, "modules": [],
                "module_folders": [], "warnings": [reason], "unlisted": [], "reexport_files": []}
    if named:
        envelope.update(version_source=None, manifest_file=None, rule=None)
    return envelope


def _read_quick_file(root: Path | None, value: str, flag: str) -> dict:
    """{"path", "content"} of a --manifest-file or --entry-file: the path as
    given, written with `/`, and the file's text. Raises QuickInputError."""
    given = Path(value)
    path = given
    if root is not None:
        if given.is_absolute():
            raise QuickInputError(f"{flag} must be relative to --source-root: {value}")
        path = root / given
        if not path.resolve().is_relative_to(root.resolve()):
            raise QuickInputError(f"{flag} leads outside --source-root: {value}")
    try:
        data = path.read_bytes()
    except OSError as exc:
        # Name the file it looked for: a value that repeats the --source-root folder doubles it.
        where = "" if root is None else f" at {path.as_posix()} (relative to --source-root {root.as_posix()})"
        raise QuickInputError(f"cannot read {flag} {value}{where}: {exc.strerror or exc}") from exc
    return {"path": given.as_posix(), "content": data.decode("utf-8-sig", errors="replace")}


def _read_json_object(value: str, flag: str) -> dict:
    """The JSON object the file `value` of `flag` holds. Raises QuickInputError."""
    try:
        data = json.loads(Path(value).read_bytes().decode("utf-8-sig"))
    except OSError as exc:
        raise QuickInputError(f"cannot read {flag} {value}: {exc.strerror or exc}") from exc
    except ValueError as exc:  # UnicodeDecodeError and JSONDecodeError
        raise QuickInputError(f"{flag} {value} is not JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise QuickInputError(f"{flag} {value} is not a JSON object")
    return data


def _take_entries_file(args: argparse.Namespace) -> list[str]:
    """Set --manifest-file and --entry-file to the files --entries-file names.
    With --repo, one that is not under --source-root (its fetch failed) is
    left out: return a warning for each. Raises QuickInputError."""
    data = _read_json_object(args.entries_file, "--entries-file")
    manifest, entries = data.get("manifest"), data.get("entry_files")
    if not (manifest is None or (isinstance(manifest, str) and manifest)) or not isinstance(entries, list) \
            or not all(isinstance(entry, str) and entry for entry in entries):
        raise QuickInputError(f"--entries-file {args.entries_file} must hold `manifest` (a path or null) and "
                              f"`entry_files` (a list of paths), as --mode entries prints them")
    root = Path(args.source_root)
    if not root.is_dir():
        raise QuickInputError(f"--source-root is not a folder: {args.source_root}")

    def there(value: str) -> bool:
        # Without --repo each path goes on to _read_quick_file, and with it one that starts at a root (`/a`,
        # which Windows does not call absolute) and one that leads outside, which that function refuses.
        return args.repo is None or Path(value).anchor != "" or ".." in Path(value).parts \
            or (root / value).is_file()

    args.manifest_file = manifest if manifest is not None and there(manifest) else None
    args.entry_file = [entry for entry in entries if there(entry)]
    if args.manifest_file is None and not args.entry_file:
        raise QuickInputError(f"--entries-file {args.entries_file} names no file under --source-root "
                              f"{root.as_posix()}")
    left_out = [value for value in ([] if manifest is None else [manifest]) + entries if not there(value)]
    return [f"{value} is listed in --entries-file and is not under --source-root, so it was not read"
            for value in dict.fromkeys(left_out)]


def _unit_folder(args: argparse.Namespace) -> str:
    """The folder of --unit under --source-root, from --units-file. Raises QuickInputError."""
    units = _read_json_object(args.units_file, "--units-file").get("units")
    if not isinstance(units, list):
        raise QuickInputError(f"--units-file {args.units_file} holds no `units` list")
    paths = [unit.get("path") for unit in units if isinstance(unit, dict) and unit.get("name") == args.unit]
    if len(paths) != 1 or not isinstance(paths[0], str) or not paths[0]:
        raise QuickInputError(f"--units-file {args.units_file} lists {len(paths)} units named {args.unit!r} with "
                              f"their path, not one")
    root = Path(args.source_root)
    folder = root / paths[0]
    if not folder.resolve().is_relative_to(root.resolve()):
        raise QuickInputError(f"the path of the unit {args.unit!r} leads outside --source-root: {paths[0]}")
    return str(folder)


def _read_listing(value: str) -> tuple[list[str], bool]:
    """(paths, whether the listing was cut short) of a --tree-file, read by
    skf-detect-language.py's read_tree_file(). Raises QuickInputError."""
    try:
        return _sibling("skf-detect-language.py").read_tree_file(value)
    except (RunnerError, ValueError) as exc:  # ValueError: the sibling's TreeListingError
        raise QuickInputError(str(exc)) from exc


def _write_fetch_list(path: str, files: list[str]) -> None:
    """Write `files` one per line (LF on every platform) for --patterns-file. Raises QuickInputError."""
    try:
        Path(path).write_text("".join(f"{f}\n" for f in files), encoding="utf-8", newline="\n")
    except OSError as exc:
        raise QuickInputError(f"cannot write --fetch-list {path}: {exc.strerror or exc}") from exc


def _quick_files_payload(args: argparse.Namespace) -> dict:
    """The quick payload of --manifest-file and --entry-file, read from
    disk, with the --tree-file listing as its `tree`. Raises
    QuickInputError."""
    root = None
    if args.source_root is not None:
        root = Path(args.source_root)
        if not root.is_dir():
            raise QuickInputError(f"--source-root is not a folder: {args.source_root}")
    manifest = {"path": "", "content": ""}
    if args.manifest_file is not None:
        manifest = _read_quick_file(root, args.manifest_file, "--manifest-file")
    entries: list[dict] = []
    for value in args.entry_file or []:
        entry = _read_quick_file(root, value, "--entry-file")
        if all(e["path"] != entry["path"] for e in entries):
            entries.append(entry)
    found = None
    if getattr(args, "all_sources", False):
        # Every file of the listing scope-patterns includes for the language and no exclude glob matches.
        language = args.language[0].lower()
        try:
            patterns = _sibling("skf-detect-language.py").scope_patterns
            glob_match = _sibling("skf-resolve-authoritative-files.py").glob_match
        except RunnerError as exc:
            raise QuickInputError(str(exc)) from exc
        tree = list_tree(root)
        scope = patterns(tree, language)
        found = [path for path in tree if any(glob_match(path, g) for g in scope["include"])
                 and not any(glob_match(path, g) for g in scope["exclude"])]
        for value in found:
            entry = _read_quick_file(root, value, "--all-sources")
            if all(e["path"] != entry["path"] for e in entries):
                entries.append(entry)
    for value in getattr(args, "follow_file", None) or []:
        entry = _read_quick_file(root, value, "--follow-file")
        if all(e["path"] != entry["path"] for e in entries):
            entries.append({**entry, "followed": True})
    payload = {"language": args.language[0], "manifest": manifest, "entries": entries, "mode": "quick"}
    if found == []:
        # extract() starts its own warnings: main() puts these first.
        payload["warnings"] = [f"--all-sources found no {args.language[0].lower()} source file under --source-root "
                               f"(skf-detect-language.py scope-patterns' include, less its exclude)"]
    if getattr(args, "tree_file", None) is not None:
        payload["tree"] = _read_listing(args.tree_file)[0]
    return payload


def _follow_reader(args: argparse.Namespace):
    """--follow's reader: paths -> (those now under --source-root, {path:
    why not} for the rest), each fetched there first with --repo. Raises
    QuickInputError."""
    root = Path(args.source_root)
    if args.repo is None:
        def read_local(paths: list[str]) -> tuple[list[str], dict[str, str]]:
            got = [p for p in paths if (root / p).is_file() and (root / p).resolve().is_relative_to(root.resolve())]
            return got, {p: "it is not under --source-root" for p in paths if p not in got}
        return read_local
    try:
        fetch = _sibling("skf-github-fetch.py")
    except RunnerError as exc:
        raise QuickInputError(str(exc)) from exc
    try:
        # No pattern: the call checks --repo, --ref and the listing, and fetches nothing.
        checked = fetch.run(args.repo, args.ref, args.tree_file, str(root), [])
    except fetch.UsageError as exc:
        raise QuickInputError(str(exc)) from exc
    owner, repo = checked["repo"].split("/", 1)
    fetch._start_clock(fetch.DEFAULT_TIMEOUT_SEC)

    def read_remote(paths: list[str]) -> tuple[list[str], dict[str, str]]:
        out = fetch.fetch(owner, repo, checked["ref"], paths, root.absolute())
        return out["fetched"], {f["path"]: f["detail"] for f in out["failed"]}
    return read_remote


def _follow(args: argparse.Namespace, result: dict) -> dict:
    """--follow: read each module_file `unlisted[]` names as one more
    --follow-file and parse the files again, round after round, until no
    module is left untried or FOLLOW_ROUNDS have run. Raises
    QuickInputError."""
    read = _follow_reader(args)
    tried = set(args.follow_file or [])
    followed: list[str] = []
    missed: dict[str, str] = {}
    for _ in range(FOLLOW_ROUNDS):
        named = [path for path in dict.fromkeys(item["module_file"] for item in result["unlisted"])
                 if path and path not in tried]
        if not named:
            break
        tried.update(named)
        got, failed = read(named)
        missed.update(failed)
        if got:
            followed += got
            files = argparse.Namespace(**{**vars(args), "follow_file": [*(args.follow_file or []), *followed]})
            result = extract(_quick_files_payload(files))
    left = [path for path in dict.fromkeys(item["module_file"] for item in result["unlisted"])
            if path and path not in tried]
    result["warnings"] += [f"--follow could not read {path} ({why}), so the names it passes on are missing"
                           for path, why in missed.items()]
    if left:
        result["warnings"].append(f"--follow stopped after {FOLLOW_ROUNDS} rounds with modules left to read: "
                                  f"{', '.join(left)}")
    result["followed"] = followed
    return result


# --resolve-version: a version the manifest does not state
_PY_VERSION_RE = re.compile(r"""^__version__[ \t]*(?::[^=\n]*)?=[ \t]*(['"])([^'"\n]+)\1""", re.M)
_JS_PRERELEASE_RE = re.compile(r"-(?:alpha|beta|rc|next|canary)", re.I)
JS_FAMILY = ("js", "ts", "javascript", "typescript")


def _version_reader(args: argparse.Namespace, tree: list[str] | None) -> Callable[[str], str | None]:
    """path -> the text of that file under --source-root, else None. With
    --repo and --tree-file, a file the listing holds and the folder does not
    is fetched there first, as --follow fetches a module. Raises
    QuickInputError."""
    root = Path(args.source_root)
    listed = set(tree or [])
    fetch: list = []

    def read(path: str) -> str | None:
        target = root / path
        if not target.is_file() and args.repo is not None and args.tree_file is not None and path in listed:
            if not fetch:
                fetch.append(_follow_reader(args))
            fetch[0]([path])
        try:
            if target.is_file() and target.resolve().is_relative_to(root.resolve()):
                return target.read_bytes().decode("utf-8-sig", errors="replace")
        except OSError:
            pass
        return None
    return read


class UnusableVersion(Exception):
    """A version file states a version that holds a character SKF does not take in one (_unusable_version)."""


def _version_value(value: object, path: str) -> str | None:
    """A version the version file `path` writes: a literal that starts with a digit, not a placeholder. Raises
    UnusableVersion."""
    if not isinstance(value, str) or not re.match(r"\d", value.strip()):
        return None
    if _unusable_version(value):
        raise UnusableVersion(f"version {value!r} of {path} holds a character SKF does not take in a version, "
                              f"so it is not used")
    return None if _detect_placeholder_version(value) else value.strip()


def _python_version_file(manifest: str | None, entries: list[str],
                         read: Callable[[str], str | None]) -> tuple[str, str] | None:
    """(version, path): the `__version__` literal of an entry __init__.py,
    then of the _version.py beside it, then setup.py's `version=` literal
    beside the manifest."""
    inits = [e for e in entries if e.rsplit("/", 1)[-1] == "__init__.py"]
    folder = posixpath.dirname(manifest or "")
    candidates = [(path, "py") for path in inits]
    candidates += [(posixpath.join(posixpath.dirname(path), "_version.py"), "py") for path in inits]
    if posixpath.basename(manifest or "") != "setup.py":
        candidates.append((posixpath.join(folder, "setup.py"), "setup.py"))
    for path, kind in dict.fromkeys(candidates):
        text = read(path)
        if text is None:
            continue
        if kind == "py":
            m = _PY_VERSION_RE.search(text)
            version = _version_value(m.group(2), path) if m else None
        else:
            version = _version_value(parse_setup_py(text).get("version"), path)
        if version:
            return version, path
    return None


def _cargo_workspace_version(manifest: str | None, read: Callable[[str], str | None]) -> tuple[str, str] | None:
    """(version, path): the `[workspace.package] version` of the workspace
    root, the nearest Cargo.toml at or above the manifest's folder that
    holds a `[workspace]` table."""
    if not manifest:
        return None
    folder = posixpath.dirname(manifest)
    while True:
        path = posixpath.join(folder, "Cargo.toml")
        text = read(path)
        try:
            data = tomllib.loads(text) if text is not None else None
        except tomllib.TOMLDecodeError:
            data = None
        workspace = data.get("workspace") if isinstance(data, dict) else None
        if isinstance(workspace, dict):
            package = workspace.get("package")
            version = _version_value(package.get("version"), path) if isinstance(package, dict) else None
            return (version, path) if version else None
        if not folder:
            return None
        folder = posixpath.dirname(folder)


def _release_tag(args: argparse.Namespace, warnings: list[str]) -> tuple[str, str] | None:
    """(version, tag) of the tag a version is read from: with --repo, the
    `release` skf-github-probe.py's tag listing gives at --ref (the newest
    release tag at the default branch, the pinned tag itself at a tag);
    without, the tag `git describe --tags --abbrev=0` names in
    --source-root, when its name is a version. The version drops a
    leading v."""
    try:
        probe = _sibling("skf-github-probe.py")
    except RunnerError as exc:
        warnings.append(f"--resolve-version could not read tags: {exc}")
        return None
    if args.repo is not None:
        parsed = probe.parse_repo(args.repo)
        if parsed is None:
            warnings.append(f"--resolve-version read no tags: {args.repo} is not a github.com repository")
            return None
        probe._start_clock(probe.DEFAULT_TIMEOUT_SEC)
        out = probe.probe_tags(*parsed, [], 1, ref=args.ref)
        if out["status"] != "ok":
            warnings.append(f"the tags of {args.repo} could not be listed ({out['message']}), so no release "
                            f"tag gave a version")
            return None
        release = out["release"]
        return (release["version"], release["tag"]) if release else None
    try:
        res = _sibling("skf-source-tree.py")._git(Path(args.source_root), "describe", "--tags", "--abbrev=0")
    except RunnerError:
        return None
    if res is None or res[0] != 0:
        return None
    tag = res[1].decode("utf-8", errors="replace").strip()
    version = probe.tag_version(tag)
    return (version, tag) if version else None


PY_VERSION_FILES = ("pyproject.toml", "setup.py", "setup.cfg")


def _package_json(path: Path) -> dict:
    """The object a package.json holds, {} when it holds none."""
    try:
        data = json.loads(path.read_bytes().decode("utf-8-sig"))
    except (OSError, UnicodeDecodeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _brief_packages(root: Path, brief: str, facts: dict[str, dict]) -> tuple[dict[str, str | None], set[str]]:
    """The packages that hold the JavaScript and TypeScript files the brief's scope takes: those that decide the
    version, as {package.json: its version}, the shallowest first, and the nearest package.json above each file. Only a
    public package decides (one with a `name` that is not `private`): for each file the nearest one above it that states
    a version SKF can use; when none does, the nearest package.json above the nearest public one that does (a private
    root that holds the release); else that public one, with None. Raises RunnerError."""
    scope, match = _read_brief(Path(brief)), _sibling("skf-resolve-authoritative-files.py").glob_match
    include, exclude = ([g for g in map(_norm, scope[key]) if g] for key in ("include", "exclude"))
    stated = {rel: _literal_version(data.get("version"), []) for rel, data in facts.items()}
    decide, nearest = set(), set()
    for folder in {posixpath.dirname(file) for file in list_tree(root)
                   if _file_language(file) in LANGUAGE_FAMILIES["js"] and any(match(file, g) for g in include)
                   and not any(match(file, g) for g in exclude)}:
        above = [rel for rel in _package_files_above(folder) if rel in facts]
        nearest.update(above[:1])
        public = [rel for rel in above if facts[rel].get("name") and not facts[rel].get("private")]
        if public:
            above = public + above[above.index(public[0]):]
            decide.add(next((rel for rel in above if stated[rel]), public[0]))
    return {rel: version for rel, version in stated.items() if rel in decide}, nearest


def _package_files_above(folder: str) -> list[str]:
    """The package.json of `folder` and of each folder above it, the nearest first."""
    files = [posixpath.join(folder, "package.json")]
    while folder:
        folder = posixpath.dirname(folder)
        files.append(posixpath.join(folder, "package.json"))
    return files


def select_version_file(language: str, root: Path, package_name: str, brief: str | None,
                        warnings: list[str]) -> tuple[str | None, str | None]:
    """--package-name: (the version file under `root`, relative with `/`,
    and the rule that picked it: "name", "scope", "bin" or "root"), else
    (None, None). Python: pyproject.toml, setup.py, then setup.cfg at the
    root; Rust: the root Cargo.toml; JavaScript or TypeScript: among the
    package.json files find_manifests lists, the one whose `name` is
    `package_name` or gives it as a skill name, whole or without its
    `@scope/` (`@acme/foo` matches `acme-foo` and `foo`), one that holds the
    files of `brief` (_brief_packages) before another, else the one that
    holds them, when all that do state the same version or none does, else the
    first of these that states a version SKF can use: the root one when it is not
    private, one with a `bin` field that is not private, the root one, one
    with a `bin` field (a repository's private script package has a version
    of its own); with none, one with a `bin` field, not private when there
    is such a one, else the root one. The shallowest, then the first by path,
    wins a tie. Raises QuickInputError."""
    language = language.lower()
    if language == "python":
        return next(((name, "root") for name in PY_VERSION_FILES if (root / name).is_file()), (None, None))
    if language == "rust":
        return ("Cargo.toml", "root") if (root / "Cargo.toml").is_file() else (None, None)
    if language not in JS_FAMILY:
        return None, None
    try:
        found = _sibling("skf-scan-manifests.py").find_manifests(root)
        skill_name = _sibling("skf-skill-inventory.py")._manifest_skill_name
    except RunnerError as exc:
        raise QuickInputError(str(exc)) from exc
    packages = sorted((path.relative_to(root).as_posix() for path in found if path.name == "package.json"),
                      key=lambda rel: (rel.count("/"), rel))
    def names(name: str) -> set[str]:
        """The names a package's `name` answers to: as given and as a skill
        name, whole and, for `@scope/pkg`, without its scope."""
        forms = {name, skill_name(name)}
        if name.startswith("@") and "/" in name:
            bare = name.split("/", 1)[1]
            forms |= {bare, skill_name(bare)}
        return forms - {""}

    facts = {rel: _package_json(root / rel) for rel in packages}
    held: dict[str, str | None] = {}
    nearest: set[str] = set()
    if brief is not None:
        try:
            held, nearest = _brief_packages(root, brief, facts)
        except RunnerError as exc:
            warnings.append(f"{exc}; the version is picked without it")

    def told(rel: str, rule: str) -> tuple[str, str]:
        version = _literal_version(facts[rel].get("version"), [])
        if held and version and version not in held.values() and not (rule == "name" and rel in nearest):
            others = [f"{path}: {own or 'no version'}" for path, own in held.items()]
            more = f" and {len(others) - 3} more" if len(others) > 3 else ""
            warnings.append(f"version {version} is that of {rel}, not of a public package nearest the brief's "
                            f"JavaScript and TypeScript files ({', '.join(others[:3])}{more}). For another version, set "
                            "`version` and `target_version` to it in the brief, run Create Skill, and copy any [MANUAL] "
                            "sections over from the older version's folder")
        return rel, rule

    fits = [rel for rel, data in facts.items()
            if isinstance(data.get("name"), str) and package_name in names(data["name"].strip())]
    if fits:
        return told(next((rel for these in (held, nearest) for rel in fits if rel in these), fits[0]), "name")
    if len(set(held.values())) == 1:
        return next(iter(held)), "scope"
    at_root = [rel for rel in packages if rel == "package.json"]
    with_bin = [rel for rel, data in facts.items() if data.get("bin")]
    public = [rel for rel in with_bin if not facts[rel].get("private")]
    for rel in [*(r for r in at_root if not facts[r].get("private")), *public, *at_root, *with_bin]:
        if _literal_version(facts[rel].get("version"), []):
            return told(rel, "root" if rel in at_root else "bin")
    if with_bin:
        return (public or with_bin)[0], "bin"
    return ("package.json", "root") if at_root else (None, None)


def resolve_version(args: argparse.Namespace, result: dict, payload: dict) -> None:
    """--resolve-version: when the manifest states no version, look it up
    (Python: _python_version_file; Rust: _cargo_workspace_version; then any
    language: _release_tag), and for JavaScript or TypeScript read from
    --repo at the default branch, let the newest release replace a manifest
    pre-release (-alpha, -beta, -rc, -next, -canary). A version that is
    stated and cannot be used (_unusable_version) ends the lookup: the
    newest release tag can be far older than the source, so it does not
    stand in for one. Sets `version` and `version_source`: "manifest",
    "file:<path>", "tag:<tag>", or null with a warning when nothing gave
    one. `payload` is what `result` was read from. Raises QuickInputError."""
    warnings = result["warnings"]

    def stop() -> None:
        warnings.append("a version is stated and cannot be used, so none is looked up in its place; version is null")
        result["version"] = result["version_source"] = None

    stated = _parse_manifest(result["language"], payload.get("manifest") or {}, []).get("version")
    if _unusable_version(stated):
        return stop()
    version = result["version"]
    source = "manifest" if version is not None else None
    manifest = Path(args.manifest_file).as_posix() if args.manifest_file is not None else None
    if version is None:
        read = _version_reader(args, payload.get("tree"))
        found = None
        try:
            if result["language"] == "python":
                found = _python_version_file(manifest, [Path(e).as_posix() for e in args.entry_file or []], read)
            elif result["language"] == "rust":
                found = _cargo_workspace_version(manifest, read)
        except UnusableVersion as exc:
            warnings.append(str(exc))
            return stop()
        if found:
            version, source = found[0], f"file:{found[1]}"
    prerelease = (version is not None and source == "manifest" and result["language"] in JS_FAMILY
                  and args.repo is not None and (args.ref or "").strip().lower() in ("", "null", "none", "head")
                  and _JS_PRERELEASE_RE.search(version) is not None)
    if version is None or prerelease:
        tag = _release_tag(args, warnings)
        if tag and prerelease:
            warnings.append(f"manifest version {version!r} is a pre-release on the default branch; version is "
                            f"the newest release, {tag[0]} (tag {tag[1]})")
        if tag:
            version, source = tag[0], f"tag:{tag[1]}"
    if version is None:
        warnings.append("no version found in the manifest, a version file or a release tag; version is null")
    result["version"] = version
    result["version_source"] = source


_JS_LIST_SOURCE_RE = re.compile(r"\s*from\s*(['\"])")
_JS_IMPORT_RE = re.compile(r"^import\s+(?:type\s+)?([A-Za-z_$*{][^;'\"]*?)\s*from\s*(['\"])", re.M)
_JS_BRACES_RE = re.compile(r"\{([^}]*)\}")
DEFINED_IN_FAMILIES = {"python": "python", "js": "js", "ts": "js", "javascript": "js", "typescript": "js"}


def _quick_js_facts(content: str) -> dict:
    """What one JS/TS module exports, read from its text as quick mode reads
    an entry file, in _js_facts's shape: {"names": {exposed name: {"how",
    "local", "source"}}, "stars": [source], "default": the local name of
    its default export, or None}. A declaration beats a list item, and an
    exported binding an import brings in is that import's re-export (or
    namespace, for `import * as`)."""
    code = _blank(content, "js")
    imports: dict[str, tuple[str, str]] = {}
    for m in _JS_IMPORT_RE.finditer(code):
        source = _js_string(content, code, m.end(2) - 1)
        braces = _JS_BRACES_RE.search(m.group(1))
        for piece in braces.group(1).split(",") if braces else []:
            words = piece.split()
            if words and _JS_NAME_RE.fullmatch(words[-1]):
                imports.setdefault(words[-1], (_specifier_local(piece), source))
        for part in _JS_BRACES_RE.sub("", m.group(1)).split(","):
            words = part.split()
            if len(words) == 3 and words[:2] == ["*", "as"]:
                imports.setdefault(words[2], ("*", source))
            elif len(words) == 1 and _JS_NAME_RE.fullmatch(words[0]):
                imports.setdefault(words[0], ("default", source))
    names: dict[str, dict] = {}

    def put(name: str, how: str, local: str | None, source: str | None) -> None:
        names.setdefault(name, {"how": how, "local": local, "source": source})

    def bound(name: str, local: str) -> None:
        imported, source = imports.get(local, (None, None))
        if imported == "*":
            put(name, "namespace", None, source)
        elif imported is not None:
            put(name, "re-export", imported, source)
        else:
            put(name, "declaration", local, None)

    for export in scan_exports_js(content, "", None, None, defaults=False):
        if export["type"] not in ("re-export", "namespace"):
            put(export["name"], "declaration", export["name"], None)
    default = None
    for m in _JS_DECL_RE.finditer(code):
        if m.group(1) and "default" in m.group(1).split():
            default = default or m.group(3)
            put("default", "declaration", m.group(3), None)
        elif m.group(1) and _js_type(m.group(2)) == "namespace":
            put(m.group(3), "declaration", m.group(3), None)  # `export namespace X`, `export module X`
    stars: list[str] = []
    for m in _JS_STAR_RE.finditer(code):
        source = _js_string(content, code, m.end(2) - 1)
        if m.group(1):
            put(m.group(1), "namespace", None, source)
        else:
            stars.append(source)
    for m in _JS_LIST_RE.finditer(code):
        after = _JS_LIST_SOURCE_RE.match(code, m.end())
        source = _js_string(content, code, after.end(1) - 1) if after else None
        for piece in m.group(1).split(","):
            words = piece.split()
            if not words or not _JS_NAME_RE.fullmatch(words[-1]):
                continue
            if source is not None:
                put(words[-1], "re-export", _specifier_local(piece), source)
            else:
                bound(words[-1], _specifier_local(piece))
    for m in _JS_DEFAULT_RE.finditer(code):
        if m.group(1) not in _JS_NOT_NAMES:
            default = default or m.group(1)
            bound("default", m.group(1))
    return {"names": names, "stars": stars, "default": default}


def _js_defined_in(root: Path, tree: set[str]) -> Callable[[str, str], str | None]:
    """(module, name it exports) -> the file that defines that name, as
    _js_surface's resolve traces it: through each re-export, imported
    binding and `export *` (a cycle ends the trace at the module it
    reached), a namespace export giving its module's file; None for a
    re-export or a namespace whose module no file under `root` holds."""
    cache: dict[str, dict] = {}

    def facts(file: str) -> dict:
        if file not in cache:
            cache[file] = _quick_js_facts(_read_text(root, file) or "")
        return cache[file]

    def owner(file: str, name: str) -> str | None:
        """The first module the `export *` chain of `file` passes `name` on from."""
        stack, visited = [file], set()
        while stack:
            module = stack.pop()
            if module in visited:
                continue
            visited.add(module)
            if module != file and name in facts(module)["names"]:
                return module
            stack += reversed([t for t in (resolve_js_module(s, module, tree) for s in facts(module)["stars"]) if t])
        return None

    def resolve(file: str, name: str) -> str | None:
        if name not in facts(file)["names"] and name == facts(file)["default"]:
            name = "default"  # quick mode names a default export by what it declares
        visited: set[tuple[str, str]] = set()
        while (file, name) not in visited:
            visited.add((file, name))
            fact = facts(file)["names"].get(name)
            if fact is None:
                found = owner(file, name) if name != "default" else None
                if found is None:
                    return file
                file = found
                continue
            if fact["how"] == "declaration":
                return file
            target = resolve_js_module(fact["source"], file, tree)
            if fact["how"] == "namespace" or target is None:
                return target
            file, name = target, fact["local"]
        return file

    return resolve


def _py_defined_in(root: Path, tree: set[str]) -> Callable[[str, str], str | None]:
    """(module, name it exports) -> the file full mode's _py_surface traces
    that name to from that module (None when it gives none: a name another
    package passes on, or one the trace does not list)."""
    traced: dict[str, dict[str, str | None]] = {}

    def resolve(file: str, name: str) -> str | None:
        if file not in traced:
            surface = _Surface("python")
            _py_surface(root, [{"file": file}], tree, surface, [])
            traced[file] = {n: info["file"] for n, info in surface.names.items()}
        return traced[file].get(name)

    return resolve


def _defined_in(root: Path, result: dict) -> None:
    """Give each export of a Python, JavaScript or TypeScript quick result
    its `defined_in` (see "Quick mode" above): the file the export is
    declared in for a name its file binds itself, else the file the trace
    reaches. The tree under `root` is listed only when a name is traced."""
    family = DEFINED_IN_FAMILIES.get(result.get("language") or "")
    if family is None:
        return
    resolve: Callable[[str, str], str | None] | None = None
    for export in result["exports"]:
        if export["type"] not in ("re-export", "namespace", "module"):
            export["defined_in"] = export["source_file"]
            continue
        if resolve is None:
            tree = set(list_tree(root))
            resolve = (_py_defined_in if family == "python" else _js_defined_in)(root, tree)
        export["defined_in"] = resolve(export["source_file"], export["name"])


def _reexport_files(root: Path, result: dict, listing: list[str], entries: list[str]) -> None:
    """Set `reexport_files` of a Python, JavaScript or TypeScript quick
    result (see "Quick mode" above): each export's `defined_in`, else, for a
    name passed on whose `defined_in` is null, the file the same trace gives
    over the files under `root` and the --tree-file `listing` (a module that
    was never fetched ends its trace at its own file), each `followed`
    module and each `unlisted` module_file (a module --follow did not read,
    so its own file), less the `entries` files, each once, sorted."""
    family = DEFINED_IN_FAMILIES.get(result.get("language") or "")
    if family is None:
        return
    files = set(result.get("followed") or []) | {item.get("module_file") for item in result.get("unlisted") or []}
    resolve: Callable[[str, str], str | None] | None = None
    for export in result["exports"]:
        file = export.get("defined_in")
        if file is None and export["type"] in ("re-export", "namespace", "module"):
            if resolve is None:
                tree = set(list_tree(root)) | set(listing)
                resolve = (_py_defined_in if family == "python" else _js_defined_in)(root, tree)
            file = resolve(export["source_file"], export["name"])
        files.add(file)
    result["reexport_files"] = sorted(f for f in files - set(entries) if f)


def _main_entries(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    """`--mode entries`: the entry files of one package, as JSON on stdout."""
    if args.manifest_file is not None or args.entry_file or args.follow_file:
        parser.error("--manifest-file, --entry-file, --follow-file: quick mode only (--mode quick)")
    given = [f"--{flag.replace('_', '-')}" for flag in FULL_MODE_FLAGS
             if getattr(args, flag) is not None and flag not in QUICK_FILE_FLAGS]
    if given:
        parser.error(f"{', '.join(given)}: full mode only (--mode full)")
    if not args.language or len(args.language) != 1:
        parser.error("--mode entries takes one --language")
    if args.tree_file is None or args.source_root is None:
        parser.error("--mode entries needs --tree-file and --source-root")
    root = Path(args.source_root)
    try:
        if root.exists() and not root.is_dir():
            raise QuickInputError(f"--source-root is not a folder: {args.source_root}")
        tree, truncated = _read_listing(args.tree_file)
        result = find_entries(args.language[0], tree, root, args.scope)
        if "_error" in result:
            print(json.dumps(result, indent=2))
            return 1
        if truncated:
            result["warnings"].append("the listing was cut short (a very large tree): an entry file may be "
                                      "missing from it")
        if args.fetch_list is not None:
            _write_fetch_list(args.fetch_list, result["entry_files"])
    except QuickInputError as exc:
        sys.stderr.write(f"error: {exc}\n")
        return 2
    print(json.dumps(result, indent=2))
    return 0


def main(argv: list[str]) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.empty_envelope is not None:
        other = [f"--{dest.replace('_', '-')}" for dest, value in vars(args).items()
                 if dest not in ("mode", "language", "empty_envelope") and value != parser.get_default(dest)]
        if args.mode != "quick" or other:
            given = other if args.mode == "quick" else [f"--mode {args.mode}", *other]
            parser.error(f"--empty-envelope takes quick mode, one --language and no other flag, not "
                         f"{', '.join(given)}")
        if not args.language or len(args.language) != 1:
            parser.error("--empty-envelope takes one --language")
        print(json.dumps(_empty_envelope(args.language[0], args.empty_envelope), indent=2))
        return 0
    if args.units_file is not None or args.unit is not None:
        if args.mode not in ("quick", "full"):
            parser.error("--units-file, --unit: quick or full mode only")
        if args.units_file is None or args.unit is None or args.source_root is None:
            parser.error("--units-file and --unit go together, with --source-root the folder the units were found in")
        try:
            args.source_root = _unit_folder(args)
        except QuickInputError as exc:
            sys.stderr.write(f"error: {exc}\n")
            return 2
    if args.entries_file is not None:
        if args.mode != "quick":
            parser.error("--entries-file: quick mode only (--mode quick)")
        if args.manifest_file is not None or args.entry_file or args.package_name is not None:
            parser.error("--entries-file names the manifest and the entry files: pass no --manifest-file, "
                         "--entry-file or --package-name with it")
        if args.source_root is None:
            parser.error("--entries-file names files under --source-root: pass it")
    files = args.manifest_file is not None or bool(args.entry_file) or bool(args.follow_file) or args.all_sources \
        or args.entries_file is not None
    if args.all_sources:
        if args.mode != "quick":
            parser.error("--all-sources: quick mode only (--mode quick)")
        if not args.language or len(args.language) != 1 or args.language[0].lower() not in ALL_SOURCES_LANGUAGES:
            parser.error("--all-sources takes one --language of java, kotlin or swift: their public declarations "
                         "are public wherever they sit")
        if args.source_root is None:
            parser.error("--all-sources lists the files under --source-root: pass it")
    named = args.package_name is not None
    if named and args.mode != "quick":
        parser.error("--package-name: quick mode only (--mode quick), with --resolve-version and --source-root")
    listing = [f"--{flag.replace('_', '-')}" for flag in LISTING_FLAGS if getattr(args, flag) is not None]
    following = [f"--{flag.replace('_', '-')}" for flag in FOLLOW_FLAGS if getattr(args, flag) not in (None, False)]
    if args.envelope_on_error:
        following.append("--envelope-on-error")
    if following and (args.mode != "quick" or not (files or named)):
        parser.error(f"{', '.join(following)}: quick mode only, with --manifest-file, --entry-file or --package-name")
    own = [f"--{flag}" for flag in DENOMINATOR_OWN_FLAGS if getattr(args, flag) is not None]
    if own and args.mode != "denominator":
        parser.error(f"{', '.join(own)}: denominator mode only (--mode denominator)")
    if args.mode == "denominator":
        other = [f"--{flag.replace('_', '-')}" for flag in FULL_MODE_FLAGS
                 if getattr(args, flag) is not None and flag not in DENOMINATOR_FLAGS]
        listing = [flag for flag in listing if flag != "--tree-file"]
        if files or listing or other:
            parser.error(f"{', '.join(other + listing) or '--manifest-file, --entry-file, --follow-file'}: "
                         "not denominator mode's")
        return _main_denominator(args)
    if args.mode == "full":
        if files:
            parser.error("--manifest-file, --entry-file, --follow-file: quick mode only (--mode quick)")
        if listing:
            parser.error(f"{', '.join(listing)}: entries or quick mode only")
        return _main_full(args)
    if args.mode == "entries":
        return _main_entries(args, parser)
    if args.scope is not None:
        parser.error("--scope: entries mode only (--mode entries)")
    if listing and not (files or named):
        parser.error(f"{', '.join(listing)}: quick mode takes them only with --manifest-file or --entry-file")
    given = [f"--{flag.replace('_', '-')}" for flag in FULL_MODE_FLAGS
             if getattr(args, flag) is not None and not ((files or named) and flag in QUICK_FILE_FLAGS)
             and not (named and flag == "brief")]
    if given:
        hint = ""
        if any(flag in given for flag in ("--source-root", "--language")):
            hint = " (quick mode takes --source-root and --language only with --manifest-file or --entry-file)"
        parser.error(f"{', '.join(given)}: full mode only (--mode full){hint}")

    if files or named:
        if not args.language or len(args.language) != 1:
            parser.error("--manifest-file, --entry-file and --package-name take one --language")
        if named and (args.manifest_file is not None or not args.resolve_version or args.source_root is None
                      or not args.package_name.strip()):
            parser.error("--package-name picks the version file --resolve-version reads under --source-root: "
                         "pass a name with --resolve-version and --source-root, and no --manifest-file")
        if (args.repo is not None or args.ref is not None) and not (args.follow or args.resolve_version):
            parser.error("--repo and --ref fetch the modules --follow reads and name the tags --resolve-version "
                         "reads, so pass --follow or --resolve-version")
        if args.ref is not None and args.repo is None:
            parser.error("--ref is the ref of --repo, so pass --repo")
        if args.follow and (args.tree_file is None or args.source_root is None):
            parser.error("--follow finds each module in --tree-file and reads it under --source-root: pass both")
        if args.resolve_version and args.source_root is None:
            parser.error("--resolve-version reads the version files under --source-root: pass it")
        try:
            picked: tuple[str | None, str | None] = (None, None)
            left_out = _take_entries_file(args) if args.entries_file is not None else []
            if named:
                if not Path(args.source_root).is_dir():
                    raise QuickInputError(f"--source-root is not a folder: {args.source_root}")
                picked = select_version_file(args.language[0], Path(args.source_root), args.package_name, args.brief,
                                             left_out)
                args.manifest_file = picked[0]
            payload = _quick_files_payload(args)
            result = extract(payload)
            if "_error" not in result:
                result["warnings"][:0] = payload.get("warnings", [])
            if args.follow and "_error" not in result:
                result = _follow(args, result)
            if left_out and "_error" not in result:
                result["warnings"][:0] = left_out
            if named and picked[0] is None and "_error" not in result:
                result["version"], result["version_source"] = None, None
                result["warnings"].append(
                    f"--package-name found no version file for {args.language[0]} under --source-root (Python: "
                    f"pyproject.toml, setup.py or setup.cfg; Rust: Cargo.toml; JavaScript or TypeScript: a "
                    f"package.json); version is null")
            elif args.resolve_version and "_error" not in result:
                resolve_version(args, result, payload)
            if named and "_error" not in result:
                result["manifest_file"], result["rule"] = picked
            if args.source_root is not None and "_error" not in result:
                _defined_in(Path(args.source_root), result)
                _reexport_files(Path(args.source_root), result, payload.get("tree") or [],
                                [Path(value).as_posix() for value in args.entry_file or []])
            if args.fetch_list is not None and "_error" not in result:
                follow = [item["module_file"] for item in result["unlisted"] if item["module_file"]]
                _write_fetch_list(args.fetch_list, list(dict.fromkeys(follow)))
        except QuickInputError as exc:
            sys.stderr.write(f"error: {exc}\n")
            if args.envelope_on_error:
                print(json.dumps(_empty_envelope(args.language[0], str(exc), named), indent=2))
            return 2
        if "_error" in result and args.envelope_on_error:
            result = _empty_envelope(args.language[0], result["_error"], named)
            print(json.dumps(result, indent=2))
            return 1
        print(json.dumps(result, indent=2))
        return 1 if "_error" in result else 0

    raw = sys.stdin.read()
    if not raw.strip():
        sys.stderr.write("error: no input on stdin (expected JSON payload)\n")
        return 2
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as e:
        sys.stderr.write(f"error: stdin JSON parse error: {e}\n")
        return 2
    if not isinstance(payload, dict):
        sys.stderr.write("error: stdin payload must be a JSON object\n")
        return 2

    payload.setdefault("mode", args.mode)
    result = extract(payload)
    print(json.dumps(result, indent=2))
    return 1 if "_error" in result else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
