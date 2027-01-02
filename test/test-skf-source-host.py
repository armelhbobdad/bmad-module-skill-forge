#!/usr/bin/env python3
"""A source is read from the host its address names, or the run stops.

An owner and a name are a repository only together with their host: `acme/widgets` on gitlab.com and on github.com are
two repositories. The steps cut an address down to `{owner}/{repo}` and asked GitHub for it, and `gh` asks the host it is
set up for. These tests hold the host on every read:

- the scans read each step under skills/ and each helper. A GitHub command takes `{github_repo}`, which only a helper's
  answer to the whole address fills and which is null for another host, or the whole address. `gh api` names its host.
- the runs type the documented commands for each form of an address, with two repositories of the same name, one on each
  host, whose files differ. No test reaches a network.
"""
from __future__ import annotations

import ast
import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SKILLS = REPO / "skills"
SCRIPTS = SKILLS / "bmod-skf" / "scripts"
CREATE = "skf-create-skill/references/"
BRIEF = "skf-brief-skill/references/"
SHARED = "bmod-skf/scripts/shared/references/"
RESOLUTION = "bmod-skf/scripts/knowledge/tool-resolution.md"


def _read(rel: str) -> str:
    return (SKILLS / rel).read_text(encoding="utf-8")


def _load(path: Path):
    spec = importlib.util.spec_from_file_location(path.stem.replace("-", "_") + "_source_host", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _files() -> dict[str, str]:
    """Each Markdown file under skills/, a command's backslash continuations joined."""
    return {path.relative_to(SKILLS).as_posix(): re.sub(r" *\\\n\s*", " ", path.read_text(encoding="utf-8"))
            for path in sorted(SKILLS.rglob("*.md"))}


# --------------------------------------------------------------------------
# The scans: no command takes a repository without its host
# --------------------------------------------------------------------------

# A command to its end: a `|` or a `;` inside quotes is part of an argument.
ARGS = r"(?:'[^'`\n]*'|\"[^\"`\n]*\"|[^'\"`|;\n])*"
# Where a command names a repository: the group is what it takes.
TAKES = {
    "gh api": r"\bgh api\b" + ARGS + r"?['\"]?/?\brepos/([^\s'\"`]+?)"
              r"(?=(?<=\{github_repo\})/|/(?:git|contents|readme|commits|tags|releases|pages|issues|pulls)\b|['\"`\s]|$)",
    "gh by name": r"\bgh (?!api\b)" + ARGS + r"?(?:--repo|-R)[= ]['\"]?([^\s'\"`]+)",
    "gh repo": r"\bgh repo (?:view|clone|fork|sync) ['\"]?([^\s'\"`-][^\s'\"`]*)",
    "helper": r"(?:skf-github-(?:fetch|probe)\.py|\{github(?:Fetch|Probe)(?:Helper)?\}|skf-extract-public-api\.py"
              r"|\{extractPublicApiHelper\}|\{publicApiExtractor\})[^`\n]*?--repo[= ]['\"]?([^\s'\"`\]]+)",
    "docs or pins": r"--repo-url[= ]['\"]?([^\s'\"`\]]+)",
    "gh_bridge": r"\b(?:list_tree|read_file)\(([^)]*?)(?:, (?:path|ref|source_ref|branch)\b[^)]*)?\)",
    "raw": r"raw\.githubusercontent\.com/([^\s'\"`]+)",
    "git or curl": r"\b(?:git|curl|wget) " + ARGS + r"?['\"]?https://(?:api\.)?github\.com/(?:repos/)?([^\s'\"`]+?)"
                   r"(?:\.git)?(?=['\"`\s]|$)",
}
# An owner and a name side by side in any command, whatever its options. Behind `{host}/` they are SKF's own clone.
COMMAND = r"(?<![\w/.-])(?:gh|git|curl|wget|uv run|python3?) " + ARGS
SIDE_BY_SIDE = r"(?<!\{host\}/)(\{(?:owner|org)\}/\{(?:repo|name)\})"
# What a command may take: the value a helper gave for the whole address, the whole address (Analyze Source's
# `{clone_url}` is the one git reads), or a folder (`{project_path}`).
# `{described_repo}` is the one seed of a description that a documentation-only brief asks GitHub for.
BOUND = {"{github_repo}", "github_repo", "github.com/{github_repo}", "https://github.com/{github_repo}", "{source_repo}", "{url}",
         "{clone_url}", "{project_path}", "{healthCheckOwnerRepo}", "{healthCheckRepo}", "{described_repo}"}
# The steps that take an owner and a name apart, with the reason.
APART = {
    "skf-quick-skill/references/resolve-target.md": "parse-target gave the two, and only for a github.com target",
    "skf-quick-skill/references/quick-extract.md": "the same two, from step 1",
}


def _taken(files: dict[str, str]) -> list[tuple[str, str, str]]:
    return ([(rel, form, m.group(1)) for rel, text in files.items() for form, pattern in TAKES.items()
             for m in re.finditer(pattern, text, re.MULTILINE)]
            + [(rel, "side by side", m.group(1)) for rel, text in files.items() for command in re.finditer(COMMAND, text)
               for m in re.finditer(SIDE_BY_SIDE, command.group(0))])


def _hostless(files: dict[str, str]) -> list[tuple[str, str]]:
    """Each `gh` command that names no host: a call for a repository, or for the login that owns it (`user` and an option:
    a warning that only names the call has none)."""
    calls = [(rel, m.group(0)) for rel, text in files.items() for m in re.finditer(r"\bgh api " + ARGS, text)]
    loose = [(rel, call) for rel, call in calls if re.search(r"\brepos/|\buser --|\bgraphql\b", call)
             and not re.search(r"--hostname[= ]github\.com\s", call) and "{healthCheckHostFlag} " not in call]
    # `gh search` has no option for a host: it follows the variable. Any other command takes the host before the owner.
    return loose + [(rel, m.group(0)) for rel, text in files.items()
                    for m in re.finditer(r"(?<!GH_HOST=github\.com )\bgh search " + ARGS, text)
                    ] + [(rel, m.group(0)) for rel, text in files.items()
                         for m in re.finditer(r"\bgh (?!api\b|search\b)" + ARGS, text)
                         if re.search(r"(?<!github\.com/)\{github_repo\}", m.group(0))]


def test_every_command_takes_a_repository_with_its_host():
    files = _files()
    loose = sorted({(rel, form, value) for rel, form, value in _taken(files) if value not in BOUND and rel not in APART})
    assert loose == [], "take {github_repo}, which a helper gives for the whole address, or the whole address"
    assert {rel for rel, _form, value in _taken(files) if value not in BOUND} == set(APART), "APART names a step that is fixed"
    assert _hostless(files) == [], "`gh api` follows GH_HOST or the only login it has: add --hostname github.com"
    # The scan sees each form in the steps that hold it.
    seen = {(rel, form) for rel, form, _value in _taken(files)}
    assert seen >= {(RESOLUTION, "gh api"), (RESOLUTION, "helper"), (RESOLUTION, "gh_bridge"),
                    (CREATE + "component-extraction.md", "gh api"),
                    (SHARED + "entry-points-by-hand.md", "gh api"), (SHARED + "source-resolution-protocols.md", "helper"),
                    (BRIEF + "analyze-target.md", "helper"), (BRIEF + "analyze-target.md", "git or curl"),
                    (BRIEF + "analyze-target.md", "docs or pins"), (BRIEF + "headless-args.md", "gh api"),
                    ("bmod-skf/scripts/shared/health-check-findings.md", "gh by name"),
                    ("skf-quick-skill/references/quick-extract.md", "side by side")}


@pytest.mark.parametrize("command", [
    "gh api 'repos/{owner}/{repo}/git/trees/{source_ref}?recursive=1'", "gh api repos/{owner}/{repo} --jq .description",
    "gh api --hostname github.com 'repos/{owner}/{repo}/commits/{source_ref}'", "gh api --paginate repos/{org}/{name}/tags",
    "uv run {githubFetchHelper} --repo \"{owner}/{repo}\" --ref='{source_ref}' --tree-file - a.py",
    "uv run {githubFetchHelper} --ref='{source_ref}' --tree-file - --repo={owner}/{repo} a.py",
    "uv run {project-root}/_bmad/skf/scripts/skf-github-probe.py tree --repo {owner}/{repo} --ref=v1",
    "uv run {extractPublicApiHelper} --mode quick [--repo \"{owner}/{repo}\" --ref='{analysis_ref}']",
    "uv run {validatePinsHelper} --repo-url \"https://github.com/{owner}/{repo}\" --pin='1'",
    "gh_bridge.read_file(owner, repo, path, source_ref)", "gh_bridge.list_tree(owner, repo, branch)",
    "curl -sL https://raw.githubusercontent.com/{owner}/{repo}/{source_ref}/{path}",
    "git clone --depth 1 \"https://github.com/{owner}/{repo}.git\" \"{run_dir}/clone\"",
    "gh api --jq '.tree[] | .path' 'repos/{org}/{name}/git/trees/HEAD?recursive=1'",
    "gh api -H 'Accept: x|y' repos/{owner}/{repo}/readme?ref={source_ref}", "gh repo view {owner}/{repo} --json defaultBranchRef",
    "gh repo clone {name_of_the_source} \"{run_dir}/clone\"", "gh release list --limit 5 --repo {name_of_the_source}",
    "gh release list -R {owner}/{repo}", "git ls-remote \"https://github.com/{name_of_the_source}\" HEAD",
    "git -C \"{run_dir}\" fetch 'https://github.com/{owner}/{repo}.git' HEAD", "curl -sL https://api.github.com/repos/{name_of_the_source}",
    "curl -H 'Accept: x|y' https://github.com/{owner}/{repo}/raw/HEAD/README.md",
    "uv run {fetchTemporalHelper} --title 'a; b' {owner}/{repo}",
])
def test_the_scan_sees_a_repository_without_its_host(command):
    for text in (f"Read it with `{command}`.\n", f"```bash\n{command}\n```\n"):
        assert [value for _rel, _form, value in _taken({"a/b.md": text}) if value not in BOUND], text


@pytest.mark.parametrize("command", [
    "gh release list --repo 'github.com/{github_repo}'", "gh repo view github.com/{github_repo} --json defaultBranchRef",
    "gh api --hostname github.com 'repos/{github_repo}/branches'", "gh api --hostname=github.com 'repos/{github_repo}/languages'",
    "gh api --hostname github.com 'repos/{github_repo}/compare/{a}...{b}'", "gh api --hostname github.com repos/{github_repo}",
])
def test_the_scan_takes_a_repository_with_its_host(command):
    files = {"a/b.md": f"Run `{command}`.\n"}
    taken = [value for _rel, _form, value in _taken(files)]
    assert taken and set(taken) <= BOUND and _hostless(files) == []


@pytest.mark.parametrize("command, named", [
    ("gh api 'repos/{github_repo}/git/trees/{ref}?recursive=1'", False), ("gh api user --jq .login", False),
    ("gh api --hostname github.com 'repos/{github_repo}/commits/{ref}'", True),
    ("gh api --hostname github.com user --jq .login", True), ("gh api --hostname=github.com user --jq .login", True),
    ("gh api --hostname=github.com.example.com 'repos/{github_repo}/tags'", False),
    ("gh api {healthCheckHostFlag} -X POST repos/{healthCheckOwnerRepo}/issues/{N}/reactions", True),
    ("gh api --hostname {host} 'repos/{github_repo}/tags'", False), ("gh api user failed", True),
    ("gh search issues --repo {github_repo} parse", False),
    ("gh api --jq '.tree[] | .path' 'repos/{github_repo}/git/trees/{ref}?recursive=1'", False),
    ("gh api graphql -f query='query{repository(owner:\"acme\",name:\"widgets\"){id}}'", False),
    ("gh repo view {github_repo} --json defaultBranchRef", False), ("gh release list --repo '{github_repo}'", False),
    ("gh release list --repo 'github.com/{github_repo}'", True), ("gh issue list --repo {healthCheckRepo} --state open", True),
])
def test_the_scan_sees_a_call_that_names_no_host(command, named):
    assert _hostless({"a/b.md": f"Run `{command}`.\n"}) == ([] if named else [("a/b.md", command)])


def test_the_scan_takes_a_search_with_its_host():
    assert _hostless({"a/b.md": "Run `GH_HOST=github.com gh search issues --repo {github_repo} parse`.\n"}) == []


def test_the_scan_leaves_skfs_own_clone_alone():
    text = "Run `git -C \"{workspace_root}/repos/{host}/{owner}/{repo}\" rev-parse HEAD`.\n"
    assert _taken({"a/b.md": text}) == []


# Every place that fills `{github_repo}`, and what with. A new one has to give a helper the whole address.
FILLED = {
    CREATE + "load-brief.md": ["Bind `{github_repo}` ← null first", "bind `{github_repo}` ← its `repo`"],
    BRIEF + "headless-args.md": ["bind `{github_repo}` ← its `owner` and `repo` joined with a `/`"],
    BRIEF + "analyze-target.md": ["`{github_repo}` ← its `owner` and `repo` joined with a `/`"],
}
# Every sentence that says what the value is, or takes its owner. The rest only ask whether it is set or null.
SAID = {
    BRIEF + "headless-args.md": ["Compare it with the owner in `{github_repo}`, both lower-cased"],
    BRIEF + "analyze-target.md": ["`{github_repo}` is the `owner/repo` of a target on github.com, the one value",
                                  "go on under **For local paths** with that folder. `{github_repo}` stays as it is, the folder's "
                                  "listing replaces `{run_dir}/tree.json`"],
    RESOLUTION: ["`{github_repo}` is the `repo` (`owner/repo`) that `skf-github-probe.py` prints for the source's whole address, or "
                 "`skf-resolve-package.py parse-target` for a Brief Skill target. It is null for a source that is not on github.com, "
                 "and then no `gh_bridge` row runs:"],
    SHARED + "entry-points-by-hand.md": ["`{github_repo}` is the `owner/repo` create-skill's step 1 bound"],
}
ASKED = r"`\{github_repo\}`(?: is (?:null|set)\b| null\b)"


def _said(text: str) -> int:
    """How many times a text says what `{github_repo}` is, in any words."""
    return text.count("`{github_repo}`") - len(re.findall(ASKED, text))


@pytest.mark.parametrize("sentence, said", [
    ("When null, bind `{github_repo}` ← the last two parts of `{source_repo}`.", 1),
    ("When it is null, set `{github_repo}` to the last two parts of `{source_repo}`.", 1),
    ("`{github_repo}` is the owner and the name in `{source_repo}`.", 1), ("Take `{github_repo}` from the URL.", 1),
    ("When `{github_repo}` is null, halt.", 0), ("Leave `{github_repo}` null and go on.", 0),
])
def test_the_scan_sees_a_sentence_that_fills_the_repository(sentence, said):
    assert _said(sentence) == said


def test_only_a_helpers_answer_to_the_whole_address_fills_the_repository():
    files = _files()
    listed = {rel: [*FILLED.get(rel, []), *SAID.get(rel, [])] for rel in {*FILLED, *SAID}}
    assert {rel: _said(text) for rel, text in files.items() if _said(text)} == {rel: len(all_) for rel, all_ in listed.items()}, (
        "a helper's answer to the whole address fills {github_repo}: add a sentence that says so to FILLED or SAID")
    for rel, sentences in SAID.items():
        for sentence in sentences:
            assert files[rel].count(sentence) == 1, (rel, sentence)
    for rel, bindings in FILLED.items():
        for binding in bindings:
            assert files[rel].count(binding) == 1, (rel, binding)
    load = files[CREATE + "load-brief.md"]
    assert load.index("Bind `{github_repo}` ← null first") < load.index("**If `source_type: \"docs-only\"`:** Skip source")
    assert 'uv run {githubProbeHelper} repo --brief "{brief_path}"\n' in load
    for rel in (BRIEF + "headless-args.md", BRIEF + "analyze-target.md"):
        assert files[rel].count('uv run {resolvePackageHelper} parse-target --local-first --target-file "{run_dir}/target.txt"') == 1


# The two helpers whose `_run_gh(["api", ...])` calls get their host in that one function, and the line that gives it.
THROUGH = {"skf-detect-docs.py": '["gh", args[0], "--hostname", GH_HOST, *args[1:]]',
           "skf-validate-pins.py": '["gh", args[0], "--hostname", "github.com", *args[1:]]'}


def _hostless_calls(name: str, code: str) -> list[int]:
    """The lines of each argument list for `gh api` that has no `--hostname` after `api`."""
    tree, inside = ast.parse(code), set()
    for node in ast.walk(tree):
        if name in THROUGH and isinstance(node, ast.Call) and ast.unparse(node.func) == "_run_gh":
            inside.update(id(arg) for arg in node.args)
    lines = []
    for node in ast.walk(tree):
        if isinstance(node, ast.List) and id(node) not in inside:
            words = [item.value if isinstance(item, ast.Constant) else ast.unparse(item) for item in node.elts[:3]] + [None] * 2
            command = words[1:] if words[0] in ("gh", "exe") else words
            if command[0] == "api" and command[1] != "--hostname":
                lines.append(node.lineno)
    return lines


@pytest.mark.parametrize("name, code, loose", [
    ("skf-new-helper.py", 'path = f"repos/{owner}/{repo}"\nsubprocess.run(["gh", "api", path])\n', [2]),
    ("skf-new-helper.py", '_run_gh(["api", f"repos/{owner}/{repo}"])\n', [1]),
    ("skf-new-helper.py", 'tree._run([exe, "api", "-H", "Accept: x", path])\n', [1]),
    ("skf-new-helper.py", 'tree._run([exe, "api", "--hostname", "github.com", path])\n', []),
    ("skf-detect-docs.py", '_run_gh(["api", path])\nsubprocess.run(["gh", "api", path])\n', [2]),
    ("skf-validate-pins.py", '_run_gh(["api", path])\nsubprocess.run(["gh", "api", path])\n', [2]),
])
def test_the_scan_sees_a_helper_that_names_no_host(name, code, loose):
    assert _hostless_calls(name, code) == loose


def test_every_helper_that_runs_gh_api_names_the_host():
    """`gh api` in a helper names its host at the call, or in the one function its calls go through. What a call takes makes
    no difference: a path can be in a variable."""
    assert {path.name: loose for path in sorted(SKILLS.rglob("*.py"))
            if (loose := _hostless_calls(path.name, path.read_text(encoding="utf-8")))} == {}
    for name, line in THROUGH.items():
        assert (SCRIPTS / name).read_text(encoding="utf-8").count(line) == 1, name
    assert _load(SCRIPTS / "skf-detect-docs.py").GH_HOST == "github.com"
    # `gh search` has no option for a host: the one helper that searches gives its calls the variable.
    searches = {path.name for path in SKILLS.rglob("*.py")
                if re.search(r"\"search\", \"(?:issues|prs|code|repos|commits)\"", path.read_text(encoding="utf-8"))}
    assert searches == {"skf-fetch-temporal.py"}
    temporal = _load(SCRIPTS / "skf-fetch-temporal.py")
    assert temporal.HOST == "github.com"
    assert (SCRIPTS / "skf-fetch-temporal.py").read_text(encoding="utf-8").count('timeout, {"GH_HOST": HOST})') == 1


@pytest.mark.parametrize("name, call", [
    ("skf-detect-docs.py", lambda m: m._run_gh(["api", "repos/o/r/readme", "--jq", ".x"])),
    ("skf-validate-pins.py", lambda m: m._run_gh(["api", "repos/o/r/tags", "--paginate"])),
    ("skf-detect-docs.py", lambda m: m._gh_api_error("repos/o/r")),
])
def test_the_helpers_ask_github_whatever_gh_is_set_up_for(name, call, monkeypatch):
    module, seen = _load(SCRIPTS / name), []
    monkeypatch.setenv("GH_HOST", "ghe.example.com")
    monkeypatch.setattr(module.subprocess, "run", lambda args, **_kw: seen.append(args) or subprocess.CompletedProcess(args, 0, "", ""))
    call(module)
    assert [args[:4] for args in seen] == [["gh", "api", "--hostname", "github.com"]] and seen[0][4].startswith("repos/o/r")


# --------------------------------------------------------------------------
# The runs: two repositories of the same name, one on each host
# --------------------------------------------------------------------------

GITLAB = "https://gitlab.com/acme/widgets"
GITHUB = "https://github.com/acme/widgets"
GIT_VARS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_PREFIX", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY")


def _git(cwd: Path, *args: str) -> str:
    env = {k: v for k, v in os.environ.items() if k not in GIT_VARS}
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", *args],
                          cwd=cwd, env=env, check=True, capture_output=True, text=True, encoding="utf-8").stdout.strip()


@pytest.fixture
def hosts(tmp_path, monkeypatch):
    """gitlab.com and github.com as git sees them, each with an `acme/widgets` of its own, and SKF's folders in tmp_path."""
    config = []
    for host, name in (("gitlab", "open_lab"), ("github", "open_hub")):
        repo = tmp_path / host
        repo.mkdir()
        _git(repo, "init", "-q", "-b", "main")
        for ref, version in (("v1.0.0", "1.0.0"), ("main", "9.9.9")):
            (repo / "widgets.py").write_text(f"def {name}():\n    return '{version}'\n", encoding="utf-8")
            (repo / "pyproject.toml").write_text(f'[project]\nname = "widgets"\nversion = "{version}"\n', encoding="utf-8")
            _git(repo, "add", "-A")
            _git(repo, "commit", "-q", "-m", version)
            if ref != "main":
                _git(repo, "tag", ref)
        config += [f'[url "{repo.as_uri()}"]', f"\tinsteadOf = https://{host}.com/acme/widgets"]
    gitconfig = tmp_path / "gitconfig"
    gitconfig.write_text("\n".join([*config, "[protocol \"file\"]", "\tallow = always", ""]), encoding="utf-8")
    project = tmp_path / "project"
    project.mkdir()
    for key, value in {"GIT_CONFIG_GLOBAL": str(gitconfig), "SKF_WORKSPACE": str(tmp_path / "ws"), "HOME": str(tmp_path),
                       "USERPROFILE": str(tmp_path), "GIT_TERMINAL_PROMPT": "0"}.items():
        monkeypatch.setenv(key, value)
    for name in GIT_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(project)
    return tmp_path


def _command(rel: str, start: str) -> str:
    """The one command in the step `rel` that starts with `start`, its continuations joined."""
    [command] = re.findall(rf"^{re.escape(start)}[^\n]*", _files()[rel], re.MULTILINE)
    return command


def _probe(address: str, tmp_path: Path, monkeypatch, capsys) -> tuple[dict, list]:
    """load-brief.md's check, typed for a brief that names `address`, over probes that only note what they are asked."""
    module, asked = _load(SCRIPTS / "skf-github-probe.py"), []
    found, missing = ("ok", json.dumps({"private": False, "default_branch": "main"}), ""), ("not-found", "", "HTTP 404")
    for name, answer in (("_gh", found), ("_api", missing), ("_git", missing)):
        monkeypatch.setattr(module, name, lambda *args, _name=name, _answer=answer: asked.append((_name, args)) or _answer)
    brief = tmp_path / "skill-brief.yaml"
    brief.write_text(json.dumps({"name": "widgets", "source_repo": address}), encoding="utf-8")
    command = _command(CREATE + "load-brief.md", "uv run {githubProbeHelper} repo").replace("{brief_path}", brief.as_posix())
    module.main(shlex.split(command)[3:])
    return json.loads(capsys.readouterr().out), asked


# Each way GitHub, git or a person writes one address of github.com.
GITHUB_FORMS = [
    GITHUB, GITHUB + ".git", GITHUB + "/", "acme/widgets", "acme/widgets/", "acme/widgets.git", "github.com/acme/widgets",
    "https://www.github.com/acme/widgets", "https://github.com:443/acme/widgets", "github.com:443/acme/widgets",
    "git@github.com:acme/widgets.git", "org-14957082@github.com:acme/widgets.git", "github.com:acme/widgets.git",
    "github.com:8080/acme/widgets", "ssh://git@github.com/acme/widgets.git", "ssh://git@github.com:22/acme/widgets.git", "git@github.com:22/acme/widgets.git",
    "ssh://org-14957082@github.com/acme/widgets.git", "ssh://git@ssh.github.com:443/acme/widgets.git",
    "git@ssh.github.com:acme/widgets.git",
]


@pytest.mark.parametrize("address", GITHUB_FORMS)
def test_a_github_address_binds_its_repository(address, tmp_path, monkeypatch, capsys):
    """One grammar reads them all, for the probe of Create Skill and for the target of Brief Skill and Quick Skill."""
    result, asked = _probe(address, tmp_path, monkeypatch, capsys)
    assert (result["status"], result["repo"], result["default_branch"]) == ("ok", "acme/widgets", "main")
    assert asked and asked[0][0] == "_gh"
    resolver = _load(SCRIPTS / "skf-resolve-package.py")
    assert resolver.github_target(address) == {"owner": "acme", "repo": "widgets", "ref": None, "subdir": None}
    target = resolver.parse_target(address)
    assert (target["kind"], target["owner"], target["repo"], target["url"]) == ("github", "acme", "widgets", GITHUB)


def test_git_is_given_the_repository_the_probe_bound(hosts):
    """Create Skill binds `{github_repo}` by the GitHub grammar and reads the source by the address git takes: both name one
    repository. Two forms git has no reading for: it takes a number after `user@host:` as a folder, and a slash after
    `owner/repo` as a local path, so git reads neither, as before."""
    parse_remote = _load(SCRIPTS / "skf-source-tree.py").parse_remote
    other = {"acme/widgets/": None, "git@github.com:22/acme/widgets.git": ("github.com", ("22", "acme"), "widgets")}
    for address in GITHUB_FORMS:
        host, *rest = parse_remote(address) or (None,)
        if address in other:
            assert parse_remote(address) == other[address], address
        else:
            assert rest == [("acme",), "widgets"] and host in ("github.com", "www.github.com", "ssh.github.com"), address


@pytest.mark.parametrize("address", [
    "notgithub.com:acme/widgets", "git@github.com.example.com:acme/widgets.git", "https://ssh.github.com.example.com/acme/widgets",
    "gist@xgithub.com:acme/widgets", "example.com/x@github.com:acme/widgets", "https://example.com/github.com:acme/widgets",
    "gist.github.com:acme/widgets", "ssh://git@github.example.com:443/acme/widgets.git",
    # Host names are ASCII.
    "https://g\u0131thub.com/acme/widgets", "https://G\u0130THUB.COM/acme/widgets", "git@g\u0131thub.com:acme/widgets.git",
    "g\u0131thub.com:acme/widgets", "g\u0130thub.com/acme/widgets",
])
def test_a_host_that_only_looks_like_github_binds_nothing(address, tmp_path, monkeypatch, capsys):
    result, asked = _probe(address, tmp_path, monkeypatch, capsys)
    assert (result["cause"], result["repo"], asked) == ("invalid-repo", None, [])
    assert _load(SCRIPTS / "skf-resolve-package.py").parse_target(address)["kind"] != "github"
    docs, pins = _load(SCRIPTS / "skf-detect-docs.py"), _load(SCRIPTS / "skf-validate-pins.py")
    assert docs.parse_github_repo(address) is None
    assert docs._GITHUB_URL_RE.match(address) is None and pins._GITHUB_URL_RE.match(address) is None


@pytest.mark.parametrize("address, repo", [("git@github.com:22/widgets.git", "22/widgets"), ("github.com:443/widgets/", "443/widgets"),
                                           ("git@github.com:2222/widgets.git", "2222/widgets")])
def test_a_number_is_the_owner_when_only_a_name_follows(address, repo, tmp_path, monkeypatch, capsys):
    assert _probe(address, tmp_path, monkeypatch, capsys)[0]["repo"] == repo


@pytest.mark.parametrize("address, repo, ref", [
    ("git@github.com:123/widgets/tree/main", "123/widgets", "main"), ("git@github.com:123/widgets/issues/1", "123/widgets", None),
    ("git@github.com:22/acme/widgets/", "acme/widgets", None), ("git@github.com:22/acme/widgets.git/", "acme/widgets", None),
    ("git@github.com:22/acme/widgets?tab=readme", "22/acme", None), ("git@github.com:22/acme/widgets/tree/main", "22/acme", None),
    ("github.com:acme/widgets/tree/main", "acme/widgets", "main"), ("github.com:443/123/widgets", "123/widgets", None),
    ("github.com:443/acme/widgets/tree/main", None, None), ("github.com:123/widgets/tree/main", None, None),
    ("org-1@github.com:443/acme/widgets/tree/main", None, None), ("git@ssh.github.com:443/acme/widgets/issues/1", None, None),
    ("github.com:443/acme/widgets?tab=readme", None, None), ("github.com:443//acme/widgets", None, None),
])
def test_a_number_is_a_port_when_exactly_an_owner_and_a_name_follow(address, repo, ref):
    """With a page of the repository after them, only `git@github.com:` has always taken the number as the owner."""
    module = _load(SCRIPTS / "skf-resolve-package.py")
    found = module.github_target(address)
    assert (found and (f"{found['owner']}/{found['repo']}", found["ref"])) == (repo and (repo, ref))
    assert module.parse_target(address)["kind"] == ("github" if repo else "unparsed")


@pytest.mark.parametrize("address", ["https://github.com/acme", "github.com:acme", "https://www.github.com/", "github.com/acme",
                                     "ssh://git@ssh.github.com:443/acme", "git@ssh.github.com:acme"])
def test_a_github_address_with_no_repository_is_no_other_host(address, tmp_path, monkeypatch, capsys):
    """Brief Skill and Quick Skill ask for a repository then, and never say that the address is on another host."""
    assert _probe(address, tmp_path, monkeypatch, capsys)[0]["repo"] is None
    assert _load(SCRIPTS / "skf-resolve-package.py").parse_target(address)["kind"] == "unparsed"


@pytest.mark.parametrize("address", [GITLAB, GITLAB + ".git", "https://gitlab.com/group/sub/widgets", "gitlab.com/acme/widgets",
                                     "git@gitlab.com:acme/widgets.git", "https://git.example.com/acme/widgets.git",
                                     "https://ghe.example.com/acme/widgets", "ssh://git@ghe.example.com/acme/widgets"])
def test_another_host_binds_no_repository_and_asks_nothing(address, tmp_path, monkeypatch, capsys):
    result, asked = _probe(address, tmp_path, monkeypatch, capsys)
    assert (result["status"], result["cause"], result["repo"], asked) == ("unavailable", "invalid-repo", None, [])


def _run(script: str, *args: str, stdin: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SCRIPTS / script), *args], input=stdin, capture_output=True, text=True,
                          encoding="utf-8", timeout=120)


def _resolve(address: str, brief: Path) -> tuple[int, dict]:
    """remote-source-access.md's command, typed with `address`."""
    command = _command(CREATE + "remote-source-access.md", "uv run {sourceTreeHelper} resolve")
    command = command.replace(' [--hygiene-helper "{cccGitHygieneHelper}"]', "").replace("{source_repo}", address)
    command = command.replace("{brief_path}", brief.as_posix()).replace("{tree_timeout}", "60")
    assert "{" not in command.split("resolve", 1)[1], command
    done = _run("skf-source-tree.py", *shlex.split(command)[3:])
    return done.returncode, json.loads(done.stdout)


@pytest.mark.parametrize("version, ref, holds", [("1.0.0", "v1.0.0", "1.0.0"), (None, "HEAD", "9.9.9")])
def test_another_host_is_read_from_that_host(version, ref, holds, hosts):
    """The tree step 3 reads at every tier, and the list and the version a Quick-tier run takes from it as from a local
    folder: all of the repository the brief names, at the version it names."""
    brief = hosts / "brief.yaml"
    brief.write_text(f"name: widgets\nsource_repo: {GITLAB}\n" + (f"target_version: '{version}'\n" if version else "")
                     + "language: python\nscope:\n  type: full-library\n  include: ['**/*.py']\n", encoding="utf-8")
    code, out = _resolve(GITLAB, brief)
    assert (code, out["status"], out["source_ref"]) == (0, "ready", ref), out
    tree = Path(out["tree"])
    assert out["source_commit"] == _git(hosts / "gitlab", "rev-parse", f"{ref}^{{commit}}")
    assert (tree / "widgets.py").read_text(encoding="utf-8") == f"def open_lab():\n    return '{holds}'\n"
    assert Path(out["clone"]).relative_to(hosts / "ws").as_posix() == "repos/gitlab.com/acme/widgets"
    listed = _run("skf-extract-public-api.py", "--mode", "denominator", "--source-root", str(tree), "--brief", str(brief), stdin="{}")
    assert json.loads(listed.stdout)["files_in_scope_list"] == ["widgets.py"], listed.stderr
    read = _run("skf-extract-public-api.py", "--mode", "quick", "--language", "python", "--source-root", str(tree),
                "--resolve-version", "--package-name", "widgets")
    assert json.loads(read.stdout)["version"] == holds, read.stderr


def test_another_host_git_cannot_read_gives_the_halt_its_message(hosts):
    brief = hosts / "brief.yaml"
    brief.write_text(f"name: widgets\nsource_repo: {GITLAB}\ntarget_version: '1.0.0'\n", encoding="utf-8")
    config = hosts / "gitconfig"
    config.write_text(config.read_text(encoding="utf-8").replace("/gitlab\"", "/gone\""), encoding="utf-8")
    code, out = _resolve(GITLAB, brief)
    assert (code, out["status"], out["reason"], out["tree"]) == (3, "unavailable", "upstream-unreachable", None)
    assert out["message"]


@pytest.mark.parametrize("address", ["https://git.example.com/widgets.git", "https://git.example.com/widgets",
                                     "git.example.com/widgets", "git@git.example.com:/srv/git/widgets.git"])
def test_an_address_with_no_owner_ends_in_the_same_halt(address, hosts, tmp_path, monkeypatch, capsys):
    """No GitHub repository and none git is asked for: the run stops there, and never reads the address as a folder."""
    brief = hosts / "brief.yaml"
    brief.write_text(f"name: widgets\nsource_repo: {address}\ntarget_version: '1.0.0'\n", encoding="utf-8")
    code, out = _resolve(address, brief)
    assert (code, out["status"], out["skip_reason"], out["message"], out["tree"]) == (0, "skipped", "not-remote", None, None)
    assert _probe(address, tmp_path, monkeypatch, capsys)[0]["repo"] is None
    [skipped] = [line for line in _read(CREATE + "remote-source-access.md").splitlines() if line.startswith("- **`skipped`** (exit 0)")]
    halt = ("When `{github_repo}` is null and `{source_repo}` is no local folder, it is an address git cannot be given: halt as "
            "step 3 §2a says for a repository on another host that git could not read, with `{source_resolve_message}` = \"an "
            "address needs an owner and a name, as in `https://git.example.com/acme/widgets`, or for a path on an SSH server "
            "`ssh://git@git.example.com/srv/git/widgets.git`\". Otherwise treat it as the local source §2a describes.")
    assert skipped.endswith(halt)
    # Both forms the message shows are addresses git is given.
    parse_remote = _load(SCRIPTS / "skf-source-tree.py").parse_remote
    for form in ("https://git.example.com/acme/widgets", "ssh://git@git.example.com/srv/git/widgets.git"):
        assert parse_remote(form)[0] == "git.example.com" and parse_remote(form)[2] == "widgets"


def test_without_git_the_message_names_git(hosts, monkeypatch):
    """No git on the PATH, at Quick tier too: the halt says what is missing, and no other tool is tried."""
    brief, empty = hosts / "brief.yaml", hosts / "bin"
    brief.write_text(f"name: widgets\nsource_repo: {GITLAB}\ntarget_version: '1.0.0'\n", encoding="utf-8")
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    code, out = _resolve(GITLAB, brief)
    assert (code, out["status"], out["reason"], out["tree"]) == (3, "unavailable", "git-unavailable", None)
    assert out["message"].startswith("git is not installed")


HALT = ("**HARD HALT** (exit code 3, `source-not-found`, phase `extract`): \"Could not read `{source_repo}`: "
        "{source_resolve_message}. Skill Forge reads a repository on another host than github.com only through git. Clone it and "
        "set `source_repo` in the brief to that folder. {access} Then re-run create-skill.\" `{host}` is the host the address "
        "names, without a port, and `{access}` goes by the kind of address:\n\n"
        "- `https://`, or no scheme and a `/` after the host or its port: \"If `gh` is signed in to the host, `gh auth setup-git "
        "--hostname='{host}'` lets git read it too.\"\n"
        "- SSH (`ssh://`, or a `:` after the host as in `git@{host}:owner/name`): \"Or check that your SSH key has access to "
        "{host}. If `gh` is signed in to the host, you can also write the address in its `https://` form and run `gh auth "
        "setup-git --hostname='{host}'`, which has no effect on an SSH address.\"\n- Any other: leave it out.\n\n"
        "When `{source_resolve_status}` is `skipped`, leave `{access}` out. When `{source_resolve_reason}` is `git-unavailable`, "
        "leave it out too and put \"Install git, or clone the repository on another machine and set `source_repo` in the brief to "
        "a copy of that folder.\" in place of the \"Clone it\" sentence.\n")


def test_the_step_stops_when_git_cannot_read_another_host():
    """The halt comes before the words that degrade a github.com source to reading its files one by one, and a helper that
    is missing or fails ends there too."""
    text, extract = _read(CREATE + "remote-source-access.md"), _read(CREATE + "extract.md")
    [unavailable] = [line for line in text.splitlines() if line.startswith("- **`unavailable`** (exit 3)")]
    away = ("When `{github_repo}` is null, only git can read this source: "
            "halt as step 3 §2a says for a repository on another host that git could not read.")
    assert unavailable.index(away) < unavailable.index("Otherwise ⚠️ warn the user explicitly") < unavailable.index("gh_bridge.read_file")
    [failed] = [line for line in text.splitlines() if line.startswith("- **The helper is missing, or the command exits 1 or 2")]
    assert "continue as for `unavailable`, its halt included," in failed
    assert extract.count("\n**A repository on another host than github.com that git could not read** (") == 1
    assert extract.count("a repository of the same name on GitHub is another repository. " + HALT) == 1


def test_create_skill_goes_on_without_github_for_another_host_and_stops_for_no_address():
    """load-brief.md's three answers to the probe, whole and in this order: nothing stands between them or after them."""
    load = _read(CREATE + "load-brief.md")
    assert load.count("\n**If source_repo is a local path** (a folder that exists, a path that starts with `/`, `./`, `../` or `~`, or a "
                      "`file://` URL):\n- Verify path exists") == 1
    assert load.count("and give it the brief, from which it reads the address whole, never an owner and a name cut out of it:\n\n"
                      "```bash\nuv run {githubProbeHelper} repo --brief \"{brief_path}\"\n```\n") == 1
    assert load.count("\n**If source cannot be resolved:**\n**HARD HALT** (exit code 3, `source-not-found`, phase `load-brief`): \"Source "
                      "not found: `{source_repo}`. Verify the repository exists and is accessible.\"\n") == 1
    assert load.count(
        "\n- **`status` is `ok`:** bind `{github_repo}` ← its `repo`: every later GitHub command takes this value and no other. Bind "
        "`{branch}` ← its `default_branch` (`HEAD` when null), never the brief's `target_ref`: step 3's helper reads that ref from "
        "the brief itself.\n"
        "- **`cause` is `invalid-repo`, and the address names another host than github.com:** leave `{github_repo}` null, so that "
        "nothing in this run asks GitHub for the source, and bind `{branch}` ← `HEAD`. Step 3 reads the repository through git, at "
        "every tier, and halts when git cannot read it.\n"
        "- **Anything else:** the source cannot be resolved. HALT as below, with the helper's `message` (or its first stderr line) "
        "after the halt message.\n\n") == 1
    protocols = _read(SHARED + "source-resolution-protocols.md")
    assert protocols.count(
        "\n**When no tree can be read** (resolve prints `unavailable`, or does not finish), step 3 §2a warns the user and degrades "
        "this run to source reading (T1-low), with the Quick tier extraction strategy, at the ref the brief names when GitHub has "
        "it, when the source is on github.com, and halts for a source on another host, which only git reads.\n") == 1
    assert protocols.count("- **Remote source step 3 §2a resolves** (every one but a Quick-tier source on github.com)**:** the "
                           "`source_commit` resolve printed in step 3 §2a, the commit the tree holds") == 1


def test_the_halt_is_one_the_envelope_takes(tmp_path):
    """`source-not-found` from step 3's phase: the emitter derives exit code 3 and prints a line."""
    payload = {"phase": "extract", "halt_reason": "source-not-found", "reason": "Could not read the source.",
               "summary": {"halt_reason": "source-not-found", "evidence_report": None}}
    done = _run("skf-emit-result-envelope.py", "emit-halt", "--workflow", "skf-create-skill", "--run-dir", str(tmp_path),
                "--target", "stderr", stdin=json.dumps(payload))
    line = next(text for text in done.stderr.splitlines() if text.startswith("SKF_CREATE_SKILL_RESULT_JSON: "))
    envelope = json.loads(line.partition(": ")[2])
    assert (done.returncode, envelope["exit_code"], envelope["halt_reason"], envelope["phase"]) == (0, 3, "source-not-found", "extract")


@pytest.mark.parametrize("target, kind", [(GITLAB, "other-host"), ("gitlab.com/acme/widgets", "other-host"),
                                          ("git@gitlab.com:acme/widgets.git", "other-host"), (GITHUB, "github"),
                                          ("acme/widgets", "github"), ("./widgets", "local-path")])
def test_brief_skill_reads_its_target_by_one_rule(target, kind, tmp_path):
    """The interactive prompt, a headless run and a revised brief give parse-target the whole target. Another host ends a
    headless or a revised run with the halt reason a repository that cannot be read has always had."""
    (tmp_path / "target.txt").write_text(target, encoding="utf-8")
    command = _command(BRIEF + "headless-args.md", "uv run {resolvePackageHelper} parse-target").replace("{run_dir}", tmp_path.as_posix())
    out = json.loads(_run("skf-resolve-package.py", *shlex.split(command)[3:]).stdout)
    assert out["kind"] == kind
    assert (out["owner"], out["repo"]) == (("acme", "widgets") if kind == "github" else (None, None))


def test_brief_skill_halts_for_another_host():
    headless, analyze = _read(BRIEF + "headless-args.md"), _read(BRIEF + "analyze-target.md")
    words = "Brief Skill reads GitHub repositories and local folders. `{url}` is on `{host}`: clone it and "
    for text in (headless, analyze):
        [line] = [line for line in text.splitlines() if words in line]
        assert "--halt-reason target-inaccessible`, then HALT (exit code 3): \"**Error:** " + words in line
    # Before anything asks GitHub, and before the first command that takes the repository.
    assert headless.index(words) < headless.index("gh api --hostname github.com user") < headless.index("'repos/{described_repo}'")
    assert analyze.index(words) < analyze.index("--repo-url='https://github.com/{github_repo}'")
    [row] = [line for line in headless.splitlines() if line.startswith("| `target_repo` |")]
    assert ("HALT (exit 3, `halt_reason: \"target-inaccessible\"`) if §4 reads it as a repository on another host than github.com."
            in row)
    assert "\n- `other-host`: Brief Skill cannot read the repository. Emit the halt envelope first, `uv run " in headless
    assert ("\n**The target.** When `source_type` is `source` (no `docs-only`), write `target_repo` to `{run_dir}/target.txt` with a file "
            "write, never `echo`, and read it") in headless
    assert ("\n- Any other `kind`, a missing helper, or no JSON: leave `{github_repo}` null and go on. Step 2 reads the target as a "
            "local path.\n") in headless


def test_brief_skill_reads_the_target_before_it_chooses_how_to_analyze_it():
    """The check stands above both headings, so a target on another host reaches it. Every kind has its own way on, and a
    folder needs no helper."""
    analyze = _read(BRIEF + "analyze-target.md")
    section = analyze.split("### 1. Resolve Target Location\n", 1)[1]
    parse, github = section.split("\n**For GitHub URLs:**\n", 1)
    assert "\n**For local paths:** `{source_path}` is the path.\n" in github
    assert "\n**Read the target first, whatever it looks like.** " in parse and "\n**For " not in parse
    assert "write the target (in a ratify run, the brief's `source_repo`) to `{run_dir}/target.txt`" in parse
    assert ("A headless run read the target in step 1: go on under **For GitHub URLs** when `{github_repo}` is set, else under "
            "**For local paths**. In any other run,") in parse
    ways = [line for line in parse.splitlines() if line.startswith("- ")]
    assert [way.split(":", 1)[0] for way in ways] == ["- `github`", "- `other-host`", "- Any other `kind`", "- A missing helper, or no JSON"]
    assert ways[0].endswith("Go on under **For GitHub URLs**.")
    assert ways[1].startswith("- `other-host`: emit the halt envelope first, `uv run ") and "HALT (exit code 3)" in ways[1]
    assert ways[2] == "- Any other `kind`: leave `{github_repo}` null and read the target as a local path, under **For local paths**."
    assert ways[3].startswith("- A missing helper, or no JSON: read a target that is a folder as a local path, under **For local "
                              "paths**. For any other target, HALT as for `other-host`: ")


def test_an_ssh_alias_is_another_host_to_brief_skill():
    """Only the user's own SSH settings know what an alias points at, so the texts name the form to write instead."""
    parse = _load(SCRIPTS / "skf-resolve-package.py").parse_target
    assert (parse("git@github-work:owner/name.git")["kind"], parse("https://github.com/owner/name")["kind"]) == ("other-host", "github")
    for path in (REPO / "docs" / "troubleshooting.md", REPO / "changes" / "brief-skill-source-host.yaml",
                 REPO / "changes" / "create-skill-source-host.yaml"):
        if path.exists():  # A release folds the fragments into the changelog.
            text = path.read_text(encoding="utf-8")
            assert "`git@github-work:owner/name`" in text and "`https://github.com/owner/name`" in text, path.name


def test_the_login_and_the_description_are_asked_for_the_address_they_always_were():
    """Both probes move what a headless brief says of itself: an `official` skill can no longer be renamed headless."""
    lines = _read(BRIEF + "headless-args.md").splitlines()
    [login] = [line for line in lines if line.startswith("When `normalized.source_authority` is absent, ")]
    assert login == ("When `normalized.source_authority` is absent, `source_type` is `source`, `{github_repo}` is set and `target_repo` "
                     "starts with `https://github.com/`, probe the operator's login:")
    [description] = [line for line in lines if line.startswith("  2. ")]
    assert description == (
        "  2. The repository's own description, when `target_repo` starts with `https://github.com/`, in a `docs-only` run too. Read the "
        "target for this seed alone, with the file write and the command of §4's **The target**: when its `kind` is `github`, bind "
        "`{described_repo}` ← its `owner` and `repo` joined with a `/` and run `gh api --hostname github.com 'repos/{described_repo}' "
        "--jq .description` (5-second timeout). When it is not empty, log `\"info: description seeded from GitHub repo description\"`. "
        "For any other `kind`, a missing helper or no JSON, go on to 3: this seed never halts. A `docs-only` run leaves "
        "`{github_repo}` null, because step 2 goes by it.")
    assert {rel for rel, text in _files().items() if "{described_repo}" in text} == {BRIEF + "headless-args.md"}


def test_a_documentation_only_brief_is_described_by_its_repository(tmp_path):
    """The arguments take a GitHub target with `docs-only`, and the command of §4 gives its owner and name."""
    arguments = {"target_repo": GITHUB, "source_type": "docs-only", "skill_name": "widgets", "doc_urls": ["https://widgets.example.com/"]}
    checked = json.loads(_run("skf-validate-brief-inputs.py", stdin=json.dumps(arguments)).stdout)
    assert (checked["valid"], checked["warnings"], checked["normalized"]["source_type"]) == (True, [], "docs-only")
    (tmp_path / "target.txt").write_text(checked["normalized"]["target_repo"], encoding="utf-8")
    command = _command(BRIEF + "headless-args.md", "uv run {resolvePackageHelper} parse-target").replace("{run_dir}", tmp_path.as_posix())
    out = json.loads(_run("skf-resolve-package.py", *shlex.split(command)[3:]).stdout)
    assert (out["kind"], out["owner"], out["repo"]) == ("github", "acme", "widgets")


# The sites Quick Skill still searches the web for: each lists packages, and none hosts a repository.
PACKAGE_SITES = ["docs.rs", "rubygems.org", "packagist.org", "hex.pm", "nuget.org", "jsr.io", "mvnrepository.com", "search.maven.org",
                 "central.sonatype.com", "clojars.org", "pub.dev", "cocoapods.org", "hackage.haskell.org", "metacpan.org",
                 "cran.r-project.org", "yarnpkg.com"]
# Two sites list packages below one folder alone: lib.rs has pages for code on GitHub and GitLab too, `/gh/` and `/lab/`.
PACKAGE_FOLDERS = ["lib.rs/crates/", "deno.land/x/"]
CODE_HOSTS = ["github.com", "gitlab.com", "bitbucket.org", "codeberg.org", "git.sr.ht", "gitee.com"]


def _quick_tries() -> tuple[str, dict[str, str]]:
    """Quick Skill's §2, and the tries an input gets there before its redirect, by name."""
    route = _read("skf-quick-skill/references/resolve-target.md").split("### 2. Route by Kind")[1].split("\n### 3. ")[0]
    tries = route[route.index("they get one try first"):route.index("  The redirects:")]
    return route, {name: text for name, text in re.findall(r"^  - \*\*([^*]+):\*\* (.+?)(?=^  \S|\Z)", tries, re.M | re.S)}


def _listed(names: list[str]) -> str:
    return ", ".join(f"`{name}`" for name in names[:-1]) + f" or `{names[-1]}`"


def test_quick_skill_searches_the_web_for_package_sites_and_maven_coordinates_alone():
    route, tries = _quick_tries()
    assert list(tries) == ["A package page", "A Maven coordinate", "A Go module path"]
    assert tries["A package page"] == (
        f"an `other-host` input written with no scheme whose `host` is {_listed(PACKAGE_SITES)} (`www.` before it or not) names a "
        f"package, and so does one below {_listed(PACKAGE_FOLDERS)}. Take the input as `package_name` and run the web-search step of "
        "§3's `fallthrough` branch.\n")
    assert tries["A Maven coordinate"] == (
        "an `unparsed` input `<group>:<artifact>`, with or without a version after it, such as `com.google.guava:guava`, that holds "
        "no `/`, `\\` or `%`, does not end in `.git`, and whose `<group>` is neither an IP address nor a code host "
        f"({_listed(CODE_HOSTS)}, `www.` before it or not). Take `<group>:<artifact>` as `package_name` and run the same search. When "
        "it finds no repository, §3's \"Resolution failed\" message follows in place of a redirect. When a version follows it, "
        'log "the version `{version}` of a Maven coordinate is not used; auto-detecting it".\n')
    assert route.count("web-search step") == 1
    # The whole step: no other sentence speaks of a search, nor of the web by these words. The user is asked before one that
    # a registry nobody could read leads to.
    text = _read("skf-quick-skill/references/resolve-target.md")
    assert re.findall(r"[\w-]*search[\w-]*(?!\.maven)(?=(.{0,12}))", text, re.I) == [
        " step of §3'", ". When it fi", " and ask tha", ", and show t", ", and show §", " the web for", " also finds ",
        ", and HARD H", " before the ", " the web ins", " above.", " the file fo"]
    assert re.findall(r"(.{0,11})\b(?:web(?!.search)|internet|online|google(?!/|\.guava))\b(?=(.{0,12}))", text, re.I) == [
        ("search the ", ' for `"{pack'), ("Search the ", " instead · [")]
    resolver = _load(SCRIPTS / "skf-resolve-package.py")
    assert CODE_HOSTS == ["github.com", *resolver.CODE_HOSTS]
    for page in (*PACKAGE_SITES, *PACKAGE_FOLDERS):
        site = page.split("/")[0]
        assert [(out["kind"], out["host"]) for out in map(resolver.parse_target, (f"{page.strip('/')}/x", f"www.{site}/x"))] == [
            ("other-host", site), ("other-host", f"www.{site}")]


def test_quick_skill_asks_the_host_of_any_other_path_and_searches_for_none():
    """Whole paragraphs: a sentence added to one, a search among them, has to be added here too."""
    route, tries = _quick_tries()
    assert tries["A Go module path"] == (
        "any other `other-host` input, such as `go.uber.org/zap`. Quick Skill takes a GitHub repository for it only when the path's "
        "own host names it, so make no web search and ask that host:\n\n"
        "    ```bash\n"
        '    uv run {packageResolver} ask-module-host --target-file "{run_dir}/target.txt"\n'
        "    ```\n\n"
        '    On `status: "ok"` (exit 0), set, from the JSON, `resolved_url`, `owner` ← `repo_owner`, `repo` ← `repo_name` and '
        "`repo_name` ← `skill_name`; when its `target_version` is set, `target_version` ← it; and when `subdir`, the package's "
        "folder, is set and no scope hint was given, `scope_hint` ← `subdir`, which §4 looks up in the repository's files. When "
        '`version_query` is set, log "`{version_query}` names no release tag; auto-detecting the version". When `warning` is set, '
        "record it: write it to `{run_dir}/warning.txt` with a file write, then run `uv run {emitEnvelopeHelper} record --run-dir "
        "\"{run_dir}\" --warning \"$(cat \"{run_dir}/warning.txt\")\"`. Skip to §3a, then §4, as "
        'for `github`. On `status: "none"` (exit 1), show the `other-host` redirect. When its `reason` is `no-answer`, add to it: '
        '"The host of `{module_path}` gave no answer, so Quick Skill could not ask it for the repository. Try again later, or paste '
        'the GitHub URL."\n\n')
    before = route[route.index("- **`other-host`**, **`local-path`** or **`unparsed`**:"):route.index("  - **A package page:**")]
    assert before == (
        "- **`other-host`**, **`local-path`** or **`unparsed`**: quick-skill cannot resolve the input to a GitHub repository. Instead "
        "of a registry lookup that can only fail, show the redirect for its kind, then, in interactive mode, wait for new input and "
        "go back to §1b. Some of these inputs still lead to a repository on GitHub, so they get one try first, and the redirect is "
        "shown only when it gives none:\n\n")
    after = route[route.index("paste the GitHub URL.\"\n\n") + len("paste the GitHub URL.\"\n\n"):route.index("  The redirects:")]
    assert after == (
        "  Any other `unparsed` input `<host>:<path>` whose `<host>` is a host name or an IP address, such as "
        "`gitlab.com:acme/widgets` or `git.example.com:widgets.git`, is an address: make no web search, and show the `other-host` "
        "redirect for it, with the input as `{url}` and the part before the `:` as `{host}`. An input with `refused_ref` set, or "
        "whose `<host>` is `github.com` or ends in `.github.com`, keeps the `unparsed` redirect.\n\n")
    parse = _load(SCRIPTS / "skf-resolve-package.py").parse_target
    for address in ("gitlab.com:acme/widgets", "git.example.com:widgets.git", "192.168.1.5:widgets", "com.google.guava:guava",
                    "com.google.guava:guava:33.0.0-jre", "github.com:acme/", "github.com:acme/widgets/tree/a$b"):
        assert parse(address)["kind"] == "unparsed", address


def test_the_headless_halt_says_which_redirect_and_why():
    route, _ = _quick_tries()
    [gate] = [line for line in route.splitlines() if line.startswith("**GATE [default: HALT]**")]
    assert ("after the one try above when the input gets it (a Maven coordinate then gets §3's \"Resolution failed\" halt, not this "
            "one), emit the redirect for the kind (for `unparsed`, the one `refused_ref` or "
            "`targets` selects, or the `other-host` one for an address `<host>:<path>`)") in gate
    assert gate.endswith(
        '"details": {"kind": "<the kind whose redirect was shown>", "cause": "<cause>"}}` as `{run_dir}/halt.json`. `<cause>` is the '
        "`reason` `ask-module-host` gave, or for §3's `other_host` redirect `registry-entry`, and `registry-not-read` when a registry "
        "could not be read. `no-answer` and `registry-not-read` are worth a second run; `no-github-repository`, `not-a-module-path` and "
        "`registry-entry` are not. Leave `cause` out for any other input.")
    doc = _load(SCRIPTS / "skf-resolve-package.py").__doc__
    for reason in ("no-answer", "no-github-repository", "not-a-module-path"):
        assert f'"{reason}"' in doc, reason


def test_quick_skill_searches_for_no_package_whose_entry_names_another_host():
    [branch] = [line for line in _read("skf-quick-skill/references/resolve-target.md").splitlines()
                if line.startswith('- **On `status: "fallthrough"`**')]
    assert branch == (
        '- **On `status: "fallthrough"`**: no registry gave a GitHub URL. When `registry_outcomes` holds a `timeout` or an `error`, '
        'say first: "{each such registry} could not be read, and may hold a package of this name. Try again later, or paste the '
        'GitHub URL." When `other_host` is set, the package\'s own entry on '
        "`other_host.registry` names its repository, and it is on another host: make no web search, and show §2's `other-host` "
        "redirect with `other_host.url` as `{url}` and `other_host.host` as `{host}`. Then, as in §2, wait for new input and go back "
        "to §1b, or in headless mode run §2's GATE. Otherwise, when `halts_headless` names a registry, run the headless stop below in "
        "headless mode, and in interactive mode ask the unread-registry question below it and wait. Otherwise "
        'search the web for `"{package_name} github repository"`, spending at most 15 seconds, and read the top results for a '
        "`github.com/<owner>/<repo>` URL. Take a URL only when that repository is the package's source: its name, or the package or "
        "module name its page shows, matches `{package_name}` (`serde-rs/serde` for `docs.rs/serde`, `google/guava` for "
        "`com.google.guava:guava`). Prefer the project's own repository over a fork, a mirror or a list that links to it, and keep a "
        "`/tree/<ref>/<folder>` URL whole when the package is one folder of a larger repository. If found, take that URL as the target "
        "and go back to §1b. If web search also finds no such URL in those 15 seconds, a package page that §2 sent here gets §2's "
        "redirect for it, and in headless mode §2's GATE. For any other input, a Maven coordinate among them, HARD HALT below.")


def test_the_step_shows_the_redirects_as_they_stand():
    """Whole: a sentence added after one, or after §1b's last, has to be added here too."""
    text = _read("skf-quick-skill/references/resolve-target.md")
    redirects = text[text.index("  The redirects:"):text.index("  - **`local-path`**:")]
    assert redirects == (
        "  The redirects:\n\n"
        "  - **`other-host`**: \"**Quick Skill reads GitHub repositories only.** `{url}` is on `{host}`. Paste the project's GitHub URL if it "
        "has one, or clone it and run `/skf-brief-skill` on the local clone, then `/skf-create-skill`.\"\n")
    before = text[:text.index("### 2. Route by Kind")].rstrip()
    assert before.endswith("Without a `target_version`, the version is auto-detected.")


def test_quick_skill_takes_the_module_s_own_tag():
    text = _read("skf-quick-skill/references/resolve-target.md")
    rule = text[text.index("Pass one `--want` for"):text.index('- **`status: "ok"` with `match` set**')]
    assert rule == (
        "Pass one `--want` for each of the `version_tags` §2's `ask-module-host` gave, in their order: the tags of a Go module that "
        "lies in a folder, the nearest folder first, such as `service/s3/types/v1.50.0` and `service/s3/v1.50.0`, which come before the "
        "repository's own `v1.50.0`. The probe's `found` names those the repository has, and its `version_match` the repository's own; "
        "§4 checks a tag that `needs_go_mod` holds and can take another of them. When a `version_tag`, the first of them, was given and "
        "`match` is another tag, go by "
        "`version_tag_required`:\n\n"
        "- `true`: the page names the module, so no other tag is its version. Go on as for `match` null below, but name `{version_tag}` in "
        "place of `{target_version}` in the message's first line and in the halt it stages, write \"the repository has no tag "
        "`{version_tag}`\" in place of \"no tag of the resolved repository names it\", and leave the tag in `match` out of the tags "
        "shown. When no other is left, show \"(none but `{match}`, which is not this module's)\".\n"
        "- `false`: log \"`{owner}/{repo}` has no tag `{version_tag}`; reading `{match}`\" and go on with `match`.\n\n")


def test_quick_skill_checks_the_tag_of_a_folder_above_the_package():
    """Only while the target's version stands: a tag the user picks at §3a's prompt, which clears it, is read as it is."""
    text = _read("skf-quick-skill/references/resolve-target.md")
    assert text.count("**The tag of a folder above the package:**") == 1
    rule = text[text.index("**The tag of a folder above the package:**"):text.index("**The folder of a module path:**")]
    assert text.index('--ref=\'{source_ref or HEAD}\' > "{run_dir}/tree.json"') < text.index(rule)
    assert rule == (
        "**The tag of a folder above the package:** a repository can tag a folder that is no Go module, or one whose module does not hold "
        "the package, and such a tag is not the package's version. So while `target_version` is set and `source_ref` is a key of §2's "
        "`needs_go_mod` other than §3a's `version_match`, look in `{run_dir}/tree.json`, without printing the listing, for one of the files "
        "that key lists and for the package: a `.go` file right in `subdir`, or right in the `subdir` of one of `fallbacks`. When it holds "
        "both, and the package's folder and those between it and the tag's folder (the key without its last part) hold no `go.mod` but the "
        "ones that key lists, go on below: with another one the package is another module's. Else take the first of these that applies:\n\n"
        "- Another tag of §3a's answer is left: the next key of `found` after `source_ref`, else `version_match`. A `truncated` listing "
        "proves nothing, so after one take `version_match` alone. Note whether this listing holds a file below one of those folders. "
        "Log \"`{source_ref}` is not known to be the tag of the package's module; reading `{that tag}`\", set `source_ref` ← that tag, list the files again with the command above, and do this check again.\n"
        "- The listing holds a file below one of those folders: keep the tag.\n"
        "- An earlier listing of this check held one: take the first tag whose listing did. Log \"`{source_ref}` does not hold the package; "
        "reading `{that tag}`\", set `source_ref` ← that tag, list the files again with the command above, and go on below without this "
        "check.\n"
        "- Otherwise the repository has no tag for the package's version: clear `source_ref` and go on as for `match` null in §3a.\n\n")
    assert ("- **`status: \"unavailable\"`, any other exit, or a missing `{githubProbe}`**: nothing could list the files at that ref. When "
            "`source_ref` is a key of §2's `needs_go_mod` and §3a's `version_match` is another tag, nothing shows that `source_ref` is the "
            "package's tag: log \"`{source_ref}` could not be listed; reading `{version_match}`\", set `source_ref` ← `version_match` and "
            "list the files again with the command above. Otherwise HARD HALT with **exit code 3 (resolution-failure)**: \"**Could not list "
            "the files of `{owner}/{repo}`.**") in text
    assert "- **IF 1 to n**: set `source_ref` ← that tag, which replaces a `/tree/` URL's ref, and clear `target_version`:" in text


def test_quick_skill_looks_the_folder_of_a_module_path_up():
    text = _read("skf-quick-skill/references/resolve-target.md")
    assert text.count("**The folder of a module path:**") == 1
    rule = text[text.index("**The folder of a module path:**"):text.index("Determine primary language:")]
    assert text.index('--ref=\'{source_ref or HEAD}\' > "{run_dir}/tree.json"') < text.index(rule)
    assert rule == (
        "**The folder of a module path:** when `scope_hint` came from the `subdir` of `ask-module-host` (§2), look in "
        "`{run_dir}/tree.json` whether a file lies below that folder. Search the file for it, and do not print the listing. When none "
        "does, take the first of these that applies:\n\n"
        "- One of `fallbacks` holds. Try them in their order, but first the one whose `version_tag` is `source_ref`, the tag §3a found, "
        "if any: one holds when a file lies below its `subdir`, or when its `subdir` is null, which is the repository's root. For the "
        "first that holds, set `scope_hint` ← its `subdir` (clear `scope_hint` when that is null), `repo_name` ← its `skill_name` and "
        "`fallback_module` ← its `module`, which step 3 reads. Log \"`{owner}/{repo}` has no folder `{subdir}`; reading `{that entry's "
        "subdir, or / for the root}`\", with \"the part GitHub lists of `{owner}/{repo}`\" in place of \"`{owner}/{repo}`\" when the "
        "listing is `truncated`.\n"
        "- The listing is `truncated`: keep `scope_hint`.\n"
        "- Otherwise clear `scope_hint`, set `repo_name` ← `{repo}` in kebab-case, so the skill covers the whole repository under the "
        "repository's name, and record it: write `folder_not_found: {owner}/{repo} has no folder {subdir}; read the whole repository` "
        "to `{run_dir}/warning.txt` with a file write, then run `uv run {emitEnvelopeHelper} record --run-dir \"{run_dir}\" --warning "
        "\"$(cat \"{run_dir}/warning.txt\")\"`.\n\n")


def test_quick_skill_says_when_the_default_branch_holds_another_major_version():
    """Step 1 names the module of the folder it took, and step 3, which reads that branch's go.mod, compares the two."""
    assert "`fallback_module` ← its `module`, which step 3 reads." in _read("skf-quick-skill/references/resolve-target.md")
    text = _read("skf-quick-skill/references/quick-extract.md")
    [rule] = [line for line in text.splitlines() if "fallback_module" in line]
    assert rule == (
        "**If step 1 §4 set `fallback_module` and `source_ref` is unset:** the path the user gave names a major version, and this step "
        "reads the default branch, which may hold another one. Compare `{fallback_module}` with the `module` line of each `go.mod` "
        "fetched above. When a line names the same path with another `/v<N>` at its end, or with none, record it once: "
        "write `other_major_version: the default branch holds another major version than {fallback_module}; to read that one, give the "
        "path with one of its versions` to `{run_dir}/warning.txt` with a file write, then run `uv run {emitEnvelopeHelper} record "
        "--run-dir \"{run_dir}\" --warning \"$(cat \"{run_dir}/warning.txt\")\"`.")
    # Both go.mod files are fetched before it, the root's and the folder's.
    assert text.index("| Go | `go.mod` |") < text.index("fetch the manifest under `{scope_hint}/`") < text.index(rule)
    assert text.index(rule) < text.index("### 3. Parse Manifest and Scan Exports")


def test_the_command_quick_skill_types_reads_the_target_file(tmp_path):
    """Run as the step gives it, for a target that asks no host: its fields are the ones the step reads."""
    [command] = re.findall(r"^    (uv run \{packageResolver\} ask-module-host .+)$", _quick_tries()[1]["A Go module path"], re.M)
    argv = shlex.split(command.replace("{run_dir}", tmp_path.as_posix()))[3:]
    for target, code, url, reason in (
        ("https://pkg.go.dev/github.com/spf13/cobra@latest", 0, "https://github.com/spf13/cobra", None),
        ("https://gitlab.com/acme/widgets", 1, None, "not-a-module-path"),
    ):
        (tmp_path / "target.txt").write_text(target, encoding="utf-8")
        done = _run("skf-resolve-package.py", *argv)
        out = json.loads(done.stdout)
        assert (done.returncode, out["resolved_url"], out["reason"]) == (code, url, reason)
        assert out["version_query"] == ("latest" if code == 0 else None)
        read = set(re.findall(r"`\{?(version_tag(?:s|_required)?|version_query|warning|subdir|skill_name|fallbacks|module_path"
                              r"|target_version|repo_owner|repo_name|resolved_url|reason)\}?`",
                              _read("skf-quick-skill/references/resolve-target.md")))
        assert len(read) == 14 and read <= set(out)


def test_test_skill_asks_another_host_only_when_gh_is_signed_in_there():
    """gh sends an enterprise token to any host a call names, so State 4 calls none that gh does not list."""
    [state] = [line for line in _read(SHARED + "source-access-protocol.md").splitlines() if line.startswith("`access.json` gives `state` null")]
    for sentence in (
        "a repository of the same name on another host never stands in for it.",
        "On github.com, use `skf-github-fetch.py`. Its `--tree-file` is the listing that `skf-github-probe.py tree --metadata "
        "\"{resolved_skill_package}/metadata.json\" --out \"{run_dir}/tree.json\"` writes: the probe reads the whole `source_repo` and "
        "that ref from metadata.json, and refuses any other host. Its `--repo` and `--ref` are the `repo` and the `ref` the probe "
        "prints, each in single quotes after a `=`.",
        "On another host, use `gh api --hostname='<host>'`, and only when gh is signed in there: gh sends an enterprise token to "
        "whatever host a call names, so run `gh auth status --json hosts` first, with no `--hostname`, and look for the host in "
        "its `hosts`. When that check fails or does not list the host, this is State 5.",
        "The tool must read the host `source_repo` names, and",
        "When neither `source_commit` nor `source_ref` names a ref (null, empty, `HEAD` or `local`), or it cannot be read there, "
        "read the default branch instead",
    ):
        assert state.count(sentence) == 1, sentence


def test_test_skill_can_make_the_listing_the_fetch_needs(tmp_path, monkeypatch, capsys):
    """State 4's own words, typed: the probe writes the listing the fetch helper takes."""
    [command] = re.findall(r"`skf-github-probe\.py (tree [^`]+)`", _read(SHARED + "source-access-protocol.md"))
    listing, metadata = tmp_path / "tree.json", tmp_path / "metadata.json"
    typed = command.replace("{resolved_skill_package}", tmp_path.as_posix()).replace("{run_dir}", tmp_path.as_posix())
    probe, asked = _load(SCRIPTS / "skf-github-probe.py"), []
    tree = json.dumps({"tree": [{"path": "widgets.py", "type": "blob"}], "truncated": False})
    monkeypatch.setattr(probe, "_gh", lambda *args: asked.append(args) or ("ok", tree, ""))
    for recorded, ref in (({"source_commit": "0" * 40, "source_ref": "v1.0.0"}, "0" * 40), ({"source_ref": "v1.0.0"}, "v1.0.0"),
                          ({"source_commit": "", "source_ref": "v1.0.0"}, "v1.0.0"), ({"source_commit": "local"}, "HEAD"),
                          ({"source_commit": None, "source_ref": "HEAD"}, "HEAD"), ({}, "HEAD")):
        metadata.write_text(json.dumps({"source_repo": GITHUB, **recorded}), encoding="utf-8")
        assert probe.main(shlex.split(typed)) == 0
        assert asked[-1][-1] == f"repos/acme/widgets/git/trees/{ref}?recursive=1"
        printed = json.loads(capsys.readouterr().out)
        assert (printed["repo"], printed["ref"]) == ("acme/widgets", ref)
        assert _load(SCRIPTS / "skf-detect-language.py").read_tree_file(str(listing)) == (["widgets.py"], False)
    asked.clear()
    metadata.write_text(json.dumps({"source_repo": GITLAB, "source_ref": "v1.0.0"}), encoding="utf-8")
    assert probe.main(shlex.split(typed)) == 3
    assert (json.loads(capsys.readouterr().out)["cause"], asked) == ("invalid-repo", [])


def test_the_contract_and_the_docs_say_where_another_host_ends():
    """The exit table names the step, and each page that says what Quick tier reads says it of GitHub alone."""
    contract = _read(BRIEF + "invocation-contract.md")
    assert "step 1 §4 (a headless `target_repo` on another host than github.com: target inaccessible)" in contract
    assert ("at Forge tier or above, or at any tier from another host than github.com, records, as its `source_root`, the clone"
            in _read("skf-update-skill/references/load-baseline.md"))
    for page, sentences in {
        "troubleshooting.md": (
            "only through git, at every tier. The address must hold an owner and a name, as `https://git.example.com/acme/widgets` "
            "does. When it holds no owner, or git cannot read it, Create Skill stops with exit code 3 (`source-not-found`)",
            "check that `git ls-remote <address>` works in your terminal without asking for a password, because Skill Forge runs "
            "git with its prompts off.",
            "- **SSH address** (`git@host:owner/name` or `ssh://`): check that your SSH key has access to the host.\n",
            "`gh auth setup-git --hostname <host>` lets git use that login. It has no effect on an SSH address: write the "
            "`https://` form in the brief to use it.\n",
            "- **Neither works:** clone the repository yourself and set `source_repo` in the brief to the folder.\n",
            "Two of its runs stop with exit code 3 (`target-inaccessible`) for a repository on another host: a headless run that "
            "gets it as `target_repo`, and `[R] Revise Scope` on a brief that names it.",
            "Opening such a brief and approving it without `[R] Revise Scope` works, whether you give its path, pick `[U] Revise` "
            "or pass `from_brief` in a headless run.",
            "for a skill built from a remote repository at Forge tier or above, or at Quick tier from another host than GitHub, when",
            "and the skill was built from a remote repository at Forge tier or above, or at Quick tier from another host than GitHub: "
            "drop the flag",
            "from documentation only, or at Quick tier from a repository on GitHub.\n"),
        "verifying-a-skill.md": (
            "it cloned (Forge tier and above, and at Quick tier when the repository is on another host than GitHub) |",
            "| Create Skill at Quick tier, from a repository on GitHub (it clones none) |",
            "| Create Skill, from a repository on GitHub it failed to clone (Forge tier and above) |",
            "at Forge tier and above, and at Quick tier from another host than GitHub, reads a remote source in a private checkout"),
        "index.md": ("At Forge tier and above, and at Quick tier from another host than GitHub, Create Skill clones a remote repository when "
                     "it can.\n",),
        "concepts.md": ("Create Skill does so at Forge tier and above, and at Quick tier from another host than GitHub.",),
    }.items():
        text = (REPO / "docs" / page).read_text(encoding="utf-8")
        for sentence in sentences:
            assert text.count(sentence) == 1, (page, sentence)


def test_quick_tier_reads_another_host_as_it_reads_a_folder():
    """A github.com source keeps its path and its ref. Any other repository goes through the tree, and keeps the Quick
    strategy and its label."""
    extract = _read(CREATE + "extract.md")
    assert "**Local source, or a Quick-tier source on github.com** (`{github_repo}` is set)**:** nothing to resolve." in extract
    assert "The Quick-tier source is read through `gh_bridge` in §4, and its `source_ref` is `HEAD`." in extract
    assert ("**Every other remote source** (at Forge, Forge+ or Deep tier; at Quick tier, a repository on another host than "
            "github.com)**:** load `{remoteSourceAccessData}`") in extract
    assert "A Quick-tier run reads that tree as it reads a local folder: the Quick strategy of §4, every export T1-low." in extract
    assert "(`{github_repo}` is null) has no list yet: build it once §2a has read the source into a tree." in extract
