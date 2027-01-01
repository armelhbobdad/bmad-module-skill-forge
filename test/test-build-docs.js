/**
 * Tests for the LLM files of tools/build-docs.js
 *
 * The docs build refuses an llms-full.txt above LLM_MAX_CHARS, and only CI's
 * docs-links job runs that build. These tests make the same text from docs/,
 * so a page that takes it over the limit fails here first.
 */

const assert = require('node:assert');
const { execFileSync } = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

const SCRIPT = path.resolve(__dirname, '..', 'tools', 'build-docs.js');
const DOCS = path.resolve(__dirname, '..', 'docs');
const LEFT_OUT = ['404.md', 'upgrading-to-13.md', 'bmad-synergy.md'];
const GUIDE = /https:\/\/\S+\/upgrading-to-13\//;
const SYNERGY = /https:\/\/\S+\/bmad-synergy\//;

let passed = 0;
let failed = 0;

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

/** The pages a text of llms-full.txt holds, in its order. */
const pagesIn = (text) => [...text.matchAll(/^<document path="(.+)">$/gm)].map((match) => match[1]);

// First, since the require below would start the build in this process too.
test('loading the script starts no build', () => {
  assert.strictEqual(execFileSync(process.execPath, ['-e', 'require(process.argv[1])', SCRIPT], { encoding: 'utf8' }), '');
});

const { LLM_MAX_CHARS, llmsFullText, llmsText } = require(SCRIPT);
const { text } = llmsFullText(DOCS);

test('llms-full.txt stays below the limit of the docs build', () => {
  assert.strictEqual(LLM_MAX_CHARS, 600_000);
  assert.ok(text.length < LLM_MAX_CHARS, `${text.length} characters, and the docs build refuses more than ${LLM_MAX_CHARS}`);
});

test('llms-full.txt holds every published page once, but the three it leaves out', () => {
  const published = fs.readdirSync(DOCS).filter((name) => name.endsWith('.md') && !name.startsWith('_'));
  for (const page of LEFT_OUT) assert.ok(published.includes(page), `docs/${page} is gone: LLM_EXCLUDE_PAGES names it`);
  const held = published.filter((page) => !LEFT_OUT.includes(page));
  assert.deepStrictEqual(pagesIn(text).sort(), held.sort());
  for (const page of held) {
    const body = fs
      .readFileSync(path.join(DOCS, page), 'utf8')
      .replace(/^---\n[\s\S]*?\n---\n/, '')
      .trim();
    assert.strictEqual(text.split(body).length, 2, `the text of docs/${page} is not there once`);
  }
});

test('the header of llms-full.txt says what is left out and where to read it', () => {
  const header = text.slice(0, text.indexOf('<document path='));
  assert.match(header, /all but three\n> Left out: the upgrade guide, .* BMAD Synergy, .* and the 404 page\n/);
  assert.match(header, GUIDE);
  assert.match(header, SYNERGY);
  assert.doesNotMatch(header, /complete|\bfull\b/i);
});

test('llms.txt links the pages that llms-full.txt leaves out and does not call it complete', () => {
  assert.match(llmsText(), GUIDE);
  assert.match(llmsText(), SYNERGY);
  assert.match(llmsText(), /Every page but the upgrade guide and BMAD Synergy/);
  const lines = llmsText()
    .split('\n')
    .filter((line) => line.includes('/llms-full.txt'));
  assert.strictEqual(lines.length, 2);
  for (const line of lines) assert.doesNotMatch(line.replaceAll('llms-full.txt', ''), /complete|\bfull\b/i);
});

test('a page is left out by its exact path, not by a part of its name', () => {
  const docs = fs.mkdtempSync(path.join(os.tmpdir(), 'skf-build-docs-'));
  try {
    fs.mkdirSync(path.join(docs, 'guides'));
    const pages = [...LEFT_OUT, 'about-404.md', 'upgrading-to-13.mdx.md', 'not-bmad-synergy.md', path.join('guides', '404.md')];
    for (const page of pages) fs.writeFileSync(path.join(docs, page), `# ${page}\n`);
    const held = llmsFullText(docs);
    assert.deepStrictEqual(pagesIn(held.text).sort(), pages.filter((page) => !LEFT_OUT.includes(page)).sort());
    assert.deepStrictEqual([held.fileCount, held.skippedCount], [4, 3]);
  } finally {
    fs.rmSync(docs, { recursive: true, force: true });
  }
});

console.log(`\n${passed} passed, ${failed} failed`);
process.exit(failed > 0 ? 1 : 0);
