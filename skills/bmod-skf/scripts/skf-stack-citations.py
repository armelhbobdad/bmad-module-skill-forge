# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""SKF Stack Citations: does a project still hold the lines a code-mode stack cites?

Most records of such a stack cite a line of the project that USES a library.
Nothing here asks what a record is, in any language: it compares the text
the cited line had when the stack was built with the text the file has now.

  uv run skf-stack-citations.py versions <extraction-bundle.json> --scan-root <dir> --project-root <dir>
                                         -o <library-versions.json>
  uv run skf-stack-citations.py stamp <provenance-map.json> --project-root <dir> [--versions-file <library-versions.json>]
  uv run skf-stack-citations.py compare <provenance-map.json> --project-root <dir>
                                        -o <stack-citations.json>

`versions` (create-stack-skill step 4) records the version the project uses of
each library of the bundle, as skf-library-versions.py beside this script
reads it. That script's docstring says what counts as moved.

`stamp` (create-stack-skill step 7, once the map's lines are final) writes
the proof into the map, as hashes, since a line can hold a key:

  entries[].source_line_hash  sha256 of the cited line, each run of spaces as
                              one; null when the file could not be read, when
                              no line there names the export, or, for a name
                              that cannot be looked for, when the recorded
                              line is 0, blank or past the end of the file
  cited_files                 {source_file: sha256 of its text, line endings
                              as one; null when it could not be read}, each
                              cited file inside the project once, by its
                              normalised path relative to the project root

  library_versions            what `versions` saved, when that file holds a
                              record: `library_versions` in the line it prints
                              says whether the map holds one now

It prints how many `entries` the map holds and how many were `recorded` (got
a hash). The evidence of the integrations (`co_import_files`) gets none.

The cited line is the recorded one when it holds a part of the export's name,
else the nearest line that names the export (an import over several lines, a
decorator above a `def`). A file names an export when the last part of its
name (`dim` for `kleur.dim`, `Route` for `Facades\\Route`, `map` for
`Enum.map/2`, `GET` for `(*Engine).GET(string)`) stands there as a whole word,
comments and strings included. A hyphen ends a word, so `react-dom` names
`react` too. In a `.rs` file a macro (`v!`) is also named by the bare word on
a `macro_rules!` or `use` line. `default`, a label that is no name, and a name
with an operator in it cannot be looked for: such a record is hashed and
compared by its line alone, and is never `missing` while its file exists.

`compare` (audit-skill step 1d, in place of steps 2 to 4) gives each record
of `entries[]` one `status`, the first that fits:

  not_compared  the map holds no hash for the record, its path leads out of
                the project, the file can no longer be read as text, or it
                is gone and lay in a folder that package managers fill
                (`.venv`, `venv`, `site-packages`, `dist-packages`,
                `node_modules`, `__pypackages__` or `bower_components`):
                `why` says which
  missing       its file is gone, or has changed and names the export
                nowhere now. The one finding (step 5: MEDIUM)
  same          the file is unchanged, or still holds the hashed text, on
                any line
  changed       it is not, and the file still names the export, or the
                name cannot be looked for

`today` says what the project shows now. `stats` counts the statuses, the
records not compared that the project does not show today
(`not_found_today`, listed first), the cited files whose hash could be
compared (`files_compared`) and those that differ (`files_changed`).
`beside_score` is the text that stands beside the drift score, "" when there
is nothing to add. `compared` counts the records that are not `not_compared`:
with 0 there is nothing to score, so step 1d stops the run and shows
`not_compared`, each file with its `why`. `libraries` gives each library one
`status`: `moved` (another major version: a finding, step 5: MEDIUM),
`not_compared`, `changed` or `same`; it is null when the map holds no
versions this release can compare, or a helper is missing. `library_notes`
says why, and names each manifest that cannot be read, or could not be at the
build. `warnings` is what the
run records when the score leaves some out (`citations_not_compared: 3 of 10`,
`library_versions_not_compared: 1 of 4`, and one for each note, save for a
manifest that could not be read when the stack was built either and has not
changed since).
A stack built before `stamp` never gets here: skf-load-provenance.py
`baseline` stops its audit in step 1.

Exit codes: 0 written; 1 the project root is no folder, the map cannot be
read, or the output not written ({"status": "error", "error"} on stdout);
2 usage.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import stat
import subprocess
import sys
import unicodedata
from pathlib import Path

# Shipped scripts are consumer files, not a place for interpreter caches.
sys.dont_write_bytecode = True

STATUSES = ("missing", "changed", "not_compared", "same")
NOT_THERE, NOT_NAMED = "there is no file at this path", "the file does not name it"
UNREADABLE, NO_TEXT = "the file cannot be read", "the file is no text"
# Folders package managers fill: a fresh clone does not have them. `vendor` is usually committed, so it is not one.
INSTALLED = frozenset({".venv", "venv", "site-packages", "dist-packages", "node_modules", "__pypackages__", "bower_components"})
_SEPARATORS = r"[.:#/\\]+"
_NAME = re.compile(rf"(?:@|[.:#\\]+)?[\w$]+(?:-[\w$]+)*(?:{_SEPARATORS}[\w$]+(?:-[\w$]+)*)*[!?]?")
_GROUP = re.compile(r"\([^()]*\)|<[^<>]*>|\[[^][]*\]")  # arguments and type parameters, the innermost first
_GROUPS = re.compile(r"(?<=[^\0])\0+(?=[.:#/\\]|$)")  # where they say nothing about the name: at its end, or before a separator
_RECEIVER = re.compile(r"^\(\*?([^()]+)\)(?=\.)")  # Go's `(*Engine).GET`
_RETURNS = re.compile(r"(?<=\))\s*:(?!:)[^()]*$")  # `parse(text: string): Config`
_ARITY = re.compile(r"([^/]+)/\d+")  # `Enum.map/2`, never the last folder of `example.com/api/2`
_MACRO_LINE = re.compile(r"(?:pub(?:\([^)]*\))? )?use |.*\bmacro_rules!")
_HASH = re.compile(r"sha256:[0-9a-f]{64}")
# Where `operator` is a reserved word. Elsewhere it is a name when nothing follows it: Dart has an `operator []`.
C_FAMILY = frozenset({".c", ".h", ".cc", ".hh", ".cpp", ".hpp", ".cxx", ".hxx", ".c++", ".h++", ".cppm", ".ixx", ".inl", ".ipp",
                      ".tpp", ".cu", ".m", ".mm"})


class CitationError(Exception):
    """The map cannot be read, or the output not written: exit 1."""


def digest(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _is_hash(value) -> bool:
    return isinstance(value, str) and _HASH.fullmatch(value) is not None


def line_digest(line: str) -> str:
    return digest(line.encode("utf-8", "surrogateescape"))


def _letter(char: str) -> bool:
    return char.isalnum() or char in "_$"


def _joins(char: str) -> bool:
    """Whether `char` is a mark, or a joiner: part of the word whose letter it follows (Hindi), and of none after an emoji."""
    return char in "\u200c\u200d" or unicodedata.category(char)[0] == "M"


def _in_word(line: str, at: int) -> bool:
    """Whether the character at `at` belongs to a word."""
    while at >= 0 and _joins(line[at]):
        at -= 1
    return at >= 0 and _letter(line[at])


def parts_of(name, in_c: bool = False) -> list[str]:
    """The parts of an export's name, its own last; [] for one that cannot be looked for (`in_c`: in a C or C++ file)."""
    name, before = _RETURNS.sub("", name.strip()) if isinstance(name, str) else "", None
    name, bare = _RECEIVER.sub(r"\1", name).replace("::<", "<"), name.endswith("operator")  # Rust's `foo::<T>()`
    while name != before:
        name, before = _GROUP.sub("\0", name), name
    name = _GROUPS.sub("", name)
    name = arity[1] if (arity := _ARITY.fullmatch(name)) else name
    shape = "".join("a" if _letter(char) or _joins(char) else char for char in name)
    if not _NAME.fullmatch(shape) or name.endswith("::class"):
        return []
    parts = [part for part in re.split(_SEPARATORS, name.removeprefix("@")) if part]
    own = parts[-1]
    if own.rstrip("!") == "operator" and (in_c or not bare):
        return []
    return [] if own == "default" or own.isdigit() else parts


def _holds(line: str, part: str) -> bool:
    """Whether `part` stands in `line` as a whole word."""
    at = line.find(part)
    while at >= 0:
        end = at + len(part)
        if not _in_word(line, at - 1) and not (end < len(line) and _in_word(line, end)):
            return True
        at = line.find(part, at + 1)
    return False


def _nearest(numbers: list[int], line: int | None) -> int | None:
    return min(numbers, key=lambda number: abs(number - (line or number)), default=None)


class File:
    """A cited file as it stands: its hash, and its lines or, in `state`, why it has none."""

    def __init__(self, path: Path) -> None:
        self.digest, self.lines, self.state, self._naming = None, [], None, {}
        self.rust, self.in_c = path.suffix == ".rs", path.suffix.lower() in C_FAMILY
        try:
            if not stat.S_ISREG(os.stat(path).st_mode):
                raise FileNotFoundError
            data = path.read_bytes().removeprefix(b"\xef\xbb\xbf").replace(b"\r\n", b"\n").replace(b"\r", b"\n")
        except (FileNotFoundError, NotADirectoryError):
            self.state = NOT_THERE
        except (OSError, ValueError):
            self.state = UNREADABLE
        else:
            self.digest = digest(data)
            if b"\0" in data:
                self.state = NO_TEXT
            else:
                self.lines = [" ".join(line.split()) for line in data.decode("utf-8", "surrogateescape").split("\n")]
        self.at: dict[str, list[int]] = {}
        for number, line in enumerate(self.lines, 1):
            self.at.setdefault(line_digest(line), []).append(number)

    def naming(self, parts: list[str]) -> list[int]:
        """The lines that hold the export's own name, the last of `parts`."""
        if not parts:
            return []
        own = parts[-1]
        if own not in self._naming:
            macro = own[:-1] if self.rust and own.endswith("!") else None
            self._naming[own] = [number for number, line in enumerate(self.lines, 1) if _holds(line, own)
                                 or macro and _holds(line, macro) and _MACRO_LINE.match(line)]
        return self._naming[own]

    def cited(self, line: int | None, parts: list[str]) -> str:
        """The text of the line a record cites (see the module's docstring), "" when the file has none."""
        text = self.lines[line - 1] if line and line <= len(self.lines) else ""
        if parts:
            named = self.naming(parts)
            if not named:
                return ""
            if not any(_holds(text, part) for part in parts):
                return self.lines[_nearest(named, line) - 1]
        return text


def records_of(provenance: dict, root: Path) -> tuple[list[tuple[dict, dict]], dict[str, File]]:
    """Each entry with its record, and each cited file that lies in the project."""
    entries, records, files = provenance.get("entries"), [], {}
    top = Path(os.path.abspath(root))
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict):
            continue
        file, line = entry.get("source_file"), entry.get("source_line")
        file = file.strip().replace("\\", "/") if isinstance(file, str) else ""
        path = Path(os.path.abspath(top / file))
        if file and path.is_relative_to(top):
            file = path.relative_to(top).as_posix()
            if file not in files:
                files[file] = File(path)
        records.append((entry, {"name": entry.get("export_name"), "source_library": entry.get("source_library"),
                                "file": file or None, "line": line if type(line) is int and line > 0 else None}))
    return records, files


def stamp(provenance: dict, root: Path) -> dict:
    """Write the hashes into the map; returns what was recorded."""
    records, files = records_of(provenance, root)
    for entry, record in records:
        file = files.get(record["file"])
        text = file.cited(record["line"], parts_of(record["name"], file.in_c)) if file else ""
        entry["source_line_hash"] = line_digest(text) if text else None
    provenance["cited_files"] = {file: files[file].digest for file in sorted(files)}
    return {"entries": len(records), "recorded": sum(entry["source_line_hash"] is not None for entry, _ in records),
            "cited_files": len(files)}


def library_versions(action: str, *args) -> tuple:
    """(what `record` or `compare` of skf-library-versions.py beside this script gives, None), or (None, why it gives
    nothing): no build and no audit stops for a version."""
    path = Path(__file__).resolve().with_name("skf-library-versions.py")
    try:
        spec = importlib.util.spec_from_file_location("skf_library_versions", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    except Exception:  # noqa: BLE001
        return None, (f"{path.name}, or a script it loads, is missing or does not load: ask the bmad skill to run "
                      "bmad setup skf")
    try:
        return getattr(module, action)(*args), None
    except Exception:  # noqa: BLE001
        return None, "the stack holds no versions this release of Skill Forge can compare: build the stack again"


def _today(file: File, parts: list[str]) -> str:
    named = file.naming(parts)
    if file.state or not named:
        return file.state or (NOT_NAMED if parts else "the file is there; its name cannot be looked for")
    more = f" and {len(named) - 10} more" if len(named) > 10 else ""
    return f"line {named[0]} names it" if len(named) == 1 else f"lines {', '.join(map(str, named[:10]))}{more} name it"


def _not_installed(path: str, file: File) -> bool:
    """Whether a cited file is gone from a folder that package managers fill, which says nothing about the project."""
    return file.state == NOT_THERE and not INSTALLED.isdisjoint(path.split("/")[:-1])


def compare(record: dict, line_hash, file_hash, file: File | None) -> dict:
    """One record's row (see the module's docstring)."""
    row = {**record, "status": "not_compared", "why": None, "today": None}
    if file is None:
        return {**row, "why": "the path leads out of the project" if record["file"] else "the record names no file"}
    parts = parts_of(record["name"], file.in_c)
    row["today"] = _today(file, parts)
    if line_hash is None and (file_hash is None or _is_hash(file_hash)):
        return {**row, "why": "when the stack was built, " + (
            "its file could not be read" if file_hash is None else "no line of its file named it" if parts else
            "it cited no line that holds text")}
    if not (_is_hash(line_hash) and _is_hash(file_hash)):
        return {**row, "why": "the stack does not hold its text"}
    if file.state in (UNREADABLE, NO_TEXT):
        return {**row, "why": "there is no text to compare with today"}
    if _not_installed(record["file"], file):
        return {**row, "why": "its file is gone, and it lay in a folder that package managers fill"}
    if file.digest != file_hash:  # an unchanged file never lost the name, whatever a later release reads as one
        if file.state or (parts and not file.naming(parts)):
            return {**row, "status": "missing", "why": f"its file {'named it' if parts else 'was there'} when the stack was built"}
        if line_hash not in file.at:
            return {**row, "status": "changed"}
    if line_hash in file.at:
        row["today"] = f"line {_nearest(file.at[line_hash], record['line'])} reads the same"
    return {**row, "status": "same"}


def _beside(stats: dict, unread: tuple[int, int]) -> str:
    """What the drift score leaves out, the manifests `unread` today and at the build only included, for the line it
    stands on; "" for nothing."""
    changed, skipped, unseen, files = (stats[key] for key in ("changed", "not_compared", "not_found_today", "files_changed"))
    parts = [f"{changed} of {stats['total']} citations {'reads' if changed == 1 else 'read'} differently" if changed else "",
             f"{skipped} of {stats['total']} citations not compared" + (f" ({unseen} not found today)" if unseen else "")
             if skipped else "",
             f"{files} of {stats['files_compared']} cited files {'has' if files == 1 else 'have'} changed since the build"
             if files else ""]
    libraries = stats["libraries"]
    if libraries is None:
        parts.append("library versions not compared")
    else:
        inside, skipped, total = libraries["changed"], libraries["not_compared"], libraries["total"]
        parts += [f"{inside} of {total} libraries changed inside one major version" if inside else "",
                  f"{skipped} of {total} library versions not compared" if skipped else "",
                  *(f"{count} {'manifest' if count == 1 else 'manifests'} not read{when}" if count else ""
                    for count, when in zip(unread, ("", " when the stack was built")))]
    return ", ".join(filter(None, parts))


def audit(provenance: dict, root: Path) -> dict:
    records, files = records_of(provenance, root)
    then = provenance.get("cited_files")
    then = then if isinstance(then, dict) else {}
    rows = [compare(record, entry.get("source_line_hash", ""), then.get(record["file"], ""), files.get(record["file"]))
            for entry, record in records]
    compared = [file for file in files if _is_hash(then.get(file)) and files[file].state != UNREADABLE
                and not _not_installed(file, files[file])]
    changed = [file for file in compared if files[file].digest != then[file]]
    stats = {"total": len(rows), **{status: sum(row["status"] == status for row in rows) for status in STATUSES},
             "not_found_today": sum(row["status"] == "not_compared" and row["today"] in (NOT_THERE, NOT_NAMED) for row in rows),
             "files_compared": len(compared), "files_changed": len(changed)}
    named = {name for _, record in records if (name := record["source_library"]) and isinstance(name, str)}
    found, why = library_versions("compare", provenance.get("library_versions"), root, named)
    libraries, notes, quiet, unread = found or (None, [why], [], (0, 0))
    stats["libraries"] = None if libraries is None else {"total": len(libraries), **{
        status: sum(row["status"] == status for row in libraries) for status in ("moved", "not_compared", "changed", "same")}}
    left_out = {f"{row['file'] or row['name']}: {row['why']}" for row in rows if row["status"] == "not_compared"}
    count = len(rows) - stats["not_compared"]
    warnings = [f"citations_not_compared: {stats['not_compared']} of {len(rows)}"] if count < len(rows) else []
    if libraries and stats["libraries"]["not_compared"]:
        warnings.append(f"library_versions_not_compared: {stats['libraries']['not_compared']} of {len(libraries)}")
    warnings += [f"library_versions_not_compared: {note}" for note in notes]
    return _safe({
        "built": provenance.get("generated_at"), "compared": count, "not_compared": sorted(left_out),
        "warnings": warnings, "stats": stats, "beside_score": _beside(stats, unread), "files_changed": sorted(changed),
        "libraries": libraries, "library_notes": [*notes, *quiet],
        "records": sorted(rows, key=lambda row: row["today"] not in (NOT_THERE, NOT_NAMED))})


def _safe(value):
    """The same with each text in UTF-8: a path that is not would stop the emitter and the report's tables."""
    if isinstance(value, dict):
        return {key: _safe(each) for key, each in value.items()}
    if isinstance(value, list):
        return [_safe(each) for each in value]
    return value.encode("utf-8", "backslashreplace").decode() if isinstance(value, str) else value


def _write_map(path: Path, provenance: dict) -> None:
    """Write the map back through skf-atomic-write.py beside this script."""
    data = (json.dumps(provenance, indent=2, ensure_ascii=False) + "\n").encode("utf-8", "backslashreplace")
    helper = Path(__file__).resolve().with_name("skf-atomic-write.py")
    done = subprocess.run([sys.executable, str(helper), "write", "--target", str(path)], input=data,
                          capture_output=True, check=False)
    if done.returncode:
        raise CitationError(f"Cannot write output: {(done.stderr or done.stdout).decode('utf-8', 'replace').strip()}")


def _write(path: str, data) -> None:
    try:
        Path(path).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    except OSError as exc:
        raise CitationError(f"Cannot write output: {exc}") from None


def _read(path: str, what: str) -> dict:
    try:
        data = json.loads(Path(path).read_bytes().decode("utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise CitationError(f"the {what} {path} cannot be read: {exc}") from None
    if not isinstance(data, dict):
        raise CitationError(f"the {what} {path} is not a JSON object")
    return data


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in (("versions", "record the version of each library the stack describes"),
                       ("stamp", "record the hash of each cited line and file in the map"),
                       ("compare", "compare each cited line, and each library's version, with the project now")):
        command = commands.add_parser(name, help=text, description=text)
        command.add_argument("input", help="the run's extraction-bundle.json" if name == "versions" else
                             "the stack's provenance-map.json")
        command.add_argument("--project-root", required=True, help="the folder each source_file is relative to")
        if name == "versions":
            command.add_argument("--scan-root", required=True,
                                 help="the folder whose manifests the run scanned, relative to the project root")
        if name == "stamp":
            command.add_argument("--versions-file", help="the file `versions` wrote, copied into the map")
        else:
            command.add_argument("-o", "--output", required=True, help="the JSON file to write")
    args = parser.parse_args(argv)
    try:
        if args.command == "versions":  # what an earlier call left must not pass for this one's
            try:
                Path(args.output).unlink(missing_ok=True)
            except OSError as exc:
                raise CitationError(f"Cannot write output: {exc}") from None
        if not args.project_root or not Path(args.project_root).is_dir():
            raise CitationError(f"the project root {args.project_root!r} is not a folder")
        given = _read(args.input, "extraction bundle" if args.command == "versions" else "provenance map")
        root = Path(args.project_root)
        if args.command == "versions":
            found = given.get("per_library_extractions")
            names = [each.get("library") for each in found if isinstance(each, dict)] if isinstance(found, list) else []
            versions, why = library_versions("record", root, args.scan_root, names)
            if versions is None or not versions["libraries"] or "." in versions["unread"]:
                raise CitationError(why or (
                    f"the scan root {args.scan_root!r} is no folder of the project" if versions["libraries"] else
                    "per_library_extractions[] of the bundle gives no `library`"))
            _write(args.output, versions)
            result = {"output": args.output, "libraries": len(versions["libraries"]),
                      "unread_manifests": library_versions("unread_manifests", versions)[0]}
        elif args.command == "stamp":
            result = stamp(given, root)
            try:
                versions = _read(args.versions_file, "library versions") if args.versions_file else {}
            except CitationError:
                versions = {}
            if versions.get("reader") and versions.get("libraries"):
                given["library_versions"] = versions
            result["library_versions"] = bool(given.setdefault("library_versions", None))
            _write_map(Path(args.input), given)
        else:
            whole = audit(given, root)
            result = {"output": args.output, **{
                key: whole[key] for key in ("compared", "not_compared", "warnings", "stats", "beside_score")}}
            _write(args.output, whole)
    except CitationError as exc:
        print(json.dumps({"status": "error", "error": str(exc)}))
        return 1
    print(json.dumps({"status": "ok", **result}))
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    sys.exit(main())
