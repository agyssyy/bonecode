#!/usr/bin/env node
'use strict';
const { execSync } = require('child_process');
const fs = require('fs');
const path = require('path');

const TOOLS = {
  bash: {
    description: 'Run a shell command in the workspace.',
    parameters: { type: 'object', properties: { command: { type: 'string' } }, required: ['command'] },
    run: (a) => execSync(a.command, { encoding: 'utf8', timeout: 60000, maxBuffer: 8 << 20 }),
  },
  read_file: {
    description: 'Read a text file.',
    parameters: { type: 'object', properties: { path: { type: 'string' } }, required: ['path'] },
    run: (a) => fs.readFileSync(a.path, 'utf8'),
  },
  write_file: {
    description: 'Write a text file, creating parents.',
    parameters: { type: 'object', properties: { path: { type: 'string' }, content: { type: 'string' } }, required: ['path', 'content'] },
    run: (a) => {
      fs.mkdirSync(path.dirname(a.path), { recursive: true });
      fs.writeFileSync(a.path, a.content);
      return `wrote ${a.path} (${a.content.length} bytes)`;
    },
  },
  list_dir: {
    description: 'List a directory.',
    parameters: { type: 'object', properties: { path: { type: 'string' } }, required: ['path'] },
    run: (a) => fs.readdirSync(a.path).join('\n'),
  },
};

function schema() {
  return Object.entries(TOOLS).map(([name, t]) => ({
    type: 'function',
    function: { name, description: t.description, parameters: t.parameters },
  }));
}

function main() {
  const [name, rawArgs] = process.argv.slice(2);
  if (name === '--schema') {
    process.stdout.write(JSON.stringify(schema()));
    return;
  }
  const tool = TOOLS[name];
  if (!tool) {
    process.stderr.write(`unknown tool: ${name}\n`);
    process.exit(2);
  }
  const args = rawArgs ? JSON.parse(rawArgs) : {};
  try {
    const out = tool.run(args);
    process.stdout.write(typeof out === 'string' ? out : JSON.stringify(out));
  } catch (e) {
    process.stderr.write(String(e.message || e));
    process.exit(1);
  }
}

main();
