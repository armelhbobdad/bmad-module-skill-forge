"""Records SKF commits name paths inside the project relative to the project root (14.1, option C).

The OMS records held absolute paths of the machine that wrote them (`/home/<user>/...`) in the result files, the
test report's `skillDir`, the drift report and its Provenance table, the gap ledger and the evidence report. The
covered envelope key `report_path` keeps its absolute value and gains `report_relative_path`; every internal record
is written relative; a path outside the project stays absolute; and each reader takes both forms.
"""

from __future__ import annotations

import ast
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import jsonschema
import pytest

REPO = Path(__file__).parents[2]
SCRIPTS = REPO / "skills" / "bmod-skf" / "scripts"
SCHEMAS = SCRIPTS / "schemas"
EMITTER = SCRIPTS / "skf-emit-result-envelope.py"
FIND_REPORT = SCRIPTS / "skf-find-test-report.py"
SNAPSHOT = SCRIPTS / "skf-extraction-snapshot.py"
DRIFT_TABLES = REPO / "skills" / "skf-audit-skill" / "scripts" / "render-drift-tables.py"
GAP_LEDGER = REPO / "skills" / "skf-test-skill" / "scripts" / "gap-ledger.py"
PARSE_GAPS = SCRIPTS / "skf-parse-gaps.py"
QUICK_BATCH = SCRIPTS / "skf-quick-batch.py"
RUN_STAMP = "20261001-101500"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


emitter = _load("skf_emit_relative_paths", EMITTER)


def _run(*args, stdin: str | None = None, home: Path | None = None) -> subprocess.CompletedProcess:
    env = None if home is None else {**os.environ, "HOME": str(home), "USERPROFILE": str(home)}
    return subprocess.run([sys.executable, *[str(a) for a in args]], input=stdin, capture_output=True, text=True,
                          encoding="utf-8", timeout=120, check=False, env=env)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _run_dir(root: Path, workflow: str) -> Path:
    run_dir = root / "_bmad-output" / ".skf-run" / f"{workflow}-{RUN_STAMP}"
    run_dir.mkdir(parents=True)
    return run_dir


class TestProjectRelative:
    @pytest.mark.parametrize("value, expected", [
        pytest.param("{root}/forge-data/x/1.0.0/report.md", "forge-data/x/1.0.0/report.md", id="inside"),
        pytest.param("{root}/a/../forge-data/r.md", "forge-data/r.md", id="dot-dot-inside"),
        pytest.param("{root}", ".", id="the-root"),
        pytest.param("forge-data/r.md", "forge-data/r.md", id="already-relative"),
        pytest.param("{outside}/workspace/repo", "{outside}/workspace/repo", id="outside-stays-absolute"),
        pytest.param(None, None, id="null"),
    ])
    def test_a_path_is_relative_inside_the_project_and_absolute_outside(self, tmp_path, value, expected):
        root, outside = tmp_path / "project", tmp_path / "elsewhere"
        root.mkdir()
        fill = (lambda v: v.replace("{root}", root.as_posix()).replace("{outside}", outside.as_posix())
                if isinstance(v, str) else v)
        assert emitter.project_relative(fill(value), root) == fill(expected)
        assert ".." not in (emitter.project_relative(fill(value), root) or "").split("/")

    def test_the_project_root_is_the_run_folder_s_project(self, tmp_path):
        assert emitter.project_root_of(_run_dir(tmp_path, "skf-test-skill")) == tmp_path
        assert emitter.project_root_of(tmp_path / "elsewhere" / "skf-test-skill-x") is None
        assert emitter.project_root_of(tmp_path / "elsewhere" / ".skf-run" / "skf-test-skill-x") is None
        assert emitter.project_root_of(None) is None

    @pytest.mark.parametrize("kind", ["quick-skill", "create-skill"])
    def test_a_batch_target_s_run_folder_gives_the_project_root(self, tmp_path, kind):
        """A `--batch` target emits from a folder inside the batch's run folder, named by skf-quick-batch.py
        (fails before review round 1, which read only a folder right under `.skf-run`)."""
        batch = _load("skf_quick_batch_relative", QUICK_BATCH)
        run_root = tmp_path / "_bmad-output" / ".skf-run"
        if kind == "quick-skill":
            target = batch._target_dir(run_root / "skf-quick-skill-Ab3dE5gH", 1)
        else:
            target = batch._target_dir(batch.brief_batch_dir(run_root, ["a.yaml", "b.yaml"]), 2,
                                       {"batch_id": "deadbeef"})
        assert target.parent.parent == run_root, "the target folder sits one level below the run root's child"
        assert emitter.project_root_of(target) == tmp_path
        ledger = _load("skf_gap_ledger_root", GAP_LEDGER)
        assert ledger.project_root_of(target / "coverage.json") == tmp_path

    @pytest.mark.parametrize("path", [DRIFT_TABLES, GAP_LEDGER])
    def test_every_copy_of_project_relative_is_the_emitter_s(self, path):
        def source(file: Path) -> str:
            tree = ast.parse(_read(file))
            [node] = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "project_relative"]
            node.body = node.body[1:]  # the docstring names where the copy lives
            node.args.args = [ast.arg(arg=a.arg) for a in node.args.args]
            node.returns = None
            return ast.unparse(node)
        assert source(path) == source(EMITTER)


def _verify_stack_payload(forge: Path) -> dict:
    report = _read(REPO / "skills" / "skf-verify-stack" / "references" / "report.md")
    block = re.search(r"Write `\{run_dir\}/result-context\.json`:\n\n```json\n(.*?)\n```", report, re.S).group(1)
    text = (block.replace("{outputFileLatest}", (forge / "feasibility-report-app-latest.md").as_posix())
            .replace("{outputFile}", (forge / f"feasibility-report-app-{RUN_STAMP}.md").as_posix())
            .replace("<overallVerdict>", "FEASIBLE").replace("<coveragePercentage>", "100")
            .replace("<recommendationCount>", "0"))
    return json.loads(text)


def _envelope(stdout: str) -> dict:
    [line] = [line for line in stdout.splitlines() if line.startswith("SKF_")]
    return json.loads(line.split(": ", 1)[1])


class TestTheResultFiles:
    def test_report_path_keeps_its_absolute_value_and_gains_a_relative_sibling(self, tmp_path):
        forge = tmp_path / "forge"
        forge.mkdir()
        payload = _verify_stack_payload(forge)
        proc = _run(EMITTER, "emit", "--workflow", "skf-verify-stack", "--run-dir",
                    _run_dir(tmp_path, "skf-verify-stack"), "--result-dir", forge, stdin=json.dumps(payload))
        assert proc.returncode == 0, proc.stderr
        envelope = _envelope(proc.stdout)
        schema = json.loads(_read(SCHEMAS / "skf-verify-stack-result-envelope.v1.json"))
        jsonschema.validate(envelope, schema)
        assert envelope["report_path"] == payload["report_path"], "the covered key keeps the absolute path"
        assert envelope["report_relative_path"] == f"forge/feasibility-report-app-{RUN_STAMP}.md"
        assert list(envelope).index("report_relative_path") == list(envelope).index("report_path") + 1
        latest = json.loads(_read(forge / "verify-stack-result-latest.json"))
        assert [o["path"] for o in latest["outputs"]] == [
            f"forge/feasibility-report-app-{RUN_STAMP}.md", "forge/feasibility-report-app-latest.md"]
        assert tmp_path.as_posix() not in json.dumps(latest), "the saved record names no folder of this machine"

    def test_test_skill_s_saved_result_file_holds_both_report_paths(self, tmp_path):
        """Test Skill's result contract is the one that carries `report_path` (build-result-context.py's shape)."""
        version = tmp_path / "forge-data" / "zod" / "1.0.0"
        version.mkdir(parents=True)
        report = (version / "test-report-zod-20261001T101500Z-abcd1234.md").as_posix()
        envelope = {"status": "success", "skill_name": "zod", "verdict": "PASS", "score": 92, "threshold": 80,
                    "report_path": report, "next_workflow": "export-skill", "exit_code": 0, "halt_reason": None}
        payload = {**envelope, "result_contract": {
            "skill": "skf-test-skill", **envelope, "outputs": [{"type": "report", "path": report}],
            "summary": {"score": 92, "threshold": 80, "result": "PASS"}, "runId": "20261001T101500Z-abcd1234",
            "healthCheckDispatched": True}}
        run_dir = tmp_path / "_bmad-output" / ".skf-run" / "skf-test-skill-20261001T101500Z-abcd1234"
        run_dir.mkdir(parents=True)
        proc = _run(EMITTER, "emit", "--workflow", "skf-test-skill", "--run-dir", run_dir, "--result-dir", version,
                    stdin=json.dumps(payload))
        assert proc.returncode == 0, proc.stderr
        relative = "forge-data/zod/1.0.0/test-report-zod-20261001T101500Z-abcd1234.md"
        for saved in sorted(version.glob("skf-test-skill-result-*.json")):
            record = json.loads(_read(saved))
            assert record["report_path"] == report, "the covered key keeps the absolute path"
            assert record["report_relative_path"] == relative
            assert list(record).index("report_relative_path") == list(record).index("report_path") + 1
            assert record["outputs"] == [{"type": "report", "path": relative}]
        assert len(list(version.glob("skf-test-skill-result-*.json"))) == 2

    def test_both_report_paths_stay_absolute_for_a_forge_folder_outside_the_project(self, tmp_path):
        """The schema of Test Skill's line promises it, also where that folder lies under the home folder."""
        machine = Machine(tmp_path)
        shared = machine.home / "shared" / "forge" / "zod"
        report = (shared / "test-report-zod-1.md").as_posix()
        payload = {"status": "success", "skill_name": "zod", "verdict": "PASS", "score": 92, "threshold": 80,
                   "report_path": report, "next_workflow": "export-skill", "exit_code": 0, "halt_reason": None}
        payload["result_contract"] = {"skill": "skf-test-skill", **payload, "outputs": [{"type": "report", "path": report}],
                                      "summary": {"score": 92, "report": report}}
        line, saved = machine.emit("skf-test-skill", payload, shared)
        assert saved["report_path"] == saved["report_relative_path"] == line["report_path"] == report
        assert line["report_relative_path"] == report
        assert saved["summary"]["report"] == "~/shared/forge/zod/test-report-zod-1.md", "any other field is shortened"

    def _quick_payload(self, package: Path) -> dict:
        finalize = _read(REPO / "skills" / "skf-quick-skill" / "references" / "finalize.md")
        block = re.search(r"cat > \"\{run_dir\}/result-context\.json\" <<'SKF_JSON'\n(.*?)\nSKF_JSON", finalize,
                          re.S).group(1)
        text = block.replace("{skill_package}", package.as_posix()).replace("{skill_group}", package.parent.as_posix())
        text = re.sub(r'"\{[^{}"]*\}"', '"x"', text)
        payload = json.loads(re.sub(r"\{[a-z_ ]+\}", "null", text))
        payload["summary"] = {"skill_name": "zod", "version": "1.0.0", "language": "typescript",
                              "exports_documented": 3, "quality_score": 90, "confidence": "high",
                              "repo_shape": "library", "language_resolution": "detected",
                              "detected_languages": ["typescript"], "zero_exports_rescue": None,
                              "active_pointer": "symlink", "security_result": "pass",
                              "validation_issues": {"skill_md": 0, "context_snippet": 0, "metadata": 0, "security": 0}}
        return payload

    def test_a_batch_target_s_result_file_names_paths_relative(self, tmp_path):
        """Fails before review round 1: a target's folder sits in the batch's run folder, so the emitter found no
        project root and wrote the machine's paths."""
        batch = _load("skf_quick_batch_relative2", QUICK_BATCH)
        target = batch._target_dir(tmp_path / "_bmad-output" / ".skf-run" / "skf-quick-skill-Ab3dE5gH", 1)
        target.mkdir(parents=True)
        package = tmp_path / "skills" / "zod" / "1.0.0" / "zod"
        package.mkdir(parents=True)
        proc = _run(EMITTER, "emit", "--workflow", "skf-quick-skill", "--run-dir", target, "--result-dir", package,
                    stdin=json.dumps(self._quick_payload(package)))
        assert proc.returncode == 0, proc.stderr
        latest = json.loads(_read(package / "quick-skill-result-latest.json"))
        assert [o["path"] for o in latest["outputs"]] == [
            "skills/zod/1.0.0/zod/SKILL.md", "skills/zod/1.0.0/zod/context-snippet.md",
            "skills/zod/1.0.0/zod/metadata.json"]

    def _export_payload(self, root: Path) -> dict:
        package = root / "skills" / "zod" / "1.0.0" / "zod"
        return {"status": "success", "skills": ["zod"], "context_files_updated": [(root / "CLAUDE.md").as_posix()],
                "manifest_path": (root / "skills" / ".export-manifest.json").as_posix(),
                "result_contract": {"skill": "skf-export-skill", "status": "success", "outputs": [
                    {"type": "skill", "path": (package / "context-snippet.md").as_posix()},
                    {"type": "config", "path": (root / "CLAUDE.md").as_posix()},
                    {"type": "manifest", "path": (root / "skills" / ".export-manifest.json").as_posix()}],
                    "summary": {"skills": ["zod"], "always_on_tokens": 0, "on_trigger_tokens": {"zod": 0}}}}

    def test_an_interactive_export_writes_its_paths_relative_to_the_project_root(self, tmp_path):
        """An interactive Export run makes no run folder, so `--project-root` gives the root (fails before review
        round 1, which refused the option for any workflow but a finished skf-init-forge)."""
        root = tmp_path / "project"
        skills = root / "skills"
        skills.mkdir(parents=True)
        proc = _run(EMITTER, "emit", "--workflow", "skf-export-skill", "--result-dir", skills, "--project-root", root,
                    stdin=json.dumps(self._export_payload(root)))
        assert proc.returncode == 0, proc.stderr
        latest = json.loads(_read(skills / "export-skill-result-latest.json"))
        assert [o["path"] for o in latest["outputs"]] == [
            "skills/zod/1.0.0/zod/context-snippet.md", "CLAUDE.md", "skills/.export-manifest.json"]
        assert root.as_posix() not in json.dumps(latest)

    def test_a_run_folder_s_project_wins_over_the_project_root_option(self, tmp_path):
        root = tmp_path / "project"
        skills = root / "skills"
        skills.mkdir(parents=True)
        run_dir = root / "_bmad-output" / ".skf-run" / "skf-export-skill-Ab3dE5gH"
        run_dir.mkdir(parents=True)
        proc = _run(EMITTER, "emit", "--workflow", "skf-export-skill", "--run-dir", run_dir, "--result-dir", skills,
                    "--project-root", root / "skills", stdin=json.dumps(self._export_payload(root)))
        assert proc.returncode == 0, proc.stderr
        latest = json.loads(_read(skills / "export-skill-result-latest.json"))
        assert latest["outputs"][1]["path"] == "CLAUDE.md", "relative to the run folder's project, not --project-root"

    def test_the_setup_path_options_stay_init_forge_s(self, tmp_path):
        proc = _run(EMITTER, "emit", "--workflow", "skf-export-skill", "--project-root", tmp_path, "--sidecar-path",
                    tmp_path / "sidecar", stdin=json.dumps(self._export_payload(tmp_path)))
        assert proc.returncode == 1 and proc.stdout == ""
        assert "--sidecar-path and --forge-data-folder give the paths of a finished skf-init-forge run" in proc.stderr

    def test_an_output_with_no_path_is_kept_and_the_files_are_still_written(self, tmp_path):
        """Fails before review round 1: the emitter raised KeyError after it had claimed the per-run file, leaving
        an empty file and no envelope line."""
        forge = tmp_path / "forge"
        forge.mkdir()
        payload = _verify_stack_payload(forge)
        payload["result_contract"]["outputs"].append({"type": "report", "file": "x.md"})
        proc = _run(EMITTER, "emit", "--workflow", "skf-verify-stack", "--run-dir",
                    _run_dir(tmp_path, "skf-verify-stack"), "--result-dir", forge, stdin=json.dumps(payload))
        assert proc.returncode == 0, proc.stderr
        assert _envelope(proc.stdout)["result_path"]
        saved = sorted(forge.glob("verify-stack-result-*.json"))
        assert len(saved) == 2 and all(path.stat().st_size > 0 for path in saved)
        latest = json.loads(_read(forge / "verify-stack-result-latest.json"))
        assert latest["outputs"][-1] == {"type": "report", "file": "x.md"}
        assert latest["outputs"][0]["path"] == f"forge/feasibility-report-app-{RUN_STAMP}.md"

    def test_a_run_folder_outside_a_project_leaves_every_path_as_given(self, tmp_path):
        forge = tmp_path / "forge"
        forge.mkdir()
        payload = _verify_stack_payload(forge)
        run_dir = tmp_path / "runs" / f"skf-verify-stack-{RUN_STAMP}"
        run_dir.mkdir(parents=True)
        proc = _run(EMITTER, "emit", "--workflow", "skf-verify-stack", "--run-dir", run_dir, "--result-dir", forge,
                    stdin=json.dumps(payload))
        assert proc.returncode == 0, proc.stderr
        assert "report_relative_path" not in _envelope(proc.stdout)
        latest = json.loads(_read(forge / "verify-stack-result-latest.json"))
        assert latest["outputs"][0]["path"] == payload["report_path"]

    def test_an_output_outside_the_project_stays_absolute(self, tmp_path):
        record = emitter._relative_outputs(
            {"outputs": [{"type": "report", "path": (tmp_path / "p" / "r.md").as_posix()},
                         {"type": "skill", "path": "/elsewhere/skills/x"}]}, tmp_path / "p")
        assert record["outputs"] == [{"type": "report", "path": "r.md"}, {"type": "skill", "path": "/elsewhere/skills/x"}]

    def test_an_output_with_no_path_string_is_kept_as_it_is(self, tmp_path):
        items = [{"type": "report", "file": "x.md"}, {"type": "report", "path": None}, "r.md"]
        assert emitter._relative_outputs({"outputs": items}, tmp_path)["outputs"] == items

    @pytest.mark.parametrize("name", ["skf-analyze-result-envelope.v1.json", "skf-audit-result-envelope.v1.json",
                                      "skf-test-result-envelope.v1.json", "skf-verify-stack-result-envelope.v1.json"])
    def test_each_schema_with_report_path_declares_the_sibling(self, name):
        properties = json.loads(_read(SCHEMAS / name))["properties"]
        assert properties["report_relative_path"]["type"] == ["string", "null"]
        assert "relative to the project root" in properties["report_relative_path"]["description"]
        assert "report_relative_path" not in json.loads(_read(SCHEMAS / name)).get("required", [])
        keys = list(properties)
        assert keys.index("report_relative_path") == keys.index("report_path") + 1, "as the emitter's line has it"


class Machine:
    """A made-up home folder with a project in it, and a run of one workflow there."""

    def __init__(self, tmp_path: Path, project: str = "home/jane/work/app"):
        self.home, self.root, self.outside = tmp_path / "home" / "jane", tmp_path / project, tmp_path / "srv"
        self.package = self.root / "skills" / "zod" / "4.1.0" / "zod"
        self.forge = self.root / "forge-data" / "zod" / "4.1.0"
        for folder in (self.home, self.package, self.forge):
            folder.mkdir(parents=True, exist_ok=True)

    def emit(self, workflow: str, payload: dict, result: Path, warnings=(), decisions=(), halt=False,
             emitter_path: Path = EMITTER, run: str | None = None) -> tuple[dict, dict]:
        """(the printed envelope, the saved record) of one run."""
        run_dir = self.root / "_bmad-output" / ".skf-run" / (run or f"{workflow}-Ab3dE5gH")
        run_dir.mkdir(parents=True, exist_ok=True)
        for name, lines in (("warnings.jsonl", warnings), ("headless-decisions.jsonl", decisions)):
            (run_dir / name).write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
        result.mkdir(parents=True, exist_ok=True)
        proc = _run(emitter_path, "emit-halt" if halt else "emit", "--workflow", workflow, "--run-dir", run_dir,
                    "--result-dir", result, stdin=json.dumps(payload), home=self.home)
        assert proc.returncode == 0, proc.stderr
        [latest] = result.glob("*-result-latest.json")
        [per_run] = [path for path in result.glob("*-result-*.json") if path != latest]
        assert _read(latest) == _read(per_run), "the copy holds what the run's own file holds"
        return _envelope(proc.stdout), json.loads(_read(latest))

    def stopped_quick(self) -> dict:
        package = self.package.as_posix()
        return {"phase": "write-and-validate", "halt_reason": "write-failure",
                "reason": f"Write failed: could not write {package}/SKILL.md.", "skill_package": package,
                "outputs": {"metadata": f"{package}/metadata.json"},
                "details": {"failed_path": f"{package}/SKILL.md", "error": f"[Errno 28] No space left: '{package}/SKILL.md'"}}

    def stopped_create(self) -> dict:
        root, forge = self.root.as_posix(), self.forge.as_posix()
        return {"phase": "generate-artifacts", "halt_reason": "active-link-blocked",
                "reason": f"Refusing to flip {root}/skills/zod/active: not a link", "path": f"{root}/skills/zod/active",
                "skill_package": self.package.as_posix(),
                "outputs": {"skill_md": f"{self.package.as_posix()}/SKILL.md", "provenance_map": f"{forge}/provenance-map.json"},
                "summary": {"halt_reason": "active-link-blocked", "evidence_report": f"{forge}/evidence-report.md"}}



def _schema(workflow: str) -> dict:
    return json.loads(_read(SCHEMAS / f"{workflow}-result-envelope.v1.json"))


class TestNoSavedFileWritesTheHomeFolderInFull:
    """The files are committed, and Quick Skill's ships in the package. The printed line keeps the absolute paths."""

    def test_a_stopped_quick_run(self, tmp_path):
        machine = Machine(tmp_path)
        line, saved = machine.emit("skf-quick-skill", machine.stopped_quick(), machine.package, halt=True)
        package = machine.package.as_posix()
        assert line["skill_package"] == package and line["outputs"] == {"metadata": f"{package}/metadata.json"}
        assert line["error"]["message"] == f"Write failed: could not write {package}/SKILL.md."
        assert "jane" not in json.dumps(saved) and tmp_path.as_posix() not in json.dumps(saved)
        assert saved["skill_package"] == "skills/zod/4.1.0/zod"
        assert saved["outputs"] == {"metadata": "skills/zod/4.1.0/zod/metadata.json"}
        assert saved["result_path"] == "skills/zod/4.1.0/zod/" + Path(line["result_path"]).name
        assert saved["error"] == {"code": "write-failure",
                                  "message": "Write failed: could not write ./skills/zod/4.1.0/zod/SKILL.md.",
                                  "details": {"failed_path": "skills/zod/4.1.0/zod/SKILL.md",
                                              "error": "[Errno 28] No space left: './skills/zod/4.1.0/zod/SKILL.md'"}}
        for record in (line, saved):
            jsonschema.validate(record, _schema("skf-quick-skill"))

    @pytest.mark.parametrize("batch", [False, True])
    def test_a_stopped_create_run(self, tmp_path, batch):
        machine = Machine(tmp_path)
        line, saved = machine.emit("skf-create-skill", machine.stopped_create(), machine.forge, halt=True,
                                   run="skf-create-skill-batch-1/zod" if batch else None)
        assert line["error"]["path"] == f"{machine.root.as_posix()}/skills/zod/active"
        assert line["summary"]["evidence_report"] == f"{machine.forge.as_posix()}/evidence-report.md"
        assert "jane" not in json.dumps(saved)
        assert saved["error"]["path"] == "skills/zod/active"
        assert saved["error"]["message"] == "Refusing to flip ./skills/zod/active: not a link"
        assert saved["summary"]["evidence_report"] == "forge-data/zod/4.1.0/evidence-report.md"
        assert saved["result_path"].startswith("forge-data/zod/4.1.0/create-skill-result-")
        for record in (line, saved):
            jsonschema.validate(record, _schema("skf-create-skill"))

    @pytest.mark.parametrize("project, package, expected", [
        ("home/jane/work/app", "home/jane/shared/skills/zod", "~/shared/skills/zod"),
        ("home/jane/work/app", "srv/skills/zod", "{tmp}/srv/skills/zod"),
        ("srv/app", "home/jane/skills/zod", "~/skills/zod"), ("srv/app", "srv/app/skills/zod", "skills/zod")])
    def test_a_skills_folder_elsewhere(self, tmp_path, project, package, expected):
        machine = Machine(tmp_path, project)
        machine.package = tmp_path / package
        _, saved = machine.emit("skf-quick-skill", machine.stopped_quick(), machine.package, halt=True)
        assert saved["skill_package"] == expected.replace("{tmp}", tmp_path.as_posix())

    def test_a_finished_run(self, tmp_path):
        """`outputs` and `report_path` keep the values 14.1 gave them; every other text is shortened, a key of the
        workflow's own too."""
        machine = Machine(tmp_path)
        home, root, forge = (path.as_posix() for path in (machine.home, machine.root, machine.forge))
        warnings = [f"unconsumed-test-report: {forge}/test-report-zod-1.md",
                    f"workspace-clone-not-updated: user-declined; {home}/.skf/workspace/repos/github.com/o/r holds abc",
                    f"gotchas_left_off: `{root}/skills/zod/SKILL.md` names no line",
                    "see https://h.io/home/jane/x, /opt/shared/lib, */app and ~/x"]
        decisions = [{"gate": "merge.manual-conflict", "default_action": "C", "taken_action": "C",
                      "reason": f"{forge}/refined.md"}]
        outputs = [{"type": "skill", "path": f"{root}/skills/zod/SKILL.md", "note": f"{home}/n"},
                   {"type": "skill", "path": f"{home}/else/x.md"}]
        payload = {"status": "success", "skill_name": "zod", "version": "4.1.0", "previous_version": "4.0.0",
                   "update_mode": "normal", "files_written": ["SKILL.md"], "error": None, "result_contract": {
                       "skill": "skf-update-skill", "status": "success", "outputs": outputs,
                       "summary": {"n": 1, "log": f"{home}/log"}, "report_path": f"{forge}/report.md",
                       "deviations": [{"files": [f"{root}/AGENTS.md"]}]}}
        line, saved = machine.emit("skf-update-skill", payload, machine.forge, warnings, decisions)
        assert line["skf_update"]["warnings"] == warnings and line["skf_update"]["headless_decisions"] == decisions
        assert saved["warnings"] == [
            "unconsumed-test-report: ./forge-data/zod/4.1.0/test-report-zod-1.md",
            "workspace-clone-not-updated: user-declined; ~/.skf/workspace/repos/github.com/o/r holds abc",
            "gotchas_left_off: `./skills/zod/SKILL.md` names no line", warnings[3]]
        assert saved["headless_decisions"] == [{**decisions[0], "reason": "forge-data/zod/4.1.0/refined.md"}]
        assert saved["summary"] == {"n": 1, "log": "~/log"} and saved["deviations"] == [{"files": ["AGENTS.md"]}]
        assert saved["outputs"] == [{"type": "skill", "path": "skills/zod/SKILL.md", "note": f"{home}/n"}, outputs[1]]
        assert (saved["report_path"], saved["report_relative_path"]) == (
            f"{forge}/report.md", "forge-data/zod/4.1.0/report.md")

    def test_a_finished_drop_run_gives_its_path_fields_in_the_short_form(self, tmp_path):
        """A hook that opens one joins it to the project root, or expands `~/`: the fragment says so."""
        machine = Machine(tmp_path)
        home, root = machine.home.as_posix(), machine.root.as_posix()
        summary = {"forge_left_in_place": f"{root}/forge-data/zod/4.1.0", "context_files_failed": [f"{root}/AGENTS.md"],
                   "delete_failures": [{"path": f"{home}/shared/skills/zod/0.9", "error": f"busy: '{home}/shared/x'"}]}
        payload = {"status": "success", "skill": "zod", "drop_mode": "purge", "versions_affected": ["4.1.0"],
                   "files_deleted": [f"{root}/skills/zod/4.1.0"], "forge_left_in_place": summary["forge_left_in_place"],
                   "manifest_updated": True, "result_contract": {
                       "skill": "skf-drop-skill", "status": "partial", "summary": summary,
                       "outputs": [{"type": "skill", "path": f"{root}/skills/zod/4.1.0"}]}}
        line, saved = machine.emit("skf-drop-skill", payload, machine.root / "skills")
        assert line["forge_left_in_place"] == summary["forge_left_in_place"], "the printed line stays"
        assert saved["outputs"] == [{"type": "skill", "path": "skills/zod/4.1.0"}]
        assert saved["summary"] == {
            "forge_left_in_place": "forge-data/zod/4.1.0", "context_files_failed": ["AGENTS.md"],
            "delete_failures": [{"path": "~/shared/skills/zod/0.9", "error": "busy: '~/shared/x'"}]}

    @pytest.mark.skipif(os.name == "nt", reason="a project and a home folder of one level, as in a container")
    def test_a_project_and_a_home_folder_of_one_level(self, monkeypatch):
        monkeypatch.setenv("HOME", "/root")
        stopped = {"skill_package": "/app/skills/zod/1.0.0/zod", "error": {"message": "no /app/skills or /root/.skf"},
                   "outputs": {"metadata": "/app/skills/zod/1.0.0/zod/metadata.json"}, "warnings": ["*/app, /apps/x"]}
        assert emitter._without_folders(stopped, Path("/app"), False) == ({
            "skill_package": "skills/zod/1.0.0/zod", "error": {"message": "no ./skills or ~/.skf"},
            "outputs": {"metadata": "skills/zod/1.0.0/zod/metadata.json"}, "warnings": ["*/app, /apps/x"]}, None)

    @pytest.mark.parametrize("helper", [None, "raise RuntimeError('old copy')\n", "raise RuntimeError\n", "x = 1\n"])
    def test_a_helper_that_cannot_be_used_is_said_and_the_files_are_written(self, tmp_path, helper):
        """Older than the emitter, `in_file` is missing from it: a halt still prints and saves."""
        machine = Machine(tmp_path)
        scripts = tmp_path / "old" / "scripts"
        shutil.copytree(SCRIPTS, scripts, ignore=shutil.ignore_patterns("__pycache__"))
        (scripts / "skf-source-root.py").unlink()
        if helper is not None:
            (scripts / "skf-source-root.py").write_text(helper, encoding="utf-8")
        line, saved = machine.emit("skf-quick-skill", machine.stopped_quick(), machine.package, halt=True,
                                   emitter_path=scripts / EMITTER.name)
        assert saved["skill_package"] == machine.package.as_posix() == line["skill_package"]
        [warning] = line["warnings"]
        assert warning.startswith("result_file_paths_in_full: ") and len(warning) > 30, warning


class TestTheTestReportReader:
    """skf-find-test-report.py reads a result file's outputs[] path in either form."""

    def _forge(self, tmp_path: Path, recorded: str) -> tuple[Path, Path]:
        version = tmp_path / "forge-data" / "zod" / "1.0.0"
        version.mkdir(parents=True)
        report = version / "test-report-zod-20261001T101500Z-abcd1234.md"
        report.write_text("---\ntestResult: pass\nscore: 99\nrunId: 20261001T101500Z-abcd1234\n---\n# Test Report: zod\n",
                          encoding="utf-8")
        recorded = recorded.replace("{root}", tmp_path.as_posix()).replace("{report}", report.name)
        (version / "skf-test-skill-result-latest.json").write_text(json.dumps({
            "status": "success", "outputs": [{"type": "report", "path": recorded}]}), encoding="utf-8")
        return version, report

    @pytest.mark.parametrize("recorded", [
        pytest.param("{root}/forge-data/zod/1.0.0/{report}", id="old-absolute"),
        pytest.param("forge-data/zod/1.0.0/{report}", id="project-relative"),
        pytest.param("/a/checkout/that/moved/forge-data/zod/1.0.0/{report}", id="absolute-from-another-checkout"),
    ])
    def test_the_report_a_result_file_names_is_found_in_either_form(self, tmp_path, recorded):
        version, report = self._forge(tmp_path, recorded)
        find = _load("skf_find_test_report_relative", FIND_REPORT)
        found = find.resolve_output_path(json.loads(_read(version / "skf-test-skill-result-latest.json"))
                                         ["outputs"][0]["path"], version / "skf-test-skill-result-latest.json")
        assert found is not None and found.resolve() == report.resolve()

    def test_a_relative_path_resolves_against_the_project_root_not_the_working_folder(self, tmp_path, monkeypatch):
        """A report outside the result file's folder, named relative to the project root (fails before 14.1,
        which looked beside the result file and in the working folder only)."""
        version, report = self._forge(tmp_path, "forge-data/zod/1.0.0/{report}")
        moved = tmp_path / "forge-data" / "zod" / "reports" / report.name
        moved.parent.mkdir()
        report.rename(moved)
        monkeypatch.chdir(tmp_path.parent)
        find = _load("skf_find_test_report_relative2", FIND_REPORT)
        found = find.resolve_output_path("forge-data/zod/reports/" + report.name,
                                         version / "skf-test-skill-result-latest.json")
        assert found is not None and found.resolve() == moved.resolve()


class TestTheDriftReport:
    FRONT = {"date": "2026-10-01", "forge_tier": "Deep", "skill_path": "{root}/skills/zod/1.0.0/zod",
             "provenance_map": "{root}/forge-data/zod/1.0.0/provenance-map.json",
             "source_path": "{outside}/workspace/repos/zod", "source_tree": "{outside}/workspace/trees/t1/zod"}

    def _report(self, tmp_path: Path, front: dict) -> Path:
        root, outside = tmp_path / "project", tmp_path / "home"
        lines = ["---"] + [f"{k}: '{str(v).replace('{root}', root.as_posix()).replace('{outside}', outside.as_posix())}'"
                           for k, v in front.items()] + ["---", "# Drift Report", ""]
        report = root / "forge-data" / "zod" / "1.0.0" / "drift-report.md"
        report.parent.mkdir(parents=True)
        report.write_text("\n".join(lines), encoding="utf-8")
        return report

    def _table(self, tmp_path, front, *extra):
        report = self._report(tmp_path, front)
        stage = (tmp_path / "project" / "forge-data" / "zod" / "1.0.0" / ".skf-audit" / "t1").as_posix()
        proc = _run(DRIFT_TABLES, "provenance", report, "--stage-data", stage, *extra)
        assert proc.returncode == 0, proc.stderr
        return proc.stdout

    def test_an_older_report_s_absolute_paths_are_written_relative_in_the_table(self, tmp_path):
        """Fails before 14.1: the table copied the frontmatter's absolute paths."""
        table = self._table(tmp_path, self.FRONT, "--project-root", (tmp_path / "project").as_posix())
        assert "| **Skill Path** | `skills/zod/1.0.0/zod` |" in table
        assert "| **Provenance Map** | `forge-data/zod/1.0.0/provenance-map.json` |" in table
        assert "`forge-data/zod/1.0.0/.skf-audit/t1/`" in table
        assert f"`{(tmp_path / 'home').as_posix()}/workspace/repos/zod`" in table, "a path outside stays absolute"
        assert (tmp_path / "project").as_posix() not in table

    def test_a_relative_frontmatter_path_is_written_as_it_is(self, tmp_path):
        front = {**self.FRONT, "skill_path": "skills/zod/1.0.0/zod"}
        table = self._table(tmp_path, front, "--project-root", (tmp_path / "project").as_posix())
        assert "| **Skill Path** | `skills/zod/1.0.0/zod` |" in table

    def test_without_the_project_root_the_table_is_as_before(self, tmp_path):
        table = self._table(tmp_path, self.FRONT)
        assert f"| **Skill Path** | `{(tmp_path / 'project').as_posix()}/skills/zod/1.0.0/zod` |" in table


class TestTheGapLedger:
    def _append(self, tmp_path: Path, *extra: str, run_folder: bool = False) -> list[dict]:
        root = tmp_path / "project"
        metadata = root / "skills" / "zod" / "1.0.0" / "zod" / "metadata.json"
        folder = _run_dir(root, "skf-test-skill") if run_folder else tmp_path
        coherence = folder / "metadata-coherence.json"
        coherence.write_text(json.dumps({"status": "ok", "findings": [
            {"severity": "Medium", "title": "exports[] lists 3 names and stats.exports_public_api says 4",
             "detail": "exports[] lists 3, stats.exports_public_api says 4"}]}), encoding="utf-8")
        ledger = tmp_path / "test-findings-x.json"
        proc = _run(GAP_LEDGER, "append", "--ledger", ledger, "--stage", "coverage-check", "--from",
                    "metadata-coherence", "--input", coherence, "--metadata", metadata, *extra)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        return json.loads(_read(ledger))["records"]

    def test_a_record_cites_metadata_json_relative_to_the_project_root(self, tmp_path):
        records = self._append(tmp_path, "--project-root", tmp_path / "project")
        assert records and {r["source"] for r in records} == {"skills/zod/1.0.0/zod/metadata.json"}
        assert "`skills/zod/1.0.0/zod/metadata.json`" in records[0]["remediation"]
        assert (tmp_path / "project").as_posix() not in json.dumps(records)

    def test_an_input_in_a_run_folder_gives_the_project_root(self, tmp_path):
        """Test Skill writes every run file to {project-root}/_bmad-output/.skf-run/<run>/, so its calls need no
        --project-root (fails before 14.1, which cited the path as given)."""
        records = self._append(tmp_path, run_folder=True)
        assert {r["source"] for r in records} == {"skills/zod/1.0.0/zod/metadata.json"}

    def test_without_the_project_root_a_record_cites_the_path_as_given(self, tmp_path):
        records = self._append(tmp_path)
        given = str(tmp_path / "project" / "skills" / "zod" / "1.0.0" / "zod" / "metadata.json")
        assert records and {r["source"] for r in records} == {given}, "as given: with `\\` on Windows"

    def test_the_gap_reader_routes_both_forms_alike(self, tmp_path):
        """skf-parse-gaps.py reads a metadata.json Source the same way, absolute or relative."""
        parse = _load("skf_parse_gaps_relative", PARSE_GAPS)
        absolute = (tmp_path / "project" / "skills" / "zod" / "1.0.0" / "zod" / "metadata.json").as_posix()
        relative = "skills/zod/1.0.0/zod/metadata.json"
        for source in (absolute, relative):
            citation = parse.source_citation(source)
            assert not parse.in_skill_package(citation)
        assert parse.source_citation(absolute) is None and parse.source_citation(relative) is None


class TestTheSnapshot:
    @pytest.mark.parametrize("inside, expected", [(True, "vendor/zod"), (False, None)])
    def test_the_recorded_source_root_is_relative_inside_the_project(self, tmp_path, monkeypatch, inside, expected):
        for name in ("HOME", "USERPROFILE"):  # the temp folder may sit under the real one, as on Windows
            monkeypatch.setenv(name, str(tmp_path / "home"))
        root = tmp_path / "project"
        source = (root / "vendor" / "zod") if inside else (tmp_path / "workspace" / "zod")
        (source / "src").mkdir(parents=True)
        (source / "src" / "index.ts").write_text("export const a = 1;\n", encoding="utf-8")
        out = tmp_path / "snapshot.json"
        proc = _run(SNAPSHOT, "build", "--source-root", source, "--tier", "Quick", "--date", "2026-10-01",
                    "--project-root", root, "-o", out)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        recorded = json.loads(_read(out))["source_root"]
        assert recorded == (expected if inside else source.as_posix())


class TestTheStepsWriteAndReadBothForms:
    REFS = REPO / "skills"

    def test_the_texts_say_what_a_saved_result_file_holds(self):
        """Who reads one learns the short form, that the printed line has the full one, and Ferris's exception."""
        contract = _read(SCRIPTS / "shared" / "references" / "output-contract-schema.md")
        for said in ("Every text of that record outside `outputs[]`, except `report_path` and `report_relative_path` (",
                     "there this goes for the whole record, `skill_package`, `outputs`, `error` and `result_path` included",
                     "The printed line keeps the absolute paths in both cases.",
                     "One kind of result file keeps the absolute paths: Ferris's `pipeline-result-*.json`",
                     "expands a leading `~/` to the home folder"):
            assert said in contract, said
        halt = _read(self.REFS / "skf-quick-skill" / "references" / "halt-contract.md")
        assert "a path relative to the project root, or as `~/...` elsewhere under the home folder" in halt
        assert ("The printed line holds absolute paths; in the file a path is relative to the project root, or starts "
                "with `~/` elsewhere under your home folder.") in _read(REPO / "docs" / "workflows.md")
        assert ("(Test Skill's `report_path` stays absolute), and one in `summary` can start with `~/`, which the "
                "hook has to expand.") in _read(REPO / "docs" / "workflows.md")
        for workflow in ("skf-quick-skill", "skf-create-skill"):
            properties = _schema(workflow)["properties"]
            assert "relative to the project root (or `~/...`" in properties["skill_package"]["description"]
            assert "in the short form of skill_package" in properties["result_path"]["description"]
        stack = _read(self.REFS / "skf-create-stack-skill" / "references" / "generate-output.md")
        assert ("When the JSON's `warning` is not null, record it as a `workflow_warnings[]` entry "
                '(`code: "evidence-report-paths-in-full"`') in stack

    def test_test_skill_writes_skill_dir_relative_and_reads_both(self):
        init = _read(self.REFS / "skf-test-skill" / "references" / "init.md")
        assert "skillDir: '{skill_dir_record}'" in init
        assert ("`{skill_dir_record}` is `{resolved_skill_package}` relative to `{project-root}`, written with `/`, "
                "when it sits inside `{project-root}`") in init
        external = _read(self.REFS / "skf-test-skill" / "references" / "external-validators.md")
        assert ("bind `{skillDir}` ← `{project-root}/` followed by that value when it is relative (init.md writes "
                "it relative to the project root), or the value as it is when it is absolute") in external
        coverage = _read(self.REFS / "skf-test-skill" / "references" / "coverage-check.md")
        # an older metadata.json records an absolute path, so the report takes the helper's short form of it
        assert "`{source_path_record}` ← its `short`" in init
        assert "(both null for a docs-only skill and a stack skill, and without a call when §2 found no metadata.json)" in init
        lines = [line for line in coverage.splitlines() if line.startswith("**Source Path:**")]
        assert lines == ["**Source Path:** {source_path_record, as the helper printed it, also when it is absolute}"]
        calls = [line for line in coverage.splitlines() if line.startswith("uv run {gapLedgerScript} append")
                 and re.search(r"--from (coverage|guards|numerator|metadata-coherence) ", line)]
        # each reads its --input from {run_dir}, whose place gives gap-ledger the project root
        assert len(calls) == 4 and all('--input "{run_dir}/' in line and "--project-root" not in line
                                       for line in calls)

    def test_audit_writes_its_report_paths_relative(self):
        refs = self.REFS / "skf-audit-skill" / "references"
        assert ('provenance "{outputFile}" --stage-data "{auditDataFolder}" --project-root "{project-root}"'
                in _read(refs / "report.md"))
        assert '--project-root "{project-root}" \\' in _read(refs / "re-index.md")
        init = _read(refs / "init.md")
        assert ("Write `skill_path` (`{resolved_skill_package}`), `source_path`, `provenance_map` and `source_tree` "
                "relative to `{project-root}`") in init
        assert ("A step that reads them back from the file, as step 6's Provenance table does, runs from "
                "`{project-root}`, where a relative path resolves.") in init
        assert "No step reads these paths back" not in init
        assert "`source_path` is the source root the provenance map records, written as the item above says." in init

    def test_every_call_that_saves_a_result_file_gives_the_emitter_the_project_root(self):
        """A call with --result-dir passes --run-dir unconditionally (its run folder names the project) or
        --project-root. Export passes --run-dir in a headless run only, so it passes --project-root."""
        calls = []
        for path in sorted(self.REFS.rglob("*.md")):
            for line in _read(path).splitlines():
                found = re.search(r"\{emitEnvelopeHelper\} emit(-halt)? .*--result-dir", line)
                if found:
                    calls.append((path.relative_to(REPO).as_posix(), line[found.start():]))
        assert len(calls) > 15, calls
        for where, call in calls:
            assert (re.search(r'(?<!\[)--run-dir "\{run_dir\}"', call) or '--project-root "{project-root}"' in call), \
                (where, call)
        export = [call for where, call in calls if where.endswith("skf-export-skill/references/summary.md")]
        assert export and all('--project-root "{project-root}"' in call for call in export)

    def test_update_records_the_drift_report_relative(self):
        reconcile = _read(self.REFS / "skf-update-skill" / "references" / "reconcile-scope.md")
        assert "`drift_report` being the dispatch's `report_path` relative to `{project-root}`" in reconcile
