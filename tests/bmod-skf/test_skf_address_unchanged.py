"""An address, a path, a name or a message without a login and without a key reads as in 14.6.1, to the byte.

addresses_as_in_14_6_1.json holds, for each thing asked, each answer with the places in VALUES or MESSAGES it was given
for. The scripts of 14.6.1 made it, not a hand:

    git worktree add --detach <folder> v14.6.1
    uv run --with pyyaml --with jsonschema --with pytest python tests/bmod-skf/test_skf_address_unchanged.py \\
        <folder>/skills/bmod-skf/scripts
    npx prettier --write tests/bmod-skf/addresses_as_in_14_6_1.json
"""
import contextlib
import functools
import importlib.util
import io
import json
import os
import re
import sys
import tempfile
from pathlib import Path

import pytest
import yaml

SCRIPTS = Path(__file__).resolve().parents[2] / "skills" / "bmod-skf" / "scripts"
ANSWERS = Path(__file__).with_name("addresses_as_in_14_6_1.json")
H, SHA, NOW = "git.example.test", "0123456789abcdef0123456789abcdef01234567", "2001-02-03T00:00:00Z"
REPOSITORIES = [
    *(f"https://github.com/acme/widgets{tail}" for tail in (
        "", "/", ".git", "#readme", "#readme-installation", "?tab=readme-ov-file", "?tab=readme-ov-file#install", ".git#main",
        "/tree/main?ref_type=heads", "/blob/main/a.md?plain=1#L10-L20", "/archive/main.zip?ref=v1&path=src",
        "#section_1_installing_the_library", "#classwidget_1a5f3c0de5f3c0de5f3c0de5f3c0de5f3", "/wiki/Guide#setup",
        "#user-content-api-token", "?")),
    "http://www.github.com/acme/widgets#readme", "https://gitlab.com/acme/tools/widgets?ref_type=heads",
    "https://gitlab.com/acme/widgets/-/tree/main?ref_type=heads", "https://bitbucket.org/acme/widgets/src/main/?at=main",
    "https://dev.azure.com/acme/p/_git/widgets?path=/src&version=GBmain", f"https://{H}/acme/widgets.git",
    f"https://{H}/cgit/widgets.git/?h=main", f"https://{H}/cgit/widgets.git/commit/?id={SHA}", f"https://{H}/w.git?v=2",
    f"https://{H}:8443/acme/widgets.git#v1.0", f"https://{H}/Acme.C#/Alpha", f"https://{H}/acme/C%23Lib.git",
    f"https://{H}/acme/R&D.git", f"https://{H}/a;b/widgets.git", f"https://{H}/a%20b/widgets.git", f"https://{H}/a@b/w.git",
    f"https://{H}/@acme/widgets", f"https://{H}/acme/widgets@v1.0", "https://[::1]:3000/acme@v1/widgets.git",
    f"ssh://git@{H}/acme/widgets.git", f"ssh://git@{H}:2022/acme/widgets.git#main", f"git@{H}:acme/widgets.git",
    f"git@{H}:acme/widgets#readme", "git@github.com:acme/widgets", f"git+ssh://git@{H}/acme/widgets.git#v1.0",
    f"git+https://{H}/acme/widgets.git#semver:^1.2", "acme/widgets", "acme/widgets#main", "acme/widgets@v1.0",
    "github.com/acme/widgets", "github.com/acme/widgets#readme", "github.com/acme/widgets?tab=readme-ov-file",
    f"{H}/acme/widgets.git?h=main", f"{H}:8443/acme/widgets#a", "localhost:3000/acme/widgets?ref=a"]
PAGES = [f"https://docs.example.test/{rest}" for rest in (
    "", "g#/guide", "index.php?title=Client", "index.php?title=Server&action=raw#a", "g?v=2&keyword=react", "g?session=12",
    "react@18.2.0/index.html?x=a@b.test", "g?code=E100;page=2", f"g?rev={SHA}", "g?id=550e8400-e29b-41d4-a716-446655440000",
    "g?next=https%3A%2F%2Fgithub.com%2Facme", "g?design=1&author=a", "a+b:c/d", "@acme/widgets", "g#token-lifetimes")] + [
    "docs.example.test/index.php?v=2", "docs.example.test#a", "docs.example.test"]
NAMES = ["npm:@acme/widgets", "npm:lib@1.2.3", "@acme/widgets", "react@18.2.0", "lib", "C#", "jane@corp.test", "a?b", "",
         "a sentence, with an @ and a # in it"]
PATHS = ["./lib", "../widgets", "/srv/a@b?c", "/srv/C#/Alpha", "~/src/a@b#c", ".", "C:\\src\\a@b", "D:/work/@acme.io/sdk",
         "file:///srv/a@b?c"]
VALUES = [*REPOSITORIES, *PAGES, *NAMES, *PATHS]
NO_PAGE = ("read by git", "analyzed", "source_repo of a brief", "quick", "Swift package", "registered")  # repositories
MESSAGES = [
    "Could not look up @acme/widgets on npm", "Could not look up react@18.2.0 (timeout)", "see mailto:jane@corp.test/",
    "title=Contact jane@corp.test/x", "at 10:20 jane@corp.test wrote", f"fatal: unable to access 'https://{H}/a/b.git/': (22)",
    f"fatal: Could not read from ssh://git@{H}/a/b.git", f"git@{H}: Permission denied (publickey).", "docker.io/a/b@sha256:ab",
    "https://docs.example.test/react@18/?x=1#a, see [a](https://docs.example.test/@acme)", "{\"a\": \"b@c\"} `x@y`",
    *(f"{value} gave no answer, see {value}." for value in REPOSITORIES[:12])]


@functools.cache
def _module(scripts, name):
    spec = importlib.util.spec_from_file_location(f"{name.replace('-', '_')}_{abs(hash(str(scripts)))}", scripts / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _call(module, *args, stdin=""):
    """What `main` of a script prints and returns, in this process."""
    out, argv, given = io.StringIO(), sys.argv, sys.stdin
    sys.argv, sys.stdin = ["script", *map(str, args)], io.TextIOWrapper(io.BytesIO(stdin.encode()), encoding="utf-8")
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try:
                code = module.main()
            except SystemExit as stop:
                code = stop.code
    finally:
        sys.argv, sys.stdin = argv, given
    return [code or 0, out.getvalue()]


def _scope(value):
    return {"scope_type": "docs-only"} if value in PAGES else {}


def _package(folder, value):
    texts = {"SKILL.md": f"---\nname: w\ndescription: From {value}. Use when needed.\n---\n# w\n{value} <{value}> {value}-b\n",
             "references/a.md": f"see {value}, [{value}]({value}).\n", "context-snippet.md": f"|{value}\n",
             "metadata.json": json.dumps({
                 "name": "w", "version": "1.0.0", "skill_type": "single", "source_authority": "community", "exports": ["a"],
                 "generation_date": NOW[:10], "confidence_tier": "Forge", "description": f"From {value}.",
                 "source_repo": value, "language": "js", "tool_versions": {"skf": "14.6.1"}, "confidence_distribution": {},
                 "doc_sources": [{"url": value, "detected_via": "brief_doc_urls"}], "stats": {},
                 **_scope(value), "upstream_files": {"source_repo": "acme/w" if value in PAGES else value}})}
    for name, text in texts.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text, encoding="utf-8")


def _brief(value, **more):
    return {"name": "w", "target_version": None, "detected_version": "1.0.0", "source_type": "source", "source_repo": value,
            "language": "javascript", "description": f"From {value}. Use when needed.", "forge_tier": "Quick",
            "created": NOW[:10], "created_by": "a", "scope_type": "full-library", "scope_include": ["src/**"],
            "scope_exclude": [], "scope_notes": f"of {value}", **more}


def asks(scripts, folder):
    """{what is asked: a function that answers it for one value} of each function and script that knows of a login. An
    answer holds the addresses and the names a script writes, whether it speaks of a login, and no other of its words."""
    load = lambda name: _module(scripts, name)
    names, tree, root = load("skf-skill-inventory"), load("skf-source-tree"), load("skf-source-root")
    batch, units, briefs = load("skf-disqualify-candidates"), load("skf-count-imports"), load("skf-write-skill-brief")
    check, docs, drafts = load("skf-validate-brief-schema"), load("skf-detect-docs"), load("skf-brief-drafts")
    describe, swift, rw = load("skf-compose-description"), load("skf-scan-manifests"), load("skf-forge-tier-rw")
    versions, gate, update = load("skf-library-versions"), load("skf-validate-output"), load("skf-build-change-manifest")
    envelope, licence = load("skf-emit-result-envelope"), load("skf-upstream-license")
    quick, stack = load("skf-render-quick-metadata"), load("skf-enumerate-stack-skills")
    (folder / "lists.json").write_text('{"exports": ["a"], "scripts": [], "assets": []}', encoding="utf-8")
    (folder / "stats.json").write_text('{"stats": {"scripts_count": 0, "assets_count": 0}, "confidence_distribution": {}}',
                                       encoding="utf-8")
    (folder / "src").mkdir()
    (folder / "src" / "a.ts").write_text("export const a = 1\n" * 200, encoding="utf-8")
    count = iter(range(10 ** 6))

    def new():
        path = folder / f"{next(count)}"
        path.mkdir()
        return path

    def of_a_login(said):
        return bool(re.search(r"\blogin\b|hold a key", said))

    def matched(value):
        skill = {"name": "x", "metadata": {"source_repo": value, **_scope(value)}, "skf_skill": True}
        return [[each["match_reason"], each["source_repo"]] for each in names.compute_matches([skill], value)]

    def written(value, **more):
        path = new() / "b.yaml"

        def held():
            brief = yaml.safe_load(path.read_text(encoding="utf-8"))
            return [brief["name"], brief["source_repo"], brief["description"], brief["scope"].get("notes"),
                    [each["url"] for each in brief.get("doc_urls") or ()]]
        said = _call(briefs, "write", "--target", path, "--from-flat", stdin=json.dumps(_brief(value, **more)))[1]
        if not path.exists():
            return "refused"
        first = held()
        said += _call(briefs, "amend", "--target", path, stdin='{"include": ["lib/**"]}')[1]
        checked = json.loads(_call(check, path)[1])
        return [first, "the same" if held() == first else held(), checked["valid"], checked["brief"]["source_repo"],
                of_a_login(said)]

    def packaged(value):
        at = new() / "w"
        _package(at, value)
        status = lambda: json.loads(_call(gate, at, "--export-gate")[1])["export_status"]
        first = status()
        said = _call(update, "metadata", "--metadata", at / "metadata.json", "--skill-md", at / "SKILL.md", "--lists",
                     folder / "lists.json", "--stats", folder / "stats.json", "--generation-date", NOW, "--project-root",
                     at.parent)[1]
        data = json.loads((at / "metadata.json").read_text(encoding="utf-8"))
        return [first, status(), of_a_login(said), data["name"], data["source_repo"], data["description"],
                data["upstream_files"]["source_repo"], [each["url"] for each in data["doc_sources"]],
                *((at / name).read_text(encoding="utf-8") for name in ("SKILL.md", "references/a.md", "context-snippet.md"))]

    def analyzed(value):
        at = new()
        filtered = json.loads(_call(batch, "filter", "--boundaries", "-", "--source-root", folder / "src", "--tree-dir", at,
                                    f"--project-path={value}", stdin='[{"name": "w", "path": "."}]')[1])
        (at / "u.json").write_text(json.dumps({"units": [{"project_path": value, "name": "w", "path": "."}]}), encoding="utf-8")
        entry = {"target": value, "manifest_name": None, "name": "w"}
        return [filtered["project_path"], [each["name"] for each in filtered["dropped"]],
                json.loads(_call(units, "units-from", "--units-file", at / "u.json", f"--project-path={value}")[1])["units"],
                list(batch._matched_name([entry], value, ".", None)),
                check.check_batch([("c", {"name": "w", "source_repo": value})], [], [value], [str(folder)])["valid"]]

    def registered(value):
        at = new() / "forge-tier.yaml"
        tools = {name: False for name in ("ast_grep", "gh_cli", "qmd", "ccc")}
        held = [{"source_repo": value, "path": "/a", "skill_name": "w"}, {"source_repo": "b", "path": "/b", "skill_name": "w"}]
        at.write_text(rw.render_forge_tier_yaml(rw._payload_from({"tools": tools, "tier": "Quick"}, ccc_index_registry=held)),
                      encoding="utf-8")
        said = json.loads(_call(rw, "register-ccc-index", "--target", at,
                                stdin=json.dumps({"source_repo": value, "path": "/w", "skill_name": "w"}))[1])
        return [said["source_repo"], said["action"], [[each["source_repo"], each["path"]] for each in yaml.safe_load(
            at.read_text(encoding="utf-8"))["ccc_index_registry"]]]

    def recorded(value):
        at = new()
        texts = {"package.json": '{"dependencies": {"lib": "^4", "b": "catalog:"}}', "yarn.lock": f'"lib@^4":\n  r "{value}"\n',
                 "pnpm-workspace.yaml": f"catalog: &c\n  b: {value}\noverrides: {{a: {value}, b: '{value}'}}\n"}
        for name, text in texts.items():
            (at / name).write_text(text, encoding="utf-8")
        built = versions.record(at, ".", ["lib", "b"])
        return [re.findall(r"sha256:(\w{12})", json.dumps(built)), [each["status"] for each in versions.compare(built, at)[0]]]

    def said(text, **more):
        at = new() / "skf-quick-skill-20010203-000000"
        at.mkdir()
        _call(envelope, "record", "--run-dir", at, "--warning", text)
        halt = {"halt_reason": "resolution-failure", "phase": "resolve-target:1", "reason": text, **more}
        shown = _call(envelope, "emit-halt", "--workflow", "skf-quick-skill", "--run-dir", at, "--result-dir", at,
                      stdin=json.dumps(halt))[1]
        results = [json.loads(path.read_text(encoding="utf-8")) for path in sorted(at.glob("*result*.json"))]
        results += [json.loads(line.partition("RESULT_JSON: ")[2]) for line in shown.splitlines() if "RESULT_JSON: " in line]
        return [[each["error"].get("message") or each["error"].get("reason"), each["error"].get("path"), each.get("warnings")]
                for each in results]

    def parsed(value):
        found = tree.parse_remote(value)
        return found and [found, tree._url(value, found), str(tree.clone_path(found).relative_to(tree.workspace_root()))]

    def in_a_stack(value):
        fields = stack.metadata_fields({"source_repo": value, **_scope(value)})
        return [fields["source_repo"], fields["source_repo_basename"]]

    return {
        "recorded as source_repo": lambda value: root.record_repo(value, folder), "matched": matched, "read by git": parsed,
        "recorded as source_root": lambda value: root.record(value, folder), "kind": names.target_kind, "analyzed": analyzed,
        "name": lambda value: list(names.derive_name_with_basis(value)), "clone_url": names.clone_url, "packaged": packaged,
        "described": lambda value: describe.compose("w", value, None)["description"], "source_repo of a brief": written,
        "page of a brief": lambda value: written("acme/w", doc_urls=[{"url": value, "label": "a"}]),
        "documentation brief": lambda value: written(value, source_type="docs-only", scope_type="docs-only", scope_include=[],
                                                     doc_urls=[{"url": value, "label": "a"}]),
        "document": lambda value: [each["url"] for each in docs._recorded_entries([{"url": value}], NOW)],
        "draft": drafts.target_key,
        "Swift package": lambda value: swift.parse_package_swift(f'.package(url: "{value}", from: "1.2.0")')[0],
        "registered": registered, "library versions": recorded, "halt": lambda value: said(f"no {value}", path=value),
        "quick": lambda value: list(quick._recorded(value, value, str(folder))), "in a stack": in_a_stack, "message": said,
        "licence": lambda value: licence._source_name({"source_repo": value, "source_commit": "abc"})}


def _given(asked):
    """The values that this is asked of."""
    return MESSAGES if asked == "message" else [value for value in VALUES if value not in PAGES or asked not in NO_PAGE]


def answers(ask, values, folder):
    """{value: the answer}, as a text without the folder of this run."""
    places = [(place, name) for path, name in ((folder, "<folder>"), (folder.parent, "<above>"), (Path.home(), "<home>"))
              for place in (json.dumps(str(path))[1:-1], str(path), path.as_posix())]

    def answer(value):
        try:
            text = json.dumps(ask(value), ensure_ascii=False, sort_keys=True, default=str)
        except Exception as error:  # noqa: BLE001 - a refusal is an answer too
            text = json.dumps(type(error).__name__)
        for place, name in places:
            text = text.replace(place, name)
        return text.replace(json.dumps(value)[1:-1], "<value>") if len(value) > 3 else text

    return {value: answer(value) for value in values}


def _project(folder):
    """A folder to ask in: an answer can name it and the one above."""
    folder = folder / "above" / "project"
    folder.mkdir(parents=True)
    os.chdir(folder)
    return folder


RECORDED = json.loads(ANSWERS.read_text(encoding="utf-8")) if ANSWERS.exists() else {}


@pytest.mark.skipif(os.name == "nt", reason="the recorded answers hold the paths of a POSIX system")
@pytest.mark.parametrize("asked, part, parts", [
    (asked, part, parts) for asked in RECORDED for parts in (3 if "brief" in asked else 1,) for part in range(parts)])
def test_what_holds_no_login_reads_as_in_14_6_1(asked, part, parts, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for name in ("SKF_WORKSPACE", "HOME"):
        monkeypatch.setenv(name, str(tmp_path / name))
    folder = _project(tmp_path)
    all_of_them, values = asks(SCRIPTS, folder), MESSAGES if asked == "message" else VALUES
    was = {values[place]: answer for answer, places in RECORDED[asked] for place in places}
    assert set(all_of_them) == set(RECORDED) and set(was) == set(_given(asked))
    now = answers(all_of_them[asked], sorted(was)[part::parts], folder)
    moved = [(value, was[value], answer) for value, answer in now.items() if was[value] != answer]
    assert not moved, "\n".join(f"{value}\n  was {old}\n  now {new}" for value, old, new in moved[:5])


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as made:
        os.environ.update({name: str(Path(made) / name) for name in ("SKF_WORKSPACE", "HOME")})
        lines, folder = [], _project(Path(made))
        for asked, ask in asks(Path(sys.argv[1]).resolve(), folder).items():
            same = {}
            for value, answer in answers(ask, _given(asked), folder).items():
                same.setdefault(answer, []).append((MESSAGES if asked == "message" else VALUES).index(value))
            groups = ",\n".join(f"    {json.dumps(each)}" for each in same.items())
            lines.append(f"  {json.dumps(asked)}: [\n{groups}\n  ]")
        ANSWERS.write_text("{\n" + ",\n".join(lines) + "\n}\n", encoding="utf-8")
