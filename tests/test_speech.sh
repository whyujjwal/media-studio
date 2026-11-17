#!/usr/bin/env bash
# Behavioural tests for ms tts (Kokoro) and ms transcribe (Parakeet).
#   bash tests/test_speech.sh        (exit 0 = all assertions passed)
#
# The wiring, manifest and licence-evidence checks always run. The round trip
# (speak a sentence, transcribe it back) needs the real environment and models,
# which are git-ignored; without them it is skipped with a printed line, the
# way test_ms.sh skips the sfx end-to-end checks.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)" || { echo "FAIL cannot resolve the repo root"; exit 1; }
MS="$ROOT/bin/ms"

if [ ! -x "$MS" ]; then
  echo "FAIL prerequisite: $MS does not exist or is not executable"
  exit 1
fi

# The only rm in this script is the cleanup below, and it only ever deletes the
# directory this script created: it refuses an empty or relative path, anything
# not named ms-speech-test.*, "/", the repo root and the current directory.
TMP=""
cleanup() {
  case "$TMP" in /*) ;; *) return 0 ;; esac
  case "${TMP##*/}" in ms-speech-test.?*) ;; *) return 0 ;; esac
  [ -d "$TMP" ] || return 0
  [ "$TMP" != "/" ] && [ "$TMP" != "$ROOT" ] && [ "$TMP" != "$(pwd -P)" ] || return 0
  rm -rf -- "$TMP"
}
trap cleanup EXIT

tmp_raw="$(mktemp -d "${TMPDIR:-/tmp}/ms-speech-test.XXXXXX")" || {
  echo "FAIL cannot create a temp directory under ${TMPDIR:-/tmp}"
  exit 1
}
TMP="$(cd "$tmp_raw" && pwd -P)" || {
  rmdir "$tmp_raw" 2>/dev/null
  echo "FAIL cannot enter temp directory $tmp_raw"
  exit 1
}

passed=0
failed=0
out="" err="" rc=0

ok()  { passed=$((passed + 1)); echo "ok   $1"; }
bad() {
  failed=$((failed + 1)); echo "FAIL $1"; shift
  local l; for l in "$@"; do echo "       $l"; done
}

# run CMD...  -> sets out (stdout), err (stderr), rc (exit status)
run() {
  out="$("$@" 2>"$TMP/err")"; rc=$?
  err="$(cat "$TMP/err")"
}

assert_rc() { # NAME WANT
  if [ "$rc" -eq "$2" ]; then ok "$1"; else bad "$1" "exit $rc, wanted $2" "stdout: $out" "stderr: $err"; fi
}
assert_out_matches() { # NAME ERE
  if printf '%s\n' "$out" | grep -qE -- "$2"; then ok "$1"; else bad "$1" "no match for /$2/" "stdout: $out" "stderr: $err"; fi
}
assert_err_matches() { # NAME ERE
  if printf '%s\n' "$err" | grep -qE -- "$2"; then ok "$1"; else bad "$1" "no match for /$2/ on stderr" "stderr: $err"; fi
}
assert_no_traceback() { # NAME: a handled failure prints a message, not a Python traceback
  if printf '%s\n%s\n' "$out" "$err" | grep -q 'Traceback'; then bad "$1" "stderr: $err"; else ok "$1"; fi
}

# ---------------------------------------------------------------- test-script safety
# With an unusable TMPDIR this script must stop with exit 1 and delete nothing,
# above all not its own cwd. It is run from a scratch directory holding a
# sentinel file, never from the repo. MS_TEST_NESTED stops any recursion.
if [ -z "${MS_TEST_NESTED:-}" ]; then
  d="$TMP/guard"
  mkdir -p "$d"; echo keep > "$d/sentinel"
  run bash -c "cd '$d' && MS_TEST_NESTED=1 TMPDIR=/nonexistent/ms-test bash '$ROOT/tests/test_speech.sh'"
  assert_rc "an unusable TMPDIR makes the test script exit 1" 1
  assert_out_matches "an unusable TMPDIR is reported" '^FAIL cannot create a temp directory'
  if [ -d "$d" ] && [ -f "$d/sentinel" ]; then ok "an unusable TMPDIR deletes nothing (cwd and sentinel survive)"
  else bad "an unusable TMPDIR deletes nothing (cwd and sentinel survive)" "cwd or sentinel is gone: $d"; fi
fi

# ---------------------------------------------------------------- wiring
run "$MS" help
assert_out_matches "ms help lists tts" '^  tts '
assert_out_matches "ms help lists transcribe" '^  transcribe '

# onnxruntime must not write telemetry state outside the toolkit.
run "$MS" run env
assert_out_matches "ms run sets ORT_DISABLE_TELEMETRY=1 so onnxruntime keeps no state outside the toolkit" '^ORT_DISABLE_TELEMETRY=1$'

# A toolkit copy without envs/speech says so, naming the env and the manifest id.
TK="$TMP/bare"
mkdir -p "$TK" && cp -R "$ROOT/bin" "$ROOT/lib" "$ROOT/tools" "$TK/" || { echo "FAIL cannot copy the toolkit to $TK"; exit 1; }
printf '{"tools":[]}\n' > "$TK/manifest.json"

run "$TK/bin/ms" tts hello --out "$TMP/none.wav"
assert_rc "ms tts without envs/speech exits 1" 1
assert_err_matches "ms tts without envs/speech names the environment and the manifest id" 'envs/speech.*kokoro-tts'
run "$TK/bin/ms" transcribe "$TMP/none.wav"
assert_rc "ms transcribe without envs/speech exits 1" 1
assert_err_matches "ms transcribe without envs/speech names the environment and the manifest id" 'envs/speech.*parakeet-asr'

# ---------------------------------------------------------------- manifest entries
manifest_check() { # ID LICENSE INVOKE_RE
  node -e '
    const [file, id, license, invokeRe] = process.argv.slice(1);
    const t = JSON.parse(require("fs").readFileSync(file, "utf8")).tools.find((x) => x.id === id);
    const ok = t && t.kind === "speech" && t.status === "installed" && t.env === "envs/speech" &&
      t.license === license && t.license_source === `docs/licenses/${id}.txt` &&
      typeof t.size_gb === "number" && t.size_gb > 0 && t.verified === "2026-11-17" &&
      new RegExp(invokeRe).test(t.invoke) && /uv pip install/.test(t.install);
    process.exit(ok ? 0 : 1)' "$ROOT/manifest.json" "$1" "$2" "$3"
}
run manifest_check kokoro-tts Apache-2.0 '^ms tts "<text>" --out f\.wav'
assert_rc "manifest.json registers kokoro-tts (speech, installed, Apache-2.0, evidence file, size, invoke)" 0
run manifest_check parakeet-asr CC-BY-4.0 '^ms transcribe f\.wav'
assert_rc "manifest.json registers parakeet-asr (speech, installed, CC-BY-4.0, evidence file, size, invoke)" 0

# ---------------------------------------------------------------- licence evidence
for id in kokoro-tts parakeet-asr; do
  f="$ROOT/docs/licenses/$id.txt"
  if [ -f "$f" ] && [ ! -L "$f" ]; then
    if head -n1 "$f" | grep -qE '^SOURCE: https://[^ ]+$'; then ok "$id licence evidence starts with SOURCE: <url>"
    else bad "$id licence evidence starts with SOURCE: <url>" "first line: $(head -n1 "$f")"; fi
    if grep -q '^FILES:' "$f" && [ "$(grep -cE '[0-9a-f]{64}' "$f")" -ge 1 ]; then ok "$id licence evidence lists downloaded files with sha256"
    else bad "$id licence evidence lists downloaded files with sha256" "no FILES: section or no sha256 in $f"; fi
  else
    bad "$id licence evidence file exists" "missing or not a regular file: $f"
  fi
done

run "$MS" doctor
assert_rc "ms doctor passes with the speech tools registered" 0

# ---------------------------------------------------------------- real environment
speech_ready=1 missing=""
for need in envs/speech/bin/python models/kokoro/kokoro-v1.0.onnx models/kokoro/voices-v1.0.bin \
            models/hf/hub/models--mlx-community--parakeet-tdt_ctc-110m; do
  if [ ! -e "$ROOT/$need" ]; then speech_ready=0; missing="$need"; break; fi
done

if [ "$speech_ready" -ne 1 ]; then
  echo "skip ms tts / ms transcribe round trip and error handling: $ROOT/$missing is not installed"
else
  # Round trip: speak it, transcribe it, expect the word back.
  run "$MS" tts "SuperArtex keeps its receipts" --out "$TMP/t.wav"
  assert_rc "ms tts writes the sentence" 0
  if [ -s "$TMP/t.wav" ] && [ "$(head -c4 "$TMP/t.wav")" = RIFF ]; then ok "ms tts output is a WAV file"
  else bad "ms tts output is a WAV file" "missing, empty or not RIFF: $TMP/t.wav"; fi

  run "$MS" transcribe "$TMP/t.wav"
  assert_rc "ms transcribe reads the WAV" 0
  if printf '%s\n' "$out" | grep -qi receipts; then ok "the transcript contains 'receipts'"
  else bad "the transcript contains 'receipts'" "transcript: $out" "stderr: $err"; fi
  if [ "$(printf '%s\n' "$out" | wc -l | tr -d ' ')" -eq 1 ]; then ok "stdout carries only the transcript (one line)"
  else bad "stdout carries only the transcript (one line)" "stdout: $out"; fi

  # A relative --out lands in the caller's cwd; --voice picks another voice.
  mkdir -p "$TMP/elsewhere"
  run bash -c "cd '$TMP/elsewhere' && '$MS' tts 'Hello there.' --voice af_heart --out rel.wav"
  assert_rc "ms tts --voice af_heart with a relative --out works from another directory" 0
  if [ -s "$TMP/elsewhere/rel.wav" ]; then ok "ms tts writes a relative --out into the caller's cwd"
  else bad "ms tts writes a relative --out into the caller's cwd" "missing: $TMP/elsewhere/rel.wav"; fi

  # Handled failures: a message and an exit code, never a traceback.
  run "$MS" tts "hello" --voice nobody --out "$TMP/v.wav"
  assert_rc "ms tts rejects an unknown voice with exit 2" 2
  assert_err_matches "ms tts names the unknown voice" 'nobody'
  assert_no_traceback "ms tts unknown voice prints no traceback"
  run "$MS" tts "" --out "$TMP/e.wav"
  assert_rc "ms tts rejects empty text with exit 2" 2
  run "$MS" tts "hello"
  assert_rc "ms tts without --out exits 2" 2
  echo "a file, not a folder" > "$TMP/afile"
  run "$MS" tts "hello" --out "$TMP/afile/x.wav"
  assert_rc "ms tts to an unwritable path exits 1" 1
  assert_err_matches "ms tts names the path it cannot write" 'cannot write .*afile'
  assert_no_traceback "ms tts unwritable --out prints no traceback"
  run "$MS" tts "hello" --out "$TMP/made/by/tts/x.wav"
  assert_rc "ms tts creates missing folders in --out" 0

  run "$MS" transcribe "$TMP/missing.wav"
  assert_rc "ms transcribe rejects a missing input file with exit 2" 2
  assert_err_matches "ms transcribe names the missing file" 'missing\.wav'
  assert_no_traceback "ms transcribe missing file prints no traceback"
  run "$MS" transcribe
  assert_rc "ms transcribe without a file exits 2" 2
  echo "this is not audio" > "$TMP/garbage.wav"
  run "$MS" transcribe "$TMP/garbage.wav"
  assert_rc "ms transcribe on unreadable audio exits 1" 1
  assert_no_traceback "ms transcribe unreadable audio prints no traceback"

  # A toolkit without its model files says where they should be.
  BM="$TMP/nomodels"
  mkdir -p "$BM" && cp -R "$ROOT/tools" "$BM/" || { echo "FAIL cannot copy tools to $BM"; exit 1; }
  run "$ROOT/envs/speech/bin/python" "$BM/tools/speech/tts.py" hello --out "$TMP/m.wav"
  assert_rc "tts.py without model files exits 1" 1
  assert_err_matches "tts.py without model files names models/kokoro" 'models/kokoro'
  assert_no_traceback "tts.py without model files prints no traceback"
  run env HF_HOME="$TMP/emptyhf" "$ROOT/envs/speech/bin/python" "$ROOT/tools/speech/transcribe.py" "$TMP/t.wav"
  assert_rc "transcribe.py without the Parakeet model exits 1" 1
  assert_err_matches "transcribe.py without the model names parakeet-asr" 'parakeet-asr'
  assert_no_traceback "transcribe.py without the model prints no traceback"
fi

echo
echo "$passed passed, $failed failed"
[ "$failed" -eq 0 ]
