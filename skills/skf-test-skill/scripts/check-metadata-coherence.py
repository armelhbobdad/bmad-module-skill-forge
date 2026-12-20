#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# ///
"""Deterministic metadata export-count coherence cross-check.

Count-drift helper for the SKF test-skill workflow (coverage-check.md §4b).
Distinct from reconcile-coverage.py (which owns the coverage *numerator*
intersection) and compute-score.py (weights + INCONCLUSIVE floor): this script
performs the §4b *count-drift* arithmetic (binning the collected export counts
into the two canonical clusters and computing the intra-cluster / cross-cluster
percentage divergences), so the "13% drift → emit / 4% → skip" decision no
longer swings between runs on an in-prompt eyeball.

It reproduces exactly the §4b operationalized checks:

  * Cluster A: public-barrel surface (`__init__.py` / `index.ts` / `lib.rs`
    re-exports): `stats.exports_public_api`, `exports[].length`.

  * Cluster B: documented surface (extracted + documented, incl. methods and
    submodule members): `stats.exports_documented`, the provenance-map
    **named-export count** (entries whose `export_name` contains `::` are
    excluded; impl-block methods roll up under an already-counted type), and
    the `confidence_distribution` sum (`t1 + t1_low + t2 + t3`).

  * Intra-cluster divergence (Medium): within a cluster with >=2 present counts,
    if the largest and smallest disagree by more than the drift threshold
    (default 10%) of the larger, emit `metadata drift: {barrel|documented-surface}
    export counts diverge`.

  * Cross-cluster divergence (Info): if both clusters resolved to a
    representative count (the higher of each cluster's present counts) and they
    differ by more than the threshold, emit `multi-denominator reporting:
    barrel vs documented surface` (expected for skills whose documented surface
    intentionally exceeds the barrel, not drift, just made auditable).

Stack skills (`skill_type == "stack"`) and reference apps
(`scope_type == "reference-app"`) are skipped: their three counts measure
intentionally *different* surfaces, so comparing them yields only false drift.

Advisory prose counts (--skill-dir). The same question, asked of the counts
the package states in prose: each count the package can settle by itself,
from its own metadata.json, the annotations it carries or a list it holds in
full, is compared with that source. No count about the upstream tool is
checked: the package cannot settle one. The findings are advice for Test
Skill's "Claim Checks (advisory)" section (check-claims.py runs this mode
with the other claim checks); they never reach the gap ledger, the score,
the hard gate or the verdict, and this mode prints a different object from
the count-drift check above. The rules:

  * tier count: a SKILL.md line that gives "N T1", "N T1-low", "N T2" or
    "N T3" for the extracted items (or "T1 (N)", "T1 (N entries)": the
    parentheses hold the count alone or with an item noun), or
    "N <items>, all T1", disagrees with
    metadata.json's `confidence_distribution` (not checked for a stack skill,
    whose distribution bins its constituents' items). A tier count followed
    by "annotations" counts annotations, not items, and is left to the T2
    rule.
  * item total: the first total such a line gives before its tier counts
    ("N exports", "N definitions", "N documented items" and the like) is none
    of the counts metadata.json records (the `stats` counts, `exports[]`,
    `ast_node_count` or the `confidence_distribution` sum). A later count on
    the line counts a subset and is not checked.
  * T2 annotations: a line says the package carries N T2 annotations while
    it carries fewer `[QMD:...]` citations than N. Each T2 annotation carries
    one. N is not compared with `confidence_distribution.t2`, which bins the
    extracted items by tier and leaves annotations out.
  * list count: "N <items>:" heads a list or a table, or "N <items>:" and
    "N <items> (...)" introduce a list of code spans written out in full,
    and the list holds a different number of items. A number after a word
    such as step, section, rule, HTTP, port, Node or version is no count.
  * corrected count: the package says "N <things>, not M" (a correction)
    and still says "M <things>" on another line that shares a code span with
    the correction.

Dropped for precision (each gave false findings no narrowing removed): a
description count set against the body's counts of the same noun (a body
count often counts a subset), and "no T2 annotations" set against the
`[QMD:]` citations (a documentation-collection citation is not always a T2
annotation).

CLI usage:
  uv run check-metadata-coherence.py --inputs <coverage-inputs.json>  # a file
  uv run check-metadata-coherence.py '<JSON>'                  # positional
  uv run check-metadata-coherence.py --json-input '<JSON>'     # explicit flag
  cat input.json | uv run check-metadata-coherence.py --stdin  # piped
  uv run check-metadata-coherence.py --skill-dir <skill-package>  # prose counts

--inputs reads the input object from a file: load-coverage-inputs.py
metadata writes these keys from metadata.json and the provenance map (any
other key in the file is ignored), so no count is copied by hand.

Input schema (one object; omit any count that is absent for the skill):
  {
    "skillType": "stack" | ... | null,          # metadata.json.skill_type
    "scopeType": "reference-app" | ... | null,   # metadata.json.scope_type
    "clusterA": {
      "exports_public_api": <int|null>,
      "exports_length": <int|null>
    },
    "clusterB": {
      "exports_documented": <int|null>
    },
    "provenanceExportNames": ["Type::method", "foo", ...] | null,  # raw entry names
    "confidenceDistribution": {"t1": N, "t1_low": N, "t2": N, "t3": N} | null,
    "driftThresholdPct": 10                       # optional, default 10
  }

Output (stdout, one object):
  {
    "skipped": <bool>,
    "skipReason": <str|null>,
    "driftThresholdPct": <int>,
    "clusterACounts": {label: count, ...},        # present counts only
    "clusterBCounts": {label: count, ...},        # present counts only, incl. derived
    "findings": [
      {"severity": "Medium|Info", "title": "...", "detail": "...",
       "category": "structural/metadata coherence", "driftPct": <int>}
    ]
  }

--skill-dir output (stdout, one object; advisory, never a gap):
  {
    "advisory": true,
    "shape": "self-disagreement",
    "checked": ["tier count", "item total", ...],   # the rules that ran
    "findings": [
      {"shape": "self-disagreement", "rule": "tier count",
       "file": "SKILL.md", "line": 14, "reason": "...", "excerpt": "..."}
    ]
  }

Exit codes:
  0: cross-check emitted successfully (findings may be empty)
  1: no input / input could not be parsed as JSON; with --skill-dir, a check
     failed (error object with a one-line reason)
  2: input parsed but schema/semantics invalid (error object emitted as JSON);
     with --skill-dir, a folder with no SKILL.md the checks can read
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

DEFAULT_DRIFT_PCT = 10
CATEGORY = "structural/metadata coherence"

# Stable source labels used in finding bodies.
LABEL_EXPORTS_PUBLIC_API = "stats.exports_public_api"
LABEL_EXPORTS_LENGTH = "exports[].length"
LABEL_EXPORTS_DOCUMENTED = "stats.exports_documented"
LABEL_PROVENANCE_NAMED = "provenance named-exports"
LABEL_CONFIDENCE_SUM = "confidence_distribution sum"


def make_error(message):
    return {"error": message, "code": "INVALID_INPUT"}


def _as_count(value, label, errors):
    """Return value if it is a non-negative int (not bool), else record an error."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        errors.append(f"{label} must be a non-negative integer (got {value!r})")
        return None
    return value


def _provenance_named_count(names, errors):
    """Count provenance entry names, excluding `::` impl-block methods."""
    if names is None:
        return None
    if not isinstance(names, list):
        errors.append("provenanceExportNames must be a list of strings")
        return None
    return sum(1 for n in names if isinstance(n, str) and n and "::" not in n)


def _confidence_sum(dist, errors):
    """Sum t1 + t1_low + t2 + t3 (each defaulting to 0 when absent)."""
    if dist is None:
        return None
    if not isinstance(dist, dict):
        errors.append("confidenceDistribution must be an object")
        return None
    total = 0
    for tier in ("t1", "t1_low", "t2", "t3"):
        v = dist.get(tier, 0)
        if v is None:
            v = 0
        if isinstance(v, bool) or not isinstance(v, int) or v < 0:
            errors.append(
                f"confidenceDistribution.{tier} must be a non-negative integer (got {v!r})"
            )
            continue
        total += v
    return total


def drift_pct(counts):
    """Percentage divergence of the extreme counts: (max - min) / max * 100."""
    hi = max(counts)
    lo = min(counts)
    if hi == 0:
        return 0.0
    return (hi - lo) / hi * 100.0


def _intra_cluster_finding(present, cluster_label, title, threshold):
    """Emit an intra-cluster Medium finding when the extremes diverge > threshold."""
    if len(present) < 2:
        return None
    values = [c for _, c in present]
    pct = drift_pct(values)
    if pct <= threshold:
        return None
    enumerated = ", ".join(f"{label}={count}" for label, count in present)
    pct_display = round(pct)
    return {
        "severity": "Medium",
        "title": title,
        "detail": f"{enumerated} → {pct_display}% drift",
        "category": CATEGORY,
        "driftPct": pct_display,
    }


def check(inp):
    """Pure count-drift cross-check. Returns the result object (or an error object)."""
    if inp is None or not isinstance(inp, dict):
        return make_error("Input must be a JSON object")

    threshold = inp.get("driftThresholdPct", DEFAULT_DRIFT_PCT)
    if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) or threshold < 0:
        return make_error("driftThresholdPct must be a non-negative number")

    skill_type = inp.get("skillType")
    scope_type = inp.get("scopeType")
    if skill_type == "stack":
        return {
            "skipped": True,
            "skipReason": "stack skill: the three counts measure intentionally "
            "different surfaces (empty own barrel, cited constituent contracts, "
            "per-constituent confidence bins); comparing them yields only false drift",
            "driftThresholdPct": threshold,
            "clusterACounts": {},
            "clusterBCounts": {},
            "findings": [],
        }
    if scope_type == "reference-app":
        return {
            "skipped": True,
            "skipReason": "reference app: counts measure pattern surfaces vs "
            "per-citation provenance, not a shared export barrel; comparing them "
            "yields only false drift",
            "driftThresholdPct": threshold,
            "clusterACounts": {},
            "clusterBCounts": {},
            "findings": [],
        }

    cluster_a_in = inp.get("clusterA") or {}
    cluster_b_in = inp.get("clusterB") or {}
    if not isinstance(cluster_a_in, dict) or not isinstance(cluster_b_in, dict):
        return make_error("clusterA and clusterB must be objects when present")

    errors: list[str] = []

    exports_public_api = _as_count(
        cluster_a_in.get("exports_public_api"), LABEL_EXPORTS_PUBLIC_API, errors
    )
    exports_length = _as_count(
        cluster_a_in.get("exports_length"), LABEL_EXPORTS_LENGTH, errors
    )
    exports_documented = _as_count(
        cluster_b_in.get("exports_documented"), LABEL_EXPORTS_DOCUMENTED, errors
    )
    provenance_named = _provenance_named_count(inp.get("provenanceExportNames"), errors)
    confidence_sum = _confidence_sum(inp.get("confidenceDistribution"), errors)

    if errors:
        return make_error("; ".join(errors))

    # Present-count lists preserve a stable cluster-canonical order for reporting.
    cluster_a = [
        (LABEL_EXPORTS_PUBLIC_API, exports_public_api),
        (LABEL_EXPORTS_LENGTH, exports_length),
    ]
    cluster_a = [(label, c) for label, c in cluster_a if c is not None]

    cluster_b = [
        (LABEL_EXPORTS_DOCUMENTED, exports_documented),
        (LABEL_PROVENANCE_NAMED, provenance_named),
        (LABEL_CONFIDENCE_SUM, confidence_sum),
    ]
    cluster_b = [(label, c) for label, c in cluster_b if c is not None]

    findings = []

    a_finding = _intra_cluster_finding(
        cluster_a, "barrel", "metadata drift: barrel export counts diverge", threshold
    )
    if a_finding:
        findings.append(a_finding)

    b_finding = _intra_cluster_finding(
        cluster_b,
        "documented-surface",
        "metadata drift: documented-surface export counts diverge",
        threshold,
    )
    if b_finding:
        findings.append(b_finding)

    # Cross-cluster: representative = the higher of each cluster's present counts.
    if cluster_a and cluster_b:
        repr_a = max(c for _, c in cluster_a)
        repr_b = max(c for _, c in cluster_b)
        pct = drift_pct([repr_a, repr_b])
        if pct > threshold:
            findings.append(
                {
                    "severity": "Info",
                    "title": "multi-denominator reporting: barrel vs documented surface",
                    "detail": f"barrel={repr_a}, documented={repr_b}",
                    "category": CATEGORY,
                    "driftPct": round(pct),
                }
            )

    return {
        "skipped": False,
        "skipReason": None,
        "driftThresholdPct": threshold,
        "clusterACounts": {label: count for label, count in cluster_a},
        "clusterBCounts": {label: count for label, count in cluster_b},
        "findings": findings,
    }


# --- Advisory prose counts (--skill-dir) -------------------------------------
#
# Claim Check, slice 1: the counts a package states in prose, set against what
# the package itself holds. Every rule here is narrow on purpose: a finding is
# advice a reader acts on, so a count the package cannot settle by itself is
# never flagged. load_package() is also what check-claims.py reads a package
# with.

PROSE_SHAPE = "self-disagreement"
PROSE_RULES = ("tier count", "item total", "T2 annotations", "list count", "corrected count")

# A package file larger than this is left out (and named in `skipped`): SKF
# writes nothing near it, and a check must not read an unbounded file. A line
# longer than MAX_LINE_CHARS is not read by any rule (SKF's longest real line
# is about 20,000 characters), which keeps every rule's run time bounded.
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_FILES = 400
MAX_LINE_CHARS = 32_000
EXCERPT_CAP = 200
# At most this many corrections are followed up, so a package of thousands of
# "N things, not M" lines cannot stall the pass.
MAX_CORRECTIONS = 200

NUMBER_WORDS = {
    "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
    "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
    "twenty": 20,
}
# At most nine digits: a longer digit run is no count, and int() never sees it.
DIGITS = r"\d{1,9}(?!\d)"
NUMBER = r"(?:" + DIGITS + "|" + "|".join(NUMBER_WORDS) + r")"

FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")
HEADING_RE = re.compile(r"^ {0,3}#{1,6}(?:[ \t]|$)")
LIST_ITEM_RE = re.compile(r"^( *)([-*+]|\d{1,9}[.)])(?:[ \t]|$)")
TABLE_SEP_RE = re.compile(r"^\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?\s*$")
# A citation, or a stack skill's "[from skill: x]" tag. No leading-space part:
# one would rescan a long run of spaces from every position.
CITATION_RE = re.compile(r"\[(?:(?:SRC|AST|EXT|QMD|DOC|AST-low|SRC-low)[:\]]|from skill:)[^\]]*\]")
QMD_TAG_RE = re.compile(r"\[QMD:[^\]\s]+\]")
CODE_SPAN_RE = re.compile(r"`[^`\n]+`")

# The tier labels of an extracted item; "T1-low" before "T1".
TIER_KEYS = (("T1-low", "t1_low"), ("T1", "t1"), ("T2", "t2"), ("T3", "t3"))
TIER = r"(?:T1-low|T1|T2|T3)(?![\w-])"
TIER_COUNT_RE = re.compile(r"(?<![\w.])(" + DIGITS + r")[ \t]+(T1-low|T1|T2|T3)(?![\w-])")
# The same count written after its tier, in parentheses that hold nothing else
# but an item noun: "T1 (36 entries)", "T1-low (50)".
TIER_PAREN_COUNT_RE = re.compile(
    r"(?<![\w-])(T1-low|T1|T2|T3)[ \t]*\((" + DIGITS + r")"
    r"(?:[ \t]+(?:entries|entry|items?|exports?|names?|symbols?|definitions?|functions?))?\)(?![\w-])"
)
# What follows a tier count when it counts annotations, not extracted items:
# more tier counts, then at most two words, then "annotations" (or notes, tags).
ANNOTATION_TAIL_RE = re.compile(
    r"(?:[ \t]*(?:,|and)[ \t]*" + DIGITS + r"[ \t]+" + TIER + r")*"
    r"(?:[ \t]+[\w-]+){0,2}?[ \t]+(?:annotations?|notes?|tags?|enrichments?)\b",
    re.I,
)
ALL_TIER_RE = re.compile(r"\ball[ \t]+(T1-low|T1|T3)(?![\w-])")
TOTAL_NOUNS = r"(?:exports?|definitions?|items?|functions?|symbols?|entries)"
TOTAL_RE = re.compile(
    r"(?<![\w.])(" + DIGITS + r")[ \t]+(?:(?:documented|extracted|public|exported)[ \t]+)?"
    + TOTAL_NOUNS + r"\b",
    re.I,
)
T2_ANNOTATIONS_RE = re.compile(
    r"(?<![\w.])(" + DIGITS + r")[ \t]+T2(?:[ \t]*(?:,|and)[ \t]*" + DIGITS + r"[ \t]+(?:T1-low|T1|T3)(?![\w-]))*"
    r"(?:[ \t]+[\w-]+){0,2}?[ \t]+annotations?\b",
    re.I,
)

# "N <things>:" at the end of a lead-in line (citations stripped), and the
# words that, just before N, make it no count: an exit code, a bound, a range,
# a step or section number, a protocol or runtime version.
LEAD_IN_RE = re.compile(
    r"(?:^|[\s(,])(?P<n>" + NUMBER + r")[ \t]+(?P<np>(?:[\w`.()-]+[ \t]+){0,2}[\w`.()-]+)[ \t]*:[ \t]*$",
    re.I,
)
NOT_A_COUNT_BEFORE_RE = re.compile(
    r"\b(?:exit|exits|exited|code|codes|status|return|returns|from|to|than|least|most|up|over|"
    r"under|or|and|of|in|at|by|per|every|each|top|first|last|within|after|before|"
    r"step|steps|stage|stages|phase|phases|section|sections|rule|rules|part|parts|chapter|"
    r"item|items|line|lines|row|rows|page|pages|table|figure|example|case|level|tier|option|"
    r"priority|issue|issues|pr|number|no|http|https|port|tls|rfc|pep|cve|utf|iso|api|"
    r"node|python|py|go|java|rust|ruby|php|perl|lua|es|ecmascript|typescript|ubuntu|debian|"
    r"windows|macos|ios|android|version|versions|release|releases|v)[ \t]*$|[§#][ \t]*$",
    re.I,
)
INLINE_LIST_RE = re.compile(
    r"(?:^|[\s(,])(?P<n>" + NUMBER + r")[ \t]+(?P<np>[a-z][\w-]*(?:[ \t]+[a-z][\w-]*){0,2})"
    r"[ \t]*(?::[ \t]*(?P<colon>[^.;\n]*)|\((?P<paren>[^()\n]*)\))",
    re.I,
)
CODE_ITEM_RE = re.compile(r"^`[^`]+`$")
LIST_SPLIT_RE = re.compile(r",\s*(?:and\s+|or\s+)?|\s+(?:and|or)\s+")
NOT_A_LIST_RE = re.compile(r"\b(?:e\.g|such as|including|for example|among|like)\b|\.\.\.|…|\betc\b", re.I)

CORRECTION_RE = re.compile(
    r"(?<![\w.])(?P<n>" + NUMBER + r")[ \t]+(?P<noun>[a-z][a-z-]{2,})[ \t]*,?[ \t]*\(?not[ \t]+(?P<m>"
    + NUMBER + r")\b",
    re.I,
)
# "N <noun>" anywhere, for the corrected-count index; a count the line itself
# corrects ("60 globs, not 58") is not a stale one.
COUNT_NOUN_RE = re.compile(r"(?<![\w.])(" + NUMBER + r")[ \t]+([a-z][a-z-]{2,})\b(?![ \t]*,?[ \t]*\(?not\b)", re.I)


def _number(text: str) -> int:
    word = text.lower()
    return int(word) if word.isdigit() else NUMBER_WORDS[word]


def _excerpt(line: str) -> str:
    text = " ".join(line[: EXCERPT_CAP * 4].split())
    return text if len(text) <= EXCERPT_CAP else text[: EXCERPT_CAP - 3] + "..."


class Package:
    """A skill package as the claim checks read it: metadata.json and every
    markdown file, each as its lines, with the lines inside code fences
    marked (no rule reads a fenced line: a fence quotes a tool's output or a
    file, not the package's own prose). A line over MAX_LINE_CHARS is marked
    the same way."""

    def __init__(self, root: Path):
        self.root = root
        self.metadata: dict = {}
        self.metadata_text = ""
        self.metadata_error: str | None = None
        self.files: dict[str, list[str]] = {}
        self.fenced: dict[str, list[bool]] = {}
        self.skipped: list[str] = []

    def prose(self, rel: str):
        """Yield (line number, line) for each line of a file outside code fences."""
        for i, (line, fenced) in enumerate(zip(self.files.get(rel, []), self.fenced.get(rel, [])), 1):
            if not fenced:
                yield i, line

    def ordered_files(self) -> list[str]:
        """SKILL.md first, then the rest in path order."""
        rest = sorted(name for name in self.files if name != "SKILL.md")
        return (["SKILL.md"] if "SKILL.md" in self.files else []) + rest

    def is_stack(self) -> bool:
        return self.metadata.get("skill_type") == "stack"


def _split_lines(text: str) -> list[str]:
    """The lines of `text` as an editor numbers them: `str.splitlines()` also ends one at a form feed, a vertical tab
    or a Unicode separator such as U+2028."""
    lines = re.split(r"\r\n|\n|\r", text)
    return lines if lines[-1] else lines[:-1]


def _mark_fences(lines: list[str]) -> tuple[list[bool], int]:
    """Which lines no rule reads (inside a fence, or too long), and how many are too long."""
    fenced, marker, long_lines = [], None, 0
    for line in lines:
        if len(line) > MAX_LINE_CHARS:
            fenced.append(True)
            long_lines += 1
            continue
        match = FENCE_RE.match(line)
        if marker is None:
            if match:
                marker = match.group(1)[0] * 3
                fenced.append(True)
                continue
            fenced.append(False)
        else:
            fenced.append(True)
            if match and match.group(1).startswith(marker):
                marker = None
    return fenced, long_lines


def load_package(skill_dir) -> Package:
    """Read a skill package for the claim checks. Raises ValueError, with a
    one-line reason, when the folder holds no SKILL.md the checks can read
    (none, a symlink, or one over MAX_FILE_BYTES). Symlinks are not followed,
    and any other oversized file is left out and named in `skipped`."""
    root = Path(skill_dir)
    skill_md = root / "SKILL.md"
    if skill_md.is_symlink():
        raise ValueError(f"{skill_md} is a symlink, and the claim checks follow no link")
    if not skill_md.is_file():
        raise ValueError(f"{root} holds no SKILL.md")
    if skill_md.stat().st_size > MAX_FILE_BYTES:
        raise ValueError(f"{skill_md} is over {MAX_FILE_BYTES // (1024 * 1024)} MiB, so the claim checks leave it unread")
    package = Package(root)
    meta = root / "metadata.json"
    if meta.is_file() and not meta.is_symlink():
        if meta.stat().st_size > MAX_FILE_BYTES:
            package.skipped.append("metadata.json")
        else:
            try:
                package.metadata_text = meta.read_bytes().decode("utf-8-sig")
                loaded = json.loads(package.metadata_text)
                if isinstance(loaded, dict):
                    package.metadata = loaded
                else:
                    package.metadata_error = "metadata.json is not a JSON object"
            except (OSError, UnicodeDecodeError, ValueError, RecursionError) as exc:
                package.metadata_error = f"metadata.json does not load: {' '.join(str(exc).split())[:200]}"
    candidates = [skill_md] + [sub for sub in sorted(root.rglob("*.md")) if sub != skill_md]
    for path in candidates:
        rel = path.relative_to(root).as_posix()
        if any(part.startswith(".") for part in path.relative_to(root).parts):
            continue
        if path.is_symlink() or not path.is_file():
            continue
        if len(package.files) >= MAX_FILES or path.stat().st_size > MAX_FILE_BYTES:
            package.skipped.append(rel)
            continue
        try:
            text = path.read_bytes().decode("utf-8-sig", errors="replace")
        except OSError:
            package.skipped.append(rel)
            continue
        lines = _split_lines(text)
        fenced, long_lines = _mark_fences(lines)
        if long_lines:
            package.skipped.append(f"{rel} ({long_lines} line(s) over {MAX_LINE_CHARS} characters)")
        package.files[rel] = lines
        package.fenced[rel] = fenced
    return package


def _finding(rule: str, rel: str, line_no: int, line: str, reason: str) -> dict:
    return {
        "shape": PROSE_SHAPE,
        "rule": rule,
        "file": rel,
        "line": line_no,
        "reason": reason,
        "excerpt": _excerpt(line),
    }


def _distribution(meta: dict) -> dict | None:
    dist = meta.get("confidence_distribution")
    if not isinstance(dist, dict):
        return None
    out = {}
    for key in ("t1", "t1_low", "t2", "t3"):
        value = dist.get(key, 0)
        if value is None:
            value = 0
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            return None
        out[key] = value
    return out


def _metadata_counts(meta: dict, dist: dict | None) -> set[int]:
    """Every count metadata.json records that a stated item total may name."""
    counts: set[int] = set()
    stats = meta.get("stats") if isinstance(meta.get("stats"), dict) else {}
    for key, value in stats.items():
        if key.startswith("exports_") or key.endswith("_documented") or key.endswith("_count"):
            if isinstance(value, int) and not isinstance(value, bool):
                counts.add(value)
    for key in ("ast_node_count",):
        value = meta.get(key)
        if isinstance(value, int) and not isinstance(value, bool):
            counts.add(value)
    if isinstance(meta.get("exports"), list):
        counts.add(len(meta["exports"]))
    if dist:
        counts.add(sum(dist.values()))
        counts.add(dist["t1"] + dist["t1_low"])
        for value in dist.values():
            counts.add(value)
    return counts


def _tier_line_findings(package: Package, dist: dict, totals: set[int]) -> list[dict]:
    """The tier count and item total rules, on SKILL.md's own lines. Only the
    line's first total before its tier list is the item total: a later count
    on the line ("7 functions are async") counts a subset."""
    findings = []
    keys = dict(TIER_KEYS)
    for line_no, line in package.prose("SKILL.md"):
        text = CITATION_RE.sub("", line)
        # (start, stated, tier, as written) for "36 T1" and for "T1 (36 entries)"
        counted = sorted(
            [(m.start(), int(m.group(1)), m.group(2), m.group(0)) for m in TIER_COUNT_RE.finditer(text)
             if not ANNOTATION_TAIL_RE.match(text, m.end())]
            + [(m.start(), int(m.group(2)), m.group(1), m.group(0)) for m in TIER_PAREN_COUNT_RE.finditer(text)
               if not ANNOTATION_TAIL_RE.match(text, m.end())]
        )
        all_tier = ALL_TIER_RE.search(text)
        if not counted and not all_tier:
            continue
        tier_start = min([start for start, *_ in counted] + ([all_tier.start()] if all_tier else []))
        total = next((m for m in TOTAL_RE.finditer(text, 0, tier_start)), None)
        for _, stated, tier, written in counted:
            recorded = dist[keys[tier]]
            if stated != recorded:
                findings.append(_finding(
                    "tier count", "SKILL.md", line_no, line,
                    f"says {written}, but metadata.json confidence_distribution."
                    f"{keys[tier]} is {recorded}",
                ))
        if all_tier and total is not None and not counted:
            tier = all_tier.group(1)
            others = {k: v for k, v in dist.items() if k != keys[tier] and v}
            if others:
                findings.append(_finding(
                    "tier count", "SKILL.md", line_no, line,
                    f"says {total.group(0).strip()}, all {tier}, but metadata.json "
                    f"confidence_distribution also holds " + ", ".join(f"{k} {v}" for k, v in others.items()),
                ))
            elif int(total.group(1)) != dist[keys[tier]]:
                findings.append(_finding(
                    "tier count", "SKILL.md", line_no, line,
                    f"says {total.group(0).strip()}, all {tier}, but metadata.json "
                    f"confidence_distribution.{keys[tier]} is {dist[keys[tier]]}",
                ))
        if total is not None and int(total.group(1)) not in totals:
            findings.append(_finding(
                "item total", "SKILL.md", line_no, line,
                f"says {total.group(0).strip()}, a number none of metadata.json's counts "
                "(stats, exports[], ast_node_count, confidence_distribution) records",
            ))
    return findings


def _t2_annotation_findings(package: Package) -> list[dict]:
    """A stated T2 annotation count higher than the [QMD:] citations the
    package carries: each T2 annotation carries one, so fewer settle it."""
    carried = sum(
        len(QMD_TAG_RE.findall(line))
        for rel in package.files
        for _, line in package.prose(rel)
    )
    findings = []
    for line_no, line in package.prose("SKILL.md"):
        for match in T2_ANNOTATIONS_RE.finditer(line):
            stated = int(match.group(1))
            if stated > carried:
                findings.append(_finding(
                    "T2 annotations", "SKILL.md", line_no, line,
                    f"says {stated} T2 annotations, but the package carries only {carried} "
                    "[QMD:...] citations, and each T2 annotation carries one",
                ))
    return findings


def _not_a_count(text: str, at: int) -> bool:
    """Whether the words just before the number at `at` make it no count."""
    return bool(NOT_A_COUNT_BEFORE_RE.search(text[max(0, at - 40):at]))


def _list_after(lines: list[str], fenced: list[bool], start: int) -> tuple[str | None, int]:
    """The list or table that starts after line index `start` (blank lines
    skipped): its kind and the number of top-level items or data rows. A list
    runs on over blank lines and indented content (a continuation paragraph,
    a nested list, an indented fence) while its next item has the first
    item's indent and marker."""
    j = start + 1
    while j < len(lines) and not fenced[j] and not lines[j].strip():
        j += 1
    if j >= len(lines) or fenced[j] or HEADING_RE.match(lines[j]):
        return None, 0
    if lines[j].lstrip().startswith("|"):
        rows = 0
        while j < len(lines) and not fenced[j] and lines[j].lstrip().startswith("|"):
            if not TABLE_SEP_RE.match(lines[j]):
                rows += 1
            j += 1
        return "table", rows - 1  # the header row
    first = LIST_ITEM_RE.match(lines[j])
    if not first:
        return None, 0
    indent = len(first.group(1))

    def marker(m: re.Match) -> str:
        mark = m.group(2)
        return mark[-1] if mark[0].isdigit() else mark

    kind = marker(first)
    items, blank_before = 0, False
    while j < len(lines):
        line = lines[j]
        if not line.strip():
            if not fenced[j]:  # a blank line inside a fence ends nothing
                blank_before = True
            j += 1
            continue
        lead = len(line) - len(line.lstrip(" "))
        item = None if fenced[j] else LIST_ITEM_RE.match(line)
        if item and len(item.group(1)) == indent:
            if marker(item) != kind:
                break
            items += 1
        elif lead > indent:
            pass  # continuation, nested list or indented fence of the item
        elif fenced[j] or blank_before or HEADING_RE.match(line) or line.lstrip().startswith("|"):
            break
        # else: a lazy continuation line of the item
        blank_before = False
        j += 1
    return "list", items


def _list_count_findings(package: Package) -> list[dict]:
    findings = []
    for rel in package.ordered_files():
        lines, fenced = package.files[rel], package.fenced[rel]
        for idx, line in enumerate(lines):
            if fenced[idx] or HEADING_RE.match(line):
                continue
            text = CITATION_RE.sub("", line).rstrip()
            lead = LEAD_IN_RE.search(text) if text.endswith(":") else None
            if lead and not _not_a_count(text, lead.start("n")):
                stated = _number(lead.group("n"))
                kind, items = _list_after(lines, fenced, idx)
                if kind and stated >= 2 and items >= 1 and items != stated:
                    noun = " ".join(lead.group("np").split())
                    what = "rows" if kind == "table" else "items"
                    findings.append(_finding(
                        "list count", rel, idx + 1, line,
                        f"says {lead.group('n')} {noun}, and the {kind} under it holds {items} {what}",
                    ))
                continue
            for match in INLINE_LIST_RE.finditer(text):
                if _not_a_count(text, match.start("n")):
                    continue
                listed = match.group("colon") if match.group("colon") is not None else match.group("paren")
                listed = listed.strip().rstrip(".")
                if not listed or NOT_A_LIST_RE.search(listed):
                    continue
                parts = [part.strip() for part in LIST_SPLIT_RE.split(listed) if part.strip()]
                if len(parts) < 2 or not all(CODE_ITEM_RE.match(part) for part in parts):
                    continue
                stated = _number(match.group("n"))
                if stated >= 2 and len(parts) != stated:
                    noun = " ".join(match.group("np").split())
                    findings.append(_finding(
                        "list count", rel, idx + 1, line,
                        f"says {match.group('n')} {noun}, then lists {len(parts)}",
                    ))
    return findings


def _singular(noun: str) -> str:
    noun = noun.lower()
    return noun[:-1] if noun.endswith("s") and len(noun) > 3 else noun


def _code_spans(line: str) -> set[str]:
    return {span.strip("`").strip() for span in CODE_SPAN_RE.findall(line)} - {""}


def _corrected_count_findings(package: Package) -> list[dict]:
    """A count the package corrects in so many words ("58 globs, not 60") and
    still states the old way on a line about the same thing: one that shares
    a code span with the correction. One pass indexes every "N <noun>"."""
    corrections = []
    index: dict[tuple[str, int], list[tuple[str, int, str]]] = {}
    for rel in package.ordered_files():
        for line_no, line in package.prose(rel):
            for match in CORRECTION_RE.finditer(line):
                right, wrong = _number(match.group("n")), _number(match.group("m"))
                if right != wrong and len(corrections) < MAX_CORRECTIONS:
                    corrections.append((rel, line_no, line, _singular(match.group("noun")), wrong,
                                        match.group(0)))
            for match in COUNT_NOUN_RE.finditer(line):
                key = (_singular(match.group(2)), _number(match.group(1)))
                index.setdefault(key, []).append((rel, line_no, line, match.group(0)))
    findings = []
    for rel_c, line_c, line_text, noun, wrong, said in corrections:
        spans = _code_spans(line_text)
        if not spans:
            continue
        for rel, line_no, line, stated in index.get((noun, wrong), []):
            if (rel, line_no) == (rel_c, line_c) or not spans & _code_spans(line):
                continue
            findings.append(_finding(
                "corrected count", rel, line_no, line,
                f"says {stated}, but the package's own correction at {rel_c}:{line_c} says {said}",
            ))
    return findings


def prose_count_findings(package: Package) -> dict:
    """The advisory self-disagreement findings for one package (see the
    module docstring). Never raises on package content."""
    meta = package.metadata
    dist = _distribution(meta) if meta else None
    checked, findings = [], []
    # A stack skill bins its constituents' items, not its own, so its stated
    # tier counts are not checked against its distribution (as check() skips it).
    if dist is not None and not package.is_stack():
        checked += ["tier count", "item total"]
        findings += _tier_line_findings(package, dist, _metadata_counts(meta, dist))
    checked.append("T2 annotations")
    findings += _t2_annotation_findings(package)
    checked.append("list count")
    findings += _list_count_findings(package)
    checked.append("corrected count")
    findings += _corrected_count_findings(package)
    findings.sort(key=lambda f: (f["file"] != "SKILL.md", f["file"], f["line"], f["rule"]))
    return {
        "advisory": True,
        "shape": PROSE_SHAPE,
        "checked": checked,
        "skipped": list(package.skipped),
        "findings": findings,
    }


# --- CLI --------------------------------------------------------------------


def _build_parser():
    parser = argparse.ArgumentParser(
        prog="check-metadata-coherence",
        description=(
            "Deterministic metadata export-count coherence cross-check "
            "(coverage-check.md §4b). Bins the collected export counts into the "
            "two canonical clusters and emits the intra-cluster / cross-cluster "
            "drift findings so the count-drift decision is reproducible."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Example:\n"
            "  uv run check-metadata-coherence.py "
            "'{\"clusterA\":{\"exports_public_api\":55,\"exports_length\":48},"
            "\"clusterB\":{\"exports_documented\":114}}'"
        ),
    )
    src = parser.add_mutually_exclusive_group()
    src.add_argument(
        "json_input",
        nargs="?",
        help="JSON object as a positional argument (single-quote it on the shell).",
    )
    src.add_argument(
        "--json-input",
        dest="json_input_flag",
        help="JSON object passed via flag (overrides positional).",
    )
    src.add_argument(
        "--stdin",
        action="store_true",
        help="Read the JSON object from stdin.",
    )
    src.add_argument(
        "--inputs",
        metavar="PATH",
        help="Read the JSON object from this file (load-coverage-inputs.py metadata output).",
    )
    src.add_argument(
        "--skill-dir",
        metavar="DIR",
        help=(
            "Check the counts the skill package in DIR states in prose against what it "
            "holds (advisory: prints its own object, never a count-drift finding)."
        ),
    )
    return parser


def _resolve_input(args):
    if args.stdin:
        return sys.stdin.read()
    if args.inputs is not None:
        return Path(args.inputs).read_bytes().decode("utf-8-sig")
    if args.json_input_flag is not None:
        return args.json_input_flag
    if args.json_input is not None:
        return args.json_input
    return ""


def main(argv=None):
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.skill_dir is not None:
        try:
            package = load_package(args.skill_dir)
        except ValueError as exc:
            print(json.dumps(make_error(str(exc)), indent=2))
            return 2
        try:
            result = prose_count_findings(package)
        except Exception as exc:  # advisory: a failed check is reported, never a traceback
            reason = " ".join(f"{type(exc).__name__}: {exc}".split())[:300]
            print(json.dumps({"error": f"the prose-count checks failed: {reason}", "code": "CHECK_FAILED"}, indent=2))
            return 1
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0
    try:
        raw = _resolve_input(args)
    except (OSError, UnicodeDecodeError) as exc:
        print(f"error: cannot read --inputs {args.inputs}: {exc}", file=sys.stderr)
        return 1
    if not raw.strip():
        parser.print_usage(file=sys.stderr)
        print(
            "error: no input provided (positional arg, --json-input, --stdin or --inputs)",
            file=sys.stderr,
        )
        return 1

    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        print(json.dumps(make_error(f"Invalid JSON: {exc.msg}"), indent=2))
        return 1

    result = check(data)
    print(json.dumps(result, indent=2))
    if isinstance(result, dict) and result.get("code") == "INVALID_INPUT":
        return 2
    return 0


def _force_utf8(*streams) -> None:
    """Reconfigure stdout and stderr to UTF-8, keeping each stream's error handler.

    A Windows console pipes them as cp1252, which cannot print every character
    of the --help text, so --help would stop with UnicodeEncodeError.
    """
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
