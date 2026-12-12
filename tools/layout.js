/**
 * Repository Layout
 *
 * The repository's own tools read the SKF module from one of two trees:
 *
 * - v12 (SKF 12, a BMAD v6-style module): `src/` holds the workflow skills
 *   (`src/skf-<name>/`) and the module files (`src/shared/`, `src/knowledge/`,
 *   `src/forger/`, `src/module.yaml`). The installer copies `src/` to a
 *   project's `_bmad/skf/`, so `_bmad/skf/<p>` is `src/<p>`.
 * - v13 (SKF 13, a BMAD v7 module): `skills/` holds the record
 *   `skills/bmod-skf/` (SKILL.md, bmod.toml, roster.toml, retired.toml,
 *   help/, scripts/) and the member skills `skills/skf-<name>/`. Everything
 *   that is no skill lives under the record's `scripts/`, which `bmad setup`
 *   installs to `_bmad/skf/scripts/`, the module root at runtime. So
 *   `_bmad/skf/<p>` is `skills/bmod-skf/<p>`, and only `scripts/` installs.
 *
 * A tree is v13 when `skills/bmod-skf/bmod.toml` exists, or
 * `skills/bmod-skf/retired.toml`: the layout move writes retired.toml and
 * leaves `src/module.yaml` at `skills/module.yaml` until Toolsmith turns it
 * into bmod.toml, and in that window the config keys come from module.yaml
 * (`legacyModuleConfig`). Else a tree is v12 when `src/module.yaml` exists;
 * a tree with no marker (a test fixture that holds a few files) is read as
 * v12, the layout every tool knew before.
 *
 * bmod.toml and retired.toml are TOML. package.json has no TOML reader, so
 * parseToml below reads the TOML these files use: tables, arrays of tables,
 * dotted and quoted keys, the four string forms, integers, floats, booleans,
 * arrays and inline tables. A date or time is refused (no record uses one).
 *
 * This is a maintainer tool: it is not in the npm package (.npmignore blocks
 * tools/*.js).
 */

const fs = require('node:fs');
const path = require('node:path');

// --- TOML ---

class TomlError extends Error {
  constructor(message, line) {
    super(`line ${line}: ${message}`);
    this.name = 'TomlError';
    this.line = line;
  }
}

const BARE_KEY = /[A-Za-z0-9_-]+/y;
const DATE_OR_TIME = /\d{4}-\d{2}-\d{2}|\d{2}:\d{2}/y;
const NUMBER = /[+-]?(?:inf|nan)|0x[0-9A-Fa-f_]+|0o[0-7_]+|0b[01_]+|[+-]?\d[\d_]*(?:\.\d[\d_]*)?(?:[eE][+-]?\d[\d_]*)?/y;
const VALUE_END = /^(?:[ \t\r\n,\]}#]|$)/;
const ESCAPES = { b: '\b', t: '\t', n: '\n', f: '\f', r: '\r', e: '\u001B', '"': '"', '\\': '\\' };

function isTable(value) {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

/**
 * Parse a TOML document into plain objects and arrays.
 *
 * @param {string} text - The document
 * @returns {object} its root table
 * @throws {TomlError} on anything it cannot read, with the line
 */
function parseToml(text) {
  const src = String(text).replace(/^\uFEFF/, '');
  let pos = 0;
  let line = 1;
  const root = {};
  let current = root;
  const explicit = new Set(); // tables a [header] opened
  const fixed = new Set(); // inline tables and arrays of values: closed to later keys
  const tableArrays = new Set(); // arrays a [[header]] made

  const fail = (message) => {
    throw new TomlError(message, line);
  };
  const advance = (count = 1) => {
    for (let index = 0; index < count; index += 1) {
      if (src[pos] === '\n') line += 1;
      pos += 1;
    }
  };
  const atNewline = () => src[pos] === '\n' || (src[pos] === '\r' && src[pos + 1] === '\n');
  const skipNewline = () => advance(src[pos] === '\r' ? 2 : 1);
  const skipSpaces = () => {
    while (src[pos] === ' ' || src[pos] === '\t') pos += 1;
  };
  const skipComment = () => {
    if (src[pos] !== '#') return;
    while (pos < src.length && !atNewline()) pos += 1;
  };
  // Inside an array or an inline table: spaces, comments and newlines.
  const skipBlank = () => {
    for (;;) {
      skipSpaces();
      skipComment();
      if (!atNewline()) return;
      skipNewline();
    }
  };
  const endLine = () => {
    skipSpaces();
    skipComment();
    if (pos >= src.length) return;
    if (!atNewline()) fail(`unexpected ${JSON.stringify(src[pos])} after a value`);
    skipNewline();
  };

  function escape() {
    const kind = src[pos + 1];
    if (kind in ESCAPES) {
      pos += 2;
      return ESCAPES[kind];
    }
    if (kind === 'u' || kind === 'U') {
      const size = kind === 'u' ? 4 : 8;
      const hex = src.slice(pos + 2, pos + 2 + size);
      if (!/^[0-9A-Fa-f]+$/.test(hex) || hex.length !== size) fail(`a \\${kind} escape needs ${size} hex digits`);
      pos += 2 + size;
      return String.fromCodePoint(Number.parseInt(hex, 16));
    }
    return fail(`unknown escape \\${kind ?? ''}`);
  }

  // The closing quotes of a multi-line string, which may end with one or two
  // of its own quote characters: """a "quoted" word"""".
  function closeMultiline(quote) {
    let extra = 0;
    while (extra < 2 && src[pos + 3 + extra] === quote) extra += 1;
    pos += 3 + extra;
    return quote.repeat(extra);
  }

  function basicString() {
    if (src.startsWith('"""', pos)) {
      advance(3);
      if (atNewline()) skipNewline();
      let out = '';
      for (;;) {
        if (pos >= src.length) fail('a """ string is not closed');
        if (src.startsWith('"""', pos)) return out + closeMultiline('"');
        if (src[pos] === '\\') {
          // A backslash that ends a line drops the line break and the blanks after it.
          let next = pos + 1;
          while (src[next] === ' ' || src[next] === '\t') next += 1;
          if (src[next] === '\n' || (src[next] === '\r' && src[next + 1] === '\n')) {
            pos = next;
            while (pos < src.length && /[ \t\r\n]/.test(src[pos])) advance();
            continue;
          }
          out += escape();
          continue;
        }
        out += src[pos];
        advance();
      }
    }
    pos += 1;
    let out = '';
    for (;;) {
      if (pos >= src.length || atNewline()) fail('a "..." string is not closed on its line');
      if (src[pos] === '"') {
        pos += 1;
        return out;
      }
      if (src[pos] === '\\') {
        out += escape();
        continue;
      }
      out += src[pos];
      pos += 1;
    }
  }

  function literalString() {
    if (src.startsWith("'''", pos)) {
      advance(3);
      if (atNewline()) skipNewline();
      let out = '';
      for (;;) {
        if (pos >= src.length) fail("a ''' string is not closed");
        if (src.startsWith("'''", pos)) return out + closeMultiline("'");
        out += src[pos];
        advance();
      }
    }
    pos += 1;
    const end = src.indexOf("'", pos);
    const text = end === -1 ? null : src.slice(pos, end);
    if (text === null || text.includes('\n')) fail("a '...' string is not closed on its line");
    pos = end + 1;
    return text;
  }

  function key() {
    const parts = [];
    for (;;) {
      skipSpaces();
      if (src[pos] === '"') {
        if (src.startsWith('"""', pos)) fail('a key cannot be a multi-line string');
        parts.push(basicString());
      } else if (src[pos] === "'") {
        if (src.startsWith("'''", pos)) fail('a key cannot be a multi-line string');
        parts.push(literalString());
      } else {
        BARE_KEY.lastIndex = pos;
        const match = BARE_KEY.exec(src);
        if (!match) fail(`expected a key, found ${JSON.stringify(src[pos] ?? 'the end')}`);
        parts.push(match[0]);
        pos += match[0].length;
      }
      if (parts.at(-1) === '__proto__') fail('the key __proto__ is not supported');
      skipSpaces();
      if (src[pos] !== '.') return parts;
      pos += 1;
    }
  }

  function number() {
    DATE_OR_TIME.lastIndex = pos;
    if (DATE_OR_TIME.test(src)) fail('dates and times are not supported');
    NUMBER.lastIndex = pos;
    const match = NUMBER.exec(src);
    if (!match || !VALUE_END.test(src.slice(pos + match[0].length, pos + match[0].length + 1))) {
      fail(`expected a value, found ${JSON.stringify(src.slice(pos, pos + 12))}`);
    }
    pos += match[0].length;
    const raw = match[0].replaceAll('_', '');
    if (raw.endsWith('inf')) return raw.startsWith('-') ? -Infinity : Infinity;
    if (raw.endsWith('nan')) return Number.NaN;
    if (/^0[xob]/.test(raw)) return Number.parseInt(raw.slice(2), { x: 16, o: 8, b: 2 }[raw[1]]);
    return Number(raw);
  }

  function value() {
    skipSpaces();
    const char = src[pos];
    if (char === '"') return basicString();
    if (char === "'") return literalString();
    if (char === '[') return array();
    if (char === '{') return inlineTable();
    for (const [word, result] of [
      ['true', true],
      ['false', false],
    ]) {
      if (src.startsWith(word, pos) && VALUE_END.test(src.slice(pos + word.length, pos + word.length + 1))) {
        pos += word.length;
        return result;
      }
    }
    return number();
  }

  function array() {
    pos += 1;
    const items = [];
    for (;;) {
      skipBlank();
      if (src[pos] === ']') break;
      items.push(value());
      skipBlank();
      if (src[pos] === ',') {
        pos += 1;
        continue;
      }
      if (src[pos] !== ']') fail('expected , or ] in an array');
    }
    pos += 1;
    fixed.add(items);
    return items;
  }

  function inlineTable() {
    pos += 1;
    const table = {};
    for (;;) {
      skipBlank();
      if (src[pos] === '}') break;
      const keys = key();
      if (src[pos] !== '=') fail('expected = after a key');
      pos += 1;
      assign(table, keys, value());
      skipBlank();
      if (src[pos] === ',') {
        pos += 1;
        continue;
      }
      if (src[pos] !== '}') fail('expected , or } in an inline table');
    }
    pos += 1;
    fixed.add(table);
    return table;
  }

  // Walk `keys` down from `table`, making the tables that are missing. The
  // last table of an array of tables is the one a header or a dotted key adds to.
  function descend(table, keys, made, whole = keys) {
    let node = table;
    for (const name of keys) {
      if (!Object.hasOwn(node, name)) {
        node[name] = {};
        if (made) made.add(node[name]);
      }
      let next = node[name];
      if (Array.isArray(next) && tableArrays.has(next)) next = next.at(-1);
      if (!isTable(next) || fixed.has(next)) fail(`${whole.join('.')}: ${name} is already a value`);
      node = next;
    }
    return node;
  }

  function assign(table, keys, item) {
    const parent = descend(table, keys.slice(0, -1), null, keys);
    const last = keys.at(-1);
    if (Object.hasOwn(parent, last)) fail(`${keys.join('.')} is defined twice`);
    parent[last] = item;
  }

  while (pos < src.length) {
    skipSpaces();
    if (pos >= src.length) break;
    if (src[pos] === '#') {
      skipComment();
      continue;
    }
    if (atNewline()) {
      skipNewline();
      continue;
    }
    if (src[pos] === '[') {
      const isArray = src[pos + 1] === '[';
      pos += isArray ? 2 : 1;
      const keys = key();
      if (!src.startsWith(isArray ? ']]' : ']', pos)) fail(`expected ${isArray ? ']]' : ']'} to close a table header`);
      pos += isArray ? 2 : 1;
      if (isArray) {
        const parent = descend(root, keys.slice(0, -1));
        const last = keys.at(-1);
        if (!Object.hasOwn(parent, last)) {
          parent[last] = [];
          tableArrays.add(parent[last]);
        }
        if (!tableArrays.has(parent[last])) fail(`${keys.join('.')} is not an array of tables`);
        current = {};
        parent[last].push(current);
        explicit.add(current);
      } else {
        const implicit = new Set();
        current = descend(root, keys, implicit);
        if (explicit.has(current) && !implicit.has(current)) fail(`[${keys.join('.')}] is defined twice`);
        explicit.add(current);
      }
      endLine();
      continue;
    }
    const keys = key();
    if (src[pos] !== '=') fail('expected = after a key');
    pos += 1;
    assign(current, keys, value());
    endLine();
  }
  return root;
}

/** parseToml, or null when the text is not TOML it reads. */
function tryParseToml(text) {
  if (typeof text !== 'string') return null;
  try {
    return parseToml(text);
  } catch (error) {
    if (error instanceof TomlError) return null;
    throw error;
  }
}

// --- What a record's TOML files say ---

/** The code of a record's bmod.toml ([bmod] code), or null. */
function recordCode(manifest) {
  const code = isTable(manifest) && isTable(manifest.bmod) ? manifest.bmod.code : null;
  return typeof code === 'string' && code !== '' ? code : null;
}

/**
 * The config keys a record's bmod.toml declares: the key of each
 * [[bmod.config_questions]] entry, then each key of [bmod.config_defaults].
 * `bmad setup` writes them all to [modules.<code>].
 */
function configKeys(manifest) {
  const bmod = isTable(manifest) && isTable(manifest.bmod) ? manifest.bmod : {};
  const questions = Array.isArray(bmod.config_questions) ? bmod.config_questions : [];
  const keys = questions.filter((question) => isTable(question) && typeof question.key === 'string').map((question) => question.key);
  if (isTable(bmod.config_defaults)) keys.push(...Object.keys(bmod.config_defaults));
  return [...new Set(keys)];
}

/** The `renamed = [{ from, to }]` entries of a retired.toml, in order. */
function retiredRenames(retired) {
  const renamed = isTable(retired) && Array.isArray(retired.renamed) ? retired.renamed : [];
  return renamed
    .filter((entry) => isTable(entry) && typeof entry.from === 'string' && typeof entry.to === 'string')
    .map(({ from, to }) => ({ from, to }));
}

// --- Layouts ---

const RECORD_NAME = 'bmod-skf';
const INSTALLED_PREFIX = '_bmad/skf';

function layout(fields) {
  const { moduleRoot, skillsRoot, helpersDir } = fields;
  return Object.freeze({
    ...fields,
    // The paths below are the same two moves away in both trees.
    schemasDir: `${helpersDir}/schemas`,
    toolRequirements: `${moduleRoot}/shared/tool-requirements.yaml`,
    pipelineContracts: `${moduleRoot}/shared/references/pipeline-contracts.md`,
    preferences: `${moduleRoot}/forger/preferences.yaml`,
    forgerSkill: `${skillsRoot}/skf-forger/SKILL.md`,
  });
}

/**
 * Each layout's paths, relative to the repository root and written with /:
 * - skillsRoot: the folder that holds the workflow (member) skill folders;
 * - moduleRoot: the folder a project gets as its SKF module root
 *   (installedModuleRoot);
 * - helpersDir: the shared Python helpers (and schemas/ under them);
 * - recordDir / recordName: the v13 record folder (null in v12);
 * - moduleConfig: where the install config keys are declared;
 * - legacyModuleConfig: v13's module.yaml, read for those keys while the
 *   record has no bmod.toml yet (null in v12). Once bmod.toml exists the
 *   file is only BMAD v6's stop, which no tool reads for keys
 *   (test/test-installation-components.js);
 * - retiredFile: the record's retired.toml (null in v12);
 * - installedPrefix / installedPrefixRepo: `_bmad/skf/<p>` in a project is
 *   `<installedPrefixRepo>/<p>` in the repository;
 * - markers: the files whose presence makes a tree this layout (`marker` is
 *   the first).
 */
const LAYOUTS = Object.freeze({
  v12: layout({
    name: 'v12',
    marker: 'src/module.yaml',
    markers: ['src/module.yaml'],
    skillsRoot: 'src',
    moduleRoot: 'src',
    helpersDir: 'src/shared/scripts',
    recordDir: null,
    recordName: null,
    moduleConfig: 'src/module.yaml',
    legacyModuleConfig: null,
    retiredFile: null,
    installedModuleRoot: INSTALLED_PREFIX,
    installedPrefix: INSTALLED_PREFIX,
    installedPrefixRepo: 'src',
  }),
  v13: layout({
    name: 'v13',
    marker: `skills/${RECORD_NAME}/bmod.toml`,
    markers: [`skills/${RECORD_NAME}/bmod.toml`, `skills/${RECORD_NAME}/retired.toml`],
    skillsRoot: 'skills',
    moduleRoot: `skills/${RECORD_NAME}/scripts`,
    helpersDir: `skills/${RECORD_NAME}/scripts`,
    recordDir: `skills/${RECORD_NAME}`,
    recordName: RECORD_NAME,
    moduleConfig: `skills/${RECORD_NAME}/bmod.toml`,
    legacyModuleConfig: 'skills/module.yaml',
    retiredFile: `skills/${RECORD_NAME}/retired.toml`,
    installedModuleRoot: `${INSTALLED_PREFIX}/scripts`,
    installedPrefix: INSTALLED_PREFIX,
    installedPrefixRepo: `skills/${RECORD_NAME}`,
  }),
});

/** The layout one of whose markers `has` finds, v13 first, or null. */
function pickLayout(has) {
  if (LAYOUTS.v13.markers.some(has)) return LAYOUTS.v13;
  if (LAYOUTS.v12.markers.some(has)) return LAYOUTS.v12;
  return null;
}

/** The layout of the checkout at `root`, or null when it has neither marker. */
function detectLayout(root) {
  return pickLayout((rel) => fs.existsSync(path.join(root, rel)));
}

/** The layout of a tree given as its repository-relative file paths, or null. */
function detectLayoutFromFiles(files) {
  const set = new Set(files);
  return pickLayout((rel) => set.has(rel));
}

/** detectLayout, with v12 for a tree that has neither marker. */
function layoutOf(root) {
  return detectLayout(root) ?? LAYOUTS.v12;
}

/** detectLayoutFromFiles, with v12 for a tree that has neither marker. */
function layoutOfFiles(files) {
  return detectLayoutFromFiles(files) ?? LAYOUTS.v12;
}

/**
 * The folders that hold skills in the checkout at `root`: skills/ when the
 * v13 marker exists, src/ when the v12 one does (both while a move is half
 * done), and src/ when neither does. A gitignored skills/ in a v12 checkout,
 * such as compiled dogfood output, is not one of them.
 */
function skillRoots(root) {
  const roots = [];
  const has = (target) => target.markers.some((rel) => fs.existsSync(path.join(root, rel)));
  if (has(LAYOUTS.v12)) roots.push(LAYOUTS.v12.skillsRoot);
  if (has(LAYOUTS.v13)) roots.push(LAYOUTS.v13.skillsRoot);
  return roots.length > 0 ? roots : [LAYOUTS.v12.skillsRoot];
}

/**
 * The repository path of a path a project has under `_bmad/skf/`, given as
 * the part after `_bmad/skf/`: `src/<p>` in v12, `skills/bmod-skf/<p>` in v13
 * (where only `scripts/` installs, so `scripts/<p>` is the module root's <p>).
 */
function installedToRepo(target, rel) {
  return rel === '' ? target.installedPrefixRepo : `${target.installedPrefixRepo}/${rel}`;
}

module.exports = {
  LAYOUTS,
  RECORD_NAME,
  TomlError,
  configKeys,
  detectLayout,
  detectLayoutFromFiles,
  installedToRepo,
  layoutOf,
  layoutOfFiles,
  parseToml,
  recordCode,
  retiredRenames,
  skillRoots,
  tryParseToml,
};
