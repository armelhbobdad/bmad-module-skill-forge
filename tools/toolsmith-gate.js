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
 *       init_skill.py --check <skill> --any-name
 *       scan_paths.py <skill>
 *       scan_scripts.py <skill>
 *   - scan_config_reads.py skills              (config reads against the record's questions)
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
 *   git clone --depth 1 --branch v7.2.1 https://github.com/bmad-code-org/BMAD-METHOD ../BMAD-METHOD-v7.2.1
 *   node tools/toolsmith-gate.js --bmad-root ../BMAD-METHOD-v7.2.1
 *
 * scan_paths reads the retired skill names from the retired.toml files beside
 * the skill it scans and beside its own skill, so the CI checkout
 * (.github/workflows/quality.yaml, python job) holds every
 * skills/<module>/<skill>/retired.toml of the release as well as the scripts.
 *
 * Usage:
 *   node tools/toolsmith-gate.js [--bmad-root <dir>] [--root <dir>] [--baseline <file>]
 *
 * Exit codes: 0 every finding is in the baseline and every entry was found;
 * 1 a new finding or a stale entry, and nothing else; 2 the gate could not
 * run, so it found nothing: a usage error or a broken setup (a --root with
 * no skills/ folder, a baseline that is missing, cannot be read or does not
 * load, BMAD scripts missing or at another version, uv missing, or a
 * validator that did not run).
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
  init_skill: ['toolsmith', 'init_skill.py'],
  scan_paths: ['toolsmith', 'scan_paths.py'],
  scan_scripts: ['toolsmith', 'scan_scripts.py'],
  scan_config_reads: ['toolsmith', 'scan_config_reads.py'],
};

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
 * init_skill.py --check, scan_paths.py and scan_scripts.py print one JSON
 * object whose `findings` hold {path, line, rule, text, fix}, paths relative
 * to the skill.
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
 * scan_config_reads.py prints `unasked` (a member reads a key its record
 * does not declare) and `unread` (a declared key no member reads), paths
 * relative to the module folder. A finding's skill is the member, or for an
 * unread key the record folder, and its path is relative to that skill.
 */
function fromConfigReads(report) {
  if (!report || !Array.isArray(report.unasked) || !Array.isArray(report.unread) || !Array.isArray(report.records)) {
    throw new GateError('scan_config_reads: no records, unasked and unread lists in its JSON');
  }
  const findings = report.unasked.map((item) => {
    const prefix = `${item.skill}/`;
    const file = String(item.file);
    return {
      tool: 'scan_config_reads',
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
      tool: 'scan_config_reads',
      skill: record ? skill : '',
      path: record ? rest.join('/') : '',
      rule: 'unread',
      text: String(item.key),
      fix: 'read the key in a member (`resolve_config.py --key modules.<code>`), or drop it from the record',
    });
  }
  return findings;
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
  return paths;
}

/** Every folder under skills/, sorted: each is checked as a skill, so a folder with no SKILL.md is reported. */
function skillFolders(root) {
  return fs
    .readdirSync(path.join(root, 'skills'), { withFileTypes: true })
    .filter((entry) => entry.isDirectory() && !entry.name.startsWith('.') && entry.name !== '__pycache__')
    .map((entry) => entry.name)
    .sort((a, b) => (a < b ? -1 : a > b ? 1 : 0));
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
  const detail = (run.stderr || run.stdout || '').trim().split(/\r?\n/).slice(-5).join('\n    ');
  throw new GateError(`${tool} ${label} exited ${run.status} without a JSON report:\n    ${detail}`);
}

/** Every finding the validators report on `root`, and a count line per validator. */
function collectFindings(root, scripts) {
  const findings = [];
  const summary = [];
  const manifests = uvRun(root, scripts.validate_manifests, ['--project-root', '.']);
  const manifestFindings = fromValidateManifests(manifests.status, manifests.stderr);
  if (manifestFindings === null) {
    const detail = (manifests.stderr || manifests.stdout).trim().split(/\r?\n/).slice(-5).join('\n    ');
    throw new GateError(`validate_manifests exited ${manifests.status} without its problem list:\n    ${detail}`);
  }
  findings.push(...manifestFindings);
  summary.push(`validate_manifests: ${plural(manifestFindings.length, 'finding')}`);

  const skills = skillFolders(root);
  const perSkill = [
    ['init_skill', (dir) => ['--check', dir, '--any-name']],
    ['scan_paths', (dir) => [dir]],
    ['scan_scripts', (dir) => [dir]],
  ];
  for (const [tool, args] of perSkill) {
    let count = 0;
    for (const skill of skills) {
      const run = uvRun(root, scripts[tool], args(`skills/${skill}`));
      const found = fromSkillReport(tool, skill, jsonReport(tool, skill, run, [0, 1]));
      count += found.length;
      findings.push(...found);
    }
    summary.push(`${tool}: ${plural(skills.length, 'skill')}, ${plural(count, 'finding')}`);
  }

  const reads = uvRun(root, scripts.scan_config_reads, ['skills']);
  const readFindings = fromConfigReads(jsonReport('scan_config_reads', 'skills', reads, [0]));
  findings.push(...readFindings);
  summary.push(`scan_config_reads: ${plural(readFindings.length, 'finding')}`);
  return { findings, summary };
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
  compareFindings,
  findingKey,
  fromConfigReads,
  fromSkillReport,
  fromValidateManifests,
  main,
  parseBaseline,
  recordVersion,
  report,
  resolveBmad,
};
