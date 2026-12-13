/**
 * Tests for tools/tool-requirements.js
 *
 * `npm run validate:tool-requirements` runs this tool with --check in CI.
 * These tests pin each kind of mismatch it reports (the generated table, the
 * generated Tested on column of the README Acknowledgements table, the
 * prose minimums and the README badge, engines.node, .nvmrc, the workflows'
 * node-version and python-version, written out or in a matrix, the
 * ast-grep-cli pin, the README Acknowledgements rows, the list's own schema),
 * --write, and the PEP 723 requires-python headers under skills/.
 *
 * Each case copies the files the tool reads into a throwaway folder, changes
 * one thing and runs the tool there through --root. Expected line numbers are
 * looked up in the copy, so an unrelated docs edit does not break a test.
 *
 * The checkout is in the SKF 13 layout (a skills/bmod-skf/ record marker):
 * the list is read at skills/bmod-skf/scripts/shared/tool-requirements.yaml
 * (or at src/shared/ while it is still there), each message and the table's
 * generated note name that path, a workflows entry needs a skills/skf-<name>
 * folder, and the requires-python headers are read under skills/. A copy in
 * the SKF 12 layout (no marker) reads src/shared/tool-requirements.yaml and
 * src/skf-<name> folders.
 */

const assert = require('node:assert');
const { spawnSync } = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

const REPO = path.join(__dirname, '..');
const TOOL = path.join(REPO, 'tools', 'tool-requirements.js');
const {
  compareVersions,
  lowerBound,
  readRequiresPython,
  loadRequirements,
  renderTable,
  renderAcknowledgements,
  checkAll,
  REQUIREMENTS,
  PREREQUISITES_DOC,
  START,
  ACKNOWLEDGEMENTS_START,
  ACKNOWLEDGEMENTS_END,
  requirementsFile,
} = require(TOOL);

const { LAYOUTS } = require(path.join(REPO, 'tools', 'layout.js'));

const V13_REQUIREMENTS = 'skills/bmod-skf/scripts/shared/tool-requirements.yaml';

const FIXTURE_FILES = [
  V13_REQUIREMENTS,
  PREREQUISITES_DOC,
  'docs/index.md',
  'README.md',
  'CONTRIBUTING.md',
  'package.json',
  '.nvmrc',
  '.github/workflows/quality.yaml',
  '.github/workflows/release.yaml',
  '.github/workflows/install-smoke.yaml',
];

let passed = 0;
let failed = 0;
const tmpRoots = [];

function test(name, fn) {
  try {
    fn();
    passed += 1;
    console.log(`\u001B[32m✓\u001B[0m ${name}`);
  } catch (error) {
    failed += 1;
    console.log(`\u001B[31m✗\u001B[0m ${name}`);
    console.log(`  ${error.message}`);
  }
}

/**
 * A copy of the files the tool reads in the checkout's SKF 13 layout: its
 * record marker, and an empty skills/skf-<name> folder per workflow.
 */
function makeRoot() {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'toolreq-'));
  tmpRoots.push(root);
  const markers = LAYOUTS.v13.markers.filter((file) => fs.existsSync(path.join(REPO, file)));
  for (const file of [...FIXTURE_FILES, ...markers]) {
    const target = path.join(root, file);
    fs.mkdirSync(path.dirname(target), { recursive: true });
    fs.copyFileSync(path.join(REPO, file), target);
  }
  for (const name of skillFolders()) fs.mkdirSync(path.join(root, 'skills', name), { recursive: true });
  return root;
}

/** The checkout's skf-<name> skill folders. */
function skillFolders() {
  return fs
    .readdirSync(path.join(REPO, 'skills'), { withFileTypes: true })
    .filter((entry) => entry.isDirectory() && entry.name.startsWith('skf-'))
    .map((entry) => entry.name);
}

/**
 * makeRoot() in the SKF 12 layout: the list at src/shared/, no record, and a
 * src/skf-<name> folder for each skills/skf-<name> one.
 */
function makeV12Root() {
  const root = makeRoot();
  write(root, REQUIREMENTS, read(root, V13_REQUIREMENTS));
  fs.rmSync(path.join(root, 'skills'), { recursive: true });
  for (const name of skillFolders()) fs.mkdirSync(path.join(root, 'src', name), { recursive: true });
  return root;
}

/** The checkout's tested versions of a tool, as findings list them. */
function testedList(key) {
  return loadRequirements(REPO).data.tools[key].tested.join(', ');
}

/** testedList(key) escaped for a RegExp. */
function testedPattern(key) {
  return testedList(key).replaceAll('.', String.raw`\.`);
}

function read(root, file) {
  return fs.readFileSync(path.join(root, file), 'utf8');
}

function write(root, file, body) {
  const target = path.join(root, file);
  fs.mkdirSync(path.dirname(target), { recursive: true });
  fs.writeFileSync(target, body);
}

/** Replace the first occurrence of `from`, which must exist. */
function edit(root, file, from, to) {
  const body = read(root, file);
  assert.ok(body.includes(from), `${file} holds no ${JSON.stringify(from)}`);
  write(root, file, body.replace(from, to));
}

/** The 1-based line of the first line of `file` holding `text`. */
function lineOf(root, file, text) {
  const index = read(root, file)
    .split('\n')
    .findIndex((line) => line.includes(text));
  assert.notStrictEqual(index, -1, `${file} holds no ${JSON.stringify(text)}`);
  return index + 1;
}

function run(root, flags = ['--check'], env = {}) {
  const childEnv = { ...process.env, ...env };
  if (!('GITHUB_ACTIONS' in env)) delete childEnv.GITHUB_ACTIONS;
  const result = spawnSync(process.execPath, [TOOL, '--root', root, ...flags], { encoding: 'utf8', env: childEnv });
  return { status: result.status, out: result.stdout + result.stderr };
}

/** Run --check and expect exit 1 with a finding at file:line. */
function expectFinding(root, file, line, pattern) {
  const { status, out } = run(root);
  assert.strictEqual(status, 1, out);
  const finding = out.split('\n').find((text) => text.startsWith(`${file}:${line}: `));
  assert.ok(finding, `no finding at ${file}:${line} in:\n${out}`);
  if (pattern) assert.match(finding, pattern);
}

// --- Pure helpers ---

test('compareVersions reads missing parts as 0', () => {
  assert.strictEqual(compareVersions('22', '22.0.0'), 0);
  assert.strictEqual(compareVersions('3.10', '3.11'), -1);
  assert.strictEqual(compareVersions('0.45', '0.45.3'), -1);
  assert.strictEqual(compareVersions('0.46.0', '0.45.3'), 1);
});

test('lowerBound takes the >= clause of a requires-python specifier', () => {
  assert.strictEqual(lowerBound('>=3.10'), '3.10');
  assert.strictEqual(lowerBound('>=3.11,<4'), '3.11');
  assert.strictEqual(lowerBound('<4, >= 3.9'), '3.9');
  assert.strictEqual(lowerBound('==3.12'), null);
});

test('readRequiresPython reads the # /// script block, not a docstring that quotes one', () => {
  const header = readRequiresPython(['# /// script', '# requires-python = ">=3.11"', '# dependencies = []', '# ///', '"""x"""']);
  assert.deepStrictEqual(header, { spec: '>=3.11', line: 2 });
  assert.strictEqual(readRequiresPython(['"""', 'requires-python = ">=3.10"', '"""']), null);
});

test('renderTable: one row per tool with its minimum and tested versions, then the fixed rows', () => {
  const tools = loadRequirements(REPO).data.tools;
  const table = renderTable(tools);
  assert.match(table[0], /^\| Tool +\| Used for +\| Minimum +\| Tested on +\| Install +\|$/);
  assert.match(table[1], /^\| -+ \| -+ \| -+ \| -+ \| -+ \|$/);
  assert.strictEqual(table.length, 2 + Object.keys(tools).length + 2);
  const astGrep = table.find((row) => row.startsWith('| `ast-grep` (CLI'));
  const cells = astGrep.split(' | ').map((cell) => cell.trim());
  assert.deepStrictEqual(cells.slice(2, 4), [tools.ast_grep.minimum, tools.ast_grep.tested.join(', ')]);
  // No minimum reads `none`, and no tested version `not recorded`.
  const unrecorded = renderTable({ ...tools, qmd: { ...tools.qmd, minimum: null, tested: [] } });
  assert.match(
    unrecorded.find((row) => row.startsWith('| `qmd`')),
    /\| none +\| not recorded +\|/,
  );
  for (const name of ['`git`', '`tessl`', '`skill-check`']) {
    assert.ok(
      table.some((row) => row.startsWith(`| ${name}`)),
      `no ${name} row`,
    );
  }
  assert.match(table.at(-1), /SNYK_TOKEN/);
  assert.ok(new Set(table.map((row) => row.length)).size === 1, 'rows are not padded to the same width');
});

// --- The repository and a clean copy ---

test('the repository agrees with its tool list', () => {
  const { status, out } = run(REPO);
  assert.strictEqual(status, 0, out);
  assert.match(out, /Tool versions agree with skills\/bmod-skf\/scripts\/shared\/tool-requirements\.yaml/);
});

test('a copy of the repository passes', () => {
  const { status, out } = run(makeRoot());
  assert.strictEqual(status, 0, out);
});

// --- Prose minimums ---

test('the README install line: a Node.js minimum that differs', () => {
  const root = makeRoot();
  edit(root, 'README.md', '[Node.js](https://nodejs.org/) >= 22', '[Node.js](https://nodejs.org/) >= 20');
  expectFinding(root, 'README.md', lineOf(root, 'README.md', 'nodejs.org/) >= 20'), /says 20, but the Node\.js minimum .* is 22/);
});

test('the README Python badge', () => {
  const root = makeRoot();
  edit(root, 'README.md', 'python-%3E%3D3.11', 'python-%3E%3D3.10');
  expectFinding(root, 'README.md', lineOf(root, 'README.md', 'python-%3E%3D3.10'), /Python badge says >=3\.10/);
});

test('docs/index.md: a Python minimum that differs', () => {
  const root = makeRoot();
  edit(root, 'docs/index.md', '[Python](https://www.python.org/) >= 3.11', '[Python](https://www.python.org/) >= 3.10');
  expectFinding(root, 'docs/index.md', lineOf(root, 'docs/index.md', 'python.org/) >= 3.10'), /Python minimum .* is 3\.11/);
});

test('the docs/getting-started.md install line, written with ≥', () => {
  const root = makeRoot();
  edit(root, PREREQUISITES_DOC, 'Python ≥ 3.11', 'Python ≥ 3.12');
  expectFinding(root, PREREQUISITES_DOC, lineOf(root, PREREQUISITES_DOC, 'Python ≥ 3.12'), /"Python ≥ 3\.12" says 3\.12/);
});

test('CONTRIBUTING.md: a Node.js minimum that differs', () => {
  const root = makeRoot();
  edit(root, 'CONTRIBUTING.md', '[Node.js](https://nodejs.org/) >= 22', '[Node.js](https://nodejs.org/) >= 21');
  expectFinding(root, 'CONTRIBUTING.md', lineOf(root, 'CONTRIBUTING.md', 'nodejs.org/) >= 21'));
});

test('any other docs page: "Node ≥ 20"', () => {
  const root = makeRoot();
  write(root, 'docs/extra.md', '# Extra\n\nYou need Node ≥ 20.\n');
  expectFinding(root, 'docs/extra.md', 3, /"Node ≥ 20" says 20/);
});

test('an install line that no longer states the minimum in a form the check reads', () => {
  const root = makeRoot();
  edit(root, 'docs/index.md', '[Python](https://www.python.org/) >= 3.11', '[Python](https://www.python.org/) 3.11 or newer');
  expectFinding(root, 'docs/index.md', 1, /no copy of the Python minimum: the install line must say "Python >= 3\.11"/);
});

// --- Copies outside the docs ---

test('package.json engines.node', () => {
  const root = makeRoot();
  edit(root, 'package.json', '"node": ">=22.0.0"', '"node": ">=20.0.0"');
  expectFinding(root, 'package.json', lineOf(root, 'package.json', '"node": ">=20.0.0"'), /engines\.node is ">=20\.0\.0"/);
});

test('.nvmrc', () => {
  const root = makeRoot();
  write(root, '.nvmrc', '23\n');
  expectFinding(root, '.nvmrc', 1, new RegExp(String.raw`not a Node\.js tested version .* \(${testedPattern('node')}\)`));
});

test('the install smoke test runs the Node.js minimum', () => {
  const root = makeRoot();
  const file = '.github/workflows/install-smoke.yaml';
  edit(root, file, 'node-version: "22"', 'node-version: "20"');
  expectFinding(root, file, lineOf(root, file, 'node-version: "20"'), /runs the Node\.js minimum .* \(22\)/);
});

test('the install smoke test sets no node-version', () => {
  const root = makeRoot();
  const file = '.github/workflows/install-smoke.yaml';
  edit(root, file, '          node-version: "22"\n', '');
  expectFinding(root, file, 1, /no node-version: the install smoke test runs the Node\.js minimum \(22\)/);
});

test('another workflow: a node-version that is not a tested version', () => {
  const root = makeRoot();
  const file = '.github/workflows/extra.yaml';
  write(
    root,
    file,
    `name: Extra
"on": push
jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/setup-node@v6
        with:
          node-version: "20"
`,
  );
  expectFinding(
    root,
    file,
    lineOf(root, file, 'node-version: "20"'),
    new RegExp(String.raw`node-version 20 is not a Node\.js tested version .* \(${testedPattern('node')}\)`),
  );
});

test('a CI python-version that is not a tested version', () => {
  const root = makeRoot();
  const file = '.github/workflows/quality.yaml';
  edit(root, file, 'python-version: "3.12"', 'python-version: "3.13"');
  expectFinding(
    root,
    file,
    lineOf(root, file, 'python-version: "3.13"'),
    new RegExp(String.raw`python-version 3\.13 is not a Python tested version .* \(${testedPattern('python')}\)`),
  );
});

test('the release workflow python-version', () => {
  const root = makeRoot();
  const file = '.github/workflows/release.yaml';
  edit(root, file, 'python-version: "3.12"', 'python-version: "3.10"');
  expectFinding(root, file, lineOf(root, file, 'python-version: "3.10"'));
});

test('no workflow runs the Python minimum', () => {
  const root = makeRoot();
  const file = '.github/workflows/quality.yaml';
  edit(root, file, 'python-version: "3.11"', 'python-version: "3.12"');
  const { status, out } = run(root);
  assert.strictEqual(status, 1, out);
  assert.match(out, /no workflow runs Python 3\.11, the minimum/);
});

test('a matrix and a list are read item by item, each at its line and once; another expression is skipped', () => {
  const root = makeRoot();
  // The matrix below is left as the only run of the Python minimum.
  edit(root, '.github/workflows/quality.yaml', 'python-version: "3.11"', 'python-version: "3.12"');
  const file = '.github/workflows/extra.yaml';
  write(
    root,
    file,
    `name: Extra
"on": push
jobs:
  test:
    strategy:
      matrix:
        python: ["3.11", "3.10"]
        node: ["24"]
        include:
          - node: "20"
    runs-on: ubuntu-latest
    steps:
      - uses: actions/setup-python@v6
        with:
          python-version: \${{ matrix.python }}
      - uses: astral-sh/setup-uv@v8.2.0
        with:
          python-version: \${{ matrix.python }}
      - uses: actions/setup-node@v6
        with:
          node-version: \${{ matrix.node }}
      - uses: actions/setup-python@v6
        with:
          python-version: ["3.12", "3.13"]
      - uses: actions/setup-python@v6
        with:
          python-version: \${{ inputs.python }}
`,
  );
  const { status, out } = run(root);
  assert.strictEqual(status, 1, out);
  assert.deepStrictEqual(
    out.split('\n').filter((line) => /^\S+:\d+: /.test(line)),
    [
      `${file}:${lineOf(root, file, '- node: "20"')}: node-version 20 is not a Node.js tested version in ${V13_REQUIREMENTS} (${testedList('node')})`,
      `${file}:${lineOf(root, file, 'python: ["3.11", "3.10"]')}: python-version 3.10 is not a Python tested version in ${V13_REQUIREMENTS} (${testedList('python')})`,
      `${file}:${lineOf(root, file, '["3.12", "3.13"]')}: python-version 3.13 is not a Python tested version in ${V13_REQUIREMENTS} (${testedList('python')})`,
    ],
  );
});

test('a multi-line value, an alias and the with: of a reusable workflow call are read too', () => {
  const root = makeRoot();
  const file = '.github/workflows/extra.yaml';
  write(
    root,
    file,
    `name: Extra
"on": push
jobs:
  test:
    runs-on: ubuntu-latest
    env:
      PYTHON: &python "3.8"
    steps:
      - uses: actions/setup-python@v6
        with:
          python-version: |
            3.12
            3.9
      - uses: astral-sh/setup-uv@v8.2.0
        with:
          python-version: *python
  call:
    uses: ./.github/workflows/reusable.yaml
    with:
      node-version: "21"
`,
  );
  const { status, out } = run(root);
  assert.strictEqual(status, 1, out);
  assert.deepStrictEqual(
    out.split('\n').filter((line) => /^\S+:\d+: /.test(line)),
    [
      `${file}:${lineOf(root, file, 'node-version: "21"')}: node-version 21 is not a Node.js tested version in ${V13_REQUIREMENTS} (${testedList('node')})`,
      `${file}:${lineOf(root, file, 'python-version: |')}: python-version 3.9 is not a Python tested version in ${V13_REQUIREMENTS} (${testedList('python')})`,
      `${file}:${lineOf(root, file, '&python "3.8"')}: python-version 3.8 is not a Python tested version in ${V13_REQUIREMENTS} (${testedList('python')})`,
    ],
  );
});

test('a workflow that is not YAML: its versions cannot be read', () => {
  const root = makeRoot();
  const file = '.github/workflows/extra.yaml';
  write(root, file, 'jobs:\n  build: [\n');
  const { status, out } = run(root);
  assert.strictEqual(status, 1, out);
  assert.match(out, /^\.github\/workflows\/extra\.yaml:\d+: not valid YAML: .+ \(its node-version and python-version are not checked\)$/m);
});

test('the ast-grep-cli pin in test:python', () => {
  const root = makeRoot();
  const pin = /--with ast-grep-cli==([^\s"]+)/.exec(JSON.parse(read(root, 'package.json')).scripts['test:python'])[1];
  edit(root, 'package.json', `ast-grep-cli==${pin}`, 'ast-grep-cli==0.45.2');
  expectFinding(
    root,
    'package.json',
    lineOf(root, 'package.json', '"test:python"'),
    /ast-grep-cli==0\.45\.2, which is not an ast-grep tested version/,
  );
});

test('a README Acknowledgements row for every tier and optional tool', () => {
  const root = makeRoot();
  const row = read(root, 'README.md')
    .split('\n')
    .find((line) => line.startsWith('| [QMD]('));
  edit(root, 'README.md', `${row}\n`, '');
  expectFinding(root, 'README.md', lineOf(root, 'README.md', '## Acknowledgements'), /no row for qmd \(a row whose link text is "QMD"/);
});

// --- The README Acknowledgements table's Tested on column ---

/** The README lines between the Acknowledgements markers, markers included. */
function acknowledgementsBlock(root) {
  const lines = read(root, 'README.md').split('\n');
  return lines.slice(lines.indexOf(ACKNOWLEDGEMENTS_START), lines.indexOf(ACKNOWLEDGEMENTS_END) + 1);
}

test("renderAcknowledgements: each row keeps its Tool and Role cells and gains its tool's tested versions", () => {
  const tools = loadRequirements(REPO).data.tools;
  const table = renderAcknowledgements(tools, [
    ['[QMD](https://github.com/tobi/qmd)', 'Search (Deep tier)'],
    ['[BMAD Method](https://github.com/bmad-code-org/BMAD-METHOD)', 'Framework'],
    ['[Snyk Agent Scan](https://github.com/snyk/agent-scan)', String.raw`Scanner \| optional`],
  ]);
  assert.match(table[0], /^\| Tool +\| Role in SKF +\| Tested on +\|$/);
  assert.match(table[1], /^\| -+ \| -+ \| -+ \|$/);
  const cells = (row) =>
    row
      .split(/(?<!\\)\|/)
      .slice(1, -1)
      .map((cell) => cell.trim());
  assert.deepStrictEqual(cells(table[2]), ['[QMD](https://github.com/tobi/qmd)', 'Search (Deep tier)', tools.qmd.tested.join(', ')]);
  // A row no tool names (no acknowledged_as) has a blank Tested on cell.
  assert.deepStrictEqual(cells(table[3]).at(-1), '');
  // A tool with no tested version reads `not recorded`; an escaped pipe stays in its cell.
  assert.deepStrictEqual(cells(table[4]), [
    '[Snyk Agent Scan](https://github.com/snyk/agent-scan)',
    String.raw`Scanner \| optional`,
    'not recorded',
  ]);
  assert.ok(new Set(table.map((row) => row.length)).size === 1, 'rows are not padded to the same width');
});

test("the README Acknowledgements table shows every acknowledged tool's tested versions", () => {
  const tools = loadRequirements(REPO).data.tools;
  const rows = acknowledgementsBlock(REPO).filter((line) => line.startsWith('| ['));
  for (const tool of Object.values(tools)) {
    if (tool.acknowledged_as === undefined) continue;
    const row = rows.find((line) => line.startsWith(`| [${tool.acknowledged_as}](`));
    assert.ok(row, `no row for ${tool.acknowledged_as}`);
    const tested = tool.tested.length > 0 ? tool.tested.join(', ') : 'not recorded';
    assert.strictEqual(
      row
        .split(/(?<!\\)\|/)
        .at(-2)
        .trim(),
      tested,
      row,
    );
  }
});

test('a hand edit to the Tested on column is reported, and --write puts it back', () => {
  const qmdRow = (root) =>
    read(root, 'README.md')
      .split('\n')
      .find((line) => line.startsWith('| [QMD]('));
  const noteLine = (root) => acknowledgementsBlock(root).find((line) => line.startsWith('<!-- The Tested on column'));
  // Versions as a hand might write them (any spacing, any case, a leading v),
  // and the note with another path, the one part of it a README may change.
  const edits = [
    ...['9.9.9', '2.8.3,2.9.0', '2.8.3 , 2.9.0', 'Not recorded', 'v2.8.3, v2.9.0', ''].map((cell) => (root) => {
      const row = qmdRow(root);
      const tested = loadRequirements(root).data.tools.qmd.tested.join(', ');
      return [row, row.replace(`| ${tested}`, `| ${cell.padEnd(tested.length)}`)];
    }),
    (root) => [noteLine(root), noteLine(root).replace('skills/bmod-skf/scripts/shared/', 'src/shared/')],
  ];
  for (const change of edits) {
    const root = makeRoot();
    const [from, to] = change(root);
    edit(root, 'README.md', from, to);
    expectFinding(
      root,
      'README.md',
      lineOf(root, 'README.md', ACKNOWLEDGEMENTS_START),
      /the Acknowledgements table differs from what --write generates from skills\/bmod-skf\/scripts\/shared\/tool-requirements\.yaml \(its Tested on column or its column padding\): run node tools\/tool-requirements\.js --write, which keeps the Tool and Role in SKF cells as written/,
    );
    assert.match(run(root).out, /^1 finding\(s\)/m, to);
    const wrote = run(root, ['--write']);
    assert.strictEqual(wrote.status, 0, wrote.out);
    assert.match(wrote.out, /Wrote the Tested on column of the Acknowledgements table in README\.md\./);
    assert.match(wrote.out, /The prerequisites table in docs\/getting-started\.md is up to date\./);
    assert.strictEqual(read(root, 'README.md'), read(REPO, 'README.md'), to);
  }
});

test('--write keeps hand-written Tool and Role cells, adds the column to a table without one, and fills a new row', () => {
  const root = makeRoot();
  const block = acknowledgementsBlock(root);
  // The table as written before the column existed: two cells a row, no note.
  const twoColumns = block
    .filter((line) => line.startsWith('|'))
    .map((line) => {
      const cells = line.split(/(?<!\\)\|/).slice(1, -2);
      return `|${cells.join('|')}|`;
    });
  twoColumns.splice(3, 0, '| [git](https://git-scm.com) | Version control |');
  edit(root, 'README.md', block.join('\n'), [ACKNOWLEDGEMENTS_START, '', ...twoColumns, '', ACKNOWLEDGEMENTS_END].join('\n'));
  edit(
    root,
    V13_REQUIREMENTS,
    '    upgrade: Install the latest release from https://git-scm.com/downloads\n',
    '    upgrade: Install the latest release from https://git-scm.com/downloads\n    acknowledged_as: git\n',
  );
  edit(root, 'README.md', 'Skill specification and ecosystem standard', 'The skill specification');
  const wrote = run(root, ['--write']);
  assert.strictEqual(wrote.status, 0, wrote.out);
  const after = acknowledgementsBlock(root);
  assert.match(after[1], /^<!-- The Tested on column is generated from skills\/bmod-skf\/scripts\/shared\/tool-requirements\.yaml/);
  assert.ok(
    after.some((line) => /^\| \[agentskills\.io\]\(.+\) +\| The skill specification +\| +\|$/.test(line)),
    after.join('\n'),
  );
  const git = loadRequirements(root).data.tools.git.tested.join(', ');
  assert.ok(
    after.some((line) => line.startsWith('| [git](https://git-scm.com)') && line.includes(`| ${git} `)),
    after.join('\n'),
  );
  assert.strictEqual(run(root).status, 0);
});

test('--write refuses an Acknowledgements block it would lose text from, and writes nothing', () => {
  const rowOf = (root, name) =>
    read(root, 'README.md')
      .split('\n')
      .find((line) => line.startsWith(`| [${name}](`));
  const header = (root) => acknowledgementsBlock(root).find((line) => line.startsWith('| Tool '));
  const separator = (root) => acknowledgementsBlock(root).find((line) => line.startsWith('| ---'));
  const note = (root) => acknowledgementsBlock(root).find((line) => line.startsWith('<!-- The Tested on column'));
  const cases = [
    // A row with no leading pipe (valid GFM), on a tool no tested list names.
    [(root) => [rowOf(root, 'BMAD Method'), rowOf(root, 'BMAD Method').slice(2)], null, /not a table row: start it with \|/],
    // The header with no leading pipe.
    [(root) => [header(root), header(root).slice(2)], null, /not a table row/],
    // A | left unescaped in a Role cell.
    [
      (root) => [rowOf(root, 'QMD'), rowOf(root, 'QMD').replace('search engine for', 'search | engine for')],
      null,
      /row of 4 cells, more than the header's 3: write a \| inside a cell as \\\|/,
    ],
    // A fourth column.
    [(root) => [header(root), `${header(root)} Notes |`], null, /header of 4 cells/],
    // A blank line between two rows.
    [(root) => [rowOf(root, 'QMD'), `${rowOf(root, 'QMD')}\n`], '| [skill-check](', /blank line inside the Acknowledgements table/],
    // Prose inside the block.
    [(root) => [rowOf(root, 'QMD'), `${rowOf(root, 'QMD')}\nSee also the docs.`], 'See also the docs.', /not a table row/],
    // A renamed column, which --write would put back.
    [
      (root) => [header(root), header(root).replace('Role in SKF', 'Role in Skf')],
      null,
      /header that is not Tool \| Role in SKF \| Tested on/,
    ],
    // An HTML comment of one's own where the generated note stands.
    [
      (root) => [note(root), '<!-- Kept in sync by hand. -->'],
      null,
      /HTML comment in the Acknowledgements block that is not the generated note word for word/,
    ],
    // A remark added inside the generated note, which --write would drop.
    [
      (root) => [note(root), note(root).replace(' -->', ' Keep BMAD Method last: it is the host framework, not a tool. -->')],
      null,
      /HTML comment in the Acknowledgements block that is not the generated note word for word/,
    ],
    // A | --- | row narrower than the header.
    [(root) => [separator(root), separator(root).replace(/ \| -+ \|$/, ' |')], null, /\| --- \| row of 2 cells under a header of 3/],
    // A | left unescaped in a Role cell, with the | --- | row widened to it, as
    // a formatter does: the row is named, not the header.
    [
      (root) => {
        const first = acknowledgementsBlock(root)[acknowledgementsBlock(root).indexOf(separator(root)) + 1];
        return [
          `${separator(root)}\n${first}`,
          `${separator(root)} --- |\n${first.replace('Skill specification and', 'Skill specification | and')}`,
        ];
      },
      'Skill specification | and',
      /row of 4 cells, more than the header's 3/,
    ],
    // Alignment colons, which --write would drop.
    [(root) => [separator(root), separator(root).replace('| -', '| :')], null, /alignment colons/],
    // A row that leaves out its Tested on cell and has an unescaped | in its Role cell.
    [
      (root) => [rowOf(root, 'QMD'), '| [QMD](https://github.com/tobi/qmd) | Local hybrid | search engine |'],
      null,
      /third cell, "search engine", that is not versions, blank or not recorded, so --write would drop it: if it ends the Role cell, write its \| as \\\|/,
    ],
  ];
  // Each finding is on the edited line (null), or on the line named.
  for (const [change, at, pattern] of cases) {
    const root = makeRoot();
    const [from, to] = change(root);
    edit(root, 'README.md', from, to);
    const before = read(root, 'README.md');
    expectFinding(root, 'README.md', lineOf(root, 'README.md', at ?? to), pattern);
    assert.match(run(root).out, /^1 finding\(s\)/m, String(pattern));
    const wrote = run(root, ['--write']);
    assert.strictEqual(wrote.status, 1, wrote.out);
    assert.match(wrote.out, /--write changes nothing in README\.md until this is fixed/);
    // Reported once, though both the writer and the check find it.
    assert.match(wrote.out, /^1 finding\(s\)/m, wrote.out);
    assert.strictEqual(read(root, 'README.md'), before, String(pattern));
  }
});

test('an escaped pipe in a Role cell is one cell, and --write keeps it', () => {
  const root = makeRoot();
  edit(root, 'README.md', 'search engine for', String.raw`search \| engine for`);
  const wrote = run(root, ['--write']);
  assert.strictEqual(wrote.status, 0, wrote.out);
  assert.ok(acknowledgementsBlock(root).some((line) => line.includes(String.raw`search \| engine for`)));
  assert.strictEqual(run(root).status, 0);
});

test('README Acknowledgements markers: missing, or around no table, both reported by --check and --write', () => {
  const root = makeRoot();
  edit(root, 'README.md', `${ACKNOWLEDGEMENTS_END}\n`, '');
  expectFinding(
    root,
    'README.md',
    1,
    /no <!-- tool-requirements:acknowledgements:start --> \.\.\. <!-- tool-requirements:acknowledgements:end --> block/,
  );
  const wrote = run(root, ['--write']);
  assert.strictEqual(wrote.status, 1, wrote.out);
  assert.match(wrote.out, /add the two markers/);
  const empty = makeRoot();
  edit(empty, 'README.md', acknowledgementsBlock(empty).join('\n'), `${ACKNOWLEDGEMENTS_START}\n\n${ACKNOWLEDGEMENTS_END}`);
  expectFinding(empty, 'README.md', lineOf(empty, 'README.md', ACKNOWLEDGEMENTS_START), /no Acknowledgements table between/);
});

// --- The generated table and --write ---

test('a hand edit to the table is reported, and --write puts it back', () => {
  const root = makeRoot();
  edit(root, PREREQUISITES_DOC, '| 0.45.3  |', '| 0.42.0  |');
  expectFinding(root, PREREQUISITES_DOC, lineOf(root, PREREQUISITES_DOC, START), /run node tools\/tool-requirements\.js --write/);
  const wrote = run(root, ['--write']);
  assert.strictEqual(wrote.status, 0, wrote.out);
  assert.match(wrote.out, /Wrote the prerequisites table/);
  assert.strictEqual(read(root, PREREQUISITES_DOC), read(REPO, PREREQUISITES_DOC));
  const again = run(root, ['--write']);
  assert.strictEqual(again.status, 0, again.out);
  assert.match(again.out, /is up to date/);
});

test('a new minimum: --write regenerates the table, and every stale copy is still reported', () => {
  const root = makeRoot();
  const pythonTested = loadRequirements(root)
    .data.tools.python.tested.map((version) => `"${version}"`)
    .join(', ');
  edit(root, V13_REQUIREMENTS, `minimum: "3.11"\n    tested: [${pythonTested}]`, 'minimum: "3.12"\n    tested: ["3.12"]');
  const checked = run(root);
  assert.strictEqual(checked.status, 1, checked.out);
  assert.match(checked.out, /docs\/getting-started\.md:\d+: the prerequisites table differs/);
  const wrote = run(root, ['--write']);
  assert.strictEqual(wrote.status, 1, wrote.out);
  assert.doesNotMatch(wrote.out, /the prerequisites table differs/);
  assert.match(read(root, PREREQUISITES_DOC), /\| `Python` +\| .+ \| 3\.12 +\| 3\.12 +\|/);
  for (const [file, text] of [
    ['README.md', 'python-%3E%3D3.11'],
    ['docs/index.md', 'python.org/) >= 3.11'],
    [PREREQUISITES_DOC, 'Python ≥ 3.11'],
    ['CONTRIBUTING.md', 'python.org/) >= 3.11'],
    ['.github/workflows/quality.yaml', 'python-version: "3.11"'],
  ]) {
    assert.match(wrote.out, new RegExp(`${file.replaceAll('.', String.raw`\.`)}:${lineOf(root, file, text)}: `), `${file} not reported`);
  }
});

test('missing markers: --check and --write both report them', () => {
  const root = makeRoot();
  edit(root, PREREQUISITES_DOC, `${START}\n`, '');
  expectFinding(root, PREREQUISITES_DOC, 1, /no <!-- tool-requirements:start -->/);
  const wrote = run(root, ['--write']);
  assert.strictEqual(wrote.status, 1, wrote.out);
  assert.match(wrote.out, /add the two markers/);
});

// --- The list itself ---

test('schema: an unknown key, named at its line', () => {
  const root = makeRoot();
  edit(root, V13_REQUIREMENTS, '    upgrade: uv self update\n', '    upgrade: uv self update\n    minimun: "0.5"\n');
  expectFinding(root, V13_REQUIREMENTS, lineOf(root, V13_REQUIREMENTS, 'minimun:'), /tools\.uv: unknown key "minimun"/);
});

test('schema: a version written as a number', () => {
  const root = makeRoot();
  edit(root, V13_REQUIREMENTS, 'minimum: "3.11"', 'minimum: 3.11');
  expectFinding(
    root,
    V13_REQUIREMENTS,
    lineOf(root, V13_REQUIREMENTS, 'minimum: 3.11'),
    /tools\.python\.minimum must be null or a quoted version/,
  );
});

test('schema: a kind, a tier list and a workflow that do not exist', () => {
  const root = makeRoot();
  edit(root, V13_REQUIREMENTS, 'kind: optional', 'kind: required');
  edit(root, V13_REQUIREMENTS, 'tiers: [Forge+]', 'tiers: [Forge Plus]');
  edit(root, V13_REQUIREMENTS, 'workflows: [create-skill, test-skill]', 'workflows: [create-skill, test-skills]');
  const { status, out } = run(root);
  assert.strictEqual(status, 1, out);
  assert.match(out, /tools\.tessl\.kind must be one of runtime, tier, optional/);
  assert.match(out, /tools\.ccc\.tiers must be a list of Quick, Forge, Forge\+, Deep/);
  assert.match(out, /tools\.tessl\.workflows names no skills\/skf-<name> folder: test-skills/);
});

test('schema: a minimum above every tested version', () => {
  const root = makeRoot();
  const tested = loadRequirements(root).data.tools.ast_grep.tested.join(', ');
  edit(root, V13_REQUIREMENTS, 'minimum: "0.45.3"', 'minimum: "99.0.0"');
  const { out } = run(root);
  const finding = out
    .split('\n')
    .find((text) => text.startsWith(`${V13_REQUIREMENTS}:${lineOf(root, V13_REQUIREMENTS, 'minimum: "99.0.0"')}: `));
  assert.ok(finding, out);
  assert.ok(finding.endsWith(`tools.ast_grep.minimum 99.0.0 is above every tested version (${tested})`), finding);
});

test('schema: Node and Python need a minimum, since the copy checks compare with it', () => {
  const root = makeRoot();
  edit(root, V13_REQUIREMENTS, 'minimum: "22"', 'minimum: null');
  edit(root, V13_REQUIREMENTS, 'minimum: "3.11"', 'minimum: null');
  const lines = read(root, V13_REQUIREMENTS).split('\n');
  const minimumLine = (key) => lines.findIndex((line, index) => index > lines.indexOf(`  ${key}:`) && line.startsWith('    minimum:')) + 1;
  expectFinding(root, V13_REQUIREMENTS, minimumLine('node'), /tools\.node\.minimum must be a version: the copy checks need it/);
  expectFinding(root, V13_REQUIREMENTS, minimumLine('python'), /tools\.python\.minimum must be a version: the copy checks need it/);
  assert.doesNotMatch(run(root).out, /null/);
});

test('schema: a tier tool with no Acknowledgements row name, and a tool the checks need', () => {
  const root = makeRoot();
  edit(root, V13_REQUIREMENTS, '    acknowledged_as: QMD\n', '');
  edit(root, V13_REQUIREMENTS, '  node:\n', '  nodejs:\n');
  const { status, out } = run(root);
  assert.strictEqual(status, 1, out);
  assert.match(out, /tools\.qmd\.acknowledged_as is missing/);
  assert.match(out, /tools\.node is missing: the copy checks need it/);
});

test('schema: every tool needs a version_command but skill-check, tessl and snyk-agent-scan, which must leave it out', () => {
  const root = makeRoot();
  edit(root, V13_REQUIREMENTS, '    version_command: [qmd, --version]\n', '');
  edit(root, V13_REQUIREMENTS, 'version_command: [gh, --version]', 'version_command: []');
  edit(
    root,
    V13_REQUIREMENTS,
    '    upgrade: npm install -g skill-check@latest\n',
    '    upgrade: npm install -g skill-check@latest\n    version_command: [skill-check, --version]\n',
  );
  edit(
    root,
    V13_REQUIREMENTS,
    '    upgrade: tessl cli update\n',
    '    upgrade: tessl cli update\n    version_command: [tessl, --version]\n',
  );
  edit(
    root,
    V13_REQUIREMENTS,
    '    acknowledged_as: Snyk Agent Scan\n',
    '    acknowledged_as: Snyk Agent Scan\n    version_command: [snyk-agent-scan, --version]\n',
  );
  const { status, out } = run(root);
  assert.strictEqual(status, 1, out);
  assert.match(out, /tools\.qmd\.version_command is missing/);
  assert.match(out, /tools\.gh_cli\.version_command must be a non-empty list of strings/);
  expectFinding(
    root,
    V13_REQUIREMENTS,
    lineOf(root, V13_REQUIREMENTS, 'version_command: [skill-check, --version]'),
    /tools\.skill_check\.version_command must be left out: the tool check reads its version from its package\.json/,
  );
  expectFinding(
    root,
    V13_REQUIREMENTS,
    lineOf(root, V13_REQUIREMENTS, 'version_command: [tessl, --version]'),
    /tools\.tessl\.version_command must be left out: the tool check reads its version from the name of the binary tessl installs/,
  );
  expectFinding(
    root,
    V13_REQUIREMENTS,
    lineOf(root, V13_REQUIREMENTS, 'version_command: [snyk-agent-scan, --version]'),
    /tools\.snyk_agent_scan\.version_command must be left out: SKF runs it through uvx at the version skf-security-scan\.py pins/,
  );
});

test('a list that is not YAML, a missing list and no mode exit 2', () => {
  const root = makeRoot();
  write(root, V13_REQUIREMENTS, 'tools: [\n');
  const broken = run(root);
  assert.strictEqual(broken.status, 2, broken.out);
  assert.match(broken.out, /not valid YAML/);
  fs.rmSync(path.join(root, V13_REQUIREMENTS));
  const missing = run(root);
  assert.strictEqual(missing.status, 2, missing.out);
  assert.match(missing.out, /tool-requirements\.yaml not found/);
  const usage = run(makeRoot(), []);
  assert.strictEqual(usage.status, 2, usage.out);
});

test('in GitHub Actions each finding is also an error annotation', () => {
  const root = makeRoot();
  write(root, '.nvmrc', '23\n');
  const { status, out } = run(root, ['--check'], { GITHUB_ACTIONS: 'true' });
  assert.strictEqual(status, 1, out);
  assert.match(out, /^::error file=\.nvmrc,line=1::/m);
});

// --- requires-python headers ---

test('a requires-python header below the Python minimum, at its file and line; a docstring that quotes one is not read', () => {
  const root = makeRoot();
  const header = (spec) => `# /// script\n# requires-python = "${spec}"\n# dependencies = []\n# ///\n`;
  write(root, 'skills/bmod-skf/scripts/old.py', `${header('>=3.9')}"""Quotes requires-python = ">=3.8" in its docstring."""\n`);
  write(root, 'skills/skf-campaign/scripts/shebang.py', `#!/usr/bin/env python3\n${header('>=3.10')}import tomllib\n`);
  write(root, 'skills/skf-init-forge/scripts/new.py', `${header('>=3.11,<4')}print("ok")\n`);
  write(root, 'skills/bmod-skf/scripts/plain.py', 'print("no header")\n');
  expectFinding(root, 'skills/bmod-skf/scripts/old.py', 2, /requires-python = ">=3\.9" is below the Python minimum .*: declare ">=3\.11"/);
  expectFinding(root, 'skills/skf-campaign/scripts/shebang.py', 3, /requires-python = ">=3\.10"/);
  assert.deepStrictEqual(
    checkAll(root, loadRequirements(root)).map((finding) => `${finding.file}:${finding.line}`),
    ['skills/bmod-skf/scripts/old.py:2', 'skills/skf-campaign/scripts/shebang.py:3'],
  );
});

test('every requires-python header under skills/ declares the Python minimum', () => {
  const minimum = loadRequirements(REPO).data.tools.python.minimum;
  const below = checkAll(REPO, loadRequirements(REPO)).filter((finding) => /requires-python/.test(finding.message));
  assert.deepStrictEqual(below, [], `headers below ">=${minimum}"`);
});

// --- The two layouts ---

const makeV13Root = makeRoot;

test("the list is read in the checkout's layout, and --write moves the table note to it", () => {
  assert.strictEqual(requirementsFile(makeV13Root()), V13_REQUIREMENTS);
  const root = makeV12Root();
  assert.strictEqual(requirementsFile(root), REQUIREMENTS);
  expectFinding(
    root,
    PREREQUISITES_DOC,
    lineOf(root, PREREQUISITES_DOC, START),
    /the prerequisites table differs from src\/shared\/tool-requirements\.yaml: run node tools\/tool-requirements\.js --write/,
  );
  const wrote = run(root, ['--write']);
  assert.strictEqual(wrote.status, 0, wrote.out);
  assert.match(
    read(root, PREREQUISITES_DOC),
    /<!-- Generated from src\/shared\/tool-requirements\.yaml by `node tools\/tool-requirements\.js --write`/,
  );
  const checked = run(root);
  assert.strictEqual(checked.status, 0, checked.out);
  assert.match(checked.out, /Tool versions agree with src\/shared\/tool-requirements\.yaml\./);
});

test('v12: a workflows entry needs a src/skf-<name> folder, and headers are read under src/', () => {
  const root = makeV12Root();
  run(root, ['--write']);
  edit(root, REQUIREMENTS, 'workflows: [create-skill, test-skill]', 'workflows: [create-skill, test-skills]');
  const { status, out } = run(root);
  assert.strictEqual(status, 1, out);
  assert.match(out, /tools\.tessl\.workflows names no src\/skf-<name> folder: test-skills/);
  const headers = makeV12Root();
  run(headers, ['--write']);
  const header = (spec) => `# /// script\n# requires-python = "${spec}"\n# dependencies = []\n# ///\n`;
  write(headers, 'src/shared/scripts/old.py', `${header('>=3.9')}print("old")\n`);
  expectFinding(headers, 'src/shared/scripts/old.py', 2, /below the Python minimum in src\/shared\/tool-requirements\.yaml/);
});

test('v13: a finding in a copy names the list under the record', () => {
  const root = makeV13Root();
  run(root, ['--write']);
  write(root, '.nvmrc', '23\n');
  expectFinding(root, '.nvmrc', 1, /not a Node\.js tested version in skills\/bmod-skf\/scripts\/shared\/tool-requirements\.yaml/);
  edit(root, V13_REQUIREMENTS, 'kind: optional', 'kind: required');
  expectFinding(root, V13_REQUIREMENTS, lineOf(root, V13_REQUIREMENTS, 'kind: required'), /tools\.tessl\.kind must be one of/);
});

test('v13: a workflows entry needs a skills/skf-<name> folder', () => {
  const root = makeV13Root();
  edit(root, V13_REQUIREMENTS, 'workflows: [create-skill, test-skill]', 'workflows: [create-skill, test-skills]');
  const { status, out } = run(root);
  assert.strictEqual(status, 1, out);
  assert.match(out, /tools\.tessl\.workflows names no skills\/skf-<name> folder: test-skills/);
  // A renamed workflow folder needs its new name in the list.
  fs.renameSync(path.join(root, 'skills', 'skf-init-forge'), path.join(root, 'skills', 'skf-setup'));
  assert.match(run(root).out, /names no skills\/skf-<name> folder: init-forge/);
});

test('v13: requires-python headers are read under skills/, not under a src/ folder left beside it', () => {
  const root = makeV13Root();
  run(root, ['--write']);
  const header = (spec) => `# /// script\n# requires-python = "${spec}"\n# dependencies = []\n# ///\n`;
  write(root, 'skills/bmod-skf/scripts/old.py', `${header('>=3.9')}print("old")\n`);
  write(root, 'skills/skf-init-forge/scripts/ok.py', `${header('>=3.11')}print("ok")\n`);
  write(root, 'src/shared/scripts/left.py', `${header('>=3.8')}print("left")\n`);
  assert.deepStrictEqual(
    checkAll(root, loadRequirements(root)).map((finding) => `${finding.file}:${finding.line}`),
    ['skills/bmod-skf/scripts/old.py:2'],
  );
  expectFinding(
    root,
    'skills/bmod-skf/scripts/old.py',
    2,
    /below the Python minimum in skills\/bmod-skf\/scripts\/shared\/tool-requirements\.yaml/,
  );
});

test('v13: a list still at src/shared/ is read there; with neither, the v13 path is named and the tool exits 2', () => {
  const root = makeV13Root();
  fs.renameSync(path.join(root, V13_REQUIREMENTS), path.join(root, 'kept.yaml'));
  write(root, REQUIREMENTS, read(root, 'kept.yaml'));
  assert.strictEqual(requirementsFile(root), REQUIREMENTS);
  // The table's note names the list it is generated from: --write moves it to src/shared/.
  run(root, ['--write']);
  assert.strictEqual(run(root).status, 0);
  fs.rmSync(path.join(root, REQUIREMENTS));
  assert.strictEqual(requirementsFile(root), V13_REQUIREMENTS);
  const missing = run(root);
  assert.strictEqual(missing.status, 2, missing.out);
  assert.match(missing.out, /skills\/bmod-skf\/scripts\/shared\/tool-requirements\.yaml not found/);
});

for (const root of tmpRoots) fs.rmSync(root, { recursive: true, force: true });

console.log(`\n${passed} passed, ${failed} failed`);
if (failed > 0) process.exit(1);
