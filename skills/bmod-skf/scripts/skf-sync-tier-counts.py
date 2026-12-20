# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""SKF Sync Tier Counts: rewrite the confidence tier counts SKILL.md states from metadata.json.

create-skill writes the skill's confidence summary into SKILL.md's Overview,
such as "**Confidence:** T1 (36 entries) ...; T1-low (50) ...", from the
counts it compiled. update-skill recounts metadata.json's
`confidence_distribution` on every update but merges SKILL.md's prose, so
the line kept the counts of the version it was first written for
(oms-cognee 1.6.14 still said T1 36 and T1-low 50, 1.6.2's, while its
metadata.json said 78 and 32). update-skill runs this helper after its
metadata write (write.md §3b), so the counts follow the new metadata.

Subcommand:

  sync --skill-md <SKILL.md> --metadata <metadata.json> [--check]

It reads each tier count the same way Test Skill's claim check reads it
(check-metadata-coherence.py --skill-dir, the "tier count" rule, whose
patterns are copied here): "N T1", "N T1-low", "N T2" or "N T3", and
"T1 (N)" or "T1 (N entries)" (the parentheses hold the count alone or with
an item noun), on a line outside the frontmatter and code fences, with the
citations of the line set aside. A count that "annotations" (or notes,
tags, enrichments) follows counts annotations, not extracted items, and is
left alone. Each count that differs from metadata.json's
`confidence_distribution` (t1, t1_low, t2, t3) is rewritten in place, so
the claim check's tier count rule finds no disagreement there afterwards.
On a line whose counts it rewrites, an item total ("86 exports extracted
(36 T1, 50 T1-low)", read as the claim check's item total rule reads it)
that equalled the sum of the line's tier counts is rewritten to their new
sum; any other total there is left as it is, listed in `left` with a
warning, since no count of the line says what it should be. Nothing else
on the line changes.

It never rewrites a line inside a [MANUAL] block (`<!-- [MANUAL:name] -->`
to `<!-- [/MANUAL:name] -->`), which the user owns, or in the frontmatter,
whose description metadata.json mirrors and the description guard checks:
a stale count there is listed in `left` with a warning. A line that says "N <items>, all T1" while
metadata.json holds other tiers is listed the same way: no single number
fixes it. A stack skill, whose distribution bins its constituents' items,
and a metadata.json with no readable `confidence_distribution` are
`skipped`, and nothing is read or written.

The file is rewritten only when a count changed, through
skf-atomic-write.py write, its bytes otherwise unchanged (a BOM and CRLF
line endings included). --check writes nothing and reports what it would
rewrite.

Output (stdout, exit 0):

  {
    "status": "ok" | "skipped",
    "reason": "<why it was skipped>" (skipped only),
    "skill_md": "<path, / separators>",
    "changed": true | false,
    "rewritten": [{"line": N, "from": "T1 (36 entries)", "to": "T1 (78 entries)"}],
    "left": [{"line": N, "reason": "..."}],
    "warnings": ["..."]
  }

Exit codes:
  0  done (or skipped)
  1  input error, nothing written: SKILL.md or metadata.json is missing,
     is a link, or cannot be read as UTF-8 text or a JSON object
  2  write failed (one line on stderr names it)
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ATOMIC_WRITE = Path(__file__).resolve().parent / "skf-atomic-write.py"
ATOMIC_TIMEOUT_SEC = 120
MAX_LINE_CHARS = 32_000

# Keep identical to DIGITS, TIER, TIER_COUNT_RE, TIER_PAREN_COUNT_RE,
# ANNOTATION_TAIL_RE, ALL_TIER_RE, TOTAL_NOUNS, TOTAL_RE, FENCE_RE and
# CITATION_RE in skills/skf-test-skill/scripts/check-metadata-coherence.py
# (tests/bmod-skf/test_skf_sync_tier_counts.py pins the copies).
DIGITS = r"\d{1,9}(?!\d)"
TIER = r"(?:T1-low|T1|T2|T3)(?![\w-])"
TIER_COUNT_RE = re.compile(r"(?<![\w.])(" + DIGITS + r")[ \t]+(T1-low|T1|T2|T3)(?![\w-])")
TIER_PAREN_COUNT_RE = re.compile(
    r"(?<![\w-])(T1-low|T1|T2|T3)[ \t]*\((" + DIGITS + r")"
    r"(?:[ \t]+(?:entries|entry|items?|exports?|names?|symbols?|definitions?|functions?))?\)(?![\w-])"
)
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
FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")
CITATION_RE = re.compile(r"\[(?:(?:SRC|AST|EXT|QMD|DOC|AST-low|SRC-low)[:\]]|from skill:)[^\]]*\]")

# Keep identical to _OPEN_RE and _CLOSE_RE in skf-hash-content.py (as str patterns).
MANUAL_OPEN_RE = re.compile(r"<!--\s*\[MANUAL:([^\]]+)\]\s*-->")
MANUAL_CLOSE_RE = re.compile(r"<!--\s*\[/MANUAL:([^\]]+)\]\s*-->")

TIER_KEYS = {"T1-low": "t1_low", "T1": "t1", "T2": "t2", "T3": "t3"}
BOM = "\ufeff"


class InputError(Exception):
    """Exit 1: nothing was written."""


class WriteError(Exception):
    """Exit 2: a write failed."""


def distribution(meta: dict) -> dict | None:
    """metadata.json's confidence_distribution as four non-negative integers, else None."""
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


def _strip_citations(line: str) -> tuple[str, list[int]]:
    """The line with its citations removed, as the claim check reads it, and for each kept character its
    index in the line."""
    kept, index, at = [], [], 0
    for m in CITATION_RE.finditer(line):
        kept.append(line[at:m.start()])
        index.extend(range(at, m.start()))
        at = m.end()
    kept.append(line[at:])
    index.extend(range(at, len(line)))
    return "".join(kept), index


def _span(index: list[int], start: int, end: int) -> tuple[int, int] | None:
    """The line span of the stripped text's [start, end), when it is one unbroken run of the line."""
    if end <= start or index[end - 1] - index[start] != end - start - 1:
        return None
    return index[start], index[end - 1] + 1


def _counts(text: str) -> list[tuple[int, int, int, str, str, str]]:
    """(number start, number end, stated, tier, as written, as written with {n} for the number) of each
    tier count of the stripped text that counts extracted items, in order."""
    found = []
    for m, num, tier in ([(m, 1, 2) for m in TIER_COUNT_RE.finditer(text)]
                         + [(m, 2, 1) for m in TIER_PAREN_COUNT_RE.finditer(text)]):
        if ANNOTATION_TAIL_RE.match(text, m.end()):
            continue
        written = m.group(0)
        at, end = m.start(num) - m.start(), m.end(num) - m.start()
        found.append((m.start(num), m.end(num), int(m.group(num)), m.group(tier), written,
                      written[:at] + "{n}" + written[end:]))
    return sorted(found)


# A line with its end, ended where the claim check ends one: not at a form feed or a U+2028, as str.splitlines() does.
LINE_RE = re.compile(r"[^\r\n]*(?:\r\n|\n|\r)|[^\r\n]+")


def sync_text(text: str, dist: dict) -> tuple[str, list[dict], list[dict]]:
    """(the rewritten text, rewritten counts, counts left with their reason)."""
    lines = LINE_RE.findall(text)
    out, rewritten, left = [], [], []
    in_front = bool(lines) and lines[0].rstrip("\r\n") == "---"
    fence: str | None = None
    manual: list[str] = []
    for no, raw in enumerate(lines, 1):
        body = raw.rstrip("\r\n")
        ending = raw[len(body):]
        if in_front:
            if no > 1 and body.strip() == "---":
                in_front = False
            elif no > 1 and len(body) <= MAX_LINE_CHARS:
                stripped, _ = _strip_citations(body)
                for _, _, stated, tier, written, _ in _counts(stripped):
                    if stated != dist[TIER_KEYS[tier]]:
                        left.append({"line": no, "reason": f"says {written} in the frontmatter, which the description "
                                     f"guard owns, while metadata.json's confidence_distribution."
                                     f"{TIER_KEYS[tier]} is {dist[TIER_KEYS[tier]]}"})
            out.append(raw)
            continue
        if len(body) > MAX_LINE_CHARS:  # no rule of the claim check reads it
            out.append(raw)
            continue
        match = FENCE_RE.match(body)
        if fence is not None:
            if match and match.group(1).startswith(fence):
                fence = None
            out.append(raw)
            continue
        if match:
            fence = match.group(1)[0] * 3
            out.append(raw)
            continue
        opens = [m.group(1).strip() for m in MANUAL_OPEN_RE.finditer(body)]
        closes = [m.group(1).strip() for m in MANUAL_CLOSE_RE.finditer(body)]
        in_manual = bool(manual) or bool(opens) or bool(closes)
        manual.extend(opens)
        for name in closes:
            if name in manual:
                manual.remove(name)
        stripped, index = _strip_citations(body)
        counts = _counts(stripped)
        stale = [c for c in counts if c[2] != dist[TIER_KEYS[c[3]]]]
        all_tier = ALL_TIER_RE.search(stripped)
        if all_tier and not counts:
            tier = all_tier.group(1)
            total = next(iter(TOTAL_RE.finditer(stripped, 0, all_tier.start())), None)
            others = {k: v for k, v in dist.items() if k != TIER_KEYS[tier] and v}
            if total is not None and (others or int(total.group(1)) != dist[TIER_KEYS[tier]]):
                left.append({"line": no, "reason": f"says {total.group(0).strip()}, all {tier}, which metadata.json's "
                             f"confidence_distribution no longer bears out ({_dist_text(dist)})"})
        if not stale:
            out.append(raw)
            continue
        if in_manual:
            for _, _, stated, tier, written, _ in stale:
                left.append({"line": no, "reason": f"says {written} inside a [MANUAL] block, while metadata.json's "
                             f"confidence_distribution.{TIER_KEYS[tier]} is {dist[TIER_KEYS[tier]]}"})
            out.append(raw)
            continue
        edits, kept = [], {c[0]: c[2] for c in counts}
        for start, end, stated, tier, written, form in stale:
            span = _span(index, start, end)
            recorded = dist[TIER_KEYS[tier]]
            if span is None:
                left.append({"line": no, "reason": f"says {written}, a count a citation splits, while metadata.json's "
                             f"confidence_distribution.{TIER_KEYS[tier]} is {recorded}"})
                continue
            kept[start] = recorded
            edits.append((span, recorded, {"line": no, "from": written, "to": form.replace("{n}", str(recorded))}))
        if edits:
            old_sum, new_sum = sum(c[2] for c in counts), sum(kept.values())
            for total in TOTAL_RE.finditer(stripped):
                if total.start(1) in kept:  # the count of "T1 (36 entries)", not a total
                    continue
                stated_total, words = int(total.group(1)), total.group(0).strip()
                span = _span(index, total.start(1), total.end(1))
                if stated_total == old_sum and span is not None:
                    written_total = total.group(0).rstrip()
                    edits.append((span, new_sum, {"line": no, "from": written_total,
                                                  "to": str(new_sum) + written_total[len(total.group(1)):]}))
                else:
                    left.append({"line": no, "reason": f"says {words} beside tier counts it rewrote, a total that "
                                 f"did not equal their sum ({old_sum}), so it is left as it is; their new sum "
                                 f"is {new_sum}"})
        new, at = [], 0
        for span, number, entry in sorted(edits, key=lambda edit: edit[0][0]):
            new.append(body[at:span[0]])
            new.append(str(number))
            at = span[1]
            rewritten.append(entry)
        new.append(body[at:])
        out.append("".join(new) + ending)
    return "".join(out), rewritten, left


def _dist_text(dist: dict) -> str:
    return ", ".join(f"{key} {dist[key]}" for key in ("t1", "t1_low", "t2", "t3"))


def _read_text(path: Path, what: str) -> str:
    if path.is_symlink() or not path.is_file():
        raise InputError(f"{what} {path.as_posix()} is not a file")
    try:
        return path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"cannot read {what} {path.as_posix()}: {exc}") from exc


def _atomic_write(target: Path, data: bytes) -> None:
    try:
        proc = subprocess.run([sys.executable, str(ATOMIC_WRITE), "write", "--target", str(target)], input=data,
                              capture_output=True, timeout=ATOMIC_TIMEOUT_SEC, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise WriteError(f"skf-atomic-write.py write did not run for {target.as_posix()}: {exc}") from exc
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip().splitlines()
        raise WriteError(f"cannot write {target.as_posix()}: {detail[-1] if detail else proc.returncode}")


def sync(skill_md: Path, metadata: Path, check: bool = False) -> dict:
    """Rewrite SKILL.md's tier counts from metadata.json (see the module docstring)."""
    try:
        meta = json.loads(_read_text(metadata, "metadata.json").lstrip(BOM))
    except ValueError as exc:
        raise InputError(f"metadata.json {metadata.as_posix()} is not JSON: {exc}") from exc
    if not isinstance(meta, dict):
        raise InputError(f"metadata.json {metadata.as_posix()} is not a JSON object")
    text = _read_text(skill_md, "SKILL.md")
    result = {"status": "ok", "skill_md": skill_md.as_posix(), "changed": False, "rewritten": [], "left": [],
              "warnings": []}
    if meta.get("skill_type") == "stack":
        return {**result, "status": "skipped",
                "reason": "a stack skill's confidence_distribution bins its constituents' items"}
    dist = distribution(meta)
    if dist is None:
        return {**result, "status": "skipped",
                "reason": "metadata.json has no confidence_distribution of four non-negative integers"}
    bom = text.startswith(BOM)
    new, rewritten, left = sync_text(text[1:] if bom else text, dist)
    if bom:
        new = BOM + new
    result.update(rewritten=rewritten, left=left, changed=new != text)
    for item in left:
        result["warnings"].append(f"SKILL.md line {item['line']} {item['reason']}: correct it by hand")
    if result["changed"] and not check:
        _atomic_write(skill_md, new.encode("utf-8"))
    return result


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="skf-sync-tier-counts.py", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("sync", help="rewrite SKILL.md's tier counts from metadata.json's confidence_distribution")
    p.add_argument("--skill-md", required=True, type=Path, help="the skill package's SKILL.md")
    p.add_argument("--metadata", required=True, type=Path, help="the skill package's metadata.json")
    p.add_argument("--check", action="store_true", help="write nothing: report what would be rewritten")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        result = sync(args.skill_md, args.metadata, args.check)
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
