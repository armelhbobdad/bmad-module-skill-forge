# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""SKF Upstream License: ship the upstream license with the files a skill package copies from its source.

create-skill (step 7, after skf-promote-staged.py) and update-skill (step 5,
after its metadata write) copy upstream files verbatim into a skill package:
each scripts[] and assets[] row of the package's metadata.json names the
package file (`file`) and the source file it was copied from
(`source_file`, relative to the source tree). A license such as MIT asks
that its notice go with every copy, so this helper puts the upstream
license beside them and records where each copy came from.

Subcommand:

  ship --package <skill_package> [--source-root <dir>]

For each row it finds the nearest license: the first folder, from the
source file's own folder up to --source-root, and never above it (a
folder above may be the project that vendors the source, whose license is
not the upstream's), that holds a license or
notice file (a regular file, not a link, of at most 1 MiB, whose name is
LICENSE, LICENCE, COPYING, COPYRIGHT, NOTICE or UNLICENSE in any letter
case, alone or followed by `-` or `_` and more, as in LICENSE-MIT, and
with no extension or a text one: .md, .markdown, .txt, .text, .rst,
.adoc, .org, an all-digit one as in LICENSE-APACHE-2.0, or an upper-case
one as in COPYING.LESSER). Every such file of that folder is copied to the
package root as `<name>-upstream`, a text extension dropped (LICENSE.md
becomes LICENSE-upstream, LICENSE-MIT becomes LICENSE-MIT-upstream), so no
checker reads it as a Markdown page of the skill. When two license files
would take the same name, the one nearer the source root, then the first
by path, keeps it and the next takes `-2`, `-3` and so on.

It records the result in metadata.json as `upstream_files`, in place of an
earlier one, placed after `assets` (or `scripts`) when it is new:

  "upstream_files": {
    "license_status": "shipped" | "partial" | "none-found",
    "source_repo": <metadata.json's source_repo>,
    "source_commit": <metadata.json's source_commit>,
    "licenses": [{"file": "LICENSE-upstream", "source_file": "LICENSE.md"}],
    "files": [{"file": "scripts/cli.js", "source_file": "packages/x/bin/cli.js",
               "source_commit": "<sha>", "licenses": ["LICENSE-upstream"]}]
  }

`license_status` is `shipped` when every copied file has a license,
`none-found` when none has, `partial` otherwise; a file with none is
listed with `"licenses": []` and named in a warning, so it is never
silent. The warning names the source by metadata.json's source_repo (a
local path in the form skf-source-root.py records) and source_commit,
never by --source-root: a remote source is read from a folder the run
removes. A package that copies nothing keeps no `upstream_files`: the
helper removes an earlier record and the license files it names (only
names of the `<name>-upstream` form at the package root, never another
file). A license file an earlier run shipped that this run does not is
removed the same way. Files under scripts/[MANUAL]/ and assets/[MANUAL]/
are the user's own and never listed.

Every write goes through skf-atomic-write.py write. A run with nothing to
change writes nothing, so running it twice gives the same package.

Output (stdout, exit 0):

  {
    "status": "ok",
    "package": "<package, / separators>",
    "license_status": "shipped" | "partial" | "none-found" | "none-bundled",
    "licenses": [{"file": ..., "source_file": ...}],
    "files": [{"file", "source_file", "source_commit", "licenses"}],
    "written": ["LICENSE-upstream", "metadata.json"],
    "removed": ["<license file an earlier run shipped>"],
    "warnings": ["..."]
  }

Exit codes:
  0  done (warnings may name a copied file with no license)
  1  input error, nothing written: the package has no readable metadata.json
     object, a scripts[] or assets[] row is listed and --source-root is
     missing or not a folder, or skf-source-root.py beside this script
     cannot be loaded for the warning
  2  write failed (one line on stderr names it)
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath

# Shipped scripts are consumer files, not a place for interpreter caches.
sys.dont_write_bytecode = True

ATOMIC_WRITE = Path(__file__).resolve().parent / "skf-atomic-write.py"
SOURCE_ROOT_HELPER = Path(__file__).resolve().parent / "skf-source-root.py"
ATOMIC_TIMEOUT_SEC = 120
METADATA = "metadata.json"
RECORD_KEY = "upstream_files"
# The metadata.json lists whose rows are copies of upstream files.
BUNDLED_LISTS = ("scripts", "assets")
MANUAL_PREFIXES = ("scripts/[MANUAL]/", "assets/[MANUAL]/")
MAX_LICENSE_BYTES = 1024 * 1024
LICENSE_STEM_RE = re.compile(r"^(?:licen[cs]e|copying|copyright|notice|unlicense)(?=$|[-_.])", re.IGNORECASE)
TEXT_EXTENSIONS = frozenset({"md", "markdown", "txt", "text", "rst", "adoc", "org"})
SUFFIX = "-upstream"
# The names this helper ships, the only package files it ever removes.
SHIPPED_NAME_RE = re.compile(r"^[^/\\]+-upstream(?:-\d+)?$")


class InputError(Exception):
    """Exit 1: nothing was written."""


class WriteError(Exception):
    """Exit 2: a write failed."""


def is_license_name(name: str) -> bool:
    """A license or notice file name (see the module docstring)."""
    if not LICENSE_STEM_RE.match(name):
        return False
    if "." not in name:
        return True
    ext = name.rsplit(".", 1)[1]
    return ext.lower() in TEXT_EXTENSIONS or ext.isdigit() or (ext.isalpha() and ext.isupper())


def shipped_name(source_name: str) -> str:
    """The package-root name of an upstream license file: a text extension dropped, then -upstream."""
    stem, dot, ext = source_name.rpartition(".")
    base = stem if dot and stem and ext.lower() in TEXT_EXTENSIONS else source_name
    return base + SUFFIX


def _license_files(folder: Path) -> list[Path]:
    """The license files directly in `folder`, by name."""
    try:
        entries = sorted(folder.iterdir(), key=lambda p: p.name)
    except OSError:
        return []
    found = []
    for path in entries:
        if not is_license_name(path.name) or path.is_symlink() or not path.is_file():
            continue
        try:
            if path.stat().st_size > MAX_LICENSE_BYTES:
                continue
        except OSError:
            continue
        found.append(path)
    return found


def _usable(source_file: object) -> PurePosixPath | None:
    """The row's source_file as a path inside the source tree, else None."""
    if not isinstance(source_file, str) or not source_file.strip():
        return None
    rel = PurePosixPath(source_file.replace("\\", "/"))
    if rel.is_absolute() or ".." in rel.parts or not rel.parts or re.match(r"^[A-Za-z]:", source_file):
        return None
    return rel


def nearest_licenses(source_root: Path, source_file: PurePosixPath) -> tuple[str, list[Path]]:
    """(folder relative to the source root, its license files) of the first folder, from the
    file's own folder up to the source root, that holds one; ("", []) when none does."""
    parts = list(source_file.parts[:-1])
    while True:
        folder = source_root.joinpath(*parts) if parts else source_root
        found = _license_files(folder)
        if found:
            return "/".join(parts), found
        if not parts:
            return "", []
        parts.pop()


def _bundled_rows(metadata: dict) -> list[dict]:
    """The scripts[] and assets[] rows that are copies of upstream files."""
    rows = []
    for key in BUNDLED_LISTS:
        items = metadata.get(key)
        for row in items if isinstance(items, list) else []:
            if not isinstance(row, dict) or not isinstance(row.get("file"), str):
                continue
            if row["file"].startswith(MANUAL_PREFIXES):
                continue
            rows.append(row)
    return rows


def _atomic_write(target: Path, data: bytes) -> None:
    try:
        proc = subprocess.run([sys.executable, str(ATOMIC_WRITE), "write", "--target", str(target)], input=data,
                              capture_output=True, timeout=ATOMIC_TIMEOUT_SEC, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise WriteError(f"skf-atomic-write.py write did not run for {target.as_posix()}: {exc}") from exc
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip().splitlines()
        raise WriteError(f"cannot write {target.as_posix()}: {detail[-1] if detail else proc.returncode}")


def _with_record(metadata: dict, record: dict | None) -> dict:
    """metadata with `upstream_files` set to record (removed when None): kept in place when it was
    there, else placed after assets, else after scripts, else at the end."""
    if record is None:
        return {k: v for k, v in metadata.items() if k != RECORD_KEY}
    if RECORD_KEY in metadata:
        return {k: (record if k == RECORD_KEY else v) for k, v in metadata.items()}
    anchor = next((k for k in ("assets", "scripts") if k in metadata), None)
    out: dict = {}
    for k, v in metadata.items():
        out[k] = v
        if k == anchor:
            out[RECORD_KEY] = record
    if anchor is None:
        out[RECORD_KEY] = record
    return out


def _earlier_shipped(metadata: dict) -> list[str]:
    """The license file names an earlier run recorded, kept to the names this helper ships."""
    record = metadata.get(RECORD_KEY)
    items = record.get("licenses") if isinstance(record, dict) else None
    names = []
    for item in items if isinstance(items, list) else []:
        name = item.get("file") if isinstance(item, dict) else None
        if isinstance(name, str) and SHIPPED_NAME_RE.match(name) and name not in names:
            names.append(name)
    return names


def _dump(metadata: dict) -> bytes:
    return (json.dumps(metadata, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _source_name(metadata: dict) -> str:
    """The source as a reader can find it again: its repository and commit (see the module docstring)."""
    repo, commit = (metadata.get(key).strip() if isinstance(metadata.get(key), str) else ""
                    for key in ("source_repo", "source_commit"))
    try:
        spec = importlib.util.spec_from_file_location("skf_source_root", SOURCE_ROOT_HELPER)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        name = module.record_repo(repo, os.getcwd()) or "metadata.json names no source_repo"
    except (ImportError, SyntaxError, OSError) as exc:
        raise InputError(f"cannot load {SOURCE_ROOT_HELPER.name} beside {Path(__file__).name}: {exc}") from exc
    return f"{name} at commit {commit}" if commit else name


def ship(package: Path, source_root: Path | None) -> dict:
    """Ship the upstream license (see the module docstring); raises InputError or WriteError."""
    meta_path = package / METADATA
    try:
        raw = meta_path.read_bytes()
        metadata = json.loads(raw.decode("utf-8-sig"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise InputError(f"cannot read {meta_path.as_posix()}: {exc}") from exc
    if not isinstance(metadata, dict):
        raise InputError(f"{meta_path.as_posix()} is not a JSON object")

    rows = _bundled_rows(metadata)
    if rows and (source_root is None or not source_root.is_dir()):
        where = source_root.as_posix() if source_root is not None else "no --source-root"
        raise InputError(f"metadata.json lists {len(rows)} copied file(s) but the source tree is not a folder ({where})")

    commit = metadata.get("source_commit") if isinstance(metadata.get("source_commit"), str) else None
    warnings: list[str] = []
    files: list[dict] = []
    # each license file found: its path relative to the source root -> the file
    sources: dict[str, Path] = {}
    per_row: list[list[str]] = []
    unlicensed: list[str] = []
    for row in rows:
        rel = _usable(row.get("source_file"))
        if rel is None:
            warnings.append(f"upstream-license: {row['file']} records no source_file inside the source tree, "
                            f"so no license was looked up for it")
            per_row.append([])
            unlicensed.append(row["file"])
            continue
        folder, found = nearest_licenses(source_root, rel)
        keys = []
        for path in found:
            key = f"{folder}/{path.name}" if folder else path.name
            sources.setdefault(key, path)
            keys.append(key)
        if not keys:
            unlicensed.append(row["file"])
        per_row.append(keys)

    # Package names: nearer the source root first, then by path.
    names: dict[str, str] = {}
    taken: set[str] = set()
    for key in sorted(sources, key=lambda k: (k.count("/"), k)):
        base = shipped_name(PurePosixPath(key).name)
        name, n = base, 1
        while name in taken:
            n += 1
            name = f"{base}-{n}"
        taken.add(name)
        names[key] = name

    licenses = [{"file": names[key], "source_file": key} for key in sorted(sources, key=lambda k: names[k])]
    for row, keys in zip(rows, per_row):
        files.append({"file": row["file"], "source_file": row.get("source_file"), "source_commit": commit,
                      "licenses": [names[k] for k in keys]})

    if not rows:
        status, record = "none-bundled", None
    else:
        licensed = len(rows) - len(unlicensed)
        status = "shipped" if not unlicensed else ("none-found" if licensed == 0 else "partial")
        record = {"license_status": status, "source_repo": metadata.get("source_repo"),
                  "source_commit": commit, "licenses": licenses, "files": files}
    if unlicensed:
        shown = ", ".join(unlicensed[:5]) + (f" and {len(unlicensed) - 5} more" if len(unlicensed) > 5 else "")
        warnings.append(f"upstream-license: no license or notice file was found for {len(unlicensed)} copied "
                        f"file(s) ({shown}), in its folder or any folder above it up to the top of the source "
                        f"({_source_name(metadata)}), which is as far as the search goes (a license above it, such "
                        f"as a monorepo's root LICENSE, is not read); they ship without one. Check the upstream's "
                        f"license terms before you publish this skill.")

    written: list[str] = []
    for key, path in sorted(sources.items(), key=lambda item: names[item[0]]):
        try:
            data = path.read_bytes()
        except OSError as exc:
            raise InputError(f"cannot read the upstream license {path.as_posix()}: {exc}") from exc
        target = package / names[key]
        try:
            current = target.read_bytes() if target.is_file() and not target.is_symlink() else None
        except OSError:
            current = None
        if current != data:
            _atomic_write(target, data)
            written.append(names[key])

    new_metadata = _with_record(metadata, record)
    if new_metadata != metadata:
        _atomic_write(meta_path, _dump(new_metadata))
        written.append(METADATA)

    removed = []
    for name in _earlier_shipped(metadata):
        if name in taken:
            continue
        target = package / name
        if os.path.lexists(target):
            try:
                target.unlink()
            except OSError as exc:
                raise WriteError(f"cannot remove {target.as_posix()}: {exc}") from exc
            removed.append(name)

    return {"status": "ok", "package": package.as_posix(), "license_status": status, "licenses": licenses,
            "files": files, "written": written, "removed": removed, "warnings": warnings}


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="skf-upstream-license.py", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("ship", help="copy the upstream license into the package and record each copied file")
    p.add_argument("--package", required=True, type=Path, help="the skill package folder, {skill_package}")
    p.add_argument("--source-root", type=Path, default=None,
                   help="the source tree the metadata.json rows' source_file paths are relative to")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        result = ship(args.package, args.source_root)
    except InputError as exc:
        print(json.dumps({"status": "error", "message": str(exc)}), file=sys.stderr)
        return 1
    except WriteError as exc:
        print(json.dumps({"status": "error", "message": str(exc)}), file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


def _force_utf8(*streams) -> None:
    """Reconfigure the JSON streams to UTF-8 (a Windows console uses cp1252)."""
    for stream in streams:
        if hasattr(stream, "reconfigure"):
            errors = getattr(stream, "errors", None)
            if errors is None:
                stream.reconfigure(encoding="utf-8")
            else:
                stream.reconfigure(encoding="utf-8", errors=errors)


if __name__ == "__main__":
    _force_utf8(sys.stdout, sys.stderr)
    sys.exit(main())
