"""The v7 end-to-end test runs on the BMAD releases and with the skills CLI that users get.

test/e2e/v7_e2e.py takes them from the sources of truth: the skills CLI from SKILLS_CLI (tools/cli/lib/skills-cli.js),
the release the install steps add from CORE_TOOLS_RELEASE (tools/cli/lib/v13-defaults.js), and the oldest release Skill
Forge accepts from required_skills (skills/bmod-skf/bmod.toml). .github/workflows/v7-e2e.yaml cannot read them, and
neither can the docs, so a move of one of the three fails here until the workflow's legs and the "Tested with" sentence
follow. The test suite does not run the end-to-end test, which needs the network. The tests here run its scenarios on a
stand-in for the skills CLI and BMAD, so a check that is taken out of a scenario, or a release it no longer uses, fails.
"""

import importlib.util
import itertools
import json
import re
import shlex
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[1]
WORKFLOW = REPO / ".github" / "workflows" / "v7-e2e.yaml"
RECORD = REPO / "skills" / "bmod-skf" / "bmod.toml"


def _load():
    spec = importlib.util.spec_from_file_location("v7_e2e", REPO / "test" / "e2e" / "v7_e2e.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


e2e = _load()


def _constant(file: str, name: str) -> str:
    text = (REPO / "tools" / "cli" / "lib" / file).read_text(encoding="utf-8")
    found = re.findall(rf"^const {name} = '([^']+)';$", text, re.M)
    assert len(found) == 1, (file, name, found)
    return found[0]


def _legs(job: dict) -> list[dict]:
    """The legs GitHub makes of a job's matrix. An `include` entry that changes a value of the matrix is a leg of its
    own. One that changes none is added to each leg it fits, so it adds no leg at all."""
    matrix = dict((job.get("strategy") or {}).get("matrix") or {})
    include = matrix.pop("include", [])
    assert "exclude" not in matrix, "teach _legs about exclude"
    legs = [dict(zip(matrix, values, strict=True)) for values in itertools.product(*matrix.values())]
    extra = []
    for entry in include:
        fits = [leg for leg in legs if all(leg[key] == entry[key] for key in matrix if key in entry)]
        for leg in fits:
            leg.update(entry)
        if not fits:
            extra.append(dict(entry))
    return legs + extra


def _fill(text: str, leg: dict) -> str:
    """`text` with the matrix values of a leg."""
    return re.sub(r"\$\{\{ matrix\.(\w+) \}\}", lambda match: leg[match.group(1)], text)


def _runs() -> list[dict]:
    """Each leg of the workflow that runs the end-to-end test: its OS, shell, command and the artifact's name."""
    found = []
    for name, job in yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"].items():
        steps = [step for step in job["steps"] if "v7_e2e.py" in step.get("run", "")]
        logs = [step["with"]["name"] for step in job["steps"] if "actions/upload-artifact" in step.get("uses", "")]
        assert len(steps) == len(logs) == 1, name
        # A leg that fails must fail the run, and must not stop the others.
        assert "continue-on-error" not in job and "continue-on-error" not in steps[0] and "if" not in steps[0], name
        assert "strategy" not in job or job["strategy"].get("fail-fast") is False, name
        for leg in _legs(job):
            found.append({
                "os": _fill(job["runs-on"], leg),
                "shell": steps[0].get("shell"),
                "args": shlex.split(_fill(steps[0]["run"], leg)),
                "logs": _fill(logs[0], leg),
            })
    return found


def test_the_legs_are_made_as_github_makes_them():
    def legs(**matrix):
        return _legs({"strategy": {"matrix": matrix}})

    assert _legs({}) == [{}]
    assert legs(os=["a"], bmad=["1", "2"]) == [{"os": "a", "bmad": "1"}, {"os": "a", "bmad": "2"}]
    # Another OS is another leg; a key the matrix does not have is not.
    other = {"os": "b", "bmad": "1"}
    assert legs(os=["a"], bmad=["1"], include=[other]) == [{"os": "a", "bmad": "1"}, other]
    assert legs(bmad=["1", "2"], include=[{"bmad": "2", "by": "x"}]) == [{"bmad": "1"}, {"bmad": "2", "by": "x"}]


def test_the_e2e_installs_what_users_are_told_to():
    record = tomllib.loads(RECORD.read_text(encoding="utf-8"))["bmod"]
    required = [entry for entry in record["required_skills"] if entry["skill"] == "bmad"]
    assert e2e.SKILLS_CLI == _constant("skills-cli.js", "SKILLS_CLI")
    assert e2e.CORE_TOOLS_RELEASE == _constant("v13-defaults.js", "CORE_TOOLS_RELEASE")
    assert [e2e.REQUIRED_BMAD] == [entry["version"] for entry in required]
    assert (e2e.BMAD_RELEASES[0], e2e.BMAD_RELEASES[-1]) == (e2e.REQUIRED_BMAD, e2e.CORE_TOOLS_RELEASE)
    # The record's source, at the tag: what commands() in tools/cli/lib/steps.js prints.
    assert f"github:{e2e.bmad_source('1.2.3')}" == f"{required[0]['source']}#v1.2.3"


def test_the_installers_skills_cli_is_known_for_each_release():
    """The skills CLI BMAD's installer bundles can change with each BMAD release, so a move of CORE_TOOLS_RELEASE fails
    here until its entry is added. The installer's package.json pins one version, never a range."""
    assert set(e2e.INSTALLER) == set(e2e.BMAD_RELEASES), "INSTALLER in test/e2e/v7_e2e.py has one entry for each release tested"
    for release, (cli, flags) in e2e.INSTALLER.items():
        assert re.fullmatch(r"skills@\d+\.\d+\.\d+", cli), release
        # It asks nothing, whatever else it passes.
        assert "-y" in flags, release


@pytest.mark.parametrize("by", e2e.CORE_TOOLS_BY)
def test_each_way_to_add_the_core_tools_runs_its_own_skills_cli(tmp_path, monkeypatch, by):
    cli, flags = (e2e.SKILLS_CLI, ("-y", "--copy")) if by == "skills-cli" else e2e.INSTALLER[e2e.CORE_TOOLS_RELEASE]
    monkeypatch.setattr(e2e, "tool", lambda name: name)
    ran = []

    def run(args, *, cwd, label, ok=(0,)):
        ran.append([str(arg) for arg in args])
        if label == "skills-add-core-tools":
            for name in ("bmad", "bmod-core-tools"):
                (cwd / e2e.SKILLS_DIR / name).mkdir(parents=True)
                (cwd / e2e.SKILLS_DIR / name / "SKILL.md").write_text("", encoding="utf-8")
            text = f"[bmod]\nversion = {json.dumps(e2e.CORE_TOOLS_RELEASE)}\nskills = [\"bmad\"]\n"
            (cwd / e2e.SKILLS_DIR / "bmod-core-tools" / "bmod.toml").write_text(text, encoding="utf-8")

    context = e2e.Context(tmp_path / "work", e2e.CORE_TOOLS_RELEASE, by)
    context.run = run
    project = tmp_path / "project"
    context.add_core_tools(project, context.bmad, "skills-add-core-tools")
    context.skills_add(project, "source", "skills-add-skf")
    added = ["--skill", "*", "-a", "claude-code"]
    assert ran == [
        ["npx", "-y", cli, "add", e2e.bmad_source(e2e.CORE_TOOLS_RELEASE), *added, *flags],
        # Skill Forge is always added as the docs say.
        ["npx", "-y", e2e.SKILLS_CLI, "add", "source", *added, "-y", "--copy"],
    ]


@pytest.mark.parametrize(("args", "bmad", "by"), [
    # The defaults are what the docs say to install: the workflow's bmad-upgrade job gives neither option.
    ([], e2e.CORE_TOOLS_RELEASE, "skills-cli"),
    (["--bmad", e2e.REQUIRED_BMAD], e2e.REQUIRED_BMAD, "skills-cli"),
    (["--core-tools-by", "bmad-installer"], e2e.CORE_TOOLS_RELEASE, "bmad-installer"),
])
def test_a_run_gets_the_release_and_the_way_it_is_told(tmp_path, monkeypatch, args, bmad, by):
    made = []

    def context(work, *options):
        made.append(options)
        raise e2e.Failure("far enough")

    monkeypatch.setattr(e2e, "Context", context)
    assert e2e.main(["fresh", *args, "--work", str(tmp_path / "work")]) == 1
    assert made == [(bmad, by)]


def test_bmad_upgrade_needs_a_newer_release():
    with pytest.raises(SystemExit) as stopped:
        e2e.main(["bmad-upgrade", "--bmad", e2e.REQUIRED_BMAD])
    assert stopped.value.code == 2


OLD, NEW = e2e.REQUIRED_BMAD, e2e.CORE_TOOLS_RELEASE
# What the stand-in ships at each release. The new one retires bmad-old, and two skills that no project here has.
SHIPS = {OLD: ["bmad", "bmad-old"], NEW: ["bmad", "bmad-new"]}
RETIRED = {OLD: 'removed = ["bmad-older"]\n',
           NEW: 'renamed = [{ from = "bmad-help", to = "bmad" }]\nremoved = ["bmad-older", "bmad-old"]\n'}


class FakeBmad:
    """A stand-in for Context.run: what the skills CLI, setup.py, the resolver, the preflight and the validator do in
    the fresh and bmad-upgrade scenarios, on a small Skill Forge source. `fault` is the one thing it gets wrong; a fault
    of the move shows after the core tools are added a second time."""

    def __init__(self, source: Path, version: str, fault: str = "") -> None:
        self.source, self.version, self.fault = source, version, fault
        self.added, self.settings = [], {}

    def wrong(self, fault: str) -> bool:
        return self.fault == fault and (len(self.added) > 1 or not fault.startswith("move-"))

    def __call__(self, args, *, cwd, label, ok=(0,)):
        argv = [str(arg) for arg in args]
        self.skills, self.scripts = cwd / e2e.SKILLS_DIR, cwd / "_bmad" / "skf" / "scripts"
        programs = {"setup.py": self.setup, "resolve_config.py": self.resolve, "skf-preflight.py": self.preflight,
                    "validate_manifests.py": lambda flags: "2 bmod files valid"}
        answer = None
        if "add" in argv:
            self.add(argv[argv.index("add") + 1])
        for index, arg in enumerate(argv):
            if Path(arg).name in programs:
                answer = programs[Path(arg).name](argv[index + 1:])
        return subprocess.CompletedProcess(argv, 0, answer if isinstance(answer, str) else json.dumps(answer), "")

    def add(self, source: str) -> None:
        if source == str(self.source):
            shutil.copytree(self.source / "skills", self.skills, dirs_exist_ok=True)
            return
        self.added.append(source)
        release = source.rpartition("#v")[2]
        for name in [*SHIPS[release], "bmod-core-tools"]:
            (self.skills / name).mkdir(parents=True, exist_ok=True)
            (self.skills / name / "SKILL.md").write_text(release, encoding="utf-8")
        version = "0.0.1" if self.wrong("core-tools-version") else release
        record = f"[bmod]\nversion = {json.dumps(version)}\nskills = {json.dumps(SHIPS[release])}\n"
        (self.skills / "bmod-core-tools" / "bmod.toml").write_text(record, encoding="utf-8")
        (self.skills / "bmod-core-tools" / "retired.toml").write_text(RETIRED[release], encoding="utf-8")
        if self.wrong("move-changes-a-skill"):
            (self.skills / "skf-a" / "SKILL.md").write_text("changed", encoding="utf-8")
        if self.wrong("move-changes-the-record"):
            record = self.skills / "bmod-skf" / "bmod.toml"
            record.write_text(record.read_text(encoding="utf-8").replace('["skf-a"]', "[]"), encoding="utf-8")

    def setup(self, flags: list[str]) -> object:
        if "--list-config-questions" in flags:
            return [{"module": "skf", "key": key, "default": "{project-root}/x"} for key in e2e.UPGRADE_ANSWERS]
        if "--remove-retired" in flags:
            for name in flags[flags.index("--remove-retired") + 1:]:
                if not self.wrong("move-keeps-the-retired"):
                    shutil.rmtree(self.skills / name)
            return {}
        if "--module-answers" in flags:
            answers = Path(flags[flags.index("--module-answers") + 1]).read_text(encoding="utf-8")
            self.settings = tomllib.loads(answers)["modules"]["skf"]
        if "--status" not in flags:
            shutil.copytree(self.skills / "bmod-skf" / "scripts", self.scripts, dirs_exist_ok=True)
            if self.wrong("move-changes-a-script"):
                # A file of its own: the declared scripts are still right, so only the comparison sees it.
                (self.scripts / "extra.py").write_text("", encoding="utf-8")
        new = "bmad-new" in tomllib.loads((self.skills / "bmod-core-tools" / "bmod.toml").read_text(encoding="utf-8"))["bmod"]["skills"]
        retired = [] if self.wrong("move-hides-the-retired") else [
            {"skill": name, "module": "method" if self.wrong("move-retires-of-another-module") else "core-tools"}
            for name in ["bmad-old"] if new and (self.skills / name).exists()]
        problems = [{"kind": "membership", "skill": entry["skill"]} for entry in retired]
        if self.wrong("move-makes-a-problem"):
            problems.append({"kind": "scripts", "module": "skf"})
        release = self.added[-1].rpartition("#v")[2]
        return {"status": "repaired", "current": not problems, "problems": problems, "retired_skills": retired,
                "pending_questions": ["one"] if self.wrong("move-asks-a-question") else [],
                "bmad": {"version": "0.0.1" if self.wrong("status-version") else release},
                "modules": [{"module": "skf", "version": self.version, "scripts": "current", "absent_skills": []}],
                "duplicate_skills": [], "missing_module_records": [], "unmet_requirements": []}

    def resolve(self, flags: list[str]) -> dict:
        lost = {"forge_data_folder": "{project-root}/x"} if self.wrong("move-loses-an-answer") else {}
        return {"modules.skf": {**self.settings, **lost}}

    def preflight(self, flags: list[str]) -> dict:
        return {"status": "ok", "warnings": [], "helpers": {"a": "b"} if "--helpers" in flags else {}}


@pytest.fixture
def scenario(tmp_path, monkeypatch):
    """scenario(name, bmad, fault) runs a scenario of the end-to-end test on the stand-in, and returns it."""
    monkeypatch.setattr(e2e, "tool", lambda name: name)
    source = tmp_path / "source"
    files = {"skf-a/SKILL.md": e2e.PREFLIGHT_REF, "bmod-skf/SKILL.md": ""}
    scripts = ["scripts/skf-preflight.py", "scripts/schemas/a.json", "scripts/shared/a.yaml", "scripts/knowledge/a.md"]
    files.update({f"bmod-skf/{rel}": "" for rel in scripts})
    files["bmod-skf/bmod.toml"] = f'[bmod]\nskills = ["skf-a"]\nscripts = {json.dumps(scripts)}\n'
    for rel, text in files.items():
        (source / "skills" / rel).parent.mkdir(parents=True, exist_ok=True)
        (source / "skills" / rel).write_text(text, encoding="utf-8")

    def run(name, bmad=NEW, fault=""):
        context = e2e.Context(tmp_path / "work", bmad, "skills-cli")
        context._source = source
        context.run = FakeBmad(source, context.version, fault)
        getattr(context, name)("a project")
        return context.run

    return run


@pytest.mark.parametrize("bmad", e2e.BMAD_RELEASES)
def test_fresh_installs_the_release_it_is_told(scenario, bmad):
    assert scenario("fresh", bmad).added == [e2e.bmad_source(bmad)]


def test_bmad_upgrade_moves_from_the_minimum_to_the_release(scenario):
    ran = scenario("bmad_upgrade")
    assert ran.added == [e2e.bmad_source(OLD), e2e.bmad_source(NEW)]
    assert ran.settings == e2e.UPGRADE_ANSWERS
    assert sorted(path.name for path in ran.skills.glob("bmad*")) == ["bmad", "bmad-new"]


def test_upgrade_installs_the_release_it_is_told(tmp_path, monkeypatch):
    monkeypatch.setattr(e2e, "tool", lambda name: name)
    context, installed = e2e.Context(tmp_path / "work", OLD, "skills-cli"), []
    context.run = lambda args, **options: subprocess.CompletedProcess(args, 0, "", "")

    def install(project, bmad):
        installed.append(bmad)
        raise e2e.Failure("far enough")

    context.install = install
    with pytest.raises(e2e.Failure, match="far enough"):
        context.upgrade("a project")
    assert installed == [OLD]


@pytest.mark.parametrize(("name", "fault", "message"), [
    ("fresh", "core-tools-version", f"core-tools {NEW} installed in"),
    ("fresh", "status-version", f"bmad {NEW}"),
    ("bmad_upgrade", "move-loses-an-answer", "the skf answers are unchanged"),
    ("bmad_upgrade", "move-changes-a-script", "the 4 files of _bmad/skf/scripts/ are unchanged"),
    ("bmad_upgrade", "move-changes-a-skill", "skf-a: the installed copy equals skills/skf-a"),
    ("bmad_upgrade", "move-changes-the-record", "the record lists the 1 skill folders of skills/"),
    ("bmad_upgrade", "move-hides-the-retired", "setup.py reports what the core tools retire, and nothing else: bmad-old"),
    ("bmad_upgrade", "move-retires-of-another-module", "setup.py reports what the core tools retire, and nothing else: bmad-old"),
    ("bmad_upgrade", "move-keeps-the-retired", "the 1 retired skills are gone"),
    ("bmad_upgrade", "move-makes-a-problem", "setup.py ran (repaired), with no problem but the retired skills"),
    ("bmad_upgrade", "move-asks-a-question", "no config question is left unanswered"),
])
def test_a_scenario_stops_at_the_check_a_fault_breaks(scenario, name, fault, message):
    with pytest.raises(e2e.Failure, match="^" + re.escape(f"check failed: {message}")):
        scenario(name, fault=fault)


@pytest.mark.parametrize(("wrong", "message"), [
    (OLD, f"the project starts on core-tools {OLD}"),
    (NEW, f"the project is now on core-tools {NEW}"),
])
def test_bmad_upgrade_reads_the_release_before_and_after_the_move(scenario, monkeypatch, wrong, message):
    """Whatever release the scenario asks for: here the add leaves another one than it says, and its own check passes."""
    add = e2e.Context.add_core_tools

    def add_another(context, project, bmad, label):
        add(context, project, bmad, label)
        if bmad == wrong:
            record = project / e2e.SKILLS_DIR / e2e.CORE_TOOLS_RECORD / "bmod.toml"
            record.write_text(record.read_text(encoding="utf-8").replace(bmad, "0.0.1"), encoding="utf-8")

    monkeypatch.setattr(e2e.Context, "add_core_tools", add_another)
    with pytest.raises(e2e.Failure, match="^" + re.escape(f"check failed: {message}")):
        scenario("bmad_upgrade")


def test_the_workflow_runs_each_leg():
    oldest, newest = e2e.BMAD_RELEASES[0], e2e.BMAD_RELEASES[-1]
    assert oldest != newest, "one release: bmad-upgrade has nothing to move, so drop its job and the matrices"
    work = ["--work", "$RUNNER_TEMP/v7-e2e"]
    script = "test/e2e/v7_e2e.py"
    linux, windows = "ubuntu-latest", "windows-latest"
    runs = _runs()
    assert sorted((run["os"], run["args"]) for run in runs) == sorted([
        *((linux, ["uv", "run", script, "fresh", "--bmad", bmad, *work]) for bmad in e2e.BMAD_RELEASES),
        (windows, ["uv", "run", script, "fresh", "--bmad", newest, *work]),
        *((linux, ["python3", script, "upgrade", "--bmad", bmad, "--core-tools-by", "skills-cli", *work])
          for bmad in e2e.BMAD_RELEASES),
        # From BMAD v6, a user's core tools come from BMAD's installer, which takes the default branch: this leg takes
        # the newest release tested.
        (linux, ["python3", script, "upgrade", "--bmad", newest, "--core-tools-by", "bmad-installer", *work]),
        # No --bmad: it moves to the release the install steps add, its default.
        (linux, ["python3", script, "bmad-upgrade", *work]),
    ])
    # $RUNNER_TEMP is a variable of bash, and PowerShell is the default on Windows.
    assert all(run["shell"] == "bash" for run in runs if run["os"] == windows)
    # Two artifacts of one name in a run: the second upload fails.
    assert len({run["logs"] for run in runs}) == len(runs), [run["logs"] for run in runs]


def test_the_docs_say_what_the_e2e_runs_on():
    """The "Tested with" sentence of the README and Getting Started holds for the install the two pages give, at a tag and
    with that skills CLI, so it names both. BMAD's own installer takes the default branch."""
    line = (
        f"Skill Forge needs the `bmad` skill {e2e.REQUIRED_BMAD} or later. Tested with BMAD's core tools "
        f"{' and '.join(e2e.BMAD_RELEASES)}, each installed at its release tag with `{e2e.SKILLS_CLI}`."
    )
    for page in ("README.md", "docs/getting-started.md"):
        text = (REPO / page).read_text(encoding="utf-8")
        assert text.count("Tested with BMAD") == 1 and line in text, page
