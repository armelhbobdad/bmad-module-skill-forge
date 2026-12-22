#!/usr/bin/env python3
"""Who answers when a library's remote asks for a login.

A server on 127.0.0.1 wants a login and serves a bare repository of test_skf_drift_sentinel_check.py through git's
own http-backend, so no other host is asked. A password program (GIT_ASKPASS, SSH_ASKPASS, core.askPass) may answer by
itself, as a job's token script does: Create, Update and Audit Skill use it, and the drift sentinel, which may run
with nobody there, starts none.
"""

from __future__ import annotations

import base64
import http.server
import importlib.util
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location("skf_drift_sentinel_check_tests", Path(__file__).with_name(
    "test_skf_drift_sentinel_check.py"))
checks = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(checks)
project = checks.project  # the fixture

pytestmark = pytest.mark.skipif(os.name == "nt", reason="the password programs are POSIX shell scripts here")
WAYS = ["GIT_ASKPASS", "SSH_ASKPASS", "core.askPass"]
LOGIN = "Basic " + base64.b64encode(b"job:s3cret").decode()


class Private:
    """A library behind a login, and the ways to answer it."""

    def __init__(self, project, monkeypatch) -> None:
        self.project, self.monkeypatch = project, monkeypatch
        library = checks.Remote(project.tmp, "lib")
        self.first = library.push(checks.ONE, "v1.0.0")
        library.push(checks.TWO, "v1.1.0")
        self.asked = project.tmp / "asked"  # what a password program was started for, a line for each start
        self.config = Path(os.environ["GIT_CONFIG_GLOBAL"])
        served = str(project.tmp)

        class Backend(http.server.BaseHTTPRequestHandler):
            def answer(self) -> None:
                if self.headers.get("Authorization") != LOGIN:
                    self.send_response(401)
                    self.send_header("WWW-Authenticate", 'Basic realm="lib"')
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                path, _, query = self.path.partition("?")
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                env = {"PATH": os.environ["PATH"], "HOME": served, "GIT_CONFIG_NOSYSTEM": "1",
                       "GIT_PROJECT_ROOT": served, "GIT_HTTP_EXPORT_ALL": "1", "PATH_INFO": path, "QUERY_STRING": query,
                       "REQUEST_METHOD": self.command, "CONTENT_TYPE": self.headers.get("Content-Type") or "",
                       "CONTENT_LENGTH": str(len(body)), "GIT_PROTOCOL": self.headers.get("Git-Protocol") or "",
                       "HTTP_CONTENT_ENCODING": self.headers.get("Content-Encoding") or ""}
                said = subprocess.run(["git", "http-backend"], input=body, env=env, capture_output=True).stdout
                head, _, rest = said.partition(b"\r\n\r\n")
                headers = dict(line.split(": ", 1) for line in head.decode().split("\r\n") if line)
                self.send_response(int(headers.pop("Status", "200").split()[0]))
                for name, value in headers.items():
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(rest)))
                self.end_headers()
                self.wfile.write(rest)

            do_GET = do_POST = answer  # noqa: N815 - the names http.server calls

            def log_message(self, *args: object) -> None:
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Backend)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/remotes/lib"
        for name in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "all_proxy", "ALL_PROXY", *WAYS):
            monkeypatch.delenv(name, raising=False)
        monkeypatch.setenv("NO_PROXY", "127.0.0.1")
        monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")

    def _script(self, name: str, text: str) -> Path:
        path = self.project.tmp / name
        path.write_text(f"#!/bin/sh\n{text}\n", encoding="utf-8")
        path.chmod(0o755)
        return path

    def _configure(self, text: str) -> None:
        with open(self.config, "a", encoding="utf-8", newline="\n") as config:
            config.write(text)

    def password_program(self, how: str) -> None:
        """A program that answers by itself, set in one of the three ways."""
        program = self._script("askpass", f"echo \"$1\" >> '{self.asked}'\n"
                                          'case "$1" in Username*) echo job;; *) echo s3cret;; esac')
        if how == "core.askPass":
            self._configure(f"[core]\n\taskPass = {program}\n")
        else:
            self.monkeypatch.setenv(how, str(program))

    def credential_helper(self) -> None:
        helper = self._script("helper", 'case "$1" in get) echo username=job; echo password=s3cret;; esac')
        self._configure(f"[credential]\n\thelper = {helper}\n")


@pytest.fixture
def private(project, monkeypatch):
    made = Private(project, monkeypatch)
    yield made
    made.server.shutdown()
    made.server.server_close()


@pytest.mark.parametrize("how", WAYS)
def test_create_update_and_audit_skill_use_a_password_program_that_answers(how, private, tmp_path) -> None:
    """`resolve`, `open` and `upstream`, each as a process of its own, as the workflows start them."""
    private.password_program(how)
    clone = tmp_path / "clone"
    checks._git(tmp_path, "clone", "-q", (tmp_path / "remotes" / "lib").as_uri(), str(clone))
    checks._git(clone, "remote", "set-url", "origin", private.url)
    trees = checks.SCRIPTS / "skf-source-tree.py"
    new = private.project.workspace / "repos" / "127.0.0.1" / "remotes" / "lib"  # where SKF would keep its clone
    for argv, status in (
            ([trees, "resolve", f"--source-repo={private.url}", f"--source-root={new}", "--target-ref=v1.0.0"], "ready"),
            ([trees, "open", f"--source-repo={private.url}", f"--source-root={new}", "--source-ref=v1.0.0",
              f"--pinned-commit={private.first}"], "ready"),
            ([checks.SCRIPTS / "skf-check-workspace-drift.py", "upstream", f"--source-root={clone}",
              f"--baseline-commit={private.first}", "--baseline-ref=v1.0.0"], "moved")):
        private.asked.unlink(missing_ok=True)
        ran = subprocess.run([sys.executable, *map(str, argv)], capture_output=True, text=True, timeout=120)
        assert (ran.returncode, json.loads(ran.stdout)["status"]) == (0, status), (argv, ran.stdout, ran.stderr)
        assert private.asked.is_file(), argv


@checks.needs_ast_grep
@pytest.mark.parametrize("how", WAYS)
def test_the_sentinel_starts_no_password_program_and_a_credential_helper_answers(how, private) -> None:
    private.password_program(how)
    result = private.project.skill("demo", None, "v1.0.0", private.first, source_repo=private.url)
    before = dict(os.environ)
    ran = private.project.run("check")
    assert (ran.code, private.asked.exists(), result.exists()) == (1, False, False)
    assert "This check failed: fatal: could not read Username for" in ran.lines["demo"], ran.lines
    private.credential_helper()
    ran = private.project.run("check")
    assert (ran.code, ran.lines, private.asked.exists()) == (
        0, {"demo": f"pinned to v1.0.0, upstream is v1.1.0 {checks.NEWS} (checked today)."}, False)
    assert dict(os.environ) == before  # what the caller set is there again


def test_ssh_is_told_to_start_no_password_program(project, monkeypatch) -> None:
    """ssh reads SSH_ASKPASS itself, for the passphrase of a key: an ssh agent still answers that one."""
    seen, ssh = project.tmp / "seen", project.tmp / "ssh"
    ssh.write_text(f"#!/bin/sh\nenv > '{seen}'\nexit 1\n", encoding="utf-8")
    ssh.chmod(0o755)
    for name, value in {"GIT_SSH_COMMAND": str(ssh), "SSH_ASKPASS": "/nonexistent/askpass", "SSH_AUTH_SOCK": "/agent",
                        "SSH_ASKPASS_REQUIRE": "force"}.items():
        monkeypatch.setenv(name, value)
    project.skill("demo", None, "v1.0.0", "a" * 40, source_repo="ssh://git@example.invalid/acme/lib")
    assert project.run("check").code == 1
    env = dict(line.split("=", 1) for line in seen.read_text(encoding="utf-8").splitlines() if "=" in line)
    assert ("SSH_ASKPASS" in env, env["SSH_ASKPASS_REQUIRE"], env["SSH_AUTH_SOCK"]) == (False, "never", "/agent")
    assert (os.environ["SSH_ASKPASS"], os.environ["SSH_ASKPASS_REQUIRE"]) == ("/nonexistent/askpass", "force")
