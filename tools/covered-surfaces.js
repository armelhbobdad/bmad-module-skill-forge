/**
 * Covered-Surface Diff
 *
 * Compares the workflow contract surfaces of two trees, by default the last
 * stable release tag and the working tree, and sorts every difference into
 * one of three groups. tools/changes.js uses the result to set the minimum
 * version bump of a release and to refuse a release whose change fragments
 * do not name a removal.
 *
 * Each tree is read in its own layout (tools/layout.js), so the base can be
 * an SKF 12 tree and the head an SKF 13 one. The paths below are the v12
 * ones; in v13 the workflows are skills/skf-<name>/ and the module files sit
 * under the record's scripts/ folder (skills/bmod-skf/scripts/: schemas/,
 * shared/, forger/), and the install config keys come from
 * skills/bmod-skf/bmod.toml.
 *
 * What it reads, each item keyed by the workflow that owns it:
 * - Schema enum values, properties and required fields in the JSON schemas
 *   directly under src/shared/scripts/schemas/, keyed by the schema's file
 *   name and JSON pointer (the owning workflow is only a label, so adding or
 *   removing a workflow folder never moves a schema item, and neither does
 *   moving the schemas folder to its v13 place), and by its place: the
 *   pointer as it reads with each local $ref followed and each allOf, anyOf
 *   or oneOf wrapper left out. What a `not` holds is no item. A schema too
 *   large to compare (MOST_OBJECTS, MOST_LEVELS) stops the tool
 * - Ferris menu codes: the Code column of the Capabilities table in
 *   src/skf-forger/SKILL.md
 * - Pipeline aliases: the Alias table in
 *   src/shared/references/pipeline-contracts.md. An alias named on a
 *   "Deprecated alias:" line still counts as present.
 * - Flags: every --flag or -X that opens a backticked span, and every bare
 *   --flag, in the Flags, Inputs, Headless inputs, Headless flag and
 *   Overrides rows of each workflow's SKILL.md (src/skf-<name>/SKILL.md)
 *   and of its references/invocation-contract.md, the home of a headless
 *   contract lifted out of SKILL.md (a row moved from one to the other moves
 *   no flag), with the text around it. Where each workflow's Markdown (SKILL.md,
 *   references/ at any depth, templates/, assets/) still names a flag is
 *   read too: a --flag as a whole token anywhere, a -X when it opens a
 *   backticked span. Three kinds of mention do not count, because they do
 *   not show the workflow still takes the flag: one in a command that runs
 *   another program (a code span or fenced line that starts with uv, git,
 *   npm, gh and the like, or with a {...Helper} path), one in a span that
 *   hands the flag a {variable} (`--require-tier "{require_tier}"`, an
 *   argument built for a helper), and one in a sentence that says renamed,
 *   removed, deprecated, no longer, formerly or replaced (a migration note).
 *   A flag that leaves every flag row is removed when none of those files
 *   names it any more, and also when another flag, one the workflow never
 *   named before, enters its rows in the same diff: that is a possible
 *   rename, so it stays hard.
 * - Exit codes: the numbered rows of the Code (or Exit code) tables in each
 *   workflow's SKILL.md and references/*.md, with their meaning
 * - Preference keys (src/forger/preferences.yaml) and install config keys
 *   (src/module.yaml; in v13 the key of each [[bmod.config_questions]] entry
 *   and each key of [bmod.config_defaults] in bmod.toml, so a key that moved
 *   from one file to the other is no change)
 * - Workflow renames: a workflow folder the base has and the head lacks,
 *   whose new name the head has, as the `renamed` entries of the head's
 *   skills/bmod-skf/retired.toml list it (KNOWN_RENAMES when the head has no
 *   retired.toml). The base's items of that workflow are read under the new
 *   name, so the rename itself is the one finding, not each flag and exit
 *   code of the workflow removed and added again.
 * - halt_reason and error.phase values written in the Markdown under src/,
 *   a halt_reason also as the value of an emitter's `--halt-reason` option.
 *   An error.phase is `<step>:<check>`, its step one or more words joined
 *   by spaces or hyphens (`step 2:write-tools`, `on-activation:config`,
 *   `generate-output:not-a-stack`)
 * - Tool minimums: the `minimum` of each tool in
 *   src/shared/tool-requirements.yaml, keyed by the tool and named by its
 *   `name` (a tool with a null minimum has none)
 *
 * Groups:
 * - hard: a removed schema enum value or property, menu code, pipeline alias
 *   or flag (a flag no Markdown file of its workflow names any more, or a
 *   possible rename), a renamed workflow, and a tool minimum raised or given
 *   to a tool that had none. A schema value or property is
 *   removed when its place no longer lists it (an enum loosened to a plain
 *   type counts too) or refuses it (askSchema), whether the same name entered
 *   the file elsewhere or is still written there beside a schema that refuses
 *   it. One that left its pointer to where this tool cannot tell (`then`, a
 *   $ref to an $anchor or another file, $dynamicRef) counts as removed too,
 *   and the finding names the keyword. A keyword that may refuse a value and
 *   is not read (`minLength`, `pattern`) removes nothing: the value is a move
 *   to review, or no finding when its pointer is the same. The release needs a
 *   major bump, and a breaking change fragment must name the item (a tool by
 *   its name, a renamed workflow by its old name).
 * - additive: one of those surfaces added, a new preference key or exit
 *   code, or a tool minimum lowered or removed. The release needs at least a
 *   minor bump. A flag that enters a flag row is added even when the
 *   workflow's Markdown named it before: the row puts it under the contract.
 *   The reverse is not a removal (see review).
 * - review: a flag that left every flag row while its workflow's Markdown
 *   still names it (listed first, with the files: it may be a silent
 *   breaking change), halt_reason and error.phase values added or removed, a
 *   flag whose text changed, an exit code removed or given another meaning,
 *   a required field added or removed, a pipeline alias deprecated, an
 *   install config key added, a preference or config key removed, a schema
 *   enum value or property its place still lists at another pointer (an enum
 *   moved into $defs behind a $ref, properties wrapped in allOf).
 *   Listed for a person to judge, never a failure. Exit codes and required
 *   fields stay out of the hard group until the history shows they can be
 *   read without false hits.
 *
 * Usage:
 *   node tools/covered-surfaces.js                       # last stable tag vs the working tree
 *   node tools/covered-surfaces.js --base v2.2.0 --head HEAD
 *   node tools/covered-surfaces.js --json                # findings as JSON
 *   node tools/covered-surfaces.js --root <dir>          # another checkout (the tests use this)
 *
 * The last stable tag is `git describe --tags --abbrev=0 --match 'v[0-9]*'
 * --exclude '*-*'`, as in release.yaml's "Get new version and previous tag"
 * step; keep the two in step. Exit codes: 0 when the report is printed
 * (findings never fail this tool); 2 when a ref does not resolve, when a
 * schema is too large to compare, or when no stable tag is found in CI. A
 * local run with no stable tag says so and exits 0.
 */

const { execFileSync } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');
const YAML = require('yaml');
const { LAYOUTS, configKeys, layoutOf, layoutOfFiles, retiredRenames, tryParseToml } = require('./layout.js');
const { compareVersions } = require('./tool-requirements.js');

const EM_DASH = String.fromCodePoint(0x20_14);

// Renames made before a retired.toml listed them, used when the head tree
// has none: SKF 13 renames skf-setup (a BMAD v7 setup would delete any
// *-setup skill). A rename counts only when the base has the old folder and
// the head has the new one and not the old.
const KNOWN_RENAMES = Object.freeze([{ from: 'skf-setup', to: 'skf-init-forge' }]);

/** A tree this tool cannot compare: the message is for the person who runs it, with no stack. */
class SurfaceError extends Error {}

function escapeRegExp(text) {
  return text.replaceAll(/[.*+?^${}()|[\]\\]/g, String.raw`\$&`);
}

/** The files and patterns the extractors read in one layout. */
function surfacePaths(target) {
  const root = escapeRegExp(target.skillsRoot);
  return Object.freeze({
    layout: target,
    schemaFile: new RegExp(`^${escapeRegExp(target.schemasDir)}/[^/]+\\.json$`),
    forgerSkill: target.forgerSkill,
    pipelineContracts: target.pipelineContracts,
    preferences: target.preferences,
    moduleConfig: target.moduleConfig,
    retired: target.retiredFile,
    toolRequirements: target.toolRequirements,
    workflowDir: new RegExp(`^${root}/(skf-[^/]+)/`),
    workflowSkill: new RegExp(`^${root}/(skf-[^/]+)/SKILL\\.md$`),
    workflowContract: new RegExp(`^${root}/(skf-[^/]+)/references/invocation-contract\\.md$`),
    workflowReference: new RegExp(`^${root}/(skf-[^/]+)/references/[^/]+\\.md$`),
    workflowMarkdown: new RegExp(`^${root}/(skf-[^/]+)/.+\\.md$`),
  });
}

const SURFACE_PATHS = new Map(Object.values(LAYOUTS).map((target) => [target.name, surfacePaths(target)]));

/** The surface paths of a tree: its own layout, else the one its files show. */
function pathsOf(tree) {
  return SURFACE_PATHS.get((tree.layout || layoutOfFiles(tree.files)).name);
}

/**
 * How each kind of item is grouped when it is removed, added or changed.
 * A missing entry means that change is not reported.
 */
const KINDS = {
  'schema-enum': { label: 'schema enum value', removed: 'hard', added: 'additive', moved: 'review' },
  'schema-property': { label: 'schema property', removed: 'hard', added: 'additive', moved: 'review' },
  'menu-code': { label: 'Ferris menu code', removed: 'hard', added: 'additive' },
  'pipeline-alias': { label: 'pipeline alias', removed: 'hard', added: 'additive', changed: 'review' },
  flag: {
    label: 'flag',
    removed: 'hard',
    'possible-rename': 'hard',
    added: 'additive',
    changed: 'review',
    'moved-out': 'review',
  },
  'exit-code': { label: 'exit code', removed: 'review', added: 'additive', changed: 'review' },
  preference: { label: 'preference key', removed: 'review', added: 'additive' },
  config: { label: 'install config key', removed: 'review', added: 'review' },
  'schema-required': { label: 'required field', removed: 'review', added: 'review' },
  'halt-reason': { label: 'halt_reason value', removed: 'review', added: 'review' },
  'error-phase': { label: 'error.phase value', removed: 'review', added: 'review' },
  // A new minimum, or a raised one, turns away users the release before accepted.
  'tool-minimum': { label: 'tool minimum', added: 'hard', raised: 'hard', removed: 'additive', lowered: 'additive' },
  // A user who calls the old name finds no skill: a fragment names the old name.
  workflow: { label: 'workflow', renamed: 'hard' },
};
const GROUPS = ['hard', 'additive', 'review'];
const KIND_ORDER = Object.keys(KINDS);

// --- Reading a tree ---

function makeGit(root) {
  return (args, options = {}) =>
    execFileSync('git', ['-c', 'core.quotePath=false', ...args], {
      cwd: root,
      encoding: 'utf8',
      maxBuffer: 256 * 1024 * 1024,
      stdio: ['pipe', 'pipe', 'pipe'],
      ...options,
    });
}

/** The commit a ref names, or null when it does not resolve. */
function resolveCommit(root, ref) {
  try {
    return makeGit(root)(['rev-parse', '--verify', '--quiet', `${ref}^{commit}`]).trim() || null;
  } catch {
    return null;
  }
}

/**
 * The newest version tag (v<digit>...) with no prerelease suffix reachable
 * from `from` (HEAD by default), or null. A tag that is not a version, such
 * as `stable`, is never taken as the base.
 */
function lastStableTag(root, from = 'HEAD') {
  try {
    return makeGit(root)(['describe', '--tags', '--abbrev=0', '--match', 'v[0-9]*', '--exclude', '*-*', from]).trim() || null;
  } catch {
    return null;
  }
}

/**
 * True for the files the extractors read: in `target`'s layout, or in
 * either layout when no layout is given.
 */
function isSurfaceFile(file, target = null) {
  const candidates = target ? [SURFACE_PATHS.get(target.name)] : [...SURFACE_PATHS.values()];
  return candidates.some((paths) => {
    if (!file.startsWith(`${paths.layout.skillsRoot}/`)) return false;
    return (
      file.endsWith('.md') ||
      paths.schemaFile.test(file) ||
      file === paths.preferences ||
      file === paths.moduleConfig ||
      file === paths.layout.legacyModuleConfig ||
      file === paths.retired ||
      file === paths.toolRequirements
    );
  });
}

function normalizeNewlines(text) {
  return text === null || text === undefined ? null : text.replaceAll('\r\n', '\n');
}

/** Split `git cat-file --batch` output into the contents of each requested object. */
function parseCatFileBatch(buffer) {
  const contents = [];
  let pos = 0;
  while (pos < buffer.length) {
    const eol = buffer.indexOf(0x0a, pos);
    if (eol === -1) break;
    const header = buffer.toString('utf8', pos, eol).split(' ');
    if (header[1] === 'missing') {
      contents.push(null);
      pos = eol + 1;
      continue;
    }
    const size = Number(header[2]);
    contents.push(buffer.toString('utf8', eol + 1, eol + 1 + size));
    pos = eol + 1 + size + 1;
  }
  return contents;
}

/**
 * A tree read from a git ref: every surface file is read in one git call.
 * The ref's layout decides which of src/ and skills/ is read.
 */
function refTree(root, ref) {
  const commit = resolveCommit(root, ref);
  if (!commit) throw new Error(`ref ${ref} not found`);
  const git = makeGit(root);
  const tracked = new Map();
  const roots = [...new Set(Object.values(LAYOUTS).map((target) => target.skillsRoot))];
  for (const entry of git(['ls-tree', '-r', '-z', '--full-tree', commit, '--', ...roots]).split('\0')) {
    const tab = entry.indexOf('\t');
    if (tab === -1) continue;
    const [, type, sha] = entry.slice(0, tab).split(' ');
    if (type === 'blob') tracked.set(entry.slice(tab + 1), sha);
  }
  const target = layoutOfFiles([...tracked.keys()]);
  const blobs = new Map([...tracked].filter(([file]) => file.startsWith(`${target.skillsRoot}/`)));
  const wanted = [...blobs.keys()].filter((file) => isSurfaceFile(file, target));
  const contents = new Map();
  if (wanted.length > 0) {
    const output = execFileSync('git', ['cat-file', '--batch'], {
      cwd: root,
      input: wanted.map((file) => blobs.get(file)).join('\n') + '\n',
      maxBuffer: 512 * 1024 * 1024,
      stdio: ['pipe', 'pipe', 'pipe'],
    });
    for (const [index, text] of parseCatFileBatch(output).entries()) contents.set(wanted[index], normalizeNewlines(text));
  }
  return { label: ref, layout: target, files: [...blobs.keys()].sort(), read: (file) => contents.get(file) ?? null };
}

/**
 * The working tree of a checkout, read from disk: src/ in a v12 checkout,
 * skills/ in a v13 one (a gitignored skills/ beside a v12 src/ is not read).
 */
function workingTree(root) {
  const target = layoutOf(root);
  const files = [];
  const walk = (dir, rel) => {
    let entries;
    try {
      entries = fs.readdirSync(dir, { withFileTypes: true });
    } catch {
      return;
    }
    for (const entry of entries) {
      if (entry.name.startsWith('.') || entry.name === 'node_modules' || entry.name === '__pycache__') continue;
      const childRel = `${rel}/${entry.name}`;
      if (entry.isDirectory()) walk(path.join(dir, entry.name), childRel);
      else if (entry.isFile()) files.push(childRel);
    }
  };
  walk(path.join(root, target.skillsRoot), target.skillsRoot);
  files.sort();
  // Several extractors read each Markdown file: read it from disk once.
  const cache = new Map();
  const readFromDisk = (file) => {
    try {
      return normalizeNewlines(fs.readFileSync(path.join(root, file), 'utf8'));
    } catch {
      return null;
    }
  };
  return {
    label: 'working tree',
    layout: target,
    files,
    read: (file) => {
      if (!cache.has(file)) cache.set(file, readFromDisk(file));
      return cache.get(file);
    },
  };
}

/** A tree for a ref, or the working tree when the ref is null. */
function openTree(root, ref) {
  return ref ? refTree(root, ref) : workingTree(root);
}

// --- Extractors ---

function workflowOf(file, paths) {
  const match = paths.workflowDir.exec(file);
  return match ? match[1] : 'shared';
}

/**
 * The workflow a schema belongs to: skf-setup-result-envelope.v1.json is
 * skf-setup's, and in a tree where `renames` gives skf-setup a new name that
 * is a workflow folder, the new name's.
 */
function schemaWorkflow(file, workflows, renames = []) {
  const stem = path.posix
    .basename(file)
    .replace(/\.v\d+\.json$/, '')
    .replace(/\.json$/, '')
    .replace(/-result-envelope$/, '');
  if (workflows.includes(stem)) return stem;
  const renamed = renames.find((rename) => rename.from === stem && workflows.includes(rename.to));
  if (renamed) return renamed.to;
  const matches = workflows.filter((name) => name.startsWith(`${stem}-`));
  return matches.length === 1 ? matches[0] : 'shared';
}

function pointerToken(key) {
  return String(key).replaceAll('~', '~0').replaceAll('/', '~1');
}

function pointerKey(token) {
  return token.replaceAll('~1', '/').replaceAll('~0', '~');
}

// Keywords whose schemas describe the same data as the schema that holds them.
const SAME_PLACE = new Set(['allOf', 'anyOf', 'oneOf']);
// Keywords that hold schemas by name: the keys under them are names, not keywords.
const NAMED_SCHEMAS = new Set(['properties', 'patternProperties', 'dependentSchemas', '$defs', 'definitions']);

// Starts the place of a definition no $ref reaches: it describes no data yet.
const UNUSED = 'unused ';

// The most objects, and levels, walkSchema reads in one schema. The largest
// schema of SKF has under 100 objects; definitions that use each other can
// open out to millions.
const MOST_OBJECTS = 2000;
const MOST_LEVELS = 200;

/** The node a local $ref (`#`, `#/$defs/status`) names and its pointer, or null for any other $ref. */
function localRef(json, ref) {
  if (typeof ref !== 'string' || !/^#(?:\/|$)/.test(ref)) return null;
  let node = json;
  let pointer = '';
  for (const token of ref.split('/').slice(1)) {
    let key;
    try {
      key = pointerKey(decodeURIComponent(token));
    } catch {
      return null;
    }
    if (!node || typeof node !== 'object' || !Object.hasOwn(node, key)) return null;
    node = node[key];
    pointer += `/${pointerToken(key)}`;
  }
  return { node, pointer };
}

/**
 * Call `visit(node, pointer, place)` for every object of a schema. `pointer`
 * is where the object is written. `place` is the pointer of the data it
 * describes: each local $ref is followed, so a definition is visited once per
 * place that uses it (and not again inside itself), and an allOf, anyOf or
 * oneOf wrapper is left out. The other keywords stay in the place, so a value
 * that moves under `if` leaves its place. `not` is not read: what it lists is
 * refused, not offered. The place of a definition no $ref reaches is UNUSED
 * and its pointer. Throws past MOST_OBJECTS or MOST_LEVELS.
 */
function walkSchema(json, visit) {
  const definitions = new Map();
  const reached = new Set();
  let objects = 0;
  const walk = (node, pointer, place, { names = false, refs = [], level = 1 } = {}) => {
    if (!node || typeof node !== 'object') return;
    objects += 1;
    if (objects > MOST_OBJECTS || level > MOST_LEVELS) {
      throw new SurfaceError(
        `with each $ref followed, it holds more than ${MOST_OBJECTS} objects or ${MOST_LEVELS} levels, too many to compare`,
      );
    }
    const below = { refs, level: level + 1 };
    if (!names && !Array.isArray(node)) {
      visit(node, pointer, place);
      const target = localRef(json, node.$ref);
      if (target && !refs.includes(target.pointer)) {
        reached.add(target.pointer);
        walk(target.node, target.pointer, place, { ...below, refs: [...refs, target.pointer] });
      }
    }
    for (const [key, child] of Object.entries(node)) {
      const at = `${pointer}/${pointerToken(key)}`;
      const keyword = !names && !Array.isArray(node);
      if (keyword && (key === '$defs' || key === 'definitions')) {
        for (const [name, definition] of Object.entries(child || {})) definitions.set(`${at}/${pointerToken(name)}`, definition);
      } else if (keyword && SAME_PLACE.has(key) && Array.isArray(child)) {
        for (const [index, branch] of child.entries()) walk(branch, `${at}/${index}`, place, below);
      } else if (!keyword || !['enum', 'required', 'not'].includes(key)) {
        walk(child, at, `${place}/${pointerToken(key)}`, { ...below, names: keyword && NAMED_SCHEMAS.has(key) });
      }
    }
  };
  walk(json, '', '');
  // The map grows while it is read: a definition can hold definitions of its own.
  for (const [pointer, definition] of definitions) if (!reached.has(pointer)) walk(definition, pointer, UNUSED + pointer);
}

// What a schema says of a name at a place: it lists it, refuses it, says
// nothing of it, or uses a keyword this tool does not read. When every part of
// a schema must hold, a refusal decides; when one branch is enough, a listing
// does. A branch that says nothing lets a name through but never lists it: the
// null branch of a nullable `error` object keeps no error code. An unread
// answer is `listed` when a part that was read lists the name all the same.
const SILENT = Object.freeze({ is: 'silent' });
const REFUSED = Object.freeze({ is: 'refused' });
const listedAt = (pointer) => ({ is: 'listed', listed: true, pointer });
const unread = (keyword, listed = false) => ({ is: 'unread', listed, keyword });
const EVERY = ['refused', 'unread', 'listed', 'silent'];
const ONE = ['listed', 'unread', 'silent', 'refused'];

function decide(answers, order) {
  const found = order.map((is) => answers.find((answer) => answer.is === is)).find(Boolean) || SILENT;
  if (found.is !== 'unread') return found;
  const listed = answers.some((answer) => answer.listed);
  return unread(found.keyword, listed);
}

// Keywords that hold a schema for some of the data only, which a place does not
// tell apart: a name such a schema lists is unread, one it refuses or leaves out is not.
const CONDITIONS = new Set(['if', 'then', 'else', 'contains']);
// The type of the data a keyword describes: {"type": "null"} refuses every place under `properties`.
const DESCRIBES = {
  properties: 'object',
  patternProperties: 'object',
  additionalProperties: 'object',
  items: 'array',
  prefixItems: 'array',
};

/** True when the `type` of a schema leaves out the JSON type `type`. */
function typeRefuses(node, type) {
  if (node.type === undefined || type === undefined) return false;
  const types = new Set([node.type].flat());
  return !types.has(type) && !(type === 'integer' && types.has('number'));
}

// Keywords that decide nothing about a value, or that askSchema reads in full.
const READ = new Set(['type', 'enum', 'const', 'not', '$defs', 'definitions', 'title', 'description', '$comment', 'default', 'examples']);

/**
 * True when askSchema reads every keyword of a schema, so a value the schema
 * says nothing of is sure to be accepted. One with a `minLength` may refuse it.
 * `known` holds the answer of each definition, false while it is being read.
 */
function isReadInFull(json, schema, known = new Map()) {
  if (typeof schema === 'boolean') return true;
  if (!schema || typeof schema !== 'object') return false;
  return Object.entries(schema).every(([key, child]) => {
    if (SAME_PLACE.has(key)) return Array.isArray(child) && child.every((branch) => isReadInFull(json, branch, known));
    if (key !== '$ref') return READ.has(key);
    const target = localRef(json, child);
    if (!target) return false;
    if (!known.has(target.pointer)) {
      known.set(target.pointer, false);
      known.set(target.pointer, isReadInFull(json, target.node, known));
    }
    return known.get(target.pointer);
  });
}

function jsonType(value) {
  if (value === null) return 'null';
  if (Array.isArray(value)) return 'array';
  return Number.isInteger(value) ? 'integer' : typeof value;
}

/**
 * What `json` says of a schema item at the item's place: whether the place
 * still accepts the enum value, or still declares the property. The schema's
 * own tree is asked, so it does not matter at which pointer the name is
 * written: a local $ref is followed, every branch of an allOf and the keywords
 * beside it must accept, and one branch of an anyOf or oneOf is enough (but a
 * value two branches of a oneOf accept is refused). A value is decided by
 * `enum`, `const`, `type` and a `not` that lists it, a property by a `false`
 * schema and by `additionalProperties: false` in a schema that does not declare
 * it. Every other keyword but the unread ones counts as saying nothing.
 *
 * @returns {{is: 'listed', listed: true, pointer: string}|{is: 'unread', listed: boolean, keyword: string}|{is: 'refused'}|{is: 'silent'}}
 */
function askSchema(json, item) {
  const property = item.kind === 'schema-property';
  const value = property ? undefined : JSON.parse(item.id);
  const same = (other) => JSON.stringify(other) === item.id;
  const asked = new Map();
  const ask = (node, pointer, steps) => {
    const key = `${steps.length} ${pointer}`;
    if (!asked.has(key)) {
      // A $ref back to a schema that is being asked adds nothing to it.
      asked.set(key, SILENT);
      asked.set(key, answer(node, pointer, steps));
    }
    return asked.get(key);
  };
  const ownAnswer = (node, pointer, steps) => {
    if (steps.length === 0) {
      const lists = [];
      if (Array.isArray(node.enum)) lists.push(node.enum.some((entry) => same(entry)) ? listedAt(pointer) : REFUSED);
      if (Object.hasOwn(node, 'const')) lists.push(same(node.const) ? listedAt(pointer) : REFUSED);
      return decide(lists, EVERY);
    }
    const [keyword, name] = steps;
    const child = Object.hasOwn(node, keyword) ? node[keyword] : undefined;
    const at = `${pointer}/${pointerToken(keyword)}`;
    if (!NAMED_SCHEMAS.has(keyword) && !Array.isArray(child)) {
      const inside = ask(child, at, steps.slice(1));
      return inside.is === 'listed' && CONDITIONS.has(keyword) ? unread(keyword, true) : inside;
    }
    if (child && typeof child === 'object' && Object.hasOwn(child, name)) {
      return ask(child[name], `${at}/${pointerToken(name)}`, steps.slice(2));
    }
    if (keyword !== 'properties' || node.additionalProperties !== false) return SILENT;
    return node.patternProperties ? unread('patternProperties') : REFUSED;
  };
  const answer = (node, pointer, steps) => {
    if (node === false) return REFUSED;
    if (node === undefined) return SILENT;
    if (property && steps.length === 0) return listedAt(pointer);
    if (!node || typeof node !== 'object' || Array.isArray(node)) return SILENT;
    const answers = [ownAnswer(node, pointer, steps)];
    if (typeRefuses(node, steps.length === 0 ? jsonType(value) : DESCRIBES[steps[0]])) answers.push(REFUSED);
    if (node.$ref !== undefined) {
      const target = localRef(json, node.$ref);
      answers.push(target ? ask(target.node, target.pointer, steps) : unread(`$ref: ${node.$ref}`));
    }
    for (const keyword of ['$dynamicRef', '$recursiveRef']) if (node[keyword] !== undefined) answers.push(unread(keyword));
    for (const keyword of SAME_PLACE) {
      if (!Array.isArray(node[keyword])) continue;
      const branches = node[keyword].map((branch, index) => ask(branch, `${pointer}/${keyword}/${index}`, steps));
      const accepts = ({ is }, index) => is === 'listed' || (is === 'silent' && isReadInFull(json, node[keyword][index]));
      const twice = keyword === 'oneOf' && steps.length === 0 && branches.filter((branch, index) => accepts(branch, index)).length > 1;
      answers.push(twice ? REFUSED : decide(branches, keyword === 'allOf' ? EVERY : ONE));
    }
    const conditional = [
      ...['then', 'else'].map((keyword) => [keyword, node.if === undefined ? undefined : node[keyword], `/${keyword}`]),
      ...Object.entries(node.dependentSchemas || {}).map(([name, schema]) => [
        'dependentSchemas',
        schema,
        `/dependentSchemas/${pointerToken(name)}`,
      ]),
    ];
    for (const [keyword, schema, at] of conditional) {
      if (ask(schema, pointer + at, steps).is !== 'silent') answers.push(unread(keyword));
    }
    if (node.not !== undefined) {
      const inside = ask(node.not, `${pointer}/not`, steps).is;
      const here = steps.length <= (property ? 2 : 0);
      const matches = inside === 'listed' || (inside === 'silent' && here && isReadInFull(json, node.not));
      if (matches && !property) answers.push(REFUSED);
      else if (matches || inside === 'unread' || (inside === 'silent' && here)) answers.push(unread('not'));
    }
    return decide(answers, EVERY);
  };
  const steps = item.place
    .replace(UNUSED, '')
    .split('/')
    .slice(1)
    .map((token) => pointerKey(token));
  return ask(json, '', steps);
}

/** What the schemas of one tree say of a schema item; a schema file the tree lacks says nothing. */
function askTree(tree, item) {
  const schema = tree.schemas.get(item.schema);
  return schema ? askSchema(schema.json, item) : SILENT;
}

function schemaItems(tree, paths, workflows, renames, add) {
  const schemas = new Map();
  for (const file of tree.files.filter((name) => paths.schemaFile.test(name))) {
    let json;
    try {
      json = JSON.parse(tree.read(file));
    } catch {
      continue;
    }
    const workflow = schemaWorkflow(file, workflows, renames);
    // The schema's file name keys its items, so a schemas folder that moves
    // (src/shared/scripts/schemas/ to skills/bmod-skf/scripts/schemas/) moves none.
    const schema = path.posix.basename(file);
    schemas.set(schema, { file, workflow, json });
    const read = (node, pointer, place) => {
      const item = (fields, suffix = '') =>
        add({ workflow, file, schema, where: `${file}#${pointer}${suffix}`, pointer: pointer + suffix, place: place + suffix, ...fields });
      if (Array.isArray(node.enum)) {
        for (const value of node.enum) item({ kind: 'schema-enum', token: String(value), id: JSON.stringify(value) });
      }
      if (node.properties && typeof node.properties === 'object' && !Array.isArray(node.properties)) {
        for (const name of Object.keys(node.properties)) {
          item({ kind: 'schema-property', token: name }, `/properties/${pointerToken(name)}`);
        }
      }
      if (Array.isArray(node.required)) {
        for (const name of node.required) item({ kind: 'schema-required', token: String(name) });
      }
    };
    try {
      walkSchema(json, read);
    } catch (error) {
      if (error instanceof SurfaceError) error.message = `${file}: ${error.message}`;
      throw error;
    }
  }
  return schemas;
}

function cells(row) {
  return row.split('|').slice(1, -1);
}

function isSeparatorRow(row) {
  return /^\|[\s:|-]+$/.test(row.trim());
}

/**
 * Rows of every Markdown table whose header row matches `header`.
 *
 * @returns {string[][]} the cells of each body row
 */
function tableRows(text, header) {
  const rows = [];
  let inTable = false;
  for (const line of (text || '').split('\n')) {
    if (!line.trim().startsWith('|')) {
      inTable = false;
      continue;
    }
    if (!inTable) {
      inTable = header.test(line);
      continue;
    }
    if (!isSeparatorRow(line)) rows.push(cells(line.trim()));
  }
  return rows;
}

function menuItems(tree, paths, add) {
  const text = tree.read(paths.forgerSkill);
  if (text === null) return;
  const capabilities = text.split(/^## Capabilities\s*$/m)[1];
  if (capabilities === undefined) return;
  const section = capabilities.split(/^## /m)[0];
  for (const row of tableRows(section, /^\|\s*#\s*\|\s*Code\s*\|/)) {
    const code = (row[1] || '').replaceAll('`', '').trim();
    if (/^[A-Z]{2,3}$/.test(code)) add({ kind: 'menu-code', workflow: 'skf-forger', token: code, where: paths.forgerSkill });
  }
}

function aliasItems(tree, paths, add) {
  const text = tree.read(paths.pipelineContracts);
  if (text === null) return;
  const aliases = new Map();
  for (const row of tableRows(text, /^\|\s*Alias\s*\|/)) {
    const alias = (row[0] || '').replaceAll('`', '').trim();
    if (/^[a-z][a-z0-9-]*$/.test(alias)) aliases.set(alias, 'active');
  }
  for (const match of text.matchAll(/(?:\*\*)?Deprecated alias(?:es)?:(?:\*\*)?\s*((?:`[\w-]+`(?:\s*(?:,|and|, and)\s*)?)+)/g)) {
    for (const name of match[1].matchAll(/`([\w-]+)`/g)) if (!aliases.has(name[1])) aliases.set(name[1], 'deprecated');
  }
  for (const [alias, state] of aliases) {
    add({ kind: 'pipeline-alias', workflow: 'skf-forger', token: alias, where: paths.pipelineContracts, detail: state });
  }
}

/** Lower-cased text with punctuation and spacing flattened, so a reflow is not a change. */
function normalizeText(text) {
  return text
    .toLowerCase()
    .replaceAll(EM_DASH, ' ')
    .replaceAll(/[\s:;,.()|\\`]+/g, ' ')
    .trim();
}

const FLAG_IN_BACKTICKS = /`((--[a-z][a-z0-9-]*|-[A-Za-z])(?![\w-])[^`]*)`/g;
// A long flag written without backticks, such as `--batch [optional]` in
// skf-create-skill's Inputs row. Short flags are only read in backticks: a
// bare "-X" is too easy to find in prose.
const BARE_LONG_FLAG = /(?<![\w`-])(--[a-z][a-z0-9-]*)(?![\w-])/g;
// The rows of a SKILL.md or invocation-contract.md table that list a workflow's flags.
const FLAG_ROW = /^\|\s*\*\*(Flags|Inputs|Headless inputs|Headless flag|Overrides)\*\*\s*\|/;

/**
 * The flags of one flag row, each with the text that follows its mentions up
 * to the next flag. A backticked span counts when a flag opens it; a flag
 * inside a span that starts with other text (`campaign resume [--from=<x>]`)
 * is part of that text, not a flag of its own.
 *
 * @returns {Map<string, string>} flag -> normalized text
 */
function flagsInRow(row) {
  const flags = new Map();
  const matches = [...row.matchAll(FLAG_IN_BACKTICKS)].map((match) => ({
    index: match.index,
    length: match[0].length,
    flag: match[2],
    text: match[1],
  }));
  const outsideSpans = row.replaceAll(/`[^`]*`/g, (span) => ' '.repeat(span.length));
  for (const match of outsideSpans.matchAll(BARE_LONG_FLAG)) {
    matches.push({ index: match.index, length: match[0].length, flag: match[1], text: match[1] });
  }
  matches.sort((a, b) => a.index - b.index);
  for (const [index, match] of matches.entries()) {
    const end = index + 1 < matches.length ? matches[index + 1].index : row.length;
    const following = row.slice(match.index + match.length, end);
    const text = normalizeText(`${match.text} ${following}`);
    flags.set(match.flag, flags.has(match.flag) ? `${flags.get(match.flag)} ${text}` : text);
  }
  return flags;
}

/**
 * The flags of each workflow's flag rows, read from its SKILL.md and then from
 * its references/invocation-contract.md, where a headless contract lifted out
 * of SKILL.md keeps its rows (skf-brief-skill's Inputs row): a row moved from
 * one file to the other moves no flag. A flag in the rows of both files is
 * one item, with the text of both, SKILL.md's first.
 *
 * @returns {{skillFiles: string[], contractFiles: string[]}} the files read
 */
function flagItems(tree, paths, add) {
  const readable = (pattern) => tree.files.filter((file) => pattern.test(file) && tree.read(file) !== null);
  const skillFiles = readable(paths.workflowSkill);
  const contractFiles = readable(paths.workflowContract);
  const workflows = new Map();
  for (const file of [...skillFiles, ...contractFiles]) {
    const workflow = workflowOf(file, paths);
    if (!workflows.has(workflow)) workflows.set(workflow, new Map());
    const flags = workflows.get(workflow);
    for (const line of tree.read(file).split('\n')) {
      if (!FLAG_ROW.test(line)) continue;
      for (const [flag, description] of flagsInRow(line)) {
        const found = flags.get(flag);
        if (found) {
          found.description = `${found.description} ${description}`;
          if (found.files.at(-1) !== file) found.files.push(file);
        } else {
          flags.set(flag, { description, files: [file] });
        }
      }
    }
  }
  for (const [workflow, flags] of workflows) {
    for (const [flag, { description, files }] of flags) {
      add({ kind: 'flag', workflow, token: flag, where: files.join(', '), detail: description });
    }
  }
  return { skillFiles, contractFiles };
}

// A long flag named as a whole token, in backticks or not: `--brief <file>`,
// --from=<skill>, `campaign resume [--from=<skill>]`. --brief-file is another flag.
const LONG_FLAG_TOKEN = /(?<![\w-])(--[a-z][a-z0-9-]*)(?![\w-])/g;
// Backticked spans on one line, paired from the left, so the closing backtick
// of one span never opens the next. A short flag counts only when it opens a
// span, as in a flag row: the -H of `curl -H x` belongs to curl.
const BACKTICK_SPAN = /`([^`\n]*)`/g;
const SHORT_FLAG_START = /^(-[A-Za-z])(?![\w-])/;
const FENCE = /^\s*(```|~~~)/;
// A command that runs another program: its flags are that program's, as in
// `uv run {detectToolsHelper} --require-tier "{require_tier}"` or
// `git checkout --force`. `/skf-setup --quiet` runs the workflow itself.
const COMMAND =
  /^\s*(?:\$\s+)?(?:(?:uv|uvx|python3?|py|node|npx|npm|pnpm|yarn|bun|git|gh|bash|sh|curl|jq|ast-grep|sg|qmd|ccc|tessl|docker|make|pip3?|pipx|cargo)(?=\s|$)|\{\w+(?:Helper|Script)\})/;
// A flag handed a {variable}: `--require-tier "{require_tier}"`, an argument
// the workflow builds for a helper. The workflow's own flags are written with
// <placeholders>, as in `--require-tier=<Quick|Forge>`.
const PASSED_FLAG = /^\s*--[a-z][a-z0-9-]*(?:\s+|=)["']?\{/;
// A sentence that records a removal or a rename: "`--quiet` was renamed to
// `--silent`." It names a flag the workflow no longer takes.
const REMOVAL_NOTE = /(?<![\w-])(?:renamed|removed|deprecated|no longer|formerly|replaced)(?![\w-])/i;
const SENTENCE_BREAK = /(?<=[.!?])\s+|\s\|\s/;

function flagKey(workflow, flag) {
  return `${workflow} ${flag}`;
}

/**
 * The text of one Markdown file whose flags show the workflow takes them:
 * commands that run another program, flags handed a {variable} and
 * sentences that record a removal or a rename are left out.
 */
function mentionText(text) {
  const kept = [];
  let fenced = false;
  let continued = false;
  const blankCommands = (line) =>
    line.replaceAll(BACKTICK_SPAN, (span, inner) => (COMMAND.test(inner) || PASSED_FLAG.test(inner) ? ' ' : span));
  for (const line of text.split('\n')) {
    if (FENCE.test(line)) {
      fenced = !fenced;
      continued = false;
      continue;
    }
    if (fenced) {
      // A command line of a fenced block, with the lines a trailing \ continues it onto.
      const command = continued || COMMAND.test(line) || /\buv run\b/.test(line);
      continued = command && /\\\s*$/.test(line);
      if (!command) kept.push(line);
      continue;
    }
    kept.push(
      blankCommands(line)
        .split(SENTENCE_BREAK)
        .filter((sentence) => !REMOVAL_NOTE.test(sentence))
        .join(' '),
    );
  }
  return kept.join('\n');
}

/**
 * Where each workflow's Markdown names each flag, so that a flag whose row is
 * deleted while the workflow still documents it (in a step table, a reference
 * file) is not taken for a removal.
 *
 * @returns {Map<string, string[]>} "workflow flag" -> the files that name it, sorted
 */
function flagMentions(tree, paths) {
  const mentions = new Map();
  const note = (workflow, flag, file) => {
    const key = flagKey(workflow, flag);
    if (!mentions.has(key)) mentions.set(key, []);
    const files = mentions.get(key);
    if (files.at(-1) !== file) files.push(file);
  };
  for (const file of tree.files) {
    const match = paths.workflowMarkdown.exec(file);
    if (!match) continue;
    const text = tree.read(file);
    if (!text) continue;
    const counted = mentionText(text);
    for (const found of counted.matchAll(LONG_FLAG_TOKEN)) note(match[1], found[1], file);
    for (const span of counted.matchAll(BACKTICK_SPAN)) {
      const short = SHORT_FLAG_START.exec(span[1]);
      if (short) note(match[1], short[1], file);
    }
  }
  return mentions;
}

function exitCodeItems(tree, paths, add) {
  const codes = new Map();
  for (const file of tree.files) {
    const match = paths.workflowSkill.exec(file) || paths.workflowReference.exec(file);
    if (!match) continue;
    const workflow = match[1];
    for (const row of tableRows(tree.read(file), /^\|\s*(Exit code|Exit|Code)\s*\|/i)) {
      const code = /^\s*`?(\d+)`?\s*$/.exec(row[0] || '');
      if (!code) continue;
      const key = `${workflow} ${code[1]}`;
      if (!codes.has(key)) codes.set(key, { workflow, code: code[1], meanings: new Set(), files: new Set() });
      codes.get(key).meanings.add(normalizeText(row[1] || ''));
      codes.get(key).files.add(file);
    }
  }
  for (const { workflow, code, meanings, files } of codes.values()) {
    add({ kind: 'exit-code', workflow, token: code, where: [...files].sort().join(', '), detail: [...meanings].sort().join(' / ') });
  }
}

const HALT_REASON = /halt_reason[`"]?\s*:?\s*[`"]([a-z0-9][a-z0-9-]*)[`"]/g;
// `emit-halt ... --halt-reason write-failed`; a placeholder such as '<halt_reason>' is not a value.
const HALT_REASON_OPTION = /--halt-reason[ =]['"]?([a-z0-9][a-z0-9-]*)(?![\w-])/g;
// phase `step 1:run-folder`, "phase":"generate-output:not-a-stack": the step before the colon is words joined by
// a space or a hyphen, so a step with a leading or trailing hyphen is no value and no prose outside the quotes is taken.
const ERROR_PHASE = /phase[`"]?\s*:?\s*[`"]([a-z0-9]+(?:[ -][a-z0-9]+)*:[a-z0-9][a-z0-9-]*)[`"]/g;

function haltItems(tree, paths, add) {
  const root = `${paths.layout.skillsRoot}/`;
  for (const file of tree.files) {
    if (!file.endsWith('.md') || !file.startsWith(root)) continue;
    const text = tree.read(file);
    if (!text || (!text.includes('halt_reason') && !text.includes('--halt-reason') && !text.includes('phase'))) continue;
    const workflow = workflowOf(file, paths);
    for (const match of text.matchAll(HALT_REASON)) add({ kind: 'halt-reason', workflow, token: match[1] });
    for (const match of text.matchAll(HALT_REASON_OPTION)) add({ kind: 'halt-reason', workflow, token: match[1] });
    for (const match of text.matchAll(ERROR_PHASE)) add({ kind: 'error-phase', workflow, token: match[1] });
  }
}

/**
 * The keys a tree's module config declares, and the file they come from:
 * the top-level keys of module.yaml that hold a mapping (v12, and a v13 tree
 * whose record has no bmod.toml yet, which keeps skills/module.yaml), or the
 * config question and default keys of the record's bmod.toml (v13; none when
 * it is not TOML).
 *
 * @returns {{keys: string[], source: string}}
 */
function moduleConfigKeys(tree, paths) {
  const text = tree.read(paths.moduleConfig);
  if (paths.layout.name === 'v13' && text !== null && text !== undefined) {
    return { keys: configKeys(tryParseToml(text)), source: paths.moduleConfig };
  }
  const source = paths.layout.legacyModuleConfig || paths.moduleConfig;
  const yaml = (paths.layout.legacyModuleConfig ? tree.read(source) : text) || '';
  return { keys: [...yaml.matchAll(/^([a-z_][a-z0-9_]*):\s*$/gm)].map((match) => match[1]), source };
}

function keyItems(tree, paths, add) {
  for (const match of (tree.read(paths.preferences) || '').matchAll(/^([a-z_][a-z0-9_]*):/gm)) {
    add({ kind: 'preference', workflow: 'preferences', token: match[1], where: paths.preferences });
  }
  const { keys, source } = moduleConfigKeys(tree, paths);
  for (const key of keys) {
    add({ kind: 'config', workflow: 'module config', token: key, where: source });
  }
}

/**
 * The workflow renames a tree records, and the file they come from: the
 * `renamed` entries of its retired.toml, else KNOWN_RENAMES and no file (a
 * v12 tree, or a retired.toml that is missing or not TOML).
 *
 * @returns {{renames: {from: string, to: string}[], source: string|null}}
 */
function treeRenames(tree, paths) {
  const text = paths.retired ? tree.read(paths.retired) : null;
  const retired = text === null ? null : tryParseToml(text);
  return retired ? { renames: retiredRenames(retired), source: paths.retired } : { renames: [...KNOWN_RENAMES], source: null };
}

/**
 * The minimum of each tool in the tool list, keyed by the tool: a fragment
 * names it by its `name`. A tree whose list is missing or not YAML has none.
 */
function toolMinimumItems(tree, paths, add) {
  let tools;
  try {
    tools = YAML.parse(tree.read(paths.toolRequirements) || '')?.tools;
  } catch {
    return;
  }
  if (!tools || typeof tools !== 'object' || Array.isArray(tools)) return;
  for (const [key, tool] of Object.entries(tools)) {
    const minimum = tool && typeof tool.minimum === 'string' ? tool.minimum.trim() : '';
    if (!/^\d+(?:\.\d+)*$/.test(minimum)) continue;
    add({
      kind: 'tool-minimum',
      workflow: 'requirements',
      token: String(tool.name || key),
      where: paths.toolRequirements,
      detail: minimum,
      id: key,
    });
  }
}

/**
 * The key of an item. A schema item is keyed by schema file name, pointer,
 * place and value alone: its workflow is worked out from the workflow folders in the
 * tree, so adding one such as skf-update-stack-skill would otherwise re-key
 * every item of an unchanged skf-update schema and report each as removed.
 */
function itemKey(item) {
  const owner = item.schema ? `${item.schema}#${item.pointer} ${item.place}` : item.workflow;
  return [item.kind, owner, item.token, item.id || ''].join('|');
}

/**
 * Every covered item of one tree.
 *
 * @returns {{items: Map<string, object>, skillFiles: string[], contractFiles: string[],
 *   schemas: Map<string, {file: string, workflow: string, json: *}>, schemaFiles: string[],
 *   workflows: string[], flagMentions: Map<string, string[]>, renames: {from: string, to: string}[], layout: string}}
 */
function extractSurfaces(tree) {
  const paths = pathsOf(tree);
  const items = new Map();
  const add = (item) => {
    const key = itemKey(item);
    if (!items.has(key)) items.set(key, { key, where: '', detail: '', ...item });
  };
  const workflows = tree.files
    .map((file) => paths.workflowSkill.exec(file))
    .filter(Boolean)
    .map((match) => match[1]);
  const { renames, source: retiredFile } = treeRenames(tree, paths);
  const schemas = schemaItems(tree, paths, workflows, renames, add);
  menuItems(tree, paths, add);
  aliasItems(tree, paths, add);
  const { skillFiles, contractFiles } = flagItems(tree, paths, add);
  exitCodeItems(tree, paths, add);
  haltItems(tree, paths, add);
  keyItems(tree, paths, add);
  toolMinimumItems(tree, paths, add);
  return {
    items,
    skillFiles,
    contractFiles,
    schemas,
    schemaFiles: [...schemas.values()].map(({ file }) => file),
    workflows,
    flagMentions: flagMentions(tree, paths),
    renames,
    retiredFile,
    layout: paths.layout.name,
  };
}

// --- Diff ---

/** "a, b, c and 2 more files": the first few files (or other `noun`s) of a list. */
function fileList(files, noun = 'file', shown = 3) {
  if (files.length <= shown) return files.join(', ');
  const more = files.length - shown;
  return `${files.slice(0, shown).join(', ')} and ${more} more ${noun}${more === 1 ? '' : 's'}`;
}

function describe(item, change, before) {
  const kind = KINDS[item.kind];
  if (change === 'renamed') return `${item.workflow}: ${kind.label} \`${item.token}\` renamed to \`${item.detail}\``;
  if (change === 'moved-out') {
    return (
      `${item.workflow}: ${kind.label} \`${item.token}\` left every flag row but is still named in ${fileList(before)}: ` +
      'if the workflow no longer accepts it, add a breaking fragment that names it'
    );
  }
  if (change === 'possible-rename') {
    const successors = before.successors.map((token) => `\`${token}\``).join(', ');
    return (
      `${item.workflow}: ${kind.label} \`${item.token}\` left every flag row as ${successors} entered one, a possible rename ` +
      `(still named in ${fileList(before.still)}; if the workflow still accepts \`${item.token}\`, put it back in a flag row)`
    );
  }
  let text = `${item.workflow}: ${kind.label} \`${item.token}\` ${change}`;
  if (change === 'changed' && item.kind === 'pipeline-alias')
    text = `${item.workflow}: ${kind.label} \`${item.token}\` is now ${item.detail}`;
  if (change === 'changed' && item.kind === 'flag') text = `${item.workflow}: ${kind.label} \`${item.token}\` text changed`;
  if (change === 'changed' && item.kind === 'exit-code') {
    text = `${item.workflow}: ${kind.label} \`${item.token}\` meaning changed from "${before}" to "${item.detail}"`;
  }
  if (change === 'added' && item.kind === 'exit-code') text += ` (${item.detail})`;
  if (change === 'removed' && item.kind === 'exit-code') text += ` (was ${item.detail})`;
  if (item.kind === 'tool-minimum') {
    if (change === 'added') return `${text} (${item.detail})`;
    if (change === 'removed') return `${text} (was ${item.detail})`;
    return `${item.workflow}: ${kind.label} \`${item.token}\` ${change} from ${before} to ${item.detail}`;
  }
  if (change === 'moved') return `${text} from ${before} to #${item.pointer}`;
  if (item.schema) text += ` (${item.where}${viaRef(item) ? `, used at #${item.place}` : ''})`;
  return text;
}

/** Why a schema item counts as removed, or what to say of it, as the end of its text; '' when there is nothing to add. */
function whyRemoved({ unread, still, entered }) {
  if (unread) {
    return `; this check cannot read \`${unread}\` at that place, so it counts as removed: write that part another way, or name it in a breaking fragment`;
  }
  if (still.length > 0) return `; still written at ${fileList(still, 'place')}, but the schema no longer accepts it at that place`;
  if (entered.length > 0) {
    return `; the same name entered the schema at ${fileList(entered, 'place')}: a breaking fragment that names it says whether it moved there`;
  }
  return '';
}

/** True when a $ref elsewhere in the schema brings the item to its place. */
function viaRef(item) {
  return !item.place.startsWith(UNUSED) && item.place !== item.pointer.replaceAll(/\/(?:allOf|anyOf|oneOf)\/\d+(?=\/|$)/g, '');
}

/** Same kind, schema file and value, wherever it is. */
function nameKey(item) {
  return [item.kind, item.schema, item.token, item.id || ''].join('|');
}

/**
 * The renames the head records that this diff shows: the base has the old
 * workflow folder, the head has the new one, and neither has both.
 *
 * @returns {Map<string, string>} old name -> new name
 */
function appliedRenames(base, head) {
  const applied = new Map();
  const before = new Set(base.workflows || []);
  const after = new Set(head.workflows || []);
  for (const { from, to } of head.renames || []) {
    if (before.has(from) && !before.has(to) && after.has(to) && !after.has(from) && !applied.has(from)) applied.set(from, to);
  }
  return applied;
}

/** The base's items and flag mentions with each renamed workflow under its new name. */
function underNewNames(base, renames) {
  if (renames.size === 0) return { items: base.items, flagMentions: base.flagMentions };
  const items = new Map();
  for (const item of base.items.values()) {
    const workflow = renames.get(item.workflow);
    const moved = workflow ? { ...item, workflow } : item;
    const key = workflow ? itemKey(moved) : item.key;
    if (!items.has(key)) items.set(key, { ...moved, key });
  }
  const flagMentions = new Map();
  for (const [key, files] of base.flagMentions || []) {
    const space = key.indexOf(' ');
    const workflow = renames.get(key.slice(0, space));
    flagMentions.set(workflow ? flagKey(workflow, key.slice(space + 1)) : key, files);
  }
  return { items, flagMentions };
}

// A place that every branch of an allOf describes at once, so a value one of
// them refuses there was never on offer, whatever its own enum says.
const PLAIN_PLACE = /^(?:\/(?:properties|patternProperties)\/[^/]*|\/items)*$/;

/**
 * The enum values and properties that stood at their place in the base and do
 * not in the head, and the ones that stand there at another pointer. A name is
 * judged whether or not it is still written at its pointer, since a schema
 * beside it can refuse it. Where a keyword cannot be read, a name that left its
 * pointer is a removal, and one that stayed is one when the base listed it at
 * its place and the head does not.
 *
 * @returns {{removed: object[], moved: {from: object, to: object}[]}}
 */
function leftPlaces(base, head) {
  const removed = new Map();
  const moved = new Map();
  for (const [key, item] of base.items) {
    if (!KINDS[item.kind].moved) continue;
    const stayed = head.items.has(key);
    const now = askTree(head, item);
    if (stayed && now.listed) continue;
    if (now.is === 'listed') {
      if (now.pointer === item.pointer) continue;
      const { file, workflow } = head.schemas.get(item.schema);
      const to = { ...item, workflow, where: `${file}#${now.pointer}`, pointer: now.pointer };
      moved.set(`${nameKey(item)}|${item.pointer}|${now.pointer}`, { from: item, to });
      continue;
    }
    const was = askTree(base, item);
    const stood = was.listed || (was.is === 'unread' && !(stayed && now.is === 'unread'));
    if (!stood && (stayed || PLAIN_PLACE.test(item.place))) continue;
    const name = `${nameKey(item)}|${item.place}`;
    if (!removed.has(name)) removed.set(name, { ...item, unread: now.keyword });
  }
  return { removed: [...removed.values()], moved: [...moved.values()] };
}

/** `#` and the place of a schema item, or its pointer where the place is only that pointer without wrappers. */
function shownPlace(item) {
  return `#${viaRef(item) ? item.place : item.pointer}`;
}

/** What `show` prints of each schema name in `items`, by `keyOf`, each once. */
function placesByName(items, keyOf, show) {
  const places = new Map();
  for (const item of items) {
    if (!KINDS[item.kind].moved) continue;
    const key = keyOf(item);
    if (!places.has(key)) places.set(key, new Set());
    places.get(key).add(show(item));
  }
  return places;
}

/**
 * Compare two extractions. A workflow the head renamed (appliedRenames) is
 * one hard finding, and the base's items of it are compared under the new
 * name.
 *
 * @returns {{hard: object[], additive: object[], review: object[]}} findings per group, each with its `text`, and with
 *   `plain`, the text without its end, when whyRemoved adds one
 */
function diffSurfaces(extractedBase, head) {
  const findings = [];
  const renames = appliedRenames(extractedBase, head);
  const base = { ...extractedBase, ...underNewNames(extractedBase, renames) };
  const push = (item, change, before) => {
    const group = KINDS[item.kind][change];
    if (!group) return;
    const text = describe(item, change, before);
    const why = change === 'removed' && item.schema ? whyRemoved(before) : '';
    findings.push({
      group,
      kind: item.kind,
      change,
      workflow: item.workflow,
      token: item.token,
      where: item.where,
      text: text + why,
      ...(why && { plain: text }),
    });
  };
  const { removed, moved } = leftPlaces(base, head);
  for (const [key, item] of base.items) {
    const now = head.items.get(key);
    if (!now) {
      if (!KINDS[item.kind].moved) removed.push(item);
    } else if (item.kind === 'tool-minimum') {
      // "2.15" and "2.15.0" are the same minimum: only a move up or down counts.
      const direction = compareVersions(now.detail, item.detail);
      if (direction !== 0) push(now, direction > 0 ? 'raised' : 'lowered', item.detail);
    } else if (item.detail !== now.detail) push(now, 'changed', item.detail);
  }
  // A schema name its place already had is no addition at another pointer.
  const added = [...head.items]
    .filter(([key, item]) => !base.items.has(key) && !(KINDS[item.kind].moved && askTree(base, item).is === 'listed'))
    .map(([, item]) => item);
  // Where each schema name entered, and where the head still writes it at the same place.
  const entered = placesByName(added, nameKey, shownPlace);
  const placeKey = (item) => `${nameKey(item)}|${item.place}`;
  const written = placesByName(head.items.values(), placeKey, (item) => `#${item.pointer}`);
  // Flags that entered a workflow's rows and that its Markdown never named
  // before: new names, which a flag leaving the rows may have been renamed to.
  const newNames = new Map();
  for (const item of added) {
    if (item.kind !== 'flag' || base.flagMentions.has(flagKey(item.workflow, item.token))) continue;
    if (!newNames.has(item.workflow)) newNames.set(item.workflow, []);
    newNames.get(item.workflow).push(item.token);
  }
  for (const item of removed) {
    // A flag that left every flag row but that its workflow's Markdown still
    // names may have moved: the review group lists where it is now. When a
    // new name entered the rows at the same time it may have been renamed
    // instead, with a note or a helper call keeping the old name in the
    // files, so it stays hard.
    const still = item.kind === 'flag' ? head.flagMentions.get(flagKey(item.workflow, item.token)) : undefined;
    const successors = still ? newNames.get(item.workflow) : undefined;
    if (successors) push(item, 'possible-rename', { still, successors });
    else if (still) push({ ...item, where: still.join(', ') }, 'moved-out', still);
    else {
      const at = (places, key) => [...(places.get(key) || [])];
      push(item, 'removed', { unread: item.unread, still: at(written, placeKey(item)), entered: at(entered, nameKey(item)) });
    }
  }
  for (const item of added) push(item, 'added');
  for (const { from, to } of moved) push(to, 'moved', from.where);
  for (const [from, to] of renames) {
    push({ kind: 'workflow', workflow: from, token: from, where: head.retiredFile || '', detail: to }, 'renamed');
  }
  // A moved-out flag comes first in the review group: it may be a silent breaking change.
  const movedOutFirst = (finding) => (finding.change === 'moved-out' ? 0 : 1);
  findings.sort(
    (a, b) =>
      movedOutFirst(a) - movedOutFirst(b) ||
      a.workflow.localeCompare(b.workflow, 'en') ||
      KIND_ORDER.indexOf(a.kind) - KIND_ORDER.indexOf(b.kind) ||
      a.token.localeCompare(b.token, 'en', { numeric: true }) ||
      a.text.localeCompare(b.text, 'en'),
  );
  const result = {};
  for (const group of GROUPS) result[group] = findings.filter((finding) => finding.group === group);
  return result;
}

/**
 * Diff the covered surfaces of two refs in `root`. A null `headRef` reads
 * the working tree.
 */
function compareRefs(root, baseRef, headRef = null) {
  const base = extractSurfaces(refTree(root, baseRef));
  const head = extractSurfaces(openTree(root, headRef));
  return { baseRef, headRef, headLabel: headRef || 'working tree', ...diffSurfaces(base, head), base, head };
}

// --- CLI ---

function argValue(argv, flag) {
  const index = argv.indexOf(flag);
  return index === -1 ? null : argv[index + 1];
}

const GROUP_TITLES = {
  hard: 'hard (minimum major; a breaking fragment must name each one)',
  additive: 'additive (minimum minor)',
  review: 'review (never fails; judge whether each one needs a note)',
};

function formatReport(report) {
  const lines = [`Covered surfaces: ${report.baseRef} -> ${report.headLabel}`];
  for (const group of GROUPS) {
    lines.push('', `${GROUP_TITLES[group]}: ${report[group].length}`);
    for (const finding of report[group]) lines.push(`  - ${finding.text}`);
  }
  return lines.join('\n');
}

function main(argv = process.argv.slice(2), env = process.env) {
  const root = path.resolve(argValue(argv, '--root') || path.join(__dirname, '..'));
  const inCi = env.GITHUB_ACTIONS === 'true' || env.CI === 'true';
  const baseRef = argValue(argv, '--base') || lastStableTag(root);
  const headRef = argValue(argv, '--head');
  if (!baseRef) {
    if (inCi) {
      console.error('error: no stable release tag found. Fetch tags (actions/checkout with fetch-depth: 0) or pass --base <ref>.');
      return 2;
    }
    console.log('No stable release tag found, so there is nothing to compare against (fetch tags or pass --base <ref>).');
    return 0;
  }
  for (const ref of [baseRef, headRef].filter(Boolean)) {
    if (!resolveCommit(root, ref)) {
      console.error(`error: ref ${ref} not found.`);
      return 2;
    }
  }
  let report;
  try {
    report = compareRefs(root, baseRef, headRef);
  } catch (error) {
    if (!(error instanceof SurfaceError)) throw error;
    console.error(`error: ${error.message}`);
    return 2;
  }
  if (argv.includes('--json')) {
    const { hard, additive, review } = report;
    console.log(JSON.stringify({ base: baseRef, head: report.headLabel, hard, additive, review }, null, 2));
  } else {
    console.log(formatReport(report));
  }
  return 0;
}

if (require.main === module) {
  process.exitCode = main();
}

module.exports = {
  GROUPS,
  KINDS,
  KNOWN_RENAMES,
  SurfaceError,
  appliedRenames,
  compareRefs,
  diffSurfaces,
  extractSurfaces,
  flagKey,
  flagsInRow,
  formatReport,
  isSurfaceFile,
  lastStableTag,
  main,
  openTree,
  parseCatFileBatch,
  refTree,
  resolveCommit,
  schemaWorkflow,
  workingTree,
};
