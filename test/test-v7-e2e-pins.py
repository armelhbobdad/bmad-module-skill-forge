"""The v7 end-to-end test runs on the BMAD releases and with the skills CLI that users get.

test/e2e/v7_e2e.py takes them from the sources of truth: the skills CLI from SKILLS_CLI (tools/cli/lib/skills-cli.js),
the release the install steps add from CORE_TOOLS_RELEASE (tools/cli/lib/v13-defaults.js), and the oldest release Skill
Forge accepts from required_skills (skills/bmod-skf/bmod.toml). .github/workflows/v7-e2e.yaml cannot read them, and
neither can the docs, so a move of one of the three fails here until the workflow's legs and the "Tested with" sentence
follow. The end-to-end test itself runs in that workflow only: it needs the network.
"""

import importlib.util
import itertools
import json
import re
import shlex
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


@pytest.mark.parametrize(("by", "cli", "flags"), [
    ("skills-cli", e2e.SKILLS_CLI, ["-y", "--copy"]),
    # The skills CLI BMAD's own installer bundles, and the options it passes, `--metadata` aside.
    ("bmad-installer", "skills@1.9.1", ["-y", "--json"]),
])
def test_each_way_to_add_the_core_tools_runs_its_own_skills_cli(tmp_path, monkeypatch, by, cli, flags):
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
        # From BMAD v6, a user's core tools come from BMAD's installer, at its newest release.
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
