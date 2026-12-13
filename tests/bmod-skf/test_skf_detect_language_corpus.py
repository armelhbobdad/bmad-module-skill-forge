"""The layout corpus of PR #1329's reviews: every layout the reviewers built in rounds 0 to 2 to test how
skf-detect-language.py settles manifests side by side, with the answer each one should get.

Each row pins the language, the confidence and the cause detection_source gives. A row's id names the answer main
(caa3bc77) or round 1 (a63e4299) gave when it differs: `main-javascript` means main said javascript at the same
confidence, `main-high` means main said the same language at high confidence. A change to the family count that moves
any row fails here, so the answers stop moving between rounds.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

sys.dont_write_bytecode = True
SCRIPT = Path(__file__).resolve().parents[2] / "skills" / "bmod-skf" / "scripts" / "skf-detect-language.py"
_spec = importlib.util.spec_from_file_location("skf_detect_language_corpus", SCRIPT)
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)

R = range
PJ = ["package.json", "tsconfig.json", "pyproject.toml"]
JP = ["package.json", "pyproject.toml"]


def _files(pattern: str, count: int, start: int = 0) -> list[str]:
    return [pattern.format(i) for i in R(start, start + count)]


# (layout, expected language, expected confidence, the cause detection_source holds)
CORPUS = [
    # Round 0: the dogfood repro, a Python library with a prettier package.json at the root.
    pytest.param(["README.md", *JP, "scripts/changelog.js", "src/tinylib/__init__.py", "src/tinylib/core.py",
                  "src/tinylib/format.py", "tests/test_core.py"],
                 "python", "high", "the language of 3 of the 3 source files", id="R0-tinylib-main-javascript"),
    # Round 1, item 1: the family count and its low causes.
    pytest.param([*PJ, *_files("src/a{}.ts", 30), *_files("src/b{}.tsx", 30), *_files("py/p{}.py", 35)],
                 "typescript", "high", "the language of 60 of the 95 source files", id="1a"),
    pytest.param([*JP, *_files("lib/a{}.js", 40), *_files("lib/b{}.mjs", 30), *_files("tests/t{}.py", 45)],
                 "javascript", "high", "the language of 70 of the 70 source files", id="1b"),
    pytest.param([*JP, *_files("a{}.py", 10), *_files("b{}.js", 9), *_files("c{}.rb", 9), *_files("d{}.go", 9)],
                 "javascript", "low", "(no language holds half of the source files: python has 10 of 37)",
                 id="1c-no-half-main-high"),
    pytest.param([*JP, "a.py", "b.js"], "javascript", "low", "(javascript and python tie at 1 of 2 source files)",
                 id="1d-tie-main-high"),
    pytest.param(["b.js", "a.py", "pyproject.toml", "package.json"], "javascript", "low",
                 "(javascript and python tie at 1 of 2 source files)", id="1d-tie-reversed-main-high"),
    pytest.param(["README.md", "lib/package.json", "lib/pyproject.toml", "lib/a.py", "lib/b.js"], "javascript", "low",
                 "(javascript and python tie at 1 of 2 source files)", id="tie-below-root-main-medium"),
    pytest.param([*PJ, "docs/conf.py", "scripts/build.js", "README.md"], "typescript", "low",
                 "(no source file of the project's own (outside tests, docs, examples, scripts and vendored or built "
                 "files))", id="no-core-file-main-high"),
    pytest.param(["app.py", *JP, "README.md"], "javascript", "low",
                 "(a single source file of the project's own, a python one, is too few)",
                 id="one-counted-file-main-high-r1-python"),
    # Round 1, item 5: no manifest at all, so rule 11's extension count answers.
    pytest.param([*_files("src/a{}.ts", 30), *_files("src/b{}.tsx", 30), *_files("py/p{}.py", 35)], "python", "low",
                 "no dominant extension: top is .py at 35/95 (37%, threshold 50%)", id="5a-no-manifest"),
    pytest.param([*_files("lib/a{}.js", 40), *_files("lib/b{}.mjs", 30), *_files("lib/t{}.py", 45)], "python", "low",
                 "no dominant extension: top is .py at 45/115 (39%, threshold 50%)", id="5b-no-manifest"),
    pytest.param(["README.md", "backend/pyproject.toml", "frontend/package.json", "frontend/tsconfig.json",
                  *_files("frontend/src/a{}.ts", 30), *_files("frontend/src/b{}.tsx", 30),
                  *_files("backend/app/m{}.py", 35)],
                 "typescript", "medium", "the language of 60 of the 95 source files", id="S-no-root-manifest"),
    # Round 1, attack layouts A to Q.
    pytest.param([*PJ, *_files("mylib/tools/t{}.py", 20), *_files("mylib/m{}.py", 8), *_files("js/src/s{}.ts", 12)],
                 "python", "high", "the language of 28 of the 40 source files", id="A-main-r1-typescript"),
    pytest.param([*JP, *_files("pkg/scripts/c{}.py", 6), *_files("pkg/integration/i{}.py", 6), *_files("pkg/m{}.py", 4),
                  *_files("widget/w{}.js", 6)],
                 "python", "high", "the language of 16 of the 22 source files", id="B-main-r1-javascript"),
    pytest.param([*JP, *_files("flask_x/m{}.py", 12), *_files("flask_x/static/vendor/v{}.min.js", 15)],
                 "python", "high", "the language of 12 of the 12 source files", id="E-main-r1-javascript"),
    # A React Native app: its iOS and Android shells count, so no family holds half and the result asks.
    pytest.param(["package.json", "tsconfig.json", "Gemfile", *_files("src/c{}.tsx", 8), *_files("ios/A{}.swift", 5),
                  *_files("android/app/src/main/java/com/x/M{}.kt", 5)],
                 "typescript", "low", "(no language holds half of the source files: javascript has 8 of 18)",
                 id="C-react-native-main-high"),
    pytest.param(["package.json", "Cargo.toml", "pyproject.toml", "setup.py", "go.mod", "Package.swift", "grammar.js",
                  "binding.gyp", "bindings/node/index.js", "bindings/node/index.d.ts", "bindings/node/binding_test.js",
                  "bindings/rust/lib.rs", "bindings/rust/build.rs", "bindings/python/tree_sitter_x/__init__.py",
                  "bindings/python/tests/test_binding.py", "bindings/go/binding.go", "bindings/go/binding_test.go",
                  "bindings/swift/TreeSitterX/x.h", "src/parser.c", "src/scanner.c", "src/tree_sitter/parser.h"],
                 "javascript", "low", "(no language holds half of the source files: javascript has 4 of 11)",
                 id="D-tree-sitter-grammar-main-high"),
    pytest.param([*PJ, *_files("src/m{}.mts", 20), *_files("src/c{}.cts", 3), *_files("pybind/p{}.py", 4)],
                 "typescript", "high", "the language of 23 of the 27 source files", id="F-r1-python"),
    pytest.param([*PJ, *_files("frontend/c{}.vue", 40), *_files("frontend/u{}.ts", 6), *_files("api/m{}.py", 10)],
                 "typescript", "high", "the language of 46 of the 56 source files", id="G-r1-python"),
    # A header-only C++ library: C++ is no language SKF detects, so the bindings decide, Python 2 to JavaScript 1.
    pytest.param([*JP, "CMakeLists.txt", *_files("include/lib/h{}.hpp", 40), "python/lib/__init__.py",
                  "python/lib/_ext.py", "js/index.js"],
                 "python", "high", "the language of 2 of the 3 source files", id="H-cpp-bindings-main-javascript"),
    pytest.param([*JP, "setup.py", *_files("stubs/s{}.pyi", 30), "pkg/__init__.py", "js/x.js", "js/y.js", "js/z.js"],
                 "python", "high", "the language of 32 of the 35 source files", id="J-pyi-stubs-main-r1-javascript"),
    pytest.param(["package.json", "setup.py", *_files("pkg/m{}.py", 25), *_files("pkg/test/t{}.py", 20),
                  *_files("pkg/contrib/admin/static/admin/js/j{}.js", 30)],
                 "python", "high", "the language of 26 of the 26 source files", id="L-main-r1-javascript"),
    pytest.param(["go.mod", "package.json", "tsconfig.json", *_files("modules/m{}.go", 200),
                  *_files("web_src/js/a{}.ts", 80), *_files("web_src/js/b{}.js", 40)],
                 "go", "high", "the language of 200 of the 320 source files", id="M-main-typescript"),
    pytest.param([*JP, "setup.py",
                  *[f"dal/{m}.py" for m in ("__init__", "apps", "autocomplete", "forms", "views", "widgets", "fields",
                                            "urls")],
                  *_files("dal/migrations/000{}.py", 3, 1), *_files("dal/test/t{}.py", 12),
                  "dal/static/dal/autocomplete.js", "dal/static/dal/autocomplete.init.js",
                  *_files("dal/static/vendor/select2/dist/js/i18n/l{}.js", 30),
                  "dal/static/vendor/select2/dist/js/select2.js",
                  "dal/static/vendor/select2/dist/js/select2.full.min.js"],
                 "python", "high", "the language of 12 of the 12 source files", id="P-main-r1-javascript"),
    pytest.param([*PJ, *[f"agentkit/{m}.py" for m in ("__init__", "agent", "llm", "memory", "runner")],
                  *_files("agentkit/tools/t{}.py", 12), *_files("agentkit/integration/i{}.py", 5),
                  *_files("sdk-js/src/s{}.ts", 8)],
                 "python", "high", "the language of 22 of the 30 source files", id="Q-main-r1-typescript"),
    pytest.param([*PJ, *_files("src/agentkit/m{}.py", 6), *_files("src/agentkit/tools/t{}.py", 14),
                  *_files("sdk/src/s{}.ts", 10)],
                 "python", "high", "the language of 20 of the 30 source files", id="V1-main-r1-typescript"),
    pytest.param([*PJ, *_files("agentkit/m{}.py", 5), *_files("agentkit/integrations/i{}.py", 12),
                  *_files("sdk-js/src/s{}.ts", 8)],
                 "python", "high", "the language of 17 of the 25 source files", id="V2-main-typescript"),
    pytest.param([*PJ, *_files("agentkit/m{}.py", 10), *_files("agentkit/tools/t{}.py", 10),
                  *_files("sdk-js/src/s{}.ts", 8)],
                 "python", "high", "the language of 20 of the 28 source files", id="V3-main-typescript"),
    pytest.param([*PJ, *_files("src/a{}.ts", 5), *_files("src/tools/t{}.ts", 12), *_files("api/p{}.py", 8)],
                 "typescript", "high", "the language of 17 of the 25 source files", id="V4-r1-python"),
    pytest.param(["package.json", "tsconfig.json", "pyproject.toml", "Cargo.toml", *_files("src/a{}.ts", 9),
                  *_files("py/p{}.py", 7), *_files("crates/r/src/r{}.rs", 4)],
                 "typescript", "low", "(no language holds half of the source files: javascript has 9 of 20)",
                 id="I-three-families-main-high"),
    # Notebooks are no source file the count reads, so the three .js files outnumber the two .py ones, as on main.
    pytest.param([*JP, *_files("notebooks/n{}.ipynb", 20), "pkg/a.py", "pkg/b.py", "ext/a.js", "ext/b.js", "ext/c.js"],
                 "javascript", "high", "the language of 3 of the 5 source files", id="K-notebooks"),
    # napi-rs keeps its tests in __test__/, a name the count does not leave out, as on main.
    pytest.param(["Cargo.toml", "package.json", "tsconfig.json", *_files("crates/c/src/r{}.rs", 30),
                  *_files("packages/p/src/t{}.ts", 20), *_files("__test__/x{}.spec.ts", 30)],
                 "typescript", "high", "the language of 50 of the 80 source files", id="N-napi-rs"),
    pytest.param(["pom.xml", "package.json", "tsconfig.json", *_files("src/main/java/com/x/C{}.java", 50),
                  *_files("src/main/frontend/c{}.tsx", 60)],
                 "typescript", "high", "the language of 60 of the 110 source files", id="O-spring-boot-react"),
    # Round 2: subpackages named like non-core folders, served and built files, nested sites.
    pytest.param([*PJ, *_files("src/pkg/m{}.py", 4), *_files("src/pkg/docs/d{}.py", 6),
                  *_files("src/pkg/examples/e{}.py", 6), *_files("web/src/w{}.ts", 10)],
                 "python", "high", "the language of 16 of the 26 source files", id="S1-main-r1-typescript"),
    pytest.param([*PJ, *_files("packages/core/src/c{}.ts", 5), *_files("packages/scripts/src/s{}.ts", 10),
                  "packages/scripts/package.json", "packages/core/package.json", *_files("python/pkg/p{}.py", 12)],
                 "typescript", "high", "the language of 15 of the 27 source files", id="S2-r1-python"),
    pytest.param([*PJ, *_files("src/s{}.ts", 10), *_files("tools/t{}.py", 20)],
                 "typescript", "high", "the language of 10 of the 10 source files", id="S3"),
    # A Flask package's served scripts are its assets, not its source.
    pytest.param([*JP, "app/__init__.py", "app/routes.py", "app/models.py", *_files("app/static/js/c{}.js", 40)],
                 "python", "high", "the language of 3 of the 3 source files", id="S4a-main-r1-javascript"),
    pytest.param([*JP, "server.py", *_files("static/js/c{}.js", 60)],
                 "javascript", "high", "the language of 60 of the 61 source files", id="S4b-root-static"),
    pytest.param([*JP, *_files("app/m{}.py", 30), *_files("app/static/app/js/o{}.js", 10),
                  *_files("app/static/vendor/v{}.js", 30)],
                 "python", "high", "the language of 30 of the 30 source files", id="S4c-main-r1-javascript"),
    pytest.param([*JP, "commitlint.config.js", *_files("src/build/m{}.py", 10)],
                 "python", "high", "the language of 10 of the 11 source files", id="S5a-main-javascript"),
    pytest.param([*JP, *_files("src/build/m{}.py", 10)],
                 "python", "high", "the language of 10 of the 10 source files", id="S5b-main-javascript"),
    pytest.param([*PJ, *_files("src/skbc/m{}.py", 6), *_files("src/skbc/build/b{}.py", 8), *_files("web/w{}.ts", 10)],
                 "python", "high", "the language of 14 of the 24 source files", id="S5c-main-typescript"),
    pytest.param(["go.mod", "package.json", "tsconfig.json", *_files("internal/app/a{}.go", 10),
                  *_files("internal/build/b{}.go", 15), *_files("web/src/w{}.ts", 20)],
                 "go", "high", "the language of 25 of the 45 source files", id="S5d-main-typescript"),
    pytest.param([*PJ, *_files("mylib/m{}.py", 15), *_files("sdk-js/src/s{}.ts", 6),
                  *_files("sdk-js/examples/e{}.ts", 12)],
                 "python", "high", "the language of 15 of the 21 source files", id="S6a-main-typescript"),
    pytest.param([*PJ, *_files("mylib/m{}.py", 15), *_files("packages/docs/src/components/c{}.tsx", 20),
                  "packages/docs/package.json"],
                 "python", "high", "the language of 15 of the 15 source files", id="S6b-main-typescript"),
    pytest.param([*PJ, *_files("mylib/m{}.py", 15), *_files("apps/web/src/w{}.ts", 8),
                  *_files("apps/docs/app/d{}.tsx", 12)],
                 "python", "high", "the language of 15 of the 23 source files", id="S6c-main-typescript"),
    pytest.param(["pom.xml", "package.json", "tsconfig.json",
                  *_files("src/main/java/com/google/devtools/build/lib/C{}.java", 40), *_files("ui/src/u{}.ts", 10)],
                 "java", "high", "the language of 40 of the 50 source files", id="J1-main-r1-typescript"),
    pytest.param(["pom.xml", "package.json", "tsconfig.json", *_files("src/main/java/com/acme/spec/S{}.java", 30),
                  *_files("src/main/java/com/acme/core/C{}.java", 5), *_files("web/src/w{}.ts", 12)],
                 "java", "high", "the language of 35 of the 47 source files", id="J2-main-typescript"),
]


@pytest.mark.parametrize("tree,language,confidence,cause", CORPUS)
def test_the_review_layouts_keep_their_answers(tree, language, confidence, cause):
    result = mod.detect({"tree": tree})
    assert (result["language"], result["confidence"]) == (language, confidence)
    assert cause in result["detection_source"]
    assert result["detected_languages"][0] == language
