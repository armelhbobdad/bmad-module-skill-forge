/**
 * Toolsmith gate: BMAD-METHOD's own validators, pinned at one release, run
 * over this repository.
 *
 * BMAD v7 checks a module with the scripts its `bmad` and `bmad-toolsmith`
 * skills ship. This gate runs them, at the release test/toolsmith-baseline.json
 * names (`bmad_version`), over this checkout:
 *
 *   - validate_manifests.py --project-root .   (every bmod.toml and help/ tree)
 *   - for every folder under skills/:
 *       check_skill.py skills/<skill> --project-root . --root <bmad's skills folder> --outside-bmad
 *     (frontmatter and layout, paths, scripts, TOML, customization, and on the
 *     record folder the config reads against the record's questions)
 *
 * check_skill.py runs on one skill folder at a time, never on . or skills/:
 * there it finds skills/module.yaml, the stopper that keeps BMAD v6's
 * installer off this module, reports `legacy_module` and checks nothing.
 * Its advisories (customization findings other than an invalid token, menu
 * target or id key, and help frontmatter findings) are counted and never fail
 * the gate; its prose metrics (long paragraphs, repeated passages) are not read.
 * A link in skills/ is a finding of its own, and no run follows it.
 *
 * Each finding is keyed by skill, path, rule and text (never its line, which
 * moves with any edit above it) and compared with the baseline. The gate
 * fails on a finding the baseline does not hold, and on a baseline entry no
 * validator reports any more (stale), so the baseline only ever shrinks by an
 * edit to it. Two findings with one key count once.
 *
 * The scripts come from `--bmad-root`: a BMAD-METHOD checkout
 * (skills/core-tools/bmad/, skills/toolsmith/bmad-toolsmith/) or a BMAD v7
 * install's skills folder (bmad/ and bmad-toolsmith/ side by side). Default:
 * .claude/skills of this checkout, when it holds one. The version of the
 * bmod-core-tools and bmod-toolsmith records beside them must equal the
 * baseline's `bmad_version`. Each script runs as `uv run <script>`, which
 * reads its PEP 723 header for its dependencies. To get the pinned release
 * outside an install, clone it beside this checkout, never inside it:
 *
 *   git clone --depth 1 --branch v7.3.0 https://github.com/bmad-code-org/BMAD-METHOD ../BMAD-METHOD-v7.3.0
 *   node tools/toolsmith-gate.js --bmad-root ../BMAD-METHOD-v7.3.0
 *
 * check_skill reads the retired skill names from the retired.toml files beside
 * the skill it checks and beside its own skill, so the CI checkout
 * (.github/workflows/quality.yaml, python job) holds every
 * skills/<module>/<skill>/retired.toml of the release as well as the scripts.
 *
 * Usage:
 *   node tools/toolsmith-gate.js [--bmad-root <dir>] [--root <dir>] [--baseline <file>]
 *
 * Exit codes: 0 every finding is in the baseline and every entry was found;
 * 1 a new finding or a stale entry, and nothing else; 2 the gate has no
 * verdict, for one of these causes:
 *   - a usage error, or a broken setup: a --root with no skills/ folder, a
 *     baseline that is missing, cannot be read or does not load, BMAD scripts
 *     missing or at another version, or uv missing;
 *   - a validator that did not run to its report;
 *   - a report this gate cannot read in full: a list or the target is missing,
 *     check_skill counts more or fewer findings than the gate read, or its
 *     manifest check failed where validate_manifests passed.
 */

const { spawnSync } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');

const REPO = path.join(__dirname, '..');
const BASELINE = path.join('test', 'toolsmith-baseline.json');
const KEY_FIELDS = ['skill', 'path', 'rule', 'text'];

/** Where each script sits: an install's skills folder first, then a BMAD-METHOD checkout. */
const LAYOUTS = {
  bmad: { skill: ['bmad', 'skills/core-tools/bmad'], record: 'bmod-core-tools' },
  toolsmith: { skill: ['bmad-toolsmith', 'skills/toolsmith/bmad-toolsmith'], record: 'bmod-toolsmith' },
};
const SCRIPTS = {
  validate_manifests: ['bmad', 'validate_manifests.py'],
  check_skill: ['toolsmith', 'check_skill.py'],
};
/** check_skill's customization findings that fail its run; the others are advisories. */
const INVALID_CUSTOMIZATION = new Set(['unknown-token', 'menu-item-target', 'mixed-id-keys']);
/** The lists of a check_skill skill entry this gate reads; its prose metrics are the ones it does not. */
const SKILL_LISTS = ['init_findings', 'path_findings', 'script_findings', 'toml_errors', 'customize_findings', 'help_findings'];

class GateError extends Error {}

/** The key two findings share when they are the same finding. */
function findingKey(finding) {
  return JSON.stringify(KEY_FIELDS.map((field) => finding[field]));
}

/**
 * The baseline's release and entries.
 *
 * @param {string} text - test/toolsmith-baseline.json as read
 * @returns {{bmadVersion: string, entries: object[]}}
 * @throws {GateError} when it is not JSON, has no bmad_version, or an entry
 *   lacks a key field or repeats another
 */
function parseBaseline(text) {
  let data;
  try {
    data = JSON.parse(text);
  } catch (error) {
    throw new GateError(`the baseline is not JSON: ${error.message}`);
  }
  if (!data || typeof data.bmad_version !== 'string' || !/^\d+\.\d+\.\d+$/.test(data.bmad_version)) {
    throw new GateError('the baseline names no bmad_version (X.Y.Z)');
  }
  if (!Array.isArray(data.findings)) throw new GateError('the baseline has no findings list');
  const seen = new Set();
  for (const [index, entry] of data.findings.entries()) {
    for (const field of KEY_FIELDS) {
      if (typeof entry?.[field] !== 'string') {
        throw new GateError(`baseline findings[${index}] has no string ${field}`);
      }
    }
    const key = findingKey(entry);
    if (seen.has(key)) throw new GateError(`baseline findings[${index}] repeats an earlier entry`);
    seen.add(key);
  }
  return { bmadVersion: data.bmad_version, entries: data.findings };
}

/**
 * Findings against the baseline: the new ones, the stale entries, and how
 * many matched.
 *
 * @param {object[]} found - Findings, each with skill, path, rule and text
 * @param {object[]} entries - Baseline entries, keyed the same way
 * @returns {{added: object[], stale: object[], matched: number}}
 */
function compareFindings(found, entries) {
  const baselineKeys = new Set(entries.map(findingKey));
  const foundKeys = new Set();
  const added = [];
  for (const finding of found) {
    const key = findingKey(finding);
    if (foundKeys.has(key)) continue;
    foundKeys.add(key);
    if (!baselineKeys.has(key)) added.push(finding);
  }
  const stale = entries.filter((entry) => !foundKeys.has(findingKey(entry)));
  return { added, stale, matched: foundKeys.size - added.length };
}

/**
 * A list of {path, line, rule, text, fix}, paths relative to the skill: the
 * init, path and script findings of check_skill.py.
 */
function fromSkillReport(tool, skill, report) {
  if (!report || !Array.isArray(report.findings)) throw new GateError(`${tool} ${skill}: no findings list in its JSON`);
  return report.findings.map((item) => ({
    tool,
    skill,
    path: String(item.path),
    rule: String(item.rule),
    text: String(item.text),
    line: item.line,
    fix: item.fix,
  }));
}

/**
 * check_skill.py's `config_reads` (on the record folder's run) holds `unasked`
 * (a member reads a key its record does not declare) and `unread` (a declared
 * key no member reads), paths relative to the module folder, and `errors`
 * (a module root it could not read). A finding's skill is the member, or for
 * an unread key the record folder, and its path is relative to that skill.
 */
function fromConfigReads(report) {
  if (!['records', 'unasked', 'unread', 'errors'].every((list) => Array.isArray(report?.[list]))) {
    throw new GateError('check_skill config_reads: no records, unasked, unread and errors lists in its JSON');
  }
  const findings = report.unasked.map((item) => {
    const prefix = `${item.skill}/`;
    const file = String(item.file);
    return {
      tool: 'config_reads',
      skill: String(item.skill),
      path: file.startsWith(prefix) ? file.slice(prefix.length) : file,
      rule: 'unasked',
      text: String(item.key),
      line: item.line,
      fix: 'declare the key in the record, as a config question or default, or stop reading it',
    };
  });
  for (const item of report.unread) {
    const code = /^modules\.([^.]+)\./.exec(String(item.key))?.[1];
    const record = report.records.find((entry) => entry.code === code);
    const [skill, ...rest] = String(record?.path ?? '').split('/');
    findings.push({
      tool: 'config_reads',
      skill: record ? skill : '',
      path: record ? rest.join('/') : '',
      rule: 'unread',
      text: String(item.key),
      fix: 'read the key in a member (`resolve_config.py --key modules.<code>`), or drop it from the record',
    });
  }
  for (const item of report.errors) {
    findings.push({ tool: 'config_reads', skill: '', path: '', rule: 'config-reads-error', text: String(item.error) });
  }
  return findings;
}

/** The file and line of a customization finding's location, `file:line`. */
function splitLocation(location) {
  const match = /^(.*):(\d+)$/.exec(String(location));
  return match ? { path: match[1], line: Number(match[2]) } : { path: String(location), line: undefined };
}

/**
 * What one check_skill.py run on skills/<skill> found. Its JSON holds one
 * entry in `skills`, the folder itself, whose `path` is then the run's
 * `target`: check_skill writes both from one resolved path, with forward
 * slashes on every system. A folder with no SKILL.md is a finding, whether
 * check_skill exits 1 with only `no SKILL.md found` on stderr or checks the
 * skills nested under it, one of the same name included; so is an old-format
 * module (`legacy_module`), whose run checks nothing.
 *
 * check_skill counts what fails its run (`counts`), its manifest check apart
 * (`bmod`). That count must equal the findings read here, so that a kind of
 * finding this gate does not know stops it instead of going unseen.
 *
 * @returns {{findings: object[], advisories: number, readFindings: object[]|null, bmodValidation: object|null}}
 *   `readFindings` is null on every folder but the module record's, the one check_skill checks the config reads from
 * @throws {GateError} when the run printed neither a report nor that refusal, or a report this gate cannot read in full
 */
function fromCheckSkill(skill, run) {
  const only = (finding) => ({
    findings: [{ tool: 'check_skill', skill, ...finding }],
    advisories: 0,
    readFindings: null,
    bmodValidation: null,
  });
  const noSkill = only({ path: 'SKILL.md', rule: 'skill-md-missing', text: 'no SKILL.md', line: 1 });
  if (run.status === 1 && /^check_skill: no SKILL\.md found under /m.test(run.stderr)) return noSkill;
  const report = jsonReport('check_skill', skill, run, [0, 1]);
  if (report.legacy_module) return only({ path: '', rule: 'legacy-module', text: String(report.message) });
  if (!Array.isArray(report.skills)) throw new GateError(`check_skill ${skill}: no skills list in its JSON`);
  if (typeof report.target !== 'string') throw new GateError(`check_skill ${skill}: no target in its JSON`);
  if (report.skills.length !== 1 || report.skills[0].path !== report.target) return noSkill;

  const [entry] = report.skills;
  const missing = SKILL_LISTS.filter((list) => !Array.isArray(entry[list]));
  if (missing.length > 0) throw new GateError(`check_skill ${skill}: no ${missing.join(', ')} list in its JSON`);
  const findings = ['init_findings', 'path_findings', 'script_findings'].flatMap((list) =>
    fromSkillReport('check_skill', skill, { findings: entry[list] }),
  );
  for (const item of entry.toml_errors) {
    findings.push({ tool: 'check_skill', skill, path: String(item.path), rule: 'toml-error', text: String(item.error) });
  }
  const invalid = entry.customize_findings.filter((item) => INVALID_CUSTOMIZATION.has(item.rule));
  for (const item of invalid) {
    findings.push({ tool: 'check_skill', skill, ...splitLocation(item.location), rule: item.rule, text: String(item.detail) });
  }
  const readFindings = report.config_reads ? fromConfigReads(report.config_reads) : null;

  const counted = report.counts?.total - report.counts?.bmod;
  const read = findings.length + (readFindings?.length ?? 0);
  if (counted !== read) {
    throw new GateError(`check_skill ${skill} counts ${counted} findings besides its manifest check, and this gate read ${read}`);
  }
  return {
    findings,
    advisories: entry.customize_findings.length - invalid.length + entry.help_findings.length,
    readFindings,
    bmodValidation: report.bmod_validation ?? null,
  };
}

/**
 * validate_manifests.py prints `bmod file validation failed (N):` and one
 * indented problem a line on stderr, and exits 1; it names no rule or skill,
 * so each problem is a repository-wide finding whose text is the line.
 */
function fromValidateManifests(status, stderr) {
  if (status === 0) return [];
  const lines = stderr.split(/\r?\n/);
  const header = lines.findIndex((line) => /^bmod file validation failed \(\d+\):$/.test(line));
  if (status !== 1 || header === -1) return null;
  return lines
    .slice(header + 1)
    .filter((line) => line.startsWith('  ') && line.trim())
    .map((line) => ({ tool: 'validate_manifests', skill: '', path: '', rule: 'validate_manifests', text: line.trim() }));
}

/** The `version` of the [bmod] table in a bmod.toml, or null. */
function recordVersion(file) {
  if (!fs.existsSync(file)) return null;
  const text = fs.readFileSync(file, 'utf8');
  const table = /^\s*\[bmod\]\s*(?:#.*)?$([\s\S]*?)(?=^\s*\[|(?![\s\S]))/m.exec(text);
  return table ? (/^\s*version\s*=\s*"([^"]*)"/m.exec(table[1])?.[1] ?? null) : null;
}

/**
 * The scripts folder of each script, checked for every script and for the
 * pinned version of the records beside the two skills.
 *
 * @throws {GateError} with what is missing and how to get the release
 */
function resolveBmad(bmadRoot, version) {
  const fetchHint =
    `Clone BMAD-METHOD v${version} outside this checkout and pass it: ` +
    `git clone --depth 1 --branch v${version} https://github.com/bmad-code-org/BMAD-METHOD ../BMAD-METHOD-v${version}` +
    `, then node tools/toolsmith-gate.js --bmad-root ../BMAD-METHOD-v${version}`;
  const scripts = {};
  for (const [name, layout] of Object.entries(LAYOUTS)) {
    const skillDir = layout.skill.map((rel) => path.join(bmadRoot, ...rel.split('/'))).find((dir) => fs.existsSync(dir));
    if (!skillDir) {
      throw new GateError(`no ${layout.skill[0]} skill under ${bmadRoot} (looked for ${layout.skill.join(' and ')}). ${fetchHint}`);
    }
    const found = recordVersion(path.join(path.dirname(skillDir), layout.record, 'bmod.toml'));
    if (found !== version) {
      const what = found === null ? `no ${layout.record}/bmod.toml version beside it` : `${layout.record} is at ${found}`;
      throw new GateError(`${skillDir}: ${what}, and this gate is pinned at ${version}. ${fetchHint}`);
    }
    scripts[name] = path.join(skillDir, 'scripts');
  }
  const paths = {};
  for (const [tool, [owner, file]] of Object.entries(SCRIPTS)) {
    paths[tool] = path.join(scripts[owner], file);
    if (!fs.existsSync(paths[tool])) throw new GateError(`${paths[tool]} is missing. ${fetchHint}`);
  }
  // check_skill's --root: the folder that holds the bmad skill, where it finds validate_manifests.py.
  paths.validator_root = path.dirname(path.dirname(scripts.bmad));
  return paths;
}

/**
 * Every folder and every link directly in skills/, sorted by name. Each folder
 * is checked as a skill, so one with no SKILL.md is reported.
 */
function skillEntries(root) {
  return fs
    .readdirSync(path.join(root, 'skills'), { withFileTypes: true })
    .filter((entry) => (entry.isDirectory() || entry.isSymbolicLink()) && !entry.name.startsWith('.') && entry.name !== '__pycache__')
    .sort((a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : 0));
}

/**
 * The finding a link in skills/ is. check_skill.py resolves its target first,
 * so on a link it would check another folder: under that folder's name, and
 * away from the module record beside the link.
 */
function linkFinding(name) {
  return {
    tool: 'toolsmith-gate',
    skill: name,
    path: '',
    rule: 'skill-folder-link',
    text: 'a link, which check_skill cannot check in its place',
    fix: 'put the folder itself in skills/',
  };
}

function uvRun(root, script, args) {
  const run = spawnSync('uv', ['run', script, ...args], { cwd: root, encoding: 'utf8', maxBuffer: 64 * 1024 * 1024 });
  if (run.error) throw new GateError(`cannot run uv (${run.error.message}): install uv, https://docs.astral.sh/uv/`);
  return run;
}

/** A script's JSON report, when it exited with one of `okStatuses`. */
function jsonReport(tool, label, run, okStatuses) {
  if (okStatuses.includes(run.status)) {
    try {
      return JSON.parse(run.stdout);
    } catch {
      // Falls through to the error below, with the output that did not parse.
    }
  }
  throw new GateError(`${tool} ${label} exited ${run.status} without a JSON report:\n    ${tail(run.stderr || run.stdout || '')}`);
}

/** The last lines a failed run printed, indented under the message that quotes them. */
function tail(text) {
  return text.trim().split(/\r?\n/).slice(-5).join('\n    ');
}

/**
 * Every finding the validators report on `root`, and a count line per validator.
 *
 * @param {string} root - The repository
 * @param {object} scripts - What resolveBmad returns
 * @param {Function} uv - Runs a script from root: (root, script, args) => {status, stdout, stderr}
 * @returns {{findings: object[], summary: string[]}}
 * @throws {GateError} when a validator gives no report this gate can read
 */
function collectFindings(root, scripts, uv = uvRun) {
  const manifests = uv(root, scripts.validate_manifests, ['--project-root', '.']);
  const manifestFindings = fromValidateManifests(manifests.status, manifests.stderr);
  if (manifestFindings === null) {
    throw new GateError(
      `validate_manifests exited ${manifests.status} without its problem list:\n    ${tail(manifests.stderr || manifests.stdout)}`,
    );
  }

  const entries = skillEntries(root);
  const skills = entries.filter((entry) => entry.isDirectory()).map((entry) => entry.name);
  const skillFindings = entries.filter((entry) => entry.isSymbolicLink()).map((entry) => linkFinding(entry.name));
  let advisories = 0;
  let readFindings = null;
  for (const skill of skills) {
    const args = [`skills/${skill}`, '--project-root', '.', '--root', scripts.validator_root, '--outside-bmad'];
    const result = fromCheckSkill(skill, uv(root, scripts.check_skill, args));
    skillFindings.push(...result.findings);
    advisories += result.advisories;
    if (result.readFindings) readFindings = [...(readFindings ?? []), ...result.readFindings];
    // Each run checks the manifests again: what they hold is reported above, once.
    if (result.bmodValidation?.ok === false && manifestFindings.length === 0) {
      throw new GateError(
        `check_skill ${skill}: its manifest check failed where validate_manifests passed:\n    ${tail(String(result.bmodValidation.output))}`,
      );
    }
  }
  readFindings ??= [
    {
      tool: 'config_reads',
      skill: '',
      path: '',
      rule: 'config-reads-missing',
      text: 'check_skill found no module record under skills/ to check the config reads against',
    },
  ];
  return {
    findings: [...manifestFindings, ...skillFindings, ...readFindings],
    summary: [
      `validate_manifests: ${plural(manifestFindings.length, 'finding')}`,
      `check_skill: ${plural(skills.length, 'skill')}, ${plural(skillFindings.length, 'finding')}, ` +
        plural(advisories, 'advisory', 'advisories'),
      `config_reads: ${plural(readFindings.length, 'finding')}`,
    ],
  };
}

/** `count` and its noun, plural when count is not 1. */
function plural(count, one, many = `${one}s`) {
  return `${count} ${count === 1 ? one : many}`;
}

/** A finding as one line: where (a repository-wide one names its file in its text), which validator and rule, what. */
function describe(finding) {
  const where = finding.skill ? `skills/${finding.skill}${finding.path ? `/${finding.path}` : ''}` : '';
  const line = where && Number.isInteger(finding.line) ? `:${finding.line}` : '';
  const source = finding.tool && finding.tool !== finding.rule ? `${finding.tool} ${finding.rule}` : finding.rule;
  const fix = finding.fix ? ` (fix: ${finding.fix})` : '';
  return `${where ? `${where}${line} ` : ''}[${source}] ${finding.text}${fix}`;
}

/** The baseline entry that would hold a finding. */
function baselineEntry(finding) {
  return JSON.stringify(Object.fromEntries(KEY_FIELDS.map((field) => [field, finding[field]])));
}

/** A GitHub Actions error annotation, so the finding shows on the pull request's files. */
function annotation(finding, message) {
  const escape = (text) => text.replaceAll('%', '%25').replaceAll('\r', '%0D').replaceAll('\n', '%0A');
  if (!finding.skill) return `::error::${escape(message)}`;
  const file = `skills/${finding.skill}${finding.path ? `/${finding.path}` : ''}`;
  const property = escape(file).replaceAll(':', '%3A').replaceAll(',', '%2C');
  const line = Number.isInteger(finding.line) ? `,line=${finding.line}` : '';
  return `::error file=${property}${line}::${escape(message)}`;
}

/**
 * What the gate prints for a comparison: its report lines, and a GitHub
 * Actions annotation for each new finding (workflow commands are read from
 * stdout, so they are kept apart from the report, which goes to stderr on a
 * failure).
 */
function report({ added, stale, matched }, baselineRel) {
  const lines = [];
  const annotations = added.map((finding) => annotation(finding, `Toolsmith ${finding.rule}: ${finding.text}`));
  if (added.length > 0) {
    lines.push(`toolsmith-gate: ${plural(added.length, 'finding')} not in ${baselineRel}:`);
    for (const finding of added) lines.push(`  ${describe(finding)}`);
    lines.push(
      'Fix each one. The baseline holds only findings that must stay; an entry for one of these would read:',
      ...added.map((finding) => `  ${baselineEntry(finding)}`),
    );
  }
  if (stale.length > 0) {
    lines.push(
      `toolsmith-gate: ${plural(stale.length, 'baseline entry', 'baseline entries')} no validator reports any more; ` +
        `remove ${stale.length === 1 ? 'it' : 'them'} from ${baselineRel}:`,
      ...stale.map((entry) => `  ${baselineEntry(entry)}`),
    );
  }
  if (added.length === 0 && stale.length === 0) {
    lines.push(`toolsmith-gate: clean, ${plural(matched, 'finding')}, each held by ${baselineRel}`);
  }
  return { lines, annotations };
}

/**
 * A --root the gate can check holds a skills/ folder. Without one it is a
 * broken setup (exit 2), not a finding (exit 1).
 *
 * @throws {GateError} when root has no skills/ folder
 */
function checkRoot(root) {
  if (!fs.statSync(path.join(root, 'skills'), { throwIfNoEntry: false })?.isDirectory()) {
    throw new GateError(`no skills/ folder under ${root}: pass --root a checkout of this repository`);
  }
}

/**
 * The baseline's text.
 *
 * @throws {GateError} when the file is missing or cannot be read (a folder, no permission)
 */
function readBaseline(baselinePath) {
  try {
    return fs.readFileSync(baselinePath, 'utf8');
  } catch (error) {
    if (error.code === 'ENOENT') throw new GateError(`no baseline at ${baselinePath}`);
    throw new GateError(`cannot read the baseline at ${baselinePath}: ${error.message}`);
  }
}

function main(argv) {
  let root = REPO;
  let bmadRoot = null;
  let baselinePath = null;
  for (let index = 0; index < argv.length; index++) {
    const arg = argv[index];
    const value = argv[index + 1];
    if (arg === '--bmad-root' && value) bmadRoot = argv[++index];
    else if (arg === '--root' && value) root = path.resolve(argv[++index]);
    else if (arg === '--baseline' && value) baselinePath = path.resolve(argv[++index]);
    else {
      console.error(
        `toolsmith-gate: unknown argument ${arg}\n` +
          'Usage: node tools/toolsmith-gate.js [--bmad-root <dir>] [--root <dir>] [--baseline <file>]',
      );
      return 2;
    }
  }
  baselinePath ??= path.join(root, BASELINE);
  bmadRoot = path.resolve(bmadRoot ?? path.join(root, '.claude', 'skills'));
  const baselineRel = path.relative(root, baselinePath).split(path.sep).join('/');

  try {
    checkRoot(root);
    const { bmadVersion, entries } = parseBaseline(readBaseline(baselinePath));
    const scripts = resolveBmad(bmadRoot, bmadVersion);
    console.log(`toolsmith-gate: BMAD-METHOD ${bmadVersion} validators from ${bmadRoot}`);
    const { findings, summary } = collectFindings(root, scripts);
    for (const line of summary) console.log(`toolsmith-gate: ${line}`);
    const result = compareFindings(findings, entries);
    const { lines, annotations } = report(result, baselineRel);
    const failed = result.added.length > 0 || result.stale.length > 0;
    if (process.env.GITHUB_ACTIONS === 'true') for (const line of annotations) console.log(line);
    for (const line of lines) (failed ? console.error : console.log)(line);
    return failed ? 1 : 0;
  } catch (error) {
    if (!(error instanceof GateError)) throw error;
    console.error(`toolsmith-gate: ${error.message}`);
    return 2;
  }
}

if (require.main === module) process.exitCode = main(process.argv.slice(2));

module.exports = {
  GateError,
  collectFindings,
  compareFindings,
  findingKey,
  fromCheckSkill,
  fromConfigReads,
  fromSkillReport,
  fromValidateManifests,
  main,
  parseBaseline,
  recordVersion,
  report,
  resolveBmad,
};
