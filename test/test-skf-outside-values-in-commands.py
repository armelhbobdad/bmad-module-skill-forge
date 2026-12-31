"""Each command a skill tells an agent to type hands on, as it is, a value that somebody outside the project picked.

The steps under skills/ hold commands with placeholders, which an agent fills in and types into a shell. A
repository names its tags, its files and its version, a registry its packages, and a web page its links. The lists
below hold the placeholders of such values, and the tests check each command that holds one:

- PATH_VALUES, a path, a folder or a glob the repository picked: the command reads it from a file, which a helper or a
  file write of the step wrote;
- OUTSIDE_VALUES, the other values from outside: each sits in single quotes, its apostrophes written `'\\''`;
- STORED_VALUES, refs, commits, versions, URLs and lists an earlier run or step stored: no command holds one of these
  names, but for the two of SHOWN_COMMIT. FILE_OPTIONS holds calls that need such a value, with the option through which
  each reads it from its file.

A folder or a file of this machine (FOLDERS) sits in double quotes, the name of a skill, a language or a collection
(NAMES, STATED_VALUES) in single quotes: a user's own folder may hold a space or a `$`. WORDS holds what may stand
bare. So a name that no list holds fails, in a form the tests read, until it stands in single quotes or is listed. KEEP_QUOTES, the line every
skf-* SKILL.md has, says how to write a value inside either. skf-validate-pins.py, skf-source-tree.py,
skf-github-probe.py and skf-check-workspace-drift.py leave out a tag that a shell reads inside quotes,
skf-detect-docs.py encodes such a link, and skf-extract-public-api.py takes no such version. Export Skill's gate hands
on the version metadata.json has as it is, which a step types for a flat skill in a dry run. Text goes to a file with a
file write, or into a heredoc on one line, where none of it can be the line that ends the heredoc. Text that is typed:
a title and a halt's mark (WORDS), a warning of the step's own words with WARNING_PARTS, and a text in single quotes, such as
Campaign's log entries and the operator's notes.

What the tests read as a command (_commands): each shell block; in a block that names no language, each line that starts with
a tool of TOOL, an option or a script's file name (`skf-name.py ...`), or that has a `--` option right after a tool's name or
its subcommand; and in a sentence, each text in backticks that starts so. In any other line of such a block, and in a shell block's comments, an option with its value
counts too, and a tool after a colon. They do not read:

- a command in a block of another language, or in an indented block with no fence;
- one in a fence inside a quote (`> `), unless it is a backtick fence whose word is one of TOOL: `bash`, `sh` and `python`
  are, `shell`, `console`, `zsh` and no word are not;
- one a sentence gives with no backticks, or one in the text of a message or a warning;
- outside a shell block, one led by `$ `, `$(` or `NAME=`, or by a tool TOOL does not name with no `--` option right after its
  name or its subcommand, but for an option with its value in a block that names no language;
- outside a shell block, a script's subcommand with no option (`version order <a> <b>`);
- a placeholder whose name starts with no letter and no `_` (`<1st tag>`);
- a program in single quotes that another shell or an interpreter reads (`sh -c '...'`), whose values count as quoted;
- what no shell reads: a call in the chat (`@Ferris ...`, USER_CALLS), one a helper runs itself (HELPER_CALLS), a bridge's
  (`qmd_bridge.query(...)`).

The tests type the steps' own command text into bash and sh, and for each command with no branch, loop or variable compare
what each tool gets with the value.
"""
from __future__ import annotations

import base64
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import textwrap
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[1]
SKILLS = REPO / "skills"
SCRIPTS = SKILLS / "bmod-skf" / "scripts"
POSIX = pytest.mark.skipif(os.name == "nt", reason="runs the steps' commands through a POSIX shell")
SHELLS = [pytest.param(shell, marks=pytest.mark.skipif(shutil.which(shell) is None, reason=f"{shell} is not installed"))
          for shell in ("bash", "sh")]
PYTHON = f'"{Path(sys.executable).as_posix()}"'


def _read(path: str) -> str:
    return (SKILLS / path).read_text(encoding="utf-8")


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_").removesuffix(".py") + "_outside",
                                                  SCRIPTS / name)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _line(path: str, needle: str) -> str:
    """The one command of a step file that holds `needle`: its line, or its code span in a sentence."""
    text = _read(path)
    spans = [s for s in re.findall(r"`([^`\n]+)`", text) if needle in s]
    found = list(dict.fromkeys(spans or [line.strip() for line in text.splitlines() if needle in line]))
    assert len(found) == 1, (path, needle, found)
    return found[0]


def _quoted(value: str) -> str:
    """`value` as KEEP_QUOTES writes it between single quotes."""
    return value.replace("'", "'\\''")


def _escaped(value: str) -> str:
    """`value` as KEEP_QUOTES writes it between double quotes."""
    return re.sub(r'(["$`\\])', r"\\\1", value)


def _in_shell(shell: str, command: str, work: Path) -> subprocess.CompletedProcess:
    """`command` typed into `shell` in the folder `work`."""
    work.mkdir(parents=True, exist_ok=True)
    return subprocess.run([shell, "-c", command], cwd=work, capture_output=True, text=True, encoding="utf-8",
                          timeout=120, stdin=subprocess.DEVNULL)


# --------------------------------------------------------------------------
# The name of a tag
# --------------------------------------------------------------------------

# A name that double quotes would change: the shell puts the value of `$HOME` there.
TAG = "v1.0.0$HOME"


def _git(cwd: Path, *args: str) -> str:
    done = subprocess.run(["git", "-c", "user.email=a@b.c", "-c", "user.name=a", "-c", "commit.gpgsign=false", "-c",
                           "tag.gpgsign=false", *args], cwd=cwd, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return done.stdout


@POSIX
@pytest.mark.parametrize("shell", SHELLS)
def test_the_clone_takes_a_tag_as_it_is(tmp_path, shell):
    """Brief Skill's `[L]` clone at the tag a pin named: git finds the tag, so its name arrived unchanged."""
    origin = tmp_path / "origin"
    origin.mkdir()
    (origin / "a.txt").write_bytes(b"one\n")
    _git(origin, "init", "-q", "-b", "main")
    _git(origin, "add", "-A")
    _git(origin, "commit", "-qm", "one")
    _git(origin, "tag", TAG)
    clone = _line("skf-brief-skill/references/analyze-target.md", "git clone --depth 1 --branch")
    run_dir = tmp_path / "run"

    done = _in_shell(shell, clone.replace("https://github.com/{github_repo}.git", origin.as_uri())
                     .replace("{run_dir}", run_dir.as_posix()).replace("{analysis_ref}", _quoted(TAG)), tmp_path / "work")
    assert done.returncode == 0, done.stderr
    assert (run_dir / "clone" / "a.txt").read_bytes() == b"one\n"


def _pins(monkeypatch, tags: list[str], release: str | None, listed_by: str = "gh"):
    """skf-validate-pins.py over a repository with these tags and this newest release, no network; the tags come
    from gh, or from git when gh gives none."""
    mod = _load("skf-validate-pins.py")

    def gh(args):
        if args[1].endswith("/tags"):
            return "\n".join(tags) if listed_by == "gh" else None
        return release if "releases/latest" in args[1] else None

    monkeypatch.setattr(mod, "_run_gh", gh)
    monkeypatch.setattr(mod, "_run_git", lambda args: "".join(
        f"{'a' * 40}\trefs/tags/{tag}\n" for tag in tags) if listed_by == "git" and "--tags" in args else None)
    return mod


@pytest.mark.parametrize("tag", [TAG, "v1.0.0`x", "v1.0.0'x", 'v1.0.0"x', "v1.0.0\\x", "v1.0.0\u2019x", "-v1.0.0"])
def test_no_script_hands_on_a_tag_a_shell_would_read(monkeypatch, tag):
    """The pin check, the tag listing and the drift check each leave the tag out, and say why where it was asked
    for: an ordinary tag beside it is found as before."""
    url = "https://github.com/o/r"
    mod = _pins(monkeypatch, [tag, "v1.0.0", "v1.1.0", "pkg@2.0.0"], tag)
    for pin in (tag, None):  # the pin a brief names, and none: the newest release
        out = mod.validate_pin(url, pin)
        assert (out["status"], out["resolved_ref"], out["suggestions"]) == ("invalid", None, []), pin
        assert "a shell reads inside quotes, or starts with `-`, so SKF does not use it." in out["message"], pin
    for listed_by in ("gh", "git"):
        near = _pins(monkeypatch, [tag, "v1.0.0", "v1.1.0", "pkg@2.0.0"], tag, listed_by).validate_pin(url, "1.0.9")
        assert near["status"] == "invalid" and "message" not in near
        assert "v1.0.0" in near["suggestions"] and tag not in near["suggestions"], listed_by
    for pin, ref in (("1.0.0", "v1.0.0"), ("v1.1.0", "v1.1.0"), ("pkg@2.0.0", "pkg@2.0.0")):
        assert mod.validate_pin(url, pin)["resolved_ref"] == ref, pin
    assert _pins(monkeypatch, ["v1.1.0"], "v1.1.0").validate_pin(url)["resolved_ref"] == "v1.1.0"

    tree = _load("skf-source-tree.py")
    tags = {tag: "a" * 40, "v1.0.0": "b" * 40, "v1.1.0": "c" * 40}
    assert tree.match_tags(tags, tag) == [] and tree.match_tags(tags, "1.0.0") == ["v1.0.0"]
    assert tree.nearest_tags(tags, "1.0.0") == ["v1.1.0", "v1.0.0"]
    probe = _load("skf-github-probe.py")
    listing = json.dumps([{"name": name, "commit": {"sha": sha}} for name, sha in tags.items()])
    monkeypatch.setattr(probe.Probe, "gh_call", lambda self, *a, **k: ("ok", listing))
    out = probe.probe_tags("o", "r", [tag, "v1.0.0"], 0)
    assert (out["tags"], out["match"], out["missing"]) == (["v1.1.0", "v1.0.0"], "v1.0.0", [tag])
    drift = _load("skf-check-workspace-drift.py")
    assert drift._newest({tag.replace("1.0.0", "9.0.0"): 1, "v1.1.0": 1}, lambda *a: True, False)[0] == "v1.1.0"


# --------------------------------------------------------------------------
# A link of the README
# --------------------------------------------------------------------------

LINK = "https://docs.example.com/guide/$HOME/index"


@POSIX
@pytest.mark.parametrize("shell", SHELLS)
def test_the_page_check_takes_a_link_as_it_is(tmp_path, shell):
    """Create Skill's page check on the URL a README gave."""
    metrics = _line("skf-create-skill/references/fetch-docs.md", " page-metrics --url")
    (tmp_path / "page-1.md").write_bytes(b"# Guide\n\nText.\n")

    command = metrics.replace("uv run {detectDocsHelper}", f'{PYTHON} "{(SCRIPTS / "skf-detect-docs.py").as_posix()}"')
    done = _in_shell(shell, command.replace("{docs_staging}", tmp_path.as_posix()).replace("{n}", "1")
                     .replace("{url}", _quoted(LINK)), tmp_path / "work")
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout)["url"] == LINK


def test_the_detector_gives_a_link_a_shell_cannot_read(monkeypatch):
    """The README's links and the repository's homepage come out percent-encoded where a shell reads them inside
    quotes; an ordinary URL comes out as it is, and a local file's path too."""
    mod = _load("skf-detect-docs.py")
    readme = (f'# x\n\n<a href="{LINK}">Documentation</a>\n[API](https://docs.example.com/api/v1.0?a=1&b=(x);c#top)\n'
              "[Guide](https://docs.example.com/a%20b/%24x/~me)\n")
    body = json.dumps({"content": base64.b64encode(readme.encode("utf-8")).decode("ascii")})
    homepage = "https://docs.example.com/`me/it's"

    def gh(args, *rest, **kw):
        if "readme" in args[1]:
            return body
        return homepage if args[1] == "repos/o/r" else None

    monkeypatch.setattr(mod, "_run_gh", gh)
    urls = [entry["url"] for entry in mod.detect("https://github.com/o/r")]
    assert any("/guide/%24HOME/index" in url for url in urls), urls
    assert {"https://docs.example.com/a%20b/%24x/~me", "https://docs.example.com/%60me/it%27s"} <= set(urls), urls
    assert not [url for url in urls if re.search(r"[\"'`$\\\s]", url)], urls
    assert mod.shell_encoded(homepage) == "https://docs.example.com/%60me/it%27s"
    for plain in ("https://docs.example.com/api/v1.0?a=1&b=(x);c#top", "https://docs.example.com/a%20b/%24x"):
        assert mod.shell_encoded(plain) == plain


# --------------------------------------------------------------------------
# The version a manifest states
# --------------------------------------------------------------------------

VERSION = "9.9.9$HOME"
VERSION_COMMANDS = [
    pytest.param("skf-create-skill/references/extract.md", "--write-check --write-version", id="create-extract"),
    pytest.param("skf-create-skill/references/generate-artifacts.md", "--write-check --write-version",
                 id="create-write"),
    pytest.param("skf-update-skill/references/load-baseline.md", " version order '", id="update"),
]


@POSIX
@pytest.mark.parametrize("shell", SHELLS)
@pytest.mark.parametrize(("path", "needle"), VERSION_COMMANDS)
def test_the_version_calls_take_a_version_as_it_is(tmp_path, shell, path, needle):
    """Create Skill checks the folder it would write for the source's version, and Update Skill compares it with the
    one metadata.json records. A version the extractor would refuse is only text to both."""
    command = _line(path, needle)
    (tmp_path / "metadata.json").write_text(json.dumps({"version": "1.0.0"}), encoding="utf-8")
    values = {"uv run {skillInventoryHelper}": f'{PYTHON} "{(SCRIPTS / "skf-skill-inventory.py").as_posix()}"',
              "{skills_output_folder}": (tmp_path / "skills").as_posix(),
              "{forge_data_folder}": (tmp_path / "forge").as_posix(), "{name}": "demo",
              "{source_version}": _quoted(VERSION), "{version}": _quoted(VERSION),
              "{skill_package}": tmp_path.as_posix()}
    for placeholder, value in values.items():
        command = command.replace(placeholder, value)
    done = _in_shell(shell, command, tmp_path / "work")
    assert VERSION in done.stdout, done.stdout + done.stderr


def _extracted(root: Path, language: str, manifest: str) -> dict:
    done = subprocess.run([sys.executable, str(SCRIPTS / "skf-extract-public-api.py"), "--mode", "quick", "--language",
                           language, "--source-root", str(root), "--manifest-file", manifest, "--resolve-version"],
                          capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert done.returncode in (0, 3), done.stderr
    return json.loads(done.stdout)


@pytest.mark.parametrize("version", [VERSION, "1.0.0`x", "1.0.0;x", "1.0.0&x", "1.0.0|x", "1.0.0>x", "1.0.0<x", "1.0.0(x",
                                     "1.0.0)x", "1.0.0'x", '1.0.0"x', "1.0.0\\x", "1.0.0\nx", "1.0.0\u2019x", "1.0 beta",
                                     "1.0\tx", "1.0\u00a0x"])
def test_the_extractor_reads_such_a_version_as_none(tmp_path, version):
    """Brief Skill then writes 1.0.0, Create Skill keeps the brief's version, and no tag is looked up."""
    (tmp_path / "package.json").write_bytes(json.dumps({"name": "demo", "version": version}).encode("utf-8"))
    out = _extracted(tmp_path, "javascript", "package.json")
    assert (out["version"], out["version_source"]) == (None, None)
    [warning] = [w for w in out["warnings"] if w.startswith("manifest version ")]
    assert warning == f"manifest version {version!r} holds a character SKF does not take in a version, so it is not used"


@pytest.mark.parametrize("version", ["1.0.0", "v2.3.4", "1.2.3-rc.1+build.5", "1!2.0.post1", "2024.01.05", "1.0~rc1",
                                     "1.0.0 ", "\t1.0.0\n"])
def test_the_extractor_keeps_any_other_version_as_it_is(tmp_path, version):
    """White space around it is no part of it."""
    (tmp_path / "package.json").write_bytes(json.dumps({"name": "demo", "version": version}).encode("utf-8"))
    out = _extracted(tmp_path, "javascript", "package.json")
    assert (out["version"], out["version_source"]) == (version.strip(), "manifest")
    assert not [w for w in out["warnings"] if "does not take" in w]


def test_a_version_file_and_a_maven_property_are_read_the_same_way(tmp_path):
    """A package's `__version__` a shell would act on gives no version, and pom.xml's `${revision}` names a property,
    not a version."""
    (tmp_path / "pyproject.toml").write_bytes(b'[project]\nname = "demo"\ndynamic = ["version"]\n')
    (tmp_path / "demo").mkdir()
    init = tmp_path / "demo" / "__init__.py"
    for text, version in (("1.4.0$HOME", None), ("1.4.0;x", None), ("1.4.0", "1.4.0")):
        init.write_bytes(f'__version__ = "{text}"\n'.encode("utf-8"))
        done = subprocess.run([sys.executable, str(SCRIPTS / "skf-extract-public-api.py"), "--mode", "quick",
                               "--language", "python", "--source-root", str(tmp_path), "--manifest-file",
                               "pyproject.toml", "--entry-file", "demo/__init__.py", "--resolve-version"],
                              capture_output=True, text=True, encoding="utf-8", timeout=120)
        assert json.loads(done.stdout)["version"] == version, text
    (tmp_path / "pom.xml").write_bytes(
        b"<project><artifactId>demo</artifactId><version>${revision}</version></project>\n")
    assert _extracted(tmp_path, "java", "pom.xml")["version"] is None


# --------------------------------------------------------------------------
# Every command: a value from outside sits in single quotes
# --------------------------------------------------------------------------

# What a repository, a registry or a web page picks, by the names the steps give it: a tag, branch or commit, a
# version, a URL, and the name of a package, a dependency or a stack's library.
OUTSIDE_VALUES = frozenset({
    "{analysis_ref}", "{source_ref}", "{source_ref or HEAD}", "{target_ref}", "{target_ref_override}", "{ref}",
    "{upstream_ref}", "{pin_value}", "{pinned_ref}", "{chosen tag}", "{chosen}", "<tag>", "{source_version}",
    "{github_repo}", "{described_repo}", "{host}", "<host>", "{each of version_tags}",
    "{clone_url}", "{origin}", "{llms-url}", "{sitemap-url}", "{url}", "{temporal_repo}",
    "{the first line it printed}", "{owner}", "{repo}", "<owner>", "<repo>", "<ref>",
    "{libA}", "{libB}", "{a}", "{b}", "{skillName}",
    "{prior_active_version}",
    "{batch_includes}", "{in_scope_names}", "{package_name}", "{package_name or repo_name}", "<dependency>", "<raw_dependencies names>",
    "<every name>", "<names>", "<confirmed names>", "<import name>", "<variant>", "<prefix>",
})
# What the user, a brief, metadata.json, a report or SKF's config states: a version or a version folder's name, a language,
# a kind of scope, a tier, a date, an IDE, a context file, the name of a project or a package, a Tessl workspace, and
# `{project_path}`, a folder, a repository's URL or a documentation URL. Where one is a whole argument it sits in single
# quotes; it can be a part of a path in double quotes.
STATED_VALUES = frozenset({
    "{version}", "<version>", "{requested_version}", "{resolved_version}", "{active_version}", "{baseline_version}",
    "{target_version}", "{keep_version}", "{new_version}", "{language}", "{brief.language}", "{language_hint}", "<language>", "<lang>",
    "<its language>", "{scope_type}", "{generation_date}", "{project_name}", "<campaign_name>", "{brief.name}",
    "{target_repo}", "{ides}", "{only_gaps}", "{tier_override}", "{require_tier}", "{vs_generated_at}", "{project_slug}",
    "{tessl_run_id}", "{tessl_workspace}", "{tessl_version}", "{project_path}", "{context-file}",
})
# A skill goes by its folder's name, which SKF reads as it is; a stack, a unit of a source, and the owner of a run's lock,
# which holds a skill's name. The commands of Export Skill and Drop Skill give a skill's name after `=` or `--` (NAMED), but
# to skf-skill-inventory.py after a space; the others give it after a space, too.
NAMES = frozenset({
    "{skill_name}", "{skill-name}", "{target_skill}", "{old_name}", "{new_name}", "{stack_name}", "{name}", "{the name}",
    "{unit_name}", "{unit-name}", "{draft_name}", "{lock_owner}", "{run_owner}", "{stale_replaced.held_by}", "{test_report_run_id}",
})
# What a brief, metadata.json or the provenance map stored, the version folders on disk, and the lists that hold the
# names and header comments of the repository's files, by the names that stood in commands before a helper read them from
# their file.
STORED_VALUES = frozenset({
    "<metadata.source_ref>", "<metadata.source_commit>", "{map_source_ref}", "{baseline_ref}", "{baseline_commit}",
    "{pinned_commit}", "{source_commit}", "{pinned_short_sha}", "{brief.target_ref}", "{brief.target_version}",
    "{brief.version}", "{prior_stack_version}", "{prior_libraries}",
    "{comma-separated affected_versions}", "{comma-separated renamed_versions}",
    "{source_repo}", "{scripts_inventory-or-[]}", "{assets_inventory-or-[]}", "{scripts-inventory-or-[]}", "{assets-inventory-or-[]}",
})
# Every other name outside single quotes is a folder or a file of this machine (FOLDERS), in double quotes, a script that
# `uv run` starts, which may stand bare, or one of the words below, by what keeps it one word as it stands. A name that is new to the commands is looked at, then listed here or
# above: test_every_other_value_of_a_command_is_listed holds the lists and the commands to each other.
WORDS = {
    "a number, or true or false": {
        "<i>", "<index>", "<n>", "<exit_code>", "<quality_score>", "{HEAD_CAP}", "{N}", "{batch}", "{bytes_freed}",
        "{demo_files_excluded}", "{files_count}", "{judge_claims}", "{manual_sections_preserved}",
        "{qualityGateSoftFallback}", "{qualityGateSoftTarget}", "{runner_timeout}", "{top_k}", "{tree_timeout}",
        "{ccc_index_fresh}", "{ccc_skip_index}", "{i}", "{n}", "{c}", "{h}", "{index}", "{removed index}", "{added index}",
        "{count}", "{fetch_failed}", "{skipped_null_hash}"},
    "one of the words the step, a helper or a schema gives": {
        "<class>", "<code>", "<decision|auto|event>", "<family>", "<halt_reason>", "<reason>", "<rule-id>", "<set>",
        "<state>", "<step slug>", "<workflow>", "{workflow}", "{severity}", "{coverage_surface}",
        "{created|reacted|commented}", "{detect|none}", "{drop_mode}", "{dry-run|detect-only}", "{emit_target}",
        "{orphan_action}", "{orphan_mode}", "{pipeline_sessions}", "{registry}", "{source|component-library}",
        "{source|docs-only|component-library}", "{unit_scope_type}", "{workspace_kind}", "{update_type}",
        "{source_diff_status}", "{source_tree_status}", "{workspace_drift_status}", "{tier}", "{forge_tier}",
        "{detected_tier}", "{current_tier}", "{calculated_tier}", "{category}", "<field>", "{manifest_kind}",
        "<empty, blank, or N characters long>"},
    "a commit, a hash, a date, a time or an id made of letters, digits and `-`": {
        "{record_commit}", "{target_commit}", "{head_short_sha}", "{claims_plan_sha256}", "{fp}", "{legacy_fp}",
        "{today}", "{timestamp}", "{run_id}", "<run_id>"},
    "a repository of SKF's own health check, as its config gives it, or the URL `gh` printed for an issue": {
        "{healthCheckRepo}", "{healthCheckOwnerRepo}", "{healthCheckHostFlag}", "{issue_url}"},
    "a file extension the step names": {"<extension>"},
    "a recipe's id and kind in SKF's own recipe file, and the fields of the Python text that prints them": {
        "{recipe_id}", "{node_kind}", "{KIND}", "{RECIPE}", "{f}", "{ln}", "{sig}", "{src}"},
    "a title the step keeps free of quotes, `$`, backticks and backslashes": {"{title}"},
    "the version number `qmd --version` prints": {"{qmd_version}"},
    "a mark typed as it stands, which the emitter fills from --stderr-from": {"<message>"},
    "a list, a flag or a command whose step says how each part is quoted": {
        "<each existing_skills name, in single quotes>", "<each project_paths entry, in single quotes>",
        "<the scan_roots entry of each, quoted, in the same order>", "<the settled source>",
        "<the other map fields as JSON>", "{batch_paths}", "{each file in context_files_updated, quoted}",
        "{each path in affected_directories, quoted, space-separated}", "{each path in leftover_folders, quoted}",
        "{each version in target_versions, each in single quotes, space-separated}", "{target_paths}",
        "{the skill_roots of each target_context_files entry, each quoted}", "{pinned_branch_flag}", "{ref_flag}",
        "{onComplete}", "{onCompleteCommand}"},
    "a part of a command a sentence describes and no step types": {
        "<component-id>", "<name>", "<query>", "<tool>", "{reason}"},
}
# The folders and the files of this machine, and the files a run writes: in double quotes, alone or in a path.
FOLDERS = frozenset({
    "<a quick JSON>", "<architectureDoc>", "<architecture_doc_path>", "<brief-file>", "<brief_path>",
    "<campaign.directive_path>", "<directive_path>", "<extraction-bundle.json>", "<helper output>", "<helper>",
    "<journal>", "<ledger>", "<manifest name>", "<manifest-file>", "<metadata.json>", "<parser>", "<path>",
    "<preflight>", "<resolved-brief-path>", "<run-folder>", "<skill-dir>", "<skill-md-path>", "<skill_package>",
    "<source folder>", "<source root>", "<staging-skill-dir>", "<summary_path>", "<that file>", "<the JSON>",
    "<the brief>", "<the path's scan root>", "<the runner's JSON>", "<tree>", "{analysis_doc}", "{applyResult}",
    "{architecture_doc_path}", "{architecture_doc}", "{auditDataFolder}", "{backupFile}", "{batchFile}",
    "{baseline_record}", "{batchMapFile}", "{batchOutputPath}", "{batchResultsFile}", "{batch_dir}", "{briefFile}", "{brief_file}",
    "{brief_path}", "{bundleFile}", "{campaignWorkspacePath}", "{cccGitHygieneHelper}", "{ccc_root}",
    "{checkWorkspaceDriftHelper}", "{claimsLedgerFile}", "{co_imports_json}", "{component_scan}", "{components_json}",
    "{composeEntriesFile}", "{content_file}", "{context_file_1}", "{context_file_2}", "{context_file}",
    "{context_path}", "{decisionLogFile}", "{detected_json}", "{dismissedFile}", "{docMentionsFile}", "{docs_staging}",
    "{draftFile}", "{draftFolder}", "{draft_path}", "{driftReportTemplatePath}", "{earlier_run_dir}", "{embedder_file}",
    "{excludes_file}", "{exportRecordsFile}", "{export_stage_dir}", "{extractionPatternsData}", "{extractionSnapshot}",
    "{extraction_inventory}", "{extraction_json}", "{folder}", "{libraryVersionsFile}", "{forgeTierConfig}", "{forgeTierFile}", "{forge_data_folder}",
    "{forge_evidence_report}", "{forge_provenance_map}", "{forge_version}", "{importCountsFile}", "{input_dir}",
    "{inspectResult}", "{inventoryFile}", "{kickoffTemplate}", "{language_guide_json}", "{ledgerFile}",
    "{localFallbackFolder}", "{manual_inventory}", "{new_forge_group}", "{new_skill_group}", "{old_forge_group}",
    "{old_skill_group}", "{outputFileLatest}", "{outputFile}", "{outputFolderPath}", "{pairsFile}", "{paths_file}",
    "{path}", "{pinResultsFile}", "{planFile}", "{preferencesFile}", "{previousReport}", "{project-root}",
    "{project_root}", "{promoteResult}", "{provenanceMap}", "{provenanceResultsFile}", "{provenance_map_path}",
    "{publishedReportFile}", "{query_file}", "{ratify_source_path}", "{read_by_eye_json}", "{recipe_file}",
    "{reference_root}", "{refinementRulesData}", "{remote_clone_path}", "{reportFile}", "{reportHeadingsFile}",
    "{reportTemplatePath}", "{reportTemplate}", "{report_file}", "{resolved-target-path}", "{resolved_skill_package}",
    "{resultContextFile}", "{result_json_path}", "{result_path}", "{root}", "{runFile}", "{run_dir}", "{scan_list}",
    "{scan_root}", "{scopeFile}", "{scratch}", "{sidecarFile}", "{sidecar_path}", "{signatureShadowFile}",
    "{skill-root}", "{skillDir}", "{skill_group}", "{skill_package}", "{skill_path}", "{skill_staging}",
    "{skillsOutputFolder}", "{skills_output_folder}", "{snippet_skill_root_override}", "{source_changed_files}",
    "{source_path}", "{source_root_override}", "{source_root}", "{source_tree}", "{stackInventoryFile}", "{stateFile}",
    "{stats_json}", "{step_file}", "{target_skill_root}", "{templateFile}", "{temporal_feeder}", "{test_report_path}",
    "{the unit's tree_file}", "{tree}", "{unitsFile}", "{verify_json}", "{version_staging}", "{vs_report_path}",
    "{workspace_clone}",
})
# The steps in which `{source_ref}` is the ref a tree was read at in this run, which skf-source-tree.py picked and checked.
# Anywhere else it is the one metadata.json records.
SOURCE_REF_READ_NOW = ("skf-create-skill/", "bmod-skf/")
# The paths, folders and globs a repository picks, the exports its source names, and the search words made of them. A
# command takes none of these names, quoted or not.
PATH_VALUES = frozenset({
    "{file}", "{source_file}", "{unit_root}", "{registry_file}", "{scope.registry_path}", "{pattern}", "{glob}",
    "{monorepo_workspace}", "{scope_hint}", "<entry path>", "<manifest path>", "<entry-file>", "<the manifest>",
    "<package>", "<path or glob>", "<glob>", "<exclude glob>", "<include glob>", "<folder>", "<that folder>",
    "<boundary path>", "<version file>", "<promoted document path>", "<the setup.py beside the manifest>",
    "<its module_folders[] entry>", "{export_name}", "{query}",
})
# What the user types in the chat, an argument of a workflow or a call of one, and what a script of the user's runs.
USER_CALLS = frozenset({
    "--architecture-doc <path>", "--batch <file>", "--brief <file>", "--context-file <file>", "--context-file {context_file}",
    "--description \"<string>\"", "--exports \"<name1,name2,...>\"", "--from <skill>", "--from=<skill>",
    "--headless --architecture-doc <path>", "--intent-hint <text>", "--judge-claims=<on|off|changed>",
    "--language-hint <lang>", "--manifest <file>", "--only=<run_id>:<ids>", "--orphan-action=<keep|remove>", "--pin <ref>",
    "--pin <version>", "--prd <path>", "--previous-report <path>", "--project-path <path>", "--require-tier <tier>",
    "--require-tier {require_tier}", "--require-tier=<Quick|Forge|Forge+|Deep>", "--scope-hint <path>", "--scope-hint <text>",
    "--scope-skills <names>", "--source-root <path>", "--surface=<export|command>", "--target-ref <ref>",
    "--target-ref <target_ref>", "--target-ref {upstream_ref}", "--target-refs <mapping>", "--target-refs <path:ref,...>",
    "--target-version <version>", "--threshold=<N>", "--threshold=<min>", "--tier=<Quick|Forge|Forge+|Deep>",
    "--version <v>", "--version <version>", "--vs-report-path <path>", "campaign resume [--from=<skill>] [--unattended]",
    "resume --run-id <run_id>", "claude -p \"<prompt>\"", "skf-quick-skill --batch {batchFile}",
    "skf-refine-architecture --headless --architecture-doc <arch_path> --vs-report-path <report_path|none> "
    "[--scope-skills <names>]",
})
# What a helper runs itself, with its arguments as a list, and an example that explains one: no shell reads these either.
HELPER_CALLS = frozenset({
    "tessl review run <copy> --workspace <tessl_review_workspace> --no-wait --json", "tessl review view <run id>",
    "tessl review view <run id> --json", "tessl review <target>", "tessl eval cancel [--json] [--wait] <id>",
    "--captured-description <value>", "version bump --prior <v> --prior-libraries <a,b> --libraries <a,c>",
})
FENCE_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})([^\n]*)\n(.*?)^[ \t]*\1[ \t]*$", re.M | re.S)
PLACEHOLDER_RE = re.compile(r"\{[A-Za-z_][^{}\n\"]{0,200}\}|<[A-Za-z_][^<>\n]{0,200}>")
SPAN_RE = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)", re.S)
# What starts a command in a sentence: a tool; or, for a part of one, an option, a short one or the `--` before the plain
# arguments too, or a script's subcommand with an option after it.
TOOL = (r"(?:uv run|uvx|git|gh|cat|cp|mv|rm|mkdir|printf|echo|npx|npm|python3?|ccc|qmd|ast-grep|find|grep|cd|test|curl|awk|"
        r"bash|sh|ln|case|head|xargs|tessl|claude|\{onComplete(?:Command)?\})\s")
OPTION = r"\[?(?:--[a-z\s]|-[A-Za-z]\s)"
COMMAND_RE = re.compile(rf"{TOOL}|{OPTION}|[a-z][a-z-]*(?: [a-z][a-z-]*)? \[?--[a-z]|[\w-]+\.py\s")
# A command after a colon, or an option with the value it takes, in a line that is no command itself.
IN_LINE_RE = re.compile(rf"""(?<=: ){TOOL}.*|(?<![\w-]){OPTION}[\w-]*[= ]?(?:"[^"]*"|'[^']*'|[^\s"'(]*[{{<]\S*)""")
HEREDOC_BODY_RE = re.compile(r"(<<-?\s*'(\w+)'[^\n]*\n).*?^[ \t]*\2[ \t]*$", re.M | re.S)


def _commands(text: str) -> list[tuple[int, str, bool]]:
    """(line, command, whole) of each shell block of `text`, without its comments and heredoc bodies; of each line of a
    block that names no language, and each comment of a shell block, that is a command or holds one after a colon or an
    option with its value; and of each command, or part of one (`whole` False), that a sentence gives in backticks."""
    found, rest = [], text

    def add(line: int, command: str) -> None:
        if command.replace("\\|", "|") not in USER_CALLS | HELPER_CALLS:
            found.append((line, command, re.match(rf"\(?{TOOL}", command) is not None))

    for m in FENCE_RE.finditer(text):
        rest = rest[:m.start()] + re.sub(r"[^\n]", " ", m.group(0)) + rest[m.end():]
        line, body = text[:m.start()].count("\n") + 1, HEREDOC_BODY_RE.sub(r"\1", m.group(3))
        prose = []
        if (m.group(2).split() or [""])[0].lower() in ("bash", "sh", "shell", "console", "zsh"):
            prose = re.findall(r"^[ \t]*#[^\n]*$", body, re.M)
            found.append((line, re.sub(r"^[ \t]*#[^\n]*$", "", body, flags=re.M), True))
        elif not m.group(2).strip():
            for call in map(str.strip, re.sub(r"\\\n[ \t]*", "", body).splitlines()):
                add(line, call) if COMMAND_RE.match(call) else prose.append(call)
        for held in (held.group(0) for text_line in prose for held in IN_LINE_RE.finditer(text_line)):
            if PLACEHOLDER_RE.search(held):
                add(line, held)
    for m in SPAN_RE.finditer(rest):
        # A pipe's second half is a command of its own, and a bracket opens a chain of them.
        span = re.sub(r"^\| ", "", m.group(2).strip())
        if COMMAND_RE.match(span.removeprefix("(")):
            add(rest[:m.start()].count("\n") + 1, span)
    return found


def _placeholders(command: str) -> list[tuple[re.Match, str]]:
    """Each placeholder of a command, with the quote it stands in: `'`, `"`, or "" for none. `$(` starts afresh, and a
    `${name}` is no placeholder."""
    out, outer, quote, i = [], [], "", 0
    while i < len(command):
        char = command[i]
        m = PLACEHOLDER_RE.match(command, i)
        if m and command[max(i - 1, 0)] != "$":
            out.append((m, quote))
            i = m.end()
            continue
        if quote == "'":
            quote = "" if char == "'" else quote
        elif char == "\\":
            i += 1
        elif command.startswith("$(", i):
            outer.append(quote)
            quote = ""
            i += 1
        elif char == '"':
            quote = "" if quote else '"'
        elif char == "'" and not quote:
            quote = "'"
        elif char == ")" and not quote and outer:
            quote = outer.pop()
        i += 1
    return out


def _bare(command: str) -> list[str]:
    """The placeholders of a command that are not inside single quotes."""
    return [m.group(0) for m, quote in _placeholders(command) if quote != "'"]


def _every_command() -> list[tuple[str, int, str, bool]]:
    """(file, line, command, whole) of every command under skills/."""
    return [(path.relative_to(SKILLS).as_posix(), line, command, whole) for path in sorted(SKILLS.rglob("*.md"))
            for line, command, whole in _commands(path.read_text(encoding="utf-8"))]


def _outside_commands() -> list[tuple[str, int, str, bool]]:
    """Those that hold a value from outside."""
    return [(path, line, command, whole) for path, line, command, whole in _every_command()
            if any(value in command for value in OUTSIDE_VALUES)]


def test_the_reader_sees_every_form_a_command_takes():
    text = ("Run `git clone '{ref}'` or pass `--branch \"{ref}\"`.\n\n~~~bash\ngit log {ref} # it's\n~~~\n\n"
            "   ```sh title=x\n   # it's a \"{ref}\"\n   git log \"{ref}\" '{a}' \"it's\" {b}\n   ```\n\n"
            "```bash\ncat <<'X' > '{ref}'\n{ref}\nX\n```\n\n```json\n{ref}\n```\n\n"
            "```\nuv run {x} \\\n  --a {ref}\nthe ref is {b}\n```\n\n```\n{b}\n```\n")
    assert [_bare(command) for _line, command, _whole in _commands(text)] == [
        ["{ref}"], ["{ref}", "{b}"], [], ["{x}", "{ref}"], [], ["{ref}"]]
    text = ("Add `-c {a}`, `-- {_a}`, `| uv run {b} --x={c}`, `(cd \"{d}\" && ls)`, `sub --e \"{f}\"`, `{a} b`, `--tier <x\\|y>` or "
            "`--pin <ref>`.\n\n```bash\n# with -c {a}/x.yml (see {b})\nls\n```\n\n```\nFirst run: git -C {d} log\n"
            "  → add --x \"{e}/f\" (or {b})\nthe {a}: {b}\n```\n")
    assert [(command, whole) for _line, command, whole in _commands(text)] == [
        ("\nls\n", True), ("-c {a}/x.yml", False), ("git -C {d} log", True), ('--x "{e}/f"', False), ("-c {a}", False),
        ("-- {_a}", False), ("uv run {b} --x={c}", True), ('(cd "{d}" && ls)', True), ('sub --e "{f}"', False), ("--tier <x\\|y>", False)]
    assert _bare("-- {_a} '{_b}' <_c>") == ["{_a}", "<_c>"]
    # A fence inside a quote is read when it is one of backticks and its word is a tool's, and a tool that TOOL does not name
    # when a `--` option follows.
    quoted = {word: [_bare(command) for _line, command, _whole in _commands(f"> ```{word}\n> git clone {{a}}\n> ```\n")]
              for word in ("bash", "sh", "python", "shell", "console", "zsh", "json", "")}
    assert quoted == {word: [["{a}"]] if word in ("bash", "sh", "python") else [] for word in quoted}
    assert list(_commands("> ~~~bash\n> git clone {a}\n> ~~~\n")) == []
    for call, block, sentence in (("jq --arg x {a} {b}", ["{a}", "{b}"], ["{a}", "{b}"]), ("jq -r {a} {b}", ["{a}"], []),
                                  ("$ git -C {a} log {b}", ["{a}"], []), ("jq {a}", [], []), ("version order {a} {b}", [], []),
                                  ("skf-name.py {a} check", ["{a}"], ["{a}"]), ("skf-name.py", [], [])):
        for text, read in ((f"```\n{call}\n```\n", block), (f"Run `{call}`.\n", sentence)):
            assert [name for _line, command, _whole in _commands(text) for name in _bare(command)] == read, text
    typed = """a {a} '{b}' "{c}" "x $(b '{d}' "{e}" {f}) {g}" ${HOME} \\"{h} "it's {i}\""""
    assert [(m.group(0)[1], quote) for m, quote in _placeholders(typed)] == [
        ("a", ""), ("b", "'"), ("c", '"'), ("d", "'"), ("e", '"'), ("f", ""), ("g", '"'), ("h", ""), ("i", '"')]


def test_the_listed_values_from_outside_sit_in_single_quotes():
    commands = _outside_commands()
    bare = [(path, line, value) for path, line, command, _whole in commands for value in _bare(command)
            if value in OUTSIDE_VALUES]
    assert bare == [], "somebody outside the project, or the user, picks these: write each as '<value>'"
    seen = {value for path, _line, command, _whole in commands for value in OUTSIDE_VALUES if value in command}
    assert seen == OUTSIDE_VALUES, "no command holds this name: drop it from its list"
    # An option takes such a value after `=`, so one that starts with `-` is no option of its own.
    spaced = [(path, line, m.group(0)) for path, line, command, _whole in commands
              for m in re.finditer(r"--(?!quiet )[a-z-]+ '(?:\{[^{}'\n]+\}|<[^<>'\n]+>)'", command)
              if any(value in m.group(0) for value in OUTSIDE_VALUES) and "{skillInventoryHelper}" not in command]
    assert spaced == [], "write --option='<value>'"


def test_a_stated_value_that_is_a_whole_argument_sits_in_single_quotes():
    wrong, seen = [], set()
    for path, line, command, whole in _every_command():
        for m, quote in _placeholders(command):
            if m.group(0) not in STATED_VALUES | NAMES:
                continue
            seen.add(m.group(0))
            before = command[:m.start()]
            # A word in double quotes that holds a `/` is a path, and one with a space a warning's or a message's text.
            word = before[before.rfind('"') + 1:] + command[m.start():].split('"')[0]
            # After `=`, but for skf-skill-inventory.py, whose own parser takes it after a space.
            spaced = whole and m.group(0) in STATED_VALUES and re.search(r"--[a-z-]+ '$", before) and "nventory" not in before
            if not quote or quote == '"' and not re.search(r"[/\s]", word) or spaced:
                wrong.append((path, line, command[max(m.start() - 40, 0):m.end() + 1]))
    assert wrong == [], "write it as --option='<value>'"
    assert seen == STATED_VALUES | NAMES, (STATED_VALUES | NAMES) - seen


# The files whose commands take a skill by any name, one that starts with a single `-` among them.
NAMED = ("skf-export-skill/", "skf-drop-skill/", "bmod-skf/scripts/shared/references/snippet-content-rules.md")


def test_export_and_drop_take_a_skill_whose_name_starts_with_a_dash():
    """Each option of theirs gets the name after `=`, but for skf-skill-inventory.py, whose own parser takes it after a
    space, and skf-manifest-ops.py gets it after `--`."""
    calls = [(path, call.strip()) for path, _line, command, _whole in _every_command() if path.startswith(NAMED)
             for call in re.sub(r"\\\n\s*", "", command).splitlines() if "uv run" in call]
    named = [(path, call) for path, call in calls if re.search(r"'(?:\{(?:skill|target|requested)[^}]*\}|<name>)'", call)]
    assert len(named) > 12, named
    wrong = [(path, call) for path, call in named if "{skillInventoryHelper}" not in call and (
        re.search(r"--[a-z-]+ '", call) or "{manifestOpsHelper}" in call and not re.search(r" -- '\{(?:skill-name|target_skill)\}'", call))]
    assert wrong == [], "write --option='<name>', or the name after ` -- `"


def _scripts() -> dict[str, str]:
    """The names the steps give SKF's scripts, by a step file's own fields or in a sentence, with the script of each."""
    bound = re.compile(r"^(\w+): '[^'\n]*?([\w-]+\.py)'$|`\{(\w+)\}` (?:←|is) [^\n]{0,90}?\b([\w-]+\.py)\b", re.M)
    return {a or b: x or y for path in sorted(SKILLS.rglob("*.md"))
            for a, x, b, y in bound.findall(path.read_text(encoding="utf-8"))}


def test_every_other_value_of_a_command_is_listed():
    """Of each command, and each option a sentence gives: a value outside single quotes is one of WORDS, or stands in
    double quotes and is in FOLDERS, or in NAMES or STATED_VALUES, whose own test says where. A script `uv run` starts may
    stand bare. No list holds a name of another, and WORDS and FOLDERS none that no command holds: OUTSIDE_VALUES,
    STATED_VALUES and NAMES have a test of their own for that, and STORED_VALUES and PATH_VALUES are the names no command holds."""
    words, scripts, seen, wrong = set().union(*WORDS.values()), _scripts(), set(), []
    for path, line, command, _whole in _every_command():
        for m, quote in _placeholders(command):
            name = m.group(0)
            if quote == "'" or name[1:-1] in scripts and re.search(r'uv run "?$', command[:m.start()]):
                continue
            if name in words or quote and name in FOLDERS | NAMES | STATED_VALUES:
                seen.add(name)
            else:
                wrong.append((path, line, quote, name))
    assert wrong == [], "look at what picks this value: single quotes, a file, or a list above"
    assert (words | FOLDERS) - seen == set(), "no command holds these outside single quotes"
    lists = [*WORDS.values(), FOLDERS, NAMES, STATED_VALUES, OUTSIDE_VALUES, STORED_VALUES, PATH_VALUES]
    assert sum(map(len, lists)) == len(set().union(*lists)), "a name stands in two lists"


def test_each_call_no_shell_reads_is_one_a_step_file_holds():
    """USER_CALLS and HELPER_CALLS are left out of every check above, each by its whole text."""
    text = "\n".join(path.read_text(encoding="utf-8").replace("\\|", "|") for path in SKILLS.rglob("*.md"))
    assert [call for call in sorted(USER_CALLS | HELPER_CALLS) if f"`{call}`" not in text and f"\n{call}\n" not in text] == []


# The line of each skf-* SKILL.md on the quotes of its commands.
KEEP_QUOTES = ("- Commands need a POSIX shell. Keep the quotes they show, or a value's text may run: in single quotes write "
               "its `'` as `'\\''`, in double quotes put `\\` before its `\"`, `$`, `` ` `` and `\\`. Put double quotes "
               "around a bare path, a helper's too.")
# The tool that a shell runs when it reads a part of the texts below as a command: it makes a file the tests look for.
MARK = "skf_marker"
SUBSTITUTED = "$" + f"({MARK})" + "`" + MARK + "`"
ANY_TEXT = f"-a'{SUBSTITUTED}\"; {MARK}; #"
# The name of a folder of this machine.
FOLDER = f"it's  $HOME \"{SUBSTITUTED}\" \\\\ & (b); *"
STUBS = ("uv", "git", "gh", "curl", "ccc", "qmd", "ast-grep", "awk", "npx", "python3", "claude", "cat", "head", "rm",
         "cp", "mv", "ls", "find", "grep", "xargs", "sort", "wc", "tr", "sed", "ln", "mkdir", "rmdir", "mktemp",
         "date", "timeout", "_onComplete_", "_onCompleteCommand_")
# What the shell does itself, handed to a stub too, so that its words are seen and a chain of commands goes on.
BUILTINS = "".join(f'{name}() {{ uv "$@"; }}\n' for name in ("cd", "echo", "printf", "test"))
# A command with a part that a run may leave out or repeat: a branch, a loop, a variable.
BRANCHES_RE = re.compile(r'\|\||(?:^|[\s;(])(?:(?:else|elif|case|for|while)\b|[!\[] |\w+=")', re.M)


def test_every_workflow_says_how_to_write_a_value_inside_the_quotes():
    owners = sorted(path.parent.name for path in SKILLS.glob("skf-*/SKILL.md"))
    assert len(owners) == 16, owners
    for owner in owners:
        lines = [line for line in _read(f"{owner}/SKILL.md").splitlines() if "POSIX shell" in line]
        assert lines == [KEEP_QUOTES], owner


@POSIX
@pytest.mark.parametrize("shell", SHELLS)
def test_a_text_written_as_that_line_says_stays_one_word(tmp_path, shell):
    for text in (ANY_TEXT, FOLDER, "it's \"a\" $HOME `b` \\", "'", '"', "\\", "a\\\\'\"$"):
        typed = f"printf '%s|' '{_quoted(text)}' \"{_escaped(text)}\""
        assert _in_shell(shell, typed, tmp_path).stdout == f"{text}|{text}|"


def _filled(command: str, redirects: bool = False) -> tuple[str, int]:
    """A documented command as an agent types it, its optional parts kept, and how many texts it holds: ANY_TEXT for each
    placeholder in single quotes, FOLDER for each one in double quotes. A bare one gets its name as one word. A heredoc
    is left out, and without `redirects` the file a redirect names is one more argument."""
    command = re.sub(r"<<-?\s*'\w+'", "", command.replace("\\\n", " "))
    if not redirects:
        # The `>"` that ends a `"<path>"` is no redirect, so each placeholder is out of the text meanwhile.
        held = [m.group(0) for m in PLACEHOLDER_RE.finditer(command)]
        command = PLACEHOLDER_RE.sub("\0", command)
        command = re.sub(r'(\)|done)?[ ]*\d?(?<!<)(?:>>|[<>])\s*(?=")', lambda m: f"{m[1]}; uv " if m[1] else " ", command)
        command = re.sub("\0", lambda _m: held.pop(0), command)
    for _ in range(3):  # `[--x='<v>']`, `['<v>']...`, one inside another
        command = re.sub(r"\[((?:--|&& |'<|\"<)[^\[\]]*)\](?:\.\.\.)?", r"\1", command)
    command = re.sub(r"(?<=[\w'\">])\s*\.\.\.(?=\s|$)", "", command).replace("<...>", "x")
    typed, end, texts = "", 0, 0
    for m, quote in _placeholders(command):
        text = {"'": _quoted(ANY_TEXT), '"': _escaped(FOLDER)}.get(quote) or re.sub(r"\W+", "_", m.group(0))
        typed += command[end:m.start()] + text
        end, texts = m.end(), texts + bool(quote)
    return typed + command[end:], texts


def test_a_command_is_filled_with_a_text_in_every_quoted_place():
    """A folder named `<...>` in double quotes too, whose `>"` is no redirect, beside three that are."""
    word, folder = _quoted(ANY_TEXT), _escaped(FOLDER)
    assert _filled("""uv run "<helper>" a '<reason>' --path "<path>" < "{b}/c" 2> "<d>" && (ls {e}) >> "{f}\"""") == (
        f"""uv run "{folder}" a '{word}' --path "{folder}" "{folder}/c" "{folder}" && (ls _e_); uv "{folder}\"""", 6)
    assert _filled('cat "<a>" > "<b>"', redirects=True) == (f'cat "{folder}" > "{folder}"', 2)


@POSIX
@pytest.mark.parametrize("shell", SHELLS)
def test_each_command_hands_on_a_quoted_value_as_it_is(tmp_path, shell):
    """Each command as typed, with stubs for the tools it names: the shell can read it and runs no text of a value, and
    a command with no branch, loop or variable hands each text on as it is, once per place."""
    tools, called = tmp_path / "bin", tmp_path / "called"
    tools.mkdir()
    # Each stub logs its arguments, and its stdin when one of them is `-`.
    scripts = dict.fromkeys(STUBS, 'for arg; do printf \'%s\\036\' "$arg" >> "$ARGV_LOG"; [ "$arg" != - ] || '
                                   f'{shutil.which("cat")} >> "$ARGV_LOG"; done')
    for name, script in {**scripts, MARK: f': > "{called.as_posix()}"'}.items():
        (tools / name).write_text(f"#!/bin/sh\n{script}\n", encoding="utf-8")
        (tools / name).chmod(0o755)
    where: dict[tuple[str, int], str] = {}
    for path, line, command, whole in _every_command():
        where.setdefault(_filled(command if whole else f"uv {command}"), f"{path}:{line}")

    def typed_in(number: int, typed: str) -> tuple[int, str]:
        work, log = tmp_path / f"{number}", tmp_path / f"{number}.log"
        work.mkdir()
        log.write_bytes(b"")
        done = subprocess.run([shutil.which(shell), "-c", BUILTINS + typed], cwd=work, capture_output=True, text=True,
                              encoding="utf-8", timeout=60, stdin=subprocess.DEVNULL,
                              env={"PATH": tools.as_posix(), "ARGV_LOG": log.as_posix(), "HOME": "/elsewhere"})
        got = log.read_text(encoding="utf-8")
        return got.count(ANY_TEXT) + got.count(FOLDER), done.stderr

    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(typed_in, range(len(where)), [typed for typed, _texts in where]))
    wrong = [f"{place}: {got} of {texts}\n{typed}\n{errors}"
             for ((typed, texts), place), (got, errors) in zip(where.items(), results)
             if (got != texts and not BRANCHES_RE.search(typed))
             or re.search("yntax error|nterminated|nexpected", errors)]
    assert wrong == [], "\n\n".join(wrong)
    assert not called.exists(), "a part of a value ran"
    assert len(where) > 1000 and sum(texts for _typed, texts in where) > 1500, len(where)
    # The stub does see a call.
    subprocess.run([shutil.which(shell), "-c", MARK], cwd=tmp_path, timeout=60, env={"PATH": tools.as_posix()})
    assert called.exists()


# What a warning typed into a command may hold beside its own words: a skill's name, a folder, a count or a code. Any other
# warning goes to a file.
WARNING_PARTS = frozenset({
    "{name}", "{skill-name}", "{skill_name}", "{old_name}", "{path}", "{forge_data_folder}", "{source_tree}",
    "{count}", "{fetch_failed}", "{skipped_null_hash}", "<empty, blank, or N characters long>", "<code>",
    "<the problem codes>", "{manifest_kind}", "{head_short_sha}",
})
# The marks for a whole warning, each once in the file whose text, just above, gives the warning in the step's own words, and
# in the convention every step follows.
WARNING_MARKS = {
    ("skf-create-skill/references/fetch-docs.md", "<the warning>"),
    ("skf-create-skill/references/fetch-temporal.md", "<the warning>"),
    ("skf-create-skill/references/generate-artifacts.md", "<the warning>"),
    ("skf-verify-stack/references/coverage.md", "<the warning to record>"),
    ("bmod-skf/scripts/shared/references/headless-gate-convention.md", "<warning>"),
    ("bmod-skf/scripts/shared/references/headless-gate-convention.md", "<another>"),
}
WARNING_RE = re.compile(r"""--warning[ =]('[^']*'|"(?:\$\(cat "[^"]*"\)|[^"])*")""")


def test_a_warning_typed_into_a_command_is_sentences_of_the_step():
    """A warning that quotes the user, a helper, a page or the repository goes through a file, which the command reads."""
    typed, marks, files = set(), [], 0
    for path, line, command, _whole in _every_command():
        for text in WARNING_RE.findall(command):
            words = re.sub(r'\$\(cat "[^"]*"\)', "", text)
            files += words != text
            if re.fullmatch(r"(['\"])<[^<>]*>\1", words):
                marks.append((path, words[1:-1]))
                continue
            held = {m.group(0) for m in PLACEHOLDER_RE.finditer(words)}
            assert held <= WARNING_PARTS, (path, line, text)
            typed |= held
    assert typed == WARNING_PARTS and files > 40, (WARNING_PARTS - typed, files)
    assert sorted(marks) == sorted(WARNING_MARKS), "each of these stands once in its file"


def _helper_options() -> dict[tuple[str, str], set[str]]:
    """(script, subcommand) of each helper call that gives an option a value from outside, with those options."""
    scripts = {name: script for name, script in _scripts().items() if script.startswith("skf-")}
    found: dict[tuple[str, str], set[str]] = {}
    for path, _line_, command, _whole in _outside_commands():
        for call in re.split(r"&&|;|\|", command.replace("\\\n", " ")):
            for line in call.splitlines():
                m = re.search(r'uv run "?\{(\w+)\}"?(?: ([a-z][a-z-]+)(?= ))?(.*)', line)
                options = {name for name, value in re.findall(r"(--[a-z-]+)='([^']*)'", m.group(3) if m else "")
                           if any(outside in value for outside in OUTSIDE_VALUES)}
                if options and m.group(1) in scripts:
                    found.setdefault((scripts[m.group(1)], m.group(2) or ""), set()).update(options)
    return found


# But for two git calls, a checkout and a fetch, that a halt of Update Skill shows the user with the pinned commit: no helper
# runs them, so it stands there in single quotes.
SHOWN_COMMIT = ("skf-update-skill/references/gap-spot-check.md", "{source_commit}")


def test_the_listed_stored_values_stand_in_no_command():
    """The names of STORED_VALUES, and `{source_ref}` where it is the one metadata.json records."""
    held = [(path, line, value) for path, line, command, _whole in _every_command() for value in STORED_VALUES
            if value in command]
    shown = [row for row in held if (row[0], row[2]) == SHOWN_COMMIT]
    assert len(shown) == 2, "Update Skill's halt shows the pinned commit in two calls"
    held = [row for row in held if row not in shown]
    held += [(path, line, "{source_ref}") for path, line, command, _whole in _every_command()
             if "{source_ref}" in command and not path.startswith(SOURCE_REF_READ_NOW)]
    assert held == [], "have the helper read it from the file that records it"


# Calls that need a stored value, by helper and subcommand, with the option that names the file it stands in. Brief Skill's
# listing takes one as well in a ratify run: test-skf-brief-staged-inputs.py checks that sentence.
FILE_OPTIONS = {
    ("checkWorkspaceDriftHelper", ""): "--metadata", ("checkWorkspaceDriftHelper", "upstream"): "--provenance-map",
    ("sourceTreeHelper", "open"): "--metadata", ("sourceTreeHelper", "advance"): "--metadata",
    ("sourceTreeHelper", "resolve"): "--brief", ("sourceTreeHelper", "classify"): "--metadata",
    ("sourceTreeHelper", "ref"): "--brief", ("githubProbeHelper", "repo"): "--brief",
    ("detectDocsHelper", ""): "--brief", ("detectDocsHelper", "record-sources"): "--brief",
    ("fetchTemporalHelper", "repo"): "--brief", ("scanDocRotHelper", ""): "--brief",
    ("buildChangeManifestHelper", "rename-candidates"): "--metadata",
    ("skillInventoryHelper", "version order"): "--version-of",
    ("skillInventoryHelper", "version next-patch"): "--version-of",
    ("skillInventoryHelper", "version bump"): "--prior-metadata",
    ("countImportsHelper", "scope"): "--prior-metadata", ("renderMetadataStatsHelper", ""): "--lists",
    ("rewriteSkillNameHelper", ""): "--versions-file", ("verifyNoTraceHelper", ""): "--versions-file",
    ("manifestOpsHelper", "set"): "--version-of", ("updateActiveSymlinkHelper", "update"): "--version-of",
    ("updateActiveSymlinkHelper", "verify"): "--version-of",
}
# The calls of the same kind that one step gives another file or a value of its own run, each once: Audit Skill has no brief,
# Brief Skill asks for the address the user gave, before there is a brief, Update Skill's second `next-patch` takes the version the first one gave, and Drop Skill links and records the version the
# user keeps.
OTHER_FORMS = {
    ("skf-brief-skill/references/gather-intent.md", "githubProbeHelper", "repo"): "--repo='{url}'",
    ("skf-audit-skill/references/init.md", "sourceTreeHelper", "resolve"): "--metadata",
    ("skf-audit-skill/references/upstream-checkout.md", "sourceTreeHelper", "resolve"): "--metadata",
    ("skf-update-skill/references/merge-write.md", "skillInventoryHelper", "version next-patch"): "'{new_version}'",
    ("skf-drop-skill/references/execute.md", "updateActiveSymlinkHelper", "update"): "--version='{keep_version}'",
    ("skf-drop-skill/references/execute.md", "manifestOpsHelper", "set"): "'{keep_version}'",
}
# The options of the same helpers that take such a value typed. They stay for a caller of the script.
TYPED_OPTION_RE = re.compile(r"--(?:source-repo|pinned-commit|baseline-commit|baseline-ref|sizes-commit|expect-commit|commit|"
                             r"drift-pinned|prior|prior-version|prior-libraries|versions)(?=[ =\]]|$)")


def test_each_listed_call_names_the_file_of_its_stored_value():
    seen, others = set(), []
    for path, line, command, _whole in _every_command():
        for call in re.sub(r"\s*\\\n\s*", " ", command).splitlines():
            assert not (re.search(r'uv run "?\{', call) and TYPED_OPTION_RE.search(call)), (path, line, call)
            for (helper, sub), option in FILE_OPTIONS.items():
                # skf-manifest-ops.py takes the skills folder before its command.
                m = re.search(rf'uv run "?\{{{helper}\}}"? (?:"\{{skills_output_folder\}}" (?=[a-z]))?((?:[a-z][a-z-]* )*)', call)
                if m and m.group(1).strip() == sub and not re.search(r" --(?:check|help)\b", call):
                    seen.add((helper, sub))
                    if f"{option} " not in f"{call} ":
                        others.append((path, helper, sub))
                        assert f"{OTHER_FORMS.get(others[-1])} " in f"{call} ", (path, line, call)
    assert seen == set(FILE_OPTIONS), "a call is gone, or takes another form"
    assert sorted(others) == sorted(OTHER_FORMS), "each of these stands once in its file"


@POSIX
@pytest.mark.parametrize("shell", SHELLS)
def test_each_stats_call_counts_the_scripts_and_assets_of_its_file(tmp_path, shell):
    """Create Skill's call and Update Skill's three, as typed, each with the one lists file its workflow writes. The
    payload holds the two export counts, or nothing for a docs-only skill."""
    lists = {"scripts": [{"file": "scripts/a.sh", "purpose": "prints the user's $HOME"}],
             "assets": [{"file": "assets/a"}, {"file": "assets/b"}]}
    written = {"skf-create-skill": ("inventory.json", {f"{kind}_inventory": rows for kind, rows in lists.items()}),
               "skf-update-skill": ("metadata-lists.json", lists)}
    entry = {"export_name": "a", "signature_source": "T2", "extraction_method": "qmd"}
    stats_helper = (SCRIPTS / "skf-render-metadata-stats.py").as_posix()
    calls = [(path, command) for path, _line_, command, whole in _every_command()
             if whole and "uv run {renderMetadataStatsHelper}" in command and " -o " in command]
    assert [path.split("/")[0] for path, _command in calls] == ["skf-create-skill"] + ["skf-update-skill"] * 3
    for number, (path, command) in enumerate(calls):
        run_dir = tmp_path / f"run-{number}"
        run_dir.mkdir()
        lists_file, content = written[path.split("/")[0]]
        (run_dir / lists_file).write_text(json.dumps(content), encoding="utf-8")
        (run_dir / "provenance-map.json").write_text(json.dumps({"entries": [entry]}), encoding="utf-8")
        (run_dir / "SKILL.md").write_text("## Pattern Surface\n\n| Pattern | File |\n| --- | --- |\n| a | a.py |\n",
                                          encoding="utf-8")
        folder = run_dir.as_posix()
        for placeholder, value in {
                "uv run {renderMetadataStatsHelper}": f'{PYTHON} "{stats_helper}"', "{N}": "1", "{M}": "0",
                "{extraction_inventory}": f"{folder}/inventory.json", "{stats_json}": f"{folder}/stats.json",
                "{run_dir}": folder, "{forge_version}": folder, "<staging-skill-dir>": folder,
                "{skill_package}": folder}.items():
            command = command.replace(placeholder, value)
        [payload] = re.findall(r"^\s*echo '([^'\n]*)'", command, re.M)
        counts = {} if "--shape docs-only" in command else {"exports_public_api": 1, "exports_internal": 0}
        assert json.loads(payload) == counts, (path, payload)
        done = _in_shell(shell, command, tmp_path / "work")
        assert done.returncode == 0, (path, command, done.stdout, done.stderr)
        stats = json.loads((run_dir / "stats.json").read_text(encoding="utf-8"))["stats"]
        assert (stats["scripts_count"], stats["assets_count"]) == (1, 2), (path, command)


@POSIX
@pytest.mark.parametrize("shell", SHELLS)
@pytest.mark.parametrize(("path", "needle", "placeholder"), [
    ("skf-audit-skill/references/init.md", "--version '", "{active_version}"),
    ("skf-export-skill/references/load-skill.md", "{findTestReportHelper} find ", "{resolved_version}")])
def test_a_version_resolve_checked_reaches_its_helper_as_one_word(tmp_path, shell, path, needle, placeholder):
    """`resolve` takes a version with a brace or a `*`, which bash reads outside quotes."""
    (tmp_path / "1.0.0-rc.1").touch()
    for version in ("1.0.0-rc.{1,2}", "1.0.0-rc.*"):
        command = re.sub(r"uv run \{\w+\}", "", _line(path, needle)).replace(placeholder, version)
        done = _in_shell(shell, "printf '%s\\n' " + re.sub(r"[\[\]](?=--|$)", "", command), tmp_path)
        assert version in done.stdout.replace("--version=", "").splitlines(), done.stdout


def _block_call(path: str, needle: str) -> str:
    """The one `uv run` call of a step file's shell blocks that holds `needle`, whose `\n` is the end of the call, its
    continuation lines joined."""
    calls = [line.strip() for block in FENCE_RE.finditer(_read(path))
             for line in re.sub(r"\s*\\\n\s*", " ", block.group(3)).splitlines() if needle in f"{line}\n"]
    assert len(calls) == 1, (path, needle, calls)
    return calls[0]


@POSIX
@pytest.mark.parametrize("shell", SHELLS)
@pytest.mark.parametrize(("name", "folder", "stated"), [
    ("demo", "1.0.0", "1.0.0"), ("demo", "1.0.0", "1.0.0+build.5"), ("demo", "1.0.0", "2.0.0"),
    ("demo", "1.0.0", f"1.0.0'{SUBSTITUTED}"), ("-demo", "1.0.0", "1.0.0"), ("demo", "-rc1", "-rc1"), ("-demo", "-rc1", "1.0.0")],
    ids=["the-folder", "build-metadata", "another", "shell-text", "dash-name", "dash-folder", "both"])
def test_export_records_the_version_its_package_states(tmp_path, shell, name, folder, stated):
    """Export Skill's calls for one skill, as typed: `resolve`, the test report, the gotchas, the managed section, with
    `--version` the `active` link, and `set`. The manifest records the `version` of the package's metadata.json as it
    stands there, which no command holds, and the next `resolve` finds the folder by the `active` link when that version
    names none. A skill and a version folder whose names start with a dash go through them all. The folder `-rc1` is
    exported by `--version`: `active` names another one before."""
    asked = folder != "1.0.0"
    package = tmp_path / "skills" / name / folder / name
    package.mkdir(parents=True)
    (package / "SKILL.md").write_text("---\nname: demo\ndescription: Runs.\n---\n# demo\n", encoding="utf-8")
    (package / "metadata.json").write_text(json.dumps({"name": name, "version": stated, "generated_by": "create-skill",
                                                       "skill_type": "single"}), encoding="utf-8")
    link = tmp_path / "skills" / name / "active"
    link.symlink_to("0.9.0" if asked else folder, target_is_directory=True)
    draft = tmp_path / "stage" / "drafts" / name / "context-snippet.md"
    draft.parent.mkdir(parents=True)
    draft.write_text(f"[{name} v1.0.0]|root: .claude/skills/{name}/\n|IMPORTANT: {name} v1.0.0: read SKILL.md first.\n",
                     encoding="utf-8")
    judged = tmp_path / "stage" / "gotchas" / f"{name}.json"
    judged.parent.mkdir()
    judged.write_text('{"backed": [], "new_gotchas": ["call it first"]}', encoding="utf-8")
    values = {"{skillInventoryHelper}": "skf-skill-inventory.py", "{manifestOpsHelper}": "skf-manifest-ops.py",
              "{rebuildManagedSectionsHelper}": "skf-rebuild-managed-sections.py",
              "{findTestReportHelper}": "skf-find-test-report.py", "{atomicWriteHelper}": "skf-atomic-write.py"}
    values = {f"uv run {helper}": f'{PYTHON} "{(SCRIPTS / script).as_posix()}"' for helper, script in values.items()}
    values |= {"{skills_output_folder}": (tmp_path / "skills").as_posix(), "{skill-name}": name, "{requested_version}": folder,
               "{forge_data_folder}": (tmp_path / "forge").as_posix(), "{ides_written}": "claude-code,cursor",
               "{context_path}": (tmp_path / "CLAUDE.md").as_posix(), "{target_skill_root}": ".claude/skills/",
               "{export_stage_dir}": (tmp_path / "stage").as_posix(), "{context_file}": "CLAUDE.md",
               "{target_paths}": f'"{(tmp_path / "CLAUDE.md").as_posix()}"', "{orphan_mode}": "keep"}

    def typed(path: str, needle: str) -> dict:
        left_out = "skill-root-override|test-report" + ("" if asked else "|version")
        command = re.sub(rf" \[--(?:{left_out})\b[^\]]*\]", "", _block_call(path, needle))
        for placeholder, value in values.items():
            command = command.replace(placeholder, value)
        done = _in_shell(shell, re.sub(r"\[(--(?:ides|version)[= ][^\]]*)\]", r"\1", command), tmp_path / "work")
        assert done.returncode == 0, (command, done.stdout, done.stderr)
        return json.loads(done.stdout)

    load, update = (f"skf-export-skill/references/{step}.md" for step in ("load-skill", "update-context"))
    resolved = typed(load, "{skillInventoryHelper} resolve ")["resolve"]
    assert resolved["chosen_version"] == folder
    values |= {"{batch_includes}": f"{name}@{folder}", "{resolved_skill_package}": resolved["skill_package"],
               "{resolved_version}": folder}
    assert typed(load, "{findTestReportHelper} find ")["status"] == "not-found"
    assert typed(NAMED[-1], " gotchas prior ")["is_first_export"] is True
    assert typed(NAMED[-1], " gotchas resolve ")["line"] == "call it first"
    assert "comma-joined `{skill-name}@{resolved_version}` of every skill in `skill_batch`" in _read(update)
    body = Path(typed(update, "{rebuildManagedSectionsHelper} assemble ")["content_file"]).read_text(encoding="utf-8")
    assert f"[{name} v1.0.0]" in body
    if asked:
        typed(update, "{atomicWriteHelper} flip-link ")
        assert os.readlink(link) == folder
    typed(update, "{manifestOpsHelper} ")
    entry = json.loads((tmp_path / "skills" / ".export-manifest.json").read_text(encoding="utf-8"))["exports"][name]
    assert (entry["active_version"], list(entry["versions"])) == (stated, [stated])
    assert entry["versions"][stated]["ides"] == ["claude-code", "cursor"]
    asked = False
    after = typed(load, "{skillInventoryHelper} resolve ")["resolve"]
    assert after["chosen_version"] == folder
    lags = {"1.0.0": "manifest-lags-link", "1.0.0+build.5": "manifest-lags-link", "2.0.0": "manifest-lags-link"}
    assert after["reason"] == {**lags, folder: "manifest-and-link"}.get(stated, "link"), "one no folder can have is not used"


@POSIX
@pytest.mark.parametrize("shell", SHELLS)
def test_a_version_that_starts_with_a_dash_is_the_one_drop_names(tmp_path, shell):
    """Drop Skill's `set` and `deprecate`, as typed: of two versions, the one named is kept, then marked, alone. With no
    version, `deprecate` marks each one of the skill it names, here one whose own name starts with a dash."""
    path, manifest = "skf-drop-skill/references/execute.md", tmp_path / "skills" / ".export-manifest.json"
    manifest.parent.mkdir()
    versions = {name: {"ides": [], "last_exported": "2026-01-01", "status": "active"} for name in ("1.0.0", "-2.0.0")}
    manifest.write_text(json.dumps({"schema_version": "2", "exports": {
        name: {"active_version": "1.0.0", "versions": versions} for name in ("demo", "-demo")}}), encoding="utf-8")
    values = {"uv run {manifestOpsHelper}": f'{PYTHON} "{(SCRIPTS / "skf-manifest-ops.py").as_posix()}"',
              "{skills_output_folder}": manifest.parent.as_posix(), "{keep_version}": "-2.0.0",
              "{each version in target_versions, each in single quotes, space-separated}": "'-2.0.0'"}

    def typed(needle: str, skill: str = "demo") -> dict:
        command = _block_call(path, needle)
        for name, value in (values | {"{target_skill}": skill}).items():
            command = command.replace(name, value)
        done = _in_shell(shell, command, tmp_path / "work")
        assert done.returncode == 0, (command, done.stdout, done.stderr)
        return json.loads(manifest.read_text(encoding="utf-8"))["exports"]

    def deprecated(entry: dict) -> list[str]:
        return [name for name, version in entry["versions"].items() if version["status"] == "deprecated"]

    assert typed("{manifestOpsHelper} \"{skills_output_folder}\" set ")["demo"]["active_version"] == "-2.0.0"
    after = typed("{each version in target_versions")
    assert (deprecated(after["demo"]), deprecated(after["-demo"])) == (["-2.0.0"], [])
    after = typed("deprecate -- '{target_skill}'\n", "-demo")
    assert (deprecated(after["demo"]), deprecated(after["-demo"])) == (["-2.0.0"], ["1.0.0", "-2.0.0"])


@POSIX
@pytest.mark.parametrize("shell", SHELLS)
@pytest.mark.parametrize("name", ["demo", "-demo"])
@pytest.mark.parametrize("mode", ["deprecate", "purge"])
def test_a_whole_skill_whose_name_starts_with_a_dash_is_dropped(tmp_path, shell, name, mode):
    """Drop Skill's calls for one skill, as typed: the roster, the purge check, the manifest, the context file, the check
    of what the drop left and the report. A name with a dash goes through each of them as another does."""
    skills, claude, forge = tmp_path / "skills", tmp_path / "CLAUDE.md", tmp_path / "forge"
    exports, rows = {}, []
    for skill in (name, "other"):
        package = skills / skill / "1.0.0" / skill
        package.mkdir(parents=True)
        (package / "SKILL.md").write_text("# it\n", encoding="utf-8")
        (package / "metadata.json").write_text(json.dumps({"name": skill, "version": "1.0.0", "generated_by": "create-skill"}),
                                               encoding="utf-8")
        rows.append(f"[{skill} v1.0.0]|root: .claude/skills/{skill}/")
        (package / "context-snippet.md").write_text(rows[-1] + "\n", encoding="utf-8")
        exports[skill] = {"active_version": "1.0.0", "versions": {
            "1.0.0": {"ides": ["claude-code"], "last_exported": "2026-01-01", "status": "active"}}}
    manifest = skills / ".export-manifest.json"
    manifest.write_text(json.dumps({"schema_version": "2", "exports": exports}), encoding="utf-8")
    body = "\n|\n".join(["[SKF Skills]|2 skills|0 stack", *(f"|{row}" for row in rows)])
    claude.write_text(f"<!-- SKF:BEGIN updated:2026-01-01 -->\n{body}\n<!-- SKF:END -->\n", encoding="utf-8")
    helpers = {"{dropRosterHelper}": SKILLS / "skf-drop-skill" / "scripts" / "drop-roster.py",
               "{skillInventoryHelper}": SCRIPTS / "skf-skill-inventory.py", "{manifestOpsHelper}": SCRIPTS / "skf-manifest-ops.py",
               "{rebuildManagedSectionsHelper}": SCRIPTS / "skf-rebuild-managed-sections.py"}
    values = {f"uv run {helper}": f'{PYTHON} "{script.as_posix()}"' for helper, script in helpers.items()}
    values |= {"{skills_output_folder}": skills.as_posix(), "{forge_data_folder}": forge.as_posix(), "{skill_name}": name,
               "{target_skill}": name, "{project-root}": tmp_path.as_posix(), "{ides}": "claude-code", "{drop_mode}": mode,
               "{each file in context_files_updated, quoted}": f'"{claude.as_posix()}"'}

    def typed(step: str, needle: str) -> dict:
        command = _block_call(f"skf-drop-skill/references/{step}.md", needle)
        command = re.sub(r" \[--(?:purge-version|version|skill-root-override)\b[^\]]*\]", "", command)
        command = re.sub(r"\[(--skill=[^\]]*)\]", r"\1", command)
        for placeholder, value in values.items():
            command = command.replace(placeholder, value)
        done = _in_shell(shell, command, tmp_path / "work")
        assert done.returncode == 0, (command, done.stdout, done.stderr)
        return json.loads(done.stdout)

    [entry] = typed("select", "{dropRosterHelper} skills ")["skills"]
    assert (entry["name"], entry["in_manifest"]) == (name, True)
    check = typed("select", " --purge-check")["purge_check"]
    assert (check["verdict"], check["affected_directories"]) == ("ok", [str(skills / name)])
    typed("execute", "deprecate -- '{target_skill}'\n" if mode == "deprecate" else "{manifestOpsHelper} \"{skills_output_folder}\" remove ")
    left = json.loads(manifest.read_text(encoding="utf-8"))["exports"]
    assert (left.get(name) and left[name]["versions"]["1.0.0"]["status"]) == ("deprecated" if mode == "deprecate" else None)
    assert left["other"]["versions"]["1.0.0"]["status"] == "active"
    assert typed("execute", "{rebuildManagedSectionsHelper} rebuild ")["updated"] == [str(claude)]
    assert re.findall(r"^\|\[(\S+) v", claude.read_text(encoding="utf-8"), re.M) == ["other"]
    assert typed("execute", "{dropRosterHelper} verify ")["failures"] == []
    if mode == "deprecate":
        [entry] = typed("report", "{dropRosterHelper} skills ")["skills"]
        assert [row["status"] for row in entry["versions"]] == ["deprecated"]


# Each call of a workflow that reads metadata.json, the provenance map or the brief before the run goes on, with the
# bracketed options it keeps and the exit code an unusual value leaves it.
READERS = [
    ("skf-test-skill/references/init.md", "{sourceRootHelper} resolve --metadata", False),
    ("skf-test-skill/references/init.md", "{checkWorkspaceDriftHelper} ", False),
    ("skf-audit-skill/references/init.md", "{loadProvenanceHelper} baseline ", False),
    ("skf-audit-skill/references/init.md", "{loadProvenanceHelper} normalize ", False),
    ("skf-audit-skill/references/init.md", "{checkWorkspaceDriftHelper} upstream ", True),
    ("skf-update-skill/references/load-baseline.md", "{loadProvenanceHelper} normalize ", False),
    ("skf-update-skill/references/load-baseline.md", "{sourceTreeHelper} open ", False),
    ("skf-update-skill/references/load-baseline.md", "{skillInventoryHelper} version order ", False),
    ("skf-update-skill/references/gap-driven.md", "{checkWorkspaceDriftHelper} ", False),
    ("skf-create-skill/references/load-brief.md", "{validateBriefSchemaHelper} ", False),
    ("skf-create-skill/references/remote-source-access.md", "{sourceTreeHelper} resolve ", False),
]
HELPERS = {"sourceRootHelper": "skf-source-root.py", "checkWorkspaceDriftHelper": "skf-check-workspace-drift.py",
           "loadProvenanceHelper": "skf-load-provenance.py", "sourceTreeHelper": "skf-source-tree.py",
           "skillInventoryHelper": "skf-skill-inventory.py", "validateBriefSchemaHelper": "skf-validate-brief-schema.py"}


@POSIX
@pytest.mark.parametrize("shell", SHELLS)
@pytest.mark.parametrize("ref", ["v1.0.0", "the user's local copy, $HOME"], ids=["a-tag", "prose"])
def test_a_stored_value_with_a_quote_stops_no_workflow(tmp_path, shell, ref):
    """Test, Audit, Update and Create Skill each go on over a skill of a local source whose recorded ref is prose with
    an apostrophe: every reader exits 0, as with a tag. The brief ends in the `---` SKF 1.x wrote."""
    source = tmp_path / "source"
    source.mkdir()
    (source / "a.py").write_bytes(b"x = 1\n")
    _git(source, "init", "-q")
    _git(source, "add", "-A")
    _git(source, "commit", "-qm", "one")
    head = _git(source, "rev-parse", "HEAD").strip()
    package = tmp_path / "skills" / "demo" / "1.0.0" / "demo"
    package.mkdir(parents=True)
    stored = {"version": "1.0.0", "source_ref": ref, "source_commit": head, "source_root": source.as_posix(),
              "source_repo": source.as_posix()}
    (package / "metadata.json").write_text(json.dumps({"name": "demo", "generated_by": "create-skill", **stored}),
                                           encoding="utf-8")
    provenance, brief = tmp_path / "provenance-map.json", tmp_path / "skill-brief.yaml"
    provenance.write_text(json.dumps({"skill_name": "demo", "entries": [], "last_update": "2026-01-01T00:00:00Z",
                                      **stored}), encoding="utf-8")
    fields = {"name": "demo", "version": "1.0.0", "source_repo": source.as_posix(), "language": "python",
              "description": "Runs.", "forge_tier": "Quick", "created": "2026-01-01", "created_by": "me",
              "target_ref": ref, "scope": {"type": "full-library", "include": ["**"], "exclude": [], "notes": ""}}
    brief.write_text(f"---\n{yaml.safe_dump(fields)}---\n", encoding="utf-8")
    values = {"resolved_skill_package": package, "skill_package": package, "tree": source, "source_root": source,
              "source_path": source, "source_repo": source, "brief.source_repo": source, "provenanceMap": provenance,
              "provenance_map_path": provenance, "brief_path": brief, "forge_data_folder": tmp_path / "forge",
              "skill_name": "demo", "current_tier": "Forge", "project-root": tmp_path, "run_dir": tmp_path,
              "source_version": "1.1.0", "tree_timeout": "60", "resolve_timeout": "60"}
    for path, needle, keep in READERS:
        command = re.sub(r"\[(--[^\]]*)\]", r"\1" if keep else "", _block_call(path, needle))
        for name, script in HELPERS.items():
            command = command.replace(f"uv run {{{name}}}", f'{PYTHON} "{(SCRIPTS / script).as_posix()}"')
        command = re.sub(r"\{([\w.-]+)\}", lambda m: values[m.group(1)].as_posix()
                         if isinstance(values[m.group(1)], Path) else values[m.group(1)], command)
        done = _in_shell(shell, command, tmp_path / "work")
        assert done.returncode == 0, (path, command, done.stdout, done.stderr)
        assert f"local copy, {os.environ['HOME']}" not in done.stdout + done.stderr, (path, command)


def test_a_value_that_starts_with_a_dash_is_no_option():
    """`--ref='-rf'` is the ref `-rf`, where `--ref '-rf'` is a usage error, or an option of its own. `--help` last
    has the helper read each option before it and stop there. `-rf@1.0.0` has the form `--include` asks for."""
    calls = _helper_options()
    assert len(calls) > 20 and ("skf-github-fetch.py", "") in calls, sorted(calls)

    def run(call: tuple[str, str], given: list[str]) -> subprocess.CompletedProcess:
        script, sub = call
        [path] = SKILLS.rglob(script)
        return subprocess.run([sys.executable, str(path), *([sub] if sub else []), *given, "--help"],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
                              stdin=subprocess.DEVNULL, env={**os.environ, "NO_COLOR": "1"})

    with ThreadPoolExecutor(4) as pool:
        joined = pool.map(lambda c: run(c[0], [f"{option}=-rf@1.0.0" for option in sorted(c[1])]), calls.items())
        apart = pool.map(lambda c: run(c[0], [word for option in sorted(c[1]) for word in (option, "-rf@1.0.0")]),
                         calls.items())
        for call, good, bad in zip(calls, joined, apart):
            assert good.returncode == 0 and "usage:" in good.stdout, (call, good.stderr)
            assert bad.returncode == 2 and "expected one argument" in bad.stderr, (call, bad.stderr)


# --------------------------------------------------------------------------
# A path the repository picked, read from a file
# --------------------------------------------------------------------------

# How a command takes such a path from a file: `"$(cat "<file>")"`, an option of a helper, a tool's stdin.
FROM_FILE_RE = re.compile(r'\$\(cat "([^"\n]+)"\)|--(?:patterns|exclude|entries)-file "([^"\n]+)"|'
                          r'sparse-checkout (?:add|set) --stdin < "([^"\n]+)"|^tr \S+ \S+ < "([^"\n]+)"', re.M)
# The files that hold another text of the run: a warning or a reason.
OTHER_TEXTS_RE = re.compile(r"warning\.txt$|unavailable\.txt$|version-kept\.txt$|not-run\.txt$")
PATH_TEXT = "-it's $HOME/`x \"two  words\"\\n"


def _path_files() -> list[tuple[str, int, str, bool, str]]:
    """(file, line, command, whole, the file it reads) of each command that takes a path from a file."""
    return [(path, line, command, whole, named) for path, line, command, whole in _every_command()
            for m in FROM_FILE_RE.finditer(command) for named in [next(filter(None, m.groups()))]
            if not OTHER_TEXTS_RE.search(named)]


def test_the_listed_names_of_paths_stand_in_no_command():
    held = [(path, line, value) for path, line, command, _whole in _every_command() for value in PATH_VALUES
            if value in command]
    assert held == [], "write it to a file with a file write, and have the command read that file"


def test_the_file_a_command_reads_a_path_from_is_written_by_a_helper_or_a_file_write():
    """The step names the file where it says to write it, or a command of the step prints it there."""
    read = _path_files()
    assert len({(path, named) for path, _line_, _command, _whole, named in read}) > 25, read
    for path, line, _command, _whole, named in read:
        text = _read(path)
        by_command = re.search(rf'(?:> |--fetch-list |--files-to |-o ){re.escape(chr(34) + named + chr(34))}', text)
        name = named.rsplit("/", 1)[-1]
        by_step = any("file write" in text[max(0, m.start() - 400):m.end() + 400]
                      for m in re.finditer(re.escape(name), text))
        assert by_command or by_step, (path, line, named)


@POSIX
@pytest.mark.parametrize("shell", SHELLS)
def test_a_path_reaches_its_tool_as_the_file_holds_it(tmp_path, shell):
    """Each `"$(cat "<file>")"` and each file on stdin, typed as it is: the tool gets the path the file holds, byte
    for byte."""
    tools = tmp_path / "bin"
    tools.mkdir()
    for name in ("cat", "mkdir"):
        (tools / name).symlink_to(shutil.which(name))
    for name in ("uv", "git", "ccc", "qmd"):
        (tools / name).write_text('#!/bin/sh\n{ printf \'%s\\036\' "$@"; cat; } >> "$ARGV_LOG"\n', encoding="utf-8")
        (tools / name).chmod(0o755)
    log, checked = tmp_path / "argv.log", 0
    for path, line, command, whole, named in _path_files():
        if f'cat "{named}"' not in command and "--stdin < " not in command:
            continue  # a helper reads the file itself: its own tests
        text, _texts = _filled(command if whole else f"uv {command}", redirects=True)
        work = tmp_path / f"work-{checked}"
        work.mkdir()
        file, *folders = [PLACEHOLDER_RE.sub(lambda _m: FOLDER, name)
                          for name in [named, *re.findall(r'(?:^|\s)cd "([^"\n]+)"', command)]]
        for target in [work / folder / file for folder in folders] or [work / file]:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(f"{PATH_TEXT}\n", encoding="utf-8")
        log.write_bytes(b"")
        subprocess.run([shutil.which(shell), "-c", text], cwd=work, capture_output=True, timeout=60,
                       stdin=subprocess.DEVNULL, env={"PATH": tools.as_posix(), "ARGV_LOG": log.as_posix(),
                                                      "HOME": "/elsewhere"})
        assert PATH_TEXT in log.read_text(encoding="utf-8"), f"{path}:{line}\n{text}"
        checked += 1
    assert checked > 15, checked


# --------------------------------------------------------------------------
# Every heredoc: no text in it can be the line that ends it
# --------------------------------------------------------------------------

HEREDOC_RE = re.compile(r"(?<!<)<<-?\s*'(\w+)'[^\n]*\n(.*?)^[ \t]*\1[ \t]*$", re.M | re.S)
# The line a skill's emitter printed: JSON on one line, after its own `SKF_..._RESULT_JSON: ` prefix.
ENVELOPE_LINE_RE = re.compile(r"<the (?:SKF_\w+_RESULT_JSON line \w+|envelope line the workflow) printed>")
ONE_LINE_RE = re.compile(r"<[^\n]*(?:\bJSON (?:object|array)\b[^\n]*|, on one line)>")
JSON_STRING_RE = re.compile(r'"(?:[^"\\\n]|\\.)*"')
BARE_VALUE_RE = re.compile(r"<[^<>]*>|\{[A-Za-z][^{}\n:]*\}|\.\.\.")
# The placeholders a JSON body holds outside a string, a string inside one read as "": each stands for a value that
# is JSON itself (a number, true, null, a list of quoted names). A new one is looked at, then listed here.
JSON_VALUES = frozenset({
    "...", "<N>", "<T>", "<bool>", "<ratio>", "<true|false>", "<name>", "<private>", "<its private flag>",
    "<manifest.name>", "<manifest.private>", "<manifest_rekeyed>", "<member names>", "<module names, or nothing>",
    "<module_count from step 2 \u00a74.3>", "<its value as JSON>", '<"" or null>',
    '<"" when {auto_mode} is true, else null>',
    "<true when neither {headless_mode} nor {auto_mode} is true, else false>",
    "<the --exports names as a JSON list, or null>", "<context_files_updated as a JSON array>",
    "<context_files_updated>", "<context_files_failed>", "<forge_left_in_place, or null>",
    "<affected_versions as a JSON array>", "<each rescope's amendment object>",
    "<total_export_changes, or the map's number as said above>", "<the files written>", "<the staged files_written>",
    "<each artifact write.md wrote and verified: SKILL.md, references (when this run wrote, added or removed a "
    "references/*.md file, as the files on disk show), metadata.json, provenance-map.json, evidence-report.md, "
    "context-snippet.md, active-symlink>",
    "<what stands: none after a rollback; the artifacts write.md and this step wrote when the helper kept a live "
    "version>",
    "<what stands: none after a rollback; the artifacts this step wrote when the helper kept a live version>",
    "{allow_degraded}", "{allow_workspace_drift}", "{degraded_mode}", "{detect_only_mode}", "{detected_languages}",
    "{dry_run_mode}", "{exports_documented}", "{headless_mode}", "{language_resolution}", "{observed_prefixes}",
    "{quality_score}", "{repo_shape}", "{result_contract}", "{source_moved}", "{test_results}", "{tree_timeout}",
    "{validation_issues}", "{zero_exports_rescue}",
})


def _json_problem(body: str) -> str | None:
    """Why `body` is no JSON once each placeholder is a value: a string with a raw line break, a line of plain text,
    or a placeholder outside a string that JSON_VALUES does not list."""
    plain = JSON_STRING_RE.sub('""', body)
    unknown = sorted(set(BARE_VALUE_RE.findall(plain)) - JSON_VALUES)
    if unknown:
        return f"outside a string, a value that JSON_VALUES does not list: {unknown}"
    try:
        json.loads(BARE_VALUE_RE.sub("0", plain))
    except ValueError as exc:
        return f"no JSON: {exc}"
    return None


def _heredocs(text: str) -> tuple[int, list[str]]:
    """How many heredocs `text` holds, and the problem of each whose text could end it."""
    text = re.sub(r"`<<'\w+'`", "", text)  # a marker that a sentence names
    problems = [f"write the marker as <<'WORD': {m.group(0)}" for m in re.finditer(r"<<[^\n]*", text)
                if not re.match(r"<<-?\s*'\w+'(?![\w'\"\\$])", m.group(0))]
    found = list(HEREDOC_RE.finditer(text))
    if not problems and len(found) != text.count("<<"):
        problems.append("a heredoc with no line that ends it")
    for m in found:
        body = m.group(2).strip()
        if "\n" not in body and (ENVELOPE_LINE_RE.fullmatch(body) or ONE_LINE_RE.fullmatch(body)):
            continue
        problem = _json_problem(body)
        if problem:
            problems.append(f"{problem}: {body}")
    return len(found), problems


def test_no_heredoc_can_be_ended_by_its_text():
    """A line of the text that equals the marker ends a heredoc, and the shell reads what follows. JSON holds no raw
    line break in a string and an envelope is one line; any other text goes to a file with a file write, or, for a
    halt's message or an invocation's arguments, on one line."""
    counts, problems = [], []
    for path in sorted(SKILLS.rglob("*.md")):
        count, found = _heredocs(path.read_text(encoding="utf-8"))
        counts.append(count)
        problems += [(path.relative_to(SKILLS).as_posix(), problem) for problem in found]
    assert problems == [] and sum(counts) > 100, (sum(counts), problems)


@pytest.mark.parametrize(("opener", "body", "problem"), [
    ("<<'NOTE'", '{"a": "x", "b": [<N>, ...], "c": <"y" or null>}', None),
    ("<<'NOTE'", "<the message, on one line>", None),
    ("<<\\NOTE", '{"a": "x"}', "write the marker"),
    ("<<NOTE", '{"a": "x"}', "write the marker"),
    ('<<"NOTE"', '{"a": "x"}', "write the marker"),
    ("<<N'OTE'", '{"a": "x"}', "write the marker"),
    ("<<'NO'TE", '{"a": "x"}', "write the marker"),
    ("<<'NOTE'", "<the note, as the helper printed it>", "does not list"),
    ("<<'NOTE'", "[\n<the notes, one per line, as the helper printed them>\n]", "does not list"),
    ("<<'NOTE'", '{"a": "x"\nany line\n}', "no JSON"),
    ("<<'NOTE'", '{"a": "one\ntwo"}', "no JSON"),
    ("<<'NOTE'", "one line\nand another", "no JSON"),
    ("<<'OTHER'", '{"a": "x"}', "no line that ends it"),
])
def test_the_heredoc_reader_sees_every_form(opener, body, problem):
    """A marker in any other quotes, or in none, and a body that only starts and ends as JSON does are each a
    problem."""
    _count, problems = _heredocs(f"Run:\n\n```bash\ntool record {opener}\n{body}\nNOTE\n```\n")
    assert problems == [] if problem is None else len(problems) == 1 and problem in problems[0], problems


@pytest.mark.parametrize("path", ["skf-create-skill/references/extract.md", "skf-create-skill/references/fetch-docs.md"])
def test_a_json_heredoc_that_holds_source_text_says_how_to_write_a_line_break(path):
    """A signature of several lines and an example of a docs page go into a JSON string: its line breaks are
    written `\\n`."""
    text = _read(path)
    before = text[:re.search(r"<<'SKF_(?:INVENTORY|T3)'\n\[", text).start()]
    assert re.search(r"In the JSON, write each line break of [^.]+ as `\\n`, so its lines stay inside the string and none "
                     r"can end the heredoc", before[-6000:]), path


@pytest.mark.parametrize("path", [
    "skf-audit-skill/SKILL.md", "skf-campaign/references/campaign-contracts.md", "skf-init-forge/SKILL.md",
    "skf-init-forge/references/halt-contract.md", "skf-rename-skill/references/execute.md",
    "skf-rename-skill/references/select.md", "skf-test-skill/SKILL.md", "skf-test-skill/references/init.md",
    "skf-brief-skill/references/preflight.md",
    "bmod-skf/scripts/shared/references/headless-gate-convention.md"])
def test_a_one_line_heredoc_says_how_to_make_the_line(path):
    text = _read(path)
    assert re.search(r"<[^\n]*, on one line>\n", text)
    assert re.search(r"each line break(?: in (?:it|them))?(?: is)? a space", text), path


# Each command that reads a text, and the file the step writes the text to.
RAW_TEXT_CALLS = [
    ("gather-intent.md", "uv run {resolvePackageHelper} parse-target --local-first", "target"),
    ("gather-intent.md", "uv run {checkUrlsHelper} --timeout 5 --urls-file", "urls"),
    ("gather-intent.md", 'uv run {briefDraftsHelper} find --forge-data "{forge_data_folder}"', "draft-target"),
    ("gather-intent.md", 'uv run {briefDraftsHelper} briefs --forge-data "{forge_data_folder}"', "draft-target"),
    ("headless-args.md", "uv run {checkUrlsHelper} --timeout 5 --urls-file", "urls"),
    ("scope-definition.md", "uv run {checkUrlsHelper} --timeout 5 --urls-file", "urls"),
    ("portfolio-similarity-check.md", "uv run {qmdPortfolioSimilarityHelper} similar --name '{name}'", "intent"),
]
TEXT = f"it's {SUBSTITUTED}\nand \"a second line\"\nthe end"


def _typed(shell: str, command: str, folder: Path) -> str:
    """`command` typed into `shell`: what the stub that stands for every helper got, its arguments and its stdin."""
    shutil.rmtree(folder, ignore_errors=True)
    (folder / "bin").mkdir(parents=True)
    stub = folder / "bin" / "uv"
    stub.write_text(f"""#!/bin/sh\n{{ printf '%s\\036' "$@"; "{shutil.which('cat')}"; }} >> "$ARGV_LOG"\n""",
                    encoding="utf-8")
    stub.chmod(0o755)
    env = {**os.environ, "PATH": f"{folder / 'bin'}{os.pathsep}{os.environ['PATH']}",
           "ARGV_LOG": str(folder / "argv.log")}
    (folder / "argv.log").write_bytes(b"")
    subprocess.run([shell, "-c", command], cwd=folder, capture_output=True, timeout=60, env=env,
                   stdin=subprocess.DEVNULL)
    return (folder / "argv.log").read_text(encoding="utf-8")


@POSIX
@pytest.mark.parametrize("shell", SHELLS)
@pytest.mark.parametrize(("name", "needle", "stem"), RAW_TEXT_CALLS,
                         ids=[f"{call[0].removesuffix('.md')}-{call[2]}-{n}" for n, call in enumerate(RAW_TEXT_CALLS)])
def test_text_a_brief_run_was_given_reaches_its_helper_through_a_file(tmp_path, shell, name, needle, stem):
    """Brief Skill's target, URLs and intent: the step writes the text to a file, and the command names the file."""
    path = f"skf-brief-skill/references/{name}"
    command = _line(path, needle)
    assert command.count(f'"{{run_dir}}/{stem}.txt"') == 1, command
    text = _read(path)
    before = text[:text.index(command)].rsplit("```bash", 1)[0]
    assert f"`{{run_dir}}/{stem}.txt`" in before, "the step writes the file before it runs the command"
    assert "with a file write, never `echo` or a heredoc" in text
    given = tmp_path / "run" / f"{stem}.txt"
    given.parent.mkdir()
    given.write_text(TEXT, encoding="utf-8")
    got = _typed(shell, PLACEHOLDER_RE.sub("x", command.replace("{run_dir}", given.parent.as_posix())), tmp_path / "work")
    assert given.as_posix() in got or got.endswith(TEXT), got


def _one_line_heredocs() -> list[tuple[str, str]]:
    """(file, block) of each shell block whose heredoc holds a line of text."""
    return [(path.relative_to(SKILLS).as_posix(), textwrap.dedent(m.group(3))) for path in sorted(SKILLS.rglob("*.md"))
            for m in FENCE_RE.finditer(path.read_text(encoding="utf-8")) if ", on one line>\n" in m.group(3)]


@POSIX
@pytest.mark.parametrize("shell", SHELLS)
def test_a_line_of_text_in_a_heredoc_reaches_its_helper_whole(tmp_path, shell):
    """A halt's message and an invocation's arguments go into a heredoc on one line where the step writes no file for
    them: no part of the line can be the marker's own line."""
    blocks = _one_line_heredocs()
    assert len(blocks) == 10, [path for path, _block in blocks]
    for path, block in blocks:
        marker = re.search(r"<<'(\w+)'", block).group(1)
        function = re.match(r"(\w+)\(\) \{", block)
        text = f"{TEXT} {marker}".replace("\n", " ")
        command = re.sub(r"^<[^\n]*, on one line>$", lambda _m: "\0", block, flags=re.M)
        command = PLACEHOLDER_RE.sub("x", command).replace("\0", text)
        got = _typed(shell, command + (f"\n{function.group(1)}\n" if function else ""), tmp_path / "work")
        assert text in got, (path, got)
