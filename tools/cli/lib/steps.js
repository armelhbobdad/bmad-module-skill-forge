/**
 * SKF Steps - The commands install, update and uninstall print. Skill Forge
 * 13 is a BMAD v7 module: the skills CLI installs it and `bmad setup skf`
 * sets it up, so this package only says what to run. Every install command
 * is pinned: BMAD's core tools to the version SKF requires, Skill Forge to
 * this package's own version. So is every command of this package it prints:
 * npx can reuse a cached Skill Forge 12 copy, which has no migrate, and npm's
 * latest can still be a 12 release.
 */

const chalk = require('chalk');
const { version: PACKAGE_VERSION } = require('../../../package.json');
const { REPOSITORY, REQUIRED_BMAD } = require('./v13-defaults');

const brand = { amber: chalk.hex('#F59E0B'), gold: chalk.hex('#FBBF24') };

/** The pinned commands, by a package version: this package's own when none is given. */
function commands(version = PACKAGE_VERSION) {
  const core = REQUIRED_BMAD.source.replace(/^github:/, '');
  return {
    bmad: `npx skills add ${core}#v${REQUIRED_BMAD.version} --skill '*'`,
    skf: `npx skills add ${REPOSITORY}#v${version} --skill '*'`,
    skfThroughBmad: `npx bmad-method install -m ${REPOSITORY}/skills#v${version}`,
    setup: 'bmad setup skf',
    migrate: 'bmad migrate skf',
    migrateCli: `npx bmad-module-skill-forge@${version} migrate`,
    helperInstall: `npx bmad-module-skill-forge@${version} install`,
    helperStatus: `npx bmad-module-skill-forge@${version} status`,
    initForge: '/skf-init-forge',
    stayOn12Install: 'npx bmad-module-skill-forge@12 install',
    stayOn12Update: 'npx bmad-module-skill-forge@12 update',
    skillsUpdate: 'npx skills update',
    setupAll: 'bmad setup',
    skillsRemove: 'npx skills remove',
    removeModule: 'bmad remove module skf',
  };
}

/** A numbered step: its title, then each command indented under it. */
function step(number, title, lines = []) {
  return [`  ${number}. ${title}`, ...lines.map((line) => `       ${line}`)];
}

function cmd(text) {
  return brand.gold(text);
}

/**
 * The install steps. `bmadFound` drops the core-tools step; `v12` adds the
 * migrate step after setup.
 */
function installSteps({ version, bmadFound, v12 }) {
  const c = commands(version);
  const lines = [];
  let number = 1;
  if (!bmadFound) {
    lines.push(...step(number++, 'Install the bmad skill (BMAD v7 core tools):', [cmd(c.bmad)]));
  }
  lines.push(
    ...step(number++, `Install Skill Forge ${version}:`, [cmd(c.skf), chalk.dim('or, through the BMAD installer:'), cmd(c.skfThroughBmad)]),
    ...step(number++, `Set it up: ask your agent to run ${cmd(c.setup)} ${chalk.dim('(Claude Code: /bmad setup skf)')}`),
  );
  if (v12) {
    lines.push(
      ...step(number++, `Move the Skill Forge 12 files aside: ask your agent to run ${cmd(c.migrate)}`, [
        chalk.dim(`It runs ${c.migrateCli}, which moves them into a backup folder and restores your SKF 12 settings.`),
      ]),
    );
  }
  lines.push(...step(number, `Initialize the forge: ${cmd(c.initForge)} ${chalk.dim('(Ferris menu SF)')}`));
  return lines;
}

/** The lines telling a BMAD v6 project to stay on Skill Forge 12. */
function stayOn12Lines({ command }) {
  const c = commands('0');
  return [
    'This project uses BMAD v6 (_bmad/_config/manifest.yaml, and no BMAD v7 core tools).',
    'Skill Forge 13 is a BMAD v7 module. Stay on Skill Forge 12:',
    `    ${cmd(command === 'update' ? c.stayOn12Update : c.stayOn12Install)}`,
    chalk.dim('To move to Skill Forge 13, upgrade the project to BMAD v7 first, then run this command again.'),
  ];
}

/** The update steps for a Skill Forge 13 install. */
function updateSteps({ version, v12 }) {
  const c = commands(version);
  const lines = [
    ...step(1, 'Update the installed skills:', [cmd(c.skillsUpdate), chalk.dim(`or re-add them at this version: ${c.skf}`)]),
    ...step(2, `Apply the update: ask your agent to run ${cmd(c.setupAll)} ${chalk.dim('(Claude Code: /bmad setup)')}`),
  ];
  if (v12) {
    lines.push(
      ...step(3, `Move the Skill Forge 12 files aside: ask your agent to run ${cmd(c.migrate)}`, [chalk.dim(`It runs ${c.migrateCli}.`)]),
    );
  }
  return lines;
}

/** The removal steps for a Skill Forge 13 install. */
function removeSteps() {
  const c = commands('0');
  return [
    ...step(1, `Ask the bmad skill to remove module skf: tell your agent ${cmd(c.removeModule)}`, [
      chalk.dim('It lists what it removes before it does.'),
    ]),
    ...step(2, `Remove any skills left with the skills CLI: ${cmd(c.skillsRemove)} ${chalk.dim('(pick bmod-skf and the skf-* skills)')}`),
  ];
}

module.exports = { commands, installSteps, removeSteps, stayOn12Lines, updateSteps };
