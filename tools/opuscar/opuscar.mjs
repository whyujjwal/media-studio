#!/usr/bin/env node
// ms opuscar: Lemo-Opuscar, a library of 99+ film styles made in code (models/lemo-opuscar).
// The style docs are CC BY-NC 4.0 with a permission to make our own and client films from them:
// read and adapt them locally, never copy them into a public repo (docs/licenses/lemo-opuscar.txt).
//
//   ms opuscar styles [words]       list styles (slug, name, category, what it suits); words filter
//   ms opuscar show <slug>          a style's summary and the path of its STYLE.md
//   ms opuscar run <file> [args]    run one of its tools from the library root: .mjs with node,
//                                   .py with its .venv, .sh with sh (e.g. core/render/still.mjs <page> 2)
//   ms opuscar path                 the library folder
import fs from 'node:fs';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const ROOT = process.env.MS_ROOT ?? path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const LIB = path.join(ROOT, 'models', 'lemo-opuscar');
const die = (m, code = 1) => { console.error(`ms opuscar: ${m}`); process.exit(code); };
if (!fs.existsSync(path.join(LIB, 'core', 'render', 'video.mjs'))) die('Lemo-Opuscar is not installed (models/lemo-opuscar); run: ms install lemo-opuscar');

function styles() {
  return fs.readdirSync(path.join(LIB, 'styles'), { withFileTypes: true })
    .filter((d) => d.isDirectory() && fs.existsSync(path.join(LIB, 'styles', d.name, 'style.json')))
    .map((d) => JSON.parse(fs.readFileSync(path.join(LIB, 'styles', d.name, 'style.json'), 'utf8')))
    .sort((a, b) => Number(a.num) - Number(b.num));
}

const [cmd, ...args] = process.argv.slice(2);
if (cmd === 'path') console.log(LIB);
else if (cmd === 'styles') {
  const q = args.join(' ').toLowerCase().split(/\s+/).filter(Boolean);
  const all = styles().filter((s) => {
    const blob = [s.slug, s.en, s.cn, ...(s.aka ?? []), s.category_en, s.line, ...(s.uses ?? [])].join(' ').toLowerCase();
    return q.every((w) => blob.includes(w));
  });
  if (args.includes('--json')) console.log(JSON.stringify(all, null, 2));
  else for (const s of all) console.log(`${s.slug.padEnd(24)} ${s.en} [${s.category_en}]${s.uses?.length ? ` · ${s.uses.join(', ')}` : ''}`);
  if (!all.length) die('no style matches', 1);
} else if (cmd === 'show') {
  const s = styles().find((x) => x.slug === args[0]);
  if (!s) die(`no style "${args[0]}" (ms opuscar styles)`, 2);
  const md = fs.readFileSync(path.join(LIB, 'styles', s.slug, 'STYLE.md'), 'utf8');
  const summary = (md.match(/^> .*$/m) ?? [''])[0].replace(/^> /, '');
  console.log(`${s.en} (${s.slug}) [${s.category_en}]\n${summary}\n\nsuits: ${(s.uses ?? []).join(', ')}\ndemo film: ${s.film}, ${s.dur} s\nstyle prompt: ${path.join(LIB, 'styles', s.slug, 'STYLE.md')}\nhow to make a film: ${path.join(LIB, 'DIRECTOR.md')}`);
} else if (cmd === 'run') {
  const file = args[0];
  if (!file) die('usage: ms opuscar run <file inside the library> [args]', 2);
  const abs = path.resolve(LIB, file);
  if (!abs.startsWith(LIB + path.sep) || !fs.existsSync(abs)) die(`not a file in the library: ${file}`, 2);
  const runner = abs.endsWith('.mjs') || abs.endsWith('.js') ? process.execPath : abs.endsWith('.py') ? path.join(LIB, '.venv', 'bin', 'python') : abs.endsWith('.sh') ? 'sh' : null;
  if (!runner) die(`cannot run ${file}: expected .mjs, .js, .py or .sh`, 2);
  const r = spawnSync(runner, [abs, ...args.slice(1)], { cwd: LIB, stdio: 'inherit', env: { ...process.env, LIB } });
  process.exit(r.status ?? 1);
} else {
  console.error('usage: ms opuscar styles [words] [--json] | show <slug> | run <file> [args] | path');
  process.exit(cmd ? 2 : 0);
}
