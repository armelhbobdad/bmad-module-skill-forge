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

# Where a command names a repository: the group is what it takes.
TAKES = {
    "gh api": r"\bgh api\b[^`|\n]*?\brepos/([^\s'\"`]+?)(?=/(?:git|contents|readme|commits|tags|releases|pages|issues|pulls)\b|['\"`\s]|$)",
    "helper": r"(?:skf-github-(?:fetch|probe)\.py|\{github(?:Fetch|Probe)(?:Helper)?\}|skf-extract-public-api\.py"
              r"|\{extractPublicApiHelper\}|\{publicApiExtractor\})[^`\n]*?--repo[= ]['\"]?([^\s'\"`\]]+)",
    "docs or pins": r"--repo-url[= ]['\"]?([^\s'\"`\]]+)",
    "gh_bridge": r"\b(?:list_tree|read_file)\(([^)]*?)(?:, (?:path|ref|source_ref|branch)\b[^)]*)?\)",
    "raw": r"raw\.githubusercontent\.com/([^\s'\"`]+)",
    "clone": r"\bgit clone\b[^`\n]*?https://github\.com/([^\s'\"`]+?)(?:\.git)?(?=['\"`\s])",
}
# What a command may take: the value a helper gave for the whole address, the whole address (Analyze Source's
# `{clone_url}` is the one git reads), or a folder (`{project_path}`).
BOUND = {"{github_repo}", "github_repo", "https://github.com/{github_repo}", "{source_repo}", "{url}", "{clone_url}",
         "{project_path}", "{healthCheckOwnerRepo}"}
# The steps that take an owner and a name apart, with the reason.
APART = {
    "skf-quick-skill/references/resolve-target.md": "parse-target gave the two, and only for a github.com target",
    "skf-quick-skill/references/quick-extract.md": "the same two, from step 1",
}


def _taken(files: dict[str, str]) -> list[tuple[str, str, str]]:
    return [(rel, form, m.group(1)) for rel, text in files.items() for form, pattern in TAKES.items()
            for m in re.finditer(pattern, text, re.MULTILINE)]


def _hostless(files: dict[str, str]) -> list[tuple[str, str]]:
    """Each `gh api` command that names no host: a call for a repository, or for the login that owns it (`user` and an
    option: a warning that only names the call has none)."""
    calls = [(rel, m.group(0)) for rel, text in files.items() for m in re.finditer(r"\bgh api [^`|\n]*", text)]
    loose = [(rel, call) for rel, call in calls if re.search(r"\brepos/|\buser --", call)
             and "--hostname github.com " not in call and "{healthCheckHostFlag} " not in call]
    # `gh search` has no option for a host: it follows the variable.
    return loose + [(rel, m.group(0)) for rel, text in files.items()
                    for m in re.finditer(r"(?<!GH_HOST=github\.com )\bgh search [^`|\n]*", text)]


def test_every_command_takes_a_repository_with_its_host():
    files = _files()
    loose = sorted({(rel, form, value) for rel, form, value in _taken(files) if value not in BOUND and rel not in APART})
    assert loose == [], "take {github_repo}, which a helper gives for the whole address, or the whole address"
    assert {rel for rel, _form, value in _taken(files) if value not in BOUND} == set(APART), "APART names a step that is fixed"
    assert _hostless(files) == [], "`gh api` follows GH_HOST or the only login it has: add --hostname github.com"
    # The scan sees each form in the steps that hold it.
    seen = {(rel, form) for rel, form, _value in _taken(files)}
    assert seen >= {(RESOLUTION, "gh api"), (RESOLUTION, "helper"), (RESOLUTION, "gh_bridge"),
                    (CREATE + "load-brief.md", "helper"), (CREATE + "component-extraction.md", "gh api"),
                    (SHARED + "entry-points-by-hand.md", "gh api"), (SHARED + "source-resolution-protocols.md", "helper"),
                    (BRIEF + "analyze-target.md", "helper"), (BRIEF + "analyze-target.md", "clone"),
                    (BRIEF + "analyze-target.md", "docs or pins"), (BRIEF + "headless-args.md", "gh api")}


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
])
def test_the_scan_sees_a_repository_without_its_host(command):
    for text in (f"Read it with `{command}`.\n", f"```bash\n{command}\n```\n"):
        assert [value for _rel, _form, value in _taken({"a/b.md": text}) if value not in BOUND], text


@pytest.mark.parametrize("command, named", [
    ("gh api 'repos/{github_repo}/git/trees/{ref}?recursive=1'", False), ("gh api user --jq .login", False),
    ("gh api --hostname github.com 'repos/{github_repo}/commits/{ref}'", True),
    ("gh api --hostname github.com user --jq .login", True),
    ("gh api {healthCheckHostFlag} -X POST repos/{healthCheckOwnerRepo}/issues/{N}/reactions", True),
    ("gh api --hostname {host} 'repos/{github_repo}/tags'", False), ("gh api user failed", True),
    ("gh search issues --repo {github_repo} parse", False),
])
def test_the_scan_sees_a_call_that_names_no_host(command, named):
    assert _hostless({"a/b.md": f"Run `{command}`.\n"}) == ([] if named else [("a/b.md", command)])


def test_the_scan_takes_a_search_with_its_host():
    assert _hostless({"a/b.md": "Run `GH_HOST=github.com gh search issues --repo {github_repo} parse`.\n"}) == []


# Every place that fills `{github_repo}`, and what with. A new one has to give a helper the whole address.
FILLED = {
    CREATE + "load-brief.md": ["Bind `{github_repo}` ← null first", "bind `{github_repo}` ← its `repo`"],
    BRIEF + "headless-args.md": ["bind `{github_repo}` ← its `owner` and `repo` joined with a `/`"],
    BRIEF + "analyze-target.md": ["`{github_repo}` ← its `owner` and `repo` joined with a `/`"],
}


def test_only_a_helpers_answer_to_the_whole_address_fills_the_repository():
    files = _files()
    assert {rel: text.count("`{github_repo}` ←") for rel, text in files.items() if "`{github_repo}` ←" in text} == {
        rel: len(bindings) for rel, bindings in FILLED.items()}
    for rel, bindings in FILLED.items():
        for binding in bindings:
            assert files[rel].count(binding) == 1, (rel, binding)
    load = files[CREATE + "load-brief.md"]
    assert load.index("Bind `{github_repo}` ← null first") < load.index("**If `source_type: \"docs-only\"`:** Skip source")
    assert "uv run {githubProbeHelper} repo --repo='{source_repo}'\n" in load
    for rel in (BRIEF + "headless-args.md", BRIEF + "analyze-target.md"):
        assert files[rel].count('uv run {resolvePackageHelper} parse-target --local-first --target-file "{run_dir}/target.txt"') == 1


def test_every_helper_that_runs_gh_api_names_the_host():
    """`gh api` in a helper names its host at the call, or in the one function its calls go through."""
    through = {"skf-detect-docs.py": '["gh", args[0], "--hostname", GH_HOST, *args[1:]]',
               "skf-validate-pins.py": '["gh", args[0], "--hostname", "github.com", *args[1:]]'}
    loose = {}
    for path in sorted(SKILLS.rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        calls = re.findall(r"\[(?:exe, |\"gh\", )?\"api\",(?! \"--hostname\")[^\]]*", text.replace("\n", " "))
        calls = [call for call in calls if "repos/" in call or "user" in call]
        if calls and through.get(path.name, "\0") not in text:
            loose[path.name] = calls
    assert loose == {}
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


def _probe(address: str, monkeypatch, capsys) -> tuple[dict, list]:
    """load-brief.md's check, typed with `address`, over probes that only note what they are asked."""
    module, asked = _load(SCRIPTS / "skf-github-probe.py"), []
    found, missing = ("ok", json.dumps({"private": False, "default_branch": "main"}), ""), ("not-found", "", "HTTP 404")
    for name, answer in (("_gh", found), ("_api", missing), ("_git", missing)):
        monkeypatch.setattr(module, name, lambda *args, _name=name, _answer=answer: asked.append((_name, args)) or _answer)
    command = _command(CREATE + "load-brief.md", "uv run {githubProbeHelper} repo").replace("{source_repo}", address)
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
def test_a_github_address_binds_its_repository(address, monkeypatch, capsys):
    """One grammar reads them all, for the probe of Create Skill and for the target of Brief Skill and Quick Skill."""
    result, asked = _probe(address, monkeypatch, capsys)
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
])
def test_a_host_that_only_looks_like_github_binds_nothing(address, monkeypatch, capsys):
    result, asked = _probe(address, monkeypatch, capsys)
    assert (result["cause"], result["repo"], asked) == ("invalid-repo", None, [])
    assert _load(SCRIPTS / "skf-resolve-package.py").parse_target(address)["kind"] != "github"


@pytest.mark.parametrize("address, repo", [("git@github.com:22/widgets.git", "22/widgets"), ("github.com:443/widgets/", "443/widgets"),
                                           ("git@github.com:2222/widgets.git", "2222/widgets")])
def test_a_number_is_the_owner_when_only_a_name_follows(address, repo, monkeypatch, capsys):
    assert _probe(address, monkeypatch, capsys)[0]["repo"] == repo


@pytest.mark.parametrize("address", ["https://github.com/acme", "github.com:acme", "https://www.github.com/", "github.com/acme",
                                     "ssh://git@ssh.github.com:443/acme", "git@ssh.github.com:acme"])
def test_a_github_address_with_no_repository_is_no_other_host(address, monkeypatch, capsys):
    """Brief Skill and Quick Skill ask for a repository then, and never say that the address is on another host."""
    assert _probe(address, monkeypatch, capsys)[0]["repo"] is None
    assert _load(SCRIPTS / "skf-resolve-package.py").parse_target(address)["kind"] == "unparsed"


@pytest.mark.parametrize("address", [GITLAB, GITLAB + ".git", "https://gitlab.com/group/sub/widgets", "gitlab.com/acme/widgets",
                                     "git@gitlab.com:acme/widgets.git", "https://git.example.com/acme/widgets.git",
                                     "https://ghe.example.com/acme/widgets", "ssh://git@ghe.example.com/acme/widgets"])
def test_another_host_binds_no_repository_and_asks_nothing(address, monkeypatch, capsys):
    result, asked = _probe(address, monkeypatch, capsys)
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


@pytest.mark.parametrize("address", ["https://git.example.com/widgets.git", "https://git.example.com/widgets"])
def test_an_address_with_no_owner_ends_in_the_same_halt(address, hosts, monkeypatch, capsys):
    """No GitHub repository and none git is asked for: the run stops there, and never reads the address as a folder."""
    brief = hosts / "brief.yaml"
    brief.write_text(f"name: widgets\nsource_repo: {address}\ntarget_version: '1.0.0'\n", encoding="utf-8")
    code, out = _resolve(address, brief)
    assert (code, out["status"], out["skip_reason"], out["message"], out["tree"]) == (0, "skipped", "not-remote", None, None)
    assert _probe(address, monkeypatch, capsys)[0]["repo"] is None
    [skipped] = [line for line in _read(CREATE + "remote-source-access.md").splitlines() if line.startswith("- **`skipped`** (exit 0)")]
    halt = ("When `{github_repo}` is null and `{source_repo}` is no local folder, it is an address git cannot be given: halt as "
            "step 3 §2a says for a repository on another host that git could not read, with `{source_resolve_message}` = \"an "
            "address needs an owner and a name, as in `https://git.example.com/acme/widgets`\". Otherwise treat it as the local "
            "source §2a describes.")
    assert skipped.endswith(halt)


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
        "set `source_repo` in the brief to that folder. If `gh` is signed in to the host, `gh auth setup-git --hostname {host}` "
        "lets git read it too. Then re-run create-skill.\"")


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
    [halt] = [line for line in extract.splitlines()
              if line.startswith("**A repository on another host than github.com that git could not read**")]
    assert HALT in halt
    assert ("When `{source_resolve_status}` is `skipped`, leave the `gh` sentence out. When `{source_resolve_reason}` is "
            "`git-unavailable`, leave it out too and put \"Install git, or clone") in halt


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
    assert headless.index(words) < headless.index("gh api --hostname github.com user") < headless.index("'repos/{github_repo}'")
    assert analyze.index(words) < analyze.index("--repo-url='https://github.com/{github_repo}'")


def test_the_login_and_the_description_are_asked_for_the_address_they_always_were():
    """Both probes move what a headless brief says of itself: an `official` skill can no longer be renamed headless."""
    headless = _read(BRIEF + "headless-args.md")
    asked = "`{github_repo}` is set and `target_repo` starts with `https://github.com/`"
    for start in ("When `normalized.source_authority` is absent, `source_type` is `source`, ",
                  "  2. The repository's own description, when "):
        [line] = [line for line in headless.splitlines() if line.startswith(start)]
        assert line.startswith(start + asked), line


# The hosts a person names for the repositories they hold. Any other host with no scheme can be a package's import path.
FORGES = ["gitlab.com", "bitbucket.org", "codeberg.org", "git.sr.ht", "gitee.com"]


def test_quick_skill_searches_no_repository_of_the_same_name():
    route = _read("skf-quick-skill/references/resolve-target.md")
    named = ", ".join(f"`{host}`" for host in FORGES[:-1]) + f" or `{FORGES[-1]}`"
    rule = (f"Make no search for an `other-host` input whose `host` is {named} (`www.` before it or not): it names a repository "
            "there, and one of the same name on GitHub is another repository. Show its redirect at once, as for the same address "
            "with its scheme.")
    [line] = [line for line in route.splitlines() if rule in line]
    assert line.index("run the web-search step of §3's `fallthrough` branch") < line.index(rule)
    parse = _load(SCRIPTS / "skf-resolve-package.py").parse_target
    for host in FORGES:
        assert [(out["kind"], out["host"]) for out in map(parse, (f"{host}/acme/widgets", f"https://{host}/acme/widgets"))] == [
            ("other-host", host)] * 2
    for package in ("go.uber.org/zap", "k8s.io/client-go", "gopkg.in/yaml.v3"):
        assert parse(package)["kind"] == "other-host" and parse(package)["host"] not in FORGES


def test_test_skill_asks_another_host_only_when_gh_is_signed_in_there():
    """gh sends an enterprise token to any host a call names, so State 4 calls none that gh does not list."""
    [state] = [line for line in _read(SHARED + "source-access-protocol.md").splitlines() if line.startswith("`access.json` gives `state` null")]
    for sentence in (
        "a repository of the same name on another host never stands in for it.",
        "On github.com, use `skf-github-fetch.py`, which takes the whole `{source_repo}` as its `--repo` and refuses any other host.",
        "On another host, use `gh api --hostname <host>`, and only when gh is signed in there: gh sends an enterprise token to "
        "whatever host a call names, so run `gh auth status --json hosts` first, with no `--hostname`, and look for the host in "
        "its `hosts`. When that check fails or does not list the host, this is State 5.",
    ):
        assert state.count(sentence) == 1, sentence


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
            "`gh auth setup-git --hostname <host>` lets git use that login. Otherwise clone the repository yourself and set "
            "`source_repo` in the brief to the folder.",
            "its headless run stops with exit code 3 (`target-inaccessible`) for a repository on another host.",
            "from documentation only, or at Quick tier from a repository on GitHub.\n"),
        "verifying-a-skill.md": (
            "it cloned (Forge tier and above, and at Quick tier when the repository is on another host than GitHub) |",
            "| Create Skill at Quick tier, from a repository on GitHub (it clones none) |",
            "| Create Skill, from a repository on GitHub it failed to clone (Forge tier and above) |"),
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
