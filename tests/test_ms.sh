#!/usr/bin/env bash
# Behavioural tests for bin/ms and lib/doctor.mjs.
#   bash tests/test_ms.sh        (exit 0 = all assertions passed)
#
# Tests that need a particular manifest or toolkit state run against a throwaway
# copy of the toolkit (bin/ lib/ + a manifest written by the test). ms derives
# MS_ROOT from its own path, so the copy is a fully isolated toolkit root.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)" || { echo "FAIL cannot resolve the repo root"; exit 1; }
MS="$ROOT/bin/ms"

if [ ! -x "$MS" ]; then
  echo "FAIL prerequisite: $MS does not exist or is not executable"
  exit 1
fi

# The only rm in this script is the cleanup below, and it only ever deletes the
# directory this script created: it refuses an empty or relative path, anything
# not named ms-test.*, "/", the repo root and the current directory. So a failed
# or odd TMP can never take the repo (or the caller's cwd) with it.
TMP=""
cleanup() {
  case "$TMP" in /*) ;; *) return 0 ;; esac
  case "${TMP##*/}" in ms-test.?*) ;; *) return 0 ;; esac
  [ -d "$TMP" ] || return 0
  [ "$TMP" != "/" ] && [ "$TMP" != "$ROOT" ] && [ "$TMP" != "$(pwd -P)" ] || return 0
  rm -rf -- "$TMP"
}
trap cleanup EXIT

# Create the scratch directory, and stop if that fails (an unwritable or missing
# TMPDIR must not leave TMP pointing anywhere real). Then take the physical path:
# macOS mktemp returns /var/..., ms reports /private/var/....
tmp_raw="$(mktemp -d "${TMPDIR:-/tmp}/ms-test.XXXXXX")" || {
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

# keep_cache_env  -> reduce `out` (an `env` dump) to just the variables ms sets
keep_cache_env() {
  out="$(printf '%s\n' "$out" | grep -E '^(HF_HOME|TORCH_HOME|UV_CACHE_DIR|UV_PYTHON_INSTALL_DIR|UV_PYTHON_INSTALL_BIN|UV_PYTHON_PREFERENCE|PLAYWRIGHT_BROWSERS_PATH|npm_config_cache)=')"
}

assert_rc() { # NAME WANT
  if [ "$rc" -eq "$2" ]; then ok "$1"; else bad "$1" "exit $rc, wanted $2" "stdout: $out" "stderr: $err"; fi
}
assert_line() { # NAME LINE: stdout has this exact line
  if printf '%s\n' "$out" | grep -qxF -- "$2"; then ok "$1"; else bad "$1" "missing line: $2" "stdout: $out" "stderr: $err"; fi
}
assert_no_line() { # NAME LINE: stdout does not have this exact line
  if printf '%s\n' "$out" | grep -qxF -- "$2"; then bad "$1" "unexpected line: $2" "stdout: $out"; else ok "$1"; fi
}
assert_out_matches() { # NAME ERE: stdout matches the regex
  if printf '%s\n' "$out" | grep -qE -- "$2"; then ok "$1"; else bad "$1" "no match for /$2/" "stdout: $out" "stderr: $err"; fi
}
assert_err_matches() { # NAME ERE: stderr matches the regex
  if printf '%s\n' "$err" | grep -qE -- "$2"; then ok "$1"; else bad "$1" "no match for /$2/ on stderr" "stderr: $err"; fi
}

# mk_toolkit NAME [MANIFEST_JSON]  -> prints the root of a throwaway toolkit copy
mk_toolkit() {
  local d="$TMP/$1" manifest="${2:-}"
  [ -n "$manifest" ] || manifest='{"tools":[]}'
  mkdir -p "$d"
  cp -R "$ROOT/bin" "$ROOT/lib" "$d/"
  printf '%s\n' "$manifest" > "$d/manifest.json"
  echo "$d"
}

# tool ID STATUS [LICENSE [LICENSE_SOURCE]]  -> JSON for one manifest entry
# (an empty LICENSE / LICENSE_SOURCE leaves that key out)
tool() {
  local j="{\"id\":\"$1\",\"kind\":\"sfx\",\"status\":\"$2\",\"env\":\"envs/x\",\"size_gb\":0.1,\"invoke\":\"ms run x\",\"install\":\"uv pip install x\",\"verified\":false"
  if [ -n "${3:-}" ]; then j="$j,\"license\":\"$3\""; fi
  if [ -n "${4:-}" ]; then j="$j,\"license_source\":\"$4\""; fi
  echo "$j}"
}
manifest() { echo "{\"tools\":[$(IFS=,; echo "$*")]}"; }

# ---------------------------------------------------------------- test-script safety
# With an unusable TMPDIR this script must stop with exit 1 and delete nothing,
# above all not its own cwd. It is run from a scratch directory holding a
# sentinel file, never from the repo. MS_TEST_NESTED stops any recursion.
if [ -z "${MS_TEST_NESTED:-}" ]; then
  for shell in bash /bin/bash; do
    command -v "$shell" >/dev/null 2>&1 || continue
    d="$TMP/guard-${shell##*/}"
    mkdir -p "$d"; echo keep > "$d/sentinel"
    run bash -c "cd '$d' && MS_TEST_NESTED=1 TMPDIR=/nonexistent/ms-test '$shell' '$ROOT/tests/test_ms.sh'"
    assert_rc "[$shell] unusable TMPDIR makes the test script exit 1" 1
    assert_out_matches "[$shell] unusable TMPDIR is reported" '^FAIL cannot create a temp directory'
    if [ -d "$d" ] && [ -f "$d/sentinel" ]; then ok "[$shell] unusable TMPDIR deletes nothing (cwd and sentinel survive)"
    else bad "[$shell] unusable TMPDIR deletes nothing (cwd and sentinel survive)" "cwd or sentinel is gone: $d"; fi
  done
fi

# ---------------------------------------------------------------- (a) fresh skeleton
TK="$(mk_toolkit fresh)"
run "$TK/bin/ms" doctor
assert_rc "(a) doctor exits 0 on the fresh skeleton" 0
for c in node uv ffmpeg disk budget manifest; do
  assert_line "(a) doctor reports ok $c" "ok $c"
done
if printf '%s\n' "$out" | grep -qvE '^(ok|fail) [A-Za-z0-9:_.-]+$'; then
  bad "(a) every stdout line is 'ok <check>' or 'fail <check>'" "stdout: $out"
else ok "(a) every stdout line is 'ok <check>' or 'fail <check>'"; fi

run bash -c "cd / && '$TK/bin/ms' doctor"
assert_rc "doctor works by absolute path from /" 0
mkdir -p "$TMP/elsewhere"
run bash -c "cd '$TMP/elsewhere' && '$TK/bin/ms' doctor"
assert_rc "doctor works by absolute path from an unrelated directory" 0

if [ -z "$(PATH=/usr/bin:/bin command -v node)" ]; then
  run env PATH=/usr/bin:/bin "$TK/bin/ms" doctor
  assert_rc "doctor without node on PATH exits 1" 1
  assert_line "doctor without node on PATH prints fail node" "fail node"
fi

# ---------------------------------------------------------------- (b) disk floor
run env MS_MIN_FREE_GB=9999 "$TK/bin/ms" doctor
assert_rc "(b) MS_MIN_FREE_GB=9999 exits 1" 1
assert_line "(b) MS_MIN_FREE_GB=9999 prints fail disk" "fail disk"

run env MS_MIN_FREE_GB=abc "$TK/bin/ms" doctor
assert_rc "non-numeric MS_MIN_FREE_GB is rejected with exit 2" 2

# ---------------------------------------------------------------- toolkit budget
TKB="$(mk_toolkit budget)"
mkdir -p "$TKB/cache"
dd if=/dev/zero of="$TKB/cache/blob" bs=1048576 count=4 2>/dev/null
run env MS_BUDGET_GB=0 "$TKB/bin/ms" doctor
assert_rc "doctor exits 1 when cache/ exceeds MS_BUDGET_GB" 1
assert_line "doctor prints fail budget when over budget" "fail budget"
run "$TKB/bin/ms" doctor
assert_rc "doctor passes the same toolkit under the default 30 GB budget" 0

# ---------------------------------------------------------------- (c) licence evidence
TKL="$(mk_toolkit lic "$(manifest "$(tool nolic installed)")")"
run "$TKL/bin/ms" doctor
assert_rc "(c) installed entry lacking license exits 1" 1
assert_line "(c) installed entry lacking license prints fail license:nolic" "fail license:nolic"

TKL="$(mk_toolkit lic_nosrc "$(manifest "$(tool nosrc installed MIT)")")"
run "$TKL/bin/ms" doctor
assert_rc "(c) installed entry lacking license_source exits 1" 1
assert_line "(c) installed entry lacking license_source prints fail license:nosrc" "fail license:nosrc"

TKL="$(mk_toolkit lic_missing "$(manifest "$(tool ghost installed MIT licenses/missing.txt)")")"
run "$TKL/bin/ms" doctor
assert_rc "(c) license_source path that does not exist exits 1" 1
assert_line "(c) license_source path that does not exist prints fail license:ghost" "fail license:ghost"

TKL="$(mk_toolkit lic_abs "$(manifest "$(tool abs installed MIT /etc/hosts)")")"
run "$TKL/bin/ms" doctor
assert_rc "license_source as an absolute path exits 1" 1
assert_line "license_source as an absolute path prints fail license:abs" "fail license:abs"

TKL="$(mk_toolkit lic_escape "$(manifest "$(tool esc installed MIT ../../../../../../etc/hosts)")")"
run "$TKL/bin/ms" doctor
assert_rc "license_source escaping the toolkit root exits 1" 1
assert_line "license_source escaping the toolkit root prints fail license:esc" "fail license:esc"

TKL="$(mk_toolkit lic_dir "$(manifest "$(tool dir installed MIT lib)")")"
run "$TKL/bin/ms" doctor
assert_rc "license_source that is a directory, not a file, exits 1" 1

TKL="$(mk_toolkit lic_own "$(manifest "$(tool mine installed MIT own)")")"
run "$TKL/bin/ms" doctor
assert_rc "license_source 'own' passes" 0
assert_line "license_source 'own' prints ok license:mine" "ok license:mine"

TKL="$(mk_toolkit lic_file "$(manifest "$(tool filed installed Apache-2.0 licenses/filed.txt)")")"
mkdir -p "$TKL/licenses"; echo "Apache License 2.0" > "$TKL/licenses/filed.txt"
run "$TKL/bin/ms" doctor
assert_rc "license_source naming an existing file under the toolkit passes" 0
assert_line "license_source naming an existing file prints ok license:filed" "ok license:filed"

TKL="$(mk_toolkit lic_avail "$(manifest "$(tool later available)")")"
run "$TKL/bin/ms" doctor
assert_rc "an 'available' entry without a license is not checked" 0

# ---------------------------------------------------------------- (d) non-commercial licences
nc_check() { # LICENSE EXPECT(pass|fail)
  local TKN
  ncn=$((ncn + 1))
  TKN="$(mk_toolkit "nc_$ncn" "$(manifest "$(tool t installed "$1" own)")")"
  run "$TKN/bin/ms" doctor
  if [ "$2" = fail ]; then
    if [ "$rc" -eq 1 ] && printf '%s\n' "$out" | grep -qxF 'fail license:t'; then ok "(d) licence '$1' fails"
    else bad "(d) licence '$1' fails" "exit $rc" "stdout: $out"; fi
  else
    if [ "$rc" -eq 0 ] && printf '%s\n' "$out" | grep -qxF 'ok license:t'; then ok "(d) licence '$1' passes"
    else bad "(d) licence '$1' passes" "exit $rc" "stdout: $out" "stderr: $err"; fi
  fi
}
ncn=0
for l in "Apache-2.0 licence" "MIT" "Apache-2.0" "BSD-3-Clause" "ISC licence since 2020" "ENCODEC-compatible MIT" \
         "Apache License 2.0" "CC0-1.0" "since 2024 licence"; do nc_check "$l" pass; done
for l in "CC-BY-NC-4.0" "CC BY-NC-SA 4.0" "NC" "Non-Commercial" "non-commercial research" "NonCommercial" \
         "Non Commercial" "non_commercial" "Creative Commons Attribution-NonCommercial"; do nc_check "$l" fail; done

# An NC licence passes only with an owner exception: manifest fields and an OWNER EXCEPTION line.
exc_entry='{"id":"t","kind":"sfx","status":"installed","env":"envs/x","size_gb":0.1,"invoke":"ms run x","install":"x","verified":false,"license":"MIT code; CC-BY-NC-4.0 docs","license_source":"docs/licenses/t.txt","license_exception":{"approved_by":"owner","date":"2026-11-26","scope":"own films"}}'
TKE="$(mk_toolkit exc_ok "$(manifest "$exc_entry")")"; mkdir -p "$TKE/docs/licenses"
printf 'LICENSE: x\nOWNER EXCEPTION: own films only\n' > "$TKE/docs/licenses/t.txt"
run "$TKE/bin/ms" doctor
assert_line "(d) NC licence with a complete owner exception passes" "ok license:t"
TKE="$(mk_toolkit exc_noline "$(manifest "$exc_entry")")"; mkdir -p "$TKE/docs/licenses"
printf 'LICENSE: x\n' > "$TKE/docs/licenses/t.txt"
run "$TKE/bin/ms" doctor
assert_line "(d) NC licence whose evidence lacks the OWNER EXCEPTION line fails" "fail license:t"
TKE="$(mk_toolkit exc_noscope "$(manifest "${exc_entry/,\"scope\":\"own films\"/}")")"; mkdir -p "$TKE/docs/licenses"
printf 'OWNER EXCEPTION: x\n' > "$TKE/docs/licenses/t.txt"
run "$TKE/bin/ms" doctor
assert_line "(d) NC licence exception without a scope fails" "fail license:t"

# ---------------------------------------------------------------- manifest shape
TKM="$(mk_toolkit badjson 'not json')"
run "$TKM/bin/ms" doctor
assert_rc "unparseable manifest.json exits 1" 1
assert_line "unparseable manifest.json prints fail manifest" "fail manifest"

TKM="$(mk_toolkit badkind "$(manifest '{"id":"x","kind":"toaster","status":"available"}')")"
run "$TKM/bin/ms" doctor
assert_line "unknown kind prints fail manifest" "fail manifest"

TKM="$(mk_toolkit dupid "$(manifest "$(tool d available)" "$(tool d available)")")"
run "$TKM/bin/ms" doctor
assert_line "duplicate id prints fail manifest" "fail manifest"

run node -e 'const m=JSON.parse(require("fs").readFileSync(process.argv[1],"utf8")); process.exit(Array.isArray(m.tools)?0:1)' "$ROOT/manifest.json"
assert_rc "committed manifest.json is JSON with a tools array" 0

# ---------------------------------------------------------------- (e) size
run "$MS" size
assert_rc "(e) ms size exits 0" 0
assert_out_matches "(e) ms size prints a number" '^[0-9]+(\.[0-9]+)?$'

TKS="$(mk_toolkit size_models)"
mkdir -p "$TKS/models"
dd if=/dev/zero of="$TKS/models/blob" bs=1048576 count=8 2>/dev/null
run "$TKS/bin/ms" size
if awk -v s="$out" 'BEGIN { exit !(s >= 0.0078 && s <= 0.0100) }'; then ok "ms size counts models/ (8 MiB reads as ~0.008 GB)"
else bad "ms size counts models/ (8 MiB reads as ~0.008 GB)" "got: $out"; fi

TKS="$(mk_toolkit size_outside)"
dd if=/dev/zero of="$TKS/bin/pad" bs=1048576 count=8 2>/dev/null
run "$TKS/bin/ms" size
if awk -v s="$out" 'BEGIN { exit !(s == 0) }'; then ok "ms size ignores files outside envs/ models/ cache/"
else bad "ms size ignores files outside envs/ models/ cache/" "got: $out"; fi

# ---------------------------------------------------------------- (f) ms run env
run "$MS" run env
assert_rc "(f) ms run env exits 0" 0
keep_cache_env
assert_line "(f) HF_HOME under the toolkit" "HF_HOME=$ROOT/models/hf"
assert_line "(f) TORCH_HOME under the toolkit" "TORCH_HOME=$ROOT/models/torch"
assert_line "(f) UV_CACHE_DIR under the toolkit" "UV_CACHE_DIR=$ROOT/cache/uv"
assert_line "(f) PLAYWRIGHT_BROWSERS_PATH under the toolkit" "PLAYWRIGHT_BROWSERS_PATH=$ROOT/models/playwright"
assert_line "(f) UV_PYTHON_INSTALL_DIR under the toolkit" "UV_PYTHON_INSTALL_DIR=$ROOT/cache/python"
assert_line "(f) npm_config_cache under the toolkit" "npm_config_cache=$ROOT/cache/npm"
assert_line "(f) uv only uses its own managed Python" "UV_PYTHON_PREFERENCE=only-managed"
assert_line "(f) uv python install writes no python3.x shim into ~/.local/bin" "UV_PYTHON_INSTALL_BIN=0"

run env HF_HOME=/elsewhere "$MS" run env
keep_cache_env
assert_line "a pre-set HF_HOME is overridden for children" "HF_HOME=$ROOT/models/hf"
assert_no_line "a pre-set HF_HOME does not survive" "HF_HOME=/elsewhere"

run env UV_PYTHON_PREFERENCE=system "$MS" run env
keep_cache_env
assert_line "a pre-set UV_PYTHON_PREFERENCE is overridden for children" "UV_PYTHON_PREFERENCE=only-managed"
assert_no_line "a pre-set UV_PYTHON_PREFERENCE does not survive" "UV_PYTHON_PREFERENCE=system"

run "$MS" run sh -c 'exit 7'
assert_rc "ms run passes the child's exit status through" 7
run "$MS" run printf '%s' 'a b'
assert_line "ms run passes arguments through untouched" "a b"
run "$MS" run
assert_rc "ms run with no command exits 2" 2

ln -s "$TK/bin/ms" "$TMP/ms-link"
run "$TMP/ms-link" run env
keep_cache_env
assert_line "MS_ROOT resolves through a symlink to bin/ms" "HF_HOME=$TK/models/hf"

# ---------------------------------------------------------------- list
TKI="$(mk_toolkit list "$(manifest "$(tool alpha installed MIT own)" "$(tool beta available)")")"
run "$TKI/bin/ms" list
assert_rc "ms list exits 0" 0
assert_out_matches "ms list shows installed entries" '^alpha +sfx +installed'
assert_out_matches "ms list shows available entries" '^beta +sfx +available'
run "$TKI/bin/ms" list --md
assert_rc "ms list --md exits 0" 0
assert_line "ms list --md prints a markdown header" "| id | kind | status | size_gb | license | verified | invoke |"
assert_out_matches "ms list --md prints a markdown row per tool" '^\| alpha \| sfx \| installed \| 0.1 \| MIT \|'
run "$TK/bin/ms" list --md
assert_rc "ms list --md on an empty manifest exits 0" 0
run "$TKI/bin/ms" list --bogus
assert_rc "ms list rejects unknown options with exit 2" 2

# ---------------------------------------------------------------- sfx
# The committed manifest registers the synth with its licence evidence.
run node -e '
  const t = JSON.parse(require("fs").readFileSync(process.argv[1], "utf8")).tools.find((x) => x.id === "sfx-synth");
  const ok = t && t.kind === "sfx" && t.status === "installed" && t.env === "envs/sfx" &&
    t.license_source === "own" && typeof t.size_gb === "number" && t.size_gb > 0 &&
    t.verified === "2026-11-17" && /^ms sfx /.test(t.invoke) && /uv venv/.test(t.install);
  process.exit(ok ? 0 : 1)' "$ROOT/manifest.json"
assert_rc "manifest.json registers sfx-synth (installed, own licence, measured size)" 0

# A toolkit without its envs/sfx says so instead of failing obscurely.
run "$TK/bin/ms" sfx tick --out "$TMP/none.wav"
assert_rc "ms sfx without envs/sfx exits 1" 1
assert_err_matches "ms sfx without envs/sfx names the missing environment" 'envs/sfx'

run "$MS" help
assert_out_matches "ms help lists sfx" '^  sfx '

# The remaining checks need the real environment (envs/ is git-ignored).
if [ -x "$ROOT/envs/sfx/bin/python" ]; then
  run "$MS" sfx tick --out "$TMP/tick.wav"
  assert_rc "ms sfx tick writes a file" 0
  if [ -s "$TMP/tick.wav" ] && [ "$(head -c4 "$TMP/tick.wav")" = RIFF ]; then ok "ms sfx tick output is a WAV file"
  else bad "ms sfx tick output is a WAV file" "missing, empty or not RIFF: $TMP/tick.wav"; fi

  run bash -c "cd '$TMP/elsewhere' && '$MS' sfx pop --out rel.wav --seed 3 --dur 0.2"
  assert_rc "ms sfx works from another directory with a relative --out" 0
  if [ -s "$TMP/elsewhere/rel.wav" ]; then ok "ms sfx writes a relative --out into the caller's cwd"
  else bad "ms sfx writes a relative --out into the caller's cwd" "missing: $TMP/elsewhere/rel.wav"; fi

  run "$MS" sfx kazoo --out "$TMP/kazoo.wav"
  assert_rc "ms sfx rejects an unknown preset with exit 2" 2

  # The toolkit owns its Python: the venv's interpreter must resolve to a
  # uv-managed Python under cache/python, never to a system or conda one.
  real_py="$(node -e 'console.log(require("fs").realpathSync(process.argv[1]))' "$ROOT/envs/sfx/bin/python" 2>/dev/null)"
  real_pydir="$(node -e 'console.log(require("fs").realpathSync(process.argv[1]))' "$ROOT/cache/python" 2>/dev/null)"
  # (an empty real_pydir must fail, not turn the pattern into "/?*")
  if [ -n "$real_pydir" ] && [ -n "$real_py" ] && [ "${real_py#"$real_pydir"/}" != "$real_py" ]; then
    ok "envs/sfx python is a managed Python under cache/python"
  else
    bad "envs/sfx python is a managed Python under cache/python" \
      "envs/sfx/bin/python resolves to: ${real_py:-<unresolvable>}" "cache/python resolves to: ${real_pydir:-<missing>}"
  fi
else
  echo "skip ms sfx end-to-end and managed-Python checks: $ROOT/envs/sfx is not installed"
fi

# ---------------------------------------------------------------- dispatcher
run "$MS" bogus
assert_rc "unknown subcommand exits 2" 2
assert_err_matches "unknown subcommand prints usage on stderr" '^usage: ms '
run "$MS"
assert_rc "ms with no arguments exits 2" 2
run "$MS" help
assert_rc "ms help exits 0" 0
assert_out_matches "ms help prints usage on stdout" '^usage: ms '

echo
echo "$passed passed, $failed failed"
[ "$failed" -eq 0 ]
