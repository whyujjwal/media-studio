#!/usr/bin/env bash
# Tests for the musetalk entry (ms lipsync): wiring, manifest, evidence and checksums
# always; the end-to-end lip-sync run only with MS_TEST_HEAVY=1 (it takes minutes).
#   bash tests/test_lipsync.sh             fast checks
#   MS_TEST_HEAVY=1 bash tests/test_lipsync.sh   plus a 3 s lip-sync on the upstream sample
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
MS="$ROOT/bin/ms"
fail=0; ok() { echo "ok   $1"; }; bad() { echo "FAIL $1"; fail=1; }

node -e "const m=require('$ROOT/manifest.json');const t=m.tools.find(t=>t.id==='musetalk');process.exit(t&&require('fs').existsSync('$ROOT/'+t.license_source)?0:1)" \
  && ok "manifest + evidence: musetalk" || bad "manifest + evidence: musetalk"
"$MS" help | grep -q "lipsync --video" && ok "usage lists lipsync" || bad "usage lists lipsync"
grep -q "mmcv-2.0.1.tar.gz" "$ROOT/tools/musetalk/install.sh" && ok "install script pins mmcv" || bad "install script pins mmcv"

if [ -d "$ROOT/models/musetalk/musetalkV15" ]; then
  (cd "$ROOT/models/musetalk" && shasum -a 256 -c "$ROOT/tools/musetalk/models.sha256" >/dev/null) && ok "weights match models.sha256" || bad "weights match models.sha256"
  "$ROOT/envs/musetalk/bin/python" -c "import torch;torch.load('$ROOT/models/musetalk/dwpose/dw-ll_ucoco_384.pth',weights_only=True)" 2>/dev/null \
    && ok "dwpose checkpoint loads weights-only" || bad "dwpose checkpoint loads weights-only"
else echo "skip weight checks (models/musetalk absent)"; fi

if [ "${MS_TEST_HEAVY:-0}" = 1 ] && [ -x "$ROOT/envs/musetalk/bin/python" ]; then
  T="$(mktemp -d "${TMPDIR:-/tmp}/ms-test.XXXXXX")"
  ffmpeg -v error -i "$ROOT/tools/musetalk/src/data/audio/eng.wav" -t 3 "$T/a.wav"
  "$MS" lipsync --video "$ROOT/tools/musetalk/src/data/video/yongen.mp4" --audio "$T/a.wav" --out "$T/o.mp4" >/dev/null 2>&1 \
    && [ -s "$T/o.mp4" ] && ok "lipsync writes a video" || bad "lipsync writes a video"
  d="$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$T/o.mp4" 2>/dev/null)"
  awk -v d="${d:-0}" 'BEGIN{exit !(d>2.5 && d<3.5)}' && ok "output follows the audio length ($d s)" || bad "output length ($d s)"
  case "$T" in /*/ms-test.?*) rm -rf -- "$T" ;; esac
else echo "skip end-to-end (set MS_TEST_HEAVY=1)"; fi
exit $fail
