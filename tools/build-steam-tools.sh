#!/bin/sh
set -eu

ROOT=$(cd "$(dirname "$0")/.." && pwd)
OUT=${1:-"$ROOT/build/tools/steam"}
TOOLCHAIN="$ROOT/toolchains/llvm-mingw-20260908-ucrt-macos-universal/bin"

mkdir -p "$OUT"

COMMON="-std=c11 -Os -Wall -Wextra -Werror -DUNICODE -D_UNICODE"

"$TOOLCHAIN/i686-w64-mingw32-gcc" $COMMON -municode -mwindows \
  "$ROOT/tools/helpers/steamwebhelper-wrapper.c" \
  -o "$OUT/steamwebhelper-wrapper32.exe" -lshell32

"$TOOLCHAIN/x86_64-w64-mingw32-gcc" $COMMON -municode -mwindows \
  "$ROOT/tools/helpers/steamwebhelper-wrapper.c" \
  -o "$OUT/steamwebhelper-wrapper64.exe" -lshell32

"$TOOLCHAIN/i686-w64-mingw32-gcc" $COMMON -municode -mconsole \
  "$ROOT/tools/helpers/port86-wow64-probe.c" \
  -o "$OUT/port86-wow64-probe32.exe"

"$TOOLCHAIN/x86_64-w64-mingw32-gcc" $COMMON -shared \
  "$ROOT/tools/helpers/winmm_proxy.c" \
  "$ROOT/tools/helpers/winmm_proxy.def" \
  -o "$OUT/winmm-proxy64.dll" -Wl,--no-insert-timestamp

"$TOOLCHAIN/i686-w64-mingw32-gcc" $COMMON -shared \
  "$ROOT/tools/helpers/winmm_proxy.c" \
  "$ROOT/tools/helpers/winmm_proxy.def" \
  -o "$OUT/winmm-proxy32.dll" -Wl,--no-insert-timestamp

"$TOOLCHAIN/x86_64-w64-mingw32-gcc" $COMMON -municode -mconsole \
  "$ROOT/tools/helpers/winmm_proxy_probe.c" \
  -o "$OUT/winmm-proxy-probe64.exe" -lwinmm

"$TOOLCHAIN/i686-w64-mingw32-gcc" $COMMON -municode -mconsole \
  "$ROOT/tools/helpers/winmm_proxy_probe.c" \
  -o "$OUT/winmm-proxy-probe32.exe" -lwinmm

printf '%s\n' "Built Steam tools in $OUT"
