/**
 * SKF Update Command
 * Prints the steps that update Skill Forge and changes nothing. Skill Forge
 * 13 updates through the skills CLI (adding it again at the newer tag) and
 * bmad setup; one not set up yet gets the steps left, as install prints
 * them. A Skill Forge 12 install moves to 13 with the install steps and
 * migrate, or, in a BMAD v6 project, updates with the Skill Forge 12 package.
 * When _bmad/skf/ or its scripts/ cannot be read, it prints what to fix first
 * in place of any step, as install does.
 */

const chalk = require('chalk');
const { installLines, unreadableLines } = require('./install');
const { readProjectState } = require('../lib/project-state');
const { commands, installSteps, stayOn12Lines, updateSteps } = require('../lib/steps');

/**
 * The lines update prints for a project's state. In a BMAD v6 project, pin
 * prints them too, with its own command as the one to run again (`again`)
 * once _bmad/skf/ can be read.
 */
function updateLines(state, version, again = commands(version).helperUpdate) {
  if (state.moduleUnreadable) return unreadableLines(state, again);
  // Before the rest: a BMAD v6 project stays on 12, even when Skill Forge 13 is installed for the user, in the home folder.
  if (state.v6Only) return stayOn12Lines({ command: state.v12 ? 'update' : 'install', version, v6Install: state.v6Install });
  // Installed by the skills CLI and not set up yet: bmad setup skf comes before any update, and migrate refuses until then.
  if (state.v13 && !state.setUp) return installLines(state, version);
  if (state.v13) {
    const record = state.records[0];
    const installed = record.version ? `Skill Forge ${record.version}` : 'Skill Forge 13 or later';
    return [
      `${installed} is installed through the skills CLI (${record.path}). Update it there:`,
      ...updateSteps({ version, v12: state.v12 || state.v12Leftovers, installed: record.version, scope: state.installScope }),
    ];
  }
  if (state.v12) {
    return [
      `Skill Forge 12 is installed here (${state.v12Signals[0]}). Skill Forge ${version} replaces it through the skills CLI and BMAD v7:`,
      '',
      ...installSteps({ version, bmadFound: state.bmadSkill.length > 0, v12: true }),
    ];
  }
  return [
    'Skill Forge is not installed in this directory. To install it:',
    '',
    ...installSteps({ version, bmadFound: state.bmadSkill.length > 0, v12: false }),
  ];
}

module.exports = {
  command: 'update',
  description: 'Print the steps that update Skill Forge (skills CLI and bmad setup, or migrate from 12); changes nothing',
  options: [],
  updateLines,
  // Returns rather than exiting, so skf-cli.js prints the update notice after it.
  action: async () => {
    const version = require('../../../package.json').version;
    const state = await readProjectState(process.cwd());
    console.log('');
    console.log(chalk.hex('#F59E0B').bold('  Skill Forge: Update'));
    console.log('');
    for (const line of updateLines(state, version)) console.log(line);
    console.log('');
    console.log(chalk.dim('  This command changed nothing.'));
    console.log('');
  },
};
