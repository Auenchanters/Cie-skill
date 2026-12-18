#!/bin/bash
# Usage: run_c.sh prog.c [input.txt]
# Compiles with strict flags (standard C, no '$' extension), prints every compiler/linker diagnostic,
# then runs with a 2-second timeout (exit 124 = infinite loop) and optional stdin file.
set -u
if [ $# -lt 1 ] || [ $# -gt 2 ]; then
  echo "Usage: $0 prog.c [input.txt]" >&2
  exit 2
fi
SRC="$1"
IN="${2:-/dev/null}"
[[ "$SRC" == -* ]] && SRC="./$SRC"
[[ "$IN" != "/dev/null" && "$IN" == -* ]] && IN="./$IN"
if [ ! -f "$SRC" ]; then
  echo "Source file not found: $SRC" >&2
  exit 2
fi
if [ "$IN" != "/dev/null" ] && [ ! -f "$IN" ]; then
  echo "Input file not found: $IN" >&2
  exit 2
fi
FLAGS=(-Wall -Wextra -std=c11 -pedantic -fno-dollars-in-identifiers)
if command -v gcc >/dev/null 2>&1; then
  CC="gcc"
elif command -v clang >/dev/null 2>&1; then
  CC="clang"
else
  echo "No C compiler (gcc or clang) found in PATH." >&2
  exit 2
fi
WORK="$(mktemp -d "${TMPDIR:-/tmp}/run_c.XXXXXX")" || exit 2
trap 'rm -rf "$WORK"' EXIT
BIN="$WORK/a.out"
LOG="$WORK/compile.log"
echo "== diagnostics ($CC ${FLAGS[*]})"
cc_rc=0
"$CC" "${FLAGS[@]}" "$SRC" -o "$BIN" -lm >"$LOG" 2>&1 || cc_rc=$?
if [ -s "$LOG" ]; then
  cat "$LOG"
else
  echo "(none)"
fi
if [ "$cc_rc" -ne 0 ] || [ ! -x "$BIN" ] || [ ! -s "$BIN" ]; then
  echo "== did not compile (exit code: $cc_rc)"
  echo "Reminder: the compiler accepting code does not make it correct for the exam; answer by the C standard/textbook rule."
  exit 1
fi
echo "== output"
if command -v timeout >/dev/null 2>&1; then
  timeout 2 "$BIN" < "$IN"; rc=$?
else
  "$BIN" < "$IN"; rc=$?
fi
echo
echo "== exit code: $rc$( [ "$rc" -eq 124 ] && echo ' (timed out: infinite loop?)' )$( [ "$rc" -eq 136 ] && echo ' (SIGFPE: division by zero?)' )"
echo "Reminder: the compiler accepting code does not make it correct for the exam; answer by the C standard/textbook rule."
