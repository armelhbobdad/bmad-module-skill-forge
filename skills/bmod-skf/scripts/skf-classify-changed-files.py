# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml"]
# ///
"""SKF Classify Changed Files: update-skill's file-level changes (Category A) in one call.

skf-update-skill's detect-changes step sorts the source's files into
MODIFIED, ADDED and DELETED against the provenance map and the brief's
scope, before Category B compares the exports of the MODIFIED files. Done
by hand, that is glob matching (`**`, an exclude that overrides an include)
and set arithmetic in the prompt, where one missed match silently drops a
new in-scope file and its exports are never extracted. This helper does it
in one call, with the tested `glob_match` of
skf-resolve-authoritative-files.py.

Subcommand:
  classify --source-root <path> [--provenance-map <provenance-map.json>]
           [--brief <skill-brief.yaml>] [--language <language>]...
           [--tree-status <status>] [--diff-status <status>]
           [--changed-files <changed-files.json>] [--exclude <path>]...
           [--exclude-file <file>] [--lists-dir <dir>]
           [--skill-package <dir> --forge-data-folder <dir>]
           [--project-root <dir>]

  --tree-status, --diff-status and --changed-files take the values the
  update-skill init step bound from skf-source-tree.py (`status`,
  `diff_status`, `changed_files`); an empty, `null` or `none` value counts
  as not given. --exclude (repeatable) names a path to leave out entirely:
  the change-detection excludes, such as a document the authoritative-files
  mirror just promoted. --exclude-file names more of them, one per line, so
  no caller types a path the repository chose into the command. Without --brief (a skill built without one, such
  as a quick skill) the scope is empty. --language (repeatable) is the
  skill's language, metadata.json `language`. Without --provenance-map
  (update-skill's degraded mode) the mode is `full`.

  --lists-dir writes two JSON arrays of paths into that folder for the
  steps that read the files next: modified-files.json (category_a's
  modified files, the ones whose exports are diffed) and extract-files.json
  (the modified and added files and each moved file's new path, whose
  current exports are extracted).

  --skill-package is the skill's folder, with its metadata.json. For a skill
  built from a local folder, local mode then reads git too (see "A local
  folder" below), which needs --forge-data-folder, the folder of every
  skill's provenance map, and --project-root, the folder a relative
  source_root is recorded from. For any other skill they change nothing.

The files it sorts:
  tracked   a file a provenance-map `entries[].source_file` names
  named     a tracked file, or one a `file_entries[].source_file` names
            (a script, an asset or a promoted document: those are
            Category D's, never ADDED here)
  in scope  a `scope.include` glob matches it and no `scope.exclude` glob
            does. With an empty `scope.include`, a file whose extension one
            of the tracked files has, or --language's language uses, and
            that no `scope.exclude` glob matches.
  promoted  a file a promoted glob matches: the path of a
            `scope.amendments[]` entry whose latest action is `promoted`
            with category `scope-expansion`, when no tracked file matches
            that glob yet (the scope reconciliation promoted it, and its
            files were never extracted)
  Globs follow the brief's semantics: `**` spans any number of folders,
  `*` and `?` never cross a `/`. Walking the source skips symbolic links
  and generated or vendored folders (node_modules, dist, build, .git, ...),
  and an unnamed file in one of them is never ADDED. An --exclude path is
  in no list.

Modes, from the statuses:
  diff  --diff-status ok (or --changed-files alone): the changed-files.json
        skf-source-tree.py wrote, git's list of the files changed since the
        skill's commit, {"base", "target", "files": [{"status": "A"|"M"|"D",
        "path"}]}. A checkout rewrites every timestamp, so only this list
        says what changed.
          MODIFIED  a tracked file with an M or A row
          DELETED   a tracked file with a D row, or one the source lacks
          ADDED     an unnamed, in-scope file with an A or M row (a file
                    that exported nothing when the map was built can gain
                    an export), or a promoted file, changed or not
          MOVED     a DELETED file with a D row and an ADDED file with an A
                    row holding the same contents (one git blob at base and
                    at target, each matched once): listed in moved_files,
                    and in neither added nor deleted
        A DELETED file whose contents no ADDED file holds, and exactly one
        other file that is new since the skill's commit, moved out of the
        brief's scope, when no other file that is gone held them. It stays
        DELETED, and a `moved-out-of-scope` warning names both paths (the
        first 10 files, then "and N more"). None is given for an empty file,
        which is like every other, or for a new file the map names,
        --exclude names or a vendored folder holds, nor without a brief
        that has a scope. Both checks ask git for the
        contents, so `moved-check-skipped` can come of either.
  tree-without-diff  --tree-status ready or offline, the diff unavailable:
        the skill's commit could not be read, so
          MODIFIED  every tracked file the source holds
          DELETED   a tracked file the source lacks
          ADDED     every unnamed, in-scope file
        with a `file-diff-unavailable` warning.
  local  anything else (a local source, read as it stands): a walk that
        compares each file's modification time with the provenance map's
        time, the later of its `generated_at` and, when its top-level
        `update_type` is `incremental` or `full` (an update that read the
        source), its top-level `last_update`. A time with a zone is that
        instant. A date alone (update-skill wrote `last_update` as a date
        before v3.0.0) or a time without a zone is the earliest instant it
        can name, 14 hours before its UTC reading (the day starts first at
        UTC+14): a baseline too early only re-checks a few files, while
        one too late would miss a file edited after the update.
          MODIFIED  a tracked file modified at or after that time
          DELETED   a tracked file the source lacks
          ADDED     an unnamed, in-scope file modified at or after that
                    time, or a promoted file
        With no usable time every tracked file the source holds is
        MODIFIED and every unnamed, in-scope file ADDED, with a
        `no-baseline-time` warning. No MOVED: a deleted file's contents
        are gone.
  full  no --provenance-map: with no map to compare against, every
        in-scope file the walk finds is MODIFIED, and none is ADDED,
        DELETED or MOVED. A run with nothing to scope the walk by (no
        `scope.include` glob and no --language this helper knows) is an
        input error rather than an empty list.

A local folder (local mode with --skill-package, for a skill that
skf-source-tree.py `open` skips as `not-remote`, where git runs):
  - A file git lists as changed between the map's source_commit and the
    folder's commit counts like one modified at or after the map's time.
    Without git's list (the commit is gone, a folder outside git) the times
    alone count, and so they do, with a `git-changes-not-read` warning, when
    a helper this part loads fails: nothing here stops an update.
  - An ADDED file that holds no code (a document, a settings, data, lock or
    image file) is not counted when no code changed beside it, the skill's
    text does not cite it, and the map names no file of that kind (with that
    extension, or for a name without one that name or another dotfile); and
    only when the run can record the folder's commit or Test Skill does not
    stop at the recorded one. Else it counts, and the update writes a
    version, which records the commit. A new script or asset, which another
    category finds, can still make the update write one: its lists then
    leave such a file out. A `package-manifest-not-counted` warning names a
    package.json or another manifest left out so.
  - `record_commit` says what a run that writes no version does with the
    commit it read; skf-build-change-manifest.py carries it out. It is null
    when Test Skill does not stop at the recorded commit, and else {"from":
    <the recorded commit>, "to": <the folder's commit> | null, "reason":
    <why the recorded one stays> | null, "cited_changed": [...]}. `to` is
    set only when git holds the text of every file the map names (a file
    in a submodule or behind a link is not in the commit), the same at both
    commits and as the folder holds it. A file that cannot be read, or whose
    bytes differ where git rewrites it at checkout (`ident`, a filter, another
    encoding), shows neither, so the recorded commit stays.

An unknown --language value adds an `unknown-language` warning.

Library use: the one brief-scope test for script and asset paths, and for
the files a gap-driven repair reads. skf-new-file-diff.py (update-skill
Category D, --brief), skf-detect-scripts-assets.py detect --brief
(create-skill), skf-compare-file-hashes.py compare --brief (audit-skill)
and skf-build-change-manifest.py gap-records --brief (update-skill
gap-driven, which passes as `cited` each file its gaps cite or their
Remediation names and each `entries[].source_file` of the provenance
map) load this file by its path and call load_scope(brief_path, cited).
It returns a Scope: takes(path) is the in-scope test above
(`_in_scope`), with the brief's `scope.include` and `scope.exclude`
normalized as classify normalizes them and, for an empty
`scope.include`, the extensions of the `cited` paths (the provenance
map's `entries[].source_file` for the first three callers) and of the
brief's `language`, so a path with no extension is not taken; wants(kind)
is False for a `script` or `asset` whose
`scripts_intent` or `assets_intent` is `none` (an absent or free-text
intent detects). load_scope raises ValueError, `brief not found: <path>`
for a path that names no file and load_brief's message for a brief it
cannot read; each caller keeps its own exit code.

Output JSON (stdout):

  {
    "status": "ok",
    "mode": "diff" | "tree-without-diff" | "local" | "full",
    "category_a": {"modified": [...], "added": [...], "deleted": [...]},
    "moved_files": [{"old_path": "...", "new_path": "..."}],
    "summary": {"tracked": N, "modified": N, "added": N, "deleted": N,
                "moved": N, "unchanged": N},
    "baseline_time": "<YYYY-MM-DDTHH:MM:SSZ>" | null,
    "baseline_source": "last_update" | "generated_at" | null,
    "record_commit": {"from", "to", "reason", "cited_changed"} | null,
                                   (only with --skill-package)
    "warnings": ["file-diff-unavailable: ..." | "no-baseline-time: ..." |
                 "moved-check-skipped: ..." | "moved-out-of-scope: ..." |
                 "unknown-language: ..." |
                 "package-manifest-not-counted: ..." |
                 "git-changes-not-read: ..."]
  }

category_a is the slice skf-build-change-manifest.py build reads, and each
moved_files item has the shape of its category_c.renamed_files items.
Paths are relative to the source root, with forward slashes, sorted.
baseline_time is the instant local mode compared the files with (a date
alone already moved to its earliest instant), and baseline_source the key
it came from; both are null outside local mode. summary
counts the tracked files the run read (an --exclude path is not one), and
unchanged is those neither MODIFIED, DELETED nor moved.

Exit codes:
  0  classified
  1  input error: a missing source root, provenance map, brief or
     changed-files file, one that cannot be parsed, --diff-status ok
     without --changed-files, a full mode with nothing to scope the walk
     by, or a --lists-dir it cannot write (message on stderr)
  2  usage error (argparse, usage on stderr)
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath

# Shipped scripts are consumer files, not a place for interpreter caches.
sys.dont_write_bytecode = True

_TREE_STATUSES = ("ready", "offline")
# The update types that re-read the whole source (a normal update and a
# rebuild without a provenance map); a gap-driven repair reads no changes.
_SOURCE_READING_UPDATES = ("incremental", "full")
# The easternmost zone (UTC+14): a day there starts 14 hours before UTC's.
_EARLIEST_ZONE_OFFSET = timedelta(hours=14)
_GIT_TIMEOUT_SEC = 60.0
# --language (metadata.json `language`) -> the source file extensions a skill
# in that language reads: the recipe runner's language families
# (skf-extract-public-api.py EXTENSION_LANGUAGES) and the languages it has
# no recipe for, which are read by eye.
_JS_EXTENSIONS = (".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts", ".vue")
_C_EXTENSIONS = (".c", ".h")
_CPP_EXTENSIONS = (".cpp", ".cc", ".cxx", ".hpp", ".hh", ".h")
LANGUAGE_EXTENSIONS = {
    **dict.fromkeys(("javascript", "js", "jsx", "typescript", "ts", "tsx", "vue"), _JS_EXTENSIONS),
    "python": (".py", ".pyi"),
    "rust": (".rs",),
    "go": (".go",),
    "golang": (".go",),
    "java": (".java",),
    "kotlin": (".kt", ".kts"),
    "swift": (".swift",),
    "csharp": (".cs",),
    "c#": (".cs",),
    "php": (".php",),
    "ruby": (".rb",),
    "c": _C_EXTENSIONS,
    "cpp": _CPP_EXTENSIONS,
    "c++": _CPP_EXTENSIONS,
}
# A changed file of these kinds, or with one of these names, holds no code an export could be read from.
NO_CODE_EXTENSIONS = frozenset((
    ".md", ".markdown", ".rst", ".txt", ".adoc", ".json", ".jsonc", ".json5", ".yaml", ".yml", ".toml", ".ini", ".cfg",
    ".conf", ".lock", ".csv", ".tsv", ".svg", ".png", ".jpg", ".jpeg", ".gif", ".ico", ".webp", ".avif", ".woff",
    ".woff2", ".ttf", ".otf", ".eot", ".pdf",
))
NO_CODE_NAMES = frozenset(("license", "licence", "copying", "notice", "authors", "contributors", "codeowners",
                           "changelog", "readme", "go.mod", "go.sum"))
CODE_NAMES = frozenset(("cmakelists.txt",))
PACKAGE_MANIFESTS = frozenset(("package.json", "pyproject.toml", "setup.cfg", "Cargo.toml", "go.mod", "deno.json",
                               "deno.jsonc", "jsr.json", "composer.json"))
_COMMIT_RE = re.compile(r"[0-9a-fA-F]{7,64}")
_RESOLVER = None
_SOURCE_TREE = None
_LOADED: dict = {}


def _sibling(name: str, stem: str):
    path = Path(__file__).resolve().parent / f"{stem}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _resolver():
    """skf-resolve-authoritative-files.py from this folder, loaded once: the
    brief is read and matched with its load_brief, glob_match, scope_match,
    normalize_rel_path and EXCLUDED_DIR_NAMES."""
    global _RESOLVER
    if _RESOLVER is None:
        _RESOLVER = _sibling("skf_resolve_authoritative_files", "skf-resolve-authoritative-files")
    return _RESOLVER


def _source_tree():
    """skf-source-tree.py from this folder, loaded once: git runs through
    its runner (_run stops a call at the time limit; _resolve_outside_cwd
    never takes a git planted in the current folder)."""
    global _SOURCE_TREE
    if _SOURCE_TREE is None:
        _SOURCE_TREE = _sibling("skf_source_tree", "skf-source-tree")
    return _SOURCE_TREE


def _beside(stem: str):
    """Another helper of this folder, loaded once: a local folder's update alone needs them."""
    if stem not in _LOADED:
        _LOADED[stem] = _sibling(stem.replace("-", "_"), stem)
    return _LOADED[stem]


def _given(value: str | None) -> str:
    """value stripped; "" for an empty, `null` or `none` value."""
    value = (value or "").strip()
    return "" if value.lower() in ("null", "none") else value


def language_extensions(languages: list[str]) -> tuple[set[str], list[str]]:
    """(the extensions the --language values use, the values none is known for).

    An empty or `null` value is no language.

    >>> sorted(language_extensions(["Python", "null"])[0]), language_extensions(["cobol"])[1]
    (['.py', '.pyi'], ['cobol'])
    """
    extensions: set[str] = set()
    unknown = []
    for value in languages:
        if not _given(value):
            continue
        known = LANGUAGE_EXTENSIONS.get(_given(value).lower())
        if known is None:
            unknown.append(value)
        else:
            extensions.update(known)
    return extensions, unknown


# --------------------------------------------------------------------------
# Inputs
# --------------------------------------------------------------------------


def _read_json(path: Path, what: str) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValueError(f"cannot read {what} at {path}: {exc}") from exc
    except ValueError as exc:
        raise ValueError(f"{what} at {path} is not valid JSON: {exc}") from exc


def _source_files(provenance: dict, key: str) -> set[str]:
    norm = _resolver().normalize_rel_path
    rows = provenance.get(key)
    if not isinstance(rows, list):
        return set()
    return {
        norm(row["source_file"])
        for row in rows
        if isinstance(row, dict) and isinstance(row.get("source_file"), str) and row["source_file"].strip()
    }


def _parse_time(value: object) -> datetime | None:
    """An ISO-8601 date or date-time as a UTC instant, or None.

    A time with a zone is that instant. A date alone, or a time without a
    zone, was written in some zone as far east as UTC+14, so it is read as
    the earliest instant it can name: its UTC reading less 14 hours. A
    baseline too early only re-checks a few files; one too late would miss
    a file edited after the update.
    """
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        moment = datetime.fromisoformat(value.strip())
        if moment.tzinfo is None:
            return moment.replace(tzinfo=timezone.utc) - _EARLIEST_ZONE_OFFSET
        return moment.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        return None


def baseline_time(provenance: dict) -> tuple[datetime | None, str | None]:
    """(time, source) a local source's files are compared with: the later of
    generated_at and a source-reading update's last_update."""
    found = []
    generated = _parse_time(provenance.get("generated_at"))
    if generated is not None:
        found.append((generated, "generated_at"))
    if provenance.get("update_type") in _SOURCE_READING_UPDATES:
        updated = _parse_time(provenance.get("last_update"))
        if updated is not None:
            found.append((updated, "last_update"))
    if not found:
        return None, None
    return max(found, key=lambda item: item[0])


def promoted_globs(brief: dict, tracked: set[str]) -> list[str]:
    """The scope-expansion globs the latest scope-expansion amendment promoted
    and no tracked file matches yet. An entry of another category on the same
    path (an auth-doc or a demo-and-registry decision) never stands in for it."""
    resolver = _resolver()
    scope = brief.get("scope") if isinstance(brief.get("scope"), dict) else {}
    amendments = scope.get("amendments") if isinstance(scope.get("amendments"), list) else []
    latest: dict[str, dict] = {}
    for amend in amendments:
        if (isinstance(amend, dict) and amend.get("category") == "scope-expansion"
                and isinstance(amend.get("path"), str) and amend["path"].strip()):
            latest[resolver.normalize_rel_path(amend["path"])] = amend
    return sorted(
        glob
        for glob, amend in latest.items()
        if amend.get("action") == "promoted"
        and not any(resolver.glob_match(path, glob) for path in tracked)
    )


# --------------------------------------------------------------------------
# Walk and scope
# --------------------------------------------------------------------------


def _vendored(rel: str) -> bool:
    return any(part in _resolver().EXCLUDED_DIR_NAMES for part in rel.split("/")[:-1])


def walk_source(root: Path) -> list[tuple[str, Path]]:
    """(relative path, path) of every file under root, sorted: no symbolic
    link, and no generated or vendored folder."""
    excluded = _resolver().EXCLUDED_DIR_NAMES
    found = []
    for dirpath, dirnames, filenames in os.walk(root):
        here = Path(dirpath)
        dirnames[:] = [d for d in dirnames if d not in excluded and not (here / d).is_symlink()]
        for name in filenames:
            path = here / name
            if path.is_symlink() or not path.is_file():
                continue
            found.append((path.relative_to(root).as_posix(), path))
    return sorted(found)


def _in_scope(rel: str, includes: list[str], excludes: list[str], extensions: set[str]) -> bool:
    resolver = _resolver()
    if includes:
        return resolver.scope_match(rel, includes, excludes)[0]
    if any(resolver.glob_match(rel, pattern) for pattern in excludes):
        return False
    return PurePosixPath(rel).suffix in extensions


# --------------------------------------------------------------------------
# The brief's scope for script and asset paths (Library use)
# --------------------------------------------------------------------------


# kind -> the brief field that holds its intent
INTENT_FIELDS = {"script": "scripts_intent", "asset": "assets_intent"}


class Scope:
    """A skill brief's scope and script and asset intents, by this helper's in-scope test."""

    def __init__(self, includes: list[str], excludes: list[str], extensions: set[str],
                 intents: dict[str, str]):
        self.includes = includes
        self.excludes = excludes
        self.extensions = extensions
        self.intents = intents

    def takes(self, rel: str) -> bool:
        """True when the brief's scope takes `rel`, a path relative to the source root."""
        return _in_scope(_resolver().normalize_rel_path(rel), self.includes, self.excludes, self.extensions)

    def wants(self, kind: str) -> bool:
        """False when the brief's intent for `kind` (`script` or `asset`) is `none`."""
        return self.intents.get(kind) != "none"


def _intent(value: object) -> str:
    """`none` for a `none` intent; `detect` for an absent or free-text one."""
    if isinstance(value, str) and value.strip().lower() == "none":
        return "none"
    return "detect"


def load_scope(brief_path: Path, cited: set[str] | frozenset = frozenset()) -> Scope:
    """The brief's Scope: its include and exclude patterns, normalized as
    classify normalizes them, the extensions an empty include falls back to
    (the cited paths' and the brief language's) and the script and asset
    intents. Raises ValueError for a brief path that names no file or a
    brief it cannot read."""
    try:
        found = brief_path.is_file()
    except OSError as exc:  # a folder on the way that cannot be searched
        raise ValueError(f"cannot read the skill brief {brief_path}: {exc}") from exc
    if not found:
        raise ValueError(f"brief not found: {brief_path}")
    resolver = _resolver()
    brief = resolver.load_brief(brief_path)
    includes, excludes, _ = resolver.extract_scope(brief)
    norm = resolver.normalize_rel_path
    includes = [norm(p) for p in includes]
    excludes = [norm(p) for p in excludes]
    extensions: set[str] = set()
    if not includes:
        extensions = {PurePosixPath(p).suffix for p in cited if PurePosixPath(p).suffix}
        language = brief.get("language")
        if isinstance(language, str) and language.strip():
            extensions |= language_extensions([language])[0]
    intents = {kind: _intent(brief.get(field)) for kind, field in INTENT_FIELDS.items()}
    return Scope(includes, excludes, extensions, intents)


# --------------------------------------------------------------------------
# Same-content moves (diff mode)
# --------------------------------------------------------------------------


def _blobs(tree: Path, commit: str, paths: set[str]) -> dict[str, str]:
    """{path: blob id} at commit for the given paths. Raises RuntimeError
    when git cannot list the commit."""
    try:
        runner = _source_tree()
    except (ImportError, OSError) as exc:
        raise RuntimeError(f"cannot load skf-source-tree.py: {exc}") from exc
    exe = runner._resolve_outside_cwd("git")
    if exe is None:
        raise RuntimeError("git is not installed")
    argv = [exe, "-c", f"core.hooksPath={os.devnull}", "-C", str(tree), "ls-tree", "-r", "-z", commit]
    try:
        rc, out, err, _killed = runner._run(argv, _GIT_TIMEOUT_SEC)
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"git could not run: {exc}") from exc
    if rc is None:
        raise RuntimeError(f"git ls-tree timed out after {_GIT_TIMEOUT_SEC:g} seconds")
    if rc != 0:
        raise RuntimeError(runner._last_error(err.decode("utf-8", errors="replace")))
    blobs = {}
    for record in out.split(b"\0"):
        meta, _, raw_path = record.partition(b"\t")
        fields = meta.split()
        if len(fields) != 3 or fields[1] != b"blob":
            continue
        path = raw_path.decode("utf-8", errors="surrogateescape")
        if path in paths:
            blobs[path] = fields[2].decode("ascii", errors="replace")
    return blobs


# git's blob id of an empty file, in a SHA-1 and in a SHA-256 repository
_EMPTY_BLOBS = ("e69de29bb2d1d6434b8b29ae775ad8c2e48c5391",
                "473a0f4c3be8a93681a267e3b1e9a7dcda1185436fe141f7749120a303721813")


def same_content_moves(
    tree: Path, base: str, target: str, deleted: set[str], added: set[str], outside: set[str] = frozenset(),
    untracked: set[str] = frozenset()
) -> tuple[list[dict], list[dict]]:
    """Two lists of {old_path, new_path}: each deleted file whose blob at
    base is the blob of exactly one added file at target, and no other
    deleted file's; and each whose blob no added file has but exactly one
    file of `outside`, and no file of `untracked` had, which are gone too
    (an empty file is never one of these).
    Raises RuntimeError when git cannot list either commit."""
    if not deleted or not (added or outside):
        return [], []
    by_blob: dict[str, tuple[list[str], list[str], list[str], list[str]]] = {}
    for path, blob in _blobs(tree, base, deleted | untracked).items():
        by_blob.setdefault(blob, ([], [], [], []))[3 if path in untracked else 0].append(path)
    for path, blob in _blobs(tree, target, added | outside).items():
        by_blob.setdefault(blob, ([], [], [], []))[2 if path in outside else 1].append(path)
    moved, left = [], []
    for blob, (old, new, out, others) in by_blob.items():
        if len(old) == len(new) == 1:
            moved.append({"old_path": old[0], "new_path": new[0]})
        elif len(old) == len(out) == 1 and not (new or others) and blob not in _EMPTY_BLOBS:
            left.append({"old_path": old[0], "new_path": out[0]})
    return sorted(moved, key=lambda move: move["new_path"]), sorted(left, key=lambda move: move["old_path"])


def _left_warning(left: list[dict]) -> str:
    said = ", ".join(f"{move['old_path']} to {move['new_path']}" for move in left[:10])
    more = f" and {len(left) - 10} more" if len(left) > 10 else ""
    one = len(left) == 1
    files = "1 file" if one else f"{len(left)} files"
    them, their, paths = ("it", "its", "path") if one else ("them", "their", "paths")
    warning = (f"moved-out-of-scope: {files} of this skill moved, unchanged, to where your skill brief's scope does "
               f"not reach: {said}{more}. This update does not follow {them}. To keep {their} exports, change that "
               f"scope so that it takes the new {paths} before an update writes; a --detect-only run shows this "
               "without writing")
    return warning.encode("utf-8", "replace").decode("utf-8")  # a path that is no UTF-8 would stop the result line


# --------------------------------------------------------------------------
# A local folder in a git repository (local mode, --skill-package)
# --------------------------------------------------------------------------


class Skill:
    """The skill whose local folder this run reads: its package, its metadata.json, its provenance map's path, the
    forge data folder and the project root."""

    def __init__(self, package: Path, provenance_map: Path, forge_data: Path, project_root: Path):
        self.package, self.provenance_map = package, provenance_map
        self.forge_data, self.project_root = forge_data, project_root
        try:
            # as Test Skill reads it: bytes can start with a byte order mark
            found = json.loads((package / "metadata.json").read_bytes())
        except (OSError, ValueError, RecursionError):
            found = None
        self.metadata = found if isinstance(found, dict) else None

    def is_local(self, source_root: Path) -> bool:
        """True for a skill built from a local folder, by the rule skf-source-tree.py `open` skips one with. False
        when metadata.json cannot be read: the run then goes by file times alone."""
        if self.metadata is None:
            return False
        repo = self.metadata.get("source_repo")
        found = _source_tree().classify(repo if isinstance(repo, str) else "", str(source_root))
        return found["skip_reason"] == "not-remote"


def _kind(rel: str) -> str:
    """A file's extension; for a name without one that name, and "." for each dotfile. pathlib's `suffix` of a name that
    ends in a dot is "." from Python 3.14 on, so it is not asked.

    >>> [_kind(p) for p in ("a/b.JSON", "LICENSE", "home/.bashrc", ".eslintrc.js", "Makefile.")]
    ['.json', 'license', '.', '.js', 'makefile.']
    """
    name = PurePosixPath(rel).name.lower()
    extension = os.path.splitext(name)[1]
    return extension if len(extension) > 1 else "." if name.startswith(".") else name


def holds_no_code(rel: str, made_from: set[str]) -> bool:
    """True for a document, a settings, data, lock or image file, unless its kind is in `made_from`, those of the files
    the map names. An unknown kind counts as code.

    >>> [holds_no_code(p, {".py"}) for p in ("docs/README.md", "LICENSE", ".gitignore", "b.py", "x.graphql")]
    [True, True, True, False, False]
    >>> holds_no_code("CMakeLists.txt", set()), holds_no_code("b.json", {".json"}), holds_no_code(".zshrc", {"."})
    (False, False, False)
    """
    name, kind = PurePosixPath(rel).name.lower(), _kind(rel)
    if name in CODE_NAMES or kind in made_from:
        return False
    return kind in NO_CODE_EXTENSIONS or name in NO_CODE_NAMES or kind == "."


def cited_files(package: Path) -> set[str]:
    """The source files the `[AST:]` and `[SRC:]` citations of the skill's Markdown name, with a line or without."""
    rules = _beside("skf-verify-provenance-completeness")
    names = {match[2] for path in rules.skill_markdown_files(package)
             for match in rules._FILE_CITATION_RE.finditer(path.read_text(encoding="utf-8", errors="replace"))}
    return {"/".join(parts) for name in names if (parts := rules._cited_parts(name.strip()))}


def committed_changes(source_root: Path, commit: object, head: str | None) -> set[str] | None:
    """The files below source_root that git lists as changed between `commit` and `head`, None when it cannot."""
    if head is None or not isinstance(commit, str) or not _COMMIT_RE.fullmatch(commit):
        return None
    listed = _beside("skf-verify-provenance-completeness")._commit_git(
        source_root, "diff", "--name-only", "-z", "--no-renames", "--no-ext-diff", "--relative", commit, head)
    return None if listed is None else set(filter(None, listed.decode("utf-8", "surrogateescape").split("\0")))


def _unlike_commit(source_root: Path, held: dict, commit: str, paths: set[str]) -> str | None:
    """Why the folder does not show that each of `paths` has the text `commit` holds, None when it does. `held` is what
    the commit holds. A path it holds no text of (inside a submodule or behind a link), or that is no file in it nor in
    the folder, says nothing. No filter of the user's runs: git is asked which files it rewrites, never to do so."""
    rules = _beside("skf-verify-provenance-completeness")
    differ = []
    for path in sorted(paths):
        parts = path.split("/")
        if any(held.get("/".join(parts[:end]), ("",))[0] in ("120000", "160000") for end in range(1, len(parts) + 1)):
            continue
        if path not in held:  # a cited one: commit_to_record has found each file of the map in the commit
            if os.path.isfile(source_root / path):
                return f"{path}, which the skill cites, is not in {commit[:8]}"
            continue
        try:
            data = (source_root / path).read_bytes()
        except OSError as exc:
            return f"{path} cannot be read ({exc.strerror})"
        if not rules._is_blob(data, held[path][1]):
            differ.append(path)
    rewritten = rules._rewritten_at_checkout(source_root, differ)
    if rewritten is None:
        return f"git cannot say whether it rewrites {differ[0]} at checkout"
    for path in differ:
        if path not in rewritten:
            return f"{path} has edits in the folder that {commit[:8]} does not hold"
    return f"git rewrites {differ[0]} at checkout, so an edit in it cannot be told" if differ else None


def _kept(found: dict, reason: str) -> dict:
    """The answer of commit_to_record when the recorded commit has to stay."""
    return {"from": found["pinned_commit"], "to": None, "reason": reason, "cited_changed": []}


def _why(exc: Exception) -> str:
    """One line for a failure of the git part, with a file's name and never its folder."""
    if isinstance(exc, OSError) and exc.filename:
        return f"{Path(os.fsdecode(exc.filename)).name}: {exc.strerror}"
    return f"{type(exc).__name__}: {(str(exc).splitlines() or [''])[0]}"


def commit_to_record(source_root: Path, skill: Skill, provenance: dict, found: dict,
                     listed: set[str] | None) -> dict | None:
    """What a run that finds no change does with the commit it read. `found` is the workspace check of the commit
    metadata.json records, and `listed` what committed_changes gave.

    None when Test Skill does not stop at the recorded commit: there is nothing to record. Otherwise {"from", "to",
    "reason", "cited_changed"}. `to` is the commit both files take when git shows that each file the map names is the
    same at both commits, and as the folder holds it; it is null when the recorded one has to stay, for `reason`.
    `cited_changed` names the files that only the skill's text cites and that differ."""
    if found["status"] != "overridden":
        return None
    rules, pin, head = _beside("skf-verify-provenance-completeness"), found["pinned_commit"], found["head_sha"]
    builder, metadata = _beside("skf-build-change-manifest"), skill.package / "metadata.json"

    def kept(reason: str) -> dict:
        return _kept(found, reason)

    folder = _beside("skf-source-root").resolve(skill.metadata.get("source_root"), skill.project_root)
    if not isinstance(folder, str) or not folder.strip():
        return kept("metadata.json records no source folder")
    if not _source_tree()._same_path(folder, source_root):
        return kept("metadata.json records another source folder than the one this run read")
    for path in (metadata, skill.provenance_map):
        try:
            builder.recorded_commit(path)
        except ValueError as exc:
            return kept(str(exc))
    before, after = (rules._files_of_commit(source_root, commit) if _COMMIT_RE.fullmatch(commit) else None
                     for commit in (pin, head))
    if listed is None or before is None or after is None:
        return kept(f"git cannot compare it with {head[:8]} in the source folder")
    if rules._commit_git(source_root, "merge-base", pin, head) is None:
        return kept(f"it shares no history with {head[:8]}")
    made_from = {"/".join(rules._cited_parts(name) or (name,))
                 for key in ("entries", "file_entries") for name in _source_files(provenance, key)}
    for path in sorted(made_from):
        if before.get(path) != after.get(path):
            return kept(f"{path}, which the skill is made from, is another one at {head[:8]}")
        if not (after.get(path) or ("",))[0].startswith("100"):  # git's mode of a file: no link, and no submodule
            return kept(f"git does not hold the text of {path}, which the skill is made from")
    cited = cited_files(skill.package)
    unlike = _unlike_commit(source_root, after, head, made_from | cited)
    if unlike:
        return kept(unlike)
    for path in (metadata, skill.provenance_map):
        if path.is_symlink() or path.stat().st_nlink > 1:
            return kept(f"{path.name} is a symbolic or hard link")
        if not os.access(path, os.W_OK):
            return kept(f"{path.name} is read-only")
    stacks, unread = builder._stacks_recording(skill.forge_data, hashlib.sha256(metadata.read_bytes()).hexdigest())
    if stacks or unread:
        return kept(f"a compose-mode stack records the hash of this metadata.json ({', '.join(stacks)})" if stacks else
                    f"a provenance map that may be a compose-mode stack's cannot be read ({', '.join(unread)})")
    return {"from": pin, "to": head, "reason": None, "cited_changed": sorted(
        path for path in cited if before.get(path) != after.get(path))}


# --------------------------------------------------------------------------
# Classify
# --------------------------------------------------------------------------


def _changed_rows(data: object, path: Path) -> tuple[dict[str, str], str, str]:
    """({path: status}, base, target) of a changed-files.json."""
    norm = _resolver().normalize_rel_path
    if not isinstance(data, dict) or not isinstance(data.get("files"), list):
        raise ValueError(f"changed-files file at {path} has no files[] list")
    rows = {}
    for row in data["files"]:
        if isinstance(row, dict) and row.get("status") in ("A", "M", "D") and isinstance(row.get("path"), str):
            rows[norm(row["path"])] = row["status"]
    base, target = data.get("base"), data.get("target")
    return rows, base if isinstance(base, str) else "", target if isinstance(target, str) else ""


def classify(
    source_root: Path,
    provenance: dict | None,
    brief: dict,
    *,
    tree_status: str = "",
    diff_status: str = "",
    changed: object = None,
    changed_path: Path | None = None,
    excludes: list[str] | None = None,
    languages: list[str] | None = None,
    skill: Skill | None = None,
) -> dict:
    """Run Category A. See the module docstring for the output shape.

    provenance is None in full mode, and brief {} for a skill without one.
    changed is the parsed changed-files.json in diff mode (None otherwise).
    skill is what --skill-package names; only local mode reads it.
    Raises ValueError for a full mode with nothing to scope the walk by.
    """
    resolver = _resolver()
    norm = resolver.normalize_rel_path
    left_out = {norm(p) for p in excludes or [] if isinstance(p, str) and p.strip()}
    tracked = _source_files(provenance or {}, "entries") - left_out
    named = tracked | _source_files(provenance or {}, "file_entries")
    includes, scope_excludes, _ = resolver.extract_scope(brief)
    includes = [norm(p) for p in includes]
    scope_excludes = [norm(p) for p in scope_excludes]
    spoken, unknown_languages = language_extensions(languages or [])
    extensions = {PurePosixPath(p).suffix for p in tracked if PurePosixPath(p).suffix} | spoken
    promoted = promoted_globs(brief, tracked)

    def unnamed(rel: str) -> bool:
        return rel not in named and rel not in left_out and not _vendored(rel)

    def candidate(rel: str) -> bool:
        """An unnamed, in-scope file: ADDED when it changed, MODIFIED in full mode."""
        return unnamed(rel) and _in_scope(rel, includes, scope_excludes, extensions)

    def is_promoted(rel: str) -> bool:
        return any(resolver.glob_match(rel, glob) for glob in promoted)

    def present(rel: str) -> bool:
        return (source_root / rel).is_file()

    warnings: list[str] = [
        f"unknown-language: no source file extension is known for {value!r}" for value in unknown_languages
    ]
    moved: list[dict] = []
    modified: set[str] = set()
    added: set[str] = set()
    deleted: set[str] = set()
    baseline, baseline_source = None, None
    record = None

    if provenance is None:
        mode = "full"
        if not includes and not extensions:
            raise ValueError(
                "nothing scopes the walk without a provenance map: give a --brief whose scope.include "
                "names the source files, or the skill's --language"
            )
        modified.update(rel for rel, _ in walk_source(source_root) if candidate(rel))
    elif diff_status == "ok" or (not diff_status and changed is not None):
        mode = "diff"
        rows, base, target = _changed_rows(changed, changed_path or Path("changed-files.json"))
        for rel in tracked:
            status = rows.get(rel)
            if status == "D" or not present(rel):
                deleted.add(rel)
            elif status in ("A", "M"):
                modified.add(rel)
        for rel, status in rows.items():
            if status in ("A", "M") and candidate(rel) and present(rel):
                added.add(rel)
        if promoted:
            added.update(rel for rel, _ in walk_source(source_root) if candidate(rel) and is_promoted(rel))
        gone = {rel for rel in deleted if rows.get(rel) == "D"}
        new = {rel for rel in added if rows.get(rel) == "A"}
        outside = {rel for rel, status in rows.items() if status == "A" and unnamed(rel) and not candidate(rel)} \
            if gone and (includes or scope_excludes) else set()
        lost = {rel for rel, status in rows.items() if status == "D"} - gone
        left: list[dict] = []
        if gone and (new or outside):
            try:
                if not (base and target):
                    raise RuntimeError("the changed-files list names no base or target commit")
                moved, left = same_content_moves(source_root, base, target, gone, new, outside, lost)
            except RuntimeError as exc:
                warnings.append(f"moved-check-skipped: {exc}")
        if left:
            warnings.append(_left_warning(left))
        for move in moved:
            deleted.discard(move["old_path"])
            added.discard(move["new_path"])
    elif tree_status in _TREE_STATUSES:
        mode = "tree-without-diff"
        for rel in tracked:
            (modified if present(rel) else deleted).add(rel)
        added.update(rel for rel, _ in walk_source(source_root) if candidate(rel))
        commit = provenance.get("source_commit")
        commit = commit.strip() if isinstance(commit, str) and commit.strip() else "the skill's commit"
        warnings.append(
            f"file-diff-unavailable: {commit} could not be read, so every tracked file was re-checked"
        )
    else:
        mode = "local"
        baseline, baseline_source = baseline_time(provenance)
        since = baseline.timestamp() if baseline is not None else None
        found, listed = None, None
        try:
            if skill is not None and _source_tree()._resolve_outside_cwd("git") and skill.is_local(source_root):
                drift = _beside("skf-check-workspace-drift")
                pin, ref = drift.recorded_pin(skill.metadata, str(source_root))
                found = drift.check(source_root, pinned_commit=pin, source_ref=ref, allow_drift=True)
                listed = committed_changes(source_root, provenance.get("source_commit"), found["head_sha"])
        except Exception as exc:  # noqa: BLE001 - a helper that is missing, older or broken never stops an update
            warnings.append(f"git-changes-not-read: what git lists as changed in the folder could not be read "
                            f"({_why(exc)}), so each file's modification time alone decided")

        def touched(rel: str, path: Path) -> bool:
            if since is None or rel in (listed or ()):
                return True
            try:
                return path.stat().st_mtime >= since
            except OSError:
                return True

        for rel in tracked:
            path = source_root / rel
            if not path.is_file():
                deleted.add(rel)
            elif touched(rel, path):
                modified.add(rel)
        added.update(
            rel for rel, path in walk_source(source_root)
            if candidate(rel) and (touched(rel, path) or is_promoted(rel))
        )
        kinds = {_kind(rel) for rel in named} if found is not None else set()
        if found is not None and not modified and not deleted and all(
                holds_no_code(rel, kinds) and not is_promoted(rel) for rel in added):
            try:
                cited = added and added & cited_files(skill.package)
                record = None if cited else commit_to_record(source_root, skill, provenance, found, listed)
            except Exception as exc:  # noqa: BLE001 - as above: every added file then counts, and the commit stays
                cited, record = added, _kept(found, f"whether it can move could not be checked ({_why(exc)})")
            if not cited and (record is None or record["to"]):
                manifests = sorted(rel for rel in added if PurePosixPath(rel).name in PACKAGE_MANIFESTS)
                if manifests:
                    warnings.append(
                        f"package-manifest-not-counted: {', '.join(manifests)} changed. It holds no code and the skill "
                        "does not cite it, so it is not counted as a change: run Audit Skill when it changed the "
                        "version or what the package exports")
                added = set()
        if baseline is None:
            warnings.append(
                "no-baseline-time: the provenance map records no usable generated_at or "
                "last_update, so every tracked file was re-checked and every in-scope file "
                "it does not name was listed as added"
            )

    unchanged = len(tracked - modified - deleted - {m["old_path"] for m in moved})
    return {
        "status": "ok",
        "mode": mode,
        "category_a": {
            "modified": sorted(modified),
            "added": sorted(added),
            "deleted": sorted(deleted),
        },
        "moved_files": moved,
        "summary": {
            "tracked": len(tracked),
            "modified": len(modified),
            "added": len(added),
            "deleted": len(deleted),
            "moved": len(moved),
            "unchanged": unchanged,
        },
        "baseline_time": baseline.strftime("%Y-%m-%dT%H:%M:%SZ") if baseline is not None else None,
        "baseline_source": baseline_source,
        **({"record_commit": record} if skill is not None else {}),
        "warnings": warnings,
    }


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def write_lists(result: dict, folder: Path) -> None:
    """--lists-dir: modified-files.json and extract-files.json. Raises
    ValueError when a list cannot be written."""
    category_a = result["category_a"]
    extract = set(category_a["modified"]) | set(category_a["added"])
    extract.update(move["new_path"] for move in result["moved_files"])
    for name, paths in (("modified-files.json", category_a["modified"]), ("extract-files.json", sorted(extract))):
        try:
            (folder / name).write_text(json.dumps(paths, indent=2) + "\n", encoding="utf-8")
        except OSError as exc:
            raise ValueError(f"cannot write {name} in {folder}: {exc}") from exc


def _cmd_classify(args: argparse.Namespace) -> int:
    source_root = Path(args.source_root)
    if not source_root.is_dir():
        print(f"error: source-root not a directory: {source_root}", file=sys.stderr)
        return 1
    for label, value in (("provenance map", args.provenance_map), ("brief", args.brief)):
        if value is not None and not Path(value).is_file():
            print(f"error: {label} not found: {value}", file=sys.stderr)
            return 1
    tree_status = _given(args.tree_status).lower()
    diff_status = _given(args.diff_status).lower()
    changed_files = _given(args.changed_files)
    if args.skill_package is not None and args.forge_data_folder is None:
        print("error: --skill-package needs --forge-data-folder", file=sys.stderr)
        return 1
    if diff_status == "ok" and not changed_files and args.provenance_map is not None:
        print("error: --diff-status ok needs --changed-files", file=sys.stderr)
        return 1
    try:
        excludes = list(args.exclude or [])
        if args.exclude_file is not None:
            try:
                listed = Path(args.exclude_file).read_text(encoding="utf-8-sig")
            except (OSError, UnicodeDecodeError) as exc:
                raise ValueError(f"cannot read --exclude-file {args.exclude_file}: {exc}") from exc
            excludes += [line.strip() for line in listed.split("\n") if line.strip()]
        provenance = None
        if args.provenance_map is not None:
            provenance = _read_json(Path(args.provenance_map), "provenance map")
            if not isinstance(provenance, dict):
                raise ValueError(f"provenance map at {args.provenance_map} must be a JSON object")
        brief = _resolver().load_brief(Path(args.brief)) if args.brief is not None else {}
        changed = None
        if provenance is not None and changed_files and diff_status in ("ok", ""):
            changed = _read_json(Path(changed_files), "changed-files list")
        skill = None
        if args.skill_package is not None and provenance is not None:
            skill = Skill(Path(args.skill_package), Path(args.provenance_map), Path(args.forge_data_folder),
                          Path(args.project_root))
        result = classify(
            source_root,
            provenance,
            brief,
            tree_status=tree_status,
            diff_status=diff_status,
            changed=changed,
            changed_path=Path(changed_files) if changed_files else None,
            excludes=excludes,
            languages=args.language or [],
            skill=skill,
        )
        if args.lists_dir is not None:
            write_lists(result, Path(args.lists_dir))
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0


def _build_parser() -> argparse.ArgumentParser:
    # --help (and classify --help) print the module docstring: the modes,
    # their MODIFIED, ADDED and DELETED rules and the output a step cites.
    parser = argparse.ArgumentParser(
        prog="skf-classify-changed-files",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser(
        "classify",
        help="classify the file-level changes",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--source-root", required=True, help="path to the source tree the run reads")
    p.add_argument("--provenance-map", help="path to provenance-map.json (none: full mode)")
    p.add_argument("--brief", help="path to skill-brief.yaml (none: an empty scope)")
    p.add_argument(
        "--language",
        action="append",
        metavar="LANG",
        help="the skill's language, whose extensions an empty scope.include takes (repeatable)",
    )
    p.add_argument("--tree-status", help="skf-source-tree.py status (ready, offline, ...)")
    p.add_argument("--diff-status", help="skf-source-tree.py diff_status (ok or unavailable)")
    p.add_argument("--changed-files", help="path to skf-source-tree.py's changed-files.json")
    p.add_argument(
        "--exclude",
        action="append",
        metavar="PATH",
        help="a path to leave out entirely (repeatable)",
    )
    p.add_argument(
        "--exclude-file",
        metavar="FILE",
        help="more paths to leave out entirely, one per line",
    )
    p.add_argument("--skill-package", metavar="DIR",
                   help="the skill's folder, with its metadata.json: a local folder is then read with git too")
    p.add_argument("--forge-data-folder", metavar="DIR",
                   help="the folder of every skill's provenance map, which --skill-package needs")
    p.add_argument("--project-root", metavar="DIR", default=".",
                   help="the folder a relative source_root is recorded from (default: the current folder)")
    p.add_argument(
        "--lists-dir",
        metavar="DIR",
        help="write modified-files.json and extract-files.json into this folder",
    )
    p.set_defaults(func=_cmd_classify)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
