#!/usr/bin/env python3
"""A file the steps read from GitHub is read at the ref the run records.

After a clone that failed, Create Skill lists a repository's files at `source_ref` and records that ref in
metadata.json, but the step that read each source file named no ref, and skf-github-fetch.py reads the default branch
when it gets none: the skill cited a version it had not read. These tests hold the ref on every read:

- the scans read each step file under skills/. One fails on a read that names no ref, in the forms READERS and FORMS list
  (a helper's call with its flags in any order, a list, a contents or raw URL, and gh_bridge's list_tree and read_file),
  save the reads DEFAULT_BRANCH allows. The other fails on a fetch at another ref than the list it reads. A read put in
  words alone, an archive download or a github.com page is not seen;
- the pins hold the sentence that carries the ref in each step that reads one file at a time;
- the runs type the documented commands into the shipped helpers, against a fake GitHub that serves another text at each
  ref. `gh api` itself is faked, the list it makes included. No test reaches GitHub.
"""
from __future__ import annotations

import importlib.util
import io
import json
import re
import shlex
import sys
import urllib.parse
from pathlib import Path

import pytest

SKILLS = Path(__file__).resolve().parents[1] / "skills"
SCRIPTS = SKILLS / "bmod-skf" / "scripts"
SHARED = "bmod-skf/scripts/shared/references/"
CREATE = "skf-create-skill/references/"
RESOLUTION = "bmod-skf/scripts/knowledge/tool-resolution.md"
READ_FILE = "`gh_bridge.read_file(github_repo, path, source_ref)`"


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
# The scans: a read of a repository names its ref, and a fetch the ref of its list
# --------------------------------------------------------------------------

# A helper that reads a repository's files or tags, and the default branch when it gets no ref: how a step names it (its
# file name or the key it is bound to, less a subcommand that reads neither) and the option that gives it the repository, or
# the file that names it.
READERS = {
    "skf-github-fetch.py": (r"\{githubFetch(?:Helper)?\}|skf-github-fetch\.py", r"--repo[= ]\S"),
    "skf-github-probe.py": (r"(?:\{githubProbe(?:Helper)?\}|skf-github-probe\.py)(?! repo\b)", r"--(?:repo|metadata)[= ]\S"),
    "skf-detect-docs.py": (r"\{detectDocsHelper\}|skf-detect-docs\.py", r"--(?:repo-url|source-repo|brief)[= ]\S"),
    "skf-extract-public-api.py": (r"\{extractPublicApiHelper\}|\{publicApiExtractor\}|skf-extract-public-api\.py", r"--repo[= ]\S"),
    "skf-fetch-temporal.py": (r"\{fetchTemporalHelper\} fetch|skf-fetch-temporal\.py fetch", r"--repo[= ]\S"),
}
# The other forms of a read: a list or a file asked of GitHub itself, and the two gh_bridge calls. The group is the ref.
FORMS = {
    "git/trees": r"/git/trees/([^?'\"`\s]+)",
    "contents": r"repos/(?:\{github_repo\}|[^/\s]+/[^/\s]+)/(?:contents|readme)\b[^?'\"`\s]*(?:\?ref=([^&'\"`\s]+))?",
    "raw": r"raw\.githubusercontent\.com/[^/\s`]+/[^/\s`]+/([^/\s`]+)/",
    "list_tree": r"\blist_tree\((?:github_repo|owner, repo)(?:, (\w+))?\)",
    "read_file": r"\bread_file\((?:github_repo|owner, repo), path(?:, (\w+))?\)",
}
REF_FLAG = re.compile(r"--ref[= ](['\"]?)(\{[^}]+\}|[^'\"`\s\]]+)\1")
# The options that have the helper take the ref from the file it reads the repository from.
REF_OF_FILE = re.compile(r"--(at-target-ref)\b| tree --(metadata)\b")
# A ref that is written out but names no version: the default branch, under any of its names.
NO_REF = {None, "HEAD", "main", "master", "{branch}", "branch", "{default_branch}", "default_branch"}
# The reads that are meant to name no version, by file and reader or form, with the reason. Each has to be there.
DEFAULT_BRANCH = {
    (CREATE + "fetch-temporal.md", "skf-fetch-temporal.py"):
        "reads CHANGELOG.md, issues and releases as they are now: what happened since the version (T2)",
    ("skf-quick-skill/references/resolve-target.md", "skf-github-probe.py"):
        "`tags --version` looks up the tag of the version it is given, and reads no file",
}


def _spans(line: str, start: int) -> tuple[str, str]:
    """The command that starts at `start` (up to the backtick that ends its code span, else to the end of the line), and
    the rest of its sentence."""
    command, _, rest = line[start:].partition("`")
    return command, re.split(r"\.\s", rest, maxsplit=1)[0]


def _reads(files: dict[str, str]) -> list[dict]:
    """Each read of a repository in `files`: its file, line, reader or form, command and ref (None when it names none)."""
    reads = []
    for rel, text in files.items():
        for number, line in enumerate(text.splitlines()):
            for reader, (name, option) in READERS.items():
                for m in re.finditer(name, line):
                    command, rest = _spans(line, m.start())
                    if re.search(option, command):
                        flag = REF_FLAG.search(command) or (None if re.search(name, rest) else REF_FLAG.search(rest))
                        own = REF_OF_FILE.search(command)
                        reads.append({"rel": rel, "line": number, "at": m.start(), "by": reader, "command": command,
                                      "ref": flag.group(2) if flag else own and (own.group(1) or own.group(2))})
            for form, pattern in FORMS.items():
                for m in re.finditer(pattern, line):
                    reads.append({"rel": rel, "line": number, "at": m.start(), "by": form, "command": m.group(0),
                                  "ref": m.group(1)})
    return reads


def _without_ref(files: dict[str, str]) -> dict[tuple[str, str], str]:
    return {(r["rel"], r["by"]): r["command"] for r in _reads(files) if r["ref"] in NO_REF}


def _at_another_ref(files: dict[str, str]) -> list[str]:
    """Each command that reads files by a list (`--tree-file`) at another ref than the list's, or by a list no step
    makes. A list in a file is made in the same skill, by the command that writes that file. A list on stdin (`-`) is the
    one piped in on the same line, else the one its step file makes: when that file makes none, only the fetch's own ref
    is checked, by the other scan."""
    reads = _reads(files)
    trees = [r for r in reads if r["by"] == "git/trees"]
    written = {}
    for r in reads:
        out = re.search(r"(?:--out[= ]|> ?)\"([^\"]+)\"", r["command"])
        if r["by"] == "skf-github-probe.py" and " tree " in r["command"] and out:
            written.setdefault((r["rel"].split("/")[0], out.group(1)), set()).add(r["ref"])
    wrong = []
    for r in reads:
        source = re.search(r"--tree-file[= ]\"?([^\"\s]+)", r["command"])
        if r["by"] not in READERS or not source:
            continue
        if source.group(1) == "-":
            piped = [t for t in trees if (t["rel"], t["line"]) == (r["rel"], r["line"]) and t["at"] < r["at"]]
            lists = {t["ref"] for t in piped[-1:] or [t for t in trees if t["rel"] == r["rel"]]} or {r["ref"]}
        else:
            lists = written.get((r["rel"].split("/")[0], source.group(1)), set())
        if lists != {r["ref"]}:
            wrong.append(f"{r['rel']}: {r['command']} reads a list made at {sorted(map(str, lists)) or 'no known ref'}")
    return wrong


def test_every_read_of_a_repository_names_its_ref():
    found = _without_ref(_files())
    new = {key: command for key, command in found.items() if key not in DEFAULT_BRANCH}
    assert new == {}, ("name the ref the step reads at (--ref='{source_ref}', ?ref={source_ref}, or the last argument of "
                       "list_tree and read_file); for a read meant for the default branch, add it to DEFAULT_BRANCH with the reason")
    assert set(DEFAULT_BRANCH) - set(found) == set(), "DEFAULT_BRANCH names a read that is gone: remove it there"


def test_every_fetch_reads_at_the_ref_of_its_list():
    files = _files()
    assert _at_another_ref(files) == [], "give the fetch the ref its list was made at, or make the list in the same skill"
    # the scan sees each skill that fetches by a list, the pair on two lines of the component library step included
    seen = {r["rel"].split("/")[0] for r in _reads(files) if r["by"] in READERS and "--tree-file" in r["command"]}
    assert seen >= {"bmod-skf", "skf-create-skill", "skf-brief-skill", "skf-quick-skill"}


FETCH = 'uv run {githubFetchHelper} --repo=\'{github_repo}\' --ref=\'{source_ref}\' --tree-file - --dest "d" a.py'
LIST = "gh api --hostname github.com 'repos/{github_repo}/git/trees/{source_ref}?recursive=1' --jq '.tree[] | .path'"
NAMELESS = {  # reads that name no ref, in each form the scan knows
    "equals": 'uv run {githubFetchHelper} --repo="{owner}/{repo}" --tree-file - --dest "d" a.py',
    "flag-order": 'uv run {githubFetchHelper} --tree-file - --dest "d" --repo "{owner}/{repo}" a.py',
    "file-name": 'uv run {project-root}/_bmad/skf/scripts/skf-github-fetch.py --repo "{owner}/{repo}" --tree-file - a.py',
    "at-head": FETCH.replace("'{source_ref}'", "HEAD"),
    "at-the-branch": FETCH.replace("{source_ref}", "{branch}"),
    "probe-tree": 'uv run {githubProbeHelper} tree --repo "{owner}/{repo}" --out "t.json"',
    "probe-tags": 'uv run {githubProbeHelper} tags --repo "{owner}/{repo}" --limit 1',
    "extractor": 'uv run {extractPublicApiHelper} --mode quick --tree-file t.json --follow --repo "{owner}/{repo}"',
    "docs": "uv run {detectDocsHelper} --repo-url '{source_repo}' > d.json",
    "docs-of-a-brief": 'uv run {detectDocsHelper} --brief "{brief_path}" > "d.json"',
    "record-sources": "uv run {detectDocsHelper} record-sources m.json --source-repo='{source_repo}'",
    "sources-of-a-brief": 'uv run {detectDocsHelper} record-sources m.json --brief "{brief_path}"',
    "list-at-head": LIST.replace("{source_ref}", "HEAD"),
    "list-unquoted": "gh api repos/{owner}/{repo}/git/trees/{branch}?recursive=1 --jq '.tree[] | .path'",
    "contents": "gh api 'repos/{owner}/{name}/contents/{path}'",
    "contents-bound": "gh api --hostname github.com 'repos/{github_repo}/contents/{path}'",
    "readme": "gh api repos/{owner}/{repo}/readme",
    "raw": "curl -sL https://raw.githubusercontent.com/{owner}/{repo}/HEAD/{path}",
    "list-tree": "gh_bridge.list_tree(owner, repo, branch)",
    "list-tree-bare": "gh_bridge.list_tree(owner, repo)",
    "read-file": "gh_bridge.read_file(owner, repo, path)",
    "read-file-bound": "gh_bridge.read_file(github_repo, path)",
    "list-tree-bound": "gh_bridge.list_tree(github_repo, branch)",
    "read-file-branch": "gh_bridge.read_file(owner, repo, path, branch)",
}
NAMED = {  # reads at a ref, and sentences that read nothing
    "fetch": f"{LIST} | {FETCH}",
    "double-quotes": f"{LIST} | {FETCH}".replace("--ref='{source_ref}'", '--ref="{source_ref}"'),
    "a-space": f"{LIST} | {FETCH}".replace("--ref='", "--ref '"),
    "a-second-probe": "uv run {githubProbeHelper} tree --repo \"{owner}/{repo}\" --ref='{source_ref}' --out \"t2.json\"",
    "probe-repo": 'uv run {githubProbeHelper} repo --repo "{url}" --timeout 20',
    "probe-tree-of-a-skill": 'uv run {githubProbeHelper} tree --metadata "{skill_package}/metadata.json" --out "t.json"',
    "docs-of-a-brief": 'uv run {detectDocsHelper} --brief "{brief_path}" [--at-target-ref] > "d.json"',
    "contents": "gh api 'repos/{owner}/{repo}/contents/{path}?ref={source_ref}'",
    "raw": "curl -sL https://raw.githubusercontent.com/{owner}/{repo}/{source_ref}/{path}",
    "list-tree": "gh_bridge.list_tree(owner, repo, source_ref)",
    "read-file": "gh_bridge.read_file(github_repo, path, source_commit)",
    "a-name": "gh_bridge.read_file",
}


@pytest.mark.parametrize("form", NAMELESS)
def test_the_scan_sees_a_read_without_a_ref(form):
    assert list(_without_ref({"a/b.md": f"Read it with `{NAMELESS[form]}`.\n"}).values()), form
    assert list(_without_ref({"a/b.md": f"```bash\n{NAMELESS[form]}\n```\n"}).values()), form


@pytest.mark.parametrize("form", NAMED)
def test_the_scan_takes_a_read_at_a_ref_as_it_is_written(form):
    files = {"a/b.md": f"Read it with `{NAMED[form]}`.\n"}
    assert (_without_ref(files), _at_another_ref(files)) == ({}, [])


def test_the_scan_reads_the_ref_a_sentence_adds_to_its_command():
    bare = FETCH.replace("--ref='{source_ref}' ", "")
    assert _without_ref({"a/b.md": f"Run `{bare}` with `--ref='{{source_ref}}'` added.\n"}) == {}
    assert _without_ref({"a/b.md": f"Run `{bare}`. Then pass `--ref='{{source_ref}}'` to the next one.\n"})
    assert _without_ref({"a/b.md": f"Run `{bare}`, then `{FETCH}`.\n"})


def test_the_scan_pairs_a_fetch_with_a_list_made_on_another_line():
    other = FETCH.replace("{source_ref}", "{analysis_ref}")
    probe = "uv run {githubProbeHelper} tree --repo \"{owner}/{repo}\" --ref='{analysis_ref}' --out \"{run_dir}/tree.json\""
    by_file = other.replace("--tree-file -", '--tree-file "{run_dir}/tree.json"')
    for files, wrong in (({"a/b.md": f"`{LIST}`\n\nLater: `{FETCH}`\n"}, 0),
                         ({"a/b.md": f"`{LIST}`\n\nLater: `{other}`\n"}, 1),
                         ({"a/b.md": f"`{LIST} | {other}`\n"}, 1),
                         ({"a/b.md": f"Later: `{FETCH}`\n"}, 0),
                         ({"a/b.md": f"`{probe}`\n", "a/c.md": f"`{by_file}`\n"}, 0),
                         ({"a/b.md": f"`{probe}`\n", "a/c.md": f"`{by_file}`\n".replace("{analysis_ref}", "{source_ref}")}, 1),
                         ({"a/b.md": f"`{probe}`\n", "z/c.md": f"`{by_file}`\n"}, 1)):
        assert len(_at_another_ref(files)) == wrong, files


# --------------------------------------------------------------------------
# The pins: the sentence that carries the ref
# --------------------------------------------------------------------------

PINS = {
    # Quick tier, and the strategy a failed clone falls back to
    "strategy": (SHARED + "extraction-patterns.md",
                 "2. Read each file that defines public API, locally or, with no local tree, with " + READ_FILE +
                 ": the ref the file list was read at\n"),
    "failed-clone": (CREATE + "remote-source-access.md",
                     "bind `source_ref` ← `source_ref` when it is not null and as **The Ref Without Git** below says otherwise, and extract "
                     "with the Quick tier strategy in §4. Every later read of the source lists and reads its files at that `source_ref` (" + READ_FILE +
                     "), the ref metadata.json records."),
    "failed-clone-list": (CREATE + "remote-source-access.md",
                          "When §2 built the filtered file list already (a `component-library` brief), build it again at that ref, since "
                          "§2 listed the default branch: §5 records its count as `files_scanned`. When that call fails, warn and keep "
                          "the first list instead of halting."),
    "entry-points": (SHARED + "entry-points-by-hand.md",
                     "a remote source has none: find them with the reads below, each at `{source_ref}` as this list is (" +
                     READ_FILE + ").\n"),
    "component-library": (CREATE + "component-extraction.md",
                          "At Quick tier, and at any tier with no local tree, no recipe runs: read the shapes the steps below name "
                          "from source, as T1-low. With no local tree, read each file at `{source_ref}`, as Phase 1's file list is (" +
                          READ_FILE + "). Otherwise, at Forge, Forge+ and Deep tiers, run"),
    "load-brief": (CREATE + "load-brief.md",
                   "Bind `{branch}` ← its `default_branch` (`HEAD` when null), never the brief's `target_ref`: step 3's helper reads that "
                   "ref from the brief itself."),
    "component-by-eye": (CREATE + "component-extraction.md", "an entry below for each export read by eye (as Phase 4 says), the list"),
    "quick-list": (CREATE + "extract.md",
                   "by step 1 of `{entryPointsByHandData}`. A Quick-tier source on github.com is listed at `HEAD`, whatever `source_ref` "
                   "the brief holds."),
    "bridge-note": (SHARED + "extraction-patterns.md",
                    "`gh_bridge.*` local file reads or the `read_file` row of `knowledge/tool-resolution.md`, which has the full table."),
    "degradation": (SHARED + "tier-degradation-rules.md",
                    "- Extraction proceeds using Quick tier strategy (source reading via gh_bridge at `source_ref`, the ref the run "
                    "records, or direct file I/O; see `knowledge/tool-resolution.md`)\n"),
    "tool-row": (RESOLUTION,
                 "| `gh_bridge`  | `read_file(github_repo, path, ref)` | `skf-github-fetch.py --ref='{ref}'` with the paths in a "
                 "`--patterns-file` | the same call  | the same call "),
    "tool-path": (RESOLUTION, "with `{githubFetchHelper}` ← {project-root}/_bmad/skf/scripts/skf-github-fetch.py and the paths written"),
    "tool-note": (RESOLUTION,
                  "Always pass the ref the step names (`source_ref` in Create Skill): a call without one reads the default branch, which can hold "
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
                      "When neither `source_commit` nor `source_ref` names a ref (null, empty, `HEAD` or `local`), or it cannot be "
                      "read there, read the default branch instead (`--ref=HEAD` in both calls) and say so on the **Impact** line of the report's Access Degradation Notice: its exports can be another "
                      "version's. A tool that reads an index of the repository cannot choose a ref, so its read counts as one of the "
                      "default branch. Set `analysis_confidence: remote-only`."),
    # Brief Skill's auto path: the docs of the version the skill is built from
    "auto-docs-ref": ("skf-brief-skill/references/step-auto-brief.md",
                      "Pass `--at-target-ref` when the brief holds a `target_ref` and the run's `tier`, which preflight.md bound with any "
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
    [call] = re.findall(r"gh api --hostname github\.com '[^'`]*' --jq '[^'`]*' \| uv run \{githubFetchHelper\} [^`\n]*", _read(rel))
    return call


def _type(call: str, ref_name: str, ref: str, tmp_path: Path, module, monkeypatch, capsys) -> tuple[int, dict, Path]:
    """`call` with its placeholders filled, its listing read from GITHUB and its fetch run by the helper."""
    dest, paths = tmp_path / "files", tmp_path / "paths.txt"
    paths.write_text(PATHS, encoding="utf-8")
    call = re.sub(r'--dest "[^"]*"', f'--dest "{dest.as_posix()}"', call)
    call = re.sub(r'--patterns-file "[^"]*"', f'--patterns-file "{paths.as_posix()}"', call)
    call = call.replace("{githubFetchHelper}", "skf-github-fetch.py").replace("{github_repo}", "acme/lib")
    call = call.replace(ref_name, ref)
    assert "{" not in call, call
    words = shlex.split(call)
    pipe = words.index("|", words.index("--jq") + 2)
    listed = re.fullmatch(r"repos/acme/lib/git/trees/(.+)\?recursive=1", words[4]).group(1)
    # for a ref the repository has not, `gh api` prints the answer's body as it is, whatever the --jq
    listing = "".join(f"{path}\n" for path in GITHUB.get(listed, {})) or '{"message":"Not Found","status":"404"}'
    monkeypatch.setattr(sys, "stdin", io.StringIO(listing))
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


def _ref_command() -> str:
    """The command remote-source-access.md gives a run whose clone failed."""
    [command] = [line for line in _read(CREATE + "remote-source-access.md").splitlines()
                 if line.startswith("uv run {sourceTreeHelper} ref ")]
    return command


@pytest.fixture
def without_git(monkeypatch, tmp_path, capsys):
    """Type the documented command for a brief, with a GitHub that has GITHUB's refs and git out of reach: a function
    from the brief's fields, or a chosen tag, to (exit code, JSON)."""
    trees = _load("skf-source-tree.py")
    probe = trees._github_probe()
    tags = [ref for ref in GITHUB if ref.lstrip("v")[0].isdigit() and ref != COMMIT or "@" in ref]

    def gh(*args):
        if args[-1] == "repos/acme/lib/tags?per_page=100":
            return "ok", json.dumps([{"name": tag, "commit": {"sha": COMMIT}} for tag in tags]), ""
        if args[-1] == "repos/acme/lib":
            return "ok", "{}", ""
        named = re.fullmatch(r"repos/acme/lib/git/matching-refs/(tags|heads)/(.+)", args[-1])
        if named:
            kind, name = named.group(1), urllib.parse.unquote(named.group(2))
            there = [ref for ref in GITHUB if ref.startswith(name) and (ref in tags) == (kind == "tags")]
            return "ok", json.dumps([{"ref": f"refs/{kind}/{ref}"} for ref in there]), ""
        ref = urllib.parse.unquote(re.fullmatch(r"repos/acme/lib/git/trees/([^/?]+)", args[-1]).group(1))
        return ("ok", json.dumps({"tree": []}), "") if ref in GITHUB else ("not-found", "", "gh: Not Found (HTTP 404)")

    monkeypatch.setattr(probe, "_gh", gh)
    monkeypatch.setattr(probe, "_api", lambda path: pytest.fail(f"asked the API for {path}"))
    monkeypatch.setattr(probe, "_git", lambda *args: pytest.fail(f"ran git {args}"))
    monkeypatch.setattr(trees, "_github_probe", lambda: probe)

    def run(chosen: str | None = None, **fields) -> tuple[int, dict]:
        brief = tmp_path / "skill-brief.yaml"
        brief.write_text(json.dumps({"name": "lib", "version": "3.0.0", "source_repo": "https://github.com/acme/lib", **fields}),
                         encoding="utf-8")
        command = _ref_command().replace("{brief_path}", brief.as_posix())
        if chosen:
            command += f" --target-ref='{chosen}'"
        assert "{" not in command.replace("{sourceTreeHelper}", ""), command
        code = trees.main(shlex.split(command)[3:])
        return code, json.loads(capsys.readouterr().out)

    return run


@pytest.mark.parametrize("fields, ref, status", [
    ({"target_ref": "release/1.2"}, "release/1.2", "target-ref"),
    ({"target_ref": COMMIT}, COMMIT, "target-ref"),
    ({"version": "1.2.0"}, "v1.2.0", "matched"),
    ({"version": "9.9.9"}, "HEAD", "fallback-head"),
    ({"target_ref": "gone", "version": "1.2.0"}, "v1.2.0", "matched"),
])
def test_a_failed_clone_reads_the_ref_the_brief_names(fields, ref, status, without_git, fetch, tmp_path, monkeypatch, capsys):
    """The command the step gives, then the file read that follows it: the files are those of the version the brief names,
    where the run read the default branch's before."""
    code, found = without_git(**fields)
    assert (code, found["status"], found["source_ref"], found["tag_resolution"]["status"]) == (0, "found", ref, status)
    module, asked = fetch
    protocols = SHARED + "source-resolution-protocols.md"
    _code, result, dest = _type(_piped_call(protocols), CALLS[protocols], found["source_ref"], tmp_path, module, monkeypatch, capsys)
    assert result["ref"] == ref and {asked_ref for _reader, asked_ref, _path in asked} == {ref}
    assert (dest / "src" / "api.py").read_text(encoding="utf-8") == GITHUB[ref]["src/api.py"]


def test_several_tags_leave_the_choice_to_the_rule_that_never_halts(without_git):
    """A headless run takes the first candidate, by the one rule resolve's `ambiguous` has, and goes on."""
    code, found = without_git(target_version="1.2.0")
    assert (code, found["status"], found["source_ref"]) == (0, "ambiguous", None)
    candidates = found["tag_resolution"]["candidates"]
    assert candidates == ["v1.2.0", "@acme/lib@1.2.0"]
    code, chosen = without_git(chosen=candidates[0])
    assert (code, chosen["status"], chosen["source_ref"]) == (0, "found", "v1.2.0")
    section = _read(CREATE + "remote-source-access.md").split("### The Ref Without Git\n", 1)[1].split("\n## ", 1)[0]
    assert ("\n- **Several tags match** (`ambiguous`, exit 0): choose one and run this command again with it, as for resolve's "
            "`ambiguous` above.\n") in section
    assert section.startswith("\nresolve asks git for the ref, so it names none when git is not installed or cannot reach the "
                              "repository. GitHub can still tell which ref the brief means. From `{project-root}`, run:\n")
    assert ("Give this command the longest shell timeout too: the helper stops itself within 100 seconds and still prints its "
            "result.") in section
    assert "None of these outcomes halts the run." in section and "HALT" not in section
    # A choice made before resolve failed is not asked again, and what the command cannot answer still reads a ref.
    assert ("When this run made that choice already (**`ambiguous`** above), pass `--target-ref='{chosen}'` (`HEAD` for the default "
            "branch) too, which takes the place of the brief's ref and version.") in section
    assert ("\n- **`found`** (exit 0) **or `unavailable`** (exit 3: GitHub did not say, and its `source_ref` is `HEAD`): bind `source_ref` "
            "← `source_ref` and `tag_resolution` ← `tag_resolution`, display each entry of `warnings`, and `message` when it is not null, "
            "and report the outcome of `tag_resolution` as `{sourceResolutionData}` \"Tag Resolution\" says.\n") in section
    assert ("\n- **Any other outcome** (the helper is missing, the command exits 1 or 2, or it prints no JSON or `skipped`): bind `source_ref` ← `HEAD` and ⚠️ warn: \"Could not look for {the brief's `target_ref`, else "
            "its `target_version`, else its `version`} in `{source_repo}`, so this run reads `HEAD`, the default branch.\"\n") in section
    protocols = _read(SHARED + "source-resolution-protocols.md")
    assert ("When git cannot read a repository on github.com, the helper's `ref` subcommand picks the ref by the same rules from what GitHub "
            "answers, and prints the same `tag_resolution`: what this section says of resolve holds for it too. It gives a name, ") in protocols
    assert ("when a tag and a branch share it, resolve reads the tag, while here GitHub decides which of the two it reads.") in protocols
    assert protocols.count("- **`fallback-head`:** no tag matched (or, with `reason` `not-read`, GitHub did not say), and resolve read "
                           "`HEAD`. When no tag matched, the warning it printed names the nearest tags, or says why they are not known. ") == 2
    assert "resolve printed (`status: \"fallback-head\"`, `requested`, `reason`) in the in-context evidence-report payload" in protocols
    code, head = without_git(chosen="HEAD")
    assert (code, head["status"], head["source_ref"], head["message"]) == (0, "found", "HEAD", None)
    assert "Step 3 §2a then runs the same command again with the chosen tag (or `HEAD`) as `--target-ref`." in protocols
    assert "the commit the tree holds, or null when resolve read no tree\n" in protocols
    rule = _read(SHARED + "source-resolution-protocols.md").split("### Several Matching Tags\n", 1)[1].split("\n### ", 1)[0]
    assert "**GATE [default: first candidate]**" in rule and "HALT" not in rule


@pytest.mark.parametrize("given", [True, False], ids=["target-ref", "no-target-ref"])
def test_the_auto_brief_detects_the_docs_of_the_target_ref(given, tmp_path, monkeypatch, capsys):
    """Brief Skill's auto path, its command typed with and without the optional `--at-target-ref`: the README and docs/ are those of
    the brief's target_ref, or of the default branch, and a ref with a `release` segment keeps its docs/ page."""
    [command] = [line for line in _read("skf-brief-skill/references/step-auto-brief.md").splitlines()
                 if line.startswith("uv run {detectDocsHelper} --brief ")]
    flag = "[--at-target-ref] "
    assert command.count(flag) == 1
    brief = tmp_path / "skill-brief.yaml"
    brief.write_text(json.dumps({"source_repo": "https://github.com/acme/lib", "target_ref": "release/1.2"}), encoding="utf-8")
    command = command.replace(flag, flag.strip("[] ") + " " if given else "").split(" > ")[0].replace("{brief_path}", brief.as_posix())
    module = _load("skf-detect-docs.py")
    pages = {f"repos/acme/lib/contents/docs{query}": json.dumps(
        [{"name": "guide.md", "download_url": f"https://raw.githubusercontent.com/acme/lib/{ref}/docs/guide.md"}])
        for query, ref in (("", "main"), ("?ref=release%2F1.2", "release/1.2"))}
    asked: list[str] = []
    monkeypatch.setattr(module, "_check_gh_available", lambda: True)
    monkeypatch.setattr(module, "_gh_api_error", lambda _path: None)
    monkeypatch.setattr(module, "_fetch_and_hash", lambda _url: None)
    monkeypatch.setattr(module, "_run_gh", lambda args: asked.append(args[1]) or pages.get(args[1]))
    monkeypatch.setattr(sys, "argv", ["skf-detect-docs.py", *shlex.split(command)[3:]])
    assert module.main() == 0
    ref, query = ("release/1.2", "?ref=release%2F1.2") if given else ("main", "")
    assert [entry["url"] for entry in json.loads(capsys.readouterr().out)] == [
        f"https://raw.githubusercontent.com/acme/lib/{ref}/docs/guide.md"]
    assert [path for path in asked if "/readme" in path or "/contents/" in path] == [
        f"repos/acme/lib/readme{query}", f"repos/acme/lib/contents/docs{query}"]
