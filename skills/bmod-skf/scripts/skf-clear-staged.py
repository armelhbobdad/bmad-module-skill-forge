# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""SKF Clear Staged: remove the staged files a step names, only inside `_bmad-output`.

A step that starts clean used to give the shell an `rm` on a placeholder
path, such as `rm -f "{docs_staging}"/*.md` or `rm -rf
"{project-root}/_bmad-output/.skf-stage/{skill-name}"`. An agent that binds
the placeholder to a shell variable writes `rm -f "$D"/*.md`, which a
variable left empty turns into `/*.md`, and Claude Code refuses to run an
`rm` on a possibly-empty variable path even in bypass mode, so a headless
run stopped there. This helper takes the paths as arguments instead and
checks each one before it removes anything.

Subcommand:

  clear --project-root <dir> [--file <path>]... [--tree <dir>]...
        [--matching <dir>/<glob>]... [--mkdir <dir>]...

  --file      remove this file (a link is removed as a link); one that is
              absent is listed in `absent`
  --tree      remove this folder and everything under it; a link is
              removed as a link, never followed
  --matching  remove the files directly in <dir> whose names match <glob>
              (`*.md`, say), as the shell's glob would: no sub-folder, and
              no name starting with `.` unless the glob does
  --mkdir     create this folder (and its parents) after the removals; one
              under a --tree of the same call is created below that path,
              so a --tree that was a link comes back as a real folder

Every path must name something strictly inside <project-root>/_bmad-output,
after the folders on its way are resolved: a folder there that is a link to
a place outside it does not count as inside. The checks run on every path
before anything is removed, so a refused call changes nothing. Refused: an
empty path, one that still holds a `{placeholder}`, one with an empty part
(a doubled or trailing separator, which an empty value leaves) or a `.` or
`..` part below its last `_bmad-output` part, read as written, one outside
`_bmad-output` or `_bmad-output` itself, a `--file` that is a folder, a
`--tree` that is a file, and a `--matching` path whose last part holds no
glob character (`*`, `?` or `[`).

Output (stdout, exit 0):

  {"status": "ok", "removed": ["<path>", ...], "absent": ["<path>", ...],
   "created": ["<path>", ...]}

  Paths use `/` separators. `removed` lists each file, link or folder
  removed, `absent` each --file or --tree that was not there, and
  `created` each --mkdir folder that did not exist.

Exit codes:
  0  done
  1  refused, nothing removed or created: {"status": "refused", "message":
     "..."} on stderr
  2  a removal or a folder creation failed: {"status": "error", "message":
     "...", "removed": [...]} on stderr, `removed` listing what went before
     it; or bad arguments (argparse usage on stderr, no JSON)
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import shutil
import sys
from pathlib import Path

# Shipped scripts are consumer files, not a place for interpreter caches.
sys.dont_write_bytecode = True

OUTPUT_FOLDER = "_bmad-output"
# A step placeholder the agent did not fill in, such as `{skill-name}`.
PLACEHOLDER_RE = re.compile(r"\{[A-Za-z_][A-Za-z0-9_-]*\}")
GLOB_CHARS = frozenset("*?[")
# The separators of a path as written: `/`, and `\\` on Windows.
SEPARATOR_RE = re.compile("[" + re.escape(os.sep + (os.altsep or "")) + "]")


class Refused(Exception):
    """Exit 1: a path failed a check; nothing was touched."""


def _real(path: Path) -> Path:
    """The path with every link on its way resolved, as far as it exists."""
    return Path(os.path.realpath(path))


def _inside(target: Path, base: Path) -> bool:
    return target != base and base in target.parents


def _parts_checked(raw: str, shown: str, option: str) -> None:
    """Refuse an empty part (a doubled or trailing separator: what an empty value leaves, as `.skf-stage/` for
    `.skf-stage/{skill-name}`) and a `.` or `..` part, read as written, since os.path.abspath folds each into the
    folder above. Only the parts below the last `_bmad-output` part are read: the values that can come out empty
    sit there, and the project root before it may be written `.`, `./` or with a trailing separator."""
    parts = SEPARATOR_RE.split(os.path.splitdrive(raw)[1])
    if OUTPUT_FOLDER in parts:
        parts = parts[len(parts) - parts[::-1].index(OUTPUT_FOLDER):]
    elif len(parts) > 1 and parts[0] == "":  # the leading separator of an absolute path
        parts = parts[1:]
    if any(part in ("", ".", "..") for part in parts):
        raise Refused(f"{option} {shown} has an empty, `.` or `..` part")


def _checked(raw: str, base: Path, option: str) -> Path:
    """The path `raw` names, its folders resolved and its last part kept, once it passes the checks."""
    if not raw or not raw.strip():
        raise Refused(f"{option} got an empty path")
    if PLACEHOLDER_RE.search(raw):
        raise Refused(f"{option} {raw} still holds a placeholder")
    _parts_checked(raw, raw, option)
    path = Path(os.path.abspath(raw))
    # The last part stays as written, so a link there is the link itself and never what it points at.
    target = _real(path.parent) / path.name
    if not _inside(target, base):
        raise Refused(f"{option} {raw} is not inside {base.as_posix()}")
    return target


def _matching(raw: str, base: Path) -> list[Path]:
    """The files a `--matching <dir>/<glob>` names, once its folder passes the checks."""
    if not raw or not raw.strip():
        raise Refused("--matching got an empty path")
    if PLACEHOLDER_RE.search(raw):
        raise Refused(f"--matching {raw} still holds a placeholder")
    # The folder part as written; the last part, the glob, is checked below.
    last = max(raw.rfind(os.sep), raw.rfind(os.altsep) if os.altsep else -1)
    if last > 0:
        _parts_checked(raw[:last], raw, "--matching")
    path = Path(os.path.abspath(raw))
    pattern = path.name
    if pattern in ("", ".", "..") or not any(c in GLOB_CHARS for c in pattern):
        raise Refused(f"--matching {raw} has no glob: name one file with --file")
    # The folder is resolved whole: a link there to a place outside `_bmad-output` is refused.
    folder = _real(path.parent)
    if not _inside(folder, base):
        raise Refused(f"--matching {raw} is not inside {base.as_posix()}")
    if not folder.is_dir():
        return []
    hidden = pattern.startswith(".")
    with os.scandir(folder) as entries:
        names = sorted(entry.name for entry in entries
                       if (hidden or not entry.name.startswith("."))
                       and fnmatch.fnmatchcase(entry.name, pattern)
                       and not entry.is_dir(follow_symlinks=False))
    return [folder / name for name in names]


def _folder(raw: str, base: Path, trees: list[tuple[Path, Path]]) -> Path:
    """The folder a `--mkdir` names. Under a --tree of the same call, it is read below that tree's checked
    path, since the tree (a link there included) is gone before the folder is created."""
    if raw and raw.strip() and not PLACEHOLDER_RE.search(raw):
        _parts_checked(raw, raw, "--mkdir")
        path = Path(os.path.abspath(raw))
        for written, target in trees:
            if path == written or written in path.parents:
                return target.joinpath(path.relative_to(written))
    return _checked(raw, base, "--mkdir")


def _plan(args: argparse.Namespace) -> tuple[list[tuple[str, Path]], list[Path]]:
    """Every removal (kind, path) and every folder to create, or Refused before anything is touched."""
    if not (args.file or args.tree or args.matching or args.mkdir):
        raise Refused("name at least one --file, --tree, --matching or --mkdir")
    if not args.project_root.strip():
        raise Refused("--project-root got an empty path")
    root = Path(os.path.abspath(args.project_root))
    if not root.is_dir():
        raise Refused(f"--project-root {args.project_root} is not a folder")
    base = _real(root / OUTPUT_FOLDER)
    removals: list[tuple[str, Path]] = []
    trees: list[tuple[Path, Path]] = []
    for raw in args.file:
        target = _checked(raw, base, "--file")
        if target.is_dir() and not target.is_symlink():
            raise Refused(f"--file {raw} is a folder: name it with --tree")
        removals.append(("file", target))
    for raw in args.tree:
        target = _checked(raw, base, "--tree")
        if target.exists() and not target.is_dir() and not target.is_symlink():
            raise Refused(f"--tree {raw} is a file: name it with --file")
        removals.append(("tree", target))
        trees.append((Path(os.path.abspath(raw)), target))
    for raw in args.matching:
        removals.extend(("file", path) for path in _matching(raw, base))
    folders = [_folder(raw, base, trees) for raw in args.mkdir]
    return removals, folders


def _remove(kind: str, target: Path) -> bool:
    """Remove one path; False when it was not there."""
    if target.is_symlink():
        target.unlink()
        return True
    if not target.exists():
        return False
    if kind == "tree" and target.is_dir():
        shutil.rmtree(target)
    else:
        target.unlink()
    return True


def _clear(args: argparse.Namespace) -> int:
    try:
        removals, folders = _plan(args)
    except Refused as exc:
        json.dump({"status": "refused", "message": str(exc)}, sys.stderr)
        sys.stderr.write("\n")
        return 1
    removed: list[str] = []
    absent: list[str] = []
    created: list[str] = []
    try:
        for kind, target in removals:
            (removed if _remove(kind, target) else absent).append(target.as_posix())
        for folder in folders:
            existed = folder.is_dir()
            folder.mkdir(parents=True, exist_ok=True)
            if not existed:
                created.append(folder.as_posix())
    except OSError as exc:
        name = Path(exc.filename).as_posix() if exc.filename else "a path"
        json.dump({"status": "error", "message": f"cannot clear {name}: {exc.strerror or exc}",
                   "removed": removed}, sys.stderr)
        sys.stderr.write("\n")
        return 2
    json.dump({"status": "ok", "removed": removed, "absent": absent, "created": created}, sys.stdout)
    sys.stdout.write("\n")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="skf-clear-staged",
        description="Remove the staged files a step names, only inside <project-root>/_bmad-output.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    clear = sub.add_parser("clear", help="remove the named files and folders, then create the named folders")
    clear.add_argument("--project-root", required=True, help="the project root; every path must be inside its _bmad-output")
    clear.add_argument("--file", action="append", default=[], help="a file to remove (repeatable)")
    clear.add_argument("--tree", action="append", default=[], help="a folder to remove with everything under it (repeatable)")
    clear.add_argument("--matching", action="append", default=[],
                       help="<dir>/<glob>: the files directly in <dir> whose names match <glob> (repeatable)")
    clear.add_argument("--mkdir", action="append", default=[], help="a folder to create after the removals (repeatable)")
    args = parser.parse_args(argv)
    return _clear(args)


if __name__ == "__main__":
    raise SystemExit(main())
