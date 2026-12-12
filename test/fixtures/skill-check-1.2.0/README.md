# skill-check 1.2.0 goldens

These files prove that `skills/bmod-skf/scripts/skf-skill-check.py`, SKF's
Python port of [skill-check](https://github.com/thedaviddias/skill-check)
1.2.0, gives the same answers as the real tool in its default `parity`
profile. `tests/bmod-skf/test_skf_skill_check.py` compares the port with every
golden here; the tests never run Node.

## How the goldens were captured

Captured on 2026-12-12, with:

```sh
python3 test/fixtures/skill-check-1.2.0/capture_goldens.py
```

For each entry of `manifest.json` the script builds the corpus in a fresh
temporary folder and runs, from that folder:

```sh
npx -y skill-check@1.2.0 <args> --no-security-scan   # --no-security-scan for check only
```

with `NO_COLOR=1`, `SKILL_CHECK_NO_BANNER=1`, `LANG` and `LC_ALL` set to
`en_US.UTF-8`, and `CI` unset. Node's `localeCompare` follows `LANG` and
`LC_ALL` (a Danish locale sorts `aa` after `zebra`), so the script pins both
for every Node and npx call. It records the exit code, stdout and stderr in
`goldens/<id>.json`, plus, for a `fix` entry, every file under the target
after the run. `goldens/_capture.json` records the versions: npx 11.21.3,
Node v26.15.0, ICU 78.3, locale en-US, and yaml 2.9.1 (the copy skill-check
1.2.0 resolved; it asks for `yaml ^2.8.2` and ships no lock file, so a later
npx cache may resolve another 2.x).

To recapture part of the set after changing a case:

```sh
python3 test/fixtures/skill-check-1.2.0/capture_goldens.py --only <id> [--only <id>]...
python3 test/fixtures/skill-check-1.2.0/capture_goldens.py --js   # goldens/_javascript.json only
```

A partial recapture first checks Node, ICU, the locale and the yaml version
against `_capture.json` and refuses to write anything when one differs; it
then appends the date and the ids to `recaptured` in `_capture.json`. The
review of PR #1323 added the goldens from `ctl-chars` on and recaptured
`body-rules` (its `tokens-5000` case now holds exactly 5000 tokens) and
`_javascript.json` that way, in the same environment.

## Layout

- `upstream/`: the `fixtures/` tree and the docs skill
  `split-into-references` from the skill-check repository, as they are at
  1.2.0. They are MIT licensed; `LICENSE-skill-check` is skill-check's license
  and covers them.
- `synthetic.json`: SKF's own cases, a map of path to file content written with
  ASCII escapes so that byte order marks, CRLF line endings, tabs, control
  characters and other characters `.gitattributes` would normalise survive the
  checkout. They cover every rule and every JavaScript hazard the port has to
  match: YAML 1.2 core scalars and duplicate keys, control characters, alias
  limits, surrogate escapes, integers past 2^53, UTF-16 lengths, the
  JavaScript whitespace set, `\r?\n` splits, `localeCompare` ordering, the
  `skills` segment in the path, globs and the folders an exclude prunes,
  config files, baselines, the exact limits of each rule and `--fix`.
- `symlinks.json`: a map of link path to relative target, made after the
  files: a symlinked skill folder, a symlinked `SKILL.md`, a broken link, a
  `.claude/skills` link and a symlinked root. Where links cannot be made
  (Windows without the privilege), the tests skip the goldens marked
  `symlinks`.
- `manifest.json`: one entry per golden: its arguments, how to compare it
  (`json` by default, `text`, or `exit`), whether it runs `--fix` or needs
  symlinks, and the documented deviation, if any.
- `js_cases.json`: YAML snippets, strings and numbers for which
  `goldens/_javascript.json` holds JavaScript's own answer (the yaml
  package's parse or its error, `localeCompare` and code-unit sort orders,
  Number and String conversions). The port's primitives are tested against
  them.
- `goldens/`: the captured outputs.

## What is compared

- JSON: byte for byte. The port's stdout must start with the golden's stdout,
  up to its closing brace, and then hold only the port's additive keys
  (`fixes`, `filesUpdated`, `tool`). Key order, spacing and number forms
  (`70`, never `70.0`) all count. One part is masked: the parser's own words
  after `invalid YAML frontmatter: `, which come from PyYAML, not the yaml
  package. The rule id, file, line and column of that diagnostic are still
  compared (skill-check always reports it at 1:1).
- SARIF: byte for byte after replacing the tool driver's name, version and
  link with its rules.
- Text (`diff`, `rules`): byte for byte.
- `--fix`: the report after the fix is equal; each file's frontmatter is equal
  as parsed YAML, key order included, and its body is byte for byte equal. A
  second run must find nothing to fix and change no byte. The port runs these
  goldens with `--fix-description`, since skill-check's `--fix` also rewrites
  descriptions; the exact bytes the port writes are pinned by unit tests.
- Exit goldens: the exit code, and nothing on stdout.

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

Some inputs have no golden because the port refuses them on purpose (exit 2,
covered by unit tests): extglobs and `(a|b)` groups in any pattern, and POSIX
classes such as `[[:alpha:]]` in include and exclude patterns, which the
picomatch 2.3.2 under skill-check's fast-glob misreads (it compiles
`[[:alpha:]]rder3/SKILL.md` to `[a-zA-Z]rder3\/.md`). A symlink cycle has no
golden either: fast-glob follows it until the system refuses the path (on
Linux, a link back to `skills/` gives 41 copies of one skill, each flagged as
a duplicate), while the port stops at a link back to a folder already on the
walk and checks the skill once.
