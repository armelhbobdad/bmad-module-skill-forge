/**
 * The record's declared scripts: `[bmod] scripts` in skills/bmod-skf/bmod.toml.
 *
 * `bmad setup skf` installs exactly the files the record's bmod.toml lists
 * under `[bmod] scripts` into `_bmad/skf/scripts/`, the module root every
 * workflow reads its helpers, schemas, shared references and knowledge from.
 * A file under skills/bmod-skf/scripts/ that the list leaves out is never
 * installed, so this tool writes the list from the folder itself: every file
 * under scripts/, as a path relative to the record (`scripts/...`), sorted.
 * Python caches (`__pycache__/`, `*.pyc`) and `.DS_Store` are left out: they
 * are not tracked, and the skills CLI does not install a cache.
 *
 * The list goes in the [bmod] table right after `required_skills`, one path a
 * line. A run replaces a list already there and leaves the rest of the file
 * as it was.
 *
 * Usage:
 *   node tools/gen-bmod-scripts.js            # Write the list into bmod.toml
 *   node tools/gen-bmod-scripts.js --check    # Exit 1 when the list is out of step with the folder
 *   node tools/gen-bmod-scripts.js --root <dir>   # Work on another checkout (its tests use this)
 *
 * Exit codes: 0 written or in step, 1 out of step (--check) or bmod.toml has
 * no [bmod] required_skills line to put the list after, 2 usage error.
 */

const fs = require('node:fs');
const path = require('node:path');

const RECORD = path.join('skills', 'bmod-skf');
const SKIPPED_DIRS = new Set(['__pycache__']);
const SKIPPED_FILES = new Set(['.DS_Store']);

/**
 * Every file under <recordDir>/scripts/, as `scripts/<path>` with forward
 * slashes, sorted by code point.
 *
 * @param {string} recordDir - The record folder
 * @returns {string[]} the declared paths
 */
function scriptFiles(recordDir) {
  const found = [];
  const walk = (dir, rel) => {
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
      const entryRel = `${rel}/${entry.name}`;
      if (entry.isDirectory()) {
        if (!SKIPPED_DIRS.has(entry.name)) walk(path.join(dir, entry.name), entryRel);
      } else if (entry.isFile() && !SKIPPED_FILES.has(entry.name) && !entry.name.endsWith('.pyc')) {
        found.push(entryRel);
      }
    }
  };
  walk(path.join(recordDir, 'scripts'), 'scripts');
  return found.sort((a, b) => (a < b ? -1 : a > b ? 1 : 0));
}

/** The `scripts = [...]` block for these paths, one path a line. */
function scriptsBlock(files) {
  return ['scripts = [', ...files.map((file) => `  ${JSON.stringify(file)},`), ']'];
}

/**
 * The [bmod] table's line range in bmod.toml lines: from its header to the
 * line before the next table header.
 */
function bmodTable(lines) {
  const start = lines.findIndex((line) => /^\s*\[bmod\]\s*(?:#.*)?$/.test(line));
  if (start === -1) return null;
  let end = start + 1;
  while (end < lines.length && !/^\s*\[/.test(lines[end])) end++;
  return { start, end };
}

/**
 * The end (exclusive) of the value that starts on line `index`: the line
 * after the one closing a multi-line array, or the next line.
 */
function valueEnd(lines, index) {
  if (!/=\s*\[\s*(?:#.*)?$/.test(lines[index])) return index + 1;
  let end = index + 1;
  while (end < lines.length && !/^\s*\]\s*(?:#.*)?$/.test(lines[end])) end++;
  return end + 1;
}

/**
 * bmod.toml with its `[bmod] scripts` list set to `files`.
 *
 * @param {string} text - bmod.toml as it is
 * @param {string[]} files - The declared paths
 * @returns {string} the new text
 * @throws {Error} when the [bmod] table or its required_skills line is missing
 */
function withScripts(text, files) {
  const lines = text.split('\n');
  const table = bmodTable(lines);
  if (!table) throw new Error('bmod.toml has no [bmod] table');
  const keyLine = (key) => {
    for (let index = table.start + 1; index < table.end; index++) {
      if (new RegExp(`^\\s*${key}\\s*=`).test(lines[index])) return index;
    }
    return -1;
  };
  const existing = keyLine('scripts');
  if (existing !== -1) lines.splice(existing, valueEnd(lines, existing) - existing);
  const required = keyLine('required_skills');
  if (required === -1) throw new Error('bmod.toml [bmod] has no required_skills line to put the scripts list after');
  lines.splice(valueEnd(lines, required), 0, ...scriptsBlock(files));
  return lines.join('\n');
}

/**
 * The paths `[bmod] scripts` lists in bmod.toml now, in order, or null when
 * there is no list.
 */
function declaredScripts(text) {
  const lines = text.split('\n');
  const table = bmodTable(lines);
  if (!table) return null;
  for (let index = table.start + 1; index < table.end; index++) {
    if (!/^\s*scripts\s*=/.test(lines[index])) continue;
    const value = lines.slice(index, valueEnd(lines, index)).join('\n');
    return [...value.matchAll(/"((?:[^"\\]|\\.)*)"/g)].map((match) => JSON.parse(`"${match[1]}"`));
  }
  return null;
}

function main(argv) {
  let check = false;
  let root = path.join(__dirname, '..');
  for (let index = 0; index < argv.length; index++) {
    const arg = argv[index];
    if (arg === '--check') check = true;
    else if (arg === '--root' && argv[index + 1]) root = path.resolve(argv[++index]);
    else {
      console.error(`gen-bmod-scripts: unknown argument ${arg}\nUsage: node tools/gen-bmod-scripts.js [--check] [--root <dir>]`);
      return 2;
    }
  }
  const recordDir = path.join(root, RECORD);
  const manifest = path.join(recordDir, 'bmod.toml');
  const text = fs.readFileSync(manifest, 'utf8');
  const files = scriptFiles(recordDir);

  if (check) {
    const declared = declaredScripts(text) ?? [];
    const missing = files.filter((file) => !declared.includes(file));
    const extra = declared.filter((file) => !files.includes(file));
    const ordered = missing.length === 0 && extra.length === 0 && JSON.stringify(declared) === JSON.stringify(files);
    if (ordered) {
      console.log(`gen-bmod-scripts: ${RECORD}/bmod.toml [bmod] scripts lists all ${files.length} files under scripts/`);
      return 0;
    }
    console.error(`gen-bmod-scripts: ${RECORD}/bmod.toml [bmod] scripts is out of step with ${RECORD}/scripts/`);
    for (const file of missing) console.error(`  not declared: ${file}`);
    for (const file of extra) console.error(`  declared, but no such file: ${file}`);
    if (missing.length === 0 && extra.length === 0) console.error('  the list is not sorted');
    console.error('Run `npm run bmod:scripts` to write it.');
    return 1;
  }

  let updated;
  try {
    updated = withScripts(text, files);
  } catch (error) {
    console.error(`gen-bmod-scripts: ${error.message}`);
    return 1;
  }
  if (updated === text) {
    console.log(`gen-bmod-scripts: ${RECORD}/bmod.toml already lists all ${files.length} files`);
  } else {
    fs.writeFileSync(manifest, updated);
    console.log(`gen-bmod-scripts: wrote ${files.length} files into ${RECORD}/bmod.toml [bmod] scripts`);
  }
  return 0;
}

if (require.main === module) process.exitCode = main(process.argv.slice(2));

module.exports = { declaredScripts, scriptFiles, withScripts };
