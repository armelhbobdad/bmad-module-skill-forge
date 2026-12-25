# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""SKF Source Root: the one form a recorded source path takes, and the path it names.

A skill's metadata.json, its provenance map and the audit's extraction
snapshot record where the source was read from. All are committed and
published, so the path must not name the home folder of the person who
built the skill, and it must still lead a later run to the folder. This
file is the one place that writes the form (`record`, `record_repo`) and
reads it back (`resolve`): the writers and the helpers that read
metadata.json load it, and a step that needs the path runs the command
below instead of reading the field itself.

The recorded form, the first that applies:

  <path>     a folder inside the project, relative to the project root,
             written with `/`: `vendor/zod`, `.` for the root itself. A
             path that would read back as another form starts with `./`
             (a folder named `~` gives `./~/lib`).
  ~/<path>   a folder under the home folder, written with `/`:
             `~/.skf/workspace/repos/github.com/org/repo`, `~` for the home
             folder itself.
  <absolute> any other folder (another drive, a shared folder), as given,
             with `/` on Windows.

A URL, null and an empty value stay as they are. A link counts where it
leads as well as where it stands: a folder the project or the home folder
reaches only through one still takes the short form. A home folder that is
the root of the file system (a container with HOME=/) or that cannot be
found (no HOME and no account entry) gives no `~/` form.

`source_repo` (`record_repo`) holds a path when the skill was built from a
local folder, and then takes the same form, except that a path inside the
project always starts with `./` (`.` for the root): a bare `vendor/zod`
reads as the GitHub repository `vendor/zod`. Whether it is a path is the
answer `classify` of skf-source-tree.py gives. What that command reads as
a repository, any other URL, and a relative value that names nothing on
disk (a documentation site written without `https://`) stay as written.
Two values that name one folder, an absolute path an older version
recorded among them, have one recorded form, so a reader that compares a
`source_repo` compares what `record_repo` gives for both.

A `file:` URL keeps `file://` and takes that same form after it, as a
source a user named so (`file:///home/jane/src/lib`, `file:/...` and
`file://localhost/...` too) and as the README of a local source in
`doc_sources`: `file://~/src/lib/README.md`, `file://./vendor/zod/README.md`.
Its path is written as the folder's name is, never percent-encoded. Outside
the project and the home folder the URL stays as written. Read back, it is
a `file://` URL with the absolute path: no other program, git included,
expands a `~` in one.

Reading back, `~/` is the home folder of whoever runs SKF now, so a package
moved to another machine names that user's own workspace. Skills built
before this form (SKF 14.1 and older) record an absolute path, which comes
back as it is (with `/` on Windows). Nothing here checks that the folder
exists: the caller acts on a missing one as it always did.

Only the home folder of whoever runs SKF is known here, so a path under
another user's stays absolute. When an update names the folder a local
source moved to, `moved` gives a value that named the old folder the new
one; `is_absolute` says what still holds an absolute path after a write.

Subcommand:
  resolve --metadata <metadata.json> [--project-root <dir>]
      Emit JSON:
        {
          "status": "ok",
          "source_root": "<absolute path with /, or the URL>" | null,
          "recorded": "<metadata.json's source_root as written>" | null
        }

      `source_root` is null when metadata.json records none (null, empty,
      absent, or no string: a docs-only skill and a stack skill).
      --project-root is what a relative path is joined to (default: the
      current folder, the project root every step runs its commands from).
      metadata.json is only read.

      The steps that run this command go on to type the `version`,
      `source_ref` and `source_commit` of the same file into their
      commands, so one that holds a character a shell reads inside quotes
      (a quote, a backtick, `$`, a backslash or a control character) ends
      the command with an error that names the field (`unusable_field`,
      which skf-load-provenance.py applies too). A stack skill records one
      value per repository, and each is checked.

Exit codes:
  0  the JSON was printed
  1  metadata.json cannot be read, is not a JSON object or holds such a
     value (`error:` on stderr)
  2  a bad argument

CLI example:
  uv run skf-source-root.py resolve --metadata skills/zod/active/zod/metadata.json --project-root .
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import ntpath
import os
import re
import sys
from pathlib import Path, PurePosixPath, PureWindowsPath
from urllib.parse import unquote

# Shipped scripts are consumer files, not a place for interpreter caches.
sys.dont_write_bytecode = True

# `https://...`, `ssh://...`, `file://...` and the scp form `git@host:org/repo`. A drive (`C:\`) is neither.
_URL_RE = re.compile(r"^(?:[A-Za-z][A-Za-z0-9+.-]+://|[^/\\:\s]+@[^/\\:\s]+:)")
# What stands before the absolute path of a file URL of this machine: `file:///p`, `file://localhost/p`, `file:/p`, and
# the `file://C:/p` SKF writes on Windows. `file://server/share` gives `//server/share`, a shared folder on Windows.
_FILE_URL_RE = re.compile(r"file:(?://(?:localhost(?=/))?(?=/|[A-Za-z]:[/\\])|(?=/))", re.IGNORECASE)
_FILE = "file://"
# What a shell still reads inside quotes. Keep identical to _SHELL_ACTIVE_RE in skf-source-tree.py
# (tests/bmod-skf/test_skf_source_tree.py pins the copies).
_SHELL_ACTIVE_RE = re.compile(r"[\"'`$\\\x00-\x1f\x7f\u2018-\u201f]")
# What metadata.json and the provenance map record of the source, and the steps type into their commands.
TYPED_FIELDS = ("version", "source_ref", "source_commit")


def is_url(value: str) -> bool:
    return bool(_URL_RE.match(value))


def _slashes(text: str, pathmod) -> str:
    """`text` with `/` on Windows; on POSIX a `\\` is part of a name."""
    return text.replace("\\", "/") if pathmod is ntpath else text


def _absolute(text: str) -> bool:
    """Absolute on either system: `C:/src` read on Linux names no folder of the project."""
    return PurePosixPath(text).is_absolute() or PureWindowsPath(text).is_absolute()


def home_folder(pathmod=os.path) -> str | None:
    """The home folder, or None when there is none (no HOME and no account entry, or a HOME that is no
    absolute path)."""
    home = pathmod.expanduser("~")
    return pathmod.normpath(home) if pathmod.isabs(home) else None


def _file_path(url: str, pathmod) -> str | None:
    """The absolute path a file URL names on this machine, or None for any other value."""
    match = _FILE_URL_RE.match(url)
    if match is None:
        return None
    path = url[match.end():]
    if pathmod is ntpath:
        path = re.sub(r"^/(?=[A-Za-z]:)", "", path)
    decoded = unquote(path)  # a user's URL may hold `%20`; SKF's own never does, and a `%` may be part of a name
    return decoded if not os.path.exists(path) and os.path.exists(decoded) else path


def _below(path: str, base: str, pathmod) -> str | None:
    """`path` relative to `base`, with `/` (`.` for `base` itself), or None when it lies outside."""
    pure = PureWindowsPath if pathmod is ntpath else PurePosixPath
    try:
        return pure(pathmod.normpath(path)).relative_to(pure(pathmod.normpath(base))).as_posix()
    except ValueError:
        return None


def _below_on_disk(path: str, base: str) -> str | None:
    """_below by the folders themselves: through a link, and where the file system reads two spellings of a name
    as one (letter case, an accent as one character or two)."""
    real = Path(os.path.realpath(path))
    for folder in (real, *real.parents):
        try:
            if os.path.samefile(folder, base):
                return real.relative_to(folder).as_posix()
        except (OSError, ValueError):  # not on disk, or a path the system refuses
            continue
    return None


def _inside(path: str, base: str, pathmod) -> str | None:
    found = _below(path, base, pathmod)
    return _below_on_disk(path, base) if found is None and pathmod is os.path else found


def resolve(value, project_root=None, pathmod=os.path):
    """The absolute path (with `/` on Windows) a recorded source root or source_repo names; a `file://` URL with it
    for one recorded so, and any other URL as it is.

    Unchanged: a value that is no string or is blank, an absolute path (but
    for the `/` on Windows), a relative one with no `project_root`, and a
    `~/` one with no home folder.
    """
    if not isinstance(value, str) or not value.strip():
        return value
    if value.startswith(_FILE) and value[len(_FILE):].split("/", 1)[0] in (".", "~"):
        return _FILE + resolve(value[len(_FILE):], project_root, pathmod)
    if is_url(value) or _file_path(value, pathmod) is not None:
        return value
    if value == "~" or value.startswith("~/") or (pathmod is ntpath and value.startswith("~\\")):
        base, rest = home_folder(pathmod), _slashes(value[2:], pathmod).lstrip("/")
    elif _absolute(value):
        return _slashes(value, pathmod)
    elif project_root is None:
        return value
    else:
        base, rest = pathmod.abspath(str(project_root)), value
    return value if base is None else _slashes(pathmod.normpath(pathmod.join(base, rest)), pathmod)


def record(value, project_root=None, pathmod=os.path):
    """The form metadata.json and the snapshot record for a source root, and for a file URL (see the module
    docstring). Blanks around it go, and a `~/` one stays as it is where no home folder can turn it back."""
    if not isinstance(value, str) or not value.strip():
        return value
    value, home = value.strip(), home_folder(pathmod)
    if home is not None and pathmod.dirname(home) == home:
        home = None
    if home is None and value.split("/", 1)[0] == "~":
        return value
    path = resolve(value, project_root, pathmod)
    named = _file_path(path, pathmod)
    if named is not None:
        form = _dotted(record(named, project_root, pathmod))
        return value if _absolute(form) else _FILE + form
    if not pathmod.isabs(path):
        return value
    if project_root is not None:
        inside = _inside(path, pathmod.abspath(str(project_root)), pathmod)
        if inside is not None:
            first = inside.split("/", 1)[0]
            return f"./{inside}" if first == "~" or is_url(inside) or _absolute(inside) else inside
    if home is not None:
        inside = _inside(path, home, pathmod)
        if inside is not None:
            return "~" if inside == "." else f"~/{inside}"
    return _slashes(path, pathmod)


_SOURCE_TREE = None


def _remote(value: str) -> bool:
    """Whether SKF reads `value` as a remote repository: the test of skf-source-tree.py beside this script, which
    Update Skill and `classify` apply too. Raises ImportError when that helper cannot be loaded."""
    global _SOURCE_TREE
    if _SOURCE_TREE is None:
        path = Path(__file__).resolve().parent / "skf-source-tree.py"
        try:
            spec = importlib.util.spec_from_file_location("skf_source_tree_for_source_root", path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
        except (SyntaxError, OSError) as exc:
            raise ImportError(f"cannot load {path.name} beside {Path(__file__).name}: {exc}") from exc
        _SOURCE_TREE = module
    return _SOURCE_TREE.parse_remote(value) is not None


def _dotted(form: str) -> str:
    """A recorded path with `./` before one inside the project."""
    return form if form.split("/", 1)[0] in (".", "~") or _absolute(form) else f"./{form}"


def record_repo(value, project_root=None, pathmod=os.path):
    """The form metadata.json and the provenance map record for a source_repo (see the module docstring); a list
    (a stack's repositories) item by item. Raises ImportError when skf-source-tree.py cannot be loaded."""
    if isinstance(value, list):
        return [record_repo(item, project_root, pathmod) for item in value]
    if not isinstance(value, str) or not value.strip():
        return value
    text = value.strip()
    if is_url(text) or _file_path(text, pathmod) is not None:
        recorded = record(text, project_root, pathmod)
        return value if recorded == text else recorded
    if not _absolute(text) and (
            _remote(text) or project_root is None or not os.path.exists(resolve(text, project_root, pathmod))):
        return value
    return _dotted(record(text, project_root, pathmod))


def _folder(value, project_root, pathmod) -> str | None:
    """The folder a recorded path or file URL names, or None for a value that names none here."""
    named = resolve(record(value, project_root, pathmod), project_root, pathmod)
    if not isinstance(named, str) or not named.strip():
        return None
    if named.startswith(f"{_FILE}~/"):  # no home folder to turn it back with: compared as a `~/` path is
        named = named[len(_FILE):]
    path = _file_path(named, pathmod)
    return path if path is not None or is_url(named) else named


def moved(value, old, new, project_root=None, files=False, pathmod=os.path):
    """`value`, a source_repo or (with `files`) the file URL of a document, after the source moved from the folder
    `old` to `new`: one that names `old`, however it is written, or with `files` a file in it, names `new` by its
    absolute path, as a `file://` URL when it was a file URL. Any other value is returned as it is."""
    was = _folder(old, project_root, pathmod)
    if not new or was is None or not isinstance(value, str) or _remote(value.strip()):
        return value
    path, url = _folder(value, project_root, pathmod), _FILE_URL_RE.match(value.strip())
    for named in (path, unquote(path)) if url else (path,) if path else ():
        below = _below(named, was, pathmod)
        if below == "." or files and below is not None:
            there = pathmod.normpath(pathmod.join(resolve(str(new), project_root, pathmod), below))
            return f"{_FILE if url else ''}{_slashes(there, pathmod)}"
    return value


def is_absolute(value) -> bool:
    """Whether a recorded path, or the path of a file URL, is absolute: a folder of one machine, or of one server."""
    if not isinstance(value, str) or value.startswith((f"{_FILE}.", f"{_FILE}~")):
        return False
    path = _file_path(value, os.path)
    return _absolute(value if path is None else path)


def unusable_field(data: dict) -> str | None:
    """Why no step may type a value of TYPED_FIELDS that `data` records, naming the field, or None."""
    for field in TYPED_FIELDS:
        value = data.get(field)
        for one in value.values() if isinstance(value, dict) else [value]:
            if isinstance(one, str) and _SHELL_ACTIVE_RE.search(one):
                return (f"its `{field}` {one!r} holds a quote, a backtick, `$`, a backslash or a control character, "
                        f"which a shell acts on. Create the skill again with a `{field}` that holds none")
    return None


def _read_metadata(path: Path) -> dict:
    """The metadata.json at `path`. Raises ValueError."""
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError) as exc:
        raise ValueError(f"cannot read {path.as_posix()}: {getattr(exc, 'strerror', None) or exc}") from exc
    except (json.JSONDecodeError, RecursionError) as exc:
        raise ValueError(f"{path.as_posix()} is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{path.as_posix()} must hold a JSON object")
    return data


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="skf-source-root",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_resolve = sub.add_parser("resolve", help="print the absolute path of the source root metadata.json records")
    p_resolve.add_argument("--metadata", required=True, help="path to the skill's metadata.json")
    p_resolve.add_argument("--project-root", default=None,
                           help="the folder a relative path is joined to (default: the current folder)")
    args = parser.parse_args(argv)
    try:
        metadata = _read_metadata(Path(args.metadata))
        problem = unusable_field(metadata)
        if problem is not None:
            raise ValueError(f"{Path(args.metadata).as_posix()} cannot be used: {problem}")
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    recorded = metadata.get("source_root")
    if not isinstance(recorded, str) or not recorded.strip():
        recorded = None
    print(json.dumps({"status": "ok", "source_root": resolve(recorded, args.project_root or os.getcwd()),
                      "recorded": recorded}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    # A Windows console pipes stdout as cp1252, which cannot print every home folder's name.
    for _stream in (sys.stdout, sys.stderr):
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8", errors=_stream.errors)
    sys.exit(main())
