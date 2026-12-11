/**
 * Tests for SKILL-06 in tools/validate-skills.js
 *
 * `npm run validate:skills` runs the validator with --strict in CI, which
 * fails on HIGH findings only. SKILL-06 is the SKILL.md description rule
 * docs/_internal/STABILITY.md states:
 *
 * - a "Use when" or "Use if" clause, anywhere in the description and in any
 *   letter case (HIGH, so a missing clause fails CI, #573);
 * - every trigger the clause quotes names its object: a bare verb such as
 *   "drop" or "set up" fires the skill on unrelated requests (HIGH, #600);
 * - at most 1024 characters (MEDIUM, a warning).
 *
 * The rule is called on throwaway skill folders, and the CLI is run on them
 * and on the repository's own skills.
 *
 * The SKF 13 layout (test/fixtures/v13-layout/): skills are found under
 * skills/ (and under src/ only in an SKF 12 tree, so a gitignored skills/
 * beside src/ is not read); the record skills/bmod-skf/, marked by the
 * [bmod] table of its bmod.toml, is named bmod-<code> instead of matching
 * the workflow name pattern, needs no "Use when" clause, and skips the rules
 * for a workflow's files (its scripts/ holds the shared files); a member
 * skill keeps every rule.
 */

const assert = require('node:assert');
const { spawnSync } = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

const TOOL = path.join(__dirname, '..', 'tools', 'validate-skills.js');
const { validateSkill, discoverSkillDirs, bareVerbTriggers, recordOf } = require(TOOL);

const SKILLS = path.join(__dirname, '..', 'skills');
const V13_FIXTURE = path.join(__dirname, 'fixtures', 'v13-layout');
const RECORD_DIR = path.join('skills', 'bmod-skf');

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

/** A skill folder named skf-demo whose SKILL.md carries `description`. */
function makeSkill(description) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'vskills-'));
  tmpRoots.push(root);
  const dir = path.join(root, 'skf-demo');
  fs.mkdirSync(dir);
  fs.writeFileSync(path.join(dir, 'SKILL.md'), `---\nname: skf-demo\ndescription: ${description}\n---\n\n# Demo\n\nBody.\n`);
  return dir;
}

function skill06(description) {
  return validateSkill(makeSkill(description)).filter((f) => f.rule === 'SKILL-06');
}

function run(dir) {
  const result = spawnSync(process.execPath, [TOOL, '--strict', dir], { encoding: 'utf8' });
  return { status: result.status, out: result.stdout + result.stderr };
}

// --- The wave-2 rule: a "Use when" or "Use if" clause within 1024 characters ---

test('a "Use when" or "Use if" clause anywhere, in any letter case, passes', () => {
  for (const description of [
    'Drops a skill. Use when the user requests to "drop a skill".',
    'use if the user asks to "rename a skill". Renames a skill.',
    'Compiles a skill. USE WHEN the user wants to "compile a skill".',
    'Tests a skill.\nUse  when the user asks to "test a skill".',
  ]) {
    assert.deepStrictEqual(skill06(description), [], description);
  }
});

test('a description with no clause is a HIGH finding', () => {
  const findings = skill06('Drops a skill when the user asks to "drop a skill".');
  assert.strictEqual(findings.length, 1, JSON.stringify(findings));
  assert.strictEqual(findings[0].severity, 'HIGH');
  assert.match(findings[0].detail, /no "Use when" or "Use if" trigger clause/);
});

test('"Use whenever" and "user if" are not the clause', () => {
  for (const description of ['Use whenever you like to "drop a skill".', 'The user if asked may "drop a skill".']) {
    assert.deepStrictEqual(
      skill06(description).map((f) => f.severity),
      ['HIGH'],
      description,
    );
  }
});

test('1024 characters pass and 1025 are a MEDIUM finding', () => {
  const head = 'Use when the user requests to "drop a skill". ';
  const at = head + 'x'.repeat(1024 - head.length);
  assert.strictEqual(at.length, 1024);
  assert.deepStrictEqual(skill06(at), []);
  const over = skill06(at + 'x');
  assert.deepStrictEqual(
    over.map((f) => [f.severity, f.detail]),
    [['MEDIUM', 'description is 1025 characters (max 1024).']],
  );
});

// --- The bare-verb rule ---

test('a one-word or verb-and-particle trigger is a HIGH finding', () => {
  for (const [description, trigger] of [
    ['Drops a skill. Use when the user requests to "drop" or "remove a skill".', 'drop'],
    ['Sets up the forge. Use when the user requests to "set up" or "initialize the forge".', 'set up'],
    ['Exports a skill. Use when the user requests to "export a skill" or "export."', 'export.'],
    ['Cleans a skill. Use if the user asks to “clean up”.', 'clean up'],
    ["Drops a skill. Use when the user says 'drop' or 'remove a skill'.", 'drop'],
    ['Drops a skill. Use when the user says ‘drop’ or ‘remove a skill’.', 'drop'],
  ]) {
    const findings = skill06(description);
    assert.deepStrictEqual(
      findings.map((f) => f.severity),
      ['HIGH'],
      description,
    );
    assert.strictEqual(
      findings[0].detail,
      `description quotes "${trigger}", a one-word or verb-plus-particle trigger that names no object.`,
    );
  }
});

test('a trigger that names its object passes', () => {
  for (const description of [
    'Use when the user requests to "set up the forge" or "initialize the forge".',
    'Use when the user requests a "quick skill" or "skill from URL" or "skill from package."',
    'Use when the user asks to "talk to Ferris" or requests the "Skill Forge agent."',
    'Use when the user requests to "verify a tech stack" or "verify stack."',
  ]) {
    assert.deepStrictEqual(skill06(description), [], description);
  }
});

test('an apostrophe or an inch mark is not a quote', () => {
  assert.deepStrictEqual(bareVerbTriggers("Use when the user's team asks to 'drop a skill'."), []);
  assert.deepStrictEqual(bareVerbTriggers("Use when it's time to 'drop' a skill."), ['drop']);
  assert.deepStrictEqual(bareVerbTriggers('Use when a 12" screen shows "drop" or "drop a skill".'), ['drop']);
});

test('a quote ahead of the clause is not a trigger', () => {
  assert.deepStrictEqual(bareVerbTriggers('The "drop" command. Use when the user requests to "drop a skill".'), []);
  assert.deepStrictEqual(bareVerbTriggers('A "drop" without any clause.'), []);
  assert.deepStrictEqual(bareVerbTriggers('Use when asked to "drop" or "purge".'), ['drop', 'purge']);
});

// --- The CLI and the repository's skills ---

test('--strict fails on a bare-verb trigger and passes on a named object', () => {
  const bare = run(makeSkill('Drops a skill. Use when the user requests to "drop".'));
  assert.strictEqual(bare.status, 1, bare.out);
  assert.match(bare.out, /\[HIGH\] SKILL-06/);
  const named = run(makeSkill('Drops a skill. Use when the user requests to "drop a skill".'));
  assert.strictEqual(named.status, 0, named.out);
});

test('--strict fails on a missing clause', () => {
  const { status, out } = run(makeSkill('Drops a skill on request.'));
  assert.strictEqual(status, 1, out);
  assert.match(out, /no "Use when" or "Use if" trigger clause/);
});

test('every skill under skills/ passes SKILL-06', () => {
  const dirs = discoverSkillDirs([SKILLS]);
  assert.ok(dirs.length >= 16, `${dirs.length} skills found`);
  for (const dir of dirs) {
    const findings = validateSkill(dir).filter((f) => f.rule === 'SKILL-06');
    assert.deepStrictEqual(findings, [], path.relative(SKILLS, dir));
  }
});

// --- The SKF 13 layout: the record and the skills/ folder ---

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

/** A copy of a tree (the v13 fixture by default) with `edits` written over it; null deletes a file. */
function treeCopy(edits = {}, from = V13_FIXTURE) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'vskills-v13-'));
  tmpRoots.push(root);
  if (from) copyTree(from, root);
  for (const [rel, body] of Object.entries(edits)) {
    const full = path.join(root, rel);
    if (body === null) {
      fs.rmSync(full, { force: true });
      continue;
    }
    fs.mkdirSync(path.dirname(full), { recursive: true });
    fs.writeFileSync(full, body);
  }
  return root;
}

function runRoot(root, extra = ['--strict']) {
  const result = spawnSync(process.execPath, [TOOL, '--root', root, ...extra], { encoding: 'utf8' });
  return { status: result.status, out: result.stdout + result.stderr };
}

function recordSkill(name, description = 'Required bmod metadata. Never invoke this skill.') {
  return `---\nname: ${name}\ndescription: ${description}\n---\nThis folder is a module record, not something to run.\n`;
}

const rulesOf = (findings) => findings.map((f) => `${f.rule} ${f.severity}`);

test('--root on a v13 tree: the record and the member skills under skills/ are found, and they pass', () => {
  const { status, out } = runRoot(V13_FIXTURE);
  assert.strictEqual(status, 0, out);
  assert.ok(out.includes(`Validating skills in: ${path.join(V13_FIXTURE, 'skills')}\n`), out);
  assert.match(out, /Skills scanned: 3\n/);
  assert.match(out, /All skills passed validation!/);
  assert.deepStrictEqual(
    discoverSkillDirs([path.join(V13_FIXTURE, 'skills')]).map((dir) => path.basename(dir)),
    ['bmod-skf', 'skf-forger', 'skf-init-forge'],
  );
});

test('--root on a v12 tree reads src/, not a skills/ folder beside it (compiled output there is no module skill)', () => {
  const root = treeCopy(
    {
      'src/module.yaml': 'code: skf\n',
      'src/skf-demo/SKILL.md': '---\nname: skf-demo\ndescription: Demo. Use when the user asks to "run the demo".\n---\n\n# Demo\n',
      'skills/compiled-skill/SKILL.md': '---\nname: compiled-skill\ndescription: no clause\n---\n\n# Output\n',
    },
    null,
  );
  const { status, out } = runRoot(root);
  assert.strictEqual(status, 0, out);
  assert.ok(out.includes(`Validating skills in: ${path.join(root, 'src')}\n`), out);
  assert.match(out, /Skills scanned: 1\n/);
});

test('recordOf: a bmod.toml with a [bmod] table makes a record; a member bmod.toml, none or one that is not TOML does not', () => {
  assert.deepStrictEqual(recordOf(path.join(V13_FIXTURE, RECORD_DIR)), { code: 'skf' });
  assert.strictEqual(recordOf(path.join(V13_FIXTURE, 'skills', 'skf-init-forge')), null);
  const root = treeCopy({ 'skills/bmod-skf/bmod.toml': '[bmod\ncode = "skf"\n' });
  assert.strictEqual(recordOf(path.join(root, RECORD_DIR)), null);
  assert.strictEqual(recordOf(path.join(treeCopy({ 'skills/bmod-skf/bmod.toml': null }), RECORD_DIR)), null);
  assert.deepStrictEqual(recordOf(path.join(treeCopy({ 'skills/bmod-skf/bmod.toml': '[bmod]\n' }), RECORD_DIR)), { code: null });
});

test("the record is exempt from the workflow name pattern, the trigger clause and the rules for a workflow's files", () => {
  const record = path.join(V13_FIXTURE, RECORD_DIR);
  assert.match(fs.readFileSync(path.join(record, 'scripts', 'shared', 'health-check.md'), 'utf8'), /^name: 'health-check'$/m);
  assert.deepStrictEqual(validateSkill(record), []);
  // The same folder with no bmod.toml is read as a workflow skill, and fails each of those rules.
  const plain = rulesOf(validateSkill(path.join(treeCopy({ 'skills/bmod-skf/bmod.toml': null }), RECORD_DIR)));
  for (const rule of ['SKILL-04 HIGH', 'SKILL-06 HIGH', 'WF-01 HIGH', 'WF-02 HIGH'])
    assert.ok(plain.includes(rule), `${rule}: ${plain.join(', ')}`);
});

test('a record is named bmod-<code>: another name is a HIGH finding, and with no code any bmod-<name> passes', () => {
  const other = treeCopy({ 'skills/bmod-skf/SKILL.md': recordSkill('bmod-other') });
  const findings = validateSkill(path.join(other, RECORD_DIR));
  assert.deepStrictEqual(rulesOf(findings), ['SKILL-04 HIGH', 'SKILL-05 HIGH']);
  assert.strictEqual(findings[0].detail, 'name "bmod-other" is not "bmod-skf", the record name its bmod.toml code "skf" gives.');
  const { status, out } = runRoot(other);
  assert.strictEqual(status, 1, out);
  assert.match(out, /\[HIGH\] SKILL-04/);
  const noCode = path.join(treeCopy({ 'skills/bmod-skf/bmod.toml': '[bmod]\nversion = "1.0.0"\n' }), RECORD_DIR);
  assert.deepStrictEqual(validateSkill(noCode), []);
  const notBmod = treeCopy({ 'skills/bmod-skf/bmod.toml': '[bmod]\n', 'skills/bmod-skf/SKILL.md': recordSkill('skf-record') });
  const shape = validateSkill(path.join(notBmod, RECORD_DIR));
  assert.deepStrictEqual(rulesOf(shape), ['SKILL-04 HIGH', 'SKILL-05 HIGH']);
  assert.match(shape[0].detail, /does not match pattern: \/\^bmod-/);
});

test('a record description: only its length is checked, a MEDIUM finding over 1024 characters', () => {
  const long = treeCopy({ 'skills/bmod-skf/SKILL.md': recordSkill('bmod-skf', 'x'.repeat(1025)) });
  assert.deepStrictEqual(rulesOf(validateSkill(path.join(long, RECORD_DIR))), ['SKILL-06 MEDIUM']);
  assert.strictEqual(runRoot(long).status, 0);
});

test('a member skill under skills/ keeps every rule: a description with no clause fails --strict', () => {
  const member = path.join('skills', 'skf-init-forge', 'SKILL.md');
  const text = fs.readFileSync(path.join(V13_FIXTURE, member), 'utf8').replace(/ Use when [^\n]*/, '');
  const { status, out } = runRoot(treeCopy({ [member]: text }));
  assert.strictEqual(status, 1, out);
  assert.match(out, /skills[\\/]skf-init-forge\n {2}\[HIGH\] SKILL-06/);
});

test('--root without an existing directory exits 2', () => {
  const { status, out } = runRoot(path.join(os.tmpdir(), 'vskills-does-not-exist-zz'));
  assert.strictEqual(status, 2, out);
  assert.match(out, /--root needs an existing directory/);
});

for (const root of tmpRoots) fs.rmSync(root, { recursive: true, force: true });

console.log(`\n${passed} passed, ${failed} failed`);
if (failed > 0) process.exit(1);
