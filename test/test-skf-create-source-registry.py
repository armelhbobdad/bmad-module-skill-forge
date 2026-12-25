#!/usr/bin/env python3
"""create-skill reads a remote source through skf-source-tree.py resolve and
changes forge-tier.yaml only through skf-forge-tier-rw.py.

Prose pins, each checked against the helper it names:
- extract.md §2a runs resolve with --update-clone, maps target_ref,
  target_version and version onto its flags, binds source_ref,
  source_commit, tag_resolution and workspace_path (and the rest) from keys
  resolve prints, and dispatches on every status and failure reason it
  prints. Only the choice between several matching tags stays in prose, and
  it has a headless default. The tag forms the protocol lists are the ones
  resolve tries, in its order.
- The documented command, filled in as the prose says, reads a tag of a
  scratch upstream into a private tree and moves SKF's clone to it; several
  matching tags come back as candidates, and the command run again with the
  chosen one as --target-ref reads it; close removes the tree.
- metadata.json records SKF's clone as source_root, never the tree (the
  remote URL when the workspace path holds another folder, null for a
  docs-only brief), and step 7 and every HALT after §2a remove the tree: the
  [U] halt and report.md's HARD HALT contract name the close command. Every
  brief starts clean before the docs-only skip, so a --batch run never
  carries one brief's paths into the next.
- A missing skf-forge-tier-rw.py skips a registry change with a warning in
  every step, never a HALT.
- No create-skill step matches tags, clones, fetches, checks out or locks by
  hand.
- fetch-temporal, fetch-docs and generate-artifacts change qmd_collections and
  ccc_index_registry only through skf-forge-tier-rw.py (no flock or mtime
  compare-and-swap text), roll a failed `qmd collection add` back through
  remove-qmd-collection, and read the cache and embed checks from its `read`
  JSON. Every entry they pipe, filled in, is JSON the helper accepts.

The upstream is a bare repository served as https://github.com/acme/lib
through a url.<file uri>.insteadOf entry in a per-test global git config, so
the real git transport runs without the network. SKF_WORKSPACE and the
system temp folder point into tmp_path.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC = REPO_ROOT / "skills"
CS = SRC / "skf-create-skill"
REFS = CS / "references"
SHARED_REFS = SRC / "bmod-skf" / "scripts" / "shared" / "references"  # the files several skills read
EXTRACT = REFS / "extract.md"
# §2a's remote block, which §2a loads for a remote source at Forge tier and above (#1147).
REMOTE_ACCESS = REFS / "remote-source-access.md"
PROTOCOLS = SHARED_REFS / "source-resolution-protocols.md"
GENERATE = REFS / "generate-artifacts.md"
FETCH_TEMPORAL = REFS / "fetch-temporal.md"
FETCH_DOCS = REFS / "fetch-docs.md"
AUTH_PROTOCOL = REFS / "authoritative-files-protocol.md"
REPORT = REFS / "report.md"
CS_SKILL = CS / "SKILL.md"
CS_CONTRACT = REFS / "invocation-contract.md"
SKILL_SECTIONS = SHARED_REFS / "skill-sections.md"
SCRIPTS = SRC / "bmod-skf" / "scripts"
SOURCE_TREE = SCRIPTS / "skf-source-tree.py"
FORGE_TIER_RW = SCRIPTS / "skf-forge-tier-rw.py"
HYGIENE = SCRIPTS / "skf-ccc-git-hygiene.py"
URL = "https://github.com/acme/lib"
LOCATION_VARS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_PREFIX", "GIT_COMMON_DIR",
                 "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE")
REGISTRY_FILES = (FETCH_TEMPORAL, FETCH_DOCS, GENERATE)
FILLED = {
    "{skill-name}": "mylib",
    "{name}": "mylib",
    "{current ISO date}": "2026-09-30T12:00:00+00:00",
    "{brief.source_repo}": URL,
}


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _slice(text: str, start: str, end: str) -> str:
    assert text.count(start) == 1, f"start marker not found exactly once: {start!r}"
    i = text.index(start)
    j = text.find(end, i + len(start))
    assert j != -1, f"end marker {end!r} not found after {start!r}"
    return text[i:j]


def _frontmatter(path: Path) -> dict:
    text = _read(path)
    return yaml.safe_load(text[4:text.index("\n---\n", 4)])


def _fences(text: str) -> list[str]:
    return re.findall(r"^[ \t]*```[^\n]*\n(.*?)^[ \t]*```", text, flags=re.DOTALL | re.MULTILINE)


def _module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _section_2a() -> str:
    return _slice(_read(EXTRACT), "### 2a. Resolve Source Access", "**Deferred CCC Discovery")


def _remote_block() -> str:
    """The section of references/remote-source-access.md that §2a follows for a remote source."""
    return _slice(_read(REMOTE_ACCESS), "## Read the Source Into a Private Tree", "## Deferred CCC Discovery")


def _resolve_command() -> str:
    """The fenced resolve command of §2a's remote block, its backslash continuations joined."""
    [fence] = [f for f in _fences(_remote_block()) if " resolve " in f]
    return " ".join(line.strip().rstrip("\\").strip() for line in fence.strip().splitlines())


def _dispatch() -> str:
    return _slice(_read(REMOTE_ACCESS), "Dispatch on `{source_resolve_status}`:", "## Deferred CCC Discovery")


# --------------------------------------------------------------------------
# extract.md §2a: the resolve call and what it binds
# --------------------------------------------------------------------------


def test_resolve_command_takes_the_brief_fields_and_moves_the_clone():
    command = _resolve_command()
    assert command.startswith("uv run {sourceTreeHelper} resolve ")
    for part in ('--source-repo=\'{source_repo}\'', '[--target-ref=\'{brief.target_ref}\']',
                 '[--version=\'{brief.target_version}\' --name "{brief.name}"]',
                 '[--version=\'{brief.version}\' --implicit]', "--update-clone",
                 '[--hygiene-helper "{cccGitHygieneHelper}"]', '--timeout "{tree_timeout}"'):
        assert part in command, part
    section = _remote_block()
    assert ("Pass the first `--version` line when the brief sets `target_version`, else the second when it "
            "sets `version`, never both") in section
    table = _slice(_read(PROTOCOLS), "| The brief sets |", "\n\n")
    for row in ("| `target_ref` (it takes priority) |", "| `target_version` |", "| only `version` |",
                "| none of them |"):
        assert row in table, row
    # The field-to-flag mapping is written once, in §2a's command.
    for flag in ('--target-ref=\'{brief.target_ref}\'', '--version=\'{brief.target_version}\'',
                 '--version=\'{brief.version}\'', '--name "{brief.name}"'):
        assert flag not in _read(PROTOCOLS), flag


def test_every_bound_key_is_a_key_resolve_prints(tmp_path):
    bind = _slice(_remote_block(), "Bind from its JSON", "\n")
    keys = set(re.findall(r"← `(\w+)`", bind))
    for handoff in ("source_ref", "source_commit", "tag_resolution", "workspace_path"):
        assert f"`{handoff}` ← `{handoff}`" in bind or f"`{{{handoff}}}` ← `{handoff}`" in bind, handoff
    local = tmp_path / "local-source"
    local.mkdir()
    proc = subprocess.run([sys.executable, str(SOURCE_TREE), "resolve", "--source-repo", str(local)],
                          capture_output=True, encoding="utf-8", cwd=str(tmp_path), stdin=subprocess.DEVNULL)
    printed = json.loads(proc.stdout)
    assert printed["status"] == "skipped"
    assert keys <= set(printed), sorted(keys - set(printed))
    assert {"tree", "clone", "clone_status", "clone_skip_reason"} <= keys
    assert "`{workspace_clone}` ← `clone`" in bind
    assert "display each entry of `warnings`" in bind


def test_dispatch_covers_every_status_and_reason():
    helper = _module(SOURCE_TREE, "skf_source_tree_create_prose")
    [statuses] = re.findall(r'status +("ready" \| "ambiguous"[^\n]*)', helper.__doc__)
    dispatch = _dispatch()
    for status in re.findall(r'"([a-z]+)"', statuses):
        assert f"- **`{status}`**" in dispatch, status
    unavailable = _slice(dispatch, "- **`unavailable`**", "\n")
    for reason in helper.OPEN_REASONS:
        assert f"`{reason}`" in unavailable, reason
    assert "- **The helper is missing, or the command exits 1 or 2, or prints no JSON:**" in dispatch


def test_ready_reads_the_tree_and_records_the_clone():
    ready = _slice(_dispatch(), "- **`ready`**", "\n")
    assert "bind `{source_root}` ← `{source_tree}`" in ready
    assert "Build the §2 filtered file list again from `{source_root}`" in ready
    # A folder at the workspace path that is not SKF's clone (resolve's `clone` is null) is never recorded.
    assert ("Bind `{resolved-source-path}` ← `{workspace_clone}`, or ← `{source_repo}` when "
            "`{workspace_clone}` is null") in ready
    assert "When `{clone_status}` is `advanced` or `ok`" in ready
    assert "bind `{remote_clone_path}` ← `{workspace_clone}`" in ready
    capture = _slice(_read(PROTOCOLS), "## Source Commit Capture", "## Version Reconciliation")
    assert "**The `source_root` metadata.json records** is `{resolved-source-path}`" in capture
    assert "SKF's workspace clone (resolve's `clone`)" in capture
    assert "null for a docs-only skill" in capture
    assert "Never the tree itself" in capture
    assert '"source_root": "{resolved-source-path}"' in _read(SKILL_SECTIONS)


def test_every_brief_starts_clean_before_the_docs_only_skip():
    """A docs-only brief after a remote one must not keep that brief's clone, tree or source_root."""
    section = _section_2a()
    start = _slice(section, "**Start clean:**", "\n")
    assert "for every brief, docs-only included" in start
    assert "set `{source_tree}`, `{workspace_clone}` and `{remote_clone_path}` to null" in start
    assert "`{resolved-source-path}` to `{source_root}` (null for a docs-only brief)" in start
    assert "in a `--batch` run one brief's source never carries into the next" in start
    skip = '**If `source_type: "docs-only"`:** skip the rest of §2a'
    assert section.index("**Start clean:**") < section.index(skip)
    assert section.index("### 2a. Resolve Source Access") < section.index("**Start clean:**")
    assert "skip §2a entirely" not in section


def test_unavailable_degrades_to_source_reading():
    unavailable = _slice(_dispatch(), "- **`unavailable`**", "\n")
    # A retry starts the fetch again with only a little more time: the first call gets the longest one.
    assert "run the command once more" not in unavailable and "without the retry" not in _dispatch()
    remote = _slice(_remote_block(), "`{sourceTreeHelper}` reads the source into a private tree", "\n")
    assert "a little under the longest timeout your shell tool can be given" in remote
    # §2a loads the block only for a remote source at Forge tier and above
    load = _slice(_section_2a(), "**Remote source at Forge, Forge+ or Deep tier:**", "\n")
    assert "load `{remoteSourceAccessData}` and follow its **Read the Source Into a Private Tree** section" in load
    assert "Give the command that longest shell timeout" in remote
    assert "Degrading to source reading (T1-low) for this run." in unavailable
    assert "Keep `{source_root}` the remote URL" in unavailable
    assert "extract with the Quick tier strategy in §4" in unavailable


def test_only_the_tag_choice_stays_in_prose():
    protocols = _read(PROTOCOLS)
    several = _slice(protocols, "### Several Matching Tags", "### Local Source Warning")
    assert "`tag_resolution.candidates` lists the matching tags in the order resolve tries the tag forms" in several
    assert "This is the one choice tag resolution leaves to you" in several
    headless = _slice(several, "- **GATE [default: first candidate]**", "\n")
    for token in ("under `{headless_mode}`, take the first candidate",
                  "record the auto-decision per the Workflow Rules", "gate `tag-choice`", "decision `{tag}`"):
        assert token in headless, token
    assert "auto-decisions.jsonl" not in several, "the sink mechanics live in the Workflow Rules"
    assert "Setting `target_ref` in the brief skips this question next time." in several
    ambiguous = _slice(_dispatch(), "- **`ambiguous`**", "\n")
    assert ('run the command again with `--target-ref=\'{chosen tag}\'` (`HEAD` for the default branch) in '
            "place of `--version`, `--name`, `--implicit` and any `--target-ref` from the brief") in ambiguous
    gates = next(line for line in _read(CS_CONTRACT).splitlines() if line.startswith("| **Gates** |"))
    assert "step 3: Tag Choice Gate" in gates
    for by_hand in ("--paginate", "ls-remote", "semver sort", "refs/tags/", "Closest available tags"):
        assert by_hand not in protocols, by_hand


def test_a_head_fallback_adds_to_the_warning_resolve_printed():
    """resolve's warning already names the version and the nearest tags; the protocol adds only its advice."""
    protocols = _read(PROTOCOLS)
    fallbacks = [line for line in protocols.splitlines() if line.startswith("- **`fallback-head`:**")]
    assert len(fallbacks) == 2
    for line in fallbacks:
        assert "the warning it printed names the nearest tags. ⚠️ Add:" in line
    assert "No git tag found matching" not in protocols and "Falling back to default branch" not in protocols
    helper = _read(SOURCE_TREE)
    assert "no tag of {source_repo} matches version {version}; reading HEAD" in helper
    assert "(nearest tags: " in helper


def test_protocol_lists_no_tag_form():
    """#1148: resolve's `match_tags` is the one home of the tag forms and their order (test-skf-source-tree.py's
    TestMatchTags pins them), so the protocol names no form: it keeps the outcomes, their warnings and the
    `target_ref` advice."""
    protocols = _read(PROTOCOLS)
    forms = [span for line in protocols.splitlines() for span in re.findall(r"`([^`]+)`", line)
             if re.search(r"\{(target_version|brief\.version|brief\.name|version|scope)\}", span)]
    assert forms == []
    for heading in ("- **Exact match:**", "- **With `v` prefix:**", "With package scope", "With crate/package-directory"):
        assert heading not in protocols, heading
    explicit = _slice(protocols, "### Explicit Tag Resolution", "### Implicit Tag Resolution")
    implicit = _slice(protocols, "### Implicit Tag Resolution", "### Several Matching Tags")
    for section in (explicit, implicit):
        assert "Outcomes, from `tag_resolution.status`:" in section
        assert "- **`fallback-head`:**" in section
    assert "`target_ref` is the escape hatch for ref conventions the tag forms do not cover" in protocols
    helper = _module(SOURCE_TREE, "skf_source_tree_create_forms")
    assert helper.match_tags(["v1.0.0", "1.0.0"], "1.0.0", "lib", implicit=True) == ["1.0.0", "v1.0.0"]


def test_no_create_skill_step_resolves_or_locks_by_hand():
    for path in sorted(CS.rglob("*.md")):
        text = _read(path)
        for by_hand in ("git clone", "fetch origin", "checkout FETCH_HEAD", "ls-remote", "flock -x",
                        "fcntl.flock", "kill -0", "read-CAS", "st_mtime"):
            assert by_hand not in text, (path.relative_to(REPO_ROOT), by_hand)
        for line in text.splitlines():
            if "flock" in line:
                # The only lock left is the one skf-atomic-write.py flip-link takes inside its own call.
                assert "`{skill_group}/active.skf-lock`" in line, (path.relative_to(REPO_ROOT), line[:100])


def test_every_halt_after_resolution_removes_the_tree():
    rule = next(line for line in _read(CS_SKILL).splitlines() if "bound `{source_tree}`" in line)
    assert 'every HALT after it first runs `uv run {sourceTreeHelper} close --tree "{source_tree}"`' in rule
    generate = _read(GENERATE)
    last = generate[generate.index("### 7. Auto-Proceed"):]
    assert 'uv run {sourceTreeHelper} close --tree "{source_tree}"' in last
    assert "Then set `{source_tree}` to null." in last
    assert last.index("close --tree") < last.index("load `{nextStepFile}`")
    close = 'uv run {sourceTreeHelper} close --tree "{source_tree}"'
    update = _slice(_read(AUTH_PROTOCOL), "- **[U] Update:**", "6. **Summary.**")
    assert f"When `{{source_tree}}` is set, first run `{close}` from `{{project-root}}`" in update
    # the envelope rule sits beside the tree rule in SKILL.md, which every step keeps in context
    rules = _read(CS_SKILL).splitlines()
    tree_rule = rules.index(rule)
    assert "Every HARD HALT in steps 1 to 7 emits the result envelope" in rules[tree_rule + 1]
    assert "### Result Contract on HARD HALT" not in _read(REPORT)
    for path in (EXTRACT, GENERATE):
        helper = _frontmatter(path)["sourceTreeHelper"]
        assert helper == "{project-root}/_bmad/skf/scripts/skf-source-tree.py", path.name
        assert "{project-root}/skills/bmod-skf/scripts/" not in _read(path), path.name


# --------------------------------------------------------------------------
# The documented command against a scratch upstream
# --------------------------------------------------------------------------


def _env() -> dict:
    return {k: v for k, v in os.environ.items() if k not in LOCATION_VARS}


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(cwd), *args],
                          capture_output=True, encoding="utf-8", errors="replace", env=_env(),
                          stdin=subprocess.DEVNULL)
    assert proc.returncode == 0, f"git {' '.join(args)} failed: {proc.stderr}"
    return proc.stdout.strip()


@pytest.fixture
def upstream(tmp_path, monkeypatch):
    """acme/lib: tags 1.0.0 and v1.0.0 on the first commit, lib@2.0.0 on the second (main)."""
    if shutil.which("git") is None:
        pytest.skip("git is not available")
    work, bare = tmp_path / "work", tmp_path / "up.git"
    work.mkdir()
    _git(work, "init", "-q", "-b", "main")
    shas = {}
    for version in ("1.0.0", "2.0.0"):
        (work / "pyproject.toml").write_bytes(f'[project]\nname = "lib"\nversion = "{version}"\n'.encode("utf-8"))
        _git(work, "add", "pyproject.toml")
        _git(work, "commit", "-q", "-m", version)
        shas[version] = _git(work, "rev-parse", "HEAD")
        if version == "1.0.0":
            _git(work, "tag", "1.0.0")
            _git(work, "tag", "-a", "v1.0.0", "-m", "v1.0.0")
        else:
            _git(work, "tag", "lib@2.0.0")
    _git(tmp_path, "clone", "-q", "--bare", str(work), str(bare))
    gitconfig = tmp_path / "gitconfig"
    session = os.environ.get("GIT_CONFIG_GLOBAL")
    text = ""
    if session:
        text += '[include]\n\tpath = "' + Path(session).as_posix() + '"\n'
    text += f'[url "{bare.as_uri()}"]\n\tinsteadOf = {URL}\n'
    gitconfig.write_bytes(text.encode("utf-8"))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(gitconfig))
    ws, tmp = tmp_path / "ws", tmp_path / "t"
    tmp.mkdir()
    monkeypatch.setenv("SKF_WORKSPACE", str(ws))
    for var in ("TMPDIR", "TEMP", "TMP"):
        monkeypatch.setenv(var, str(tmp))
    monkeypatch.setattr(tempfile, "tempdir", None)
    return {"shas": shas, "ws": ws, "cwd": tmp_path}


def _documented_resolve(brief: dict) -> list[str]:
    """§2a's command filled in for `brief` as its "Pass ..." sentence says."""
    command = _resolve_command()
    keep = {
        "--target-ref": "target_ref" in brief,
        '--version=\'{brief.target_version}\'': "target_version" in brief,
        '--version=\'{brief.version}\'': "version" in brief and "target_version" not in brief,
        "--hygiene-helper": True,
    }

    def group(match: re.Match) -> str:
        body = match.group(1)
        return body if any(body.startswith(flag) and wanted for flag, wanted in keep.items()) else ""

    command = re.sub(r"\[([^\[\]]*)\]", group, command).replace("uv run {sourceTreeHelper} ", "", 1)
    fills = {"{source_repo}": URL, "{cccGitHygieneHelper}": HYGIENE.as_posix(), "{tree_timeout}": "100",
             **{f"{{brief.{key}}}": value for key, value in brief.items()}}
    for key, value in fills.items():
        command = command.replace(key, value)
    assert "{" not in command, command
    words = shlex.split(command)
    assert words[0] == "resolve", words
    return [sys.executable, str(SOURCE_TREE), *words]


def _run(argv: list[str], cwd: Path) -> dict:
    proc = subprocess.run(argv, capture_output=True, encoding="utf-8", errors="replace", cwd=str(cwd),
                          stdin=subprocess.DEVNULL, timeout=300)
    assert proc.stdout.strip(), proc.stderr
    return json.loads(proc.stdout)


def test_documented_resolve_reads_the_tag_into_a_private_tree(upstream):
    out = _run(_documented_resolve({"name": "lib", "target_version": "2.0.0"}), upstream["cwd"])
    assert (out["status"], out["source_ref"], out["tag_resolution"]["status"]) == ("ready", "lib@2.0.0", "matched")
    assert out["source_commit"] == upstream["shas"]["2.0.0"]
    tree = Path(out["tree"])
    assert b'version = "2.0.0"' in (tree / "pyproject.toml").read_bytes()
    clone = Path(out["workspace_path"])
    assert clone.as_posix() == (upstream["ws"] / "repos" / "github.com" / "acme" / "lib").as_posix()
    assert out["clone_status"] in ("advanced", "ok")
    assert _git(clone, "rev-parse", "HEAD") == out["source_commit"]
    assert not tree.is_relative_to(clone), "the run reads its own tree, never SKF's clone"
    closed = _run([sys.executable, str(SOURCE_TREE), "close", "--tree", out["tree"]], upstream["cwd"])
    assert closed["status"] == "removed" and not tree.exists()


def test_several_matching_tags_then_the_chosen_one(upstream):
    out = _run(_documented_resolve({"name": "lib", "target_version": "1.0.0"}), upstream["cwd"])
    assert out["status"] == "ambiguous" and out["tree"] is None
    assert out["tag_resolution"]["candidates"] == ["1.0.0", "v1.0.0"]
    chosen = out["tag_resolution"]["candidates"][0]  # the headless default
    again = _run(_documented_resolve({"target_ref": chosen}), upstream["cwd"])
    assert (again["status"], again["source_ref"], again["tag_resolution"]["status"]) == ("ready", "1.0.0",
                                                                                          "target-ref")
    assert again["source_commit"] == upstream["shas"]["1.0.0"]
    _run([sys.executable, str(SOURCE_TREE), "close", "--tree", again["tree"]], upstream["cwd"])


def test_implicit_version_without_a_tag_falls_back_to_head(upstream):
    out = _run(_documented_resolve({"name": "lib", "version": "2.0.0"}), upstream["cwd"])
    assert (out["status"], out["source_ref"]) == ("ready", "HEAD")
    record = out["tag_resolution"]
    assert (record["status"], record["mode"], record["reason"]) == ("fallback-head", "implicit", "no-matching-tag")
    assert out["source_commit"] == upstream["shas"]["2.0.0"]
    _run([sys.executable, str(SOURCE_TREE), "close", "--tree", out["tree"]], upstream["cwd"])


# --------------------------------------------------------------------------
# forge-tier.yaml registry writes
# --------------------------------------------------------------------------


def _registry_blocks(path: Path) -> list[tuple[str, str]]:
    """(command line, entry JSON) of each heredoc a file pipes to the registry helper."""
    blocks = []
    for fence in _fences(_read(path)):
        lines = [line.strip() for line in fence.strip().splitlines()]
        if lines and lines[0].endswith("<<'SKF_REGISTRY_ENTRY'"):
            assert lines[-1] == "SKF_REGISTRY_ENTRY", lines
            blocks.append((lines[0], "\n".join(lines[1:-1])))
    return blocks


def _fill(text: str, extra: dict | None = None) -> str:
    for key, value in {**FILLED, **(extra or {})}.items():
        text = text.replace(key, value)
    return text


def _rw(target: Path, *argv: str, stdin: str = "") -> dict:
    proc = subprocess.run([sys.executable, str(FORGE_TIER_RW), *argv[:1], "--target", str(target), *argv[1:]],
                          input=stdin, capture_output=True, encoding="utf-8", timeout=60)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def _forge_tier(tmp_path: Path) -> Path:
    target = tmp_path / "forger-sidecar" / "forge-tier.yaml"
    target.parent.mkdir()
    _rw(target, "write-tools", stdin=json.dumps({
        "tools": {"ast_grep": True, "gh_cli": True, "qmd": True, "ccc": True},
        "tier": "Deep",
        "ccc_index": {"status": "fresh"},
    }))
    return target


@pytest.mark.parametrize("path", REGISTRY_FILES, ids=[p.name for p in REGISTRY_FILES])
def test_registry_changes_only_through_the_helper(path):
    text = _read(path)
    for by_hand in ("st_mtime", "read-CAS", "{atomicWriteHelper} write --target {sidecar_path}",
                    "replace it. Otherwise, append", "forge-tier.yaml.lock` for the read-modify-write"):
        assert by_hand not in text, by_hand
    for line in text.splitlines():
        if "flock" in line:  # only skf-atomic-write.py flip-link's own lock, in generate-artifacts §4
            assert "`{skill_group}/active.skf-lock`" in line, line[:100]
    frontmatter = _frontmatter(path)
    assert frontmatter["forgeTierRwHelper"] == "{project-root}/_bmad/skf/scripts/skf-forge-tier-rw.py"
    assert "{project-root}/skills/bmod-skf/scripts/" not in text and "{project-root}/src/" not in text
    assert frontmatter["forgeTierConfig"] == "{sidecar_path}/forge-tier.yaml"
    assert "holds `{sidecar_path}/forge-tier.yaml.lock` for its one read-modify-write" in text
    if path == FETCH_DOCS:
        # the atomic writer saves only the Language Guide beside the inventory, never the registry
        calls = re.findall(r"\{atomicWriteHelper\} write --target (\S+)", text)
        assert calls == ['"{language_guide_json}"'], calls
    elif path != GENERATE:
        assert "atomicWriteHelper" not in frontmatter and "{atomicWriteHelper}" not in text


@pytest.mark.parametrize("path", REGISTRY_FILES, ids=[p.name for p in REGISTRY_FILES])
def test_a_missing_registry_helper_never_halts(path):
    """Steps 3b, 3c and 7 share one policy: registration is skipped with a warning, never a HALT. Each states it
    once (#1147): where the body resolves the helper, or, for step 3c, whose §5b does not, in the one frontmatter
    comment it keeps."""
    text = _read(path)
    end = text.index("\n---\n", 4)
    comments = [line for line in text[:end].splitlines() if line.startswith("#")]
    assert not any("HALT" in line for line in comments), comments
    stated = {"fetch-temporal.md": "If a registry command fails, or `{forgeTierRwHelper}` is missing: log the "
                                   "error, continue.",
              "fetch-docs.md": "# If `{forgeTierRwHelper}` is missing, §5b skips the registry change with a warning.",
              "generate-artifacts.md": 'If the helper is missing, warn "forge-tier.yaml registry not updated: '
                                       'skf-forge-tier-rw.py is missing; ask the bmad skill to run '
                                       'bmad setup skf from the project root"'}
    assert stated[path.name] in text, path.name
    for line in text[end:].splitlines():
        assert not ("{forgeTierRwHelper}" in line and "HALT" in line), line[:100]


def test_a_warning_recorded_in_a_double_quoted_argument_holds_no_backtick():
    """#1315 item 15: step 7 records each warning with `--warning "<the warning>"`, so a warning that put its remedy
    in backticks would run `bmad setup skf` as a command substitution, and the recorded warning would lose it."""
    text = _read(GENERATE)
    assert 'record --run-dir "{run_dir}" --warning "<the warning>"' in text
    warnings = re.findall(r'\bwarn "([^"\n]*)"', text)
    assert any("bmad setup skf" in warning for warning in warnings), warnings
    assert [warning for warning in warnings if "`" in warning or "$" in warning] == []


@pytest.mark.parametrize("path", REGISTRY_FILES, ids=[p.name for p in REGISTRY_FILES])
def test_registered_entries_are_json_the_helper_accepts_and_rolls_back(path, tmp_path):
    target = _forge_tier(tmp_path)
    ccc_root = (tmp_path / "ws" / "repos" / "github.com" / "acme" / "lib").as_posix()
    blocks = _registry_blocks(path)
    assert blocks, f"{path.name} registers nothing through the helper"
    text = _read(path)
    for command, body in blocks:
        entry = json.loads(_fill(body, {"{ccc_root}": ccc_root}))
        words = shlex.split(command.split("<<", 1)[0])
        assert words[:3] == ["uv", "run", "{forgeTierRwHelper}"]
        assert words[4:] == ["--target", "{forgeTierConfig}"], words
        subcommand = words[3]
        result = _rw(target, subcommand, stdin=json.dumps(entry))
        assert result["action"] == "appended", result
        data = _rw(target, "read")["data"]
        # The helper stamps the time (#1145): no stage file types one.
        stamp = "created_at" if subcommand == "register-qmd-collection" else "indexed_at"
        assert stamp not in entry and "{current ISO date}" not in body, body
        registry = data["qmd_collections" if subcommand == "register-qmd-collection" else "ccc_index_registry"]
        [stored] = [e for e in registry if {k: v for k, v in e.items() if k != stamp} == entry]
        when = datetime.fromisoformat(stored[stamp])
        assert when.utcoffset() == timedelta(0) and abs(datetime.now(timezone.utc) - when) < timedelta(minutes=5)
        if subcommand == "register-qmd-collection":
            rollback = f'remove-qmd-collection --target "{{forgeTierConfig}}" --name {json.loads(body)["name"]}'
            assert rollback in text, rollback
            removed = _rw(target, "remove-qmd-collection", "--name", entry["name"])
            assert removed["action"] == "removed"
        else:
            assert subcommand == "register-ccc-index"
            assert entry["path"] == ccc_root


def test_cache_and_embed_checks_read_the_helper_freshness():
    """#1145: the helper judges a collection's age against the clock; no stage compares times by hand."""
    cache = _slice(_read(FETCH_TEMPORAL), "### 2. Check Cache", "### 3.")
    assert ('uv run {forgeTierRwHelper} read --target "{forgeTierConfig}" --fresh-within-hours 168 '
            '--name "{skill-name}-temporal"') in cache
    assert ("Bind `{temporal_fresh}` ← its `fresh` and `{temporal_age_hours}` ← its `age_hours`: false and null "
            "when the command fails or the helper is missing.") in cache
    assert "fresh ({temporal_age_hours} hours old)" in cache
    assert "Read `forge-tier.yaml` from the sidecar path." not in cache
    embed = _slice(_read(FETCH_TEMPORAL), "**Scope the embed:**", "\n")
    assert '--fresh-within-hours 24 --name "{skill-name}-temporal"`, and when its `fresh` is true skip' in embed
    gates = ((FETCH_DOCS, ("### 5b.", "### 6."), '--fresh-within-hours 24 --name "{skill-name}-docs"'),
             (GENERATE, ("### 6. ", "### 6b."), "--fresh-within-hours 24 --name {name}-extraction"))
    for path, section, call in gates:
        text = _slice(_read(path), *section)
        assert f'uv run {{forgeTierRwHelper}} read --target "{{forgeTierConfig}}" {call}' in text, path.name
        assert "when its `fresh` is true" in text, path.name
    for path in REGISTRY_FILES:
        text = _read(path)
        for by_hand in ("{registry_collections}", "{current ISO date}", "within the last", "7 days", "24 hours",
                        "older than", "{days} days old"):
            assert by_hand not in text, (path.name, by_hand)


def test_a_failed_add_rolls_the_registry_back_and_registers_nothing():
    temporal = _slice(_read(FETCH_TEMPORAL), "### 4. Index Into QMD", "**Keep `{temporal_feeder}`.**")
    fence = next(fence for fence in _fences(temporal) if "qmd collection add" in fence)
    assert fence.index("if ! qmd collection add") < fence.index("remove-qmd-collection") < fence.index("else")
    assert "**Register the collection** only when `qmd collection add` succeeded" in temporal
    docs = _slice(_read(FETCH_DOCS), "### 5b.", "### 6.")
    assert "**If `qmd collection add` fails after a successful `remove`:** remove the registry entry too" in docs
    assert "4. Register the collection in the `qmd_collections` array (only if step 2 `add` succeeded)" in docs
    extraction = _slice(_read(GENERATE), "### 6. ", "### 6b.")
    fence = next(fence for fence in _fences(extraction) if "qmd collection add" in fence)
    assert fence.index("if qmd collection add") < fence.index("else") < fence.index("remove-qmd-collection")
    assert "**Registry update:** only when `qmd collection add` succeeded" in extraction


# Each Create Skill embed: (file, section bounds, collection name, the label its log and flag carry).
EMBED_SITES = (
    (FETCH_TEMPORAL, ("### 4. Index Into QMD", "**Keep `{temporal_feeder}`.**"), "{skill-name}-temporal", "temporal"),
    (FETCH_DOCS, ("### 5b.", "### 5c."), "{skill-name}-docs", "docs"),
    (GENERATE, ("### 6. ", "### 6b."), "{name}-extraction", "extraction"),
)


@pytest.mark.parametrize("site", EMBED_SITES, ids=lambda site: site[3])
def test_a_skipped_embed_registers_the_collection_as_pending(site):
    """A second concurrent `qmd embed` prints qmd's skip line and exits 0 with no vector built: each Create Skill
    embed saves what it prints and reads it through Brief Skill's verify-collection --embed-log, and a collection
    whose check fails is registered `pending` with a warning naming the command that builds its vectors."""
    path, bounds, name, label = site
    text = _slice(_read(path), *bounds)
    log = f'"{{run_dir}}/qmd-embed-{label}.log"'
    assert f"qmd embed --collection {name} > {log}" in text, path.name
    assert (f'uv run {{qmdPortfolioSimilarityHelper}} verify-collection "{name}" --embed-log {log}') in text, path.name
    assert ("qmdPortfolioSimilarityHelper: '{project-root}/_bmad/skf/scripts/skf-qmd-portfolio-similarity.py'"
            in _read(path)), path.name
    assert "`Another embed process is already running. Skipping.`" in text, path.name
    flag = f"{{{label}_embed_pending}}"
    assert f"When the freshness check skipped the embed, bind `{flag}` ← false" in text, path.name
    # Rest F1: a QMD that lists bare names gives `documents` null even after an embed that ran, so the embed's
    # ending line alone confirms it there; a pending mark would turn the week-long temporal cache off for good.
    assert "(null from a QMD that lists bare names)" in text, path.name
    assert "- `embedded` true and `documents` above 0 or null: false. Register the collection below with no `status`." in text
    assert (f"- `embedded` false: true. Record the warning `QMD embed skipped for {name}: another qmd embed was "
            f"running, so the collection has no vectors yet. Run qmd embed -c {name} once it ends`.") in text
    assert ("Anything else (`documents` 0, `embedded` null, a non-zero exit, no JSON, or no helper path): "
            f"true. Record the warning `QMD embed verification failed for {name}: the collection may not be "
            f"searchable yet. Run qmd embed -c {name}`.") in text, path.name
    assert 'uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" --warning "<the warning>"' in text, path.name
    assert f'"status": "pending"` to the object when `{flag}` is true' in text, path.name
    # The check comes after the embed and before the registration it decides.
    assert text.index("qmd embed --collection") < text.index("verify-collection") < text.index(
        "register-qmd-collection"), path.name


@pytest.mark.parametrize("site", EMBED_SITES, ids=lambda site: site[3])
def test_a_collection_another_checkout_holds_is_never_replaced(site):
    """N06 phase 1: QMD's index is shared by every checkout on the machine, and Create Skill's remove-then-add
    pointed another checkout's same-named collection at this one. Each site asks whose folder the collection
    indexes before its `qmd collection remove`; another checkout's is left as it is, this project's registry
    entry of that name is dropped and the run warns, and nothing is indexed, embedded or registered."""
    path, bounds, name, _label = site
    text = _slice(_read(path), *bounds)
    owner = (f'uv run {{qmdPortfolioSimilarityHelper}} owner {name} --project-root "{{project-root}}" '
             '--own-folder "{skills_output_folder}" --own-folder "{forge_data_folder}"')
    assert text.count(owner) == 1, path.name
    assert text.index(owner) < text.index("qmd collection remove"), path.name
    fences = _fences(text)
    other = next(fence for fence in fences if "--warning" in fence and "another checkout" in fence)
    assert text.index(other) < text.index("qmd collection add"), path.name
    assert (f'uv run {{forgeTierRwHelper}} remove-qmd-collection --target "{{forgeTierConfig}}" --name {name}'
            in other), path.name
    assert (f'uv run {{emitEnvelopeHelper}} record --run-dir "{{run_dir}}" --warning "QMD collection {name} '
            "indexes another checkout's folder, so this run left it as it is and indexed nothing for this skill. "
            f"qmd collection show {name} names that folder: remove the collection once that checkout no longer "
            'needs it, then re-run Create Skill."') in other, path.name
    assert "qmd collection" not in other.replace(f"qmd collection show {name}", ""), path.name
    flat = " ".join(text.split())
    # PR 1383 round 1: a configured folder outside the root is this project's, so `other` means another checkout.
    assert ('When it prints `"state": "other"`, the collection indexes a folder in another checkout: one that '
            "exists in a git checkout outside this project's folders (`{project-root}`, `{skills_output_folder}` "
            "and `{forge_data_folder}`), or one in a git worktree nested in them.") in flat, path.name
    assert "(no `remove`, `add`, embed or registration" in flat, path.name
    assert ("Any other answer (`absent`, `ours`, or `unknown`, a non-zero exit, no JSON or no helper path, none of "
            "which shows another checkout's folder) indexes the collection as below.") in flat, path.name


def test_step_6_carries_the_skipped_embed_warnings_into_the_evidence_report():
    """Steps 3b and 3c keep two QMD warnings for the evidence report: an embed that did not run, and (PR 1383
    round 1) a collection left as it is because another checkout indexes it. Step 6 names both."""
    validate = _read(REFS / "validate.md")
    assert ("the QMD warnings steps 3b and 3c recorded (an embed warning, for a collection registered as "
            "`pending`, and the warning that a collection indexes another checkout's folder, for one they left as "
            "it is)") in validate
    for path in (FETCH_TEMPORAL, FETCH_DOCS):
        text = " ".join(_read(path).split())
        assert text.count("keep it for the evidence report's Remaining Warnings (step 6 adds it there)") == 2, path
        other = text.index("indexes another checkout's folder, so this run left it as it is")
        kept = text.index("keep it for the evidence report's Remaining Warnings (step 6 adds it there)")
        assert kept < other, path
    assert ("emitEnvelopeHelper: '{project-root}/_bmad/skf/scripts/skf-emit-result-envelope.py'"
            in _read(FETCH_TEMPORAL))


def test_the_report_lists_the_warnings_step_7_records():
    """item1-rest F5: step 7's -extraction embed warning is recorded after the
    evidence report is written, so step 8 reads it from the run's warnings."""
    assert "step 8 lists it with the run's other warnings" in _read(REFS / "generate-artifacts.md")
    report = _read(REFS / "report.md")
    section = report[report.index("### 3. Display Warnings"):report.index("If no warnings, omit")]
    assert "each one `{run_dir}/warnings.jsonl` holds (one JSON string per line)" in section
    assert "including those of step 7 and later, such as the `-extraction` QMD collection's embed warning" in section


def test_generate_6b_takes_no_lock_of_its_own():
    """The W1 helper holds forge-tier.yaml.lock itself; a second, outside lock is stale to it."""
    section = _slice(_read(GENERATE), "### 6b.", "### 7.")
    for gone in ("Acquire an exclusive `flock`", "Release the lock after the command completes",
                 "under `flock`", "fall back to read-CAS-by-mtime"):
        assert gone not in section, gone
    assert "Like every registry change of §6, the helper holds `{sidecar_path}/forge-tier.yaml.lock`" in section
