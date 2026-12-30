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
from urllib.parse import quote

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
    f"https://user:s3@s3cr3t#cr3t@{HOST}/acme/widgets.git": CLEAN,
    "https://user:s3cr3t@[::1]:3000/acme@v1/widgets.git": "https://[::1]:3000/acme@v1/widgets.git",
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
    f"ssh+git://git:s3cr3t@{HOST}/acme/widgets.git": f"ssh+git://git@{HOST}/acme/widgets.git",
}
SSH_USERS = [f"ssh://git@{HOST}/acme/widgets.git", f"git@{HOST}:acme/widgets.git", f"git@{HOST}:22/widgets",
             f"ssh://jane@corp.test@{HOST}:2022/p/r/widgets", f"ssh://jane%40corp.test@{HOST}/acme/widgets",
             f"ssh://jane+ci@{HOST}:29418/acme/widgets"]
KEPT = [CLEAN, *SSH_USERS, "acme/widgets", "acme/widgets@v1.0", "npm:@acme/widgets", "npm:lib@1.2.3", "c#/lib",
        f"https://{HOST}/@acme/widgets", f"https://{HOST}/acme/widgets@v1.0", f"https://{HOST}:8443/a@b/c",
        f"https://{HOST}/a%20b:c@d.test/e", f"https://{HOST}/a+b:c@d.test/e", f"ssh+git://git@{HOST}/acme/widgets.git",
        "https://[::1]/docs/react@18/index.html", "https://[2001:db8::1]:8443/acme/widgets@v2.git",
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
    for page in ("docs.example.test/index.php?title=Client", "docs.example.test:8443/g#a"):
        assert ROOT.record_repo(page) == ROOT.without_login(f"u:s3cr3t@{page}") == page
    assert ROOT.record_repo("docs.example.test?v=2") == "docs.example.test?v=2"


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
    for kept in ("ssh://git@h/a, ssh://jane@h.test/a, git@h:a/b, https://h/@a/b, npm:lib@1.2.3/x and postgres://u:p@h/db",
                 "Could not look up @acme/widgets on npm", "could not look up react@18.2.0 (timeout)",
                 "see mailto:jane@corp.test/ for help", "ssh+git://git@h.test/a"):
        assert ROOT.in_message(kept) == kept


def test_a_file_of_a_skill_loses_that_login_alone():
    text = f"{LOGIN}\nhttps://user:s3cr3t@{HOST}/acme/widgets/blob/main/a.md\nhttps://user:password@example.test/x\n"
    assert ROOT.cut(text, (LOGIN, CLEAN)) == (
        f"{CLEAN}\nhttps://{HOST}/acme/widgets/blob/main/a.md\nhttps://user:password@example.test/x\n")


@pytest.mark.parametrize("known, text, left", [
    (f"{CLEAN}#readme", f"{CLEAN}#readme-and-setup, {CLEAN}#readme. {CLEAN}#readme.md {CLEAN}#readme",
     f"{CLEAN}#readme-and-setup, {CLEAN}. {CLEAN}#readme.md {CLEAN}"),
    (f"ssh://git:s3cr3t@{HOST}/a/b.git", f"ssh://git:s3cr3t@{HOST}/a/b.git ssh://git:s3cr3t@{HOST}/a/c.git",
     f"ssh://git@{HOST}/a/b.git ssh://git@{HOST}/a/c.git"),
    (f"git:s3cr3t@{HOST}:a/b", f"git:s3cr3t@{HOST}:a/bc", f"git@{HOST}:a/bc"),
    (LOGIN, f"user:s3cr3t@{HOST}/acme/widgets {quote(LOGIN, safe='')} user@{HOST}",
     f"{HOST}/acme/widgets {quote(CLEAN, safe='')} user@{HOST}"),
    (f"https://jane@{HOST}/a", f"https://jane@{HOST}/a https://jane@{HOST}/b mail jane@{HOST}",
     f"https://{HOST}/a https://{HOST}/b mail jane@{HOST}")])
def test_every_form_of_that_login_goes_and_nothing_beside_it(known, text, left):
    assert ROOT.cut(text, (known, ROOT.without_login(known))) == left


TOKEN = "s3cr3t" * 5


@pytest.mark.parametrize("address, login", [
    *((address, True) for address in (
        LOGIN, f"https://{TOKEN}@{HOST}/a/b.git", f"https://glpat-{TOKEN}@{HOST}/a/b", f"ssh://git:s3cr3t@{HOST}/a/b",
        f"git:s3cr3t@{HOST}:a/b", f"https://user:s3/cr3t@{HOST}/a/b", f"{CLEAN}?private_token=s3cr3t", f"{CLEAN};token=s",
        f"{CLEAN}?{TOKEN}")),
    *((address, False) for address in (
        CLEAN, *SSH_USERS, "", "acme/widgets", "https://acme-team@bitbucket.org/acme/widgets.git",
        "https://acme@dev.azure.com/acme/widgets/_git/widgets", "https://contoso-engineering-2024@dev.azure.com/a/_git/b",
        "https://github.com/acme/widgets#readme", "https://github.com/acme/widgets?tab=readme-ov-file",
        "https://<user>:<token>@h.test/a", "https://user:password@h.test/a", "https://username:password@h.test/a",
        "https://user:pass@h.test/a", "https://token@h.test/a", "https://oauth2:ACCESS_TOKEN@h.test/a",
        "https://x:${GITHUB_TOKEN}@h.test/a", "https://$TOKEN@h.test/a", "https://{user}:{password}@h.test/a",
        "https://x:YOUR_API_KEY@h.test/a", "https://x:***@h.test/a", "https://h.test/a?token=<token>",
        "https://h.test/a?token=$TOKEN", "https://h.test/a?token="))])
def test_a_password_a_token_and_a_key_are_told_from_a_name(address, login):
    assert ROOT.holds_login(address) == login


@pytest.mark.parametrize("address, unsure", [
    *((address, True) for address in (
        f"https://user:s3cr3t/@{HOST}/a/b.git", f"https:/user:s3cr3t@{HOST}/a/b.git", "ssh://git:12/pw@host.test/o/r",
        "git+https://user:12/pw@host.test/o/r", "user:12/pw@host.test/o/r", "git:p/w@host.test:o/r", "TOKEN:@host.test/o/r",
        "user:pw@docs.host.test", f"https://user%3As3cr3t%40{HOST}/a/b.git", f"s3cr3t@{HOST}:8443/a/b",
        "https://user:12/pw@10.0.0.5/o/r", "https://user:12/@host.test/o/r")),
    *((address, False) for address in (
        *(kept for kept in KEPT if kept and kept.startswith(("http", "git@", "ssh", "acme/", "npm:"))
          and kept not in (f"https://{HOST}:8443/a@b/c", f"https://{HOST}/a%20b:c@d.test/e", f"https://{HOST}/a+b:c@d.test/e")),
        "https://unpkg.test/react@18.2.0-rc.1/umd", "https://unpkg.test/%40acme/widgets@v2/x", "https://medium.test/@jane",
        "https://docs.test/g?mail=jane@corp.test", "https://docs.test:8443/g#jane@corp.test"))])
def test_an_address_that_may_still_hold_a_login_is_known(address, unsure):
    assert ROOT.without_login(address, page=True) == address and ROOT.may_hold_login(address) == unsure


def test_the_lines_that_hold_a_login_of_a_recorded_address():
    """Whatever its login, its form and what follows it; an example, another repository and a user name are none."""
    held = [LOGIN, f"[x](https://jane:0ther@{HOST}/acme/widgets/blob/main/a.md)", f"git:s3cr3t@{HOST}:acme/widgets.git",
            f"`{CLEAN}?token=s3cr3t`", f"a,https://{TOKEN}@{HOST}/Acme/Widgets", f'"{LOGIN}",']
    free = [CLEAN, f"https://user:s3cr3t@{HOST}/acme/widgets2", f"https://user:s3cr3t@{HOST}/acme/widgets.js",
            f"https://user:s3cr3t@x{HOST}/acme/widgets", f"https://jane@{HOST}/acme/widgets", f"https://<user>:<pw>@{HOST}/acme/widgets",
            f"https://u:$PW@{HOST}/acme/widgets", f"{CLEAN}#readme", f"https://a.test/x:y@z {CLEAN}", "a = b@c"]
    text = "\n".join(line for pair in zip(held + [""] * 4, free) for line in pair)
    for address in (CLEAN, LOGIN, f"https://{HOST}/acme/widgets/", f"git@{HOST}:acme/widgets.git", f"{CLEAN}#x"):
        assert ROOT.lines_with_login(text, address) == [1, 3, 5, 7, 9, 11], address
    assert ROOT.lines_with_login("https://u:s3cr3t@github.com/acme/widgets", "acme/widgets") == [1]
    assert ROOT.lines_with_login("https://u:s3cr3t@docs.test/g", "https://docs.test/") == [1]
    assert not ROOT.lines_with_login(text) and not ROOT.lines_with_login(text, "", "./acme", "/srv/acme", None)


LIBRARIES, SWIFT, MANIFEST = (load(name) for name in (
    "skf-library-versions", "skf-scan-manifests", "skf-build-change-manifest"))


@pytest.mark.parametrize("read, start, unit, end", [
    (ROOT.without_login, "https://", "a:", "/@h.test/a"), (ROOT.in_message, "", "+", "@h.test/a"), (ROOT.in_message, "", "(a:", ""),
    (ROOT.in_message, "", "https://u:p@", ""), (lambda text: LIBRARIES._whole(text.encode()), "", "github:", ""),
    (lambda text: LIBRARIES._whole(text.encode()), "", "://", ""), (ROOT.holds_login, "https://", "?a", "!"),
    (ROOT.holds_login, "https://h/?", "token", "!=x"), (ROOT.holds_login, "https://h/?x=", "your_", "!"),
    (lambda text: LIBRARIES._whole(text.encode()), "://h/a?x=", ".tgz", "!"), (ROOT.may_hold_login, "https://", "/@", ""),
    (ROOT.may_hold_login, "a", "@1", "!"), (lambda text: ROOT.lines_with_login(text, CLEAN), "", f"@{HOST}/acme/widgets", ""),
    (lambda text: ROOT.lines_with_login(text, CLEAN), "", f"{HOST}/acme/widgets?a=", ""),
    (lambda text: ROOT.without_login(text, page=False), "https://u:p@", "#", ""),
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
        assert ("cannot tell from the end of a login" in ran.stdout) == warned, ran.stdout + ran.stderr
        assert "s3cr3t" not in "".join(json.loads(ran.stdout)["warnings"])


def test_no_text_of_a_brief_holds_that_login(tmp_path):
    more = {"scope_notes": f"cloned from {LOGIN}", "scripts_intent": f"see {LOGIN}",
            "doc_urls": [{"url": "https://docs.example.test/g", "label": f"of {LOGIN}"}]}
    ran = _run("skf-write-skill-brief.py", "write", "--target", tmp_path / "skill-brief.yaml", "--from-flat",
               stdin=json.dumps(_context(LOGIN, **more)))
    text = (tmp_path / "skill-brief.yaml").read_text(encoding="utf-8")
    assert "cr3t" not in text + ran.stdout and text.count(CLEAN) == 5, ran.stderr


@pytest.mark.parametrize("written", [f"'https://user:s3cr''et@{HOST}/a/b.git'", f'"https://user:s3cr\\x27et@{HOST}/a/b.git"'])
def test_the_copy_of_an_amended_brief_holds_no_login_that_yaml_escapes(written, tmp_path):
    brief = tmp_path / "skill-brief.yaml"
    _run("skf-write-skill-brief.py", "write", "--target", brief, "--from-flat", stdin=json.dumps(_context(CLEAN)))
    brief.write_text(brief.read_text(encoding="utf-8").replace(f"source_repo: {CLEAN}", f"source_repo: {written}"),
                     encoding="utf-8")
    assert "s3cr" in brief.read_text(encoding="utf-8")
    ran = _run("skf-write-skill-brief.py", "amend", "--target", brief, stdin='{"include": ["lib/**"]}')
    copy = (tmp_path / "skill-brief.yaml.bak").read_text(encoding="utf-8")
    assert ran.returncode == 0 and "s3cr" not in brief.read_text(encoding="utf-8") + copy + ran.stdout, ran.stderr
    assert yaml.safe_load(copy)["scope"]["include"] == ["src/**"]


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
    *((tail, True) for tail in ("?token=s", "?api_key=s", "?apikey=s", "?pat=s", "?pwd=s", "?jwt=s", "?a=b&sig=s", ";token=s",
                                "#access_token=s", "#/guide?token=s", "?0123456789abcdef0123456789abcdef",
                                "?x=0123456789abcdef0123456789abcdef")),
    *((tail, False) for tail in ("", "?path=/docs", "?design=1", "?author=a", "?v=2", "#/guide", "?title=Client",
                                 "?keyword=react", "?code=E100", "#section_1_installing_the_library",
                                 "#section-2-of-the-guide-to-getting-started", "?thenameofoneverylongsection",
                                 "#a5f3c0de5f3c0de5f3c0de5f3c0de5f3", "#diff-0123456789abcdef0123456789abcdef"))])
def test_a_page_with_what_looks_like_a_key_is_named(tail, key):
    page = f"https://docs.example.test/g{tail}"
    for brief in ({"doc_urls": [{"url": page}]}, {"source_type": "docs-only", "source_repo": page.replace("//", "//u:s3cr3t@")}):
        _, notes = load("skf-write-skill-brief")._drop_logins(brief)
        assert any("looks to hold a key" in note for note in notes) == key and "s3cr3t" not in str(brief)
        assert not key or tail not in " ".join(notes)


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
    other = {**entry, "skill_name": "other"}
    # as 14.6.1 wrote it: an entry with the login, alone or beside one without it, in either order
    for held in ([LOGIN], [LOGIN, CLEAN], [CLEAN, LOGIN], [LOGIN, LOGIN, CLEAN]):
        before = [*({**entry, "source_repo": f"{address}#{number}"} for number, address in enumerate(held)), other]
        text = rw.render_forge_tier_yaml(rw._payload_from({"tools": tools, "tier": "Quick"}, ccc_index_registry=before))
        target.write_text(re.sub(r"#\d", "", text), encoding="utf-8")
        ran = _run("skf-forge-tier-rw.py", "register-ccc-index", "--target", target, stdin=json.dumps(entry))
        assert json.loads(ran.stdout)["action"] == "replaced", ran.stderr
        left = yaml.safe_load(target.read_text(encoding="utf-8"))["ccc_index_registry"]
        assert [(each["source_repo"], each["skill_name"]) for each in left] == [(CLEAN, "widgets"), (CLEAN, "other")]


def test_the_units_of_a_report_of_an_older_release_are_found(tmp_path):
    """The units file holds the clean address, and the report that 14.6.1 wrote the one with the login; and the reverse."""
    for held, given in ((CLEAN, LOGIN), (LOGIN, CLEAN), (LOGIN, LOGIN)):
        units = {"units": [{"project_path": held, "name": "widgets", "path": "."}]}
        (tmp_path / "units.json").write_text(json.dumps(units), encoding="utf-8")
        ran = _run("skf-count-imports.py", "units-from", "--units-file", tmp_path / "units.json", f"--project-path={given}")
        assert ran.returncode == 0 and "widgets" in ran.stdout, ran.stderr
    ran = _run("skf-count-imports.py", "units-from", "--units-file", tmp_path / "units.json",
               f"--project-path={LOGIN.replace('widgets', 'other')}")
    assert ran.returncode == 1 and "acme/other" in ran.stderr and "s3cr3t" not in ran.stderr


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
    assert "metadata.json, SKILL.md, context-snippet.md, references/a.md" in notes
    assert "source-login-kept: SKILL.md (line 9) still holds" in notes
    assert "s3cr3t" not in ran.stdout + ran.stderr
    was = {path: path.read_bytes() for path in package.rglob("*.md")}
    again = _updated(package)  # the address is clean now: nothing to change, and the block is named still
    assert "source-login:" not in again.stdout and "source-login-kept: SKILL.md (line 9)" in again.stdout
    assert was == {path: path.read_bytes() for path in package.rglob("*.md")}
    assert [issue["field"] for issue in _logins_that_export_names(package)] == ["SKILL.md"]


def _logins_that_export_names(package):
    ran = _run("skf-validate-output.py", package, "--export-gate")
    assert ran.returncode == 0 and "s3cr3t" not in ran.stdout, ran.stderr
    issues = json.loads(ran.stdout)["validation"]["metadata"]["issues"]
    return [issue for issue in issues if "login" in issue["message"]]


@pytest.mark.parametrize("address", [
    "https://github.com/acme/widgets#readme", "https://github.com/acme/widgets?tab=readme-ov-file",
    "https://acme-team@bitbucket.org/acme/widgets.git", "https://acme@dev.azure.com/acme/widgets/_git/widgets"])
def test_what_is_no_login_is_called_none(address, tmp_path):
    package = _package(tmp_path / "widgets", address)
    assert not _logins_that_export_names(package) and "source-login" not in _updated(package).stdout
    left = [path.read_text(encoding="utf-8") for path in (package / "references" / "a.md", package / "SKILL.md")]
    assert left[0] == f"see {ROOT.without_login(address) if '@' in address else address}\n" and address in left[1]


def test_an_update_and_an_export_name_each_file_left_with_a_login(tmp_path):
    """source_repo a list, a file of a kind that an update does not write, and another field of metadata.json."""
    package = _package(tmp_path / "widgets", LOGIN, notes=f"from {LOGIN}")
    metadata = json.loads((package / "metadata.json").read_text(encoding="utf-8"))
    (package / "metadata.json").write_text(json.dumps({**metadata, "source_repo": [LOGIN, "acme/other"]}), encoding="utf-8")
    for name in ("scripts/README.md", "references/b.json", "references/UP.MD"):
        (package / name).parent.mkdir(exist_ok=True)
        (package / name).write_text(f'"{LOGIN}"', encoding="utf-8")
    ran = _updated(package)
    assert "cr3t" not in (package / "context-snippet.md").read_text(encoding="utf-8")
    kept = next(note for note in json.loads(ran.stdout)["warnings"] if note.startswith("source-login-kept"))
    left = [issue["field"] for issue in _logins_that_export_names(package)]
    assert sorted(left) == ["SKILL.md", "metadata.json", "references/UP.MD", "references/b.json", "scripts/README.md"]
    assert all(f"{name} (line " in kept for name in left)
    assert "out of SKILL.md, context-snippet.md, references/a.md. " in ran.stdout


def test_a_document_and_its_citation_lose_the_login_together(tmp_path):
    page = "https://user:s3cr3t@wiki.example.test/g?v=2"
    entry = {"url": page, "detected_via": "brief_doc_urls", "content_hash": None, "recorded_at": "2026-12-30"}
    package = _package(tmp_path / "widgets", CLEAN, doc_sources=[entry, "odd"])
    (package / "references" / "a.md").write_text(f"x [EXT:{page}]\n", encoding="utf-8")
    ran = _updated(package)
    clean = page.replace("user:s3cr3t@", "")
    assert json.loads((package / "metadata.json").read_text(encoding="utf-8"))["doc_sources"] == [{**entry, "url": clean}, "odd"]
    assert (package / "references" / "a.md").read_text(encoding="utf-8") == f"x [EXT:{clean}]\n", ran.stderr
    assert "out of metadata.json, references/a.md. " in ran.stdout and not _logins_that_export_names(package)


def test_a_linked_file_is_named_and_stays_a_link(tmp_path):
    package = _package(tmp_path / "widgets", LOGIN)
    (tmp_path / "outside.md").write_text(LOGIN, encoding="utf-8")
    try:
        (package / "references" / "link.md").symlink_to(tmp_path / "outside.md")
    except OSError:
        pytest.skip("this system makes no link")
    ran = _updated(package)
    assert (package / "references" / "link.md").is_symlink() and "references/link.md (line 1)" in ran.stdout
    assert (tmp_path / "outside.md").read_text(encoding="utf-8") == LOGIN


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


def test_blocks_that_overlap_stay_whole(tmp_path):
    package = _package(tmp_path / "widgets", LOGIN)
    block = (f"<!-- [MANUAL:p] -->\n<!-- [MANUAL:q] -->\n{LOGIN}\n<!-- [/MANUAL:p] -->\n{LOGIN}\n"
             "<!-- [/MANUAL:q] -->\n")
    (package / "references" / "a.md").write_text(f"{LOGIN}\n{block}{LOGIN}\n", encoding="utf-8")
    _updated(package)
    assert (package / "references" / "a.md").read_text(encoding="utf-8") == f"{CLEAN}\n{block}{CLEAN}\n"


def test_a_block_inside_a_block_is_kept_once(tmp_path):
    package = _package(tmp_path / "widgets", LOGIN)
    block = (f"<!-- [MANUAL:out] -->\n<!-- [MANUAL:in] -->\n{LOGIN}\n<!-- [/MANUAL:in] -->\n{LOGIN}\n"
             "<!-- [/MANUAL:out] -->\n")
    (package / "references" / "a.md").write_text(f"{LOGIN}\n{block}{LOGIN}\n", encoding="utf-8")
    notes = " ".join(json.loads(_updated(package).stdout)["warnings"])
    assert (package / "references" / "a.md").read_text(encoding="utf-8") == f"{CLEAN}\n{block}{CLEAN}\n"
    assert "references/a.md (line 4, 6)" in notes


def test_an_updated_documentation_skill_keeps_what_the_next_update_compares(tmp_path):
    page = "https://user:s3cr3t@docs.example.test/g"
    for name, docs, holds in (("a", [], False), ("b", [{"url": page, "detected_via": "brief_doc_urls"}], True)):
        package = _package(tmp_path / name / "widgets", page, scope_type="docs-only", doc_sources=docs)
        text = (package / "SKILL.md").read_text(encoding="utf-8").replace(f"The widgets skill, from {page}.", "A skill.")
        (package / "SKILL.md").write_text(text, encoding="utf-8")
        was = (package / "references" / "a.md").read_bytes()
        ran = _updated(package)
        assert ran.returncode == 0 and (package / "references" / "a.md").read_bytes() == was
        now = json.loads((package / "metadata.json").read_text(encoding="utf-8"))
        assert now["doc_sources"] == docs and "cr3t" not in now["source_repo"]
        said = " ".join(json.loads(ran.stdout)["warnings"])
        assert ("out of metadata.json. " in said) != holds and "s3cr3t" not in ran.stdout
        assert "source-login-kept: SKILL.md (line 6, 9), context-snippet.md (line 1)" in said
        assert ("metadata.json (line " in said) == holds and len(_logins_that_export_names(package)) == 3 + holds


def test_export_names_each_file_that_holds_a_login_and_goes_on(tmp_path):
    package = _package(tmp_path / "widgets", LOGIN)
    ran = _run("skf-validate-output.py", package, "--export-gate")
    out = json.loads(ran.stdout)
    named = {issue["field"]: issue for issue in _logins_that_export_names(package)}
    assert set(named) == {"SKILL.md", "context-snippet.md", "metadata.json", "references/a.md"}
    assert {issue["severity"] for issue in named.values()} == {"low"} and "line 3, 6, 9" in named["SKILL.md"]["message"]
    assert ran.returncode == 0 and out["result"] == "PASS" and "s3cr3t" not in ran.stdout
    assert not _logins_that_export_names(_package(tmp_path / "b" / "widgets", CLEAN))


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
        "%3Fprivate_token=s3cr3t", ";a=b&token=s3/cr3t")),
    *(f"https://{login}@{HOST}/acme/Widgets.git" for login in (
        "ci:s3cr%23et", "ci:s3cr%3Fet", "ci:s3cr#et", "ci:s3cr?et", "ci:s3;cr3t", "ci:s3/cr3t", "s3cr%23et", "s3cr#et",
        "ci%3As3cr%23et%40x")),
    f"user:s3cr3t@{HOST}:Widgets", f"git@{HOST}:acme/Widgets.git", f"https://{HOST}/a;b/c&d/Widgets/", "../acme/Widgets"])
def test_a_swift_library_is_named_by_its_repository_alone(address):
    parse = load("skf-scan-manifests").parse_package_swift
    assert parse(f'.package(url: "{address}", from: "1.2.0")')[0] == [{"name": "Widgets", "version": "1.2.0"}]
    for name in ("C%23Lib", "R&D", "a;b"):  # as 14.6.1 named them
        assert parse(f'.package(url: "https://{HOST}/acme/{name}.git", from: "1.2.0")')[0][0]["name"] == name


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
                 *(f"https://h.test/a.tgz?{field}" for field in (
                     "sha=lib@%s", "ref=@acme/lib@%s", "sha=lib%%40%s", "ref=%s%%2Bbuild", "ref=%s~rc1", "x=lib-%s.tgz",
                     "revision=%s", "SHA=lib@%s", "x=lib-%s%%2Etgz")),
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
