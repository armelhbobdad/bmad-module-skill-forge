#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Structural Diff: deterministic comparison of skill export inventories.

Compares a baseline export inventory against a current export inventory and
produces a structured JSON diff showing added, removed, changed, and moved
entries. Used by audit-skill (structural-diff step, references/structural-diff.md
section 1) to replace LLM-based, token-spending inventory comparison: the LLM
can silently drop or mis-match entries when diffing dozens/hundreds of exports
by hand.

CLI:
  python3 skf-structural-diff.py baseline.json current.json
  python3 skf-structural-diff.py baseline.json current.json -o diff-result.json
  python3 skf-structural-diff.py provenance-map.json snapshot.json --reexport-map map.json
  python3 skf-structural-diff.py provenance-map.json snapshot.json --group-by source_library
  python3 skf-structural-diff.py provenance-map.json snapshot.json --files category-a.json
  python3 skf-structural-diff.py provenance-map.json extraction.json --current-extra details.json

Input:
  Two JSON files. Each file may be either:
    - An object with an "exports" array   (extraction-snapshot format)
    - An object with an "entries" array    (provenance-map.json format)
    - A plain array of export entries
    - A name-keyed object of entry objects

  Field-name aliasing (provenance-map entries[] vs extraction-snapshot
  exports[]) is handled transparently, so the two sides may use different
  shapes:
    - name        <- name        | export_name
    - type        <- type        | export_type
    - file        <- file        | source_file
    - line        <- line        | source_line
    - signature   <- signature
    - params      <- params        (a provenance map's parameter list)
    - return_type <- return_type
    - confidence  <- confidence
    - extraction_method <- extraction_method

  Nameless entries are skipped. ast_node_type is ignored on purpose: it
  describes the tool's match, not the export, and a relabel changes it along
  with confidence.

  A provenance map entry with an `extracted_signature` ({params,
  return_type}: what the recipe runner read at its line, where a repair
  wrote the signature it read from the source by eye) is compared by each
  part that holds and by its own for one it holds as null, so the by-eye
  text is no drift while the runner reads what it read then. A null part
  the current side gives in no field of its own either is not unverified
  (signature_unverified, below): neither side ever read it.

Matching:
  An export is identified by its name and its file together, so two exports
  that share a name (a `GET` handler in each of two route files, two `parse`
  functions) are never taken for one another, whatever order the inventories
  list them in. The file is compared stripped, with backslashes read as
  forward slashes and no leading `./`, so a path written on Windows or with
  a `./` prefix names the same file as the plain one; every list emits the
  file as the inventory wrote it. One side listing the same name twice in
  one file (overload signatures, a definition in both branches of an `if`)
  keeps the entry on the first line, as the AST Extraction Protocol
  deduplicates.

  An entry left on one side only is paired with one left on the other side
  as a move when its name occurs exactly once in each inventory. When the
  name occurs more than once on either side, the leftover entries cannot be
  paired by name alone: they stay in removed[] and added[], and the name is
  listed in ambiguous_names[] with the files on each side, for a reviewer
  to judge.

  A baseline entry that names no file, in an inventory whose other entries
  do, is paired by name as above when its name occurs once on each side.
  Otherwise no re-extraction read a file for it, and it stays in removed[]
  unless the source proves it dropped nothing: the current inventory may
  carry `unsourced`, the list of {name, held_at_commit}
  skf-extraction-snapshot.py build proves from the source at the map's own
  commit, where no file held the name (false) or each one that did is the
  same today (true). Such an entry is the map's to fix: it goes to
  no_source_file[], with that flag, and counts in no drift. An entry left
  in either list carries `found_in`, the files, when the inventory's
  `found_in_several` says the relocation check found its name in more than
  one; one left in removed[] carries `unseen_in`, the {file, line}, when its
  `unseen_names` says that line may give names no file need hold, which is
  why nothing was proven. A baseline none of whose entries names a file is compared by name,
  as before.

Bookkeeping variants:
  An older provenance map can hold one export twice, the second time under
  a variant of its name (`X_def`, `X_exact`, `a11y_X`), which no source
  declares. The current inventory may carry `variants`, the list of {name,
  base, file} skf-extraction-snapshot.py build proves from the source at
  the map's own commit: a baseline entry of that name and file is compared
  as its base, under the base's name, and listed in folded_variants[]. The
  entry is no longer reported removed, so its params and return_type are
  compared too, with the ones the base's current signature declares (in the
  older shape, for a map older than signature_format 2). So is each variant
  of a base the map also holds at that file, beside the base's own entry; a
  difference two of them share is one row. A name that only looks like a
  variant is never folded: a real `flow_def` the source dropped, or renamed
  to `flow`, stays removed. An entry named with its module's path
  (`ops.text.Splitter`) is folded the same way, and one of the plain name
  that names no file is that export too, when its name occurs in one file.

Public surface:
  A current entry may carry `public`, true or false: the mark
  skf-extraction-snapshot.py build --scope-type public-api gives each
  export by the public-surface rule a public-api skill's provenance map is
  kept to. After the pairing above, a current entry marked false that
  pairs with none (no baseline entry of its name and file, and no move)
  goes to not_public[], not added[]: create-skill and update-skill never
  document an export off the surface, so it is no drift. One whose name is
  in ambiguous_names[] stays in added[], where a reviewer pairs it. A
  matched or moved entry is compared whatever its mark, so a baseline
  entry off the surface is never reported removed. An entry with no mark
  (any other scope type, a family with no barrel, an older snapshot) is
  added as before. not_public[] never counts toward the exit code.

A current inventory read at the baseline's own commit:
  skf-extraction-snapshot.py build lists `files_at_map_commit` in such a
  snapshot: the files it read that are what the map's commit holds. Nothing
  in them can have been added, removed, changed or moved since, so a
  difference there is one between two readings. An entry the baseline does
  not record, marked `exported_at_commit: true`, goes to not_recorded[],
  not added[] (or to not_public[], off the public surface). A row of
  removed[], changed[] or moved[] stands in read_differently[] instead: a
  move needs both its files on the list, and an entry that names no file is
  held by the commit as a whole. A name in ambiguous_names[] is no move to
  pair then, so both its sides go there too. Neither list counts toward the
  exit code. Any other inventory is compared as before: no mark counts, and
  the result has neither list.

File scope (--files FILE):
  For a caller that re-extracted only the files that changed (update-skill's
  Category B), --files limits the diff to the exports of the files FILE
  names: a JSON array of paths, or the output of skf-classify-changed-files.py
  classify, which names category_a's modified, added and deleted files and
  both paths of each moved_files item. A path compares in the form an
  export's file does (see Matching). An export of any other file is taken as
  unchanged on both sides: it enters no list and no count, and its name
  still counts when a move needs a name unique on both sides, so the scoped
  diff pairs the moves a diff of the whole inventories would. The current
  inventory must hold the exports of every named file the source still has,
  or they read as removed.

Extra current entries (--current-extra FILE):
  For a caller that adds to a recipe runner's output what the recipes do
  not record (update-skill's Category B: each export's params and
  return_type, read at its line, and the exports read by eye), FILE is an
  inventory in any input format above, merged into the current one before
  the diff: an entry with the name and file of a current entry fills each
  field that entry lacks (null or absent), and any other entry is added as
  an export of its own. Names and files compare as written, the file in the
  form Matching describes.

Canonicalization (applied symmetrically to BOTH sides before matching):
  The baseline extractor (skf-create-skill) and the re-extractor (audit step 2)
  can differ in cosmetic detail that would otherwise surface as false-positive
  "Changed"/"Removed"/"Added" entries. These deterministic transforms collapse
  the cosmetic differences:
    - quote-style          : normalize string-literal quotes in signatures
                             (double -> single), so `= "Hnsw"` == `= 'Hnsw'`.
    - stdlib-prefix        : strip module prefixes on well-known stdlib helpers
                             (typing., dataclasses., collections[.abc]., enum.),
                             so `typing.Optional[int]` == `Optional[int]`.
                             User-defined namespaces (e.g. `pkg.typing.X`) are
                             NOT collapsed.
    - reexport-resolution  : rewrite internal symbol names to their public
                             re-export name via the reexport map, so a renamed
                             public re-export (`_Impl` -> `Public`) matches the
                             baseline entry instead of showing up as
                             Removed `_Impl` + Added `Public`.

  The reexport map is taken from --reexport-map when provided; otherwise it is
  derived from the baseline provenance map itself (top-level `reexport_map`
  plus any per-entry `reexported_as`), the same projection produced by
  `skf-load-provenance.py normalize`.

  params (each parameter) and return_type are canonicalized the same way as
  a signature. A parameter the recipe runner records as {name, type,
  default, optional} is first written in the provenance map's form
  (skf-extraction-inventory.py typed_param: `name: type`, `name?: type`,
  ` = default`), so a runner's export compares with the map's entry.

  Signature format (keyed on the baseline's header): a provenance map that
  skf-extraction-inventory.py writes carries `signature_format: 2`, the
  shape whose params keep Python's `/` and bare `*` markers and whose
  return_type holds no one-line body. A baseline with no such stamp (a map
  written before it, or any other inventory), or a smaller number, predates
  that shape, so a difference between an older map and today's extractor is
  the extractor's, not the source's. Both sides then take the older shape
  first, two more transforms:
    - legacy-parameter-markers : drop a bare `/` or `*` item from params.
    - legacy-return-type-body  : cut a one-line body from a TS, JS, Rust or
                                 Go return type (by the entry's language,
                                 else its file's extension), by
                                 skf-extract-public-api.py's rule, so
                                 `void {}` == `void`.
  A stamped baseline is compared as it is.

Change detection:
  The diffed fields are type (compared through export-type, below),
  signature, params, return_type, async and line. async is compared for a
  function in Python or Rust, where no return type tells it: an entry marked
  `async: true` is async, and one of the recipe runner's without the mark is
  not, unless the baseline is older than signature_format 2, whose entries
  may lack it. A field is only compared when
  present (non-null) on BOTH sides: a field absent on one side means
  "insufficient data", never an asserted change.
  This avoids false positives when the two inventories carry different
  metadata. The line of a moved export is not compared: a move changes it.

  export-type: no record is rewritten, but when a matched export's two
  types differ, a semantic kind a by-eye read records is the base kind
  the recipe runner records for the same declaration when the base-kind
  side's canonical signature shows that form: `async_function` is
  `function` for an `async def`, `async function`, `async fn` or
  `async unsafe fn`, or a `const`, `let` or `var` bound to an `async`
  arrow or function (after `export`, `default`, `declare` or `pub`);
  `decorator` is `function` for a Python `def` or `async def`; `enum` is
  `class` for a Python class with a stdlib `Enum`, `IntEnum`, `StrEnum`,
  `ReprEnum`, `Flag` or `IntFlag` base. Either side may hold the by-eye
  kind; with no signature on the base-kind side the types differ. Each
  export whose types it takes as one counts once as `export-type` in
  applied_transforms.

  Any other two types are one only on proof, since today's signature
  cannot show what the map's entry was: the current inventory may carry
  `same_declarations`, the list of {name, file}
  skf-extraction-snapshot.py build proves declared today as they were at
  the map's own commit. It counts as `export-type` too. Any other such pair
  is reported, one with `re-export` included: an entry read by eye at a
  re-export and a declaration that has since left the file look the same.

  A signature has two parts, the parameters and the return type. A side
  carries the parameters as params or in its signature, and the return
  type as return_type or in its signature. When both sides carry a part
  but no field holds it on both (a provenance map's params and return_type
  against a snapshot's signature text), that part is never compared, and
  the export is listed in signature_unverified[]: a change there cannot be
  seen, so a diff that finds nothing does not pass for a verified one. One
  that signature_differs[] holds (below) is not listed there.

  Declarations. The current inventory may carry `declared_then` and
  `declared_now`, what skf-extraction-snapshot.py build reads of each
  function the map holds with params, at the map's commit and in the source.
  params, return_type and async are then compared through them, and only
  what they prove is a change: both must be read, the map must say what the
  first says, and skf-severity-classify.py's proven_change must name a
  category, which each changed[] row of the export carries as `proven`. Any
  other difference goes to signature_differs[] (`baseline_value` and
  `current_value`, and for lists `apart`: what one side alone holds, and
  whether the rest is `reordered`), unless changed[] has the export's type
  or signature, with its `why`:
    commit-not-read     the source at the map's commit could not be read: what
                        the map says is compared with a function that one line
                        declares today, and any other export stays in
                        signature_unverified[], as does a Python or Rust one of
                        which the map does not say whether it was async
    no-one-declaration  it is not one plain function declaration, now or then:
                        the `signature` row holds what its lines say
    map-otherwise       the map does not say what its own commit declares
    decorated           a Python function with a decorator or a Rust one with
                        an attribute that is not inert, now or then, which may
                        give a parameter itself or take others; or a Python
                        one whose name the file binds again after it
    not-parsed          Python's parser reads no function there, now or then,
                        so it may be decorated
    nothing-proven      a caller may not notice the change
  An entry that holds its `signature` as a text is compared by that text too,
  and one that gives a changed[] row has no row in signature_differs[].
  With no such lists, as in update-skill, the parts are compared as above.

Provenance labels:
  confidence and extraction_method describe the tool that extracted an export,
  not the source, so a difference in them is not drift. For an export matched
  on both sides, a label that differs (compared case-insensitively after trimming,
  and only when both sides have a value) is reported once per export in
  label_changes[]. A blank label counts as no value and is emitted as null.
  The stack spellings of extraction_method compare equal to the library ones
  (ast_bridge = ast-grep, source_reading = source-read); emitted values keep
  the spelling each side wrote. Label changes never enter changed[], never
  make an export count as changed, and never affect the exit code.

Output:
  JSON object:
    summary:            { added, removed, changed, moved, unchanged,
                          label_changes, ambiguous_names,
                          signature_unverified, not_public,
                          not_recorded, read_differently, no_source_file,
                          folded_variants, signature_differs }
    added:              list of entries present in current but not baseline
    removed:            list of entries present in baseline but not current
    changed:            list of { name, field, baseline_value, current_value,
                        file, line, confidence } where field is type,
                        signature, params, return_type, async or line, and
                        file, line and confidence are the export's current
                        ones; `proven`, a category, stands on the rows its
                        declarations prove (see Change detection)
    moved:              list of { name, previous_file, current_file,
                        previous_line, line, confidence }
    ambiguous_names:    list of { name, removed: [{file, line}], added:
                        [{file, line}] }: a name left on both sides that
                        occurs more than once on a side, so its entries stay
                        in removed[] and added[] unpaired
    label_changes:      list of { name, file, baseline: {confidence,
                        extraction_method}, current: {confidence,
                        extraction_method} }; informational, not drift
    signature_unverified: list of { name, file, baseline, current }: a
                        matched export with a signature part no field
                        holds on both sides (see Change detection);
                        baseline and current list which of signature,
                        params and return_type each side carries.
                        Informational: never a change, never in the exit
                        code
    not_public:         list of current entries marked `public: false`
                        that pair with no baseline entry and whose name is
                        not ambiguous (see Public surface): exports off a
                        public-api skill's public surface, left out of
                        added[]. Not drift, never in the exit code
    not_recorded:       list of current entries marked `exported_at_commit`
                        that pair with no baseline entry, and of those marked
                        `listed_default`, which keep that mark: exports
                        skf-extraction-snapshot.py build found only through
                        the default export a .js file names in an export
                        list, which no earlier release of SKF read, so that
                        the baseline lacks them says nothing of the source.
                        Such an entry pairs with no baseline entry in
                        another file: that one is removed, not moved. One
                        also marked `public: false`, which an earlier
                        release read but off the public surface, pairs as
                        any other, and stays in added[] when ambiguous
    read_differently:   list of the removed, changed and moved rows of files
                        that are what the baseline's commit holds, each with
                        read_as, the name of its list, and type, the
                        baseline's; the summary counts
                        their exports. Only for an inventory read at the
                        baseline's own commit (see there), as not_recorded
                        is but for its `listed_default` entries. Neither is
                        drift, nor in the exit code
    no_source_file:     list of baseline entries that name no file, pair
                        with no current entry and are proven not dropped
                        (see Matching), each with held_at_commit: the map
                        entry is at fault. Not drift, never in the exit code
    folded_variants:    list of { name, base, file }: the baseline entries
                        compared as their base (see Bookkeeping variants).
                        Not drift, never in the exit code
    signature_differs:  list of { name, field, baseline_value,
                        current_value, file, line, why }: the signature
                        parts that differ with nothing proven (see Change
                        detection); the summary counts their exports. Only
                        for an inventory that carries the declarations. Not
                        drift, never in the exit code
    unchanged_count:    number of entries that matched with no field change
                        (a label change or an unverified signature alone
                        leaves an entry unchanged)
    applied_transforms: list of { transform, count }: which canonicalization
                        transforms, and the export-type comparison,
                        actually fired and how many values each touched
                        (export-type: how many exports; empty when none
                        fired). Surfaced by audit
                        step 6's Provenance section so a reviewer can tell
                        which differences the diff collapsed.

  added[], removed[], not_public[], not_recorded[] and no_source_file[] hold normalized
  records: name, type, signature, params, return_type, file, line, confidence and
  extraction_method, and `public` when the entry carries a true or false
  mark (see Public surface); held_at_commit, found_in and unseen_in as Matching
  says.

  With --group-by source_library, each side is split by its entries'
  source_library (a stack's libraries; an entry without one falls in a
  null group, diffed against the other side's) and each group is diffed on
  its own, so an export never matches one of another library. The lists
  above then hold every group's items, each tagged with its source_library,
  the summary sums the groups, and two keys are added:
    group_by:           "source_library"
    groups:             list of { source_library, summary }, one per group
  An inventory whose entries all lack a source_library is an error when
  the other inventory's entries have one: its every export would land in
  the null group and read as added or removed.

  With --files, one key is added:
    file_scope:         { files, baseline_left_out, current_left_out }: the
                        paths FILE names, and the exports of each inventory
                        left out as outside them

  With -o, the JSON is written to the file and stdout gets one line:
  { status: "ok", output: <file>, summary: {...} }.

Exit codes:
  0  no export added, removed, changed or moved
  1  differences found
  2  error: an input that cannot be read or parsed, a --files file that is
     neither a path list nor a classify output, --group-by over an
     inventory whose entries all lack the field while the other's have it,
     an output that cannot be written, or a usage error ({status: "error",
     error} on stdout, or argparse's usage on stderr)
  Label differences (label_changes), unverified signatures
  (signature_unverified), exports off the public surface (not_public),
  what an audit of the map's own commit reads otherwise (not_recorded and
  read_differently),
  entries that name no file (no_source_file) and folded variants
  (folded_variants), and signatures nothing proves changed for a caller
  (signature_differs) do not count toward the exit code.
"""

from __future__ import annotations

import argparse
import collections
import importlib.util
import json
import re
import sys
from pathlib import Path

# Shipped scripts are consumer files, not a place for interpreter caches.
sys.dont_write_bytecode = True

_INVENTORY = None
_CLASSIFIER = None


def _typed_params(params: object, language: object) -> object:
    """A recipe runner's {name, type, default, optional} parameters in the provenance map's typed form, through
    skf-extraction-inventory.py's typed_param (loaded once from this folder); any other value as it is."""
    global _INVENTORY
    if not isinstance(params, list) or not any(isinstance(p, dict) for p in params):
        return params
    if _INVENTORY is None:
        path = Path(__file__).resolve().parent / "skf-extraction-inventory.py"
        spec = importlib.util.spec_from_file_location("skf_extraction_inventory", path)
        if spec is None or spec.loader is None:
            raise ImportError(f"cannot load {path}")
        _INVENTORY = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_INVENTORY)
    lang = language if isinstance(language, str) else None
    return [s for s in (_INVENTORY.typed_param(p, lang) for p in params) if s is not None]


# The signature_format of a provenance map whose signatures keep Python's
# `/` and bare `*` markers and no one-line body in a return type: the
# skf-extraction-inventory.py that writes them stamps it in the map's
# header. An older map has no stamp.
SIGNATURE_FORMAT = 2
_LEGACY_MARKERS = frozenset({"/", "*"})
# The languages whose one-line bodies an older extractor left in a return
# type, by file extension for an entry that names no language.
_BODY_LANGUAGES = {".ts": "typescript", ".tsx": "typescript", ".mts": "typescript", ".cts": "typescript",
                   ".js": "javascript", ".jsx": "javascript", ".mjs": "javascript", ".cjs": "javascript",
                   ".rs": "rust", ".go": "go"}
_EXTRACTOR = None


def legacy_signatures(signature_format: object) -> bool:
    """True when a map's signature_format predates SIGNATURE_FORMAT (no
    stamp, or a smaller number): its signatures are in the older shape."""
    if isinstance(signature_format, bool) or not isinstance(signature_format, int):
        return True
    return signature_format < SIGNATURE_FORMAT


def _body_language(language: object, file: object) -> str | None:
    if isinstance(language, str) and language in ("typescript", "tsx", "javascript", "jsx", "rust", "go"):
        return language
    if isinstance(file, str):
        return _BODY_LANGUAGES.get(Path(file).suffix.lower())
    return None


def _extractor():
    """skf-extract-public-api.py, loaded once from this folder."""
    global _EXTRACTOR
    if _EXTRACTOR is None:
        path = Path(__file__).resolve().parent / "skf-extract-public-api.py"
        spec = importlib.util.spec_from_file_location("skf_extract_public_api", path)
        if spec is None or spec.loader is None:
            raise ImportError(f"cannot load {path}")
        _EXTRACTOR = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_EXTRACTOR)
    return _EXTRACTOR


def _without_body(return_type: object, language: str) -> object:
    """A return type less the one-line body an older extractor left in it
    (`void {}` -> `void`), by skf-extract-public-api.py's rule; a type with
    no body as it is."""
    if not isinstance(return_type, str):
        return return_type
    cut = _extractor()._return_without_body(return_type, language)
    if cut is None:
        return return_type
    return cut or None


def legacy_shape(params: object, return_type: object, language: object, file: object,
                 transform_counts: collections.Counter | None = None) -> tuple[object, object]:
    """params (in the map's typed form) and return_type in the shape both
    sides of a diff against an older map share: no bare `/` or `*` item in
    params, no one-line body in a TS, JS, Rust or Go return type. Counts
    each transform that fires in transform_counts."""
    counts = transform_counts if transform_counts is not None else collections.Counter()
    if isinstance(params, (list, tuple)) and any(isinstance(p, str) and p.strip() in _LEGACY_MARKERS for p in params):
        params = type(params)(p for p in params if not (isinstance(p, str) and p.strip() in _LEGACY_MARKERS))
        counts["legacy-parameter-markers"] += 1
    body_language = _body_language(language, file)
    if body_language is not None:
        cut = _without_body(return_type, body_language)
        if cut != return_type:
            return_type = cut
            counts["legacy-return-type-body"] += 1
    return params, return_type


def signature_form(params: object, return_type: object, file: object, legacy: bool,
                   transform_counts: collections.Counter | None = None) -> tuple[object, object]:
    """(params, return_type) of a function declared in `file` as the diff compares them: in the map's typed form,
    legacy_shape's with `legacy`, and canonical."""
    counts = transform_counts if transform_counts is not None else collections.Counter()
    language = _extractor()._file_language(file) if isinstance(file, str) else None
    params = _typed_params(params, language)
    if legacy:
        params, return_type = legacy_shape(params, return_type, language, file, counts)
    return _canon_value(params, counts), _canon_value(return_type, counts)


# Fields compared for change detection (in order).
# "name" and "file" identify the export and are not diffed as fields; a file
# change is tracked separately in the "moved" list.
# Provenance labels are excluded too: they say which tool extracted the export,
# so a relabel is reported in label_changes[] and is never drift.
# params and return_type are the provenance map's form of a signature.
DIFF_FIELDS = ["type", "signature", "params", "return_type", "async", "line"]

# The fields that hold a signature, and for each of its two parts (the
# parameters, the return type) the fields that hold that part: a signature
# string holds both.
SIGNATURE_FIELDS = ("signature", "params", "return_type")
SIGNATURE_PARTS = (("params", "signature"), ("return_type", "signature"))

# The one --group-by field: a stack's per-library split.
GROUP_FIELDS = ["source_library"]

# Provenance labels compared for the informational label_changes[] list.
LABEL_FIELDS = ["confidence", "extraction_method"]

# Stack provenance maps spell extraction_method differently from library maps
# and the audit re-index; compare them as the same tool.
_METHOD_ALIASES = {"ast_bridge": "ast-grep", "source_reading": "source-read"}

# Well-known stdlib module prefixes whose unqualified form is importable at
# the call site. Longer prefixes must precede their own containing prefix
# (collections.abc before collections) so the alternation strips the longest.
# The negative lookbehind `(?<![\w.])` ensures we only strip a top-level module
# reference, never a user-defined namespace such as `pkg.typing.Foo`.
_STDLIB_PREFIX_RE = re.compile(
    r"(?<![\w.])(?:typing|dataclasses|collections\.abc|collections|enum)\."
)

# export-type: a semantic kind a by-eye read records, against the base kind
# the recipe runner records for the same declaration, names one kind when
# the base-kind side's canonical signature shows that form. Any other pair
# of types, or a base-kind side with no signature, is compared as written.
# An async form: `async def`, `async function`, `async fn` or `async unsafe
# fn`, or a `const` / `let` / `var` bound to an `async` arrow or function
# (`export const add = async (x) => x;`), after any `export`, `default`,
# `declare` or `pub` modifier.
_ASYNC_FORM_RE = re.compile(
    r"^\s*(?:(?:export|default|declare|pub(?:\s*\([^()]*\))?)\s+)*"
    r"(?:async\s+(?:unsafe\s+)?(?:def|function|fn)\b"
    r"|(?:const|let|var)\s+[\w$]+\s*(?::(?:[^=]|=>)*)?=\s*async\b)"
)
_DEF_FORM_RE = re.compile(r"^\s*(?:async\s+)?def\s")
_CLASS_BASES_RE = re.compile(r"^\s*class\s+\w+\s*\(([^()]*)\)")
_ENUM_BASES = frozenset({"Enum", "IntEnum", "StrEnum", "ReprEnum", "Flag", "IntFlag"})


def _enum_class_form(signature: str) -> bool:
    """True when a Python class declaration lists a stdlib enum base."""
    m = _CLASS_BASES_RE.match(signature)
    return m is not None and any(base.strip() in _ENUM_BASES for base in m.group(1).split(","))


# (by-eye kind, base kind) -> the test of the base-kind side's signature.
EXPORT_TYPE_FORMS = {
    ("async_function", "function"): lambda signature: _ASYNC_FORM_RE.match(signature) is not None,
    ("decorator", "function"): lambda signature: _DEF_FORM_RE.match(signature) is not None,
    ("enum", "class"): _enum_class_form,
}


# --------------------------------------------------------------------------
# Loading
# --------------------------------------------------------------------------


def load_json(path: Path) -> tuple[object, str | None]:
    """Read and parse a JSON file. Returns (data, error_message)."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        return None, f"Cannot read file '{path}': {exc}"
    try:
        return json.loads(text), None
    except json.JSONDecodeError as exc:
        return None, f"Invalid JSON in '{path}': {exc}"


def entries_from_data(data: object, source: str = "") -> tuple[list[dict], str | None]:
    """Extract the export-entry list from an already-parsed inventory.

    Accepts:
      - [...]                 (plain array)
      - {"exports": [...]}    (extraction-snapshot format)
      - {"entries": [...]}    (provenance-map.json format)
      - {name: {...}, ...}    (name-keyed object of entry objects)

    Returns (entries, error_message).
    """
    where = f" in '{source}'" if source else ""
    if isinstance(data, list):
        return data, None
    if isinstance(data, dict):
        if isinstance(data.get("exports"), list):
            return data["exports"], None
        if isinstance(data.get("entries"), list):
            return data["entries"], None
        # A plain name-keyed object of entries (some inventory formats).
        values = list(data.values())
        if values and all(isinstance(v, dict) for v in values):
            return values, None
        return [], (
            f"Unrecognised inventory format{where}: expected array or object "
            f"with an 'exports' or 'entries' key"
        )
    return [], f"Unrecognised inventory format{where}: top-level value must be array or object"


def load_inventory(path: Path) -> tuple[list[dict], str | None]:
    """Load an export inventory from a JSON file (thin wrapper, back-compat).

    Returns (exports, error_message).
    """
    data, err = load_json(path)
    if err:
        return [], err
    return entries_from_data(data, str(path))


# The keys one field may be written under (see Input): an entry lacks the
# field only when it has none of them.
_ALIAS_GROUPS = {
    key: group
    for group in (("name", "export_name"), ("type", "export_type"), ("file", "source_file"),
                  ("line", "source_line"))
    for key in group
}


def merge_extra(entries: list[dict], extra: list[dict]) -> list[dict]:
    """The current entries with --current-extra's merged in by name and file:
    an extra entry fills each field the entry of its name and file lacks,
    and one with no such entry is added.

    >>> merge_extra([{"export_name": "f", "source_file": "a.py", "source_line": 3}],
    ...             [{"export_name": "f", "source_file": "./a.py", "params": ["x: int"]},
    ...              {"name": "g", "file": "a.py", "line": 9}])
    [{'export_name': 'f', 'source_file': 'a.py', 'source_line': 3, 'params': ['x: int']}, {'name': 'g', 'file': 'a.py', 'line': 9}]
    """
    merged = [dict(entry) if isinstance(entry, dict) else entry for entry in entries]
    by_key: dict[tuple, dict] = {}
    for entry in merged:
        if isinstance(entry, dict):
            name = _first(entry, "name", "export_name")
            if isinstance(name, str):
                by_key.setdefault((name.strip(), _file_key(_first(entry, "file", "source_file"))), entry)
    for item in extra:
        if not isinstance(item, dict):
            continue
        name = _first(item, "name", "export_name")
        target = by_key.get((name.strip(), _file_key(_first(item, "file", "source_file")))) \
            if isinstance(name, str) else None
        if target is None:
            merged.append(dict(item))
            continue
        for field, value in item.items():
            if value is not None and all(target.get(key) is None for key in _ALIAS_GROUPS.get(field, (field,))):
                target[field] = value
    return merged


def files_from_data(data: object, source: str = "") -> tuple[list[str], str | None]:
    """The paths of a --files file, already parsed.

    Accepts:
      - [...]                 (a JSON array of paths)
      - {"category_a": {...}} (skf-classify-changed-files.py classify output:
                               category_a's modified, added and deleted
                               paths, and both paths of each moved_files item)

    Returns (paths, error_message).
    """
    where = f" in '{source}'" if source else ""
    if isinstance(data, list):
        if all(isinstance(path, str) for path in data):
            return data, None
        return [], f"--files list{where} must hold only path strings"
    if not isinstance(data, dict) or not isinstance(data.get("category_a"), dict):
        return [], (
            f"Unrecognised --files format{where}: expected an array of paths or "
            f"the output of skf-classify-changed-files.py classify"
        )
    paths: list[str] = []
    for key in ("modified", "added", "deleted"):
        listed = data["category_a"].get(key, [])
        if not isinstance(listed, list) or not all(isinstance(path, str) for path in listed):
            return [], f"--files category_a.{key}{where} must be a list of paths"
        paths.extend(listed)
    moves = data.get("moved_files", [])
    if not isinstance(moves, list) or not all(isinstance(move, dict) for move in moves):
        return [], f"--files moved_files{where} must be a list of {{old_path, new_path}} objects"
    for move in moves:
        paths.extend(move[key] for key in ("old_path", "new_path") if isinstance(move.get(key), str))
    return paths, None


def variants_from_data(data: object) -> dict[tuple, str]:
    """The bookkeeping variants an extraction snapshot proves, as {(name,
    file key): base}; {} for an inventory that carries none. An item that is
    not {name, base, file} is skipped.

    >>> variants_from_data({"exports": [], "variants": [{"name": "X_def", "base": "X", "file": "./a.ts"}]})
    {('X_def', 'a.ts'): 'X'}
    """
    listed = data.get("variants") if isinstance(data, dict) else None
    out: dict[tuple, str] = {}
    for item in listed if isinstance(listed, list) else []:
        if not isinstance(item, dict):
            continue
        name, base, file = item.get("name"), item.get("base"), _file_key(item.get("file"))
        if isinstance(name, str) and isinstance(base, str) and name.strip() and base.strip() and file:
            out[(name.strip(), file)] = base.strip()
    return out


def unsourced_from_data(data: object) -> tuple[dict[str, bool], dict[str, list[str]], dict[str, dict]]:
    """({name: held_at_commit} of the entries with no source file an
    extraction snapshot proves the source did not drop, {name: files} of
    the ones its relocation check found in more than one, {name: {file,
    line}} of the ones a line that may give names no file holds leaves
    unproven); all empty for an inventory that carries none. A malformed
    item is skipped.

    >>> unsourced_from_data({"unsourced": [{"name": "A", "held_at_commit": False}, {"name": "B"}, 1],
    ...                      "found_in_several": [{"name": "C", "files": ["a.ts", "b.ts"]}],
    ...                      "unseen_names": [{"name": "D", "file": "index.ts", "line": 3}]})
    ({'A': False}, {'C': ['a.ts', 'b.ts']}, {'D': {'file': 'index.ts', 'line': 3}})
    """
    def items(key: str, field: str, kind: type) -> dict:
        listed = data.get(key) if isinstance(data, dict) else None
        return {item["name"].strip(): item[field] for item in (listed if isinstance(listed, list) else [])
                if isinstance(item, dict) and isinstance(item.get("name"), str) and isinstance(item.get(field), kind)}

    lines = items("unseen_names", "line", int)
    return (items("unsourced", "held_at_commit", bool), items("found_in_several", "files", list),
            {name: {"file": file, "line": lines.get(name)} for name, file in items("unseen_names", "file", str).items()})


def same_from_data(data: object) -> set[tuple]:
    """The (name, file key) of each export an extraction snapshot proves
    declared today as at the map's commit; empty for an inventory that
    lists none. An item that is not {name, file} is skipped.

    >>> same_from_data({"exports": [], "same_declarations": [{"name": "Card", "file": "./a.tsx"}, 1]})
    {('Card', 'a.tsx')}
    """
    listed = data.get("same_declarations") if isinstance(data, dict) else None
    return {(item["name"].strip(), _file_key(item.get("file"))) for item in (listed if isinstance(listed, list) else [])
            if isinstance(item, dict) and isinstance(item.get("name"), str) and _file_key(item.get("file"))}


def at_commit_from_data(data: object) -> set[str]:
    """The file keys of an extraction snapshot's `files_at_map_commit`; empty
    for an inventory that has none, whose diff is as it always was.

    >>> at_commit_from_data({"exports": [], "files_at_map_commit": ["./a.ts"]})
    {'a.ts'}
    """
    listed = data.get("files_at_map_commit") if isinstance(data, dict) else None
    return {key for key in map(_file_key, listed) if key} if isinstance(listed, list) else set()


# --------------------------------------------------------------------------
# Re-export map
# --------------------------------------------------------------------------


def declared_from_data(data: object, reexport_map: dict[str, str], legacy: bool) -> tuple[dict, dict] | None:
    """({key: declaration} at the map's commit, {key: declaration} in the source read) of a snapshot that carries
    `declared_then` and `declared_now`, None for any other inventory. A declaration is its params and return_type as
    the diff compares them, its async, and `text`, the item as the snapshot holds it, or the `forms` of one that is not
    one plain declaration, with the three parts when one line gives them; or its `unread` reason alone."""
    if not isinstance(data, dict) or not all(isinstance(data.get(s), list) for s in ("declared_then", "declared_now")):
        return None
    sides: list[dict] = []
    for side in ("declared_then", "declared_now"):
        held = {}
        for item in data[side]:
            name, file = item["name"], item["file"]
            parts = {key: item[key] for key in ("unread", "forms") if key in item} or {"text": item}
            if "params" in item:
                params, return_type = signature_form(item["params"], item["return_type"], file, legacy)
                parts.update({"params": params, "return_type": return_type, "async": item["async"]})
            held[(reexport_map.get(name, name), _file_key(file))] = parts
        sides.append(held)
    return sides[0], sides[1]


def declared_form(name: str, parts: dict, language: str | None) -> str:
    """What one declaration says, on one line: `async f(a: int, b = 1) -> str`. Outside Python and Rust the return type
    tells what `async` does."""
    mark = "async " if parts.get("async") and language in ("python", "rust") else ""
    returns = f" -> {parts['return_type']}" if parts.get("return_type") else ""
    return f"{mark}{name}({', '.join(map(str, parts.get('params') or []))}){returns}"


def _forms(said: dict, file: str) -> list[str]:
    """What the lines that declare a function say: its `forms`, or the one of a plain declaration."""
    return said["forms"] if "forms" in said else [
        declared_form(said["text"]["name"], said["text"], _extractor()._file_language(file))]


def _with_extracted(entry: dict) -> dict:
    """The entry with the params and return_type the recipe runner read in
    place of the ones a repair read by eye (extracted_signature). A part it
    holds as null stays the entry's own: a null is never compared, so it
    would hide a type the source has gained since. `unread` names it."""
    read = entry.get("extracted_signature")
    if not isinstance(read, dict):
        return entry
    held = {part: read[part] for part in ("params", "return_type") if read.get(part) is not None}
    return {**entry, **held, "unread": [part for part in ("params", "return_type") if part not in held]}


def extract_reexport_map(data: object) -> dict[str, str]:
    """Derive the {internal -> public} re-export map from a provenance map.

    Mirrors skf-load-provenance.extract_reexport_map:
      1. top-level `reexport_map` object, plus
      2. per-entry `reexported_as` on `entries[]` items
         ({"export_name": "_Impl", "reexported_as": "Public"}).
    Non-string keys/values are skipped. Returns {} for non-dict input.
    """
    out: dict[str, str] = {}
    if not isinstance(data, dict):
        return out
    top = data.get("reexport_map")
    if isinstance(top, dict):
        for k, v in top.items():
            if isinstance(k, str) and isinstance(v, str):
                out[k] = v
    entries = data.get("entries")
    if isinstance(entries, list):
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            internal = entry.get("export_name")
            public = entry.get("reexported_as")
            if isinstance(internal, str) and isinstance(public, str):
                out.setdefault(internal, public)
    return out


def load_reexport_map(path: Path) -> tuple[dict[str, str], str | None]:
    """Load an explicit re-export map file.

    Accepts either a plain {internal: public} object or the full
    `skf-load-provenance.py normalize` output (which nests it under the
    `reexport_map` key). Non-string pairs are skipped.
    """
    data, err = load_json(path)
    if err:
        return {}, err
    if not isinstance(data, dict):
        return {}, f"reexport map '{path}' must be a JSON object"
    src = data["reexport_map"] if isinstance(data.get("reexport_map"), dict) else data
    return {k: v for k, v in src.items() if isinstance(k, str) and isinstance(v, str)}, None


# --------------------------------------------------------------------------
# Canonicalization
# --------------------------------------------------------------------------


def _first(entry: dict, *keys: str) -> object:
    """First non-null value among the given keys (field-name aliasing)."""
    for k in keys:
        v = entry.get(k)
        if v is not None:
            return v
    return None


def canon_signature(sig: object) -> tuple[object, set[str]]:
    """Canonicalize a signature string. Returns (canonical, transforms_fired).

    Non-string input passes through unchanged (empty transform set).
    """
    if not isinstance(sig, str):
        return sig, set()
    applied: set[str] = set()
    out = sig
    if '"' in out:
        out = out.replace('"', "'")
        applied.add("quote-style")
    stripped = _STDLIB_PREFIX_RE.sub("", out)
    if stripped != out:
        applied.add("stdlib-prefix")
        out = stripped
    return out, applied


def _canon_value(value: object, transform_counts: collections.Counter) -> object:
    """Canonicalize a signature, a return type or each item of a parameter list."""
    if isinstance(value, list):
        return [_canon_value(item, transform_counts) for item in value]
    canon, fired = canon_signature(value)
    for t in fired:
        transform_counts[t] += 1
    return canon


def _is_line(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _file_key(file: object) -> str | None:
    """The file half of an export's key: stripped, forward slashes, no
    leading `./` (normalize_rel_path of skf-resolve-authoritative-files.py),
    or None when the entry names no file."""
    if not isinstance(file, str):
        return None
    path = file.strip().replace("\\", "/")
    while path.startswith("./"):
        path = path[2:]
    return path or None


def _shows_async(file: str) -> bool:
    """Whether `async` is a part of a function's signature in `file`: outside Python and Rust the return type tells it."""
    return _extractor()._file_language(file) in ("python", "rust")


def _async(entry: dict, stamped: bool) -> bool | None:
    """Whether a Python or Rust entry is an async function, None when nothing says so. The recipe runner writes `async:
    true`, and no key for any other function; a map without its format stamp may lack the key either way."""
    file = _first(entry, "file", "source_file")
    if not isinstance(file, str) or not _shows_async(file):
        return None
    if entry.get("async") is True:
        return True
    by_runner = _label_key("extraction_method", entry.get("extraction_method")) == "ast-grep" \
        and entry.get("params") is not None and _first(entry, "type", "export_type") == "function"
    return False if stamped and by_runner else None


def _normalize_entries(
    entries: list[dict],
    reexport_map: dict[str, str],
    transform_counts: collections.Counter,
    legacy: bool = False,
    stamped: bool = False,
) -> dict[tuple, dict]:
    """Build a dict of canonicalized records keyed by (name, file).

    Applies field-name aliasing, signature canonicalization, and re-export
    name resolution; with legacy (a baseline map older than
    SIGNATURE_FORMAT), legacy_shape's params and return_type. Accumulates
    fired-transform counts into transform_counts.
    Nameless entries are skipped. The key holds the file in _file_key's form;
    the record keeps it as written. When one (name, file) repeats, the entry
    on the first line wins, whatever order the inventory lists them in (an
    entry with no line only wins when no other has one).
    """
    result: dict[tuple, dict] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        entry = _with_extracted(entry)
        raw_name = _first(entry, "name", "export_name")
        if not isinstance(raw_name, str) or not raw_name.strip():
            continue
        name = raw_name.strip()
        resolved = reexport_map.get(name, name)
        if resolved != name:
            transform_counts["reexport-resolution"] += 1
            name = resolved

        # Normalized record: also the public entry shape emitted in
        # added[]/removed[], so both sides render into one consistent table
        # regardless of the input shape they came from.
        file = _first(entry, "file", "source_file")
        params = _typed_params(entry.get("params"), entry.get("language"))
        return_type = entry.get("return_type")
        if legacy:
            params, return_type = legacy_shape(params, return_type, entry.get("language"), file, transform_counts)
        record = {
            "name": name,
            "type": _first(entry, "type", "export_type"),
            "signature": _canon_value(entry.get("signature"), transform_counts),
            "params": _canon_value(params, transform_counts),
            "return_type": _canon_value(return_type, transform_counts),
            "file": file,
            "line": _first(entry, "line", "source_line"),
            "confidence": entry.get("confidence"),
            "extraction_method": entry.get("extraction_method"),
        }
        # The snapshot's public-surface mark, kept only when it is one, so an
        # unmarked inventory's records are as before.
        if isinstance(entry.get("public"), bool):
            record["public"] = entry["public"]
        if entry.get("exported_at_commit") is True:
            record["exported_at_commit"] = True
        if entry.get("listed_default") is True:
            record["listed_default"] = True
        if entry.get("unread"):
            record["unread"] = entry["unread"]
        if (is_async := _async(entry, stamped)) is not None:
            record["async"] = is_async
        if isinstance(entry.get("declared"), dict):  # the snapshot's, beside a signature that was cut
            record["declared"] = entry["declared"]
        key = (name, _file_key(record["file"]))
        kept = result.get(key)
        if kept is not None and not (
            _is_line(record["line"]) and (not _is_line(kept["line"]) or record["line"] < kept["line"])
        ):
            continue
        result[key] = record
    return result


def _label_key(field: str, value: object) -> object:
    """Comparison key for a provenance label, or None when the side has no value.

    Strings compare case-insensitively after trimming; a blank string counts
    as no value. Stack extraction_method spellings map to the library ones.
    """
    if value is None:
        return None
    if isinstance(value, str):
        value = value.strip().casefold()
        if not value:
            return None
        if field == "extraction_method":
            value = _METHOD_ALIASES.get(value, value)
    return value


def _label_side(rec: dict) -> dict:
    """One side's labels as emitted: the value as written, or null when blank."""
    return {
        k: (rec.get(k) if _label_key(k, rec.get(k)) is not None else None)
        for k in LABEL_FIELDS
    }


def _label_change(base_rec: dict, curr_rec: dict) -> dict | None:
    """The label_changes[] item for one matched export, or None when labels agree.

    A label is compared only when both sides have a value for it.
    """
    for field in LABEL_FIELDS:
        base_key = _label_key(field, base_rec.get(field))
        curr_key = _label_key(field, curr_rec.get(field))
        if base_key is None or curr_key is None:
            continue
        if base_key != curr_key:
            return {
                "name": curr_rec["name"],
                "file": curr_rec["file"],
                "baseline": _label_side(base_rec),
                "current": _label_side(curr_rec),
            }
    return None


def _export_type_collapses(base_rec: dict, curr_rec: dict) -> bool:
    """True when two matched records' types name one kind (EXPORT_TYPE_FORMS):
    one side's by-eye kind against the other's base kind, whose canonical
    signature shows that form. Either side may hold the by-eye kind."""
    for by_eye, base in ((base_rec, curr_rec), (curr_rec, base_rec)):
        kinds = (by_eye.get("type"), base.get("type"))
        signature = base.get("signature")
        if not all(isinstance(kind, str) for kind in kinds) or not isinstance(signature, str):
            continue
        form = EXPORT_TYPE_FORMS.get(kinds)
        if form is not None and form(signature):
            return True
    return False


def _with_declared_parts(rec: dict, legacy: bool, transform_counts: collections.Counter) -> dict:
    """A record with the params and return_type its signature declares, in
    the provenance map's form (legacy_shape's with legacy), for each of the
    two it lacks; as it is when the runner's signature reader cannot read
    its signature. A cut signature is not read: the snapshot has beside it
    what the runner read from the whole line (`declared`)."""
    signature, file = rec.get("signature"), rec.get("file")
    language = _extractor()._file_language(file) if isinstance(file, str) else None
    if not isinstance(signature, str) or not language:
        return rec
    whole = rec.get("declared")
    params, return_type = (_extractor().signature_parts(signature, language, rec["name"]) if whole is None
                           else (whole.get("params"), whole.get("return_type")))
    if params is None:
        return rec
    params = _typed_params(params, language)
    if legacy:
        params, return_type = legacy_shape(params, return_type, language, file, transform_counts)
    if whole is not None:  # read from the source as written, where a record's signature has its canonical form
        params, return_type = (_canon_value(part, collections.Counter()) for part in (params, return_type))
    return {**rec, "params": params if rec.get("params") is None else rec["params"],
            "return_type": return_type if rec.get("return_type") is None else rec["return_type"]}


def _fold_variants(baseline: dict[tuple, dict], variants: dict[tuple, str], current: dict[tuple, dict]) \
        -> tuple[dict[tuple, dict], dict[tuple, list[dict]], list[dict]]:
    """(baseline less the entries `variants` names, those entries' records
    by the key of the base they stand for and under its name, the
    folded_variants[] list). A base the baseline does not hold itself takes
    its first variant's record, so it is no addition."""
    kept: dict[tuple, dict] = {}
    seconds: dict[tuple, list[dict]] = collections.defaultdict(list)
    listed: list[dict] = []
    for key, record in baseline.items():
        base = variants.get(key)
        if base is None:
            kept[key] = record
            continue
        listed.append({"name": key[0], "base": base, "file": record["file"]})
        seconds[(base, key[1])].append({**record, "name": base})
    for key, records in seconds.items():
        # An entry of the same type that names no file is this export too, where its name is in one file.
        plain = kept.get((key[0], None), {}).get("type")
        if key not in kept and plain and plain == records[0]["type"] \
                and sum(name == key[0] for name, _ in current) == 1:
            kept[key] = kept.pop((key[0], None))
        kept.setdefault(key, records[0])
    return kept, seconds, listed


def _signature_fields(rec: dict) -> list[str]:
    return [field for field in SIGNATURE_FIELDS if rec.get(field) is not None]


def _unverified_signature(base_rec: dict, curr_rec: dict) -> dict | None:
    """The signature_unverified[] item for one matched export, or None when
    every signature part both sides carry sits in a field both sides have, or
    is one the runner never read (_with_extracted's `unread`)."""
    for fields in SIGNATURE_PARTS:
        if fields[0] in base_rec.get("unread", ()):
            continue
        base_has = {field for field in fields if base_rec.get(field) is not None}
        curr_has = {field for field in fields if curr_rec.get(field) is not None}
        if base_has and curr_has and not (base_has & curr_has):
            return {
                "name": curr_rec["name"],
                "file": curr_rec["file"],
                "baseline": _signature_fields(base_rec),
                "current": _signature_fields(curr_rec),
            }
    return None


# --------------------------------------------------------------------------
# Diff
# --------------------------------------------------------------------------


def _classifier():
    """skf-severity-classify.py, loaded once from this folder: it says what two declarations prove."""
    global _CLASSIFIER
    if _CLASSIFIER is None:
        path = Path(__file__).resolve().parent / "skf-severity-classify.py"
        spec = importlib.util.spec_from_file_location("skf_severity_classify", path)
        if spec is None or spec.loader is None:
            raise ImportError(f"cannot load {path}")
        _CLASSIFIER = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_CLASSIFIER)
    return _CLASSIFIER


def _apart(before: list, after: list, file: str) -> dict:
    """{baseline, current, reordered} of two lists of parameters, or of a name's declarations: what one side alone
    holds, and whether the others stand in another order."""
    sides = [[(_classifier().parameter_key(item, file), item) for item in side] for side in (before, after)]
    only, both = [], []
    for side, other in (sides, reversed(sides)):
        left = collections.Counter(key for key, _ in other)
        only.append([])
        both.append([])
        for key, item in side:
            (both if left[key] > 0 else only)[-1].append(key if left[key] > 0 else item)
            left[key] -= 1
    return {"baseline": only[0], "current": only[1], "reordered": both[0] != both[1]}


def _signature_rows(held: dict, shown: dict, then: dict | None, now: dict | None, own: bool) \
        -> tuple[str | None, list[tuple]]:
    """(category, rows) for a map entry (`held`) and the same export today (`shown`): the (field, map's value, today's
    value, why) of each part the two do not say alike, and the category its declarations prove, None when they prove
    none. They can only when each is one plain declaration, `then` at the map's commit and `now` today, and the map
    says what `then` says. `why` tells what kept them from it. Spacing is no difference, nor is a list default that is
    now the tuple of its items. A function that is not one plain declaration has one `signature` row, with what the
    lines that declare it say at the map's commit and today; none at the map's `own` commit, where they say the same.
    Where that commit could not be read, the map alone says what it was, of a function that one line declares today; any
    other export (a class, an alias, one of several overloads) has no row: nothing says that it changed."""
    then, now, file = then or {}, now or {}, shown["file"]
    both, unread = "text" in then and "text" in now, "unread" in then
    if unread and "params" not in now:
        return None, []

    def same(one: object, other: object) -> bool:
        quotes, key = _classifier()._quotes(file), _classifier().parameter_key
        return _classifier()._squash(one, quotes) == _classifier()._squash(other, quotes) or (
            isinstance(one, list) and isinstance(other, list)
            and [key(item, file) for item in one] == [key(item, file) for item in other])

    rows = []
    for part in ("params", "return_type"):
        before, after = held.get(part), shown.get(part)
        if same(before, after):
            continue
        # A part only one side states is a difference when the source's own changed: a map may hold a return type
        # someone inferred, which no declaration ever stated. Where the older one could not be read, nothing says so.
        if None not in (before, after) or unread or both and not same(then[part], now[part]):
            rows.append((part, before, after))
    if not both:
        why = then.get("unread") or "no-one-declaration"
        if unread:
            if held.get("async") not in (None, now["async"]):
                rows.append(("async", held["async"], now["async"]))
        elif then and now and not own:
            forms = _forms(then, file), _forms(now, file)
            if not same(*forms):
                rows = [("signature", *forms)]
    elif not same(held.get("params"), then["params"]):
        why = "map-otherwise"
    else:
        was, is_now = then["text"], now["text"]
        if was["async"] != is_now["async"] and _shows_async(file):
            rows.append(("async", was["async"], is_now["async"]))
        category = _classifier().proven_change(was, is_now, file)
        if category is not None:
            return category, [(*row, None) for row in rows]
        unchanged = all(was[part] == is_now[part] for part in ("params", "return_type", "async"))
        doubts = {was.get("doubt"), is_now.get("doubt")}
        why = "map-otherwise" if unchanged else next(
            (doubt for doubt in ("decorated", "not-parsed") if doubt in doubts), "nothing-proven")
    return None, [(*row, why) for row in rows]


LISTS = ["added", "removed", "changed", "moved", "ambiguous_names", "label_changes", "signature_unverified",
         "not_public", "not_recorded", "read_differently", "no_source_file", "folded_variants", "signature_differs"]
# The two that only an inventory with files_at_map_commit gets (or, for the first, one with a `listed_default` mark),
# and the one only an inventory with declared_then does.
COMMIT_LISTS = ("not_recorded", "read_differently")
DECLARED_LIST = "signature_differs"
# What a record holds for the comparison alone: no list shows it.
_COMPARED_ONLY = frozenset({"declared", "exported_at_commit", "unread", "async"})


def _key_order(key: tuple) -> tuple:
    return (key[0], key[1] or "")


def _file_line(rec: dict) -> dict:
    return {"file": rec["file"], "line": rec["line"]}


def _diff_records(
    baseline: dict[tuple, dict],
    current: dict[tuple, dict],
    unchanged_names: collections.Counter | None = None,
    transform_counts: collections.Counter | None = None,
    files_recorded: bool = False,
    legacy: bool = False,
    variants: dict[tuple, str] | None = None,
    same: set[tuple] | frozenset = frozenset(),
    unsourced: tuple[dict[str, bool], dict[str, list[str]], dict[str, dict]] | None = None,
    at_commit: set[str] | frozenset = frozenset(),
    declared: tuple[dict, dict] | None = None,
) -> dict:
    """Diff two (name, file)-keyed record sets: the LISTS, plus the counts
    unchanged_count, changed_exports (exports with a changed field) and
    read_exports (those of read_differently[]).

    unchanged_names counts the names of exports left out of both sets as
    unchanged (--files): each counts on both sides when a move needs a name
    unique on both sides. transform_counts gains one export-type for each
    matched export whose types name one kind (_export_type_collapses).
    files_recorded says the baseline records its exports' files, so a
    leftover baseline entry that names none goes to no_source_file[] when
    unsourced, unsourced_from_data's, proves it. variants is
    variants_from_data's, same same_from_data's, at_commit
    at_commit_from_data's, declared declared_from_data's, and legacy says
    both sides' signatures take the older shape.
    """
    if transform_counts is None:
        transform_counts = collections.Counter()

    def unchanged_files(*files: str | None) -> bool:
        return bool(at_commit) and all(file is None or file in at_commit for file in files)

    # A variant is compared as its base only where the current inventory holds that base.
    baseline, seconds, folded_variants = _fold_variants(
        baseline, {key: base for key, base in (variants or {}).items() if (base, key[1]) in current}, current)
    removed_keys = sorted((k for k in baseline if k not in current), key=_key_order)
    added_keys = sorted((k for k in current if k not in baseline), key=_key_order)
    # A `listed_default` entry that no earlier release read, so not one only marked off its public surface, is not
    # recorded: a baseline entry of its name in another file is gone all the same, and only one with no file is it.
    unrecorded = {k for k in added_keys if current[k].get("listed_default") and current[k].get("public") is not False}
    unpaired = {k for k in unrecorded if (k[0], None) not in baseline}

    # A leftover is paired as a move only when its name occurs once on each
    # side; any other name left on both sides is ambiguous.
    base_names = collections.Counter(name for name, _ in baseline)
    curr_names = collections.Counter(key[0] for key in current if key not in unpaired)
    if unchanged_names:
        base_names.update(unchanged_names)
        curr_names.update(unchanged_names)
    removed_by_name: dict[str, list[tuple]] = collections.defaultdict(list)
    added_by_name: dict[str, list[tuple]] = collections.defaultdict(list)
    for key in removed_keys:
        removed_by_name[key[0]].append(key)
    for key in added_keys:
        if key not in unpaired:
            added_by_name[key[0]].append(key)

    pairs: list[tuple[tuple, tuple]] = [(key, key) for key in baseline if key in current]
    no_source_file: list[dict] = []
    if files_recorded:
        proven, several, unseen = unsourced or ({}, {}, {})
        for key in [k for k in removed_keys if k[1] is None]:
            name = key[0]
            if name in added_by_name and base_names[name] == 1 and curr_names[name] == 1:
                continue  # paired by its name below
            if name in several:
                baseline[key] = {**baseline[key], "found_in": several[name]}
            if name in unseen:
                baseline[key] = {**baseline[key], "unseen_in": unseen[name]}
            if name not in proven:
                continue
            no_source_file.append({**baseline[key], "held_at_commit": proven[name]})
            removed_keys.remove(key)
            removed_by_name[name].remove(key)
            if not removed_by_name[name]:
                del removed_by_name[name]
    ambiguous_names: list[dict] = []
    for name in sorted(set(removed_by_name) & set(added_by_name)):
        if base_names[name] == 1 and curr_names[name] == 1:
            pairs.append((removed_by_name[name][0], added_by_name[name][0]))
            continue
        ambiguous_names.append({
            "name": name,
            "removed": [_file_line(baseline[k]) for k in removed_by_name[name]],
            "added": [_file_line(current[k]) for k in added_by_name[name]],
        })
    paired_base = {base_key for base_key, _ in pairs}
    paired_curr = {curr_key for _, curr_key in pairs}

    # Emit normalized entries (uniform shape) so added[] and removed[] render
    # into the same report table even though they originate from the
    # snapshot and provenance-map shapes. After the pairing, a leftover
    # current entry marked off the public surface is no addition, unless its
    # name is ambiguous: a reviewer may pair it as a move, which a file as
    # the map's commit holds it cannot show. A marked entry is none either.
    ambiguous = {item["name"] for item in ambiguous_names}
    added: list[dict] = []
    not_public: list[dict] = []
    not_recorded: list[dict] = []
    for key in added_keys:
        if key in paired_curr:
            continue
        rec = {field: value for field, value in current[key].items() if field not in _COMPARED_ONLY}
        if key in unrecorded or (rec.get("listed_default") and rec["name"] not in ambiguous):
            not_recorded.append(rec)
        elif rec.get("public") is False and (rec["name"] not in ambiguous or unchanged_files(key[1])):
            not_public.append(rec)
        elif at_commit and current[key].get("exported_at_commit"):
            not_recorded.append(rec)
        else:
            added.append(rec)
    removed: list[dict] = []
    read_differently: list[dict] = []
    for key in removed_keys:
        if key not in paired_base:
            rec = {field: value for field, value in baseline[key].items() if field not in _COMPARED_ONLY}
            if unchanged_files(key[1]):
                read_differently.append({"read_as": "removed", **rec})
            else:
                removed.append(rec)
    read_exports = len(read_differently)

    changed: list[dict] = []
    moved: list[dict] = []
    label_changes: list[dict] = []
    signature_unverified: list[dict] = []
    signature_differs: list[dict] = []
    unchanged_count = 0
    changed_exports = 0

    for base_key, curr_key in sorted(pairs, key=lambda pair: _key_order(pair[1])):
        base_rec = baseline[base_key]
        curr_rec = current[curr_key]

        # File moves are tracked separately from field changes, and a moved
        # export's line is not compared: the move changes it.
        is_move = base_key[1] is not None and curr_key[1] is not None and base_key[1] != curr_key[1]
        no_drift = unchanged_files(base_key[1], curr_key[1])
        moves: list[dict] = []
        if is_move:
            moves.append({
                "name": curr_rec["name"],
                "previous_file": base_rec["file"],
                "current_file": curr_rec["file"],
                "previous_line": base_rec["line"],
                "line": curr_rec["line"],
                "confidence": curr_rec["confidence"],
            })

        # The map's own entry of the export, when it has one, then each second
        # name it holds it under, with what the source declares today.
        second = seconds.get(base_key, [])
        compared = [] if base_rec in second else [(base_rec, curr_rec)]
        shown = curr_rec
        if second or declared is not None:
            shown = _with_declared_parts(curr_rec, legacy, transform_counts)
        then, now_declared = (side.get(key) for side, key in zip(declared or ({}, {}), (base_key, curr_key)))
        if now_declared is not None and "params" in now_declared:  # the source's own text, whoever read the export
            shown = {**shown, **{part: now_declared[part] for part in ("params", "return_type")}}
        compared += [(record, shown) for record in second]
        # An audit grades a signature part only where its declarations prove the change: see _signature_rows.
        proven: dict[int, tuple[str, dict[str, tuple]]] = {}
        differs: list[dict] = []
        for held, _ in compared if declared is not None else []:
            if held.get("params") is None and not second:
                continue
            category, parts = _signature_rows(held, shown, then, now_declared, no_drift)
            if category is not None:
                proven[id(held)] = category, {part: (before, after) for part, before, after, _ in parts}
                continue
            listed = [(row["field"], row["baseline_value"]) for row in differs]
            differs += [{"name": curr_rec["name"], "field": part, "baseline_value": before, "current_value": after,
                         "file": curr_rec["file"], "line": curr_rec["line"], "why": why,
                         **({"apart": _apart(before, after, curr_rec["file"])} if isinstance(before, list) else {})}
                        for part, before, after, why in parts if (part, before) not in listed]
        rows: list[tuple] = []
        changes: list[dict] = []
        for field in DIFF_FIELDS:
            if is_move and field == "line":
                continue
            for held, now in compared:
                base_val, curr_val = held.get(field), now.get(field)
                category = None
                if declared is not None and field in ("params", "return_type", "async"):
                    category, parts = proven.get(id(held), (None, {}))
                    base_val, curr_val = parts.get(field, (None, None))
                # Compare only when data is present on both sides; a missing value
                # on either side is insufficient evidence to assert a change.
                if base_val is None or curr_val is None or base_val == curr_val:
                    continue
                # A by-eye kind and the runner's base kind of one declaration
                # are one type: compared pairwise, never rewritten.
                if field == "type" and (_export_type_collapses(held, now) or (base_key == curr_key and curr_key in same)):
                    transform_counts["export-type"] += 1
                    continue
                if (field, base_val) in rows:  # two entries of one export that differ from it alike
                    continue
                rows.append((field, base_val))
                changes.append({
                    "name": curr_rec["name"],
                    "field": field,
                    "baseline_value": base_val,
                    "current_value": curr_val,
                    "file": curr_rec["file"],
                    "line": curr_rec["line"],
                    **({"proven": category} if category else {}),
                    "confidence": curr_rec["confidence"],
                })

        if no_drift and (moves or changes or differs):
            read_exports += 1
            changes += [{**{field: value for field, value in row.items() if field not in ("why", "apart")},
                         "confidence": curr_rec["confidence"]} for row in differs]
            read_differently += [{"read_as": "moved", "type": base_rec["type"], **row} for row in moves]
            read_differently += [{"read_as": "changed", "type": base_rec["type"], **row} for row in changes]
        else:
            # an export graded for its type, or by the signature's text its entry holds, needs no note
            signature_differs += [] if any(row["field"] in ("type", "signature") for row in changes) else differs
            moved += moves
            changed += changes
            if rows:
                changed_exports += 1
            else:
                unchanged_count += 1

        # Provenance labels are informational: reported, never counted as drift.
        label_change = _label_change(base_rec, curr_rec)
        if label_change is not None:
            label_changes.append(label_change)

        # A signature part the two sides hold in different fields was never
        # compared: reported, so an empty diff does not read as verified. One
        # with a row above is, by name and with both readings.
        held, now = compared[0]
        read = declared is not None and None not in (held.get("params"), shown.get("params"))
        if then is not None and "unread" in then:  # the map alone is compared, if it says all that one declaration does
            read = read and "text" in (now_declared or {}) and ("async" in held or not _shows_async(curr_rec["file"]))
        unverified = None if read or differs else _unverified_signature(held, now)
        if unverified is not None:
            signature_unverified.append(unverified)

    return {
        "added": added,
        "removed": removed,
        "changed": changed,
        "moved": moved,
        "ambiguous_names": ambiguous_names,
        "label_changes": label_changes,
        "signature_unverified": signature_unverified,
        "not_public": not_public,
        "not_recorded": not_recorded,
        "read_differently": read_differently,
        "no_source_file": no_source_file,
        "folded_variants": folded_variants,
        "signature_differs": signature_differs,
        "unchanged_count": unchanged_count,
        "changed_exports": changed_exports,
        "read_exports": read_exports,
    }


def _summary(part: dict, lists: list[str]) -> dict:
    counts = {
        "added": len(part["added"]),
        "removed": len(part["removed"]),
        "changed": part["changed_exports"],
        "moved": len(part["moved"]),
        "unchanged": part["unchanged_count"],
        "label_changes": len(part["label_changes"]),
        "ambiguous_names": len(part["ambiguous_names"]),
        "signature_unverified": len(part["signature_unverified"]),
        "not_public": len(part["not_public"]),
        "not_recorded": len(part["not_recorded"]),
        "read_differently": part["read_exports"],
        "no_source_file": len(part["no_source_file"]),
        "folded_variants": len(part["folded_variants"]),
        "signature_differs": len({(row["name"], _file_key(row["file"])) for row in part["signature_differs"]}),
    }
    return {name: count for name, count in counts.items()
            if name in lists or name not in (*COMMIT_LISTS, DECLARED_LIST)}


def _group_of(entry: object, group_by: str) -> str | None:
    value = entry.get(group_by) if isinstance(entry, dict) else None
    return value.strip() if isinstance(value, str) and value.strip() else None


def _grouped(entries: list, group_by: str) -> bool:
    return any(_group_of(entry, group_by) is not None for entry in entries)


def _in_scope(entry: object, scope: set[str]) -> bool:
    return isinstance(entry, dict) and _file_key(_first(entry, "file", "source_file")) in scope


def diff_inventories(
    baseline_entries: list[dict],
    current_entries: list[dict],
    reexport_map: dict[str, str] | None = None,
    group_by: str | None = None,
    sources: tuple[str, str] = ("the baseline inventory", "the current inventory"),
    files: list[str] | None = None,
    signature_format: object = None,
    variants: dict[tuple, str] | None = None,
    same: set[tuple] | frozenset = frozenset(),
    unsourced: tuple[dict[str, bool], dict[str, list[str]], dict[str, dict]] | None = None,
    at_commit: set[str] | frozenset = frozenset(),
    declared: tuple[dict, dict] | None = None,
) -> dict:
    """Compute the structural diff between two export inventories.

    Returns a dict with keys: summary, added, removed, changed, moved,
    ambiguous_names, label_changes, signature_unverified, not_public,
    not_recorded and read_differently (with at_commit), no_source_file,
    folded_variants, unchanged_count, applied_transforms;
    with group_by, group_by and groups; and with files, file_scope (see the
    module docstring). files limits the diff to the exports of those files,
    and every other export is taken as unchanged. signature_format is the
    baseline map's (the CLI reads it from the baseline's header): below
    SIGNATURE_FORMAT, or None, both sides' signatures take the older shape
    (see the module docstring). variants is variants_from_data of the current
    inventory, same its same_from_data, unsourced its unsourced_from_data,
    at_commit its at_commit_from_data and declared its declared_from_data.

    Raises ValueError when group_by is set and one side has entries but
    none with a group_by value while the other side has some; the message
    names that side as sources does (the CLI passes the two file paths).
    """
    if group_by:
        sides = (
            (baseline_entries, current_entries, sources[0]),
            (current_entries, baseline_entries, sources[1]),
        )
        for entries, other, source in sides:
            if entries and not _grouped(entries, group_by) and _grouped(other, group_by):
                raise ValueError(f"--group-by {group_by}: {source} has no entry with {group_by}")

    reexport_map = reexport_map or {}
    transform_counts: collections.Counter = collections.Counter()
    scope = None if files is None else {key for key in map(_file_key, files) if key}
    legacy = legacy_signatures(signature_format)
    files_recorded = any(isinstance(entry, dict) and _file_key(_first(entry, "file", "source_file"))
                         for entry in baseline_entries)

    base_groups: dict[str | None, list] = collections.defaultdict(list)
    curr_groups: dict[str | None, list] = collections.defaultdict(list)
    for entry in baseline_entries:
        base_groups[_group_of(entry, group_by) if group_by else None].append(entry)
    for entry in current_entries:
        curr_groups[_group_of(entry, group_by) if group_by else None].append(entry)
    values = sorted(set(base_groups) | set(curr_groups), key=lambda v: (v is None, v or ""))

    listed = any(isinstance(entry, dict) and entry.get("listed_default") for entry in current_entries)
    lists = [name for name in LISTS if (at_commit or name not in COMMIT_LISTS or (listed and name == "not_recorded"))
             and (declared is not None or name != DECLARED_LIST)]
    total: dict = {name: [] for name in LISTS}
    total.update(unchanged_count=0, changed_exports=0, read_exports=0)
    groups: list[dict] = []
    left_out = {"baseline": 0, "current": 0}
    for value in values or [None]:
        base_part = base_groups.get(value, [])
        curr_part = curr_groups.get(value, [])
        unchanged_names: collections.Counter = collections.Counter()
        if scope is not None:
            # Exports outside the scope are normalized apart, so a transform
            # they need is not reported: they are in no list and no count.
            outside = {
                side: _normalize_entries(
                    [e for e in entries if not _in_scope(e, scope)], reexport_map, collections.Counter(), legacy
                )
                for side, entries in (("baseline", base_part), ("current", curr_part))
            }
            unchanged_names.update(name for name, _ in outside["baseline"])
            for side, records in outside.items():
                left_out[side] += len(records)
            base_part = [e for e in base_part if _in_scope(e, scope)]
            curr_part = [e for e in curr_part if _in_scope(e, scope)]
        part = _diff_records(
            _normalize_entries(base_part, reexport_map, transform_counts, legacy, stamped=not legacy),
            _normalize_entries(curr_part, reexport_map, transform_counts, legacy, stamped=True),
            unchanged_names,
            transform_counts,
            files_recorded,
            legacy,
            variants,
            same,
            unsourced,
            at_commit,
            declared,
        )
        if group_by:
            for name in LISTS:
                part[name] = [{group_by: value, **item} for item in part[name]]
            groups.append({group_by: value, "summary": _summary(part, lists)})
        for name in LISTS:
            total[name].extend(part[name])
        for count in ("unchanged_count", "changed_exports", "read_exports"):
            total[count] += part[count]

    applied_transforms = [
        {"transform": name, "count": transform_counts[name]}
        for name in sorted(transform_counts)
        if transform_counts[name] > 0
    ]

    result = {"summary": _summary(total, lists)}
    result.update((name, total[name]) for name in lists)
    result["unchanged_count"] = total["unchanged_count"]
    result["applied_transforms"] = applied_transforms
    if group_by:
        result["group_by"] = group_by
        result["groups"] = groups
    if scope is not None:
        result["file_scope"] = {
            "files": len(scope),
            "baseline_left_out": left_out["baseline"],
            "current_left_out": left_out["current"],
        }
    return result


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


# Exit codes: no difference, differences found, error.
EXIT_SAME = 0
EXIT_DIFFERENT = 1
EXIT_ERROR = 2


def _fail(message: str) -> int:
    print(json.dumps({"status": "error", "error": message}, indent=2))
    return EXIT_ERROR


def main(argv: list[str] | None = None) -> int:
    # --help prints the module docstring: the input, matching and output
    # contract a calling step cites.
    parser = argparse.ArgumentParser(
        prog="skf-structural-diff.py",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "baseline",
        metavar="baseline.json",
        help="path to the baseline export inventory (e.g. provenance-map.json)",
    )
    parser.add_argument(
        "current",
        metavar="current.json",
        help="path to the current export inventory (e.g. extraction-snapshot.json)",
    )
    parser.add_argument(
        "--reexport-map",
        metavar="FILE",
        help=(
            "path to a JSON re-export map ({internal: public}) or a "
            "skf-load-provenance normalize output. When omitted, the map is "
            "derived from the baseline provenance map itself."
        ),
    )
    parser.add_argument(
        "--group-by",
        choices=GROUP_FIELDS,
        help=(
            "diff each group of entries on its own (source_library: a stack's "
            "libraries) and tag every listed item with its group; an "
            "inventory whose entries all lack the field is an error when "
            "the other's have it"
        ),
    )
    parser.add_argument(
        "--files",
        metavar="FILE",
        help=(
            "diff only the exports of the files FILE names (a JSON array of "
            "paths, or a skf-classify-changed-files.py classify output) and "
            "take every other export as unchanged"
        ),
    )
    parser.add_argument(
        "--current-extra",
        metavar="FILE",
        help=(
            "an inventory merged into the current one by name and file: it fills "
            "the fields a current entry lacks, and adds the entries no current "
            "one has"
        ),
    )
    parser.add_argument(
        "-o",
        "--output",
        metavar="FILE",
        help="write the JSON diff to FILE and print only a summary line on stdout",
    )

    args = parser.parse_args(argv)

    baseline_path = Path(args.baseline)
    current_path = Path(args.current)

    baseline_data, err = load_json(baseline_path)
    if err:
        return _fail(err)
    current_data, err = load_json(current_path)
    if err:
        return _fail(err)

    baseline_entries, err = entries_from_data(baseline_data, str(baseline_path))
    if err:
        return _fail(err)
    current_entries, err = entries_from_data(current_data, str(current_path))
    if err:
        return _fail(err)
    if args.current_extra:
        extra_entries, err = load_inventory(Path(args.current_extra))
        if err:
            return _fail(err)
        current_entries = merge_extra(current_entries, extra_entries)

    if args.reexport_map:
        reexport_map, err = load_reexport_map(Path(args.reexport_map))
        if err:
            return _fail(err)
    else:
        reexport_map = extract_reexport_map(baseline_data)

    files = None
    if args.files:
        files_data, err = load_json(Path(args.files))
        if err:
            return _fail(err)
        files, err = files_from_data(files_data, args.files)
        if err:
            return _fail(err)

    try:
        result = diff_inventories(
            baseline_entries, current_entries, reexport_map, args.group_by,
            sources=(str(baseline_path), str(current_path)),
            files=files,
            signature_format=baseline_data.get("signature_format") if isinstance(baseline_data, dict) else None,
            variants=variants_from_data(current_data),
            same=same_from_data(current_data),
            unsourced=unsourced_from_data(current_data),
            at_commit=at_commit_from_data(current_data),
            declared=declared_from_data(current_data, reexport_map, legacy_signatures(
                baseline_data.get("signature_format") if isinstance(baseline_data, dict) else None)),
        )
    except ValueError as exc:
        return _fail(str(exc))
    output_text = json.dumps(result, indent=2)

    if args.output:
        out_path = Path(args.output)
        try:
            out_path.write_text(output_text + "\n", encoding="utf-8")
        except OSError as exc:
            return _fail(f"Cannot write output: {exc}")
        print(json.dumps({"status": "ok", "output": str(out_path), "summary": result["summary"]}))
    else:
        print(output_text)

    summary = result["summary"]
    has_diff = summary["added"] or summary["removed"] or summary["changed"] or summary["moved"]
    return EXIT_DIFFERENT if has_diff else EXIT_SAME


if __name__ == "__main__":
    sys.exit(main())
