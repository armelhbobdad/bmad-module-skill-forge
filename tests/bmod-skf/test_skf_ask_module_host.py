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
import re
import ssl
import subprocess
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path, PurePosixPath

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
    found = mod._named_repository(path, page.tags)
    return found and found[0]


def _import(prefix: str, repository: str, vcs: str = "git", more: str = "") -> str:
    return f'<meta name="go-import" content="{prefix} {vcs} {repository}{more}">'


def _source(prefix: str, home: str, folder: str = "_", file: str = "_") -> str:
    return f'<meta name="go-source" content="{prefix} {home} {folder} {file}">'


GH = "https://github.com/acme/"


# --------------------------------------------------------------------------
# Real pages
# --------------------------------------------------------------------------


NONE = {**dict.fromkeys(("module_path", "resolved_url", "repo_owner", "repo_name", "subdir", "skill_name",
                         "target_version", "version_tag", "version_query", "warning", "reason")),
        "fallbacks": [], "version_tags": [], "needs_go_mod": {}, "version_tag_required": False}


def _others(*folders) -> list[dict]:
    """The folders and names of `fallbacks` as the script gives it, of (folder, skill name)."""
    return [{"subdir": subdir, "skill_name": skill} for subdir, skill in folders]


def _named_folders(out) -> list[dict]:
    """`fallbacks` less the tag and the module of each entry."""
    return [{key: entry[key] for key in ("subdir", "skill_name")} for entry in out["fallbacks"]]


@pytest.mark.parametrize("path, repository, subdir, skill, others", [
    ("go.uber.org/zap/zapcore", "uber-go/zap", "zapcore", "zapcore", []),
    ("k8s.io/client-go", "kubernetes/client-go", None, "client-go", []),
    ("golang.org/x/net", "golang/net", None, "net", []),
    ("golang.org/x/tools/gopls", "golang/tools", "gopls", "gopls", []),
    ("gopkg.in/yaml.v3", "go-yaml/yaml", None, "yaml", []),
    ("google.golang.org/protobuf", "protocolbuffers/protobuf-go", None, "protobuf-go", []),
    ("cloud.google.com/go/storage", "googleapis/google-cloud-go", "storage", "storage", []),
    ("go.etcd.io/etcd/client/v3", "etcd-io/etcd", "client/v3", "client-v3", [("client", "client")]),
    ("go.mongodb.org/mongo-driver/v2", "mongodb/mongo-go-driver", "v2", "mongo-go-driver", [(None, "mongo-go-driver")]),
    ("helm.sh/helm/v3", "helm/helm", None, "helm", []),
    ("gonum.org/v1/gonum", "gonum/gonum", None, "gonum", []),
    ("mvdan.cc/sh/v3", "mvdan/sh", None, "sh", []),
    ("filippo.io/age", "FiloSottile/age", None, "age", []),
    ("modernc.org/sqlite", None, None, None, []),
    ("gitlab.gnome.org/GNOME/glib", None, None, None, []),
])
def test_what_a_real_host_names(host, path, repository, subdir, skill, others):
    saved = PAGES[path]
    host.answer = _page(saved["page"], saved["status"])
    owner, _, repo = (repository or "/").partition("/")
    out = mod.ask_module_host(path)
    # With no version there is no tag, and each of these paths ends in its module's own major version, or holds none.
    assert [(entry["version_tag"], entry["module"]) for entry in out["fallbacks"]] == [(None, path)] * len(others)
    assert {**out, "fallbacks": _named_folders(out)} == {
        **NONE, "status": "ok" if repository else "none", "module_path": path,
        "resolved_url": f"https://github.com/{repository}" if repository else None, "repo_owner": owner or None,
        "repo_name": repo or None, "subdir": subdir, "skill_name": skill, "fallbacks": _others(*others),
        "reason": None if repository else "no-github-repository"}
    name, _, rest = path.partition("/")
    [(asked, line, _headers)] = host.asked
    assert (asked, line) == (name, f"/{rest}?go-get=1")


def test_every_saved_page_is_tested():
    [mark] = test_what_a_real_host_names.pytestmark
    assert sorted(path for path, *_ in mark.args[1]) == sorted(PAGES)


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
    # Whatever their host: a tag that names another one counts, and none falls through to the next kind of tag.
    (_import("a.example/x", GH + "one") + _import("a.example/x", "https://gitlab.com/acme/one"), None),
    (_import("a.example/x", "https://gitlab.com/acme/one") + _import("a.example/x", GH + "one"), None),
    (_import("a.example/x", GH + "one") + _import("a.example/x", "https://hg.a.example/one", vcs="hg"), None),
    (_import("a.example/x", "https://gitlab.com/a/b") + _import("a.example/x", "https://gitlab.com/a/c")
     + _source("a.example/x", GH + "one"), None),
    (_import("a.example/x", "https://gitlab.com/a/b") + _import("a.example/x", "https://gitlab.com/a/b.git/")
     + _source("a.example/x", GH + "one"), "one"),
    (_source("a.example/x", GH + "one") + _source("a.example/x", "https://gitlab.com/acme/one"), None),
    (_source("a.example/x", GH + "one") + _source("a.example/x", GH + "two"), None),
    (_source("a.example/x", GH + "one") + _source("a.example/x", "_"), "one"),
    (_import("a.example/x", GH + "one") + _source("a.example/x", "https://gitlab.com/acme/one"), "one"),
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
    # The prefix and the repository hold the same name, and the prefix is golang.org/x/<name>.
    ("golang.org/x/net", _import("golang.org/x/net", GO + "text"), None),
    ("golang.org/x/protobuf", _import("golang.org/x", GO + "protobuf"), None),
    ("golang.org/protobuf", _import("golang.org/protobuf", GO + "protobuf"), None),
    ("a.example/x/net", _import("a.example/x/net", GO + "net"), None),
    ("google.golang.org/protobuf", _import("google.golang.org/protobuf", GO + "protobuf"), None),
    ("golang.org/x/net/html", _import("golang.org/x/net/html", GO + "html"), None),
    ("golang.org/x/net", _import("golang.org/x/net", "https://a.example/net"), None),
    ("golang.org/x/net", "", None),
    # Another googlesource host, a deeper path, no path, another scheme, vcs or tag gets nothing.
    ("golang.org/x/net", _import("golang.org/x/net", "https://android.googlesource.com/net"), None),
    ("golang.org/x/net", _import("golang.org/x/net", "https://go-review.googlesource.com/net"), None),
    ("golang.org/x/net", _import("golang.org/x/net", "https://go.googlesource.com.a.example/net"), None),
    ("golang.org/x/net", _import("golang.org/x/net", "https://goxgooglesource.com/net"), None),
    ("golang.org/x/net", _import("golang.org/x/net", GO + "a/net"), None),
    ("golang.org/x/net", _import("golang.org/x/net", GO + "net/a"), None),
    ("golang.org/x/net", _import("golang.org/x/net", GO + "net?a"), None),
    ("golang.org/x/net", _import("golang.org/x/net", GO), None),
    ("golang.org/x/net", _import("golang.org/x/net", "http://go.googlesource.com/net"), None),
    ("golang.org/x/net", _import("golang.org/x/net", GO + "net", vcs="hg"), None),
    ("golang.org/x/net", _source("golang.org/x/net", GO + "net"), None),
    # Two repositories give none here too, and the tags' own word for GitHub comes first.
    ("golang.org/x/net", _import("golang.org/x/net", GO + "net") + _import("golang.org/x/net", "https://a.example/net"), None),
    ("golang.org/x/net", _import("golang.org/x/net", GO + "net") + _source("golang.org/x/net", GH + "one"), "acme/one"),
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


def test_a_page_the_parser_gives_up_on_is_no_answer(host, monkeypatch):
    """Older versions of html.parser raise AssertionError for a malformed declaration. The run goes on without the page."""
    def gives_up(self, _text):
        raise AssertionError("unknown status keyword")
    monkeypatch.setattr(mod._ModuleTags, "feed", gives_up)
    host.answer = _page("<![unknown[ x ]]>" + ZAP)
    assert mod.ask_module_host("go.uber.org/zap")["reason"] == "no-answer"


# --------------------------------------------------------------------------
# The package's folder and the version
# --------------------------------------------------------------------------


@pytest.mark.parametrize("target, tag, subdir, skill", [
    ("a.example/x", _import("a.example/x", GH + "one"), None, "one"),
    ("a.example/x/y", _import("a.example/x", GH + "one"), "y", "y"),
    ("a.example/x/y/Z_z", _import("a.example/x", GH + "one"), "y/Z_z", "z-z"),
    ("a.example/x/y", _source("a.example/x", GH + "one"), "y", "y"),
    ("a.example/x", _import("a.example", GH + "one"), "x", "x"),
    # The folder a go-import tag names is where the module lies.
    ("a.example/x", _import("a.example/x", GH + "one", more=" sub/folder"), "sub/folder", "folder"),
    ("a.example/x/y", _import("a.example/x", GH + "one", more=" sub"), "sub/y", "y"),
    ("a.example/x", _import("a.example/x", GH + "one", more=" ../sub"), None, "one"),
    ("a.example/x", _import("a.example/x", GH + "one", more=" sub/$(id)"), None, "one"),
    # Two folders named for an API's version keep two names, and a version alone names nothing.
    ("a.example/x/core/v1", _import("a.example/x", GH + "one"), "core/v1", "core-v1"),
    ("a.example/x/kms/apiv1", _import("a.example/x", GH + "one"), "kms/apiv1", "kms-apiv1"),
    ("a.example/x/kms/apiv1beta", _import("a.example/x", GH + "one"), "kms/apiv1beta", "kms-apiv1beta"),
    ("a.example/x/apps/v1beta1", _import("a.example/x", GH + "one"), "apps/v1beta1", "apps-v1beta1"),
    ("a.example/x/y/apiv1p1beta1", _import("a.example/x", GH + "one"), "y/apiv1p1beta1", "y-apiv1p1beta1"),
    ("a.example/x/y/v1alpha1", _import("a.example/x", GH + "one"), "y/v1alpha1", "y-v1alpha1"),
    ("a.example/x/y/v1.4", _import("a.example/x", GH + "one"), "y/v1.4", "y-v1-4"),
    ("a.example/x/semconv/v1.24.0", _import("a.example/x", GH + "one"), "semconv/v1.24.0", "semconv-v1-24-0"),
    ("a.example/x/y/v0.beta", _import("a.example/x", GH + "one"), "y/v0.beta", "y-v0-beta"),
    ("a.example/x/y/v0.alpha", _import("a.example/x", GH + "one"), "y/v0.alpha", "y-v0-alpha"),
    ("a.example/x/y/v1.go", _import("a.example/x", GH + "one"), "y/v1.go", "v1-go"),
    ("a.example/x/v1", _import("a.example/x", GH + "one"), "v1", "one"),
    ("a.example/x/apiv1", _import("a.example/x", GH + "one"), "apiv1", "one"),
    ("a.example/x/y/v8go", _import("a.example/x", GH + "one"), "y/v8go", "v8go"),
    ("a.example/x/yv2", _import("a.example/x", GH + "one"), "yv2", "yv2"),
    ("a.example/x/v2x", _import("a.example/x", GH + "one"), "v2x", "v2x"),
])
def test_the_folder_of_the_package(host, target, tag, subdir, skill):
    host.answer = _page(tag)
    out = mod.ask_module_host(target)
    assert (out["resolved_url"], out["repo_owner"], out["repo_name"]) == (GH + "one", "acme", "one")
    assert (out["subdir"], out["skill_name"]) == (subdir, skill)


@pytest.mark.parametrize("target, subdir, skill, others", [
    # The whole path, and the same without a major version, for which a repository need not hold a folder.
    ("a.example/x/y/v10", "y/v10", "y-v10", [("y", "y")]),
    ("a.example/x/v2/y", "v2/y", "y", [("y", "y")]),
    ("a.example/x/v2/y/v1", "v2/y/v1", "y-v1", [("y/v1", "y-v1")]),
    ("a.example/x/v2", "v2", "one", [(None, "one")]),
    # The path does not say which of two such parts is the module's: one folder for each, the first part first.
    ("a.example/x/v2/y/v3", "v2/y/v3", "y-v3", [("y/v3", "y-v3"), ("v2/y", "y")]),
    ("a.example/x/v3/y/v2/z", "v3/y/v2/z", "z", [("y/v2/z", "z"), ("v3/y/z", "z")]),
    ("a.example/x/v2/v2", "v2/v2", "v2-v2", [("v2", "one"), ("v2", "one")]),
    # With a version, those of its own number.
    ("a.example/x/v3/y/v2/z@v2.1.0", "v3/y/v2/z", "z", [("v3/y/z", "z")]),
    ("a.example/x/v3/y/v2/z@v4.1.0", "v3/y/v2/z", "z", []),
    ("a.example/x/v2/y/v2@latest", "v2/y/v2", "y-v2", [("y/v2", "y-v2"), ("v2/y", "y")]),
    # v0 and v1 are in no module's path.
    ("a.example/x/y/v1", "y/v1", "y-v1", []),
    ("a.example/x/y/v0", "y/v0", "y-v0", []),
    ("a.example/x/v02/y", "v02/y", "y", []),
    ("a.example/x/y", "y", "y", []),
    # A page that names its module: only that path's last part is its major version, and a package's `v3` is a folder.
    ("pkg.go.dev/a.example/x@v0.150.0/y/v3", "y/v3", "y-v3", []),
    ("pkg.go.dev/a.example/x@v0.150.0/v3", "v3", "one", []),
    ("pkg.go.dev/a.example/x/v2/y@v1.0.0/z", "v2/y/z", "z", []),
    ("pkg.go.dev/a.example/x/v2@v2.1.0/api/v1", "v2/api/v1", "api-v1", [("api/v1", "api-v1")]),
    ("pkg.go.dev/a.example/x/y/v2@v2.1.0/api/v3", "y/v2/api/v3", "api-v3", [("y/api/v3", "api-v3")]),
    # A version at the end can follow a package, so the page names no module.
    ("pkg.go.dev/a.example/x/v2/y@v2.1.0", "v2/y", "y", [("y", "y")]),
    # A version with `+incompatible` is one of a module at the root, whose path has no major version.
    ("a.example/x/v2/y@v2.1.0+incompatible", "v2/y", "y", []),
    ("pkg.go.dev/a.example/x@v2.1.0+incompatible/v2/y", "v2/y", "y", []),
])
def test_the_folder_with_and_without_the_major_version(host, target, subdir, skill, others):
    host.answer = _page(_import("a.example/x", GH + "one"))
    out = mod.ask_module_host(target)
    assert (out["subdir"], out["skill_name"]) == (subdir, skill)
    assert _named_folders(out) == _others(*others)


def _folder_of_the_step(out, files, tag=None):
    """What §4 of resolve-target.md does with a listing at `tag`: (the folder it reads, the skill's name)."""
    def holds(folder):
        return folder is None or any(name.startswith(f"{folder}/") for name in files)
    own = [entry for entry in out["fallbacks"] if tag and entry["version_tag"] == tag]
    for option in (out, *own, *out["fallbacks"]):
        if holds(option["subdir"]):
            return option["subdir"], option["skill_name"]
    return "no folder", out["repo_name"]


@pytest.mark.parametrize("target, files, folder, skill", [
    # A module with its files at the root, or in a folder, and packages below it, some in folders named for an API.
    ("a.example/x/v4/pkg/plugins/golang/v4", ["pkg/plugins/golang/v4/a.go", "go.mod"], "pkg/plugins/golang/v4", "golang-v4"),
    ("a.example/x/v4/pkg/plugins/golang/v4@v4.1.0", ["pkg/plugins/golang/v4/a.go", "go.mod"], "pkg/plugins/golang/v4", "golang-v4"),
    ("pkg.go.dev/a.example/x/v4@v4.1.0/pkg/plugins/golang/v4", ["pkg/plugins/golang/v4/a.go"], "pkg/plugins/golang/v4", "golang-v4"),
    ("a.example/x/v4/pkg/kustomize/v2@v4.1.0", ["pkg/kustomize/v2/a.go"], "pkg/kustomize/v2", "kustomize-v2"),
    ("a.example/x/v10/modules/core/04-channel/v2", ["modules/core/04-channel/v2/a.go", "modules/core/04-channel/b.go"],
     "modules/core/04-channel/v2", "04-channel-v2"),
    ("a.example/x/sdk/v4/go/autoscaling/v2", ["sdk/go/autoscaling/v2/a.go", "sdk/go.mod"], "sdk/go/autoscaling/v2", "autoscaling-v2"),
    ("a.example/x/v5/pgxpool", ["pgxpool/a.go", "a.go"], "pgxpool", "pgxpool"),
    ("a.example/x/v2", ["a.go", "go.mod"], None, "one"),
    # A module at v2 in a folder of its own, below one named for a version.
    ("a.example/x/v3/foo/v2", ["v3/foo/a.go", "v3/foo/go.mod"], "v3/foo", "foo"),
    ("a.example/x/v3/websocket@v1.2.0", ["v3/websocket/a.go", "websocket/a.go"], "v3/websocket", "websocket"),
    # The whole path comes first, then the first of the others that holds a file.
    ("a.example/x/v2/y/v3", ["v2/y/v3/a.go", "y/v3/a.go", "v2/y/a.go"], "v2/y/v3", "y-v3"),
    ("a.example/x/v2/y/v3", ["y/v3/a.go", "v2/y/a.go"], "y/v3", "y-v3"),
    ("a.example/x/v2/y/v3", ["v2/yy/v3.go", "y/a.go"], "no folder", "one"),
])
def test_the_step_reads_the_folder_the_repository_holds(host, target, files, folder, skill):
    host.answer = _page(_import("a.example/x", GH + "one"))
    assert _folder_of_the_step(mod.ask_module_host(target), files) == (folder, skill)


def test_the_folder_a_tag_names_stays_in_both(host):
    host.answer = _page(_import("a.example/x", GH + "one", more=" sdk/v4"))
    out = mod.ask_module_host("a.example/x/v2/y@v2.0.0")
    assert (out["subdir"], _named_folders(out)) == ("sdk/v4/v2/y", _others(("sdk/v4/y", "y")))
    assert (out["version_tag"], out["version_tags"]) == ("sdk/v4/v2.0.0", ["sdk/v4/v2.0.0"])
    assert [entry["version_tag"] for entry in out["fallbacks"]] == ["sdk/v4/v2.0.0"]
    # The folder is the module's own when the path is the tag's prefix, and it is above every package.
    out = mod.ask_module_host("a.example/x/y/z@v1.2.0")
    assert out["version_tags"] == ["sdk/v4/y/z/v1.2.0", "sdk/v4/y/v1.2.0", "sdk/v4/v1.2.0"]
    assert out["needs_go_mod"] == {"sdk/v4/y/v1.2.0": ["sdk/v4/y/go.mod"], "sdk/v4/v1.2.0": ["sdk/v4/go.mod"]}
    assert mod.ask_module_host("a.example/x@v1.2.0")["version_tags"] == ["sdk/v4/v1.2.0"]
    # At any version, and not where the page names another module.
    out = mod.ask_module_host("a.example/x/y/v2@v2.1.0")
    assert out["version_tags"] == ["sdk/v4/y/v2.1.0", "sdk/v4/v2.1.0"]
    assert out["needs_go_mod"] == {"sdk/v4/v2.1.0": ["sdk/v4/go.mod"]}
    assert mod.ask_module_host("pkg.go.dev/a.example/x/y@v1.2.0/z")["version_tags"] == ["sdk/v4/y/v1.2.0"]
    # The prefix can end in a major version itself, which is no folder then.
    host.answer = _page(_import("a.example/x/v2", GH + "one", more=" sdk"))
    out = mod.ask_module_host("a.example/x/v2/y@v2.1.0")
    assert (out["subdir"], out["version_tags"]) == ("sdk/y", ["sdk/y/v2.1.0", "sdk/v2.1.0"])
    assert out["needs_go_mod"] == {"sdk/v2.1.0": ["sdk/go.mod"]}
    host.answer = _page(_import("gopkg.in/acme/one.v1", GH + "one", more=" sdk"))
    assert mod.ask_module_host("gopkg.in/acme/one.v1/y@v1.2.0")["version_tags"] == ["sdk/y/v1.2.0"]
    # A mirror's too, and one that leaves the repository gives neither.
    host.answer = _page(_import("golang.org/x/net", GO + "net", more=" sub"))
    assert mod.ask_module_host("golang.org/x/net/html")["subdir"] == "sub/html"
    host.answer = _page(_import("a.example/x", GH + "one", more=" ../sub"))
    out = mod.ask_module_host("a.example/x/y/v2@v2.0.0")
    assert (out["subdir"], out["fallbacks"], out["version_tag"], out["version_tags"]) == (None, [], None, [])


def test_the_skill_of_a_folder_has_the_name_its_tree_url_gives(host):
    host.answer = _page(_import("a.example/x", GH + "one"))
    for folder in ("y", "y/Z_z", "deep/er/folder.go"):
        parsed = mod.parse_target(f"{GH}one/tree/main/{folder}")
        out = mod.ask_module_host(f"a.example/x/{folder}")
        assert (out["subdir"], out["skill_name"]) == (parsed["subdir"], parsed["skill_name"])


@pytest.mark.parametrize("target, version, tag, required", [
    # A module at the root of its repository has the version for its tag.
    ("a.example/x@v1.2.3", "v1.2.3", None, False),
    ("pkg.go.dev/a.example/x@v1.2.3/y", "v1.2.3", None, False),
    ("a.example/x/v2@v2.0.0", "v2.0.0", None, False),
    ("pkg.go.dev/a.example/x/v2@v2.0.0/y", "v2.0.0", None, False),
    # One in a folder has the folder before it, whatever package of the module the page shows. The page names the module
    # when a package follows the version, so no other tag will do.
    ("a.example/x/y@v1.2.3", "v1.2.3", "y/v1.2.3", False),
    ("pkg.go.dev/a.example/x/y@v1.2.3", "v1.2.3", "y/v1.2.3", False),
    ("pkg.go.dev/a.example/x/y@v1.2.3/", "v1.2.3", "y/v1.2.3", False),
    ("pkg.go.dev/a.example/x/y@v1.2.3?tab=doc", "v1.2.3", "y/v1.2.3", False),
    ("pkg.go.dev/a.example/x/y@v1.2.3/z", "v1.2.3", "y/v1.2.3", True),
    ("pkg.go.dev/a.example/x/y/v3@v3.0.1/z", "v3.0.1", "y/v3.0.1", True),
    ("a.example/x/y/v3@v3.0.1", "v3.0.1", "y/v3.0.1", False),
    # A module's path ends in its major version: what follows is a package.
    ("a.example/x/v5/y@v5.5.0", "v5.5.0", None, False),
    ("a.example/x/z/v5/y@v5.5.0", "v5.5.0", "z/v5.5.0", False),
    # A tag of Go has a `v`, typed or not.
    ("a.example/x/y@0.15.0", "0.15.0", "y/v0.15.0", False),
    ("a.example/x/y@V0.15.0", "V0.15.0", "y/v0.15.0", False),
    # `+incompatible` is Go's mark, and no part of the tag. Another word that holds it is not the mark.
    ("a.example/x/y@v2.0.0+incompatible.1", "v2.0.0+incompatible.1", "y/v2.0.0+incompatible.1", False),
    ("pkg.go.dev/a.example/x/y@v2.0.0+incompatible.1/z", "v2.0.0+incompatible.1", "y/v2.0.0+incompatible.1", True),
    ("pkg.go.dev/a.example/x@v2.0.0+incompatible/y", "v2.0.0", None, False),
    ("a.example/x@v2.0.0+incompatible", "v2.0.0", None, False),
    # Only a module at the root of its repository has it, so its tag is the version, whatever package the path shows.
    ("a.example/x/y@v2.0.0+incompatible", "v2.0.0", None, False),
    ("a.example/x/y/v2/z@v2.0.0+incompatible", "v2.0.0", None, False),
    ("pkg.go.dev/a.example/x/y@v2.0.0+incompatible", "v2.0.0", None, False),
    ("pkg.go.dev/a.example/x/y@v2.0.0+incompatible/z", "v2.0.0", None, False),
    ("a.example/x", None, None, False),
    ("a.example/x/y", None, None, False),
])
def test_the_tag_of_the_version(host, target, version, tag, required):
    host.answer = _page(_import("a.example/x", GH + "one"))
    out = mod.ask_module_host(target)
    assert (out["status"], out["target_version"], out["version_tag"]) == ("ok", version, tag)
    assert out["version_tag_required"] is required
    assert out["version_tags"][:1] == ([tag] if tag else [])
    assert not required or out["version_tags"] == [tag]


GITHUB_PROBE = SCRIPT.with_name("skf-github-probe.py")


@pytest.fixture(scope="module")
def probe():
    spec = importlib.util.spec_from_file_location("skf_github_probe_module_host", GITHUB_PROBE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# A path and a version, the folder of the whole path, the other folders, the module's own tag, and tags of other modules in
# the same listing.
MAJOR_VERSIONS = [
    # `v3` is no major version of a module at v1: a folder like any other.
    ("a.example/x/v3/y@v1.2.0", "v3/y", [], "v3/y/v1.2.0", ["v1.2.0", "y/v1.2.0"]),
    ("a.example/x/client/v3/y@v1.0.0", "client/v3/y", [], "client/v3/y/v1.0.0", ["client/v1.0.0", "y/v1.0.0", "v1.0.0"]),
    ("a.example/x/y/v5@v4.0.0", "y/v5", [], "y/v5/v4.0.0", ["y/v4.0.0", "v4.0.0"]),
    ("a.example/x/v12/y@v1.2.0", "v12/y", [], "v12/y/v1.2.0", ["y/v1.2.0", "v1.2.0"]),
    ("a.example/x/v2/y@v21.0.0", "v2/y", [], "v2/y/v21.0.0", ["y/v21.0.0", "v21.0.0"]),
    # Of two such parts, the last one of the version's own number.
    ("a.example/x/v3/y/v2@v2.0.0", "v3/y/v2", ["v3/y"], "v3/y/v2.0.0", ["v2.0.0", "y/v2.0.0", "v3/y/v2/v2.0.0"]),
    ("a.example/x/v2/y/v2@v2.0.0", "v2/y/v2", ["y/v2", "v2/y"], "v2/y/v2.0.0", ["v2.0.0", "y/v2.0.0"]),
    ("a.example/x/y/v2/z/v3@v2.0.0", "y/v2/z/v3", ["y/z/v3"], "y/v2.0.0", ["v2.0.0", "y/v2/z/v2.0.0"]),
    ("a.example/x/v4/pkg/plugins/golang/v4@v4.1.0", "v4/pkg/plugins/golang/v4", ["pkg/plugins/golang/v4", "v4/pkg/plugins/golang"],
     "v4/pkg/plugins/golang/v4.1.0", ["v4.1.0", "golang/v4.1.0"]),
    # What follows it is a package.
    ("a.example/x/v4/pkg/kustomize/v2@v4.1.0", "v4/pkg/kustomize/v2", ["pkg/kustomize/v2"], None, ["kustomize/v4.1.0"]),
    ("a.example/x/v5/pgxpool@v5.5.0", "v5/pgxpool", ["pgxpool"], None, ["pgxpool/v5.5.0", "v5/pgxpool/v5.5.0"]),
    ("a.example/x/client/v3/concurrency@v3.5.12", "client/v3/concurrency", ["client/concurrency"], "client/v3.5.12",
     ["v3.5.12", "concurrency/v3.5.12"]),
    ("a.example/x/client/v3@v3.5.12", "client/v3", ["client"], "client/v3.5.12", ["v3.5.12", "client/v3/v3.5.12"]),
    # A page that names its module: the last part of that path alone.
    ("pkg.go.dev/a.example/x/v3/y@v3.1.0/z", "v3/y/z", [], "v3/y/v3.1.0", ["v3.1.0", "z/v3.1.0"]),
    ("pkg.go.dev/a.example/x/v3/y@v1.2.0/z", "v3/y/z", [], "v3/y/v1.2.0", ["v1.2.0", "z/v1.2.0"]),
    ("pkg.go.dev/a.example/x/y/v5@v4.0.0/z", "y/v5/z", ["y/z"], "y/v4.0.0", ["v4.0.0", "z/v4.0.0"]),
]


def _in_another_module(folder, tag, files, listed):
    """True when a `go.mod` that is not `listed` lies in `folder` or in one between it and the tag's folder."""
    top = PurePosixPath(tag).parent
    places = [PurePosixPath(folder), *PurePosixPath(folder).parents]
    return any(f"{place}/go.mod" in files and f"{place}/go.mod" not in listed for place in places[:places.index(top) + 1])


def _tag_of_the_step(probe, monkeypatch, out, tags, truncated=False):
    """What §3a of resolve-target.md does with the tags and §4 with the files at each: (the tag it reads, the lines it logs), or None
    for its halt. `tags` maps each tag to its files, or to None when they cannot be listed; a list of tags stands for a repository
    that holds every file."""
    monkeypatch.setattr(probe, "_gh", lambda *args: ("ok", json.dumps([{"name": tag, "commit": {"sha": "0" * 40}} for tag in tags]), ""))
    own = out["version_tag"]
    listing = probe.probe_tags("acme", "one", out["version_tags"], 5, out["target_version"], out["skill_name"])
    tag, found = listing["match"], list(listing["found"])
    if tag is None or (own and tag != own and out["version_tag_required"]):
        return None
    lines, held = [f"no tag {own}; reading {tag}"] if own and tag != own else [], []
    folders = [entry["subdir"] for entry in (out, *out["fallbacks"]) if entry["subdir"]]
    while isinstance(tags, dict):
        checked = tag in out["needs_go_mod"] and tag != listing["version_match"]
        if tags[tag] is None:
            if not checked or listing["version_match"] is None:
                return None
            lines.append(f"{tag} could not be listed; reading {listing['version_match']}")
            tag = listing["version_match"]
            continue
        if not checked:
            break
        listed = out["needs_go_mod"][tag]
        package = any(name.startswith(f"{folder}/") for folder in folders for name in tags[tag])
        if set(listed) & set(tags[tag]) and any(
                name.endswith(".go") and str(PurePosixPath(name).parent) == folder
                and not _in_another_module(folder, tag, tags[tag], listed) for folder in folders for name in tags[tag]):
            break
        left = next(iter([] if truncated else found[found.index(tag) + 1:]), listing["version_match"])
        held += [tag] if package else []
        if left is None and not held:
            return None
        if left is None and package:
            break
        if left is None:
            lines.append(f"{tag} does not hold the package; reading {held[0]}")
            tag = held[0]
            break
        lines.append(f"{tag} is not known; reading {left}")
        tag = left
    return tag, "\n".join(lines) or None


@pytest.mark.parametrize("target, subdir, folders, tag, others", MAJOR_VERSIONS)
def test_the_major_version_of_a_module_is_its_version_s_own(host, probe, monkeypatch, target, subdir, folders, tag, others):
    host.answer = _page(_import("a.example/x", GH + "one"))
    out = mod.ask_module_host(target)
    named = target.startswith("pkg.go.dev/")
    assert (out["subdir"], out["version_tag"], out["version_tag_required"]) == (subdir, tag, named)
    assert [other["subdir"] for other in out["fallbacks"]] == folders
    # The repository holds the module's own tag and the others: the module's is read, and nothing is logged.
    version = out["target_version"]
    own = tag or version
    assert _tag_of_the_step(probe, monkeypatch, out, [*others, own]) == (own, None)
    # Without it, the repository's own is read with a log line, or the run halts where the page names the module.
    if tag:
        assert _tag_of_the_step(probe, monkeypatch, out, [version, "v0.1.0"]) == (
            None if named else (version, f"no tag {tag}; reading {version}"))
        assert _tag_of_the_step(probe, monkeypatch, out, ["v0.1.0"]) is None


@pytest.mark.parametrize("version, tag", [
    ("2.1.0", "v2.1.0"), ("V2.1.0", "v2.1.0"), ("v2.1.0-rc.1", "v2.1.0-rc.1"), ("v2", "v2"), ("2.1.0-beta.3", "v2.1.0-beta.3")])
def test_every_spelling_of_a_version_keeps_its_major_number(host, version, tag):
    host.answer = _page(_import("a.example/x", GH + "one"))
    for page in ("", "pkg.go.dev/"):
        out = mod.ask_module_host(f"{page}a.example/x/v3/y/v2/v4@{version}")
        assert (out["subdir"], _named_folders(out)) == ("v3/y/v2/v4", _others(("v3/y/v4", "y-v4")))
        assert (out["version_tag"], out["version_tags"]) == (f"v3/y/{tag}", [f"v3/y/{tag}"])


# A path and a version, and the tags of the folders above the package, the nearest first.
FOLDER_TAGS = [
    ("a.example/x/y@v1.2.0", ["y/v1.2.0"]),
    ("a.example/x@v1.2.0", []),
    ("a.example/x/y/z/w@v1.2.0", ["y/z/w/v1.2.0", "y/z/v1.2.0", "y/v1.2.0"]),
    ("a.example/x/y/z@1.0.0-rc.1", ["y/z/v1.0.0-rc.1", "y/v1.0.0-rc.1"]),
    ("a.example/x/y/z/w@v0.2.0", ["y/z/w/v0.2.0", "y/z/v0.2.0", "y/v0.2.0"]),
    # From version 2 on a module's path ends in its number, so a folder above that has none is not the module.
    ("a.example/x/y/z@2.0.0-rc.1", ["y/z/v2.0.0-rc.1"]),
    ("a.example/x/y/z/w@v2.1.0", ["y/z/w/v2.1.0"]),
    ("a.example/x/y/z/w@v10.0.0", ["y/z/w/v10.0.0"]),
    ("a.example/x/y/v3/z/w@v2.1.0", ["y/v3/z/w/v2.1.0"]),
    # A folder named for another major version ends no module's path at this one, but the package's own may.
    ("a.example/x/y/v2@v1.0.0", ["y/v2/v1.0.0", "y/v1.0.0"]),
    ("a.example/x/y/v2/z@v1.0.0", ["y/v2/z/v1.0.0", "y/v1.0.0"]),
    ("a.example/x/v3/y@v1.2.0", ["v3/y/v1.2.0"]),
    ("a.example/x/y/v1/z@v1.2.0", ["y/v1/z/v1.2.0", "y/v1/v1.2.0", "y/v1.2.0"]),
    # Where the path holds the version's own number, that is where its module ends, the last one first.
    ("a.example/x/y/v2/z@v2.1.0", ["y/v2.1.0"]),
    ("a.example/x/v2/y@v2.1.0", []),
    ("a.example/x/v2/y/v2@v2.1.0", ["v2/y/v2.1.0"]),
    ("a.example/x/y/v2/z/v2/w/v2@v2.1.0", ["y/v2/z/v2/w/v2.1.0", "y/v2/z/v2.1.0", "y/v2.1.0"]),
    # A page that names its module leaves no other.
    ("pkg.go.dev/a.example/x/y/z@v1.2.0/w", ["y/z/v1.2.0"]),
    ("pkg.go.dev/a.example/x@v1.2.0/y/z", []),
    ("pkg.go.dev/a.example/x/v2/y/v2@v2.1.0/z", ["v2/y/v2.1.0"]),
    # No version, or one whose module lies at the root.
    ("a.example/x/y/z", []),
    ("a.example/x/y/z@latest", []),
    ("a.example/x/y/z@v2.0.0+incompatible", []),
]


@pytest.mark.parametrize("target, tags", FOLDER_TAGS)
def test_the_tags_of_the_modules_above_the_package(host, target, tags):
    host.answer = _page(_import("a.example/x", GH + "one"))
    out = mod.ask_module_host(target)
    assert out["version_tags"] == tags
    assert list(out["needs_go_mod"]) == tags[1:]


@pytest.mark.parametrize("target, needs", [
    ("a.example/x/y/z/w@v1.2.0", {"y/z/v1.2.0": ["y/z/go.mod"], "y/v1.2.0": ["y/go.mod"]}),
    # A module of version 2 on lies in the folder its path names less `/v<N>`, or in one named for it below.
    ("a.example/x/y/v2/z/v2/w@v2.1.0", {"y/v2.1.0": ["y/go.mod", "y/v2/go.mod"]}),
    ("a.example/x/y/v2/v2@v2.1.0", {"y/v2.1.0": ["y/go.mod", "y/v2/go.mod"]}),
    ("a.example/x/y/v2/z@v2.1.0", {}),
    ("pkg.go.dev/a.example/x/y/z@v1.2.0/w", {}),
    ("a.example/x/y/z", {}),
])
def test_the_files_that_prove_a_folder_s_tag(host, target, needs):
    host.answer = _page(_import("a.example/x", GH + "one"))
    assert mod.ask_module_host(target)["needs_go_mod"] == needs


def test_a_gopkg_in_module_has_no_tag_of_a_folder_above_the_package(host):
    """Such a module lies at the root of its repository."""
    host.answer = _page(_import("gopkg.in/acme/x.v1", GH + "one"))
    out = mod.ask_module_host("gopkg.in/acme/x.v1/foo/bar@v1.2.0")
    assert (out["subdir"], out["version_tags"], out["needs_go_mod"]) == ("foo/bar", ["foo/bar/v1.2.0"], {})


ONE_MODULE = ["go.mod", "op-node/rollup/a.go", "op-node/a.go", "docs/gen/a.go"]
IN_A_FOLDER = ["go.mod", "y/go.mod", "y/z/w/a.go"]


@pytest.mark.parametrize("path, tags, read", [
    # One module at the root, and a tag for each component: main's tag, whether the folder's tag holds the package or not.
    ("op-node/rollup@v1.10.0", {"v1.10.0": ONE_MODULE, "op-node/v1.10.0": ONE_MODULE}, "v1.10.0"),
    ("docs/gen@v1.0.0", {"v1.0.0": ONE_MODULE, "docs/v1.0.0": ["go.mod", "docs/x.md"]}, "v1.0.0"),
    ("foo/bar@v2.1.0", {"v2.1.0": ONE_MODULE, "foo/v2.1.0": ["foo/go.mod", "foo/bar/a.go"]}, "v2.1.0"),
    # The folder is a module and holds the package: its tag. One that no longer holds the package is not the package's module.
    ("y/z/w@v1.2.0", {"v1.2.0": IN_A_FOLDER, "y/v1.2.0": IN_A_FOLDER}, "y/v1.2.0"),
    ("y/z/w@v1.2.0", {"v1.2.0": ONE_MODULE, "y/v1.2.0": ["y/go.mod", "y/a.go"]}, "v1.2.0"),
    # Two folders have the tag, and the nearer one is no module: the next one is asked too.
    ("y/z/w@v1.2.0", {"v1.2.0": [], "y/z/v1.2.0": IN_A_FOLDER, "y/v1.2.0": IN_A_FOLDER}, "y/v1.2.0"),
    ("y/z/w@v1.2.0", {"v1.2.0": [], "y/z/v1.2.0": ["y/z/w/a.go"], "y/v1.2.0": ["y/z/w/a.go"]}, "v1.2.0"),
    # No other tag: that run stopped before, and it goes on when the package is there.
    ("op-node/rollup@v1.10.0", {"op-node/v1.10.0": ONE_MODULE}, "op-node/v1.10.0"),
    ("y/z/w@v1.2.0", {"y/z/v1.2.0": ["y/z/w/a.go"], "y/v1.2.0": ["y/z/w/a.go"]}, "y/v1.2.0"),
    # The last one lacks the package: back to the first that holds it.
    ("y/z/w@v1.2.0", {"y/z/v1.2.0": ["y/z/w/a.go"], "y/v1.2.0": ["y/a.go"]}, "y/z/v1.2.0"),
    ("x/y/z/w@v1.2.0", {"x/y/z/v1.2.0": ["x/a.go"], "x/y/v1.2.0": ["x/y/z/w/a.go"], "x/v1.2.0": ["x/a.go"]}, "x/y/v1.2.0"),
    ("x/y/z/w@v1.2.0", {"x/y/z/v1.2.0": ["x/y/z/w/a.go"], "x/y/v1.2.0": ["x/y/z/w/a.go"], "x/v1.2.0": []}, "x/y/z/v1.2.0"),
    ("y/z/w@v1.2.0", {"y/z/v1.2.0": ["y/a.go"], "y/v1.2.0": ["y/a.go"]}, None),
    ("docs/gen@v1.0.0", {"docs/v1.0.0": ["go.mod", "docs/x.md"]}, None),
    ("docs/gen@v1.0.0", {"docs/v1.0.0": ["docs/go.mod", "docs/x.md"]}, None),
    # A module of version 2 on, in a folder named for it or not, and the package in a folder that leaves the number out.
    ("y/v2/z/v2@v2.1.0", {"v2.1.0": [], "y/v2.1.0": ["y/v2/go.mod", "y/v2/z/v2/a.go"]}, "y/v2.1.0"),
    ("y/v2/z/v2@v2.1.0", {"v2.1.0": [], "y/v2.1.0": ["y/go.mod", "y/z/v2/a.go"]}, "y/v2.1.0"),
    ("y/v2/z/v2@v2.1.0", {"v2.1.0": [], "y/v2.1.0": ["go.mod", "y/z/v2/a.go"]}, "v2.1.0"),
    # Another module's `go.mod` in the package's folder, or in one between it and the tag's: the package is that module's.
    ("s3/manager@v1.0.0", {"v1.0.0": [], "s3/v1.0.0": ["s3/go.mod", "s3/manager/go.mod", "s3/manager/a.go"]}, "v1.0.0"),
    ("y/z/w@v1.2.0", {"v1.2.0": [], "y/v1.2.0": ["y/go.mod", "y/z/go.mod", "y/z/w/a.go"]}, "v1.2.0"),
    ("y/v2/z/v2@v2.1.0", {"v2.1.0": [], "y/v2.1.0": ["y/v2/go.mod", "y/v2/z/go.mod", "y/v2/z/v2/a.go"]}, "v2.1.0"),
    ("y/z/w@v1.2.0", {"y/v1.2.0": ["y/go.mod", "y/z/go.mod", "y/z/w/a.go"]}, "y/v1.2.0"),
    # One above the tag's folder, below the package or beside them changes nothing.
    ("y/z/w@v1.2.0", {"v1.2.0": [], "y/v1.2.0": ["go.mod", "y/go.mod", "y/z/w/a.go", "y/z/w/x/go.mod", "y/zz/go.mod", "z/go.mod"]},
     "y/v1.2.0"),
    # A folder that holds Go files only further down is no package.
    ("y/z/w@v1.2.0", {"v1.2.0": [], "y/v1.2.0": ["y/go.mod", "y/z/w/x/a.go", "y/z/w/README.md"]}, "v1.2.0"),
    ("y/z/w@v1.2.0", {"y/v1.2.0": ["y/go.mod", "y/z/w/x/a.go"]}, "y/v1.2.0"),
    ("gopls/internal@v0.16.0", {"v0.16.0": [], "gopls/v0.16.0": ["gopls/go.mod", "gopls/internal/server/a.go"]}, "v0.16.0"),
    # The files at the folder's tag cannot be listed: the repository's own tag, the only other one, is read when it can be.
    ("y/z/w@v1.2.0", {"v1.2.0": [], "y/v1.2.0": None}, "v1.2.0"),
    ("y/z/w@v1.2.0", {"v1.2.0": [], "y/z/v1.2.0": None, "y/v1.2.0": IN_A_FOLDER}, "v1.2.0"),
    ("y/z/w@v1.2.0", {"v1.2.0": None, "y/v1.2.0": None}, None),
    ("y/z/w@v1.2.0", {"y/z/v1.2.0": None, "y/v1.2.0": IN_A_FOLDER}, None),
    ("y/z/w@v1.2.0", {"v1.2.0": None}, None),
    ("y/z/w@v1.2.0", {"v1.2.0": [], "y/z/w/v1.2.0": None}, None),
    # The folder's tag is the one the version alone finds, by the package's name: read as ever.
    ("foo/foo@v1.0.0", {"foo/v1.0.0": ["foo/x.go"]}, "foo/v1.0.0"),
    # The tag of the whole path is read as ever, whatever its files.
    ("op-node@v1.10.0", {"v1.10.0": ONE_MODULE, "op-node/v1.10.0": ONE_MODULE}, "op-node/v1.10.0"),
])
def test_a_folder_s_tag_needs_its_go_mod_and_the_package(probe, monkeypatch, path, tags, read):
    out = mod.ask_module_host(f"pkg.go.dev/github.com/acme/x/{path}")
    got = _tag_of_the_step(probe, monkeypatch, out, tags)
    assert (got and got[0]) == read
    if read == "v1.10.0":
        assert got[1] == "no tag op-node/rollup/v1.10.0; reading op-node/v1.10.0\nop-node/v1.10.0 is not known; reading v1.10.0"


@pytest.mark.parametrize("prefix, path, tags, read", [
    ("a.example/x", "y@v1.2.0", {"v1.2.0": [], "sdk/v1.2.0": ["sdk/go.mod", "sdk/y/a.go"]}, "sdk/v1.2.0"),
    ("a.example/x", "y@v1.2.0", {"sdk/v1.2.0": ["sdk/go.mod", "sdk/y/a.go"]}, "sdk/v1.2.0"),
    ("a.example/x", "y@v1.2.0", {"v1.2.0": [], "sdk/v1.2.0": ["sdk/y/a.go"]}, "v1.2.0"),
    ("a.example/x/v2", "y@v2.1.0", {"v2.1.0": [], "sdk/v2.1.0": ["sdk/go.mod", "sdk/y/a.go"]}, "sdk/v2.1.0"),
    ("a.example/x", "v2/y@v2.1.0", {"v2.1.0": [], "sdk/v2.1.0": ["sdk/v2/go.mod", "sdk/v2/y/a.go"]}, "sdk/v2.1.0"),
])
def test_the_folder_a_tag_names_has_the_tag_of_its_module(host, probe, monkeypatch, prefix, path, tags, read):
    host.answer = _page(_import(prefix, GH + "one", more=" sdk"))
    for page in ("", "pkg.go.dev/"):
        assert _tag_of_the_step(probe, monkeypatch, mod.ask_module_host(f"{page}{prefix}/{path}"), tags)[0] == read


@pytest.mark.parametrize("tags, read", [
    ({"v1.2.0": [], "y/z/v1.2.0": [], "y/v1.2.0": IN_A_FOLDER}, "v1.2.0"),
    ({"v1.2.0": [], "y/v1.2.0": IN_A_FOLDER}, "y/v1.2.0"),
    ({"y/z/v1.2.0": ["y/z/w/a.go"], "y/v1.2.0": IN_A_FOLDER}, "y/z/v1.2.0"),
    ({"y/v1.2.0": ["y/a.go"]}, None),
])
def test_a_listing_cut_short_proves_nothing(probe, monkeypatch, tags, read):
    """Without the file or the package in it, the repository's own tag is read, and no other folder's."""
    out = mod.ask_module_host("pkg.go.dev/github.com/acme/x/y/z/w@v1.2.0")
    got = _tag_of_the_step(probe, monkeypatch, out, tags, truncated=True)
    assert (got and got[0]) == read


@pytest.mark.parametrize("target, tags, read", [
    # The layouts of real repositories, by the tags their modules have.
    ("pkg.go.dev/github.com/aws/aws-sdk-go-v2/service/s3/types@v1.50.0", ["v1.50.0", "service/s3/v1.50.0"], "service/s3/v1.50.0"),
    ("pkg.go.dev/github.com/aws/aws-sdk-go-v2/service/s3@v1.50.0", ["v1.50.0", "service/s3/v1.50.0"], "service/s3/v1.50.0"),
    ("pkg.go.dev/github.com/googleapis/google-cloud-go/storage/apiv2@v1.40.0", ["storage/v1.40.0", "v0.112.0"], "storage/v1.40.0"),
    ("pkg.go.dev/github.com/fluxcd/helm-controller/api/v2@v1.0.0", ["v1.0.0", "api/v1.0.0"], "api/v1.0.0"),
    ("pkg.go.dev/github.com/envoyproxy/go-control-plane/envoy/config/core/v3@v1.32.0", ["v0.13.1", "envoy/v1.32.0"], "envoy/v1.32.0"),
    ("pkg.go.dev/github.com/acme/cloud-sdk/cloud/cvm/v20170312@v1.0.800", ["v1.0.800", "cloud/cvm/v1.0.800"], "cloud/cvm/v1.0.800"),
    # Two folders above the package have the tag: the nearer one's.
    ("pkg.go.dev/github.com/acme/x/y/z/w@v1.2.0", ["v1.2.0", "y/v1.2.0", "y/z/v1.2.0"], "y/z/v1.2.0"),
    # None has: the repository's own.
    ("pkg.go.dev/github.com/spf13/viper/internal/encoding@v1.18.0", ["v1.18.0", "remote/v1.18.0"], "v1.18.0"),
])
def test_the_step_reads_the_tag_of_the_nearest_module(probe, monkeypatch, target, tags, read):
    out = mod.ask_module_host(target)
    match, line = _tag_of_the_step(probe, monkeypatch, out, tags)
    assert (match, line) == (read, None if read == out["version_tag"] else f"no tag {out['version_tag']}; reading {read}")


def test_the_tag_found_says_which_folder_comes_first(probe, monkeypatch):
    """The path holds the version's number twice, and the repository a folder for each reading: the tag tells them apart."""
    files = ["foo/v2/a.go", "v2/foo/a.go", "v2/foo/go.mod"]
    out = mod.ask_module_host("pkg.go.dev/github.com/acme/x/v2/foo/v2@v2.1.0")
    assert out["fallbacks"] == [
        {"subdir": "foo/v2", "skill_name": "foo-v2", "version_tag": None, "module": "github.com/acme/x/v2"},
        {"subdir": "v2/foo", "skill_name": "foo", "version_tag": "v2/foo/v2.1.0", "module": "github.com/acme/x/v2/foo/v2"}]
    for tags, tag, folder in ((["v2.1.0", "v2/foo/v2.1.0"], "v2/foo/v2.1.0", ("v2/foo", "foo")),
                              (["v2.1.0"], "v2.1.0", ("foo/v2", "foo-v2"))):
        assert _tag_of_the_step(probe, monkeypatch, out, tags)[0] == tag
        assert _folder_of_the_step(out, files, tag) == folder
    # The folder of the whole path still comes before both.
    assert _folder_of_the_step(out, [*files, "v2/foo/v2/a.go"], "v2/foo/v2.1.0") == ("v2/foo/v2", "foo-v2")
    # Of three, the one in the middle.
    out = mod.ask_module_host("pkg.go.dev/github.com/acme/x/v2/a/v2/b/v2@v2.1.0")
    assert [entry["version_tag"] for entry in out["fallbacks"]] == [None, "v2/a/v2.1.0", "v2/a/v2/b/v2.1.0"]
    assert _folder_of_the_step(out, ["a/v2/b/v2/a.go", "v2/a/b/v2/a.go", "v2/a/v2/b/a.go"], "v2/a/v2.1.0") == ("v2/a/b/v2", "b-v2")


def test_two_parts_side_by_side_keep_a_tag_each(probe, monkeypatch):
    """Leaving either `v2` out gives one folder, and each has a tag of its own that leads to it."""
    out = mod.ask_module_host("pkg.go.dev/github.com/acme/x/v2/a/v2/v2@v2.1.0")
    assert [(entry["subdir"], entry["version_tag"]) for entry in out["fallbacks"]] == [
        ("a/v2/v2", None), ("v2/a/v2", "v2/a/v2.1.0"), ("v2/a/v2", "v2/a/v2/v2.1.0")]
    files = ["a/v2/v2/a.go", "v2/a/v2/a.go"]
    for tag, folder in (("v2/a/v2/v2.1.0", "v2/a/v2"), ("v2/a/v2.1.0", "v2/a/v2"), ("v2.1.0", "a/v2/v2")):
        assert _tag_of_the_step(probe, monkeypatch, out, [tag])[0] == tag
        assert _folder_of_the_step(out, files, tag)[0] == folder


@pytest.mark.parametrize("target, modules", [
    ("pkg.go.dev/github.com/jackc/pgx/v4/pgxpool", ["github.com/jackc/pgx/v4"]),
    ("pkg.go.dev/github.com/acme/x/v3/pkg/v4", ["github.com/acme/x/v3", "github.com/acme/x/v3/pkg/v4"]),
    ("pkg.go.dev/github.com/acme/x/y/v2@latest/z", ["github.com/acme/x/y/v2"]),
    ("pkg.go.dev/github.com/acme/x/v2", ["github.com/acme/x/v2"]),
])
def test_each_other_folder_names_its_module(target, modules):
    """Step 3 compares it with the go.mod it reads, whose `module` line has this form."""
    out = mod.ask_module_host(target)
    assert [(entry["module"], entry["version_tag"]) for entry in out["fallbacks"]] == [(module, None) for module in modules]


@pytest.mark.parametrize("target, asked, repository", [
    # A page that names its module: the module, whatever the host says for the package's own path.
    ("pkg.go.dev/a.example/x@v1.2.3/y", "/x", "one"),
    ("pkg.go.dev/a.example/x@latest/y/z", "/x", "one"),
    ("godoc.org/a.example/x@v1.2.3/y?tab=doc", "/x", "one"),
    # Any other path: that path alone.
    ("a.example/x/y", "/x/y", "two"),
    ("a.example/x/y@v1.2.3", "/x/y", "two"),
    ("pkg.go.dev/a.example/x/y@v1.2.3", "/x/y", "two"),
    ("a.example/x/y/z", "/x/y/z", None),
])
def test_the_host_is_asked_for_the_module_a_page_names(host, target, asked, repository):
    pages = {"/x": _import("a.example/x", GH + "one"), "/x/y": _import("a.example/x/y", GH + "two")}
    host.answer = lambda handler: _page(pages.get(handler.path.partition("?")[0], ""))(handler)
    out = mod.ask_module_host(target)
    assert [line for _, line, _ in host.asked] == [f"{asked}?go-get=1"]
    assert out["resolved_url"] == (GH + repository if repository else None)
    assert out["module_path"] == "a.example" + {"/x": "/x/y/z" if "/z" in target else "/x/y"}.get(asked, asked)


def test_a_tag_below_the_module_a_page_names_does_not_count(host):
    host.answer = _page(_import("a.example/x", GH + "one") + _import("a.example/x/y", GH + "two"))
    assert mod.ask_module_host("pkg.go.dev/a.example/x@v1.2.3/y")["resolved_url"] == GH + "one"
    assert mod.ask_module_host("a.example/x/y")["resolved_url"] == GH + "two"


def test_the_module_s_own_tag_comes_before_the_repository_s():
    """Quick Skill gives version_tag to the tag probe as --want: `v1.50.0` alone is the root module's tag."""
    spec_ = importlib.util.spec_from_file_location("skf_github_probe_module_host", SCRIPT.with_name("skf-github-probe.py"))
    probe = importlib.util.module_from_spec(spec_)
    spec_.loader.exec_module(probe)
    out = mod.ask_module_host("pkg.go.dev/github.com/aws/aws-sdk-go-v2/service/s3@v1.50.0/types")
    assert (out["subdir"], out["version_tag"]) == ("service/s3/types", "service/s3/v1.50.0")
    tags = json.dumps([{"name": name, "commit": {"sha": "a" * 40}} for name in ("v1.50.0", "service/s3/v1.50.0")])
    original, probe.Probe.gh_call = probe.Probe.gh_call, lambda *_: ("ok", tags)
    try:
        for wants, match in (([out["version_tag"]], "service/s3/v1.50.0"), ([], "v1.50.0")):
            assert probe.probe_tags("aws", "aws-sdk-go-v2", wants, 5, "v1.50.0", "types")["match"] == match
        # Without the module's own tag the probe gives the repository's: version_tag_required tells the step not to take it.
        assert out["version_tag_required"] is True
        assert probe.probe_tags("aws", "aws-sdk-go-v2", ["service/s4/v1.50.0"], 5, "v1.50.0", "types")["match"] == "v1.50.0"
    finally:
        probe.Probe.gh_call = original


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
    assert headers["Accept-Encoding"] == "identity"


def test_the_opener_checks_certificates_and_keeps_the_proxy(monkeypatch):
    monkeypatch.setenv("https_proxy", "http://proxy.a.example:3128")
    monkeypatch.setenv("no_proxy", "")
    handlers = mod._module_opener().handlers
    [tls] = [handler for handler in handlers if isinstance(handler, urllib.request.HTTPSHandler)]
    context = tls._context or ssl._create_default_https_context()  # None on Python 3.11: http.client makes the default one
    assert (context.verify_mode, context.check_hostname) == (ssl.CERT_REQUIRED, True)
    [proxy] = [handler for handler in handlers if isinstance(handler, urllib.request.ProxyHandler)]
    assert proxy.proxies["https"] == "http://proxy.a.example:3128"


def test_each_request_waits_no_longer_than_the_time_left(monkeypatch):
    waits = []

    class Opener:
        def open(self, _request, timeout):
            waits.append(timeout)
            raise OSError("refused")

    monkeypatch.setattr(mod, "_module_opener", Opener)
    for left in (5, -5):
        with pytest.raises(OSError, match="refused"):
            mod._module_page("https://a.example/x", time.monotonic() + left)
    assert 4 < waits[0] <= 5 and waits[1] == 0.01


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


def test_only_a_redirect_with_an_address_is_followed(host):
    for status, headers in ((302, []), (200, [("Location", "https://b.example/x")]), (404, [("Location", "/x")])):
        host.asked.clear()
        host.answer = _page(ZAP, status, headers)
        assert mod.ask_module_host("go.uber.org/zap")["status"] == "ok"
        assert len(host.asked) == 1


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


def test_the_command_ends_when_the_time_is_up(tmp_path):
    """Not only the function: the process does not wait for the request it gave up on."""
    (tmp_path / "target.txt").write_text("go.uber.org/zap", encoding="utf-8")
    run = f"""
import importlib.util, sys, time
spec = importlib.util.spec_from_file_location("resolver", {str(SCRIPT)!r})
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
mod.MODULE_ANSWER_SECONDS = 0.2
mod._module_page = lambda url, until: time.sleep(60)
sys.exit(mod.main(["ask-module-host", "--target-file", sys.argv[1]]))
"""
    done = subprocess.run([sys.executable, "-c", run, str(tmp_path / "target.txt")], capture_output=True, text=True, timeout=30)
    assert (done.returncode, json.loads(done.stdout)["reason"], done.stderr) == (1, "no-answer", "")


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


@pytest.mark.parametrize("encoding, reason", [
    ("gzip", "no-answer"), ("br", "no-answer"), ("identity, gzip", "no-answer"), ("identity", None), (" Identity ", None), ("", None)])
def test_a_compressed_page_is_no_answer(host, encoding, reason):
    host.answer = _page(ZAP, headers=[("Content-Encoding", encoding)])
    assert mod.ask_module_host("go.uber.org/zap")["reason"] == reason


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
    ("godoc.org/go.uber.org/zap", "go.uber.org/zap", None),
    ("https://www.godoc.org/go.uber.org/zap#Logger", "go.uber.org/zap", None),
    # A version in the middle of the page's path, or before a query or a fragment.
    ("pkg.go.dev/go.uber.org/zap@v1.27.0/zapcore", "go.uber.org/zap/zapcore", None),
    ("https://pkg.go.dev/go.uber.org/zap@v1.27.0/zapcore/?tab=doc#Core", "go.uber.org/zap/zapcore", None),
    ("https://pkg.go.dev/go.uber.org/zap@v1.27.0?tab=doc", "go.uber.org/zap", None),
    ("https://pkg.go.dev/go.uber.org/zap@v1.27.0#section-readme", "go.uber.org/zap", None),
    ("pkg.go.dev/go.uber.org/zap@latest/zapcore", "go.uber.org/zap/zapcore", "latest"),
    ("pkg.go.dev/go.uber.org/zap@master?tab=doc", "go.uber.org/zap", "master"),
])
def test_a_module_path_is_asked_for(asks, target, path, query):
    out = mod.ask_module_host(target)
    assert (out["module_path"], out["version_query"], out["reason"]) == (path, query, "no-github-repository")
    assert out["target_version"] == ("v1.27.0" if "@v1.27.0" in target else None)
    # A page with a package after its version names the module, which is what the host is asked for.
    assert asks == ["go.uber.org/zap" if re.search("@[^/?#]+/", target) else path]


@pytest.mark.parametrize("version", ["v0.0.0-20240119083558-1b970713d09a", "v1.2.4-0.20240119083558-1b970713d09a",
                                     "v1.2.3-pre.0.20240119083558-1b970713d09a"])
def test_the_version_of_a_commit_has_no_tag_to_look_for(asks, version):
    """A page that gave no version until now goes on, and says so. One at the end of a target is parse-target's to keep."""
    for target in (f"pkg.go.dev/golang.org/x/exp@{version}/slices", f"https://pkg.go.dev/golang.org/x/exp@{version}?tab=doc"):
        assert mod.parse_target(target)["target_version"] is None
        out = mod.ask_module_host(target)
        assert (out["target_version"], out["version_query"]) == (None, version)
        # `+incompatible` is Go's mark on such a version too.
        assert mod.ask_module_host(target.replace(version, f"{version}+incompatible")) == out
    out = mod.ask_module_host(f"golang.org/x/exp@{version}")
    assert (out["target_version"], out["version_query"]) == (version, None)


def test_a_page_that_shows_a_commit_s_version_gives_the_warning_to_record(host):
    host.answer = _page(_import("a.example/x", GH + "one"))
    version = "v0.0.0-20240119083558-1b970713d09a"
    for target, warning in (
        (f"pkg.go.dev/a.example/x@{version}/y",
         f"version_not_used: {version} is the version of a commit and has no tag; read the default branch"),
        ("pkg.go.dev/a.example/x@latest/y", None), ("a.example/x@master", None), ("pkg.go.dev/a.example/x@v1.2.3/y", None),
        (f"a.example/x@{version}", None),
    ):
        assert mod.ask_module_host(target)["warning"] == warning, target


@pytest.mark.parametrize("target", [
    # A scheme, a user, a port, a shortcut, or an address with a `:`.
    "https://go.uber.org/zap", "http://go.uber.org/zap", "https://gitlab.com/acme/widgets", "git@gitlab.com:acme/widgets",
    "gitlab:acme/widgets", "gitlab.com:acme/widgets", "git.example.com:3000/acme/widgets",
    # Characters and parts no module path has.
    "go.uber.org/zap?x=1", "go.uber.org/zap#x", "go.uber.org/za%70", "go.uber.org/a//b", "go.uber.org/../zap",
    "go.uber.org/...", "go.uber.org/z\u00e4p", "go.uber.org/za\\p", "go.uber.org/zap@", "go.uber.org/zap@v1/x",
    # No module's page: the site itself, the standard library, a search, or an `@` with no version or two.
    "pkg.go.dev/", "pkg.go.dev/net/http", "pkg.go.dev/net/http@go1.22.0", "pkg.go.dev/std", "godoc.org/net/http",
    "https://pkg.go.dev/search?q=go.uber.org/zap", "pkg.go.dev/go.uber.org/zap@", "pkg.go.dev/go.uber.org/zap@/zapcore",
    "pkg.go.dev/go.uber.org/zap@v1$/zapcore", "pkg.go.dev/go.uber.org/zap@v1.27.0/zapcore@v1.26.0",
    "pkg.go.dev/go.uber.org/zap@v1.27.0/a@b", "pkg.go.dev/@v1.27.0/zapcore",
    "go.uber.org/zap@v1.27.0@v1.26.0", "pkg.go.dev/go.uber.org/zap@v1.27.0@v1.26.0",
    # Only Go's own pages hold a version in the middle.
    "go.uber.org/zap@v1.27.0/zapcore", "a.pkg.go.dev/go.uber.org/zap@v1.27.0/zapcore",
    # Other kinds.
    "lodash", "tailscale.com", "acme/widgets", "https://github.com/acme/widgets", "com.google.guava:guava", "./go.uber.org/zap",
    "https://pypi.org/project/requests", "go.uber.org/zap k8s.io/client-go", "",
])
def test_no_host_is_asked_for_anything_else(asks, target):
    assert mod.ask_module_host(target) == {**NONE, "status": "none", "reason": "not-a-module-path"}
    assert asks == []


@pytest.mark.parametrize("target, repository, subdir, version", [
    ("pkg.go.dev/github.com/spf13/cobra", "spf13/cobra", None, None),
    ("https://pkg.go.dev/github.com/spf13/cobra", "spf13/cobra", None, None),
    ("https://pkg.go.dev/github.com/spf13/cobra/doc?tab=licenses", "spf13/cobra", "doc", None),
    ("pkg.go.dev/github.com/spf13/cobra@v1.8.0", "spf13/cobra", None, "v1.8.0"),
    ("pkg.go.dev/github.com/spf13/cobra@v1.8.0/doc", "spf13/cobra", "doc", "v1.8.0"),
    ("pkg.go.dev/github.com/jackc/pgx/v5@v5.5.0/pgxpool", "jackc/pgx", "v5/pgxpool", "v5.5.0"),
    ("pkg.go.dev/github.com/jackc/pgx/v5", "jackc/pgx", "v5", None),
    ("pkg.go.dev/github.com/spf13", None, None, None),
])
def test_go_s_page_of_a_github_path_names_the_repository_itself(asks, target, repository, subdir, version):
    out = mod.ask_module_host(target)
    assert (out["resolved_url"], out["reason"]) == (
        (f"https://github.com/{repository}", None) if repository else (None, "no-github-repository"))
    assert (out["subdir"], out["target_version"], asks) == (subdir, version, [])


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
    assert list(out) == ["status", "module_path", "resolved_url", "repo_owner", "repo_name", "subdir", "skill_name",
                         "fallbacks", "target_version", "version_tag", "version_tags", "needs_go_mod", "version_tag_required",
                         "version_query", "warning", "reason"]


def test_the_command_reads_the_target_from_a_file_alone(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", None)
    assert mod.main(["ask-module-host", "--target-file", str(tmp_path / "none.txt")]) == 2
    printed = capsys.readouterr()
    assert printed.out == "" and printed.err.startswith("skf-resolve-package: cannot read --target-file ")
    for argv in ([], ["--target", "go.uber.org/zap"], ["go.uber.org/zap"]):
        with pytest.raises(SystemExit) as exc:
            mod.main(["ask-module-host", *argv])
        assert exc.value.code == 2


def test_the_docstring_says_what_the_fields_hold():
    """The step's author reads the fields there: each sentence is one the tests above prove."""
    doc = " ".join(mod.__doc__.split())
    for sentence in (
        "From its version 2 on a module's path ends in `/v<N>`, for which a repository need not hold a folder, and a path alone does not "
        "say which `v<N>` part that is.",
        "So each entry leaves one such part out, N being 2 or higher, the first part of the path first: `v4/plugins/v4` gives "
        "`plugins/v4` and `v4/plugins`, `v5/pgxpool` gives `pgxpool`, and `v2` the root (null) under the repository's name. "
        "Two entries can name one folder (`v2/v2`).",
        'a list of {"subdir", "skill_name", "version_tag", "module"}, the last two being the tag in version_tags (null for the version '
        "itself) and the path of the module that has the package there.",
        "Empty when there is none, and for a version with `+incompatible` target_version: the version after an `@`, "
        "`+incompatible` dropped",
        "null for a module at the root, whose tag is the version, as is that of any version with `+incompatible`. Where the target does "
        "not name its module, the path up to the last part `fallbacks` leaves out stands for it, and without one the whole path",
        "ok: version_tag, then that version's tags for the folders above the package that can be its module, the nearest first: "
        "`service/s3/types/v1.50.0`, `service/s3/v1.50.0`, `service/v1.50.0`. With `fallbacks`, one for each part they leave out. "
        "Without, one for each folder of the path, but for those named for a major version; and none from version 2 on, whose module's "
        "path would end in `/v<N>`. Last, at any version, the one of the folder a go-import tag names, as the tag's prefix is a module's "
        "path. version_tag alone where the target names its module and for gopkg.in, whose modules lie at the root; empty where "
        "version_tag is null",
        "ok: {tag: [file, ...]} for each of version_tags after the first: a repository can tag a folder that is no module, so such a tag "
        "is the module's only when one of these files, the folder's `go.mod`, is in the repository at that tag, and the package too, "
        "with no other `go.mod` in its folder or in one between them. Two for a major version, which can have a folder of its own (`y/go.mod`, `y/v2/go.mod`). Else empty",
        "less `git+` and any login before its own host (the `git@` of `git@<host>:<path>` stays), and less a `<user>:<secret>@` in its "
        "path. In an address with a login too, that is one before a host, behind a scheme or within one part of the path; any other `:` "
        "with an `@` in a later part (`main:packages/@acme/ui`) stays, as does a user without a secret.",
        "no value holds a `?`, `&` or `=`, nor that of `root` a `:`,",
    ):
        assert doc.count(sentence) == 1, sentence


def test_parse_target_reads_these_targets_as_before():
    """The other callers of parse-target, Brief Skill among them, see no change."""
    for target, kind, name in (("pkg.go.dev/github.com/spf13/cobra", "other-host", "pkg.go.dev"),
                               ("go.uber.org/zap", "other-host", "go.uber.org"), ("gitlab.com:acme/widgets", "unparsed", None)):
        out = mod.parse_target(target)
        assert (out["kind"], out["host"]) == (kind, name)
