/**
 * Tests for tools/validate-docs-drift.js
 *
 * `npm run test:file-refs-tool` runs this file. CI does not run the check
 * itself, which needs a clone of oh-my-skills, so these tests drive its
 * oh-my-skills part against throwaway git repositories: the anchors are
 * compared with the clone's origin/main, whatever it has checked out, and a
 * folder with no origin/main is an error, never a pass.
 */

const assert = require('node:assert');
const { execFileSync } = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

const { checkCanonicalFiles } = require(path.join(__dirname, '..', 'tools', 'validate-docs-drift.js'));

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

/** Commit the demo skill's metadata.json, SPEC with `changes`, in `repo`. */
function commitSkill(repo, changes = {}) {
  const dir = path.join(repo, 'skills', 'oms-demo', '1.2.0', 'oms-demo');
  fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(path.join(dir, 'metadata.json'), JSON.stringify({ ...SPEC, ...changes }));
  git(repo, ['add', '-A']);
  git(repo, ['commit', '-q', '-m', 'skill']);
}

/** An oh-my-skills repository whose main holds the demo skill with `changes`, and a clone of it. */
function makeClone(changes) {
  const root = tmpDir();
  const origin = path.join(root, 'origin');
  fs.mkdirSync(origin);
  git(origin, ['init', '-q', '-b', 'main']);
  commitSkill(origin, changes);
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
  commitSkill(clone);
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
  commitSkill(plain);
  const noRemote = checkCanonicalFiles(ANCHORS, plain);
  assert.match(noRemote[0], /^CRITICAL: no origin\/main in /);
  assert.match(noRemote[1], /run git fetch origin in it/);
  const gone = checkCanonicalFiles(ANCHORS, path.join(plain, 'nope'));
  assert.match(gone[0], /^CRITICAL: oh_my_skills_path does not resolve to a directory/);
});

for (const root of tmpRoots) fs.rmSync(root, { recursive: true, force: true, maxRetries: 3 });

console.log(`\n${passed} passed, ${failed} failed`);
process.exit(failed === 0 ? 0 : 1);
