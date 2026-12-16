#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Advisory claim checks: the deterministic slice of Claim Check.

Test Skill runs this after its other checks (report.md §4c). It reads the
skill package alone, runs no model and fetches nothing, and looks for two
shapes of wrong claim that a script can find with no judgment:

  * self-disagreement ("package disagrees with itself"): a count the package
    states in prose that its own metadata.json, the annotations it carries or
    a list it holds in full contradicts. check-metadata-coherence.py
    --skill-dir owns these rules; this script runs them.

  * unpinned-doc-provenance ("doc provenance not pinned"): a cited
    documentation URL that cannot be re-read at the version the skill pins.
    A doc_sources entry of metadata.json, or an [EXT:url] citation, that
    reads a repository at a moving branch (main, master, trunk, develop,
    HEAD, or any refs/heads/ branch); and an [EXT:url] citation of a docs
    site whose path names no version and that no doc_sources entry records
    with a content hash and a fetch date. A URL at a tag or a commit is
    pinned, and so is a fetched page doc_sources records with its hash and
    date (how a docs-only skill pins its pages).

Every finding is advice. Nothing here reaches the gap ledger, the score, the
hard gate, the verdict or the exit code: the report gets a section of its
own, and each finding becomes one `claim-check` warning in the result
envelope.

CLI:
  uv run check-claims.py --skill-dir <package> [--report <report.md>]
                         [--warnings-file <warnings.json>] [--output <result.json>]

  --report         write the "## Claim Checks (advisory)" section into this
                   report: in place of the section a run already wrote, else
                   at the end
  --warnings-file  write a JSON array of the envelope warnings, one per
                   finding (at most MAX_WARNINGS, then one line that counts
                   the rest), for the emitter's `record --warnings-file`
  --output         write the result object to this file as well as stdout

Output (stdout, one object):
  {
    "advisory": true,
    "skillDir": "<package>",
    "pin": "<version the package pins, or null>",
    "checked": {"self-disagreement": [...rules], "unpinned-doc-provenance": [...]},
    "skipped": ["<files left out>"],
    "counts": {"self-disagreement": N, "unpinned-doc-provenance": N, "total": N},
    "findings": [{"shape", "rule", "file", "line", "reason", "excerpt"}, ...]
  }

Exit codes:
  0: the checks ran (findings or none)
  1: an output file could not be written, or the sibling script is missing
  2: usage error, or the folder holds no SKILL.md
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

SHAPES = ("self-disagreement", "unpinned-doc-provenance")
SHAPE_TITLES = {
    "self-disagreement": "package disagrees with itself",
    "unpinned-doc-provenance": "doc provenance not pinned",
}
SECTION_HEADING = "## Claim Checks (advisory)"
# Branch names that move: a URL or a source ref at one cannot be re-read at a version.
MOVING_BRANCHES = frozenset({"main", "master", "trunk", "develop", "HEAD"})
WARNING_CODE = "claim-check"
MAX_WARNINGS = 20

# --- package reading (shared with check-metadata-coherence.py) ---------------

_COHERENCE = None


def coherence():
    """check-metadata-coherence.py, loaded once from beside this script."""
    global _COHERENCE
    if _COHERENCE is None:
        path = Path(__file__).resolve().parent / "check-metadata-coherence.py"
        spec = importlib.util.spec_from_file_location("skf_check_metadata_coherence", path)
        if spec is None or spec.loader is None or not path.is_file():
            raise FileNotFoundError(f"check-metadata-coherence.py not found beside {Path(__file__).name}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _COHERENCE = module
    return _COHERENCE


EXT_RE = re.compile(r"\[EXT:([^\]\s]+)\]")


def _excerpt(line: str) -> str:
    return coherence()._excerpt(line)


def _finding(shape: str, rule: str, rel: str, line_no: int, line: str, reason: str) -> dict:
    return {
        "shape": shape,
        "rule": rule,
        "file": rel,
        "line": line_no,
        "reason": reason,
        "excerpt": _excerpt(line),
    }


def _pin_label(meta: dict) -> str | None:
    """The version the package pins, as a reader would name it: its source
    ref when that is a tag, else its source commit, else its version."""
    ref = meta.get("source_ref")
    if isinstance(ref, str) and ref.strip() and ref.strip().lower() not in {b.lower() for b in MOVING_BRANCHES}:
        ref = ref.strip()
        return ref[:12] if re.fullmatch(r"[0-9a-f]{13,40}", ref) else ref
    commit = meta.get("source_commit")
    if isinstance(commit, str) and commit.strip():
        return commit.strip()[:12]
    version = meta.get("version")
    if isinstance(version, str) and version.strip():
        return version.strip()
    return None


# --- shape 2: doc provenance not pinned ---------------------------------------

REPO_HOSTS = frozenset({"github.com", "www.github.com", "raw.githubusercontent.com", "gitlab.com",
                        "www.gitlab.com", "bitbucket.org", "codeberg.org"})
VERSIONED_SEGMENT_RE = re.compile(r"^v?\d+(?:\.\d+)+(?:[-+][\w.]+)?$|^\d+\.x$", re.I)
PROVENANCE_RULES = ("moving branch in doc_sources", "moving branch in a citation", "unversioned docs page")


def moving_ref(url: str) -> tuple[str, str] | None:
    """(repository, branch) when the URL reads a repository at a moving branch.

    GitHub `blob|tree|raw|edit/<ref>/`, raw.githubusercontent.com
    `/<owner>/<repo>/<ref>/` (and `refs/heads/<branch>/`, any branch),
    GitLab `/-/blob|raw|tree/<ref>/`, Bitbucket `src|raw/<ref>/`, Codeberg
    `src/branch/<branch>/`. A tag or a commit is not a moving ref.
    """
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    host = parts.netloc.lower()
    segments = [s for s in parts.path.split("/") if s]
    ref = None
    repo = "/".join(segments[:2])
    if host in ("github.com", "www.github.com"):
        if len(segments) >= 4 and segments[2] in ("blob", "tree", "raw", "edit"):
            ref = segments[3]
    elif host == "raw.githubusercontent.com":
        if len(segments) >= 3:
            if segments[2] == "refs" and len(segments) >= 5:
                if segments[3] == "heads":
                    return repo, segments[4]
                return None
            ref = segments[2]
    elif host in ("gitlab.com", "www.gitlab.com") or "/-/" in parts.path:
        if "-" in segments:
            at = segments.index("-")
            repo = "/".join(segments[:at])
            if len(segments) > at + 2 and segments[at + 1] in ("blob", "raw", "tree"):
                ref = segments[at + 2]
    elif host == "bitbucket.org":
        if len(segments) >= 4 and segments[2] in ("src", "raw"):
            ref = segments[3]
    elif host == "codeberg.org":
        if len(segments) >= 5 and segments[2] in ("src", "raw") and segments[3] == "branch":
            return repo, segments[4]
    if ref is None:
        return None
    if ref == "HEAD" or ref.lower() in {b.lower() for b in MOVING_BRANCHES if b != "HEAD"}:
        return repo, ref
    return None


def _normal_url(url: str) -> str:
    return url.split("#", 1)[0].rstrip("/")


def _is_docs_page(url: str) -> bool:
    """An http(s) page off the repository hosts whose path names no version."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return False
    if parts.netloc.lower() in REPO_HOSTS:
        return False
    return not any(VERSIONED_SEGMENT_RE.match(seg) for seg in parts.path.split("/") if seg)


def _metadata_line(package, needle: str) -> int:
    """The metadata.json line that holds `needle` (1 when none does)."""
    for i, line in enumerate(package.metadata_text.splitlines(), 1):
        if needle in line:
            return i
    return 1


def provenance_findings(package) -> list[dict]:
    meta = package.metadata
    pin = _pin_label(meta)
    if pin is None:
        return []
    findings = []
    sources = meta.get("doc_sources") if isinstance(meta.get("doc_sources"), list) else []
    hashed = set()
    moving_groups: dict[tuple[str, str], list[str]] = {}
    for entry in sources:
        if not isinstance(entry, dict) or not isinstance(entry.get("url"), str):
            continue
        url = entry["url"]
        if entry.get("content_hash") and entry.get("recorded_at"):
            hashed.add(_normal_url(url))
        moved = moving_ref(url)
        if moved:
            moving_groups.setdefault(moved, []).append(url)
    for (repo, branch), urls in moving_groups.items():
        line_no = _metadata_line(package, urls[0])
        more = f" (and {len(urls) - 1} more of its entries)" if len(urls) > 1 else ""
        findings.append(_finding(
            "unpinned-doc-provenance", "moving branch in doc_sources", "metadata.json", line_no,
            urls[0],
            f"doc_sources reads {repo} at the moving branch `{branch}`{more}, while the skill pins "
            f"{pin}: the docs it records cannot be re-read at {pin}; cite the tag or commit URL",
        ))
    # One finding per page: a citation of the same page at another anchor is
    # counted with it, and the first citation names the URL.
    cited: dict[str, list[tuple[str, int, str, str]]] = {}
    for rel in package.ordered_files():
        for line_no, line in package.prose(rel):
            for match in EXT_RE.finditer(line):
                url = match.group(1)
                cited.setdefault(_normal_url(url), []).append((url, rel, line_no, line))
    for page, places in cited.items():
        url, rel, line_no, line = places[0]
        times = f" ({len(places)} citations)" if len(places) > 1 else ""
        moved = moving_ref(url)
        if moved:
            findings.append(_finding(
                "unpinned-doc-provenance", "moving branch in a citation", rel, line_no, line,
                f"[EXT:{url}]{times} reads {moved[0]} at the moving branch `{moved[1]}`, while the "
                f"skill pins {pin}: the claim cannot be re-checked at {pin}",
            ))
        elif _is_docs_page(url) and page not in hashed:
            findings.append(_finding(
                "unpinned-doc-provenance", "unversioned docs page", rel, line_no, line,
                f"[EXT:{url}]{times} cites a docs page whose URL names no version, and no "
                f"doc_sources entry records it with a content hash and fetch date: the claim "
                f"cannot be re-checked at {pin}",
            ))
    return findings


# --- orchestration and output -------------------------------------------------


def run_checks(skill_dir) -> dict:
    """Run every claim check on one package. Raises ValueError when the folder
    holds no SKILL.md."""
    cmc = coherence()
    package = cmc.load_package(skill_dir)
    prose = cmc.prose_count_findings(package)
    findings = list(prose["findings"])
    findings += provenance_findings(package)
    order = {shape: i for i, shape in enumerate(SHAPES)}
    findings.sort(key=lambda f: (order[f["shape"]], f["file"] != "SKILL.md", f["file"], f["line"]))
    counts = {shape: sum(1 for f in findings if f["shape"] == shape) for shape in SHAPES}
    counts["total"] = len(findings)
    skipped = list(prose.get("skipped", []))
    if package.metadata_error:
        skipped.append(package.metadata_error)
    return {
        "advisory": True,
        "skillDir": str(skill_dir),
        "pin": _pin_label(package.metadata),
        "checked": {
            "self-disagreement": prose["checked"],
            "unpinned-doc-provenance": list(PROVENANCE_RULES) if _pin_label(package.metadata) else [],
        },
        "skipped": skipped,
        "counts": counts,
        "findings": findings,
    }


def _cell(text: str) -> str:
    return " ".join(str(text).split()).replace("|", "\\|")


def render_section(result: dict) -> str:
    """The report's "## Claim Checks (advisory)" section."""
    lines = [
        SECTION_HEADING,
        "",
        "Deterministic checks of the package against itself: no model ran and nothing was fetched. "
        "They are advice: no finding here changes the score, the verdict, the hard gate or the exit "
        "code, and none is in the Gap Report.",
        "",
    ]
    checked = result.get("checked", {})
    ran = [f"{SHAPE_TITLES[s]} ({', '.join(checked.get(s) or []) or 'not run: the package pins no version'})"
           for s in SHAPES]
    lines.append("- **Checked:** " + "; ".join(ran))
    if result.get("skipped"):
        lines.append("- **Left out:** " + ", ".join(_cell(s) for s in result["skipped"]))
    counts = result.get("counts", {})
    lines.append("- **Findings:** " + (", ".join(f"{SHAPE_TITLES[s]} {counts.get(s, 0)}" for s in SHAPES)))
    lines.append("")
    findings = result.get("findings") or []
    if not findings:
        lines.append("No claim-check findings.")
    else:
        lines += ["| # | Where | Shape | Finding |", "|---|---|---|---|"]
        for i, f in enumerate(findings, 1):
            lines.append(f"| {i} | `{_cell(f['file'])}:{f['line']}` | {SHAPE_TITLES[f['shape']]} | "
                         f"{_cell(f['reason'])} |")
    return "\n".join(lines) + "\n"


def warnings_for(result: dict) -> list[str]:
    """One envelope warning per finding, at most MAX_WARNINGS, then one that counts the rest."""
    findings = result.get("findings") or []
    out = [
        f"{WARNING_CODE}: {f['shape']} at {f['file']}:{f['line']}: {' '.join(f['reason'].split())}"
        for f in findings[:MAX_WARNINGS]
    ]
    if len(findings) > MAX_WARNINGS:
        out.append(f"{WARNING_CODE}: {len(findings) - MAX_WARNINGS} more findings in the report's "
                   "Claim Checks (advisory) section")
    return out


def _write_atomic(path: Path, text: str) -> None:
    path = Path(path)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent or Path(".")))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def write_section(report: Path, section: str) -> None:
    """Put the section in the report: in place of the one already there (up to
    the next level-2 heading), else at the end."""
    text = Path(report).read_bytes().decode("utf-8")
    lines = text.splitlines(keepends=True)
    start = next((i for i, line in enumerate(lines) if line.rstrip("\r\n") == SECTION_HEADING), None)
    if start is None:
        body = text if text.endswith("\n") or not text else text + "\n"
        new = body + ("\n" if body and not body.endswith("\n\n") else "") + section
    else:
        end = next((i for i in range(start + 1, len(lines))
                    if lines[i].startswith("## ") or lines[i].startswith("# ")), len(lines))
        tail = "".join(lines[end:])
        new = "".join(lines[:start]) + section + ("\n" + tail if tail else "")
    _write_atomic(Path(report), new)


def _build_parser():
    parser = argparse.ArgumentParser(
        prog="check-claims",
        description=(
            "Advisory claim checks of a skill package (Claim Check, deterministic slice): "
            "self-disagreement and unpinned doc provenance. "
            "No finding changes a score, a verdict or an exit code."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Example:\n  uv run check-claims.py --skill-dir skills/my-skill/1.0.0/my-skill --report report.md",
    )
    parser.add_argument("--skill-dir", required=True, metavar="DIR", help="The skill package (the folder with SKILL.md).")
    parser.add_argument("--report", metavar="FILE", help="Write the Claim Checks (advisory) section into this report.")
    parser.add_argument("--warnings-file", metavar="FILE",
                        help="Write the envelope warnings, a JSON array, to this file.")
    parser.add_argument("--output", metavar="FILE", help="Also write the result object to this file.")
    return parser


def main(argv=None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        result = run_checks(args.skill_dir)
    except FileNotFoundError as exc:
        print(json.dumps({"error": str(exc), "code": "HELPER_MISSING"}, indent=2))
        return 1
    except ValueError as exc:
        print(json.dumps({"error": str(exc), "code": "INVALID_INPUT"}, indent=2))
        return 2
    text = json.dumps(result, indent=2, ensure_ascii=False)
    try:
        if args.output:
            _write_atomic(Path(args.output), text + "\n")
        if args.warnings_file:
            _write_atomic(Path(args.warnings_file), json.dumps(warnings_for(result), indent=2, ensure_ascii=False) + "\n")
        if args.report:
            write_section(Path(args.report), render_section(result))
    except (OSError, UnicodeDecodeError) as exc:
        print(json.dumps({"error": f"cannot write an output file: {exc}", "code": "WRITE_FAILED"}, indent=2))
        return 1
    print(text)
    return 0


def _force_utf8(*streams) -> None:
    """Reconfigure stdout and stderr to UTF-8, keeping each stream's error handler
    (a Windows console pipes them as cp1252)."""
    for stream in streams:
        if hasattr(stream, "reconfigure"):
            errors = getattr(stream, "errors", None)
            if errors is None:
                stream.reconfigure(encoding="utf-8")
            else:
                stream.reconfigure(encoding="utf-8", errors=errors)


if __name__ == "__main__":
    _force_utf8(sys.stdout, sys.stderr)
    raise SystemExit(main())
