/**
 * Tests for tools/validate-docs-drift.js
 *
 * `npm run test:file-refs-tool` runs this file, in CI too. CI has no clone of
 * oh-my-skills, so these tests drive that part of the check against throwaway
 * git repositories: the anchors are compared, field by field, with the clone's
 * origin/main, whatever it has checked out or calls origin/main itself, and a
 * folder with no origin/main is an error, never a pass. The tool itself then
 * runs against a clone that holds what this repository's docs/_data/pinned.yaml
 * says, and one that does not. That run reads this repository's own version
 * files and docs, so CI does check those: a doc that cites another version of a
 * pinned library fails here.
 */

const assert = require('node:assert');
const { execFileSync, spawnSync } = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const yaml = require('js-yaml');

const ROOT = path.join(__dirname, '..');
const TOOL = path.join(ROOT, 'tools', 'validate-docs-drift.js');
const { checkCanonicalFiles } = require(TOOL);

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

function tmpDir() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'docs-drift-'));
  tmpRoots.push(dir);
  return dir;
}

function git(cwd, args) {
  const env = Object.fromEntries(Object.entries(process.env).filter(([name]) => !name.startsWith('GIT_')));
  const identity = ['-c', 'user.name=Test', '-c', 'user.email=test@example.com', '-c', 'commit.gpgsign=false', '-c', 'core.hooksPath='];
  return execFileSync('git', [...identity, ...args], { cwd, env, encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] });
}

const SPEC = { version: '1.2.0', source_commit: 'abcdef12', confidence_tier: 'Forge', source_authority: 'community' };
const ANCHORS = { skills: { 'oms-demo': SPEC } };

/** Commit the metadata.json of each of `skills` in `repo`, what the anchors say of it with `changes`. */
function commitSkills(repo, changes = {}, skills = ANCHORS.skills) {
  for (const [name, spec] of Object.entries(skills)) {
    const dir = path.join(repo, 'skills', name, spec.version, name);
    fs.mkdirSync(dir, { recursive: true });
    const { version, source_commit, confidence_tier, source_authority } = spec;
    const metadata = { version, source_commit, confidence_tier, source_authority, ...changes };
    fs.writeFileSync(path.join(dir, 'metadata.json'), changes.text || JSON.stringify(metadata));
  }
  git(repo, ['add', '-A']);
  git(repo, ['commit', '-q', '-m', 'skills']);
}

/** An oh-my-skills repository whose main holds `skills` with `changes`, and a clone of it. */
function makeClone(changes, skills) {
  const root = tmpDir();
  const origin = path.join(root, 'origin');
  fs.mkdirSync(origin);
  git(origin, ['init', '-q', '-b', 'main']);
  commitSkills(origin, changes, skills);
  const clone = path.join(root, 'clone');
  git(root, ['clone', '-q', origin, clone]);
  return clone;
}

test('the anchors are read from origin/main, whatever the clone has checked out', () => {
  const clone = makeClone();
  assert.deepStrictEqual(checkCanonicalFiles(ANCHORS, clone), []);
  git(clone, ['checkout', '-q', '-b', 'forge']);
  git(clone, ['rm', '-rq', 'skills']);
  git(clone, ['commit', '-q', '-m', 'rebuild']);
  assert.deepStrictEqual(checkCanonicalFiles(ANCHORS, clone), [], 'another branch is checked out');
});

test('a skill that only the checked-out branch holds, or holds right, is drift', () => {
  const clone = makeClone({ confidence_tier: 'Quick' });
  git(clone, ['checkout', '-q', '-b', 'forge']);
  commitSkills(clone);
  const tier = checkCanonicalFiles(ANCHORS, clone);
  assert.strictEqual(tier.length, 1);
  assert.match(tier[0], /^TIER_DRIFT: oms-demo .* anchors say Forge, metadata\.json says Quick$/);
  const missing = checkCanonicalFiles({ skills: { 'oms-other': SPEC } }, clone);
  assert.strictEqual(missing.length, 1);
  assert.match(
    missing[0],
    /^MISSING: oms-other@1\.2\.0: expected skills\/oms-other\/1\.2\.0\/oms-other\/metadata\.json on origin\/main \([0-9a-f]{12}\)$/,
  );
});

test('each field of the anchor is compared with metadata.json', () => {
  const cases = [
    [{ version: '1.1.0' }, /^VERSION_DRIFT: oms-demo .* anchors say 1\.2\.0, metadata\.json says 1\.1\.0$/],
    [{ source_commit: '1234567890ab' }, /^COMMIT_DRIFT: oms-demo .* anchors say abcdef12, metadata\.json says 1234567890ab$/],
    [{ source_commit: null }, /^COMMIT_DRIFT: oms-demo /],
    [{ confidence_tier: 'Quick' }, /^TIER_DRIFT: oms-demo .* anchors say Forge, metadata\.json says Quick$/],
    [{ source_authority: 'official' }, /^AUTHORITY_DRIFT: oms-demo .* anchors say community, metadata\.json says official$/],
    [{ text: '{"version":' }, /^UNPARSEABLE: skills\/oms-demo\/1\.2\.0\/oms-demo\/metadata\.json /],
  ];
  for (const [changes, expected] of cases) {
    const errors = checkCanonicalFiles(ANCHORS, makeClone(changes));
    assert.strictEqual(errors.length, 1, `${JSON.stringify(changes)}: ${errors.join('; ')}`);
    assert.match(errors[0], expected);
  }
  // A commit agrees with a longer or shorter spelling of itself, in either case.
  for (const commit of ['ABCDEF1234567890', 'abcdef1']) {
    assert.deepStrictEqual(checkCanonicalFiles(ANCHORS, makeClone({ source_commit: commit })), [], commit);
  }
});

test('a local branch called origin/main is not read for the remote one', () => {
  const clone = makeClone({ confidence_tier: 'Quick' });
  git(clone, ['checkout', '-q', '-b', 'origin/main']);
  commitSkills(clone);
  const errors = checkCanonicalFiles(ANCHORS, clone);
  assert.strictEqual(errors.length, 1, errors.join('; '));
  assert.match(errors[0], /^TIER_DRIFT: oms-demo /);
});

test("a git hook's GIT_DIR does not redirect the read", () => {
  const clone = makeClone();
  const other = makeClone({ version: '9.9.9' });
  const before = process.env.GIT_DIR;
  process.env.GIT_DIR = path.join(other, '.git');
  try {
    assert.deepStrictEqual(checkCanonicalFiles(ANCHORS, clone), []);
  } finally {
    if (before === undefined) delete process.env.GIT_DIR;
    else process.env.GIT_DIR = before;
  }
});

test('a folder with no origin/main, or no folder, is an error and never read as it stands', () => {
  const plain = tmpDir();
  git(plain, ['init', '-q', '-b', 'main']);
  commitSkills(plain);
  const noRemote = checkCanonicalFiles(ANCHORS, plain);
  assert.match(noRemote[0], /^CRITICAL: no origin\/main in /);
  assert.match(noRemote[1], /run git fetch origin main:refs\/remotes\/origin\/main in it$/);
  const noGit = checkCanonicalFiles(ANCHORS, tmpDir());
  assert.match(noGit[0], /^CRITICAL: git cannot read origin\/main in .*: \S/);
  const gone = checkCanonicalFiles(ANCHORS, path.join(plain, 'nope'));
  assert.match(gone[0], /^CRITICAL: oh_my_skills_path does not resolve to a directory/);
});

test('the hint gives a clone of one other branch its origin/main', () => {
  const full = makeClone();
  git(full, ['checkout', '-q', '-b', 'forge']);
  const clone = path.join(tmpDir(), 'one-branch');
  git(full, ['clone', '-q', '--single-branch', '-b', 'forge', full, clone]);
  const [problem, hint] = checkCanonicalFiles(ANCHORS, clone);
  assert.match(problem, /^CRITICAL: no origin\/main in /);
  git(clone, /run git (fetch .*) in it$/.exec(hint)[1].split(' '));
  assert.deepStrictEqual(checkCanonicalFiles(ANCHORS, clone), []);
});

test('the tool exits 0 on a clone that agrees and 1 on drift, and names the commit it read', () => {
  const { skills } = yaml.load(fs.readFileSync(path.join(ROOT, 'docs', '_data', 'pinned.yaml'), 'utf8'));
  const run = (clone) => {
    const { status, stdout, stderr } = spawnSync(process.execPath, [TOOL], { env: { ...process.env, OMS: clone }, encoding: 'utf8' });
    const commit = git(clone, ['rev-parse', 'refs/remotes/origin/main']).slice(0, 12);
    return { status, stdout, stderr, read: `${clone} at origin/main (${commit})` };
  };
  const good = run(makeClone({}, skills));
  assert.strictEqual(good.status, 0, good.stderr);
  assert.ok(good.stdout.includes(`${Object.keys(skills).length} skills checked against ${good.read}, no drift.`), good.stdout);
  const drift = run(makeClone({ confidence_tier: 'None' }, skills));
  assert.strictEqual(drift.status, 1, drift.stdout);
  assert.strictEqual(drift.stderr.match(/TIER_DRIFT: /g)?.length, Object.keys(skills).length, drift.stderr);
  assert.ok(drift.stderr.includes(`\nChecked against: ${drift.read}\n`), drift.stderr);
});

for (const root of tmpRoots) fs.rmSync(root, { recursive: true, force: true, maxRetries: 3 });

console.log(`\n${passed} passed, ${failed} failed`);
process.exit(failed === 0 ? 0 : 1);
