# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""SKF Seed Sidecar: give Ferris's sidecar its preferences.yaml and keep it out of git.

Setup Forge (`/skf-init-forge`) runs this helper in its step 2. Skill Forge 13
has no installer of its own: `bmad setup skf` installs the module root, which
holds the default preferences at `forger/preferences.yaml`, and nothing else
copies them into the sidecar. This helper does, and adds the sidecar's
`.gitignore` line, as `npx bmad-module-skill-forge migrate` does for a project
upgraded from Skill Forge 12.

Usage:
  uv run skf-seed-sidecar.py --sidecar "<sidecar folder>" --project-root "<project root>" [--seed <file>]

  --sidecar       the sidecar folder (`sidecar_path`); created when missing
  --project-root  the project root, which must be an existing folder
  --seed          the default preferences to copy; by default the module
                  root's forger/preferences.yaml, beside this script

What it does:
  preferences  When <sidecar>/preferences.yaml does not exist, copy the seed
               there byte for byte (`created`). A preferences.yaml that exists
               is never overwritten, merged or read (`kept`).
  gitignore    When the sidecar is <project-root>/_bmad/_memory/ or lies under
               it (paths compared as written, made absolute, symlinks not
               followed), make sure <project-root>/.gitignore keeps that
               folder out of git. A line already does when, trimmed, it is
               one of _bmad/_memory/, _bmad/_memory, /_bmad/_memory/,
               /_bmad/_memory or the same four for _bmad itself (`covered`).
               Otherwise append the line `_bmad/_memory/` (`added`), after a
               newline when the file's last line has none; a missing file is
               created holding that line. These are migrate's rules, so a
               file either one wrote reads as covered to the other. A sidecar
               anywhere else leaves .gitignore alone (`not-applicable`).

A second run changes nothing: it reports `kept`, and `covered` or
`not-applicable`.

Output, one JSON object on stdout, exit 0:
  {"status": "ok", "preferences": "created"|"kept", "preferences_path": str,
   "gitignore": "added"|"covered"|"not-applicable", "gitignore_path": str|null}

On failure, one JSON object on stderr, {"status": "error", "message": str},
and exit 1 (2 for a usage error). A failure after preferences.yaml was
created leaves it in place, so a re-run reports it `kept` and retries the rest.
A preferences.yaml that did not fit whole is removed, so a re-run creates it.
A line that did not fit whole into .gitignore is taken off again; when it
cannot be, the message says that the line may be left cut in the file.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import sys
from pathlib import Path, PurePath

HERE = Path(__file__).resolve().parent
DEFAULT_SEED = HERE / "forger" / "preferences.yaml"
PREFERENCES = "preferences.yaml"
GITIGNORE = ".gitignore"
GITIGNORE_ENTRY = "_bmad/_memory/"
# The lines that already keep the sidecar out of git, after trimming:
# tools/cli/lib/migrate.js's GITIGNORE_COVERS.
GITIGNORE_COVERS = frozenset({
    "_bmad/_memory/",
    "_bmad/_memory",
    "/_bmad/_memory/",
    "/_bmad/_memory",
    "_bmad/",
    "_bmad",
    "/_bmad/",
    "/_bmad",
})
# The characters JavaScript's String.prototype.trim removes, so a line reads
# as covered here exactly when migrate reads it so.
JS_TRIM = ("\t\n\x0b\x0c\r \xa0        "
           "        　﻿")


class SeedError(Exception):
    """A failure the helper reports as its JSON error."""


class _Parser(argparse.ArgumentParser):
    """An argument parser whose usage errors are JSON errors too."""

    def error(self, message: str) -> None:
        _fail(2, f"{self.prog}: {message}")


def _fail(code: int, message: str) -> None:
    print(json.dumps({"status": "error", "message": message}), file=sys.stderr)
    sys.exit(code)


def _absolute(path: str) -> Path:
    """`path` made absolute and normalized, with no symlink followed."""
    return Path(os.path.normpath(os.path.abspath(path)))


def _within(path: Path, folder: Path) -> bool:
    """Whether `path` is `folder` or lies under it, compared as the OS compares names."""
    return PurePath(os.path.normcase(path)).is_relative_to(os.path.normcase(folder))


def seed_preferences(sidecar: Path, seed: Path) -> str:
    """Copy `seed` to <sidecar>/preferences.yaml unless one exists: `created` or `kept`."""
    target = sidecar / PREFERENCES
    if os.path.lexists(target):
        if not target.is_file():
            raise SeedError(f"{target} exists and is not a file: remove it, then re-run /skf-init-forge")
        return "kept"
    try:
        data = seed.read_bytes()
    except OSError as error:
        raise SeedError(f"the default preferences {seed} could not be read ({error.strerror or error}): "
                        "ask the bmad skill to run bmad setup skf, then re-run /skf-init-forge") from None
    try:
        sidecar.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise SeedError(f"the sidecar folder {sidecar} could not be created ({error.strerror or error})") from None
    made = False
    try:
        # "x": never replace a file that appeared since the check above.
        with open(target, "xb") as out:
            made = True
            out.write(data)
    except FileExistsError:
        return "kept"
    except OSError as error:
        if made:  # a small file reaches the disk, and fails, only when it is closed
            with contextlib.suppress(OSError):
                target.unlink()  # the next run would keep a cut one as the user's own
        raise SeedError(f"{target} could not be written ({error.strerror or error})") from None
    return "created"


def gitignore_covers(text: str) -> bool:
    """Whether a line of `text` already keeps _bmad/_memory/ out of git."""
    return any(line.strip(JS_TRIM) in GITIGNORE_COVERS for line in text.replace("\r\n", "\n").split("\n"))


def _take_back(fd: int, end: int, wrote: int) -> bool:
    """Take the `wrote` bytes of a failed append off the file again; False when they may still be there.

    They stay when another process has changed the file since: a cut could take a line of its own.
    """
    if not wrote:
        return True
    try:
        if os.fstat(fd).st_size != end + wrote:
            return False
        os.ftruncate(fd, end)
    except OSError:
        return False
    return True


def ensure_gitignore(project_root: Path) -> str:
    """Add the sidecar's line to <project-root>/.gitignore unless one covers it: `added` or `covered`."""
    path = project_root / GITIGNORE
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        raw = b""
    except OSError as error:
        raise SeedError(f"{path} could not be read ({error.strerror or error})") from None
    if gitignore_covers(raw.decode("utf-8", "replace")):
        return "covered"
    # Appended, so the bytes already there stay exactly as they were.
    addition = (b"" if raw == b"" or raw.endswith(b"\n") else b"\n") + GITIGNORE_ENTRY.encode() + b"\n"
    note = ""
    try:
        # O_BINARY (Windows only; 0 elsewhere) keeps the LF line endings.
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_BINARY", 0), 0o666)
        try:
            end = os.fstat(fd).st_size
            rest = memoryview(addition)
            try:
                while rest:
                    rest = rest[os.write(fd, rest):]  # os.write may write fewer bytes than asked
            except OSError:
                # Cut to `_bmad/`, the line would keep the whole install out of git.
                if not _take_back(fd, end, len(addition) - len(rest)):
                    note = f"; the line `{GITIGNORE_ENTRY}` may be left cut in the file"
                raise
        except BaseException:
            with contextlib.suppress(OSError):  # the user reads the error of the write
                os.close(fd)
            raise
        os.close(fd)
    except OSError as error:
        raise SeedError(f"{path} could not be written ({error.strerror or error}){note}") from None
    return "added"


def run(sidecar: Path, project_root: Path, seed: Path) -> dict:
    """Seed the sidecar and the .gitignore line; the JSON result."""
    if not project_root.is_dir():
        raise SeedError(f"the project root {project_root} is not a folder")
    if os.path.lexists(sidecar) and not sidecar.is_dir():
        raise SeedError(f"the sidecar {sidecar} exists and is not a folder")
    preferences = seed_preferences(sidecar, seed)
    applicable = _within(sidecar, project_root / "_bmad" / "_memory")
    return {
        "status": "ok",
        "preferences": preferences,
        "preferences_path": str(sidecar / PREFERENCES),
        "gitignore": ensure_gitignore(project_root) if applicable else "not-applicable",
        "gitignore_path": str(project_root / GITIGNORE) if applicable else None,
    }


def main(argv: list[str] | None = None) -> int:
    parser = _Parser(
        prog="skf-seed-sidecar.py",
        description="Create the sidecar's preferences.yaml from the shipped defaults when it is missing, "
                    "and keep the sidecar out of git.",
    )
    parser.add_argument("--sidecar", required=True, help="the sidecar folder (sidecar_path)")
    parser.add_argument("--project-root", required=True, help="the project root")
    parser.add_argument("--seed", default=str(DEFAULT_SEED),
                        help="the default preferences.yaml to copy (default: forger/preferences.yaml beside this script)")
    args = parser.parse_args(argv)
    for name in ("sidecar", "project_root", "seed"):
        if not getattr(args, name).strip():
            _fail(2, f"skf-seed-sidecar.py: --{name.replace('_', '-')} must not be empty")
    try:
        result = run(_absolute(args.sidecar), _absolute(args.project_root), _absolute(args.seed))
    except SeedError as error:
        _fail(1, str(error))
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
