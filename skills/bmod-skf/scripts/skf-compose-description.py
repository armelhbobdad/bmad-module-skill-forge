# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml"]
# ///
"""SKF Compose Description: seed a skill description no user wrote, and
check any description, without a model.

Before a skill loads, an agent sees only its description. Brief Skill's
headless run and Analyze Source's auto paths write one with nobody to ask,
and the 50-character floor, the 1024-character limit and the "Use when"
clause used to be counted and checked by the model. This helper does the
deterministic part: it reads the seeds a local target holds, composes the
description from the first one that gives a usable text, and checks a
description against the rules SKF Skill Check scores and the one SKF
enforces itself (no angle brackets).

Subcommands:

  compose --skill-name NAME --target TARGET [--root DIR] [--language LANG]
      Seed a description from, in order:
        1. the description the target's root manifest gives its package
           (package.json, pyproject.toml [project] or [tool.poetry],
           setup.py, setup.cfg, Cargo.toml [package], pom.xml, build.gradle,
           build.gradle.kts, composer.json: the manifests SKF reads a
           version from, read by skf-scan-manifests.py's readers), when
           that manifest is the target's own: the manifest of --language
           (skf-detect-language.py's names: python, javascript, typescript,
           rust, java, kotlin, php), or with no --language the one root
           manifest that gives a description;
        2. the README tagline: the first sentence of the first plain
           paragraph after the README's title and before its next heading
           (with no title, before its first heading); the title is a
           level-1 heading (`# ...` or a `===` underline; in a .rst file,
           the first heading);
        3. any other root manifest's description, in reader order;
        4. the fallback Brief Skill's headless run wrote before this helper:
           "The NAME skill, from TARGET. Use when working with code or
           content from TARGET."
      A manifest that marks its package private or unpublished is never a
      seed (package.json `"private": true`, composer.json `"abandoned"`,
      Cargo.toml `publish = false`, a pyproject.toml classifier
      `Private :: Do Not Upload` or `[tool.poetry] package-mode = false`),
      nor is a template's placeholder ("Add your description here"); a
      pyproject.toml with `[tool.uv] package = false` comes only after the
      README. A seed file that is a symbolic link, or lies outside the
      root, is never read, and only the first 64 KiB of a README is.
      Seeds 1 to 3 are read from --root, the target's local folder (a
      leading `~` is the home folder, since a brief may keep one); with no
      --root (a URL target) only the fallback is left. A seeded text
      becomes the lead (whitespace collapsed, each `<` written `{` and
      each `>` written `}`, a trailing colon dropped and a full stop added
      when it ends without one; the case is kept, since a lead often
      opens on a package name) and the description is the lead followed
      by "Use when working with NAME.", or the lead alone when it already
      holds a "Use when" clause. A seed whose description would run under
      50 or over 1024 characters is skipped, so the next one is tried.
      Emits:
        {"seed": "manifest"|"readme"|"fallback",
         "seed_source": "package.json"|"README.md"|...|null,
         "description": "...", "length": N,
         "skipped": [{"seed": "...", "source": "...", "reason": "..."}]}
      The user's own words (an intent, an override) and a GitHub
      repository's description are not seeds here: the workflows compose
      from those as they did before, and check the result.

  check (--json-file PATH | --stdin)
      Check one description: the `description` string of the JSON object
      in PATH (a staged brief, metadata-input.json, metadata.json), or the
      whole of stdin less one trailing newline (a quoted heredoc's). Emits:
        {"ok": true|false, "length": N,
         "problems": [{"code": "...", "message": "..."}],
         "sanitized": "..."}
      Each problem's message says how to correct it. Problem codes, in
      this order:
        empty           nothing but whitespace
        over-limit      over 1024 characters
        under-floor     under 50 characters (SKF Skill Check's
                        description.min_recommended_length)
        no-use-when     no "Use when" clause (description.use_when_phrase)
        angle-brackets  a `<` or `>`: the Claude platform refuses a
                        description that holds an XML tag
      `sanitized` is the description with each `<` written `{` and each
      `>` written `}` (skf-description-guard.py's `sanitize`); it equals
      the description when there was none to replace.

Length is counted in UTF-16 code units, the unit SKF Skill Check counts
(its js_len, as JavaScript's `.length` counts), so an emoji counts 2 and
the limits mean what the score means. The limits, the "Use when" pattern
and the counter are imported from skf-skill-check.py beside this script,
never copied. The helper never calls a model and never reads the network:
the same folder gives the same description.

CLI:
  uv run skf-compose-description.py compose --skill-name tinylib --target ./libs/tinylib --root ./libs/tinylib --language python
  uv run skf-compose-description.py compose --skill-name docs-skill --target https://docs.example.com
  uv run skf-compose-description.py check --json-file brief.json
  uv run skf-compose-description.py check --stdin <<'SKF_DESCRIPTION'
  ...
  SKF_DESCRIPTION

Exit codes:
  0  composed, or checked (read `ok` for the verdict)
  1  user error: bad arguments, a --json-file that cannot be read or holds
     no string `description`, or skf-skill-check.py or
     skf-scan-manifests.py missing beside this script
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
import tomllib
from pathlib import Path

# Shipped scripts are consumer files, not a place for interpreter caches.
sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent

# The fallback sentence Brief Skill's headless input gate wrote before this
# helper existed: kept byte for byte, so a target with no seed gets what it
# got before.
FALLBACK = "The {name} skill, from {target}. Use when working with code or content from {target}."
SEED_CLAUSE = "Use when working with {name}."

# Larger manifests are not read: none needs that much.
MAX_READ_BYTES = 1024 * 1024

# Only a README's head is read: a tagline sits at the top, and the parse
# stays fast whatever the rest of the file holds.
README_HEAD_BYTES = 65_536  # 64 KiB

# A paragraph is cut to this many characters before its links and images
# are stripped: a first sentence fits well within it, and the link
# patterns stay fast on a paragraph full of unclosed brackets.
MAX_PARAGRAPH_CHARS = 4096

# README file names, in the order they are tried (compared lower-cased).
README_NAMES = ("readme.md", "readme.markdown", "readme.mdx", "readme.rst", "readme.txt", "readme")

# The manifests of each language skf-detect-language.py names: with
# --language, these are the target's own, and any other root manifest (a
# tooling package.json beside a Python package) comes after the README.
LANGUAGE_MANIFESTS = {
    "python": ("pyproject.toml", "setup.py", "setup.cfg"),
    "javascript": ("package.json",),
    "typescript": ("package.json",),
    "rust": ("Cargo.toml",),
    "java": ("pom.xml", "build.gradle", "build.gradle.kts"),
    "kotlin": ("build.gradle.kts", "build.gradle", "pom.xml"),
    "php": ("composer.json",),
}

# Text a project generator writes where the description goes, compared
# lower-cased without its closing full stop: never a seed.
PLACEHOLDERS = frozenset({
    "add your description here",  # uv init
    "default template for pdm package",  # pdm init
    "demo project for spring boot",  # Spring Initializr
    "a sample python project",  # the PyPA sample project
    "a short description of the project",
    "project description",
    "description",
    "todo",
    "tbd",
})

# A blockquote that opens a GitHub alert or a note, not a tagline:
# `> [!WARNING]`, `> **Note**`, `> Warning:`, `> :warning:`, or a warning
# or information sign.
_ADMONITION = re.compile(
    r"^ {0,3}>[ \t]*(?:\[!(?:note|tip|important|warning|caution)\]"
    r"|(?:\*\*|__)[ \t]*(?:note|tip|important|warning|caution|info|attention|danger|deprecated)\b"
    r"|(?:note|tip|important|warning|caution|attention|deprecated)[ \t]*:"
    r"|:(?:warning|information_source|memo|bulb|exclamation|heavy_exclamation_mark|no_entry|construction):"
    "|[\u26a0\u2139\u2757\u26d4\U0001f6a7])",
    re.IGNORECASE)

# A word followed by a full stop that does not end a sentence.
_ABBREVIATIONS = {"e.g", "i.e", "etc", "vs", "cf", "approx", "incl", "eg", "ie"}


class HelperError(Exception):
    """A user error: printed as `error: ...` with exit 1."""


_MODULES: dict[str, object] = {}


def _load(filename: str):
    """A sibling script loaded once as a module."""
    if filename not in _MODULES:
        path = HERE / filename
        name = "_skf_compose_description_" + filename[:-3].replace("-", "_")
        if not path.is_file():
            raise HelperError(f"{filename} is missing beside this script")
        spec = importlib.util.spec_from_file_location(name, path)
        if spec is None or spec.loader is None:
            raise HelperError(f"{filename} cannot be loaded")
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module  # its dataclasses look the module up while it loads
        try:
            spec.loader.exec_module(module)
        except Exception as exc:  # noqa: BLE001 - any failure means the helper cannot run
            sys.modules.pop(name, None)
            raise HelperError(f"{filename} cannot be loaded: {exc}") from exc
        _MODULES[filename] = module
    return _MODULES[filename]


def _skill_check():
    return _load("skf-skill-check.py")


def utf16_length(text: str) -> int:
    """SKF Skill Check's own counter: UTF-16 code units."""
    return _skill_check().js_len(text)


def _limits() -> tuple[int, int]:
    limits = _skill_check().DEFAULT_LIMITS
    return limits["minDescriptionChars"], limits["maxDescriptionChars"]


def has_use_when(text: str) -> bool:
    return bool(_skill_check().USE_WHEN_RE.search(text))


def sanitize(text: str) -> str:
    """Each `<` written `{` and each `>` written `}`, as the guard's sanitize."""
    return text.replace("<", "{").replace(">", "}")


# --------------------------------------------------------------------------
# check
# --------------------------------------------------------------------------


def check(description: str) -> dict:
    floor, limit = _limits()
    length = utf16_length(description)
    problems: list[dict] = []
    if not _skill_check().js_trim(description):
        problems.append({"code": "empty", "message": "the description is empty"})
    else:
        if length > limit:
            problems.append({"code": "over-limit",
                             "message": f"the description is {length} characters long, over the {limit} limit: "
                                        "shorten the lead, never the Use when clause"})
        if length < floor:
            problems.append({"code": "under-floor",
                             "message": f"the description is {length} characters long, under the {floor} "
                                        "SKF Skill Check recommends: name more of the tasks it serves"})
        if not has_use_when(description):
            problems.append({"code": "no-use-when",
                             "message": 'the description has no "Use when" clause: add one, followed by a '
                                        'gerund or a noun phrase ("Use when parsing ...")'})
    brackets = description.count("<") + description.count(">")
    if brackets:
        problems.append({"code": "angle-brackets",
                         "message": f"the description holds {brackets} angle bracket{'s' if brackets != 1 else ''}, "
                                    "which the Claude platform refuses: take `sanitized`, which writes {name} "
                                    "for <name>"})
    return {"ok": not problems, "length": length, "problems": problems, "sanitized": sanitize(description)}


def _read_check_input(args: argparse.Namespace) -> str:
    if args.stdin:
        text = sys.stdin.read()
        return text[:-1] if text.endswith("\n") else text
    path = Path(args.json_file)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as exc:
        raise HelperError(f"cannot read {path.as_posix()}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise HelperError(f"{path.as_posix()} is not JSON: {exc}") from exc
    description = data.get("description") if isinstance(data, dict) else None
    if not isinstance(description, str):
        raise HelperError(f"{path.as_posix()} holds no string `description`")
    return description


# --------------------------------------------------------------------------
# compose: seeds
# --------------------------------------------------------------------------


def _outside(root: Path, path: Path) -> str | None:
    """Why a seed file is not read: a symbolic link, or a file that resolves
    outside the root (its first sentence could be published in a skill)."""
    try:
        if path.is_symlink():
            return "a symbolic link"
        path.resolve().relative_to(root.resolve())
    except ValueError:
        return "outside the target folder"
    except OSError:
        return "unreadable"
    return None


def _read_small(path: Path) -> str | None:
    """A regular file's UTF-8 text, None when it is not one, is too large or
    does not decode."""
    try:
        if not path.is_file() or path.stat().st_size > MAX_READ_BYTES:
            return None
        return path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return None


def _read_head(path: Path, limit: int = README_HEAD_BYTES) -> str | None:
    """A regular file's first `limit` bytes as UTF-8 text (a character cut
    at the end dropped), None when it is not one or does not decode."""
    try:
        if not path.is_file():
            return None
        with path.open("rb") as handle:
            data = handle.read(limit)
    except OSError:
        return None
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        if len(data) == limit and exc.start >= len(data) - 3:
            try:
                return data[: exc.start].decode("utf-8-sig")
            except UnicodeDecodeError:
                return None
        return None


def _table(data: object, *keys: str) -> dict:
    for key in keys:
        data = data.get(key) if isinstance(data, dict) else None
    return data if isinstance(data, dict) else {}


def unpublished(name: str, text: str) -> str | None:
    """Why a manifest's package is not the one a skill is about: it marks
    itself private, unpublished or abandoned. None when it does not."""
    try:
        if name in ("package.json", "composer.json"):
            data = json.loads(text)
            if not isinstance(data, dict):
                return None
            if name == "package.json" and data.get("private") is True:
                return 'it marks itself private ("private": true)'
            if name == "composer.json" and data.get("abandoned"):
                return 'it marks itself abandoned ("abandoned")'
        elif name == "Cargo.toml":
            publish = _table(tomllib.loads(text), "package").get("publish", True)
            if publish is False or publish == []:
                return "it marks itself unpublished (publish = false)"
        elif name == "pyproject.toml":
            data = tomllib.loads(text)
            classifiers = _table(data, "project").get("classifiers")
            if isinstance(classifiers, list) and any(
                    isinstance(c, str) and c.strip().lower() == "private :: do not upload" for c in classifiers):
                return "it marks itself private (Private :: Do Not Upload)"
            if _table(data, "tool", "poetry").get("package-mode") is False:
                return "it is not a package ([tool.poetry] package-mode = false)"
    except (ValueError, tomllib.TOMLDecodeError):
        return None
    return None


def uncertain(name: str, text: str) -> bool:
    """A manifest that may describe something else than the package: a
    pyproject.toml uv does not build as a package (`[tool.uv] package =
    false`, set by repository tooling and by projects built another way)."""
    if name != "pyproject.toml":
        return False
    try:
        return _table(tomllib.loads(text), "tool", "uv").get("package") is False
    except tomllib.TOMLDecodeError:
        return False


def is_placeholder(value: str) -> bool:
    return " ".join(value.split()).rstrip(" .!").lower() in PLACEHOLDERS


def manifest_seeds(root: Path, skipped: list[dict]) -> list[tuple[str, str, bool]]:
    """(text, manifest file name, uncertain) for each root manifest that
    gives its package a description it may use, in skf-scan-manifests.py's
    reader order."""
    readers = _load("skf-scan-manifests.py").DESCRIPTION_READERS
    seeds = []
    for name, reader in readers.items():
        path = root / name
        if not path.exists() and not path.is_symlink():
            continue
        why = _outside(root, path)
        if why is not None:
            skipped.append({"seed": "manifest", "source": name, "reason": why})
            continue
        if not path.is_file():
            continue
        text = _read_small(path)
        if text is None:
            skipped.append({"seed": "manifest", "source": name, "reason": "unreadable or over 1 MiB"})
            continue
        try:
            value = reader(text)
        except Exception:  # noqa: BLE001 - a manifest that does not parse gives no seed
            skipped.append({"seed": "manifest", "source": name, "reason": "does not parse"})
            continue
        if not value:
            skipped.append({"seed": "manifest", "source": name, "reason": "no description"})
            continue
        why = unpublished(name, text)
        if why is not None:
            skipped.append({"seed": "manifest", "source": name, "reason": why})
            continue
        if is_placeholder(value):
            skipped.append({"seed": "manifest", "source": name, "reason": "a placeholder description"})
            continue
        seeds.append((value, name, uncertain(name, text)))
    return seeds


def _strip_comments(text: str) -> str:
    """HTML comments removed, in one pass: an unclosed `<!--` hides the
    rest, as it does in HTML."""
    out: list[str] = []
    i = 0
    while True:
        start = text.find("<!--", i)
        if start < 0:
            out.append(text[i:])
            break
        out.append(text[i:start])
        end = text.find("-->", start + 4)
        if end < 0:
            break
        i = end + 3
    return "".join(out)


_HEADING_ATX = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]|$)")
_UNDERLINE = re.compile(r"^ {0,3}(?:=+|-+|~+|\^+|\*+|\++|#+)[ \t]*$")
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_LIST_ITEM = re.compile(r"^ {0,3}(?:[-*+][ \t]|\d{1,9}[.)][ \t])")
_LINK_DEF = re.compile(r"^ {0,3}\[[^\]]+\]:")
_IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)|!\[[^\]]*\]\[[^\]]*\]")
_LINKED_IMAGE = re.compile(r"\[\s*!\[[^\]]*\](?:\([^)]*\)|\[[^\]]*\])\s*\](?:\([^)]*\)|\[[^\]]*\])")
_LINK = re.compile(r"\[([^\]]*)\](?:\([^)]*\)|\[[^\]]*\])")
_TAG = re.compile(r"</?[A-Za-z][^<>]*>")
_EMPHASIS = re.compile(r"(?<![\w*])\*(?=\S)([^*\n]+?)(?<=\S)\*(?![\w*])")
_RST_DIRECTIVE = re.compile(r"^\.\. ")


def _blocks(text: str):
    """The README as ("heading", level) and ("paragraph", lines) blocks,
    fenced code left out. A heading's level is 1 for `# ...` and a `===`
    underline, its count of `#` for another ATX heading, and 2 for any
    other underline."""
    text = _strip_comments(text.replace("\r\n", "\n").replace("\r", "\n"))
    lines = text.split("\n")
    if lines and lines[0].strip() == "---":  # a YAML front matter block
        for i in range(1, len(lines)):
            if lines[i].strip() in ("---", "..."):
                lines = lines[i + 1:]
                break
    blocks: list[tuple[str, object]] = []
    current: list[str] = []
    fence: str | None = None

    def flush():
        if current:
            blocks.append(("paragraph", list(current)))
            current.clear()

    for line in lines:
        if fence is not None:
            if line.strip().startswith(fence):
                fence = None
            continue
        m = _FENCE.match(line)
        if m:
            flush()
            fence = m.group(1)[0] * 3
            continue
        if not line.strip():
            flush()
            continue
        m = _HEADING_ATX.match(line)
        if m:
            flush()
            blocks.append(("heading", len(m.group(1))))
            continue
        if _UNDERLINE.match(line):
            # setext or reStructuredText: the lines above are a heading; an
            # overline above a title is simply dropped
            if current:
                blocks.append(("heading", 1 if line.strip()[0] == "=" else 2))
                current.clear()
            continue
        current.append(line)
    flush()
    return blocks


def _plain(lines: list[str]) -> str | None:
    """A paragraph as plain text, None when it is not prose (a list, a
    table, HTML, badges, a link definition, a directive, a GitHub alert or
    a note, a bar of links)."""
    first = lines[0]
    stripped = first.lstrip()
    if (_LIST_ITEM.match(first) or stripped.startswith(("|", "<", ":")) or _LINK_DEF.match(first)
            or _RST_DIRECTIVE.match(stripped) or _ADMONITION.match(first)):
        return None
    joined = " ".join(re.sub(r"^ {0,3}>[ \t]?", "", line).strip() for line in lines)
    joined = joined[:MAX_PARAGRAPH_CHARS]
    joined = _LINKED_IMAGE.sub(" ", joined)
    joined = _IMAGE.sub(" ", joined)
    joined = _LINK.sub(r"\1", joined)
    joined = _TAG.sub(" ", joined)
    joined = joined.replace("**", "").replace("__", "")
    joined = _EMPHASIS.sub(r"\1", joined)
    joined = " ".join(joined.split())
    if any(joined.count(sep) >= 2 for sep in (" | ", " · ", " • ")):
        return None  # a bar of links (languages, docs, community), not a sentence
    words = [w for w in joined.split() if re.search(r"[^\W\d_]", w)]
    if len(words) < 2:
        return None
    return joined


def first_sentence(text: str) -> str:
    for m in re.finditer(r"[.!?](?=\s|$)", text):
        before = text[: m.start()]
        word = before.rsplit(" ", 1)[-1].lstrip("([{\"'").lower()
        if m.group(0) == "." and (word in _ABBREVIATIONS or re.fullmatch(r"[a-z]", word)):
            continue
        return text[: m.end()]
    return text


def readme_tagline(text: str, rst: bool = False) -> str | None:
    """The first sentence of the first plain paragraph after the title and
    before the next heading; with no title, before the first heading. The
    title is a level-1 heading, or in reStructuredText (`rst`) the first
    heading, whatever its underline."""
    seen_title = False
    for kind, value in _blocks(text):
        if kind == "heading":
            if seen_title or not (rst or value == 1):
                return None
            seen_title = True
            continue
        plain = _plain(value)
        if plain:
            return first_sentence(plain)
    return None


def readme_seeds(root: Path, skipped: list[dict]):
    try:
        entries = {p.name.lower(): p for p in sorted(root.iterdir(), key=lambda p: p.name)}
    except OSError:
        return
    for name in README_NAMES:
        path = entries.get(name)
        if path is None:
            continue
        why = _outside(root, path)
        if why is not None:
            skipped.append({"seed": "readme", "source": path.name, "reason": why})
            return
        if not path.is_file():
            continue
        text = _read_head(path)
        if text is None:
            skipped.append({"seed": "readme", "source": path.name, "reason": "unreadable"})
            return
        tagline = readme_tagline(text, rst=name.endswith(".rst"))
        if tagline is None:
            skipped.append({"seed": "readme", "source": path.name, "reason": "no plain sentence after the title"})
            return
        yield tagline, path.name
        return


def lead(text: str) -> str:
    value = sanitize(" ".join(text.split()))
    if value.endswith(":"):
        value = value.rstrip(":").rstrip()
    if not value.endswith((".", "!", "?", "…")):
        value += "."
    return value


def compose_from(seed_text: str, skill_name: str) -> str:
    value = lead(seed_text)
    if has_use_when(value):
        return value
    return f"{value} {SEED_CLAUSE.format(name=skill_name)}"


def seeds(root: Path, language: str | None, skipped: list[dict]):
    """("manifest" or "readme", text, source file) in the order they are
    tried: the target's own manifest, the README tagline, then any other
    manifest. With --language, its manifests are the target's own; without
    it, the one root manifest that gives a description is, and when several
    do, none is sure, so the README comes first."""
    manifests = manifest_seeds(root, skipped)
    lang = (language or "").strip().lower()
    if lang and lang != "unknown":
        own = LANGUAGE_MANIFESTS.get(lang, ())
        sure = [m for m in manifests if m[1] in own and not m[2]]
    else:
        sure = [m for m in manifests if not m[2]] if len(manifests) == 1 else []
    for text, name, _ in sure:
        yield "manifest", text, name
    for text, name in readme_seeds(root, skipped):
        yield "readme", text, name
    for text, name, _ in manifests:
        if all(name != s[1] for s in sure):
            yield "manifest", text, name


def compose(skill_name: str, target: str, root: Path | None, language: str | None = None) -> dict:
    floor, limit = _limits()
    skipped: list[dict] = []
    if root is not None:
        if not root.is_dir():
            skipped.append({"seed": "manifest", "source": None, "reason": "the root is not a folder"})
        else:
            for seed, text, source in seeds(root, language, skipped):
                description = compose_from(text, skill_name)
                length = utf16_length(description)
                if length < floor:
                    skipped.append({"seed": seed, "source": source,
                                    "reason": f"{length} characters, under {floor}"})
                    continue
                if length > limit:
                    skipped.append({"seed": seed, "source": source,
                                    "reason": f"{length} characters, over {limit}"})
                    continue
                return {"seed": seed, "seed_source": source, "description": description,
                        "length": length, "skipped": skipped}
    target = _load("skf-source-root.py").without_login(target)
    description = FALLBACK.format(name=skill_name, target=target)
    return {"seed": "fallback", "seed_source": None, "description": description,
            "length": utf16_length(description), "skipped": skipped}


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="skf-compose-description.py",
                                     description="Seed a skill description no user wrote, and check any description.")
    sub = parser.add_subparsers(dest="command", required=True)
    p_compose = sub.add_parser("compose", help="seed a description from a local target, else the fallback")
    p_compose.add_argument("--skill-name", required=True, help="the skill's name")
    p_compose.add_argument("--target", required=True, help="the target as the brief records it (a path or a URL)")
    p_compose.add_argument("--root", help="the target's local folder, whose manifest and README are read")
    p_compose.add_argument("--language", help="the target's language (python, typescript, rust, ...): its "
                                              "manifests are the target's own")
    p_check = sub.add_parser("check", help="check one description")
    source = p_check.add_mutually_exclusive_group(required=True)
    source.add_argument("--json-file", help="a JSON object whose `description` string is checked")
    source.add_argument("--stdin", action="store_true", help="check stdin, less one trailing newline")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        if args.command == "compose":
            if not args.skill_name.strip() or not args.target.strip():
                raise HelperError("--skill-name and --target must not be empty")
            result = compose(args.skill_name, args.target, Path(args.root).expanduser() if args.root else None,
                             args.language)
        else:
            result = check(_read_check_input(args))
    except HelperError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


def _force_utf8(*streams) -> None:
    """UTF-8 with LF line ends on every platform: a Windows console pipes
    cp1252, which cannot carry every character of a description."""
    for stream in streams:
        if hasattr(stream, "reconfigure"):
            errors = getattr(stream, "errors", None)
            if errors is None:
                stream.reconfigure(encoding="utf-8", newline="\n")
            else:
                stream.reconfigure(encoding="utf-8", errors=errors, newline="\n")


if __name__ == "__main__":
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8")
    _force_utf8(sys.stdout, sys.stderr)
    sys.exit(main())
