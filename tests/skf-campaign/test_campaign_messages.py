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
import os
import pathlib
import re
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
        # A slip in the address, which the shared rule does not read as one.
        (f"https:/ada:{SECRET}@github.com/a/b", "https:/github.com/a/b", "does not say which host"),
        (f"https:/{SECRET}@github.com/a/b", "https:/github.com/a/b", "does not say which host"),
        (f"http:/{SECRET}@github.com/a/b", "http:/github.com/a/b", "does not say which host"),
        (f"https:/{SECRET}%40github.com/a/b", "https:/github.com/a/b", "does not say which host"),
        (f"https//ada:{SECRET}@github.com/a/b", "https//github.com/a/b", "does not say which host"),
        (f"//ada:{SECRET}@github.com/a/b", "//github.com/a/b", "does not say which host"),
        (f"file://ada:{SECRET}@github.com/a/b", "file://github.com/a/b", "is no GitHub URL"),
        (f"https://ada:{SECRET}%40github.com/a/b", CLEAN, "is not on GitHub"),
        (f"HTTPS:/{SECRET}@github.com/a/b", "HTTPS:/github.com/a/b", "does not say which host"),
        (f"ssh:/git:{SECRET}@github.com/a/b", "ssh:/github.com/a/b", "does not say which host"),
        (f"git//ada:{SECRET}%40github.com/a/b", "git//github.com/a/b", "does not say which host"),
        (f"ada:{SECRET}@github.com", "github.com", "is not on GitHub"),
        # The message loses the login, not the address alone.
        (f"git clone {LOGIN}", f"git clone {CLEAN}", "is no GitHub URL"),
        ("https:/git@github.com/a/b", CLEAN, "does not say which host"),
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
        ("https://github.com/a/b@1.2.0", "`repo_url` `https://github.com/a/b@1.2.0` names no repository (use a GitHub URL "
                                         "or `owner/repo`)"),
        ("acme/web@1.2.0", "`repo_url` `acme/web@1.2.0` names no repository (use a GitHub URL or `owner/repo`)"),
        ("npm:lodash@4.17.21", "`repo_url` `npm:lodash@4.17.21` is not on GitHub: the pin and provenance stages read "
                               "GitHub repositories only"),
        ("@acme/web", "`repo_url` `@acme/web` names no repository (use a GitHub URL or `owner/repo`)"),
        ("ssh:/git@github.com/a/b", "`repo_url` `ssh:/git@github.com/a/b` does not say which host it is on: give the "
                                    "address with its `https://`, or `owner/repo` for a repository on github.com"),
    ],
)
def test_a_refused_address_that_is_well_formed_reads_as_before(tmp_path, call, typed, message):
    _write(tmp_path, "b.yaml", _brief(typed))
    code, out, _ = call("parse-manifest", "--brief", "b.yaml")
    assert code == 1 and json.loads(out)["errors"] == [{"target": 1, "message": message}]


@pytest.mark.parametrize("typed", [
    # A package, whose version can end as a host does.
    "npm:react@18.x", "npm:/lodash@4.17.21", "npm:@acme.io/web", "npm:foo@1.0.0-rc.beta", "pypi:foo@1.0.0-rc.beta",
    "pip:foo@1.0.0-rc.beta", "docker:foo@1.0.0-rc.beta", "react//foo@1.2.0", "crate:foo@1.x",
    "crate:foo@18.beta.2", "acme/web:1.2@sha256",
    # A path of Windows, a file and a mail address.
    "C:\\Users\\jane@corp.com\\x", "C:\\Users\\jane@corp.com/src/lib", "file:C:\\Users\\jane@corp.com\\x",
    "file://C:\\Users\\jane@corp.com\\x", "file:///ada@corp.com/x", "mailto:ada@corp.com",
    # The user that ssh logs in as.
    "ssh://org-123@github.com/a/b", "ssh:/org-123@github.com/a/b", "//git@github.com/a/b",
])
def test_a_refused_target_with_no_login_is_shown_whole(tmp_path, call, typed):
    _write(tmp_path, "b.yaml", _brief(typed))
    code, out, _ = call("parse-manifest", "--brief", "b.yaml")
    [error] = json.loads(out)["errors"]
    assert code == 1 and error["message"].startswith(f"`repo_url` `{typed}` ") and "login" not in error["message"], error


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


# --- an address given as a file -------------------------------------------------

AS_FILE = f"https://ada:{SECRET}@files.acme.com/x/"
FILES = {
    "parse-manifest": [("m.txt",), ("--brief", "brief.yaml"), ("--stack-name", "state.yaml")],
    "deps": [("--state-file", "state.yaml", "--compute")],
    "provenance": [("--state-file", "state.yaml", "--brief-file", "brief.yaml")],
    "validate-pins": [("--state-file", "state.yaml", "--brief-file", "brief.yaml")],
    "validate-state": [("--state-file", "state.yaml", "--schema-file", "schema.json")],
    "render-batch": [("--state-file", "state.yaml", "--brief-file", "brief.yaml", "-o", "batch.txt", "--map", "lines.json"),
                     ("--record", "sum.json", "--map", "map.json"),
                     ("--record", "batch.jsonl", "--map", "map.json")],
    "render-kickoff": [("--state-file", "state.yaml", "--brief-file", "brief.yaml", "--skill", "b", "--template", "template.md")],
    "report": [("--state-file", "state.yaml", "--template-file", "template.md", "--output-file", "report.md"),
               ("--state-file", "state.yaml", "--template-file", "template.md", "--output-file", "out.md",
                "--context-file", "context.json")],
    "quality-gate": [("check", "--hard", "zero-critical-high", "--soft-target", "90", "--soft-fallback", "80", "--brief-file",
                      "brief.yaml"),
                     ("resolve", "--state-file", "state.yaml", "--brief-file", "brief.yaml", "--skill", "b"),
                     ("record", "--skill", "b", "--result", "result.txt")],
    "state": [("init", "--state-file", "new.yaml", "--targets-file", "targets.json", "--name=demo", "--soft-target", "90",
               "--soft-fallback", "80", "--brief-out", "out.yaml", "--brief-template", "template.yaml"),
              ("set-skill", "--state-file", "state.yaml", "--skill", "b", "--pin", "1.2.0", "--brief-file", "brief.yaml"),
              ("apply-pins", "--state-file", "state.yaml", "--results-file", "results.json"),
              ("apply-provenance", "--state-file", "state.yaml", "--results-file", "results.json"),
              ("apply-batch", "--state-file", "state.yaml", "--start", "--map-file", "map.json")],
}
WRITTEN = {"report.md", "out.md", "context.json", "new.yaml", "out.yaml", "batch.txt", "lines.json"}


@pytest.mark.parametrize("script, argv, at", [
    pytest.param(name, argv, at, id=f"{name}-{argv[0]}-{word}")
    for name, calls in FILES.items() for argv in calls for at, word in enumerate(argv)
    if pathlib.PurePath(word).suffix and not word[0].isdigit()])
def test_an_address_given_as_a_file_is_named_without_its_login(tmp_path, call, script, argv, at):
    """A script says that the file is not there, or that it could not be written, in the words of the system too."""
    word = argv[at]
    if word in WRITTEN:
        if os.name == "nt":
            pytest.skip("no file there can be named `https:`, which makes the write fail")
        (tmp_path / "https:").write_text("x", encoding="utf-8")
    texts = {"m.txt": "b,a/b,A,\n", "template.md": "x\n", "template.yaml": _brief(CLEAN), "targets.json": json.dumps(TARGETS),
             "schema.json": "{}", "state.yaml": _state(), "brief.yaml": _brief(CLEAN), "batch.jsonl": "", "result.txt": "x"}
    for name in {*argv} - WRITTEN - {word}:
        if pathlib.PurePath(name).suffix and not name[0].isdigit():
            _write(tmp_path, name, texts.get(name, json.dumps({"lines": [], "results": []})))
    code, out, err = call(script, *argv[:at], AS_FILE + word, *argv[at + 1:])
    assert SECRET not in out + err
    assert code or word == "context.json"
    said = json.loads(err)["error"] if err else json.loads(out)["errors"][0]["message"]
    assert "https://files.acme.com/x" in re.sub(r"\\+", "/", said), said  # Windows writes the path with backslashes


@pytest.mark.parametrize("option, code, said", [
    ("--output", "BATCH_UNWRITABLE", "Batch file cannot be written: "), ("--map", "MAP_UNWRITABLE", "Batch map cannot be written: ")])
def test_a_batch_file_that_cannot_be_written_is_an_error(tmp_path, call, option, code, said):
    """It was a traceback, with the same exit code."""
    _write(tmp_path, "state.yaml", _state("B"))
    _write(tmp_path, "brief.yaml", _brief(CLEAN))
    (tmp_path / "folder").mkdir()
    files = {"--output": "batch.txt", "--map": "lines.json", option: "folder"}
    got, _, err = call("render-batch", *BOTH, *(word for pair in files.items() for word in pair))
    error = json.loads(err)
    assert (got, error["code"]) == (1, code) and error["error"].startswith(said), error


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


@pytest.mark.parametrize("url, shown", [(LOGIN, CLEAN), (KEY, CLEAN), (f"git clone {LOGIN}", f"git clone {CLEAN}")])
def test_a_kickoff_shows_the_address_without_its_login(tmp_path, call, url, shown):
    _write(tmp_path, "brief.yaml", _brief(url, docs=f"see {LOGIN}"))
    _write(tmp_path, "state.yaml", _state())
    code, out, _ = call("render-kickoff", *BOTH, "--skill", "b", "--template",
                        str(CAMPAIGN / "assets" / "kickoff-template.md"))
    assert code == 0 and SECRET not in out
    assert f"- **Repository:** {shown}\n" in out and f"- `repo_url`: {shown}\n" in out
    assert f"- `docs`: see {CLEAN}\n" in out


def test_a_kickoff_of_a_target_with_no_address_gains_no_line(tmp_path, call):
    _write(tmp_path, "brief.yaml", {"targets": [{"name": "b", "tier": "A"}]})
    _write(tmp_path, "state.yaml", _state())
    _write(tmp_path, "template.md", "{{brief_summary}}\n")
    assert call("render-kickoff", *BOTH, "--skill", "b", "--template", "template.md")[1] == "- `name`: b\n- `tier`: A\n"


@pytest.mark.parametrize("url, repo, host", [
    (LOGIN, "b", "github.com"), (KEY, f"b?token={SECRET}", "github.com"),
    # The host ends the first `@` starts, as before: gh is asked for no other one than it was.
    (f"https://ada:x@{SECRET}@github.com/a/b", "b", f"{SECRET}@github.com")])
def test_the_provenance_results_hold_the_address_without_its_login(tmp_path, capsys, url, repo, host):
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
    assert f"repos/a/{repo}" in asked[0] and asked[0][asked[0].index("--hostname") + 1] == host


@pytest.mark.parametrize("url, pair, asked_for, shown", [
    (KEY, ("a", "b"), f"a/b?token={SECRET}", "a/b"), (f"https://github.com/a?token={SECRET}/y", (None, None), f"a?token={SECRET}/y",
                                                     "<owner>/<repo>")])
def test_what_gh_says_of_an_address_is_shown_without_its_key(tmp_path, capsys, url, pair, asked_for, shown):
    """gh quotes the URL it asked for when the connection fails, and says nothing at all when it is stopped."""
    _write(tmp_path, "brief.yaml", _brief(url))
    _write(tmp_path, "state.yaml", _state())
    refused = 'Get "https://api.github.com/repos/{}": proxyconnect tcp: connection refused'
    for first, stderr, said in (
        (True, "", f"gh api repos/{shown} failed"), (True, refused.format(asked_for), refused.format(shown)),
        (False, "", "could not resolve commit for ref 'main'"),
        (False, refused.format(f"{asked_for}/commits/main"), refused.format(f"{shown}/commits/main")),
    ):
        asked = []

        def runner(argv):
            asked.append(next(word for word in argv if word.startswith("repos/")))
            return (1, "", stderr) if first or len(asked) > 1 else (0, "main\n", "")

        assert _load("campaign-provenance").run(str(tmp_path / "state.yaml"), str(tmp_path / "brief.yaml"), runner) == 1
        out = capsys.readouterr().out
        assert SECRET not in out
        result = json.loads(out)["results"][0]
        assert result["error"] == said and (result["owner"], result["repo"]) == pair
        assert asked == [f"repos/{asked_for}", f"repos/{asked_for}/commits/main"][:1 if first else 2]


@pytest.mark.parametrize("url, host, stderr, said", [
    (f"https://gitlab.com/g/a/b?private_token={SECRET}", "gitlab.com", f'Get "https://gitlab.com/api/v3/repos/a/b?private_token={SECRET}"',
     'gitlab.com: a campaign reads repositories on github.com. gh said: Get "https://gitlab.com/api/v3/repos/a/b"'),
    (f"https://ada:x@{SECRET}@git.acme.com/a/b", f"{SECRET}@git.acme.com", f"error connecting to {SECRET}@git.acme.com",
     "git.acme.com: a campaign reads repositories on github.com. gh said: error connecting to git.acme.com"),
])
def test_what_gh_says_of_another_host_holds_no_key_and_no_login(tmp_path, capsys, url, host, stderr, said):
    _write(tmp_path, "brief.yaml", _brief(url))
    _write(tmp_path, "state.yaml", _state())
    asked = []

    def runner(argv):
        asked.append(argv[argv.index("--hostname") + 1])
        return 1, "", stderr

    assert _load("campaign-provenance").run(str(tmp_path / "state.yaml"), str(tmp_path / "brief.yaml"), runner) == 1
    out = capsys.readouterr().out
    assert SECRET not in out and asked == [host]
    assert json.loads(out)["results"][0]["error"] == said


def test_a_repository_named_with_a_key_is_still_found(tmp_path, capsys):
    _write(tmp_path, "brief.yaml", _brief(KEY))
    _write(tmp_path, "state.yaml", _state())
    answers = {f"repos/a/b?token={SECRET}": "main\n", f"repos/a/b?token={SECRET}/commits/main": "c0ffee\n"}
    code = _load("campaign-provenance").run(str(tmp_path / "state.yaml"), str(tmp_path / "brief.yaml"),
                                            lambda argv: (0, answers[next(word for word in argv if word in answers)], ""))
    out = capsys.readouterr().out
    assert code == 0 and SECRET not in out
    assert (json.loads(out)["results"][0]["commit_sha"], json.loads(out)["results"][0]["status"]) == ("c0ffee", "accessible")


@pytest.mark.parametrize("url, said", [
    (f"https://ada:{SECRET}@github.com/a", "Could not parse owner/repo from 'https://github.com/a'"),
    (f"https://github.com/a?token={SECRET}", "Could not parse owner/repo from 'https://github.com/a'"),
    (f"ada:{SECRET}@gitserver/a/b", "Cannot tell which host 'gitserver/a/b' is on"),
    (f"git clone {LOGIN}", f"Cannot tell which host 'git clone {CLEAN}' is on"),
])
def test_an_address_provenance_cannot_look_up_is_shown_without_its_login(tmp_path, capsys, url, said):
    _write(tmp_path, "brief.yaml", _brief(url))
    _write(tmp_path, "state.yaml", _state())
    _load("campaign-provenance").run(str(tmp_path / "state.yaml"), str(tmp_path / "brief.yaml"),
                                     lambda argv: (1, "", "gh: Not Found (HTTP 404)"))
    out = capsys.readouterr().out
    assert SECRET not in out
    assert json.loads(out)["results"][0]["error"].startswith(said), out


@pytest.mark.parametrize("url", [LOGIN, KEY])
@pytest.mark.parametrize("holder", ["map", "summary"])
def test_a_batch_summary_that_differs_by_a_login_says_so(tmp_path, call, url, holder):
    """Quick Skill writes its summary without the login; an older one can hold it where the map does not."""
    target, built = (url, CLEAN) if holder == "map" else (CLEAN, url)
    line = {"batch": 1, "skill": "b", "target": target, "line": target}
    _write(tmp_path, "map.json", json.dumps({"batch_file": "o", "lines": [line], "skipped_by_directive": []}))
    _write(tmp_path, "sum.json", json.dumps({"results": [{"batch": 1, "target": built, "status": "success"}]}))
    code, out, err = call("render-batch", "--record", "sum.json", "--map", "map.json")
    assert code == 2 and SECRET not in out + err
    assert json.loads(err) == {"code": "SUMMARY_MISMATCH", "error": (
        f"batch 1 is `{CLEAN}` in the summary and in the map, but the address in the {holder} holds a login or a key, which is left "
        "out here: " + {"map": "take it out of the campaign brief and build the batch again",
                        "summary": "the summary comes from an earlier run of the batch, so run the batch again"}[holder])}


@pytest.mark.parametrize("url", [LOGIN, KEY])
def test_a_batch_summary_of_another_file_names_no_login(tmp_path, call, url):
    line = {"batch": 1, "skill": "b", "target": url, "line": url}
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


def test_the_reason_of_a_skipped_skill_holds_no_login(tmp_path, call):
    """step-06 logs it, and the batch map carries it into the state and the campaign report."""
    _write(tmp_path, "state.yaml", _state("B"))
    _write(tmp_path, "brief.yaml", _brief(CLEAN))
    _write(tmp_path, "directive.md", f"## Skip List\n- b (broken, see {LOGIN}/issues/1)\n")
    _, out, _ = call("quality-gate", "resolve", "--state-file", "state.yaml", "--skill", "b", "--directive-file", "directive.md")
    assert json.loads(out)["skip_reason"] == f"broken, see {CLEAN}/issues/1"
    code, out, err = call("render-batch", *BOTH, "--directive-file", "directive.md", "--output", "o.txt", "--map", "map.json")
    assert code == 0 and SECRET not in out + err + (tmp_path / "map.json").read_text(encoding="utf-8")
    assert f"broken, see {CLEAN}/issues/1" in (tmp_path / "map.json").read_text(encoding="utf-8")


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
    for path in ("/home/ada@corp.com/x/state.yaml", "node_modules/@acme/web@1.2.0/state.yaml", "C:/Users/ada@corp.com/state.yaml",
                 "C:\\Users\\ada@corp.com/_bmad-output/state.yaml", "d:\\ada@corp.com/state.yaml", "D:ada/ada@corp.com/state.yaml"):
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
    for text in ("`git@github.com:a/b` and npm:@acme/web stay", "https:/files.acme.com/@ada and http:\\x stay"):
        assert messages.quoted(text) == text
    assert messages._helper("skf-source-root.py") is messages._helper("skf-source-root.py"), "read once, not for every message"


def test_a_drive_is_one_letter():
    """A user with a password that starts with a backslash is still one."""
    assert messages.quoted(f"no answer from ada:\\{SECRET}@files.acme.com/a/b") == "no answer from files.acme.com/a/b"
    assert messages.quoted(f"no answer from a:{SECRET}@github.com/x") == "no answer from github.com/x"


@pytest.mark.parametrize("slashes", ["/", "\\", "\\\\"])
def test_an_address_that_a_path_shortened_loses_its_login(slashes):
    """A Path writes `https://` with one slash, one backslash on Windows, and an error of the system doubles that one."""
    for scheme, user in (("https", ""), ("HTTP", ""), ("ftps", ""), ("git", ""), ("git+https", ""), ("ssh", "ada@"), ("git+ssh", "ada@")):
        typed = slashes.join((f"{scheme}:", f"ada:{SECRET}@files.acme.com", "x"))
        assert messages.quoted(f"No such file: '{typed}'") == f"No such file: '{scheme}://{user}files.acme.com{slashes}x'"
    short = slashes.join(("https:", "files.acme.com", "x"))
    assert messages.quoted(f"'{short}' for {LOGIN}") == f"'{short}' for {CLEAN}", "a path with no login stays as it is typed"


def test_a_known_address_loses_its_key_beside_a_login_and_as_a_path():
    known = (f"a/b?token={SECRET}", "a/b")
    assert messages.quoted(f"{LOGIN}: repos/a/b?token={SECRET} failed", known) == f"{CLEAN}: repos/a/b failed"
    typed = f"ssh:/git@github.com/a/b?token={SECRET}"
    assert messages.quoted(f"see {typed}", (typed, "ssh:/git@github.com/a/b")) == "see ssh:/git@github.com/a/b"


@pytest.fixture
def alone(tmp_path):
    """campaign-messages.py of a partial install, which has no shared helper."""
    folder = tmp_path / "skf-campaign" / "scripts"
    folder.mkdir(parents=True)
    shutil.copy2(SCRIPTS / "campaign-messages.py", folder)
    return _load("campaign-messages", folder)


@pytest.mark.parametrize("unit", ["a:b/", "https:/", "a:", "a:b@"])
def test_a_partial_install_reads_a_long_word_in_time_with_its_length(alone, unit, cpu_growth):
    assert cpu_growth(lambda length: alone.quoted(unit * (length // len(unit))), 5_000, 40_000) < 24


def test_a_partial_install_keeps_the_message_and_leaves_the_login_out(alone):
    assert alone.address(None) is None
    for typed in (LOGIN, KEY, f"https://{SECRET}@github.com/a/b", f"https://ada:x/{SECRET}@github.com/a/b", f"{CLEAN}#{SECRET}"):
        assert alone.address(typed) == CLEAN
    assert alone.address(f"ada:{SECRET}@github.com/a/b") == "github.com/a/b"
    assert alone.quoted(f"see `{LOGIN}` here") == f"see `{CLEAN}` here"
    assert alone.quoted(f"gh api repos/a/b?token={SECRET} failed", (f"a/b?token={SECRET}", "a/b")) == "gh api repos/a/b failed"
    for text in ("npm:@acme/web and https://medium.com/@ada/x", "State file not found: /home/ada@corp.com/x/state.yaml",
                 "git@github.com:a/b", "git@github.com:a/b@1.2.0", "ssh://git@github.com/a/b",
                 "C:\\Users\\ada@corp.com/x", "http://localhost:8080/a@b", "npm:@acme/web@1.2.0", "npm:lodash@4.17.21 is old",
                 "pypi:foo@1.2", "pip:foo@1.2", "docker:foo@1.2", "mailto:ada@corp.com", "file:C:\\Users\\ada@corp.com"):
        assert alone.quoted(text) == alone.address(text) == text
    assert alone.quoted(f"see ada:{'x' * 900}@files.acme.com/a") == "see files.acme.com/a"
    for text, problem in ((BROKEN_BRIEF, "it cannot be read at line 4"), (f"a: 1\nb: !{LOGIN} x", "it cannot be read at line 2"),
                          ("a: \x07", "it cannot be read")):
        with pytest.raises(yaml.YAMLError) as caught:
            alone.load_yaml(text)
        assert str(caught.value) == problem
