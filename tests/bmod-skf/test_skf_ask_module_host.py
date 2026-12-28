#!/usr/bin/env python3
"""Tests for `skf-resolve-package.py ask-module-host`.

Quick Skill takes a GitHub repository for a module path only when the path's own host names it. The tests ask a local
server in the place of every host, so none reaches a network: `asked` answers each https request of the script's own
opener from there. The pages of test/fixtures/go-module-pages.json are what fifteen module paths answered on 2026-12-28
(the longest cut at the end of its head, without its scripts and styles).
"""

from __future__ import annotations

import http.client
import importlib.util
import json
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

REPO = Path(__file__).parents[2]
SCRIPT = REPO / "skills" / "bmod-skf" / "scripts" / "skf-resolve-package.py"
spec = importlib.util.spec_from_file_location("skf_resolve_package_module_host", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

PAGES = json.loads((REPO / "test" / "fixtures" / "go-module-pages.json").read_text(encoding="utf-8"))
# An error that ends the request's thread is a fault, although the run goes on without it.
pytestmark = pytest.mark.filterwarnings("error::pytest.PytestUnhandledThreadExceptionWarning")

ZAP = '<meta name="go-import" content="go.uber.org/zap git https://github.com/uber-go/zap">'


class _Host(BaseHTTPRequestHandler):
    """Answers with what the test's `answer` writes, and keeps each request."""

    def do_GET(self):
        self.server.asked.append((self.headers.get("Host"), self.path, dict(self.headers)))
        try:
            self.server.answer(self)
        except OSError:
            pass  # the script hung up, as it does once it has read enough
        self.close_connection = True

    def log_message(self, *args):
        pass


def _page(text, status=200, headers=(), stated=True):
    """An answer that gives one page."""
    body = text if isinstance(text, bytes) else text.encode("utf-8")

    def answer(handler):
        handler.send_response(status)
        for name, value in headers:
            handler.send_header(name, value)
        if stated:
            handler.send_header("Content-Length", str(len(body)))
        handler.end_headers()
        handler.wfile.write(body)
    return answer


@pytest.fixture
def host(monkeypatch):
    """The local server that stands for every https host. Set its `answer`; read its `asked`."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Host)
    server.daemon_threads = True
    server.block_on_close = False
    server.asked, server.answer, server.over = [], _page(""), threading.Event()
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    port = server.server_address[1]

    class Local(urllib.request.HTTPSHandler):
        def https_open(self, req):
            return self.do_open(lambda _host, **kw: http.client.HTTPConnection("127.0.0.1", port, timeout=kw["timeout"]), req)

    opener = mod._module_opener
    monkeypatch.setattr(mod, "_module_opener", lambda: _with(opener(), Local()))
    for name in ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        monkeypatch.delenv(name, raising=False)
    yield server
    server.over.set()
    server.shutdown()
    server.server_close()


def _with(opener, handler):
    """The script's own opener with its https handler replaced."""
    opener.handle_open["https"] = [handler]
    handler.add_parent(opener)
    return opener


def _named(tags: str, path: str = "a.example/x/y"):
    """What the tags of a page give for a path, read as an answer is."""
    page = mod._ModuleTags()
    page.feed(tags)
    return mod._named_repository(path, page.tags)


def _import(prefix: str, repository: str, vcs: str = "git", more: str = "") -> str:
    return f'<meta name="go-import" content="{prefix} {vcs} {repository}{more}">'


def _source(prefix: str, home: str, folder: str = "_", file: str = "_") -> str:
    return f'<meta name="go-source" content="{prefix} {home} {folder} {file}">'


GH = "https://github.com/acme/"


# --------------------------------------------------------------------------
# Real pages
# --------------------------------------------------------------------------


@pytest.mark.parametrize("path, repository", [
    ("go.uber.org/zap/zapcore", "uber-go/zap"),
    ("k8s.io/client-go", "kubernetes/client-go"),
    ("golang.org/x/net", "golang/net"),
    ("golang.org/x/tools/gopls", "golang/tools"),
    ("gopkg.in/yaml.v3", "go-yaml/yaml"),
    ("google.golang.org/protobuf", "protocolbuffers/protobuf-go"),
    ("cloud.google.com/go/storage", "googleapis/google-cloud-go"),
    ("go.etcd.io/etcd/client/v3", "etcd-io/etcd"),
    ("go.mongodb.org/mongo-driver/v2", "mongodb/mongo-go-driver"),
    ("helm.sh/helm/v3", "helm/helm"),
    ("gonum.org/v1/gonum", "gonum/gonum"),
    ("mvdan.cc/sh/v3", "mvdan/sh"),
    ("filippo.io/age", "FiloSottile/age"),
    ("modernc.org/sqlite", None),
    ("gitlab.gnome.org/GNOME/glib", None),
])
def test_what_a_real_host_names(host, path, repository):
    saved = PAGES[path]
    host.answer = _page(saved["page"], saved["status"])
    out = mod.ask_module_host(path)
    assert out == {"status": "ok" if repository else "none", "module_path": path,
                   "resolved_url": f"https://github.com/{repository}" if repository else None, "version_query": None,
                   "reason": None if repository else "no-github-repository"}
    name, _, rest = path.partition("/")
    [(asked, line, _headers)] = host.asked
    assert (asked, line) == (name, f"/{rest}?go-get=1")


def test_every_saved_page_is_tested():
    [mark] = test_what_a_real_host_names.pytestmark
    assert sorted(path for path, _ in mark.args[1]) == sorted(PAGES)


# --------------------------------------------------------------------------
# Which tag gives the repository
# --------------------------------------------------------------------------


@pytest.mark.parametrize("tags, repository", [
    # The prefix is the path, a folder above it or the host alone, and never part of a name.
    (_import("a.example/x/y", GH + "one"), "one"),
    (_import("a.example/x", GH + "one"), "one"),
    (_import("a.example", GH + "one"), "one"),
    (_import("a.example/x/yz", GH + "one"), None),
    (_import("a.example/x/y/z", GH + "one"), None),
    (_import("a.example/", GH + "one"), None),
    (_import("b.example/x/y", GH + "one"), None),
    (_import("a.example/x/", GH + "one"), None),
    # The longest prefix counts, in any order, whatever it names.
    (_import("a.example/x", GH + "one") + _import("a.example/x/y", GH + "two"), "two"),
    (_import("a.example/x/y", GH + "two") + _import("a.example/x", GH + "one"), "two"),
    (_import("a.example/x", GH + "one") + _import("a.example/x/y", "https://gitlab.com/acme/two"), None),
    (_import("a.example/x", GH + "one") + _source("a.example/x/y", GH + "two"), "two"),
    # Two repositories for one prefix give none, and one repository twice is one.
    (_import("a.example/x", GH + "one") + _import("a.example/x", GH + "two"), None),
    (_import("a.example/x", GH + "one") + _import("a.example/x", "https://github.com/Acme/One.git"), "one"),
    (_import("a.example/x", GH + "one") + _import("a.example/x", GH + "two") + _source("a.example/x", GH + "one"), None),
    # go-import: three words or four, vcs git, a whole URL of github.com that names a repository.
    (_import("a.example/x", GH + "one", more=" sub/folder"), "one"),
    (_import("a.example/x", GH + "one", more=" sub folder"), None),
    ('<meta name="go-import" content="a.example/x git">', None),
    ('<meta name="go-import" content="">', None),
    ('<meta name="go-import">', None),
    (_import("a.example/x", GH + "one", vcs="hg"), None),
    (_import("a.example/x", GH + "one", vcs="mod"), None),
    (_import("a.example/x/y", "https://proxy.example", vcs="mod") + _import("a.example/x", GH + "one"), "one"),
    (_import("a.example/x", "ssh://git@github.com/acme/one.git"), "one"),
    (_import("a.example/x", "acme/one"), None),
    (_import("a.example/x", "github.com/acme/one"), None),
    (_import("a.example/x", "https://github.com/acme"), None),
    (_import("a.example/x", "https://github.com.a.example/acme/one"), None),
    (_import("a.example/x", "https://a.example/github.com/acme/one"), None),
    (_import("a.example/x", "https://github.com/ac$me/one"), None),
    # go-source: the home, else the folder template, and only when no go-import tag names GitHub.
    (_source("a.example/x", GH + "one"), "one"),
    (_source("a.example/x", "_", GH + "one/tree/v3{/dir}"), "one"),
    (_source("a.example/x", GH + "one", GH + "two/tree/main{/dir}"), "one"),
    (_source("a.example/x", "_", "_", GH + "one/blob/main{/dir}/{file}"), None),
    (_source("a.example/x", f"git {GH}one", GH + "one/tree/main{/dir}"), None),
    (_source("a.example/x", GH + "two") + _import("a.example/x", GH + "one"), "one"),
    (_import("a.example/x", "https://a.example/x") + _source("a.example/x", GH + "one"), "one"),
    (_import("a.example/x", "https://gitlab.com/acme/one") + _source("a.example/x", "https://gitlab.com/acme/one"), None),
    # Any other tag names nothing.
    (f'<meta name="description" content="a.example/x git {GH}one">', None),
    (f'<meta property="go-import" content="a.example/x git {GH}one">', None),
    (f'<link name="go-import" content="a.example/x git {GH}one">', None),
    ("", None),
])
def test_the_tag_that_gives_the_repository(tags, repository):
    found = _named(tags)
    assert (found and found.lower()) == (GH + repository if repository else None)


GO = "https://go.googlesource.com/"


@pytest.mark.parametrize("path, tags, repository", [
    ("golang.org/x/net", _import("golang.org/x/net", GO + "net"), "golang/net"),
    ("golang.org/x/net", _import("golang.org/x/net", GO + "net/"), "golang/net"),
    ("golang.org/x/tools/cmd/goimports", _import("golang.org/x/tools", GO + "tools"), "golang/tools"),
    # It reads the repository the tag names, not the path's text.
    ("a.example/x/net", _import("a.example/x/net", GO + "text"), "golang/text"),
    ("golang.org/x/net", _import("golang.org/x/net", "https://a.example/net"), None),
    ("golang.org/x/net", "", None),
    # Another googlesource host, a deeper path, no path, or another scheme gets nothing.
    ("a.example/x", _import("a.example/x", "https://android.googlesource.com/x"), None),
    ("a.example/x", _import("a.example/x", "https://go-review.googlesource.com/net"), None),
    ("a.example/x", _import("a.example/x", "https://go.googlesource.com.a.example/net"), None),
    ("a.example/x", _import("a.example/x", "https://goxgooglesource.com/net"), None),
    ("a.example/x", _import("a.example/x", GO + "a/net"), None),
    ("a.example/x", _import("a.example/x", GO), None),
    ("a.example/x", _import("a.example/x", GO + "a%2Fnet"), None),
    ("a.example/x", _import("a.example/x", "http://go.googlesource.com/net"), None),
    ("a.example/x", _import("a.example/x", GO + "net", vcs="hg"), None),
    ("a.example/x", _source("a.example/x", GO + "net"), None),
    # The tags' own word for GitHub comes first.
    ("a.example/x", _import("a.example/x", GO + "net") + _source("a.example/x", GH + "one"), "acme/one"),
])
def test_the_one_fixed_hop(path, tags, repository):
    assert _named(tags, path) == (f"https://github.com/{repository}" if repository else None)


@pytest.mark.parametrize("page, found", [
    (f"<html><head>{ZAP}</head><body></body></html>", True),
    (ZAP, True),
    (ZAP.replace('"go-import"', "go-import"), True),
    (ZAP.replace("<meta", '<META data-rh="true"').replace("name=", "NAME="), True),
    (ZAP.replace(">", " />"), True),
    (ZAP.replace(" git ", "\n  git\t"), True),
    (ZAP.replace("https://github.com", "https:&#47;&#47;github.com"), True),
    ("<p>caf\u00e9</p>" + ZAP, True),
    (b"<title>caf\xe9</title>" + ZAP.encode(), True),
    (ZAP.replace("go-import", "Go-Import"), False),
    (ZAP.replace("<meta ", '<meta name="other" '), False),
    (f"<head><!-- {ZAP} --></head>", False),
    (f"<head><script>{ZAP}</script></head>", False),
    (f"<head></head>{ZAP}", False),
    (f"<body>{ZAP}</body>", False),
    (f"<BODY class='x'>{ZAP}", False),
    (ZAP[:-1], False),
])
def test_what_of_a_page_is_read(host, page, found):
    host.answer = _page(page)
    assert mod.ask_module_host("go.uber.org/zap")["reason"] == (None if found else "no-github-repository")


class _Pieces:
    """An open answer whose body comes in the given pieces."""

    def __init__(self, *pieces):
        self.pieces, self.headers = list(pieces), {}

    def read1(self, _size):
        return self.pieces.pop(0) if self.pieces else b""


def test_a_tag_is_read_wherever_the_network_cuts_the_page():
    page = f"<head><title>\u00e9</title>{ZAP}</head>".encode("utf-8")
    whole = mod._page_tags(_Pieces(page), time.monotonic() + 60)
    assert whole == [("go-import", ["go.uber.org/zap", "git", "https://github.com/uber-go/zap"])]
    tag = page.index(b"<meta")
    for cut in range(1, len(page)):
        for pieces in ([page[:cut], page[cut:]], [page[:tag], page[tag:cut], page[cut:]] if cut > tag else [page]):
            assert mod._page_tags(_Pieces(*pieces), time.monotonic() + 60) == whole, pieces
    assert mod._page_tags(_Pieces(*(page[n:n + 1] for n in range(len(page)))), time.monotonic() + 60) == whole


def test_a_malformed_declaration_stops_nothing_but_the_page(host):
    host.answer = _page("<![unknown[ x ]]>" + ZAP)
    assert mod.ask_module_host("go.uber.org/zap")["status"] in ("ok", "none")


# --------------------------------------------------------------------------
# The call
# --------------------------------------------------------------------------


def test_the_host_gets_a_plain_https_request(host, monkeypatch, tmp_path):
    (tmp_path / ".netrc").write_text("default login me password secret\n", encoding="utf-8")
    monkeypatch.setenv("HOME", str(tmp_path))
    for name in ("GH_TOKEN", "GITHUB_TOKEN"):
        monkeypatch.setenv(name, "secret")
    host.answer = _page(ZAP)
    assert mod.ask_module_host("go.uber.org/zap")["status"] == "ok"
    [(_name, _line, headers)] = host.asked
    assert sorted(name.lower() for name in headers) == ["accept", "accept-encoding", "connection", "host", "user-agent"]
    assert headers["User-Agent"] == mod.USER_AGENT and "secret" not in str(headers)


def test_the_page_is_asked_for_over_https_alone(host):
    port = host.server_address[1]
    host.answer = _page(ZAP)
    for url in (f"http://127.0.0.1:{port}/x", "file:///etc/hostname", "ftp://a.example/x"):
        with pytest.raises(ValueError, match="not https"):
            mod._module_page(url, time.monotonic() + 5)
    assert host.asked == []


@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
@pytest.mark.parametrize("location", ["https://www.a.example/zap/?go-get=1", "/zap/", "//www.a.example/zap"])
def test_a_redirect_over_https_is_followed(host, status, location):
    host.answer = lambda handler: (_page("", status, [("Location", location)]) if len(host.asked) == 1 else _page(ZAP))(handler)
    assert mod.ask_module_host("go.uber.org/zap")["resolved_url"] == "https://github.com/uber-go/zap"
    assert [name for name, _, _ in host.asked] == ["go.uber.org", "go.uber.org" if location == "/zap/" else "www.a.example"]


@pytest.mark.parametrize("location", ["http://127.0.0.1:{port}/zap?go-get=1", "ftp://a.example/zap", "https://[bad/zap"])
def test_a_redirect_to_anything_else_is_refused(host, location):
    to = location.format(port=host.server_address[1])
    host.answer = lambda handler: (_page(ZAP, 302, [("Location", to)]) if len(host.asked) == 1 else _page(ZAP))(handler)
    out = mod.ask_module_host("go.uber.org/zap")
    assert (out["status"], out["reason"], len(host.asked)) == ("none", "no-answer", 1)


def test_redirects_end(host):
    host.answer = _page(ZAP, 302, [("Location", "/again")])
    assert mod.ask_module_host("go.uber.org/zap")["reason"] == "no-answer"
    assert len(host.asked) == mod.MODULE_REDIRECTS + 1


def _drip(parts, pause=0.05):
    """An answer that goes on for ten seconds, longer than any limit a test sets: the same part, a little at a time."""
    def answer(handler):
        ends = time.monotonic() + 10
        while time.monotonic() < ends and not handler.server.over.wait(pause):
            handler.wfile.write(parts)
            handler.wfile.flush()
    return answer


def _then(first: bytes, answer):
    def both(handler):
        handler.wfile.write(first)
        handler.wfile.flush()
        answer(handler)
    return both


HEAD = b"HTTP/1.1 200 OK\r\n"


@pytest.mark.parametrize("answer", [
    lambda handler: handler.server.over.wait(),
    _then(HEAD, _drip(b"X-More: 1\r\n")),
    _then(HEAD + b"\r\n" + ZAP.encode(), lambda handler: handler.server.over.wait()),
    _then(HEAD + b"\r\n" + ZAP.encode(), _drip(b" ")),
    _then(b"HTTP/1.1 302 Found\r\nLocation: /x\r\n", _drip(b"X-More: 1\r\n")),
], ids=["silent", "endless-headers", "hung-in-the-head", "endless-head", "endless-redirect"])
def test_the_whole_answer_has_one_time_limit(host, monkeypatch, answer):
    monkeypatch.setattr(mod, "MODULE_ANSWER_SECONDS", 0.6)
    host.answer = answer
    started = time.monotonic()
    out = mod.ask_module_host("go.uber.org/zap")
    assert (out["status"], out["reason"], out["module_path"]) == ("none", "no-answer", "go.uber.org/zap")
    assert time.monotonic() - started < 5


def test_the_request_ends_by_itself_when_the_time_is_up(host):
    """Not only the wait for it: a body that comes in drips is not read on."""
    host.answer = _then(HEAD + b"\r\n", _drip(b" "))
    with pytest.raises(TimeoutError):
        mod._module_page("https://a.example/x", time.monotonic() + 0.4)


def test_the_limits():
    assert (mod.MODULE_ANSWER_SECONDS, mod.MODULE_ANSWER_BYTES, mod.MODULE_REDIRECTS) == (10.0, 1_000_000, 10)


@pytest.mark.parametrize("page, reason", [
    (ZAP, "no-answer"),
    (f"<head>{ZAP}</head>", None),
    (f"<head>{ZAP}<body>", None),
    ("<head></head>", "no-github-repository"),
], ids=["no-end", "head-ended", "body-begun", "no-tag"])
def test_a_page_past_the_limit_counts_when_its_head_came_whole(host, page, reason):
    """No more than the limit is read of it (the host has 32 times as much), and the tags of a head that goes on past it
    count for nothing."""
    def answer(handler):
        handler.wfile.write(HEAD + b"\r\n" + page.encode())
        for _ in range(32):
            handler.wfile.write(b" " * mod.MODULE_ANSWER_BYTES)
    host.answer = answer
    started = time.monotonic()
    out = mod.ask_module_host("go.uber.org/zap")
    assert (out["status"], out["reason"]) == ("none" if reason else "ok", reason)
    assert time.monotonic() - started < mod.MODULE_ANSWER_SECONDS


def test_the_limit_itself_is_still_read():
    for size, whole in ((mod.MODULE_ANSWER_BYTES, True), (mod.MODULE_ANSWER_BYTES + 1, False)):
        answer = _Pieces(ZAP.encode(), b" " * (mod.MODULE_ANSWER_BYTES - len(ZAP)), b" " * (size - mod.MODULE_ANSWER_BYTES))
        if whole:
            assert len(mod._page_tags(answer, time.monotonic() + 60)) == 1
        else:
            with pytest.raises(ValueError, match="the head is too large"):
                mod._page_tags(answer, time.monotonic() + 60)


def test_reading_stops_at_the_limit():
    rest = [b" " * 65536] * 40
    answer = _Pieces(*rest)
    with pytest.raises(ValueError, match="the head is too large"):
        mod._page_tags(answer, time.monotonic() + 60)
    assert len(rest) - len(answer.pieces) == mod.MODULE_ANSWER_BYTES // 65536 + 1


@pytest.mark.parametrize("raw", [
    HEAD + b"Content-Length: 5000\r\n\r\n" + ZAP.encode(),
    HEAD + b"Transfer-Encoding: chunked\r\n\r\n" + f"{len(ZAP):x}\r\n{ZAP}\r\n".encode(),
    b"nonsense\r\n\r\n" + ZAP.encode(),
    b"",
], ids=["short", "short-chunked", "no-http", "empty"])
def test_an_answer_cut_short_is_none(host, raw):
    host.answer = lambda handler: handler.wfile.write(raw)
    assert mod.ask_module_host("go.uber.org/zap")["reason"] == "no-answer"


def test_a_whole_chunked_answer_counts(host):
    chunk = f"{len(ZAP):x}\r\n{ZAP}\r\n0\r\n\r\n".encode()
    host.answer = lambda handler: handler.wfile.write(HEAD + b"Transfer-Encoding: chunked\r\nContent-Length: 9999\r\n\r\n" + chunk)
    assert mod.ask_module_host("go.uber.org/zap")["status"] == "ok"


@pytest.mark.parametrize("status", [404, 410, 500])
def test_an_error_page_counts_as_go_counts_it(host, status):
    host.answer = _page(ZAP, status)
    assert mod.ask_module_host("go.uber.org/zap")["status"] == "ok"
    host.answer = _page("gone", status)
    assert mod.ask_module_host("go.uber.org/zap")["reason"] == "no-github-repository"


def test_a_host_that_refuses_the_connection_gives_no_answer(host):
    host.shutdown()
    host.server_close()
    assert mod.ask_module_host("go.uber.org/zap")["reason"] == "no-answer"


# --------------------------------------------------------------------------
# The target
# --------------------------------------------------------------------------


@pytest.fixture
def asks(monkeypatch):
    """The module paths a run asks for, each answered with no tag."""
    seen = []
    monkeypatch.setattr(mod, "_ask_host", lambda path: seen.append(path) or [])
    return seen


@pytest.mark.parametrize("target, path, query", [
    ("go.uber.org/zap", "go.uber.org/zap", None),
    ("  `go.uber.org/zap`\n", "go.uber.org/zap", None),
    ("GO.Uber.org/Zap/", "go.uber.org/Zap", None),
    ("go.uber.org/", "go.uber.org", None),
    ("gopkg.in/yaml.v3", "gopkg.in/yaml.v3", None),
    ("a.example/x_y/~z+1", "a.example/x_y/~z+1", None),
    ("gitlab.com/acme/widgets", "gitlab.com/acme/widgets", None),
    ("git.example.com/acme/widgets", "git.example.com/acme/widgets", None),
    # A version is parse-target's to keep, and a word that pins none is named.
    ("go.uber.org/zap@v1.27.0", "go.uber.org/zap", None),
    ("go.uber.org/zap@latest", "go.uber.org/zap", "latest"),
    ("go.uber.org/zap@master", "go.uber.org/zap", "master"),
    # Go's own pages.
    ("pkg.go.dev/go.uber.org/zap", "go.uber.org/zap", None),
    ("https://pkg.go.dev/go.uber.org/zap", "go.uber.org/zap", None),
    ("https://pkg.go.dev/go.uber.org/zap/zapcore?tab=versions#pkg-index", "go.uber.org/zap/zapcore", None),
    ("pkg.go.dev/go.uber.org/zap@v1.27.0", "go.uber.org/zap", None),
    ("pkg.go.dev/go.uber.org/zap@latest", "go.uber.org/zap", "latest"),
    ("pkg.go.dev/tailscale.com", "tailscale.com", None),
])
def test_a_module_path_is_asked_for(asks, target, path, query):
    out = mod.ask_module_host(target)
    assert (out["module_path"], out["version_query"], out["reason"]) == (path, query, "no-github-repository")
    assert asks == [path]


@pytest.mark.parametrize("target", [
    # A scheme, a user, a port, a shortcut, or an address with a `:`.
    "https://go.uber.org/zap", "http://go.uber.org/zap", "https://gitlab.com/acme/widgets", "git@gitlab.com:acme/widgets",
    "gitlab:acme/widgets", "gitlab.com:acme/widgets", "git.example.com:3000/acme/widgets",
    # Characters and parts no module path has.
    "go.uber.org/zap?x=1", "go.uber.org/zap#x", "go.uber.org/za%70", "go.uber.org/a//b", "go.uber.org/../zap",
    "go.uber.org/...", "go.uber.org/z\u00e4p", "go.uber.org/za\\p", "go.uber.org/zap@", "go.uber.org/zap@v1/x",
    # No module's page: the site itself, the standard library, a search, or a version parse-target did not read.
    "pkg.go.dev/", "pkg.go.dev/net/http", "pkg.go.dev/std", "https://pkg.go.dev/search?q=go.uber.org/zap",
    "pkg.go.dev/go.uber.org/zap@v1.27.0/zapcore", "https://pkg.go.dev/go.uber.org/zap@v1.27.0?tab=doc",
    # Other kinds.
    "lodash", "tailscale.com", "acme/widgets", "https://github.com/acme/widgets", "com.google.guava:guava", "./go.uber.org/zap",
    "https://pypi.org/project/requests", "go.uber.org/zap k8s.io/client-go", "",
])
def test_no_host_is_asked_for_anything_else(asks, target):
    assert mod.ask_module_host(target) == {"status": "none", "module_path": None, "resolved_url": None, "version_query": None,
                                           "reason": "not-a-module-path"}
    assert asks == []


@pytest.mark.parametrize("target, repository, version", [
    ("pkg.go.dev/github.com/spf13/cobra", "spf13/cobra", None),
    ("https://pkg.go.dev/github.com/spf13/cobra", "spf13/cobra", None),
    ("https://pkg.go.dev/github.com/spf13/cobra/doc?tab=licenses", "spf13/cobra", None),
    ("pkg.go.dev/github.com/spf13/cobra@v1.8.0", "spf13/cobra", "v1.8.0"),
    ("pkg.go.dev/github.com/spf13", None, None),
])
def test_go_s_page_of_a_github_path_names_the_repository_itself(asks, target, repository, version):
    out = mod.ask_module_host(target)
    assert (out["resolved_url"], out["reason"]) == (
        (f"https://github.com/{repository}", None) if repository else (None, "no-github-repository"))
    assert mod.parse_target(target)["target_version"] == version and asks == []


# --------------------------------------------------------------------------
# The command
# --------------------------------------------------------------------------


@pytest.mark.parametrize("page, code, status", [(ZAP, 0, "ok"), ("", 1, "none")])
def test_the_command(host, tmp_path, capsys, page, code, status):
    host.answer = _page(page)
    target = tmp_path / "target.txt"
    target.write_bytes(b"\xef\xbb\xbfgo.uber.org/zap\n")
    assert mod.main(["ask-module-host", "--target-file", str(target)]) == code
    out = json.loads(capsys.readouterr().out)
    assert (out["status"], out["module_path"]) == (status, "go.uber.org/zap")
    assert list(out) == ["status", "module_path", "resolved_url", "version_query", "reason"]


def test_the_command_reads_the_target_from_a_file_alone(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", None)
    assert mod.main(["ask-module-host", "--target-file", str(tmp_path / "none.txt")]) == 2
    printed = capsys.readouterr()
    assert printed.out == "" and printed.err.startswith("skf-resolve-package: cannot read --target-file ")
    for argv in ([], ["--target", "go.uber.org/zap"], ["go.uber.org/zap"]):
        with pytest.raises(SystemExit) as exc:
            mod.main(["ask-module-host", *argv])
        assert exc.value.code == 2


def test_parse_target_reads_these_targets_as_before():
    """The other callers of parse-target, Brief Skill among them, see no change."""
    for target, kind, name in (("pkg.go.dev/github.com/spf13/cobra", "other-host", "pkg.go.dev"),
                               ("go.uber.org/zap", "other-host", "go.uber.org"), ("gitlab.com:acme/widgets", "unparsed", None)):
        out = mod.parse_target(target)
        assert (out["kind"], out["host"]) == (kind, name)
