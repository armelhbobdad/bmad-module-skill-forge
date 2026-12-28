# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""SKF Stack Citations: does a project still hold the lines a code-mode stack cites?

Most records of such a stack cite a line of the project that USES a library.
Nothing here asks what a record is, in any language: it compares the text
the cited line had when the stack was built with the text the file has now.

  uv run skf-stack-citations.py stamp <provenance-map.json> --project-root <dir>
  uv run skf-stack-citations.py compare <provenance-map.json> --project-root <dir>
                                        -o <stack-citations.json>

`stamp` (create-stack-skill step 7, once the map's lines are final) writes
the proof into the map, as hashes, since a line can hold a key:

  entries[].source_line_hash  sha256 of the cited line, each run of spaces as
                              one; null when the file could not be read or
                              no line there names the export
  cited_files                 {source_file: sha256 of its text, line endings
                              as one; null when it could not be read}

The cited line is the recorded one when it holds a part of the export's name,
else the nearest line that names the export (an import over several lines, a
decorator above a `def`). A file names an export when the last part of its
name (`dim` for `kleur.dim`) stands there as a whole word, comments and
strings included. `default`, and a label that is no name, name nothing: such
a record is hashed and compared by its line alone.

`compare` (audit-skill step 1d, in place of steps 2 to 4) gives each record
of `entries[]` one `status`, the first that fits:

  not_compared  the map holds no hash for the record, its path leads out of
                the project, or the file can no longer be read as text: `why`
                says which
  missing       its file is gone, or names the export nowhere now. The one
                finding (step 5: MEDIUM)
  same          the hashed text is still in the file, on any line
  changed       it is not, and the file still names the export

`today` says what the project shows now. `stats` counts the statuses, the
records not compared that the project does not show today
(`not_found_today`, listed first), the cited files whose hash could be
compared (`files_compared`) and those that differ (`files_changed`).
`beside_score` is the text that stands beside the drift score, "" when there
is nothing to add. `compared` counts the records that are not `not_compared`:
with 0 there is nothing to score, so step 1d stops the run and shows
`not_compared`, each file with its `why`. `warning` is what the run records
when the score leaves some out (`citations_not_compared: 3 of 10`), else null.
A stack built before `stamp` never gets here: skf-load-provenance.py
`baseline` stops its audit in step 1.

Exit codes: 0 written; 1 the map cannot be read, or the output not written
({"status": "error", "error"} on stdout); 2 usage.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

# Shipped scripts are consumer files, not a place for interpreter caches.
sys.dont_write_bytecode = True

STATUSES = ("missing", "changed", "not_compared", "same")
NOT_THERE, NOT_NAMED = "there is no file at this path", "the file does not name it"
UNREADABLE, NO_TEXT = "the file cannot be read", "the file is no text"
_NAME = re.compile(r"@?[\w$]+(?:-[\w$]+)*(?:[.:#/]+[\w$]+(?:-[\w$]+)*)*[!?]?")
_HASH = re.compile(r"sha256:[0-9a-f]{64}")


class CitationError(Exception):
    """The map cannot be read, or the output not written: exit 1."""


def digest(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _is_hash(value) -> bool:
    return isinstance(value, str) and _HASH.fullmatch(value) is not None


def line_digest(line: str) -> str:
    return digest(line.encode("utf-8", "surrogateescape"))


def parts_of(name) -> list[str]:
    """The parts of an export's name, its own last; [] for one that no text names."""
    if not isinstance(name, str) or not _NAME.fullmatch(name.strip()):
        return []
    parts = re.split(r"[.:#/]+", name.strip().removeprefix("@"))
    return [] if parts[-1] == "default" or parts[-1].isdigit() else parts


def _word(part: str) -> re.Pattern:
    return re.compile(rf"(?<![\w$]){re.escape(part)}(?![\w$])")


def _nearest(numbers: list[int], line: int | None) -> int | None:
    return min(numbers, key=lambda number: abs(number - (line or number)), default=None)


class File:
    """A cited file as it stands: its hash, and its lines or, in `state`, why it has none."""

    def __init__(self, path: Path) -> None:
        self.digest, self.lines, self.state, self._naming = None, [], None, {}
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
        if parts[-1] not in self._naming:
            word = _word(parts[-1])
            self._naming[parts[-1]] = [number for number, line in enumerate(self.lines, 1) if word.search(line)]
        return self._naming[parts[-1]]

    def cited(self, line: int | None, parts: list[str]) -> str:
        """The text of the line a record cites (see the module's docstring), "" when the file has none."""
        text = self.lines[line - 1] if line and line <= len(self.lines) else ""
        if parts:
            named = self.naming(parts)
            if not named:
                return ""
            if not any(_word(part).search(text) for part in parts):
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
        file = file.strip().replace("\\", "/").removeprefix("./") if isinstance(file, str) else ""
        records.append((entry, {"name": entry.get("export_name"), "source_library": entry.get("source_library"),
                                "file": file or None, "line": line if type(line) is int and line > 0 else None}))
        path = Path(os.path.abspath(top / file))
        if file and file not in files and path.is_relative_to(top):
            files[file] = File(path)
    return records, files


def stamp(provenance: dict, root: Path) -> dict:
    """Write the hashes into the map; returns what was recorded."""
    records, files = records_of(provenance, root)
    for entry, record in records:
        text = files[record["file"]].cited(record["line"], parts_of(record["name"])) if record["file"] in files else ""
        entry["source_line_hash"] = line_digest(text) if text else None
    provenance["cited_files"] = {file: files[file].digest for file in sorted(files)}
    return {"entries": len(records), "recorded": sum(entry["source_line_hash"] is not None for entry, _ in records),
            "cited_files": len(files)}


def _today(file: File, parts: list[str]) -> str:
    named = file.naming(parts)
    if file.state or not named:
        return file.state or (NOT_NAMED if parts else "the file is there")
    more = f" and {len(named) - 10} more" if len(named) > 10 else ""
    return f"line {named[0]} names it" if len(named) == 1 else f"lines {', '.join(map(str, named[:10]))}{more} name it"


def compare(record: dict, line_hash, file_hash, file: File | None) -> dict:
    """One record's row (see the module's docstring)."""
    row = {**record, "status": "not_compared", "why": None, "today": None}
    if file is None:
        return {**row, "why": "the path leads out of the project" if record["file"] else "the record names no file"}
    parts = parts_of(record["name"])
    row["today"] = _today(file, parts)
    if line_hash is None:
        return {**row, "why": "when the stack was built, its file could not be read or had no line that names it"}
    if not (_is_hash(line_hash) and _is_hash(file_hash)):
        return {**row, "why": "the stack does not hold its text"}
    if file.state in (UNREADABLE, NO_TEXT):
        return {**row, "why": "there is no text to compare with today"}
    if file.state or (parts and not file.naming(parts)):
        return {**row, "status": "missing", "why": f"its file {'named it' if parts else 'was there'} when the stack was built"}
    if line_hash in file.at:
        return {**row, "status": "same", "today": f"line {_nearest(file.at[line_hash], record['line'])} reads the same"}
    return {**row, "status": "changed"}


def _beside(stats: dict) -> str:
    """What the drift score leaves out, for the line it stands on; "" for nothing."""
    changed, skipped, unseen, files = (stats[key] for key in ("changed", "not_compared", "not_found_today", "files_changed"))
    parts = [f"{changed} of {stats['total']} cited lines {'reads' if changed == 1 else 'read'} differently" if changed else "",
             f"{skipped} of {stats['total']} cited lines not compared" + (f" ({unseen} not found today)" if unseen else "")
             if skipped else "",
             f"{files} of {stats['files_compared']} cited files {'has' if files == 1 else 'have'} changed since the build"
             if files else ""]
    return ", ".join(filter(None, parts))


def audit(provenance: dict, root: Path) -> dict:
    records, files = records_of(provenance, root)
    then = provenance.get("cited_files")
    then = then if isinstance(then, dict) else {}
    rows = [compare(record, entry.get("source_line_hash", ""), then.get(record["file"]), files.get(record["file"]))
            for entry, record in records]
    compared = [file for file in files if _is_hash(then.get(file)) and files[file].state != UNREADABLE]
    changed = [file for file in compared if files[file].digest != then[file]]
    stats = {"total": len(rows), **{status: sum(row["status"] == status for row in rows) for status in STATUSES},
             "not_found_today": sum(row["status"] == "not_compared" and row["today"] in (NOT_THERE, NOT_NAMED) for row in rows),
             "files_compared": len(compared), "files_changed": len(changed)}
    left_out = {f"{row['file'] or row['name']}: {row['why']}" for row in rows if row["status"] == "not_compared"}
    count = len(rows) - stats["not_compared"]
    return {"built": provenance.get("generated_at"), "compared": count, "not_compared": sorted(left_out),
            "warning": f"citations_not_compared: {stats['not_compared']} of {len(rows)}" if count < len(rows) else None,
            "stats": stats, "beside_score": _beside(stats), "files_changed": sorted(changed),
            "records": sorted(rows, key=lambda row: row["today"] not in (NOT_THERE, NOT_NAMED))}


def _write_map(path: Path, provenance: dict) -> None:
    """Write the map back through skf-atomic-write.py beside this script."""
    data = (json.dumps(provenance, indent=2, ensure_ascii=False) + "\n").encode("utf-8", "backslashreplace")
    helper = Path(__file__).resolve().with_name("skf-atomic-write.py")
    done = subprocess.run([sys.executable, str(helper), "write", "--target", str(path)], input=data,
                          capture_output=True, check=False)
    if done.returncode:
        raise CitationError(f"Cannot write output: {(done.stderr or done.stdout).decode('utf-8', 'replace').strip()}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in (("stamp", "record the hash of each cited line and file in the map"),
                       ("compare", "compare each cited line with the project's text now")):
        command = commands.add_parser(name, help=text, description=text)
        command.add_argument("provenance", help="the stack's provenance-map.json")
        command.add_argument("--project-root", required=True, help="the folder each source_file is relative to")
    command.add_argument("-o", "--output", required=True, help="the JSON file to write")
    args = parser.parse_args(argv)
    try:
        try:
            provenance = json.loads(Path(args.provenance).read_bytes().decode("utf-8-sig"))
        except (OSError, ValueError) as exc:
            raise CitationError(f"the provenance map {args.provenance} cannot be read: {exc}") from None
        if not isinstance(provenance, dict):
            raise CitationError(f"the provenance map {args.provenance} is not a JSON object")
        if args.command == "stamp":
            result = stamp(provenance, Path(args.project_root))
            _write_map(Path(args.provenance), provenance)
        else:
            whole = audit(provenance, Path(args.project_root))
            result = {"output": args.output, **{key: whole[key] for key in ("compared", "not_compared", "warning", "stats", "beside_score")}}
            try:
                Path(args.output).write_text(json.dumps(whole, indent=2) + "\n", encoding="utf-8")
            except OSError as exc:
                raise CitationError(f"Cannot write output: {exc}") from None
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
