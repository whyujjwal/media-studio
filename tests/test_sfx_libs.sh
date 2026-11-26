#!/usr/bin/env bash
# Tests for the sfx-kit and earshot entries: wiring, manifest and evidence always;
# end-to-end calls only when the library/env is installed.
#   bash tests/test_sfx_libs.sh   (exit 0 = all passed)
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
MS="$ROOT/bin/ms"
fail=0; ok() { echo "ok   $1"; }; bad() { echo "FAIL $1"; fail=1; }

for id in sfx-kit earshot; do
  node -e "const m=require('$ROOT/manifest.json');const t=m.tools.find(t=>t.id==='$id');process.exit(t&&t.license_source&&require('fs').existsSync('$ROOT/'+t.license_source)?0:1)" \
    && ok "manifest + evidence: $id" || bad "manifest + evidence: $id"
done
"$MS" help | grep -q "sfxkit find" && ok "usage lists sfxkit" || bad "usage lists sfxkit"
"$MS" help | grep -q "earshot make" && ok "usage lists earshot" || bad "usage lists earshot"

if [ -f "$ROOT/models/sfx-kit/sounds.json" ]; then
  out="$("$MS" sfxkit find logo reveal --json)" || bad "sfxkit find runs"
  echo "$out" | node -e "let s='';process.stdin.on('data',d=>s+=d).on('end',()=>{const a=JSON.parse(s);process.exit(a.length&&require('fs').existsSync(a[0].path)?0:1)})" \
    && ok "sfxkit find returns existing files" || bad "sfxkit find returns existing files"
  "$MS" sfxkit show whoosh-fast-hard | grep -q '"sync"' && ok "sfxkit show" || bad "sfxkit show"
else echo "skip sfx-kit end-to-end (models/sfx-kit absent)"; fi

if [ -x "$ROOT/envs/earshot/bin/earshot" ]; then
  T="$(mktemp -d "${TMPDIR:-/tmp}/ms-test.XXXXXX")"
  "$MS" earshot make "a soft pop" -o "$T/pop.wav" >/dev/null 2>&1 && [ -s "$T/pop.wav" ] && ok "earshot make writes a wav" || bad "earshot make writes a wav"
  case "$T" in /*/ms-test.?*) rm -rf -- "$T" ;; esac
  [ ! -d "$HOME/.cache/earshot" ] && ok "earshot cache stays in the toolkit" || bad "earshot wrote ~/.cache/earshot"
else echo "skip earshot end-to-end (envs/earshot absent)"; fi
exit $fail
