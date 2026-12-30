"""skf-sync-tier-counts.py: update-skill brings the tier counts SKILL.md states up to its new metadata.json.

create-skill writes the confidence summary into SKILL.md's Overview ("T1 (36
entries) ...; T1-low (50) ..."), and update-skill recounts metadata.json's
confidence_distribution from the provenance map on every update, but merges
SKILL.md's prose, so the line kept the first version's counts (oms-cognee
1.6.14 said 36 and 50 while its metadata.json said 78 and 32). update-skill
now runs this helper after its metadata write (write.md §3b, write-metadata.md).
It reads the counts with the patterns of Test Skill's claim check, so the
check finds no tier count disagreement afterwards.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPTS = REPO / "skills" / "bmod-skf" / "scripts"
SCRIPT = SCRIPTS / "skf-sync-tier-counts.py"
COHERENCE = REPO / "skills" / "skf-test-skill" / "scripts" / "check-metadata-coherence.py"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


mod = _load("skf_sync_tier_counts", SCRIPT)
coherence = _load("check_metadata_coherence_for_sync", COHERENCE)
hash_content = _load("skf_hash_content_for_sync", SCRIPTS / "skf-hash-content.py")

COGNEE_LINE = ("- **Confidence:** T1 (36 entries) where an ast-grep recipe extracted the signature from the source "
               "tree; T1-low (50) where it was read by eye: the `__version__` variable `[SRC:cognee/__init__.py:L1]`\n")
SKILL_MD = (
    "---\nname: demo\ndescription: Demo. Use when testing the tier counts sync.\n---\n\n"
    "# Demo\n\n## Overview\n\n" + COGNEE_LINE +
    "- **Enrichment:** 12 T2 annotations from QMD\n\n"
    "```text\nT1 (36 entries) inside a fence stays\n```\n\n"
    "<!-- [MANUAL:notes] -->\nOur own count: 50 T1-low.\n<!-- [/MANUAL:notes] -->\n"
)


def _write(root: Path, skill_md: str | bytes, dist: dict, **meta) -> Path:
    package = root / "pkg"
    package.mkdir(parents=True, exist_ok=True)
    data = skill_md.encode("utf-8") if isinstance(skill_md, str) else skill_md
    (package / "SKILL.md").write_bytes(data)
    (package / "metadata.json").write_text(json.dumps({"name": "demo", "confidence_distribution": dist, **meta}),
                                           encoding="utf-8")
    return package


def _sync(package: Path, *extra: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SCRIPT), "sync", "--skill-md", str(package / "SKILL.md"),
                           "--metadata", str(package / "metadata.json"), *extra],
                          capture_output=True, text=True, encoding="utf-8", timeout=120)


def _tier_findings(package: Path) -> list[dict]:
    result = coherence.prose_count_findings(coherence.load_package(package))
    return [f for f in result["findings"] if f["rule"] == "tier count"]


def _entry(i: int, source: str) -> dict:
    return {"export_name": f"f{i}", "export_type": "function", "params": [], "return_type": None,
            "source_file": "src/a.py", "source_line": i + 1, "confidence": source,
            "extraction_method": "ast-grep" if source == "T1" else "source-read", "signature_source": source,
            "ast_node_type": "function_definition" if source == "T1" else None}


def _distribution_of(root: Path, t1: int, t1_low: int) -> dict:
    """confidence_distribution as skf-render-metadata-stats.py bins a provenance map of t1 T1 and t1_low
    T1-low entries, the helper write.md §3b's metadata call takes it from."""
    pmap = root / f"map-{t1}-{t1_low}.json"
    entries = [_entry(i, "T1") for i in range(t1)] + [_entry(t1 + i, "T1-low") for i in range(t1_low)]
    pmap.write_text(json.dumps({"skill_name": "demo", "entries": entries}), encoding="utf-8")
    proc = subprocess.run([sys.executable, str(SCRIPTS / "skf-render-metadata-stats.py"), str(pmap)],
                          input=json.dumps({"exports_public_api": t1 + t1_low, "exports_internal": 0,
                                            "scripts": [], "assets": []}),
                          capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)["confidence_distribution"]


def test_an_update_whose_map_moves_the_counts_rewrites_the_confidence_line(tmp_path):
    first = _distribution_of(tmp_path, 36, 50)
    package = _write(tmp_path, SKILL_MD, first)
    assert _tier_findings(package) == []
    # The next version's map: 42 exports gained an ast-grep signature.
    after = _distribution_of(tmp_path, 78, 32)
    assert after == {"t1": 78, "t1_low": 32, "t2": 0, "t3": 0}
    (package / "metadata.json").write_text(json.dumps({"name": "demo", "confidence_distribution": after}),
                                           encoding="utf-8")
    assert {f["reason"] for f in _tier_findings(package)} >= {
        "says T1 (36 entries), but metadata.json confidence_distribution.t1 is 78"}

    proc = _sync(package)
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout)
    assert out["changed"] is True
    assert out["rewritten"] == [{"line": 10, "from": "T1 (36 entries)", "to": "T1 (78 entries)"},
                                {"line": 10, "from": "T1-low (50)", "to": "T1-low (32)"}]
    text = (package / "SKILL.md").read_text(encoding="utf-8")
    assert COGNEE_LINE.replace("(36 entries)", "(78 entries)").replace("(50)", "(32)") in text
    # The claim check now finds no tier count it disagrees with, but the [MANUAL] one the user owns.
    assert [f["line"] for f in _tier_findings(package)] == [18]


def test_it_changes_nothing_else(tmp_path):
    package = _write(tmp_path, SKILL_MD, {"t1": 78, "t1_low": 32, "t2": 0, "t3": 0})
    out = json.loads(_sync(package).stdout)
    text = (package / "SKILL.md").read_text(encoding="utf-8")
    # Annotations, a fence and a [MANUAL] block keep what they say.
    assert "12 T2 annotations" in text
    assert "T1 (36 entries) inside a fence stays" in text
    assert "Our own count: 50 T1-low." in text
    # The stale [MANUAL] count is named for the user, never rewritten.
    assert out["left"] == [{"line": 18, "reason": "says 50 T1-low inside a [MANUAL] block, while metadata.json's "
                                                  "confidence_distribution.t1_low is 32"}]
    assert out["warnings"] == ["SKILL.md line 18 says 50 T1-low inside a [MANUAL] block, while metadata.json's "
                               "confidence_distribution.t1_low is 32: correct it by hand"]
    before = SKILL_MD.splitlines()
    after = text.splitlines()
    assert [i for i, (a, b) in enumerate(zip(before, after)) if a != b] == [9]
    assert hash_content.find_manual_blocks((package / "SKILL.md").read_bytes()) \
        == hash_content.find_manual_blocks(SKILL_MD.encode("utf-8"))


def test_the_frontmatter_is_never_rewritten(tmp_path):
    skill_md = "---\nname: demo\ndescription: 40 T1 names. Use when testing.\n---\n\n- 40 T1\n"
    package = _write(tmp_path, skill_md, {"t1": 41, "t1_low": 0, "t2": 0, "t3": 0})
    out = json.loads(_sync(package).stdout)
    assert (package / "SKILL.md").read_text(encoding="utf-8") == skill_md.replace("- 40 T1", "- 41 T1")
    assert out["left"] == [{"line": 3, "reason": "says 40 T1 in the frontmatter, which the description guard owns, "
                                                 "while metadata.json's confidence_distribution.t1 is 41"}]


def test_a_second_run_writes_nothing(tmp_path):
    package = _write(tmp_path, SKILL_MD, {"t1": 78, "t1_low": 32, "t2": 0, "t3": 0})
    assert json.loads(_sync(package).stdout)["changed"] is True
    before = (package / "SKILL.md").read_bytes()
    again = json.loads(_sync(package).stdout)
    assert again["changed"] is False and again["rewritten"] == []
    assert (package / "SKILL.md").read_bytes() == before


def test_bom_and_crlf_survive(tmp_path):
    data = ("\ufeff# Demo\r\n\r\n- **Confidence:** 40 T1, 5 T1-low, 10 T2 and 4 T3\r\n").encode("utf-8")
    package = _write(tmp_path, data, {"t1": 41, "t1_low": 4, "t2": 10, "t3": 0})
    assert _sync(package).returncode == 0
    assert (package / "SKILL.md").read_bytes() == \
        "\ufeff# Demo\r\n\r\n- **Confidence:** 41 T1, 4 T1-low, 10 T2 and 0 T3\r\n".encode("utf-8")


def test_a_count_of_one_rewrites_the_number_not_the_tier(tmp_path):
    package = _write(tmp_path, "Confidence: T1 (1), T1-low (1 entry)\n", {"t1": 5, "t1_low": 1, "t2": 0, "t3": 0})
    out = json.loads(_sync(package).stdout)
    assert out["rewritten"] == [{"line": 1, "from": "T1 (1)", "to": "T1 (5)"}]
    assert (package / "SKILL.md").read_text(encoding="utf-8") == "Confidence: T1 (5), T1-low (1 entry)\n"


def test_an_all_tier_line_the_counts_no_longer_bear_out_is_left_with_a_warning(tmp_path):
    package = _write(tmp_path, "- 86 exports, all T1\n", {"t1": 78, "t1_low": 8, "t2": 0, "t3": 0})
    out = json.loads(_sync(package).stdout)
    assert out["changed"] is False
    assert out["left"][0]["line"] == 1 and "all T1" in out["left"][0]["reason"]
    assert out["warnings"][0].endswith(": correct it by hand")


def test_an_item_total_that_was_the_tier_sum_becomes_the_new_sum(tmp_path):
    """The qmd-cli Overview form: the counts alone moved, so the line said 86 exports of 78 + 32."""
    package = _write(tmp_path, "- 86 exports extracted from 11 files (36 T1 AST, 50 T1-low), 16 T2 annotations\n",
                     {"t1": 78, "t1_low": 32, "t2": 0, "t3": 0},
                     stats={"exports_documented": 110, "exports_public_api": 110})
    out = json.loads(_sync(package).stdout)
    assert (package / "SKILL.md").read_text(encoding="utf-8") == (
        "- 110 exports extracted from 11 files (78 T1 AST, 32 T1-low), 16 T2 annotations\n")
    assert out["rewritten"][0] == {"line": 1, "from": "86 exports", "to": "110 exports"}
    assert out["left"] == [] and out["warnings"] == []
    findings = coherence.prose_count_findings(coherence.load_package(package))["findings"]
    assert [f for f in findings if f["rule"] in ("tier count", "item total")] == []


def test_an_item_total_that_was_not_the_tier_sum_is_left_with_a_warning(tmp_path):
    package = _write(tmp_path, "- 90 exports (36 T1, 50 T1-low)\n", {"t1": 78, "t1_low": 32, "t2": 0, "t3": 0})
    out = json.loads(_sync(package).stdout)
    assert (package / "SKILL.md").read_text(encoding="utf-8") == "- 90 exports (78 T1, 32 T1-low)\n"
    assert [entry["from"] for entry in out["rewritten"]] == ["36 T1", "50 T1-low"]
    assert out["left"][0]["line"] == 1 and "90 exports" in out["left"][0]["reason"]
    assert "new sum is 110" in out["left"][0]["reason"]
    assert out["warnings"][0].endswith(": correct it by hand")


def test_a_parenthesized_count_is_not_read_as_a_total(tmp_path):
    package = _write(tmp_path, "**Confidence:** T1 (36 entries); T1-low (50 entries)\n",
                     {"t1": 78, "t1_low": 32, "t2": 0, "t3": 0})
    out = json.loads(_sync(package).stdout)
    assert (package / "SKILL.md").read_text(encoding="utf-8") == "**Confidence:** T1 (78 entries); T1-low (32 entries)\n"
    assert out["left"] == [] and len(out["rewritten"]) == 2


def test_check_writes_nothing(tmp_path):
    package = _write(tmp_path, SKILL_MD, {"t1": 78, "t1_low": 32, "t2": 0, "t3": 0})
    out = json.loads(_sync(package, "--check").stdout)
    assert out["changed"] is True and len(out["rewritten"]) == 2
    assert (package / "SKILL.md").read_text(encoding="utf-8") == SKILL_MD


@pytest.mark.parametrize("meta", [{"skill_type": "stack"}, {"confidence_distribution": None},
                                  {"confidence_distribution": {"t1": -1}}])
def test_a_stack_or_no_distribution_is_skipped(tmp_path, meta):
    package = _write(tmp_path, SKILL_MD, {"t1": 78, "t1_low": 32, "t2": 0, "t3": 0})
    data = {"name": "demo", "confidence_distribution": {"t1": 78, "t1_low": 32, "t2": 0, "t3": 0}, **meta}
    (package / "metadata.json").write_text(json.dumps(data), encoding="utf-8")
    out = json.loads(_sync(package).stdout)
    assert out["status"] == "skipped" and out["changed"] is False
    assert (package / "SKILL.md").read_text(encoding="utf-8") == SKILL_MD


def test_a_missing_file_is_an_input_error(tmp_path):
    package = _write(tmp_path, SKILL_MD, {"t1": 1, "t1_low": 0, "t2": 0, "t3": 0})
    (package / "metadata.json").unlink()
    proc = _sync(package)
    assert proc.returncode == 1 and json.loads(proc.stderr)["status"] == "error"


@pytest.mark.parametrize("sep", [  # what str.splitlines() also ends a line at, and no editor does
    "\x0b", "\x0c", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029"], ids=ascii)
def test_a_line_ends_where_the_claim_check_ends_one(tmp_path, sep):
    text = (f"a{sep}``` opens nothing\n**Confidence:** T1 (36 entries)\r\n<!-- [MANUAL:x] -->\n- T1 (36 entries)\n"
            "<!-- [/MANUAL:x] -->")
    package = _write(tmp_path, text, {"t1": 78, "t1_low": 0, "t2": 0, "t3": 0})
    out = json.loads(_sync(package).stdout)
    assert [c["line"] for c in out["rewritten"]] == [2]
    assert [c["line"] for c in out["left"]] == [f["line"] for f in _tier_findings(package)] == [4]
    assert (package / "SKILL.md").read_bytes().decode("utf-8") == text.replace("36", "78", 1)


@pytest.mark.parametrize("end", ["\n", "\r\n", "\r"], ids=ascii)
def test_every_line_end_ends_a_line(tmp_path, end):
    text = end.join(["---", "name: d", "---", "```", "36 T1", "```", "36 T1", ""])
    package = _write(tmp_path, "", {"t1": 78, "t1_low": 0, "t2": 0, "t3": 0})
    (package / "SKILL.md").write_bytes(text.encode())
    assert [c["line"] for c in json.loads(_sync(package).stdout)["rewritten"]] == [7]
    assert (package / "SKILL.md").read_bytes().decode() == text[::-1].replace("63", "87", 1)[::-1]


def test_the_patterns_are_the_claim_checks():
    """The rewrite reads a count exactly where the claim check's tier count rule reads one."""
    for name in ("DIGITS", "TIER", "MAX_LINE_CHARS"):
        assert getattr(mod, name) == getattr(coherence, name), name
    for name in ("TIER_COUNT_RE", "TIER_PAREN_COUNT_RE", "ANNOTATION_TAIL_RE", "ALL_TIER_RE", "TOTAL_RE",
                 "FENCE_RE", "CITATION_RE"):
        assert getattr(mod, name).pattern == getattr(coherence, name).pattern, name
        assert getattr(mod, name).flags == getattr(coherence, name).flags, name
    assert mod.MANUAL_OPEN_RE.pattern.encode() == hash_content._OPEN_RE.pattern
    assert mod.MANUAL_CLOSE_RE.pattern.encode() == hash_content._CLOSE_RE.pattern


def test_update_skill_runs_it_after_the_metadata_write():
    metadata_step = (REPO / "skills/skf-update-skill/references/write-metadata.md").read_text(encoding="utf-8")
    assert "syncTierCountsHelper: '{project-root}/_bmad/skf/scripts/skf-sync-tier-counts.py'" in metadata_step
    assert metadata_step.index("uv run {buildChangeManifestHelper} metadata") \
        < metadata_step.index('uv run {syncTierCountsHelper} sync --skill-md "{skill_package}/SKILL.md" '
                              '--metadata "{skill_package}/metadata.json"')
    # what the step says the helper changes and warns about matches what it does
    assert ("it also rewrites an item total (\"86 exports extracted (36 T1, 50 T1-low)\") that equalled the line's "
            "old tier sum to the new sum, and changes nothing else") in metadata_step
    assert "or an item total beside rewritten counts that did not equal their old sum)" in metadata_step
    write = (REPO / "skills/skf-update-skill/references/write.md").read_text(encoding="utf-8")
    assert "§3b's `metadata` call (it takes the login of an old source address out) and its tier count sync, both " \
           "outside `[MANUAL]` blocks, and verify-publish.md §6 and §7 make the only edits after the merge" in write
    assert "- Tier counts rewritten in SKILL.md:" in write
    assert '"scripts/skf-sync-tier-counts.py"' in (REPO / "skills/bmod-skf/bmod.toml").read_text(encoding="utf-8")
