#!/usr/bin/env python3
"""Pins and fixtures: audit-skill reads a newer upstream ref from a private
tree, asks the remote once, and prints every envelope through the emitter.

#588 (audit part): step 1 §5b asks skf-check-workspace-drift.py `upstream`
whether the remote moved, in one call, and when it moved, the [C] choice of
references/upstream-checkout.md, which init.md loads then, reads the upstream
ref with skf-source-tree.py `resolve` into a tree of the run's own: no lock,
no hygiene pass, no dirty-worktree sub-gate, no `dirty_worktree_choice` or
`force`, and [C] is the headless default because nothing on disk changes.
The result carries `upstream_moved` and `upstream_ref`, `next_workflow` is
update-skill when upstream moved, and the forger's AS to US handoff follows
it. A real `--depth 1 --branch <tag>` clone of a scratch upstream reads
`unchanged`, then `moved` after a release, and the [C] tree holds the new
commit while the clone stays where it was.

#593 (audit part): every HARD HALT names a halt_reason the new
skf-audit-result-envelope.v1.json lists, with the emitter command in the
stage that halts; the exit-code table and the envelope live in
references/headless-contract.md, which keeps SKILL.md within its token
budget; the choice gates record their decisions in the run sink under the
gate names the schema lists, the upstream-drift one once its choice has
run; warnings are recorded by code, never free text a quote can break;
step 6's payload emits a valid envelope and the result files.

#594, #596 and #599 (audit part): On Activation checks `uv` and the helpers
the stages share, halting `helper-missing` before the first prompt, so the
stages keep no fallback for them; `no-baseline` joins the exit-3 reasons;
the Gates row lists only the gates the stages run; customize.toml drops
`severity_rules_path` and says what its template and hook settings do.

#599 and #600 (audit part, BMad Builder architecture-5): the upstream-moved
gate lives in upstream-checkout.md, loaded only when upstream moved, so the
init.md every audit loads no longer carries it. It is no nextStepFile stage:
it binds the audit-ref values and goes back to init.md §6 under
resumeStepFile, and every citation of its [C] outside SKILL.md names it.
#593 (audit part, BMad Builder determinism-3): report.md's payload holds one
placeholder per value, never a quoted `a | b` a literal fill would emit.
#1130: build-result-context.py builds that payload and works out
next_workflow, so report.md types no payload and states no route rule, and
the envelope tests here build the payload with the script
(test-skf-audit-result-context.py tests it).

Every slicer asserts its markers, so a renamed heading fails instead of
passing vacuously.
"""

from __future__ import annotations

import importlib.util
import json
import re
import shlex
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
import yaml
from jsonschema import Draft202012Validator

REPO = Path(__file__).resolve().parent.parent
SRC = REPO / "skills"
AUDIT = SRC / "skf-audit-skill"
REFS = AUDIT / "references"
SKILL = AUDIT / "SKILL.md"
HEADLESS = REFS / "headless-contract.md"
INIT = REFS / "init.md"
RE_INDEX = REFS / "re-index.md"
STRUCTURAL = REFS / "structural-diff.md"
SEVERITY = REFS / "severity-classify.md"
COMPOSE = REFS / "constituent-freshness.md"
DOC_DRIFT = REFS / "doc-drift.md"
STACK_CITATIONS = REFS / "stack-citations.md"
CHECKOUT = REFS / "upstream-checkout.md"
REPORT = REFS / "report.md"
SCRIPTS = SRC / "bmod-skf" / "scripts"
SCHEMA = SCRIPTS / "schemas" / "skf-audit-result-envelope.v1.json"
EMITTER = SCRIPTS / "skf-emit-result-envelope.py"
DRIFT = SCRIPTS / "skf-check-workspace-drift.py"
TREE = SCRIPTS / "skf-source-tree.py"
CONTRACTS = SRC / "bmod-skf" / "scripts" / "shared" / "references" / "pipeline-contracts.md"
PIPELINE_MODE = SRC / "skf-forger" / "references" / "pipeline-mode.md"
RESULT_CONTEXT = AUDIT / "scripts" / "build-result-context.py"
URL = "https://github.com/acme/lib"

HALT_STAGES = [INIT, CHECKOUT, RE_INDEX, STRUCTURAL, COMPOSE, SEVERITY, DOC_DRIFT, REPORT]
HALT_IDS = [p.stem for p in HALT_STAGES]
EMIT_HALT = ('uv run {emitEnvelopeHelper} emit-halt --workflow skf-audit-skill --run-dir "{run_dir}" '
             '--target stderr < "{run_dir}/halt.json"')


def _read(path: Path) -> str:
    assert path.is_file(), f"missing file: {path}"
    return path.read_text(encoding="utf-8")


def _slice(text: str, start: str, end: str) -> str:
    assert text.count(start) == 1, f"start marker not found exactly once: {start!r}"
    i = text.index(start)
    j = text.find(end, i + len(start))
    assert j != -1, f"end marker {end!r} not found after {start!r}"
    return text[i:j]


def _flow(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def _schema() -> dict:
    return json.loads(_read(SCHEMA))


def _settings() -> dict:
    return _schema()["$defs"]["skf-envelope"]["const"]


def _fenced(text: str, needle: str) -> str:
    lines = [line.strip() for block in re.findall(r"^[ \t]*```[a-z]*\n(.*?)^[ \t]*```", text, re.M | re.S)
             for line in block.splitlines() if needle in line]
    assert len(lines) == 1, f"expected one fenced line holding {needle!r}, found {lines}"
    return lines[0]


def _frontmatter(path: Path) -> dict:
    text = _read(path)
    assert text.startswith("---\n"), f"no frontmatter in {path.name}"
    return yaml.safe_load(text[4:text.index("\n---\n", 4)])


def _upstream() -> str:
    return _slice(_read(INIT), "### 5b. Detect Upstream Drift", "### 6. Create Drift Report")


def _checkout() -> str:
    """The upstream-moved gate, which step 1 §5b loads only when upstream moved."""
    return _slice(_read(CHECKOUT), "## MANDATORY SEQUENCE", "### 3. Go Back to Step 1")


# --------------------------------------------------------------------------
# #588: one upstream call, a private tree, no lock and no sub-gate
# --------------------------------------------------------------------------


def _upstream_call(package: Path, provenance_map: dict, metadata: dict | None = None) -> tuple[str, dict[str, str]]:
    """§5b's command, on the two files it names; without `metadata` it leaves the optional flag out."""
    package.mkdir(exist_ok=True)
    (package / "provenance-map.json").write_bytes(json.dumps(provenance_map).encode("utf-8"))
    if metadata is not None:
        (package / "metadata.json").write_bytes(json.dumps(metadata).encode("utf-8"))
    line = _fenced(_upstream(), "{checkWorkspaceDriftHelper}")
    return (re.sub(r" \[(--metadata [^\]]*)\]", r" \1" if metadata is not None else "", line),
            {"{provenanceMap}": str(package / "provenance-map.json"), "{resolved_skill_package}": str(package)})


def test_the_upstream_check_is_one_helper_call():
    section = _upstream()
    assert _fenced(section, "{checkWorkspaceDriftHelper}") == (
        'uv run {checkWorkspaceDriftHelper} upstream --source-root "{source_root}" '
        '--provenance-map "{provenanceMap}" [--metadata "{resolved_skill_package}/metadata.json"]')
    init = _read(INIT)
    for by_hand in ("fetch --tags", "rev-parse origin/HEAD", "origin/main", "for-each-ref", "semver-equals",
                    "git -C {source_root}"):
        assert by_hand not in init, by_hand
    flow = _flow(section)
    for status in ("**`unchanged`**", "**`skipped`**", "**`fetch-failed`**", "**`moved`**"):
        assert status in flow, status
    assert "Never compare refs by hand" in flow


def test_c_reads_the_upstream_ref_into_a_private_tree():
    section = _checkout()
    resolve = _fenced(section, "{sourceTreeHelper} resolve")
    assert resolve == ('uv run {sourceTreeHelper} resolve --metadata "{resolved_skill_package}/metadata.json" --source-root '
                       '"{source_root}" --target-ref=\'{upstream_ref}\' --timeout "{tree_timeout}"')
    assert "--update-clone" not in resolve
    flow = _flow(section)
    # #1133: the Rules hold what the call leaves alone; the call itself passes no --update-clone (above)
    rules = _flow(_slice(_read(CHECKOUT), "## Rules", "## MANDATORY SEQUENCE"))
    assert ("Read the upstream ref into a private tree only: SKF's clone at `{source_root}` keeps the commit it "
            "holds, and this step takes no lock") in rules
    assert "bind `{source_tree}` ← `tree` and `{source_root}` ← `{source_tree}`" in flow
    # report.md, its version note and its test key on this value (#597's W3 pins).
    assert 'Set `audit_ref = {upstream_ref}`, `audit_ref_source = "checkout-latest"`' in flow
    assert "continue as **[S]**" in flow and "upstream_tree_unavailable" in flow


@pytest.mark.parametrize("path", sorted(REFS.glob("*.md")) + [SKILL], ids=lambda p: p.name)
def test_no_step_moves_the_shared_clone_or_holds_a_lock(path):
    text = _read(path)
    for gone in (".skf-workspace.lock", "flock", "cccGitHygiene", "git stash", "checkout --force",
                 "git checkout", "dirty_worktree_choice", "Dirty-Worktree", "dirty-worktree", "force=true",
                 "pre_checkout_stash_ref", "pre_checkout_force_discard", "Hold the lock"):
        assert gone not in text, (path.name, gone)


def test_c_is_the_headless_default_and_the_inputs_lose_the_consent_flags():
    flow = _flow(_checkout())
    assert "Unset or `C` runs **[C]**, the default: it reads a private tree and changes nothing on disk" in flow
    skill = _read(SKILL)
    inputs = _slice(skill, "| **Inputs** |", "\n")
    assert "`upstream_drift_choice` [optional: C / S / X" in inputs and "C, auditing the upstream ref" in inputs
    assert "`force`" not in inputs
    gates = _slice(skill, "| **Gates** |", "\n")
    assert gates.strip() == ("| **Gates** | step 1: Manifest-vs-Symlink Gate [N/M/X] (only when the `active` link's "
                             "version has no provenance map and the manifest's has one) · Upstream-Drift Gate [C/S/X] "
                             "(references/upstream-checkout.md, only when upstream moved) · Baseline Confirm Gate "
                             "[C/X] (only on a doubt: the forge tier is below the compile tier, or the provenance map "
                             "is more than 90 days old) |")


def test_every_halt_after_the_tree_closes_it():
    rules = _flow(_slice(_read(SKILL), "## Workflow Rules", "## Stages"))
    assert ("every HALT after it first runs `uv run {sourceTreeHelper} close --tree \"{source_tree}\"` from "
            "`{project-root}`") in rules
    assert "every later step reads the source there, never at the recorded `source_path`" in rules
    assert ("Once step 1 §5 (the skill's own commit) or the [C] of `references/upstream-checkout.md` (the upstream ref) "
            "has bound `{source_tree}`, a private tree") in rules
    for path in (INIT, RE_INDEX, STRUCTURAL, SEVERITY, REPORT):
        envelope = _flow(_slice(_read(path), "**Halt envelope.**", "```bash"))
        assert 'first run `uv run {sourceTreeHelper} close --tree "{source_tree}"`' in envelope, path.name
        # each stage binds the helper itself, so a compacted session still resolves it
        assert "with `{sourceTreeHelper}` read from the frontmatter when it is not bound" in envelope, path.name
        assert _frontmatter(path)["sourceTreeHelper"] == "{project-root}/_bmad/skf/scripts/skf-source-tree.py", \
            path.name
    contract = _flow(_slice(_read(REPORT), "**Remove the private source tree first.**", "The shared emitter"))
    assert 'run `uv run {sourceTreeHelper} close --tree "{source_tree}"`' in contract
    assert "source_tree_not_removed" in contract


def test_the_upstream_gate_is_loaded_only_when_upstream_moved():
    """BMad Builder architecture-5: init.md loads on every audit, the gate
    only when upstream moved. init.md keeps the one upstream call (the
    helper-call contract unpacks it there) and loads the gate under its own
    key; the gate goes back to §6 under resumeStepFile, never nextStepFile,
    which would read as a stage that starts init.md again at §1."""
    assert _frontmatter(INIT)["upstreamCheckoutFile"] == CHECKOUT.name
    checkout = _frontmatter(CHECKOUT)
    assert "nextStepFile" not in checkout and checkout["resumeStepFile"] == INIT.name
    assert checkout["sourceTreeHelper"] == "{project-root}/_bmad/skf/scripts/skf-source-tree.py"
    init = _read(INIT)
    for moved in ("**User gate: upstream moved.**", "**Gate handling:**", "--target-ref='{upstream_ref}'",
                  "upstream_drift_choice", "**Select:** [C] / [S] / [X]"):
        assert moved not in init, moved
        assert moved in _read(CHECKOUT), moved
    flow = _flow(_upstream())
    assert ("- **`moved`**: set `upstream_fetch = \"ok\"`, `upstream_moved = true` and `upstream_ref` ← "
            "`upstream_ref`") in flow
    assert ("Then load, read the full file and execute `{upstreamCheckoutFile}`: its gate decides whether this run "
            "reads `{upstream_ref}` from a private tree or stays on the baseline") in flow
    back = _flow(_read(CHECKOUT).split("### 3. Go Back to Step 1", 1)[1])
    assert ("load and read the full file `{resumeStepFile}`, and continue it at §5b's **Record for report**, then "
            "§6 (Create Drift Report): do not run its §1 to §5b again") in back
    assert "communication_language" not in _read(CHECKOUT)
    halt = _flow(_slice(_read(CHECKOUT), "**Halt envelope.**", "```bash"))
    assert 'It exits 6 with `halt_reason: "user-cancelled"` at phase `init:upstream-drift`' in halt


@pytest.mark.parametrize("path", sorted(REFS.glob("*.md")) + [AUDIT / "assets" / "drift-report-template.md"],
                         ids=lambda p: p.name)
def test_every_citation_of_the_c_names_the_checkout(path):
    """Outside SKILL.md, nothing cites step 1 §5b for the [C] choice or the
    gate: they live in upstream-checkout.md."""
    text = _read(path)
    for gone in ("§5b's [C]", "§5b upstream-drift gate", "§5b audited a newer", "step 1 §5b's private tree"):
        assert gone not in text, (path.name, gone)


def test_each_halt_names_the_file_that_reads_the_tree():
    for path in (INIT, RE_INDEX, STRUCTURAL, SEVERITY, REPORT):
        envelope = _flow(_slice(_read(path), "**Halt envelope.**", "```bash"))
        own = "§5" if path is INIT else "step 1 §5"
        assert f"When `{{source_tree}}` is set ({own}, or the [C] of `upstream-checkout.md`)" in envelope, path.name
    assert "(step 1 §5 or the [C] of `upstream-checkout.md` read the source there)" in _read(REPORT)
    assert "is the private tree step 1 §5 or the [C] of `upstream-checkout.md` read, which has no ccc index" in _flow(
        _read(STRUCTURAL))
    row = _slice(_read(HEADLESS), "| 6    | user-cancelled", "\n")
    assert "step 1's upstream-drift gate `[X]` (`upstream-checkout.md`)" in row


def test_a_private_tree_has_no_ccc_index_so_relocations_use_git_grep():
    """#1131: the candidates helper searches with ccc only when §1b passes
    --ccc, which it leaves out for the private tree, so `git grep` runs there."""
    section = _slice(_read(STRUCTURAL), "### 1b.", "### 4b.")
    relocate = _flow(section)
    assert 'When `{source_tree}` is set' in relocate
    assert "Add `--ccc` unless `{source_tree}` is set" in relocate
    assert "the helper lists the files that hold a name as a word with one `git grep` there" in relocate
    command = _fenced(section, "relocation-candidates --diff")
    assert "--ccc" not in command and '--source-root "{source_root}"' in command
    assert "git -C" not in relocate and "ccc search --limit" not in relocate


# --------------------------------------------------------------------------
# #588: upstream_moved, upstream_ref and the route to update-skill
# --------------------------------------------------------------------------


def test_the_result_carries_the_upstream_signal():
    props = _schema()["properties"]
    assert props["upstream_moved"]["type"] == ["boolean", "null"]
    assert props["upstream_ref"]["type"] == ["string", "null"]
    assert {"upstream_moved", "upstream_ref"} <= set(_schema()["required"])
    contract = _flow(_read(HEADLESS)[_read(HEADLESS).index("## Result Contract (Headless)"):])
    assert ("`next_workflow` is the route step 6's `scripts/build-result-context.py` works out, as the schema "
            "describes the field") in contract
    # #1130: the script states the route rule once, and the schema's description says the same.
    module_spec = importlib.util.spec_from_file_location("skf_audit_result_context_for_envelope", RESULT_CONTEXT)
    result_context = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(result_context)
    clean = {"CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0}
    assert result_context.next_workflow(clean, True) == "update-skill"
    assert result_context.next_workflow(clean, None) is None
    described = props["next_workflow"]["description"]
    assert "a CRITICAL or HIGH finding" in described and "upstream_moved is true" in described
    report = _flow(_read(REPORT))
    assert "Set `nextWorkflow` to `{next_workflow}`, the route §1b bound (empty when it is null)" in report
    assert "Skill is current with source code" not in report
    assert "{IF the frontmatter's `upstream_moved` is true:}" in report
    assert "Run `[US] Update Skill` with `--target-ref {upstream_ref}`" in report


def test_the_forger_hands_upstream_ref_to_us():
    contracts = _flow(_read(CONTRACTS))
    assert ("| AS | US | skill name + drift severity + route + upstream ref | The forger's gate reads the drift "
            "severity (`drift_score`) and the route (`next_workflow`)") in contracts
    # The Data Flow row names where the ref travels: the gate's `handoff`, then the journal, then US.
    assert ("AS then hands on its `upstream_ref`: the gate prints it as `handoff.target_ref`, "
            "`pipeline-journal.py step --envelope` records it, and US takes it as `--target-ref`") in contracts
    mode = _flow(_read(PIPELINE_MODE))
    # The gate carries the ref in its `handoff` and the journal records it: no --set copies it by hand.
    assert "`target_ref=<upstream_ref>`" not in mode
    assert ("AS's `target_ref` is the gate's: when upstream moved, the gate names it in its `handoff`, and "
            "`step --envelope` records it.") in mode
    assert "goes to US as `--target-ref <target_ref>`" in mode


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                          check=True).stdout.strip()


@pytest.fixture
def upstream(tmp_path, monkeypatch):
    """A scratch upstream served as https://github.com/acme/lib, SKF's
    `--depth 1 --branch v1.0.0` clone of it, and the prose's commands."""
    if shutil.which("git") is None:
        pytest.skip("no git")
    work, bare = tmp_path / "work", tmp_path / "up.git"
    work.mkdir()
    _git(work, "init", "-q", "-b", "main")
    _git(work, "config", "user.email", "t@example.com")
    _git(work, "config", "user.name", "t")
    (work / "lib.py").write_bytes(b"def a():\n    pass\n")
    _git(work, "add", "lib.py")
    _git(work, "commit", "-q", "-m", "v1")
    _git(work, "tag", "v1.0.0")
    _git(tmp_path, "clone", "-q", "--bare", str(work), str(bare))
    config = tmp_path / "gitconfig"
    config.write_bytes(f'[url "{bare.as_uri()}"]\n\tinsteadOf = {URL}\n'.encode("utf-8"))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    ws, tmp = tmp_path / "ws", tmp_path / "t"
    tmp.mkdir()
    monkeypatch.setenv("SKF_WORKSPACE", str(ws))
    for var in ("TMPDIR", "TEMP", "TMP"):
        monkeypatch.setenv(var, str(tmp))
    clone = ws / "repos" / "github.com" / "acme" / "lib"
    clone.parent.mkdir(parents=True)
    _git(clone.parent, "clone", "-q", "--depth", "1", "--branch", "v1.0.0", URL, str(clone))

    def release(tag: str) -> str:
        (work / "lib.py").write_bytes(b"def a():\n    pass\n\n\ndef b():\n    pass\n")
        _git(work, "commit", "-q", "-am", tag)
        _git(work, "tag", tag)
        _git(work, "push", "-q", str(bare), "main", f"refs/tags/{tag}")
        return _git(work, "rev-parse", "HEAD")

    def run(line: str, values: dict[str, str], code: int = 0) -> dict:
        words = shlex.split(line)
        assert words[:2] == ["uv", "run"]
        script = {"{checkWorkspaceDriftHelper}": DRIFT, "{sourceTreeHelper}": TREE}[words[2]]
        args = []
        for word in words[3:]:
            for name, value in values.items():
                word = word.replace(name, value)
            assert "{" not in word, word
            args.append(word)
        proc = subprocess.run([sys.executable, str(script), *args], capture_output=True, text=True,
                              encoding="utf-8", timeout=180, check=False, cwd=str(tmp_path),
                              stdin=subprocess.DEVNULL)
        assert proc.returncode == code, proc.stdout + proc.stderr
        return json.loads(proc.stdout)

    baseline = _git(clone, "rev-parse", "HEAD")
    values = {"{source_root}": str(clone), "{tree_timeout}": "100"}
    return clone, baseline, release, run, values


def test_a_tag_pinned_clone_reads_unchanged_then_moved_and_c_leaves_it_alone(upstream, tmp_path):
    """The #588 acceptance fixture: a `--depth 1 --branch <tag>` clone has no
    origin/HEAD, which made the prose read every audit as moved."""
    clone, baseline, release, run, values = upstream
    # the map records no commit, as an older one: the helper then takes metadata.json's
    check, files = _upstream_call(tmp_path / "pkg", {"source_commit": None, "source_ref": "v1.0.0"},
                                  {"source_commit": baseline, "source_ref": "v1.0.0", "source_repo": URL})
    values.update(files)
    result = run(check, values)
    assert (result["status"], result["upstream_ref"]) == ("unchanged", None)
    new = release("v1.1.0")
    result = run(check, values)
    assert (result["status"], result["upstream_ref"], result["upstream_commit"]) == ("moved", "v1.1.0", new)
    values["{upstream_ref}"] = result["upstream_ref"]
    tree = run(_fenced(_checkout(), "{sourceTreeHelper} resolve"), values)
    assert (tree["status"], tree["tag_resolution"]["status"], tree["source_commit"]) == ("ready", "target-ref", new)
    assert b"def b():" in (Path(tree["tree"]) / "lib.py").read_bytes()
    # Nothing moved the shared clone.
    assert _git(clone, "rev-parse", "HEAD") == baseline
    assert _git(clone, "status", "--porcelain") == ""
    closed = run('uv run {sourceTreeHelper} close --tree "{source_tree}"', {"{source_tree}": tree["tree"]})
    assert closed["status"] == "removed" and not Path(tree["tree"]).exists()


# --------------------------------------------------------------------------
# The baseline commit, when the recorded source is not at it
# --------------------------------------------------------------------------


def _baseline() -> str:
    """Step 1 §5's paragraph on the baseline commit, up to its Validate."""
    return _slice(_slice(_read(INIT), "### 5. Resolve Source Path", "### 5b. "), "**The baseline commit.**", "**Validate:**")


def _baseline_calls(package: Path, root: str, commit: str | None, ref: str | None,
                    metadata: dict | None = None) -> tuple[list[str], dict[str, str]]:
    """The three commands of that paragraph, for a skill of `commit` whose source root is `root`. The last keeps its
    bracketed option only for a folder, as the step says. `metadata` replaces values metadata.json holds."""
    record = {"source_commit": commit, "source_ref": ref, "source_repo": URL, "source_root": root}
    _line, values = _upstream_call(package, record, record | (metadata or {}))
    calls = [_fenced(_baseline(), call) for call in ("{checkWorkspaceDriftHelper}", "{sourceTreeHelper} classify",
                                                     "{sourceTreeHelper} resolve")]
    calls[2] = re.sub(r" \[(--source-root [^\]]*)\]", r" \1" if Path(root).is_dir() else "", calls[2])
    return calls, values | {"{source_root}": root, "{baseline_sha}": commit or "", "{tree_timeout}": "100",
                            "{baseline_record}": values["{provenanceMap}"]}


def _asked_through(run, values: dict[str, str], root: str) -> dict:
    """§5b's call for that skill, with `root` as the source root."""
    line = _fenced(_upstream(), "{checkWorkspaceDriftHelper}")
    return run(re.sub(r" \[(--metadata [^\]]*)\]", r" \1", line), values | {"{source_root}": root})


def test_a_moved_clone_is_replaced_by_a_tree_of_the_skills_commit(upstream, tmp_path):
    """Another skill of the repository left SKF's clone at v1.0.0, and this one was built from v1.1.0. The upstream check
    says `unchanged` and nothing else, so the audit took b(), which the clone lacks, for a removed export."""
    clone, old, release, run, _values = upstream
    commit = release("v1.1.0")
    (check, classify, resolve), values = _baseline_calls(tmp_path / "pkg", str(clone), commit, "v1.1.0")
    asked = _asked_through(run, values, str(clone))
    assert (asked["status"], asked["audit_commit"], asked["warnings"]) == ("unchanged", commit, [])
    found = run(check, values)
    assert (found["status"], found["head_sha"], found["head_short_sha"]) == ("overridden", old, old[:7])
    assert run(classify, values)["usable"] is True
    read = run(resolve, values)
    assert (read["status"], read["source_commit"], read["warnings"]) == ("ready", commit, [])
    assert b"def b():" in (Path(read["tree"]) / "lib.py").read_bytes()
    assert (_git(clone, "rev-parse", "HEAD"), _git(clone, "status", "--porcelain")) == (old, "")
    assert run('uv run {sourceTreeHelper} close --tree "{source_tree}"', {"{source_tree}": read["tree"]})["status"] == "removed"


def test_a_skill_that_records_no_ref_is_read_at_its_commit(upstream, tmp_path):
    """A skill made before SKF recorded source_ref: the commit is enough, and classify tells SKF's clone from a folder
    of the user's own."""
    clone, _old, release, run, _values = upstream
    commit = release("v1.1.0")
    calls, values = _baseline_calls(tmp_path / "pkg", str(clone), commit, None)
    assert [run(calls[0], values)["status"], run(calls[1], values)["usable"]] == ["overridden", True]
    assert run(calls[2], values)["source_commit"] == commit


@pytest.mark.parametrize("held", ["nothing", "another commit"])
def test_the_folder_is_compared_with_the_commit_of_the_map(upstream, tmp_path, held):
    """The baseline is the map's commit. A metadata.json that lacks it, or holds another, left a moved clone unseen."""
    clone, old, release, run, _values = upstream
    commit = release("v1.1.0")
    calls, values = _baseline_calls(tmp_path / "pkg", str(clone), commit, "v1.1.0",
                                    {"source_commit": None if held == "nothing" else old})
    assert run(calls[0], values)["status"] == "overridden"
    by_metadata = values | {"{baseline_record}": str(tmp_path / "pkg" / "metadata.json")}
    assert run(calls[0], by_metadata)["status"] == ("skipped" if held == "nothing" else "ok")
    assert ("bind `{baseline_record}` to the file that records the commit, `{provenanceMap}`, or "
            "`{resolved_skill_package}/metadata.json` when the map records none") in _flow(_baseline())


def test_a_short_commit_is_completed_by_the_clone_that_holds_it(upstream, tmp_path):
    clone, old, release, run, _values = upstream
    commit = release("v1.1.0")
    [line] = re.findall(r"`(git -C [^`]*)`", _baseline())

    def completed(short: str) -> str:
        words = [w.replace("{source_root}", str(clone)).replace("{short_commit}", short) for w in shlex.split(line)]
        return subprocess.run(words, capture_output=True, text=True, check=False).stdout.strip()

    assert completed(commit[:8]) == "", "a shallow clone at v1.0.0 does not hold it"
    _git(clone, "fetch", "-q", "--depth", "1", "origin", commit)
    assert completed(commit[:8]) == commit and completed(old[:8]) == old
    calls, values = _baseline_calls(tmp_path / "pkg", str(clone), commit[:8], "v1.1.0")
    assert run(calls[0], values)["status"] == "overridden"
    assert run(calls[2], values | {"{baseline_sha}": completed(commit[:8])})["source_commit"] == commit
    # Typed as it is recorded, the helper reads the default branch in its place.
    assert run(calls[2], values)["tag_resolution"]["status"] == "fallback-head"
    flow = _flow(_baseline())
    assert ("The command takes a full commit only. Bind `{baseline_sha}`, in lower case, to: - `{baseline_commit}`, when it "
            "is 40 hex digits - what `") in flow
    assert ("prints, when `{baseline_commit}` is 7 to 39 hex digits (`{short_commit}`), `{source_root}` is a folder, and the "
            "40 hex digits it prints begin with them With neither, run nothing more: bind `{baseline_unread}` ← "
            "`short-commit` and `{why}` ← \"the skill records `{baseline_commit}`, which this run cannot complete to a full "
            "commit; with the full commit in the provenance map, or in metadata.json when the map records none, an audit can "
            "read it\", and go on with **Validate**.") in flow
    assert "If `{baseline_commit}` is null in the projection, fall back to `metadata.source_commit`." in _flow(_read(INIT))


def test_a_clone_at_the_skills_commit_keeps_its_index(upstream, tmp_path):
    """The first command says `ok`, and the step opens a tree on `overridden` alone: a private tree has no ccc index."""
    clone, baseline, _release, run, _values = upstream
    calls, values = _baseline_calls(tmp_path / "pkg", str(clone), baseline, "v1.0.0")
    assert run(calls[0], values)["status"] == "ok"
    flow = _flow(_baseline())
    assert ("On any `status` but `overridden`, and when the command fails or prints no JSON, the audit reads the folder as it "
            "is: go on with **Validate**. On `overridden`, the folder is at another commit: bind `{folder_commit}` ← "
            "`head_sha` and `{head_short_sha}` ← `head_short_sha`, leave its `halt_message` unshown") in flow


def test_a_folder_that_is_not_skfs_clone_is_read_as_it_is(upstream, tmp_path):
    """Whatever ref the skill records, that folder is its source and Update Skill reads it: its drift is real, so the
    step binds no code, the run gives no warning and the report recommends the update."""
    clone, _old, release, run, _values = upstream
    commit = release("v1.1.0")
    _git(tmp_path, "clone", "-q", str(clone), "mine")
    calls, values = _baseline_calls(tmp_path / "pkg", str(tmp_path / "mine"), commit, "v1.1.0")
    assert run(calls[0], values)["status"] == "overridden"
    assert run(calls[1], values)["usable"] is False
    flow = _flow(_baseline())
    routes = flow[flow.index("- **`usable` is true:**"):flow.index("2. **Read that commit")].strip()
    assert routes == (
        "- **`usable` is true:** the folder is SKF's clone. Go on with item 2. "
        "- **`usable` is false:** the folder is the skill's own source, not SKF's clone, and Update Skill reads it as it is. "
        "So does the audit: go on with **Validate**. "
        "- **The helper is missing, or the command fails or prints no JSON:** bind `{baseline_unread}` ← "
        "`helper-unavailable` and `{why}` ← what failed. Go on with **Validate**.")


def test_a_skill_with_no_source_folder_asks_upstream_through_skfs_clone(upstream, tmp_path):
    """Quick tier records the address of a github.com repository. The audit stopped there with `source-dir-missing`; read
    at its own commit alone, it would be CLEAN whatever upstream released."""
    clone, old, release, run, _values = upstream
    newer = release("v1.1.0")
    calls, values = _baseline_calls(tmp_path / "pkg", URL, old, "v1.0.0")
    assert "--source-root" not in calls[2]
    read = run(calls[2], values)
    assert (read["status"], read["source_commit"], read["clone"], read["warnings"]) == ("ready", old, str(clone), [])
    asked = _asked_through(run, values, read["clone"])
    assert (asked["status"], asked["upstream_ref"], asked["upstream_commit"]) == ("moved", "v1.1.0", newer)
    assert _asked_through(run, values, URL)["skip_reason"] == "not-a-git-tree"
    assert _git(clone, "rev-parse", "HEAD") == old
    assert ("§5b asks the remote through SKF's clone, so leave `{source_root}` as it is when it is a folder; when it is none, "
            "bind it to `clone` unless that is null. §6 then binds it to the tree.") in _flow(_baseline())


@pytest.mark.parametrize("root", ["a web address", "a clone that is gone"])
def test_a_skill_with_no_source_folder_is_read_at_its_commit(upstream, tmp_path, root):
    """With no clone either, the commit is read all the same, and the upstream check says that it did not ask."""
    clone, _old, release, run, _values = upstream
    commit = release("v1.1.0")
    clone.rename(tmp_path / "gone")
    calls, values = _baseline_calls(tmp_path / "pkg", URL if root == "a web address" else str(clone), commit, "v1.1.0")
    read = run(calls[2], values)
    assert (read["status"], read["source_commit"], read["warnings"]) == ("ready", commit, [])
    asked = _asked_through(run, values, read["clone"])
    assert (asked["status"], asked["skip_reason"], asked["audit_commit"]) == ("skipped", "not-a-git-tree", commit)
    flow = _flow(_baseline())
    assert ("When `{source_root}` is no folder this run can read, go on with item 2; but when `{baseline_ref}` is null and "
            "`{source_root}` is a path, not a web address, the folder may have been one of the user's own: bind "
            "`{baseline_unread}` ← `no-ref` and `{why}` ← \"the skill records no ref, so the missing folder may be one of "
            "your own\", and go on with **Validate**.") in flow
    assert "From `{project-root}`, run, with `--source-root` only when `{source_root}` is a folder:" in flow


def test_a_commit_that_cannot_be_read_warns_and_goes_on(upstream, tmp_path):
    """No new stop: with a folder the audit compares that, and says so where a caller reads it. With no folder the stop
    of before stays, with the reason."""
    clone, _old, _release, run, _values = upstream
    calls, values = _baseline_calls(tmp_path / "pkg", str(clone), "d" * 40, "v1.1.0")
    assert run(calls[0], values)["status"] == "overridden" and run(calls[1], values)["usable"] is True
    read = run(calls[2], values, code=3)
    assert (read["status"], read["reason"], read["tree"]) == ("unavailable", "fetch-failed", None)
    assert re.search(r": the commit could not be fetched: (?:fatal|error): ", read["message"]), read["message"]
    baseline = _baseline()
    assert "HALT" not in baseline
    ready = _flow(_slice(baseline, "Display each entry of its `warnings`, then:", "- **Anything else:**")).rstrip()
    assert ready == ("Display each entry of its `warnings`, then: - **`status` is `ready` and `source_commit` is "
                     "`{baseline_sha}`:** bind `{source_tree}` ← `tree`. §5b asks the remote through SKF's clone, so leave "
                     "`{source_root}` as it is when it is a folder; when it is none, bind it to `clone` unless that is null. "
                     "§6 then binds it to the tree.")
    failed = _flow(baseline.split("- **Anything else:**", 1)[1]).strip()
    assert failed == (
        "bind `{baseline_unread}` ← the code of the row below, and `{why}` ← the `message` it printed, else that row in your "
        "words. | What came back | Code | |---|---| | `unavailable` | its `reason` | | `skipped`: the source is no remote "
        "repository | `skipped` | | `ready` at another commit: first run `uv run {sourceTreeHelper} close --tree "
        "\"<tree>\"` | `other-ref` | | a missing helper, or a command that fails or prints no JSON | `helper-unavailable` |")
    section = _flow(_slice(_read(INIT), "### 5. Resolve Source Path", "### 5b. "))
    assert section[section.index("**Validate:**"):].strip() == (
        "**Validate:** With no `{source_tree}`, confirm the source directory exists and is accessible. If it is missing or "
        "unreadable → HALT with **exit 3**, `halt_reason: \"source-dir-missing\"`, phase `init:source-dir`, `\"path\": "
        "\"{source_root}\"`: \"The source of `{skill_name}`, `{source_root}`, is not a folder this run can read.\" Add the "
        "sentence that applies: - `{baseline_unread}` is set: \"The commit it was built from could not be read in its place: "
        "{why}.\" - `{baseline_commit}` is null: \"The skill records no commit that could be read in its place.\"")


def test_an_audit_of_another_commit_says_so_wherever_it_is_read():
    """The step's display, the run's warning, the gate of a moved upstream and the saved report."""
    settled = _flow(_slice(_read(INIT), "### 6. Create Drift Report", "Create `{outputFile}`")).split("Report ", 1)[1].strip()
    assert settled == (
        "**What the later steps read.** When `{source_tree}` is set, bind `{source_root}` ← `{source_tree}`; `source_path` "
        "below stays the recorded one. When it is null and `{baseline_unread}` is set, the audit reads the source folder at "
        "another commit than the skill's: - bind `{baseline_commit_short}` ← the first seven characters of "
        "`{baseline_commit}`, since §5b can leave it null - set `audit_ref` and `audit_commit` to `{folder_commit}`, and "
        "`audit_ref_source = \"source-folder\"` - display \"This audit does not compare `{skill_name}` with `{baseline_commit_short}`, the commit "
        "it was built from ({why}). It compares the skill with `{source_root}` as it is, at `{head_short_sha}`. That commit "
        "alone can account for the drift it reports.\" - run `uv run {emitEnvelopeHelper} record --run-dir \"{run_dir}\" "
        "--warning \"baseline_tree_unavailable: <code>, read {head_short_sha} instead\"`, the code being "
        "`{baseline_unread}`")
    gate = _flow(_read(CHECKOUT))
    assert ("- **[S] Stay on the baseline**: audit {the unchanged tree at `{baseline_ref}`; when `{baseline_unread}` is set, "
            "write in its place: the source folder as it is, at `{head_short_sha}`, since step 1 did not read the skill's own "
            "commit}.") in gate
    assert ("auditing {the baseline, or, when `{baseline_unread}` is set, the source folder at `{head_short_sha}`} "
            "instead.") in gate
    report = _read(REPORT)
    note = _flow(_slice(report, "{IF `audit_ref_source` is `source-folder`:}", "{IF {next_workflow} is not null, and"))
    assert "it compared the skill with the source folder as it was, at `{audit_commit_short}`" in note
    assert ("That commit alone can account for any drift above, so do not update the skill for it yet: audit it again once "
            "its own commit can be read.") in note
    assert "{IF {next_workflow} is not null, and `audit_ref_source` is not `source-folder`:}\n**Recommended:** Run" in report
    assert ("{IF only MEDIUM or LOW findings, and {next_workflow} is null, and no `stack-citations.json`, and "
            "`audit_ref_source` is not `source-folder`:}\n**Optional:**") in report
    assert "this audit read the source folder at `{audit_commit_short}`, when it is `source-folder`" in report
    clean = _slice(report, "{IF CLEAN, with no `stack-citations.json`:}", "### 3. Add Provenance Section")
    assert "; upstream was not checked ({upstream_fetch}), when it is null;" in clean
    fields = _schema()["properties"]
    assert "baseline_tree_unavailable (with why, and the commit read instead)" in fields["warnings"]["description"]
    assert "(warning baseline_tree_unavailable)" in fields["audit_ref"]["description"]


def test_a_local_folder_and_a_stack_open_no_tree():
    flow = _flow(_baseline())
    assert ("Skip the rest of this for a stack, and for a skill whose `{source_root}` or `{baseline_commit}` is null or whose "
            "`{baseline_ref}` is `local`: a skill of a local folder is compared with its folder as it is.") in flow
    assert "Set `{source_tree}` and `{baseline_unread}` to null." in flow


def test_the_docs_say_what_an_audit_of_a_moved_clone_reads():
    contract = _read(AUDIT / "references" / "headless-contract.md")
    assert ("an audit of a newer upstream ref, or of a skill whose commit the clone is not at, reads a private tree; when the "
            "skill's commit cannot be read, the audit reads the clone as it is and warns `baseline_tree_unavailable`.") in contract
    assert ("step 1 §5 (the source folder is missing or cannot be read, and neither can the skill's commit in its place → "
            "`source-dir-missing`)") in contract
    page = _read(REPO / "docs" / "workflows.md")
    baseline = _flow(_slice(page, "**Baseline:** An audit compares", "An interactive audit shows"))
    for said in ("when it is not at this skill's commit, the audit reads that commit into a private tree of its own",
                 "and for a skill that records a commit but no ref. To ask whether upstream moved, the audit needs the recorded "
                 "ref and Skill Forge's clone of the repository; without either, the report says that upstream was not checked.",
                 "When the skill's commit cannot be read, the audit compares the skill with the clone as it is and warns "
                 "`baseline_tree_unavailable`. The report then recommends no update for that drift, but `next_workflow` still "
                 "names one, so a `maintain` run goes on as before. With no source folder to read in its place, the audit stops "
                 "with `source-dir-missing` (exit `3`). A skill whose source is a folder of your own is compared with that "
                 "folder as it is."):
        assert said in baseline, said
    assert "With the warning `baseline_tree_unavailable`, that is the commit Skill Forge's clone was at." in page
    assert "it skips too, and its message says that upstream was not checked" in page
    assert ("Audit Skill does not stop there when Skill Forge's clone of the repository is on that machine: it warns, and "
            "compares the skill with the version it was built from when the clone holds it, else with the clone as it is. "
            "Without a clone it stops with `source-dir-missing`.") in _read(REPO / "docs" / "troubleshooting.md")


def test_the_gate_closes_the_baseline_tree():
    """[C] replaces it by the tree of the new ref, [X] ends the run, and [S] goes on reading it."""
    close = 'first run `uv run {sourceTreeHelper} close --tree "{source_tree}"`'
    ready = _flow(_slice(_checkout(), "- **`status` is `ready`", "- **Anything else**"))
    assert ready.index("when `{source_tree}` is already set") < ready.index(close) < ready.index("Then bind `{source_tree}` ← `tree`")
    halt = _flow(_slice(_read(CHECKOUT), "**Halt envelope.**", "```bash"))
    assert f"When `{{source_tree}}` is set (step 1 §5 read the baseline commit into it), {close}" in halt
    assert "`{source_tree}`" not in _slice(_checkout(), "- **[S]:**", "- **[X]:**")


# --------------------------------------------------------------------------
# #593: one schema, one emitter, every halt
# --------------------------------------------------------------------------


@pytest.mark.parametrize("path", HALT_STAGES, ids=HALT_IDS)
def test_each_halting_stage_carries_the_emit_command(path):
    text = _read(path)
    assert "**Halt envelope.**" in text
    assert _fenced(text, "emit-halt") == EMIT_HALT
    assert "shape per SKILL.md" not in text and "emit the error envelope" not in text


@pytest.mark.parametrize("path", sorted(REFS.glob("*.md")) + [SKILL], ids=lambda p: p.name)
def test_every_halt_reason_is_one_the_schema_lists(path):
    reasons = set(re.findall(r'`halt_reason: "([a-z-]+)"`', _read(path)))
    assert reasons <= set(_settings()["exit_codes"]), (path.name, reasons - set(_settings()["exit_codes"]))


def test_the_exit_code_table_agrees_with_the_schema():
    rows = {}
    for line in _slice(_read(HEADLESS), "## Exit Codes", "## Result Contract").splitlines():
        m = re.match(r"\| (\d) +\| ([a-z-]+) +\| (.*)\|$", line)
        if m:
            rows[int(m.group(1))] = m.group(2) + " " + m.group(3)
    for reason, code in _settings()["exit_codes"].items():
        assert reason in rows[code], (reason, code)
    assert set(rows) == set(_schema()["properties"]["exit_code"]["enum"])
    contract = _read(HEADLESS)[_read(HEADLESS).index("## Result Contract (Headless)"):]
    listed = set(re.findall(r'`"([a-z-]+)"`', _slice(contract, "`halt_reason` is one of:", "\n")))
    assert listed == set(_settings()["exit_codes"])


def test_skill_md_points_at_the_carved_contract():
    """SKILL.md stays within its token budget: the exit-code table and the
    envelope live in the reference its Invocation Contract names."""
    skill = _read(SKILL)
    for carved in ("## Exit Codes", "## Result Contract", "SKF_AUDIT_RESULT_JSON: {"):
        assert carved not in skill, carved
    row = _slice(skill, "| **Exit codes** |", "\n")
    assert "`references/headless-contract.md`" in row
    assert "`SKF_AUDIT_RESULT_JSON: {" in _read(HEADLESS)
    # the exit-4 site of the report write is step 6's §4, where report.md raises it
    assert "step 6 §4 (drift report write failed" in _read(HEADLESS)
    assert '### 4. Update Report Frontmatter' in _read(REPORT)
    assert "HALT with **exit 4**, `halt_reason: \"write-failed\"`, phase `report:write`" in _flow(
        _slice(_read(REPORT), "### 4. Update Report Frontmatter", "### 5."))


def test_the_overview_claims_only_what_the_stages_do():
    """A code-mode stack's map records no single source root (create-stack's
    provenance-map-schema.md), so step 1 §5 binds the project root it was
    scanned from (BMad Builder architecture-2, Part of #589), and step 1d
    compares the lines it cites (#1496). A docs-only skill and a skill with
    no map take the routes step 1 gives them."""
    overview = _flow(_slice(_read(SKILL), "## Overview", "## Conventions"))
    assert "a code-mode stack is checked by the project lines it cites" in overview
    assert ("A docs-only skill is audited by its documents' hashes; a skill with no provenance map has no "
            "baseline, so step 1 stops it.") in overview
    stack = _flow(_slice(_read(STRUCTURAL), "### Stack-Specific Structural Diff", "### 5."))
    assert "step 2 re-indexed it from the project root step 1 §5 bound" in stack
    for gone in ("none reaches this step yet", "re-extracted", "**Integration drift:**", "v1 legacy"):
        assert gone not in stack, gone


def test_the_tier_override_input_wins():
    """#1132: skf-forge-tier-rw.py effective applies the chain, the input's
    override passed as --tier-override, and §2 logs the tier's source."""
    tier = _flow(_slice(_read(INIT), "**Apply tier override:**", "\n"))
    assert ("the helper reads `{sidecar_path}/forge-tier.yaml` and applies the override chain: the invocation's "
            "`tier_override` input wins, then `tier_override` in `{sidecar_path}/preferences.yaml`, then the detected "
            "tier, each only when it is one of Quick, Forge, Forge+ or Deep") in tier
    assert "--tier-override='{tier_override}'" in _read(INIT)
    found = _flow(_slice(_read(INIT), "**If found** (exit 0 with `exists` true)", "\n"))
    assert "log the tier with its `tier_source` (`invocation`, `override` or `detected`)" in found
    headless = _slice(_read(SKILL), "| **Headless** |", "\n")
    assert "`tier_override` sets the tier (step 1 §2)" in headless and "consumed at the gates" not in headless


def test_the_upstream_check_runs_whatever_the_baseline():
    """The helper owns the skip rules (no baseline ref or commit, degraded
    mode): only a compose-mode stack, which has no source tree, skips by
    hand, and nothing binds the audit-ref values by hand outside the
    helper-unavailable branch."""
    section = _flow(_upstream())
    assert "**Skip this section** if any of the following hold" not in section
    assert 'audit_ref = baseline_ref or "(unknown)"' not in section
    assert ('**A compose-mode stack** (`{compose_mode_stack}`) has no source tree: skip this section with '
            '`upstream_fetch = "skipped: compose-mode stack"`') in section
    assert "**Otherwise**, ask the remote once, whatever the baseline" in section


@pytest.mark.parametrize("ref,commit,reason,source", [
    ("local", None, "no-baseline-ref", "unavailable"),
    (None, None, "no-baseline-ref", "unavailable"),
    ("v1.0.0", None, "no-baseline-commit", "baseline"),
    # a code-mode stack: one commit per repository
    ("v1.0.0", {"libs/a": "a" * 40, "libs/b": "b" * 40}, "no-baseline-commit", "baseline"),
], ids=["local-ref", "no-ref", "no-commit", "stack"])
def test_the_helper_skips_a_run_with_no_baseline(tmp_path, ref, commit, reason, source):
    """The prose's one call, on the map a non-git source or a code-mode
    stack leaves, skips by itself and returns the audit-ref values step 6
    renders, without touching the source root."""
    line, values = _upstream_call(tmp_path / "pkg", {"source_commit": commit, "source_ref": ref},
                                  None if isinstance(commit, dict) else {"source_commit": commit, "source_ref": ref})
    words = shlex.split(line)
    values["{source_root}"] = str(tmp_path / "nowhere")
    args = []
    for word in words[3:]:
        for name, value in values.items():
            word = word.replace(name, value)
        args.append(word)
    proc = subprocess.run([sys.executable, str(DRIFT), *args], capture_output=True, text=True, encoding="utf-8",
                          timeout=120, check=False, stdin=subprocess.DEVNULL)
    assert proc.returncode == 0, proc.stderr
    result = json.loads(proc.stdout)
    assert (result["status"], result["skip_reason"], result["audit_ref_source"]) == ("skipped", reason, source)
    assert result["audit_ref"] == (ref if ref and ref != "local" else "(unknown)")


def test_c_records_its_decision_once_it_ran_and_its_warning_by_code():
    """A headless [C] that falls back to the baseline records S with the
    fallback's code, and the warning holds a code, never a git message whose
    apostrophe would break a single-quoted shell argument."""
    section = _flow(_checkout())
    assert "record the decision in the run sink once the choice has run, and before an [X] halt" in section
    assert ("with `taken_action` `S` and `\"fallback\": \"<code>\"` in the evidence when [C] could not read the "
            "tree") in section
    assert ('--warning "upstream_tree_unavailable: <code>"`, the code being `skipped`, the `reason` of an '
            '`unavailable` result, `other-ref` or `helper-unavailable`') in section
    for path in sorted(REFS.glob("*.md")):
        assert "--warning '" not in _read(path), path.name


def test_the_hook_failure_is_shown_and_the_resolver_fallback_is_a_warning():
    """The run folder is gone after step 6, so a hook failure is told to the
    user, not recorded; a resolver fallback reaches the envelope through the
    emitter's payload-only key."""
    report = _flow(_read(REPORT))
    assert "on_complete_failed" not in report
    assert ("When the hook fails, tell the user that it failed, with its exit code or that it timed out and nothing "
            "the hook printed, and go on") in report
    assert ("When On Activation step 3 kept a `{customization_resolver_unavailable}` reason, first write it to "
            "`{run_dir}/resolver-unavailable.txt` with a file write, never `echo`") in report
    activation = _flow(_slice(_read(SKILL), "## On Activation", "5. Load, read the full file"))
    assert "keep the reason as `{customization_resolver_unavailable}`" in activation
    assert "the run folder step 4 below creates" in activation


def test_the_gates_record_the_decisions_the_schema_names():
    """Step 1's three gates: the manifest-vs-link gate and the baseline
    confirm gate in init.md, the upstream-drift gate in the file init.md
    loads when upstream moved."""
    step_1 = _read(INIT) + _read(CHECKOUT)
    gates = set(re.findall(r'\{"gate": "(init\.[a-z-]+)"', step_1))
    enum = set(_schema()["properties"]["headless_decisions"]["items"]["properties"]["gate"]["enum"])
    assert gates == enum
    assert '{"gate": "init.upstream-drift"' in _read(CHECKOUT) and '"init.upstream-drift"' not in _read(INIT)
    record = ('uv run {emitEnvelopeHelper} record --workflow skf-audit-skill --run-dir "{run_dir}" --decision '
              '< "{run_dir}/decision.json"')
    assert step_1.count(record) == len(enum)


def test_activation_resolves_the_emitter_and_creates_the_run_folder():
    activation = _flow(_slice(_read(SKILL), "## On Activation", "5. Load, read the full file"))
    assert "`run_dir` ← `{project-root}/_bmad-output/.skf-run/skf-audit-skill-{timestamp}`" in activation
    assert ("Bind `{emitEnvelopeHelper}` ← {project-root}/_bmad/skf/scripts/skf-emit-result-envelope.py (step 4 "
            "binds the same path)") in activation
    assert ("resolve `{emitEnvelopeHelper}` ← {project-root}/_bmad/skf/scripts/skf-emit-result-envelope.py. If it is "
            "missing, HALT (exit code 3, `halt_reason: \"helper-missing\"`)") in activation
    assert "skills/bmod-skf/" not in activation and "else `{project-root}" not in activation
    assert ('uv run {emitEnvelopeHelper} claim-run --run-root "{project-root}/_bmad-output/.skf-run" '
            '--prefix skf-audit-skill- --stamp "{timestamp}"') in activation
    assert "Bind `{timestamp}` ← its `timestamp` and `{run_dir}` ← its `run_dir`" in activation
    assert "rm -rf \"{run_dir}\"" in _read(REPORT)


# The helpers every route of the stages shares, each with the stage file whose
# `<stem>Helper` scalar names it and the placeholder it binds.
SHARED_HELPERS = [
    (INIT, "loadProvenance", "skf-load-provenance.py"),
    (INIT, "forgeTierRw", "skf-forge-tier-rw.py"),
    (STRUCTURAL, "structuralDiff", "skf-structural-diff.py"),
    (SEVERITY, "severityClassify", "skf-severity-classify.py"),
    (DOC_DRIFT, "compareDocHashes", "skf-detect-docs.py"),
]


def test_activation_checks_uv_and_the_shared_helpers():
    """BMad Builder architecture-4: On Activation checks `uv` and the
    helpers the stages share before the first prompt, with a coded halt, so
    no stage halts outside the exit-code contract for a missing helper and
    no stage keeps a fallback for one."""
    activation = _flow(_slice(_read(SKILL), "## On Activation", "5. Load, read the full file"))
    assert "Run `uv --version`, and check that" in activation
    for path, stem, script in SHARED_HELPERS:
        assert f"`{script}`" in activation, script
        assert (SCRIPTS / script).is_file(), script
        frontmatter = _frontmatter(path)
        assert frontmatter[f"{stem}Helper"] == f"{{project-root}}/_bmad/skf/scripts/{script}", path.name
        assert f"{stem}ProbeOrder" not in frontmatter, path.name
        body = _read(path).split("\n---\n", 1)[1]
        [resolve] = [line for line in body.splitlines() if f"SKF's `{script}` helper under the module root" in line]
        assert f"`{{{stem}Helper}}`" in resolve, path.name
        assert "On Activation checked that one exists" in resolve, path.name
        assert "If no candidate exists" not in resolve and "If it is missing" not in resolve, path.name
    assert ("check that `skf-load-provenance.py`, `skf-forge-tier-rw.py`, `skf-structural-diff.py`, "
            "`skf-severity-classify.py` and `skf-detect-docs.py` each exist in {project-root}/_bmad/skf/scripts/.") \
        in activation
    assert ('If `uv --version` fails, or a helper is missing, HALT (exit code 3, '
            '`halt_reason: "helper-missing"`) at phase `on-activation:helpers`') in activation
    assert "python3" not in activation
    # The customize.toml comment names the order On Activation runs in.
    toml = _flow(re.sub(r"(?m)^# ?", "", _read(AUDIT / "customize.toml")))
    assert "uv probe, config load" not in toml
    assert ("Steps SKILL.md On Activation step 3 runs once this file resolves: after the config load and the "
            "headless flag, before step 4's pre-flight") in toml


def test_the_helper_only_a_code_mode_stack_uses_is_checked_for_one_alone():
    """#1496: an audit of any other skill runs without skf-stack-citations.py, so its absence must not stop it at
    activation. Step 1 looks for it once the map shows such a stack, before section 7 can ask anything."""
    script = "skf-stack-citations.py"
    assert script not in _read(SKILL)
    init = _read(INIT)
    (check,) = [line for line in init.splitlines() if script in line]
    assert init.index("### 4. Load Provenance Map") < init.index(check) < init.index("### Stack Skill Detection") < init.index("### 7. ")
    assert check.startswith("- When `{code_mode_stack}` is true, check that {project-root}/_bmad/skf/scripts/skf-stack-citations.py exists:")
    assert 'If it is missing, HALT with **exit 3**, `halt_reason: "helper-missing"`, phase `init:provenance`:' in check
    assert _frontmatter(STACK_CITATIONS)["stackCitationsHelper"] == f"{{project-root}}/_bmad/skf/scripts/{script}"
    assert "helper under the module root (step 1 §4 checked that one exists)." in _read(STACK_CITATIONS)
    assert (SCRIPTS / script).is_file()


def test_the_customize_surface_reaches_what_it_overrides():
    """#596 (audit part): severity_rules_path is gone, since
    skf-severity-classify.py grades every finding by its own rule table and
    nothing read an override but a fallback that could not run; the template
    scalar names its real default and what a copy must keep; on_complete says
    it is a shell command and when it runs."""
    raw = _read(AUDIT / "customize.toml")
    workflow = tomllib.loads(raw)["workflow"]
    assert set(workflow) == {"activation_steps_prepend", "activation_steps_append", "persistent_facts",
                             "drift_report_template_path", "on_complete"}
    assert workflow["drift_report_template_path"] == "assets/drift-report-template.md"
    assert (AUDIT / workflow["drift_report_template_path"]).is_file()
    comments = _flow(re.sub(r"(?m)^# ?", "", raw))
    assert "severity-threshold" not in comments
    assert "Severity grades are not a fact: skf-severity-classify.py grades every finding by its own rule table" in (
        comments)
    for kept in ("every frontmatter key of the bundled template", "the `## Audit Summary` section with its "
                 "severity count table, which step 6 fills in"):
        assert kept in comments, kept
    assert ("Keep a house-style copy outside the skill folder, which every update overwrites, and name it as "
            "{project-root}/<path to the copy>") in comments
    assert ("Optional post-audit hook: a shell command run from {project-root}, not an agent instruction" in comments)
    assert "<on_complete> --result-path=" in comments and "It never runs on a halt" in comments
    for path in [SKILL, *sorted(REFS.glob("*.md"))]:
        text = _read(path)
        for gone in ("severity_rules_path", "severityRulesPath", "severityRulesFile"):
            assert gone not in text, (path.name, gone)
    activation = _flow(_slice(_read(SKILL), "## On Activation", "4. **Pre-flight"))
    assert ("`{driftReportTemplatePath}` ← `workflow.drift_report_template_path`, else "
            "`assets/drift-report-template.md`") in activation
    assert "the bundled defaults are an empty string" not in activation
    report = _flow(_slice(_read(REPORT), "**Post-audit hook (optional).**", "### 6."))
    assert "invoke it from `{project-root}` as:" in report
    assert '{onCompleteCommand} --result-path="{result_json_path}"' in report


# The shared #595 resolver block every workflow's On Activation carries, and
# the #596 `!` persistent_facts clause (W6 handoffs), which the helper applies since #1106.
RESOLVER_CALL = ('uv run {resolveCustomizationHelper} --skill "{skill-root}" '
                 '--project-root "{project-root}" --key workflow --facts')
RESOLVER_LAYERS = ("It merges the bundled `{skill-root}/customize.toml` with "
                   "`{project-root}/_bmad/custom/skf-audit-skill.toml` (team overrides, committed) and `.user.toml` "
                   "(personal overrides, gitignored).")
RESOLVER_WARNING = ("When it exits non-zero, prints no JSON or is missing, print one line, "
                    "`[activation/warn] customization_resolver_unavailable: <reason>` (`<reason>`: its first stderr "
                    "line, `SKF helper skf-resolve-customization.py not found` when the "
                    "script is missing, `no JSON` when it printed none).")
RESOLVER_FALLBACK = ("If the resolver cannot run, read `{skill-root}/customize.toml` alone and use its bundled "
                     "defaults: the `{project-root}/_bmad/custom/` overrides do not apply to this run.")
DROP_CLAUSE = ("(the bundled default loads every `project-context.md` under `{project-root}`, except in "
               "a folder its comment in `customize.toml` lists, such as `node_modules`, another git repository or "
               "`{project-root}/_bmad-output/.skf-run/`; if the resolver ran, `--facts` has applied each `!` entry, "
               "which drops each earlier entry it names, and expanded each glob, so a `file:` entry names one file)")


def test_activation_runs_the_resolver_through_uv_and_honours_a_dropped_fact():
    """#595 option (a): the resolver runs under uv with --project-root, so a
    bare python3 older than 3.11 no longer drops the overrides silently; a
    failure prints one warning and step 6 hands the reason to the emitter.
    #603: headless_mode is read from the sidecar's preferences.yaml. #596:
    a `!` entry drops the bundled project-context.md default, and
    customize.toml says how instead of suggesting a counter-fact."""
    activation = _flow(_slice(_read(SKILL), "## On Activation", "4. **Pre-flight"))
    assert f"```bash {RESOLVER_CALL} ```" in activation
    assert "{project-root}/_bmad/scripts/resolve_customization.py" not in _read(SKILL)
    assert RESOLVER_LAYERS in activation and RESOLVER_WARNING in activation and RESOLVER_FALLBACK in activation
    # #601: no bare `_bmad/` path is left for the path-standards scan to flag.
    assert re.search(r"(?<!\{project-root\}/)_bmad/", activation) is None
    assert "`headless_mode: true` in `{sidecar_path}/preferences.yaml`" in activation
    assert DROP_CLAUSE in activation
    raw = _read(AUDIT / "customize.toml")
    assert tomllib.loads(raw)["workflow"]["persistent_facts"] == ["file:{project-root}/**/project-context.md"]
    comments = _flow(re.sub(r"(?m)^# ?", "", raw))
    assert ('to stop loading those files, set in {project-root}/_bmad/custom/skf-audit-skill.toml: '
            '[workflow] persistent_facts = ["!file:{project-root}/**/project-context.md"]') in comments
    for gone in ("cannot remove it", "add a literal fact", "(under {project-root})", "Each entry is either:"):
        assert gone not in comments, gone
    assert ("Each entry is one of: - a literal sentence" in comments
            and "- an entry prefixed with `!`, which loads nothing and drops each earlier entry it names." in comments)
    assert "# Team overrides:     {project-root}/_bmad/custom/skf-audit-skill.toml" in raw


def test_skill_md_names_every_stage_and_folder_it_uses():
    """#599 and #600: the upstream-moved gate's file is a Stages row of its own,
    loaded only when upstream moved, with no nextStepFile (it goes back to
    init.md §6); the baseline row says when step 1 stops. #601: Conventions
    say how module-level and sibling-skill paths resolve and name scripts/."""
    skill = _read(SKILL)
    stages = _slice(skill, "## Stages", "## Invocation Contract")
    assert ("| 1 | Initialize & Baseline | references/init.md | No (confirm on a doubt: tier below the compile tier, "
            "or provenance map over 90 days old) |") in stages
    assert ("| 1b | Upstream Checkout (only when upstream moved) | references/upstream-checkout.md | "
            "No (Upstream-Drift Gate) |") in stages
    assert "Stage 1b returns to init.md at §5b's **Record for report**, then §6." in stages
    # upstream-checkout.md §3 resumes init.md at that paragraph, which §5b's `moved` branch names too.
    assert "continue it at §5b's **Record for report**, then §6" in _flow(_read(CHECKOUT))
    assert "**Record for report:**" in _slice(_read(INIT), "### 5b.", "### 6.")
    assert "nextStepFile" not in _frontmatter(CHECKOUT)
    rules = _flow(_slice(skill, "## Workflow Rules", "## Stages"))
    assert ("step 1's gates (manifest-vs-link, only when the `active` link's version has no provenance map and the "
            "manifest's has one; upstream-drift; baseline confirm) also record theirs") in rules
    assert "§5b has bound" not in rules and "init.md §5b" not in skill
    conventions = _slice(skill, "## Conventions", "## Role")
    assert ("- **Module-level path exception:** bare paths beginning with `knowledge/` or `shared/` resolve from the "
            "SKF module root ({project-root}/_bmad/skf/scripts/), not the skill root.") in conventions
    assert "in dev" not in conventions and "src/" not in conventions
    assert ("- **Other SKF skills:** no stage reads another skill's folder: files several skills read sit in "
            "`shared/references/`.") in conventions
    assert "`scripts/` holds `render-drift-tables.py`" in conventions
    assert (AUDIT / "scripts" / "render-drift-tables.py").is_file()
    # The Outputs row points at the reference that names each file.
    outputs = _slice(skill, "| **Outputs** |", "\n")
    assert "`references/headless-contract.md` names each file" in outputs
    listed = _flow(_slice(_read(HEADLESS), "## Outputs", "## Exit Codes"))
    for name in ("`drift-report-{timestamp}.md`", "`.skf-audit/{timestamp}/`",
                 "`audit-skill-result-{YYYYMMDD-HHmmss}.json`", "`audit-skill-result-latest.json`",
                 "The shared clone at the recorded source path never changes"):
        assert name in listed, name


@pytest.mark.parametrize("reason,phase", [("helper-missing", "on-activation:helpers"),
                                          ("template-missing", "on-activation:template"),
                                          ("no-baseline", "init:provenance"),
                                          ("helper-missing", "on-activation:config"),
                                          ("forge-tier-missing", "on-activation:config")],
                         ids=["helper-missing", "template-missing", "no-baseline", "config-helper-missing",
                              "config-forge-tier-missing"])
def test_a_halt_before_the_run_folder_prints_a_valid_envelope(reason, phase):
    """The activation halts pass their payload to the emitter directly, through
    python3 when uv is what is missing; the new reasons exit 3."""
    payload = {"phase": phase, "reason": "demo cannot be audited", "halt_reason": reason, "skill_name": "demo"}
    proc = subprocess.run([sys.executable, str(EMITTER), "emit-halt", "--workflow", "skf-audit-skill",
                           "--target", "stderr"], input=json.dumps(payload), capture_output=True, text=True,
                          encoding="utf-8", check=False)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    prefix, _, line = (proc.stdout + proc.stderr).strip().partition(": ")
    assert prefix == "SKF_AUDIT_RESULT_JSON"
    envelope = json.loads(line)
    Draft202012Validator(_schema()).validate(envelope)
    assert (envelope["exit_code"], envelope["halt_reason"], envelope["error"]["phase"]) == (3, reason, phase)


PREFLIGHT = SCRIPTS / "skf-preflight.py"
# Each preflight halt code, with the exit-3 class On Activation step 1 files it under (#1132).
PREFLIGHT_CLASSES = {"CONFIG_MISSING": "helper-missing", "CONFIG_LEGACY": "helper-missing",
                     "CONFIG_MALFORMED": "helper-missing", "SIDECAR_UNDEFINED": "forge-tier-missing",
                     "SIDECAR_MISSING": "forge-tier-missing"}
_V7_SPEC = importlib.util.spec_from_file_location("v7_project", REPO / "test" / "fixtures" / "bmad-v7" / "v7_project.py")
v7 = importlib.util.module_from_spec(_V7_SPEC)
_V7_SPEC.loader.exec_module(v7)


@pytest.fixture
def isolated_home(tmp_path_factory, monkeypatch):
    """BMAD's resolver also reads the skill records under HOME, and git reads HOME's config for user.name."""
    home = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.delenv("GIT_CONFIG_GLOBAL", raising=False)
    return home


def _preflight_project(tmp_path: Path, sidecar: bool = True, preferences: str | None = None,
                       **v7_options) -> Path:
    """A BMAD v7 project (setup's [modules.skf] by default) with the forger sidecar folder."""
    root = v7.make_v7_project(tmp_path / "project", **v7_options)
    if sidecar:
        (root / "_bmad" / "_memory" / "forger-sidecar").mkdir(parents=True)
        if preferences is not None:
            (root / "_bmad" / "_memory" / "forger-sidecar" / "preferences.yaml").write_bytes(
                preferences.encode("utf-8"))
    return root


def _preflight(root: Path) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(PREFLIGHT), "--project-root", str(root)], capture_output=True,
                          text=True, encoding="utf-8", check=False)


def test_activation_loads_the_config_through_preflight(tmp_path, isolated_home):
    """#1132 (BMad Builder determinism-4): On Activation runs skf-preflight.py
    for the config and the headless flag, binds each folder from its
    `_resolved` path, and files each preflight halt code under an exit-3
    class the schema lists; the halt prints its envelope from options, its
    message on stdin, since no run folder exists yet."""
    skill = _read(SKILL)
    first = _flow(_slice(skill, "1. **Load the config.**", "2. **Resolve `{headless_mode}`**"))
    second = _flow(_slice(skill, "2. **Resolve `{headless_mode}`**", "\n"))
    assert _fenced(skill, "{preflightHelper}") == 'uv run "{preflightHelper}" --project-root "{project-root}"'
    assert "`{preflightHelper}` ← {project-root}/_bmad/skf/scripts/skf-preflight.py." in first
    assert "skills/bmod-skf/" not in first
    assert ("bind `project_name` and `author_name` from its `config`, and `output_folder`, `skills_output_folder`, "
            "`forge_data_folder` and `sidecar_path` from `config.<name>_resolved`") in first
    assert "Display each `warnings` entry on one line." in first
    for gone in ("user_name", "communication_language", "document_output_language", "python3"):
        assert gone not in first, gone
    assert "With `sidecar.preferences_error`" in first and "display that error in one line and go on" in first
    assert "if step 1's preflight gave `derived.headless_mode` true" in second
    assert "Load config from" not in skill
    # Each code is named with its class, and every class is one the schema lists.
    for code, reason in PREFLIGHT_CLASSES.items():
        clause = re.search(rf"`{code}`[^;]*?take `halt_reason: \"([a-z-]+)\"`", first)
        assert clause and clause.group(1) == reason, code
    assert ("`CONFIG_MISSING`, `CONFIG_LEGACY`, `CONFIG_MALFORMED`, any other code, no JSON and a missing preflight "
            "take `halt_reason: \"helper-missing\"`") in first
    assert "ask the bmad skill to run `bmad setup skf`" in first
    assert set(PREFLIGHT_CLASSES.values()) <= set(_settings()["exit_codes"])
    # The fields the step binds are the ones preflight prints.
    root = _preflight_project(tmp_path / "ok", preferences="headless_mode: true\ntier_override: [\n")
    done = _preflight(root)
    assert done.returncode == 0, done.stdout + done.stderr
    result = json.loads(done.stdout)
    for name in ("project_name", "author_name"):
        assert name in result["config"], name
    for gone in ("user_name", "communication_language", "document_output_language"):
        assert gone not in result["config"], gone
    assert result["warnings"] == []
    for name in ("output_folder", "skills_output_folder", "forge_data_folder", "sidecar_path"):
        assert Path(result["config"][f"{name}_resolved"]).is_absolute(), name
    assert "preferences_error" in result["sidecar"]
    root = _preflight_project(tmp_path / "headless", preferences="headless_mode: true\n")
    assert json.loads(_preflight(root).stdout)["derived"]["headless_mode"] is True
    # Each halt the step names is the code preflight prints for that project.
    no_sidecar = {key: value for key, value in v7.SKF.items() if key != "sidecar_path"}
    projects = {"CONFIG_MISSING": _preflight_project(tmp_path / "none", config_toml=False),
                "CONFIG_LEGACY": _preflight_project(tmp_path / "legacy", resolver=False, config_toml=False,
                                                    legacy=True),
                "CONFIG_MALFORMED": _preflight_project(tmp_path / "bad", raw_config="[core\n"),
                "SIDECAR_UNDEFINED": _preflight_project(tmp_path / "undefined", skf=no_sidecar),
                "SIDECAR_MISSING": _preflight_project(tmp_path / "missing", sidecar=False)}
    assert set(projects) == set(PREFLIGHT_CLASSES)
    for case, project in projects.items():
        done = _preflight(project)
        assert done.returncode == 1 and json.loads(done.stdout)["code"] == case, (case, done.stdout)
    # The halt command, run as written, for the forge-tier-missing class.
    command = _fenced(skill, "--phase on-activation:config")
    assert command == ("uv run {emitEnvelopeHelper} emit-halt --workflow skf-audit-skill --target stderr --phase "
                       "on-activation:config --halt-reason '<halt_reason>' --reason - <<'SKF_REASON'")
    words = shlex.split(command.partition(" <<")[0])
    assert words[:3] == ["uv", "run", "{emitEnvelopeHelper}"]
    args = [w.replace("<halt_reason>", "forge-tier-missing") for w in words[3:]]
    message = 'Audit Skill cannot load its config: Sidecar directory not found: C:\\p "x". (SIDECAR_MISSING)'
    proc = subprocess.run([sys.executable, str(EMITTER), *args], input=message + "\n", capture_output=True,
                          text=True, encoding="utf-8", check=False)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    envelope = json.loads((proc.stdout + proc.stderr).strip().partition(": ")[2])
    Draft202012Validator(_schema()).validate(envelope)
    assert (envelope["exit_code"], envelope["halt_reason"], envelope["error"]["phase"]) == (
        3, "forge-tier-missing", "on-activation:config")
    assert envelope["error"]["reason"] == message


def test_the_result_contract_emits_the_payload_step_1b_built():
    """#1130: build-result-context.py writes the payload from the report's
    frontmatter and the saved classification, so the Result Contract types no
    JSON and states no value rule: it emits that file, and after a refusal it
    fixes the value the emitter names and builds the payload again."""
    report = _read(REPORT)
    contract = _slice(report, "### Result Contract", "**Post-audit hook")
    assert "```json" not in contract
    for gone in ("Write `{run_dir}/result-context.json`", "<next_workflow>", "<upstream_moved>", "<drift_score>",
                 "<total_findings>"):
        assert gone not in report, gone
    flow = _flow(contract)
    assert ("prints the `SKF_AUDIT_RESULT_JSON` envelope from `{run_dir}/result-context.json`, the payload §1b "
            "built from the drift report's frontmatter and the classification step 5 saved") in flow
    assert _fenced(report, " emit --workflow") == (
        'uv run {emitEnvelopeHelper} emit --workflow skf-audit-skill --run-dir "{run_dir}" '
        '--result-dir "{forge_version}" < "{run_dir}/result-context.json"')
    assert ("If the emitter exits non-zero, fix the value the message on its stderr names (in {outputFile}'s "
            "frontmatter, or the saved classification), run §1b again, then run the emitter once more") in flow
    # The emitter-built line keeps the module's a|b sketch: no one fills it in.
    assert '"next_workflow":"update-skill|create-stack-skill|null"' in _read(HEADLESS)


def _result_context(tmp_path: Path, drift_score: str, upstream_moved, upstream_ref) -> Path:
    """The payload build-result-context.py writes for a report with these upstream values."""
    version = tmp_path / "forge" / "demo" / "1.0.0"
    report = version / "drift-report-20260101-000000.md"
    report.parent.mkdir(parents=True, exist_ok=True)
    front = {"skill_name": "demo", "audit_ref": "v1.1.0", "upstream_moved": upstream_moved,
             "upstream_ref": upstream_ref}
    report.write_bytes(("---\n" + yaml.safe_dump(front, sort_keys=False) + "---\n\n# Drift Report\n").encode("utf-8"))
    critical = 1 if drift_score == "CRITICAL" else 0
    severity = version / ".skf-audit" / "20260101-000000" / "severity.json"
    severity.parent.mkdir(parents=True, exist_ok=True)
    severity.write_bytes(json.dumps({"drift_score": drift_score, "total_findings": critical, "total_items": critical,
                                     "by_severity": {"CRITICAL": critical, "HIGH": 0, "MEDIUM": 0, "LOW": 0},
                                     "findings": []}).encode("utf-8"))
    out = tmp_path / "result-context.json"
    proc = subprocess.run([sys.executable, str(RESULT_CONTEXT), "--report", str(report), "--classification",
                           str(severity), "--output", str(out)], capture_output=True, text=True, encoding="utf-8",
                          check=False)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return out


@pytest.mark.parametrize("drift_score,moved,ref", [("CLEAN", True, "v1.1.0"), ("CLEAN", False, None),
                                                   ("CRITICAL", None, None)],
                         ids=["clean-upstream-moved", "clean-unchanged", "critical-unchecked"])
def test_the_emitter_writes_the_result_and_a_valid_envelope(tmp_path, drift_score, moved, ref):
    run_dir = tmp_path / "run" / "skf-audit-skill-20260101-000000"
    version = tmp_path / "forge" / "demo" / "1.0.0"
    run_dir.mkdir(parents=True)
    version.mkdir(parents=True)
    decision = {"gate": "init.upstream-drift", "default_action": "C", "taken_action": "C",
                "reason": "headless: upstream moved (v1.0.0 -> v1.1.0); auditing v1.1.0 per upstream_drift_choice="
                          "default C."}
    record = subprocess.run([sys.executable, str(EMITTER), "record", "--workflow", "skf-audit-skill", "--run-dir",
                             str(run_dir), "--decision"], input=json.dumps(decision), capture_output=True,
                            text=True, encoding="utf-8", check=False)
    assert record.returncode == 0, record.stderr
    proc = subprocess.run([sys.executable, str(EMITTER), "emit", "--workflow", "skf-audit-skill", "--run-dir",
                           str(run_dir), "--result-dir", str(version)],
                          input=_result_context(tmp_path, drift_score, moved, ref).read_text(encoding="utf-8"),
                          capture_output=True, text=True, encoding="utf-8", check=False)
    assert proc.returncode == 0, proc.stderr
    prefix, _, line = proc.stdout.strip().partition(": ")
    assert prefix == "SKF_AUDIT_RESULT_JSON"
    envelope = json.loads(line)
    Draft202012Validator(_schema()).validate(envelope)
    assert (envelope["upstream_moved"], envelope["upstream_ref"], envelope["run_id"]) == (moved, ref,
                                                                                         "20260101-000000")
    assert envelope["next_workflow"] == ("update-skill" if moved or drift_score == "CRITICAL" else None)
    assert [d["gate"] for d in envelope["headless_decisions"]] == ["init.upstream-drift"]
    latest = json.loads((version / "audit-skill-result-latest.json").read_text(encoding="utf-8"))
    assert latest["summary"]["upstream_moved"] is moved and Path(envelope["result_path"]).is_file()

