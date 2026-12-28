#!/usr/bin/env python3
"""A file the steps read from GitHub is read at the ref the run records.

After a clone that failed, Create Skill lists a repository's files at `source_ref` and records that ref in
metadata.json, but the step that read each source file named no ref, and skf-github-fetch.py reads the default branch
when it gets none: the skill cited a version it had not read. These tests hold the ref on every read:

- the scans read each step file under skills/ and fail on a new read that names no ref;
- the pins hold the sentence that carries the ref in each step that reads one file at a time;
- the runs type the documented commands into the shipped helpers, against a fake GitHub that serves another text at each
  ref. No test reaches GitHub.
"""
from __future__ import annotations

import importlib.util
import io
import json
import re
import shlex
import sys
from pathlib import Path

import pytest

SKILLS = Path(__file__).resolve().parents[1] / "skills"
SCRIPTS = SKILLS / "bmod-skf" / "scripts"
SHARED = "bmod-skf/scripts/shared/references/"
CREATE = "skf-create-skill/references/"
RESOLUTION = "bmod-skf/scripts/knowledge/tool-resolution.md"
READ_FILE = "`gh_bridge.read_file(owner, repo, path, source_ref)`"


def _read(rel: str) -> str:
    return (SKILLS / rel).read_text(encoding="utf-8")


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name[:-3].replace("-", "_") + "_at_ref", SCRIPTS / name)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _files() -> dict[str, str]:
    """Each Markdown file under skills/, a command's backslash continuations joined."""
    return {path.relative_to(SKILLS).as_posix(): re.sub(r" *\\\n\s*", " ", path.read_text(encoding="utf-8"))
            for path in sorted(SKILLS.rglob("*.md"))}


# --------------------------------------------------------------------------
# The scans: no read of a repository leaves its ref out
# --------------------------------------------------------------------------

# A helper that reads a repository at --ref, and the default branch without it, as the steps name it: its own file name,
# or the key they bind it to. skf-github-probe.py's `repo` reads no ref, and its `tags --version` names the version.
READERS = {
    "skf-github-fetch.py": r"(?:\{githubFetch(?:Helper)?\}|skf-github-fetch\.py) --repo ",
    "skf-github-probe.py tree": r"\{githubProbe(?:Helper)?\} tree ",
    "skf-github-probe.py tags": r"\{githubProbe(?:Helper)?\} tags (?![^`\n]*--version=)",
    "skf-detect-docs.py": r"\{detectDocsHelper\} --repo-url=",
    "skf-detect-docs.py record-sources": r"\{detectDocsHelper\} record-sources ",
    "skf-extract-public-api.py": r"\{(?:extractPublicApiHelper|publicApiExtractor)\} [^`\n]*--repo ",
}
REF_FLAG = re.compile(r"--ref='(\{[^}']+\})'")


def _reads() -> list[tuple[str, str, str]]:
    """(reader, file, command) of each command under skills/ that reads a repository through a helper."""
    return [(reader, rel, command) for rel, text in _files().items() for line in text.splitlines()
            for reader, pattern in READERS.items() for m in re.finditer(pattern, line)
            for command in [line[m.start():].split("`")[0]]]


def test_every_helper_call_that_reads_a_repository_names_its_ref():
    reads = _reads()
    found = {reader: sum(1 for r, _rel, _command in reads if r == reader) for reader in READERS}
    assert found["skf-github-fetch.py"] >= 14 and found["skf-extract-public-api.py"] == 3, found
    assert (found["skf-github-probe.py tree"], found["skf-github-probe.py tags"]) == (2, 1), found
    assert (found["skf-detect-docs.py"], found["skf-detect-docs.py record-sources"]) == (2, 1), found
    assert [(rel, command) for _reader, rel, command in reads if not REF_FLAG.search(command)] == []


def test_a_listing_and_the_files_read_from_it_have_one_ref():
    """A `gh api` listing piped into a fetch names the ref the fetch reads, and a listing alone the run's own: only the
    check that the repository exists lists the default branch."""
    piped, alone = [], []
    for rel, text in _files().items():
        for line in text.splitlines():
            for m in re.finditer(r"git/trees/(\{[^}]+\})\?recursive=1'", line):
                fetch = re.match(r"[^`]*\| uv run (?:\{githubFetchHelper\}|skf-github-fetch\.py) ([^`]*)", line[m.end():])
                (piped if fetch else alone).append((rel, m.group(1), REF_FLAG.findall(fetch.group(1)) if fetch else None))
    assert {rel for rel, _ref, _flag in piped} == {RESOLUTION, SHARED + "source-resolution-protocols.md"}
    assert all(flag == [ref] for _rel, ref, flag in piped), piped
    assert {(rel, ref) for rel, ref, _none in alone} == {
        (RESOLUTION, "{branch}"), (CREATE + "load-brief.md", "{branch}"),
        (CREATE + "component-extraction.md", "{source_ref}"), (SHARED + "entry-points-by-hand.md", "{source_ref}")}
    assert "`{branch}` is the default branch, never the brief's `target_ref`" in _read(CREATE + "load-brief.md")


def test_every_read_file_names_its_ref():
    """`read_file` takes the ref in every file that names it with its arguments, and no step types a contents or raw URL
    of its own, which would need one too."""
    calls = [(rel, m.group(1).split(", ")) for rel, text in _files().items()
             for m in re.finditer(r"\bread_file\(([^)]*)\)", text)]
    assert {rel for rel, _args in calls} == {
        RESOLUTION, SHARED + "extraction-patterns.md", SHARED + "entry-points-by-hand.md",
        CREATE + "remote-source-access.md", CREATE + "component-extraction.md"}
    for rel, args in calls:
        assert args == ["owner", "repo", "path", "ref" if rel == RESOLUTION else "source_ref"], rel
    typed = [(rel, line[:120]) for rel, text in _files().items() for line in text.splitlines()
             if re.search(r"repos/\{owner\}/\{repo\}/(?:contents|readme)|raw\.githubusercontent\.com/", line)]
    assert typed == []


# --------------------------------------------------------------------------
# The pins: the sentence that carries the ref
# --------------------------------------------------------------------------

PINS = {
    # Quick tier, and the strategy a failed clone falls back to
    "strategy": (SHARED + "extraction-patterns.md",
                 "2. Read each file that defines public API, locally or, with no local tree, with " + READ_FILE +
                 ": the ref the file list was read at\n"),
    "failed-clone": (CREATE + "remote-source-access.md",
                     "bind `source_ref` ← `source_ref` when it is not null and `HEAD` otherwise, and extract with the Quick tier "
                     "strategy in §4. Every later read of the source lists and reads its files at that `source_ref` (" + READ_FILE +
                     "), the ref metadata.json records."),
    "failed-clone-list": (CREATE + "remote-source-access.md",
                          "When §2 built the filtered file list already (a `component-library` brief), build it again at that ref, since "
                          "step 1 listed the default branch: §5 records its count as `files_scanned`. When that call fails, warn and keep "
                          "the first list instead of halting."),
    "entry-points": (SHARED + "entry-points-by-hand.md",
                     "a remote source has none: find them with the reads below, each at `{source_ref}` as this list is (" +
                     READ_FILE + ").\n"),
    "component-library": (CREATE + "component-extraction.md",
                          "At Quick tier, and at any tier with no local tree, no recipe runs: read the shapes the steps below name "
                          "from source, as T1-low. With no local tree, read each file at `{source_ref}`, as Phase 1's file list is (" +
                          READ_FILE + "). Otherwise, at Forge, Forge+ and Deep tiers, run"),
    "degradation": (SHARED + "tier-degradation-rules.md",
                    "- Extraction proceeds using Quick tier strategy (source reading via gh_bridge at `source_ref`, the ref the run "
                    "records, or direct file I/O; see `knowledge/tool-resolution.md`)\n"),
    "tool-row": (RESOLUTION,
                 "| `gh_bridge`  | `read_file(owner, repo, path, ref)` | `skf-github-fetch.py --ref='{ref}'` with the paths in a "
                 "`--patterns-file` | the same call  | the same call "),
    "tool-note": (RESOLUTION,
                  "Always pass the ref the run records (`source_ref`): a call without one reads the default branch, which can hold "
                  "another version than the skill names. `HEAD` is the default branch, also for a run that resolved no ref, and a "
                  "full commit works as a tag or a branch does. `local` marks a source read from disk and names nothing on GitHub: "
                  "never pass it.\n"),
    # Audit Skill always has the folder it compares with: a read through GitHub would be of another commit
    "audit-quick": ("skf-audit-skill/references/re-index.md",
                    "- **Quick:** no runner runs: §3 reads every file by text pattern, from `{source_root}`.\n"),
    "audit-tools": ("skf-audit-skill/references/re-index.md",
                    "**Tool resolution:** `gh_bridge` → direct file I/O under `{source_root}`, never the GitHub API: the audit "
                    "compares the skill with that folder, and GitHub would answer with its default branch."),
    # Test Skill with neither the source nor an inventory of its own
    "test-remote": (SHARED + "source-access-protocol.md",
                    "read the entry point remotely, at the ref metadata.json records (its `source_commit`, else its `source_ref`), to "
                    "build the export inventory from scratch."),
    "test-fallback": (SHARED + "source-access-protocol.md",
                      "When neither names one (null, empty, `HEAD` or `local`), or it cannot be read there, read the default branch "
                      "instead and say so on the **Impact** line of the report's Access Degradation Notice: its exports can be another "
                      "version's. Set `analysis_confidence: remote-only`."),
    # Brief Skill's auto path: the docs of the version the skill is built from
    "auto-docs-ref": ("skf-brief-skill/references/step-auto-brief.md",
                      "Pass `--ref` when the brief holds a `target_ref` and the run's `tier`, which preflight.md bound with any "
                      "`tier_override` applied, as Create Skill does, is not `Quick`: the helper then reads the README and the `docs/` "
                      "folder at the version Create Skill reads, not at the default branch. Leave it out otherwise: at Quick tier "
                      "Create Skill reads the default branch.\n"),
    "auto-docs-bound": ("skf-brief-skill/references/step-auto-brief.md",
                        "`target_ref` ← `brief.target_ref`, `scope_type` ←"),
    "auto-docs-fallback": ("skf-brief-skill/references/step-auto-brief.md",
                           "- **A `REF_FALLBACK` line on stderr** (with exit 0 or 1): GitHub could not resolve `{target_ref}`, so the "
                           "helper read the README and `docs/` on the default branch. Keep the entries, and record it: `uv run "
                           "{emitEnvelopeHelper} record --run-dir \"{run_dir}\" --warning \"Doc detection read the README and docs/ on "
                           "the default branch: GitHub could not resolve the target_ref of the brief.\"`.\n"),
}


@pytest.mark.parametrize("name", PINS)
def test_the_step_says_which_ref_it_reads(name):
    rel, sentence = PINS[name]
    assert _read(rel).count(sentence) == 1, rel


def test_a_file_the_ref_lacks_never_halts_a_run():
    """A read at a tag can miss a file the default branch has. Each path comes from the list read at the same ref, and
    where a file cannot be read all the same, the step goes on without it."""
    extract, by_hand = _read(CREATE + "extract.md"), _read(SHARED + "entry-points-by-hand.md")
    assert "- If a file cannot be read: log warning, skip file, continue with remaining files\n" in extract
    assert "**If entry point is missing or unreadable:** Skip validation with a warning." in by_hand
    strategy = _read(SHARED + "extraction-patterns.md").split("### Confidence", 1)[0]
    assert "1. Files, entry points: step 3 §2's `files_in_scope_list`" in strategy
    registry = _read(CREATE + "component-extraction.md")
    assert 'warn "The brief\'s scope.registry_path `{scope.registry_path}` could not be read ({error}): detecting the registry instead."' \
        in registry


# --------------------------------------------------------------------------
# The runs: what the documented commands read at each ref
# --------------------------------------------------------------------------

COMMIT = "0123456789abcdef0123456789abcdef01234567"
DEFAULT = {"src/api.py": "def renamed(): ...\n", "src/new.py": "def added(): ...\n", "pyproject.toml": "version = '3.0.0'\n"}
OLD = {"src/api.py": "def original(): ...\n", "src/gone.py": "def dropped(): ...\n", "pyproject.toml": "version = '1.2.0'\n"}
# What GitHub serves at each ref. `HEAD` is the default branch; no branch is called `local`.
GITHUB = {"HEAD": DEFAULT, "v1.2.0": OLD, "@acme/lib@1.2.0": OLD, "release/1.2": OLD, COMMIT: OLD}
PATHS = "src/api.py\nsrc/new.py\nsrc/gone.py\npyproject.toml\n"


@pytest.fixture
def fetch(monkeypatch):
    """skf-github-fetch.py over GITHUB, with every (reader, ref, path) it asked for."""
    module = _load("skf-github-fetch.py")
    asked: list[tuple[str, str, str]] = []

    def reader(name):
        def read(_owner, _repo, ref, path):
            asked.append((name, ref, path))
            text = GITHUB.get(ref, {}).get(path)
            return (text.encode("utf-8"), "") if text is not None else (None, "HTTP 404")
        return read

    monkeypatch.setattr(module, "_raw", reader("raw"))
    monkeypatch.setattr(module, "_gh_raw", reader("gh"))
    return module, asked


def _piped_call(rel: str) -> str:
    """The one `gh api` listing piped into a fetch in the file `rel`."""
    [call] = re.findall(r"gh api '[^'`]*' --jq '[^'`]*' \| uv run (?:\{githubFetchHelper\}|skf-github-fetch\.py) [^`\n]*", _read(rel))
    return call


def _type(call: str, ref_name: str, ref: str, tmp_path: Path, module, monkeypatch, capsys) -> tuple[int, dict, Path]:
    """`call` with its placeholders filled, its listing read from GITHUB and its fetch run by the helper."""
    dest, paths = tmp_path / "files", tmp_path / "paths.txt"
    paths.write_text(PATHS, encoding="utf-8")
    call = re.sub(r'--dest "[^"]*"', f'--dest "{dest.as_posix()}"', call)
    call = re.sub(r'--patterns-file "[^"]*"', f'--patterns-file "{paths.as_posix()}"', call)
    call = call.replace("{githubFetchHelper}", "skf-github-fetch.py").replace("{owner}", "acme").replace("{repo}", "lib")
    call = call.replace(ref_name, ref)
    assert "{" not in call, call
    words = shlex.split(call)
    pipe = words.index("|", words.index("--jq") + 2)
    listed = re.fullmatch(r"repos/acme/lib/git/trees/(.+)\?recursive=1", words[2]).group(1)
    # `gh api` prints its error on stderr and nothing on stdout for a ref the repository has not
    monkeypatch.setattr(sys, "stdin", io.StringIO("".join(f"{path}\n" for path in GITHUB.get(listed, {}))))
    code = module.main(words[pipe + 4:])
    out = capsys.readouterr().out
    return code, json.loads(out) if out else {}, dest


CALLS = {RESOLUTION: "{ref}", SHARED + "source-resolution-protocols.md": "{source_ref}"}


@pytest.mark.parametrize("rel", CALLS)
@pytest.mark.parametrize("ref", GITHUB)
def test_the_documented_call_reads_every_file_at_the_ref(rel, ref, fetch, tmp_path, monkeypatch, capsys):
    """A tag, a scoped tag, a branch with a slash, a full commit and `HEAD`: each file is the ref's own, and a file the ref
    lacks is not read anywhere else, though the default branch has it."""
    module, asked = fetch
    code, result, dest = _type(_piped_call(rel), CALLS[rel], ref, tmp_path, module, monkeypatch, capsys)
    assert (code, result["status"], result["ref"]) == (0, "ok", ref)
    written = {p.relative_to(dest).as_posix(): p.read_bytes().decode("utf-8") for p in dest.rglob("*") if p.is_file()}
    assert written == GITHUB[ref]
    assert result["unmatched"] == [path for path in PATHS.split() if path not in GITHUB[ref]]
    assert {asked_ref for _reader, asked_ref, _path in asked} == {ref}


@pytest.mark.parametrize("rel", CALLS)
def test_a_ref_github_has_not_reads_nothing(rel, fetch, tmp_path, monkeypatch, capsys):
    """`local`, which marks a source read from disk, and a tag that is gone never turn into the default branch."""
    module, asked = fetch
    for number, ref in enumerate(("local", "v9.9.9")):
        work = tmp_path / str(number)
        work.mkdir()
        code, result, dest = _type(_piped_call(rel), CALLS[rel], ref, work, module, monkeypatch, capsys)
        assert (code, result, dest.exists()) == (2, {}, False), ref
    assert asked == []


def test_a_fetch_reads_no_other_ref_than_the_one_it_is_given(fetch, tmp_path, capsys):
    """With a list at hand: a ref GitHub has not is exit 3 with every file failed, and an unset one the default branch,
    which is why a step has to name it."""
    module, asked = fetch
    listing = tmp_path / "tree.txt"
    listing.write_text("src/api.py\n", encoding="utf-8")
    args = ["--repo", "acme/lib", "--tree-file", str(listing), "--dest", str(tmp_path / "files"), "src/api.py"]
    for ref in ("local", "v9.9.9"):
        assert module.main([f"--ref={ref}", *args]) == 3
        result = json.loads(capsys.readouterr().out)
        assert (result["status"], result["fetched"]) == ("unavailable", [])
    assert {ref for _reader, ref, _path in asked} == {"local", "v9.9.9"}
    for unset in (["--ref=HEAD"], ["--ref="], ["--ref=null"], []):
        asked.clear()
        assert module.main([*unset, *args]) == 0
        assert json.loads(capsys.readouterr().out)["ref"] == "HEAD"
        assert (tmp_path / "files" / "src" / "api.py").read_text(encoding="utf-8") == DEFAULT["src/api.py"]
        assert {ref for _reader, ref, _path in asked} == {"HEAD"}


@pytest.mark.parametrize("given", [True, False], ids=["target-ref", "no-target-ref"])
def test_the_auto_brief_detects_the_docs_of_the_target_ref(given, monkeypatch, capsys):
    """Brief Skill's auto path, its command typed with and without the optional `--ref`: the README and docs/ are asked for
    at the brief's target_ref, or on the default branch."""
    [command] = [line for line in _read("skf-brief-skill/references/step-auto-brief.md").splitlines()
                 if line.startswith("uv run {detectDocsHelper} --repo-url=")]
    flag = "[--ref='{target_ref}'] "
    assert command.count(flag) == 1
    command = command.replace(flag, flag.strip("[] ") + " " if given else "").split(" > ")[0]
    command = command.replace("{source_repo}", "https://github.com/acme/lib").replace("{target_ref}", "release/1.2")
    module = _load("skf-detect-docs.py")
    asked: list[str] = []
    monkeypatch.setattr(module, "_check_gh_available", lambda: True)
    monkeypatch.setattr(module, "_gh_api_error", lambda _path: None)
    monkeypatch.setattr(module, "_run_gh", lambda args: asked.append(args[1]))
    monkeypatch.setattr(sys, "argv", ["skf-detect-docs.py", *shlex.split(command)[3:]])
    assert module.main() == 1
    assert capsys.readouterr().out == "[]\n"
    query = "?ref=release%2F1.2" if given else ""
    assert [path for path in asked if "/readme" in path or "/contents/" in path] == [
        f"repos/acme/lib/readme{query}", f"repos/acme/lib/contents/docs{query}"]
