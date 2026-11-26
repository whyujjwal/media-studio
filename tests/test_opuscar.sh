#!/usr/bin/env bash
# Tests for lemo-opuscar (ms opuscar): wiring, manifest, evidence and its owner exception always;
# listing and a one-frame render when the library is installed.
#   bash tests/test_opuscar.sh   (exit 0 = all passed)
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
MS="$ROOT/bin/ms"
fail=0; ok() { echo "ok   $1"; }; bad() { echo "FAIL $1"; fail=1; }

node -e "const m=require('$ROOT/manifest.json');const t=m.tools.find(t=>t.id==='lemo-opuscar');process.exit(t&&t.license_exception&&t.license_exception.scope&&require('fs').existsSync('$ROOT/'+t.license_source)?0:1)" \
  && ok "manifest + evidence + owner exception: lemo-opuscar" || bad "manifest + evidence + owner exception: lemo-opuscar"
grep -q "^OWNER EXCEPTION:" "$ROOT/docs/licenses/lemo-opuscar.txt" && ok "evidence records the owner exception" || bad "evidence records the owner exception"
"$MS" help | grep -q "opuscar styles" && ok "usage lists opuscar" || bad "usage lists opuscar"
# The CC BY-NC docs must never enter the repo: models/ is ignored and nothing under it is tracked.
git -C "$ROOT" check-ignore -q models/lemo-opuscar/styles && ok "library is git-ignored" || bad "library is git-ignored"
[ -z "$(git -C "$ROOT" ls-files models/lemo-opuscar)" ] && ok "no library file is tracked" || bad "no library file is tracked"

if [ -f "$ROOT/models/lemo-opuscar/core/render/video.mjs" ]; then
  n="$("$MS" opuscar styles | wc -l | tr -d ' ')"; [ "$n" -ge 90 ] && ok "opuscar styles lists $n styles" || bad "opuscar styles lists styles ($n)"
  "$MS" opuscar show swiss-motion | grep -q "STYLE.md" && ok "opuscar show" || bad "opuscar show"
  "$MS" opuscar run ../../etc/passwd >/dev/null 2>&1; [ $? -eq 2 ] && ok "run refuses paths outside the library" || bad "run refuses paths outside the library"
  T="$(mktemp -d "${TMPDIR:-/tmp}/ms-test.XXXXXX")"
  printf '%s\n' '<!doctype html><canvas id=c width=1920 height=1080></canvas><script>const x=c.getContext("2d");window.DUR=1;window.render=t=>{x.fillStyle="#123";x.fillRect(0,0,1920,1080)};window.READY=true</script>' > "$T/index.html"
  "$MS" opuscar run core/render/still.mjs "$T" 0.5 --out "$T" >/dev/null 2>&1 && [ -s "$T/t_0.5.jpg" ] && ok "renders a frame" || bad "renders a frame"
  case "$T" in /*/ms-test.?*) rm -rf -- "$T" ;; esac
else echo "skip opuscar end-to-end (models/lemo-opuscar absent)"; fi
exit $fail
