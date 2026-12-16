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
    "N T3" for the extracted items, or "all T1" after a total, disagrees with
    metadata.json's `confidence_distribution` (not checked for a stack skill,
    whose distribution bins its constituents' items).
  * item total: the total such a line gives ("N exports", "N definitions",
    "N documented items" and the like) is none of the counts metadata.json
    records (the `stats` counts, `exports[]`, `ast_node_count` or the
    `confidence_distribution` sum).
  * T2 annotations: a line says the package carries N T2 annotations, or
    none, while it carries fewer `[QMD:...]` citations than N, or carries
    some. Each T2 annotation carries one. N is not compared with
    `confidence_distribution.t2`, which bins the extracted items by tier and
    leaves annotations out.
  * list count: "N <items>:" heads a list or a table, or "N <items>:" and
    "N <items> (...)" introduce a list of code spans written out in full,
    and the list holds a different number of items.
  * description count: the SKILL.md description gives "N <things>" and the
    body gives the same <things> only with other numbers.
  * corrected count: the package says "N <things>, not M" (a correction)
    and still says "M <things>" elsewhere.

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
  1: no input / input could not be parsed as JSON
  2: input parsed but schema/semantics invalid (error object emitted as JSON);
     with --skill-dir, a folder that holds no SKILL.md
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
PROSE_RULES = ("tier count", "item total", "T2 annotations", "list count", "description count",
               "corrected count")

# A package file larger than this is left out (and named in `skipped`): SKF
# writes nothing near it, and a check must not read an unbounded file.
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_FILES = 400
EXCERPT_CAP = 200

NUMBER_WORDS = {
    "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
    "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
    "twenty": 20,
}
NUMBER = r"(?:\d+|" + "|".join(NUMBER_WORDS) + r")"

FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")
HEADING_RE = re.compile(r"^ {0,3}#{1,6}\s")
BULLET_RE = re.compile(r"^(?:[-*+]|\d{1,9}[.)])\s")
TABLE_SEP_RE = re.compile(r"^\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?\s*$")
CITATION_RE = re.compile(r"\s*\[(?:SRC|AST|EXT|QMD|DOC|AST-low|SRC-low)[:\]][^\]]*\]")
QMD_TAG_RE = re.compile(r"\[QMD:[^\]\s]+\]")

# The tier labels of an extracted item; "T1-low" before "T1".
TIER_KEYS = (("T1-low", "t1_low"), ("T1", "t1"), ("T2", "t2"), ("T3", "t3"))
TIER_COUNT_RE = re.compile(r"(?<![\w.])(\d+)\s+(T1-low|T1|T2|T3)(?![\w-])")
# What follows a tier count when it counts annotations, not extracted items.
ANNOTATION_TAIL_RE = re.compile(
    r"^(?:\s*(?:,|and)\s*\d+\s+(?:T1-low|T1|T2|T3)(?![\w-]))*"
    r"(?:\s+[\w-]+){0,2}?\s+(?:annotations?|notes?|tags?|enrichments?)\b",
    re.I,
)
ALL_TIER_RE = re.compile(r"\ball\s+(T1-low|T1|T3)(?![\w-])")
TOTAL_NOUNS = r"(?:exports?|definitions?|items?|functions?|symbols?|entries)"
TOTAL_RE = re.compile(
    r"(?<![\w.])(\d+)\s+(?:(?:documented|extracted|public|exported)\s+)?" + TOTAL_NOUNS + r"\b",
    re.I,
)
T2_ANNOTATIONS_RE = re.compile(
    r"(?<![\w.])(\d+|no)\s+T2(?:\s*(?:,|and)\s*\d+\s+(?:T1-low|T1|T3)(?![\w-]))*"
    r"(?:\s+[\w-]+){0,2}?\s+annotations?\b",
    re.I,
)

# "N <things>:" at the end of a lead-in line (citations stripped), and the
# words that, just before N, make it count something else (an exit code, a
# bound, a range).
LEAD_IN_RE = re.compile(
    r"(?:^|[\s(,])(?P<n>" + NUMBER + r")\s+(?P<np>(?:[\w`.()-]+\s+){0,2}[\w`.()-]+)\s*:\s*$",
    re.I,
)
NOT_A_COUNT_BEFORE_RE = re.compile(
    r"\b(?:exit|exits|exited|code|codes|status|return|returns|from|to|than|least|most|up|over|"
    r"under|or|and|of|in|at|by|per|every|each|top|first|last|within|after|before|version)\s*$",
    re.I,
)
INLINE_LIST_RE = re.compile(
    r"(?:^|[\s(,])(?P<n>" + NUMBER + r")\s+(?P<np>[a-z][\w-]*(?:\s+[a-z][\w-]*){0,2})"
    r"\s*(?::\s*(?P<colon>[^.;\n]*)|\((?P<paren>[^()\n]*)\))",
    re.I,
)
CODE_ITEM_RE = re.compile(r"^`[^`]+`$")
LIST_SPLIT_RE = re.compile(r",\s*(?:and\s+|or\s+)?|\s+(?:and|or)\s+")
NOT_A_LIST_RE = re.compile(r"\b(?:e\.g|such as|including|for example|among|like)\b|\.\.\.|…|\betc\b", re.I)

# "N <things>" in the description; the units and words that count something
# other than a set of named things are left out.
COUNTED_RE = re.compile(r"(?<![\w.:/-])(" + NUMBER + r")\s+([a-z][a-z-]{3,}s)\b", re.I)
UNIT_NOUNS = frozenset({
    "seconds", "minutes", "hours", "days", "weeks", "months", "years", "bytes",
    "characters", "chars", "tokens", "lines", "percent", "points", "times", "steps",
    "levels", "words", "kilobytes", "megabytes", "milliseconds",
})


CORRECTION_RE = re.compile(
    r"(?<![\w.])(?P<n>" + NUMBER + r")\s+(?P<noun>[a-z][a-z-]{2,})\s*,?\s*\(?not\s+(?P<m>" + NUMBER + r")\b",
    re.I,
)


def _number(text: str) -> int:
    word = text.lower()
    return int(word) if word.isdigit() else NUMBER_WORDS[word]


def _excerpt(line: str) -> str:
    text = " ".join(line.split())
    return text if len(text) <= EXCERPT_CAP else text[: EXCERPT_CAP - 3] + "..."


class Package:
    """A skill package as the claim checks read it: metadata.json and every
    markdown file, each as its lines, with the lines inside code fences
    marked (no rule reads a fenced line: a fence quotes a tool's output or a
    file, not the package's own prose)."""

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
        for i, (line, fenced) in enumerate(zip(self.files[rel], self.fenced[rel]), 1):
            if not fenced:
                yield i, line

    def ordered_files(self) -> list[str]:
        """SKILL.md first, then the rest in path order."""
        rest = sorted(name for name in self.files if name != "SKILL.md")
        return (["SKILL.md"] if "SKILL.md" in self.files else []) + rest

    def description_and_body(self) -> tuple[str, int, list[tuple[int, str]]]:
        """The SKILL.md frontmatter description (folded), its first line and the body lines."""
        lines = self.files.get("SKILL.md", [])
        if not lines or lines[0].strip() != "---":
            return "", 0, list(self.prose("SKILL.md")) if lines else []
        end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
        if end is None:
            return "", 0, []
        description, first, inside = [], 0, False
        for i in range(1, end):
            line = lines[i]
            if re.match(r"^description\s*:", line):
                inside, first = True, i + 1
                value = line.split(":", 1)[1].strip()
                if value and value not in (">", "|", ">-", "|-"):
                    description.append(value.strip("'\""))
                continue
            if inside:
                if line[:1] in (" ", "\t") or not line.strip():
                    description.append(line.strip())
                else:
                    inside = False
        body = [(i, line) for i, line in self.prose("SKILL.md") if i > end + 1]
        return " ".join(part for part in description if part), first, body


def load_package(skill_dir) -> Package:
    """Read a skill package for the claim checks. Raises ValueError when the
    folder holds no SKILL.md. Symlinks are not followed, and an oversized file
    is left out and named in `skipped`."""
    root = Path(skill_dir)
    if not (root / "SKILL.md").is_file():
        raise ValueError(f"{root} holds no SKILL.md")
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
            except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                package.metadata_error = f"metadata.json does not load: {exc}"
    candidates = [root / "SKILL.md"]
    for sub in sorted(root.rglob("*.md")):
        if sub != root / "SKILL.md":
            candidates.append(sub)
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
        lines = text.splitlines()
        fenced, marker = [], None
        for line in lines:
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
    """The tier count and item total rules, on SKILL.md's own lines."""
    findings = []
    keys = dict(TIER_KEYS)
    for line_no, line in package.prose("SKILL.md"):
        text = CITATION_RE.sub("", line)
        counted = list(TIER_COUNT_RE.finditer(text))
        all_tier = ALL_TIER_RE.search(text)
        if not counted and not all_tier:
            continue
        for match in counted:
            if ANNOTATION_TAIL_RE.match(text[match.end():]):
                continue
            stated, tier = int(match.group(1)), match.group(2)
            recorded = dist[keys[tier]]
            if stated != recorded:
                findings.append(_finding(
                    "tier count", "SKILL.md", line_no, line,
                    f"says {stated} {tier}, but metadata.json confidence_distribution."
                    f"{keys[tier]} is {recorded}",
                ))
        totals_here = [m for m in TOTAL_RE.finditer(text)]
        if all_tier:
            tier = all_tier.group(1)
            before = [m for m in totals_here if m.start() < all_tier.start()]
            others = sum(v for k, v in dist.items() if k != keys[tier])
            if others:
                findings.append(_finding(
                    "tier count", "SKILL.md", line_no, line,
                    f"says all {tier}, but metadata.json confidence_distribution holds "
                    + ", ".join(f"{k} {v}" for k, v in dist.items() if k != keys[tier] and v),
                ))
            elif before and int(before[-1].group(1)) != dist[keys[tier]]:
                stated = int(before[-1].group(1))
                findings.append(_finding(
                    "tier count", "SKILL.md", line_no, line,
                    f"says {stated}, all {tier}, but metadata.json confidence_distribution."
                    f"{keys[tier]} is {dist[keys[tier]]}",
                ))
        for match in totals_here:
            stated = int(match.group(1))
            if stated not in totals:
                findings.append(_finding(
                    "item total", "SKILL.md", line_no, line,
                    f"says {match.group(0).strip()}, a number none of metadata.json's counts "
                    "(stats, exports[], ast_node_count, confidence_distribution) records",
                ))
    return findings


def _t2_annotation_findings(package: Package) -> list[dict]:
    """A stated T2 annotation count the package's own [QMD:] citations rule out."""
    carried = sum(
        len(QMD_TAG_RE.findall(line))
        for rel in package.files
        for _, line in package.prose(rel)
    )
    findings = []
    for line_no, line in package.prose("SKILL.md"):
        for match in T2_ANNOTATIONS_RE.finditer(line):
            word = match.group(1).lower()
            if word == "no":
                if carried:
                    findings.append(_finding(
                        "T2 annotations", "SKILL.md", line_no, line,
                        f"says no T2 annotations, but the package carries {carried} "
                        "[QMD:...] citations, the citation each T2 annotation carries",
                    ))
            elif int(word) > carried:
                findings.append(_finding(
                    "T2 annotations", "SKILL.md", line_no, line,
                    f"says {word} T2 annotations, but the package carries only {carried} "
                    "[QMD:...] citations, and each T2 annotation carries one",
                ))
    return findings


def _list_after(lines: list[str], fenced: list[bool], start: int) -> tuple[str | None, int]:
    """The list or table that starts after line index `start` (blank lines
    skipped): its kind and the number of top-level items or data rows."""
    j = start + 1
    while j < len(lines) and not lines[j].strip() and not fenced[j]:
        j += 1
    kind, items = None, 0
    while j < len(lines) and lines[j].strip() and not fenced[j] and not HEADING_RE.match(lines[j]):
        line = lines[j]
        if BULLET_RE.match(line) and kind in (None, "list"):
            kind, items = "list", items + 1
        elif line.lstrip().startswith("|") and kind in (None, "table"):
            kind = "table"
            if not TABLE_SEP_RE.match(line):
                items += 1
        elif kind is None or kind == "table":
            break
        j += 1
    if kind == "table":
        items -= 1  # the header row
    return kind, items


def _list_count_findings(package: Package) -> list[dict]:
    findings = []
    for rel in package.ordered_files():
        lines, fenced = package.files[rel], package.fenced[rel]
        for idx, line in enumerate(lines):
            if fenced[idx] or HEADING_RE.match(line):
                continue
            text = CITATION_RE.sub("", line).rstrip()
            lead = LEAD_IN_RE.search(text) if text.endswith(":") else None
            if lead and not NOT_A_COUNT_BEFORE_RE.search(text[: lead.start("n")]):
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
                if NOT_A_COUNT_BEFORE_RE.search(text[: match.start("n")]):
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


def _description_count_findings(package: Package) -> list[dict]:
    description, first, body = package.description_and_body()
    if not description:
        return []
    body_counts: dict[str, set[int]] = {}
    for _, line in body:
        for match in COUNTED_RE.finditer(CITATION_RE.sub("", line)):
            body_counts.setdefault(match.group(2).lower(), set()).add(_number(match.group(1)))
    findings = []
    seen = set()
    for match in COUNTED_RE.finditer(description):
        noun = match.group(2).lower()
        stated = _number(match.group(1))
        if noun in UNIT_NOUNS or (noun, stated) in seen:
            continue
        seen.add((noun, stated))
        others = body_counts.get(noun)
        if others and stated not in others:
            findings.append(_finding(
                "description count", "SKILL.md", first, f"description: {description}",
                f"the description says {match.group(0)}, but the body gives {noun} only as "
                + ", ".join(str(n) for n in sorted(others)),
            ))
    return findings


def _singular(noun: str) -> str:
    noun = noun.lower()
    return noun[:-1] if noun.endswith("s") and len(noun) > 3 else noun


def _corrected_count_findings(package: Package) -> list[dict]:
    """A count the package corrects in so many words ("58 globs, not 60") and
    still states the old way elsewhere."""
    corrections = []
    for rel in package.ordered_files():
        for line_no, line in package.prose(rel):
            for match in CORRECTION_RE.finditer(line):
                right, wrong = _number(match.group("n")), _number(match.group("m"))
                if right != wrong:
                    corrections.append((rel, line_no, _singular(match.group("noun")), wrong,
                                        match.group(0)))
    findings = []
    for rel_c, line_c, noun, wrong, said in corrections:
        stale = re.compile(
            r"(?<![\w.])(" + NUMBER + r")\s+(" + re.escape(noun) + r"s?)\b(?!\s*,?\s*\(?not\b)", re.I
        )
        for rel in package.ordered_files():
            for line_no, line in package.prose(rel):
                if (rel, line_no) == (rel_c, line_c):
                    continue
                for match in stale.finditer(line):
                    if _number(match.group(1)) == wrong:
                        findings.append(_finding(
                            "corrected count", rel, line_no, line,
                            f"says {match.group(0)}, but the package's own correction at "
                            f"{rel_c}:{line_c} says {said}",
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
    if dist is not None and meta.get("skill_type") != "stack":
        checked += ["tier count", "item total"]
        findings += _tier_line_findings(package, dist, _metadata_counts(meta, dist))
    checked.append("T2 annotations")
    findings += _t2_annotation_findings(package)
    checked.append("list count")
    findings += _list_count_findings(package)
    checked.append("description count")
    findings += _description_count_findings(package)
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
        print(json.dumps(prose_count_findings(package), indent=2, ensure_ascii=False))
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
