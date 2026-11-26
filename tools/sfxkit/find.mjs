#!/usr/bin/env node
// ms sfxkit: search the SFX Kit (models/sfx-kit, CC0) by what happens on screen.
//   ms sfxkit find "logo reveal" [--n 8] [--json]   ranked matches with file, length and sync point
//   ms sfxkit show <id>                              the full record of one sound
//   ms sfxkit path                                   the kit's folder (GUIDE.md, catalogue.md, sounds.json)
// Placement rule from the kit: start the sound at (moment - sync.at).
import fs from 'node:fs';
import path from 'node:path';

const root = process.env.MS_ROOT;
const kit = path.join(root, 'models', 'sfx-kit');
const data = path.join(kit, 'sounds.json');
if (!fs.existsSync(data)) {
  console.error('ms: sfx-kit is not installed (models/sfx-kit); run its install steps from manifest.json (id sfx-kit)');
  process.exit(1);
}
const { sounds } = JSON.parse(fs.readFileSync(data, 'utf8'));
const [cmd, ...rest] = process.argv.slice(2);
const flag = (name, dflt) => { const i = rest.indexOf(name); if (i < 0) return dflt; const v = rest[i + 1]; rest.splice(i, 2); return v; };
const has = (name) => { const i = rest.indexOf(name); if (i < 0) return false; rest.splice(i, 1); return true; };

const usage = 'usage: ms sfxkit find "<what happens on screen>" [--n 8] [--json] | show <id> | path';
if (!cmd || cmd === '-h' || cmd === '--help') { console.log(usage); process.exit(cmd ? 0 : 2); }
if (cmd === 'path') { console.log(kit); process.exit(0); }
if (cmd === 'show') {
  const s = sounds.find((x) => x.id === rest[0]);
  if (!s) { console.error(`ms: no sound with id ${rest[0]}`); process.exit(1); }
  console.log(JSON.stringify({ ...s, path: path.join(kit, s.file) }, null, 2));
  process.exit(0);
}
if (cmd !== 'find') { console.error(usage); process.exit(2); }

const n = Number(flag('--n', '8'));
const json = has('--json');
const words = rest.join(' ').toLowerCase().split(/[^a-z0-9]+/).filter((w) => w.length > 1);
if (!words.length) { console.error(usage); process.exit(2); }

const score = (s) => {
  const field = (v, w) => words.reduce((acc, word) => acc + (String(v).toLowerCase().includes(word) ? w : 0), 0);
  return field(s.id, 3) + field(s.name, 3) + field(s.category, 2) + field((s.tags || []).join(' '), 2)
    + field((s.use_for || []).join(' '), 2) + field(s.description, 1) - field((s.avoid_for || []).join(' '), 1);
};
const hits = sounds.map((s) => ({ s, score: score(s) })).filter((h) => h.score > 0)
  .sort((a, b) => b.score - a.score).slice(0, n);
if (json) {
  console.log(JSON.stringify(hits.map(({ s, score }) => ({
    id: s.id, name: s.name, category: s.category, path: path.join(kit, s.file), duration: s.duration,
    sync_at: s.sync?.at, meets: s.sync?.meets, fits_seconds: s.fits_seconds, under_voiceover_db: s.under_voiceover_db,
    use_for: s.use_for, avoid_for: s.avoid_for, score,
  })), null, 2));
} else {
  if (!hits.length) console.log('no match; read catalogue.md in `ms sfxkit path` or try other words');
  for (const { s } of hits) {
    console.log(`${s.id}  (${s.duration.toFixed(2)} s, sync ${s.sync?.at ?? 0}s at ${s.sync?.meets ?? 'start'})  ${s.description}`);
    console.log(`    ${path.join(kit, s.file)}`);
  }
}
