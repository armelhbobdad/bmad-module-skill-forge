/**
 * SKF Banner - The Skill Forge logo and links install prints first.
 *
 * Brand palette (from skf-logo.svg):
 *   amber  #F59E0B  primary (anvil top)
 *   gold   #FBBF24  accent, highlights (anvil horn)
 *   dark   #D97706  frame, deep emphasis (anvil body)
 *   spark  #FCD34D  sparks, icons
 */

const chalk = require('chalk');
const figlet = require('figlet');

const brand = {
  amber: chalk.hex('#F59E0B'),
  gold: chalk.hex('#FBBF24'),
  dark: chalk.hex('#D97706'),
  spark: chalk.hex('#FCD34D'),
};

/** The banner's lines for `version`. */
function bannerLines(version) {
  let logoLines;
  try {
    logoLines = figlet.textSync('SKF', { font: 'ANSI Shadow' }).trimEnd().split('\n');
  } catch {
    logoLines = ['  S K F'];
  }

  const w = 72;
  const frame = brand.dark;
  const row = (content) => {
    // eslint-disable-next-line no-control-regex -- stripping ANSI escape codes for visual width calculation
    const stripped = content.replaceAll(/\u001B\[\d+(?:;\d+)*m/g, '');
    const pad = Math.max(0, w - stripped.length - 2);
    return frame('  ║ ') + content + ' '.repeat(pad) + frame(' ║');
  };
  const indent = '  ';
  const resource = (label, url) => '  ' + chalk.dim(label.padEnd(10)) + brand.amber(url);
  return [
    '',
    frame('  ╔' + '═'.repeat(w) + '╗'),
    row(''),
    ...logoLines.map((line) => row(indent + brand.amber.bold(line.replace(/\s+$/, '')))),
    row(''),
    frame('  ╟' + '─'.repeat(w) + '╢'),
    row(indent + chalk.white.bold('Skill Forge') + '  ' + brand.spark('⚒') + '  ' + chalk.dim('Agent Skill Compiler')),
    row(indent + chalk.dim('Turn code and docs into instructions AI agents can actually follow.')),
    row(indent + chalk.dim(`v${version}  ·  MIT License  ·  Open Source`)),
    frame('  ╚' + '═'.repeat(w) + '╝'),
    '',
    resource('Docs', 'https://armelhbobdad.github.io/bmad-module-skill-forge'),
    resource('GitHub', 'https://github.com/armelhbobdad/bmad-module-skill-forge'),
    resource('Discord', 'https://discord.gg/gk8jAdXWmj'),
    '',
  ];
}

module.exports = { bannerLines, brand };
