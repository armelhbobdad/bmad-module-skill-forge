"""No login, and no key behind a `?` or a `#`, of a source address in a file or a message; git still gets the login."""
import hashlib
import http.client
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
LOGIN = f"https://user:s3cr-3t@{HOST}/acme/widgets.git"
TOKEN = "s3cr3t" * 5
COMMIT = "0123456789abcdef0123456789abcdef01234567"


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_") + "_login", SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


ROOT, TREE = load("skf-source-root"), load("skf-source-tree")

FORMS = {
    LOGIN: CLEAN,
    f"https://s3cr-3t@{HOST}/acme/widgets.git": CLEAN,
    f"https://user:s3%2Fcr-3t@{HOST}/acme/widgets.git": CLEAN,
    f"https://user:s3@cr-3t@{HOST}/acme/widgets.git": CLEAN,
    f"https://user:s3/cr-3t@{HOST}/acme/widgets.git": CLEAN,
    f"https://user:s3#cr-3t@{HOST}/acme/widgets.git": CLEAN,
    f"https://user:s3@s3cr-3t#cr-3t@{HOST}/acme/widgets.git": CLEAN,
    "https://user:s3cr-3t@[::1]:3000/acme@v1/widgets.git": "https://[::1]:3000/acme@v1/widgets.git",
    f"{CLEAN}?token=s3cr-3t": CLEAN,
    f"{CLEAN}#access_token=s3cr-3t": CLEAN,
    **{f"{CLEAN}{tail}": CLEAN for tail in (
        "?accessToken=s3cr-3t", "?token%3Ds3cr-3t", "?tab=a;jwt=s3cr-3t#readme", "?tab=readme#sig=s3cr-3t",
        "?token=<token>", f"?x={TOKEN}#a", f"?ref=ghp_{TOKEN}")},
    f"https://user:s3cr-3t@{HOST}:8443/acme/widgets.git?token=s3cr-3t#s3cr-3t": f"https://{HOST}:8443/acme/widgets.git",
    f"user:s3cr-3t@{HOST}/acme/widgets": f"{HOST}/acme/widgets",
    f"s3cr-3t@{HOST}/acme/widgets": f"{HOST}/acme/widgets",
    f"{HOST}/acme/widgets?token=s3cr-3t": f"{HOST}/acme/widgets",
    "user:s3cr-3t@10.0.0.5:3000/acme/widgets": "10.0.0.5:3000/acme/widgets",
    "user:s3cr-3t@localhost:3000/acme/widgets": "localhost:3000/acme/widgets",
    "user:s3cr-3t@[::1]/acme/widgets": "[::1]/acme/widgets",
    "user:s3cr-3t@gitserver/acme/widgets": "gitserver/acme/widgets",
}
# The user that ssh logs in as is no secret, and without it ssh logs in as somebody else.
SSH = {
    f"ssh://git:s3cr-3t@{HOST}/acme/widgets.git": f"ssh://git@{HOST}/acme/widgets.git",
    f"git:s3cr-3t@{HOST}:acme/widgets.git": f"git@{HOST}:acme/widgets.git",
    f"git@{HOST}:acme/widgets.git?token=s3cr-3t": f"git@{HOST}:acme/widgets.git",
    "git:s3cr-3t@gitserver:acme/widgets.git": "git@gitserver:acme/widgets.git",
    f"ssh+git://git:s3cr-3t@{HOST}/acme/widgets.git": f"ssh+git://git@{HOST}/acme/widgets.git",
}
SSH_USERS = [f"ssh://git@{HOST}/acme/widgets.git", f"git@{HOST}:acme/widgets.git", f"git@{HOST}:22/widgets",
             f"ssh://jane@corp.test@{HOST}:2022/p/r/widgets", f"ssh://jane%40corp.test@{HOST}/acme/widgets",
             f"ssh://jane+ci@{HOST}:29418/acme/widgets"]
KEPT = [CLEAN, *SSH_USERS, "acme/widgets", "acme/widgets@v1.0", "npm:@acme/widgets", "npm:lib@1.2.3", "c#/lib",
        f"https://{HOST}/@acme/widgets", f"https://{HOST}/acme/widgets@v1.0", f"https://{HOST}:8443/a@b/c",
        f"https://{HOST}/a%20b:c@d.test/e", f"https://{HOST}/a+b:c@d.test/e", f"ssh+git://git@{HOST}/acme/widgets.git",
        *(f"{CLEAN}{tail}" for tail in (
            "?q=is%3Aopen&page=2", "?tab=readme&x=1", "?monkey=1#ref=main", "?tokenizer=a", "?code=s", "?sort_key=a", "?a", "&b",
            f"?x={COMMIT}", f"#{COMMIT}", "?ref=release20250101T1200Z", "#section_1_installing_the_library", "#npm-tokens-2-0",
            "#global-configuration-options-v2", "#token", "?auth", "#pass-a-token", "?token=")),
        f"https://{HOST}/acme/C%23Lib.git", f"https://{HOST}/acme/R%26D.git", f"https://{HOST}/acme/R&D.git",
        f" {CLEAN}#readme ", "https://[::1]/docs/react@18/index.html", "https://[2001:db8::1]:8443/acme/widgets@v2.git",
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


@pytest.mark.parametrize("name", [
    "token", "private_token", "client_secret", "password", "passwd", "credentials", "X-Amz-Signature", "api_key", "apikey",
    "access-key", "privateKey", "deploy_key", "pw", "pwd", "pass", "auth", "oauth", "authorization", "bearer", "sig", "jwt", "PAT",
    "key", "KEY", "%6Bey", "authkey", "auth_key", "appkey", "app-key", "passphrase", "passcode"])
def test_a_field_is_a_key_by_its_name(name):
    assert ROOT.without_login(f"{CLEAN}?x=1&{name}=s") == CLEAN and ROOT.holds_login(f"https://{HOST}/g?{name}=s")


@pytest.mark.parametrize("name", [
    "tokenizer", "keyword", "keys", "key_id", "sort_key", "primary-key", "monkey", "compass", "author", "oauthority", "patch",
    "signal", "passport", "mapkeys"])
def test_a_name_that_only_looks_so_is_none(name):
    assert ROOT.without_login(f"{CLEAN}?{name}=s") == f"{CLEAN}?{name}=s" and not ROOT.holds_login(f"{CLEAN}?{name}=s")


@pytest.mark.parametrize("word, key, login", [
    *((f"{start}{TOKEN}", True, True) for start in (
        "ghp_", "gho_", "ghs_", "ghu_", "ghr_", "github_pat_", "glpat-", "gldt-", "glcbt-", "ATATT3", "ATCTT3")),
    ("ghp_" + "a1" * 8, True, True), ("ghp_" + "a1" * 7, False, False), ("ghp_" + "ab" * 15, False, False),
    ("glossary-of-term-2024-and-more", False, False), ("npm_" + TOKEN, False, False),
    ("z1" * 10, True, True), ("z1" * 9 + "z", False, False), ("zy" * 15, False, False), ("12" * 15, False, False),
    (COMMIT, False, True)])
def test_a_word_is_a_key_by_its_start_or_its_look(word, key, login):
    """Behind the path of a repository, where a commit is none; and as a token alone before the host."""
    look = key and word.startswith("z1")  # an anchor can look so: `#bufreaduint32leoffset`
    for tail in (f"?{word}", f"#{word}", f"?x={word}", f"#x={word}", f"?x;{word}"):
        assert (ROOT.without_login(CLEAN + tail) == CLEAN) == (key and not (look and tail == f"#{word}")), tail
        assert ROOT.holds_login(CLEAN + tail) == (key and not word.isalnum() or word.startswith("AT")), tail
    assert ROOT.holds_login(f"https://{word}@{HOST}/a/b") == login


@pytest.mark.parametrize("tail", ["%3Ftoken%3Ds3cr-3t", "%23pat=s3cr-3t", ";token=s3cr-3t", "&x=1&token=s3cr-3t"])
def test_a_key_behind_another_mark_goes_too(tail):
    assert ROOT.without_login(f"https://github.com/acme/widgets{tail}") == "https://github.com/acme/widgets"
    assert ROOT.without_login(CLEAN + tail, page=False) == CLEAN


@pytest.mark.parametrize("name", ["R&D", "R%26D", "C%23Lib"])
def test_a_mark_in_the_name_of_a_repository_starts_no_field(name):
    for tail in ("?token=s3cr-3t", "&token=s3cr-3t", ";token=s3cr-3t", "#token=s3cr-3t"):
        assert ROOT.without_login(f"https://github.com/acme/{name}{tail}") == f"https://github.com/acme/{name}"


def test_an_address_inside_another_one_loses_its_login():
    assert ROOT.without_login(f"https://mirror.test/{LOGIN}") == f"https://mirror.test/{CLEAN}"


def test_a_page_keeps_what_names_it():
    """`page` says what the address is; with None it is a page unless Skill Forge takes it for a repository."""
    for page in ("https://docs.example.test/api?version=3#/guide", "https://wiki.example.test/index.php?title=Client"):
        given = page.replace("//", "//user:s3cr-3t@", 1)
        assert ROOT.without_login(given) == ROOT.without_login(given, page=True) == ROOT.record_repo(given) == page
        assert ROOT.without_login(given.replace("?", "?token=s3cr-3t&")) == page.replace("?", "?token=s3cr-3t&")
    assert ROOT.without_login(given, page=False) == page
    given, page, bare = f"{given}&token=s", f"{page}&token=s", page.split("?")[0]
    assert ROOT.without_login(given, page=False) == ROOT.record_repo(given, page=False) == bare
    assert ROOT.record_repo(given, page=True) == page and ROOT.record(given, page=False) == bare
    assert ROOT.record_repo([given, "a/b"], page=False) == [bare, "a/b"]  # those of a stack
    for page in ("docs.example.test/index.php?title=Client", "docs.example.test:8443/g#a"):
        assert ROOT.record_repo(page) == ROOT.without_login(f"u:s3cr-3t@{page}") == page
    assert ROOT.record_repo("docs.example.test?v=2") == "docs.example.test?v=2"


def test_a_repository_is_told_from_a_page_as_the_names_of_skills_are():
    inventory = load("skf-skill-inventory")
    for host in (*inventory.GIT_HOSTS, *(f"www.{host}" for host in inventory.GIT_HOSTS)):
        assert ROOT.without_login(f"https://{host}/acme/widgets?token=s#y") == f"https://{host}/acme/widgets"
    for path in ("/acme/widgets.git", "/acme/widgets.git/", "/acme/_git/widgets", "/acme/widgets", "/acme/x.git/y", ""):
        given = f"https://{HOST}{path}?token=s"
        assert (ROOT.without_login(given) == given) == bool(inventory._docs_host(given)), path


def test_the_pin_helper_shows_no_login(monkeypatch, capsys):
    """Analyze Source gives it the address as typed, and shows what it prints when it stops."""
    pins = load("skf-validate-pins")
    monkeypatch.setattr(pins, "_check_gh_available", lambda: True)  # a machine without gh gets another error first
    for given, shown in ((LOGIN, CLEAN), (f"{CLEAN}?private_token=s3cr-3t", CLEAN), (f"{LOGIN}?token=s#x", CLEAN),
                         (f"https://{HOST}/acme/widgets?token=s", f"https://{HOST}/acme/widgets"),
                         *((as_in_14_6_1,) * 2 for as_in_14_6_1 in (CLEAN, f"{CLEAN}?ref=v1#readme", " x y ", f"git@{HOST}:a/b"))):
        monkeypatch.setattr(sys, "argv", ["skf-validate-pins.py", f"--repo-url={given}", "--pin=1.0.0"])
        assert pins.main() == 2
        assert json.loads(capsys.readouterr().err) == {"error": f"Not a GitHub URL: {shown}", "code": "INVALID_URL"}


def test_a_folder_of_that_name_is_no_address(tmp_path, monkeypatch):
    for name in ("lib@a.b", "samples.net/c#", *(["samples.net/what?"] if os.name != "nt" else [])):
        (tmp_path / name / "src").mkdir(parents=True)
        assert ROOT.without_login(f"{name}/src", page=False, folder=tmp_path) == f"{name}/src"
    assert ROOT.record_repo("lib@a.b/src", tmp_path) == "./lib@a.b/src"
    monkeypatch.chdir(tmp_path)
    assert ROOT.without_login("lib@a.b/src") == "lib@a.b/src"
    assert ROOT.record("moved.net/c#/lib", tmp_path) == "moved.net/c#/lib"  # a source_root that is not there now


def test_a_message_holds_no_login():
    known = (LOGIN, CLEAN)
    said = f"Could not reach {LOGIN} (fatal: could not read Password for 'https://s3cr-3t@{HOST}')"
    assert "cr-3t" not in ROOT.in_message(said, known)
    odd = f"https://user:s3/cr-3t@{HOST}/acme/widgets.git"
    assert "cr-3t" not in ROOT.in_message(f"unable to access '{odd}/'", (odd, CLEAN))
    for form in (f"user:s3cr-3t@{HOST}/a/b", f"git:s3cr-3t@{HOST}:a/b", f"git://u:s3cr-3t@{HOST}/a", f"ftp://u:s3cr-3t@{HOST}/a",
                 f"look up s3cr-3t@{HOST}", f"ssh://git:s3cr-3t@{HOST}/a"):
        assert "cr-3t" not in ROOT.in_message(f"no answer from {form}"), form
    with pytest.raises(http.client.InvalidURL) as odd:  # before any network: Python takes the password for a port
        http.client.HTTPSConnection(f"user:s3cr-3t@{HOST}")
    assert ROOT.in_message(f"{odd.value} (fetch failed)") == f"nonnumeric port: '{HOST}' (fetch failed)"
    for kept in ("ssh://git@h/a, ssh://jane@h.test/a, git@h:a/b, https://h/@a/b, npm:lib@1.2.3/x and postgres://u:p@h/db",
                 "Could not look up @acme/widgets on npm", "could not look up react@18.2.0 (timeout)",
                 "see mailto:jane@corp.test/ for help", "ssh+git://git@h.test/a", "nonnumeric port: 'x'"):
        assert ROOT.in_message(kept) == kept


def test_a_file_of_a_skill_loses_that_login_alone():
    text = f"{LOGIN}\nhttps://user:s3cr-3t@{HOST}/acme/widgets/blob/main/a.md\nhttps://user:password@example.test/x\n"
    assert ROOT.cut(text, (LOGIN, CLEAN)) == (
        f"{CLEAN}\nhttps://{HOST}/acme/widgets/blob/main/a.md\nhttps://user:password@example.test/x\n")


@pytest.mark.parametrize("known, text, left", [
    (f"{CLEAN}?pat=ab", f"{CLEAN}?pat=ab-and, {CLEAN}?pat=ab. {CLEAN}?pat=ab.md {CLEAN}?pat=ab",
     f"{CLEAN}?pat=ab-and, {CLEAN}. {CLEAN}?pat=ab.md {CLEAN}"),
    (f"ssh://git:s3cr-3t@{HOST}/a/b.git", f"ssh://git:s3cr-3t@{HOST}/a/b.git ssh://git:s3cr-3t@{HOST}/a/c.git",
     f"ssh://git@{HOST}/a/b.git ssh://git@{HOST}/a/c.git"),
    (f"git:s3cr-3t@{HOST}:a/b", f"git:s3cr-3t@{HOST}:a/bc", f"git@{HOST}:a/bc"),
    (LOGIN, f"user:s3cr-3t@{HOST}/acme/widgets {quote(LOGIN, safe='')} user@{HOST}",
     f"{HOST}/acme/widgets {quote(CLEAN, safe='')} user@{HOST}"),
    (f"https://jane@{HOST}/a", f"https://jane@{HOST}/a https://jane@{HOST}/b mail jane@{HOST}",
     f"https://{HOST}/a https://{HOST}/b mail jane@{HOST}")])
def test_every_form_of_that_login_goes_and_nothing_beside_it(known, text, left):
    assert ROOT.cut(text, (known, ROOT.without_login(known))) == left


@pytest.mark.parametrize("address, login", [
    *((address, True) for address in (
        LOGIN, f"https://{TOKEN}@{HOST}/a/b.git", f"https://glpat-{TOKEN}@{HOST}/a/b", f"ssh://git:s3cr-3t@{HOST}/a/b",
        f"git:s3cr-3t@{HOST}:a/b", f"https://user:s3/cr-3t@{HOST}/a/b", f"{CLEAN}?private_token=s3cr-3t", f"{CLEAN};token=s",
        f"{CLEAN}?ghp_{TOKEN}", f"https://{COMMIT}@{HOST}/a/b.git", f"https://ghp_{TOKEN}:x-oauth-basic@{HOST}/a",
        f"https://{TOKEN}:@{HOST}/a", f"https://jane:%24ecret9@{HOST}/a", "https://user:hunter@h.test/a",
        "https://user:password@h.test/a?token=s", "https://h.test/a?key=value")),
    *((address, False) for address in (
        CLEAN, *SSH_USERS, "", "acme/widgets",
        "https://github.com/acme/widgets#readme", "https://github.com/acme/widgets?tab=readme-ov-file",
        f"git@{HOST}:acme/widgets", "npm:lib@1.2.3", "https://user@h.test/a", f"{CLEAN}?{TOKEN}",
        "https://acme@dev.azure.com/acme/widgets/_git/widgets", "https://acme-inc-2024@h.test/a", "https://s3cr-3t:@h.test/a",
        "https://<user>:<token>@h.test/a", "https://user:password@h.test/a", "https://username:password@h.test/a",
        "https://user:pass@h.test/a", "https://token@h.test/a", "https://oauth2:ACCESS_TOKEN@h.test/a",
        "https://x:${GITHUB_TOKEN}@h.test/a", "https://$TOKEN@h.test/a", "https://{user}:{password}@h.test/a",
        "https://x:YOUR_API_KEY@h.test/a", "https://x:***@h.test/a", "https://h.test/a?token=<token>",
        "https://h.test/a?token=$TOKEN", "https://h.test/a?token=", "https://h.test/a?key=<key>",
        "https://<token>:x-oauth-basic@h.test/a",
        "https://USERNAME:PAT@h.test/a", "https://$env:GITHUB_PAT@h.test/a", "https://%DEPLOY_TOKEN%@h.test/a",
        "https://x:%DEPLOY_TOKEN%@h.test/a", "https://x-access-token:${{ secrets.GITHUB_TOKEN }}@h.test/a",
        *(f"https://x:{word}@h.test/a" for word in (
            "%TOKEN", "<pw1", "$pw1", "{pw1", "[pw1", "*pw1", "pw1>", "pw1}", "(pw1)", "pw1]", "pw1%", "--", "_", "xxxx", "user",
            "username", "your-secret1")),
        "https://user:ghp_xxxx@h.test/a", "https://user:[token]@h.test/a", "https://user:my-token@h.test/a",
        r"https://x:\$TOKEN@h.test/a", r"https://x:\<pw1@h.test/a", "https://x:!GIT_TOKEN!@h.test/a",
        "https://x:&lt;pw1&gt;@h.test/a", "https://x:%3Cpw1%3E@h.test/a")),
    *((f"https://x:{word}@h.test/a", True) for word in (r"\pw1", "!pw1!", "!TOKEN", "&gt;pw1", "%3Dpw1"))])
def test_a_password_a_token_and_a_key_are_told_from_a_name(address, login):
    assert ROOT.holds_login(address) == login


@pytest.mark.parametrize("address, unsure", [
    *((address, True) for address in (
        f"https://user:s3cr-3t/@{HOST}/a/b.git", f"https:/user:s3cr-3t@{HOST}/a/b.git", "ssh://git:12/pw@host.test/o/r",
        "git+https://user:12/pw@host.test/o/r", "user:12/pw@host.test/o/r", "git:p/w@host.test:o/r", "TOKEN:@host.test/o/r",
        "user:pw@docs.host.test", f"https://user%3As3cr-3t%40{HOST}/a/b.git", f"s3cr-3t@{HOST}:8443/a/b",
        "https://user:12/pw@10.0.0.5/o/r", "https://user:12/@host.test/o/r")),
    *((address, False) for address in (
        *(kept for kept in KEPT if kept and kept.startswith(("http", "git@", "ssh", "acme/", "npm:"))
          and kept != f"https://{HOST}:8443/a@b/c"), "@acme/widgets", "jane@corp.test",
        "https://unpkg.test/react@18.2.0-rc.1/umd", "https://unpkg.test/%40acme/widgets@v2/x", "https://medium.test/@jane",
        "https://docs.test/g?mail=jane@corp.test", "https://docs.test:8443/g#jane@corp.test",
        "https://npm.test:8443/@acme/widgets", "https://npm.test:8443/@acme"))])
def test_an_address_that_may_still_hold_a_login_is_known(address, unsure):
    assert ROOT.without_login(address, page=True) == address and ROOT.may_hold_login(address) == unsure


def test_the_lines_that_hold_a_login_of_a_recorded_address():
    """Whatever its login, its form and what follows it; an example, another repository and a user name are none."""
    held = [LOGIN, f"[x](https://jane:0ther@{HOST}/acme/widgets/blob/main/a.md)", f"git:s3cr-3t@{HOST}:acme/widgets.git",
            f"`{CLEAN}?token=s3cr-3t`", f"a,https://{TOKEN}@{HOST}/Acme/Widgets", f'"{LOGIN}",',
            f"glpat-{TOKEN}@{HOST}/acme/widgets", f"https://{TOKEN}:x-oauth-basic@{HOST}/acme/widgets", f"{CLEAN}?ghp_{TOKEN}",
            f"[x](https://jane:{'eyJ-b_c.' * 65}@{HOST}/acme/widgets)", f"jane:{'eyJ-b_c.' * 1000}@{HOST}:acme/widgets",
            f"见{LOGIN}", f"_{LOGIN} is ours_", f"1.{LOGIN}"]
    free = [CLEAN, f"https://user:s3cr-3t@{HOST}/acme/widgets2", f"https://user:s3cr-3t@{HOST}/acme/widgets.js",
            f"https://user:s3cr-3t@x{HOST}/acme/widgets", f"https://<user>:<pw>@{HOST}/acme/widgets",
            f"https://<user>@{HOST}/acme/widgets", f"https://jane@{HOST}/acme/widgets",
            f"git@{HOST}:acme/widgets", f"ssh://git@{HOST}/acme/widgets",
            f"https://x-access-token:${{{{ secrets.GITHUB_TOKEN }}}}@{HOST}/acme/widgets",
            f"https://u:$PW@{HOST}/acme/widgets", f"{CLEAN}#readme", f"https://a.test/x:y@z {CLEAN}", "a = b@c",
            f"见https://jane@{HOST}/acme/widgets"]
    assert len(held) < len(free)
    text = "\n".join(line for pair in zip(held + [""] * (len(free) - len(held)), free) for line in pair)
    for address in (CLEAN, LOGIN, f"https://{HOST}/acme/widgets/", f"git@{HOST}:acme/widgets.git", f"{CLEAN}#x"):
        assert ROOT.lines_with_login(text, address) == list(range(1, 2 * len(held), 2)), address
    assert ROOT.lines_with_login("https://u:s3cr-3t@github.com/acme/widgets", "acme/widgets") == [1]
    assert ROOT.lines_with_login("https://u:s3cr-3t@docs.test/g", "https://docs.test/") == [1]
    assert not ROOT.lines_with_login(text) and not ROOT.lines_with_login(text, "", "./acme", "/srv/acme", None)


LIBRARIES, SWIFT, MANIFEST = (load(name) for name in (
    "skf-library-versions", "skf-scan-manifests", "skf-build-change-manifest"))


@pytest.mark.parametrize("read, start, unit, end", [
    (ROOT.without_login, "https://", "a:", "/@h.test/a"), (ROOT.in_message, "", "+", "@h.test/a"), (ROOT.in_message, "", "(a:", ""),
    (ROOT.in_message, "", "https://u:p@", ""), (lambda text: LIBRARIES._whole(text.encode()), "", "github:", ""),
    (lambda text: LIBRARIES._whole(text.encode()), "", "://", ""), (ROOT.holds_login, "https://", "?a", "!"),
    (ROOT.holds_login, "https://h/?x=", "a1", "!"), (ROOT.holds_login, "https://h/?", "token", "!=x"),
    (ROOT.holds_login, "https://h/?x=", "your_", "!"), (ROOT.holds_login, "https://u:", "x_", "!@h.test/a"),
    (lambda text: ROOT.without_login(text, page=False), "https://h/", "%23a", ""),
    (lambda text: ROOT.without_login(text, page=False), "https://h/?", "a1&", ""),
    (lambda text: LIBRARIES._whole(text.encode()), "://h/a?x=", ".tgz", "!"), (ROOT.may_hold_login, "https://", "/@", ""),
    (ROOT.may_hold_login, "a", "@1", "!"), (ROOT.in_message, "", "@[", ""),
    (lambda text: ROOT.lines_with_login(text, CLEAN), "", f"{HOST}/acme/widgets?a=", ""),
    (lambda text: ROOT.without_login(text, page=False), "https://u:p@", "#", ""),
    (lambda text: SWIFT.parse_package_swift(f'.package(url: "{text}", from: "1.2.0")'), "", ";", "@"),
    (MANIFEST._manual_blocks, "", "<!-- [MANUAL: ", ""), (MANIFEST._manual_blocks, "", "<!-- [MANUAL:a] -->", "")])
def test_a_long_text_is_read_in_time_with_its_length(read, start, unit, end, cpu_growth):
    """A file of a project, an address or git's own words, made to be read again from each of its parts."""
    assert cpu_growth(lambda length: read(start + unit * (length // len(unit)) + end), 5_000, 40_000) < 24


def test_a_long_word_of_logins_is_read_in_time_with_its_length(cpu_growth):
    """Longer than above: up to 8,192 characters before each host are read for its login."""
    unit = f"@{HOST}/acme/widgets/{'a' * 160}"
    assert cpu_growth(lambda length: ROOT.lines_with_login(unit * (length // len(unit)), CLEAN), 10_000, 80_000) < 24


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
    docs = [{"url": "https://user:s3cr-3t@docs.example.test/g?v=2", "label": "g"}]
    ran = _run("skf-write-skill-brief.py", "write", "--target", tmp_path / "skill-brief.yaml", "--from-flat",
               stdin=json.dumps(_context(given, doc_urls=docs)))
    assert ran.returncode == 0, ran.stderr
    text = (tmp_path / "skill-brief.yaml").read_text(encoding="utf-8")
    assert not re.search("cr-?3t", text + ran.stdout)
    assert yaml.safe_load(text)["source_repo"] == FORMS[given]
    assert "credential helper" in ran.stdout and "looks to hold a key" not in ran.stdout


def test_a_key_that_can_name_a_page_stays_and_is_named(tmp_path):
    page = "https://docs.example.test/g?api_key=s3cr-3t"
    ran = _run("skf-write-skill-brief.py", "write", "--target", tmp_path / "skill-brief.yaml", "--from-flat",
               stdin=json.dumps(_context(CLEAN, doc_urls=[{"url": page, "label": "g"}])))
    assert page in (tmp_path / "skill-brief.yaml").read_text(encoding="utf-8")
    assert "looks to hold a key" in ran.stdout and "s3cr-3t" not in ran.stdout and "credential helper" not in ran.stdout


def test_an_address_that_may_still_hold_a_login_is_named(tmp_path):
    for given, warned in ((f"https://user:12/s3cr-3t@{HOST}/a/b.git", True), (f"https://user%3As3cr-3t%40{HOST}/a/b.git", True),
                          (f"s3cr-3t@{HOST}:8443/a/b", True), (f"git@{HOST}:22/b", False), (f"https://{HOST}/@a/b", False),
                          (f"https://user:p@ss/s3cr-3t@{HOST}/a/b.git", True), (f"https://user:p@{HOST}/@a/b", False),
                          ("https://user:p@localhost/@a/b", False), ("https://user:p@h:80/@a/b", False),
                          ("https://user:p@[::1]/@a/b", False), ("https://user:p@gitserver/a/b", False),
                          ("https://gitserver/@a/b", False)):
        ran = _run("skf-write-skill-brief.py", "write", "--target", tmp_path / "skill-brief.yaml", "--from-flat",
                   stdin=json.dumps(_context(given)))
        assert ("cannot tell from the end of a login" in ran.stdout) == warned, ran.stdout + ran.stderr
        assert "s3cr-3t" not in "".join(json.loads(ran.stdout)["warnings"])


def test_a_text_of_a_brief_loses_the_login_of_a_document(tmp_path):
    page = "https://user:s3cr-3t@docs.example.test/g"
    ran = _run("skf-write-skill-brief.py", "write", "--target", tmp_path / "skill-brief.yaml", "--from-flat", stdin=json.dumps(
        _context(CLEAN, doc_urls=[{"url": page, "label": "g"}], scope_notes=f"The guide is {page}/start.")))
    brief = yaml.safe_load((tmp_path / "skill-brief.yaml").read_text(encoding="utf-8"))
    assert brief["scope"]["notes"] == "The guide is https://docs.example.test/g/start.", ran.stderr


def test_no_text_of_a_brief_holds_that_login(tmp_path):
    more = {"scope_notes": f"cloned from {LOGIN}", "scripts_intent": f"see {LOGIN}",
            "doc_urls": [{"url": "https://docs.example.test/g", "label": f"of {LOGIN}"}]}
    ran = _run("skf-write-skill-brief.py", "write", "--target", tmp_path / "skill-brief.yaml", "--from-flat",
               stdin=json.dumps(_context(LOGIN, **more)))
    text = (tmp_path / "skill-brief.yaml").read_text(encoding="utf-8")
    assert "cr-3t" not in text + ran.stdout and text.count(CLEAN) == 5, ran.stderr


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
    given = page.replace("//", "//user:s3cr-3t@")
    ran = _run("skf-write-skill-brief.py", "write", "--target", tmp_path / "skill-brief.yaml", "--from-flat",
               stdin=json.dumps(_context(given, source_type="docs-only", scope_type="docs-only", scope_include=[],
                                         doc_urls=[{"url": given, "label": "c"}])))
    text = (tmp_path / "skill-brief.yaml").read_text(encoding="utf-8")
    brief = yaml.safe_load(text)
    assert brief["source_repo"] == brief["doc_urls"][0]["url"] == page and page in brief["description"], ran.stderr
    assert "cr-3t" not in text + ran.stdout and "credential helper" not in ran.stdout
    (tmp_path / "old.yaml").write_text(text.replace(page, given), encoding="utf-8")
    shown = json.loads(_run("skf-validate-brief-schema.py", tmp_path / "old.yaml").stdout)["brief"]
    assert shown == brief
    (tmp_path / "old.yaml").write_text(text.replace(page, given).replace("label: c", f"label: 'c, {given}'"), encoding="utf-8")
    shown = json.loads(_run("skf-validate-brief-schema.py", tmp_path / "old.yaml").stdout)["brief"]
    assert shown["doc_urls"] == [{**brief["doc_urls"][0], "label": f"c, {page}"}]


def test_an_amended_brief_and_its_copy_hold_none(tmp_path):
    brief = {"name": "widgets", "version": "1.0.0", "source_type": "source", "source_repo": LOGIN, "language": "js",
             "description": f"From {LOGIN}. Use when needed.", "forge_tier": "Quick", "created": "2026-12-30",
             "created_by": "a", "scope": {"type": "full-library", "include": ["src/**"], "exclude": [], "notes": ""}}
    file, amend = tmp_path / "skill-brief.yaml", ("skf-write-skill-brief.py", "amend", "--target")
    file.write_text("# mine\n" + yaml.safe_dump(brief), encoding="utf-8")
    first = _run(*amend, file, stdin=json.dumps({"exclude": ["docs/**"]}))
    copies = "".join(path.read_text(encoding="utf-8") for path in tmp_path.iterdir())
    assert first.returncode == 0 and "cr-3t" not in copies + first.stdout and "# mine" in copies
    assert yaml.safe_load(file.read_text(encoding="utf-8"))["source_repo"] == CLEAN
    assert "credential helper" in json.loads(first.stdout)["warnings"][0]
    assert "warnings" not in json.loads(_run(*amend, file, stdin=json.dumps({"exclude": ["a/**"]})).stdout)


@pytest.mark.parametrize("tail, key", [
    *((tail, True) for tail in ("?token=s", "?api_key=s", "?key=s", "?apikey=s", "?pat=s", "?pwd=s", "?jwt=s", "?a=b&sig=s",
                                ";token=s", "#access_token=s", "#/guide?token=s", f"?ghp_{TOKEN}", f"?x=ghp_{TOKEN}")),
    *((tail, False) for tail in ("", "?path=/docs", "?design=1", "?author=a", "?v=2", "#/guide", "?title=Client",
                                 "?keyword=react", "?code=E100", f"?{TOKEN}", f"?x={TOKEN}", "#section_1_installing_the_library",
                                 "#section-2-of-the-guide-to-getting-started", "?thenameofoneverylongsection",
                                 "?0123456789abcdef0123456789abcdef", "?id=0123456789abcdef0123456789abcdef", "?keyboard=us",
                                 "#a5f3c0de5f3c0de5f3c0de5f3c0de5f3", "#diff-0123456789abcdef0123456789abcdef"))])
def test_a_page_with_what_looks_like_a_key_is_named(tail, key):
    page = f"https://docs.example.test/g{tail}"
    for brief in ({"doc_urls": [{"url": page}]}, {"source_type": "docs-only", "source_repo": page.replace("//", "//u:s3cr-3t@")}):
        _, notes = load("skf-write-skill-brief")._drop_logins(brief)
        assert any("looks to hold a key" in note for note in notes) == key and "s3cr-3t" not in str(brief)
        assert not key or tail not in " ".join(notes)


def test_a_step_reads_an_old_brief_without_its_login(tmp_path):
    brief = {"name": "widgets", "version": "1.0.0", "source_type": "source", "source_repo": LOGIN, "language": "js",
             "description": f"From {LOGIN}. Use when needed.", "forge_tier": "Quick", "created": "2026-12-30",
             "created_by": "a", "scope": {"type": "full-library", "include": ["src/**"], "exclude": [], "notes": ""}}
    (tmp_path / "b.yaml").write_text(yaml.safe_dump(brief), encoding="utf-8")
    ran = _run("skf-validate-brief-schema.py", tmp_path / "b.yaml")
    assert ran.returncode == 0 and "cr-3t" not in ran.stdout
    assert json.loads(ran.stdout)["brief"]["source_repo"] == CLEAN


@pytest.mark.parametrize("login, path", [("s3cr-3t\\ud83d\\ude00", ""), ("s3cr-3t", "\\ud83d\\ude00"), ("s3cr-3t\\ud83d", "")],
                         ids=["in-the-login", "in-the-path", "one-alone"])
@pytest.mark.parametrize("field", ["source_repo", "doc_urls"])
def test_an_address_with_a_character_utf_8_cannot_hold_ends_in_no_traceback(tmp_path, field, login, path):
    """YAML's `\\ud83d\\ude00` gives the two halves of one character, not the character."""
    address = f'"https://user:{login}@{HOST}/acme/widgets{path}"'
    lines = ["name: widgets", 'version: "1.0.0"', "source_type: source", "language: js", "description: Use when needed.",
             "forge_tier: Quick", 'created: "2026-12-30"', "created_by: a",
             'scope: {type: full-library, include: ["src/**"], exclude: [], notes: ""}',
             f"source_repo: {address if field == 'source_repo' else CLEAN}",
             *([f"doc_urls: [{{url: {address}, label: Guide}}]"] if field == "doc_urls" else [])]
    (tmp_path / "b.yaml").write_text("\n".join(lines) + "\n", encoding="utf-8")
    ran = _run("skf-validate-brief-schema.py", tmp_path / "b.yaml")
    assert ran.returncode == 0 and "cr-3t" not in ran.stdout + ran.stderr, ran.stderr
    shown = json.loads(ran.stdout)["brief"]
    shown = shown["source_repo"] if field == "source_repo" else shown["doc_urls"][0]["url"]
    # JSON's own escapes join the two halves. In ASCII, so that a report of a failure can hold it.
    assert ascii(shown) == ascii(f"https://{HOST}/acme/widgets" + ("\U0001f600" if path else ""))


def test_a_text_with_such_an_address_loses_its_login():
    given = f"https://user:s3cr-3t\ud83d@{HOST}/a/\ude00"
    text = f"see {given} and {quote(given, safe='', errors='surrogatepass')}."
    clean = f"https://{HOST}/a/\ude00"
    left = f"see {clean} and {quote(clean, safe='', errors='surrogatepass')}."
    assert ascii(ROOT.cut(text, (given, clean))) == ascii(left)


def test_old_and_clean_addresses_name_one_source(tmp_path):
    drafts = load("skf-brief-drafts")
    assert {drafts.target_key(form) for form in (LOGIN, CLEAN)} == {drafts.target_key(CLEAN)}
    assert {TREE.parse_remote(form) for form in FORMS if HOST in form} == {TREE.parse_remote(CLEAN)}
    assert TREE.parse_remote(f"git:s3cr-3t@{HOST}:acme/widgets") is None  # ssh takes no password in this form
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
    metadata = {"source_repo": f"{wiki}Server".replace("//", "//user:s3cr-3t@"), "scope_type": "docs-only"}
    skill = {"name": "wiki", "metadata": metadata, "skf_skill": True}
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


def test_the_registry_holds_no_login_it_was_given(tmp_path):
    target, rw = tmp_path / "forge-tier.yaml", load("skf-forge-tier-rw")
    tools = {name: False for name in ("ast_grep", "gh_cli", "qmd", "ccc")}
    target.write_text(rw.render_forge_tier_yaml(rw._payload_from({"tools": tools, "tier": "Quick"})), encoding="utf-8")
    ran = _run("skf-forge-tier-rw.py", "register-ccc-index", "--target", target,
               stdin=json.dumps({"source_repo": LOGIN, "path": "/w", "skill_name": "widgets"}))
    text = target.read_text(encoding="utf-8")
    assert ran.returncode == 0 and "cr-3t" not in text + ran.stdout and CLEAN in text, ran.stderr


@pytest.mark.parametrize("filtered, judged, named, before", [
    (LOGIN, CLEAN, CLEAN, CLEAN), (CLEAN, LOGIN, CLEAN, CLEAN), (CLEAN, CLEAN, LOGIN, CLEAN), (CLEAN, CLEAN, CLEAN, LOGIN)])
def test_the_units_are_merged_whichever_file_holds_the_login(filtered, judged, named, before, tmp_path):
    """The files of a run of an older release, taken over by this one, hold the address as typed."""
    (tmp_path / "src").mkdir()
    for name in "abc":
        (tmp_path / "src" / f"{name}.ts").write_text("export const a = 1\n" * 60, encoding="utf-8")
    ran = _run("skf-disqualify-candidates.py", "filter", "--boundaries", "-", "--source-root", tmp_path,
               "--tree-dir", tmp_path / "trees", f"--project-path={CLEAN}", stdin='[{"name": "w", "path": "."}]')
    files = {"filter": {**json.loads(ran.stdout), "project_path": filtered},
             "names": {"names": [{"target": named, "manifest_name": None, "name": "widgets"}]},
             "judgments": [{"project_path": judged, "path": ".", "status": "new", "boundary_type": "package",
                            "scope_type": "full-library", "confidence": "high", "rationale": "strong: 2"}],
             "out": {"units": [{"project_path": before, "path": ".", "name": "widgets"}], "dropped": []}}
    for name, value in files.items():
        (tmp_path / f"{name}.json").write_text(json.dumps(value), encoding="utf-8")
    ran = _run("skf-disqualify-candidates.py", "units", "--add", *(
        part for name in files for part in (f"--{name}", tmp_path / f"{name}.json")))
    assert ran.returncode == 0, ran.stdout + ran.stderr
    assert [unit["name"] for unit in json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))["units"]] == ["widgets"]


def test_the_units_of_a_report_of_an_older_release_are_found(tmp_path):
    """The units file holds the clean address, and the report that 14.6.1 wrote the one with the login; and the reverse."""
    for held, given in ((CLEAN, LOGIN), (LOGIN, CLEAN), (LOGIN, LOGIN)):
        units = {"units": [{"project_path": held, "name": "widgets", "path": "."}]}
        (tmp_path / "units.json").write_text(json.dumps(units), encoding="utf-8")
        ran = _run("skf-count-imports.py", "units-from", "--units-file", tmp_path / "units.json", f"--project-path={given}")
        assert ran.returncode == 0 and "widgets" in ran.stdout, ran.stderr
    ran = _run("skf-count-imports.py", "units-from", "--units-file", tmp_path / "units.json",
               f"--project-path={LOGIN.replace('widgets', 'other')}")
    assert ran.returncode == 1 and "acme/other" in ran.stderr and "s3cr-3t" not in ran.stderr


def test_a_name_and_a_description_hold_no_key():
    inventory = load("skf-skill-inventory")
    assert {inventory.derive_name(form) for form in FORMS} == {"widgets"}
    assert inventory.derive_name("https://user:s3cr-3t@docs.example.test/g?key=s3cr-3t") == "docs-example-test"
    described = load("skf-compose-description").compose("widgets", LOGIN, None)["description"]
    assert "cr-3t" not in described and CLEAN in described


@pytest.mark.parametrize("given, clean, kind", [
    *((form, clean, "remote") for form, clean in FORMS.items() if clean == CLEAN and "://" in form),
    ("https://user:s3cr-3t@docs.example.test/g?v=2#a", "https://docs.example.test/g?v=2#a", "docs"),
    ("https://docs.example.test/g?v=2&token=s3cr-3t", "https://docs.example.test/g?v=2&token=s3cr-3t", "docs")])
def test_the_address_a_step_goes_on_with_is_the_clean_one(given, clean, kind):
    ran = json.loads(_run("skf-skill-inventory.py", "derive-name", "--target", given).stdout)
    assert (ran["source_repo"], ran["kind"], ran["clone_url"]) == (clean, kind, given if kind == "remote" else None)


def test_the_message_of_a_page_that_git_was_asked_for_holds_no_login(monkeypatch, capsys):
    inventory, page = load("skf-skill-inventory"), "https://user:s3cr-3t@docs.example.test/acme/g"
    for verdict, hint in (("credentials", None), ("repository-page", "https://user:s3cr-3t@docs.example.test/acme.git")):
        monkeypatch.setattr(inventory, "probe_git", lambda target: (verdict, hint))
        inventory._main_derive_name(["--target", page, "--probe-git"])
        said = capsys.readouterr().out
        assert "s3cr-3t" not in said and json.loads(said)["halt_message"].startswith("https://docs.example.test/acme/g ")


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
    for number, (url, folder) in enumerate(((f"https://user:s3cr-3t@{HOST}/", tmp_path / "asks"),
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


def test_two_spellings_of_one_address_are_one():
    same = {TREE._one_address(form) for form in (LOGIN, CLEAN, f"HTTPS://{HOST.upper()}/acme/widgets.git/", f"{CLEAN}#x")}
    assert same == {TREE._one_address(CLEAN)} and TREE._one_address(CLEAN.replace("acme", "Acme")) not in same


def test_git_gets_the_address_as_it_was_typed():
    for form in (LOGIN, f"https://s3cr-3t@{HOST}/acme/widgets.git", f"ssh://git@{HOST}/acme/widgets.git"):
        assert TREE._url(form, TREE.parse_remote(form)) == form


@pytest.mark.parametrize("error", ["fatal: could not read Username for 'https://git.example.test': terminal prompts "
                                   "disabled", "fatal: Authentication failed for 'https://git.example.test/'"])
def test_a_stop_for_a_login_says_what_to_do(error):
    out = TREE._shown({"message": f"Could not reach {LOGIN} ({error})", "warnings": [f"x {LOGIN}"]}, LOGIN)
    assert "cr-3t" not in json.dumps(out)
    assert "credential helper" in out["message"] and "ssh" in out["message"] and f"git ls-remote {CLEAN}" in out["message"]
    assert TREE._shown({"message": "Could not reach x (fatal: Could not resolve host)"}, CLEAN)["message"].endswith("host)")
    answered = {"message": f"GitHub answered for x, but its tag list could not be read ({error})."}
    assert TREE._shown(dict(answered), CLEAN)["message"].endswith(").")


# --- the written results ---


def test_a_result_holds_none(tmp_path):
    run = tmp_path / "skf-quick-skill-20261230-000000"
    run.mkdir()
    asked = f"{CLEAN}?token=s3cr-3t"
    _run("skf-emit-result-envelope.py", "record", "--run-dir", run, "--warning", f"no answer from {LOGIN}")
    noted = _run("skf-emit-result-envelope.py", "record", "--workflow", "skf-quick-skill", "--run-dir", run, "--decision",
                 stdin=json.dumps({"gate": "compile.review", "default_action": "continue", "taken_action": "continue",
                                   "reason": f"read {LOGIN}"}))
    assert noted.returncode == 0, noted.stderr
    ran = _run("skf-emit-result-envelope.py", "emit-halt", "--workflow", "skf-quick-skill", "--run-dir", run,
               "--result-dir", run, stdin=json.dumps({
                   "halt_reason": "resolution-failure", "phase": "resolve-target:1", "path": asked,
                   "reason": f"{asked} gave no answer: nonnumeric port: 'user:s3cr-3t@{HOST}'"}))
    written = "".join(path.read_text(encoding="utf-8") for path in run.glob("*result*.json"))
    assert ran.returncode == 0 and HOST in ran.stdout, ran.stderr
    assert "cr-3t" not in ran.stdout + written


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
    assert "cr-3t" not in first + second and json.loads(first)["results"][0]["target"] == CLEAN


def test_the_records_of_a_built_skill_hold_none(tmp_path):
    """What Update Skill writes again, the licence record and a document that metadata.json lists."""
    manifest = load("skf-build-change-manifest")
    upstream = {"source_repo": f"{LOGIN}?token=s3cr-3t"}  # of a repository, whatever the skill is built from
    old = {"source_repo": LOGIN, "source_root": LOGIN, "scope_type": "docs-only", "upstream_files": upstream}
    manifest._record_metadata_paths(old, tmp_path)
    assert old == {"source_repo": CLEAN, "source_root": CLEAN, "scope_type": "docs-only", "upstream_files": {"source_repo": CLEAN}}
    licence = load("skf-upstream-license")
    assert licence._source_name({"source_repo": LOGIN, "source_commit": "abc"}).startswith(f"{CLEAN} ")
    [entry] = load("skf-detect-docs")._recorded_entries(
        [{"url": "https://user:s3cr-3t@docs.example.test/g?v=2"}, {"url": "https://docs.example.test/g?v=2"}], "now")
    assert entry["url"] == "https://docs.example.test/g?v=2"


@pytest.mark.parametrize("kind, tail", [("docs-only", "?token=A"), ("source", "")])
def test_a_page_is_known_by_its_skill(kind, tail, tmp_path):
    """In the files Create, Update and Quick Skill write: neither its ending nor its host says what this address is."""
    given, clean = f"https://user:s3cr-3t@{HOST}/acme/widgets?token=A", f"https://{HOST}/acme/widgets"
    create, update = load("skf-extraction-inventory"), load("skf-build-change-manifest")
    data = {"skill_name": "w", "extraction_mode": kind, "tier": "Quick", "exports": []}
    provenance = create.provenance_map(data, {"source_repo": given, "source_commit": None}, tmp_path)[0]
    metadata = create.build_metadata(
        data, {"name": "w", "source_repo": given, "source_type": kind, "scope": {"type": "full-library"}},
        {"stats": {}, "confidence_distribution": {}},
        {"version": "1", "language": "js", "source_root": given, "source_commit": None, "source_ref": None, "qmd_version": None},
        "1", "w", tmp_path)[0]
    updated = update.apply_update(
        update_type="full", provenance={**provenance, "source_repo": given}, skill_name="w", generation_date="now",
        test_report_run_id=None, confidence_tier="Quick", manual_sections_preserved=0, project_root=tmp_path,
        metadata={"source_type": kind, "source_repo": given})[0]
    found = (provenance["source_repo"], metadata["source_repo"], metadata["source_root"], updated["source_repo"])
    assert found == (clean + tail,) * 4
    assert load("skf-render-quick-metadata")._recorded(given, given, None) == (clean, clean)


def test_an_update_of_a_skill_without_a_login_reads_no_file_for_one(tmp_path, monkeypatch):
    update = load("skf-build-change-manifest")
    monkeypatch.setattr(update, "_manual_blocks", None)
    assert update._drop_login(_package(tmp_path / "widgets", CLEAN), {"source_repo": CLEAN, "doc_sources": [{"url": CLEAN}]}) == []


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
            for line in path.read_text(encoding="utf-8").splitlines() if "s3cr-3t" in line]
    assert ran.returncode == 0 and left == [("SKILL.md", f"mine {LOGIN}")], ran.stderr
    assert CLEAN in json.loads((package / "metadata.json").read_text(encoding="utf-8"))["description"]
    notes = " ".join(json.loads(ran.stdout)["warnings"])
    assert "metadata.json, SKILL.md, context-snippet.md, references/a.md" in notes
    assert "source-login-kept: SKILL.md (line 9) still holds" in notes
    assert "s3cr-3t" not in ran.stdout + ran.stderr
    was = {path: path.read_bytes() for path in package.rglob("*.md")}
    again = _updated(package)  # the address is clean now: nothing to change, and the block is named still
    assert "source-login:" not in again.stdout and "source-login-kept: SKILL.md (line 9)" in again.stdout
    assert was == {path: path.read_bytes() for path in package.rglob("*.md")}
    assert [issue["field"] for issue in _logins_that_export_names(package)] == ["SKILL.md"]


def _logins_that_export_names(package):
    ran = _run("skf-validate-output.py", package, "--export-gate")
    assert ran.returncode == 0 and "s3cr-3t" not in ran.stdout, ran.stderr
    issues = json.loads(ran.stdout)["validation"]["metadata"]["issues"]
    return [issue for issue in issues if "login" in issue["message"]]


@pytest.mark.parametrize("address", [
    "https://github.com/acme/widgets#readme", "https://github.com/acme/widgets?tab=readme-ov-file",
    "ssh://acme-team@bitbucket.org/acme/widgets.git", "https://<user>@dev.azure.com/acme/widgets/_git/widgets",
    "https://acme@dev.azure.com/acme/widgets/_git/widgets"])
def test_what_is_no_login_is_called_none(address, tmp_path):
    """Export says nothing of a user name; the update that takes it out of the files says which it changed."""
    package = _package(tmp_path / "widgets", address)
    assert not _logins_that_export_names(package)
    said = _updated(package).stdout
    assert ("when it was a password or a token, renew it" in said) == ("@dev." in address) and "source-login-kept" not in said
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
    assert "cr-3t" not in (package / "context-snippet.md").read_text(encoding="utf-8")
    kept = next(note for note in json.loads(ran.stdout)["warnings"] if note.startswith("source-login-kept"))
    left = [issue["field"] for issue in _logins_that_export_names(package)]
    assert sorted(left) == ["SKILL.md", "metadata.json", "references/b.json", "scripts/README.md"]
    assert all(f"{name} (line " in kept for name in left)
    assert "out of SKILL.md, context-snippet.md, " in ran.stdout and "metadata.json (line " in kept
    assert all(f"references/{name}" in ran.stdout.split("source-login-kept")[0] for name in ("UP.MD", "a.md"))


def test_a_document_and_its_citation_lose_the_login_together(tmp_path):
    page = "https://user:s3cr-3t@wiki.example.test/g?v=2"
    entry = {"url": page, "detected_via": "brief_doc_urls", "content_hash": None, "recorded_at": "2026-12-30"}
    package = _package(tmp_path / "widgets", CLEAN, doc_sources=[entry, "odd"])
    (package / "references" / "a.md").write_text(f"x [EXT:{page}]\n", encoding="utf-8")
    ran = _updated(package)
    clean = page.replace("user:s3cr-3t@", "")
    assert json.loads((package / "metadata.json").read_text(encoding="utf-8"))["doc_sources"] == [{**entry, "url": clean}, "odd"]
    assert (package / "references" / "a.md").read_text(encoding="utf-8") == f"x [EXT:{clean}]\n", ran.stderr
    assert "out of metadata.json, references/a.md. " in ran.stdout and not _logins_that_export_names(package)


def test_export_looks_at_each_address_the_metadata_records(tmp_path):
    """A list of repositories, the repository of the upstream files, and a document."""
    page = "https://docs.example.test/g"
    for number, (repo, more, held) in enumerate((
            (["acme/other", CLEAN], {}, LOGIN), ("acme/other", {"upstream_files": {"source_repo": CLEAN}}, LOGIN),
            ("acme/other", {"doc_sources": [{"url": page}]}, page.replace("//", "//user:s3cr-3t@")),
            ("acme/other", {"doc_sources": [{"url": page}]}, f"{page}?key=s3cr-3t"))):
        package = _package(tmp_path / str(number) / "widgets", "acme/other", **more)
        metadata = json.loads((package / "metadata.json").read_text(encoding="utf-8"))
        (package / "metadata.json").write_text(json.dumps({**metadata, "source_repo": repo}), encoding="utf-8")
        assert not _logins_that_export_names(package)
        (package / "references" / "a.md").write_text(held, encoding="utf-8")
        assert [issue["field"] for issue in _logins_that_export_names(package)] == ["references/a.md"], more


def test_an_update_cleans_each_folder_of_references_and_keeps_the_line_ends(tmp_path):
    package = _package(tmp_path / "widgets", LOGIN)
    (package / "references" / "x").mkdir()
    (package / "references" / "x" / "y.md").write_bytes(f"a\r\n{LOGIN}\r\nb\n\xff".encode("latin-1"))
    ran = _updated(package)
    assert (package / "references" / "x" / "y.md").read_bytes() == f"a\r\n{CLEAN}\r\nb\n\xff".encode("latin-1"), ran.stderr
    assert "references/x/y.md. " in ran.stdout and not _logins_that_export_names(package)[1:]


@pytest.mark.parametrize("address, clean", [
    (f"https://{HOST}/acme/widgets?token=s3cr-3t", f"https://{HOST}/acme/widgets"),
    (f"https://glpat-{TOKEN}@{HOST}/acme/widgets.git", CLEAN), (f"user:s3cr-3t@{HOST}/acme/widgets", f"{HOST}/acme/widgets")])
def test_an_update_knows_the_address_of_a_repository_by_its_skill(address, clean, tmp_path):
    """No ending and no known host says that it is one, but the skill is not built from documentation alone. The same
    rule holds for source_root, and Export names what the update cleans."""
    package = _package(tmp_path / "widgets", address, source_root=address)
    assert [issue["field"] for issue in _logins_that_export_names(package)] == [
        "SKILL.md", "context-snippet.md", "metadata.json", "references/a.md"]
    ran = _updated(package)
    now = json.loads((package / "metadata.json").read_text(encoding="utf-8"))
    assert (now["source_repo"], now["source_root"]) == (clean, clean), ran.stderr
    assert "source-login: this update took" in ran.stdout
    assert (package / "references" / "a.md").read_text(encoding="utf-8") == f"see {clean}\n"
    assert [issue["field"] for issue in _logins_that_export_names(package)] == ["SKILL.md"]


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
    assert json.dumps(read) == was and "cr-3t" not in json.dumps(left) and left["doc_sources"] != read["doc_sources"]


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
    page = "https://user:s3cr-3t@docs.example.test/g"
    short = page.replace("user:s3cr-3t", "s3cr-3t")  # a token that no warning recognises stands in doc_sources
    for name, docs, holds in (("scope_type", [], False), ("source_type", [{"url": page, "detected_via": "brief_doc_urls"}], True),
                              ("source_type", [{"url": short, "detected_via": "brief_doc_urls"}], None)):
        package = _package(tmp_path / f"{name}-{holds}" / "widgets", CLEAN if holds is None else page, **{name: "docs-only"},
                           doc_sources=docs)
        text = (package / "SKILL.md").read_text(encoding="utf-8").replace(f"The widgets skill, from {page}.", "A skill.")
        (package / "SKILL.md").write_text(text, encoding="utf-8")
        was = (package / "references" / "a.md").read_bytes()
        ran = _updated(package)
        assert ran.returncode == 0 and (package / "references" / "a.md").read_bytes() == was
        now = json.loads((package / "metadata.json").read_text(encoding="utf-8"))
        assert now["doc_sources"] == docs and "cr-3t" not in now["source_repo"]
        said = " ".join(json.loads(ran.stdout)["warnings"])
        if holds is None:  # nothing was cleaned, so nothing may say so
            assert "source-login" not in said
            continue
        assert ("out of metadata.json. " in said) != holds and "s3cr-3t" not in ran.stdout
        assert "source-login-kept: SKILL.md (line 6, 9), context-snippet.md (line 1)" in said
        assert ("metadata.json (line " in said) == holds and len(_logins_that_export_names(package)) == 3 + holds


def test_export_names_each_file_that_holds_a_login_and_goes_on(tmp_path):
    package = _package(tmp_path / "widgets", LOGIN)
    ran = _run("skf-validate-output.py", package, "--export-gate")
    out = json.loads(ran.stdout)
    named = {issue["field"]: issue for issue in _logins_that_export_names(package)}
    assert set(named) == {"SKILL.md", "context-snippet.md", "metadata.json", "references/a.md"}
    assert {issue["severity"] for issue in named.values()} == {"low"} and "line 3, 6, 9" in named["SKILL.md"]["message"]
    assert ran.returncode == 0 and out["result"] == "PASS" and "s3cr-3t" not in ran.stdout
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
        "?private_token=s3cr-3t", "/?token=s3/cr-3t", "#token=s3cr-3t", ";private_token=s3cr-3t", "&private_token=s3cr-3t",
        "%3Fprivate_token=s3cr-3t", ";a=b&token=s3/cr-3t")),
    *(f"https://{login}@{HOST}/acme/Widgets.git" for login in (
        "ci:s3cr%23et", "ci:s3cr%3Fet", "ci:s3cr#et", "ci:s3cr?et", "ci:s3;cr-3t", "ci:s3/cr-3t", "s3cr%23et", "s3cr#et",
        "ci%3As3cr%23et%40x")),
    f"git@{HOST}:acme/Widgets.git", f"https://{HOST}/a;b/c&d/Widgets/", "../acme/Widgets"])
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

    built = record(text % "s3cr-3t")
    assert record(text % "n3wpw") == built and "sha256:" in json.dumps(built)
    assert record(text % "s3cr-3t" + "  # an edit\n") != built


@pytest.mark.parametrize("text", [
    "https://user:%s@h.test/lib.tgz", "https://h.test/lib.tgz?token=%s", "https://h.test/lib.tgz?ref=v1&token=%s",
    "https://h.test/lib.tgz?ref=v1;token=%s", "https://h.test/lib.tgz?key=%s",
    "github:user:%s@o/r", "gist://user:%s@h.test/a", "ssh://git:%s@h.test/a", "github:a,https://user:%s@h.test/lib.tgz",
    "https://h.test/a https://h.test/b?token=%s", "::__archiveUrl=https%%3A%%2F%%2Fuser%%3A%s%%40h.test%%2Flib.tgz",
    "::__archiveUrl=https%%3A%%2F%%2Fh.test%%2Flib.tgz%%3Ftoken%%3D%s"])
def test_a_renewed_login_is_no_other_text(text):
    whole = load("skf-library-versions")._whole
    assert whole((text % "s3cr-3t").encode()) == whole((text % "n3wpw").encode())


def test_the_fields_that_name_a_source_are_one_list():
    """Both scripts read alone, so each holds it: a map can be built where skf-source-root.py is missing."""
    assert load("skf-library-versions").SOURCE_FIELDS == ROOT._SOURCE_FIELDS


def test_what_names_another_version_is_another_text():
    whole = load("skf-library-versions")._whole
    for text in ("https://h.test/a.tgz?sha=%s&token=x", "https://h.test/%s/a.tgz", "https://h.test/a#%s",
                 *(f"https://h.test/a.tgz?{field}" for field in (
                     "sha=lib@%s", "ref=@acme/lib@%s", "sha=lib%%40%s", "ref=%s%%2Bbuild", "ref=%s~rc1", "x=lib-%s.tgz",
                     "revision=%s", "SHA=lib@%s", "x=lib-%s%%2Etgz",
                     "token=x&sha=nightly20250101build0%s", "Tag=release20250101T1200Z0%s", "ref=r0123456789abcdef0123_%s;t=x",
                     f"sha=ghp_{TOKEN}%s")),
                 "https%%3A%%2F%%2Fh.test%%2Fa.tgz%%3Fref%%3D%s", "a@b %s",
                 "https%%3A%%2F%%2Fh.test%%2Fa.tgz%%3Fref%%3Drelease20250101T1200Z0%s%%26token%%3Dx"):
        assert whole((text % "v4.1.0").encode()) != whole((text % "v5.0.0").encode()), text
        assert whole((text % "4").encode()) != whole((text % "5").encode()), text
    plain = b"lib@4.1.0:\n  resolution: {tarball: https://h.test/a@b/lib.tgz}\n"
    assert whole(plain) == f"sha256:{hashlib.sha256(plain).hexdigest()}"  # a text with neither keeps its hash


def test_a_stack_of_an_older_release_is_compared_as_before(tmp_path):
    """14.6.0 and 14.6.1 recorded the hash of the whole text: with nothing changed, nothing may be reported."""
    versions = load("skf-library-versions")
    lock = ("lockfileVersion: '9.0'\nimporters:\n\n  .:\n    dependencies:\n      lib:\n        specifier: ^4\n"
            "        version: 4.1.0\n\npackages:\n\n  lib@4.1.0:\n    resolution: {integrity: sha512-x}\n")
    settings = f"overrides: &all\n  other: git+{LOGIN}\n  more: https://{HOST}/more.tgz?key=s3cr-3t\n"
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


# --- what a run prints ---


def _pages(tmp_path, *pages, scripts=SCRIPTS):
    brief = tmp_path / "skill-brief.yaml"
    brief.write_text(json.dumps({"name": "widgets", "doc_urls": pages}), encoding="utf-8")
    ran = subprocess.run([sys.executable, str(scripts / "skf-derive-assembly-shape.py"), str(brief)], text=True,
                         encoding="utf-8", capture_output=True)
    assert ran.returncode == 0, ran.stderr
    return ran.stdout


@pytest.mark.parametrize("given, fetched, cited", [
    (f"https://user:s3cr-3t@{HOST}/guide/", None, f"https://{HOST}/guide/"),
    (f"https://{TOKEN}@{HOST}/guide?title=A#b", None, f"https://{HOST}/guide?title=A#b"),
    (f"https://user:s3$cr-3t@{HOST}/a b", f"https://user:s3%24cr-3t@{HOST}/a%20b", f"https://{HOST}/a%20b"),
    (f"https://user:s3/cr-3t@{HOST}/@acme/guide", None, f"https://{HOST}/@acme/guide"),
    (f"https://user:s3cr-3t@{HOST}/guide?token=a#b", None, f"https://{HOST}/guide?token=a#b"),
    ("https://user:s3cr-3t@github.com/a/b?token=a#b", None, "https://github.com/a/b?token=a#b")])
def test_a_documentation_page_is_read_with_its_login_and_cited_without_it(given, fetched, cited, tmp_path):
    entry = {"url": f" {given} ", "label": f"Guide, {given}", "cite_url": given, "notes": [1]}
    [entry, bare] = json.loads(_pages(tmp_path, entry, given))["doc_urls"]
    assert entry == {"url": fetched or given, "label": f"Guide, {cited.replace('%20', ' ')}", "cite_url": cited, "notes": [1]}
    assert bare == {"url": fetched or given, "cite_url": cited}


def test_a_page_without_a_login_is_printed_as_before_and_cited_so(tmp_path):
    pages = [f"https://{HOST}/@acme/guide@2?title=A&b=1#c", "file:///srv/My docs/a@b.md", f"{HOST}/guide", "docs/guide.md"]
    printed = _pages(tmp_path, *({"url": page, "source": "homepage"} for page in pages))
    assert printed == json.dumps({"assembly_shape": "standard", "gate_signal": None, "doc_urls": [
        {"url": page, "source": "homepage", "cite_url": page} for page in pages]}) + "\n"
    typed = f"https://{HOST}/a b"  # no login, so its label stays as it was typed
    [entry] = json.loads(_pages(tmp_path, {"url": typed, "label": typed}))["doc_urls"]
    assert entry == {"url": f"https://{HOST}/a%20b", "label": typed, "cite_url": f"https://{HOST}/a%20b"}


@pytest.mark.parametrize("body", [None, "raise RuntimeError\n", "def (\n", "x = 1\n"])
def test_a_page_is_still_read_when_no_helper_tells_its_login(body, tmp_path):
    scripts = shutil.copytree(SCRIPTS, tmp_path / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
    (scripts / "skf-source-root.py").unlink()
    if body is not None:
        (scripts / "skf-source-root.py").write_text(body, encoding="utf-8")
    entry = {"url": f" {LOGIN} ", "label": f"Guide, {LOGIN}", "notes": [1]}
    [login, clean] = json.loads(_pages(tmp_path, entry, f"https://{HOST}/guide", scripts=scripts))["doc_urls"]
    bare = f"{HOST}/acme/widgets.git"
    assert login == {"url": LOGIN, "label": f"Guide, {bare}", "notes": [1], "cite_url": bare}
    assert clean == {"url": f"https://{HOST}/guide", "cite_url": f"https://{HOST}/guide"}


VERSIONS = {  # as package.json holds it: as the scan prints it
    f"git+https://user:s3cr-3t@{HOST}/a/b.git#v1": f"git+https://{HOST}/a/b.git#v1",
    f"https://{TOKEN}@{HOST}/b.tgz": f"https://{HOST}/b.tgz",
    f"https://{HOST}/a/b.git?token=s3cr-3t#v1": f"https://{HOST}/a/b.git#v1",
    "github:user:s3cr-3t@a/b#v1.2.0": "v1.2.0",
    **dict.fromkeys((f"user:s3cr-3t@{HOST}/a/b", f"{TOKEN}@{HOST}", "b?token=s3cr-3t", f"s3cr-3t%40{HOST}", "..\\b")),
    **{text: text for text in (
        "^1.2.3", "1.x || >=2 <3", "*", "", "latest", "npm:@acme/b@4", "workspace:^", "catalog:react18", "file:../b",
        "github:a/b#semver:^5", f"git+ssh://git@{HOST}/a/b.git#v1", "patch:b@npm%3A4.1.0#~/.yarn/b.patch",
        f"https://{HOST}/@acme/b/-/b-4.1.0.tgz")},
}


def _manifests(folder):
    folder.mkdir()
    (folder / "package.json").write_text(json.dumps({
        "name": "app", "version": "1.0.0", "dependencies": {f"lib-{n}": text for n, text in enumerate(VERSIONS)},
        "devDependencies": {"dev": LOGIN}}), encoding="utf-8")
    (folder / "php").mkdir()
    (folder / "php" / "composer.json").write_text(json.dumps({"require": {"a/b": LOGIN, "c/d": "^1.2@dev"}}), encoding="utf-8")
    return folder


def test_a_scan_prints_no_login_and_every_other_version_as_it_stands(tmp_path):
    folder = _manifests(tmp_path / "app")
    ran = _run("skf-scan-manifests.py", "scan", folder, "--include-dev")
    npm, php = (each["deps"] for each in json.loads(ran.stdout)["manifests"])
    assert ran.returncode == 0 and "cr-3t" not in ran.stdout and TOKEN not in ran.stdout, ran.stderr
    assert [dep["version"] for dep in npm] == [*VERSIONS.values(), CLEAN]
    assert php == [{"name": "a/b", "version": CLEAN}, {"name": "c/d", "version": "^1.2@dev"}]
    # The reader of the versions still gets the texts of the files, and the printed form changes nothing in a stack.
    scan, form = load("skf-scan-manifests"), load("skf-render-stack-metadata")._version_form
    assert [dep["version"] for dep in scan.scan(folder)["manifests"][0]["deps"]] == list(VERSIONS)
    assert all(form(now, "lib") == form(was, "lib") for was, now in VERSIONS.items() if now is not None)
    assert all(form(was, "lib") is None for was, now in VERSIONS.items() if now is None)
    assert "cr-3t" not in _run("skf-scan-manifests.py", "scan", folder, "--format", "markdown").stdout


@pytest.mark.parametrize("text, version", [
    ("github:user:s3cr-3t@a/lib#v1.2.0", "1.2.0"), ("file:/srv/lib-4.1.0.tgz", "4.1.0"),  # 1.0.0 up to 14.6.2
    (f"git+https://user:s3cr-3t@{HOST}/a/lib.git#v1.2.0", "1.0.0"), ("file:../lib-4.1.0.tgz", "1.0.0"), ("^1.2.3", "1.2.3")])
def test_a_stack_takes_its_own_version_from_the_text_the_scan_prints(text, version, tmp_path):
    (tmp_path / "package.json").write_text(json.dumps({"dependencies": {"lib": text}}), encoding="utf-8")
    [lib] = json.loads(_run("skf-scan-manifests.py", "scan", tmp_path).stdout)["manifests"][0]["deps"]
    bundle = {"mode": "code", "per_library_extractions": [{"library": "lib", "file_count": 1, "version": lib["version"]}]}
    (tmp_path / "bundle.json").write_text(json.dumps(bundle), encoding="utf-8")
    ran = _run("skf-skill-inventory.py", "version", "primary", "--bundle", tmp_path / "bundle.json")
    assert json.loads(ran.stdout)["version"] == version, ran.stderr


@pytest.mark.parametrize("text", ["github:user:s3cr-3t@a/acme-ui#v1.2.0", "file:/srv/acme-ui-1.2.0.tgz"])
def test_a_stack_can_take_the_version_of_another_library_on_a_tie(text, tmp_path):
    """Up to 14.6.2 the text named no version, so the other library, imported as often, gave the stack its version."""
    (tmp_path / "package.json").write_text(json.dumps({"dependencies": {"acme-ui": text, "react": "^18.2.0"}}), encoding="utf-8")
    deps = json.loads(_run("skf-scan-manifests.py", "scan", tmp_path).stdout)["manifests"][0]["deps"]
    for react, version in ((7, "1.2.0"), (8, "18.2.0")):
        counts = {"acme-ui": 7, "react": react}
        bundle = {"mode": "code", "per_library_extractions": [
            {"library": dep["name"], "file_count": counts[dep["name"]], "version": dep["version"]} for dep in deps]}
        (tmp_path / "bundle.json").write_text(json.dumps(bundle), encoding="utf-8")
        ran = _run("skf-skill-inventory.py", "version", "primary", "--bundle", tmp_path / "bundle.json")
        assert json.loads(ran.stdout)["version"] == version, ran.stderr


def test_a_scan_goes_on_without_the_rules_of_versions(tmp_path):
    scripts = shutil.copytree(SCRIPTS, tmp_path / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
    (scripts / "skf-library-versions.py").unlink()
    ran = subprocess.run([sys.executable, str(scripts / "skf-scan-manifests.py"), "scan", str(_manifests(tmp_path / "app"))],
                         text=True, encoding="utf-8", capture_output=True)
    printed = [dep["version"] for dep in json.loads(ran.stdout)["manifests"][0]["deps"]]
    assert printed == [None if re.search(r"[:/@?%\\]", text) else text for text in VERSIONS]


@pytest.mark.parametrize("text, said", [
    (f"name: a\nsource_repo: {LOGIN}: x\n", "mapping values are not allowed here at line 2"),
    (f"name: a\n\nsource_repo: [{LOGIN}\nname: b\n",
     "while parsing a flow sequence at line 3, expected ',' or ']', but got ':' at line 4"),
    (f'source_repo: "{LOGIN}\n', "while scanning a quoted scalar at line 1, found unexpected end of stream at line 2"),
    (f"source_repo: {LOGIN}\n---\na: 1\n", "a skill brief is a single document; this text holds 2"),
    (f"source_repo: {LOGIN}\x07\n", "special characters are not allowed at line 1"),
    (f"a: 1\rb: 2\r\nc:\n  {LOGIN}\x07\n", "special characters are not allowed at line 4"),
    # PyYAML writes the first of the two quotes as `\\'` between its own, and prints the rest of the tag behind it.
    (f"a: 1\nsource_repo: !https://user:s3%27x%22s3cr-3t@{HOST}/a x\n", "could not determine a constructor for the tag at line 2")])
def test_a_brief_that_is_not_yaml_is_named_by_its_lines_alone(text, said, tmp_path):
    brief = tmp_path / "skill-brief.yaml"
    brief.write_bytes(text.encode("utf-8"))
    for command in ("resolve", "keep-login"):
        ran = _run("skf-source-tree.py", command, "--brief", brief)
        shown = json.loads(ran.stderr.splitlines()[0])["message"]
        assert shown.startswith(f"ValueError: cannot read {brief.as_posix()}: it is not valid YAML: ") and shown.endswith(said)
        assert "cr-3t" not in ran.stdout + ran.stderr and HOST not in ran.stdout + ran.stderr


# --- the texts an agent follows ---


STEPS = SCRIPTS.parents[1]


def _lines(name, *words):
    """The lines of a step's text that hold each of `words`."""
    return [line for line in (STEPS / name).read_text(encoding="utf-8").splitlines() if all(word in line for word in words)]


def test_analyze_source_gives_git_the_typed_address_and_every_file_the_clean_one():
    """test_skf_address_login_git.py runs the commands."""
    folder = "skf-analyze-source/references"
    [rule] = _lines(f"{folder}/init.md", "**An address in the report.**")
    assert "take the `source_repo` that `uv run {skillInventoryHelper} derive-name --target '<the entry as typed>'` prints" in rule
    assert "when that call exits 1, the entry stays as it is" in rule and "take it as the user typed it" in rule
    # A report of an older release holds an entry as typed.
    assert _lines(f"{folder}/init.md", "3. **Unfinished:**", "compare both in the form a report takes")
    assert _lines(f"{folder}/init.md", "**The inputs match:**", "`analyze-source-units-{project_name}.json` beside it")
    assert _lines(f"{folder}/scan-root.md", "derive-name and git take the entry as the user typed it",
                  "`source_repo` that derive-name printed")
    assert _lines(f"{folder}/step-auto-scope.md", "Store `{kind}` and `{clone_url}` as printed.",
                  "`{project_path}` is the `source_repo`")
    assert _lines(f"{folder}/auto-docs-only.md", "in a command as the user typed it", "`source_repo` §0's `derive-name` printed")
    assert _lines(f"{folder}/init.md", "every key must be an entry of `project_paths[]`, with or without its login")
    assert _lines(f"{folder}/step-auto-scope.md", "`{project_path}`, here the one entry as the user typed it, with its login")
    assert _lines(f"{folder}/scan-root.md", "the first line it printed on stderr, written without what stands before the `@`")


def test_analyze_source_says_that_create_skill_reads_no_page_behind_a_login():
    """The page answered the login as typed; the brief holds none, and Create Skill takes its pages from there."""
    [line] = _lines("skf-analyze-source/references/auto-docs-only.md", "**2xx/3xx** response")
    assert "has a login before its host and the printed `source_repo` has none, record a warning" in line
    [warning] = re.findall("`(docs_login: [^`]*)`", line)
    assert "exit code 3 unless the page opens without one" in warning and "{" not in warning


def test_analyze_source_hands_over_the_login_after_its_last_brief():
    folder = STEPS / "skf-analyze-source" / "references"
    for name, end in (("generate-briefs", "**IF user modifies (M):**"), ("step-auto-scope", "### 9. End the Run")):
        text = (folder / f"{name}.md").read_text(encoding="utf-8")
        assert text.index('write --target "{forge_data_folder}/') < text.index("read **Keep the Login** in") < text.index(end), name
    assert _lines("skf-analyze-source/references/step-auto-scope.md", "when `{kind}` is `remote`, read **Keep the Login**")
    scan_root = "skf-analyze-source/references/scan-root.md"
    assert _lines(scan_root, "Show the user the `warnings` it prints, and go on whatever it prints")
    assert _lines(scan_root, "runs it once, with `clone-1` in place of `source-{i}`")
    assert [path.name for path in sorted(folder.glob("*.md")) if "Keep the Login" in path.read_text(encoding="utf-8")] == [
        "generate-briefs.md", "scan-root.md", "step-auto-scope.md"]


def test_a_ratified_brief_gives_its_login_to_the_clone_before_it_loses_it():
    keep = 'keep-login --brief "{%s}" --timeout'
    for name, brief, write in (("write-brief", "ratify_source_path", "**Ratify run (`ratify_mode: true`):**"),
                               ("step-auto-brief", "brief_path", "{writeSkillBriefHelper} write ")):
        text = (STEPS / f"skf-brief-skill/references/{name}.md").read_text(encoding="utf-8")
        assert text.count(keep % brief) == 1 and text.index(keep % brief) < text.index(write), name


def test_create_skill_fetches_a_page_with_its_login_and_shows_and_cites_it_without():
    fetch = "skf-create-skill/references/fetch-docs.md"
    [rule] = _lines(fetch, "Each entry gives its address twice")
    assert "`{url}` is its `url`, which every fetch and every command below takes" in rule
    assert "`{cite_url}` its `cite_url`, the same address without the login, which you show, log and cite" in rule
    assert "fetch it as printed, but show, log and cite it without what stands between its `://` and the `@`" in rule
    text = (STEPS / fetch).read_text(encoding="utf-8")
    assert "[EXT:{url}]" not in text and "Failed to fetch {url}" not in text and "- {label}: {url}" not in text
    assert text.count("[EXT:{cite_url}]") == 6 and "Fetch the content at `{url}`" in text
    assert _lines(fetch, "`{url, label, pages}`: `url` is its `{cite_url}`")
    assert _lines(fetch, "Failed: {each `{cite_url}` with its reason}")
    assert _lines(fetch, "Store the markdown content with `{cite_url}` as provenance source")
    assert _lines(fetch, "cite it `[EXT:{llms-url}]` without its login (§1)")
    assert _lines(fetch, "Cite each one `[EXT:{subpage-url}]` without its login (§1).")
    [pages] = _lines("skf-create-skill/references/step-doc-sources.md", "every `doc_urls[].cite_url` step 3c §1's helper printed")
    assert "followed by the address of each subpage that step 3c (fetch-docs) fetched, as its `[EXT:...]` citation" in pages
    assert "gives it: without a login." in pages
