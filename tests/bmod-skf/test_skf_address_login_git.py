"""Which login git reads a private repository with, asked of a real server that wants one.

git is asked at the address as given. Only when the server then asks for a login, refuses the one it got or shows that
account no repository, come the address without its login (the user's credential helper answers that) and the one Skill
Forge's clone was made with. The comment beside a row says what 14.6.1 did, whose files still held the login.
"""
import base64
import gzip
import http.server
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import types
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "skills" / "bmod-skf" / "scripts"
# A credential helper of git before 2.42: told that a login was refused, it forgets every one of that user name.
HELPER = """import sys
from pathlib import Path
store, log = Path(sys.argv[1]), Path(sys.argv[2])
asked = dict(line.rstrip("\\n").split("=", 1) for line in sys.stdin if "=" in line)
with log.open("a", encoding="utf-8") as out:
    out.write(f"{sys.argv[3]} {asked.get('username')} {asked.get('password')}\\n")
logins = [line.split(":") for line in store.read_text(encoding="utf-8").split()]
mine = [login for login in logins if asked.get("username") in (None, login[0])]
if sys.argv[3] == "get" and mine:
    sys.stdout.buffer.write(f"username={mine[0][0]}\\npassword={mine[0][1]}\\n".encode())
elif sys.argv[3] == "erase":
    store.write_text("\\n".join(":".join(login) for login in logins if login not in mine), encoding="utf-8")
elif sys.argv[3] == "store":
    store.write_text(f"{asked['username']}:{asked['password']}\\n" + store.read_text(encoding="utf-8"), encoding="utf-8")
"""


class Server(http.server.ThreadingHTTPServer):
    """`git upload-pack` behind a login. `seen` holds the login of each request, None for one without."""
    daemon_threads = True

    def __init__(self, folder):
        self.folder, self.logins, self.seen, self.paths, self.silent = folder, {"alice": "s3cr-3t"}, [], [], False
        self.codes = {}  # {user: what the server answers that account, though its password is right}
        self.over = threading.Event()
        super().__init__(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def url(self, login="", path="acme/widgets.git"):
        return f"http://{login and login + '@'}127.0.0.1:{self.server_port}/{path}"

    def asked(self):
        """The logins of the requests since the last call."""
        seen, self.seen = self.seen, []
        return seen

    def handle_error(self, request, client_address):  # git that was stopped hangs up
        pass


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def do_GET(self):
        self._answer(b"001e# service=git-upload-pack\n0000", "--advertise-refs", "advertisement")

    def do_POST(self):
        self._answer(b"", None, "result")

    def _answer(self, front, option, kind):
        server, given = self.server, self.headers.get("Authorization")
        login = base64.b64decode(given.split()[1]).decode() if given else None
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        server.seen.append(login)
        server.paths.append(self.path)
        if server.silent:
            server.over.wait()
            return
        if server.logins and (not login or server.logins.get(login.split(":")[0]) != login.split(":", 1)[1]):
            self._send(401, b"", ("WWW-Authenticate", 'Basic realm="x"'))
            return
        if login and login.split(":")[0] in server.codes:
            self._send(server.codes[login.split(":")[0]], b"", ("X-Hidden", "1"))
            return
        repository = server.folder / self.path.partition("?")[0].strip("/").removesuffix("/info/refs").removesuffix(
            "/git-upload-pack").strip("/").removesuffix(".git")
        if self.headers.get("Content-Encoding") == "gzip":
            body = gzip.decompress(body)
        ran = subprocess.run(["git", "upload-pack", "--stateless-rpc", *([option] if option else []), f"{repository}.git"],
                             input=body, capture_output=True,
                             env={**os.environ, "GIT_PROTOCOL": self.headers.get("Git-Protocol") or ""})
        self._send(200 if ran.returncode == 0 else 404, front + ran.stdout,
                   ("Content-Type", f"application/x-git-upload-pack-{kind}"))

    def _send(self, code, body, header):
        self.send_response(code)
        self.send_header(*header)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def git(folder, *args):
    return subprocess.run(["git", "-C", str(folder), "-c", "user.name=a", "-c", "user.email=a@example.test", *args],
                          check=True, capture_output=True, text=True).stdout.strip()


class Machine:
    """One user's machine: a workspace, a git configuration of its own and, when asked for, a credential helper."""

    def __init__(self, folder, server):
        self.folder, self.server, self.work = folder, server, folder / "work"
        self.clone = folder / "ws" / "repos" / "127.0.0.1" / "acme" / "widgets"
        self.work.mkdir()
        git(self.work, "init", "-q", "-b", "main", ".")
        (self.work / "a.txt").write_text("a", encoding="utf-8")
        self.commit("v1.0.0")

    def commit(self, tag):
        git(self.work, "add", ".")
        git(self.work, "commit", "-q", "--allow-empty", "-m", tag)
        git(self.work, "tag", tag)
        bare = self.server.folder / "acme" / "widgets.git"
        if not bare.exists():
            git(self.folder, "clone", "-q", "--bare", str(self.work), str(bare))
            git(bare, "config", "uploadpack.allowAnySHA1InWant", "true")
        git(self.work, "push", "-q", str(bare), "main", "--tags")
        return git(self.work, "rev-parse", "HEAD")

    def helper(self, *logins):
        """Give git a helper that holds `logins`; returns its store and its log."""
        store, log, script = (self.folder / name for name in ("logins", "asked", "helper.py"))
        store.write_text("\n".join(logins), encoding="utf-8")
        log.write_text("", encoding="utf-8")
        script.write_text(HELPER, encoding="utf-8")
        command = " ".join(f"'{Path(part).as_posix()}'" for part in (sys.executable, script, store, log))
        for how, helper in (("--replace-all", ""), ("--add", f"!{command}")):  # the empty one drops a system's helper
            git(self.folder, "config", "--file", str(self.folder / "gitconfig"), how, "credential.helper", helper)
        return store, log

    def run(self, *args):
        ran = subprocess.run([sys.executable, str(SCRIPTS / "skf-source-tree.py"), *map(str, args)], text=True,
                             capture_output=True, cwd=self.folder, encoding="utf-8")
        assert ran.stdout, ran.stderr
        return json.loads(ran.stdout)

    def create(self, address, *args, **brief):
        """What Create Skill, Analyze Source and Brief Skill run."""
        path = self.folder / "brief.json"
        path.write_text(json.dumps({"source_repo": address, **brief}), encoding="utf-8")
        return self.run("resolve", "--brief", path, "--update-clone", *args)

    def _metadata(self, address, commit, ref):
        path = self.folder / "metadata.json"
        path.write_text(json.dumps({"source_repo": address, "source_ref": ref, "source_commit": commit}), encoding="utf-8")
        return path

    def update(self, address, commit, *args, ref="main"):
        """What Update Skill runs: `open`, and `advance` once the skill is written."""
        path = self._metadata(address, commit, ref)
        opened = self.run("open", "--metadata", path, "--source-root", self.clone, *args)
        if opened["status"] != "ready":
            return opened, None
        return opened, self.run("advance", "--clone", opened["clone"], "--metadata", path, "--target", opened["target_commit"],
                                "--target-ref", opened["target_ref"], "--tree", opened["tree"], "--drift-helper",
                                SCRIPTS / "skf-check-workspace-drift.py")

    def check(self, address, commit):
        """What the scheduled check asks: the answer, or why it failed."""
        spec = importlib.util.spec_from_file_location("sentinel_login", SCRIPTS / "skf-drift-sentinel.py")
        sentinel = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = sentinel
        spec.loader.exec_module(sentinel)
        folder = self.folder / f"check-{len(list(self.folder.iterdir()))}"
        folder.mkdir()
        run = types.SimpleNamespace(trees=sentinel._sibling("skf-source-tree.py"), folder=folder, go_on=lambda: None)
        try:
            return sentinel._ask({"repo": address, "ref": "main", "commit": commit}, run)["status"]
        except sentinel._CheckFailed as failed:
            return str(failed)

    def origin(self, address=None):
        if address:
            git(self.clone, "config", "remote.origin.url", address)
        return git(self.clone, "config", "--get", "remote.origin.url")


@pytest.fixture
def server(tmp_path, monkeypatch):
    for name in [name for name in os.environ
                 if name.startswith("GIT_") or name.lower().endswith("_proxy") or name == "SSH_ASKPASS"]:
        monkeypatch.delenv(name)
    (tmp_path / "gitconfig").write_text("", encoding="utf-8")
    for name, value in {"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": str(tmp_path / "gitconfig"),
                        "GIT_TERMINAL_PROMPT": "0", "SKF_WORKSPACE": str(tmp_path / "ws")}.items():
        monkeypatch.setenv(name, value)
    (tmp_path / "served").mkdir()
    server = Server(tmp_path / "served")
    yield server
    server.over.set()
    server.shutdown()
    server.server_close()


@pytest.fixture
def machine(tmp_path, server):
    return Machine(tmp_path, server)


def _reads(machine, address, commit):
    """How each workflow ends on `address`, in the order Create, Update, Update --target-ref, the scheduled check."""
    created = machine.create(address)
    return [created["status"], machine.update(address, commit)[0]["status"],
            machine.update(address, commit, "--target-ref", "v1.0.0")[0]["status"], machine.check(address, commit)]


READ = ["ready", "ready", "ready", "unchanged"]


def test_a_login_in_a_file_is_still_used(machine, server):  # 14.6.1: the same
    head = git(machine.work, "rev-parse", "HEAD")
    assert machine.update(server.url("alice:s3cr-3t"), head)[0]["status"] == "ready"  # with no clone yet
    assert _reads(machine, server.url("alice:s3cr-3t"), head) == READ
    assert machine.origin() == server.url("alice:s3cr-3t")
    records = list((machine.folder / "ws" / "trees").glob("*/run.json"))
    assert records and not [path for path in records if "alice" in path.read_text(encoding="utf-8")]


def test_a_run_after_the_address_was_typed_reads_through_the_clone(machine, server):  # 14.6.1: read with the file's login
    assert machine.create(server.url("alice:s3cr-3t"))["clone_created"]
    assert _reads(machine, server.url(), git(machine.work, "rev-parse", "HEAD")) == READ


def test_a_helper_that_has_the_login_is_enough(machine, server):  # 14.6.1: the same
    store, _log = machine.helper("alice:s3cr-3t")
    assert _reads(machine, server.url(), git(machine.work, "rev-parse", "HEAD")) == READ
    assert machine.origin() == server.url() and set(store.read_text(encoding="utf-8").split()) == {"alice:s3cr-3t"}


def test_without_any_login_the_run_says_what_to_do(machine, server):  # 14.6.1: read with the file's login
    head = git(machine.work, "rev-parse", "HEAD")
    created, (opened, _none) = machine.create(server.url()), machine.update(server.url(), head)
    for message in (created["message"], opened["message"], machine.check(server.url(), head)):
        assert "asks for a login: the repository is private, or there is none at this address" in message
        assert f"until `git ls-remote {server.url()}` works" in message
    assert created["reason"] == opened["reason"] == "upstream-unreachable"


def test_a_commit_that_cannot_be_fetched_says_why(machine, server):
    """An audit reads the commit a skill records, not a ref: its message said only that it could not be fetched."""
    head = git(machine.work, "rev-parse", "HEAD")

    def read(address, commit):
        out = machine.run("resolve", "--metadata", machine._metadata(address, commit, "main"), "--target-ref", commit)
        assert (out["status"], out["reason"], out["tree"]) == ("unavailable", "fetch-failed", None), out
        front = f"Could not fetch {commit} from {server.url()}: the commit could not be fetched: "
        assert out["message"].startswith((front + "fatal: ", front + "error: ")), out["message"]
        return out["message"]

    said = read(server.url(), head)
    assert "The server asks for a login" in said and "`gh auth setup-git`" in said
    said = read(server.url("alice:wr0ng"), head)
    assert "The server did not take the login in the address" in said and "wr0ng" not in said and "alice" not in said
    server.logins = {}
    assert "login" not in read(server.url(), "d" * 40), "the repository is read, and does not hold that commit"
    assert not list((machine.folder / "ws" / "trees").glob("*")), "a tree that was not filled is removed"


@pytest.mark.parametrize("held", ["file", "clone"])
def test_a_renewed_password_in_the_helper_is_found(held, machine, server):
    """14.6.1: an old password in the file ended every run. The helper keeps the new one, whatever is refused."""
    head = git(machine.work, "rev-parse", "HEAD")
    server.logins["alice"] = "old"
    machine.create(server.url("alice:old"))
    server.logins["alice"] = "new"
    store, log = machine.helper("alice:new")
    server.asked()
    address = server.url("alice:old") if held == "file" else server.url()
    assert _reads(machine, address, head) == READ
    assert set(store.read_text(encoding="utf-8").split()) == {"alice:new"} and "erase" not in log.read_text(encoding="utf-8")
    if held == "clone":
        assert "alice:old" not in server.asked()  # nobody asked the clone


def test_a_refused_login_with_no_other_is_named(machine, server):
    server.logins["alice"] = "s3cr-3t"
    machine.create(server.url("alice:s3cr-3t"))
    machine.origin(server.url("alice:s3cr-3t", "acme/widgets"))
    server.logins["alice"] = "new"
    server.asked()
    message = machine.create(server.url("alice:s3cr-3t"))["message"]
    assert server.asked().count("alice:s3cr-3t") == 1  # the clone holds the same one: it is not asked for again
    assert "did not take the login in the address" in message and "s3cr-3t" not in message
    assert f"git ls-remote {server.url()}`" in message


def test_the_clones_login_is_not_the_users(machine, server):  # 14.6.1: read with the login of the file, and stored that
    head = git(machine.work, "rev-parse", "HEAD")
    machine.create(server.url("alice:s3cr-3t"))
    server.logins["carol"] = "hers"
    store, log = machine.helper("carol:hers")
    server.asked()
    assert _reads(machine, server.url(), head) == READ
    assert machine.create(server.url("carol:old"))["status"] == "ready"
    assert {login for login in server.asked() if login} == {"carol:old", "carol:hers"}  # the user's own account comes first
    server.logins.pop("carol")
    store.write_text("bob:none", encoding="utf-8")
    log.write_text("", encoding="utf-8")
    machine.commit("v2.0.0")
    assert machine.create(server.url())["status"] == "ready"
    assert "alice" not in store.read_text(encoding="utf-8")
    assert log.read_text(encoding="utf-8").count("get ") == 1  # the address that worked serves the rest of the run


def test_a_login_that_was_typed_and_works_is_stored_as_git_does(machine, server):  # 14.6.1: the same
    store, _log = machine.helper()
    machine.create(server.url("alice:s3cr-3t"))
    assert "alice:s3cr-3t" in store.read_text(encoding="utf-8")


def test_a_public_repository_is_read_as_before(machine, server):
    """No request more than 14.6.1 made, and none that names a login."""
    server.logins.clear()
    machine.create(server.url())
    machine.origin(server.url("alice:old"))
    server.asked()
    assert machine.create(server.url())["status"] == "ready"
    assert server.asked() == [None] * 2  # one for the ref, one for the commit


def test_a_commit_the_clone_holds_is_read_without_a_request(machine, server):  # 14.6.1: the same
    head = git(machine.work, "rev-parse", "HEAD")
    machine.create(server.url("alice:s3cr-3t"))
    server.silent = True
    server.asked()
    assert machine.create(server.url(), "--timeout", "40", target_ref=head)["status"] == "ready"
    assert server.asked() == []


def test_a_server_that_does_not_answer_is_asked_once(machine, server):
    machine.create(server.url("alice:s3cr-3t"))
    server.silent = True
    server.asked()
    assert machine.create(server.url(), "--timeout", "25")["reason"] == "timed-out"  # 10 s for git
    assert len(server.asked()) == 1


# --- what Skill Forge's clone keeps ---


NOT_KEPT = "did not take the login of its address"


@pytest.mark.parametrize("code", [404, 403])
@pytest.mark.parametrize("given", ["bob:s3cr-3t", ""])
def test_an_account_that_sees_no_repository_gives_way(code, given, machine, server):
    """14.6.1: Create ended on `not found`. A host does not say that the account is the wrong one."""
    head = git(machine.work, "rev-parse", "HEAD")
    machine.create(server.url("alice:s3cr-3t"))
    server.logins["bob"], server.codes["bob"] = "s3cr-3t", code
    if not given:
        machine.helper("bob:s3cr-3t")
    assert _reads(machine, server.url(given), head) == READ
    assert machine.origin() == server.url("alice:s3cr-3t")


@pytest.mark.parametrize("code, said", [(404, "not found"), (403, "error: 403")])
def test_a_repository_nobody_may_see_is_answered_as_before(code, said, machine, server):
    """No request more than git makes, and the first error when another address has no better answer."""
    head = git(machine.work, "rev-parse", "HEAD")
    server.codes["alice"] = code
    subprocess.run(["git", "ls-remote", server.url("alice:s3cr-3t")], capture_output=True)
    one = len(server.asked())
    machine.helper("alice:s3cr-3t")
    failed = machine.create(server.url())
    assert (failed["reason"], len(server.asked())) == ("upstream-unreachable", one)
    machine.helper()
    for message in (failed["message"], machine.create(server.url("alice:s3cr-3t"))["message"],
                    machine.check(server.url("alice:s3cr-3t"), head)):
        assert said in message and "credential helper" not in message and "s3cr-3t" not in message


def _ssh(machine, server, said):
    """An `insteadOf` that sends the clean address to ssh, and an ssh that refuses with `said` and notes each call: `x`,
    or `s` when it can start no program that asks the user."""
    config, script, log = machine.folder / "gitconfig", machine.folder / "ssh.py", machine.folder / "ssh-calls"
    log.write_text("", encoding="utf-8")
    script.write_text(f"import os, sys\nopen({str(log)!r}, 'a').write('x' if os.environ.get('SSH_ASKPASS') else 's')\n"
                      f"sys.exit({said!r})\n", encoding="utf-8")
    command = " ".join(f"'{Path(part).as_posix()}'" for part in (sys.executable, script))
    for name, value in (("core.sshCommand", command), ("ssh.variant", "simple"),
                        ("url.ssh://git@127.0.0.1/.insteadOf", server.url(path=""))):
        git(machine.folder, "config", "--file", str(config), name, value)
    return log


@pytest.mark.parametrize("said", ["git@127.0.0.1: Permission denied (publickey).", "ERROR: Repository not found."])
def test_a_clean_address_that_goes_to_ssh_gives_way_too(said, machine, server, monkeypatch):
    """14.6.1: read with the file's login, which an `insteadOf` for the clean address does not match."""
    head = git(machine.work, "rev-parse", "HEAD")
    machine.create(server.url("alice:s3cr-3t"))
    log = _ssh(machine, server, said)
    monkeypatch.setenv("SSH_ASKPASS", "ask-the-user")
    assert machine.create(server.url())["status"] == machine.update(server.url(), head)[0]["status"] == "ready"
    assert set(log.read_text(encoding="utf-8")) == {"s"}  # the scheduled check has its own rule, for each of its calls
    assert machine.check(server.url(), head) == "unchanged"
    machine.origin(server.url())
    log.write_text("", encoding="utf-8")
    failed = machine.create(server.url())  # with no other address: one call, and git's message as it is
    assert failed["message"] == (f"Could not reach {server.url()} (fatal: Could not read from remote repository.), "
                                 "so HEAD could not be read")
    assert (failed["reason"], log.read_text(encoding="utf-8")) == ("upstream-unreachable", "x")


def test_a_refusal_of_ssh_is_one():
    trees = _trees()
    for said in ("git@h.test: Permission denied (publickey,password).", "ERROR: Repository not found.",
                 "fatal: Could not read from remote repository."):
        assert trees.another_login_may_read(said), said
    for said in ("fatal: detected dubious ownership", "error: could not lock config file: Permission denied", "timeout"):
        assert not trees.another_login_may_read(said), said


def _trees():
    spec = importlib.util.spec_from_file_location("trees_login", SCRIPTS / "skf-source-tree.py")
    trees = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(trees)
    return trees


def _asking(machine, monkeypatch, name, seconds):
    """A program that git starts to ask the user for a password: it notes each call and answers after `seconds`."""
    script, log = machine.folder / "ask.py", machine.folder / "ask-calls"
    log.write_text("", encoding="utf-8")
    script.write_text(f"#!{sys.executable}\nimport sys, time\nopen({str(log)!r}, 'a').write('x')\ntime.sleep({seconds})\n"
                      "print('alice' if sys.argv[1].startswith('Username') else 's3cr-3t')\n", encoding="utf-8")
    script.chmod(0o755)
    if name == "core.askPass":
        git(machine.folder, "config", "--file", str(machine.folder / "gitconfig"), name, str(script))
    else:
        monkeypatch.setenv(name, str(script))
    return log


@pytest.mark.skipif(os.name == "nt", reason="git for Windows starts no Python script as this program")
@pytest.mark.parametrize("name", ["GIT_ASKPASS", "SSH_ASKPASS", "core.askPass"])
def test_nobody_is_asked_while_another_address_is_left(name, machine, server, monkeypatch):
    """14.6.1: the login of the file was enough. A terminal of VS Code sets GIT_ASKPASS, which waits for an answer."""
    head = git(machine.work, "rev-parse", "HEAD")
    machine.create(server.url("alice:s3cr-3t"))
    log = _asking(machine, monkeypatch, name, 0)
    assert machine.create(server.url())["status"] == machine.update(server.url(), head)[0]["status"] == "ready"
    assert not log.read_text(encoding="utf-8")  # and the scheduled check starts none at all
    machine.origin(server.url())
    assert machine.create(server.url())["status"] == "ready" and log.read_text(encoding="utf-8")  # the last one: as 14.6.1


@pytest.mark.parametrize("run", ["create", "update"])
def test_a_refusal_is_said_when_the_next_address_ends_in_the_time_limit(run, machine, server):
    """14.6.1: `Authentication failed` at once. The address without its login asks a helper that does not answer."""
    head = git(machine.work, "rev-parse", "HEAD")
    machine.create(server.url("alice:s3cr-3t"))
    machine.origin(server.url())
    _, log = machine.helper()
    script = machine.folder / "helper.py"
    script.write_text(script.read_text(encoding="utf-8") + "import time\ntime.sleep(60)\n", encoding="utf-8")
    old, limit = server.url("alice:old"), ("--timeout", "25")
    failed = machine.create(old, *limit) if run == "create" else machine.update(old, head, *limit, "--target-ref", "main")[0]
    assert failed["reason"] == "upstream-unreachable" and "Authentication failed" in failed["message"], failed
    assert "did not take the login in the address" in failed["message"] and log.read_text(encoding="utf-8")


@pytest.mark.parametrize("held", ["alice:s3cr-3t", "alice:old"])
def test_the_upstream_check_of_an_audit_tells_the_helper_nothing(held, machine, server):
    """14.6.1: git stored the password of the clone in the user's helper, or had it forget the user's new one."""
    head = git(machine.work, "rev-parse", "HEAD")
    machine.create(server.url("alice:s3cr-3t"))
    machine.origin(server.url(held))
    store, log = machine.helper("alice:new")
    ran = subprocess.run([sys.executable, str(SCRIPTS / "skf-check-workspace-drift.py"), "upstream", "--source-root",
                          str(machine.clone), "--baseline-commit", head, "--baseline-ref", "main"],
                         capture_output=True, text=True, encoding="utf-8")
    assert json.loads(ran.stdout)["status"] == ("fetch-failed" if held == "alice:old" else "unchanged"), ran.stdout
    assert (store.read_text(encoding="utf-8"), log.read_text(encoding="utf-8")) == ("alice:new", "")
    machine.origin(server.url())
    server.logins["alice"] = "new"
    subprocess.run(ran.args, capture_output=True)
    assert "get None None" in log.read_text(encoding="utf-8")  # a clone without a login asks the helper, as in 14.6.1


def test_no_other_error_asks_at_another_address(machine, server, monkeypatch):
    """Nor does git's time limit: another login changes neither."""
    machine.create(server.url("alice:s3cr-3t"))
    server.logins["bob"], server.codes["bob"] = "s3cr-3t", 500
    server.asked()
    assert "error: 500" in machine.create(server.url("bob:s3cr-3t"))["message"]
    assert set(server.asked()) == {None, "bob:s3cr-3t"}
    trees = _trees()
    monkeypatch.setattr(trees, "LS_REMOTE_TIMEOUT_SEC", 10)
    server.silent = True
    assert trees.list_tags(trees.remote_of(server.url("bob:s3cr-3t")))[0] is None
    assert len(server.asked()) == 1


STEPS = SCRIPTS.parents[1]


def _step(file, start):
    """The line of a step that starts so."""
    [found] = re.findall(rf"(?m)^ *({re.escape(start)}.*)$", (STEPS / file).read_text(encoding="utf-8"))
    return found


@pytest.mark.skipif(os.name == "nt", reason="runs the steps' commands through a POSIX shell")
@pytest.mark.parametrize("step, copy, clone, brief", [
    ("scan-root", "source-1", 'rm -rf "{run_dir}/source-{i}" && git clone --quiet --depth', "generate-briefs"),
    ("step-auto-scope", "clone-1", "git clone --filter", "step-auto-scope")])
def test_a_typed_login_reads_the_source_and_then_serves_create_skill(step, copy, clone, brief, machine, server, tmp_path):
    """The commands of Analyze Source as they stand: git takes the address as typed, every file the clean one."""
    typed, head = server.url("alice:s3cr-3t"), git(machine.work, "rev-parse", "HEAD")
    run, helpers = tmp_path / "project" / "run", {
        "sourceTreeHelper": "source-tree", "skillInventoryHelper": "skill-inventory",
        "writeSkillBriefHelper": "write-skill-brief", "emitEnvelopeHelper": "emit-result-envelope"}
    run.mkdir(parents=True)
    values = {"run_dir": run, "tree_timeout": 60, "i": 1, "project_path": typed, "ref_flag": "", "pinned_branch_flag": "",
              "forge_data_folder": run.parent / "forge", "skill_name": "w", "unit-name": "w",
              **{name: SCRIPTS / f"skf-{script}.py" for name, script in helpers.items()}}

    def shell(file, start, copy=copy):
        line = _step(f"skf-analyze-source/references/{file}.md", start).replace("source-{i}", copy)
        line = re.sub(r"\{([\w-]+)\}", lambda name: str(values[name[1]]), line.replace("uv run", f"'{sys.executable}'"))
        ran = subprocess.run(["bash", "-c", line], capture_output=True, text=True, cwd=run.parent)
        assert ran.returncode == 0, ran.stderr
        return ran.stdout

    named = json.loads(shell(step, "uv run {skillInventoryHelper} derive-name --target '"))
    assert (named["clone_url"], named["source_repo"]) == (typed, server.url())
    values.update(clone_url=named["clone_url"], project_path=named["source_repo"])
    shell(step, clone)
    assert git(run / copy, "rev-parse", "HEAD") == head
    (run / "brief-w.json").write_text(json.dumps({
        "name": "w", "source_type": "source", "source_repo": values["project_path"], "language": "text",
        "description": "Use when a.", "forge_tier": "Quick", "created": "2026-01-02", "created_by": "a",
        "scope_type": "full-library", "scope_include": ["**"], "scope_exclude": [], "scope_notes": "a"}), encoding="utf-8")
    shell(brief, 'uv run {writeSkillBriefHelper} write --target "{forge_data_folder}/')
    assert machine.create(server.url())["status"] == "unavailable"
    shell("scan-root", 'git config --file "{run_dir}/source-{i}/.git/config"')
    kept = json.loads((run / "keep-login.json").read_text(encoding="utf-8"))
    assert kept == {"status": "kept", "source_repo": server.url(), "warnings": []}
    # A scan root that is no copy, in a project that is itself a clone: its own address is none of the run's.
    git(run.parent, "init", "-q", ".")
    git(run.parent, "remote", "add", "origin", server.url("eve:0ther"))
    shell("scan-root", 'git config --file "{run_dir}/source-{i}/.git/config"', "source-9")
    assert json.loads((run / "keep-login.json").read_text(encoding="utf-8"))["status"] == "no-login"
    shutil.rmtree(run)
    assert not [path for path in run.parent.rglob("*") if path.is_file() and b"s3cr-3t" in path.read_bytes()]
    assert _reads(machine, server.url(), head) == READ and machine.origin() == typed


COMMANDS = {  # those of 14.6.1 that read a source
    "auto-docs-only": [
        "curl -sI --max-time 5 '{url}'"],
    "scan-project": [
        'git -C "{scan_root}" -c core.quotePath=false ls-files --cached --others --exclude-standard > '
        '"{run_dir}/tree-{i}.txt"'],
    "scan-root": [
        "git -C '{project_path}' rev-parse --show-toplevel --show-prefix",
        '''rm -rf "{run_dir}/source-{i}" && git clone --quiet --branch='{ref}' '{the first line it printed}' '''
        '"{run_dir}/source-{i}"',
        '''rm -rf "{run_dir}/source-{i}" && git clone --quiet --depth 1 {ref_flag} '{clone_url}' "{run_dir}/source-{i}"'''],
    "step-auto-scope": [
        "uv run {validatePinsHelper} --repo-url='{clone_url}' --pin='{pin_value}'",
        "uv run {validatePinsHelper} --repo-url='{clone_url}'",
        '''git clone --filter=blob:none --no-checkout --depth 1 {pinned_branch_flag} '{clone_url}' "{run_dir}/clone-1"''',
        '''git -C "{run_dir}/clone-1" sparse-checkout set --no-cone '**/package.json' '**/Cargo.toml' '**/pyproject.toml' '''
        "'**/go.mod' '**/pom.xml' '**/build.gradle' '**/build.gradle.kts' '**/Package.swift' 'pnpm-workspace.yaml' "
        "'**/pnpm-workspace.yaml' 'lerna.json' 'rush.json' 'nx.json'",
        'git -C "{run_dir}/clone-1" checkout',
        'git -C "{scan_root}" -c core.quotePath=false ls-tree -r --name-only HEAD > "{run_dir}/tree.txt"',
        'git -C "{scan_root}" -c core.quotePath=false ls-files > "{run_dir}/tree.txt"']}


def test_analyze_source_reads_a_source_with_the_commands_of_14_6_1():
    folder = STEPS / "skf-analyze-source" / "references"
    found = {path.stem: [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if re.match(
        r' *(?:git |curl |rm -rf "\{run_dir\}/source|uv run \{validatePinsHelper\})', line) and "keep-login" not in line]
        for path in folder.glob("*.md")}
    assert {name: lines for name, lines in found.items() if lines} == COMMANDS


# --- keep-login ---


def _keep(machine, address, *args):
    ran = subprocess.run([sys.executable, str(SCRIPTS / "skf-source-tree.py"), "keep-login", *map(str, args)], text=True,
                         input=f"{address}\n", capture_output=True, cwd=machine.folder, encoding="utf-8")
    assert ran.returncode == 0 and "s3cr-3t" not in ran.stdout + ran.stderr, ran.stderr
    return json.loads(ran.stdout)


def _brief_of(machine, **fields):
    (machine.folder / "old.yaml").write_text(json.dumps({"name": "w", **fields}), encoding="utf-8")
    return "--brief", machine.folder / "old.yaml"


def test_a_login_is_kept_without_moving_the_clone(machine, server):
    typed, first = server.url("alice:s3cr-3t"), git(machine.work, "rev-parse", "HEAD")
    machine.create(typed)
    machine.origin(server.url())
    machine.commit("v2.0.0")
    server.asked(), server.paths.clear()
    assert _keep(machine, "", *_brief_of(machine, source_repo=typed)) == {
        "status": "kept", "source_repo": server.url(), "warnings": []}
    assert machine.origin() == typed and git(machine.clone, "rev-parse", "HEAD") == first
    assert set(server.paths) == {"/acme/widgets.git/info/refs?service=git-upload-pack", "/acme/widgets.git/git-upload-pack"}
    assert not (machine.clone / ".git" / "FETCH_HEAD").exists()


def test_a_missing_clone_is_made_or_nothing_is(machine, server):
    typed = server.url("alice:s3cr-3t")
    assert _keep(machine, typed)["status"] == "kept" and machine.origin() == typed
    assert _trees()._rmtree(machine.clone)  # git's files are read-only: Windows refuses to remove them otherwise
    blocked = machine.clone.parent
    shutil.rmtree(blocked)
    blocked.write_text("a file in its place", encoding="utf-8")
    kept = _keep(machine, typed)
    assert kept["status"] == "not-kept" and [NOT_KEPT in text for text in kept["warnings"]] == [True]
    assert blocked.is_file()


@pytest.mark.parametrize("login, code", [("alice:old", None), ("bob:s3cr-3t", 404), ("bob:s3cr-3t", 500)])
def test_a_login_the_server_refuses_is_said_once_and_changes_nothing(login, code, machine, server):
    store, log = machine.helper("alice:new")
    server.logins["bob"], server.codes["bob"] = "s3cr-3t", code
    kept = _keep(machine, server.url(login))
    assert (kept["status"], kept["source_repo"], len(kept["warnings"])) == ("not-kept", server.url(), 1)
    assert NOT_KEPT in kept["warnings"][0] and "fatal: " in kept["warnings"][0] and login not in json.dumps(kept)
    assert not (machine.folder / "ws").exists()
    assert (store.read_text(encoding="utf-8"), log.read_text(encoding="utf-8")) == ("alice:new", "")


@pytest.mark.parametrize("held", ["alice:old", "bob:s3cr-3t", "alice:s3cr-3t", ""])
def test_a_refused_login_is_said_whatever_the_clone_holds(held, machine, server):
    machine.create(server.url("alice:s3cr-3t"))
    machine.origin(server.url(held))
    kept = _keep(machine, server.url("alice:old"))
    assert (kept["status"], len(kept["warnings"]), machine.origin()) == ("not-kept", 1, server.url(held))
    assert NOT_KEPT in kept["warnings"][0] and "Authentication failed" in kept["warnings"][0]


def test_keep_login_gives_the_helper_no_password_of_a_brief(machine, server):
    """It can be a colleague's: git would store it before the user's own, and use it for the whole host."""
    store, log = machine.helper("carol:hers")
    typed = server.url("alice:s3cr-3t")
    for _ in ("makes the clone", "finds it"):
        assert _keep(machine, "", *_brief_of(machine, source_repo=typed))["status"] == "kept" and machine.origin() == typed
        assert (store.read_text(encoding="utf-8"), log.read_text(encoding="utf-8")) == ("carol:hers", "")
        machine.origin(server.url())


def test_a_brief_that_cannot_be_read_shows_no_login(machine):
    (machine.folder / "broken.yaml").write_text('source_repo: "https://alice:s3cr-3t@h.test/a/b\n', encoding="utf-8")
    for run in (["keep-login"], ["resolve", "--source-repo", "a/b"]):
        ran = subprocess.run([sys.executable, str(SCRIPTS / "skf-source-tree.py"), *run, "--brief", "broken.yaml"], text=True,
                             stdin=subprocess.DEVNULL, capture_output=True, cwd=machine.folder, encoding="utf-8")
        assert "s3cr-3t" not in ran.stdout + ran.stderr and "found unexpected end of stream at line 2" in ran.stderr, ran


@pytest.mark.skipif(os.name == "nt", reason="git for Windows starts no Python script as this program")
def test_keep_login_asks_nobody(machine, server, monkeypatch):
    log = _asking(machine, monkeypatch, "GIT_ASKPASS", 0)
    assert _keep(machine, server.url("alice"))["status"] == "not-kept" and not log.read_text(encoding="utf-8")
    machine.create(server.url("alice:s3cr-3t"))
    machine.origin(server.url("bob"))
    assert machine.create(server.url("alice:s3cr-3t"))["warnings"] == [] and not log.read_text(encoding="utf-8")
    assert machine.origin() == server.url("alice:s3cr-3t")


@pytest.mark.parametrize("address", ["", "./lib", "/srv/user:pw@h/x", "acme/widgets", "https://github.com/acme/widgets#readme",
                                     "git@h.test:a/b", "https://user:s3cr-3t@docs.h.test/"])
def test_what_is_no_login_of_a_repository_is_not_read(address, machine, server):
    kept = _keep(machine, address)  # none: `git config` printed nothing for a scan root that is no copy
    assert kept == {"status": "no-login", "source_repo": address.replace("user:s3cr-3t@", ""), "warnings": []}
    page = _keep(machine, "", *_brief_of(machine, source_repo=server.url("alice:s3cr-3t"), source_type="docs-only"))
    assert page == {"status": "no-login", "source_repo": server.url(), "warnings": []}
    assert not (machine.folder / "ws").exists() and not server.asked()


def test_a_key_behind_an_address_is_said_and_not_kept(machine, server):
    kept = _keep(machine, server.url() + "?token=s3cr-3t")
    assert (kept["status"], kept["source_repo"], len(kept["warnings"])) == ("no-login", server.url(), 1)
    assert "use a credential helper or the ssh address" in kept["warnings"][0] and not server.asked()


def test_keep_login_ends_well_whatever_happens(machine, server):
    kept = _keep(machine, "", "--brief", machine.folder / "none.yaml")
    assert kept["status"] == "not-kept" and "was not kept: ValueError" in kept["warnings"][0]
    kept = _keep(machine, server.url("alice:s3cr-3t"), "--timeout", "1")  # that leaves no time for a request
    assert kept["status"] == "not-kept" and "timeout" in kept["warnings"][0] and server.asked() == []
    server.silent = True
    kept = _keep(machine, server.url("alice:s3cr-3t"), "--timeout", "17")
    assert kept["status"] == "not-kept" and "timeout" in kept["warnings"][0]


@pytest.mark.skipif(os.name == "nt", reason="git for Windows starts no Python script as this program")
def test_the_first_address_is_asked_as_in_14_6_1_when_no_other_works(machine, server, monkeypatch):
    """14.6.1: `ready`, with the password that a program such as VS Code's asks for."""
    machine.create(server.url("alice:s3cr-3t"))
    machine.origin(server.url("alice:old"))
    log = _asking(machine, monkeypatch, "GIT_ASKPASS", 0)
    assert machine.create(server.url())["status"] == "ready" and log.read_text(encoding="utf-8")
    assert _reads(machine, server.url("alice"), git(machine.work, "rev-parse", "HEAD"))[:3] == READ[:3]
    server.asked()
    failed = machine.create(server.url("alice:older"))
    assert "Authentication failed" in failed["message"] and server.asked().count("alice:older") == 1


@pytest.mark.parametrize("ended", [(-1, b"", "timeout"), None])
def test_the_end_of_the_time_limit_opens_no_other_address(ended, monkeypatch):
    trees, asked = _trees(), []
    refused = (128, b"", "fatal: Authentication failed for 'https://h.test/a/b.git/'")
    remote = trees._Remote("https://alice:old@h.test/a/b", ("h.test", ("a",), "b"), None)
    remote._left = ["https://h.test/a/b.git", "https://alice:s3cr-3t@h.test/a/b.git"]
    monkeypatch.setattr(trees, "_git", lambda cwd, *args, **_: asked.append(args[-1]) or [refused, ended][len(asked) - 1])
    assert remote.git(".", "ls-remote", remote, timeout=1) == refused
    assert len(asked) == 2 and remote._left == ["https://alice:s3cr-3t@h.test/a/b.git"]


@pytest.mark.parametrize("last, said", [
    ((128, b"", "fatal: Authentication failed for 'https://h.test/a/b.git/'"), "Authentication failed"),
    ((-1, b"", "timeout"), "prompts disabled"), (None, "prompts disabled")])
def test_the_answer_of_the_last_call_is_the_one_reported(last, said, monkeypatch):
    """14.6.1: `Authentication failed` for a password that the user mistyped; its time limit hides no refusal."""
    trees, asked = _trees(), []
    first = (128, b"", "fatal: could not read Username for 'https://h.test': terminal prompts disabled")
    refused = (128, b"", "fatal: Authentication failed for 'https://h.test/a/b.git/'")
    remote = trees._Remote("https://h.test/a/b", ("h.test", ("a",), "b"), None)
    remote._left = ["https://alice:old@h.test/a/b.git"]
    monkeypatch.setattr(trees, "_git", lambda cwd, *args, **_: asked.append(args[-1]) or [first, refused, last][len(asked) - 1])
    assert said in remote.git(".", "ls-remote", remote, timeout=1)[2] and len(asked) == 3


def test_a_login_no_request_used_changes_no_clone(machine, server):
    """A commit that the clone holds is read without a request, so nobody knows whether the login typed is right."""
    head = git(machine.work, "rev-parse", "HEAD")
    machine.create(server.url("alice:s3cr-3t"))
    for address in (server.url("alice:wrong"), server.url("alice"), server.url() + "?token=x"):
        assert machine.create(address, target_ref=head)["warnings"] == []
        assert machine.update(address, head, "--target-ref", head)[1]["status"] == "ok"
        assert machine.origin() == server.url("alice:s3cr-3t")
    assert machine.create(server.url())["status"] == "ready"
    machine.origin(server.url())
    assert NOT_KEPT in machine.create(server.url("alice:wrong"), target_ref=head)["warnings"][0]
    assert machine.origin() == server.url()


def test_a_run_that_leaves_the_clone_alone_leaves_its_login(machine, server):
    machine.create(server.url("alice:s3cr-3t"))
    machine.origin(server.url())
    assert machine.run("resolve", "--source-repo", server.url("alice:s3cr-3t"))["status"] == "ready"
    assert machine.origin() == server.url()


@pytest.mark.parametrize("address", ["#readme", "?token=x"])
def test_what_is_no_login_takes_no_ones_place(address, machine, server):
    machine.create(server.url("alice:s3cr-3t"))
    machine.create(server.url() + address)
    assert machine.origin() == server.url("alice:s3cr-3t")


def test_a_user_alone_takes_the_place_of_no_password(machine, server):
    machine.create(server.url("alice:s3cr-3t"))
    machine.helper("alice:s3cr-3t", "bob:s3cr-3t")
    server.logins["bob"] = "s3cr-3t"
    assert machine.create(server.url("bob"))["warnings"] == [] and machine.origin() == server.url("alice:s3cr-3t")
    machine.origin(server.url())
    assert machine.create(server.url("bob"))["warnings"] == []
    assert machine.origin() == server.url("bob")  # a name alone chooses the account
    assert machine.create(server.url("alice:s3cr-3t"))["warnings"] == []
    assert machine.origin() == server.url("bob")  # and works as long as the helper has its password


def test_a_token_alone_is_a_login(machine, server):
    """git sends it as a user with an empty password, and gives it to no helper."""
    server.logins = {"t0ken": ""}
    head = git(machine.work, "rev-parse", "HEAD")
    assert _reads(machine, server.url("t0ken"), head) == _reads(machine, server.url(), head) == READ
    server.logins = {"renewed": ""}
    message = machine.create(server.url("t0ken"))["message"]
    assert "did not take the login in the address" in message and "t0ken" not in message
    assert machine.create(server.url("renewed"))["warnings"] == [] and machine.origin() == server.url("renewed")
    machine.origin(server.url("alice:old"))
    assert NOT_KEPT in machine.create(server.url("renewed"))["warnings"][-1]
    assert machine.origin() == server.url("alice:old")


@pytest.mark.parametrize("first, kept, requests", [("alice:s3cr-3t", "alice:s3cr-3t", 2), ("alice:old", "bot:short", 1),
                                                   ("alice", "bot:short", 1), ("", "bot:short", 0)])
def test_two_projects_share_a_clone(first, kept, requests, machine, server):
    """A login that still works stays; one that the server refuses, or none, gives way. One `ls-remote` tells."""
    machine.create(server.url("alice:s3cr-3t"))
    machine.origin(server.url(first))
    server.logins["bot"] = "short"
    server.asked()
    assert machine.create(server.url("bot:short"))["warnings"] == []
    assert machine.origin() == server.url(kept)
    assert len([login for login in server.asked() if login and login.startswith("alice")]) == requests
    del server.logins["bot"]
    assert machine.create(server.url())["status"] == ("ready" if kept == "alice:s3cr-3t" else "unavailable")


def _changed(machine, server):
    (machine.clone / "a.txt").write_text("edited", encoding="utf-8")
    machine.commit("v2.0.0")
    return {}


def _busy(machine, server):
    machine.commit("v2.0.0")
    tree = importlib.util.spec_from_file_location("tree_lock", SCRIPTS / "skf-source-tree.py")
    module = importlib.util.module_from_spec(tree)
    tree.loader.exec_module(module)
    machine.held = os.open(machine.clone / module.LOCK_NAME, os.O_RDWR | os.O_CREAT, 0o644)
    module._acquire_lock(machine.held)
    return {}


def _ambiguous(machine, server):
    git(machine.work, "tag", "1.0.0")
    machine.commit("v2.0.0")
    return {"version": "1.0.0"}


@pytest.mark.parametrize("before, reason", [(_changed, "local-changes"), (_busy, "lock-busy"), (_ambiguous, None)])
def test_a_clone_that_was_not_moved_keeps_the_login(before, reason, machine, server):
    store, _log = machine.helper("alice:s3cr-3t")
    machine.create(server.url())
    brief = before(machine, server)
    store.write_text("", encoding="utf-8")
    typed = machine.create(server.url("alice:s3cr-3t"), "--lock-timeout", "0", **brief)
    assert (typed["clone_skip_reason"], typed["status"]) == (reason, "ready" if reason else "ambiguous")
    assert typed["warnings"] == [] and machine.origin() == server.url("alice:s3cr-3t")


def test_an_update_keeps_the_login_when_another_skill_moved_the_clone(machine, server):
    first = git(machine.work, "rev-parse", "HEAD")
    server.logins["alice"] = "old"
    machine.commit("v2.0.0")
    machine.create(server.url("alice:old"))
    server.logins["alice"] = "new"
    machine.commit("v3.0.0")
    _opened, moved = machine.update(server.url("alice:new"), first)
    assert (moved["skip_reason"], moved["warnings"]) == ("head-moved", [])
    assert machine.origin() == server.url("alice:new")


@pytest.mark.parametrize("origin", ["ssh://git@127.0.0.1/acme/widgets.git", "http://127.0.0.1:1/acme/widgets.git",
                                    "https://127.0.0.1/acme/widgets.git", None])
def test_a_login_the_clone_cannot_hold_is_named(origin, machine, server):
    """Made at another address, or not made at all."""
    machine.create(server.url("alice:s3cr-3t"))
    if origin:
        machine.origin(origin)
    else:
        (machine.clone / ".git" / "HEAD").write_text("ref: refs/heads/none\n", encoding="utf-8")
    typed = machine.create(server.url("alice:s3cr-3t"))
    assert typed["status"] == "ready" and [NOT_KEPT in text for text in typed["warnings"]] == [True]
    assert "s3cr-3t" not in json.dumps(typed) and machine.origin() == (origin or server.url("alice:s3cr-3t"))


def test_a_run_that_made_no_clone_says_what_the_next_one_needs(machine, server):
    git(machine.work, "tag", "1.0.0")
    machine.commit("v2.0.0")
    typed = machine.create(server.url("alice:s3cr-3t"), version="1.0.0")
    assert typed["status"] == "ambiguous" and not machine.clone.exists()
    assert NOT_KEPT in typed["warnings"][-1] and "credential helper" in typed["warnings"][-1]


@pytest.mark.skipif(os.name == "nt" or not hasattr(os, "geteuid") or os.geteuid() == 0, reason="needs POSIX permissions")
def test_a_clone_that_cannot_be_written_is_named(machine, server):
    machine.create(server.url("alice:s3cr-3t"))
    machine.origin(server.url())
    folder = machine.clone / ".git"
    folder.chmod(0o555)
    try:
        assert any(NOT_KEPT in text for text in machine.create(server.url("alice:s3cr-3t"))["warnings"])
    finally:
        folder.chmod(0o755)


# --- where the clone's login goes ---


@pytest.mark.parametrize("origin, used", [
    ("http://alice:s3cr-3t@127.0.0.1:{port}/acme/widgets", True), ("http://alice:s3cr-3t@127.0.0.1:{port}/acme/widgets.git/", True),
    ("https://alice:s3cr-3t@127.0.0.1:{port}/acme/widgets.git", False),
    ("http://alice:s3cr-3t@127.0.0.1:1/acme/widgets.git", False), ("http://alice:s3cr-3t@127.0.0.1:{port}/ACME/widgets.git", False),
    ("ssh://git:s3cr-3t@127.0.0.1:{port}/acme/widgets.git", False)])
def test_the_clones_login_goes_to_its_own_address_alone(origin, used, machine, server):
    machine.create(server.url("alice:s3cr-3t"))
    machine.origin(origin.format(port=server.server_port))
    assert machine.create(server.url())["status"] == ("ready" if used else "unavailable")
    assert not any("ACME" in path for path in server.paths)


def test_the_clones_login_goes_to_no_mirror(machine, server, tmp_path):
    """An `insteadOf` for a whole scheme would send it to the mirror as a part of the path."""
    machine.create(server.url("alice:s3cr-3t"))
    mirror = Server(tmp_path / "served")
    try:
        git(tmp_path, "config", "--file", str(tmp_path / "gitconfig"), f"url.{mirror.url(path='')}.insteadOf", "http://")
        assert machine.create(server.url())["status"] == "unavailable"
        assert mirror.paths and not any("s3cr-3t" in path for path in mirror.paths)
    finally:
        mirror.shutdown()
        mirror.server_close()


@pytest.mark.parametrize("given", ["acme/widgets", "github.com/acme/widgets", "https://github.com/acme/widgets"])
def test_the_remedy_names_an_address_git_can_read(given, machine, server, tmp_path):
    git(tmp_path, "config", "--file", str(tmp_path / "gitconfig"), f"url.{server.url(path='')}.insteadOf", "https://github.com/")
    assert "`git ls-remote https://github.com/acme/widgets` works" in machine.create(given)["message"]
