/**
 * SKF Steps - The commands install, update and uninstall print. Skill Forge
 * 13 is a BMAD v7 module: the skills CLI installs it and `bmad setup skf`
 * sets it up, so this package only says what to run. Every skills CLI command
 * names the version in skills-cli.js, and every source in one is pinned:
 * BMAD's core tools to CORE_TOOLS_RELEASE (v13-defaults.js), which can be
 * newer than the version SKF requires, Skill Forge to this package's own
 * version. So is every command of this package it prints:
 * npx can reuse a cached Skill Forge 12 copy, which has no migrate, and npm's
 * latest can still be a 12 release. migrate is pinned to this package's
 * major (`@14` for a 14.x package), the one form every message gives,
 * skf-preflight.py's included: it finds the newest release of that major,
 * whose JSON keeps its keys across the major. `--skill "*"` is quoted with
 * double quotes, which bash, zsh, PowerShell and cmd.exe all pass on as `*`,
 * and so is a source, whose `#` zsh with EXTENDED_GLOB takes for a pattern.
 */

const chalk = require('chalk');
const { version: PACKAGE_VERSION } = require('../../../package.json');
const { SKILLS_CLI_NODE, skillsCli } = require('./skills-cli');
const { CORE_TOOLS_RELEASE, MODULE_CODE, REPOSITORY, REQUIRED_BMAD } = require('./v13-defaults');

const brand = { amber: chalk.hex('#F59E0B'), gold: chalk.hex('#FBBF24') };

/** The skills.sh pages that show the scanners' findings on the skills the steps install. */
const FINDINGS = {
  skf: `https://skills.sh/${REPOSITORY}`,
  bmad: `https://skills.sh/${REQUIRED_BMAD.source
    .replace(/^github:/, '')
    .split('/', 2)
    .join('/')}`,
};
/** Both pages, named, as a sentence about the findings gives them. */
const FINDINGS_PAGES = `${FINDINGS.skf} (Skill Forge) and ${FINDINGS.bmad} (BMAD's core tools)`;

/** The last Skill Forge 12 release: the tag a BMAD v6 custom source stays on. */
const LAST_V12_TAG = 'v12.0.1';
/**
 * The module codes the pin's --modules leaves out: core, which BMAD v6
 * always installs; skf, which the pinned source provides; and skill-forge,
 * the code BMAD v6 gave a Skill Forge 13 release candidate from an unpinned
 * source, which cannot run there, so the pin lets BMAD v6 remove it. (13.0.0
 * names its plugin skf, and BMAD v6 stops on its skills/module.yaml.)
 */
const NOT_LISTED = new Set(['core', MODULE_CODE, 'skill-forge']);

/**
 * What a migrate command pins: the major (`14` for 14.0.0 and 14.1.0-rc.1),
 * so npx finds the newest release of that line, as skf-preflight.py's remedy
 * says. A prerelease of a new major finds none until that major is released.
 */
function migratePin(version) {
  return /^v?(\d+)\.\d+\.\d+(?:[-+]\S*)?$/.exec(String(version).trim())?.[1] ?? version;
}

/** The pinned commands, by a package version: this package's own when none is given. */
function commands(version = PACKAGE_VERSION) {
  const core = REQUIRED_BMAD.source.replace(/^github:/, '');
  const migrateCli = `npx bmad-module-skill-forge@${migratePin(version)} migrate`;
  return {
    bmad: skillsCli(`add "${core}#v${CORE_TOOLS_RELEASE}" --skill "*"`),
    skf: skillsCli(`add "${REPOSITORY}#v${version}" --skill "*"`),
    setup: 'bmad setup skf',
    migrate: 'bmad migrate skf',
    // The one way every message says to run migrate by hand (docs/troubleshooting.md and skf-preflight.py give the same):
    // no bare migrate command is given, so none can drift from it.
    migrateByHand: `${migrateCli} --dry-run, then the same with --yes, from the project folder`,
    helperInstall: `npx bmad-module-skill-forge@${version} install`,
    helperUpdate: `npx bmad-module-skill-forge@${version} update`,
    helperPin: `npx bmad-module-skill-forge@${version} pin`,
    helperStatus: `npx bmad-module-skill-forge@${version} status`,
    initForge: '/skf-init-forge',
    stayOn12Install: 'npx bmad-module-skill-forge@12 install',
    stayOn12Update: 'npx bmad-module-skill-forge@12 update',
    stayOn12Uninstall: 'npx bmad-module-skill-forge@12 uninstall',
    skillsUpdate: skillsCli('update'),
    setupAll: 'bmad setup',
    // BMAD v7's own installer, as BMAD-METHOD 7.2.1 and 7.3.0 document the move from v6 (it asks which modules and agents).
    bmadV7Install: 'npx bmad-method@7 install',
    skillsRemove: skillsCli('remove'),
    removeModule: 'bmad remove module skf',
  };
}

/**
 * The command that adds Skill Forge again at `version` where it is installed:
 * -p for the project (scope `project`), -g for the home folder (`global`).
 * With neither, the skills CLI asks for the scope and proposes the last one
 * chosen, whatever skill that was for, so an Enter could put a second copy in
 * the other place. No scope (null) leaves it that question.
 */
function addAgainCommand(version, scope) {
  return `${commands(version).skf}${{ project: ' -p', global: ' -g' }[scope] ?? ''}`;
}

/** A numbered step: its title, then each command indented under it. */
function step(number, title, lines = []) {
  return [`  ${number}. ${title}`, ...lines.map((line) => `       ${line}`)];
}

function cmd(text) {
  return brand.gold(text);
}

/**
 * What to know before running a skills CLI command that installs, in the
 * docs' words (Getting Started, "What the skills CLI asks"): who runs it and
 * where (skills 1.13.1 takes a shell for an agent's by the variables it
 * carries, whoever types in it), the findings to read before answering (it
 * shows them in a table when it adds skills, and one flagged skill at a time
 * when it updates them), and where they are when it shows none. It names no
 * flag that skips the review.
 */
function reviewNote() {
  return [
    '',
    'Before you answer the skills CLI:',
    ...[
      'Run its commands yourself, in your own terminal. Use a terminal that no coding agent opened, or the skills CLI asks no security question: it then stops only when it could fetch a critical rating, and installs otherwise.',
      'When it could fetch findings from third-party scanners, it shows them before it installs: add in a "Security Risk Assessments" table, update for each skill a scanner flagged. Read them before you answer.',
      `With no findings shown, read the skills' pages on skills.sh yourself: ${FINDINGS_PAGES}.`,
    ].map((line) => chalk.dim(`  - ${line}`)),
  ];
}

/** One line when `node`, the version this helper runs on, is older than the skills CLI needs; else none. */
function nodeNote(node = process.versions.node) {
  return compareReleases(node, SKILLS_CLI_NODE) === -1
    ? [`The skills CLI needs Node.js ${SKILLS_CLI_NODE} or later, and this is Node.js ${node}: update Node.js before you run its commands.`]
    : [];
}

/**
 * The install steps. `bmadFound` drops the core-tools step; `installed`
 * (Skill Forge 13 is in a skills folder already) drops the Skill Forge step;
 * `v12` adds the migrate step after setup, and to setup the advice to accept
 * its defaults, which the migration then replaces with the SKF 12 answers.
 * The notes on the skills CLI follow when one of the steps runs it.
 */
function installSteps({ version, bmadFound, v12, installed = false }) {
  const c = commands(version);
  const lines = [];
  let number = 1;
  if (!bmadFound) {
    lines.push(...step(number++, 'Install the bmad skill (BMAD v7 core tools):', [cmd(c.bmad)]));
  }
  if (!installed) {
    lines.push(...step(number++, `Install Skill Forge ${version}:`, [cmd(c.skf)]));
  }
  lines.push(
    ...step(
      number++,
      `Set it up: ask your agent to run ${cmd(c.setup)} ${chalk.dim('(Claude Code: /bmad setup skf)')}`,
      v12 ? [chalk.dim('Accept the defaults it proposes: the migrate step puts back each Skill Forge 12 answer you had changed.')] : [],
    ),
  );
  if (v12) {
    lines.push(
      ...step(number++, `Move the Skill Forge 12 files aside: ask your agent to run ${cmd(c.migrate)}`, [
        chalk.dim('It moves them into a backup folder and restores your SKF 12 settings.'),
        chalk.dim(`Without an agent, run ${c.migrateByHand}.`),
      ]),
    );
  }
  lines.push(...step(number, `Initialize the forge: ${cmd(c.initForge)} ${chalk.dim('(Ferris menu SF)')}`));
  if (!bmadFound || !installed) lines.push(...reviewNote(), ...nodeNote());
  return lines;
}

/** The steps that move a BMAD v6 project to BMAD v7, as BMAD-METHOD 7.2.1 and 7.3.0 document them. */
function v6UpgradeSteps() {
  const c = commands('0');
  return [
    ...step(1, 'Back up _bmad/ and _bmad-output/, or commit them.'),
    ...step(2, `Install BMAD v7: ${cmd(c.bmadV7Install)}`, [
      chalk.dim(`Run it in your own terminal. Do not count on it for a security review: read ${FINDINGS.bmad} yourself.`),
    ]),
    ...step(3, `Ask your agent to run ${cmd(c.setupAll)} ${chalk.dim('(Claude Code: /bmad setup)')}: it cleans up what BMAD v6 left.`),
  ];
}

/**
 * The pin command's sources and lists, from what the project's BMAD v6
 * manifest records (`v6Install`, project-state.js). --custom-source: Skill
 * Forge at the last 12 tag; then the git source of each other custom module
 * BMAD v6's cache on this machine holds no clone of, at the ref the manifest
 * records it pinned to, if any, since BMAD v6 (6.12.4) otherwise keeps that
 * module's files but drops its settings and its source record (a module
 * whose clone is there stays out, so one pinned there stays pinned); then
 * the folder of each other custom module installed from a local folder that
 * is still there, since BMAD v6 finds such a module's files only when its
 * folder is given again, and with --modules alone fails partway through. A
 * module whose folder is not there (`missingFolders`) gets a note instead
 * (v6PinNotes): named or not, a missing folder gives BMAD v6 no files, so
 * it keeps the module's files but drops its settings and its source record.
 * --modules: every module it records but core, skf and skill-forge
 * (NOT_LISTED), since BMAD v6 removes an installed module --modules leaves
 * out; or core alone when it records no other, since with -y and no
 * --modules BMAD v6 adds bmm. --tools: its IDEs, or a placeholder the user
 * fills in when it records none.
 */
function v6PinLists(v6Install) {
  const others = [...new Set((v6Install?.modules ?? []).filter((code) => !NOT_LISTED.has(code)))];
  const ides = [...new Set(v6Install?.ides ?? [])];
  const gitSources = (v6Install?.gitSources ?? [])
    .filter(({ name, cloned }) => !NOT_LISTED.has(name) && !cloned)
    .map((entry) => ({ ...entry, source: entry.ref ? `${entry.repoUrl}@${entry.ref}` : entry.repoUrl }));
  const folders = [
    ...new Set((v6Install?.localSources ?? []).filter(({ name }) => !NOT_LISTED.has(name)).map(({ path: folder }) => folder)),
  ];
  const missingFolders = (v6Install?.missingLocalSources ?? []).filter(({ name }) => !NOT_LISTED.has(name));
  const sources = [
    ...new Set([`https://github.com/${REPOSITORY}@${LAST_V12_TAG}`, ...gitSources.map(({ source }) => source), ...folders]),
  ].join(',');
  return {
    others,
    ides,
    gitSources,
    folders,
    missingFolders,
    // Double quotes, which bash, zsh, PowerShell and cmd.exe all take, around a folder with a space or a backslash.
    sources: /^[\w@%+=:,./~-]+$/.test(sources) ? sources : `"${sources}"`,
    modules: others.length > 0 ? others.join(',') : 'core',
    tools: ides.length > 0 ? ides.join(',') : '<tools>',
  };
}

/**
 * The command that keeps a BMAD v6 project's Skill Forge custom module on
 * Skill Forge 12, by pinning its source to the last 12 tag (BMAD v6 takes the
 * tag as an @ suffix), as checked against bmad-method 6.12.4. -y makes BMAD
 * v6 apply the source: without it, an existing install defaults to Quick
 * Update, which skips --custom-source. Keep both lists (v6PinLists): with -y
 * alone, BMAD v6 selects only its own modules, so it adds bmm to a project
 * without it and removes any other custom module whose source it still has.
 * skills/module.yaml, where BMAD v6 stops on Skill Forge 13, sends every
 * project here (`npx bmad-module-skill-forge@13 update`) for that reason.
 */
function v6PinCommand(v6Install) {
  const { sources, modules, tools } = v6PinLists(v6Install);
  return `npx bmad-method@6 install --custom-source ${sources} --modules ${modules} --tools ${tools} -y`;
}

/** What the pin command's sources, lists and -y do, where BMAD v6 keeps the pin, and what a later BMAD v6 run must keep. */
function v6PinNotes(v6Install) {
  const { others, ides, gitSources, folders, missingFolders } = v6PinLists(v6Install);
  return [
    ...gitSources.map(({ name, ref, source }) =>
      [
        `--custom-source also names the git source of ${name}${ref ? ' at the ref _bmad/_config/manifest.yaml records' : ''}, ${source}:`,
        `this machine has no clone of it in BMAD v6's cache (~/.bmad/cache/custom-modules/), and without it BMAD v6 keeps ${name}'s files but drops its [modules.${name}] settings and its source record.`,
        ...(ref
          ? []
          : [
              `_bmad/_config/manifest.yaml records no tag for it, but BMAD v6 (6.12.4) records none even for a source pinned to one: if you pinned ${name} to a tag, add @<tag> to that source.`,
            ]),
      ].join(' '),
    ),
    ...(folders.length > 0
      ? [
          '--custom-source also names the folder of each custom module _bmad/_config/manifest.yaml records as installed from a local folder: without it, BMAD v6 cannot reinstall that module and fails partway through.',
        ]
      : []),
    ...missingFolders.map(({ name, path: folder }) =>
      [
        `_bmad/_config/manifest.yaml records ${name} as installed from the folder ${folder}, which is not on this machine.`,
        `Before you run the command, put that folder back and run this helper again, which then adds it to --custom-source, or add the folder where ${name} is now to --custom-source, comma-separated:`,
        `otherwise BMAD v6 keeps ${name}'s files but drops its [modules.${name}] settings and its source record.`,
      ].join(' '),
    ),
    others.length > 0
      ? '--modules names every other module _bmad/_config/manifest.yaml records, since BMAD v6 removes an installed module it leaves out.'
      : '--modules is core alone, since _bmad/_config/manifest.yaml records no other module but skf: without --modules, BMAD v6 would add bmm.',
    ides.length > 0
      ? '--tools names the IDEs it records.'
      : 'Put in --tools the IDEs the project uses, comma-separated, such as claude-code: _bmad/_config/manifest.yaml records none.',
    '-y makes BMAD v6 apply the source: without it, BMAD v6 defaults to Quick Update, which skips --custom-source.',
    'BMAD v6 keeps the pin in its cache on this machine (~/.bmad/cache/custom-modules/): run the command once on each machine.',
    // BMAD v6 removes an installed module a run does not select, a custom module included (#1310): the docs' words
    // (test/test-skf-user-docs.py's V6_KEEP_SKF), without their backticks.
    `Keep Skill Forge selected in every later BMAD v6 run in that project: pass its @${LAST_V12_TAG} source again, or put ${MODULE_CODE} in --modules. A run that leaves it out, such as -y with another module's --custom-source and no --modules, deletes _bmad/skf/, pinned to Skill Forge 12 or not.`,
  ];
}

/**
 * The BMAD v6 advice as one paragraph, for migrate's refusal. `v6Install`:
 * what the project's BMAD v6 manifest records, so a Skill Forge custom module
 * is told to pin its source.
 */
function v6UpgradeText(version = PACKAGE_VERSION, v6Install = null) {
  const c = commands(version);
  const stay = v6Install?.customSkf
    ? `Stay on Skill Forge 12 by pinning its BMAD v6 custom source to ${LAST_V12_TAG}: "${v6PinCommand(v6Install)}" (${v6PinNotes(v6Install).join(' ')})`
    : `Stay on Skill Forge 12 ("${c.stayOn12Update}")`;
  return (
    'This project uses BMAD v6 (_bmad/_config/manifest.yaml, and no BMAD v7 core tools), and Skill Forge 13 or later is a BMAD v7 module, ' +
    `so it cannot be set up here. ${stay}, or move the project to BMAD v7 first: ` +
    `back up _bmad/ and _bmad-output/ (or commit them), run "${c.bmadV7Install}", then ask your agent to run "${c.setupAll}", ` +
    `which cleans up what BMAD v6 left. Then "${c.helperInstall}" prints the Skill Forge steps from there.`
  );
}

/**
 * The lines telling a BMAD v6 project to stay on Skill Forge 12, or how to
 * move it to BMAD v7. When Skill Forge is a custom module of BMAD v6's
 * installer (`v6Install.customSkf`), staying on 12 means pinning that source:
 * the Skill Forge 12 package does not, and from an unpinned source BMAD v6
 * installs Skill Forge 13.
 */
function stayOn12Lines({ command, version = PACKAGE_VERSION, v6Install = null }) {
  const c = commands('0');
  const stay = v6Install?.customSkf
    ? [
        `Skill Forge 13 or later is a BMAD v7 module. Skill Forge 12 is a custom module of BMAD v6's installer here: stay on it by pinning that source to ${LAST_V12_TAG}:`,
        `    ${cmd(v6PinCommand(v6Install))}`,
        ...v6PinNotes(v6Install).map((note) => chalk.dim(`    ${note}`)),
      ]
    : [
        'Skill Forge 13 or later is a BMAD v7 module. Stay on Skill Forge 12:',
        `    ${cmd(command === 'update' ? c.stayOn12Update : c.stayOn12Install)}`,
      ];
  return [
    'This project uses BMAD v6 (_bmad/_config/manifest.yaml, and no BMAD v7 core tools).',
    ...stay,
    '',
    'To move to Skill Forge 13 or later, upgrade the project to BMAD v7 first:',
    ...v6UpgradeSteps(),
    chalk.dim(
      `Then run ${commands(version).helperInstall} again: it prints the Skill Forge steps from there (the bmad skill is in place by then).`,
    ),
  ];
}

/**
 * -1, 0 or 1 as the release `a` is older than, the same as or newer than `b`,
 * by semver precedence (a prerelease comes before its release, 13.0.0-rc.2
 * after 13.0.0-rc.1); null when either is no x.y.z version.
 */
function compareReleases(a, b) {
  const parse = (text) => {
    const match = /^v?(\d+)\.(\d+)\.(\d+)(?:-([\dA-Za-z.-]+))?(?:\+\S*)?$/.exec(String(text ?? '').trim());
    return match ? { core: match.slice(1, 4).map(Number), pre: match[4] ? match[4].split('.') : [] } : null;
  };
  const [x, y] = [parse(a), parse(b)];
  if (!x || !y) return null;
  for (let index = 0; index < 3; index++) {
    if (x.core[index] !== y.core[index]) return x.core[index] < y.core[index] ? -1 : 1;
  }
  if (x.pre.length === 0 || y.pre.length === 0) return Math.sign(y.pre.length - x.pre.length);
  for (let index = 0; index < Math.max(x.pre.length, y.pre.length); index++) {
    const [left, right] = [x.pre[index], y.pre[index]];
    if (left === undefined) return -1;
    if (right === undefined) return 1;
    if (left === right) continue;
    const [leftNumber, rightNumber] = [/^\d+$/.test(left), /^\d+$/.test(right)];
    if (leftNumber && rightNumber) return Math.sign(Number(left) - Number(right));
    if (leftNumber !== rightNumber) return leftNumber ? -1 : 1;
    return left < right ? -1 : 1;
  }
  return 0;
}

/**
 * The npm tag a newer helper for `installed` is published under: a release
 * candidate's (alpha, beta, rc) for a prerelease, else latest.
 */
function helperTag(installed) {
  return /^\d+\.\d+\.\d+-(alpha|beta|rc)\b/.exec(String(installed))?.[1] ?? 'latest';
}

/**
 * The update steps for a Skill Forge 13 install. Re-adding at this version
 * comes first: the skills CLI keeps an install pinned to a tag, as the
 * printed install command is, on that tag. Then bmad setup applies it. When
 * the installed record's version (`installed`) is this package's or newer,
 * re-adding at this version updates nothing or goes back (npx can serve an
 * older cached copy of this package), so the steps leave it out. bmad setup
 * still comes first, since the re-add at a tag that put that version there
 * needs it, the migrate step's command pins the installed version's major
 * (a newer major than this helper's included), and a last line names a newer
 * helper's update for a later release. The re-add names the scope of the
 * install (`scope`, addAgainCommand). The notes on the skills CLI follow.
 */
function updateSteps({ version, v12, installed = null, scope = null }) {
  const c = commands(version);
  const order = installed ? compareReleases(installed, version) : null;
  const atOrPast = order !== null && order >= 0;
  const lines = [];
  let number = 1;
  if (atOrPast) {
    lines.push(
      ...step(
        number++,
        `Apply Skill Forge ${installed}: ask your agent to run ${cmd(c.setupAll)} ${chalk.dim('(Claude Code: /bmad setup)')}`,
        [
          chalk.dim(
            "Needed after adding Skill Forge again at a tag: it installs that version's scripts and offers any migration it brings.",
          ),
          chalk.dim(`Installed from the default branch, not a tag? Run ${c.skillsUpdate} first.`),
        ],
      ),
    );
  } else {
    lines.push(
      ...step(number++, `Add Skill Forge again at this version: ${cmd(addAgainCommand(version, scope))}`, [
        chalk.dim(`Installed from the default branch, not a tag? ${c.skillsUpdate} updates it.`),
      ]),
      ...step(number++, `Apply the update: ask your agent to run ${cmd(c.setupAll)} ${chalk.dim('(Claude Code: /bmad setup)')}`),
    );
  }
  if (v12) {
    lines.push(
      ...step(number++, `Move the Skill Forge 12 files aside: ask your agent to run ${cmd(c.migrate)}`, [
        chalk.dim(`Without an agent, run ${(atOrPast ? commands(installed) : c).migrateByHand}.`),
      ]),
    );
  }
  if (atOrPast) {
    lines.push(
      chalk.dim(
        order > 0
          ? `Skill Forge ${installed} is newer than this helper (${version}), so there is no step adding it again: at ${version} that would put an older one back.`
          : `Skill Forge ${installed} is this helper's own version, so there is no step adding it again: this helper has no newer one.`,
      ),
      `${chalk.dim("For a later release, run a newer helper's update: ")}${cmd(`npx bmad-module-skill-forge@${helperTag(installed)} update`)}`,
    );
  }
  return [...lines, ...reviewNote(), ...nodeNote()];
}

/** The removal steps for a Skill Forge 13 install. */
function removeSteps() {
  const c = commands('0');
  return [
    ...step(1, `Ask the bmad skill to remove module skf: tell your agent ${cmd(c.removeModule)}`, [
      chalk.dim('It lists what it removes before it does.'),
    ]),
    ...step(2, `Remove any skills left with the skills CLI: ${cmd(c.skillsRemove)} ${chalk.dim('(pick bmod-skf and the skf-* skills)')}`),
    ...nodeNote(),
  ];
}

module.exports = {
  FINDINGS_PAGES,
  addAgainCommand,
  commands,
  compareReleases,
  installSteps,
  nodeNote,
  removeSteps,
  reviewNote,
  stayOn12Lines,
  updateSteps,
  v6PinCommand,
  v6UpgradeSteps,
  v6UpgradeText,
};
