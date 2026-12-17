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

  compose --skill-name NAME --target TARGET [--root DIR]
      Seed a description from, in order:
        1. the description the target's root manifest gives its package
           (package.json, pyproject.toml [project] or [tool.poetry],
           setup.py, setup.cfg, Cargo.toml [package], pom.xml, build.gradle,
           build.gradle.kts, composer.json: the manifests SKF reads a
           version from, read by skf-scan-manifests.py's readers);
        2. the README tagline: the first sentence of the first plain
           paragraph after the README's title and before its next heading
           (with no title, before its first heading);
        3. the fallback Brief Skill's headless run wrote before this helper:
           "The NAME skill, from TARGET. Use when working with code or
           content from TARGET."
      Seeds 1 and 2 are read from --root, the target's local folder (a
      leading `~` is the home folder, since a brief may keep one); with no
      --root (a URL target) only the fallback is left. A seeded text
      becomes the lead (whitespace collapsed, each `<` written `{` and
      each `>` written `}`, a full stop added when it ends without one;
      the case is kept, since a lead often opens on a package name) and
      the description is the lead followed by "Use when working with
      NAME.", or the lead alone when it already holds a "Use when" clause. A seed whose description would
      run under 50 or over 1024 characters is skipped, so the next one is
      tried. Emits:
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
  uv run skf-compose-description.py compose --skill-name tinylib --target ./libs/tinylib --root ./libs/tinylib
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
from pathlib import Path

# Shipped scripts are consumer files, not a place for interpreter caches.
sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent

# The fallback sentence Brief Skill's headless input gate wrote before this
# helper existed: kept byte for byte, so a target with no seed gets what it
# got before.
FALLBACK = "The {name} skill, from {target}. Use when working with code or content from {target}."
SEED_CLAUSE = "Use when working with {name}."

# Larger files are not read: no manifest or README tagline needs that much.
MAX_READ_BYTES = 1024 * 1024

# README file names, in the order they are tried (compared lower-cased).
README_NAMES = ("readme.md", "readme.markdown", "readme.mdx", "readme.rst", "readme.txt", "readme")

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


def _read_small(path: Path) -> str | None:
    """A regular file's UTF-8 text, None when it is not one, is too large or
    does not decode."""
    try:
        if not path.is_file() or path.stat().st_size > MAX_READ_BYTES:
            return None
        return path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return None


def manifest_seeds(root: Path, skipped: list[dict]):
    """(text, manifest file name) for each root manifest that gives its
    package a description, in skf-scan-manifests.py's reader order."""
    readers = _load("skf-scan-manifests.py").DESCRIPTION_READERS
    for name, reader in readers.items():
        path = root / name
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
        yield value, name


_HEADING_ATX = re.compile(r"^ {0,3}#{1,6}(?:[ \t]|$)")
_UNDERLINE = re.compile(r"^ {0,3}(?:=+|-+|~+|\^+|\*+|\++|#+)[ \t]*$")
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_LIST_ITEM = re.compile(r"^ {0,3}(?:[-*+][ \t]|\d{1,9}[.)][ \t])")
_LINK_DEF = re.compile(r"^ {0,3}\[[^\]]+\]:")
_HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)|!\[[^\]]*\]\[[^\]]*\]")
_LINKED_IMAGE = re.compile(r"\[\s*!\[[^\]]*\](?:\([^)]*\)|\[[^\]]*\])\s*\](?:\([^)]*\)|\[[^\]]*\])")
_LINK = re.compile(r"\[([^\]]*)\](?:\([^)]*\)|\[[^\]]*\])")
_TAG = re.compile(r"</?[A-Za-z][^<>]*>")
_RST_DIRECTIVE = re.compile(r"^\.\. ")


def _blocks(text: str):
    """The README as ("heading", text) and ("paragraph", lines) blocks, fenced
    code left out."""
    text = _HTML_COMMENT.sub("", text.replace("\r\n", "\n").replace("\r", "\n"))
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
        if _HEADING_ATX.match(line):
            flush()
            blocks.append(("heading", line.strip().lstrip("#").strip()))
            continue
        if _UNDERLINE.match(line):
            # setext or reStructuredText: the lines above are a heading; an
            # overline above a title is simply dropped
            if current:
                blocks.append(("heading", " ".join(s.strip() for s in current)))
                current.clear()
            continue
        current.append(line)
    flush()
    return blocks


def _plain(lines: list[str]) -> str | None:
    """A paragraph as plain text, None when it is not prose (a list, a
    table, HTML, badges, a link definition, a directive)."""
    first = lines[0]
    stripped = first.lstrip()
    if (_LIST_ITEM.match(first) or stripped.startswith(("|", "<", ":")) or _LINK_DEF.match(first)
            or _RST_DIRECTIVE.match(stripped)):
        return None
    joined = " ".join(re.sub(r"^ {0,3}>[ \t]?", "", line).strip() for line in lines)
    joined = _LINKED_IMAGE.sub(" ", joined)
    joined = _IMAGE.sub(" ", joined)
    joined = _LINK.sub(r"\1", joined)
    joined = _TAG.sub(" ", joined)
    joined = joined.replace("**", "").replace("__", "")
    joined = " ".join(joined.split())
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


def readme_tagline(text: str) -> str | None:
    """The first sentence of the first plain paragraph after the title and
    before the next heading; with no title, before the first heading."""
    blocks = _blocks(text)
    seen_title = False
    for kind, value in blocks:
        if kind == "heading":
            if seen_title:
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
        if path is None or not path.is_file():
            continue
        text = _read_small(path)
        if text is None:
            skipped.append({"seed": "readme", "source": path.name, "reason": "unreadable or over 1 MiB"})
            return
        tagline = readme_tagline(text)
        if tagline is None:
            skipped.append({"seed": "readme", "source": path.name, "reason": "no plain sentence after the title"})
            return
        yield tagline, path.name
        return


def lead(text: str) -> str:
    value = sanitize(" ".join(text.split()))
    if not value.endswith((".", "!", "?", "…")):
        value += "."
    return value


def compose_from(seed_text: str, skill_name: str) -> str:
    value = lead(seed_text)
    if has_use_when(value):
        return value
    return f"{value} {SEED_CLAUSE.format(name=skill_name)}"


def compose(skill_name: str, target: str, root: Path | None) -> dict:
    floor, limit = _limits()
    skipped: list[dict] = []
    if root is not None:
        if not root.is_dir():
            skipped.append({"seed": "manifest", "source": None, "reason": "the root is not a folder"})
        else:
            for seed, source_iter in (("manifest", manifest_seeds), ("readme", readme_seeds)):
                for text, source in source_iter(root, skipped):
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
            result = compose(args.skill_name, args.target, Path(args.root).expanduser() if args.root else None)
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
