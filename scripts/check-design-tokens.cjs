const { execFileSync } = require('node:child_process');
const fs = require('node:fs');
const postcss = require('postcss');

const base = process.argv[2] || 'HEAD';
const git = args => execFileSync('git', args, { encoding: 'utf8' });
git(['rev-parse', '--verify', base + '^{commit}']);
const files = new Set([
  ...git(['diff', '--name-only', '--no-renames', '-z', base]).split('\0'),
  ...git(['ls-files', '--others', '--exclude-standard', '-z']).split('\0'),
]);
const tokenFile = 'static/design-tokens.css';
const tokens = new Set();
postcss.parse(fs.readFileSync(tokenFile, 'utf8')).walkDecls(/^--ui-/, declaration => {
  tokens.add(declaration.prop);
});
const geometry = /^(?:margin|padding|gap|row-gap|column-gap|border-radius|border-(?:top|bottom|start|end)-.*-radius|font|font-size|line-height|(?:min-|max-)?(?:width|height|inline-size|block-size)|flex-basis)(?:-|$)/i;
const fixed = /(?:^|[^\w.-])-?(?:\d*\.\d+|\d+)(?:px|r?em|ch|ex|pt|cm|mm|in|lh|rlh)\b/i;

function issues(source, file) {
  const css = file.endsWith('.css') ? [source] : [
    ...[...source.matchAll(/<style\b[^>]*>([\s\S]*?)<\/style>/gi)].map(match => match[1]),
    ...[...source.matchAll(/\sstyle\s*=\s*(["'])([\s\S]*?)\1/gi)].map(match => 'inline {' + match[2] + '}'),
  ];
  const result = [];
  for (const part of css) {
    const plain = part.replace(/\{#[\s\S]*?#\}|\{%[\s\S]*?%\}/g, '').replace(/\{\{[\s\S]*?\}\}/g, 'templated');
    // Dynamic templates can contain branches inside CSS declarations. Recover
    // declarations from those blocks without weakening parsing for .css files.
    let tree;
    try {
      tree = postcss.parse(plain);
    } catch (error) {
      if (file.endsWith('.css')) throw error;
      const declarations = [...plain.matchAll(/(?:^|[;{}])\s*([\w-]+\s*:[^;{}]+)(?=[;}]|$)/gm)];
      tree = postcss.parse('inline {' + declarations.map(match => match[1]).join(';') + '}');
    }
    tree.walkDecls(declaration => {
      const { prop, value } = declaration;
      const unknown = [...value.matchAll(/var\(\s*(--ui-[\w-]+)/g)].some(match => !tokens.has(match[1]));
      const raw = geometry.test(prop) && (fixed.test(value) ||
        (/^line-height$/i.test(prop) && /^\s*(?:[1-9]\d*(?:\.\d+)?|0?\.\d+)\s*$/.test(value)));
      const localToken = /^--ui-/i.test(prop) || (prop.startsWith('--') &&
        /(?:space|gap|padding|margin|radius|font-size|line-height|height|width|size)/i.test(prop) && fixed.test(value));
      if (raw || unknown || localToken) {
        result.push([(declaration.parent.selector || '').replace(/\s+/g, ' '), prop, value.trim(), declaration.important].join(' | '));
      }
    });
  }
  return result;
}

let failed = false;
for (const file of files) {
  if (!/^(?:static\/(?!vendor\/).+\.css|templates\/.+\.html)$/.test(file) ||
      file === tokenFile || !fs.existsSync(file)) continue;
  let previous = '';
  const exists = git(['ls-tree', '--name-only', base, '--', file]).trim();
  if (exists) previous = git(['show', base + ':' + file]);
  const historical = new Map();
  for (const issue of issues(previous, file)) historical.set(issue, (historical.get(issue) || 0) + 1);
  for (const issue of issues(fs.readFileSync(file, 'utf8'), file)) {
    if (historical.get(issue)) {
      historical.set(issue, historical.get(issue) - 1);
    } else {
      failed = true;
      console.error(file + ': use a shared design token for ' + issue);
    }
  }
}
if (failed) process.exitCode = 1;
else console.log('Design token check passed.');
