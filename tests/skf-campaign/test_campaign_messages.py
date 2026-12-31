"""No message of a campaign script holds the login of an address.

A brief, a manifest, a directive or a state can hold an address with a login
or a key in it. campaign-messages.py gives what a script says of one: the
address without them, and for broken YAML the problem and the number of its
line, where PyYAML quotes the line. What another workflow reads (the batch
file, brief-skill's `target_repo`) keeps the address as it was given.
"""

from __future__ import annotations

import importlib.util
import json
import pathlib
import shutil
import sys

import pytest
import yaml

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
CAMPAIGN = REPO_ROOT / "skills" / "skf-campaign"
SCRIPTS = CAMPAIGN / "scripts"
SECRET = "hunter2sesame"
LOGIN = f"https://ada:{SECRET}@github.com/a/b"
KEY = f"https://github.com/a/b?token={SECRET}"
CLEAN = "https://github.com/a/b"
LEFT_OUT = ". It was given with a login or a key, which is left out here: give the address without it"


def _load(name: str, folder: pathlib.Path = SCRIPTS):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), folder / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


messages = _load("campaign-messages")


@pytest.fixture
def call(tmp_path, monkeypatch, capsys):
    """Run a campaign script's main in tmp_path: (exit code, stdout, stderr)."""
    monkeypatch.chdir(tmp_path)

    def run(name: str, *argv: str) -> tuple[int, str, str]:
        monkeypatch.setattr(sys, "argv", [name, *argv])
        code = _load(f"campaign-{name}").main()
        out, err = capsys.readouterr()
        return code, out, err

    return run


def _write(folder: pathlib.Path, name: str, value) -> None:
    text = value if isinstance(value, str) else yaml.safe_dump(value, sort_keys=False)
    (folder / name).write_text(text, encoding="utf-8")


def _state(tier: str = "A") -> dict:
    return {
        "campaign": {
            "name": "demo", "started_at": "2026-01-01T00:00:00+00:00", "last_updated": "2026-01-01T00:00:00+00:00",
            "current_stage": 0, "quality_gate": {"hard": "zero-critical-high", "soft_target": 90, "soft_fallback": 80},
        },
        "skills": [{"name": "b", "status": "pending", "depends_on": [], "tier": tier, "pin": None}],
        "dependency_graph": {"execution_order": ["b"], "circular_deps_detected": False},
    }


def _brief(url, **fields) -> dict:
    return {"campaign_name": "demo", "targets": [{"name": "b", "repo_url": url, "tier": "A", "pin": None, **fields}]}


# --- a refused target -------------------------------------------------------


@pytest.mark.parametrize(
    "typed, shown, reason",
    [
        (LOGIN, CLEAN, "is not on GitHub"),
        (f"https://{SECRET}@github.com/a/b", CLEAN, "is not on GitHub"),
        (f"ada:{SECRET}@github.com/a/b", "github.com/a/b", "is not on GitHub"),
        (f"https://ada:x/{SECRET}@github.com/a/b", CLEAN, "is not on GitHub"),
        (f"https://ada:{SECRET}@git.acme.com/a/b", "https://git.acme.com/a/b", "is not on GitHub"),
        (f"ssh://git:{SECRET}@github.com/a/b", "ssh://git@github.com/a/b", "is no GitHub URL"),
        (f"{SECRET}@github.com/a/b", "github.com/a/b", "is not on GitHub"),
        (KEY, CLEAN, "names no repository"),
        (f"https://git.acme.com/a/b?token={SECRET}", "https://git.acme.com/a/b", "is not on GitHub"),
        (f"{CLEAN}/tree/x?token={SECRET}", f"{CLEAN}/tree/x", "names a path inside a repository"),
    ],
)
def test_a_refused_address_is_shown_without_its_login(tmp_path, call, typed, shown, reason):
    _write(tmp_path, "b.yaml", _brief(typed))
    _write(tmp_path, "m.txt", f"b,{typed},A,\n")
    for argv in (("--brief", "b.yaml"), ("m.txt",)):
        code, out, err = call("parse-manifest", *argv)
        assert code == 1 and SECRET not in out + err, argv
        result = json.loads(out)
        assert result["targets"] == []
        message = result["errors"][0]["message"]
        assert message.startswith(f"`repo_url` `{shown}` {reason}"), message
        assert message.endswith(LEFT_OUT), message


@pytest.mark.parametrize(
    "typed, message",
    [
        ("https://gitlab.com/g/r", "`repo_url` `https://gitlab.com/g/r` is not on GitHub: the pin and provenance stages "
                                   "read GitHub repositories only"),
        ("git@gitlab.com:g/r.git", "`repo_url` `git@gitlab.com:g/r.git` is not on GitHub: the pin and provenance stages "
                                   "read GitHub repositories only"),
        ("https://github.com/a/b?tab=readme", "`repo_url` `https://github.com/a/b?tab=readme` names no repository (use a "
                                              "GitHub URL or `owner/repo`)"),
    ],
)
def test_a_refused_address_with_no_login_reads_as_before(tmp_path, call, typed, message):
    _write(tmp_path, "b.yaml", _brief(typed))
    code, out, _ = call("parse-manifest", "--brief", "b.yaml")
    assert code == 1 and json.loads(out)["errors"] == [{"target": 1, "message": message}]


@pytest.mark.parametrize("field", ["name", "tier", "pin"])
def test_an_address_in_another_field_is_shown_without_its_login(tmp_path, call, field):
    target = {"name": "b", "repo_url": "a/b", "tier": "A", "pin": "", field: LOGIN}
    _write(tmp_path, "m.txt", ",".join(target.values()) + "\n")
    _write(tmp_path, "b.yaml", {"targets": [target]})
    _write(tmp_path, "list.yaml", {"targets": [{**target, field: [LOGIN]}]})
    for argv in (("m.txt",), ("--brief", "b.yaml"), ("--brief", "list.yaml")):
        code, out, _ = call("parse-manifest", *argv)
        assert code == 1 and SECRET not in out, argv
        assert "github.com/a/b" in json.loads(out)["errors"][0]["message"], argv


# --- broken YAML --------------------------------------------------------------

BROKEN_BRIEF = f'campaign_name: demo\ntargets:\n  - name: b\n    repo_url: "{LOGIN}" x\n'
BRIEF_PROBLEM = "while parsing a block mapping at line 3, expected <block end>, but found '<scalar>' at line 4"
BROKEN_STATE = f'campaign:\n  name: demo\nskills:\n  - name: b\n    workarounds_applied: ["see {LOGIN}" x]\n'
STATE_PROBLEM = "while parsing a flow sequence at line 5, expected ',' or ']', but got '<scalar>' at line 5"
TARGETS = {"targets": [{"name": "b", "repo_url": CLEAN, "tier": "A", "pin": None, "depends_on": []}], "errors": []}
INIT = ("init", "--state-file", "new.yaml", "--targets-file", "targets.json", "--name=demo", "--soft-target", "90",
        "--soft-fallback", "80", "--brief-out", "out.yaml")
BOTH = ("--state-file", "state.yaml", "--brief-file", "brief.yaml")


@pytest.mark.parametrize(
    "script, argv, code, said",
    [
        ("parse-manifest", ("--brief", "brief.yaml"), 2, "Brief is not valid YAML: "),
        ("state", ("set-skill", "--state-file", "state.yaml", "--skill", "b", "--pin", "1.2.0", "--brief-file",
                   "brief.yaml"), 2, "Brief is not YAML: "),
        ("state", (*INIT, "--brief-file", "brief.yaml"), 2, "Brief unreadable: "),
        ("state", (*INIT, "--brief-template", "brief.yaml"), 2, "Brief template is not YAML: "),
        ("render-kickoff", (*BOTH, "--skill", "b", "--template", "template.md"), 2, "Failed to parse YAML: "),
        ("render-batch", BOTH, 8, "Brief unparseable: "),
        ("quality-gate", ("check", "--hard", "zero-critical-high", "--soft-target", "90", "--soft-fallback", "80",
                          "--brief-file", "brief.yaml"), 2, "Brief unreadable: "),
        ("quality-gate", ("resolve", *BOTH, "--skill", "b"), 2, "Brief unreadable: "),
    ],
)
def test_a_broken_brief_gives_the_problem_and_the_line_number(tmp_path, call, script, argv, code, said):
    _write(tmp_path, "brief.yaml", BROKEN_BRIEF)
    _write(tmp_path, "state.yaml", _state())
    _write(tmp_path, "template.md", "{{repo_url}}\n")
    _write(tmp_path, "targets.json", json.dumps(TARGETS))
    got, out, err = call(script, *argv)
    assert got == code and SECRET not in out + err
    assert json.loads(err)["error"] == said + BRIEF_PROBLEM


@pytest.mark.parametrize(
    "script, argv, code, said",
    [
        ("parse-manifest", ("--stack-name", "state.yaml"), 2, "Failed to parse state file: "),
        ("state", ("set-skill", "--state-file", "state.yaml", "--skill", "b", "--pin", "1.2.0"), 3,
         "State is not valid YAML: "),
        ("render-kickoff", (*BOTH, "--skill", "b", "--template", "template.md"), 2, "Failed to parse YAML: "),
        ("render-batch", BOTH, 2, "Failed to parse state YAML: "),
        ("quality-gate", ("resolve", "--state-file", "state.yaml", "--skill", "b"), 2, "Failed to parse state file: "),
        ("validate-state", ("--state-file", "state.yaml"), 1, "State is not valid YAML: "),
    ],
)
def test_a_broken_state_gives_the_problem_and_the_line_number(tmp_path, call, script, argv, code, said):
    _write(tmp_path, "brief.yaml", _brief(CLEAN))
    _write(tmp_path, "state.yaml", BROKEN_STATE)
    _write(tmp_path, "template.md", "{{repo_url}}\n")
    got, out, err = call(script, *argv)
    assert got == code and SECRET not in out + err
    error = json.loads(err)["error"] if err else json.loads(out)["errors"][0]["message"]
    assert error == said + STATE_PROBLEM


READERS = {
    "parse-manifest": ("--stack-name", "state.yaml"), "provenance": BOTH, "validate-pins": BOTH,
    "deps": ("--state-file", "state.yaml", "--compute"), "render-batch": BOTH,
    "report": ("--state-file", "state.yaml", "--template", "template.md", "--output", "report.md"),
    "render-kickoff": (*BOTH, "--skill", "b", "--template", "template.md"),
    "quality-gate": ("resolve", "--state-file", "state.yaml", "--skill", "b"),
    "state": ("set-skill", "--state-file", "state.yaml", "--skill", "b", "--pin", "1.2.0"),
    "validate-state": ("--state-file", "state.yaml"),
}


@pytest.mark.parametrize("value, problem", [
    (f"!{LOGIN} y", "could not determine a constructor for the tag at line 5"),
    (f"*{SECRET}@github.com y", "found undefined alias at line 5"), (f'["see {LOGIN}" x]', STATE_PROBLEM),
], ids=["tag", "alias", "line"])
@pytest.mark.parametrize("script", READERS)
def test_no_script_quotes_a_part_of_a_broken_state(tmp_path, call, script, value, problem):
    """PyYAML's own words quote the line of a string, and a tag or an alias whatever it reads from."""
    _write(tmp_path, "template.md", "x\n")
    _write(tmp_path, "brief.yaml", _brief(CLEAN))
    _write(tmp_path, "state.yaml", f"campaign:\n  name: demo\nskills:\n  - name: b\n    x: {value}\n")
    code, out, err = call(script, *READERS[script])
    assert code in (1, 2, 3) and SECRET not in out + err and "at line 5" in out + err
    error = json.loads(err)["error"] if err else json.loads(out)["errors"][0]["message"]
    assert error.endswith(": " + problem)


def test_no_campaign_script_reads_yaml_whose_error_it_shows_by_itself():
    """campaign-state.py alone does, in _loose_state, which drops the error."""
    calls = {path.name: path.read_text(encoding="utf-8").count("yaml.safe_load") for path in SCRIPTS.glob("*.py")}
    assert {name: count for name, count in calls.items() if count} == {
        "campaign-messages.py": 3, "campaign-state.py": 1}


def test_broken_yaml_gives_its_problem_and_its_line():
    assert messages.load_yaml("a: [1]") == {"a": [1]} and messages.load_yaml("") is None
    for text, problem in ((BROKEN_BRIEF, BRIEF_PROBLEM), ("a: 1\nb: \x07", "unacceptable character #x0007: special characters are not allowed at line 2")):
        with pytest.raises(yaml.YAMLError) as caught:
            messages.load_yaml(text)
        assert str(caught.value) == problem and caught.value.__cause__ is None and caught.value.__context__ is None


# --- a target that got into a brief by hand -----------------------------------


@pytest.mark.parametrize("url", [LOGIN, KEY])
def test_a_kickoff_shows_the_address_without_its_login(tmp_path, call, url):
    _write(tmp_path, "brief.yaml", _brief(url, docs=f"see {LOGIN}"))
    _write(tmp_path, "state.yaml", _state())
    code, out, _ = call("render-kickoff", *BOTH, "--skill", "b", "--template",
                        str(CAMPAIGN / "assets" / "kickoff-template.md"))
    assert code == 0 and SECRET not in out
    assert f"- **Repository:** {CLEAN}\n" in out and f"- `repo_url`: {CLEAN}\n" in out
    assert f"- `docs`: see {CLEAN}\n" in out


def test_a_kickoff_of_a_target_with_no_address_gains_no_line(tmp_path, call):
    _write(tmp_path, "brief.yaml", {"targets": [{"name": "b", "tier": "A"}]})
    _write(tmp_path, "state.yaml", _state())
    _write(tmp_path, "template.md", "{{brief_summary}}\n")
    assert call("render-kickoff", *BOTH, "--skill", "b", "--template", "template.md")[1] == "- `name`: b\n- `tier`: A\n"


@pytest.mark.parametrize("url, repo", [(LOGIN, "b"), (KEY, f"b?token={SECRET}")])
def test_the_provenance_results_hold_the_address_without_its_login(tmp_path, capsys, url, repo):
    _write(tmp_path, "brief.yaml", _brief(url))
    _write(tmp_path, "state.yaml", _state())
    asked = []

    def runner(argv):
        asked.append(argv)
        return 1, "", "gh: Not Found (HTTP 404)"

    assert _load("campaign-provenance").run(str(tmp_path / "state.yaml"), str(tmp_path / "brief.yaml"), runner) == 1
    out = capsys.readouterr().out
    assert SECRET not in out
    result = json.loads(out)["results"][0]
    assert (result["repo_url"], result["owner"], result["repo"]) == (CLEAN, "a", "b")
    # gh is asked for what the brief names, as before.
    assert f"repos/a/{repo}" in asked[0]


@pytest.mark.parametrize("url, said", [
    (f"https://ada:{SECRET}@github.com/a", "Could not parse owner/repo from 'https://github.com/a'"),
    (f"ada:{SECRET}@gitserver/a/b", "Cannot tell which host 'gitserver/a/b' is on"),
])
def test_an_address_provenance_cannot_look_up_is_shown_without_its_login(tmp_path, capsys, url, said):
    _write(tmp_path, "brief.yaml", _brief(url))
    _write(tmp_path, "state.yaml", _state())
    _load("campaign-provenance").run(str(tmp_path / "state.yaml"), str(tmp_path / "brief.yaml"),
                                     lambda argv: (1, "", "gh: Not Found (HTTP 404)"))
    out = capsys.readouterr().out
    assert SECRET not in out
    assert json.loads(out)["results"][0]["error"].startswith(said), out


def test_a_batch_summary_of_another_file_names_no_login(tmp_path, call):
    line = {"batch": 1, "skill": "b", "target": LOGIN, "line": LOGIN}
    _write(tmp_path, "map.json", json.dumps({"batch_file": "o", "lines": [line], "skipped_by_directive": []}))
    other = f"https://ada:{SECRET}@github.com/x/y"
    _write(tmp_path, "sum.json", json.dumps({"results": [{"batch": 1, "target": other, "status": "success"}]}))
    code, out, err = call("render-batch", "--record", "sum.json", "--map", "map.json")
    assert code == 2 and SECRET not in out + err
    assert "is `https://github.com/x/y` in the summary but `https://github.com/a/b` in the map" in json.loads(err)["error"]


def test_the_workflows_that_read_the_repository_get_the_address_as_given(tmp_path, call):
    _write(tmp_path, "brief.yaml", _brief(LOGIN))
    _write(tmp_path, "state.yaml", _state())
    _, out, _ = call("quality-gate", "resolve", *BOTH, "--skill", "b")
    assert json.loads(out)["brief_skill"]["target_repo"] == LOGIN
    _write(tmp_path, "state.yaml", _state("B"))
    assert call("render-batch", *BOTH, "--output", "batch.txt")[0] == 0
    assert (tmp_path / "batch.txt").read_text(encoding="utf-8") == LOGIN + "\n"


# --- a directive and a pin ----------------------------------------------------


def test_the_directive_notice_holds_no_login(tmp_path, call):
    """step-05 and step-10 write the notice into the campaign's decision log."""
    _write(tmp_path, "state.yaml", _state())
    _write(tmp_path, "directive.md", f"## Skip List\n- ({LOGIN})\n## Quality Overrides\n- {LOGIN}: soft_target 80\n")
    code, out, _ = call("quality-gate", "resolve", "--state-file", "state.yaml", "--skill", "b", "--directive-file",
                        "directive.md")
    assert code == 0 and SECRET not in out
    result = json.loads(out)
    assert [(u["line"], u["text"]) for u in result["unparsed"]] == [(2, f"({CLEAN})"), (4, f"{CLEAN}: soft_target 80")]
    assert f"Quality Overrides line 4 not parsed: {CLEAN}: soft_target 80" in result["directive_notice"]


GATE = ("quality-gate", "check", "--soft-target", "90", "--soft-fallback", "80", "--hard", LOGIN)


@pytest.mark.parametrize("argv, skill, target, said", [
    (("validate-state", "--state-file", "state.yaml"), {"status": LOGIN}, {}, f"`skills[0].status` value `{CLEAN}` is not one of"),
    (("state", "set-skill", "--state-file", "state.yaml", "--skill", "b", "--status", "active"), {LOGIN: 1}, {}, f"('{CLEAN}' was unexpected)"),
    (("state", "set-skill", "--state-file", "state.yaml", "--skill", LOGIN, "--status", "active"), {}, {}, f"Unknown skill(s): {CLEAN}. Known"),
    (("deps", "--state-file", "state.yaml", "--compute"), {"depends_on": [LOGIN]}, {}, f"b depends on unknown skill '{CLEAN}'"),
    (("validate-pins", *BOTH), {"name": LOGIN}, {}, f"Skill '{CLEAN}' not found in brief targets"),
    (("provenance", *BOTH), {}, {"name": LOGIN, "repo_url": None}, f"Brief target 1 ({CLEAN}) has no repo_url"),
    (("render-kickoff", *BOTH, "--skill", LOGIN, "--template", "template.md"), {}, {}, f"Skill '{CLEAN}' not found in state"),
    (("quality-gate", "resolve", "--state-file", "state.yaml", "--skill", LOGIN), {}, {}, f"Skill '{CLEAN}' not found in state"),
    (("render-batch", *BOTH), {"name": LOGIN, "tier": "B"}, {}, f"selected Tier B skill(s): {CLEAN}"),
    (GATE, {}, {}, f"hard gate `{CLEAN}` is not supported"),
], ids=["state-value", "state-key", "unknown-skill", "dependency", "pins", "provenance", "kickoff", "gate-skill", "batch", "gate-value"])
def test_an_error_about_another_value_names_no_login(tmp_path, call, monkeypatch, argv, skill, target, said):
    """A skill's name, a field of the state or a gate: no address belongs there, and a hand can put one."""
    monkeypatch.setattr(shutil, "which", lambda name: f"/usr/bin/{name}")
    state = _state()
    state["skills"][0].update(skill)
    _write(tmp_path, "state.yaml", state)
    _write(tmp_path, "brief.yaml", _brief(CLEAN, **target))
    _write(tmp_path, "template.md", "x\n")
    code, out, err = call(*argv)
    assert code in (1, 2, 3, 8) and SECRET not in out + err and said in out + err


def test_a_batch_names_a_skill_whose_name_is_no_text(tmp_path, call):
    state = _state("B")
    state["skills"][0]["name"] = 5
    _write(tmp_path, "state.yaml", state)
    _write(tmp_path, "brief.yaml", _brief(CLEAN))
    code, _, err = call("render-batch", *BOTH)
    assert code == 8 and json.loads(err)["skills"] == [5] and json.loads(err)["error"].endswith("skill(s): 5")


def test_a_path_in_an_error_reads_as_before(tmp_path, call):
    for path in ("/home/ada@corp.com/x/state.yaml", "node_modules/@acme/web@1.2.0/state.yaml", "C:/Users/ada@corp.com/state.yaml"):
        assert json.loads(call("deps", "--state-file", path, "--compute")[2])["error"] == f"State file not found: {path}"


def test_a_refused_pin_names_no_login(tmp_path, call):
    _write(tmp_path, "state.yaml", _state())
    code, _, err = call("state", "set-skill", "--state-file", "state.yaml", "--skill", "b", "--pin", LOGIN)
    assert code == 2 and SECRET not in err
    assert f"is Tier A with pin `{CLEAN}`, which is no X.Y.Z version" in json.loads(err)["error"]


# --- the helper alone ---------------------------------------------------------


def test_an_address_without_a_login_and_any_other_value_stay():
    for value in (CLEAN, "a/b", "git@github.com:a/b", "https://github.com/a/b?tab=readme", "", None, 3, ["a"]):
        assert messages.address(value) == value
    assert messages.quoted("`git@github.com:a/b` and npm:@acme/web stay") == "`git@github.com:a/b` and npm:@acme/web stay"


def test_a_partial_install_keeps_the_message_and_leaves_the_login_out(tmp_path):
    folder = tmp_path / "skf-campaign" / "scripts"
    folder.mkdir(parents=True)
    shutil.copy2(SCRIPTS / "campaign-messages.py", folder)
    alone = _load("campaign-messages", folder)
    assert alone.address(LOGIN) == "github.com/a/b" and alone.address(None) is None
    assert alone.quoted(f"see `{LOGIN}` here") == "see `github.com/a/b` here"
    for text, problem in ((BROKEN_BRIEF, "it cannot be read at line 4"), (f"a: 1\nb: !{LOGIN} x", "it cannot be read at line 2"),
                          ("a: \x07", "it cannot be read")):
        with pytest.raises(yaml.YAMLError) as caught:
            alone.load_yaml(text)
        assert str(caught.value) == problem
