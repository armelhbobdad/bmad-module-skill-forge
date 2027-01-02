# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml"]
# ///
"""SKF Build Change Manifest: aggregate category A/B/C/D detection results.

`skf-update-skill/references/detect-changes.md §3` assembles the final
change manifest from four category result streams the LLM (or its
subprocess workers) produces upstream:

  - Category A: file-level changes (modified/added/deleted)
  - Category B: export-level changes (for MODIFIED files)
  - Category C: rename detection (cross-files and cross-exports)
  - Category D: script/asset file changes

The aggregation itself is purely deterministic: count rollups, grouping
exports under their owning file, deduplicating across categories, and
emitting the canonical manifest shape that downstream stages consume.
The §3 prose previously asked the LLM to count entries across four
streams every run; the helper makes it one bash call with stable
shape.

The same script also implements §2.2's Major-Version Scope
Reconciliation trigger (the deletion-ratio formula): same input
schema, plus the provenance map for the denominator.

Subcommands:

  build [--input <file>] [--category-a <file>] [--category-b-diff <file>]
        [--category-c <file>] [--ccc-pairs <file>]
        [--file-compare <file> --provenance-map <file>] [--new-files <file>]
      Reads category JSON from stdin or `--input <file>`, emits the
      unified manifest envelope (see "Manifest" below).

  build --doc-hashes <file>
      A docs-only skill's manifest, from skf-detect-docs.py
      compare-hashes' output and nothing else (see "Docs-only" below).

  deletion-ratio --provenance-map <file> [--input <file>]
                 [--category-a <file>] [--category-b-diff <file>]
                 [--category-c <file>] [--ccc-pairs <file>]
      Same category JSON input. Reads provenance entries[] from
      <file>, computes the §2.2 trigger envelope. Auto-skips when
      degraded_mode or update_mode==gap-driven is set in the input.

  rename-candidates --category-a <file> --provenance-map <file>
                    --tier Quick|Forge|Forge+|Deep [--category-b-diff <file>]
                    [--extraction <file>] [--export-details <file>]
                    [--source-root <dir> [--sizes-commit <commit> |
                     --metadata <metadata.json>]] [-o <file>]
      Category C by fixed rules (see "Rename candidates" below): pairs
      Category A's deleted files with its added ones, and the diff's
      removed exports with its added ones and the added files' exports.
      Prints {"category_c": {...}, "evidence": {...}, "unpaired": {...}}.

  apply --update-type incremental|gap-driven|full --skill-name <name>
        --generation-date <iso> --confidence-tier <tier>
        --manual-sections-preserved <n> -o <file> [inputs...]
        [--not-public-out <file>] [--metadata-in <file> --lists-out <file>]
      The provenance map an update writes (see "Apply" below): the old
      map with this run's changes, written to -o through a temporary file
      and a rename, the summary's not_public list to --not-public-out and
      metadata.json's exports[], scripts[] and assets[] to --lists-out
      when given. Prints a summary with the warnings for a person.

  metadata --metadata <metadata.json> --lists <file> --stats <file>
           --skill-md <SKILL.md> [--version <version>] --generation-date <iso>
           [--source-commit <sha>] [--source-ref <ref>] [--source-root <path>]
           [--project-root <dir>]
           [--skf-root <dir>] [--extraction <file>] [--qmd-version <version>]
      The skill's metadata.json an update leaves (see "Metadata" below),
      written over --metadata through a temporary file and a rename.
      Prints {"status": "written", "metadata": <path>, "version",
      "exports": N, "scripts": N, "assets": N, "tool_versions": {...},
      "dropped_stats": [...], "warnings": [...]}.

  records [--extraction <file>] [--export-details <file>]
          [--files-from <file>] [--patches <dir>] -o <file>
      Step 3's re-extraction records (see "Records" below), written to -o
      through a temporary file and a rename. Prints {"status": "written",
      "output", "files_extracted", "exports_extracted",
      "confidence_breakdown": {"T1", "T1-low", "T2"}, "marked_not_public"
      (the exports marked public: false), "warnings"}.

  gap-records --manifest <file> --provenance-map <file> [--source-root <dir>]
              [--brief <file>] [--drift-status ok|skipped|overridden]
              [--extraction <file>] [--judgments <file>]
              [--remediation-records <file>]
              [--evidence <file> --tier <tier>]
              (--plan [--files-out <file>] | -o <file>)
      A gap-driven repair's spot-checks, routing and verification records
      (see "Gap records" below): --plan prints what to answer and which
      files §4a's extraction scans (targeted re-extraction, and the
      signatures of the exports a spot-check located); without it, the
      records are written to -o through a temporary file and a rename.
      With --brief (the skill brief), no file a gap cites or its
      Remediation names that the brief's scope leaves out is checked,
      scanned or repaired from. With --extraction (the whole-scope recipe
      runner's JSON), the public-reachability gate is answered from its
      entry_point_diff where that diff decides it (step 5).

  baseline-gaps --provenance-map <file> --extraction <file> --files <file>
                --source-root <dir> -o <file>
      Category B's baseline gaps (see "Baseline gaps" below): each map
      entry of the files --files lists that the runner did not report and
      its file still declares, written to -o through a temporary file and
      a rename. Prints {"status": "written", "output": <-o>, "gaps": N,
      "unchecked": N}.

  shorten-paths --metadata <metadata.json> --forge-data-folder <dir>
                [--provenance-map <file>] [--project-root <dir>]
                [--change-manifest <file>] [--read-only]
      The absolute source paths of a skill whose update found no change,
      put in the short form in place (see "Shorten paths" below), and with
      --change-manifest the commit that run read (see "Record the commit").
      Prints {"status": "ok", "files_written": [...], "warnings": [...]},
      and with --change-manifest "source_commit": {"from", "to"} | null.

Helper files in place of typed slices (update-skill detect-changes §2.1):

  --category-a <file>       the output of skf-classify-changed-files.py
                            classify: its category_a is the Category A
                            slice, and each of its moved_files (a
                            same-content move) is a category_c.renamed_files
                            item, ahead of the input's own; its record_commit
                            goes into the manifest when no_changes is true
  --category-b-diff <file>  the output of skf-structural-diff.py over the
                            modified files: the Category B slice, mapped
                              removed[]  -> deleted_exports {name, file, old_line}
                              added[]    -> new_exports {name, file, line}
                              changed[]  -> modified_exports {name, file,
                                            old_line, new_line} for an export
                                            with a field other than `line`, or
                                            one signature_unverified[] lists
                                            (its lines null when no field
                                            changed); moved_exports for an
                                            export whose only field is `line`
                              moved[]    -> moved_exports {name, file:
                                            current_file, old_file:
                                            previous_file (only when it
                                            differs), old_line:
                                            previous_line, new_line: line},
                                            unless it is a modified export,
                                            which then takes old_file and
                                            old_line: previous_line
                            label_changes[] is not drift, and a name
                            ambiguous_names[] lists stays removed and added
  --category-c <file>       the output of rename-candidates: its category_c
                            is the Category C slice
  --ccc-pairs <file>        the pairs the update's CCC check added to what
                            rename-candidates left unpaired,
                            {"renamed_files": [...], "renamed_exports":
                            [...]}, appended to the Category C slice
  --file-compare <file>     build only: the output of skf-hash-content.py
                            compare, with --provenance-map (the map it
                            compared): each MODIFIED_FILE and DELETED_FILE
                            row goes to the {type}s_modified or
                            {type}s_deleted list of category_d, by the
                            file_type of the file_entries[] row of its
                            source_file (script, asset or doc; a row with
                            none takes the type its file_name's first
                            folder names, scripts/, assets/ or docs/, else
                            asset)
  --new-files <file>        build only: the output of skf-new-file-diff.py:
                            each new_files[] item goes to scripts_added or
                            assets_added by its kind
  Either Category D file makes the two files the category_d slice. A given
  file replaces the input's own slice. Either way, every category_c
  rename then takes its pair out of the lists it was found in: a renamed
  file's old_path out of category_a.deleted and new_path out of
  category_a.added; a renamed export's old_name out of
  category_b.deleted_exports (the one in its `old_file` when the item gives
  one, else preferably the one in its `file`) and its new_name out of
  category_b.new_exports (preferably the one in its `file`).

Input JSON shape (object on stdin or in --input file):

  {
    "category_a": {
      "modified": ["path1", ...],
      "added":    ["path2", ...],
      "deleted":  ["path3", ...]
    },
    "category_b": {
      "modified_exports": [{name, file, old_line, new_line, old_file?}, ...],
      "new_exports":      [{name, file, line}, ...],
      "deleted_exports":  [{name, file, old_line}, ...],
      "moved_exports":    [{name, file, old_line, new_line, old_file?}, ...]
    },
    "category_c": {
      "renamed_files":   [{old_path, new_path}, ...],
      "renamed_exports": [{old_name, new_name, file, old_file?, old_line?, new_line?, rule?, modified?}, ...]
    },
    "category_d": {
      "scripts_modified": ["path", ...], "scripts_added": [...], "scripts_deleted": [...],
      "assets_modified": [...],          "assets_added": [...],  "assets_deleted":  [...],
      "docs_modified": [...],            "docs_deleted": [...]
    },
    "degraded_mode": false,
    "update_mode": "normal" | "gap-driven" | "degraded"  // optional; influences deletion-ratio only
  }

Manifest (build's output):

  {"no_changes": <every count is 0>, "degraded_mode": <bool>,
   "counts": {files_changed, files_added, files_deleted, files_moved,
              exports_modified, exports_new, exports_deleted,
              exports_renamed, exports_moved, and one count per
              category_d list},
   "total_export_changes": N, "per_file": [...],
   "category_d": {the eight category_d lists, each path once},
   "record_commit": {classify's, only when no_changes is true and it is
              not null}}

  Each per_file item's exports_affected holds {name, change_type,
  old_line, new_line}, and old_file for an export that moved across files
  (a MOVED_EXPORT, or a MODIFIED_EXPORT or RENAMED_EXPORT that also
  changed). A RENAMED_EXPORT holds old_name and modified as well. One with
  a `rule` is an export the source renamed, and always `modified`: merge
  writes its content anew. One without is an entry the map named with its
  module path, now under its plain `name`. A rename whose item gives no
  new_line (see "Rename candidates") is in the counts alone. A MOVED item
  has `same_content: true` when it is one of classify's moved_files, whose
  content is as it was, and lacks the key when Category C paired its files.

  A tracked document (a doc row of file_entries[]) has no other detector:
  update-skill's Category A never lists it, so a document-only change still
  counts, and the update records its new hash.

Every category and sub-key is optional; missing keys default to
empty lists. This lets gap-driven runs (which produce no Category D
results) and degraded runs (which skip Category B) feed the same
script without sentinel values.

Docs-only (update-skill detect-changes §1): build --doc-hashes reads the
compare-hashes output and prints {"mode": "docs-only", "no_changes":
<changed[] is empty>, "changed_urls": [each changed[].url],
"fetch_failed": [each fetch_failed[].url], "counts": {"docs_changed",
"docs_fetch_failed", "docs_tracked" (the entries of all four lists),
"docs_unchanged", "docs_not_checked" (fetch_failed plus
skipped_null_hash: the documents it could not compare)}}. It takes no
other input.

Rename candidates (update-skill detect-changes Category C):

  Content similarity above 80% (fixed, not configurable) is a rename. A
  file moved with its content unchanged is Category A's moved_files and is
  left out here. For the rest:
    files, Quick tier   the added file's size is within 20% of the deleted
                        file's (the deleted size is `git cat-file -s` of
                        <commit>:<path> under --source-root, the commit
                        --sizes-commit or the source_commit of --metadata;
                        with neither, a local source whose file is gone,
                        the size test is skipped) and the export names
                        overlap above 70% (shared names over all names of
                        the two files)
    files, Forge+       above 80% of the exports match: an export of the
                        added file with the deleted file's export name and
                        signature (export_type, params and return_type),
                        over the larger file's export count
    exports, Quick      the names are above 80% alike (difflib ratio) and
                        their export types agree
    exports, Forge+     the signatures are equal (export_type, params and
                        return_type, a parameter list or a return type
                        given) and the names differ
  A deleted file's exports come from the provenance map, an added file's
  from --extraction and --export-details. When the map has no
  signature_format of 2 or more (one written before it), both sides'
  signatures compare in the older shape skf-structural-diff.py gives them
  (no bare `/` or `*` parameter, no one-line body in a return type), as
  Category B's diff of that map does. A pair is kept only when it is
  each side's best match: the highest similarity wins, and a tie between
  two candidates pairs neither. category_c.renamed_files holds {old_path,
  new_path}; renamed_exports holds {old_name, new_name, file, old_file?},
  with old_file only when it differs from file, and the pair's rule,
  old_line and new_line, unless an export of the old name is among the new
  ones: that one only moved to another file. evidence lists each pair
  with its rule and similarity, and unpaired the deleted and added files
  and the removed and added exports left over, for the judgment step.

  Before these rules, at every tier, an entry the map names with its module
  path (`ops.text.Splitter`) pairs with the plain name (`Splitter`) its own
  file exports today, by the evidence rule `module-path`:
  skf-verify-provenance-completeness.py's `unprefixed` gives the names, and
  nothing looser does. No such pair is made when two entries of the file
  reach the plain name (an entry that has it included), for a module or a
  member of a class or object (`Foo.bar`), or when the word before the
  plain name is another export of the file, or a name that it declares
  itself (in Python, JavaScript or TypeScript, under --source-root) at its
  top level, other than a Python function. A member is known by that word
  or by its export_type alone: one typed `function` of an object no line
  names (an `export default {`) pairs. The structural diff pairs first: a
  plain name another file's entry had, gone from there, is a move of that
  export. The rules above still judge both sides of such a pair with all
  other exports, so a tie stays a tie, and a pair they make with either
  side is left out.
  The pair's renamed_exports item also holds old_line, new_line and
  modified: whether the export changed by Category B's rule (any field but
  the line), so merge renews its content as it does a MODIFIED_EXPORT's.

Apply (update-skill write.md §3):

  Reads the provenance map the update started from (--provenance-map;
  without it, a degraded run's new map) and prints nothing but a summary:
  the new map goes to -o. Every entry it adds or rewrites carries
  signature_source, set from the tool that produced the signature:
  ast-grep gives T1 (with confidence T1 and the recipe's ast_node_type),
  a signature read by eye (source-read) gives T1-low (confidence T1-low,
  ast_node_type null). Every entry the run leaves alone keeps its exact
  value, but for a signature_source it lacks or holds as a value other
  than T1, T1-low, T2 or T3 (compared case-insensitively), as a map
  written before the key existed does: once the mode's changes are made,
  each such entry takes its confidence when that names T1-low, T2 or T3,
  else T1 for an extraction_method of ast-grep or ast_bridge (compared
  stripped and case-insensitively) and T1-low for any other (T1 needs an
  ast-grep match). The summary's signature_source_backfilled counts these
  fills by value ({"T1": 1, "T1-low": 2}, {} when none), with one warning
  that lists each unrecognized value replaced (name: old -> new, the
  first 10, then "and N more"); their names are not in its `updated`. A
  rewritten entry keeps any key the update does not set (notes,
  deprecated), except in a docs-only run (below). An entry that goes with
  such a key that is not empty, and that no rewrite carries on, is named
  in one warning with those keys (the first 10 entries, then "and N
  more") and with the earlier map, which still holds them, unless -o
  writes over it; a docs-only run names none, and the quote or the
  description of a documentation page's entry is no such key. A new
  entry's source_library is the map's library when its entries name one
  (--skill-name when they name none). When they name
  several, it is the library the entries of its file settle, else the one
  the entries under the nearest folder above the file that holds entries
  settle: the one library they name, or of several, the one that is a
  path prefix of all the others (storybook beside storybook/test). The
  record of a MOVED file, or of an export whose change names an old_file,
  tries its new path, then its old. When neither settles it, or the entry
  has no file, it is the map's first library, and one warning counts and
  names those entries (the first 10, then "and N more").

  incremental (normal mode) reads --manifest (build's output), the renamed
  exports of --category-c and --ccc-pairs (or of --input, the category
  JSON's category_c) and the fresh
  records: --reextract-records ({"mode": "normal", "files": [{file_path,
  exports: [...]}]}, the records `records` wrote), --extraction (the
  recipe runner's exports) and --export-details. A fresh record of an
  export takes its line, export_type and ast labels from the runner, then
  the details, then step 3's record; its params and return_type from the
  details, then step 3's record (the runner's in the map's typed form),
  and `async: true` when any of them records the function as async. An
  entry rewritten from a fresh record the runner holds drops an `async`
  key that record does not give, since the runner reads it from the
  declaration; any other rewrite keeps the entry's `async` as it is.
  Per file of the manifest:
    MODIFIED  NEW_EXPORT adds an entry, MODIFIED_EXPORT rewrites the
              export's fields (file included) from its fresh record,
              MOVED_EXPORT moves the entry to the file and the fresh
              record's line, else new_line, DELETED_EXPORT removes it;
              a change with an old_file finds its entry in that file
    ADDED     every fresh record of the file becomes an entry
    DELETED   every entry of the file is removed
    MOVED     the old path's entries are replaced by the new path's
              fresh records, each keeping the keys of the entry of its
              name it replaces. One no record stands for (a class member,
              `__version__`) takes the new path when the item's content
              is the same, and is removed with a warning when it is not
              known to be. A `module` or `package` entry named after the
              old path and not after the new one is removed with a
              warning either way. A record under the plain name of an
              entry named with its old module path keeps that entry's keys
              by the rule `module-path` (see "Rename candidates"; at the
              entry's line, when the content is the same). With the same
              content, a record at the
              entry's line also stands for a name written with a module
              prefix (`ops.text.Splitter`) and for a variant (`X_def`)
  and each renamed export takes its new name and fresh fields: one with a
  `rule` as a MODIFIED_EXPORT does, and an ADDED or MOVED file adds no
  second entry for it (its old_line tells which entry, when the file has
  several of the old name; a warning lists those it does not settle). One
  warning lists those paired by signature-equal whose names
  are not alike by the Quick rule, for a person to check (the plain name
  of an entry named with its module path is alike). A
  `module-path` pair that is not `modified` keeps its export_type, and any
  such pair its signature_source, by the rule of a MOVED_EXPORT. A
  MOVED_EXPORT whose fresh record is the runner's (ast-grep) also takes
  its confidence, extraction_method and ast_node_type (the entry's when
  the record's is null), and its signature_source when the record holds
  each of params and return_type the entry holds (else the entry's, or
  T1-low when the entry has none it recognizes: the signature it keeps
  was not the runner's), never its export_type, params or return_type;
  one read by eye moves the line and file only.
  An entry with an `extracted_signature` (see "gap-driven") compares by
  it, in rename-candidates too. A MOVED_EXPORT keeps it with the by-eye
  signature and its signature_source, and so do a MOVED file and a renamed
  export with no `rule` whose fresh record still reads it (a part the runner reads as null
  now as then is no difference, whatever a worker gives it). Any other
  rewrite writes the record's signature, a null part removed, and drops the
  key.

  Public-api skills (incremental only): a NEW_EXPORT or MODIFIED_EXPORT
  the map does not hold, an ADDED file's record and a MOVED file's record
  that no entry has at its old_path, by name or by the rule `module-path`,
  become entries only when on the public
  surface: the record's `public` mark (see "Records"), else, for a record
  --reextract-records does not mark, the same rule over --extraction (its
  scope.type). A name whose entry this run removes (a DELETED_EXPORT, a
  DELETED file's or a MOVED file's old path's entry) is added whatever
  its mark. Each one left out is listed in the summary's not_public,
  {name, file}, with one warning for them all; an entry the map holds is
  updated whatever its mark, and no entry is removed for it. A public-api
  --extraction the rule cannot read (no entry_point_diff, an incomplete
  run or one with errors, an unresolved entry point item that hides which
  names a module passes on) adds every name, with one warning. A docs-only
  run's records ({"mode": "docs-only", "changed_urls": [...], "exports":
  [{name, type, params, return_type, url, ...}]}) replace the entries of
  each changed URL (one changed_urls lists twice is applied once, the
  first kept, as refresh-hashes does) and of each URL a named record
  gives that the map holds no entry of (a page a changed document now
  links to; source_file is the URL;
  confidence and signature_source T3). Each entry takes every other key
  its record gives (a quote, a description). An entry of the same name on
  that URL keeps the keys of create-skill's entry shape its record does
  not set (its source_library, extraction_method, source_line) and no
  other key, so no quote or note of the earlier fetch stays; a new entry
  takes the one extraction_method the map's T3 entries all carry (none
  when they disagree or one lacks it). A record with no name or url, or
  on a URL the map holds entries of that changed_urls does not list, is
  left out, with one warning that names each (name (url)).

  gap-driven reads --reextract-records ({"mode": "gap-driven",
  "verification": [...], "files": [...]}) and --merge-records ({"exports":
  [{export_name, export_type, params, return_type}]}, merge's output for
  an export no record covers, and, with read_from_source, for one whose
  record repeats the rejected text, below). Each verification record names gap_id,
  export_name, gap_category, severity, verification, in_map (the map holds
  an entry of that name), map_entry ({source_file, source_line} of the one
  entry the spot-check took, else null), source_citation, new_location,
  unknown_reason, citation_check, map_locations, outside_scope (see "Gap
  records"), pinned_definition_lines, reachability, and the located
  export's export_type, params, return_type, extraction_method and
  ast_node_type (from §4a's record at its line, see "Gap records"; null
  when none holds it), with declaration_line when that record is an item
  of a local `export { ... }` list, whether taken at its declaration
  line or at the list (null otherwise). It finds an export's entry by its name, else by the
  entry's reexported_as (a renamed re-export the map holds under its
  declared name, which the gap names by its public one):
    verified (map_entry)    unchanged, but a NEW_EXPORT's or
                            MODIFIED_EXPORT's signature (below) when its
                            record was found
    moved (map_entry)       source_line (and source_file) from new_location,
                            and a NEW_EXPORT's or MODIFIED_EXPORT's
                            signature (below) when its record was found
    re-extracted            the entry from its `files` record (gap-spot-check.md §4a);
                            none when its reachability is internal-unreachable;
                            a record with a `local` name (matched by the
                            public name a re-export gives it) writes
                            export_name the declared `local` name, at its
                            line, and reexported_as the public one
    verified/moved, not in_map, a NEW_EXPORT or MODIFIED_EXPORT whose
    reachability is not internal-unreachable
                            one source-read entry at the citation's line
                            (verified) or new_location (moved), at most one
                            per name and file, with the signature (below)
                            and the source-read labels whatever its record's
                            tool
    unknown, outside-scope  unchanged and no entry added, whatever its
                            severity (never refused), with a warning that
                            names its gap_id, its unknown_reason and its
                            words, its outside_scope (the files the brief's
                            scope leaves out), the cause its citation_check
                            keeps for a citation the scope takes (with its
                            words) and the fix: when the skill covers that
                            file, change the brief's scope so it takes it
                            (its scope.include or scope.exclude), then
                            re-run update-skill; otherwise re-run Test
                            Skill (the test compared a declaration the
                            skill does not cover). A citation_check that
                            read nothing (UNREAD) takes its own fix in
                            their place, as below
    unknown, not in_map, a NEW_EXPORT or MODIFIED_EXPORT, a Medium, Low or
    Info severity           an entry from --merge-records with no
                            source_file or source_line
    unknown, not in_map, any other severity (a missing one included)
                            refused: exit 3, nothing written
    missing, unknown in_map, unknown on a MOVED_EXPORT
                            unchanged, with a warning for a person that
                            names an unknown's unknown_reason and its
                            words (UNKNOWN_REASONS); for a NEW_EXPORT or
                            MODIFIED_EXPORT whose severity is not Medium,
                            Low or Info (a missing one included), the
                            warning also names its gap_id and the one
                            fix a re-run acts on: for an ambiguous one,
                            fix its entries by hand, or give the gap a
                            `file:line` Source at its definition when
                            that file holds only one of them (the
                            re-run's map_match then finds that one); for
                            any other, fix the entry by hand (its
                            source_file and source_line), since the
                            re-run checks the same entry again. A
                            missing MOVED_EXPORT, whatever its severity,
                            takes that warning too (the gone file and
                            the hand fix): rule R5 moves a line, never
                            a file. A MOVED_EXPORT's warning names the
                            pinned_definition_lines only when the test
                            report listed any. A
                            cited-elsewhere one, whatever its severity,
                            takes in their place a warning that names
                            its gap_id, its source_citation, its
                            citation_check (with its words), its
                            map_locations and the fix for each side
                            that may be wrong: when the map is right,
                            re-run Test Skill (the test compared
                            another file's declaration), and if the gap
                            comes back (not for a missing one), exclude
                            the cited file in the brief's scope when the
                            skill does not cover it; when the export
                            moved, fix the entry by hand (with several
                            map_locations, whichever of those entries
                            moved), then re-run update-skill. A
                            citation_check outside-scope (no check ran:
                            the brief's scope leaves the cited file out)
                            takes no advice to exclude it, and its fix
                            for a move is to change the brief's scope so
                            it takes that file (its scope.include or
                            scope.exclude) and fix the entry by hand. A
                            citation_check that read nothing (UNREAD:
                            no-source-root, verifier-missing,
                            spot-check-failed) takes its own fix in
                            their place: give update-skill the source
                            tree, ask the bmad skill to run bmad setup
                            skf from the project root, or fix what the
                            check failed on, then re-run update-skill
    rescoped                the entry removed
  The signature: when §4a found the export's record (its verification
  record has an extraction_method), every part from it, a params or
  return_type it gives as null removed from the entry; with none, an
  entry the map holds keeps its signature, and an entry this run adds
  takes --merge-records'. A record with a declaration_line (an item of a
  local `export { ... }` list, which the runner reads no params or
  return_type for) gives its export_type, and a params or return_type it
  gives as null is never removed: an entry the map holds keeps its own,
  and an entry this run adds takes --merge-records' (#1372). For a
  MODIFIED_EXPORT the map holds, whose own params or return_type may be
  stale, a warning names the parts it keeps (none when it holds neither,
  as for an interface) and --export-details, where a by-eye read gives
  them. A --merge-records record with a read_from_source (`file:line`) is
  the signature merge read there because the export's record repeats the
  text the gap rejected, so that record cannot repair it: for a
  MODIFIED_EXPORT of its name located at that file and line, or declared
  there (its record's declaration_line), with a record, its params and
  return_type (null for none) take the place of
  the record's, as a source-read record's do (T1-low, below), while its
  export_type stays the record's. One that says what the record says
  changes nothing, and one no such export takes is not written, with a
  warning. The entry then holds, as `extracted_signature`, the {params,
  return_type} the recipe runner read (no key when the record was read by
  eye): what skf-structural-diff.py compares, so a later update finds
  no change while the declaration reads the same. Every other
  signature a record writes drops that key; a MODIFIED_EXPORT whose record
  only repeats it, with no new reading, changes no signature, as merge
  kept the documentation. An entry the
  map holds keeps its confidence and
  extraction_method; when its own extraction_method is ast-grep or
  ast_bridge, it takes the signature_source of its record's labels (T1
  for an ast-grep record, T1-low for a source-read one; its own when it
  keeps a params or return_type the record did not read) and, when the
  record's export_type is another, the record's ast_node_type, while a
  source-read entry keeps T1-low and no node kind. Each signature_source
  it changes is listed in `relabeled`, {name, file, from, to}, each with a
  warning. An internal-unreachable NEW_EXPORT takes none.
  Under the drift override (--drift-head, and --drift-pinned, else the
  source_commit --metadata-in records, cut to 7 characters) each warning
  names the drift, after the outcome's cause.

  full (degraded mode) makes every fresh record an entry.

  Every mode then applies the file changes: --file-compare (skf-hash-
  content.py compare's output) sets the content_hash of a MODIFIED_FILE
  row and removes a DELETED_FILE row; --new-files (skf-new-file-diff.py's
  output) adds a row per new script or asset ({kind}s/<file name>, hashed
  under --source-root, extraction_method file-copy); --promoted-docs (the
  documents step 2 promoted, with their hashes) adds a doc row each
  (docs/authoritative/<path>, promoted-authoritative). A row whose
  source_file the map already holds is never added twice.

  Last it sets the top-level source_commit and source_ref (--source-commit
  and --source-ref, else the ones --metadata-in records; without either
  they stay),
  puts the source_repo, and the source_root of an older map, in the form
  skf-source-root.py gives a recorded one (see "Metadata"; a source_repo
  that named the folder --metadata-in records as source_root names
  --source-root instead, when a local source moved there)
  and the update block, replacing an earlier update's values in place:
  last_update (--generation-date), update_type, test_report_run_id,
  files_changed (the manifest's files, in gap-driven mode the files of the
  entries this run changed, or in docs-only mode the URLs it applied: each
  changed_urls URL once, and each URL a named record gives that the map
  held no entry of), exports_affected (the manifest's export changes, in
  gap-driven mode the exports the repair changed, or in docs-only mode the
  records it applied), confidence_tier and manual_sections_preserved. An
  older update-history key (update_operations, update_metadata) stays as
  it is. A repair counts an export once, however many gaps name it: each
  one a verification record documents, moves or removes, and each one a
  STRUCTURAL_FIX entry of --manifest names. An export it leaves as it was
  (a MOVED_EXPORT recorded verified, a missing one, an unknown one that
  takes no placeholder) does not count, nor does an internal-unreachable
  one, which no document takes: not even when its map entry took a new
  line. The count goes by the name and the file a gap gives, before merge:
  an edit merge leaves out (a [MANUAL] block, documentation of another
  declaration) still counts, one export named by its declared name in one
  gap and by its public name in another counts twice, and a method whose
  body two documents split (`read.add`) counts by itself.

  Lists. With --metadata-in (the skill's metadata.json as the update
  found it) and --lists-out, it also writes the lists metadata.json takes,
  {"exports": [...], "scripts": [...], "assets": [...]}. exports: the
  --metadata-in exports[] less each name whose entry this run removed (a
  DELETED_EXPORT, a DELETED file's or a MOVED file's old path's, a
  rescoped one, a changed URL's) or renamed, unless an entry of the new
  map still holds it, then each name it added an entry for (none whose
  entry is marked internal: true) and, in
  gap-driven mode, each NEW_EXPORT a verification record gives verified,
  moved or re-extracted and not internal-unreachable, whether apply added
  its entry, updated one the map held or left that one as it was (#1373),
  each under its public name (the entry's reexported_as when it has one),
  then each name it renamed an entry to (again no internal one), each once
  and only when an entry of the new map holds it; a renamed name takes its
  old name's place. A
  name left out as off the public surface (the summary's not_public) has no
  entry, so it is not added. A full update, which rebuilds the map, also
  drops each name the new map does not hold, and a reference app
  (scope_type reference-app) gets []. scripts and assets: one row per
  file_entries[] row of the new map whose file_type is script or asset
  (a row with none takes the type its file_name's folder names), in the
  map's order: the --metadata-in scripts[] or assets[] row of its
  source_file as it stands, else the one of its file_name, at the
  source_file the map holds (a file that moved and kept its name), else a
  new row {file: its file_name, purpose, source_file, confidence (default T1-low)},
  whose purpose skf-detect-scripts-assets.py reads from the file under
  --source-root (its file name when no --source-root is given or the
  file is not there).

Metadata (update-skill write.md §3b):

  metadata.json as --metadata holds it, with what the update sets: version
  (--version; without it, the one the file records stays) and generation_date (--generation-date, YYYY-MM-DDTHH:MM:SSZ);
  description, the frontmatter description of --skill-md (the merged
  SKILL.md), read as create-skill's metadata call reads the staged one;
  source_commit, source_ref and source_root when --source-commit,
  --source-ref or --source-root is given (an empty one sets null), else as
  they stand (--source-root: the local folder a run's --source-root
  override read, load-baseline.md §6), source_root, a local
  source_repo (the one of upstream_files too) and the `file://` README of
  a local source (doc_sources) always in the form skf-source-root.py gives
  a recorded one (relative to --project-root inside it, else `~/...` under
  the home folder of whoever runs the update); with --source-root, a
  source_repo and a README URL that named the old folder name the new one.
  Any other path stays absolute, such as one under another user's home
  folder, and so does a document the brief lists: one warning names each
  field that still holds one; exports, scripts and
  assets from --lists (apply's --lists-out), scripts or assets left out
  when its list is empty; confidence_distribution from --stats (the JSON
  skf-render-metadata-stats.py writes with -o), and stats: the stats
  helper's fields, then each other field --metadata's stats holds (a
  component library's own counts, a reference app's notes, a field a
  gap-driven patch added), the stats helper's fields an earlier run wrote
  that this run's does not (effective_denominator,
  pattern_surfaces_documented) dropped and listed in `dropped_stats`,
  each with a warning. When this run's effective_denominator differs
  from the old one (one of them absent included), it also drops each old
  stats key named effective_denominator_* (an explanation of the old
  count), listed in `dropped_stats` with the warning "metadata:
  stats.<key> dropped: it explained an effective_denominator this run
  changed or removed"; when the two are the same, such a key stays with
  no warning, since it still describes the denominator. Each other old
  stats key it keeps adds the warning "metadata: stats.<key> kept from an
  earlier run; check it still describes this run's counts", unless
  create-skill writes it for the skill's scope_type (STATS_CREATE_FIELDS:
  a component-library's Component Library stats of
  assembly-component-library.md, a reference-app's notes).

  The login of an address leaves source_repo, the one of upstream_files and
  doc_sources too. When --metadata holds one there, as SKF 14.6.1 and older
  wrote it, it also leaves the Markdown beside --skill-md (SKILL.md,
  context-snippet.md and references/) and the description read from it. The
  warning "source-login: ..." names each file. "source-login-kept: ..."
  names each .md and .json file beside --skill-md that still holds a login
  in such an address, with its lines, by the rule skf-validate-output.py
  has: a [MANUAL] block is the user's own, and a linked file stands
  elsewhere. The Markdown and the doc_sources of a docs-only skill stay,
  since the next update compares a document by the address the skill cites.

  tool_versions names the tools this run used: the old tool_versions
  ({"ast_grep": null, "qmd": null} when absent, or when it is not an
  object, which adds a warning), with skf set to the version
  skf-render-quick-metadata.py's probe_skf_version reads from
  --skf-root (SKF's record bmod-skf/bmod.toml, else package.json, else
  VERSION), never the old value, or to "unknown" with a warning, one
  when no --skf-root is given and another naming the folder when no
  version is found; ast_grep set to the
  ast_grep.version of --extraction (the recipe runner's output), or to
  "unknown" with a warning when that is null but an export of it has
  extraction_method ast-grep; qmd set to --qmd-version, a leading "qmd "
  (as `qmd --version` prints it) removed. A tool this run did not use
  (no --qmd-version, no --extraction, or one with no export ast-grep
  matched) keeps its old value. It removes last_update and update_type,
  which the provenance map's update block records, and keeps every
  other field. It refuses (exit 1, nothing written, one stderr line) a
  --stats whose scripts_count or assets_count is not the length of
  --lists' scripts or assets, a --generation-date of another form, an
  --extraction that is not a JSON object, a file it cannot read, a
  --skill-md with no frontmatter description or a blank one, and a
  skf-render-quick-metadata.py, skf-description-guard.py or
  skf-source-root.py beside it that cannot be loaded.

  Summary on stdout: {"status": "written", "map": <-o>, "entries":
  {"added", "updated", "removed"}, "not_public": [{name, file}],
  "relabeled": [{name, file, from, to}] (gap-driven),
  "signature_source_backfilled": {tier: count}, "file_entries":
  {"added", "updated", "removed"}, "warnings": [...]},
  or {"status": "refused",
  "blocking_unresolved": [{export_name, severity}]} with exit 3.

Shorten paths (update-skill report.md §1, a run that found no change and so
writes no version):

  A skill built before SKF 14.1.3 records its source folder as an absolute
  path, which names the home folder of whoever built it in a published
  file. Each path that apply and metadata would write in the short form
  (see "Metadata") takes it here too, in --metadata and --provenance-map:
  only that string changes, and every other byte, the file's time (the age
  of a map that records no date) and its mode stay. `files_written` names
  the files it rewrote. Both lists are empty for a skill that holds no
  absolute path. It exits 0 whatever it met, since the run has nothing
  else left to do, and says it in `warnings`:
    source-path-shortened  the fields it rewrote, by file
    source-path-kept       the fields that keep the path, and why:
                           --read-only was given; a compose-mode stack
                           under --forge-data-folder records the hash of
                           this metadata.json, so a change would read as
                           drift in that stack's audit, or a provenance
                           map there cannot be read and may be such a
                           stack's (both files then stay as they are); the
                           file is a symbolic or hard link, which a rename
                           would cut from the file it shares; or the file
                           cannot be written
    source-path-unchecked  a file it could not read, one that holds a key
                           twice, or a helper beside it it could not load
  and metadata's own warning for a path that has no short form.

Record the commit (the same call, with --change-manifest: build's output):

  A skill built from a local folder pins the commit it was read at, and Test
  Skill stops when the folder is at a commit with other files. classify
  (skf-classify-changed-files.py) decided whether a run that found no change
  can record the folder's commit, and the manifest carries that as
  `record_commit`. The top-level source_commit of the provenance map and
  metadata.json then takes it, the map first, and every other byte, the
  file's time and its mode stay. When metadata.json cannot be written, the map
  gets its old bytes back; when that fails too, `files_written` names it. It
  never fails the call either, and says in `warnings`:
    source-commit-kept     the recorded commit stays, and why
    cited-file-changed     the commit is recorded, and these files that only
                           the skill's text cites differ between the two

Records (update-skill re-extract.md §4, and gap-spot-check.md §4a for the files
it scans):

  Writes {"mode": "normal", "files": [{file_path, exports: [...]}]}, one
  block per file --files-from names (and per other file an export names),
  so the model never types a record a tool already wrote. Each export the
  recipe runner found (--extraction) is seeded with its name, type,
  signature, location (file:line), confidence T1, extraction_method
  ast-grep, ast_node_type and ast_recipe, return_type and params, each
  parameter in the provenance map's typed form (skf-extraction-
  inventory.py typed_param: `name: type`, `name?: type`, ` = default`).
  An item of a local `export { ... }` list whose binding its file
  declares also keeps the runner's declaration_line and
  declaration_signature_line, while its location and signature stay at
  the list (gap-records takes it at that declaration, see "Gap records").
  Where the runner left params or return_type null, --export-details
  fills them. An export only --export-details holds (one read by eye,
  with an export_type) is seeded from it as T1-low, source-read, with a
  null ast_node_type and ast_recipe.

  Then each worker patch in --patches (every *.json there, in name order:
  one block {file_path, exports: [{name, ...}]} or a list of them) is
  merged into the export of its name and file: signature, members,
  docstring and qmd_evidence replace the seed's, and params and
  return_type are set only where the seed has none. A patch for an export
  no seed holds is not added, with a warning. confidence_breakdown counts
  the exports by confidence, and T2 the exports with a qmd_evidence.

  Aliases. Each --extraction entry_point_diff `public` and
  `other_definitions` item (an other in-scope definition of a public
  name), and each member of a namespace item, whose `local` differs from
  its `name` gives its name to the record of its `local` name and file,
  when one is seeded:
  that record's `aliases` lists each such public name once, sorted (an
  export re-exported under another name, `export { MockUniversalStore as
  experimental_MockUniversalStore }`, keeps its declared name and carries
  the public one). A record no item renames has no `aliases`, and with
  no entry_point_diff (Quick tier, a runner exit 3, an export read by
  eye) no record has any.

  Public surface. When --extraction's scope.type is public-api (in any
  case) and it has an entry_point_diff, each export of a language family
  whose entry_points.by_language status is `barrel` is marked `public`:
  true when its name and file are a pair of the runner's entry_point_diff
  `public` or `other_definitions` (its name, or the name `local` gives it
  in that file) or `extraction_gaps`, or when a `public` item of its name
  and family has no file; false otherwise. A `public` item with `via`
  namespace and a
  `members` list (what the submodule passes on, which users reach as
  `pkg.sub.name`, and which counts.exports_public_api counts in its place)
  gives its members' pairs (each member's name, or its `local` one, and
  its file; a member with no file its name) in place of its own; one
  whose `members` is null (a module the runner could not read), or that
  has no `members` key (an older runner's), gives its own pair, as any
  item does.
  The rule is skf-extraction-inventory.py's public_surface, loaded from
  this folder, by which create-skill marks its extraction inventory too.
  In a normal update merge documents no export marked false that the map
  does not hold, and apply adds none; gap-records drops the mark, and a
  full (degraded) apply adds every record. Any other scope type, a family
  with no barrel, and a run with no entry_point_diff, an incomplete one,
  one with errors or one whose entry_points.unresolved holds an item that
  hides which names a module passes on (a package entry point no file
  answers, a star or glob, a namespace or Rust `pub mod` whose module the
  trace could not read) mark nothing. An unresolved item that names one
  name (a re-export from a compiled module, another package, or a module
  the trace does not follow) blocks nothing: the rest is marked, and the
  summary's warnings name each such item.

Gap records (update-skill gap-spot-check.md §3b, §4 and §4a):

  Reads the change manifest skf-parse-gaps.py translate wrote. Its
  STRUCTURAL_FIX and metadata update entries are forwarded to merge as
  they are (`forwarded`); every other entry is export-bearing. A severity
  is blocking unless it is Medium, Low or Info (NON_BLOCKING), compared
  case-insensitively, so a missing one is blocking.

  The brief's scope (--brief, the skill brief) bounds the repair (#824),
  by skf-classify-changed-files.py's load_scope and Scope.takes, loaded
  from this folder (Category A's in-scope test: an exclude wins over an
  include, and an empty include takes only a path with the suffix of a
  path the gaps or the map's entries name or of the brief's language,
  so a file with no suffix is not taken), with Category A's
  rule that a file the map's entries[] cite is always taken. Each path is
  tested relative to --source-root, POSIX, its `.` and `..` parts
  resolved (an absolute path under the root loses the root's prefix).
  An entry's outside_scope is its cited file and each of its
  resolved_paths the scope leaves out: none of them is checked, scanned
  or repaired from, so a declaration of another package the skill does
  not cover is never read for it. A map entry's own file is checked
  wherever it sits (found and MOVED_EXPORT routing does not test it).
  Without --brief (a skill with no brief) there is no scope test and
  nothing is left out. A --brief that names no file or cannot be read
  is an input error (exit 1). In order:

  1. Drift gate (--drift-status overridden): each export-bearing entry
     but a MOVED_EXPORT needs the tree, with the first reason that fits:
     a DELETED_EXPORT "a public API recount from the tree (rule R1)", a
     provenance_completeness entry "a line from the tree (rule R3)", one
     whose map_match is not-found with no candidate that has a
     source_file "a line and a signature from the tree", any other (a
     not-found with such a candidate, a citation of another file than
     the map's entries, among them) "a signature from the tree". An
     entry the brief's scope keeps from a repair before anything is read
     for it (step 3 records it outside-scope, or cited-elsewhere with
     citation_check outside-scope, with no check run and nothing to
     scan) passes. Any other such entry: {"status":
     "drift-blocked", "drift_blocked": [{gap_id, name, change_category,
     severity, reason}]}, and no spot-check runs.
  2. A DELETED_EXPORT without a `rescope` that holds its `amendment` and
     `exclude`: {"status": "blocked", "rescope_without_amendment": [names]}.
  3. Spot-checks, by skf-verify-provenance-completeness.py's definition-
     lines rules, loaded from this folder, under --source-root:
       DELETED_EXPORT         rescoped, no check
       MOVED_EXPORT           checked at its map entry when map_match is
                              found (unknown otherwise), a bookkeeping
                              variant its file never names against its
                              base (the verifier's fold; no other
                              category folds); under the
                              override a `moved` becomes unknown with
                              unknown_reason drift-override; its
                              pinned_definition_lines are the numbers of
                              its remediation's "definition line(s) (...)"
       NEW_EXPORT, MODIFIED_EXPORT
         map_match found      checked at the map entry (its export_type)
         ambiguous            unknown, unknown_reason ambiguous (several
                              map entries of its name: no check runs)
         not-found            checked at its source_citation (no export
                              type) when it has one, but never at a
                              cited file its outside_scope holds: no
                              check runs there, and it is unknown,
                              unknown_reason cited-elsewhere with
                              citation_check outside-scope when the map
                              holds entries of its name with a
                              source_file (never re-extracted), else
                              unknown_reason outside-scope, routed on
                              as below. When the map holds
                              entries of its name (in_map, which a
                              not-found has only for a citation of
                              another file than theirs), one of them
                              with a source_file, and no check pins a
                              line (unknown or missing): unknown,
                              unknown_reason cited-elsewhere, whatever
                              its severity (a provenance_completeness
                              one too), and never re-extracted, so no
                              other file's declaration is read for it;
                              its record's citation_check keeps the
                              check's cause (missing, or its
                              unknown_reason) and its map_locations the
                              `file:line` (or file) of each candidate
                              with a source_file, the map_locations null
                              on any other record. Candidates with no
                              source_file (placeholders) do not count.
                              Otherwise,
                              when its outside_scope is not empty and
                              the scope takes none of its
                              resolved_paths: unknown, unknown_reason
                              outside-scope, whatever its severity, with
                              nothing to scan (never in the plan); its
                              citation_check keeps the cause of a check
                              at a citation the scope takes (missing, or
                              its unknown_reason), null with none. The
                              citation_check is null on every record but
                              a cited-elsewhere or outside-scope one.
                              Otherwise, when that pins no line
                              (unknown or missing), or with no
                              citation: targeted re-extraction (§4a) for a
                              provenance_completeness entry with a source
                              root, for a blocking one whatever its
                              resolved_paths, and for a missing-export or
                              missing-type one with resolved_paths; else
                              unknown. Targeted re-extraction scans only
                              the resolved_paths the scope takes
     A check gives `verified` (the line is a definition line, or a module
     or package entry whose file exists), `moved` (one definition line,
     not the recorded one: new_location), `missing` (no such file) or
     `unknown`, its unknown_reason `several-definitions` (several
     definition lines, none the recorded one, or one the verifier marks
     `move_by_hand` beside the import-list line it left out) or
     `no-definition` (none).
     A dotted name the map entry holds is moved only to a line its own
     class, or one it extends in the file, is seen to declare: the one
     line of another class gives `no-definition`, or `several-definitions`
     when the verifier marks it `move_by_hand`.
     A file the rules cover no language of takes the answered
     `declaring_line`: the recorded line is verified, another is moved,
     null is unknown (`unchecked-language`). With no --source-root every
     check is unknown (`no-source-root`); with no verifier every check is
     unknown (`verifier-missing`), with a `provenance: spot-checks not
     run` warning; a check the verifier fails on (a file it cannot read,
     or any error) is unknown (`spot-check-failed`), with a `provenance:
     spot-check failed for {name}: {error}` warning; a map entry with no
     file or line is unknown (`no-line`). UNKNOWN_REASONS gives each its
     words. Every other outcome has a null unknown_reason. A map_match
     whose entry carries its own export_name (skf-parse-gaps matched it
     by its reexported_as) is checked under that name.
     A NEW_EXPORT or MODIFIED_EXPORT the map holds entries of its name
     for (its map_match found or ambiguous, or not-found with a
     candidate that has a source_file) never goes to targeted
     re-extraction, whatever its severity: one that ends missing or
     unknown keeps its map entries unchanged and adds none, and apply
     warns (see "Apply"). One recorded unknown, outside-scope (its record's
     outside_scope lists the files the scope leaves out) adds no entry
     either, a placeholder included, whatever its severity, and apply
     warns.
     A NEW_EXPORT or MODIFIED_EXPORT a check gives verified or moved, at
     its map entry or at a citation the map holds no entry of its name
     for, is located: its signature_at is the checked file and the
     recorded line (verified) or the new one (moved). One whose citation
     names another file than the map's entries of its name is not (apply
     warns, as before), nor one whose file is absolute or outside
     --source-root, links resolved (a cited file the brief's scope leaves
     out is never checked, so never located), nor a NEW_EXPORT
     --judgments or --extraction answers internal-unreachable (one not yet
     answered is located, so its scan may go unused).
  --plan stops here: {"status": "planned", "reextract": {"entries":
  [{gap_id, name, severity, resolved_paths (those the scope takes)}],
  "files": [the union of their resolved_paths, then of the located
  exports' files],
  "signatures": [{gap_id, name, file, line} of each located export]},
  "warnings"}, the files also written to --files-out as a JSON array.
  4. Targeted re-extraction (--remediation-records, `records`' output
     over those files): each routed entry with resolved_paths takes the
     first export of its name in the blocks of those files, in their
     order, else the first whose `aliases` hold it (matched by name, or
     by the public name the runner gives its local name in that file,
     see "Records"): `re-extracted`, new_location its record's location,
     resolution_source remediation-paths, and the record copied into
     `files` as `records` wrote it, less its `public` mark (a normal
     update's) and its `aliases`, with the answered `docstring` added. A
     record matched by an alias is copied with `name` the public name and
     `local` its own name. The aliases come from the runner's
     entry_point_diff, so at Forge tier and above only: at Quick tier, or
     when the runner exits 3 and §4a reads the files by eye, a gap naming
     a renamed re-export by its public name matches no record.
     An entry with no match, or no path to scan, is unresolved, except a
     missing-export or missing-type one that is not blocking, which is
     unknown. An entry with no match whose outside_scope is not empty is
     unknown, unknown_reason outside-scope (a file the scope leaves out
     may define it), whatever its severity and category, never
     unresolved. Any unresolved entry: {"status": "unresolved",
     "unresolved": [{gap_id, name, severity, remediation_paths,
     rejected_paths, files_scanned, exports_found_in_scan}]}.
     Each located export takes the one record of its name (or of its map
     entry's own export_name) in the block of its file at its line, else
     the one whose declaration_line is its line (an item of a local
     `export { ... }` list, whose record sits at the list while Test
     Skill cites the declaration, #1372), else the one with no line: the
     record copied into `files` as above, under
     the gap's name, less its `public` mark and `aliases`, with no
     docstring asked, and one taken at its declaration line with its
     location at that line and its declaration_signature_line as its
     signature
     (one copy per name and location, or per record with no location),
     and its type, params, return_type, extraction_method and
     ast_node_type on the verification record, with the declaration_line
     of one that is a list item, wherever it was taken (see "Apply" for
     the params and return_type such a record does not read). One with no such record
     keeps them null, with a `provenance: {name}: located at
     {file}:{line}, but no record of it there; signature not repaired`
     warning (§4a's by-eye pass may add it to --export-details). Files to
     match, of either kind, with no --remediation-records are an error.
  5. The public-reachability gate: every NEW_EXPORT that is verified,
     moved or re-extracted takes a `reachability`, `public` or
     `internal-unreachable`. With --extraction (the whole-scope recipe
     runner's JSON, at any scope type), the runner pre-answers it for the
     export's name and the file it was located in (the checked file of a
     verified or moved one, the record's file of a re-extracted one): when
     the runner's JSON has no entry_point_diff, is incomplete or has
     errors, nothing is pre-answered; else `public` when the pair is one
     the diff's `public` or `other_definitions` give (the name or its
     `local`, a namespace item's `members` in its place) or a `public`
     item of its name and family has no file, by skf-extraction-
     inventory.py's pair rule with no barrel or scope-type gate; else no
     answer when entry_points.unresolved holds an item that hides which
     names a module passes on (as that rule reads it; one that names one
     name does not count), the pair is an extraction_gaps row, or the file is not in files_in_scope_list or is
     in files_without_recipes_list; else `internal-unreachable` when the
     diff's `internal` holds the pair; else no answer. A pre-answer wins
     over a --judgments one; the rest are asked, as without --extraction.
     An internal one keeps its outcome in its verification record (with no
     signature), its record is not in `files`, `counts` tallies it under
     `reclassified` instead of its outcome, and it is listed in
     `reclassified` (gap-spot-check.md §4 records it for the evidence report;
     apply writes no entry for it).

  Any answer missing in step 3 or 5 (a `docstring` too, for each
  re-extracted entry): {"status": "needs-judgment", "needs_judgment":
  [{gap_id, name, needs: [...], file?, line?}]}. --judgments gives them,
  keyed by gap id (the answers file translate reads; its keys are left).
  Then it writes {"mode": "gap-driven", "files_extracted" (the blocks of
  --remediation-records, 0 when it scanned none), "exports_extracted" (the
  manifest's entries), "confidence_breakdown": {"T1", "T1-low",
  "unlabeled", "T2": 0} (each manifest entry by the extraction_method of
  its re-extracted record or, in the map, of its map entry; a pinned cited
  export the map lacks and the gate passed is T1-low), "verification":
  [one record per export-bearing entry: gap_id, export_name,
  gap_category, severity, verification, in_map, map_entry,
  provenance_citation, source_citation, new_location, unknown_reason,
  citation_check, map_locations, outside_scope (the files a gap cites or
  its Remediation names that the brief's scope leaves out, whatever the
  record's outcome; null when it leaves out none, or with no --brief),
  pinned_definition_lines, resolution_source, reachability, and
  export_type, params, return_type, extraction_method and ast_node_type
  (a located export's record's, step 4; else null, and apply takes the
  signature of an entry it adds from merge.md's merge-records.json), and
  declaration_line (the declaration line of a record step 4 took that is
  an item of a local `export { ... }` list, at its declaration or at the
  list, else null)],
  "files": [...]}, and prints {"status": "written",
  "output", "gap_count", "files_extracted", "exports_extracted",
  "confidence_breakdown", "counts" (per verification outcome, and
  `reclassified`), "reclassified", "forwarded", "targeted_reextraction",
  "warnings"}. When §4a ran (targeted re-extraction, or a located
  export's signature), `targeted_reextraction` is {resolved_count,
  files_scanned (the targeted re-extraction's files),
  signature_files_scanned (the located exports' files), exports_matched,
  tier}, also appended to --evidence as one JSON line keyed
  `targeted_reextraction`.

Baseline gaps (update-skill detect-changes Category B, step 1):

  The recipe runner never reports a module, an alias that renames, a
  dunder such as `__version__`, another Python or Rust `_` name or a class
  member (`App.update`), so the diff would read each such map entry as a
  deleted export. baseline-gaps
  lists, for step 2 to read by eye, each entry of a file --files lists
  (the modified files of Category A's output, or an array of paths)
  whose name and file no export of --extraction (the runner's JSON, or
  {"exports": []} when it could not run) holds, under its name or its
  re-export target, and whose file still declares it. The selection and the declaration rule
  are skf-verify-provenance-completeness.py's `baseline_gaps` (the rule
  audit-skill's extraction snapshot applies), loaded from this folder: a
  verifier that cannot be loaded is an error, never an empty list. A
  name the runner's own `entry_point_diff.extraction_gaps` lists at that
  file is left to that list. A map whose `entries` is missing or null
  has none to check. Writes {"gaps": [{name, file, line, entry: null,
  export_type?}], "unchecked": [{name, file, export_type}]}: a gap's line
  declares the name (line 1 of the module or package so named for a
  `module` or `package` entry; for a member, its line in its own class or
  in one of the file that class extends), and `unchecked` holds each entry
  no rule can check, to read by eye: its file neither Python nor TS/JS, a
  file the lookup will not read (outside the source root, a test file or a
  minified bundle, a symlink on its path), a dotted `module` or `package`
  name its file's path does not end in, or a dotted name the rule neither
  finds nor proves gone (its class has a base from another file or is only
  imported there, say).
  `unchecked` also holds each name a TS/JS file may pass on from a
  package, which no rule reads: one the file does not declare, while an
  `export * from` or `export type * from` line of it names no relative
  path. The item's `passed_on` is {line, module}: the first such line,
  and its module when the file has no other `export *` line, else null.
  Three kinds of name are not listed, since the file dropped them:
  `default`, one the runner matched in the file itself (by the
  extraction_method of any of its entries), and one the file declared, in
  a form the verifier's `declared_line` reads, at the map's
  source_commit, when git can read it there.
  And it holds each name that a Python file imports, or binds inside an
  `if`, a `try` or a `with`, when it is proven to have it as it had it at
  the map's source_commit: the same statements in the same blocks bind
  it; `__all__` is the same too, or a list that can be read and holds
  it; and each module of the library it is imported from still binds it,
  if it did. What those statements read, such as a flag or a table, is not
  compared, and whether the package still passes the name on is not asked,
  as it is not of a declared name. Its `passed_on` is the line of the
  first import of it and that import's module, or the line of the first
  statement and null. Without that proof, or without git's text at that
  commit, it is not listed, and neither is a name that moved: one this run
  found in another Python file, where the map does not have it, when that
  file did not have it at that commit, or when it is a modified file and the
  two are the only ones of the name, which the diff calls one move. A file
  that Category A's moved_files names took no name, and when --extraction
  holds no export, a modified or added Python file counts by what it
  declares.
  A module-level name the map writes with a prefix (`ops.text.Splitter`)
  that --extraction holds under its plain name is in neither list.

Exit codes:
  0  operation succeeded (for gap-records, whatever its `status`)
  1  user error (malformed JSON, bad path, malformed provenance file, a
     helper file that is not the output it names, a gap-records answer of
     the wrong type, files to match (targeted re-extraction or a located
     export's signature) with no --remediation-records, or, for
     baseline-gaps, a source root that is no folder or a verifier that
     cannot be loaded)
  3  apply refused: a blocking gap reached the provenance write with no
     source line (nothing written)
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import difflib
import errno
import hashlib
import importlib.util
import json
import os
import posixpath
import re
import shutil
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path, PurePosixPath

# Shipped scripts are consumer files, not a place for interpreter caches.
sys.dont_write_bytecode = True


# --------------------------------------------------------------------------
# Input normalization
# --------------------------------------------------------------------------


def _get_list(d: dict, *path: str) -> list:
    """Pluck a list out of a nested dict, defaulting to []."""
    cur = d
    for key in path:
        if not isinstance(cur, dict):
            return []
        cur = cur.get(key)
        if cur is None:
            return []
    return cur if isinstance(cur, list) else []


def _load_input(input_path: Path | None) -> dict:
    """Read JSON either from --input path or from stdin."""
    if input_path is not None:
        try:
            text = input_path.read_text(encoding="utf-8")
        except OSError as exc:
            raise ValueError(f"cannot read input {input_path}: {exc}") from exc
    else:
        text = sys.stdin.read()
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"input is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"input must be a JSON object, got {type(data).__name__}")
    return data


def _load_helper_file(path: Path, what: str, key: str) -> dict:
    """A helper's JSON output: an object holding `key`. Raises ValueError."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValueError(f"cannot read {what} {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"{what} {path} is not valid JSON: {exc}") from exc
    if not isinstance(data, dict) or key not in data:
        raise ValueError(f"{what} {path} has no `{key}`: is it the helper's output?")
    return data


# --------------------------------------------------------------------------
# Helper files (update-skill detect-changes §2.1)
# --------------------------------------------------------------------------


def category_b_from_diff(diff: dict) -> dict:
    """Category B's four lists from a skf-structural-diff.py diff of the
    modified files (see the module docstring for the mapping)."""
    lists: dict[str, list] = {
        "modified_exports": [], "new_exports": [], "deleted_exports": [], "moved_exports": [],
    }
    for item in _get_list(diff, "removed"):
        if isinstance(item, dict):
            lists["deleted_exports"].append(
                {"name": item.get("name"), "file": item.get("file"), "old_line": item.get("line")})
    for item in _get_list(diff, "added"):
        if isinstance(item, dict):
            lists["new_exports"].append({"name": item.get("name"), "file": item.get("file"), "line": item.get("line")})
    changed: dict[tuple, dict] = {}
    for item in _get_list(diff, "changed"):
        if not isinstance(item, dict):
            continue
        record = changed.setdefault(
            (item.get("name"), item.get("file")), {"fields": set(), "line": item.get("line"), "old_line": None})
        record["fields"].add(item.get("field"))
        if item.get("field") == "line":
            record["old_line"] = item.get("baseline_value")
    unverified = list(dict.fromkeys(
        (item.get("name"), item.get("file")) for item in _get_list(diff, "signature_unverified")
        if isinstance(item, dict)
    ))
    modified: set[tuple] = set()
    for key, record in changed.items():
        old_line = record["old_line"] if record["old_line"] is not None else record["line"]
        entry = {"name": key[0], "file": key[1], "old_line": old_line, "new_line": record["line"]}
        if record["fields"] - {"line"} or key in unverified:
            lists["modified_exports"].append(entry)
            modified.add(key)
        else:
            lists["moved_exports"].append(entry)
    for key in unverified:
        if key not in modified:
            lists["modified_exports"].append({"name": key[0], "file": key[1], "old_line": None, "new_line": None})
            modified.add(key)
    for item in _get_list(diff, "moved"):
        if not isinstance(item, dict):
            continue
        key, old_file = (item.get("name"), item.get("current_file")), _norm_path(item.get("previous_file"))
        across = old_file not in (None, _norm_path(item.get("current_file")))  # apply finds the entry at old_file
        if key in modified:
            if across:  # moved across files and changed: a MODIFIED_EXPORT that names the file it left
                for entry in lists["modified_exports"]:
                    if (entry["name"], entry["file"]) == key:
                        entry.update(old_line=item.get("previous_line"), old_file=old_file)
            continue
        move = {"name": item.get("name"), "file": item.get("current_file")}
        if across:
            move["old_file"] = old_file
        lists["moved_exports"].append({**move, "old_line": item.get("previous_line"), "new_line": item.get("line")})
    return lists


def _take_out(entries: list, name: object, files: tuple) -> None:
    """Remove the first entry named `name`, preferring one in the first of
    `files` that holds one (a None in `files` stands for any file)."""
    for wanted in files:
        for i, entry in enumerate(entries):
            if isinstance(entry, dict) and entry.get("name") == name and wanted in (None, entry.get("file")):
                del entries[i]
                return


def apply_renames(payload: dict) -> dict:
    """Take each Category C rename's pair out of the Category A and B lists
    it was found in (see the module docstring). payload holds category_a
    and category_b as objects, as assemble leaves them."""
    cat_a, cat_b = payload["category_a"], payload["category_b"]
    cat_c = payload.get("category_c", {}) or {}
    for move in _get_list(cat_c, "renamed_files"):
        if not isinstance(move, dict):
            continue
        for key, path in (("deleted", move.get("old_path")), ("added", move.get("new_path"))):
            listed = _get_list(cat_a, key)
            if path in listed:
                cat_a[key] = [p for p in listed if p != path]
    for rename in _get_list(cat_c, "renamed_exports"):
        if not isinstance(rename, dict):
            continue
        deleted = list(_get_list(cat_b, "deleted_exports"))
        new = list(_get_list(cat_b, "new_exports"))
        old_files = (rename["old_file"],) if rename.get("old_file") else (rename.get("file"), None)
        _take_out(deleted, rename.get("old_name"), old_files)
        _take_out(new, rename.get("new_name"), (rename.get("file"), None))
        cat_b["deleted_exports"], cat_b["new_exports"] = deleted, new
    return payload


def assemble(payload: dict, *, category_a_doc: dict | None = None, diff: dict | None = None) -> dict:
    """The category JSON build and deletion-ratio read: the input, with the
    helper files' slices in place of its own, and Category C's renames taken
    out of the A and B lists."""
    out = dict(payload)
    cat_c = dict(payload.get("category_c") or {})
    if category_a_doc is not None:
        out["category_a"] = {key: list(_get_list(category_a_doc, "category_a", key))
                             for key in ("modified", "added", "deleted")}
        moves = [{**m, "same_content": True} for m in _get_list(category_a_doc, "moved_files") if isinstance(m, dict)]
        cat_c["renamed_files"] = moves + list(_get_list(cat_c, "renamed_files"))
        out["record_commit"] = category_a_doc.get("record_commit")
    else:
        out.pop("record_commit", None)
        out["category_a"] = {key: list(_get_list(payload, "category_a", key))
                             for key in ("modified", "added", "deleted")}
    if diff is not None:
        out["category_b"] = category_b_from_diff(diff)
    else:
        out["category_b"] = {key: list(_get_list(payload, "category_b", key))
                             for key in ("modified_exports", "new_exports", "deleted_exports", "moved_exports")}
    out["category_c"] = cat_c
    return apply_renames(out)


# --------------------------------------------------------------------------
# Build manifest
# --------------------------------------------------------------------------


def build_manifest(payload: dict) -> dict:
    """Aggregate category A/B/C/D into the unified manifest envelope."""
    cat_a = payload.get("category_a", {}) or {}
    cat_b = payload.get("category_b", {}) or {}
    cat_c = payload.get("category_c", {}) or {}
    cat_d = payload.get("category_d", {}) or {}

    a_modified = _get_list(cat_a, "modified")
    a_added = _get_list(cat_a, "added")
    a_deleted = _get_list(cat_a, "deleted")

    b_modified = _get_list(cat_b, "modified_exports")
    b_new = _get_list(cat_b, "new_exports")
    b_deleted = _get_list(cat_b, "deleted_exports")
    b_moved = _get_list(cat_b, "moved_exports")

    c_renamed_files = _get_list(cat_c, "renamed_files")
    c_renamed_exports = _get_list(cat_c, "renamed_exports")

    d_lists = {key: list(dict.fromkeys(p for p in _get_list(cat_d, key) if isinstance(p, str))) for key in D_KEYS}
    d = {key: len(paths) for key, paths in d_lists.items()}

    counts = {
        "files_changed": len(a_modified),
        "files_added": len(a_added),
        "files_deleted": len(a_deleted),
        "files_moved": len(c_renamed_files),
        "exports_modified": len(b_modified),
        "exports_new": len(b_new),
        "exports_deleted": len(b_deleted),
        "exports_renamed": len(c_renamed_exports),
        "exports_moved": len(b_moved),
        **d,
    }

    per_file = _build_per_file(
        a_modified=a_modified,
        a_added=a_added,
        a_deleted=a_deleted,
        c_renamed_files=c_renamed_files,
        c_renamed_exports=c_renamed_exports,
        b_modified=b_modified,
        b_new=b_new,
        b_deleted=b_deleted,
        b_moved=b_moved,
    )

    total_export_changes = (
        counts["exports_modified"]
        + counts["exports_new"]
        + counts["exports_deleted"]
        + counts["exports_renamed"]
        + counts["exports_moved"]
    )

    no_changes = (
        sum(counts.values()) == 0  # every count is zero
    )

    return {
        "no_changes": no_changes,
        "degraded_mode": bool(payload.get("degraded_mode")),
        "counts": counts,
        "total_export_changes": total_export_changes,
        "per_file": per_file,
        "category_d": d_lists,
        # what classify decided for a run that writes no version; a run that writes one records its commit anyway
        **({"record_commit": payload["record_commit"]} if no_changes and payload.get("record_commit") else {}),
    }


# The fix for a helper beside this script that is missing, broken or out of date: `bmad setup skf`
# installs every file of the module root, _bmad/skf/scripts/, again.
SETUP_REMEDY = "ask the bmad skill to run bmad setup skf from the project root"

# Category D's lists, in the order build counts them.
D_KEYS = ("scripts_modified", "scripts_added", "scripts_deleted", "assets_modified", "assets_added",
          "assets_deleted", "docs_modified", "docs_deleted")
FILE_TYPES = ("script", "asset", "doc")
_FILE_TYPE_OF_FOLDER = {"scripts": "script", "assets": "asset", "docs": "doc"}


def _file_type(row: dict) -> str:
    """A file_entries[] row's file_type, else the one its file_name's first folder names, else asset."""
    kind = row.get("file_type")
    if kind in FILE_TYPES:
        return kind
    name = row.get("file_name")
    folder = name.strip().replace("\\", "/").split("/", 1)[0] if isinstance(name, str) else ""
    return _FILE_TYPE_OF_FOLDER.get(folder, "asset")


def category_d_from_files(compare: dict | None, new_files: dict | None, provenance: dict | None) -> dict:
    """Category D's lists from skf-hash-content.py compare's rows, each typed by the file_entries[] row of its
    source_file in `provenance`, and from skf-new-file-diff.py's new files, by kind. Raises ValueError."""
    rows = (provenance or {}).get("file_entries") or []
    if not isinstance(rows, list):
        raise ValueError("provenance `file_entries` must be an array")
    types: dict[str, str] = {}
    for row in rows:
        if isinstance(row, dict) and _norm_path(row.get("source_file")):
            types.setdefault(_norm_path(row["source_file"]), _file_type(row))
    lists: dict[str, list] = {key: [] for key in D_KEYS}
    changes = {"MODIFIED_FILE": "modified", "DELETED_FILE": "deleted"}
    for row in _get_list(compare or {}, "comparisons"):
        if not isinstance(row, dict) or row.get("classification") not in changes:
            continue
        path = _norm_path(row.get("source_file"))
        if path:
            lists[f"{types.get(path, 'asset')}s_{changes[row['classification']]}"].append(path)
    for item in _get_list(new_files or {}, "new_files"):
        if isinstance(item, dict) and item.get("kind") in ("script", "asset") and _norm_path(item.get("source_file")):
            lists[f"{item['kind']}s_added"].append(_norm_path(item["source_file"]))
    return lists


def _build_per_file(
    *,
    a_modified: list,
    a_added: list,
    a_deleted: list,
    c_renamed_files: list,
    c_renamed_exports: list,
    b_modified: list,
    b_new: list,
    b_deleted: list,
    b_moved: list,
) -> list[dict]:
    """Group exports under their owning file path. Preserves stable ordering:
    MODIFIED files first, then ADDED, then DELETED, then MOVED. Files within
    each status sorted alphabetically by path."""
    exports_by_file: dict[str, list[dict]] = {}

    def _record(entry: dict, change_type: str) -> None:
        path = entry.get("file")
        if not path:
            return
        change = {
            "name": entry.get("name"),
            "change_type": change_type,
            "old_line": entry.get("old_line"),
            "new_line": entry.get("new_line") or entry.get("line"),
        }
        if entry.get("old_file"):
            change["old_file"] = entry["old_file"]  # a move across files: a MOVED_EXPORT, or a MODIFIED_EXPORT
        if change_type == "RENAMED_EXPORT":
            change.update(old_name=entry.get("old_name"), modified=entry.get("modified", True) is True)
            if entry.get("rule"):
                change["rule"] = entry["rule"]
        exports_by_file.setdefault(path, []).append(change)

    for e in b_modified:
        _record(e, "MODIFIED_EXPORT")
    for e in b_new:
        _record(e, "NEW_EXPORT")
    for e in b_deleted:
        _record(e, "DELETED_EXPORT")
    for e in b_moved:
        _record(e, "MOVED_EXPORT")
    for e in c_renamed_exports:
        if isinstance(e, dict) and "new_line" in e:
            _record({**e, "name": e.get("new_name")}, "RENAMED_EXPORT")

    out: list[dict] = []

    for path in sorted(a_modified):
        out.append({
            "file_path": path,
            "status": "MODIFIED",
            "exports_affected": exports_by_file.get(path, []),
        })

    for path in sorted(a_added):
        out.append({
            "file_path": path,
            "status": "ADDED",
            "exports_affected": exports_by_file.get(path, []),
        })

    for path in sorted(a_deleted):
        out.append({
            "file_path": path,
            "status": "DELETED",
            "exports_affected": exports_by_file.get(path, []),
        })

    # MOVED entries from Category C: emit one record per move with the new path
    for move in sorted(c_renamed_files, key=lambda m: m.get("new_path") or ""):
        new_path = move.get("new_path")
        if new_path is None:
            continue
        out.append({
            "file_path": new_path,
            "status": "MOVED",
            "old_path": move.get("old_path"),
            **({"same_content": True} if move.get("same_content") is True else {}),
            "exports_affected": exports_by_file.get(new_path, []),
        })

    return out


# --------------------------------------------------------------------------
# Deletion ratio (§2.2)
# --------------------------------------------------------------------------


def compute_deletion_ratio(payload: dict, provenance: dict) -> dict:
    """Compute the §2.2 deletion-ratio trigger envelope.

    Skip conditions (per the §2.2 prose):
      - update_mode == "gap-driven"
      - degraded_mode is True
      - provenance has zero entries (denominator would be zero)
    """
    if payload.get("update_mode") == "gap-driven":
        return _ratio_skip(skip_reason="gap-driven")
    if payload.get("degraded_mode"):
        return _ratio_skip(skip_reason="degraded-mode")

    entries = provenance.get("entries", [])
    if not isinstance(entries, list):
        raise ValueError("provenance `entries` must be an array")
    total = len(entries)
    if total == 0:
        return _ratio_skip(skip_reason="zero-provenance-exports")

    # Count exports under category A deleted files (via provenance lookup)
    by_source: dict[str, int] = {}
    for entry in entries:
        sf = entry.get("source_file")
        if isinstance(sf, str):
            by_source[sf] = by_source.get(sf, 0) + 1

    cat_a = payload.get("category_a", {}) or {}
    deleted_files = _get_list(cat_a, "deleted")
    deleted_in_files = sum(by_source.get(p, 0) for p in deleted_files)

    cat_b = payload.get("category_b", {}) or {}
    deleted_exports = len(_get_list(cat_b, "deleted_exports"))

    deleted_export_count = deleted_in_files + deleted_exports
    ratio = deleted_export_count / total

    cat_c = payload.get("category_c", {}) or {}
    renamed_or_moved = (
        len(_get_list(cat_c, "renamed_files"))
        + len(_get_list(cat_b, "moved_exports"))
        + len(_get_list(cat_c, "renamed_exports"))
    )

    return {
        "skip_reason": None,
        "deleted_export_count": deleted_export_count,
        "total_provenance_exports": total,
        "deletion_ratio": ratio,
        "deleted_file_count": len(deleted_files),
        "added_in_scope_count": len(_get_list(cat_a, "added")),
        "renamed_or_moved_count": renamed_or_moved,
        "should_trigger": ratio >= 0.50,
    }


def _ratio_skip(*, skip_reason: str) -> dict:
    return {
        "skip_reason": skip_reason,
        "deleted_export_count": 0,
        "total_provenance_exports": 0,
        "deletion_ratio": 0.0,
        "deleted_file_count": 0,
        "added_in_scope_count": 0,
        "renamed_or_moved_count": 0,
        "should_trigger": False,
    }


# --------------------------------------------------------------------------
# Shared readers (rename-candidates and apply)
# --------------------------------------------------------------------------


def _norm_path(path: object) -> str | None:
    """A file path compared as structural-diff compares it: `/` separators, no leading `./`."""
    if not isinstance(path, str) or not path.strip():
        return None
    text = path.strip().replace("\\", "/")
    while text.startswith("./"):
        text = text[2:]
    return text


def _load_json_file(path: Path, what: str):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValueError(f"cannot read {what} {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"{what} {path} is not valid JSON: {exc}") from exc


def _exports_of(doc, what: str) -> list[dict]:
    """The export records of an extraction or export-details file ({"exports": [...]})."""
    if doc is None:
        return []
    if not isinstance(doc, dict) or not isinstance(doc.get("exports"), list):
        raise ValueError(f"{what} has no `exports` array: is it the helper's output?")
    return [e for e in doc["exports"] if isinstance(e, dict)]


def _entries_of(provenance) -> list[dict]:
    if provenance is None:
        return []
    if not isinstance(provenance, dict):
        raise ValueError("the provenance map must be a JSON object")
    entries = provenance.get("entries", [])
    if not isinstance(entries, list):
        raise ValueError("provenance `entries` must be an array")
    return [e for e in entries if isinstance(e, dict)]


def _params(value) -> tuple | None:
    """A parameter list compared by its text, whitespace removed."""
    if value is None:
        return None
    if not isinstance(value, list):
        return (str(value),)
    out = []
    for item in value:
        if isinstance(item, dict):
            name, kind = item.get("name"), item.get("type")
            item = f"{name}: {kind}" if kind else str(name)
        out.append("".join(str(item).split()))
    return tuple(out)


# the key that marks an entry with a field SKF does not write while `apply` works: a rewrite keeps the mark, so an entry
# without one at the end went. No map is written with it, and none can hold it, as it is no string
_OWN = object()


def _mark_own(entries: list[dict]) -> list[str]:
    """Mark each entry that holds a field of someone's own (a note, `deprecated`; an empty one says nothing, and a quote
    or a description of a documentation page is SKF's). Returns what a warning says of each, in the order of the marks."""
    said = []
    for entry in entries:
        of_a_page = "://" in (_file_of(entry) or "") or _tier(entry.get("confidence")) == "T3"
        written = (*_ENTRY_KEYS, "internal", *(("quote", "description") if of_a_page else ()))
        own = [key for key, value in entry.items() if key not in written and value not in (None, "", [], {})]
        if own:
            entry[_OWN] = len(said)
            said.append(f"{_name_of(entry) or '(no name)'} "
                        + (f"in {_file_of(entry)} ({', '.join(own)})" if _file_of(entry) else f"(no file; {', '.join(own)})"))
    return said


def _own_lost(entries: list[dict], said: list[str]) -> list[str]:
    """What `said` holds of the entries that are gone; the marks go."""
    kept = {entry.pop(_OWN, None) for entry in entries}
    return [each for mark, each in enumerate(said) if mark not in kept]


def _as_extracted(entry: dict) -> dict:
    """The entry as the recipe runner's record wrote it: its extracted_signature's params and return_type (a null one
    removed) in place of the ones merge read by eye, and without that key. The entry itself when it has none."""
    read = entry.get(EXTRACTED)
    if not isinstance(read, dict):
        return entry
    parts = {part: read.get(part) for part in ("params", "return_type")}
    return {k: v for k, v in {**entry, **parts}.items() if k != EXTRACTED and (k not in parts or v is not None)}


def _signature(record: dict, legacy: bool = False) -> tuple:
    """(export_type, params, return_type) of an export record, the parts a signature compares. With legacy (a map
    older than skf-structural-diff.py's SIGNATURE_FORMAT), both in the older shape its legacy_shape gives, so an
    export the map holds compares with today's runner record of it."""
    record = _as_extracted(record)
    kind = record.get("export_type", record.get("type"))
    params = _params(record.get("params", record.get("parameters")))
    ret = record.get("return_type")
    if legacy:
        params, ret = _structural_diff().legacy_shape(params, ret, record.get("language"), _file_of(record))
    return (kind if isinstance(kind, str) else None, params,
            "".join(ret.split()) if isinstance(ret, str) else None)


_DIFF = None


def _structural_diff():
    """skf-structural-diff.py, loaded once from this folder: its rule for a map written before its signature
    format, so Category B's diff and Category C's pairing read an older map alike."""
    global _DIFF
    if _DIFF is None:
        path = Path(__file__).resolve().parent / "skf-structural-diff.py"
        spec = importlib.util.spec_from_file_location("skf_structural_diff", path)
        if spec is None or spec.loader is None:
            raise ImportError(f"cannot load {path}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _DIFF = module
    return _DIFF


def _name_of(record: dict) -> str | None:
    name = record.get("export_name", record.get("name"))
    return name if isinstance(name, str) and name else None


def _file_of(record: dict) -> str | None:
    return _norm_path(record.get("source_file", record.get("file", record.get("file_path"))))


_INVENTORY = None


def _inventory():
    """skf-extraction-inventory.py, loaded once from this folder: its typed_param and its public-surface rule, so
    create-skill and update-skill write one parameter form and keep one public surface."""
    global _INVENTORY
    if _INVENTORY is None:
        path = Path(__file__).resolve().parent / "skf-extraction-inventory.py"
        spec = importlib.util.spec_from_file_location("skf_extraction_inventory", path)
        if spec is None or spec.loader is None:
            raise ImportError(f"cannot load {path}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _INVENTORY = module
    return _INVENTORY


def public_surface(extraction: object) -> tuple[object | None, str | None]:
    """skf-extraction-inventory.py's public_surface over the recipe runner's output (see "Records" in the module
    docstring): (the public surface, None) for a public-api run, (None, why) when its surface cannot be read, and
    (None, None) for any other scope type. An input that is no object (a gap-driven or docs-only run gives none)
    is (None, None) without loading the inventory helper."""
    if not isinstance(extraction, dict):
        return None, None
    return _inventory().public_surface(extraction)


# --------------------------------------------------------------------------
# Rename candidates (update-skill detect-changes Category C)
# --------------------------------------------------------------------------


RENAME_SIMILARITY = 0.80  # content similarity above this is a rename (fixed)
SIZE_TOLERANCE = 0.20     # Quick tier: the added file's size within 20% of the deleted one's
NAME_OVERLAP = 0.70       # Quick tier: shared export names above 70%
TIERS = ("Quick", "Forge", "Forge+", "Deep")


def _git_size(source_root: Path, commit: str, path: str) -> int | None:
    """The size of `path` at `commit` (git cat-file -s), or None when git cannot tell."""
    try:
        proc = subprocess.run(["git", "-C", str(source_root), "cat-file", "-s", f"{commit}:{path}"],
                              capture_output=True, text=True, timeout=30, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    try:
        return int(proc.stdout.strip())
    except ValueError:
        return None


def _file_size(source_root: Path | None, path: str) -> int | None:
    if source_root is None:
        return None
    try:
        return (source_root / path).stat().st_size
    except OSError:
        return None


def _best_pairs(candidates: list[tuple]) -> list[tuple]:
    """Each side's best match only: (score, left, right, rule) tuples, highest score first.

    A pair is kept when neither side is taken yet and no other candidate of
    either side ties its score, so a tie pairs neither.
    """
    out, used_left, used_right = [], set(), set()
    ordered = sorted(candidates, key=lambda c: (-c[0], c[1], c[2]))
    for score, left, right, rule in ordered:
        if left in used_left or right in used_right:
            continue
        rivals = [c for c in ordered if c[0] == score and (c[1] == left) != (c[2] == right)
                  and c[1] not in used_left and c[2] not in used_right]
        if rivals:
            used_left.add(left)
            used_right.add(right)
            for c in rivals:
                used_left.add(c[1])
                used_right.add(c[2])
            continue
        used_left.add(left)
        used_right.add(right)
        out.append((score, left, right, rule))
    return out


# the export_type words of what a class or an object holds: its dotted name gives the owner, never a module path
_MEMBER_TYPE_RE = re.compile(r"method|property|accessor|getter|setter|field|attribute|member|constructor")


def _holds_members(source_root: Path | None, file: str, name: str, cache) -> bool:
    """True when `file` declares `name` at its top level as anything but a Python function: the class or the object a
    default export names, say, which the recipe runner does not report under that name."""
    line = _verifier().declared_line(file, name, source_root, cache=cache, module_fallback=False) if source_root else None
    return line is not None and not re.match(
        r"(?:async\s+)?def\s", cache.lines(source_root.joinpath(*file.split("/")))[line - 1])


def _module_path_pairs(removed: list[dict], added: list[dict], provenance: dict, new_by_file: dict[str, dict[str, dict]],
                       source_root: Path | None, moved_to: str | None = None) -> list[tuple[dict, dict]]:
    """(removed, added) for each entry the map names with its module path (`ops.text.Splitter`) whose file the run
    reads it in under its plain name (`Splitter`): one export, so a rename at every tier. The names are the ones the
    verifier's `unprefixed` gives, in the same file, and nothing looser pairs here. No pair when two entries of the
    file reach the plain name, when the entry is a module or a member (`Foo.bar`, a method), or when the name before
    the plain one is another export or declaration of the file, which may own it (a class `Foo` in `Foo.ts`). A Python
    function owns nothing: `cli.drop` is `drop` beside a `def cli()` in `cli.py`. The file is read at `moved_to` when
    it moved there: both sides then name its old path, which the map's names follow."""
    dotted = [old for old in removed if "." in old["_key"][0]]
    verifier = _verifier() if dotted and added else None
    if verifier is None:
        return []

    def kind(record: dict) -> str:
        return str(record.get("export_type", record.get("type"))).strip().lower()

    fresh = {new["_key"]: new for new in added}
    reached: dict[tuple, int] = {}  # (name, file) -> how many entries of the file have that name, in full or less a path
    for entry in _entries_of(provenance):
        name, path = _name_of(entry), _file_of(entry)
        if name and path and kind(entry) not in verifier.NO_DEFINITION_EXPORT_TYPES:
            for form in set(verifier.unprefixed(name, path)):
                reached[(form, path)] = reached.get((form, path), 0) + 1
    pairs, cache = [], verifier.SourceCache()
    for old in dotted:
        name, path = old["_key"]
        plain = [form for form in verifier.unprefixed(name, path)[1:] if (form, path) in fresh]
        if len(plain) != 1 or reached.get((plain[0], path)) != 1 \
                or kind(old) in verifier.NO_DEFINITION_EXPORT_TYPES or _MEMBER_TYPE_RE.search(kind(old)):
            continue
        owner = name[:-len(plain[0]) - 1].rsplit(".", 1)[-1]
        today = new_by_file.get(path, {}).get(owner)
        owns_nothing = verifier.NO_DEFINITION_EXPORT_TYPES | (
            {"function"} if Path(path).suffix in verifier.PYTHON_EXTENSIONS else set())
        if owner != plain[0] and (kind(today) not in owns_nothing if today is not None else
                                  (owner, path) in reached or _holds_members(source_root, moved_to or path, owner, cache)):
            continue
        pairs.append((old, fresh[(plain[0], path)]))
    return pairs


def _module_path_renames(pairs: list[tuple[dict, dict]], provenance: dict) -> list[dict]:
    """The renamed_exports items of _module_path_pairs' pairs, each with its two lines and whether the export changed
    as well, by the rule Category B has for any other export: skf-structural-diff.py over the two under one name."""
    old_side = [{**{k: v for k, v in old.items() if k not in ("_key", "name")}, "export_name": new["_key"][0]}
                for old, new in pairs]
    compared = category_b_from_diff(_structural_diff().diff_inventories(
        old_side, [{k: v for k, v in new.items() if k != "_key"} for _old, new in pairs],
        signature_format=provenance.get("signature_format"))) if pairs else {"modified_exports": []}
    modified = {(item["name"], item["file"]) for item in compared["modified_exports"]}
    return [{"old_name": old["_key"][0], "new_name": new["_key"][0], "file": new["_key"][1],
             "old_line": _line_of(old.get("line", old.get("source_line"))),
             "new_line": _line_of(new.get("line", new.get("source_line"))),
             "modified": new["_key"] in modified} for old, new in pairs]


def _name_likeness(old: str, new: str) -> float:
    return difflib.SequenceMatcher(None, old, new).ratio()


def rename_candidates(category_a_doc: dict, diff: dict | None, provenance: dict, extraction: dict | None,
                      details: dict | None, tier: str, *, source_root: Path | None = None,
                      sizes_commit: str | None = None) -> dict:
    """Category C by the fixed rules of the module docstring."""
    if tier not in TIERS:
        raise ValueError(f"--tier must be one of {', '.join(TIERS)}, got {tier!r}")
    forge = tier != "Quick"
    legacy = forge and _structural_diff().legacy_signatures(
        provenance.get("signature_format") if isinstance(provenance, dict) else None)
    moves = [m for m in _get_list(category_a_doc, "moved_files") if isinstance(m, dict)]
    moved_old = {_norm_path(m.get("old_path")) for m in moves}
    moved_new = {_norm_path(m.get("new_path")) for m in moves}
    deleted = sorted({p for p in map(_norm_path, _get_list(category_a_doc, "category_a", "deleted"))
                      if p and p not in moved_old})
    added = sorted({p for p in map(_norm_path, _get_list(category_a_doc, "category_a", "added"))
                    if p and p not in moved_new})

    old_by_file: dict[str, dict[str, dict]] = {}
    for entry in _entries_of(provenance):
        name, path = _name_of(entry), _file_of(entry)
        if name and path:
            old_by_file.setdefault(path, {}).setdefault(name, entry)
    new_by_file: dict[str, dict[str, dict]] = {}
    for record in _exports_of(extraction, "--extraction file") + _exports_of(details, "--export-details file"):
        name, path = _name_of(record), _file_of(record)
        if name and path:
            merged = new_by_file.setdefault(path, {}).setdefault(name, {})
            for key, value in record.items():
                if merged.get(key) is None:
                    merged[key] = value

    file_candidates = []
    for old in deleted:
        old_exports = old_by_file.get(old, {})
        for new in added:
            new_exports = new_by_file.get(new, {})
            if not old_exports or not new_exports:
                continue
            if forge:
                matched = sum(1 for name, e in old_exports.items()
                              if name in new_exports
                              and _signature(e, legacy) == _signature(new_exports[name], legacy))
                score = matched / max(len(old_exports), len(new_exports))
                if score > RENAME_SIMILARITY:
                    file_candidates.append((round(score, 4), old, new, "signatures"))
                continue
            names_old, names_new = set(old_exports), set(new_exports)
            overlap = len(names_old & names_new) / len(names_old | names_new)
            if overlap <= NAME_OVERLAP:
                continue
            old_size = _git_size(source_root, sizes_commit, old) if (source_root and sizes_commit) else None
            new_size = _file_size(source_root, new)
            if old_size is not None:
                if new_size is None or max(old_size, new_size) == 0:
                    continue
                if min(old_size, new_size) / max(old_size, new_size) < 1 - SIZE_TOLERANCE:
                    continue
                rule = "size-and-names"
            else:
                rule = "names (size not checked)"
            file_candidates.append((round(overlap, 4), old, new, rule))
    file_pairs = _best_pairs(file_candidates)
    paired_old = {p[1] for p in file_pairs}
    paired_new = {p[2] for p in file_pairs}

    removed = []
    for item in _get_list(diff or {}, "removed"):
        if isinstance(item, dict) and _name_of(item) and _file_of(item):
            name, path = _name_of(item), _file_of(item)
            removed.append({**old_by_file.get(path, {}).get(name, {}), **{k: v for k, v in item.items()
                                                                         if v is not None},
                            "_key": (name, path)})
    candidates_new = []
    for item in _get_list(diff or {}, "added"):
        if isinstance(item, dict) and _name_of(item) and _file_of(item):
            name, path = _name_of(item), _file_of(item)
            candidates_new.append({**new_by_file.get(path, {}).get(name, {}),
                                   **{k: v for k, v in item.items() if v is not None}, "_key": (name, path)})
    by_path = _module_path_pairs(removed, candidates_new, provenance, new_by_file, source_root)
    taken_old, taken_new = ({pair[side]["_key"] for pair in by_path} for side in (0, 1))
    seen_new = {c["_key"] for c in candidates_new}
    for path in added:
        if path in paired_new:
            continue
        for name, record in new_by_file.get(path, {}).items():
            if (name, path) not in seen_new:
                candidates_new.append({**record, "_key": (name, path)})

    export_candidates = []
    for old in removed:
        old_sig = _signature(old, legacy)
        for new in candidates_new:
            if old["_key"][0] == new["_key"][0]:
                continue
            new_sig = _signature(new, legacy)
            if forge:
                if old_sig[1] is None and old_sig[2] is None:
                    continue
                if old_sig == new_sig:
                    export_candidates.append((1.0, old["_key"], new["_key"], "signature-equal"))
                continue
            if old_sig[0] and new_sig[0] and old_sig[0] != new_sig[0]:
                continue
            ratio = _name_likeness(old["_key"][0], new["_key"][0])
            if ratio > RENAME_SIMILARITY:
                export_candidates.append((round(ratio, 4), old["_key"], new["_key"], "name-similarity"))
    # taken out once the ties are judged: what stands beside a module path pair is no surer a rename for it
    export_pairs = [p for p in _best_pairs(export_candidates) if p[1] not in taken_old and p[2] not in taken_new]

    renamed_exports = _module_path_renames(by_path, provenance)
    old_at, new_at = ({r["_key"]: _line_of(r.get("line", r.get("source_line"))) for r in records}
                      for records in (removed, candidates_new))
    came = {name for name, _path in new_at}
    for _score, (old_name, old_file), (new_name, new_file), rule in export_pairs:
        item = {"old_name": old_name, "new_name": new_name, "file": new_file}
        if old_file != new_file:
            item["old_file"] = old_file
        if old_name not in came:  # else it only moved to another file, and is no rename to tell merge of
            item.update(rule=rule, old_line=old_at[old_name, old_file], new_line=new_at[new_name, new_file])
        renamed_exports.append(item)
    export_pairs = [(1.0, old["_key"], new["_key"], "module-path") for old, new in by_path] + export_pairs
    paired_removed = {p[1] for p in export_pairs}
    paired_added = {p[2] for p in export_pairs}
    return {
        "category_c": {
            "renamed_files": [{"old_path": old, "new_path": new} for _s, old, new, _r in file_pairs],
            "renamed_exports": renamed_exports,
        },
        "evidence": {
            "files": [{"old_path": old, "new_path": new, "rule": rule, "similarity": score}
                      for score, old, new, rule in file_pairs],
            "exports": [{"old_name": o[0], "new_name": n[0], "file": n[1], "rule": rule, "similarity": score}
                        for score, o, n, rule in export_pairs],
        },
        "unpaired": {
            "deleted_files": [p for p in deleted if p not in paired_old],
            "added_files": [p for p in added if p not in paired_new],
            "removed_exports": [{"name": r["_key"][0], "file": r["_key"][1]} for r in removed
                                if r["_key"] not in paired_removed],
            "added_exports": [{"name": c["_key"][0], "file": c["_key"][1]} for c in candidates_new
                              if c["_key"] not in paired_added],
        },
        "tier": tier,
    }


# --------------------------------------------------------------------------
# Apply (update-skill write.md §3)
# --------------------------------------------------------------------------


UPDATE_TYPES = ("incremental", "gap-driven", "full")
NON_BLOCKING = ("medium", "low", "info")
EXIT_REFUSED = 3
REPLACE_WAIT_SECONDS = 5.0  # how long a Windows rename onto a file held open is retried
# The update block apply sets at the top level of the map, in this order.
UPDATE_BLOCK_KEYS = ("last_update", "update_type", "test_report_run_id", "files_changed", "exports_affected",
                     "confidence_tier", "manual_sections_preserved")
# The parts of a signature a gap-driven repair writes from a verification record, else from merge's records.
SIGNATURE_PARTS = ("export_type", "params", "return_type")
# An entry's key for the {params, return_type} the recipe runner read at its line, beside the ones a gap-driven repair
# took from merge's reading of the source; skf-structural-diff.py compares that. Gone once a record signs the entry.
EXTRACTED = "extracted_signature"


def _labels(method: object, node: object) -> dict:
    """The confidence labels an extraction method implies (create-skill's entry contract)."""
    if method in ("ast-grep", "ast_bridge"):
        return {"confidence": "T1", "extraction_method": "ast-grep", "ast_node_type": node,
                "signature_source": "T1"}
    return {"confidence": "T1-low", "extraction_method": "source-read", "ast_node_type": None,
            "signature_source": "T1-low"}


def _line_of(value: object) -> int | None:
    """A line number from an int, a digit string or a `file:line` / `file:start-end` location."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        tail = value.rsplit(":", 1)[-1].split("-", 1)[0].strip()
        if tail.isdigit():
            return int(tail)
    return None


def _location(value: object) -> tuple[str | None, int | None]:
    """(file, line) of a `file:line` string or a {file, line} object."""
    if isinstance(value, dict):
        return _norm_path(value.get("file") or value.get("source_file")), _line_of(
            value.get("line", value.get("source_line")))
    if isinstance(value, str) and ":" in value:
        path, _, rest = value.rpartition(":")
        return _norm_path(path), _line_of(rest)
    return None, None


class _Fresh:
    """The fresh records of one run, looked up by export name and file."""

    def __init__(self, worker_files: list, extraction: dict | None, details: dict | None):
        self.runner = {}
        self.details = {}
        self.worker = {}
        self.surface, self.surface_problem = public_surface(extraction)
        for record in _exports_of(extraction, "--extraction file"):
            key = (_name_of(record), _file_of(record))
            if all(key):
                self.runner.setdefault(key, record)
        for record in _exports_of(details, "--export-details file"):
            key = (_name_of(record), _file_of(record))
            if all(key):
                self.details.setdefault(key, record)
        for block in worker_files:
            if not isinstance(block, dict):
                continue
            path = _norm_path(block.get("file_path"))
            for record in block.get("exports") or []:
                if isinstance(record, dict) and _name_of(record) and path:
                    self.worker.setdefault((_name_of(record), path), record)

    def keys_of(self, path: str) -> list[tuple]:
        keys = {k for source in (self.runner, self.details, self.worker) for k in source if k[1] == path}
        return sorted(keys)

    def all_keys(self) -> list[tuple]:
        return sorted({k for source in (self.runner, self.details, self.worker) for k in source})

    def public(self, name: str, path: str) -> bool | None:
        """The `public` mark `records` gave the export, else the public-surface rule over --extraction; None when
        neither marks it."""
        mark = (self.worker.get((name, path)) or {}).get("public")
        if isinstance(mark, bool):
            return mark
        if self.surface is None:
            return None
        record = self.runner.get((name, path)) or self.details.get((name, path)) or {}
        return self.surface.public(name, path, record.get("language"))

    def record(self, name: str, path: str) -> dict | None:
        """The entry fields of an export's fresh record, or None when no source holds it."""
        key = (name, path)
        runner, detail, worker = self.runner.get(key), self.details.get(key), self.worker.get(key)
        if runner is None and detail is None and worker is None:
            return None
        sources = [r for r in (runner, detail, worker) if r is not None]

        def first(*fields):
            for record in sources:
                for field in fields:
                    value = record.get(field)
                    if value is not None:
                        return value
            return None

        line = None
        for record in sources:
            line = _line_of(record.get("source_line"))
            if line is None and record is worker:
                line = _line_of(record.get("location"))
            if line is not None:
                break
        method = first("extraction_method")
        node = first("ast_node_type") if method in ("ast-grep", "ast_bridge") else None
        params = None
        for record in (detail, worker, runner):
            if record is None:
                continue
            value = record.get("params", record.get("parameters"))
            if value is not None:
                params = value
                break
        return {
            "export_name": name,
            "export_type": first("export_type", "type"),
            "params": params,
            "return_type": first("return_type"),
            "async": True if any(record.get("async") is True for record in sources) else None,
            "source_file": path,
            "source_line": line,
            **_labels(method, node),
        }

    def async_drop(self, name: str, path: str) -> tuple:
        """("async",) when the runner holds the export, which reads `async` from its declaration, so a rewrite
        drops an `async` key the fresh record does not give; else () and the entry keeps the one it has."""
        return ("async",) if self.runner.get((name, path)) is not None else ()

    def still_reads(self, entry: dict, name: str, path: str) -> bool:
        """Whether the export's record still reads the extracted_signature the entry holds, so its by-eye signature
        stays. A part that key holds as null is no difference while the runner reads none, whatever a worker read."""
        kept, record, runner = entry.get(EXTRACTED), self.record(name, path), self.runner.get((name, path)) or {}
        if not isinstance(kept, dict) or record is None:
            return False
        unread = {part: None for part in ("params", "return_type")
                  if kept.get(part) is None and runner.get(part) is None}
        return _signature({**record, **unread})[1:] == _signature(kept)[1:]


def _unsigned(record: dict) -> dict:
    """The record without its signature: the entry it rewrites keeps its own, by-eye one."""
    return {k: v for k, v in record.items() if k not in ("params", "return_type", "signature_source")}


def _without_none(fields: dict, keep: tuple = ()) -> dict:
    return {k: v for k, v in fields.items() if v is not None or k in keep}


# a provenance entry's keys, in create-skill's order
_ENTRY_KEYS = ("export_name", "reexported_as", "export_type", "source_library", "params", "return_type", EXTRACTED,
               "async", "source_file", "source_line", "confidence", "extraction_method", "ast_node_type", "signature_source")
# the keys of a docs-only record that apply reads or sets: every other key the record gives goes onto its entry
_DOCS_RECORD_KEYS = frozenset(("name", "export_name", "type", "export_type", "params", "parameters", "return_type",
                               "url", "source_file", "source_library", "confidence", "signature_source"))


def _signature_source(entry: dict, record: dict) -> str | None:
    """The signature_source an entry takes from a record that may lack its signature: the record's when that holds each
    part the entry does, else None, which leaves the entry its own, or T1-low when it has none the update knows: what
    it keeps was read by eye, and the backfill would derive T1 from the ast-grep label set beside it."""
    if all(record.get(part) is not None for part in ("params", "return_type") if entry.get(part) is not None):
        return record["signature_source"]
    return "T1-low" if _tier(entry.get("signature_source")) is None else None


def _new_entry(fields: dict, library: str) -> dict:
    """An entry in create-skill's key order, from the fields a record gives."""
    merged = {**fields, "source_library": fields.get("source_library") or library}
    out = {k: merged[k] for k in _ENTRY_KEYS if k in merged and (merged[k] is not None or k == "ast_node_type")}
    return out


def _rewrite(entry: dict, fields: dict, drop: tuple = ()) -> dict:
    """The entry with `fields` set in place and the keys `drop` names removed; keys the update does not set keep
    their values."""
    out = {k: v for k, v in entry.items() if k not in drop}
    for key, value in fields.items():
        if value is None and key not in ("ast_node_type",):
            continue
        out[key] = value
    return out


def _sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return "sha256:" + digest.hexdigest()


class _Map:
    """The provenance map being rewritten, with what changed."""

    def __init__(self, provenance: dict | None, skill_name: str):
        self.doc = json.loads(json.dumps(provenance)) if provenance is not None else {
            "provenance_version": "2.0", "signature_format": 2, "skill_name": skill_name, "skill_type": "single",
            "entries": []}
        if not isinstance(self.doc.get("entries"), list):
            raise ValueError("provenance `entries` must be an array")
        # the map's libraries in entry order, and each file's, as the map stood before the run (#808)
        self.libraries: list[str] = []
        self.libraries_by_file: dict[str, set[str]] = {}
        for entry in self.doc["entries"]:
            library = entry.get("source_library") if isinstance(entry, dict) else None
            if not (isinstance(library, str) and library):
                continue
            if library not in self.libraries:
                self.libraries.append(library)
            if _file_of(entry):
                self.libraries_by_file.setdefault(_file_of(entry), set()).add(library)
        self.library = self.libraries[0] if self.libraries else skill_name
        # each folder's libraries (the entries under it, "" the root) and _library_at per path, built on first use
        self._libraries_under: dict[str, set[str]] | None = None
        self._library_of: dict[str, str | None] = {}
        # (name, file) of each new entry library_for gave the first library for want of a better one
        self.library_unresolved: list[tuple[str | None, str | None]] = []
        self.added: list[str] = []
        self.updated: list[str] = []
        self.removed: list[str] = []
        self.renamed: list[tuple[str, str]] = []  # (old name, new name)
        # gap-driven: the public name of each NEW_EXPORT the repair located public, whether its entry was added,
        # updated or left as the map held it (#1373)
        self.documented: list[str] = []
        self.touched_files: set[str] = set()

    def library_for(self, path: str | None, name: str | None = None, *, old: str | None = None) -> str:
        """The source_library of a new entry for `name` in `path` (the record of a MOVED file, or of an export
        whose change names an old_file, passes that old path as `old`, tried second). A map naming one library (or
        none: --skill-name) gives it; in one naming several, the library of the file, else of the nearest folder
        (see _library_at). With neither, or no path, the map's first library, and the entry goes to
        `library_unresolved` for the summary's warning."""
        if len(self.libraries) <= 1:
            return self.library
        for candidate in (path, old):
            library = self._library_at(_norm_path(candidate))
            if library is not None:
                return library
        self.library_unresolved.append((name, _norm_path(path) or _norm_path(old)))
        return self.library

    @staticmethod
    def _root_library(libraries: set[str]) -> str | None:
        """The one library of the set, or of several the one that is a path prefix of all the others (`storybook`
        beside `storybook/test`); None when no library is."""
        return next((library for library in sorted(libraries)
                     if all(other == library or other.startswith(library + "/") for other in libraries)), None)

    def _library_at(self, path: str | None) -> str | None:
        """The library the map's entries of `path` settle (see _root_library), else the one the entries under the
        nearest folder above it that holds entries settle; None when neither does. Memoized per path."""
        if not path:
            return None
        if path in self._library_of:
            return self._library_of[path]
        if self._libraries_under is None:
            self._libraries_under = {}
            for file, libraries in self.libraries_by_file.items():
                folders = file.split("/")[:-1]
                for depth in range(len(folders) + 1):
                    prefix = "/".join(folders[:depth]) + "/" if depth else ""
                    self._libraries_under.setdefault(prefix, set()).update(libraries)
        library = self._root_library(self.libraries_by_file.get(path, set()))
        if library is None:
            folders = path.split("/")[:-1]
            for depth in range(len(folders), -1, -1):
                under = self._libraries_under.get("/".join(folders[:depth]) + "/" if depth else "")
                if under:
                    library = self._root_library(under)
                    break
        self._library_of[path] = library
        return library

    def find(self, name: str, path: str | None, line: int | None = None, *, reexport: bool = False) -> int | None:
        """The index of the entry with this name (and file, and line when several share both); with `reexport`,
        when no entry has the name, of the entry whose reexported_as is the name (a gap names a renamed re-export
        by its public name)."""
        def hits_of(key) -> list[int]:
            return [i for i, e in enumerate(self.doc["entries"]) if isinstance(e, dict) and key(e) == name
                    and (path is None or _file_of(e) == path)]

        hits = hits_of(_name_of)
        if not hits and reexport:
            hits = hits_of(lambda e: e.get("reexported_as"))
        if len(hits) > 1 and line is not None:
            hits = [i for i in hits if _line_of(self.doc["entries"][i].get("source_line")) == line]
        return hits[0] if len(hits) == 1 else None

    def indexes_of(self, path: str) -> list[int]:
        return [i for i, e in enumerate(self.doc["entries"]) if isinstance(e, dict) and _file_of(e) == path]

    def add(self, entry: dict) -> None:
        self.doc["entries"].append(entry)
        self.added.append(entry["export_name"])
        if entry.get("source_file"):
            self.touched_files.add(_norm_path(entry["source_file"]))

    def update(self, index: int, fields: dict, drop: tuple = (), signed: bool = False) -> None:
        """Rewrite an entry; `signed` when `fields` gives its signature from a record, which ends a by-eye one."""
        before = self.doc["entries"][index]
        after = _rewrite(_as_extracted(before) if signed else before, fields, drop)
        if after != before:
            self.doc["entries"][index] = after
            self.updated.append(_name_of(after))
            if _name_of(before) and _name_of(after) and _name_of(before) != _name_of(after):
                self.renamed.append((_name_of(before), _name_of(after)))
            for path in (_file_of(before), _file_of(after)):
                if path:
                    self.touched_files.add(path)

    def remove(self, indexes: list[int]) -> None:
        for index in sorted(set(indexes), reverse=True):
            entry = self.doc["entries"].pop(index)
            self.removed.append(_name_of(entry))
            if _file_of(entry):
                self.touched_files.add(_file_of(entry))


def _move_unread(pmap: _Map, old: str | None, path: str, same_content: bool, fresh: _Fresh,
                 warnings: list[str], paired: set[str]) -> None:
    """Give each entry of the moved file `old` that no fresh record at `path` stands for its new path, when the
    content is the same: all the file declared is still there, at its line. Warn of each other one, which goes
    with the old path. A record stands for an entry under its name or re-export target, and for one of `paired`, the
    names whose entry a record under the plain name takes. With the same content one
    at the entry's own line does too, under the plain form of a name written with a module prefix or the base of a
    bookkeeping variant: at another line it is another declaration."""
    verifier = _verifier()
    for index in pmap.indexes_of(old) if old and verifier else []:
        entry = pmap.doc["entries"][index]
        name, public, line = _name_of(entry), entry.get("reexported_as"), _line_of(entry.get("source_line"))
        if not name or name in paired or fresh.record(name, path) \
                or isinstance(public, str) and fresh.record(public, path):
            continue
        forms = verifier.unprefixed(name, old)
        plain = [fresh.record(form, path) for form in (*forms, *map(verifier.fold_base, forms))]
        if not same_content:
            why = f"no extraction record of that name at {path}, where the update paired the file"
        elif any(record and line in (None, record["source_line"]) for record in plain):
            continue
        elif str(entry.get("export_type")).strip().lower() in verifier.NO_DEFINITION_EXPORT_TYPES \
                and "" in forms and "" not in verifier.unprefixed(name, path):
            why = "it names the module after its old path"
        else:
            pmap.update(index, {"source_file": path})
            continue
        warnings.append(f"provenance: {name} in {old}: {why}, entry removed")


def _apply_normal(pmap: _Map, manifest: dict | None, categories: dict | None, fresh: _Fresh,
                  warnings: list[str], not_public: list[dict], source_root: Path | None) -> tuple[int, int]:
    """Normal mode: the manifest's file and export changes. Returns (files, exports) for the update block; each
    name it leaves out as off a public-api skill's public surface goes to `not_public`."""
    per_file = [f for f in _get_list(manifest or {}, "per_file") if isinstance(f, dict)]
    # the names of the entries this run removes (a DELETED_EXPORT, a DELETED file's, a MOVED file's old path's):
    # one that comes back in another file is re-added whatever its mark, so no held export is lost
    removed: set[str] = set()
    for item in per_file:
        path = _norm_path(item.get("old_path") if item.get("status") == "MOVED" else item.get("file_path"))
        if item.get("status") in ("DELETED", "MOVED") and path:
            removed.update(_name_of(pmap.doc["entries"][i]) for i in pmap.indexes_of(path))
        removed.update(_name_of(c) for c in item.get("exports_affected") or []
                       if isinstance(c, dict) and c.get("change_type") == "DELETED_EXPORT")
    listed: set[tuple[str, str]] = set()

    def off_surface(name: str, path: str) -> bool:
        """True for a name the run would add that is off the public surface, which it lists."""
        if name in removed or fresh.public(name, path) is not False:
            return False
        if (name, path) not in listed:
            listed.add((name, path))
            not_public.append({"name": name, "file": path})
        return True

    def refresh(index: int | None, name: str, path: str, *, add: bool, old: str | None = None) -> None:
        record = fresh.record(name, path)
        if record is None:
            warnings.append(f"provenance: {name} in {path}: no extraction record, entry "
                            f"{'kept as it was' if index is not None else 'not added'}")
            return
        if index is None:
            if add and not off_surface(name, path):
                pmap.add(_new_entry(record, pmap.library_for(path, name, old=old)))
            return
        pmap.update(index, _without_none(record, keep=("ast_node_type",)), drop=fresh.async_drop(name, path),
                    signed=True)

    renames = [r for r in _get_list(categories or {}, "category_c", "renamed_exports") if isinstance(r, dict)]

    def renamed_from(rename: dict) -> int | None:
        return pmap.find(rename.get("old_name"), _norm_path(rename.get("old_file")) or _norm_path(rename.get("file")),
                         _line_of(rename.get("old_line")))

    # what a rename below gives its old entry to, so an ADDED or MOVED file adds no second one
    given = {(r.get("new_name"), _norm_path(r.get("file"))) for r in renames
             if r.get("rule") and renamed_from(r) is not None}
    for item in per_file:
        status, path = item.get("status"), _norm_path(item.get("file_path"))
        if not path:
            continue
        if status == "DELETED":
            pmap.remove(pmap.indexes_of(path))
            continue
        if status == "MOVED":
            old = _norm_path(item.get("old_path"))
            old_entries = {_name_of(pmap.doc["entries"][i]): pmap.doc["entries"][i]
                           for i in (pmap.indexes_of(old) if old else [])}
            same, records = item.get("same_content") is True, {key[0]: fresh.record(*key) for key in fresh.keys_of(path)}
            pairs = {was["_key"][0]: now["_key"][0] for was, now in _module_path_pairs(
                [{**entry, "_key": (name, old)} for name, entry in old_entries.items() if name and name not in records],
                [{**record, "_key": (name, old)} for name, record in records.items()],
                pmap.doc, {old: records}, source_root, path)
                     if not same or _line_of(was.get("source_line")) in (None, now["source_line"])}
            old_entries.update({plain: old_entries[name] for name, plain in pairs.items()})
            _move_unread(pmap, old, path, same, fresh, warnings, set(pairs))
            pmap.remove(pmap.indexes_of(old) if old else [])
            for name, key_path in fresh.keys_of(path):
                record = fresh.record(name, key_path)
                carried = old_entries.get(name)
                if carried is None and ((name, key_path) in given or off_surface(name, key_path)):
                    continue
                if carried and fresh.still_reads(carried, name, key_path):
                    record = _unsigned(record)  # the by-eye signature stays, as SKILL.md's does
                elif carried:
                    carried = _as_extracted(carried)
                    if name in pairs.values():
                        record = {**record, "signature_source": _signature_source(carried, record)}
                entry = _rewrite(carried, _without_none(record, keep=("ast_node_type",)),
                                 fresh.async_drop(name, key_path)) if carried \
                    else _new_entry(record, pmap.library_for(key_path, name, old=old))
                pmap.add(entry)
            continue
        if status == "ADDED":
            for name, key_path in fresh.keys_of(path):
                if (name, key_path) not in given:
                    refresh(pmap.find(name, key_path), name, key_path, add=True)
            continue
        for change in item.get("exports_affected") or []:
            if not isinstance(change, dict) or not _name_of(change):
                continue
            name, kind = _name_of(change), change.get("change_type")
            # a move across files (a MOVED_EXPORT, or a MODIFIED_EXPORT that also moved) names the file its entry is at
            index = pmap.find(name, _norm_path(change.get("old_file")) or path, _line_of(change.get("old_line")))
            if kind == "DELETED_EXPORT":
                if index is not None:
                    pmap.remove([index])
            elif kind == "MOVED_EXPORT":
                record = fresh.record(name, path)
                line = record["source_line"] if record and record.get("source_line") is not None \
                    else _line_of(change.get("new_line"))
                if index is not None and line is not None:
                    fields = {"source_file": path, "source_line": line}
                    if record is not None and record["extraction_method"] == "ast-grep":
                        # the runner matched it: its labels, never its export_type, params or return_type
                        fields.update(confidence=record["confidence"], extraction_method=record["extraction_method"])
                        if record["ast_node_type"] is not None:
                            fields["ast_node_type"] = record["ast_node_type"]
                        entry = pmap.doc["entries"][index]
                        if EXTRACTED not in entry:  # else the signature it keeps is merge's, and so is its source
                            fields["signature_source"] = _signature_source(entry, record)
                    pmap.update(index, fields)
            elif kind in ("NEW_EXPORT", "MODIFIED_EXPORT"):
                refresh(index, name, path, add=True, old=_norm_path(change.get("old_file")))
    unlike, unfound = [], []
    for rename in renames:
        old_name, new_name = rename.get("old_name"), rename.get("new_name")
        path = _norm_path(rename.get("file"))
        if not (isinstance(old_name, str) and isinstance(new_name, str) and path):
            continue
        if rename.get("rule") == "signature-equal" and not old_name.endswith("." + new_name) \
                and _name_likeness(old_name, new_name) <= RENAME_SIMILARITY:
            unlike.append(f"{old_name} is now {new_name} ({path})")
        index = renamed_from(rename)
        record = fresh.record(new_name, path)
        if index is None:
            if rename.get("rule"):
                unfound.append(f"{old_name} is now {new_name} ({path})")
            continue
        fields = {"export_name": new_name, "source_file": path}
        # merge writes the content of one with a rule anew, from the record; of any other it only swaps the name in
        # SKILL.md, so a by-eye signature the record still stands for stays here too
        entry = pmap.doc["entries"][index]
        stays = not rename.get("rule") and fresh.still_reads(entry, new_name, path)
        if record is not None:
            fields.update(_without_none(_unsigned(record) if stays else record, keep=("ast_node_type",)))
            if "modified" in rename and not stays:
                fields["signature_source"] = _signature_source(_as_extracted(entry), record)
            if rename.get("modified") is False:
                fields.pop("export_type", None)
        # the `async` of each rename merge is told of follows the source, as a refresh's does
        drop = fresh.async_drop(new_name, path) if "new_line" in rename else ()
        pmap.update(index, fields, drop=drop, signed=record is not None and not stays)
    if unlike:
        count = len(unlike)
        warnings.append(f"provenance: {count} export{' was' if count == 1 else 's were'} taken as renamed for an equal "
                        f"signature alone, as the names are not alike: {_capped(unlike)}. Each keeps what was "
                        f"written for the old name: the notes of its entry, the [MANUAL] blocks beside it, and the text "
                        f"in SKILL.md and references/*.md that now says the new name. Check that it is the same export; "
                        f"when they are two different ones, correct or delete all of that")
    if unfound:
        warnings.append(f"provenance: {len(unfound)} renamed export{' was' if len(unfound) == 1 else 's were'} not renamed "
                        f"in the map, as this run could not tell which entry is the old one: {_capped(unfound)}. "
                        f"SKILL.md has the new name, so correct the map by hand")
    files = len(per_file)
    total = manifest.get("total_export_changes") if isinstance(manifest, dict) else None
    return files, total if isinstance(total, int) else 0


def _apply_docs_only(pmap: _Map, records: dict, warnings: list[str]) -> tuple[int, int]:
    """Docs-only mode: the records' exports replace the entries of each changed URL (one changed_urls lists twice is
    applied once, the first kept, as refresh-hashes does, #1266), and of each URL a named record gives that the map
    holds no entry of, which is applied as changed (#1249); source_file is the URL, confidence and signature_source
    T3. Each entry takes every other key its record gives (a quote, a description, #1247). An entry of the same name
    the URL held keeps the _ENTRY_KEYS its record does not set (a null params or return_type keeps its value, as any
    rewrite does) and drops every other key (a note, an old quote), so no quote or note of the earlier fetch stays;
    a new entry takes the one extraction_method the map's T3 entries all carry, none when they disagree or one lacks
    it. A record with no name or url, or on a URL the map holds entries of that changed_urls does not list, is left
    out, with one warning in `warnings` that names each. Returns (files, exports) for the update block: the URLs it
    applied and the records it applied, so a record left out counts toward neither."""
    changed = list(dict.fromkeys(u for u in records.get("changed_urls") or [] if isinstance(u, str) and u))
    exports = [e for e in records.get("exports") or [] if isinstance(e, dict)]
    for url in (record.get("url") for record in exports if _name_of(record)):
        # a document the map holds no entry of (a page a changed document now links to) is applied as changed; a
        # record with no name is left out, so its URL is not (#1266)
        if isinstance(url, str) and url and url not in changed and not pmap.indexes_of(url):
            changed.append(url)
    methods = {e.get("extraction_method") for e in pmap.doc["entries"]
               if isinstance(e, dict) and _tier(e.get("confidence")) == "T3"}
    only = next(iter(methods)) if len(methods) == 1 else None
    method = only if isinstance(only, str) and only else None
    for url in changed:
        old = {_name_of(pmap.doc["entries"][i]): pmap.doc["entries"][i] for i in pmap.indexes_of(url)}
        pmap.remove(pmap.indexes_of(url))
        for record in exports:
            name = _name_of(record)
            if record.get("url") != url or not name:
                continue
            fields = {"export_name": name, "export_type": record.get("export_type", record.get("type")),
                      "params": record.get("params", record.get("parameters")),
                      "return_type": record.get("return_type"), "source_file": url,
                      "confidence": "T3", "signature_source": "T3"}
            extra = {k: v for k, v in record.items() if k not in _DOCS_RECORD_KEYS and v is not None}
            carried = old.get(name)
            if carried:
                entry = _rewrite({k: v for k, v in carried.items() if k in _ENTRY_KEYS}, _without_none(fields))
            else:
                entry = _new_entry({**_without_none({**fields, "extraction_method": method}), **extra},
                                   pmap.library_for(url, name))
            entry.update(extra)
            pmap.add(entry)
    left_out = [record for record in exports if not _name_of(record) or record.get("url") not in changed]
    if left_out:
        count = len(left_out)
        urls = [r.get("url") if isinstance(r.get("url"), str) and r.get("url") else "no url" for r in left_out]
        named = _capped([f"{_name_of(r) or '(no name)'} ({url})" for r, url in zip(left_out, urls)])
        warnings.append(f"provenance: {count} docs-only record{'' if count == 1 else 's'} not applied, as each has "
                        f"no name or url, or names a document the map holds entries of that changed_urls does not "
                        f"list, whose entries stay as they were: {named}")
    return len(changed), len(exports) - len(left_out)


def _drift_note(drift: tuple | None) -> str:
    return f"drift override: HEAD {drift[0]} is not pinned {drift[1]}" if drift else ""


def _apply_gap_driven(pmap: _Map, records: dict, merge_records: dict | None, drift: tuple | None,
                      warnings: list[str], relabeled: list[dict],
                      manifest: dict | None = None) -> tuple[int, int] | list[dict]:
    """Gap-driven mode: one write per verification record. A list return is the refusal; each entry whose
    signature_source the repair changes goes to `relabeled`. The second count is of the exports it changed, each once
    however many gaps name it: the ones a record writes and those a STRUCTURAL_FIX of `manifest` names."""
    verification = [r for r in records.get("verification") or [] if isinstance(r, dict) and _name_of(r)]
    reextracted = _Fresh(records.get("files") or [], None, None)
    merged: dict[str, dict] = {}
    readings: dict[tuple, dict] = {}  # merge's by-eye signatures, by the export's name, file and line
    for record in _exports_of(merge_records, "--merge-records file") if merge_records is not None else []:
        if not _name_of(record):
            continue
        if record.get("read_from_source") is not None:
            readings.setdefault((_name_of(record), *_location(record["read_from_source"])), record)
        else:
            merged.setdefault(_name_of(record), record)

    def in_map(r: dict) -> bool:
        return bool(r.get("in_map")) or bool(r.get("map_entry"))

    def signature(r: dict, held: bool = False) -> tuple[dict, tuple]:
        """(the signature parts to set, the parts to remove) of an export: with the record §4a's extraction gave at
        its line (its verification record has an extraction_method), every part from it, a null params or
        return_type removed; with none, merge's. A record taken at its declaration line (its verification record's
        declaration_line, an item of a local `export { ... }` list) reads no params or return_type there: a null one
        is never removed, and is merge's for an entry this run adds (`held` False), unset for one the map holds."""
        if r.get("extraction_method") is not None:
            unread = () if r.get("declaration_line") is None \
                else tuple(part for part in ("params", "return_type") if r.get(part) is None)
            extra = {} if held or not unread else merged.get(_name_of(r), {})
            return _without_none({part: extra.get(part) if part in unread else r.get(part)
                                  for part in SIGNATURE_PARTS}), \
                tuple(part for part in ("params", "return_type") if r.get(part) is None and part not in unread)
        extra = merged.get(_name_of(r), {})
        return _without_none({part: extra.get(part) for part in SIGNATURE_PARTS}), ()

    def resign(r: dict, index: int, fields: dict) -> None:
        """Write an entry the map holds with `fields` and, when §4a found the export's record, its signature; an
        ast-grep entry takes the record's signature_source (unless it keeps a params or return_type the record did
        not read, see signature()), and its node kind when the record's export_type is another (a source-read entry
        keeps T1-low and no kind); confidence and extraction_method stay."""
        entry = pmap.doc["entries"][index]
        drop: tuple = ()
        method = r.get("extraction_method")
        signed = r.get("gap_category") in ("NEW_EXPORT", "MODIFIED_EXPORT") and method is not None \
            and r.get("reachability") != "internal-unreachable"
        if signed:
            entry = _as_extracted(entry)
            parts, gone = signature(r, held=True)
            fields = {**fields, **parts, **({EXTRACTED: r[EXTRACTED]} if r.get(EXTRACTED) else {})}
            drop = tuple(part for part in gone if entry.get(part) is not None)
            # the signature the entry keeps is partly its own: so is its signature_source
            own = any(part not in parts and part not in gone and entry.get(part) is not None
                      for part in ("params", "return_type"))
            # the parts the entry keeps because the record did not read them: none when it holds neither (an
            # interface or a type alias), so there is nothing that may be stale
            unread = [part for part in ("params", "return_type")
                      if part not in parts and part not in gone and entry.get(part) is not None]
            if unread and r.get("gap_category") == "MODIFIED_EXPORT":
                what = " and ".join("return type" if part == "return_type" else part for part in unread)
                warnings.append(f"provenance: {_name_of(entry)} in {_file_of(entry)}: its record is an item of a local "
                                f"`export {{ ... }}` list, whose {what} the recipe runner does not read, so this "
                                f"MODIFIED_EXPORT keeps the map entry's {what}, which may be stale; give the {what} "
                                f"read by eye in --export-details and run the repair again to update them")
            if entry.get("extraction_method") in ("ast-grep", "ast_bridge"):
                old = entry.get("signature_source")
                new = old if own else _labels(method, None)["signature_source"]
                fields["signature_source"] = new
                if parts.get("export_type") not in (None, entry.get("export_type")):
                    fields["ast_node_type"] = r.get("ast_node_type")
                if old is not None and old != new:
                    path = _file_of(entry)
                    relabeled.append({"name": _name_of(entry), "file": path, "from": old, "to": new})
                    warnings.append(f"provenance: {_name_of(entry)} in {path}: signature_source {old} relabeled "
                                    f"{new}, from the {method} record of its signature")
        pmap.update(index, fields, drop, signed)

    note = _drift_note(drift)

    def why(r: dict) -> str:
        """The cause of an `unknown` outcome its record gives, `<unknown_reason>: <words>`, else ''. A class member
        with no definition line may have one the check did not count, because it is seen in another class."""
        reason = r.get("unknown_reason")
        if r.get("verification") != "unknown" or reason not in UNKNOWN_REASONS:
            return ""
        other = reason == "no-definition" and "." in (_name_of(r) or "")
        return f"{reason}: {UNKNOWN_REASONS[reason]}{MEMBER_LINE if other else ''}"

    def unchecked(r: dict) -> str | None:
        """The warning for an export the map holds that its spot-check could not locate, which stays unchanged: a
        blocking NEW_EXPORT or MODIFIED_EXPORT (missing, or unknown for a cause its unknown_reason names), or a
        MOVED_EXPORT whose map entry's file is gone (missing, rule R5), whatever its severity. It gives the gap, the
        export, the outcome, its cause and the one fix a re-run acts on; None for any other record."""
        outcome, category = r.get("verification"), r.get("gap_category")
        gone = outcome == "missing" and category == "MOVED_EXPORT"  # R5 cannot point an entry at another file
        if not in_map(r) or not gone and (
                outcome not in ("missing", "unknown") or not _blocking(r.get("severity"))
                or category not in ("NEW_EXPORT", "MODIFIED_EXPORT")):
            return None
        name, gap = _name_of(r), r.get("gap_id")
        path = _location(r.get("map_entry"))[0]
        cause = f"its map entry's file{f' {path}' if path else ''} is gone" if outcome == "missing" else why(r)
        lines = r.get("pinned_definition_lines") if gone else None
        detail = "; ".join(part for part in (
            cause, note, f"definition lines per the test report: {lines}" if lines else "") if part)
        if r.get("unknown_reason") == "ambiguous":  # a Source at the definition lets the re-run's lookup pick one
            fix = ("its entries are left unchanged. Fix its entries by hand, or give the gap a `file:line` Source at "
                   "its definition when that file holds only one of them, then re-run update-skill")
        else:  # the re-run checks the same map entry again: only a hand fix changes it
            fix = ("its entry is left unchanged. Fix the entry by hand (set its source_file and source_line to the "
                   "line that defines it), then re-run update-skill")
        return f"provenance: {name}{f' ({gap})' if gap else ''}: {outcome}{f' ({detail})' if detail else ''}; {fix}"

    def elsewhere(r: dict) -> str | None:
        """The warning for a NEW_EXPORT or MODIFIED_EXPORT whose gap cites another file than the map's entries of its
        name (unknown, cited-elsewhere), whatever its severity: the gap, the export, the cited file and its check's
        cause, the record's map_locations and the fix for each side that may be wrong; None for any other record."""
        if r.get("verification") != "unknown" or r.get("unknown_reason") != "cited-elsewhere":
            return None
        name, gap = _name_of(r), r.get("gap_id")
        cited_file, cited_line = _location(r.get("source_citation"))
        cited = _where(cited_file, cited_line) or cited_file
        check = r.get("citation_check") if isinstance(r.get("citation_check"), str) else None
        words = "no such file" if check == "missing" else OUTSIDE_SCOPE_CHECK if check == "outside-scope" \
            else UNKNOWN_REASONS.get(check or "")
        where = [w for w in r.get("map_locations") or [] if isinstance(w, str) and w]
        detail = "; ".join(part for part in (
            why(r), f"it cites {cited}" if cited else "",
            f"its check there: {check}{f' ({words})' if words else ''}" if check else "",
            f"the map holds it at {', '.join(where)}" if where else "", note) if part)
        several = len(where) > 1
        kept = "its entries are left unchanged" if several else "its entry is left unchanged"
        head = f"provenance: {name}{f' ({gap})' if gap else ''}: unknown ({detail}); {kept}, and nothing is " \
            "re-extracted for it."
        if check in UNREAD:  # nothing was read at the cited file: make the check read it first
            return f"{head} Nothing was read at the cited file: {UNREAD[check]}, then re-run update-skill"
        if check == "outside-scope":  # the scope already leaves the cited file out: only a move there brings it in
            moved = f"when an export moved there, {TAKE_FILE} and fix by hand whichever of those entries moved" \
                if several else f"when the export moved there, {TAKE_FILE} and fix the map entry by hand"
        else:
            moved = "when an export moved, fix by hand whichever of those entries moved" if several \
                else "when the export moved, fix the map entry by hand"
        scope = "" if check in ("missing", "outside-scope") else (
            ", and if the gap comes back, exclude the cited file in the brief's scope when the skill does not cover it")
        return (f"{head} When the map is right, re-run Test Skill, since the test compared another file's "
                f"declaration{scope}; {moved} (set its source_file and source_line to the line that defines it), "
                f"then re-run update-skill")

    def scoped_out(r: dict) -> bool:
        """True for an `unknown` record whose gap the brief's scope keeps from a repair (outside-scope)."""
        return r.get("verification") == "unknown" and r.get("unknown_reason") == "outside-scope"

    def outside(r: dict) -> str | None:
        """The warning for a NEW_EXPORT or MODIFIED_EXPORT recorded unknown, outside-scope, whatever its severity: the
        gap, the export, the files the brief's scope leaves out and the fix for each case; None for any other
        record."""
        if not scoped_out(r):
            return None
        name, gap = _name_of(r), r.get("gap_id")
        left = [p for p in r.get("outside_scope") or [] if isinstance(p, str) and p]
        # the cause of a check at an in-scope citation that pinned no line (its file the scope takes)
        check = r.get("citation_check") if isinstance(r.get("citation_check"), str) else None
        words = "no such file" if check == "missing" else UNKNOWN_REASONS.get(check or "")
        cited = _where(*_location(r.get("source_citation"))) or _location(r.get("source_citation"))[0]
        checked = f"its check there: {check}{f' ({words})' if words else ''}" if check else ""
        detail = "; ".join(part for part in (
            why(r), f"left out: {', '.join(left)}" if left else "", f"it cites {cited}" if check and cited else "",
            checked, note) if part)
        head = f"provenance: {name}{f' ({gap})' if gap else ''}: unknown ({detail}); nothing is added or re-extracted " \
            "for it."
        if check in UNREAD:  # nothing was read at the cited file the scope takes: make the check read it first
            return f"{head} Nothing was read at the cited file: {UNREAD[check]}, then re-run update-skill"
        covers = "When the skill covers one of those files, change the brief's scope so it takes it" if len(left) > 1 \
            else "When the skill covers that file, change the brief's scope so it takes it"
        return (f"{head} {covers} (its scope.include or scope.exclude), then re-run update-skill; otherwise re-run "
                "Test Skill, since the test compared a declaration the skill does not cover")

    taken: set[tuple] = set()

    def by_eye(r: dict) -> dict:
        """The record with the signature merge read at its line or its declaration's (`read_from_source`), for a
        MODIFIED_EXPORT whose record repeats the text the gap rejected: that params and return_type (null for none;
        one merge leaves out stays the record's), as a source-read record's, with the recipe runner's own under
        `extracted_signature`. The record itself for any other, or when both say the same. With no reading, one that
        repeats what its map entry holds under that key signs nothing: an earlier repair put it aside, and merge kept
        the documentation."""
        outcome = r.get("verification")
        fresh = r if r.get("extraction_method") is not None else None
        where = r.get("new_location") if outcome in ("moved", "re-extracted") \
            else r.get("map_entry") or r.get("source_citation")
        path, line = _location(where)
        own = r
        if outcome == "re-extracted":
            fresh = reextracted.record(_name_of(r), path) if path else None
            own = reextracted.worker.get((_name_of(r), path)) or {}
        key, declared = (_name_of(r), path, line), _line_of(own.get("declaration_line"))
        if key not in readings and declared is not None:  # a local `export { ... }` list item, located at the list
            key = (_name_of(r), path, declared)
        if r.get("gap_category") != "MODIFIED_EXPORT" or fresh is None:
            return r
        if key not in readings:
            held = r.get("map_entry")
            index = pmap.find(_name_of(r), *_location(held), reexport=True) if held else None
            entry = pmap.doc["entries"][index] if index is not None else {}
            aside = EXTRACTED in entry and _signature(entry)[1:] == _signature(fresh)[1:]
            return {**r, "extraction_method": None} if aside else r
        read = readings[key]
        taken.add(key)
        parts = {part: read.get(part, fresh.get(part)) for part in ("params", "return_type")}
        if _signature(parts) == _signature({part: fresh.get(part) for part in parts}):
            return r  # the source says what the record says: its labels stand
        # a list item's parts are read now: none is left for signature() to keep as unread
        unread = None if all(part in read for part in parts) else r.get("declaration_line")
        ran = _labels(fresh["extraction_method"], None)["signature_source"] == "T1"  # a by-eye record: no runner's
        return {**r, **parts, "extraction_method": "source-read", "declaration_line": unread,
                EXTRACTED: {part: fresh.get(part) for part in parts} if ran else None}

    verification = [by_eye(r) for r in verification]
    for name, path, line in (key for key in readings if key not in taken):
        warnings.append(f"provenance: {name}: merge read its signature at {_where(path, line) or 'no file:line'}, where "
                        f"this repair located no MODIFIED_EXPORT of that name with a record of it; not written, so "
                        f"compare the map entry's params and return_type with the documentation by hand")

    blocking = [{"export_name": _name_of(r), "severity": r.get("severity")} for r in verification
                if r.get("verification") == "unknown" and not in_map(r) and not scoped_out(r)
                and r.get("gap_category") in ("NEW_EXPORT", "MODIFIED_EXPORT") and _blocking(r.get("severity"))]
    if blocking:
        return blocking
    pinned_keys: set[tuple] = set()
    changed: dict[str, set[str | None]] = {}  # the files of each export this run changes, by its name
    for r in verification:
        name, outcome, category = _name_of(r), r.get("verification"), r.get("gap_category")
        entry_file, entry_line = _location(r.get("map_entry"))
        index = pmap.find(name, entry_file, entry_line, reexport=True) if r.get("map_entry") else None
        internal = r.get("reachability") == "internal-unreachable"  # not public API: no document takes it
        lines = r.get("pinned_definition_lines")
        # rule R5's lines, only when the test report listed any (a citation that did not resolve lists none)
        r5 = f"; definition lines per the test report: {lines}" if category == "MOVED_EXPORT" and lines else ""
        if outcome == "rescoped":
            changed.setdefault(name, set()).add(entry_file)
            if index is not None:
                pmap.remove([index])
        elif outcome == "verified" and index is not None:
            if category == "MOVED_EXPORT":  # a line that was right stays
                if drift:
                    warnings.append(f"provenance: {name}: verified at HEAD only ({note}{r5})")
            elif not internal:
                changed.setdefault(name, set()).add(entry_file)
            resign(r, index, {})
        elif outcome == "moved" and index is not None:
            if not internal:  # its entry takes the line all the same
                changed.setdefault(name, set()).add(entry_file)
            path, line = _location(r.get("new_location"))
            resign(r, index, {"source_file": path, "source_line": line} if path and line is not None else {})
        elif outcome == "re-extracted":
            if internal:
                continue  # merge queued it as a metadata update
            path, line = _location(r.get("new_location"))
            record = reextracted.record(name, path) if path else None
            if record is None:
                warnings.append(f"provenance: {name}: re-extracted, but no record of it in the run's files")
                continue
            changed.setdefault(name, set()).add(path)
            if r.get("extraction_method") is not None:  # by_eye: the declaration's labels stay, its signature's go
                record = {**record, "params": r.get("params"), "return_type": r.get("return_type"),
                          EXTRACTED: r.get(EXTRACTED),
                          "signature_source": _labels(r["extraction_method"], None)["signature_source"]}
            local = (reextracted.worker.get((name, path)) or {}).get("local")
            if isinstance(local, str) and local and local != name:
                # matched by the public name a re-export gives it: the entry keeps its declared name
                record = {**record, "export_name": local, "reexported_as": name}
            existing = pmap.find(name, path, reexport=True)
            if existing is None:
                pmap.add(_new_entry(record, pmap.library_for(path, name)))
            else:
                pmap.update(existing, _without_none(record, keep=("ast_node_type",)), signed=True)
        elif outcome in ("verified", "moved") and not in_map(r) and category in ("NEW_EXPORT", "MODIFIED_EXPORT"):
            if internal:
                continue
            where = r.get("source_citation") if outcome == "verified" else r.get("new_location")
            path, line = _location(where)
            if not path or line is None:
                continue
            changed.setdefault(name, set()).add(path)
            if (name, path) in pinned_keys or pmap.find(name, path, reexport=True) is not None:
                continue
            pinned_keys.add((name, path))
            # the signature its record gives, else merge's; the source-read labels whatever the record's tool
            pmap.add(_new_entry(_without_none({
                "export_name": name, **signature(r)[0], EXTRACTED: r.get(EXTRACTED),
                "source_file": path, "source_line": line, **_labels("source-read", None)},
                keep=("ast_node_type",)), pmap.library_for(path, name)))
        elif outcome == "unknown" and not in_map(r) and category in ("NEW_EXPORT", "MODIFIED_EXPORT") \
                and not scoped_out(r):  # an outside-scope one takes no placeholder: it may be another package's
            changed.setdefault(name, set()).add(None)
            pmap.add(_new_entry(_without_none({
                "export_name": name, **signature(r)[0],
                **_labels("source-read", None)}, keep=("ast_node_type",)), pmap.library_for(None, name)))
        else:
            if r.get("unknown_reason") == "drift-override":
                warnings.append(f"provenance: {name}: unknown ({note}; no line taken from HEAD{r5})")
            elif (warning := elsewhere(r) or outside(r) or unchecked(r)) is not None:
                warnings.append(warning)
            elif drift:
                warnings.append(f"provenance: {name}: {outcome} ({why(r) + '; ' if why(r) else ''}{note}{r5})")
            else:
                warnings.append(f"provenance: {name}: {outcome}{f' ({why(r)})' if why(r) else ''}{r5}")
    # what exports[] gains: one whose entry the map already held was updated or left as it was, never added (#1373)
    pmap.documented = [_name_of(r) for r in verification if r.get("gap_category") == "NEW_EXPORT"
                       and r.get("verification") in ("verified", "moved", "re-extracted")
                       and r.get("reachability") != "internal-unreachable"]
    for entry in _get_list(manifest or {}, "entries"):  # merge edits its documentation, never its map entry
        if isinstance(entry, dict) and entry.get("change_category") == "STRUCTURAL_FIX" and _name_of(entry):
            changed.setdefault(_name_of(entry), set()).add(None)
    # one name in two files is two exports; with no file (None) it is one that a file already counts, if any does
    return len(pmap.touched_files), sum(len(files - {None}) or 1 for files in changed.values())


def _apply_files(pmap: _Map, compare: dict | None, new_files: dict | None, promoted: list | None,
                 source_root: Path | None) -> dict:
    """The file_entries[] changes of Category D and the promoted documents."""
    rows = pmap.doc.get("file_entries")
    if rows is None:
        rows = []
    if not isinstance(rows, list):
        raise ValueError("provenance `file_entries` must be an array")
    done = {"added": [], "updated": [], "removed": []}
    by_source = {_norm_path(r.get("source_file")): i for i, r in enumerate(rows) if isinstance(r, dict)}
    gone = set()
    for row in _get_list(compare or {}, "comparisons"):
        if not isinstance(row, dict):
            continue
        path, kind = _norm_path(row.get("source_file")), row.get("classification")
        index = by_source.get(path)
        if index is None:
            continue
        if kind == "MODIFIED_FILE" and isinstance(row.get("current_hash"), str):
            if rows[index].get("content_hash") != row["current_hash"]:
                rows[index] = {**rows[index], "content_hash": row["current_hash"]}
                done["updated"].append(path)
        elif kind == "DELETED_FILE":
            gone.add(index)
            done["removed"].append(path)
    rows = [r for i, r in enumerate(rows) if i not in gone]
    held = {_norm_path(r.get("source_file")) for r in rows if isinstance(r, dict)}
    for item in _get_list(new_files or {}, "new_files"):
        if not isinstance(item, dict):
            continue
        path, kind = _norm_path(item.get("source_file")), item.get("kind")
        if not path or path in held or kind not in ("script", "asset"):
            continue
        if source_root is None:
            raise ValueError("--new-files needs --source-root, to hash each new file")
        try:
            digest = _sha256_of(source_root / path)
        except OSError as exc:
            raise ValueError(f"cannot hash new file {path} under {source_root}: {exc}") from exc
        rows.append({"file_name": f"{kind}s/{Path(path).name}", "file_type": kind, "source_file": path,
                     "confidence": "T1-low", "extraction_method": "file-copy", "content_hash": digest})
        held.add(path)
        done["added"].append(path)
    for doc in promoted or []:
        if not isinstance(doc, dict):
            continue
        path = _norm_path(doc.get("path"))
        if not path or path in held or not isinstance(doc.get("content_hash"), str):
            continue
        rows.append({"file_name": f"docs/authoritative/{path}", "file_type": "doc", "source_file": path,
                     "content_hash": doc["content_hash"], "confidence": "T1-low",
                     "extraction_method": "promoted-authoritative"})
        held.add(path)
        done["added"].append(path)
    if rows or "file_entries" in pmap.doc:
        pmap.doc["file_entries"] = rows
    return done


REFERENCE_APP = "reference-app"


def _export_name(item: object) -> str | None:
    """The name of a metadata.json exports[] item: a string, or an object's name or export_name."""
    if isinstance(item, str):
        return item or None
    return _name_of(item) if isinstance(item, dict) else None


def exports_after(metadata: object, pmap: _Map, update_type: str) -> list:
    """metadata.json's exports[] after the update (see "Lists" in the module docstring)."""
    if not isinstance(metadata, dict):
        raise ValueError("--metadata-in file must hold a JSON object (the skill's metadata.json)")
    if metadata.get("scope_type") == REFERENCE_APP:
        return []
    current = metadata.get("exports") if isinstance(metadata.get("exports"), list) else []
    held = {_name_of(e) for e in pmap.doc["entries"] if isinstance(e, dict)} - {None}
    # an entry added under its declared name, re-exported under a public one: exports[] lists the public name
    public = {_name_of(e): e["reexported_as"] for e in pmap.doc["entries"]
              if isinstance(e, dict) and isinstance(e.get("reexported_as"), str) and e["reexported_as"]}
    # what Create Skill records and keeps out of exports[] on purpose: no move and no rename lists it
    internal = held - {_name_of(e) for e in pmap.doc["entries"]
                       if isinstance(e, dict) and e.get("internal") is not True}
    renamed = dict(pmap.renamed)
    gone = ({n for n in pmap.removed if n} | set(renamed)) - held
    if update_type == "full":
        gone |= {n for n in map(_export_name, current) if n and n not in held}
    out: list = []
    seen: set[str] = set()

    def put(item: object, name: str | None) -> None:
        if name and name not in seen:
            seen.add(name)
            out.append(item)

    for item in current:
        name = _export_name(item)
        if name in gone:
            new = renamed.get(name)
            put(new, new if new in held else None)
        else:
            put(item, name)
    gained = [n for n in pmap.added if n not in internal] + pmap.documented
    for name in [public.get(n, n) for n in gained] + [new for _old, new in pmap.renamed if new not in internal]:
        put(name, name if name in held or name in public.values() else None)
    return out


_DETECTOR = None


def _detector():
    """skf-detect-scripts-assets.py, loaded once from this folder: the purpose a new script's or asset's row
    takes, read from the file as create-skill's detector reads it."""
    global _DETECTOR
    if _DETECTOR is None:
        path = Path(__file__).resolve().parent / "skf-detect-scripts-assets.py"
        spec = importlib.util.spec_from_file_location("skf_detect_scripts_assets", path)
        if spec is None or spec.loader is None or not path.is_file():
            raise ValueError(f"cannot load {path.name} beside {Path(__file__).name}: {SETUP_REMEDY}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _DETECTOR = module
    return _DETECTOR


def _purpose(source_file: str, kind: str, source_root: Path | None) -> str:
    """A new script's or asset's purpose: the detector's, read from the file under `source_root`, else its name."""
    path = source_root / source_file if source_root is not None else None
    if path is None or not path.is_file():
        return Path(source_file).name
    detector = _detector()
    hint = detector.asset_type(path, source_root) if kind == "asset" else None
    return detector.extract_purpose(path, asset_type_hint=hint)


def file_rows_after(metadata: dict, pmap: _Map, source_root: Path | None) -> dict[str, list]:
    """metadata.json's scripts[] and assets[] after the update (see "Lists" in the module docstring)."""
    by_source: dict[str, dict] = {}
    by_file: dict[str, dict] = {}
    for key in ("scripts", "assets"):
        rows = metadata.get(key)
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, dict):
                continue
            source = _norm_path(row.get("source_file"))
            if source:
                by_source.setdefault(source, row)
            if isinstance(row.get("file"), str):
                by_file.setdefault(row["file"], row)
    lists: dict[str, list] = {"scripts": [], "assets": []}
    entries = pmap.doc.get("file_entries")
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict) or _file_type(entry) not in ("script", "asset"):
            continue
        kind = _file_type(entry)
        source = _norm_path(entry.get("source_file"))
        held = by_source.get(source) if source else None
        if held is None and isinstance(entry.get("file_name"), str):
            held = by_file.get(entry["file_name"])
            if held and held.get("source_file") and source:
                held = {**held, "source_file": source}  # the file moved and kept its name
        if held is None:
            held = {"file": entry.get("file_name") or f"{kind}s/{Path(source or '').name}",
                    "purpose": _purpose(source, kind, source_root) if source else "",
                    "source_file": source, "confidence": entry.get("confidence") or "T1-low"}
        lists[f"{kind}s"].append(held)
    return lists


# the signature_source tiers skf-render-metadata-stats.py bins, in their spelling (it compares them case-insensitively)
SIGNATURE_SOURCES = ("T1", "T1-low", "T2", "T3")
WARNING_LIST_CAP = 10  # the items a warning lists before "and N more"


def _capped(items: list[str]) -> str:
    """The items joined with ", ", the first WARNING_LIST_CAP of them and "and N more" for the rest."""
    more = len(items) - WARNING_LIST_CAP
    return ", ".join(items[:WARNING_LIST_CAP] + ([f"and {more} more"] if more > 0 else []))


def _tier(value: object) -> str | None:
    """A signature_source or confidence tier in its SIGNATURE_SOURCES spelling; None for any other value."""
    if not isinstance(value, str):
        return None
    return next((tier for tier in SIGNATURE_SOURCES if tier.upper() == value.strip().upper()), None)


def _backfill_signature_source(pmap: _Map) -> tuple[dict[str, int], list[tuple[object, object, str]]]:
    """Give each entry whose signature_source is missing or not a tier the stats helper bins (a map written before
    the key existed, #802) the one its labels give: its confidence when that names T1-low, T2 or T3, else T1 for
    an extraction_method of ast-grep or ast_bridge (compared stripped and case-insensitively) and T1-low for any
    other (relabel-rule.md: T1 needs evidence an ast-grep rule matched). Returns (the fills counted by value, in
    tier order; (name, old value, new value) of each unrecognized value replaced, which the map no longer holds);
    the names are not listed as updated."""
    counts: dict[str, int] = {}
    replaced: list[tuple[object, object, str]] = []
    for entry in pmap.doc["entries"]:
        if not isinstance(entry, dict) or _tier(entry.get("signature_source")) is not None:
            continue
        confidence, method = _tier(entry.get("confidence")), entry.get("extraction_method")
        if confidence in ("T1-low", "T2", "T3"):
            value = confidence
        elif isinstance(method, str) and method.strip().lower() in ("ast-grep", "ast_bridge"):
            value = "T1"
        else:
            value = "T1-low"
        if entry.get("signature_source") is not None:
            replaced.append((entry.get("export_name"), entry["signature_source"], value))
        entry["signature_source"] = value
        counts[value] = counts.get(value, 0) + 1
    return {tier: counts[tier] for tier in SIGNATURE_SOURCES if tier in counts}, replaced


def apply_update(*, update_type: str, provenance: dict | None, skill_name: str, manifest: dict | None = None,
                 categories: dict | None = None, extraction: dict | None = None, details: dict | None = None,
                 records: dict | None = None, merge_records: dict | None = None, compare: dict | None = None,
                 new_files: dict | None = None, promoted: list | None = None, source_root: Path | None = None,
                 generation_date: str, test_report_run_id: str | None, confidence_tier: str,
                 manual_sections_preserved: int, source_commit: str | None = None,
                 source_ref: str | None = None, drift: tuple | None = None,
                 metadata: dict | None = None, project_root: str | Path | None = None,
                 earlier_map: str | None = None) -> tuple[dict, dict]:
    """(new map, summary) of one update (see "Apply" in the module docstring). With `metadata` (the skill's
    metadata.json), the summary's `lists` holds the exports[], scripts[] and assets[] it takes after the update.
    `earlier_map` names the file of `provenance`, when the new map does not replace it.

    A refusal returns ({}, summary) with status "refused" and no map.
    Raises ValueError for inputs it cannot read.
    """
    if update_type not in UPDATE_TYPES:
        raise ValueError(f"--update-type must be one of {', '.join(UPDATE_TYPES)}, got {update_type!r}")
    if provenance is None and update_type != "full":
        raise ValueError("--provenance-map is required unless --update-type is full (a degraded run)")
    records = records if isinstance(records, dict) else {}
    pmap = _Map(provenance, skill_name)
    warnings: list[str] = []
    not_public: list[dict] = []
    relabeled: list[dict] = []
    mode = records.get("mode")
    own = [] if mode == "docs-only" else _mark_own(_entries_of(pmap.doc))
    if update_type == "gap-driven":
        outcome = _apply_gap_driven(pmap, records, merge_records, drift, warnings, relabeled, manifest)
        if isinstance(outcome, list):
            return {}, {"status": "refused", "blocking_unresolved": outcome}
        files, exports = outcome
    elif mode == "docs-only":
        files, exports = _apply_docs_only(pmap, records, warnings)
    else:
        fresh = _Fresh(records.get("files") or [], extraction, details)
        if update_type == "full":
            for name, path in fresh.all_keys():
                index = pmap.find(name, path)
                record = fresh.record(name, path)
                if index is None:
                    pmap.add(_new_entry(record, pmap.library_for(path, name)))
                else:
                    pmap.update(index, _without_none(record, keep=("ast_node_type",)), signed=True)
            files = len({path for _name, path in fresh.all_keys()})
            exports = len(fresh.all_keys())
        else:
            files, exports = _apply_normal(pmap, manifest, categories, fresh, warnings, not_public, source_root)
            if fresh.surface_problem:
                warnings.append(f"provenance: the public surface of this public-api skill could not be applied "
                                f"({fresh.surface_problem}): every new export was added")
    if lost := _own_lost(_entries_of(pmap.doc), own):
        where = f"; the earlier map still holds them: {earlier_map}" if earlier_map else ""
        said = (f"provenance: {len(lost)} dropped entr{'y' if len(lost) == 1 else 'ies'} held fields SKF does not "
                f"write: {_capped(lost)}{where}")
        warnings.append(said.encode("utf-8", "replace").decode("utf-8"))  # a lone surrogate would stop the result line
    if not_public:
        warnings.append(_not_public_warning(not_public))
    if pmap.library_unresolved:
        count = len(pmap.library_unresolved)
        named = _capped([f"{name} in {path}" if path else f"{name} (no file)"
                         for name, path in pmap.library_unresolved])
        warnings.append(f"provenance: {count} new entr{'y' if count == 1 else 'ies'} took source_library "
                        f"{pmap.library}, the map's first, as the map names several libraries "
                        f"({', '.join(pmap.libraries)}) and each entry's file or folder does not settle which: "
                        f"{named}; check each entry's source_library")
    backfilled, replaced = _backfill_signature_source(pmap)
    if backfilled:
        count = sum(backfilled.values())
        listed = [f"{name}: {old if isinstance(old, str) else json.dumps(old)} -> {new}" for name, old, new in replaced]
        values = f"; unrecognized values replaced: {_capped(listed)}" if replaced else ""
        warnings.append(f"provenance: backfilled signature_source on {count} entr{'y' if count == 1 else 'ies'} "
                        f"that had none or an unrecognized value (a map written before the key existed), from each "
                        f"one's confidence and extraction_method: "
                        f"{', '.join(f'{n} {value}' for value, n in backfilled.items())}{values}")
    file_changes = _apply_files(pmap, compare, new_files, promoted, source_root)
    doc = pmap.doc
    for key, value in (("source_commit", source_commit), ("source_ref", source_ref)):
        if value is not None or metadata is not None:
            doc[key] = (value if value is not None else metadata.get(key)) or None
    warnings += _absolute_path_warning("provenance", _record_map_paths(
        doc, project_root, (metadata or {}).get("source_root"), source_root,
        _source_root().is_docs_only(metadata) if metadata is not None else None))
    block = {
        "last_update": generation_date,
        "update_type": update_type,
        "test_report_run_id": test_report_run_id or None,
        "files_changed": files,
        "exports_affected": exports,
        "confidence_tier": confidence_tier,
        "manual_sections_preserved": manual_sections_preserved,
    }
    for key in UPDATE_BLOCK_KEYS:
        doc[key] = block[key]
    summary = {
        "status": "written",
        "entries": {"added": pmap.added, "updated": pmap.updated, "removed": pmap.removed},
        "not_public": not_public,
        "relabeled": relabeled,
        "signature_source_backfilled": backfilled,
        "file_entries": file_changes,
        "warnings": warnings,
    }
    if metadata is not None:
        summary["lists"] = {"exports": exports_after(metadata, pmap, update_type),
                            **file_rows_after(metadata, pmap, source_root)}
    return doc, summary


GENERATION_DATE_RE = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")
# the stats fields skf-render-metadata-stats.py writes, some only for a shape or a judgment
STATS_HELPER_FIELDS = ("exports_documented", "exports_public_api", "exports_internal", "exports_total",
                       "public_api_coverage", "total_coverage", "scripts_count", "assets_count",
                       "pattern_surfaces_documented", "effective_denominator")
# the other stats fields create-skill writes, by the skill's scope_type: a component library's own counts (the
# Component Library stats of assembly-component-library.md, its stats_extra) and a reference app's notes
STATS_CREATE_FIELDS = {
    "component-library": ("components_registered", "components_documented", "props_interfaces_extracted",
                          "components_unique", "demo_files_excluded", "design_variants"),
    "reference-app": ("notes",),
}
# a stats key that explains effective_denominator, dropped when this run's denominator differs from the old one
DENOMINATOR_NOTE_PREFIX = "effective_denominator_"
SKF_NO_ROOT = ("metadata: tool_versions.skf is unknown: no --skf-root was given; pass the installed SKF's folder "
               "({project-root}/_bmad/skf)")
AST_GREP_UNKNOWN = ("metadata: tool_versions.ast_grep is unknown: --extraction holds exports ast-grep matched but no "
                    "ast_grep.version")
_QMD_PREFIX = re.compile(r"^qmd\s+", re.IGNORECASE)  # what `qmd --version` prints first


def _tool_version(value: object) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _skf_unknown(skf_root: str | Path) -> str:
    return ("metadata: tool_versions.skf is unknown: no SKF record (bmod-skf/bmod.toml) gives a version, and "
            f"{Path(skf_root).as_posix()} holds no package.json or VERSION file with one")


def _kept_warning(key: str) -> str:
    return f"metadata: stats.{key} kept from an earlier run; check it still describes this run's counts"


def tool_versions_after(old: object, *, skf_version: str | None, skf_root: str | Path | None,
                        ast_grep_version: str | None, qmd_version: str | None) -> tuple[dict, list[str]]:
    """(the tool_versions an update leaves, its warnings) (see "Metadata" in the module docstring)."""
    warnings: list[str] = []
    if isinstance(old, dict):
        tools = dict(old)
    else:
        tools = {"ast_grep": None, "qmd": None}
        if old is not None:
            kind = {bool: "a boolean", str: "a string", list: "an array"}.get(type(old), "a number")
            warnings.append(f"metadata: tool_versions was {kind}, not an object; replaced with the versions this run "
                            f"records")
    ast_grep = _tool_version(ast_grep_version)
    if ast_grep is not None:
        tools["ast_grep"] = ast_grep
        if ast_grep == "unknown":
            warnings.append(AST_GREP_UNKNOWN)
    qmd = _tool_version(qmd_version)
    if qmd is not None:
        qmd = _tool_version(_QMD_PREFIX.sub("", qmd, count=1))
    if qmd is not None:
        tools["qmd"] = qmd
    skf = _tool_version(skf_version)
    if skf is None or skf == "unknown":
        skf = "unknown"
        warnings.append(SKF_NO_ROOT if skf_root is None else _skf_unknown(skf_root))
    tools["skf"] = skf
    return tools, warnings


def stats_after(old_stats: dict, new_stats: dict, scope_type: object) -> tuple[dict, list[str], list[str]]:
    """(the stats an update leaves, dropped_stats, their warnings) (see "Metadata" in the module docstring)."""
    exempt = STATS_CREATE_FIELDS.get(scope_type, ()) if isinstance(scope_type, str) else ()
    denominator = new_stats.get("effective_denominator")
    recounted = old_stats.get("effective_denominator") != denominator
    kept: dict = {}
    dropped: list[str] = []
    warnings: list[str] = []
    for key, value in old_stats.items():
        if key in new_stats:
            continue
        if key in STATS_HELPER_FIELDS:
            dropped.append(key)
            warnings.append(f"metadata: stats.{key} dropped: this run's stats helper did not write it")
            continue
        if key.startswith(DENOMINATOR_NOTE_PREFIX) and recounted:
            dropped.append(key)
            warnings.append(f"metadata: stats.{key} dropped: it explained an effective_denominator this run changed "
                            f"or removed")
            continue
        kept[key] = value
        # an explanation of a denominator this run left as it was still describes it
        if key not in exempt and not (key.startswith(DENOMINATOR_NOTE_PREFIX) and denominator is not None):
            warnings.append(_kept_warning(key))
    return {**new_stats, **kept}, dropped, warnings


def update_metadata(metadata: object, lists: object, stats: object, *, version: str | None, generation_date: str,
                    source_commit: str | None = None, source_ref: str | None = None,
                    source_root: str | None = None,
                    skf_version: str | None = None, skf_root: str | Path | None = None,
                    ast_grep_version: str | None = None, qmd_version: str | None = None,
                    description: str | None = None, project_root: str | Path | None = None) -> tuple[dict, dict]:
    """(the metadata.json an update leaves, {"dropped_stats": [...], "warnings": [...]}) (see "Metadata" in the
    module docstring). `description` is the merged SKILL.md's, as _skill_description reads it; None keeps the one
    metadata.json holds. Raises ValueError."""
    if not isinstance(metadata, dict):
        raise ValueError("--metadata file must hold a JSON object (the skill's metadata.json)")
    if not isinstance(lists, dict) or not all(isinstance(lists.get(k), list) for k in ("exports", "scripts",
                                                                                        "assets")):
        raise ValueError("--lists file must hold the exports, scripts and assets lists apply wrote (--lists-out)")
    if not isinstance(stats, dict) or not isinstance(stats.get("stats"), dict) \
            or not isinstance(stats.get("confidence_distribution"), dict):
        raise ValueError("--stats file must hold the stats helper's JSON: a stats and a confidence_distribution "
                         "object")
    if version is None:
        version = metadata.get("version")
        if not isinstance(version, str) or not version.strip():
            raise ValueError("--metadata file names no version to keep: pass --version")
    elif not version.strip():
        raise ValueError("--version must not be empty")
    if not GENERATION_DATE_RE.fullmatch(generation_date):
        raise ValueError(f"--generation-date must be YYYY-MM-DDTHH:MM:SSZ, read from the clock; got "
                         f"{generation_date!r}")
    for kind in ("scripts", "assets"):
        counted = stats["stats"].get(f"{kind}_count")
        if counted != len(lists[kind]):
            raise ValueError(f"the stats count {counted} {kind} but apply's lists hold {len(lists[kind])}: run the "
                             f"stats helper again with the lists' {kind}")
    out = {k: v for k, v in metadata.items() if k not in ("last_update", "update_type")}
    out["version"] = version
    out["generation_date"] = generation_date
    if description is not None:
        out["description"] = description
    for key, value in (("source_commit", source_commit), ("source_ref", source_ref), ("source_root", source_root)):
        if value is not None:
            out[key] = value or None
    old_root = metadata.get("source_root")
    paths = _record_metadata_paths(out, project_root, old_root, source_root)
    out["exports"] = lists["exports"]
    for kind in ("scripts", "assets"):
        if lists[kind]:
            out[kind] = lists[kind]
        else:
            out.pop(kind, None)
    out["tool_versions"], warnings = tool_versions_after(
        metadata.get("tool_versions"), skf_version=skf_version, skf_root=skf_root,
        ast_grep_version=ast_grep_version, qmd_version=qmd_version)
    old_stats = metadata.get("stats") if isinstance(metadata.get("stats"), dict) else {}
    out["stats"], dropped, stats_warnings = stats_after(old_stats, stats["stats"], metadata.get("scope_type"))
    warnings += stats_warnings + _absolute_path_warning("metadata", paths)
    out["confidence_distribution"] = stats["confidence_distribution"]
    return out, {"dropped_stats": dropped, "warnings": warnings}


NOT_PUBLIC_NAMED = 10  # the names the not_public warning spells out; the summary lists them all


def _not_public_warning(not_public: list[dict]) -> str:
    """The one warning for every name apply left out as off a public-api skill's public surface."""
    names = [item["name"] for item in not_public]
    shown = ", ".join(names[:NOT_PUBLIC_NAMED])
    more = f" and {len(names) - NOT_PUBLIC_NAMED} more" if len(names) > NOT_PUBLIC_NAMED else ""
    return (f"provenance: {len(names)} new export(s) off the public surface of this public-api skill not added "
            f"(the summary's not_public lists each with its file): {shown}{more}")


def _write_json_atomic(path: Path, value) -> None:
    """Write `value` as indented JSON (see _write_atomic)."""
    _write_atomic(path, (json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))


def _write_atomic(path: Path, data: bytes, keep_stat: bool = False) -> None:
    """Write `data` through a temporary file beside `path` and one rename, retried on Windows, where a scanner may
    hold the target open for a moment. With `keep_stat` the file keeps its time and its mode."""
    tmp = path.with_name(f".{path.name}.skf-{os.getpid()}-tmp")
    try:
        tmp.write_bytes(data)
        if keep_stat:
            shutil.copystat(path, tmp)
        deadline = time.monotonic() + REPLACE_WAIT_SECONDS
        while True:
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                if os.name != "nt" or time.monotonic() >= deadline:
                    raise
                time.sleep(0.05)
    except OSError:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


# --------------------------------------------------------------------------
# Records (update-skill re-extract.md §4, gap-spot-check.md §4a)
# --------------------------------------------------------------------------


# The fields a worker's patch may set: the ones no tool records, and the two
# a patch sets only where the seed has none.
PATCH_FIELDS = ("signature", "members", "docstring", "qmd_evidence")
PATCH_IF_NULL = ("params", "return_type")


def _typed_param(param, language: object) -> str | None:
    """One parameter as the provenance map writes it: skf-extraction-inventory.py's typed_param, so create-skill
    and update-skill write one form."""
    return _inventory().typed_param(param, language if isinstance(language, str) else None)


def _typed_params(value, language: object) -> list | None:
    if not isinstance(value, list):
        return None
    return [s for s in (_typed_param(p, language) for p in value) if s is not None]


def _seed(record: dict, path: str, read_by_eye: bool) -> dict:
    """The re-extraction record of one export from the runner's (or, read by eye, step 2's) record."""
    line = _line_of(record.get("source_line"))
    out = {
        "name": _name_of(record),
        "type": record.get("export_type", record.get("type")),
        "signature": record.get("signature"),
        "location": f"{path}:{line}" if line is not None else None,
        "params": _typed_params(record.get("params", record.get("parameters")), record.get("language")),
        "return_type": record.get("return_type"),
    }
    labels = _labels("source-read" if read_by_eye else record.get("extraction_method"), record.get("ast_node_type"))
    out.update({key: labels[key] for key in ("confidence", "extraction_method", "ast_node_type")})
    out["ast_recipe"] = None if read_by_eye else record.get("ast_recipe")
    declared = None if read_by_eye else _line_of(record.get("declaration_line"))
    if declared is not None:  # an item of a local `export { ... }` list: its location stays at the list (#1372)
        out["declaration_line"] = declared
        out["declaration_signature_line"] = record.get("declaration_signature_line")
    return out


def _patch_blocks(folder: Path) -> list[dict]:
    """Every per-file block of the patch files in `folder` (a file holds one block or a list of them), in file
    name order. Raises ValueError."""
    if not folder.is_dir():
        raise ValueError(f"--patches {folder} is not a folder")
    blocks = []
    for path in sorted(folder.glob("*.json"), key=lambda p: p.name):
        doc = _load_json_file(path, "patch file")
        for block in doc if isinstance(doc, list) else [doc]:
            if not isinstance(block, dict) or not _norm_path(block.get("file_path")) \
                    or not isinstance(block.get("exports"), list):
                raise ValueError(f"patch file {path} holds a block with no file_path or exports list")
            blocks.append(block)
    return blocks


def build_records(extraction: dict | None, details: dict | None, files: list | None,
                  patches: list[dict]) -> tuple[dict, dict]:
    """(reextract-records.json, summary): each export's record seeded from the runner's and step 2's records, with
    the workers' patches merged in (see "Records" in the module docstring)."""
    runner, extra = {}, {}
    for source, doc, what in ((runner, extraction, "--extraction file"), (extra, details, "--export-details file")):
        for record in _exports_of(doc, what):
            key = (_name_of(record), _file_of(record))
            if all(key):
                source.setdefault(key, record)
    seeded: dict[tuple, dict] = {}
    languages: dict[tuple, object] = {}
    warnings = []

    def fill_if_null(key: tuple, record: dict) -> None:
        """Set params and return_type from `record` where the seed of `key` has none."""
        for field in PATCH_IF_NULL:
            value = record.get(field)
            if field == "params" and value is None:
                value = record.get("parameters")
            if seeded[key][field] is None and value is not None:
                seeded[key][field] = _typed_params(value, languages.get(key)) if field == "params" else value

    for key, record in runner.items():
        seeded[key], languages[key] = _seed(record, key[1], read_by_eye=False), record.get("language")
        fill_if_null(key, extra.get(key, {}))
    for key, record in extra.items():
        if key in runner:
            continue
        if record.get("export_type", record.get("type")) is None:
            warnings.append(f"re-extract: {key[0]} in {key[1]}: an export-details record with no export_type the "
                            f"runner does not hold; not added")
            continue
        seeded[key], languages[key] = _seed(record, key[1], read_by_eye=True), record.get("language")
    for block in patches:
        path = _norm_path(block.get("file_path"))
        for patch in block.get("exports") or []:
            key = (_name_of(patch) if isinstance(patch, dict) else None, path)
            if key not in seeded:
                warnings.append(f"re-extract: a patch names {key[0] or 'no export'} in {path}, which neither the "
                                f"runner nor step 2 recorded; not added")
                continue
            for field in PATCH_FIELDS:
                if patch.get(field) is not None:
                    seeded[key][field] = patch[field]
            fill_if_null(key, patch)
    diff = extraction.get("entry_point_diff") if isinstance(extraction, dict) else None
    aliases: dict[tuple, set] = {}
    rows = [*(diff.get("public") or []), *(diff.get("other_definitions") or [])] if isinstance(diff, dict) else []
    for item in rows:
        members = item.get("members") if isinstance(item, dict) and item.get("via") == "namespace" else None
        for named in [item, *(members if isinstance(members, list) else [])]:
            if not isinstance(named, dict):
                continue
            name, local = named.get("name"), named.get("local")
            key = (local, _norm_path(named.get("file")))
            if isinstance(name, str) and name and isinstance(local, str) and local != name and key in seeded:
                aliases.setdefault(key, set()).add(name)  # the public name the runner gives `local` in that file
    for key, names in aliases.items():
        seeded[key]["aliases"] = sorted(names)
    surface, _problem = public_surface(extraction)  # apply warns when a public-api run gives no surface
    for key in seeded if surface is not None else ():
        mark = surface.public(key[0], key[1], languages.get(key))
        if mark is not None:
            seeded[key]["public"] = mark
    untraced = _inventory().untraced_warning(surface)
    if untraced:
        warnings.append(f"re-extract: {untraced[0].lower()}{untraced[1:]}")
    paths = list(dict.fromkeys([p for p in (_norm_path(f) for f in files or []) if p]
                               + sorted({key[1] for key in seeded})))
    blocks = [{"file_path": path, "exports": [seeded[key] for key in sorted(seeded) if key[1] == path]}
              for path in paths]
    exports = [record for block in blocks for record in block["exports"]]
    summary = {
        "files_extracted": len(blocks),
        "exports_extracted": len(exports),
        "confidence_breakdown": {
            "T1": sum(1 for r in exports if r["confidence"] == "T1"),
            "T1-low": sum(1 for r in exports if r["confidence"] == "T1-low"),
            "T2": sum(1 for r in exports if r.get("qmd_evidence") is not None),
        },
        "marked_not_public": sum(1 for r in exports if r.get("public") is False),
        "warnings": warnings,
    }
    return {"mode": "normal", "files": blocks}, summary


# --------------------------------------------------------------------------
# Gap records (update-skill gap-spot-check.md §3b, §4 and §4a)
# --------------------------------------------------------------------------


EXPORT_CATEGORIES = ("NEW_EXPORT", "MODIFIED_EXPORT", "MOVED_EXPORT", "DELETED_EXPORT")
DOCUMENT_CATEGORIES = ("missing-export", "missing-type")  # routed to §4a by category, never halting
DRIFT_STATUSES = ("ok", "skipped", "overridden")
# The drift gate's reasons, gap-spot-check.md §3b: the first that fits.
DRIFT_RESCOPE = "a public API recount from the tree (rule R1)"
DRIFT_COMPLETENESS = "a line from the tree (rule R3)"
DRIFT_NOT_IN_MAP = "a line and a signature from the tree"
DRIFT_IN_MAP = "a signature from the tree"
REACHABILITY = ("public", "internal-unreachable")
VERIFIER_MISSING = ("provenance: spot-checks not run: skf-verify-provenance-completeness.py is missing; "
                    f"{SETUP_REMEDY}")
OUTCOMES = ("verified", "moved", "missing", "re-extracted", "rescoped", "unknown")
# Why an entry ends `unknown` (its unknown_reason, see "Gap records"), with the words apply's warning gives it.
UNKNOWN_REASONS = {
    "ambiguous": "several map entries of its name",
    "no-definition": "no line of its file defines it, by the definition-line rules",
    "several-definitions": "several lines of its file define it, none the recorded one",
    "unchecked-language": "the definition-line rules cover no language of its file, and no line was answered as "
                          "declaring it",
    "no-line": "its map entry gives no file or line to check",
    "spot-check-failed": "the spot-check failed",
    "verifier-missing": "skf-verify-provenance-completeness.py is missing",
    "no-source-root": "no source tree to check",
    "drift-override": "the drift override kept its line from being moved",
    "cited-elsewhere": "the gap cites another file than the provenance map's entries of its name",
    "outside-scope": "the brief's scope leaves out a file the gap cites or its Remediation names, so the export is "
                     "not read there",
}
# What the no-definition words add for a class member (`App.close`): the file may hold a `close` that is not its own.
MEMBER_LINE = ", which count for a member only a line its own class, or one that class extends, is seen to declare"
# A cited-elsewhere entry's citation_check when the brief's scope leaves the cited file out, so no check ran there.
OUTSIDE_SCOPE_CHECK = "not run: the brief's scope leaves it out"
# The fix for a file the brief's scope leaves out that the skill covers: an include may miss it, or an exclude take it.
TAKE_FILE = "change the brief's scope so it takes that file (its scope.include or scope.exclude)"
# A cited-elsewhere entry's citation_check that read nothing at the cited file, with the fix that lets a re-run read it.
UNREAD = {
    "no-source-root": "give update-skill the source tree",
    "verifier-missing": SETUP_REMEDY,
    "spot-check-failed": "fix what its spot-check failed on, which the `spot-check failed` warning names",
}
_DEFINITION_LINES = re.compile(r"definition lines?\s*\(([\d,\s]+)\)", re.IGNORECASE)
_VERIFIER = None


def _verifier():
    """skf-verify-provenance-completeness.py, loaded once from this folder for its definition-lines rules, or None
    when it cannot be loaded."""
    global _VERIFIER
    if _VERIFIER is None:
        path = Path(__file__).resolve().parent / "skf-verify-provenance-completeness.py"
        try:
            spec = importlib.util.spec_from_file_location("skf_verify_provenance_completeness", path)
            if spec is None or spec.loader is None:
                raise ImportError(f"cannot load {path}")
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
        except (OSError, ImportError, SyntaxError):
            _VERIFIER = False
        else:
            _VERIFIER = module
    return _VERIFIER or None


CLASSIFIER_FILE = "skf-classify-changed-files.py"  # load_scope: the brief's scope (--brief)


def _brief_scope(path: Path, cited: set[str] | frozenset = frozenset()):
    """The skill brief's scope by skf-classify-changed-files.py's load_scope, loaded from this folder: its
    takes(path) is Category A's in-scope test (an exclude wins over an include; an empty include takes a path only
    when its suffix is the suffix of a `cited` path, the files the gaps and the map's entries name, or of the brief's
    language, so a file with no suffix is never taken, and an exclude still leaves a path out).
    Raises ValueError, on one line, for a brief that names no file or cannot be read, and for a scope test that
    cannot be loaded."""
    try:
        spec = importlib.util.spec_from_file_location(
            "skf_classify_changed_files_for_gap_records", Path(__file__).resolve().parent / CLASSIFIER_FILE)
        if spec is None or spec.loader is None:
            raise ImportError(f"{CLASSIFIER_FILE} not found")
        classifier = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(classifier)
    except Exception as exc:  # noqa: BLE001 - a classifier (or the resolver it loads) missing or failing
        raise ValueError(f"cannot load the brief's scope test, {CLASSIFIER_FILE} beside "
                         f"{Path(__file__).name}: {exc}; {SETUP_REMEDY}") from exc
    try:
        return classifier.load_scope(path, cited)
    except ValueError as exc:  # a brief it cannot find or read (a YAML error spans several lines)
        raise ValueError(re.sub(r"\s*[\r\n]\s*", " ", str(exc).strip())) from exc
    except Exception as exc:  # noqa: BLE001 - an out-of-date classifier, or a resolver beside it that fails
        raise ValueError(f"cannot load the brief's scope test, {CLASSIFIER_FILE} beside "
                         f"{Path(__file__).name}: {exc}; {SETUP_REMEDY}") from exc


def _takes(scope, path: str) -> bool:
    """True when the brief's scope takes `path`. Raises ValueError when its test fails (the resolver it calls cannot
    be loaded or is out of date)."""
    try:
        return bool(scope.takes(path))
    except Exception as exc:  # noqa: BLE001 - whatever the scope test raises, the run reports it on one line
        raise ValueError(f"the brief's scope test failed on {path}: {exc}; {SETUP_REMEDY}") from exc


def _scope_rel(path: object, root: Path | None) -> str | None:
    """`path` as the scope test reads it: POSIX, relative to the source root (an absolute path under it loses the
    root's prefix), its `.` and `..` parts resolved lexically (posixpath.normpath); None for no path."""
    text = _norm_path(path)
    if text is None:
        return None
    if root is not None:
        bases = [root.as_posix()]
        try:
            bases.append(root.resolve().as_posix())
        except OSError:
            pass
        for base in dict.fromkeys(b.rstrip("/") for b in bases if b.rstrip("/")):
            if text.startswith(base + "/"):
                text = text[len(base) + 1:]
                break
    return posixpath.normpath(text)


def _scope_test(scope, provenance: dict | None, root: Path | None):
    """The test gap-records applies to each file a gap cites or its Remediation names: True for a file the
    provenance map's entries[] cite (Category A takes each file the map tracks whatever the scope says) and for one
    the brief's scope takes, each path read by _scope_rel."""
    tracked = {_scope_rel(_file_of(e), root) for e in _entries_of(provenance)} - {None}

    def takes(path: str) -> bool:
        rel = _scope_rel(path, root)
        return rel is not None and (rel in tracked or _takes(scope, rel))

    return takes


def _map_paths(provenance: object) -> set[str]:
    """The files the provenance map's entries[] cite (load_scope's `cited`, with the gaps' paths)."""
    return {p for p in (_file_of(e) for e in _entries_of(provenance)) if p}


def _gap_paths(manifest: object) -> set[str]:
    """Every file a manifest's entries name: each citation's file and resolved path (load_scope's `cited`)."""
    entries = manifest.get("entries") if isinstance(manifest, dict) else None
    paths = set()
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict):
            continue
        citation = entry.get("source_citation") if isinstance(entry.get("source_citation"), dict) else {}
        for path in [citation.get("file"), *(entry.get("resolved_paths") or [])]:
            if _norm_path(path):
                paths.add(_norm_path(path))
    return paths


def _blocking(severity: object) -> bool:
    return str(severity or "").strip().lower() not in NON_BLOCKING


def _gap_judgments(doc) -> dict:
    """The answers gap-records reads from a --judgments file, checked. Raises ValueError."""
    if not isinstance(doc, dict) or not all(isinstance(v, dict) for v in doc.values()):
        raise ValueError("--judgments must map each gap id to an object of answers")
    for gid, answers in doc.items():
        line = answers.get("declaring_line")
        if "declaring_line" in answers and line is not None and (isinstance(line, bool) or not isinstance(line, int)):
            raise ValueError(f"--judgments: {gid}'s `declaring_line` must be a line number or null")
        if "reachability" in answers and answers["reachability"] not in REACHABILITY:
            raise ValueError(f"--judgments: {gid}'s `reachability` must be one of {', '.join(REACHABILITY)}")
        if "docstring" in answers and not isinstance(answers["docstring"], (str, type(None))):
            raise ValueError(f"--judgments: {gid}'s `docstring` must be a string or null")
    return doc


def _drift_reason(entry: dict) -> str | None:
    """The drift gate's reason an export-bearing entry needs the tree, or None for one that passes."""
    category = entry.get("change_category")
    if category == "DELETED_EXPORT":
        return DRIFT_RESCOPE
    if category not in ("NEW_EXPORT", "MODIFIED_EXPORT"):
        return None
    if entry.get("provenance_completeness"):
        return DRIFT_COMPLETENESS
    match = entry.get("map_match") if isinstance(entry.get("map_match"), dict) else {}
    status = match.get("status")
    # a not-found with a candidate that has a file is a citation of another file than the map's entries: held (#824)
    held = status in ("found", "ambiguous") or status == "not-found" and any(
        isinstance(c, dict) and _norm_path(c.get("source_file")) for c in match.get("candidates") or [])
    return DRIFT_IN_MAP if held else DRIFT_NOT_IN_MAP


def _spot_check(root: Path | None, path: str | None, name: str, line: int | None, export_type: object,
                answers: dict, fold: bool = False,
                held: bool = False) -> tuple[str, int | None, bool, str | None, str | None]:
    """(outcome, the line a `moved` export moves to, whether it waits on a `declaring_line` answer, why the
    check failed, why it is `unknown`: an UNKNOWN_REASONS key). `fold` (rule R5's MOVED_EXPORT only) checks a
    bookkeeping variant its file never names against its base; any other gap judges the name as written, so a
    fabricated variant is never located at its base's line. `held` (the line is the map entry's own) keeps a
    dotted name with its own class: another class's line never moves the entry. A name the map does not hold there
    has no entry to move, and takes the one line its file gives."""
    if root is None:
        return "unknown", None, False, None, "no-source-root"
    verifier = _verifier()
    if verifier is None:
        return "unknown", None, False, None, "verifier-missing"
    if not path or line is None:
        return "unknown", None, False, None, "no-line"
    try:
        report = verifier.definition_lines_report(path, name, root, line,
                                                  export_type if isinstance(export_type, str) else None, fold, held)
    except Exception as exc:  # noqa: BLE001 - a file it cannot read, or any verifier failure: this entry only
        return "unknown", None, False, f"{type(exc).__name__}: {exc}", "spot-check-failed"
    check = report.get("line_check")
    if check == "file-missing":
        return "missing", None, False, None, None
    if check == "skipped-export-type":
        return "verified", None, False, None, None
    if check == "skipped-language":
        if "declaring_line" not in answers:
            return "unknown", None, True, None, None
        declared = answers["declaring_line"]
        if declared is None:
            return "unknown", None, False, None, "unchecked-language"
        return ("verified", None, False, None, None) if declared == line else ("moved", declared, False, None, None)
    if report.get("line_is_definition"):
        return "verified", None, False, None, None
    defs = report.get("definition_lines") or []
    if len(defs) == 1 and defs[0] != line and not report.get("move_by_hand"):
        return "moved", defs[0], False, None, None
    return "unknown", None, False, None, "several-definitions" if defs else "no-definition"


def _pinned_lines(remediation: object) -> list[int] | None:
    """The definition lines a provenance-line gap's remediation lists, `... definition line (5, 7) ...`."""
    m = _DEFINITION_LINES.search(remediation) if isinstance(remediation, str) else None
    lines = [int(n) for n in re.findall(r"\d+", m.group(1))] if m else []
    return lines or None


def _inside(root: Path | None, path: str | None) -> bool:
    """True for a relative path that stays under the source root, links resolved."""
    rel = Path(path) if path else None
    if root is None or rel is None or rel.is_absolute() or ".." in rel.parts:
        return False
    try:
        (root / rel).resolve().relative_to(root.resolve())
    except (OSError, ValueError):
        return False
    return True


def _where(path: object, line: object) -> str | None:
    file, number = _norm_path(path), _line_of(line)
    return f"{file}:{number}" if file and number is not None else None


class _GapEntry:
    """One export-bearing manifest entry as gap-records routes it."""

    def __init__(self, entry: dict, answers: dict, takes=None):
        self.entry = entry
        self.answers = answers
        self.name = _name_of(entry) or ""
        self.category = entry.get("change_category")
        match = entry.get("map_match") if isinstance(entry.get("map_match"), dict) else {}
        self.match_status = match.get("status") or "not-found"
        found = match.get("entry") if self.match_status == "found" and isinstance(match.get("entry"), dict) else None
        self.map_entry = {"source_file": found.get("source_file"), "source_line": found.get("source_line")} \
            if found else None
        self.map_export_type = found.get("export_type") if found else None
        # the map entry's own name when skf-parse-gaps matched it by its reexported_as (the gap names the public one)
        self.declared = _name_of(found) if found and _name_of(found) else self.name
        self.in_map = bool(match.get("candidates"))
        # where map_match's candidates sit, `file:line` (or the file); a placeholder with no file names none
        self.map_locations = list(dict.fromkeys(
            _where(c.get("source_file"), c.get("source_line")) or _norm_path(c.get("source_file"))
            for c in match.get("candidates") or [] if isinstance(c, dict) and _norm_path(c.get("source_file"))))
        # a cited-elsewhere or outside-scope entry's citation check: missing, its reason, or outside-scope
        self.citation_check: str | None = None
        self.cited_cause: str | None = None  # why a check at an in-scope citation pinned no line: missing, its reason
        citation = entry.get("source_citation")
        self.citation = citation if isinstance(citation, dict) else None
        self.cited_file = _norm_path(self.citation.get("file")) if self.citation else None
        # the cited file and each resolved path the brief's scope leaves out (#824): none is checked, scanned or
        # repaired from; with no brief there is no scope test (`takes` None), and nothing is left out
        self.outside_scope: list[str] = [] if takes is None else list(dict.fromkeys(
            p for p in (self.cited_file, *(_norm_path(p) for p in entry.get("resolved_paths") or []))
            if p and not takes(p)))
        self.recorded: tuple[str | None, int | None] = (None, None)  # the file and line a check read
        self.outcome: str | None = None
        self.new_line: int | None = None
        self.unknown_reason: str | None = None
        self.reextract = False
        self.record: dict | None = None  # the §4a record it matched, or took its signature from
        self.record_path: str | None = None
        self.at_declaration = False  # it took a local `export { ... }` list item's record at its declaration line
        self.signature_at: tuple[str, int] | None = None  # where a check located it: its signature's record
        self.waits = False  # on a declaring_line answer
        self.failure: str | None = None  # why its spot-check failed
        self.pre_reach: str | None = None  # the reachability --extraction answers (step 5)

    @property
    def blocking(self) -> bool:
        return _blocking(self.entry.get("severity"))

    @property
    def scoped_out(self) -> bool:
        """True for an entry route() records outside-scope (or cited-elsewhere with citation_check outside-scope)
        before anything is read for it: no in-scope citation to check and no in-scope file to scan. The drift gate
        passes it, since nothing it writes comes from the tree."""
        if self.category not in ("NEW_EXPORT", "MODIFIED_EXPORT") or self.match_status != "not-found":
            return False
        cited_out = self.cited_file is not None and self.cited_file in self.outside_scope
        if self.citation and not cited_out:  # an in-scope citation is checked
            return False
        if self.map_locations:  # with the cited file left out: cited-elsewhere, never checked; with none, as before
            return cited_out
        return bool(self.outside_scope) and not self.paths

    @property
    def paths(self) -> list[str]:
        """The resolved paths targeted re-extraction scans: each one the brief's scope takes."""
        return [p for p in (_norm_path(p) for p in self.entry.get("resolved_paths") or [])
                if p and p not in self.outside_scope]

    def check(self, root: Path | None, path: object, line: object, export_type: object) -> None:
        self.recorded = (_norm_path(path), _line_of(line))
        self.outcome, self.new_line, self.waits, self.failure, self.unknown_reason = _spot_check(
            root, self.recorded[0], self.declared, self.recorded[1], export_type, self.answers,
            self.category == "MOVED_EXPORT", self.map_entry is not None)

    def locate(self, root: Path | None) -> None:
        """Record where a check located the export (the checked file, at the recorded line or the one it moved
        to), so its signature comes from §4a's record there; never a file outside the source root."""
        line = self.new_line if self.outcome == "moved" else self.recorded[1]
        if self.outcome in ("verified", "moved") and line is not None and _inside(root, self.recorded[0]):
            self.signature_at = (self.recorded[0], line)

    def take_signature(self, blocks: dict[str, list[dict]]) -> None:
        """Take the one record of the entry's name in the block of the file it was located in that is at its line,
        else the one whose declaration_line is its line (an item of a local `export { ... }` list, whose record sits
        at the list while Test Skill cites its declaration, #1372), else the one with no line; none otherwise."""
        path, line = self.signature_at
        named = [r for r in blocks.get(path, []) if _name_of(r) in (self.name, self.declared)]
        at = [r for r in named if _line_of(r.get("location")) == line]
        declared = [] if at else [r for r in named if _line_of(r.get("declaration_line")) == line]
        at = at or declared or [r for r in named if _line_of(r.get("location")) is None]
        if len(at) == 1:
            self.record, self.record_path = at[0], path
            self.at_declaration = at is declared

    def route(self, root: Path | None, drift: bool) -> None:
        """Spot-check the entry, or send it to targeted re-extraction (see "Gap records" in the module docstring)."""
        if self.category == "DELETED_EXPORT":
            self.outcome = "rescoped"
            if self.map_entry:
                self.recorded = (_norm_path(self.map_entry["source_file"]), _line_of(self.map_entry["source_line"]))
            return
        if self.category == "MOVED_EXPORT":
            if self.map_entry is None:
                self.outcome = "unknown"
                return
            self.check(root, self.map_entry["source_file"], self.map_entry["source_line"], self.map_export_type)
            if drift and self.outcome == "moved":
                self.outcome, self.new_line, self.unknown_reason = "unknown", None, "drift-override"
            return
        if self.match_status == "found":
            self.check(root, self.map_entry["source_file"], self.map_entry["source_line"], self.map_export_type)
            self.locate(root)
            return
        if self.match_status == "ambiguous":  # several map entries of its name: no check, apply warns
            self.outcome, self.unknown_reason = "unknown", "ambiguous"
            return
        if self.citation and self.cited_file is not None and self.cited_file in self.outside_scope:
            # the brief's scope leaves the cited file out: the skill does not cover its declaration, so no check runs
            # there (#824); the fallbacks below scan only the files the scope takes
            if self.map_locations:  # the map holds its name at other files: cited elsewhere, and never checked
                self.outcome, self.unknown_reason, self.citation_check = "unknown", "cited-elsewhere", "outside-scope"
                return
            self.outcome, self.unknown_reason = "unknown", "outside-scope"
        elif self.citation:
            self.check(root, self.citation.get("file"), self.citation.get("line"), None)
            if self.waits or self.outcome in ("verified", "moved"):
                if not self.in_map:  # a citation of another file than the map's entries of its name takes none
                    self.locate(root)
                return
            self.cited_cause = "missing" if self.outcome == "missing" else self.unknown_reason
        if self.match_status == "not-found" and self.map_locations:
            # the map holds its name at other files: the cited file's declaration may be another package's, so it is
            # never re-extracted there (#824); the record keeps the check's cause, and apply warns with what to fix
            self.citation_check = "missing" if self.outcome == "missing" else self.unknown_reason
            self.outcome, self.unknown_reason = "unknown", "cited-elsewhere"
            return
        if self.outside_scope and not self.paths:
            # no file the brief's scope takes is left to scan: never in the plan (#824); the record keeps the cause of
            # a check at an in-scope citation, which apply's warning names
            self.outcome, self.unknown_reason, self.citation_check = "unknown", "outside-scope", self.cited_cause
            return
        if self.entry.get("provenance_completeness") and root is not None:
            self.reextract = True
        elif self.blocking:
            self.reextract = True
        elif self.entry.get("category") in DOCUMENT_CATEGORIES and self.paths:
            self.reextract = True
        else:
            self.outcome = "unknown"

    def match(self, blocks: dict[str, list[dict]]) -> tuple[int, int]:
        """Take the first export of the entry's name in the blocks of its resolved files, else the first whose
        `aliases` hold its name (the public name the runner gives its local name in that file); (files scanned,
        exports found in them)."""
        exports = 0
        aliased: tuple[dict, str] | None = None
        for path in self.paths:
            for record in blocks.get(path, []):
                exports += 1
                if self.record is None and _name_of(record) == self.name:
                    self.record, self.record_path = record, path
                elif aliased is None and isinstance(record.get("aliases"), list) and self.name in record["aliases"]:
                    aliased = (record, path)
        if self.record is None and aliased is not None:
            self.record, self.record_path = aliased
        if self.record is not None:
            self.outcome = "re-extracted"
        return len(self.paths), exports

    @property
    def located(self) -> bool:
        return self.outcome in ("verified", "moved", "re-extracted")

    @property
    def reachability(self) -> str | None:
        """The public-reachability answer: --extraction's, else the --judgments one, else None."""
        return self.pre_reach or self.answers.get("reachability")

    @property
    def internal(self) -> bool:
        return self.category == "NEW_EXPORT" and self.reachability == "internal-unreachable"

    def pre_answer(self, reach: "_Reachability | None") -> None:
        """Take --extraction's reachability for a located NEW_EXPORT, at the file it was located in."""
        if reach is None or self.category != "NEW_EXPORT" or not self.located:
            return
        path = self.record_path if self.outcome == "re-extracted" else self.recorded[0]
        names = [n for n in (self.name, self.declared, _name_of(self.record) if self.record else None) if n]
        self.pre_reach = reach.answer(list(dict.fromkeys(names)), path)

    def needs(self) -> list[str]:
        """The answers the entry still waits on once routed."""
        want = []
        if self.category == "NEW_EXPORT" and self.located and self.reachability is None:
            want.append("reachability")
        if self.outcome == "re-extracted" and "docstring" not in self.answers:
            want.append("docstring")
        return want

    def new_location(self) -> str | None:
        if self.outcome == "moved":
            return _where(self.recorded[0], self.new_line)
        if self.outcome == "re-extracted":
            return (self.record or {}).get("location")
        return None

    def signature(self) -> dict | None:
        """The record a located export takes its signature from, or None."""
        return self.record if self.signature_at and not self.internal else None

    def verification(self) -> dict:
        signed = self.signature() or {}
        recorded = _where(*self.recorded)
        elsewhere = self.outcome == "unknown" and self.unknown_reason == "cited-elsewhere"
        outside = self.outcome == "unknown" and self.unknown_reason == "outside-scope"
        if self.outcome == "re-extracted":
            citation = self.new_location()
        elif self.outcome in ("verified", "moved", "missing", "rescoped") and recorded:
            citation = recorded
        else:
            citation = "unknown"
        return {
            "export_name": self.name,
            "gap_category": self.category,
            "severity": self.entry.get("severity"),
            "verification": self.outcome,
            "in_map": self.in_map,
            "map_entry": self.map_entry,
            "provenance_citation": citation,
            "source_citation": self.citation,
            "new_location": self.new_location(),
            "unknown_reason": self.unknown_reason if self.outcome == "unknown" else None,
            "citation_check": self.citation_check if elsewhere or outside else None,
            "map_locations": self.map_locations if elsewhere else None,
            "outside_scope": self.outside_scope or None,  # whatever the outcome: each file the scope left out
            "pinned_definition_lines": _pinned_lines(self.entry.get("remediation"))
            if self.category == "MOVED_EXPORT" else None,
            "resolution_source": "remediation-paths" if self.outcome == "re-extracted" else None,
            "reachability": self.reachability if self.category == "NEW_EXPORT" and self.located else None,
            "export_type": signed.get("type", signed.get("export_type")),
            "params": signed.get("params", signed.get("parameters")),
            "return_type": signed.get("return_type"),
            "extraction_method": signed.get("extraction_method"),
            "ast_node_type": signed.get("ast_node_type"),
            # an item of a local `export { ... }` list, taken at its declaration or at the list: the runner reads no
            # params or return_type for it, so apply keeps a null one unset
            "declaration_line": _line_of(signed.get("declaration_line")) if signed else None,
        }

    def label(self, provenance: list[dict]) -> str:
        """T1, T1-low or unlabeled: the confidence_breakdown bin of the entry."""
        if self.internal:
            return "unlabeled"
        method = None
        if self.outcome == "re-extracted":
            method = (self.record or {}).get("extraction_method")
        elif self.map_entry is not None:
            file, line = _norm_path(self.map_entry["source_file"]), _line_of(self.map_entry["source_line"])
            for entry in provenance:
                if (_name_of(entry) == self.declared and _file_of(entry) == file
                        and _line_of(entry.get("source_line")) == line):
                    method = entry.get("extraction_method")
                    break
        elif self.located and self.category in ("NEW_EXPORT", "MODIFIED_EXPORT"):
            method = "source-read"  # a pinned cited export the map lacks: write.md §3 writes it source-read
        if method in ("ast-grep", "ast_bridge"):
            return "T1"
        if method in ("source-read", "source_reading"):
            return "T1-low"
        return "unlabeled"


class _Reachability:
    """The public-reachability answers the whole-scope recipe runner's JSON gives (gap-records --extraction; see
    step 5 of "Gap records" in the module docstring)."""

    def __init__(self, extraction: object):
        if not isinstance(extraction, dict):
            raise ValueError("--extraction must hold a JSON object: the recipe runner's output")
        diff = extraction.get("entry_point_diff")
        points = extraction.get("entry_points") if isinstance(extraction.get("entry_points"), dict) else {}
        # no diff, an incomplete run or one with errors: nothing is pre-answered
        self.usable = isinstance(diff, dict) and extraction.get("status") != "incomplete" \
            and not extraction.get("errors")
        diff = diff if isinstance(diff, dict) else {}
        inventory = _inventory()
        # skf-extraction-inventory.py's pair rule, with no barrel gate: `extraction_gaps` rows are no public pair here
        self.surface = inventory._PublicSurface({k: diff.get(k) for k in ("public", "other_definitions")}, {})
        self.families = inventory._FAMILY_OF_EXTENSION
        self.gaps = inventory._PublicSurface({"extraction_gaps": diff.get("extraction_gaps")}, {}).pairs
        # an unresolved item that names one name answers nothing about any other pair (public_surface's rule)
        self.unresolved = bool(inventory.unresolved_items(extraction)[0])
        self.internal = {(item.get("name"), _norm_path(item.get("source_file")))
                         for item in diff.get("internal") or [] if isinstance(item, dict)}
        self.in_scope = {_norm_path(f) for f in extraction.get("files_in_scope_list") or []}
        self.no_recipe = {_norm_path(f) for f in extraction.get("files_without_recipes_list") or []}

    def answer(self, names: list[str], path: str | None) -> str | None:
        """`public`, `internal-unreachable`, or None (asked) for an export located at `path` under `names`."""
        if not self.usable or not path:
            return None
        family = self.families.get(os.path.splitext(path)[1].lower())
        if any((n, path) in self.surface.pairs or (family, n) in self.surface.unfiled for n in names):
            return "public"
        if self.unresolved or any((n, path) in self.gaps for n in names):
            return None
        if path not in self.in_scope or path in self.no_recipe:
            return None
        return "internal-unreachable" if any((n, path) in self.internal for n in names) else None


def gap_records(manifest: dict, provenance: dict | None, *, source_root: Path | None, drift_status: str = "ok",
                judgments: dict | None = None, remediation: dict | None = None, plan: bool = False,
                tier: str | None = None, scope=None, extraction: object = None) -> tuple[dict | None, dict]:
    """(reextract-records.json or None, the summary): see "Gap records" in the module docstring. `scope` is the
    brief's (_brief_scope), or None for a skill with no brief; `extraction` the whole-scope runner's JSON, or None."""
    reach = _Reachability(extraction) if extraction is not None else None
    if not isinstance(manifest, dict) or not isinstance(manifest.get("entries"), list):
        raise ValueError("the change manifest has no `entries` array: is it translate's output?")
    entries = [e for e in manifest["entries"] if isinstance(e, dict)]
    judgments = judgments or {}
    root = source_root if source_root is not None and source_root.is_dir() else None
    forwarded = [{"gap_id": e.get("gap_id"), "change_category": e.get("change_category")}
                 for e in entries if e.get("change_category") not in EXPORT_CATEGORIES]
    takes = None if scope is None else _scope_test(scope, provenance, source_root)
    routed = [_GapEntry(e, judgments.get(e.get("gap_id")) or {}, takes) for e in entries
              if e.get("change_category") in EXPORT_CATEGORIES]
    drift = drift_status == "overridden"
    if drift:
        blocked = [{"gap_id": g.entry.get("gap_id"), "name": g.name, "change_category": g.category,
                    "severity": g.entry.get("severity"), "reason": _drift_reason(g.entry)}
                   for g in routed if _drift_reason(g.entry) and not g.scoped_out]  # nothing is read for it
        if blocked:
            return None, {"status": "drift-blocked", "drift_blocked": blocked}
    bare = [g.name for g in routed if g.category == "DELETED_EXPORT" and not (
        isinstance(g.entry.get("rescope"), dict) and g.entry["rescope"].get("amendment")
        and g.entry["rescope"].get("exclude"))]
    if bare:
        return None, {"status": "blocked", "rescope_without_amendment": bare}
    warnings = []
    if root is not None and _verifier() is None:
        warnings.append(VERIFIER_MISSING)
    for g in routed:
        g.route(root, drift)
        g.pre_answer(reach)
    warnings += [f"provenance: spot-check failed for {g.name}: {g.failure}" for g in routed if g.failure]
    waiting = [{"gap_id": g.entry.get("gap_id"), "name": g.name, "needs": ["declaring_line"],
                "file": g.recorded[0], "line": g.recorded[1]} for g in routed if g.waits]
    if waiting:
        return None, {"status": "needs-judgment", "needs_judgment": waiting, "warnings": warnings}
    to_scan = [g for g in routed if g.reextract]
    located = [g for g in routed if g.signature_at and not g.internal]  # an internal export takes no signature
    files = list(dict.fromkeys([p for g in to_scan for p in g.paths] + [g.signature_at[0] for g in located]))
    if plan:
        return None, {"status": "planned", "reextract": {
            "entries": [{"gap_id": g.entry.get("gap_id"), "name": g.name, "severity": g.entry.get("severity"),
                         "resolved_paths": g.paths} for g in to_scan], "files": files,
            "signatures": [{"gap_id": g.entry.get("gap_id"), "name": g.name, "file": g.signature_at[0],
                            "line": g.signature_at[1]} for g in located]}, "warnings": warnings}
    blocks: dict[str, list[dict]] = {}
    scanned = 0
    targeted_files = {p for g in to_scan for p in g.paths}
    signature_files = {g.signature_at[0] for g in located}
    if files:
        if remediation is None:
            raise ValueError("gap-records has files to match (targeted re-extraction, or a located export's "
                             "signature): pass --remediation-records, the output of `records` over them")
        if not isinstance(remediation, dict) or not isinstance(remediation.get("files"), list):
            raise ValueError("--remediation-records has no `files` array: is it the output of `records`?")
        for block in remediation["files"]:
            if isinstance(block, dict) and _norm_path(block.get("file_path")):
                scanned += 1
                blocks.setdefault(_norm_path(block["file_path"]), []).extend(
                    r for r in block.get("exports") or [] if isinstance(r, dict))
    unresolved = []
    for g in to_scan:
        files_scanned, found = g.match(blocks)
        if g.record is not None:
            g.pre_answer(reach)
            continue
        if g.outside_scope:  # none of the files the scope takes holds it, and a file it leaves out may (#824)
            g.outcome, g.unknown_reason, g.citation_check = "unknown", "outside-scope", g.cited_cause
            continue
        if not g.blocking and g.entry.get("category") in DOCUMENT_CATEGORIES:
            g.outcome = "unknown"
            continue
        unresolved.append({"gap_id": g.entry.get("gap_id"), "name": g.name, "severity": g.entry.get("severity"),
                           "remediation_paths": g.entry.get("remediation_paths") or [],
                           "rejected_paths": g.entry.get("rejected_paths") or [],
                           "files_scanned": files_scanned, "exports_found_in_scan": found})
    if unresolved:
        return None, {"status": "unresolved", "unresolved": unresolved, "warnings": warnings}
    for g in located:
        g.take_signature(blocks)
    needs = [{"gap_id": g.entry.get("gap_id"), "name": g.name, "needs": g.needs(),
              "file": _location(g.new_location())[0] if g.outcome != "verified" else g.recorded[0],
              "line": _location(g.new_location())[1] if g.outcome != "verified" else g.recorded[1]}
             for g in routed if g.needs()]
    if needs:
        return None, {"status": "needs-judgment", "needs_judgment": needs, "warnings": warnings}
    warnings += [f"provenance: {g.name}: located at {g.signature_at[0]}:{g.signature_at[1]}, but no record of it "
                 f"there; signature not repaired" for g in located if g.record is None]
    kept: dict[str, list[dict]] = {}
    for g in routed:
        if g.record is None or g.internal:
            continue
        record = dict(g.record)
        record.pop("public", None)  # a repair documents and maps every record: the mark is a normal update's
        record.pop("aliases", None)  # the match is made: the copy names the one it took
        if _name_of(record) != g.name:  # matched by its public name: documented under it, its own name as `local`
            record = {"name": g.name, "local": _name_of(record),
                      **{k: v for k, v in record.items() if k not in ("name", "export_name", "local")}}
        if g.outcome == "re-extracted" and g.answers.get("docstring") is not None:
            record["docstring"] = g.answers["docstring"]  # a located export's signature record asks none
        if g.at_declaration:  # merge documents the declaration it was located at, not the `export { ... }` list
            record["location"] = _where(g.record_path, record.get("declaration_line"))
            if isinstance(record.get("declaration_signature_line"), str) and record["declaration_signature_line"]:
                record["signature"] = record["declaration_signature_line"]
        block = kept.setdefault(g.record_path, [])
        location = record.get("location")
        same = next((r for r in block if (_name_of(r) == _name_of(record) and r.get("location") == location
                                          if location is not None else r == record)), None)
        if same is None:
            block.append(record)
        elif same.get("docstring") is None and record.get("docstring") is not None:
            same["docstring"] = record["docstring"]
    breakdown = {"T1": 0, "T1-low": 0, "unlabeled": 0, "T2": 0}
    provenance_entries = _entries_of(provenance)
    for g in routed:
        breakdown[g.label(provenance_entries)] += 1
    breakdown["unlabeled"] += len(forwarded)
    records = {
        "mode": "gap-driven",
        "files_extracted": scanned,
        "exports_extracted": len(entries),
        "confidence_breakdown": breakdown,
        "verification": [{"gap_id": g.entry.get("gap_id"), **g.verification()} for g in routed],
        "files": [{"file_path": path, "exports": exports} for path, exports in kept.items()],
    }
    matched = [g for g in to_scan if g.record is not None]
    scanned_paths = set(blocks)
    targeted = {"resolved_count": len(matched), "files_scanned": len(scanned_paths & targeted_files),
                "signature_files_scanned": len(scanned_paths & signature_files),
                "exports_matched": len({(g.record_path, _name_of(g.record)) for g in matched}),
                "tier": tier} if to_scan or located else None
    summary = {
        "status": "written",
        "gap_count": len(entries),
        "files_extracted": scanned,
        "exports_extracted": len(entries),
        "confidence_breakdown": breakdown,
        "counts": {**{outcome: sum(1 for g in routed if g.outcome == outcome and not g.internal)
                      for outcome in OUTCOMES}, "reclassified": sum(1 for g in routed if g.internal)},
        "reclassified": [g.name for g in routed if g.internal],
        "forwarded": forwarded,
        "targeted_reextraction": targeted,
        "warnings": warnings,
    }
    return records, summary


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def _category_c(args: argparse.Namespace, own: dict | None) -> dict | None:
    """Category C from --category-c and --ccc-pairs, else the input's own
    (`own`, None when there is none). Raises ValueError."""
    if not args.category_c and not args.ccc_pairs:
        return own
    cat_c = dict(own or {})
    if args.category_c:
        doc = _load_helper_file(Path(args.category_c), "--category-c file", "category_c")
        if not isinstance(doc["category_c"], dict):
            raise ValueError(f"--category-c file {args.category_c} has no `category_c` object")
        cat_c = dict(doc["category_c"])
    if args.ccc_pairs:
        pairs = _load_json_file(Path(args.ccc_pairs), "--ccc-pairs file")
        if not isinstance(pairs, dict):
            raise ValueError(f"--ccc-pairs file {args.ccc_pairs} must hold a JSON object")
        for key in ("renamed_files", "renamed_exports"):
            cat_c[key] = list(_get_list(cat_c, key)) + [p for p in _get_list(pairs, key) if isinstance(p, dict)]
    return cat_c


def _payload(args: argparse.Namespace) -> dict:
    """The category JSON of a build or deletion-ratio call: the input with
    the helper files' slices assembled in. Raises ValueError."""
    payload = _load_input(Path(args.input) if args.input else None)
    cat_c = _category_c(args, payload.get("category_c") if isinstance(payload.get("category_c"), dict) else None)
    if cat_c is not None:
        payload = {**payload, "category_c": cat_c}
    category_a_doc = (
        _load_helper_file(Path(args.category_a), "--category-a file", "category_a") if args.category_a else None
    )
    diff = _load_helper_file(Path(args.category_b_diff), "--category-b-diff file", "removed") \
        if args.category_b_diff else None
    return assemble(payload, category_a_doc=category_a_doc, diff=diff)


def docs_only_manifest(doc_hashes: dict) -> dict:
    """A docs-only skill's change manifest from compare-hashes' output.

    Its counts also give the documents tracked (all four lists), unchanged and
    not checked (fetch_failed plus skipped_null_hash), so a no-change report
    says how many it compared (#1267).
    """
    def urls(key: str) -> list[str]:
        return [e["url"] for e in _get_list(doc_hashes, key) if isinstance(e, dict) and isinstance(e.get("url"), str)]

    changed, failed = urls("changed"), urls("fetch_failed")
    unchanged, skipped = urls("unchanged"), urls("skipped_null_hash")
    return {"mode": "docs-only", "no_changes": not changed, "changed_urls": changed, "fetch_failed": failed,
            "counts": {"docs_changed": len(changed), "docs_fetch_failed": len(failed),
                       "docs_tracked": len(changed) + len(unchanged) + len(failed) + len(skipped),
                       "docs_unchanged": len(unchanged), "docs_not_checked": len(failed) + len(skipped)}}


def _category_d(args: argparse.Namespace) -> dict | None:
    """Category D from --file-compare (typed by --provenance-map) and --new-files, else None. Raises ValueError."""
    if not args.file_compare and not args.new_files:
        if args.provenance_map:
            raise ValueError("--provenance-map goes with --file-compare")
        return None
    if args.file_compare and not args.provenance_map:
        raise ValueError("--file-compare needs --provenance-map, which types each row by its file_entries[] row")
    compare = _load_helper_file(Path(args.file_compare), "--file-compare file", "comparisons") \
        if args.file_compare else None
    new_files = _load_helper_file(Path(args.new_files), "--new-files file", "new_files") if args.new_files else None
    provenance = _load_json_file(Path(args.provenance_map), "--provenance-map file") if args.provenance_map else None
    if provenance is not None and not isinstance(provenance, dict):
        raise ValueError(f"--provenance-map file {args.provenance_map} must hold a JSON object")
    return category_d_from_files(compare, new_files, provenance)


def _cmd_build(args: argparse.Namespace) -> int:
    try:
        if args.doc_hashes:
            if (args.input or args.category_a or args.category_b_diff or args.category_c or args.ccc_pairs
                    or args.file_compare or args.new_files or args.provenance_map):
                raise ValueError("--doc-hashes takes no other input")
            doc_hashes = _load_helper_file(Path(args.doc_hashes), "--doc-hashes file", "changed")
            manifest = docs_only_manifest(doc_hashes)
        else:
            payload = _payload(args)
            cat_d = _category_d(args)
            if cat_d is not None:
                payload = {**payload, "category_d": cat_d}
            manifest = build_manifest(payload)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    json.dump(manifest, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


def _cmd_deletion_ratio(args: argparse.Namespace) -> int:
    try:
        payload = _payload(args)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    prov_path = Path(args.provenance_map)
    if not prov_path.is_file():
        print(f"error: provenance-map not found: {prov_path}", file=sys.stderr)
        return 1
    try:
        provenance = json.loads(prov_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"error: provenance-map is not valid JSON: {exc}", file=sys.stderr)
        return 1
    try:
        result = compute_deletion_ratio(payload, provenance)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    json.dump(result, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


def _optional_json(value: str | None, what: str):
    return _load_json_file(Path(value), what) if value else None


def _emit(result: dict, output: str | None) -> None:
    if output:
        _write_json_atomic(Path(output), result)
        print(json.dumps({"status": "ok", "output": output}))
    else:
        json.dump(result, sys.stdout, indent=2)
        sys.stdout.write("\n")


def _cmd_rename_candidates(args: argparse.Namespace) -> int:
    try:
        category_a_doc = _load_helper_file(Path(args.category_a), "--category-a file", "category_a")
        diff = _load_helper_file(Path(args.category_b_diff), "--category-b-diff file", "removed") \
            if args.category_b_diff else None
        provenance = _load_json_file(Path(args.provenance_map), "--provenance-map file")
        sizes_commit = args.sizes_commit
        if args.metadata:
            recorded = (_metadata_in(args.metadata, "--metadata file") or {}).get("source_commit")
            sizes_commit = recorded if isinstance(recorded, str) else None
        result = rename_candidates(
            category_a_doc, diff, provenance,
            _optional_json(args.extraction, "--extraction file"),
            _optional_json(args.export_details, "--export-details file"),
            args.tier,
            source_root=Path(args.source_root) if args.source_root else None,
            sizes_commit=sizes_commit or None,
        )
        _emit(result, args.output)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"error: cannot write {args.output}: {exc}", file=sys.stderr)
        return 1
    return 0


def _apply_categories(args: argparse.Namespace) -> dict | None:
    """The category JSON apply reads: --input, with --category-c and --ccc-pairs in place of its category_c."""
    categories = _optional_json(args.input, "--input file")
    if categories is not None and not isinstance(categories, dict):
        raise ValueError("--input file must hold a JSON object")
    own = (categories or {}).get("category_c")
    cat_c = _category_c(args, own if isinstance(own, dict) else None)
    if cat_c is None:
        return categories
    return {**(categories or {}), "category_c": cat_c}


def _metadata_in(path: str | None, what: str = "--metadata-in file") -> dict | None:
    """The skill's metadata.json, an object: apply's --metadata-in, or rename-candidates' --metadata."""
    if not path:
        return None
    metadata = _load_json_file(Path(path), what)
    if not isinstance(metadata, dict):
        raise ValueError(f"{what} must hold a JSON object (the skill's metadata.json)")
    return metadata


_BESIDE: dict = {}


def _beside(filename: str, need: str):
    """A helper of this folder, loaded once as skf-extraction-inventory.py loads it, so create-skill and update-skill
    write a field one way. Raises ValueError, one line, when it cannot be loaded or has no `need`."""
    if filename not in _BESIDE:
        path = Path(__file__).resolve().parent / filename
        cannot = f"cannot load {path.name} beside {Path(__file__).name}"
        if not path.is_file():
            raise ValueError(f"{cannot}: it is missing; {SETUP_REMEDY}")
        spec = importlib.util.spec_from_file_location(path.stem.replace("-", "_"), path)
        if spec is None or spec.loader is None:
            raise ValueError(f"{cannot}: {SETUP_REMEDY}")
        module = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(module)
        except (ImportError, SyntaxError, OSError) as exc:
            raise ValueError(f"{cannot} ({type(exc).__name__}: {' '.join(str(exc).split())}): "
                             f"{SETUP_REMEDY}") from exc
        if not callable(getattr(module, need, None)):
            raise ValueError(f"{cannot}: it has no {need}; {SETUP_REMEDY}")
        _BESIDE[filename] = module
    return _BESIDE[filename]


def _quick_metadata():
    """skf-render-quick-metadata.py: its probe_skf_version reads the installed SKF's version."""
    return _beside("skf-render-quick-metadata.py", "probe_skf_version")


def _description_guard():
    """skf-description-guard.py: its read_description reads a SKILL.md's frontmatter description."""
    return _beside("skf-description-guard.py", "read_description")


def _source_root():
    """skf-source-root.py: its record* functions write the form of a recorded source path."""
    return _beside("skf-source-root.py", "record_repo")


def _record_source_paths(doc: dict, project_root: str | Path | None, old=None, new=None, page=None) -> None:
    """Put the source_root and source_repo `doc` holds (metadata.json or the provenance map) in the recorded form;
    `page` says whether they are the address of one (without_login). With `new`, the folder this run read, a source_repo
    that named `old` (metadata.json's source_root) names it, and so does the source_root beside it: a local source that
    moved. A repository names no folder, so it stays."""
    try:
        if new and "source_repo" in doc:
            there = _source_root().moved(doc["source_repo"], old, new, project_root)
            if there != doc["source_repo"]:
                doc.update({"source_repo": there, **({"source_root": str(new)} if "source_root" in doc else {})})
        for key, write in (("source_root", _source_root().record), ("source_repo", _source_root().record_repo)):
            if key in doc:
                doc[key] = write(doc[key], project_root, page=page)
    except ImportError as exc:
        raise ValueError(f"{exc}; {SETUP_REMEDY}") from exc


def _record_metadata_paths(out: dict, project_root: str | Path | None, old=None, new=None) -> list[tuple]:
    """Put each source path metadata.json holds in the recorded form (`old` and `new` as _record_source_paths takes
    them), in `out`, whose nested values are replaced, never changed. The (name, value) pairs of what it then holds."""
    docs_only = _source_root().is_docs_only(out)
    _record_source_paths(out, project_root, old, new, docs_only)
    paths = [(key, out.get(key)) for key in ("source_root", "source_repo")]
    if isinstance(out.get("upstream_files"), dict):  # the license step, which writes it, does not run under an override
        out["upstream_files"] = dict(out["upstream_files"])
        _record_source_paths(out["upstream_files"], project_root, old, new, False)
        paths.append(("upstream_files.source_repo", out["upstream_files"].get("source_repo")))
    if isinstance(out.get("doc_sources"), list):
        def written(entry):
            if not isinstance(entry, dict):
                return entry
            url = entry.get("url")
            if entry.get("detected_via") == "readme_always":
                url = _source_root().record(_source_root().moved(url, old, new, project_root, files=True), project_root)
            elif not docs_only:  # else the URL the skill cites, by which the next update compares the document
                url = _source_root().without_login(url, page=True)
            return {**entry, "url": url} if url != entry.get("url") else entry

        out["doc_sources"] = [written(entry) for entry in out["doc_sources"]]
        paths += [("doc_sources[].url", entry.get("url")) for entry in out["doc_sources"] if isinstance(entry, dict)]
    return paths


def _record_map_paths(out: dict, project_root: str | Path | None, old=None, new=None, page=None) -> list[tuple]:
    """_record_metadata_paths for the provenance map, with the `page` of the metadata.json beside it."""
    _record_source_paths(out, project_root, old, new, page)
    return [(key, out.get(key)) for key in ("source_root", "source_repo")]


def _absolute_path_warning(written: str, paths: list[tuple]) -> list[str]:
    """The one warning that names each field of `paths`, (name, value) pairs, that still holds an absolute path."""
    held = list(dict.fromkeys(name for name, value in paths for item in (value if isinstance(value, list) else [value])
                              if _source_root().is_absolute(item)))
    return [f"{written}: {', '.join(held)} still hold{'s' if len(held) == 1 else ''} an absolute path, which names a "
            f"folder of one machine: SKF shortens only a path inside the project or under the home folder of whoever "
            f"runs the update, and a document the brief lists keeps its URL"] if held else []


def _skill_description(path: str) -> str:
    """The frontmatter description of --skill-md (the merged SKILL.md), as skf-description-guard.py's
    read_description returns it, unstripped. Raises ValueError, one line, when the file cannot be read, has no
    frontmatter description or a blank one, or the guard cannot be loaded."""
    guard = _description_guard()
    skill_md = Path(path)
    try:
        description, _hash = guard.read_description(skill_md)
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        # a YAML error's message spans lines: one stderr line, as the step's halt reads it
        raise ValueError(f"--skill-md: cannot read the description of {skill_md.as_posix()}: "
                         f"{' '.join(str(exc).split())}") from exc
    if not description.strip():
        raise ValueError(f"--skill-md: the description of {skill_md.as_posix()} is empty")
    return description


_MANUAL_RE = re.compile(r"<!--\s*\[(/?)MANUAL:((?:(?!<!--)[^\]])+)\]\s*-->")


def _manual_blocks(text: str) -> list[tuple[int, int, str]]:
    """(start, end, name) of each [MANUAL] block, its two markers in it: an opening one with the first closing one of
    its name behind it, as find_manual_blocks of skf-hash-content.py pairs them."""
    closed, blocks = {}, []
    for mark in reversed(list(_MANUAL_RE.finditer(text))):
        name = mark[2].strip()
        if mark[1]:
            closed[name] = mark.end()
        elif name in closed:
            blocks.append((mark.start(), closed[name], name))
    return blocks[::-1]


def _drop_login(package: Path, metadata: dict) -> list[str]:
    """Take the login of each address that `metadata`, as the update found it, records out of the package's Markdown,
    [MANUAL] blocks and links excepted. Returns the files it changed. The Markdown of a docs-only skill stays as it is:
    the next update compares a document by the address the skill cites."""
    rules, changed = _source_root(), []
    known = [(each, rules.without_login(each, page=page)) for each, page in rules.recorded_addresses(metadata)]
    files = (package / "SKILL.md", package / "context-snippet.md", *sorted(
        (path for path in package.glob("references/**/*") if path.suffix.lower() == ".md"),
        key=lambda path: path.parts))
    for path in files if any(was != now for was, now in known) and not rules.is_docs_only(metadata) else ():
        if not path.is_file() or path.is_symlink():
            continue
        text = path.read_bytes().decode("utf-8", "surrogateescape")
        clean, end = "", 0
        for start, stop, _ in _manual_blocks(text):
            clean += rules.cut(text[end:start], *known) if start > end else ""
            clean += text[max(start, end):stop]  # a block can start inside another one, and end behind it
            end = max(end, stop)
        clean += rules.cut(text[end:], *known)
        if clean != text:
            _write_atomic(path, clean.encode("utf-8", "surrogateescape"), keep_stat=True)
            changed.append(path.relative_to(package).as_posix())
    return changed


def _login_warnings(package: Path, before: dict, after: dict, changed: list[str]) -> list[str]:
    """What an update says of the logins `before`, the metadata.json it found, held: the files it took one out of, and
    each file that holds one still, by the rule Export Skill has."""
    rules, left = _source_root(), _source_root().files_with_login(package, after)
    was, now = rules.recorded_addresses(before), rules.recorded_addresses(after)
    cleaned = [*(() if "metadata.json" in left or was == now else ("metadata.json",)), *changed]
    notes = [f"source-login: this update took the login of a source address out of {', '.join(cleaned)}. The skill's "
             "forge data folder, its older version folders, the git history and each published copy can still hold it: "
             "when it was a password or a token, renew it"] if cleaned and any(
                 rules.without_login(each, page=page) != each for each, page in was) else []
    lines = [f"{name} (line {', '.join(map(str, found[:5]))})" for name, found in left.items()]
    return notes + ([f"source-login-kept: {', '.join(lines)} still hold{'s' if len(left) == 1 else ''} the login or "
                     "the key of a source address. An update leaves your [MANUAL] blocks, linked files and the pages "
                     "that a skill built from documentation alone cites as they are: take it out by hand, or build the "
                     "skill again, and renew that password or token"] if left else [])


def _runner_ast_grep(path: str | None) -> str | None:
    """The ast-grep version the recipe runner's output (--extraction) records: "unknown" when it records none but
    holds an export ast-grep matched, and None when ast-grep did not run (no export it matched, as in the
    {"exports": []} step 2 writes when the runner cannot run)."""
    if not path:
        return None
    extraction = _load_json_file(Path(path), "--extraction file")
    if not isinstance(extraction, dict):
        raise ValueError("--extraction file must hold a JSON object (the recipe runner's output)")
    ast_grep = extraction.get("ast_grep")
    version = _tool_version(ast_grep.get("version")) if isinstance(ast_grep, dict) else None
    if version is not None:
        return version
    exports = extraction.get("exports") if isinstance(extraction.get("exports"), list) else []
    matched = any(isinstance(e, dict) and e.get("extraction_method") == "ast-grep" for e in exports)
    return "unknown" if matched else None


def _cmd_metadata(args: argparse.Namespace) -> int:
    target = Path(args.metadata)
    try:
        skf_version = _quick_metadata().probe_skf_version(args.skf_root) if args.skf_root else None
        before = _load_json_file(target, "--metadata file")
        metadata, summary = update_metadata(
            before, _load_json_file(Path(args.lists), "--lists file"),
            _load_json_file(Path(args.stats), "--stats file"), version=args.version,
            generation_date=args.generation_date, source_commit=args.source_commit, source_ref=args.source_ref,
            source_root=args.source_root, skf_version=skf_version, skf_root=args.skf_root,
            ast_grep_version=_runner_ast_grep(args.extraction), qmd_version=args.qmd_version,
            description=_skill_description(args.skill_md), project_root=args.project_root)
        package = Path(args.skill_md).parent
        if changed := _drop_login(package, before):
            metadata["description"] = _skill_description(args.skill_md)
        _write_json_atomic(target, metadata)
        summary["warnings"] += _login_warnings(package, before, metadata, changed)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"error: cannot write {args.metadata}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"status": "written", "metadata": target.as_posix(), "version": metadata["version"],
                      "exports": len(metadata["exports"]), "scripts": len(metadata.get("scripts") or []),
                      "assets": len(metadata.get("assets") or []), "tool_versions": metadata["tool_versions"],
                      **summary}))
    return 0


def _json_items(text: str, start: int) -> list[tuple]:
    """(key or index, value, start, end) of each item of the object or array that starts at `start` in `text`, valid
    JSON."""
    decoder, blank = json.JSONDecoder(), re.compile(r"[ \t\n\r]*")
    items: list[tuple] = []
    at = blank.match(text, start + 1).end()
    while text[at] not in "}]":
        key = len(items)
        if text[start] == "{":
            key, at = decoder.raw_decode(text, at)
            at = blank.match(text, blank.match(text, at).end() + 1).end()  # past the colon
        value, end = decoder.raw_decode(text, at)
        items.append((key, value, at, end))
        at = blank.match(text, end).end()
        if text[at] == ",":
            at = blank.match(text, at + 1).end()
    return items


def _path_edits(text: str, start: int, recorded, name: str = "") -> list[tuple]:
    """(field, start, end, JSON string) of each absolute path in the JSON value at `start` of `text` that `recorded`,
    the same value with its paths in the recorded form, holds in a short one."""
    edits: list[tuple] = []
    for key, value, at, end in _json_items(text, start):
        short = recorded[key]
        field = f"{name}[]" if isinstance(key, int) else f"{name}.{key}" if name else key
        if value == short:
            continue
        if isinstance(value, (dict, list)):
            edits += _path_edits(text, at, short, field)
        elif _source_root().is_absolute(value) and not _source_root().is_absolute(short):
            edits.append((field, at, end, json.dumps(short, ensure_ascii=text[at:end].isascii())))
    return edits


def _stacks_recording(forge_data: Path, digest: str) -> tuple[list[str], list[str]]:
    """(the compose-mode stacks whose provenance map records `digest` as a member's metadata_hash, the maps that cannot
    be read), each by the folder of its map ({name}/{version}, or {name}) below the forge data folder."""
    stacks: list[str] = []
    unread: list[str] = []

    def folder(path) -> str:
        return Path(path).relative_to(forge_data.parent).as_posix()

    for top, dirs, files in os.walk(forge_data, onerror=lambda exc: unread.append(folder(exc.filename)),
                                    followlinks=True):
        if len(Path(top).relative_to(forge_data).parts) == 2:
            dirs.clear()
        if "provenance-map.json" not in files:
            continue
        try:
            doc = json.loads((Path(top) / "provenance-map.json").read_bytes())
            members = doc.get("constituents") if isinstance(doc, dict) else doc
            if members is not None and not isinstance(members, list):
                raise ValueError("constituents is no list")
        except (OSError, ValueError, RecursionError):
            unread.append(folder(top))
            continue
        # the prefix is the algorithm's name, which an older map may leave out
        if any(isinstance(m, dict) and str(m.get("metadata_hash")).split(":")[-1] == digest for m in members or []):
            stacks.append(folder(top))
    return sorted(stacks), sorted(unread)


def _unique_keys(pairs: list[tuple]) -> dict:
    """json.loads's object_pairs_hook that refuses a repeated key: a reader takes its last value, an edit meets each."""
    seen: set = set()
    for key, _value in pairs:
        if key in seen:
            raise ValueError(f"one object in it holds the key `{key}` twice; remove the wrong one by hand")
        seen.add(key)
    return dict(pairs)


def shorten_paths(metadata: Path, provenance_map: Path | None, forge_data: Path, project_root: str | Path,
                  read_only: bool = False) -> tuple[list[str], list[str]]:
    """Shorten the absolute source paths of a skill whose update found no change. Returns (the names of the files it
    rewrote, the warnings) (see "Shorten paths" in the module docstring)."""
    written: list[str] = []
    warnings: list[str] = []
    unshortened: list[str] = []
    edited: list[tuple] = []
    linked: list[tuple] = []
    digest = None
    for path, prefix, record in ((metadata, "metadata", _record_metadata_paths),
                                 (provenance_map, "provenance", _record_map_paths)):
        if path is None:
            continue
        try:
            raw = path.read_bytes()
            text = raw.decode("utf-8")
            doc = json.loads(text.removeprefix("\ufeff"), object_pairs_hook=_unique_keys)
            if not isinstance(doc, dict):
                raise ValueError("not a JSON object")
            link = path.is_symlink() or path.stat().st_nlink > 1
            if path is metadata:
                digest = hashlib.sha256(raw).hexdigest()
            unshortened += _absolute_path_warning(prefix, record(doc, project_root))
            edits = _path_edits(text, text.index("{"), doc)
        except (OSError, ValueError, RecursionError) as exc:
            warnings.append(f"source-path-unchecked: {path.name}: {getattr(exc, 'strerror', None) or exc}")
            continue
        if edits:
            for _field, start, end, short in reversed(edits):
                text = text[:start] + short + text[end:]
            fields = ", ".join(dict.fromkeys(field.removesuffix("[]") for field, *_rest in edits))
            (linked if link else edited).append((path, text.encode("utf-8"), f"{path.name} ({fields})"))

    def kept(files: list[tuple], why: str) -> None:
        warnings.append(f"source-path-kept: {' and '.join(name for *_rest, name in files)} still "
                        f"name{'s' if len(files) == 1 else ''} a folder by its absolute path: {why}")

    for item in linked:
        kept([item], "the file is a symbolic or hard link, and a rewrite would cut it from the file it shares")
    stacks, unread = _stacks_recording(forge_data, digest) if edited else ([], [])
    if stacks:
        kept(edited, f"a compose-mode stack records the hash of this metadata.json ({', '.join(stacks)}), so a change "
                     f"would read as drift in its audit; the next update that writes this skill shortens the path")
    elif unread:
        kept(edited, f"a provenance map cannot be read ({', '.join(unread)}), and it may be that of a compose-mode "
                     f"stack that records the hash of this metadata.json")
    elif edited and read_only:
        kept(edited, "an update without --detect-only or --dry-run shortens it")
    else:
        done = []
        for item in edited:
            path, data, name = item
            try:
                if not os.access(path, os.W_OK):  # on POSIX the rename would replace a read-only file
                    raise PermissionError(errno.EACCES, "it is read-only")
                _write_atomic(path, data, keep_stat=True)
            except OSError as exc:
                kept([item], f"the file cannot be written: {exc.strerror or type(exc).__name__}")
                continue
            written.append(path.name)
            done.append(name)
        if done:
            warnings.append(f"source-path-shortened: {' and '.join(done)} named a folder by its absolute path and now "
                            f"hold{'s' if len(done) == 1 else ''} the short form; nothing else in the "
                            f"file{'s' if len(done) > 1 else ''} changed")
    return written, warnings + unshortened


def recorded_commit(path: Path) -> tuple[str, str, int, int]:
    """(the text of metadata.json or a provenance map, the commit its top level records, where that value starts and
    ends in the text). ValueError when it records none, or names it twice: a reader takes the last, an edit the first."""
    text = path.read_bytes().decode("utf-8")
    found = [item[1:] for item in _json_items(text, text.index("{")) if item[0] == "source_commit"]
    if len(found) > 1:
        raise ValueError(f"{path.name} records source_commit twice: remove the wrong one by hand")
    if not found or not isinstance(found[0][0], str) or not found[0][0].strip():
        raise ValueError(f"{path.name} records no commit")
    return text, *found[0]


def record_commit(manifest: Path, metadata: Path, provenance_map: Path | None,
                  read_only: bool = False) -> tuple[list[str], dict | None, list[str]]:
    """Write the commit that classify decided a run without a change records (the change manifest's `record_commit`) into
    the provenance map and metadata.json, the map first: a run cut between the two leaves the old commit where Test
    Skill reads it, and the next update records it again. Returns (the names of the files it rewrote, {"from", "to"} or
    None, the warnings) (see "Record the commit" in the module docstring)."""
    try:
        found = _load_json_file(manifest, "--change-manifest file")
    except ValueError as exc:
        return [], None, [f"source-commit-kept: {exc}"]
    record = found.get("record_commit") if isinstance(found, dict) else None
    if not record:
        return [], None, []
    old, new, why = record["from"], record["to"], record["reason"]
    written: list[str] = []
    edits: list[tuple[Path, bytes, bytes]] = []
    if new and read_only:
        why = f"an update without --detect-only or --dry-run records {new[:8]}"
    elif new and provenance_map is None:
        why = "this run has no provenance map"
    elif new:
        try:
            for path in (provenance_map, metadata):
                text, value, start, end = recorded_commit(path)
                if value != new:
                    edits.append((path, text.encode("utf-8"),
                                  (text[:start] + json.dumps(new) + text[end:]).encode("utf-8")))
            for path, _old, data in edits:
                _write_atomic(path, data, keep_stat=True)
                written.append(path.name)
        except (OSError, ValueError, IndexError, RecursionError) as exc:
            why = f"the commit cannot be written: {getattr(exc, 'strerror', None) or exc}"
            for path, data, _new in edits[:len(written)]:  # the map alone: put its old bytes back
                with contextlib.suppress(OSError):
                    _write_atomic(path, data, keep_stat=True)
                    written.remove(path.name)
    if why:
        return written, None, [f"source-commit-kept: the skill stays pinned at {old[:8]}: {why}"]
    cited = record["cited_changed"]
    return written, {"from": old, "to": new}, [
        f"cited-file-changed: {', '.join(cited[:5])}{f' and {len(cited) - 5} more' if len(cited) > 5 else ''} changed "
        f"between {old[:8]} and {new[:8]}. The skill cites it and this run did not read it again: check what the skill "
        "says about it"] if cited else []


def _cmd_shorten_paths(args: argparse.Namespace) -> int:
    metadata, provenance_map = Path(args.metadata), Path(args.provenance_map) if args.provenance_map else None
    written, warnings = shorten_paths(metadata, provenance_map, Path(args.forge_data_folder), args.project_root,
                                      args.read_only)
    out = {"status": "ok", "files_written": written, "warnings": warnings}
    if args.change_manifest:
        files, out["source_commit"], notes = record_commit(Path(args.change_manifest), metadata, provenance_map,
                                                           args.read_only)
        written += [name for name in files if name not in written]
        warnings += notes
    print(json.dumps(out))
    return 0


def _cmd_apply(args: argparse.Namespace) -> int:
    if args.drift_pinned and not args.drift_head or args.drift_head and not (args.drift_pinned or args.metadata_in):
        print("error: --drift-pinned goes with --drift-head, which needs it or --metadata-in", file=sys.stderr)
        return 1
    if bool(args.metadata_in) != bool(args.lists_out):
        print("error: --metadata-in and --lists-out go together", file=sys.stderr)
        return 1
    try:
        promoted = _optional_json(args.promoted_docs, "--promoted-docs file")
        if promoted is not None and not isinstance(promoted, list):
            raise ValueError("--promoted-docs file must hold a JSON array")
        metadata = _metadata_in(args.metadata_in)
        in_place = not args.provenance_map or os.path.realpath(args.provenance_map) == os.path.realpath(args.output)
        doc, summary = apply_update(
            update_type=args.update_type,
            provenance=_optional_json(args.provenance_map, "--provenance-map file"),
            skill_name=args.skill_name,
            manifest=_optional_json(args.manifest, "--manifest file"),
            categories=_apply_categories(args),
            extraction=_optional_json(args.extraction, "--extraction file"),
            details=_optional_json(args.export_details, "--export-details file"),
            records=_optional_json(args.reextract_records, "--reextract-records file"),
            merge_records=_optional_json(args.merge_records, "--merge-records file"),
            compare=_optional_json(args.file_compare, "--file-compare file"),
            new_files=_optional_json(args.new_files, "--new-files file"),
            promoted=promoted,
            source_root=Path(args.source_root) if args.source_root else None,
            generation_date=args.generation_date,
            test_report_run_id=args.test_report_run_id,
            confidence_tier=args.confidence_tier,
            manual_sections_preserved=args.manual_sections_preserved,
            source_commit=args.source_commit,
            source_ref=args.source_ref,
            drift=(args.drift_head, args.drift_pinned or str(metadata.get("source_commit"))[:7])
            if args.drift_head else None,
            metadata=metadata,
            project_root=args.project_root,
            earlier_map=None if in_place else _source_root().record(args.provenance_map, args.project_root),
        )
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    if summary["status"] == "refused":
        print(json.dumps(summary))
        return EXIT_REFUSED
    lists = summary.pop("lists", None)
    for path, value in ((args.not_public_out, summary["not_public"]), (args.lists_out, lists),
                        (args.output, doc)):
        try:
            if path:
                _write_json_atomic(Path(path), value)
        except OSError as exc:
            print(f"error: cannot write {path}: {exc}", file=sys.stderr)
            return 1
    print(json.dumps({**summary, "map": args.output}))
    return 0


def _cmd_records(args: argparse.Namespace) -> int:
    try:
        files = _optional_json(args.files_from, "--files-from file")
        if files is not None and not (isinstance(files, list) and all(isinstance(f, str) for f in files)):
            raise ValueError(f"--files-from file {args.files_from} must hold a JSON array of paths")
        records, summary = build_records(
            _optional_json(args.extraction, "--extraction file"),
            _optional_json(args.export_details, "--export-details file"),
            files,
            _patch_blocks(Path(args.patches)) if args.patches else [],
        )
        _write_json_atomic(Path(args.output), records)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"error: cannot write {args.output}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"status": "written", "output": args.output, **summary}))
    return 0


def _cmd_gap_records(args: argparse.Namespace) -> int:
    try:
        if args.plan and args.output:
            raise ValueError("--plan writes no records: drop -o")
        if not args.plan and not args.output:
            raise ValueError("-o is required without --plan")
        if args.files_out and not args.plan:
            raise ValueError("--files-out goes with --plan")
        if bool(args.evidence) != bool(args.tier):
            raise ValueError("--evidence and --tier go together")
        judgments = _gap_judgments(_load_json_file(Path(args.judgments), "--judgments file")) \
            if args.judgments else {}
        manifest = _load_json_file(Path(args.manifest), "--manifest file")
        provenance = _load_json_file(Path(args.provenance_map), "--provenance-map file")
        if args.brief is not None and not args.brief.strip():
            raise ValueError("--brief is empty (an unbound brief path?): pass the skill brief, or leave --brief out")
        scope = _brief_scope(Path(args.brief), _gap_paths(manifest) | _map_paths(provenance)) \
            if args.brief is not None else None
        records, summary = gap_records(
            manifest,
            provenance,
            source_root=Path(args.source_root) if args.source_root else None,
            drift_status=args.drift_status,
            judgments=judgments,
            remediation=_optional_json(args.remediation_records, "--remediation-records file"),
            plan=args.plan,
            tier=args.tier,
            scope=scope,
            extraction=_load_json_file(Path(args.extraction), "--extraction file") if args.extraction else None,
        )
        if summary["status"] == "planned" and args.files_out:
            _write_json_atomic(Path(args.files_out), summary["reextract"]["files"])
        if records is not None:
            _write_json_atomic(Path(args.output), records)
            summary = {"status": summary["status"], "output": args.output,
                       **{k: v for k, v in summary.items() if k != "status"}}
            if args.evidence and summary["targeted_reextraction"] is not None:
                with open(args.evidence, "a", encoding="utf-8", newline="\n") as fh:
                    fh.write(json.dumps({"targeted_reextraction": summary["targeted_reextraction"]}) + "\n")
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"error: cannot write: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(summary, indent=2))
    return 0


# --------------------------------------------------------------------------
# Baseline gaps (update-skill detect-changes Category B)
# --------------------------------------------------------------------------


VERIFIER_FILE = "skf-verify-provenance-completeness.py"


def _baseline_verifier():
    """The verifier beside this script, for its `baseline_gaps`. Unlike `_verifier()`, which lets a gap-driven
    spot-check go on as unknown, one that cannot be loaded (or has no `baseline_gaps`) is a ValueError: with no
    verifier no gap is listed, and every name the runner leaves out would read as a deleted export."""
    path = Path(__file__).resolve().parent / VERIFIER_FILE
    where = f"cannot load {VERIFIER_FILE} beside {Path(__file__).name}"
    try:
        spec = importlib.util.spec_from_file_location("skf_verify_provenance_completeness_baseline", path)
        if spec is None or spec.loader is None or not path.is_file():
            raise ImportError(f"no file at {path}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    except Exception as exc:  # whatever the script raises, the call reports it
        raise ValueError(f"{where}: {exc}; {SETUP_REMEDY}") from exc
    for name in ("baseline_gaps", "star_lines", "module_bindings", "same_bindings", "listed_names"):
        if not callable(getattr(module, name, None)):
            raise ValueError(f"{where}: it has no {name}; {SETUP_REMEDY}")
    return module


def _git_lines(source_root: Path, commit: object, path: str) -> list[str] | None:
    """The lines of `path` (below the source root) at `commit`, or None when git cannot read it."""
    if not isinstance(commit, str) or not commit:
        return None
    try:
        # a partial clone fetches a blob it lacks: with no terminal, a private remote refuses instead of asking
        proc = subprocess.run(["git", "-C", str(source_root), "cat-file", "blob", f"{commit}:./{path}"],
                              stdin=subprocess.DEVNULL, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
                              capture_output=True, encoding="utf-8-sig", errors="replace", timeout=30, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    return proc.stdout.split("\n") if proc.returncode == 0 else None


class _PythonTexts:
    """What the Python files below `source_root` bind, now and at the map's `commit`. Only names are kept of a file, not
    its statements. `moved` is {old path: new path} of the files that only changed their path."""

    ENDS = ("/__init__.py", ".py", "/__init__.pyi", ".pyi")

    def __init__(self, source_root: Path, commit: object, verifier, moved: dict[str, str]) -> None:
        self.root, self.commit, self.verifier, self.seen = source_root, commit, verifier, {}
        self.now = {self.module(old): self.module(new) for old, new in moved.items()}

    def module(self, file: str) -> PurePosixPath:
        return PurePosixPath(next((file.removesuffix(end) for end in self.ENDS if file.endswith(end)), file))

    def lines(self, file: str) -> list[str] | None:
        return self.verifier.SourceCache().lines(self.root / file)

    def bound(self, file: str, before: bool = False) -> dict[str, list[tuple]]:
        """The verifier's `module_bindings` of a file, with the module of the library in place of an import's words
        (a path without its ending, today's for both texts)."""
        lines = _git_lines(self.root, self.commit, file) if before else self.lines(file)
        bound = {} if lines is None else {"__name__": [], **{name: [
            (line, source, (where, self.home(file, *what, before) if source else what))
            for line, source, (where, what) in hows] for name, hows in self.verifier.module_bindings(lines).items()}}
        self.seen[file, before] = frozenset(bound)
        return bound

    def names(self, file: str, before: bool) -> frozenset[str]:
        return self.seen[file, before] if (file, before) in self.seen else frozenset(self.bound(file, before))

    def has(self, file: str, name: str, before: bool) -> bool:
        """Whether a file binds `name`, perhaps by a star import or a `__getattr__`."""
        return not self.names(file, before).isdisjoint((name, "*", "__getattr__"))

    def home(self, file: str, source: str, name: str, before: bool) -> tuple[PurePosixPath | str, str]:
        """(the module an import in `file` names, the name it takes from it, none for a plain `import`). Another
        library's module stays in words."""
        if not source:  # a plain `import` with no folder of its name around it names a module at the root
            source, name = name, ""
        folders, words = PurePosixPath(file).parents, source.lstrip(".").split(".")
        dots = len(source) - len(".".join(words))
        folder = folders[min(dots, len(folders)) - 1] if dots else next(
            (folder.parent for folder in folders if folder.name == words[0]), None if name else folders[-1])
        if folder is None:
            return source, name
        home = folder.joinpath(*words)
        return self.now.get(home, home) if before else home, name

    def gives(self, module: PurePosixPath, name: str, asks: PurePosixPath, before: bool) -> int:
        """How a module gives `name` to the module that `asks`: 2 when it binds it (a .py goes before a .pyi), 1 when it
        is a package that holds a module of that name or, for no name, when it is there, else 0. What `asks` binds
        itself is no proof."""
        file = next((f"{module}{end}" for end in self.ENDS if self.names(f"{module}{end}", before)), None)
        if name and file and module != asks and self.has(file, name, before):
            return 2
        return int(any(self.names(f"{module / name}{end}", before) for end in self.ENDS))

    def unchanged(self, file: str, names: list[str]) -> dict[str, tuple[int, str | None]]:
        """{name: (line, module)} of the `names` that `file` is proven to have as it had them at the commit, by the first
        import, else the first statement: the same statements in the same blocks bind it, its `__all__` has not dropped
        it, and each module of the library it is imported from still gives it, if it did."""
        before, now, asks = self.bound(file, True), self.bound(file), self.module(file)

        def same(name: str) -> bool:
            return self.verifier.same_bindings(before.get(name, []), now.get(name, []))

        listed = names if same("__all__") else self.verifier.listed_names(now)
        return {name: min(((line, module) for line, module, _ in now[name]), key=lambda how: not how[1])
                for name in names if before.get(name) and name in listed and same(name) and all(
                    (gives := self.gives(*what, asks, False)) == 2 or gives >= self.gives(*what, asks, True)
                    for _line, source, (_where, what) in now[name] if source and not isinstance(what[0], str))}


def _passed_on(provenance: dict, files: set[str], known: set[tuple], source_root: Path, verifier,
               moved: dict[str, str], extraction: dict, read: list[str]) -> list[dict]:
    """The `unchecked` items of the entries of `files` not in `known` that their file may pass on from a package, or
    that a Python file has as before (see "Baseline gaps" in the module docstring)."""
    entries: dict[tuple, list[dict]] = {}
    for entry in _get_list(provenance, "entries"):
        if isinstance(entry, dict) and _name_of(entry) and _file_of(entry) in files:
            entries.setdefault((_name_of(entry), _file_of(entry)), []).append(entry)
    public = _structural_diff().extract_reexport_map(provenance)
    left, python = {}, {}
    for (name, file), held in entries.items():
        kinds = {str(e.get("export_type")).strip().lower() for e in held}
        if "." in name or name == "default" or kinds & verifier.NO_DEFINITION_EXPORT_TYPES \
                or Path(file).suffix.lower() not in verifier.TSJS_EXTENSIONS | verifier.PYTHON_EXTENSIONS \
                or (name, file) in known or (public.get(name), file) in known:
            continue
        left[name, file] = held
        if Path(file).suffix.lower() in verifier.PYTHON_EXTENSIONS:
            python.setdefault(file, []).append(name)
    texts = _PythonTexts(source_root, provenance.get("source_commit"), verifier, moved)
    kept = {(name, file): how for file, names in python.items() for name, how in texts.unchanged(file, names).items()}
    names = {name for name, _ in kept}
    elsewhere = {(name, file) for name, file in known if name in names and file.endswith((".py", ".pyi"))}
    if names and not extraction["exports"]:  # Quick tier, or no runner: what step 2 finds in the files it reads whole
        for file in (f for f in read if f.endswith((".py", ".pyi"))):
            words = set(re.findall(r"\w+", "\n".join(texts.lines(file) or [])))
            asked = {name for name in names & words if (name, file) not in entries}
            bound = texts.bound(file) if asked else {}
            elsewhere |= {(name, file) for name in asked if any(
                where is None and isinstance(what, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                or module is None and not texts.has(file, name, True) for _, module, (where, what) in bound.get(name, []))}
    elsewhere = {(name, file) for name, file in elsewhere if (name, file) not in entries and file not in moved.values()}
    gone = Counter(name for name, _ in entries.keys() - known)
    new = Counter(name for name, file in elsewhere if file in files)
    took = {name for name, file in elsewhere if not texts.has(file, name, True)}
    took |= {name for name in names if gone[name] == new[name] == 1}  # the diff calls the two one move
    stars: dict[str, list[tuple]] = {}
    before: dict[str, tuple] = {}
    items = []
    for (name, file), held in left.items():
        item = {"name": name, "file": file, "export_type": held[0].get("export_type")}
        if file in python:
            if (name, file) in kept and name not in took:
                line, module = kept[name, file]
                items.append({**item, "passed_on": {"line": line, "module": module}})
            continue
        if any(e.get("extraction_method") in ("ast-grep", "ast_bridge") for e in held):
            continue
        if file not in stars:
            stars[file] = verifier.star_lines(verifier.SourceCache().lines(source_root / file) or [])
        packages = [star for star in stars[file] if not star[1].startswith((".", "/"))]
        if not packages:
            continue
        if file not in before:
            before[file] = (_git_lines(source_root, provenance.get("source_commit"), file), verifier.SourceCache())
        lines, cache = before[file]
        if lines and verifier.declared_line(file, name, lines=lines, cache=cache, module_fallback=False,
                                            import_lists=False):
            continue  # the file declared it itself at the map's commit
        line, module = packages[0]
        items.append({**item, "passed_on": {"line": line, "module": module if len(stars[file]) == 1 else None}})
    return items


def baseline_gaps(provenance: dict, extraction: dict, files: list, source_root: Path, verifier,
                  moved: dict[str, str] | None = None, read: list[str] = ()) -> dict:
    """{"gaps", "unchecked"}: the map entries of `files` the runner's `extraction` lacks whose file still declares
    them (see "Baseline gaps" in the module docstring). `moved` holds the new path of each file that only moved."""
    if not isinstance(extraction, dict):
        raise ValueError("--extraction file has no `exports` array: is it the helper's output?")
    held = {(name, file) for e in _exports_of(extraction, "--extraction file")
            if (name := _name_of(e)) is not None and (file := _file_of(e)) is not None}
    diff = extraction.get("entry_point_diff")
    listed = {(item["name"], _norm_path(item["file"]))
              for item in (diff.get("extraction_gaps") or [] if isinstance(diff, dict) else [])
              if isinstance(item, dict) and isinstance(item.get("name"), str) and _norm_path(item.get("file"))}
    if provenance.get("entries") is not None and not isinstance(provenance["entries"], list):
        raise ValueError("provenance `entries` must be an array")  # missing or null: no entry (#684)
    wanted = {f for f in (_norm_path(p) for p in files) if f is not None}
    gaps, unchecked = verifier.baseline_gaps(provenance, source_root, held, wanted, listed)
    known = held | listed | {(item["name"], item["file"]) for item in gaps + unchecked}
    return {"gaps": gaps, "unchecked": unchecked + _passed_on(provenance, wanted, known, source_root, verifier, moved or {},
                                                         extraction, [*wanted, *read])}


def _cmd_baseline_gaps(args: argparse.Namespace) -> int:
    try:
        source_root = Path(args.source_root)
        if not source_root.is_dir():
            raise ValueError(f"--source-root {args.source_root} is not a folder")
        files = _load_json_file(Path(args.files), "--files file")
        moved = _get_list(files, "moved_files")
        if not all(isinstance(m, dict) and isinstance(m.get("old_path"), str) and isinstance(m.get("new_path"), str)
                   for m in moved):
            raise ValueError(f"--files file {args.files}: each of its moved_files must hold an old_path and a new_path")
        moved = {m["old_path"]: m["new_path"] for m in moved}
        added = [f for f in map(_norm_path, _get_list(files, "category_a", "added")) if f]
        if isinstance(files, dict):
            files = files["category_a"].get("modified") if isinstance(files.get("category_a"), dict) else None
        if not (isinstance(files, list) and all(isinstance(f, str) for f in files)):
            raise ValueError(f"--files file {args.files} must hold a JSON array of paths, or Category A's output")
        provenance = _load_json_file(Path(args.provenance_map), "--provenance-map file")
        if not isinstance(provenance, dict):
            raise ValueError(f"--provenance-map file {args.provenance_map} must hold a JSON object")
        extraction = _load_json_file(Path(args.extraction), "--extraction file")
        result = baseline_gaps(provenance, extraction, files, source_root, _baseline_verifier(), moved, added)
        _write_json_atomic(Path(args.output), result)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"error: cannot write {args.output}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"status": "written", "output": args.output, "gaps": len(result["gaps"]),
                      "unchecked": len(result["unchecked"])}))
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="skf-build-change-manifest",
        description=(
            "Aggregate category A/B/C/D detection results into the unified "
            "change manifest, OR compute the §2.2 deletion-ratio trigger."
        ),
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_build = sub.add_parser("build", help="aggregate categories into manifest")
    p_build.add_argument("--doc-hashes", metavar="FILE",
                         help="a docs-only skill: skf-detect-docs.py compare-hashes output, the only input")
    p_build.add_argument("--file-compare", metavar="FILE",
                         help="skf-hash-content.py compare output: Category D's modified and deleted files")
    p_build.add_argument("--new-files", metavar="FILE", help="skf-new-file-diff.py output: Category D's new files")
    p_build.add_argument("--provenance-map", metavar="FILE",
                         help="the map --file-compare compared: each row's file_type")
    p_build.set_defaults(func=_cmd_build)

    p_ratio = sub.add_parser(
        "deletion-ratio",
        help="compute §2.2 trigger; requires --provenance-map",
    )
    p_ratio.add_argument(
        "--provenance-map", required=True, help="path to provenance-map.json"
    )
    p_ratio.set_defaults(func=_cmd_deletion_ratio)

    p_rename = sub.add_parser(
        "rename-candidates",
        help="Category C by fixed rules: renamed files and renamed exports",
    )
    p_rename.add_argument("--category-a", required=True, metavar="FILE",
                          help="skf-classify-changed-files.py classify output (deleted and added files)")
    p_rename.add_argument("--category-b-diff", metavar="FILE",
                          help="skf-structural-diff.py output (removed and added exports)")
    p_rename.add_argument("--provenance-map", required=True, metavar="FILE",
                          help="the provenance map: the deleted files' exports")
    p_rename.add_argument("--extraction", metavar="FILE", help="the recipe runner's output: the added files' exports")
    p_rename.add_argument("--export-details", metavar="FILE",
                          help="the workers' export details: params, return types and exports read by eye")
    p_rename.add_argument("--tier", required=True, choices=TIERS, help="the forge tier, which picks the rules")
    p_rename.add_argument("--source-root", metavar="DIR", help="the source tree: the added files' sizes")
    p_sizes = p_rename.add_mutually_exclusive_group()
    p_sizes.add_argument("--sizes-commit", metavar="COMMIT",
                         help="the commit the deleted files' sizes are read at (git cat-file -s)")
    p_sizes.add_argument("--metadata", metavar="FILE",
                         help="the skill's metadata.json, whose source_commit is that commit")
    p_rename.add_argument("-o", "--output", metavar="FILE", help="write the JSON here instead of stdout")
    p_rename.set_defaults(func=_cmd_rename_candidates)

    p_apply = sub.add_parser("apply", help="write the provenance map an update leaves")
    p_apply.add_argument("--update-type", required=True, choices=UPDATE_TYPES,
                         help="incremental (normal mode), gap-driven, or full (degraded mode)")
    p_apply.add_argument("--provenance-map", metavar="FILE", help="the map the update started from")
    p_apply.add_argument("--manifest", metavar="FILE", help="the change manifest (build's output)")
    p_apply.add_argument("--input", metavar="FILE", help="the category JSON: category_c's renamed exports")
    p_apply.add_argument("--extraction", metavar="FILE", help="the recipe runner's output")
    p_apply.add_argument("--export-details", metavar="FILE", help="the workers' export details")
    p_apply.add_argument("--reextract-records", metavar="FILE", help="step 3's records")
    p_apply.add_argument("--merge-records", metavar="FILE",
                         help="merge's records of the exports no fresh record holds or whose record it read again")
    p_apply.add_argument("--file-compare", metavar="FILE", help="skf-hash-content.py compare output")
    p_apply.add_argument("--new-files", metavar="FILE", help="skf-new-file-diff.py output")
    p_apply.add_argument("--promoted-docs", metavar="FILE", help="the documents step 2 promoted, with their hashes")
    p_apply.add_argument("--source-root", metavar="DIR",
                         help="the source tree: the new files' hashes, and the folder the map's source_repo names "
                              "after a local source moved")
    p_apply.add_argument("--skill-name", required=True, help="the skill name: source_library of a new entry")
    p_apply.add_argument("--generation-date", required=True, help="last_update: the generation_date written")
    p_apply.add_argument("--test-report-run-id", default=None, help="the run id of the test report applied")
    p_apply.add_argument("--confidence-tier", required=True, help="the forge tier the update ran at")
    p_apply.add_argument("--manual-sections-preserved", required=True, type=int,
                         help="the [MANUAL] blocks the post-merge check found intact")
    p_apply.add_argument("--source-commit", default=None,
                         help="the map's source_commit (empty: null; not given: the one --metadata-in records)")
    p_apply.add_argument("--source-ref", default=None,
                         help="the map's source_ref (empty: null; not given: the one --metadata-in records)")
    p_apply.add_argument("--drift-head", default=None, help="under the drift override: HEAD's short SHA")
    p_apply.add_argument("--drift-pinned", default=None,
                         help="under the drift override: the pinned short SHA (default: from --metadata-in)")
    p_apply.add_argument("--not-public-out", metavar="FILE",
                         help="also write the summary's not_public list here (a JSON array)")
    p_apply.add_argument("--metadata-in", metavar="FILE",
                         help="the skill's metadata.json, whose exports[], scripts[] and assets[] the update "
                              "starts from")
    p_apply.add_argument("--lists-out", metavar="FILE",
                         help="write the exports[], scripts[] and assets[] metadata.json takes after the update "
                              "here (a JSON object)")
    p_apply.add_argument("-o", "--output", required=True, metavar="FILE", help="where to write the new map")
    p_apply.set_defaults(func=_cmd_apply)

    p_meta = sub.add_parser(
        "metadata", help="write the metadata.json an update leaves",
        description="Rewrite the skill's metadata.json in place. It sets version and generation_date, "
                    "description from --skill-md's frontmatter, "
                    "source_commit, source_ref and source_root when given, exports, scripts and assets from "
                    "--lists (a script or asset list left out when empty), confidence_distribution from --stats and the stats "
                    "helper's stats fields, dropping one an earlier run wrote that --stats lacks; tool_versions.skf "
                    "from --skf-root (unknown, with a warning, when it gives no version), and tool_versions.ast_grep "
                    "and tool_versions.qmd from --extraction and --qmd-version when this run used them, else as "
                    "they stand. When --stats' effective_denominator differs from the old one (or one is absent), it "
                    "drops each old stats key named effective_denominator_*; each dropped key is in dropped_stats, "
                    "with a warning. It keeps every other old stats key, with a warning for each one create-skill "
                    "does not write for the skill's scope_type. It removes last_update and "
                    "update_type and keeps every other field, a patched one included. It refuses a --stats whose "
                    "scripts_count or assets_count is not the length of --lists' scripts or assets, and a "
                    "--skill-md whose frontmatter has no description or a blank one.")
    p_meta.add_argument("--metadata", required=True, metavar="FILE",
                        help="the skill's metadata.json, rewritten in place")
    p_meta.add_argument("--lists", required=True, metavar="FILE", help="the lists apply wrote (--lists-out)")
    p_meta.add_argument("--stats", required=True, metavar="FILE",
                        help="the JSON skf-render-metadata-stats.py wrote (its -o file)")
    p_meta.add_argument("--skill-md", required=True, metavar="FILE",
                        help="the merged SKILL.md, whose frontmatter description metadata.json takes")
    p_meta.add_argument("--version", default=None,
                        help="the version this update writes (not given: the one --metadata records)")
    p_meta.add_argument("--generation-date", required=True, help="the clock's UTC time, YYYY-MM-DDTHH:MM:SSZ")
    p_meta.add_argument("--source-commit", default=None, help="the commit this update read (an empty one: null)")
    p_meta.add_argument("--source-ref", default=None, help="the ref this update read (an empty one: null)")
    p_meta.add_argument("--source-root", default=None,
                        help="the local source folder a --source-root override named, which later runs read (an "
                             "empty one: null)")
    p_paths = sub.add_parser(
        "shorten-paths", help="shorten the absolute source paths of a skill whose update found no change")
    p_paths.add_argument("--metadata", required=True, metavar="FILE", help="the skill's metadata.json")
    p_paths.add_argument("--provenance-map", metavar="FILE", help="the skill's provenance map, when it has one")
    p_paths.add_argument("--forge-data-folder", required=True, metavar="DIR",
                         help="the folder of every skill's provenance map: a skill whose metadata.json a compose-mode "
                              "stack there records stays as it is")
    p_paths.add_argument("--change-manifest", metavar="FILE",
                         help="build's output for this run: also record the commit it says the run read")
    p_paths.add_argument("--read-only", action="store_true", help="write nothing, and warn about what a run would "
                                                                  "shorten or record")
    p_paths.set_defaults(func=_cmd_shorten_paths)
    for writer in (p_apply, p_meta, p_paths):
        writer.add_argument("--project-root", metavar="DIR", default=".",
                            help="the project root: a source path inside it is recorded relative to it "
                                 "(default: the current folder)")
    p_meta.add_argument("--skf-root", metavar="DIR",
                        help="the installed SKF ({project-root}/_bmad/skf): tool_versions.skf, from its package.json "
                             "or VERSION file")
    p_meta.add_argument("--extraction", metavar="FILE",
                        help="the recipe runner's output this run wrote: tool_versions.ast_grep, its ast_grep.version")
    p_meta.add_argument("--qmd-version", default=None,
                        help="what qmd --version printed, when this run queried QMD: tool_versions.qmd (a leading "
                             "\"qmd \" removed)")
    p_meta.set_defaults(func=_cmd_metadata)

    p_records = sub.add_parser("records", help="write step 3's re-extraction records from the runner's and the "
                                               "workers' files")
    p_records.add_argument("--extraction", metavar="FILE", help="the recipe runner's output")
    p_records.add_argument("--export-details", metavar="FILE",
                           help="step 2's export details: params and return types, and the exports read by eye")
    p_records.add_argument("--files-from", metavar="FILE",
                           help="the files step 3 extracts (a JSON array), each a block even with no export")
    p_records.add_argument("--patches", metavar="DIR", help="the folder of the workers' per-file patches")
    p_records.add_argument("-o", "--output", required=True, metavar="FILE", help="where to write the records")
    p_records.set_defaults(func=_cmd_records)

    p_gap = sub.add_parser("gap-records", help="spot-check, route and record a gap-driven repair's manifest entries")
    p_gap.add_argument("--manifest", required=True, metavar="FILE", help="skf-parse-gaps.py translate's manifest")
    p_gap.add_argument("--provenance-map", required=True, metavar="FILE", help="the map the repair starts from")
    p_gap.add_argument("--source-root", metavar="DIR", help="the source tree the spot-checks read")
    p_gap.add_argument("--brief", metavar="FILE",
                       help="the skill brief (skill-brief.yaml): no file a gap cites or its Remediation names that its "
                            "scope leaves out is checked, scanned or repaired from; without it there is no scope test")
    p_gap.add_argument("--drift-status", choices=DRIFT_STATUSES, default="ok",
                       help="the workspace drift check's status; overridden runs the drift gate")
    p_gap.add_argument("--extraction", metavar="FILE",
                       help="the whole-scope recipe runner's JSON: its entry_point_diff pre-answers the "
                            "public-reachability gate where it decides it")
    p_gap.add_argument("--judgments", metavar="FILE", help="the answers to its needs_judgment[], keyed by gap id")
    p_gap.add_argument("--remediation-records", metavar="FILE",
                       help="`records` output over the files the plan listed")
    p_gap.add_argument("--plan", action="store_true",
                       help="print the answers it needs and the files §4a's extraction scans; write no records")
    p_gap.add_argument("--files-out", metavar="FILE", help="with --plan: write those files here, a JSON array")
    p_gap.add_argument("--evidence", metavar="FILE",
                       help="append the targeted_reextraction record to this JSON-lines file when it ran")
    p_gap.add_argument("--tier", help="with --evidence: the forge tier the record names")
    p_gap.add_argument("-o", "--output", metavar="FILE", help="where to write the records (without --plan)")
    p_gap.set_defaults(func=_cmd_gap_records)

    p_base = sub.add_parser("baseline-gaps", help="list the map entries the runner left out, class members "
                                                  "included, that their modified file still declares, for "
                                                  "Category B's step 2 to read")
    p_base.add_argument("--provenance-map", required=True, metavar="FILE", help="the map the update starts from")
    p_base.add_argument("--extraction", required=True, metavar="FILE",
                        help="the recipe runner's output ({\"exports\": []} when it could not run)")
    p_base.add_argument("--files", required=True, metavar="FILE",
                        help="the files whose entries are checked: the modified files of Category A's output, or a JSON "
                             "array of paths")
    p_base.add_argument("--source-root", required=True, metavar="DIR", help="the source tree the files are read in")
    p_base.add_argument("-o", "--output", required=True, metavar="FILE", help="where to write the gaps")
    p_base.set_defaults(func=_cmd_baseline_gaps)

    for p in (p_build, p_ratio):
        p.add_argument(
            "--input", default=None, help="path to JSON input (default: stdin)"
        )
        p.add_argument(
            "--category-a", metavar="FILE",
            help="skf-classify-changed-files.py classify output: the Category A slice and its moves",
        )
        p.add_argument(
            "--category-b-diff", metavar="FILE",
            help="skf-structural-diff.py output over the modified files: the Category B slice",
        )
    for p in (p_build, p_ratio, p_apply):
        p.add_argument("--category-c", metavar="FILE", help="rename-candidates output: the Category C slice")
        p.add_argument("--ccc-pairs", metavar="FILE",
                       help="the CCC check's pairs, {renamed_files, renamed_exports}, added to Category C")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
