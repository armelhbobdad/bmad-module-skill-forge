/**
 * Tests for tools/validate-file-refs.js
 *
 * `npm run validate:refs` runs this tool with --strict in CI. These tests pin
 * the rule that every {project-root}/src/<path> is preceded by its installed
 * twin {project-root}/_bmad/skf/<path>: an installed project has no src/ tree,
 * so a src/ path with no installed path before it dangles there.
 *
 * The pure check is called directly; the exit-code and output tests drive the
 * tool against throwaway fixture trees through its --src-dir override.
 *
 * The SKF 13 layout (a copy of test/fixtures/v13-layout/, scanned at its
 * skills/ folder): {project-root}/_bmad/skf/scripts/<p> resolves under
 * skills/bmod-skf/scripts/ and any other _bmad/skf/<p> under the record, so a
 * v12-style _bmad/skf/shared/ path is broken; BMAD's own _bmad/ files are
 * not checked; a knowledge index row resolves from the module root;
 * {skill-root}/<p> resolves from the naming skill's folder; the src/ twin
 * rule is dropped. Without --src-dir the checkout's layout picks the folder.
 */

const assert = require('node:assert');
const { spawnSync } = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

const TOOL = path.join(__dirname, '..', 'tools', 'validate-file-refs.js');
const V13_FIXTURE = path.join(__dirname, 'fixtures', 'v13-layout');
const { findSrcPathRefs } = require(TOOL);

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

const I = (p) => `{project-root}/_bmad/skf/${p}`;
const S = (p) => `{project-root}/src/${p}`;

/** [path, paired] for each src/ path found, in order. */
function pairs(text) {
  return findSrcPathRefs(text).map((r) => [r.path, r.paired]);
}

/**
 * Write a fixture src/ tree and run the tool on it.
 *
 * @param {Record<string,string>} files - Files by path relative to src/
 * @param {string[]} flags - Extra CLI flags
 * @param {Record<string,string>} env - Extra environment
 */
function runTool(files, flags = [], env = {}) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'vfr-'));
  tmpRoots.push(root);
  const srcDir = path.join(root, 'src');
  for (const [rel, body] of Object.entries(files)) {
    const full = path.join(srcDir, rel);
    fs.mkdirSync(path.dirname(full), { recursive: true });
    fs.writeFileSync(full, body);
  }
  fs.mkdirSync(srcDir, { recursive: true });
  const childEnv = { ...process.env, ...env };
  // Never let a fixture run write annotations or the job summary of a real CI run
  if (!('GITHUB_ACTIONS' in env)) delete childEnv.GITHUB_ACTIONS;
  if (!('GITHUB_STEP_SUMMARY' in env)) delete childEnv.GITHUB_STEP_SUMMARY;
  const result = spawnSync(process.execPath, [TOOL, '--src-dir', srcDir, ...flags], { encoding: 'utf8', env: childEnv });
  return { root, status: result.status, out: result.stdout + result.stderr };
}

// --- findSrcPathRefs ---------------------------------------------------------

test('probe-order list: installed entry on the line before pairs the src entry', () => {
  const text = `x:\n  - '${I('shared/scripts/a.py')}'\n  - '${S('shared/scripts/a.py')}'\n`;
  assert.deepStrictEqual(pairs(text), [['shared/scripts/a.py', true]]);
});

test('same line, installed path first: paired', () => {
  assert.deepStrictEqual(pairs(`first of \`${I('shared/a.md')}\` then \`${S('shared/a.md')}\``), [['shared/a.md', true]]);
});

test('same line, src path first: unpaired (installed must come first)', () => {
  const text = `Try in order: \`${S('shared/a.md')}\`, then \`${I('shared/a.md')}\``;
  assert.deepStrictEqual(pairs(text), [['shared/a.md', false]]);
});

test('installed path only on the next line: unpaired', () => {
  assert.deepStrictEqual(pairs(`x:\n  - '${S('a.py')}'\n  - '${I('a.py')}'\n`), [['a.py', false]]);
});

test('installed path two lines up: unpaired', () => {
  assert.deepStrictEqual(pairs(`${I('a.py')}\n\n${S('a.py')}\n`), [['a.py', false]]);
});

test('a scalar with no twin at all (the frontmatter shape of the original defect): unpaired', () => {
  const text = `---\nnextStepFile: 'b.md'\nguard: '${S('shared/references/p.md')}'\n---\n`;
  assert.deepStrictEqual(findSrcPathRefs(text), [
    { line: 3, column: 8, token: S('shared/references/p.md'), path: 'shared/references/p.md', paired: false },
  ]);
});

test('a twin for a different path does not pair, even as a prefix match', () => {
  assert.deepStrictEqual(pairs(`${I('a.md')}x\n${S('a.md')}\n`), [['a.md', false]]);
  assert.deepStrictEqual(pairs(`${I('a.mdx')}\n${S('a.md')}\n`), [['a.md', false]]);
  assert.deepStrictEqual(pairs(`${I('b.md')}\n${S('a.md')}\n`), [['a.md', false]]);
});

test('fenced code is scanned: an unpaired command inside ```bash is reported', () => {
  const text = `Run:\n\n\`\`\`bash\nuv run ${S('shared/scripts/g.py')} \\\n    capture <p>\n\`\`\`\n`;
  assert.deepStrictEqual(pairs(text), [['shared/scripts/g.py', false]]);
});

test('fenced code is scanned: a paired diagnostic inside a fence passes', () => {
  const text = `\`\`\`\nError: at either of:\n  - ${I('shared/h.md')}\n  - ${S('shared/h.md')}\n\`\`\`\n`;
  assert.deepStrictEqual(pairs(text), [['shared/h.md', true]]);
});

test('a bare mention of the root is not a path', () => {
  assert.deepStrictEqual(pairs('# (`{project-root}/_bmad/skf/` when installed, `{project-root}/src/` during development)'), []);
  assert.deepStrictEqual(pairs('{project-root}/src/ during'), []);
});

test('sentence and list punctuation after a path is not part of it', () => {
  assert.deepStrictEqual(pairs(`Use ${I('a/b.md')}, else ${S('a/b.md')}.`), [['a/b.md', true]]);
  assert.deepStrictEqual(pairs(`- ${I('a/b.md')};\n- ${S('a/b.md')}:`), [['a/b.md', true]]);
});

test('CRLF line endings: pairing and paths are unaffected', () => {
  const text = `x:\r\n  - '${I('a.py')}'\r\n  - '${S('a.py')}'\r\n${S('c.py')}\r\n`;
  const refs = findSrcPathRefs(text);
  assert.deepStrictEqual(
    refs.map((r) => [r.line, r.path, r.paired]),
    [
      [3, 'a.py', true],
      [4, 'c.py', false],
    ],
  );
});

test('several paths on one line are judged one by one', () => {
  const text = `${I('x.py')} then ${S('x.py')}; and ${S('y.py')}`;
  assert.deepStrictEqual(pairs(text), [
    ['x.py', true],
    ['y.py', false],
  ]);
});

// --- The tool: exit codes, output, file types --------------------------------

test('--strict exits 1 on an unpaired src/ path and names it', () => {
  const { status, out } = runTool({ 'skf-a/references/s.md': `---\np: '${S('shared/p.md')}'\n---\n` }, ['--strict']);
  assert.strictEqual(status, 1, out);
  assert.match(out, /\[SRC-PATH\] Line 2: \{project-root\}\/src\/shared\/p\.md/);
  assert.match(out, /put \{project-root\}\/_bmad\/skf\/shared\/p\.md earlier on the line or on the line before/);
  assert.match(out, /Unpaired src\/ paths: 1/);
});

test('without --strict the same tree reports the path and exits 0', () => {
  const { status, out } = runTool({ 'skf-a/references/s.md': `${S('shared/p.md')}\n` });
  assert.strictEqual(status, 0, out);
  assert.match(out, /\[SRC-PATH\] Line 1:/);
});

test('.py, .toml and .json files are checked too', () => {
  for (const name of ['scripts/h.py', 'customize.toml', 'schemas/s.json']) {
    const { status, out } = runTool({ [`skf-a/${name}`]: `x = "${S('shared/p.md')}"\n` }, ['--strict']);
    assert.strictEqual(status, 1, `${name}: ${out}`);
    assert.match(out, /Unpaired src\/ paths: 1/, name);
  }
});

test('a project override file under _bmad/custom/ is no broken reference', () => {
  const line = 'Overrides: `{project-root}/_bmad/custom/skf-a.toml` and `{project-root}/_bmad/custom/skf-a.user.toml`.\n';
  const { status, out } = runTool({ 'skf-a/SKILL.md': line }, ['--strict']);
  assert.strictEqual(status, 0, out);
  assert.match(out, /Broken references: 0/);
});

test('a paired tree passes --strict', () => {
  const { status, out } = runTool(
    {
      'shared/p.md': '# p\n',
      'skf-a/references/s.md': `---\npProbeOrder:\n  - '${I('shared/p.md')}'\n  - '${S('shared/p.md')}'\n---\n`,
    },
    ['--strict'],
  );
  assert.strictEqual(status, 0, out);
  assert.match(out, /Unpaired src\/ paths: 0/);
});

test('in GitHub Actions: a ::warning annotation and a job-summary row', () => {
  const summaryDir = fs.mkdtempSync(path.join(os.tmpdir(), 'vfr-sum-'));
  tmpRoots.push(summaryDir);
  const summary = path.join(summaryDir, 'summary.md');
  const { status, out } = runTool({ 'skf-a/s.md': `\n${S('shared/p.md')}\n` }, ['--strict'], {
    GITHUB_ACTIONS: 'true',
    GITHUB_STEP_SUMMARY: summary,
  });
  assert.strictEqual(status, 1, out);
  assert.match(out, /::warning file=src[\\/]skf-a[\\/]s\.md,line=2::src\/ path with no installed twin before it/);
  assert.match(
    fs.readFileSync(summary, 'utf8'),
    /\| src[\\/]skf-a[\\/]s\.md \| 2 \| \{project-root\}\/src\/shared\/p\.md \| src-path unpaired \|/,
  );
});

test('--src-dir without an existing directory exits 2', () => {
  const result = spawnSync(process.execPath, [TOOL, '--src-dir', path.join(os.tmpdir(), 'vfr-does-not-exist-zz')], { encoding: 'utf8' });
  assert.strictEqual(result.status, 2, result.stdout + result.stderr);
});

// --- The SKF 13 layout ------------------------------------------------------

/** Copy the folder `from` into `to` (fs.cpSync is experimental before Node.js 22.3). */
function copyTree(from, to) {
  for (const entry of fs.readdirSync(from, { withFileTypes: true })) {
    const source = path.join(from, entry.name);
    const target = path.join(to, entry.name);
    if (entry.isDirectory()) {
      fs.mkdirSync(target, { recursive: true });
      copyTree(source, target);
    } else {
      fs.copyFileSync(source, target);
    }
  }
}

/** Child-process environment with no CI annotations or job summary. */
function quietEnv() {
  const env = { ...process.env };
  delete env.GITHUB_ACTIONS;
  delete env.GITHUB_STEP_SUMMARY;
  return env;
}

/**
 * Copy the v13 fixture, write `files` over it (paths relative to its root,
 * null deletes) and run the tool on its skills/ folder.
 */
function runV13(files = {}, flags = ['--strict'], env = quietEnv()) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'vfr-v13-'));
  tmpRoots.push(root);
  copyTree(V13_FIXTURE, root);
  for (const [rel, body] of Object.entries(files)) {
    const full = path.join(root, rel);
    if (body === null) {
      fs.rmSync(full, { force: true });
      continue;
    }
    fs.mkdirSync(path.dirname(full), { recursive: true });
    fs.writeFileSync(full, body);
  }
  const result = spawnSync(process.execPath, [TOOL, '--src-dir', path.join(root, 'skills'), ...flags], { encoding: 'utf8', env });
  return { root, status: result.status, out: result.stdout + result.stderr };
}

test('v13: the fixture tree passes --strict, and the src/ twin rule is not applied', () => {
  const { status, out } = runV13({}, ['--strict', '--verbose']);
  assert.strictEqual(status, 0, out);
  assert.match(out, /\(SKF 13 layout: the src\/ twin rule does not apply\)/);
  assert.match(out, /Broken references: 0/);
  assert.doesNotMatch(out, /Unpaired src\/ paths/);
  for (const ok of ['skf/scripts/skf-demo-helper.py', 'references/halts.md', 'scripts/build-report.py', 'knowledge/overview.md']) {
    assert.ok(out.includes(`[OK] ${ok}`), `${ok}:\n${out}`);
  }
});

test('v13: _bmad/skf/scripts/<p> resolves under skills/bmod-skf/scripts/, and a v12 _bmad/skf/shared/ path is broken', () => {
  const { status, out } = runV13({
    'skills/skf-init-forge/references/paths.md':
      'Run `{project-root}/_bmad/skf/scripts/missing.py`.\n' +
      'Read `{project-root}/_bmad/skf/scripts/shared/references/pipeline-contracts.md`.\n' +
      'Read `{project-root}/_bmad/skf/shared/references/pipeline-contracts.md`.\n',
  });
  assert.strictEqual(status, 1, out);
  assert.match(out, /Target not found: skills[\\/]bmod-skf[\\/]scripts[\\/]missing\.py/);
  assert.match(out, /Target not found: skills[\\/]bmod-skf[\\/]shared[\\/]references[\\/]pipeline-contracts\.md/);
  assert.match(out, /Broken references: 2/);
});

test("v13: {skill-root}/<p> resolves from the naming skill's folder; a {placeholder}, a glob and closing punctuation are handled", () => {
  const { status, out } = runV13({
    'skills/skf-forger/references/r.md':
      'Load `{skill-root}/customize.toml`, then {skill-root}/references/missing.md.\n' +
      'Each {skill-root}/references/{name}.md and `{skill-root}/scripts/*.py` is built at runtime.\n',
    'skills/bmod-skf/scripts/shared/record.md': 'The record keeps {skill-root}/bmod.toml; and {skill-root}/roster.toml.\n',
  });
  assert.strictEqual(status, 1, out);
  assert.match(
    out,
    /\[BROKEN] references\/missing\.md \(line 1\)\n {5}Target not found: skills[\\/]skf-forger[\\/]references[\\/]missing\.md/,
  );
  assert.match(out, /Target not found: skills[\\/]bmod-skf[\\/]roster\.toml/);
  assert.match(out, /Broken references: 2/);
});

test("v13: BMAD's own _bmad/ files are not checked, and a knowledge index row resolves from the module root", () => {
  const index = 'skills/bmod-skf/scripts/knowledge/skf-knowledge-index.csv';
  const { status, out } = runV13({
    [index]: `${fs.readFileSync(path.join(V13_FIXTURE, index), 'utf8')}gone,Gone,"x","y",core,knowledge/missing.md\n`,
    'skills/skf-init-forge/references/bmad.md':
      'Read `{project-root}/_bmad/config.toml`, `{project-root}/_bmad/config.user.toml` and `{project-root}/_bmad/scripts/resolve_config.py`.\n',
  });
  assert.strictEqual(status, 1, out);
  assert.match(out, /Target not found: skills[\\/]bmod-skf[\\/]scripts[\\/]knowledge[\\/]missing\.md/);
  assert.match(out, /Broken references: 1/);
});

test('v13: a {project-root}/src/ path with no installed twin is not reported (SKF 13 has no src/ fallback)', () => {
  const { status, out } = runV13({ 'skills/skf-init-forge/references/s.md': `${S('shared/p.md')}\n` });
  assert.strictEqual(status, 0, out);
  assert.doesNotMatch(out, /\[SRC-PATH]/);
});

test('v12: a {skill-root} path is not read, as before', () => {
  const { status, out } = runTool({ 'skf-a/SKILL.md': 'Load `{skill-root}/references/missing.md`.\n' }, ['--strict']);
  assert.strictEqual(status, 0, out);
  assert.match(out, /References checked: 0/);
});

test("without --src-dir, the checkout's layout picks skills/ (v13) or src/ (v12)", () => {
  const checkout = (tree) => {
    const root = fs.mkdtempSync(path.join(os.tmpdir(), 'vfr-checkout-'));
    tmpRoots.push(root);
    fs.mkdirSync(path.join(root, 'tools'));
    fs.mkdirSync(path.join(root, 'tools', 'cli', 'lib'), { recursive: true });
    for (const name of ['validate-file-refs.js', 'layout.js', 'prose-contract.js', path.join('cli', 'lib', 'python.js')])
      fs.copyFileSync(path.join(__dirname, '..', 'tools', name), path.join(root, 'tools', name));
    fs.symlinkSync(path.join(__dirname, '..', 'node_modules'), path.join(root, 'node_modules'), 'junction');
    tree(root);
    const result = spawnSync(process.execPath, [path.join(root, 'tools', 'validate-file-refs.js'), '--strict'], {
      encoding: 'utf8',
      env: quietEnv(),
    });
    return { root, status: result.status, out: result.stdout + result.stderr };
  };
  const v13 = checkout((root) => copyTree(V13_FIXTURE, root));
  assert.strictEqual(v13.status, 0, v13.out);
  assert.ok(v13.out.includes(`Validating file references in: ${path.join(v13.root, 'skills')} (SKF 13 layout`), v13.out);
  const v12 = checkout((root) => {
    fs.mkdirSync(path.join(root, 'src', 'skf-a'), { recursive: true });
    fs.writeFileSync(path.join(root, 'src', 'module.yaml'), 'code: skf\n');
    fs.writeFileSync(path.join(root, 'src', 'skf-a', 's.md'), `${S('shared/p.md')}\n`);
  });
  assert.strictEqual(v12.status, 1, v12.out);
  assert.ok(v12.out.includes(`Validating file references in: ${path.join(v12.root, 'src')}\n`), v12.out);
  assert.match(v12.out, /Unpaired src\/ paths: 1/);
});

// --- Prose contracts: helper-flag --------------------------------------------

const prose = require(path.join(__dirname, '..', 'tools', 'prose-contract.js'));

test('shellWords: quotes, $(...) and {placeholders} stay whole; an operator ends the command', () => {
  const words = prose.shellWords(`rec --warning "$(cat "{a b}" --x)" {each path, quoted} 'it --y' --z 2> err | jq`);
  assert.deepStrictEqual(
    words.map((w) => [w.text, w.quoted]),
    [
      ['rec', false],
      ['--warning', false],
      ['"$(cat "{a b}" --x)"', true],
      ['{each path, quoted}', false],
      ["'it --y'", true],
      ['--z', false],
      ['2', false],
    ],
  );
});

test('commandsIn: fenced lines join on a trailing backslash, a heredoc body is skipped, inline spans count', () => {
  const md = [
    'Run `uv run {h} a --one`.', // 1
    '```bash', // 2
    'uv run {h} b \\', // 3
    '  --two', // 4
    "uv run {h} c <<'EOF'", // 5
    'uv run {h} d --not-a-command', // 6
    'EOF', // 7
    '```', // 8
    'Then `x`.', // 9
  ].join('\n');
  assert.deepStrictEqual(
    prose.commandsIn(md).map((c) => [c.line, c.text.replaceAll(/\s+/g, ' ')]),
    [
      [1, 'uv run {h} a --one'],
      [3, 'uv run {h} b --two'],
      [5, "uv run {h} c <<'EOF'"],
      [9, 'x'],
    ],
  );
});

test("helperRuns: uv's own options before the script are skipped", () => {
  const runs = prose.helperRuns('uv run --no-project --with pyyaml "{h}" sub --f');
  assert.deepStrictEqual(
    runs.map((r) => [r.script, r.words.map((w) => w.text)]),
    [['{h}', ['sub', '--f']]],
  );
});

const SURFACE = {
  parser: {
    flags: { '-h': false, '--help': false, '--verbose': false, '--format': true },
    positionals: 1,
    abbrev: true,
    subs: {
      emit: { flags: { '-h': false, '--help': false, '--run-dir': true }, positionals: 0, abbrev: true, subs: {} },
      record: { flags: { '-h': false, '--help': false, '--warning': true }, positionals: 0, abbrev: true, subs: {} },
    },
  },
  extra: [],
  opaque: [],
};

test('checkHelperRun: flags are judged against the subcommand they follow', () => {
  const check = (cmd) => prose.checkHelperRun(prose.helperRuns(cmd)[0].words, SURFACE, 'h.py');
  assert.deepStrictEqual(check('uv run {h} --format json "{folder}" emit --run-dir "{d}" [--help]'), []);
  assert.deepStrictEqual(check('uv run {h} {folder} emit --warning "x --nope"'), ['h.py emit does not accept --warning']);
  assert.deepStrictEqual(check('uv run {h} {folder} emitt'), ['h.py has no subcommand emitt (it has emit, record)']);
  assert.deepStrictEqual(check('uv run {h} --nope {folder} record'), ['h.py does not accept --nope before its subcommand']);
  // A subcommand given as a placeholder cannot be told: any flag of the helper passes, others do not
  assert.deepStrictEqual(check('uv run {h} {folder} {sub} --warning --run-dir --zz'), ['h.py does not accept --zz']);
  // An opaque reading, or flags the helper reads by hand, never fail a run
  assert.deepStrictEqual(prose.checkHelperRun(prose.helperRuns('uv run {h} --zz')[0].words, { ...SURFACE, opaque: ['x'] }, 'h.py'), []);
  assert.deepStrictEqual(
    prose.checkHelperRun(prose.helperRuns('uv run {h} {f} emit --zz')[0].words, { ...SURFACE, extra: ['--zz'] }, 'h.py'),
    [],
  );
});

// A helper with the argparse shapes SKF's helpers use: a subcommand loop over
// literal pairs, a wrapper that returns add_parser, a shared-flags function,
// a mutually exclusive group, and a by-hand reader behind parse_known_args.
const DEMO_CLI = `import argparse, sys

FLAGS = ("--alpha", "--beta")


def common(p):
    p.add_argument("--run-dir", required=True)


def build_parser():
    parser = argparse.ArgumentParser(prog="skf-demo-cli")
    sub = parser.add_subparsers(dest="cmd", required=True)

    def command(name, text):
        return sub.add_parser(name, help=text)

    emit = command("emit", "emit it")
    common(emit)
    kind = emit.add_mutually_exclusive_group()
    kind.add_argument("--warning", action="append")
    for name, text in (("find", "find it"), ("list", "list them")):
        p = sub.add_parser(name, help=text)
        p.add_argument("--forge-data")
    return parser


def main(argv=None):
    return build_parser().parse_args(argv)


if __name__ == "__main__":
    raise SystemExit(main())
`;

const DEMO_HAND = `import argparse, sys


def main(argv):
    _, argv = argparse.ArgumentParser(prog="skf-demo-hand").parse_known_args(argv)
    if argv and argv[0] == "--root":
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
`;

/** A step file of the fixture's skf-init-forge that binds the demo helpers and runs `body`. */
function helperStep(body) {
  return (
    "---\ndemoCliHelper: '{project-root}/_bmad/skf/scripts/skf-demo-cli.py'\n---\n\n# Step\n\n" +
    'Bind `{handHelper}` ← `{project-root}/_bmad/skf/scripts/skf-demo-hand.py` and `{run_dir}` ← the run folder, then run:\n\n' +
    body
  );
}

const HELPERS = {
  'skills/bmod-skf/scripts/skf-demo-cli.py': DEMO_CLI,
  'skills/bmod-skf/scripts/skf-demo-hand.py': DEMO_HAND,
};

test('v13 helper-flag: commands that match the helpers pass --strict', () => {
  const { status, out } = runV13({
    ...HELPERS,
    'skills/skf-init-forge/references/run.md': helperStep(
      '```bash\nuv run {demoCliHelper} emit --run-dir "{run_dir}" \\\n  --warning "$(cat x --nope)"\n' +
        'uv run "{demoCliHelper}" list --forge-data "{forge_data_folder}" 2> err.txt\n```\n\n' +
        'Then `uv run {handHelper} --root "{skills_output_folder}"` and `uv run {project-root}/_bmad/skf/scripts/skf-demo-cli.py find --help`.\n',
    ),
  });
  assert.strictEqual(status, 0, out);
  assert.match(out, /Prose-contract issues: 0/);
});

test('v13 helper-flag: a flag, or a subcommand, the helper does not accept fails --strict at its line', () => {
  const { status, out } = runV13({
    ...HELPERS,
    'skills/skf-init-forge/references/run.md': helperStep(
      '```bash\nuv run {demoCliHelper} find --run-dir "{run_dir}"\n```\n\n' +
        'Then `uv run {demoCliHelper} emitt --run-dir x` and `uv run {handHelper} --rooot x`.\n',
    ),
  });
  assert.strictEqual(status, 1, out);
  const at = (line, reason) => `[HELPER-FLAG] ${path.join('skills', 'skf-init-forge', 'references', 'run.md')}:${line}: ${reason}`;
  assert.ok(out.includes(at(10, 'skf-demo-cli.py find does not accept --run-dir')), out);
  assert.ok(out.includes(at(13, 'skf-demo-cli.py has no subcommand emitt (it has emit, find, list)')), out);
  assert.ok(out.includes(at(13, 'skf-demo-hand.py does not accept --rooot')), out);
  assert.match(out, /Prose-contract issues: 3/);
});

// --- Prose contracts: placeholder ---------------------------------------------

test('recordConfigKeys: the config_questions keys and the config_defaults keys', () => {
  const toml =
    '[bmod]\ncode = "skf"\n[[bmod.config_questions]]\nkey = "skills_output_folder"\nprompt = "x"\n[bmod.config_defaults]\nsidecar_path = "y"\n';
  assert.deepStrictEqual(prose.recordConfigKeys(toml), ['skills_output_folder', 'sidecar_path']);
  // a multi-line string holds no table and no key
  const fooled = 'm = """\n[[bmod.config_questions]]\nkey = "not_one"\n"""\n[bmod.config_defaults]\nides = "x"\n';
  assert.deepStrictEqual(prose.recordConfigKeys(fooled), ['ides']);
});

/** A step of the fixture's skf-init-forge whose fenced command uses placeholders. */
function placeholderStep(prose, command) {
  return `---\nreportFile: '{run_dir}/report.md'\n---\n\n# Step\n\n${prose}\n\n\`\`\`bash\n${command}\n\`\`\`\n`;
}

test('v13 placeholder: every value a fenced command uses is defined somewhere, so --strict passes', () => {
  const { status, out } = runV13({
    'skills/skf-init-forge/references/defined.md': placeholderStep(
      'Bind `{run_dir}` ← the run folder. `<tier>` is the tier step 1 chose. The `{report}` file is read later. ' +
        'Pass one `--pattern` for each glob.',
      'uv run "{skill-root}/scripts/build-report.py" --out "{reportFile}" --root "{project-root}" --tier <tier> ' +
        '--report {report} --pattern "{glob}" --mode {stage_mode} --each "<the file it names>"',
    ),
    // `{stage_mode}` is named in another file of the same skill, and a customize.toml key names `{activation_steps_prepend}`
    'skills/skf-init-forge/references/other.md': '# Other\n\nSet `stage_mode` to `full`.\n',
    'skills/skf-init-forge/references/toml.md': placeholderStep('Run it:', 'echo {activation_steps_prepend} {skills_output_folder}'),
  });
  assert.strictEqual(status, 0, out);
  assert.match(out, /Prose-contract issues: 0/);
});

test('v13 placeholder: a {name} or <name> no file of the skill defines fails --strict at its command', () => {
  const { status, out } = runV13({
    'skills/skf-init-forge/references/undefined.md': placeholderStep(
      'Run the report on the working folder:',
      'uv run "{skill-root}/scripts/build-report.py" --target-dir <skill-working-dir> \\\n  --out "{run_dir}/{report_nmae}.md"',
    ),
    // a name another skill defines does not count
    'skills/skf-forger/references/names.md': '# Names\n\n`{report_nmae}` is a typo kept elsewhere.\n',
  });
  assert.strictEqual(status, 1, out);
  const at = `[PLACEHOLDER] ${path.join('skills', 'skf-init-forge', 'references', 'undefined.md')}:10: `;
  assert.ok(out.includes(`${at}<skill-working-dir> in a command is defined nowhere`), out);
  assert.ok(out.includes(`${at}{report_nmae} in a command is defined nowhere`), out);
  assert.ok(out.includes(`${at}{run_dir} in a command is defined nowhere`), out);
  assert.match(out, /Prose-contract issues: 3/);
});

test('v13 placeholder: a shell ${VAR} is not a {placeholder}, with or without one beside it', () => {
  const step = (command) => ({ 'skills/skf-init-forge/references/shell.md': placeholderStep('Run it:', command) });
  const shell = runV13(step('echo "${TMPVAR}" "a${TMPVAR}b"'));
  assert.strictEqual(shell.status, 0, shell.out);
  const both = runV13(step('echo "${TMPVAR}" "{TMPVAR}"'));
  assert.strictEqual(both.status, 1, both.out);
  assert.match(both.out, /Prose-contract issues: 1/);
});

// --- Prose contracts: section-ref --------------------------------------------

test('sectionsOf: numbered headings, bold leads and the section a file says it is; fences left out', () => {
  const content =
    '# Step 5b §7: Split\n\n### 1. One\n\n### §2. Two\n\n**2a. Sub-step.** Text.\n\n#### 3.1 Deep\n\n```md\n### 9. Not a section\n```\n';
  assert.deepStrictEqual([...prose.sectionsOf(content)].sort(), ['1', '2', '2a', '3', '7']);
});

const SECTION_FILES = {
  'skills/skf-init-forge/references/step-one.md':
    "---\nsubStepFile: './sub-step.md'\n---\n\n# Step 1\n\n### 1. Read\n\nThen go on to §2a, as section 1 says.\n\n" +
    '### 2. Act\n\n**2a. Write.** Load `{subStepFile}`. step-two.md §3 and §3b come next; see §3 of `step-two.md`.\n',
  // a file the step loads names the step's sections: its own and its caller's resolve
  'skills/skf-init-forge/references/sub-step.md': '# Sub-step\n\n### 1. Check\n\nReturn to §2a.\n',
  'skills/skf-init-forge/references/step-two.md':
    '# Step 2\n\n### 3. Finish\n\n### 3b. Report\n\nAs step 1 §9 says, its §8 is elsewhere.\n',
};

test('v13 section-ref: references to sections that exist pass --strict', () => {
  const { status, out } = runV13(SECTION_FILES);
  assert.strictEqual(status, 0, out);
  assert.match(out, /Prose-contract issues: 0/);
});

test('v13 section-ref: a section no file has fails --strict at its line', () => {
  const files = { ...SECTION_FILES };
  files['skills/skf-init-forge/references/step-one.md'] = files['skills/skf-init-forge/references/step-one.md']
    .replace('go on to §2a', 'go on to §2c')
    .replace('step-two.md §3 and §3b', 'step-two.md §3 and §4')
    .replace('as section 1 says', 'as section 5 says');
  const { status, out } = runV13(files);
  assert.strictEqual(status, 1, out);
  const at = `[SECTION-REF] ${path.join('skills', 'skf-init-forge', 'references', 'step-one.md')}:`;
  assert.ok(out.includes(`${at}9: §2c names no section of this file or of a file it loads or that loads it`), out);
  assert.ok(out.includes(`${at}9: section 5 names no section of this file or of a file it loads or that loads it`), out);
  assert.ok(out.includes(`${at}13: step-two.md has no section 4`), out);
  assert.match(out, /Prose-contract issues: 3/);
});

// --- Prose contracts: tier-words ---------------------------------------------

const TIER_TABLE =
  '# Progressive Capability\n\n| Tier | Requirements | Capabilities |\n| --- | --- | --- |\n' +
  '| Quick | No tools required | Fast |\n| Forge | ast-grep available | AST |\n' +
  '| Forge+ | ast-grep + ccc | Semantic |\n| Deep | ast-grep + gh + qmd | Full |\n';
const TIER_TOOLS = { ast_grep: { name: 'ast-grep' }, ccc: { name: 'ccc' }, gh_cli: { name: 'gh' }, qmd: { name: 'qmd' } };

test('tierRequirements: the tier table, its tools by their tool-requirements.yaml key', () => {
  const { tiers, needs } = prose.tierRequirements(TIER_TABLE, TIER_TOOLS);
  assert.deepStrictEqual(tiers, ['Quick', 'Forge', 'Forge+', 'Deep']);
  assert.deepStrictEqual([...needs.get('Quick')], []);
  assert.deepStrictEqual([...needs.get('Forge+')], ['ast_grep', 'ccc']);
  assert.deepStrictEqual([...needs.get('Deep')], ['ast_grep', 'gh_cli', 'qmd']);
  assert.match(prose.tierRequirements(TIER_TABLE, { ast_grep: { name: 'ast-grep' } }).error, /names ccc, which tool-requirements\.yaml/);
  assert.match(prose.tierRequirements('# No table\n', TIER_TOOLS).error, /no tier table/);
});

test('tiersNamed: a run of tier names, a lone name beside "tier", and "and above"', () => {
  const order = ['Quick', 'Forge', 'Forge+', 'Deep'];
  assert.deepStrictEqual(prose.tiersNamed('CCC check (Forge+ and Deep, a local source only).', order), ['Forge+', 'Deep']);
  assert.deepStrictEqual(prose.tiersNamed('Enrichment (Deep Tier Only)', order), ['Deep']);
  assert.deepStrictEqual(prose.tiersNamed('Forge tier and above', order), ['Forge', 'Forge+', 'Deep']);
  assert.deepStrictEqual(prose.tiersNamed('Forge Status Report', order), []);
});

/** A step whose bold lead names tiers, followed by a condition on `tools.*`. */
const tierStep = (lead, condition) =>
  `# Step\n\n**${lead}** ${condition}, run the check.\n\n### 2. Enrich (Deep Tier Only)\n\nWhen \`tools.qmd\` is true, enrich.\n`;

test('v13 tier-words: leads that name the tiers their condition runs at pass --strict', () => {
  const { status, out } = runV13({
    'skills/bmod-skf/scripts/knowledge/progressive-capability.md': TIER_TABLE,
    'skills/bmod-skf/scripts/shared/tool-requirements.yaml': `schema_version: 1\ntools:\n${Object.entries(TIER_TOOLS)
      .map(([key, tool]) => `  ${key}:\n    name: ${tool.name}\n`)
      .join('')}`,
    'skills/skf-init-forge/references/tiers.md': tierStep(
      'CCC check (Forge+ and Deep).',
      'When the tier is Forge+ or Deep and `tools.ccc` is true',
    ),
    'skills/skf-init-forge/references/forge-up.md': tierStep('Structure (Forge tier and above).', 'When `tools.ast_grep` is true'),
  });
  assert.strictEqual(status, 0, out);
  assert.match(out, /Prose-contract issues: 0/);
});

test('v13 tier-words: a lead that names tiers its tools.* condition does not run at fails --strict', () => {
  const files = {
    'skills/bmod-skf/scripts/knowledge/progressive-capability.md': TIER_TABLE,
    'skills/bmod-skf/scripts/shared/tool-requirements.yaml': `schema_version: 1\ntools:\n${Object.entries(TIER_TOOLS)
      .map(([key, tool]) => `  ${key}:\n    name: ${tool.name}\n`)
      .join('')}`,
    // the live defect: Deep does not require ccc, so `tools.ccc` alone is a Forge+ condition
    'skills/skf-init-forge/references/tiers.md': tierStep('CCC check (Forge+ and Deep, a local source only).', 'When `tools.ccc` is true'),
  };
  let { status, out } = runV13(files);
  assert.strictEqual(status, 1, out);
  const at = `[TIER-WORDS] ${path.join('skills', 'skf-init-forge', 'references', 'tiers.md')}:3: `;
  assert.ok(out.includes(`${at}the lead names Forge+ and Deep but its condition tests tools.ccc, which only Forge+ requires`), out);
  assert.match(out, /Prose-contract issues: 1/);
  // with no tier table to read, the rule says it could not run
  ({ status, out } = runV13({ ...files, 'skills/bmod-skf/scripts/knowledge/progressive-capability.md': null }));
  assert.strictEqual(status, 1, out);
  assert.ok(
    out.includes(
      `${at}the rule could not run: ${path.join('skills', 'bmod-skf', 'scripts', 'knowledge', 'progressive-capability.md')} is missing`,
    ),
    out,
  );
});

/** A folder with one helper, and the ctx of checkHelperFlags for a page that runs it. */
function helperFlagsCtx(python) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'vfr-helper-'));
  tmpRoots.push(root);
  const script = path.join(root, 'skf-demo-é.py');
  fs.writeFileSync(script, DEMO_CLI);
  return { root, files: [{ file: path.join(root, 'run.md'), content: '`uv run {h} emit --zz`' }], python, resolveHelper: () => script };
}

test('readHelperSurfaces: the helper paths go through stdin, so the command line keeps its length', () => {
  const { root } = helperFlagsCtx(null);
  const echo = path.join(root, 'echo.js');
  fs.writeFileSync(
    echo,
    "const chunks = [];\nprocess.stdin.on('data', (c) => chunks.push(c)).on('end', () => {\n" +
      "  process.stdout.write(JSON.stringify({ argv: process.argv.slice(2), stdin: Buffer.concat(chunks).toString('utf8') }));\n});\n",
  );
  const scripts = Array.from({ length: 1000 }, (_, i) => path.join(root, `skf-helper-${i}.py`));
  const seen = prose.readHelperSurfaces([process.execPath, echo], scripts);
  assert.deepStrictEqual(seen.get('argv'), ['-I', '-c', prose.HELPER_SURFACE_PY]);
  assert.deepStrictEqual(JSON.parse(seen.get('stdin')), scripts);
});

test('checkHelperFlags: a helper whose path is not ASCII is read; a Python that does not start, or fails, says why', () => {
  const python = require(path.join(__dirname, '..', 'tools', 'cli', 'lib', 'python.js')).findPython();
  const read = prose.checkHelperFlags(helperFlagsCtx(python));
  assert.deepStrictEqual(
    read.issues.map((issue) => issue.reason),
    ['skf-demo-é.py emit does not accept --zz'],
  );
  const { root, ...ctx } = helperFlagsCtx(null);
  const missing = prose.checkHelperFlags({ ...ctx, python: [path.join(root, 'no-such-python')] });
  assert.deepStrictEqual(missing.issues, []);
  assert.match(missing.skipped, /^the helper reader did not run: .*ENOENT/);
  const failing = path.join(root, 'fail.js');
  fs.writeFileSync(failing, "console.error('first line');\nconsole.error('no module named ast');\nprocess.exitCode = 1;\n");
  const failed = prose.checkHelperFlags({ ...ctx, python: [process.execPath, failing] });
  assert.deepStrictEqual(failed, { issues: [], skipped: 'the helper reader failed: no module named ast' });
});

if (process.platform !== 'win32') {
  test('v13 helper-flag: with no Python to read the helpers, the rule says it could not run and --strict fails', () => {
    const { status, out } = runV13(
      { ...HELPERS, 'skills/skf-init-forge/references/run.md': helperStep('`uv run {demoCliHelper} find`\n') },
      ['--strict'],
      { ...quietEnv(), PATH: '' },
    );
    assert.strictEqual(status, 1, out);
    assert.match(out, /\[HELPER-FLAG] skills:0: the rule could not run: no Python 3\.11 or later was found/);
  });
}

for (const root of tmpRoots) fs.rmSync(root, { recursive: true, force: true });

console.log(`\n${passed} passed, ${failed} failed`);
process.exit(failed === 0 ? 0 : 1);
