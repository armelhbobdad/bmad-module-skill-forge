# skill-check 1.2.0 goldens

These files prove that `skills/bmod-skf/scripts/skf-skill-check.py`, SKF's
Python port of [skill-check](https://github.com/thedaviddias/skill-check)
1.2.0, gives the same answers as the real tool in its default `parity`
profile. `tests/bmod-skf/test_skf_skill_check.py` compares the port with every
golden here; the tests never run Node.

## How the goldens were captured

Captured once, on 2026-12-12, with:

```sh
python3 test/fixtures/skill-check-1.2.0/capture_goldens.py
```

For each entry of `manifest.json` the script builds the corpus in a fresh
temporary folder and runs, from that folder:

```sh
npx -y skill-check@1.2.0 <args> --no-security-scan   # --no-security-scan for check only
```

with `NO_COLOR=1`, `SKILL_CHECK_NO_BANNER=1` and `CI` unset. It records the
exit code, stdout and stderr in `goldens/<id>.json`, plus, for a `fix` entry,
every file under the target after the run. `goldens/_capture.json` records the
versions: npx 11.21.3, Node v26.15.0, ICU 78.3, locale en-US, and yaml 2.9.1
(the copy skill-check 1.2.0 resolved). Run it again with `--only <id>` to
recapture one entry after changing its case.

## Layout

- `upstream/`: the `fixtures/` tree and the docs skill
  `split-into-references` from the skill-check repository, as they are at
  1.2.0. They are MIT licensed; `LICENSE-skill-check` is skill-check's license
  and covers them.
- `synthetic.json`: SKF's own cases, a map of path to file content written with
  ASCII escapes so that byte order marks, CRLF line endings, tabs and other
  characters `.gitattributes` would normalise survive the checkout. They cover
  every rule and every JavaScript hazard the port has to match: YAML 1.2 core
  scalars and duplicate keys, UTF-16 lengths, the JavaScript whitespace set,
  `\r?\n` splits, `localeCompare` ordering, the `skills` segment in the path,
  globs, config files, baselines and `--fix`.
- `manifest.json`: one entry per golden: its arguments, how to compare it
  (`json` by default, `text`, or `exit`), whether it runs `--fix`, and the
  documented deviation, if any.
- `js_cases.json`: YAML snippets, strings and numbers for which
  `goldens/_javascript.json` holds JavaScript's own answer (the yaml
  package's parse, `localeCompare` and code-unit sort orders, Number and
  String conversions). The port's primitives are tested against them.
- `goldens/`: the captured outputs.

## What is compared

- JSON and SARIF: equal after dropping the port's additive keys (`fixes`,
  `filesUpdated`, `tool`) and the SARIF tool driver. A YAML parse error is
  compared by rule id and position only, since its message comes from another
  parser. The serializer is checked against `JSON.stringify(data, null, 2)` on
  every golden.
- Text (`diff`, `rules`): byte for byte.
- `--fix`: the report after the fix is equal; each file's frontmatter is equal
  as parsed YAML, key order included, and its body is byte for byte equal. The
  port runs these goldens with `--fix-description`, since skill-check's `--fix`
  also rewrites descriptions.

## Documented deviations

The port edits frontmatter in place and never discards what it cannot read, so
four `--fix` goldens are checked as deviations instead:

- `fix-bad-yaml`, `fix-bom`, `fix-unclosed`: skill-check writes a new
  frontmatter block over (or above) one it cannot parse; the port leaves the
  file as it was and reports the fix as not applied, with the reason.
- `fix-no-blank-line`: skill-check also inserts a blank line between the
  frontmatter and the body; the port leaves the body as it was.

One YAML input differs: a `%YAML 1.1` directive switches the yaml package to
its YAML 1.1 schema, while the port always reads YAML 1.2 core. A frontmatter
block can only hold a directive when a later `---` line carries more text.
