#!/usr/bin/env bash
# Tests for voxcpm2 (ms clone): wiring, manifest and evidence always; a real clone only with MS_TEST_HEAVY=1
# (loads 3.2 GB and takes about a minute).
#   bash tests/test_clone.sh   (exit 0 = all passed)
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
MS="$ROOT/bin/ms"
fail=0; ok() { echo "ok   $1"; }; bad() { echo "FAIL $1"; fail=1; }

node -e "const m=require('$ROOT/manifest.json');const t=m.tools.find(t=>t.id==='voxcpm2');process.exit(t&&t.license_source&&require('fs').existsSync('$ROOT/'+t.license_source)?0:1)" \
  && ok "manifest + evidence: voxcpm2" || bad "manifest + evidence: voxcpm2"
"$MS" help | grep -q 'clone "<text>"' && ok "usage lists clone" || bad "usage lists clone"
grep -q "^CONSENT:" "$ROOT/docs/licenses/voxcpm2.txt" && ok "evidence states the consent rule" || bad "evidence states the consent rule"

if [ -x "$ROOT/envs/clone/bin/python" ]; then
  "$MS" clone --help | grep -q -- "--ref" && ok "clone --help" || bad "clone --help"
  "$MS" clone hi --out /dev/null --ref a.wav --design x >/dev/null 2>&1; [ $? -eq 2 ] && ok "--ref with --design is refused" || bad "--ref with --design is refused"
  if [ "${MS_TEST_HEAVY:-0}" = 1 ]; then
    T="$(mktemp -d "${TMPDIR:-/tmp}/ms-test.XXXXXX")"
    "$MS" clone "This is a test of the designed voice." --design "a calm, warm voice" --out "$T/d.wav" >/dev/null 2>&1 && [ -s "$T/d.wav" ] \
      && ok "design writes a wav" || bad "design writes a wav"
    "$MS" clone "And this one clones it." --ref "$T/d.wav" --out "$T/c.wav" >/dev/null 2>&1 && [ -s "$T/c.wav" ] \
      && ok "clone from a reference writes a wav" || bad "clone from a reference writes a wav"
    case "$T" in /*/ms-test.?*) rm -rf -- "$T" ;; esac
  else echo "skip end-to-end (set MS_TEST_HEAVY=1)"; fi
else echo "skip clone end-to-end (envs/clone absent)"; fi
exit $fail
