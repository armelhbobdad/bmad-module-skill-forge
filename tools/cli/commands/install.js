const chalk = require('chalk');
const { IdeFolderInUseError, SkillsCliInstallError, assertNoSkillsCliInstall } = require('../lib/ide-skills');
const { Installer } = require('../lib/installer');
const { startToolCheck } = require('../lib/tool-check');
const { UI } = require('../lib/ui');

module.exports = {
  command: 'install',
  description: 'Install SKF skills into your project',
  options: [],
  // Returns rather than exiting, so skf-cli.js prints the update notice after
  // it; a failure sets process.exitCode.
  action: async () => {
    // The tool probes run while the user answers the prompts and the files copy.
    const printToolReport = startToolCheck();
    try {
      // Before the banner and the prompts: Skill Forge 13 or later, installed through the skills CLI, is updated there.
      await assertNoSkillsCliInstall(process.cwd());
      const ui = new UI();
      const config = await ui.promptInstall();

      if (config.cancelled) {
        console.log(chalk.yellow('\nInstallation cancelled.'));
        return;
      }

      const installer = new Installer();
      const result = await installer.install(config);

      if (result && result.success) {
        ui.displaySuccess(config.skfFolder, config.ides, config._action);
        await printToolReport();
      } else {
        console.error(chalk.red('\nInstallation failed.'));
        process.exitCode = 1;
      }
    } catch (error) {
      console.error(chalk.red('\nInstallation failed:'), error.message);
      // A shared/ folder SKF needs, or a newer SKF from the skills CLI, is a refusal, not a crash: its message says what to do.
      if (!(error instanceof IdeFolderInUseError || error instanceof SkillsCliInstallError)) console.error(chalk.dim(error.stack));
      process.exitCode = 1;
    } finally {
      // A cancelled or failed install prints no report: stop the probes still running.
      printToolReport.stop();
    }
  },
};
