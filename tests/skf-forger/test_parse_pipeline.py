"""Unit tests for skills/skf-forger/scripts/parse-pipeline.py.

Validates the deterministic pipeline parse/expand/anti-pattern logic that
Pipeline Mode (pipeline-mode.md §1-2) delegates to instead of computing
alias expansion and sequence checks in-prompt: the whole invocation (an alias
with its arguments and --pin), bracket keywords in any case, the problems that
make a plan not runnable (a missing alias argument included), a `min:N` only
on AN and TS, and the prose that hands the parser the invocation, branches on
its answer (a chain whose first workflow lacks its input, `first_input`, asks
for it or halts headless) and offers no resume for a parse halt.

#1170: a leading `SF` goes before an alias (`SF forge-auto <url>`, `SF
maintain <skill>`, `SF deepwiki <url>`), keeping the alias and binding its
arguments to the workflow after SF, and the brief and audit warnings read
the forge state on disk when given the folders: a CS skill's brief, and the
audit beside a US skill's active version (a versioned skill with its
`active` link, a flat one, another version's audit, a path, no folders).
"""

from __future__ import annotations

import importlib.util
import json
import os
import pathlib
import re
import shlex
import subprocess
import sys

import pytest

SCRIPT = (
    pathlib.Path(__file__).resolve().parents[2]
    / "skills"
    / "skf-forger"
    / "scripts"
    / "parse-pipeline.py"
)

spec = importlib.util.spec_from_file_location("parse_pipeline", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def test_simple_sequence():
    r = mod.parse_pipeline("BS CS TS EX")
    assert r["valid"] is True
    assert r["alias"] is None
    assert r["codes"] == ["BS", "CS", "TS", "EX"]
    assert r["anti_patterns"] == []


def test_arrow_separators_equivalent():
    a = mod.parse_pipeline("AN -> CS -> TS -> EX")
    b = mod.parse_pipeline("AN CS TS EX")
    assert a["codes"] == b["codes"] == ["AN", "CS", "TS", "EX"]


def test_every_arrow_the_reader_accepts_separates_codes():
    """#1315: the source writes the em dash arrow as an escape, and a pipeline typed with it still parses."""
    for arrow in ("->", "\u2192", "\u2014>", "\u00bb"):
        r = mod.parse_pipeline(f"AN {arrow} CS {arrow} TS")
        assert r["codes"] == ["AN", "CS", "TS"], arrow
        assert r["anti_patterns"] == [], arrow


def test_forge_auto_expansion():
    r = mod.parse_pipeline("forge-auto https://github.com/honojs/hono")
    assert r["alias"] == "forge-auto"
    assert r["codes"] == ["AN", "BS", "CS", "TS", "EX"]
    assert r["expanded"] == ["AN[auto]", "BS[auto]", "CS", "TS[min:90]", "EX"]
    # TS[min:90] is the non-default circuit-breaker gate.
    ts = next(p for p in r["plan"] if p["code"] == "TS")
    assert ts["min"] == 90
    # [auto] classifies as a mode flag, not a target.
    an = next(p for p in r["plan"] if p["code"] == "AN")
    assert an["mode"] == "auto" and an["target"] is None
    assert r["valid"] is True
    assert r["anti_patterns"] == []


def test_all_aliases_expand():
    assert mod.parse_pipeline("forge")["codes"] == ["BS", "CS", "TS", "EX"]
    assert mod.parse_pipeline("forge-quick")["codes"] == ["QS", "TS", "EX"]
    assert mod.parse_pipeline("maintain")["codes"] == ["AS", "US", "TS", "EX"]


def test_deprecated_alias_deepwiki():
    r = mod.parse_pipeline("deepwiki")
    assert r["deprecated_alias"] == "deepwiki"
    assert r["alias"] == "forge-auto"
    assert r["codes"] == ["AN", "BS", "CS", "TS", "EX"]
    # Like forge-auto, it needs the repo or doc URL after it.
    assert r["missing_args"] == ["project_path"] and r["valid"] is False


def test_removed_alias_onboard():
    r = mod.parse_pipeline("onboard")
    assert r["removed_alias"] == "onboard"
    assert r["valid"] is False
    assert r["codes"] == []


def test_bracket_target_argument():
    r = mod.parse_pipeline("BS CS[cocoindex] TS EX")
    cs = next(p for p in r["plan"] if p["code"] == "CS")
    assert cs["target"] == "cocoindex"
    assert cs["min"] is None and cs["mode"] is None


def test_min_override_on_circuit_breaker_code():
    r = mod.parse_pipeline("CS TS[min:80] EX")
    ts = next(p for p in r["plan"] if p["code"] == "TS")
    assert ts["min"] == 80


def test_min_ignored_on_non_circuit_breaker_code():
    # EX has no circuit breaker; min:N is ignored (recorded as null).
    r = mod.parse_pipeline("BS CS TS EX[min:80]")
    ex = next(p for p in r["plan"] if p["code"] == "EX")
    assert ex["min"] is None


@pytest.mark.parametrize(
    "raw,code",
    [
        pytest.param("BS CS[min:80] TS EX", "CS", id="cs"),
        pytest.param("AS[min:3] US TS EX", "AS", id="as"),
        pytest.param("VS[min:2] RA", "VS", id="vs"),
    ],
)
def test_min_is_ignored_on_a_circuit_breaker_with_no_number(raw, code):
    """CS, AS and VS have circuit breakers, but nothing reads a min for them:
    only AN (the gate's --min) and TS (--threshold) take one."""
    r = mod.parse_pipeline(raw)
    assert next(p for p in r["plan"] if p["code"] == code)["min"] is None
    warning = next(p for p in r["anti_patterns"] if p["pattern"] == "min-ignored")
    assert warning["codes"] == [code]
    assert r["valid"] is True


def test_only_an_and_ts_take_a_min():
    assert mod.THRESHOLD_CODES == {"AN", "TS"}
    r = mod.parse_pipeline("AN[min:2] CS TS[min:85] EX")
    assert [p["min"] for p in r["plan"]] == [2, None, 85, None]
    assert not [p for p in r["anti_patterns"] if p["pattern"] == "min-ignored"]


def test_anti_pattern_ex_before_ts():
    r = mod.parse_pipeline("BS CS EX TS")
    patterns = {p["pattern"] for p in r["anti_patterns"]}
    assert "ex-before-ts" in patterns
    # anti-patterns are warnings, not invalidating.
    assert r["valid"] is True


def test_anti_pattern_duplicate_codes():
    r = mod.parse_pipeline("BS CS TS TS EX")
    dupe = next(p for p in r["anti_patterns"] if p["pattern"] == "duplicate-codes")
    assert dupe["codes"] == ["TS"]


def test_anti_pattern_cs_without_brief():
    r = mod.parse_pipeline("CS TS EX")
    patterns = {p["pattern"] for p in r["anti_patterns"]}
    assert "cs-without-brief" in patterns


def test_cs_with_an_no_anti_pattern():
    r = mod.parse_pipeline("AN CS TS EX")
    patterns = {p["pattern"] for p in r["anti_patterns"]}
    assert "cs-without-brief" not in patterns


def test_anti_pattern_us_without_audit():
    r = mod.parse_pipeline("US TS EX")
    patterns = {p["pattern"] for p in r["anti_patterns"]}
    assert "us-without-audit" in patterns


# --- The brief and audit warnings read disk (#1170) ---------------------------


def _write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(json.dumps(value).encode("utf-8"))


def _link_active(active_link, version):
    """active -> version, with the Windows junction fallback test-skf-skill-inventory.py uses."""
    try:
        active_link.symlink_to(version)
        return
    except OSError as e:
        if os.name != "nt" or getattr(e, "winerror", None) not in (1314, 5):
            raise
    abs_target = (active_link.parent / version).resolve()
    done = subprocess.run(["cmd", "/c", "mklink", "/J", str(active_link), str(abs_target)],
                          capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr or done.stdout


def _skill(skills, name, versions=("1.0.0",), active="1.0.0"):
    """A versioned SKF skill with an `active` link, as test-skf-forge-status.py's make_skill builds it."""
    for version in versions:
        package = skills / name / version / name
        package.mkdir(parents=True)
        package.joinpath("SKILL.md").write_bytes(f"---\nname: {name}\n---\n# {name}\n".encode("utf-8"))
        _write_json(package / "metadata.json", {"name": name, "version": version, "generated_by": "create-skill"})
    _link_active(skills / name / "active", active)


def _flat_skill(skills, name):
    group = skills / name
    group.mkdir(parents=True)
    group.joinpath("SKILL.md").write_bytes(f"---\nname: {name}\n---\n# {name}\n".encode("utf-8"))
    _write_json(group / "metadata.json", {"name": name, "generated_by": "quick-skill"})


def _audit(forge, name, version):
    """An audit record beside the version's test record (`flat`: beside a flat skill's)."""
    folder = forge / name if version == "flat" else forge / name / version
    _write_json(folder / "audit-skill-result-latest.json",
                {"skill": "skf-audit-skill", "status": "success", "summary": {"severity": "CLEAN"}})


def _brief(forge, name):
    (forge / name).mkdir(parents=True, exist_ok=True)
    (forge / name / "skill-brief.yaml").write_bytes(f"name: {name}\n".encode("utf-8"))


def _patterns(raw, **folders):
    return {p["pattern"] for p in mod.parse_pipeline(raw, **folders)["anti_patterns"]}


@pytest.fixture()
def forge_state(tmp_path):
    """x: a versioned skill whose active version 1.0.0 has its brief and an audit; y: a skill whose only audit is
    another version's; flatty: a flat skill with an audit; a brief outside the forge folder, at ../outside."""
    forge, skills = tmp_path / "forge", tmp_path / "skills"
    skills.mkdir()
    _skill(skills, "x")
    _brief(forge, "x")
    _audit(forge, "x", "1.0.0")
    _skill(skills, "y", versions=("1.0.0", "2.0.0"), active="2.0.0")
    _audit(forge, "y", "1.0.0")
    _flat_skill(skills, "flatty")
    _audit(forge, "flatty", "flat")
    _brief(tmp_path, "outside")
    _audit(forge, "ghost", "1.0.0")  # an audit for a skill the skills folder does not hold
    return {"forge_data_folder": str(forge), "skills_output_folder": str(skills)}


@pytest.mark.parametrize("raw,warned", [
    pytest.param("CS[x] TS EX", False, id="brief-on-disk"),
    pytest.param("CS[zeta] TS EX", True, id="unknown-skill"),
    pytest.param("CS[y] TS EX", True, id="no-brief"),
    pytest.param("CS TS EX", True, id="no-target"),
    pytest.param("CS[../outside] TS EX", True, id="parent-path"),
    pytest.param(r"CS[..\outside] TS EX", True, id="backslash-parent-path"),
    pytest.param("CS[..] TS EX", True, id="dot-dot"),
    pytest.param("CS[x] CS[y] TS EX", True, id="one-cs-without"),
])
def test_cs_without_brief_reads_the_forge_data_folder(forge_state, raw, warned):
    assert ("cs-without-brief" in _patterns(raw, forge_data_folder=forge_state["forge_data_folder"])) is warned
    assert ("cs-without-brief" in _patterns(raw, **forge_state)) is warned


def test_cs_without_brief_keeps_its_order_rule_without_the_folder(forge_state):
    assert "cs-without-brief" in _patterns("CS[x] TS EX")
    assert "cs-without-brief" in _patterns("CS[x] TS EX", skills_output_folder=forge_state["skills_output_folder"])
    assert "cs-without-brief" not in _patterns("BS CS[y] TS EX", **forge_state)


@pytest.mark.parametrize("raw,warned", [
    pytest.param("US[x] TS EX", False, id="audit-at-the-active-version"),
    pytest.param("US[flatty] TS EX", False, id="flat-skill-audit"),
    pytest.param("US[y] TS EX", True, id="another-versions-audit-only"),
    pytest.param("US[ghost] TS EX", True, id="not-in-the-inventory"),
    pytest.param("US TS EX", True, id="no-target"),
    pytest.param("US[../x] TS EX", True, id="parent-path"),
    pytest.param("US[x] US[y] TS EX", True, id="one-us-without"),
])
def test_us_without_audit_reads_the_audit_of_the_active_version(forge_state, raw, warned):
    assert ("us-without-audit" in _patterns(raw, **forge_state)) is warned


def test_us_without_audit_needs_both_folders_to_read_disk(forge_state):
    assert "us-without-audit" in _patterns("US[x] TS EX")
    for only in ("forge_data_folder", "skills_output_folder"):
        assert "us-without-audit" in _patterns("US[x] TS EX", **{only: forge_state[only]}), only
    assert "us-without-audit" not in _patterns("AS US[y] TS EX", **forge_state)


def test_an_empty_folder_reads_as_no_folder_not_the_working_directory(forge_state, monkeypatch):
    """An empty `--forge-data-folder` would read the working directory as the forge folder: it counts as absent."""
    monkeypatch.chdir(pathlib.Path(forge_state["forge_data_folder"]))
    assert pathlib.Path("x", "skill-brief.yaml").is_file()
    assert "cs-without-brief" in _patterns("CS[x] TS EX", forge_data_folder="")
    assert "cs-without-brief" not in _patterns("CS[x] TS EX", forge_data_folder=".")
    assert "us-without-audit" in _patterns("US[x] TS EX", forge_data_folder=forge_state["forge_data_folder"],
                                           skills_output_folder="")
    assert "us-without-audit" in _patterns("US[x] TS EX", forge_data_folder="",
                                           skills_output_folder=forge_state["skills_output_folder"])
    p = subprocess.run([sys.executable, str(SCRIPT), "CS[x] TS EX", "--forge-data-folder", ""], capture_output=True,
                       text=True, encoding="utf-8", cwd=forge_state["forge_data_folder"], timeout=60)
    assert [a["pattern"] for a in json.loads(p.stdout)["anti_patterns"]] == ["cs-without-brief"], p.stderr


def test_the_warnings_keep_their_messages_when_they_fire(forge_state):
    for raw in ("CS TS EX", "US TS EX"):
        assert mod.parse_pipeline(raw, **forge_state)["anti_patterns"] == mod.parse_pipeline(raw)["anti_patterns"]


def test_a_forge_status_that_does_not_load_counts_as_no_audit(forge_state, monkeypatch):
    monkeypatch.setattr(mod, "FORGE_STATUS", pathlib.Path(forge_state["skills_output_folder"]) / "absent.py")
    assert "us-without-audit" in _patterns("US[x] TS EX", **forge_state)


def test_the_cli_reads_disk_with_the_two_folders(forge_state):
    flags = ["--forge-data-folder", forge_state["forge_data_folder"], "--skills-output-folder",
             forge_state["skills_output_folder"]]
    for args, stdin in ((["CS[x] TS EX", *flags], None), (["--stdin", *flags], "US[x] TS EX\n")):
        p = _run(*args, stdin=stdin)
        assert p.returncode == 0, p.stdout + p.stderr
        assert json.loads(p.stdout)["anti_patterns"] == [], args
    p = _run("CS[x] TS EX")
    assert [a["pattern"] for a in json.loads(p.stdout)["anti_patterns"]] == ["cs-without-brief"]


def test_unknown_code_invalidates():
    r = mod.parse_pipeline("BS ZZ EX")
    assert "ZZ" in r["unknown_codes"]
    assert r["valid"] is False


def test_empty_input():
    r = mod.parse_pipeline("")
    assert r["codes"] == []
    assert r["valid"] is False


def test_deterministic_identical_output():
    a = json.dumps(mod.parse_pipeline("forge-auto"), sort_keys=True)
    b = json.dumps(mod.parse_pipeline("forge-auto"), sort_keys=True)
    assert a == b


# --- CLI exit codes ---------------------------------------------------------


def _run(*args, stdin=None):
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        input=stdin,
        capture_output=True,
        text=True,
    )


def test_cli_ok_exit_zero():
    p = _run("BS CS TS EX")
    assert p.returncode == 0
    assert json.loads(p.stdout)["codes"] == ["BS", "CS", "TS", "EX"]


def test_cli_removed_alias_exit_two():
    p = _run("onboard")
    assert p.returncode == 2
    assert json.loads(p.stdout)["removed_alias"] == "onboard"


def test_cli_unknown_exit_three():
    p = _run("ZZ")
    assert p.returncode == 3


def test_cli_no_input_exit_one():
    p = _run()
    assert p.returncode == 1


def test_cli_stdin():
    p = _run("--stdin", stdin="AN -> CS -> TS -> EX")
    assert p.returncode == 0
    assert json.loads(p.stdout)["codes"] == ["AN", "CS", "TS", "EX"]


# --- The whole invocation: an alias and its arguments ----------------------

HONO = "https://github.com/honojs/hono"
COGNEE_REPO = "https://github.com/topoteretes/cognee"


@pytest.mark.parametrize(
    "raw,alias,args",
    [
        pytest.param(f"forge-auto {HONO}", "forge-auto", {"project_path": HONO}, id="forge-auto-url"),
        pytest.param(f"forge-auto {HONO} --pin 0.2.1", "forge-auto",
                     {"project_path": HONO, "pin": "0.2.1"}, id="forge-auto-url-pin"),
        pytest.param(f"forge {COGNEE_REPO} cocoindex", "forge",
                     {"target_repo": COGNEE_REPO, "skill_name": "cocoindex"}, id="forge-repo-name"),
        pytest.param("forge-quick cognee", "forge-quick", {"target": "cognee"}, id="forge-quick-package"),
        pytest.param("maintain cocoindex", "maintain", {"skill_name": "cocoindex"}, id="maintain-skill"),
    ],
)
def test_documented_alias_invocations_parse(raw, alias, args):
    """The five invocation forms the docs and the menu show (#586)."""
    r = mod.parse_pipeline(raw)
    assert r["valid"] is True, r
    assert r["alias"] == alias
    assert r["codes"] == [p["code"] for p in mod.parse_pipeline(alias)["plan"]]
    assert r["args"] == args
    assert r["unknown_codes"] == r["unexpected_args"] == r["missing_args"] == r["malformed_brackets"] == []
    # The alias's own plan is untouched: forge-auto keeps its TS[min:90] gate.
    assert r["plan"] == mod.parse_pipeline(alias)["plan"]


def test_cli_documented_alias_invocation_exits_zero():
    p = _run(f"forge-auto {HONO} --pin 0.2.1")
    assert p.returncode == 0, p.stdout
    out = json.loads(p.stdout)
    assert out["args"] == {"project_path": HONO, "pin": "0.2.1"}


def test_typo_code_stops_before_any_workflow():
    """`TX` is not dropped from the run: the plan is not runnable (exit 3)."""
    r = mod.parse_pipeline("BS CS TX EX")
    assert r["valid"] is False
    assert r["unknown_codes"] == ["TX"]
    assert _run("BS CS TX EX").returncode == 3


def test_alias_arguments_bind_in_order_and_extras_are_unexpected():
    r = mod.parse_pipeline("forge-quick cognee extra")
    assert r["args"] == {"target": "cognee"}
    assert r["unexpected_args"] == ["extra"]
    assert r["valid"] is False
    assert _run("forge-quick cognee extra").returncode == 3


@pytest.mark.parametrize(
    "raw,missing",
    [
        pytest.param("forge-auto", ["project_path"], id="forge-auto"),
        pytest.param("forge-auto --pin 0.2.1", ["project_path"], id="forge-auto-pin-only"),
        pytest.param("forge", ["target_repo", "skill_name"], id="forge"),
        pytest.param(f"forge {COGNEE_REPO}", ["skill_name"], id="forge-without-name"),
        pytest.param("forge-quick", ["target"], id="forge-quick"),
        pytest.param("maintain", ["skill_name"], id="maintain"),
    ],
)
def test_alias_without_its_argument_is_not_runnable(raw, missing):
    """Each alias's first workflow requires the input, and a pipeline runs it
    headless: the parse reports the gap before any workflow runs (exit 3)."""
    r = mod.parse_pipeline(raw)
    assert r["missing_args"] == missing
    assert r["valid"] is False
    assert r["codes"], "the alias still expands"
    assert _run(raw).returncode == 3


def test_alias_matches_in_any_case():
    r = mod.parse_pipeline("Forge-Quick cognee")
    assert r["alias"] == "forge-quick"
    assert r["args"] == {"target": "cognee"}


def test_deprecated_alias_keeps_its_arguments():
    r = mod.parse_pipeline(f"deepwiki {HONO} --pin 0.2.1")
    assert r["deprecated_alias"] == "deepwiki"
    assert r["alias"] == "forge-auto"
    assert r["args"] == {"project_path": HONO, "pin": "0.2.1"}
    assert r["valid"] is True


def test_removed_alias_with_arguments_still_halts():
    r = mod.parse_pipeline(f"onboard {HONO}")
    assert r["removed_alias"] == "onboard"
    assert r["codes"] == [] and r["valid"] is False
    assert _run(f"onboard {HONO}").returncode == 2


# --- SF before an alias (#1170) ----------------------------------------------


@pytest.mark.parametrize(
    "raw,alias,deprecated,args",
    [
        pytest.param(f"SF forge-auto {HONO}", "forge-auto", None, {"project_path": HONO}, id="forge-auto"),
        pytest.param("SF maintain cocoindex", "maintain", None, {"skill_name": "cocoindex"}, id="maintain"),
        pytest.param(f"SF deepwiki {HONO}", "forge-auto", "deepwiki", {"project_path": HONO}, id="deepwiki"),
        pytest.param(f"sf Forge-Auto {HONO} --pin 0.2.1", "forge-auto", None, {"project_path": HONO, "pin": "0.2.1"},
                     id="any-case-with-pin"),
        pytest.param(f"SF forge {COGNEE_REPO} cognee", "forge", None,
                     {"target_repo": COGNEE_REPO, "skill_name": "cognee"}, id="forge"),
        pytest.param("SF forge-quick cognee", "forge-quick", None, {"target": "cognee"}, id="forge-quick"),
    ],
)
def test_sf_before_an_alias_runs_setup_then_the_alias(raw, alias, deprecated, args):
    """A first run starts the chain as `SF <pick>`: SF, then the alias's plan, the alias and its threshold kept and
    its arguments bound to the workflow after SF."""
    r = mod.parse_pipeline(raw)
    assert r["valid"] is True, r
    assert (r["alias"], r["deprecated_alias"], r["removed_alias"]) == (alias, deprecated, None)
    assert r["args"] == args
    assert r["expanded"] == ["SF", *mod.parse_pipeline(alias)["expanded"]]
    assert r["plan"] == [mod.parse_pipeline("SF")["plan"][0], *mod.parse_pipeline(alias)["plan"]]
    assert r["first_input"] is None
    assert r["unknown_codes"] == r["unexpected_args"] == r["missing_args"] == r["malformed_brackets"] == []
    assert _run(raw).returncode == 0


def test_sf_before_forge_auto_keeps_its_90_threshold():
    r = mod.parse_pipeline(f"SF forge-auto {HONO}")
    assert r["expanded"] == ["SF", "AN[auto]", "BS[auto]", "CS", "TS[min:90]", "EX"]
    assert next(p for p in r["plan"] if p["code"] == "TS")["min"] == 90


def test_sf_before_an_alias_still_needs_its_arguments():
    r = mod.parse_pipeline("SF forge-auto")
    assert (r["alias"], r["missing_args"], r["valid"], r["first_input"]) == ("forge-auto", ["project_path"], False,
                                                                             None)
    assert r["codes"][0] == "SF"
    assert _run("SF forge-auto").returncode == 3
    assert mod.parse_pipeline("SF maintain a b")["unexpected_args"] == ["b"]


def test_sf_before_onboard_is_the_removed_alias():
    r = mod.parse_pipeline(f"SF onboard {HONO}")
    assert (r["removed_alias"], r["codes"], r["valid"]) == ("onboard", [], False)
    assert _run(f"SF onboard {HONO}").returncode == 2


def test_only_a_plain_leading_sf_goes_before_an_alias():
    """Every other parse stays as it is: a chain of codes after SF, and an alias anywhere but first or right after
    one plain SF, which is an unknown code."""
    assert mod.parse_pipeline("SF forge-auto x")["alias"] == "forge-auto"
    r = mod.parse_pipeline("SF QS TS EX")
    assert (r["alias"], r["codes"], r["valid"]) == (None, ["SF", "QS", "TS", "EX"], True)
    for raw in ("SF[auto] forge-auto x", "QS forge-auto x", "SF SF forge-auto x"):
        r = mod.parse_pipeline(raw)
        assert r["alias"] is None and "forge-auto" in r["unknown_codes"] and r["valid"] is False, raw


def test_quoted_argument_stays_one_token():
    r = mod.parse_pipeline('forge-auto "/home/me/My Projects/hono"')
    assert r["args"] == {"project_path": "/home/me/My Projects/hono"}
    assert r["valid"] is True


def test_windows_path_keeps_its_backslashes():
    r = mod.parse_pipeline(r"forge-auto C:\Users\me\hono")
    assert r["args"] == {"project_path": r"C:\Users\me\hono"}


def test_url_fragment_is_not_a_comment():
    r = mod.parse_pipeline(f"forge-auto {HONO}#readme")
    assert r["args"] == {"project_path": f"{HONO}#readme"}


def test_every_alias_names_its_inputs():
    assert set(mod.ALIAS_INPUTS) == set(mod.ALIASES)


# --- Pipeline flags -----------------------------------------------------------


def test_pin_in_equals_form_and_on_a_code_sequence():
    assert mod.parse_pipeline(f"forge-auto {HONO} --pin=0.2.1")["args"]["pin"] == "0.2.1"
    r = mod.parse_pipeline("AN[auto] BS[auto] CS TS[min:90] EX --pin 1.4.0")
    assert r["args"] == {"pin": "1.4.0"} and r["valid"] is True


@pytest.mark.parametrize(
    "raw,unexpected",
    [
        pytest.param(f"forge-auto {HONO} --pin", ["--pin"], id="pin-without-value"),
        pytest.param(f"forge-auto {HONO} --pin=", ["--pin="], id="pin-empty"),
        pytest.param(f"forge-auto {HONO} --pin 1 --pin 2", ["--pin 2"], id="pin-twice"),
        pytest.param(f"forge-auto {HONO} --force", ["--force"], id="unknown-flag"),
    ],
)
def test_flag_problems_are_unexpected(raw, unexpected):
    r = mod.parse_pipeline(raw)
    assert r["unexpected_args"] == unexpected
    assert r["valid"] is False


@pytest.mark.parametrize("flag", ["--headless", "-H"])
def test_headless_flag_is_accepted_and_not_returned(flag):
    """Ferris reads --headless/-H at activation; the parser leaves it out."""
    r = mod.parse_pipeline(f"forge-auto {HONO} {flag}")
    assert r["args"] == {"project_path": HONO}
    assert r["valid"] is True


# --- Bracket keywords ---------------------------------------------------------


def test_bracket_keywords_match_in_any_case():
    r = mod.parse_pipeline("ts[MIN:80] EX")
    assert next(p for p in r["plan"] if p["code"] == "TS")["min"] == 80
    assert r["expanded"] == ["TS[min:80]", "EX"]
    r = mod.parse_pipeline("AN[AUTO] BS CS")
    an = next(p for p in r["plan"] if p["code"] == "AN")
    assert an["mode"] == "auto" and an["target"] is None
    assert r["expanded"][0] == "AN[auto]"


@pytest.mark.parametrize("value", ["min:80%", "min=80", "min:", "MIN", "min:-5", "Min:8.5"])
def test_malformed_min_is_reported_not_a_target(value):
    raw = f"BS CS TS[{value}] EX"
    r = mod.parse_pipeline(raw)
    assert r["malformed_brackets"] == [f"TS[{value}]"]
    ts = next(p for p in r["plan"] if p["code"] == "TS")
    assert ts["target"] is None and ts["min"] is None
    assert r["valid"] is False
    assert _run(raw).returncode == 3


def test_target_that_starts_with_min_is_a_target():
    r = mod.parse_pipeline("BS CS[minimatch] TS EX")
    cs = next(p for p in r["plan"] if p["code"] == "CS")
    assert cs["target"] == "minimatch"
    assert r["malformed_brackets"] == [] and r["valid"] is True


def test_min_on_a_code_without_circuit_breaker_warns():
    r = mod.parse_pipeline("BS CS TS EX[min:80]")
    warning = next(p for p in r["anti_patterns"] if p["pattern"] == "min-ignored")
    assert warning["codes"] == ["EX"]
    assert "EX[min:80]" in warning["message"]
    assert r["valid"] is True


def test_cli_stdin_reads_a_heredoc_invocation_as_utf8():
    """Step 1 hands the invocation over a quoted heredoc: a trailing newline,
    an arrow separator and a non-ASCII path must survive."""
    p = subprocess.run(
        [sys.executable, str(SCRIPT), "--stdin"],
        input="forge-auto '/home/me/café hono' --pin 0.2.1\n",
        capture_output=True, text=True, encoding="utf-8",
    )
    assert p.returncode == 0, p.stdout
    out = json.loads(p.stdout)
    assert out["args"] == {"project_path": "/home/me/café hono", "pin": "0.2.1"}
    assert out["raw"] == "forge-auto '/home/me/café hono' --pin 0.2.1"
    p = subprocess.run(
        [sys.executable, str(SCRIPT), "--stdin"],
        input="AN → CS → TS → EX\n", capture_output=True, text=True, encoding="utf-8",
    )
    assert json.loads(p.stdout)["codes"] == ["AN", "CS", "TS", "EX"]


# --- The prose hands the parser the whole invocation ---------------------------

REPO = SCRIPT.parents[3]
PIPELINE_MODE = REPO / "skills" / "skf-forger" / "references" / "pipeline-mode.md"
FORGER_SKILL = REPO / "skills" / "skf-forger" / "SKILL.md"
CONTRACTS = REPO / "skills" / "bmod-skf" / "scripts" / "shared" / "references" / "pipeline-contracts.md"


def _read(path):
    return path.read_text(encoding="utf-8")


def _step_1():
    text = _read(PIPELINE_MODE)
    return text[text.index("1. **Parse the invocation**"):text.index("2. **Validate the sequence**")]


def _step_1_call(values):
    """Step 1's parse call: its words after the script, each placeholder filled from `values`."""
    m = re.search(r"```bash\n\s*uv run \"\{skill-root\}/scripts/parse-pipeline\.py\" (.+)\n", _step_1())
    assert m, "step 1 must hand the invocation to the parser"
    words = []
    for word in shlex.split(m.group(1)):
        for placeholder, value in values.items():
            word = word.replace(placeholder, value)
        assert not re.search(r"[{<][a-z_-]+[}>]", word), word
        words.append(word)
    return words


def test_step_1_call_runs_as_written(tmp_path):
    words = _step_1_call({"{forge_data_folder}": str(tmp_path / "forge"),
                          "{skills_output_folder}": str(tmp_path / "skills"), "{input_dir}": str(tmp_path)})
    given = tmp_path / "invocation.txt"
    assert words == ["--input-file", str(tmp_path) + "/invocation.txt", "--forge-data-folder", str(tmp_path / "forge"),
                     "--skills-output-folder", str(tmp_path / "skills")], words

    def parse() -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(SCRIPT), *words], input="QS TS EX\n", capture_output=True, text=True,
                              encoding="utf-8")

    given.write_bytes(b"\xef\xbb\xbf" + f"forge {COGNEE_REPO} cognee\n".encode("utf-8"))
    p = parse()
    assert p.returncode == 0, p.stdout
    assert json.loads(p.stdout)["args"] == {"target_repo": COGNEE_REPO, "skill_name": "cognee"}
    # A file it cannot read prints no JSON and says why, and an empty one is no invocation: step 1 halts on both.
    given.write_bytes("QS TS EX".encode("utf-16"))
    p = parse()
    assert (p.returncode, p.stdout) == (1, "") and "invocation.txt cannot be read: " in p.stderr
    given.write_bytes(b"\n")
    p = parse()
    assert (p.returncode, p.stdout) == (1, "") and "no input provided" in p.stderr
    given.unlink()
    p = parse()
    assert (p.returncode, p.stdout) == (1, "") and "invocation.txt cannot be read: " in p.stderr


def test_text_that_is_not_utf_8_on_stdin_is_named_as_stdin():
    p = subprocess.run([sys.executable, str(SCRIPT), "--stdin"], input=b"QS \xff TS\n", capture_output=True)
    assert (p.returncode, p.stdout) == (1, b""), p.stderr
    assert p.stderr.startswith(b"error: stdin cannot be read: ") and b"--input-file" not in p.stderr


def _branch(step, label):
    """The text of one step 1 branch bullet, up to the next bullet or paragraph."""
    return re.split(r"\n\s*\n|\n   - ", step.split(label, 1)[1], maxsplit=1)[0]


def test_step_1_branches_before_any_workflow_runs():
    step = _step_1()
    for branch in ("**No JSON object on stdout**", "**Exit 2**", "**Exit 3**", "**`deprecated_alias`**"):
        assert branch in step, branch
    for field in ("`unknown_codes`", "`unexpected_args`", "`missing_args`", "`malformed_brackets`",
                  "`valid`", "`args`"):
        assert field in step, field
    exit_3 = _branch(step, "**Exit 3**")
    assert "`missing_args`" in exit_3 and "{headless_mode}" in exit_3 and "HALT" in exit_3
    # A parser that prints no JSON halts too: there is no hand fallback that
    # would drop an unknown code such as the TX in `BS CS TX EX`.
    assert "HALT" in _branch(step, "**No JSON object on stdout**")
    assert "fall back" not in step and "table by hand" not in step
    assert "`summary.status` `failed`" in step and "`summary.halt_reason`" in step
    assert "already resolved at recognition" not in _read(PIPELINE_MODE)


# --- first_input: the input a chain's first workflow lacks (#594) -------------

FIRST_INPUT = "**`first_input`** is set"
HALT_TEMPLATE = "`<CODE> needs <input> before the pipeline can start: give it as <CODE>[<input>]`"


def _reason(code, needs, rest):
    return f"{code} needs {needs} before the pipeline can start{rest}"


@pytest.mark.parametrize("raw,args", [
    pytest.param("QS TS EX", {}, id="bare-chain"),
    pytest.param("QS TS EX --pin 1.2.0", {"pin": "1.2.0"}, id="pin-is-not-the-input"),
])
def test_a_chain_whose_first_code_has_no_input_stays_valid(raw, args):
    """The parse stays runnable (exit 0) with its `args` as given: `first_input` carries the ask."""
    out = mod.parse_pipeline(raw)
    assert out["valid"] is True and out["missing_args"] == [] and out["args"] == args
    assert out["plan"][0]["target"] is None and out["first_input"]["code"] == "QS"
    p = _run(raw)
    assert p.returncode == 0 and json.loads(p.stdout)["first_input"] == out["first_input"]


@pytest.mark.parametrize("raw,needs,form", [
    pytest.param("AN CS TS EX", "a project path", "AN[<project-path>] CS TS EX", id="AN"),
    pytest.param("QS TS EX --pin 1.2.0", "a target", "QS[<target>] TS EX --pin 1.2.0", id="QS"),
    pytest.param("CS TS EX", "a skill name", "CS[<skill-name>] TS EX", id="CS"),
    pytest.param("TS EX", "a skill name", "TS[<skill-name>] EX", id="TS"),
    pytest.param("EX US", "a skill name", "EX[<skill-name>] US", id="EX"),
    pytest.param("US TS EX", "a skill name", "US[<skill-name>] TS EX", id="US"),
    pytest.param("AS US TS EX", "a skill name", "AS[<skill-name>] US TS EX", id="AS"),
    pytest.param("VS RA", "an architecture document", "VS[<architecture-doc>] RA", id="VS"),
    pytest.param("RA VS", "an architecture document", "RA[<architecture-doc>] VS", id="RA"),
    pytest.param("SF QS TS EX", "a target", "SF QS[<target>] TS EX", id="past-a-leading-SF"),
    pytest.param("QS[min:80] TS", "a target", "QS[<target>] TS", id="an-ignored-min-is-no-input"),
])
def test_first_input_names_the_bracket_that_gives_it(raw, needs, form):
    first = mod.parse_pipeline(raw)["first_input"]
    token = next(t for t in form.split() if "[<" in t)
    code, placeholder = token[:2], token[3:-1]
    assert (first["code"], first["input"], first["form"]) == (code, needs, form)
    assert mod.FIRST_INPUTS[code][1:] == (needs, placeholder)
    # A leading CS halts nothing: create-skill compiles the only brief, or halts naming them.
    assert first["halt_reason"] == (None if code == "CS" else _reason(code, needs, f": give it as {token}"))
    again = mod.parse_pipeline(form.replace(placeholder, "cocoindex"))
    assert again["valid"] is True and again["first_input"] is None
    assert next(e for e in again["plan"] if e["code"] == code)["target"] == "cocoindex"


def test_every_code_but_sf_and_ss_is_checked():
    """Each code that starts from an input sits in exactly one of the parser's tables."""
    tables = [set(mod.FIRST_INPUTS), {"BS"}, set(mod.ON_THEIR_OWN)]
    assert set().union(*tables) == mod.KNOWN_CODES - {"SF", "SS"}
    assert sum(len(t) for t in tables) == len(mod.KNOWN_CODES) - 2
    # An alias binds the keys the table names for its first workflow.
    for alias, keys in mod.ALIAS_INPUTS.items():
        lead = mod.parse_pipeline(alias)["plan"][0]["code"]
        expected = mod.BS_INPUTS if lead == "BS" else mod.FIRST_INPUTS[lead][0]
        assert set(keys) <= set(expected), alias


@pytest.mark.parametrize("raw,needs,form,rest", [
    pytest.param("BS CS TS EX", "a target and a skill name", "forge <repo-url-or-path> <skill-name>",
                 ": give them as forge <repo-url-or-path> <skill-name>", id="the-forge-chain"),
    pytest.param("BS[hono] CS TS EX --pin 4.6.0", "a skill name", "forge hono <skill-name> --pin 4.6.0",
                 ": give it as forge hono <skill-name>", id="the-forge-chain-with-a-target"),
    pytest.param("BS CS TS", "a target and a skill name", None,
                 ", and a chain gives it one bracket: run BS on its own first, or use "
                 "forge <repo-url-or-path> <skill-name>", id="another-chain"),
    pytest.param("BS[hono] CS TS[min:95] EX", "a target and a skill name", None,
                 ", and a chain gives it one bracket: run BS on its own first, or use "
                 "forge <repo-url-or-path> <skill-name>", id="a-threshold-forge-drops"),
    pytest.param("SF BS CS TS EX", "a target and a skill name", None,
                 ", and a chain gives it one bracket: run BS on its own first, or use "
                 "forge <repo-url-or-path> <skill-name>", id="after-SF"),
])
def test_bs_takes_both_inputs_only_through_forge(raw, needs, form, rest):
    """A bracket holds one value, and brief-skill needs a target and a skill name."""
    first = mod.parse_pipeline(raw)["first_input"]
    assert first == {"code": "BS", "input": needs, "form": form, "halt_reason": _reason("BS", needs, rest)}
    if form:
        again = mod.parse_pipeline(form.replace("<repo-url-or-path>", HONO).replace("<skill-name>", "hono"))
        assert again["valid"] is True and again["alias"] == "forge" and again["first_input"] is None
        assert again["args"]["skill_name"] == "hono"


@pytest.mark.parametrize("raw", [
    pytest.param("RS EX", id="RS"),
    pytest.param("RS[cognee] EX", id="RS-with-its-skill"),
    pytest.param("DS[cognee] EX", id="DS-with-its-skill"),
])
def test_rs_and_ds_run_on_their_own(raw):
    """Rename needs a new name and drop a version and a mode: no bracket holds them."""
    first = mod.parse_pipeline(raw)["first_input"]
    code = raw[:2]
    assert first["form"] is None and first["input"] == mod.ON_THEIR_OWN[code]
    assert first["halt_reason"] == _reason(
        code, mod.ON_THEIR_OWN[code], f", and a chain gives it one bracket: run {code} on its own, outside a chain")


@pytest.mark.parametrize("raw,rest", [
    pytest.param("TS[min:80] EX", ", and its bracket already holds min:80: a bracket holds one value",
                 id="a-test-threshold"),
    pytest.param("AN[min:3] CS TS EX", ", and its bracket already holds min:3: a bracket holds one value",
                 id="a-unit-count"),
    pytest.param("AN[auto] BS[auto] CS TS EX", ", and its bracket already holds auto: a bracket holds one value, "
                 "so start the chain as forge-auto <repo-or-doc-url>", id="AN-auto"),
    pytest.param("QS[auto] TS EX", ", and its bracket already holds auto: a bracket holds one value",
                 id="QS-auto"),
])
def test_a_taken_bracket_is_named_not_overwritten(raw, rest):
    """Writing the input into a bracket that holds `min:N` or `auto` would drop that value."""
    out = mod.parse_pipeline(raw)
    first, code = out["first_input"], raw[:2]
    assert first["form"] is None
    assert first["halt_reason"] == _reason(code, mod.FIRST_INPUTS[code][1], rest)
    assert out["valid"] is True


@pytest.mark.parametrize("raw", [
    pytest.param("forge-quick cognee", id="forge-quick"),
    pytest.param("maintain cocoindex", id="maintain"),
    pytest.param(f"forge-auto {HONO}", id="forge-auto"),
    pytest.param(f"forge {COGNEE_REPO} cognee", id="forge"),
    pytest.param("deepwiki https://github.com/o/r", id="deepwiki"),
    pytest.param("QS[cognee] TS EX", id="a-bracket-target"),
    pytest.param("SF QS[cognee] TS EX", id="SF-then-a-target"),
    pytest.param("SS TS EX", id="SS-takes-none"),
    pytest.param("SF", id="SF-alone"),
    pytest.param("CS[auto] TS EX", id="CS-leaves-its-brief-to-create-skill"),
    pytest.param("QS TX EX", id="not-runnable"),
])
def test_first_input_is_null_when_nothing_is_missing(raw):
    assert mod.parse_pipeline(raw)["first_input"] is None


def test_step_1_asks_for_the_first_workflows_input():
    """#594 (wave-3 enhancement-1): step 1 asks for the input `first_input` names, or halts headless, before any
    journal, and keeps no code-to-input table of its own."""
    step = _step_1()
    assert "`first_input`" in step.split("Consume that output", 1)[0]
    branch = _branch(step, FIRST_INPUT)
    assert "as for `QS TS EX` or `QS TS EX --pin 1.2.0`" in branch and "past a leading `SF`" in branch
    assert ("Ask the user for its `input`, then parse again its `form`, the invocation with the answer in place of "
            "each `<...>` placeholder, as `QS[cocoindex] TS EX`: step 4 starts the journal from that invocation") in branch
    assert ("A null `form` means no chain can carry that input: say its `halt_reason`, ask the user for the corrected "
            "invocation, and parse that one") in branch
    headless = branch.split("In `{headless_mode}`", 1)[1]
    assert headless.startswith(", ask nothing: HALT with its `halt_reason`")
    assert HALT_TEMPLATE in headless
    example = "QS needs a target before the pipeline can start: give it as QS[<target>]"
    assert f"`{example}`" in headless and mod.parse_pipeline("QS TS EX")["first_input"]["halt_reason"] == example
    assert "A null `halt_reason` (a leading `CS`) halts nothing: go on with the chain" in headless
    assert ("create-skill compiles the only brief in `{forge_data_folder}`, and halts `brief-missing` naming the "
            "briefs when there are several") in headless
    for needs in {n for _, n, _ in mod.FIRST_INPUTS.values()} - {"a target"}:
        assert needs not in branch, needs
    for key in ("`project_path`", "`architecture_doc_path`", "`old_name`"):
        assert key not in branch, key
    # The halt takes step 1's halt path: a failed result with no workflow, and no journal to resume.
    assert step.index(FIRST_INPUT) < step.index("A HALT in this step runs no workflow.")
    assert "a halt here starts no journal, so it leaves nothing to resume" in step
    # The examples on the menu give the first code its target.
    forger = _read(FORGER_SKILL)
    assert "such as `QS[cocoindex] TS EX`" in forger and "(for example `TS[cocoindex] EX`)" in forger
    assert "`QS TS EX`" not in forger and "(for example `TS EX`)" not in forger
    for example in ("QS[cocoindex] TS EX", "TS[cocoindex] EX"):
        assert mod.parse_pipeline(example)["first_input"] is None, example


def test_resume_offer_skips_a_record_with_no_workflow(tmp_path):
    """A headless parse halt writes a failed pipeline result with no workflow
    in it (step 1) and starts no journal: the On Activation step 5 call, run
    as written after it, makes no offer."""
    import shlex

    journal_script = REPO / "skills" / "skf-forger" / "scripts" / "pipeline-journal.py"
    # The halt reason goes in a file: no text of it is typed into a command.
    [halt] = re.findall(r"^\s*(uv run \"\{skill-root\}/scripts/pipeline-journal\.py\" finish --result-dir .+)$", _step_1(),
                        re.M)
    (tmp_path / "reason.txt").write_bytes(b"unknown code TX\n")
    [resume] = re.findall(r"^\s*(uv run \"\{skill-root\}/scripts/pipeline-journal\.py\" resume .+)$", _read(FORGER_SKILL), re.M)
    values = {"{project-root}": str(tmp_path), "{sidecar_path}": str(tmp_path / "sidecar"),
              "{input_dir}": str(tmp_path), "{forge_data_folder}": str(tmp_path / "forge-data"),
              "{skills_output_folder}": str(tmp_path / "skills")}
    outputs = []
    for call in (halt, resume):
        words = shlex.split(call)
        assert words[:3] == ["uv", "run", "{skill-root}/scripts/pipeline-journal.py"], words
        for placeholder, value in values.items():
            words = [w.replace(placeholder, value) for w in words]
        p = subprocess.run([sys.executable, str(journal_script), *words[3:]], input="", capture_output=True,
                           text=True, encoding="utf-8", timeout=60)
        assert p.returncode == 0, p.stdout + p.stderr
        outputs.append(json.loads(p.stdout))
    assert (outputs[0]["pipeline_status"], outputs[0]["halt_reason"]) == ("failed", "unknown code TX")
    assert (outputs[1]["status"], outputs[1]["why"]) == ("none", "no-journal")


def test_legacy_alias_texts_live_in_step_1_not_in_skill_md():
    step = _step_1()
    assert "**onboard has been removed.**" in step
    assert "**`deepwiki` is now `forge-auto`.**" in step
    m = re.search(r"^## Pipeline Mode\s*$(.*?)(?=^## |\Z)", _read(FORGER_SKILL), re.M | re.S)
    assert m, "SKILL.md has no Pipeline Mode section"
    section = m.group(1)
    assert "HALT" not in section and "do NOT expand" not in section
    assert "`deepwiki`" in section and "`onboard`" in section  # still routed here
    # The forge-auto expansion lives in ALIASES; SKILL.md no longer pins a copy.
    assert "TS[min:90]" not in _read(FORGER_SKILL)


def test_each_entry_runs_with_the_skill_and_inputs_the_journal_prints():
    """#1167: steps 4a to 4c and Resume take the entry's `description`, `skill` and `inputs`, and state
    the facts pipeline-contracts.md held: `auto` as CODE[auto], a `batch` as one --batch run, RA's
    document, where `pin` and `target_ref` go, and `threshold` as --threshold."""
    text = _read(PIPELINE_MODE)
    report = next(line for line in text.splitlines() if "**Report start:**" in line)
    assert "with the entry's `code` and `description`" in report
    resolve = next(line for line in text.splitlines() if "**Resolve inputs**" in line)
    for token in ("from the entry's `inputs`, which the journal already resolved",
                  # A bracket target is the entry's input, the one step 1's ask writes (`args` stays {} for a chain).
                  "the entry's bracket `target` (`QS[cocoindex]` hands QS `cocoindex`), else the values earlier "
                  "steps handed on, else, for the plan's first workflow, the parse's `args`",
                  "Work out no input by hand.",
                  "a `batch` list names several briefs, which go to CS as one `--batch` run",
                  "a `target_ref` (AS hands it on when upstream moved) goes to US as `--target-ref <target_ref>`",
                  "RA's `architecture_doc_path` is the document VS was given",
                  "`pin` goes to the workflow's data context"):
        assert token in resolve, token
    assert mod.parse_pipeline("QS[cocoindex] TS EX")["args"] == {}
    invoke = next(line for line in text.splitlines() if "**Invoke the workflow**" in line)
    for token in ("invoke the entry's `skill`, by that exact name",
                  "`{pipeline_alias}` set to the parse's `alias`",
                  "An `auto` in `inputs` invokes the workflow as `<code>[auto]` (`AN[auto]`, `BS[auto]`)",
                  "A `threshold` in `inputs` is TS's plan `min`, so invoke TS with `--threshold=<min>`"):
        assert token in invoke, token
    resume = text.split("## Resume", 1)[1].split("\n## ", 1)[0]
    assert "then step 4 from that `next` entry" in resume
    assert "each entry runs with its `inputs`, as the `next` entry prints them" in resume
    assert "the first entry takes its `target`" not in resume


def _capabilities():
    """SKILL.md's Capabilities rows: code -> (skill, description)."""
    section = _read(FORGER_SKILL).split("## Capabilities", 1)[1].split("\n## ", 1)[0]
    rows = re.findall(r"^\| \d+ \| ([A-Z]{2}) \| (.+?) \| (.+?) \|$", section, re.M)
    return {code: (skill, description) for code, description, skill in rows}


def test_skills_are_the_capabilities_rows():
    """#1167: every pipeline code's skill and description, exactly as the menu shows them."""
    rows = _capabilities()
    assert set(mod.SKILLS) == mod.KNOWN_CODES
    assert mod.SKILLS == {code: (skill, description)
                          for code, (skill, description) in rows.items() if code in mod.KNOWN_CODES}
    for skill, _ in mod.SKILLS.values():
        assert (REPO / "skills" / skill / "SKILL.md").is_file(), skill


def test_plan_entries_name_their_skill_and_description():
    r = mod.parse_pipeline("forge-auto https://github.com/honojs/hono")
    assert all(list(p) == ["code", "min", "mode", "target", "skill", "description"] for p in r["plan"])
    assert [(p["code"], p["skill"], p["mode"]) for p in r["plan"]] == [
        ("AN", "skf-analyze-source", "auto"), ("BS", "skf-brief-skill", "auto"), ("CS", "skf-create-skill", None),
        ("TS", "skf-test-skill", None), ("EX", "skf-export-skill", None)]
    assert all(p["description"] == mod.SKILLS[p["code"]][1] for p in r["plan"])


def test_alias_forms_match_the_inputs_the_parser_binds():
    """SKILL.md's Pipelines paragraph and pipeline-contracts.md show each alias
    with as many arguments as ALIAS_INPUTS binds."""
    pipelines = next(p for p in _read(FORGER_SKILL).split("\n\n") if p.startswith("**Pipelines.**"))
    arguments = _read(CONTRACTS).split("## Pipeline Arguments", 1)[1].split("\n## ", 1)[0]
    for alias, inputs in mod.ALIAS_INPUTS.items():
        for text in (pipelines, arguments):
            m = re.search(rf"`{re.escape(alias)}((?: <[^>`]+>)*)`", text)
            assert m, alias
            assert len(re.findall(r"<[^>]+>", m.group(1))) == len(inputs), (alias, m.group(0))
        for name in inputs:
            assert f"`{name}`" in arguments, (alias, name)


@pytest.mark.parametrize(
    "skill,name",
    [
        pytest.param("skf-analyze-source", "project_path", id="an-project-path"),
        pytest.param("skf-brief-skill", "target_repo", id="bs-target-repo"),
        pytest.param("skf-brief-skill", "skill_name", id="bs-skill-name"),
        pytest.param("skf-quick-skill", "target", id="qs-target"),
        pytest.param("skf-audit-skill", "skill_name", id="as-skill-name"),
    ],
)
def test_bound_inputs_are_inputs_the_first_workflow_takes(skill, name):
    """The input sits in the SKILL.md Inputs row, or in the references file an
    input contract lives in (invocation-contract.md, or brief's headless-args.md)."""
    root = REPO / "skills" / skill
    skill_md = _read(root / "SKILL.md")
    row = rf"(?:^\| `{name}`|\*\*Inputs\*\* \|[^\n]*\b{name}\b)"
    if re.search(row, skill_md, re.M):
        return
    # An Inputs row lifted into the contract file reads as it did in SKILL.md (Quick Skill's, #1173).
    contracts = [root / "references" / f for f in ("invocation-contract.md", "headless-args.md")]
    assert any(f.exists() and (f"`{name}`" in _read(f) or re.search(row, _read(f), re.M)) for f in contracts), (
        skill, name)


# --- --repair=gaps ---------------------------------------------------------------

ONE_VALUE = "--repair takes one value: write --repair=gaps"


@pytest.mark.parametrize("raw", [
    "TS[qmd-cli] EX --repair=gaps --headless", "maintain cocoindex --repair=gaps", "--repair=gaps CS[a] TS EX",
    f"SF forge-auto {HONO} --repair=gaps", "forge https://a.b/c d --repair=gaps --repair=gaps",
    "TS[a] QS[b] SS --repair=gaps",  # the skill they make is not the one the test is about
])
def test_the_repair_switch_is_on_where_update_skill_can_repair(raw):
    r = mod.parse_pipeline(raw)
    assert (r["valid"], r["repair"], r["repair_refused"], r["unexpected_args"]) == (True, "gaps", None, [])
    off = mod.parse_pipeline(raw.replace("--repair=gaps", ""))
    assert not {"repair", "repair_refused"} & set(off)  # a chain without it prints what it printed before
    assert {**r, "raw": ""} == {**off, "raw": "", "repair": "gaps", "repair_refused": None}


@pytest.mark.parametrize(("flag", "unexpected"), [
    ("--repair", ["--repair"]), ("--repair=", ["--repair="]), ("--repair=claims", ["--repair=claims"]),
    ("--repair=GAPS", ["--repair=GAPS"]), ("--repair gaps", ["gaps", "--repair"]), ("--repair=2", ["--repair=2"])])
def test_repair_without_its_one_value_is_refused_and_named(flag, unexpected):
    r = mod.parse_pipeline(f"maintain cocoindex {flag}")
    assert (r["valid"], r["unexpected_args"], r["repair_refused"]) == (False, unexpected, ONE_VALUE)
    assert r["repair"] is None
    assert mod.parse_pipeline(flag)["repair_refused"] == ONE_VALUE  # also with no chain at all


@pytest.mark.parametrize("flags", ["--repair --repair=gaps", "--repair=gaps --repair", "--repair=gaps --repair=2"])
def test_a_second_repair_is_refused_beside_the_right_one(flags):
    r = mod.parse_pipeline(f"TS[a] EX {flags}")
    [other] = [flag for flag in flags.split() if flag != "--repair=gaps"]
    assert (r["valid"], r["repair"], r["unexpected_args"], r["repair_refused"]) == (
        False, "gaps", [other], f"{ONE_VALUE}, and no other --repair")


@pytest.mark.parametrize("flag", ["--repairs=gaps", "--REPAIR=gaps", "--repair-gaps"])
def test_another_flag_is_no_repair_switch(flag):
    r = mod.parse_pipeline(f"maintain cocoindex {flag}")
    assert (r["valid"], r["unexpected_args"], "repair" in r, "repair_refused" in r) == (False, [flag], False, False)


@pytest.mark.parametrize(("raw", "why"), [
    ("BS CS EX", "--repair=gaps needs a chain with one TS step, and this one has none"),
    ("TS[a] TS[b] EX", "--repair=gaps needs a chain with one TS step, and this one has 2"),
    ("QS[a] TS EX", "--repair=gaps takes no chain where QS comes before TS: Update Skill cannot repair the skill QS "
                    "makes from a test report"),
    ("forge-quick cognee", "--repair=gaps takes no chain where QS comes before TS: Update Skill cannot repair the "
                           "skill QS makes from a test report"),
    ("VS[a.md] RA SS TS EX", "--repair=gaps takes no chain where SS comes before TS: Update Skill cannot repair the "
                             "skill SS makes from a test report")])
def test_a_chain_the_loop_cannot_repair_refuses_the_switch(raw, why):
    assert mod.parse_pipeline(raw)["valid"] is True
    r = mod.parse_pipeline(f"{raw} --repair=gaps")
    assert (r["valid"], r["unexpected_args"], r["repair_refused"], r["first_input"]) == (
        False, ["--repair=gaps"], why, None)
    for flag in ("--repair", "--repair=2", "--repair=gaps --repair"):  # the right value would be refused next
        r = mod.parse_pipeline(f"{raw} {flag}")
        assert (r["valid"], r["unexpected_args"], r["repair_refused"]) == (False, [flag.split()[-1]], why)
    done = subprocess.run([sys.executable, str(SCRIPT), "--stdin"], input=f"{raw} --repair=gaps", text=True,
                          encoding="utf-8", capture_output=True)
    assert (done.returncode, json.loads(done.stdout)["repair_refused"]) == (3, why)


def test_the_value_gaps_of_another_flag_is_not_the_switch():
    pinned = mod.parse_pipeline("TS[a] EX --pin=gaps")
    assert (pinned["valid"], "repair" in pinned, pinned["args"]) == (True, False, {"pin": "gaps"})


def test_another_problem_is_named_before_the_chain_is_judged():
    """A code typed wrong may be the TS that seems to be missing."""
    r = mod.parse_pipeline("CS[a] TX EX --repair=gaps")
    assert (r["valid"], r["unknown_codes"], r["unexpected_args"], r["repair_refused"]) == (False, ["TX"], [], None)
    for raw, found in (("CS[a] TX EX --repair", "unknown_codes"), ("TS[min:x] TS --repair", "malformed_brackets"),
                       ("maintain --repair", "missing_args"), ("forge-quick --repair", "missing_args"), ("BS EX --other --repair", "unexpected_args")):
        r = mod.parse_pipeline(raw)
        assert r[found] and r["repair_refused"] == ONE_VALUE, raw


def test_the_form_to_parse_again_keeps_the_repair_switch():
    r = mod.parse_pipeline("TS EX --repair=gaps --split-sessions --pin 1.2.0")
    assert r["first_input"]["form"] == "TS[<skill-name>] EX --pin 1.2.0 --split-sessions --repair=gaps"
    assert mod.parse_pipeline(r["first_input"]["form"].replace("<skill-name>", "qmd-cli"))["repair"] == "gaps"
    r = mod.parse_pipeline("TS EX --repair=gaps")  # the switch alone
    assert r["first_input"]["form"] == "TS[<skill-name>] EX --repair=gaps"
