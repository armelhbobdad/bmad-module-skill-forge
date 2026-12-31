#!/usr/bin/env python3
"""Tests for skills/skf-test-skill/scripts/gap-ledger.py.

The JSON ledger test-skill's stages append their gaps to, which the hard gate
counts and the Gap Report is rendered from:
  - append: validation (all or nothing), id assignment, derived group and
    stage, dedupe on a re-run (two exports that share a title and a source
    stay two gaps), a stage recorded with no records, the three input
    shapes, --input, a byte order mark on stdin, a corrupt ledger left
    untouched
  - overlapping appends: parallel appends keep every record they report,
    a held lock makes an append wait and then fail with LEDGER_LOCKED, a
    failed write leaves no temp file, a lock file Windows refuses to open
    while it is being removed is retried until the lock deadline and then
    LEDGER_LOCKED naming the refusal, and a refusal off Windows, with
    nothing at the lock path or with a folder there is WRITE_FAILED
  - render: severity order, counts, the Remediation Summary (each row's
    effort from the categories of its gaps, with their counts, #1047), the
    Gap Entry lines, --heading, the clean pass, errors on stderr only, the
    group taken from the category
  - summary and categories
  - append --from: each adapter's records (coverage, guards, numerator,
    metadata-coherence, provenance-line, coherence and structure, the
    last over the scanner's real results), their titles, Sources and
    `export`, the refusals (an option or an --input count a kind does not
    read, a result of another shape), a rerun recorded once, and the
    coverage-check §5b and coherence-check §6 calls run as written
  - documented extras (#678): a stale name with a Python or TS/JS
    `defined_at`, given a surface built from an extraction that does not
    list it outside scope, is an Info `observation` asking no change, its
    issue naming the line that documents it and its remediation saying
    whether its signature was scored; no surface, a surface without an
    extraction or `excluded`, a rescope, a dotted name or a `defined_at`
    that is no Python or TS/JS `file:line` keeps it Medium, a fabricated
    name stays Critical, a malformed `excluded` is invalid input, the
    `defined_at` extensions are pinned to the verifier's, and the
    coverage-check §5b call records one; a homonym (no `defined_at`,
    several `declared_in` files) is one when its forms' own citations at
    their inventory `at` (#1077, every form counted and each reading the
    name's other places in its file, read before a line that names it only
    as another export's type argument, on the #969 path too), else the
    skill's `[AST:]`/`[SRC:]`
    citations on a line naming it (a table row's in its own cells, never
    in the next row, #1066), cite exactly one of those files, or
    only a package's `__init__.py` and a module of its name in that
    folder (#1012, at the package), its issue naming the reading that
    picked it, and
    stays Medium when they cite any other two or none (forms that cite
    two between them keep it Medium, a citation the skill's lines miss
    counted; a form that cites none, or no usable `at`, leaves the skill's
    lines to decide),
    without --skill-dir, or with
    a `declared_in` that is not a list of several `file:line` items
  - a name cited at another package's `export *` (#1005): a stale name
    with no `defined_at` whose skill citations cite a file the surface's
    `unresolvedStars` lists is an Info `observation` `Not checked by
    script: {name} (another package's export *)` at the documenting line,
    naming each star and asking no change, beside the Deep tier's `Not
    checked by script: {name}` score-signatures.py records (#1084);
    another cited file, a file only the next table row cites (#1066), no
    --skill-dir, a missing or malformed list, a `defined_at`, a rescope or
    a fabricated name keeps its gap; a map entry at the star's own line
    (#1070, classify-stale's `star`, matched by file and module) makes
    that observation, fabricated or not, with or without --skill-dir,
    naming the entry's file and line, unless the skill's citations give
    the star (#1005's record, naming beside it a star the entry cites
    that they do not give) or the brief scopes the name out (its Medium);
    an entry at another line, a module or file no star lists, or a
    missing or malformed `entries`, `star` or list keeps the name Critical
  - an inflated `scope.include` union (#795): when the inflation guard
    fires on the set the barrel branch counts, its undocumented names are
    one Medium `denominator-inflation` gap at the brief listing at most 50
    of them; a stale name the brief scopes out (#796) is a Medium
    `stale-documentation` gap naming its file and the brief, unless its
    only row is a namespace's member named like its namespace (#969) in
    a file other than the one the source declares the name in, which
    the Scoped Out list still names
  - a stale name's issue (#923): every kind opens with the line that
    documents the name, in SKILL.md or a reference file, else with `the
    skill`, never a bare `SKILL.md`, while a fabricated name's Source stays
    the file its provenance cites
  - the line that documents a stale name (#922, #966, #972): the first
    that writes it as an export (its floor origin, else a heading or an
    export table's first cell, else a code span that is the name or opens
    its call, else a fenced declaration, else a whole quoted string in a
    fenced block such as an `__all__` item), in SKILL.md or any reference
    file, nested ones included; never the frontmatter, a bare word, a span
    that holds the name among other words, a quoted string in prose or
    holding other words, a fence in an HTML comment or a data block; an
    unreadable input is skipped, and the floor is read once
  - a name written only as a module path (#1011): a code span that is a
    dotted path ending in the name once a call's `(` is cut documents it,
    below an exact span and above a fenced declaration (a heading's or
    export-table first cell's text that is one ranks with a heading, #1041);
    a path ending in another name, or one among other words, documents
    nothing
  - a module-qualified export (#1041): a heading's or export-table first
    cell's code span or text that is such a path once floor's cuts are
    made ranks with a heading of the name, and a code span that calls the
    name after an assignment, `await`, `new` or a module ranks with a
    span of the name, so an earlier bare span no longer wins; a call with
    a space or type arguments before its `(`, or none, documents nothing
  - a module path's module (#1011 and #1041 review): a dotted path keys
    its last segment only when its first segment is a module the skill's
    fenced code imports (`import pkg`, `from pkg.x import y`, `import a.b
    as c`, `import * as ns from`), so a type's method row, a receiver's
    call or an attribute access (`Client.connect()`, `client.connect(url)`,
    `store.state`) never outranks the line that documents the name
  - a not-covered sentence (#1080): a sentence of a heading or a prose
    block that says the skill does not cover a name (`out of scope for
    this skill`, `not covered here`, any case, outside its code spans)
    keys nothing, so a later line that writes the name documents it, and
    a name written only there is documented nowhere; a sentence ends at
    `.`, `!` or `?` before whitespace or at a table row's unescaped `|`,
    never inside a code span, so the line's other sentences and the row's
    other cells still document theirs
  - a stale name's line from the inventory (#1006): the first `at` the
    --inventory result gives an entry of the name that is no `method`
    (SKILL.md's, then by path, then the lowest line) is its Source, its
    Issue's line and the line its remediation names, a scoped-out name's
    too, and a fabricated name's Issue line; a line a tier finds wins only
    when the inventory records it too, or records none, and an inventory
    that is no object with an `exports` list is refused
  - an aliased name's provenance line (#911): with --stale, an unverified
    line of a name classify-stale marks `aliased` names the alias and asks
    to record the rename if no other entry already has its `export_name`,
    the renamed name else a phrase standing for it, else to cite the
    alias; an alias of `default` only cites the alias line; an entry at
    another package's `export *` line (#1070) asks no change unless that
    package lacks the name; any other
    record keeps its text, and a --stale that is not a list is refused
"""

from __future__ import annotations

import doctest
import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

SCRIPT = (
    Path(__file__).resolve().parents[2]
    / "skills"
    / "skf-test-skill"
    / "scripts"
    / "gap-ledger.py"
)

spec = importlib.util.spec_from_file_location("gap_ledger", SCRIPT)
mod = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(mod)

RUN_ID = "20260930T101010Z-4242-ab12"

# A process that appends each --input file in turn through main(), once the
# test releases it, and prints the ids it was told it appended.
APPEND_WORKER = textwrap.dedent(
    """
    import contextlib, importlib.util, io, json, sys
    spec = importlib.util.spec_from_file_location("gap_ledger", sys.argv[1])
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    ledger, inputs = sys.argv[2], sys.argv[3:]
    sys.stdin.readline()
    sys.stdin = io.StringIO()
    appended = []
    for path in inputs:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = mod.main(["append", "--ledger", ledger, "--stage", "coverage-check", "--input", path])
        assert code == 0, out.getvalue()
        appended += json.loads(out.getvalue())["appended"]
    print(json.dumps(appended))
    """
)

# A process that holds the append lock until it reads a line.
LOCK_HOLDER = textwrap.dedent(
    """
    import importlib.util, sys
    from pathlib import Path
    spec = importlib.util.spec_from_file_location("gap_ledger", sys.argv[1])
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    with mod.ledger_lock(Path(sys.argv[2])):
        print("locked", flush=True)
        sys.stdin.readline()
    """
)


def run(*args: str, stdin: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        input=stdin,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def record(**overrides) -> dict:
    base = {
        "severity": "High",
        "category": "broken-reference",
        "title": "Reference to missing file",
        "source": "SKILL.md:12",
        "remediation": "Point the link at `references/api.md`.",
    }
    base.update(overrides)
    return base


def append(ledger: Path, stage: str, records) -> subprocess.CompletedProcess:
    return run("append", "--ledger", str(ledger), "--stage", stage, stdin=json.dumps(records))


def refuse_lock_open(monkeypatch: pytest.MonkeyPatch, times: int | None = None) -> list[str]:
    """Make opening a `.skf-lock` file raise PermissionError, as Windows does
    while the append that held it is removing it: the first `times` opens, or
    every open when `times` is None. Other opens go through. Returns the lock
    paths opened, refused or not. A retry that outlives its deadline fails the
    test after a few hundred opens instead of hanging it."""
    real_open = mod.os.open
    calls: list[str] = []

    def flaky_open(path, flags, *args, **kwargs):
        if os.fspath(path).endswith(".skf-lock"):
            calls.append(os.fspath(path))
            if len(calls) > 300:
                raise AssertionError(f"{len(calls)} opens of {os.fspath(path)}: the retry ignores its deadline")
            if times is None or len(calls) <= times:
                raise PermissionError(13, "Permission denied", os.fspath(path))
        return real_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(mod.os, "open", flaky_open)
    return calls


def pending_lock_file(ledger: Path) -> Path:
    """The ledger's lock file, left in place as a file whose removal is pending."""
    lock = ledger.with_name(ledger.name + ".skf-lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_bytes(b"")
    return lock


@pytest.fixture
def ledger(tmp_path: Path) -> Path:
    return tmp_path / "1.0.0" / f"test-findings-{RUN_ID}.json"


def test_embedded_doctests_pass():
    results = doctest.testmod(mod, verbose=False)
    assert results.failed == 0, f"{results.failed} doctest(s) failed"


# --------------------------------------------------------------------------
# append
# --------------------------------------------------------------------------


class TestAppend:
    def test_creates_the_ledger_with_ids_group_and_stage(self, ledger: Path):
        proc = append(
            ledger,
            "coverage-check",
            [
                record(severity="critical", category="signature-mismatch", title="formatDate", source="src/a.ts:4"),
                record(severity="Medium", category="missing-export", title="parseDate", export="parseDate"),
            ],
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
        out = json.loads(proc.stdout)
        assert out["status"] == "ok"
        assert out["appended"] == ["GAP-001", "GAP-002"]
        assert out["record_count"] == 2
        data = json.loads(ledger.read_text(encoding="utf-8"))
        assert data["schema_version"] == 1
        assert data["run_id"] == RUN_ID
        assert data["stages"] == ["coverage-check"]
        first, second = data["records"]
        assert first == {
            "id": "GAP-001",
            "severity": "Critical",
            "category": "signature-mismatch",
            "group": "Coverage",
            "title": "formatDate",
            "source": "src/a.ts:4",
            "remediation": "Point the link at `references/api.md`.",
            "stage": "coverage-check",
        }
        assert second["export"] == "parseDate"
        assert second["severity"] == "Medium"

    def test_ids_continue_across_stages(self, ledger: Path):
        append(ledger, "coverage-check", [record(title="one")])
        proc = append(ledger, "coherence-check", [record(title="two"), record(title="three")])
        assert json.loads(proc.stdout)["appended"] == ["GAP-002", "GAP-003"]
        data = json.loads(ledger.read_text(encoding="utf-8"))
        assert data["stages"] == ["coverage-check", "coherence-check"]
        assert [r["stage"] for r in data["records"]] == ["coverage-check", "coherence-check", "coherence-check"]

    def test_rerun_of_a_stage_adds_no_duplicate(self, ledger: Path):
        records = [record(title="one"), record(title="two")]
        append(ledger, "coherence-check", records)
        proc = append(ledger, "coherence-check", records + [record(title="three")])
        out = json.loads(proc.stdout)
        assert out["appended"] == ["GAP-003"]
        assert out["duplicates"] == ["GAP-001", "GAP-002"]
        data = json.loads(ledger.read_text(encoding="utf-8"))
        assert len(data["records"]) == 3
        assert data["stages"] == ["coherence-check"]

    def test_duplicates_within_one_batch_are_kept_once(self, ledger: Path):
        proc = append(ledger, "coverage-check", [record(), record(remediation="Another wording.")])
        out = json.loads(proc.stdout)
        assert out["appended"] == ["GAP-001"]
        assert out["duplicates"] == ["GAP-001"]

    def test_exports_that_share_a_title_and_source_stay_two_gaps(self, ledger: Path):
        gaps = [
            record(severity="Medium", category="missing-export", title="Undocumented export", source="src/index.ts", export=name)
            for name in ("parseDate", "formatDate")
        ]
        out = json.loads(append(ledger, "coverage-check", gaps).stdout)
        assert out["appended"] == ["GAP-001", "GAP-002"]
        assert out["duplicates"] == []
        rerun = json.loads(append(ledger, "coverage-check", gaps).stdout)
        assert rerun["appended"] == []
        assert rerun["duplicates"] == ["GAP-001", "GAP-002"]
        rendered = run("render", "--ledger", str(ledger)).stdout
        assert "**Export:** parseDate" in rendered
        assert "**Export:** formatDate" in rendered

    def test_empty_list_records_the_stage(self, ledger: Path):
        proc = append(ledger, "coverage-check", [])
        assert proc.returncode == 0
        data = json.loads(ledger.read_text(encoding="utf-8"))
        assert data["stages"] == ["coverage-check"]
        assert data["records"] == []

    def test_single_object_and_records_wrapper(self, ledger: Path):
        assert append(ledger, "coverage-check", record(title="one")).returncode == 0
        assert append(ledger, "coherence-check", {"records": [record(title="two")]}).returncode == 0
        data = json.loads(ledger.read_text(encoding="utf-8"))
        assert [r["title"] for r in data["records"]] == ["one", "two"]

    def test_input_file(self, ledger: Path, tmp_path: Path):
        source = tmp_path / "records.json"
        source.write_text(json.dumps([record()]), encoding="utf-8")
        proc = run("append", "--ledger", str(ledger), "--stage", "coverage-check", "--input", str(source))
        assert proc.returncode == 0, proc.stdout
        assert json.loads(proc.stdout)["appended"] == ["GAP-001"]

    def test_byte_order_mark_on_stdin(self, ledger: Path):
        proc = run("append", "--ledger", str(ledger), "--stage", "coverage-check", stdin="\ufeff" + json.dumps([record()]))
        assert proc.returncode == 0, proc.stdout
        assert json.loads(proc.stdout)["appended"] == ["GAP-001"]

    def test_whitespace_is_normalized(self, ledger: Path):
        append(ledger, "coverage-check", [record(title="  two\n words ", source=" SKILL.md:3 ", issue="  ")])
        rec = json.loads(ledger.read_text(encoding="utf-8"))["records"][0]
        assert rec["title"] == "two words"
        assert rec["source"] == "SKILL.md:3"
        assert "issue" not in rec

    def test_non_ascii_round_trip(self, ledger: Path):
        append(ledger, "coverage-check", [record(title="Documenter l'export \u00e9t\u00e9")])
        rec = json.loads(ledger.read_text(encoding="utf-8"))["records"][0]
        assert rec["title"] == "Documenter l'export \u00e9t\u00e9"

    @pytest.mark.parametrize(
        ("bad", "fragment"),
        [
            (record(severity="Severe"), "unknown severity"),
            (record(category="missing-docs"), "unknown category"),
            ({k: v for k, v in record().items() if k != "remediation"}, "missing required field 'remediation'"),
            (record(id="GAP-007"), "assigned by the ledger"),
            (record(group="Coverage"), "assigned by the ledger"),
            (record(remedation="typo"), "unknown field"),
            (record(title=3), "'title' must be a string"),
            (record(title="   "), "'title' must not be empty"),
            (record(export=["a"]), "'export' must be a string"),
            ("not an object", "must be a JSON object"),
        ],
    )
    def test_invalid_record_writes_nothing(self, ledger: Path, bad, fragment: str):
        proc = append(ledger, "coverage-check", [record(title="good"), bad])
        assert proc.returncode == 2
        out = json.loads(proc.stdout)
        assert out["code"] == "INVALID_RECORD"
        assert out["errors"][0]["index"] == 1
        assert fragment in out["errors"][0]["error"]
        assert not ledger.exists()

    def test_invalid_record_leaves_an_existing_ledger_unchanged(self, ledger: Path):
        append(ledger, "coverage-check", [record()])
        before = ledger.read_bytes()
        proc = append(ledger, "coherence-check", [record(severity="nope")])
        assert proc.returncode == 2
        assert ledger.read_bytes() == before

    def test_malformed_json_input(self, ledger: Path):
        proc = run("append", "--ledger", str(ledger), "--stage", "coverage-check", stdin="[{")
        assert proc.returncode == 2
        assert json.loads(proc.stdout)["code"] == "INVALID_INPUT"

    def test_stage_must_be_a_slug(self, ledger: Path):
        proc = append(ledger, "Coverage Check", [])
        assert proc.returncode == 2
        assert json.loads(proc.stdout)["code"] == "INVALID_INPUT"

    def test_corrupt_ledger_is_not_overwritten(self, ledger: Path):
        ledger.parent.mkdir(parents=True)
        ledger.write_text("{not json", encoding="utf-8")
        proc = append(ledger, "coverage-check", [record()])
        assert proc.returncode == 1
        assert json.loads(proc.stdout)["code"] == "LEDGER_INVALID"
        assert ledger.read_text(encoding="utf-8") == "{not json"

    def test_no_temp_or_lock_file_is_left_behind(self, ledger: Path):
        append(ledger, "coverage-check", [record()])
        append(ledger, "coherence-check", [record(title="two")])
        assert sorted(p.name for p in ledger.parent.iterdir()) == [ledger.name]


# --------------------------------------------------------------------------
# Overlapping appends
# --------------------------------------------------------------------------


class TestOverlappingAppends:
    def test_parallel_appends_keep_every_record_they_report(self, ledger: Path, tmp_path: Path):
        workers, per_worker = 8, 10
        procs = []
        for w in range(workers):
            inputs = []
            for k in range(per_worker):
                source = tmp_path / f"records-{w}-{k}.json"
                source.write_text(json.dumps([record(title=f"gap {w}-{k}")]), encoding="utf-8")
                inputs.append(str(source))
            procs.append(
                subprocess.Popen(
                    [sys.executable, "-c", APPEND_WORKER, str(SCRIPT), str(ledger), *inputs],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                )
            )
        for proc in procs:  # every worker is started: release them together
            proc.stdin.write("go\n")
            proc.stdin.flush()
        reported: list[str] = []
        for proc in procs:
            out, err = proc.communicate(timeout=120)
            assert proc.returncode == 0, err
            reported += json.loads(out)
        data = json.loads(ledger.read_text(encoding="utf-8"))
        assert len(reported) == len(set(reported)) == workers * per_worker
        assert sorted(r["id"] for r in data["records"]) == sorted(reported)
        assert len({r["title"] for r in data["records"]}) == workers * per_worker
        assert sorted(p.name for p in ledger.parent.iterdir()) == [ledger.name]

    def test_a_rename_windows_refuses_for_a_moment_is_retried(self, ledger: Path, monkeypatch: pytest.MonkeyPatch):
        # Windows refuses os.replace while another process (a virus scanner,
        # the indexer) holds the just-written ledger open; the append retries.
        real_replace = mod.os.replace
        calls = []

        def flaky_replace(src, dst):
            calls.append(dst)
            if len(calls) < 3:
                raise PermissionError(13, "Access is denied", str(dst))
            return real_replace(src, dst)

        monkeypatch.setattr(mod, "_IS_WINDOWS", True)
        monkeypatch.setattr(mod.os, "replace", flaky_replace)
        data = mod.new_ledger(ledger)
        mod.append_records(data, "coverage-check", [record(title="retried")])
        mod.save_ledger(ledger, data)
        assert len(calls) == 3
        assert [r["title"] for r in json.loads(ledger.read_text(encoding="utf-8"))["records"]] == ["retried"]
        assert sorted(p.name for p in ledger.parent.iterdir()) == [ledger.name]

    def test_a_rename_refused_past_the_wait_fails_and_leaves_no_temp_file(self, ledger: Path, monkeypatch: pytest.MonkeyPatch):
        def refused(src, dst):
            raise PermissionError(13, "Access is denied", str(dst))

        monkeypatch.setattr(mod, "_IS_WINDOWS", True)
        monkeypatch.setattr(mod, "_REPLACE_WAIT_SECONDS", 0.05)
        monkeypatch.setattr(mod.os, "replace", refused)
        data = mod.new_ledger(ledger)
        with pytest.raises(PermissionError):
            mod.save_ledger(ledger, data)
        assert not ledger.exists() and list(ledger.parent.glob("*.skf-tmp")) == []

    def test_a_lock_file_windows_refuses_for_a_moment_is_retried(
        self, ledger: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ):
        # Windows refuses to open the lock file while the append that held it
        # is removing it; the append retries.
        source = tmp_path / "records.json"
        source.write_text(json.dumps([record(title="retried")]), encoding="utf-8")
        pending_lock_file(ledger)
        monkeypatch.setattr(mod, "_IS_WINDOWS", True)
        calls = refuse_lock_open(monkeypatch, times=2)
        args = ["append", "--ledger", str(ledger), "--stage", "coverage-check", "--input", str(source)]
        assert mod.main(args) == 0
        assert json.loads(capsys.readouterr().out)["appended"] == ["GAP-001"]
        assert len(calls) == 3
        assert [r["title"] for r in json.loads(ledger.read_text(encoding="utf-8"))["records"]] == ["retried"]
        assert sorted(p.name for p in ledger.parent.iterdir()) == [ledger.name]

    def test_a_lock_file_windows_keeps_refusing_is_ledger_locked(
        self, ledger: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ):
        append(ledger, "coverage-check", [record(title="before")])
        before = ledger.read_bytes()
        source = tmp_path / "records.json"
        source.write_text(json.dumps([record(title="after")]), encoding="utf-8")
        lock = pending_lock_file(ledger)
        monkeypatch.setattr(mod, "_IS_WINDOWS", True)
        monkeypatch.setattr(mod, "LOCK_TIMEOUT_SECONDS", 0.2)
        calls = refuse_lock_open(monkeypatch)
        args = ["append", "--ledger", str(ledger), "--stage", "coherence-check", "--input", str(source)]
        started = time.monotonic()
        assert mod.main(args) == 1
        assert time.monotonic() - started >= 0.2
        out = json.loads(capsys.readouterr().out)
        assert out["code"] == "LEDGER_LOCKED"
        assert out["error"].startswith(f"another append held {lock} for more than 0.2 s (last open refused: ")
        assert "Permission denied" in out["error"]
        assert len(calls) > 1
        assert ledger.read_bytes() == before
        assert sorted(p.name for p in ledger.parent.iterdir()) == sorted([ledger.name, lock.name])

    def test_a_refused_lock_file_off_windows_is_a_write_failure(
        self, ledger: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ):
        source = tmp_path / "records.json"
        source.write_text(json.dumps([record()]), encoding="utf-8")
        pending_lock_file(ledger)
        monkeypatch.setattr(mod, "_IS_WINDOWS", False)
        calls = refuse_lock_open(monkeypatch)
        args = ["append", "--ledger", str(ledger), "--stage", "coverage-check", "--input", str(source)]
        assert mod.main(args) == 1
        assert json.loads(capsys.readouterr().out)["code"] == "WRITE_FAILED"
        assert len(calls) == 1
        assert not ledger.exists()

    def test_a_refusal_with_no_lock_file_is_a_write_failure(
        self, ledger: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ):
        # Nothing at the lock path: the folder refuses the new file (an ACL, a
        # read-only folder), which no wait cures. One more open at once tells
        # it from a removal that ended just now.
        source = tmp_path / "records.json"
        source.write_text(json.dumps([record()]), encoding="utf-8")
        monkeypatch.setattr(mod, "_IS_WINDOWS", True)
        calls = refuse_lock_open(monkeypatch)
        args = ["append", "--ledger", str(ledger), "--stage", "coverage-check", "--input", str(source)]
        assert mod.main(args) == 1
        out = json.loads(capsys.readouterr().out)
        assert out["code"] == "WRITE_FAILED" and "Permission denied" in out["error"]
        assert len(calls) == 2
        assert not ledger.exists()

    def test_a_refusal_with_a_folder_at_the_lock_path_is_a_write_failure(
        self, ledger: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ):
        source = tmp_path / "records.json"
        source.write_text(json.dumps([record()]), encoding="utf-8")
        ledger.with_name(ledger.name + ".skf-lock").mkdir(parents=True)
        monkeypatch.setattr(mod, "_IS_WINDOWS", True)
        calls = refuse_lock_open(monkeypatch)
        args = ["append", "--ledger", str(ledger), "--stage", "coverage-check", "--input", str(source)]
        assert mod.main(args) == 1
        out = json.loads(capsys.readouterr().out)
        assert out["code"] == "WRITE_FAILED" and "Permission denied" in out["error"]
        assert len(calls) == 1
        assert not ledger.exists()

    def test_a_held_lock_makes_an_append_wait_then_fail(
        self, ledger: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ):
        append(ledger, "coverage-check", [record(title="before")])
        before = ledger.read_bytes()
        source = tmp_path / "records.json"
        source.write_text(json.dumps([record(title="after")]), encoding="utf-8")
        args = ["append", "--ledger", str(ledger), "--stage", "coherence-check", "--input", str(source)]
        holder = subprocess.Popen(
            [sys.executable, "-c", LOCK_HOLDER, str(SCRIPT), str(ledger)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )
        try:
            assert holder.stdout.readline().strip() == "locked"
            with pytest.raises(mod.LedgerError) as exc:
                with mod.ledger_lock(ledger, timeout=0.2):
                    pass
            assert exc.value.code == "LEDGER_LOCKED"
            monkeypatch.setattr(mod, "LOCK_TIMEOUT_SECONDS", 0.2)
            assert mod.main(args) == 1
            assert json.loads(capsys.readouterr().out)["code"] == "LEDGER_LOCKED"
            assert ledger.read_bytes() == before
        finally:
            holder.communicate("release\n", timeout=30)
        # The holder is gone and so is its lock.
        assert mod.main(args) == 0
        assert json.loads(capsys.readouterr().out)["appended"] == ["GAP-002"]

    def test_a_failed_write_leaves_the_ledger_and_no_temp_file(self, ledger: Path, monkeypatch: pytest.MonkeyPatch):
        append(ledger, "coverage-check", [record()])
        before = ledger.read_bytes()

        def refuse(src, dst):
            raise OSError("disk full")

        monkeypatch.setattr(mod.os, "replace", refuse)
        with pytest.raises(OSError):
            mod.save_ledger(ledger, mod.load_ledger(ledger))
        assert ledger.read_bytes() == before
        assert sorted(p.name for p in ledger.parent.iterdir()) == [ledger.name]


# --------------------------------------------------------------------------
# render
# --------------------------------------------------------------------------


def _mixed_ledger(ledger: Path) -> None:
    append(
        ledger,
        "coverage-check",
        [
            record(severity="Medium", category="missing-export", title="parseDate undocumented"),
            record(severity="Critical", category="signature-mismatch", title="formatDate signature", export="formatDate"),
        ],
    )
    append(
        ledger,
        "coherence-check",
        [
            record(severity="High", category="inaccurate-reference", title="Type not exported", issue="The type is internal."),
            record(severity="Info", category="discovery", title="Discovery skipped"),
        ],
    )


class TestRender:
    def test_orders_by_severity_then_id(self, ledger: Path):
        _mixed_ledger(ledger)
        proc = run("render", "--ledger", str(ledger))
        assert proc.returncode == 0, proc.stderr
        headings = [line for line in proc.stdout.splitlines() if line.startswith("### GAP-")]
        assert headings == [
            "### GAP-002: formatDate signature",
            "### GAP-003: Type not exported",
            "### GAP-001: parseDate undocumented",
            "### GAP-004: Discovery skipped",
        ]

    def test_totals_and_summary_table(self, ledger: Path):
        _mixed_ledger(ledger)
        text = run("render", "--ledger", str(ledger)).stdout
        assert "**Total Gaps:** 4" in text
        assert "**Blocking (Critical + High):** 2" in text
        assert "**Non-blocking (Medium + Low + Info):** 2" in text
        assert "### Remediation Summary" in text
        assert "| Low | 0 | None |" in text
        assert f"| Critical | 1 | signature-mismatch (1): {mod.ACTIONS['signature-mismatch']} |" in text
        assert f"| High | 1 | inaccurate-reference (1): {mod.ACTIONS['inaccurate-reference']} |" in text
        assert "| **Total** | **4** | |" in text
        assert not text.startswith("## Gap Report")

    def test_summary_effort_comes_from_the_rows_categories(self, ledger: Path):
        """#1047: the Estimated Effort cell was one string per severity, so a Medium row whose only gap was a
        metadata-drift gap asked for type definitions while the gap asked to re-run Create Skill. Each row now
        lists the categories of its gaps, in the order its first gap comes, each with its count and action."""
        append(ledger, "coverage-check", [
            record(severity="Medium", category="stale-documentation", title="Stale documentation: a", export="a"),
            record(severity="Medium", category="missing-export", title="Missing export: b", export="b"),
            record(severity="Medium", category="stale-documentation", title="Stale documentation: c", export="c"),
            record(severity="Medium", category="metadata-drift", title="barrel drift", source="metadata.json"),
        ])
        text = run("render", "--ledger", str(ledger)).stdout
        assert (f"| Medium | 4 | stale-documentation (2): {mod.ACTIONS['stale-documentation']}; missing-export (1): "
                f"{mod.ACTIONS['missing-export']}; metadata-drift (1): {mod.ACTIONS['metadata-drift']} |") in text
        assert "| High | 0 | None |" in text

    def test_a_metadata_drift_row_points_to_create_skill(self, ledger: Path, tmp_path: Path):
        """The report #1047 found: a Medium row whose only gap is a barrel metadata-drift gap, whose remediation
        re-runs Create Skill."""
        result = tmp_path / "coherence.json"
        result.write_text(json.dumps({"findings": [{"severity": "Medium", "title": "barrel drift: 40 vs 31",
                                                    "detail": "exports[] holds 31 names"}]}), encoding="utf-8")
        proc = run("append", "--ledger", str(ledger), "--stage", "coverage-check", "--from", "metadata-coherence",
                   "--input", str(result))
        assert proc.returncode == 0, proc.stdout
        text = run("render", "--ledger", str(ledger)).stdout
        [row] = [line for line in text.splitlines() if line.startswith("| Medium |")]
        assert row == f"| Medium | 1 | metadata-drift (1): {mod.ACTIONS['metadata-drift']} |"
        assert "re-run Create Skill" in row
        assert "type definitions" not in text
        assert "Re-run Create Skill" in text.split("**Remediation:**", 1)[1]

    def test_the_brief_scope_stale_action_keeps_the_restored_files(self, ledger: Path):
        """#1047 review: a stale include glob's row asks for the step #1009's remediation adds, an include glob
        over each restored file the skill documents, since fixing the glob alone drops its restored exports."""
        stale = {"applicable": True, "fires": True, "unmatchedInclude": ["python/cocoindex/old/**"],
                 "restored": [{"name": "App", "file": "python/cocoindex/_internal/app.py", "line": 3}]}
        records = mod.from_guards({"inputs": {}, "guards": {"staleScope": stale}})
        assert append(ledger, "coverage-check", records).returncode == 0
        text = run("render", "--ledger", str(ledger)).stdout
        [row] = [line for line in text.splitlines() if line.startswith("| Medium |")]
        assert row == f"| Medium | 1 | brief-scope-stale (1): {mod.ACTIONS['brief-scope-stale']} |"
        for needle in ("edit the brief's stale scope globs", "a `scope.include` glob over each restored file",
                       "a `scope.exclude` one for each it leaves out"):
            assert needle in row, needle
        assert "add a `scope.include` glob that covers it" in text.split("**Remediation:**", 1)[1]

    def test_the_split_body_action_fits_a_homonym_pair(self, ledger: Path):
        """Coherence review of #1047 and #1027: a split-body gap whose two forms document different declarations of
        one name names no form to take, and asks for each side's citation and module or owner, so a row that asked
        only to correct the Source's file until both files document the export alike told the reader to copy one
        form over the other. The action now names both remediations, a common pair's and a homonym pair's."""
        homonym = ("Name each form's declaration: on `SKILL.md:42` add `[SRC:a/client.py:L3]` and name the `a` "
                   "module beside the form, and on `references/api.md:18` add `[SRC:b/client.py:L7]` and name the "
                   "`b` module beside the form. Change no form.")
        append(ledger, "coverage-check", [
            record(category="split-body-mismatch", title="Split-body mismatch: connect", export="connect",
                   source="references/api.md:18", remediation=homonym)])
        text = run("render", "--ledger", str(ledger)).stdout
        [row] = [line for line in text.splitlines() if line.startswith("| High |")]
        assert row == f"| High | 1 | split-body-mismatch (1): {mod.ACTIONS['split-body-mismatch']} |"
        for needle in ("correct the file each Source names so both files document the export alike",
                       "where the two forms document different declarations",
                       "add beside each form the citation and the module or owner its remediation names"):
            assert needle in row, needle

    def test_every_category_has_one_cell_safe_action(self):
        # a pipe ends the table cell, and `; ` parts one category's entry from the next
        assert set(mod.ACTIONS) == set(mod.CATEGORIES)
        assert "(a class member: when no class its class inherits from has it either)" in mod.ACTIONS["stale-documentation"]
        for category, action in mod.ACTIONS.items():
            assert action and action == action.strip(), category
            assert not {"|", ";", "\n", chr(0x2014)} & set(action), category
            assert not action[0].isupper(), category

    def test_gap_entry_lines(self, ledger: Path):
        _mixed_ledger(ledger)
        text = run("render", "--ledger", str(ledger)).stdout
        entry = text.split("### GAP-002: formatDate signature", 1)[1].split("### GAP-003", 1)[0]
        assert "**Severity:** Critical" in entry
        assert "**Category:** Coverage (signature-mismatch)" in entry
        assert "**Source:** SKILL.md:12" in entry
        assert "**Export:** formatDate" in entry
        assert "**Remediation:** Point the link at `references/api.md`." in entry
        assert "**Issue:**" not in entry
        high = text.split("### GAP-003: Type not exported", 1)[1]
        assert "**Issue:** The type is internal." in high

    def test_heading_flag(self, ledger: Path):
        _mixed_ledger(ledger)
        assert run("render", "--ledger", str(ledger), "--heading").stdout.startswith("## Gap Report\n\n")

    def test_clean_pass(self, ledger: Path):
        append(ledger, "coverage-check", [])
        text = run("render", "--ledger", str(ledger)).stdout
        assert "**Total Gaps:** 0" in text
        assert "No gaps found." in text
        assert "### GAP-" not in text

    def test_missing_ledger_reports_on_stderr_only(self, ledger: Path):
        proc = run("render", "--ledger", str(ledger))
        assert proc.returncode == 1
        assert proc.stdout == ""
        assert json.loads(proc.stderr)["code"] == "LEDGER_MISSING"

    def test_group_comes_from_the_category(self, ledger: Path):
        # A valid ledger written without `group` renders like one with it.
        ledger.parent.mkdir(parents=True)
        entry = {"id": "GAP-001", "severity": "High", "category": "broken-reference", "title": "t", "source": "SKILL.md:3", "remediation": "Fix."}
        ledger.write_text(json.dumps({"schema_version": 1, "run_id": None, "stages": ["coherence-check"], "records": [entry]}), encoding="utf-8")
        proc = run("render", "--ledger", str(ledger))
        assert proc.returncode == 0, proc.stderr
        assert "**Category:** Coherence (broken-reference)" in proc.stdout


# --------------------------------------------------------------------------
# summary, categories, ledger validation
# --------------------------------------------------------------------------


def test_summary_counts(ledger: Path):
    _mixed_ledger(ledger)
    proc = run("summary", "--ledger", str(ledger))
    assert proc.returncode == 0
    out = json.loads(proc.stdout)
    assert out["run_id"] == RUN_ID
    assert out["stages"] == ["coverage-check", "coherence-check"]
    assert out["total"] == 4
    assert out["counts"] == {"Critical": 1, "High": 1, "Medium": 1, "Low": 0, "Info": 1}
    assert out["blocking"] == 2
    assert out["non_blocking"] == 2
    assert out["by_category"] == {
        "discovery": 1,
        "inaccurate-reference": 1,
        "missing-export": 1,
        "signature-mismatch": 1,
    }


def test_summary_of_a_missing_ledger(ledger: Path):
    proc = run("summary", "--ledger", str(ledger))
    assert proc.returncode == 1
    assert json.loads(proc.stdout)["code"] == "LEDGER_MISSING"


def test_categories_cover_the_gap_severity_rows():
    out = json.loads(run("categories").stdout)
    assert out["severities"] == ["Critical", "High", "Medium", "Low", "Info"]
    slugs = {c["category"]: c["group"] for c in out["categories"]}
    for slug in (
        "missing-export",
        "signature-mismatch",
        "fabricated-signature",
        "broken-reference",
        "inaccurate-reference",
        "integration-pattern",
        "split-body-mismatch",
        "provenance-line",
        "metadata-drift",
        "denominator-inflation",
        "brief-scope-stale",  # coverage-check 4, Medium (#677)
        "numerator-inflation",  # coverage-check 4b, High
        "reference-escape",  # coherence-check contextual 5, High
        "discovery",
        "structural",
    ):
        assert slug in slugs
    assert set(slugs.values()) <= {"Coverage", "Coherence", "Structural", "Discovery", "External"}
    assert all(c["description"] for c in out["categories"])


@pytest.mark.parametrize(
    "data",
    [
        [],
        {"schema_version": 2, "stages": [], "records": []},
        {"schema_version": 1, "stages": "x", "records": []},
        {"schema_version": 1, "stages": [], "records": [{"id": "G1"}]},
        {
            "schema_version": 1,
            "stages": [],
            "records": [
                {"id": "GAP-001", "severity": "High", "category": "structural", "title": "a", "source": "b", "remediation": "c"},
                {"id": "GAP-001", "severity": "High", "category": "structural", "title": "d", "source": "e", "remediation": "f"},
            ],
        },
        {
            "schema_version": 1,
            "stages": [],
            "records": [{"id": "GAP-001", "severity": "Blocker", "category": "structural", "title": "a", "source": "b", "remediation": "c"}],
        },
        {
            "schema_version": 1,
            "stages": [],
            "records": [
                {"id": "GAP-001", "severity": "High", "category": "structural", "title": "a", "source": "b", "remediation": "c", "export": ["x"]}
            ],
        },
    ],
)
def test_malformed_ledgers_are_refused(ledger: Path, data):
    ledger.parent.mkdir(parents=True)
    ledger.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(mod.LedgerError) as exc:
        mod.load_ledger(ledger)
    assert exc.value.code == "LEDGER_INVALID"


# --------------------------------------------------------------------------
# append --from: the records a script's result file gives
# --------------------------------------------------------------------------

REPO = Path(__file__).resolve().parents[2]
REFS = REPO / "skills" / "skf-test-skill" / "references"
COVERAGE_STEP = REFS / "coverage-check.md"
COHERENCE_STEP = REFS / "coherence-check.md"
# The naive branch coherence-check.md §1 loads (#1187): its §2 holds the finding texts.
COHERENCE_NAIVE = REFS / "coherence-naive.md"
EXTERNAL_STEP = REFS / "external-validators.md"
SCANNER = REPO / "skills" / "bmod-skf" / "scripts" / "skf-scan-skill-md-structure.py"
# A bracketed `[--flag ...]` synopsis group of a prose call, repeatable or not.
OPTIONAL_GROUP = re.compile(r" \[(--[a-z-]+[^\]]*)\](?:\.\.\.)?")


def COVERAGE_ROWS() -> list[str]:
    """The Gap Severity table's rows of scoring-rules.md."""
    return [line for line in (REFS / "scoring-rules.md").read_text(encoding="utf-8").splitlines()
            if line.startswith("| ")]


def _flow_text(text: str) -> str:
    """`text` with its line breaks and runs of spaces read as one space."""
    return " ".join(text.split())


def write_json(path: Path, data) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(json.dumps(data).encode("utf-8"))
    return path


def from_file(ledger: Path, stage: str, kind: str, *inputs: Path, **options) -> subprocess.CompletedProcess:
    args = ["append", "--ledger", str(ledger), "--stage", stage, "--from", kind]
    for path in inputs:
        args += ["--input", str(path)]
    for key, value in options.items():
        for item in value if isinstance(value, list) else [value]:
            args += ["--" + key.replace("_", "-"), str(item)]
    return run(*args)


def ledger_records(ledger: Path) -> list[dict]:
    return json.loads(ledger.read_bytes())["records"]


def brief(records: list[dict]) -> list[tuple]:
    return [(r["severity"], r["category"], r["title"], r["source"], r.get("export")) for r in records]


class TestCoverageAdapter:
    SURFACE = {"inputs": {"metadata": "pkg/metadata.json"}, "guards": None, "exports": [
        {"name": "Options", "kind": "interface", "file": "src/types.ts", "line": 3},
        {"name": "fetchData", "kind": "function", "file": "src/index.ts", "line": None},
        {"name": "fetchData", "kind": "function", "file": "src/fetch.ts", "line": 12},
        {"name": "fromMeta", "kind": None, "file": None, "line": None},
    ]}

    def test_missing_names_take_their_surface_file_and_line(self):
        records = mod.from_coverage(
            {"branch": "enumerated", "missing": ["fetchData", "Options", "fromMeta"], "stale": []},
            surface=self.SURFACE, signatures={"missingTypes": ["Options"]}, metadata="pkg/metadata.json")
        assert brief(records) == [
            ("Medium", "missing-export", "Missing export: fetchData", "src/fetch.ts:12", "fetchData"),
            ("Medium", "missing-type", "Missing type: Options", "src/types.ts:3", "Options"),
            ("Medium", "missing-export", "Missing export: fromMeta", "pkg/metadata.json", "fromMeta"),
        ]
        # update-skill re-extracts from the file the remediation names
        assert "`src/fetch.ts:12`" in records[0]["remediation"]
        assert "`pkg/metadata.json` lists it" in records[2]["remediation"]

    # #795: the inflation guard fired and the barrel branch counts the `scope.include` union it measured.
    INFLATED_SURFACE = SURFACE | {
        "inputs": {"metadata": "pkg/metadata.json", "brief": "data/skill-brief.yaml"},
        "guards": {"inflation": {"applicable": True, "fires": True, "pct": 140.0, "scopeIncludeUnion": 120,
                                 "provenanceEntries": 50}},
        "denominator": {"clause": "stratified-scope", "branch": "barrel", "surfaceSet": "scope.include",
                        "ladderStep": 1, "absentSet": None, "rebuild": None}}

    @pytest.mark.parametrize("clause", ["stratified-scope", "multi-entry"])
    def test_an_inflated_union_is_one_summary_gap_at_the_brief(self, clause: str):
        surface = self.INFLATED_SURFACE | {"denominator": self.INFLATED_SURFACE["denominator"] | {"clause": clause}}
        [record] = mod.from_coverage({"branch": "enumerated", "missing": ["fetchData", "Options", "fromMeta"],
                                      "stale": []},
                                     surface=surface, signatures={"missingTypes": ["Options"]},
                                     metadata="pkg/metadata.json")
        assert brief([record]) == [("Medium", "denominator-inflation",
                                    "undocumented names in the inflated scope.include union",
                                    "data/skill-brief.yaml", None)]
        # the union's size, and each name with the file and line the surface records for it, a type marked so
        assert record["issue"] == (
            "the inflation guard fired: the `scope.include` union the denominator counts (120 names) sweeps in names "
            "outside the authored surface, and SKILL.md and references/ do not document 3 of them: `fetchData` "
            "(`src/fetch.ts:12`), `Options` (a type, `src/types.ts:3`), `fromMeta`")
        # it defers to the guard's own gap at the same brief, which says how to correct the denominator
        assert record["remediation"] == (
            "Correct the denominator first, as the denominator-inflation gap for `data/skill-brief.yaml` says; then "
            "re-run Test Skill, and the names the corrected denominator counts that the skill does not document "
            "come back as gaps.")
        # with no brief named, the default one; with no union count, no size
        [record] = mod.from_coverage({"branch": "enumerated", "missing": ["fetchData"], "stale": []},
                                     surface=surface | {"inputs": {}, "guards": {"inflation": {"fires": True}}})
        assert record["source"] == "skill-brief.yaml"
        assert record["issue"].startswith("the inflation guard fired: the `scope.include` union the denominator "
                                          "counts sweeps in names")

    @pytest.mark.parametrize("change", [
        {"guards": {"inflation": {"applicable": True, "fires": False, "pct": 10.0}}},
        {"guards": None},
        {"denominator": {"clause": "standard-barrel", "branch": "barrel", "surfaceSet": "all", "absentSet": None}},
        # a set the surface lacked: the barrel counts `all` in its place
        {"denominator": {"clause": "stratified-scope", "branch": "barrel", "surfaceSet": "all",
                         "absentSet": "scope.include"}},
        # no tier A rung: these clauses count `scope.include` whatever tier A list the brief has
        {"denominator": {"clause": "specific-modules", "branch": "barrel", "surfaceSet": "scope.include",
                         "ladderStep": 2, "absentSet": None}},
        {"denominator": {"clause": "empty-barrel", "branch": "barrel", "surfaceSet": "scope.include",
                         "ladderStep": None, "absentSet": None}},
    ], ids=["not-fired", "no-guards", "another-set", "absent-set", "specific-modules", "empty-barrel"])
    def test_without_an_inflated_union_each_missing_name_is_its_own_gap(self, change: dict):
        records = mod.from_coverage({"branch": "enumerated", "missing": ["fetchData", "Options"], "stale": []},
                                    surface=self.INFLATED_SURFACE | change, metadata="pkg/metadata.json")
        assert brief(records) == [
            ("Medium", "missing-export", "Missing export: fetchData", "src/fetch.ts:12", "fetchData"),
            ("Medium", "missing-export", "Missing export: Options", "src/types.ts:3", "Options"),
        ]
        # nothing missing: no summary gap either
        assert mod.from_coverage({"branch": "enumerated", "missing": [], "stale": []},
                                 surface=self.INFLATED_SURFACE) == []

    def test_the_tier_a_clauses_are_the_loaders(self):
        """`_TIER_A_CLAUSES` holds the clauses whose ladder in load-coverage-inputs.py has a tier A rung."""
        note = ("# Keep identical to the CLAUSE_LADDERS clauses with a `tier_a_include` rung in "
                "load-coverage-inputs.py.")
        assert note in SCRIPT.read_text(encoding="utf-8")
        pin = importlib.util.spec_from_file_location("skf_pin_load_coverage_inputs",
                                                     SCRIPT.parent / "load-coverage-inputs.py")
        loader = importlib.util.module_from_spec(pin)
        pin.loader.exec_module(loader)
        assert mod._TIER_A_CLAUSES == {c for c, ladder in loader.CLAUSE_LADDERS.items() if "tier_a_include" in ladder}

    def test_the_summary_gap_lists_at_most_fifty_names(self):
        names = [f"name{i:02d}" for i in range(60)]
        [record] = mod.from_coverage({"branch": "enumerated", "missing": names, "stale": []},
                                     surface=self.INFLATED_SURFACE)
        listed = re.findall(r"`(name\d\d)`", record["issue"])
        assert listed == names[:50]
        assert "do not document 60 of them: `name00`, " in record["issue"]
        assert record["issue"].endswith("`name49`, and 10 more")

    def test_the_append_cli_records_the_summary_gap(self, ledger: Path, tmp_path: Path):
        cov = write_json(tmp_path / "run" / "coverage.json",
                         {"branch": "enumerated", "missing": ["fetchData", "Options"], "stale": []})
        surface = write_json(tmp_path / "run" / "surface.json", self.INFLATED_SURFACE)
        signatures = write_json(tmp_path / "run" / "signatures.json", {"missingTypes": ["Options"]})
        for _ in range(2):  # a rerun records it once
            proc = from_file(ledger, "coverage-check", "coverage", cov, surface=surface, signatures=signatures,
                             metadata="pkg/metadata.json")
            assert proc.returncode == 0, proc.stdout
        assert brief(ledger_records(ledger)) == [("Medium", "denominator-inflation",
                                                  "undocumented names in the inflated scope.include union",
                                                  "data/skill-brief.yaml", None)]
        assert ledger_records(ledger)[0]["issue"].endswith(
            "do not document 2 of them: `fetchData` (`src/fetch.ts:12`), `Options` (a type, `src/types.ts:3`)")

    def test_stale_names_fabricated_or_stale_documentation(self, tmp_path: Path):
        skill = tmp_path / "skill"
        (skill / "references").mkdir(parents=True)
        (skill / "SKILL.md").write_bytes(b"# demo\n\nUse `getAll()`.\n")
        (skill / "references" / "api.md").write_bytes(b"# API\n\n## get\n\n`get(key)` reads.\n")
        stale = [{"name": "ghost", "fabricated": True, "source": "src/a.ts:3", "reason": "not-defined"},
                 {"name": "get", "fabricated": False, "source": "src/b.ts:1", "reason": "defined"}]
        records = mod.from_coverage({"branch": "enumerated", "missing": [], "stale": ["ghost", "get", "nowhere"]},
                                    stale=stale, skill_dir=str(skill))
        assert brief(records) == [
            ("Critical", "fabricated-signature", "Fabricated signature: ghost", "src/a.ts:3", "ghost"),
            # `getAll` is not `get`: the first line that writes the name is in references/
            ("Medium", "stale-documentation", "Stale documentation: get", "references/api.md:3", "get"),
            ("Medium", "stale-documentation", "Stale documentation: nowhere", "SKILL.md", "nowhere"),
        ]
        # #923: each issue opens with the line that documents the name, else the skill, never a bare SKILL.md
        assert [r["issue"] for r in records] == [
            "the skill documents `ghost`, which the source API surface lacks and the cited file does not define",
            "`references/api.md:3` documents `get`, which the enumerated source API surface lacks",
            "the skill documents `nowhere`, which the enumerated source API surface lacks",
        ]

    def test_without_classify_stale_every_stale_name_is_medium(self):
        records = mod.from_coverage({"branch": "enumerated", "missing": [], "stale": ["ghost"]})
        assert brief(records) == [("Medium", "stale-documentation", "Stale documentation: ghost", "SKILL.md",
                                   "ghost")]
        # without the skill package, the issue names no file
        assert records[0]["issue"] == "the skill documents `ghost`, which the enumerated source API surface lacks"

    def test_a_stale_name_written_in_a_reference_file_names_that_line(self, ledger: Path, tmp_path: Path):
        """#923: the issue opens with the line its Source cites, in references/, as the CLI writes it."""
        skill = tmp_path / "skill"
        (skill / "references").mkdir(parents=True)
        (skill / "SKILL.md").write_bytes(b"# demo\n\nSee references.\n")
        (skill / "references" / "connectors.md").write_bytes(b"# Connectors\n\n`ColumnDef(name)` names a column.\n")
        coverage = write_json(tmp_path / "coverage.json", {"branch": "enumerated", "missing": [],
                                                           "stale": ["ColumnDef"]})
        proc = from_file(ledger, "coverage-check", "coverage", coverage, skill_dir=skill)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        [record] = ledger_records(ledger)
        assert brief([record]) == [("Medium", "stale-documentation", "Stale documentation: ColumnDef",
                                    "references/connectors.md:3", "ColumnDef")]
        assert record["issue"] == ("`references/connectors.md:3` documents `ColumnDef`, which the enumerated source "
                                   "API surface lacks")
        assert record["remediation"] == ("Check `ColumnDef` against the source and update or remove its documentation "
                                         "at references/connectors.md:3: the enumerated source surface does not "
                                         "export it.")

    @pytest.mark.parametrize("name, item, still", [
        # a member of a class whose base the lookup does not read, one a base declares, one another class's line clears
        ("App.get", {"reason": "unchecked", "source": "pkg/app.py:4"}, "the source may still declare it (`pkg/app.py:4`)"),
        ("App.update", {"reason": "defined", "source": "pkg/app.py:4", "defined_at": "pkg/base.py:2"},
         "the source still declares it at `pkg/base.py:2`"),
        ("App.close", {"reason": "defined", "source": "pkg/app.py:4"}, "the source may still declare it (`pkg/app.py:4`)"),
        # a file no rule reads, with a line and without
        ("Serve", {"reason": "unchecked", "source": "serve.go:9"}, "the source may still declare it (`serve.go:9`)"),
        ("Serve", {"reason": "unchecked", "source": None}, "the source may still declare it"),
        ("App.status", {"reason": "unchecked", "source": "pkg/app.py:4", "defined_at": "pkg/app.py:6"},
         "a method sets it on `self` at `pkg/app.py:6`"),
        ("Serve", {"reason": "unchecked", "source": "serve.go:4", "defined_at": "pkg/app.py:6"},
         "the source still declares it at `pkg/app.py:6`"),
    ], ids=["base-unread", "in-a-base", "another-class", "a-go-file", "no-file", "on-self", "declared-elsewhere"])
    @pytest.mark.parametrize("package", [False, True], ids=["no-skill-dir", "skill-dir"])
    def test_a_name_the_source_declares_or_may_declare_is_never_told_to_go(
            self, tmp_path: Path, name: str, item: dict, still: str, package: bool):
        stale = [{"name": name, "fabricated": False, "defined_at": None, "declared_in": None, "entries": []} | item]
        (tmp_path / "SKILL.md").write_text("# demo\n", encoding="utf-8")
        [record] = mod.from_coverage({"branch": "enumerated", "missing": [], "stale": [name]}, stale=stale,
                                     **({"skill_dir": str(tmp_path), "surface": {"exports": []}} if package else {}))
        assert brief([record]) == [("Medium", "stale-documentation", f"Stale documentation: {name}", "SKILL.md", name)]
        assert record["issue"] == (
            f"the skill documents `{name}`, which the enumerated source API surface lacks, though {still}")
        assert record["remediation"] == (
            f"Check `{name}` against the source and correct its documentation at SKILL.md only where it differs: "
            f"{still}, so do not remove it for this gap alone"
            f"{'' if item.get('defined_at') else '; remove it only when the source lacks it'}.")

    @pytest.mark.parametrize("name", ["MyError.args", "Color.value", "Point._asdict", "Outer.In.args"],
                             ids=["exception", "enum", "namedtuple", "nested"])
    def test_a_member_of_pythons_own_class_stays(self, name: str):
        """No source of the skill holds the member, so the source is no reason to remove it."""
        item = {"name": name, "fabricated": False, "reason": "defined", "source": "pkg/app.py:4", "defined_at": None,
                "declared_in": None, "entries": [], "python_class": True}
        [record] = mod.from_coverage({"branch": "enumerated", "missing": [], "stale": [name]}, stale=[item])
        assert brief([record]) == [("Medium", "stale-documentation", f"Stale documentation: {name}", "SKILL.md", name)]
        still = f"a class of Python itself declares it (`{name.rpartition('.')[0]}` or one it inherits from)"
        assert record["issue"] == (f"the skill documents `{name}`, which the enumerated source API surface lacks, though {still}")
        assert record["remediation"] == (
            f"Check `{name}` against the Python documentation and correct its documentation at SKILL.md only where it "
            f"differs: {still}, so do not remove it for this gap alone.")

    @pytest.mark.parametrize("name, unread, named", [
        ("App.update", [("Widget", "acme-ui")], "`Widget` of `acme-ui`"),
        ("App.update", [("Exception", None)], "`Exception`"),
        ("App.update", [(None, None)], "a base that is an expression"),
        ("App.update", [(None, "pkg/base.py")], "`pkg/base.py`, which does not parse"),
        ("pkg.Http.update", [("Client", "acme")], "`Client` of `acme`"),
        # neither base alone shows that the member is not there (`value` of `class Color(str, Enum)`)
        ("App.update", [("Session", "requests"), ("BaseModel", "pydantic")], "`Session` of `requests`; `BaseModel` of `pydantic`"),
    ], ids=["a-package-s-base", "a-builtin", "a-call", "a-file-that-does-not-parse", "the-class-itself", "two-bases"])
    def test_a_member_of_a_class_not_read_names_each_such_class(self, name: str, unread: list, named: str):
        """The skill may well document an inherited member: no Critical that says to remove it, and no silence either."""
        item = {"name": name, "fabricated": False, "reason": "unchecked", "source": "pkg/app.py:4", "defined_at": None,
                "declared_in": None, "entries": [], "unread_classes": [{"name": n, "module": m} for n, m in unread]}
        [record] = mod.from_coverage({"branch": "enumerated", "missing": [], "stale": [name]}, stale=[item])
        assert brief([record]) == [("Medium", "stale-documentation", f"Not checked by script: {name} (class not read)",
                                    "SKILL.md", name)]
        assert record["severity"] not in mod.BLOCKING
        why, owner = f"the check could not read {named}", name.removesuffix(".update")
        assert record["issue"] == f"the skill documents `{name}`, which the enumerated source API surface lacks; {why}"
        assert record["remediation"] == (
            f"Check that `{owner}` has `update`, itself or from a class it inherits from: {why}. When it has, the documentation "
            f"at SKILL.md stays; correct or remove `{name}` only when neither `{owner}` nor any class it inherits from has it.")

    @pytest.mark.parametrize("item", [
        {"reason": "defined", "source": "pkg/app.py:4"}, {"reason": "no-entry", "source": None}], ids=["defined", "no-entry"])
    def test_any_other_stale_name_keeps_its_advice(self, item: dict):
        stale = [{"name": "run", "fabricated": False, "defined_at": None, "declared_in": None, "entries": []} | item]
        [record] = mod.from_coverage({"branch": "enumerated", "missing": [], "stale": ["run"]}, stale=stale)
        assert record["issue"] == "the skill documents `run`, which the enumerated source API surface lacks"
        assert record["remediation"] == ("Check `run` against the source and update or remove its documentation at "
                                         "SKILL.md: the enumerated source surface does not export it.")

    def test_a_fabricated_names_issue_names_the_line_that_documents_it(self, tmp_path: Path):
        """#923: the issue names the line that writes the name, here in references/, while the Source stays the
        file its provenance cites; without the skill package the issue names no file."""
        skill = tmp_path / "skill"
        (skill / "references").mkdir(parents=True)
        (skill / "SKILL.md").write_bytes(b"# demo\n\nSee references.\n")
        (skill / "references" / "api.md").write_bytes(b"# API\n\nThe calls.\n\n`ghost(key)` reads a key.\n")
        cov = {"branch": "enumerated", "missing": [], "stale": ["ghost"]}
        stale = [{"name": "ghost", "fabricated": True, "source": "src/a.py:3", "reason": "not-defined"}]
        [record] = mod.from_coverage(cov, stale=stale, skill_dir=str(skill))
        assert brief([record]) == [("Critical", "fabricated-signature", "Fabricated signature: ghost", "src/a.py:3",
                                    "ghost")]
        assert record["issue"] == ("`references/api.md:5` documents `ghost`, which the source API surface lacks and "
                                   "the cited file does not define")
        assert record["remediation"] == ("Remove `ghost` from SKILL.md and references/, or correct it to the export "
                                         "the source defines: no file its provenance cites defines it "
                                         "(`src/a.py:3`).")
        [record] = mod.from_coverage(cov, stale=stale)
        assert record["source"] == "src/a.py:3"
        assert record["issue"] == ("the skill documents `ghost`, which the source API surface lacks and the cited "
                                   "file does not define")

    # #678: a stale name classify-stale finds declared is a documented extra, given a surface built from an
    # extraction (the only input that fills `excluded.outsideScope`).
    # A row as load-coverage-inputs.py writes it: the brief's exclude glob scopes the file out (#796).
    EXCLUDED = {"outsideScope": [{"name": "Rescoped", "file": "pkg/old/r.py", "line": 2, "entry": "pkg/__init__.py",
                                  "excludeGlob": "pkg/old/**", "outsideInclude": False}], "nestedEntries": []}
    EXCLUDED_SURFACE = SURFACE | {"extraction": {"status": "ok"}, "excluded": EXCLUDED}

    @pytest.mark.parametrize("defined_at", ["pkg/tasks/task.py:4", "src/tasks/task.ts:12", "lib/task.MJS:1"])
    def test_a_declared_stale_name_is_a_documented_extra(self, tmp_path: Path, defined_at: str):
        skill = tmp_path / "skill"
        (skill / "references").mkdir(parents=True)
        (skill / "SKILL.md").write_bytes(b"# demo\n\nSee references.\n")
        (skill / "references" / "api.md").write_bytes(b"# API\n\n`Task(fn)` wraps a step.\n")
        stale = [{"name": "Task", "fabricated": False, "source": None, "defined_at": defined_at,
                  "reason": "no-entry"}]
        [record] = mod.from_coverage({"branch": "enumerated", "missing": [], "stale": ["Task"]},
                                     surface=self.EXCLUDED_SURFACE, stale=stale, skill_dir=str(skill))
        assert brief([record]) == [("Info", "observation", "Documented extra: Task", defined_at, "Task")]
        assert record["remediation"] == (
            f"No change: `Task` is a documented extra, a name the source still declares at `{defined_at}` outside "
            "the enumerated surface, and its documentation stays. Its documented signature was not checked "
            "against that declaration.")
        # the issue names the line that documents it, here in references/ alone
        assert record["issue"] == ("`references/api.md:3` documents `Task`, which the enumerated source API "
                                   "surface lacks and the source still declares")
        # without the skill package, the issue names no file
        [record] = mod.from_coverage({"branch": "enumerated", "missing": [], "stale": ["Task"]},
                                     surface=self.EXCLUDED_SURFACE, stale=stale)
        assert record["issue"].startswith("the skill documents `Task`,")
        assert mod.CATEGORIES["observation"][1] == "a style suggestion, a documented extra or another " \
                                                   "non-blocking observation"

    @pytest.mark.parametrize("signatures, said", [
        ({"missingTypes": [], "comparedNames": ["fetchData"]},
         "Signature scoring compares its documented signature with its declaration in the source."),
        # on the surface's records, but the skill documents no signature for it: nothing was compared
        ({"missingTypes": [], "comparedNames": ["Options"]},
         "Its documented signature was not checked against that declaration."),
        ({"missingTypes": []}, "Its documented signature was not checked against that declaration."),
        (None, "Its documented signature was not checked against that declaration."),
    ], ids=["compared", "not-compared", "an-older-result", "no-signatures"])
    def test_the_remediation_says_whether_signature_scoring_compared_it(self, signatures, said):
        # a nested sub-package's name (out of `all`, on the records) or a documented extra (on the surface's
        # internalDeclarations): score compares its signature with its declaration and lists it in comparedNames
        stale = [{"name": "fetchData", "fabricated": False, "source": None, "defined_at": "src/fetch.ts:12"}]
        [record] = mod.from_coverage({"branch": "enumerated", "missing": [], "stale": ["fetchData"]},
                                     surface=self.EXCLUDED_SURFACE, signatures=signatures, stale=stale)
        assert record["category"] == "observation"
        assert record["remediation"].endswith(said)

    @pytest.mark.parametrize("name, defined_at, surface", [
        ("Task", "pkg/tasks/task.py:4", None),
        ("Task", "pkg/tasks/task.py:4", SURFACE),
        ("Task", "pkg/tasks/task.py:4", SURFACE | {"excluded": EXCLUDED}),
        ("Task", "pkg/tasks/task.py:4", SURFACE | {"extraction": None, "excluded": EXCLUDED}),
        ("Task", "pkg/tasks/task.py:4", SURFACE | {"extraction": [], "excluded": EXCLUDED}),
        ("Task", "pkg/tasks/task.py:4", SURFACE | {"extraction": {"status": "ok"}}),
        ("Task", "pkg/tasks/task.py:4", EXCLUDED_SURFACE | {"extraction": {"status": "no-ast-grep"}}),
        ("Task", "pkg/tasks/task.py:4", EXCLUDED_SURFACE | {"extraction": {"status": "ok", "truncated": True}}),
        ("Task", "pkg/tasks/task.py:4", EXCLUDED_SURFACE | {"extraction": {
            "status": "ok", "fallback": {"needed": True, "reason": "no file in scope"}}}),
        ("Rescoped", "pkg/old/r.py:2", EXCLUDED_SURFACE),
        ("App.update", "pkg/app.py:3", EXCLUDED_SURFACE),
        ("Task", None, EXCLUDED_SURFACE),
        ("Task", "", EXCLUDED_SURFACE),
        ("Task", "pkg/tasks/task.py", EXCLUDED_SURFACE),
        ("Task", "pkg/tasks/task.py:0", EXCLUDED_SURFACE),
        ("Task", "src/lib.rs:3", EXCLUDED_SURFACE),
        ("Task", "pkg/task.pyc:3", EXCLUDED_SURFACE),
        ("Task", ["pkg/tasks/task.py:4"], EXCLUDED_SURFACE),
    ], ids=["no-surface", "surface-without-excluded", "no-extraction", "null-extraction", "extraction-not-an-object",
            "extraction-without-excluded", "no-ast-grep", "truncated", "fallback", "outside-scope", "dotted", "no-defined-at", "empty", "no-line",
            "line-zero", "other-language", "compiled", "not-a-string"])
    def test_anything_short_of_that_stays_medium(self, name, defined_at, surface):
        stale = [{"name": name, "fabricated": False, "source": None, "defined_at": defined_at}]
        records = mod.from_coverage({"branch": "enumerated", "missing": [], "stale": [name]},
                                    surface=surface, stale=stale)
        assert brief(records) == [("Medium", "stale-documentation", f"Stale documentation: {name}", "SKILL.md",
                                   name)]

    BRIEFED_SURFACE = EXCLUDED_SURFACE | {"inputs": {"metadata": "pkg/metadata.json",
                                                 "brief": "data/skill-brief.yaml"}}
    RESCOPED = [{"name": "Rescoped", "fabricated": False, "source": None, "defined_at": "pkg/old/r.py:2"}]
    NARROW = ("narrow `pkg/old/**` so it no longer matches that file (to remove the glob instead, record a "
              "`demoted-exclude` scope-expansion amendment in the brief)")

    def _rescoped(self, *rows: dict, skill_dir: str | None = None) -> dict:
        surface = self.BRIEFED_SURFACE | {"excluded": {"outsideScope": list(rows), "nestedEntries": []}}
        [record] = mod.from_coverage({"branch": "enumerated", "missing": [], "stale": ["Rescoped"]},
                                     surface=surface, stale=self.RESCOPED, skill_dir=skill_dir)
        return record

    def test_a_name_an_exclude_glob_scopes_out_points_at_the_brief(self, tmp_path: Path):
        """#796: an entry point exports it from a file the brief's exclude glob matches: the gap names that file,
        the glob and the brief, not a source that lacks the name."""
        [record] = mod.from_coverage({"branch": "enumerated", "missing": [], "stale": ["Rescoped"]},
                                     surface=self.BRIEFED_SURFACE, stale=self.RESCOPED)
        assert brief([record]) == [("Medium", "stale-documentation", "Stale documentation: Rescoped", "SKILL.md",
                                    "Rescoped")]
        # no line documents it without the skill package: the issue names no file (#923)
        assert record["issue"] == ("the skill documents `Rescoped`, which the entry point `pkg/__init__.py` "
                                   "exports and `pkg/old/r.py:2` defines, a file `data/skill-brief.yaml` scopes out "
                                   "(`excluded.outsideScope`)")
        assert record["remediation"] == (
            "Decide whether `Rescoped` belongs on the surface: `data/skill-brief.yaml` scopes out `pkg/old/r.py:2`, "
            "where it is defined, since its `scope.exclude` glob `pkg/old/**` matches that file. To keep its "
            f"documentation, {self.NARROW}; else remove the documentation of `Rescoped` at SKILL.md.")
        assert "the enumerated source surface does not export it" not in record["remediation"]
        # with the skill package, the line that documents it; with no brief named, the default one
        skill = tmp_path / "skill"
        skill.mkdir()
        (skill / "SKILL.md").write_bytes(b"# demo\n\n`Rescoped()` runs.\n")
        [record] = mod.from_coverage({"branch": "enumerated", "missing": [], "stale": ["Rescoped"]},
                                     surface=self.EXCLUDED_SURFACE, stale=self.RESCOPED, skill_dir=str(skill))
        assert record["source"] == "SKILL.md:3" and record["issue"].startswith("`SKILL.md:3` documents `Rescoped`")
        assert "`skill-brief.yaml` scopes out" in record["remediation"]
        assert record["remediation"].endswith("remove the documentation of `Rescoped` at SKILL.md:3.")

    def test_a_name_no_include_glob_covers_points_at_the_brief(self):
        row = {"name": "Rescoped", "file": "lib/r.py", "line": None, "entry": None, "excludeGlob": None,
               "outsideInclude": True}
        record = self._rescoped(row)
        # no line: the file alone; no entry point named: any
        assert record["issue"] == ("the skill documents `Rescoped`, which an entry point exports and `lib/r.py` "
                                   "defines, a file `data/skill-brief.yaml` scopes out (`excluded.outsideScope`)")
        assert record["remediation"] == (
            "Decide whether `Rescoped` belongs on the surface: `data/skill-brief.yaml` scopes out `lib/r.py`, where "
            "it is defined, since no `scope.include` glob covers that file. To keep its documentation, widen "
            "`scope.include` to cover that file; else remove the documentation of `Rescoped` at SKILL.md.")
        # both: the include glob and the exclude glob
        record = self._rescoped(row | {"file": "pkg/old/r.py", "line": 2, "excludeGlob": "pkg/old/**"})
        assert record["remediation"] == (
            "Decide whether `Rescoped` belongs on the surface: `data/skill-brief.yaml` scopes out `pkg/old/r.py:2`, "
            "where it is defined, since no `scope.include` glob covers that file and its `scope.exclude` glob "
            "`pkg/old/**` matches it. To keep its documentation, widen `scope.include` to cover that file and "
            f"{self.NARROW}; else remove the documentation of `Rescoped` at SKILL.md.")

    @pytest.mark.parametrize("row", [
        # a file no recipe reads, or one a --files-from list leaves out: the brief covers it
        {"name": "Rescoped", "file": "pkg/old/r.py", "line": 2, "entry": None, "excludeGlob": None,
         "outsideInclude": False},
        # an older surface's row, which says nothing of the brief
        {"name": "Rescoped", "file": "pkg/old/r.py"},
        {"name": "Rescoped", "file": None, "line": None, "entry": None, "excludeGlob": "pkg/old/**",
         "outsideInclude": True},
        {"name": "Rescoped", "file": "", "excludeGlob": "pkg/old/**"},
    ], ids=["not-the-briefs-doing", "an-older-row", "no-file", "an-empty-file"])
    def test_a_scoped_out_row_the_brief_does_not_explain_keeps_the_generic_gap(self, row: dict):
        record = self._rescoped(row)
        assert brief([record]) == [("Medium", "stale-documentation", "Stale documentation: Rescoped", "SKILL.md",
                                    "Rescoped")]
        assert record["remediation"] == ("Check `Rescoped` against the source and update or remove its "
                                         "documentation at SKILL.md: the enumerated source surface does not export "
                                         "it.")

    def test_a_later_duplicate_row_that_names_the_file_wins(self):
        record = self._rescoped({"name": "Rescoped", "file": None, "excludeGlob": None, "outsideInclude": False},
                                {"name": "Rescoped", "file": "pkg/old/r.py", "line": None, "excludeGlob": None,
                                 "outsideInclude": False},
                                {"name": "Rescoped", "file": "pkg/old/r.py", "line": 2, "excludeGlob": "pkg/old/**",
                                 "outsideInclude": False},
                                {"name": "Rescoped", "file": "pkg/other.py", "line": 9, "excludeGlob": "pkg/other.py",
                                 "outsideInclude": False})
        assert "scopes out `pkg/old/r.py:2`, where it is defined" in record["remediation"]
        assert record["issue"].endswith("`pkg/old/r.py:2` defines, a file `data/skill-brief.yaml` scopes out "
                                        "(`excluded.outsideScope`)")

    # #969: cognee's visualize package passes on its start_visualization_server submodule, which imports the
    # function of its own name from cognee/shared/utils.py. The runner lists that member outside scope; its row,
    # as load-coverage-inputs.py writes it, names the namespace it came through.
    COLLISION = {"name": "start_server", "file": "pkg/shared/utils.py", "line": 1, "entry": "pkg/__init__.py",
                 "excludeGlob": "pkg/shared/**", "outsideInclude": False, "namespace": "start_server"}
    MODULE_AT = "pkg/api/visualize/start_server.py:1"

    def _collision(self, *rows: dict, defined_at: str | None = MODULE_AT, declared_in: list[str] | None = None,
                   skill_dir: str | None = None, inventory: dict | None = None) -> tuple[dict, dict]:
        surface = self.BRIEFED_SURFACE | {"excluded": {"outsideScope": list(rows), "nestedEntries": []}}
        stale = [{"name": "start_server", "fabricated": False, "source": None}
                 | ({"defined_at": defined_at} if defined_at else {})
                 | ({"declared_in": declared_in} if declared_in else {})]
        [record] = mod.from_coverage({"branch": "enumerated", "missing": [], "stale": ["start_server"]},
                                     surface=surface, stale=stale, skill_dir=skill_dir, inventory=inventory)
        return record, surface

    def test_a_member_named_like_its_namespace_scopes_out_no_module(self):
        """The documented module, which the source still declares, is a documented extra at its file."""
        record, _ = self._collision(self.COLLISION)
        assert brief([record]) == [("Info", "observation", "Documented extra: start_server", self.MODULE_AT,
                                    "start_server")]
        assert "scopes out" not in record["issue"] + record["remediation"]

    def test_a_member_named_like_its_namespace_leaves_the_plain_gap(self):
        """With no `defined_at` (and no single cited declaring file), the plain Medium, which blames no brief."""
        record, _ = self._collision(self.COLLISION, defined_at=None)
        assert brief([record]) == [("Medium", "stale-documentation", "Stale documentation: start_server", "SKILL.md",
                                    "start_server")]
        assert record["remediation"] == ("Check `start_server` against the source and update or remove its "
                                         "documentation at SKILL.md: the enumerated source surface does not export "
                                         "it.")
        assert "scopes out" not in record["issue"]

    @pytest.mark.parametrize("defined_at", ["pkg/shared/utils.py:1", "./pkg/shared/utils.py:5"],
                             ids=["its-line", "another-line-of-its-file"])
    def test_a_member_whose_file_declares_the_documented_name_still_scopes_it_out(self, defined_at):
        """The amended #969 guard: the stale item says the source declares the name in the member's own file, so
        the documented name is that member, and the #796 scoped-out Medium stands."""
        record, _ = self._collision(self.COLLISION, defined_at=defined_at)
        assert brief([record]) == [("Medium", "stale-documentation", "Stale documentation: start_server", "SKILL.md",
                                    "start_server")]
        assert "scopes out `pkg/shared/utils.py:1`, where it is defined" in record["remediation"]
        assert record["issue"].endswith("`pkg/shared/utils.py:1` defines, a file `data/skill-brief.yaml` scopes "
                                        "out (`excluded.outsideScope`)")

    @pytest.mark.parametrize("cited, scoped_out", [("pkg/shared/utils.py", True),
                                                   ("pkg/api/visualize/start_server.py", False)],
                             ids=["cites-the-members-file", "cites-the-module"])
    def test_a_homonym_whose_cited_file_is_the_members_still_scopes_it_out(self, tmp_path: Path, cited: str,
                                                                          scoped_out: bool):
        """With no `defined_at`, the one `declared_in` file the skill cites decides: the member's own file keeps the
        scoped-out Medium, the module's is the documented extra."""
        skill = tmp_path / "skill"
        skill.mkdir()
        (skill / "SKILL.md").write_bytes(f"# demo\n\n`start_server()` `[AST:{cited}:L1]`\n".encode("utf-8"))
        record, _ = self._collision(self.COLLISION, defined_at=None, skill_dir=str(skill),
                                    declared_in=[self.MODULE_AT, "pkg/shared/utils.py:1"])
        if scoped_out:
            assert brief([record]) == [("Medium", "stale-documentation", "Stale documentation: start_server",
                                        "SKILL.md:3", "start_server")]
            assert "scopes out `pkg/shared/utils.py:1`, where it is defined" in record["remediation"]
        else:
            assert brief([record]) == [("Info", "observation", "Documented extra: start_server", self.MODULE_AT,
                                        "start_server")]
            assert "scopes out" not in record["issue"] + record["remediation"]

    @pytest.mark.parametrize("cited, other, scoped_out", [
        ("pkg/shared/utils.py", "pkg/api/visualize/start_server.py", True),
        ("pkg/api/visualize/start_server.py", "pkg/shared/utils.py", False),
    ], ids=["the-form-cites-the-members-file", "the-form-cites-the-module"])
    def test_a_homonym_s_form_decides_whether_a_namespace_member_scopes_it_out(
            self, tmp_path: Path, cited: str, other: str, scoped_out: bool):
        """#1077 on the #969 path: the file its form at its inventory `at` cites decides, not the file another
        export's row that mentions the name cites (on HEAD each read the row's file, the reverse)."""
        skill = tmp_path / "skill"
        (skill / "references").mkdir(parents=True)
        (skill / "SKILL.md").write_bytes(
            f"# demo\n\n| `Runner` | class | Calls `start_server`. | `[AST:{other}:L1]` |\n".encode("utf-8"))
        (skill / "references" / "api.md").write_bytes(
            f"# API\n\n```python\ndef start_server():\n    ...\n```\n[AST:{cited}:L1]\n".encode("utf-8"))
        inventory = {"exports": [{"name": "start_server", "kind": "function", "description": "",
                                  "at": "references/api.md:4"}]}
        record, _ = self._collision(self.COLLISION, defined_at=None, skill_dir=str(skill), inventory=inventory,
                                    declared_in=[self.MODULE_AT, "pkg/shared/utils.py:1"])
        if scoped_out:
            # the form's own line, not the other export's row, which only mentions the name
            assert brief([record]) == [("Medium", "stale-documentation", "Stale documentation: start_server",
                                        "references/api.md:4", "start_server")]
            assert "scopes out `pkg/shared/utils.py:1`, where it is defined" in record["remediation"]
        else:
            assert brief([record]) == [("Info", "observation", "Documented extra: start_server", self.MODULE_AT,
                                        "start_server")]
            assert record["issue"].endswith(
                "the source still declares; of the 2 files that declare it, its form at `references/api.md:4` "
                "cites only `pkg/api/visualize/start_server.py`")
            assert "scopes out" not in record["issue"] + record["remediation"]

    @pytest.mark.parametrize("namespace", ["tools", None, "", 3, "absent"],
                             ids=["another-namespace", "null", "empty", "a-number", "no-key"])
    def test_a_row_with_no_matching_namespace_still_scopes_the_name_out(self, namespace):
        """A member of another namespace, or a row with no usable `namespace`, scopes the name out as before."""
        row = {k: v for k, v in self.COLLISION.items() if k != "namespace"}
        record, _ = self._collision(row if namespace == "absent" else row | {"namespace": namespace})
        assert brief([record]) == [("Medium", "stale-documentation", "Stale documentation: start_server", "SKILL.md",
                                    "start_server")]
        assert "scopes out `pkg/shared/utils.py:1`, where it is defined" in record["remediation"]

    @pytest.mark.parametrize("collision_first", [True, False], ids=["collision-first", "declared-first"])
    def test_another_row_of_the_name_still_scopes_it_out(self, collision_first):
        """A declared name's row of the same name (no `namespace`) still scopes it out, from that row."""
        declared = {"name": "start_server", "file": "pkg/legacy/start.py", "line": 7, "entry": "pkg/__init__.py",
                    "excludeGlob": "pkg/legacy/**", "outsideInclude": False}
        rows = (self.COLLISION, declared) if collision_first else (declared, self.COLLISION)
        record, _ = self._collision(*rows)
        assert brief([record]) == [("Medium", "stale-documentation", "Stale documentation: start_server", "SKILL.md",
                                    "start_server")]
        assert "scopes out `pkg/legacy/start.py:7`, where it is defined" in record["remediation"]
        assert "pkg/shared" not in record["issue"] + record["remediation"]

    def test_a_member_named_like_its_namespace_stays_scoped_out_by_the_brief(self):
        """The ledger reads past the member, but the surface still lists it, and reconcile-coverage.py's Coverage
        Summary names it under Scoped Out by the Brief by its bare name."""
        _, surface = self._collision(self.COLLISION)
        assert surface["excluded"]["outsideScope"] == [self.COLLISION]
        pin = importlib.util.spec_from_file_location("skf_pin_reconcile_coverage",
                                                     SCRIPT.parent / "reconcile-coverage.py")
        reconcile = importlib.util.module_from_spec(pin)
        pin.loader.exec_module(reconcile)
        assert reconcile._left_out(surface) == ["- **Scoped Out by the Brief:** `start_server` (pkg/shared/utils.py:1)"]

    def test_a_fabricated_name_stays_critical_whatever_its_defined_at(self):
        stale = [{"name": "ghost", "fabricated": True, "source": "src/a.py:3", "defined_at": "src/b.py:1"}]
        records = mod.from_coverage({"branch": "enumerated", "missing": [], "stale": ["ghost"]},
                                    surface=self.EXCLUDED_SURFACE, stale=stale)
        assert brief(records) == [("Critical", "fabricated-signature", "Fabricated signature: ghost", "src/a.py:3",
                                   "ghost")]

    @pytest.mark.parametrize("kind", ["fabricated", "stale-documentation", "scoped-out", "documented-extra"])
    @pytest.mark.parametrize("written, subject", [
        (None, "the skill"),
        ("", "the skill"),
        ("SKILL.md", "`SKILL.md:3`"),
        ("references/connectors.md", "`references/connectors.md:3`"),
    ], ids=["no-skill-dir", "written-nowhere", "in-skill-md", "in-references"])
    def test_no_stale_names_issue_opens_with_a_bare_skill_md(self, tmp_path: Path, kind: str, written: str | None,
                                                             subject: str):
        """#923: every kind of stale-name gap opens its issue with the line that documents the name, else with
        the skill, whatever its Source."""
        category, name, tail, inputs = {
            "fabricated": ("fabricated-signature", "ghost", "the cited file does not define",
                           {"stale": [{"name": "ghost", "fabricated": True, "source": "src/a.py:3"}]}),
            "stale-documentation": ("stale-documentation", "nowhere", "the enumerated source API surface lacks", {}),
            "scoped-out": ("stale-documentation", "Rescoped", "scopes out (`excluded.outsideScope`)",
                           {"surface": self.BRIEFED_SURFACE, "stale": self.RESCOPED}),
            "documented-extra": ("observation", "Task", "the source still declares",
                                 {"surface": self.EXCLUDED_SURFACE, "stale": [
                                     {"name": "Task", "fabricated": False, "source": None,
                                      "defined_at": "pkg/tasks/task.py:4"}]}),
        }[kind]
        skill = None
        if written is not None:
            skill = tmp_path / "skill"
            (skill / "references").mkdir(parents=True)
            (skill / "SKILL.md").write_bytes(b"# demo\n\nSee references.\n")
            if written:
                (skill / written).write_bytes(f"# Doc\n\n`{name}(x)` is documented here.\n".encode("utf-8"))
        [record] = mod.from_coverage({"branch": "enumerated", "missing": [], "stale": [name]},
                                     skill_dir=str(skill) if skill else None, **inputs)
        assert record["category"] == category and record["issue"].endswith(tail), record
        assert record["issue"].startswith(f"{subject} documents `{name}`, which "), record
        assert not record["issue"].startswith("SKILL.md documents")

    # #922: the line that documents a stale name is the first that writes it as an export. oms-uitripled's
    # shape: the frontmatter, a shell line and a heading write `add` as a word; the reference declares it.
    UITRIPLED_SKILL = ("---\nname: demo\ndescription: Use `add` to install, as \"npx shadcn@latest add x\" does.\n"
                       "---\n# demo\n\n```bash\nnpx uitripled add x\n```\n\n## CLI (`uitripled add`)\n\n"
                       "Run `uitripled add` to install.\n")
    UITRIPLED_CATALOG = ("# Catalog\n\n## Standalone CLI internals (`uitripled add`)\n\n```ts\n"
                         "export async function add(name: string): Promise<void>\n```\n")
    SEE = "# demo\n\nSee references.\n"
    # #966: oms-cocoindex's shape, names written only as quoted items of a fenced `__all__` list
    EXPORT_LIST = ("# Connectors\n\n```python\n__all__ = [\n    \"ColumnDef\", \"ManagedConnection\",\n"
                   "    'connect',\n]\n```\n")

    @staticmethod
    def _skill_package(root: Path, files: dict[str, str | bytes]) -> Path:
        root.mkdir(parents=True, exist_ok=True)
        for rel, text in files.items():
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
        return root

    @pytest.mark.parametrize("files, name, expected", [
        ({"SKILL.md": UITRIPLED_SKILL, "references/catalog.md": UITRIPLED_CATALOG}, "add", "references/catalog.md:6"),
        # the floor first: a whole-span heading of a top-level reference before SKILL.md's unheaded fence
        ({"SKILL.md": "# demo\n\n```python\ndef get():\n    pass\n```\n",
          "references/api.md": "# API\n\n### `get(key)`\n\nReads a key.\n"}, "get", "references/api.md:3"),
        # a heading of an earlier file before an unheaded fenced declaration (#972)
        ({"SKILL.md": "# demo\n\n## get\n\nReads a key.\n",
          "references/a.md": "# A\n\n```python\ndef get():\n    pass\n```\n"}, "get", "SKILL.md:3"),
        # a nested reference: a fenced declaration, or a row of a table whose first column names exports
        ({"SKILL.md": SEE, "references/integrations/x.md": "# X\n\n```ts\nexport function get(key: string) {}\n```\n"},
         "get", "references/integrations/x.md:4"),
        ({"SKILL.md": SEE,
          "references/integrations/x.md": "# X\n\n| Function | Purpose |\n| --- | --- |\n| `get(key)` | Reads. |\n"},
         "get", "references/integrations/x.md:5"),
        # in one tier the first file wins, then the lowest line: a plain first cell before a heading's span
        ({"SKILL.md": "# demo\n\nSee below.\n\n## get\n", "references/a.md": "## get\n"}, "get", "SKILL.md:5"),
        ({"SKILL.md": "# demo\n\n| Function | Purpose |\n| --- | --- |\n| get | Reads. |\n\n## Reading with `get`\n"},
         "get", "SKILL.md:5"),
        # no export-shaped line: a paragraph, a list item, a table cell or a paragraph's next line whose code
        # span is the name, or the name and its parameters
        ({"SKILL.md": "# demo\n\nThe store has `get`.\n"}, "get", "SKILL.md:3"),
        ({"SKILL.md": "# demo\n\nThe calls:\n\n- Call `get(key)` to read.\n"}, "get", "SKILL.md:5"),
        ({"SKILL.md": "# demo\n\n| Option | Meaning |\n| --- | --- |\n| `cache` | read by `get` |\n"}, "get",
         "SKILL.md:5"),
        ({"SKILL.md": "# demo\n\nThe store reads a key\nwith `get(key)`.\n"}, "get", "SKILL.md:4"),
        # an export-shaped line of a later file before a code span of an earlier one
        ({"SKILL.md": "# demo\n\n`get(key)` reads.\n", "references/api.md": "# API\n\n## get\n"}, "get",
         "references/api.md:3"),
        # a table whose header's first cell does not name exports: its first cell is a code span, not a heading
        ({"SKILL.md": "# demo\n\n| Option | Meaning |\n| --- | --- |\n| `get` | an option |\n",
          "references/api.md": "# API\n\n## get\n"}, "get", "references/api.md:3"),
        # a Svelte block's `export let` is a component prop, not a declaration
        ({"SKILL.md": "# demo\n\n```svelte\nexport let get = 1;\n```\n",
          "references/api.md": "# API\n\n`get` reads.\n"}, "get", "references/api.md:3"),
        # a name with two floor origins is cited at the first
        ({"SKILL.md": "# demo\n\n### `get(key)`\n", "references/api.md": "# API\n\n### `get(key)`\n"}, "get",
         "SKILL.md:3"),
        # a dotted name's code spans: the lowest line wins, a paragraph before a later heading
        ({"SKILL.md": "# demo\n\nCall `Task.run(x)`.\n\n## `Task.run`\n"}, "Task.run", "SKILL.md:3"),
        # #966: a name written only as a quoted item of a fenced `__all__` list, double or single quotes
        ({"SKILL.md": SEE, "references/connectors.md": EXPORT_LIST}, "ManagedConnection",
         "references/connectors.md:5"),
        ({"SKILL.md": SEE, "references/connectors.md": EXPORT_LIST}, "connect", "references/connectors.md:6"),
        # a quoted string after an apostrophe, and in an untagged, a Svelte and a shell fence
        ({"SKILL.md": SEE, "references/a.md": "# A\n\n```python\n# don't use 'add' here\n```\n"}, "add",
         "references/a.md:4"),
        ({"SKILL.md": SEE, "references/a.md": "# A\n\n```\nnames = ['add']\n```\n"}, "add", "references/a.md:4"),
        ({"SKILL.md": SEE, "references/a.md": "# A\n\n```svelte\nconst names = ['add'];\n```\n"}, "add",
         "references/a.md:4"),
        ({"SKILL.md": SEE, "references/a.md": "# A\n\n```bash\nnpx uitripled \"add\" x\n```\n"}, "add",
         "references/a.md:4"),
        # #972: a connector author's own def in an unheaded fence, the export's heading in a reference
        ({"SKILL.md": ("# demo\n\n```python\n_P = register_provider(\"my_db\", Handler())\n\n"
                       "async def mount_table_target(db_key, *, table_name):\n    pass\n```\n"),
          "references/target-state.md": "# Target state\n\n## mount_table_target\n\nMounts a table.\n"},
         "mount_table_target", "references/target-state.md:3"),
        # #972: in one file, a later code span before an earlier fenced def
        ({"SKILL.md": SEE,
          "references/target-state.md": ("# Target state\n\n```python\nasync def mount_table_target(db_key):\n"
                                         "    pass\n```\n\n"
                                         "Connectors expose helpers like `mount_table_target(...)`.\n")},
         "mount_table_target", "references/target-state.md:8"),
        # a fenced declaration of a later file before a quoted string of an earlier one
        ({"SKILL.md": "# demo\n\n```python\n__all__ = [\"get\"]\n```\n",
          "references/a.md": "# A\n\n```python\ndef get():\n    pass\n```\n"}, "get", "references/a.md:4"),
        # oms-uitripled's `add`: the call in a list item after the export's declaration
        ({"SKILL.md": UITRIPLED_SKILL,
          "references/catalog.md": UITRIPLED_CATALOG + "\n- `add(name)` installs an item.\n"}, "add",
         "references/catalog.md:9"),
    ], ids=["issue-922", "floor-first", "heading-before-fence", "nested-fence", "nested-table-row", "first-file",
            "lowest-line", "paragraph-span", "list-item-call", "table-cell-span", "continuation-line",
            "export-shaped-before-span", "option-table-first-cell", "svelte-prop", "two-floor-origins",
            "dotted-lowest-line", "export-list-item", "export-list-single-quote", "quoted-after-apostrophe",
            "quoted-untagged-fence", "quoted-svelte-fence", "quoted-bash-fence", "connector-author-def",
            "span-after-def", "declaration-before-quoted", "uitripled-call-after-declaration"])
    def test_the_documenting_line_writes_the_name_as_an_export(self, tmp_path: Path, files: dict, name: str,
                                                               expected: str):
        skill = self._skill_package(tmp_path / "skill", files)
        assert mod._documenting_line(skill, name) == expected
        [record] = mod.from_coverage({"branch": "enumerated", "missing": [], "stale": [name]}, skill_dir=str(skill))
        assert (record["source"], record["issue"]) == (
            expected, f"`{expected}` documents `{name}`, which the enumerated source API surface lacks")
        assert record["remediation"].endswith(f"documentation at {expected}: the enumerated source surface does not "
                                              "export it.")

    def test_a_compound_export_table_header_makes_its_first_cell_export_shaped(self, tmp_path: Path):
        """#1004: in a nested reference, which the floor does not read, the first cell of a `Component / Props` or
        `Queries` table is export-shaped (floor's table headers), so it wins over SKILL.md's earlier code span; a
        `Symbol / keyword` table's first cell is a code span, so SKILL.md's earlier one wins."""
        skill = self._skill_package(tmp_path / "skill", {
            "SKILL.md": "# demo\n\nRender with `Canvas`, query with `getByRole`, join with `AND`.\n",
            "references/blocks/doc.md": "# Doc\n\n| Component / Props | Kind |\n| --- | --- |\n| `Canvas` | x |\n",
            "references/blocks/queries.md": "# Q\n\n| Queries | Kind |\n| --- | --- |\n| `getByRole` | x |\n",
            "references/blocks/operators.md": "# Ops\n\n| Symbol / keyword | Use |\n| --- | --- |\n| `AND` | x |\n"})
        assert [mod._documenting_line(skill, name) for name in ("Canvas", "getByRole", "AND")] == [
            "references/blocks/doc.md:5", "references/blocks/queries.md:5", "SKILL.md:3"]

    # Fenced code that imports `pkg`, so that a dotted path from `pkg.` is a module path (#1011 and #1041 review)
    IMPORTS_PKG = "\n```python\nimport pkg\n```\n"

    # #1011: oms-cognee's `exceptions` and `migration`, written only as module paths (`cognee.exceptions`)
    @pytest.mark.parametrize("files, name, expected", [
        # a heading's code span, and a list item's
        ({"SKILL.md": "# demo\n\n### Exceptions: `pkg.exceptions`\n"}, "exceptions", "SKILL.md:3"),
        ({"SKILL.md": "# demo\n\nPublic exports:\n\n- `pkg.migration`: schema migrations.\n"}, "migration",
         "SKILL.md:5"),
        # a heading's or an export-table first cell's whole text, a call cut at `(`, a longer path
        ({"SKILL.md": "# demo\n\n## pkg.exceptions\n"}, "exceptions", "SKILL.md:3"),
        ({"SKILL.md": "# demo\n\n| Function | Purpose |\n| --- | --- |\n| pkg.run_migrations() | Runs them. |\n"},
         "run_migrations", "SKILL.md:5"),
        ({"SKILL.md": "# demo\n\nCall `pkg.connect(url)` first.\n"}, "connect", "SKILL.md:3"),
        ({"SKILL.md": "# demo\n\nSee `pkg.modules.pipelines.task`.\n"}, "task", "SKILL.md:3"),
        # in the tier the first file wins, then the lowest line
        ({"SKILL.md": "# demo\n\nSee `pkg.other`.\n\nSee `pkg.migration`.\n\nAnd `pkg.migration`.\n",
          "references/a.md": "# A\n\n- `pkg.migration` runs.\n"}, "migration", "SKILL.md:5"),
        # a bare span of a later file and a heading of the name win; a fenced declaration does not
        ({"SKILL.md": SEE, "references/a.md": "# A\n\nThe path `a.b.task`.\n",
          "references/b.md": "# B\n\nThe `task` step.\n"}, "task", "references/b.md:3"),
        ({"SKILL.md": "# demo\n\nSee `pkg.get`.\n\n## get\n"}, "get", "SKILL.md:5"),
        ({"SKILL.md": "# demo\n\n```python\ndef connect():\n    pass\n```\n",
          "references/a.md": "# A\n\n`pkg.connect` opens a connection.\n"}, "connect", "references/a.md:3"),
    ], ids=["dotted-heading", "dotted-prose-span", "dotted-heading-text", "dotted-export-cell-call",
            "dotted-call-span", "dotted-long-path", "dotted-first-file", "module-path-after-bare-span",
            "module-path-after-heading", "module-path-before-fence"])
    def test_a_module_path_documents_its_last_segment(self, tmp_path: Path, files: dict, name: str, expected: str):
        """#1011: in a skill whose fenced code imports `pkg`, a name the skill writes only as the last segment of
        a dotted path of plain identifiers from `pkg`, once a call's `(` is cut, is documented there, a code span
        below an exact span and above a fenced declaration, a heading's or export-table first cell's text with a
        heading of the name (#1041): its Source, Issue and remediation cite that line."""
        skill = self._skill_package(tmp_path / "skill", {**files, "SKILL.md": files["SKILL.md"] + self.IMPORTS_PKG})
        assert mod._documenting_line(skill, name) == expected
        [record] = mod.from_coverage({"branch": "enumerated", "missing": [], "stale": [name]}, skill_dir=str(skill))
        assert (record["source"], record["issue"]) == (
            expected, f"`{expected}` documents `{name}`, which the enumerated source API surface lacks")
        assert record["remediation"].endswith(f"documentation at {expected}: the enumerated source surface does not "
                                              "export it.")

    def test_a_module_path_documents_only_its_last_segment(self, tmp_path: Path):
        """#1011: a path that ends in another name, a span that holds a path among other words or before a space
        and its call, a bare word, a heading that holds one among other words, the frontmatter and an HTML comment
        never document `add`."""
        skill = self._skill_package(tmp_path / "skill", {"SKILL.md": (
            "---\nname: demo\ndescription: Use `pkg.add` to install.\n---\n"
            "# demo\n\nRun pkg.add to install, or `pkg.add.all`, `import pkg.add` or `pkg.add (x)`.\n\n"
            "## Installing with pkg.add\n\n<!-- `pkg.add` -->\n" + self.IMPORTS_PKG)})
        assert mod._documenting_line(skill, "add") is None
        assert mod._documenting_line(skill, "all") == "SKILL.md:7"

    # #1041: oms-cognee's `run_migrations` row (`cognee.run_migrations`) and `wait_for_background_tasks` call lost
    # to an earlier bare span in a Confidence bullet and in a "not covered here" disclaimer
    CONFIDENCE = "# demo\n\n- **Confidence:** T1-low (2): `run_migrations`, `tools`.\n\n"
    DISCLAIMER = "# API\n\n- Top-level names not covered here: `wait_for_background_tasks`.\n"

    @pytest.mark.parametrize("files, name, expected", [
        # a heading's or export-table first cell's code span or text that is a module path, cut as floor cuts a name
        ({"SKILL.md": CONFIDENCE + "| Function | Purpose |\n| --- | --- |\n| `pkg.run_migrations` | Runs them. |\n"},
         "run_migrations", "SKILL.md:7"),
        ({"SKILL.md": CONFIDENCE + "| Function | Purpose |\n| --- | --- |\n| pkg.run_migrations() | Runs them. |\n"},
         "run_migrations", "SKILL.md:7"),
        ({"SKILL.md": "# demo\n\nSee `Client` below.\n\n### `new pkg.Client<T>(opts)`\n"}, "Client", "SKILL.md:5"),
        # a heading's module path in a later file before a bare span of an earlier one
        ({"SKILL.md": "# demo\n\n- Not covered here: `exceptions`.\n",
          "references/api.md": "# API\n\n## Errors: `pkg.exceptions`\n"}, "exceptions", "references/api.md:3"),
        # a usage form's call after `await` and a receiver, an assignment, or `new`
        ({"SKILL.md": "# demo\n\nThen `await pkg.wait_for_background_tasks()` drains them.\n",
          "references/api.md": DISCLAIMER}, "wait_for_background_tasks", "SKILL.md:3"),
        ({"SKILL.md": "# demo\n\nRead with `x = get(key)`.\n"}, "get", "SKILL.md:3"),
        ({"SKILL.md": "# demo\n\nOpen one with `const client = new Client(opts)`.\n"}, "Client", "SKILL.md:3"),
        # a call ranks with an exact span: the lowest line wins, and a heading of the name in a later file
        ({"SKILL.md": "# demo\n\nCall `pkg.get(key)`.\n\nThe `get` step.\n"}, "get", "SKILL.md:3"),
        ({"SKILL.md": "# demo\n\nCall `await pkg.get(key)`.\n", "references/api.md": "# API\n\n## get\n"}, "get",
         "references/api.md:3"),
    ], ids=["dotted-export-cell-before-bare-span", "dotted-cell-text-before-bare-span", "dotted-heading-span-cuts",
            "dotted-heading-later-file", "qualified-call-before-disclaimer", "assignment-call", "new-call",
            "qualified-call-lowest-line", "heading-before-qualified-call"])
    def test_a_qualified_export_outranks_a_bare_span(self, tmp_path: Path, files: dict, name: str, expected: str):
        """#1041: in a skill whose fenced code imports `pkg`, a heading's or export-table first cell's code span or
        text that, once floor's cuts are made, is a dotted path from `pkg` ending in the name ranks with a heading of
        the name, and a code span that calls the name after an assignment, `await`, `new` or `pkg.` ranks with a
        span of the name, so an earlier bare span no longer wins: the Source, Issue and remediation cite the line
        that documents the export."""
        skill = self._skill_package(tmp_path / "skill", {**files, "SKILL.md": files["SKILL.md"] + self.IMPORTS_PKG})
        assert mod._documenting_line(skill, name) == expected
        [record] = mod.from_coverage({"branch": "enumerated", "missing": [], "stale": [name]}, skill_dir=str(skill))
        assert (record["source"], record["issue"]) == (
            expected, f"`{expected}` documents `{name}`, which the enumerated source API surface lacks")
        assert record["remediation"].endswith(f"documentation at {expected}: the enumerated source surface does not "
                                              "export it.")

    # #1080: oms-cognee's `setup_logging`, cited at a list item saying it is out of scope for this skill before the
    # `cognee.logger` row that writes `logger = setup_logging()`. A table whose header names no exports, so the floor
    # reads none of its cells and a row's cells are what tiers 2 to 4 read.
    NOTE_TABLE = "| Option | Note |\n| --- | --- |\n"

    @pytest.mark.parametrize("skill_md, name, expected", [
        ("# demo\n\n- `load_env` and `setup_logging` are among them but out of scope for this skill.\n\n"
         "| Export | Kind | Description |\n| --- | --- | --- |\n"
         "| `pkg.logger` | logger | Bound as `logger = setup_logging()`. |\n", "setup_logging", "SKILL.md:7"),
        # the second phrase, capitalised, before a usage form's call
        ("# demo\n\n- Not covered here: `get`.\n\nCall `await pkg.get(key)`.\n", "get", "SKILL.md:5"),
        # an earlier sentence of the line keeps its span; the disclaimer's does not
        ("# demo\n\nUse `pkg.add` first. `drop` is out of scope for this skill.\n\nThe `drop` step.\n", "add",
         "SKILL.md:3"),
        ("# demo\n\nUse `pkg.add` first. `drop` is out of scope for this skill.\n\nThe `drop` step.\n", "drop",
         "SKILL.md:5"),
        # a sentence wrapped over two lines of its paragraph, the phrase too; a later sentence keeps its own line
        ("# demo\n\nThe names `drop` and `purge` are\nout of scope for this skill.\n\nCall `drop(x)`.\n", "drop",
         "SKILL.md:6"),
        ("# demo\n\nThe `drop` flag is out of scope\nfor this skill.\n", "drop", None),
        ("# demo\n\nThe names `drop` and `purge` are\nout of scope for this skill. Use `add` first.\n", "add",
         "SKILL.md:4"),
        # `?` and `!` end a sentence; a dot inside a word does not; an emphasis `_` hides no phrase
        ("# demo\n\nIs `pkg.add` the entry? `drop` is not covered here.\n", "add", "SKILL.md:3"),
        ("# demo\n\nCall `pkg.add` now! `drop` is not covered here.\n", "add", "SKILL.md:3"),
        ("# demo\n\nThe `drop` flag (v1.2) is not covered here.\n", "drop", None),
        ("# demo\n\n`drop` is _not covered here_.\n", "drop", None),
        # a name written only in a disclaimer: no line documents it
        ("# demo\n\n`drop` is not covered here.\n", "drop", None),
        # a module path (tier 4), and a heading (tier 2)
        ("# demo\n\n`pkg.exceptions` is not covered here.\n\nSee `pkg.exceptions` below.\n", "exceptions",
         "SKILL.md:5"),
        ("# demo\n\n## `drop` (out of scope for this skill)\n\nCall `drop(x)`.\n", "drop", "SKILL.md:5"),
        # a row's cells: a Note cell disclaims, the first cell stays; a description cell's disclaimer keys nothing
        ("# demo\n\n" + NOTE_TABLE + "| `drop` | Not covered here. |\n", "drop", "SKILL.md:5"),
        ("# demo\n\n" + NOTE_TABLE + "| `keep` | Unlike `drop`, which is not covered here. |\n\nThe `drop` step.\n",
         "drop", "SKILL.md:7"),
        # the phrase inside a span says nothing, and a dot inside a span ends no sentence
        ("# demo\n\nThe `drop` flag (`not covered here`).\n", "drop", "SKILL.md:3"),
        ("# demo\n\nIn `drop` and `a. b`, not covered here.\n", "drop", None),
        # a bar ends a sentence only in a table row, and an escaped bar never does
        ("# demo\n\nThe `drop` | `purge` pair is not covered here.\n", "drop", None),
        ("# demo\n\n" + NOTE_TABLE + "| `keep` | `drop` \\| B, not covered here. |\n", "drop", None),
    ], ids=["issue-case", "second-phrase-capitalised", "earlier-sentence-kept", "disclaimer-sentence-skipped",
            "wrapped-sentence", "wrapped-phrase", "sentence-after-wrap", "question-ends", "exclamation-ends",
            "dot-in-word", "underscore-emphasis", "only-a-disclaimer", "module-path", "heading", "first-cell-kept",
            "description-cell", "phrase-in-span", "dot-in-span", "bar-in-prose", "escaped-bar-in-row"])
    def test_a_not_covered_sentence_documents_nothing(self, tmp_path: Path, skill_md: str, name: str,
                                                       expected: str | None):
        """#1080: a sentence of a heading or a prose block that says the skill does not cover a name (`out of scope
        for this skill`, `not covered here`, any case, outside its code spans) keys nothing in tiers 2 to 4, so a
        later line that documents the name is its Source, its Issue's line and the line its remediation names; a
        sentence ends at `.`, `!` or `?` before whitespace or at a table row's unescaped `|`, never inside a code
        span, and runs across its block's lines. A name written only in a disclaimer is documented nowhere."""
        skill = self._skill_package(tmp_path / "skill", {"SKILL.md": skill_md + self.IMPORTS_PKG})
        assert mod._documenting_line(skill, name) == expected
        [record] = mod.from_coverage({"branch": "enumerated", "missing": [], "stale": [name]}, skill_dir=str(skill))
        doc = expected or "SKILL.md"
        assert (record["source"], record["issue"]) == (
            doc, f"{f'`{expected}`' if expected else 'the skill'} documents `{name}`, which the enumerated source "
                 "API surface lacks")
        assert record["remediation"].endswith(f"documentation at {doc}: the enumerated source surface does not "
                                              "export it.")

    def test_a_not_covered_export_cell_documents_nothing(self, tmp_path: Path):
        """#1080: in a nested reference, which the floor does not read, an export table's first cell that says the
        skill does not cover its name is no heading-tier key, so a later line that writes the name documents it."""
        skill = self._skill_package(tmp_path / "skill", {
            "SKILL.md": "# demo\n" + self.IMPORTS_PKG,
            "references/sub/api.md": ("# API\n\n| Function | Note |\n| --- | --- |\n"
                                      "| `drop` (not covered here) | x |\n\nThe `drop` step.\n")})
        assert mod._documenting_line(skill, "drop") == "references/sub/api.md:7"

    def test_a_usage_form_documents_only_the_name_it_calls(self, tmp_path: Path):
        """#1041: a comparison, an assignment or `await` with no call, a space or type arguments before the `(`, a
        longer name and an array type in an export cell never document `add`; the name a call writes does."""
        skill = self._skill_package(tmp_path / "skill", {"SKILL.md": (
            "# demo\n\nCompare `x == add(y)`, `x = add`, `await pkg.add`, `pkg.add (x)`, `pkg.add<T>(x)` and "
            "`pkg.adder(x)`.\n\n| Function | Purpose |\n| --- | --- |\n| pkg.add[] | A list. |\n"
            "| `pkg.add.all()` | All of them. |\n" + self.IMPORTS_PKG)})
        assert mod._documenting_line(skill, "add") is None
        assert (mod._documenting_line(skill, "adder"), mod._documenting_line(skill, "all")) == (
            "SKILL.md:3", "SKILL.md:8")

    @pytest.mark.parametrize("files, name, expected", [
        # a type's method row, and an instance's method call, before the module-level function's own span
        ({"SKILL.md": "# demo\n\n| Export | Description |\n|---|---|\n| `Client.connect()` | Opens it. |\n\n"
                      "- `connect(url)` opens a module-level connection\n"}, "connect", "SKILL.md:7"),
        ({"SKILL.md": "# demo\n\n## Key API: Client.connect\n\nOpen one with `client.connect(url)` or "
                      "`await client.connect(url)`.\n\n- `connect(url)` connects.\n"}, "connect", "SKILL.md:7"),
        # an attribute access in prose before the name's fenced declaration
        ({"SKILL.md": "# demo\n\nRead `store.state` after each dispatch.\n",
          "references/setup.md": "# Setup\n\n```ts\nexport type state = {\n  count: number\n}\n```\n"}, "state",
         "references/setup.md:4"),
        # a module the skill never imports qualifies nothing
        ({"SKILL.md": "# demo\n\nSee `other.migration` and `await other.wait_all()`.\n"}, "migration", None),
        # each import form names a module: an alias, a submodule's root, a `from` import, a JS namespace import
        ({"SKILL.md": "# demo\n\nSee `ops.litellm`.\n\n```python\nimport pkg.ops as ops, json\n```\n"}, "litellm",
         "SKILL.md:3"),
        ({"SKILL.md": "# demo\n\nSee `pkg.ops.litellm`.\n\n```python\nimport pkg.ops as ops\n```\n"}, "litellm",
         "SKILL.md:3"),
        ({"SKILL.md": "# demo\n\nThen `await pkg.drain()`.\n\n```python\nfrom pkg.api import add  # noqa\n```\n"},
         "drain", "SKILL.md:3"),
        ({"SKILL.md": "# demo\n\nCall `ns.get(key)`.\n\n```ts\nimport * as ns from 'pkg';\n```\n"}, "get",
         "SKILL.md:3"),
        # a relative import, a named or default JS import, and an import in a comment or a data block name none
        ({"SKILL.md": ("# demo\n\nSee `ns.get`, `x.get` and `y.get`.\n\n```python\nfrom . import ns\n# import x\n```\n"
                       "\n```ts\nimport { ns } from 'pkg';\nimport y from 'y';\n```\n\n```yaml\nimport: x\n```\n"
                       "\n<!--\n```python\nimport x\n```\n-->\n")}, "get", None),
    ], ids=["type-method-row", "receiver-call", "attribute-access", "no-import", "python-alias",
            "python-submodule-root", "python-from", "js-namespace", "no-module-bound"])
    def test_only_a_module_the_skill_imports_qualifies_a_name(self, tmp_path: Path, files: dict, name: str,
                                                              expected: str | None):
        """#1011 and #1041 review: a dotted path keys its last segment only when its first segment is a module the
        skill's fenced code imports, so a type's method row, a receiver's call or an attribute access never takes a
        stale name's gap from the line that documents it, or from its fenced declaration."""
        skill = self._skill_package(tmp_path / "skill", {**files, "SKILL.md": files["SKILL.md"] + self.IMPORTS_PKG})
        assert mod._documenting_line(skill, name) == expected
        [record] = mod.from_coverage({"branch": "enumerated", "missing": [], "stale": [name]}, skill_dir=str(skill))
        assert record["source"] == (expected or "SKILL.md")

    def test_the_append_cli_cites_the_declaration_not_the_frontmatter(self, ledger: Path, tmp_path: Path):
        """#922 through `append --from coverage --skill-dir`: oms-uitripled's `add` was cited at its frontmatter;
        without --skill-dir the skill documents it, as before."""
        skill = self._skill_package(tmp_path / "skill", {"SKILL.md": self.UITRIPLED_SKILL,
                                                         "references/catalog.md": self.UITRIPLED_CATALOG})
        coverage = write_json(tmp_path / "coverage.json", {"branch": "enumerated", "missing": [], "stale": ["add"]})
        proc = from_file(ledger, "coverage-check", "coverage", coverage, skill_dir=skill)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        [record] = ledger_records(ledger)
        assert brief([record]) == [("Medium", "stale-documentation", "Stale documentation: add",
                                    "references/catalog.md:6", "add")]
        assert record["issue"] == ("`references/catalog.md:6` documents `add`, which the enumerated source API "
                                   "surface lacks")
        assert record["remediation"] == ("Check `add` against the source and update or remove its documentation at "
                                         "references/catalog.md:6: the enumerated source surface does not export it.")
        other = tmp_path / "2.0.0" / f"test-findings-{RUN_ID}.json"
        proc = from_file(other, "coverage-check", "coverage", coverage)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        [record] = ledger_records(other)
        assert (record["source"], record["issue"]) == (
            "SKILL.md", "the skill documents `add`, which the enumerated source API surface lacks")

    # #1006: oms-uitripled's `UILibraryContextValue`, written only as a declaration without `export` in a fence,
    # which no tier reads; the validated inventory places it on the declaration's line
    CONTEXT_TYPE = "UILibraryContextValue"
    SETUP = ("# Setup\n\nWrap the app in the provider.\n\n```ts\ntype UILibraryContextValue = {\n"
             "  library: string;\n};\n```\n")
    SETUP_INVENTORY = {"exports": [{"name": CONTEXT_TYPE, "kind": "type", "description": "",
                                    "at": "references/setup.md:6"}]}

    def test_a_name_no_line_documents_takes_its_inventory_place(self, tmp_path: Path):
        """#1006: the first `at` the inventory gives the name is its Source, its Issue's line and the line its
        remediation names, on the enumerated and the scalar branch, with --skill-dir or without; a name the brief
        scopes out cites it too, and a fabricated name's Issue opens with it. Without the inventory: `SKILL.md`."""
        name = self.CONTEXT_TYPE
        skill = self._skill_package(tmp_path / "skill", {"SKILL.md": self.SEE, "references/setup.md": self.SETUP})
        assert mod._documenting_line(skill, name) is None
        cov = {"branch": "enumerated", "missing": [], "stale": [name]}
        [record] = mod.from_coverage(cov, skill_dir=str(skill), inventory=self.SETUP_INVENTORY)
        assert brief([record]) == [("Medium", "stale-documentation", f"Stale documentation: {name}",
                                    "references/setup.md:6", name)]
        assert record["issue"] == (f"`references/setup.md:6` documents `{name}`, which the enumerated source API "
                                   "surface lacks")
        assert record["remediation"] == (f"Check `{name}` against the source and update or remove its documentation "
                                         "at references/setup.md:6: the enumerated source surface does not export it.")
        [record] = mod.from_coverage(cov, skill_dir=str(skill))
        assert (record["source"], record["issue"]) == (
            "SKILL.md", f"the skill documents `{name}`, which the enumerated source API surface lacks")
        scalar = {"branch": "scalar", "staleApplicable": True, "missingCount": 0, "denominator": 3, "stale": [name]}
        [record] = mod.from_coverage(scalar, inventory=self.SETUP_INVENTORY)
        assert record["source"] == "references/setup.md:6"

        inventory = {"exports": [{"name": "Rescoped", "kind": "class", "at": "references/a.md:4"}]}
        [record] = mod.from_coverage({"branch": "enumerated", "missing": [], "stale": ["Rescoped"]},
                                     surface=self.BRIEFED_SURFACE, stale=self.RESCOPED, inventory=inventory)
        assert brief([record]) == [("Medium", "stale-documentation", "Stale documentation: Rescoped",
                                    "references/a.md:4", "Rescoped")]
        assert record["issue"].startswith("`references/a.md:4` documents `Rescoped`, which the entry point ")
        assert record["remediation"].endswith("remove the documentation of `Rescoped` at references/a.md:4.")
        inventory = {"exports": [{"name": "ghost", "kind": "function", "params": "", "at": "SKILL.md:9"}]}
        [record] = mod.from_coverage({"branch": "enumerated", "missing": [], "stale": ["ghost"]},
                                     stale=[{"name": "ghost", "fabricated": True, "source": "src/g.ts:2"}],
                                     inventory=inventory)
        assert (record["category"], record["source"]) == ("fabricated-signature", "src/g.ts:2")
        assert record["issue"].startswith("`SKILL.md:9` documents `ghost`, which ")

    @pytest.mark.parametrize("files, entries, expected", [
        # the line the inventory records wins over one a tier reads from the text
        ({"SKILL.md": "# demo\n\n`get` reads a key.\n"}, [{"name": "get", "kind": "function", "at": "SKILL.md:9"}],
         "SKILL.md:9"),
        # a line both give stays, even when the inventory's first is another: the tiers know the export's own line
        ({"SKILL.md": "# demo\n\nCall `get(key)`.\n\n## get\n"},
         [{"name": "get", "kind": "function", "at": a} for a in ("SKILL.md:3", "SKILL.md:5")], "SKILL.md:5"),
        # the inventory gives the name no place: the tier's line
        ({"SKILL.md": "# demo\n\n`get` reads a key.\n"}, [{"name": "get", "kind": "function"}], "SKILL.md:3"),
        # SKILL.md's `at` first, then the first file in path order, then its lowest line
        ({}, [{"name": "get", "kind": "function", "at": a} for a in ("references/b.md:3", "SKILL.md:20",
                                                                     "references/a.md:7")], "SKILL.md:20"),
        ({}, [{"name": "get", "kind": "function", "at": a} for a in ("references/b.md:3", "references/a.md:7",
                                                                     "./references/a.md:5")], "references/a.md:5"),
        # no `at`, a malformed one, a method's (its name is a member's) or another name's: no place
        ({}, [{"name": "get", "kind": "function"}], "SKILL.md"),
        ({}, [{"name": "get", "kind": "function", "at": a} for a in ("SKILL.md", "SKILL.md:0", ":4", 7, None)],
         "SKILL.md"),
        ({}, [{"name": "get", "kind": "method", "owner": "Client", "at": "SKILL.md:5"}], "SKILL.md"),
        ({}, [{"name": "put", "kind": "function", "at": "SKILL.md:5"}, "get"], "SKILL.md"),
    ], ids=["inventory-first", "both-agree", "tier-without-a-place", "skill-md-first", "path-then-line", "no-at", "malformed-at", "method", "other-name"])
    def test_the_inventory_place_is_the_first_at_of_the_name(self, tmp_path: Path, files: dict, entries: list,
                                                             expected: str):
        """A stale name's gap cites a line the validated inventory records for it, the one a tier reads from the text
        only when the inventory records that line too, or gives the name none."""
        skill = self._skill_package(tmp_path / "skill", {"SKILL.md": self.SEE} | files)
        [record] = mod.from_coverage({"branch": "enumerated", "missing": [], "stale": ["get"]}, skill_dir=str(skill),
                                     inventory={"exports": entries, "references": []})
        assert record["source"] == expected, record

    def test_a_stale_name_cites_its_row_not_a_sentence_that_lists_it(self, tmp_path: Path):
        """oms-storybook-react-vite: 12 stale names were cited at source-declarations.md:5, a true sentence that lists
        names another entry does export, and the gap asked to remove it. The inventory had recorded each name's own
        row. The table's header names no exports here, as `Declaration` did not then."""
        skill = self._skill_package(tmp_path / "skill", {
            "SKILL.md": self.SEE,
            "references/sub/names.md": ("# Names\n\nAn entry does export something under these names: `Listener`.\n\n"
                                        "| Name | Use |\n| --- | --- |\n| `Listener` | a type |\n")})
        assert mod._documenting_line(skill, "Listener") == "references/sub/names.md:3"
        [record] = mod.from_coverage(
            {"branch": "enumerated", "missing": [], "stale": ["Listener"]}, skill_dir=str(skill),
            inventory={"exports": [{"name": "Listener", "kind": "type", "at": "references/sub/names.md:7"}]})
        assert (record["source"], record["issue"]) == (
            "references/sub/names.md:7",
            "`references/sub/names.md:7` documents `Listener`, which the enumerated source API surface lacks")
        assert "documentation at references/sub/names.md:7:" in record["remediation"]

    def test_the_append_cli_reads_the_inventory(self, ledger: Path, tmp_path: Path):
        """#1006 through `append --from coverage --inventory`; an inventory that is no object with an `exports`
        list is refused, and nothing is written."""
        skill = self._skill_package(tmp_path / "skill", {"SKILL.md": self.SEE, "references/setup.md": self.SETUP})
        coverage = write_json(tmp_path / "coverage.json",
                              {"branch": "enumerated", "missing": [], "stale": [self.CONTEXT_TYPE]})
        inventory = write_json(tmp_path / "inventory.json", self.SETUP_INVENTORY)
        proc = from_file(ledger, "coverage-check", "coverage", coverage, skill_dir=skill, inventory=inventory)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert [r["source"] for r in ledger_records(ledger)] == ["references/setup.md:6"]
        other = tmp_path / "2.0.0" / f"test-findings-{RUN_ID}.json"
        for data, error in ((["not", "it"], "--inventory (validate-inventory.py) is not that script's result: it "
                                           "needs an object with 'exports'"),
                            ({"exports": {"get": "SKILL.md:3"}}, "--inventory: 'exports' must be a list")):
            proc = from_file(other, "coverage-check", "coverage", coverage, skill_dir=skill,
                             inventory=write_json(tmp_path / "bad.json", data))
            assert proc.returncode == 2
            assert (json.loads(proc.stdout)["code"], json.loads(proc.stdout)["error"]) == ("INVALID_INPUT", error)
            assert not other.exists()

    def test_a_name_written_only_as_a_word_documents_nothing(self, tmp_path: Path):
        """The frontmatter, a bare word, a code span that holds the name among other words or before a space, a
        heading that holds a span with the name among other words, a span in an HTML comment, a fence in one (its
        declaration or quoted string), a data block (json, yaml), an unquoted shell line, a quoted string in prose and
        a fenced quoted string that holds other words too never document `add`: the skill does, at `SKILL.md`."""
        skill = self._skill_package(tmp_path / "skill", {"SKILL.md": (
            "---\nname: demo\ndescription: Use `add` to install, as \"npx shadcn@latest add x\" does; "
            "pass \"add\" to it.\n---\n"
            "# demo\n\nRun add to install, or `uitripled add`. Pass \"add\" to it.\n\n## CLI (`uitripled add`)\n\n"
            "- `addAll()` and `add (x)` are other calls.\n\n<!-- `add` -->\n\n"
            "<!--\n```ts\nexport function add() {}\nconst names = [\"add\"];\n```\n-->\n\n"
            "```json\n{\"add\": 1}\n```\n\n```yaml\nnames: ['add']\n```\n\n"
            "```bash\nnpx uitripled add x\n```\n\n```python\nprint(\"add x\")\n```\n")})
        assert mod._documenting_line(skill, "add") is None
        [record] = mod.from_coverage({"branch": "enumerated", "missing": [], "stale": ["add"]}, skill_dir=str(skill))
        assert (record["source"], record["issue"]) == (
            "SKILL.md", "the skill documents `add`, which the enumerated source API surface lacks")
        assert record["remediation"] == ("Check `add` against the source and update or remove its documentation at "
                                         "SKILL.md: the enumerated source surface does not export it.")

    def test_an_input_that_cannot_be_read_is_skipped(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        """No SKILL.md, or a reference that is not UTF-8, leaves the floor out and the other tiers answer; a file
        that cannot be read leaves those out and the floor answers. Nothing raises."""
        coverage = mod._sibling("load-coverage-inputs.py")
        fence = "```python\ndef put():\n    pass\n```\n"
        skill = self._skill_package(tmp_path / "no-skill-md", {"references/api.md": "# API\n\n" + fence})
        assert mod._documenting_line(skill, "put") == "references/api.md:4"
        [record] = mod.from_coverage({"branch": "enumerated", "missing": [], "stale": ["put"]}, skill_dir=str(skill))
        assert record["source"] == "references/api.md:4"

        skill = self._skill_package(tmp_path / "not-utf-8", {"SKILL.md": "# demo\n\n## Reading with `get`\n",
                                                              "references/bad.md": b"# Bad \xff\n\n" + fence.encode()})
        with pytest.raises(coverage.InputError):
            coverage.floor(str(skill))
        assert (mod._documenting_line(skill, "get"), mod._documenting_line(skill, "put")) == (
            "SKILL.md:3", "references/bad.md:4")

        def unreadable(root):
            raise PermissionError(13, "Permission denied", str(root))

        skill = self._skill_package(tmp_path / "unreadable", {
            "SKILL.md": "# demo\n\n### `get(key)`\n\n" + fence + "\n```python\n__all__ = [\"keep\"]\n```\n"})
        monkeypatch.setattr(mod._sibling("locate-export-segments.py"), "skill_files", unreadable)
        assert (mod._documenting_line(skill, "get"), mod._documenting_line(skill, "put")) == ("SKILL.md:3", None)
        assert mod._documenting_line(skill, "keep") is None

    def test_the_floor_is_read_once_per_call(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        """The lines that document the stale names are read once, not once a name; without the skill package or
        a stale name, never."""
        coverage = mod._sibling("load-coverage-inputs.py")
        calls: list[str] = []
        real = coverage.floor

        def counted(skill_dir: str) -> dict:
            calls.append(skill_dir)
            return real(skill_dir)

        monkeypatch.setattr(coverage, "floor", counted)
        skill = self._skill_package(tmp_path / "skill", {
            "SKILL.md": "# demo\n\n### `get(key)`\n\n```python\ndef put():\n    pass\n```\n"})
        records = mod.from_coverage({"branch": "enumerated", "missing": [], "stale": ["get", "put", "nowhere"]},
                                    skill_dir=str(skill))
        assert [r["source"] for r in records] == ["SKILL.md:3", "SKILL.md:6", "SKILL.md"]
        assert calls == [str(skill)]
        mod.from_coverage({"branch": "enumerated", "missing": [], "stale": ["get"]})
        mod.from_coverage({"branch": "enumerated", "missing": [], "stale": []}, skill_dir=str(skill))
        assert calls == [str(skill)]

    # #678: a homonym classify-stale cannot settle is decided by the skill's own citations.
    HOMONYM = {"name": "Task", "fabricated": False, "source": None, "defined_at": None,
               "declared_in": ["pkg/models/Task.py:9", "pkg/tasks/task.py:24"], "reason": "no-entry"}

    def _homonym(self, tmp_path: Path, skill_md: str, refs: str | None = None, item: dict | None = None,
                 name: str = "Task", skill: bool = True, inventory: dict | None = None) -> dict:
        skill_dir = tmp_path / "skill"
        (skill_dir / "references").mkdir(parents=True, exist_ok=True)
        (skill_dir / "SKILL.md").write_bytes(skill_md.encode("utf-8"))
        if refs is not None:
            (skill_dir / "references" / "api.md").write_bytes(refs.encode("utf-8"))
        [record] = mod.from_coverage({"branch": "enumerated", "missing": [], "stale": [name]},
                                     surface=self.EXCLUDED_SURFACE, stale=[(item or self.HOMONYM) | {"name": name}],
                                     skill_dir=str(skill_dir) if skill else None, inventory=inventory)
        return record

    @pytest.mark.parametrize("skill_md, refs", [
        ("# demo\n\n`Task(fn)` wraps a step. `[AST:pkg/tasks/task.py:L24]`\n", None),
        ("# demo\n\nSee references.\n", "# API\n\n- `Task(fn)` wraps a step `[SRC:./pkg/tasks/task.py:L24-30]`\n"),
        ("# demo\n\n`Task(fn)` `[AST:pkg/tasks/task.py:L24]` and `[AST:pkg/tasks/__init__.py:L1]`\n", None),
        ("# demo\n\n`Task` `[AST:pkg/tasks/task.py:L24]`\nPlain text.\n`Other` `[AST:pkg/models/Task.py:L9]`\n",
         None),
        ("# demo\n\n### `Task`\n\n`[AST:pkg/tasks/task.py:L24]`\n", None),
        ("# demo\n\n`Task` `[AST:pkg/tasks/task.py:L24]` `[AST:pkg/models/Task.py]`\n", None),
        ("# demo\n\n| `Task` | class | `[AST:pkg/tasks/task.py:L24]` |\n"
         "| `Other` | class | `[AST:pkg/models/Task.py:L9]` |\n", None),
    ], ids=["skill-md", "references-src-range", "a-cited-file-that-declares-nothing", "the-other-on-a-line-without-it",
            "a-heading-then-its-citation", "a-citation-with-no-line-is-ignored", "a-row-then-another-export-s-row"])
    def test_a_homonym_the_skill_cites_once_is_a_documented_extra(self, tmp_path: Path, skill_md: str,
                                                                 refs: str | None):
        record = self._homonym(tmp_path, skill_md, refs)
        assert brief([record]) == [("Info", "observation", "Documented extra: Task", "pkg/tasks/task.py:24", "Task")]
        assert record["issue"].endswith("the source still declares; of the 2 files that declare it, the skill "
                                        "cites only `pkg/tasks/task.py`")

    # #1012: a package and the module of its own name inside it are one module, the package.
    @pytest.mark.parametrize("name, skill_md, declared_in, among", [
        ("errors", "# demo\n\n`pkg.errors` `[AST:pkg/errors/errors.py:L10]` · `[SRC:pkg/errors/__init__.py:L15]`\n",
         ["pkg/errors/__init__.py:1", "pkg/errors/errors.py:1"], 2),
        ("errors", "# demo\n\n`errors` `[AST:pkg/errors/errors.pyi:L4]` `[SRC:./pkg/errors/__init__.py:L1]`\n",
         ["pkg/errors/__init__.py:1", "pkg/errors/errors.pyi:1"], 2),
        ("errors", "# demo\n\n`errors` `[AST:pkg/errors/errors.py:L10]` `[SRC:pkg/errors/__init__.py:L15]`\n",
         ["pkg/errors/__init__.py:1", "pkg/errors/errors.py:1", "pkg/legacy/errors.py:3"], 3),
        ("errors", "# demo\n\n### `errors`\n\n`[AST:errors/errors.py:L10]` `[SRC:errors/__init__.py:L15]`\n",
         ["errors/__init__.py:1", "errors/errors.py:1"], 2),
        ("exceptions", ("# demo\n\n`cognee.exceptions` `[AST:cognee/exceptions/exceptions.py:L10]` · "
                        "`[SRC:cognee/exceptions/exceptions.py:L28-L66]` · "
                        "`[SRC:cognee/exceptions/__init__.py:L15]`\n"),
         ["cognee/exceptions/__init__.py:1", "cognee/exceptions/exceptions.py:1"], 2),
    ], ids=["a-module", "a-stub", "a-third-file-not-cited", "a-top-level-package", "both-cited-on-the-line"])
    def test_a_package_cited_with_its_same_named_module_is_a_documented_extra(
            self, tmp_path: Path, name: str, skill_md: str, declared_in: list[str], among: int):
        """Citations of only a package's `__init__.py` and a module of the name directly in its folder settle on
        the package, which the name's import path resolves to, and the issue names both files."""
        record = self._homonym(tmp_path, skill_md, item=self.HOMONYM | {"declared_in": declared_in}, name=name)
        package, module = declared_in[0].rsplit(":", 1)[0], declared_in[1].rsplit(":", 1)[0]
        assert brief([record]) == [("Info", "observation", f"Documented extra: {name}", declared_in[0], name)]
        assert record["issue"].endswith(
            f"the source still declares; of the {among} files that declare it, the skill cites only the package "
            f"`{package}` and its same-named module `{module}`, so the gap is at the package")

    @pytest.mark.parametrize("above", ["The kafka `Feed` [AST:kafka/_source.py:L444] has the same shape.",
                                       "`Feed` [AST:kafka/_source.py:L444]"], ids=["a-sentence", "a-caption"])
    def test_a_citation_above_a_form_s_block_does_not_settle_its_declaration(self, tmp_path: Path, above: str):
        """Only score-signatures.py plan reads the caption of a block (#1315): the block's own citation still makes the name
        a documented extra, not stale documentation."""
        (tmp_path / "SKILL.md").write_text(
            f"# X\n\n{above}\n\n```python\nclass Feed:\n    def watch(self) -> None\n```\n"
            "[AST:iggy/_source.py:L473]\n", encoding="utf-8")
        declared = {"declared_in": ["kafka/_source.py:444", "iggy/_source.py:473"]}
        assert mod._documented_extra_at("Feed", declared, {}, str(tmp_path), [("SKILL.md", 6)]) == (
            "iggy/_source.py:473", 2, [], ["SKILL.md:6"])

    def test_a_nested_references_file_counts(self, tmp_path: Path):
        (tmp_path / "skill" / "references" / "api").mkdir(parents=True)
        (tmp_path / "skill" / "references" / "api" / "tasks.md").write_bytes(
            b"# Tasks\n\n`Task(fn)` `[SRC:pkg/tasks/task.py:L24]`\n")
        record = self._homonym(tmp_path, "# demo\n")
        assert brief([record]) == [("Info", "observation", "Documented extra: Task", "pkg/tasks/task.py:24", "Task")]
        assert record["issue"].endswith("the source still declares; of the 2 files that declare it, the skill "
                                        "cites only `pkg/tasks/task.py`")

    @pytest.mark.parametrize("skill_md, kwargs", [
        ("# demo\n\n`Task` `[AST:pkg/tasks/task.py:L24]` `[AST:pkg/models/Task.py:L9]`\n", {}),
        ("# demo\n\n`Task` `[AST:pkg/tasks/__init__.py:L1]`\n", {}),
        ("# demo\n\n`Task`\nPlain text.\nSee `[AST:pkg/tasks/task.py:L24]`\n", {}),
        ("# demo\n\n### `Task`\n\n`[AST:pkg/tasks/task.py:L24]` `[AST:pkg/models/Task.py:L9]`\n", {}),
        ("# demo\n\n| `Task` | class |\n| `Other` | class | `[AST:pkg/tasks/task.py:L24]` |\n", {}),
        ("# demo\n\nSee `[AST:pkg/tasks/Task.py:L3]` and `[AST:pkg/models/Task.py:L9]`\n", {}),
        ("# demo\n\n`Task` `[AST:pkg/tasks/task.py:L24]`\n", {"skill": False}),
        ("# demo\n\n`Task` `[AST:pkg/tasks/task.py:L24]`\n", {"item": HOMONYM | {"declared_in": ["pkg/tasks/task.py:24"]}}),
        ("# demo\n\n`Task` `[AST:pkg/tasks/task.py:L24]`\n", {"item": HOMONYM | {"declared_in": "pkg/tasks/task.py:24"}}),
        ("# demo\n\n`Task` `[AST:pkg/tasks/task.py:L24]`\n", {"item": HOMONYM | {"declared_in": [
            "pkg/models/Task.py:9", "pkg/tasks/task.py"]}}),
        ("# demo\n\n`Task` `[AST:pkg/tasks/task.py:L24]`\n", {"item": HOMONYM | {"declared_in": None}}),
        ("# demo\n\n`Rescoped` `[AST:pkg/tasks/task.py:L24]`\n", {"name": "Rescoped"}),
        ("# demo\n\n`errors` `[AST:pkg/errors/__init__.py:L1]` `[AST:pkg/other/errors.py:L1]`\n",
         {"name": "errors", "item": HOMONYM | {"declared_in": ["pkg/errors/__init__.py:1", "pkg/other/errors.py:1"]}}),
        (("# demo\n\n`errors` `[AST:pkg/errors/__init__.py:L1]` `[AST:pkg/errors/errors.py:L1]` "
          "`[AST:pkg/errors/helpers.py:L4]`\n"),
         {"name": "errors", "item": HOMONYM | {"declared_in": [
             "pkg/errors/__init__.py:1", "pkg/errors/errors.py:1", "pkg/errors/helpers.py:4"]}}),
        ("# demo\n\n`errors` `[AST:pkg/errs/__init__.py:L1]` `[AST:pkg/errs/errors.py:L1]`\n",
         {"name": "errors", "item": HOMONYM | {"declared_in": ["pkg/errs/__init__.py:1", "pkg/errs/errors.py:1"]}}),
        ("# demo\n\n`errors` `[AST:pkg/errors/__init__.py:L1]` `[AST:pkg/errors/sub/errors.py:L1]`\n",
         {"name": "errors", "item": HOMONYM | {"declared_in": [
             "pkg/errors/__init__.py:1", "pkg/errors/sub/errors.py:1"]}}),
        ("# demo\n\n`errors` `[AST:pkg/a/errors/__init__.py:L1]` `[AST:pkg/b/errors/__init__.py:L1]`\n",
         {"name": "errors", "item": HOMONYM | {"declared_in": [
             "pkg/a/errors/__init__.py:1", "pkg/b/errors/__init__.py:1"]}}),
    ], ids=["both-cited", "neither-cited", "cited-two-lines-on", "both-on-the-next-line",
            "an-uncited-row-then-another-export-s-row", "named-only-in-a-citation", "no-skill-dir",
            "one-file", "not-a-list", "an-item-without-a-line", "no-declared-in", "rescoped",
            "a-package-and-a-module-of-another-package", "a-package-its-module-and-another-file",
            "a-package-not-named-like-it", "a-module-below-the-package-folder", "two-packages"])
    def test_any_other_homonym_stays_medium(self, tmp_path: Path, skill_md: str, kwargs: dict):
        record = self._homonym(tmp_path, skill_md, **kwargs)
        assert (record["severity"], record["category"]) == ("Medium", "stale-documentation"), record

    # #1077: oms-cocoindex documents `R = TypeVar("R")` in a fence its citation follows, and SKILL.md's export
    # rows write `R` only as a type argument of other exports (type mentions, no entry), each row citing its own
    # export's file. The inventory's `at` for `R` is that fence line.
    R_ITEM = HOMONYM | {"name": "R", "declared_in": ["pkg/app.py:20", "pkg/query.py:39"]}
    R_FORM = ('# API\n\n```python\nR = TypeVar("R", default=Any)\n\nclass QueryOutput(Generic[R]):\n'
              '    results: list[R]\n```\n[AST:pkg/query.py:L43]\n')
    R_ROW = "| `App[P, R]` | class | Runs a pipeline. `update() -> R`. | [AST:pkg/app.py:L208] |\n"
    R_ROWS = R_ROW + "| `QueryOutput[R]` | dataclass | `(results: list[R])`. | [AST:pkg/query.py:L43] |\n"
    R_AT = {"exports": [{"name": "R", "kind": "type", "description": "", "at": "references/api.md:4"}]}
    ERRORS_ITEM = HOMONYM | {"declared_in": ["pkg/errors/__init__.py:1", "pkg/errors/errors.py:1",
                                             "pkg/legacy/errors.py:3"]}

    @pytest.mark.parametrize("name, skill_md, refs, item, inventory, source, picked", [
        ("R", "# demo\n\n" + R_ROWS, R_FORM, R_ITEM, R_AT, "pkg/query.py:39",
         "its form at `references/api.md:4` cites only `pkg/query.py`"),
        ("R", "# demo\n\n" + R_ROW, R_FORM, R_ITEM, R_AT, "pkg/query.py:39",
         "its form at `references/api.md:4` cites only `pkg/query.py`"),
        ("errors", ("# demo\n\n`errors` `[AST:pkg/errors/errors.py:L10]` `[SRC:pkg/errors/__init__.py:L15]`\n\n"
                    "Legacy `errors` stay importable. `[AST:pkg/legacy/errors.py:L3]`\n"), None, ERRORS_ITEM,
         {"exports": [{"name": "errors", "kind": "module", "description": "", "at": "SKILL.md:3"}]},
         "pkg/errors/__init__.py:1",
         "its form at `SKILL.md:3` cites only the package `pkg/errors/__init__.py` and its same-named module "
         "`pkg/errors/errors.py`, so the gap is at the package"),
        ("R", "# demo\n\n" + R_ROW, R_FORM.replace("[AST:pkg/query.py:L43]", "[AST:pkg/query.py]"), R_ITEM, R_AT,
         "pkg/query.py:39", "its form at `references/api.md:4` cites only `pkg/query.py`"),
    ], ids=["type-arguments-cite-both-files", "a-type-argument-cites-another-file", "a-package-and-its-module",
            "a-form-citation-with-no-line"])
    def test_a_homonym_s_form_cites_its_declaring_file(self, tmp_path: Path, name: str, skill_md: str,
                                                       refs: str | None, item: dict, inventory: dict, source: str,
                                                       picked: str):
        """Its form's own citations at its inventory `at` pick the declaring file, before the lines that name it
        only as another export's type argument (or any other line), which cite those exports' files; a form's
        citation with no `:L<n>` part counts, though the skill's lines ignore one: on HEAD the first and third
        were Medium and the second and fourth Info at `pkg/app.py:20`."""
        record = self._homonym(tmp_path, skill_md, refs, item=item, name=name, inventory=inventory)
        among = len(item["declared_in"])
        assert brief([record]) == [("Info", "observation", f"Documented extra: {name}", source, name)]
        assert record["issue"].endswith(f"the source still declares; of the {among} files that declare it, {picked}")

    @pytest.mark.parametrize("skill_md, refs, item, inventory, expected", [
        ("# demo\n\n`R` stands for a result. `[AST:pkg/app.py:L20]`\n", R_FORM.replace("[AST:pkg/query.py:L43]", ""),
         R_ITEM, R_AT, ("Info", "pkg/app.py:20")),
        ("# demo\n\n" + R_ROW, R_FORM.replace("L43]", "L43] [AST:pkg/app.py:L20]"), R_ITEM, R_AT, ("Medium", None)),
        ("# demo\n\n" + R_ROWS, R_FORM.replace("L43]", "L43] [AST:pkg/app.py:L20]"), R_ITEM, R_AT, ("Medium", None)),
        ("# demo\n\n" + R_ROWS, R_FORM, R_ITEM, None, ("Medium", None)),
        ("# demo\n\n" + R_ROWS, R_FORM, R_ITEM, {"exports": [{"name": "R", "kind": "type", "description": ""}]},
         ("Medium", None)),
        ("# demo\n\n" + R_ROWS, R_FORM, R_ITEM,
         {"exports": [{"name": "R", "kind": "type", "description": "", "at": "references/api.md"}]}, ("Medium", None)),
        ("# demo\n\n" + R_ROWS, R_FORM, R_ITEM,
         {"exports": [{"name": "R", "kind": "type", "description": "", "at": "references/gone.md:4"}]},
         ("Medium", None)),
        ("# demo\n\n" + R_ROWS, R_FORM, R_ITEM,
         {"exports": [{"name": "R", "kind": "type", "description": "", "at": "references/api.md:40"}]},
         ("Medium", None)),
        ("# demo\n\n" + R_ROWS, R_FORM, R_ITEM,
         {"exports": [{"name": "R", "kind": "method", "description": "", "at": "references/api.md:4"}]},
         ("Medium", None)),
        ("# demo\n\n" + R_ROWS, R_FORM, R_ITEM | {"defined_at": "pkg/app.py:20"}, R_AT, ("Info", "pkg/app.py:20")),
    ], ids=["the-form-cites-none", "the-form-cites-two-the-skill-one", "the-form-cites-two-the-skill-two",
            "no-inventory", "no-at", "a-malformed-at", "an-at-in-no-skill-file", "an-at-past-the-file-end",
            "a-method-s-at", "a-defined-at-wins"])
    def test_a_homonym_s_form_that_cites_no_single_file_reads_the_skill_s_lines(
            self, tmp_path: Path, skill_md: str, refs: str, item: dict, inventory: dict | None, expected: tuple):
        """With no usable `at`, or a form whose own citations cite none of its declaring files, the skill's
        citations on lines naming it decide, worded as before. A form citing two keeps the Medium whatever those
        cite: the #1077 review found the second case an Info at `pkg/app.py`, from the row alone, since the line
        scan misses the citations after the fence. A `defined_at` still wins first."""
        record = self._homonym(tmp_path, skill_md, refs, item=item, name="R", inventory=inventory)
        severity, source = expected
        assert record["severity"] == severity, record
        if severity == "Medium":
            assert record["category"] == "stale-documentation"
            return
        assert brief([record]) == [("Info", "observation", "Documented extra: R", source, "R")]
        assert "its form" not in record["issue"]
        if item.get("defined_at"):
            assert record["issue"].endswith("the source still declares")
        else:
            assert record["issue"].endswith("of the 2 files that declare it, the skill cites only `pkg/app.py`")

    # #1077 review: the inventory gives `Task` one entry per form, a row in SKILL.md and a fenced class in
    # references/api.md, each read with its own citations.
    TASK_ROW = "# demo\n\n| `Task` | class | `[AST:pkg/tasks/task.py:L24]` |\n"
    TWO_FORMS = {"exports": [{"name": "Task", "kind": "class", "description": "", "at": "SKILL.md:3"},
                             {"name": "Task", "kind": "class", "description": "", "params": "fn, size",
                              "at": "references/api.md:4"}]}

    @pytest.mark.parametrize("refs, expected", [
        ("# API\n\n```python\nclass Task(fn, size): ...  # [AST:pkg/models/Task.py:L9]\n```\n", None),
        ("# API\n\n```python\nclass Task(fn, size): ...  # [AST:pkg/tasks/task.py:L24]\n```\n",
         "its forms at `SKILL.md:3` and `references/api.md:4` cite only `pkg/tasks/task.py`"),
        ("# API\n\n```python\nclass Task(fn, size): ...\n```\n",
         "its form at `SKILL.md:3` cites only `pkg/tasks/task.py`"),
    ], ids=["each-form-cites-another-file", "both-forms-cite-one-file", "one-form-cites-none"])
    def test_every_form_of_a_homonym_counts(self, tmp_path: Path, refs: str, expected: str | None):
        """Forms that cite two declaring files between them keep a Medium, as before #1077 (on its first fix,
        SKILL.md's form alone made it an Info at `pkg/tasks/task.py`), whatever the skill's lines cite. Forms that
        cite one name each form that cites it."""
        record = self._homonym(tmp_path, self.TASK_ROW, refs, inventory=self.TWO_FORMS)
        if expected is None:
            assert (record["severity"], record["category"]) == ("Medium", "stale-documentation"), record
            return
        assert brief([record]) == [("Info", "observation", "Documented extra: Task", "pkg/tasks/task.py:24", "Task")]
        assert record["issue"].endswith(f"of the 2 files that declare it, {expected}")

    @pytest.mark.parametrize("refs, at", [
        ("# API\n\n```python\n# [SRC:pkg/models/Task.py:L9]\nclass Task(fn, size): ...\n```\n", "references/api.md:5"),
        ("# API\n\n```python\nclass Task(fn, size): ...\n```\n[AST:pkg/models/Task.py:L9]\n", "references/api.md:4"),
        ("# API\n\n`Task(fn, size)` `[AST:pkg/models/Task.py]`\n", "references/api.md:3"),
    ], ids=["on-a-comment-line-above-in-a-fence", "after-the-closing-fence", "with-no-line"])
    def test_a_form_citation_the_skill_s_lines_miss_still_counts(self, tmp_path: Path, refs: str, at: str):
        """#1077 review: forms citing two declaring files between them fell back to the skill's lines alone,
        whose scan misses a citation on a comment line above the declaration in a fence, after a closing fence or
        with no `:L<n>`. It found SKILL.md's row only and recorded an Info "the skill cites only
        `pkg/tasks/task.py`", though the reference file's form cites `pkg/models/Task.py`. The forms' own
        citations now count with the skill's lines: a Medium."""
        inventory = {"exports": [self.TWO_FORMS["exports"][0], dict(self.TWO_FORMS["exports"][1], at=at)]}
        record = self._homonym(tmp_path, self.TASK_ROW, refs, inventory=inventory)
        assert (record["severity"], record["category"]) == ("Medium", "stale-documentation"), record

    def test_a_fenced_block_holding_two_forms_shares_no_block_citation(self, tmp_path: Path):
        """#1077 review: as score-signatures.py's plan reads them, each form reads the name's other places in its
        file, so a fenced block that holds two gives neither the citation after its closing fence. Neither cites a
        declaring file, and the skill's lines, which cite none, leave a Medium (on the first fix the first form
        took the block's citation and made it an Info at `pkg/tasks/task.py`)."""
        refs = "# API\n\n```python\nclass Task(fn)\n\nclass Task(fn, size)\n```\n[AST:pkg/tasks/task.py:L24]\n"
        inventory = {"exports": [
            {"name": "Task", "kind": "class", "description": "", "params": "fn", "at": "references/api.md:4"},
            {"name": "Task", "kind": "class", "description": "", "params": "fn, size", "at": "references/api.md:6"}]}
        record = self._homonym(tmp_path, "# demo\n\nSee references.\n", refs, inventory=inventory)
        assert (record["severity"], record["category"]) == ("Medium", "stale-documentation"), record
        # one place in the block keeps the block's citation
        record = self._homonym(tmp_path, "# demo\n\nSee references.\n", refs,
                               inventory={"exports": inventory["exports"][:1]})
        assert brief([record]) == [("Info", "observation", "Documented extra: Task", "pkg/tasks/task.py:24", "Task")]

    @pytest.mark.parametrize("item, where", [
        ({"fabricated": True, "source": "lib/a.js:285"}, "; its provenance cites `lib/a.js:285`"),
        ({"fabricated": False, "source": None, "defined_at": "lib/a.js:9"}, "; the source declares it at `lib/a.js:9`"),
        ({"fabricated": False, "source": None, "defined_at": None}, ""),
        (None, ""),
    ], ids=["fabricated", "declared", "nowhere", "not-classified"])
    @pytest.mark.parametrize("warnings", [[], ["index.js line 16: full mode does not read it"]], ids=["silent", "warned"])
    def test_a_name_a_commonjs_reading_lacks_is_not_checked_by_script(self, item, where, warnings):
        """picomatch: the runner runs no code, so a name it does not give may well be an export, warned or not. It is
        never fabricated (a Critical that blocks the run) nor stale."""
        surface = dict(self.EXCLUDED_SURFACE)
        surface["extraction"] = {**surface["extraction"], "commonjs": warnings}
        stale = None if item is None else [{"name": "makeRe", **item}]
        [record] = mod.from_coverage({"branch": "enumerated", "missing": [], "stale": ["makeRe"]}, surface=surface,
                                     stale=stale)
        assert brief([record]) == [("Info", "observation", "Not checked by script: makeRe (CommonJS export)", "SKILL.md",
                                    "makeRe")]
        assert record["issue"].endswith(f"the names read from the package's CommonJS modules lack{where}. A name set at "
                                        "run time or by another module is not read")
        assert record["remediation"].startswith("No change unless the package does not export `makeRe`:")
        # the same name on a surface ast-grep enumerated keeps its gap
        [record] = mod.from_coverage({"branch": "enumerated", "missing": [], "stale": ["makeRe"]},
                                     surface=self.EXCLUDED_SURFACE, stale=stale)
        assert "CommonJS" not in record["title"]

    @pytest.mark.parametrize("why", [None, "a file that could not be searched may hold it"], ids=["no-sign", "a-sign"])
    def test_a_name_no_file_of_the_source_holds_has_its_own_gap(self, why):
        """It never blocks the run, as an ES module's name the surface lacks does not, and neither wording calls it
        fabricated, which is said of a name the cited file does not define."""
        surface = dict(self.EXCLUDED_SURFACE)
        surface["extraction"] = {**surface["extraction"], "commonjs": []}
        cov = {"branch": "enumerated", "missing": [], "stale": ["a", "makeRe", "stands"], "sourceSearch": {
            "files": 12, "unread": [f"lib/{n}.js" for n in range(12)] if why else [],
            "unchecked": [{"name": "run.on", "at": "SKILL.md:8"}, {"name": "run.off", "at": None}],
            "absent": [{"name": "makeRe", "why": why}, {"name": "a", "why": why},
                                    {"name": "run.b", "why": "it is a member", "at": "SKILL.md:9"},
                                    {"name": "run.c", "why": "it is a member", "at": None}]}}
        surface["excluded"] = {"outsideScope": [{"name": "a", "file": "lib/index.js", "line": 1, "entry": "lib/index.js",
                                                 "excludeGlob": None, "outsideInclude": True}], "nestedEntries": []}
        records = mod.from_coverage(cov, surface=surface, stale=[{"name": "makeRe", "fabricated": True, "source": "a.js:2"}],
                                    inventory={"exports": [{"name": "makeRe", "kind": "function", "at": "SKILL.md:4"}]})
        own = ("Info", "observation") if why else ("Medium", "stale-documentation")
        assert brief(records) == [
            ("Medium", "stale-documentation", "Stale documentation: a", "SKILL.md", "a"),
            (*own, "Not found in the source: makeRe (CommonJS export)", "SKILL.md:4", "makeRe"),
            ("Info", "observation", "Not checked by script: stands (CommonJS export)", "SKILL.md", "stands"),
            ("Info", "observation", "Not found in the source: run.b (CommonJS export)", "SKILL.md:9", "run.b"),
            ("Info", "observation", "Not found in the source: run.c (CommonJS export)", "SKILL.md", "run.c"),
            ("Info", "observation", "Not checked by script: run.on (CommonJS export)", "SKILL.md:8", "run.on"),
            ("Info", "observation", "Not checked by script: run.off (CommonJS export)", "SKILL.md", "run.off")]
        assert records[1]["issue"] == (
            "`SKILL.md:4` documents `makeRe`, which the names read from the package's CommonJS modules lack; its "
            "provenance cites `a.js:2`. None of the 12 JavaScript and TypeScript files searched holds the word (in or out "
            "of the brief's scope, `node_modules` left out)" + (
                f"; {', '.join(f'`lib/{n}.js`' for n in range(10))} and 2 more could not be searched" if why else "")
            + f". That does not settle it: {why or 'a module the run did not read may still build the name or pass it on'}")
        assert records[1]["remediation"] == (
            "Check by hand that the package exports `makeRe`; if it does not, correct `makeRe` to the name the source "
            "gives it, or remove its documentation at SKILL.md:4.")
        assert records[4]["issue"].startswith("the skill documents `run.c`, which the names read from the package's "
                                              "CommonJS modules lack. None ")
        assert records[5]["remediation"].endswith("check by hand that the package exports `run.on` or that an instance has it.")
        assert records[5]["issue"].endswith("by another module is not read, nor one an instance inherits or gets in a way the "
                                            "class does not show")
        assert not any("abricated" in json.dumps(record) for record in records)

    @pytest.mark.parametrize("searched", [["x"], {"files": 1}, {"files": 1, "absent": {}}], ids=["list", "no-names", "no-list"])
    def test_a_malformed_search_is_refused(self, searched):
        with pytest.raises(mod.AdapterError, match="sourceSearch"):
            mod.from_coverage({"branch": "enumerated", "missing": [], "stale": ["a"], "sourceSearch": searched},
                              surface=self.EXCLUDED_SURFACE)

    def test_a_name_a_commonjs_reading_found_out_of_scope_keeps_the_brief_s_gap(self):
        """The runner did read that one: the brief, not the reader, leaves it out."""
        surface = dict(self.EXCLUDED_SURFACE)
        surface["extraction"] = {**surface["extraction"], "commonjs": []}
        surface["excluded"] = {"outsideScope": [{"name": "a", "file": "lib/index.js", "line": 1, "entry": "lib/index.js",
                                                 "excludeGlob": None, "outsideInclude": True}], "nestedEntries": []}
        [record] = mod.from_coverage({"branch": "enumerated", "missing": [], "stale": ["a"]}, surface=surface,
                                     stale=[{"name": "a", "fabricated": True, "source": "lib/index.js:1"}])
        assert (record["severity"], record["category"]) == ("Medium", "stale-documentation")
        assert "scopes out `lib/index.js" in record["remediation"]
        # a file the brief keeps: the gap goes where the skill documents the name
        surface["excluded"]["outsideScope"][0]["outsideInclude"] = False
        [record] = mod.from_coverage({"branch": "enumerated", "missing": [], "stale": ["a"]}, surface=surface,
                                     inventory={"exports": [{"name": "a", "kind": "function", "at": "references/api.md:4"}]})
        assert brief([record]) == [("Info", "observation", "Not checked by script: a (CommonJS export)",
                                    "references/api.md:4", "a")]

    @pytest.mark.parametrize("value, documented, gap, defines", [
        ("run", ["myRun"], ("myRun", "SKILL.md:4"), "defines as `run`, a file"),
        ("default", ["myRun"], ("myRun", "SKILL.md:4"), "defines, the module's `default`, a file"),
        ("run", ["myRun", "run"], ("run", "SKILL.md:5"), "defines, a file"),
        ("run", ["theTool", "myRun"], ("theTool", "SKILL.md:4"), "defines as `run`, a file"),
        ("run", ["run"], ("run", "SKILL.md:4"), "defines, a file"),
    ], ids=["another-name", "a-default", "both-names", "two-other-names", "the-source-s-name"])
    @pytest.mark.parametrize("scoped", [True, False], ids=["scoped-out", "not-scoped-out"])
    def test_the_gap_of_the_one_value_has_the_name_the_skill_writes(self, value, documented, gap, defines, scoped):
        """severity-and-members-2: the reader was told to remove `run` at `SKILL.md`, which never writes `run`."""
        surface = dict(self.EXCLUDED_SURFACE)
        surface["extraction"] = {**surface["extraction"], "commonjs": [], "otherNames": {value: ["myRun", "theTool"]}}
        surface["excluded"] = {"outsideScope": [{"name": value, "file": "lib/run.js", "line": 1, "entry": "index.js",
                                                 "excludeGlob": None, "outsideInclude": scoped}], "nestedEntries": []}
        inventory = {"exports": [{"name": n, "kind": "function", "at": f"SKILL.md:{line}"} for line, n in enumerate(documented, 4)]
                     + [{"name": "start", "kind": "method", "owner": "myRun", "at": "SKILL.md:9"}]}
        [record] = mod.from_coverage({"branch": "enumerated", "missing": [], "stale": [value]}, surface=surface,
                                     inventory=inventory)
        name, at = gap
        assert (record["export"], record["source"]) == gap
        assert record["issue"].startswith(f"`{at}` documents `{name}`, which ")
        if scoped:
            assert (record["title"], defines in record["issue"]) == (f"Stale documentation: {name}", True)
            assert record["remediation"].endswith(f"else remove the documentation of `{name}` at {at}.")
        else:
            assert record["title"] == f"Not checked by script: {name} (CommonJS export)"

    # #1005: oms-storybook documents @vitest/spy's `Mock`, cited at spy.ts's `export type * from '@vitest/spy'`,
    # which no script resolves, so the enumerated surface never holds the names it passes on.
    SPY = {"file": "code/core/src/test/spy.ts", "line": 15, "statement": "export type * from '@vitest/spy';"}
    SPY_MD = "# demo\n\n`Mock` mocks a function. `[AST:code/core/src/test/spy.ts:L15]`\n"
    UNPLACED = {"name": "Mock", "fabricated": False, "source": None, "defined_at": None, "declared_in": [],
                "reason": "no-entry"}
    STARRED_TITLE = "Not checked by script: Mock (another package's export *)"

    def _starred(self, tmp_path: Path, skill_md: str = SPY_MD, stars: object = (SPY,), item: dict | None = UNPLACED,
                 surface: dict | None = None, skill: bool = True, refs: str | None = None) -> dict:
        skill_dir = tmp_path / "skill"
        (skill_dir / "references").mkdir(parents=True, exist_ok=True)
        (skill_dir / "SKILL.md").write_bytes(skill_md.encode("utf-8"))
        if refs is not None:
            (skill_dir / "references" / "api.md").write_bytes(refs.encode("utf-8"))
        surface = dict(self.EXCLUDED_SURFACE if surface is None else surface)
        if stars is not None:
            surface["unresolvedStars"] = list(stars) if isinstance(stars, tuple) else stars
        [record] = mod.from_coverage({"branch": "enumerated", "missing": [], "stale": ["Mock"]}, surface=surface,
                                     stale=None if item is None else [item],
                                     skill_dir=str(skill_dir) if skill else None)
        return record

    @pytest.mark.parametrize("kwargs, where", [
        ({}, "SKILL.md:3"),
        ({"item": None}, "SKILL.md:3"),
        ({"surface": SURFACE | {"extraction": None}}, "SKILL.md:3"),
        ({"item": UNPLACED | {"declared_in": ["pkg/a/mock.ts:1", "pkg/b/mock.ts:1"]}}, "SKILL.md:3"),
        ({"skill_md": "# demo\n\nSee references.\n",
          "refs": "# API\n\n- `Mock` `[SRC:./code/core/src/test/spy.ts:L15-L15]`\n"}, "references/api.md:3"),
        ({"skill_md": "# demo\n\n### `Mock`\n\n`[AST:code/core/src/test/spy.ts:L15]`\n"}, "SKILL.md:3"),
        ({"skill_md": "# demo\n\n| `Mock` | type | `[AST:code/core/src/test/spy.ts:L15]` |\n"
                      "| `Spy` | type | `[AST:code/core/src/test/other.ts:L3]` |\n"}, "SKILL.md:3"),
    ], ids=["classify-stale-placed-it-nowhere", "no-classify-stale", "a-surface-with-no-extraction",
            "a-homonym-cited-at-neither-file", "a-reference-file-and-a-range", "a-heading-then-its-citation",
            "a-row-then-another-export-s-row"])
    def test_a_name_cited_at_another_packages_star_is_not_checked_by_script(self, tmp_path: Path, kwargs: dict,
                                                                           where: str):
        """An Info `observation` at the documenting line, naming the star statement and its file and asking no
        change unless that package lacks the name."""
        record = self._starred(tmp_path, **kwargs)
        assert brief([record]) == [("Info", "observation", self.STARRED_TITLE, where, "Mock")]
        star = "`export type * from '@vitest/spy';` (`code/core/src/test/spy.ts:15`)"
        assert record["remediation"] == (
            f"No change unless the other package does not export `Mock`: a file the skill cites passes on that "
            f"package's names through {star}, and no script reads them, so check by hand that the package exports "
            "`Mock`.")
        assert record["issue"] == (f"`{where}` documents `Mock`, which the enumerated source API surface lacks; a "
                                   f"file the skill cites passes on another package's names through {star}, which "
                                   "no script resolves")
        assert record["severity"] not in mod.BLOCKING

    def test_each_star_of_a_cited_file_is_named(self, tmp_path: Path):
        """The runner's star has no line; a file the skill does not cite names nothing."""
        runner = {"file": "./code/core/src/test/spy.ts", "line": None, "statement": "export * from 'tinyspy'"}
        other = {"file": "code/core/src/index.ts", "line": 2, "statement": "export * from 'zod'"}
        record = self._starred(tmp_path, stars=(self.SPY, runner, other))
        assert record["title"] == self.STARRED_TITLE
        assert ("through `export type * from '@vitest/spy';` (`code/core/src/test/spy.ts:15`) and `export * from "
                "'tinyspy'` (`./code/core/src/test/spy.ts`), and no script") in record["remediation"]
        assert "zod" not in record["remediation"] + record["issue"]

    def test_the_deep_tier_s_record_of_the_name_stays_its_own_gap(self, tmp_path: Path, ledger: Path):
        """#1005 review, #1084: §5b appends `signature-gaps.json`, which holds the Deep tier's `Not checked by
        script: {name}` that score-signatures.py records from a judge's `doc_errors`, then the coverage call's
        records, at the same documenting line. The script's record has a title of its own, so the ledger keeps
        both, neither one a duplicate of the other."""
        starred = self._starred(tmp_path)
        doc = {"severity": "Info", "category": "observation", "title": "Not checked by script: Mock",
               "source": "SKILL.md:3", "export": "Mock",
               "remediation": "Correct the documentation to match the source; no script checks this."}
        assert json.loads(append(ledger, "coverage-check", [doc]).stdout)["appended"] == ["GAP-001"]
        out = json.loads(append(ledger, "coverage-check", [starred, doc]).stdout)
        assert (out["appended"], out["duplicates"]) == (["GAP-002"], ["GAP-001"])
        assert [r["title"] for r in ledger_records(ledger)] == ["Not checked by script: Mock", self.STARRED_TITLE]

    @pytest.mark.parametrize("kwargs", [
        {"skill_md": "# demo\n\n`Mock` mocks. `[AST:code/core/src/test/other.ts:L15]`\n"},
        {"skill_md": "# demo\n\n`Mock` mocks. `[AST:code/core/src/test/spy.ts]`\n"},
        {"skill_md": "# demo\n\n`Mock` mocks.\nPlain text.\nSee `[AST:code/core/src/test/spy.ts:L15]`\n"},
        {"skill_md": "# demo\n\n| `Mock` | type | Mocks. |\n| `Spy` | type | `[AST:code/core/src/test/spy.ts:L15]` |\n"},
        {"skill": False},
        {"stars": None},
        {"stars": "code/core/src/test/spy.ts"},
        {"stars": ({"file": "code/core/src/test/spy.ts", "line": 15},
                   {"file": 3, "statement": "export * from 'x'"}, "code/core/src/test/spy.ts")},
        {"item": UNPLACED | {"defined_at": "code/core/src/test/mock.ts:3"}, "surface": SURFACE | {"extraction": None}},
    ], ids=["another-file-cited", "a-citation-with-no-line", "cited-on-a-line-without-it",
            "an-uncited-row-then-another-export-s-row", "no-skill-dir",
            "no-unresolved-stars", "not-a-list", "malformed-items", "a-declaration-no-extraction-can-place"])
    def test_any_other_unplaced_name_stays_medium(self, tmp_path: Path, kwargs: dict):
        record = self._starred(tmp_path, **kwargs)
        where = "SKILL.md:3" if kwargs.get("skill", True) else "SKILL.md"
        assert brief([record]) == [("Medium", "stale-documentation", "Stale documentation: Mock", where, "Mock")], \
            record

    def test_a_scoped_out_or_fabricated_name_keeps_its_gap(self, tmp_path: Path):
        """A row that says the brief scopes the name's file out keeps the scoped-out Medium, and a fabricated
        name with no map entry at a star's own line (an older classify-stale, #1070) stays Critical, whatever
        star the file the skill cites holds."""
        rescoped = {"name": "Mock", "file": "code/core/src/old.ts", "line": 2, "entry": "code/core/src/index.ts",
                    "excludeGlob": "code/core/src/old.ts", "outsideInclude": False}
        surface = self.SURFACE | {"extraction": {"status": "ok"},
                                  "excluded": {"outsideScope": [rescoped], "nestedEntries": []}}
        record = self._starred(tmp_path, surface=surface)
        assert (record["severity"], record["title"]) == ("Medium", "Stale documentation: Mock")
        assert "scopes out `code/core/src/old.ts:2`, where it is defined" in record["remediation"]
        record = self._starred(tmp_path, item=self.UNPLACED | {"fabricated": True,
                                                                "source": "code/core/src/test/spy.ts:15"})
        assert brief([record]) == [("Critical", "fabricated-signature", "Fabricated signature: Mock",
                                    "code/core/src/test/spy.ts:15", "Mock")]

    # #1070: the map cites `Mock` at spy.ts:4, `export type * from '@vitest/spy';` itself, which classify-stale
    # keeps fabricated (no definition there) and reads as the entry's `star`.
    RUNNER = {"file": "code/core/src/test/spy.ts", "line": None, "statement": "export * from '@vitest/spy'"}
    PER_FILE = {"file": "code/core/src/test/spy.ts", "line": 4, "statement": "export type * from '@vitest/spy';"}
    AT_STAR = {"source_file": "code/core/src/test/spy.ts", "source_line": 4, "line_check": "checked",
               "definition_lines": [], "star": "@vitest/spy"}
    MAPPED = {"name": "Mock", "fabricated": True, "source": "code/core/src/test/spy.ts:4", "defined_at": None,
              "declared_in": None, "reason": "not-defined", "entries": [AT_STAR]}
    UNCITED_MD = "# demo\n\n`Mock` mocks a function.\n"

    @staticmethod
    def _mapped_wording(star: str, where: str | None) -> tuple[str, str]:
        """The remediation and issue of a name whose map entry cites the star's own line."""
        doc = f"`{where}`" if where else "the skill"
        return (f"No change unless the other package does not export `Mock`: its provenance map cites it at {star}, "
                "which passes on that package's names, and no script reads them, so check by hand that the package "
                "exports `Mock`.",
                f"{doc} documents `Mock`, which the enumerated source API surface lacks; its provenance map cites it "
                f"at {star}, which passes on another package's names and which no script resolves")

    @pytest.mark.parametrize("skill", [True, False], ids=["skill-dir", "no-skill-dir"])
    @pytest.mark.parametrize("star, statement", [
        (RUNNER, "export * from '@vitest/spy'"), (PER_FILE, "export type * from '@vitest/spy';")],
        ids=["the-runner-s-star", "a-per-file-star"])
    def test_a_map_entry_at_the_star_s_line_is_not_checked_by_script(self, tmp_path: Path, skill: bool,
                                                                     star: dict, statement: str):
        """A fabricated name whose map entry cites the line of a star the surface lists, matched by file and
        module (the runner's star has no line), reads like that star: the Info observation at the documenting
        line, else SKILL.md, naming the statement at the entry's file and line, never blocking."""
        record = self._starred(tmp_path, skill_md=self.UNCITED_MD, stars=(star,), item=self.MAPPED, skill=skill)
        where = "SKILL.md:3" if skill else None
        assert brief([record]) == [("Info", "observation", self.STARRED_TITLE, where or "SKILL.md", "Mock")]
        remediation, issue = self._mapped_wording(f"`{statement}` (`code/core/src/test/spy.ts:4`)", where)
        assert (record["remediation"], record["issue"]) == (remediation, issue)
        assert record["severity"] not in mod.BLOCKING

    @pytest.mark.parametrize("item", [
        MAPPED | {"fabricated": False, "reason": "unchecked", "declared_in": [], "entries": [
            {"source_file": None, "source_line": None, "line_check": "no-file", "definition_lines": None}, AT_STAR]},
        MAPPED | {"entries": [{"source_file": "code/core/src/test/gone.ts", "source_line": 2,
                               "line_check": "file-missing", "definition_lines": None}, AT_STAR, AT_STAR]},
        MAPPED | {"entries": [AT_STAR | {"source_file": ".\\code\\core\\src\\test\\spy.ts", "source_line": "4"}]},
        MAPPED | {"entries": [AT_STAR | {"source_line": "+4"}]},
    ], ids=["not-fabricated", "one-entry-of-several-and-a-repeat", "a-path-and-line-as-recorded",
            "a-line-int-reads"])
    def test_any_entry_at_the_star_s_line_reads_like_it(self, tmp_path: Path, item: dict):
        """An `unchecked` name (another entry has no file), a Medium before #1070, reads the same with no
        --skill-dir; one matching entry of several lifts a fabricated name, a repeat named once; the entry's file
        compares as citations do and is named as recorded."""
        record = self._starred(tmp_path, skill_md=self.UNCITED_MD, stars=(self.RUNNER,), item=item, skill=False)
        assert brief([record]) == [("Info", "observation", self.STARRED_TITLE, "SKILL.md", "Mock")]
        file = item["entries"][-1]["source_file"]
        remediation, issue = self._mapped_wording(f"`export * from '@vitest/spy'` (`{file}:4`)", None)
        assert (record["remediation"], record["issue"]) == (remediation, issue)

    def test_two_stars_cited_by_the_map_are_both_named(self, tmp_path: Path):
        other = {"source_file": "code/core/src/index.ts", "source_line": 2, "line_check": "checked",
                 "definition_lines": [], "star": "tinyspy"}
        stars = (self.RUNNER, {"file": "code/core/src/index.ts", "line": 2, "statement": "export * from 'tinyspy';"})
        record = self._starred(tmp_path, skill_md=self.UNCITED_MD, stars=stars, skill=False,
                               item=self.MAPPED | {"entries": [self.AT_STAR, other]})
        assert record["title"] == self.STARRED_TITLE
        assert ("its provenance map cites it at `export * from '@vitest/spy'` (`code/core/src/test/spy.ts:4`) and "
                "`export * from 'tinyspy';` (`code/core/src/index.ts:2`), which pass on that package's names"
                ) in record["remediation"]

    def test_a_skill_citation_of_the_star_s_file_keeps_1005_s_record(self, tmp_path: Path):
        """When the skill's citations give the star too, the record is #1005's, byte for byte."""
        cited = "# demo\n\n`Mock` mocks a function. `[AST:code/core/src/test/spy.ts:L4]`\n"
        record = self._starred(tmp_path, skill_md=cited, stars=(self.RUNNER,), item=self.MAPPED)
        assert record == self._starred(tmp_path, skill_md=cited, stars=(self.RUNNER,))
        assert "a file the skill cites passes on that package's names through" in record["remediation"]

    @pytest.mark.parametrize("item", [MAPPED, MAPPED | {"fabricated": False, "reason": "unchecked"}],
                             ids=["fabricated", "not-fabricated"])
    def test_a_map_entry_s_star_the_skill_cites_no_file_of_is_named_too(self, tmp_path: Path, item: dict):
        """#1070 review: the skill cites `Mock` at other.ts, whose star passes on tinyspy, but the map entry at
        spy.ts's star is what lifts a fabricated name, so the record names that star too, at the entry's file
        and line (on the first fix it named only other.ts's)."""
        cited = "# demo\n\n`Mock` mocks a function. `[AST:code/other.ts:L2]`\n"
        other = {"file": "code/other.ts", "line": 2, "statement": "export * from 'tinyspy';"}
        record = self._starred(tmp_path, skill_md=cited, stars=(self.PER_FILE, other), item=item)
        assert brief([record]) == [("Info", "observation", self.STARRED_TITLE, "SKILL.md:3", "Mock")]
        theirs = "`export * from 'tinyspy';` (`code/other.ts:2`)"
        entry = "`export type * from '@vitest/spy';` (`code/core/src/test/spy.ts:4`)"
        assert record["remediation"] == (
            f"No change unless the other package does not export `Mock`: a file the skill cites passes on that "
            f"package's names through {theirs}, its provenance map cites it at {entry}, which passes on that "
            "package's names, and no script reads them, so check by hand that the package exports `Mock`.")
        assert record["issue"] == (
            f"`SKILL.md:3` documents `Mock`, which the enumerated source API surface lacks; a file the skill cites "
            f"passes on another package's names through {theirs}, which no script resolves, and its provenance map "
            f"cites it at {entry}, which passes on another package's names and which no script resolves")

    def test_a_map_entry_at_the_star_s_line_the_brief_scopes_out_keeps_its_medium(self, tmp_path: Path):
        rescoped = {"name": "Mock", "file": "code/core/src/old.ts", "line": 2, "entry": "code/core/src/index.ts",
                    "excludeGlob": "code/core/src/old.ts", "outsideInclude": False}
        surface = self.SURFACE | {"extraction": {"status": "ok"},
                                  "excluded": {"outsideScope": [rescoped], "nestedEntries": []}}
        record = self._starred(tmp_path, skill_md=self.UNCITED_MD, stars=(self.RUNNER,), item=self.MAPPED,
                               surface=surface, skill=False)
        assert (record["severity"], record["title"]) == ("Medium", "Stale documentation: Mock")
        assert "scopes out `code/core/src/old.ts:2`, where it is defined" in record["remediation"]

    @pytest.mark.parametrize("kwargs", [
        {"item": MAPPED | {"source": "code/core/src/test/spy.ts:5",
                           "entries": [AT_STAR | {"source_line": 5, "star": "./local"}]}},
        {"item": MAPPED | {"source": "code/core/src/test/spy.ts:6",
                           "entries": [{k: v for k, v in AT_STAR.items() if k != "star"} | {"source_line": 6}]}},
        {"item": MAPPED | {"entries": [AT_STAR | {"star": "tinyspy"}]}},
        {"stars": ({"file": "code/core/src/index.ts", "line": None, "statement": "export * from '@vitest/spy'"},)},
        {"stars": None},
        {"stars": "code/core/src/test/spy.ts"},
        {"stars": ({"file": "code/core/src/test/spy.ts", "line": None},)},
        {"item": MAPPED | {"entries": "code/core/src/test/spy.ts:4"}},
        {"item": MAPPED | {"entries": [3, None]}},
        {"item": MAPPED | {"entries": [AT_STAR | {"star": 3}]}},
        {"item": MAPPED | {"entries": [AT_STAR | {"star": ""}]}},
        {"item": MAPPED | {"entries": [AT_STAR | {"source_file": None}]}},
        {"item": MAPPED | {"entries": [AT_STAR | {"source_file": " "}]}},
    ], ids=["a-relative-star-line", "a-const-line", "a-module-no-star-lists", "a-star-of-another-file",
            "no-unresolved-stars", "stars-not-a-list", "a-star-with-no-statement", "entries-not-a-list",
            "entries-not-objects", "a-star-not-a-string", "an-empty-star", "no-source-file", "a-blank-source-file"])
    @pytest.mark.parametrize("skill", [True, False], ids=["skill-dir", "no-skill-dir"])
    def test_any_other_map_entry_keeps_the_name_fabricated(self, tmp_path: Path, kwargs: dict, skill: bool):
        kwargs = {"stars": (self.RUNNER,), "item": self.MAPPED} | kwargs
        record = self._starred(tmp_path, skill_md=self.UNCITED_MD, skill=skill, **kwargs)
        assert brief([record]) == [("Critical", "fabricated-signature", "Fabricated signature: Mock",
                                    kwargs["item"]["source"], "Mock")], record

    @pytest.mark.parametrize("skill", [True, False], ids=["skill-dir", "no-skill-dir"])
    def test_a_declared_name_with_a_map_entry_at_the_star_s_line_stays_medium(self, tmp_path: Path, skill: bool):
        """A name the source declares (`defined_at`) that the run cannot confirm as a documented extra (no
        `extraction`) keeps its Medium, though another of its entries cites the star's own line."""
        item = self.MAPPED | {"fabricated": False, "reason": "defined", "defined_at": "code/core/src/test/mock.ts:3",
                              "entries": [self.AT_STAR, {"source_file": "code/core/src/test/mock.ts", "source_line": 3,
                                                         "line_check": "checked", "definition_lines": [3]}]}
        record = self._starred(tmp_path, skill_md=self.UNCITED_MD, stars=(self.RUNNER,), item=item,
                               surface=self.SURFACE | {"extraction": None}, skill=skill)
        assert brief([record]) == [("Medium", "stale-documentation", "Stale documentation: Mock",
                                    "SKILL.md:3" if skill else "SKILL.md", "Mock")], record

    def test_a_name_with_no_map_entry_at_a_star_reads_no_star(self, monkeypatch):
        """Without --skill-dir, a stale name none of whose entries has a `star` reads no `unresolvedStars`
        (and loads no script beside this one for it), as before #1070."""
        monkeypatch.setattr(mod, "_star_files", lambda surface: pytest.fail("read unresolvedStars"))
        surface = self.EXCLUDED_SURFACE | {"unresolvedStars": [self.RUNNER]}
        stale = [self.MAPPED | {"entries": [{k: v for k, v in self.AT_STAR.items() if k != "star"}]},
                 {"name": "Spy", "fabricated": False, "source": None, "defined_at": None, "declared_in": [],
                  "reason": "no-entry", "entries": []}]
        records = mod.from_coverage({"branch": "enumerated", "missing": [], "stale": ["Mock", "Spy"]},
                                    surface=surface, stale=stale)
        assert [(r["severity"], r["title"]) for r in records] == [
            ("Critical", "Fabricated signature: Mock"), ("Medium", "Stale documentation: Spy")]

    def test_a_member_of_a_class_not_read_is_no_name_of_the_star(self):
        """The file the skill cites holds an `export *` too: no package exports `App.ghost`, so the gap names the class."""
        surface = self.EXCLUDED_SURFACE | {"unresolvedStars": [self.RUNNER]}
        item = self.MAPPED | {"name": "App.ghost", "fabricated": False, "reason": "unchecked",
                              "unread_classes": [{"name": "Widget", "module": "acme-ui"}]}
        [record] = mod.from_coverage({"branch": "enumerated", "missing": [], "stale": ["App.ghost"]}, surface=surface, stale=[item])
        assert (record["severity"], record["title"]) == ("Medium", "Not checked by script: App.ghost (class not read)")

    @pytest.mark.parametrize("excluded, message", [
        (["Rescoped"], "'excluded' must be an object"),
        ({"outsideScope": "Rescoped"}, "'excluded.outsideScope' must be a list"),
    ])
    def test_a_malformed_excluded_is_invalid_input(self, excluded, message):
        """Read once a stale name that is not fabricated (one a map entry's star lifts included, #1070) needs it:
        no stale name, or a fabricated one alone, never reads it."""
        ghost = {"name": "ghost", "fabricated": True, "source": "src/a.py:3"}
        for extraction in ({"status": "ok"}, None):
            surface = self.SURFACE | {"extraction": extraction, "excluded": excluded}
            with pytest.raises(mod.AdapterError, match=re.escape(message)):
                mod.from_coverage({"branch": "enumerated", "missing": [], "stale": ["Task"]},
                                  surface=surface, stale=[{"name": "Task", "fabricated": False}])
            assert mod.from_coverage({"branch": "enumerated", "missing": ["fetchData"], "stale": []},
                                     surface=surface, stale=[])[0]["category"] == "missing-export"
            [record] = mod.from_coverage({"branch": "enumerated", "missing": [], "stale": ["ghost"]},
                                         surface=surface, stale=[ghost])
            assert record["category"] == "fabricated-signature"
            with pytest.raises(mod.AdapterError, match=re.escape(message)):
                mod.from_coverage({"branch": "enumerated", "missing": [], "stale": ["Mock"]},
                                  surface=surface | {"unresolvedStars": [self.RUNNER]}, stale=[self.MAPPED])

    def test_the_defined_at_extensions_are_the_verifiers(self):
        """`_DEFINED_AT_RE` takes the files classify-stale reads a `defined_at` in, and no other."""
        path = SCRIPT.parents[2] / "bmod-skf" / "scripts" / "skf-verify-provenance-completeness.py"
        note = "# Keep identical to PYTHON_EXTENSIONS | TSJS_EXTENSIONS in skf-verify-provenance-completeness.py."
        assert note in SCRIPT.read_text(encoding="utf-8")
        pin = importlib.util.spec_from_file_location("skf_pin_verify_provenance", path)
        verifier = importlib.util.module_from_spec(pin)
        pin.loader.exec_module(verifier)
        assert mod._DEFINED_AT_EXTENSIONS == verifier.PYTHON_EXTENSIONS | verifier.TSJS_EXTENSIONS
        for ext in mod._DEFINED_AT_EXTENSIONS:
            assert mod._DEFINED_AT_RE.match(f"pkg/m{ext}:7"), ext
        assert not mod._DEFINED_AT_RE.match("pkg/m.rb:7")

    @pytest.mark.parametrize("branch", ["scalar", "stack"])
    def test_a_missing_count_is_one_gap(self, branch: str):
        records = mod.from_coverage({"branch": branch, "denominator": 10, "documented": 7, "missing": [],
                                     "missingCount": 3, "numeratorSource": "lookup"}, metadata="pkg/metadata.json")
        assert brief(records) == [("Medium", "missing-export", "3 of 10 exports not documented",
                                   "pkg/metadata.json", None)]

    def test_a_verified_numerator_names_each_absent_export(self):
        cov = {"branch": "scalar", "denominator": 4, "documented": 2, "missing": [], "missingCount": 2,
               "numeratorSource": "verified"}
        records = mod.from_coverage(
            cov, numerator={"inflated": True, "absent": ["alpha", "beta"]},
            provenance={"entries": [{"export_name": "alpha", "source_file": "src/a.ts", "source_line": 7},
                                    {"export_name": "alpha", "source_file": "src/z.ts", "source_line": 1}]})
        assert brief(records) == [("Medium", "missing-export", "Missing export: alpha", "src/a.ts:7", "alpha"),
                                  ("Medium", "missing-export", "Missing export: beta", "metadata.json", "beta")]
        with pytest.raises(mod.AdapterError, match="--numerator"):
            mod.from_coverage(cov)

    # #791, #792: reconcile-coverage.py's scalar result over a named surface set lists its missing and stale names.
    SCALAR_OVER_SET = {"branch": "scalar", "denominator": 5, "documented": 3, "missing": [], "missingCount": 0,
                       "stale": ["phantomOne"], "staleCount": 1, "staleApplicable": True,
                       "numeratorSource": "surface", "surfaceSet": "tier_a_include"}

    def test_a_scalar_stale_name_is_classified_as_the_barrel_branchs(self, ledger: Path, tmp_path: Path):
        coverage = write_json(tmp_path / "coverage.json", self.SCALAR_OVER_SET)
        stale = write_json(tmp_path / "stale.json", [{"name": "phantomOne", "fabricated": True,
                                                       "source": "src/phantom.ts:3", "reason": "not-defined"}])
        proc = from_file(ledger, "coverage-check", "coverage", coverage, stale=stale)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert brief(ledger_records(ledger)) == [
            ("Critical", "fabricated-signature", "Fabricated signature: phantomOne", "src/phantom.ts:3", "phantomOne")]
        other = tmp_path / "2.0.0" / f"test-findings-{RUN_ID}.json"
        proc = from_file(other, "coverage-check", "coverage", coverage)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert brief(ledger_records(other)) == [
            ("Medium", "stale-documentation", "Stale documentation: phantomOne", "SKILL.md", "phantomOne")]

    def test_a_scalar_missing_name_is_one_gap_at_its_surface_file(self):
        cov = self.SCALAR_OVER_SET | {"missing": ["delta"], "missingCount": 1, "stale": [], "staleCount": 0}
        surface = {"exports": [{"name": "delta", "kind": "function", "file": "src/index.ts", "line": 4}]}
        records = mod.from_coverage(cov, surface=surface, metadata="pkg/metadata.json")
        assert brief(records) == [("Medium", "missing-export", "Missing export: delta", "src/index.ts:4", "delta")]

    def test_a_scalar_lookup_over_all_keeps_the_count_gap_beside_its_stale_names(self):
        """Over `all` (or a set the surface does not trust) the lookup counts: the count gap, or the verified
        numerator's absent names, and the stale names still classified against `all`."""
        cov = self.SCALAR_OVER_SET | {"missingCount": 2, "numeratorSource": "lookup"}
        cov.pop("surfaceSet")
        records = mod.from_coverage(cov, metadata="pkg/metadata.json")
        assert brief(records) == [
            ("Medium", "missing-export", "2 of 5 exports not documented", "pkg/metadata.json", None),
            ("Medium", "stale-documentation", "Stale documentation: phantomOne", "SKILL.md", "phantomOne")]
        verified = cov | {"numeratorSource": "verified"}
        records = mod.from_coverage(verified, numerator={"inflated": True, "absent": ["alpha"]},
                                    metadata="pkg/metadata.json")
        assert brief(records) == [
            ("Medium", "missing-export", "Missing export: alpha", "pkg/metadata.json", "alpha"),
            ("Medium", "stale-documentation", "Stale documentation: phantomOne", "SKILL.md", "phantomOne")]

    @pytest.mark.parametrize("missing, missing_count, residual", [
        (["delta"], 3, ["2 of 5 exports not documented beyond the tier_a_include set"]),
        (["delta", "epsilon"], 1, []),
        (["delta"], 1, []),
    ], ids=["count-above-the-names", "count-below-the-names", "count-equal"])
    def test_a_counted_set_adds_a_residual_count_gap_only_above_its_names(self, missing, missing_count, residual):
        """A stored count larger than the set leaves exports no name lists: one count gap for the rest. A set
        larger than the stored count lists more names than the count: no residual."""
        cov = self.SCALAR_OVER_SET | {"missing": missing, "missingCount": missing_count, "stale": [],
                                      "surfaceSetSize": 3}
        records = mod.from_coverage(cov, metadata="pkg/metadata.json")
        assert [r["title"] for r in records] == [f"Missing export: {n}" for n in missing] + residual
        if residual:
            [gap] = records[len(missing):]
            assert (gap["severity"], gap["category"], gap["source"]) == ("Medium", "missing-export",
                                                                         "pkg/metadata.json")
            assert "beyond the 3 names of the `tier_a_include` set" in gap["remediation"]
            assert "the other 2 are exports the count holds beyond the set's names" in gap["issue"]

    @pytest.mark.parametrize("clause, summarized", [("stratified-scope", True), ("multi-entry", True),
                                                    ("specific-modules", False)])
    def test_a_counted_set_over_an_inflated_union_takes_the_barrel_branchs_summary(self, clause, summarized):
        """#795's gate is the surface's, whichever branch counts the set: a counted `scope.include` set the
        inflation guard measured, on a clause a tier A list corrects, is one summary gap at the brief in place of
        a gap per name, and the residual count gap still covers the names the set does not list."""
        surface = self.INFLATED_SURFACE | {"denominator": {"clause": clause, "branch": "scalar",
                                                           "surfaceSet": "scope.include", "setCounted": True}}
        cov = self.SCALAR_OVER_SET | {"missing": ["fetchData", "Options"], "missingCount": 3, "stale": [],
                                      "surfaceSet": "scope.include", "surfaceSetSize": 4}
        records = mod.from_coverage(cov, surface=surface, signatures={"missingTypes": ["Options"]},
                                    metadata="pkg/metadata.json")
        if summarized:
            assert [(r["category"], r["title"], r["source"]) for r in records] == [
                ("denominator-inflation", "undocumented names in the inflated scope.include union",
                 "data/skill-brief.yaml"),
                ("missing-export", "1 of 5 exports not documented beyond the scope.include set", "pkg/metadata.json")]
        else:
            assert [r["title"] for r in records] == ["Missing export: fetchData", "Missing type: Options",
                                                     "1 of 5 exports not documented beyond the scope.include set"]

    def test_a_scalar_stale_name_the_brief_scopes_out_points_at_the_brief(self):
        """#796's wording holds on the scalar branch too."""
        surface = self.BRIEFED_SURFACE | {"excluded": {"outsideScope": [
            {"name": "Rescoped", "file": "pkg/old/r.py", "line": 2, "entry": "pkg/__init__.py",
             "excludeGlob": "pkg/old/**", "outsideInclude": False}], "nestedEntries": []}}
        [record] = mod.from_coverage(self.SCALAR_OVER_SET | {"stale": ["Rescoped"]}, surface=surface,
                                     stale=self.RESCOPED)
        assert brief([record]) == [("Medium", "stale-documentation", "Stale documentation: Rescoped", "SKILL.md",
                                    "Rescoped")]
        assert record["remediation"].startswith(
            "Decide whether `Rescoped` belongs on the surface: `data/skill-brief.yaml` scopes out `pkg/old/r.py:2`")

    def test_a_counted_set_records_through_the_coverage_call(self, ledger: Path, tmp_path: Path):
        """§5b's coverage call on a scalar run: --surface gives each missing name its file, --signatures turns a
        missing type into `missing-type`, and a classify-stale item the source still declares is a documented
        extra."""
        cov = self.SCALAR_OVER_SET | {"missing": ["delta", "Options"], "missingCount": 2,
                                      "stale": ["phantomOne", "Task"], "staleCount": 2}
        surface = {"exports": [{"name": "delta", "kind": "function", "file": "src/index.ts", "line": 4},
                               {"name": "Options", "kind": "interface", "file": "src/types.ts", "line": 2}],
                   "extraction": {"status": "ok"}, "excluded": {"outsideScope": [], "nestedEntries": []}}
        stale = [{"name": "phantomOne", "fabricated": True, "source": "src/phantom.ts:3", "reason": "not-defined"},
                 {"name": "Task", "fabricated": False, "source": None, "defined_at": "src/tasks/task.ts:12",
                  "reason": "no-entry"}]
        proc = from_file(ledger, "coverage-check", "coverage", write_json(tmp_path / "coverage.json", cov),
                         surface=write_json(tmp_path / "surface.json", surface),
                         signatures=write_json(tmp_path / "signatures.json",
                                               {"missingTypes": ["Options"], "comparedNames": []}),
                         stale=write_json(tmp_path / "stale.json", stale), metadata="pkg/metadata.json")
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert brief(ledger_records(ledger)) == [
            ("Medium", "missing-export", "Missing export: delta", "src/index.ts:4", "delta"),
            ("Medium", "missing-type", "Missing type: Options", "src/types.ts:2", "Options"),
            ("Critical", "fabricated-signature", "Fabricated signature: phantomOne", "src/phantom.ts:3", "phantomOne"),
            ("Info", "observation", "Documented extra: Task", "src/tasks/task.ts:12", "Task"),
        ]

    def test_nothing_to_record(self):
        assert mod.from_coverage({"branch": "docsOnly", "missing": [], "stale": [], "incomplete": []}) == []
        assert mod.from_coverage({"branch": "docsOnly", "missing": [], "stale": []}) == []
        assert mod.from_coverage({"branch": "scalar", "missingCount": 0, "denominator": 3}) == []

    def test_each_incomplete_docs_only_item_is_a_medium_gap(self, tmp_path):
        """docs-only-incomplete-items (13.0.0 dogfood): the docsOnly branch scores documentation completeness as
        Export Coverage, but the coverage adapter recorded nothing for it, so tessl-cli's 50 incomplete items lowered
        its score to 13.79% with no gap in the ledger for the hard gate, the report or Update Skill to act on. Each
        incomplete item is now one Medium `missing-export` gap naming the item, its kind and the fields it lacks, at
        the first inventory place of its name (SKILL.md's first), else SKILL.md."""
        cov = {"branch": "docsOnly", "denominator": 3, "documented": 1, "incomplete": [
            {"name": "tessl review run", "kind": "command", "missing": ["params"]},
            {"name": "fetch", "kind": "function", "missing": ["description", "params", "return_type"]},
        ]}
        inventory = {"exports": [
            {"name": "tessl review run", "kind": "command", "description": "Runs a review.",
             "at": "references/review.md:12"},
            {"name": "tessl review run", "kind": "command", "description": "Runs a review.", "at": "SKILL.md:40"},
            {"name": "fetch", "kind": "function", "description": ""}]}
        ledger = tmp_path / "ledger.json"
        proc = from_file(ledger, "coverage-check", "coverage", write_json(tmp_path / "coverage.json", cov),
                         inventory=write_json(tmp_path / "inventory.json", inventory))
        assert proc.returncode == 0, proc.stdout + proc.stderr
        records = ledger_records(ledger)
        assert brief(records) == [
            ("Medium", "missing-export", "Incomplete documentation: tessl review run (command)", "SKILL.md:40",
             "tessl review run"),
            ("Medium", "missing-export", "Incomplete documentation: fetch (function)", "SKILL.md", "fetch"),
        ]
        assert records[0]["issue"] == ("the command `tessl review run` is documented without its parameters or a "
                                       "usage synopsis, so docs-only Export Coverage counts it incomplete")
        assert records[1]["remediation"] == ("Add a description, its parameters or a usage synopsis and its return "
                                             "type to the documentation of `fetch` in SKILL.md, from the "
                                             "documentation its citations name.")
        row = next(line for line in COVERAGE_ROWS() if "`missing-export`" in line)
        assert "for a docs-only skill, a documented item that lacks a field its completeness counts" in row

    @pytest.mark.parametrize("incomplete", ["x", [{}], [{"name": "x"}], [{"name": "", "missing": []}]],
                             ids=["no-list", "an-empty-item", "no-missing-list", "a-blank-name"])
    def test_a_malformed_incomplete_list_is_refused(self, incomplete):
        with pytest.raises(mod.AdapterError, match="incomplete"):
            mod.from_coverage({"branch": "docsOnly", "incomplete": incomplete})

    @pytest.mark.parametrize("cov, options, message", [
        ({"missing": []}, {}, "reconcile-coverage.py"),
        ({"branch": "sideways"}, {}, "unknown branch"),
        ({"branch": "enumerated", "missing": "x"}, {}, "'missing' must be a list"),
        ({"branch": "enumerated", "missing": []}, {"stale": {"name": "x"}}, "classify-stale"),
        ({"branch": "enumerated", "missing": []}, {"surface": {"sets": {}}}, "--surface"),
        # a Critical gap is never downgraded for want of its citation
        ({"branch": "enumerated", "missing": [], "stale": ["ghost"]},
         {"stale": [{"name": "ghost", "fabricated": True, "source": None}]}, "'ghost' is fabricated with no source"),
    ], ids=["no-branch", "unknown-branch", "missing-not-a-list", "stale-not-a-list", "surface-shape",
            "fabricated-without-source"])
    def test_a_wrong_shape_is_refused(self, cov, options, message):
        with pytest.raises(mod.AdapterError, match=message):
            mod.from_coverage(cov, **options)

    def test_each_missing_command_is_a_medium_gap_at_its_declaration(self):
        """N07: a run the command surface decides records each command the source declares that no documented
        command names, at the line that declares it, and never a stale name."""
        records = mod.from_coverage({"branch": "command", "missing": ["skill help", "watch"], "stale": [],
                                     "missingCommands": [
                                         {"name": "skill help", "file": "src/cli/qmd.ts", "line": 5440},
                                         {"name": "watch", "file": "src/cli/main.ts", "line": None}]})
        assert brief(records) == [
            ("Medium", "missing-command", "Missing command: skill help", "src/cli/qmd.ts:5440", "skill help"),
            ("Medium", "missing-command", "Missing command: watch", "src/cli/main.ts", "watch"),
        ]
        assert "read its declaration at `src/cli/qmd.ts:5440`" in records[0]["remediation"]
        assert mod.from_coverage({"branch": "command", "missingCommands": []}) == []

    def test_a_missing_command_keeps_its_own_category_through_the_cli(self, ledger: Path, tmp_path: Path):
        """A command is no export: its gap is a Coverage `missing-command` gap, not `missing-export`, so Update
        Skill lists it instead of routing it as a new export (gap-driven.md's Not routed list), while it stays a
        Medium gap that blocks nothing."""
        assert mod.CATEGORIES["missing-command"][0] == "Coverage"
        coverage = write_json(tmp_path / "coverage.json", {
            "branch": "command", "missing": ["collection add"], "stale": [],
            "missingCommands": [{"name": "collection add", "file": "src/cli/qmd.ts", "line": 812}]})
        proc = from_file(ledger, "coverage-check", "coverage", coverage)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        [record] = ledger_records(ledger)
        assert brief([record]) == [("Medium", "missing-command", "Missing command: collection add",
                                    "src/cli/qmd.ts:812", "collection add")]
        assert record["group"] == "Coverage"
        text = run("render", "--ledger", str(ledger)).stdout
        assert "**Category:** Coverage (missing-command)" in text
        assert f"| Medium | 1 | missing-command (1): {mod.ACTIONS['missing-command']} |" in text
        assert "missing-export" not in text

    @pytest.mark.parametrize("cov", [
        {"branch": "command"},
        {"branch": "command", "missingCommands": [{"name": "x"}]},
        {"branch": "command", "missingCommands": ["x"]},
    ], ids=["no-list", "no-file", "a-bare-name"])
    def test_a_malformed_missing_command_list_is_refused(self, cov):
        with pytest.raises(mod.AdapterError, match="missingCommands"):
            mod.from_coverage(cov)


class TestCountAdapters:
    def test_guards(self):
        surface = {"inputs": {"metadata": "pkg/metadata.json", "brief": "data/skill-brief.yaml"}, "guards": {
            "deflation": {"fires": True, "rederived": 40, "pct": 60.0, "effectiveDenominator": 25},
            "inflation": {"fires": True, "scopeIncludeUnion": 50, "pct": 100.0, "provenanceEntries": 25},
            "umbrella": {"umbrella": False}}}
        records = mod.from_guards(surface)
        assert brief(records) == [
            ("Medium", "metadata-drift",
             "denominator deflation: effective_denominator below source public surface without tier_a_include",
             "pkg/metadata.json", None),
            ("Medium", "denominator-inflation",
             "denominator inflation: coarse scope.include union exceeds authored surface",
             "data/skill-brief.yaml", None),
        ]
        assert "40 exports, 60.0% above `stats.effective_denominator` (25)" in records[0]["issue"]
        assert "`scope.tier_a_include`" in records[1]["remediation"]
        # #788: on an umbrella barrel both gaps still name the brief's tier A list, never a stored count set by hand
        surface["guards"]["umbrella"]["umbrella"] = True
        deflation, inflation = (r["remediation"] for r in mod.from_guards(surface, "other/metadata.json"))
        assert deflation == inflation == (
            "Add `scope.tier_a_include` to `data/skill-brief.yaml`, listing the files that define the authored names "
            "rather than the root barrel, an umbrella of re-exports: the `scope.include` union is itself inflated, "
            "so neither it nor the smaller stored count measures the authored surface. Then re-run Create Skill to "
            "recount `stats.effective_denominator` in `other/metadata.json` from the tier A set: it stores that "
            "count when `effective_denominator_decision.store` holds and the brief's `scope.notes` documents the "
            "stratification, and otherwise drops the stored count.")
        assert mod.from_guards({"inputs": {}, "guards": None}) == []
        assert mod.from_guards({"inputs": {}, "guards": {"deflation": {"fires": False}}}) == []

    def test_the_guards_say_when_no_tier_a_glob_matches_a_file(self):
        """#695: the guards fire on a brief whose tier A globs all match no file. The titles (the dedupe
        key) stay; the issue says no glob matches instead of the brief having none, and the fix edits the
        globs instead of adding them."""
        surface = {"inputs": {"metadata": "pkg/metadata.json", "brief": "data/skill-brief.yaml"}, "guards": {
            "deflation": {"fires": True, "rederived": 40, "pct": 60.0, "effectiveDenominator": 25},
            "inflation": {"fires": True, "scopeIncludeUnion": 50, "pct": 100.0, "provenanceEntries": 25},
            "staleScope": {"fires": False, "unmatchedTierAInclude": ["src/old/**"]},
            "umbrella": {"umbrella": False}}}
        deflation, inflation = mod.from_guards(surface)
        assert [deflation["title"], inflation["title"]] == [
            "denominator deflation: effective_denominator below source public surface without tier_a_include",
            "denominator inflation: coarse scope.include union exceeds authored surface"]
        assert deflation["issue"] == (
            "the re-derived surface counts 40 exports, 60.0% above `stats.effective_denominator` (25), and no "
            "`scope.tier_a_include` glob in the brief matches a file")
        assert inflation["issue"] == (
            "the `scope.include` union counts 50 exports, 100.0% above the 25 provenance entries, and no "
            "`scope.tier_a_include` glob in the brief matches a file")
        # #788: both guards fire, so both name the one fix, the brief's tier A list
        assert deflation["remediation"] == inflation["remediation"]
        assert inflation["remediation"].startswith(
            "Edit `scope.tier_a_include` in `data/skill-brief.yaml` so its globs list the files that define the "
            "authored names: the `scope.include` union is itself inflated")
        # Without the key (a surface from before #695) the text is the one a brief with no tier A glob gets.
        del surface["guards"]["staleScope"]["unmatchedTierAInclude"]
        assert [r["issue"].endswith("and the brief has no `scope.tier_a_include`")
                for r in mod.from_guards(surface)] == [True, True]

    @pytest.mark.parametrize("tier_a, unmatched, clause, verb", [
        ([], [], "the brief has no `scope.tier_a_include`", "Add"),
        (["src/old/**"], ["src/old/**"], "no `scope.tier_a_include` glob in the brief matches a file", "Edit"),
        (["src/old/**", "src/util/index.ts"], ["src/old/**"],
         "no `scope.tier_a_include` glob in the brief counts a public name", "Edit"),
        (["src/vendor/**"], [], "no `scope.tier_a_include` glob in the brief counts a public name", "Edit"),
    ], ids=["no-glob", "every-glob-stale", "stale-and-nameless", "excluded-only"])
    def test_the_guards_say_which_tier_a_globs_count_no_name(self, tier_a, unmatched, clause, verb):
        """#712: `guards.tierAInclude` (the brief's tier A globs) tells a brief with none from one whose globs
        all match no file and from one whose globs match files that define no public name. Titles stay."""
        surface = {"inputs": {"metadata": "pkg/metadata.json", "brief": "data/skill-brief.yaml"}, "guards": {
            "deflation": {"fires": True, "rederived": 40, "pct": 60.0, "effectiveDenominator": 25},
            "inflation": {"fires": True, "scopeIncludeUnion": 50, "pct": 100.0, "provenanceEntries": 25},
            "staleScope": {"fires": bool(unmatched), "unmatchedInclude": [], "unmatchedTierAInclude": unmatched,
                           "restored": []},
            "tierAInclude": tier_a, "umbrella": {"umbrella": False}}}
        deflation, inflation, *stale = mod.from_guards(surface)
        assert [deflation["title"], inflation["title"]] == [
            "denominator deflation: effective_denominator below source public surface without tier_a_include",
            "denominator inflation: coarse scope.include union exceeds authored surface"]
        assert deflation["issue"] == (
            f"the re-derived surface counts 40 exports, 60.0% above `stats.effective_denominator` (25), and {clause}")
        assert inflation["issue"].endswith(f", and {clause}")
        assert inflation["remediation"].startswith(f"{verb} `scope.tier_a_include`")
        assert deflation["remediation"] == inflation["remediation"], "#788: both guards name one fix"
        assert len(stale) == (1 if unmatched else 0)

    def test_a_stored_zero_reads_as_a_count_against_zero(self):
        """#712: the deflation guard fires on a stored `stats.effective_denominator` of 0 with no percentage
        (`pct` null), so the issue gives the count against 0, never `None%`."""
        surface = {"inputs": {"metadata": "pkg/metadata.json"}, "guards": {
            "deflation": {"applicable": True, "fires": True, "rederived": 62, "pct": None, "effectiveDenominator": 0},
            "staleScope": {"fires": False, "unmatchedTierAInclude": ["cognee/modules/observability/trace_context/**"]},
            "tierAInclude": ["cognee/modules/observability/trace_context/**"]}}
        [record] = mod.from_guards(surface)
        assert (record["severity"], record["category"]) == ("Medium", "metadata-drift")
        assert record["issue"] == (
            "the re-derived surface counts 62 exports against a `stats.effective_denominator` of 0, and no "
            "`scope.tier_a_include` glob in the brief matches a file")
        assert "None" not in record["issue"]
        # a 0 measures no tier, so the fix counts it again instead of setting it to the re-derived surface
        assert record["remediation"] == (
            "Edit `scope.tier_a_include` in the brief so its globs match the files that define the authored tier, "
            "then re-run Create Skill so `stats.effective_denominator` in `pkg/metadata.json` is counted again.")
        del surface["guards"]["staleScope"], surface["guards"]["tierAInclude"]
        [record] = mod.from_guards(surface)
        assert record["remediation"] == (
            "Check `scope.include` in the brief, then re-run Create Skill so `stats.effective_denominator` in "
            "`pkg/metadata.json` is counted again.")

    @pytest.mark.parametrize("umbrella", [True, False], ids=["umbrella", "no-umbrella"])
    @pytest.mark.parametrize("tier_a, verb", [([], "Add"), (["src/old/**"], "Edit")], ids=["no-tier-a", "stale-tier-a"])
    def test_both_guards_name_the_brief_tier_a_list(self, umbrella, tier_a, verb):
        """#788: deflation and inflation fire on the same `scope.include` union, and their fixes disagreed: raise
        the stored count to the union the other calls coarse, or, on an umbrella barrel, set it by hand, which
        Update Skill's recount drops. Both now name one fix, the brief's tier A list, and say the union is itself
        inflated; on an umbrella barrel the list names the defining files, not the barrel."""
        surface = {"inputs": {"metadata": "pkg/metadata.json", "brief": "data/skill-brief.yaml"}, "guards": {
            "deflation": {"applicable": True, "basis": "scope.include", "fires": True, "rederived": 40, "pct": 60.0,
                          "effectiveDenominator": 25},
            "inflation": {"fires": True, "scopeIncludeUnion": 50, "pct": 100.0, "provenanceEntries": 25},
            "staleScope": {"fires": False, "unmatchedTierAInclude": tier_a},
            "tierAInclude": tier_a, "umbrella": {"umbrella": umbrella}}}
        deflation, inflation = mod.from_guards(surface)
        assert [deflation["category"], inflation["category"]] == ["metadata-drift", "denominator-inflation"]
        for record in (deflation, inflation):
            assert "Set `stats.effective_denominator`" not in record["remediation"]
            assert record["remediation"].startswith(f"{verb} `scope.tier_a_include`")
            assert "the files that define the authored names" in record["remediation"]
            assert "the `scope.include` union is itself inflated" in record["remediation"]
            assert ("rather than the root barrel, an umbrella of re-exports" in record["remediation"]) is umbrella
        assert deflation["remediation"] == inflation["remediation"]

    @pytest.mark.parametrize("guards", [
        {"deflation": {"fires": True, "pct": 60.0, "rederived": 40, "effectiveDenominator": 25}},
        {"deflation": {"fires": True, "pct": None, "rederived": 40, "effectiveDenominator": 0}},
        {"inflation": {"fires": True, "scopeIncludeUnion": 50, "pct": 100.0, "provenanceEntries": 25}},
        {"deflation": {"fires": True, "basis": "tier_a_include", "pct": 50.0, "rederived": 3,
                       "effectiveDenominator": 2}},
        {"deflation": {"fires": True, "pct": 60.0, "rederived": 40, "effectiveDenominator": 25},
         "inflation": {"fires": True, "scopeIncludeUnion": 50, "pct": 100.0, "provenanceEntries": 25}},
    ], ids=["deflation", "stored-zero", "inflation", "tier-a-drift", "both"])
    @pytest.mark.parametrize("umbrella", [True, False], ids=["umbrella", "no-umbrella"])
    @pytest.mark.parametrize("tier_a", [[], ["src/old/**"]], ids=["no-tier-a", "tier-a"])
    def test_no_remediation_sets_the_stored_count_by_hand(self, guards, umbrella, tier_a):
        """#788, #803: Update Skill's recount drops a `stats.effective_denominator` set by hand, so no guard's fix,
        in any branch, asks a person to set it."""
        surface = {"inputs": {"metadata": "pkg/metadata.json"},
                   "guards": {**guards, "tierAInclude": tier_a, "umbrella": {"umbrella": umbrella}}}
        records = mod.from_guards(surface)
        assert records
        for record in records:
            assert not re.search(r"\b[Ss]et `stats\.effective_denominator`", record["remediation"]), record

    STORES = ("when `effective_denominator_decision.store` holds and the brief's `scope.notes` documents the "
              "stratification, and otherwise drops the stored count")

    @pytest.mark.parametrize("denominator, extraction, until", [
        ({"branch": "barrel", "surfaceSet": "tier_a_include"}, None,
         " Until then Test Skill counts the `tier_a_include` set as the denominator."),
        ({"branch": "barrel", "surfaceSet": "scope.include"}, None,
         " Until then Test Skill counts the `scope.include` set as the denominator."),
        ({"branch": "scalar", "surfaceSet": "tier_a_include"}, {"status": "incomplete"},
         " Until then the stored count stays the denominator: the extraction is incomplete, so the tier A set can "
         "miss names."),
        (None, None, ""),
    ], ids=["tier-a-rung", "specific-modules", "incomplete-below", "no-denominator"])
    @pytest.mark.parametrize("pct, stored, words", [(50.0, 2, "50.0% above"), (-57.14, 7, "57.14% below")],
                             ids=["above", "below"])
    def test_a_tier_a_basis_fire_is_denominator_drift_to_recount(self, pct, stored, words, denominator, extraction,
                                                                 until):
        """#813: a stored count the brief's tier A set disagrees with beyond the threshold, either way, is stale:
        a Medium `metadata-drift` gap with its own title, giving the tier A count, the pct and the stored count,
        that asks Create Skill to recount (Update Skill may write no metadata.json) under the rule it stores the
        count by, and names what `denominator` counts until then."""
        surface = {"inputs": {"metadata": "pkg/metadata.json", "brief": "data/skill-brief.yaml"}, "guards": {
            "deflation": {"applicable": True, "basis": "tier_a_include", "effectiveDenominator": stored,
                          "rederived": 3, "pct": pct, "fires": True},
            "inflation": {"applicable": False, "fires": False}, "tierAInclude": ["src/index.ts"],
            "umbrella": {"umbrella": False}}, "denominator": denominator, "extraction": extraction}
        [record] = mod.from_guards(surface)
        assert brief([record]) == [
            ("Medium", "metadata-drift",
             "denominator drift: effective_denominator disagrees with the brief's tier_a_include set",
             "pkg/metadata.json", None)]
        assert record["issue"] == (
            f"the brief's `scope.tier_a_include` set counts 3 exports, {words} `stats.effective_denominator` "
            f"({stored})")
        assert record["remediation"] == (
            "Re-run Create Skill to recount `stats.effective_denominator` in `pkg/metadata.json`: it stores the "
            f"runner's count of the brief's `scope.tier_a_include` set {self.STORES}.{until}")
        assert "Update Skill" not in record["remediation"]

    @pytest.mark.parametrize("tier_a, fix", [
        ([], "or add `scope.tier_a_include` to the brief to name the authored tier the smaller count measures."),
        (["src/old/**"], "or edit `scope.tier_a_include` in the brief so its globs match the files of the authored "
                         "tier the smaller count measures."),
    ], ids=["no-tier-a-list", "tier-a-list"])
    def test_a_deflation_alone_asks_create_skill_to_recount_or_the_brief_to_name_its_tier(self, tier_a, fix):
        """#788: deflation on the `scope.include` basis with inflation off: recount through Create Skill, or name
        the authored tier in the brief, never a stored count set by hand."""
        surface = {"inputs": {"metadata": "pkg/metadata.json", "brief": "data/skill-brief.yaml"}, "guards": {
            "deflation": {"applicable": True, "basis": "scope.include", "fires": True, "rederived": 40, "pct": 60.0,
                          "effectiveDenominator": 25},
            "inflation": {"applicable": True, "fires": False}, "tierAInclude": tier_a,
            "umbrella": {"umbrella": True}}}
        [record] = mod.from_guards(surface)
        assert record["title"] == (
            "denominator deflation: effective_denominator below source public surface without tier_a_include")
        assert record["remediation"] == (
            "Re-run Create Skill to recount `stats.effective_denominator` in `pkg/metadata.json` from the public "
            f"surface the source re-derives (it stores that count {self.STORES}), {fix}")

    @pytest.mark.parametrize("umbrella", [True, False], ids=["umbrella", "no-umbrella"])
    @pytest.mark.parametrize("tier_a, fix", [
        ([], "Add `scope.tier_a_include` to `data/skill-brief.yaml`, listing the files of the authored "
             "surface{umbrella}, so the denominator counts it instead of the coarse `scope.include` union."),
        (["src/old/**"], "Edit `scope.tier_a_include` in `data/skill-brief.yaml` so its globs match the files of "
                         "the authored surface{umbrella}: the denominator then counts it instead of the coarse "
                         "`scope.include` union."),
    ], ids=["no-tier-a-list", "tier-a-list"])
    def test_an_inflation_alone_names_the_umbrella_only_on_an_umbrella_barrel(self, tier_a, fix, umbrella):
        """#788: inflation with deflation off names the files of the authored surface, rather than the root
        barrel exactly when that barrel is an umbrella of re-exports."""
        surface = {"inputs": {"metadata": "pkg/metadata.json", "brief": "data/skill-brief.yaml"}, "guards": {
            "deflation": {"applicable": True, "basis": "scope.include", "fires": False},
            "inflation": {"fires": True, "scopeIncludeUnion": 50, "pct": 100.0, "provenanceEntries": 25},
            "tierAInclude": tier_a, "umbrella": {"umbrella": umbrella}}}
        [record] = mod.from_guards(surface)
        assert record["category"] == "denominator-inflation"
        assert record["remediation"] == fix.format(
            umbrella=" rather than the root barrel, an umbrella of re-exports" if umbrella else "")

    def test_a_stale_brief_scope_is_one_gap_at_the_brief(self):
        """#677: a scope.include glob that matches no file, and the root exports the surface restored."""
        stale = {"applicable": True, "fires": True, "unmatchedInclude": ["cognee/pipelines.py"],
                 "restored": [{"name": "Task", "file": "cognee/pipelines/task.py", "line": 2},
                              {"name": "run_pipeline", "file": "cognee/pipelines/run.py", "line": 4}]}
        surface = {"inputs": {"brief": "data/cognee/skill-brief.yaml"}, "guards": {"staleScope": stale}}
        records = mod.from_guards(surface)
        assert brief(records) == [("Medium", "brief-scope-stale",
                                   "stale brief scope: scope.include globs match no source file",
                                   "data/cognee/skill-brief.yaml", None)]
        # Each restored export comes with its file, the one the remediation asks an include or exclude glob for.
        assert records[0]["issue"] == (
            "the `scope.include` glob `cognee/pipelines.py` matches no file in the source tested; the `all` set "
            "restores 2 root exports, defined in files no include glob covers: `Task` in "
            "`cognee/pipelines/task.py`, `run_pipeline` in `cognee/pipelines/run.py`")
        # update-skill never rewrites an include glob: the fix is a hand edit of the brief. A restored name stays
        # only while an include glob is stale, so fixing the glob alone would drop it from the surface (#1009).
        restored = (" A restored export stays on the surface only while an include glob matches no file, so for "
                    "each file that defines one ({files}) add a `scope.include` glob that covers it when the skill "
                    "documents its exports, or a `scope.exclude` glob when the skill leaves them out.")
        fix = ("Edit `scope.include` in `data/cognee/skill-brief.yaml` by hand so each glob matches the files it "
               "meant in this version of the source (update-skill does not rewrite an include glob).")
        assert records[0]["remediation"] == fix + restored.format(
            files="`cognee/pipelines/run.py`, `cognee/pipelines/task.py`")
        # Two restored names in one file: the file is listed once, as an include glob covers it once.
        stale["restored"].append({"name": "TaskConfig", "file": "cognee/pipelines/task.py", "line": 9})
        assert mod.from_guards(surface)[0]["remediation"] == fix + restored.format(
            files="`cognee/pipelines/run.py`, `cognee/pipelines/task.py`")
        # One restored export and two globs: each count takes its own grammatical number.
        stale.update(unmatchedInclude=["cognee/pipelines.py", "docs/**"], restored=stale["restored"][:1])
        assert mod.from_guards(surface)[0]["issue"] == (
            "the `scope.include` globs `cognee/pipelines.py`, `docs/**` match no file in the source tested; the "
            "`all` set restores 1 root export, defined in a file no include glob covers: `Task` in "
            "`cognee/pipelines/task.py`")
        assert mod.from_guards(surface)[0]["remediation"] == fix + restored.format(files="`cognee/pipelines/task.py`")
        # Without --brief the surface records no brief path: the gap cites the bare file name.
        stale["restored"] = []
        record = mod.from_guards({"inputs": {}, "guards": {"staleScope": stale}})[0]
        assert record["source"] == "skill-brief.yaml" and record["issue"].endswith("; no root export was restored")
        # With nothing restored there is no file to keep or leave out: the fix is the glob edit alone.
        assert record["remediation"] == fix.replace("data/cognee/skill-brief.yaml", "skill-brief.yaml")
        stale["fires"] = False
        assert mod.from_guards(surface) == []
        stale.update(fires=True, unmatchedInclude="cognee/pipelines.py")
        with pytest.raises(mod.AdapterError, match="'unmatchedInclude' must be a list"):
            mod.from_guards(surface)

    def test_a_stale_tier_a_glob_is_named_in_the_same_gap(self):
        """#695: a scope.tier_a_include glob that matches no file, alone or beside a stale include glob,
        is one Medium brief-scope-stale gap at the brief."""
        stale = {"applicable": True, "fires": True, "unmatchedInclude": [],
                 "unmatchedTierAInclude": ["cognee/modules/observability/trace_context/**"], "restored": []}
        surface = {"inputs": {"brief": "data/cognee/skill-brief.yaml"}, "guards": {"staleScope": stale}}
        records = mod.from_guards(surface)
        assert brief(records) == [("Medium", "brief-scope-stale",
                                   "stale brief scope: scope.tier_a_include globs match no source file",
                                   "data/cognee/skill-brief.yaml", None)]
        assert records[0]["issue"] == (
            "the `scope.tier_a_include` glob `cognee/modules/observability/trace_context/**` matches no file in "
            "the source tested, so it counts no name")
        assert records[0]["remediation"] == (
            "Edit `scope.tier_a_include` in `data/cognee/skill-brief.yaml` by hand so each glob matches the files "
            "it meant in this version of the source (update-skill does not rewrite a tier A glob).")
        # Two tier A globs take the plural.
        stale["unmatchedTierAInclude"].append("cognee/old/**")
        assert mod.from_guards(surface)[0]["issue"] == (
            "the `scope.tier_a_include` globs `cognee/modules/observability/trace_context/**`, `cognee/old/**` "
            "match no file in the source tested, so they count no name")
        # Beside a stale include glob: one gap, the include clauses first, as the runner's warnings are.
        stale.update(unmatchedInclude=["cognee/pipelines.py"], unmatchedTierAInclude=["cognee/old/**"],
                     restored=[{"name": "Task", "file": "cognee/pipelines/task.py", "line": 2}])
        records = mod.from_guards(surface)
        assert brief(records) == [(
            "Medium", "brief-scope-stale",
            "stale brief scope: scope.include and scope.tier_a_include globs match no source file",
            "data/cognee/skill-brief.yaml", None)]
        assert records[0]["issue"] == (
            "the `scope.include` glob `cognee/pipelines.py` matches no file in the source tested; the `all` set "
            "restores 1 root export, defined in a file no include glob covers: `Task` in "
            "`cognee/pipelines/task.py`; the `scope.tier_a_include` glob `cognee/old/**` matches no file in the "
            "source tested, so it counts no name")
        assert records[0]["remediation"] == (
            "Edit `scope.include` and `scope.tier_a_include` in `data/cognee/skill-brief.yaml` by hand so each "
            "glob matches the files it meant in this version of the source (update-skill does not rewrite an "
            "include or tier A glob). A restored export stays on the surface only while an include glob matches no "
            "file, so for each file that defines one (`cognee/pipelines/task.py`) add a `scope.include` glob that "
            "covers it when the skill documents its exports, or a `scope.exclude` glob when the skill leaves them "
            "out.")
        # An empty tier A list leaves the include-only gap as #677 wrote it.
        stale["unmatchedTierAInclude"] = []
        assert mod.from_guards(surface)[0]["title"] == "stale brief scope: scope.include globs match no source file"
        stale["unmatchedTierAInclude"] = "cognee/old/**"
        with pytest.raises(mod.AdapterError, match="'unmatchedTierAInclude' must be a list"):
            mod.from_guards(surface)

    def test_a_rerun_records_the_stale_scope_gap_once(self, tmp_path):
        surface = tmp_path / "surface.json"
        surface.write_text(json.dumps({"inputs": {"brief": "skill-brief.yaml"}, "guards": {"staleScope": {
            "fires": True, "unmatchedInclude": ["a.py"], "restored": [{"name": "x", "file": "a/x.py"}]}}}))
        ledger = tmp_path / "test-findings-r.json"
        first = run("append", "--ledger", str(ledger), "--stage", "coverage-check", "--from", "guards",
                    "--input", str(surface))
        second = run("append", "--ledger", str(ledger), "--stage", "coverage-check", "--from", "guards",
                     "--input", str(surface))
        assert json.loads(first.stdout)["appended"] == ["GAP-001"]
        assert json.loads(second.stdout)["duplicates"] == ["GAP-001"]

    def test_numerator(self):
        records = mod.from_numerator({"inflated": True, "declared": 10, "verified": 7,
                                      "absent": ["a", "b", "c"]}, "pkg/metadata.json")
        assert brief(records) == [
            ("High", "numerator-inflation",
             "numerator inflation: 3 of 10 declared exports absent from SKILL.md/references",
             "pkg/metadata.json", None)]
        assert records[0]["issue"].endswith("`a`, `b`, `c`")
        # #734: either arm of the signature may have fired, so the gap names both and sets no count by hand
        assert records[0]["issue"].startswith("a declared count (`stats.exports_documented`, or the provenance "
                                              "map's distinct entry names) equals `stats.effective_denominator`")
        assert records[0]["remediation"] == ("Document the absent exports in SKILL.md or references/: the skill "
                                             "documents 7 of its 10 declared exports.")
        assert mod.from_numerator({"inflated": False, "skipped": True}) == []
        with pytest.raises(mod.AdapterError):
            mod.from_numerator({"declared": 3})

    def test_metadata_coherence(self):
        records = mod.from_metadata_coherence({"findings": [
            {"severity": "Medium", "title": "metadata drift \u2014 barrel export counts diverge", "detail": "12 vs 9"},
            {"severity": "Medium", "title": "metadata drift \u2014 documented-surface export counts diverge",
             "detail": "stats.exports_documented=40, provenance named-exports=30"},
            {"severity": "Info", "title": "multi-denominator reporting: barrel vs documented surface",
             "detail": "barrel=9, documented=30"},
        ]}, "pkg/metadata.json")
        assert [(r["severity"], r["category"], r["source"], r["issue"]) for r in records] == [
            ("Medium", "metadata-drift", "pkg/metadata.json", "12 vs 9"),
            ("Medium", "metadata-drift", "pkg/metadata.json",
             "stats.exports_documented=40, provenance named-exports=30"),
            ("Info", "multi-denominator", "pkg/metadata.json", "barrel=9, documented=30")]
        # #803: update-skill routes no metadata-drift gap (it recounts these counts each time it writes the skill),
        # so the barrel fix names the workflow that rebuilds exports[] from the source
        barrel, documented = records[0]["remediation"], records[1]["remediation"]
        assert barrel.startswith("Re-run Create Skill, which rebuilds `exports[]` and `stats.exports_public_api` in "
                                 "`pkg/metadata.json` from the source.")
        assert "Update Skill does not repair this drift" in barrel and "adding or dropping only the names" in barrel
        # a documented-surface divergence is the `Type::method` entries the named count leaves out: a re-run of
        # Create Skill would reproduce it, so its fix says when no count is wrong
        assert documented.startswith("No count in `pkg/metadata.json` needs a fix when `stats.exports_documented` "
                                     "and the `confidence_distribution` sum agree")
        assert "`Type::method` entries" in documented and "Re-run Create Skill" not in documented
        for text in (barrel, documented):
            assert "applies it" not in text and "metadata update" not in text
        assert mod.from_metadata_coherence({"skipped": True, "findings": []}) == []
        with pytest.raises(mod.AdapterError, match="neither Medium nor Info"):
            mod.from_metadata_coherence({"findings": [{"severity": "High", "title": "x"}]})


class TestProvenanceAndCoherenceAdapters:
    def test_provenance_line(self):
        records = mod.from_provenance_line({"stale": [
            {"export_name": "search", "source_file": "lib/api.py", "source_line": 25,
             "reason": "line-not-definition", "definition_lines": [26, 31]},
            {"export_name": "fetch", "source_file": "lib/api.py", "source_line": 40,
             "reason": "line-not-definition", "definition_lines": []},
            {"export_name": "gone", "source_file": "lib/old.py", "source_line": 3, "reason": "file-missing"},
            {"export_name": "Stories", "source_file": "x.tsx", "source_line": 99, "reason": "line-out-of-bounds"},
            {"export_name": "odd", "source_file": "lib/api.py", "source_line": "L7", "reason": "line-invalid"},
            {"export_name": "flag", "source_file": "lib/api.py", "source_line": True, "reason": "line-invalid"},
            {"export_name": "real", "source_file": "lib/api.py", "source_line": 3.0, "reason": "line-invalid"},
            {"export_name": "skipped", "source_file": "lib/api.py", "source_line": 1, "reason": "no-such-reason"},
        ]})
        assert brief(records) == [
            ("Low", "provenance-line", "Provenance line is not the definition of search", "lib/api.py:25", "search"),
            ("Info", "provenance-unverified", "Provenance line not verified for fetch", "lib/api.py:40", "fetch"),
            # #832: a citation that does not resolve is a gap too, at the file:line the map records
            ("Low", "provenance-line", "Provenance file is missing for gone", "lib/old.py:3", "gone"),
            ("Low", "provenance-line", "Provenance line is out of range for Stories", "x.tsx:99", "Stories"),
            # a line that is not a number gives no line to cite: the Source is the file alone
            ("Info", "provenance-unverified", "Provenance line not verified for odd", "lib/api.py", "odd"),
            ("Info", "provenance-unverified", "Provenance line not verified for flag", "lib/api.py", "flag"),
            ("Info", "provenance-unverified", "Provenance line not verified for real", "lib/api.py", "real"),
        ]
        assert records[0]["remediation"].startswith(
            "Set the provenance `source_line` of `search` in `lib/api.py` to its definition line (26, 31)")
        assert "check by hand" in records[1]["issue"]
        gone, oob, invalid = records[2:5]
        # update-skill cannot point an entry at another file: the fix says so, and pins no definition line
        assert gone["remediation"].startswith("Set the provenance `source_file` and `source_line` of `gone`")
        assert "does not repair this" in gone["remediation"] and "definition line (" not in gone["remediation"]
        # an existing file that cannot be read is `file-missing` too
        assert "has no readable file `lib/old.py`" in gone["issue"]
        assert "applies this when the file defines it on one line" in oob["remediation"]
        assert "definition line (" not in oob["remediation"] and "past its end" in oob["issue"]
        assert "not a line number" in invalid["issue"] and "check by hand" in invalid["issue"]
        for record in records:
            assert record["title"].endswith(record["export"]), record

    # #911: `Entry` is cited at the `API_Entry` declaration a multi-line `export type { ... }` list in
    # `pkg/root.ts` renames to it, which classify-stale marks `aliased`
    ALIAS_VERIFY = {"stale": [
        {"export_name": "Entry", "source_file": "pkg/api.ts", "source_line": 1, "reason": "line-not-definition",
         "definition_lines": []},
        {"export_name": "fetch", "source_file": "lib/api.py", "source_line": 40, "reason": "line-not-definition",
         "definition_lines": []}]}
    ALIASED = {"name": "Entry", "fabricated": False, "source": "pkg/api.ts:1", "defined_at": "pkg/root.ts:2",
               "declared_in": ["pkg/root.ts:2"], "reason": "aliased", "entries": [], "renames": "API_Entry"}

    def test_an_aliased_name_names_its_alias(self):
        """#911: an aliased name's unverified line leads with recording the rename and names the alias line, in
        its remediation and its issue; the gap's title, Source, severity and category stay, and every other
        record keeps today's text."""
        plain = mod.from_provenance_line(self.ALIAS_VERIFY)
        records = mod.from_provenance_line(self.ALIAS_VERIFY, [self.ALIASED])
        assert brief(records) == brief(plain) == [
            ("Info", "provenance-unverified", "Provenance line not verified for Entry", "pkg/api.ts:1", "Entry"),
            ("Info", "provenance-unverified", "Provenance line not verified for fetch", "lib/api.py:40", "fetch")]
        assert records[0]["remediation"] == (
            "`Entry` is an alias of `API_Entry`, which a cited file declares; the source declares the alias at "
            "`pkg/root.ts:2`, and no line of `pkg/api.ts` defines `Entry`. If no other entry already has "
            "`export_name` `API_Entry`, record the rename in this provenance entry: set `export_name` to `API_Entry`, add `reexported_as` `Entry`, cite the line that declares "
            "`API_Entry` and move the citations of `Entry` to that line. Or cite the alias: set `source_file` to "
            "`pkg/root.ts` and `source_line` to `2`, and move the citations of `Entry` there.")
        assert records[0]["issue"] == (
            "no line of `pkg/api.ts` defines `Entry`: the source declares it only as the alias at `pkg/root.ts:2`")
        # a folded variant's issue keeps its base sentence
        folded = {"stale": [self.ALIAS_VERIFY["stale"][0] | {"folded_to": "Ent"}]}
        [record] = mod.from_provenance_line(folded, [self.ALIASED])
        assert record["issue"] == (
            "no line of `pkg/api.ts` defines `Entry`: the source declares it only as the alias at "
            "`pkg/root.ts:2`. `Entry` is a bookkeeping variant `pkg/api.ts` never names, checked against its base "
            "`Ent`.")
        assert records[1] == plain[1]
        # without --stale, today's advice
        assert plain[0]["remediation"] == ("Open `pkg/api.ts` and confirm that line 1 defines `Entry`; if another "
                                           "line does, set the provenance `source_line` to it.")
        # with no string `renames`, a phrase stands for the renamed name
        for unnamed in ({k: v for k, v in self.ALIASED.items() if k != "renames"}, self.ALIASED | {"renames": None},
                        self.ALIASED | {"renames": ""}):
            [record, _] = mod.from_provenance_line(self.ALIAS_VERIFY, [unnamed])
            assert record["remediation"] == (
                "`Entry` is an alias of a name a cited file declares; the source declares the alias at "
                "`pkg/root.ts:2`, and no line of `pkg/api.ts` defines `Entry`. If no other entry already has that name as its `export_name`, record "
                "the rename in this provenance entry: set `export_name` to a name a cited file declares, add "
                "`reexported_as` `Entry`, cite the line that declares a name a cited file declares and move the "
                "citations of `Entry` to that line. Or cite the alias: set `source_file` to `pkg/root.ts` and "
                "`source_line` to `2`, and move the citations of `Entry` there.")

    def test_an_alias_of_default_cites_the_alias_line_alone(self):
        """#911 (amended in review): the map keys on `export_name`, so it holds one `default` entry at most and a
        barrel of `export { default as X }` lines cannot record each rename. An alias of `default` leads with
        citing the alias line, split at its last colon, and never suggests recording the rename."""
        stale = [self.ALIASED | {"renames": "default", "defined_at": "pkg/a:b/root.ts:12"}]
        [record, _] = mod.from_provenance_line(self.ALIAS_VERIFY, stale)
        assert record["remediation"] == (
            "`Entry` is an alias of `default`, which a cited file declares; the source declares the alias at "
            "`pkg/a:b/root.ts:12`, and no line of `pkg/api.ts` defines `Entry`. Cite the alias: set `source_file` to `pkg/a:b/root.ts` and `source_line` to `12`, and move "
            "the citations of `Entry` there.")
        for gone in ("record the rename", "reexported_as", "set `export_name`"):
            assert gone not in record["remediation"].lower(), gone
        assert record["issue"] == (
            "no line of `pkg/api.ts` defines `Entry`: the source declares it only as the alias at "
            "`pkg/a:b/root.ts:12`")

    @pytest.mark.parametrize("renames", ["defaults", "Default", "_Impl"])
    def test_an_alias_of_another_name_guards_the_rename(self, renames: str):
        """#911 (amended in review): any L but `default` leads with recording the rename, only if no other entry
        already has `export_name` L (the map keys on it), and gives citing the alias line as the other option."""
        [record, _] = mod.from_provenance_line(self.ALIAS_VERIFY, [self.ALIASED | {"renames": renames}])
        assert record["remediation"] == (
            f"`Entry` is an alias of `{renames}`, which a cited file declares; the source declares the alias at "
            f"`pkg/root.ts:2`, and no line of `pkg/api.ts` defines `Entry`. If no other entry already has "
            f"`export_name` `{renames}`, record the rename in this provenance entry: set `export_name` to `{renames}`, add `reexported_as` `Entry`, cite the line that "
            f"declares `{renames}` and move the citations of `Entry` to that line. Or cite the alias: set "
            "`source_file` to `pkg/root.ts` and `source_line` to `2`, and move the citations of `Entry` there.")

    def test_a_chain_alias_names_the_declared_name_not_the_line_s_rename(self):
        """#954: classify-stale follows a rename chain, so `renames` is the name the cited file declares where
        the chain ends, not the name the `defined_at` line renames: `pkg/__init__.py:1` reads `from .impl import
        _Impl as Impl`, and `pkg/impl/__init__.py` renames the cited `_CoreImpl` to `_Impl`. The head says only
        what holds for a chain: `Impl` is an alias of `_CoreImpl`, declared at the line, which renames
        `_Impl`."""
        verify = {"stale": [{"export_name": "Impl", "source_file": "pkg/impl/_core.py", "source_line": 1,
                             "reason": "line-not-definition", "definition_lines": []}]}
        chain = {"name": "Impl", "fabricated": False, "source": "pkg/impl/_core.py:1",
                 "defined_at": "pkg/__init__.py:1", "declared_in": ["pkg/__init__.py:1"], "reason": "aliased",
                 "entries": [], "renames": "_CoreImpl"}
        [record] = mod.from_provenance_line(verify, [chain])
        assert record["remediation"] == (
            "`Impl` is an alias of `_CoreImpl`, which a cited file declares; the source declares the alias at "
            "`pkg/__init__.py:1`, and no line of `pkg/impl/_core.py` defines `Impl`. If no other entry already "
            "has `export_name` `_CoreImpl`, record the rename in this provenance entry: set `export_name` to "
            "`_CoreImpl`, add `reexported_as` `Impl`, cite the line that declares `_CoreImpl` and move the "
            "citations of `Impl` to that line. Or cite the alias: set `source_file` to `pkg/__init__.py` and "
            "`source_line` to `1`, and move the citations of `Impl` there.")
        assert "renames `_CoreImpl`" not in record["remediation"]

    @pytest.mark.parametrize("stale", [
        [],
        [ALIASED | {"name": "Other"}],
        [ALIASED | {"reason": "defined"}],
        [ALIASED | {"defined_at": None}],
        [ALIASED | {"defined_at": ""}],
        [ALIASED | {"defined_at": "pkg/root.ts"}],
        [{k: v for k, v in ALIASED.items() if k != "name"}],
        ["Entry"],
    ], ids=["empty", "another-name", "not-aliased", "no-defined-at", "empty-defined-at", "defined-at-without-a-line",
            "no-name", "not-an-item"])
    def test_a_name_classify_stale_does_not_alias_keeps_todays_text(self, stale: list):
        assert mod.from_provenance_line(self.ALIAS_VERIFY, stale) == mod.from_provenance_line(self.ALIAS_VERIFY)

    def test_an_aliased_name_with_a_definition_line_or_another_reason_keeps_todays_text(self):
        """Only an unverified line names the alias: a line verify pins, and every other reason, keep their text."""
        verify = {"stale": [
            {"export_name": "Entry", "source_file": "pkg/api.ts", "source_line": 1, "reason": "line-not-definition",
             "definition_lines": [3]},
            {"export_name": "Entry", "source_file": "pkg/gone.ts", "source_line": 1, "reason": "file-missing"},
            {"export_name": "Entry", "source_file": "pkg/api.ts", "source_line": 99, "reason": "line-out-of-bounds"},
            {"export_name": "Entry", "source_file": "pkg/api.ts", "source_line": "x", "reason": "line-invalid"}]}
        assert mod.from_provenance_line(verify, [self.ALIASED]) == mod.from_provenance_line(verify)

    def test_a_stale_result_that_is_not_a_list_is_refused(self):
        with pytest.raises(mod.AdapterError, match=r"^--stale is not classify-stale JSON \(a list\)$"):
            mod.from_provenance_line(self.ALIAS_VERIFY, {})

    # #1070 review: the map cites `Mock` at spy.ts:4, `export type * from '@vitest/spy';`, which classify-stale
    # reads as the entry's `star`; the coverage call records it as not checked by script.
    STAR_VERIFY = {"stale": [{"export_name": "Mock", "source_file": "code/core/src/test/spy.ts", "source_line": 4,
                              "reason": "line-not-definition", "definition_lines": []}]}
    AT_STAR = {"source_file": "code/core/src/test/spy.ts", "source_line": 4, "line_check": "checked",
               "definition_lines": [], "star": "@vitest/spy"}
    STARRED = {"name": "Mock", "fabricated": True, "source": "code/core/src/test/spy.ts:4", "defined_at": None,
               "declared_in": None, "reason": "not-defined", "entries": [AT_STAR]}

    @pytest.mark.parametrize("entry", [AT_STAR, AT_STAR | {"source_file": "./code/core/src/test/spy.ts",
                                                           "source_line": "4"}],
                             ids=["as-verify-records-it", "a-path-and-line-as-recorded"])
    def test_an_unverified_line_at_another_package_s_star_asks_no_change(self, entry: dict):
        """No line of spy.ts can define `Mock`, so the gap kept beside the coverage call's observation says the
        line passes on that package's names and asks no change unless it lacks the name, as the observation does,
        never to confirm that the line defines it."""
        [record] = mod.from_provenance_line(self.STAR_VERIFY, [self.STARRED | {"entries": [entry]}])
        assert brief([record]) == [("Info", "provenance-unverified", "Provenance line not verified for Mock",
                                    "code/core/src/test/spy.ts:4", "Mock")]
        assert record["remediation"] == (
            "No change unless `@vitest/spy` does not export `Mock`: line 4 of `code/core/src/test/spy.ts` is an "
            "`export *` from that package, which passes on its names, so no line of `code/core/src/test/spy.ts` "
            "defines `Mock`, and no script reads them; check by hand that `@vitest/spy` exports `Mock`.")
        assert record["issue"] == (
            "line 4 of `code/core/src/test/spy.ts` is an `export *` from `@vitest/spy`, another package whose names "
            "no script reads, so no line of `code/core/src/test/spy.ts` defines `Mock`; check by hand")

    @pytest.mark.parametrize("stale", [
        [STARRED | {"entries": [AT_STAR | {"star": "./local"}]}],
        [STARRED | {"entries": [AT_STAR | {"star": "/abs/spy"}]}],
        [STARRED | {"entries": [AT_STAR | {"source_line": 5}]}],
        [STARRED | {"entries": [AT_STAR | {"source_file": "code/other.ts"}]}],
        [STARRED | {"name": "Spy"}],
        [STARRED | {"entries": [{k: v for k, v in AT_STAR.items() if k != "star"}]}],
        [STARRED | {"entries": "code/core/src/test/spy.ts:4"}],
        [],
    ], ids=["a-relative-star", "an-absolute-star", "another-line", "another-file", "another-name", "no-star",
            "entries-not-a-list", "empty"])
    def test_any_other_unverified_line_keeps_todays_text(self, stale: list):
        assert mod.from_provenance_line(self.STAR_VERIFY, stale) == mod.from_provenance_line(self.STAR_VERIFY)

    def test_an_alias_wins_over_a_star(self):
        """An `aliased` name names its alias first, though an entry of it sits at a star line."""
        aliased = {"name": "Mock", "fabricated": False, "source": "code/core/src/test/spy.ts:4",
                   "defined_at": "code/core/src/test/index.ts:2", "declared_in": ["code/core/src/test/index.ts:2"],
                   "reason": "aliased", "entries": [self.AT_STAR], "renames": "MockInstance"}
        [record] = mod.from_provenance_line(self.STAR_VERIFY, [aliased])
        assert record["remediation"].startswith("`Mock` is an alias of `MockInstance`")

    def test_the_append_reads_stale(self, ledger: Path, tmp_path: Path):
        """`--from provenance-line --stale` records the alias's remediation; a --stale file that is not
        classify-stale's list is INVALID_INPUT, with the coverage adapter's message, and writes nothing."""
        verify = write_json(tmp_path / "verify.json", self.ALIAS_VERIFY)
        bad = write_json(tmp_path / "bad.json", {})
        proc = from_file(ledger, "coverage-check", "provenance-line", verify, stale=bad)
        assert proc.returncode == 2
        out = json.loads(proc.stdout)
        assert (out["code"], out["error"]) == ("INVALID_INPUT", "--stale is not classify-stale JSON (a list)")
        assert not ledger.exists()
        proc = from_file(ledger, "coverage-check", "provenance-line", verify,
                         stale=write_json(tmp_path / "stale.json", [self.ALIASED]))
        assert proc.returncode == 0, proc.stdout
        [entry, fetch] = ledger_records(ledger)
        assert (entry["export"], entry["source"]) == ("Entry", "pkg/api.ts:1")
        assert entry["remediation"].startswith(
            "`Entry` is an alias of `API_Entry`, which a cited file declares; the source declares the alias at "
            "`pkg/root.ts:2`")
        assert fetch["remediation"].startswith("Open `lib/api.py` and confirm that line 40 defines `fetch`;")

    def test_a_fabricated_export_takes_no_provenance_line_gap(self, tmp_path: Path):
        """#832: an export the ledger already records as a fabricated signature no longer exists, so the append
        drops its provenance records; another export's, and a plain append, are kept."""
        ledger = tmp_path / "ledger.json"
        fabricated = write_json(tmp_path / "fabricated.json", [record(
            severity="Critical", category="fabricated-signature", title="Fabricated signature: gone",
            source="lib/old.py:3", export="gone")])
        assert run("append", "--ledger", str(ledger), "--stage", "coverage-check", "--input",
                   str(fabricated)).returncode == 0
        verify = write_json(tmp_path / "verify.json", {"stale": [
            {"export_name": "gone", "source_file": "lib/old.py", "source_line": 3, "reason": "file-missing"},
            {"export_name": "gone", "source_file": "lib/old.py", "source_line": "x", "reason": "line-invalid"},
            {"export_name": "search", "source_file": "lib/api.py", "source_line": 99,
             "reason": "line-out-of-bounds"}]})
        proc = from_file(ledger, "coverage-check", "provenance-line", verify)
        assert proc.returncode == 0, proc.stdout
        assert [(r["category"], r.get("export")) for r in ledger_records(ledger)] == [
            ("fabricated-signature", "gone"), ("provenance-line", "search")]
        assert mod.without_fabricated({"records": []}, [record(export="gone")]) == [record(export="gone")]

    def test_a_folded_variant_names_its_base(self):
        """#847: a bookkeeping variant verify checked against its base names the base in its issue, and its
        remediation still lists the definition lines update-skill's rule R5 reads."""
        records = mod.from_provenance_line({"stale": [
            {"export_name": "mockChannel_exact", "source_file": "code/mock.ts", "source_line": 1,
             "reason": "line-not-definition", "definition_lines": [3], "folded_to": "mockChannel"},
            {"export_name": "a11y_x", "source_file": "code/x.ts", "source_line": 2,
             "reason": "line-not-definition", "definition_lines": [], "folded_to": "x"},
            {"export_name": "search", "source_file": "lib/api.py", "source_line": 25,
             "reason": "line-not-definition", "definition_lines": [26]},
        ]})
        assert brief(records) == [
            ("Low", "provenance-line", "Provenance line is not the definition of mockChannel_exact", "code/mock.ts:1",
             "mockChannel_exact"),
            ("Info", "provenance-unverified", "Provenance line not verified for a11y_x", "code/x.ts:2", "a11y_x"),
            ("Low", "provenance-line", "Provenance line is not the definition of search", "lib/api.py:25", "search")]
        assert records[0]["issue"].endswith(
            "the lines that define it are 3. `mockChannel_exact` is a bookkeeping variant `code/mock.ts` never names, "
            "checked against its base `mockChannel`.")
        assert "checked against its base `x`" in records[1]["issue"]
        # the person confirms the line against the base the check read
        assert records[1]["remediation"].startswith("Open `code/x.ts` and confirm that line 2 defines `x`;")
        assert "bookkeeping variant" not in records[2]["issue"]
        manifest_path = SCRIPT.parent.parent.parent / "bmod-skf" / "scripts" / "skf-build-change-manifest.py"
        manifest_spec = importlib.util.spec_from_file_location("skf_manifest_for_gap_ledger", manifest_path)
        manifest = importlib.util.module_from_spec(manifest_spec)
        assert manifest_spec.loader is not None
        manifest_spec.loader.exec_module(manifest)
        assert manifest._pinned_lines(records[0]["remediation"]) == [3]

    def test_coherence(self):
        records = mod.from_coherence({"invalidReferences": [
            {"source": "scan", "line": 4, "target": "references/gone.md", "status": "missing",
             "canonical": "/s/references/gone.md", "root": "skill", "issues": []},
            {"source": "judged", "line": 9, "target": "Options", "status": "inaccurate", "canonical": None,
             "root": None, "issues": ["type_match: false"]},
            {"source": "scan", "line": None, "target": "../../etc/passwd", "status": "escapes",
             "canonical": "/etc/passwd", "root": None, "issues": []},
        ]})
        assert brief(records) == [
            ("Critical", "broken-reference", "coherence: broken reference: references/gone.md", "SKILL.md:4", None),
            ("High", "inaccurate-reference", "coherence: inaccurate reference: Options", "SKILL.md:9", None),
            ("High", "reference-escape",
             "coherence: reference escapes skill/source sandbox: ../../etc/passwd → /etc/passwd",
             "SKILL.md", None),
        ]
        assert records[1]["issue"] == "type_match: false"
        assert mod.from_coherence({"invalidReferences": []}) == []
        with pytest.raises(mod.AdapterError, match="unknown status"):
            mod.from_coherence({"invalidReferences": [{"status": "odd"}]})

    def test_coherence_records_each_incomplete_pattern_after_the_references(self):
        """#1187: aggregate-coherence.py copies §5's incomplete patterns into coherence.json, and each is a Medium
        `integration-pattern` gap at its SKILL.md line, its issue kept, so coherence-check §6 types none."""
        records = mod.from_coherence({
            "invalidReferences": [{"line": 4, "target": "references/gone.md", "status": "missing", "issues": []}],
            "incompletePatterns": [
                {"pattern": "express + zod", "issue": "no file:line citation", "line": 95},
                {"pattern": "a + b", "issue": "no [from skill: \u2026] line for b.", "line": 12},
            ]})
        assert brief(records) == [
            ("Critical", "broken-reference", "coherence: broken reference: references/gone.md", "SKILL.md:4", None),
            ("Medium", "integration-pattern", "coherence: incomplete integration pattern: express + zod",
             "SKILL.md:95", None),
            ("Medium", "integration-pattern", "coherence: incomplete integration pattern: a + b", "SKILL.md:12",
             None),
        ]
        assert [(r["issue"], r["remediation"]) for r in records[1:]] == [
            ("no file:line citation",
             "Complete the integration pattern `express + zod` at SKILL.md:95: no file:line citation."),
            ("no [from skill: \u2026] line for b.",
             "Complete the integration pattern `a + b` at SKILL.md:12: no [from skill: \u2026] line for b."),
        ]
        for record in records[1:]:
            assert mod.normalize_record(record)[1] is None

    @pytest.mark.parametrize("entry", [
        "a + b", {"issue": "x", "line": 3}, {"pattern": "a", "issue": " ", "line": 3},
        {"pattern": "a", "issue": "x", "line": "95"}, {"pattern": "a", "issue": "x", "line": True},
        {"pattern": "a", "issue": "x", "line": 0},
    ], ids=["not-an-object", "no-pattern", "blank-issue", "line-a-string", "line-a-bool", "line-zero"])
    def test_a_malformed_incomplete_pattern_is_refused(self, ledger: Path, tmp_path: Path, entry):
        with pytest.raises(mod.AdapterError, match=r"incompletePatterns\[0\]"):
            mod.from_coherence({"invalidReferences": [], "incompletePatterns": [entry]})
        result = write_json(tmp_path / "coherence.json", {"invalidReferences": [], "incompletePatterns": [entry]})
        proc = from_file(ledger, "coherence-check", "coherence", result)
        assert proc.returncode == 2 and json.loads(proc.stdout)["code"] == "INVALID_INPUT"
        assert not ledger.exists()
        with pytest.raises(mod.AdapterError, match="'incompletePatterns' must be a list"):
            mod.from_coherence({"invalidReferences": [], "incompletePatterns": "none"})


# A validated inventory with one mismatch of each shape: the body against a reference, and two references the body
# does not settle (#1187).
SPLIT_INVENTORY = {
    "exports": [{"name": "createTask", "kind": "function"}, {"name": "runTasks", "kind": "function"}],
    "references": ["references/api-reference.md", "references/pipelines.md"],
    "cross_check_mismatches": [
        {"export": "createTask", "reference_file": "references/api-reference.md", "reference_line": 12,
         "skill_md_line": 40, "issue": "SKILL.md shows two parameters, the reference three"},
        {"export": "runTasks", "reference_file": "references/pipelines.md", "reference_line": 7,
         "other_file": "references/api-reference.md", "other_line": 40, "issue": "async in one, sync in the other"},
    ],
}
SPLIT_SETTLEMENTS = [
    {"export": "createTask", "reference_file": "references/api-reference.md", "source": "reference",
     "remediation": "Edit references/api-reference.md:12 to take SKILL.md:40's form."},
    {"export": "runTasks", "reference_file": "references/pipelines.md", "source": "other",
     "remediation": "Edit references/api-reference.md:40 to take references/pipelines.md:7's form."},
]


class TestSplitBodyAdapter:
    """#1187: `--from split-body` builds each split-body record from the inventory entry and the main thread's
    settlement, so coverage-check §5b types no title, Source or `export`."""

    def test_each_mismatch_is_a_high_record_at_the_settled_side(self):
        records = mod.from_split_body(SPLIT_INVENTORY, SPLIT_SETTLEMENTS)
        assert brief(records) == [
            ("High", "split-body-mismatch", "Split-body mismatch: createTask (references/api-reference.md)",
             "references/api-reference.md:12", "createTask"),
            ("High", "split-body-mismatch",
             "Split-body mismatch: runTasks (references/api-reference.md, references/pipelines.md)",
             "references/api-reference.md:40", "runTasks"),
        ]
        assert [(r["issue"], r["remediation"]) for r in records] == [
            (entry["issue"], settled["remediation"])
            for entry, settled in zip(SPLIT_INVENTORY["cross_check_mismatches"], SPLIT_SETTLEMENTS)]
        for record in records:
            assert mod.normalize_record(record)[1] is None

    def test_the_other_side_of_a_body_pair_is_its_skill_md_line(self):
        settlements = [{**SPLIT_SETTLEMENTS[0], "source": "other"}, {**SPLIT_SETTLEMENTS[1], "source": "reference"}]
        records = mod.from_split_body(SPLIT_INVENTORY, {"settlements": settlements})
        assert [r["source"] for r in records] == ["SKILL.md:40", "references/pipelines.md:7"]

    @pytest.mark.parametrize("inventory", [
        {**SPLIT_INVENTORY, "references": []},
        {k: v for k, v in SPLIT_INVENTORY.items() if k != "references"},
        {**SPLIT_INVENTORY, "cross_check_mismatches": []},
        {k: v for k, v in SPLIT_INVENTORY.items() if k != "cross_check_mismatches"},
    ], ids=["references-empty", "no-references", "no-mismatch", "no-mismatch-key"])
    def test_nothing_to_settle_records_the_stage_alone(self, ledger: Path, tmp_path: Path, inventory):
        source = write_json(tmp_path / "inventory.json", inventory)
        proc = from_file(ledger, "coverage-check", "split-body", source)
        assert proc.returncode == 0, proc.stdout
        assert json.loads(proc.stdout)["appended"] == []
        assert json.loads(ledger.read_bytes())["stages"] == ["coverage-check"]
        assert mod.from_split_body(inventory, []) == []
        with pytest.raises(mod.AdapterError, match="holds 1 settlement"):
            mod.from_split_body(inventory, SPLIT_SETTLEMENTS[:1])

    def test_a_rerun_records_each_mismatch_once(self, ledger: Path, tmp_path: Path):
        source = write_json(tmp_path / "inventory.json", SPLIT_INVENTORY)
        settled = write_json(tmp_path / "split-body-settlements.json", SPLIT_SETTLEMENTS)
        first = json.loads(from_file(ledger, "coverage-check", "split-body", source, settlements=settled).stdout)
        again = json.loads(from_file(ledger, "coverage-check", "split-body", source, settlements=settled).stdout)
        assert (first["appended"], again["appended"], again["duplicates"]) == (
            ["GAP-001", "GAP-002"], [], ["GAP-001", "GAP-002"])
        assert len(ledger_records(ledger)) == 2

    @pytest.mark.parametrize("settlements, error", [
        (None, "pass their settlements as --settlements"),
        (SPLIT_SETTLEMENTS[:1], "holds 1 settlement(s) for the 2 split-body mismatch(es)"),
        (SPLIT_SETTLEMENTS[::-1], "settles `runTasks` in references/pipelines.md, not the mismatch of `createTask`"),
        ([SPLIT_SETTLEMENTS[0], {**SPLIT_SETTLEMENTS[1], "source": "body"}], '`source` must be `reference` or '
         '`other`, not "body"'),
        ([SPLIT_SETTLEMENTS[0], {**SPLIT_SETTLEMENTS[1], "remediation": "  "}], "needs a non-blank `remediation`"),
        ([SPLIT_SETTLEMENTS[0], {k: v for k, v in SPLIT_SETTLEMENTS[1].items() if k != "source"}],
         "must be an object with export, reference_file, source, remediation"),
        ({"records": SPLIT_SETTLEMENTS}, "must be a JSON array of settlements"),
    ], ids=["missing", "count", "order", "source", "blank-remediation", "no-source", "not-a-list"])
    def test_a_settlement_that_does_not_fit_is_refused(self, ledger: Path, tmp_path: Path, settlements, error):
        source = write_json(tmp_path / "inventory.json", SPLIT_INVENTORY)
        options = {}
        if settlements is not None:
            options["settlements"] = write_json(tmp_path / "split-body-settlements.json", settlements)
        proc = from_file(ledger, "coverage-check", "split-body", source, **options)
        assert proc.returncode == 2, proc.stdout
        out = json.loads(proc.stdout)
        assert out["code"] == "INVALID_INPUT" and error in out["error"], out["error"]
        assert not ledger.exists()

    @pytest.mark.parametrize("drop", ["export", "reference_file", "reference_line", "issue", "skill_md_line"])
    def test_an_inventory_entry_missing_a_field_is_refused(self, drop):
        entry = {k: v for k, v in SPLIT_INVENTORY["cross_check_mismatches"][0].items() if k != drop}
        inventory = {**SPLIT_INVENTORY, "cross_check_mismatches": [entry]}
        with pytest.raises(mod.AdapterError, match=r"cross_check_mismatches\[0\]"):
            mod.from_split_body(inventory, SPLIT_SETTLEMENTS[:1])

    def test_an_input_that_is_no_inventory_is_refused(self):
        with pytest.raises(mod.AdapterError, match="validate-inventory.py inventory"):
            mod.from_split_body({"references": []})

    def test_settlements_are_a_split_body_option_only(self, ledger: Path, tmp_path: Path):
        settled = write_json(tmp_path / "split-body-settlements.json", SPLIT_SETTLEMENTS)
        other = from_file(ledger, "coherence-check", "coherence", write_json(tmp_path / "c.json", {
            "invalidReferences": []}), settlements=settled)
        assert other.returncode == 2
        assert json.loads(other.stdout)["error"] == "--from coherence does not read --settlements"
        bare = run("append", "--ledger", str(ledger), "--stage", "coverage-check", "--input",
                   str(write_json(tmp_path / "records.json", [record()])), "--settlements", str(settled))
        assert bare.returncode == 2
        assert json.loads(bare.stdout)["error"] == "--settlements work only with --from"
        assert not ledger.exists()


def scan(*args: str) -> dict:
    proc = subprocess.run([sys.executable, str(SCANNER), *args], capture_output=True, text=True,
                          encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


class TestStructureAdapter:
    def test_the_scanner_results(self, tmp_path: Path):
        skill = tmp_path / "skill"
        (skill / "scripts").mkdir(parents=True)
        (skill / "SKILL.md").write_bytes(
            b"---\nname: demo\n---\n# demo\n\n## Usage Examples\n\n```\nrun()\n```\n\n"
            b"| a | b |\n|---|---|\n| 1 |\n\n```bash\n# API\n")
        required = scan("scan", str(skill / "SKILL.md"), "--required-sections")
        structure = scan("scan", str(skill / "SKILL.md"))
        usage = {"scope": {}, "exports": [], "zero_usage": [{"name": "fetchData", "kind": "function"}]}
        records = mod.from_structure([required, structure, usage], served=["usage"])
        assert brief(records) == [
            ("High", "structural", "naive-coherence: missing required section: description", "SKILL.md", None),
            ("High", "structural", "naive-coherence: missing required section: api_surface", "SKILL.md", None),
            ("High", "structural", "naive-coherence: unbalanced code fence (unclosed block)", "SKILL.md", None),
            ("Medium", "structural", "naive-coherence: opening code fence at line 8 missing language tag",
             "SKILL.md:8", None),
            ("Medium", "structural", "naive-coherence: table row at line 14 has 1 columns; header has 2",
             "SKILL.md:14", None),
            ("Medium", "scripts-assets",
             "naive-coherence: scripts/assets directory exists but Scripts & Assets section missing",
             "SKILL.md", None),
            ("Medium", "structural",
             "naive-coherence: exported function `fetchData` is not referenced in any usage-family section or "
             "reference file", "SKILL.md", "fetchData"),
        ]

    @pytest.mark.parametrize("body, where", [
        ("single", "any usage section of SKILL.md"),
        ("split", "any usage-family section or reference file"),
        (None, "any usage-family section or reference file"),
    ], ids=["single", "split", "no-body"])
    def test_a_zero_usage_title_names_the_scope_its_body_reads(self, body, where):
        """body-single (13.0.0 dogfood): a single-body scope reads SKILL.md's usage sections alone, never a reference
        file or the Key API Summary, so its zero-usage gap no longer says "usage-family section or reference file";
        a split body's title is as before. Each keeps the opening Update Skill reads a zero-usage gap by:
        `naive-coherence: exported`, its kind and name, then `is not referenced`."""
        usage = {"scope": {} if body is None else {"body": body}, "exports": [],
                 "zero_usage": [{"name": "fetchData", "kind": "function"}]}
        [record] = mod.from_structure([usage])
        assert record["title"] == f"naive-coherence: exported function `fetchData` is not referenced in {where}"
        assert record["title"].startswith("naive-coherence: exported function `fetchData` is not referenced")
        naive = _flow_text(COHERENCE_NAIVE.read_text(encoding="utf-8"))
        assert ("or, when the output's `scope.body` is `single` (whose scope is SKILL.md's usage sections alone: "
                "every one of them, but no reference file and no Key API Summary, Pattern Surface or Key Exports "
                "list), `... is not referenced in any usage section of SKILL.md`.") in naive

    def test_the_frontmatter_description_satisfies_its_family(self):
        required = {family: {"satisfied": False, "tried": []} for family in mod.FAMILIES}
        required["frontmatter_description"] = True
        assert [r["title"] for r in mod.from_structure([required], served=["api_surface"])] == [
            "naive-coherence: missing required section: usage"]

    def test_the_contextual_reference_check(self, tmp_path: Path):
        skill = tmp_path / "skill"
        (skill / "assets").mkdir(parents=True)
        (skill / "SKILL.md").write_bytes(b"# demo\n\nSee [guide](references/guide.md).\n")
        references = scan("reference-check", str(skill / "SKILL.md"))
        assert brief(mod.from_structure([references])) == [
            ("Medium", "scripts-assets",
             "coherence: scripts/assets directory exists but Scripts & Assets section missing", "SKILL.md", None)]

    def test_an_unknown_shape_is_refused(self):
        with pytest.raises(mod.AdapterError, match="--input #2"):
            mod.from_structure([{"unbalanced_fences": False}, {"invalidReferences": []}])

    def test_the_titles_are_the_prose_finding_texts(self):
        """§2's finding texts go into the Coherence Analysis and the script's titles into the ledger: one
        wording for both."""
        text = COHERENCE_NAIVE.read_text(encoding="utf-8")
        texts = {t.replace("\\`", "`") for t in re.findall(r"`(naive-coherence: (?:[^`\\]|\\`)+)`", text)}
        values = {"{family}": "usage", "{entry.line}": "7", "{entry.actual_cols}": "1",
                  "{entry.expected_cols}": "2", "{kind}": "function", "{name}": "go"}
        for key, value in values.items():
            texts = {t.replace(key, value) for t in texts}
        required = {family: {"satisfied": family != "usage", "tried": []} for family in mod.FAMILIES}
        scan_result = {"unbalanced_fences": True, "fence_count": 3, "bare_opening_fences": [{"line": 7}],
                       "table_drift": [{"line": 7, "expected_cols": 2, "actual_cols": 1}],
                       "scripts_assets": {"missing": True, "folders": ["scripts"]}}
        usage = {"zero_usage": [{"name": "go", "kind": "function"}]}
        titles = {r["title"] for r in mod.from_structure([required, scan_result, usage])}
        assert len(titles) == 6 and titles <= texts, sorted(titles - texts)


class TestAppendFrom:
    def test_a_rerun_records_each_gap_once(self, ledger: Path, tmp_path: Path):
        result = write_json(tmp_path / "coherence.json", {"invalidReferences": [
            {"line": 3, "target": "references/x.md", "status": "missing", "issues": []}]})
        first = json.loads(from_file(ledger, "coherence-check", "coherence", result).stdout)
        again = json.loads(from_file(ledger, "coherence-check", "coherence", result).stdout)
        assert (first["appended"], again["appended"], again["duplicates"]) == (["GAP-001"], [], ["GAP-001"])
        assert json.loads(ledger.read_bytes())["stages"] == ["coherence-check"]

    def test_no_gap_still_records_the_stage(self, ledger: Path, tmp_path: Path):
        result = write_json(tmp_path / "numerator.json", {"inflated": False, "skipped": True})
        proc = from_file(ledger, "coverage-check", "numerator", result)
        assert proc.returncode == 0, proc.stdout
        assert json.loads(ledger.read_bytes()) == {"schema_version": 1, "run_id": RUN_ID,
                                                   "stages": ["coverage-check"], "records": []}

    @pytest.mark.parametrize("kind, inputs, options, message", [
        ("coherence", 1, {"metadata": "m.json"}, "--from coherence does not read --metadata"),
        ("coverage", 1, {"served": "usage"}, "--from coverage does not read --served"),
        ("guards", 1, {"inventory": "inventory.json"}, "--from guards does not read --inventory"),
        ("numerator", 2, {}, "--from numerator reads one --input file"),
        ("structure", 0, {}, "--from structure reads one or more --input files"),
    ], ids=["stray-metadata", "stray-served", "stray-inventory", "two-inputs", "no-input"])
    def test_a_call_its_kind_does_not_read_is_refused(self, ledger: Path, tmp_path: Path, kind, inputs, options,
                                                      message):
        result = write_json(tmp_path / "result.json", {"inflated": False})
        proc = from_file(ledger, "coverage-check", kind, *([result] * inputs), **options)
        assert proc.returncode == 2
        out = json.loads(proc.stdout)
        assert (out["code"], out["error"]) == ("INVALID_INPUT", message)
        assert not ledger.exists()

    def test_an_adapter_option_needs_from(self, ledger: Path, tmp_path: Path):
        records = write_json(tmp_path / "records.json", [record()])
        proc = run("append", "--ledger", str(ledger), "--stage", "coverage-check", "--input", str(records),
                   "--surface", str(records))
        assert proc.returncode == 2
        assert json.loads(proc.stdout)["error"] == "--surface work only with --from"

    def test_a_result_that_is_not_its_kind_is_refused(self, ledger: Path, tmp_path: Path):
        proc = from_file(ledger, "coverage-check", "coverage", write_json(tmp_path / "x.json", ["not", "it"]))
        assert proc.returncode == 2 and json.loads(proc.stdout)["code"] == "INVALID_INPUT"
        broken = tmp_path / "broken.json"
        broken.write_bytes(b"{")
        proc = from_file(ledger, "coverage-check", "coverage", broken)
        assert proc.returncode == 2 and "is not JSON" in json.loads(proc.stdout)["error"]
        assert not ledger.exists()

    def test_plain_append_reads_each_input(self, ledger: Path, tmp_path: Path):
        one = write_json(tmp_path / "one.json", [record(title="one")])
        two = write_json(tmp_path / "two.json", {"records": [record(title="two")]})
        proc = run("append", "--ledger", str(ledger), "--stage", "coverage-check", "--input", str(one),
                   "--input", str(two))
        assert json.loads(proc.stdout)["appended"] == ["GAP-001", "GAP-002"]


def external(**lists) -> dict:
    """combine-external-scores.py's file-mode result (external.json), with the given finding lists."""
    data = {"externalScore": None, "toolsUsed": [], "available": False, "skillCheckScore": None,
            "skillCheckErrorCount": None, "skillCheckWarningCount": None, "descriptionIssues": False,
            "tesslReviewScore": None, "tesslDescriptionScore": None}
    for key in ("skillCheckDiagnostics", "tesslValidationFindings", "tesslDescriptionSuggestions",
                "tesslContentSuggestions"):
        data[key] = lists.get(key, [])
    return data


class TestExternalAdapter:
    """#1120: external-validators §5b records the validators' findings from the external.json §4 wrote."""

    RESULT = external(
        skillCheckDiagnostics=[
            {"ruleId": "description.use_when_phrase", "severity": "warn", "message": "no Use when phrase",
             "file": "SKILL.md", "line": 2, "suggestion": "Start the description with \"Use when\"."},
            {"ruleId": "links.references_resolve", "severity": "error", "message": "dead link",
             "file": "references/api.md", "line": 0, "suggestion": None},
            {"ruleId": "file.trailing_newline_single", "severity": "warn", "message": "two newlines",
             "file": None, "line": None, "suggestion": None}],
        tesslValidationFindings=[{"name": "frontmatter_unknown_keys", "status": "warning",
                                  "message": "unknown key `x`"}],
        tesslDescriptionSuggestions=["Name the trigger phrases a user types."],
        tesslContentSuggestions=["Add a worked example.", "Drop the provenance citations.", "Split the body."])

    def test_each_finding_is_a_record_in_order(self, ledger: Path, tmp_path: Path):
        """Adapter marks: three content suggestions, one marked, give two Info records; a rerun dedupes."""
        result = write_json(tmp_path / "external.json", self.RESULT)
        first = from_file(ledger, "external-validators", "external", result, not_applicable="1:keep-provenance")
        assert first.returncode == 0, first.stdout
        records = ledger_records(ledger)
        assert brief(records) == [
            ("Low", "external-validator", "SKF Skill Check: description.use_when_phrase", "SKILL.md:2", None),
            ("Low", "external-validator", "SKF Skill Check: links.references_resolve", "references/api.md", None),
            ("Low", "external-validator", "SKF Skill Check: file.trailing_newline_single", "SKILL.md", None),
            ("Low", "external-validator", "Tessl Review: frontmatter_unknown_keys", "SKILL.md", None),
            ("Low", "description", "Name the trigger phrases a user types.", "SKILL.md frontmatter description",
             None),
            ("Info", "external-validator", "Add a worked example.", "SKILL.md", None),
            ("Info", "external-validator", "Split the body.", "SKILL.md", None)]
        assert [r["group"] for r in records] == ["External"] * 4 + ["Discovery"] + ["External"] * 2
        assert records[0]["issue"] == "no Use when phrase"
        assert records[0]["remediation"] == 'Start the description with "Use when".'
        assert records[1]["remediation"] == ("Fix what SKF Skill Check's `links.references_resolve` rule reports at "
                                             "references/api.md, then re-run Test Skill.")
        assert records[3]["issue"] == "unknown key `x`"
        assert records[3]["remediation"] == ("Fix what Tessl Review's `frontmatter_unknown_keys` check reports in "
                                             "SKILL.md, then re-run Test Skill.")
        assert records[4]["remediation"] == ("Edit the SKILL.md frontmatter description as this suggestion says, "
                                             "then re-run Test Skill. When the skill has a brief, edit the "
                                             "description there too, so the next Create Skill run keeps it.")
        assert records[5]["remediation"] == ("Apply this Tessl Review suggestion to SKILL.md only if you agree: it "
                                             "is advisory.")
        again = json.loads(from_file(ledger, "external-validators", "external", result,
                                     not_applicable="1:keep-provenance").stdout)
        assert (again["appended"], len(again["duplicates"])) == ([], 7)
        # Two other marks leave only the suggestion the first run left out, which is new.
        both = json.loads(from_file(ledger, "external-validators", "external", result,
                                    not_applicable=["0:keep-both-tiers", "2:keep-tier2-inline"]).stdout)
        assert (both["appended"], len(both["duplicates"])) == (["GAP-008"], 5)
        assert ledger_records(ledger)[-1]["title"] == "Drop the provenance citations."

    def test_a_long_body_gets_skfs_own_remedy(self, ledger: Path, tmp_path: Path):
        """Test Skill runs SKF Skill Check's `parity` profile, whose text for a long body names a command of the
        original skill-check: the gap hands on the text of the `skf` profile. Every other rule keeps its own."""
        path = REPO / "skills" / "bmod-skf" / "scripts" / "skf-skill-check.py"
        spec = importlib.util.spec_from_file_location("skf_skill_check_for_the_ledger", path)
        check = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = check  # its dataclasses look their module up
        spec.loader.exec_module(check)

        class Long:
            body = "line\n" * 600

        def suggestion(profile):
            class Config:
                limits = {"maxBodyLines": 500}
            Config.profile = profile
            [finding] = check.r_body_max_lines(Long, Config)
            return finding.suggestion

        assert "npx skill-check" in suggestion("parity") and "npx" not in suggestion("skf")
        result = write_json(tmp_path / "external.json", external(skillCheckDiagnostics=[
            {"ruleId": rule, "severity": "error", "message": "m", "file": "SKILL.md", "line": None, "suggestion": text}
            for rule, text in (("body.max_lines", suggestion("parity")), ("body.max_tokens", "Reduce the body."))]))
        proc = from_file(ledger, "external-validators", "external", result)
        assert proc.returncode == 0, proc.stdout
        assert [(r["severity"], r["title"], r["remediation"]) for r in ledger_records(ledger)] == [
            ("Low", "SKF Skill Check: body.max_lines", suggestion("skf")),
            ("Low", "SKF Skill Check: body.max_tokens", "Reduce the body.")]

    def test_nothing_ran_still_records_the_stage(self, ledger: Path, tmp_path: Path):
        """TS nothing ran: an external.json with empty lists appends no record and records the stage."""
        proc = from_file(ledger, "external-validators", "external", write_json(tmp_path / "e.json", external()))
        assert proc.returncode == 0, proc.stdout
        assert json.loads(ledger.read_bytes()) == {"schema_version": 1, "run_id": RUN_ID,
                                                   "stages": ["external-validators"], "records": []}

    @pytest.mark.parametrize("mark", ["5:x", "3:keep-provenance", "1:Keep", "1:", ":keep", "x:keep", "-1:keep",
                                      "1:keep_provenance", "1:keep provenance"])
    def test_a_mark_of_another_form_or_index_is_refused(self, ledger: Path, tmp_path: Path, mark: str):
        result = write_json(tmp_path / "external.json", self.RESULT)
        proc = from_file(ledger, "external-validators", "external", result, not_applicable=mark)
        assert proc.returncode == 2, proc.stdout
        out = json.loads(proc.stdout)
        assert out["code"] == "INVALID_INPUT" and "--not-applicable" in out["error"]
        assert not ledger.exists()

    @pytest.mark.parametrize("data", [
        {"externalScore": 80.0, "toolsUsed": ["skill-check"], "available": True},
        {**external(), "tesslContentSuggestions": "not a list"},
        {**external(), "skillCheckDiagnostics": ["not an object"]},
        {**external(), "tesslDescriptionSuggestions": [3]},
    ], ids=["json-mode-result", "content-not-a-list", "diagnostic-not-an-object", "suggestion-not-text"])
    def test_a_result_that_is_not_the_file_mode_one_is_refused(self, ledger: Path, tmp_path: Path, data):
        """Adapter input: a JSON-mode external.json lacks the finding lists, so nothing is written."""
        proc = from_file(ledger, "external-validators", "external", write_json(tmp_path / "external.json", data))
        assert proc.returncode == 2, proc.stdout
        assert json.loads(proc.stdout)["code"] == "INVALID_INPUT"
        assert not ledger.exists()

    def test_the_mark_is_an_adapter_option(self, ledger: Path, tmp_path: Path):
        result = write_json(tmp_path / "external.json", external())
        stray = from_file(ledger, "external-validators", "external", result, metadata="m.json")
        assert json.loads(stray.stdout)["error"] == "--from external does not read --metadata"
        other = from_file(ledger, "coherence-check", "coherence", write_json(tmp_path / "c.json", {
            "invalidReferences": []}), not_applicable="0:keep-provenance")
        assert json.loads(other.stdout)["error"] == "--from coherence does not read --not-applicable"
        records = write_json(tmp_path / "records.json", [record()])
        bare = run("append", "--ledger", str(ledger), "--stage", "external-validators", "--input", str(records),
                   "--not-applicable", "0:keep-provenance")
        assert bare.returncode == 2 and json.loads(bare.stdout)["error"] == "--not-applicable work only with --from"
        assert not ledger.exists()

    def test_a_skill_check_that_did_not_run_is_one_info_gap(self, ledger: Path, tmp_path: Path):
        """#1185: the reason external-validators §2 kept is an Info gap after the Tessl Review ones, with the steps
        that make SKF Skill Check run again; a rerun records it once."""
        result = write_json(tmp_path / "external.json", external(tesslContentSuggestions=["Add a worked example."]))
        reason = tmp_path / "skill-check-not-run.txt"
        reason.write_bytes(b"\n  \ntimeout-120s\r\nignored second line\n")
        proc = from_file(ledger, "external-validators", "external", result, skill_check_not_run=reason)
        assert proc.returncode == 0, proc.stdout
        records = ledger_records(ledger)
        assert brief(records) == [("Info", "external-validator", "Add a worked example.", "SKILL.md", None),
                                  ("Info", "external-validator", "SKF Skill Check not run: timeout-120s", "SKILL.md",
                                   None)]
        gap = records[-1]
        assert (gap["group"], gap["remediation"]) == ("External", mod.SKILL_CHECK_NOT_RUN_FIX)
        # SKF Skill Check ships with SKF: the fix runs it by hand to see its error, never installs or probes a tool
        for step in ("`uv run _bmad/skf/scripts/skf-skill-check.py check <skill folder> --format json`",
                     "on exit 2 the error that stopped it on stderr", "`bmad setup skf` again", "re-run Test Skill"):
            assert step in gap["remediation"], step
        assert "npx" not in gap["remediation"] and "install" not in gap["remediation"]
        again = json.loads(from_file(ledger, "external-validators", "external", result,
                                     skill_check_not_run=reason).stdout)
        assert (again["appended"], len(again["duplicates"])) == ([], 2)
        assert "an SKF Skill Check that did not run" in mod.CATEGORIES["external-validator"][1]
        assert "make SKF Skill Check run again when it did not run" in mod.ACTIONS["external-validator"]

    @pytest.mark.parametrize("content", [b"", b"  \n\t\n", None], ids=["empty", "blank", "missing"])
    def test_a_blank_or_unreadable_reason_file_is_refused(self, ledger: Path, tmp_path: Path, content):
        result = write_json(tmp_path / "external.json", external())
        reason = tmp_path / "skill-check-not-run.txt"
        if content is not None:
            reason.write_bytes(content)
        proc = from_file(ledger, "external-validators", "external", result, skill_check_not_run=reason)
        assert proc.returncode == 2, proc.stdout
        out = json.loads(proc.stdout)
        assert out["code"] == "INVALID_INPUT" and "--skill-check-not-run" in out["error"], out["error"]
        assert not ledger.exists()

    def test_the_reason_file_is_an_external_option_only(self, ledger: Path, tmp_path: Path):
        reason = tmp_path / "skill-check-not-run.txt"
        reason.write_bytes(b"not-available (probe exited 1)\n")
        other = from_file(ledger, "coherence-check", "coherence", write_json(tmp_path / "c.json", {
            "invalidReferences": []}), skill_check_not_run=reason)
        assert other.returncode == 2
        assert json.loads(other.stdout)["error"] == "--from coherence does not read --skill-check-not-run"
        records = write_json(tmp_path / "records.json", [record()])
        bare = run("append", "--ledger", str(ledger), "--stage", "external-validators", "--input", str(records),
                   "--skill-check-not-run", str(reason))
        assert bare.returncode == 2
        assert json.loads(bare.stdout)["error"] == "--skill-check-not-run work only with --from"
        assert not ledger.exists()

    def test_the_prose_call_records_why_skill_check_did_not_run(self, ledger: Path, tmp_path: Path):
        """external-validators §5b's call, its reason file kept, over the files §2 and §4 wrote."""
        run_dir = tmp_path / "run"
        write_json(run_dir / "external.json", external())
        (run_dir / "skill-check-not-run.txt").write_bytes(b"not-available (probe exited 124)\n")
        [call] = prose_calls(EXTERNAL_STEP, "### 5b. Record the External Validation Gaps", "### 6.")
        assert ' --skill-check-not-run "{run_dir}/skill-check-not-run.txt"' in call
        call = call.replace(" --not-applicable <index>:<rule-id>", "")
        proc = run_prose(call, {"{ledgerFile}": ledger.as_posix(), "{run_dir}": run_dir.as_posix()})
        assert proc.returncode == 0, proc.stdout
        assert [r["title"] for r in ledger_records(ledger)] == [
            "SKF Skill Check not run: not-available (probe exited 124)"]


def prose_calls(path: Path, start: str, end: str) -> list[str]:
    """The fenced `uv run {gapLedgerScript} append` calls between two markers,
    every bracketed group kept, without the heredoc's."""
    text = path.read_text(encoding="utf-8")
    section = text[text.index(start):text.index(end, text.index(start))]
    calls = [line.strip() for line in section.splitlines()
             if line.strip().startswith("uv run {gapLedgerScript} append") and "<<" not in line]
    return [OPTIONAL_GROUP.sub(lambda m: " " + m.group(1), call) for call in calls]


def run_prose(call: str, values: dict[str, str]) -> subprocess.CompletedProcess:
    rest = call.removeprefix("uv run {gapLedgerScript} ")
    for key, value in values.items():
        rest = rest.replace(key, value)
    assert not re.search(r"\{\w+\}|<\w+>", rest), rest
    return run(*shlex.split(rest))


class TestTheProseCalls:
    """Each `append` the two stages write, run as written over the files their scripts write."""

    def test_coverage_check_records_every_script_gap(self, ledger: Path, tmp_path: Path):
        run_dir, skill = tmp_path / "run", tmp_path / "skill"
        skill.mkdir()
        (skill / "SKILL.md").write_bytes(b"# demo\n\n`oldName()` still documented.\n\n`Task(fn)` wraps a step.\n\n"
                                         b"```ts\ntype Ctx = { id: string };\n```\n")
        write_json(run_dir / "signature-gaps.json", [record(severity="Critical", category="signature-mismatch",
                                                             title="Signature mismatch: helper", export="helper")])
        write_json(run_dir / "coverage.json", {"branch": "enumerated", "missing": ["Options", "fetchData"],
                                               "stale": ["oldName", "ghost", "Task", "Ctx"]})
        # #1006: §1a's inventory places `Ctx`, which no line documents as an export
        write_json(run_dir / "inventory.json", {"exports": [{"name": "Ctx", "kind": "type", "at": "SKILL.md:8"}]})
        write_json(run_dir / "surface.json", TestCoverageAdapter.EXCLUDED_SURFACE | {"guards": {
            "deflation": {"fires": True, "rederived": 9, "pct": 50.0, "effectiveDenominator": 6},
            "inflation": {"fires": False}, "umbrella": {"umbrella": False}}})
        write_json(run_dir / "signatures.json", {"missingTypes": ["Options"]})
        write_json(run_dir / "numerator.json", {"inflated": True, "declared": 4, "verified": 3, "absent": ["x"]})
        # #678: Task, which the source still declares, is a documented extra
        write_json(run_dir / "stale.json", [{"name": "ghost", "fabricated": True, "source": "src/g.ts:2"},
                                            {"name": "Task", "fabricated": False, "source": None,
                                             "defined_at": "src/task.ts:4"}])
        write_json(run_dir / "metadata-coherence.json", {"findings": [
            {"severity": "Info", "title": "multi-denominator reporting", "detail": "barrel=3"}]})
        write_json(run_dir / "provenance-verify.json", {"stale": [
            {"export_name": "fetchData", "source_file": "src/fetch.ts", "source_line": 11,
             "reason": "line-not-definition", "definition_lines": [12]},
            {"export_name": "Stories", "source_file": "src/stories.ts", "source_line": 4, "reason": "file-missing"},
            {"export_name": "ghost", "source_file": "src/g.ts", "source_line": 2, "reason": "file-missing"},
            {"export_name": "odd", "source_file": "src/fetch.ts", "source_line": "x", "reason": "line-invalid"}]})
        provenance = write_json(tmp_path / "provenance-map.json", {"entries": []})
        values = {"{ledgerFile}": ledger.as_posix(), "{run_dir}": run_dir.as_posix(),
                  "{resolved_skill_package}": skill.as_posix(), "{forge_provenance_map}": provenance.as_posix()}
        calls = prose_calls(COVERAGE_STEP, "### 5b. Record the Coverage Gaps", "### 6.")
        assert [re.search(r"--from (\S+)", c).group(1) if "--from" in c else None for c in calls] == [
            None, "coverage", "guards", "numerator", "metadata-coherence", "provenance-line", "split-body"]
        # §1b found no split-body mismatch (the inventory lists no reference), so its call leaves out --settlements
        calls[-1] = calls[-1].replace(' --settlements "{run_dir}/split-body-settlements.json"', "")
        for call in calls:
            proc = run_prose(call, values)
            assert proc.returncode == 0, (call, proc.stdout)
        assert {(r["severity"], r["category"]) for r in ledger_records(ledger)} == {
            ("Critical", "signature-mismatch"), ("Medium", "missing-type"), ("Medium", "missing-export"),
            ("Medium", "stale-documentation"), ("Critical", "fabricated-signature"), ("Medium", "metadata-drift"),
            ("High", "numerator-inflation"), ("Info", "multi-denominator"), ("Low", "provenance-line"),
            ("Info", "provenance-unverified"), ("Info", "observation")}
        # #832: a citation whose file the pinned source lacks is recorded, at the file:line the map records
        missing = next(r for r in ledger_records(ledger) if r["title"] == "Provenance file is missing for Stories")
        assert (missing["severity"], missing["source"], missing["export"]) == ("Low", "src/stories.ts:4", "Stories")
        # a name classify-stale found fabricated, recorded first, takes no provenance line gap for its gone file
        assert [r["category"] for r in ledger_records(ledger) if r.get("export") == "ghost"] == [
            "fabricated-signature"]
        stale = [(r["source"], r["export"]) for r in ledger_records(ledger) if r["category"] == "stale-documentation"]
        assert stale == [("SKILL.md:3", "oldName"), ("SKILL.md:8", "Ctx")]
        extra = next(r for r in ledger_records(ledger) if r["category"] == "observation")
        assert (extra["title"], extra["source"], extra["export"]) == ("Documented extra: Task", "src/task.ts:4", "Task")
        assert extra["issue"].startswith("`SKILL.md:5` documents `Task`")

    def test_coverage_check_records_a_settled_split_body_mismatch(self, ledger: Path, tmp_path: Path):
        """§5b's split-body call, run as written over the inventory §1a wrote and the settlements §5b saved: a pair
        of references settled to the other side is one High record titled from the inventory, and a rerun adds
        none (#1187)."""
        run_dir = tmp_path / "run"
        inventory = {**SPLIT_INVENTORY, "cross_check_mismatches": SPLIT_INVENTORY["cross_check_mismatches"][1:]}
        write_json(run_dir / "inventory.json", inventory)
        write_json(run_dir / "split-body-settlements.json", SPLIT_SETTLEMENTS[1:])
        [call] = [c for c in prose_calls(COVERAGE_STEP, "### 5b. Record the Coverage Gaps", "### 6.")
                  if "--from split-body" in c]
        assert call == ('uv run {gapLedgerScript} append --ledger "{ledgerFile}" --stage coverage-check --from '
                        'split-body --input "{run_dir}/inventory.json" --settlements '
                        '"{run_dir}/split-body-settlements.json"')
        values = {"{ledgerFile}": ledger.as_posix(), "{run_dir}": run_dir.as_posix()}
        for _ in range(2):
            proc = run_prose(call, values)
            assert proc.returncode == 0, proc.stdout
        assert brief(ledger_records(ledger)) == [
            ("High", "split-body-mismatch",
             "Split-body mismatch: runTasks (references/api-reference.md, references/pipelines.md)",
             "references/api-reference.md:40", "runTasks")]
        section = " ".join(COVERAGE_STEP.read_text(encoding="utf-8").split())
        assert ("Save each §1b entry's settlement, in `cross_check_mismatches` order, to "
                "`{run_dir}/split-body-settlements.json` with the Write tool") in section
        assert "<<'SKF_GAPS'" not in COVERAGE_STEP.read_text(encoding="utf-8")

    def test_coherence_check_records_each_mode(self, ledger: Path, tmp_path: Path):
        run_dir, skill = tmp_path / "run", tmp_path / "skill"
        (skill / "scripts").mkdir(parents=True)
        (skill / "SKILL.md").write_bytes(b"# demo\n\n## Overview\n\nDoes it.\n\n## Usage Examples\n\n"
                                         b"```python\nrun()\n```\n")
        for name, args in (("required-sections", ("--required-sections",)), ("structure", ())):
            write_json(run_dir / f"{name}.json", scan("scan", str(skill / "SKILL.md"), *args))
        write_json(run_dir / "usage-scope.json", {"zero_usage": []})
        write_json(run_dir / "coherence.json", {"invalidReferences": [
            {"line": 5, "target": "Options", "status": "inaccurate", "issues": ["not exported"]}],
            "incompletePatterns": [{"pattern": "express + zod", "issue": "no file:line citation", "line": 9}]})
        write_json(run_dir / "references.json", scan("reference-check", str(skill / "SKILL.md")))
        values = {"{ledgerFile}": ledger.as_posix(), "{run_dir}": run_dir.as_posix(), "<family>": "usage"}
        calls = prose_calls(COHERENCE_STEP, "### 6. Write the Coherence Analysis Section", "### 7.")
        assert len(calls) == 3
        for call in calls:
            proc = run_prose(call, values)
            assert proc.returncode == 0, (call, proc.stdout)
        # `## Usage Examples` serves usage (the --served judgment); no heading lists the exports
        assert [r["title"] for r in ledger_records(ledger)] == [
            "naive-coherence: missing required section: api_surface",
            "naive-coherence: scripts/assets directory exists but Scripts & Assets section missing",
            "coherence: inaccurate reference: Options",
            "coherence: incomplete integration pattern: express + zod",
            "coherence: scripts/assets directory exists but Scripts & Assets section missing",
        ]
        pattern = ledger_records(ledger)[3]
        assert (pattern["severity"], pattern["category"], pattern["source"]) == (
            "Medium", "integration-pattern", "SKILL.md:9")


# --------------------------------------------------------------------------
# render --from structure (#1186): the naive Structural Findings rows come from the scan files, as the structure
# adapter reads them for the append, so coherence-check §6 types none of them
# --------------------------------------------------------------------------


def _naive_scans(tmp_path: Path) -> list[Path]:
    """The three scan files coherence-check §2.0 and §2.4 write, over a SKILL.md with no API section, a bare
    fence, a short table row, an open fence and a scripts/ folder."""
    skill, run_dir = tmp_path / "skill", tmp_path / "run"
    (skill / "scripts").mkdir(parents=True, exist_ok=True)
    run_dir.mkdir(exist_ok=True)
    (skill / "SKILL.md").write_bytes(
        b"---\nname: demo\n---\n# demo\n\n## Usage Examples\n\n```\nrun()\n```\n\n"
        b"| a | b |\n|---|---|\n| 1 |\n\n```bash\n# API\n")
    write_json(run_dir / "required-sections.json", scan("scan", str(skill / "SKILL.md"), "--required-sections"))
    write_json(run_dir / "structure.json", scan("scan", str(skill / "SKILL.md")))
    write_json(run_dir / "usage-scope.json", {"scope": {}, "exports": [],
                                              "zero_usage": [{"name": "fetch|Data", "kind": "function"}]})
    return [run_dir / f"{name}.json" for name in ("required-sections", "structure", "usage-scope")]


GOLDEN_STRUCTURAL_FINDINGS = """### Structural Findings

| # | Type | Severity | Detail | Line |
|---|------|----------|--------|------|
| 1 | structural | High | naive-coherence: missing required section: description | - |
| 2 | structural | High | naive-coherence: missing required section: api_surface | - |
| 3 | structural | High | naive-coherence: unbalanced code fence (unclosed block) | - |
| 4 | structural | Medium | naive-coherence: opening code fence at line 8 missing language tag | 8 |
| 5 | structural | Medium | naive-coherence: table row at line 14 has 1 columns; header has 2 | 14 |
| 6 | scripts-assets | Medium | naive-coherence: scripts/assets directory exists but Scripts & Assets section missing | - |
| 7 | structural | Medium | naive-coherence: exported function `fetch\\|Data` is not referenced in any usage-family section \
or reference file | - |
"""


class TestRenderStructuralFindings:
    def test_the_golden_rows_of_the_three_scan_files(self, tmp_path: Path):
        inputs = [a for path in _naive_scans(tmp_path) for a in ("--input", str(path))]
        proc = run("render", "--from", "structure", *inputs, "--served", "usage")
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout == GOLDEN_STRUCTURAL_FINDINGS
        # the same files and --served give the append the same records, in the same order
        records = mod.from_structure([json.loads(p.read_text(encoding="utf-8")) for p in _naive_scans(tmp_path)],
                                     served=["usage"])
        assert [r["title"] for r in records] == [line.split(" | ")[3].replace("\\|", "|")
                                                 for line in proc.stdout.splitlines()[4:]]

    def test_no_finding_leaves_the_header(self, tmp_path: Path):
        empty = write_json(tmp_path / "usage-scope.json", {"zero_usage": []})
        proc = run("render", "--from", "structure", "--input", str(empty))
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout.splitlines() == ["### Structural Findings", "", "| # | Type | Severity | Detail | Line |",
                                            "|---|------|----------|--------|------|"]

    def test_a_file_that_is_no_scan_is_invalid_input(self, tmp_path: Path):
        coverage = write_json(tmp_path / "coverage.json", {"branch": "enumerated", "missing": []})
        proc = run("render", "--from", "structure", "--input", str(coverage))
        assert proc.returncode == 2 and proc.stdout == ""
        error = json.loads(proc.stderr)
        assert error["code"] == "INVALID_INPUT" and "is not a scan" in error["error"]

    def test_a_missing_scan_file_is_invalid_input(self, tmp_path: Path):
        proc = run("render", "--from", "structure", "--input", str(tmp_path / "structure.json"))
        assert proc.returncode == 2 and proc.stdout == ""
        error = json.loads(proc.stderr)
        assert error["code"] == "INVALID_INPUT" and "cannot read --input" in error["error"]

    @pytest.mark.parametrize("args", [
        ["--from", "coverage", "--input", "x.json"],
        ["--from", "structure", "--input", "x.json", "--ledger", "l.json"],
        ["--from", "structure", "--input", "x.json", "--heading"],
        ["--from", "structure"],
        ["--ledger", "l.json", "--input", "x.json"],
        ["--ledger", "l.json", "--served", "usage"],
        [],
    ], ids=["another-kind", "with-ledger", "with-heading", "no-input", "input-without-from", "served-without-from",
            "nothing"])
    def test_each_refused_mix_is_a_usage_error(self, args: list[str]):
        proc = run("render", *args)
        assert proc.returncode == 2 and proc.stdout == "", proc.stdout
        assert "usage: gap-ledger render" in proc.stderr and "error:" in proc.stderr

    def test_coherence_check_runs_the_naive_render_as_written(self, tmp_path: Path):
        """§6 runs the render with the same --served as its append; the format numbers the §2.5 rows on under it."""
        text = COHERENCE_STEP.read_text(encoding="utf-8")
        section = text[text.index("### 6. Write the Coherence Analysis Section"):text.index("### 7.")]
        [command] = [line.strip() for line in section.splitlines()
                     if line.strip().startswith("uv run {gapLedgerScript} render")]
        [append] = [line.strip() for line in section.splitlines()
                    if line.strip().startswith("uv run {gapLedgerScript} append") and "required-sections" in line]
        # the same scan files and the same --served as the append that records them
        assert command.split(" --input", 1)[1] == append.split(" --input", 1)[1]
        call = OPTIONAL_GROUP.sub(lambda m: " " + m.group(1), command)
        run_dir = _naive_scans(tmp_path)[0].parent
        proc = run_prose(call, {"{run_dir}": run_dir.as_posix(), "<family>": "usage"})
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout == GOLDEN_STRUCTURAL_FINDINGS
        formats = (REFS.parent / "assets" / "output-section-formats.md").read_text(encoding="utf-8")
        start = formats.index("**Mode:** Naive")
        naive = formats[start:formats.index("\n## Coherence Analysis", start)]
        # The whole row: §2.5's advice is an Info `observation`, so a High row would contradict the Gap Report (#1315).
        assert ("\n{the render output}\n{one row per coherence-naive.md §2.5 finding, numbered on from the render's "
                "last row, `structural` and `High`, or `observation` and `Info` for its advice: | {N} | {category} | "
                "{severity} | {its naive-coherence: text} | {its call's line} |}\n") in naive
        assert "**Structural Issues:** {the number of rows}" in naive
