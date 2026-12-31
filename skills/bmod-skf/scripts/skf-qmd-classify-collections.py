# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml"]
# ///
"""SKF QMD Classify Collections: Set arithmetic over QMD collection names.

Replaces the prose-driven classification logic in `skills/skf-init-forge/references/
auto-index.md` §2 with one Python invocation. Compares the live
QMD collections (from `qmd collection list`) against the forge registry
(`qmd_collections` array in forge-tier.yaml) and classifies each name as
Healthy / Empty / Orphaned / Stale, applying the forge-namespace suffix
filter added in PR #244 to silently exclude collections owned by unrelated
tools sharing the QMD daemon.

Classification rules (per step 3 §2):

  Healthy:  name in {forge-suffix-matched live} AND in registry, with a
              file count other than 0 and no pending mark left standing
              (below). No action needed. A collection whose count the
              listing does not give (a bare-name listing from an older
              qmd, or a block with no `Files:` line) stays healthy unless
              it is marked pending.
  Empty:    name in {forge-suffix-matched live} AND in registry, whose
              block of `qmd collection list` reads `Files: 0`: QMD lists
              no file for it, so searches return nothing. Reported,
              never removed: it stays in live_names, so no registry
              cleanup prunes it. Its folder tells why it holds none:
              `qmd collection show <name>` (run for an empty name only)
              gives its Path (`empty_paths`), a Path that is no
              directory is listed under `empty_folder_missing`, and one
              outside --project-root, or in a git worktree nested in it,
              under `empty_outside_project` (another project's folder or
              another checkout's: QMD's index is shared). A name
              qmd cannot show has no Path and is in neither list.
  Pending:  name in {forge-suffix-matched live} AND in registry, whose
              registry entry holds `status: "pending"` (exactly that
              string): the mark Brief Skill or Create Skill writes
              when its embed check fails (verify-collection finds no
              file QMD lists for its collection or cannot run, its `qmd
              embed` skipped or did not confirm it finished, or, for
              Brief Skill, QMD lists the collection with no count). The counts
              of the same one `qmd collection list` split the marked
              names. A count above 0 shows the files, not the vectors
              (`qmd collection add` sets it before any is built), so for
              each such name classify runs `qmd embed -c <name>` itself:
              when that embed confirms it finished (skf-qmd-portfolio-
              similarity.py's embed_state reads its stdout), the name
              goes to `pending_cleared` (healthy, and clean-stale
              --clear-pending-from drops its mark); when it skips, fails
              or confirms nothing, the name stays in `pending`. The
              embeds run one after another within EMBED_BUDGET_SEC in
              all: a name the budget leaves no time for gets no embed,
              stays in `pending`, and is also listed in
              `pending_unembedded`, so the step can say so. A count
              of 0 or none also leaves it in `pending` (not healthy; a
              marked name with `Files: 0` is also empty, and step 4
              reports it as empty alone), with no embed run. Both lists
              keep the sorted order of the registered names, as does
              `pending_unembedded`. With
              --live-names (no counts, and no qmd call) every marked name
              is pending. A marked stale entry is stale, in neither list.
  Orphaned: name in {forge-suffix-matched live}, NOT in registry, and
              `qmd collection show <name>` reports a Path inside
              --project-root and in no git worktree nested in it.
              Offered for removal in step 3 §3.
  Stale:    name in registry but NOT in {all live}. Registry entry
              should be removed.
  Foreign:  name in live that does NOT match a forge suffix, or a
              forge-suffixed name missing from the registry whose Path
              lies outside --project-root or in a git worktree nested
              in it (or that qmd cannot show).
              Silently excluded from every classification: never
              displayed, never proposed for removal. Reported as a count
              for telemetry only.

QMD's index is shared by every project on the machine, and every SKF
project names its collections with the same suffixes, so a suffix alone
cannot tell this project's orphan from another project's healthy
collection. SKF adds each collection from a folder inside its project
(the forge data folder, the skills folder or `_bmad-output/`), so the
collection's Path names its owner. A Path that resolves outside the
project root, or none at all, never makes a collection removable here.

Forge suffixes (the only suffixes a forge-managed collection can have,
set by producers `skf-brief-skill` and `skf-create-skill` per
skills/bmod-skf/scripts/knowledge/qmd-registry.md § Collection Types):

  -brief, -temporal, -docs, -extraction

Subcommands:

  classify        Classify the live collections against the registry.

    --registry-from-yaml <path>
                  Path to forge-tier.yaml. The script reads the file's
                  `qmd_collections` array and extracts the `name` field
                  from each entry, and the names whose entry holds
                  `status: "pending"` (the marked names Pending splits).
                  Missing file or missing array → empty registry, which
                  is a valid first-run state.

    --project-root <path>
                  The project whose orphans may be offered for removal.
                  An empty collection whose Path lies outside it, or in a
                  git worktree nested in it, is listed under
                  `empty_outside_project`.

    --live-names  Comma-separated list of collection names currently
                  in QMD. If omitted, the script invokes `qmd collection
                  list` itself. Empty string → no live collections, which
                  is a valid first-run state. `--live-names` carries no
                  counts, so with it no collection is empty, no
                  registered name is shown and every marked name is
                  pending.

  remove-orphans  Remove the orphans a classification found.

    --classification-from <path>
                  The classify output step 3 staged (`qmd-classify.json`);
                  its `orphaned` list names the collections to remove.

    --project-root <path>
                  Each collection's Path is read again with `qmd
                  collection show` just before `qmd collection remove`
                  runs, and a collection whose Path no longer lies inside
                  this root, or lies in a git worktree nested in it, is
                  not removed (it is listed under `failed`).

Output of classify (single JSON document on stdout):

  {
    "status": "ok",
    "version": "v1",
    "live_names":       ["bar-extraction", "foo-brief", "memory-root-1"],
    "healthy":          ["foo-brief", "foo-extraction"],
    "empty":            ["foo-docs", "foo-temporal", "qux-brief"],
    "empty_paths":      {"foo-docs": "/abs/project/forge-data/foo",
                         "foo-temporal": "/abs/project/_bmad-output/foo-temporal",
                         "qux-brief": "/abs/other/forge-data/qux"},
    "empty_folder_missing":  ["foo-temporal"],
    "empty_outside_project": ["qux-brief"],
    "pending":          ["qux-brief"],
    "pending_cleared":  ["foo-brief"],
    "pending_unembedded": [],
    "orphaned":         ["bar-extraction"],
    "orphaned_paths":   {"bar-extraction": "/abs/project/skills/bar"},
    "stale":            ["baz-docs"],
    "foreign_filtered_count": 4,
    "foreign_filtered_sample": ["memory-root-1", "sessions-2"]
  }

Output of remove-orphans (single JSON document on stdout):

  {
    "status": "ok",
    "version": "v1",
    "removed": ["bar-extraction"],
    "failed":  ["old-docs"],
    "errors":  {"old-docs": "its Path no longer lies inside the project root"}
  }

A collection that could not be removed is a hygiene note, not an error:
remove-orphans exits 0 whatever it removed.

`foreign_filtered_sample` is capped at 5 names (telemetry; the full list
is never useful: if it were forge-relevant it would have a forge suffix
and a Path inside the project).

CLI: invoke via `uv run` so the PEP 723 PyYAML dependency declared
above is auto-resolved on first call and cached. `docs/getting-started.md`
documents uv as the runtime prerequisite for exactly this. Bare
`python3` will fail with `ModuleNotFoundError: No module named 'yaml'`
on a fresh interpreter:

  uv run skf-qmd-classify-collections.py classify \\
      --registry-from-yaml /path/forge-tier.yaml --project-root /path/project
  uv run skf-qmd-classify-collections.py remove-orphans \\
      --classification-from /run/qmd-classify.json --project-root /path/project

Exit codes:
  0 success
  1 user error (bad args, malformed registry or classification file)
  2 internal error (qmd collection list failed)

A `qmd embed -c <name>` that classify runs for a marked name may take up to
EMBED_TIMEOUT_SEC, and all of them together up to EMBED_BUDGET_SEC; one
that cannot run, fails or times out leaves the mark. Each runs in its own
process group (a POSIX session; a process group on Windows), so a time
limit stops qmd and the CLI its launcher started, which would otherwise
keep loading the model and hold qmd's embed lock past setup. Ctrl-C or a
SIGTERM (which classify turns into SystemExit) stops that tree as well.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shutil
import signal
import sys
import time
from pathlib import Path

import yaml

# The embed check loads skf-qmd-portfolio-similarity.py beside this script:
# leave no __pycache__ in the user's _bmad/skf/scripts/.
sys.dont_write_bytecode = True


FORGE_SUFFIXES = ("-brief", "-temporal", "-docs", "-extraction")
FOREIGN_SAMPLE_CAP = 5
# A brief collection holds one file; the wait covers loading the embedding model.
EMBED_TIMEOUT_SEC = 300
# Every re-embed of one classify together: it stays inside the 10-minute
# foreground call auto-index.md makes, with the listing and the shows.
EMBED_BUDGET_SEC = 480

# Header line emitted by newer qmd builds, e.g. "Collections (56):".
_QMD_HEADER_RE = re.compile(r"^Collections \(\d+\):\s*$")

# Empty-state message from `qmd collection list`, e.g.
# "No collections found. Run 'qmd collection add .' to create one."
_QMD_EMPTY_STATE_PREFIX = "No collections found"

# The file count line of a collection's block, e.g. "  Files:    9" or
# "  Files:    0 (updated never)"; `\b` also reads the `qmd status` form.
_QMD_FILES_RE = re.compile(r"^\s+Files:\s*(\d+)\b")


def _die(code: int, message: str) -> None:
    print(json.dumps({"status": "error", "message": message}), file=sys.stderr)
    sys.exit(code)


def _ok(payload: dict) -> None:
    payload.setdefault("status", "ok")
    payload.setdefault("version", "v1")
    print(json.dumps(payload))


def is_forge_owned(name: str) -> bool:
    """True if `name` ends with one of the forge suffixes."""
    return any(name.endswith(suffix) for suffix in FORGE_SUFFIXES)


def parse_live_names(raw: str) -> list[str]:
    """Comma-separated → de-duplicated list, preserving first-occurrence order.

    Collection names from `qmd collection list` are user-facing strings;
    we trust them as-is rather than imposing additional validation.
    """
    seen = set()
    out: list[str] = []
    for token in raw.split(","):
        name = token.strip()
        if not name:
            continue
        if name in seen:
            continue
        seen.add(name)
        out.append(name)
    return out


def load_registry_names(path: Path, status: str | None = None) -> list[str]:
    """Read forge-tier.yaml and extract `name` from each qmd_collections entry.

    Missing file → empty list (valid first-run state). Malformed file
    (parse error, wrong top-level type) → exit 1 with an actionable
    message. Entries without a `name` field are skipped silently: the
    forge-tier-rw.py contract guarantees `name` is always present, but
    a hand-edited file might violate it; classify what we can.

    With `status`, only the names whose entry's `status` is exactly that
    string: status="pending" gives the collections Brief Skill or
    Create Skill marked when its embed check failed. Without it every name, whatever its
    entry's `status`.
    """
    if not path.exists():
        return []
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        _die(1, f"failed to parse {path}: {e}")
    if data is None:
        return []
    if not isinstance(data, dict):
        _die(1, f"expected mapping at top of {path}, got {type(data).__name__}")
    entries = data.get("qmd_collections", []) or []
    if not isinstance(entries, list):
        _die(1, f"qmd_collections in {path} is not a list (got {type(entries).__name__})")
    names: list[str] = []
    for entry in entries:
        if not (isinstance(entry, dict) and isinstance(entry.get("name"), str)):
            continue
        if status is None or (isinstance(entry.get("status"), str) and entry["status"] == status):
            names.append(entry["name"])
    return names


def is_inside(path: str | None, root) -> bool:
    """True when `path` resolves to `root` or a folder below it.

    Both sides go through realpath and normcase, so a symlinked project
    root or a Windows drive letter in another case still matches. A path
    on another drive, or none at all, is never inside.
    """
    if not path or not root:
        return False
    try:
        target = os.path.normcase(os.path.realpath(path))
        base = os.path.normcase(os.path.realpath(str(root)))
        return os.path.commonpath([target, base]) == base
    except (OSError, ValueError):
        return False


def classify(live: list[str], registry: list[str], project_root=None,
             paths: dict | None = None, files: dict | None = None,
             pending: list[str] | None = None, embedded: dict | None = None) -> dict:
    """Pure function: classify live vs registry into healthy/empty/pending/orphaned/stale/foreign.

    With `project_root`, a forge-suffixed live name missing from the
    registry is orphaned only when `paths` maps it to a Path inside that
    root; the rest count as foreign. Without it every such name is
    orphaned: only a caller that already knows they all belong to this
    project may leave it out (the CLI always passes it).

    `files` maps a live name to the `Files:` count its listing block gives
    (parse_collection_file_counts). A registered name it maps to 0 is
    empty; one it maps to None, or does not hold, stays healthy unless
    `pending` marks it (below).

    `paths` also maps each empty name to the Path `qmd collection show`
    gave it. `empty_paths` holds the empty names with a Path,
    `empty_folder_missing` those whose Path is no directory, and
    `empty_outside_project` those whose Path is not this checkout's (_is_ours;
    [] without `project_root`), each in `empty` order. A name with no Path is in
    none of the three.

    `pending` names the registry entries whose `status` is "pending"
    (load_registry_names(path, status="pending")). Each registered one
    goes to `pending_cleared` when `files` maps it to a count above 0 and
    `embedded` maps it to True (the CLI's re-embed confirmed it), and is
    healthy; else to `pending`, and is not healthy (one with a count of 0
    is empty too). Without `embedded` (None) a count above 0 alone clears
    it. A pending name `embedded` maps to None (the budget left no time
    for its embed) is also in `pending_unembedded`. The lists keep the
    order of the registered names; a marked name that is not registered
    is in none.

    Returns the classification payload (without status/version envelope).
    """
    paths = paths or {}
    files = files or {}
    marked = set(pending or [])
    forge_live = [n for n in live if is_forge_owned(n)]
    foreign_live = [n for n in live if not is_forge_owned(n)]

    forge_live_set = set(forge_live)
    registry_set = set(registry)
    all_live_set = set(live)

    registered = sorted(forge_live_set & registry_set)
    # QMD lists no file for an empty collection, so it answers no search;
    # it is still live, so it stays in live_names and no cleanup prunes it.
    empty = [n for n in registered if files.get(n) == 0]
    # The pending mark clears once QMD lists files for the collection and,
    # when the CLI re-embedded it, that embed confirmed it finished; a count
    # of 0, or none, cannot show that its files are indexed.
    pending_cleared = [n for n in registered
                       if n in marked and isinstance(files.get(n), int) and files[n] > 0
                       and (embedded is None or embedded.get(n) is True)]
    still_pending = [n for n in registered if n in marked and n not in pending_cleared]
    unembedded = [n for n in still_pending if embedded is not None and n in embedded and embedded[n] is None]
    healthy = [n for n in registered if files.get(n) != 0 and n not in still_pending]
    # Its folder says why: re-indexing cannot refill a folder that is gone,
    # and a folder outside this checkout belongs to another project or checkout.
    empty_paths = {n: paths[n] for n in empty if paths.get(n)}
    folder_missing = [n for n, path in empty_paths.items() if not os.path.isdir(path)]
    outside_project = ([] if project_root is None
                       else [n for n, path in empty_paths.items() if not _is_ours(path, project_root)])
    candidates = sorted(forge_live_set - registry_set)
    if project_root is None:
        orphaned = candidates
    else:
        orphaned = [n for n in candidates if _is_ours(paths.get(n), project_root)]
        # Another project's collection, or one qmd could not show, is no
        # orphan of this one: it counts the way a name with no forge suffix does.
        foreign_live += [n for n in candidates if n not in orphaned]
    # Stale uses the full live set, NOT just the forge-filtered set, so a
    # registry entry whose name happens to match a non-forge live collection
    # would still count as stale. Registry entries always have forge suffixes
    # by convention, so this distinction matters only on hand-edited files.
    stale = sorted(registry_set - all_live_set)

    return {
        "live_names": sorted(all_live_set),
        "healthy": healthy,
        "empty": empty,
        "empty_paths": empty_paths,
        "empty_folder_missing": folder_missing,
        "empty_outside_project": outside_project,
        "pending": still_pending,
        "pending_cleared": pending_cleared,
        "pending_unembedded": unembedded,
        "orphaned": orphaned,
        "orphaned_paths": {n: paths[n] for n in orphaned if paths.get(n)},
        "stale": stale,
        "foreign_filtered_count": len(foreign_live),
        "foreign_filtered_sample": foreign_live[:FOREIGN_SAMPLE_CAP],
    }


def parse_collection_list_output(raw: str) -> list[str]:
    """Extract collection names from `qmd collection list` stdout.

    qmd's output format varies by version. Newer builds print a
    `Collections (N):` header, a blank line between entries, each entry as
    `<name> (qmd://<name>/)`, and indented metadata lines (`  Pattern:`,
    `  Files:`). Older builds print one bare name per line. Both layouts are
    handled: skip blank lines, the header, and indented metadata, then take
    the first whitespace-delimited token of each remaining line; that strips
    the trailing ` (qmd://name/)` URI and is a no-op for the bare-name form.
    Without this, suffixed entries fail the `is_forge_owned` suffix check and
    every forge collection is mis-classified as foreign.

    The empty-state message ("No collections found. …") is recognized before
    per-line tokenizing: it would otherwise parse as a collection named "No".
    """
    if raw.lstrip().startswith(_QMD_EMPTY_STATE_PREFIX):
        return []
    names: list[str] = []
    for line in raw.splitlines():
        if not line.strip():
            continue
        if line[0].isspace():  # indented per-collection metadata
            continue
        if _QMD_HEADER_RE.match(line):
            continue
        names.append(line.split()[0])
    return names


def parse_collection_file_counts(raw: str) -> dict[str, int | None]:
    """Collection name -> the `Files:` count its block of `qmd collection list` stdout gives.

    Each line at the left margin goes through parse_collection_list_output,
    so the header, the empty-state message and the ` (qmd://<name>/)` URI
    read as they do there; an indented `Files:` line below a name sets its
    count. A name whose block gives no count (a bare-name listing from an
    older qmd, or a block with no `Files:` line) maps to None: its count is
    unknown, not 0.
    """
    counts: dict[str, int | None] = {}
    current = None
    for line in raw.splitlines():
        if not line.strip():
            continue
        if not line[0].isspace():
            names = parse_collection_list_output(line)
            current = names[0] if names else None
            if current is not None:
                counts.setdefault(current, None)
            continue
        match = _QMD_FILES_RE.match(line)
        if match and current is not None:
            counts[current] = int(match.group(1))
    return counts


def _resolve_outside_cwd(command: str) -> str | None:
    """shutil.which with a CWD-shim guard. Returns the resolved path or None.

    shutil.which on Windows searches the current directory ahead of PATH,
    and CWD here is the repo under analysis; a bare-name lookup resolving
    into CWD would execute a repo-planted shim (e.g. qmd.cmd). Such a
    resolution is treated as not-found. Explicit paths supplied by callers
    (containing a separator) are honored as-is. Keep identical to the
    sibling guards in skf-detect-tools.py,
    skf-merge-ccc-exclusions.py, skf-ccc-git-hygiene.py,
    skf-source-tree.py, skf-tessl-review.py and
    skf-verify-provenance-completeness.py.
    """
    resolved = shutil.which(command)
    if resolved is None:
        return None
    if os.sep in command or (os.altsep and os.altsep in command):
        return resolved
    resolved_dir = os.path.dirname(resolved)
    if resolved_dir:
        cwd = os.path.normcase(os.path.abspath(os.getcwd()))
        if os.path.normcase(os.path.abspath(resolved_dir)) == cwd:
            return None
    return resolved


def _run_qmd(*args: str, timeout: float = 30, kill_tree: bool = False) -> tuple[int | None, str, str]:
    """Run `qmd <args>`; return (exit code, stdout, stderr), exit code None when it could not run or timed out.

    With kill_tree the call runs through skf-qmd-portfolio-similarity.py's
    _run: its own process group, output to temporary files, and a time
    limit that kills the whole tree, so a launcher's CLI child (the one
    that loads the model) neither survives it nor holds a pipe open."""
    import subprocess
    # Resolve before spawning: on Windows qmd ships from npm as a .CMD
    # shim, which a bare-name subprocess.run cannot launch (WinError 2).
    qmd = _resolve_outside_cwd("qmd")
    if qmd is None:
        return None, "", "qmd not found on PATH"
    if kill_tree:
        try:
            code, out, err = _portfolio()._run([qmd, *args], timeout)
        except OSError as e:
            return None, "", f"qmd {' '.join(args[:2])} failed: {e}"
        return code, out, err if code is not None else f"qmd {' '.join(args[:2])} timed out after {timeout:g}s"
    try:
        # qmd emits UTF-8; a locale-default decode (cp1252 on Windows)
        # mojibakes names or raises UnicodeDecodeError on unmapped bytes.
        result = subprocess.run(
            [qmd, *args],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired) as e:
        return None, "", f"qmd {' '.join(args[:2])} failed: {e}"
    return result.returncode, result.stdout or "", result.stderr or ""


def fetch_live_collections_from_qmd() -> tuple[list[str], dict[str, int | None], str | None]:
    """Invoke `qmd collection list` once and return (names, file counts, error).

    Owns the CLI parsing so callers (and prompts) don't reinvent it.
    Empty stdout / non-zero exit → ([], {}, error_message). The classifier's
    same-process invocation here is the single source of truth for what
    counts as a "live collection name" and how many files each one holds.
    """
    code, out, err = _run_qmd("collection", "list")
    if code is None:
        return [], {}, err
    if code != 0:
        return [], {}, f"qmd collection list exited {code}: {err.strip() or '<no stderr>'}"
    return parse_collection_list_output(out), parse_collection_file_counts(out), None


def reembed(name: str, timeout: float | None = None) -> bool:
    """Run `qmd embed -c <name>`: True only when it exits 0 and its stdout confirms it finished
    (skf-qmd-portfolio-similarity.py's embed_state), so a skipped, failed or timed-out embed leaves the mark.
    A time limit (EMBED_TIMEOUT_SEC without one) kills qmd's whole process tree."""
    code, out, _err = _run_qmd("embed", "-c", name, timeout=EMBED_TIMEOUT_SEC if timeout is None else timeout,
                               kill_tree=True)
    return code == 0 and _portfolio().embed_state(out) is True


def reembed_all(names: list[str], budget: float | None = None, clock=time.monotonic) -> dict[str, bool | None]:
    """reembed() each name in turn, each within EMBED_TIMEOUT_SEC and what is left of `budget`
    (EMBED_BUDGET_SEC without one): a name reached once less than a second of it is left gets no embed and
    maps to None."""
    deadline = clock() + (EMBED_BUDGET_SEC if budget is None else budget)
    embedded: dict[str, bool | None] = {}
    for name in names:
        left = deadline - clock()
        embedded[name] = reembed(name, min(EMBED_TIMEOUT_SEC, left)) if left >= 1 else None
    return embedded


def _portfolio():
    """skf-qmd-portfolio-similarity.py, the reader of `qmd embed` output that the
    embed checks of Brief Skill and Create Skill use, and of a folder's worktree."""
    path = Path(__file__).resolve().parent / "skf-qmd-portfolio-similarity.py"
    spec = importlib.util.spec_from_file_location("skf_qmd_portfolio_similarity", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _is_ours(path: str | None, project_root) -> bool:
    """True when `path` lies inside `project_root` and in no git worktree nested in it: that is another checkout,
    by the rule `owner` has there."""
    if not is_inside(path, project_root):
        return False
    near = _portfolio()
    return not any(near._is_worktree(folder) for folder in near._ancestors(path, project_root))


def fetch_live_names_from_qmd() -> tuple[list[str], str | None]:
    """Invoke `qmd collection list` and return (names, error): fetch_live_collections_from_qmd without the counts."""
    names, _counts, error = fetch_live_collections_from_qmd()
    return names, error


def parse_collection_path(raw: str) -> str | None:
    """The folder a `qmd collection show` output names on its `Path:` line, or None."""
    for line in raw.splitlines():
        key, sep, value = line.strip().partition(":")
        if sep and key == "Path" and value.strip():
            return value.strip()
    return None


def fetch_collection_path(name: str) -> tuple[str | None, str | None]:
    """Run `qmd collection show <name>`; return (its Path, error)."""
    code, out, err = _run_qmd("collection", "show", name)
    if code is None:
        return None, err
    if code != 0:
        return None, f"qmd collection show exited {code}: {(err or out).strip() or '<no output>'}"
    path = parse_collection_path(out)
    return (path, None) if path else (None, "qmd collection show printed no Path line")


def remove_orphans(names: list[str], project_root) -> dict:
    """Remove each orphan whose Path still lies inside `project_root`.

    The Path is read again just before each removal, so a collection that
    another project re-created under the same name since the classification
    is left alone. Returns {"removed", "failed", "errors"}.
    """
    removed: list[str] = []
    failed: list[str] = []
    errors: dict[str, str] = {}
    for name in names:
        path, error = fetch_collection_path(name)
        if error is None and not _is_ours(path, project_root):
            error = ("its Path lies in a git worktree nested in the project" if is_inside(path, project_root)
                     else "its Path no longer lies inside the project root")
        if error is None:
            code, out, err = _run_qmd("collection", "remove", name)
            if code is None:
                error = err
            elif code != 0:
                error = f"qmd collection remove exited {code}: {(err or out).strip() or '<no output>'}"
        if error is None:
            removed.append(name)
        else:
            failed.append(name)
            errors[name] = " ".join(error.split())
    return {"removed": removed, "failed": failed, "errors": errors}


def load_orphaned_names(path: Path) -> list[str]:
    """The `orphaned` list of a staged classification, or exit 1 when there is none."""
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        _die(1, f"remove-orphans: cannot read the classification {path}: {e}")
    orphaned = data.get("orphaned") if isinstance(data, dict) else None
    if not isinstance(orphaned, list) or not all(isinstance(n, str) for n in orphaned):
        _die(1, f"remove-orphans: {path} holds no `orphaned` list of names")
    return orphaned


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Classify QMD collections vs forge registry, and remove the orphans.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_classify = sub.add_parser("classify", help="Classify live collections against the registry")
    p_classify.add_argument(
        "--live-names",
        default=None,
        help="Comma-separated list of collection names currently in QMD. "
             "If omitted, the script invokes `qmd collection list` itself. "
             "Empty string → no live collections.",
    )
    p_classify.add_argument(
        "--registry-from-yaml",
        type=Path,
        required=True,
        help="Path to forge-tier.yaml. Script reads qmd_collections array "
             "(each name, and the names marked status: pending). "
             "Missing file → empty registry (first-run state).",
    )
    p_classify.add_argument(
        "--project-root",
        required=True,
        help="The project whose orphans may be offered for removal: a collection "
             "outside the registry is orphaned only when its Path lies inside it.",
    )
    p_remove = sub.add_parser("remove-orphans",
                              help="Remove the orphans a staged classification lists")
    p_remove.add_argument("--classification-from", type=Path, required=True,
                          help="The classify output (qmd-classify.json).")
    p_remove.add_argument("--project-root", required=True,
                          help="Each Path is checked against this root again before its removal.")
    args = parser.parse_args()

    if args.cmd == "remove-orphans":
        _ok(remove_orphans(load_orphaned_names(args.classification_from), args.project_root))
        return
    if args.live_names is None:
        names, files, error = fetch_live_collections_from_qmd()
        if error is not None:
            _die(2, error)
        live = names
    else:
        # --live-names carries no counts: no registered name is empty, and
        # every one Brief Skill or Create Skill marked stays pending.
        live, files = parse_live_names(args.live_names), {}
    registry = load_registry_names(args.registry_from_yaml)
    pending = load_registry_names(args.registry_from_yaml, status="pending")
    # A marked name QMD lists files for may still lack its vectors (a skipped
    # embed): re-embed it, and let only a confirmed embed clear the mark.
    embedded = reembed_all([name for name in sorted(set(live) & set(registry) & set(pending))
                            if is_forge_owned(name) and isinstance(files.get(name), int) and files[name] > 0])
    forge_live = {n for n in live if is_forge_owned(n)}
    candidates = sorted(forge_live - set(registry))
    # Only an empty registered name needs its folder; the sets are disjoint
    # (unregistered against registered), so one dict serves both.
    empties = sorted(n for n in forge_live & set(registry) if files.get(n) == 0)
    paths = {name: fetch_collection_path(name)[0] for name in [*candidates, *empties]}
    _ok(classify(live, registry, args.project_root, paths, files, pending=pending, embedded=embedded))


def _exit_on_sigterm() -> None:
    """Turn SIGTERM into SystemExit, as Ctrl-C turns SIGINT into
    KeyboardInterrupt, so a running embed's wait unwinds and kills the qmd
    process group it started (_run) instead of leaving it to run on."""
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, lambda signum, _frame: sys.exit(128 + signum))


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
    _exit_on_sigterm()
    main()
