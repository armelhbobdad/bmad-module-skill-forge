/**
 * Tests for tools/toolsmith-gate.js, the gate that runs BMAD-METHOD's
 * validators (validate_manifests.py, and check_skill.py on each skill folder)
 * over this repository and compares their findings with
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
 * - A whole run, with a runner in uv's place.
 * - The committed baseline, the CI steps that run the gate and the manifest
 *   check of SKF's minimum BMAD, CONTRIBUTING.md's install at the baseline's
 *   release, and the one whole-table config read check_skill counts SKF's
 *   keys through.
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

// --- fixtures, in the shape check_skill.py prints ---

/** The customization rules check_skill.py fails a run on. */
const FAILING_CUSTOMIZATION = new Set(['unknown-token', 'menu-item-target', 'mixed-id-keys']);

/** One skill entry of check_skill.py's `skills`, for the folder `place` under skills/, every list empty unless given. */
function skillEntry(place, lists = {}) {
  return {
    skill: place.split('/').at(-1),
    path: `/w/skills/${place}`,
    init_findings: [],
    path_findings: [],
    script_findings: [],
    toml_errors: [],
    customize_findings: [],
    help_findings: [],
    long_paragraphs: [],
    repeated_passages: [],
    ...lists,
  };
}

/** A check_skill.py run on skills/<skill>, as the gate's uv run returns it: `counts` and `ok` follow from the lists. */
function checkSkillRun(skill, lists = {}, more = {}) {
  const entry = skillEntry(skill, lists);
  const reads = more.config_reads;
  const counts = {
    init: entry.init_findings.length,
    paths: entry.path_findings.length,
    scripts: entry.script_findings.length,
    toml: entry.toml_errors.length,
    config_reads: reads ? reads.unasked.length + reads.unread.length + reads.errors.length : 0,
    bmod: more.bmod_validation?.ok === false ? 1 : 0,
    tests_failed: 0,
    invalid_customization: entry.customize_findings.filter((item) => FAILING_CUSTOMIZATION.has(item.rule)).length,
  };
  counts.total = Object.values(counts).reduce((sum, count) => sum + count, 0);
  const report = {
    ok: counts.total === 0,
    target: `/w/skills/${skill}`,
    legacy_module: false,
    message: null,
    skills: [entry],
    config_reads: null,
    bmod_validation: { ok: true, roots: ['/w/skills'], output: 'bmod files valid: 16 skills, 1 module records, 1 knowledge documents.' },
    counts,
    ...more,
  };
  return { status: report.ok ? 0 : 1, stdout: JSON.stringify(report), stderr: '' };
}

/** `run` with its report changed by `edit`. */
function edited(run, edit) {
  const report = JSON.parse(run.stdout);
  edit(report);
  return { ...run, stdout: JSON.stringify(report) };
}

/** check_skill.py's script findings on the record: two network imports in one helper. */
const SCAN_SCRIPTS_REPORT = JSON.parse(`{
  "findings": [
    {"path": "scripts/skf-github-probe.py", "line": 142, "rule": "network-call", "text": "socket",
     "fix": "work offline, or say in the module docstring why the script needs the network"},
    {"path": "scripts/skf-github-probe.py", "line": 148, "rule": "network-call", "text": "urllib.request",
     "fix": "work offline, or say in the module docstring why the script needs the network"}
  ]
}`);

/** check_skill.py's path findings on a member that names a retired skill. */
const SCAN_PATHS_REPORT = JSON.parse(`{
  "findings": [
    {"path": "SKILL.md", "line": 104, "rule": "retired-skill", "text": "skf-setup", "fix": "renamed: use \`skf-init-forge\`"}
  ]
}`);

/** check_skill.py's config_reads on the record folder's run: one unasked read, one unread default. */
const CONFIG_READS_REPORT = JSON.parse(`{
  "modules": ["skills"],
  "records": [{"code": "skf", "path": "bmod-skf/bmod.toml", "questions": ["skills_output_folder"], "defaults": ["ides"]}],
  "unasked": [{"skill": "skf-quick-skill", "file": "skf-quick-skill/SKILL.md", "line": 63, "key": "modules.skf.colour"}],
  "unread": [{"key": "modules.skf.ides"}],
  "errors": []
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
  const found = gate.fromSkillReport('check_skill', 'bmod-skf', SCAN_SCRIPTS_REPORT);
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
    ...gate.fromSkillReport('check_skill', 'bmod-skf', SCAN_SCRIPTS_REPORT),
    ...gate.fromSkillReport('check_skill', 'skf-drop-skill', SCAN_PATHS_REPORT),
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
    '  skills/skf-drop-skill/SKILL.md:104 [check_skill retired-skill] skf-setup (fix: renamed: use `skf-init-forge`)',
  );
  assert.ok(lines.includes('  {"skill":"skf-drop-skill","path":"SKILL.md","rule":"retired-skill","text":"skf-setup"}'), lines.join('\n'));
  assert.deepStrictEqual(annotations, ['::error file=skills/skf-drop-skill/SKILL.md,line=104::Toolsmith retired-skill: skf-setup']);
});

test('a baseline entry no validator reports any more is stale', () => {
  const found = gate.fromSkillReport('check_skill', 'bmod-skf', {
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
  const moved = gate.fromSkillReport('check_skill', 'bmod-skf', {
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

test("check_skill's init, path and script findings keep the skill, path, rule and text", () => {
  assert.deepStrictEqual(gate.fromSkillReport('check_skill', 'skf-drop-skill', SCAN_PATHS_REPORT), [
    {
      tool: 'check_skill',
      skill: 'skf-drop-skill',
      path: 'SKILL.md',
      rule: 'retired-skill',
      text: 'skf-setup',
      line: 104,
      fix: 'renamed: use `skf-init-forge`',
    },
  ]);
  assert.deepStrictEqual(gate.fromSkillReport('check_skill', 'skf-forger', { findings: [] }), []);
  assert.throws(() => gate.fromSkillReport('check_skill', 'skf-forger', { ok: false, error: 'x' }), gate.GateError);
  const run = gate.fromCheckSkill('bmod-skf', checkSkillRun('bmod-skf', { script_findings: SCAN_SCRIPTS_REPORT.findings }));
  assert.deepStrictEqual(
    run.findings.map((finding) => gate.findingKey(finding)),
    [NETWORK('skf-github-probe.py', 'socket'), NETWORK('skf-github-probe.py', 'urllib.request')].map(gate.findingKey),
  );
  assert.strictEqual(run.advisories, 0);
});

test('check_skill: a TOML error and an invalid customization are findings, the other customization and help findings advisories', () => {
  const run = gate.fromCheckSkill(
    'skf-forger',
    checkSkillRun('skf-forger', {
      init_findings: [{ path: 'SKILL.md', line: 2, rule: 'member-prefix-mismatch', text: 'skf-forger', fix: 'prefix it' }],
      toml_errors: [{ path: 'customize.toml', error: 'Invalid value (at line 88, column 9)' }],
      customize_findings: [
        { rule: 'unknown-token', location: 'references/a.md:12', detail: 'workflow.nope is not declared' },
        { rule: 'mixed-id-keys', location: 'customize.toml:31', detail: 'agent.menu mixes `code` and `id` across entries' },
        { rule: 'menu-item-target', location: 'customize.toml:40', detail: 'menu item QS has neither skill nor prompt' },
        { rule: 'missing-resolver-call', location: 'customize.toml:1', detail: 'no prompt file calls resolve_customization.py' },
        { rule: 'unknown-agent-key', location: 'customize.toml:23', detail: 'agent.code is not a standard [agent] key' },
      ],
      help_findings: [{ rule: 'help-frontmatter-keys', location: 'help/x.md:1', detail: 'missing title' }],
    }),
  );
  assert.deepStrictEqual(
    run.findings.map(({ skill, path: file, rule, text, line }) => [skill, file, rule, text, line]),
    [
      ['skf-forger', 'SKILL.md', 'member-prefix-mismatch', 'skf-forger', 2],
      ['skf-forger', 'customize.toml', 'toml-error', 'Invalid value (at line 88, column 9)', undefined],
      ['skf-forger', 'references/a.md', 'unknown-token', 'workflow.nope is not declared', 12],
      ['skf-forger', 'customize.toml', 'mixed-id-keys', 'agent.menu mixes `code` and `id` across entries', 31],
      ['skf-forger', 'customize.toml', 'menu-item-target', 'menu item QS has neither skill nor prompt', 40],
    ],
  );
  assert.strictEqual(run.advisories, 3);
  assert.strictEqual(run.readFindings, null, "a member's run checks no config reads");
});

test('check_skill: a folder with no SKILL.md, nested skills, or an old-format module is a finding', () => {
  const missing = { tool: 'check_skill', skill: 'skf-x', path: 'SKILL.md', rule: 'skill-md-missing', text: 'no SKILL.md', line: 1 };
  const refused = { status: 1, stdout: '', stderr: 'check_skill: no SKILL.md found under /w/skills/skf-x\n' };
  assert.deepStrictEqual(gate.fromCheckSkill('skf-x', refused).findings, [missing]);
  const holding = (...places) => edited(checkSkillRun('skf-x'), (report) => (report.skills = places.map((place) => skillEntry(place))));
  assert.deepStrictEqual(gate.fromCheckSkill('skf-x', holding('skf-x')).findings, []);
  // The one skill it holds may carry its own name (skills/skf-x/skf-x/SKILL.md): that is not the folder itself.
  for (const places of [['skf-x/inner'], ['skf-x/skf-x'], ['skf-x/skf-x', 'skf-x/inner'], ['skf-x', 'skf-x/inner'], []]) {
    assert.deepStrictEqual(gate.fromCheckSkill('skf-x', holding(...places)).findings, [missing], JSON.stringify(places));
  }
  const message = 'old-format module: convert it with the migrate mode';
  const legacy = checkSkillRun('skf-x', {}, { ok: false, legacy_module: true, message, skills: [] });
  assert.deepStrictEqual(gate.fromCheckSkill('skf-x', legacy).findings, [
    { tool: 'check_skill', skill: 'skf-x', path: '', rule: 'legacy-module', text: message },
  ]);
});

test('check_skill: a run with no report, or with a report this gate cannot read in full, is refused, not counted as clean', () => {
  const refused = (run, message) =>
    assert.throws(
      () => gate.fromCheckSkill('skf-x', run),
      (error) => error instanceof gate.GateError && message.test(error.message),
    );
  refused({ status: 1, stdout: '', stderr: 'Traceback (most recent call last):\n' }, /without a JSON report:\n {4}Traceback/);
  refused({ status: 1, stdout: '', stderr: 'check_skill: some other refusal\n' }, /exited 1 without a JSON report/);
  refused({ ...checkSkillRun('skf-x'), status: 2 }, /exited 2 without a JSON report/);
  refused(
    edited(checkSkillRun('skf-x'), (report) => delete report.skills),
    /no skills list in its JSON/,
  );
  refused(
    edited(checkSkillRun('skf-x'), (report) => {
      delete report.target;
      delete report.skills[0].path;
    }),
    /no target in its JSON/,
  );
  for (const list of ['init_findings', 'path_findings', 'script_findings', 'toml_errors', 'customize_findings', 'help_findings']) {
    refused(
      edited(checkSkillRun('skf-x'), (report) => delete report.skills[0][list]),
      new RegExp(`no ${list} list in its JSON`),
    );
  }
  // One finding of a kind the gate has no list for: check_skill counts it, the gate would not show it.
  refused(
    edited(checkSkillRun('skf-x', { path_findings: SCAN_PATHS_REPORT.findings }), (report) => (report.counts.total += 1)),
    /counts 2 findings besides its manifest check, and this gate read 1$/,
  );
  refused(
    edited(checkSkillRun('skf-x'), (report) => delete report.counts),
    /counts NaN findings/,
  );
});

test("check_skill: the record folder's config reads are findings of their own, and its manifest check is apart from the count", () => {
  const failed = { ok: false, roots: ['/w/skills'], output: 'bmod file validation failed (1):\n  skills/x: broken' };
  const run = gate.fromCheckSkill(
    'bmod-skf',
    checkSkillRun('bmod-skf', {}, { config_reads: CONFIG_READS_REPORT, bmod_validation: failed }),
  );
  assert.deepStrictEqual(run.findings, []);
  assert.deepStrictEqual(
    run.readFindings.map((finding) => finding.rule),
    ['unasked', 'unread'],
  );
  assert.deepStrictEqual(run.bmodValidation, failed);
});

test('config_reads: an unasked read belongs to its member, an unread key to the record, an error to the repository', () => {
  const found = gate.fromConfigReads(CONFIG_READS_REPORT);
  assert.deepStrictEqual(
    found.map(({ skill, path: file, rule, text, line }) => ({ skill, path: file, rule, text, line })),
    [
      { skill: 'skf-quick-skill', path: 'SKILL.md', rule: 'unasked', text: 'modules.skf.colour', line: 63 },
      { skill: 'bmod-skf', path: 'bmod.toml', rule: 'unread', text: 'modules.skf.ides', line: undefined },
    ],
  );
  assert.deepStrictEqual(gate.fromConfigReads({ records: CONFIG_READS_REPORT.records, unasked: [], unread: [], errors: [] }), []);
  assert.deepStrictEqual(
    gate
      .fromConfigReads({
        ...CONFIG_READS_REPORT,
        unasked: [],
        unread: [],
        errors: [{ root: 'skills', error: 'no module record parsed at module root' }],
      })
      .map(({ skill, rule, text }) => ({ skill, rule, text })),
    [{ skill: '', rule: 'config-reads-error', text: 'no module record parsed at module root' }],
  );
  for (const list of ['records', 'unasked', 'unread', 'errors']) {
    assert.throws(() => gate.fromConfigReads({ ...CONFIG_READS_REPORT, [list]: undefined }), gate.GateError, list);
  }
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
  const finding = { tool: 'check_skill', skill: 'skf-x', path: 'a,b:c.md', rule: 'missing-file', text: '100% sure\nnext', line: 3 };
  const { annotations } = gate.report(gate.compareFindings([finding], []), 'b.json');
  assert.deepStrictEqual(annotations, ['::error file=skills/skf-x/a%2Cb%3Ac.md,line=3::Toolsmith missing-file: 100%25 sure%0Anext']);
});

// --- the baseline file ---

test('the baseline must name a release and key every entry once', () => {
  const entry = NETWORK('skf-check-urls.py', 'socket');
  const text = (data) => JSON.stringify(data);
  assert.deepStrictEqual(gate.parseBaseline(text({ bmad_version: '7.3.0', findings: [entry] })), {
    bmadVersion: '7.3.0',
    entries: [entry],
  });
  assert.throws(() => gate.parseBaseline('{'), /not JSON/);
  assert.throws(() => gate.parseBaseline(text({ findings: [] })), /no bmad_version/);
  assert.throws(() => gate.parseBaseline(text({ bmad_version: 'v7.3.0', findings: [] })), /no bmad_version/);
  assert.throws(() => gate.parseBaseline(text({ bmad_version: '7.3.0' })), /no findings list/);
  assert.throws(
    () => gate.parseBaseline(text({ bmad_version: '7.3.0', findings: [{ ...entry, text: 3 }] })),
    /findings\[0\] has no string text/,
  );
  assert.throws(() => gate.parseBaseline(text({ bmad_version: '7.3.0', findings: [entry, { ...entry }] })), /findings\[1\] repeats/);
});

// --- where the scripts come from ---

/** A throwaway BMAD layout: `install` (bmad/ beside bmad-toolsmith/) or `checkout` (BMAD-METHOD's skills/<module>/). */
function makeBmad(layout, { coreVersion = '7.3.0', toolsmithVersion = '7.3.0', drop = [] } = {}) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'skf-toolsmith-gate-'));
  tmpRoots.push(root);
  const base = layout === 'install' ? { core: '', toolsmith: '' } : { core: 'skills/core-tools', toolsmith: 'skills/toolsmith' };
  const files = {
    [`${base.core}/bmod-core-tools/bmod.toml`]: `[bmod]\ncode = "core-tools"\nversion = "${coreVersion}"\n\n[bmod.config_defaults]\nversion = "0"\n`,
    [`${base.toolsmith}/bmod-toolsmith/bmod.toml`]: `# record\n[bmod]\ncode = "toolsmith"\nversion = "${toolsmithVersion}"\n`,
    [`${base.core}/bmad/scripts/validate_manifests.py`]: '',
    ...Object.fromEntries(['check_skill.py', 'frontmatter.py'].map((name) => [`${base.toolsmith}/bmad-toolsmith/scripts/${name}`, ''])),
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
  assert.deepStrictEqual(gate.resolveBmad(install, '7.3.0'), {
    validate_manifests: path.join(install, 'bmad', 'scripts', 'validate_manifests.py'),
    check_skill: path.join(install, 'bmad-toolsmith', 'scripts', 'check_skill.py'),
    validator_root: install,
  });
  const checkout = makeBmad('checkout');
  const scripts = gate.resolveBmad(checkout, '7.3.0');
  assert.strictEqual(scripts.validate_manifests, path.join(checkout, 'skills', 'core-tools', 'bmad', 'scripts', 'validate_manifests.py'));
  assert.strictEqual(scripts.check_skill, path.join(checkout, 'skills', 'toolsmith', 'bmad-toolsmith', 'scripts', 'check_skill.py'));
  // check_skill finds validate_manifests.py under --root as bmad/ or core-tools/bmad/.
  assert.strictEqual(scripts.validator_root, path.join(checkout, 'skills', 'core-tools'));
});

test('another release, a record with no version, or a missing script is refused with the way to fetch the pinned one', () => {
  const hint = /git clone --depth 1 --branch v7\.3\.0 https:\/\/github\.com\/bmad-code-org\/BMAD-METHOD/;
  const older = makeBmad('install', { toolsmithVersion: '7.2.1' });
  assert.throws(
    () => gate.resolveBmad(older, '7.3.0'),
    (error) => {
      assert.ok(error instanceof gate.GateError);
      assert.match(error.message, /bmod-toolsmith is at 7\.2\.1, and this gate is pinned at 7\.3\.0/);
      assert.match(error.message, hint);
      return true;
    },
  );
  const noRecord = makeBmad('checkout', { drop: ['bmod-core-tools/bmod.toml'] });
  assert.throws(() => gate.resolveBmad(noRecord, '7.3.0'), /no bmod-core-tools\/bmod\.toml version beside it/);
  const noScript = makeBmad('checkout', { drop: ['check_skill.py'] });
  assert.throws(() => gate.resolveBmad(noScript, '7.3.0'), /check_skill\.py is missing/);
  const empty = makeBmad('install', { drop: ['.py', '.toml'] });
  assert.throws(() => gate.resolveBmad(empty, '7.3.0'), /no bmad skill under/);
});

test('recordVersion reads the [bmod] table only', () => {
  const root = makeBmad('install', { coreVersion: '7.3.0' });
  assert.strictEqual(gate.recordVersion(path.join(root, 'bmod-core-tools', 'bmod.toml')), '7.3.0');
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
  fs.writeFileSync(baseline, JSON.stringify({ bmad_version: '7.3.0', findings: [] }));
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

// --- the whole run, with a runner in uv's place ---

const SCRIPTS = { validate_manifests: '/b/validate_manifests.py', check_skill: '/b/check_skill.py', validator_root: '/b/skills' };
const NO_READS = { ...CONFIG_READS_REPORT, unasked: [], unread: [] };
const VALID = { status: 0, stdout: 'bmod files valid: 1 skills\n', stderr: '' };

/**
 * collectFindings over a repository with these skill folders, whose runs `answers` gives by skill (`''` for the manifest
 * check), and these links in skills/, by name: the path each leads to.
 */
function collect(skills, answers, links = {}) {
  const work = fs.mkdtempSync(path.join(os.tmpdir(), 'skf-toolsmith-gate-'));
  tmpRoots.push(work);
  for (const skill of [...skills, '.hidden', '__pycache__']) fs.mkdirSync(path.join(work, 'skills', skill), { recursive: true });
  // A junction is the folder link Windows lets any user make; elsewhere the type is ignored.
  for (const [name, to] of Object.entries(links)) fs.symlinkSync(path.join(work, to), path.join(work, 'skills', name), 'junction');
  fs.writeFileSync(path.join(work, 'skills', 'module.yaml'), 'code: skf\n');
  const calls = [];
  const result = gate.collectFindings(work, SCRIPTS, (root, script, args) => {
    assert.strictEqual(root, work);
    calls.push([script, ...args]);
    return answers[script === SCRIPTS.check_skill ? args[0].replace('skills/', '') : ''];
  });
  return { ...result, calls };
}

test('the gate checks the manifests once and each skill folder in a run of its own, never skills/ or the repository', () => {
  const { findings, summary, calls } = collect(['skf-b', 'bmod-skf'], {
    '': VALID,
    'bmod-skf': checkSkillRun('bmod-skf', { script_findings: SCAN_SCRIPTS_REPORT.findings }, { config_reads: CONFIG_READS_REPORT }),
    'skf-b': checkSkillRun('skf-b', {
      path_findings: SCAN_PATHS_REPORT.findings,
      help_findings: [{ rule: 'help-frontmatter-keys', location: 'help/x.md:1', detail: 'missing title' }],
    }),
  });
  const options = ['--project-root', '.', '--root', SCRIPTS.validator_root, '--outside-bmad'];
  assert.deepStrictEqual(calls, [
    [SCRIPTS.validate_manifests, '--project-root', '.'],
    [SCRIPTS.check_skill, 'skills/bmod-skf', ...options],
    [SCRIPTS.check_skill, 'skills/skf-b', ...options],
  ]);
  assert.deepStrictEqual(
    findings.map((finding) => finding.rule),
    ['network-call', 'network-call', 'retired-skill', 'unasked', 'unread'],
  );
  assert.deepStrictEqual(summary, [
    'validate_manifests: 0 findings',
    'check_skill: 2 skills, 3 findings, 1 advisory',
    'config_reads: 2 findings',
  ]);
});

test('no module record to check the config reads against is a finding, not a check left out', () => {
  const { findings, summary } = collect(['skf-b'], { '': VALID, 'skf-b': checkSkillRun('skf-b') });
  assert.deepStrictEqual(
    findings.map(({ skill, path: file, rule }) => [skill, file, rule]),
    [['', '', 'config-reads-missing']],
  );
  assert.strictEqual(summary.at(-1), 'config_reads: 1 finding');
  const clean = collect(['bmod-skf'], { '': VALID, 'bmod-skf': checkSkillRun('bmod-skf', {}, { config_reads: NO_READS }) });
  assert.deepStrictEqual(clean.findings, []);
});

test('the config reads of every run that has some are findings, not only the last one, nor only those of a bmod- folder', () => {
  const reads = (skill, key) => ({
    ...NO_READS,
    unasked: [{ skill, file: `${skill}/SKILL.md`, line: 3, key }],
  });
  const { findings, summary } = collect(['bmod-skf', 'skf-solo'], {
    '': VALID,
    'bmod-skf': checkSkillRun('bmod-skf', {}, { config_reads: reads('skf-forger', 'modules.skf.colour') }),
    'skf-solo': checkSkillRun('skf-solo', {}, { config_reads: reads('skf-solo', 'modules.solo.size') }),
  });
  assert.deepStrictEqual(
    findings.map(({ skill, rule, text }) => [skill, rule, text]),
    [
      ['skf-forger', 'unasked', 'modules.skf.colour'],
      ['skf-solo', 'unasked', 'modules.solo.size'],
    ],
  );
  assert.strictEqual(summary.at(-1), 'config_reads: 2 findings');
});

test('a link in skills/ is a finding, wherever it leads, and check_skill is not run on it', () => {
  const answers = { '': VALID, 'bmod-skf': checkSkillRun('bmod-skf', {}, { config_reads: NO_READS }) };
  for (const to of ['skills/bmod-skf', 'elsewhere']) {
    const { findings, summary, calls } = collect(['bmod-skf'], answers, { 'skf-linked': to, '.linked': 'skills/bmod-skf' });
    assert.deepStrictEqual(
      calls.map((call) => call[1]),
      ['--project-root', 'skills/bmod-skf'],
      to,
    );
    assert.strictEqual(summary[1], 'check_skill: 1 skill, 1 finding, 0 advisories');
    const { lines, annotations } = gate.report(gate.compareFindings(findings, []), 'b.json');
    assert.deepStrictEqual(lines.slice(0, 2), [
      'toolsmith-gate: 1 finding not in b.json:',
      '  skills/skf-linked [toolsmith-gate skill-folder-link] a link, which check_skill cannot check in its place (fix: put the folder itself in skills/)',
    ]);
    assert.match(annotations[0], /^::error file=skills\/skf-linked::Toolsmith skill-folder-link: /);
  }
});

test("check_skill's manifest check: its failure stops the gate when validate_manifests passes, and adds nothing when that fails too", () => {
  const failed = { ok: false, roots: [], output: 'No bmad validator found.\nPass --root.' };
  const record = checkSkillRun('bmod-skf', {}, { config_reads: NO_READS, bmod_validation: failed });
  const both = collect(['bmod-skf'], { '': { status: 1, stdout: '', stderr: VALIDATE_MANIFESTS_STDERR }, 'bmod-skf': record });
  assert.ok(both.findings.length > 0);
  assert.ok(both.findings.every((finding) => finding.tool === 'validate_manifests'));
  assert.strictEqual(both.summary[0], `validate_manifests: ${both.findings.length} findings`);
  assert.throws(
    () => collect(['bmod-skf'], { '': VALID, 'bmod-skf': record }),
    (error) =>
      error instanceof gate.GateError &&
      error.message.endsWith(
        'check_skill bmod-skf: its manifest check failed where validate_manifests passed:\n    No bmad validator found.\n    Pass --root.',
      ),
  );
  assert.throws(
    () => collect(['bmod-skf'], { '': { status: 2, stdout: 'usage', stderr: '' } }),
    /validate_manifests exited 2 .*:\n {4}usage/,
  );
});

// --- the committed baseline and the CI steps ---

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

const WORKFLOW = fs.readFileSync(path.join(REPO, '.github', 'workflows', 'quality.yaml'), 'utf8');
const STEPS = yaml.parse(WORKFLOW).jobs.python.steps;
/** The oldest BMAD release the module record requires. */
const MINIMUM = /^required_skills = .*\{ skill = "bmad", version = "(\d+\.\d+\.\d+)"/m.exec(
  fs.readFileSync(path.join(REPO, 'skills', 'bmod-skf', 'bmod.toml'), 'utf8'),
)?.[1];
const CHECKOUTS = STEPS.filter((step) => step.with?.repository === 'bmad-code-org/BMAD-METHOD');
/**
 * The commit of each BMAD-METHOD release tag the job checks out, as
 * `git ls-remote https://github.com/bmad-code-org/BMAD-METHOD 'v<version>^{}'` prints it: a pin's own comment names the
 * release it is meant to be, not the one it is.
 */
const RELEASE_COMMITS = {
  '7.2.1': '5b9138e610fb5f9d16e302b4be3f5f031f440864',
  '7.3.0': '8ab4695d53138a554fb473030fd11cfb47c6dafc',
};

/** The BMAD-METHOD checkout the step running `command` reads, its commit and version comment checked, and that step. */
function checkoutFor(command, version) {
  const step = STEPS.find((item) => command.test(item.run ?? ''));
  assert.ok(step, `the python job runs no ${command}`);
  const checkout = CHECKOUTS.find((item) => item.with.path === command.exec(step.run)[1]);
  assert.ok(checkout, `no BMAD-METHOD checkout at the path ${command} reads`);
  assert.ok(RELEASE_COMMITS[version], `RELEASE_COMMITS holds no commit for v${version}: add the one its tag points at`);
  assert.strictEqual(checkout.with.ref, RELEASE_COMMITS[version], `${checkout.with.path} is not at the commit of v${version}`);
  assert.ok(WORKFLOW.includes(`ref: ${checkout.with.ref} # v${version}\n`), `${checkout.with.path} is not pinned at v${version}`);
  assert.strictEqual(checkout.with['sparse-checkout-cone-mode'], false, 'file patterns need cone mode off');
  return { step, checkout, sparse: checkout.with['sparse-checkout'].split('\n').filter(Boolean) };
}

const GATE_RUN = /^npm run toolsmith:gate -- --bmad-root (\S+)$/;
const MINIMUM_RUN = /^uv run ([^/\s]+)\/skills\/core-tools\/bmad\/scripts\/validate_manifests\.py --project-root \.$/;

test("quality.yaml's python job checks out BMAD-METHOD at the baseline's release and runs the gate on it", () => {
  const { sparse } = checkoutFor(GATE_RUN, BASELINE.bmadVersion);
  for (const pattern of [
    '/skills/core-tools/bmad/scripts/',
    '/skills/core-tools/bmod-core-tools/bmod.toml',
    '/skills/toolsmith/bmad-toolsmith/scripts/',
    // Without these templates check_skill skips its memory-agent script checks, with no word of it.
    '/skills/toolsmith/bmad-toolsmith/shapes/memory-agent/assets/',
    '/skills/toolsmith/bmod-toolsmith/bmod.toml',
    '/skills/*/*/retired.toml',
  ]) {
    assert.ok(sparse.includes(pattern), `the sparse checkout leaves out ${pattern}`);
  }
  assert.ok(
    STEPS.some((step) => step.run === 'npm run test:toolsmith-gate'),
    'the python job does not run these tests',
  );
});

test("quality.yaml's python job also checks the manifests with the oldest BMAD release the module record requires", () => {
  assert.ok(MINIMUM, 'the record requires no version of the bmad skill');
  const { step, checkout, sparse } = checkoutFor(MINIMUM_RUN, MINIMUM);
  assert.deepStrictEqual(sparse, ['/skills/core-tools/bmad/scripts/']);
  assert.notStrictEqual(checkout.with.path, checkoutFor(GATE_RUN, BASELINE.bmadVersion).checkout.with.path);
  assert.strictEqual(step.if, '${{ !cancelled() }}', 'an earlier failure skips the check');
  assert.strictEqual(step['continue-on-error'], undefined, 'a failed check does not fail the job');
});

test('a failed BMAD-METHOD checkout is tried once more with the same pin, and a second failure fails the job', () => {
  const pause = STEPS.findIndex((step) => /^sleep \d+$/.test(step.run ?? ''));
  const failures = [];
  for (const [command, version] of [
    [GATE_RUN, BASELINE.bmadVersion],
    [MINIMUM_RUN, MINIMUM],
  ]) {
    const { step, checkout } = checkoutFor(command, version);
    const [first, again, ...more] = CHECKOUTS.filter((item) => item.with.path === checkout.with.path);
    assert.ok(first && again, `the checkout at ${checkout.with.path} has no second try`);
    assert.deepStrictEqual(more, [], `more than two checkouts at ${checkout.with.path}`);
    assert.strictEqual(again.uses, first.uses);
    assert.deepStrictEqual(again.with, first.with, 'the second try checks out something else');
    assert.strictEqual(first.if, '${{ !cancelled() }}');
    assert.strictEqual(first['continue-on-error'], true, 'a failed first try fails the job');
    const failed = `steps.${first.id}.outcome == 'failure'`;
    failures.push(failed);
    assert.strictEqual(again.if, `\${{ !cancelled() && ${failed} }}`, 'the second try does not run on, and only on, a failed first one');
    assert.strictEqual(again['continue-on-error'], undefined, 'a failed second try does not fail the job');
    const order = [STEPS.indexOf(first), pause, STEPS.indexOf(again), STEPS.indexOf(step)];
    assert.deepStrictEqual(
      order,
      [...order].sort((a, b) => a - b),
      'the steps are out of order',
    );
  }
  assert.strictEqual(CHECKOUTS.length, 4, 'a BMAD-METHOD checkout no step here reads');
  assert.strictEqual(
    STEPS[pause].if,
    `\${{ !cancelled() && (${failures.join(' || ')}) }}`,
    'the pause does not follow either failed first try',
  );
});

test("CONTRIBUTING.md installs BMAD for maintainers at the baseline's release, so the gate it shows accepts that install", () => {
  const text = fs.readFileSync(path.join(REPO, 'CONTRIBUTING.md'), 'utf8');
  const start = text.indexOf('**BMAD for maintainer workflows (optional).**');
  const [, block] = /```bash\n([\s\S]*?)```/.exec(text.slice(start));
  assert.deepStrictEqual(
    block.trim().split('\n'),
    ['core-tools', 'method', 'toolsmith'].map(
      (name) =>
        `npx skills@~1.13.1 add "bmad-code-org/BMAD-METHOD/skills/${name}#v${BASELINE.bmadVersion}" --skill "*" -a claude-code --copy`,
    ),
  );
  assert.ok(text.includes(`(\`bmad_version\`, ${BASELINE.bmadVersion})`), 'the gate section names another release');
  assert.ok(text.includes(`(${MINIMUM}, \`required_skills\` in \`skills/bmod-skf/bmod.toml\`)`), 'the gate section names another minimum');
});

// --- the whole-table read check_skill's config-read check counts SKF's config keys through ---

// check_skill.py's CONFIG_READ_RE: `--key modules.<code>` with no key after it reads every key of that code.
const WHOLE_TABLE_READ = /(?<![\w-])(?:--key|-k)[\s=,"']+modules\.skf(?![\w.-])/;
const SCANNED = new Set(['.md', '.toml', '.yaml', '.yml', '.py']);
const SKIPPED = new Set(['.git', '__pycache__', 'node_modules', '.venv', 'venv', '.pytest_cache', 'tests', '.eval-results']);

test("a member skill names the whole-table read `--key modules.skf`, the one read check_skill counts SKF's 7 keys through", () => {
  // check_skill's config-read check skips the record folder (bmod-skf/), where skf-preflight.py reads the config, so a member's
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
