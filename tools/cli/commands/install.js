/**
 * SKF Install Command
 * Prints the steps that install Skill Forge 13 and changes nothing: the
 * skills CLI installs it (npx skills add) and the bmad skill sets it up
 * (bmad setup skf). The steps are pinned to this package's version, add the
 * migrate step when a Skill Forge 12 install is found, and, in a BMAD v6
 * project, say to stay on Skill Forge 12 (even when Skill Forge 13 is
 * installed for the user, in the home folder). Once the skills CLI has
 * installed Skill Forge 13, they are the setup steps left, or, when it is set
 * up ([modules.skf] and the scripts bmad setup skf installs), the update steps.
 */

const chalk = require('chalk');
const { version: PACKAGE_VERSION } = require('../../../package.json');
const { bannerLines, brand } = require('../lib/banner');
const { readProjectState } = require('../lib/project-state');
const { commands, installSteps, stayOn12Lines, updateSteps } = require('../lib/steps');

/** The lines install prints for a project's state, after the banner. */
function installLines(state, version) {
  if (state.v6Only) return stayOn12Lines({ command: 'install', version, v6Install: state.v6Install });
  if (state.v13) {
    const record = state.records[0];
    const installed = record.version ? `Skill Forge ${record.version}` : 'Skill Forge 13 or later';
    const v12 = state.v12 || state.v12Leftovers;
    if (!state.setUp) {
      return [
        `${installed} is installed through the skills CLI (${record.path}), and not set up yet. The steps left:`,
        '',
        ...installSteps({ version, bmadFound: state.bmadSkill.length > 0, v12, installed: true }),
      ];
    }
    return [
      `${installed} is already installed through the skills CLI (${record.path}).`,
      'To update it:',
      ...updateSteps({ version, v12, installed: record.version }),
    ];
  }
  const lines = [`Skill Forge ${version} installs through the skills CLI and BMAD v7. Run these steps in the project folder:`];
  if (state.bmadSkill.length > 0) lines.push(chalk.dim(`The bmad skill is installed (${state.bmadSkill[0]}): no core-tools step.`));
  if (state.v12)
    lines.push(chalk.dim(`Skill Forge 12 is installed here (${state.v12Signals[0]}): one of the steps moves its files aside.`));
  lines.push('', ...installSteps({ version, bmadFound: state.bmadSkill.length > 0, v12: state.v12 }));
  return lines;
}

module.exports = {
  command: 'install',
  description: `Print the steps that install Skill Forge ${PACKAGE_VERSION} (skills CLI and bmad setup); changes nothing`,
  options: [],
  installLines,
  // Returns rather than exiting, so skf-cli.js prints the update notice after it.
  action: async () => {
    const state = await readProjectState(process.cwd());
    for (const line of bannerLines(PACKAGE_VERSION)) console.log(line);
    for (const line of installLines(state, PACKAGE_VERSION)) console.log(line);
    console.log('');
    console.log(
      chalk.dim(`  This command installed nothing. ${brand.amber(commands(PACKAGE_VERSION).helperStatus)} shows what the project holds.`),
    );
    console.log('');
  },
};
