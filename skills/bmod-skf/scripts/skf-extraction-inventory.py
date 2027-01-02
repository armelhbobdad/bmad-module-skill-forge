# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml"]
# ///
"""SKF Extraction Inventory: write, extend and read create-skill's extraction inventory on disk.

skf-create-skill step 3 keeps its extraction inventory as JSON beside the
staging folder (`_bmad-output/.skf-stage/{skill-name}.inventory.json`), so
the exports, their citations and the extraction rules survive a context
compaction between extraction and compile. `init` seeds it from the recipe
runner's JSON and the script/asset detector's JSON, so the model never
types a record those tools already wrote; the model then sends only what it
produced itself (`patch`, `add`, `set`). Step 3c adds the T3 items it
extracts from fetched documentation, step 4 the T2 annotations it finds in
QMD, compile writes the provenance map (`provenance`) and metadata.json
(`metadata`) from it, and step 7 writes `extraction-rules.yaml` from it
(`rules`). Every write goes through a temporary file and one rename.

Subcommands:

  init     --inventory <file> --skill <name>
           --mode source|docs-only|component-library
           --tier Quick|Forge|Forge+|Deep
           [--extraction <runner JSON>] [--detected <detector JSON>]
           Write a new inventory, replacing any file at --inventory. From
           --extraction (skf-extract-public-api.py --mode full): every
           export as the runner recorded it (confidence T1, extraction_method
           ast-grep), with `internal: true` on each one its
           entry_point_diff.internal lists; files_scanned (its
           files_in_scope); aggregates, counts and arms; extraction_rules
           (recipe_set, the recipes ids, scope, ast_grep_version); and the
           runner warnings as lines (the head cap, each errors[] item, each
           file_issues[] file, each files_without_recipes extension, each
           warnings[] entry). From --detected (skf-detect-scripts-assets.py
           detect): scripts_inventory and assets_inventory. When the file
           at --inventory is an inventory of the same --skill, its `run` is
           kept (step 3 records it before it starts the inventory again);
           nothing else carries over.
           Public surface. When the runner's scope.type is public-api (in
           any case) and its entry-point diff can be read, each export of a
           language family whose entry_points.by_language status is
           `barrel` is marked `public: true` when its name and file are a
           pair of the diff's `public` or `other_definitions` (each other
           in-scope definition of a public name, #830; its name, or the
           name `local` gives it in that file) or `extraction_gaps`, or
           when a `public` item of its family has no file and its name or
           `local` is the export's (an untraced `X as Y` keeps both);
           `public: false` otherwise. A
           `public` item with `via` namespace and a `members` list (what
           the submodule passes on, which users reach as `pkg.sub.name`)
           gives its members' pairs (each member's name, or its `local`
           one, and its file; a member with no file its name) in place of
           its own; one whose `members` is null (a module the runner could
           not read), or that has no `members` key (an older runner's),
           gives its own pair, as any item does. It is the rule
           skf-build-change-manifest.py's `records` marks an update's
           exports by (that script loads it from here). The rule's inputs
           are kept as `public_surface`, so `add` marks an export read by
           eye the same way. Any other scope type, and a family with no
           barrel, mark nothing. A public-api run with no entry-point diff,
           an incomplete one or one with errors marks nothing either
           (`public_surface` null), with one warning that says why: every
           export is then documented. So does one whose
           entry_points.unresolved holds an item that hides which names a
           module passes on, since an export reachable through it cannot
           be told from an internal one: a package entry point no file
           answers, a star import, `export *` or glob whose module no file
           here holds, a namespace whose module the trace could not read
           (the item's `via` namespace, or its `public` item's `members`
           null), or a Rust `pub mod` no file
           of its own holds (a `crate::` path). An unresolved item that
           names one name (a re-export from a compiled module, another
           package, or a module the trace does not follow from that entry
           point) blocks nothing: the name stays public (by the no-file
           rule above when the diff gives it no file), every other export
           is marked as above, and one warning names each such item, as
           `name (entry, from module)` (the first ten, then how many more).
           One warning names the exports marked `public: false`, each as
           `name (file)` (the first ten, then how many more).

  add      --inventory <file> --field exports|t2_annotations|t3_items|warnings
           Read a JSON list on stdin (objects; strings for warnings) and
           append it to that list. An entry already in the list (equal
           JSON; for exports, the same export_name and source_file) is not
           added twice and counts in `duplicates`. An exports entry needs an
           export_name; a missing confidence, extraction_method,
           ast_node_type or ast_recipe defaults to T1-low, source-read,
           null and null (an export read by eye). Its source_file is
           relative to the source root, written and compared with `/`
           separators and no leading `./`, as the runner writes its files
           (`./pkg/api.py` and `pkg\\api.py` are `pkg/api.py`); an absolute
           one (a leading `/` or a drive letter) is refused, and the call
           adds nothing. An exports entry is
           marked `public` by the inventory's `public_surface`, as `init`
           marks the runner's (a `public` key the payload sends is not
           kept), and the warning naming the exports marked `public: false`
           is written again, in its place. A t3_items entry whose
           export_name names an export the inventory already holds is
           dropped, not added: T3 content never overrides a T1, T1-low or
           T2 entry for the same export.

  patch    --inventory <file>
           Read a JSON list of objects on stdin, each an export_name, an
           optional source_file, and any of signature, params and
           return_type, and set those fields on the export it names (by
           export_name and source_file; by export_name alone when no
           source_file is given). A name that matches no export is listed
           in `unmatched`, one that matches several in `ambiguous`; neither
           changes anything. params lists each parameter as the runner
           records one, {name, type, default, optional}, or as a typed
           string ('userId: string'). The source_file is compared as `add`
           compares it: `./pkg/api.py` matches the export at `pkg/api.py`.

  set      --inventory <file>
           Read a JSON object on stdin and set each of its keys: top_exports,
           co_imports, promoted_docs, component_catalog (lists),
           authoritative_files_scan (an object or null), files_scanned (an
           integer), counts and arms (objects, merged into what is there),
           component_stats (a component library's aggregate counts, an
           object replaced whole), run and intent_mapping. run, the run's
           source as step 3 resolved it, is an object merged into the run
           there: run_dir, source_ref, source_commit, source_tree,
           resolved_source_path and version (each a string or null) and
           tag_resolution (an object or null); any other key, or a value of
           another type, is refused. intent_mapping maps `scripts` and `assets`
           to {"intent": "<free text>", "kept": [source_file, ...]}: the
           inventory keeps only the kept entries of that list and records
           the others in the mapping's `left_out`. A top_exports name every
           export of which is marked `public: false` is not kept and is
           listed in `dropped`.

  provenance --inventory <file> --target <provenance-map.json> [--add-entries]
           [--project-root <dir>]
           Write the provenance map to --target, so compile never types an
           entry the inventory holds. stdin holds the map's header, a JSON
           object: source_repo (required, null allowed; a local path is
           written in the form skf-source-root.py gives a recorded one,
           as `metadata` below writes it), source_commit
           (required, null allowed; the inventory's run gives it when stdin
           leaves it out), source_ref (the run's when stdin leaves it out,
           else null), provenance_version (default
           "2.0"), skill_name (default the inventory's), skill_type
           (default "single") and generated_at (default now, ISO-8601
           UTC); any other key is refused. The header also carries
           signature_format 2, after provenance_version: the shape of the
           signatures the entries hold (Python's `/` and bare `*` markers
           kept, no one-line body in a return type), which
           skf-structural-diff.py reads to tell a map written before it
           from one written after. entries[] holds the entry of
           every export of the inventory, in its order, but one marked
           `public: false` (off a public-api skill's public surface, which
           neither entries[] nor `unsigned` lists): export_name,
           export_type, params, return_type, source_file, source_line,
           confidence, extraction_method, ast_node_type and
           signature_source, labeled by the tool that found it. An export
           an ast-grep rule matched is T1 (extraction_method ast-grep, the
           ast_node_type its recipe declares, signature_source T1); any
           other was read by eye and is T1-low (extraction_method
           source-read, ast_node_type null, signature_source T1-low).
           params holds the map's typed strings, one per parameter the runner
           (or a patch) recorded: `name: type`, `name?: type` for a JS/TS
           parameter that is optional and has no default, ` = default` after a
           default, the type alone for a parameter with no name, and a Python
           def's parameter-kind markers as the def writes them, `/` after the
           positional-only parameters and a bare `*` before the keyword-only
           ones (the runner records each as a parameter of that name); a
           string a patch or an add sent is kept as it is. params and
           return_type are null on an export whose params is null: any export
           but a function, or a function nobody read the signature of, which
           `unsigned` lists (patch them and run provenance again). An export
           the runner (or an add) recorded with `async` true, an async
           function, gets `async: true` after return_type; any other entry has
           no `async` key. An `internal: true` export's entry keeps that mark,
           so skf-verify-provenance-completeness.py counts it as no orphan. The
           inventory is not changed.
           With --add-entries, stdin holds instead a JSON object with an
           `entries` list, a `file_entries` list or both, appended to the
           map at --target: the entries the inventory does not hold (T2 and
           T3) and the file entries. An entry whose export_name and
           source_file the map already holds, or a file entry whose
           file_name it holds, is not added and counts in `duplicates`, so
           an inventory export's entry is never replaced. An entry whose
           export_name and source_file are an inventory export's marked
           `public: false` is not added either and is listed in
           `not_public`, so the map never holds an export off the surface.

  metadata --inventory <file> --brief <skill-brief.yaml> --stats <file>
           --skf-root <dir> --target <metadata.json> [--project-root <dir>]
           Write the skill's metadata.json to --target, so compile types
           only the fields it decides. stdin holds them, a JSON object:
           version and language (non-empty strings), source_root,
           source_commit, source_ref and qmd_version (strings or null),
           each required, and ast_grep_version (a string or null, default
           null) and stats_extra (an object, default {}); any other key is
           refused. When stdin leaves out version, source_root,
           source_commit or source_ref, the inventory's run gives it (its
           version, resolved_source_path, source_commit or source_ref; a
           run whose version is null gives none), and a key stdin gives
           wins; one neither gives is refused. source_root is written in
           the form skf-source-root.py gives a recorded one: relative to
           --project-root inside it, else `~/...` under the home folder,
           else as given. The rest comes from the files:
           name, scope_type (the brief's scope.type, verbatim), source_repo
           (a local path in the recorded form too, `./...` inside
           --project-root) and source_authority (default "community")
           from --brief;
           description from the frontmatter of the SKILL.md beside
           --target (compile's staged one); confidence_tier (the
           inventory's tier); exports[], the names of the inventory's
           exports but one marked `internal: true` or `public: false`,
           each once, in its order (a docs-only inventory's t3_items
           names; none for a reference-app brief); ast_node_count and
           tool_versions.ast_grep, only when ast-grep ran: when the
           runner ran it (extraction_rules.ast_grep_version is set), the
           runner's aggregates.exports and that version; otherwise, when
           exports carry extraction_method ast-grep (the recipes run
           without the runner), their number and stdin's
           ast_grep_version, else "unknown" with a warning (stdin's
           ast_grep_version is read in that case only);
           tool_versions.ast_grep is null when ast-grep did not run, and
           ast_node_count left out; scripts[] and assets[], {file:
           scripts/<name> or assets/<name>, purpose, source_file,
           confidence} per scripts_inventory or assets_inventory entry,
           left out when it is empty; and stats and
           confidence_distribution verbatim from --stats (the JSON
           skf-render-metadata-stats.py wrote), with stats_extra's keys
           added: a component-library brief's own stats, or a
           reference-app brief's notes alone (another scope type takes
           none, and a key the stats helper wrote is refused). It stamps
           generation_date (UTC, to the second), reads tool_versions.skf
           from --skf-root (the installed module) as
           skf-render-quick-metadata.py does (SKF's record
           bmod-skf/bmod.toml in the project's or the home folder's agent
           skills folders, else package.json's version, else the VERSION
           file's first line, else "unknown", with a warning),
           and writes skill_type "single", spec_version "1.3",
           generated_by "create-skill", dependencies [] and compatibility
           "". The inventory is not changed.

  rules    --inventory <file> --language <language> --target <file>
           Write extraction-rules.yaml (the skill, its language, tier and
           extraction mode, the inventory's extraction_rules, and
           supplementary_patterns) to --target. supplementary_patterns
           lists, as {ast_recipe, ast_node_type}, each distinct pair of an
           `ast-grep` export whose ast_recipe is a find_code pattern (an
           `add`ed export records it), in inventory order: an id of the
           shared recipe set (shared/data/ast-grep-recipes.yaml, the
           runner's or one run by hand) is no pattern, and neither is a
           value that starts with a hyphenated name, as a rule label does
           (`rust-pub-items (inline rule: ...)`), or one the ast-grep on
           PATH refuses as a pattern of --language (exit 8, such as a
           prose sentence). Without an ast-grep on PATH,
           or for a language it does not know, a value is listed
           unchecked. [] when there is none. The inventory is not changed.

  summary  --inventory <file>
           Print the inventory's counts without changing it, in
           `not_public` each export marked `public: false` ({name, file}),
           which the evidence report lists, and in `run` the inventory's
           run (null when it records none).

Inventory shape (the keys this helper reads or writes):

  {
    "skill_name": "...", "extraction_mode": "...", "tier": "...",
    "files_scanned": N | null,
    "exports":        [{"export_name": "...", "source_file": "...", ...}, ...],
    "top_exports":    ["name", ...],
    "aggregates": {...}, "counts": {...}, "arms": {...},
    "scripts_inventory": [...], "assets_inventory": [...],
    "intent_mapping": {"scripts": {"intent", "kept", "left_out"}, ...},
    "co_imports": [...], "promoted_docs": [...],
    "authoritative_files_scan": {...} | null,
    "extraction_rules": {"recipe_set", "recipes", "scope", "ast_grep_version"},
    "public_surface": {"by_language": {...}, "public": [...],
                       "other_definitions": [...],
                       "extraction_gaps": [...]} | null,
    "t2_annotations": [...], "t3_items": [...], "warnings": ["..."],
    "component_stats": {...},
    "run": {"run_dir", "source_ref", "source_commit", "tag_resolution",
            "source_tree", "resolved_source_path", "version"}
  }

component_stats and run are there once a `set` gives them.

An export may carry `internal: true` (the runner's entry_point_diff.internal
lists it) and `public: true` or `public: false` (see init's Public surface).

Output (stdout, exit 0), for every subcommand but rules, provenance and
metadata:

  {
    "status": "ok",
    "inventory": "<path, / separators>",
    "extraction_mode": "...",
    "counts": {"files_scanned": N | null, "exports": N, "not_public": N,
               "t1": N, "t1_low": N, "by_type": {"<export_type>": N, ...},
               "top_exports": N, "co_imports": N, "scripts": N,
               "assets": N, "t2_annotations": N, "t2_past": N,
               "t2_future": N, "functions_enriched": N, "t3_items": N,
               "items": N},
    "added": N, "duplicates": N, "dropped": ["name"],   # add
    "patched": N, "unmatched": [...], "ambiguous": [...],  # patch
    "set": ["key", ...], "dropped": ["name"],           # set
    "not_public": [{"name", "file"}, ...],              # summary
    "run": {...} | null                                 # summary
  }

not_public counts the exports marked `public: false`, which the provenance
map leaves out: when it equals `exports`, the map holds no export. `items`
is exports plus t3_items, less not_public: what compile can document. t1
and t1_low count the exports by their `confidence`, by_type by their
`export_type`.
t2_past and t2_future count the T2 annotations by their `temporal`, and
functions_enriched the distinct export_name values among them; an
annotation of a name every export of which is marked `public: false`
counts in none of t2_annotations, t2_past, t2_future and
functions_enriched. rules
prints {"status": "ok", "target": "<path>", "bytes": N}, provenance
{"status": "ok", "target": "<path>", "entries": N, "unsigned": ["name
(file)", ...]}, and provenance --add-entries {"status": "ok", "target":
"<path>", "entries": N, "file_entries": N, "added": N, "duplicates": N,
"not_public": [{"name", "file"}, ...]}, the counts of the map after the
merge, and metadata {"status": "ok", "target": "<path>", "exports": N,
"commit_short": "<source_commit's first 8 characters, or unknown>",
"tool_versions": {...}, "warnings": [...]}.

Exit codes:
  0  success
  1  input error, nothing changed: an inventory that is missing, not JSON
     or has no exports list, an --extraction, --detected, --brief or
     --stats file that cannot be read, a provenance map at --target that
     --add-entries cannot read, a staged SKILL.md with no frontmatter
     description, a stdin payload of the wrong shape, an exports entry
     whose source_file is absolute, an unknown key or a kept file the
     inventory does not list, or a write that failed
  2  usage error (argparse)
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

# Shipped scripts are consumer files, not a place for interpreter caches.
sys.dont_write_bytecode = True

FIELDS = ("exports", "t2_annotations", "t3_items", "warnings")
MODES = ("source", "docs-only", "component-library")
TIERS = ("Quick", "Forge", "Forge+", "Deep")
LISTS = ("top_exports", "co_imports", "promoted_docs", "component_catalog", "scripts_inventory",
         "assets_inventory", "t2_annotations", "t3_items", "warnings")
PATCHABLE = ("signature", "params", "return_type")
# set: the key, the JSON types it takes, and whether an object merges into the one there.
SETTABLE = {
    "top_exports": ((list,), False),
    "co_imports": ((list,), False),
    "promoted_docs": ((list,), False),
    "component_catalog": ((list,), False),
    "authoritative_files_scan": ((dict, type(None)), False),
    "files_scanned": ((int,), False),
    "counts": ((dict,), True),
    "arms": ((dict,), True),
    "intent_mapping": ((dict,), False),
    "run": ((dict,), True),
    "component_stats": ((dict,), False),
}
# set's run: the keys it takes, each with the JSON types it takes (step 3 §2a's record of the run's source).
RUN_FIELDS = {
    "run_dir": (str, type(None)),
    "source_ref": (str, type(None)),
    "source_commit": (str, type(None)),
    "tag_resolution": (dict, type(None)),
    "source_tree": (str, type(None)),
    "resolved_source_path": (str, type(None)),
    "version": (str, type(None)),
}
# intent_mapping kinds and the inventory list each one filters.
INTENT_LISTS = {"scripts": "scripts_inventory", "assets": "assets_inventory"}
BY_EYE_DEFAULTS = {"confidence": "T1-low", "extraction_method": "source-read", "ast_node_type": None,
                   "ast_recipe": None}
YAML_KEY_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_-]*")


class InventoryError(Exception):
    """Exit 1."""


def load(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise InventoryError(f"cannot read the inventory {path.as_posix()}: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("exports"), list):
        raise InventoryError(f"the inventory {path.as_posix()} is not an object with an exports list")
    for key in LISTS:
        if key in data and not isinstance(data[key], list):
            raise InventoryError(f"the inventory's {key} is not a list")
    return data


def _read_json(path: Path, label: str):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise InventoryError(f"cannot read the {label} {path.as_posix()}: {exc}") from exc


def _off_surface_names(data: dict) -> set[str]:
    """The export names every inventory export of which is marked `public: false`."""
    marks: dict[str, bool] = {}
    for export in data.get("exports") or []:
        if isinstance(export, dict) and isinstance(export.get("export_name"), str):
            name = export["export_name"]
            marks[name] = marks.get(name, True) and export.get("public") is False
    return {name for name, off in marks.items() if off}


def _not_public(data: dict) -> list[dict]:
    """{name, file} of each export marked `public: false`, in the inventory's order."""
    return [{"name": e.get("export_name"), "file": e.get("source_file")} for e in data.get("exports") or []
            if isinstance(e, dict) and e.get("public") is False]


def counts(data: dict) -> dict:
    exports = [e for e in data["exports"] if isinstance(e, dict)]
    off = _off_surface_names(data)
    raw_notes = [n for n in data.get("t2_annotations") or [] if isinstance(n, dict)]
    notes = [n for n in raw_notes if not (isinstance(n.get("export_name"), str) and n["export_name"] in off)]

    def _length(key: str) -> int:
        value = data.get(key)
        return len(value) if isinstance(value, list) else 0

    by_type: dict[str, int] = {}
    for export in exports:
        kind = export.get("export_type")
        if isinstance(kind, str) and kind:
            by_type[kind] = by_type.get(kind, 0) + 1
    files = data.get("files_scanned")
    not_public = sum(1 for e in exports if e.get("public") is False)
    return {
        "files_scanned": files if isinstance(files, int) else None,
        "exports": len(data["exports"]),
        "not_public": not_public,
        "t1": sum(1 for e in exports if e.get("confidence") == "T1"),
        "t1_low": sum(1 for e in exports if e.get("confidence") == "T1-low"),
        "by_type": dict(sorted(by_type.items())),
        "top_exports": _length("top_exports"),
        "co_imports": _length("co_imports"),
        "scripts": _length("scripts_inventory"),
        "assets": _length("assets_inventory"),
        "t2_annotations": _length("t2_annotations") - (len(raw_notes) - len(notes)),
        "t2_past": sum(1 for n in notes if n.get("temporal") == "T2-past"),
        "t2_future": sum(1 for n in notes if n.get("temporal") == "T2-future"),
        "functions_enriched": len({n["export_name"] for n in notes if isinstance(n.get("export_name"), str)}),
        "t3_items": _length("t3_items"),
        "items": len(data["exports"]) - not_public + _length("t3_items"),
    }


def runner_warnings(extraction: dict) -> list[str]:
    """The recipe runner's anomalies, one line each, for Gate 2 and the evidence report."""
    lines: list[str] = []
    recipes = [r for r in extraction.get("recipes") or [] if isinstance(r, dict)]
    if extraction.get("truncated"):
        capped = ", ".join(f"`{r.get('id')}`" for r in recipes if r.get("truncated")) or "a recipe"
        lines.append(f"Extraction hit the head cap: {capped} matched more than {extraction.get('head_cap')} "
                     "exports, so some exports were read by eye or left out. Narrow `scope.include` in the "
                     "brief until no recipe reaches the cap.")
    for error in extraction.get("errors") or []:
        if isinstance(error, dict):
            lines.append(f"ast-grep did not finish on {error.get('files')} files from `{error.get('first_file')}` "
                         f"({error.get('detail')}): their exports are read by eye")
    for issue in extraction.get("file_issues") or []:
        if isinstance(issue, dict):
            lines.append(f"`{issue.get('file')}` ({issue.get('issue')}): its exports are read by eye")
    without = extraction.get("files_without_recipes")
    if isinstance(without, dict):
        for ext, number in sorted(without.items()):
            lines.append(f"{number} `{ext}` files in scope are in a language no recipe reads")
    lines.extend(w for w in extraction.get("warnings") or [] if isinstance(w, str) and w)
    return lines


# --------------------------------------------------------------------------
# The public surface of a public-api skill (see init's "Public surface"):
# one rule, which skf-build-change-manifest.py loads from here for update-skill
# --------------------------------------------------------------------------


def _norm_path(path: object) -> str | None:
    """A file path compared as structural-diff compares it: `/` separators, no leading `./`."""
    if not isinstance(path, str) or not path.strip():
        return None
    text = path.strip().replace("\\", "/")
    while text.startswith("./"):
        text = text[2:]
    return text


def _relative_source(entry: dict) -> bool:
    """Write an exports entry's source_file in _norm_path's form, the runner's; False for an absolute one."""
    path = _norm_path(entry.get("source_file"))
    if path is None:
        return True
    if path.startswith("/") or re.match(r"[A-Za-z]:/", path):
        return False
    entry["source_file"] = path
    return True


PUBLIC_API = "public-api"
NOT_PUBLIC_NAMED = 10  # the names the not-public warning spells out, as update-skill's apply does
NOT_PUBLIC_LEAD = "Off the public surface: "
UNTRACED_LEAD = "Not traced to a file here: "
# A record's language family, the one whose entry points declare its names: skf-extract-public-api.py's FAMILY_OF,
# by the record's `language`, else by its file's extension (that script's EXTENSION_LANGUAGES).
_FAMILY_OF_LANGUAGE = {"python": "python", "typescript": "javascript", "tsx": "javascript",
                       "javascript": "javascript", "vue": "javascript", "rust": "rust", "go": "go"}
_FAMILY_OF_EXTENSION = {".py": "python", ".pyi": "python", ".rs": "rust", ".go": "go",
                        **dict.fromkeys((".ts", ".mts", ".cts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".vue"),
                                        "javascript")}


class _PublicSurface:
    """The public surface of a public-api skill's extraction (see init's "Public surface" in the module
    docstring)."""

    def __init__(self, diff: dict, statuses: dict):
        self.untraced: list[dict] = []  # the unresolved items naming one name each (public_surface)
        self.barrels = {family for family, status in statuses.items() if status == "barrel"}
        self.pairs: set[tuple[str, str]] = set()
        self.unfiled: set[tuple[object, str]] = set()  # (family, name or local) of a public name no file defines
        for key in ("public", "other_definitions", "extraction_gaps"):
            for item in diff.get(key) or []:
                if not isinstance(item, dict) or not isinstance(item.get("name"), str) or not item["name"]:
                    continue
                family = item.get("language")
                members = item.get("members") if key == "public" and item.get("via") == "namespace" else None
                if isinstance(members, list):
                    # a namespace whose module the runner read: its members, in place of the module itself
                    for member in members:
                        if isinstance(member, dict) and isinstance(member.get("name"), str) and member["name"]:
                            self._add(family, member["name"], member.get("local"), member.get("file"), True)
                    continue
                self._add(family, item["name"], item.get("local") if key != "extraction_gaps" else None,
                          item.get("file"), key == "public")

    def _add(self, family: object, name: str, local: object, path: object, listed_public: bool) -> None:
        """The pairs one public name (or gap) gives: (name, file) and (local, file), or, with no file, its
        (family, name) and (family, local) when `public` lists it: an untraced `from .m import X as Y` keeps the
        definition of X public as well as any export named Y."""
        file = _norm_path(path)
        if not file:
            if listed_public:
                self.unfiled.update((family, n) for n in (name, local) if isinstance(n, str) and n)
            return
        self.pairs.update((n, file) for n in (name, local) if isinstance(n, str) and n)

    def public(self, name: str, path: str, language: object = None) -> bool | None:
        """Whether the export is on the public surface; None (no mark) when its family's entry points are no
        barrel."""
        family = _FAMILY_OF_LANGUAGE.get(language) if isinstance(language, str) else None
        if family is None:
            family = _FAMILY_OF_EXTENSION.get(os.path.splitext(path)[1].lower())
        if family not in self.barrels:
            return None
        return (name, path) in self.pairs or (family, name) in self.unfiled


def _hides_names(item: object, unread: set[tuple[object, object]]) -> bool:
    """Whether an entry_points.unresolved item hides which names a module passes on: a package entry point no file
    answers (no `entry`), a star import, `export *` or glob (name `*`), a Rust `pub mod` no file of its own holds
    (a `crate::` path), or a namespace whose module the trace could not read (the item's `via` namespace, or, from
    a runner that does not mark it, a `public` row of the diff, at that entry and name, with null `members`; the
    mark matters when another entry point holds the name, so no row is the namespace's). Anything else names one
    name, which a module no file here holds passes on: a compiled module, another package, or a module the trace
    does not follow from that entry point."""
    if not isinstance(item, dict) or not isinstance(item.get("entry"), str):
        return True
    name, source = item.get("name"), item.get("from")
    if not isinstance(name, str) or not name or name == "*" or item.get("via") == "namespace":
        return True
    if isinstance(source, str) and source.startswith("crate::"):
        return True
    return (item["entry"], name) in unread


def unresolved_items(extraction: object) -> tuple[list[dict], list[dict]]:
    """(the entry_points.unresolved items that hide which names a module passes on, the items that each name one
    name) of the recipe runner's output: see init's "Public surface" in the module docstring."""
    if not isinstance(extraction, dict):
        return [], []
    points, diff = extraction.get("entry_points"), extraction.get("entry_point_diff")
    items = points.get("unresolved") if isinstance(points, dict) else None
    if not isinstance(items, list):
        return [], []
    rows = diff.get("public") if isinstance(diff, dict) else None
    unread = {(row.get("entry"), row.get("name")) for row in rows or []
              if isinstance(row, dict) and row.get("via") == "namespace" and row.get("members") is None}
    hidden, named = [], []
    for item in items:
        (hidden if _hides_names(item, unread) else named).append(item)
    return hidden, named


def _unresolved_label(item: object) -> str:
    """One unresolved item as a warning names it."""
    if not isinstance(item, dict):
        return json.dumps(item)
    if not isinstance(item.get("entry"), str):
        return f"{item.get('package')} subpath {item.get('subpath')}"
    return f"{item.get('name')} ({item.get('entry')}, from {item.get('from')})"


def public_surface(extraction: object) -> tuple[_PublicSurface | None, str | None]:
    """(the public surface, None) of the recipe runner's output when its scope type is public-api; (None, why the
    surface cannot be read from it) for a public-api run with no entry-point diff, an incomplete one, one with
    errors or one whose entry_points.unresolved holds an item that hides which names a module passes on
    (unresolved_items); (None, None) for any other scope type. With no surface every export is kept, as before.
    An unresolved item that names one name blocks nothing: the surface's `untraced` lists it, for the warning
    untraced_warning gives."""
    if not isinstance(extraction, dict):
        return None, None
    scope, diff, points = extraction.get("scope"), extraction.get("entry_point_diff"), extraction.get("entry_points")
    kind = scope.get("type") if isinstance(scope, dict) else None
    if not (isinstance(kind, str) and kind.strip().lower() == PUBLIC_API):
        return None, None
    statuses = points.get("by_language") if isinstance(points, dict) else None
    if not isinstance(diff, dict) or not isinstance(statuses, dict):
        return None, "the recipe runner gave no entry-point diff (Quick tier, or a run that could not read the tree)"
    if extraction.get("status") == "incomplete" or extraction.get("errors"):
        return None, "the recipe runner's run is incomplete"
    hidden, named = unresolved_items(extraction)
    if hidden:
        listed = ", ".join(_unresolved_label(item) for item in hidden[:NOT_PUBLIC_NAMED])
        more = f" and {len(hidden) - NOT_PUBLIC_NAMED} more" if len(hidden) > NOT_PUBLIC_NAMED else ""
        return None, ("an entry point passes on names from a module the runner could not trace, so which names it "
                      f"gives is unknown (entry_points.unresolved: {listed}{more})")
    surface = _PublicSurface(diff, statuses)
    surface.untraced = named
    return surface, None


def untraced_warning(surface: _PublicSurface | None) -> str | None:
    """The one warning naming the public names the runner could not trace to a file here (the unresolved items
    that each name one name), or None when there is none."""
    named = getattr(surface, "untraced", None) or []
    if not named:
        return None
    listed = ", ".join(_unresolved_label(item) for item in named[:NOT_PUBLIC_NAMED])
    more = f" and {len(named) - NOT_PUBLIC_NAMED} more" if len(named) > NOT_PUBLIC_NAMED else ""
    return (f"{UNTRACED_LEAD}{len(named)} public name(s) an entry point re-exports from a module no file here "
            f"holds (a compiled module, another package, or a module the runner does not follow from that entry "
            f"point): {listed}{more}. Each stays public (an export of its name is marked public where the runner "
            "gives it no file), and every other export is marked by the public surface as usual")


# The fields of an entry_point_diff item the rule reads, which the inventory's public_surface keeps for `add`, and
# those of each member of a namespace item.
SURFACE_FIELDS = {"public": ("name", "language", "file", "local", "via", "members"),
                  "other_definitions": ("name", "language", "file", "local"),
                  "extraction_gaps": ("name", "language", "file")}
MEMBER_FIELDS = ("name", "local", "file")


def _surface_state(extraction: dict) -> dict:
    """The parts of the runner's JSON the rule reads (public_surface found a surface in it)."""
    diff = extraction["entry_point_diff"]
    state: dict = {"by_language": dict(extraction["entry_points"]["by_language"])}
    for key, fields in SURFACE_FIELDS.items():
        state[key] = [{field: item[field] for field in fields if field in item}
                      for item in diff.get(key) or [] if isinstance(item, dict)]
    for item in state["public"]:
        if isinstance(item.get("members"), list):
            item["members"] = [{field: m[field] for field in MEMBER_FIELDS if field in m}
                               for m in item["members"] if isinstance(m, dict)]
    return state


def _stored_surface(data: dict) -> _PublicSurface | None:
    """The public surface the inventory's public_surface keeps, or None when init kept none."""
    state = data.get("public_surface")
    if not isinstance(state, dict) or not isinstance(state.get("by_language"), dict):
        return None
    return _PublicSurface(state, state["by_language"])


def _mark(surface: _PublicSurface | None, export: dict) -> None:
    """Set the export's `public` mark by the rule; no other `public` value is kept."""
    export.pop("public", None)
    name, path = export.get("export_name"), _norm_path(export.get("source_file"))
    if surface is None or not isinstance(name, str) or not name or path is None:
        return
    mark = surface.public(name, path, export.get("language"))
    if mark is not None:
        export["public"] = mark


def _not_public_warning(names: list[str]) -> str:
    """The one warning naming the exports marked `public: false` (`name (file)`), for Gate 2 and the evidence
    report."""
    shown = ", ".join(names[:NOT_PUBLIC_NAMED])
    more = f" and {len(names) - NOT_PUBLIC_NAMED} more" if len(names) > NOT_PUBLIC_NAMED else ""
    return (f"{NOT_PUBLIC_LEAD}{len(names)} export(s) of this public-api skill are left out of the provenance map, "
            f"SKILL.md, references/, the context snippet and metadata.json's exports[] (each is marked "
            f"`public: false` in the inventory, and `summary` lists them all): {shown}{more}")


def _write_not_public_warning(data: dict) -> None:
    """Write the not-public warning in place of the one an earlier call wrote (else at the end), or drop it when
    no export is marked `public: false`."""
    names = [f"{item['name']} ({item['file']})" for item in _not_public(data)]
    warnings = data.setdefault("warnings", [])
    at = next((i for i, w in enumerate(warnings) if isinstance(w, str) and w.startswith(NOT_PUBLIC_LEAD)), None)
    if at is not None:
        del warnings[at]
    if names:
        warnings.insert(len(warnings) if at is None else at, _not_public_warning(names))


def init(skill: str, mode: str, tier: str, extraction: dict | None = None, detected: dict | None = None) -> dict:
    """A new inventory, seeded from the runner's JSON and the detector's JSON."""
    data: dict = {
        "skill_name": skill, "extraction_mode": mode, "tier": tier, "files_scanned": None,
        "exports": [], "top_exports": [], "aggregates": {}, "counts": {}, "arms": {},
        "scripts_inventory": [], "assets_inventory": [], "intent_mapping": {}, "co_imports": [],
        "promoted_docs": [], "authoritative_files_scan": None, "extraction_rules": {}, "public_surface": None,
        "t2_annotations": [], "t3_items": [], "warnings": [],
    }
    if extraction is not None:
        if not isinstance(extraction, dict):
            raise InventoryError("the --extraction file is not a JSON object")
        diff = extraction.get("entry_point_diff")
        internal = {(i.get("name"), i.get("source_file"))
                    for i in (diff.get("internal") or [] if isinstance(diff, dict) else []) if isinstance(i, dict)}
        # what a `.js` file's listed `default` stands for is in both lists, and is no internal export here
        internal -= {(i.get("local"), i.get("file")) for i in (diff.get("public") or [] if isinstance(diff, dict) else [])
                     if isinstance(i, dict) and i.get("listed_default")}
        surface, problem = public_surface(extraction)
        for record in extraction.get("exports") or []:
            if not isinstance(record, dict):
                continue
            export = dict(record)
            export.setdefault("confidence", "T1")
            export.setdefault("extraction_method", "ast-grep")
            if (export.get("export_name"), export.get("source_file")) in internal:
                export["internal"] = True
            _mark(surface, export)
            data["exports"].append(export)
        files = extraction.get("files_in_scope")
        data["files_scanned"] = files if isinstance(files, int) else None
        for key in ("aggregates", "counts", "arms"):
            value = extraction.get(key)
            data[key] = dict(value) if isinstance(value, dict) else {}
        ast_grep = extraction.get("ast_grep")
        data["extraction_rules"] = {
            "recipe_set": extraction.get("recipe_set"),
            "recipes": [r.get("id") for r in extraction.get("recipes") or [] if isinstance(r, dict)],
            "scope": extraction.get("scope") if isinstance(extraction.get("scope"), dict) else {},
            "ast_grep_version": ast_grep.get("version") if isinstance(ast_grep, dict) else None,
        }
        data["warnings"] = runner_warnings(extraction)
        if problem:
            data["warnings"].append(f"The public surface of this public-api skill could not be applied ({problem}): "
                                    "no export is marked `public: false`, so every export found is documented")
        if surface is not None:
            data["public_surface"] = _surface_state(extraction)
            untraced = untraced_warning(surface)
            if untraced:
                data["warnings"].append(untraced)
            _write_not_public_warning(data)
    if detected is not None:
        if not isinstance(detected, dict):
            raise InventoryError("the --detected file is not a JSON object")
        for key in ("scripts_inventory", "assets_inventory"):
            value = detected.get(key) or []
            if not isinstance(value, list) or not all(isinstance(e, dict) for e in value):
                raise InventoryError(f"the --detected file's {key} is not a list of objects")
            data[key] = [dict(e) for e in value]
    return data


def _same(a, b) -> bool:
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def add(data: dict, field: str, entries: list) -> tuple[int, int, list[str]]:
    """Append `entries` to data[field]; return (added, duplicates, dropped export names)."""
    if field not in FIELDS:
        raise InventoryError(f"--field must be one of {', '.join(FIELDS)}")
    kind = str if field == "warnings" else dict
    if not isinstance(entries, list) or not all(isinstance(e, kind) for e in entries):
        raise InventoryError(f"stdin must hold a JSON list of {'strings' if kind is str else 'objects'}")
    surface = _stored_surface(data) if field == "exports" else None
    if field == "exports":
        if not all(isinstance(e.get("export_name"), str) and e["export_name"] for e in entries):
            raise InventoryError("every exports entry needs an export_name")
        entries = [{**BY_EYE_DEFAULTS, **e} for e in entries]
        absolute = [e for e in entries if not _relative_source(e)]
        if absolute:
            sent = ", ".join(f"{e['export_name']}: source_file {e['source_file']}" for e in absolute[:10])
            sent += f" and {len(absolute) - 10} more" if len(absolute) > 10 else ""
            verb, them = ("is", "it") if len(absolute) == 1 else ("are", "them")
            raise InventoryError(f"{sent} {verb} absolute; send {them} relative to the source root, with / "
                                 "separators, as the runner writes its files")
        for entry in entries:
            _mark(surface, entry)
    target = data.setdefault(field, [])
    known = {e.get("export_name") for e in data["exports"] if isinstance(e, dict)} - {None}
    added = duplicates = 0
    dropped: list[str] = []
    for entry in entries:
        if field == "t3_items" and entry.get("export_name") in known:
            dropped.append(entry["export_name"])
            continue
        if field == "exports":
            key = (entry["export_name"], _norm_path(entry.get("source_file")))
            repeat = any(isinstance(e, dict) and (e.get("export_name"), _norm_path(e.get("source_file"))) == key
                         for e in target)
        else:
            repeat = any(_same(entry, e) for e in target)
        if repeat:
            duplicates += 1
            continue
        target.append(entry)
        added += 1
    if surface is not None:
        _write_not_public_warning(data)
    return added, duplicates, dropped


def patch(data: dict, entries: list) -> tuple[int, list[str], list[str]]:
    """Set signature, params and return_type on the exports named; return (patched, unmatched, ambiguous)."""
    if not isinstance(entries, list) or not all(isinstance(e, dict) for e in entries):
        raise InventoryError("stdin must hold a JSON list of objects")
    for entry in entries:
        if not isinstance(entry.get("export_name"), str) or not entry["export_name"]:
            raise InventoryError("every patch entry needs an export_name")
        extra = sorted(set(entry) - {"export_name", "source_file", *PATCHABLE})
        if extra:
            raise InventoryError(f"patch sets only {', '.join(PATCHABLE)}; {entry['export_name']} also has "
                                 f"{', '.join(extra)}")
    patched = 0
    unmatched: list[str] = []
    ambiguous: list[str] = []
    for entry in entries:
        name, source = entry["export_name"], entry.get("source_file")
        found = [e for e in data["exports"] if isinstance(e, dict) and e.get("export_name") == name
                 and (source is None or _norm_path(e.get("source_file")) == _norm_path(source))]
        label = name if source is None else f"{name} ({source})"
        if not found:
            unmatched.append(label)
        elif len(found) > 1:
            ambiguous.append(label)
        else:
            found[0].update({k: entry[k] for k in PATCHABLE if k in entry})
            patched += 1
    return patched, unmatched, ambiguous


def set_fields(data: dict, values: dict) -> tuple[list[str], list[str]]:
    """Set the keys of `values` on the inventory (see the module docstring); return (the keys set, the top_exports
    names dropped as off the public surface)."""
    if not isinstance(values, dict):
        raise InventoryError("stdin must hold a JSON object")
    unknown = sorted(set(values) - set(SETTABLE))
    if unknown:
        raise InventoryError(f"set takes only {', '.join(SETTABLE)}; not {', '.join(unknown)}")
    for key, value in values.items():
        types, _ = SETTABLE[key]
        if not isinstance(value, types) or (key == "files_scanned" and isinstance(value, bool)):
            raise InventoryError(f"{key} must be {_type_names(types)}")
    if "run" in values:
        _check_run(values["run"])
    mapping = _intent_mapping(data, values["intent_mapping"]) if "intent_mapping" in values else {}
    dropped: list[str] = []
    if "top_exports" in values:
        off = _off_surface_names(data)
        dropped = [n for n in values["top_exports"] if isinstance(n, str) and n in off]
        values = {**values, "top_exports": [n for n in values["top_exports"] if not (isinstance(n, str) and n in off)]}
    for key, value in values.items():
        if key == "intent_mapping":
            data["intent_mapping"] = {**(data.get("intent_mapping") or {}), **mapping}
        elif SETTABLE[key][1]:
            data[key] = {**(data.get(key) if isinstance(data.get(key), dict) else {}), **value}
        else:
            data[key] = value
    return list(values), dropped


def _type_names(types: tuple) -> str:
    """`str or null`: the JSON types a key takes, for an error message."""
    return " or ".join("null" if t is type(None) else t.__name__ for t in types)


def _check_run(run: dict) -> None:
    """Refuse a run key set does not take, or a value of the wrong type, before anything is written."""
    unknown = sorted(set(run) - set(RUN_FIELDS))
    if unknown:
        raise InventoryError(f"run takes only {', '.join(RUN_FIELDS)}; not {', '.join(unknown)}")
    for key, value in run.items():
        if not isinstance(value, RUN_FIELDS[key]):
            raise InventoryError(f"run.{key} must be {_type_names(RUN_FIELDS[key])}")


def _run_note(keys: list[str]) -> str:
    """The end of a "needs" error for keys the inventory's run could have given."""
    return f"; the inventory's run records no {', '.join(keys)} either" if keys else ""


def run_record(data: dict) -> dict | None:
    """The inventory's run (step 3 §2a's record of the run's source), or None when it records none."""
    run = data.get("run")
    return run if isinstance(run, dict) else None


def kept_run(path: Path, skill: str) -> dict | None:
    """The run of the inventory at `path` when it is an inventory of `skill`, which `init` keeps; None otherwise
    (no file, one that is not JSON, another skill's or one with no run)."""
    try:
        old = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return None
    if not isinstance(old, dict) or old.get("skill_name") != skill:
        return None
    run = run_record(old)
    return dict(run) if run is not None else None


def _intent_mapping(data: dict, mapping: dict) -> dict:
    """Keep only the kept entries of each list a free-text intent names; return the recorded mapping."""
    unknown = sorted(set(mapping) - set(INTENT_LISTS))
    if unknown:
        raise InventoryError(f"intent_mapping takes only {', '.join(INTENT_LISTS)}; not {', '.join(unknown)}")
    recorded: dict = {}
    filtered: dict[str, list] = {}
    for kind, spec in mapping.items():
        kept_files = spec.get("kept") if isinstance(spec, dict) else None
        if not isinstance(spec, dict) or not isinstance(spec.get("intent"), str) or not isinstance(kept_files, list) \
                or not all(isinstance(f, str) for f in kept_files):
            raise InventoryError(f'intent_mapping.{kind} must be {{"intent": "<text>", "kept": [source_file, ...]}}')
        entries = [e for e in data.get(INTENT_LISTS[kind]) or [] if isinstance(e, dict)]
        listed = {e.get("source_file") for e in entries}
        missing = [f for f in spec["kept"] if f not in listed]
        if missing:
            raise InventoryError(f"{INTENT_LISTS[kind]} lists no {', '.join(missing)}")
        kept = set(spec["kept"])
        filtered[kind] = [e for e in entries if e.get("source_file") in kept]
        earlier = (data.get("intent_mapping") or {}).get(kind)
        left_out = {e.get("source_file") for e in entries if e.get("source_file") not in kept}
        if isinstance(earlier, dict) and earlier.get("intent") == spec["intent"]:
            left_out |= set(earlier.get("left_out") or [])
        recorded[kind] = {"intent": spec["intent"], "kept": sorted(kept), "left_out": sorted(left_out - kept)}
    for kind, entries in filtered.items():
        data[INTENT_LISTS[kind]] = entries
    return recorded


JS_LANGUAGES = frozenset({"typescript", "tsx", "javascript"})


def typed_param(param, language: str | None) -> str | None:
    """One parameter as the provenance map writes it ('userId: string',
    'options?: TokenOptions', 'retries: int = 3', and a Python marker the
    runner records as a parameter of that name as '/' or '*'); a string is
    kept."""
    if isinstance(param, str):
        return param
    if not isinstance(param, dict):
        return None
    name, type_, default = param.get("name"), param.get("type"), param.get("default")
    if not name:
        return type_ or None
    text = str(name)
    if param.get("optional") and default is None and language in JS_LANGUAGES and not text.startswith("..."):
        text += "?"
    if type_:
        text += f": {type_}"
    if default is not None:
        text += f" = {default}"
    return text


# provenance: the header keys stdin may give, and the default of each (REQUIRED: no default).
REQUIRED = object()
MAP_HEADER = {
    "provenance_version": "2.0",
    "skill_name": None,  # the inventory's
    "skill_type": "single",
    "source_repo": REQUIRED,
    "source_commit": REQUIRED,
    "source_ref": None,
    "generated_at": None,  # now
}
# The header keys the inventory's run gives when stdin leaves them out.
MAP_FROM_RUN = ("source_commit", "source_ref")


def _labels(export: dict) -> dict:
    """The labels the tool that found `export` gives its entry (compile.md §1c)."""
    if export.get("extraction_method") == "ast-grep":
        return {"confidence": "T1", "extraction_method": "ast-grep", "ast_node_type": export.get("ast_node_type"),
                "signature_source": "T1"}
    return {"confidence": "T1-low", "extraction_method": "source-read", "ast_node_type": None,
            "signature_source": "T1-low"}


def provenance_entries(data: dict) -> tuple[list[dict], list[str]]:
    """(the provenance map entry of every export but one marked `public: false`, the functions among them with no
    params)."""
    entries: list[dict] = []
    unsigned: list[str] = []
    for export in data.get("exports") or []:
        if not isinstance(export, dict) or export.get("public") is False:
            continue
        raw = export.get("params")
        params = None
        if isinstance(raw, list):
            params = [s for s in (typed_param(p, export.get("language")) for p in raw) if s is not None]
        elif export.get("export_type") == "function":
            unsigned.append(f"{export.get('export_name')} ({export.get('source_file')})")
        entries.append({
            "export_name": export.get("export_name"),
            "export_type": export.get("export_type"),
            "params": params,
            "return_type": export.get("return_type") if params is not None else None,
            **({"async": True} if export.get("async") is True else {}),
            **({"internal": True} if export.get("internal") is True else {}),
            "source_file": export.get("source_file"),
            "source_line": export.get("source_line"),
            **_labels(export),
        })
    return entries, unsigned


def _utc_now() -> str:
    """Now, in UTC, to the second (ISO-8601)."""
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def map_header(data: dict, given) -> dict:
    """The provenance map's header: stdin's keys over the inventory run's source_commit and source_ref, over the
    defaults."""
    if not isinstance(given, dict):
        raise InventoryError("stdin must hold the map's header, a JSON object with source_repo, and source_commit "
                             "when the inventory's run records none")
    unknown = sorted(set(given) - set(MAP_HEADER))
    if unknown:
        raise InventoryError(f"the map's header takes only {', '.join(MAP_HEADER)}; not {', '.join(unknown)}")
    run = run_record(data) or {}
    recorded = {key: run[key] for key in MAP_FROM_RUN if key in run}
    missing = [key for key, default in MAP_HEADER.items()
               if default is REQUIRED and key not in given and key not in recorded]
    if missing:
        raise InventoryError(f"the map's header needs {', '.join(missing)} (null when unknown)"
                             + _run_note([key for key in missing if key in MAP_FROM_RUN]))
    defaults = {"skill_name": data.get("skill_name"), "generated_at": _utc_now(), **recorded}
    return {key: given[key] if key in given else defaults.get(key, default) for key, default in MAP_HEADER.items()}


# The shape of the signatures a map this writes holds: Python's `/` and bare `*` markers kept, no one-line body in a
# return type. skf-structural-diff.py reads a map without it (or with a smaller one) as older, and compares its
# signatures in the older shape.
SIGNATURE_FORMAT = 2


def provenance_map(data: dict, header, project_root: Path | None = None) -> tuple[dict, list[str]]:
    """(the provenance map of the inventory, the functions with no params)."""
    entries, unsigned = provenance_entries(data)
    docs_only = data.get("extraction_mode") == "docs-only"
    doc: dict = {}
    for key, value in map_header(data, header).items():
        doc[key] = _recorded(value, project_root, docs_only) if key == "source_repo" else value
        if key == "provenance_version":
            doc["signature_format"] = SIGNATURE_FORMAT
    return {**doc, "entries": entries}, unsigned


def _recorded(source_repo, project_root: Path | None, docs_only: bool):
    """source_repo as skf-source-root.py records one: a local path without the home folder's name, an address without
    its login. That of a docs-only skill is the address of a page."""
    try:
        return _sibling("skf-source-root.py").record_repo(source_repo, project_root, page=docs_only)
    except ImportError as exc:
        raise InventoryError(str(exc)) from exc


def add_map_entries(provenance: dict, payload, off: frozenset = frozenset()) -> tuple[int, int, list[dict]]:
    """Append stdin's `entries` and `file_entries` to the map; return (added, duplicates, {name, file} of each entry
    not added because `off`, the (export_name, source_file) of the inventory's exports marked `public: false`,
    holds it)."""
    if not isinstance(payload, dict) or not payload or set(payload) - {"entries", "file_entries"}:
        raise InventoryError('stdin must hold {"entries": [...], "file_entries": [...]} (either list, or both)')
    keys = {"entries": ("export_name", "source_file"), "file_entries": ("file_name",)}
    added = duplicates = 0
    not_public: list[dict] = []
    for field, items in payload.items():
        if not isinstance(items, list) or not all(isinstance(e, dict) for e in items):
            raise InventoryError(f"{field} must be a list of objects")
        need = keys[field][0]
        if not all(isinstance(e.get(need), str) and e[need] for e in items):
            raise InventoryError(f"every {field} item needs a {need}")
        target = provenance.setdefault(field, [])
        if not isinstance(target, list):
            raise InventoryError(f"the map's {field} is not a list")
        held = {tuple(e.get(k) for k in keys[field]) for e in target if isinstance(e, dict)}
        for item in items:
            key = tuple(item.get(k) for k in keys[field])
            if field == "entries" and (item.get("export_name"), _norm_path(item.get("source_file"))) in off:
                not_public.append({"name": item.get("export_name"), "file": item.get("source_file")})
                continue
            if key in held:
                duplicates += 1
                continue
            held.add(key)
            target.append(item)
            added += 1
    return added, duplicates, not_public


_SIBLINGS: dict = {}


def _sibling(filename: str):
    """A helper installed beside this script, loaded once as a module: skf-resolve-authoritative-files.py (the
    brief's YAML), skf-render-quick-metadata.py (the installed SKF's version), skf-description-guard.py (the
    staged SKILL.md's description), skf-source-root.py (the form of a recorded source_root) and skf-source-tree.py
    (the ast-grep on PATH, outside the current folder)."""
    if filename not in _SIBLINGS:
        path = Path(__file__).resolve().parent / filename
        spec = importlib.util.spec_from_file_location("skf_" + filename[4:-3].replace("-", "_"), path)
        if spec is None or spec.loader is None:
            raise InventoryError(f"cannot load {filename} beside {Path(__file__).name}")
        module = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(module)
        except ImportError as exc:
            raise InventoryError(f"cannot load {filename} ({exc}): run this helper with `uv run`") from exc
        except (OSError, SyntaxError) as exc:
            raise InventoryError(f"cannot load {filename} beside {Path(__file__).name}: {exc}") from exc
        _SIBLINGS[filename] = module
    return _SIBLINGS[filename]


def read_brief(path: Path) -> dict:
    """The skill brief, a YAML mapping."""
    module = _sibling("skf-resolve-authoritative-files.py")
    try:
        brief = module.parse_brief_yaml(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as exc:
        raise InventoryError(f"cannot read the brief {path.as_posix()}: {exc}") from exc
    except module.yaml.YAMLError as exc:
        raise InventoryError(f"the brief {path.as_posix()} is not valid YAML: {exc}") from exc
    if not isinstance(brief, dict):
        raise InventoryError(f"the brief {path.as_posix()} is not a YAML mapping")
    return brief


# metadata: the stdin keys, each with the JSON types it takes; METADATA_REQUIRED have no default.
METADATA_INPUT = {
    "version": (str,), "language": (str,),
    "source_root": (str, type(None)), "source_commit": (str, type(None)), "source_ref": (str, type(None)),
    "qmd_version": (str, type(None)), "ast_grep_version": (str, type(None)), "stats_extra": (dict,),
}
METADATA_REQUIRED = ("version", "language", "source_root", "source_commit", "source_ref", "qmd_version")
NON_EMPTY = ("version", "language")
# The metadata keys the inventory's run gives when stdin leaves them out, each with the run key that gives it.
METADATA_FROM_RUN = {"version": "version", "source_root": "resolved_source_path", "source_commit": "source_commit",
                     "source_ref": "source_ref"}
REFERENCE_APP = "reference-app"
COMPONENT_LIBRARY = "component-library"


def _metadata_input(given, run: dict | None = None) -> dict:
    """stdin's fields over the run's (see METADATA_FROM_RUN), checked, with the defaults of the optional ones."""
    if not isinstance(given, dict):
        own = [key for key in METADATA_REQUIRED if key not in METADATA_FROM_RUN]
        raise InventoryError(f"stdin must hold a JSON object with {', '.join(own)}, and "
                             f"{', '.join(METADATA_FROM_RUN)} when the inventory's run records none")
    unknown = sorted(set(given) - set(METADATA_INPUT))
    if unknown:
        raise InventoryError(f"metadata takes only {', '.join(METADATA_INPUT)}; not {', '.join(unknown)}")
    fields = dict(given)
    for key, field in METADATA_FROM_RUN.items():
        # a run that records no version gives none: the version is never null
        if key not in fields and run and field in run and not (key in NON_EMPTY and run[field] is None):
            fields[key] = run[field]
    missing = [key for key in METADATA_REQUIRED if key not in fields]
    if missing:
        note = _run_note([key for key in missing if key in METADATA_FROM_RUN])
        raise InventoryError(f"metadata needs {', '.join(missing)} (null when unknown, but for "
                             f"{', '.join(NON_EMPTY)}){note}")
    for key, value in fields.items():
        if not isinstance(value, METADATA_INPUT[key]) or (key in NON_EMPTY and not value.strip()):
            names = " or ".join("null" if t is type(None) else t.__name__ for t in METADATA_INPUT[key])
            raise InventoryError(f"{key} must be {'a non-empty ' if key in NON_EMPTY else ''}{names}")
    return {"ast_grep_version": None, "stats_extra": {}, **fields}


def read_description(skill_md: Path) -> str:
    """The `description` of the staged SKILL.md's frontmatter, which compile §2a wrote."""
    module = _sibling("skf-description-guard.py")
    try:
        description, _hash = module.read_description(skill_md)
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise InventoryError(f"cannot read the description of the staged SKILL.md: {exc} (write SKILL.md, "
                             "compile §2, before metadata.json)") from exc
    if not description.strip():
        raise InventoryError(f"the description of {skill_md.as_posix()} is empty")
    return description


def metadata_exports(data: dict, scope_type: object) -> list[str]:
    """metadata.json's exports[]: the names of the inventory's exports but one marked internal or not public, each
    once (a docs-only inventory's t3_items names; none for a reference app)."""
    if scope_type == REFERENCE_APP:
        return []
    if data.get("extraction_mode") == "docs-only":
        items = [i for i in data.get("t3_items") or [] if isinstance(i, dict)]
    else:
        items = [e for e in data["exports"] if isinstance(e, dict) and e.get("internal") is not True
                 and e.get("public") is not False]
    names = (i.get("export_name") for i in items)
    return list(dict.fromkeys(n for n in names if isinstance(n, str) and n))


def _file_rows(entries: object, folder: str) -> list[dict]:
    """The scripts[] or assets[] rows of a scripts_inventory or assets_inventory."""
    rows = []
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict):
            continue
        source = entry.get("source_file")
        name = entry.get("name") or (Path(str(source)).name if source else None)
        rows.append({"file": f"{folder}/{name}", "purpose": entry.get("purpose") or "", "source_file": source,
                     "confidence": entry.get("confidence") or "T1-low"})
    return rows


def _ast_grep_run(data: dict, given_version: str | None) -> tuple[str | None, int | None, list[str]]:
    """(tool_versions.ast_grep, ast_node_count, warnings): the runner's version and match count when it ran
    ast-grep, else the number of exports labeled ast-grep (the recipes run without the runner) and the version
    stdin gave, else (None, None) when ast-grep did not run."""
    rules = data.get("extraction_rules") if isinstance(data.get("extraction_rules"), dict) else {}
    version = rules.get("ast_grep_version")
    if isinstance(version, str) and version:
        aggregates = data.get("aggregates") if isinstance(data.get("aggregates"), dict) else {}
        matched = aggregates.get("exports")
        return version, matched if isinstance(matched, int) and not isinstance(matched, bool) else None, []
    matched = sum(1 for e in data["exports"] if isinstance(e, dict) and e.get("extraction_method") == "ast-grep")
    if not matched:
        return None, None, []
    if given_version and given_version.strip():
        return given_version.strip(), matched, []
    return "unknown", matched, [f"tool_versions.ast_grep is unknown: ast-grep matched {matched} exports without "
                                "the recipe runner, and stdin gave no ast_grep_version"]


def build_metadata(data: dict, brief: dict, stats: object, given, skf_version: str,
                   description: str, project_root: Path | None = None) -> tuple[dict, list[str]]:
    """(the skill's metadata.json, its warnings) (see `metadata` in the module docstring)."""
    fields = _metadata_input(given, run_record(data))
    if not isinstance(stats, dict) or not isinstance(stats.get("stats"), dict) \
            or not isinstance(stats.get("confidence_distribution"), dict):
        raise InventoryError("the --stats file must hold the stats helper's JSON: a stats and a "
                             "confidence_distribution object")
    clash = sorted(set(fields["stats_extra"]) & set(stats["stats"]))
    if clash:
        raise InventoryError(f"stats_extra may not set {', '.join(clash)}: the stats helper writes it")
    scope = brief.get("scope") if isinstance(brief.get("scope"), dict) else {}
    scope_type = scope.get("type")
    if not isinstance(scope_type, str) or not scope_type:
        raise InventoryError("the brief has no scope.type, which metadata.json records as scope_type")
    extra = sorted(fields["stats_extra"])
    if scope_type == REFERENCE_APP and set(extra) - {"notes"}:
        raise InventoryError(f"a reference app's stats_extra holds only notes, not {', '.join(extra)}: the stats "
                             "helper writes pattern_surfaces_documented")
    if extra and scope_type not in (REFERENCE_APP, COMPONENT_LIBRARY):
        raise InventoryError(f"a {scope_type} skill takes no stats_extra (only a component library or a "
                             "reference app adds stats)")
    ast_grep, node_count, warnings = _ast_grep_run(data, fields["ast_grep_version"])
    docs_only = "docs-only" in (scope_type, brief.get("source_type"))
    metadata = {
        "name": brief.get("name") or data.get("skill_name"),
        "version": fields["version"],
        "skill_type": "single",
        "scope_type": scope_type,
        "source_authority": brief.get("source_authority") or "community",
        "source_repo": _recorded(brief.get("source_repo"), project_root, docs_only),
        "source_root": _sibling("skf-source-root.py").record(fields["source_root"], project_root, page=docs_only),
        "source_commit": fields["source_commit"],
        "source_ref": fields["source_ref"],
        "confidence_tier": data.get("tier"),
        "spec_version": "1.3",
        "generation_date": _utc_now(),
        "description": description,
        "language": fields["language"],
    }
    if node_count is not None:
        metadata["ast_node_count"] = node_count
    metadata["exports"] = metadata_exports(data, scope_type)
    metadata["tool_versions"] = {"ast_grep": ast_grep, "qmd": fields["qmd_version"], "skf": skf_version}
    metadata["confidence_distribution"] = stats["confidence_distribution"]
    metadata["stats"] = {**stats["stats"], **fields["stats_extra"]}
    for key, folder in (("scripts_inventory", "scripts"), ("assets_inventory", "assets")):
        rows = _file_rows(data.get(key), folder)
        if rows:
            metadata[folder] = rows
    metadata["generated_by"] = "create-skill"
    metadata["dependencies"] = []
    metadata["compatibility"] = ""
    return metadata, warnings


RECIPES_FILE = Path(__file__).resolve().parent / "shared" / "data" / "ast-grep-recipes.yaml"
_RECIPE_ID = re.compile(r"""^\s*-\s+id:\s*["']?([^\s"'#]+)""", re.MULTILINE)
# ast-grep's exit code for a pattern it cannot parse ("Cannot parse query as a valid pattern"), on 0.45.3 and 0.51.3.
AST_GREP_PATTERN_ERROR = 8
# The sgconfig.yml the pattern check runs beside, so ast-grep reads no other one above its folder.
MINIMAL_SGCONFIG = "ruleDirs: []\n"
# A value that starts with a hyphenated name, as a recipe id does: a label naming a rule
# (`rust-pub-items (inline rule: ...)`), which ast-grep may still parse as `a - b - c (...)`.
_RULE_LABEL = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)+(?![\w$.(])")


def _recipe_ids() -> set[str]:
    """The ids of the shared recipe set, which an export matched by a recipe records as its ast_recipe."""
    try:
        return set(_RECIPE_ID.findall(RECIPES_FILE.read_text(encoding="utf-8")))
    except OSError:
        return set()


def _pattern_parses(pattern: str, language: str) -> bool:
    """False only when the ast-grep on PATH refuses `pattern` as a pattern of `language` (exit 8). True when it
    parses, and when no ast-grep is found, the language is not one it knows or the run fails otherwise, since
    none of those says anything of the pattern. ast-grep reads the first sgconfig.yml it finds in the folder it
    runs in or any folder above, and exits 8 for every pattern when that file is broken, so the check runs in a
    new folder holding a minimal sgconfig.yml of its own (MINIMAL_SGCONFIG, as
    skf-verify-provenance-completeness.py writes): no project's or temp root's config above it is read."""
    try:
        exe = _sibling("skf-source-tree.py")._resolve_outside_cwd("ast-grep")
    except (InventoryError, AttributeError):
        exe = None
    if not exe:
        return True
    try:
        with tempfile.TemporaryDirectory(prefix="skf-pattern-check-") as folder:
            Path(folder, "sgconfig.yml").write_text(MINIMAL_SGCONFIG, encoding="utf-8")
            proc = subprocess.run([exe, "run", "-p", pattern, "-l", language, "--stdin"], input="",
                                  capture_output=True, text=True, timeout=30, cwd=folder)
    except (OSError, subprocess.SubprocessError):
        return True
    return proc.returncode != AST_GREP_PATTERN_ERROR


def supplementary_patterns(data: dict, recipes: list, language: str) -> list[dict]:
    """The find_code patterns the inventory's exports record beyond the recipes: each distinct
    {ast_recipe, ast_node_type} of an `ast-grep` export whose ast_recipe is a string that is neither one of
    `recipes` nor an id of the shared recipe set (a recipe run by hand records its id), does not start with a
    hyphenated name as a rule label does (`rust-pub-items (inline rule: ...)`), and that ast-grep does not
    refuse as a pattern of `language`, in inventory order. A find_code match `add`ed at T1 records its
    pattern there."""
    skip = {r for r in recipes if isinstance(r, str)} | _recipe_ids()
    checked: dict[str, bool] = {}
    found: list[dict] = []
    for export in data.get("exports") or []:
        if not isinstance(export, dict) or export.get("extraction_method") != "ast-grep":
            continue
        recipe = export.get("ast_recipe")
        if not isinstance(recipe, str) or not recipe.strip() or recipe in skip or _RULE_LABEL.match(recipe):
            continue
        if recipe not in checked:
            checked[recipe] = _pattern_parses(recipe, language)
        pair = {"ast_recipe": recipe, "ast_node_type": export.get("ast_node_type")}
        if checked[recipe] and pair not in found:
            found.append(pair)
    return found


def rules_yaml(data: dict, language: str) -> str:
    """extraction-rules.yaml: how the skill was extracted, for a later run to reproduce it."""
    head = {"skill_name": data.get("skill_name"), "language": language, "tier": data.get("tier"),
            "extraction_mode": data.get("extraction_mode")}
    rules = data.get("extraction_rules") if isinstance(data.get("extraction_rules"), dict) else {}
    recipes = rules.get("recipes") if isinstance(rules.get("recipes"), list) else []
    lines = ["# Generated by skf-extraction-inventory.py rules from the extraction inventory."]
    lines += _yaml_lines({**head, **rules, "supplementary_patterns": supplementary_patterns(data, recipes, language)})
    return "\n".join(lines) + "\n"


def _yaml_scalar(value) -> str:
    if isinstance(value, dict):
        return "{}"
    if isinstance(value, list):
        return "[]"
    return json.dumps(value, ensure_ascii=False)  # JSON scalars are YAML scalars


def _yaml_key(key) -> str:
    text = str(key)
    return text if YAML_KEY_RE.fullmatch(text) else json.dumps(text, ensure_ascii=False)


def _yaml_lines(value, indent: int = 0) -> list[str]:
    pad = "  " * indent
    lines: list[str] = []
    items = value.items() if isinstance(value, dict) else ((None, v) for v in value)
    for key, item in items:
        lead = f"{pad}{_yaml_key(key)}:" if isinstance(value, dict) else f"{pad}-"
        if isinstance(item, (dict, list)) and item:
            nested = _yaml_lines(item, indent + 1)
            if isinstance(value, list):
                lines.append(f"{lead} {nested[0].lstrip()}")
                lines.extend(nested[1:])
            else:
                lines.append(lead)
                lines.extend(nested)
        else:
            lines.append(f"{lead} {_yaml_scalar(item)}")
    return lines


def write(path: Path, data: dict | str) -> None:
    """Write `data` (JSON, or text as it is) to `path` through a temporary file and one rename."""
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            if isinstance(data, str):
                fh.write(data)
            else:
                json.dump(data, fh, indent=2, ensure_ascii=False)
                fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except OSError as exc:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise InventoryError(f"cannot write {path.as_posix()}: {exc}") from exc


def _result(path: Path, data: dict, **extra) -> dict:
    return {"status": "ok", "inventory": path.as_posix(), "extraction_mode": data.get("extraction_mode"),
            "counts": counts(data), **extra}


def _stdin_json():
    raw = sys.stdin.read()
    try:
        return json.loads(raw) if raw.strip() else None
    except ValueError as exc:
        raise InventoryError(f"stdin is not JSON: {exc}") from exc


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="skf-extraction-inventory.py",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="command", required=True)
    inventory_help = "the extraction inventory JSON"
    p_init = sub.add_parser("init", help="write a new inventory from the runner's and the detector's JSON")
    p_init.add_argument("--inventory", required=True, type=Path, help=inventory_help)
    p_init.add_argument("--skill", required=True, help="the skill name")
    p_init.add_argument("--mode", required=True, choices=MODES, help="the extraction mode")
    p_init.add_argument("--tier", required=True, choices=TIERS, help="the forge tier")
    p_init.add_argument("--extraction", type=Path, default=None,
                        help="the recipe runner's JSON (skf-extract-public-api.py --mode full -o)")
    p_init.add_argument("--detected", type=Path, default=None,
                        help="the script and asset detector's JSON (skf-detect-scripts-assets.py detect)")
    p_add = sub.add_parser("add", help="append a JSON list from stdin to one of the inventory's lists")
    p_add.add_argument("--inventory", required=True, type=Path, help=inventory_help)
    p_add.add_argument("--field", required=True, choices=FIELDS, help="the list to append to")
    p_patch = sub.add_parser("patch", help="set signature, params and return_type on exports from stdin")
    p_patch.add_argument("--inventory", required=True, type=Path, help=inventory_help)
    p_set = sub.add_parser("set", help="set the keys of a JSON object from stdin")
    p_set.add_argument("--inventory", required=True, type=Path, help=inventory_help)
    p_rules = sub.add_parser("rules", help="write extraction-rules.yaml from the inventory")
    p_rules.add_argument("--inventory", required=True, type=Path, help=inventory_help)
    p_rules.add_argument("--language", required=True, help="the brief's language")
    p_rules.add_argument("--target", required=True, type=Path, help="the extraction-rules.yaml to write")
    p_prov = sub.add_parser("provenance", help="write the provenance map from the inventory, the header on stdin")
    p_prov.add_argument("--inventory", required=True, type=Path, help=inventory_help)
    p_prov.add_argument("--target", required=True, type=Path, help="the provenance-map.json to write")
    p_prov.add_argument("--add-entries", action="store_true",
                        help="append stdin's entries and file_entries to the map at --target instead")
    p_meta = sub.add_parser("metadata", help="write metadata.json from the inventory, the brief and the stats, "
                                             "the fields compile decides on stdin")
    p_meta.add_argument("--inventory", required=True, type=Path, help=inventory_help)
    p_meta.add_argument("--brief", required=True, type=Path, help="the skill-brief.yaml")
    p_meta.add_argument("--stats", required=True, type=Path,
                        help="the JSON skf-render-metadata-stats.py wrote (its -o file)")
    p_meta.add_argument("--skf-root", required=True, type=Path,
                        help="the installed SKF module folder ({project-root}/_bmad/skf), for tool_versions.skf")
    p_meta.add_argument("--target", required=True, type=Path,
                        help="the metadata.json to write, beside the staged SKILL.md it reads the description of")
    for writer in (p_prov, p_meta):
        writer.add_argument("--project-root", type=Path, default=Path("."),
                            help="the project root: a source path inside it is recorded relative to it "
                                 "(default: the current folder)")
    p_summary = sub.add_parser("summary", help="print the inventory's counts")
    p_summary.add_argument("--inventory", required=True, type=Path, help=inventory_help)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    path = args.inventory
    try:
        if args.command == "init":
            extraction = _read_json(args.extraction, "runner JSON") if args.extraction else None
            detected = _read_json(args.detected, "detector JSON") if args.detected else None
            data = init(args.skill, args.mode, args.tier, extraction, detected)
            run = kept_run(path, args.skill)
            if run is not None:
                data["run"] = run
            write(path, data)
            result = _result(path, data)
        elif args.command == "provenance" and args.add_entries:
            data = load(path)
            provenance = _read_json(args.target, "provenance map")
            if not isinstance(provenance, dict) or not isinstance(provenance.get("entries"), list):
                raise InventoryError(f"the provenance map {args.target.as_posix()} has no entries list: "
                                     "run provenance without --add-entries first")
            off = frozenset((item["name"], _norm_path(item["file"])) for item in _not_public(data))
            added, duplicates, not_public = add_map_entries(provenance, _stdin_json(), off)
            write(args.target, provenance)
            result = {"status": "ok", "target": args.target.as_posix(), "entries": len(provenance["entries"]),
                      "file_entries": len(provenance.get("file_entries") or []), "added": added,
                      "duplicates": duplicates, "not_public": not_public}
        elif args.command == "provenance":
            provenance, unsigned = provenance_map(load(path), _stdin_json(), args.project_root)
            write(args.target, provenance)
            result = {"status": "ok", "target": args.target.as_posix(), "entries": len(provenance["entries"]),
                      "unsigned": unsigned}
        elif args.command == "metadata":
            skf_version = _sibling("skf-render-quick-metadata.py").probe_skf_version(args.skf_root)
            metadata, warnings = build_metadata(load(path), read_brief(args.brief),
                                                _read_json(args.stats, "stats JSON"), _stdin_json(), skf_version,
                                                read_description(args.target.parent / "SKILL.md"),
                                                args.project_root)
            write(args.target, metadata)
            commit = metadata["source_commit"]
            if skf_version == "unknown":
                warnings.append("tool_versions.skf is unknown: no SKF record (bmod-skf/bmod.toml) gives a "
                                f"version, and {args.skf_root.as_posix()} holds no package.json or VERSION file "
                                "with one")
            result = {"status": "ok", "target": args.target.as_posix(), "exports": len(metadata["exports"]),
                      "commit_short": commit[:8] if commit else "unknown",
                      "tool_versions": metadata["tool_versions"], "warnings": warnings}
        elif args.command == "rules":
            text = rules_yaml(load(path), args.language)
            write(args.target, text)
            result = {"status": "ok", "target": args.target.as_posix(), "bytes": len(text.encode("utf-8"))}
        else:
            data = load(path)
            if args.command == "summary":
                result = _result(path, data, not_public=_not_public(data), run=run_record(data))
            elif args.command == "add":
                payload = _stdin_json()
                added, duplicates, dropped = add(data, args.field, [] if payload is None else payload)
                write(path, data)
                result = _result(path, data, added=added, duplicates=duplicates, dropped=dropped)
            elif args.command == "patch":
                payload = _stdin_json()
                patched, unmatched, ambiguous = patch(data, [] if payload is None else payload)
                write(path, data)
                result = _result(path, data, patched=patched, unmatched=unmatched, ambiguous=ambiguous)
            else:
                payload = _stdin_json()
                keys, dropped = set_fields(data, {} if payload is None else payload)
                write(path, data)
                result = _result(path, data, set=keys, dropped=dropped)
    except InventoryError as exc:
        print(json.dumps({"status": "error", "message": str(exc)}), file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


def _force_utf8(*streams) -> None:
    """Reconfigure stdin and the JSON streams to UTF-8 (a Windows console uses cp1252)."""
    for stream in streams:
        if hasattr(stream, "reconfigure"):
            errors = getattr(stream, "errors", None)
            if errors is None:
                stream.reconfigure(encoding="utf-8")
            else:
                stream.reconfigure(encoding="utf-8", errors=errors)


if __name__ == "__main__":
    _force_utf8(sys.stdin, sys.stdout, sys.stderr)
    sys.exit(main())
