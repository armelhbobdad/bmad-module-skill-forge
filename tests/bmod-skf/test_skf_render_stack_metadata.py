#!/usr/bin/env python3
"""Tests for skills/bmod-skf/scripts/skf-render-stack-metadata.py.

The helper create-stack-skill runs for a stack's labels, tiers, metadata.json
and provenance map (parallel-extract section 3a, detect-integrations
section 3, generate-output sections 6 and 7):
  - `relabel` runs skf-render-metadata-stats.py's label check on the export
    records and sets each mislabeled field to the value the check expects
    (an unknown method to source_reading, a known one to its canonical
    spelling, an ast-grep record with no kind to ast_bridge, a missing
    signature_source to its method's label) until the check passes, so a
    second run changes nothing; it rewrites the file only when a label
    changed, prints each relabeled export and the label counts, exits 1
    when a violation no rule fixes is left, and exits 2 with nothing
    written when the stats helper is not beside it or the records are
    malformed; with --imports and --source-root, a record of an ast-grep
    match that cites a file importing its own library becomes
    source_reading / T1-low, unless the cited line defines the export in a
    package of the project or in an installed copy of the library, a file
    the library's own RECORD lists, and a check that cannot run is left out
    and named in `importer_check`
  - `provenance` writes the map in the bundle's mode, its entries from the
    records and its integrations from the extraction bundle's pairs (a, b,
    type and tier renamed to the schema's fields, and the detection_method
    the mode's table gives the pair's qualifier, whatever detection_method
    the pair still holds; a missing qualifier, an unknown one or one of the
    other mode exits 2), in the schema's place,
    atomically, and writes nothing on a bad input, a bad bundle or a target
    it cannot create; in code mode each pair's co-import files come from the
    pair-intersect result (--pairs), matched on the two libraries in either
    order, and a pair it lacks is refused; in compose mode each entry takes
    its constituent's tier from the bundle (an entry of no constituent is
    refused), the co-import files are [] and the constituents come from the
    bundle's entries and step 4's inventory, each hash copied and each
    skill_path relative to the project root; a flag of the other mode, or a
    missing one, is refused
  - `library-tiers` makes a code-mode library T1 only when it has export
    records and an ast-grep rule matched every one, T1-low otherwise (a
    library with no record included), in the order --libraries gives; a
    record naming a library --libraries does not list exits 2, and --bundle
    gives what --libraries with the bundle's libraries gives
  - combine_pair_tier gives a pair the weaker of its two tiers, the same
    rule in code mode and compose mode, for the six cases of the old compose
    matrix and every pair with a T3 member
  - dominant_tier picks the largest bin, a tie going to the weaker tier,
    T1-low with no positive bin; a copy of skf-enumerate-stack-skills.py's
  - `metadata` counts each library once, so confidence_distribution sums to
    library_count, and takes the lowest source_authority (internal lowest, a
    library that records none counting as community); its library_order
    ranks by distinct partners, then file_count (code mode) or tier
    (compose mode), then name, and its hubs are the libraries of 3 partners
    or more in that order, each with its partners by name; with --skf-root
    it adds skf_version, the installed SKF's version, as
    skf-render-quick-metadata.py reads it (SKF's record in the project's
    agent skills folders first, then the home folder's, else "unknown"), and
    exits 2 when that helper is not beside it
  - `pair-tiers` and `metadata` read a file or stdin, stdin as UTF-8 even
    where the console's code page is cp1252; a malformed input exits 2 with
    one line on stderr and no JSON; with --bundle (a file, never stdin) they
    read the extraction bundle and print what --input prints for the same
    data, a code-mode pair-tiers taking its pairs from --pairs, and a flag
    used with the wrong source or mode exits 2
  - `references` prints the Library Reference Index rows in library_order,
    the first five export names then `+N more`, a `|` escaped, and with
    --out writes each library file (every record in records order, a
    Migration & Deprecation section only for a library with a temporal
    item) and each pair file (the pair helper's count, matched in either
    order; in compose mode the evidence, reference and VS lines and the
    label's suffixes), with a marker line per part the step writes; the
    files have the template's headings and header labels and, filled in,
    pass the validator's structure pass, a scoped name included; a mode
    mismatch, a record of no library, a compose call with --records or
    --pairs, a code --out without --pairs, a name that escapes --out and
    two files on one path exit 2 with nothing written, and a failed write
    removes what the call wrote
  - `evidence-report` lists every section, bins the map as
    skf-render-metadata-stats.py --shape stack does, reads the sink by the
    emitter's rules (none for no file, an unreadable line named), writes
    "not computed" with the reason when the stats helper is missing or the
    map cannot be read, counts the temporal items without listing them,
    and exits 2 with nothing written on a bad input or a target it cannot
    write
  - `snippet` writes the template's snippet lines (lines 1 and 2 as the
    bundled template fills them), the libraries by file_count (compose
    mode: exports) then name, the pairs by co-import file count then bundle
    order, `none` with no pair and no gotchas line for a blank text; while
    the snippet is above --budget it applies the four trim stages in order,
    each cut list ending `...+N more`, lists only the stages that shortened
    it, never trims the IMPORTANT line and reports over_budget; a version
    is written on one line; its tokens
    are skf-count-tokens.py's count; a code call without --pairs, a compose
    call with it, a budget that is not a positive whole number, a blank or
    spaced name or version, a pair --pairs lacks, an unreadable gotchas
    file and a target it cannot write exit 2 with nothing written

test-skf-stack-step-rules.py runs the calls the step files make.
"""

from __future__ import annotations

import ast
import functools
import importlib.util
import itertools
import json
import ntpath
import os
import posixpath
import re
import string
import subprocess
import sys
import time
import types
from pathlib import Path, PurePosixPath, PureWindowsPath
from urllib.parse import quote

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "skills" / "bmod-skf" / "scripts"
SCRIPT = SCRIPTS / "skf-render-stack-metadata.py"
ENUMERATE = SCRIPTS / "skf-enumerate-stack-skills.py"
STATS = SCRIPTS / "skf-render-metadata-stats.py"
EMITTER = SCRIPTS / "skf-emit-result-envelope.py"


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


mod = _load(SCRIPT, "skf_render_stack_metadata")
enumerate_mod = _load(ENUMERATE, "skf_enumerate_stack_skills_for_stack_metadata")
stats_mod = _load(STATS, "skf_render_metadata_stats_for_stack_metadata")

MODES = ("code", "compose")

# The six cases of the compose matrix the one rule replaced, and the tier each
# gives: the weaker of the two. A T2 member lowers the pair like any other.
SIX_CASES = [
    ("T1", "T1", "T1"),
    ("T1", "T1-low", "T1-low"),
    ("T1-low", "T1-low", "T1-low"),
    ("T1", "T2", "T2"),
    ("T1-low", "T2", "T2"),
    ("T2", "T2", "T2"),
]


def run(*args: str, stdin: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args], input=stdin, capture_output=True, text=True,
    )


def stack(libraries, integrations=(), mode="compose") -> dict:
    return {
        "mode": mode,
        "libraries": [
            dict({"name": name, "confidence": tier}, **({"source_authority": auth} if auth else {}))
            for name, tier, auth in libraries
        ],
        "integrations": [{"a": a, "b": b} for a, b in integrations],
    }


# --------------------------------------------------------------------------
# library_tier and library-tiers
# --------------------------------------------------------------------------


def records(*pairs) -> dict:
    """An export records file: one {source_library, extraction_method} record per pair."""
    return {"entries": [{"export_name": f"e{i}", "source_library": library, "extraction_method": method}
                        for i, (library, method) in enumerate(pairs)]}


@pytest.mark.parametrize("methods, tier", [
    (["ast_bridge"], "T1"),
    (["ast_bridge", "ast_bridge"], "T1"),
    (["ast_bridge", "source_reading"], "T1-low"),
    (["source_reading"], "T1-low"),
    ([], "T1-low"),
    (["ast-grep"], "T1-low"),
], ids=["one-ast", "all-ast", "one-read-by-eye", "all-read-by-eye", "no-record", "create-skill-method"])
def test_a_library_is_t1_only_when_ast_grep_matched_every_export(methods, tier):
    assert mod.library_tier(methods) == tier


def test_library_tiers_follow_the_libraries_given():
    out = mod.library_tiers(records(("libb", "source_reading"), ("liba", "ast_bridge"), ("libb", "ast_bridge")),
                            ["liba", "libb", "libc"])
    assert out == [
        {"name": "liba", "tier": "T1", "export_count": 1, "ast_bridge_count": 1},
        {"name": "libb", "tier": "T1-low", "export_count": 2, "ast_bridge_count": 1},
        {"name": "libc", "tier": "T1-low", "export_count": 0, "ast_bridge_count": 0},
    ]


def test_a_method_compares_case_insensitively():
    out = mod.library_tiers(records(("liba", " AST_Bridge "), ("liba", None)), ["liba"])
    assert out[0]["tier"] == "T1-low" and out[0]["ast_bridge_count"] == 1  # a record with no method is no match
    assert mod.library_tiers(records(("liba", "AST_BRIDGE")), ["liba"])[0]["tier"] == "T1"


@pytest.mark.parametrize("data, names, needle", [
    ([], ["liba"], "`entries` array"),
    ({"entries": {}}, ["liba"], "`entries` array"),
    ({"entries": ["liba"]}, ["liba"], "entries[0] must be an object"),
    (records(("libz", "ast_bridge")), ["liba"], "entries[0].source_library 'libz' is not one of --libraries"),
    ({"entries": [{"extraction_method": "ast_bridge"}]}, ["liba"], "entries[0].source_library None"),
], ids=["not-an-object", "entries-not-a-list", "record-not-an-object", "unknown-library", "no-library"])
def test_a_malformed_records_file_is_refused(data, names, needle):
    with pytest.raises(ValueError) as caught:
        mod.library_tiers(data, names)
    assert needle in str(caught.value)


@pytest.mark.parametrize("value, needle", [
    ("", "at least one library"),
    (" , ", "at least one library"),
    ("liba,libb,liba", "listed twice"),
], ids=["empty", "only-commas", "duplicate"])
def test_a_malformed_library_list_is_refused(value, needle):
    with pytest.raises(ValueError) as caught:
        mod.parse_library_names(value)
    assert needle in str(caught.value)


def test_library_names_are_split_on_commas_and_trimmed():
    assert mod.parse_library_names(" react, react-dom ,@scope/pkg ") == ["react", "react-dom", "@scope/pkg"]


def test_library_tiers_reads_a_file(tmp_path):
    path = tmp_path / "export-records.json"
    path.write_bytes(json.dumps(records(("café", "ast_bridge")), ensure_ascii=False).encode("utf-8"))
    result = run("library-tiers", "--records", str(path), "--libraries", "café,zod")
    assert result.returncode == 0, result.stderr
    assert [(e["name"], e["tier"]) for e in json.loads(result.stdout)["libraries"]] == [("café", "T1"), ("zod", "T1-low")]
    assert result.stdout.isascii(), "non-ASCII names are escaped for a Windows console"


def test_library_tiers_reads_the_libraries_of_a_bundle(tmp_path):
    names = ["liba", "it's a `$HOME`", "a,b"]
    rows, bundle = tmp_path / "export-records.json", tmp_path / "extraction-bundle.json"
    rows.write_text(json.dumps(records(("liba", "ast_bridge"), (names[1], "source_reading"))), encoding="utf-8")

    def tiers(*option):
        result = run("library-tiers", "--records", str(rows), *option)
        return result.returncode, result.stdout, result.stderr

    def write(libraries):
        bundle.write_text(json.dumps({"per_library_extractions": libraries}), encoding="utf-8")

    write([{"library": name, "confidence": None} for name in names[:2]])
    given = tiers("--bundle", str(bundle))
    assert given == tiers("--libraries", ",".join(names[:2])) and given[0] == 0, given
    write([{"library": name} for name in names])
    assert [row["name"] for row in json.loads(tiers("--bundle", str(bundle))[1])["libraries"]] == names
    for libraries, needle in (([], "non-empty `per_library_extractions`"), (None, "non-empty `per_library_extractions`"),
                              ([{"library": "liba"}, {}], "per_library_extractions[1].library"),
                              ([{"library": "  "}], "per_library_extractions[0].library must be a non-empty string"),
                              ([{"library": "liba"}] * 2, "is listed twice"),
                              ([{"library": "liba"}], "is not one of the bundle's libraries")):
        write(libraries)
        code, out, err = tiers("--bundle", str(bundle))
        assert (code, out) == (2, "") and needle in err, (libraries, err)


def test_library_tiers_reads_stdin():
    result = run("library-tiers", "--records", "-", "--libraries", "liba",
                 stdin=json.dumps(records(("liba", "source_reading"))))
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {
        "libraries": [{"name": "liba", "tier": "T1-low", "export_count": 1, "ast_bridge_count": 0}]}


# --------------------------------------------------------------------------
# relabel
# --------------------------------------------------------------------------


def record(name, method, confidence=None, signature=None, library="liba", **extra) -> dict:
    """One export record as parallel-extract section 3a writes it; None leaves a label out."""
    out = {"export_name": name, "source_library": library, "extraction_method": method, "params": []}
    if confidence is not None:
        out["confidence"] = confidence
    if signature is not None:
        out["signature_source"] = signature
    out.update(extra)
    return out


# One record per rule: the label each one ends with.
RELABEL_CASES = [
    (record("Client", "source_reading", "T1", "T1"),
     {"extraction_method": "source_reading", "confidence": "T1-low", "signature_source": "T1-low"}),
    (record("magic", "regex", "T1", "T1"),
     {"extraction_method": "source_reading", "confidence": "T1-low", "signature_source": "T1-low"}),
    (record("nomethod", None, "T1", "T1"),
     {"extraction_method": "source_reading", "confidence": "T1-low", "signature_source": "T1-low"}),
    (record("spelled", " AST_Bridge ", "T1", "T1"),
     {"extraction_method": "ast_bridge", "confidence": "T1", "signature_source": "T1"}),
    (record("nokind", "ast-grep", "T1", "T1"),
     {"extraction_method": "ast_bridge", "confidence": "T1", "signature_source": "T1"}),
    (record("kind", "source-read", "T1-low", "T1-low", ast_node_type="function_definition"),
     {"extraction_method": "source-read", "confidence": "T1-low", "signature_source": "T1-low"}),
    (record("unsigned", "ast_bridge", "T1"),
     {"extraction_method": "ast_bridge", "confidence": "T1", "signature_source": "T1"}),
    (record("unsigned-eye", "source_reading", "T1-low", "Deep"),
     {"extraction_method": "source_reading", "confidence": "T1-low", "signature_source": "T1-low"}),
    (record("matched-low", "ast_bridge", "T1-low", "T1-low"),
     {"extraction_method": "ast_bridge", "confidence": "T1", "signature_source": "T1-low"}),
]


@pytest.mark.parametrize("before, after", RELABEL_CASES, ids=[case[0]["export_name"] for case in RELABEL_CASES])
def test_relabel_sets_the_label_the_method_implies(before, after):
    entries = [dict(before)]
    relabeled, _distribution, coherence = mod.relabel(stats_mod, entries)
    assert coherence == {"ok": True, "violations": []}
    assert {key: entries[0].get(key) for key in after} == after
    assert "ast_node_type" not in entries[0] or before["extraction_method"] == "ast-grep"
    assert relabeled and relabeled[0]["entry_index"] == 0 and relabeled[0]["export_name"] == before["export_name"]
    # The labels it set pass the check it ran: a second run changes nothing.
    assert mod.relabel(stats_mod, entries)[0] == []


def test_relabel_keeps_a_record_the_check_passes():
    entries = [record("connect", "ast_bridge", "T1", "T1"), record("Client", "source_reading", "T1-low", "T1-low")]
    before = json.loads(json.dumps(entries))
    relabeled, distribution, coherence = mod.relabel(stats_mod, entries)
    assert (relabeled, entries, coherence["ok"]) == ([], before, True)
    assert distribution == {"t1": 1, "t1_low": 1, "t2": 0, "t3": 0}


def test_relabel_lists_each_export_once_with_its_changes():
    entries = [record("connect", "ast_bridge", "T1", "T1"), record("magic", "regex", "T1", "T1", library="libb")]
    relabeled, distribution, _coherence = mod.relabel(stats_mod, entries)
    assert relabeled == [{
        "entry_index": 1, "export_name": "magic", "source_library": "libb",
        "changes": [{"field": "extraction_method", "from": "regex", "to": "source_reading"},
                    {"field": "confidence", "from": "T1", "to": "T1-low"},
                    {"field": "signature_source", "from": "T1", "to": "T1-low"}],
    }]
    # The label counts bin every record once, by its signature_source.
    assert distribution == {"t1": 1, "t1_low": 1, "t2": 0, "t3": 0}
    assert sum(distribution.values()) == len(entries)


def test_the_relabeled_records_pass_the_stats_helper():
    """The check relabel runs is the stats helper's own, so its CLI agrees."""
    entries = [dict(before) for before, _ in RELABEL_CASES]
    mod.relabel(stats_mod, entries)
    assert stats_mod.check_label_agreement({"entries": entries}) == []
    derived = stats_mod.derive_stats({"entries": entries}, {}, "stack")
    assert stats_mod.coherence_compute(derived, {"entries": entries})["ok"] is True


class _StubStats:
    """A label check that reports a violation no relabel rule fixes."""

    _SIG_MAP = stats_mod._SIG_MAP
    _KNOWN_METHODS = stats_mod._KNOWN_METHODS

    @staticmethod
    def derive_stats(prov, judgment, shape):
        return {"confidence_distribution": {"t1": 0, "t1_low": 0, "t2": 0, "t3": 0}}

    @staticmethod
    def coherence_compute(derived, prov):
        return {"ok": False, "violations": [{"field": "stats.scripts_count", "expected": 1, "actual": 0}]}


def test_a_violation_no_rule_fixes_is_left_and_exits_1(tmp_path, monkeypatch, capsys):
    relabeled, _distribution, coherence = mod.relabel(_StubStats, [record("connect", "ast_bridge", "T1", "T1")])
    assert relabeled == [] and coherence["ok"] is False
    path = tmp_path / "export-records.json"
    path.write_bytes(json.dumps({"entries": [record("connect", "ast_bridge", "T1", "T1")]}).encode("utf-8"))
    monkeypatch.setattr(mod, "_load_stats_rules", lambda: _StubStats)
    assert mod.main(["relabel", "--records", str(path)]) == 1
    out = json.loads(capsys.readouterr().out)
    assert out["coherence"]["violations"] == [{"field": "stats.scripts_count", "expected": 1, "actual": 0}]


def test_relabel_rewrites_the_file_only_when_a_label_changed(tmp_path):
    path = tmp_path / "run" / "export-records.json"
    path.parent.mkdir()
    clean = json.dumps({"entries": [record("café", "ast_bridge", "T1", "T1")]}, ensure_ascii=False)
    path.write_bytes(clean.encode("utf-8"))
    result = run("relabel", "--records", str(path))
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["relabeled"] == []
    assert path.read_bytes() == clean.encode("utf-8"), "a file with nothing to relabel was rewritten"
    path.write_bytes(json.dumps({"entries": [record("café", "source_reading", "T1", "T1")]},
                                ensure_ascii=False).encode("utf-8"))
    result = run("relabel", "--records", str(path))
    assert result.returncode == 0, result.stderr
    assert result.stdout.isascii(), "non-ASCII names are escaped for a Windows console"
    out = json.loads(result.stdout)
    assert [r["export_name"] for r in out["relabeled"]] == ["café"]
    stored = json.loads(path.read_bytes().decode("utf-8"))["entries"][0]
    assert (stored["export_name"], stored["confidence"], stored["signature_source"]) == ("café", "T1-low", "T1-low")
    assert stored["params"] == [], "a field the check does not read is kept"
    assert sorted(p.name for p in path.parent.iterdir()) == ["export-records.json"], "a temp file was left"


def test_relabel_needs_the_stats_helper_beside_it(tmp_path):
    """Installed without skf-render-metadata-stats.py, relabel runs no check and writes nothing."""
    alone = tmp_path / "scripts" / SCRIPT.name
    alone.parent.mkdir()
    alone.write_bytes(SCRIPT.read_bytes())
    path = tmp_path / "export-records.json"
    data = json.dumps({"entries": [record("Client", "source_reading", "T1", "T1")]}).encode("utf-8")
    path.write_bytes(data)
    result = subprocess.run([sys.executable, str(alone), "relabel", "--records", str(path)],
                            capture_output=True, text=True)
    assert (result.returncode, result.stdout) == (2, "")
    assert "skf-render-metadata-stats.py not found" in result.stderr
    assert path.read_bytes() == data


# --------------------------------------------------------------------------
# relabel --imports: a match on a project's import or call is no definition
# --------------------------------------------------------------------------

COUNT_IMPORTS = SCRIPTS / "skf-count-imports.py"
DEFINITION_LINES = SCRIPTS / "skf-verify-provenance-completeness.py"
LOW = ("source_reading", "T1-low", "T1-low")
AST = ("ast_bridge", "T1", "T1")

# The project of the run that showed the fault: three dependencies, none of them installed, and the
# ten records step 4 wrote for them, each an ast-grep match on an import or a call.
APP = {
    "package.json": '{"name": "skf-accept-app", "type": "module"}\n',
    "src/config.js": "import dotenv from 'dotenv';\nimport ms from 'ms';\n\ndotenv.config();\n\n"
                     "export function loadConfig() {\n  return {\n    interval: ms('5m'),\n  };\n}\n",
    "src/log.js": "import kleur from 'kleur';\nimport ms from 'ms';\n\nexport function logStart(name) {\n"
                  "  console.log(kleur.cyan(`start ${name}`));\n}\n\nexport function logDone(name, took) {\n"
                  "  console.log(kleur.green(`done ${name} in ${ms(took, { long: true })}`));\n}\n\n"
                  "export function logError(name, err) {\n  console.error(kleur.red().bold(`${name}: ${err}`));\n}\n",
    "src/retry.js": "import kleur from 'kleur';\nimport ms from 'ms';\n\n"
                    "export const warn = (wait) => console.warn(kleur.yellow(`retrying in ${ms(wait)}`));\n",
    "src/run.js": "import dotenv from 'dotenv';\nimport kleur from 'kleur';\n\n"
                  "dotenv.config({ override: true });\nconsole.log(kleur.dim('next run'));\n",
}
APP_EXPORTS = [
    ("ms", "ms", "src/config.js", 2),
    ("kleur", "kleur", "src/log.js", 1),
    ("kleur.cyan", "kleur", "src/log.js", 5),
    ("kleur.green", "kleur", "src/log.js", 9),
    ("kleur.red", "kleur", "src/log.js", 13),
    ("kleur.bold", "kleur", "src/log.js", 13),
    ("kleur.yellow", "kleur", "src/retry.js", 4),
    ("kleur.dim", "kleur", "src/run.js", 5),
    ("dotenv", "dotenv", "src/config.js", 1),
    ("dotenv.config", "dotenv", "src/config.js", 4),
]


def project(root: Path, files: dict[str, str], *deps, scope: str = "") -> Path:
    """Write `files` under `root`, count the imports of `deps` as step 3 does, and return the counts file."""
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
    counted = subprocess.run(
        [sys.executable, str(COUNT_IMPORTS), "count", str(root / scope), "--deps", "-", "--relative-to", str(root)],
        input=json.dumps(list(deps)), capture_output=True, text=True, encoding="utf-8")
    assert counted.returncode == 0, counted.stderr
    counts = root / "import-counts.json"
    counts.write_bytes(counted.stdout.encode("utf-8"))
    return counts


def matched(name, library, file, line, method="ast_bridge", **extra) -> dict:
    """A record of an ast-grep match at `file`:`line`, labeled T1."""
    return record(name, method, "T1", "T1", library=library, source_file=file, source_line=line, **extra)


def labels(entry: dict) -> tuple:
    return entry["extraction_method"], entry["confidence"], entry["signature_source"]


def relabel_with_imports(root: Path, counts: Path, entries: list[dict]) -> tuple[dict, list[dict]]:
    """(the printed JSON, the records after it) of a `relabel --imports` run that exits 0."""
    path = root / "export-records.json"
    path.write_bytes(json.dumps({"entries": entries}).encode("utf-8"))
    result = run("relabel", "--records", str(path), "--imports", str(counts), "--source-root", str(root))
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout), json.loads(path.read_bytes().decode("utf-8"))["entries"]


def test_a_match_on_the_projects_imports_and_calls_is_read_by_eye(tmp_path):
    """The run that showed the fault: ten exports of three libraries, none installed, all printed as T1."""
    counts = project(tmp_path, APP, "ms", "kleur", "dotenv")
    entries = [matched(*export) for export in APP_EXPORTS]
    entries[0] = dict(entries[0], extraction_method="ast-grep", ast_node_type="import_statement")
    assert mod.relabel(stats_mod, json.loads(json.dumps(entries)))[0] == [], "without --imports they keep T1"
    out, after = relabel_with_imports(tmp_path, counts, entries)
    low = [{"field": "extraction_method", "from": "ast_bridge", "to": "source_reading"},
           {"field": "confidence", "from": "T1", "to": "T1-low"},
           {"field": "signature_source", "from": "T1", "to": "T1-low"}]
    kind = [dict(low[0], **{"from": "ast-grep"}), *low[1:],
            {"field": "ast_node_type", "from": "import_statement", "to": None}]
    assert out["relabeled"] == [
        {"entry_index": i, "export_name": name, "source_library": library, "changes": low if i else kind}
        for i, (name, library, _file, _line) in enumerate(APP_EXPORTS)]
    assert out["confidence_distribution"] == {"t1": 0, "t1_low": 10, "t2": 0, "t3": 0}
    assert out["coherence"] == {"ok": True, "violations": []} and "importer_check" not in out
    # Only the labels moved.
    assert after == [dict(matched(*export), extraction_method=LOW[0], confidence=LOW[1], signature_source=LOW[2])
                     for export in APP_EXPORTS]
    assert relabel_with_imports(tmp_path, counts, after)[0]["relabeled"] == [], "a second run relabels nothing"
    assert [(row["tier"], row["ast_bridge_count"]) for row in
            mod.library_tiers({"entries": after}, ["ms", "kleur", "dotenv"])] == [("T1-low", 0)] * 3


# A package of the project that imports itself by name, in Python and in TypeScript, beside a consumer.
IN_PROJECT = {
    "libs/liba/pyproject.toml": '[project]\nname = "LibA"\n',
    "libs/liba/liba/__init__.py": "from liba.api import (\n    connect,\n)\nfrom liba.client import Client as Conn\n",
    "libs/liba/liba/client.py": "class Client:\n    pass\n",
    "libs/liba/liba/api.py": "from liba.client import Client\n\n\ndef connect(url: str):\n    return Client()\n"
                             "\n\nclass Api:\n    def open(self):\n        return connect('')\n\n\nconnect('warm')\n",
    "libs/liba/liba/cli.py": "import liba\n\nconnect = liba.connect\n",
    "libs/liba/tools/demo.py": "import liba\n\n\ndef connect(url: str):\n    return liba.connect(url)\n",
    "libs/lib-b/pyproject.toml": '[project]\nversion = "1"\n\n[tool.poetry]\nname = "lib-b"\n',
    "libs/lib-b/src/lib_b.py": "import lib_b\n\n\ndef parse(text: str) -> dict:\n    return {}\n",
    # A package whose import name has two parts, and another folder of the first part beside it.
    "libs/auth/pyproject.toml": '[project]\nname = "google-auth"\n',
    "libs/auth/google/auth/api.py": "import google.auth\n\n\ndef default():\n    return None\n",
    "libs/auth/google/cloud/api.py": "import google.auth\n\n\ndef default():\n    return google.auth.default()\n",
    "app/main.py": "from liba import connect\n\nconnect('x')\n",
    "app/wrap.py": "import liba\n\n\ndef connect(url: str):\n    return liba.connect(url)\n",
    "packages/ui/package.json": '\ufeff{"name": "@acme/ui"}\n',
    "packages/ui/src/button.ts": "import { cx } from '@acme/ui/cx';\n\nexport function Button() {\n  return cx();\n}\n"
                                 "export { cx };\n",
    # A line of an import list that reads like the declaration `type Size`.
    "packages/ui/src/size.ts": "import {\ntype Size,\n} from '@acme/ui/types';\n\nexport const small: Size = 1;\n",
    "web/package.json": '{"name": "web"}\n',
    "web/page.ts": "import { Button } from '@acme/ui';\n\nexport const page = Button();\n",
}


@pytest.mark.parametrize("name, library, file, line, kept", [
    ("connect", "liba", "libs/liba/liba/api.py", 4, True),
    ("connect", "liba", "libs/liba/liba/api.py", "4", True),
    ("Api.open", "liba", "libs/liba/liba/api.py", 9, True),
    ("connect", "liba", "libs/liba/liba/cli.py", 3, True),
    ("parse", "lib-b", "libs/lib-b/src/lib_b.py", 4, True),
    ("default", "google-auth", "libs/auth/google/auth/api.py", 4, True),
    ("Button", "@acme/ui", "packages/ui/src/button.ts", 3, True),
    ("Client", "liba", "libs/liba/liba/api.py", 1, False),
    ("connect", "liba", "libs/liba/liba/api.py", 13, False),
    ("connect", "liba", "libs/liba/liba/api.py", None, False),
    ("connect", "liba", "libs/liba/liba/__init__.py", 2, False),
    ("Conn", "liba", "libs/liba/liba/__init__.py", 4, False),
    ("cx", "@acme/ui", "packages/ui/src/button.ts", 6, False),
    ("Size", "@acme/ui", "packages/ui/src/size.ts", 2, False),
    ("connect", "liba", "libs/liba/tools/demo.py", 4, False),
    ("default", "google-auth", "libs/auth/google/cloud/api.py", 4, False),
    ("connect", "liba", "app/main.py", 1, False),
    ("connect", "liba", "app/wrap.py", 4, False),
    ("Button", "@acme/ui", "web/page.ts", 3, False),
], ids=["python-def", "line-as-text", "python-method", "alias-in-the-package", "import-name-of-its-own",
        "import-name-of-two-parts", "typescript-function", "python-import", "python-call", "no-line",
        "python-import-item", "python-import-renamed", "typescript-re-export", "typescript-import-item",
        "tool-beside-the-package", "same-first-part-only", "consumer-import", "consumer-wrapper", "consumer-call"])
def test_a_package_of_the_project_keeps_t1_only_at_its_definitions(tmp_path, name, library, file, line, kept):
    """A package of the project can import itself by name, so its own files are among its importers."""
    counts = project(tmp_path, IN_PROJECT, "liba", "lib-b", "@acme/ui", {"name": "google-auth", "ecosystem": "python"})
    listed = {row["name"]: [f["path"] for f in row["files"]]
              for row in json.loads(counts.read_text(encoding="utf-8"))["dependencies"]}
    assert file in listed[library], "the case does not reach the importer check"
    out, (after,) = relabel_with_imports(tmp_path, counts, [matched(name, library, file, line)])
    assert labels(after) == (AST if kept else LOW)
    assert "importer_check" not in out


@pytest.mark.parametrize("library, file, text, name, line, by_package", [
    # The lines that kept T1 under the first two rules alone, as they are. The last value: only the package
    # condition demotes the line, as a declaration of the name that is no import statement.
    ("express", "a.js", "const express = require('express');\nconst { Router } = express;\n", "Router", 2, True),
    ("react", "a.js", "import React from 'react';\nconst { useState } = React;\n", "useState", 2, True),
    ("axios", "a.js", "import axios from 'axios';\nconst get = axios.get;\n", "get", 2, True),
    ("ms", "a.js", "import ms from 'ms';\nexport { ms };\n", "ms", 2, False),
    ("requests", "a.py", "import requests\nget = requests.get\n", "get", 2, True),
    ("dotenv", "a.js", "const {\n  config,\n} = require('dotenv');\n", "config", 2, False),
    ("requests", "a.py", "from requests import (\n    get,\n)\n", "get", 2, False),
    ("requests", "a.py", "import requests\ndef get(u): return requests.get(u)\n", "get", 2, True),
    # An import on one line, which the definition-line rules pass too.
    ("ms", "a.js", "const ms = require('ms');\nms('1s');\n", "ms", 1, False),
    ("requests", "a.py", "from requests import get\nget('u')\n", "get", 1, False),
], ids=["destructured-from-require", "destructured-from-import", "alias", "re-export", "python-alias",
        "require-over-lines", "from-import-over-lines", "wrapper", "require", "from-import"])
def test_a_call_site_that_reads_as_a_definition_is_demoted(tmp_path, library, file, text, name, line, by_package):
    """Each cited line binds the export's name, so the definition-line rules pass it, and it is no definition of
    the library's. An alias, a destructuring and a wrapper declare the name too: these are why a file must be part
    of the library to keep T1. An import, a re-export and an import list are demoted in the library's files as well."""
    counts = project(tmp_path, {"package.json": '{"name": "app"}\n', "pyproject.toml": '[project]\nname = "app"\n',
                                file: text}, library)
    lines = _load(DEFINITION_LINES, "skf_definition_lines_for_stack_metadata")
    assert lines.definition_lines_report(file, name, tmp_path, line)["line_is_definition"] is True
    imports = _load(COUNT_IMPORTS, "skf_count_imports_for_stack_metadata")
    entry = matched(name, library, file, line)
    assert mod._cites_definition(entry, file, tmp_path, imports, lines, lines._SourceCache(), {}) is by_package
    out, (after,) = relabel_with_imports(tmp_path, counts, [matched(name, library, file, line)])
    assert labels(after) == LOW and len(out["relabeled"]) == 1


# The folders relabel's docstring names. ANYWHERE: no package of the project has a file under one. FIRST: only the
# first folder below a package.json counts.
ANYWHERE = ("node_modules bower_components venv site-packages dist-packages __pypackages__ vendor vendored _vendor "
            "third_party third-party thirdparty test tests __tests__ spec specs e2e fixture fixtures __fixtures__ "
            "testdata mock mocks __mocks__ stub stubs example examples demo demos sample samples").split()
FIRST = ("docs scripts migrations playground bench benchmark benchmarks testing env esm cjs umd dist build out target "
         "coverage __pycache__").split()


def test_the_docstring_gives_the_two_folder_lists_exactly():
    lines = _load(DEFINITION_LINES, "skf_definition_lines_for_stack_metadata")
    anywhere = (lines._VENDORED_SEGMENTS | lines.TEST_FOLDERS | lines.LOOKUP_WALK_FOLDERS
                | mod._COPY_AND_SAMPLE_FOLDERS)
    first = (lines.LOOKUP_SKIPPED_FOLDERS | lines.LOOKUP_TOP_FOLDERS) - anywhere
    first = {name for name in first if not name.startswith(".")}  # the rule names hidden folders as a kind
    assert (sorted(ANYWHERE), sorted(FIRST)) == (sorted(anywhere), sorted(first))
    rule = " ".join(mod.__doc__.split()).partition("no folder of the file's path, above or below that manifest,")[2]
    above, _, below = rule.partition("; - for a package.json, the first folder below it is none of ")
    groups = re.findall(r"\(([^()]*)\)", above)
    assert [len(group.split(", ")) for group in groups] == [12, 10, 11], "the copies, the tests, the samples"
    assert sorted(", ".join(groups).split(", ")) == sorted(ANYWHERE)
    named = below.partition(", and no hidden folder.")[0]
    assert sorted(named.replace(" and ", ", ").split(", ")) == sorted(FIRST)


def test_a_folder_name_counts_by_where_it_lies(tmp_path):
    """Each folder of the two lists above a package's manifest, as the first folder below it, and deeper in it."""
    button = "import { cx } from 'ui/cx';\n\nexport function Button() {\n  return cx();\n}\n"
    module = "import ui.cx\n\n\ndef button():\n    return ui.cx.cx()\n"
    folders = [*ANYWHERE, *FIRST, ".storybook", "Examples", "Docs"]
    places = {
        "above": ("{0}/pkg", "src/button.ts"), "python above": ("{0}/pkg", "ui/api.py"),
        "first": ("n{1}/pkg", "{0}/button.ts"), "deeper": ("n{1}/pkg", "src/{0}/button.ts"),
        "python deeper": ("n{1}/pkg", "src/ui/{0}/api.py"),
    }
    files, cited = {}, []
    for number, folder in enumerate(folders):
        for place, (package, file) in places.items():
            package = package.format(folder, number)
            path = f"{package}/{file.format(folder)}"
            files[f"{package}/package.json"] = '{"name": "ui"}'
            files[f"{package}/pyproject.toml"] = '[project]\nname = "ui"\n'
            files[path] = module if "python" in place else button
            cited.append((folder, place, path))
    counts = project(tmp_path, files, "ui")
    # Step 3 counts no file of a tests/ or dist/ folder, among others: list every file by hand.
    counts.write_text(json.dumps({"dependencies": [
        {"name": "ui", "import_names": ["ui"], "files": [{"path": path, "line": 1} for *_, path in cited]}]}),
        encoding="utf-8")
    _out, after = relabel_with_imports(tmp_path, counts, [
        matched(*(("button", "ui", path, 4) if "python" in place else ("Button", "ui", path, 3)))
        for _folder, place, path in cited])
    kept = {}
    for (folder, place, _path), entry in zip(cited, after, strict=True):
        if labels(entry) != LOW:
            kept.setdefault(folder, []).append(place)
    assert kept == dict.fromkeys([*FIRST, ".storybook", "Docs"], [place for place in places if place != "first"])


def test_a_python_package_can_have_the_name_of_a_listed_folder(tmp_path):
    """`bench/` beside bench's own pyproject.toml is the package, not a folder of benchmarks."""
    files = {"pyproject.toml": '[project]\nname = "bench"\n',
             "bench/api.py": "import bench.core\n\n\ndef run():\n    pass\n"}
    counts = project(tmp_path, files, "bench")
    _out, (after,) = relabel_with_imports(tmp_path, counts, [matched("run", "bench", "bench/api.py", 4)])
    assert labels(after) == AST


# Files of installed packages. A library's own module, which imports its package by name as FastAPI's applications.py
# does, and what another package of the namespace holds: a subclass, a wrapper and an alias of the library's exports.
OWN = "from {0} import util\n\n\ndef connect(url: str):\n    return util.open(url)\n\n\nconnect('')\n"
OTHERS = ("from {0} import connect as _connect\n\n\ndef connect(url: str, retries: int = 3):\n"
          "    return _connect(url)\n\n\nopen = _connect\n")
SITE = "env/lib/python3.11/site-packages"


def installed(root: Path, folder: str, dist: str, *files: str, extra: str = "") -> None:
    """Write what an installer does beside `files`: the package's dist-info folder with its RECORD."""
    info = root / folder / f"{dist}.dist-info"
    info.mkdir(parents=True)
    (info / "METADATA").write_bytes(b"Metadata-Version: 2.1\n")
    rows = [f"{file},sha256=47DEQpj8HBSa-_TImW-5JCeuQeRkm5NMpJWZG3hSuFU,12\n" for file in files]
    (info / "RECORD").write_bytes(("".join(rows) + extra + f"{dist}.dist-info/RECORD,,\n").encode("utf-8"))


@pytest.mark.parametrize("library, imported, folder, dist, own, other", [
    ("opentelemetry-api", "opentelemetry", SITE, "opentelemetry_api-1.27.0", "opentelemetry/trace/__init__.py",
     ("opentelemetry_sdk-1.27.0", "opentelemetry/sdk/trace/__init__.py")),
    ("opentelemetry-api", "opentelemetry", "lib", "opentelemetry_api-1.27.0", "opentelemetry/trace/__init__.py",
     ("opentelemetry_instrumentation_requests-0.48b0", "opentelemetry/instrumentation/requests/__init__.py")),
    ("apache-airflow", "airflow", SITE, "apache_airflow-2.10.0", "airflow/models/dag.py",
     ("apache_airflow_providers_http-4.13.0", "airflow/providers/http/hooks/http.py")),
    # An older installer keeps the dashes of the name.
    ("google-auth", "google.auth", SITE, "google-auth-2.35.0", "google/auth/default.py",
     ("google_auth_httplib2-0.2.0", "google/auth/compat.py")),
    ("lib-b", "lib_b", "myenv/Lib/site-packages", "Lib_B-1.0+cu118", "lib_b.py", ("requests_b-1.0", "requests_b.py")),
    ("liba", "liba", "__pypackages__/3.11/lib", "liba-1.2.0", "liba/api.pyi", ("libb-1.0", "libb/api.py")),
    ("liba", "liba", ".", "liba-1.2.0", "liba/api.py", ("liba_extra-1.2.0", "liba/extra.py")),
], ids=["opentelemetry-sdk", "opentelemetry-instrumentation-pip-t", "airflow-provider", "google", "windows-venv",
        "pypackages", "in-the-root"])
def test_an_installed_copy_is_what_the_librarys_own_record_lists(tmp_path, library, imported, folder, dist, own, other):
    """Step 3 skips venv/ but counts env/, a pip -t folder and __pypackages__/. The packages of a namespace share its
    folders, so only the library's RECORD tells its files from another package's."""
    other_dist, other_file = other
    paths = [os.path.normpath(f"{folder}/{file}").replace(os.sep, "/") for file in (own, other_file)]
    installed(tmp_path, folder, dist, own)
    installed(tmp_path, folder, other_dist, other_file)
    counts = project(tmp_path, {"pyproject.toml": '[project]\nname = "app"\n', paths[0]: OWN.format(imported),
                                paths[1]: OTHERS.format(imported)}, {"name": library, "ecosystem": "python"})
    (row,) = json.loads(counts.read_text(encoding="utf-8"))["dependencies"]
    assert {item["path"] for item in row["files"]} >= set(paths), "the case does not reach the importer check"
    out, after = relabel_with_imports(tmp_path, counts, [
        matched("connect", library, paths[0], 4), matched("util", library, paths[0], 1),
        matched("connect", library, paths[0], 8), matched("connect", library, paths[1], 4),
        matched("open", library, paths[1], 8)])
    # Its own definition; its import and its call; the other package's wrapper and alias.
    assert [labels(entry) for entry in after] == [AST, LOW, LOW, LOW, LOW]
    assert "importer_check" not in out


@pytest.mark.parametrize("file, dists, kept", [
    (f"{SITE}/requests/api.py", [], False),
    (f"{SITE}/requests/api.py", [("requests-2.31.0", None)], False),
    (f"{SITE}/requests/api.py", [("requests-2.31.0", ["requests/models.py"])], False),
    (f"{SITE}/requests/api.py", [("requests_oauthlib-2.0.0", ["requests/api.py"])], False),
    # An upgrade in place can leave the older version's folder: a file of either version is the library's.
    (f"{SITE}/requests/api.py", [("requests-2.30.0", ["requests/api.py"]), ("requests-2.31.0", None)], True),
    (f"{SITE}/requests/api.py", [("requests-2.30.0", ["requests/api.py"]), ("requests-2.31.0", [])], True),
    (f"{SITE}/requests/api.py", [("requests-2.30.0", []), ("requests-2.31.0", ["requests/api.py"])], True),
    (f"{SITE}/requests/api.py", [("requests-2.30.0", []), ("requests-2.31.0", ["requests/a.py"])], False),
    # A folder that only looks like an install, and a module of the project beside a dist-info folder.
    ("fixtures/env/lib/python3.11/site-packages/requests/api.py", [], False),
    ("mocks/site-packages/requests/__init__.py", [], False),
    ("src/requests/__init__.py", [("requests-2.31.0", None)], False),
    ("requests.py", [("requests-2.31.0", None)], False),
], ids=["no-dist-info", "no-record", "not-listed", "listed-by-another", "newer-version-has-no-record",
        "older-version-lists-it", "newer-version-lists-it", "no-version-lists-it", "fixture-tree", "mock-tree",
        "project-module", "project-root-module"])
def test_a_file_that_no_record_of_the_library_lists_gets_t1_low(tmp_path, file, dists, kept):
    folder = file.partition("/requests")[0] if "/" in file else "."
    for dist, listed in dists:
        installed(tmp_path, folder, dist, *(listed or []))
        if listed is None:
            (tmp_path / folder / f"{dist}.dist-info" / "RECORD").unlink()
    files = {"pyproject.toml": '[project]\nname = "app"\n', file: OWN.format("requests")}
    counts = project(tmp_path, files, "requests")
    out, (after,) = relabel_with_imports(tmp_path, counts, [matched("connect", "requests", file, 4)])
    assert labels(after) == (AST if kept else LOW)
    assert "importer_check" not in out


@pytest.mark.parametrize("data, kept", [
    # As pip writes it on Windows: CRLF, a script outside the folder, a name with a comma in quotes, and a name in an
    # old code page.
    (b'../../../bin/liba,sha256=a,1\r\nliba/caf\xe9.py,,\r\n\r\n"liba/a,b/api.py",sha256=b,2\r\n./liba/core.py,,\r\n',
     ["liba/a,b/api.py", "liba/core.py"]),
    (b"liba/../liba/core.py,,\n", ["liba/core.py"]),
    (b"liba/core.py\n", ["liba/core.py"]),
    (b"", []),
    (b"liba/core.py,,\n" + b"x" * 200_000 + b",,\n", []),
    (None, []),
], ids=["quotes-crlf-and-bytes", "dot-dot", "path-alone", "empty", "field-too-long", "record-is-a-folder"])
def test_a_record_is_read_as_installers_write_it(tmp_path, data, kept):
    files = ["liba/a,b/api.py", "liba/core.py", "liba/other.py"]
    info = tmp_path / SITE / "liba-1.2.0.dist-info"
    info.mkdir(parents=True)
    if data is None:
        (info / "RECORD").mkdir()
    else:
        (info / "RECORD").write_bytes(data)
    counts = project(tmp_path, {f"{SITE}/{file}": OWN.format("liba") for file in files}, "liba")
    out, after = relabel_with_imports(tmp_path, counts, [
        matched("connect", "liba", f"{SITE}/{file}", 4) for file in files])
    assert [file for file, entry in zip(files, after, strict=True) if labels(entry) == AST] == kept
    assert "importer_check" not in out


@pytest.mark.parametrize("both", [False, True], ids=["one-folder", "two-folders"])
def test_a_record_is_compared_in_letter_case_as_the_file_system_does(tmp_path, both):
    """A RECORD that spells the folder `Liba`: the same file where letter case is ignored, another one elsewhere."""
    (tmp_path / "Probe").mkdir()
    ignored = (tmp_path / "probe").is_dir()
    installed(tmp_path, SITE, "liba-1.2.0", "Liba/api.py")
    files = {f"{SITE}/liba/api.py": OWN.format("liba")}
    if both:
        files[f"{SITE}/Liba/api.py"] = OWN.format("liba")
    counts = project(tmp_path, files, "liba")
    listed = json.loads(counts.read_text(encoding="utf-8"))["dependencies"][0]["files"]
    _out, after = relabel_with_imports(tmp_path, counts, [
        matched("connect", "liba", item["path"], 4) for item in listed])
    assert {item["path"]: labels(entry) for item, entry in zip(listed, after, strict=True)} == {
        item["path"]: AST if ignored or "/Liba/" in item["path"] else LOW for item in listed}


def test_an_installed_copy_is_python_only(tmp_path):
    """A Python package can ship a script: it is no copy of the npm library of that name."""
    installed(tmp_path, SITE, "express-1.0.0", "express/index.js")
    file = f"{SITE}/express/index.js"
    counts = project(tmp_path, {file: WRAPS_EXPRESS}, "express")
    _out, (after,) = relabel_with_imports(tmp_path, counts, [matched("Router", "express", file, 3)])
    assert labels(after) == LOW


WRAPS_REQUESTS = "import requests\n\n\ndef get(url: str):\n    return requests.get(url)\n"
WRAPS_EXPRESS = "const express = require('express');\n\nfunction Router() {\n  return express.Router();\n}\n"


@pytest.mark.parametrize("manifest, text, file", [
    (None, None, "adapters/requests/client.py"),
    ("pyproject.toml", '[project]\nname = "app"\n', "adapters/requests/client.py"),
    ("pyproject.toml", '[project]\nname = "app"\n', "requests/client.py"),
    ("pyproject.toml", '[project]\nname = "requests"\n', "adapters/requests/client.py"),
    ("fixtures/requests/pyproject.toml", '[project]\nname = "requests"\n', "fixtures/requests/requests/api.py"),
    ("adapters/express/package.json", '{"name": "adapters"}', "adapters/express/index.js"),
    ("fixtures/express/package.json", '{"name": "express"}', "fixtures/express/index.js"),
    ("web/__fixtures__/express/package.json", '{"name": "express"}', "web/__fixtures__/express/index.js"),
    ("testdata/express/package.json", '{"name": "express"}', "testdata/express/index.js"),
    ("third_party/express/package.json", '{"name": "express"}', "third_party/express/index.js"),
    ("vendor/express/package.json", '{"name": "express"}', "vendor/express/index.js"),
    ("node_modules/express/package.json", '{"name": "express"}', "node_modules/express/index.js"),
], ids=["no-manifest", "folder-of-another-package", "top-folder-of-another-package", "not-where-it-is-imported-from",
        "python-fixture", "folder-only-named-like-it", "fixture", "jest-fixture", "testdata", "third-party", "vendor",
        "node-modules"])
def test_a_folder_named_like_the_library_is_not_its_package(tmp_path, manifest, text, file):
    """A wrapper whose folder has the library's name, and a copy no project code is part of, prove nothing."""
    python = file.endswith(".py")
    library, name = ("requests", "get") if python else ("express", "Router")
    line = 4 if python else 3
    files = {file: WRAPS_REQUESTS if python else WRAPS_EXPRESS}
    if manifest:
        files[manifest] = text
    counts = project(tmp_path, files, library)
    if file.startswith(("vendor/", "node_modules/")):  # step 3 never counts a file there: list it by hand
        counts.write_text(json.dumps({"dependencies": [
            {"name": library, "import_names": [library], "files": [{"path": file, "line": 1}]}]}), encoding="utf-8")
    out, (after,) = relabel_with_imports(tmp_path, counts, [matched(name, library, file, line)])
    assert labels(after) == LOW and len(out["relabeled"]) == 1


@pytest.mark.parametrize("manifest, data", [
    ("package.json", b"{"),
    ("package.json", b"[]"),
    ("package.json", b'{"type": "module"}'),
    ("package.json", b'{"name": ["ui"]}'),
    ("package.json", b'{"name": "ui\xff"}'),
    ("package.json", b"[" * 200_000),
    ("package.json", None),
    ("pyproject.toml", b"[project"),
    ("pyproject.toml", b"[build-system]\n"),
    ("pyproject.toml", b"project = 1\ntool = 1\n"),
    ("pyproject.toml", None),
], ids=["not-json", "not-an-object", "no-name", "name-not-text", "not-utf-8", "nested-too-deep", "folder",
        "not-toml", "no-table", "tables-not-tables", "pyproject-folder"])
def test_a_manifest_that_names_no_package_gives_t1_low(tmp_path, manifest, data):
    """What cannot be told claims less: the record takes T1-low, and the run neither stops nor skips the check,
    whatever a manifest further up names."""
    python = manifest == "pyproject.toml"
    file, text, line = (("ui/ui.py", "import ui\n\n\ndef open(): pass\n", 4) if python else
                        ("ui/ui.js", "import 'ui/x';\n\nexport function open() {}\n", 3))
    counts = project(tmp_path, {file: text, "package.json": '{"name": "ui"}',
                                "pyproject.toml": '[project]\nname = "ui"\n'}, "ui")
    out, (after,) = relabel_with_imports(tmp_path, counts, [matched("open", "ui", file, line)])
    assert labels(after) == AST, "the control: the manifest further up names the library"
    if data is None:
        (tmp_path / "ui" / manifest).mkdir()
    else:
        (tmp_path / "ui" / manifest).write_bytes(data)
    out, (after,) = relabel_with_imports(tmp_path, counts, [matched("open", "ui", file, line)])
    assert labels(after) == LOW and "importer_check" not in out


def test_a_package_in_a_language_with_no_definition_rules_gives_t1_low(tmp_path):
    """The definition-line rules read Python, TypeScript and JavaScript: nothing shows a Go match is a definition."""
    text = 'package api\n\nimport "acme.com/liba/core"\n\nfunc Connect() { core.Dial() }\n'
    files = {"liba/go.mod": "module acme.com/liba\n", "liba/package.json": '{"name": "acme.com/liba"}',
             "liba/api/api.go": text}
    counts = project(tmp_path, files, {"name": "acme.com/liba", "ecosystem": "go"})
    out, (after,) = relabel_with_imports(tmp_path, counts, [matched("Connect", "acme.com/liba", "liba/api/api.go", 5)])
    assert labels(after) == LOW and "importer_check" not in out


@pytest.mark.parametrize("spelled", ["./src/log.js", "src\\log.js", "src/../src/log.js", " src/log.js ", None],
                         ids=["dot", "backslash", "dot-dot", "spaces", "absolute"])
def test_a_source_file_is_matched_however_it_is_spelled(tmp_path, spelled):
    counts = project(tmp_path, APP, "kleur")
    spelled = spelled or str(tmp_path / "src" / "log.js")
    out, (after,) = relabel_with_imports(tmp_path, counts, [matched("kleur.cyan", "kleur", spelled, 5)])
    assert labels(after) == LOW and after["source_file"] == spelled, "only the labels move"


@pytest.mark.parametrize("rooted_at, cited_from", [("link", "real"), ("real", "link")])
def test_a_source_file_is_matched_through_a_symlink(tmp_path, rooted_at, cited_from):
    """macOS reaches /private/tmp through /tmp: an agent can cite the resolved path, or the other way round."""
    project(tmp_path / "real", APP, "kleur")
    try:
        (tmp_path / "link").symlink_to(tmp_path / "real", target_is_directory=True)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlinks unavailable: {exc}")
    root, spelled = tmp_path / rooted_at, str(tmp_path / cited_from / "src" / "log.js")
    installed(tmp_path / "real", SITE, "liba-1.2.0", "liba/api.py")
    counts = project(root, {f"{SITE}/liba/api.py": OWN.format("liba")}, "kleur", "liba")
    _out, after = relabel_with_imports(root, counts, [
        matched("kleur.cyan", "kleur", spelled, 5), matched("ms", "kleur", str(tmp_path / "log.js"), 1),
        matched("connect", "liba", str(tmp_path / cited_from / SITE / "liba" / "api.py"), 4)])
    assert [labels(entry) for entry in after] == [LOW, AST, AST]


def test_a_path_no_file_can_have_is_no_importer(tmp_path):
    counts = project(tmp_path, APP, "kleur")
    entry = matched("kleur.cyan", "kleur", "src/log.js\0", 5)
    out, after = relabel_with_imports(tmp_path, counts, [entry])
    assert (out["relabeled"], after) == ([], [entry])


def test_each_cited_file_is_read_and_parsed_once(tmp_path, monkeypatch):
    """A big file of an in-project package can hold hundreds of cited definitions."""
    counts = project(tmp_path, IN_PROJECT, "liba", "@acme/ui")
    real, reads, parses = mod._load_sibling, [], []

    def load(filename, *rest):
        module = real(filename, *rest)
        name, seen = (("extract_records", parses) if filename == COUNT_IMPORTS.name else ("_read_lines", reads))
        made = getattr(module, name)

        def counting(*args):
            seen.append(args[-1])
            return made(*args)

        setattr(module, name, counting)
        return module

    monkeypatch.setattr(mod, "_load_sibling", load)
    entries = [matched(name, library, file, line) for name, library, file, line in [
        ("connect", "liba", "libs/liba/liba/api.py", 4), ("Api", "liba", "libs/liba/liba/api.py", 8),
        ("Api.open", "liba", "libs/liba/liba/api.py", 9), ("Button", "@acme/ui", "packages/ui/src/button.ts", 3),
        ("Button", "@acme/ui", "packages/ui/src/button.ts", 3)]]
    assert mod.importer_check(entries, str(counts), str(tmp_path), {}) is None
    assert [labels(entry) for entry in entries] == [AST] * 5
    files = ["libs/liba/liba/api.py", "packages/ui/src/button.ts"]
    assert parses == files
    assert reads == [(tmp_path / file).resolve() for file in files]


def test_each_install_record_is_read_once(tmp_path, monkeypatch):
    files = ["liba/api.py", "liba/core.py", "liba/deep/api.py"]
    installed(tmp_path, SITE, "liba-1.2.0", *files)
    counts = project(tmp_path, {f"{SITE}/{file}": OWN.format("liba") for file in files}, "liba")
    real, read = mod._recorded_files, []

    def recorded(folder, library, imports):
        read.append((folder, library))
        return real(folder, library, imports)

    monkeypatch.setattr(mod, "_recorded_files", recorded)
    entries = [matched("connect", "liba", f"{SITE}/{file}", 4) for file in files]
    assert mod.importer_check(entries, str(counts), str(tmp_path), {}) is None
    assert [labels(entry) for entry in entries] == [AST] * 3
    assert read.count((tmp_path / SITE, "liba")) == 1 and len(read) == len(set(read))


@pytest.mark.parametrize("entry", [
    matched("ms", "ms", "node_modules/ms/index.js", 1),
    matched("ms", "ms", "src/run.js", 5),
    matched("ms", "other", "src/config.js", 2),
    matched("ms", ["ms"], "src/config.js", 2),
    matched("ms", "ms", None, 2),
    record("ms", "source_reading", "T1-low", "T1-low", library="ms", source_file="src/config.js", source_line=2),
    # The other spelling of a read by eye is as good a label.
    record("ms", "source-read", "T1-low", "T1-low", library="ms", source_file="src/config.js", source_line=2),
    record("ms", "qmd_bridge", "T2", "T1-low", library="ms", source_file="src/config.js", source_line=2),
], ids=["library-source", "imports-another-library", "library-not-counted", "library-not-a-name", "no-file",
        "read-by-eye", "read-by-eye-other-spelling", "history"])
def test_any_other_record_is_left_as_it_is(tmp_path, entry):
    counts = project(tmp_path, dict(APP, **{"node_modules/ms/index.js": "module.exports = function ms(v) {};\n"}),
                     "ms", "kleur", "dotenv")
    out, after = relabel_with_imports(tmp_path, counts, [entry])
    assert (out["relabeled"], after) == ([], [entry])


def test_the_importer_check_leaves_every_other_relabel_rule_as_it_is(tmp_path):
    counts = project(tmp_path, APP, "ms")
    for before, _after in RELABEL_CASES:
        entry = dict(before, source_library="ms", source_file="node_modules/ms/index.js", source_line=1)
        plain = [dict(entry)]
        relabeled, distribution, coherence = mod.relabel(stats_mod, plain)
        out, after = relabel_with_imports(tmp_path, counts, [entry])
        assert (out, after) == ({"relabeled": relabeled, "confidence_distribution": distribution,
                                 "coherence": coherence}, plain), before["export_name"]


def test_a_half_labeled_record_lists_only_what_changed(tmp_path):
    """The importer check and the label check note their changes on one record, each field once."""
    counts = project(tmp_path, APP, "ms")
    half = matched("ms", "ms", "src/config.js", 2)
    del half["signature_source"]
    out, (after,) = relabel_with_imports(tmp_path, counts, [dict(half, confidence="T1-low")])
    assert [(c["field"], c["from"], c["to"]) for c in out["relabeled"][0]["changes"]] == [
        ("extraction_method", "ast_bridge", "source_reading"), ("signature_source", None, "T1-low")]
    assert labels(after) == LOW


@pytest.mark.parametrize("counts, why", [
    (None, "cannot read the input"),
    ("{", "not valid JSON"),
    ("[]", "`dependencies` array"),
    ('{"dependencies": [{"name": "ms"}]}', "dependencies[0]"),
    ('{"dependencies": [{"name": "ms", "files": ["src/config.js"]}]}', "dependencies[0]"),
    ('{"dependencies": ["ms"]}', "dependencies[0]"),
], ids=["missing", "not-json", "not-an-object", "no-files", "files-not-objects", "row-not-an-object"])
def test_unreadable_import_counts_leave_out_only_the_importer_check(tmp_path, counts, why):
    project(tmp_path, APP, "ms")
    path = tmp_path / "broken.json"
    if counts is not None:
        path.write_text(counts, encoding="utf-8")
    entries = [matched("ms", "ms", "src/config.js", 2), record("magic", "regex", "T1", "T1")]
    out, after = relabel_with_imports(tmp_path, path, entries)
    assert out["importer_check"].startswith("skipped: ") and why in out["importer_check"]
    assert "\n" not in out["importer_check"]
    # The label check still ran, as it does without the flags.
    assert [r["entry_index"] for r in out["relabeled"]] == [1]
    assert [labels(entry) for entry in after] == [AST, LOW]


def test_a_source_root_that_is_no_folder_leaves_out_the_importer_check(tmp_path):
    counts = project(tmp_path, APP, "ms")
    records_file = tmp_path / "export-records.json"
    data = json.dumps({"entries": [matched("ms", "ms", "src/config.js", 2)]}).encode("utf-8")
    records_file.write_bytes(data)
    result = run("relabel", "--records", str(records_file), "--imports", str(counts),
                 "--source-root", str(tmp_path / "gone"))
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["importer_check"].startswith("skipped: --source-root is not a folder")
    assert records_file.read_bytes() == data


@pytest.mark.parametrize("missing", [COUNT_IMPORTS, DEFINITION_LINES], ids=["import-rules", "definition-lines"])
def test_a_missing_helper_leaves_out_only_the_importer_check(tmp_path, missing):
    """An install without one of the two helpers the importer check reads still checks the labels."""
    counts = project(tmp_path / "app", APP, "ms")
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    for path in {SCRIPT, STATS, COUNT_IMPORTS, DEFINITION_LINES} - {missing}:
        (scripts / path.name).write_bytes(path.read_bytes())
    records_file = tmp_path / "export-records.json"
    entries = [matched("ms", "ms", "src/config.js", 2), record("magic", "regex", "T1", "T1")]
    records_file.write_bytes(json.dumps({"entries": entries}).encode("utf-8"))
    result = subprocess.run(
        [sys.executable, str(scripts / SCRIPT.name), "relabel", "--records", str(records_file),
         "--imports", str(counts), "--source-root", str(tmp_path / "app")], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout)
    assert out["importer_check"].startswith(f"skipped: {missing.name} not found")
    assert [r["entry_index"] for r in out["relabeled"]] == [1]


@pytest.mark.parametrize("flags, needle", [
    (["--imports", "counts.json"], "--imports and --source-root go together"),
    (["--source-root", "."], "--imports and --source-root go together"),
    (["--imports", "-", "--source-root", "."], "relabel reads --imports from a file, not stdin"),
], ids=["no-root", "no-imports", "stdin"])
def test_a_half_given_importer_check_is_a_usage_error(tmp_path, flags, needle):
    path = tmp_path / "export-records.json"
    data = json.dumps({"entries": [record("magic", "regex", "T1", "T1")]}).encode("utf-8")
    path.write_bytes(data)
    result = run("relabel", "--records", str(path), *flags, stdin="{}")
    assert (result.returncode, result.stdout) == (2, "")
    assert needle in result.stderr
    assert path.read_bytes() == data


def test_a_name_two_ecosystems_list_keeps_both(tmp_path):
    """An npm and a Python dependency of one name are two rows of the import counts."""
    rows = [{"name": "ms", "import_names": ["ms"], "files": [{"path": "a.js", "line": 1}]},
            {"name": "ms", "import_names": ["millis"], "files": [{"path": "b.py", "line": 1}]}]
    assert mod.importing_files({"dependencies": rows}) == {"ms": ({"a.js", "b.py"}, {"ms", "millis"})}


def _skf_record(skills: Path, version: str) -> None:
    """SKF's record, bmod-skf/bmod.toml, in an agent skills folder."""
    (skills / "bmod-skf").mkdir(parents=True)
    (skills / "bmod-skf" / "bmod.toml").write_text(f'[bmod]\nname = "bmod-skf"\nversion = "{version}"\n',
                                                   encoding="utf-8")


def _metadata_with_root(script: Path, tmp_path: Path, *extra: str) -> subprocess.CompletedProcess:
    """`metadata --input` on a one-library stack, the home folder an empty one under tmp_path."""
    data = tmp_path / "stack.json"
    data.write_text(json.dumps(stack([("react", "T1", None)])), encoding="utf-8")
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    env = {**os.environ, "HOME": str(home), "USERPROFILE": str(home)}
    return subprocess.run([sys.executable, str(script), "metadata", "--input", str(data), *extra],
                          capture_output=True, text=True, env=env)


def test_metadata_reads_the_installed_skf_version_from_skf_root(tmp_path):
    """#1315: a stack's metadata.json had tool_versions.skf "{skf_version}" that nothing set. With --skf-root,
    metadata gives skf_version as Quick Skill reads it: SKF's record in the project's agent skills folder first,
    then the home folder's, else a package.json in the module folder, else "unknown"."""
    skf_root = tmp_path / "project" / "_bmad" / "skf"
    skf_root.mkdir(parents=True)
    result = _metadata_with_root(SCRIPT, tmp_path)
    assert result.returncode == 0, result.stderr
    assert "skf_version" not in json.loads(result.stdout), "only --skf-root adds the field"
    assert json.loads(_metadata_with_root(SCRIPT, tmp_path, "--skf-root", str(skf_root)).stdout)[
        "skf_version"] == "unknown"
    (skf_root / "package.json").write_text('{"version": "12.9.0"}', encoding="utf-8")
    _skf_record(tmp_path / "home" / ".agents" / "skills", "13.0.0")
    assert json.loads(_metadata_with_root(SCRIPT, tmp_path, "--skf-root", str(skf_root)).stdout)[
        "skf_version"] == "13.0.0"
    _skf_record(tmp_path / "project" / ".claude" / "skills", "13.0.1")
    out = json.loads(_metadata_with_root(SCRIPT, tmp_path, "--skf-root", str(skf_root)).stdout)
    assert out["skf_version"] == "13.0.1"
    assert out["library_count"] == 1 and out["confidence_tier"] == "T1"
    # The one reader: the module's own function, the probe of the Quick Skill helper.
    quick = _load(SCRIPTS / "skf-render-quick-metadata.py", "skf_render_quick_metadata_for_stack")
    assert mod.installed_skf_version(str(skf_root)) == quick.probe_skf_version(str(skf_root))


def test_metadata_skf_root_needs_the_quick_metadata_helper_beside_it(tmp_path):
    """Installed without skf-render-quick-metadata.py, --skf-root cannot read a version: exit 2, no JSON."""
    alone = tmp_path / "scripts" / SCRIPT.name
    alone.parent.mkdir()
    alone.write_bytes(SCRIPT.read_bytes())
    result = _metadata_with_root(alone, tmp_path, "--skf-root", str(tmp_path / "project" / "_bmad" / "skf"))
    assert (result.returncode, result.stdout) == (2, "")
    assert "skf-render-quick-metadata.py not found" in result.stderr
    assert len(result.stderr.strip().splitlines()) == 1
    assert _metadata_with_root(alone, tmp_path).returncode == 0, "metadata without --skf-root needs no helper"


def test_pair_tiers_takes_no_skf_root(tmp_path):
    result = _metadata_with_root(SCRIPT, tmp_path)
    assert result.returncode == 0
    data = tmp_path / "stack.json"
    refused = subprocess.run([sys.executable, str(SCRIPT), "pair-tiers", "--input", str(data), "--skf-root", "x"],
                             capture_output=True, text=True)
    assert refused.returncode == 2 and "--skf-root" in refused.stderr


@pytest.mark.parametrize("args, content, needle", [
    (("relabel", "--records", "-"), None, "not stdin"),
    (("relabel", "--records", "export-records.json"), '{"entries": ["connect"]}', "entries[0] must be an object"),
    (("relabel", "--records", "export-records.json"), '{"rows": []}', "`entries` array"),
    (("relabel", "--records", "export-records.json"), "{not json", "not valid JSON"),
], ids=["stdin", "record-not-an-object", "no-entries", "bad-json"])
def test_relabel_refuses_a_bad_records_file(args, content, needle, tmp_path):
    if content is not None:
        (tmp_path / "export-records.json").write_bytes(content.encode("utf-8"))
    result = subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, cwd=tmp_path)
    assert (result.returncode, result.stdout) == (2, "")
    assert needle in result.stderr and len(result.stderr.strip().splitlines()) == 1
    if content is not None:
        assert (tmp_path / "export-records.json").read_bytes() == content.encode("utf-8")


# --------------------------------------------------------------------------
# provenance
# --------------------------------------------------------------------------

MAP_FIELDS = {"provenance_version": "2.0", "skill_name": "demo-stack", "skill_type": "stack",
              "source_repo": ["https://github.com/acme/app"], "source_commit": {"app": "abc123"},
              "generated_at": "2026-10-02T08:00:00Z", "integrations": []}
# The extraction bundle's pairs, as detect-integrations section 4 writes them: no co-import file and no
# detection_method, which the helper derives from the qualifier.
BUNDLE_PAIR = {"a": "liba", "b": "libb", "type": "adapter", "tier": "t1-LOW", "qualifier": "grep-co-import",
               "key_files": ["src/app.py:9"], "description": "liba feeds libb"}
CO_IMPORT_FILES = [{"path": "src/app.py", "line_a": 1, "line_b": 2}, {"path": "src/db.py", "line_a": 4, "line_b": 3}]
# The skf-pair-intersect.py result detect-integrations section 1 saves.
PAIR_INTERSECT = {"pairs": [{"a": "liba", "b": "libb", "intersection_count": 2, "files": CO_IMPORT_FILES}],
                  "truncated": False, "total_pairs": 1}
MAP_PAIR = {"libraries": ["liba", "libb"], "pattern_type": "adapter", "detection_method": "co-import grep",
            "co_import_files": CO_IMPORT_FILES, "confidence": "T1-low"}


def _bundle(tmp_path, *pairs, mode="code", **fields):
    path = tmp_path / "extraction-bundle.json"
    bundle = {"mode": mode, "per_library_extractions": [], "integrations": list(pairs), **fields}
    path.write_bytes(json.dumps(bundle).encode("utf-8"))
    return path


def _pairs(tmp_path, data=None):
    path = tmp_path / "pair-intersect.json"
    path.write_bytes(json.dumps(PAIR_INTERSECT if data is None else data).encode("utf-8"))
    return path


def test_provenance_writes_the_records_as_the_map_entries(tmp_path):
    records = tmp_path / "export-records.json"
    entries = [record("connect", "ast_bridge", "T1", "T1", source_file="libs/liba/api.py", source_line=6)]
    records.write_bytes(json.dumps({"entries": entries}).encode("utf-8"))
    target = tmp_path / "forge" / "demo-stack" / "1.0.0" / "provenance-map.json"
    result = run("provenance", "--records", str(records), "--bundle", str(_bundle(tmp_path, BUNDLE_PAIR)),
                 "--pairs", str(_pairs(tmp_path)), "--input", "-", "--target", str(target),
                 stdin=json.dumps(dict(MAP_FIELDS, entries=[{"export_name": "typed by hand"}])))
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {"target": str(target), "entry_count": 1, "integration_count": 1}
    written = json.loads(target.read_bytes().decode("utf-8"))
    assert written["entries"] == entries, "the records replace the entries the input held"
    assert written["integrations"] == [MAP_PAIR], "the bundle's pairs replace the integrations the input held"
    assert list(written) == [*MAP_FIELDS, "entries"], "the entries keep the place the input gave them"
    assert sorted(p.name for p in target.parent.iterdir()) == ["provenance-map.json"]


REPO, HELPERS = "https://github.com/acme/app", ("skf-source-root.py", "skf-source-tree.py")
VERSION_HELPERS = ("skf-library-versions.py", "skf-scan-manifests.py", "skf-resolve-customization.py")
# A helper that cannot be loaded, whose error names it by its absolute path.
UNREADABLE = "raise PermissionError(13, 'Permission denied', __file__)\n"


def _write_map(tmp_path, repos, commits, *flags, without=(), unreadable=(), entries=(), **more):
    """(the map the code-mode call writes for these repositories, its stderr), run from a project of the test, as a step
    runs it, in a home folder of the test; `without` names helpers that do not stand beside the script, and `unreadable`
    ones that cannot be loaded."""
    home = tmp_path / "home" / "jane"
    project = home / "work" / "app"
    scripts = project / "_bmad" / "skf" / "scripts"
    (project / "packages" / "a").mkdir(parents=True)
    (home / "src" / "lib").mkdir(parents=True)
    records = tmp_path / "export-records.json"
    records.write_text(json.dumps({"entries": [*entries]}), encoding="utf-8")
    script, target = SCRIPT, tmp_path / "provenance-map.json"
    if without or unreadable:
        scripts.mkdir(parents=True)
        for name in {SCRIPT.name, *HELPERS, *VERSION_HELPERS} - {*without}:
            (scripts / name).write_bytes(UNREADABLE.encode() if name in unreadable else (SCRIPT.parent / name).read_bytes())
        script = scripts / SCRIPT.name

    def filled(text):
        return text.replace("{home}", str(home)).replace("{project}", str(project)) if isinstance(text, str) else text

    fields = dict(MAP_FIELDS, source_repo=[filled(repo) for repo in repos] if isinstance(repos, list) else filled(repos),
                  source_commit={filled(repo): commit for repo, commit in commits.items()}, **more)
    result = subprocess.run(
        [sys.executable, str(script), "provenance", "--records", str(records), "--bundle", str(_bundle(tmp_path)), "--pairs",
         str(_pairs(tmp_path)), *map(filled, flags), "--input", "-", "--target", str(target)], input=json.dumps(fields),
        capture_output=True, text=True, encoding="utf-8", cwd=project, env={**os.environ, "HOME": str(home), "USERPROFILE": str(home)})
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {"target": str(target), "entry_count": len(entries), "integration_count": 0}
    return json.loads(target.read_bytes().decode("utf-8")), result.stderr.replace(str(home), "{home}")


@pytest.mark.parametrize("given, written", [
    ("{project}", "."), (".", "."), ("{project}/packages/a", "./packages/a"), ("./packages/a", "./packages/a"),
    ("{home}/src/lib", "~/src/lib"), ("file://{home}/src/lib", "file://~/src/lib"),
    (REPO, REPO), ("git@github.com:acme/app.git", "git@github.com:acme/app.git"), ("ssh://git@github.com/acme/app", "ssh://git@github.com/acme/app"),
    ("acme/app", "acme/app"), ("packages/a", "./packages/a"), ("app", "app"), ("https://esm.sh/@me/lib", "https://esm.sh/@me/lib"),
    ("https://jane:s3cret@github.com/acme/app", REPO), ("https://ghp_s3cret@gitea/acme/app", "https://gitea/acme/app"),
    ("ssh://jane:s3cret@h.io/acme/app", "ssh://h.io/acme/app"), ("git+https://s3cret@github.com/acme/app", f"git+{REPO}"), ("git://s3cret@h.io/a/b", "git://h.io/a/b"),
    ("https://jane:s3cret'@h.io/a/b", "https://h.io/a/b"), ("svn+ssh://jane@h.io/a", "svn+ssh://jane@h.io/a"),
    ("HTTPS://jane:s3cret@github.com/acme/app", "HTTPS://github.com/acme/app"), ("jane@nas:/srv/app.git", "jane@nas:/srv/app.git"),
    (f"{REPO}?token=s3cret", REPO), (f"{REPO}?token=s3cret#main", f"{REPO}#main"), ("https://jane:s3cret@github.com/acme/app?t=s3cret", REPO),
    ("ssh://git@h.io/acme/app?t=s3cret", "ssh://git@h.io/acme/app"), ("https://jane:s3cret\\x@github.com/acme/app", REPO), ("https://jane:s3 cret@h.io/a/b", "https://h.io/a/b"),
    (" GIT+HTTPS://jane s3cret@h.io/a", "GIT+HTTPS://h.io/a"), ("ssh+git://git@h.io/a", "ssh+git://git@h.io/a"), ("github:acme/app", "github:acme/app"), ("https://h.io/my%20app", "https://h.io/my%20app"),
    ("git+ssh://git@github.com/acme/app", "git+ssh://git@github.com/acme/app"), ("SSH://git@github.com/acme/app", "SSH://git@github.com/acme/app"),
], ids=lambda value: value)
def test_a_code_mode_map_names_no_folder_of_this_machine_and_no_login(tmp_path, given, written):
    if os.name == "nt" and given.startswith("file:"):
        pytest.skip("a file URL of a Windows path has another form")
    fields, said = _write_map(tmp_path, [given], {given: "abc123"}, "--project-root", "{project}")
    assert (fields["source_repo"], fields["source_commit"], said) == ([written], {written: "abc123"}, "")


def test_a_map_written_without_a_project_root_holds_its_repositories_as_given(tmp_path):
    given = ["{project}", "https://jane:s3cret@github.com/acme/app", "{project}"]
    fields, said = _write_map(tmp_path, given, {"{project}": "abc123"})
    project = str(tmp_path / "home" / "jane" / "work" / "app")
    assert (fields["source_repo"], fields["source_commit"], said) == ([project, given[1], project], {project: "abc123"}, "")


@pytest.mark.parametrize("second, said", [
    ("abc123", ""), ("def456", "warning: source_commit holds . twice: the map keeps abc123, not def456\n")], ids=["agree", "disagree"])
def test_two_names_of_one_repository_become_one(tmp_path, second, said):
    fields, stderr = _write_map(tmp_path, ["{project}", ".", REPO], {"{project}": "abc123", ".": second, REPO: "fff"},
                                "--project-root", "{project}")
    assert (fields["source_repo"], fields["source_commit"], stderr) == ([".", REPO], {".": "abc123", REPO: "fff"}, said)


def test_one_repository_a_ref_by_repository_and_no_repository_at_all(tmp_path):
    fields, said = _write_map(tmp_path, "{project}", {}, "--project-root", "{project}", source_ref={str(tmp_path / "home" / "jane"): "main"})
    assert (fields["source_repo"], fields["source_commit"], fields["source_ref"], said) == (".", {}, {"~": "main"}, "")
    base = {"source_repo": None, "source_commit": None}
    assert mod.record_repositories(base, str(tmp_path)) == [] and base == {"source_repo": None, "source_commit": None}


LEFT_OUT = "the map leaves out a repository that is a folder of this machine: "


@pytest.mark.parametrize("without, given, written, said", [
    ("skf-source-root.py", "{project}", None, LEFT_OUT),
    ("skf-source-root.py", "file://{home}/src/lib", None, LEFT_OUT),
    ("skf-source-tree.py", "acme/app", "acme/app", "the map holds the repository acme/app as given"),
    ("skf-library-versions.py", "https://jane:s3cret@github.com/acme/app", None, "the map leaves out a repository that can hold a login or a path of this machine"),
    ("skf-library-versions.py", f"{REPO}?token=s3cret", None, "the map leaves out a repository that can hold a login or a path of this machine"),
    ("skf-library-versions.py", REPO, None, "the map leaves out a repository that can hold a login or a path of this machine"),
    ("skf-source-root.py", "C:\\Users\\jane\\app", None, LEFT_OUT),
    ("skf-source-root.py", "C:/Users/jane/app", None, LEFT_OUT),
], ids=["a path", "a file URL", "a name", "a login that cannot be cut", "a query that cannot be cut", "an address that cannot be read", "a Windows path", "a Windows path with slashes"])
def test_a_missing_helper_stops_no_build_and_lets_no_path_through(tmp_path, without, given, written, said):
    fields, stderr = _write_map(tmp_path, [given], {given: "abc123"}, "--project-root", "{project}", without=(without,))
    kept = [written] if written else []
    assert fields["source_repo"] == kept
    assert fields["source_commit"] == dict.fromkeys(kept, "abc123")
    assert f"warning: {said}" in stderr and f"{without} not found beside" in stderr.replace("cannot load skf-source-tree.py", f"{without} not found")
    assert "s3cret" not in stderr and "Traceback" not in stderr


@pytest.mark.parametrize("helper", [None, "skf-source-root.py"])
@pytest.mark.parametrize("given", [REPO, "git@github.com:acme/app.git", "github-work:acme/app.git", "h.io:srv/git/app.git", "https://h.io//acme/app", "https://esm.sh/@me/lib"])
def test_an_address_needs_no_helper_for_folders(tmp_path, given, helper):
    fields, stderr = _write_map(tmp_path, [given], {}, "--project-root", "{project}", without=(helper,) if helper else ())
    assert (fields["source_repo"], stderr) == ([given], "")


@pytest.mark.parametrize("given", [
    "jane:s3cret", "jane%3As3cret", "link:{home}/app", "github-work:{home}/app", "C:Users/jane/app", "github-work:acme/app.git:s3cret", "github-work:s3cret@h.io/app", "x-access-token:s3cret@github.com/acme/app", "https://jane:s3cret@h.io", "github:jane:s3cret@acme/app", "jane:s3cret@github.com:acme/app.git", "https:/jane:s3cret@h.io/a",
    "patch:lib@https%3A//jane%3As3cret@h.io/lib-1.0.0.tgz#~/a.patch", "patch:lib@https%3A//h.io/lib-1.0.0.tgz?token=s3cret#~/a.patch", "patch:lib@file%3A{home}/lib#~/a.patch",
    "path={home}/lib", "acme/app#{home}/lib", "acme/app {home}/lib", "../lib?token=s3cret", "git+file://{home}/lib", "file://{home}/lib?token=s3cret", "file://jane:s3cret@h.io/lib", f"{REPO} https://jane:s3cret@h.io/a", "https://h.io/a%2Fjane%3As3cret%40h.io"])
def test_a_repository_that_does_not_read_whole_is_left_out(tmp_path, given):
    fields, stderr = _write_map(tmp_path, [given, REPO], {given: "abc123", REPO: "fff"}, "--project-root", "{project}")
    assert (fields["source_repo"], fields["source_commit"]) == ([REPO], {REPO: "fff"})
    assert set(stderr.splitlines()) == {"warning: the map leaves out a repository that can hold a login or a path of this machine: Skill Forge does not read such an address"}


# Each a place in the map that holds an absolute path of the machine, which the call does not rewrite.
HELD = {
    "an entry's file": ({"entries": [{"export_name": "a", "source_file": "{project}/src/a.ts"}]}, "entries"),
    "a field of the home folder": ({"note": "see {home}/notes"}, "note"),
    "a key of a field": ({"seen": {"at {project}": "main"}}, "seen"),
    "two fields": ({"a": "{project}", "b": ["{home}"]}, "a, b"),
    "a folder inside the project, by its own name": ({"note": "./work/app"}, None),
    "a folder beside the home folder": ({"note": "{home}2/a {home}-old"}, None),
    "nothing": ({}, None),
}


@pytest.mark.parametrize("case", HELD)
def test_a_path_of_this_machine_that_stays_in_the_map_is_named_by_its_field(tmp_path, case):
    def filled(value):
        home = tmp_path / "home" / "jane"
        if isinstance(value, dict):
            return {filled(key): filled(each) for key, each in value.items()}
        if isinstance(value, list):
            return list(map(filled, value))
        return value.replace("{project}", str(home / "work" / "app")).replace("{home}", str(home))

    given, fields = HELD[case]
    given = filled(given)
    entries = given.pop("entries", [])
    written, stderr = _write_map(tmp_path, [REPO], {}, "--project-root", "{project}", entries=entries, **given)
    said = f"warning: the map still holds the absolute path of your project or home folder, in: {fields}\n" if fields else ""
    assert stderr == said and written["entries"] == entries, "named, not rewritten, and no path printed"
    _, stderr = _write_map(tmp_path / "again", [REPO], {}, entries=entries, **given)
    assert stderr == "", "nothing is looked at without --project-root"


def test_a_windows_path_is_found_in_both_its_forms(monkeypatch):
    prov = {"a": "C:\\work\\app\\a.ts", "b": "file:///C:/work/app", "c": ["C:/Users/jane"], "d": "C:\\Users\\janet", "e": "work/app"}
    with monkeypatch.context() as patch:  # pytest itself needs os.path as it is
        patch.setattr(mod.os, "path", ntpath)
        patch.setattr(ntpath, "expanduser", lambda _path: "C:\\Users\\jane")
        patch.setattr(ntpath, "abspath", lambda path: path)
        found = mod.fields_with_a_path_of_this_machine(prov, "C:\\work\\app")
    assert found == ["a", "b", "c"]


def test_a_home_folder_that_is_the_root_of_the_disk_is_no_path_to_look_for(monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(mod.os, "path", posixpath)
        patch.setattr(posixpath, "expanduser", lambda _path: "/")
        found = mod.fields_with_a_path_of_this_machine({"a": "https://h/a", "b": "/app/x", "c": "h/app"}, "/app")
    assert found == ["b"]


def test_a_repository_the_helper_refuses_is_left_out(tmp_path, monkeypatch):
    def record_repo(value, _project_root):
        if value == "/srv/a":
            raise ValueError("a path the system refuses")
        return value

    load = mod._load_sibling
    monkeypatch.setattr(mod, "_load_sibling", lambda name, *rest: types.SimpleNamespace(record_repo=record_repo) if name == "skf-source-root.py" else load(name, *rest))
    base = {"source_repo": ["/srv/a", REPO], "source_commit": {"/srv/a": "abc123"}}
    assert mod.record_repositories(base, str(tmp_path)) == [f"{LEFT_OUT}a path the system refuses"]
    assert base == {"source_repo": [REPO], "source_commit": {}}


@pytest.mark.parametrize("helper", (*HELPERS, *VERSION_HELPERS))
@pytest.mark.parametrize("how", ["without", "unreadable"])
def test_no_warning_holds_the_project_root_the_home_folder_or_a_login(tmp_path, helper, how):
    """Step 7 copies each warning into the evidence report, beside the map."""
    given = ["{project}", "{home}/src/lib", "file://{home}/src/lib", "git+file://{home}/src/lib", " {project}/packages/a ",
             "https://jane:s3cret@github.com/acme/app", "ssh://jane:s3cret@h.io/a", f"{REPO}?token=s3cret"]
    _fields, stderr = _write_map(tmp_path, given, dict.fromkeys(given, "abc123"), "--project-root", "{project}", **{how: (helper,)})
    assert "warning: " in stderr and "Traceback" not in stderr
    for held in ("{home}", str(tmp_path), json.dumps(str(tmp_path))[1:-1], tmp_path.as_posix(), "_bmad", "s3cret"):
        assert held not in stderr


def test_a_folder_behind_a_link_is_found_by_both_of_its_paths(tmp_path, monkeypatch):
    real, link = tmp_path / "disk" / "jane", tmp_path / "home"
    (real / "app").mkdir(parents=True)
    try:
        link.symlink_to(real, target_is_directory=True)
    except OSError:
        pytest.skip("no link can be made here")
    monkeypatch.setenv("HOME", str(link))
    monkeypatch.setenv("USERPROFILE", str(link))
    fields = {"a": str(real / "app" / "x"), "b": str(link / "app"), "c": str(tmp_path / "disk")}
    assert mod.fields_with_a_path_of_this_machine(fields, str(link / "app")) == ["a", "b"]
    (tmp_path / "other").mkdir()
    assert mod.fields_with_a_path_of_this_machine({"a": str(real / "x"), "b": str(tmp_path)}, str(tmp_path / "other")) == ["a"]


def test_the_map_integrations_are_the_bundle_pairs():
    """w3 determinism-5: no step types a second list of pairs; the bundle's is projected."""
    pairs = mod.pair_files({"pairs": [*PAIR_INTERSECT["pairs"], {"a": "libb", "b": "libc", "files": []}]})
    assert mod.bundle_integrations(
        {"mode": "code", "integrations": [BUNDLE_PAIR, dict(BUNDLE_PAIR, a="libc", tier="T2")]}, pairs) == [
        MAP_PAIR, dict(MAP_PAIR, libraries=["libc", "libb"], confidence="T2", co_import_files=[])]
    assert mod.bundle_integrations({"mode": "code", "integrations": []}, pairs) == []
    # Compose mode: no pair-intersect result, so no co-import file.
    compose = dict(BUNDLE_PAIR, qualifier="architecture-co-mention")
    assert mod.bundle_integrations({"mode": "compose", "integrations": [compose]}) == [
        dict(MAP_PAIR, detection_method="architecture_co_mention", co_import_files=[])]


@pytest.mark.parametrize("mode, qualifier, method", [
    ("code", "grep-co-import", "co-import grep"),
    ("compose", "architecture-co-mention", "architecture_co_mention"),
    ("compose", "constituent-documented-contract", "constituent_documented_contract"),
    ("compose", "inferred-shared-domain", "inferred_from_shared_domain"),
    ("compose", "Inferred-Shared-Domain", "inferred_from_shared_domain"),
    ("code", " GREP-co-import ", "co-import grep"),
], ids=["code", "architecture", "documented-contract", "shared-domain", "shared-domain-case", "code-case"])
def test_the_detection_method_comes_from_the_qualifier(mode, qualifier, method):
    """#1154 determinism-3: the helper derives each pair's detection_method from the mode's table; a
    detection_method still in a bundle entry is ignored, so no hand-typed method reaches the map."""
    pairs = mod.pair_files(PAIR_INTERSECT) if mode == "code" else None
    for pair in (dict(BUNDLE_PAIR, qualifier=qualifier), dict(BUNDLE_PAIR, qualifier=qualifier, detection_method="x")):
        [out] = mod.bundle_integrations({"mode": mode, "integrations": [pair]}, pairs)
        assert out["detection_method"] == method
    assert mod.detection_method(mode, qualifier, "pair") == method


def test_the_detection_table_holds_the_schema_values():
    assert mod.DETECTION_METHODS == {
        "code": {"grep-co-import": "co-import grep"},
        "compose": {"architecture-co-mention": "architecture_co_mention",
                    "constituent-documented-contract": "constituent_documented_contract",
                    "inferred-shared-domain": "inferred_from_shared_domain"}}


@pytest.mark.parametrize("mode, qualifier", [
    ("code", "architecture-co-mention"),
    ("compose", "grep-co-import"),
    ("code", "typed-by-hand"),
    ("compose", "typed-by-hand"),
    ("code", None),
    ("compose", None),
    ("compose", ""),
], ids=["code-takes-compose", "compose-takes-code", "code-unknown", "compose-unknown", "code-none",
        "compose-none", "compose-empty"])
def test_provenance_refuses_a_qualifier_outside_its_modes_table(mode, qualifier, tmp_path):
    """#1154 determinism-3: a run can no longer write a detection method outside the schema."""
    pair = {key: value for key, value in BUNDLE_PAIR.items() if key != "qualifier"}
    if qualifier is not None:
        pair["qualifier"] = qualifier
    if mode == "code":
        records = tmp_path / "export-records.json"
        records.write_bytes(b'{"entries": []}')
        target = tmp_path / "provenance-map.json"
        result = run("provenance", "--records", str(records), "--bundle", str(_bundle(tmp_path, pair)),
                     "--pairs", str(_pairs(tmp_path)), "--input", "-", "--target", str(target),
                     stdin=json.dumps(MAP_FIELDS))
    else:
        result, target = _compose_run(tmp_path, pair=dict(pair, a="react", b="express"))
    assert (result.returncode, result.stdout) == (2, "")
    assert len(result.stderr.strip().splitlines()) == 1, result.stderr
    assert "integrations[0].qualifier" in result.stderr, result.stderr
    for allowed in mod.DETECTION_METHODS[mode]:
        assert allowed in result.stderr, allowed
    assert not target.exists()


def test_the_co_import_files_are_the_pair_helpers():
    """Step 5b determinism-2: the files come from the saved pair-intersect result, never the bundle."""
    stale = dict(BUNDLE_PAIR, co_import_files=[{"path": "typed/by/hand.py", "line_a": 9, "line_b": 9}])
    [pair] = mod.bundle_integrations({"mode": "code", "integrations": [stale]}, mod.pair_files(PAIR_INTERSECT))
    assert pair["co_import_files"] == CO_IMPORT_FILES


def test_a_pair_named_the_other_way_round_swaps_its_lines():
    [pair] = mod.bundle_integrations({"mode": "code", "integrations": [dict(BUNDLE_PAIR, a="libb", b="liba")]},
                                     mod.pair_files(PAIR_INTERSECT))
    assert pair["libraries"] == ["libb", "liba"]
    assert pair["co_import_files"] == [{"path": "src/app.py", "line_a": 2, "line_b": 1},
                                       {"path": "src/db.py", "line_a": 3, "line_b": 4}]


@pytest.mark.parametrize("data, needle", [
    pytest.param([], "`pairs` array", id="not-an-object"),
    pytest.param({"pairs": None}, "`pairs` array", id="no-pairs"),
    pytest.param({"pairs": ["liba+libb"]}, "pairs[0] must be an object", id="pair-not-object"),
    pytest.param({"pairs": [{"a": "liba", "files": []}]}, "pairs[0].b", id="no-b"),
    pytest.param({"pairs": [{"a": "liba", "b": "libb", "files": ["src/app.py"]}]}, "pairs[0].files",
                 id="libraries-shape-files"),
])
def test_a_malformed_pair_intersect_result_is_refused(data, needle, tmp_path):
    records = tmp_path / "export-records.json"
    records.write_bytes(b'{"entries": []}')
    target = tmp_path / "provenance-map.json"
    result = run("provenance", "--records", str(records), "--bundle", str(_bundle(tmp_path, BUNDLE_PAIR)),
                 "--pairs", str(_pairs(tmp_path, data)), "--input", "-", "--target", str(target),
                 stdin=json.dumps(MAP_FIELDS))
    assert (result.returncode, result.stdout) == (2, "")
    assert needle in result.stderr and len(result.stderr.strip().splitlines()) == 1
    assert not target.exists()


def test_a_code_mode_pair_with_no_pair_intersect_entry_is_refused(tmp_path):
    records = tmp_path / "export-records.json"
    records.write_bytes(b'{"entries": []}')
    target = tmp_path / "provenance-map.json"
    result = run("provenance", "--records", str(records),
                 "--bundle", str(_bundle(tmp_path, BUNDLE_PAIR, dict(BUNDLE_PAIR, b="libc"))),
                 "--pairs", str(_pairs(tmp_path)), "--input", "-", "--target", str(target),
                 stdin=json.dumps(MAP_FIELDS))
    assert (result.returncode, result.stdout) == (2, "")
    assert "integrations[1] (liba + libc) has no entry in the pair-intersect result" in result.stderr
    assert not target.exists()


def test_the_entries_go_before_the_integrations():
    assert list(mod.provenance_map(MAP_FIELDS, [])) == [*[*MAP_FIELDS][:6], "entries", "integrations"]
    assert list(mod.provenance_map({"skill_name": "s"}, [])) == ["skill_name", "entries"]
    assert list(mod.provenance_map({"entries": None, "skill_name": "s"}, [1])) == ["entries", "skill_name"]
    # The piped fields hold no integrations: the bundle's go after the entries.
    fields = {key: value for key, value in MAP_FIELDS.items() if key != "integrations"}
    assert list(mod.provenance_map(fields, [], [MAP_PAIR])) == [*fields, "entries", "integrations"]


@pytest.mark.parametrize("bundle, needle", [
    pytest.param({"integrations": None}, "`integrations` array", id="no-integrations"),
    pytest.param({"integrations": ["liba+libb"]}, "integrations[0] must be an object", id="pair-not-object"),
    pytest.param({"integrations": [dict(BUNDLE_PAIR, type="")]}, "integrations[0].type", id="no-type"),
    pytest.param({"integrations": [dict(BUNDLE_PAIR, tier="T9")]}, "integrations[0].tier", id="bad-tier"),
    pytest.param({"mode": None, "integrations": []}, "the bundle's mode", id="no-mode"),
    pytest.param({"mode": "both", "integrations": []}, "the bundle's mode", id="bad-mode"),
])
def test_provenance_writes_nothing_on_a_bad_bundle(bundle, needle, tmp_path):
    records = tmp_path / "export-records.json"
    records.write_bytes(b'{"entries": []}')
    path = tmp_path / "extraction-bundle.json"
    path.write_bytes(json.dumps({"mode": "code", **bundle}).encode("utf-8"))
    target = tmp_path / "provenance-map.json"
    result = run("provenance", "--records", str(records), "--bundle", str(path), "--pairs", str(_pairs(tmp_path)),
                 "--input", "-", "--target", str(target), stdin=json.dumps(MAP_FIELDS))
    assert (result.returncode, result.stdout) == (2, "")
    assert needle in result.stderr and len(result.stderr.strip().splitlines()) == 1
    assert not target.exists()


@pytest.mark.parametrize("args_input, stdin, needle", [
    ("-", "[]", "must be a JSON object"),
    ("-", "{not json", "not valid JSON"),
    ("missing.json", None, "cannot read the input"),
], ids=["not-an-object", "bad-json", "missing-input"])
def test_provenance_writes_nothing_on_a_bad_input(args_input, stdin, needle, tmp_path):
    records = tmp_path / "export-records.json"
    records.write_bytes(b'{"entries": []}')
    target = tmp_path / "provenance-map.json"
    result = subprocess.run([sys.executable, str(SCRIPT), "provenance", "--records", str(records),
                             "--bundle", str(_bundle(tmp_path)), "--pairs", str(_pairs(tmp_path)),
                             "--input", args_input, "--target", str(target)],
                            input=stdin, capture_output=True, text=True, cwd=tmp_path)
    assert (result.returncode, result.stdout) == (2, "")
    assert needle in result.stderr
    assert not target.exists()


def test_provenance_reports_a_target_it_cannot_write(tmp_path):
    records = tmp_path / "export-records.json"
    records.write_bytes(b'{"entries": []}')
    blocker = tmp_path / "forge"
    blocker.write_bytes(b"a file where the version folder should be")
    target = blocker / "provenance-map.json"
    result = run("provenance", "--records", str(records), "--bundle", str(_bundle(tmp_path)),
                 "--pairs", str(_pairs(tmp_path)), "--input", "-", "--target", str(target), stdin=json.dumps(MAP_FIELDS))
    assert (result.returncode, result.stdout) == (2, "")
    assert "cannot write" in result.stderr and len(result.stderr.strip().splitlines()) == 1


def test_provenance_reads_the_records_and_the_bundle_from_files(tmp_path):
    result = run("provenance", "--records", "-", "--bundle", "b.json", "--input", "-",
                 "--target", "provenance-map.json", stdin="{}")
    assert result.returncode == 2 and "--records from a file, not stdin" in result.stderr
    records = tmp_path / "export-records.json"
    records.write_bytes(b'{"entries": []}')
    result = run("provenance", "--records", str(records), "--bundle", "-", "--input", "-",
                 "--target", str(tmp_path / "provenance-map.json"), stdin="{}")
    assert result.returncode == 2 and "--bundle from a file, not stdin" in result.stderr
    result = run("provenance", "--records", str(records), "--bundle", str(_bundle(tmp_path)), "--pairs", "-",
                 "--input", "-", "--target", str(tmp_path / "provenance-map.json"), stdin="{}")
    assert result.returncode == 2 and "--pairs from a file, not stdin" in result.stderr


# The compose-mode map: step 4's inventory and the bundle's constituent entries.
COMPOSE_FIELDS = {"provenance_version": "2.0", "skill_name": "demo-stack", "skill_type": "stack",
                  "source_repo": None, "source_commit": None, "source_ref": None,
                  "generated_at": "2026-10-03T08:00:00Z"}
CONSTITUENTS = (("react", "18.2.0", "sha256:" + "a" * 64), ("express", "4.19.0", "sha256:" + "b" * 64))
COMPOSE_PAIR = dict(BUNDLE_PAIR, a="react", b="express", tier="T1", qualifier="architecture-co-mention")


# A library's version as its manifest gives it, and as a stack's files hold it.
VERSION_FORMS = [
    ("https://jane:s3cret@h.io/lib-2.3.4.tgz", "https://h.io/lib-2.3.4.tgz"),
    ("https://s3cret@h.io/lib.tgz", "https://h.io/lib.tgz"),
    ("git+https://jane:s3cret@github.com/x/lib.git#v1.2.3", "git+https://github.com/x/lib.git#v1.2.3"),
    ("HTTPS://jane:s3cret@h.io/lib.tgz", "HTTPS://h.io/lib.tgz"),
    ("lib @ https://jane:s3cret@h.io/lib-1.0.0.tar.gz", "lib @ https://h.io/lib-1.0.0.tar.gz"),
    ("lib@https://jane:s3cret@h.io/lib.tgz", "lib@https://h.io/lib.tgz"),
    ("https://jane:s3cret'x@h.io/lib-1.0.0.tgz", "https://h.io/lib-1.0.0.tgz"), ("svn+ssh://jane:s3cret@h.io/lib", "svn+ssh://h.io/lib"),
    # The login of an address is all that stands before its last `@`, whatever characters it has.
    ("https://jane:s3cret x@h.io/lib-1.0.0.tgz", "https://h.io/lib-1.0.0.tgz"), ("https://jane:s3cret@x@h.io/lib.tgz", "https://h.io/lib.tgz"),
    ("git+https://jane:s3cret\\x@h.io/x/lib.git#v1.0.0", "git+https://h.io/x/lib.git#v1.0.0"), ("https://jane:s3cret@[::1]/lib-1.0.0.tgz", "https://[::1]/lib-1.0.0.tgz"),
    ("git+https://s3cret x@github.com/x/lib.git#semver:^8.0.0", "git+https://github.com/x/lib.git#semver:^8.0.0"), ("ssh+git://jane:s3cret@h.io/x", "ssh+git://h.io/x"),
    # Any other text that can hold one gives only the version it names: two addresses, a table, what Yarn writes for a patched package.
    ("https://h.io/a.tgz https://jane:s3cret@h.io/b.tgz", None), ("https://h.io/x,https://jane:s3cret@h.io/lib.tgz", None), ("https://s3cret@h.io/a https://s3cret@h.io/b", None),
    ('{ git = "https://jane:s3cret@github.com/x/lib", tag = "v1.0.0" }', None), ("https://jane:s3cret@h.io", None), ("https:/jane:s3cret@h.io/lib.tgz", None),
    ("patch:lib@https%3A//jane%3As3cret@h.io/lib-1.0.0.tgz#~/.yarn/patches/a.patch", "1.0.0"),
    ("patch:lib@https%3A//h.io/lib-1.0.0.tgz?token=s3cret#~/.yarn/patches/a.patch", "1.0.0"),
    ("patch:lib@file%3A/home/jane/lib%23/home/jane/lib%3A%3Ahash=4e08aa&locator=a%2540workspace%253A.#~/.yarn/patches/a.patch", None),
    ("github:jane:s3cret@x/lib#v1.0.0", "v1.0.0"), ("jane:s3cret@github.com:x/lib.git", None),
    # A key can stand in the query of an address, under any name.
    ("https://h.io/lib-1.0.0.tgz?token=s3cret", "https://h.io/lib-1.0.0.tgz"), ("https://h.io/lib.tgz?download=1", "https://h.io/lib.tgz"),
    ("https://h.io/lib-1.0.0.tgz?token=s3cret#sha512-abc", "https://h.io/lib-1.0.0.tgz#sha512-abc"),
    ("https://h.io/lib.tgz?a=1?b=s3cret&c=/home/jane", "https://h.io/lib.tgz"), ("https://h.io/lib.tgz?", "https://h.io/lib.tgz"),
    ("git+https://jane:s3cret@github.com/x/lib.git?token=s3cret#v1.2.3", "git+https://github.com/x/lib.git#v1.2.3"),
    ("git+ssh://git@github.com/x/lib.git?token=s3cret#v1.0.0", "git+ssh://git@github.com/x/lib.git#v1.0.0"),
    ("https://jane:s3cret x@h.io/lib-1.0.0.tgz?token=s3cret", "https://h.io/lib-1.0.0.tgz"), ("lib@https://h.io/lib.tgz?token=s3cret", "lib@https://h.io/lib.tgz"),
    ("https://h.io/a.tgz?t=s3cret https://h.io/b.tgz?t=s3cret#c d?e", None),
    ("https://h.io/a.tgz#u=https://h.io/b?t=s3cret", None), ("x?u=https://h.io/b?t=s3cret", None),
    ('{ url = "https://h.io/a.tgz?t=s3cret", tag = "v1?" }', None), ("['https://h.io/a.tgz?t=s3cret','b']", None), ("https://h.io/lib.tgz or 1.0 ?s3cret", "https://h.io/lib.tgz or 1.0 "),
    ("https://h.io/a.tgz?t=ab's3cret", "https://h.io/a.tgz"),
    # An absolute path, alone, behind a word, or inside a longer text.
    ("/home/jane/lib-7.0.0.tgz", "7.0.0"), ("/home/jane/lib", None), ("file:/home/jane/lib", None), ("link:/home/jane/lib", None),
    ("portal:/home/jane/lib", None), ("exec:/home/jane/make.js", None), ("file:///home/jane/lib-7.0.0.tgz", "7.0.0"),
    ("FILE:/home/jane/lib", None), ("git+file:///home/jane/lib", None), ("file:///home/jane/My Libs/lib", None),
    ("C:\\Users\\jane\\lib", None), ("file:C:/Users/jane/lib", None), ("lib @ file:///home/jane/lib", None),
    ("lib@/home/jane/lib", None), ('{ path = "/home/jane/lib" }', None), ("v1.0.0 => /home/jane/lib", None),
    ("https://jane:s3cret@h.io/a.tgz /home/jane/lib", None),
    ("//registry.npmjs.org/:_authToken=s3cret", None), ("path=/home/jane/lib", None), ("x/lib#/home/jane/lib", None), ("file:%2Fhome%2Fjane%2Flib", None), ("file:%5C%5Cnas%5CUsers%5Cjane", None), ("git+file://nas/Users/jane/lib", None),
    ("jane:s3cr3t", None), ("s3cr3t@h", None), ("s3cr3t%40h", None), ("lib?s3cr3t", None), ("\\\\nas\\Users\\jane", None), (f"4.1.0 sha256:{'0' * 64}", f"4.1.0 sha256:{'0' * 64}"),
    ("lib[x,y] @ https://jane:s3cr3t@h.io/lib-4.1.0.tgz", "lib[x,y] @ https://h.io/lib-4.1.0.tgz"),
    ("patch:lib@npm%3A1.0.0#/home/jane/app/a.patch", None), ("patch:lib@/home/jane/lib#~/a.patch", None), ("https://h.io/a.tgz,/home/jane/lib", None),
    # An `@` stands before one of the words that Composer and Gradle write there, a version or a range, and no other text.
    ("jane:s3cret@dev", None), ("https://jane:s3cret@dev", None), ("16.0.1@s3cret", None), ("^1.2@devs3cret", None), ("s3cret@dev.h.io", None), ("s3cret@dev-h.io", None), ("workspace:jane:s3cret@h.io/x", None),
    ("workspace:lib@file:/home/jane/x", None), ("lib@file:/home/jane/lib", None), ("https://h.io//jane:s3cret@x/lib", None), ("file:////home/jane/lib", None),
    ("file:./vendor/lib@4.1.0.tgz", None), ("github:x/lib#lib@next", None),
    # Everything else stays byte for byte.
    *((text, text) for text in (
        "4.5.6", "^3.1.0", ">=1.0 <2 || 3.x", " 1.0 ", "*", "latest", "==1.2.3", "v1.0.0", "dev-main as 1.0", "[1.0,2.0)", "${lib.version}",
        "file:../lib", "file:./lib-1.0.0.tgz", "file://../lib", "link:../lib", "workspace:*", "workspace:./packages/lib", "catalog:react",
        "npm:other@^9.0.0", "npm:@scope/other@^9.0.0", "jsr:@scope/lib@1", "github:x/lib#v5.0.0", "x/lib#path:/packages/lib",
        "git@github.com:x/lib.git#v1.0.0", "git+ssh://git@github.com/x/lib.git#v6.0.0", "ssh://git@h.io/x/lib.git", "svn+ssh://jane@h.io/x", "https://h.io/lib-1.0.0.tgz",
        "^1.2@dev", "2.0.*@beta", "^1.2@dev || ^2.0@RC", "@dev", "16.0.1@aar", "workspace:kit@*", "workspace:@acme/ui@^", "workspace:kit@^4.1.0", "https://h.io//lib-4.1.0.tgz",
        "file:..//lib", "https://h.io/@scope/lib-1.0.0.tgz", "https://registry.npmjs.org/@scope/lib/-/lib-1.0.0.tgz", "https://esm.sh/@me/lib", "https://[::1]:8080/lib-1.0.0.tgz",
        "https://h.io/whl/cu121/torch-2.1.0%2Bcu121-cp311-cp311-linux_x86_64.whl", "https://h.io/torch-2.1.0%2bcu121.whl", "patch:lib@npm%3A4.1.0#~/.yarn/patches/lib-npm-4.1.0-1a2b.patch",
        "patch:@me/lib@npm:^4.1.0#./a.patch", "patch:lib@4.1.0#.yarn/patches/a.patch", "file:../packages/(shared)/ui", "file:/../lib", "bzr+ssh://git@h.io/x", "github:x/lib#semver:^1::path:packages/a",
        "git+ssh://git@github.com:npm/cli.git#v1.0.27", "MyLib @ git+https://git.example.com/MyLib@refs/pull/123/head", "git+https://h.io/x/m@lib==4.1.0", "x/m#@me/lib@4.1.0", "v1.0.0 // indirect", "git+https://github.com/x/lib.git@v1.0.0", "file:~/lib", '{ path = "../lib" }')),
]


@pytest.mark.parametrize("version, written", VERSION_FORMS, ids=[version for version, _written in VERSION_FORMS])
def test_a_version_text_loses_a_login_and_an_absolute_path(version, written):
    assert mod._version_form(version, "lib") == written


# Texts of a manifest or a git remote that hold a login (<L>), a key in a query (<K>) or a folder of this machine (<H>).
HOLDERS = (
    "https://<L>@h.io/lib-1.0.0.tgz", "https://<L>@h.io:8080/x/lib.git#v1.0.0", "git+https://<L>@h.io/x/lib@v1.0.0", "lib @ https://<L>@h.io/lib-1.0.0.zip", "lib[a,b]@git+https://<L>@h.io/x/lib@refs/tags/v1",
    "ssh://<L>@h.io/x/lib.git", "git+ssh://<L>@h.io:x/lib.git#v1.0.0", "svn+ssh://<L>@h.io/lib", "github:<L>@x/lib#v1.0.0", "<L>@h.io:x/lib.git", "<L>@h.io/x/lib", "https:/<L>@h.io/lib-1.0.0.tgz",
    "//<L>@h.io/lib-1.0.0.tgz", "patch:lib@https://<L>@h.io/lib-1.0.0.tgz#~/a.patch", "npm:lib@https://<L>@h.io/lib-1.0.0.tgz", "https://h.io/a.tgz https://<L>@h.io/b.tgz", "x/lib#https://<L>@h.io/b.tgz",
    '{ git = "https://<L>@h.io/x/lib", tag = "v1.0.0" }', "https://h.io/lib-1.0.0.tgz?token=<K>", "https://h.io/x/lib.git?<K>#v1.0.0", "git@h.io:x/lib.git?token=<K>", "https://h.io/a?x=lib-1.0.0.tgz&t=<K>&ref=v1",
    "../lib?token=<K>", "patch:lib@https://h.io/lib-1.0.0.tgz?token=<K>#~/a.patch",
    "<H>/lib-1.0.0.tgz", "file:<H>/lib-1.0.0.tgz", "file://<H>/lib-1.0.0.tgz", "git+file://<H>/lib#v1.0.0", "lib @ file://<H>/lib", "patch:lib@file:<H>/lib#<H>/lib::hash=1a2b", "patch:lib@npm:1.0.0#<H>/a.patch",
    "path=<H>/lib", "x/lib#<H>/lib", '{ path = "<H>/lib" }', "v1.0.0 => <H>/lib")


def holders():
    """Each holder with a login or a key of each printable character, plain and percent-encoded, once and twice: the login
    alone, and all that stands behind the first word of the text, as Yarn writes an address."""
    texts = []
    for form, char in itertools.product(HOLDERS, string.printable):
        spelled = [f"ja{char}ne:s3{char}cret", f"s3{char}cret", f"jane:{char}s3cret{char}"]
        for login in spelled if "<L>" in form else spelled[1:2] if "<K>" in form else [""] * (char == "a"):
            if "<K>" in form and char == "#":
                continue  # it ends the query for every tool, so it cannot stand in a key
            for name in (login, quote(login, safe=""), quote(quote(login, safe=""), safe="")):
                for folder in ("/home/jane", "C:\\Users\\jane", "C:/Users/jane") if "<H>" in form else ("",):
                    text = form.replace("<L>", name).replace("<K>", name).replace("<H>", folder)
                    word, mark, rest = text.partition("@") if text.startswith(("patch:", "lib", "npm:")) else text.partition(":")
                    texts += [text, *(word + mark + quote(each, safe=safe) for safe in ("", "/", "/@?#") for each in (rest, quote(rest, safe=safe)))]
    return list(dict.fromkeys(texts))


# What is left of a login, of a key or of the folder, in any spelling. The user of an ssh address stays, when it is a plain word.
LEAK = re.compile(r"cret|s3|jane|ja.{0,5}ne|Users|home", re.I | re.S)
SSH_USER = re.compile(r"(?:(?<=ssh://)|^)[\w.-]+(?=@h\.io[:/])")


def test_no_spelling_of_a_login_a_key_or_a_folder_is_written(tmp_path):
    texts = holders()
    assert len(texts) > 40_000
    leaks = [(text, form) for text in texts for form in [mod._version_form(text, "lib")] if form and LEAK.search(SSH_USER.sub("", form))]
    assert leaks == []


def test_no_spelling_of_a_login_or_a_key_is_in_a_map_or_a_warning(tmp_path, monkeypatch):
    texts = [text for text in holders() if LEAK.search(text)]
    monkeypatch.setattr(mod, "_load_sibling", functools.cache(mod._load_sibling))
    folder = re.compile(r"/(?!/)|[a-z]:[/\\]|file:", re.I)  # a repository that is a folder keeps its path, as skf-source-root.py writes it
    leaks = []
    for text in texts:
        form, said = mod._repository_form(text, str(tmp_path))
        if LEAK.search(SSH_USER.sub("", f"{'' if folder.match(text) else form or ''} {said or ''}")):
            leaks.append((text, form, said))
    assert leaks == []


def test_a_long_version_text_takes_no_time():
    """Each rule reads a text once: a manifest's text can have any length."""
    for text in ("a" * 200_000, "a.1-" * 50_000, "://" * 60_000, "file:" * 40_000, "aa://" * 40_000, "aa://b?'" * 25_000, "aa://b?c " * 20_000, " " * 200_000 + "@", "a/" * 100_000 + "@",
                 "https://h/" + "a/" * 100_000 + "?#:", "https://h/@" + "a/" * 100_000 + ":", "x/y#" + "a&" * 100_000 + ":", "x/y#" + "::a" * 60_000 + "/", "patch:a@" + "1." * 100_000 + "@", "git@h:" + "a/" * 100_000 + "%"):
        start = time.process_time()
        assert len(mod._version_form(text, "lib") or "") <= len(text)
        assert time.process_time() - start < 5


@pytest.mark.parametrize("without, version, written", [
    ("skf-library-versions.py", "https://jane:s3cret@h.io/lib-2.3.4.tgz", None), ("skf-library-versions.py", "https://h.io/lib-2.3.4.tgz?token=s3cret", None),
    ("skf-scan-manifests.py", "https://jane:s3cret@h.io/lib-2.3.4.tgz", None), ("skf-library-versions.py", "https://h.io/lib-2.3.4.tgz", None),
    ("skf-library-versions.py", "/home/jane/lib-7.0.0.tgz", None),
    ("skf-scan-manifests.py", "/home/jane/lib-7.0.0.tgz", None),
    ("skf-library-versions.py", "^1.0.0", "^1.0.0"), ("skf-library-versions.py", "[1.0,2.0)", "[1.0,2.0)"),
])
def test_a_missing_helper_lets_no_version_text_through(tmp_path, without, version, written):
    for name in {SCRIPT.name, *HELPERS, *VERSION_HELPERS} - {without}:
        (tmp_path / name).write_bytes((SCRIPT.parent / name).read_bytes())
    bundle = _code_run_files(tmp_path, per_library_extractions=[{"library": "lib", "confidence": "T1", "version": version}], integrations=[])
    result = subprocess.run([sys.executable, str(tmp_path / SCRIPT.name), "metadata", "--bundle", str(bundle["bundle"])],
                            capture_output=True, text=True, encoding="utf-8")
    assert (result.returncode, result.stderr) == (0, "")
    assert json.loads(result.stdout)["dependencies"] == [{"name": "lib", "version": written}]


@pytest.mark.parametrize("file, text, versions", [
    ("composer.json", '{"require": {"acme/tools": "^1.2@dev", "acme/beta": "2.0.*@beta"}}', {"acme/tools": "^1.2@dev", "acme/beta": "2.0.*@beta"}),
    ("build.gradle", "dependencies {\n  implementation 'com.acme.kit:login:16.0.1@aar'\n}\n", {"com.acme.kit:login": "16.0.1@aar"}),
    ("package.json", '{"dependencies": {"kit": "workspace:kit@*", "@acme/ui": "workspace:@acme/ui@^"}}', {"kit": "workspace:kit@*", "@acme/ui": "workspace:@acme/ui@^"})])
def test_a_version_with_an_at_sign_goes_from_the_manifest_to_the_stack_as_it_is(tmp_path, file, text, versions):
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / file).write_text(text, encoding="utf-8")
    scan = subprocess.run([sys.executable, str(SCRIPT.parent / "skf-scan-manifests.py"), "scan", str(tmp_path / "app")], capture_output=True, text=True, encoding="utf-8")
    found = {dep["name"]: dep["version"] for manifest in json.loads(scan.stdout)["manifests"] for dep in manifest["deps"]}
    assert found == versions
    files = _code_run_files(tmp_path, per_library_extractions=[{"library": name, "confidence": "T1", "version": version} for name, version in found.items()], integrations=[])
    result = run("metadata", "--bundle", str(files["bundle"]))
    assert (result.returncode, result.stderr) == (0, "")
    assert {dep["name"]: dep["version"] for dep in json.loads(result.stdout)["dependencies"]} == versions


def test_no_file_of_a_stack_holds_the_login_or_the_folder_of_a_version(tmp_path):
    held = [version for version, written in VERSION_FORMS if version != written]
    libraries = [{"library": f"lib{i}", "version": version, "confidence": "T1", "file_count": 1} for i, version in enumerate(held)]
    files = _code_run_files(tmp_path, per_library_extractions=libraries, integrations=[])
    _write_json(files["records"], {"entries": []})
    bundle, out = ["--bundle", str(files["bundle"])], tmp_path / "out"
    prov = _write_json(tmp_path / "forge" / "provenance-map.json", dict(MAP, entries=[]))
    said = []
    for args in (["metadata", *bundle],
                 ["metadata", "--input", str(_write_json(tmp_path / "input.json", {
                     "mode": "code", "libraries": [dict(each, name=each["library"]) for each in libraries]}))],
                 ["references", "--mode", "code", *bundle, "--records", str(files["records"]), "--pairs", str(files["pairs"]), "--out", str(out)],
                 ["snippet", *bundle, "--pairs", str(files["pairs"]), "--stack-name", "acme-stack", "--version", "1.0.0", "--budget", "9999",
                  "--target", str(out / "context-snippet.md")],
                 ["evidence-report", *bundle, "--run-dir", str(tmp_path / "run"), "--provenance", str(prov), "--pairs", str(files["pairs"]),
                  "--target", str(out / "evidence-report.md")]):
        result = run(*args)
        assert result.returncode == 0, result.stderr
        said.append(result.stdout + result.stderr)
    written = {path.name: path.read_text(encoding="utf-8") for path in out.rglob("*") if path.is_file()}
    assert {"lib0.md", "context-snippet.md", "evidence-report.md"} <= set(written) and len(written) == len(held) + 2
    assert "**Version:** https://h.io/lib-2.3.4.tgz\n" in written["lib0.md"]
    assert "lib0@https://h.io/lib-2.3.4.tgz" in written["context-snippet.md"]
    for text in (*said, *written.values()):
        assert "s3cret" not in text and "jane" not in text


def _compose_run(tmp_path, *, skills_dir="skills", constituents=CONSTITUENTS, inventory=None, fields=COMPOSE_FIELDS,
                 extra=(), outside=False, entries=({"export_name": "render", "source_library": "react"},),
                 pair=COMPOSE_PAIR):
    """Lay out a project with a skills folder (beside the project when `outside`) and run the
    compose-mode provenance call."""
    project = tmp_path / "project"
    skills_root = (tmp_path if outside else project) / skills_dir
    for name, _version, _hash in constituents:
        (skills_root / name).mkdir(parents=True, exist_ok=True)
    records = tmp_path / "compose-entries.json"
    records.write_bytes(json.dumps({"entries": list(entries)}).encode())
    bundle = _bundle(tmp_path, pair, mode="compose", per_library_extractions=[
        {"library": name, "skill_dir": name, "version": version, "confidence": "T1"}
        for name, version, _hash in constituents])
    inventory_file = tmp_path / "stack-inventory.json"
    if inventory is None:
        inventory = {"skills": [{"name": name, "path": f"{name}/active/{name}", "metadata_hash": digest}
                                for name, _version, digest in constituents]}
    inventory_file.write_bytes(json.dumps(inventory).encode("utf-8"))
    target = tmp_path / "forge" / "provenance-map.json"
    result = run("provenance", "--records", str(records), "--bundle", str(bundle), "--inventory", str(inventory_file),
                 "--skills-root", str(skills_root), "--project-root", str(project), *extra,
                 "--input", "-", "--target", str(target), stdin=json.dumps(fields))
    return result, target


def test_compose_mode_writes_the_constituents_from_the_inventory(tmp_path):
    """Step 5b determinism-3: the helper, not the model, builds integrations[] and constituents[], each
    metadata_hash copied from step 4's inventory and each skill_path relative to the project root."""
    result, target = _compose_run(tmp_path)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {"target": str(target), "entry_count": 1, "integration_count": 1,
                                         "constituent_count": 2}
    written = json.loads(target.read_bytes().decode("utf-8"))
    assert list(written) == [*COMPOSE_FIELDS, "entries", "integrations", "constituents"]
    # The model writes the cited fields; the helper adds the constituent's tier and the method.
    assert written["entries"] == [{"export_name": "render", "source_library": "react", "confidence": "T1",
                                   "extraction_method": "compose-from-skill", "signature_source": "T1"}]
    assert written["integrations"] == [{"libraries": ["react", "express"], "pattern_type": "adapter",
                                        "detection_method": "architecture_co_mention", "co_import_files": [],
                                        "confidence": "T1"}]
    assert written["constituents"] == [
        {"skill_name": name, "skill_path": f"skills/{name}/", "version": version,
         "composed_at": "2026-10-03T08:00:00Z", "metadata_hash": digest}
        for name, version, digest in CONSTITUENTS]


def test_each_compose_entry_takes_its_constituents_tier():
    """Step 5b review: the helper reads the tiers from the bundle, so no step copies a constituent's
    tier into each entry by hand, and a label the model wrote is replaced, in its place."""
    bundle = {"per_library_extractions": [{"library": "react", "confidence": "t1-low"},
                                          {"library": "zod", "confidence": "T3"}]}
    entries = [{"export_name": "render", "source_library": "react", "confidence": "T1",
                "extraction_method": "ast_bridge", "signature_source": "T1", "source_line": 4},
               {"export_name": "parse", "source_library": "zod"}]
    assert mod.compose_entries(bundle, entries) == [
        {"export_name": "render", "source_library": "react", "confidence": "T1-low",
         "extraction_method": "compose-from-skill", "signature_source": "T1-low", "source_line": 4},
        {"export_name": "parse", "source_library": "zod", "confidence": "T3",
         "extraction_method": "compose-from-skill", "signature_source": "T3"}]
    assert entries[1] == {"export_name": "parse", "source_library": "zod"}, "the records are not changed in place"


@pytest.mark.parametrize("entries, bundle, needle", [
    pytest.param([{"export_name": "x", "source_library": "vue"}], [{"library": "react", "confidence": "T1"}],
                 "entries[0].source_library 'vue' is not a library", id="unknown-library"),
    pytest.param([{"export_name": "x"}], [{"library": "react", "confidence": "T1"}],
                 "entries[0].source_library None", id="no-library"),
    pytest.param([{"export_name": "x", "source_library": "react"}], [{"library": "react", "confidence": "Deep"}],
                 "per_library_extractions[0].confidence", id="constituent-without-a-tier"),
])
def test_a_compose_entry_without_a_constituent_tier_is_refused(entries, bundle, needle):
    with pytest.raises(mod.InputError, match=re.escape(needle)):
        mod.compose_entries({"per_library_extractions": bundle}, entries)


def test_a_skill_path_follows_a_non_default_skills_folder(tmp_path):
    result, target = _compose_run(tmp_path, skills_dir="agent-skills/generated")
    assert result.returncode == 0, result.stderr
    paths = [c["skill_path"] for c in json.loads(target.read_bytes().decode("utf-8"))["constituents"]]
    assert paths == ["agent-skills/generated/react/", "agent-skills/generated/express/"]


def test_a_skills_folder_outside_the_project_root_stays_relative(tmp_path):
    result, target = _compose_run(tmp_path, skills_dir="shared-skills", outside=True)
    assert result.returncode == 0, result.stderr
    paths = [c["skill_path"] for c in json.loads(target.read_bytes().decode("utf-8"))["constituents"]]
    assert paths == ["../shared-skills/react/", "../shared-skills/express/"]


def test_a_compose_bundle_ignores_its_pairs_co_import_files(tmp_path):
    stale = [{"path": "typed/by/hand.py", "line_a": 1, "line_b": 2}]
    [pair] = mod.bundle_integrations({"mode": "compose", "integrations": [dict(COMPOSE_PAIR, co_import_files=stale)]})
    assert pair["co_import_files"] == []


def test_the_constituents_keep_the_place_the_input_gives_them():
    fields = dict(COMPOSE_FIELDS, constituents=None, integrations=None)
    assert list(mod.provenance_map(fields, [], [], [])) == [*COMPOSE_FIELDS, "constituents", "entries",
                                                           "integrations"]


@pytest.mark.parametrize("change, needle", [
    pytest.param({"fields": dict(COMPOSE_FIELDS, generated_at=None)}, "generated_at", id="no-generated-at"),
    pytest.param({"inventory": {"skills": [{"name": "react", "metadata_hash": "sha256:" + "a" * 64}]}},
                 "holds no metadata_hash for 'express'", id="skill-not-in-inventory"),
    pytest.param({"inventory": {"skills": [{"name": "react", "metadata_hash": None},
                                           {"name": "express", "metadata_hash": "sha256:" + "b" * 64}]}},
                 "holds no metadata_hash for 'react'", id="null-hash"),
    pytest.param({"inventory": []}, "`skills` array", id="inventory-not-an-object"),
    pytest.param({"constituents": (("react", 18, "sha256:a"),)}, "version must be a string or null",
                 id="version-not-a-string"),
    pytest.param({"extra": ("--pairs", "pair-intersect.json")}, "--pairs is for a code-mode bundle",
                 id="pairs-in-compose-mode"),
    pytest.param({"entries": ({"export_name": "render", "source_library": "vue"},)},
                 "entries[0].source_library 'vue' is not a library", id="entry-of-no-constituent"),
])
def test_compose_mode_writes_nothing_on_a_bad_input(change, needle, tmp_path):
    result, target = _compose_run(tmp_path, **change)
    assert (result.returncode, result.stdout) == (2, "")
    assert needle in result.stderr and len(result.stderr.strip().splitlines()) == 1, result.stderr
    assert not target.exists()


def test_a_constituent_folder_missing_under_the_skills_root_is_refused(tmp_path):
    """A wrongly bound --skills-root fails before a skill_path the audit cannot resolve is written."""
    bundle = {"per_library_extractions": [{"library": "react", "skill_dir": "react", "version": "18.2.0"}]}
    with pytest.raises(mod.InputError, match="no skill folder 'react' under --skills-root"):
        mod.compose_constituents(bundle, {"react": "sha256:a"}, str(tmp_path / "skills"), str(tmp_path),
                                 "2026-10-03T08:00:00Z")


@pytest.mark.parametrize("skill_dir", ["..", "nested/react", "nested\\react"], ids=["parent", "slash", "backslash"])
def test_a_skill_dir_that_is_not_a_folder_name_is_refused(skill_dir, tmp_path):
    bundle = {"per_library_extractions": [{"library": "react", "skill_dir": skill_dir, "version": "1.0.0"}]}
    with pytest.raises(mod.InputError, match="must be a folder name"):
        mod.compose_constituents(bundle, {skill_dir: "sha256:a"}, str(tmp_path), str(tmp_path), "2026-10-03")


@pytest.mark.parametrize("missing", ["--inventory", "--skills-root", "--project-root"])
def test_a_compose_bundle_needs_its_three_flags(missing, tmp_path):
    records = tmp_path / "compose-entries.json"
    records.write_bytes(b'{"entries": []}')
    flags = {"--inventory": "stack-inventory.json", "--skills-root": "skills", "--project-root": "."}
    del flags[missing]
    target = tmp_path / "provenance-map.json"
    result = run("provenance", "--records", str(records), "--bundle", str(_bundle(tmp_path, mode="compose")),
                 *[item for pair in flags.items() for item in pair], "--input", "-", "--target", str(target),
                 stdin=json.dumps(COMPOSE_FIELDS))
    assert (result.returncode, result.stdout) == (2, "")
    assert f"a compose-mode bundle needs {missing}" in result.stderr
    assert not target.exists()


def test_a_code_bundle_needs_pairs_and_refuses_the_compose_flags(tmp_path):
    records = tmp_path / "export-records.json"
    records.write_bytes(b'{"entries": []}')
    target = tmp_path / "provenance-map.json"
    base = ("provenance", "--records", str(records), "--bundle", str(_bundle(tmp_path)))
    tail = ("--input", "-", "--target", str(target))
    result = run(*base, *tail, stdin=json.dumps(MAP_FIELDS))
    assert result.returncode == 2 and "a code-mode bundle needs --pairs" in result.stderr
    result = run(*base, "--pairs", str(_pairs(tmp_path)), "--inventory", "inv.json", *tail,
                 stdin=json.dumps(MAP_FIELDS))
    assert result.returncode == 2 and "--inventory is for a compose-mode bundle" in result.stderr
    assert not target.exists()


# --------------------------------------------------------------------------
# combine_pair_tier
# --------------------------------------------------------------------------


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("a, b, tier", SIX_CASES, ids=[f"{a}+{b}" for a, b, _ in SIX_CASES])
def test_a_pair_takes_the_weaker_tier_in_both_modes(a, b, tier, mode):
    assert mod.combine_pair_tier(a, b, mode) == tier
    assert mod.combine_pair_tier(b, a, mode) == tier


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("other", ["T1", "T1-low", "T2", "T3"])
def test_a_t3_member_makes_the_pair_t3(other, mode):
    assert mod.combine_pair_tier(other, "T3", mode) == "T3"
    assert mod.combine_pair_tier("T3", other, mode) == "T3"


def test_both_modes_take_one_rule():
    for a, b in itertools.product(mod.TIERS, repeat=2):
        assert mod.combine_pair_tier(a, b, "code") == mod.combine_pair_tier(a, b, "compose")


def test_the_pair_tier_never_outranks_either_member():
    for a, b in itertools.product(mod.TIERS, repeat=2):
        tier = mod.combine_pair_tier(a, b, "code")
        assert tier in (a, b)
        assert mod.TIERS.index(tier) >= max(mod.TIERS.index(a), mod.TIERS.index(b))


def test_tokens_compare_case_insensitively():
    assert mod.combine_pair_tier("t1", "T1-LOW", "Compose") == "T1-low"


@pytest.mark.parametrize("a, b, mode", [
    ("T4", "T1", "code"),
    ("T1", None, "code"),
    ("Deep", "T1", "compose"),
    ("T1", "T1", "stack"),
    ("T1", "T1", None),
])
def test_an_unknown_tier_or_mode_is_an_input_error(a, b, mode):
    with pytest.raises(ValueError):
        mod.combine_pair_tier(a, b, mode)


# --------------------------------------------------------------------------
# dominant_tier
# --------------------------------------------------------------------------


@pytest.mark.parametrize("distribution, tier", [
    ({"t1": 3, "t1_low": 1, "t2": 0, "t3": 0}, "T1"),
    ({"t1": 1, "t1_low": 3, "t2": 0, "t3": 0}, "T1-low"),
    ({"t1": 0, "t1_low": 0, "t2": 2, "t3": 1}, "T2"),
    ({"t1": 0, "t1_low": 0, "t2": 0, "t3": 5}, "T3"),
])
def test_the_largest_bin_is_the_dominant_tier(distribution, tier):
    assert mod.dominant_tier(distribution) == tier


@pytest.mark.parametrize("distribution, tier", [
    ({"t1": 2, "t1_low": 2, "t2": 0, "t3": 0}, "T1-low"),
    ({"t1": 0, "t1_low": 2, "t2": 2, "t3": 0}, "T2"),
    ({"t1": 1, "t1_low": 0, "t2": 0, "t3": 1}, "T3"),
    ({"t1": 1, "t1_low": 1, "t2": 1, "t3": 0}, "T2"),
])
def test_a_tie_goes_to_the_weaker_tier(distribution, tier):
    assert mod.dominant_tier(distribution) == tier


@pytest.mark.parametrize("distribution", [None, {}, [], "T1", {"t1": 0, "t1_low": 0, "t2": 0, "t3": 0}],
                         ids=["none", "empty", "list", "string", "all-zero"])
def test_no_library_reads_t1_low(distribution):
    assert mod.dominant_tier(distribution) == "T1-low"


def _top_level_node(path: Path, name: str) -> str:
    """ast.dump of the top-level def or assignment named `name` (comments ignored)."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return ast.dump(node)
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            return ast.dump(node)
    raise AssertionError(f"{name} not found at the top level of {path.name}")


@pytest.mark.parametrize("name", ["_bin_count", "dominant_tier", "_DISTRIBUTION_BINS", "_NO_EVIDENCE_TIER"])
def test_the_dominant_tier_is_a_copy_of_the_enumerate_helper(name):
    """A constituent's evidence_tier and a stack's confidence_tier follow one rule."""
    assert _top_level_node(SCRIPT, name) == _top_level_node(ENUMERATE, name), (
        f"{name} in skf-render-stack-metadata.py differs from skf-enumerate-stack-skills.py; keep the copies identical")
    text = SCRIPT.read_text(encoding="utf-8")
    assert "Keep identical to _bin_count and dominant_tier in skf-enumerate-stack-skills.py" in text
    assert "tests/bmod-skf/test_skf_render_stack_metadata.py pins the copies" in text


def test_the_enumerate_helper_keeps_the_same_authorities():
    """A constituent's source_authority outside these enumerates as null (community): the two lists stay one."""
    assert enumerate_mod._AUTHORITIES == mod.AUTHORITIES


def test_the_copies_agree_on_every_small_distribution():
    odd = [True, "9", -1, None, float("nan"), float("inf"), 2.5]
    for values in itertools.product([0, 1, 2, 3], repeat=4):
        distribution = dict(zip(("t1", "t1_low", "t2", "t3"), values))
        assert mod.dominant_tier(distribution) == enumerate_mod.dominant_tier(distribution), distribution
    for value in odd:
        distribution = {"t1": value, "t1_low": 1}
        assert mod.dominant_tier(distribution) == enumerate_mod.dominant_tier(distribution), distribution


# --------------------------------------------------------------------------
# metadata
# --------------------------------------------------------------------------


def _metadata(data: dict) -> dict:
    return mod.stack_metadata(*mod.parse_stack(data))


@pytest.mark.parametrize("tiers", [
    ["T1"],
    ["T1", "T1-low", "T2"],
    ["T3", "T3", "T1-low", "T1", "T2", "T2"],
    [],
], ids=["one", "three", "six", "none"])
def test_the_distribution_counts_each_library_once(tiers):
    """#528: the bins sum to library_count, whatever the stack holds."""
    out = _metadata(stack([(f"lib{i}", tier, None) for i, tier in enumerate(tiers)]))
    assert out["library_count"] == len(tiers)
    assert sum(out["confidence_distribution"].values()) == out["library_count"]
    assert list(out["confidence_distribution"]) == ["t1", "t1_low", "t2", "t3"]
    assert out["confidence_tier"] == mod.dominant_tier(out["confidence_distribution"])


def test_the_projection_keeps_the_order_given():
    data = stack(
        [("react", "T1", "community"), ("express", "T1-low", "official"), ("zod", "T2", None)],
        [("react", "express"), ("zod", "react")],
    )
    out = _metadata(data)
    assert out == {
        "mode": "compose",
        "library_count": 3,
        "integration_count": 2,
        "libraries": ["react", "express", "zod"],
        "integration_pairs": [["react", "express"], ["zod", "react"]],
        "confidence_distribution": {"t1": 1, "t1_low": 1, "t2": 1, "t3": 0},
        "confidence_tier": "T2",
        "source_authority": "community",
        "dependencies": [
            {"name": "react", "version": None},
            {"name": "express", "version": None},
            {"name": "zod", "version": None},
        ],
        "integrations": [
            {"a": "react", "b": "express", "tier": "T1-low"},
            {"a": "zod", "b": "react", "tier": "T2"},
        ],
        "hubs": [],
        "library_order": ["react", "express", "zod"],
    }


def _versioned_bundle(tmp_path, versions) -> Path:
    """A compose-mode extraction bundle whose constituents carry the (name, version) given."""
    entries = [{"library": name, "skill_dir": name, "version": version, "confidence": "T1"}
               for name, version in versions]
    path = tmp_path / "extraction-bundle.json"
    path.write_bytes(json.dumps({"mode": "compose", "per_library_extractions": entries,
                                 "integrations": []}).encode("utf-8"))
    return path


def test_dependencies_name_each_constituent_and_its_version_in_library_order(tmp_path):
    """hc dependencies: metadata.json `dependencies` holds one {name, version} per library, in the bundle's
    order, so every compose run writes the one shape the stack metadata contract shows."""
    bundle = _versioned_bundle(tmp_path, [("zod", "3.0.1"), ("react", "1.2.0")])
    result = run("metadata", "--bundle", str(bundle))
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout)
    assert out["dependencies"] == [{"name": "zod", "version": "3.0.1"}, {"name": "react", "version": "1.2.0"}]
    assert [d["name"] for d in out["dependencies"]] == out["libraries"]


@pytest.mark.parametrize("version", [None, "", "   ", 7, ["1.0"]], ids=["null", "empty", "blank", "number", "list"])
def test_a_library_with_no_version_string_depends_on_a_null_version(tmp_path, version):
    bundle = _versioned_bundle(tmp_path, [("zod", version), ("react", " 1.2.0 ")])
    result = run("metadata", "--bundle", str(bundle))
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["dependencies"] == [
        {"name": "zod", "version": None}, {"name": "react", "version": "1.2.0"}]


def test_the_contract_writes_dependencies_verbatim_in_their_element_shape():
    """hc dependencies: the stack metadata contract lists `dependencies` among the fields step 7 section 6 writes
    verbatim from the helper, and shows the element shape."""
    contract = (SCRIPTS.parents[2] / "skills" / "skf-create-stack-skill" / "assets" / "metadata-contract.md").read_text(
        encoding="utf-8")
    shape = json.loads(contract.split("```json\n", 1)[1].split("```", 1)[0])
    assert shape["dependencies"] == [{"name": "lib1", "version": "{version-or-null}"}]
    assert ("`confidence_tier`, `source_authority` and `dependencies` verbatim from "
            "`skf-render-stack-metadata.py`") in contract
    assert 'one `{"name", "version"}` per library, in `libraries` order' in contract


def _code_stack(libraries, pairs) -> dict:
    """A code-mode --input stack: (name, tier, file_count) libraries, a None count left out."""
    return {"mode": "code",
            "libraries": [dict({"name": name, "confidence": tier}, **({} if count is None else {"file_count": count}))
                          for name, tier, count in libraries],
            "integrations": [{"a": a, "b": b} for a, b in pairs]}


# The matrix's code-mode stack: react has three partners, express and zod two each.
HUB_LIBRARIES = [("react", "T1", 12), ("express", "T1-low", 9), ("zod", "T1", 3), ("axios", "T1-low", 5),
                 ("prisma", "T1", 1)]
HUB_PAIRS = [("react", "express"), ("react", "zod"), ("react", "axios"), ("express", "zod")]


def test_the_hubs_and_the_library_order_come_from_the_pairs():
    """#1154 determinism-2: no step counts partners or sorts libraries by hand."""
    out = _metadata(_code_stack(HUB_LIBRARIES, HUB_PAIRS))
    # Degree first (react 3; express and zod 2, express importing more files; axios 1; prisma 0).
    assert out["library_order"] == ["react", "express", "zod", "axios", "prisma"]
    assert out["hubs"] == [{"library": "react", "partners": ["axios", "express", "zod"]}]


def test_every_library_of_three_partners_is_a_hub_in_library_order():
    pairs = [*HUB_PAIRS, ("express", "axios"), ("zod", "prisma")]
    out = _metadata(_code_stack(HUB_LIBRARIES, pairs))
    # react, express and zod have three partners: the file count orders them.
    assert out["library_order"] == ["react", "express", "zod", "axios", "prisma"]
    assert out["hubs"] == [{"library": "react", "partners": ["axios", "express", "zod"]},
                           {"library": "express", "partners": ["axios", "react", "zod"]},
                           {"library": "zod", "partners": ["express", "prisma", "react"]}]


def test_a_compose_degree_tie_goes_to_the_stronger_tier_then_the_name():
    data = stack([("b", "T1-low", None), ("a", "T2", None), ("c", "T1-low", None)])
    assert _metadata(data)["library_order"] == ["b", "c", "a"]
    # A file_count never orders a compose-mode stack.
    data["libraries"][1]["file_count"] = 99
    assert _metadata(data)["library_order"] == ["b", "c", "a"]


def test_a_code_library_without_a_file_count_counts_0():
    out = _metadata(_code_stack([("b", "T1", None), ("a", "T3", 0), ("c", "T1", 2)], []))
    # Tier never orders a code-mode stack; a missing count ties with 0 and the name breaks it.
    assert out["library_order"] == ["c", "a", "b"]


def test_the_name_breaks_a_tie_case_folded_then_as_written():
    out = _metadata(stack([("b", "T1", None), ("B", "T1", None), ("a", "T1", None), ("A", "T1", None)],
                          [("b", "B"), ("b", "a"), ("b", "A"), ("B", "a"), ("B", "A"), ("a", "A")]))
    assert out["library_order"] == ["A", "a", "B", "b"]
    assert [hub["library"] for hub in out["hubs"]] == ["A", "a", "B", "b"]
    assert out["hubs"][0]["partners"] == ["a", "B", "b"]


@pytest.mark.parametrize("count", [-1, 1.5, "3", True, None, [3]],
                         ids=["negative", "fraction", "string", "bool", "null", "list"])
def test_a_file_count_that_is_not_a_whole_number_is_refused(count):
    data = {"mode": "code", "libraries": [{"name": "react", "confidence": "T1", "file_count": count}]}
    with pytest.raises(mod.InputError, match=re.escape("libraries[0].file_count must be a whole number")):
        mod.parse_stack(data)


@pytest.mark.parametrize("authorities, expected", [
    (["community", "internal"], "internal"),
    (["internal", "community"], "internal"),
    (["official", "community"], "community"),
    (["official", "official"], "official"),
    (["official", "internal", "community"], "internal"),
    (["official", None], "community"),
    (["internal", None], "internal"),
    ([None, None], "community"),
], ids=["community-internal", "internal-community", "official-community", "official", "all-three",
        "official-unrecorded", "internal-unrecorded", "none-recorded"])
def test_source_authority_is_the_lowest(authorities, expected):
    """internal ranks lowest: a community and an internal library give internal.

    A library that records no authority counts as community, so a constituent
    without one never lifts a stack to official.
    """
    libraries = [(f"lib{i}", "T1", authority) for i, authority in enumerate(authorities)]
    assert _metadata(stack(libraries))["source_authority"] == expected


def test_a_stack_with_no_library_records_community():
    assert mod.lowest_authority([]) == "community"


def test_a_code_mode_stack_records_community():
    out = _metadata(stack([("react", "T1", None), ("express", "T1-low", None)], mode="code"))
    assert out["source_authority"] == "community"
    assert out["mode"] == "code"


def test_the_metadata_pairs_have_the_pair_tiers():
    data = stack([("a", "T1", None), ("b", "T3", None), ("c", "T1", None)], [("a", "b"), ("a", "c")], mode="code")
    mode, libraries, pairs = mod.parse_stack(data)
    assert _metadata(data)["integrations"] == mod.pair_tiers(mode, libraries, pairs) == [
        {"a": "a", "b": "b", "tier": "T3"},
        {"a": "a", "b": "c", "tier": "T1"},
    ]


def test_tokens_are_printed_in_their_canonical_spelling():
    out = _metadata({"mode": "CODE", "libraries": [
        {"name": "a", "confidence": "t1-low", "source_authority": "Internal"},
        {"name": "b", "confidence": " T1 "},
    ]})
    assert (out["mode"], out["confidence_tier"], out["source_authority"]) == ("code", "T1-low", "internal")


@pytest.mark.parametrize("data, needle", [
    ([], "must be a JSON object"),
    ({"libraries": []}, "mode"),
    ({"mode": "compose"}, "`libraries`"),
    ({"mode": "compose", "libraries": ["react"]}, "libraries[0] must be an object"),
    ({"mode": "compose", "libraries": [{"name": "", "confidence": "T1"}]}, "libraries[0].name"),
    ({"mode": "compose", "libraries": [{"name": "a", "confidence": "Deep"}]}, "libraries[0].confidence"),
    ({"mode": "compose", "libraries": [{"name": "a", "confidence": "T1", "source_authority": "vendor"}]},
     "libraries[0].source_authority"),
    ({"mode": "compose", "libraries": [{"name": "a", "confidence": "T1"}, {"name": "a", "confidence": "T2"}]},
     "listed twice"),
    ({"mode": "compose", "libraries": [{"name": "a", "confidence": "T1"}], "integrations": {"a": "a"}},
     "`integrations`"),
    ({"mode": "compose", "libraries": [{"name": "a", "confidence": "T1"}], "integrations": [["a", "b"]]},
     "integrations[0] must be an object"),
    ({"mode": "compose", "libraries": [{"name": "a", "confidence": "T1"}], "integrations": [{"a": "a", "b": "z"}]},
     "integrations[0].b 'z' is not one of the libraries"),
    ({"mode": "compose", "libraries": [{"name": "a", "confidence": "T1"}], "integrations": [{"a": ["a"], "b": "a"}]},
     "integrations[0].a ['a'] is not one of the libraries"),
    ({"mode": "compose", "libraries": [{"name": "a", "confidence": "T1"}], "integrations": [{"a": "a", "b": "a"}]},
     "with itself"),
    ({"mode": "compose", "libraries": [{"name": "a", "confidence": "T1"}, {"name": "b", "confidence": "T1"}],
      "integrations": [{"a": "a", "b": "b"}, {"a": "b", "b": "a"}]}, "listed twice"),
], ids=["not-an-object", "no-mode", "no-libraries", "library-not-an-object", "empty-name", "forge-tier",
        "unknown-authority", "duplicate-library", "integrations-not-a-list", "pair-not-an-object",
        "unknown-pair-member", "unhashable-pair-member", "self-pair", "duplicate-pair"])
def test_a_malformed_input_is_refused(data, needle):
    with pytest.raises(ValueError) as caught:
        mod.parse_stack(data)
    assert needle in str(caught.value)


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def test_pair_tiers_reads_stdin():
    data = stack([("react", "T1", None), ("express", "T2", None)], [("react", "express")])
    result = run("pair-tiers", "--input", "-", stdin=json.dumps(data))
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {
        "mode": "compose", "integrations": [{"a": "react", "b": "express", "tier": "T2"}],
    }


def _stack_bundle(tmp_path, mode: str, *, pairs_in_bundle: bool = True) -> tuple[Path, dict, list[dict]]:
    """An extraction bundle and the --input stack that holds the same data, with the pairs."""
    libraries = [("react", "T1", "official", 12), ("express", "T1-low", "internal", 9), ("zod", "T1", None, 3),
                 ("axios", "T2", "community", 5), ("prisma", "T3", None, None)]
    pairs = [{"a": a, "b": b} for a, b in HUB_PAIRS]
    entries = []
    for name, tier, authority, count in libraries:
        entry = {"library": name, "status": "success", "version": "1.0.0", "confidence": tier,
                 "usage_patterns": ["src/app.ts:1"], "warnings": []}
        if authority is not None:
            entry["source_authority"] = authority
        if count is not None:
            entry["file_count"] = count
        entries.append(entry)
    # The bundle's pairs hold what step 5 writes beside a and b, which the stack form leaves out.
    integrations = [dict(pair, type="adapter", tier="T1", qualifier="q") for pair in pairs] if pairs_in_bundle else []
    path = tmp_path / "extraction-bundle.json"
    path.write_bytes(json.dumps({"mode": mode, "scope": [name for name, *_ in libraries],
                                 "per_library_extractions": entries, "failed": [], "integrations": integrations,
                                 "cross_cutting": []}).encode("utf-8"))
    stack_input = {"mode": mode, "libraries": [
        dict({"name": name, "confidence": tier, "version": "1.0.0"},
             **({"source_authority": authority} if authority else {}),
             **({"file_count": count} if count is not None else {}))
        for name, tier, authority, count in libraries], "integrations": pairs}
    return path, stack_input, pairs


@pytest.mark.parametrize("mode", MODES)
def test_the_bundle_form_prints_what_the_input_form_prints(mode, tmp_path):
    """#1154 determinism-8: the stages pass {bundleFile} instead of re-typing it into a payload."""
    bundle, stack_input, pairs = _stack_bundle(tmp_path, mode)
    from_input = run("metadata", "--input", "-", stdin=json.dumps(stack_input))
    from_bundle = run("metadata", "--bundle", str(bundle))
    assert from_input.returncode == from_bundle.returncode == 0, from_input.stderr + from_bundle.stderr
    assert from_bundle.stdout == from_input.stdout
    out = json.loads(from_bundle.stdout)
    assert out["source_authority"] == "internal" and out["hubs"] == [
        {"library": "react", "partners": ["axios", "express", "zod"]}]
    expected = run("pair-tiers", "--input", "-", stdin=json.dumps(stack_input))
    assert expected.returncode == 0, expected.stderr
    if mode == "code":
        # Step 5 tiers a code-mode pair before it writes it: the pairs come from --pairs.
        bundle, _stack, _pairs = _stack_bundle(tmp_path, mode, pairs_in_bundle=False)
        tiers = run("pair-tiers", "--bundle", str(bundle), "--pairs", "-", stdin=json.dumps(pairs))
    else:
        tiers = run("pair-tiers", "--bundle", str(bundle))
    assert tiers.returncode == 0, tiers.stderr
    assert tiers.stdout == expected.stdout


def test_a_code_bundle_reads_its_pairs_from_a_file(tmp_path):
    bundle, stack_input, pairs = _stack_bundle(tmp_path, "code", pairs_in_bundle=False)
    pairs_file = tmp_path / "pairs.json"
    pairs_file.write_bytes(json.dumps([dict(pair, intersection_count=2) for pair in pairs]).encode("utf-8"))
    result = run("pair-tiers", "--bundle", str(bundle), "--pairs", str(pairs_file))
    assert result.returncode == 0, result.stderr
    assert result.stdout == run("pair-tiers", "--input", "-", stdin=json.dumps(stack_input)).stdout


@pytest.mark.parametrize("mode, args, stdin, needle", [
    ("code", ("pair-tiers", "--bundle", "{bundle}"), None, "a code-mode bundle needs --pairs"),
    ("compose", ("pair-tiers", "--bundle", "{bundle}", "--pairs", "-"), "[]", "--pairs is for a code-mode bundle"),
    ("code", ("pair-tiers", "--input", "-", "--pairs", "-"), "{}", "--pairs goes with --bundle"),
    ("code", ("pair-tiers", "--input", "-", "--bundle", "{bundle}"), "{}", "not allowed with argument"),
    ("code", ("metadata", "--input", "-", "--bundle", "{bundle}"), "{}", "not allowed with argument"),
    ("code", ("metadata", "--bundle", "-"), "{}", "metadata reads --bundle from a file, not stdin"),
    ("code", ("pair-tiers", "--bundle", "-", "--pairs", "{pairs}"), "{}", "pair-tiers reads --bundle from a file"),
    ("code", ("metadata", "--bundle", "{bundle}", "--pairs", "-"), "[]", "unrecognized arguments: --pairs"),
], ids=["code-without-pairs", "compose-with-pairs", "pairs-with-input", "pair-tiers-bundle-and-input",
        "metadata-bundle-and-input", "metadata-bundle-stdin", "pair-tiers-bundle-stdin", "metadata-pairs"])
def test_a_flag_used_with_the_wrong_source_exits_2(mode, args, stdin, needle, tmp_path):
    bundle, _stack, pairs = _stack_bundle(tmp_path, mode, pairs_in_bundle=False)
    pairs_file = tmp_path / "pairs.json"
    pairs_file.write_bytes(json.dumps(pairs).encode("utf-8"))
    argv = [arg.replace("{bundle}", str(bundle)).replace("{pairs}", str(pairs_file)) for arg in args]
    result = subprocess.run([sys.executable, str(SCRIPT), *argv], input=stdin, capture_output=True, text=True,
                            cwd=tmp_path)
    assert (result.returncode, result.stdout) == (2, ""), result.stderr
    assert needle in result.stderr, result.stderr


@pytest.mark.parametrize("change, pairs, needle", [
    ({"per_library_extractions": None}, None, "the bundle's `per_library_extractions` must be an array"),
    ({"per_library_extractions": [{"library": "react", "confidence": "Deep"}]}, None,
     "the bundle's per_library_extractions[0].confidence"),
    ({"per_library_extractions": [{"name": "react", "confidence": "T1"}]}, None,
     "the bundle's per_library_extractions[0].library must be a non-empty string"),
    ({"per_library_extractions": [{"library": "react", "confidence": "T1", "file_count": "12"}]}, None,
     "the bundle's per_library_extractions[0].file_count must be a whole number"),
    ({"per_library_extractions": [{"library": "react", "confidence": "T1", "source_authority": "vendor"}]}, None,
     "the bundle's per_library_extractions[0].source_authority"),
    ({"integrations": [{"a": "react", "b": "vue"}]}, None, "the bundle's integrations[0].b 'vue' is not one of"),
    ({"integrations": {"a": "react"}}, None, "the bundle's `integrations` must be an array"),
    ({"mode": "both"}, None, "the bundle's mode"),
    ({}, [{"a": "react", "b": "vue"}], "--pairs[0].b 'vue' is not one of the libraries"),
    ({}, {"a": "react"}, "`--pairs` must be an array of {a, b} objects"),
    ({"per_library_extractions": [{"library": "react", "confidence": "T1"}] * 2}, None,
     "the bundle's per_library_extractions[1].library: library 'react' is listed twice"),
    ({"per_library_extractions": [{"library": "react", "confidence": "T1"}, {"library": "zod", "confidence": "T1"}],
      "integrations": [{"a": "react", "b": "zod"}, {"a": "zod", "b": "react"}]}, None,
     "the bundle's integrations[1]: the pair 'zod' + 'react' is listed twice"),
    ({"per_library_extractions": [{"library": "react", "confidence": "T1"}, {"library": "zod", "confidence": "T1"}]},
     [{"a": "react", "b": "zod"}, {"a": "zod", "b": "react"}],
     "--pairs[1]: the pair 'zod' + 'react' is listed twice"),
], ids=["no-entries", "bad-tier", "no-library", "bad-file-count", "bad-authority", "unknown-pair-member",
        "integrations-not-a-list", "bad-mode", "unknown-pairs-member", "pairs-not-a-list", "library-twice",
        "pair-twice", "pairs-pair-twice"])
def test_a_bundle_error_names_the_bundle_field(change, pairs, needle, tmp_path):
    bundle = tmp_path / "extraction-bundle.json"
    data = {"mode": "code" if pairs is not None else "compose",
            "per_library_extractions": [{"library": "react", "confidence": "T1"}], "integrations": [], **change}
    bundle.write_bytes(json.dumps(data).encode("utf-8"))
    args = ("pair-tiers", "--bundle", str(bundle), *(("--pairs", "-") if pairs is not None else ()))
    result = run(*args, stdin=json.dumps(pairs))
    assert (result.returncode, result.stdout) == (2, ""), result.stderr
    assert needle in result.stderr and len(result.stderr.strip().splitlines()) == 1, result.stderr
    if pairs is None:
        assert run("metadata", "--bundle", str(bundle)).stderr == result.stderr


def test_a_bundle_that_is_not_json_is_named(tmp_path):
    """pair-tiers reads two inputs on a code bundle: a JSON error names the one it could not parse."""
    bundle = tmp_path / "extraction-bundle.json"
    bundle.write_bytes(b"{not json")
    result = run("pair-tiers", "--bundle", str(bundle), "--pairs", "-", stdin="[]")
    assert (result.returncode, result.stdout) == (2, ""), result.stderr
    assert f"the input {bundle} is not valid JSON" in result.stderr, result.stderr
    bundle.write_bytes(json.dumps({"mode": "code", "per_library_extractions": []}).encode("utf-8"))
    result = run("pair-tiers", "--bundle", str(bundle), "--pairs", "-", stdin="{not json")
    assert (result.returncode, result.stdout) == (2, ""), result.stderr
    assert "the input - is not valid JSON" in result.stderr, result.stderr


def test_metadata_reads_a_file(tmp_path):
    path = tmp_path / "stack.json"
    path.write_bytes(json.dumps(stack([("café", "T3", "internal")]), ensure_ascii=False).encode("utf-8"))
    result = run("metadata", "--input", str(path))
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout)
    assert out["libraries"] == ["café"]
    assert (out["confidence_tier"], out["source_authority"]) == ("T3", "internal")
    assert result.stdout.isascii(), "non-ASCII names are escaped for a Windows console"


def test_stdin_is_read_as_utf8_under_a_cp1252_console():
    """A Windows pipe hands stdin over as cp1252: `--input -` still reads the UTF-8 a step pipes."""
    data = stack([("café", "T1", None), ("ŝkf", "T2", None)], [("café", "ŝkf")])
    env = {**os.environ, "PYTHONIOENCODING": "cp1252"}
    result = subprocess.run([sys.executable, str(SCRIPT), "metadata", "--input", "-"],
                            input=json.dumps(data, ensure_ascii=False).encode("utf-8"),
                            capture_output=True, env=env)
    assert result.returncode == 0, result.stderr.decode("utf-8", "replace")
    out = json.loads(result.stdout.decode("ascii"))
    assert out["libraries"] == ["café", "ŝkf"]  # U+015D is C5 9D in UTF-8; cp1252 has no 0x9D
    assert out["integration_pairs"] == [["café", "ŝkf"]]


@pytest.mark.parametrize("args, stdin, needle", [
    (("metadata", "--input", "-"), "{not json", "not valid JSON"),
    (("metadata", "--input", "-"), '{"mode": "compose", "libraries": [{"name": "a", "confidence": "T9"}]}',
     "libraries[0].confidence"),
    (("pair-tiers", "--input", "missing.json"), None, "cannot read the input"),
    (("library-tiers", "--records", "-", "--libraries", "a"),
     '{"entries": [{"source_library": "b", "extraction_method": "ast_bridge"}]}', "is not one of --libraries"),
    (("library-tiers", "--records", "missing.json", "--libraries", "a"), None, "cannot read the input"),
], ids=["bad-json", "bad-tier", "missing-file", "records-unknown-library", "records-missing-file"])
def test_an_input_error_exits_2_with_one_line(args, stdin, needle, tmp_path):
    result = subprocess.run([sys.executable, str(SCRIPT), *args], input=stdin, capture_output=True, text=True,
                            cwd=tmp_path)
    assert result.returncode == 2
    assert result.stdout == ""
    assert needle in result.stderr
    assert len(result.stderr.strip().splitlines()) == 1


@pytest.mark.parametrize("args", [(), ("metadata",), ("pair-tiers", "--input"), ("render", "--input", "-"),
                                  ("library-tiers", "--records", "-"), ("library-tiers", "--libraries", "a"),
                                  ("library-tiers", "--records", "-", "--libraries", "a", "--bundle", "b.json"),
                                  ("relabel",), ("provenance", "--records", "r.json", "--input", "-"),
                                  ("provenance", "--records", "r.json", "--input", "-", "--target", "p.json"),
                                  ("references", "--bundle", "b.json"),
                                  ("references", "--mode", "mixed", "--bundle", "b.json"),
                                  ("evidence-report", "--bundle", "b.json", "--run-dir", ".", "--provenance", "p.json"),
                                  ("evidence-report", "--bundle", "b.json", "--provenance", "p.json",
                                   "--target", "e.md"),
                                  ("snippet", "--bundle", "b.json", "--stack-name", "s", "--version", "1.0.0"),
                                  ("snippet", "--bundle", "b.json", "--version", "1.0.0", "--target", "c.md")],
                         ids=["no-command", "no-input", "input-without-value", "unknown-command",
                              "records-without-libraries", "libraries-without-records", "libraries-and-a-bundle",
                              "relabel-without-records",
                              "provenance-without-target", "provenance-without-bundle", "references-without-mode",
                              "references-unknown-mode", "evidence-report-without-target",
                              "evidence-report-without-run-dir", "snippet-without-target",
                              "snippet-without-stack-name"])
def test_a_usage_error_exits_2(args):
    result = run(*args, stdin="")
    assert result.returncode == 2
    assert result.stdout == ""


def test_help_names_every_command():
    result = run("--help")
    assert result.returncode == 0
    for command in ("relabel", "library-tiers", "pair-tiers", "metadata", "provenance", "references",
                    "evidence-report", "snippet"):
        assert command in result.stdout, command


# --------------------------------------------------------------------------
# references and evidence-report (#1156)
# --------------------------------------------------------------------------

TEMPLATE = SCRIPTS.parent.parent / "skf-create-stack-skill" / "assets" / "stack-skill-template.md"
VALIDATOR = SCRIPTS / "skf-validate-output.py"
T2_FUTURE = "render: replaced by createRoot in 19 (T2-future) [QMD:react-temporal:changelog]"
SCOPE_DECISION = {"gate": "rank-and-confirm.scope", "default_action": "C", "taken_action": "C",
                  "reason": "headless: kept the recommended scope",
                  "evidence": {"scope": ["react", "zod"], "dropped": [{"library": "lodash", "reason": "dev only"}],
                               "prior_kept": ["express"]}}
WARNING = "[step-04/warn] extraction-partial: zod: extraction budget reached"


def _write_json(path: Path, data) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(json.dumps(data).encode("utf-8"))
    return path


def _code_run_files(tmp_path, **changes) -> dict[str, Path]:
    """A code-mode run folder as step 7 finds it: the bundle (react with a T2-future item, zod with none,
    left-pad failed, one react + zod pair), the export records and the pair-intersect result, which names
    the pair the other way round."""
    bundle = {
        "mode": "code", "scope": ["react", "zod", "left-pad"],
        "per_library_extractions": [
            {"library": "zod", "status": "partial", "version": "3.22.4", "confidence": "T1-low", "file_count": 3,
             "usage_patterns": [], "warnings": ["extraction budget reached"], "temporal": {}},
            {"library": "react", "status": "success", "version": "18.2.0", "confidence": "T1", "file_count": 12,
             "usage_patterns": ["hooks in function components (src/App.tsx:4)"], "warnings": [],
             "temporal": {"deprecated_exports": [T2_FUTURE], "migration_notes": [], "version_warnings": [],
                          "t2_annotation_count": 1}},
        ],
        "failed": [{"library": "left-pad", "reason": "no usable data"}],
        "integrations": [{"a": "react", "b": "zod", "type": "validation", "tier": "T1-low",
                          "qualifier": "grep-co-import", "key_files": ["src/form.tsx:9", "src/api.ts:3"],
                          "description": "zod validates the form state react holds"}],
        "cross_cutting": [],
    }
    bundle.update(changes)
    records = {"entries": [
        {"export_name": "useState", "export_type": "function", "params": ["initial: S"],
         "return_type": "[S, Dispatch<S>]", "source_file": "src/hooks.ts", "source_line": 4, "source_library": "react",
         "extraction_method": "ast_bridge", "confidence": "T1", "signature_source": "T1"},
        {"export_name": "Component", "export_type": "class", "params": [], "source_file": "src/component.ts",
         "source_line": 2, "source_library": "react", "extraction_method": "ast_bridge", "confidence": "T1",
         "signature_source": "T1"},
        {"export_name": "Fragment", "export_type": "constant", "source_file": "src/fragment.ts", "source_line": 1,
         "source_library": "react", "extraction_method": "source_reading", "confidence": "T1-low",
         "signature_source": "T1-low"},
    ]}
    pairs = {"pairs": [{"a": "zod", "b": "react", "intersection_count": 7,
                        "files": [{"path": "src/form.tsx", "line_a": 1, "line_b": 2}]}],
             "truncated": False, "total_pairs": 1}
    return {"bundle": _write_json(tmp_path / "run" / "extraction-bundle.json", bundle),
            "records": _write_json(tmp_path / "run" / "export-records.json", records),
            "pairs": _write_json(tmp_path / "run" / "pair-intersect.json", pairs)}


def _compose_bundle(tmp_path, **changes) -> Path:
    """A compose-mode bundle: two constituents, one pair the [VS] report rates Blocked."""
    bundle = {
        "mode": "compose", "scope": ["react", "express"],
        "per_library_extractions": [
            {"library": "react", "skill_dir": "react", "version": "18.2.0", "confidence": "T1",
             "exports": ["render", "useState", "Fragment", "createRoot"],
             "signatures": {"render": "render(el)", "useState": "useState(initial)"},
             "usage_patterns": ["render at the root (src/main.tsx:3)"], "description_keywords": ["ui"]},
            {"library": "express", "skill_dir": "express", "version": None, "confidence": "T2",
             "exports": ["Router"], "signatures": {}, "usage_patterns": []},
        ],
        "failed": [],
        "integrations": [{"a": "react", "b": "express", "type": "adapter", "tier": "T2",
                          "qualifier": "architecture-co-mention", "key_files": [],
                          "evidence": ["[from skill: react] render(el)", "[from skill: express] Router()"],
                          "reference": '**Architecture reference:** "react renders what express serves" '
                                       "(architecture doc line 12)",
                          "vs": {"pair": "blocked", "overall": "CONDITIONALLY_FEASIBLE"}}],
        "cross_cutting": [],
    }
    bundle.update(changes)
    return _write_json(tmp_path / "compose run" / "extraction-bundle.json", bundle)


def _references(*args: str) -> dict:
    result = run("references", *args)
    assert result.returncode == 0, result.stderr
    assert result.stdout.isascii()
    return json.loads(result.stdout)


def _text(path: Path) -> str:
    """A written file, its bytes checked for UTF-8 and `\\n` line ends before they are decoded."""
    data = path.read_bytes()
    assert b"\r" not in data, f"{path.name} holds a \\r"
    return data.decode("utf-8")


def _template_structure(heading: str) -> tuple[list[str], list[str]]:
    """The `## ` headings and the `**Label:**` header labels of one of the template's two reference structures."""
    text = TEMPLATE.read_text(encoding="utf-8")
    block = text[text.index(f"## {heading} Structure\n"):]
    block = block[block.index("```markdown\n") + len("```markdown\n"):]
    block = block[:block.index("\n```")]
    return (re.findall(r"^## (.+)$", block, re.MULTILINE),
            re.findall(r"^(\*\*[A-Za-z -]+:\*\*)", block, re.MULTILINE))


def _structure(text: str) -> tuple[list[str], list[str]]:
    return re.findall(r"^## (.+)$", text, re.MULTILINE), re.findall(r"^(\*\*[A-Za-z -]+:\*\*)", text, re.MULTILINE)


def test_references_writes_each_library_and_pair_file(tmp_path):
    files = _code_run_files(tmp_path)
    out = tmp_path / "staging" / "references"
    result = _references("--mode", "code", "--bundle", str(files["bundle"]), "--records", str(files["records"]),
                         "--pairs", str(files["pairs"]), "--out", str(out))
    assert result["written"] == [
        {"path": "zod.md", "placeholders": ["usage-patterns", "common-imports"]},
        {"path": "react.md", "placeholders": ["usage-patterns", "common-imports"]},
        {"path": "integrations/react-zod.md", "placeholders": ["integration-pattern", "usage-convention"]},
    ]
    react = _text(out / "react.md")
    assert react.startswith("# react Reference\n\n**Version:** 18.2.0\n**Import count:** 12 files\n"
                            "**Confidence:** T1\n\n## Key Exports\n\n")
    exports = react.split("## Key Exports\n\n", 1)[1].split("\n\n", 1)[0].splitlines()
    assert exports == ["- `useState(initial: S) -> [S, Dispatch<S>]` *function* (src/hooks.ts:4)",
                       "- `Component()` *class* (src/component.ts:2)",
                       "- `Fragment` *constant* (src/fragment.ts:1)"], "every record, in records order"
    assert f"## Migration & Deprecation\n\n- {T2_FUTURE}\n" in react
    assert "<!-- skf:fill usage-patterns -->" in react and "<!-- skf:fill common-imports -->" in react
    zod = _text(out / "zod.md")
    assert "**Version:** 3.22.4\n**Import count:** 3 files\n**Confidence:** T1-low\n" in zod
    assert "## Key Exports\n\nnone recorded\n" in zod
    assert "Migration & Deprecation" not in zod, "a library with no temporal item has no such section"
    pair = _text(out / "integrations" / "react-zod.md")
    assert pair.startswith("# react + zod Integration\n\n**Type:** validation\n**Co-import files:** 7\n"
                           "**Confidence:** T1-low (grep-co-import)\n\n")
    assert "## Key Files\n\n- src/form.tsx:9\n- src/api.ts:3\n" in pair
    assert "<!-- skf:fill integration-pattern -->" in pair and "<!-- skf:fill usage-convention -->" in pair
    # The rows follow library_order: react has more importing files than zod.
    assert [row["library"] for row in result["index"]["rows"]] == ["react", "zod"]
    assert sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()) == [
        "integrations/react-zod.md", "react.md", "zod.md"], "no temp file is left"


def test_the_index_rows_hold_the_first_five_exports(tmp_path):
    files = _code_run_files(tmp_path)
    records = {"entries": [{"export_name": f"e{i}", "source_library": "react"} for i in range(7)]
               + [{"export_name": "e0", "source_library": "react"}, {"export_name": "a|b", "source_library": "zod"}]}
    _write_json(files["records"], records)
    index = _references("--mode", "code", "--bundle", str(files["bundle"]), "--records", str(files["records"]))["index"]
    assert index["header"] == ["| Library | Imports | Key Exports | Confidence | Reference |",
                               "|---------|---------|-------------|------------|-----------|"]
    template = TEMPLATE.read_text(encoding="utf-8")
    assert template.count("\n".join(index["header"]) + "\n") == 2, "the inline and the catalog index head"
    react, zod = index["rows"]
    assert react["inline"] == ("| react | 12 | `e0`, `e1`, `e2`, `e3`, `e4`, +2 more | T1 | "
                               "[ref](references/react.md) |")
    assert react["catalog"] == react["inline"].replace("[ref](references/react.md)", "[ref](react.md)")
    assert zod["inline"] == "| zod | 3 | `a\\|b` | T1-low | [ref](references/zod.md) |", "a `|` is escaped"


@pytest.mark.parametrize("line, expected", [
    (lambda: mod.export_line({"export_name": "f", "export_type": "function", "params": [],
                              "return_type": "Tpl<`a${string}`>"}),
     "- ``f() -> Tpl<`a${string}`>`` *function*"),
    (lambda: mod.compose_export_line("tag", {"tag": "`tag`"}, "lib"), "- `` `tag` `` [from skill: lib]"),
    (lambda: mod.index_row("lib", 1, "T1", ["a``b"], "lib.md"), "| lib | 1 | ```a``b``` | T1 | [ref](lib.md) |"),
], ids=["inner-run", "edge-backticks", "double-run"])
def test_a_code_span_fences_past_every_backtick_run(line, expected):
    """A fence longer than the longest backtick run inside, padded when the text starts or ends with one."""
    assert line() == expected


def test_a_value_with_a_newline_stays_on_its_line(tmp_path):
    files = _code_run_files(tmp_path)
    bundle = json.loads(files["bundle"].read_bytes())
    bundle["per_library_extractions"][1]["temporal"]["migration_notes"] = ["old thing\n\n## Fake Heading"]
    bundle["integrations"][0]["key_files"] = ["src/form.tsx:9\n## Evil"]
    _write_json(files["bundle"], bundle)
    records = json.loads(files["records"].read_bytes())
    records["entries"][0]["params"] = ["opts: {\n  a: string\n}"]
    _write_json(files["records"], records)
    out = tmp_path / "out"
    _references("--mode", "code", "--bundle", str(files["bundle"]), "--records", str(files["records"]),
                "--pairs", str(files["pairs"]), "--out", str(out))
    react = _text(out / "react.md")
    assert "- `useState(opts: { a: string }) -> [S, Dispatch<S>]` *function* (src/hooks.ts:4)\n" in react
    assert "- old thing ## Fake Heading\n" in react
    assert re.findall(r"^## (.+)$", react, re.MULTILINE) == [
        "Key Exports", "Usage Patterns", "Migration & Deprecation", "Common Imports"]
    pair = _text(out / "integrations" / "react-zod.md")
    assert "- src/form.tsx:9 ## Evil\n" in pair
    assert re.findall(r"^## (.+)$", pair, re.MULTILINE) == ["Integration Pattern", "Key Files", "Usage Convention"]


def test_references_writes_the_compose_files(tmp_path):
    bundle = _compose_bundle(tmp_path)
    out = tmp_path / "references"
    result = _references("--mode", "compose", "--bundle", str(bundle), "--out", str(out))
    react = _text(out / "react.md")
    assert "**Version:** 18.2.0\n**Export count:** 4 exports\n**Confidence:** T1\n" in react
    assert ("## Key Exports\n\n- `render(el)` [from skill: react]\n- `useState(initial)` [from skill: react]\n"
            "- `Fragment` [from skill: react]\n- `createRoot` [from skill: react]\n") in react
    assert "Migration & Deprecation" not in react
    assert "**Version:** unknown\n**Export count:** 1 exports\n**Confidence:** T2\n" in _text(out / "express.md")
    pair = _text(out / "integrations" / "react-express.md")
    assert ("**Co-import files:** 0\n**Confidence:** T2 (architecture-co-mention) [composed] [VS: Blocked]\n"
            in pair)
    assert ("## Key Files\n\n- [from skill: react] render(el)\n- [from skill: express] Router()\n"
            '- **Architecture reference:** "react renders what express serves" (architecture doc line 12)\n'
            "- VS overall: CONDITIONALLY_FEASIBLE\n- VS pair: Blocked\n") in pair
    index = result["index"]
    assert index["header"][0] == "| Library | Export Count | Key Exports | Confidence | Reference |"
    assert index["rows"][0]["inline"] == ("| react | 4 | `render`, `useState`, `Fragment`, `createRoot` | T1 | "
                                          "[ref](references/react.md) |")


@pytest.mark.parametrize("qualifier, vs, label", [
    ("inferred-shared-domain", None, "T2 (inferred-shared-domain) [inferred from shared domain]"),
    ("constituent-documented-contract", None, "T2 (constituent-documented-contract) [composed]"),
    ("architecture-co-mention", {"pair": "Risky", "overall": "FEASIBLE"},
     "T2 (architecture-co-mention) [composed] [VS: Risky]"),
    ("architecture-co-mention", {"pair": "Verified", "overall": "FEASIBLE"},
     "T2 (architecture-co-mention) [composed]"),
], ids=["inferred", "contract", "risky", "verified"])
def test_a_compose_label_takes_its_suffixes(qualifier, vs, label):
    pair = {"a": "a", "b": "b", "type": "t", "tier": "T2", "qualifier": qualifier, "vs": vs}
    (parsed,) = mod.bundle_pairs({"mode": "compose", "integrations": [pair]}, "compose")
    assert mod.pair_label("compose", parsed) == label


def test_without_out_only_the_index_prints(tmp_path):
    files = _code_run_files(tmp_path)
    before = sorted(p.name for p in tmp_path.rglob("*"))
    result = _references("--mode", "code", "--bundle", str(files["bundle"]), "--records", str(files["records"]))
    assert result["written"] == [] and len(result["index"]["rows"]) == 2
    assert sorted(p.name for p in tmp_path.rglob("*")) == before, "an index-only call writes nothing"


def _refused(tmp_path, *args: str, needle: str) -> None:
    out = tmp_path / "out"
    result = run(*args)
    assert (result.returncode, result.stdout) == (2, ""), result.stderr
    assert needle in result.stderr and len(result.stderr.strip().splitlines()) == 1, result.stderr
    assert not out.exists(), "a refused call wrote a file"


@pytest.mark.parametrize("case, needle", [
    ("mode-mismatch", "--mode is compose, but the bundle's mode is code"),
    ("record-of-no-library", "entries[0].source_library 'lodash' is not a library of the bundle"),
    ("out-without-pairs", "--out on a code-mode bundle needs --pairs"),
    ("no-records", "a code-mode bundle needs --records"),
    ("pair-without-count", "has no entry in the pair-intersect result (--pairs)"),
    ("absolute-name", "would write outside --out"),
    ("parent-name", "would write outside --out"),
    ("backslash-name", "would write outside --out"),
    ("drive-name", "would write outside --out"),
    ("drive-part-name", "would write outside --out"),
    ("drive-first-part-name", "would write outside --out"),
    ("drive-middle-part-name", "would write outside --out"),
    ("two-files-one-path", "two files would be written to one path"),
    ("bad-temporal", "per_library_extractions[1].temporal.migration_notes must be an array of strings"),
])
def test_references_refuses_a_bad_code_input(case, needle, tmp_path):
    files = _code_run_files(tmp_path)
    bundle = json.loads(files["bundle"].read_bytes())
    args = ["--mode", "code", "--bundle", str(files["bundle"]), "--records", str(files["records"]),
            "--pairs", str(files["pairs"]), "--out", str(tmp_path / "out")]
    if case == "mode-mismatch":
        args[1] = "compose"
        args = args[:4] + args[8:]
    elif case == "record-of-no-library":
        _write_json(files["records"], {"entries": [{"export_name": "map", "source_library": "lodash"}]})
    elif case == "out-without-pairs":
        args = args[:6] + args[8:]
    elif case == "no-records":
        args = args[:4]
    elif case == "pair-without-count":
        _write_json(files["pairs"], {"pairs": []})
    elif case == "bad-temporal":
        bundle["per_library_extractions"][1]["temporal"]["migration_notes"] = [{"note": "x"}]
    else:
        # two-files-one-path: REACT.md and react.md are one file on a case-insensitive file system.
        name = {"absolute-name": "/etc/zod", "parent-name": "../zod", "backslash-name": "nested\\zod",
                "drive-name": "c:zod", "drive-part-name": "nested/c:zod",
                "drive-first-part-name": "c:zod/x", "drive-middle-part-name": "nested/c:zod/x",
                "two-files-one-path": "REACT"}[case]
        bundle["per_library_extractions"][0]["library"] = name
        bundle["integrations"] = []
        _write_json(files["records"], {"entries": []})
    _write_json(files["bundle"], bundle)
    _refused(tmp_path, "references", *args, needle=needle)


def _stack_of(tmp_path, mode: str, libraries: list[str], pairs: list[tuple[str, str]]) -> list[str]:
    """The references arguments of a `mode` run over a bundle of `libraries` and `pairs`, with --out."""
    qualifier = "grep-co-import" if mode == "code" else "architecture-co-mention"
    bundle = {"mode": mode, "scope": libraries, "failed": [], "cross_cutting": [], "per_library_extractions": [
        {"library": name, "skill_dir": "x", "version": "1.0.0", "confidence": "T1", "file_count": 1, "exports": [],
         "signatures": {}, "usage_patterns": [], "warnings": [], "temporal": {}} for name in libraries],
        "integrations": [{"a": a, "b": b, "type": "t", "tier": "T2", "qualifier": qualifier} for a, b in pairs]}
    run_dir = tmp_path / "run"
    args = ["references", "--mode", mode, "--bundle", str(_write_json(run_dir / "bundle.json", bundle)),
            "--out", str(tmp_path / "out")]
    if mode == "code":
        counted = {"pairs": [{"a": a, "b": b, "intersection_count": 1, "files": []} for a, b in pairs]}
        args += ["--records", str(_write_json(run_dir / "records.json", {"entries": []})),
                 "--pairs", str(_write_json(run_dir / "pairs.json", counted))]
    return args


@pytest.mark.parametrize("mode", ["code", "compose"])
@pytest.mark.parametrize("name", ["../../escape", "/etc/escape", "x/../../../escape", "c:escape", "lodash"])
@pytest.mark.parametrize("side", ["a", "b"])
def test_a_pair_names_only_a_library_of_the_bundle(tmp_path, mode, name, side):
    """A pair file is named after its two libraries, whose names _check_name reads: a pair of the bundle that names
    anything else is refused before a file is written."""
    pair = (name, "zod") if side == "a" else ("react", name)
    _refused(tmp_path, *_stack_of(tmp_path, mode, ["react", "zod"], [pair]),
             needle=f"the bundle's integrations[0].{side} {name!r} is not one of the libraries")
    assert not list(tmp_path.rglob("*escape*"))


@pytest.mark.parametrize("name", ["../../escape", "lodash"])
def test_a_pair_of_the_pair_intersect_result_names_no_file(tmp_path, name):
    """--pairs gives a pair of the bundle its count and nothing else: a pair the bundle does not hold is ignored."""
    args = _stack_of(tmp_path, "code", ["react", "zod"], [("react", "zod")])
    pairs = tmp_path / "run" / "pairs.json"
    counted = json.loads(pairs.read_text(encoding="utf-8"))
    counted["pairs"] += [{"a": name, "b": "zod", "intersection_count": 1, "files": []},
                         {"a": "react", "b": name, "intersection_count": 1, "files": []}]
    _write_json(pairs, counted)
    assert mod.main(args) == 0
    out = tmp_path / "out"
    assert sorted(path.relative_to(out).as_posix() for path in out.rglob("*") if path.is_file()) == [
        "integrations/react-zod.md", "react.md", "zod.md"]
    assert not list(tmp_path.rglob("*escape*"))


@pytest.mark.parametrize("mode", ["code", "compose"])
@pytest.mark.parametrize("name", ["../../escape", "/etc/escape", "x/c:escape"])
def test_a_library_a_pair_names_cannot_escape_out(tmp_path, mode, name):
    _refused(tmp_path, *_stack_of(tmp_path, mode, ["react", name], [("react", name)]),
             needle=f"per_library_extractions[1].library {name!r} would write outside --out")
    assert not list(tmp_path.rglob("*escape*"))


@pytest.mark.parametrize("mode", ["code", "compose"])
@pytest.mark.parametrize("libraries, pairs, first, second", [
    (["a", "a-b", "b-c", "c"], [("a", "b-c"), ("a-b", "c")], "integrations/a-b-c.md", "integrations/a-b-c.md"),
    (["a", "A-b", "b-c", "c"], [("a", "b-c"), ("A-b", "c")], "integrations/a-b-c.md", "integrations/A-b-c.md"),
    (["a", "b", "integrations/a-b"], [("a", "b")], "integrations/a-b.md", "integrations/a-b.md"),
], ids=["two-pairs", "two-pairs-letter-case", "pair-and-library"])
def test_a_pair_file_that_would_replace_another_is_refused(tmp_path, mode, libraries, pairs, first, second):
    """`{a}-{b}` can name two pairs alike when a library's name holds a hyphen."""
    _refused(tmp_path, *_stack_of(tmp_path, mode, libraries, pairs),
             needle=f"two files would be written to one path: {first!r} and {second!r}")


def test_every_file_of_checked_names_lands_under_out_on_every_system():
    """The names _check_name lets through, joined as _write_files joins them, stay under --out for a POSIX and a
    Windows path, each library file and each pair file."""
    parts = ["a", "@s/p", "c:x", "x/c:y", "..", "x/..", "a/./b", "C:\\x", "//srv/s", "a:b", "...", "x-", "-x", "c:x/y",
             "x/c:y/z"]
    names = []
    for name in parts:
        try:
            mod._check_name(name, "library")
            names.append(name)
        except mod.InputError:
            pass
    assert names == ["a", "@s/p", "...", "x-", "-x"], names
    files = [f"{name}.md" for name in names] + [f"integrations/{a}-{b}.md" for a in names for b in names]
    for flavour, root in ((PurePosixPath, "/work/out"), (PureWindowsPath, "D:/work/out")):
        out = flavour(root)
        for relative in files:
            path = out.joinpath(*relative.split("/"))
            assert out in path.parents and ".." not in path.parts, (flavour.__name__, relative)


@pytest.mark.parametrize("flags, needle", [
    (("--records", "r.json"), "--records is for a code-mode bundle"),
    (("--pairs", "p.json"), "--pairs is for a code-mode bundle"),
], ids=["records", "pairs"])
def test_references_refuses_the_code_flags_on_a_compose_bundle(flags, needle, tmp_path):
    bundle = _compose_bundle(tmp_path)
    _refused(tmp_path, "references", "--mode", "compose", "--bundle", str(bundle), *flags,
             "--out", str(tmp_path / "out"), needle=needle)


def test_a_scoped_name_lands_where_the_link_and_the_validator_look(tmp_path):
    files = _code_run_files(tmp_path)
    bundle = json.loads(files["bundle"].read_bytes())
    bundle["per_library_extractions"][1]["library"] = "@scope/react"
    bundle["integrations"][0]["a"] = "@scope/react"
    _write_json(files["bundle"], bundle)
    _write_json(files["records"], {"entries": []})
    _write_json(files["pairs"], {"pairs": [{"a": "@scope/react", "b": "zod", "intersection_count": 1, "files": []}]})
    out = tmp_path / "pkg" / "references"
    result = _references("--mode", "code", "--bundle", str(files["bundle"]), "--records", str(files["records"]),
                         "--pairs", str(files["pairs"]), "--out", str(out))
    assert (out / "@scope" / "react.md").is_file() and (out / "integrations" / "@scope" / "react-zod.md").is_file()
    assert [item["path"] for item in result["written"]] == ["zod.md", "@scope/react.md",
                                                            "integrations/@scope/react-zod.md"]
    validator = _load(VALIDATOR, "skf_validate_output_scoped_reference")
    meta = {"libraries": ["@scope/react", "zod"], "integration_pairs": [["@scope/react", "zod"]]}
    issues, observed = validator.validate_stack_structure(out.parent, meta)
    assert not [issue for issue in issues if issue["check"] == "references"], issues
    assert (observed["reference_files"], observed["pair_files"]) == (2, 1), "the nested files are checked too"
    counts = {"library_count": 2, "integration_count": 1,
              "confidence_distribution": {"t1": 1, "t1_low": 1, "t2": 0, "t3": 0}}
    issues, observed = validator.validate_stack_counts(out.parent, counts)
    assert issues == [] and (observed["ref_file_count"], observed["pair_file_count"]) == (2, 1), issues


def test_a_failed_write_leaves_nothing(tmp_path):
    files = _code_run_files(tmp_path)
    out = tmp_path / "out"
    out.mkdir()
    (out / "integrations").write_bytes(b"a file where the pair folder should be")
    result = run("references", "--mode", "code", "--bundle", str(files["bundle"]), "--records", str(files["records"]),
                 "--pairs", str(files["pairs"]), "--out", str(out))
    assert (result.returncode, result.stdout) == (2, "")
    assert "cannot write" in result.stderr and len(result.stderr.strip().splitlines()) == 1
    assert sorted(p.name for p in out.iterdir()) == ["integrations"], "the library files written first are removed"


def _fill(text: str) -> str:
    """A written file with each marker filled as the step fills it."""
    return re.sub(r"<!-- skf:fill ([a-z-]+) -->", lambda m: f"Filled {m.group(1)} (src/app.ts:1).", text)


@pytest.mark.parametrize("mode", MODES)
def test_the_written_files_pass_the_structure_pass(mode, tmp_path):
    """The acceptance check: filled in, the helper's files raise no references or tier_labels issue, and their
    headings and header labels are the template's."""
    if mode == "code":
        files = _code_run_files(tmp_path)
        args = ["--records", str(files["records"]), "--pairs", str(files["pairs"])]
        bundle = files["bundle"]
    else:
        bundle, args = _compose_bundle(tmp_path), []
    package = tmp_path / "demo-stack"
    out = package / "references"
    _references("--mode", mode, "--bundle", str(bundle), *args, "--out", str(out))
    validator = _load(VALIDATOR, f"skf_validate_output_written_{mode}")
    library_headings, library_labels = _template_structure("references/{library}.md")
    pair_headings, pair_labels = _template_structure("references/integrations/{pair}.md")
    if mode == "compose":
        library_labels = [label.replace("Import count", "Export count") for label in library_labels]
    for path in sorted(out.rglob("*.md")):
        text = _fill(_text(path))
        path.write_bytes(text.encode("utf-8"))
        assert "skf:fill" not in text
        headings, labels = _structure(text)
        if path.parent.name == "integrations":
            assert validator._TYPE_LINE_RE.search(text)
            assert (headings, labels) == (pair_headings, pair_labels), path.name
        else:
            assert validator._VERSION_LINE_RE.search(text)
            expected = [h for h in library_headings if h != "Migration & Deprecation" or "react" in path.name
                        and mode == "code"]
            assert (headings, labels) == (expected, library_labels), path.name
        assert validator._TIER_LABEL_RE.search(validator._header_region(text)), path.name
    data = json.loads(bundle.read_bytes())
    meta = {"libraries": [entry["library"] for entry in data["per_library_extractions"]],
            "integration_pairs": [[pair["a"], pair["b"]] for pair in data["integrations"]]}
    issues, observed = validator.validate_stack_structure(package, meta)
    assert not [issue for issue in issues if issue["check"] in ("references", "tier_labels")], issues
    assert (observed["reference_files"], observed["pair_files"]) == (2, 1)


def _sink(run_dir: Path, decisions=(), warnings=(), extra_warning_lines=()) -> None:
    """The run sink as skf-emit-result-envelope.py record writes it: one JSON value per line."""
    run_dir.mkdir(parents=True, exist_ok=True)
    if decisions:
        (run_dir / "headless-decisions.jsonl").write_bytes(
            "".join(json.dumps(d) + "\n" for d in decisions).encode("utf-8"))
    if warnings or extra_warning_lines:
        lines = [json.dumps(w) for w in warnings] + list(extra_warning_lines)
        (run_dir / "warnings.jsonl").write_bytes(("\n".join(lines) + "\n").encode("utf-8"))


MAP = {"provenance_version": "2.0", "skill_name": "demo-stack", "skill_type": "stack", "entries": [
    {"export_name": "useState", "source_library": "react", "signature_source": "T1", "source_line_hash": "sha256:" + "0" * 64},
    {"export_name": "Component", "source_library": "react", "signature_source": "T1", "source_line_hash": None},
    {"export_name": "Fragment", "source_library": "react", "signature_source": "T1-low", "source_line_hash": None},
    {"export_name": "z", "source_library": "zod", "signature_source": "T3", "source_line_hash": None},
], "cited_files": {}}


def _evidence(tmp_path, *extra: str, script: Path = SCRIPT, provenance=MAP, pairs=True, bundle=None):
    files = _code_run_files(tmp_path)
    run_dir = tmp_path / "run"
    prov = tmp_path / "forge" / "provenance-map.json"
    if provenance is not None:
        _write_json(prov, provenance)
    target = tmp_path / "forge" / "evidence-report.md"
    args = ["evidence-report", "--bundle", str(bundle or files["bundle"]), "--run-dir", str(run_dir),
            "--provenance", str(prov), *(["--pairs", str(files["pairs"])] if pairs else []), "--target", str(target),
            *extra]
    result = subprocess.run([sys.executable, str(script), *args], capture_output=True, text=True)
    return result, target


def test_the_evidence_report_lists_every_section(tmp_path):
    _sink(tmp_path / "run", decisions=[SCOPE_DECISION], warnings=[WARNING])
    result, target = _evidence(tmp_path)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {
        "target": str(target), "library_count": 2, "failed_count": 1, "integration_count": 1, "warning_count": 1,
        "decision_count": 1, "confidence_distribution": {"t1": 2, "t1_low": 1, "t2": 0, "t3": 1}}
    report = _text(target)
    assert report.startswith("# demo-stack Evidence Report\n\n**Mode:** code | **Libraries:** 2 extracted, 1 failed | "
                             "**Integration pairs:** 1\n")
    assert ("| Library | Status | Version | Tier | Imports | Map entries | Usage patterns | T2 items | Warnings |"
            in report)
    assert "| react | success | 18.2.0 | T1 | 12 | 3 | 1 | 1 | none |" in report
    assert "| zod | partial | 3.22.4 | T1-low | 3 | 1 | 0 | 0 | extraction budget reached |" in report
    assert T2_FUTURE not in report, "the report counts temporal items, never lists them"
    assert "**Failed:** left-pad: no usable data\n" in report
    assert "| react + zod | validation | T1-low (grep-co-import) | 7 |" in report
    assert f"## Warnings\n\n- {WARNING}\n" in report
    assert ("## Auto-Decisions\n\n- `rank-and-confirm.scope`: C (headless: kept the recommended scope); "
            "dropped: lodash (dev only); prior_kept: express\n") in report
    assert report.endswith("Provenance entries by `signature_source` (`metadata.json` counts libraries): "
                           "T1: 2, T1-low: 1, T2: 0, T3: 1\n")
    assert sorted(p.name for p in target.parent.iterdir()) == ["evidence-report.md", "provenance-map.json"]


@pytest.mark.parametrize("provenance", [
    {key: value for key, value in MAP.items() if key != "cited_files"},
    dict(MAP, entries=[*MAP["entries"], {"export_name": "late", "source_library": "zod"}]),
], ids=["no-file-hashes", "an-entry-with-no-hash"])
def test_a_code_mode_map_that_was_not_stamped_is_refused(tmp_path, provenance):
    """#1496: Audit Skill would take such a stack for one built before the hashes existed, and compare nothing."""
    result, target = _evidence(tmp_path, provenance=provenance)
    assert result.returncode == 2 and result.stdout == ""
    assert "run skf-stack-citations.py stamp on it, then this call again" in result.stderr
    assert not target.exists()


@pytest.mark.parametrize("entries", [[dict(entry, source_line_hash=None) for entry in MAP["entries"]],
                                     [dict(MAP["entries"][0], source_line_hash=None)], []], ids=["none", "its-one", "no-entry"])
def test_a_code_mode_map_with_no_line_recorded_still_builds(tmp_path, entries):
    """#1496: `stamp` ran and could read none of the cited lines (a library installed outside the project). Such a stack
    was built before the hashes existed, so it still is, with a warning."""
    result, target = _evidence(tmp_path, provenance=dict(MAP, entries=entries))
    assert result.returncode == 0 and target.is_file(), result.stderr


def test_a_compose_mode_map_needs_no_hashes(tmp_path):
    result, target = _evidence(tmp_path, provenance={**MAP, "entries": [], "cited_files": None}, pairs=False,
                               bundle=_compose_bundle(tmp_path))
    assert result.returncode == 0 and target.is_file(), result.stderr


def test_the_report_bins_what_the_stats_helper_bins(tmp_path):
    result, _target = _evidence(tmp_path)
    assert result.returncode == 0, result.stderr
    stats = subprocess.run([sys.executable, str(STATS), str(tmp_path / "forge" / "provenance-map.json"),
                            "--shape", "stack"], input="{}", capture_output=True, text=True)
    assert stats.returncode == 0, stats.stderr
    assert json.loads(result.stdout)["confidence_distribution"] == json.loads(stats.stdout)["confidence_distribution"]


def test_no_sink_reads_none_and_a_cut_line_is_named(tmp_path):
    (tmp_path / "run").mkdir()
    result, target = _evidence(tmp_path)
    assert result.returncode == 0, result.stderr
    report = _text(target)
    assert "## Warnings\n\nnone\n" in report and "## Auto-Decisions\n\nnone\n" in report
    _sink(tmp_path / "run", decisions=[SCOPE_DECISION], warnings=[WARNING], extra_warning_lines=['"cut sho', '""'])
    (tmp_path / "run" / "headless-decisions.jsonl").write_bytes(b'{"gate": "compile-stack.review"\n{}\n')
    result, target = _evidence(tmp_path)
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout)
    assert (out["warning_count"], out["decision_count"]) == (1, 0)
    report = _text(target)
    assert (f"## Warnings\n\n- {WARNING}\n- sink_line_unreadable: warnings.jsonl:2\n"
            "- sink_line_unreadable: warnings.jsonl:3\n") in report
    assert ("## Auto-Decisions\n\n- sink_line_unreadable: headless-decisions.jsonl:1\n"
            "- sink_line_unreadable: headless-decisions.jsonl:2\n") in report


def test_the_sink_lines_end_at_a_newline_only(tmp_path):
    """A U+2028 inside a warning is part of its line, as the emitter reads it."""
    warning = "[step-05/info] ccc-files-dropped: react + zod: src/a\u2028b.ts"
    _sink(tmp_path / "run", extra_warning_lines=[json.dumps(warning, ensure_ascii=False)])
    assert "\u2028".encode("utf-8") in (tmp_path / "run" / "warnings.jsonl").read_bytes(), "a raw U+2028"
    result, target = _evidence(tmp_path)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["warning_count"] == 1
    assert "sink_line_unreadable" not in _text(target)


def test_a_sink_value_with_a_newline_stays_on_its_line(tmp_path):
    _sink(tmp_path / "run", decisions=[dict(SCOPE_DECISION, reason="kept\n## Warnings")],
          warnings=["one\n## Auto-Decisions"])
    result, target = _evidence(tmp_path)
    assert result.returncode == 0, result.stderr
    report = _text(target)
    assert "- one ## Auto-Decisions\n" in report
    assert "(kept ## Warnings)" in report
    assert re.findall(r"^## (.+)$", report, re.MULTILINE) == [
        "Libraries", "Integrations", "Warnings", "Auto-Decisions", "Confidence Distribution"]


def test_the_evidence_report_names_no_folder_of_this_machine(tmp_path, monkeypatch):
    """A step records a helper's error as a warning, the error names a file in full, and the report is committed."""
    home, project = tmp_path / "home" / "jane_doe", tmp_path / "home" / "jane_doe" / "work" / "app"
    project.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    clone = home / ".skf" / "lib"
    _sink(tmp_path / "run", warnings=[f"[step-04/warn] label-check-skipped: cannot read {project / 'src' / 'a.py'}: "
                                      f"[Errno 2] No such file: {str(clone / 'b.py')!r}"],
          decisions=[dict(SCOPE_DECISION, reason=f"no {project}", evidence={"dropped": [
              {"library": "lodash", "reason": f"only in {clone}"}], "prior_kept": [str(clone)]})])
    files = _code_run_files(tmp_path)
    bundle = json.loads(files["bundle"].read_bytes())
    zod = next(entry for entry in bundle["per_library_extractions"] if entry["library"] == "zod")
    zod["warnings"] = [f"stopped at {clone / 'c.ts'}"]
    bundle["failed"] = [{"library": "left-pad", "reason": f"cannot open {project}"}]
    given = _write_json(tmp_path / "with-paths.json", bundle)

    result, target = _evidence(tmp_path, "--project-root", str(project), bundle=given)
    assert result.returncode == 0, result.stderr
    report, sep = _text(target), os.sep
    assert "jane_doe" not in report and str(tmp_path) not in report and tmp_path.as_posix() not in report
    assert f"cannot read .{sep}src{sep}a.py: [Errno 2] No such file: {('~' + sep + str(Path('.skf', 'lib', 'b.py')))!r}\n" in report
    assert f"(no ./); dropped: lodash (only in ~{sep}.skf{sep}lib); prior_kept: ~{sep}.skf{sep}lib\n" in report
    assert f"| stopped at ~{sep}.skf{sep}lib{sep}c.ts |" in report and "**Failed:** left-pad: cannot open ./\n" in report

    result, target = _evidence(tmp_path, bundle=given)  # no --project-root: the home folder alone
    assert result.returncode == 0, result.stderr
    assert "jane_doe" not in _text(target) and f"cannot read ~{sep}work{sep}app{sep}src{sep}a.py" in _text(target)


def test_a_map_that_cannot_be_read_is_named_without_the_home_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    _sink(tmp_path / "run")
    result, target = _evidence(tmp_path, provenance=None)
    assert result.returncode == 0, result.stderr
    assert f"not computed: cannot read the provenance map ~{os.sep}forge{os.sep}" in _text(target)
    assert str(tmp_path) not in _text(target)


@pytest.mark.parametrize("text, short", [
    ("in /home/zo\u00eb k/a.py", "in ~/a.py"), ("'/home/zo\u00eb k'", "'~'"), ("see /home/zo\u00eb k.", "see ~."),
    ("/home/zo\u00eb k/work/app/b.py: no", "./b.py: no"), ("(/home/zo\u00eb k/work/app)", "(./)"), ("no /home/zo\u00eb k/work/app.", "no ./."),
    ("/home/zo\u00eb k/work/app.old/x", "~/work/app.old/x"), ("/home/zo\u00eb k/work/app-2/x", "~/work/app-2/x"),
    ("/home/zo\u00eb k/work/app.-x", "~/work/app.-x"), ("/home/zo\u00eb k/work/apple", "~/work/apple"),
    ("file:///home/zo\u00eb k/a", "file://~/a"), ('"/home/zo\\u00eb k/a"', '"~/a"'), ("failed\\n/home/zo\u00eb k/a", "failed\\n~/a"),
    ("/home/zo\u00eb   k/a", "~/a"), ("/home/zo\u00eb k/a /home/zo\u00eb k/b", "~/a ~/b"), ("a\\t/home/zo\u00eb k\\r/home/zo\u00eb k/a", "a\\t~\\r~/a"),
    ("/home/zo\u00eb\\ k/a", "~/a"), ("file:///home/zo%C3%AB%20k/a%20b", "file://~/a%20b"), ("/home/zo%c3%ab k/work/app", "./"),
    ("-d @/home/zo\u00eb k/a.json </home/zo\u00eb k/b>", "-d @~/a.json <~/b>"),
    *((text, text) for text in ("/home/zo\u00eb k.bak/x", "/home/zo\u00eb ks/x", "/home/zo\u00eb k-2", "/srv/home/zo\u00eb k/x",
                                "https://h.io/home/zo\u00eb k/x", "../home/zo\u00eb k", "~/home/zo\u00eb k", "/Home/Zo\u00eb K/x",
                                "/home/other/x", "/opt/lib", "a-/home/zo\u00eb k/x", "/home/zo\u00eb k.-x", "https://h.io//home/zo\u00eb k/x",
                                "/home/zo\u00eb%2Bk/x", "/home/zo\\u00ebk/x", "/home/zo\u00eb \\k/x"))])
def test_a_folder_of_this_machine_is_shortened_as_a_whole_path_only(monkeypatch, text, short):
    monkeypatch.setattr(posixpath, "expanduser", lambda _path: "/home/zo\u00eb k")
    monkeypatch.setattr(posixpath, "realpath", lambda path, **_: path)
    monkeypatch.setattr(posixpath, "abspath", lambda path: path)
    assert mod._without_folders(text, "/home/zo\u00eb k/work/app", posixpath) == short


@pytest.mark.parametrize("home, text, short", [
    ("C:\\Users\\Zo\u00eb K", text, short) for text, short in (
        ("in C:\\Users\\Zo\u00eb K\\a.py", "in ~\\a.py"), ("'C:\\\\Users\\\\Zo\u00eb K\\\\a.py'", "'~\\\\a.py'"),
        ("c:/users/zo\u00eb k/a", "~/a"), ("/c/Users/Zo\u00eb K/a", "~/a"), ("\\c\\Users\\Zo\u00eb K\\a", "~\\a"),
        ("file:///C:/Users/Zo\u00eb K/a", "file:///~/a"), ("D:\\Work\\app\\b.py", ".\\b.py"), ("d:/work/app", "./"), ("no D:\\work\\app.", "no ./."),
        ("in \\\\?\\C:\\Users\\Zo\u00eb K\\a", "in ~\\a"), ("'\\\\\\\\.\\\\D:\\\\work\\\\app\\\\a'", "'.\\\\a'"), ("'//c//Users//Zo\u00eb K//a'", "'~//a'"),
        ("file:///C:/Users/Zo%C3%AB%20K/a", "file:///~/a"), ("file:///d/work/app/a", "file://./a"),
        ("/d/work/app/b.py", "./b.py"), ("failed\\nC:\\Users\\Zo\u00eb K\\a", "failed\\n~\\a"),
        *((text, text) for text in ("D:\\work\\apple", "E:\\Users\\Zo\u00eb K\\a", "D:\\srv\\C\\Users\\Zo\u00eb K", "D:\\\\srv\\\\C\\\\Users\\\\Zo\u00eb K",
                                    "C:\\Users\\Zo\u00eb Kay\\a", "C:\\Users\\Zo\u00eb K.old")))
] + [("\\\\srv\\home$\\jane", text, short) for text, short in (
        ("in \\\\srv\\home$\\jane\\a", "in ~\\a"), ("//SRV/home$/jane/a", "~/a"),
        ("\\\\srv\\home$\\janet\\a", "\\\\srv\\home$\\janet\\a"))] + [
    ("C:\\jane", "-d @C:\\jane\\a", "-d @~\\a")])
def test_a_windows_folder_is_shortened_in_every_form(monkeypatch, home, text, short):
    """A drive, either separator, doubled by repr() and JSON, another letter case, Git Bash's drive, and a share."""
    monkeypatch.setattr(ntpath, "expanduser", lambda _path: home)
    monkeypatch.setattr(ntpath, "realpath", lambda path, **_: path)
    assert mod._without_folders(text, "D:\\work\\app", ntpath) == short


@pytest.mark.parametrize("text, short", [
    ("cannot read /app/src/a.py", "cannot read ./src/a.py"), ("'/app/a.py' (/app)", "'./a.py' (./)"), ("file:///app/a.mjs", "file://./a.mjs"),
    ("open '/root/.skf/lib'", "open '~/.skf/lib'"), ("file:///root/x", "file://~/x"),
    *((text, text) for text in ("import { auth } from '@/app/auth'", "https://app/docs", "https://h.io//app/x", "packages/*/app",
                                "**/app/**", "{a,b}/app/x.ts", "(group)/app/page.tsx", "[id]/app/page.tsx", "</app>", "^/app/",
                                "\\/app/", "**/root/**", "@/root/x", "https://root/x"))])
def test_a_folder_of_one_level_is_no_part_of_a_glob_an_alias_or_an_address(monkeypatch, text, short):
    """A project at /app and HOME=/root, as in a container."""
    monkeypatch.setattr(posixpath, "expanduser", lambda _path: "/root")
    monkeypatch.setattr(posixpath, "realpath", lambda path, **_: path)
    assert mod._without_folders(text, "/app", posixpath) == short


@pytest.mark.parametrize("prefix", ["\\\\?\\", "\\\\.\\"])
def test_a_windows_folder_written_word_for_word_is_shortened(monkeypatch, prefix):
    """The realpath of Windows can keep the prefix, and a drive in it is no pattern."""
    monkeypatch.setattr(ntpath, "expanduser", lambda _path: "C:\\Users\\jane")
    monkeypatch.setattr(ntpath, "realpath", lambda path, **_: prefix + path.removeprefix(prefix))
    for project in (prefix + "D:\\work\\app", "D:\\work\\app"):
        text = f"D:\\work\\app\\a {prefix}D:\\work\\app\\a C:\\Users\\jane\\b {prefix}C:\\Users\\jane\\b"
        assert mod._without_folders(text, project, ntpath) == ".\\a .\\a ~\\b ~\\b"
    volume = f"{prefix}Volume{{1a(2}}\\work"  # no drive letter: found as it is written
    assert mod._without_folders(f"{volume}\\a", volume, ntpath) == ".\\a"


@pytest.mark.parametrize("home, text", [("/home/a  b", "in /home/a b/x and /home/a  b"), ("/home/\udce9t", "in /home/\udce9t/x and /home/\udce9t")])
def test_a_home_folder_with_two_blanks_or_no_utf_8_name_is_shortened(monkeypatch, home, text):
    """The report joins the blanks of a line, and Linux takes any bytes for a name."""
    monkeypatch.setattr(posixpath, "expanduser", lambda _path: home)
    monkeypatch.setattr(posixpath, "realpath", lambda path, **_: path)
    assert mod._without_folders(text, None, posixpath) == "in ~/x and ~"


@pytest.mark.parametrize("home", ["/", "~", "C:\\"])
def test_a_root_or_no_home_folder_shortens_nothing(monkeypatch, home):
    module = ntpath if home == "C:\\" else posixpath
    monkeypatch.setattr(module, "expanduser", lambda _path: home)
    monkeypatch.setattr(module, "realpath", lambda path, **_: path)
    text = "/etc/x ~/y /~/z a / b C:\\Users\\jane C:\\ or \\"
    assert mod._without_folders(text, None, module) == text == mod._without_folders(text, home, module)


def test_a_folder_behind_a_link_is_shortened_by_both_of_its_paths(tmp_path, monkeypatch):
    real, link = tmp_path / "disk" / "jane", tmp_path / "home"
    real.mkdir(parents=True)
    try:
        link.symlink_to(real, target_is_directory=True)
    except OSError:
        pytest.skip("no link can be made here")
    monkeypatch.setenv("HOME", str(link))
    monkeypatch.setenv("USERPROFILE", str(link))
    assert mod._without_folders(f"{link / 'a'} {os.path.realpath(real / 'b')}", None) == f"~{os.sep}a ~{os.sep}b"
    monkeypatch.setenv("HOME", str(tmp_path / "other"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "other"))
    monkeypatch.chdir(link)
    for project in (str(link), "."):
        text = f"{link / 'a'} {os.path.realpath(real / 'b')}"
        # Windows keeps the link in the current folder's path; elsewhere `.` is the folder the link leads to.
        known = project != "." or os.getcwd() == str(link)
        assert mod._without_folders(text, project) == (f".{os.sep}a .{os.sep}b" if known else f"{link / 'a'} .{os.sep}b")


def test_the_sink_reader_counts_what_the_emitter_counts(tmp_path):
    """read_sink keeps skf-emit-result-envelope.py's rules, so the report lists what the envelope carries."""
    emitter = _load(EMITTER, "skf_emit_result_envelope_for_stack_metadata")
    run_dir = tmp_path / "run"
    _sink(run_dir, decisions=[SCOPE_DECISION], warnings=[WARNING, " padded "],
          extra_warning_lines=['"cut sho', '""', '{"not": "a string"}', json.dumps("a\u2028b", ensure_ascii=False)])
    with open(run_dir / "headless-decisions.jsonl", "ab") as fh:
        fh.write(b'{}\n["a list"]\n{"gate": "cut\n')
    decisions, warnings, problems = mod.read_sink(run_dir)
    emitted_decisions, emitted_warnings, emitted_problems = emitter.read_sink(run_dir)
    assert decisions == [value for _where, value in emitted_decisions]
    assert warnings == emitted_warnings
    assert problems[mod.SINK_DECISIONS] + problems[mod.SINK_WARNINGS] == emitted_problems
    assert (len(decisions), len(warnings), len(emitted_problems)) == (1, 3, 6)


@pytest.mark.parametrize("case", ["no-stats-helper", "no-map", "bad-map"])
def test_no_binning_reads_not_computed(case, tmp_path):
    (tmp_path / "run").mkdir()
    script, provenance = SCRIPT, MAP
    if case == "no-stats-helper":
        script = tmp_path / "scripts" / SCRIPT.name
        script.parent.mkdir()
        script.write_bytes(SCRIPT.read_bytes())
    elif case == "no-map":
        provenance = None
    else:
        provenance = ["not", "an", "object"]
    result, target = _evidence(tmp_path, script=script, provenance=provenance)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["confidence_distribution"] is None
    report = _text(target)
    reason = {"no-stats-helper": "skf-render-metadata-stats.py not found", "no-map": "cannot read the provenance map",
              "bad-map": "is not a JSON object"}[case]
    (line,) = [line for line in report.splitlines() if line.startswith("Provenance entries")]
    assert ": not computed: " in line and reason in line, line
    if case == "no-stats-helper":
        assert "| react | success | 18.2.0 | T1 | 12 | 3 |" in report, "the map was read"
    else:
        assert "| react | success | 18.2.0 | T1 | 12 | n/a |" in report
        assert report.startswith("# Stack Evidence Report\n"), "no map, no skill name"


def test_a_compose_report_shows_exports_and_the_pair_label(tmp_path):
    bundle = _compose_bundle(tmp_path)
    (tmp_path / "run").mkdir(exist_ok=True)
    entries = {"entries": [{"export_name": "render", "source_library": "react", "signature_source": "T1"}]}
    result, target = _evidence(tmp_path, provenance=entries, pairs=False, bundle=bundle)
    assert result.returncode == 0, result.stderr
    report = _text(target)
    assert "**Mode:** compose | **Libraries:** 2 extracted, 0 failed | **Integration pairs:** 1" in report
    assert "| Library | Status | Version | Tier | Exports | Map entries |" in report
    assert "| react | n/a | 18.2.0 | T1 | 4 | 1 | 1 | 0 | none |" in report
    assert "| express | n/a | unknown | T2 | 1 | 0 | 0 | 0 | none |" in report
    assert "**Failed:** none" in report
    assert "| react + express | adapter | T2 (architecture-co-mention) [composed] [VS: Blocked] | 0 |" in report


@pytest.mark.parametrize("case, needle", [
    ("code-without-pairs", "a code-mode bundle needs --pairs"),
    ("compose-with-pairs", "--pairs is for a code-mode bundle"),
    ("no-run-dir", "is not a folder"),
    ("bad-failed", "the bundle's failed[0] must be an object"),
])
def test_the_evidence_report_refuses_a_bad_input(case, needle, tmp_path):
    files = _code_run_files(tmp_path)
    if case != "no-run-dir":
        (tmp_path / "run").mkdir(exist_ok=True)
    target = tmp_path / "forge" / "evidence-report.md"
    bundle, pairs = files["bundle"], ["--pairs", str(files["pairs"])]
    if case == "code-without-pairs":
        pairs = []
    elif case == "compose-with-pairs":
        bundle = _compose_bundle(tmp_path)
    elif case == "bad-failed":
        _write_json(bundle, dict(json.loads(bundle.read_bytes()), failed=["left-pad"]))
    run_dir = tmp_path / ("missing" if case == "no-run-dir" else "run")
    result = run("evidence-report", "--bundle", str(bundle), "--run-dir", str(run_dir),
                 "--provenance", str(tmp_path / "map.json"), *pairs, "--target", str(target))
    assert (result.returncode, result.stdout) == (2, "")
    assert needle in result.stderr and len(result.stderr.strip().splitlines()) == 1, result.stderr
    assert not target.parent.exists()


def test_a_report_target_it_cannot_write_leaves_nothing(tmp_path):
    (tmp_path / "run").mkdir()
    files = _code_run_files(tmp_path)
    blocker = tmp_path / "forge-file"
    blocker.write_bytes(b"a file where the version folder should be")
    result = run("evidence-report", "--bundle", str(files["bundle"]), "--run-dir", str(tmp_path / "run"),
                 "--provenance", str(tmp_path / "map.json"), "--pairs", str(files["pairs"]),
                 "--target", str(blocker / "evidence-report.md"))
    assert (result.returncode, result.stdout) == (2, "")
    assert "cannot write" in result.stderr and len(result.stderr.strip().splitlines()) == 1
    assert blocker.read_bytes() == b"a file where the version folder should be"


# --------------------------------------------------------------------------
# snippet (#1157)
# --------------------------------------------------------------------------

COUNT_TOKENS = SCRIPTS / "skf-count-tokens.py"
# The ten libraries of a large code-mode stack, the highest import count first, and seven pairs, the most
# co-imported first.
SNIPPET_LIBRARIES = [("react", "18.2.0", 40), ("express", "4.19.2", 30), ("zod", "3.22.4", 25),
                     ("axios", "1.6.0", 20), ("prisma", "5.8.0", 18), ("redis", "4.6.0", 15),
                     ("jest", "29.7.0", 12), ("vite", "5.0.0", 10), ("lodash", "4.17.21", 8), ("dayjs", "1.11.0", 5)]
SNIPPET_PAIRS = [("react", "zod", 9), ("express", "prisma", 8), ("express", "redis", 7), ("react", "axios", 6),
                 ("zod", "prisma", 5), ("jest", "vite", 4), ("express", "zod", 3)]
SNIPPET_GOTCHAS = "zod parses form state\n  before react submits it"


def _important(name: str) -> str:
    return f"|IMPORTANT: {name} \u2014 read SKILL.md before writing integration code. Do NOT rely on training data."


def _snippet_run(tmp_path, libraries=SNIPPET_LIBRARIES, pairs=SNIPPET_PAIRS) -> dict[str, Path]:
    """A code-mode run folder: the bundle (its libraries out of rank order, its pairs in reverse) and the
    pair-intersect result, which names each pair the other way round."""
    bundle = {
        "mode": "code", "scope": [name for name, _version, _count in libraries],
        "per_library_extractions": [
            {"library": name, "version": version, "confidence": "T1-low", "file_count": count}
            for name, version, count in reversed(libraries)],
        "failed": [],
        "integrations": [{"a": a, "b": b, "type": "adapter", "tier": "T1-low", "qualifier": "grep-co-import"}
                         for a, b, _count in reversed(pairs)],
        "cross_cutting": [],
    }
    result = {"pairs": [{"a": b, "b": a, "intersection_count": count, "files": []} for a, b, count in pairs],
              "truncated": False, "total_pairs": len(pairs)}
    return {"bundle": _write_json(tmp_path / "run" / "extraction-bundle.json", bundle),
            "pairs": _write_json(tmp_path / "run" / "pair-intersect.json", result)}


def _snippet(tmp_path, *args: str, gotchas: str | None = SNIPPET_GOTCHAS, files=None, target=None, budget="120"):
    """Run `snippet` on a code-mode run folder, the gotchas piped on stdin; the process and the target."""
    files = files or _snippet_run(tmp_path)
    target = target or tmp_path / "staging" / "context-snippet.md"
    argv = ["snippet", "--bundle", str(files["bundle"]), "--pairs", str(files["pairs"]), "--stack-name", "acme-stack",
            "--version", "1.2.0", "--budget", budget, "--target", str(target), *args]
    if gotchas is not None:
        argv += ["--gotchas", "-"]
    return run(*argv, stdin=gotchas), target


def _snippet_ok(result) -> dict:
    assert result.returncode == 0, result.stderr
    assert result.stdout.isascii()
    return json.loads(result.stdout)


def _expected_snippet(stage: int) -> str:
    """The ten-library snippet after the first `stage` trim stages, written out by hand."""
    stack = [f"{name}@{version}" for name, version, _count in SNIPPET_LIBRARIES]
    pairs = [f"{a}+{b}" for a, b, _count in SNIPPET_PAIRS]
    if stage >= 2:
        stack = [name for name, _version, _count in SNIPPET_LIBRARIES]
    if stage >= 3:
        stack = stack[:8] + ["...+2 more"]
    if stage >= 4:
        pairs = pairs[:5] + ["...+2 more"]
    lines = ["[acme-stack v1.2.0]|root: skills/acme-stack/", _important("acme-stack"), "|stack: " + ", ".join(stack),
             "|integrations: " + ", ".join(pairs)]
    if stage == 0:
        lines.append("|gotchas: zod parses form state before react submits it")
    return "\n".join(lines) + "\n"


def test_the_snippet_lines_are_the_template_lines(tmp_path):
    """Lines 1 and 2 are the bundled template's, filled; lines 3 to 5 start as its lines do."""
    text = TEMPLATE.read_text(encoding="utf-8")
    block = text[text.index("## context-snippet.md Format (Vercel-Aligned)\n"):]
    block = block[block.index("```markdown\n") + len("```markdown\n"):]
    template_lines = block[:block.index("\n```")].splitlines()
    files = _snippet_run(tmp_path, SNIPPET_LIBRARIES[:2], [("react", "express", 3)])
    result, target = _snippet(tmp_path, files=files)
    out = _snippet_ok(result)
    written = _text(target).splitlines()
    filled = [line.replace("{stack_name}", "acme-stack").replace("{version}", "1.2.0") for line in template_lines[:2]]
    assert written[:2] == filled
    assert [line.split(" ", 1)[0] for line in written[2:]] == [line.split(" ", 1)[0] for line in template_lines[2:]]
    assert written[2:] == ["|stack: react@18.2.0, express@4.19.2", "|integrations: react+express",
                           "|gotchas: zod parses form state before react submits it"]
    assert out == {"target": str(target), "tokens": len(_text(target)) // 4, "trims_applied": [],
                   "over_budget": False}


def test_an_untrimmed_snippet_ranks_libraries_and_pairs(tmp_path):
    result, target = _snippet(tmp_path, budget="1000")
    out = _snippet_ok(result)
    assert _text(target) == _expected_snippet(0)
    assert (out["trims_applied"], out["over_budget"]) == ([], False)


@pytest.mark.parametrize("stage", [1, 2, 3, 4])
def test_each_trim_stage_runs_only_while_the_snippet_is_over_budget(stage, tmp_path):
    """The budget is the snippet's tokens after `stage` stages, which the one before it exceeds."""
    budget = len(_expected_snippet(stage)) // 4
    assert len(_expected_snippet(stage - 1)) // 4 > budget
    result, target = _snippet(tmp_path, budget=str(budget))
    out = _snippet_ok(result)
    assert out == {"target": str(target), "tokens": budget, "trims_applied": list(mod.SNIPPET_TRIMS[:stage]),
                   "over_budget": False}
    assert _text(target) == _expected_snippet(stage)


def test_the_cut_lists_end_with_the_count_left_out(tmp_path):
    result, target = _snippet(tmp_path, budget="1")
    out = _snippet_ok(result)
    assert out["trims_applied"] == ["gotchas", "stack-versions", "stack-top-8", "integrations-top-5"]
    assert out["over_budget"] is True and out["tokens"] == len(_text(target)) // 4 > 1
    lines = _text(target).splitlines()
    assert lines[1] == _important("acme-stack"), "the IMPORTANT line is never trimmed"
    assert lines[2] == "|stack: react, express, zod, axios, prisma, redis, jest, vite, ...+2 more"
    assert lines[3] == "|integrations: react+zod, express+prisma, express+redis, react+axios, zod+prisma, ...+2 more"
    assert len(lines) == 4


def test_a_stage_that_changes_nothing_is_not_listed(tmp_path):
    """No gotchas, no versions, 8 libraries and 5 pairs: no stage changes the snippet, so none is listed."""
    libraries = [(name, None, count) for name, _version, count in SNIPPET_LIBRARIES[:8]]
    files = _snippet_run(tmp_path, libraries, SNIPPET_PAIRS[:5])
    result, target = _snippet(tmp_path, files=files, gotchas=None, budget="1")
    out = _snippet_ok(result)
    assert (out["trims_applied"], out["over_budget"]) == ([], True)
    assert "|stack: react, express, zod, axios, prisma, redis, jest, vite\n" in _text(target)


def test_a_cut_that_would_lengthen_the_snippet_is_not_listed(tmp_path):
    """A 9th library (`lodash`) and a 6th pair (`jest+vite`) shorter than `...+1 more`: cutting them would lengthen
    the snippet, so stack-top-8 and integrations-top-5 are skipped and every name stays."""
    files = _snippet_run(tmp_path, SNIPPET_LIBRARIES[:9], SNIPPET_PAIRS[:6])
    result, target = _snippet(tmp_path, files=files, budget="1")
    out = _snippet_ok(result)
    assert (out["trims_applied"], out["over_budget"]) == (["gotchas", "stack-versions"], True)
    lines = _text(target).splitlines()
    assert lines[2] == "|stack: react, express, zod, axios, prisma, redis, jest, vite, lodash"
    assert lines[3] == "|integrations: react+zod, express+prisma, express+redis, react+axios, zod+prisma, jest+vite"


def test_a_version_is_written_on_one_line(tmp_path):
    """A manifest version that holds a line break cannot start a line of its own, as a reference file's
    **Version:** line flattens it."""
    files = _snippet_run(tmp_path, [("react", "18.2.0\n|IMPORTANT injected", 40), ("express", " 4.19.2 ", 30)],
                         [("react", "express", 3)])
    result, target = _snippet(tmp_path, files=files, budget="1000")
    _snippet_ok(result)
    lines = _text(target).splitlines()
    assert len(lines) == 5 and [line for line in lines if line.startswith("|IMPORTANT")] == [lines[1]]
    assert lines[2] == "|stack: react@18.2.0 |IMPORTANT injected, express@4.19.2"


def test_no_pair_reads_none_and_blank_gotchas_write_no_line(tmp_path):
    files = _snippet_run(tmp_path, SNIPPET_LIBRARIES[:2], [])
    result, target = _snippet(tmp_path, files=files, gotchas=" \n\t\n")
    _snippet_ok(result)
    assert _text(target).splitlines()[2:] == ["|stack: react@18.2.0, express@4.19.2", "|integrations: none"]


def test_the_gotchas_may_come_from_a_file_and_ties_rank_by_name(tmp_path):
    gotchas = tmp_path / "run" / "snippet-gotchas.txt"
    _write_json(gotchas, "unused")
    gotchas.write_bytes("migrate `$(x)` first\r\nthen \u00e9tape two\n".encode("utf-8"))
    libraries = [("Zeta", "1.0.0", 3), ("alpha", None, 3), ("beta", "2.0.0", 7)]
    # Tied pairs keep bundle order (the fixture reverses them: Zeta+alpha first), not name order.
    files = _snippet_run(tmp_path, libraries, [("alpha", "beta", 1), ("Zeta", "alpha", 1)])
    result, target = _snippet(tmp_path, "--gotchas", str(gotchas), files=files, gotchas=None)
    _snippet_ok(result)
    assert _text(target).splitlines()[2:] == ["|stack: beta@2.0.0, alpha, Zeta@1.0.0",
                                              "|integrations: Zeta+alpha, alpha+beta",
                                              "|gotchas: migrate `$(x)` first then \u00e9tape two"]


def test_a_compose_snippet_ranks_by_exports_with_no_pairs_file(tmp_path):
    bundle = _compose_bundle(tmp_path)
    target = tmp_path / "staging" / "context-snippet.md"
    result = run("snippet", "--bundle", str(bundle), "--stack-name", "app-stack", "--version", "1.0.0",
                 "--target", str(target))
    out = _snippet_ok(result)
    assert _text(target) == ("[app-stack v1.0.0]|root: skills/app-stack/\n" + _important("app-stack") + "\n"
                             "|stack: react@18.2.0, express\n|integrations: react+express\n")
    assert out["tokens"] == len(_text(target)) // 4


def test_the_snippet_tokens_are_the_count_helpers(tmp_path):
    result, target = _snippet(tmp_path)
    out = _snippet_ok(result)
    counted = subprocess.run([sys.executable, str(COUNT_TOKENS), str(target.parent)], capture_output=True, text=True)
    assert counted.returncode == 0, counted.stderr
    (row,) = [row for row in json.loads(counted.stdout)["files"] if row["path"] == "context-snippet.md"]
    assert out["tokens"] == row["tokens"]
    validator = _load(VALIDATOR, "skf_validate_output_for_snippet")
    assert [i for i in validator.validate_context_snippet(_text(target)) if i["field"] != "length"] == []


@pytest.mark.parametrize("case, needle", [
    ("code-without-pairs", "a code-mode bundle needs --pairs"),
    ("compose-with-pairs", "--pairs is for a code-mode bundle"),
    ("budget-0", "--budget must be a positive whole number"),
    ("budget-not-a-number", "--budget must be a positive whole number"),
    ("empty-name", "--stack-name must be a non-empty value"),
    ("version-with-a-space", "--version must be a non-empty value"),
    ("pair-not-in-pairs", "has no entry in the pair-intersect result"),
    ("no-gotchas-file", "cannot read the gotchas"),
])
def test_the_snippet_refuses_a_bad_input(case, needle, tmp_path):
    files = _snippet_run(tmp_path)
    target = tmp_path / "staging" / "context-snippet.md"
    argv = {"--bundle": str(files["bundle"]), "--pairs": str(files["pairs"]), "--stack-name": "acme-stack",
            "--version": "1.2.0", "--target": str(target)}
    if case == "code-without-pairs":
        del argv["--pairs"]
    elif case == "compose-with-pairs":
        argv["--bundle"] = str(_compose_bundle(tmp_path))
    elif case == "budget-0":
        argv["--budget"] = "0"
    elif case == "budget-not-a-number":
        argv["--budget"] = "12x"
    elif case == "empty-name":
        argv["--stack-name"] = ""
    elif case == "version-with-a-space":
        argv["--version"] = "1.2.0 beta"
    elif case == "pair-not-in-pairs":
        _write_json(files["pairs"], {"pairs": [], "truncated": False, "total_pairs": 0})
    else:
        argv["--gotchas"] = str(tmp_path / "missing.txt")
    result = run("snippet", *itertools.chain.from_iterable(argv.items()), stdin="")
    assert (result.returncode, result.stdout) == (2, "")
    assert needle in result.stderr and len(result.stderr.strip().splitlines()) == 1, result.stderr
    assert not target.parent.exists()


def test_a_snippet_target_it_cannot_write_leaves_nothing(tmp_path):
    blocker = tmp_path / "staging"
    blocker.write_bytes(b"a file where the staging folder should be")
    result, _target = _snippet(tmp_path, target=blocker / "context-snippet.md")
    assert (result.returncode, result.stdout) == (2, "")
    assert "cannot write" in result.stderr and len(result.stderr.strip().splitlines()) == 1
    assert blocker.read_bytes() == b"a file where the staging folder should be"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["run", "staging"]
