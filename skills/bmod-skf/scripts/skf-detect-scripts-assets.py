# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml"]
# ///
"""SKF Detect Scripts & Assets — file-level artifact detection for skill compilation.

Scans a source tree and identifies script and asset files per the detection
heuristics documented in
`skills/bmod-skf/scripts/shared/references/extraction-patterns-tracing.md` (Script/Asset
Extraction Patterns section). The output feeds `scripts_inventory[]` and
`assets_inventory[]` in the create-skill workflow's extraction inventory
(see step 3 §4c).

This script replaces ~13 lines of prose plus implicit "compute SHA-256, read
shebang, find header comments" operations that would otherwise be re-derived
by the LLM on every run.

Subcommand: a single `detect` subcommand keeps room for future extensions
(e.g., `detect-entry-points` that only parses package.json/Cargo.toml).

CLI:
  uv run skf-detect-scripts-assets.py detect <source-root> \\
      [--scripts-intent detect|none] \\
      [--assets-intent detect|none] \\
      [--brief <skill-brief.yaml>] \\
      [--max-lines 500]

--brief keeps a file only when the skill brief's scope takes it, by the
one brief-scope test of skf-classify-changed-files.py (load_scope, loaded
from this folder only when --brief is given), which update-skill's
Category A and Category D and audit-skill's Script/Asset Drift use too:
the glob rules of skf-resolve-authoritative-files.py (`**` spans any
number of folders, `*` and `?` never cross a `/`), each `scope.include`
and `scope.exclude` pattern normalized (forward slashes, no leading `./`),
and a path in scope when an include matches it and no exclude does. With
an empty `scope.include`, a path is in scope when no exclude matches it
and its extension is one the brief's `language` uses. The test runs before
the script and asset rules. The brief's intents are not read here:
--scripts-intent and --assets-intent set them. A --brief that names no
file, one that cannot be read and an empty one (an unbound brief path)
exit 1, never an unscoped run. Without --brief every file is in scope.

Detection rules — scripts:
  Directory convention: scripts/, bin/, tools/, cli/ (at any depth). A
    Python package's folder is code, not a script folder: a `.py` file
    under such a folder that holds `__init__.py` is a script only with a
    shebang, a top-level `if __name__ == "__main__":` block (either
    comparison order, parentheses allowed, never a line inside a string)
    or when it is the package's `__main__.py` (the `python -m` entry).
    is_package_module() is that rule.
  Shebang signals: #!/bin/bash, #!/usr/bin/env python|node|bash|sh, etc.
  Entry point declarations: package.json `bin`, pyproject.toml [project.scripts]
  CLI argument-parser imports are detected for the LLM-judgment tier only —
  this script flags the directory/shebang/entry-point cases that are fully
  deterministic.

Detection rules — assets:
  Directory convention: assets/, templates/, schemas/, configs/, examples/
  Pattern matches: *.schema.json (contains "$schema"), *.example,
    *.template.*, *.sample, openapi.json, *.graphql, swagger.yaml

Exclusions:
  Binary extensions: .so, .dll, .jar, .wasm, .exe, .dylib, .a, .o, .pyc,
    .class, .png, .jpg, .jpeg, .gif, .ico, .pdf, .zip, .tar, .gz, .tgz
  Generated paths: dist/, build/, .webpack/, node_modules/, __pycache__/,
    target/ (Rust), .next/, .nuxt/, out/, coverage/

file_kind() is the per-file rule: a script (is_script) before an asset
(asset_type), each asked only when its kind is on. detect() calls it with
its intents; skf-compare-file-hashes.py (audit-skill's Script/Asset Drift)
loads this file and walks with iter_files, is_binary_path,
entry_point_script_paths and file_kind, both kinds on, so audit-skill finds
the same new files update-skill's Category D finds through detect.

Size flag:
  Files >max-lines (default 500) get size_flag="oversized" but are still
  included — the caller decides whether to bundle them.

Output JSON (stdout):
  {
    "scripts_inventory": [ {name, source_file, purpose, language,
                            content_hash, confidence, lines, size_flag}, ... ],
    "assets_inventory":  [ {name, source_file, purpose, type, content_hash,
                            confidence, lines, size_flag}, ... ],
    "scripts_skipped": false,
    "assets_skipped":  false,
    "stats": { "scripts_found": N, "assets_found": M, "files_scanned": K }
  }

Confidence is always "T1-low" — file existence verified, content not
AST-analyzed. Matches the spec at extraction-patterns-tracing.md §Provenance.

Exit codes:
  0  detection succeeded (including --scripts-intent=none --assets-intent=none)
  1  user error (bad source root, malformed args, a --brief that names no
     file, cannot be read or is empty, or a scope test that cannot be
     loaded): one `error:` line on stderr
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import importlib.util
import json
import re
import sys
from pathlib import Path
from typing import Iterable

# Shipped scripts are consumer files, not a place for interpreter caches.
sys.dont_write_bytecode = True


# --------------------------------------------------------------------------
# Constants — detection rules (single source of truth)
# --------------------------------------------------------------------------


SCRIPT_DIRS = {"scripts", "bin", "tools", "cli"}
ASSET_DIRS = {"assets", "templates", "schemas", "configs", "examples"}

SHEBANG_LANGS = {
    "bash": "bash",
    "sh": "shell",
    "zsh": "zsh",
    "python": "python",
    "python2": "python",
    "python3": "python",
    "node": "javascript",
    "deno": "typescript",
    "ruby": "ruby",
    "perl": "perl",
}

EXTENSION_LANGS = {
    ".sh": "shell",
    ".bash": "bash",
    ".zsh": "zsh",
    ".py": "python",
    ".js": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".ts": "typescript",
    ".rb": "ruby",
    ".pl": "perl",
    ".go": "go",
    ".rs": "rust",
}

BINARY_EXTS = {
    ".so", ".dll", ".jar", ".wasm", ".exe", ".dylib", ".a", ".o",
    ".pyc", ".class", ".png", ".jpg", ".jpeg", ".gif", ".ico",
    ".pdf", ".zip", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".7z",
    ".woff", ".woff2", ".ttf", ".otf", ".eot",
}

# Path-segment names that mark generated/vendored output trees.
EXCLUDED_DIR_NAMES = {
    "node_modules", "__pycache__", "dist", "build", ".webpack",
    "target", ".next", ".nuxt", "out", "coverage", ".git",
    ".venv", "venv", ".tox", ".mypy_cache", ".pytest_cache",
    ".ruff_cache", ".gradle", ".idea", ".vscode",
}

ASSET_TYPE_SCHEMA = "schema"
ASSET_TYPE_TEMPLATE = "template"
ASSET_TYPE_CONFIG = "config"
ASSET_TYPE_EXAMPLE = "example"

CONFIDENCE = "T1-low"
# The fix for a helper beside this script that is missing, broken or out of date: `bmad setup skf`
# installs every file of the module root, _bmad/skf/scripts/, again.
SETUP_REMEDY = "ask the bmad skill to run bmad setup skf from the project root"


# --------------------------------------------------------------------------
# Walk + filter
# --------------------------------------------------------------------------


def iter_files(source_root: Path) -> Iterable[Path]:
    """Yield every file under source_root, skipping excluded directory trees.

    Done as a manual walk so we can prune EXCLUDED_DIR_NAMES at any depth
    without scanning their contents (Path.rglob can't prune efficiently).
    """
    stack: list[Path] = [source_root]
    while stack:
        current = stack.pop()
        try:
            entries = list(current.iterdir())
        except (PermissionError, FileNotFoundError):
            continue
        for entry in entries:
            if entry.is_symlink():
                continue
            if entry.is_dir():
                if entry.name in EXCLUDED_DIR_NAMES:
                    continue
                stack.append(entry)
            elif entry.is_file():
                yield entry


def is_binary_path(path: Path) -> bool:
    return path.suffix.lower() in BINARY_EXTS


def relative_segments(path: Path, root: Path) -> tuple[str, ...]:
    """Return path parts relative to root, dropping the filename."""
    rel = path.relative_to(root)
    return rel.parts[:-1]


def in_directory(path: Path, root: Path, dir_names: set[str]) -> bool:
    """True if any segment of path's relative dir is in dir_names."""
    return any(seg in dir_names for seg in relative_segments(path, root))


# --------------------------------------------------------------------------
# Read helpers
# --------------------------------------------------------------------------


def read_text_safe(path: Path, *, max_bytes: int | None = None) -> str | None:
    """Read text from `path` as UTF-8, returning None on decode failure
    (treated as binary). Caller can pass max_bytes to bound reads of large
    files."""
    try:
        if max_bytes is None:
            return path.read_text(encoding="utf-8")
        with path.open("rb") as fh:
            blob = fh.read(max_bytes)
        return blob.decode("utf-8")
    except (UnicodeDecodeError, OSError):
        return None


def sha256_of_file(path: Path) -> str:
    """Compute SHA-256 of file content; emits with `sha256:` prefix."""
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return "sha256:" + h.hexdigest()


def count_lines(path: Path) -> int:
    """Count newlines in the file; returns 0 if file is unreadable."""
    n = 0
    try:
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                n += chunk.count(b"\n")
    except OSError:
        return 0
    return n


# --------------------------------------------------------------------------
# Script detection
# --------------------------------------------------------------------------


_SHEBANG_RE = re.compile(rb"^#!.*?(\b(?:" + "|".join(SHEBANG_LANGS).encode() + rb")\b)")


def detect_shebang_language(path: Path) -> str | None:
    """Return language name if the file starts with a recognized shebang."""
    try:
        with path.open("rb") as fh:
            first = fh.readline(256)
    except OSError:
        return None
    if not first.startswith(b"#!"):
        return None
    match = _SHEBANG_RE.match(first)
    if not match:
        return None
    interp = match.group(1).decode()
    return SHEBANG_LANGS.get(interp)


def detect_language(path: Path, *, shebang_lang: str | None) -> str:
    """Determine the script's language for the inventory record."""
    if shebang_lang:
        return shebang_lang
    ext_lang = EXTENSION_LANGS.get(path.suffix.lower())
    if ext_lang:
        return ext_lang
    return "unknown"


def entry_point_script_paths(source_root: Path) -> set[Path]:
    """Parse package.json `bin` and pyproject.toml [project.scripts] to find
    explicit entry-point scripts. Returns absolute paths that exist on disk.

    Other manifest formats (Cargo.toml [[bin]]) are handled by directory
    convention (`src/bin/` etc.) rather than parsing — adding a Cargo parser
    is future work and not in this script's scope per the deterministic-only
    extraction rule.
    """
    found: set[Path] = set()
    found.update(_parse_package_json_bin(source_root))
    found.update(_parse_pyproject_scripts(source_root))
    return found


def _parse_package_json_bin(source_root: Path) -> Iterable[Path]:
    pkg = source_root / "package.json"
    if not pkg.is_file():
        return ()
    text = read_text_safe(pkg, max_bytes=512 * 1024)
    if text is None:
        return ()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return ()
    if not isinstance(data, dict):  # valid JSON but no object (`[]`, `null`, a number): no `bin`
        return ()
    bin_field = data.get("bin")
    if isinstance(bin_field, str):
        candidates = [bin_field]
    elif isinstance(bin_field, dict):
        candidates = [v for v in bin_field.values() if isinstance(v, str)]
    else:
        return ()
    out: list[Path] = []
    for cand in candidates:
        # bin paths are relative to package.json
        p = (source_root / cand).resolve()
        if p.is_file():
            out.append(p)
    return out


def _parse_pyproject_scripts(source_root: Path) -> Iterable[Path]:
    """Pyproject [project.scripts] points at a dotted module path, not a file
    path — we can't deterministically map `mypkg.cli:main` to a script file
    without invoking the package's installer. We instead surface the existence
    of any [project.scripts] entry as a hint by treating any file under
    `<source_root>/<top-level>/__main__.py` or files matching the cli module
    in standard layouts. To avoid speculative mapping, this function returns
    an empty set today; the directory-convention path picks up most cases
    (script-like files in scripts/ or bin/). Future work: parse setuptools
    package layout to resolve.
    """
    _ = source_root
    return ()


# The fallback for a file that does not parse: a column-0 `if` comparing
# __name__ with "__main__", either way round, parentheses allowed.
_MAIN_BLOCK_RE = re.compile(
    r"^if\s*\(?\s*(?:__name__\s*==\s*(['\"])__main__\1|(['\"])__main__\2\s*==\s*__name__)\s*\)?\s*:", re.M
)


def in_package_script_dir(path: Path, source_root: Path) -> bool:
    """True when a script folder (SCRIPT_DIRS) over `path` holds
    `__init__.py`: a Python package that happens to be named tools/, cli/,
    bin/ or scripts/, whose modules are code."""
    segments = relative_segments(path, source_root)
    return any(
        seg in SCRIPT_DIRS and source_root.joinpath(*segments[: i + 1], "__init__.py").is_file()
        for i, seg in enumerate(segments)
    )


def has_shebang(path: Path) -> bool:
    try:
        with path.open("rb") as fh:
            return fh.read(2) == b"#!"
    except OSError:
        return False


def _is_main_test(test: ast.expr) -> bool:
    """`__name__ == "__main__"` or `"__main__" == __name__`."""
    if not (isinstance(test, ast.Compare) and len(test.ops) == 1 and isinstance(test.ops[0], ast.Eq)):
        return False
    sides = (test.left, test.comparators[0])
    return (any(isinstance(s, ast.Name) and s.id == "__name__" for s in sides)
            and any(isinstance(s, ast.Constant) and s.value == "__main__" for s in sides))


def has_main_block(path: Path) -> bool:
    """True when the file holds a top-level `if __name__ == "__main__":`
    (either order, parenthesized or not). The file is parsed, so such a
    line inside a string never counts; a file that does not parse is
    matched line by line."""
    text = read_text_safe(path)
    if not text:
        return False
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return _MAIN_BLOCK_RE.search(text) is not None
    return any(isinstance(node, ast.If) and _is_main_test(node.test) for node in tree.body)


def is_package_module(path: Path, source_root: Path) -> bool:
    """True when `path` is a module of a Python package named like a script
    folder (in_package_script_dir): code, not a script, unless it runs on
    its own (a shebang, a top-level `__main__` block, or the package's
    `__main__.py`, which `python -m` runs)."""
    return (path.suffix.lower() == ".py" and in_package_script_dir(path, source_root)
            and path.name != "__main__.py" and not (has_shebang(path) or has_main_block(path)))


def is_script(path: Path, source_root: Path, *, entry_points: set[Path]) -> tuple[bool, str | None]:
    """Decide whether `path` is a script. Returns (is_script, shebang_lang)."""
    if path.resolve() in entry_points:
        return True, detect_shebang_language(path)
    if in_directory(path, source_root, SCRIPT_DIRS):
        if is_package_module(path, source_root):
            return False, None
        return True, detect_shebang_language(path)
    shebang_lang = detect_shebang_language(path)
    if shebang_lang is not None:
        return True, shebang_lang
    return False, None


# --------------------------------------------------------------------------
# Asset detection
# --------------------------------------------------------------------------


_ASSET_FILENAME_TYPE: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r".*\.schema\.json$", re.IGNORECASE), ASSET_TYPE_SCHEMA),
    (re.compile(r"^openapi\.(json|ya?ml)$", re.IGNORECASE), ASSET_TYPE_SCHEMA),
    (re.compile(r"^swagger\.(json|ya?ml)$", re.IGNORECASE), ASSET_TYPE_SCHEMA),
    (re.compile(r".*\.graphql$", re.IGNORECASE), ASSET_TYPE_SCHEMA),
    (re.compile(r".*\.template\..+$", re.IGNORECASE), ASSET_TYPE_TEMPLATE),
    (re.compile(r".*\.(example|sample)(\..+)?$", re.IGNORECASE), ASSET_TYPE_EXAMPLE),
]


def asset_type(path: Path, source_root: Path) -> str | None:
    """Return the asset type for `path` or None if it doesn't match asset rules."""
    # Pattern-based detection (works regardless of containing directory)
    for pattern, atype in _ASSET_FILENAME_TYPE:
        if pattern.match(path.name):
            return atype

    if in_directory(path, source_root, ASSET_DIRS):
        segments = set(relative_segments(path, source_root))
        if "templates" in segments:
            return ASSET_TYPE_TEMPLATE
        if "schemas" in segments:
            # JSON schema content check
            if path.suffix.lower() == ".json":
                text = read_text_safe(path, max_bytes=64 * 1024)
                if text and '"$schema"' in text:
                    return ASSET_TYPE_SCHEMA
            return ASSET_TYPE_SCHEMA
        if "configs" in segments:
            return ASSET_TYPE_CONFIG
        if "examples" in segments:
            return ASSET_TYPE_EXAMPLE
        # assets/ — type unknown, default to config (safer than template)
        return ASSET_TYPE_CONFIG
    return None


def file_kind(path: Path, source_root: Path, entry_points: set[Path], *,
              scripts: bool = True, assets: bool = True) -> tuple[str, str | None] | None:
    """What `path` is: ("script", its shebang language or None), ("asset",
    its asset type) or None. A script is never also an asset: is_script is
    asked first, when `scripts` is on, then asset_type, when `assets` is on.
    `entry_points` is entry_point_script_paths(source_root) (an empty set
    when scripts are off). The kind strings are the ones
    skf-classify-changed-files.py's Scope.wants takes."""
    if scripts:
        is_scr, shebang_lang = is_script(path, source_root, entry_points=entry_points)
        if is_scr:
            return "script", shebang_lang
    if assets:
        atype = asset_type(path, source_root)
        if atype is not None:
            return "asset", atype
    return None


# --------------------------------------------------------------------------
# Purpose extraction
# --------------------------------------------------------------------------


_HEADER_COMMENT_RE = re.compile(
    r"^\s*(?:#|//|/\*|\*)\s*(.{3,})$"
)


def extract_purpose(path: Path, *, asset_type_hint: str | None) -> str:
    """Pull a one-line purpose summary from the file's leading content.

    Heuristics (first match wins):
      - JSON schema: read top-level `title` or `description` field
      - Files with header comments: first comment line after any shebang
      - Otherwise: fall back to the filename (per spec)
    """
    if asset_type_hint == ASSET_TYPE_SCHEMA and path.suffix.lower() == ".json":
        text = read_text_safe(path, max_bytes=64 * 1024)
        if text:
            try:
                data = json.loads(text)
                for key in ("title", "description"):
                    val = data.get(key) if isinstance(data, dict) else None
                    if isinstance(val, str) and val.strip():
                        return val.strip()
            except json.JSONDecodeError:
                pass

    text = read_text_safe(path, max_bytes=4 * 1024)
    if text:
        for i, line in enumerate(text.splitlines()[:10]):
            if i == 0 and line.startswith("#!"):
                continue
            if not line.strip():
                continue
            match = _HEADER_COMMENT_RE.match(line)
            if match:
                purpose = match.group(1).strip().rstrip("*/").strip()
                if purpose:
                    return purpose

    return path.name


# --------------------------------------------------------------------------
# Build records
# --------------------------------------------------------------------------


def build_script_record(
    path: Path, source_root: Path, *, shebang_lang: str | None, max_lines: int
) -> dict:
    rel = path.relative_to(source_root).as_posix()
    lines = count_lines(path)
    return {
        "name": path.name,
        "source_file": rel,
        "purpose": extract_purpose(path, asset_type_hint=None),
        "language": detect_language(path, shebang_lang=shebang_lang),
        "content_hash": sha256_of_file(path),
        "confidence": CONFIDENCE,
        "lines": lines,
        "size_flag": "oversized" if lines > max_lines else None,
    }


def build_asset_record(
    path: Path, source_root: Path, *, atype: str, max_lines: int
) -> dict:
    rel = path.relative_to(source_root).as_posix()
    lines = count_lines(path)
    return {
        "name": path.name,
        "source_file": rel,
        "purpose": extract_purpose(path, asset_type_hint=atype),
        "type": atype,
        "content_hash": sha256_of_file(path),
        "confidence": CONFIDENCE,
        "lines": lines,
        "size_flag": "oversized" if lines > max_lines else None,
    }


# --------------------------------------------------------------------------
# Main detection
# --------------------------------------------------------------------------


def detect(
    source_root: Path,
    *,
    scripts_intent: str = "detect",
    assets_intent: str = "detect",
    scope=None,
    max_lines: int = 500,
) -> dict:
    """The inventories of `source_root`. `scope` is the brief's Scope
    (skf-classify-changed-files.py load_scope, --brief): a file it does not
    take is neither a script nor an asset. None takes every file."""
    scripts_skipped = scripts_intent == "none"
    assets_skipped = assets_intent == "none"

    scripts_inventory: list[dict] = []
    assets_inventory: list[dict] = []
    files_scanned = 0

    entry_points = (
        entry_point_script_paths(source_root) if not scripts_skipped else set()
    )

    if not scripts_skipped or not assets_skipped:
        for path in iter_files(source_root):
            files_scanned += 1
            if is_binary_path(path):
                continue
            if scope is not None and not scope.takes(path.relative_to(source_root).as_posix()):
                continue

            found = file_kind(path, source_root, entry_points,
                              scripts=not scripts_skipped, assets=not assets_skipped)
            if found is None:
                continue
            kind, detail = found
            if kind == "script":
                scripts_inventory.append(
                    build_script_record(
                        path, source_root,
                        shebang_lang=detail, max_lines=max_lines,
                    )
                )
            else:
                assets_inventory.append(
                    build_asset_record(
                        path, source_root, atype=detail, max_lines=max_lines,
                    )
                )

    # Deterministic ordering for stable diffs / cacheability
    scripts_inventory.sort(key=lambda r: r["source_file"])
    assets_inventory.sort(key=lambda r: r["source_file"])

    return {
        "scripts_inventory": scripts_inventory,
        "assets_inventory": assets_inventory,
        "scripts_skipped": scripts_skipped,
        "assets_skipped": assets_skipped,
        "stats": {
            "scripts_found": len(scripts_inventory),
            "assets_found": len(assets_inventory),
            "files_scanned": files_scanned,
        },
    }


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


_SIBLINGS: dict[str, object] = {}


def _sibling(filename: str):
    """A helper installed beside this script, loaded once as a module:
    skf-classify-changed-files.py, whose load_scope is --brief's scope
    test (it loads skf-resolve-authoritative-files.py beside it). Raises
    whatever loading it raises."""
    module = _SIBLINGS.get(filename)
    if module is None:
        path = Path(__file__).resolve().parent / filename
        name = "skf_" + filename.removeprefix("skf-").removesuffix(".py").replace("-", "_")
        spec = importlib.util.spec_from_file_location(name, path)
        if spec is None or spec.loader is None or not path.is_file():
            raise ImportError(f"{filename} not found beside {Path(__file__).name}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _SIBLINGS[filename] = module
    return module


def _error(message: str) -> int:
    """`message` as one `error:` line on stderr (a YAML error spans several
    lines: each line break and the space around it becomes one space); exit 1."""
    print("error: " + re.sub(r"\s*[\r\n]\s*", " ", message.strip("\r\n")), file=sys.stderr)
    return 1


def load_brief_scope(brief: str):
    """--brief's Scope. Raises ValueError for an empty value, a brief that
    names no file or cannot be read, and a scope test that cannot be loaded
    (a classifier or resolver missing, out of date or failing)."""
    if not brief.strip():
        raise ValueError("--brief is empty (an unbound brief path?): pass the brief, or leave --brief out")
    try:
        return _sibling("skf-classify-changed-files.py").load_scope(Path(brief))
    except ValueError:  # a brief it cannot find or read
        raise
    except Exception as exc:  # whatever the scope test raises, the run reports it on one line
        raise ValueError(f"cannot load the brief's scope test beside {Path(__file__).name}: {exc}; "
                         f"{SETUP_REMEDY}") from exc


def _cmd_detect(args: argparse.Namespace) -> int:
    source_root = Path(args.source_root).resolve()
    if not source_root.is_dir():
        return _error(f"source root not a directory: {source_root}")
    if args.scripts_intent not in ("detect", "none"):
        return _error("--scripts-intent must be detect|none")
    if args.assets_intent not in ("detect", "none"):
        return _error("--assets-intent must be detect|none")
    scope = None
    if args.brief is not None:
        try:
            scope = load_brief_scope(args.brief)
        except ValueError as exc:
            return _error(str(exc))

    result = detect(
        source_root,
        scripts_intent=args.scripts_intent,
        assets_intent=args.assets_intent,
        scope=scope,
        max_lines=args.max_lines,
    )
    json.dump(result, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="skf-detect-scripts-assets",
        description="Detect script and asset files in a source tree per SKF extraction rules.",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("detect", help="scan a source tree and emit inventory JSON")
    p.add_argument("source_root", help="path to the source tree root")
    p.add_argument(
        "--scripts-intent",
        default="detect",
        help="detect|none (default: detect)",
    )
    p.add_argument(
        "--assets-intent",
        default="detect",
        help="detect|none (default: detect)",
    )
    p.add_argument(
        "--brief",
        default=None,
        metavar="BRIEF",
        help="the skill brief (skill-brief.yaml): detect only in the files its scope takes",
    )
    p.add_argument(
        "--max-lines",
        type=int,
        default=500,
        help="files above this line count get size_flag='oversized' (default: 500)",
    )
    p.set_defaults(func=_cmd_detect)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
