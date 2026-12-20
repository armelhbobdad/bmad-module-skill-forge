/**
 * Tests for tools/changes.js and tools/covered-surfaces.js
 *
 * `npm run test:changes-tool` runs this file. release.yaml runs the gate
 * before anything is committed and renders CHANGELOG.md and the release
 * notes with the same code, so these tests pin:
 * - fragment validation, case by case;
 * - the gate matrix: every refusal, every pass, and the version each bump
 *   gives, computed as the Bump version step computes it;
 * - a golden render of the fixture fragments, and the insertion into the
 *   real CHANGELOG.md with every older release left byte-identical;
 * - GitHub's size limits: under them, the notes and the review are
 *   byte-identical to what the tool wrote before it kept to them (golden
 *   files rendered by the tool of b5150b08); 300 long fragments push both
 *   over, and the notes come out in the compact form (every heading, each
 *   entry its scope and first sentence, a link to CHANGELOG.md at the tag,
 *   or to changes/ for a prerelease), then in the outline, counts and cut
 *   forms under smaller budgets, never over one; the review keeps its
 *   checklist and the reasons at the minimum, counts the rest and points to
 *   the log and the run summary, which get the full review;
 * - the commands end to end against throwaway git repositories, released
 *   fragments edited, renamed or copied included;
 * - the lint command, which the required markdownlint check runs through
 *   lint:md: it lints the CHANGELOG.md a release would write with the
 *   repository's markdownlint config, every lead's paragraph in its block,
 *   in a tree that is no git repository; the migration that failed the
 *   3.0.0 release commit fails it at the columns markdownlint gave that
 *   commit, each problem names its fragment, an invalid fragment is left
 *   out, and a CHANGELOG.md that cannot take the block has it linted alone;
 * - the pr command on branches of those repositories: a change to the code
 *   the package ships (renames and deletions included) needs a fragment or
 *   a "Changelog: none (<reason>)" line, in any commit, merges included,
 *   and never the placeholder; the line never covers a removed or added
 *   covered item; a breaking fragment must name the removed item, an added
 *   one covers an addition, and an unreleased fragment the branch only edits
 *   counts only for the items it names; the release branch of this
 *   repository is exempt, and one from a fork or an unknown repository is
 *   not; a malformed or released fragment fails, against the last stable tag
 *   of the base; a failure prints a fragment to fill in that fails until its
 *   marked sentences are rewritten; the base resolves as the em dash check's
 *   does, and a shallow clone that hides the merge base says so;
 * - the extractors against this checkout (all 16 SKILL.md files and every
 *   references/invocation-contract.md read, `CA` and `--target-ref` found,
 *   `write_failure` gone, and every workflow that had flags at the pinned
 *   commit still has flags);
 * - flag rows are read from references/invocation-contract.md as from
 *   SKILL.md, and from no other reference file: a row lifted from one to the
 *   other moves no flag, and lifting every Invocation Contract section of this
 *   checkout changes no covered item;
 * - a flag whose row is deleted while its workflow's Markdown still names it
 *   is a review item, listed first; a flag no file of its workflow names is
 *   hard, and so is one named only in a helper call, another program's
 *   command or a note that it was renamed; a flag that leaves the rows as a
 *   new name enters them is a possible rename, also hard;
 * - a schema value or property is hard when its place no longer lists it or
 *   refuses it, whether the name entered elsewhere, stayed where it was written
 *   beside a schema that refuses it, or went where the tool cannot tell; one
 *   its place still lists at another pointer is a move to review. A schema
 *   that opens out past the tool's limit stops it with exit 2;
 * - pr lets the diff from the last stable tag to HEAD decide which removals
 *   count: one that diff does not hold is listed apart (under its own heading
 *   for a flag the tag names only outside the flag rows of its workflow), and
 *   a hard finding only that diff shows is hard in pr too, such as a flag or a
 *   workflow renamed over two pull requests, in either order. So what the gate
 *   refuses, the pull request that completes it is told of;
 * - tool minimums in src/shared/tool-requirements.yaml: a raised or new one
 *   is hard and needs a breaking fragment that names the tool, a lowered or
 *   removed one is additive and needs an added or breaking fragment (a
 *   changed one does not do), and a tested version is no surface; every
 *   minimum v3.0.0 sets is named by a breaking fragment;
 * - backtests against the real history: v1.9.0..v2.0.0 finds only the
 *   `onboard` removal, v2.0.0..v2.0.1 finds skf-campaign's flags moved out of
 *   their Overrides row (review, not hard), no other pair of stable tags up to
 *   v2.2.0 has a hard item, and v2.2.0 to the pinned commit finds
 *   `write_failure` and five additions; the last stable tag against HEAD is a
 *   smoke test;
 * - the SKF 13 layout (tools/layout.js and test/fixtures/v13-layout/): the
 *   TOML reader, layout detection and the paths of each layout; the
 *   extractors read a v13 tree under skills/ (config keys from the record's
 *   bmod.toml, a schema owned by its workflow's new name through
 *   retired.toml); a v12 tree against the same tree moved to v13 finds only
 *   the recorded workflow rename (hard) and the config keys that changed
 *   (review), from memory, from git and from the working tree; skills/ is
 *   shipped code, its template scope mirrors src/'s, and pr compares a v13
 *   branch's surfaces.
 *
 * The backtests need the release tags. A CI run without them fails; a local
 * run skips them and says to run `git fetch --tags`. Every em dash here is
 * built from its code point, because this file's own added lines are checked.
 */

const assert = require('node:assert');
const { spawnSync, execFileSync } = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const YAML = require('yaml');

const ROOT = path.join(__dirname, '..');
const CHANGES_TOOL = path.join(ROOT, 'tools', 'changes.js');
const SURFACES_TOOL = path.join(ROOT, 'tools', 'covered-surfaces.js');
const FIXTURES = path.join(__dirname, 'fixtures', 'changes');
const changes = require(CHANGES_TOOL);
const surfaces = require(SURFACES_TOOL);

const EM_DASH = String.fromCodePoint(0x20_14);
// Entity spellings are assembled so that this file does not trip the em dash check.
const AMP = '&';
const REPO = 'https://github.com/armelhbobdad/bmad-module-skill-forge';
const IN_CI = process.env.GITHUB_ACTIONS === 'true' || process.env.CI === 'true';
// The merge of #554, the last commit the v3.0.0 design backtested against.
const PINNED_COMMIT = 'e8200f24';

let passed = 0;
let failed = 0;
let skipped = 0;
const tmpRoots = [];

function test(name, fn) {
  try {
    const result = fn();
    if (result === 'skip') {
      skipped += 1;
      console.log(`- ${name} (skipped)`);
      return;
    }
    passed += 1;
    console.log(`\u001B[32m✓\u001B[0m ${name}`);
  } catch (error) {
    failed += 1;
    console.log(`\u001B[31m✗\u001B[0m ${name}`);
    console.log(`  ${error.message}`);
  }
}

// --- Helpers ---

/** A parsed, valid fragment for the pure-function tests. */
function frag(type, data = {}, name = `${type}-${Math.random().toString(36).slice(2, 8)}.yaml`) {
  const base = { type, summary: `A ${type} change.` };
  if (type !== 'lead' && type !== 'docs') base.scope = 'skf-setup';
  if (type === 'breaking') base.migration = 'Do the new thing.';
  return { file: `changes/${name}`, name, data: { ...base, ...data }, errors: [] };
}

function hardFinding(token) {
  return {
    group: 'hard',
    kind: 'schema-enum',
    change: 'removed',
    workflow: 'skf-setup',
    token,
    text: `skf-setup: schema enum value \`${token}\` removed`,
  };
}

function additiveFinding(token) {
  return {
    group: 'additive',
    kind: 'flag',
    change: 'added',
    workflow: 'skf-update-skill',
    token,
    text: `skf-update-skill: flag \`${token}\` added`,
  };
}

function gate({ bump, current = '2.2.0', baseTag = 'v2.2.0', fragments = [], hard = [], additive = [] }) {
  const next = changes.nextVersion(current, bump);
  const found = { hard: hard.map((token) => hardFinding(token)), additive: additive.map((token) => additiveFinding(token)), review: [] };
  return changes.evaluateGate({ next, bump, current, baseTag, fragments, surfaces: found });
}

/**
 * Environment for git and the tools: no CI markers, no inherited repository,
 * and none of the pull request's refs (the em-dash job runs these tests on
 * one, and the pr command reads them).
 */
function cleanEnv(extra = {}) {
  const env = { ...process.env };
  for (const key of [
    'GITHUB_ACTIONS',
    'GITHUB_STEP_SUMMARY',
    'GITHUB_BASE_REF',
    'GITHUB_HEAD_REF',
    'GITHUB_REPOSITORY',
    'PR_HEAD_REPO',
    'CI',
    'GIT_DIR',
    'GIT_INDEX_FILE',
    'GIT_WORK_TREE',
  ])
    delete env[key];
  return {
    ...env,
    GIT_AUTHOR_NAME: 'Test',
    GIT_AUTHOR_EMAIL: 'test@example.com',
    GIT_COMMITTER_NAME: 'Test',
    GIT_COMMITTER_EMAIL: 'test@example.com',
    GIT_CONFIG_NOSYSTEM: '1',
    ...extra,
  };
}

function write(root, files) {
  for (const [rel, body] of Object.entries(files)) {
    const full = path.join(root, rel);
    if (body === null) {
      fs.rmSync(full, { force: true });
      continue;
    }
    fs.mkdirSync(path.dirname(full), { recursive: true });
    fs.writeFileSync(full, body);
  }
}

function git(root, args) {
  return execFileSync('git', ['-c', 'commit.gpgsign=false', '-c', 'tag.gpgsign=false', '-c', 'core.hooksPath=/dev/null', ...args], {
    cwd: root,
    env: cleanEnv(),
    encoding: 'utf8',
    stdio: 'pipe',
  });
}

function commitAll(root, message) {
  git(root, ['add', '-A']);
  git(root, ['commit', '-q', '-m', message]);
}

const TEMP_CHANGELOG = [
  '# Changelog',
  '',
  'Preamble.',
  '',
  '## [Unreleased]',
  '',
  '## [1.0.0](https://github.com/example/tool/compare/v0.9.0...v1.0.0) (2026-01-01)',
  '',
  '### Bug Fixes',
  '',
  '* **old:** an old entry',
  '',
].join('\n');

const SCHEMA_FILE = 'src/shared/scripts/schemas/skf-tool-result-envelope.v1.json';
const TEMP_SCHEMA = JSON.stringify(
  {
    type: 'object',
    properties: { tool_setup: { type: 'object', properties: { status: { enum: ['success', 'write_failure', 'blocked'] } } } },
  },
  null,
  2,
);

/**
 * A repository tagged v1.0.0 with one released fragment, a schema and a
 * CHANGELOG.md (and `files` on top), ready for the next release's changes.
 */
function makeRepo({ version = '1.0.0', tag = true, files = {} } = {}) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'skf-changes-'));
  tmpRoots.push(root);
  git(root, ['init', '-q', '-b', 'main']);
  write(root, {
    'package.json': JSON.stringify(
      { name: 'example-tool', version, repository: { type: 'git', url: 'git+https://github.com/example/tool.git' } },
      null,
      2,
    ),
    'CHANGELOG.md': TEMP_CHANGELOG,
    'changes/README.md': '# Change fragments\n',
    'changes/released-before.yaml': 'type: breaking\nscope: old\nsummary: Released at v1.0.0.\nmigration: Nothing now.\n',
    [SCHEMA_FILE]: TEMP_SCHEMA,
    'src/skf-tool/SKILL.md':
      '# Tool\n\n| Aspect | Detail |\n|---|---|\n| **Flags** | `--headless` / `-H` (skip prompts); `--dry-run` (write nothing) |\n',
  });
  write(root, files);
  commitAll(root, 'base');
  if (tag) git(root, ['tag', '-a', 'v1.0.0', '-m', 'v1.0.0']);
  return root;
}

function runTool(tool, args, env = {}) {
  const result = spawnSync(process.execPath, [tool, ...args], { encoding: 'utf8', env: cleanEnv(env) });
  return { status: result.status, out: result.stdout + result.stderr };
}

function hasRefs(refs) {
  return refs.every((ref) => surfaces.resolveCommit(ROOT, ref));
}

/** Skip locally, fail in CI, when the history the backtests read is missing. */
function needRefs(refs) {
  if (hasRefs(refs)) return true;
  const message = `missing ${refs.filter((ref) => !surfaces.resolveCommit(ROOT, ref)).join(', ')}: run git fetch --tags`;
  if (IN_CI) throw new Error(message);
  console.log(`  ${message}`);
  return false;
}

function tokens(findings) {
  return findings.map((finding) => finding.token).sort();
}

function describeFindings(findings) {
  return findings.map((finding) => finding.text).join('\n');
}

// --- Fragment validation ---

test('every fixture fragment is valid', () => {
  for (const name of fs.readdirSync(path.join(FIXTURES, 'fragments'))) {
    const parsed = changes.parseFragment(`changes/${name}`, fs.readFileSync(path.join(FIXTURES, 'fragments', name), 'utf8'));
    assert.deepStrictEqual(parsed.errors, [], name);
  }
});

test('validateFragment: one valid fragment of each type', () => {
  for (const type of ['breaking', 'added', 'changed', 'fixed', 'docs', 'lead']) {
    assert.deepStrictEqual(changes.validateFragment(frag(type).data), [], type);
  }
  assert.deepStrictEqual(changes.validateFragment({ type: 'docs', scope: 'docs', summary: 'x' }), [], 'docs may carry a scope');
  assert.deepStrictEqual(changes.validateFragment({ ...frag('fixed').data, issues: [502], prs: [509, 517] }), []);
});

const INVALID = [
  ['a list, not a mapping', ['type: fixed'], /YAML mapping/],
  ['no summary', { type: 'fixed', scope: 'skf-setup' }, /summary is required/],
  ['a blank summary', { type: 'fixed', scope: 'skf-setup', summary: '  \n' }, /summary is required/],
  ['an unknown key', { ...frag('fixed').data, title: 'x' }, /unknown key "title"/],
  ['an old type name', { ...frag('fixed').data, type: 'feature' }, /type must be one of breaking, added, changed, fixed, docs, lead/],
  ['a breaking change with no migration', { type: 'breaking', scope: 'skf-setup', summary: 'x' }, /needs a migration/],
  ['a breaking change with a blank migration', { type: 'breaking', scope: 'skf-setup', summary: 'x', migration: ' ' }, /needs a migration/],
  ['a migration on a fix', { ...frag('fixed').data, migration: 'x' }, /only for breaking changes/],
  ['no scope on a fix', { type: 'fixed', summary: 'x' }, /scope is required/],
  ['an upper-case scope', { ...frag('fixed').data, scope: 'SKF-Setup' }, /scope must be one line/],
  ['a two-line scope', { ...frag('fixed').data, scope: 'a\nb' }, /scope must be one line/],
  ['issues as a number', { ...frag('fixed').data, issues: 502 }, /issues must be a list/],
  ['prs with a string', { ...frag('fixed').data, prs: ['#509'] }, /prs must be a list of pull request numbers/],
  ['an empty prs list', { ...frag('fixed').data, prs: [] }, /prs must be a list/],
  ['issue number zero', { ...frag('fixed').data, issues: [0] }, /issues must be a list/],
  ['a lead with a scope', { type: 'lead', scope: 'skf-setup', summary: 'x' }, /a lead takes only a summary, not scope/],
  ['a lead with prs', { type: 'lead', summary: 'x', prs: [1] }, /a lead takes only a summary, not prs/],
  ['an em dash in a summary', { ...frag('fixed').data, summary: `now ${EM_DASH} then` }, /summary has an em dash/],
  ['an em dash entity in a migration', { ...frag('breaking').data, migration: `do ${AMP}mdash; this` }, /migration has an em dash/],
  ['a step-file section in a summary', { ...frag('fixed').data, summary: 'see init.md §4' }, /cites a step-file section/],
  ['two paragraphs', { ...frag('fixed').data, summary: 'one\n\ntwo\n' }, /one paragraph/],
  [
    'the template text in a summary',
    { ...frag('fixed').data, summary: 'Rewrite this paragraph: what a user sees.' },
    /summary still holds the template text/,
  ],
  [
    'the template text in a migration',
    { ...frag('breaking').data, migration: 'Rewrite this paragraph: the action.' },
    /migration still holds the template text/,
  ],
];

for (const [name, data, pattern] of INVALID) {
  test(`validateFragment rejects ${name}`, () => {
    const errors = changes.validateFragment(data);
    assert.ok(
      errors.some((error) => pattern.test(error)),
      `expected ${pattern}, got ${JSON.stringify(errors)}`,
    );
  });
}

test('parseFragment: bad YAML, a duplicate key and a bad file name', () => {
  assert.match(changes.parseFragment('changes/a.yaml', 'type: [fixed\n').errors.join('; '), /not valid YAML/);
  assert.match(
    changes.parseFragment('changes/a.yaml', 'type: fixed\ntype: added\nscope: x\nsummary: y\n').errors.join('; '),
    /not valid YAML/,
  );
  assert.match(changes.parseFragment('changes/Bad_Name.yaml', 'type: fixed\nscope: x\nsummary: y\n').errors.join('; '), /lower case/);
  assert.deepStrictEqual(changes.parseFragment('changes/good-name.yaml', 'type: fixed\nscope: x\nsummary: y\n').errors, []);
});

test('readFragments: README.md and .gitkeep are skipped, other files and folders are problems', () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'skf-fragments-'));
  tmpRoots.push(root);
  write(root, {
    'changes/README.md': '# x\n',
    'changes/.gitkeep': '',
    'changes/ok.yaml': 'type: fixed\nscope: x\nsummary: y\n',
    'changes/notes.txt': 'x',
    'changes/wrong.yml': 'type: fixed\n',
    'changes/nested/a.yaml': 'type: fixed\n',
  });
  const { fragments, problems } = changes.readFragments(root);
  assert.deepStrictEqual(
    fragments.map((fragment) => fragment.file),
    ['changes/ok.yaml'],
  );
  assert.deepStrictEqual(problems.map((problem) => problem.file).sort(), ['changes/nested', 'changes/notes.txt', 'changes/wrong.yml']);
});

// --- Versions and the gate matrix ---

test('nextVersion matches npm version in the Bump version step', () => {
  assert.strictEqual(changes.nextVersion('2.2.0', 'patch'), '2.2.1');
  assert.strictEqual(changes.nextVersion('2.2.0', 'minor'), '2.3.0');
  assert.strictEqual(changes.nextVersion('2.2.0', 'major'), '3.0.0');
  assert.strictEqual(changes.nextVersion('2.2.0', 'rc'), '2.2.1-rc.0');
  assert.strictEqual(changes.nextVersion('3.0.0-rc.0', 'rc'), '3.0.0-rc.1');
  assert.strictEqual(changes.nextVersion('3.0.0-alpha.2', 'rc'), '3.0.0-rc.0');
  assert.strictEqual(changes.nextVersion('3.0.0-rc.1', 'major'), '3.0.0');
  assert.strictEqual(changes.nextVersion('3.0.0-rc.1', 'patch'), '3.0.0');
  assert.throws(() => changes.nextVersion('2.2.0', 'huge'), /--bump must be one of/);
});

test('reachedLevel: semver.diff from the last stable tag, a premajor counting as major', () => {
  assert.strictEqual(changes.reachedLevel('2.2.0', '3.0.0'), 'major');
  assert.strictEqual(changes.reachedLevel('2.2.0', '3.0.1'), 'major');
  assert.strictEqual(changes.reachedLevel('2.2.0', '3.0.0-rc.1'), 'major');
  assert.strictEqual(changes.reachedLevel('2.2.0', '2.3.0-rc.1'), 'minor');
  assert.strictEqual(changes.reachedLevel('2.2.0', '2.2.1-alpha.0'), 'patch');
  assert.strictEqual(changes.reachedLevel('2.2.0', '2.2.0'), 'none');
  assert.strictEqual(changes.reachedLevel('2.2.0', '2.1.9'), 'none');
});

test('namesToken matches whole items only', () => {
  const fragment = frag('breaking', { summary: 'No more `write_failure`.', migration: 'Drop `--dry-run` and `CA`.' });
  assert.strictEqual(changes.namesToken(fragment, 'write_failure'), true);
  assert.strictEqual(changes.namesToken(fragment, '--dry-run'), true);
  assert.strictEqual(changes.namesToken(fragment, 'CA'), true);
  assert.strictEqual(changes.namesToken(fragment, 'write'), false);
  assert.strictEqual(changes.namesToken(fragment, 'dry-run-all'), false);
  assert.strictEqual(changes.namesToken(frag('breaking', { summary: 'x `write_failures` y' }), 'write_failure'), false);
});

test('namesToken counts a name only inside backticks', () => {
  const names = (summary, token) => changes.namesToken(frag('breaking', { summary }), token);
  assert.strictEqual(names('an error is now reported', 'error'), false, 'a plain word names nothing');
  assert.strictEqual(names('Exit code 3 is gone.', '3'), false);
  assert.strictEqual(names('The `error` property is gone.', 'error'), true);
  assert.strictEqual(names('Read `error.phase` instead.', 'error'), false, 'error.phase is another item');
  assert.strictEqual(names('Use `forge-auto`.', 'forge'), false);
  assert.strictEqual(names('Pass `--tier=<Quick>` now.', '--tier'), true, 'a span that starts with the flag');
  assert.strictEqual(names('`@Ferris CA` is gone.', 'CA'), true);
  assert.strictEqual(changes.namesToken(frag('breaking', { summary: 'x', migration: 'Test for\n`blocked`.' }), 'blocked'), true);
});

const breakingNamed = () => frag('breaking', { summary: 'The `write_failure` status is gone.' });
const GATE_MATRIX = [
  {
    name: 'major with a breaking fragment that names the hard item passes',
    bump: 'major',
    fragments: [breakingNamed()],
    hard: ['write_failure'],
    next: '3.0.0',
  },
  {
    name: 'patch under a breaking fragment is refused',
    bump: 'patch',
    fragments: [breakingNamed()],
    refuse: /2\.2\.1, a patch step from v2\.2\.0, below the minimum major/,
  },
  {
    name: 'minor under a hard removal is refused',
    bump: 'minor',
    fragments: [frag('fixed')],
    hard: ['write_failure'],
    refuse: /below the minimum major/,
  },
  {
    name: 'a hard item no breaking fragment names is refused',
    bump: 'major',
    fragments: [frag('breaking', { summary: 'Something else.' })],
    hard: ['write_failure'],
    refuse: /no breaking fragment names `write_failure`/,
  },
  {
    name: 'a hard item named only in an added fragment is refused',
    bump: 'major',
    fragments: [frag('breaking'), frag('added', { summary: 'About `write_failure`.' })],
    hard: ['write_failure'],
    refuse: /no breaking fragment names `write_failure`/,
  },
  {
    name: 'major with no breaking fragment is refused',
    bump: 'major',
    fragments: [frag('added')],
    refuse: /major release, but no fragment has type: breaking/,
  },
  {
    name: 'a stable release with no fragment is refused',
    bump: 'patch',
    fragments: [],
    refuse: /stable release needs at least one change fragment/,
  },
  {
    name: 'a lead alone is not a change',
    bump: 'patch',
    fragments: [frag('lead')],
    refuse: /stable release needs at least one change fragment/,
  },
  { name: 'minor with an added fragment passes', bump: 'minor', fragments: [frag('added')], next: '2.3.0' },
  { name: 'patch under an added fragment is refused', bump: 'patch', fragments: [frag('added')], refuse: /below the minimum minor/ },
  { name: 'patch under a changed fragment is refused', bump: 'patch', fragments: [frag('changed')], refuse: /below the minimum minor/ },
  { name: 'patch with fixed and docs fragments passes', bump: 'patch', fragments: [frag('fixed'), frag('docs')], next: '2.2.1' },
  {
    name: 'an additive surface raises a fixes-only release to minor',
    bump: 'patch',
    fragments: [frag('fixed')],
    additive: ['--target-ref'],
    refuse: /below the minimum minor/,
  },
  { name: 'a bump above the minimum passes', bump: 'minor', fragments: [frag('fixed')], next: '2.3.0' },
  {
    name: 'rc from a stable version cannot reach major and names the hand bump',
    bump: 'rc',
    fragments: [breakingNamed()],
    hard: ['write_failure'],
    refuse:
      /2\.2\.1-rc\.0, a patch step from v2\.2\.0, and a prerelease cannot reach the minimum major .* Set the version to 3\.0\.0-rc\.0 by hand/,
  },
  {
    name: 'the hand bump names every file to edit and the first prerelease it publishes',
    bump: 'rc',
    fragments: [breakingNamed()],
    refuse:
      /in all five version places \(package\.json, package-lock\.json, \.claude-plugin\/marketplace\.json, docs\/_data\/pinned\.yaml and skills\/bmod-skf\/bmod\.toml; `node tools\/stamp-bmod\.js --version 3\.0\.0-rc\.0` writes the last one and `node tools\/stamp-bmod\.js --check` confirms all five agree\), then dispatch rc: the first rc published is 3\.0\.0-rc\.1\. Or release major directly\./,
  },
  {
    name: 'alpha names an alpha hand bump',
    bump: 'alpha',
    fragments: [breakingNamed()],
    refuse: /Set the version to 3\.0\.0-alpha\.0 by hand/,
  },
  {
    name: 'a lower prerelease id than the current one is refused',
    bump: 'alpha',
    current: '3.0.0-rc.1',
    fragments: [breakingNamed()],
    hard: ['write_failure'],
    refuse:
      /alpha from 3\.0\.0-rc\.1 gives 3\.0\.0-alpha\.0, which is below the current version 3\.0\.0-rc\.1: dispatch rc, patch, minor or major instead/,
  },
  {
    name: 'beta after an alpha passes',
    bump: 'beta',
    current: '3.0.0-alpha.2',
    fragments: [breakingNamed()],
    hard: ['write_failure'],
    next: '3.0.0-beta.0',
  },
  {
    name: 'rc under a minor minimum names 2.3.0-rc.0',
    bump: 'rc',
    fragments: [frag('added')],
    refuse: /Set the version to 2\.3\.0-rc\.0 by hand/,
  },
  {
    name: 'rc after the hand bump passes',
    bump: 'rc',
    current: '3.0.0-rc.0',
    fragments: [breakingNamed()],
    hard: ['write_failure'],
    next: '3.0.0-rc.1',
  },
  {
    name: 'major from an rc gives the final version',
    bump: 'major',
    current: '3.0.0-rc.1',
    fragments: [breakingNamed()],
    hard: ['write_failure'],
    next: '3.0.0',
  },
  { name: 'a prerelease with no fragment passes when nothing sets a minimum', bump: 'alpha', fragments: [], next: '2.2.1-alpha.0' },
  {
    name: 'a premajor prerelease with no breaking fragment is refused',
    bump: 'rc',
    current: '3.0.0-rc.0',
    fragments: [frag('fixed')],
    refuse: /no fragment has type: breaking/,
  },
  {
    name: 'a patch after a burned, untagged 3.0.0 gives 3.0.1 and passes',
    bump: 'patch',
    current: '3.0.0',
    fragments: [breakingNamed()],
    hard: ['write_failure'],
    next: '3.0.1',
  },
  {
    name: 'two lead fragments are refused',
    bump: 'patch',
    fragments: [frag('fixed'), frag('lead'), frag('lead')],
    refuse: /only one lead fragment per release/,
  },
  {
    name: 'an invalid fragment is refused',
    bump: 'patch',
    fragments: [frag('fixed'), { ...frag('fixed'), errors: ['summary is required'] }],
    refuse: /summary is required/,
  },
  {
    name: 'a version not above the last stable tag is refused',
    bump: 'patch',
    current: '2.1.0',
    fragments: [frag('fixed')],
    refuse: /2\.1\.1 is not above v2\.2\.0/,
  },
];

for (const row of GATE_MATRIX) {
  test(`gate: ${row.name}`, () => {
    const result = gate(row);
    if (row.refuse) {
      assert.ok(
        result.refusals.some((refusal) => row.refuse.test(refusal)),
        `expected ${row.refuse}, got ${JSON.stringify(result.refusals)}`,
      );
    } else {
      assert.deepStrictEqual(result.refusals, []);
      assert.strictEqual(result.next, row.next);
    }
  });
}

test('evaluateGate: files in changes/ to fix are refused, and a stable release needs an empty [Unreleased]', () => {
  const input = {
    next: '2.2.1',
    bump: 'patch',
    current: '2.2.0',
    baseTag: 'v2.2.0',
    fragments: [frag('fixed')],
    surfaces: { hard: [], additive: [], review: [] },
  };
  assert.deepStrictEqual(changes.evaluateGate({ ...input, problems: [{ file: 'changes/x.yml', errors: ['not a fragment'] }] }).refusals, [
    'changes/x.yml: not a fragment',
  ]);
  const stray = '# Changelog\n\n## [Unreleased]\n\n- a stray note\n\n## [2.2.0] (x)\n';
  assert.match(
    changes.evaluateGate({ ...input, changelog: stray }).refusals.join('\n'),
    /"## \[Unreleased]" in CHANGELOG\.md is not empty/,
  );
  assert.deepStrictEqual(changes.evaluateGate({ ...input, next: '2.2.1-alpha.0', bump: 'alpha', changelog: stray }).refusals, []);
  assert.deepStrictEqual(changes.evaluateGate({ ...input, changelog: '# Changelog\n\n## [Unreleased]\n\n## [2.2.0] (x)\n' }).refusals, []);
  assert.strictEqual(
    changes.unreleasedProblem('# Changelog\n'),
    'CHANGELOG.md has no "## [Unreleased]" heading to insert the release under.',
  );
});

test('minimumBump lists every reason, highest first', () => {
  const floor = changes.minimumBump([frag('fixed', {}, 'a.yaml'), frag('added', {}, 'b.yaml')], {
    hard: [hardFinding('write_failure')],
    additive: [additiveFinding('--target-ref')],
    review: [],
  });
  assert.strictEqual(floor.level, 'major');
  assert.deepStrictEqual(
    floor.reasons.map((reason) => reason.level),
    ['major', 'minor', 'minor', 'patch'],
  );
  assert.strictEqual(changes.minimumBump([frag('lead')], null).level, 'none');
});

// --- Rendering ---

function fixtureFragments() {
  const dir = path.join(FIXTURES, 'fragments');
  return fs
    .readdirSync(dir)
    .sort()
    .map((name) => changes.parseFragment(`changes/${name}`, fs.readFileSync(path.join(dir, name), 'utf8')));
}

function fixtureBlock() {
  return changes.renderBlock({ version: '3.0.0', baseTag: 'v2.2.0', date: '2026-10-01', fragments: fixtureFragments(), repoUrl: REPO });
}

test('golden render: the fixture fragments give the expected block', () => {
  assert.strictEqual(fixtureBlock(), fs.readFileSync(path.join(FIXTURES, 'golden-block.md'), 'utf8'));
});

test('render: heading shape, section order, migration under each breaking change', () => {
  const block = fixtureBlock();
  assert.match(
    block,
    /^## \[3\.0\.0]\(https:\/\/github\.com\/armelhbobdad\/bmad-module-skill-forge\/compare\/v2\.2\.0\.\.\.v3\.0\.0\) \(2026-10-01\)\n\nSKF 3\.0\.0 runs/,
  );
  const order = ['### Breaking changes', '### Added', '### Changed', '### Fixed', '### Documentation'].map((heading) =>
    block.indexOf(heading),
  );
  assert.ok(
    order.every((index, i) => index > 0 && (i === 0 || index > order[i - 1])),
    `section order ${order}`,
  );
  assert.strictEqual((block.match(/\n {2}\*\*Migration:\*\* /g) || []).length, 2);
  assert.match(block, /\(\[#509]\(https:\/\/github\.com\/armelhbobdad\/bmad-module-skill-forge\/pull\/509\); issue \[#502]\(/);
  assert.match(block, /; issues \[#495]\([^)]+\), \[#497]/);
  assert.match(block, /\n- The published docs were checked/, 'a docs fragment with no scope has no bold scope');
  assert.ok(!block.includes('\n\n\n'), 'no double blank lines');
});

test('CHANGELOG.md: the block goes under an empty [Unreleased] and older history stays byte-identical', () => {
  const original = fs.readFileSync(path.join(ROOT, 'CHANGELOG.md'), 'utf8');
  // A version the real CHANGELOG.md can never hold, so the test also passes on
  // the release commit and after a release, whose CHANGELOG.md has its block.
  const version = '999.0.0';
  const block = changes.renderBlock({ version, baseTag: 'v2.2.0', date: '2026-10-01', fragments: fixtureFragments(), repoUrl: REPO });
  const updated = changes.insertIntoChangelog(original, block, version);
  const firstRelease = original.search(/^## \[\d/m);
  const history = original.slice(firstRelease);
  const unreleasedEnd = original.indexOf('## [Unreleased]') + '## [Unreleased]'.length;
  assert.ok(updated.endsWith(history), 'every older release is byte-identical');
  assert.strictEqual(updated.slice(0, unreleasedEnd), original.slice(0, unreleasedEnd), 'the title and preamble are unchanged');
  assert.strictEqual(
    updated.slice(unreleasedEnd),
    `\n\n${block}\n${history}`,
    'the block sits between [Unreleased] and the previous release',
  );
  assert.throws(() => changes.insertIntoChangelog(updated, block, version), /already has a ## \[999\.0\.0] section/);
});

test('CHANGELOG.md: a non-empty or missing [Unreleased] is refused', () => {
  const block = fixtureBlock();
  assert.throws(
    () => changes.insertIntoChangelog('# Changelog\n\n## [Unreleased]\n\n- stray note\n\n## [1.0.0] (x)\n', block, '3.0.0'),
    /is not empty/,
  );
  assert.throws(() => changes.insertIntoChangelog('# Changelog\n\n## [1.0.0] (x)\n', block, '3.0.0'), /no "## \[Unreleased]" heading/);
  assert.strictEqual(
    changes.insertIntoChangelog('# Changelog\n\n## [Unreleased]\n', 'B\n', '1.0.0'),
    '# Changelog\n\n## [Unreleased]\n\nB\n',
  );
});

test('renderNotes: install line and compare link, with the version for a prerelease', () => {
  const stable = changes.renderNotes({
    block: fixtureBlock(),
    version: '3.0.0',
    baseTag: 'v2.2.0',
    repoUrl: REPO,
    packageName: 'bmad-module-skill-forge',
  });
  assert.match(stable, /\n## Installation\n\n```bash\nnpx bmad-module-skill-forge install\n```\n/);
  assert.ok(stable.endsWith(`**Full Changelog**: <${REPO}/compare/v2.2.0...v3.0.0>\n`));
  const pre = changes.renderNotes({
    block: 'B\n',
    version: '3.0.0-rc.1',
    baseTag: 'v2.2.0',
    repoUrl: REPO,
    packageName: 'bmad-module-skill-forge',
  });
  assert.match(pre, /npx bmad-module-skill-forge@3\.0\.0-rc\.1 install/);
  assert.match(pre, /compare\/v2\.2\.0\.\.\.v3\.0\.0-rc\.1>/);
});

test('renderReview: checklist, reasons, surfaces and the notes one heading level down', () => {
  const result = gate({ bump: 'major', fragments: [breakingNamed()], hard: ['write_failure'] });
  const review = changes.renderReview({
    version: '3.0.0',
    baseTag: 'v2.2.0',
    gate: result,
    surfaces: { hard: [hardFinding('write_failure')], additive: [], review: [{ text: 'skf-setup: flag `--quiet` text changed' }] },
    block: fixtureBlock(),
  });
  assert.match(review, /^## Review before approving\n/);
  assert.match(review, /v3\.0\.0 is a major step from v2\.2\.0; .* at least major\./);
  assert.match(review, /- \[ ] each breaking change says what stopped working/);
  assert.match(review, /### Why the minimum is major\n\n- major: breaking fragment/);
  assert.match(review, /Hard \(a breaking fragment names each one\):\n\n- skf-setup: schema enum value `write_failure` removed/);
  assert.match(review, /Additive:\n\n- none/);
  assert.match(review, /- skf-setup: flag `--quiet` text changed/);
  assert.match(review, /\n### \[3\.0\.0]\(/);
  assert.match(review, /\n#### Breaking changes\n/);
});

// --- GitHub's size limits ---

// The surface changes and the gate of the golden review: the fixture
// fragments, a removed enum value they name, an addition and a review item.
const GOLDEN_SURFACES = {
  hard: [hardFinding('write_failure')],
  additive: [additiveFinding('--target-ref')],
  review: [{ text: 'skf-setup: flag `--quiet` text changed' }],
};

function goldenGate() {
  return changes.evaluateGate({
    next: '3.0.0',
    bump: 'major',
    current: '2.2.0',
    baseTag: 'v2.2.0',
    fragments: fixtureFragments(),
    surfaces: GOLDEN_SURFACES,
  });
}

/**
 * `count` valid fragments with long summaries, deterministic: a breaking
 * change every fifth one, each summary a first sentence (with a dot in a
 * code span and an "e.g.") and then about 1,100 more characters.
 */
function longFragments(count, types = ['breaking', 'added', 'changed', 'fixed', 'docs']) {
  return Array.from({ length: count }, (_, i) => {
    const type = types[i % types.length];
    const name = `long-${String(i).padStart(4, '0')}.yaml`;
    const filler = Array.from({ length: 12 }, (_, j) => `Detail ${j} of change ${i} says what a user sees in the run, step by step.`).join(
      ' ',
    );
    const data = {
      summary: `Change ${i} makes \`skf-tool.v${i}\` read e.g. the pinned commit before it writes. ${filler}`,
      prs: [1000 + i],
    };
    if (type !== 'docs') data.scope = `skf-area-${i % 7}`;
    if (type === 'breaking')
      data.migration = `Run \`skf-tool --fix-${i}\` once on each skill, then rerun the workflow. ${filler.slice(0, 300)}`;
    return frag(type, data, name);
  });
}

function releaseOf(fragments, version = '3.0.0') {
  const input = { version, baseTag: 'v2.2.0', date: '2026-10-06', fragments, repoUrl: REPO };
  return { ...input, block: changes.renderBlock(input), packageName: 'bmad-module-skill-forge' };
}

test("size limits: each is GitHub's limit, and each budget keeps a margin under it", () => {
  assert.strictEqual(changes.RELEASE_BODY_LIMIT, 125_000);
  assert.strictEqual(changes.PR_BODY_LIMIT, 65_536);
  assert.strictEqual(changes.STEP_SUMMARY_LIMIT, 1_048_576);
  assert.ok(changes.NOTES_BUDGET <= changes.RELEASE_BODY_LIMIT - 5000, `${changes.NOTES_BUDGET}`);
  // release.yaml adds under 1,000 characters around the review in the bot PR body.
  assert.ok(changes.REVIEW_BUDGET <= changes.PR_BODY_LIMIT - 5000, `${changes.REVIEW_BUDGET}`);
  assert.ok(changes.SUMMARY_BUDGET <= changes.STEP_SUMMARY_LIMIT - 40_000, `${changes.SUMMARY_BUDGET}`);
});

test('under the limits: the notes and the review are byte-identical to what the tool wrote before it kept to them', () => {
  const release = releaseOf(fixtureFragments());
  const date = '2026-10-01';
  const fitted = changes.fitNotes({ ...release, date, block: fixtureBlock() });
  assert.strictEqual(fitted.form, 'full');
  assert.strictEqual(fitted.notes, fs.readFileSync(path.join(FIXTURES, 'golden-notes.md'), 'utf8'));
  assert.strictEqual(fitted.notes, changes.renderNotes({ ...release, block: fixtureBlock() }));
  const input = {
    ...release,
    date,
    block: fixtureBlock(),
    gate: goldenGate(),
    surfaces: GOLDEN_SURFACES,
    runUrl: `${REPO}/actions/runs/1`,
  };
  const golden = fs.readFileSync(path.join(FIXTURES, 'golden-review.md'), 'utf8');
  assert.strictEqual(changes.renderReview(input), golden);
  assert.strictEqual(changes.fullReview(input), golden);
});

test('at the budget: notes and a review of exactly that length are unchanged, one character more shortens them', () => {
  const padded = (extra) => releaseOf([frag('fixed', { summary: `A fix. More${'x'.repeat(extra)}` }, 'fix.yaml')]);
  const notesRoom = changes.NOTES_BUDGET - changes.renderNotes(padded(0)).length;
  const exact = changes.fitNotes(padded(notesRoom));
  assert.strictEqual(exact.form, 'full');
  assert.strictEqual(exact.notes, changes.renderNotes(padded(notesRoom)));
  assert.strictEqual(exact.notes.length, changes.NOTES_BUDGET);
  assert.strictEqual(changes.fitNotes(padded(notesRoom + 1)).form, 'compact');
  const reviewOf = (extra) => {
    const release = padded(extra);
    const result = changes.evaluateGate({
      next: '2.2.1',
      bump: 'patch',
      current: '2.2.0',
      baseTag: 'v2.2.0',
      fragments: release.fragments,
      surfaces: null,
    });
    return { ...release, gate: result, surfaces: null };
  };
  const reviewRoom = changes.REVIEW_BUDGET - changes.fullReview(reviewOf(0)).length;
  assert.strictEqual(changes.renderReview(reviewOf(reviewRoom)), changes.fullReview(reviewOf(reviewRoom)));
  assert.strictEqual(changes.renderReview(reviewOf(reviewRoom)).length, changes.REVIEW_BUDGET);
  const shortened = changes.renderReview(reviewOf(reviewRoom + 1));
  assert.ok(shortened.length <= changes.REVIEW_BUDGET && shortened.includes('**Shortened to fit a pull request body.**'));
});

test('firstSentence: ends at a full stop that ends a word outside a code span', () => {
  assert.strictEqual(changes.firstSentence('Reads `a.b` first. Then more.'), 'Reads `a.b` first.');
  assert.strictEqual(
    changes.firstSentence('Reads e.g. the tag, i.e. v3.0.0, first! Then more.'),
    'Reads e.g. the tag, i.e. v3.0.0, first!',
  );
  assert.strictEqual(changes.firstSentence('One line\n  wrapped. Two.'), 'One line wrapped.');
  assert.strictEqual(changes.firstSentence('No full stop at all'), 'No full stop at all');
  assert.strictEqual(changes.firstSentence('Is it `x. y`? Yes.'), 'Is it `x. y`?');
});

test('notes over the limit: the compact form, every heading, each entry shortened, a link to CHANGELOG.md', () => {
  const lead = frag('lead', { summary: 'SKF 3.0.0 is the long release.\nRead Breaking changes first.' }, 'lead.yaml');
  const fragments = [lead, ...longFragments(300)];
  const release = releaseOf(fragments);
  const full = changes.renderNotes(release);
  assert.ok(full.length > changes.RELEASE_BODY_LIMIT, `the fixture is over GitHub's limit: ${full.length}`);
  const { notes, form, fullLength } = changes.fitNotes(release);
  assert.strictEqual(form, 'compact');
  assert.strictEqual(fullLength, full.length);
  assert.ok(notes.length <= changes.NOTES_BUDGET, `${notes.length}`);
  assert.ok(
    notes.startsWith(
      `## [3.0.0](${REPO}/compare/v2.2.0...v3.0.0) (2026-10-06)\n\nSKF 3.0.0 is the long release. Read Breaking changes first.\n\n`,
    ),
  );
  const link = `[CHANGELOG.md at v3.0.0](${REPO}/blob/v3.0.0/CHANGELOG.md#300-2026-10-06)`;
  assert.ok(notes.includes(`> **Shortened to fit this page.** Each entry gives only its scope and the first sentence of its summary.`));
  assert.ok(notes.includes(`, are in ${link}.\n`), notes.slice(0, 1200));
  const headings = notes.match(/^### .*/gm);
  assert.deepStrictEqual(headings, ['### Breaking changes', '### Added', '### Changed', '### Fixed', '### Documentation']);
  const entries = notes.match(/^- .*/gm);
  assert.strictEqual(entries.length, 300);
  assert.ok(entries.includes('- **skf-area-0:** Change 0 makes `skf-tool.v0` read e.g. the pinned commit before it writes.'));
  assert.ok(entries.includes('- Change 4 makes `skf-tool.v4` read e.g. the pinned commit before it writes.'), 'a docs entry with no scope');
  assert.ok(!notes.includes('**Migration:**') && !notes.includes('/pull/1000') && !notes.includes('Detail 0'));
  assert.ok(
    notes.endsWith(
      `## Installation\n\n\`\`\`bash\nnpx bmad-module-skill-forge install\n\`\`\`\n\n**Full Changelog**: <${REPO}/compare/v2.2.0...v3.0.0>\n`,
    ),
  );
});

test('notes over the limit: shorter forms when compact does not fit, and never over the budget', () => {
  const release = releaseOf([frag('lead', { summary: 'The lead.' }, 'lead.yaml'), ...longFragments(300)]);
  const compact = changes.fitNotes(release).notes.length;
  const outline = changes.fitNotes({ ...release, budget: compact - 1 });
  assert.strictEqual(outline.form, 'outline');
  assert.ok(outline.notes.length < compact);
  assert.match(outline.notes, /\n### Breaking changes\n\n60 changes\.\n\n- \*\*skf-area-0:\*\* Change 0 makes/);
  assert.match(outline.notes, /\n### Fixed\n\n60 changes\.\n\n### Documentation\n\n60 changes\.\n\n## Installation/);
  assert.match(outline.notes, /\n\nThe lead\.\n\n> \*\*Shortened to fit this page\.\*\* Each section gives only its number of changes/);
  assert.strictEqual(outline.notes.match(/^- /gm).length, 60, 'only the breaking changes are listed');
  const counts = changes.fitNotes({ ...release, budget: outline.notes.length - 1 });
  assert.strictEqual(counts.form, 'counts');
  assert.ok(!counts.notes.includes('The lead.') && !/^- /m.test(counts.notes));
  assert.match(counts.notes, /\n### Added\n\n60 changes\.\n/);
  for (const budget of [counts.notes.length - 1, 400, 0]) {
    const cut = changes.fitNotes({ ...release, budget });
    assert.strictEqual(cut.form, 'cut');
    assert.ok(cut.notes.length <= budget, `${budget}: ${cut.notes.length}`);
  }
  assert.match(
    changes.fitNotes({ ...release, budget: 400 }).notes,
    /\n\n\(Cut to fit a GitHub Release: the full notes are in \[CHANGELOG\.md at v3\.0\.0]\(/,
  );
});

test('notes over the limit: a prerelease links to its change fragments, at its tag', () => {
  const { notes, form } = changes.fitNotes(releaseOf(longFragments(300), '3.0.0-rc.1'));
  assert.strictEqual(form, 'compact');
  assert.ok(notes.includes(`the change fragments in [changes/ at v3.0.0-rc.1](${REPO}/tree/v3.0.0-rc.1/changes), one file per entry.`));
  assert.ok(!notes.includes('CHANGELOG.md'));
  assert.match(notes, /npx bmad-module-skill-forge@3\.0\.0-rc\.1 install/);
});

test('review over the limit: the checklist and the reasons at the minimum stay, the rest is counted', () => {
  const fragments = longFragments(300);
  const release = releaseOf(fragments);
  const found = {
    hard: [hardFinding('write_failure')],
    additive: Array.from({ length: 900 }, (_, i) => additiveFinding(`--flag-${i}`)),
    review: Array.from({ length: 400 }, (_, i) => ({ text: `skf-setup: flag \`--old-${i}\` text changed` })),
  };
  const result = changes.evaluateGate({ next: '3.0.0', bump: 'major', current: '2.2.0', baseTag: 'v2.2.0', fragments, surfaces: found });
  const runUrl = 'https://github.com/owner/repo/actions/runs/42';
  const input = { ...release, gate: result, surfaces: found, runUrl };
  const full = changes.fullReview(input);
  assert.ok(full.length > changes.PR_BODY_LIMIT, `the fixture is over GitHub's limit: ${full.length}`);
  const review = changes.renderReview(input);
  assert.ok(review.length <= changes.REVIEW_BUDGET, `${review.length}`);
  assert.ok(review.startsWith(full.slice(0, full.indexOf('Approve only when:')).replace(/\n$/, '')), 'the step line is kept');
  // GitHub shows a job's summary only once the job ends, so the review points to the log first.
  const notice =
    '> **Shortened to fit a pull request body.** The full review, with every reason, every surface change and the full notes, ' +
    `is in the log of [the release run](${runUrl}), in the group "The full review", and in its summary once the job ends.`;
  assert.ok(review.includes(`${notice}\n`));
  const where = 'the full review';
  const checklist = full.slice(full.indexOf('Approve only when:'), full.indexOf('### Why'));
  assert.ok(review.includes(checklist), 'the checklist is kept in full');
  const major = result.floor.reasons.filter((reason) => reason.level === 'major');
  assert.strictEqual(major.length, 61);
  for (const reason of major) assert.ok(review.includes(`- major: ${reason.text}\n`), reason.text);
  const minor = result.floor.reasons.filter((reason) => reason.level === 'minor').length;
  assert.ok(review.includes(`- ${minor} minor and 120 patch reasons more, listed in ${where}.`), 'the lower reasons are counted');
  assert.ok(review.includes('\n1 hard, 900 additive and 400 to review.\n'));
  assert.ok(review.includes('Hard (a breaking fragment names each one):\n\n- skf-setup: schema enum value `write_failure` removed\n'));
  assert.ok(review.includes(`Additive:\n\n- 900 changes, listed in ${where}.\n`));
  assert.match(review, /\n### \[3\.0\.0]\(/, 'the notes are there, one heading level down');
  assert.match(review, /\n#### Breaking changes\n/);
  assert.ok(
    review.includes(`> **Shortened to fit this page.**`) && review.includes(`are in ${where}.`),
    'the notes are shortened and point to the full review',
  );
  // Without a run (a local run), the pointer names the preview.
  const local = changes.renderReview({ ...input, runUrl: null });
  assert.ok(local.length <= changes.REVIEW_BUDGET);
  assert.ok(local.includes('Every reason, every surface change and the full notes are in the output of `npm run changes:preview`.'));
  assert.ok(local.includes('- 900 changes, listed in the output of `npm run changes:preview`.'));
});

test('review over the limit: a part that fits is given in full, and a review with no reasons still fits', () => {
  const fragments = longFragments(300, ['fixed']);
  const release = releaseOf(fragments);
  const found = {
    hard: [],
    additive: [],
    review: Array.from({ length: 2000 }, (_, i) => ({ text: `skf-setup: flag \`--old-${i}\` text changed` })),
  };
  const result = changes.evaluateGate({ next: '2.2.1', bump: 'patch', current: '2.2.0', baseTag: 'v2.2.0', fragments, surfaces: found });
  const review = changes.renderReview({ ...release, version: '2.2.1', gate: result, surfaces: found });
  assert.ok(review.length <= changes.REVIEW_BUDGET, `${review.length}`);
  assert.ok(review.includes('Hard (a breaking fragment names each one):\n\n- none\n'));
  assert.ok(review.includes('- 2000 changes, listed in'));
  assert.strictEqual(review.match(/^- patch: /gm).length, 300, 'every reason fits, so every reason is listed');
  const none = changes.renderReview({
    ...release,
    gate: { reached: 'patch', floor: { level: 'none', reasons: [] } },
    surfaces: null,
    budget: 2000,
  });
  assert.ok(none.length <= 2000, `${none.length}`);
  assert.match(none, /### Why the minimum is none\n\n- no fragment or surface change sets one\n/);
  assert.match(none, /No stable release tag was found/);
});

test('cutToFit: whole lines under the budget, in characters or in UTF-8 bytes', () => {
  const text = `${'ab\n'.repeat(10)}`;
  assert.strictEqual(changes.cutToFit(text, 30, 'X'), text);
  const cut = changes.cutToFit(text, 12, 'X');
  assert.ok(cut.length <= 12 && cut.endsWith('\n\nX\n'), JSON.stringify(cut));
  const wide = `${'ééé\n'.repeat(400)}`;
  const bytes = changes.cutToFit(wide, 1000, '(cut)', true);
  assert.ok(Buffer.byteLength(bytes) <= 1000, `${Buffer.byteLength(bytes)}`);
  assert.ok(bytes.length < Buffer.byteLength(bytes) && !bytes.includes('�') && bytes.endsWith('é\n\n(cut)\n'));
  assert.strictEqual(changes.cutToFit(text, 3, 'a note too long'), 'ab', 'a note that does not fit is left out');
});

// --- The commands against throwaway repositories ---

test('check: exit 0 on valid fragments, 1 with the file and the problem otherwise', () => {
  const root = makeRepo();
  write(root, { 'changes/new-flag.yaml': 'type: added\nscope: skf-tool\nsummary: New `--all` flag.\n' });
  const ok = runTool(CHANGES_TOOL, ['check', '--root', root]);
  assert.strictEqual(ok.status, 0, ok.out);
  assert.match(ok.out, /2 change fragment\(s\) valid/);
  write(root, { 'changes/broken.yaml': 'type: breaking\nscope: skf-tool\nsummary: Gone.\n', 'changes/stray.txt': 'x' });
  const bad = runTool(CHANGES_TOOL, ['check', '--root', root]);
  assert.strictEqual(bad.status, 1, bad.out);
  assert.match(bad.out, /changes\/broken\.yaml: a breaking change needs a migration/);
  assert.match(bad.out, /changes\/stray\.txt: not a fragment/);
});

test('check annotates each problem in GitHub Actions', () => {
  const root = makeRepo();
  write(root, { 'changes/broken.yaml': 'type: fixed\nsummary: No scope.\n' });
  const { status, out } = runTool(CHANGES_TOOL, ['check', '--root', root], { GITHUB_ACTIONS: 'true' });
  assert.strictEqual(status, 1, out);
  assert.match(out, /::error file=changes\/broken\.yaml::scope is required/);
});

test('gate: a fragment present at the last stable tag is not selected again', () => {
  const root = makeRepo();
  write(root, { 'changes/small-fix.yaml': 'type: fixed\nscope: skf-tool\nsummary: A fix.\n' });
  commitAll(root, 'fix');
  const { status, out } = runTool(CHANGES_TOOL, ['gate', '--bump', 'patch', '--root', root]);
  assert.strictEqual(status, 0, out);
  assert.match(out, /Change fragments since then: 1\n/);
  assert.match(out, /patch: 1\.0\.0 -> 1\.0\.1/);
});

test('gate: a removed schema enum value needs major and a breaking fragment that names it', () => {
  const root = makeRepo();
  write(root, {
    'src/shared/scripts/schemas/skf-tool-result-envelope.v1.json': TEMP_SCHEMA.replace('"write_failure",', ''),
    'changes/small-fix.yaml': 'type: fixed\nscope: skf-tool\nsummary: A fix.\n',
  });
  const minor = runTool(CHANGES_TOOL, ['gate', '--bump', 'minor', '--root', root]);
  assert.strictEqual(minor.status, 1, minor.out);
  assert.match(minor.out, /skf-tool: schema enum value `write_failure` removed/);
  assert.match(minor.out, /below the minimum major/);
  assert.match(minor.out, /Nothing was committed/);
  write(root, {
    'changes/drop-status.yaml':
      'type: breaking\nscope: skf-tool\nsummary: The `write_failure` status is gone.\nmigration: Branch on `blocked`.\n',
  });
  const major = runTool(CHANGES_TOOL, ['gate', '--bump', 'major', '--root', root]);
  assert.strictEqual(major.status, 0, major.out);
  assert.match(major.out, /The release gate passes/);
});

test('gate: a released schema value added at another place is still a removal, and a breaking fragment says where it went', () => {
  const at = (status, mode) => schemaOf({ tool_setup: objectOf({ status: { enum: status } }), ...(mode ? { mode: { enum: mode } } : {}) });
  const root = makeRepo();
  write(root, {
    [SCHEMA_FILE]: at(['success', 'blocked'], ['quick', 'write_failure']),
    'changes/mode.yaml': 'type: added\nscope: skf-tool\nsummary: New `mode` field.\n',
  });
  const minor = runTool(CHANGES_TOOL, ['gate', '--bump', 'minor', '--root', root]);
  assert.strictEqual(minor.status, 1, minor.out);
  assert.match(minor.out, /below the minimum major/);
  assert.match(
    minor.out,
    /schema enum value `write_failure` removed \([^)]*tool_setup[^)]*\); the same name entered the schema at #\/properties\/mode: /,
  );
  assert.match(minor.out, /no breaking fragment names `write_failure` in backticks/);
  write(root, {
    'changes/move-status.yaml':
      'type: breaking\nscope: skf-tool\nsummary: The `write_failure` status moved to `mode`.\nmigration: Read `mode`.\n',
  });
  const major = runTool(CHANGES_TOOL, ['gate', '--bump', 'major', '--root', root]);
  assert.strictEqual(major.status, 0, major.out);
});

test('gate: annotations and a step summary in GitHub Actions', () => {
  const root = makeRepo();
  const summaryFile = path.join(root, 'summary.md');
  const { status, out } = runTool(CHANGES_TOOL, ['gate', '--bump', 'patch', '--root', root, '--base', 'v1.0.0'], {
    GITHUB_ACTIONS: 'true',
    GITHUB_STEP_SUMMARY: summaryFile,
  });
  assert.strictEqual(status, 1, out);
  assert.match(out, /::error::a stable release needs at least one change fragment/);
  assert.match(fs.readFileSync(summaryFile, 'utf8'), /### Release gate[\s\S]*\*\*Refused:\*\*/);
});

test('gate and preview: usage errors exit 2', () => {
  const root = makeRepo();
  assert.strictEqual(runTool(CHANGES_TOOL, ['gate', '--root', root]).status, 2);
  assert.strictEqual(runTool(CHANGES_TOOL, ['gate', '--bump', 'huge', '--root', root]).status, 2);
  assert.strictEqual(runTool(CHANGES_TOOL, ['preview', '--base', 'v9.9.9', '--root', root]).status, 2);
  assert.strictEqual(runTool(CHANGES_TOOL, ['launch', '--root', root]).status, 2);
  assert.strictEqual(runTool(CHANGES_TOOL, []).status, 2);
});

test('no stable tag: CI exits 2, a local run selects every fragment and says so', () => {
  const root = makeRepo({ tag: false });
  write(root, { 'changes/small-fix.yaml': 'type: fixed\nscope: skf-tool\nsummary: A fix.\n' });
  const ci = runTool(CHANGES_TOOL, ['gate', '--bump', 'major', '--root', root], { CI: 'true' });
  assert.strictEqual(ci.status, 2, ci.out);
  assert.match(ci.out, /no stable release tag found/);
  const local = runTool(CHANGES_TOOL, ['gate', '--bump', 'major', '--root', root]);
  assert.strictEqual(local.status, 0, local.out);
  assert.match(local.out, /warning: No stable release tag found/);
  assert.match(local.out, /Change fragments since then: 2/);
});

test('preview: fragments, surfaces, minimum bump, next version, gate verdict and the block', () => {
  const root = makeRepo();
  write(root, {
    'src/skf-tool/SKILL.md':
      '# Tool\n\n| **Flags** | `--headless` / `-H` (skip prompts); `--dry-run` (write nothing); `--all` (every skill) |\n',
    'changes/all-flag.yaml': 'type: added\nscope: skf-tool\nsummary: New `--all` flag.\nprs: [12]\n',
  });
  const { status, out } = runTool(CHANGES_TOOL, ['preview', '--root', root]);
  assert.strictEqual(status, 0, out);
  assert.match(out, /Change fragments added since v1\.0\.0: 1\n {2}added {5}changes\/all-flag\.yaml {2}skf-tool/);
  assert.match(out, /additive: 1\n {4}- skf-tool: flag `--all` added/);
  assert.match(out, /Minimum bump: minor/);
  assert.match(out, /Next version: 1\.0\.0 -> 1\.1\.0 \(--bump minor/);
  assert.match(out, /Gate: passes\./);
  assert.match(out, /## \[1\.1\.0]\(https:\/\/github\.com\/example\/tool\/compare\/v1\.0\.0\.\.\.v1\.1\.0\)/);
  const patch = runTool(CHANGES_TOOL, ['preview', '--bump', 'patch', '--root', root]);
  assert.strictEqual(patch.status, 0, patch.out);
  assert.match(patch.out, /Gate: refuses this bump:\n {2}- patch gives 1\.0\.1/);
  write(root, { 'changes/bad.yaml': 'type: nope\n' });
  assert.strictEqual(runTool(CHANGES_TOOL, ['preview', '--root', root]).status, 1);
});

test('release: a stable release writes CHANGELOG.md, the notes and the review, leaving history intact', () => {
  const root = makeRepo({ version: '1.1.0' });
  write(root, { 'changes/all-flag.yaml': 'type: added\nscope: skf-tool\nsummary: New `--all` flag.\n' });
  const { status, out } = runTool(CHANGES_TOOL, ['release', '--root', root, '--date', '2026-10-01', '--review', 'release_review.md']);
  assert.strictEqual(status, 0, out);
  const changelog = fs.readFileSync(path.join(root, 'CHANGELOG.md'), 'utf8');
  const history = TEMP_CHANGELOG.slice(TEMP_CHANGELOG.indexOf('## [1.0.0]'));
  assert.ok(changelog.endsWith(history), changelog);
  assert.match(
    changelog,
    /## \[Unreleased]\n\n## \[1\.1\.0]\(https:\/\/github\.com\/example\/tool\/compare\/v1\.0\.0\.\.\.v1\.1\.0\) \(2026-10-01\)\n\n### Added\n\n- \*\*skf-tool:\*\* New `--all` flag\.\n\n## \[1\.0\.0]/,
  );
  const notes = fs.readFileSync(path.join(root, 'release_notes.md'), 'utf8');
  assert.match(notes, /^## \[1\.1\.0][\s\S]*## Installation[\s\S]*npx example-tool install/);
  assert.match(fs.readFileSync(path.join(root, 'release_review.md'), 'utf8'), /^## Review before approving/);
  const again = runTool(CHANGES_TOOL, ['release', '--root', root]);
  assert.strictEqual(again.status, 1, again.out);
  assert.match(again.out, /already has a ## \[1\.1\.0] section/);
});

test('release: a prerelease writes only the notes', () => {
  const root = makeRepo({ version: '1.1.0-rc.1' });
  write(root, { 'changes/all-flag.yaml': 'type: added\nscope: skf-tool\nsummary: New `--all` flag.\n' });
  const { status, out } = runTool(CHANGES_TOOL, ['release', '--root', root, '--notes', 'notes.md']);
  assert.strictEqual(status, 0, out);
  assert.strictEqual(fs.readFileSync(path.join(root, 'CHANGELOG.md'), 'utf8'), TEMP_CHANGELOG);
  assert.match(fs.readFileSync(path.join(root, 'notes.md'), 'utf8'), /^## \[1\.1\.0-rc\.1][\s\S]*npx example-tool@1\.1\.0-rc\.1 install/);
  assert.match(out, /A prerelease leaves CHANGELOG\.md alone/);
});

test('release: notes and a review over GitHub limits are shortened, and the log and the run summary get the full review', () => {
  const root = makeRepo({ version: '2.0.0' });
  write(root, Object.fromEntries(longFragments(300).map((fragment) => [fragment.file, YAML.stringify(fragment.data)])));
  const summary = path.join(root, 'summary.md');
  const run = {
    GITHUB_ACTIONS: 'true',
    GITHUB_SERVER_URL: 'https://github.com',
    GITHUB_REPOSITORY: 'example/tool',
    GITHUB_RUN_ID: '42',
    GITHUB_STEP_SUMMARY: summary,
  };
  const args = ['release', '--root', root, '--date', '2026-10-06', '--review', 'release_review.md'];
  const { status, out } = runTool(CHANGES_TOOL, args, run);
  assert.strictEqual(status, 0, out);
  const notes = fs.readFileSync(path.join(root, 'release_notes.md'), 'utf8');
  const review = fs.readFileSync(path.join(root, 'release_review.md'), 'utf8');
  assert.ok(notes.length <= changes.NOTES_BUDGET, `${notes.length}`);
  assert.ok(review.length <= changes.REVIEW_BUDGET, `${review.length}`);
  assert.ok(notes.includes('[CHANGELOG.md at v2.0.0](https://github.com/example/tool/blob/v2.0.0/CHANGELOG.md#200-2026-10-06)'));
  assert.ok(
    review.includes('is in the log of [the release run](https://github.com/example/tool/actions/runs/42), in the group "The full review"'),
  );
  const changelog = fs.readFileSync(path.join(root, 'CHANGELOG.md'), 'utf8');
  assert.ok(changelog.length > changes.RELEASE_BODY_LIMIT, 'CHANGELOG.md keeps the full block');
  assert.ok(changelog.includes('  **Migration:** Run `skf-tool --fix-0` once'));
  const full = fs.readFileSync(summary, 'utf8');
  assert.ok(full.length > changes.PR_BODY_LIMIT && Buffer.byteLength(full) <= changes.SUMMARY_BUDGET, `${full.length}`);
  assert.ok(full.startsWith('## Review before approving\n') && full.includes('  **Migration:** Run `skf-tool --fix-0` once'));
  assert.ok(!full.includes('Shortened'), 'the run summary has the review in full');
  assert.match(
    out,
    /::notice::The full notes run to \d+ characters, over the 120000 kept for a GitHub Release body \(GitHub's limit is 125000\): release_notes\.md holds the compact form/,
  );
  assert.match(
    out,
    /::notice::The full review runs to \d+ characters, over the 60000 kept for a pull request body \(GitHub's limit is 65536\): release_review\.md is shortened/,
  );
  // The log shows both, each in a group with workflow commands stopped, while the bot PR waits.
  const group = (title, text) =>
    new RegExp(String.raw`::group::${title}\n::stop-commands::([\w-]+)\n([\s\S]*?)\n::\1::\n::endgroup::`).exec(text);
  const logged = group('The full review', out);
  assert.ok(logged, out.slice(-2000));
  assert.strictEqual(`${logged[2]}\n\n`, full, 'the log shows the review of the run summary');
  assert.strictEqual(`${group(String.raw`release_notes\.md`, out)[2]}\n`, notes);
});

test('release: notes under the limits are written as before, and the run summary gets the same review', () => {
  const root = makeRepo({ version: '1.1.0' });
  write(root, { 'changes/all-flag.yaml': 'type: added\nscope: skf-tool\nsummary: New `--all` flag.\n' });
  const summary = path.join(root, 'summary.md');
  const args = ['release', '--root', root, '--date', '2026-10-01', '--review', 'release_review.md'];
  const { status, out } = runTool(CHANGES_TOOL, args, { GITHUB_STEP_SUMMARY: summary });
  assert.strictEqual(status, 0, out);
  const block =
    '## [1.1.0](https://github.com/example/tool/compare/v1.0.0...v1.1.0) (2026-10-01)\n\n### Added\n\n- **skf-tool:** New `--all` flag.\n';
  const notes = changes.renderNotes({
    block,
    version: '1.1.0',
    baseTag: 'v1.0.0',
    repoUrl: 'https://github.com/example/tool',
    packageName: 'example-tool',
  });
  assert.strictEqual(fs.readFileSync(path.join(root, 'release_notes.md'), 'utf8'), notes);
  const review = fs.readFileSync(path.join(root, 'release_review.md'), 'utf8');
  assert.strictEqual(fs.readFileSync(summary, 'utf8'), `${review}\n`);
  assert.ok(!out.includes('over the'), out);
});

test('release: refuses what the gate refuses, and a non-empty [Unreleased]', () => {
  const root = makeRepo({ version: '1.0.1' });
  const empty = runTool(CHANGES_TOOL, ['release', '--root', root]);
  assert.strictEqual(empty.status, 1, empty.out);
  assert.match(empty.out, /at least one change fragment/);
  write(root, {
    'changes/small-fix.yaml': 'type: fixed\nscope: skf-tool\nsummary: A fix.\n',
    'CHANGELOG.md': TEMP_CHANGELOG.replace('## [Unreleased]\n', '## [Unreleased]\n\n- hand-written note\n'),
  });
  const stray = runTool(CHANGES_TOOL, ['release', '--root', root]);
  assert.strictEqual(stray.status, 1, stray.out);
  assert.match(stray.out, /is not empty/);
  assert.ok(!fs.existsSync(path.join(root, 'release_notes.md')), 'nothing is written when the CHANGELOG.md insert fails');
});

test('a released fragment rewritten in place is refused by check, preview and the gate, not skipped', () => {
  const root = makeRepo();
  write(root, {
    'changes/released-before.yaml': 'type: breaking\nscope: skf-tool\nsummary: `--dry-run` is gone.\nmigration: Drop it.\n',
    'changes/small-fix.yaml': 'type: fixed\nscope: skf-tool\nsummary: A fix.\n',
  });
  const refusal = /changes\/released-before\.yaml: is in v1\.0\.0, so it was already released, and it has changed since/;
  const gateRun = runTool(CHANGES_TOOL, ['gate', '--bump', 'patch', '--root', root]);
  assert.strictEqual(gateRun.status, 1, gateRun.out);
  assert.match(gateRun.out, refusal);
  assert.match(gateRun.out, /git checkout v1\.0\.0 -- changes\/released-before\.yaml/);
  const check = runTool(CHANGES_TOOL, ['check', '--root', root]);
  assert.strictEqual(check.status, 1, check.out);
  assert.match(check.out, refusal);
  const preview = runTool(CHANGES_TOOL, ['preview', '--bump', 'patch', '--root', root]);
  assert.strictEqual(preview.status, 1, preview.out);
  assert.match(preview.out, /Change fragments added since v1\.0\.0: 1\n/);
  assert.match(preview.out, /Files in changes\/ to fix \(never rendered\):\n {2}changes\/released-before\.yaml: is in v1\.0\.0/);
});

test('a released fragment renamed or copied is refused, not selected again', () => {
  const root = makeRepo();
  git(root, ['mv', 'changes/released-before.yaml', 'changes/renamed-before.yaml']);
  write(root, { 'changes/small-fix.yaml': 'type: fixed\nscope: skf-tool\nsummary: A fix.\n' });
  const { status, out } = runTool(CHANGES_TOOL, ['gate', '--bump', 'patch', '--root', root]);
  assert.strictEqual(status, 1, out);
  assert.match(
    out,
    /changes\/renamed-before\.yaml: has the same content as changes\/released-before\.yaml, which v1\.0\.0 already released/,
  );
  assert.doesNotMatch(out, /minimum major/, 'the old breaking change does not set the minimum again');
  assert.match(out, /Change fragments since then: 1\n/);
  git(root, ['mv', 'changes/renamed-before.yaml', 'changes/released-before.yaml']);
  write(root, { 'changes/copy-of-before.yaml': fs.readFileSync(path.join(root, 'changes/released-before.yaml'), 'utf8') });
  const copy = runTool(CHANGES_TOOL, ['check', '--root', root]);
  assert.strictEqual(copy.status, 1, copy.out);
  assert.match(copy.out, /changes\/copy-of-before\.yaml: has the same content as changes\/released-before\.yaml/);
});

test('preview and the gate report a file in changes/ that is not a fragment', () => {
  const root = makeRepo();
  write(root, {
    'changes/small-fix.yml': 'type: fixed\nscope: skf-tool\nsummary: A fix.\n',
    'changes/other.yaml': 'type: fixed\nscope: x\nsummary: y\n',
  });
  const preview = runTool(CHANGES_TOOL, ['preview', '--root', root]);
  assert.strictEqual(preview.status, 1, preview.out);
  assert.match(preview.out, /Files in changes\/ to fix \(never rendered\):\n {2}changes\/small-fix\.yml: not a fragment/);
  const gateRun = runTool(CHANGES_TOOL, ['gate', '--bump', 'patch', '--root', root]);
  assert.strictEqual(gateRun.status, 1, gateRun.out);
  assert.match(gateRun.out, /- changes\/small-fix\.yml: not a fragment/);
});

test('gate and check: a stable release needs an empty [Unreleased]; a prerelease does not', () => {
  const root = makeRepo();
  write(root, {
    'changes/small-fix.yaml': 'type: fixed\nscope: skf-tool\nsummary: A fix.\n',
    'CHANGELOG.md': TEMP_CHANGELOG.replace('## [Unreleased]\n', '## [Unreleased]\n\n- a stray note\n'),
  });
  const stable = runTool(CHANGES_TOOL, ['gate', '--bump', 'patch', '--root', root]);
  assert.strictEqual(stable.status, 1, stable.out);
  assert.match(stable.out, /"## \[Unreleased]" in CHANGELOG\.md is not empty/);
  const pre = runTool(CHANGES_TOOL, ['gate', '--bump', 'alpha', '--root', root]);
  assert.strictEqual(pre.status, 0, pre.out);
  const check = runTool(CHANGES_TOOL, ['check', '--root', root]);
  assert.strictEqual(check.status, 1, check.out);
  assert.match(check.out, /CHANGELOG\.md: "## \[Unreleased]" in CHANGELOG\.md is not empty/);
});

test('lastStableTag takes only version tags: `stable` and prerelease tags are skipped', () => {
  const root = makeRepo();
  write(root, { 'changes/small-fix.yaml': 'type: fixed\nscope: skf-tool\nsummary: A fix.\n' });
  commitAll(root, 'fix');
  git(root, ['tag', '-a', 'stable', '-m', 'stable']);
  git(root, ['tag', '-a', 'v1.1.0-rc.0', '-m', 'v1.1.0-rc.0']);
  assert.strictEqual(surfaces.lastStableTag(root), 'v1.0.0');
});

// --- The lint command: the release block, linted ---

const MARKDOWNLINT_CONFIG = fs.readFileSync(path.join(ROOT, '.markdownlint-cli2.yaml'), 'utf8');

// The migration of changes/tool-minimums.yaml at cb839a12, which failed the
// markdownlint check on the 3.0.0 release commit (run 37198869046) with
// MD034/no-bare-urls at CHANGELOG.md:223:159 and 223:262.
const BARE_URL_MIGRATION =
  'Upgrade each tool the report names, then run `/skf-setup` again: `npm install -g @ast-grep/cli@latest` for ast-grep, ' +
  'the latest release from https://git-scm.com/downloads for git, `uv python install` for Python and the current LTS ' +
  "release from https://nodejs.org for Node.js. A pipeline that checks the envelope's `warnings` one by one should " +
  'accept the `tool_below_minimum:` prefix.';

function toolMinimums(migration) {
  return YAML.stringify({
    type: 'breaking',
    scope: 'skf-setup, installer',
    summary: 'SKF now holds tools to minimums.',
    migration,
    prs: [631],
  });
}

/** A throwaway repository with the repository's markdownlint config, as `npm run lint:md` reads it. */
function lintRepo(files = {}) {
  const root = makeRepo();
  write(root, { '.markdownlint-cli2.yaml': MARKDOWNLINT_CONFIG, ...files });
  return root;
}

function runLint(root, env = {}) {
  return runTool(CHANGES_TOOL, ['lint', '--root', root], env);
}

test('changelogToLint: the block under [Unreleased], every lead in it, and the fragment of each line', () => {
  const fragments = [
    frag('lead', { summary: 'First lead.' }, 'lead-a.yaml'),
    frag('lead', { summary: 'Second lead.' }, 'lead-b.yaml'),
    frag('breaking', { migration: 'Run it again.' }, 'gone.yaml'),
    frag('fixed', {}, 'small-fix.yaml'),
  ];
  const input = { fragments, version: '2.0.0', date: '2026-10-04', repoUrl: REPO };
  const { text, alone, sources } = changes.changelogToLint({ ...input, changelog: TEMP_CHANGELOG });
  assert.strictEqual(alone, null);
  assert.match(
    text,
    /\n## \[Unreleased]\n\n## \[2\.0\.0]\(\S+\) \(2026-10-04\)\n\nFirst lead\.\n\nSecond lead\.\n\n### Breaking changes\n\n/,
  );
  assert.ok(text.endsWith(TEMP_CHANGELOG.slice(TEMP_CHANGELOG.indexOf('## [1.0.0]'))), text);
  assert.deepStrictEqual(sources.get('Second lead.'), ['changes/lead-b.yaml']);
  assert.deepStrictEqual(sources.get('  **Migration:** Run it again.'), ['changes/gone.yaml']);
  assert.deepStrictEqual(sources.get('- **skf-setup:** A fixed change.'), ['changes/small-fix.yaml']);
  const single = changes.changelogToLint({ ...input, fragments: fragments.slice(1), changelog: '# Changelog\n' });
  assert.match(single.alone, /no "## \[Unreleased]" heading/);
  assert.strictEqual(
    single.text,
    changes.renderBlock({ ...input, baseTag: null, fragments: fragments.slice(1) }),
    'one lead: the block as rendered',
  );
});

test('lint: the migration that failed the 3.0.0 release commit fails, at the columns markdownlint gave it, and passes as autolinks', () => {
  const root = lintRepo({ 'changes/tool-minimums.yaml': toolMinimums(BARE_URL_MIGRATION) });
  const bad = runLint(root);
  assert.strictEqual(bad.status, 1, bad.out);
  const problems = bad.out.split('\n').filter((line) => line.startsWith('error: '));
  assert.strictEqual(problems.length, 2, bad.out);
  assert.match(
    problems[0],
    /^error: changes\/tool-minimums\.yaml: MD034\/no-bare-urls Bare URL used \[Context: "https:\/\/git-scm\.com\/downloads"] \(line \d+, column 159 of the CHANGELOG\.md a 2\.0\.0 release would write\)$/,
  );
  assert.match(problems[1], /^error: changes\/tool-minimums\.yaml: MD034\/no-bare-urls .*"https:\/\/nodejs\.org"] \(line \d+, column 262 /);
  assert.match(
    bad.out,
    /2 markdownlint problem\(s\) in the CHANGELOG\.md a 2\.0\.0 release would write, its block rendered from all 2 change fragment\(s\)/,
  );
  assert.match(bad.out, /the required markdownlint check would fail on the release commit/);
  const autolinks = BARE_URL_MIGRATION.replace('https://git-scm.com/downloads', '<https://git-scm.com/downloads>').replace(
    'https://nodejs.org',
    '<https://nodejs.org>',
  );
  write(root, { 'changes/tool-minimums.yaml': toolMinimums(autolinks) });
  const good = runLint(root);
  assert.strictEqual(good.status, 0, good.out);
  assert.match(
    good.out,
    /^markdownlint passes the CHANGELOG\.md a 2\.0\.0 release would write, its block rendered from all 2 change fragment\(s\)/m,
  );
});

test('lint: reads no git, so a tree that is no repository is linted in CI, with an annotation on the fragment', () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'skf-changes-lint-'));
  tmpRoots.push(root);
  write(root, {
    'package.json': JSON.stringify({ name: 'example-tool', version: '1.0.0', repository: 'https://github.com/example/tool' }),
    'CHANGELOG.md': TEMP_CHANGELOG,
    '.markdownlint-cli2.yaml': MARKDOWNLINT_CONFIG,
    'changes/docs-link.yaml': 'type: docs\nsummary: The guide moved to <https://example.com/guide>.\n',
  });
  const env = { CI: 'true', GITHUB_ACTIONS: 'true' };
  const ok = runLint(root, env);
  assert.strictEqual(ok.status, 0, ok.out);
  assert.match(ok.out, /markdownlint passes the CHANGELOG\.md a 1\.0\.1 release would write/);
  write(root, { 'changes/docs-link.yaml': 'type: docs\nsummary: The guide moved to https://example.com/guide.\n' });
  const bad = runLint(root, env);
  assert.strictEqual(bad.status, 1, bad.out);
  assert.match(bad.out, /^::error file=changes\/docs-link\.yaml::MD034\/no-bare-urls Bare URL used .*\(line 11, column 22 of /m);
});

test('lint: every lead is linted, a released one included, and an invalid fragment is left out and counted', () => {
  const root = lintRepo({
    'changes/lead-1-0-0.yaml': 'type: lead\nsummary: The 1.0.0 lead.\n',
    'changes/lead-1-1-0.yaml': 'type: lead\nsummary: Read https://example.com/news first.\n',
    'changes/no-scope.yaml': 'type: fixed\nsummary: See https://example.com/fix.\n',
  });
  const { status, out } = runLint(root);
  assert.strictEqual(status, 1, out);
  assert.match(out, /^warning: 1 fragment\(s\) in changes\/ are not valid and were left out/m);
  const problems = out.split('\n').filter((line) => line.startsWith('error: '));
  assert.strictEqual(problems.length, 1, out);
  assert.match(
    problems[0],
    /^error: changes\/lead-1-1-0\.yaml: MD034\/no-bare-urls Bare URL used \[Context: "https:\/\/example\.com\/news"]/,
  );
});

test('lint: a CHANGELOG.md that cannot take the block has the block linted alone', () => {
  const root = lintRepo({
    'CHANGELOG.md': TEMP_CHANGELOG.replace('## [Unreleased]\n', '## [Unreleased]\n\n- a stray note\n'),
    'changes/bare.yaml': 'type: fixed\nscope: skf-tool\nsummary: Fixed, see https://example.com/fix.\n',
  });
  const { status, out } = runLint(root);
  assert.strictEqual(status, 1, out);
  assert.match(out, /^warning: "## \[Unreleased]" in CHANGELOG\.md is not empty\. .* The release block was linted alone\.$/m);
  assert.match(out, /^error: changes\/bare\.yaml: MD034\/no-bare-urls .*\(line \d+, column \d+ of the 2\.0\.0 release block\)$/m);
});

test('lint runs in the required markdownlint check, through lint:md, which npm run quality runs too', () => {
  const pkg = JSON.parse(fs.readFileSync(path.join(ROOT, 'package.json'), 'utf8'));
  assert.match(pkg.scripts['lint:md'], /^markdownlint-cli2 "\*\*\/\*\.md" && node tools\/changes\.js lint$/);
  assert.match(pkg.scripts.quality, /(^| )npm run lint:md( |$)/);
  const workflow = YAML.parse(fs.readFileSync(path.join(ROOT, '.github', 'workflows', 'quality.yaml'), 'utf8'));
  assert.ok(
    workflow.jobs.markdownlint.steps.some((step) => step.run === 'npm run lint:md'),
    'the markdownlint job runs npm run lint:md',
  );
});

// --- The pr command: the fragments one branch needs ---

const SKILL_WITH_ALL =
  '# Tool\n\n| Aspect | Detail |\n|---|---|\n| **Flags** | `--headless` / `-H` (skip prompts); `--dry-run` (write nothing); `--all` (every skill) |\n';
const SCHEMA_WITHOUT_WRITE_FAILURE = TEMP_SCHEMA.replace('"write_failure",', '');
const DROP_STATUS = 'type: breaking\nscope: skf-tool\nsummary: The `write_failure` status is gone.\nmigration: Branch on `blocked`.\n';
const ALL_FLAG = 'type: added\nscope: skf-tool\nsummary: New `--all` flag.\n';
const SMALL_FIX = 'type: fixed\nscope: skf-tool\nsummary: A fix.\n';

/**
 * makeRepo()'s repository with a branch off main, and `files` committed on
 * it with `message`.
 */
function makeBranch(files = {}, { message = 'change', name = 'feat/topic', repo = {} } = {}) {
  const root = makeRepo(repo);
  git(root, ['checkout', '-q', '-b', name]);
  if (Object.keys(files).length > 0) {
    write(root, files);
    commitAll(root, message);
  }
  return root;
}

function runPr(root, env = {}, args = ['--base', 'main']) {
  return runTool(CHANGES_TOOL, ['pr', '--root', root, ...args], env);
}

/** The fragment template a failed run prints, parsed. */
function printedTemplate(out) {
  const match = /```yaml\n([\s\S]*?)```/.exec(out);
  assert.ok(match, `no fragment template in:\n${out}`);
  return { ...changes.parseFragment('changes/template.yaml', match[1]), text: match[1] };
}

/**
 * A template fails only on the sentences it marks for rewriting, and is a
 * valid fragment once they are rewritten.
 */
function assertOnlyTemplateText(template, context) {
  assert.ok(template.errors.length > 0, `the template text is accepted as it is:\n${context}`);
  for (const error of template.errors) assert.match(error, /still holds the template text/, context);
  const rewritten = template.text.replaceAll(/Rewrite this paragraph:[^\n]*/g, 'Done.');
  assert.deepStrictEqual(changes.parseFragment('changes/template.yaml', rewritten).errors, [], context);
}

test('isShipped: src/, tools/cli/, the npx wrapper and .npmignore, nothing else', () => {
  for (const file of ['src/skf-setup/SKILL.md', 'src/module.yaml', 'tools/cli/skf-cli.js', 'tools/skf-npx-wrapper.js', '.npmignore']) {
    assert.strictEqual(changes.isShipped(file), true, file);
  }
  for (const file of [
    'tools/changes.js',
    'tools/cli.js',
    'test/test-changes.js',
    'docs/index.md',
    'changes/a.yaml',
    'srcx/a',
    'a/.npmignore',
  ]) {
    assert.strictEqual(changes.isShipped(file), false, file);
  }
});

test('changelogTrailers: "Changelog: none (<reason>)" covers; no reason, the placeholder or another value does not', () => {
  const { waivers, malformed } = changes.changelogTrailers([
    { commit: 'aaaa1111', message: 'fix: reword\n\nChangelog: none (wording only, nothing a user sees)\nCo-Authored-By: x\n' },
    { commit: 'bbbb2222', message: 'fix: x\n\n  changelog:NONE (tests (and CI) only)\n' },
    { commit: 'cccc3333', message: 'fix: y\n\nChangelog: none\nChangelog: none ( )\nChangelog: skip (why)\n' },
    { commit: 'dddd4444', message: 'The Changelog: none line is described here.\n' },
    { commit: 'eeee5555', message: 'fix: z\n\nChangelog: none (<reason>)\nChangelog: none ( <why> )\n' },
  ]);
  assert.deepStrictEqual(waivers, [
    { commit: 'aaaa1111', reason: 'wording only, nothing a user sees' },
    { commit: 'bbbb2222', reason: 'tests (and CI) only' },
  ]);
  assert.deepStrictEqual(
    malformed.map(({ commit, line }) => `${commit} ${line}`),
    [
      'cccc3333 Changelog: none',
      'cccc3333 Changelog: none ( )',
      'cccc3333 Changelog: skip (why)',
      'eeee5555 Changelog: none (<reason>)',
      'eeee5555 Changelog: none ( <why> )',
    ],
  );
});

test('evaluatePullRequest: what counts as a fragment for a shipped change and for each surface change', () => {
  const touched = ['src/skf-setup/SKILL.md'];
  const waiver = { waivers: [{ commit: 'aaaa1111', reason: 'x' }], malformed: [] };
  const found = { hard: [hardFinding('write_failure')], additive: [additiveFinding('--target-ref')], review: [] };
  const run = (input) => changes.evaluatePullRequest({ touched, fragments: [], ...input });
  assert.deepStrictEqual(run({ touched: [] }).failures, [], 'nothing shipped, nothing needed');
  assert.strictEqual(run({}).missing.fragment, true);
  assert.strictEqual(run({ fragments: [frag('lead')] }).missing.fragment, true, 'a lead is not a change');
  assert.strictEqual(run({ fragments: [frag('docs')] }).missing.fragment, false);
  assert.strictEqual(run({ trailers: waiver }).missing.fragment, false);
  const waived = run({ trailers: waiver, surfaces: found });
  assert.deepStrictEqual(tokens(waived.missing.hard), ['write_failure'], 'the trailer never covers a removal');
  assert.deepStrictEqual(tokens(waived.missing.additive), ['--target-ref'], 'nor an addition');
  assert.match(waived.failures.join('\n'), /never covers a surface change/);
  const changed = run({ fragments: [frag('changed', { summary: 'About `--target-ref`.' })], surfaces: found });
  assert.deepStrictEqual(tokens(changed.missing.additive), ['--target-ref'], 'a changed fragment does not cover an addition');
  const covered = run({ fragments: [breakingNamed()], surfaces: found });
  assert.deepStrictEqual(covered.failures, [], 'a breaking fragment names the removal and covers the addition');
  assert.strictEqual(covered.template, null);
  const invalid = run({ fragments: [{ ...frag('fixed'), errors: ['scope is required'] }] });
  assert.strictEqual(invalid.missing.fragment, false, 'an invalid fragment is reported for its errors, not as missing');
  assert.match(invalid.failures.join('\n'), /: scope is required/);
});

test('evaluatePullRequest: an unreleased fragment the branch edits counts only where it names the item', () => {
  const touched = ['src/skf-setup/SKILL.md'];
  const found = { hard: [hardFinding('write_failure')], additive: [additiveFinding('--target-ref')], review: [] };
  const edited = (fragment) => ({ ...fragment, status: 'M' });
  const run = (input) => changes.evaluatePullRequest({ touched, fragments: [], ...input });
  const fix = run({ fragments: [edited(frag('fixed', {}, 'pending.yaml'))] });
  assert.strictEqual(fix.missing.fragment, true, 'an edited fragment does not stand in for a fragment of its own');
  assert.match(fix.failures.join('\n'), /Editing an unreleased fragment \(changes\/pending\.yaml\) does not count here/);
  assert.strictEqual(run({ fragments: [{ ...frag('fixed'), status: 'A' }] }).missing.fragment, false, 'an added one does');
  const other = run({ fragments: [edited(frag('added', { summary: 'New `--all` flag.' }, 'other.yaml'))], surfaces: found });
  assert.deepStrictEqual(tokens(other.missing.additive), ['--target-ref'], 'an edited added fragment covers only what it names');
  assert.strictEqual(other.missing.fragment, true);
  assert.match(other.failures.join('\n'), /or name `--target-ref` in backticks in changes\/other\.yaml, which it edits/);
  const names = run({
    fragments: [
      edited(frag('added', { summary: 'New `--target-ref` flag.' })),
      edited(frag('breaking', { summary: 'The `write_failure` status is gone.' })),
    ],
    surfaces: found,
  });
  assert.deepStrictEqual(names.failures, [], 'edited fragments that name the removal and the addition cover them');
  const hardOnly = run({ fragments: [edited(breakingNamed())], surfaces: { ...found, additive: [] } });
  assert.deepStrictEqual(hardOnly.failures, [], 'a follow-up that names its removal in a pending breaking fragment passes');
});

test('fragmentTemplate: typed and scoped from the surface changes, else from the files; it fails only on the text to rewrite', () => {
  const parse = (input) => {
    const text = changes.fragmentTemplate(input);
    return { ...changes.parseFragment('changes/t.yaml', text), text };
  };
  const cases = [
    [{ touched: ['src/skf-tool/SKILL.md', 'src/skf-tool/references/a.md'] }, 'fixed', 'skf-tool'],
    [{ touched: ['src/shared/references/x.md', 'src/skf-tool/SKILL.md'] }, 'fixed', 'all workflows'],
    [{ touched: ['tools/cli/skf-cli.js', '.npmignore'] }, 'fixed', 'installer, packaging'],
    [{ touched: ['src/forger/preferences.yaml'] }, 'fixed', 'skf-forger'],
    [{ touched: ['src/skf-a/x.md', 'src/skf-b/x.md', 'src/skf-c/x.md', 'src/skf-d/x.md'] }, 'fixed', 'all workflows'],
    [{ additive: [additiveFinding('--target-ref')], touched: ['src/skf-tool/SKILL.md'] }, 'added', 'skf-update-skill'],
    [{ hard: [hardFinding('write_failure')], additive: [additiveFinding('--all')] }, 'breaking', 'skf-setup, skf-update-skill'],
  ];
  for (const [input, type, scope] of cases) {
    const parsed = parse(input);
    assertOnlyTemplateText(parsed, JSON.stringify(input));
    assert.strictEqual(parsed.data.type, type, JSON.stringify(input));
    assert.strictEqual(parsed.data.scope, scope, JSON.stringify(input));
  }
  const breaking = parse({ hard: [hardFinding('write_failure')], additive: [additiveFinding('--all')] });
  assert.strictEqual(changes.namesToken(breaking, 'write_failure'), true, 'the breaking template names the removed item');
  assert.match(breaking.data.summary, /Adds the flag `--all`/);
  assert.match(parse({ additive: [additiveFinding('--target-ref')] }).data.summary, /^New flag `--target-ref`\./);
});

test('pr: a branch that changes nothing the package ships passes with no fragment', () => {
  const root = makeBranch({
    'docs/guide.md': '# Guide\n',
    'test/test-tool.js': '// a test\n',
    'tools/validate-thing.js': '// a maintainer tool\n',
    '.github/workflows/quality.yaml': 'name: Quality\n',
  });
  const summaryFile = path.join(root, 'summary.md');
  const { status, out } = runPr(root, { GITHUB_STEP_SUMMARY: summaryFile });
  assert.strictEqual(status, 0, out);
  assert.match(out, /Branch: main \(merge base [0-9a-f]{8}\) -> HEAD\nFiles changed in the code the package ships: 0\n/);
  assert.match(out, /Covered surfaces: not compared/);
  assert.match(out, /The branch has the change fragments it needs\./);
  assert.match(fs.readFileSync(summaryFile, 'utf8'), /\*\*Passes\.\*\*[\s\S]*Covered surfaces: not compared/);
});

test('pr: a change under src/, tools/cli/, the npx wrapper or .npmignore fails with no fragment, and prints one to fill in', () => {
  const root = makeBranch({ 'src/skf-tool/references/step-01.md': 'A new step.\n' });
  const { status, out } = runPr(root);
  assert.strictEqual(status, 1, out);
  assert.match(out, /changes the code the package ships \(src\/skf-tool\/references\/step-01\.md\) and adds no change fragment/);
  assert.match(out, /add a `Changelog: none \(<reason>\)` line to one of its commit messages/);
  assert.match(out, /A fragment to fill in; save it as changes\/topic\.yaml:/);
  const template = printedTemplate(out);
  assertOnlyTemplateText(template, out);
  assert.deepStrictEqual([template.data.type, template.data.scope], ['fixed', 'skf-tool']);
  for (const file of ['tools/cli/skf-cli.js', 'tools/skf-npx-wrapper.js', '.npmignore']) {
    const other = runPr(makeBranch({ [file]: 'x\n' }));
    assert.strictEqual(other.status, 1, other.out);
    assert.match(other.out, /adds no change fragment/, file);
    assertOnlyTemplateText(printedTemplate(other.out), file);
  }
});

test('pr: a Changelog: none (<reason>) line passes a change under src/; one with no reason does not', () => {
  const change = { 'src/skf-tool/references/step-01.md': 'Reworded.\n' };
  const ok = runPr(makeBranch(change, { message: 'fix(skf-tool): reword\n\nChangelog: none (wording only)' }));
  assert.strictEqual(ok.status, 0, ok.out);
  assert.match(ok.out, /Changelog: none lines: 1\n {2}commit [0-9a-f]{8}: wording only\n/);
  const empty = runPr(makeBranch(change, { message: 'fix(skf-tool): reword\n\nChangelog: none ()' }));
  assert.strictEqual(empty.status, 1, empty.out);
  assert.match(empty.out, /"Changelog: none \(\)" covers nothing: write `Changelog: none \(<reason>\)`/);
});

test('pr: the Changelog line never covers a removed covered item, and the template is a breaking fragment that names it', () => {
  const root = makeBranch(
    { 'src/shared/scripts/schemas/skf-tool-result-envelope.v1.json': SCHEMA_WITHOUT_WRITE_FAILURE },
    { message: 'refactor: drop a status\n\nChangelog: none (never emitted)' },
  );
  const { status, out } = runPr(root);
  assert.strictEqual(status, 1, out);
  assert.doesNotMatch(out, /adds no change fragment/, 'the line covers the shipped change itself');
  assert.match(
    out,
    /schema enum value `write_failure` removed .*, and no breaking fragment on this branch names `write_failure` in backticks/,
  );
  assert.match(out, /never covers a surface change/);
  const template = printedTemplate(out);
  assertOnlyTemplateText(template, out);
  assert.strictEqual(template.data.type, 'breaking');
  assert.strictEqual(changes.namesToken(template, 'write_failure'), true);
});

test('pr: the Changelog line never covers an added covered item, and the template is an added fragment', () => {
  const root = makeBranch({ 'src/skf-tool/SKILL.md': SKILL_WITH_ALL }, { message: 'feat: all\n\nChangelog: none (internal)' });
  const { status, out } = runPr(root);
  assert.strictEqual(status, 1, out);
  assert.match(out, /skf-tool: flag `--all` added {2}\[NOT COVERED by an added or breaking fragment on this branch]/);
  assert.match(out, /flag `--all` added, and no added or breaking fragment on this branch covers it/);
  const template = printedTemplate(out);
  assertOnlyTemplateText(template, out);
  assert.deepStrictEqual([template.data.type, template.data.scope], ['added', 'skf-tool']);
  assert.match(template.data.summary, /`--all`/);
});

test('pr: a breaking fragment that names the removed item passes; one that does not fails and is named', () => {
  const schema = { 'src/shared/scripts/schemas/skf-tool-result-envelope.v1.json': SCHEMA_WITHOUT_WRITE_FAILURE };
  const ok = runPr(makeBranch({ ...schema, 'changes/drop-status.yaml': DROP_STATUS }));
  assert.strictEqual(ok.status, 0, ok.out);
  assert.match(ok.out, /`write_failure` removed .* {2}\[named in changes\/drop-status\.yaml]/);
  const unnamed = DROP_STATUS.replace('The `write_failure` status', 'The write_failure status');
  const bad = runPr(makeBranch({ ...schema, 'changes/drop-status.yaml': unnamed }));
  assert.strictEqual(bad.status, 1, bad.out);
  assert.match(bad.out, /names `write_failure` in backticks: name it in changes\/drop-status\.yaml, or add a breaking fragment/);
});

test('pr: an added fragment covers an addition; a fixed one does not', () => {
  const ok = runPr(makeBranch({ 'src/skf-tool/SKILL.md': SKILL_WITH_ALL, 'changes/all-flag.yaml': ALL_FLAG }));
  assert.strictEqual(ok.status, 0, ok.out);
  assert.match(ok.out, /flag `--all` added {2}\[covered by changes\/all-flag\.yaml]/);
  const fixed = runPr(makeBranch({ 'src/skf-tool/SKILL.md': SKILL_WITH_ALL, 'changes/all-flag.yaml': SMALL_FIX }));
  assert.strictEqual(fixed.status, 1, fixed.out);
  assert.doesNotMatch(fixed.out, /adds no change fragment/);
  assert.match(fixed.out, /flag `--all` added, and no added or breaking fragment on this branch covers it/);
  assert.strictEqual(printedTemplate(fixed.out).data.type, 'added');
});

/** TEMP_SCHEMA with the status enum `values`. */
function schemaWith(values) {
  return JSON.stringify(
    { type: 'object', properties: { tool_setup: { type: 'object', properties: { status: { enum: values } } } } },
    null,
    2,
  );
}

/**
 * makeRepo()'s repository, where main adds the status `timed_out` after
 * v1.0.0 (and tags that commit `prerelease`, when given), with a branch off
 * main and `files` committed on it with `message`: v1.0.0, the last stable
 * tag, holds `write_failure` and not `timed_out`.
 */
function makeUnreleasedBranch(files, { message = 'change', prerelease = null } = {}) {
  const root = makeRepo();
  write(root, {
    [SCHEMA_FILE]: schemaWith(['success', 'write_failure', 'blocked', 'timed_out']),
    'changes/timed-out.yaml': 'type: added\nscope: skf-tool\nsummary: New `timed_out` status.\n',
  });
  commitAll(root, 'feat: add timed_out');
  if (prerelease) git(root, ['tag', '-a', prerelease, '-m', prerelease]);
  git(root, ['checkout', '-q', '-b', 'feat/topic']);
  write(root, files);
  commitAll(root, message);
  return root;
}

const NONE_LINE = 'fix(skf-tool): drop a status\n\nChangelog: none (the status was never released)';

test('pr: removing a covered item the last stable tag never held needs no breaking fragment, and is listed apart', () => {
  const root = makeUnreleasedBranch({ [SCHEMA_FILE]: schemaWith(['success', 'write_failure', 'blocked']) }, { message: NONE_LINE });
  const summaryFile = path.join(root, 'summary.md');
  const { status, out } = runPr(root, { GITHUB_STEP_SUMMARY: summaryFile });
  assert.strictEqual(status, 0, out);
  assert.match(out, /\n {2}hard: 0\n/);
  assert.match(
    out,
    /never released \(removing them takes nothing from v1\.0\.0, so it needs no breaking fragment\): 1\n {4}- skf-tool: schema enum value `timed_out` removed /,
  );
  assert.match(out, /The branch has the change fragments it needs\./);
  assert.match(
    fs.readFileSync(summaryFile, 'utf8'),
    /Never released \(removing them takes nothing from `v1\.0\.0`[^\n]*\n\n- skf-tool: schema enum value `timed_out` removed/,
  );
});

test('pr: removing or renaming a covered item the last stable tag holds still needs a breaking fragment that names it', () => {
  const both = makeUnreleasedBranch({ [SCHEMA_FILE]: schemaWith(['success', 'blocked']) }, { message: NONE_LINE });
  const removed = runPr(both);
  assert.strictEqual(removed.status, 1, removed.out);
  assert.match(
    removed.out,
    /\n {2}hard: 1\n {4}- skf-tool: schema enum value `write_failure` removed .* {2}\[NOT NAMED in a breaking fragment/,
  );
  assert.match(removed.out, /never released [^\n]*: 1\n {4}- skf-tool: schema enum value `timed_out` removed/);
  assert.match(removed.out, /no breaking fragment on this branch names `write_failure` in backticks/);
  assert.doesNotMatch(removed.out, /names `timed_out` in backticks/);
  const renamed = runPr(
    makeUnreleasedBranch(
      { [SCHEMA_FILE]: schemaWith(['success', 'write_failed', 'blocked', 'timed_out']), 'changes/write-failed.yaml': ALL_FLAG },
      { message: 'fix(skf-tool): rename a status' },
    ),
  );
  assert.strictEqual(renamed.status, 1, renamed.out);
  assert.match(renamed.out, /no breaking fragment on this branch names `write_failure` in backticks/);
  assert.doesNotMatch(renamed.out, /never released/);
  const named = runPr(
    makeUnreleasedBranch({
      [SCHEMA_FILE]: schemaWith(['success', 'write_failed', 'blocked', 'timed_out']),
      'changes/drop-status.yaml': DROP_STATUS.replace('is gone.', 'is now `write_failed`.'),
    }),
  );
  assert.strictEqual(named.status, 0, named.out);
});

test('pr: renaming a never-released item still needs an added fragment for the new name', () => {
  const values = ['success', 'write_failure', 'blocked', 'time_out'];
  const bare = runPr(makeUnreleasedBranch({ [SCHEMA_FILE]: schemaWith(values) }, { message: NONE_LINE }));
  assert.strictEqual(bare.status, 1, bare.out);
  assert.match(bare.out, /schema enum value `time_out` added \([^)]*\), and no added or breaking fragment on this branch covers it/);
  assert.match(bare.out, /never released [^\n]*: 1\n {4}- skf-tool: schema enum value `timed_out` removed/);
  assert.doesNotMatch(bare.out, /names `timed_out` in backticks/);
  const edited = runPr(
    makeUnreleasedBranch({
      [SCHEMA_FILE]: schemaWith(values),
      'changes/timed-out.yaml': 'type: added\nscope: skf-tool\nsummary: New `time_out` status.\n',
    }),
  );
  assert.strictEqual(edited.status, 0, edited.out);
  assert.match(edited.out, /`time_out` added .* {2}\[covered by changes\/timed-out\.yaml]/);
});

test('pr: the stable tag is the last one without a prerelease suffix, so an item only a prerelease shipped counts as never released', () => {
  const root = makeUnreleasedBranch(
    { [SCHEMA_FILE]: schemaWith(['success', 'write_failure', 'blocked']) },
    { message: NONE_LINE, prerelease: 'v1.1.0-rc.1' },
  );
  assert.strictEqual(git(root, ['describe', '--tags', '--abbrev=0', 'main']).trim(), 'v1.1.0-rc.1', 'the newest tag is the prerelease');
  assert.strictEqual(surfaces.lastStableTag(root, 'main'), 'v1.0.0');
  const { status, out } = runPr(root);
  assert.strictEqual(status, 0, out);
  assert.match(
    out,
    /never released \(removing them takes nothing from v1\.0\.0[^\n]*: 1\n {4}- skf-tool: schema enum value `timed_out` removed/,
  );
  assert.doesNotMatch(out, /v1\.1\.0-rc\.1/);
});

/**
 * makeRepo()'s repository with `base` in its v1.0.0 commit and `main`
 * committed on main after the tag, with a branch off main and `files`
 * committed on it with `message`.
 */
function makeHistory({ base = {}, main, files, message = NONE_LINE }) {
  const root = makeRepo({ files: base });
  write(root, main);
  commitAll(root, 'feat: a change on main since v1.0.0');
  git(root, ['checkout', '-q', '-b', 'feat/topic']);
  write(root, files);
  commitAll(root, message);
  return root;
}

/** A schema object with these `properties`. */
function schemaOf(properties) {
  return JSON.stringify({ type: 'object', properties }, null, 2);
}

/** `properties`' `name`, an object with these properties. */
function objectOf(properties) {
  return { type: 'object', properties };
}

test('pr: a released item stays hard when main has added a same-named item of its kind elsewhere in its schema since the tag', () => {
  // The name is still in the schema, but the diff from the tag judges it by its place.
  const withOutcome = (status) =>
    schemaOf({ tool_setup: objectOf({ status: { enum: status } }), result: objectOf({ outcome: { enum: ['ok', 'write_failure'] } }) });
  const withReport = (setup) => schemaOf({ tool_setup: objectOf(setup), report: objectOf({ path: { type: 'string' } }) });
  const cases = [
    {
      name: 'null dropped from a released nullable enum, after main added another nullable enum',
      base: { [SCHEMA_FILE]: schemaOf({ drift_score: { enum: [null, 'low', 'high'] } }) },
      main: {
        [SCHEMA_FILE]: schemaOf({ drift_score: { enum: [null, 'low', 'high'] }, mode: { enum: [null, 'quick'] } }),
        'changes/mode.yaml': 'type: added\nscope: skf-tool\nsummary: New `mode` field.\n',
      },
      files: { [SCHEMA_FILE]: schemaOf({ drift_score: { enum: ['low', 'high'] }, mode: { enum: [null, 'quick'] } }) },
      removed: 'schema enum value `null` removed \\([^)]*drift_score\\)',
    },
    {
      name: 'a released enum value removed, after main added the same value to another enum',
      main: {
        [SCHEMA_FILE]: withOutcome(['success', 'write_failure', 'blocked']),
        'changes/outcome.yaml': 'type: added\nscope: skf-tool\nsummary: New `outcome` field.\n',
      },
      files: { [SCHEMA_FILE]: withOutcome(['success', 'blocked']) },
      removed: 'schema enum value `write_failure` removed \\([^)]*tool_setup[^)]*\\)',
    },
    {
      name: 'a released property removed, after main added a property of the same name elsewhere',
      base: { [SCHEMA_FILE]: schemaOf({ tool_setup: objectOf({ path: { type: 'string' } }) }) },
      main: {
        [SCHEMA_FILE]: withReport({ path: { type: 'string' } }),
        'changes/report.yaml': 'type: added\nscope: skf-tool\nsummary: New `report` field.\n',
      },
      files: { [SCHEMA_FILE]: withReport({}) },
      removed: 'schema property `path` removed \\([^)]*tool_setup[^)]*\\)',
    },
  ];
  for (const { name, base, main, files, removed } of cases) {
    const { status, out } = runPr(makeHistory({ base, main, files }));
    assert.strictEqual(status, 1, `${name}:\n${out}`);
    assert.match(
      out,
      new RegExp(`\\n {2}hard: 1\\n {4}- skf-tool: ${removed}.* {2}\\[NOT NAMED in a breaking fragment`),
      `${name}:\n${out}`,
    );
    assert.doesNotMatch(out, /\n {2}never released/, `${name}:\n${out}`);
  }
});

test('pr: a released item the branch removes stays hard after main changed its workflow, pointer or layout', () => {
  const UP_SCHEMA = 'src/shared/scripts/schemas/skf-up-result-envelope.v1.json';
  const cases = [
    {
      // The tag's skf-up schema belongs to skf-up-skill; with skf-up-stack-skill added it is shared.
      name: 'the workflow left out',
      base: { [UP_SCHEMA]: schemaWith(['success', 'partial']), 'src/skf-up-skill/SKILL.md': '# Up\n' },
      main: {
        'src/skf-up-stack-skill/SKILL.md': '# Up stack\n',
        'changes/up-stack.yaml': 'type: added\nscope: skf-up-stack-skill\nsummary: New workflow.\n',
      },
      files: { [UP_SCHEMA]: schemaWith(['success']) },
      removed: '- shared: schema enum value `partial` removed',
    },
    {
      name: 'the pointer left out',
      main: { [SCHEMA_FILE]: schemaOf({ setup: objectOf({ status: { enum: ['success', 'write_failure', 'blocked'] } }) }) },
      files: { [SCHEMA_FILE]: schemaOf({ setup: objectOf({ status: { enum: ['success', 'blocked'] } }) }) },
      removed: '- skf-tool: schema enum value `write_failure` removed \\([^)]*#/properties/setup/',
    },
    {
      name: 'the path left out',
      main: {
        [SCHEMA_FILE]: null,
        'src/skf-tool/SKILL.md': null,
        'skills/bmod-skf/bmod.toml': '[bmod]\ncode = "skf"\nversion = "1.0.0"\nupdate_source = "github:example/tool"\n',
        'skills/bmod-skf/scripts/schemas/skf-tool-result-envelope.v1.json': TEMP_SCHEMA,
        'skills/skf-tool/SKILL.md': '# Tool\n',
      },
      files: { 'skills/bmod-skf/scripts/schemas/skf-tool-result-envelope.v1.json': SCHEMA_WITHOUT_WRITE_FAILURE },
      removed: '- skf-tool: schema enum value `write_failure` removed',
    },
  ];
  for (const { name, base, main, files, removed } of cases) {
    const { status, out } = runPr(makeHistory({ base, main, files }));
    assert.strictEqual(status, 1, `${name}:\n${out}`);
    assert.match(out, new RegExp(`\\n {2}hard: 1\\n {4}${removed}.* {2}\\[NOT NAMED in a breaking fragment`), `${name}:\n${out}`);
    assert.doesNotMatch(out, /\n {2}never released/, `${name}:\n${out}`);
  }
});

test('pr: a never-released item is set aside when a released item of another kind shares its name', () => {
  const setup = (extra) => schemaOf({ tool_setup: objectOf({ status: { enum: ['success', 'mode_x'] }, ...extra }) });
  const { status, out } = runPr(
    makeHistory({
      base: { [SCHEMA_FILE]: setup({}) },
      main: {
        [SCHEMA_FILE]: setup({ mode_x: { type: 'string' } }),
        'changes/mode-x.yaml': 'type: added\nscope: skf-tool\nsummary: New `mode_x` field.\n',
      },
      files: { [SCHEMA_FILE]: setup({}) },
    }),
  );
  assert.strictEqual(status, 0, out);
  assert.match(out, /\n {2}hard: 0\n/);
  assert.match(out, /never released [^\n]*: 1\n {4}- skf-tool: schema property `mode_x` removed/);
  // Also when the branch removes the released namesake: that one is hard, and the new one is not.
  const both = runPr(
    makeHistory({
      base: { [SCHEMA_FILE]: setup({}) },
      main: { [SCHEMA_FILE]: setup({ mode_x: { type: 'string' } }), 'README.md': 'x\n' },
      files: { [SCHEMA_FILE]: schemaOf({ tool_setup: objectOf({ status: { enum: ['success'] } }) }) },
    }),
  );
  assert.strictEqual(both.status, 1, both.out);
  assert.match(both.out, /\n {2}hard: 1\n {4}- skf-tool: schema enum value `mode_x` removed/);
  assert.match(both.out, /never released [^\n]*: 1\n {4}- skf-tool: schema property `mode_x` removed/);
});

/** The names pr calls hard on `root`, by the kind of change, and whether the release gate passes a minor. */
function prAndGate(root) {
  const { status, out } = runPr(root);
  const hard = /\n {2}hard: \d+\n((?: {4}- [^\n]*\n)*)/.exec(out)[1];
  const gate = runTool(CHANGES_TOOL, ['gate', '--bump', 'minor', '--root', root]);
  return { status, out, hard: [...hard.matchAll(/`([^`]+)` (?:removed|renamed|raised|left)/g)].map((match) => match[1]), gate };
}

test('pr: renaming or moving a never-released field takes nothing from a user, whatever released names it shares, and the gate agrees', () => {
  const released = {
    status: { enum: ['success', 'failed'] },
    error: objectOf({ reason: { type: 'string' }, path: { type: 'string' } }),
  };
  const claims = objectOf({ status: { enum: ['success', 'failed'] }, reason: { type: 'string' } });
  const cases = [
    { name: 'renamed', main: { claims }, files: { claims_judge: claims } },
    { name: 'deleted', main: { claims }, files: {} },
    {
      name: 'moved to its right place',
      main: { summary: objectOf({ path: { type: 'string' } }), outputs: objectOf({}) },
      files: { summary: objectOf({}), outputs: objectOf({ path: { type: 'string' } }) },
    },
  ];
  for (const { name, main, files } of cases) {
    const added = (fields) => `type: added\nscope: skf-tool\nsummary: New fields, ${fields}.\n`;
    const root = makeHistory({
      base: { [SCHEMA_FILE]: schemaOf(released) },
      main: { [SCHEMA_FILE]: schemaOf({ ...released, ...main }), 'changes/fields.yaml': added('first try') },
      files: { [SCHEMA_FILE]: schemaOf({ ...released, ...files }), 'changes/more.yaml': added('second try') },
    });
    const { status, out, gate } = prAndGate(root);
    assert.strictEqual(status, 0, `${name}:\n${out}`);
    assert.match(out, /\n {2}hard: 0\n/, name);
    const [, apart] = /\n {2}never released [^\n]*\n((?: {4}- [^\n]*\n)+)/.exec(out);
    assert.match(
      apart,
      /^(?: {4}- skf-tool: schema (?:enum value|property) `\w+` removed \([^)]*\)\n)+$/,
      `${name}: no more than the item`,
    );
    assert.strictEqual(gate.status, 0, `${name}:\n${gate.out}`);
  }
});

test('pr: a never-released schema file takes another name with nothing asked', () => {
  const first = 'src/shared/scripts/schemas/skf-first.v1.json';
  const root = makeHistory({
    main: { [first]: TEMP_SCHEMA, 'changes/first.yaml': 'type: added\nscope: skf-tool\nsummary: A schema.\n' },
    files: {
      [first]: null,
      [first.replace('first', 'second')]: TEMP_SCHEMA,
      'changes/second.yaml': 'type: added\nscope: skf-tool\nsummary: A schema.\n',
    },
  });
  const { status, out, gate } = prAndGate(root);
  assert.strictEqual(status, 0, out);
  assert.match(out, /\n {2}never released [^\n]*: 5\n/);
  assert.strictEqual(gate.status, 0, gate.out);
});

const toolSkill = (row, prose = '') => `# Tool\n\n| Aspect | Detail |\n|---|---|\n| **Flags** | ${row} |\n\n${prose}\n`;
const ROW = '`--headless` / `-H` (skip prompts); `--dry-run` (write nothing)';

test('pr: a removed flag the last stable tag names only outside the flag rows is listed apart and fails nothing', () => {
  const init = 'src/skf-tool/references/init.md';
  const cases = [
    { name: 'named in a step file of the same workflow', where: init, text: 'Pass `--all` to do it.\n', uncovered: true },
    { name: 'named by another workflow only', where: 'src/skf-other/references/init.md', text: 'Pass `--all` to do it.\n' },
    { name: "named only in another program's command", where: init, text: '```bash\ngit fetch --all\n```\n' },
  ];
  for (const { name, where, text, uncovered = false } of cases) {
    const root = makeHistory({
      base: { 'src/skf-tool/SKILL.md': toolSkill(ROW), [where]: text },
      main: { 'src/skf-tool/SKILL.md': toolSkill(`${ROW}; \`--all\` (every skill)`), 'changes/all-flag.yaml': ALL_FLAG },
      files: { 'src/skf-tool/SKILL.md': toolSkill(ROW), [where]: null },
    });
    const summaryFile = path.join(root, 'summary.md');
    const { status, out } = runPr(root, { GITHUB_STEP_SUMMARY: summaryFile });
    assert.strictEqual(status, 0, `${name}:\n${out}`);
    assert.match(out, /\n {2}hard: 0\n/, name);
    if (uncovered) {
      assert.match(
        out,
        /\n {2}not covered \(v1\.0\.0 names them only outside the flag rows, which the contract does not cover: decide whether each one needs a note\): 1\n {4}- skf-tool: flag `--all` removed\n/,
        name,
      );
      assert.doesNotMatch(out, /\n {2}never released/, name);
      assert.match(
        fs.readFileSync(summaryFile, 'utf8'),
        /\nNot covered \(`v1\.0\.0` names them only outside the flag rows[^\n]*\):\n\n- skf-tool: flag `--all` removed\n/,
      );
    } else {
      assert.match(out, /never released [^\n]*: 1\n {4}- skf-tool: flag `--all` removed\n/, name);
      assert.doesNotMatch(out, /\n {2}not covered/, name);
    }
  }
});

test("pr: another workflow's flag row does not make a flag released, and the workflow's old name counts as its own", () => {
  const init = 'references/init.md';
  const cases = [
    {
      name: 'a row of another workflow holds the name',
      base: { 'src/skf-tool/SKILL.md': toolSkill(ROW), 'src/skf-other/SKILL.md': toolSkill('`--all` (every skill)') },
      main: { 'src/skf-tool/SKILL.md': toolSkill(`${ROW}; \`--all\` (every skill)`) },
      files: { 'src/skf-tool/SKILL.md': toolSkill(ROW) },
      workflow: 'skf-tool',
    },
    {
      // The one rename the tool knows without a retired.toml.
      name: 'the tag names the flag under the old name of the workflow',
      base: { 'src/skf-setup/SKILL.md': toolSkill(ROW) },
      main: {
        'src/skf-setup/SKILL.md': null,
        [`src/skf-setup/${init}`]: null,
        'src/skf-init-forge/SKILL.md': toolSkill(`${ROW}; \`--all\` (every skill)`),
      },
      files: { 'src/skf-init-forge/SKILL.md': toolSkill(ROW) },
      workflow: 'skf-init-forge',
      old: 'skf-setup',
    },
  ];
  for (const { name, base, main, files, workflow, old = workflow } of cases) {
    const root = makeHistory({
      base: { ...base, [`src/${old}/${init}`]: 'Pass `--all` to do it.\n' },
      main: { ...main, 'changes/all-flag.yaml': ALL_FLAG },
      files: { ...files, [`src/${workflow}/${init}`]: 'Nothing to pass.\n' },
    });
    const { status, out } = runPr(root);
    assert.strictEqual(status, 0, `${name}:\n${out}`);
    assert.match(out, new RegExp(`\\n {2}not covered \\(v1\\.0\\.0 [^\\n]*: 1\\n {4}- ${workflow}: flag \`--all\` removed\\n`), name);
    assert.doesNotMatch(out, /\n {2}never released/, name);
  }
});

// What pr adds to a finding that its own diff does not show as hard.
const LATE = '; only the diff from v1.0.0 shows it, because part of the change was made before this branch';

test('pr: a released name that main moved and the branch then drops is hard, as the gate says', () => {
  const init = 'src/skf-tool/references/init.md';
  const status = (schema, more = {}) => JSON.stringify({ properties: { status: schema }, ...more });
  const values = ['success', 'write_failure'];
  const consts = (list) => ({ oneOf: list.map((value) => ({ const: value })) });
  const cases = [
    {
      name: 'behind a $ref',
      base: { [SCHEMA_FILE]: status({ enum: values }) },
      main: { [SCHEMA_FILE]: status({ $ref: '#/$defs/s' }, { $defs: { s: { enum: values } } }) },
      files: { [SCHEMA_FILE]: status({ $ref: '#/$defs/s' }, { $defs: { s: { enum: ['success'] } } }) },
      hard: 'write_failure',
    },
    {
      // Neither of these is in the branch's own diff: const is no item, and a flag outside the rows is none.
      name: 'to a const',
      base: { [SCHEMA_FILE]: status({ enum: values }) },
      main: { [SCHEMA_FILE]: status(consts(values)) },
      files: { [SCHEMA_FILE]: status(consts(['success'])) },
      hard: 'write_failure',
      late: true,
    },
    {
      name: 'a flag out of its row',
      main: { 'src/skf-tool/SKILL.md': toolSkill('`--headless` / `-H` (skip prompts)'), [init]: 'Pass `--dry-run` to write nothing.\n' },
      files: { [init]: null },
      hard: '--dry-run',
      late: true,
    },
  ];
  for (const { name, base, main, files, hard, late = false } of cases) {
    const found = prAndGate(makeHistory({ base, main: { ...main, 'README.md': 'x\n' }, files }));
    assert.strictEqual(found.status, 1, `${name}:\n${found.out}`);
    assert.deepStrictEqual(found.hard, [hard], name);
    assert.strictEqual(found.out.includes(LATE), late, `${name}:\n${found.out}`);
    assert.match(found.out, new RegExp(`no breaking fragment on this branch names \`${hard}\` in backticks`), name);
    assert.strictEqual(found.gate.status, 1, `${name}:\n${found.gate.out}`);
  }
});

test('pr: a flag renamed over two pull requests is hard in the second, in either order, as the gate says', () => {
  const tool = 'src/skf-tool/SKILL.md';
  const init = { 'src/skf-tool/references/init.md': 'Pass `--dry-run` to write nothing.\n' };
  const one = '`--headless` / `-H` (skip prompts)';
  const fragment = (type, text) => `type: ${type}\nscope: skf-tool\nsummary: ${text}\n`;
  const added = { 'changes/silent.yaml': fragment('added', 'New `--silent` flag.') };
  const moved = { 'changes/row.yaml': fragment('fixed', 'The row is shorter.') };
  const cases = [
    {
      name: 'the new name first',
      main: { [tool]: toolSkill(`${ROW}; \`--silent\` (write nothing)`), ...added },
      files: { [tool]: toolSkill(`${one}; \`--silent\` (write nothing)`), ...moved },
    },
    {
      name: 'the old name first',
      main: { [tool]: toolSkill(one), ...moved },
      files: { [tool]: toolSkill(`${one}; \`--silent\` (write nothing)`), ...added },
    },
  ];
  for (const { name, main, files } of cases) {
    const found = prAndGate(makeHistory({ base: init, main, files }));
    assert.strictEqual(found.status, 1, `${name}:\n${found.out}`);
    assert.match(
      found.out,
      /\n {2}hard: 1\n {4}- skf-tool: flag `--dry-run` left every flag row as `--silent` entered one, a possible rename [^\n]*\[NOT NAMED/,
      name,
    );
    assert.ok(found.out.includes(LATE), name);
    assert.strictEqual(found.gate.status, 1, `${name}:\n${found.gate.out}`);
    // With the old name in a breaking fragment, both let it through.
    const told = {
      'changes/quiet.yaml': `${fragment('breaking', 'The flag `--dry-run` is now `--silent`.')}migration: Pass \`--silent\`.\n`,
    };
    const root = makeHistory({ base: init, main, files: { ...files, ...told } });
    const passes = runPr(root);
    assert.strictEqual(passes.status, 0, `${name}:\n${passes.out}`);
    const gate = runTool(CHANGES_TOOL, ['gate', '--bump', 'major', '--root', root]);
    assert.strictEqual(gate.status, 0, `${name}:\n${gate.out}`);
  }
});

test('pr: a workflow renamed over two pull requests is hard in the second, and its flags are not called uncovered', () => {
  // main holds the copy under the new name (the one rename the tool knows without a retired.toml), and the branch deletes the old one.
  const history = (files) =>
    makeHistory({
      base: { 'src/skf-setup/SKILL.md': toolSkill(ROW) },
      main: {
        'src/skf-init-forge/SKILL.md': toolSkill(ROW),
        'changes/init-forge.yaml': 'type: added\nscope: skf-init-forge\nsummary: New `skf-init-forge`.\n',
      },
      files: { 'src/skf-setup/SKILL.md': null, ...files },
    });
  const found = prAndGate(history({ 'changes/clean.yaml': 'type: changed\nscope: skf-init-forge\nsummary: One folder less.\n' }));
  assert.strictEqual(found.status, 1, found.out);
  assert.deepStrictEqual(found.hard.sort(), ['--dry-run', '--headless', '-H', 'skf-setup']);
  assert.ok(found.out.includes(`skf-setup: workflow \`skf-setup\` renamed to \`skf-init-forge\`${LATE}`), found.out);
  assert.doesNotMatch(found.out, /\n {2}(?:not covered|never released)/);
  assert.strictEqual(found.gate.status, 1, found.gate.out);
  assert.match(found.gate.out, /no breaking fragment names `skf-setup`/);
  // The template names each of them, and a fragment that does passes both.
  const { data } = printedTemplate(found.out);
  const told = history({
    'changes/told.yaml': `type: breaking\nscope: ${data.scope}\nsummary: Here ${found.hard.map((name) => `\`${name}\``).join(', ')} moved.\nmigration: Call \`skf-init-forge\`.\n`,
  });
  const passes = runPr(told);
  assert.strictEqual(passes.status, 0, passes.out);
  const gate = runTool(CHANGES_TOOL, ['gate', '--bump', 'major', '--root', told]);
  assert.strictEqual(gate.status, 0, gate.out);
});

test('pr: a removal a pending breaking fragment already names asks to extend that fragment, with no template for a second one', () => {
  const init = 'src/skf-tool/references/init.md';
  const announced = 'type: breaking\nscope: skf-tool\nsummary: The flag `--dry-run` is gone.\nmigration: Drop it.\n';
  const history = (files, pending = announced, message = NONE_LINE) =>
    makeHistory({
      base: { [init]: 'Pass `--dry-run` to write nothing.\n' },
      main: { 'src/skf-tool/SKILL.md': toolSkill('`--headless` / `-H` (skip prompts)'), 'changes/dry-run.yaml': pending },
      files: { [init]: 'Nothing to pass.\n', ...files },
      message,
    });
  const fix = { 'changes/tidy.yaml': 'type: fixed\nscope: skf-tool\nsummary: A step no longer names an old flag.\n' };
  const asked = runPr(history(fix));
  assert.strictEqual(asked.status, 1, asked.out);
  assert.match(
    asked.out,
    /no breaking fragment on this branch names `--dry-run` in backticks: changes\/dry-run\.yaml, not released yet, already names it, so extend that fragment on this branch [^\n]*, and add no second one\./,
  );
  assert.doesNotMatch(asked.out, /A fragment to fill in|add a breaking fragment/);
  // Doing so passes, and needs no other fragment.
  const extended = runPr(history({ 'changes/dry-run.yaml': announced.replace('Drop it.', 'Drop it, since no step reads it.') }));
  assert.strictEqual(extended.status, 0, extended.out);
  // With neither a fragment nor a Changelog line, the template is for the change itself and leaves the flag out.
  const bare = runPr(history({}, announced, 'fix: a step'));
  assert.match(bare.out, /extend that fragment on this branch/);
  assert.strictEqual(printedTemplate(bare.out).data.type, 'fixed');
  // Neither a released fragment that names the flag nor the branch's copy of it is one to extend.
  const copied = runPr(
    makeHistory({
      base: { [init]: 'Pass `--dry-run` to write nothing.\n', 'changes/old.yaml': announced },
      main: { 'src/skf-tool/SKILL.md': toolSkill('`--headless` / `-H` (skip prompts)') },
      files: { [init]: 'Nothing to pass.\n', 'changes/copy.yaml': announced },
    }),
  );
  assert.match(copied.out, /names `--dry-run` in backticks: add a breaking fragment that says what changed/);
  // A pending fragment that is not breaking, or does not name the flag, changes nothing.
  for (const pending of [
    announced.replace('flag `--dry-run`', 'old flag'),
    'type: changed\nscope: skf-tool\nsummary: The flag `--dry-run` left the row.\n',
  ]) {
    const other = runPr(history(fix, pending));
    assert.match(other.out, /names `--dry-run` in backticks: add a breaking fragment that says what changed/);
    assert.strictEqual(printedTemplate(other.out).data.type, 'breaking');
  }
});

test('pr: a removal main already made is not asked of a branch that did not make it', () => {
  const found = prAndGate(
    makeHistory({
      main: { [SCHEMA_FILE]: SCHEMA_WITHOUT_WRITE_FAILURE, 'changes/drop-status.yaml': DROP_STATUS },
      files: { 'src/skf-tool/references/step-01.md': 'x\n' },
    }),
  );
  assert.strictEqual(found.status, 0, found.out);
  assert.deepStrictEqual(found.hard, []);
  assert.match(found.gate.out, /write_failure/, 'the gate still holds it');
});

test('pr: a removed flag the last stable tag holds in a flag row stays hard, named outside the rows too or not', () => {
  const init = 'src/skf-tool/references/init.md';
  for (const base of [{}, { [init]: 'Pass `--dry-run` to write nothing.\n' }]) {
    const { status, out } = runPr(
      makeHistory({
        base,
        main: { 'README.md': '# Tool\n' },
        files: { 'src/skf-tool/SKILL.md': toolSkill('`--headless` / `-H` (skip prompts)'), [init]: null },
      }),
    );
    assert.strictEqual(status, 1, out);
    assert.match(out, /\n {2}hard: 1\n {4}- skf-tool: flag `--dry-run` removed {2}\[NOT NAMED in a breaking fragment/);
    assert.doesNotMatch(out, /\n {2}(?:not covered|never released)/);
  }
});

test('a flag named only outside the flag rows is no surface: it changes between two releases with nothing asked', () => {
  const init = 'src/skf-tool/references/init.md';
  const base = { 'src/skf-tool/SKILL.md': toolSkill(ROW), [init]: 'Pass `--judge-claims` to run the judge.\n' };
  for (const text of ['Nothing to pass.\n', 'Pass `--claims-judge` to run the judge.\n']) {
    const root = makeRepo({ files: base });
    git(root, ['checkout', '-q', '-b', 'feat/topic']);
    write(root, { [init]: text, 'changes/judge.yaml': 'type: fixed\nscope: skf-tool\nsummary: A fix.\n' });
    commitAll(root, 'fix: the judge flag');
    const pr = runPr(root);
    assert.strictEqual(pr.status, 0, pr.out);
    assert.match(pr.out, /\n {2}hard: 0\n {2}additive: 0\n {2}review: 0\n/);
    const gate = runTool(CHANGES_TOOL, ['gate', '--bump', 'patch', '--root', root]);
    assert.strictEqual(gate.status, 0, gate.out);
  }
});

test('setAsideUnreleasedRemovals: only removals are set aside, and only with a stable tag', () => {
  const root = makeHistory({ main: { 'README.md': 'x\n' }, files: { [SCHEMA_FILE]: SCHEMA_WITHOUT_WRITE_FAILURE } });
  const finding = (kind, change, token) => ({
    group: 'hard',
    kind,
    change,
    workflow: 'skf-tool',
    token,
    text: `${kind} ${token} ${change}`,
  });
  const hard = [
    finding('schema-enum', 'removed', 'never_shipped'),
    finding('schema-enum', 'removed', 'write_failure'),
    finding('tool-minimum', 'added', 'ast-grep'),
    finding('tool-minimum', 'raised', 'uv'),
    finding('flag', 'possible-rename', '--old'),
    finding('workflow', 'renamed', 'skf-old'),
  ];
  const found = { hard, additive: [], review: [] };
  const split = changes.setAsideUnreleasedRemovals(root, 'v1.0.0', found, 'main');
  assert.deepStrictEqual(tokens(split.unreleased), ['never_shipped']);
  assert.deepStrictEqual(split.uncovered, []);
  assert.deepStrictEqual(tokens(split.surfaces.hard), ['--old', 'ast-grep', 'skf-old', 'uv', 'write_failure'], 'the rest stays');
  const untouched = { surfaces: found, unreleased: [], uncovered: [] };
  assert.deepStrictEqual(changes.setAsideUnreleasedRemovals(root, null, found, 'main'), untouched, 'no tag, no change');
  assert.deepStrictEqual(changes.setAsideUnreleasedRemovals(root, 'v1.0.0', null, 'main'), { ...untouched, surfaces: null });
});

test('pr: the release branch (release/bot/*) of this repository passes with a note; from a fork or an unknown repository it is checked', () => {
  const root = makeBranch({ 'src/skf-tool/references/step-01.md': 'x\n' }, { name: 'release/bot/v1.0.1-42' });
  const head = 'release/bot/v1.0.1-42';
  const summaryFile = path.join(root, 'summary.md');
  const bot = runPr(root, {
    GITHUB_HEAD_REF: head,
    PR_HEAD_REPO: 'example/tool',
    GITHUB_REPOSITORY: 'example/tool',
    GITHUB_STEP_SUMMARY: summaryFile,
  });
  assert.strictEqual(bot.status, 0, bot.out);
  assert.match(bot.out, /release\/bot\/v1\.0\.1-42 is the release branch of release\.yaml/);
  assert.match(bot.out, /moves the docs' install commands to the new tag when it is a stable one/);
  assert.match(fs.readFileSync(summaryFile, 'utf8'), /### Change fragments for this pull request\n\n\*\*Passes\.\*\* /);
  const fork = runPr(root, { GITHUB_HEAD_REF: head, PR_HEAD_REPO: 'someone/tool', GITHUB_REPOSITORY: 'example/tool' });
  assert.strictEqual(fork.status, 1, fork.out);
  assert.match(fork.out, /comes from someone\/tool, not example\/tool, so it is checked like any other branch/);
  assert.match(fork.out, /adds no change fragment/);
  const unknown = [
    [{ PR_HEAD_REPO: '', GITHUB_REPOSITORY: 'example/tool' }, /PR_HEAD_REPO does not say which repository it comes from/],
    [{ PR_HEAD_REPO: 'someone/tool' }, /GITHUB_REPOSITORY is not set/],
    [{}, /PR_HEAD_REPO does not say which repository it comes from/],
  ];
  for (const [env, note] of unknown) {
    const run = runPr(root, { GITHUB_HEAD_REF: head, ...env });
    assert.strictEqual(run.status, 1, run.out);
    assert.match(run.out, note);
    assert.match(run.out, /so it is checked like any other branch/);
    assert.doesNotMatch(run.out, /Passed without a check/);
  }
});

test('pr: a fragment the branch adds must pass the checks of check', () => {
  const root = makeBranch({
    'src/skf-tool/references/step-01.md': 'x\n',
    'changes/no-scope.yaml': 'type: fixed\nsummary: A fix.\n',
    'changes/broken.yaml': 'type: [fixed\n',
    'changes/stray.txt': 'x',
    'changes/nested/a.yaml': SMALL_FIX,
    'changes/Bad_Name.yaml': SMALL_FIX,
  });
  const { status, out } = runPr(root);
  assert.strictEqual(status, 1, out);
  assert.match(out, /changes\/no-scope\.yaml: scope is required/);
  assert.match(out, /changes\/broken\.yaml: not valid YAML/);
  assert.match(out, /changes\/stray\.txt: not a fragment/);
  assert.match(out, /changes\/nested\/a\.yaml: fragments go directly in changes\//);
  assert.match(out, /changes\/Bad_Name\.yaml: name fragments <topic>\.yaml in lower case/);
  assert.doesNotMatch(out, /adds no change fragment/, 'the fragments are there, only invalid');
});

test('pr: a released fragment edited, renamed or copied on the branch fails', () => {
  const edited = runPr(makeBranch({ 'changes/released-before.yaml': 'type: fixed\nscope: old\nsummary: Rewritten.\n' }));
  assert.strictEqual(edited.status, 1, edited.out);
  assert.match(edited.out, /changes\/released-before\.yaml: is in v1\.0\.0, so it was already released, and it has changed since/);
  const renamed = makeBranch();
  git(renamed, ['mv', 'changes/released-before.yaml', 'changes/renamed-before.yaml']);
  commitAll(renamed, 'rename');
  const rename = runPr(renamed);
  assert.strictEqual(rename.status, 1, rename.out);
  assert.match(
    rename.out,
    /changes\/renamed-before\.yaml: has the same content as changes\/released-before\.yaml, which v1\.0\.0 already released/,
  );
  const copied = makeBranch();
  write(copied, { 'changes/copy.yaml': fs.readFileSync(path.join(copied, 'changes/released-before.yaml'), 'utf8') });
  commitAll(copied, 'copy');
  assert.strictEqual(runPr(copied).status, 1);
});

/** makeRepo()'s repository with `pending` committed on main (unreleased), and a branch off it. */
function branchAfterPending(pending, name = 'fix/more') {
  const root = makeRepo();
  write(root, pending);
  commitAll(root, 'pending change on main');
  git(root, ['checkout', '-q', '-b', name]);
  return root;
}

test('pr: an unreleased fragment the branch edits never covers a change of its own, nor an item it does not name', () => {
  const other = 'type: added\nscope: skf-other\nsummary: New `--foo` flag.\n';
  const root = branchAfterPending({ 'changes/other-foo.yaml': other }, 'feat/unrelated');
  write(root, { 'src/skf-tool/SKILL.md': SKILL_WITH_ALL, 'changes/other-foo.yaml': `${other}prs: [12]\n` });
  commitAll(root, 'feat: all');
  const { status, out } = runPr(root);
  assert.strictEqual(status, 1, out);
  assert.match(out, /added {5}changes\/other-foo\.yaml {2}skf-other {2}\(edited\)/);
  assert.match(out, /flag `--all` added {2}\[NOT COVERED by an added or breaking fragment on this branch]/);
  assert.match(out, /Editing an unreleased fragment \(changes\/other-foo\.yaml\) does not count here/);
  assert.match(out, /or name `--all` in backticks in changes\/other-foo\.yaml, which it edits/);
  assert.doesNotMatch(out, /The branch has the change fragments it needs/);

  const fix = branchAfterPending({ 'changes/pending.yaml': SMALL_FIX });
  write(fix, { 'changes/pending.yaml': SMALL_FIX.replace('A fix.', 'A fix, now for every skill.'), 'src/skf-tool/references/a.md': 'x\n' });
  commitAll(fix, 'extend the fix');
  const extended = runPr(fix);
  assert.strictEqual(extended.status, 1, extended.out);
  assert.match(extended.out, /fixed {5}changes\/pending\.yaml {2}skf-tool {2}\(edited\)/);
  assert.match(extended.out, /adds no change fragment/);
  git(fix, ['commit', '-q', '--allow-empty', '-m', 'chore: note\n\nChangelog: none (described in changes/pending.yaml)']);
  assert.strictEqual(runPr(fix).status, 0, 'an empty commit adds the line to a branch already pushed');
});

test('pr: a follow-up that names what it removes or adds in an unreleased fragment it edits passes', () => {
  const pendingBreaking = 'type: breaking\nscope: skf-tool\nsummary: The result envelope changes.\nmigration: Read the new field.\n';
  const root = branchAfterPending({ 'changes/envelope.yaml': pendingBreaking });
  write(root, {
    'src/shared/scripts/schemas/skf-tool-result-envelope.v1.json': SCHEMA_WITHOUT_WRITE_FAILURE,
    'changes/envelope.yaml': pendingBreaking.replace('changes.', 'changes, and the `write_failure` status is gone.'),
  });
  commitAll(root, 'drop write_failure too');
  const removal = runPr(root);
  assert.strictEqual(removal.status, 0, removal.out);
  assert.match(removal.out, /`write_failure` removed .* {2}\[named in changes\/envelope\.yaml]/);

  const pendingAdded = 'type: added\nscope: skf-tool\nsummary: New `--dry-run` behaviour.\n';
  const added = branchAfterPending({ 'changes/tool-flags.yaml': pendingAdded });
  write(added, {
    'src/skf-tool/SKILL.md': SKILL_WITH_ALL,
    'changes/tool-flags.yaml': pendingAdded.replace('behaviour.', 'behaviour, and a new `--all` flag.'),
  });
  commitAll(added, 'add --all too');
  const addition = runPr(added);
  assert.strictEqual(addition.status, 0, addition.out);
  assert.match(addition.out, /flag `--all` added {2}\[covered by changes\/tool-flags\.yaml]/);
});

test("pr: the base branch's own changes, merged into the branch, are not the branch's", () => {
  const root = makeBranch({ 'docs/guide.md': '# Guide\n' });
  git(root, ['checkout', '-q', 'main']);
  write(root, { 'src/skf-tool/SKILL.md': SKILL_WITH_ALL, 'changes/all-flag.yaml': ALL_FLAG });
  commitAll(root, 'feature on main');
  git(root, ['checkout', '-q', 'feat/topic']);
  git(root, ['merge', '-q', '--no-edit', 'main']);
  const { status, out } = runPr(root);
  assert.strictEqual(status, 0, out);
  assert.match(out, /Files changed in the code the package ships: 0\nChange fragments on this branch: 0\n/);
});

test('pr: reads commits only, and warns about an uncommitted fragment', () => {
  const root = makeBranch({ 'src/skf-tool/references/step-01.md': 'x\n' });
  write(root, { 'changes/small-fix.yaml': SMALL_FIX });
  const { status, out } = runPr(root);
  assert.strictEqual(status, 1, out);
  assert.match(out, /warning: changes under changes\/ or in the code the package ships are not committed/);
  assert.match(out, /adds no change fragment/);
  const clean = makeBranch({ 'src/skf-tool/references/step-01.md': 'x\n', 'changes/small-fix.yaml': SMALL_FIX });
  write(clean, { 'src/skf-tool/references/step-02.md': 'y\n' });
  const pass = runPr(clean);
  assert.strictEqual(pass.status, 0, pass.out);
  assert.match(pass.out, /The branch has the change fragments it needs, in its commits: the uncommitted changes were not read\./);
});

test('pr: a Changelog: none line in a merge commit on the branch counts', () => {
  const root = makeBranch({ 'src/skf-tool/references/step-01.md': 'Reworded.\n' }, { name: 'fix/x' });
  git(root, ['checkout', '-q', 'main']);
  write(root, { 'docs/guide.md': '# Guide\n' });
  commitAll(root, 'docs on main');
  git(root, ['checkout', '-q', 'fix/x']);
  git(root, ['merge', '-q', '--no-ff', '-m', 'Merge main into fix/x\n\nChangelog: none (wording only)', 'main']);
  const { status, out } = runPr(root);
  assert.strictEqual(status, 0, out);
  assert.match(out, /Changelog: none lines: 1\n {2}commit [0-9a-f]{8}: wording only\n/);
});

test('pr: a branch whose only change is a fragment passes when the fragment is valid, and fails when it is not', () => {
  const ok = runPr(makeBranch({ 'changes/small-fix.yaml': SMALL_FIX }));
  assert.strictEqual(ok.status, 0, ok.out);
  assert.match(ok.out, /Change fragments on this branch: 1\n {2}fixed {5}changes\/small-fix\.yaml {2}skf-tool\nChangelog/);
  const bad = runPr(makeBranch({ 'changes/small-fix.yaml': 'type: fixed\nsummary: A fix.\n' }));
  assert.strictEqual(bad.status, 1, bad.out);
  assert.match(bad.out, /changes\/small-fix\.yaml: scope is required/);
  assert.doesNotMatch(bad.out, /```yaml/, 'nothing is missing, so there is no template');
});

test('pr: a file under src/ renamed or deleted, or .npmignore deleted, changes the code the package ships', () => {
  const setup = () => {
    const root = makeRepo();
    write(root, { 'src/skf-tool/references/step-01.md': 'A step.\n', '.npmignore': 'test/\n' });
    commitAll(root, 'more files');
    git(root, ['checkout', '-q', '-b', 'feat/topic']);
    return root;
  };
  const renamed = setup();
  git(renamed, ['mv', 'src/skf-tool/references/step-01.md', 'src/skf-tool/references/step-one.md']);
  commitAll(renamed, 'refactor: rename a step\n\nChangelog: none (a file name only the workflow reads)');
  const rename = runPr(renamed);
  assert.strictEqual(rename.status, 0, rename.out);
  assert.match(
    rename.out,
    /ships: 2\n {2}src\/skf-tool\/references\/step-01\.md\n {2}src\/skf-tool\/references\/step-one\.md\n/,
    'a rename is a deletion and an addition',
  );
  for (const [file, scope] of [
    ['src/skf-tool/references/step-01.md', 'skf-tool'],
    ['.npmignore', 'packaging'],
  ]) {
    const deleted = setup();
    git(deleted, ['rm', '-q', file]);
    commitAll(deleted, `remove ${file}`);
    const run = runPr(deleted);
    assert.strictEqual(run.status, 1, run.out);
    assert.match(run.out, /adds no change fragment/, file);
    assert.strictEqual(printedTemplate(run.out).data.scope, scope, file);
  }
});

test('pr: a fragment the branch adds and then removes does not count', () => {
  const root = makeBranch({ 'src/skf-tool/references/step-01.md': 'x\n', 'changes/small-fix.yaml': SMALL_FIX });
  write(root, { 'changes/small-fix.yaml': null });
  commitAll(root, 'drop the fragment');
  const { status, out } = runPr(root);
  assert.strictEqual(status, 1, out);
  assert.match(out, /Change fragments on this branch: 0\n/);
  assert.match(out, /adds no change fragment/);
});

test('pr: the released-fragment rule takes the last stable tag of the base branch, not of a branch forked before it', () => {
  const root = branchAfterPending({ 'changes/pending.yaml': SMALL_FIX }, 'fix/late');
  git(root, ['checkout', '-q', 'main']);
  write(root, { 'docs/release.md': 'Released.\n' });
  commitAll(root, 'release 1.1.0');
  git(root, ['tag', '-a', 'v1.1.0', '-m', 'v1.1.0']);
  git(root, ['checkout', '-q', 'fix/late']);
  write(root, { 'changes/pending.yaml': SMALL_FIX.replace('A fix.', 'A better fix.') });
  commitAll(root, 'reword the pending fix');
  const { status, out } = runPr(root);
  assert.strictEqual(status, 1, out);
  assert.match(out, /changes\/pending\.yaml: is in v1\.1\.0, so it was already released, and it has changed since/);
});

test('pr: in a shallow clone whose base branch moved on, it names the missing history', () => {
  const origin = makeRepo();
  const clone = fs.mkdtempSync(path.join(os.tmpdir(), 'skf-shallow-'));
  tmpRoots.push(clone);
  git(clone, ['clone', '-q', '--depth', '1', '-b', 'main', `file://${origin}`, '.']);
  git(clone, ['checkout', '-q', '-b', 'fix/x']);
  write(clone, { 'docs/guide.md': '# Guide\n' });
  commitAll(clone, 'docs');
  write(origin, { 'docs/other.md': '# Other\n' });
  commitAll(origin, 'main moves on');
  git(clone, ['fetch', '-q', '--depth', '1', 'origin', 'main']);
  const { status, out } = runPr(clone, {}, []);
  assert.strictEqual(status, 2, out);
  assert.match(out, /this clone is shallow/);
  assert.match(out, /git fetch --unshallow origin/);
});

test('pr: the base is origin/$GITHUB_BASE_REF, else origin/main; a missing base or, in CI, a missing tag exits 2', () => {
  const root = makeBranch({ 'docs/guide.md': '# Guide\n' });
  const missing = runPr(root, {}, []);
  assert.strictEqual(missing.status, 2, missing.out);
  assert.match(missing.out, /base origin\/main not found, so the branch cannot be compared with it/);
  const ci = runPr(root, { GITHUB_ACTIONS: 'true', GITHUB_BASE_REF: 'develop' }, []);
  assert.strictEqual(ci.status, 2, ci.out);
  assert.match(ci.out, /::error::base origin\/develop not found/);
  git(root, ['update-ref', 'refs/remotes/origin/main', 'main']);
  const origin = runPr(root, {}, []);
  assert.strictEqual(origin.status, 0, origin.out);
  assert.match(origin.out, /Branch: origin\/main \(merge base/);
  assert.strictEqual(runPr(root, { GITHUB_BASE_REF: 'main' }, []).status, 0);
  const untagged = makeBranch({ 'docs/guide.md': '# Guide\n' }, { repo: { tag: false } });
  const noTag = runPr(untagged, { CI: 'true' });
  assert.strictEqual(noTag.status, 2, noTag.out);
  assert.match(noTag.out, /no stable release tag found/);
  const local = runPr(untagged);
  assert.strictEqual(local.status, 0, local.out);
  assert.match(local.out, /warning: No stable release tag found/);
  // A removal is asked for as usual: with no release to compare with, every one counts and no fragment is known to be pending.
  write(untagged, { [SCHEMA_FILE]: SCHEMA_WITHOUT_WRITE_FAILURE });
  commitAll(untagged, 'fix: drop a status');
  const removal = runPr(untagged);
  assert.strictEqual(removal.status, 1, removal.out);
  assert.match(removal.out, /names `write_failure` in backticks: add a breaking fragment that says what changed/);
});

test('pr: in GitHub Actions, annotations, and the verdict, fixes, surface changes and template in the step summary', () => {
  const failing = makeBranch({ 'src/shared/scripts/schemas/skf-tool-result-envelope.v1.json': SCHEMA_WITHOUT_WRITE_FAILURE });
  const summaryFile = path.join(failing, 'summary.md');
  const bad = runPr(failing, { GITHUB_ACTIONS: 'true', GITHUB_STEP_SUMMARY: summaryFile });
  assert.strictEqual(bad.status, 1, bad.out);
  assert.match(bad.out, /::error::skf-tool: schema enum value `write_failure` removed/);
  const summary = fs.readFileSync(summaryFile, 'utf8');
  assert.match(summary, /^### Change fragments for this pull request\n\n\*\*Fails:\*\* 2 fix\(es\) needed\.\n/);
  assert.match(summary, /\*\*To fix:\*\*\n\n- this branch changes the code the package ships/);
  assert.match(
    summary,
    /Hard \(a breaking fragment on the branch names each one\):\n\n- skf-tool: schema enum value `write_failure` removed .*\(NOT NAMED in a breaking fragment on this branch\)/,
  );
  assert.match(summary, /\*\*A fragment to fill in\*\*; save it as `changes\/topic\.yaml`:\n\n```yaml\n# The type is what a user sees/);
  const passing = makeBranch({ 'src/skf-tool/references/halts.md': 'halt_reason: "tool-missing"\n', 'changes/small-fix.yaml': SMALL_FIX });
  const passFile = path.join(passing, 'summary.md');
  const ok = runPr(passing, { GITHUB_ACTIONS: 'true', GITHUB_STEP_SUMMARY: passFile });
  assert.strictEqual(ok.status, 0, ok.out);
  const passed = fs.readFileSync(passFile, 'utf8');
  assert.match(passed, /^### Change fragments for this pull request\n\n\*\*Passes\.\*\*\n/);
  assert.match(
    passed,
    /Review \(never fails; decide whether each one needs a note\):\n\n- skf-tool: halt_reason value `tool-missing` added\n/,
  );
  assert.doesNotMatch(passed, /```yaml/);
});

// --- covered-surfaces.js on small trees ---

function memoryTree(files) {
  return { label: 'memory', files: Object.keys(files).sort(), read: (file) => files[file] ?? null };
}

const SURFACE_BASE = {
  'src/skf-forger/SKILL.md':
    '# Ferris\n\n## Capabilities\n\n| # | Code | Description | Skill |\n|---|------|-------------|-------|\n| 1 | SF | Setup | skf-setup |\n| 2 | CA | Campaign | skf-campaign |\n\n## Next\n\n| # | Code | x |\n|---|---|---|\n| 1 | ZZ | not a menu |\n',
  'src/shared/references/pipeline-contracts.md':
    '| Alias | Expands To | Description |\n|-------|-----------|-------------|\n| `forge` | `BS CS` | x |\n| `deepwiki` | `AN CS` | x |\n',
  'src/skf-setup/SKILL.md':
    '| Aspect | Detail |\n|---|---|\n| **Inputs** | (none) |\n| **Flags** | `--headless` / `-H` (skip prompts); `--tier=<Quick\\|Forge>` (pick a tier); `--quiet` (envelope only) |\n',
  'src/skf-setup/references/exit-codes.md':
    '| Code | Meaning | Raised by |\n| ---- | ------- | --------- |\n| 0 | success | end |\n| 3 | resolution-failure | step 1 |\n| 5 | state-conflict | step 2 |\n\n| Name | Value |\n|---|---|\n| 7 | not an exit code |\n',
  'src/skf-setup/references/halts.md': 'halt_reason: "tier-missing"\n{"phase":"step 2:write-tools"} and later with phase `step 3:init`\n',
  'src/forger/preferences.yaml': 'tier_override: ~\nheadless_mode: false\n',
  'src/module.yaml': 'code: skf\nskills_output_folder:\n  prompt: x\n',
  'src/shared/scripts/schemas/skf-setup-result-envelope.v1.json': JSON.stringify({
    properties: { status: { enum: ['success', 'write_failure'] }, error: { type: 'object' } },
    required: ['status'],
  }),
};

test('extractSurfaces: menu codes, aliases, flags, exit codes, halts, keys and schema items', () => {
  const found = surfaces.extractSurfaces(memoryTree(SURFACE_BASE));
  const list = (kind) =>
    [...found.items.values()]
      .filter((item) => item.kind === kind)
      .map((item) => `${item.workflow} ${item.token}`)
      .sort();
  assert.deepStrictEqual(list('menu-code'), ['skf-forger CA', 'skf-forger SF']);
  assert.deepStrictEqual(list('pipeline-alias'), ['skf-forger deepwiki', 'skf-forger forge']);
  assert.deepStrictEqual(list('flag'), ['skf-setup --headless', 'skf-setup --quiet', 'skf-setup --tier', 'skf-setup -H']);
  assert.deepStrictEqual(list('exit-code'), ['skf-setup 0', 'skf-setup 3', 'skf-setup 5']);
  assert.deepStrictEqual(list('halt-reason'), ['skf-setup tier-missing']);
  assert.deepStrictEqual(list('error-phase'), ['skf-setup step 2:write-tools', 'skf-setup step 3:init']);
  assert.deepStrictEqual(list('preference'), ['preferences headless_mode', 'preferences tier_override']);
  assert.deepStrictEqual(list('config'), ['module config skills_output_folder']);
  assert.deepStrictEqual(list('schema-enum'), ['skf-setup success', 'skf-setup write_failure']);
  assert.deepStrictEqual(list('schema-property'), ['skf-setup error', 'skf-setup status']);
  assert.deepStrictEqual(list('schema-required'), ['skf-setup status']);
  assert.deepStrictEqual(found.skillFiles, ['src/skf-forger/SKILL.md', 'src/skf-setup/SKILL.md']);
});

test('extractSurfaces: an error.phase whose step holds a space or a hyphen counts, the prose around it does not', () => {
  const found = surfaces.extractSurfaces(
    memoryTree({
      'src/skf-create-stack-skill/references/halts.md':
        'HALT (exit 4, `halt_reason: "write-failure"`, phase `generate-output:not-a-stack`, `path` `{skill_group}`) with "**Cannot proceed.**"\n' +
        '{"phase":"compose-skills:enumerate"}, `"phase": "write:run-lock"`, phase: "step 1:run-folder" and phase `on-activation:config`.\n' +
        "`emit-halt --phase '<phase>'`, phase `-leading:x`, phase `trailing-:x`, phase `no-colon`, the phases `a-b:c`\n",
    }),
  );
  const phases = [...found.items.values()]
    .filter((item) => item.kind === 'error-phase')
    .map((item) => `${item.workflow} ${item.token}`)
    .sort();
  assert.deepStrictEqual(phases, [
    'skf-create-stack-skill compose-skills:enumerate',
    'skf-create-stack-skill generate-output:not-a-stack',
    'skf-create-stack-skill on-activation:config',
    'skf-create-stack-skill step 1:run-folder',
    'skf-create-stack-skill write:run-lock',
  ]);
});

test('extractSurfaces: a halt_reason an emitter call gives as --halt-reason counts, a placeholder does not', () => {
  const found = surfaces.extractSurfaces(
    memoryTree({
      'src/skf-tool/references/halts.md':
        'emit `uv run {emitEnvelopeHelper} emit-halt --workflow skf-tool --target stderr --halt-reason write-failed`, then HALT.\n' +
        "`emit-halt --phase '<phase>' --halt-reason '<halt_reason>'`, `--halt-reason <class>`, `--halt-reason='tool-missing'`\n",
    }),
  );
  const reasons = [...found.items.values()]
    .filter((item) => item.kind === 'halt-reason')
    .map((item) => `${item.workflow} ${item.token}`)
    .sort();
  assert.deepStrictEqual(reasons, ['skf-tool tool-missing', 'skf-tool write-failed']);
});

test('diffSurfaces: removals are hard, additions additive, the rest for review', () => {
  const head = {
    ...SURFACE_BASE,
    'src/skf-forger/SKILL.md': SURFACE_BASE['src/skf-forger/SKILL.md'].replace(
      '| 2 | CA | Campaign | skf-campaign |\n',
      '| 2 | KI | Knowledge | x |\n',
    ),
    'src/shared/references/pipeline-contracts.md':
      '| Alias | Expands To | Description |\n|-------|-----------|-------------|\n| `forge` | `BS CS` | x |\n\n**Deprecated alias:** `deepwiki` resolves to `forge-auto`.\n',
    'src/skf-setup/SKILL.md':
      '| **Flags** | `--headless` / `-H` (skip prompts); `--tier=<Quick\\|Forge\\|Deep>` (pick a tier); `--target-ref <ref>` (new) |\n',
    'src/skf-setup/references/exit-codes.md':
      '| Code | Meaning | Raised by |\n| ---- | ------- | --------- |\n| 0 | success | end |\n| 3 | input-missing | x |\n| 9 | state-conflict | x |\n',
    'src/skf-setup/references/halts.md': 'halt_reason: "not-skf-output"\n',
    'src/forger/preferences.yaml': 'tier_override: ~\ntessl_review_workspace: ~\n',
    'src/module.yaml': 'code: skf\nforge_data_folder:\n  prompt: x\n',
    'src/shared/scripts/schemas/skf-setup-result-envelope.v1.json': JSON.stringify({
      properties: { status: { enum: ['success', 'blocked'] }, error: { type: 'object' } },
      required: ['status', 'error'],
    }),
  };
  const result = surfaces.diffSurfaces(surfaces.extractSurfaces(memoryTree(SURFACE_BASE)), surfaces.extractSurfaces(memoryTree(head)));
  assert.deepStrictEqual(
    result.hard.map((finding) => finding.text),
    [
      'skf-forger: Ferris menu code `CA` removed',
      'skf-setup: schema enum value `write_failure` removed (src/shared/scripts/schemas/skf-setup-result-envelope.v1.json#/properties/status)',
      'skf-setup: flag `--quiet` removed',
    ],
  );
  assert.deepStrictEqual(result.additive.map((finding) => finding.text).sort(), [
    'preferences: preference key `tessl_review_workspace` added',
    'skf-forger: Ferris menu code `KI` added',
    'skf-setup: exit code `9` added (state-conflict)',
    'skf-setup: flag `--target-ref` added',
    'skf-setup: schema enum value `blocked` added (src/shared/scripts/schemas/skf-setup-result-envelope.v1.json#/properties/status)',
  ]);
  const review = result.review.map((finding) => finding.text);
  for (const expected of [
    'module config: install config key `forge_data_folder` added',
    'module config: install config key `skills_output_folder` removed',
    'preferences: preference key `headless_mode` removed',
    'skf-forger: pipeline alias `deepwiki` is now deprecated',
    'skf-setup: flag `--tier` text changed',
    'skf-setup: exit code `3` meaning changed from "resolution-failure" to "input-missing"',
    'skf-setup: exit code `5` removed (was state-conflict)',
    'skf-setup: required field `error` added (src/shared/scripts/schemas/skf-setup-result-envelope.v1.json#)',
    'skf-setup: halt_reason value `tier-missing` removed',
    'skf-setup: halt_reason value `not-skf-output` added',
    'skf-setup: error.phase value `step 2:write-tools` removed',
  ]) {
    assert.ok(review.includes(expected), `missing review item: ${expected}\n${review.join('\n')}`);
  }
  assert.ok(!review.some((text) => text.includes('`--headless`') || text.includes('`-H`')), 'an unchanged flag is not listed');
});

function diffTrees(base, head) {
  return surfaces.diffSurfaces(surfaces.extractSurfaces(memoryTree(base)), surfaces.extractSurfaces(memoryTree(head)));
}

test('diffSurfaces: a new workflow folder alone changes nothing, even when a schema label moves to shared', () => {
  const file = 'src/shared/scripts/schemas/skf-update-result-envelope.v1.json';
  const base = {
    'src/skf-update-skill/SKILL.md': '# Update\n',
    [file]: JSON.stringify({ properties: { status: { enum: ['success', 'blocked'] }, error: { type: 'object' } }, required: ['status'] }),
  };
  const head = { ...base, 'src/skf-update-stack-skill/SKILL.md': '# Update stack\n' };
  const label = (tree) =>
    [...surfaces.extractSurfaces(memoryTree(tree)).items.values()].find((item) => item.kind === 'schema-enum').workflow;
  assert.deepStrictEqual([label(base), label(head)], ['skf-update-skill', 'shared'], 'the label changes');
  assert.deepStrictEqual(diffTrees(base, head), { hard: [], additive: [], review: [] });
});

test('diffSurfaces: an enum moved into $defs behind a $ref, or properties wrapped in allOf, is a move to review', () => {
  const file = 'src/shared/scripts/schemas/skf-setup-result-envelope.v1.json';
  const base = {
    'src/skf-setup/SKILL.md': '# Setup\n',
    [file]: JSON.stringify({ properties: { status: { enum: ['success', 'blocked'] }, error: { type: 'object' } } }),
  };
  const head = {
    ...base,
    [file]: JSON.stringify({
      $defs: { status: { enum: ['success', 'blocked'] } },
      allOf: [{ properties: { status: { $ref: '#/$defs/status' }, error: { type: 'object' } } }],
    }),
  };
  const result = diffTrees(base, head);
  assert.deepStrictEqual(result.hard, [], describeFindings(result.hard));
  assert.deepStrictEqual(result.additive, [], describeFindings(result.additive));
  assert.deepStrictEqual(
    result.review.map((finding) => finding.text),
    [
      `skf-setup: schema enum value \`blocked\` moved from ${file}#/properties/status to #/$defs/status`,
      `skf-setup: schema enum value \`success\` moved from ${file}#/properties/status to #/$defs/status`,
      `skf-setup: schema property \`error\` moved from ${file}#/properties/error to #/allOf/0/properties/error`,
      `skf-setup: schema property \`status\` moved from ${file}#/properties/status to #/allOf/0/properties/status`,
    ],
  );
});

/** Each finding of two schemas (one file) as "<group> <change> <token>", in report order. */
function schemaFindings(base, head) {
  const file = 'src/shared/scripts/schemas/skf-setup-result-envelope.v1.json';
  const result = diffTrees({ [file]: JSON.stringify(base) }, { [file]: JSON.stringify(head) });
  return ['hard', 'additive', 'review'].flatMap((group) =>
    result[group].map((finding) => `${group} ${finding.change} ${finding.token} ${finding.where.split('#')[1]}`),
  );
}

test('diffSurfaces: a schema value or property that left its place is hard, whatever entered elsewhere', () => {
  const status = (values, more = {}) => ({ properties: { status: { enum: values } }, ...more });
  assert.deepStrictEqual(
    schemaFindings(
      { properties: { status: { enum: ['a', 'b'] }, mode: { enum: ['c'] } } },
      { properties: { status: { enum: ['b'] }, mode: { enum: ['c', 'a'] } } },
    ),
    ['hard removed a /properties/status', 'additive added a /properties/mode'],
  );
  assert.deepStrictEqual(schemaFindings(schemaObject({ setup: ['path'], report: [] }), schemaObject({ setup: [], report: ['path'] })), [
    'hard removed path /properties/setup/properties/path',
    'additive added path /properties/report/properties/path',
  ]);
  // The enum stays at its pointer without the value: one in an allOf beside it cannot let the value back in.
  assert.deepStrictEqual(schemaFindings(status(['a', 'b']), status(['b'], { allOf: [status(['a', 'b'])] })), [
    'hard removed a /properties/status',
  ]);
  // A condition holds for some of the data only, and a negation refuses what it lists.
  for (const keyword of ['if', 'not']) {
    const found = schemaFindings(status(['a']), { properties: { status: {} }, [keyword]: status(['a']) });
    assert.ok(found.includes('hard removed a /properties/status'), `${keyword}: ${found.join('; ')}`);
  }
  // One of two places that share a definition stops using it: the definition is unchanged, the place is not.
  const shared = (mode) => ({ $defs: { s: { enum: ['a', 'b'] } }, properties: { status: { $ref: '#/$defs/s' }, mode } });
  assert.deepStrictEqual(schemaFindings(shared({ $ref: '#/$defs/s' }), shared({ enum: ['a'] })), [
    'hard removed b /$defs/s',
    'review moved a /properties/mode',
  ]);
});

/** The hard findings of two schemas whose one property is `field`, with these definitions: "<name>: <what the text adds>". */
function fieldFindings(base, head, defs = {}) {
  const schema = (field) => ({ $defs: defs, properties: { field } });
  const file = 'src/shared/scripts/schemas/skf-setup-result-envelope.v1.json';
  const { hard, review } = diffTrees({ [file]: JSON.stringify(schema(base)) }, { [file]: JSON.stringify(schema(head)) });
  const texts = (findings) =>
    findings.map((finding) => finding.text.replace(`${file}#`, '').replace(/^shared: schema (?:enum value|property) /, ''));
  return { hard: texts(hard), review: texts(review) };
}

const XY = { enum: ['x', 'y'] };
/** A schema that holds under a condition: `keyword` is then or else. */
const when = (keyword, schema) => ({ if: { type: 'string' }, [keyword]: schema });

test('diffSurfaces: a name its place no longer accepts is hard, even where it is still written', () => {
  const object = (properties, more = {}) => ({ type: 'object', properties, ...more });
  const nullable = (schema) => ({ oneOf: [{ type: 'null' }, schema] });
  const cases = [
    ['a shared definition narrowed beside it', XY, { allOf: [{ $ref: '#/$defs/xy' }, { enum: ['x'] }] }, ['`y`'], { xy: XY }],
    ['a narrower allOf beside the untouched enum', XY, { ...XY, allOf: [{ enum: ['x'] }] }, ['`y`']],
    ['a narrower allOf beside a keyword the tool cannot read', XY, { ...XY, allOf: [{ enum: ['x'] }], ...when('then', XY) }, ['`y`']],
    ['a narrower allOf inside an anyOf', { anyOf: [XY] }, { anyOf: [{ ...XY, allOf: [{ enum: ['x'] }] }] }, ['`y`']],
    ['a not that lists it', XY, { $ref: '#/$defs/xy', not: { enum: ['y'] } }, ['`y`'], { xy: XY }],
    ['a not beside the untouched enum', XY, { ...XY, not: { anyOf: [{ const: 'y' }] } }, ['`y`']],
    ['a not that refuses null', { enum: ['x', null] }, { enum: ['x', null], not: { type: 'null' } }, ['`null`']],
    ['a type that leaves null out', { type: ['string', 'null'], enum: ['x', null] }, { type: 'string', enum: ['x', null] }, ['`null`']],
    ['a const that replaces the enum', XY, { const: 'x' }, ['`y`']],
    ['two branches of a oneOf that list it', XY, { oneOf: [XY, { enum: ['y', 'z'] }] }, ['`y`']],
    [
      'a branch of a oneOf that takes anything, behind a $ref',
      XY,
      { oneOf: [{ enum: ['y'] }, { $ref: '#/$defs/any' }] },
      ['`x`', '`y`'],
      { any: {} },
    ],
    [
      'a branch of a oneOf that takes anything, in an anyOf',
      XY,
      { oneOf: [XY, { anyOf: [{ enum: ['z'] }, { type: 'string' }] }] },
      ['`x`', '`y`'],
    ],
    ['a true branch of a oneOf', XY, { oneOf: [XY, true] }, ['`x`', '`y`']],
    ['a branch of a oneOf that takes all but one value', XY, { oneOf: [XY, { not: { const: 'x' } }] }, ['`y`']],
    ['null listed beside a null branch', { enum: ['x', null] }, nullable({ enum: ['x', null] }), ['`null`']],
    // The null branch says nothing of `code`, so it keeps no code.
    ['a code of a nullable object', nullable(object({ code: XY })), nullable(object({ code: { enum: ['x'] } })), ['`y`']],
    [
      'a value refused where it is written, beside a branch that says nothing',
      { oneOf: [object({ code: XY }), object({ other: {} })] },
      { oneOf: [object({ code: { ...XY, allOf: [{ enum: ['x'] }] } }), object({ other: {} })] },
      ['`y`'],
    ],
    [
      'properties moved into an allOf, with additionalProperties: false left beside it',
      object({ code: {}, other: {} }, { additionalProperties: false }),
      { type: 'object', properties: { code: {} }, additionalProperties: false, allOf: [{ properties: { code: {}, other: {} } }] },
      ['`other`'],
    ],
    ['a property whose schema is false', object({ code: {} }), object({ code: false }), ['`code`']],
    [
      'a property an allOf makes false',
      object({ code: {} }),
      { ...object({ code: {} }), allOf: [{ properties: { code: false } }] },
      ['`code`'],
    ],
    [
      // The second branch speaks of the keys other than `code`, so `code` could hold `y`.
      'a value of any other key, beside a narrower branch that leaves one key out',
      { allOf: [{ additionalProperties: XY }, { properties: { code: {} }, additionalProperties: { enum: ['x'] } }] },
      { allOf: [{ additionalProperties: { enum: ['x'] } }, { properties: { code: {} }, additionalProperties: { enum: ['x'] } }] },
      ['`y`'],
    ],
    ['a narrower allOf under a condition', when('then', XY), when('then', { ...XY, allOf: [{ enum: ['x'] }] }), ['`y`']],
    [
      'a value only a branch that says nothing lets through, under a condition',
      { contains: { $ref: '#/$defs/xy' } },
      { contains: { anyOf: [{ $ref: '#/$defs/xy', enum: ['x'] }, { description: 'any' }] } },
      ['`y`'],
      { xy: XY },
    ],
    ['a narrower enum under contains', { contains: XY }, { contains: { enum: ['x'] } }, ['`y`']],
  ];
  for (const [name, base, head, expected, defs] of cases) {
    const { hard } = fieldFindings(base, head, defs);
    assert.deepStrictEqual(
      hard.map((text) => text.split(' ')[0]),
      expected,
      `${name}: ${hard.join('; ')}`,
    );
  }
  // Two branches listed it at the place it left: one removal.
  assert.deepStrictEqual(fieldFindings({ anyOf: [XY, { enum: ['y', 'z'] }] }, { enum: ['x', 'z'] }).hard, [
    '`y` removed (/properties/field/anyOf/0)',
  ]);
  assert.deepStrictEqual(fieldFindings(XY, { ...XY, not: { const: 'y' } }).hard, [
    '`y` removed (/properties/field); still written at #/properties/field, but the schema no longer accepts it at that place',
  ]);
});

test('diffSurfaces: a name its place still accepts is never hard, whichever schema lists it', () => {
  const both = { oneOf: [{ type: 'null' }, { properties: { code: { enum: ['x', 'y', 'z'] }, text: {} } }] };
  const branch = (values) => ({ properties: { code: { enum: values }, text: {} } });
  const cases = [
    ['two branches of an anyOf swapped', { anyOf: [XY, { enum: [1] }] }, { anyOf: [{ enum: [1] }, XY] }],
    ['a branch put before it', { oneOf: [XY] }, { oneOf: [{ enum: [null] }, XY] }],
    ['an enum split in two branches', { anyOf: [XY] }, { anyOf: [{ enum: ['x'] }, { enum: ['y'] }] }],
    ['two branches that overlap merged', { anyOf: [XY, { enum: ['y', 'z'] }] }, { enum: ['x', 'y', 'z'] }],
    ['one of two listings dropped', { anyOf: [XY, { enum: ['y', 'z'] }] }, { anyOf: [{ enum: ['x'] }, { enum: ['y', 'z'] }] }],
    ['an object split in two branches', both, { oneOf: [{ type: 'null' }, branch(['x', 'z']), branch(['y'])] }],
    ['consts in place of an enum', XY, { oneOf: [{ const: 'x' }, { const: 'y' }] }],
    ['an allOf with a branch that says nothing', XY, { allOf: [{ $ref: '#/$defs/xy' }, { description: 'a status' }] }],
    ['a $ref spelled with an escape', XY, { $ref: '#/$defs/x%79' }],
    ['a condition beside the untouched enum', XY, { ...XY, ...when('then', { enum: ['x'] }) }],
    ['a value another branch of the anyOf lets through', XY, { ...XY, anyOf: [{ enum: ['x'] }, { description: 'any' }] }],
    ['an integer under a number type', { enum: [1, 2] }, { type: 'number', enum: [1, 2] }],
    ['a value another branch of the oneOf may refuse', XY, { oneOf: [XY, { minLength: 3 }] }],
    ['a value a branch inside it may refuse', XY, { oneOf: [XY, { anyOf: [{ enum: ['z'] }, { minLength: 3 }] }] }],
    ['a value a definition may refuse', XY, { oneOf: [XY, { $ref: '#/$defs/long' }] }],
    ['a branch whose $ref leads back to it', XY, { oneOf: [XY, { $ref: '#/$defs/self' }] }],
    ['a value the base already refused', { ...XY, allOf: [{ enum: ['x'] }] }, { enum: ['x'] }],
    ['a value a not stops listing', { ...XY, not: { enum: ['y'] } }, XY],
  ];
  const defs = { xy: XY, long: { minLength: 3 }, self: { $ref: '#/$defs/self' } };
  for (const [name, base, head] of cases) assert.deepStrictEqual(fieldFindings(base, head, defs).hard, [], name);
  assert.deepStrictEqual(fieldFindings({ anyOf: [XY, { enum: [1] }] }, { anyOf: [{ enum: [1] }, XY] }).review, [
    '`1` moved from /properties/field/anyOf/1 to #/properties/field/anyOf/0',
    '`x` moved from /properties/field/anyOf/0 to #/properties/field/anyOf/1',
    '`y` moved from /properties/field/anyOf/0 to #/properties/field/anyOf/1',
  ]);
  // A definition whose $ref leads back to it adds nothing to itself.
  const loop = { loop: { ...XY, anyOf: [{ $ref: '#/$defs/loop' }, { enum: ['x'] }] } };
  assert.deepStrictEqual(fieldFindings({ $ref: '#/$defs/loop' }, { $ref: '#/$defs/loop', title: 'x' }, loop), { hard: [], review: [] });
  // A schema that holds itself: the place is followed as far as the base wrote it.
  const node = (child) => ({ properties: { kind: XY, child } });
  const viaDefs = { $ref: '#/$defs/node', $defs: { node: node({ $ref: '#/$defs/node' }) } };
  for (const [base, head] of [
    [node({ $ref: '#' }), viaDefs],
    [viaDefs, node({ $ref: '#' })],
  ]) {
    assert.ok(!schemaFindings(base, head).some((finding) => finding.startsWith('hard')), schemaFindings(base, head).join('; '));
  }
});

test('diffSurfaces: a name that left its pointer under a keyword the tool cannot read is hard, and the finding names the keyword', () => {
  const cases = [
    ['then', when('then', XY)],
    ['else', when('else', XY)],
    ['$ref: #xy', { $ref: '#xy' }],
    ['$ref: https://example.com/t.json#/$defs/xy', { $ref: 'https://example.com/t.json#/$defs/xy' }],
    ['$ref: other.json', { $ref: 'other.json' }],
    ['$dynamicRef', { $dynamicRef: '#xy' }],
    ['not', { $ref: '#/$defs/xy', not: { minLength: 3 } }],
    ['dependentSchemas', { $ref: '#/$defs/xy', dependentSchemas: { z: { enum: ['x'] } } }],
  ];
  for (const [keyword, head] of cases) {
    const { hard } = fieldFindings(XY, head, { xy: { $anchor: 'xy', ...XY } });
    assert.deepStrictEqual(
      hard,
      ['x', 'y'].map(
        (value) =>
          `\`${value}\` removed (/properties/field); this check cannot read \`${keyword}\` at that place, so it counts as removed: ` +
          'write that part another way, or name it in a breaking fragment',
      ),
    );
    // Nor does it follow a name inside the condition, but it does read what the condition refuses.
    if (['then', 'else'].includes(keyword)) {
      const inside = fieldFindings(head, when(keyword, { $ref: '#/$defs/xy' }), { xy: XY }).hard;
      assert.strictEqual(inside.filter((text) => text.includes(`this check cannot read \`${keyword}\``)).length, 2, inside.join('; '));
      assert.deepStrictEqual(fieldFindings(head, when(keyword, { enum: ['x'] })).hard, [`\`y\` removed (/properties/field/${keyword})`]);
    }
    // The same schema on both sides says nothing.
    assert.deepStrictEqual(fieldFindings(head, head, { xy: XY }), { hard: [], review: [] }, keyword);
  }
});

test('diffSurfaces: a property that patternProperties may still allow is hard, and the finding says so', () => {
  const closed = (fields, more) => ({ properties: fields, additionalProperties: false, ...more });
  assert.deepStrictEqual(fieldFindings(closed({ code: {}, old: {} }), closed({ code: {} }, { patternProperties: { '^o': {} } })).hard, [
    '`old` removed (/properties/field/properties/old); this check cannot read `patternProperties` at that place, so it counts as removed: ' +
      'write that part another way, or name it in a breaking fragment',
  ]);
});

test('diffSurfaces: a keyword the tool cannot read does not hide that a name which stayed written is no longer listed at its place', () => {
  const ref = { $ref: '#/$defs/xy' };
  const other = { $ref: 'other.json' };
  const narrowed = { ...ref, enum: ['x'] };
  const hard = (base, head) => fieldFindings(base, head, { xy: XY }).hard.map((text) => text.split(' ')[0]);
  // `y` stays in $defs, and the branch that used it no longer accepts it.
  assert.deepStrictEqual(hard(ref, { anyOf: [narrowed, other] }), ['`y`'], 'beside an unread branch');
  assert.deepStrictEqual(hard(ref, { allOf: [{ anyOf: [narrowed, {}] }, other] }), ['`y`'], 'beside a branch that says nothing');
  assert.deepStrictEqual(hard(when('then', ref), when('then', { anyOf: [narrowed, other] })), ['`y`'], 'under a condition');
  assert.deepStrictEqual(hard({ anyOf: [narrowed, other] }, narrowed), ['`y`'], 'the unread branch may have accepted it');
  assert.deepStrictEqual(hard({ anyOf: [narrowed, other] }, { anyOf: [narrowed, other], title: 'x' }), [], 'nothing changed');
  assert.deepStrictEqual(hard(ref, { allOf: [ref, other] }), [], 'still listed beside it');
});

test('diffSurfaces: the finding names each place the name entered once', () => {
  const schema = (names) => ({
    $defs: { s: { enum: ['x'] } },
    properties: Object.fromEntries(names.map((name) => [name, { $ref: '#/$defs/s' }])),
  });
  const file = 'src/shared/scripts/schemas/skf-setup-result-envelope.v1.json';
  const { hard } = diffTrees({ [file]: JSON.stringify(schema(['c'])) }, { [file]: JSON.stringify(schema(['d', 'e'])) });
  assert.deepStrictEqual(
    hard.filter((finding) => finding.kind === 'schema-enum').map((finding) => finding.text),
    [
      `shared: schema enum value \`x\` removed (${file}#/$defs/s, used at #/properties/c); the same name entered the schema at ` +
        '#/properties/d, #/properties/e: a breaking fragment that names it says whether it moved there',
    ],
  );
});

test('covered-surfaces, gate and pr: a schema that opens out past the limit stops the tool with exit 2 and its name', () => {
  // Each definition uses the next one twice: 2^20 places in 1.5 kB.
  const $defs = Object.fromEntries(
    Array.from({ length: 20 }, (_, index) => [
      `d${index}`,
      { properties: { l: { $ref: `#/$defs/d${index + 1}` }, r: { $ref: `#/$defs/d${index + 1}` } } },
    ]),
  );
  let deep = { enum: ['x'] };
  for (let level = 0; level < 3000; level += 1) deep = { properties: { p: deep } };
  for (const schema of [{ $defs: { ...$defs, d20: { enum: ['x'] } }, $ref: '#/$defs/d0' }, deep]) {
    const root = makeHistory({ main: { 'README.md': 'x\n' }, files: { [SCHEMA_FILE]: JSON.stringify(schema) } });
    const runs = [
      runTool(SURFACES_TOOL, ['--root', root, '--head', 'HEAD']),
      runTool(CHANGES_TOOL, ['gate', '--bump', 'minor', '--root', root]),
      runPr(root),
    ];
    for (const { status, out } of runs) {
      assert.strictEqual(status, 2, out.slice(0, 500));
      assert.match(
        out,
        new RegExp(`^error: ${SCHEMA_FILE.replaceAll('.', String.raw`\.`)}: with each \\$ref followed, it holds more than 2000 objects`),
      );
      assert.doesNotMatch(out, /\n\s+at /, 'no stack');
    }
  }
});

/** A schema with one object per key, which has the properties listed. */
function schemaObject(objects) {
  const properties = (names) => Object.fromEntries(names.map((name) => [name, { type: 'string' }]));
  return { properties: Object.fromEntries(Object.entries(objects).map(([name, names]) => [name, { properties: properties(names) }])) };
}

test('diffSurfaces: a schema rewritten so that each place keeps its values has nothing hard', () => {
  const inline = { properties: { status: { enum: ['a'] }, mode: { enum: ['a'] } } };
  const viaDefs = { $defs: { s: { enum: ['a'] } }, properties: { status: { $ref: '#/$defs/s' }, mode: { $ref: '#/$defs/s' } } };
  assert.deepStrictEqual(schemaFindings(inline, viaDefs), ['review moved a /$defs/s', 'review moved a /$defs/s']);
  assert.deepStrictEqual(schemaFindings(viaDefs, inline), ['review moved a /properties/mode', 'review moved a /properties/status']);
  // Made nullable: the object is now one of two branches.
  assert.deepStrictEqual(
    schemaFindings(
      { properties: { setup: { properties: { path: {} } } } },
      { properties: { setup: { oneOf: [{ type: 'null' }, { properties: { path: {} } }] } } },
    ),
    ['review moved path /properties/setup/oneOf/1/properties/path'],
  );
  // A definition's first $ref, and its last one, add and remove nothing by themselves.
  const unused = { $defs: { s: { enum: ['a'] } }, properties: { status: { type: 'string' } } };
  const used = { $defs: { s: { enum: ['a'] } }, properties: { status: { $ref: '#/$defs/s' } } };
  assert.deepStrictEqual(schemaFindings(unused, used), ['additive added a /$defs/s']);
  assert.deepStrictEqual(schemaFindings(used, unused), ['hard removed a /$defs/s']);
  // A definition that holds itself is read once per place.
  const tree = { $defs: { node: { properties: { kind: { enum: ['a'] }, child: { $ref: '#/$defs/node' } } } }, $ref: '#/$defs/node' };
  assert.deepStrictEqual(schemaFindings(tree, tree), []);
});

test('diffSurfaces: a value dropped from one place while it stays at another it already had is still hard', () => {
  const file = 'src/shared/scripts/schemas/skf-setup-result-envelope.v1.json';
  const base = { [file]: JSON.stringify({ properties: { a: { enum: ['x', 'y'] }, b: { enum: ['x'] } } }) };
  const head = { [file]: JSON.stringify({ properties: { a: { enum: ['y'] }, b: { enum: ['x'] } } }) };
  assert.deepStrictEqual(
    diffTrees(base, head).hard.map((finding) => finding.text),
    [`shared: schema enum value \`x\` removed (${file}#/properties/a)`],
  );
});

test('extractSurfaces: flags in the Headless inputs, Headless flag and Overrides rows, and bare --flags', () => {
  const found = surfaces.extractSurfaces(
    memoryTree({
      'src/skf-analyze-source/SKILL.md':
        '| **Headless inputs** | `--project-path <path>` (skip the prompt), `--pin <ref>` (pin) |\n| **Headless flag** | `--headless` / `-H` flips every gate |\n| **Auto flag** | `[auto]` requires `--auto-only` |\n',
      'src/skf-quick-skill/SKILL.md': '| **Overrides** | `--description`, `--batch <file>`, `--fail-fast` |\n',
      'src/skf-create-skill/SKILL.md':
        '| **Inputs** | brief_path [required], --batch [optional] |\n| **Headless** | pass --not-a-flag-row |\n',
    }),
  );
  assert.deepStrictEqual(
    [...found.items.values()]
      .filter((item) => item.kind === 'flag')
      .map((item) => `${item.workflow} ${item.token}`)
      .sort(),
    [
      'skf-analyze-source --headless',
      'skf-analyze-source --pin',
      'skf-analyze-source --project-path',
      'skf-analyze-source -H',
      'skf-create-skill --batch',
      'skf-quick-skill --batch',
      'skf-quick-skill --description',
      'skf-quick-skill --fail-fast',
    ],
  );
});

test('flagsInRow: a bare --flag is read, a flag inside a span that starts with other text is not', () => {
  const flags = surfaces.flagsInRow(
    '| **Inputs** | brief_path [required], --batch [optional]; `--all` (every skill); `run [--from=<x>]` |',
  );
  assert.deepStrictEqual([...flags.keys()], ['--batch', '--all']);
  assert.strictEqual(flags.get('--batch'), '--batch [optional]');
  assert.strictEqual(flags.get('--all'), '--all every skill run [--from=<x>]');
});

test('flagsInRow: long and short flags, values and the text after each', () => {
  const flags = surfaces.flagsInRow('| **Flags** | `--headless` / `-H` (skip); `--tier=<A\\|B>` (pick). `campaign resume [--from=<x>]` |');
  assert.deepStrictEqual([...flags.keys()], ['--headless', '-H', '--tier']);
  assert.strictEqual(flags.get('--headless'), '--headless /');
  assert.strictEqual(flags.get('-H'), '-h skip');
  assert.strictEqual(flags.get('--tier'), '--tier=<a b> pick campaign resume [--from=<x>]');
});

const ADD_BREAKING = 'if the workflow no longer accepts it, add a breaking fragment that names it';

// A workflow whose Overrides row lists its flags, as skf-campaign's did at v2.0.0.
const OVERRIDES_BASE = {
  'src/skf-campaign/SKILL.md':
    '# Campaign\n\n| Aspect | Detail |\n|---|---|\n| **Overrides** | `--brief <file>` (seed targets); `--headless` / `-H` (no prompts); `--from <skill>` (resume point); `-X` (extra) |\n',
  'src/skf-campaign/references/step-01-setup.md': 'Draw inputs from `--brief` when headless, not from --brief-file.\n',
  'src/skf-campaign/references/sub/resume.md': 'Pass --headless, or `-H`, to skip every prompt.\n',
  'src/skf-campaign/references/step-02.md': 'Every gate honours `--headless`.\n',
  'src/skf-campaign/references/step-03.md': 'In `--headless` runs, log each auto-decision.\n',
  'src/skf-campaign/templates/report.md': 'Headless: `--headless`\n',
};

test('diffSurfaces: a flag whose row is deleted while its workflow still names it is a review item, not hard', () => {
  const head = { ...OVERRIDES_BASE, 'src/skf-campaign/SKILL.md': '# Campaign\n\nThe overrides moved to the step files.\n' };
  const result = diffTrees(OVERRIDES_BASE, head);
  assert.deepStrictEqual(tokens(result.hard), ['--from', '-X'], describeFindings(result.hard));
  assert.deepStrictEqual(result.additive, [], describeFindings(result.additive));
  const movedOut = result.review.filter((finding) => finding.change === 'moved-out');
  assert.deepStrictEqual(
    movedOut.map((finding) => finding.text),
    [
      `skf-campaign: flag \`--brief\` left every flag row but is still named in src/skf-campaign/references/step-01-setup.md: ${ADD_BREAKING}`,
      `skf-campaign: flag \`--headless\` left every flag row but is still named in src/skf-campaign/references/step-02.md, src/skf-campaign/references/step-03.md, src/skf-campaign/references/sub/resume.md and 1 more file: ${ADD_BREAKING}`,
      `skf-campaign: flag \`-H\` left every flag row but is still named in src/skf-campaign/references/sub/resume.md: ${ADD_BREAKING}`,
    ],
  );
  assert.strictEqual(movedOut[0].where, 'src/skf-campaign/references/step-01-setup.md');
  assert.ok(
    movedOut.every((finding) => finding.group === 'review'),
    'every moved flag is for review',
  );
});

test('diffSurfaces: a moved-out flag comes first in the review group', () => {
  const head = {
    ...OVERRIDES_BASE,
    'src/skf-campaign/SKILL.md': '# Campaign\n\nThe overrides moved to the step files.\n',
    'src/skf-analyze-source/references/halts.md': 'halt_reason: "a-new-halt"\n',
  };
  const review = diffTrees(OVERRIDES_BASE, head).review;
  assert.deepStrictEqual(
    review.map((finding) => `${finding.change} ${finding.workflow} ${finding.token}`),
    [
      'moved-out skf-campaign --brief',
      'moved-out skf-campaign --headless',
      'moved-out skf-campaign -H',
      'added skf-analyze-source a-new-halt',
    ],
  );
});

// skf-setup's Flags row and step 1, trimmed, with the helper call of
// detect-and-tier.md that hands `--require-tier` on to skf-detect-tools.py.
const SETUP_BASE = {
  'src/skf-setup/SKILL.md':
    '# Setup\n\n| **Flags** | `--headless` / `-H` (skip prompts); `--require-tier=<Quick\\|Deep>` (halt below it); `--quiet` (envelope only); `--dry-run` (plan only) |\n\n1. Parse flags: `{quiet_mode}` is true on `--quiet`, `{dry_run}` on `--dry-run`, and `{require_tier}` comes from `--require-tier=<tier>`.\n',
  'src/skf-setup/references/detect-and-tier.md':
    'Build the Bash invocation: `uv run {detectToolsHelper} --project-root "{project-root}"`. If `{require_tier}` is non-null, append `--require-tier "{require_tier}"`. Then execute.\n',
  'src/skf-analyze-source/SKILL.md': '| **Headless inputs** | `--project-path <path>` (skip the prompt), `--pin <version>` (pin a tag) |\n',
  'src/skf-analyze-source/references/step-auto-scope.md': 'When `--pin` is provided, validate it.\n',
};

test("diffSurfaces: a flag named only in a helper call or in another program's command is removed, so hard", () => {
  const head = {
    ...SETUP_BASE,
    'src/skf-setup/SKILL.md':
      '# Setup\n\n| **Flags** | `--headless` / `-H` (skip prompts); `--quiet` (envelope only) |\n\n1. Parse flags: `{quiet_mode}` is true on `--quiet`. Preview a publish with `npm publish --dry-run`.\n',
    'src/skf-analyze-source/SKILL.md': '| **Headless inputs** | `--project-path <path>` (skip the prompt) |\n',
    'src/skf-analyze-source/references/step-auto-scope.md':
      'Validate the pin:\n\n```bash\nuv run {validatePinsHelper} --repo-url {project_path} \\\n  --pin {pin_value}\n```\n',
  };
  const result = diffTrees(SETUP_BASE, head);
  assert.deepStrictEqual(
    result.hard.map((finding) => finding.text),
    ['skf-analyze-source: flag `--pin` removed', 'skf-setup: flag `--dry-run` removed', 'skf-setup: flag `--require-tier` removed'],
  );
  assert.ok(!result.review.some((finding) => finding.change === 'moved-out'), describeFindings(result.review));
});

test('diffSurfaces: a flag named only in a note that it was renamed is removed, and the gate refuses a minor', () => {
  const head = {
    ...SETUP_BASE,
    'src/skf-setup/SKILL.md':
      '# Setup\n\n| **Flags** | `--headless` / `-H` (skip prompts); `--require-tier=<Quick\\|Deep>` (halt below it); `--silent` (envelope only); `--dry-run` (plan only) |\n\n1. Parse flags: `{quiet_mode}` is true on `--silent`, `{dry_run}` on `--dry-run`, and `{require_tier}` comes from `--require-tier=<tier>`. `--quiet` was renamed to `--silent`.\n',
  };
  const result = diffTrees(SETUP_BASE, head);
  assert.deepStrictEqual(
    result.hard.map((finding) => `${finding.change} ${finding.token}`),
    ['removed --quiet'],
  );
  assert.deepStrictEqual(tokens(result.additive), ['--silent']);
  const verdict = changes.evaluateGate({
    next: '2.3.0',
    bump: 'minor',
    current: '2.2.0',
    baseTag: 'v2.2.0',
    fragments: [frag('added')],
    surfaces: result,
  });
  assert.ok(
    verdict.refusals.some((refusal) => refusal.includes('no breaking fragment names `--quiet`')),
    verdict.refusals.join('\n'),
  );
});

test('diffSurfaces: a flag that leaves the rows as a new name enters them is a possible rename, so hard', () => {
  const head = {
    ...SETUP_BASE,
    'src/skf-setup/SKILL.md':
      '# Setup\n\n| **Flags** | `--headless` / `-H` (skip prompts); `--require-tier=<Quick\\|Deep>` (halt below it); `--silent` (envelope only); `--dry-run` (plan only) |\n\n1. Parse flags: `{quiet_mode}` is true on `--quiet`, `{dry_run}` on `--dry-run`, and `{require_tier}` comes from `--require-tier=<tier>`.\n',
  };
  const result = diffTrees(SETUP_BASE, head);
  assert.deepStrictEqual(
    result.hard.map((finding) => finding.text),
    [
      'skf-setup: flag `--quiet` left every flag row as `--silent` entered one, a possible rename (still named in src/skf-setup/SKILL.md; if the workflow still accepts `--quiet`, put it back in a flag row)',
    ],
  );
  assert.strictEqual(result.hard[0].change, 'possible-rename');
  assert.ok(!result.review.some((finding) => finding.change === 'moved-out'), describeFindings(result.review));
});

test('diffSurfaces: a flag the workflow already named entering a row is no rename, so the flag that left stays a review item', () => {
  const base = { ...SETUP_BASE, 'src/skf-setup/references/log.md': 'Log every probe when `--verbose` is set.\n' };
  const head = {
    ...base,
    'src/skf-setup/SKILL.md':
      '# Setup\n\n| **Flags** | `--headless` / `-H` (skip prompts); `--require-tier=<Quick\\|Deep>` (halt below it); `--verbose` (log probes); `--dry-run` (plan only) |\n\n1. Parse flags: `{quiet_mode}` is true on `--quiet`. The old `--silent` alias was removed, `{dry_run}` is true on `--dry-run`.\n',
  };
  const result = diffTrees(base, head);
  assert.deepStrictEqual(result.hard, [], describeFindings(result.hard));
  assert.deepStrictEqual(tokens(result.additive), ['--verbose']);
  assert.deepStrictEqual(
    result.review.filter((finding) => finding.change === 'moved-out').map((finding) => finding.token),
    ['--quiet'],
  );
});

test('diffSurfaces: a flag no file of its workflow names any more is hard, whatever other workflows or longer flags say', () => {
  const head = {
    'src/skf-campaign/SKILL.md': '# Campaign\n\n| **Overrides** | `--headless` / `-H` (no prompts) |\n',
    'src/skf-campaign/references/step-01-setup.md': 'Seed from `--brief-file`, never `--briefs`; run `tool -X` or tool -X.\n',
    'src/skf-campaign/references/notes.md': 'Resume with `--from-skill <x>`.\n',
    'src/skf-other/references/step.md': 'This workflow still takes `--brief`, `--from <skill>` and `-X`.\n',
  };
  const result = diffTrees(OVERRIDES_BASE, head);
  assert.deepStrictEqual(
    result.hard.map((finding) => finding.text),
    ['skf-campaign: flag `--brief` removed', 'skf-campaign: flag `--from` removed', 'skf-campaign: flag `-X` removed'],
  );
  assert.ok(!result.review.some((finding) => finding.change === 'moved-out'), describeFindings(result.review));
});

// skf-setup with its Invocation Contract in SKILL.md, and the same contract
// lifted into references/invocation-contract.md behind a one-line pointer.
const CONTRACT_ROWS =
  '| Aspect | Detail |\n|---|---|\n| **Flags** | `--headless` / `-H` (skip prompts); `--quiet` (envelope only); `--dry-run` (plan only) |\n| **Inputs** | `--tier=<Quick\\|Forge>` (pick a tier) |\n';
const CONTRACT_IN_SKILL = {
  'src/skf-setup/SKILL.md': `# Setup\n\n## Invocation Contract\n\n${CONTRACT_ROWS}\n## On Activation\n\nLoad \`references/detect.md\`.\n`,
  'src/skf-setup/references/detect.md': 'Parse flags: `{quiet_mode}` is true on `--quiet`, `{dry_run}` on `--dry-run`.\n',
};
const CONTRACT_LIFTED = {
  ...CONTRACT_IN_SKILL,
  'src/skf-setup/SKILL.md':
    '# Setup\n\n## Invocation Contract\n\nHeadless callers: see `references/invocation-contract.md`.\n\n## On Activation\n\nLoad `references/detect.md`.\n',
  'src/skf-setup/references/invocation-contract.md': `# Invocation Contract\n\n${CONTRACT_ROWS}`,
};

test('extractSurfaces: the flag rows of references/invocation-contract.md are read, those of other reference files are not', () => {
  const found = surfaces.extractSurfaces(
    memoryTree({
      ...CONTRACT_LIFTED,
      'src/skf-setup/SKILL.md': '# Setup\n\n| **Flags** | `--headless` (from SKILL.md) |\n',
      'src/skf-setup/references/headless-contract.md': '| **Flags** | `--not-read` (another reference file) |\n',
      'src/skf-setup/references/sub/invocation-contract.md': '| **Flags** | `--nested` (not the contract file) |\n',
      'src/skf-drop-skill/SKILL.md': '# Drop\n',
      'src/skf-drop-skill/references/invocation-contract.md': '| **Flags** | `--purge` (delete every version) |\n',
    }),
  );
  const flags = [...found.items.values()].filter((item) => item.kind === 'flag');
  assert.deepStrictEqual(flags.map((item) => `${item.workflow} ${item.token}`).sort(), [
    'skf-drop-skill --purge',
    'skf-setup --dry-run',
    'skf-setup --headless',
    'skf-setup --quiet',
    'skf-setup --tier',
    'skf-setup -H',
  ]);
  const headless = flags.find((item) => item.token === '--headless');
  assert.strictEqual(headless.where, 'src/skf-setup/SKILL.md, src/skf-setup/references/invocation-contract.md');
  assert.strictEqual(headless.detail, '--headless from skill md --headless /', 'one item, with the text of both rows, SKILL.md first');
  assert.strictEqual(flags.find((item) => item.token === '--quiet').where, 'src/skf-setup/references/invocation-contract.md');
  assert.deepStrictEqual(found.skillFiles, ['src/skf-drop-skill/SKILL.md', 'src/skf-setup/SKILL.md']);
  assert.deepStrictEqual(found.contractFiles, [
    'src/skf-drop-skill/references/invocation-contract.md',
    'src/skf-setup/references/invocation-contract.md',
  ]);
});

test('diffSurfaces: a flag row lifted from SKILL.md into references/invocation-contract.md, or moved back, is no change', () => {
  const none = { hard: [], additive: [], review: [] };
  assert.deepStrictEqual(diffTrees(CONTRACT_IN_SKILL, CONTRACT_LIFTED), none);
  assert.deepStrictEqual(diffTrees(CONTRACT_LIFTED, CONTRACT_IN_SKILL), none);
});

test('diffSurfaces: in a lifted contract, a flag that leaves the rows is removed and one that enters them added', () => {
  const head = {
    ...CONTRACT_LIFTED,
    'src/skf-setup/references/invocation-contract.md': CONTRACT_LIFTED['src/skf-setup/references/invocation-contract.md'].replace(
      '`--dry-run` (plan only)',
      '`--target-ref <ref>` (pin a ref)',
    ),
    'src/skf-setup/references/detect.md': 'Parse flags: `{quiet_mode}` is true on `--quiet`.\n',
  };
  const result = diffTrees(CONTRACT_IN_SKILL, head);
  assert.deepStrictEqual(
    result.hard.map((finding) => finding.text),
    ['skf-setup: flag `--dry-run` removed'],
  );
  assert.deepStrictEqual(
    result.additive.map((finding) => finding.text),
    ['skf-setup: flag `--target-ref` added'],
  );
  assert.deepStrictEqual(result.review, [], describeFindings(result.review));
});

// --- Tool minimums (src/shared/tool-requirements.yaml) ---

const TOOL_LIST = 'src/shared/tool-requirements.yaml';

/** A tool list: each tool key with [name, minimum or null]. */
function toolList(tools, tested = '1.0') {
  const lines = ['schema_version: 1', 'tools:'];
  for (const [key, [name, minimum]] of Object.entries(tools)) {
    lines.push(`  ${key}:`, `    name: ${name}`, `    minimum: ${minimum === null ? 'null' : `"${minimum}"`}`, `    tested: ["${tested}"]`);
  }
  return `${lines.join('\n')}\n`;
}

test('isSurfaceFile reads the tool list, and extractSurfaces a minimum for each tool that has one', () => {
  assert.strictEqual(surfaces.isSurfaceFile(TOOL_LIST), true);
  assert.strictEqual(surfaces.isSurfaceFile('src/shared/other.yaml'), false);
  const found = surfaces.extractSurfaces(memoryTree({ [TOOL_LIST]: toolList({ ast_grep: ['ast-grep', '0.45.3'], gh_cli: ['gh', null] }) }));
  const items = [...found.items.values()].filter((item) => item.kind === 'tool-minimum');
  assert.deepStrictEqual(
    items.map((item) => [item.workflow, item.token, item.detail, item.where]),
    [['requirements', 'ast-grep', '0.45.3', TOOL_LIST]],
  );
  assert.deepStrictEqual(surfaces.extractSurfaces(memoryTree({ [TOOL_LIST]: 'tools: [unclosed\n' })).items.size, 0);
});

test('diffSurfaces: a raised or new tool minimum is hard, a lowered or removed one additive, a tested version no surface', () => {
  const base = {
    [TOOL_LIST]: toolList({
      node: ['Node.js', '22'],
      git: ['git', '2.15'],
      ast_grep: ['ast-grep', '0.45.3'],
      gh_cli: ['gh', null],
      uv: ['uv', '0.4'],
      qmd: ['qmd', '2.0'],
    }),
  };
  const head = {
    [TOOL_LIST]: toolList(
      {
        node: ['Node.js', '22.0.0'],
        git: ['git', '2.20'],
        ast_grep: ['ast-grep', '0.44'],
        gh_cli: ['gh', '2.40'],
        uv: ['uv', null],
        ccc: ['ccc', '0.2'],
      },
      '9.9',
    ),
  };
  const result = diffTrees(base, head);
  assert.deepStrictEqual(
    result.hard.map((finding) => finding.text),
    [
      'requirements: tool minimum `ccc` added (0.2)',
      'requirements: tool minimum `gh` added (2.40)',
      'requirements: tool minimum `git` raised from 2.15 to 2.20',
    ],
  );
  assert.deepStrictEqual(
    result.additive.map((finding) => finding.text),
    [
      'requirements: tool minimum `ast-grep` lowered from 0.45.3 to 0.44',
      'requirements: tool minimum `qmd` removed (was 2.0)',
      'requirements: tool minimum `uv` removed (was 0.4)',
    ],
  );
  assert.deepStrictEqual(result.review, [], describeFindings(result.review));
  const verdict = changes.evaluateGate({
    next: '2.3.0',
    bump: 'minor',
    current: '2.2.0',
    baseTag: 'v2.2.0',
    fragments: [frag('added')],
    surfaces: result,
  });
  assert.ok(
    verdict.refusals.some((refusal) => refusal.includes('no breaking fragment names `git`')),
    verdict.refusals.join('\n'),
  );
  assert.ok(
    verdict.refusals.some((refusal) => refusal.includes('below the minimum major')),
    verdict.refusals.join('\n'),
  );
});

test('pr: a raised tool minimum needs a breaking fragment that names the tool', () => {
  const root = makeRepo();
  write(root, { [TOOL_LIST]: toolList({ ast_grep: ['ast-grep', '0.45.3'] }) });
  commitAll(root, 'tool list');
  git(root, ['checkout', '-q', '-b', 'feat/raise']);
  write(root, { [TOOL_LIST]: toolList({ ast_grep: ['ast-grep', '0.46.0'] }) });
  commitAll(root, 'raise');
  const raised = runPr(root);
  assert.strictEqual(raised.status, 1, raised.out);
  assert.match(
    raised.out,
    /tool minimum `ast-grep` raised from 0\.45\.3 to 0\.46\.0, and no breaking fragment on this branch names `ast-grep` in backticks/,
  );
  write(root, {
    'changes/raise-ast-grep.yaml':
      'type: breaking\nscope: requirements\nsummary: |\n  SKF now needs `ast-grep` 0.46.0 or newer.\nmigration: |\n  Run `npm install -g @ast-grep/cli@latest`.\n',
  });
  commitAll(root, 'fragment');
  const named = runPr(root);
  assert.strictEqual(named.status, 0, named.out);
  assert.match(named.out, /tool minimum `ast-grep` raised from 0\.45\.3 to 0\.46\.0 {2}\[named in changes\/raise-ast-grep\.yaml]/);
});

test('pr: a lowered or removed tool minimum needs an added or breaking fragment, never a changed one (CONTRIBUTING.md Tool Versions)', () => {
  const found = diffTrees(
    { [TOOL_LIST]: toolList({ ast_grep: ['ast-grep', '0.45.3'], qmd: ['qmd', '2.0'] }) },
    { [TOOL_LIST]: toolList({ ast_grep: ['ast-grep', '0.44'], qmd: ['qmd', null] }) },
  );
  assert.deepStrictEqual(
    found.additive.map((finding) => finding.change),
    ['lowered', 'removed'],
  );
  const failures = (type) =>
    changes.evaluatePullRequest({
      touched: [TOOL_LIST],
      fragments: [{ ...frag(type, { scope: 'requirements' }), status: 'A' }],
      surfaces: found,
    }).failures;
  for (const type of ['added', 'breaking']) assert.deepStrictEqual(failures(type), [], type);
  for (const type of ['changed', 'fixed']) {
    const refused = failures(type).join('\n');
    assert.match(refused, /`ast-grep` lowered from 0\.45\.3 to 0\.44, and no added or breaking fragment on this branch covers it/, type);
    assert.match(refused, /`qmd` removed \(was 2\.0\), and no added or breaking fragment on this branch covers it/, type);
  }
});

test('backtest v2.2.0..working tree: a breaking fragment names every tool minimum since v2.2.0', () => {
  if (!needRefs(['v2.2.0'])) return 'skip';
  const minimums = surfaces.compareRefs(ROOT, 'v2.2.0', null).hard.filter((finding) => finding.kind === 'tool-minimum');
  for (const token of ['Node.js', 'Python', 'git', 'ast-grep']) assert.ok(tokens(minimums).includes(token), token);
  const breaking = changes.readFragments(ROOT).fragments.filter((fragment) => fragment.data && fragment.data.type === 'breaking');
  const unnamed = minimums.filter((finding) => !breaking.some((fragment) => changes.namesToken(fragment, finding.token)));
  assert.deepStrictEqual(unnamed, [], describeFindings(unnamed));
});

test('schemaWorkflow names the workflow a result-envelope schema belongs to', () => {
  const workflows = ['skf-setup', 'skf-update-skill', 'skf-brief-skill', 'skf-create-skill', 'skf-create-stack-skill'];
  assert.strictEqual(surfaces.schemaWorkflow('src/shared/scripts/schemas/skf-setup-result-envelope.v1.json', workflows), 'skf-setup');
  assert.strictEqual(
    surfaces.schemaWorkflow('src/shared/scripts/schemas/skf-update-result-envelope.v1.json', workflows),
    'skf-update-skill',
  );
  assert.strictEqual(surfaces.schemaWorkflow('src/shared/scripts/schemas/skf-brief-result-envelope.v1.json', workflows), 'skf-brief-skill');
  assert.strictEqual(surfaces.schemaWorkflow('src/shared/scripts/schemas/skf-create-result-envelope.v1.json', workflows), 'shared');
  assert.strictEqual(surfaces.schemaWorkflow('src/shared/scripts/schemas/skill-brief.v1.json', workflows), 'shared');
});

test('parseCatFileBatch reads sizes in bytes and marks missing objects', () => {
  const body = 'hé\n';
  const buffer = Buffer.concat([
    Buffer.from(`aaa blob ${Buffer.byteLength(body)}\n`),
    Buffer.from(body),
    Buffer.from('\nbbb missing\nccc blob 0\n\n'),
  ]);
  assert.deepStrictEqual(surfaces.parseCatFileBatch(buffer), [body, null, '']);
});

test('covered-surfaces CLI: a ref that does not resolve exits 2', () => {
  const { status, out } = runTool(SURFACES_TOOL, ['--root', ROOT, '--base', 'refs/tags/does-not-exist']);
  assert.strictEqual(status, 2, out);
  assert.match(out, /ref refs\/tags\/does-not-exist not found/);
});

// --- Floors on this checkout ---

/** The folder this checkout keeps its skills in: skills/ (SKF 13) or src/ (SKF 12). */
const CHECKOUT_SKILLS = require(path.join(ROOT, 'tools', 'layout.js')).layoutOf(ROOT).skillsRoot;

test('real tree: all 16 workflow SKILL.md files and every references/invocation-contract.md are read', () => {
  const found = surfaces.extractSurfaces(surfaces.workingTree(ROOT));
  const onDisk = (file) =>
    fs
      .readdirSync(path.join(ROOT, CHECKOUT_SKILLS))
      .filter((name) => name.startsWith('skf-') && fs.existsSync(path.join(ROOT, CHECKOUT_SKILLS, name, file)))
      .map((name) => `${CHECKOUT_SKILLS}/${name}/${file}`)
      .sort();
  assert.strictEqual(onDisk('SKILL.md').length, 16);
  assert.deepStrictEqual(found.skillFiles, onDisk('SKILL.md'));
  assert.ok(
    found.contractFiles.includes(`${CHECKOUT_SKILLS}/skf-brief-skill/references/invocation-contract.md`),
    found.contractFiles.join(', '),
  );
  assert.deepStrictEqual(found.contractFiles, onDisk('references/invocation-contract.md'));
});

/**
 * The surface files of this checkout before and after a lift of every
 * SKILL.md "## Invocation Contract" section to the end of the workflow's
 * references/invocation-contract.md, behind a one-line pointer, as #600 lifts
 * the headless-only contracts.
 */
function liftEveryInvocationContract() {
  const tree = surfaces.workingTree(ROOT);
  const before = {};
  for (const file of tree.files.filter((name) => surfaces.isSurfaceFile(name))) before[file] = tree.read(file);
  const after = { ...before };
  for (const [file, text] of Object.entries(before)) {
    const skill = new RegExp(`^${CHECKOUT_SKILLS}/(skf-[^/]+)/SKILL\\.md$`).exec(file);
    const start = skill ? text.search(/^## Invocation Contract[ \t]*$/m) : -1;
    if (start === -1) continue;
    const next = text.slice(start + 3).search(/^## /m);
    const end = next === -1 ? text.length : start + 3 + next;
    const contract = `${CHECKOUT_SKILLS}/${skill[1]}/references/invocation-contract.md`;
    after[file] =
      `${text.slice(0, start)}## Invocation Contract\n\nHeadless callers: see \`references/invocation-contract.md\`.\n\n${text.slice(end)}`;
    after[contract] = `${before[contract] ?? '# Invocation Contract\n'}\n${text.slice(start, end)}`;
  }
  return { before, after };
}

test('real tree: lifting every Invocation Contract section into references/invocation-contract.md changes no covered item', () => {
  const { before, after } = liftEveryInvocationContract();
  const base = surfaces.extractSurfaces(memoryTree(before));
  const head = surfaces.extractSurfaces(memoryTree(after));
  const inContracts = (found) =>
    [...found.items.values()].filter((item) => item.kind === 'flag' && item.where.includes('/references/invocation-contract.md')).length;
  assert.ok(
    inContracts(head) > inContracts(base),
    'no SKILL.md flag row is left to lift: every contract was lifted, so this test no longer exercises the move',
  );
  const result = surfaces.diffSurfaces(base, head);
  const all = [...result.hard, ...result.additive, ...result.review];
  assert.deepStrictEqual(all, [], describeFindings(all));
});

test('real tree: CA, --target-ref and the other surfaces v3.0.0 adds are found, write_failure is gone', () => {
  const found = surfaces.extractSurfaces(surfaces.workingTree(ROOT));
  const items = [...found.items.values()];
  // Setup Forge is skf-init-forge from SKF 13 on; its envelope keeps the skf_setup key.
  const setup = found.workflows.includes('skf-init-forge') ? 'skf-init-forge' : 'skf-setup';
  const has = (kind, workflow, token) => items.some((item) => item.kind === kind && item.workflow === workflow && item.token === token);
  assert.ok(has('menu-code', 'skf-forger', 'CA'), 'menu code CA');
  assert.ok(has('flag', 'skf-update-skill', '--target-ref'), 'skf-update-skill --target-ref');
  assert.ok(has('preference', 'preferences', 'tessl_review_workspace'), 'preference tessl_review_workspace');
  assert.ok(has('exit-code', 'skf-quick-skill', '9'), 'skf-quick-skill exit 9');
  assert.ok(has('exit-code', 'skf-create-stack-skill', '5'), 'skf-create-stack-skill exit 5');
  assert.ok(has('pipeline-alias', 'skf-forger', 'forge-auto'), 'alias forge-auto');
  assert.ok(
    items.some((item) => item.kind === 'pipeline-alias' && item.token === 'deepwiki' && item.detail === 'deprecated'),
    'deepwiki counts as a deprecated alias',
  );
  assert.ok(!items.some((item) => item.token === 'write_failure'), 'write_failure is gone');
  const status = items.filter(
    (item) => item.kind === 'schema-enum' && item.workflow === setup && item.where.endsWith('/skf_setup/properties/status'),
  );
  assert.deepStrictEqual(status.map((item) => item.token).sort(), ['blocked', 'success', 'tier_failure']);
});

test('real tree: the flags of AN, QS and CS outside a Flags row are found', () => {
  const items = [...surfaces.extractSurfaces(surfaces.workingTree(ROOT)).items.values()];
  const has = (workflow, token) => items.some((item) => item.kind === 'flag' && item.workflow === workflow && item.token === token);
  for (const token of ['--project-path', '--pin', '--target-ref', '--headless', '-H']) assert.ok(has('skf-analyze-source', token), token);
  for (const token of ['--batch', '--fail-fast', '--no-active-pointer']) assert.ok(has('skf-quick-skill', token), token);
  assert.ok(has('skf-create-skill', '--batch'), 'the bare --batch in the Inputs row');
});

const FLAG_WORKFLOWS_AT_PIN = [
  'skf-analyze-source',
  'skf-create-skill',
  'skf-drop-skill',
  'skf-export-skill',
  'skf-quick-skill',
  'skf-refine-architecture',
  'skf-rename-skill',
  'skf-setup',
  'skf-test-skill',
  'skf-update-skill',
  'skf-verify-stack',
];

test(`real tree: every workflow with flags at ${PINNED_COMMIT} still has flags (a renamed flag row goes blind)`, () => {
  if (!needRefs([PINNED_COMMIT])) return 'skip';
  const withFlags = (tree) =>
    [
      ...new Set([...surfaces.extractSurfaces(tree).items.values()].filter((item) => item.kind === 'flag').map((item) => item.workflow)),
    ].sort();
  assert.deepStrictEqual(withFlags(surfaces.refTree(ROOT, PINNED_COMMIT)), FLAG_WORKFLOWS_AT_PIN);
  const head = surfaces.workingTree(ROOT);
  const now = new Set(withFlags(head));
  // A workflow renamed since (skf-setup is skf-init-forge from SKF 13 on) keeps its flags under its new name.
  const renamed = new Map(surfaces.extractSurfaces(head).renames.map(({ from, to }) => [from, to]));
  const blind = FLAG_WORKFLOWS_AT_PIN.filter((workflow) => !now.has(renamed.get(workflow) ?? workflow));
  assert.deepStrictEqual(blind, [], `no flag is read from ${blind.join(', ')}: was its Flags or Inputs row renamed?`);
});

// --- Backtests against the real history ---

test('backtest v1.9.0..v2.0.0: the hard group holds only the onboard alias', () => {
  if (!needRefs(['v1.9.0', 'v2.0.0'])) return 'skip';
  const report = surfaces.compareRefs(ROOT, 'v1.9.0', 'v2.0.0');
  assert.deepStrictEqual(tokens(report.hard), ['onboard'], describeFindings(report.hard));
  assert.strictEqual(report.hard[0].kind, 'pipeline-alias');
});

test('backtest v2.0.0..v2.0.1: skf-campaign dropped its Overrides row but kept its flags, so they are review items', () => {
  if (!needRefs(['v2.0.0', 'v2.0.1'])) return 'skip';
  const report = surfaces.compareRefs(ROOT, 'v2.0.0', 'v2.0.1');
  assert.deepStrictEqual(report.hard, [], describeFindings(report.hard));
  const movedOut = report.review.filter((finding) => finding.change === 'moved-out');
  assert.deepStrictEqual(
    movedOut.map((finding) => `${finding.workflow} ${finding.token}`),
    ['skf-campaign --brief', 'skf-campaign --from', 'skf-campaign --headless', 'skf-campaign --manifest', 'skf-campaign -H'],
  );
  assert.ok(
    movedOut.every((finding) => finding.where.split(', ').includes('src/skf-campaign/SKILL.md')),
    'each one is still in the step-4 table of SKILL.md',
  );
});

test('backtest: of every consecutive pair of stable tags up to v2.2.0, only v1.9.0..v2.0.0 has a hard item', () => {
  if (!needRefs(['v1.9.0', 'v2.0.0', 'v2.0.1', 'v2.2.0'])) return 'skip';
  const stable = git(ROOT, ['tag', '--list', 'v[0-9]*', '--sort=v:refname'])
    .split('\n')
    .filter((tag) => tag && !tag.includes('-'));
  const tags = stable.slice(0, stable.indexOf('v2.2.0') + 1);
  const withHard = [];
  for (const [index, tag] of tags.entries()) {
    if (index === 0) continue;
    const report = surfaces.compareRefs(ROOT, tags[index - 1], tag);
    if (report.hard.length > 0) withHard.push(`${tags[index - 1]}..${tag}: ${tokens(report.hard).join(', ')}`);
  }
  assert.ok(tags.length > 2, `stable tags: ${tags.join(' ')}`);
  assert.deepStrictEqual(withHard, ['v1.9.0..v2.0.0: onboard']);
});

const V3_ADDITIVE = [
  'preferences: preference key `tessl_review_workspace` added',
  'skf-create-stack-skill: exit code `5` added (state-conflict)',
  'skf-forger: Ferris menu code `CA` added',
  'skf-quick-skill: exit code `9` added (state-conflict)',
  'skf-update-skill: flag `--target-ref` added',
];

test(`backtest v2.2.0..${PINNED_COMMIT}: write_failure is hard, and exactly five additions`, () => {
  if (!needRefs(['v2.2.0', PINNED_COMMIT])) return 'skip';
  const report = surfaces.compareRefs(ROOT, 'v2.2.0', PINNED_COMMIT);
  assert.deepStrictEqual(tokens(report.hard), ['write_failure'], describeFindings(report.hard));
  assert.deepStrictEqual(
    report.additive.map((finding) => finding.text),
    V3_ADDITIVE,
  );
});

// A smoke test only: later changes may rightly change what HEAD reports, and
// the exact result is pinned by the backtest above.
test('smoke: the last stable tag compares with HEAD', () => {
  const tag = surfaces.lastStableTag(ROOT);
  if (!tag) {
    if (IN_CI) throw new Error('no stable release tag: run git fetch --tags');
    console.log('  no stable release tag: run git fetch --tags');
    return 'skip';
  }
  const report = surfaces.compareRefs(ROOT, tag, 'HEAD');
  for (const group of surfaces.GROUPS) assert.ok(Array.isArray(report[group]), group);
});

// --- tools/layout.js and the SKF 13 layout ---

const layout = require(path.join(ROOT, 'tools', 'layout.js'));
const V13_FIXTURE = path.join(__dirname, 'fixtures', 'v13-layout');

/** Every file under `dir`, by its path relative to it written with /, as text. */
function readFolder(dir) {
  const files = {};
  const walk = (rel) => {
    for (const entry of fs.readdirSync(path.join(dir, rel), { withFileTypes: true })) {
      const child = rel ? `${rel}/${entry.name}` : entry.name;
      if (entry.isDirectory()) walk(child);
      else files[child] = fs.readFileSync(path.join(dir, child), 'utf8');
    }
  };
  walk('');
  return files;
}

const V13_FILES = readFolder(V13_FIXTURE);
const V12_MODULE_YAML = [
  'code: skf',
  'skills_output_folder:',
  '  prompt: x',
  'forge_data_folder:',
  '  prompt: x',
  'sidecar_path:',
  '  prompt: false',
  'health_check_repo:',
  '  prompt: false',
  'agents:',
  '  - code: skf-forger',
  '',
].join('\n');

/**
 * The SKF 12 tree the v13 fixture moves from: the record's scripts/ back to
 * src/ (its helpers and schemas to src/shared/scripts/), skf-init-forge back
 * to skf-setup, and the install config keys in src/module.yaml (with the
 * agents roster, which v13 moves to roster.toml).
 */
function v12Twin(files) {
  const twin = { 'src/module.yaml': V12_MODULE_YAML };
  for (const [file, text] of Object.entries(files)) {
    if (/^skills\/[^/]+\/bmod\.toml$/.test(file) || file === 'skills/bmod-skf/retired.toml' || file === 'skills/bmod-skf/SKILL.md')
      continue;
    const moved = file
      .replace(/^skills\/bmod-skf\/scripts\/(schemas\/|[^/]+\.py$)/, 'src/shared/scripts/$1')
      .replace(/^skills\/bmod-skf\/scripts\//, 'src/')
      .replace(/^skills\/skf-init-forge\//, 'src/skf-setup/')
      .replace(/^skills\//, 'src/');
    twin[moved] = text.replaceAll('skf-init-forge', 'skf-setup');
  }
  return twin;
}

function tomlError(pattern) {
  return (error) => error instanceof layout.TomlError && pattern.test(error.message);
}

test('parseToml: tables, arrays of tables, dotted and quoted keys, the four string forms, numbers, arrays and inline tables', () => {
  const doc = layout.parseToml(
    [
      '# a comment',
      String.raw`title = "a \"quoted\" \u0041 word\t" # a trailing comment`,
      String.raw`literal = 'C:\path\no escape'`,
      'multi = """',
      'first line',
      String.raw`joined \ `,
      '   here"""',
      "raw = '''",
      '[not a table]',
      "'''",
      'ends = """two "quotes"""""',
      'ints = [1, +2, -3, 1_000, 0x1F, 0o17, 0b101]',
      'floats = [1.5, -2e3, inf, -inf]',
      'flags = [true, false]',
      'nested = [',
      '  [1, 2], # a comment in an array',
      '  ["a"],',
      '  [],',
      ']',
      'site."quoted key".deep = 1',
      '',
      '[bmod]',
      'code = "skf"',
      'required = [{ skill = "bmad", version = "7.2.1" }, { skill = "x", nested = { a = 1 } }]',
      '',
      '[[bmod.items]]',
      'key = "a"',
      '[[bmod.items]]',
      'key = "b"',
      '[bmod.items.sub]',
      'deep = true',
      '',
      '[bmod.defaults]',
      'empty = ""',
      "'odd key' = 2",
      '',
    ].join('\r\n'),
  );
  assert.strictEqual(doc.title, 'a "quoted" A word\t');
  assert.strictEqual(doc.literal, String.raw`C:\path\no escape`);
  assert.strictEqual(doc.multi, 'first line\r\njoined here');
  assert.strictEqual(doc.raw, '[not a table]\r\n');
  assert.strictEqual(doc.ends, 'two "quotes""');
  assert.deepStrictEqual(doc.ints, [1, 2, -3, 1000, 31, 15, 5]);
  assert.deepStrictEqual(doc.floats, [1.5, -2000, Infinity, -Infinity]);
  assert.deepStrictEqual(doc.flags, [true, false]);
  assert.deepStrictEqual(doc.nested, [[1, 2], ['a'], []]);
  assert.deepStrictEqual(doc.site, { 'quoted key': { deep: 1 } });
  assert.deepStrictEqual(doc.bmod, {
    code: 'skf',
    required: [
      { skill: 'bmad', version: '7.2.1' },
      { skill: 'x', nested: { a: 1 } },
    ],
    items: [{ key: 'a' }, { key: 'b', sub: { deep: true } }],
    defaults: { empty: '', 'odd key': 2 },
  });
});

test('parseToml: what it cannot read is refused with its line, and tryParseToml gives null', () => {
  for (const [text, pattern] of [
    ['a = 1\na = 2', /^line 2: a is defined twice/],
    ['[t]\nx = 1\n[t]', /^line 3: \[t] is defined twice/],
    ['d = 1979-05-27', /dates and times are not supported/],
    ['t = 07:32:00', /dates and times are not supported/],
    ['s = "open\nnext = 1', /^line 1: a "\.\.\." string is not closed on its line/],
    ['m = """never closed', /a """ string is not closed/],
    ['x = [1, 2', /expected , or ] in an array/],
    ['k = value', /expected a value/],
    ['__proto__ = 1', /__proto__ is not supported/],
    ['a = 1 b = 2', /unexpected "b" after a value/],
    ['i = { a = 1 }\ni.b = 2', /^line 2: i\.b: i is already a value/],
    ['[[a]]\n[a.b]\nx = 1\n[a]', /^line 4: \[a] is defined twice/],
    [String.raw`e = "\q"`, /unknown escape \\q/],
    ['= 1', /expected a key/],
  ]) {
    assert.throws(() => layout.parseToml(text), tomlError(pattern), text);
    assert.strictEqual(layout.tryParseToml(text), null, text);
  }
  assert.strictEqual(layout.tryParseToml(null), null);
  assert.deepStrictEqual(layout.parseToml('\uFEFF\n# only a comment\n'), {});
});

test("layout readers: the fixture record's code, config keys and renames, and nothing from what is missing", () => {
  const manifest = layout.parseToml(V13_FILES['skills/bmod-skf/bmod.toml']);
  assert.strictEqual(layout.recordCode(manifest), 'skf');
  assert.deepStrictEqual(layout.configKeys(manifest), [
    'skills_output_folder',
    'forge_data_folder',
    'sidecar_path',
    'health_check_repo',
    'health_check_autosubmit',
  ]);
  assert.strictEqual(manifest.bmod.post_install_message, 'Skill Forge is ready.\n[not_a_table]\nkey = "not a key either"\n');
  assert.strictEqual(manifest.bmod.scripts.length, 2);
  assert.deepStrictEqual(layout.retiredRenames(layout.parseToml(V13_FILES['skills/bmod-skf/retired.toml'])), [
    { from: 'skf-setup', to: 'skf-init-forge' },
  ]);
  assert.deepStrictEqual(layout.configKeys(null), []);
  assert.deepStrictEqual(layout.configKeys({ bmod: { config_questions: [{ prompt: 'no key' }, 'x'], config_defaults: [] } }), []);
  assert.deepStrictEqual(layout.retiredRenames({ renamed: [{ from: 'a' }, 'x', { from: 'b', to: 'c', extra: 1 }] }), [
    { from: 'b', to: 'c' },
  ]);
  assert.strictEqual(layout.recordCode({ skill: { bmod: 'bmod-skf' } }), null);
  assert.strictEqual(layout.recordCode({ bmod: { code: '' } }), null);
});

test('detectLayout: the record marks v13, module.yaml v12, and a tree with neither reads as v12', () => {
  const make = (files) => {
    const root = fs.mkdtempSync(path.join(os.tmpdir(), 'skf-layout-'));
    tmpRoots.push(root);
    write(root, files);
    return root;
  };
  const empty = make({});
  const v12 = make({ 'src/module.yaml': 'code: skf\n', 'skills/compiled/SKILL.md': '# dogfood output\n' });
  const both = make({ 'src/module.yaml': 'code: skf\n', 'skills/bmod-skf/bmod.toml': '[bmod]\n' });
  const name = (found) => (found ? found.name : null);
  assert.deepStrictEqual(
    [empty, v12, V13_FIXTURE, both].map((root) => name(layout.detectLayout(root))),
    [null, 'v12', 'v13', 'v13'],
  );
  assert.strictEqual(layout.layoutOf(empty).name, 'v12');
  assert.deepStrictEqual(
    [empty, v12, V13_FIXTURE, both].map((root) => layout.skillRoots(root)),
    [['src'], ['src'], ['skills'], ['src', 'skills']],
  );
  assert.deepStrictEqual(
    [['src/module.yaml'], ['skills/bmod-skf/bmod.toml', 'src/module.yaml'], ['skills/skf-x/SKILL.md'], []].map((files) =>
      name(layout.detectLayoutFromFiles(files)),
    ),
    ['v12', 'v13', null, null],
  );
  assert.strictEqual(layout.layoutOfFiles([]).name, 'v12');
});

test('the layout paths: each v13 path is in the fixture, and _bmad/skf/ maps to src/ or the record', () => {
  const { v12, v13 } = layout.LAYOUTS;
  assert.deepStrictEqual(
    [v12.toolRequirements, v12.schemasDir, v12.pipelineContracts, v12.preferences, v12.forgerSkill, v12.moduleConfig],
    [
      'src/shared/tool-requirements.yaml',
      'src/shared/scripts/schemas',
      'src/shared/references/pipeline-contracts.md',
      'src/forger/preferences.yaml',
      'src/skf-forger/SKILL.md',
      'src/module.yaml',
    ],
  );
  for (const rel of [
    v13.marker,
    v13.toolRequirements,
    v13.schemasDir,
    v13.pipelineContracts,
    v13.preferences,
    v13.forgerSkill,
    v13.moduleConfig,
    v13.retiredFile,
    v13.moduleRoot,
    v13.helpersDir,
    `${v13.recordDir}/SKILL.md`,
  ]) {
    assert.ok(fs.existsSync(path.join(V13_FIXTURE, rel)), rel);
  }
  assert.strictEqual(v13.recordName, 'bmod-skf');
  assert.deepStrictEqual([v12.installedModuleRoot, v13.installedModuleRoot], ['_bmad/skf', '_bmad/skf/scripts']);
  assert.strictEqual(layout.installedToRepo(v12, 'shared/x.md'), 'src/shared/x.md');
  assert.strictEqual(layout.installedToRepo(v13, 'scripts/shared/x.md'), 'skills/bmod-skf/scripts/shared/x.md');
  assert.strictEqual(layout.installedToRepo(v13, ''), 'skills/bmod-skf');
});

test('covered surfaces: a v13 tree is read in its own layout, on disk and in memory', () => {
  const tree = surfaces.workingTree(V13_FIXTURE);
  assert.strictEqual(tree.layout.name, 'v13');
  assert.ok(
    tree.files.every((file) => file.startsWith('skills/')),
    tree.files.join(', '),
  );
  for (const found of [surfaces.extractSurfaces(tree), surfaces.extractSurfaces(memoryTree(V13_FILES))]) {
    const list = (kind) =>
      [...found.items.values()]
        .filter((item) => item.kind === kind)
        .map((item) => `${item.workflow} ${item.token}`)
        .sort();
    assert.strictEqual(found.layout, 'v13');
    assert.deepStrictEqual(list('menu-code'), ['skf-forger KI', 'skf-forger SF']);
    assert.deepStrictEqual(list('pipeline-alias'), ['skf-forger forge']);
    assert.deepStrictEqual(list('flag'), ['skf-init-forge --headless', 'skf-init-forge --tier', 'skf-init-forge -H']);
    assert.deepStrictEqual(list('exit-code'), ['skf-init-forge 0', 'skf-init-forge 3']);
    assert.deepStrictEqual(list('halt-reason'), ['skf-init-forge tier-missing']);
    assert.deepStrictEqual(list('error-phase'), ['skf-init-forge step 1:detect-tools']);
    assert.deepStrictEqual(list('preference'), ['preferences headless_mode', 'preferences tier_override']);
    assert.deepStrictEqual(list('config'), [
      'module config forge_data_folder',
      'module config health_check_autosubmit',
      'module config health_check_repo',
      'module config sidecar_path',
      'module config skills_output_folder',
    ]);
    // The schema keeps its skf-setup name; retired.toml gives the workflow's new one.
    assert.deepStrictEqual(list('schema-enum'), [
      'skf-init-forge Forge',
      'skf-init-forge Quick',
      'skf-init-forge blocked',
      'skf-init-forge success',
    ]);
    assert.deepStrictEqual(list('tool-minimum'), ['requirements Node.js', 'requirements ast-grep']);
    assert.deepStrictEqual(found.skillFiles, ['skills/skf-forger/SKILL.md', 'skills/skf-init-forge/SKILL.md']);
    assert.deepStrictEqual(found.renames, [{ from: 'skf-setup', to: 'skf-init-forge' }]);
  }
  const { v12, v13 } = layout.LAYOUTS;
  assert.deepStrictEqual(
    ['skills/bmod-skf/bmod.toml', 'skills/bmod-skf/retired.toml', 'skills/bmod-skf/roster.toml', 'src/module.yaml'].map((file) =>
      surfaces.isSurfaceFile(file),
    ),
    [true, true, false, true],
  );
  assert.strictEqual(surfaces.isSurfaceFile('skills/bmod-skf/bmod.toml', v12), false);
  assert.strictEqual(surfaces.isSurfaceFile('src/module.yaml', v13), false);
  assert.strictEqual(surfaces.isSurfaceFile('skills/bmod-skf/scripts/schemas/x.json', v13), true);
});

const V12_TO_V13_HARD = ['skf-setup: workflow `skf-setup` renamed to `skf-init-forge`'];
const V12_TO_V13_REVIEW = [
  'module config: install config key `agents` removed',
  'module config: install config key `health_check_autosubmit` added',
];

function assertV12ToV13(result) {
  const context = describeFindings([...result.hard, ...result.additive, ...result.review]);
  assert.deepStrictEqual(
    result.hard.map((finding) => finding.text),
    V12_TO_V13_HARD,
    context,
  );
  assert.deepStrictEqual(
    result.hard.map((finding) => [finding.kind, finding.change, finding.token, finding.where]),
    [['workflow', 'renamed', 'skf-setup', 'skills/bmod-skf/retired.toml']],
  );
  assert.deepStrictEqual(result.additive, [], context);
  assert.deepStrictEqual(result.review.map((finding) => finding.text).sort(), V12_TO_V13_REVIEW, context);
}

test('diffSurfaces: a v12 tree against the same tree moved to v13 finds only the rename and the config keys that changed', () => {
  const twin = v12Twin(V13_FILES);
  assert.strictEqual(surfaces.extractSurfaces(memoryTree(twin)).layout, 'v12');
  assert.ok(
    twin['src/shared/scripts/schemas/skf-setup-result-envelope.v1.json'] && twin['src/skf-setup/SKILL.md'],
    Object.keys(twin).join(', '),
  );
  assertV12ToV13(diffTrees(twin, V13_FILES));
});

test('diffSurfaces: a rename needs a record of it and both folders to agree', () => {
  const twin = v12Twin(V13_FILES);
  // retired.toml names no rename: skf-setup's items are removed, skf-init-forge's added.
  const unrecorded = diffTrees(twin, { ...V13_FILES, 'skills/bmod-skf/retired.toml': 'renamed = []\n' });
  assert.ok(!unrecorded.hard.some((finding) => finding.kind === 'workflow'), describeFindings(unrecorded.hard));
  assert.ok(
    unrecorded.hard.some((finding) => finding.text === 'skf-setup: flag `--headless` removed'),
    describeFindings(unrecorded.hard),
  );
  assert.ok(unrecorded.additive.some((finding) => finding.text === 'skf-init-forge: flag `--headless` added'));
  // No retired.toml: KNOWN_RENAMES stands in for it, in a v13 head and in a v12 one.
  const withoutRetired = { ...V13_FILES, 'skills/bmod-skf/retired.toml': null };
  delete withoutRetired['skills/bmod-skf/retired.toml'];
  const fallback = diffTrees(twin, withoutRetired);
  assert.deepStrictEqual(
    fallback.hard.map((finding) => [finding.text, finding.where]),
    [[V12_TO_V13_HARD[0], '']],
  );
  assert.deepStrictEqual(surfaces.KNOWN_RENAMES, [{ from: 'skf-setup', to: 'skf-init-forge' }]);
  const v12Renamed = Object.fromEntries(
    Object.entries(twin).map(([file, text]) => [file.replace('src/skf-setup/', 'src/skf-init-forge/'), text]),
  );
  assert.deepStrictEqual(
    diffTrees(twin, v12Renamed).hard.map((finding) => finding.text),
    V12_TO_V13_HARD,
  );
  // The head keeps the old folder too, or the base already had the new one: no rename.
  const kept = { ...V13_FILES, 'skills/skf-setup/SKILL.md': V13_FILES['skills/skf-init-forge/SKILL.md'] };
  assert.ok(!diffTrees(twin, kept).hard.some((finding) => finding.kind === 'workflow'));
  assert.deepStrictEqual(diffTrees(V13_FILES, V13_FILES), { hard: [], additive: [], review: [] });
  assert.deepStrictEqual(
    surfaces.appliedRenames({ workflows: ['skf-a'] }, { workflows: ['skf-b'], renames: [{ from: 'skf-a', to: 'skf-c' }] }).size,
    0,
  );
});

test('compareRefs: a v12 tag against the v13 commit that moves it, from git and from the working tree', () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'skf-layout-'));
  tmpRoots.push(root);
  git(root, ['init', '-q', '-b', 'main']);
  write(root, v12Twin(V13_FILES));
  git(root, ['add', '-A', '-f']);
  git(root, ['commit', '-q', '-m', 'v12']);
  git(root, ['tag', '-a', 'v1.0.0', '-m', 'v1.0.0']);
  git(root, ['rm', '-r', '-q', 'src']);
  write(root, V13_FILES);
  git(root, ['add', '-A', '-f']);
  git(root, ['commit', '-q', '-m', 'move src/ to skills/']);
  assert.deepStrictEqual([surfaces.refTree(root, 'v1.0.0').layout.name, surfaces.refTree(root, 'HEAD').layout.name], ['v12', 'v13']);
  assert.ok(surfaces.refTree(root, 'HEAD').files.every((file) => file.startsWith('skills/')));
  assertV12ToV13(surfaces.compareRefs(root, 'v1.0.0', 'HEAD'));
  assertV12ToV13(surfaces.compareRefs(root, 'v1.0.0', null));
  const { status, out } = runTool(SURFACES_TOOL, ['--root', root, '--base', 'v1.0.0', '--head', 'HEAD']);
  assert.strictEqual(status, 0, out);
  assert.match(
    out,
    /hard \(minimum major; a breaking fragment must name each one\): 1\n {2}- skf-setup: workflow `skf-setup` renamed to `skf-init-forge`/,
  );
});

test('isShipped and the template scope: skills/ is the module in the SKF 13 layout, as src/ is in SKF 12', () => {
  for (const file of ['skills/bmod-skf/bmod.toml', 'skills/skf-init-forge/SKILL.md', 'skills/README.md', 'src/module.yaml']) {
    assert.strictEqual(changes.isShipped(file), true, file);
  }
  for (const file of ['skillsx/a', 'test/fixtures/v13-layout/skills/README.md', 'a/skills/b.md']) {
    assert.strictEqual(changes.isShipped(file), false, file);
  }
  const scope = (touched) => changes.parseFragment('changes/t.yaml', changes.fragmentTemplate({ touched })).data.scope;
  assert.strictEqual(scope(['skills/skf-init-forge/SKILL.md']), 'skf-init-forge');
  assert.strictEqual(scope(['skills/bmod-skf/scripts/forger/preferences.yaml']), 'skf-forger');
  assert.strictEqual(scope(['skills/bmod-skf/bmod.toml']), 'all workflows');
  assert.strictEqual(scope(['skills/README.md']), 'all workflows');
  assert.strictEqual(scope(['src/skf-setup/SKILL.md']), 'skf-setup');
  assert.strictEqual(scope(['src/forger/preferences.yaml']), 'skf-forger');
});

/** makeRepo() in the SKF 13 layout: the v13 fixture tree, tagged v1.0.0, with a branch off main. */
function makeV13Branch(files, { message = 'change', name = 'feat/topic' } = {}) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'skf-changes-v13-'));
  tmpRoots.push(root);
  git(root, ['init', '-q', '-b', 'main']);
  write(root, {
    'package.json': JSON.stringify({ name: 'example-tool', version: '1.0.0' }, null, 2),
    'CHANGELOG.md': TEMP_CHANGELOG,
    'changes/README.md': '# Change fragments\n',
    ...V13_FILES,
  });
  git(root, ['add', '-A', '-f']);
  git(root, ['commit', '-q', '-m', 'base']);
  git(root, ['tag', '-a', 'v1.0.0', '-m', 'v1.0.0']);
  git(root, ['checkout', '-q', '-b', name]);
  write(root, files);
  git(root, ['add', '-A', '-f']);
  git(root, ['commit', '-q', '-m', message]);
  return root;
}

const V13_SKILL = 'skills/skf-init-forge/SKILL.md';
const V13_WITHOUT_TIER = V13_FILES[V13_SKILL].replace('; `--tier=<Quick\\|Forge>` (pick a tier)', '');

test('pr: a change under skills/ needs a fragment, and its covered surfaces are compared in the v13 layout', () => {
  assert.notStrictEqual(V13_WITHOUT_TIER, V13_FILES[V13_SKILL], 'the fixture has a --tier flag to remove');
  const reworded = runPr(makeV13Branch({ 'skills/README.md': '# Skills\n\nReworded.\n' }));
  assert.strictEqual(reworded.status, 1, reworded.out);
  assert.match(reworded.out, /changes the code the package ships \(skills\/README\.md\) and adds no change fragment/);
  assert.match(reworded.out, /Covered surfaces, [0-9a-f]{8} -> HEAD:\n {2}hard: 0\n {2}additive: 0\n {2}review: 0/);
  const removed = runPr(makeV13Branch({ [V13_SKILL]: V13_WITHOUT_TIER }, { message: 'fix: drop --tier\n\nChangelog: none (test)' }));
  assert.strictEqual(removed.status, 1, removed.out);
  assert.match(removed.out, /skf-init-forge: flag `--tier` removed {2}\[NOT NAMED in a breaking fragment on this branch]/);
  const template = printedTemplate(removed.out);
  assertOnlyTemplateText(template, removed.out);
  assert.deepStrictEqual([template.data.type, template.data.scope], ['breaking', 'skf-init-forge']);
  const named = runPr(
    makeV13Branch({
      [V13_SKILL]: V13_WITHOUT_TIER,
      'changes/drop-tier.yaml':
        'type: breaking\nscope: skf-init-forge\nsummary: The `--tier` flag is gone.\nmigration: Pick the tier at the prompt.\n',
    }),
  );
  assert.strictEqual(named.status, 0, named.out);
  assert.match(named.out, /skf-init-forge: flag `--tier` removed {2}\[named in changes\/drop-tier\.yaml]/);
});

for (const root of tmpRoots) fs.rmSync(root, { recursive: true, force: true });

console.log(`\n${passed} passed, ${failed} failed${skipped > 0 ? `, ${skipped} skipped` : ''}`);
if (failed > 0) process.exit(1);
