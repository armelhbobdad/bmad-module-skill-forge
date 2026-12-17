"""Records SKF commits name paths inside the project relative to the project root (14.1, option C).

The OMS records held absolute paths of the machine that wrote them (`/home/<user>/...`) in the result files, the
test report's `skillDir`, the drift report and its Provenance table, the gap ledger and the evidence report. The
covered envelope key `report_path` keeps its absolute value and gains `report_path_relative`; every internal record
is written relative; a path outside the project stays absolute; and each reader takes both forms.
"""

from __future__ import annotations

import ast
import importlib.util
import json
import re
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
RUN_STAMP = "20261001-101500"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


emitter = _load("skf_emit_relative_paths", EMITTER)


def _run(*args, stdin: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, *[str(a) for a in args]], input=stdin, capture_output=True, text=True,
                          encoding="utf-8", timeout=120, check=False)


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
        assert emitter.project_root_of(None) is None

    @pytest.mark.parametrize("path", [SNAPSHOT, DRIFT_TABLES, GAP_LEDGER])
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
        assert envelope["report_path_relative"] == f"forge/feasibility-report-app-{RUN_STAMP}.md"
        assert list(envelope).index("report_path_relative") == list(envelope).index("report_path") + 1
        latest = json.loads(_read(forge / "verify-stack-result-latest.json"))
        assert [o["path"] for o in latest["outputs"]] == [
            f"forge/feasibility-report-app-{RUN_STAMP}.md", "forge/feasibility-report-app-latest.md"]
        assert "/home/" not in json.dumps(latest) and tmp_path.as_posix() not in json.dumps(latest["outputs"])

    def test_a_run_folder_outside_a_project_leaves_every_path_as_given(self, tmp_path):
        forge = tmp_path / "forge"
        forge.mkdir()
        payload = _verify_stack_payload(forge)
        run_dir = tmp_path / "runs" / f"skf-verify-stack-{RUN_STAMP}"
        run_dir.mkdir(parents=True)
        proc = _run(EMITTER, "emit", "--workflow", "skf-verify-stack", "--run-dir", run_dir, "--result-dir", forge,
                    stdin=json.dumps(payload))
        assert proc.returncode == 0, proc.stderr
        assert "report_path_relative" not in _envelope(proc.stdout)
        latest = json.loads(_read(forge / "verify-stack-result-latest.json"))
        assert latest["outputs"][0]["path"] == payload["report_path"]

    def test_an_output_outside_the_project_stays_absolute(self, tmp_path):
        record = emitter._relative_outputs(
            {"outputs": [{"type": "report", "path": (tmp_path / "p" / "r.md").as_posix()},
                         {"type": "skill", "path": "/elsewhere/skills/x"}]}, tmp_path / "p")
        assert record["outputs"] == [{"type": "report", "path": "r.md"}, {"type": "skill", "path": "/elsewhere/skills/x"}]

    @pytest.mark.parametrize("name", ["skf-analyze-result-envelope.v1.json", "skf-audit-result-envelope.v1.json",
                                      "skf-test-result-envelope.v1.json", "skf-verify-stack-result-envelope.v1.json"])
    def test_each_schema_with_report_path_declares_the_sibling(self, name):
        properties = json.loads(_read(SCHEMAS / name))["properties"]
        assert properties["report_path_relative"]["type"] == ["string", "null"]
        assert "relative to the project root" in properties["report_path_relative"]["description"]
        assert "report_path_relative" not in json.loads(_read(SCHEMAS / name)).get("required", [])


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
    def test_the_recorded_source_root_is_relative_inside_the_project(self, tmp_path, inside, expected):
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

    def test_test_skill_writes_skill_dir_relative_and_reads_both(self):
        init = _read(self.REFS / "skf-test-skill" / "references" / "init.md")
        assert "skillDir: '{skill_dir_record}'" in init
        assert ("`{skill_dir_record}` is `{resolved_skill_package}` relative to `{project-root}`, written with `/`, "
                "when it sits inside `{project-root}`") in init
        external = _read(self.REFS / "skf-test-skill" / "references" / "external-validators.md")
        assert ("bind `{skillDir}` ← `{project-root}/` followed by that value when it is relative (init.md writes "
                "it relative to the project root), or the value as it is when it is absolute") in external
        coverage = _read(self.REFS / "skf-test-skill" / "references" / "coverage-check.md")
        assert "**Source Path:** {source_path, relative to `{project-root}`, with `/`, when inside it}" in coverage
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
        assert ("Write `skill_path` (`{resolved_skill_package}`), `source_path`, `provenance_map` and `source_tree` "
                "relative to `{project-root}`") in _read(refs / "init.md")

    def test_update_records_the_drift_report_relative(self):
        reconcile = _read(self.REFS / "skf-update-skill" / "references" / "reconcile-scope.md")
        assert "`drift_report` being the dispatch's `report_path` relative to `{project-root}`" in reconcile
