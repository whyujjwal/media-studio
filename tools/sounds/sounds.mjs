#!/usr/bin/env node
// ms sounds: one search over every sound the toolkit has (SFX Kit, earshot, sfx-synth),
// using the index built by `ms sounds build` (models/sound-index/index.json).
//
//   ms sounds find "<what happens on screen>" [--moment M] [--intensity soft|medium|hard]
//                  [--mood M] [--dur S] [--source kit|earshot|synth] [--n 8] [--json]
//   ms sounds show <id>          everything known about one sound (+ absolute path)
//   ms sounds moments            the on-screen moments and how many sounds suit each
//   ms sounds build              (re)build the index (renders earshot takes; ~10 min first time)
//   ms sounds path               the index folder (catalogue.md, by-moment/)
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = process.env.MS_ROOT ?? path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const DIR = path.join(ROOT, 'models', 'sound-index');
const INDEX = path.join(DIR, 'index.json');

export function loadIndex() {
  if (!fs.existsSync(INDEX)) throw new Error('the sound index is not built yet: run `ms sounds build`');
  return JSON.parse(fs.readFileSync(INDEX, 'utf8'));
}

const words = (s) => String(s ?? '').toLowerCase().split(/[^a-z0-9]+/).filter((w) => w.length > 1);

/** Rank sounds for a request. Exported for the content engine's sound designer. */
export function rank(index, { query = '', moment, intensity, mood, dur, source, exclude = [] } = {}) {
  const q = words(query);
  const src = source && { kit: 'sfx-kit', earshot: 'earshot', synth: 'sfx-synth' }[source];
  return index.sounds
    .filter((s) => (!src || s.source === src) && !exclude.includes(s.id))
    .map((s) => {
      const hay = (field, w) => q.reduce((a, t) => a + (words(field).includes(t) ? w : String(field ?? '').toLowerCase().includes(t) ? w * 0.4 : 0), 0);
      let score = hay(s.id, 3) + hay(s.name, 3) + hay(s.description, 1.5) + hay((s.use_for || []).join(' '), 2.5)
        + hay((s.tags || []).join(' '), 1.5) + hay(s.category, 1.5) - hay((s.avoid_for || []).join(' '), 2);
      if (q.some((t) => s.moments.includes(t))) score += 4;
      if (moment) {
        if ((s.primary ?? s.moments[0]) === moment) score += 8;
        else if (s.moments.includes(moment)) score += 2;
        else return null;
      }
      if (intensity) score += s.intensity === intensity ? 3 : -2;
      if (mood) score += s.moods?.includes(mood) ? 2.5 : 0;
      if (dur && s.fits_seconds) score += dur >= s.fits_seconds[0] && dur <= s.fits_seconds[1] ? 3 : -2;
      else if (dur && s.duration) score -= Math.min(3, Math.abs(Math.log((s.duration + 0.05) / (dur + 0.05))));
      if (s.source === 'sfx-kit') score += 1.2; // designed, documented, loudness-matched
      if (s.source === 'sfx-synth') score -= 1.5;
      if (s.loop && moment !== 'ambience') score -= 3;
      return { s, score };
    })
    .filter((x) => x && (x.score > 0 || (!q.length && moment)))
    .sort((a, b) => b.score - a.score);
}

const brief = (s) => ({
  id: s.id, path: path.join(ROOT, s.file), duration: s.duration, sync_at: s.sync_at, meets: s.sync_meets,
  intensity: s.intensity, character: s.character, moments: s.moments.slice(0, 3), moods: s.moods,
  fits_seconds: s.fits_seconds, under_voiceover_db: s.under_voiceover_db, description: s.description,
  use_for: (s.use_for || []).slice(0, 4), avoid_for: (s.avoid_for || []).slice(0, 3),
});

function main(argv) {
  const [cmd, ...rest] = argv;
  const opt = (n) => { const i = rest.indexOf(`--${n}`); return i < 0 ? undefined : rest.splice(i, 2)[1]; };
  const flag = (n) => { const i = rest.indexOf(`--${n}`); return i < 0 ? false : (rest.splice(i, 1), true); };
  const usage = 'usage: ms sounds find "<moment or words>" [--moment M] [--intensity I] [--mood M] [--dur S] [--source kit|earshot|synth] [--n 8] [--json] | show <id> | moments | build | path';
  if (!cmd || cmd === '-h' || cmd === '--help') { console.log(usage); return cmd ? 0 : 2; }
  if (cmd === 'path') { console.log(DIR); return 0; }
  const index = loadIndex();
  if (cmd === 'moments') {
    for (const [m, label] of Object.entries(index.moments)) {
      const n = index.sounds.filter((s) => s.moments.includes(m)).length;
      console.log(`${m.padEnd(13)} ${String(n).padStart(4)}  ${label}`);
    }
    return 0;
  }
  if (cmd === 'show') {
    const s = index.sounds.find((x) => x.id === rest[0]);
    if (!s) { console.error(`ms sounds: no sound ${rest[0]}`); return 1; }
    console.log(JSON.stringify({ ...s, path: path.join(ROOT, s.file) }, null, 2));
    return 0;
  }
  if (cmd !== 'find') { console.error(usage); return 2; }
  const n = Number(opt('n') ?? 8);
  const o = { moment: opt('moment'), intensity: opt('intensity'), mood: opt('mood'), dur: opt('dur') ? Number(opt('dur')) : undefined, source: opt('source') };
  const json = flag('json');
  o.query = rest.join(' ');
  const hits = rank(index, o).slice(0, n).map(({ s, score }) => ({ ...brief(s), score: Math.round(score * 10) / 10 }));
  if (json) console.log(JSON.stringify(hits, null, 2));
  else if (!hits.length) console.log('no match; try other words or `ms sounds moments`');
  else for (const h of hits) console.log(`${h.id.padEnd(40)} ${h.duration.toFixed(2)}s sync ${Number(h.sync_at).toFixed(2)} ${h.intensity}/${h.character}  ${String(h.description).slice(0, 80)}\n    ${h.path}`);
  return 0;
}

if (import.meta.url === `file://${process.argv[1]}`) {
  try { process.exit(main(process.argv.slice(2))); } catch (e) { console.error(`ms sounds: ${e.message}`); process.exit(1); }
}
