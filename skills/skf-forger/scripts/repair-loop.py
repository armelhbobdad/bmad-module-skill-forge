# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""The stop rule of Ferris's repair loop: what comes after its test, and after its repair.

A chain that repairs what its Test Skill step found runs Update Skill, then
Test Skill again, at most MAX_REPAIRS times. Each test finds gaps the last one
missed, so a loop that runs until a test passes may never end. When this one
ends has one correct answer per state on disk, so it is worked out here, from
files scripts wrote. Only one phrase of a gap's text decides anything
(UNSETTLED). It reads files and writes none, and has no command line:
pipeline-journal.py loads it by path and writes what it returns.

The loop's state is the journal's `repair` object, new_loop() at the start:

  {"rounds": [{"test": "<run id>", "verdict": "FAIL", "package": "sha256:...",
               "open": ["export:search", "export:delete_data"],
               "person": {"export:delete_data": "no source settled it"},
               "todo": ["export:search"]}],
   "stop": null | "<reason>"}

One round per repair started. `open` holds the key of each blocking gap,
`person` each open key the loop does not edit, with why, and `todo` the rest,
which the repair gets. A key is `export:<name>`, or the gap's title without
its digits when it names no export: a GAP-nnn numbers one run only, so no two
tests are compared by it. Two gaps that name no export and whose titles differ
only in digits (`md4`, `md5`) count as one. Each key gets one edit per loop,
so one that is still open after its edit is in `person`. A round whose repair
nobody recorded has an empty `todo` (the journal dropped its step, or a resume
added it): it counts, and bars no key from the next repair.

A blocking gap is one skf-test-skill's hard-gate.py counted: Critical or High,
in the run's `test-findings-{run_id}.json` beside its report. The gate runs
before the `report` stage, so a gap that stage adds (a discovery test that
misrouted, High beside a PASS) blocked nothing and is not counted.

after_test and after_update each return (step, repair): the new `repair`, and

  {"next": "<below>", "reason": null | "<why the loop ended>",
   "gaps": ["GAP-003"], "keys": ["export:search"], "line": null | "<text>"}

  go-on          the chain goes on as planned
  repair         run Update Skill on `gaps` (their `keys`), then test again
  test           run Test Skill on the repaired package
  stop           the chain halts, and a person goes on by hand
  halt-as-today  the halt and the route a chain without a loop has

After a test, the first line that fits (as the verdict: a PASS goes on):

  the loop is over                             as the verdict
  neither PASS nor FAIL by the gate            halt-as-today  halted
  its findings cannot be read                  as the verdict unreadable
  PASS                                         go-on          converged
  FAIL with no blocking gap                    stop           score
  a stack skill, or no provenance map          halt-as-today  not-repairable
  nothing in `todo`                            stop           nothing-left
  MAX_REPAIRS repairs done                     stop           max-rounds
  the package cannot be read                   halt-as-today  unreadable
  otherwise                                    repair

After an update, the first line that fits:

  it halted                                    halt-as-today
  the loop is over, or had no round            go-on
  the package cannot be read                   stop           update-unreadable
  the package is what the last test read       stop           no-change
  an open key is in `person`                   stop           needs-person
  otherwise                                    test

The reason alone says the route (ROUTES), since the journal works its offer
out later, from the saved `repair`. After `halted`, `unreadable` and
`not-repairable` the chain has the halt and the route of a chain without a
loop. After `score`, `nothing-left`, `max-rounds`, `update-unreadable`,
`no-change` and `needs-person` it has the fix-by-hand offer, which the journal
makes. `converged` has none, and a PASS goes on whatever the reason. A
halted update leaves the loop open: a resume goes on with the same round.
After the second repair the journal makes the fix-by-hand offer for every
FAIL, so no resume repairs a third time. A loop that is over stays over: for a
later FAIL `after_test` answers halt-as-today, and the journal still makes its
offer from the saved reason. Only a resume starts or goes on with one
(new_loop, resumed).

`line` says why the loop ended (null for `halted`), or what a repair takes. It
names exports, holds no path, and never says the skill is right.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
from pathlib import Path

MAX_REPAIRS = 2
# The categories the loop edits. Update Skill routes more of them, but not all to text that exists.
REPAIRED = frozenset({"signature-mismatch", "fabricated-signature", "split-body-mismatch", "structural"})
GAP_ID = re.compile(r"GAP-\d{3,}", re.ASCII)  # it goes into Update Skill's flags, and so does the run id
RUN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*")
SEVERITIES = ("Critical", "High", "Medium", "Low", "Info")  # gap-ledger.py's
BLOCKING = frozenset({"Critical", "High"})
POST_GATE_STAGE = "report"  # gap-ledger.py's POST_GATE_STAGES
# How Test Skill says no source decides which side of a pair is right (coverage-check-branches.md). Update Skill
# would copy one side over the other, and the gap would close even when the wrong side won.
UNSETTLED = re.compile(r"no\s+source\s+settle", re.IGNORECASE)
EDITED = "still open after its one edit"
PACKAGE_FOLDERS = ("references", "scripts", "assets")
PROVENANCE_MAP = "provenance-map.json"
NAMES_SHOWN = 10
# Each reason a loop ends for, and the step it leaves unless the test passed.
ROUTES = {"converged": "go-on", "halted": "halt-as-today", "unreadable": "halt-as-today",
          "not-repairable": "halt-as-today", "score": "stop", "nothing-left": "stop", "max-rounds": "stop",
          "update-unreadable": "stop", "no-change": "stop", "needs-person": "stop"}


def new_loop() -> dict:
    return {"rounds": [], "stop": None}


def resumed(repair: dict, update: bool) -> dict:
    """The loop of a chain that goes on after it was over, with no person asked: its repairs still count, and so does
    what the journal keeps beside them, the newest test that dropped a repair (`replaced_by`) and the dropped tests.

    With `update` the resume repairs the skill first, which is one more. No test of the loop chose its gaps.
    """
    added = {"test": None, "verdict": "FAIL", "package": None, "open": [], "person": {}, "todo": []}
    kept = {key: value for key, value in repair.items() if key != "line"}
    return {**kept, "rounds": [*repair["rounds"], *([added] if update else [])], "stop": None}


def _read(path: Path) -> dict:
    """The JSON object in `path`, or {} when there is none to read."""
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return {}
    return value if isinstance(value, dict) else {}


def _text(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _is_record(record) -> bool:
    return (isinstance(record, dict) and all(_text(record.get(k)) for k in ("id", "category", "title", "remediation"))
            and GAP_ID.fullmatch(record["id"]) is not None and record.get("severity") in SEVERITIES
            and isinstance(record.get("export"), (str, type(None))))


def blocking_gaps(envelope) -> list[dict] | None:
    """The gaps the hard gate of this test counted, or None when its findings file does not say.

    The file must sit beside the published report of the envelope's own run: Update Skill repairs from that report,
    and a run that halted before it published has another. A file that is missing, cut off, of another run or of an
    unknown shape gives None, and so does one that contradicts the result: the gate blocked with no gap in it, or a
    gap in it that blocked nothing.
    """
    envelope = envelope if isinstance(envelope, dict) else {}
    run, name, report = (envelope.get(key) for key in ("run_id", "skill_name", "report_path"))
    if not (_text(report) and isinstance(run, str) and RUN_ID.fullmatch(run)
            and Path(report).name == f"test-report-{name}-{run}.md"):
        return None
    data = _read(Path(report).with_name(f"test-findings-{run}.json"))
    records = data.get("records")
    if (data.get("schema_version") != 1 or data.get("run_id") != run or not isinstance(records, list)
            or not all(map(_is_record, records)) or len({r["id"] for r in records}) != len(records)):
        return None
    gaps = [r for r in records if r["severity"] in BLOCKING and r.get("stage") != POST_GATE_STAGE]
    return gaps if bool(gaps) == (envelope.get("halt_reason") == "hard-gate-blocked") else None


def map_entries(forge_version: Path) -> list | None:
    """The `entries` of the version's provenance map (the skill's flat one, as Update Skill falls back to), or None."""
    maps = (forge_version / PROVENANCE_MAP, forge_version.parent / PROVENANCE_MAP)
    path = next(filter(os.path.isfile, maps), None)  # Path.is_file raises on a closed folder before Python 3.14
    entries = _read(path).get("entries") if path else None
    return entries if isinstance(entries, list) else None


def _fail(error: OSError):
    raise error


def _bytes(path: Path) -> bytes:
    """The file's bytes: none for a link to a folder or to a missing file."""
    try:
        mode = path.stat().st_mode
    except FileNotFoundError:
        mode = 0
    if stat.S_ISREG(mode):
        return path.read_bytes()
    if os.path.islink(path):
        return b""
    raise OSError(f"no file to read: {path}")


def package_hash(package: Path, entries: list | None) -> str | None:
    """One SHA-256 over what a repair can change of what Test Skill reads, or None when part of it cannot be read.

    In it: the path and the bytes of SKILL.md and of each file under references/, scripts/ and assets/, and the
    `entries` of the provenance map, as values in their order. A repair can close a gap by the map alone.
    Not in it: metadata.json, where every update writes a date, context-snippet.md, the map's other fields, empty
    folders, file modes and times.

    Paths are written with `/` and sorted, so the same bytes give the same hash on Windows and Linux. Bytes are taken
    as they are: a checkout that turns line ends into CRLF between the two reads is a changed package, and costs one
    test. A link to a file counts by the file's bytes, one to a folder or to a missing file by its name alone, so an
    edit behind a linked folder is not seen. A link at references/, scripts/ or assets/ itself is followed. When that
    one leads nowhere, or a file or a folder cannot be opened, the answer is None, never a hash without it.
    """
    if entries is None:
        return None
    try:
        files = {"SKILL.md": (package / "SKILL.md").read_bytes()}
        for top in PACKAGE_FOLDERS:
            if not os.path.lexists(package / top):
                continue
            for folder, subfolders, names in os.walk(package / top, onerror=_fail):
                links = [name for name in subfolders if os.path.islink(os.path.join(folder, name))]
                for path in (Path(folder, name) for name in names + links):
                    files[path.relative_to(package).as_posix()] = _bytes(path)
    except (OSError, ValueError):  # ValueError: a NUL in the version
        return None
    files[PROVENANCE_MAP] = json.dumps(entries, sort_keys=True).encode()
    digest = hashlib.sha256()
    for name in sorted(files):
        digest.update(name.encode("utf-8", "surrogatepass") + b"\0" + hashlib.sha256(files[name]).digest())
    return f"sha256:{digest.hexdigest()}"


def _version_hash(skill: str, version: str, forge_data_folder, skills_output_folder) -> str | None:
    """package_hash of one version of the skill, by the name of its folder."""
    return package_hash(Path(skills_output_folder) / skill / version / skill,
                        map_entries(Path(forge_data_folder) / skill / version))


def tested_hash(skill: str, test: str, forge_data_folder, skills_output_folder) -> str | None:
    """package_hash, as the files are now, of the package the run `test` tested, or None when it cannot be read.

    The version is the one whose folder holds the report of that run: another one may be active by now.
    """
    report = f"test-report-{skill}-{test}.md"
    try:
        versions = [folder.name for folder in (Path(forge_data_folder) / skill).iterdir()
                    if os.path.isfile(folder / report)]
    except OSError:
        return None
    return _version_hash(skill, versions[0], forge_data_folder, skills_output_folder) if versions else None


def gap_key(gap: dict) -> str:
    """What names a gap in two tests: its export, else its title without digits."""
    if _text(gap.get("export")):
        return "export:" + " ".join(gap["export"].split())
    return " ".join(re.sub(r"\d+", "", gap["title"]).split())


def for_person(gap: dict, entries: list) -> str | None:
    """Why the loop leaves this gap to a person, or None when it may edit it."""
    if gap["category"] not in REPAIRED:
        return "the loop repairs no gap of its kind"
    if UNSETTLED.search(gap["remediation"]):
        return "no source settled it"
    # A method's form, `{owner}.{member}`, which no map entry names: Update Skill routes none (skf-parse-gaps.py's
    # method_form).
    export = (gap.get("export") or "").strip()
    owner, _, member = export.rpartition(".")
    if gap["category"] == "signature-mismatch" and owner and member:
        named = [e.get(k) for e in entries if isinstance(e, dict) for k in ("export_name", "reexported_as")]
        if export not in [n.strip() for n in named if isinstance(n, str)]:
            return "a method's signature"
    return None


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" + ("" if number == 1 else "s")


def _names(keys: list) -> str:
    """The exports `keys` name. One that could be read as a path, or names no export, is not shown."""
    shown = [k.removeprefix("export:") for k in keys if k.startswith("export:") and not re.search(r"[/\\]", k)]
    if not shown:
        return "unnamed gaps"  # no number: gaps can share a key
    shown = shown[:NAMES_SHOWN]
    left = len(keys) - len(shown)
    return ", ".join(shown) + (f" and {left} more" if left else "")


def _whose(todo: list, person: dict, known: bool = True) -> str:
    """Each open key, under what stands in its way. Not `known`: a round does not say which keys its repair edited."""
    reasons = {why: [k for k in person if person[k] == why] for why in person.values()}
    edited = reasons.pop(EDITED, [])
    parts = [f"open{' and never edited' if known else ', with no edit recorded'}: {_names(todo)}"] if todo else []
    parts += [f"{EDITED}: {_names(edited)}"] if edited else []
    if reasons:
        parts.append("for a person: " + ", ".join(f"{_names(keys)} ({why})" for why, keys in reasons.items()))
    return "; ".join(parts)


def _step(next_step: str, reason: str | None = None, line: str | None = None, gaps=(), keys=()) -> dict:
    return {"next": next_step, "reason": reason, "gaps": list(gaps), "keys": list(keys), "line": line}


def _end(repair: dict, reason: str, text: str | None = None) -> tuple[dict, dict]:
    """The loop is over. `text` follows the reason and the number of repairs in the line."""
    word = "converged" if reason == "converged" else f"stopped {reason}"
    line = text and f"repair: {word} after {_count(len(repair['rounds']), 'repair')}{text}"
    return _step(ROUTES[reason], reason, line), {**repair, "stop": reason}


def _unreadable(repair: dict, reason: str, what: str, passed: bool = False) -> tuple[dict, dict]:
    step = _step("go-on" if passed else ROUTES[reason], reason, f"repair: stopped, the {what} could not be read")
    return step, {**repair, "stop": reason}


def after_test(repair: dict, envelope: dict | None, decision: dict, skills_output_folder) -> tuple[dict, dict]:
    """The step after a Test Skill run, from its envelope and the decision pipeline-gate.py made on it."""
    passed = decision["decision"] == "continue"
    if repair["stop"] is not None:
        return _step("go-on" if passed else "halt-as-today"), repair
    if not passed and decision["reason"] != "FAIL":
        return _end(repair, "halted")
    gaps = blocking_gaps(envelope)
    if gaps is None:
        return _unreadable(repair, "unreadable", "findings of this test", passed)
    rounds = repair["rounds"]
    if passed:
        return _end(repair, "converged", "; claims were not judged, so only gaps were repaired" if rounds else
                    ": the test found no blocking gap; claims were not judged")
    if not gaps:
        score, threshold = envelope.get("score"), envelope.get("threshold")
        under = all(isinstance(n, (int, float)) for n in (score, threshold)) and score < threshold
        return _end(repair, "score", f": {score} is under {threshold} and no blocking gap says what to change"
                    if under else ": the test failed and no blocking gap says what to change")

    forge_version = Path(envelope["report_path"]).parent
    name = envelope["skill_name"]
    package = Path(skills_output_folder) / name / forge_version.name / name
    entries = map_entries(forge_version)
    keys = list(dict.fromkeys(map(gap_key, gaps)))
    stack = _read(package / "metadata.json").get("skill_type") == "stack"
    if stack or entries is None:
        why = "repairs no stack skill" if stack else "can read no provenance map of this version"
        return _end(repair, "not-repairable", f": Update Skill {why}; open: {_names(keys)}")
    edited = {key for done in rounds for key in done["todo"]}
    person: dict[str, str] = {}
    for gap in gaps:
        key = gap_key(gap)
        why = EDITED if key in edited else for_person(gap, entries)
        if why:
            person.setdefault(key, why)
    todo = [key for key in keys if key not in person]
    if not todo or len(rounds) >= MAX_REPAIRS:
        known = all(done["todo"] for done in rounds)
        return _end(repair, "max-rounds" if todo else "nothing-left", f": {_whose(todo, person, known)}")
    digest = package_hash(package, entries)
    if digest is None:
        return _unreadable(repair, "unreadable", "package of this test")
    ids = [gap["id"] for gap in gaps if gap_key(gap) in todo]
    left = len(gaps) - len(ids)
    line = f"Repair {len(rounds) + 1} of at most {MAX_REPAIRS}: {_count(len(gaps), 'blocking gap')}. Update Skill " \
           f"takes {len(ids)}" + (f"; {left} {'is' if left == 1 else 'are'} for a person." if left else ".")
    this = {"test": envelope["run_id"], "verdict": "FAIL", "package": digest, "open": keys, "person": person,
            "todo": todo}
    return _step("repair", line=line, gaps=ids, keys=todo), {**repair, "rounds": [*rounds, this]}


def after_update(repair: dict, envelope: dict | None, status: str, forge_data_folder,
                 skills_output_folder) -> tuple[dict, dict]:
    """The step after an Update Skill run, from its envelope and the status the journal records for it."""
    if status != "completed":
        return _step("halt-as-today"), repair
    if repair["stop"] is not None or not repair["rounds"]:
        return _step("go-on"), repair
    last = repair["rounds"][-1]
    update = envelope.get("skf_update") if isinstance(envelope, dict) else None
    name, version = (update.get(k) if isinstance(update, dict) else None for k in ("skill_name", "version"))
    digest = None
    if _text(name) and _text(version):
        # the folder's name leaves the build metadata out (knowledge/version-paths.md)
        digest = _version_hash(name, version.partition("+")[0], forge_data_folder, skills_output_folder)
    if digest is None:
        return _unreadable(repair, "update-unreadable", "package after the update")
    if digest == last["package"]:
        return _end(repair, "no-change", f": Update Skill changed nothing; open: {_names(last['open'])}")
    if last["person"]:
        return _end(repair, "needs-person", f": {_whose([], last['person'])}; the edited text is not tested yet")
    return _step("test"), repair
