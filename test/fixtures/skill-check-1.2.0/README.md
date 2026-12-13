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
after the run (the target itself when it is a file). `goldens/_capture.json` records the versions: npx 11.21.3,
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
`_javascript.json` that way, in the same environment. Its second round added
the goldens from `exclude-dir-trailing-slash` on: excludes that end in a
slash, brace ranges past the limit, reversed or with a step (in include
patterns and in the allowlist), an anchor defined again after it was aliased,
a fan of symlinks, a fix through two paths to one file and a fix of a lone
surrogate escape. Its third round added the goldens from
`alias-weight-whole-node` on: alias weights counted over a whole node, keys
written as aliases, mutually recursive lists turned into text, a chain of
1000 nested aliases beside an ordinary skill, lists that reach back to the
outermost one, a fix of a `SKILL.md` given as the target, a bracket and an
escaped bracket in a folder segment, and braces around a globstar in a config
include and exclude (1.2.0 splits `--include` and `--exclude` values at
commas, so those two goldens use config files). Its fourth round added the
goldens from `glob-bracket-include-matches-both` on: a bracket that matches
its class or its own text (a Next.js `app/[locale]/` tree, as an include and
as an exclude), includes with escaped braces, includes with no glob
characters, and list and mapping keys named from their source. Its fifth
round added the goldens from `yaml-flow-question-marks-and-colons` on: `?`
and `:` inside and at the start of plain scalars in flow collections, tagged
lists and mappings that hold themselves, the non-specific tag `!`, a quoted
key nested past 80 columns, and a negated class and a segment starting with
`!` in include and exclude patterns. Its sixth round added the goldens from
`glob-dash-class-include` on: a `-` at the end of a negated class in an
include, an exclude and the allowlist, beside ranges, and an allowlist range
written out of order, which minimatch drops.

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
  `.claude/skills` link, a symlinked root, a fan of links (two links per
  folder, three folders deep) and a `SKILL.md` reached through two paths that
  `--fix` rewrites. Where links cannot be made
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
- Text (`diff`, `rules`): byte for byte. The port escapes control characters
  from skill files in `diff` text as it does in `check` text, where 1.2.0
  prints them raw; no `diff` golden holds one, and unit tests pin the escapes.
- `--fix`: the report after the fix is equal; each file's frontmatter is equal
  as parsed YAML, key order included, and its body is byte for byte equal. No
  temporary file is left anywhere in the corpus. A second run must find
  nothing to fix, change no byte and add no file, except for
  `fix-two-paths-one-file`: two paths in folders named differently lead to
  one file, so each run renames it for the path fixed last, in 1.2.0 as in
  the port. The port runs these goldens with `--fix-description`, since
  skill-check's `--fix` also rewrites descriptions; the exact bytes the port
  writes are pinned by unit tests.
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
`[[:alpha:]]rder3/SKILL.md` to `[a-zA-Z]rder3\/.md`), and a brace expansion
that gives more than 100000 include or exclude patterns, where 1.2.0 stops
near 130000 with "Maximum call stack size exceeded", and regular-expression
text that picomatch passes into its regex: a `|` or a `"` outside a bracket,
or an escape such as `\d` inside a bracket or out. A symlink cycle has no
golden either: fast-glob follows it until the system refuses the path. On
Linux a link back to `skills/` gives 41 copies of one skill, each flagged as
a duplicate; when the cycle sits beside other links (`skills/alpha/loop`
pointing at `..` next to `skills/beta` pointing at `alpha`), 1.2.0 stops
instead with exit 2, `ELOOP: too many symbolic links encountered, scandir
...`, and prints nothing. The port stops at a link back to a folder already
on the walk and checks each skill once per path.

Unit tests, not goldens, cover what the corpus cannot hold: folders that
cannot be read (1.2.0's `EACCES` message, reproduced), names and arguments
that are not valid UTF-8, files and folders swapped for symlinks during a
write, temporary names already taken, read-only folders and mounts, report
paths that are folders, link loops or links to missing folders, or that hold a
NUL, absolute patterns, and the inputs 1.2.0 takes many seconds on (a 4-level
fan of empty list aliases, 26 s; a 5-level one, which stops with "Invalid
string length", exit 2; and lists that reach back to the outermost one, 40 s
at 5 levels of 100). Every test that could grow without bound runs in a child
process with a timeout and, on POSIX, a 2 GiB address-space limit.

The script's docstring lists every other difference: the `--fix` and report
writes that differ (a read-only file or folder, a hard link it splits, a
report it cannot write), the YAML cases PyYAML reads otherwise (a lone CR,
anchor names, deep flow nesting, tagged values turned into text, the name of
a list or mapping used as a key, the stand-in characters), the discovery
cases fast-glob reads otherwise (the base folder each pattern starts from,
brace grammar, a leading `!` and `(x)`, astral characters, the order of
names beyond Latin letters, a backslash in a folder name, a current folder
whose name is not valid UTF-8), and the skf profile's own choices.
