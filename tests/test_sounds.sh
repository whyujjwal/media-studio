#!/usr/bin/env bash
# Tests for the unified sound index (ms sounds): wiring, manifest and evidence always;
# search end-to-end only when the index is built.
#   bash tests/test_sounds.sh   (exit 0 = all passed)
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
MS="$ROOT/bin/ms"
fail=0; ok() { echo "ok   $1"; }; bad() { echo "FAIL $1"; fail=1; }

node -e "const m=require('$ROOT/manifest.json');const t=m.tools.find(t=>t.id==='sound-index');process.exit(t&&t.license_source&&require('fs').existsSync('$ROOT/'+t.license_source)?0:1)" \
  && ok "manifest + evidence: sound-index" || bad "manifest + evidence: sound-index"
"$MS" help | grep -q "sounds find" && ok "usage lists sounds" || bad "usage lists sounds"

if [ -f "$ROOT/models/sound-index/index.json" ]; then
  out="$("$MS" sounds find "number lands" --json)" || bad "sounds find runs"
  echo "$out" | node -e "let s='';process.stdin.on('data',d=>s+=d).on('end',()=>{const a=JSON.parse(s);process.exit(a.length&&require('fs').existsSync(a[0].path)&&a[0].sync_at!==undefined?0:1)})" \
    && ok "sounds find returns existing files with sync points" || bad "sounds find returns existing files with sync points"
  "$MS" sounds find "count up" --moment count-up --dur 1.6 --json | node -e "let s='';process.stdin.on('data',d=>s+=d).on('end',()=>{const a=JSON.parse(s);process.exit(a.length&&a[0].moments.includes('count-up')?0:1)})" \
    && ok "sounds find honours --moment" || bad "sounds find honours --moment"
  "$MS" sounds show kit:whoosh-fast-hard | grep -q '"lufs150"' && ok "sounds show has K-weighted loudness" || bad "sounds show has K-weighted loudness"
  node -e "const ix=require('$ROOT/models/sound-index/index.json');const bad=ix.sounds.filter(s=>!s.measured||s.measured.lufs150==null);process.exit(ix.sounds.length>1000&&!bad.length?0:1)" \
    && ok "every indexed sound is measured" || bad "every indexed sound is measured"
  "$MS" sounds moments | grep -q "logo-sting" && ok "sounds moments" || bad "sounds moments"
else echo "skip sound-index end-to-end (models/sound-index absent; run ms sounds build)"; fi
exit $fail
