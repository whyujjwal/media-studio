#!/usr/bin/env node
// The node half of `ms` (bin/ms dispatches here):
//   doctor        environment, disk-budget and licence checks (exit 0 = all ok)
//   size          GB used by envs/ models/ cache/
//   list [--md]   manifest.json as a table
//
// The toolkit root is derived from this file's location, never from the cwd.
// GB means GiB (1024^3 bytes) everywhere, for both free disk and toolkit size.
import fs from 'node:fs';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const GIB = 1024 ** 3;
const ROOT = fs.realpathSync(path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..'));
const MANIFEST = path.join(ROOT, 'manifest.json');
const BUDGET_DIRS = ['envs', 'models', 'cache'];
const KINDS = ['speech', 'music', 'sfx', 'image', 'video', 'capture'];
const STATUSES = ['installed', 'available'];
const MIN_NODE_MAJOR = 22;

function die(message, code = 2) {
  console.error(`ms: ${message}`);
  process.exit(code);
}

function numEnv(name, fallback) {
  const raw = process.env[name];
  if (raw === undefined || raw === '') return fallback;
  const n = Number(raw);
  if (!Number.isFinite(n) || n < 0) die(`${name} must be a non-negative number (got "${raw}")`);
  return n;
}

// ---------------------------------------------------------------- size and disk

function sizeGb() {
  const dirs = BUDGET_DIRS.map((d) => path.join(ROOT, d)).filter((d) => fs.existsSync(d));
  if (dirs.length === 0) return 0;
  // -H follows a command-line symlink (envs/ or models/ may point at another disk).
  const r = spawnSync('du', ['-skH', ...dirs], { encoding: 'utf8' });
  if (r.error) die(`cannot run du: ${r.error.message}`);
  // du exits non-zero on an unreadable subdirectory but still prints totals.
  let kb = 0;
  for (const line of r.stdout.split('\n')) {
    const m = /^(\d+)\s/.exec(line);
    if (m) kb += Number(m[1]);
  }
  return (kb * 1024) / GIB;
}

function freeGb() {
  const s = fs.statfsSync(ROOT);
  return (s.bavail * s.bsize) / GIB;
}

// ---------------------------------------------------------------- manifest

function loadManifest() {
  let m;
  try {
    m = JSON.parse(fs.readFileSync(MANIFEST, 'utf8'));
  } catch (e) {
    return { error: `cannot read manifest.json: ${e.message}` };
  }
  if (!m || !Array.isArray(m.tools)) return { error: 'manifest.json must be {"tools":[...]}' };
  const seen = new Set();
  for (const [i, t] of m.tools.entries()) {
    if (!t || typeof t !== 'object') return { error: `tools[${i}] is not an object` };
    if (typeof t.id !== 'string' || !t.id) return { error: `tools[${i}] has no id` };
    if (seen.has(t.id)) return { error: `duplicate id: ${t.id}` };
    seen.add(t.id);
    if (!KINDS.includes(t.kind)) return { error: `${t.id}: kind must be one of ${KINDS.join('|')}` };
    if (!STATUSES.includes(t.status)) return { error: `${t.id}: status must be one of ${STATUSES.join('|')}` };
  }
  return { tools: m.tools };
}

// ---------------------------------------------------------------- licences

// Non-commercial: the words "non commercial" (any case; joined by nothing, a
// hyphen, an underscore or whitespace), or "NC" standing alone as an uppercase
// token (CC-BY-NC-4.0, "NC"), so "licence" or "ENCODEC" pass.
function isNonCommercial(license) {
  return /non[-\s_]?commercial/i.test(license) || /(^|[^A-Za-z])NC([^A-Za-z]|$)/.test(license);
}

// license_source must be an existing regular file inside the toolkit.
function isFileInsideRoot(source) {
  if (path.isAbsolute(source)) return false;
  let real;
  try {
    real = fs.realpathSync(path.resolve(ROOT, source));
  } catch {
    return false;
  }
  const rel = path.relative(ROOT, real);
  if (rel === '..' || rel.startsWith(`..${path.sep}`) || path.isAbsolute(rel)) return false;
  return fs.statSync(real).isFile();
}

// A non-commercial licence passes only with an owner-approved exception: the manifest entry has
// license_exception {approved_by, date, scope} and its evidence file has an "OWNER EXCEPTION:" line
// saying what is allowed. Used when a licence adds its own permission for our use (for example
// Lemo-Opuscar's docs: CC BY-NC 4.0 plus a permission to make commercial and client films).
function exceptionProblem(t) {
  const e = t.license_exception;
  if (!e || typeof e !== 'object') return `non-commercial license: ${t.license}`;
  for (const k of ['approved_by', 'date', 'scope']) if (typeof e[k] !== 'string' || !e[k].trim()) return `license_exception.${k} is missing`;
  if (typeof t.license_source !== 'string' || !isFileInsideRoot(t.license_source)) return 'license_exception needs a license_source file';
  if (!/^OWNER EXCEPTION:/m.test(fs.readFileSync(path.join(ROOT, t.license_source), 'utf8'))) return `license_exception: ${t.license_source} has no "OWNER EXCEPTION:" line`;
  return null;
}

function licenseProblem(t) {
  if (typeof t.license !== 'string' || !t.license.trim()) return 'license is missing';
  if (isNonCommercial(t.license)) { const p = exceptionProblem(t); if (p) return p; }
  if (t.license_source === 'own') return null;
  if (typeof t.license_source !== 'string' || !t.license_source) {
    return 'license_source is missing (use "own" or a file path relative to the toolkit root)';
  }
  if (!isFileInsideRoot(t.license_source)) {
    return `license_source is not an existing file under the toolkit: ${t.license_source}`;
  }
  return null;
}

// ---------------------------------------------------------------- doctor

function canRun(cmd, args) {
  const r = spawnSync(cmd, args, { stdio: 'ignore' });
  return !r.error && r.status === 0;
}

function doctor() {
  const budget = numEnv('MS_BUDGET_GB', 30);
  const minFree = numEnv('MS_MIN_FREE_GB', 10);
  let failures = 0;

  // stdout stays strictly "ok <check>" / "fail <check>"; the reason goes to stderr.
  const report = (name, pass, why) => {
    console.log(`${pass ? 'ok' : 'fail'} ${name}`);
    if (!pass) {
      failures += 1;
      if (why) console.error(`  ${name}: ${why}`);
    }
  };

  const major = Number(process.versions.node.split('.')[0]);
  report('node', major >= MIN_NODE_MAJOR, `node ${process.versions.node} found, >= ${MIN_NODE_MAJOR} required`);
  report('uv', canRun('uv', ['--version']), 'uv not found on PATH');
  report('ffmpeg', canRun('ffmpeg', ['-version']), 'ffmpeg not found on PATH');

  const free = freeGb();
  report('disk', free >= minFree, `${free.toFixed(1)} GB free, ${minFree} GB required (MS_MIN_FREE_GB)`);

  const used = sizeGb();
  report('budget', used <= budget, `${used.toFixed(3)} GB used, budget is ${budget} GB (MS_BUDGET_GB)`);

  const manifest = loadManifest();
  report('manifest', !manifest.error, manifest.error);
  if (manifest.error) return failures;

  for (const t of manifest.tools.filter((x) => x.status === 'installed')) {
    const problem = licenseProblem(t);
    report(`license:${t.id}`, problem === null, problem);
  }
  return failures;
}

// ---------------------------------------------------------------- list

const COLUMNS = [
  ['id', (t) => t.id],
  ['kind', (t) => t.kind],
  ['status', (t) => t.status],
  ['size_gb', (t) => t.size_gb],
  ['license', (t) => t.license],
  ['verified', (t) => t.verified],
  ['invoke', (t) => t.invoke],
];

function list(args) {
  const known = args.filter((a) => a !== '--md');
  if (known.length > 0) die(`list: unknown option ${known[0]} (usage: ms list [--md])`);
  const md = args.includes('--md');

  const manifest = loadManifest();
  if (manifest.error) die(manifest.error, 1);

  const cell = (v) => (v === undefined || v === null ? '' : String(v).replace(/\s+/g, ' '));
  const rows = manifest.tools.map((t) => COLUMNS.map(([, get]) => cell(get(t))));
  const names = COLUMNS.map(([n]) => n);

  if (md) {
    const esc = (s) => s.replace(/\|/g, '\\|');
    console.log(`| ${names.join(' | ')} |`);
    console.log(`|${names.map(() => '---').join('|')}|`);
    for (const r of rows) {
      const withCode = r.map((v, i) => (names[i] === 'invoke' && v ? `\`${v}\`` : v));
      console.log(`| ${withCode.map(esc).join(' | ')} |`);
    }
    return;
  }

  const all = [names, ...rows];
  const widths = names.map((_, i) => Math.max(...all.map((r) => r[i].length)));
  for (const r of all) console.log(r.map((v, i) => v.padEnd(widths[i])).join('  ').trimEnd());
}

// ---------------------------------------------------------------- main

const [mode, ...args] = process.argv.slice(2);
switch (mode) {
  case 'doctor':
    if (args.length) die('doctor takes no arguments');
    process.exit(doctor() === 0 ? 0 : 1);
    break;
  case 'size':
    if (args.length) die('size takes no arguments');
    console.log(sizeGb().toFixed(3));
    break;
  case 'list':
    list(args);
    break;
  default:
    die('usage: node lib/doctor.mjs doctor|size|list [--md]');
}
