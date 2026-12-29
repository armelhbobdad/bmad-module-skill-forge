# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml"]
# ///
"""SKF Pre-Apply: apply known workarounds before pipeline iteration.

Loads a shared seed registry of known workarounds and optionally a project-local
registry, then scans target directory files for fingerprint matches and applies
the corresponding fixes.

The shared seed registry ships with no entry: an entry rewrites every Markdown
file under --target-dir, so one is added only with a source a reader can check
and a test of its fix. A project passes its own entries with --local-registry.

CLI:
  uv run skills/bmod-skf/scripts/skf-preapply.py \
      --target-dir <path> [--registry <path>] [--local-registry <path>] [--log-dir <path>]

Input:
  --target-dir       directory to scan for fingerprint matches (required)
  --registry         path to shared seed registry YAML (optional, defaults to
                     skills/bmod-skf/scripts/shared/_known-workarounds.yaml relative to script)
  --local-registry   path to project-local override registry YAML (optional)
  --log-dir          directory to write preapply-log.json (optional)

Output (JSON on stdout):
  {
    "applied": [{"fingerprint": "...", "fix": "...", "file": "...", "severity": "..."}],
    "skipped_count": 0,
    "registry_version": 1
  }

Exit codes:
  0  success (applied >= 0 fixes without errors)
  2  error (invalid args, missing registry, YAML parse error)
"""

from __future__ import annotations

import argparse
import contextlib
import errno
import json
import os
import re
import stat
import sys
from pathlib import Path
from typing import Any, Dict, List, NoReturn

import yaml


def _err(message: str, code: str) -> NoReturn:
    json.dump({"error": message, "code": code}, sys.stderr)
    sys.stderr.write("\n")
    sys.exit(2)


def _load_registry(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        _err(f"Registry not found: {path}", "REGISTRY_NOT_FOUND")
    try:
        text = path.read_text(encoding="utf-8")
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        _err(f"YAML parse error in {path}: {exc}", "YAML_PARSE_ERROR")
    if not isinstance(data, dict) or "workarounds" not in data:
        _err(f"Invalid registry format in {path}", "INVALID_REGISTRY")
    return data


def _merge_registries(
    shared: Dict[str, Any], local: Dict[str, Any] | None
) -> tuple[List[Dict[str, Any]], int]:
    version = shared.get("version", 1)
    by_fp: Dict[str, Dict[str, Any]] = {}
    for entry in shared.get("workarounds", []):
        by_fp[entry["fingerprint"]] = entry
    if local is not None:
        for entry in local.get("workarounds", []):
            by_fp[entry["fingerprint"]] = entry
    return list(by_fp.values()), version


# One function, held by campaign-report.py, skf-preapply.py and skf-write-skill-brief.py: keep the three identical
# (tests/bmod-skf/test_skf_in_place_writes.py pins them).
def _write_whole(path: Path, data: bytes) -> None:
    """Write `data` to `path`. When it does not fit, the earlier file stays as it was, or no file when there was none.

    The file is written in place, so it keeps its owner, mode and links. It is not emptied first: the part beyond its
    earlier end goes first, since only that part needs room, and is cut off again when it does not fit. Then the whole
    text is written from the start, so that of two runs at once one text is left whole. When that fails, on a disk that
    never writes in place, the earlier bytes are put back. What takes no such write gets the plain one, which empties
    the file first. A run killed in between can leave a mixed file.
    """
    begun = over = made = False

    def put(content: bytes, start: int = 0) -> None:
        nonlocal begun
        for _ in range(5):  # again after a cut, which may have met the text of another run
            os.lseek(fd, start, os.SEEK_SET)
            rest = memoryview(content)[start:]
            while rest:
                rest = rest[os.write(fd, rest):]  # os.write may write fewer bytes than asked
                begun = True
            if os.fstat(fd).st_size <= len(content):  # asked now, so that a cut never makes the file longer
                break
            os.ftruncate(fd, len(content))
            begun = True
        try:
            os.fsync(fd)  # some disks say only now that they are full
        except OSError as exc:
            if exc.errno not in (errno.EINVAL, errno.ENOTSUP):  # a disk that knows no fsync
                raise

    found = earlier = None
    with contextlib.suppress(FileNotFoundError):
        found = os.stat(path)
    plain = found is not None and not stat.S_ISREG(found.st_mode)  # a device or a pipe; a folder is an error
    for stream in (1, 2) if found is not None else ():  # a file that this run's own output goes to
        with contextlib.suppress(OSError):  # the stream can be closed
            plain = plain or os.path.samestat(found, os.fstat(stream))
    if plain:
        path.write_bytes(data)
        return
    with contextlib.suppress(OSError):  # no file, or one this user may only write
        earlier = path.read_bytes()
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o666)
        try:
            end = os.fstat(fd).st_size
            made = found is None and not end
            if end < len(data):
                put(data, end)
            over = True
            put(data)
        except OSError:
            with contextlib.suppress(OSError):
                if begun and os.fstat(fd).st_size > end:
                    os.ftruncate(fd, end)
            if begun and over and earlier is not None:
                with contextlib.suppress(OSError):  # the user reads the error of the write
                    put(earlier)
            raise
        finally:
            os.close(fd)
    except OSError as exc:
        try:
            if begun or exc.errno in (errno.ENOSPC, errno.EDQUOT, errno.EFBIG, errno.EIO):
                raise
            path.write_bytes(data)  # a disk that takes a file only emptied; a file that is refused is refused again
        except OSError:
            if made:
                with contextlib.suppress(OSError):
                    os.unlink(os.path.realpath(path))
            raise


def _write_text(path: Path, text: str) -> None:
    _write_whole(path, text.replace("\n", os.linesep).encode("utf-8"))


def _match_and_apply(
    workarounds: List[Dict[str, Any]], target_dir: Path
) -> tuple[List[Dict[str, Any]], int]:
    applied: List[Dict[str, Any]] = []
    skipped = 0

    md_files = sorted(target_dir.rglob("*.md"))

    for wa in workarounds:
        fp = wa["fingerprint"]
        fix = wa["fix"]
        use_regex = wa.get("regex", False)
        matched = False

        for md_file in md_files:
            content = md_file.read_text(encoding="utf-8")
            if use_regex:
                try:
                    pattern = re.compile(fp)
                except re.error as exc:
                    _err(
                        f"Invalid regex in workaround fingerprint: {exc}",
                        "INVALID_REGEX",
                    )
                if pattern.search(content):
                    new_content = pattern.sub(fix, content)
                    _write_text(md_file, new_content)
                    applied.append({
                        "fingerprint": fp,
                        "fix": fix,
                        "file": md_file.relative_to(target_dir).as_posix(),
                        "severity": wa.get("severity", "low"),
                    })
                    matched = True
            else:
                if fp in content:
                    new_content = content.replace(fp, fix)
                    _write_text(md_file, new_content)
                    applied.append({
                        "fingerprint": fp,
                        "fix": fix,
                        "file": md_file.relative_to(target_dir).as_posix(),
                        "severity": wa.get("severity", "low"),
                    })
                    matched = True

        if not matched:
            skipped += 1

    return applied, skipped


def main(argv: List[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Apply known workarounds before pipeline iteration."
    )
    parser.add_argument(
        "--target-dir", required=True, type=Path,
        help="Directory to scan for fingerprint matches",
    )
    default_registry = (
        Path(__file__).resolve().parent / "shared" / "_known-workarounds.yaml"
    )
    parser.add_argument(
        "--registry", type=Path, default=default_registry,
        help="Path to shared seed registry YAML",
    )
    parser.add_argument(
        "--local-registry", type=Path, default=None,
        help="Path to project-local override registry YAML",
    )
    parser.add_argument(
        "--log-dir", type=Path, default=None,
        help="Directory to write preapply-log.json",
    )

    args = parser.parse_args(argv)

    if not args.target_dir.is_dir():
        _err(
            f"Target directory not found: {args.target_dir}",
            "TARGET_NOT_FOUND",
        )

    shared = _load_registry(args.registry)

    local = None
    if args.local_registry is not None:
        local = _load_registry(args.local_registry)

    workarounds, version = _merge_registries(shared, local)
    applied, skipped = _match_and_apply(workarounds, args.target_dir)

    result = {
        "applied": applied,
        "skipped_count": skipped,
        "registry_version": version,
    }

    json.dump(result, sys.stdout)
    sys.stdout.write("\n")

    if args.log_dir is not None:
        args.log_dir.mkdir(parents=True, exist_ok=True)
        log_path = args.log_dir / "preapply-log.json"
        with open(
            log_path, "w", encoding="utf-8", newline="\n"
        ) as f:
            json.dump(result, f, indent=2)
            f.write("\n")


if __name__ == "__main__":
    main()
