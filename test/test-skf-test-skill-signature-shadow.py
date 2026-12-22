# /// script
# requires-python = ">=3.11"
# dependencies = ["pytest"]
# ///
"""Test Skill's signature comparator, wired: the last step of report.md §4c before its checks. A script compares the
documented signatures beside the judges, in shadow. No model runs here. What the script answers is tested in
tests/skf-test-skill/test_compare_signatures.py; these tests hold what a run does with it.

The first half reads the step texts, each rule a function that returns what is wrong. The shipped texts give nothing,
and each mutant, one sentence changed or dropped, gives a finding.

  - no judge sees it: the step stands after every step that starts a subagent, no other step names the script, its
    file, its binding or its section, and the names of its file stand only where a step writes it or a judge is told
    to leave it closed;
  - it is information only: no gap, no warning, no halt, and a failure is one line of the report;
  - its command reads the files coverage-check.md §2 writes, and gives the script each flag it takes;
  - what the docs promise of it: the judges decide, agreement proves nothing, nothing leaves the machine, and the
    file is internal.

The second half runs the step's command as it stands, on a passed, a failed and a blocked run, and shows that nothing
that follows moves: not with the comparator's file and section, not with a junk file in its place, not when the script
exits 1. It also shows that the script's stdout tells the run no answer, that a batch left out or given twice is no
agreement, that a failed later pass leaves one section and no file, and that Rename Skill and Drop Skill take the file
for SKF's own."""

from __future__ import annotations

import hashlib
import json
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SKILL = REPO / "skills" / "skf-test-skill"
REFS = SKILL / "references"
SCRIPTS = SKILL / "scripts"
SHARED = REPO / "skills" / "bmod-skf" / "scripts"
SCRIPT = SCRIPTS / "compare-signatures.py"

STEP, AFTER = "**Compare the signatures by script (shadow).**", "**Enforce step completeness.**"
HEADING = "## Signature Comparator (shadow)"
COMMAND = ('uv run "{compareSignaturesScript}" run --plan "{run_dir}/signature-plan.json" --extraction '
           '"{run_dir}/extract-full.json" --source-root "{source_path}" --run-id "{run_id}" --results '
           '"{run_dir}/signatures-<n>.txt" --report "{outputFile}" --output "{signatureShadowFile}"')
NEVER_OPEN = ("A judge opens no record of an earlier test run, wherever it lies, the source tree included: no test report, "
              "no `test-findings-*.json`, `claims-ledger-*.json`, `signature-shadow-*.json` or "
              "`skf-test-skill-result-*.json` file, and no other run's folder under `_bmad-output/.skf-run/`.")
# A step that starts a subagent, an agent or a judge: a verb that gives one work (start, spawn, dispatch, delegate,
# launch, hand, ask, send, call, use, let, run) before it, one of them as the subject of a sentence, or the tool that
# starts one. A sentence that says it in other words still passes: the mutants below list the ones it finds.
STARTS = re.compile(r"\b(?:[Ss]tart|[Ss]pawn|[Dd]ispatch|[Rr]e-?dispatch|[Dd]elegate|[Ll]aunch|[Hh]and|[Aa]sk|[Ss]end|[Cc]all|"
                    r"[Uu]se|[Ll]et|[Rr]un)\w*\b[^.\n]{0,60}?\b(?:sub-?agents?|agents?|judges?)\b"
                    r"|\b(?:[Aa]n?|[Oo]ne|[Aa]nother|[Ee]ach)\s+(?:sub-?agent|agent|judge)\b|\b[Ss]ub-?agents?\s+(?!of\b)\w+"
                    r"|\bAgent (?:call|tool)\b|\bTask tool\b")
# Each name of the comparator a step could use: its script, its file, their bindings and its section, in any case.
ITS_NAMES = re.compile(r"compare-signatures|compareSignaturesScript|signatureShadowFile|signature comparator|comparator's"
                       r"|shadow (?:file|section)", re.I)
DOCS = {"doc:verifying-a-skill": REPO / "docs" / "verifying-a-skill.md", "doc:STABILITY": REPO / "docs" / "_internal" / "STABILITY.md",
        "doc:architecture": REPO / "docs" / "architecture.md", "doc:ROADMAP": REPO / "ROADMAP.md"}
# The release note. tools/changes.js keeps a fragment after the release and refuses an edit to it then, so it is pinned
# while it is there.
FRAGMENT = REPO / "changes" / "signature-comparator-shadow.yaml"


def _read(path: Path) -> str:
    return path.read_bytes().decode("utf-8").replace("\r\n", "\n")


def _texts() -> dict[str, str]:
    """Each file a Test Skill run reads as text, by its name without the ending, and the docs that tell users of the
    comparator (`doc:`), which no run reads."""
    paths = [*REFS.glob("*.md"), *(SKILL / "assets").glob("*.md"), SKILL / "SKILL.md"]
    return {path.stem: _read(path) for path in paths} | {
        "shared-health-check": _read(SHARED / "shared" / "health-check.md")} | {key: _read(path) for key, path in DOCS.items()} | {
        "doc:fragment": _read(FRAGMENT) if FRAGMENT.exists() else ""}


def _run_texts(t: dict[str, str]) -> dict[str, str]:
    return {name: text for name, text in t.items() if not name.startswith("doc:")}


def _flow(text: str) -> str:
    return " ".join(text.split())


def _step(t: dict[str, str]) -> str:
    return t["report"].partition(STEP)[2].partition(AFTER)[0]


def _missing(text: str, *parts: str) -> list[str]:
    return [f"not said: {part}" for part in parts if part not in text]


# ─── The rules ────────────────────────────────────────────────────────────


def place_findings(t: dict[str, str]) -> list[str]:
    report = t["report"]
    order = [report.find(part) for part in ("### 4c. ", "**Run the claim checks (advisory).**",
                                            "**Judge the claims (advisory).**", STEP, COMMAND, AFTER)]
    found = [] if -1 not in order and order == sorted(order) else [f"the step is out of its place: {order}"]
    later = {"report": report.partition(STEP)[2], "health-check": t["health-check"],
             "shared-health-check": t["shared-health-check"]}
    found += [f"{name}.md starts a subagent after it: {start.group()}" for name, text in later.items()
              for start in STARTS.finditer(text)]
    if not STARTS.search(report.partition(STEP)[0]):
        found.append("the pattern finds no subagent where report.md starts one")
    skips = re.findall(r"go on to \*\*([^*]+)\*\*", report.partition(STEP)[0].partition("### 4c. ")[2])
    if skips != ["Compare the signatures by script (shadow)"] * 2:
        found.append(f"a step before it goes on to {skips}")
    return found


def named_findings(t: dict[str, str]) -> list[str]:
    t = _run_texts(t)
    found = [f"{name}.md names the script" for name, text in t.items()
             if name != "report" and re.search("compare-signatures|compareSignaturesScript", text)]
    # Outside its step, report.md binds the two names in its frontmatter and nothing else; the contract's Outputs row
    # names the section as users see it.
    elsewhere = {name: text for name, text in t.items() if name != "invocation-contract"} | {
        "invocation-contract": re.sub(r"(?m)^\| \*\*Outputs\*\* \|.*$", "", t["invocation-contract"]),
        "report": re.sub(r"(?m)^(?:compareSignaturesScript|signatureShadowFile): '[^'\n]*'$", "",
                         t["report"].partition(STEP)[0] + t["report"].partition(STEP)[2].partition(AFTER)[2])}
    found += [f"{name}.md names it outside its step: {sorted(set(names))}" for name, text in elsewhere.items()
              if (names := ITS_NAMES.findall(text))]
    places = {name: re.findall(r"[^\n]*signature-shadow-[^\n]*", text) for name, text in t.items()}
    places = {name: lines for name, lines in places.items() if lines}
    allowed = {"report": "signatureShadowFile: '{forge_version}/signature-shadow-{run_id}.json'",
               "signature-comparison-rules": "Every signature judge compares by these rules: ",
               "inventory-contract": "The reader of coverage-check.md §1, ", "invocation-contract": "| **Outputs** | "}
    found += [f"{name}.md names the file in {len(lines)} places" for name, lines in places.items()
              if len(lines) != 1 or not lines[0].startswith(allowed.get(name, "\n"))]
    found += [f"{name}.md does not name the file" for name in allowed if name not in places]
    return found


def closed_findings(t: dict[str, str]) -> list[str]:
    rules, contract = t["signature-comparison-rules"], t["inventory-contract"]
    found = _missing(rules.partition("\n## ")[0].split("\n\n")[1], NEVER_OPEN + " Where the source tree holds such a file "
                     "or folder, leave it out of your searches.")
    found += _missing(contract.split("\n\n")[1], "It never opens another run's folder under `_bmad-output/.skf-run/`, a test "
                      "report, a `test-findings-*.json` or `claims-ledger-*.json` ledger, a `signature-shadow-*.json` file or "
                      "a `skf-test-skill-result-*.json` file, so its inventory reads the skill alone.")
    # The claims judge is kept out of whole folders, which hold all of these.
    found += _missing(t["claim-judge-rules"], "Open nothing else under the folders your prompt excludes, the skills folder, "
                      "the forge data folder and `_bmad-output/`: their reports and ledgers hold earlier readings.")
    return found


def advice_findings(t: dict[str, str]) -> list[str]:
    step = _step(t)
    found = _missing(_flow(step), "Every subagent of the run has answered, or was given up on as SKILL.md's Workflow Rules "
                     "say, and none reads its result.",
                     "Skip it and write nothing unless `{run_dir}` holds `signature-plan.json`, "
                     "`extract-full.json` and `signatures-1.txt`; a blocked run that holds them does it too.",
                     "A script compares each documented signature with the extracted one, beside what the judges answered.",
                     "It is information only: nothing it finds is a gap or a warning, and it changes no score, verdict, hard "
                     "gate, frontmatter field or exit code.",
                     "It compares for 30 seconds at most and leaves the forms it did not reach undecided, so it ends on its "
                     "own even where a timeout cannot stop it.",
                     "Run it from `{project-root}` with a bounded timeout (default 60s) and one `--results` per batch of the "
                     "plan, in batch order, a batch that was judged again or given in its judge's prompt included "
                     "(`{compareSignaturesScript}` resolves relative to the skill root):",
                     f"Exit 0: it wrote the `{HEADING}` section at the end of `{{outputFile}}` (in place of one an earlier "
                     "pass wrote) and `{signatureShadowFile}`.",
                     "Act on neither, and name neither in §6.",
                     "Any other exit, a timeout, or no JSON never halts the run: write that heading and the line `Not run: {its "
                     'first stderr line that holds "error:", else its exit code or "timed out"}.` at the end of '
                     "`{outputFile}`, in place of that section when it is there, with `{project-root}` written `.` and the "
                     "home folder `~` wherever that line names them (uv's own `error:` line names the script's path), remove "
                     "`{signatureShadowFile}` when it is there, record no warning, and go on.")
    # What a reader of the step's file sees first: its goal and the binding's comment.
    goal = _flow(t["report"].partition("## STEP GOAL:")[2].partition("\n## ")[0])
    found += _missing(goal, "compares the signatures by script beside the judges, checks that every stage ran")
    found += _missing(t["report"].split("\n---\n")[0], "# §4c's last script before its checks: it compares the documented "
                      "signatures\n# beside the judges, who decide, and keeps what it found for the maintainers.\n"
                      "compareSignaturesScript: ")
    found += [f"the step speaks of {word}" for word in ("HALT", "halt_reason", "{ledgerFile}", "{emitEnvelopeHelper}",
                                                        "warning.txt", "stepsCompleted") if word in step]
    if re.search("[Ss]ignature[ -](?:[Cc]omparator|shadow)|signatureShadowFile", t["report"].partition("### 6. ")[2]):
        found.append("the final message names it")
    return found


def promise_findings(t: dict[str, str]) -> list[str]:
    """What the docs promise users of it, each where its reader looks: the judges decide, agreement proves nothing,
    nothing leaves the machine, and the file and section are internal."""
    guide = _flow(t["doc:verifying-a-skill"].partition("\n## Signatures compared by script (shadow)\n")[2].partition("\n## ")[0])
    found = _missing(guide, "It is on trial: the judges still decide.",
                     "**What you see.** When a run's signature judges compared the batches of its plan (not in the fallback "
                     "per-file scan), the test report has a **Signature Comparator (shadow)** section.",
                     "Nothing in the section is a gap, and it changes no score, verdict, warning, hard gate or exit code.",
                     "Agreement is no proof that a signature is right: the script starts from the declaration that Test Skill "
                     "picked for the judge, so a wrong pick misleads both.",
                     "When only one of the two says mismatch, read the declaration before you change the skill: either can be "
                     "wrong.",
                     "The file is internal, so its format can change in any release.",
                     "Nothing is sent anywhere: the file stays on your machine, and no workflow reads it.")
    outputs = "".join(re.findall(r"(?m)^\| \*\*Outputs\*\* \|.*$", t["invocation-contract"]))
    found += _missing(outputs, "on a run whose signature judges compared the batches of its plan (coverage-check.md §2, not "
                      "the fallback per-file scan), `signature-shadow-{run_id}.json` in `{forge_version}/`, what a script made "
                      "of the same signatures, an internal file whose format can change in any release (none when the "
                      "report's Signature Comparator (shadow) section says `Not run`: the run removes it then, and a script "
                      "that outlives its killed `uv` writes nothing, save in the instant before its last renames or on "
                      "Windows, where it cannot tell);")
    internal = t["doc:STABILITY"].partition("\n## @internal")[2].partition("\n## ")[0]
    found += _missing(internal, "\n- **The signature comparator's file, `signature-shadow-{run_id}.json` in a version's forge "
                      "folder, and its section of the test report**: what a script made of the signatures the judges "
                      "compared, beside them and on trial. The file's format, its codes and the section's text can change in "
                      "any release. No score or verdict reads them.\n")
    found += _missing(t["doc:architecture"], "\n    ├── signature-shadow-{run_id}.json         # What a script made of the "
                      "signatures the judges compared; no score reads it\n")
    found += _missing(t["doc:ROADMAP"], "In 14.2 it runs beside the judges and the report says how often they agree. The "
                      "judges still decide the score.")
    if FRAGMENT.exists():
        found += _missing(_flow(t["doc:fragment"]), "When the signature judges compared the batches of coverage-check's plan "
                          "(not in the fallback per-file scan), the test report has a new `Signature Comparator (shadow)` "
                          "section", "The judges still decide: the script moves no score, gap, verdict, warning, hard gate or "
                          "exit code, starts no model and sends nothing anywhere", "Agreement is no proof that a signature is "
                          "right.", "an internal file whose format can change.")
    return found


def command_findings(t: dict[str, str]) -> list[str]:
    fences = re.findall(r"```bash\n(.*?)\n```", _step(t), re.S)
    found = [] if fences == [COMMAND] else [f"the step's command is {fences}"]
    # What coverage-check.md §2 writes is what the command reads.
    for name in ("extract-full.json", "signature-plan.json"):
        found += _missing(t["coverage-check"], f'--output "{{run_dir}}/{name}"')
    found += _missing(t["coverage-check"], "Write {run_dir}/signatures-<n>.txt, then return that path.")
    front = t["report"].split("\n---\n")[0]
    found += _missing(front, "compareSignaturesScript: 'scripts/compare-signatures.py'\n",
                      "signatureShadowFile: '{forge_version}/signature-shadow-{run_id}.json'\n")
    return found


RULES = (place_findings, named_findings, closed_findings, advice_findings, promise_findings, command_findings)


@pytest.mark.parametrize("rule", RULES, ids=lambda rule: rule.__name__)
def test_the_step_texts_hold_the_rule(rule):
    assert rule(_texts()) == []


def _claims_judge_after_it(text: str) -> str:
    """report.md with the claims judge's whole block moved after the step, as a later lane could put it."""
    claims = "**Judge the claims (advisory).** "
    head, rest = text.split(claims, 1)
    block, rest = rest.split(STEP, 1)
    step, tail = rest.split(AFTER, 1)
    return f"{head}{STEP}{step}{claims}{block}{AFTER}{tail}"


LATER = "**Check the report sections.** "
# (rule, file, the text to change, what it becomes), or (rule, file, None, a change of the whole text)
MUTANTS = {
    "a run without the claims judge skips it": (
        place_findings, "report", "Otherwise go on to **Compare the signatures by script (shadow)**: nothing here",
        "Otherwise go on to **Enforce step completeness**: nothing here"),
    "a run whose claims judge did not run skips it": (
        place_findings, "report", "to none and go on to **Compare the signatures by script (shadow)**.",
        "to none and go on to **Enforce step completeness**."),
    "a later step starts a judge": (
        place_findings, "report", "**Check the report sections.** ", "Then start one more judge.\n\n**Check the report "
        "sections.** "),
    "the health check starts a subagent": (
        place_findings, "shared-health-check", "\n## ", "\nDispatch a second subagent.\n\n## "),
    "the claims judge comes after it": (place_findings, "report", None, _claims_judge_after_it),
    "the claims judge's heading changes": (
        place_findings, "report", "**Judge the claims (advisory).** ", "**Judge the claims.** "),
    **{f"a later step says: {words}": (place_findings, "report", LATER, f"{words}\n\n{LATER}") for words in (
        "Start subagents to read each gap again.", "Spawn subagents in parallel.", "Delegate the gaps to a subagent.",
        "Delegate the gaps §1 found, in one batch, to a subagent.", "Re-dispatch the §2 judges once.",
        "Launch one subagent.", "A subagent reads each gap again.", "Hand the gaps to a judge.",
        "One subagent judges the gaps.", "Subagents judge the gaps again.", "Ask one more judge.",
        "Run the signature judge of coverage-check.md §2 again.", "Send the gaps to a judge.",
        "Start one sub-agent per gap.", "Spawn an agent per gap.", "Call the Agent tool once more.",
        "Use the Task tool for each gap.", "Let a second judge read them.")},
    "a later step reads its file by its binding": (
        named_findings, "report", LATER, f"Read `{{signatureShadowFile}}` and add each `scriptOnly` item to the gap "
        f"ledger.\n\n{LATER}"),
    **{f"a later step names it: {words}": (named_findings, "report", LATER, f"{words}\n\n{LATER}") for words in (
        "Read the comparator's file and add its items.", "Read the shadow section and add its items.",
        "Add what the signature comparator found.")},
    "the claims judge is given its file": (
        named_findings, "report", "**Judge the claims (advisory).** ", "**Judge the claims (advisory).** Give it the shadow "
        "file of the last run. "),
    "the claims judge is told its section": (
        named_findings, "report", "**Judge the claims (advisory).** ", "**Judge the claims (advisory).** Tell it what the "
        "Signature Comparator (shadow) section says. "),
    "another reference binds the script": (
        named_findings, "coverage-check", "\n## ", "\nBind `{compareSignaturesScript}` first.\n\n## "),
    "another step runs it": (named_findings, "score", "\n## ", "\nRun `scripts/compare-signatures.py`.\n\n## "),
    "another step reads its file": (
        named_findings, "coverage-check", "\n## ", "\nLoad `signature-shadow-*.json` first.\n\n## "),
    "a judge may open the file": (closed_findings, "signature-comparison-rules", ", `signature-shadow-*.json` or", " or"),
    "a judge may open the ledger": (closed_findings, "signature-comparison-rules", "`claims-ledger-*.json`, ", ""),
    "a judge may open one in the source tree": (
        closed_findings, "signature-comparison-rules", ", wherever it lies, the source tree included", ""),
    "a judge may search the source tree's records": (
        closed_findings, "signature-comparison-rules", " Where the source tree holds such a file or folder, leave it out "
        "of your searches.", ""),
    "the reader may open the file": (closed_findings, "inventory-contract", ", a `signature-shadow-*.json` file or", " or"),
    "the claims judge may open the folder": (closed_findings, "claim-judge-rules", ", the forge data folder and", " and"),
    "a run with no plan writes a section": (
        advice_findings, "report", "Skip it and write nothing unless", "Say `not run` in the report unless"),
    "a blocked run skips it": (advice_findings, "report", "; a blocked run that holds them does it too", ""),
    "what it finds is a gap": (advice_findings, "report", "is a gap or a warning", "is more than an Info gap"),
    "it may take as long as it likes": (
        advice_findings, "report", "a bounded timeout (default 60s) and one `--results` per", "one `--results` per"),
    "the main thread acts on it": (advice_findings, "report", "Act on neither, and name neither in §6.", ""),
    "a judge may still be at work": (
        advice_findings, "report", "Every subagent of the run has answered, or was given up on as SKILL.md's Workflow Rules "
        "say, and none reads its result. ", ""),
    "a judge given up on may read it": (
        advice_findings, "report", ", or was given up on as SKILL.md's Workflow Rules say, and none reads its result",
        " by now, so no judge can read its result"),
    "the step says not what it does": (
        advice_findings, "report", "A script compares each documented signature with the extracted one, beside what the "
        "judges answered. ", ""),
    "it may compare for as long as it likes": (
        advice_findings, "report", "It compares for 30 seconds at most and leaves the forms it did not reach undecided, so "
        "it ends on its own even where a timeout cannot stop it. ", ""),
    "the script's path is not said to be the skill's": (
        advice_findings, "report", " (`{compareSignaturesScript}` resolves relative to the skill root)", ""),
    "an earlier pass's section is kept": (
        advice_findings, "report", "`{outputFile}` (in place of one an earlier pass wrote) and `{signatureShadowFile}`",
        "`{outputFile}` and `{signatureShadowFile}`"),
    "the run does not know it wrote the file": (
        advice_findings, "report", " and `{signatureShadowFile}`. Act on neither", ". Act on neither"),
    "the failure line names the project and the home folder": (
        advice_findings, "report", ", with `{project-root}` written `.` and the home folder `~` wherever that line names "
        "them (uv's own `error:` line names the script's path)", ""),
    "a failed pass keeps the earlier file": (
        advice_findings, "report", "remove `{signatureShadowFile}` when it is there, ", ""),
    "the goal says it replaces the judges": (
        advice_findings, "report", "compares the signatures by script beside the judges, checks",
        "compares the signatures by script in place of the judges, checks"),
    "its binding's comment says it decides": (
        advice_findings, "report", "# beside the judges, who decide, and keeps", "# in place of the judges, and keeps"),
    "agreement is proof": (
        promise_findings, "doc:verifying-a-skill", "Agreement is no proof that a signature is right",
        "Agreement is proof that a signature is right"),
    "the file is sent": (
        promise_findings, "doc:verifying-a-skill", "Nothing is sent anywhere: the file stays on your machine",
        "The file is sent to the maintainers"),
    "the script decides": (
        promise_findings, "doc:verifying-a-skill", "It is on trial: the judges still decide.", "The script decides the score."),
    "the section is a gap": (
        promise_findings, "doc:verifying-a-skill", "Nothing in the section is a gap, and it", "It"),
    "either cannot be wrong": (
        promise_findings, "doc:verifying-a-skill", "read the declaration before you change the skill: either can be wrong.",
        "trust the script."),
    "the file's format is kept": (
        promise_findings, "doc:verifying-a-skill", "The file is internal, so its format can change in any release. Nothing is "
        "sent", "Its format is stable. Nothing is sent"),
    "the contract calls the file stable": (
        promise_findings, "invocation-contract", "what a script made of the same signatures, an internal file whose format "
        "can change in any release", "what a script made of the same signatures, a stable contract file"),
    "every run writes the file": (
        promise_findings, "invocation-contract", "on a run whose signature judges compared the batches of its plan "
        "(coverage-check.md §2, not the fallback per-file scan), `signature-shadow", "on every run, `signature-shadow"),
    "a killed uv may write it": (
        promise_findings, "invocation-contract", ", and a script that outlives its killed `uv` writes nothing, save in the "
        "instant before its last renames or on Windows, where it cannot tell", ""),
    "the file is covered by SemVer": (
        promise_findings, "doc:STABILITY", "\n- **The signature comparator's file, `signature-shadow-{run_id}.json`",
        "\n- **The comparator's file, `signature-shadow-{run_id}.json`"),
    "the tree leaves the file out": (
        promise_findings, "doc:architecture", "\n    ├── signature-shadow-{run_id}.json         # What a script made of the "
        "signatures the judges compared; no score reads it", ""),
    "the guide shows the section on every run": (
        promise_findings, "doc:verifying-a-skill", "When a run's signature judges compared the batches of its plan (not in "
        "the fallback per-file scan),", "When a run's judges compared signatures from its plan,"),
    "the release note shows the section on every run": (
        promise_findings, "doc:fragment", "When the signature judges compared the batches of coverage-check's plan (not in "
        "the fallback per-file scan), ", "When judges compared signatures, "),
    "the release note says agreement proves": (
        promise_findings, "doc:fragment", "Agreement is no proof that a signature is right.",
        "Agreement shows a signature is right."),
    "the release note says the script decides": (
        promise_findings, "doc:fragment", "The judges still decide: the script moves no score",
        "The script decides: it moves the score"),
    "the release note says the file is stable": (
        promise_findings, "doc:fragment", "an internal file whose format can change.", "a file whose format is stable."),
    "the roadmap says the script decides": (
        promise_findings, "doc:ROADMAP", "The judges still decide the score.", "The script decides the score."),
    "a failure halts": (
        advice_findings, "report", "never halts the run: write that heading", "HALTs: write that heading"),
    "a failure is a warning": (advice_findings, "report", "record no warning, and go on", "record it, and go on"),
    "the final message tells it": (
        advice_findings, "report", "**Report saved to:** ", "See the Signature Comparator section.\n\n**Report saved to:** "),
    "it reads another plan": (command_findings, "report", 'run --plan "{run_dir}/signature-plan.json"',
                              'run --plan "{run_dir}/plan.json"'),
    "the plan has another name": (command_findings, "coverage-check", '--output "{run_dir}/signature-plan.json"',
                                  '--output "{run_dir}/plan.json"'),
}


@pytest.mark.parametrize("name", MUTANTS)
def test_each_mutant_is_found(name):
    rule, file, old, new = MUTANTS[name]
    texts = _texts()
    if old is None:
        changed = new(texts[file])
        assert changed != texts[file], name
        texts[file] = changed
    else:
        assert old in texts[file], (file, old)
        texts[file] = texts[file].replace(old, new, 1)
    assert rule(texts), f"{rule.__name__} misses: {name}"


def test_the_knowledge_file_and_the_inventory_say_who_writes_the_file():
    """A run whose judges compared signatures writes it, so neither says that a later release will."""
    paths = _read(SHARED / "knowledge" / "version-paths.md")
    inventory = _read(SHARED / "skf-skill-inventory.py")
    comment = inventory.partition("TEST_FINDINGS_RE = ")[2].partition("LATER_TEST_FILES_RE = ")[0]
    assert ("`signature-shadow-{run_id}.json` is what test-skill's signature comparator, a script on trial, made of the "
            "signatures the run's judges compared: a run whose signature judges compared the batches of its plan writes it "
            "there (the fallback per-file scan does not), and no workflow reads it.") in paths
    assert "what its signature comparator made of the signatures the run's judges\n# compared" in comment
    assert "later 14.x" not in paths + comment


def test_the_step_and_the_guide_say_the_script_s_budget():
    """The script stops comparing after BUDGET seconds: the step's sentence and the guide's say the same number."""
    budget = re.search(r"(?m)^BUDGET = (\d+) ", _read(SCRIPT))[1]
    assert f"It compares for {budget} seconds at most" in _step(_texts())
    assert f"one it did not reach in {budget} seconds" in _read(DOCS["doc:verifying-a-skill"])
    assert int(budget) <= 60 // 2, "the step's timeout (60s) leaves it room to read and write"


def test_the_command_gives_the_script_each_flag_it_takes():
    flags = set(re.findall(r'"(--[a-z-]+)"', _read(SCRIPT).partition("def main(")[2]))
    assert flags == set(re.findall(r" (--[a-z-]+) ", COMMAND))


# ─── The step, run ────────────────────────────────────────────────────────

RUN_ID = "20261221T101501Z-0a1b2c3d"
RUNS = ("pass", "fail", "blocked")
SOURCE = {"pkg/a.py": "def same(a: int, b: str = 'x') -> bool:\n    return True\n\n\ndef judge_says(a: int) -> int:\n"
                      "    return a\n\n\ndef unsure(a: int) -> int:\n    return a\n",
          "pkg/b.py": "def script_says(a: int, b: int) -> int:\n    return a\n\n\nclass Undecided:\n"
                      "    def __init__(self, a: int):\n        self.a = a\n"}
# name -> its file and line, what the skill documents, and what the extraction records
NAMES = {"same": ("pkg/a.py", 1, "a: int, b: str = 'x'", "bool"), "judge_says": ("pkg/a.py", 5, "a: int", "int"),
         "unsure": ("pkg/a.py", 9, "a: int", "int"), "script_says": ("pkg/b.py", 1, "a: int", "int"),
         "Undecided": ("pkg/b.py", 5, "a: int", None)}
CELLS = {"forms": 5, "bothMatch": 1, "bothMismatch": 0, "judgeOnly": 1, "scriptOnly": 1, "judgeUnsure": 1, "undecided": 1}


def _python(script: Path, *args, stdin: str | None = None, code: int = 0) -> str:
    done = subprocess.run([sys.executable, str(script), *map(str, args)], input=stdin, capture_output=True, text=True,
                          encoding="utf-8")
    assert done.returncode == code, (script.name, done.stdout, done.stderr)
    return done.stdout


class Run:
    """A Test Skill run at the point where report.md §4c reaches the comparator: the plan is the scorer's own, the two
    judges have answered, and the report holds its six sections and the claim checks'."""

    def __init__(self, root: Path, kind: str):
        self.root, self.kind = root, kind
        self.source, self.forge, self.skills = root / "src tree", root / "forge-data", root / "skills"
        self.version = self.forge / "demo" / "1.0.0"
        self.package = self.skills / "demo" / "1.0.0" / "demo"
        self.run = root / "_bmad-output" / ".skf-run" / f"skf-test-skill-{RUN_ID}"
        self.shadow = self.version / f"signature-shadow-{RUN_ID}.json"
        for name, text in SOURCE.items():
            self.put(self.source / name, text)
        self.put(self.package / "SKILL.md", "---\nname: demo\ndescription: A demo.\n---\n# Demo\n")
        self.put(self.package / "metadata.json", json.dumps({
            "name": "demo", "version": "1.0.0", "skill_type": "single", "generation_date": "2026-12-20T09:00:00Z",
            "tool_versions": {"skf": "14.2.0"}}))
        self.put(self.version / "provenance-map.json", "{}")
        self._judged()
        self.findings = self.version / f"test-findings-{RUN_ID}.json"
        gap = {"category": "signature-mismatch", "title": "judge_says", "source": "SKILL.md:7", "issue": "It takes more.",
               "remediation": "Write the source's form.", "export": "judge_says",
               "severity": "Critical" if kind == "blocked" else "Low"}
        _python(SCRIPTS / "gap-ledger.py", "append", "--ledger", self.findings, "--stage", "coverage-check",
                stdin=json.dumps([gap]))
        gaps = _python(SCRIPTS / "gap-ledger.py", "render", "--ledger", self.findings, "--heading")
        score = {"pass": 84, "fail": 61, "blocked": None}[kind]
        front = {"workflowType": "'test-skill'", "skillName": "'demo'", "runId": f"'{RUN_ID}'", "testMode": "'naive'",
                 "skillDir": f"'{self.package.as_posix()}'", "hardGate": "'blocked'" if score is None else "'passed'",
                 "analysisConfidence": "'full'", "workspaceDrift": "'ok'", "threshold": "'80%'",
                 "testResult": "'pass'" if kind == "pass" else "'fail'", "score": f"'{score}%'" if score else "''",
                 "stepsCompleted": "['init']"}
        headings = _read(SKILL / "assets" / "report-headings.txt").splitlines()
        self.report = self.version / f".skf-test-report-demo-{RUN_ID}.md"
        self.put(self.report, "---\n" + "".join(f"{key}: {value}\n" for key, value in front.items())
                 + "---\n# Test Report: demo\n\n" + "".join(f"{line}\n\nText.\n\n" for line in headings[:-1]) + gaps
                 + "\n\n## Claim Checks (advisory)\n\nNo claim-check findings.\n")
        if score:
            self.put(self.run / "score.json", json.dumps({
                "result": kind.upper(), "totalScore": score, "threshold": 80, "activeCategories": ["exportCoverage"]}))
        front_matter = dict(re.findall(r"^(\w+): '([^']*)'$", _texts()["report"].split("\n---\n")[0], re.M))
        self.values = {"{compareSignaturesScript}": (SKILL / front_matter["compareSignaturesScript"]).as_posix(),
                       "{signatureShadowFile}": front_matter["signatureShadowFile"], "{outputFile}": self.report.as_posix(),
                       "{run_dir}": self.run.as_posix(), "{source_path}": self.source.as_posix(),
                       "{forge_version}": self.version.as_posix(), "{run_id}": RUN_ID}

    def _judged(self) -> None:
        """The run's signature files: the plan by score-signatures.py, in two batches, and the two judges' answers."""
        self.put(self.run / "inventory.json", json.dumps({"exports": [
            {"name": name, "kind": "class" if name == "Undecided" else "function", "params": params, "description": "",
             **({"return_type": returns} if returns else {})} for name, (_, _, params, returns) in NAMES.items()],
            "cross_check_mismatches": []}))
        lines = {name: text.splitlines() for name, text in SOURCE.items()}
        self.put(self.run / "surface.json", json.dumps({
            "exports": [{"name": name, "kind": "class" if name == "Undecided" else "function", "file": file, "line": line,
                         "signatureLine": lines[file][line - 1], "origin": "extraction"}
                        for name, (file, line, _, _) in NAMES.items()], "sets": {"all": [*NAMES], "root": [*NAMES]}}))
        recorded = {"same": ["a", "b"], "judge_says": ["a"], "unsure": ["a"], "script_says": ["a", "b"], "Undecided": None}
        self.put(self.run / "extract-full.json", json.dumps({"exports": [
            {"export_name": name, "export_type": "class" if name == "Undecided" else "function", "source_file": file,
             "source_line": line, "signature": lines[file][line - 1], "return_type": returns,
             "params": recorded[name] and [{"name": param} for param in recorded[name]]}
            for name, (file, line, _, returns) in NAMES.items()]}))
        plan = self.run / "signature-plan.json"
        _python(SCRIPTS / "score-signatures.py", "plan", "--inventory", self.run / "inventory.json", "--surface",
                self.run / "surface.json", "--skill-dir", self.package, "--output", plan)
        data = json.loads(plan.read_text(encoding="utf-8"))
        assert sorted(check["name"] for file in data["files"] for check in file["checks"]) == sorted(NAMES)
        data["batches"] = [{"files": [file["file"]], "checks": len(file["checks"])} for file in data["files"]]
        self.put(plan, json.dumps(data))
        mismatch = {"name": "judge_says", "line": 5, "source_sig": "(a: int) -> int", "documented_sig": "(a: int)",
                    "issue": "It takes more."}
        open_reading = {"export": "unsure", "at": None, "rule": "No sentence settles it.", "reading": "a match",
                        "other_gap": "a Critical mismatch"}
        for number, answer in enumerate(({"file": "pkg/a.py", "signature_mismatches": [mismatch], "undecided": [open_reading]},
                                         {"file": "pkg/b.py", "signature_mismatches": [], "undecided": []}), 1):
            self.put(self.run / f"signatures-{number}.txt", json.dumps([answer]))

    @staticmethod
    def put(path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))

    def compare(self, numbers=None) -> subprocess.CompletedProcess:
        """The step's command as report.md spells it, one `--results` per batch of the plan (or these batches' files)."""
        batches = json.loads(_read(self.run / "signature-plan.json"))["batches"]
        numbers = numbers or range(1, len(batches) + 1)
        line = COMMAND
        for name, value in (*self.values.items(), *self.values.items()):    # twice: a value may hold a name
            line = line.replace(name, value)
        words = shlex.split(line)                       # the filled line, as a shell splits it: a path may hold a space
        at = words.index("--results")
        words[at:at + 2] = [text for number in numbers for text in ("--results", words[at + 1].replace("<n>", str(number)))]
        assert words[:2] == ["uv", "run"] and not re.search(r"[{}<>]", " ".join(words)), words
        return subprocess.run([sys.executable, *words[2:]], cwd=self.root, capture_output=True, text=True, encoding="utf-8")

    def install(self) -> None:
        """The skill's own folder under the project's, whose path holds a space."""
        copy = self.root / "my skills" / "skf-test-skill"
        for folder in ("scripts", "references"):
            shutil.copytree(SKILL / folder, copy / folder, ignore=shutil.ignore_patterns("__pycache__"))
        script = Path(self.values["{compareSignaturesScript}"]).relative_to(SKILL)
        self.values["{compareSignaturesScript}"] = (copy / script).as_posix()

    def shadow_step(self) -> subprocess.CompletedProcess:
        """The step: the command, and on any exit but 0 what report.md has the run do: the heading and its line, in place
        of the section an earlier pass wrote (the report's last), and no file of its own. A script that fails has
        written nothing: the report and an earlier pass's file are as they were until the step changes them."""
        report, earlier = _read(self.report), self.shadow.read_bytes() if self.shadow.exists() else None
        done = self.compare()
        if done.returncode:
            assert _read(self.report) == report, "the script changed the report and failed"
            assert (self.shadow.read_bytes() if self.shadow.exists() else None) == earlier, "the script wrote its file and failed"
            reason = next(line for line in done.stderr.splitlines() if "error:" in line)
            kept = _read(self.report).partition(f"\n{HEADING}\n")[0].rstrip("\n")
            self.put(self.report, f"{kept}\n\n{HEADING}\n\nNot run: {reason}.\n")
            self.shadow.unlink(missing_ok=True)
        return done

    def files(self) -> dict[str, str]:
        return {path.relative_to(self.root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                for path in self.root.rglob("*") if path.is_file()}

    def finish(self) -> dict:
        """All that follows the step: the report's section check, the payload, the publication, the result line and its two
        files, then what Export Skill and Update Skill read of the run. Each command must exit 0."""
        lines = _read(self.report).splitlines()
        counts = {line: lines.count(line) for line in _read(SKILL / "assets" / "report-headings.txt").splitlines()}
        assert set(counts.values()) == {1} and lines.count("# Test Report: demo") == 1, counts
        assert not [line for line in lines if line.startswith("<!-- Populated by")]
        published, context = self.version / f"test-report-demo-{RUN_ID}.md", self.run / "result-context.json"
        gate = _python(SCRIPTS / "hard-gate.py", "check", "--ledger", self.findings, "--skill-name", "demo", "--report-path",
                       self.report, "--require-stage", "coverage-check")
        score = [] if self.kind == "blocked" else ["--score", self.run / "score.json"]
        built = json.loads(_python(SCRIPTS / "build-result-context.py", "--report", self.report, "--report-path", published,
                                   "--ledger", self.findings, *score, "--output", context))
        self.report.rename(published)
        emitted = subprocess.run(
            [sys.executable, str(SHARED / "skf-emit-result-envelope.py"), "emit", "--workflow", "skf-test-skill",
             "--run-dir", str(self.run), "--result-dir", str(self.version), "--target", built["target"]],
            input=_read(context), capture_output=True, text=True, encoding="utf-8")
        assert emitted.returncode == 0, emitted.stderr
        [line] = [line for line in (emitted.stdout + emitted.stderr).splitlines() if line.startswith("SKF_TEST_RESULT_JSON: ")]
        results = sorted(self.version.glob("skf-test-skill-result-*.json"))
        assert len(results) == 2
        found = _python(SHARED / "skf-find-test-report.py", "find", "--forge-data-folder", self.forge, "--skill-name", "demo",
                        "--version", "1.0.0")
        parse = [_python(SHARED / "skf-parse-gaps.py", "parse", "--report", published, *more)
                 for more in (("--ledger", self.findings), ())]
        given = {"gate": json.loads(gate), "payload": json.loads(_read(context)), "built": built,
                 "line": json.loads(line.partition(": ")[2]), "results": [json.loads(_read(path)) for path in results],
                 "ledger": json.loads(_read(self.findings)), "found": json.loads(found),
                 "gaps": [json.loads(text) for text in parse]}
        return self.named(given)

    def named(self, value):
        """The value with this run's folder as `<root>` and no time of day, so that two runs compare."""
        if isinstance(value, dict):
            return {key: self.named(item) for key, item in value.items() if key not in ("timestamp", "result_path", "cost")}
        if isinstance(value, list):
            return [self.named(item) for item in value]
        if isinstance(value, str):
            return value.replace(str(self.root), "<root>").replace(self.root.as_posix(), "<root>").replace("\\", "/")
        return value


def _junk(run: Run) -> None:
    run.put(run.shadow, "]{ no JSON\n## Gap Report\n### GAP-009: [Critical] fake\ntestResult: fail\n")


def _with_it(run: Run) -> None:
    done = run.shadow_step()
    assert (done.returncode, done.stderr) == (0, "")
    data = json.loads(_read(run.shadow))
    assert data["counts"] == CELLS, "every cell but one holds a form, so the section has all it can say"
    section = _read(run.report).partition(f"\n{HEADING}\n")[2]
    assert "\n- `judge_says` (pkg/a.py:5): only the judge says mismatch: It takes more.\n" in section
    assert "\n- `script_says` (pkg/b.py:1): only the script says mismatch: " in section


def _exits_1(run: Run) -> None:
    """The second judge's answer is no JSON: score-signatures.py would have refused it, and the comparator does too."""
    run.put(run.run / "signatures-2.txt", "I could not compare them.")
    done = run.shadow_step()
    assert (done.returncode, done.stdout) == (1, "")
    [line] = done.stderr.splitlines()
    assert line.startswith("error: ")
    assert _read(run.report).endswith(f"\n{HEADING}\n\nNot run: {line}.\n") and not run.shadow.exists()
    assert str(run.root) not in line and run.root.as_posix() not in line, "the report names no folder of this machine"


SHADOWS = {"with it": _with_it, "a junk file in its place": _junk, "the script exits 1": _exits_1}


@pytest.mark.parametrize("shadow", SHADOWS)
@pytest.mark.parametrize("kind", RUNS)
def test_the_step_moves_nothing(tmp_path, kind, shadow):
    """The design's third test: the payload, the result line, both result files, the gap ledger, the gate and what the
    next workflows read are those of a run without the step."""
    without, given = Run(tmp_path / "a", kind), Run(tmp_path / "b", kind)
    given.install()
    before = given.files()
    SHADOWS[shadow](given)
    after = given.files()
    names = [path.relative_to(given.root).as_posix() for path in (given.report, given.shadow, given.run / "signatures-2.txt")]
    changed = {name for name in after if after[name] != before.get(name)}
    assert set(before) <= set(after)
    assert changed == {"with it": {names[0], names[1]}, "a junk file in its place": {names[1]},
                       "the script exits 1": {names[0], names[2]}}[shadow], "the last is the test's own doing"
    expected = without.finish()
    assert given.finish() == expected
    assert (expected["line"]["verdict"], expected["line"]["exit_code"]) == {
        "pass": ("PASS", 0), "fail": ("FAIL", 2), "blocked": ("FAIL", 2)}[kind]
    assert expected["line"].get("halt_reason") == ("hard-gate-blocked" if kind == "blocked" else None)
    assert "warnings" not in expected["line"]
    assert [len(gaps["gaps"]) for gaps in expected["gaps"]] == [1, 1]


def test_stdout_tells_the_run_no_answer(tmp_path):
    """The design's fifth test, second half: a session with no subagents may judge another skill next, so the script prints
    the same three keys whatever it found, here a mismatch on every form."""
    run = Run(tmp_path, "pass")
    everything = [{"name": name, "line": line, "source_sig": "x", "documented_sig": "y", "issue": "z"}
                  for name, (_, line, _, _) in NAMES.items()]
    for number, (file, lines) in enumerate((("pkg/a.py", everything[:3]), ("pkg/b.py", everything[3:])), 1):
        run.put(run.run / f"signatures-{number}.txt", json.dumps([{"file": file, "signature_mismatches": lines}]))
    done = run.shadow_step()
    assert json.loads(done.stdout) == {"status": "ok", "forms": 5, "output": run.shadow.as_posix()}
    counts = json.loads(_read(run.shadow))["counts"]
    assert (counts["bothMatch"], counts["bothMismatch"], counts["judgeOnly"]) == (0, 1, 3)


def test_a_batch_left_out_is_not_read_as_agreement(tmp_path):
    """A main thread that forgets the second `--results` gets one line, not a run in which the judge agrees."""
    run = Run(tmp_path, "pass")
    plan = json.loads(_read(run.run / "signature-plan.json"))
    run.put(run.run / "signature-plan.json", json.dumps(plan | {"batches": plan["batches"][:1]}))
    done = run.compare()
    assert done.returncode == 1 and "no judge result names `pkg/b.py`" in done.stderr
    assert not run.shadow.exists()


@pytest.mark.parametrize("numbers,says", [((1,), "1 --results for the plan's 2 batches"),
                                          ((2, 2), "a judge result leaves out a file of its batch: batches[1]"),
                                          ((1, 1), "a judge result leaves out a file of its batch: batches[2]"),
                                          ((2, 1), "a judge result leaves out a file of its batch: batches[1]")])
def test_a_batch_left_out_or_given_twice_is_not_read_as_agreement(tmp_path, numbers, says):
    """The review's case on cocoindex: the second batch's forms are bound to the file the first batch's judge reads,
    so a result names each form's file whichever batch is left out. The second judge's mismatch must not become a
    form both agree on."""
    run = Run(tmp_path, "pass")
    plan = json.loads(_read(run.run / "signature-plan.json"))
    for group in plan["files"]:
        for check in group["checks"] if group["file"] == "pkg/b.py" else ():
            check["bound"] = [{"form": 0, "file": "pkg/a.py", "line": 1}]
    run.put(run.run / "signature-plan.json", json.dumps(plan))
    everything = [{"name": name, "line": line, "source_sig": "x", "documented_sig": "y", "issue": "z"}
                  for name, (file, line, _, _) in NAMES.items() if file == "pkg/b.py"]
    run.put(run.run / "signatures-2.txt", json.dumps([{"file": "pkg/b.py", "signature_mismatches": everything}]))
    assert run.compare().returncode == 0, "all batches, in order"
    run.shadow.unlink()
    done = run.compare(numbers)
    assert (done.returncode, done.stdout) == (1, "") and says in done.stderr, done.stderr
    assert not run.shadow.exists()


def test_a_failed_later_pass_leaves_one_section_and_no_file(tmp_path):
    """A second pass of §4c whose script exits 1: the report says `Not run` once, and the first pass's file is gone."""
    run = Run(tmp_path, "pass")
    _with_it(run)
    _exits_1(run)
    report = _read(run.report)
    assert report.count(f"\n{HEADING}\n") == 1 and "only the judge says mismatch" not in report
    assert not list(run.version.glob("signature-shadow-*")) and not list(run.version.glob("*.skf-tmp"))


def test_rename_and_drop_answer_the_same_with_the_file(tmp_path):
    """The design's sixth test, on the file the step itself wrote."""
    run = Run(tmp_path, "pass")

    def answers() -> list[str]:
        common = (SHARED / "skf-skill-inventory.py", run.skills, "--forge-data-folder", run.forge)
        return [_python(*common, "--skill", "demo", *more) for more in (
            ("--rename-check",), ("--purge-check",), ("--purge-check", "--purge-version", "1.0.0"), ())]

    before = answers()
    assert run.shadow_step().returncode == 0 and run.shadow.is_file()
    assert answers() == before
    assert [json.loads(text)[key]["verdict"] for text, key in zip(before, ("rename_check", "purge_check", "purge_check"))
            ] == ["ok"] * 3
