/**
 * Tests for tools/toolsmith-gate.js, the gate that runs BMAD-METHOD's
 * validators over this repository and compares their findings with
 * test/toolsmith-baseline.json.
 *
 * Offline: no uv, no network, no BMAD checkout. The reports are fixture JSON
 * in the shape each validator prints, and the BMAD layouts are throwaway
 * folders.
 *
 * - The comparison: clean, a new finding, a stale baseline entry, and the
 *   key (skill, path, rule, text; never the line).
 * - Each validator's report turned into findings, and the baseline's checks.
 * - Where the scripts are found, and the pinned version they must carry.
 * - The committed baseline, the CI step that runs the gate, and the one
 *   whole-table config read scan_config_reads counts SKF's keys through.
 *
 * Usage: node test/test-toolsmith-gate.js
 */

const assert = require('node:assert');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const yaml = require('yaml');

const gate = require('../tools/toolsmith-gate.js');

const REPO = path.join(__dirname, '..');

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

// --- fixtures, in the shape the validators print ---

/** scan_scripts.py on the record: two network imports in one helper. */
const SCAN_SCRIPTS_REPORT = JSON.parse(`{
  "skill": "bmod-skf",
  "scripts": [{"path": "scripts/skf-github-probe.py", "has_pep723": true, "floor": ">=3.11", "has_test": true, "has_argparse": true}],
  "findings": [
    {"path": "scripts/skf-github-probe.py", "line": 139, "rule": "network-call", "text": "socket",
     "fix": "work offline, or say in the module docstring why the script needs the network"},
    {"path": "scripts/skf-github-probe.py", "line": 145, "rule": "network-call", "text": "urllib.request",
     "fix": "work offline, or say in the module docstring why the script needs the network"}
  ]
}`);

/** scan_paths.py on a member that names a retired skill. */
const SCAN_PATHS_REPORT = JSON.parse(`{
  "skill": "skf-drop-skill",
  "files_scanned": 7,
  "findings": [
    {"path": "SKILL.md", "line": 104, "rule": "retired-skill", "text": "skf-setup", "fix": "renamed: use \`skf-init-forge\`"}
  ]
}`);

/** scan_config_reads.py on skills/: one unasked read, one unread default. */
const CONFIG_READS_REPORT = JSON.parse(`{
  "records": [{"code": "skf", "path": "bmod-skf/bmod.toml", "questions": ["skills_output_folder"], "defaults": ["ides"]}],
  "unasked": [{"skill": "skf-quick-skill", "file": "skf-quick-skill/SKILL.md", "line": 63, "key": "modules.skf.colour"}],
  "unread": [{"key": "modules.skf.ides"}]
}`);

const VALIDATE_MANIFESTS_STDERR = [
  'bmod file validation failed (2):',
  "  skills/skf-forger/bmod.toml: [skill] bmod names 'bmod-skf', but skills/bmod-skf/bmod.toml does not list 'skf-forger'",
  "  skills/: every module record carries one version, stamped together; 'skf' 12.0.1",
  '',
].join('\n');

const NETWORK = (file, text) => ({ skill: 'bmod-skf', path: `scripts/${file}`, rule: 'network-call', text });

// --- the comparison ---

test('clean: every finding is in the baseline and every entry is found', () => {
  const found = gate.fromSkillReport('scan_scripts', 'bmod-skf', SCAN_SCRIPTS_REPORT);
  const entries = [NETWORK('skf-github-probe.py', 'socket'), NETWORK('skf-github-probe.py', 'urllib.request')];
  const result = gate.compareFindings(found, entries);
  assert.deepStrictEqual(result.added, []);
  assert.deepStrictEqual(result.stale, []);
  assert.strictEqual(result.matched, 2);
  const { lines, annotations } = gate.report(result, 'test/toolsmith-baseline.json');
  assert.deepStrictEqual(lines, ['toolsmith-gate: clean, 2 findings, each held by test/toolsmith-baseline.json']);
  assert.deepStrictEqual(annotations, []);
});

test('a finding the baseline does not hold is reported as new, with the entry that would hold it', () => {
  const found = [
    ...gate.fromSkillReport('scan_scripts', 'bmod-skf', SCAN_SCRIPTS_REPORT),
    ...gate.fromSkillReport('scan_paths', 'skf-drop-skill', SCAN_PATHS_REPORT),
  ];
  const entries = [NETWORK('skf-github-probe.py', 'socket'), NETWORK('skf-github-probe.py', 'urllib.request')];
  const result = gate.compareFindings(found, entries);
  assert.deepStrictEqual(
    result.added.map((finding) => gate.findingKey(finding)),
    [gate.findingKey({ skill: 'skf-drop-skill', path: 'SKILL.md', rule: 'retired-skill', text: 'skf-setup' })],
  );
  assert.deepStrictEqual(result.stale, []);
  const { lines, annotations } = gate.report(result, 'test/toolsmith-baseline.json');
  assert.strictEqual(lines[0], 'toolsmith-gate: 1 finding not in test/toolsmith-baseline.json:');
  assert.strictEqual(
    lines[1],
    '  skills/skf-drop-skill/SKILL.md:104 [scan_paths retired-skill] skf-setup (fix: renamed: use `skf-init-forge`)',
  );
  assert.ok(lines.includes('  {"skill":"skf-drop-skill","path":"SKILL.md","rule":"retired-skill","text":"skf-setup"}'), lines.join('\n'));
  assert.deepStrictEqual(annotations, ['::error file=skills/skf-drop-skill/SKILL.md,line=104::Toolsmith retired-skill: skf-setup']);
});

test('a baseline entry no validator reports any more is stale', () => {
  const found = gate.fromSkillReport('scan_scripts', 'bmod-skf', {
    findings: SCAN_SCRIPTS_REPORT.findings.filter((item) => item.text !== 'socket'),
  });
  const entries = [NETWORK('skf-github-probe.py', 'socket'), NETWORK('skf-github-probe.py', 'urllib.request')];
  const result = gate.compareFindings(found, entries);
  assert.deepStrictEqual(result.added, []);
  assert.deepStrictEqual(result.stale, [NETWORK('skf-github-probe.py', 'socket')]);
  const { lines } = gate.report(result, 'test/toolsmith-baseline.json');
  assert.match(
    lines[0],
    /^toolsmith-gate: 1 baseline entry no validator reports any more; remove it from test\/toolsmith-baseline\.json:$/,
  );
  assert.strictEqual(lines[1], '  {"skill":"bmod-skf","path":"scripts/skf-github-probe.py","rule":"network-call","text":"socket"}');
});

test('a finding is keyed by skill, path, rule and text: a moved line still matches, and a repeat counts once', () => {
  const moved = gate.fromSkillReport('scan_scripts', 'bmod-skf', {
    findings: SCAN_SCRIPTS_REPORT.findings.map((item) => ({ ...item, line: item.line + 40, fix: 'other words' })),
  });
  const twice = [...moved, ...moved];
  const entries = [NETWORK('skf-github-probe.py', 'socket'), NETWORK('skf-github-probe.py', 'urllib.request')];
  assert.deepStrictEqual(gate.compareFindings(twice, entries), { added: [], stale: [], matched: 2 });
  // The same text in another file, skill or rule is another finding.
  for (const change of [{ path: 'scripts/other.py' }, { skill: 'skf-forger' }, { rule: 'model-id' }]) {
    const result = gate.compareFindings([{ ...moved[0], ...change }, moved[1]], entries);
    assert.strictEqual(result.added.length, 1, JSON.stringify(change));
    assert.strictEqual(result.stale.length, 1, JSON.stringify(change));
  }
});

// --- each validator's report ---

test('init_skill, scan_paths and scan_scripts findings keep the skill, path, rule and text', () => {
  assert.deepStrictEqual(gate.fromSkillReport('scan_paths', 'skf-drop-skill', SCAN_PATHS_REPORT), [
    {
      tool: 'scan_paths',
      skill: 'skf-drop-skill',
      path: 'SKILL.md',
      rule: 'retired-skill',
      text: 'skf-setup',
      line: 104,
      fix: 'renamed: use `skf-init-forge`',
    },
  ]);
  assert.deepStrictEqual(gate.fromSkillReport('init_skill', 'skf-forger', { ok: true, skill: 'skf-forger', bmod: 'ok', findings: [] }), []);
  assert.throws(() => gate.fromSkillReport('init_skill', 'skf-forger', { ok: false, error: 'x' }), gate.GateError);
});

test('scan_config_reads: an unasked read belongs to its member, an unread key to the record', () => {
  const found = gate.fromConfigReads(CONFIG_READS_REPORT);
  assert.deepStrictEqual(
    found.map(({ skill, path: file, rule, text, line }) => ({ skill, path: file, rule, text, line })),
    [
      { skill: 'skf-quick-skill', path: 'SKILL.md', rule: 'unasked', text: 'modules.skf.colour', line: 63 },
      { skill: 'bmod-skf', path: 'bmod.toml', rule: 'unread', text: 'modules.skf.ides', line: undefined },
    ],
  );
  assert.deepStrictEqual(gate.fromConfigReads({ records: CONFIG_READS_REPORT.records, unasked: [], unread: [] }), []);
  assert.throws(() => gate.fromConfigReads({ records: [] }), gate.GateError);
});

test('validate_manifests: each indented problem is a repository-wide finding; output without the list is not a report', () => {
  assert.deepStrictEqual(gate.fromValidateManifests(0, ''), []);
  const found = gate.fromValidateManifests(1, VALIDATE_MANIFESTS_STDERR.replaceAll('\n', '\r\n'));
  assert.deepStrictEqual(
    found.map(({ skill, path: file, rule }) => ({ skill, path: file, rule })),
    [
      { skill: '', path: '', rule: 'validate_manifests' },
      { skill: '', path: '', rule: 'validate_manifests' },
    ],
  );
  assert.match(found[0].text, /^skills\/skf-forger\/bmod\.toml: \[skill\] bmod names/);
  const { lines, annotations } = gate.report(gate.compareFindings(found.slice(1), []), 'b.json');
  assert.strictEqual(lines[1], "  [validate_manifests] skills/: every module record carries one version, stamped together; 'skf' 12.0.1");
  assert.match(annotations[0], /^::error::Toolsmith validate_manifests: skills\/: every module record/);
  // A crash (a traceback, exit 1) or an unexpected exit code is not a list of findings.
  assert.strictEqual(gate.fromValidateManifests(1, 'Traceback (most recent call last):\n  File "x"\n'), null);
  assert.strictEqual(gate.fromValidateManifests(2, VALIDATE_MANIFESTS_STDERR), null);
});

test('an annotation escapes what GitHub Actions would read as a command', () => {
  const finding = { tool: 'scan_paths', skill: 'skf-x', path: 'a,b:c.md', rule: 'missing-file', text: '100% sure\nnext', line: 3 };
  const { annotations } = gate.report(gate.compareFindings([finding], []), 'b.json');
  assert.deepStrictEqual(annotations, ['::error file=skills/skf-x/a%2Cb%3Ac.md,line=3::Toolsmith missing-file: 100%25 sure%0Anext']);
});

// --- the baseline file ---

test('the baseline must name a release and key every entry once', () => {
  const entry = NETWORK('skf-check-urls.py', 'socket');
  const text = (data) => JSON.stringify(data);
  assert.deepStrictEqual(gate.parseBaseline(text({ bmad_version: '7.2.1', findings: [entry] })), {
    bmadVersion: '7.2.1',
    entries: [entry],
  });
  assert.throws(() => gate.parseBaseline('{'), /not JSON/);
  assert.throws(() => gate.parseBaseline(text({ findings: [] })), /no bmad_version/);
  assert.throws(() => gate.parseBaseline(text({ bmad_version: 'v7.2.1', findings: [] })), /no bmad_version/);
  assert.throws(() => gate.parseBaseline(text({ bmad_version: '7.2.1' })), /no findings list/);
  assert.throws(
    () => gate.parseBaseline(text({ bmad_version: '7.2.1', findings: [{ ...entry, text: 3 }] })),
    /findings\[0\] has no string text/,
  );
  assert.throws(() => gate.parseBaseline(text({ bmad_version: '7.2.1', findings: [entry, { ...entry }] })), /findings\[1\] repeats/);
});

// --- where the scripts come from ---

/** A throwaway BMAD layout: `install` (bmad/ beside bmad-toolsmith/) or `checkout` (BMAD-METHOD's skills/<module>/). */
function makeBmad(layout, { coreVersion = '7.2.1', toolsmithVersion = '7.2.1', drop = [] } = {}) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'skf-toolsmith-gate-'));
  tmpRoots.push(root);
  const base = layout === 'install' ? { core: '', toolsmith: '' } : { core: 'skills/core-tools', toolsmith: 'skills/toolsmith' };
  const files = {
    [`${base.core}/bmod-core-tools/bmod.toml`]: `[bmod]\ncode = "core-tools"\nversion = "${coreVersion}"\n\n[bmod.config_defaults]\nversion = "0"\n`,
    [`${base.toolsmith}/bmod-toolsmith/bmod.toml`]: `# record\n[bmod]\ncode = "toolsmith"\nversion = "${toolsmithVersion}"\n`,
    [`${base.core}/bmad/scripts/validate_manifests.py`]: '',
    ...Object.fromEntries(
      ['init_skill.py', 'scan_paths.py', 'scan_scripts.py', 'scan_config_reads.py'].map((name) => [
        `${base.toolsmith}/bmad-toolsmith/scripts/${name}`,
        '',
      ]),
    ),
  };
  for (const [rel, content] of Object.entries(files)) {
    if (drop.some((name) => rel.endsWith(name))) continue;
    const full = path.join(root, ...rel.split('/').filter(Boolean));
    fs.mkdirSync(path.dirname(full), { recursive: true });
    fs.writeFileSync(full, content);
  }
  return root;
}

test('the scripts are found in an install skills folder and in a BMAD-METHOD checkout', () => {
  const install = makeBmad('install');
  assert.deepStrictEqual(gate.resolveBmad(install, '7.2.1'), {
    validate_manifests: path.join(install, 'bmad', 'scripts', 'validate_manifests.py'),
    init_skill: path.join(install, 'bmad-toolsmith', 'scripts', 'init_skill.py'),
    scan_paths: path.join(install, 'bmad-toolsmith', 'scripts', 'scan_paths.py'),
    scan_scripts: path.join(install, 'bmad-toolsmith', 'scripts', 'scan_scripts.py'),
    scan_config_reads: path.join(install, 'bmad-toolsmith', 'scripts', 'scan_config_reads.py'),
  });
  const checkout = makeBmad('checkout');
  const scripts = gate.resolveBmad(checkout, '7.2.1');
  assert.strictEqual(scripts.validate_manifests, path.join(checkout, 'skills', 'core-tools', 'bmad', 'scripts', 'validate_manifests.py'));
  assert.strictEqual(scripts.scan_paths, path.join(checkout, 'skills', 'toolsmith', 'bmad-toolsmith', 'scripts', 'scan_paths.py'));
});

test('another release, a record with no version, or a missing script is refused with the way to fetch the pinned one', () => {
  const hint = /git clone --depth 1 --branch v7\.2\.1 https:\/\/github\.com\/bmad-code-org\/BMAD-METHOD/;
  const newer = makeBmad('install', { toolsmithVersion: '7.3.0' });
  assert.throws(
    () => gate.resolveBmad(newer, '7.2.1'),
    (error) => {
      assert.ok(error instanceof gate.GateError);
      assert.match(error.message, /bmod-toolsmith is at 7\.3\.0, and this gate is pinned at 7\.2\.1/);
      assert.match(error.message, hint);
      return true;
    },
  );
  const noRecord = makeBmad('checkout', { drop: ['bmod-core-tools/bmod.toml'] });
  assert.throws(() => gate.resolveBmad(noRecord, '7.2.1'), /no bmod-core-tools\/bmod\.toml version beside it/);
  const noScript = makeBmad('checkout', { drop: ['scan_config_reads.py'] });
  assert.throws(() => gate.resolveBmad(noScript, '7.2.1'), /scan_config_reads\.py is missing/);
  const empty = makeBmad('install', { drop: ['.py', '.toml'] });
  assert.throws(() => gate.resolveBmad(empty, '7.2.1'), /no bmad skill under/);
});

test('recordVersion reads the [bmod] table only', () => {
  const root = makeBmad('install', { coreVersion: '7.2.1' });
  assert.strictEqual(gate.recordVersion(path.join(root, 'bmod-core-tools', 'bmod.toml')), '7.2.1');
  const other = path.join(root, 'other.toml');
  fs.writeFileSync(other, '[skill]\nversion = "1.0.0"\n');
  assert.strictEqual(gate.recordVersion(other), null);
  assert.strictEqual(gate.recordVersion(path.join(root, 'absent.toml')), null);
});

// --- a broken setup ---

/** main() with its console output captured: the exit code and every line it printed. */
function runMain(argv) {
  const lines = [];
  const saved = { log: console.log, error: console.error };
  console.log = (...args) => lines.push(args.join(' '));
  console.error = (...args) => lines.push(args.join(' '));
  try {
    return { code: gate.main(argv), out: lines.join('\n') };
  } finally {
    console.log = saved.log;
    console.error = saved.error;
  }
}

test('a --root with no skills/ folder, or a baseline that is a folder or missing, exits 2, never 1 (a finding)', () => {
  const bmad = makeBmad('install');
  const work = fs.mkdtempSync(path.join(os.tmpdir(), 'skf-toolsmith-gate-'));
  tmpRoots.push(work);
  const baseline = path.join(work, 'baseline.json');
  fs.writeFileSync(baseline, JSON.stringify({ bmad_version: '7.2.1', findings: [] }));
  const args = (baselinePath) => ['--root', work, '--baseline', baselinePath, '--bmad-root', bmad];

  const noSkills = runMain(args(baseline));
  assert.strictEqual(noSkills.code, 2, noSkills.out);
  assert.match(noSkills.out, /toolsmith-gate: no skills\/ folder under /);

  fs.mkdirSync(path.join(work, 'skills'));
  const folder = path.join(work, 'a-folder');
  fs.mkdirSync(folder);
  const folderBaseline = runMain(args(folder));
  assert.strictEqual(folderBaseline.code, 2, folderBaseline.out);
  assert.match(folderBaseline.out, /toolsmith-gate: cannot read the baseline at .*a-folder/);

  const missing = runMain(args(path.join(work, 'absent.json')));
  assert.strictEqual(missing.code, 2, missing.out);
  assert.match(missing.out, /toolsmith-gate: no baseline at .*absent\.json/);
});

// --- the committed baseline and the CI step ---

const BASELINE = gate.parseBaseline(fs.readFileSync(path.join(REPO, 'test', 'toolsmith-baseline.json'), 'utf8'));

test('the committed baseline holds only network-call findings of record helpers that import that module, each with a reason', () => {
  assert.ok(BASELINE.entries.length > 0, 'the baseline is empty: delete the entries list only with the gate');
  for (const entry of BASELINE.entries) {
    const where = JSON.stringify(entry);
    assert.strictEqual(entry.rule, 'network-call', where);
    assert.strictEqual(entry.skill, 'bmod-skf', where);
    assert.match(entry.path, /^scripts\/[^/]+\.py$/, where);
    assert.ok(typeof entry.reason === 'string' && entry.reason.trim(), `${where}: no reason`);
    const source = fs.readFileSync(path.join(REPO, 'skills', entry.skill, ...entry.path.split('/')), 'utf8');
    const name = entry.text.replaceAll('.', String.raw`\.`);
    assert.match(source, new RegExp(String.raw`^\s*(?:import ${name}\b|from ${name} import )`, 'm'), `${where}: not imported`);
  }
});

test("quality.yaml's python job checks out BMAD-METHOD at the baseline's release and runs the gate on it", () => {
  const workflow = yaml.parse(fs.readFileSync(path.join(REPO, '.github', 'workflows', 'quality.yaml'), 'utf8'));
  const raw = fs.readFileSync(path.join(REPO, '.github', 'workflows', 'quality.yaml'), 'utf8');
  const steps = workflow.jobs.python.steps;
  const checkout = steps.find((step) => step.with?.repository === 'bmad-code-org/BMAD-METHOD');
  assert.ok(checkout, 'no BMAD-METHOD checkout in the python job');
  assert.match(checkout.with.ref, /^[0-9a-f]{40}$/, 'the BMAD-METHOD ref is not a commit SHA');
  assert.match(raw, new RegExp(String.raw`ref: ${checkout.with.ref} # v${BASELINE.bmadVersion.replaceAll('.', String.raw`\.`)}\n`));
  const sparse = new Set(checkout.with['sparse-checkout'].split('\n').filter(Boolean));
  for (const pattern of [
    '/skills/core-tools/bmad/scripts/',
    '/skills/core-tools/bmod-core-tools/bmod.toml',
    '/skills/toolsmith/bmad-toolsmith/scripts/',
    '/skills/toolsmith/bmod-toolsmith/bmod.toml',
    '/skills/*/*/retired.toml',
  ]) {
    assert.ok(sparse.has(pattern), `the sparse checkout leaves out ${pattern}`);
  }
  assert.strictEqual(checkout.with['sparse-checkout-cone-mode'], false, 'file patterns need cone mode off');
  const run = steps.findIndex((step) => /npm run toolsmith:gate -- --bmad-root (\S+)/.test(step.run ?? ''));
  assert.ok(run > steps.indexOf(checkout), 'no gate step after the BMAD-METHOD checkout');
  assert.strictEqual(/--bmad-root (\S+)/.exec(steps[run].run)[1], checkout.with.path);
  assert.ok(
    steps.some((step) => step.run === 'npm run test:toolsmith-gate'),
    'the python job does not run these tests',
  );
});

test('a failed BMAD-METHOD checkout is tried once more with the same pin, and a second failure fails the job', () => {
  const workflow = yaml.parse(fs.readFileSync(path.join(REPO, '.github', 'workflows', 'quality.yaml'), 'utf8'));
  const steps = workflow.jobs.python.steps;
  const [first, again, ...more] = steps.filter((step) => step.with?.repository === 'bmad-code-org/BMAD-METHOD');
  assert.ok(first && again, 'the BMAD-METHOD checkout has no second try');
  assert.deepStrictEqual(more, [], 'more than two BMAD-METHOD checkouts');
  assert.strictEqual(again.uses, first.uses);
  assert.deepStrictEqual(again.with, first.with, 'the second try checks out something else');
  assert.strictEqual(first['continue-on-error'], true, 'a failed first try fails the job');
  const failed = `\${{ !cancelled() && steps.${first.id}.outcome == 'failure' }}`;
  assert.strictEqual(again.if, failed, 'the second try does not run on, and only on, a failed first one');
  assert.strictEqual(again['continue-on-error'], undefined, 'a failed second try does not fail the job');
  const [pause, gate] = [/^sleep \d+$/, /npm run toolsmith:gate /].map((run) => steps.findIndex((step) => run.test(step.run ?? '')));
  assert.strictEqual(steps[pause]?.if, failed, 'the pause runs without a failed first try');
  const order = [steps.indexOf(first), pause, steps.indexOf(again), gate];
  assert.deepStrictEqual(
    order,
    [...order].sort((a, b) => a - b),
    'the two tries, the pause and the gate are out of order',
  );
});

// --- the whole-table read scan_config_reads counts SKF's config keys through ---

// scan_config_reads.py's READ_RE: `--key modules.<code>` with no key after it reads every key of that code.
const WHOLE_TABLE_READ = /(?<![\w-])(?:--key|-k)[\s=,"']+modules\.skf(?![\w.-])/;
const SCANNED = new Set(['.md', '.toml', '.yaml', '.yml', '.py']);
const SKIPPED = new Set(['.git', '__pycache__', 'node_modules', '.venv', 'venv', '.pytest_cache', 'tests', '.eval-results']);

test("a member skill names the whole-table read `--key modules.skf`, the one read scan_config_reads counts SKF's 7 keys through", () => {
  // scan_config_reads skips the record folder (bmod-skf/), where skf-preflight.py reads the config, so a member's
  // mention of the resolver call is the only read it sees. Without one, the gate reports all 7 keys unread.
  const skillsDir = path.join(REPO, 'skills');
  const readers = [];
  const walk = (dir) => {
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
      const full = path.join(dir, entry.name);
      if (entry.isDirectory()) {
        if (!SKIPPED.has(entry.name)) walk(full);
      } else if (SCANNED.has(path.extname(entry.name)) && WHOLE_TABLE_READ.test(fs.readFileSync(full, 'utf8'))) {
        readers.push(path.relative(skillsDir, full).split(path.sep).join('/'));
      }
    }
  };
  for (const entry of fs.readdirSync(skillsDir, { withFileTypes: true })) {
    if (entry.isDirectory() && entry.name !== 'bmod-skf' && fs.existsSync(path.join(skillsDir, entry.name, 'SKILL.md'))) {
      walk(path.join(skillsDir, entry.name));
    }
  }
  assert.ok(
    readers.length > 0,
    'no member names `resolve_config.py --key core --key modules.skf`; skills/skf-quick-skill/SKILL.md (Load config) did',
  );
  assert.ok(WHOLE_TABLE_READ.test('`resolve_config.py --key core --key modules.skf`'));
  assert.ok(!WHOLE_TABLE_READ.test('--key modules.skf.sidecar_path'), 'one key is not the whole table');
});

for (const root of tmpRoots) fs.rmSync(root, { recursive: true, force: true });

console.log(`\n${passed} passed, ${failed} failed`);
if (failed > 0) process.exit(1);
