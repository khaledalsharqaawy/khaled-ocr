#!/usr/bin/env bash
# Runs the whole test suite and prints one line per test. Any failure is reported at the end.
cd "$(dirname "$0")/.." || exit 1
P=payload
IMG=/tmp/cap_win.png
[ -f "$IMG" ] || { echo "need an image at $IMG"; exit 1; }
export PATH="$PATH"
FAILED=""
run() {  # name, command...
  local name="$1"; shift
  local out rc
  out=$("$@" 2>&1); rc=$?
  if [ $rc -eq 0 ]; then
    echo "PASS  $name"
  else
    echo "FAIL  $name (exit $rc)"
    printf '%s\n' "$out" | tail -12 | sed 's/^/        /'
    FAILED="$FAILED $name"
  fi
}

T=$(mktemp -d); mkdir -p "$T/k"
export OCR_CONF="$T/c" OCR_CACHE="$T/k"

run "session detection"           python3 tests/env_test.py
run "keybindings (real gsettings)" python3 tests/keys_test.py
run "Wayland capture + clipboard"  dbus-run-session -- python3 tests/wayland_test.py
run "cancel while the permission window is open" dbus-run-session -- python3 tests/cancel_portal_test.py
run "Gemini request shape"         python3 tests/gemini_mock.py "$IMG"
run "voice + AI OCR"               python3 tests/voice_test.py "$IMG"
run "model health"                 python3 tests/health_test.py
run "key change + TTS quota"       python3 tests/key_test.py
run "cancel everything"            python3 tests/cancel_test.py "$IMG"
run "never silent"                 python3 tests/silent_test.py "$IMG"
run "streaming latency"            python3 tests/stream_test.py "$IMG"
run "hard deadlines"               python3 tests/hard_test.py
run "local Arabic OCR"             env OCR_TESSDATA="${OCR_TESSDATA:-/tmp/tessbest}" python3 tests/local_ocr_test.py

echo
if [ -n "$FAILED" ]; then echo "SOME FAILED:$FAILED"; exit 1; fi
echo "ALL OK"
