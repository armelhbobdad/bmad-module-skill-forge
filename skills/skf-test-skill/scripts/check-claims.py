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
    HEAD, or any refs/heads/ branch on github.com or raw.githubusercontent);
    and an [EXT:url] citation of a docs site whose URL names no version and
    that no doc_sources entry records with a content hash and a fetch date.
    Pinned: a URL at a tag or a commit, a path segment that is a version
    (1.4.2, v1, 3, 1.x) or ends in @<version> (a package CDN), and a web
    archive snapshot. A docs-only skill pins each page it fetched by
    recording its hash and fetch date, so such a page is pinned at any URL,
    a branch included; a code skill's doc_sources entry on a branch is
    flagged even with a hash, since its docs can be read at its pin.

  * history-as-present ("history stated as present"): a clause that cites a
    changelog or release-notes source, names a version older than the
    pinned one and states it as current behavior, while the package's own
    note for a later version (up to the pin) says that behavior changed and
    shares three content words with it. A version label, a "T2-past" or
    history heading, a past-tense clause and a clause that states a change
    ("instead of", "no longer") are history already; a clause whose change
    note is in the same paragraph has its correction beside it. Nothing
    else is flagged: whether an old note still holds without such a note is
    a judgment, which Claim Check's judged checks (14.2) make.

  Shapes 2 and 3 do not run on a stack skill: each skill it composes pins
  its own version. Shape 3 needs a version it can compare (x.y.z or x.y,
  with an optional prerelease); the result says why a shape did not run.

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
  --warnings-file  write a JSON array of the envelope warnings, one for each
                   of the first MAX_WARNINGS findings, then one line that
                   counts the rest, for the emitter's `record --warnings-file`
  --output         write the result object to this file; stdout then carries
                   only its summary

Output (one object; with --output it goes to that file, and stdout carries
only {"advisory", "pin", "counts", "notRun", "output"}):
  {
    "advisory": true,
    "skillDir": "<package>",
    "pin": "<version the package pins, or null>",
    "checked": {"self-disagreement": [...rules], "unpinned-doc-provenance": [...],
                "history-as-present": [...]},
    "notRun": {"<shape>": "<why it did not run>"},
    "skipped": ["<files left out>"],
    "counts": {"self-disagreement": N, "unpinned-doc-provenance": N,
               "history-as-present": N, "total": N},
    "findings": [{"shape", "rule", "file", "line", "reason", "excerpt"}, ...]
  }

Exit codes (any but 0 means the checks did not run; the error object says
why in one line):
  0: the checks ran (findings or none)
  1: an output file could not be written, the sibling script is missing, or
     a check failed (CHECK_FAILED)
  2: usage error, or the folder holds no SKILL.md the checks can read (none,
     a symlink, or one over 2 MiB)
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import stat
import sys
import tempfile
from pathlib import Path
from urllib.parse import quote, urlsplit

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


# A citation, or a stack skill's "[from skill: x]" tag.
CITATION_RE = re.compile(r"\[(EXT|QMD|SRC|AST|DOC|from skill):[ \t]*([^\]\s]*)[^\]]*\]")
EXT_RE = re.compile(r"\[EXT:([^\]\s]+)\]")
LOCAL_CITATION_RE = re.compile(r"\[(?:AST|SRC)(?:-low)?:|\[from skill:")
# Linear on any line: the closing hashes are stripped in code, not by the pattern.
HEADING_RE = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]+(.*))?$")
BULLET_RE = re.compile(r"^( *)(?:[-*+]|\d{1,9}[.)])[ \t]")
CODE_SPAN_RE = re.compile(r"`[^`\n]*`")
SEMVER_RE = re.compile(r"(?<![\w.])v?(\d{1,9})\.(\d{1,9})\.(\d{1,9})(?![\w-]|\.\d)")
# A pinned version: x.y.z or x.y, with an optional prerelease or build part.
PIN_VERSION_RE = re.compile(
    r"^v?(\d{1,9})\.(\d{1,9})(?:\.(\d{1,9}))?(?:-([0-9A-Za-z.-]{1,64}))?(?:\+[0-9A-Za-z.-]{1,64})?$"
)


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


def _heading_text(match: re.Match) -> str:
    """A heading's text without its optional closing hashes."""
    text = (match.group(2) or "").strip()
    stripped = text.rstrip("#")
    if stripped != text and (not stripped or stripped[-1] in " \t"):
        text = stripped.rstrip()
    return text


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


def _pin_version(meta: dict) -> tuple[tuple[int, int, int, int] | None, str | None]:
    """The pinned version as a comparable key (major, minor, patch, 1 for a
    release or 0 for a prerelease, which comes before its release), with its
    text; (None, reason) when the package names none the rule can compare."""
    version = meta.get("version")
    if not isinstance(version, str) or not version.strip():
        return None, "the package names no version"
    match = PIN_VERSION_RE.match(version.strip())
    if not match:
        return None, f"its version {version.strip()[:40]} is not comparable"
    major, minor, patch, pre = match.groups()
    return (int(major), int(minor), int(patch or 0), 0 if pre else 1), version.strip()


def _key(version: tuple[int, int, int]) -> tuple[int, int, int, int]:
    """A release version named in the text, as a key comparable with the pin."""
    return (*version, 1)


def _is_docs_only(package) -> bool:
    """A docs-only skill: its metadata says so, or it pins no source and
    cites only documentation ([EXT:]), never source, as Test Skill's
    citation census decides."""
    meta = package.metadata
    if "docs-only" in (meta.get("scope_type"), meta.get("source_type")):
        return True
    if meta.get("source_ref") or meta.get("source_commit"):
        return False
    ext = local = False
    for rel in package.ordered_files():
        for _, line in package.prose(rel):
            ext = ext or "[EXT:" in line
            if LOCAL_CITATION_RE.search(line):
                local = True
                break
        if local:
            return False
    return ext


# --- shape 2: doc provenance not pinned ---------------------------------------

REPO_HOSTS = frozenset({"github.com", "www.github.com", "raw.githubusercontent.com", "gitlab.com",
                        "www.gitlab.com", "bitbucket.org", "codeberg.org"})
# A path segment that names a version: 1.4.2, v1.4, v1, 3, 1.x, v1.x, 2.0.0-rc.1.
VERSIONED_SEGMENT_RE = re.compile(r"^v?\d{1,9}(?:\.\d{1,9})*(?:\.x)?(?:[-+][\w.]+)?$", re.I)
# A package CDN path segment pinned to an exact version: pkg@1.4.2, spy@3.2.4.
AT_VERSION_SEGMENT_RE = re.compile(r"^[^@]+@v?\d{1,9}\.\d{1,9}\.\d{1,9}(?:[-+][\w.]+)?$", re.I)
# A web archive snapshot: /web/<timestamp>/<url>.
ARCHIVE_SNAPSHOT_RE = re.compile(r"^/web/\d{8,14}[a-z_]*/", re.I)
PROVENANCE_RULES = ("moving branch in doc_sources", "moving branch in a citation", "unversioned docs page")


def moving_ref(url: str) -> tuple[str, str] | None:
    """(repository, branch) when the URL reads a repository at a moving branch.

    GitHub `blob|tree|raw|edit|blame/<ref>/` (and `<kind>/refs/heads/<branch>/`,
    any branch), raw.githubusercontent.com `/<owner>/<repo>/<ref>/` (and
    `refs/heads/<branch>/`, any branch), GitLab `/-/blob|raw|tree/<ref>/`,
    Bitbucket `src|raw/<ref>/`, Codeberg `src/branch/<branch>/`. A tag or a
    commit is not a moving ref.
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
        if len(segments) >= 4 and segments[2] in ("blob", "tree", "raw", "edit", "blame"):
            if segments[3] == "refs":
                if len(segments) >= 6 and segments[4] == "heads":
                    return repo, segments[5]
                return None
            ref = segments[3]
    elif host == "raw.githubusercontent.com":
        if len(segments) >= 3:
            if segments[2] == "refs":
                if len(segments) >= 5 and segments[3] == "heads":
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


# Keep identical to _SHELL_READ_RE in skf-detect-docs.py (tests/bmod-skf/test_skf_merge_doc_urls.py pins the copy).
_SHELL_READ_RE = re.compile(r"[\"'`$\\\s\x00-\x1f\x7f-\x9f]")


def _normal_url(url: str) -> str:
    """The page a URL names, for matching a citation with a doc_sources entry:
    no scheme, query or fragment, the host in lower case, no trailing slash.
    skf-detect-docs.py gives a character a shell reads inside quotes
    percent-encoded, so `$state` and `%24state` name one page."""
    url = _SHELL_READ_RE.sub(lambda m: quote(m.group(), safe=""), url.strip())
    try:
        parts = urlsplit(url)
    except ValueError:
        return url.split("#", 1)[0].rstrip("/")
    return (parts.netloc.lower() + parts.path).rstrip("/")


def _is_docs_page(url: str) -> bool:
    """An http(s) page off the repository hosts whose URL names no version:
    no path segment is a version (1.4.2, v1, 3, 1.x) or ends in @<version>
    (a package CDN), and it is no web archive snapshot."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return False
    host = parts.netloc.lower()
    if host in REPO_HOSTS:
        return False
    if host.endswith("archive.org") and ARCHIVE_SNAPSHOT_RE.match(parts.path):
        return False
    segments = [seg for seg in parts.path.split("/") if seg]
    return not any(VERSIONED_SEGMENT_RE.match(seg) or AT_VERSION_SEGMENT_RE.match(seg) for seg in segments)


def _metadata_line(package, needle: str) -> int:
    """The metadata.json line that holds `needle` (1 when none does)."""
    for i, line in enumerate(package.metadata_text.splitlines(), 1):
        if needle in line:
            return i
    return 1


def provenance_findings(package) -> list[dict]:
    """A code skill's doc_sources entry or citation at a moving branch is
    flagged, hashed or not: the skill pins a version, and its docs can be
    read there. A docs-only skill pins each page it fetched by recording the
    page's content hash and fetch date in doc_sources, so such a page is
    pinned at any URL, a branch included. An unversioned docs page is pinned
    the same way for any skill."""
    meta = package.metadata
    pin = _pin_label(meta)
    if pin is None:
        return []
    docs_only = _is_docs_only(package)
    findings = []
    sources = meta.get("doc_sources") if isinstance(meta.get("doc_sources"), list) else []
    hashed = set()
    moving_groups: dict[tuple[str, str], list[str]] = {}
    for entry in sources:
        if not isinstance(entry, dict) or not isinstance(entry.get("url"), str):
            continue
        url = entry["url"]
        recorded = bool(entry.get("content_hash") and entry.get("recorded_at"))
        if recorded:
            hashed.add(_normal_url(url))
        moved = moving_ref(url)
        if moved and not (docs_only and recorded):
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
    # One finding per page: a citation of the same page at another anchor,
    # query or scheme is counted with it, and the first citation names the URL.
    cited: dict[str, list[tuple[str, str, int, str]]] = {}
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
            if docs_only and page in hashed:
                continue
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
    r"migration|deprecat|breaking|upgrad|\bv?\d{1,9}\.\d{1,9}\.\d{1,9}\b",
    re.I,
)
# A sentence already framed as history: a version label, a T2 history tag or
# a past-tense or bounded verb.
VERSION_LABEL_RE = re.compile(r"^[ \t]*(?:[-*+][ \t]+)?\**v?\d{1,9}\.\d{1,9}\.\d{1,9}\**[ \t]*[:)\]|-]")
HISTORY_TAG_RE = re.compile(r"\bT2[- ](?:past|future|history)\b|\bT2 history\b", re.I)
PAST_RE = re.compile(
    r"\b(?:was|were|had|did|used to|previously|formerly|until|before|prior to|up to|older|"
    r"earlier|no longer|fixed|added|introduced|removed|deprecated|changed|moved|renamed|dropped|"
    r"replaced|restored|arrived|became|began|stopped|reverted|switched)\b",
    re.I,
)
# A later note that says an earlier behavior changed: it sets the new
# behavior against the old one in so many words. A clause that does so is a
# change note itself, never a candidate.
CHANGE_MARKER_RE = re.compile(
    r"\b(?:instead of|no longer|older (?:clis?|versions?|releases?|builds?)|where older|"
    r"previously|used to|in place of|rather than|replaces|replaced by|formerly)\b",
    re.I,
)
MARKER_WORDS = frozenset({"instead", "longer", "older", "previously", "rather", "place", "replaces",
                          "replaced", "formerly", "where"})
# A note must share this many content words with the sentence it corrects.
MIN_SHARED_WORDS = 3
# At most this many candidates and notes are compared, so a package of
# thousands of version notes cannot stall the pass; the rest are named in
# `skipped`.
MAX_HISTORY_ITEMS = 500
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
    every run runs running call calls called time times line lines skill skills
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
            heading = _heading_text(h)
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
    """The x.y.z release versions a text names outside code spans and citations."""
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


def _fmt(version: tuple[int, ...]) -> str:
    return ".".join(str(part) for part in version[:3])


def history_findings(package, skipped: list[str] | None = None) -> list[dict]:
    pin, pin_text = _pin_version(package.metadata)
    if pin is None:
        return []
    name = package.metadata.get("name") if isinstance(package.metadata.get("name"), str) else ""
    ignore = frozenset(part for part in re.split(r"[-_\s]+", (name or package.root.name).lower()) if part)
    candidates = []
    notes = []  # (file, block line, block index, sentence, release versions up to the pin)
    over = 0
    for rel in package.ordered_files():
        for block_no, (line_no, text, heading) in enumerate(_blocks(package, rel)):
            if not [v for v in _versions(text) if _key(v) <= pin]:
                continue
            for sentence in SENTENCE_SPLIT_RE.split(text):
                in_pin = [v for v in _versions(sentence) if _key(v) <= pin]
                if in_pin and CHANGE_MARKER_RE.search(CITATION_RE.sub(" ", sentence)):
                    if len(notes) < MAX_HISTORY_ITEMS:
                        notes.append((rel, line_no, block_no, sentence, in_pin))
                    else:
                        over += 1
            if HISTORY_HEADING_RE.search(heading) or HISTORY_TAG_RE.search(text):
                continue
            sources = [m.group(2) for m in CITATION_RE.finditer(text)]
            if not any(CHANGELOG_SOURCE_RE.search(src) for src in sources):
                continue
            for clause in CLAUSE_SPLIT_RE.split(text):
                older = [v for v in _versions(clause) if _key(v) < pin]
                plain = CITATION_RE.sub(" ", CODE_SPAN_RE.sub(" ", clause))
                if not older or VERSION_LABEL_RE.match(clause) or PAST_RE.search(plain) \
                        or CHANGE_MARKER_RE.search(plain):
                    continue
                if len(candidates) < MAX_HISTORY_ITEMS:
                    candidates.append((rel, line_no, block_no, clause, min(older)))
                else:
                    over += 1
    if over and skipped is not None:
        skipped.append(f"history-as-present: {over} sentence(s) past the {MAX_HISTORY_ITEMS} it compares")
    # Index the notes by content word, so each candidate meets only the notes
    # that share a word with it.
    by_word: dict[str, list[int]] = {}
    note_words = []
    for i, (_, _, _, note_text, _) in enumerate(notes):
        words = _content_words(note_text, ignore)
        note_words.append(words)
        for word in words:
            by_word.setdefault(word, []).append(i)
    findings = []
    for rel, line_no, block_no, clause, old in candidates:
        words = _content_words(clause, ignore)
        tally: dict[int, int] = {}
        for word in words:
            for i in by_word.get(word, ()):
                tally[i] = tally.get(i, 0) + 1
        beside, elsewhere = False, None
        for i in sorted(n for n, shared in tally.items() if shared >= MIN_SHARED_WORDS):
            note_rel, note_line, note_block, note_text, note_versions = notes[i]
            later = [v for v in note_versions if _key(old) < _key(v) <= pin]
            if not later or note_text.strip() == clause.strip():
                continue
            if note_rel == rel and note_block == block_no:
                beside = True  # the correction sits in the same paragraph
                break
            if elsewhere is None:
                elsewhere = (note_rel, note_line, max(later), words & note_words[i])
        if beside or elsewhere is None:
            continue
        note_rel, note_line, later, shared = elsewhere
        findings.append(_finding(
            "history-as-present", HISTORY_RULES[0], rel, line_no, clause,
            f"states a {_fmt(old)} changelog fact as current behavior, but the package's own "
            f"{_fmt(later)} note at {note_rel}:{note_line} says it changed (shared terms: "
            f"{', '.join(sorted(shared)[:5])}); the skill pins {pin_text}",
        ))
    return findings


# --- orchestration and output -------------------------------------------------

STACK_NOT_RUN = "a stack skill: each skill it composes pins its own version"


def run_checks(skill_dir) -> dict:
    """Run every claim check on one package. Raises ValueError when the folder
    holds no SKILL.md the checks can read."""
    cmc = coherence()
    package = cmc.load_package(skill_dir)
    prose = cmc.prose_count_findings(package)
    skipped = list(prose.get("skipped", []))
    if package.metadata_error:
        skipped.append(package.metadata_error)
    findings = list(prose["findings"])
    checked = {"self-disagreement": prose["checked"]}
    not_run: dict[str, str] = {}
    pin = _pin_label(package.metadata)
    if package.is_stack():
        not_run["unpinned-doc-provenance"] = STACK_NOT_RUN
        not_run["history-as-present"] = STACK_NOT_RUN
    else:
        if pin is None:
            not_run["unpinned-doc-provenance"] = "the package pins no version"
        else:
            findings += provenance_findings(package)
        version, reason = _pin_version(package.metadata)
        if version is None:
            not_run["history-as-present"] = reason
        else:
            findings += history_findings(package, skipped)
    checked["unpinned-doc-provenance"] = [] if "unpinned-doc-provenance" in not_run else list(PROVENANCE_RULES)
    checked["history-as-present"] = [] if "history-as-present" in not_run else list(HISTORY_RULES)
    order = {shape: i for i, shape in enumerate(SHAPES)}
    findings.sort(key=lambda f: (order[f["shape"]], f["file"] != "SKILL.md", f["file"], f["line"]))
    counts = {shape: sum(1 for f in findings if f["shape"] == shape) for shape in SHAPES}
    counts["total"] = len(findings)
    return {
        "advisory": True,
        "skillDir": str(skill_dir),
        "pin": pin,
        "checked": checked,
        "notRun": not_run,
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
    not_run = result.get("notRun", {})
    ran = []
    for shape in SHAPES:
        rules = checked.get(shape) or []
        what = ", ".join(rules) if rules else f"not run: {not_run.get(shape, 'no rule applies')}"
        ran.append(f"{SHAPE_TITLES[shape]} ({what})")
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
    """One envelope warning for each of the first MAX_WARNINGS findings, then one that counts the rest."""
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
    """Write through a temporary file and a rename. The file keeps the mode it
    had (mkstemp creates its file as 0600); a new file gets the umask's."""
    path = Path(path)
    try:
        mode = stat.S_IMODE(path.stat().st_mode)
    except FileNotFoundError:
        umask = os.umask(0)
        os.umask(umask)
        mode = 0o666 & ~umask
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent or Path(".")))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def write_section(report: Path, section: str, heading: str = SECTION_HEADING) -> None:
    """Put the section in the report: in place of the one already there under
    its heading (up to the next level-2 heading), else at the end."""
    text = Path(report).read_bytes().decode("utf-8")
    lines = text.splitlines(keepends=True)
    start = next((i for i, line in enumerate(lines) if line.rstrip("\r\n") == heading), None)
    if start is None:
        body = text if text.endswith("\n") or not text else text + "\n"
        new = body + ("\n" if body and not body.endswith("\n\n") else "") + section
    else:
        end = next((i for i in range(start + 1, len(lines))
                    if lines[i].startswith("## ") or lines[i].startswith("# ")), len(lines))
        tail = "".join(lines[end:])
        new = "".join(lines[:start]) + section + ("\n" + tail if tail else "")
    _write_atomic(Path(report), new)


def summary_of(result: dict, output: str | None) -> dict:
    """What stdout carries when the full result went to --output: the counts
    report.md §4c binds, the pin and the shapes that did not run."""
    return {
        "advisory": True,
        "pin": result.get("pin"),
        "counts": result.get("counts"),
        "notRun": result.get("notRun"),
        "output": output,
    }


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
    parser.add_argument("--output", metavar="FILE",
                        help="Write the result object to this file; stdout then carries only its summary.")
    return parser


def _one_line(exc: BaseException) -> str:
    return " ".join(f"{type(exc).__name__}: {exc}".split())[:300]


def main(argv=None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        result = run_checks(args.skill_dir)
    except FileNotFoundError as exc:
        print(json.dumps({"error": str(exc), "code": "HELPER_MISSING"}, indent=2))
        return 1
    except ValueError as exc:
        print(json.dumps({"error": " ".join(str(exc).split()), "code": "INVALID_INPUT"}, indent=2))
        return 2
    except Exception as exc:  # advisory: a failed check is reported in one line, never a traceback
        print(json.dumps({"error": f"a claim check failed: {_one_line(exc)}", "code": "CHECK_FAILED"}, indent=2))
        return 1
    text = json.dumps(result, indent=2, ensure_ascii=False)
    try:
        if args.output:
            _write_atomic(Path(args.output), text + "\n")
        if args.warnings_file:
            _write_atomic(Path(args.warnings_file), json.dumps(warnings_for(result), indent=2, ensure_ascii=False) + "\n")
        if args.report:
            write_section(Path(args.report), render_section(result))
    except (OSError, UnicodeDecodeError) as exc:
        print(json.dumps({"error": f"cannot write an output file: {_one_line(exc)}", "code": "WRITE_FAILED"}, indent=2))
        return 1
    print(json.dumps(summary_of(result, args.output), indent=2) if args.output else text)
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
