"""Unit tests for skills/skf-test-skill/scripts/check-metadata-coherence.py.

Verifies the §4b metadata export-count coherence cross-check (barrel intra-drift,
documented-surface drift, named-export exclusion, cross-cluster info note, stack /
reference-app skips, threshold override, CLI exit codes) that coverage-check.md now
delegates to instead of computing count-drift arithmetic in-prompt.
"""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

SCRIPT = (
    Path(__file__).resolve().parents[2]
    / "skills"
    / "skf-test-skill"
    / "scripts"
    / "check-metadata-coherence.py"
)

spec = importlib.util.spec_from_file_location("cmc", SCRIPT)
cmc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cmc)


def test_cluster_a_intra_divergence_fires():
    # 55 vs 48 → 12.7% → rounds to 13% > 10 → Medium
    r = cmc.check({"clusterA": {"exports_public_api": 55, "exports_length": 48}})
    titles = [f["title"] for f in r["findings"]]
    assert "metadata drift: barrel export counts diverge" in titles
    a = next(f for f in r["findings"] if "barrel export counts" in f["title"])
    assert a["severity"] == "Medium"
    assert a["driftPct"] == 13
    assert "stats.exports_public_api=55" in a["detail"]
    assert "exports[].length=48" in a["detail"]


def test_cluster_a_within_threshold_silent():
    # 55 vs 51 → 7.3% ≤ 10 → no barrel finding
    r = cmc.check({"clusterA": {"exports_public_api": 55, "exports_length": 51}})
    assert all("barrel export counts" not in f["title"] for f in r["findings"])


def test_cluster_b_named_export_exclusion():
    # provenance raw has 3 `::` methods that must NOT count; named = 88
    names = [f"n{i}" for i in range(88)] + [f"T::m{i}" for i in range(48)]
    r = cmc.check(
        {
            "clusterB": {"exports_documented": 92},
            "provenanceExportNames": names,
        }
    )
    # 92 vs 88 → 4.3% ≤ 10 → no documented-surface drift
    assert all("documented-surface" not in f["title"] for f in r["findings"])
    assert r["clusterBCounts"]["provenance named-exports"] == 88


def test_cluster_b_raw_count_would_false_positive_but_named_does_not():
    # If the raw 136 were used it would drift ~32% vs 92; named (88) stays clean.
    names = [f"n{i}" for i in range(88)] + [f"T::m{i}" for i in range(48)]
    r = cmc.check(
        {
            "clusterB": {"exports_documented": 92},
            "provenanceExportNames": names,
            "confidenceDistribution": {"t1": 60, "t1_low": 10, "t2": 15, "t3": 7},
        }
    )
    # confidence sum = 92; cluster B = {92, 88, 92} → drift (92-88)/92 = 4.3% ≤ 10
    assert all("documented-surface" not in f["title"] for f in r["findings"])
    assert r["clusterBCounts"]["confidence_distribution sum"] == 92


def test_confidence_distribution_intra_drift_fires():
    # exports_documented 85, confidence sum 100 → (100-85)/100 = 15% > 10 → Medium
    r = cmc.check(
        {
            "clusterB": {"exports_documented": 85},
            "confidenceDistribution": {"t1": 100, "t1_low": 0, "t2": 0, "t3": 0},
        }
    )
    b = next(f for f in r["findings"] if "documented-surface" in f["title"])
    assert b["severity"] == "Medium"
    assert b["driftPct"] == 15


def test_cross_cluster_info_note():
    # barrel repr 55, documented repr 114 → 51.8% > 10 → Info note
    r = cmc.check(
        {
            "clusterA": {"exports_public_api": 55, "exports_length": 55},
            "clusterB": {"exports_documented": 114},
        }
    )
    info = next(f for f in r["findings"] if f["severity"] == "Info")
    assert info["title"] == "multi-denominator reporting: barrel vs documented surface"
    assert info["detail"] == "barrel=55, documented=114"


def test_cross_cluster_within_threshold_silent():
    r = cmc.check(
        {
            "clusterA": {"exports_public_api": 55},
            "clusterB": {"exports_documented": 58},
        }
    )
    assert all(f["severity"] != "Info" for f in r["findings"])


def test_single_count_per_cluster_silent():
    r = cmc.check({"clusterA": {"exports_public_api": 55}})
    assert r["findings"] == []


def test_stack_skipped():
    r = cmc.check(
        {"skillType": "stack", "clusterA": {"exports_public_api": 0, "exports_length": 0}}
    )
    assert r["skipped"] is True
    assert r["findings"] == []
    assert "stack" in r["skipReason"]


def test_reference_app_skipped():
    r = cmc.check(
        {"scopeType": "reference-app", "clusterB": {"exports_documented": 30}}
    )
    assert r["skipped"] is True
    assert r["findings"] == []


def test_invalid_count_type_errors():
    r = cmc.check({"clusterA": {"exports_public_api": "55"}})
    assert r.get("code") == "INVALID_INPUT"


def test_negative_count_errors():
    r = cmc.check({"clusterB": {"exports_documented": -1}})
    assert r.get("code") == "INVALID_INPUT"


def test_custom_threshold():
    # 55 vs 51 → 7.3%; with threshold 5 it now fires
    r = cmc.check(
        {"clusterA": {"exports_public_api": 55, "exports_length": 51}, "driftThresholdPct": 5}
    )
    assert any("barrel export counts" in f["title"] for f in r["findings"])


def test_cli_stdin_roundtrip():
    payload = json.dumps({"clusterA": {"exports_public_api": 55, "exports_length": 48}})
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "--stdin"],
        input=payload,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0
    out = json.loads(proc.stdout)
    assert any("barrel export counts" in f["title"] for f in out["findings"])


def test_cli_no_input_exit_1():
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "--stdin"],
        input="",
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 1


def test_cli_invalid_input_exit_2():
    payload = json.dumps({"clusterB": {"exports_documented": -5}})
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), payload],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 2


def test_cli_inputs_file_ignores_other_keys(tmp_path):
    """coverage-check §4b runs the script on load-coverage-inputs.py metadata's file."""
    path = tmp_path / "coverage-inputs.json"
    payload = {"skillType": "single", "scopeType": None,
               "clusterA": {"exports_public_api": 55, "exports_length": 48},
               "clusterB": {"exports_documented": 50}, "provenanceExportNames": None,
               "confidenceDistribution": None, "declaredNames": ["a"], "stack": None}
    path.write_bytes(json.dumps(payload).encode("utf-8"))
    proc = subprocess.run([sys.executable, str(SCRIPT), "--inputs", str(path)],
                          capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout
    out = json.loads(proc.stdout)
    assert [f["title"] for f in out["findings"]] == ["metadata drift: barrel export counts diverge"]


def test_cli_unreadable_inputs_exit_1(tmp_path):
    proc = subprocess.run([sys.executable, str(SCRIPT), "--inputs", str(tmp_path / "absent.json")],
                          capture_output=True, text=True)
    assert proc.returncode == 1 and "cannot read --inputs" in proc.stderr


# ---------------------------------------------------------------------------
# Advisory prose counts (--skill-dir): the "package disagrees with itself"
# shape of the claim checks. Nothing here reaches check() or the gap ledger.
# ---------------------------------------------------------------------------

import pytest  # noqa: E402

DIST = {"t1": 80, "t1_low": 2, "t2": 0, "t3": 0}
STATS = {"exports_documented": 82, "exports_public_api": 82, "exports_internal": 3, "exports_total": 85}


def _package(tmp_path, body, metadata=None, description="A skill.", files=None):
    root = tmp_path / "pkg"
    root.mkdir(parents=True)
    meta = {"name": "pkg", "version": "1.0.0", "confidence_distribution": DIST, "stats": STATS}
    if metadata is not None:
        meta = metadata
    if meta:
        (root / "metadata.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    head = ["---", "name: pkg", f"description: {description}", "---", "", "# Pkg", ""]
    (root / "SKILL.md").write_text("\n".join(head + list(body)) + "\n", encoding="utf-8")
    for rel, lines in (files or {}).items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return root


def _prose(root):
    return cmc.prose_count_findings(cmc.load_package(root))


def _rules(root):
    return [(f["rule"], f["file"], f["line"]) for f in _prose(root)["findings"]]


@pytest.mark.parametrize("line, expected", [
    ("- Forge tier: Deep. 82 exports: 80 T1 and 2 T1-low.", []),
    ("- Forge tier: Deep. 82 exports: 79 T1 and 2 T1-low.", [("tier count", "SKILL.md", 8)]),
    ("- 82 exports, all T1 (ast-grep).", [("tier count", "SKILL.md", 8)]),
    ("- 85 exports, 82 documented.", []),
    ("- 90 exports: 80 T1 and 2 T1-low.", [("item total", "SKILL.md", 8)]),
    ("- 90 exports documented.", []),  # a total is read only on a line that gives tier counts
    ("- 82 exports, plus 18 T2 changelog annotations.", []),
    ("- 11 T2 and 6 T3 annotations enrich the 82 exports.", []),
    ("- 80 T1 [AST:src/a.py:L3], 2 T1-low [SRC:src/b.py:L9].", []),
])
def test_tier_and_total_rules(tmp_path, line, expected):
    notes = {"references/notes.md": [f"- n{i} [QMD:pkg-temporal:changelog.md]" for i in range(20)]}
    assert _rules(_package(tmp_path, [line], files=notes)) == expected


def test_all_tier_with_the_matching_total(tmp_path):
    meta = {"name": "pkg", "confidence_distribution": {"t1": 0, "t1_low": 0, "t2": 0, "t3": 69}}
    assert _rules(_package(tmp_path, ["- 69 documented items, all T3."], meta)) == []
    assert _rules(_package(tmp_path / "b", ["- 70 documented items, all T3."], meta)) == [
        ("item total", "SKILL.md", 8), ("tier count", "SKILL.md", 8)]


def test_tier_rules_skip_a_stack_skill_and_a_package_with_no_distribution(tmp_path):
    stack = {"name": "pkg", "skill_type": "stack", "confidence_distribution": DIST}
    assert _rules(_package(tmp_path, ["- 5 T1."], stack)) == []
    assert "tier count" not in _prose(_package(tmp_path / "b", ["- 5 T1."], {"name": "pkg"}))["checked"]


def test_t2_annotations_rule_counts_the_qmd_citations(tmp_path):
    notes = [f"- note {i} [QMD:pkg-temporal:changelog.md]" for i in range(3)]
    files = {"references/notes.md": ["# Notes", "", *notes]}
    assert _rules(_package(tmp_path, ["- 3 T2 annotations."], files=files)) == []
    assert _rules(_package(tmp_path / "b", ["- 4 T2 annotations."], files=files)) == [
        ("T2 annotations", "SKILL.md", 8)]
    # "no T2 annotations" is not checked: a documentation-collection [QMD:] citation
    # is not always a T2 annotation, so the claim cannot be settled from the package.
    assert _rules(_package(tmp_path / "c", ["- No T2 annotations."], files=files)) == []
    # t2 in confidence_distribution bins extracted items, not annotations.
    assert _rules(_package(tmp_path / "d", ["- 2 T2 annotations; t2 is 0."], files=files)) == []


@pytest.mark.parametrize("body, expected", [
    (["Three modes:", "", "- `a`", "- `b`", "- `c`"], []),
    (["Four modes:", "", "- `a`", "- `b`", "- `c`"], [("list count", "SKILL.md", 8)]),
    (["4 flags:", "", "| Flag | Use |", "|---|---|", "| `-a` | a |", "| `-b` | b |", "| `-c` | c |"],
     [("list count", "SKILL.md", 8)]),
    (["3 flags:", "", "| Flag | Use |", "|---|---|", "| `-a` | a |", "| `-b` | b |", "| `-c` | c |"], []),
    (["- Exits with code 2:", "", "- `a`", "- `b`"], []),
    (["Two outputs: `json` and `text`."], []),
    (["Three outputs: `json`, `text`."], [("list count", "SKILL.md", 8)]),
    (["Three outputs, such as `json` and `text`."], []),
    (["Three outputs: e.g. `json`, `text`."], []),
    (["```text", "Four modes:", "", "- `a`", "```"], []),
])
def test_list_count_rule(tmp_path, body, expected):
    assert _rules(_package(tmp_path, body)) == expected


def test_description_counts_are_not_checked(tmp_path):
    """Dropped for precision: a body count of the same noun often counts a subset."""
    body = ["The 2 commands that print JSON are listed below."]
    assert _rules(_package(tmp_path, body, description="Covers 3 commands.")) == []
    assert "description count" not in _prose(_package(tmp_path / "b", body))["checked"]


def test_corrected_count_rule(tmp_path):
    files = {"references/settings.md": ["# Settings", "", "| `include_patterns` | 60 globs, `**/*.py` first |", "",
                                        "- **Default `include_patterns`:** 58 globs, not 60."]}
    found = _prose(_package(tmp_path, ["See references/settings.md."], files=files))["findings"]
    assert [(f["rule"], f["file"], f["line"]) for f in found] == [
        ("corrected count", "references/settings.md", 3)]
    assert "58 globs, not 60" in found[0]["reason"] and "references/settings.md:5" in found[0]["reason"]


@pytest.mark.parametrize("lines", [
    # another subject: the two lines share no code span
    ["- `head` returns 1 row, not 2.", "- `list` returns 2 rows per page."],
    # a correction with no code span cannot say what it is about
    ["- **Default:** 58 globs, not 60.", "| `include_patterns` | 60 globs |"],
])
def test_corrected_count_needs_a_shared_subject(tmp_path, lines):
    assert _rules(_package(tmp_path, lines)) == []


GAP_LEDGER = SCRIPT.parent / "gap-ledger.py"


def test_prose_findings_are_advisory_and_never_reach_the_gap_ledger(tmp_path):
    """The --skill-dir object is advice: its findings carry no severity or title,
    the coverage-check path (--inputs, from the same package's metadata.json)
    reports nothing for the prose, and the gap ledger refuses the advisory
    object outright, so no prose finding can become a gap."""
    root = _package(tmp_path, ["- 82 exports: 79 T1 and 2 T1-low."])
    result = _prose(root)
    assert result["advisory"] is True and result["shape"] == "self-disagreement"
    assert set(result["checked"]) == set(cmc.PROSE_RULES)
    assert [f["rule"] for f in result["findings"]] == ["tier count"]
    for finding in result["findings"]:
        assert set(finding) == {"shape", "rule", "file", "line", "reason", "excerpt"}
    inputs = tmp_path / "coverage-inputs.json"
    meta = json.loads((root / "metadata.json").read_text(encoding="utf-8"))
    inputs.write_text(json.dumps({"skillType": "single", "scopeType": None,
                                  "clusterA": {"exports_public_api": meta["stats"]["exports_public_api"]},
                                  "clusterB": {"exports_documented": meta["stats"]["exports_documented"]},
                                  "confidenceDistribution": meta["confidence_distribution"]}), encoding="utf-8")
    coverage = subprocess.run([sys.executable, str(SCRIPT), "--inputs", str(inputs)], capture_output=True, text=True)
    assert coverage.returncode == 0 and json.loads(coverage.stdout)["findings"] == []
    advisory = tmp_path / "advisory.json"
    advisory.write_text(json.dumps(result), encoding="utf-8")
    ledger = tmp_path / "test-findings.json"
    refused = subprocess.run([sys.executable, str(GAP_LEDGER), "append", "--ledger", str(ledger), "--stage",
                              "coverage-check", "--from", "metadata-coherence", "--input", str(advisory)],
                             capture_output=True, text=True)
    assert refused.returncode != 0 and "has no title" in (refused.stdout + refused.stderr)
    assert not ledger.exists() or json.loads(ledger.read_text(encoding="utf-8")).get("records", []) == []


def test_load_package_bounds(tmp_path, monkeypatch):
    root = _package(tmp_path, ["x"], files={"references/big.md": ["y" * 300], ".git/x.md": ["z"]})
    (root / "link.md").symlink_to(root / "SKILL.md")
    monkeypatch.setattr(cmc, "MAX_FILE_BYTES", 200)
    package = cmc.load_package(root)
    assert "references/big.md" in package.skipped
    assert set(package.files) == {"SKILL.md"}
    with pytest.raises(ValueError):
        cmc.load_package(tmp_path / "absent")


def test_a_bad_metadata_file_still_runs_the_text_rules(tmp_path):
    root = _package(tmp_path, ["Four modes:", "", "- `a`", "- `b`"], metadata={})
    (root / "metadata.json").write_text("{not json", encoding="utf-8")
    result = _prose(root)
    assert "tier count" not in result["checked"]
    assert [f["rule"] for f in result["findings"]] == ["list count"]


def test_cli_skill_dir(tmp_path):
    root = _package(tmp_path, ["- 82 exports: 79 T1 and 2 T1-low."])
    proc = subprocess.run([sys.executable, str(SCRIPT), "--skill-dir", str(root)],
                          capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout)
    assert out["advisory"] is True and [f["rule"] for f in out["findings"]] == ["tier count"]
    proc = subprocess.run([sys.executable, str(SCRIPT), "--skill-dir", str(tmp_path / "absent")],
                          capture_output=True, text=True)
    assert proc.returncode == 2
    proc = subprocess.run([sys.executable, str(SCRIPT), "--skill-dir", str(root), "--inputs", "x"],
                          capture_output=True, text=True)
    assert proc.returncode == 2  # --skill-dir is its own mode


# --- round 1: narrower rules, negative fixtures, bounded run time -------------

# Lines from SKF's own skills that read a number as a count (each gave a false
# finding): the number follows "step".
SKF_STEP_LINES = [
    ("references/headless-args.md",
     ["From `normalized`, before step 2 runs:", "",
      "- **Version:** a `target_version` sets `version` too.", "- **Doc URLs:** check every entry.",
      "- **Name collision:** warn and proceed.", "- **Description:** compose 1-3 sentences."]),
    ("references/report.md",
     ["Open with \"**Rename summary**\", then show, each from what step 2 recorded:", "",
      *[f"- item {i}" for i in range(10)]]),
    ("references/merge-write.md",
     ["**Write the merged files in place** (gap-driven mode only; every other mode wrote them in step 4 above):",
      "", "1. **The rescopes' brief amendments**: write them all in one call.", "",
      "   ```bash", "   uv run helper amend", "", "   ```", "",
      "   Write each payload value as a JSON string.",
      "2. **Stage and verify SKILL.md in the run folder.**"]),
]


@pytest.mark.parametrize("rel, lines", SKF_STEP_LINES, ids=[rel for rel, _ in SKF_STEP_LINES])
def test_a_step_number_is_no_count(tmp_path, rel, lines):
    assert _rules(_package(tmp_path, ["See the references."], metadata={}, files={rel: lines})) == []


@pytest.mark.parametrize("lead", ["Requires Node 18 or later:", "On HTTP 429 responses:", "Listen on port 8080 here:",
                                  "As section 4 says:", "Since version 2 releases:", "See rule 7 below:"])
def test_a_number_after_a_version_or_protocol_word_is_no_count(tmp_path, lead):
    assert _rules(_package(tmp_path, [lead, "", "- `a`", "- `b`"], metadata={})) == []


@pytest.mark.parametrize("body, expected", [
    # a loose list: blank lines between its items
    (["The tool has 3 modes:", "", "- `a`", "", "- `b`", "", "- `c`"], []),
    (["The tool has 4 modes:", "", "- `a`", "", "- `b`", "", "- `c`"], [("list count", "SKILL.md", 8)]),
    # an item with an indented fence and a continuation paragraph
    (["Three steps:", "", "1. First.", "", "   ```bash", "   run", "", "   ```", "", "   More on it.", "2. Second.",
      "3. Third."], []),
    # a nested list is not counted with the top-level items
    (["Two groups:", "", "- `a`", "  - `a1`", "  - `a2`", "- `b`"], []),
    # a paragraph after a blank line ends the list
    (["Two outputs:", "", "- `json`", "- `text`", "", "More prose.", "", "- `extra`"], []),
    # another marker starts another list
    (["Two outputs:", "", "- `json`", "- `text`", "* `extra`"], []),
])
def test_list_after_reads_loose_lists(tmp_path, body, expected):
    assert _rules(_package(tmp_path, body, metadata={})) == expected


@pytest.mark.parametrize("line", [
    "- **API:** 40 exports, all T1; 7 functions are async and 3 entries are deprecated.",
    "- Confidence: all T1-low items were read from source.",
])
def test_subset_counts_on_a_tier_line_are_not_checked(tmp_path, line):
    meta = {"name": "pkg", "confidence_distribution": {"t1": 40, "t1_low": 0, "t2": 0, "t3": 0},
            "stats": {"exports_documented": 40}}
    assert _rules(_package(tmp_path, [line], meta)) == []


def test_a_huge_number_is_no_count_and_raises_nothing(tmp_path):
    huge = "9" * 5000
    root = _package(tmp_path, [f"- {huge} exports: {huge} T1.", f"{huge} modes:", "", "- `a`", "- `b`",
                               f"- `x` returns {huge} rows, not {huge}1."])
    (root / "metadata.json").write_text('{"name": "pkg", "version": "' + huge + '", "n": ' + huge + "}",
                                        encoding="utf-8")
    result = _prose(root)
    assert result["findings"] == []
    assert "tier count" not in result["checked"]


def test_symlinked_or_oversized_skill_md_is_a_one_line_refusal(tmp_path):
    real = _package(tmp_path / "real", ["x"])
    linked = tmp_path / "linked"
    linked.mkdir()
    (linked / "SKILL.md").symlink_to(real / "SKILL.md")
    big = _package(tmp_path / "big", ["y" * 100])
    with pytest.raises(ValueError, match="symlink"):
        cmc.load_package(linked)
    proc = subprocess.run([sys.executable, str(SCRIPT), "--skill-dir", str(linked)], capture_output=True, text=True)
    assert proc.returncode == 2 and "symlink" in json.loads(proc.stdout)["error"]
    assert "Traceback" not in proc.stderr
    original = cmc.MAX_FILE_BYTES
    try:
        cmc.MAX_FILE_BYTES = 50
        with pytest.raises(ValueError, match="over"):
            cmc.load_package(big)
    finally:
        cmc.MAX_FILE_BYTES = original


def test_a_failing_rule_is_reported_in_one_line(tmp_path, monkeypatch):
    root = _package(tmp_path, ["x"])

    def boom(package):
        raise KeyError("SKILL.md")

    monkeypatch.setattr(cmc, "_list_count_findings", boom)
    assert cmc.main(["--skill-dir", str(root)]) == 1


def test_a_long_line_is_left_out_and_named(tmp_path, monkeypatch):
    monkeypatch.setattr(cmc, "MAX_LINE_CHARS", 100)
    root = _package(tmp_path, ["Four modes:", "", "- `a`", "- `b`"], files={"references/x.md": ["z" * 200]})
    result = _prose(root)
    assert result["skipped"] == ["references/x.md (1 line(s) over 100 characters)"]
    assert [f["rule"] for f in result["findings"]] == ["list count"]


@pytest.mark.parametrize("line", [
    lambda k: "## Notes" + " " * (3_750 * k) + "x",
    lambda k: "- 1" + " " * (3_750 * k) + "x:",
    lambda k: "1 " * (1_875 * k) + ":",
    lambda k: "1 " * (1_875 * k) + ",:",
    lambda k: "1 T1 " * (750 * k),
    lambda k: "`a` 2 b: " * (375 * k),
    lambda k: "- 3 globs, not 4 " * (188 * k),
], ids=["spaces-in-a-heading", "spaces-in-an-item", "numbers", "numbers-and-a-comma", "tier-counts", "code-and-counts", "corrections"])
def test_no_rule_backtracks_on_a_long_line(tmp_path, cpu_growth, line):
    short, long = (_package(tmp_path / str(k), [line(k), line(k)]) for k in (1, 8))
    assert cpu_growth(_prose, short, long) < 24


def test_many_corrections_stay_fast(tmp_path, cpu_growth):
    """Past MAX_CORRECTIONS (200) no further correction is compared with every count, at 250 lines nor at 2,000."""
    def package(count):
        lines = [f"- `cmd{i}` returns 1 row, not 2." for i in range(count)]
        lines += [f"- `cmd{i}` returns 2 rows." for i in range(count)]
        return _package(tmp_path / str(count), lines)

    results = []
    assert cpu_growth(lambda root: results.append(_prose(root)), package(250), package(2000)) < 24
    assert {len(result["findings"]) for result in results} == {cmc.MAX_CORRECTIONS}


def test_a_tier_count_after_its_tier_in_parentheses(tmp_path):
    """oh-my-skills oms-cognee 1.6.14 kept 1.6.2's tier line after its metadata was recounted."""
    meta = {"name": "pkg", "confidence_distribution": {"t1": 78, "t1_low": 32, "t2": 0, "t3": 0},
            "stats": {"exports_documented": 110}}
    line = "- **Confidence:** T1 (36 entries) where a recipe extracted it; T1-low (50) where it was read by eye."
    found = _prose(_package(tmp_path, [line], meta))["findings"]
    assert [(f["rule"], f["line"]) for f in found] == [("tier count", 8), ("tier count", 8)]
    assert [f["reason"] for f in found] == [
        "says T1 (36 entries), but metadata.json confidence_distribution.t1 is 78",
        "says T1-low (50), but metadata.json confidence_distribution.t1_low is 32",
    ]
    meta["confidence_distribution"] = {"t1": 36, "t1_low": 50, "t2": 0, "t3": 0}
    assert _rules(_package(tmp_path / "agrees", [line], meta)) == []


@pytest.mark.parametrize("line", [
    "- T2 (3 annotations) come from the changelog.",
    "- T1 (36 of 50) were read from source.",
    "- T1 (100%) of the API.",
    "- T1 (36 entries, 2 deprecated).",
    "- T1(36)T2 is not a tier line.",
])
def test_a_parenthesized_tier_count_holds_only_a_count(tmp_path, line):
    meta = {"name": "pkg", "confidence_distribution": {"t1": 78, "t1_low": 32, "t2": 0, "t3": 0},
            "stats": {"exports_documented": 110}}
    assert _rules(_package(tmp_path, [line], meta)) == []


@pytest.mark.parametrize("sep", [  # what str.splitlines() also ends a line at, and no editor does
    "\x0b", "\x0c", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029"], ids=ascii)
def test_a_rare_separator_moves_no_finding_and_opens_no_fence(tmp_path, sep):
    lines = [f"a{sep}``` opens a block", "- 82 exports, all T1 (ast-grep)."]
    assert _rules(_package(tmp_path, lines)) == [("tier count", "SKILL.md", 9)]
