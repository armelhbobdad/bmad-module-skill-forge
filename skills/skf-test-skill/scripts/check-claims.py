#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Advisory claim checks: the deterministic slice of Claim Check.

Test Skill runs this after its other checks (report.md §4c). It reads the
skill package alone, runs no model and fetches nothing, and looks for three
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

  * history-as-present ("history stated as present"): a sentence that gives
    a changelog or release-notes fact, names a version older than the pinned
    one and states it as current behavior, while the package's own note for
    a later version (up to the pin) says that behavior changed. A version
    label, a "T2-past" or history heading, or a past-tense sentence is
    history already; a sentence whose change note is in the same paragraph
    has its correction beside it. Nothing else is flagged: whether an old
    note still holds without such a note is a judgment, which Claim Check's
    judged checks (14.2) make.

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
    "checked": {"self-disagreement": [...rules], "unpinned-doc-provenance": [...],
                "history-as-present": [...]},
    "skipped": ["<files left out>"],
    "counts": {"self-disagreement": N, "unpinned-doc-provenance": N,
               "history-as-present": N, "total": N},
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

# The sibling script this loads must leave no __pycache__ in the installed skill.
sys.dont_write_bytecode = True

SHAPES = ("self-disagreement", "unpinned-doc-provenance", "history-as-present")
SHAPE_TITLES = {
    "self-disagreement": "package disagrees with itself",
    "unpinned-doc-provenance": "doc provenance not pinned",
    "history-as-present": "history stated as present",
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


CITATION_RE = re.compile(r"\[(EXT|QMD|SRC|AST|DOC):([^\]\s]*)\]")
EXT_RE = re.compile(r"\[EXT:([^\]\s]+)\]")
HEADING_RE = re.compile(r"^ {0,3}(#{1,6})\s+(.*?)\s*#*\s*$")
BULLET_RE = re.compile(r"^(\s*)(?:[-*+]|\d{1,9}[.)])\s")
CODE_SPAN_RE = re.compile(r"`[^`\n]*`")
SEMVER_RE = re.compile(r"(?<![\w.])v?(\d+)\.(\d+)\.(\d+)(?![\w-]|\.\d)")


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


def _semver(text) -> tuple[int, int, int] | None:
    if not isinstance(text, str):
        return None
    match = SEMVER_RE.search(text)
    return tuple(int(part) for part in match.groups()) if match else None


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


# --- shape 3: history stated as present ---------------------------------------

HISTORY_RULES = ("older version stated as current, contradicted by a later note",)
CHANGELOG_SOURCE_RE = re.compile(r"changelog|release|news|history|whats-new|what-s-new", re.I)
HISTORY_HEADING_RE = re.compile(
    r"history|changelog|change log|release|what changed|what's new|earlier|previous|"
    r"migration|deprecat|breaking|upgrad|\bv?\d+\.\d+\.\d+\b",
    re.I,
)
# A sentence already framed as history: a version label, a T2 history tag or
# a past-tense or bounded verb.
VERSION_LABEL_RE = re.compile(r"^\s*(?:[-*+]\s+)?\**v?\d+\.\d+\.\d+\**\s*[:)\]|-]")
HISTORY_TAG_RE = re.compile(r"\bT2[- ](?:past|future|history)\b|\bT2 history\b", re.I)
PAST_RE = re.compile(
    r"\b(?:was|were|had|did|used to|previously|formerly|until|before|prior to|up to|older|"
    r"earlier|no longer|fixed|added|introduced|removed|deprecated|changed|moved|renamed|dropped|"
    r"replaced|restored|arrived|became|began|stopped|reverted|switched)\b",
    re.I,
)
# A later note that says an earlier behavior changed: it sets the new
# behavior against the old one in so many words.
CHANGE_MARKER_RE = re.compile(
    r"\b(?:instead of|no longer|older (?:clis?|versions?|releases?|builds?)|where older|"
    r"previously|used to|in place of|rather than|replaces|replaced by|formerly)\b",
    re.I,
)
MARKER_WORDS = frozenset({"instead", "longer", "older", "previously", "rather", "place", "replaces",
                          "replaced", "formerly", "where"})
# A note must share this many content words with the sentence it corrects.
MIN_SHARED_WORDS = 3
WORD_RE = re.compile(r"[a-z][a-z-]{3,}")
STOPWORDS = frozenset("""
    about above after again against also always another anything around because been before being
    below between both cannot could does doing done down during each either else every from further
    have having here into itself just least less like many more most much must never once only other
    over same shall should since some still such than that their them then there these they this
    those through under until upon very were what when where which while will with within without
    would your yours also given gives uses used using unless whether across along among whose
    command commands flag flags option options value values default defaults file files print
    prints printed output outputs json version versions release releases changelog note notes
    every run runs running call calls called time times line lines
    exit exits exited non-zero zero error errors message messages status fail fails failed
    failing failure failures success succeed return returns
""".split())
SENTENCE_SPLIT_RE = re.compile(r"(?<=\.)\s+(?=[A-Z`(\[])")
CLAUSE_SPLIT_RE = re.compile(r"(?<=\.)\s+(?=[A-Z`(\[])|(?<=;)\s+")


def _blocks(package, rel: str):
    """Yield (first line number, text, heading) for each paragraph, list item
    or table row of a file outside code fences."""
    heading = ""
    current: list[tuple[int, str]] = []

    def flush():
        if current:
            yield current[0][0], " ".join(text.strip() for _, text in current), heading

    for line_no, line in package.prose(rel):
        h = HEADING_RE.match(line)
        if h:
            yield from flush()
            current = []
            heading = h.group(2)
            continue
        if not line.strip():
            yield from flush()
            current = []
            continue
        if line.lstrip().startswith("|"):
            yield from flush()
            current = []
            yield line_no, line.strip(), heading
            continue
        bullet = BULLET_RE.match(line)
        if bullet and len(bullet.group(1)) < 2:
            yield from flush()
            current = [(line_no, line)]
            continue
        current.append((line_no, line))
    yield from flush()


def _versions(text: str) -> list[tuple[int, int, int]]:
    """The x.y.z versions a text names outside code spans and citations."""
    plain = CITATION_RE.sub(" ", CODE_SPAN_RE.sub(" ", text))
    return [tuple(int(p) for p in m.groups()) for m in SEMVER_RE.finditer(plain)]


def _content_words(text: str, ignore: frozenset = frozenset()) -> set[str]:
    """The words two sentences about one behavior would share: no stopword, no
    change-marker word and none of `ignore` (the skill's own name)."""
    plain = CITATION_RE.sub(" ", text).lower()
    words = set()
    for word in WORD_RE.findall(plain):
        word = word.strip("-")
        if len(word) < 4 or word in STOPWORDS or word in MARKER_WORDS or word in ignore:
            continue
        words.add(word[:-1] if word.endswith("s") and len(word) > 4 else word)
    return words


def _fmt(version: tuple[int, int, int]) -> str:
    return ".".join(str(part) for part in version)


def history_findings(package) -> list[dict]:
    pin = _semver(package.metadata.get("version"))
    if pin is None:
        return []
    name = package.metadata.get("name") if isinstance(package.metadata.get("name"), str) else ""
    ignore = frozenset(part for part in re.split(r"[-_\s]+", (name or package.root.name).lower()) if part)
    candidates = []
    notes = []  # (file, block line, block index, sentence, versions up to the pin)
    for rel in package.ordered_files():
        for block_no, (line_no, text, heading) in enumerate(_blocks(package, rel)):
            if not [v for v in _versions(text) if v <= pin]:
                continue
            for sentence in SENTENCE_SPLIT_RE.split(text):
                in_pin = [v for v in _versions(sentence) if v <= pin]
                if in_pin and CHANGE_MARKER_RE.search(CITATION_RE.sub(" ", sentence)):
                    notes.append((rel, line_no, block_no, sentence, in_pin))
            if HISTORY_HEADING_RE.search(heading) or HISTORY_TAG_RE.search(text):
                continue
            sources = [m.group(2) for m in CITATION_RE.finditer(text)]
            if not any(CHANGELOG_SOURCE_RE.search(src) for src in sources):
                continue
            for clause in CLAUSE_SPLIT_RE.split(text):
                older = [v for v in _versions(clause) if v < pin]
                if not older or VERSION_LABEL_RE.match(clause) or PAST_RE.search(
                        CITATION_RE.sub(" ", CODE_SPAN_RE.sub(" ", clause))):
                    continue
                candidates.append((rel, line_no, block_no, clause, min(older)))
    findings = []
    for rel, line_no, block_no, clause, old in candidates:
        words = _content_words(clause, ignore)
        beside, elsewhere = False, None
        for note_rel, note_line, note_block, note_text, note_versions in notes:
            later = [v for v in note_versions if old < v <= pin]
            if not later or note_text.strip() == clause.strip():
                continue
            shared = words & _content_words(note_text, ignore)
            if len(shared) < MIN_SHARED_WORDS:
                continue
            if note_rel == rel and note_block == block_no:
                beside = True  # the correction sits in the same paragraph
                break
            if elsewhere is None:
                elsewhere = (note_rel, note_line, max(later), shared)
        if beside or elsewhere is None:
            continue
        note_rel, note_line, later, shared = elsewhere
        findings.append(_finding(
            "history-as-present", HISTORY_RULES[0], rel, line_no, clause,
            f"states a {_fmt(old)} changelog fact as current behavior, but the package's own "
            f"{_fmt(later)} note at {note_rel}:{note_line} says it changed (shared terms: "
            f"{', '.join(sorted(shared)[:5])}); the skill pins {_fmt(pin)}",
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
    findings += history_findings(package)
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
            "history-as-present": list(HISTORY_RULES) if _semver(package.metadata.get("version")) else [],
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
            "self-disagreement, unpinned doc provenance and history stated as present. "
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
