"""No login, and no key behind a `?` or a `#`, of a source address in a file or a message; git still gets the login."""
import hashlib
import importlib.util
import json
import ntpath
import os
import re
import shutil
import subprocess
import sys
import types
from pathlib import Path

import pytest
import yaml

SCRIPTS = Path(__file__).resolve().parents[2] / "skills" / "bmod-skf" / "scripts"
HOST = "git.example.test"
CLEAN = f"https://{HOST}/acme/widgets.git"
LOGIN = f"https://user:s3cr3t@{HOST}/acme/widgets.git"


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_") + "_login", SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


ROOT, TREE = load("skf-source-root"), load("skf-source-tree")

FORMS = {
    LOGIN: CLEAN,
    f"https://s3cr3t@{HOST}/acme/widgets.git": CLEAN,
    f"https://user:s3%2Fcr3t@{HOST}/acme/widgets.git": CLEAN,
    f"https://user:s3@cr3t@{HOST}/acme/widgets.git": CLEAN,
    f"https://user:s3/cr3t@{HOST}/acme/widgets.git": CLEAN,
    f"https://user:s3#cr3t@{HOST}/acme/widgets.git": CLEAN,
    f"{CLEAN}?token=s3cr3t": CLEAN,
    f"{CLEAN}#s3cr3t": CLEAN,
    f"https://user:s3cr3t@{HOST}:8443/acme/widgets.git?token=s3cr3t#s3cr3t": f"https://{HOST}:8443/acme/widgets.git",
    f"user:s3cr3t@{HOST}/acme/widgets": f"{HOST}/acme/widgets",
    f"s3cr3t@{HOST}/acme/widgets": f"{HOST}/acme/widgets",
    f"{HOST}/acme/widgets?token=s3cr3t": f"{HOST}/acme/widgets",
    "user:s3cr3t@10.0.0.5:3000/acme/widgets": "10.0.0.5:3000/acme/widgets",
    "user:s3cr3t@localhost:3000/acme/widgets": "localhost:3000/acme/widgets",
    "user:s3cr3t@[::1]/acme/widgets": "[::1]/acme/widgets",
    "user:s3cr3t@gitserver/acme/widgets": "gitserver/acme/widgets",
}
# The user that ssh logs in as is no secret, and without it ssh logs in as somebody else.
SSH = {
    f"ssh://git:s3cr3t@{HOST}/acme/widgets.git": f"ssh://git@{HOST}/acme/widgets.git",
    f"git:s3cr3t@{HOST}:acme/widgets.git": f"git@{HOST}:acme/widgets.git",
    f"git@{HOST}:acme/widgets.git?token=s3cr3t": f"git@{HOST}:acme/widgets.git",
    "git:s3cr3t@gitserver:acme/widgets.git": "git@gitserver:acme/widgets.git",
}
SSH_USERS = [f"ssh://git@{HOST}/acme/widgets.git", f"git@{HOST}:acme/widgets.git", f"git@{HOST}:22/widgets",
             f"ssh://jane@corp.test@{HOST}:2022/p/r/widgets", f"ssh://jane%40corp.test@{HOST}/acme/widgets",
             f"ssh://jane+ci@{HOST}:29418/acme/widgets"]
KEPT = [CLEAN, *SSH_USERS, "acme/widgets", "acme/widgets@v1.0", "npm:@acme/widgets", "npm:lib@1.2.3", "c#/lib",
        f"https://{HOST}/@acme/widgets", f"https://{HOST}/acme/widgets@v1.0", f"https://{HOST}:8443/a@b/c",
        f"https://{HOST}/a%20b:c@d.test/e", f"https://{HOST}/a+b:c@d.test/e",
        "/srv/a@b?c", "./a@b.c/d", "../user:pw@h.test/x", "~/user:pw@h.test/x", "C:\\src\\a@b",
        "D:/work/@acme.io/team/sdk", "C:/Users/jane@corp.test/src/lib", "file:///srv/a@b?c", "", None]


@pytest.mark.parametrize("given, clean", [*FORMS.items(), *SSH.items()])
def test_each_form_loses_its_login_and_its_key(given, clean, tmp_path):
    assert ROOT.without_login(given) == ROOT.without_login(given, page=False) == clean
    assert ROOT.record_repo(given, tmp_path) == clean
    assert ROOT.without_login(clean) == clean


@pytest.mark.parametrize("given", KEPT)
def test_any_other_value_stays(given, tmp_path):
    assert ROOT.without_login(given) == ROOT.without_login(given, page=False) == given
    assert ROOT.record_repo(given, tmp_path, ntpath) == given or given.startswith(("/", "~", ".", "C:\\", "file:"))


def test_a_page_keeps_what_names_it():
    """`page` says what the address is; with None it is a page unless Skill Forge takes it for a repository."""
    for page in ("https://docs.example.test/api?version=3#/guide", "https://wiki.example.test/index.php?title=Client"):
        given = page.replace("//", "//user:s3cr3t@", 1)
        assert ROOT.without_login(given) == ROOT.without_login(given, page=True) == ROOT.record_repo(given) == page
        assert ROOT.without_login(given, page=False) == re.split("[?#]", page)[0]
    assert ROOT.without_login(f"{CLEAN}?a=b", page=True) == f"{CLEAN}?a=b"


def test_a_repository_is_told_from_a_page_as_the_names_of_skills_are():
    inventory = load("skf-skill-inventory")
    for host in (*inventory.GIT_HOSTS, *(f"www.{host}" for host in inventory.GIT_HOSTS)):
        assert ROOT.without_login(f"https://{host}/acme/widgets?tab=x#y") == f"https://{host}/acme/widgets"
    for path in ("/acme/widgets.git", "/acme/widgets.git/", "/acme/_git/widgets", "/acme/widgets", "/acme/x.git/y", ""):
        given = f"https://{HOST}{path}?x=1"
        assert (ROOT.without_login(given) == given) == bool(inventory._docs_host(given)), path


def test_a_folder_of_that_name_is_no_address(tmp_path, monkeypatch):
    for name in ("lib@a.b", "samples.net/c#"):
        (tmp_path / name / "src").mkdir(parents=True)
        assert ROOT.without_login(f"{name}/src", page=False, folder=tmp_path) == f"{name}/src"
        assert ROOT.record_repo(f"{name}/src", tmp_path) == f"./{name}/src"
    monkeypatch.chdir(tmp_path)
    assert ROOT.without_login("lib@a.b/src") == "lib@a.b/src"
    assert ROOT.record("moved.net/c#/lib", tmp_path) == "moved.net/c#/lib"  # a source_root that is not there now


def test_a_message_holds_no_login():
    known = (LOGIN, CLEAN)
    said = f"Could not reach {LOGIN} (fatal: could not read Password for 'https://s3cr3t@{HOST}')"
    assert "cr3t" not in ROOT.in_message(said, known)
    odd = f"https://user:s3/cr3t@{HOST}/acme/widgets.git"
    assert "cr3t" not in ROOT.in_message(f"unable to access '{odd}/'", (odd, CLEAN))
    for form in (f"user:s3cr3t@{HOST}/a/b", f"git:s3cr3t@{HOST}:a/b", f"git://u:s3cr3t@{HOST}/a", f"ftp://u:s3cr3t@{HOST}/a",
                 f"look up s3cr3t@{HOST}", f"ssh://git:s3cr3t@{HOST}/a"):
        assert "cr3t" not in ROOT.in_message(f"no answer from {form}"), form
    kept = "ssh://git@h/a, ssh://jane@h.test/a, git@h:a/b, https://h/@a/b, npm:lib@1.2.3/x and postgres://u:p@h/db"
    assert ROOT.in_message(kept) == kept


def test_a_file_of_a_skill_loses_that_login_alone():
    text = f"{LOGIN}\nhttps://user:s3cr3t@{HOST}/acme/widgets/blob/main/a.md\nhttps://user:password@example.test/x\n"
    assert ROOT.cut(text, (LOGIN, CLEAN)) == (
        f"{CLEAN}\nhttps://{HOST}/acme/widgets/blob/main/a.md\nhttps://user:password@example.test/x\n")


LIBRARIES, WRITER, SWIFT, MANIFEST = (load(name) for name in (
    "skf-library-versions", "skf-write-skill-brief", "skf-scan-manifests", "skf-build-change-manifest"))


@pytest.mark.parametrize("read, start, unit, end", [
    (ROOT.without_login, "https://", "a:", "/@h.test/a"), (ROOT.in_message, "", "+", "@h.test/a"), (ROOT.in_message, "", "(a:", ""),
    (ROOT.in_message, "", "https://u:p@", ""), (lambda text: LIBRARIES._whole(text.encode()), "", "github:", ""),
    (lambda text: LIBRARIES._whole(text.encode()), "", "://", ""), (WRITER._looks_to_hold_a_key, "", "?a", "!"),
    (WRITER._looks_to_hold_a_key, "?", "token", "!="), (WRITER._AT_RE.match, "https://", "/@", ""),
    (lambda text: SWIFT.parse_package_swift(f'.package(url: "{text}", from: "1.2.0")'), "", ";", "@"),
    (MANIFEST._manual_blocks, "", "<!-- [MANUAL: ", ""), (MANIFEST._manual_blocks, "", "<!-- [MANUAL:a] -->", "")])
def test_a_long_text_is_read_in_time_with_its_length(read, start, unit, end, cpu_growth):
    """A file of a project, an address or git's own words, made to be read again from each of its parts."""
    assert cpu_growth(lambda length: read(start + unit * (length // len(unit)) + end), 5_000, 40_000) < 24


def _run(script, *args, stdin="", env=None):
    return subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)], input=stdin, text=True,
                          encoding="utf-8", capture_output=True, env={**os.environ, **(env or {})})


def _context(source_repo, **more):
    return {"name": "widgets", "target_version": None, "detected_version": "1.0.0", "source_type": "source",
            "source_repo": source_repo, "language": "javascript",
            "description": f"The widgets skill, from {source_repo}. Use when working with it.", "forge_tier": "Quick",
            "created": "2026-12-30", "created_by": "a", "scope_type": "full-library", "scope_include": ["src/**"],
            "scope_exclude": [], "scope_notes": "", **more}


@pytest.mark.parametrize("given", FORMS)
def test_the_brief_holds_none_and_its_writer_says_so(given, tmp_path):
    docs = [{"url": "https://user:s3cr3t@docs.example.test/g?v=2", "label": "g"}]
    ran = _run("skf-write-skill-brief.py", "write", "--target", tmp_path / "skill-brief.yaml", "--from-flat",
               stdin=json.dumps(_context(given, doc_urls=docs)))
    assert ran.returncode == 0, ran.stderr
    text = (tmp_path / "skill-brief.yaml").read_text(encoding="utf-8")
    assert "cr3t" not in text + ran.stdout
    assert yaml.safe_load(text)["source_repo"] == FORMS[given]
    assert "credential helper" in ran.stdout and "looks to hold a key" not in ran.stdout


def test_a_key_that_can_name_a_page_stays_and_is_named(tmp_path):
    page = "https://docs.example.test/g?api_key=s3cr3t"
    ran = _run("skf-write-skill-brief.py", "write", "--target", tmp_path / "skill-brief.yaml", "--from-flat",
               stdin=json.dumps(_context(CLEAN, doc_urls=[{"url": page, "label": "g"}])))
    assert page in (tmp_path / "skill-brief.yaml").read_text(encoding="utf-8")
    assert "looks to hold a key" in ran.stdout and "s3cr3t" not in ran.stdout and "credential helper" not in ran.stdout


def test_an_address_that_may_still_hold_a_login_is_named(tmp_path):
    for given, warned in ((f"https://user:12/s3cr3t@{HOST}/a/b.git", True), (f"https://user%3As3cr3t%40{HOST}/a/b.git", True),
                          (f"s3cr3t@{HOST}:8443/a/b", True), (f"git@{HOST}:22/b", False), (f"https://{HOST}/@a/b", False)):
        ran = _run("skf-write-skill-brief.py", "write", "--target", tmp_path / "skill-brief.yaml", "--from-flat",
                   stdin=json.dumps(_context(given)))
        assert ("cannot tell from a login" in ran.stdout) == warned, ran.stdout + ran.stderr
        assert "s3cr3t" not in "".join(json.loads(ran.stdout)["warnings"])


def test_a_documentation_brief_keeps_its_page(tmp_path):
    page = "https://wiki.example.test/index.php?title=Client"
    given = page.replace("//", "//user:s3cr3t@")
    ran = _run("skf-write-skill-brief.py", "write", "--target", tmp_path / "skill-brief.yaml", "--from-flat",
               stdin=json.dumps(_context(given, source_type="docs-only", scope_type="docs-only", scope_include=[],
                                         doc_urls=[{"url": given, "label": "c"}])))
    text = (tmp_path / "skill-brief.yaml").read_text(encoding="utf-8")
    brief = yaml.safe_load(text)
    assert brief["source_repo"] == brief["doc_urls"][0]["url"] == page and page in brief["description"], ran.stderr
    assert "cr3t" not in text + ran.stdout and "credential helper" not in ran.stdout
    (tmp_path / "old.yaml").write_text(text.replace(page, given), encoding="utf-8")
    shown = json.loads(_run("skf-validate-brief-schema.py", tmp_path / "old.yaml").stdout)["brief"]
    assert shown == brief


def test_an_amended_brief_and_its_copy_hold_none(tmp_path):
    brief = {"name": "widgets", "version": "1.0.0", "source_type": "source", "source_repo": LOGIN, "language": "js",
             "description": f"From {LOGIN}. Use when needed.", "forge_tier": "Quick", "created": "2026-12-30",
             "created_by": "a", "scope": {"type": "full-library", "include": ["src/**"], "exclude": [], "notes": ""}}
    file, amend = tmp_path / "skill-brief.yaml", ("skf-write-skill-brief.py", "amend", "--target")
    file.write_text("# mine\n" + yaml.safe_dump(brief), encoding="utf-8")
    first = _run(*amend, file, stdin=json.dumps({"exclude": ["docs/**"]}))
    copies = "".join(path.read_text(encoding="utf-8") for path in tmp_path.iterdir())
    assert first.returncode == 0 and "cr3t" not in copies + first.stdout and "# mine" in copies
    assert yaml.safe_load(file.read_text(encoding="utf-8"))["source_repo"] == CLEAN
    assert "credential helper" in json.loads(first.stdout)["warnings"][0]
    assert "warnings" not in json.loads(_run(*amend, file, stdin=json.dumps({"exclude": ["a/**"]})).stdout)


@pytest.mark.parametrize("tail, key", [
    *((tail, True) for tail in ("?token=x", "?api_key=x", "?pat=x", "?pwd=x", "?jwt=x", "?code=x", "?a=b&sig=x", ";token=x",
                                "#access_token=x", "#/guide?token=x", "?0123456789abcdef0123456789abcdef")),
    *((tail, False) for tail in ("", "?path=/docs", "?design=1", "?author=a", "?v=2", "#/guide", "?title=Client",
                                 "#section-2-of-the-guide-to-getting-started", "#thenameofoneverylongsection",
                                 "#diff-0123456789abcdef0123456789abcdef"))])
def test_a_page_with_what_looks_like_a_key_is_named(tail, key):
    writer = load("skf-write-skill-brief")
    _, notes = writer._drop_logins({"doc_urls": [{"url": f"https://docs.example.test/g{tail}"}]})
    assert bool(notes) == key


def test_a_step_reads_an_old_brief_without_its_login(tmp_path):
    brief = {"name": "widgets", "version": "1.0.0", "source_type": "source", "source_repo": LOGIN, "language": "js",
             "description": f"From {LOGIN}. Use when needed.", "forge_tier": "Quick", "created": "2026-12-30",
             "created_by": "a", "scope": {"type": "full-library", "include": ["src/**"], "exclude": [], "notes": ""}}
    (tmp_path / "b.yaml").write_text(yaml.safe_dump(brief), encoding="utf-8")
    ran = _run("skf-validate-brief-schema.py", tmp_path / "b.yaml")
    assert ran.returncode == 0 and "cr3t" not in ran.stdout
    assert json.loads(ran.stdout)["brief"]["source_repo"] == CLEAN


def test_old_and_clean_addresses_name_one_source(tmp_path):
    drafts = load("skf-brief-drafts")
    assert {drafts.target_key(form) for form in (LOGIN, CLEAN)} == {drafts.target_key(CLEAN)}
    assert {TREE.parse_remote(form) for form in FORMS if HOST in form} == {TREE.parse_remote(CLEAN)}
    assert TREE.parse_remote(f"git:s3cr3t@{HOST}:acme/widgets") is None  # ssh takes no password in this form
    check = load("skf-validate-brief-schema").check_batch
    for brief, path in ((CLEAN, LOGIN), (LOGIN, CLEAN)):
        assert check([("c", {"name": "w", "source_repo": brief})], [], [path], [str(tmp_path)])["valid"]
    inventory = load("skf-skill-inventory")
    skill = {"name": "other", "metadata": {"source_repo": LOGIN}, "skf_skill": True}
    match = inventory.compute_matches([skill], CLEAN)
    assert match[0]["match_reason"] == "url" and match[0]["source_repo"] == CLEAN
    batch = load("skf-disqualify-candidates")
    [name] = [{"target": LOGIN, "manifest_name": None, "name": "widgets"}]
    assert batch._matched_name([name], CLEAN, ".", None)[0] == batch._matched_name([name], LOGIN, ".", None)[0] == "widgets"
    assert batch._project_key(LOGIN) == batch._project_key(CLEAN) and batch._project_key("./src/") == "src"


def test_two_pages_of_one_site_are_two_sources():
    inventory, wiki = load("skf-skill-inventory"), "https://wiki.example.test/index.php?title="
    skill = {"name": "wiki", "metadata": {"source_repo": f"{wiki}Server".replace("//", "//user:s3cr3t@")}, "skf_skill": True}
    assert inventory.compute_matches([skill], f"{wiki}Client") == []
    assert inventory.compute_matches([skill], f"{wiki}Server")[0]["source_repo"] == f"{wiki}Server"


def test_the_registry_replaces_the_old_entry(tmp_path):
    target = tmp_path / "forge-tier.yaml"
    entry = {"source_repo": CLEAN, "path": "/w", "skill_name": "widgets"}
    rw = load("skf-forge-tier-rw")
    tools = {name: False for name in ("ast_grep", "gh_cli", "qmd", "ccc")}
    target.write_text(rw.render_forge_tier_yaml(rw._payload_from({"tools": tools, "tier": "Quick"},
                                                                ccc_index_registry=[entry])), encoding="utf-8")
    target.write_text(target.read_text(encoding="utf-8").replace(CLEAN, LOGIN), encoding="utf-8")  # as 14.6.1 wrote it
    assert "s3cr3t" in target.read_text(encoding="utf-8")
    ran = _run("skf-forge-tier-rw.py", "register-ccc-index", "--target", target,
               stdin=json.dumps(entry))
    assert json.loads(ran.stdout)["action"] == "replaced", ran.stderr
    assert "cr3t" not in target.read_text(encoding="utf-8")


def test_a_name_and_a_description_hold_no_key():
    inventory = load("skf-skill-inventory")
    assert {inventory.derive_name(form) for form in FORMS} == {"widgets"}
    assert inventory.derive_name("https://user:s3cr3t@docs.example.test/g?key=s3cr3t") == "docs-example-test"
    described = load("skf-compose-description").compose("widgets", LOGIN, None)["description"]
    assert "cr3t" not in described and CLEAN in described


# --- git ---


@pytest.fixture
def server(tmp_path, monkeypatch):
    """`HOST` answers an address with the login from a repository, and one without it with nothing."""
    work = tmp_path / "work"
    git = lambda *args: subprocess.run(["git", "-C", str(work), *args], check=True, capture_output=True, text=True).stdout
    work.mkdir()
    git("init", "-q", "-b", "main", ".")
    (work / "a.txt").write_text("a", encoding="utf-8")
    git("add", ".")
    git("-c", "user.name=a", "-c", "user.email=a@example.test", "commit", "-qm", "one")
    git("tag", "v1.0.0")
    asked = tmp_path / "asks" / "acme"
    asked.mkdir(parents=True)
    subprocess.run(["git", "clone", "-q", "--bare", str(work), str(asked / "widgets.git")], check=True)
    for number, (url, folder) in enumerate(((f"https://user:s3cr3t@{HOST}/", tmp_path / "asks"),
                                            (f"https://{HOST}/", tmp_path / "nothing"))):
        monkeypatch.setenv(f"GIT_CONFIG_KEY_{number}", f"url.{folder.as_posix()}/.insteadOf")
        monkeypatch.setenv(f"GIT_CONFIG_VALUE_{number}", url)
    monkeypatch.setenv("GIT_CONFIG_COUNT", "2")
    monkeypatch.setenv("SKF_WORKSPACE", str(tmp_path / "ws"))
    return git("rev-parse", "HEAD").strip()


def _metadata(tmp_path, source_repo, sha):
    path = tmp_path / "metadata.json"
    path.write_text(json.dumps({
        "source_repo": source_repo, "source_ref": "v1.0.0", "source_commit": sha,
        "source_root": str(tmp_path / "ws" / "repos" / HOST / "acme" / "widgets")}), encoding="utf-8")
    return path


def test_a_skill_is_read_again_once_its_login_is_gone(tmp_path, server):
    """Built with the login in its address, updated (which cleans metadata.json), then read again on that machine."""
    old = _metadata(tmp_path, LOGIN, server)
    built = json.loads(_run("skf-source-tree.py", "resolve", "--metadata", old, "--target-ref", "v1.0.0",
                            "--update-clone").stdout)
    assert built["status"] == "ready" and built["clone_created"]
    assert "cr3t" not in (Path(built["tree"]).parent / "run.json").read_text(encoding="utf-8")
    now = _metadata(tmp_path, ROOT.record_repo(LOGIN, tmp_path), server)
    assert "cr3t" not in now.read_text(encoding="utf-8")
    for ref in ([], ["--target-ref", "v1.0.0"]):
        ran = _run("skf-source-tree.py", "open", "--metadata", now, "--source-root",
                   json.loads(now.read_text(encoding="utf-8"))["source_root"], *ref)
        assert json.loads(ran.stdout)["status"] == "ready", ran.stdout


def test_a_clone_with_no_login_changes_no_address(tmp_path, server):
    calls = []
    TREE._git, kept = (lambda *args, **kw: calls.append(args) or (0, b"https://git.example.test/acme/widgets.git\n", "")), TREE._git
    try:
        assert TREE._fetch_url(CLEAN, TREE.parse_remote(CLEAN), "/clone") == CLEAN
        assert TREE._fetch_url(LOGIN, TREE.parse_remote(LOGIN), None) == LOGIN  # what a file still holds goes to git
    finally:
        TREE._git = kept
    assert len(calls) == 1  # no call to the network


@pytest.mark.parametrize("origin, used", [
    (LOGIN, True), (LOGIN.removesuffix(".git"), True), (LOGIN.replace(HOST, HOST.upper()) + "/", True),
    (LOGIN.replace("https", "http", 1), False), (LOGIN.replace(HOST, f"{HOST}:8443"), False),
    (LOGIN.replace("acme", "ACME"), False), (f"ssh://git:s3cr3t@{HOST}/acme/widgets.git", False)])
def test_the_clones_login_goes_to_the_same_address_alone(origin, used, monkeypatch):
    asked = []
    monkeypatch.setattr(TREE, "_git", lambda *args, **kw: asked.append(args) or (0, origin.encode() + b"\n", b""))
    assert TREE._fetch_url(CLEAN, TREE.parse_remote(CLEAN), "/clone") == (origin if used else CLEAN)
    assert len(asked) == 1 + used


@pytest.mark.parametrize("answer, used", [((0, b"", b""), True), ((128, b"", b"fatal: Authentication failed"), False),
                                          (None, True)])
def test_a_login_the_server_refuses_is_not_used(answer, used, monkeypatch):
    """git's credential helper is asked then; a time limit is no refusal."""
    monkeypatch.setattr(TREE, "_git", lambda folder, command, *args, **kw: (
        (0, LOGIN.encode(), b"") if command == "config" else answer))
    assert TREE._fetch_url(CLEAN, TREE.parse_remote(CLEAN), "/clone") == (LOGIN if used else CLEAN)


@pytest.mark.parametrize("staged", [{"source_repo": LOGIN}, _context(LOGIN)], ids=["given", "context"])
@pytest.mark.parametrize("origin", [None, CLEAN, LOGIN.replace("s3cr3t", "0ld")])
def test_a_brief_without_its_login_is_read_where_the_typed_address_was(origin, staged, tmp_path, server):
    """What Analyze Source and Brief Skill run on an address with a login, then what Create Skill runs on their brief."""
    clone = tmp_path / "ws" / "repos" / HOST / "acme" / "widgets"
    if origin:  # a clone that was made without a login, or with an older one
        subprocess.run(["git", "clone", "-q", LOGIN, str(clone)], check=True)
        subprocess.run(["git", "-C", str(clone), "config", "remote.origin.url", origin], check=True)
    brief = tmp_path / "skill-brief.yaml"
    assert _run("skf-write-skill-brief.py", "write", "--target", brief, "--from-flat",
                stdin=json.dumps(_context(LOGIN))).returncode == 0
    create = ("skf-source-tree.py", "resolve", "--brief", brief, "--update-clone")
    assert json.loads(_run(*create).stdout)["reason"] == "upstream-unreachable"
    (tmp_path / "staged.json").write_text(json.dumps(staged), encoding="utf-8")
    first = json.loads(_run("skf-source-tree.py", "resolve", "--brief", tmp_path / "staged.json", "--update-clone").stdout)
    assert first["status"] == "ready" and first["clone_created"] == (origin is None)
    assert json.loads(_run("skf-source-tree.py", "close", "--tree", first["tree"]).stdout)["status"] == "removed"
    assert json.loads(_run(*create).stdout)["status"] == "ready"


@pytest.mark.parametrize("origin, read, kept", [
    (CLEAN, LOGIN, LOGIN), (LOGIN, CLEAN, LOGIN), (LOGIN.replace(HOST, f"{HOST}:8443"), LOGIN, None),
    (f"ssh://git@{HOST}/acme/widgets.git", LOGIN, None)])
def test_a_clone_takes_the_login_of_its_own_address_alone(origin, read, kept, tmp_path):
    git = lambda *args: subprocess.run(["git", "-C", str(tmp_path), *args], check=True, capture_output=True, text=True).stdout
    git("init", "-q")
    git("config", "remote.origin.url", origin)
    TREE._keep_login(tmp_path, read)
    assert git("config", "--get", "remote.origin.url").strip() == (kept or origin)


def test_a_clone_that_a_run_leaves_alone_keeps_its_address(tmp_path, server):
    """Another run may still be writing a clone whose HEAD names no commit."""
    clone = tmp_path / "ws" / "repos" / HOST / "acme" / "widgets"
    for args in (["init", "-q", str(clone)], ["-C", str(clone), "config", "remote.origin.url", CLEAN]):
        subprocess.run(["git", *args], check=True)
    (tmp_path / "given.json").write_text(json.dumps({"source_repo": LOGIN}), encoding="utf-8")
    ran = json.loads(_run("skf-source-tree.py", "resolve", "--brief", tmp_path / "given.json", "--update-clone").stdout)
    assert (ran["status"], ran["clone_status"], ran["clone_skip_reason"]) == ("ready", "skipped", "head-unverified")
    assert "s3cr3t" not in (clone / ".git" / "config").read_text(encoding="utf-8")


def test_two_servers_on_one_host_are_two_sources(tmp_path, server, monkeypatch):
    """The folder of SKF's clone names neither the port nor the scheme: what `open` reads is what the file names."""
    other = tmp_path / "other"
    shutil.copytree(tmp_path / "work", other)
    subprocess.run(["git", "-C", str(other), "-c", "user.name=a", "-c", "user.email=a@example.test", "commit", "-q",
                    "--allow-empty", "-m", "two"], check=True)
    commit = subprocess.run(["git", "-C", str(other), "rev-parse", "HEAD"], check=True, capture_output=True,
                            text=True).stdout.strip()
    monkeypatch.setenv("GIT_CONFIG_KEY_2", f"url.{other.as_posix()}/.insteadOf")
    monkeypatch.setenv("GIT_CONFIG_VALUE_2", f"https://{HOST}:8443/acme/widgets.git")
    monkeypatch.setenv("GIT_CONFIG_COUNT", "3")
    clone = tmp_path / "ws" / "repos" / HOST / "acme" / "widgets"
    subprocess.run(["git", "clone", "-q", LOGIN, str(clone)], check=True)
    path = _metadata(tmp_path, f"https://{HOST}:8443/acme/widgets.git", commit)
    path.write_text(path.read_text(encoding="utf-8").replace("v1.0.0", "main"), encoding="utf-8")
    ran = json.loads(_run("skf-source-tree.py", "open", "--metadata", path, "--source-root", clone,
                          "--target-ref", "main").stdout)
    assert ran["status"] == "ready" and commit in json.dumps(ran) and server not in json.dumps(ran)


def test_the_scheduled_check_reads_through_the_clones_login(tmp_path, server):
    sentinel = load("skf-drift-sentinel")
    trees = sentinel._sibling("skf-source-tree.py")
    asked = lambda name: types.SimpleNamespace(trees=trees, folder=Path(shutil.copytree(tmp_path / "asks", tmp_path / name)),
                                               go_on=lambda: None)
    source = {"repo": CLEAN, "ref": "v1.0.0", "commit": server}
    with pytest.raises(sentinel._CheckFailed) as stop:
        sentinel._ask(source, asked("one"))
    assert "cr3t" not in str(stop.value)
    subprocess.run(["git", "clone", "-q", LOGIN, str(tmp_path / "ws" / "repos" / HOST / "acme" / "widgets")], check=True)
    assert sentinel._ask(source, asked("two"))["status"] == "unchanged"


def test_the_scheduled_check_says_how_to_give_git_the_login(tmp_path, server, monkeypatch):
    sentinel = load("skf-drift-sentinel")
    drift = sentinel._sibling("skf-check-workspace-drift.py")
    monkeypatch.setattr(drift, "upstream", lambda *args, **kw: {
        "status": "fetch-failed", "fetch_error": f"fatal: could not read Username for 'https://{HOST}'"})
    run = types.SimpleNamespace(trees=sentinel._sibling("skf-source-tree.py"), folder=tmp_path, go_on=lambda: None)
    with pytest.raises(sentinel._CheckFailed, match="credential helper"):
        sentinel._ask({"repo": CLEAN, "ref": "v1.0.0", "commit": server}, run)


def test_git_gets_the_address_as_it_was_typed():
    for form in (LOGIN, f"https://s3cr3t@{HOST}/acme/widgets.git", f"ssh://git@{HOST}/acme/widgets.git"):
        assert TREE._url(form, TREE.parse_remote(form)) == form


@pytest.mark.parametrize("error", ["fatal: could not read Username for 'https://git.example.test': terminal prompts "
                                   "disabled", "fatal: Authentication failed for 'https://git.example.test/'"])
def test_a_stop_for_a_login_says_what_to_do(error):
    out = TREE._shown({"message": f"Could not reach {LOGIN} ({error})", "warnings": [f"x {LOGIN}"]}, LOGIN)
    assert "cr3t" not in json.dumps(out)
    assert "credential helper" in out["message"] and "ssh" in out["message"] and f"git ls-remote {CLEAN}" in out["message"]
    assert TREE._shown({"message": "Could not reach x (fatal: Could not resolve host)"}, CLEAN)["message"].endswith("host)")
    answered = {"message": f"GitHub answered for x, but its tag list could not be read ({error})."}
    assert TREE._shown(dict(answered), "")["message"].endswith(").")


# --- the written results ---


def test_a_result_holds_none(tmp_path):
    run = tmp_path / "skf-quick-skill-20261230-000000"
    run.mkdir()
    asked = f"{CLEAN}?token=s3cr3t"
    _run("skf-emit-result-envelope.py", "record", "--run-dir", run, "--warning", f"no answer from {LOGIN}")
    ran = _run("skf-emit-result-envelope.py", "emit-halt", "--workflow", "skf-quick-skill", "--run-dir", run,
               "--result-dir", run, stdin=json.dumps({"halt_reason": "resolution-failure", "phase": "resolve-target:1",
                                                      "path": asked, "reason": f"{asked} gave no answer"}))
    written = "".join(path.read_text(encoding="utf-8") for path in run.glob("*result*.json"))
    assert ran.returncode == 0 and HOST in ran.stdout, ran.stderr
    assert "cr3t" not in ran.stdout + written


@pytest.mark.parametrize("gone, body", [
    ("skf-source-root.py", None), ("skf-source-root.py", "raise RuntimeError\n"), ("skf-source-root.py", "def (\n"),
    ("skf-source-root.py", "x = 1\n"), ("skf-library-versions.py", None), ("skf-scan-manifests.py", None),
    ("skf-source-tree.py", None)])
def test_a_halt_is_printed_whatever_helper_is_missing(gone, body, tmp_path):
    scripts = shutil.copytree(SCRIPTS, tmp_path / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
    (scripts / gone).unlink()
    if body is not None:
        (scripts / gone).write_text(body, encoding="utf-8")
    ran = _run(scripts / "skf-emit-result-envelope.py", "emit-halt", "--workflow", "skf-analyze-source", stdin=json.dumps(
        {"halt_reason": "resolution-failure", "mode": "auto", "phase": "init:4", "path": f"{CLEAN}?x=1", "reason": f"no {gone}"}))
    assert ran.returncode == 0 and gone in ran.stdout, ran.stderr


def test_the_units_of_an_analysis_hold_none(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.ts").write_text("export const a = 1\n" * 200, encoding="utf-8")
    ran = _run("skf-disqualify-candidates.py", "filter", "--boundaries", "-", "--source-root", tmp_path / "src",
               "--tree-dir", tmp_path / "trees", f"--project-path={LOGIN}", stdin='[{"name": "w", "path": "."}]')
    assert json.loads(ran.stdout)["project_path"] == CLEAN, ran.stderr


def test_a_batch_summary_holds_none(tmp_path):
    (tmp_path / "targets.txt").write_text(f"{LOGIN}\n", encoding="utf-8")
    run = tmp_path / "skf-quick-skill-ab12cd34"
    run.mkdir()
    batch = lambda *args: _run("skf-quick-batch.py", *args, "--run-dir", run)
    batch("start", tmp_path / "targets.txt")
    folder = Path(json.loads(batch("next").stdout)["run_dir"])
    (folder / "halt.json").write_text(json.dumps({"phase": "a", "halt_reason": "resolution-failure", "reason": "b"}),
                                      encoding="utf-8")
    batch("record", "--batch", 1)
    batch("summarize", "--output-dir", tmp_path / "out")
    [first, second] = [path.read_text(encoding="utf-8") for path in (tmp_path / "out").iterdir()]
    assert "cr3t" not in first + second and json.loads(first)["results"][0]["target"] == CLEAN


def test_the_records_of_a_built_skill_hold_none(tmp_path):
    """What Update Skill writes again, the licence record and a document that metadata.json lists."""
    manifest = load("skf-build-change-manifest")
    old = {"source_repo": LOGIN, "source_root": LOGIN, "upstream_files": {"source_repo": LOGIN}}
    manifest._record_metadata_paths(old, tmp_path)
    assert old == {"source_repo": CLEAN, "source_root": CLEAN, "upstream_files": {"source_repo": CLEAN}}
    licence = load("skf-upstream-license")
    assert licence._source_name({"source_repo": LOGIN, "source_commit": "abc"}).startswith(f"{CLEAN} ")
    [entry] = load("skf-detect-docs")._recorded_entries(
        [{"url": "https://user:s3cr3t@docs.example.test/g?v=2"}, {"url": "https://docs.example.test/g?v=2"}], "now")
    assert entry["url"] == "https://docs.example.test/g?v=2"


def _package(folder, source_repo, **more):
    """A package as 14.6.1 wrote it, with the address in each file."""
    (folder / "references").mkdir(parents=True)
    (folder / "SKILL.md").write_text(
        f"---\nname: widgets\ndescription: The widgets skill, from {source_repo}. Use when needed.\n---\n# widgets\n"
        f"From {source_repo}\n\n<!-- [MANUAL:a] -->\nmine {source_repo}\n<!-- [/MANUAL:a] -->\n", encoding="utf-8")
    (folder / "references" / "a.md").write_text(f"see {source_repo}\n", encoding="utf-8")
    (folder / "context-snippet.md").write_text(f"|{source_repo}\n", encoding="utf-8")
    (folder / "metadata.json").write_text(json.dumps({
        "name": "widgets", "version": "1.0.0", "skill_type": "single", "source_authority": "community", "exports": ["a"],
        "generation_date": "2026-12-30", "confidence_tier": "Forge", "description": f"From {source_repo}.",
        "source_repo": source_repo, "language": "js", "tool_versions": {"skf": "14.6.1"}, "confidence_distribution": {},
        "stats": {}, **more}, indent=2), encoding="utf-8")
    return folder


def _updated(package):
    (package.parent / "lists.json").write_text('{"exports": ["a"], "scripts": [], "assets": []}', encoding="utf-8")
    (package.parent / "stats.json").write_text(
        '{"stats": {"scripts_count": 0, "assets_count": 0}, "confidence_distribution": {"t1": 0}}', encoding="utf-8")
    return _run("skf-build-change-manifest.py", "metadata", "--metadata", package / "metadata.json", "--skill-md",
                package / "SKILL.md", "--lists", package.parent / "lists.json", "--stats", package.parent / "stats.json",
                "--generation-date", "2026-12-30T00:00:00Z", "--project-root", package.parent)


def test_an_updated_package_holds_the_login_in_no_file_but_a_block_of_the_user(tmp_path):
    package = _package(tmp_path / "widgets", LOGIN)
    ran = _updated(package)
    left = [(path.name, line) for path in package.rglob("*") if path.is_file()
            for line in path.read_text(encoding="utf-8").splitlines() if "s3cr3t" in line]
    assert ran.returncode == 0 and left == [("SKILL.md", f"mine {LOGIN}")], ran.stderr
    assert CLEAN in json.loads((package / "metadata.json").read_text(encoding="utf-8"))["description"]
    notes = " ".join(json.loads(ran.stdout)["warnings"])
    assert "metadata.json, SKILL.md, context-snippet.md, references/a.md" in notes and "[MANUAL:a] of SKILL.md" in notes
    assert "s3cr3t" not in ran.stdout + ran.stderr
    was = {path: path.read_bytes() for path in package.rglob("*.md")}
    again = _updated(package)  # the address is clean now: nothing to say, nothing to change
    assert "source-login" not in again.stdout and was == {path: path.read_bytes() for path in package.rglob("*.md")}


def test_an_update_leaves_the_metadata_it_read_as_it_was(tmp_path):
    """The login to look for in the Markdown is the one of that metadata, read after the clean address was made."""
    read = {"version": "1.0.0", "source_repo": LOGIN, "source_root": LOGIN, "upstream_files": {"source_repo": LOGIN},
            "doc_sources": [{"url": f"file://{tmp_path.as_posix()}/README.md", "detected_via": "readme_always"}],
            "exports": [], "stats": {"effective_denominator": 3}, "tool_versions": {"skf": "14.6.1"}}
    was = json.dumps(read)
    left, _ = MANIFEST.update_metadata(read, {"exports": ["a"], "scripts": [], "assets": []},
                                       {"stats": {"scripts_count": 0, "assets_count": 0}, "confidence_distribution": {}},
                                       version=None, generation_date="2026-12-30T00:00:00Z", project_root=tmp_path)
    assert json.dumps(read) == was and "cr3t" not in json.dumps(left) and left["doc_sources"] != read["doc_sources"]


def test_a_block_of_the_user_is_found_as_the_other_scripts_find_it():
    mark = "<!-- [{}MANUAL:{}] -->".format
    text = "\n".join((mark("", "a"), "1", mark("/", " a "), mark("", "open"), mark("", "b "), mark("", "in"), mark("/", "in"),
                      mark("/", "b"), mark("", "a"), "2", mark("/", "a"), mark("/", "a"), "é <!--[MANUAL:a b]-->", "3",
                      mark("/", "a b"), mark("/", "none")))
    found = load("skf-hash-content").find_manual_blocks(text.encode())
    assert [(len(text[:start].encode()), name) for start, _, name in MANIFEST._manual_blocks(text)] == [
        (block["byte_offset"], block["name"]) for block in found]
    assert [text[start:stop].count("MANUAL") for start, stop, _ in MANIFEST._manual_blocks(text)] == [2, 4, 2, 2, 2]


def test_a_block_inside_a_block_is_kept_once(tmp_path):
    package = _package(tmp_path / "widgets", LOGIN)
    block = (f"<!-- [MANUAL:out] -->\n<!-- [MANUAL:in] -->\n{LOGIN}\n<!-- [/MANUAL:in] -->\n{LOGIN}\n"
             "<!-- [/MANUAL:out] -->\n")
    (package / "references" / "a.md").write_text(f"{LOGIN}\n{block}{LOGIN}\n", encoding="utf-8")
    notes = " ".join(json.loads(_updated(package).stdout)["warnings"])
    assert (package / "references" / "a.md").read_text(encoding="utf-8") == f"{CLEAN}\n{block}{CLEAN}\n"
    assert "[MANUAL:out] of references/a.md" in notes and "[MANUAL:in]" not in notes


def test_an_updated_documentation_skill_keeps_what_the_next_update_compares(tmp_path):
    package = _package(tmp_path / "widgets", "https://user:s3cr3t@docs.example.test/g", scope_type="docs-only")
    was = (package / "references" / "a.md").read_bytes()
    ran = _updated(package)
    assert ran.returncode == 0 and (package / "references" / "a.md").read_bytes() == was
    said = " ".join(json.loads(ran.stdout)["warnings"])  # metadata.json is clean now, so Export has no address to look for
    assert "out of metadata.json. " in said and "s3cr3t" not in ran.stdout
    assert "source-login-kept: SKILL.md, context-snippet.md, references/a.md still hold it" in said and "build it" in said


def test_export_names_each_file_that_holds_a_login_and_goes_on(tmp_path):
    package = _package(tmp_path / "widgets", LOGIN)
    ran = _run("skf-validate-output.py", package, "--export-gate")
    out = json.loads(ran.stdout)
    named = {issue["field"]: issue for issue in out["validation"]["metadata"]["issues"] if "login" in issue["message"]}
    assert set(named) == {"SKILL.md", "context-snippet.md", "metadata.json", "references/a.md"}
    assert {issue["severity"] for issue in named.values()} == {"low"} and "line 3, 6, 9" in named["SKILL.md"]["message"]
    assert ran.returncode == 0 and out["result"] == "PASS" and "s3cr3t" not in ran.stdout
    clean = json.loads(_run("skf-validate-output.py", _package(tmp_path / "b" / "widgets", CLEAN), "--export-gate").stdout)
    assert not [issue for issue in clean["validation"]["metadata"]["issues"] if "login" in issue["message"]]


def test_a_file_that_cannot_be_read_stops_no_export(tmp_path, monkeypatch):
    package, read = _package(tmp_path / "widgets", LOGIN), Path.read_text

    def refused(path, *args, **kwargs):
        if path.name == "a.md":
            raise PermissionError(13, "Permission denied", str(path))
        return read(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", refused)
    issues = load("skf-validate-output").login_issues(package, {"source_repo": LOGIN})
    assert [issue["field"] for issue in issues] == ["SKILL.md", "context-snippet.md", "metadata.json"]


@pytest.mark.parametrize("address", [
    *(f"https://{HOST}/acme/Widgets.git{tail}" for tail in (
        "?private_token=s3cr3t", "/?t=s3/cr3t", "#s3cr3t", ";private_token=s3cr3t", "&private_token=s3cr3t",
        "%3Fprivate_token=s3cr3t")),
    f"user:s3cr3t@{HOST}:Widgets", f"https://user:s3;cr3t@{HOST}/acme/Widgets.git", f"git@{HOST}:acme/Widgets.git"])
def test_a_swift_library_is_named_by_its_repository_alone(address):
    parse = load("skf-scan-manifests").parse_package_swift
    assert parse(f'.package(url: "{address}", from: "1.2.0")')[0] == [{"name": "Widgets", "version": "1.2.0"}]


@pytest.mark.parametrize("manifest, name, text", [
    ('{"dependencies":{"lib":"catalog:"}}', "pnpm-workspace.yaml",
     "catalog: &cat\n  lib: git+https://user:%s@git.example.test/a/lib.git#v4.1.0\n"),
    ('{"dependencies":{"lib":"^4"}}', "yarn.lock",
     '__metadata:\n  version: 8\n"lib@npm:^4":\n  resolution: "lib@https://git.example.test/lib.tgz?token=%s"\n')])
def test_the_hash_of_a_text_that_is_not_read_holds_no_login(manifest, name, text, tmp_path):
    versions = load("skf-library-versions")

    def record(body):
        (tmp_path / "package.json").write_text(manifest, encoding="utf-8")
        (tmp_path / name).write_text(body, encoding="utf-8")
        return versions.record(tmp_path, ".", ["lib"])

    built = record(text % "s3cr3t")
    assert record(text % "n3wpw") == built and "sha256:" in json.dumps(built)
    assert record(text % "s3cr3t" + "  # an edit\n") != built


@pytest.mark.parametrize("text", [
    "https://user:%s@h.test/lib.tgz", "https://h.test/lib.tgz?token=%s", "https://h.test/lib.tgz?ref=v1&token=%s",
    "github:user:%s@o/r", "gist://user:%s@h.test/a", "github:a,https://user:%s@h.test/lib.tgz",
    "https://h.test/a https://h.test/b?token=%s", "::__archiveUrl=https%%3A%%2F%%2Fuser%%3A%s%%40h.test%%2Flib.tgz",
    "::__archiveUrl=https%%3A%%2F%%2Fh.test%%2Flib.tgz%%3Ftoken%%3D%s"])
def test_a_renewed_login_is_no_other_text(text):
    whole = load("skf-library-versions")._whole
    assert whole((text % "s3cr3t").encode()) == whole((text % "n3wpw").encode())


def test_what_names_another_version_is_another_text():
    whole = load("skf-library-versions")._whole
    for text in ("https://h.test/a.tgz?sha=%s&token=x", "https://h.test/%s/a.tgz", "https://h.test/a#%s",
                 "https%%3A%%2F%%2Fh.test%%2Fa.tgz%%3Fref%%3D%s", "a@b %s"):
        assert whole((text % "v4.1.0").encode()) != whole((text % "v5.0.0").encode()), text
    plain = b"lib@4.1.0:\n  resolution: {tarball: https://h.test/a@b/lib.tgz}\n"
    assert whole(plain) == f"sha256:{hashlib.sha256(plain).hexdigest()}"  # a text with neither keeps its hash


def test_a_stack_of_an_older_release_is_compared_as_before(tmp_path):
    """14.6.0 and 14.6.1 recorded the hash of the whole text: with nothing changed, nothing may be reported."""
    versions = load("skf-library-versions")
    lock = ("lockfileVersion: '9.0'\nimporters:\n\n  .:\n    dependencies:\n      lib:\n        specifier: ^4\n"
            "        version: 4.1.0\n\npackages:\n\n  lib@4.1.0:\n    resolution: {integrity: sha512-x}\n")
    settings = f"overrides: &all\n  other: git+{LOGIN}\n"
    for name, text in (("package.json", '{"dependencies":{"lib":"^4"}}'), ("pnpm-lock.yaml", lock),
                       ("pnpm-workspace.yaml", settings)):
        (tmp_path / name).write_text(text, encoding="utf-8")
    built, whole = versions.record(tmp_path, ".", ["lib"]), versions._whole
    versions._whole = lambda data: f"sha256:{hashlib.sha256(data).hexdigest()}"  # as those releases hashed it
    old = versions.record(tmp_path, ".", ["lib"])
    versions._whole = whole
    assert old != built
    for record in (old, built):
        [row], *_ = versions.compare(record, tmp_path)
        assert row["status"] == "same" and "setting" not in row["why"]
    assert versions.record(tmp_path, ".", ["lib"]) == built


# --- the texts an agent follows ---


def test_analyze_source_gives_the_address_as_typed_to_git_alone():
    steps = SCRIPTS.parents[1] / "skf-analyze-source" / "references"
    text = {name: (steps / f"{name}.md").read_text(encoding="utf-8") for name in (
        "init", "scan-root", "step-auto-scope", "auto-docs-only", "discover-additional-source")}
    for name in ("init", "scan-root", "discover-additional-source"):
        assert "`{run_dir}/given-{i}.json`" in text[name]
    for name in ("scan-root", "step-auto-scope"):
        assert "derive-name --target '{given_path}' --probe-git" in text[name]
        assert "derive-name --target '{project_path}' --probe-git" not in text[name]
    assert "curl -sI --max-time 5 '{given_path}'" in text["auto-docs-only"]
    assert "project_paths: [append {project_path}]" in text["discover-additional-source"]


def test_the_login_is_kept_where_a_later_run_reads_it():
    keep = 'uv run {sourceTreeHelper} resolve --brief "{run_dir}/%s.json" --update-clone --timeout 100\n' \
           'uv run {sourceTreeHelper} close --tree "{tree}"\n'
    skills = SCRIPTS.parents[1]
    assert keep % "given-{i}" in (skills / "skf-analyze-source/references/init.md").read_text(encoding="utf-8")
    assert keep % "brief-context" in (skills / "skf-brief-skill/references/write-brief.md").read_text(encoding="utf-8")
