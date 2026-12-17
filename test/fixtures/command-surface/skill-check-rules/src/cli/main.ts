// An excerpt of skill-check 1.2.0's src/cli/main.ts (MIT, Copyright (c) 2026 David Dias): the commander program
// and the commands it declares, with each action cut to one call. Lines differ from the original's.
import { Command } from 'commander';

export async function runCli(argv: string[]): Promise<number> {
  const program = new Command();
  program
    .name('skill-check')
    .description('Linter for agent skill files')
    .showHelpAfterError(true)
    .exitOverride();

  addAgentScanOptions(
    addSharedOptions(
      program
        .command('check [target]')
        .description('Run validation checks')
        .option('--fix', 'Apply safe automatic fixes for supported validation findings'),
    ),
  ).action(async (target) => runCheck(target));

  program
    .command('split-body [target]')
    .description('Preview or write a body split into references/')
    .action(async (target) => runSplitBody(target));

  addSharedOptions(
    program
      .command('report [target]')
      .description('Write a report without failing the build'),
  ).action(async (target) => runReport(target));

  addAgentScanOptions(
    program
      .command('security-scan [target]')
      .description('Run the agent-scan security check'),
  ).action(async (target) => runSecurityScan(target));

  program
    .command('rules [ruleId]')
    .description('List the rules, or show one')
    .action((ruleId) => printRules(ruleId));

  program
    .command('new <name>')
    .description('Scaffold a new skill')
    .action((name) => scaffold(name));

  program
    .command('diff <pathA> <pathB>')
    .description('Compare two reports')
    .action((a, b) => diffReports(a, b));

  addSharedOptions(
    program
      .command('watch [target]')
      .description('Re-run checks on change'),
  ).action(async (target) => watch(target));

  program
    .command('init [target]')
    .description('Write a starter config')
    .action((target) => initConfig(target));

  await program.parseAsync(argv, { from: 'user' });
  return 0;
}
