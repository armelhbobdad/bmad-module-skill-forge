# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml"]
# ///
"""SKF Validate Brief Inputs: pre-pass validation for brief-skill headless invocation.

Validates and normalizes the headless argument set passed to skf-brief-skill
before the workflow's interactive sequence runs. Catches malformed inputs at
point of capture instead of letting them surface 5+ minutes later in step 2
or step 5.

CLI:
  uv run skf-validate-brief-inputs.py --json '{...}'
  echo '{...}' | uv run skf-validate-brief-inputs.py
  echo '{"target_version": "18"}' | uv run skf-validate-brief-inputs.py --only target_version
  uv run skf-validate-brief-inputs.py --only include --only exclude \\
      --tree-file tree.json < args.json

Field-only mode (--only FIELD, repeatable): checks only the named fields, each
as the full check would, and skips every other field's check; the required
target_repo and skill_name checks apply only when one of them is named.
`normalized` holds only the named fields that were given. The interactive
step 1 checks a typed or pre-filled `target_version` this way, with the same
SEMVER_RE as a headless argument.

Include match (--tree-file FILE): the output gains `include_match`,
{"unmatched": [...], "truncated": bool}: the `include` globs that match no
file of the listing FILE names once the `exclude` globs have taken theirs,
each as given, and whether the listing was cut short (a GitHub listing
that may lack a file the repository has). FILE is any listing
skf-detect-language.py's --tree-file reads, and the globs are matched by
skf-github-fetch.py's rules (skf-resolve-authoritative-files.py's: `**`
spans any number of folders, none included, `*` and `?` stay inside one),
the rules every later workflow reads the brief's scope with. `include` and
`exclude` are each a string of comma-separated globs or a list of them. An
unmatched glob is no error: Brief Skill's step 3 warns about each one.

Input (JSON object on stdin or via --json):
  Required (derive route, deriving a new brief from a repo/docs target):
    target_repo:   string (URL or path); error if absent, a warning if it
                   is neither (an existing folder's bare name is a path)
    skill_name:    string (kebab-case); error if absent or malformed

  Ratify route (ratifying a pre-authored brief):
    from_brief:    string path to an existing skill-brief.yaml (file or
                   containing directory). When supplied, the run ratifies
                   that brief instead of deriving one: target_repo and
                   skill_name become optional (derived from the brief) and
                   are ignored with a warning if also passed. The path's
                   existence and the brief's schema are checked downstream
                   by skf-validate-brief-schema.py; this validator only
                   enforces that from_brief is a non-empty string.

  Optional with enum constraints:
    source_type:       "source" | "docs-only" (default "source")
    source_authority:  "official" | "community" | "internal" (default "community")
    scope_type:        "full-library" | "specific-modules" | "public-api"
                       | "component-library" | "reference-app" | "docs-only"
    scripts_intent:    "detect" | "none" | free-text (default "detect")
    assets_intent:     "detect" | "none" | free-text (default "detect")

  Optional with format constraints:
    target_version: loose semver string (matches 1.2.3, 1.2.3-rc.1, 1.2.3+build.5)

  Conditional (derive route only):
    doc_urls: required when source_type == "docs-only". A JSON list (of
              URLs or {url, label} objects) passes unchanged. A string is
              split on commas into entries, each a URL with an optional
              label after `|` (`https://a.dev/docs,https://a.dev/api|API`),
              and `normalized` holds it as a list of {url, label} objects
              (no `label` key without one). A piece that holds no `|` and
              does not start with a URL scheme, right after an entry with
              no label, is that entry's label, with a warning: Skill Forge
              13.0 documented `url,label` (`https://a.dev/docs,Docs`). Such
              pieces right after it join that label as written
              (`https://a.dev/docs,Docs, v2` gives `Docs, v2`). A URL
              holding a comma, given in the string form, is read the same
              way, as a URL and a label, with that warning, so it needs the
              list form. Any other entry that is no http(s) URL is an error
              on the derive route and a warning on the ratify route, which
              reads doc_urls from the brief. The first `|` of an entry
              starts its label, so a URL holding one writes it as %7C (or
              uses the list form).
    include:  required when scope_type == "reference-app": no headless
              boundary default covers a reference app's pattern surface, so
              the run stops here instead of after step 2 reads the target

  Free-text / pass-through:
    scope_hint, language_hint, intent, include, exclude, force

  Unrecognized keys are passed through unchanged but flagged as warnings.

Output (JSON on stdout):
  {
    "valid": bool,
    "errors":   [{"field": "...", "message": "..."}, ...],
    "warnings": [{"field": "...", "message": "..."}, ...],
    "normalized": { ...input dict with defaults applied... },
    "halt_reason": "input-missing" | "input-invalid" | null,
    "include_match": {"unmatched": [...], "truncated": bool}  (--tree-file only)
  }

Exit codes:
  0: valid (errors empty)
  1: invalid (errors present); halt_reason is set
  2: internal error (bad JSON input, IO failure)
  A --tree-file that cannot be read is an IO failure: exit 2.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

# The glob checks load sibling scripts by their path: leave no __pycache__ in
# the user's _bmad/skf/scripts/.
sys.dont_write_bytecode = True

KNOWN_FIELDS = {
    "target_repo",
    "skill_name",
    "from_brief",
    "source_type",
    "source_authority",
    "scope_type",
    "target_version",
    "doc_urls",
    "scope_hint",
    "language_hint",
    "intent",
    "scripts_intent",
    "assets_intent",
    "include",
    "exclude",
    "force",
}
# `preset` is intentionally NOT in KNOWN_FIELDS: it is consumed by the headless input gate
# (headless-args.md: the LLM merges the named preset YAML into the args dict and drops the `preset` key
# before calling the validator). If the key leaks through, the validator's existing
# unknown-field handling emits `"unrecognized field 'preset': passed through unchanged"`
# in `warnings[]` so the missed drop is debuggable rather than silent.

VALID_SOURCE_TYPES = {"source", "docs-only"}
VALID_SOURCE_AUTHORITIES = {"official", "community", "internal"}
VALID_SCOPE_TYPES = {
    "full-library",
    "specific-modules",
    "public-api",
    "component-library",
    "reference-app",
    "docs-only",
}

KEBAB_RE = re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?$")
# Require full X.Y.Z form (with optional v prefix and pre-release/build suffix).
# Loose forms like `1`, `1.2`, `v2` are rejected; the user should write the
# explicit triple. CalVer (e.g. 2024.04.01) is accepted because it satisfies
# the X.Y.Z shape.
SEMVER_RE = re.compile(
    r"^v?\d+\.\d+\.\d+([.\-+][0-9A-Za-z][0-9A-Za-z.\-+]*)?$"
)
# A pin that stops short of X.Y.Z (`react@18`, `django==4.2`, `repo@v2`), as
# parse-target hands it back: the error names what is missing.
PARTIAL_PIN_RE = re.compile(r"^v?\d+(\.\d+)?$")
FULL_FORM = "write the full X.Y.Z (for example 1.2.3, v1.2.3, 1.2.3-rc.1 or 1.2.3+build.5)"
URL_RE = re.compile(r"^https?://", re.IGNORECASE)
# The shapes skf-resolve-package.py reads as a local path, Windows ones included.
LOCAL_PATH_RE = re.compile(r"[./\\~]|[A-Za-z]:[\\/]|file://", re.IGNORECASE)
# The quotes it takes off a target.
QUOTE_PAIRS = (('"', '"'), ("'", "'"), ("`", "`"), ("<", ">"))
# A piece that starts with a URL scheme, well formed or not (`ftp://x`, `https:/b.dev`): never read as a label.
URL_LIKE_RE = re.compile(r"^[a-z][a-z0-9+.-]*:/", re.IGNORECASE)
# A doc_urls string: entries split on commas, a label after this separator (a URL holds no `|` unescaped).
DOC_URL_LABEL_SEP = "|"
DOC_URLS_LIST_FORM = '[{"url": "https://a.dev/docs", "label": "Docs, v2"}]'


def _err(field: str, message: str) -> dict[str, str]:
    return {"field": field, "message": message}


def _version_error(value: str) -> str:
    partial = PARTIAL_PIN_RE.match(value)
    if partial:
        kind = "a major and minor version" if partial.group(1) else "a major version"
        return f"target_version {value!r} is {kind} only: {FULL_FORM}"
    return f"target_version {value!r} does not look like semver: {FULL_FORM}"


def split_doc_urls(value: str) -> tuple[list[dict[str, str]], list[str], list[dict[str, str]]]:
    """(the {url, label} entries, the entries that are no http(s) URL, the
    {url, label} entries whose label came after a comma) of a doc_urls string:
    split on commas, each entry a URL with an optional label after `|`, blank
    entries skipped. A piece that holds no `|` and does not start with a URL
    scheme, right after an entry with no label, is that entry's label: the
    `url,label` form Skill Forge 13.0's argument table gave, which its
    validator let through. Such pieces that follow it join that label, as
    written (`Docs, v2`), so a 13.0 label holding a comma stays whole; so
    does the rest of a URL that holds a comma, which 13.0 read the same way."""
    entries: list[dict[str, str]] = []
    bad: list[str] = []
    comma_labels: list[dict[str, str]] = []
    raw_label: list[str] = []  # the open comma label's pieces as written, blank ones included
    for raw in value.split(","):
        piece = raw.strip()
        open_label = bool(comma_labels) and bool(entries) and entries[-1] is comma_labels[-1]
        if not piece:
            if open_label:
                raw_label.append(raw)
            continue
        url, sep, label = piece.partition(DOC_URL_LABEL_SEP)
        url, label = url.strip(), label.strip()
        if not URL_RE.match(url) or len(url.split()) != 1:
            if sep or URL_LIKE_RE.match(piece):
                bad.append(piece)
            elif open_label:
                raw_label.append(raw)
                entries[-1]["label"] = ",".join(raw_label).strip()
            elif entries and "label" not in entries[-1]:
                raw_label = [raw]
                entries[-1]["label"] = piece
                comma_labels.append(entries[-1])
            else:
                bad.append(piece)
            continue
        entries.append({"url": url, "label": label} if label else {"url": url})
    return entries, bad, comma_labels


def _globs(value: Any) -> list[str]:
    """The globs of an `include` or `exclude` value: a comma-separated string or a list."""
    items = value.split(",") if isinstance(value, str) else value if isinstance(value, list) else []
    return [item.strip() for item in items if isinstance(item, str) and item.strip()]


def _sibling(filename: str):
    path = Path(__file__).resolve().parent / filename
    spec = importlib.util.spec_from_file_location(filename[:-3].replace("-", "_"), path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def match_include(inp: dict[str, Any], listing: list[str], truncated: bool = False) -> dict[str, Any]:
    """{unmatched, truncated}: the `include` globs of `inp` that match no path
    of `listing` the `exclude` globs leave, each as given, by
    skf-github-fetch.py's rules."""
    select = _sibling("skf-github-fetch.py").select
    excludes = _globs(inp.get("exclude"))
    unmatched = [glob for glob in _globs(inp.get("include")) if select(listing, [glob], excludes=excludes)[1]]
    return {"unmatched": unmatched, "truncated": truncated}


def _halt_reason(errors: list[dict[str, str]]) -> str | None:
    if not errors:
        return None
    missing_required = any(
        e["message"].startswith("missing required") or "is required" in e["message"]
        for e in errors
    )
    return "input-missing" if missing_required else "input-invalid"


def validate(inp: dict[str, Any]) -> dict[str, Any]:
    errors: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []

    target_repo = inp.get("target_repo")
    skill_name = inp.get("skill_name")

    # Ratify route: `from_brief` points at a pre-authored brief to ratify. When
    # supplied it is the source of truth: target_repo / skill_name are derived
    # from the brief, so they are neither required nor format-checked here, and
    # are ignored (with a warning) if also passed. A null `from_brief` is treated
    # as "absent" so callers can pass it unconditionally.
    from_brief = inp.get("from_brief")
    ratify_route = from_brief is not None
    if ratify_route:
        if not isinstance(from_brief, str):
            errors.append(
                _err(
                    "from_brief",
                    f"from_brief must be a string path to a skill-brief.yaml. "
                    f"Got type {type(from_brief).__name__}",
                )
            )
        elif not from_brief.strip():
            errors.append(
                _err(
                    "from_brief",
                    "from_brief is required but was empty: supply a path to a "
                    "skill-brief.yaml (file or containing directory)",
                )
            )
        else:
            # Valid from_brief value: flag any redundant derive-route args.
            if target_repo:
                warnings.append(
                    _err(
                        "target_repo",
                        "target_repo is ignored when from_brief is supplied: the "
                        "ratify route derives the target from the brief",
                    )
                )
            if skill_name:
                warnings.append(
                    _err(
                        "skill_name",
                        "skill_name is ignored when from_brief is supplied: the "
                        "ratify route derives the name from the brief",
                    )
                )

    # Required (derive route only): target_repo, skill_name
    if not ratify_route:
        if not target_repo:
            errors.append(_err("target_repo", "missing required argument target_repo"))
        if not skill_name:
            errors.append(_err("skill_name", "missing required argument skill_name"))

        # skill_name format
        if skill_name and isinstance(skill_name, str) and not KEBAB_RE.match(skill_name):
            errors.append(
                _err(
                    "skill_name",
                    f"skill_name must be kebab-case (lowercase letters/digits/hyphens, "
                    f"no leading or trailing hyphen). Got: {skill_name!r}",
                )
            )

    # source_type enum
    source_type_raw = inp.get("source_type", "source")
    if source_type_raw not in VALID_SOURCE_TYPES:
        errors.append(
            _err(
                "source_type",
                f"source_type must be one of {sorted(VALID_SOURCE_TYPES)}. Got: {source_type_raw!r}",
            )
        )
        # Treat as default for downstream conditional logic
        source_type = "source"
    else:
        source_type = source_type_raw

    # source_authority enum
    source_authority_raw = inp.get("source_authority", "community")
    if source_authority_raw not in VALID_SOURCE_AUTHORITIES:
        errors.append(
            _err(
                "source_authority",
                f"source_authority must be one of {sorted(VALID_SOURCE_AUTHORITIES)}. "
                f"Got: {source_authority_raw!r}",
            )
        )

    # scope_type enum (when present)
    scope_type = inp.get("scope_type")
    if scope_type is not None and scope_type not in VALID_SCOPE_TYPES:
        errors.append(
            _err(
                "scope_type",
                f"scope_type must be one of {sorted(VALID_SCOPE_TYPES)}. Got: {scope_type!r}",
            )
        )

    # target_version semver-ish
    target_version = inp.get("target_version")
    if target_version is not None:
        if not isinstance(target_version, str):
            errors.append(
                _err(
                    "target_version",
                    f"target_version must be a string. Got type {type(target_version).__name__}",
                )
            )
        elif not SEMVER_RE.match(target_version):
            errors.append(_err("target_version", _version_error(target_version)))

    # docs-only requires doc_urls (derive route only). On the ratify route the
    # brief on disk is the source of truth for source_type/doc_urls, so a
    # redundant `source_type: docs-only` arg must not HALT a run whose doc_urls
    # live in the brief rather than the args.
    doc_urls = inp.get("doc_urls")
    doc_url_entries = None
    if isinstance(doc_urls, str):
        doc_url_entries, bad, comma_labels = split_doc_urls(doc_urls)
        for entry in comma_labels:
            url, label = entry["url"], entry["label"]
            fix = (f"write {url}{DOC_URL_LABEL_SEP}{label}" if "," not in label else
                   f"write the JSON list form, {json.dumps([{'url': url, 'label': label}], ensure_ascii=False)}")
            whole = json.dumps([f"{url},{label}"], ensure_ascii=False)
            warnings.append(
                _err(
                    "doc_urls",
                    f"doc_urls entry {label!r} read as the label of {url}, the `url,label` form of Skill Forge "
                    f"13.0: {fix}, since a comma now separates entries. If {label!r} is part of the URL (a comma "
                    f"in its path or query), pass doc_urls as a JSON list instead, {whole}; if it is a URL of its "
                    f"own, give it its https://",
                )
            )
        for piece in bad:
            message = (
                f"doc_urls entry {piece!r} is not an http(s) URL: separate the entries with commas and put "
                f"a label after {DOC_URL_LABEL_SEP!r} (https://a.dev/api|API reference); a URL or label that "
                f"holds a comma needs the list form, {DOC_URLS_LIST_FORM}"
            )
            if ratify_route:  # the route reads doc_urls from the brief (gather-intent-ratify.md), never this argument
                warnings.append(_err("doc_urls", f"{message}: the ratify route reads doc_urls from the brief, "
                                                 "so this argument is not used"))
            else:
                errors.append(_err("doc_urls", message))
        doc_urls = doc_url_entries or bad
    if not ratify_route and source_type == "docs-only" and not doc_urls:
        errors.append(
            _err("doc_urls", "doc_urls is required when source_type is docs-only")
        )

    # reference-app requires include, derive route only: only the caller knows the pattern
    # surface, so step 3 has no headless boundary default for it (scope-definition.md §3).
    if not ratify_route and scope_type == "reference-app" and not inp.get("include"):
        errors.append(
            _err(
                "include",
                "include is required when scope_type is reference-app: pass the files or "
                "folders of the pattern surface as comma-separated globs",
            )
        )

    # target_repo shape (warning only: script doesn't HEAD-check). Skipped on
    # the ratify route, where target_repo is already flagged as ignored above:
    # a second "doesn't look like a URL" warning would just be noise.
    if not ratify_route and isinstance(target_repo, str) and target_repo:
        # As parse-target --local-first reads it next: without outer spaces and one pair of quotes, a path by its
        # shape, else a folder by that name.
        target = target_repo.strip()
        if len(target) >= 2 and (target[0], target[-1]) in QUOTE_PAIRS:
            target = target[1:-1].strip()
        looks_like_url = URL_RE.match(target) is not None
        looks_like_path = LOCAL_PATH_RE.match(target) is not None or os.path.isdir(target)
        if not (looks_like_url or looks_like_path):
            warnings.append(
                _err(
                    "target_repo",
                    f"target_repo does not look like a URL or absolute/relative path: {target_repo!r}",
                )
            )

    # Unknown fields → warn
    for key in inp:
        if key not in KNOWN_FIELDS:
            warnings.append(_err(key, f"unrecognized field {key!r}: passed through unchanged"))

    # Build normalized payload
    normalized: dict[str, Any] = dict(inp)
    normalized.setdefault("source_type", "source")
    # `source_authority` is intentionally NOT setdefault'd here for source-type targets:
    # the headless input gate's source-authority section (headless-args.md) runs
    # `gh api user` and may resolve to `official` for repos owned by the authenticated
    # user. Stamping a default at validator time would pre-empt the detection because
    # the gate treats the `normalized` object as the source of truth. Absence is the
    # signal "run detection."
    # The docs-only branch below still forces `community` since detection cannot apply.
    normalized.setdefault("scripts_intent", "detect")
    normalized.setdefault("assets_intent", "detect")
    if doc_url_entries is not None:
        normalized["doc_urls"] = doc_url_entries  # a string becomes the list every step reads

    # Force community when docs-only
    if normalized.get("source_type") == "docs-only":
        if normalized.get("source_authority") not in (None, "community"):
            warnings.append(
                _err(
                    "source_authority",
                    f"source_authority forced to 'community' because source_type=docs-only "
                    f"(was {normalized['source_authority']!r})",
                )
            )
        normalized["source_authority"] = "community"

    return {
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
        "normalized": normalized,
        "halt_reason": _halt_reason(errors),
    }


def validate_fields(inp: dict[str, Any], fields: list[str]) -> dict[str, Any]:
    """The verdict of validate() on the named fields alone: every finding on a
    field not named is left out, the required target_repo and skill_name
    checks included, so one value can be checked before the rest is known."""
    full = validate(inp)
    errors = [e for e in full["errors"] if e["field"] in fields]
    return {
        "valid": not errors,
        "errors": errors,
        "warnings": [w for w in full["warnings"] if w["field"] in fields],
        "normalized": {k: v for k, v in full["normalized"].items() if k in fields and k in inp},
        "halt_reason": _halt_reason(errors),
    }


def main() -> int:
    p = argparse.ArgumentParser(prog="skf-validate-brief-inputs")
    p.add_argument(
        "--json",
        help="JSON object as a string. If omitted, the script reads JSON from stdin.",
    )
    p.add_argument(
        "--only",
        action="append",
        choices=sorted(KNOWN_FIELDS),
        metavar="FIELD",
        help=("Check only this field (repeatable); the required target_repo and skill_name "
              "checks apply only to a named one."),
    )
    p.add_argument(
        "--tree-file",
        metavar="FILE",
        help=("The source's file listing (skf-detect-language.py --tree-file's forms): the output gains "
              "include_match, the include globs that match no listed file the exclude globs leave."),
    )
    args = p.parse_args()

    raw = args.json
    if raw is None:
        raw = sys.stdin.read()

    if not raw or not raw.strip():
        sys.stderr.write("skf-validate-brief-inputs: empty input\n")
        return 2

    try:
        inp = json.loads(raw)
    except json.JSONDecodeError as e:
        sys.stderr.write(f"skf-validate-brief-inputs: invalid JSON input: {e}\n")
        return 2

    if not isinstance(inp, dict):
        sys.stderr.write("skf-validate-brief-inputs: input must be a JSON object\n")
        return 2

    result = validate_fields(inp, args.only) if args.only else validate(inp)
    if args.tree_file is not None:
        try:
            listing, truncated = _sibling("skf-detect-language.py").read_tree_file(args.tree_file)
        except ValueError as e:
            sys.stderr.write(f"skf-validate-brief-inputs: {e}\n")
            return 2
        result["include_match"] = match_include(inp, listing, truncated)
    json.dump(result, sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")
    return 0 if result["valid"] else 1


def _force_utf8(*streams) -> None:
    """Reconfigure stdin and the JSON streams to UTF-8 (a Windows console uses cp1252)."""
    for stream in streams:
        if hasattr(stream, "reconfigure"):
            errors = getattr(stream, "errors", None)
            if errors is None:
                stream.reconfigure(encoding="utf-8")
            else:
                stream.reconfigure(encoding="utf-8", errors=errors)


if __name__ == "__main__":
    _force_utf8(sys.stdin, sys.stdout, sys.stderr)
    sys.exit(main())
