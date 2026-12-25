/**
 * SKF Prompts - The options every clack prompt and closing line of this CLI
 * passes. Where clack finds no Unicode terminal (TERM=linux, an old Windows
 * console), it ends its guide line with an em dash, which SKF prints nowhere,
 * so there the prompts go without the guide line.
 */

/** `{ withGuide: false }` where clack draws the guide line's end as an em dash, else nothing to change. */
function guideOptions() {
  // Loaded on the first prompt: most runs ask nothing.
  const { S_BAR_END } = require('@clack/prompts');
  return S_BAR_END === '\u2014' ? { withGuide: false } : {};
}

module.exports = { guideOptions };
