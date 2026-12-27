const { program } = require('commander');
const installCommand = require('./commands/install');
const migrateCommand = require('./commands/migrate');
const pinCommand = require('./commands/pin');
const statusCommand = require('./commands/status');
const uninstallCommand = require('./commands/uninstall');
const updateCommand = require('./commands/update');
const { startVersionCheck } = require('./lib/version-check');

// Fix for stdin issues when running through npm on Windows
if (process.stdin.isTTY) {
  try {
    process.stdin.resume();
    process.stdin.setEncoding('utf8');
    if (process.platform === 'win32') {
      process.stdin.on('error', () => {});
    }
  } catch {
    // Silently ignore - some environments may not support these operations
  }
}

const packageJson = require('../../package.json');

// Start async version check (non-blocking)
const printUpdateNotice = startVersionCheck(packageJson.version);

program
  // The command people type: without a name, commander's help takes this file's.
  .name('bmad-module-skill-forge')
  .version(packageJson.version)
  .description(
    'Skill Forge helper CLI. Skill Forge 13 or later installs through the skills CLI and bmad setup: install and update print the steps, pin moves a tag-pinned install to the newest release of its major, migrate converts a Skill Forge 12 install, status reports.',
  );

for (const command of [installCommand, updateCommand, pinCommand, migrateCommand, statusCommand, uninstallCommand]) {
  const cmd = program.command(command.command).description(command.description);
  for (const option of command.options || []) {
    cmd.option(...option);
  }
  // Wrap action to print update notice after command completes. The actions
  // return (setting process.exitCode on a failure) rather than exit, so the
  // notice follows them; the exit ends the stdin that the fix above resumed.
  const originalAction = command.action;
  cmd.action(async (...args) => {
    await originalAction(...args);
    await printUpdateNotice();
    process.exit(process.exitCode ?? 0);
  });
}

program.parse(process.argv);

if (process.argv.slice(2).length === 0) {
  program.outputHelp();
}
