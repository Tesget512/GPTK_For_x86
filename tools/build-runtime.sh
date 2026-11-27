#!/bin/sh
# build-runtime.sh: Build all D3DMetal-x86 runtime targets + all 8 Wine builtin .postproc targets,
# verify Mach-O x86_64 / PE32+ x86-64 / "Wine builtin DLL" markers / ad-hoc codesign,
# and optionally stage, sync an isolated test runner, or deploy to a CrossOver bottle overlay.
set -eu

REPO_ROOT=$(cd "$(dirname "$0")/.." && pwd)
SYS_PATH="/usr/bin:/bin:/usr/sbin:/sbin"
TOOLCHAIN_PATH="$REPO_ROOT/toolchains/llvm-mingw-20260908-ucrt-macos-universal/bin:$REPO_ROOT/toolchains/wine/bin:$REPO_ROOT/toolchains/venv/bin:/usr/local/bin:$SYS_PATH"

BUILD_DIR="$REPO_ROOT/engine/mullion/build-x86_64"
MESON_SRC="$REPO_ROOT/engine/mullion"
CROSS_FILE="$MESON_SRC/build-win64.txt"
LLVM_PATH="$REPO_ROOT/toolchains/llvm-darwin"
WINE_PATH="$REPO_ROOT/toolchains/wine"
PREFIX_PATH="$REPO_ROOT/build/install-x86"
STAGE_DIR="$REPO_ROOT/build/runtime"
SYNC_RUNNER=""
DEPLOY_CROSSOVER=""
OVERLAY_ROOT=""
ALLOW_FORMAL_BOTTLE=0
SKIP_BUILD=0
RECONFIGURE=0
EXTRA_TARGETS=""

usage() {
  cat <<'EOF'
Usage: build-runtime.sh [options] [-- extra_ninja_targets...]

Options:
  --build-dir <path>         Meson/Ninja build directory (default: engine/mullion/build-x86_64)
  --reconfigure              Wipe and re-run meson setup before building
  --stage-dir <path>         Stage verified x86_64-windows/*.dll + x86_64-unix/winemetal.so (default: build/runtime)
  --no-stage                 Skip staging outputs to build/runtime
  --sync-runner <path>       Sync verified runtime DLLs/SO into an isolated test runner (wine/ + prefix/)
  --deploy-crossover <path>  Run gptk-x86 install --crossover <bottle> --runtime-dir <stage-dir>
  --overlay-root <path>      Explicit CX_ROOT overlay directory for --deploy-crossover
  --allow-formal-bottle      Explicitly allow deploying to the formal Steam CrossOver bottle
  --skip-build               Skip ninja compile/postproc and only verify/stage/deploy existing outputs
  -h, --help                 Show this help text
EOF
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --build-dir)
      [ "$#" -ge 2 ] || { echo "build-runtime: --build-dir requires an argument" >&2; exit 2; }
      BUILD_DIR=$2
      shift 2
      ;;
    --reconfigure)
      RECONFIGURE=1
      shift
      ;;
    --stage-dir)
      [ "$#" -ge 2 ] || { echo "build-runtime: --stage-dir requires an argument" >&2; exit 2; }
      STAGE_DIR=$2
      shift 2
      ;;
    --no-stage)
      STAGE_DIR=""
      shift
      ;;
    --sync-runner)
      [ "$#" -ge 2 ] || { echo "build-runtime: --sync-runner requires an argument" >&2; exit 2; }
      SYNC_RUNNER=$2
      shift 2
      ;;
    --deploy-crossover)
      [ "$#" -ge 2 ] || { echo "build-runtime: --deploy-crossover requires an argument" >&2; exit 2; }
      DEPLOY_CROSSOVER=$2
      shift 2
      ;;
    --overlay-root)
      [ "$#" -ge 2 ] || { echo "build-runtime: --overlay-root requires an argument" >&2; exit 2; }
      OVERLAY_ROOT=$2
      shift 2
      ;;
    --allow-formal-bottle)
      ALLOW_FORMAL_BOTTLE=1
      shift
      ;;
    --skip-build)
      SKIP_BUILD=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    --)
      shift
      while [ "$#" -gt 0 ]; do
        EXTRA_TARGETS="$EXTRA_TARGETS $1"
        shift
      done
      ;;
    *)
      echo "build-runtime: unknown option: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

abs_path() {
  PATH="$SYS_PATH" /usr/bin/python3 -c 'import os,sys; print(os.path.realpath(os.path.expanduser(sys.argv[1])))' "$1"
}

BUILD_DIR=$(abs_path "$BUILD_DIR")
if [ "$SKIP_BUILD" -eq 1 ] && [ ! -d "$BUILD_DIR" ]; then
  echo "build-runtime: missing build dir: $BUILD_DIR" >&2
  exit 1
fi

needs_meson_setup() {
  bdir=$1
  msrc=$(abs_path "$2")
  [ "$RECONFIGURE" -eq 1 ] && return 0
  [ -f "$bdir/build.ninja" ] || return 0
  [ -f "$bdir/meson-info/meson-info.json" ] || return 0
  PATH="$SYS_PATH" /usr/bin/python3 -c '
import json, os, sys
bdir, msrc = os.path.realpath(sys.argv[1]), os.path.realpath(sys.argv[2])
try:
    with open(os.path.join(bdir, "meson-info", "meson-info.json"), encoding="utf-8") as fh:
        info = json.load(fh)
    dirs = info.get("directories", {})
    if os.path.realpath(dirs.get("source", "")) != msrc:
        sys.exit(0)
    if os.path.realpath(dirs.get("build", "")) != bdir:
        sys.exit(0)
    with open(os.path.join(bdir, "build.ninja"), encoding="utf-8", errors="replace") as fh:
        ninja_head = fh.read(65536)
    if msrc not in ninja_head:
        sys.exit(0)
except Exception:
    sys.exit(0)
sys.exit(1)
' "$bdir" "$msrc"
}

run_meson_setup() {
  bdir=$1
  msrc=$(abs_path "$MESON_SRC")
  case "$bdir" in
    "/"|"$REPO_ROOT"|"$msrc")
      echo "build-runtime: refusing to wipe unsafe build dir: $bdir" >&2
      exit 1
      ;;
    "$REPO_ROOT"/*) ;;
    *)
      echo "build-runtime: refusing to wipe build dir outside repo root: $bdir" >&2
      exit 1
      ;;
  esac
  MESON_BIN=$(PATH="$TOOLCHAIN_PATH" command -v meson || true)
  [ -n "$MESON_BIN" ] || { echo "build-runtime: meson not found on toolchain PATH" >&2; exit 1; }
  [ -f "$CROSS_FILE" ] || { echo "build-runtime: missing cross file: $CROSS_FILE" >&2; exit 1; }
  [ -d "$LLVM_PATH" ] || { echo "build-runtime: missing native LLVM path: $LLVM_PATH" >&2; exit 1; }
  [ -d "$WINE_PATH" ] || { echo "build-runtime: missing wine install path: $WINE_PATH" >&2; exit 1; }
  echo "[build-runtime] Configuring Meson build dir $bdir from $msrc..."
  rm -rf "$bdir"
  PATH="$TOOLCHAIN_PATH" "$MESON_BIN" setup "$bdir" "$msrc" \
    --cross-file="$CROSS_FILE" \
    -Denable_nvapi=true \
    -Denable_nvngx=true \
    -Denable_d3d12=true \
    -Denable_tests=true \
    -Dnative_llvm_path="$LLVM_PATH" \
    -Dwine_install_path="$WINE_PATH" \
    -Dprefix="$PREFIX_PATH" \
    -Dbuildtype=debugoptimized
}

RUNTIME_DLL_RELS="
src/d3d10/d3d10core.dll
src/d3d11/d3d11.dll
src/d3d12/d3d12.dll
src/d3d12/d3d12core.dll
src/dxgi/dxgi.dll
src/nvapi/nvapi64.dll
src/nvngx/nvngx.dll
src/winemetal/winemetal.dll
"

RUNTIME_DLL_NAMES="d3d10core.dll d3d11.dll d3d12.dll d3d12core.dll dxgi.dll nvapi64.dll nvngx.dll winemetal.dll"
UNIX_SO_REL="src/winemetal/unix/winemetal.so"

verify_unix_so() {
  so_path=$1
  [ -s "$so_path" ] || { echo "build-runtime: missing or empty $so_path" >&2; exit 1; }
  so_desc=$(PATH="$SYS_PATH" /usr/bin/file "$so_path")
  case "$so_desc" in
    *"Mach-O 64-bit"*"x86_64"*) ;;
    *) echo "build-runtime: unexpected architecture for $so_path: $so_desc" >&2; exit 1 ;;
  esac
  PATH="$SYS_PATH" /usr/bin/codesign --verify --strict "$so_path" 2>/dev/null || {
    echo "build-runtime: codesign verify failed for $so_path" >&2
    exit 1
  }
}

verify_builtin_dll() {
  dll_path=$1
  [ -s "$dll_path" ] || { echo "build-runtime: missing or empty $dll_path" >&2; exit 1; }
  dll_desc=$(PATH="$SYS_PATH" /usr/bin/file "$dll_path")
  case "$dll_desc" in
    *"PE32+"*"x86-64"*) ;;
    *) echo "build-runtime: unexpected PE type for $dll_path: $dll_desc" >&2; exit 1 ;;
  esac
  if ! /usr/bin/grep -qa "Wine builtin DLL" "$dll_path"; then
    echo "build-runtime: FATAL: $dll_path is missing 'Wine builtin DLL' marker (.postproc skipped or overwritten)!" >&2
    exit 1
  fi
}

sign_and_verify_build_outputs() {
  bdir=$1
  so_path="$bdir/$UNIX_SO_REL"
  [ -s "$so_path" ] || { echo "build-runtime: missing built $so_path" >&2; exit 1; }
  PATH="$SYS_PATH" /usr/bin/codesign --force -s - "$so_path" >/dev/null
  verify_unix_so "$so_path"
  for rel in $RUNTIME_DLL_RELS; do
    verify_builtin_dll "$bdir/$rel"
  done
}

if [ "$SKIP_BUILD" -eq 0 ]; then
  if needs_meson_setup "$BUILD_DIR" "$MESON_SRC"; then
    run_meson_setup "$BUILD_DIR"
  fi
  NINJA_BIN=$(PATH="$TOOLCHAIN_PATH" command -v ninja || true)
  [ -n "$NINJA_BIN" ] || { echo "build-runtime: ninja not found on toolchain PATH" >&2; exit 1; }
  BUILD_TARGETS="$UNIX_SO_REL"
  for rel in $RUNTIME_DLL_RELS; do
    BUILD_TARGETS="$BUILD_TARGETS $rel ${rel}.postproc"
  done
  if [ -n "$EXTRA_TARGETS" ]; then
    BUILD_TARGETS="$BUILD_TARGETS $EXTRA_TARGETS"
  fi
  echo "[build-runtime] Building winemetal.so + 8 DLLs + 8 .postproc targets in $BUILD_DIR..."
  # shellcheck disable=SC2086
  PATH="$TOOLCHAIN_PATH" "$NINJA_BIN" -C "$BUILD_DIR" $BUILD_TARGETS
fi

echo "[build-runtime] Verifying build outputs (Mach-O x86_64, codesign, PE32+, Wine builtin DLL x8)..."
sign_and_verify_build_outputs "$BUILD_DIR"

if [ -n "$STAGE_DIR" ]; then
  STAGE_DIR=$(abs_path "$STAGE_DIR")
  mkdir -p "$STAGE_DIR/x86_64-windows" "$STAGE_DIR/x86_64-unix"
  cp -p "$BUILD_DIR/$UNIX_SO_REL" "$STAGE_DIR/x86_64-unix/winemetal.so"
  PATH="$SYS_PATH" /usr/bin/codesign --force -s - "$STAGE_DIR/x86_64-unix/winemetal.so" >/dev/null
  verify_unix_so "$STAGE_DIR/x86_64-unix/winemetal.so"

  for rel in $RUNTIME_DLL_RELS; do
    name=$(basename "$rel")
    cp -p "$BUILD_DIR/$rel" "$STAGE_DIR/x86_64-windows/$name"
    verify_builtin_dll "$STAGE_DIR/x86_64-windows/$name"
  done

  (
    cd "$STAGE_DIR"
    /usr/bin/shasum -a 256 \
      x86_64-unix/winemetal.so \
      x86_64-windows/d3d10core.dll \
      x86_64-windows/d3d11.dll \
      x86_64-windows/d3d12.dll \
      x86_64-windows/d3d12core.dll \
      x86_64-windows/dxgi.dll \
      x86_64-windows/nvapi64.dll \
      x86_64-windows/nvngx.dll \
      x86_64-windows/winemetal.dll > runtime-sha256.txt
    /usr/bin/shasum -a 256 -c runtime-sha256.txt >/dev/null
  )
  echo "[build-runtime] Staged & verified runtime in $STAGE_DIR ($STAGE_DIR/runtime-sha256.txt)"
fi

if [ -n "$SYNC_RUNNER" ]; then
  SYNC_RUNNER=$(abs_path "$SYNC_RUNNER")
  WIN_DST="$SYNC_RUNNER/wine/lib/wine/x86_64-windows"
  UNIX_DST="$SYNC_RUNNER/wine/lib/wine/x86_64-unix"
  SYS32_DST="$SYNC_RUNNER/prefix/drive_c/windows/system32"
  [ -d "$WIN_DST" ] && [ -d "$UNIX_DST" ] && [ -d "$SYS32_DST" ] || {
    echo "build-runtime: invalid runner layout at $SYNC_RUNNER (expected wine/lib/wine/* and prefix/drive_c/windows/system32)" >&2
    exit 1
  }

  cp -p "$BUILD_DIR/$UNIX_SO_REL" "$UNIX_DST/winemetal.so"
  PATH="$SYS_PATH" /usr/bin/codesign --force -s - "$UNIX_DST/winemetal.so" >/dev/null
  verify_unix_so "$UNIX_DST/winemetal.so"

  for rel in $RUNTIME_DLL_RELS; do
    name=$(basename "$rel")
    cp -p "$BUILD_DIR/$rel" "$WIN_DST/$name"
    cp -p "$BUILD_DIR/$rel" "$SYS32_DST/$name"
    verify_builtin_dll "$WIN_DST/$name"
    verify_builtin_dll "$SYS32_DST/$name"
  done

  {
    /usr/bin/shasum -a 256 "$UNIX_DST/winemetal.so"
    for name in $RUNTIME_DLL_NAMES; do
      /usr/bin/shasum -a 256 "$WIN_DST/$name"
      /usr/bin/shasum -a 256 "$SYS32_DST/$name"
    done
  } > "$SYNC_RUNNER/runtime-sha256.txt"
  /usr/bin/shasum -a 256 -c "$SYNC_RUNNER/runtime-sha256.txt" >/dev/null
  echo "[build-runtime] Synced & verified runner at $SYNC_RUNNER"
fi

if [ -n "$DEPLOY_CROSSOVER" ]; then
  [ -n "$STAGE_DIR" ] || { echo "build-runtime: --deploy-crossover requires --stage-dir" >&2; exit 2; }
  BOTTLE_ABS=$(abs_path "$DEPLOY_CROSSOVER")
  FORMAL_BOTTLE_ABS=$(abs_path "$HOME/Library/Application Support/CrossOver/Bottles/Steam" 2>/dev/null || printf '%s' "$HOME/Library/Application Support/CrossOver/Bottles/Steam")
  if [ "$BOTTLE_ABS" = "$FORMAL_BOTTLE_ABS" ] && [ "$ALLOW_FORMAL_BOTTLE" -ne 1 ]; then
    echo "build-runtime: refusing to modify formal Steam bottle '$BOTTLE_ABS' without --allow-formal-bottle" >&2
    exit 1
  fi
  [ -f "$BOTTLE_ABS/cxbottle.conf" ] || { echo "build-runtime: missing cxbottle.conf in bottle '$BOTTLE_ABS'" >&2; exit 1; }

  if [ -z "$OVERLAY_ROOT" ]; then
    OVERLAY_ROOT=$(PATH="$SYS_PATH" /usr/bin/python3 -c '
import re, sys
from pathlib import Path
conf = Path(sys.argv[1]) / "cxbottle.conf"
for line in conf.read_text(encoding="utf-8", errors="replace").splitlines():
    m = re.match(r"^\s*\"CX_ROOT\"\s*=\s*\"((?:[^\"\\\\]|\\\\.)*)\"", line)
    if m:
        cx = Path(m.group(1).replace("\\\\", "\\"))
        if (cx / "gptk-x86-manifest.json").is_file():
            print(str(cx))
            break
' "$BOTTLE_ABS")
  fi

  echo "[build-runtime] Deploying runtime $STAGE_DIR to CrossOver bottle $BOTTLE_ABS..."
  if [ -n "$OVERLAY_ROOT" ]; then
    OVERLAY_ROOT=$(abs_path "$OVERLAY_ROOT")
    PATH="$SYS_PATH" /usr/bin/python3 "$REPO_ROOT/tools/gptk-x86/gptk-x86" install \
      --crossover "$BOTTLE_ABS" --runtime-dir "$STAGE_DIR" --overlay-root "$OVERLAY_ROOT"
  else
    PATH="$SYS_PATH" /usr/bin/python3 "$REPO_ROOT/tools/gptk-x86/gptk-x86" install \
      --crossover "$BOTTLE_ABS" --runtime-dir "$STAGE_DIR"
  fi
fi

echo "[build-runtime] OK (all 8 builtin DLLs + winemetal.so verified)."
