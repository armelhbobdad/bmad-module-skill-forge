"""skf-source-root.py and its callers: a published skill never names its author's home folder.

metadata.json, the provenance map and the audit's snapshot recorded `/home/<user>/...` as the source's folder, its
repository and its README. Each is now written relative to the project root, else as `~/...`, else absolute, and each
reader turns it back into the absolute path. The writers and the readers run here as the steps run them, on a source
inside the project, under the home folder, outside it and cloned from a remote.
"""

from __future__ import annotations

import importlib.util
import json
import ntpath
import os
import posixpath
import re
import subprocess
import sys
from pathlib import Path, PureWindowsPath

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPTS = REPO / "skills" / "bmod-skf" / "scripts"
DATE = "2026-10-01T00:00:00Z"
COMMIT = "0123456789abcdef0123456789abcdef01234567"
URL = "https://github.com/acme/demo"
KINDS = ("remote", "inside", "under-home", "outside", "file-url")  # the last: under home, named as `file:///...`
HOMES = ("jane", "jane doe", "zo\u00eb", "a~b", "~")


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_") + "_source_root_test", SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


mod = _load("skf-source-root")


def _home(monkeypatch, home: Path | str | None) -> None:
    for name in ("HOME", "USERPROFILE"):
        if home is None:
            monkeypatch.delenv(name, raising=False)
        else:
            monkeypatch.setenv(name, str(home))


# --------------------------------------------------------------------------
# the form
# --------------------------------------------------------------------------


class TestTheForm:
    @pytest.mark.parametrize("name", HOMES)
    def test_a_folder_under_home_is_recorded_without_its_name(self, tmp_path, monkeypatch, name):
        home, project = tmp_path / "homes" / name, tmp_path / "project"
        _home(monkeypatch, home)
        clone = home / ".skf" / "workspace" / "repos" / "github.com" / "acme" / "demo"
        recorded = mod.record(clone.as_posix(), project)
        assert recorded == "~/.skf/workspace/repos/github.com/acme/demo"
        assert mod.resolve(recorded, project) == clone.as_posix()
        assert (mod.record(home.as_posix(), project), mod.resolve("~", project)) == ("~", home.as_posix())
        beside = (home.parent / f"{name}x" / "lib").as_posix()
        assert mod.record(beside, project) == beside, "a folder whose name only starts with the home folder's"

    def test_a_folder_inside_the_project_is_relative_even_when_the_project_is_under_home(self, tmp_path, monkeypatch):
        _home(monkeypatch, tmp_path)
        project = tmp_path / "work" / "app"
        for folder, recorded in ((project / "vendor" / "zod", "vendor/zod"), (project, "."),
                                 (project / "~" / "lib", "./~/lib"), (project / "~", "./~"),
                                 (project / "~bob", "~bob")):
            assert mod.record(folder.as_posix(), project) == recorded
            assert mod.resolve(recorded, project) == folder.as_posix()
        assert mod.record((tmp_path / "work" / "lib").as_posix(), project) == "~/work/lib"
        # a first folder that reads as a drive or an address, which only POSIX allows
        for inside in ("C:/lib", "git@host:lib/x"):
            assert mod.record(f"/p/{inside}", "/p", posixpath) == f"./{inside}"
            assert mod.resolve(f"./{inside}", "/p", posixpath) == f"/p/{inside}"

    def test_a_relative_path_names_no_folder_without_the_project_root(self, tmp_path, monkeypatch):
        _home(monkeypatch, tmp_path)
        monkeypatch.chdir(tmp_path)
        (tmp_path / "vendor" / "zod").mkdir(parents=True)
        assert mod.resolve("vendor/zod") == mod.record("vendor/zod") == mod.record_repo("vendor/zod") == "vendor/zod"
        assert mod.record_repo("../zod") == "../zod"

    @pytest.mark.parametrize("value", ["https://github.com/acme/demo", "git@github.com:acme/demo.git",
                                       "ssh://git@host/acme/demo", "", "  ", None, 7, "C:/Users/jane/src"])
    def test_what_names_no_folder_here_stays_as_it_is(self, tmp_path, value):
        if os.name == "nt" and value == "C:/Users/jane/src":
            pytest.skip("a folder of this machine")
        assert mod.record(value, tmp_path) == value and mod.resolve(value, tmp_path) == value

    def test_a_path_outside_both_stays_absolute(self, tmp_path, monkeypatch):
        _home(monkeypatch, tmp_path / "home")
        shared = (tmp_path / "shared" / "lib").as_posix()
        assert mod.record(shared, tmp_path / "project") == shared == mod.resolve(shared, tmp_path / "project")

    def test_a_tilde_always_stays_below_the_home_folder(self, tmp_path, monkeypatch):
        _home(monkeypatch, tmp_path)
        assert mod.resolve("~//etc", "/p") == (tmp_path / "etc").as_posix()

    @pytest.mark.skipif(os.name == "nt", reason="HOME is the POSIX variable")
    @pytest.mark.parametrize("home", ["/", "", "jane"], ids=["root", "empty", "relative"])
    def test_a_home_that_names_no_home_folder_records_no_tilde(self, tmp_path, monkeypatch, home):
        monkeypatch.setenv("HOME", home)
        shared = (tmp_path / "shared" / "lib").as_posix()
        assert mod.record(shared, tmp_path / "project") == shared
        assert mod.resolve("~/lib", tmp_path) == ("~/lib" if home == "jane" else "/lib")
        for recorded in ("~/lib", "~", "file://~/lib"):  # the author's own run still needs it
            assert mod.record(recorded, tmp_path / "project") == recorded
            assert mod.record_repo(recorded, tmp_path / "project") == recorded

    def test_blanks_around_a_path_hide_no_home_folder(self, tmp_path, monkeypatch):
        _home(monkeypatch, tmp_path)
        lib = (tmp_path / "src" / "lib").as_posix()
        for value, form in ((f" {lib}", "~/src/lib"), (f"\t{lib}\n", "~/src/lib"), (f" file://{lib} ", "file://~/src/lib")):
            assert mod.record(value, tmp_path / "project") == form
        assert mod.record(" ", tmp_path) == " "

    @pytest.mark.skipif(os.name == "nt", reason="the account entry is POSIX's")
    def test_without_home_the_account_s_home_folder_is_used(self, monkeypatch):
        import pwd
        _home(monkeypatch, None)
        account = pwd.getpwuid(os.getuid()).pw_dir
        if not os.path.isabs(account) or account == "/":
            pytest.skip("this account has no home folder")
        assert mod.record(f"{account}/.skf/x", "/p") == "~/.skf/x"
        assert mod.resolve("~/.skf/x", "/p") == os.path.normpath(f"{account}/.skf/x")
        monkeypatch.setattr(os.path, "expanduser", lambda path: path)  # no account entry either
        assert mod.record(f"{account}/.skf/x", "/p") == f"{account}/.skf/x"
        assert mod.resolve("~/.skf/x", "/p") == "~/.skf/x"

    def test_a_link_counts_where_it_leads(self, tmp_path, monkeypatch):
        home, project = tmp_path / "home", tmp_path / "project"
        (home / "lib").mkdir(parents=True)
        (project / "vendor").mkdir(parents=True)
        links = tmp_path / "links"
        try:
            links.symlink_to(home, target_is_directory=True)
            (tmp_path / "same").symlink_to(project, target_is_directory=True)
        except OSError:
            pytest.skip("this system makes no links")
        _home(monkeypatch, home)
        assert mod.record((links / "lib").as_posix(), project) == "~/lib"
        assert mod.record((tmp_path / "same" / "vendor").as_posix(), project) == "vendor"
        _home(monkeypatch, links)
        assert mod.record((home / "lib").as_posix(), project) == "~/lib"

    @pytest.mark.parametrize("value, recorded, resolved", [
        (r"C:\Users\Zo\u00eb K\.skf\repos\a".replace(r"\u00eb", "\u00eb"), "~/.skf/repos/a", "C:/Users/Zo\u00eb K/.skf/repos/a"),
        ("c:/users/zo\u00eb k/a", "~/a", "C:/Users/Zo\u00eb K/a"),
        (r"D:\work\app\vendor\z", "vendor/z", "D:/work/app/vendor/z"),
        (r"d:\Work\App\vendor\z", "vendor/z", "D:/work/app/vendor/z"),
        (r"E:\shared\z", "E:/shared/z", "E:/shared/z"),
        (r"\\server\share\z", "//server/share/z", "//server/share/z"),
    ])
    def test_windows_with_the_project_on_another_drive_than_home(self, monkeypatch, value, recorded, resolved):
        monkeypatch.setenv("USERPROFILE", "C:\\Users\\Zo\u00eb K")
        assert mod.record(value, r"D:\work\app", ntpath) == recorded
        assert mod.resolve(recorded, r"D:\work\app", ntpath) == resolved
        assert mod.resolve(recorded.replace("/", "\\"), r"D:\work\app", ntpath) == resolved
        assert mod.record("file://" + value.replace("\\", "/"), r"D:\work\app", ntpath) == (
            "file://" + (f"./{recorded}" if recorded == "vendor/z" else recorded))
        if value[1] == ":" and recorded[0] in "~v":  # as a user writes it, with a third slash
            assert mod.record("file:///" + value.replace("\\", "/"), r"D:\work\app", ntpath).endswith(recorded)


class TestASourceRepo:
    @pytest.fixture()
    def project(self, tmp_path, monkeypatch):
        project = tmp_path / "project"
        for folder in ("vendor/zod", "zod"):
            (project / folder).mkdir(parents=True)
        _home(monkeypatch, tmp_path / "home")
        monkeypatch.chdir(project)
        return project

    @pytest.mark.parametrize("value", [URL, "acme/demo", "git@github.com:acme/demo.git", "github.com:acme/demo",
                                       "git@host:demo", "https://docs.acme.dev", "docs.acme.dev",
                                       "github.com/acme/demo", "file:///srv/demo", f" {URL} ", "", None, 7])
    def test_a_repository_or_a_site_stays_exactly_as_it_is(self, project, value):
        assert mod.record_repo(value, project) == value

    @pytest.mark.parametrize("write", [mod.record, mod.record_repo], ids=["source_root", "source_repo"])
    def test_a_file_url_never_names_the_home_folder(self, project, tmp_path, write):
        """Analyze Source takes one as a project path, so a brief, and then metadata.json, can hold it."""
        home = (tmp_path / "home").as_posix()
        top = "" if home.startswith("/") else "/"  # a URL names a drive as `/C:/`
        for start in (f"file://{top}", f"FILE://{top}", f"file://localhost{top}", f"file:{top}"):
            assert write(f"{start}{home}/src/lib", project) == "file://~/src/lib"
            assert write(f"{start}{project.as_posix()}/vendor/zod", project) == "file://./vendor/zod"
        assert mod.record_repo(f" file://{home}/src ", project) == "file://~/src"
        for recorded, path in (("file://~/src/lib", f"{home}/src/lib"), ("file://~", home),
                               ("file://./vendor/zod", f"{project.as_posix()}/vendor/zod"),
                               ("file://.", project.as_posix())):
            assert write(recorded, project) == recorded and mod.resolve(recorded, project) == f"file://{path}"
            assert write(f"file://{path}", project) == recorded
        shared = f"{top}{tmp_path.as_posix()}/shared"
        for url in ("file://host/share/lib", f"file:{shared}", f"file://{shared}", f"file://localhost{shared}"):
            assert write(url, project) == url == mod.resolve(url, project)

    def test_what_named_the_old_folder_of_a_moved_source_names_the_new_one(self, project):
        old, new = "/homes/jane/demo", "/srv/demo"
        for value, after in ((old, new), (f"{old}/", new), (f" {old} ", new), ("/homes/jane//demo/.", new),
                             (f"file://{old}", f"file://{new}"), (f"file:{old}", f"file://{new}"),
                             (f" FILE://{old}/ ", f"file://{new}"), (f"file://localhost{old}", f"file://{new}")):
            for files in (False, True):
                assert mod.moved(value, old, new, project, files) == after
                assert mod.moved(value, f"{old}/", f"{new}/", project, files) == after
        for value in (f"{old}-2", f"file://{old}-2", f"{old}/pkg", f"file://{old}/pkg", "/homes/jane", URL, "acme/demo",
                      "https://docs.example.com", None, "", [old]):
            assert mod.moved(value, old, new, project) == value
        for root in (None, "", " ", URL, "https://docs.example.com"):
            for value in (old, URL, "https://docs.example.com"):
                assert mod.moved(value, root, new, project) == value
        assert mod.moved(old, old, None, project) == old, "no --source-root"
        assert mod.moved(".", "", new) == "."
        assert mod.moved(old, old, "/", project) == "/"
        assert mod.moved(old, old, "new/demo", project) == (project / "new" / "demo").as_posix()

    def test_a_document_in_the_moved_folder_follows_it(self, project):
        old, new = "/homes/jane b/demo", "/srv/demo"
        for value, after in ((f"file://{old}/README.md", "README.md"), ("file:///homes/jane%20b/demo/a%20b.md", "a b.md"),
                             (f"file://{old}/a%20b.md", "a%20b.md")):
            assert mod.moved(value, old, new, project, files=True) == f"file://{new}/{after}"
        for value in (f"file://{old}-2/README.md", f"{URL}/README.md"):
            assert mod.moved(value, old, new, project, files=True) == value

    def test_a_moved_folder_is_found_by_the_folder_not_by_its_spelling(self, project, monkeypatch):
        assert mod.moved("file:///homes/jane%20b/demo", "/homes/jane b/demo", "/srv/demo", project) == "file:///srv/demo"
        assert mod.moved("/homes/jane%20b/demo", "/homes/jane b/demo", "/srv/demo", project) == "/homes/jane%20b/demo"
        beside = project.parent / "gone"
        assert mod.moved("../gone", str(beside), "/srv/demo", project) == "/srv/demo"
        for recorded in ("acme/demo", str(project / "acme" / "demo")):
            assert mod.moved("./acme/demo", recorded, "/srv/demo", project) == "/srv/demo"
            assert mod.moved("acme/demo", recorded, "/srv/demo", project) == "acme/demo", "the GitHub repository"
        for home in ("/", "", "C:\\"):  # with an empty one, SKF knows no home folder on Windows
            monkeypatch.setenv("HOME", home)
            monkeypatch.setenv("USERPROFILE", home)
            assert mod.moved("~/src/demo", "~/src/demo", "/srv/demo", project) == "/srv/demo"
            assert mod.moved("file://~/src/demo", "~/src/demo", "/srv/demo", project) == "file:///srv/demo"
            for value, after in (("~/src/demo", "D:/demo"), ("file://~/src/demo", "file://D:/demo")):
                assert mod.moved(value, "~/src/demo", "D:/demo", "C:/work", pathmod=ntpath) == after
                assert mod.moved(value, "~/src/demo2", "D:/demo", "C:/work", pathmod=ntpath) == value

    @pytest.mark.parametrize("value", [
        "C:/Users/alice/src/demo", "c:\\users\\ALICE\\src\\demo\\", "file://C:/Users/alice/src/demo",
        "file:///C:/Users/alice/src/demo", "file:///c:/users/alice/src/demo/", "file://localhost/C:/Users/alice/src/demo",
        "file:/C:/Users/alice/src/demo"])
    def test_a_moved_folder_on_windows(self, monkeypatch, value):
        monkeypatch.setenv("USERPROFILE", "C:\\Users\\bob")
        old, start = "C:/Users/alice/src/demo", "file://" if value.startswith("file") else ""
        for new in ("D:/src/demo", "D:\\src\\demo", PureWindowsPath("D:/src/demo")):
            there = mod.moved(value, old, new, "C:/work", pathmod=ntpath)
            assert there == mod.record_repo(there, "C:/work", ntpath) == f"{start}D:/src/demo"
        assert mod.moved(value, old, "D:/", "C:/work", pathmod=ntpath) == f"{start}D:/"
        for other in ("C:/Users/alice/src/demo2", "file:///C:/Users/alice/src/demo2", "C:/Users/alice/src/demo/pkg"):
            assert mod.moved(other, old, "D:/src/demo", "C:/work", pathmod=ntpath) == other
        url = "file:///C:/USERS/alice/src/demo/docs/Read%20Me.md"
        assert mod.moved(url, old, "D:\\src", "C:/work", True, ntpath) == "file://D:/src/docs/Read%20Me.md"

    def test_a_moved_folder_of_a_windows_server(self):
        for value in ("//srv/alice/demo", "\\\\SRV\\alice\\demo", "file://srv/alice/demo"):
            there = mod.moved(value, "//srv/alice/demo", "D:/demo", "C:/work", pathmod=ntpath)
            assert there == ("file://D:/demo" if value.startswith("file") else "D:/demo")
        there = mod.moved("file://C:/demo", "C:/demo", "//srv/bob/demo", "C:/work", pathmod=ntpath)
        assert mod._file_path(there, ntpath) == "//srv/bob/demo"

    def test_which_recorded_value_holds_an_absolute_path(self):
        for value in ("/srv/x", "C:/x", "//srv/x", "file:///srv/x", "file://C:/x", "file:/srv/x", "FILE://LOCALHOST/srv/x",
                      "file://srv/alice/x"):
            assert mod.is_absolute(value), value
        for value in ("vendor/x", ".", "./x", "~", "~/x", "file://~/x", "file://./x", URL, "git@host:x", "acme/x", None):
            assert not mod.is_absolute(value), value

    def test_a_percent_encoded_file_url_is_the_folder_it_names(self, project, tmp_path, monkeypatch):
        home = tmp_path / "zo\u00eb k"
        for name in ("my lib", "100%25", "100%"):
            (home / name).mkdir(parents=True)
        _home(monkeypatch, home)
        encoded = f"file://{tmp_path.as_posix()}/zo%C3%AB%20k/my%20lib"
        assert mod.record_repo(encoded, project) == "file://~/my lib"
        assert mod.record_repo(f"file://{home.as_posix()}/100%25", project) == "file://~/100%25", "a name on disk"
        assert mod.record_repo(f"file://{home.as_posix()}/gone%20x", project) == "file://~/gone%20x"

    def test_a_windows_share_is_a_home_folder_too(self, monkeypatch):
        monkeypatch.setenv("USERPROFILE", r"\\srv\homes\jane")
        for url in ("file://srv/homes/jane/lib", "file:////srv/homes/jane/lib"):
            assert mod.record_repo(url, r"D:\work\app", ntpath) == "file://~/lib"
        assert mod.resolve("file://~/lib", r"D:\work\app", ntpath) == "file:////srv/homes/jane/lib"

    def test_git_is_never_given_a_recorded_file_url(self, project):
        """skf-source-tree.py, which every step that fetches a source_repo runs, reads each form as a local source."""
        tree = _load("skf-source-tree")
        for url in ("file:///home/jane/src", "file://~/src", "file://./vendor/zod", "file://."):
            assert tree.parse_remote(url) is None

    def test_a_folder_named_as_an_address_is_the_folder(self, project, tmp_path, monkeypatch):
        """A Go workspace's `github.com/acme/demo` folder of the project is recorded as a folder, in a form no step
        reads as a repository. From another folder the words name the repository, as `vendor/zod` does."""
        (project / "github.com" / "acme" / "demo").mkdir(parents=True)
        assert mod.record_repo("github.com/acme/demo", project) == "./github.com/acme/demo"
        assert _load("skf-source-tree").parse_remote("./github.com/acme/demo") is None
        monkeypatch.chdir(tmp_path)
        for value in ("github.com/acme/demo", "vendor/zod"):
            assert mod.record_repo(value, project) == value

    def test_every_spelling_of_one_folder_has_one_form(self, project, tmp_path):
        """Two spellings of one folder are one source: an older skill's absolute path, the recorded form and what
        the user types. A path inside the project starts with `./`: `vendor/zod` alone is a GitHub repository."""
        lib, zod = tmp_path / "home" / "src" / "lib", project / "vendor" / "zod"
        lib.mkdir(parents=True)
        for value in (lib.as_posix(), "~/src/lib", "~/src/lib/", f" {lib.as_posix()} "):
            assert mod.record_repo(value, project) == "~/src/lib"
        for value in (zod.as_posix(), "vendor/zod", "./vendor/zod", "vendor/../vendor/zod"):
            assert mod.record_repo(value, project) == "./vendor/zod"
        for value, form in (("zod", "./zod"), (project.as_posix(), "."), (".", "."), ("..", tmp_path.as_posix())):
            assert mod.record_repo(value, project) == form
        assert mod.record_repo([URL, lib.as_posix()], project) == [URL, "~/src/lib"]

    @pytest.mark.skipif(os.name == "nt", reason="Windows allows no `:` in a name")
    def test_the_test_for_a_repository_is_skf_source_tree_s(self, project, monkeypatch):
        """A folder of the project named as an address is a repository to every other step, so to the record too."""
        (project / "github.com:acme" / "demo").mkdir(parents=True)
        assert mod.record_repo("github.com:acme/demo", project) == "github.com:acme/demo"
        monkeypatch.setattr(mod, "_SOURCE_TREE", None)
        monkeypatch.setattr(mod, "__file__", str(project / "alone.py"))
        assert mod.record_repo(URL, project) == URL, "a URL needs no helper beside this one"
        with pytest.raises(ImportError, match="skf-source-tree.py"):
            mod.record_repo("acme/demo", project)

    def test_the_recorded_form_is_never_read_as_a_repository(self, project, tmp_path, monkeypatch):
        """The test is skf-source-tree.py's own, asked on a machine that holds none of the folders."""
        tree = _load("skf-source-tree")
        forms = [mod.record_repo(v, project) for v in ("vendor/zod", "zod", ".", (tmp_path / "home/a/b").as_posix())]
        monkeypatch.chdir(tmp_path)
        assert forms == ["./vendor/zod", "./zod", ".", "~/a/b"]
        assert [tree.parse_remote(form) for form in forms] == [None] * 4
        assert tree.parse_remote("vendor/zod") is not None, "the bare form would be read from github.com"


# --------------------------------------------------------------------------
# the command the steps run
# --------------------------------------------------------------------------


# --------------------------------------------------------------------------
# A text: the project root as `.`, the home folder as `~`
# --------------------------------------------------------------------------


@pytest.mark.parametrize("text, short", [
    ("in /home/zo\u00eb k/a.py", "in ~/a.py"), ("'/home/zo\u00eb k'", "'~'"), ("see /home/zo\u00eb k.", "see ~."),
    ("/home/zo\u00eb k/work/app/b.py: no", "./b.py: no"), ("(/home/zo\u00eb k/work/app)", "(./)"), ("no /home/zo\u00eb k/work/app.", "no ./."),
    ("/home/zo\u00eb k/work/app.old/x", "~/work/app.old/x"), ("/home/zo\u00eb k/work/app-2/x", "~/work/app-2/x"),
    ("/home/zo\u00eb k/work/app.-x", "~/work/app.-x"), ("/home/zo\u00eb k/work/apple", "~/work/apple"),
    ("file:///home/zo\u00eb k/a", "file://~/a"), ('"/home/zo\\u00eb k/a"', '"~/a"'), ("failed\\n/home/zo\u00eb k/a", "failed\\n~/a"),
    ("/home/zo\u00eb   k/a", "~/a"), ("/home/zo\u00eb k/a /home/zo\u00eb k/b", "~/a ~/b"), ("a\\t/home/zo\u00eb k\\r/home/zo\u00eb k/a", "a\\t~\\r~/a"),
    ("/home/zo\u00eb\\ k/a", "~/a"), ("file:///home/zo%C3%AB%20k/a%20b", "file://~/a%20b"), ("/home/zo%c3%ab k/work/app", "./"),
    ("-d @/home/zo\u00eb k/a.json </home/zo\u00eb k/b>", "-d @~/a.json <~/b>"),
    *((text, text) for text in ("/home/zo\u00eb k.bak/x", "/home/zo\u00eb ks/x", "/home/zo\u00eb k-2", "/srv/home/zo\u00eb k/x",
                                "https://h.io/home/zo\u00eb k/x", "../home/zo\u00eb k", "~/home/zo\u00eb k", "/Home/Zo\u00eb K/x",
                                "/home/other/x", "/opt/lib", "a-/home/zo\u00eb k/x", "/home/zo\u00eb k.-x", "https://h.io//home/zo\u00eb k/x",
                                "/home/zo\u00eb%2Bk/x", "/home/zo\\u00ebk/x", "/home/zo\u00eb \\k/x"))])
def test_a_folder_of_this_machine_is_shortened_as_a_whole_path_only(monkeypatch, text, short):
    monkeypatch.setattr(posixpath, "expanduser", lambda _path: "/home/zo\u00eb k")
    monkeypatch.setattr(posixpath, "realpath", lambda path, **_: path)
    monkeypatch.setattr(posixpath, "abspath", lambda path: path)
    assert mod.without_folders(text, "/home/zo\u00eb k/work/app", posixpath) == short


@pytest.mark.parametrize("home, text, short", [
    ("C:\\Users\\Zo\u00eb K", text, short) for text, short in (
        ("in C:\\Users\\Zo\u00eb K\\a.py", "in ~\\a.py"), ("'C:\\\\Users\\\\Zo\u00eb K\\\\a.py'", "'~\\\\a.py'"),
        ("c:/users/zo\u00eb k/a", "~/a"), ("/c/Users/Zo\u00eb K/a", "~/a"), ("\\c\\Users\\Zo\u00eb K\\a", "~\\a"),
        ("file:///C:/Users/Zo\u00eb K/a", "file:///~/a"), ("D:\\Work\\app\\b.py", ".\\b.py"), ("d:/work/app", "./"), ("no D:\\work\\app.", "no ./."),
        ("in \\\\?\\C:\\Users\\Zo\u00eb K\\a", "in ~\\a"), ("'\\\\\\\\.\\\\D:\\\\work\\\\app\\\\a'", "'.\\\\a'"), ("'//c//Users//Zo\u00eb K//a'", "'~//a'"),
        ("file:///C:/Users/Zo%C3%AB%20K/a", "file:///~/a"), ("file:///d/work/app/a", "file://./a"),
        ("/d/work/app/b.py", "./b.py"), ("failed\\nC:\\Users\\Zo\u00eb K\\a", "failed\\n~\\a"),
        *((text, text) for text in ("D:\\work\\apple", "E:\\Users\\Zo\u00eb K\\a", "D:\\srv\\C\\Users\\Zo\u00eb K", "D:\\\\srv\\\\C\\\\Users\\\\Zo\u00eb K",
                                    "C:\\Users\\Zo\u00eb Kay\\a", "C:\\Users\\Zo\u00eb K.old")))
] + [("\\\\srv\\home$\\jane", text, short) for text, short in (
        ("in \\\\srv\\home$\\jane\\a", "in ~\\a"), ("//SRV/home$/jane/a", "~/a"),
        ("\\\\srv\\home$\\janet\\a", "\\\\srv\\home$\\janet\\a"))] + [
    ("C:\\jane", "-d @C:\\jane\\a", "-d @~\\a")])
def test_a_windows_folder_is_shortened_in_every_form(monkeypatch, home, text, short):
    """A drive, either separator, doubled by repr() and JSON, another letter case, Git Bash's drive, and a share."""
    monkeypatch.setattr(ntpath, "expanduser", lambda _path: home)
    monkeypatch.setattr(ntpath, "realpath", lambda path, **_: path)
    assert mod.without_folders(text, "D:\\work\\app", ntpath) == short


@pytest.mark.parametrize("text, short", [
    ("cannot read /app/src/a.py", "cannot read ./src/a.py"), ("'/app/a.py' (/app)", "'./a.py' (./)"), ("file:///app/a.mjs", "file://./a.mjs"),
    ("open '/root/.skf/lib'", "open '~/.skf/lib'"), ("file:///root/x", "file://~/x"),
    *((text, text) for text in ("import { auth } from '@/app/auth'", "https://app/docs", "https://h.io//app/x", "packages/*/app",
                                "**/app/**", "{a,b}/app/x.ts", "(group)/app/page.tsx", "[id]/app/page.tsx", "</app>", "^/app/",
                                "\\/app/", "**/root/**", "@/root/x", "https://root/x"))])
def test_a_folder_of_one_level_is_no_part_of_a_glob_an_alias_or_an_address(monkeypatch, text, short):
    """A project at /app and HOME=/root, as in a container."""
    monkeypatch.setattr(posixpath, "expanduser", lambda _path: "/root")
    monkeypatch.setattr(posixpath, "realpath", lambda path, **_: path)
    assert mod.without_folders(text, "/app", posixpath) == short


@pytest.mark.parametrize("prefix", ["\\\\?\\", "\\\\.\\"])
def test_a_windows_folder_written_word_for_word_is_shortened(monkeypatch, prefix):
    """The realpath of Windows can keep the prefix, and a drive in it is no pattern."""
    monkeypatch.setattr(ntpath, "expanduser", lambda _path: "C:\\Users\\jane")
    monkeypatch.setattr(ntpath, "realpath", lambda path, **_: prefix + path.removeprefix(prefix))
    for project in (prefix + "D:\\work\\app", "D:\\work\\app"):
        text = f"D:\\work\\app\\a {prefix}D:\\work\\app\\a C:\\Users\\jane\\b {prefix}C:\\Users\\jane\\b"
        assert mod.without_folders(text, project, ntpath) == ".\\a .\\a ~\\b ~\\b"
    volume = f"{prefix}Volume{{1a(2}}\\work"  # no drive letter: found as it is written
    assert mod.without_folders(f"{volume}\\a", volume, ntpath) == ".\\a"


@pytest.mark.parametrize("home, text", [("/home/a  b", "in /home/a b/x and /home/a  b"), ("/home/\udce9t", "in /home/\udce9t/x and /home/\udce9t")])
def test_a_home_folder_with_two_blanks_or_no_utf_8_name_is_shortened(monkeypatch, home, text):
    """The report joins the blanks of a line, and Linux takes any bytes for a name."""
    monkeypatch.setattr(posixpath, "expanduser", lambda _path: home)
    monkeypatch.setattr(posixpath, "realpath", lambda path, **_: path)
    assert mod.without_folders(text, None, posixpath) == "in ~/x and ~"


@pytest.mark.parametrize("home", ["/", "~", "C:\\"])
def test_a_root_or_no_home_folder_shortens_nothing(monkeypatch, home):
    module = ntpath if home == "C:\\" else posixpath
    monkeypatch.setattr(module, "expanduser", lambda _path: home)
    monkeypatch.setattr(module, "realpath", lambda path, **_: path)
    text = "/etc/x ~/y /~/z a / b C:\\Users\\jane C:\\ or \\"
    assert mod.without_folders(text, None, module) == text == mod.without_folders(text, home, module)


def test_a_folder_behind_a_link_is_shortened_by_both_of_its_paths(tmp_path, monkeypatch):
    real, link = tmp_path / "disk" / "jane", tmp_path / "home"
    real.mkdir(parents=True)
    try:
        link.symlink_to(real, target_is_directory=True)
    except OSError:
        pytest.skip("no link can be made here")
    monkeypatch.setenv("HOME", str(link))
    monkeypatch.setenv("USERPROFILE", str(link))
    assert mod.without_folders(f"{link / 'a'} {os.path.realpath(real / 'b')}", None) == f"~{os.sep}a ~{os.sep}b"
    monkeypatch.setenv("HOME", str(tmp_path / "other"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "other"))
    monkeypatch.chdir(link)
    for project in (str(link), "."):
        text = f"{link / 'a'} {os.path.realpath(real / 'b')}"
        # Windows keeps the link in the current folder's path; elsewhere `.` is the folder the link leads to.
        known = project != "." or os.getcwd() == str(link)
        assert mod.without_folders(text, project) == (f".{os.sep}a .{os.sep}b" if known else f"{link / 'a'} .{os.sep}b")


def _as(monkeypatch, pathmod, home: str) -> None:
    """The rules for made-up folders: a home folder, and paths that are not on this disk."""
    monkeypatch.setattr(pathmod, "expanduser", lambda _path: home)
    monkeypatch.setattr(pathmod, "realpath", lambda path, **_: path)
    monkeypatch.setattr(mod, "home_folder", lambda _pathmod=None: home.replace("\\", "/") if pathmod is ntpath else home)


@pytest.mark.parametrize("text, short", [
    ("/home/jane/work/app/skills/zod/4.1.0/zod", "skills/zod/4.1.0/zod"), ("/home/jane/work/app", "."),
    ("/home/jane/work/app/~/x", "./~/x"), ("/home/jane/.skf/lib", "~/.skf/lib"), ("/home/jane", "~"),
    ("/home/jane/work/app/a,/home/jane/b", "a,~/b"), ("/home/jane/work/app/a.ts:12", "a.ts:12"),
    ("/home/jane/my notes/a.md", "~/my notes/a.md"), ("/home/jane/work/app/my notes/a.md", "./my notes/a.md"),
    ("could not write /home/jane/work/app/skills/zod/SKILL.md", "could not write ./skills/zod/SKILL.md"),
    ("/home/jane/work/app/a\n/home/jane/b", "./a\n~/b"), ("/home/jane/work/app//skills/", "skills"),
    ("/home/jane/work/app/skills/../a", "a"), ("/home/jane/work/app/../b", "~/work/b"),
    *((text, text) for text in ("https://h.io/home/jane/x", "/home/janet/x", "/home/janet", "/srv//skills/", "/srv/skills", "*/app",
                                "~/x", "~/x/../y", "skills/zod", "skills/zod/", "./a/../b", "", "/"))])
def test_a_value_of_a_saved_file_reads_as_an_output_path_does(monkeypatch, text, short):
    """A path alone takes the recorded form, one in a sentence keeps the words around it; any other text stays."""
    _as(monkeypatch, posixpath, "/home/jane")
    assert mod.in_file(text, "/home/jane/work/app", posixpath) == short


@pytest.mark.parametrize("text, short", [
    ("C:\\Users\\jane\\work\\app\\skills\\zod", "skills/zod"), ("c:/users/jane/work/app/skills/zod", "skills/zod"),
    ("C:\\Users\\jane\\.skf\\lib", "~/.skf/lib"), ("no C:\\Users\\jane\\work\\app\\a.md", "no .\\a.md"),
    ("D:\\shared\\skills", "D:\\shared\\skills"), ("C:\\Users\\janet\\a", "C:\\Users\\janet\\a")])
def test_a_value_of_a_saved_file_on_windows(monkeypatch, text, short):
    _as(monkeypatch, ntpath, "C:\\Users\\jane")
    assert mod.in_file(text, "C:\\Users\\jane\\work\\app", ntpath) == short


def test_a_path_alone_is_found_behind_a_third_link(tmp_path, monkeypatch):
    """The project is given by its own path and the value by another link to it: outputs[].path is found so too."""
    _home(monkeypatch, tmp_path / "jane")
    (tmp_path / "disk" / "app" / "skills").mkdir(parents=True)
    try:
        (tmp_path / "other").symlink_to(tmp_path / "disk", target_is_directory=True)
    except OSError:
        pytest.skip("no link can be made here")
    project, text = tmp_path / "disk" / "app", str(tmp_path / "other" / "app" / "skills")
    assert mod.in_file(text, project) == "skills"
    assert mod.in_file(f"no {text}", project) == f"no {text}", "in a sentence such a link is not followed"


def test_a_blank_in_the_folder_s_own_name_does_not_make_a_path_a_sentence(monkeypatch):
    """The blank goes with the folder: what is left of the path is one word, and reads as outputs[].path does."""
    _as(monkeypatch, posixpath, "/home/jane doe")
    assert [mod.in_file(text, "/home/jane doe/my app", posixpath) for text in (
        "/home/jane doe/my app/skills/zod", "/home/jane doe/.skf/lib", "no /home/jane doe/my app/skills")] == [
        "skills/zod", "~/.skf/lib", "no ./skills"]


@pytest.mark.parametrize("error", [ValueError("embedded null byte"), OSError(36, "File name too long")])
def test_a_text_the_system_refuses_as_a_path_stays_a_text(tmp_path, monkeypatch, error):
    """Which text it refuses, and with which error, is the system's own matter: Windows takes a NUL here."""
    _home(monkeypatch, tmp_path / "jane")
    asked = []

    def refuse(text, *_args):
        asked.append(text)
        raise error

    monkeypatch.setattr(mod, "record", refuse)
    outside, inside = str(tmp_path / "srv"), os.path.join(tmp_path, "jane", "a", "..", "b")
    assert [mod.in_file(text, tmp_path / "app") for text in (outside, inside)] == [outside, os.path.join("~", "a", "..", "b")]
    assert asked == [outside, inside]


def test_a_path_that_is_a_link_keeps_its_own_name(tmp_path, monkeypatch):
    """Skill Forge's `active` names a version folder by a link. The project is opened through a link here, and the value
    is given by the folder's own path, as a helper that resolves the project root prints it."""
    _home(monkeypatch, tmp_path / "jane")
    version = tmp_path / "disk" / "app" / "skills" / "zod" / "1.0.0"
    version.mkdir(parents=True)
    (tmp_path / "jane").mkdir()
    try:
        (tmp_path / "opened").symlink_to(tmp_path / "disk" / "app", target_is_directory=True)
        (version.parent / "active").symlink_to(version, target_is_directory=True)
        (tmp_path / "jane" / "zod").symlink_to(version, target_is_directory=True)
    except OSError:
        pytest.skip("no link can be made here")
    project, own = tmp_path / "opened", os.path.realpath(version.parent)
    for text in (os.path.join(own, "active"), str(project / "skills" / "zod" / "active")):
        assert mod.in_file(text, project) == "skills/zod/active"
    assert mod.in_file(str(tmp_path / "jane" / "zod"), project) == "~/zod"


def test_a_text_longer_than_any_path_is_not_looked_up_on_the_disk(monkeypatch, cpu_growth):
    """A dump of data can start with `/`: each of its thousands of folders would be looked for."""
    assert cpu_growth(lambda length: mod.in_file("/a" * (length // 2), "/srv/app"), 5_000, 40_000) < 24
    monkeypatch.setattr(mod, "record", lambda *_args: "asked")
    _as(monkeypatch, posixpath, "/home/jane")
    at, over = "/" + "a" * 4095, "/" + "a" * 4096
    assert [mod.in_file(text, "/home/jane/work/app", posixpath) for text in (at, over)] == ["asked", over]
    assert mod.in_file("/home/jane/work/app" + over, "/home/jane/work/app", posixpath) == "." + over


def test_without_a_project_only_the_home_folder_is_shortened(monkeypatch):
    _as(monkeypatch, posixpath, "/root")
    assert [mod.in_file(text, None, posixpath) for text in ("/app/a", "/root/a", "no /root/a")] == ["/app/a", "~/a", "no ~/a"]
    # A project of one level, as in a container: a route reads as a path. The module docstring names this limit.
    assert [mod.in_file(text, "/app", posixpath) for text in ("GET /app/users returns 404", "/app/users", "/apps/x")] == [
        "GET ./users returns 404", "users", "/apps/x"]


def _cli(home: Path | None, project: Path, script: str, *args, stdin: str = "", extra_env: dict | None = None):
    env = {k: v for k, v in os.environ.items() if k not in ("HOME", "USERPROFILE", "SKF_WORKSPACE")}
    if home is not None:
        env.update(HOME=str(home), USERPROFILE=str(home))
    env.update(extra_env or {})
    return subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)], input=stdin, capture_output=True,
                          text=True, encoding="utf-8", timeout=120, check=False, cwd=project, env=env)


def _ok(proc: subprocess.CompletedProcess) -> dict:
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return json.loads(proc.stdout)


class TestTheResolveCommand:
    def _resolve(self, tmp_path, data, *args) -> subprocess.CompletedProcess:
        (tmp_path / "project").mkdir(exist_ok=True)
        path = tmp_path / "metadata.json"
        path.write_bytes(data if isinstance(data, bytes) else json.dumps(data).encode("utf-8"))
        return _cli(tmp_path / "zo\u00eb", tmp_path / "project", "skf-source-root.py", "resolve", "--metadata", path, *args)

    def test_it_prints_the_absolute_path_and_changes_nothing(self, tmp_path):
        home, project, other = tmp_path / "zo\u00eb", tmp_path / "project", tmp_path / "other"
        old = (home / ".skf" / "a").as_posix()
        inside, beside = f"{project.as_posix()}/vendor/a", f"{other.as_posix()}/vendor/a"
        for recorded, args, resolved, short in (
                ("~/.skf/a", (), old, "~/.skf/a"), (old, (), old, "~/.skf/a"), (URL, (), URL, URL),
                (f"{URL.replace('://', '://jane:s3cret@')}", (), f"{URL.replace('://', '://jane:s3cret@')}", URL),
                ("vendor/a", (), inside, "vendor/a"), (inside, (), inside, "vendor/a"), (beside, (), beside, beside),
                ("vendor/a", ("--project-root", other), beside, "vendor/a"),
                (beside, ("--project-root", other), beside, "vendor/a")):
            out = _ok(self._resolve(tmp_path, {"source_root": recorded}, *args))
            assert out == {"status": "ok", "source_root": resolved, "recorded": recorded, "short": short}
            assert json.loads((tmp_path / "metadata.json").read_bytes()) == {"source_root": recorded}
        # the step copies the path into its next command, so a letter is printed as it is, never as an escape
        assert "zo\u00eb" in self._resolve(tmp_path, {"source_root": "~/a"}).stdout

    @pytest.mark.parametrize("data", [{}, {"source_root": None}, {"source_root": " "}, {"source_root": {"a": 1}}])
    def test_no_source_root_is_null(self, tmp_path, data):
        assert _ok(self._resolve(tmp_path, data)) == {"status": "ok", "source_root": None, "recorded": None, "short": None}

    @pytest.mark.parametrize("error", [OSError("no such share"), ValueError("embedded null byte")])
    def test_a_path_the_system_cannot_look_up_has_no_short_form(self, tmp_path, monkeypatch, capsys, error):
        """An unreachable share or a NUL character: which of them fails depends on the system, so it is raised here."""
        def fail(*_args):
            raise error

        (tmp_path / "metadata.json").write_text(json.dumps({"source_root": f"{tmp_path.as_posix()}/a"}), encoding="utf-8")
        monkeypatch.setattr(mod, "record", fail)
        assert mod.main(["resolve", "--metadata", str(tmp_path / "metadata.json")]) == 0
        out = json.loads(capsys.readouterr().out)
        assert out["short"] is None and out["recorded"] == out["source_root"] == f"{tmp_path.as_posix()}/a"

    @pytest.mark.skipif(os.name == "nt", reason="Windows cuts or refuses such a path by its own rules")
    def test_a_path_with_a_nul_character_is_printed(self, tmp_path):
        assert _ok(self._resolve(tmp_path, {"source_root": "/a\0b"}))["recorded"] == "/a\0b"

    @pytest.mark.parametrize("data", [b"{", b"[]", b"\xff"])
    def test_a_metadata_json_it_cannot_read_is_one_error_line(self, tmp_path, data):
        proc = self._resolve(tmp_path, data)
        assert (proc.returncode, proc.stdout) == (1, "")
        assert proc.stderr.startswith("error: ") and proc.stderr.count("\n") == 1

    @pytest.mark.parametrize("fields", [
        {"version": "1.0.0-rc.1+b5", "source_ref": "@scope/pkg@1.0.0", "source_commit": "0" * 40},
        {"version": "2.0 (beta)", "source_ref": "livekit/v0.7.42", "source_commit": "local"},
        {"version": None, "source_ref": None, "source_commit": None}, {"version": 1, "source_ref": ["'"]},
        {"source_ref": {"a": "v1.0.0", "b": None}, "source_commit": {"a": "0" * 40}},
        {"source_ref": "the user's local copy", "source_commit": "v1`0", "version": "1.0.0$HOME"},
        {"source_ref": {"a": "v1.0.0", "b": "v1.0.0'x"}}, {"description": "It's `$HOME`"}])
    def test_what_the_other_fields_hold_stops_nothing(self, tmp_path, fields):
        """`resolve` gives the source root alone, whatever the other fields hold."""
        assert _ok(self._resolve(tmp_path, {"source_root": URL, **fields}))["source_root"] == URL


# --------------------------------------------------------------------------
# every writer, then every reader
# --------------------------------------------------------------------------


class Forge:
    """A project, a home folder and one source of `kind`, and the files the workflows write for a skill of it."""

    def __init__(self, root: Path, kind: str, home: str = "jane doe", workspace: str | None = None):
        self.kind, self.project, self.home = kind, root / "project", root / "homes" / home
        self.env = {} if workspace is None else {"SKF_WORKSPACE": str(
            self.home / workspace if workspace == "under home" else root / workspace)}
        shared = Path(self.env.get("SKF_WORKSPACE") or self.home / ".skf" / "workspace")
        self.source = {"remote": shared / "repos" / "github.com" / "acme" / "demo",
                       "inside": self.project / "vendor" / "demo", "under-home": self.home / "src" / "demo",
                       "outside": root / "shared" / "demo", "file-url": self.home / "src" / "demo"}[kind]
        for rel, data in {"pkg/api.py": "def parse(text):\n    return text\n", "README.md": "# demo\n",
                          "bin/run.sh": "#!/bin/sh\necho run\n"}.items():
            (self.source / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.source / rel).write_bytes(data.encode("utf-8"))
        self.repo = {"remote": URL, "file-url": f"file://{self.source.as_posix()}"}.get(kind, self.source.as_posix())
        self.ref = "v1.0.0" if kind == "remote" else "local"
        self.package = self.project / "skills" / "demo" / "1.0.0" / "demo"
        self.forge = self.project / "forge-data" / "demo" / "1.0.0"
        for folder in (self.package / "scripts", self.forge, self.project / "run"):
            folder.mkdir(parents=True, exist_ok=True)
        active = self.package.parent.parent / "active"
        try:
            active.symlink_to("1.0.0", target_is_directory=True)
        except OSError:
            pytest.skip("this system makes no links, so a skill has no active version")
        (self.package / "SKILL.md").write_bytes(b"---\nname: demo\ndescription: Parses text.\n---\n\n# demo\n")
        (self.package / "scripts" / "run.sh").write_bytes((self.source / "bin/run.sh").read_bytes())

    def run(self, script: str, *args, stdin: str = "") -> subprocess.CompletedProcess:
        return _cli(self.home, self.project, script, *args, stdin=stdin, extra_env=self.env)

    def ok(self, script: str, *args, stdin: str = "") -> dict:
        return _ok(self.run(script, *args, stdin=stdin))

    @property
    def metadata(self) -> Path:
        return self.package / "metadata.json"

    @property
    def map(self) -> Path:
        return self.forge / "provenance-map.json"

    def create(self) -> None:
        """Create Skill's writes: the map, the stats, metadata.json, its doc_sources and the upstream license."""
        run = self.project / "run"
        inventory, brief, detected, stats = (run / n for n in ("inventory.json", "skill-brief.yaml", "detected.json",
                                                               "stats.json"))
        brief.write_text(f"name: demo\nversion: 1.0.0\nsource_repo: {json.dumps(self.repo)}\nlanguage: python\n"
                         "description: Parses text.\nforge_tier: Quick\ncreated: 2026-10-01\ncreated_by: test\n"
                         "scope:\n  type: full-library\n  include: []\n  exclude: []\n  notes: none\n", encoding="utf-8")
        detected.write_text(json.dumps({"scripts_inventory": [
            {"name": "run.sh", "source_file": "bin/run.sh", "purpose": "runner", "content_hash": "sha256:aa",
             "confidence": "T1-low", "lines": 2, "size_flag": None}], "assets_inventory": []}), encoding="utf-8")
        helper = "skf-extraction-inventory.py"
        self.ok(helper, "init", "--inventory", inventory, "--skill", "demo", "--mode", "source", "--tier", "Quick",
                "--detected", detected)
        self.ok(helper, "add", "--inventory", inventory, "--field", "exports", stdin=json.dumps([
            {"export_name": "parse", "export_type": "function", "source_file": "pkg/api.py", "source_line": 1,
             "signature": "def parse(text)", "params": ["text"], "return_type": None, "language": "python"}]))
        self.ok(helper, "set", "--inventory", inventory, stdin=json.dumps({"run": {
            "source_ref": self.ref, "source_commit": COMMIT, "resolved_source_path": self.source.as_posix(),
            "version": "1.0.0"}}))
        root = ("--project-root", self.project)
        self.ok(helper, "provenance", "--inventory", inventory, "--target", self.map, *root,
                stdin=json.dumps({"source_repo": self.repo}))
        proc = self.run("skf-render-metadata-stats.py", self.map, "-o", stats, stdin=json.dumps(
            {"exports_public_api": 1, "exports_internal": 0, "scripts": [{"file": "scripts/run.sh"}], "assets": []}))
        assert proc.returncode == 0, proc.stderr
        self.ok(helper, "metadata", "--inventory", inventory, "--brief", brief, "--stats", stats, "--skf-root",
                self.project / "_bmad" / "skf", "--target", self.metadata, *root,
                stdin=json.dumps({"language": "python", "qmd_version": None}))
        if self.kind != "remote":  # a remote's README is a page of github.com
            self.ok("skf-detect-docs.py", "record-sources", self.metadata, "--source-repo", self.repo, "--ref", "local",
                    "--local-root", self.source)
        self.ship()

    def ship(self) -> dict:
        return self.ok("skf-upstream-license.py", "ship", "--package", self.package, "--source-root", self.source)

    def update(self, package: dict, provenance: dict, moved: Path | None = None) -> tuple[dict, dict]:
        """(metadata.json, map) an update without a change writes over the ones given, with `moved` as its
        --source-root; `warnings` holds what the two calls warn of a path. The license step comes after it, and not
        at all under a drift override."""
        run = self.project / "run"
        old, lists, stats = run / "old-map.json", run / "lists.json", run / "update-stats.json"
        old.write_text(json.dumps(provenance), encoding="utf-8")
        self.metadata.write_text(json.dumps(package), encoding="utf-8")
        root = ("--project-root", self.project, *(("--source-root", moved) if moved else ()))
        applied = self.ok("skf-build-change-manifest.py", "apply", "--update-type", "full", "--provenance-map", old,
                          "--skill-name", "demo", "--generation-date", DATE, "--confidence-tier", "Quick",
                          "--manual-sections-preserved", 0, "--metadata-in", self.metadata, "--lists-out", lists,
                          *root, "-o", self.map)
        rows = json.loads(lists.read_bytes())
        proc = self.run("skf-render-metadata-stats.py", self.map, "-o", stats, stdin=json.dumps(
            {"exports_public_api": 1, "exports_internal": 0, "scripts": rows["scripts"], "assets": rows["assets"]}))
        assert proc.returncode == 0, proc.stderr
        written = self.ok("skf-build-change-manifest.py", "metadata", "--metadata", self.metadata, "--lists", lists,
                          "--stats", stats, "--skill-md", self.package / "SKILL.md", "--version", "1.0.0",
                          "--generation-date", DATE, "--skf-root", self.project / "_bmad" / "skf", *root)
        self.warnings = [w for out in (applied, written) for w in out["warnings"] if "absolute path" in w]
        return json.loads(self.metadata.read_bytes()), json.loads(self.map.read_bytes())

    def snapshot(self) -> dict:
        out = self.forge / "extraction-snapshot.json"
        self.ok("skf-extraction-snapshot.py", "build", "--source-root", self.source, "--tier", "Quick", "--date", DATE,
                "--project-root", self.project, "-o", out)
        return json.loads(out.read_bytes())

    def quick(self) -> dict:
        return self.ok("skf-render-quick-metadata.py", "--project-root", self.project, stdin=json.dumps(
            {"name": "demo", "language": "python", "source_repo": self.repo, "source_root": self.source.as_posix()}))

    def expected(self) -> str:
        return {"remote": "~/.skf/workspace/repos/github.com/acme/demo", "inside": "vendor/demo",
                "outside": self.source.as_posix()}.get(self.kind, "~/src/demo")

    def expected_repo(self) -> str:
        return {"remote": URL, "inside": "./vendor/demo", "file-url": "file://~/src/demo"}.get(self.kind, self.expected())

    def as_14_1(self, data: dict) -> dict:
        """`data` with the absolute paths SKF 14.1 recorded."""
        out = {**data, "source_repo": self.repo}
        if "source_root" in out:
            out["source_root"] = self.source.as_posix()
        if "doc_sources" in out:
            out["doc_sources"] = [{**e, "url": f"file://{self.source.as_posix()}/README.md"} for e in out["doc_sources"]]
        if "upstream_files" in out:
            out["upstream_files"] = {**out["upstream_files"], "source_repo": self.repo}
        return out


def _strings(value):
    if isinstance(value, dict):
        for key, item in value.items():
            yield from (str(key), *_strings(item))
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _strings(item)
    elif isinstance(value, str):
        yield value


def _names_home(forge: Forge, value) -> list[str]:
    home = forge.home.as_posix()
    return [text for text in _strings(value) if home in text.replace("\\", "/")]


class TestNoWriterRecordsTheHomeFolder:
    """Every string of every file the writers leave, not the fields known to hold a path: a new one is caught."""

    @pytest.fixture(params=KINDS)
    def forge(self, request, tmp_path):
        return Forge(tmp_path, request.param)

    def _check_files(self, forge: Forge) -> None:
        files = [p for top in (forge.package, forge.forge) for p in top.rglob("*") if p.is_file()]
        assert {"metadata.json", "provenance-map.json", "SKILL.md"} <= {p.name for p in files}
        for path in files:
            text = path.read_text(encoding="utf-8")
            found = _names_home(forge, json.loads(text) if path.suffix == ".json" else text)
            assert not found, f"{path.name} names the home folder: {found}"

    def test_create_skill(self, forge):
        forge.create()
        self._check_files(forge)
        metadata, provenance = (json.loads(p.read_bytes()) for p in (forge.metadata, forge.map))
        repo = forge.expected_repo()
        assert metadata["source_root"] == forge.expected()
        assert metadata["source_repo"] == provenance["source_repo"] == metadata["upstream_files"]["source_repo"] == repo
        if forge.kind != "remote":
            [readme] = metadata["doc_sources"]
            assert (readme["url"], readme["detected_via"]) == (
                f"file://{repo.removeprefix('file://')}/README.md", "readme_always")
            assert readme["content_hash"], "the recorded URL was read back and hashed"

    def test_quick_skill_and_the_audit_snapshot(self, forge):
        metadata, snapshot = forge.quick(), forge.snapshot()
        assert not _names_home(forge, metadata) and not _names_home(forge, snapshot)
        assert metadata["source_root"] == snapshot["source_root"] == forge.expected()

    def test_update_skill_over_a_package_of_14_1(self, forge):
        """The update that rewrites an older package's files leaves no home folder in them, and changes nothing else
        than it does over the recorded form."""
        forge.create()
        forge.ship()
        metadata, provenance = (json.loads(p.read_bytes()) for p in (forge.metadata, forge.map))
        assert metadata["upstream_files"]["source_repo"] == metadata["source_repo"]
        old = (forge.as_14_1(metadata), {**forge.as_14_1(provenance), "source_root": forge.source.as_posix()})
        assert bool(_names_home(forge, old)) is (forge.kind in ("remote", "under-home", "file-url")), "the case names the folder"
        written = forge.update(*old)
        self._check_files(forge)
        assert len(forge.warnings) == (2 if forge.kind == "outside" else 0), "one a call, where a path stays absolute"
        readme = [entry["url"] for entry in metadata.get("doc_sources", [])]
        assert len(readme) == (forge.kind != "remote")
        assert [entry["url"] for entry in written[0].get("doc_sources", [])] == readme, "as Create Skill recorded it"
        assert written == forge.update(metadata, {**provenance, "source_root": forge.expected()})

    def test_a_source_that_moved_is_followed_from_every_form_of_its_path(self, forge):
        """The form this release records, and the URL a browser or a file manager gives for the folder
        (`file:///C:/Users/jane%20doe/src/demo`), which the folder's own name does not hold."""
        if forge.kind == "remote":
            return  # it takes no --source-root
        forge.create()
        metadata, provenance = (json.loads(p.read_bytes()) for p in (forge.metadata, forge.map))
        there = forge.home / "new" / "demo"
        there.parent.mkdir(parents=True)
        forge.source.rename(there)
        plain = forge.kind != "file-url"
        for repo, start in ((metadata["source_repo"], "" if plain else "file://"), (forge.source.as_uri(), "file://")):
            old = {**metadata, "source_repo": repo, "upstream_files": {**metadata["upstream_files"], "source_repo": repo}}
            moved, moved_map = forge.update(old, {**provenance, "source_repo": repo}, there)
            assert (moved["source_root"], moved["source_repo"], moved["upstream_files"]["source_repo"], moved_map[
                "source_repo"]) == ("~/new/demo", *(f"{start}~/new/demo",) * 3)
            assert [entry["url"] for entry in moved["doc_sources"]] == ["file://~/new/demo/README.md"]
            assert forge.warnings == []

    def test_an_update_under_another_home_folder(self, forge):
        """Only the home folder of whoever runs the update is known. Named as --source-root, the folder the source
        moved to replaces the old one in every field; what stays absolute is named in one warning a call."""
        forge.create()
        metadata, provenance = (json.loads(p.read_bytes()) for p in (forge.metadata, forge.map))
        document = {"url": "file:///srv/notes.md", "detected_via": "brief_doc_urls"}
        old = forge.as_14_1(metadata)
        old = {**old, "doc_sources": [*old.get("doc_sources", []), document]}, {
            **forge.as_14_1(provenance), "source_root": forge.source.as_posix()}
        author, forge.home = forge.home, forge.home.parent / "joe"
        there = forge.home / "src" / "demo"
        there.mkdir(parents=True)
        kept, kept_map = forge.update(*old)
        inside = forge.kind == "inside"
        assert (kept["source_root"], kept_map["source_root"]) == (
            (forge.expected(),) * 2 if inside else (forge.source.as_posix(),) * 2)
        fields = ["source_root"] * (not inside) + ["source_repo", "upstream_files.source_repo"] * (
            forge.kind not in ("inside", "remote")) + ["doc_sources[].url"]
        assert forge.warnings[-1].startswith(f"metadata: {', '.join(fields)} still hold")
        assert len(forge.warnings) == (1 if inside else 2)
        if forge.kind == "remote":  # Update Skill takes no --source-root for one; `apply` gets the tree of the run
            for root in (forge.source.as_posix(), URL):  # a clone, or the URL a Quick tier skill records
                assert forge.update({**old[0], "source_root": root}, {**provenance, "source_root": root}, there)[1] == {
                    **kept_map, "source_root": root}
            return
        moved, moved_map = forge.update(*old, there)
        repo = "file://~/src/demo" if forge.kind == "file-url" else "~/src/demo"
        assert (moved["source_root"], moved["source_repo"], moved["upstream_files"]["source_repo"],
                moved_map["source_root"], moved_map["source_repo"]) == ("~/src/demo", repo, repo, "~/src/demo", repo)
        assert [e["url"] for e in moved["doc_sources"]] == ["file://~/src/demo/README.md", document["url"]]
        assert author.as_posix() not in json.dumps([moved, moved_map])
        [warning] = forge.warnings
        assert warning.startswith("metadata: doc_sources[].url still holds an absolute path")
        no_root = {k: v for k, v in old[1].items() if k != "source_root"}
        assert "source_root" not in forge.update(old[0], no_root, there)[1], "a map of this release has none"
        forge.update(old[0], {**no_root, "source_repo": [URL, old[0]["source_repo"]]}, there)
        assert forge.warnings[0].startswith("provenance: source_repo still holds") is not inside, "one of a list"

    def test_an_update_with_no_home_folder_keeps_the_recorded_one(self, tmp_path):
        """A container whose user has no account entry runs with HOME=/: `/.skf/...` would name no folder anywhere."""
        forge = Forge(tmp_path, "remote")
        forge.create()
        package = tuple(json.loads(p.read_bytes()) for p in (forge.metadata, forge.map))
        forge.home = "/"
        assert forge.update(*package)[0]["source_root"] == forge.expected() == package[0]["source_root"]

    def test_the_license_warning_names_the_source_not_a_folder_of_the_run(self, forge):
        forge.create()
        [warning] = forge.ship()["warnings"]
        assert f"up to the top of the source ({forge.expected_repo()} at commit {COMMIT})" in warning
        assert not _names_home(forge, warning)


def test_a_document_of_the_brief_keeps_its_url(tmp_path):
    """A docs-only skill cites the documents its brief lists, and the next comparison reads them by URL."""
    forge = Forge(tmp_path, "under-home")
    forge.create()
    metadata, provenance = (json.loads(p.read_bytes()) for p in (forge.metadata, forge.map))
    cited = {"url": f"file://{forge.home.as_posix()}/doc.md", "detected_via": "brief_doc_urls", "content_hash": None,
             "recorded_at": DATE}
    written, _ = forge.update({**metadata, "doc_sources": [cited]}, provenance)
    assert written["doc_sources"] == [cited]


class TestEveryReaderTakesBothForms:
    """What a reader prints for the recorded form is what it prints for the absolute path of 14.1."""

    def _read(self, forge: Forge) -> dict:
        skills, package = forge.project / "skills", forge.metadata
        data = json.loads(package.read_bytes())
        root = ("--project-root", forge.project)
        resolved = forge.ok("skf-source-root.py", "resolve", "--metadata", package, *root)
        enumerated = forge.ok("skf-enumerate-stack-skills.py", "enumerate", skills)
        [entry] = enumerated["skills"]
        drift = forge.run("skf-check-workspace-drift.py", resolved["source_root"], "--pinned-commit", COMMIT,
                          "--workflow", "test-skill")
        out = {
            "resolve": resolved["source_root"],
            "baseline": forge.ok("skf-load-provenance.py", "baseline", "--metadata", package, "--provenance-map", forge.map,
                                 "--current-tier", "Quick", "--now", DATE, *root),
            "normalize": forge.ok("skf-load-provenance.py", "normalize", forge.map, "--now", DATE, *root),
            "enumerate": {k: entry[k] for k in ("source_repo", "source_repo_basename", "source_root",
                                                "source_root_basename")},
            "classify": forge.ok("skf-source-tree.py", "classify", "--source-repo", data["source_repo"],
                                 "--source-root", resolved["source_root"]),
            "drift": (drift.returncode, json.loads(drift.stdout)),
            "completeness": forge.run("skf-verify-provenance-completeness.py", "verify", forge.map).stdout,
        }
        if "doc_sources" in data:
            docs = forge.ok("skf-detect-docs.py", "compare-hashes", package)
            out["docs"] = (docs["stats"], [len(docs[k]) for k in ("changed", "unchanged", "fetch_failed")])
        for spelling in (forge.repo, data["source_repo"]):
            [match] = forge.ok("skf-skill-inventory.py", skills, "--match-target", spelling)["matches"]
            out[f"match {'given' if spelling == forge.repo else 'recorded'}"] = match["match_reason"]
        return out

    @pytest.mark.parametrize("kind, home, workspace", [
        *((kind, "jane doe", None) for kind in KINDS),
        *(("remote", name, None) for name in ("zo\u00eb", "a~b", "~")),
        ("remote", "jane doe", "under home"), ("remote", "jane doe", "elsewhere")])
    def test_the_results_are_those_of_the_absolute_path(self, tmp_path, kind, home, workspace):
        forge = Forge(tmp_path, kind, home, workspace)
        forge.create()
        # the top level of a map an older version wrote holds the source root too
        metadata, provenance = (json.loads(p.read_bytes()) for p in (forge.metadata, forge.map))
        forge.map.write_text(json.dumps({**provenance, "source_root": metadata["source_root"]}), encoding="utf-8")
        before = [p.read_bytes() for p in (forge.metadata, forge.map)]
        new = self._read(forge)
        assert [p.read_bytes() for p in (forge.metadata, forge.map)] == before, "a reader writes nothing"
        for path in (forge.metadata, forge.map):
            path.write_text(json.dumps(forge.as_14_1(json.loads(path.read_bytes()))), encoding="utf-8")
        before = [p.read_bytes() for p in (forge.metadata, forge.map)]
        old = self._read(forge)
        assert [p.read_bytes() for p in (forge.metadata, forge.map)] == before, "nor over a package of 14.1"
        new.setdefault("match recorded", "both")
        old.setdefault("match recorded", "both")
        assert new == old
        assert new["resolve"] == new["baseline"]["source_root"] == new["normalize"]["source_root"] == forge.source.as_posix()
        assert new["enumerate"]["source_root_basename"] == new["enumerate"]["source_repo_basename"] == "demo"
        assert new["match given"] == "both"
        if kind != "remote":
            assert new["docs"][1] == [0, 1, 0], "the README is read through its recorded URL"
        elif workspace != "elsewhere":
            assert metadata["source_root"].startswith("~/")

    def test_a_package_on_another_machine_names_that_user_s_own_workspace(self, tmp_path):
        forge = Forge(tmp_path, "remote")
        forge.create()
        theirs = tmp_path / "homes" / "joe"
        out = _ok(_cli(theirs, forge.project, "skf-source-root.py", "resolve", "--metadata", forge.metadata))
        assert out["source_root"] == (theirs / ".skf/workspace/repos/github.com/acme/demo").as_posix()
        found = _ok(_cli(theirs, forge.project, "skf-source-tree.py", "classify", "--source-repo", URL,
                         "--source-root", out["source_root"]))
        assert (found["remote"], Path(found["clone"]), found["usable"]) == (True, Path(out["source_root"]), False), (
            "Update Skill reads a fresh copy, as it does for a clone of its own that is gone")

    def test_a_match_of_14_1_is_still_a_match(self, tmp_path, monkeypatch):
        """Two spellings of one repository match whatever folders the project holds."""
        (tmp_path / "acme" / "demo").mkdir(parents=True)
        monkeypatch.chdir(tmp_path)
        entry = {"name": "other", "metadata": {"source_repo": "acme/DEMO"}}
        [match] = _load("skf-skill-inventory").compute_matches([entry], "acme/demo")
        assert match["match_reason"] == "url"

    def test_the_two_fetches_of_a_document_read_one_file(self, tmp_path, monkeypatch):
        _home(monkeypatch, tmp_path)
        (tmp_path / "doc.md").write_text("x")
        docs = _load("skf-detect-docs")
        digest, reason = docs._fetch_and_hash_reason("file://~/doc.md")
        assert digest == docs._fetch_and_hash("file://~/doc.md") is not None and reason is None

    def test_a_source_at_the_project_root_keeps_its_name(self, tmp_path, monkeypatch):
        """Recorded as `.`, it is still the repository Verify Stack and Refine Architecture look for."""
        monkeypatch.chdir(tmp_path)
        enumerate_skills = _load("skf-enumerate-stack-skills")
        fields = enumerate_skills.metadata_fields({"source_repo": ".", "source_root": "."})
        name = tmp_path.name.lower()
        assert (fields["source_repo_basename"], fields["source_root_basename"]) == (name, name)
        url = f"file://{tmp_path.as_posix()}"
        fields = enumerate_skills.metadata_fields({"source_repo": url, "source_root": url})
        assert (fields["source_repo"], fields["source_root"]) == ("file://.", url)
        assert (fields["source_repo_basename"], fields["source_root_basename"]) == (name, name)

    def test_the_completeness_check_reads_the_source_a_map_records(self, tmp_path, monkeypatch):
        verifier = _load("skf-verify-provenance-completeness")
        (tmp_path / "src" / "demo").mkdir(parents=True)
        _home(monkeypatch, tmp_path)
        for recorded in ("~/src/demo", (tmp_path / "src" / "demo").as_posix()):
            assert verifier.resolve_source_root({"source_root": recorded}, None) == tmp_path / "src" / "demo"
        assert verifier.resolve_source_root({"source_root": "~/gone"}, None) is None

    def test_the_snapshot_looks_for_the_pinned_commit_in_the_recorded_folder(self, tmp_path, monkeypatch):
        """Beside the tree it reads, the snapshot reads the folder --source-path names, whatever its form."""
        _home(monkeypatch, tmp_path)
        monkeypatch.chdir(tmp_path)
        source = tmp_path / "src" / "demo"
        source.mkdir(parents=True)
        snapshot, seen = _load("skf-extraction-snapshot"), []
        build = snapshot.build
        monkeypatch.setattr(snapshot, "build", lambda *a, **k: seen.append(k["recorded_root"]) or build(*a, **k))
        for recorded in (source.as_posix(), "~/src/demo", "demo", None):
            args = ["build", "--source-root", str(source), "--tier", "Quick", "--date", DATE, "-o", str(tmp_path / "s.json"),
                    "--project-root", str(tmp_path / "src"), *(("--source-path", recorded) if recorded else ())]
            assert snapshot.main(args) == 0
        assert seen == [source, source, source, None]

    def test_the_drift_checks_take_a_typed_tilde(self, tmp_path):
        forge = Forge(tmp_path, "under-home")
        subprocess.run(["git", "init", "-q", str(forge.source)], check=True, timeout=60)
        for args in (("{}", "--pinned-commit", COMMIT, "--workflow", "test-skill"),
                     ("upstream", "--source-root", "{}", "--baseline-commit", COMMIT, "--baseline-ref", "main")):
            typed, absolute = (forge.run("skf-check-workspace-drift.py", *(a.format(source) for a in args))
                               for source in ("~/src/demo", forge.source.as_posix()))
            assert (typed.returncode, typed.stderr) == (absolute.returncode, absolute.stderr) == (0, "")
            assert typed.stdout == absolute.stdout


# --------------------------------------------------------------------------
# the steps
# --------------------------------------------------------------------------


class TestTheSteps:
    def test_every_step_that_writes_passes_the_project_root(self):
        calls = {
            "skf-create-skill/references/compile.md": ("{extractionInventoryHelper} provenance --inventory",
                                                       "{extractionInventoryHelper} metadata --inventory"),
            "skf-quick-skill/references/compile.md": ("{quickMetadataRenderer} --input",),
            "skf-quick-skill/references/write-and-validate.md": ("{quickMetadataRenderer} --input",),
            "skf-update-skill/references/write.md": ("{buildChangeManifestHelper} apply",),
            "skf-update-skill/references/write-metadata.md": ("{buildChangeManifestHelper} metadata",),
            "skf-audit-skill/references/re-index.md": ("{extractionSnapshotHelper} build",),
        }
        for rel, needles in calls.items():
            text = (REPO / "skills" / rel).read_text(encoding="utf-8").replace("\\\n", " ")
            for needle in needles:
                [call] = [line for line in text.splitlines() if line.strip().startswith(f"uv run {needle}")
                          and "--add-entries" not in line]
                assert '--project-root "{project-root}"' in call, (rel, needle)

    def test_the_overview_of_a_skill_gives_no_local_path(self):
        """SKILL.md is the one shipped file a model writes the source into, from the brief's own words."""
        text = (SCRIPTS / "shared" / "references" / "compile-assembly-rules.md").read_text(encoding="utf-8")
        [line] = [row for row in text.splitlines() if row.startswith("- Source repo, version, branch")]
        assert "built from a local folder" in line and "never its path" in line

    def test_no_step_reads_source_root_from_metadata_json_by_hand(self):
        """A shell never expands a quoted `~`, so each step takes the absolute path a helper printed."""
        by_hand = re.compile(r"`?metadata\.source_root|`\{source_(?:root|path)\}` \u2190 `source_root`")
        found = [f"{p.relative_to(REPO).as_posix()}:{n}" for p in sorted((REPO / "skills").rglob("*.md"))
                 for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1) if by_hand.search(line)]
        # Audit's bindings of what `normalize` and `baseline` print
        assert all(f.startswith("skills/skf-audit-skill/references/init.md:") for f in found), found
        for rel, helper in (("skf-update-skill/references/load-baseline.md", "sourceRootHelper"),
                            ("skf-test-skill/references/init.md", "sourceRootHelper")):
            text = (REPO / "skills" / rel).read_text(encoding="utf-8")
            assert f"{helper}: '{{project-root}}/_bmad/skf/scripts/skf-source-root.py'" in text, rel
            assert (f'uv run {{{helper}}} resolve --metadata "{{resolved_skill_package}}/metadata.json" '
                    '--project-root "{project-root}"') in text, rel
