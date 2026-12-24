#!/usr/bin/env python3
"""On Activation's customization step and path rules in ten workflows
(#595, #596, #601, #603; stage 6b of the v3.0.0 plan).

The ten workflows are analyze-source, brief, campaign, create, create-stack,
quick, refine-architecture, rename, test and verify-stack; the other five get
the same block from their own stage-6b package, and a later test compares the
block across all sixteen activations.

- #595 (option a): each runs BMad core's resolver through `uv run` with
  `--project-root` (through SKF's skf-resolve-customization.py since #770,
  which also serves a core before 6.11.0), prints one
  `customization_resolver_unavailable` line when it cannot run, reads the
  bundled customize.toml alone, and sends the reason the way its result
  goes: the run sink (brief's since #1134), campaign's
  decision log, or test-skill's result context. A sink route records the
  reason in the step that creates or binds the run folder, and every command
  that carries it keeps a reason that holds quotes or `$( )` as plain text.
- #596 (the maintainer's 2026-10-02 decision): a `!` persistent_facts entry
  drops the bundled project-context.md default; SKILL.md says so and each
  customize.toml shows the override, with no "cannot remove it" left. Since
  #1106 the helper applies the drop and expands each glob (`--facts`), and
  SKILL.md points at that instead of asking the model to do it. Since #1107
  Campaign ships no default, so its step names none.
- #601: each Conventions block states the module-level path exception, and
  the sibling-skill rule wherever the skill names another skill's folder.
- #603: headless_mode is read from `{sidecar_path}/preferences.yaml`.
- #1111: every workflow but Drop Skill (which documents its earlier run
  point) and Refine Architecture (whose init.md section 0 runs them once its
  pre-flight has passed, #1179) runs `activation_steps_append` at the On
  Activation step that loads its first stage, after every On Activation step
  that can halt: inside that step, before the file it loads, or in a clause
  that runs them before or at that step and names each step that can halt in
  between as passed. Ferris is an agent with no first stage.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SRC = REPO / "skills"
EMITTER = SRC / "bmod-skf" / "scripts" / "skf-emit-result-envelope.py"

# Each workflow's customization step heading and the heading of the step after it.
STEPS = {
    "skf-analyze-source": ("4. **Resolve workflow customization.**", "5. **Create the run folder.**"),
    "skf-brief-skill": ("3. **Resolve workflow customization.**", "4. **Resolve the envelope emitter**"),
    "skf-campaign": ("3. **Resolve workflow customization.**", "4. **Parse CLI overrides**"),
    "skf-create-skill": ("5. **Resolve workflow customization.**", "6. If `--batch` was given"),
    "skf-create-stack-skill": ("3. **Resolve workflow customization.**", "4. Run each entry"),
    "skf-quick-skill": ("3. **Resolve workflow customization.**", "4. **Parse CLI overrides**"),
    "skf-refine-architecture": ("4. **Resolve workflow customization.**", "5. **Pre-flight"),
    "skf-rename-skill": ("3. **Resolve workflow customization.**", "4. Load, read the full file"),
    "skf-test-skill": ("3. **Resolve workflow customization.**", "4. Run each entry"),
    "skf-verify-stack": ("4. **Resolve workflow customization.**", "5. **Pre-flight: the emitter.**"),
}
WORKFLOWS = sorted(STEPS)

# #770: SKF's helper runs core's resolver, so a core before 6.11.0, which rejects --project-root, still applies
# the overrides when it would read this project; the step binds the helper on one line before the fence.
# #1106: `--facts`, the last argument, has the helper apply each `!` entry and expand each glob of persistent_facts
# (Setup's fence then redirects stderr to a file, #1119).
HELPER = "skf-resolve-customization.py"
COMMAND = ('uv run {resolveCustomizationHelper} --skill "{skill-root}" '
           '--project-root "{project-root}" --key workflow --facts')
# What the resolved list holds, in every activation's step (a skill whose bundled list is empty, Setup, Drop Skill,
# Campaign and Ferris since #1107, carries it alone, in parentheses).
# The helper exits 1 before its facts pass when BMAD core's resolver is missing and an override file exists (#1184),
# so the pointer holds only if it ran, and the bundled default, which the activation then reads as written, names the
# folder it never loads from.
FACTS_POINTER = ("if the resolver ran, `--facts` has applied each `!` entry, which drops each earlier entry it names, "
                 "and expanded each glob, so a `file:` entry names one file")
# The comment above the list, in the customize.toml the activation then reads, names every folder the walk skips.
FACTS_DEFAULT = ("the bundled default loads the project's own `project-context.md` files under `{project-root}`, none in "
                 "a folder its comment in `customize.toml` lists, such as `node_modules`, another git repository or "
                 "`{project-root}/_bmad-output/.skf-run/`; ")
FACTS_NOTE = f"({FACTS_DEFAULT}{FACTS_POINTER})"
# One path under the module root: SKF 13 keeps no checkout fallback.
BINDING = f"Bind `{{resolveCustomizationHelper}}` ← {{project-root}}/_bmad/skf/scripts/{HELPER},"
CHECKOUT_PATHS = ("{project-root}/skills/", "{project-root}/src/", "the first that exists")
CORE_RESOLVER = "{project-root}/_bmad/scripts/resolve_customization.py"
# #1117: Quick Skill binds the helper from the map its step 1 wrote, and step 1 halts when the script is
# missing, so its warning names no reason for a missing script.
HELPERS_BINDINGS = {"skf-quick-skill": ("Bind `{resolveCustomizationHelper}` ← `helpers.resolveCustomization` in "
                                        "`{run_dir}/helpers.json`, which step 1 wrote (step 1 halts when the script "
                                        "is missing)")}
WARNING_OPENER = "When it exits non-zero, prints no JSON or is missing, print one line, "
HELPERS_WARNING_OPENER = "When it exits non-zero or prints no JSON, print one line, "
WARNING = "`[activation/warn] customization_resolver_unavailable: <reason>`"
FALLBACK = ("If the resolver cannot run, read `{skill-root}/customize.toml` alone and use its bundled defaults: "
            "the `{project-root}/_bmad/custom/` overrides do not apply to this run.")
RECORD = ('`uv run {emitEnvelopeHelper} record --run-dir "{run_dir}" '
          '--warning "$(cat "{run_dir}/resolver-warning.txt")"`')
# Where each workflow sends the reason: the route its result takes.
ROUTES = {
    "skf-analyze-source": ("for step 5 to record in the run sink", RECORD),
    "skf-brief-skill": ("keep the reason as `{customization_resolver_unavailable}` for preflight.md §1 to record "
                        "once it has created `{run_dir}`",),
    "skf-campaign": ("log `customization_resolver_unavailable: <reason>` as an `event` in the decision log",
                     "unless the invocation is `campaign status` (which writes nothing)"),
    "skf-create-skill": ("for step 1 §0 to record in each brief's run folder",),
    "skf-create-stack-skill": ("`references/init.md` records it as the run's first warning",),
    "skf-quick-skill": ("record it in the run sink", RECORD,
                        "Under `--batch`, `references/batch-mode.md` §2 records that file in each target's run folder"),
    "skf-refine-architecture": ("for init.md §0 to record once it has created `{run_dir}`",),
    "skf-rename-skill": ("for select.md §1 to record once it has created `{run_dir}`",),
    "skf-test-skill": ("keep the reason as `{customization_resolver_unavailable}`: report.md §4c hands it to the "
                       "result as a warning",),
    "skf-verify-stack": ("for init.md to record once it has created `{run_dir}`",),
}

CUSTOMIZE_CHANGED = ("skf-analyze-source", "skf-campaign", "skf-create-stack-skill", "skf-quick-skill",
                     "skf-refine-architecture", "skf-rename-skill", "skf-test-skill", "skf-verify-stack")
# #1107: Campaign ships no project-context default, so only the others show how to drop it.
DEFAULT_SHIPPED = tuple(skill for skill in CUSTOMIZE_CHANGED if skill != "skf-campaign")
DEFAULT_FACT = "file:{project-root}/**/project-context.md"

MODULE_RULE = ("- **Module-level path exception:** bare paths beginning with `knowledge/` or `shared/` resolve "
               "from the SKF module root ({project-root}/_bmad/skf/scripts/), not the skill root")
SIBLING_RULE = ("- **Other SKF skills:** no stage reads another skill's folder: files several skills read sit in "
                "`shared/references/`.")
# A path into an SKF skill's folder: bare, under the installed module root, or under skills/ (src/ before SKF 13).
SIBLING_PATH = re.compile(r"(?:(?<![\w/.-])|_bmad/skf/|(?<![\w.-])(?:skills|src)/)(skf-[a-z-]+)/"
                          r"(?:references|assets|scripts|templates)/")

POSIX_BASH = os.name != "nt" and shutil.which("bash") is not None


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _skill_md(skill: str) -> str:
    return _read(SRC / skill / "SKILL.md")


def _section(text: str, start: str, end: str) -> str:
    begin = text.index(start)
    return text[begin:text.index(end, begin + len(start))]


def _activation(skill: str) -> str:
    """The On Activation section, up to the next heading or the end of the file."""
    return _skill_md(skill).split("## On Activation", 1)[1].split("\n## ", 1)[0]


def _step(skill: str) -> str:
    start, end = STEPS[skill]
    return _section(_skill_md(skill), start, end)


def _flat(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def _bundled_facts(skill: str) -> list:
    return tomllib.loads(_read(SRC / skill / "customize.toml"))["workflow"]["persistent_facts"]


# --------------------------------------------------------------------------
# #595: the resolver runs through uv, warns once and falls back to the defaults
# --------------------------------------------------------------------------


@pytest.mark.parametrize("skill", WORKFLOWS)
def test_the_resolver_runs_through_uv_with_the_project_root(skill):
    step = _step(skill)
    fences = re.findall(r"```bash\n(.*?)```", step, re.S)
    assert [line.strip() for fence in fences for line in fence.splitlines() if line.strip()] == [COMMAND], skill
    # #770: the helper is bound on one line, before its fence, to its one path under the module root and to no
    # checkout path; core's resolver is never run directly.
    [binding] = [line for line in step.splitlines() if HELPERS_BINDINGS.get(skill, BINDING) in line]
    assert (BINDING in step) is (skill not in HELPERS_BINDINGS), skill
    assert step.index(binding) < step.index("```bash"), skill
    for checkout in CHECKOUT_PATHS:
        assert checkout not in step, (skill, checkout)
    assert CORE_RESOLVER not in _skill_md(skill)


@pytest.mark.parametrize("skill", WORKFLOWS)
def test_a_resolver_that_cannot_run_prints_one_warning_and_uses_the_defaults(skill):
    step = _flat(_step(skill))
    opener = HELPERS_WARNING_OPENER if skill in HELPERS_BINDINGS else WARNING_OPENER
    assert step.count(opener + WARNING) == 1
    assert step.count(FALLBACK) == 1
    assert "fall back to reading `{skill-root}/customize.toml` directly" not in step
    # The warning comes first, then the fallback, then where the reason goes.
    assert step.index(WARNING) < step.index(FALLBACK) < step.index("In that case")


@pytest.mark.parametrize("skill", WORKFLOWS)
def test_the_override_layers_are_named_from_the_project_root(skill):
    step = _flat(_step(skill))
    assert f"`{{project-root}}/_bmad/custom/{skill}.toml` (team overrides, committed)" in step
    assert "(personal overrides, gitignored)" in step
    assert "_bmad/custom/<skill-name>.toml` under `{project-root}`" not in _skill_md(skill)


@pytest.mark.parametrize("skill", WORKFLOWS)
def test_the_reason_takes_the_route_the_result_takes(skill):
    flat = _flat(_activation(skill))
    for needle in ROUTES[skill]:
        assert needle in flat, (skill, needle)


def test_the_late_routes_record_once_the_run_folder_exists():
    """Analyze-source records in the On Activation step that creates the run folder, after it. Refine Architecture
    creates its run folder in init.md §0 since #1179, so BIND_SITES checks it with the other stages that do."""
    step = _flat(_section(_skill_md("skf-analyze-source"), "5. **Create the run folder.**", "6. Run"))
    assert step.index("mkdir -p") < step.index("Once the folder exists") < step.index(RECORD)
    assert "`{customization_resolver_unavailable}` is set, record the reason in the run sink" in step


RECORD_RE = re.compile(r'`(uv run \{emitEnvelopeHelper\} record --run-dir "\{run_dir\}" '
                       r'--warning "\$\(cat "\{(?:run_dir|batch_dir)\}/([a-z-]+\.txt)"\)")`')
REFERENCES = {skill: SRC / skill / "references" for skill in WORKFLOWS}
CREATE_STACK_INIT = REFERENCES["skf-create-stack-skill"] / "init.md"
# The stage that creates or binds each run folder records the reason there, so the record never waits in
# context: (file, section start, section end, the line that creates or binds the folder).
BIND_SITES = {
    "skf-brief-skill": (REFERENCES["skf-brief-skill"] / "preflight.md", "### 1. Discover Forge Tier", "### 1b. ",
                        "Bind `{run_dir}` ← the path the last command prints"),
    "skf-create-skill": (REFERENCES["skf-create-skill"] / "load-brief.md", "### 0. Start the Run Folder", "### 1. ",
                         "Bind `{run_dir}` ← the path it prints"),
    "skf-quick-skill": (REFERENCES["skf-quick-skill"] / "batch-mode.md", '- **`"status": "next"`**',
                        '- **`"status": "record"`**', "Bind `{run_dir}` ← its `run_dir`"),
    "skf-refine-architecture": (REFERENCES["skf-refine-architecture"] / "init.md", "### 0. ", "### 1. ",
                                'claim-run --run-root'),
    "skf-rename-skill": (REFERENCES["skf-rename-skill"] / "select.md", "### 1. Start the Run", "### 2. ",
                         'for dir in "{run_dir}"'),
    "skf-verify-stack": (REFERENCES["skf-verify-stack"] / "init.md", "**Pre-flight: run folder and write probe.**",
                         "Then check that `forge_data_folder`", 'claim-run --run-root'),
}
HOSTILE_REASON = "customization_resolver_unavailable: No module named 'tomllib' \"x\" $(touch pwned) `touch pwned2`"


def _bind_site(skill: str) -> str:
    path, start, end, _ = BIND_SITES[skill]
    return _flat(_section(_read(path), start, end))


def _record_commands() -> list:
    """Each documented record command that reads the reason from a file, as the file documents it."""
    sources = [(skill, _activation(skill)) for skill in WORKFLOWS]
    sources += [(f"{skill}/{path.name}", _read(path)) for skill, (path, *_) in sorted(BIND_SITES.items())]
    sources.append(("create-stack/init.md", _read(CREATE_STACK_INIT)))
    found = []
    for label, text in sources:
        for n, (command, name) in enumerate(RECORD_RE.findall(text), 1):
            found.append(pytest.param(command, name, id=f"{label}#{n}"))
    return found


@pytest.mark.skipif(not POSIX_BASH, reason="runs the documented record command in a POSIX bash")
@pytest.mark.parametrize("command,name", _record_commands())
def test_the_record_command_keeps_a_hostile_reason_as_text(tmp_path, command, name):
    """The reason reaches the sink exactly as written: a quote, `$( )` or a backtick runs nothing."""
    run_dir = tmp_path / "skf-x-20261002"
    run_dir.mkdir()
    (run_dir / name).write_bytes((HOSTILE_REASON + "\n").encode("utf-8"))
    filled = (command.replace("uv run {emitEnvelopeHelper}", f'"{sys.executable}" "{EMITTER.as_posix()}"')
              .replace("{run_dir}", run_dir.as_posix()).replace("{batch_dir}", run_dir.as_posix()))
    proc = subprocess.run(["bash", "-c", filled], capture_output=True, timeout=60, cwd=run_dir)
    assert proc.returncode == 0, proc.stderr
    lines = (run_dir / "warnings.jsonl").read_bytes().decode("utf-8").splitlines()
    assert [json.loads(line) for line in lines] == [HOSTILE_REASON]
    assert not (run_dir / "pwned").exists() and not (run_dir / "pwned2").exists()


def test_every_file_route_documents_its_record_command():
    """Each sink route records the reason from a file: in the activation of analyze-source and quick, which create
    their run folder there, and else in the stage that does (refine-architecture's init.md §0 since #1179)."""
    # Brief's preflight.md also records two forge-tier warnings from `{run_dir}/warning.txt` (#1134, #1135).
    assert sorted(param.id for param in _record_commands()) == [
        "create-stack/init.md#1", "skf-analyze-source#1", "skf-brief-skill/preflight.md#1",
        "skf-brief-skill/preflight.md#2", "skf-brief-skill/preflight.md#3", "skf-create-skill/load-brief.md#1",
        "skf-create-skill/load-brief.md#2", "skf-quick-skill#1", "skf-quick-skill/batch-mode.md#1",
        "skf-refine-architecture/init.md#1", "skf-rename-skill/select.md#1", "skf-verify-stack/init.md#1"]


@pytest.mark.parametrize("skill", sorted(BIND_SITES))
def test_the_stage_that_makes_the_run_folder_records_the_reason(skill):
    """The record comes right after the folder is created or bound, in the file that does it."""
    site = _bind_site(skill)
    made = BIND_SITES[skill][3]
    assert site.index(made) < site.index('record --run-dir "{run_dir}" --warning "$(cat'), skill
    assert "`{customization_resolver_unavailable}`" in site or "`{batch_dir}/resolver-warning.txt` exists" in site
    if skill != "skf-quick-skill":
        assert "record --run-dir" not in _activation(skill), skill


def test_a_batch_keeps_the_reason_on_disk_for_every_target():
    """A --batch run reads the reason from the batch folder, so a target after a compaction still records it."""
    quick_batch = _read(BIND_SITES["skf-quick-skill"][0])
    assert "`{batch_dir}` is the run folder SKILL.md On Activation step 1 created" in quick_batch
    create_start = _flat(_section(_read(REFERENCES["skf-create-skill"] / "batch-mode.md"), "### 1. Start the Batch",
                                  "### 2. "))
    assert ("write `customization_resolver_unavailable: {customization_resolver_unavailable}` to "
            "`{batch_dir}/resolver-warning.txt` with a file write") in create_start
    for skill in ("skf-create-skill", "skf-quick-skill"):
        site = _bind_site(skill)
        assert "`{batch_dir}/resolver-warning.txt` exists" in site, skill
        assert '--warning "$(cat "{batch_dir}/resolver-warning.txt")"' in site, skill
    rename = _bind_site("skf-rename-skill")
    assert rename.index("--warning") < rename.index('`rm -f "{run_dir}/resolver-warning.txt"`')


# The halts that come before the run folder, and the heredoc each passes its payload in.
EARLY_HALTS = {
    "skf-analyze-source": (SRC / "skf-analyze-source" / "SKILL.md", "SKF_ANALYZE_HALT",
                           'its payload with `"customization_resolver_unavailable": "<reason>"` added when step 4 '
                           "kept one"),
    "skf-create-skill": (BIND_SITES["skf-create-skill"][0], "SKF_JSON",
                         'adding `"customization_resolver_unavailable": "<reason>"` to the payload when On '
                         "Activation step 5 kept one"),
    "skf-refine-architecture": (SRC / "skf-refine-architecture" / "SKILL.md", "SKF_RA_HALT",
                                'with `"customization_resolver_unavailable": "<reason>"` added when step 4 kept one'),
    "skf-verify-stack": (BIND_SITES["skf-verify-stack"][0], "SKF_VS_HALT",
                         'with `"customization_resolver_unavailable": "<reason>"` added when SKILL.md On Activation '
                         "step 4 kept one"),
}


@pytest.mark.parametrize("skill", sorted(EARLY_HALTS))
def test_a_halt_before_the_run_folder_carries_the_reason(skill):
    """With no sink yet, the payload carries the reason, and the emitter turns it into the envelope's warning."""
    path, tag, rule = EARLY_HALTS[skill]
    text = _read(path)
    assert rule in _flat(text), skill
    shown = re.search(rf"<<'{tag}'\n\s*(\{{.*?\}})\n\s*{tag}", text, re.S)
    assert shown, skill
    payload = json.loads(shown.group(1).replace("<halt_reason>", "write-failed"))
    payload["customization_resolver_unavailable"] = HOSTILE_REASON.split(": ", 1)[1]
    proc = subprocess.run([sys.executable, str(EMITTER), "emit-halt", "--workflow", skill, "--target", "stderr"],
                          input=json.dumps(payload).encode("utf-8"), capture_output=True, timeout=60)
    assert proc.returncode == 0, proc.stderr
    [line] = [line for line in proc.stderr.decode("utf-8").splitlines() if "_RESULT_JSON: " in line]
    envelope = json.loads(line.split("_RESULT_JSON: ", 1)[1])
    assert HOSTILE_REASON in envelope["warnings"], skill


@pytest.mark.skipif(not POSIX_BASH, reason="runs the documented argument in a POSIX bash")
def test_test_skill_passes_the_reason_as_one_literal_argument(tmp_path):
    """report.md §4c reads the reason from a file, so build-result-context.py gets it as one argument."""
    report = _read(REFERENCES["skf-test-skill"] / "report.md")
    [argument] = re.findall(r'\[(--warning "\$\(cat "\{run_dir\}/resolver-warning\.txt"\)")\]', report)
    (tmp_path / "resolver-warning.txt").write_bytes((HOSTILE_REASON + "\n").encode("utf-8"))
    script = (f'"{sys.executable}" -c "import json, sys; print(json.dumps(sys.argv[1:]))" '
              + argument.replace("{run_dir}", tmp_path.as_posix()))
    proc = subprocess.run(["bash", "-c", script], capture_output=True, timeout=60, cwd=tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout.decode("utf-8")) == ["--warning", HOSTILE_REASON]
    assert not (tmp_path / "pwned").exists() and not (tmp_path / "pwned2").exists()


def test_create_stack_records_the_reason_in_its_pre_flight():
    init = _read(CREATE_STACK_INIT)
    rule = _section(init, "**Resolver warning.**", "### 0. Validate Project Config")
    assert init.index("Bind `{run_dir}`") < init.index("**Resolver warning.**")
    for needle in ("`[activation/warn] customization_resolver_unavailable: {customization_resolver_unavailable}`",
                   "`{run_dir}/warning.txt` with a file write", "never an `echo` or a quoted `--warning` argument",
                   "then run the `record` command above"):
        assert needle in rule, needle
    contract = _read(REFERENCES["skf-create-stack-skill"] / "invocation-contract.md")
    result = contract.split("## Result Contract (Headless)", 1)[1]
    assert "`[activation/warn] customization_resolver_unavailable: <reason>`" in result


# --------------------------------------------------------------------------
# #596: a `!` entry drops the bundled project-context.md default
# --------------------------------------------------------------------------


@pytest.mark.parametrize("skill", WORKFLOWS)
def test_activation_reads_the_list_the_helper_resolved(skill):
    """#1106: the helper applies the `!` drop and expands each glob, so the step only says what the list holds.
    #1107: a workflow whose bundled list is empty (Campaign) names no default and carries the pointer alone."""
    activation = _flat(_activation(skill))
    if _bundled_facts(skill):
        assert activation.count(FACTS_NOTE) == 1, skill
    else:
        assert activation.count(f"({FACTS_POINTER})") == 1, skill
        assert "the bundled default loads" not in activation, skill
    assert "loads nothing itself" not in activation and "turns that default off" not in activation, skill


@pytest.mark.parametrize("skill", DEFAULT_SHIPPED)
def test_customize_toml_shows_how_to_drop_the_default(skill):
    text = _read(SRC / skill / "customize.toml")
    assert tomllib.loads(text)["workflow"]["persistent_facts"] == [DEFAULT_FACT]
    comment = text[:text.index("\npersistent_facts = [")].rsplit("\n\n", 1)[-1]
    assert f'#   persistent_facts = ["!{DEFAULT_FACT}"]' in comment
    assert f"{{project-root}}/_bmad/custom/{skill}.toml" in comment
    assert "an entry prefixed with `!`, which loads nothing and drops each earlier" in comment
    for stale in ("cannot remove it", "add a literal fact", "Each entry is either", "kickoff_template_path"):
        assert stale not in comment, (skill, stale)


@pytest.mark.parametrize("skill", CUSTOMIZE_CHANGED)
def test_customize_toml_names_the_override_files_from_the_project_root(skill):
    text = _read(SRC / skill / "customize.toml")
    assert f"# Team overrides:     {{project-root}}/_bmad/custom/{skill}.toml\n" in text
    assert f"# Personal overrides: {{project-root}}/_bmad/custom/{skill}.user.toml\n" in text
    assert ".toml (under {project-root})" not in text and ".toml under {project-root}" not in text


def test_the_refine_architecture_header_says_when_overrides_apply():
    header = _read(SRC / "skf-refine-architecture" / "customize.toml").split("[workflow]", 1)[0]
    assert "apply only when BMad core's customization resolver runs" in _flat(header.replace("# ", ""))
    assert "`customization_resolver_unavailable`" in header


# --------------------------------------------------------------------------
# #601: Conventions say how module-level paths resolve, and that no skill reads another's folder
# --------------------------------------------------------------------------


def _conventions(skill: str) -> str:
    return _section(_skill_md(skill), "## Conventions", "\n## ")


def _sibling_paths(skill: str) -> set[str]:
    found = set()
    for path in (SRC / skill).rglob("*.md"):
        found |= {name for name in SIBLING_PATH.findall(_read(path)) if name != skill}
    return found


@pytest.mark.parametrize("skill", WORKFLOWS)
def test_conventions_state_the_module_level_exception(skill):
    conventions = _conventions(skill)
    assert conventions.count(MODULE_RULE) == 1, skill
    rule = next(line for line in conventions.splitlines() if line.startswith(MODULE_RULE))
    # One module root: no dev checkout (`src/` in dev) is named beside it.
    assert "\u2014" not in rule and "src/" not in rule and "in dev" not in rule, skill


@pytest.mark.parametrize("skill", WORKFLOWS)
def test_conventions_state_the_sibling_rule(skill):
    """Every workflow's Conventions state once that it reads no file in another skill's folder, as the
    module-level exception (#601), and none of its files names one: a file several skills read sits in
    shared/references/, so each skill installs and moves on its own."""
    assert _conventions(skill).count(SIBLING_RULE) == 1, skill
    assert _sibling_paths(skill) == set(), skill


def test_no_shared_script_reaches_into_a_skill_folder():
    """The shared scripts find what they read in shared/ or through a path the caller passes: none climbs from its
    own folder into an SKF skill's folder."""
    climb = re.compile(r"\.parent\b[^\n]*/\s*[\"']skf-[a-z-]+[\"']")
    for path in sorted((SRC / "bmod-skf" / "scripts").glob("*.py")):
        assert not climb.search(_read(path)), path.name


def test_create_skill_keeps_every_stage_in_references():
    """#1148: the three stages of every run's chain left `references/sub/`, so no `nextStepFile` climbs a folder
    and the Conventions name no sub-step folder: the bare-path rule says a `nextStepFile` is relative to its stage."""
    conventions = _conventions("skf-create-skill")
    assert "references/sub" not in conventions and "sub-step" not in conventions
    assert ("only a stage's frontmatter `nextStepFile`, `healthCheckStepFile`, `componentExtractionStepFile` and "
            "`returnToStep` name a file relative to the stage file") in conventions
    assert not (SRC / "skf-create-skill" / "references" / "sub").exists()


# --------------------------------------------------------------------------
# #603: headless_mode comes from the sidecar's preferences.yaml
# --------------------------------------------------------------------------


@pytest.mark.parametrize("skill", WORKFLOWS)
def test_headless_mode_reads_the_sidecar_preferences(skill):
    activation = _activation(skill)
    assert "`{sidecar_path}/preferences.yaml`" in activation, skill
    assert "in preferences.yaml." not in activation, skill


# --------------------------------------------------------------------------
# #1111: activation_steps_append runs at the step that loads the first stage
# --------------------------------------------------------------------------

# The On Activation step that starts each workflow's first stage, and what it names: the stage file, or Campaign's
# dispatch. Drop Skill runs the entries before its pre-flight on purpose (test-skf-drop-skill-contract.py pins
# that), Refine Architecture runs them in init.md §0 once the pre-flight there has passed (#1179,
# test-skf-refine-architecture-contract.py pins that), and Ferris has no first stage (test-skf-resolver-block.py
# pins his run point).
FIRST_STAGE = {
    "skf-analyze-source": (6, "references/init.md"),
    "skf-audit-skill": (5, "references/init.md"),
    "skf-brief-skill": (5, "references/preflight.md"),
    "skf-campaign": (5, "**dispatch**"),
    "skf-create-skill": (6, "references/load-brief.md"),
    "skf-create-stack-skill": (4, "references/init.md"),
    "skf-export-skill": (6, "references/load-skill.md"),
    "skf-quick-skill": (5, "references/batch-mode.md"),
    "skf-rename-skill": (4, "references/select.md"),
    "skf-init-forge": (7, "references/detect-and-tier.md"),
    "skf-test-skill": (4, "references/init.md"),
    "skf-update-skill": (5, "references/init.md"),
    "skf-verify-stack": (6, "references/init.md"),
}
APPEND = "activation_steps_append"


def _numbered_steps(skill: str) -> dict[int, str]:
    """On Activation split at its column-0 `N. ` items, each flattened to one line."""
    parts = re.split(r"(?m)^(\d+)\. ", _activation(skill))
    return {int(parts[i]): _flat(parts[i + 1]).strip() for i in range(1, len(parts), 2)}


def _append_clauses(text: str) -> list[tuple[int, str]]:
    """Each `; ` or `. ` delimited clause of `text` that mentions the append surface, with its offset."""
    found, start = [], 0
    for clause in re.split(r"; |\. ", text):
        at = text.index(clause, start)
        start = at + len(clause)
        if APPEND in clause:
            found.append((at, clause))
    return found


OWN_RUN_POINT = {"skf-drop-skill", "skf-forger", "skf-refine-architecture"}


def test_first_stage_names_every_workflow_but_those_with_their_own_run_point():
    skills = {path.parent.name for path in SRC.glob("skf-*/SKILL.md")}
    assert set(FIRST_STAGE) | OWN_RUN_POINT == skills
    assert not set(FIRST_STAGE) & OWN_RUN_POINT


@pytest.mark.parametrize("skill", sorted(FIRST_STAGE))
def test_the_append_steps_run_where_the_first_stage_starts(skill):
    """The entries run after every On Activation step that can halt: inside the step that loads the first stage,
    before the file it loads, or, outside that step, in a clause that runs them before or at it (`before step N`,
    `before On Activation step N`, `before item N`, `before §N`, `at step N`). A clause that runs them after
    step N's file, such as "once step 6 has loaded init.md" or "at step 6, once load-skill.md has finished", fails.
    A clause outside that step also names each step that can halt in between as passed (`after step M`,
    `once step M ... passed`), as Audit's "once step 4 below has passed" does."""
    n, stage = FIRST_STAGE[skill]
    steps = _numbered_steps(skill)
    assert stage in steps[n], (skill, n, stage)
    halting = sorted(k for k, text in steps.items() if re.search(r"HALT|halt with phase", text))
    assert all(k < n for k in halting), (skill, n, halting)
    runs_by_step = re.compile(rf"\b(?:before|at) (?:On Activation )?(?:(?:step|item) |§){n}(?!\w)")
    clauses = [(k, at, clause) for k, text in sorted(steps.items()) for at, clause in _append_clauses(text)]
    assert clauses, skill
    for k, at, clause in clauses:
        if k == n:
            assert at + clause.index(APPEND) < steps[n].index(stage), (skill, k, clause)
        else:
            assert runs_by_step.search(clause), (skill, k, clause)
        for m in (m for m in halting if k <= m < n):
            step_m = rf"(?:On Activation )?(?:(?:step|item) |§){m}(?!\w)"
            passed = rf"\bafter {step_m}|\bonce {step_m}[^,;]*\bpassed\b"
            assert re.search(passed, clause), (skill, k, m, clause)
