#!/bin/sh
# package-release.sh: Build reproducible D3DMetal-x86 / GPTK-x86 release directory and tarball.
set -eu

REPO_ROOT=$(cd "$(dirname "$0")/.." && pwd)
MULLION_SRC="$REPO_ROOT/engine/mullion"
MULLION_BUILD="$MULLION_SRC/build-x86_64"
TOOLS_DIR="$REPO_ROOT/tools/gptk-x86"
DOC_GUIDE="$REPO_ROOT/docs/GPTK_X86_GUIDE.md"

SYS_PATH="/usr/bin:/bin:/usr/sbin:/sbin"
export PATH="$REPO_ROOT/toolchains/llvm-mingw-20260908-ucrt-macos-universal/bin:$REPO_ROOT/toolchains/wine/bin:$REPO_ROOT/toolchains/venv/bin:$PATH"

[ -d "$MULLION_BUILD" ] || { echo "package-release: missing build dir $MULLION_BUILD" >&2; exit 1; }
[ -f "$DOC_GUIDE" ] || { echo "package-release: missing guide $DOC_GUIDE" >&2; exit 1; }

if [ -n "${RELEASE_VERSION:-}" ]; then
  VER="$RELEASE_VERSION"
else
  SHORT_SHA=$(git -C "$MULLION_SRC" rev-parse --short HEAD 2>/dev/null || echo "unknown")
  if DESCR=$(git -C "$MULLION_SRC" describe --tags --match 'v*' --dirty 2>/dev/null); then
    case "$DESCR" in
      *-*)
        VER="v0.1.0-preview-${SHORT_SHA}"
        ;;
      *)
        VER="$DESCR"
        ;;
    esac
  else
    VER="v0.1.0-preview-${SHORT_SHA}"
  fi
fi
VER_SAFE=$(printf "%s" "$VER" | tr '/' '_')
PKG_NAME="D3DMetal-x86-${VER_SAFE}-macos-x86_64"
DIST_ROOT="$REPO_ROOT/build/dist"
PKG_DIR="$DIST_ROOT/$PKG_NAME"
TAR_PATH="$DIST_ROOT/${PKG_NAME}.tar.gz"
TMP_STAGE=$(mktemp -d "${TMPDIR:-/tmp}/d3dmetal-x86-stage.XXXXXX")
trap 'rm -rf "$TMP_STAGE"' EXIT

mkdir -p "$DIST_ROOT" "$TOOLS_DIR/bin"

echo "[1/6] Building Steam wrapper and WoW64 probe..."
"$REPO_ROOT/tools/build-steam-tools.sh" "$REPO_ROOT/build/tools/steam"

echo "[2/6] Compiling gptk-x86-doctor (x86_64)..."
PATH="$SYS_PATH" xcrun -sdk macosx clang -Wall -Wextra -Werror -O2 -arch x86_64 -fobjc-arc \
  -framework Foundation -framework Metal -framework MetalFX -framework IOKit -framework CoreFoundation \
  "$TOOLS_DIR/src/gptk_x86_doctor.m" \
  -o "$TOOLS_DIR/bin/gptk-x86-doctor"
PATH="$SYS_PATH" codesign --force -s - "$TOOLS_DIR/bin/gptk-x86-doctor"

echo "[3/6] Staging verified D3DMetal-x86 runtime via build-runtime.sh..."
"$REPO_ROOT/tools/build-runtime.sh" --skip-build --build-dir "$MULLION_BUILD" --stage-dir "$TMP_STAGE/runtime"

UNIX_SO="$TMP_STAGE/runtime/x86_64-unix/winemetal.so"
WIN_DIR="$TMP_STAGE/runtime/x86_64-windows"
[ -f "$UNIX_SO" ] && [ -f "$WIN_DIR/d3d12.dll" ] || {
  echo "package-release: failed to locate staged winemetal.so / d3d12.dll in $TMP_STAGE/runtime" >&2
  exit 1
}

echo "[4/6] Verifying binary formats (Mach-O x86_64 + PE32+)..."
SO_DESC=$(file "$UNIX_SO")
case "$SO_DESC" in
  *"Mach-O 64-bit"*"x86_64"*) ;;
  *) echo "package-release: unexpected winemetal.so type: $SO_DESC" >&2; exit 1 ;;
esac

DLL_LIST="d3d10core.dll d3d11.dll d3d12.dll d3d12core.dll dxgi.dll nvapi64.dll nvngx.dll winemetal.dll"
for dll in $DLL_LIST; do
  [ -f "$WIN_DIR/$dll" ] || { echo "package-release: missing $dll" >&2; exit 1; }
  D_DESC=$(file "$WIN_DIR/$dll")
  case "$D_DESC" in
    *"PE32+"*"x86-64"*) ;;
    *) echo "package-release: unexpected $dll type: $D_DESC" >&2; exit 1 ;;
  esac
  if ! /usr/bin/grep -qa "Wine builtin DLL" "$WIN_DIR/$dll"; then
    echo "package-release: $dll is missing 'Wine builtin DLL' marker (run tools/build-runtime.sh first)" >&2
    exit 1
  fi
done

echo "[5/6] Assembling $PKG_DIR..."
rm -rf "$PKG_DIR"
mkdir -p "$PKG_DIR/bin" "$PKG_DIR/bin/port86_core" "$PKG_DIR/bin/steam-wrapper" "$PKG_DIR/lib/x86_64-windows" "$PKG_DIR/lib/x86_64-unix" "$PKG_DIR/share"

cp -p "$TOOLS_DIR/gptk-x86" "$PKG_DIR/bin/gptk-x86"
cp -p "$TOOLS_DIR/gameportingtoolkit-x86" "$PKG_DIR/bin/gameportingtoolkit-x86"
cp -p "$TOOLS_DIR/bin/gptk-x86-doctor" "$PKG_DIR/bin/gptk-x86-doctor"
find "$TOOLS_DIR/port86_core" -maxdepth 1 -type f -name '*.py' \
  -exec cp -p {} "$PKG_DIR/bin/port86_core/" \;
cp -p "$REPO_ROOT/build/tools/steam/steamwebhelper-wrapper32.exe" "$PKG_DIR/bin/steam-wrapper/"
cp -p "$REPO_ROOT/build/tools/steam/steamwebhelper-wrapper64.exe" "$PKG_DIR/bin/steam-wrapper/"
cp -p "$REPO_ROOT/build/tools/steam/winmm-proxy32.dll" "$PKG_DIR/bin/steam-wrapper/"
cp -p "$REPO_ROOT/build/tools/steam/winmm-proxy64.dll" "$PKG_DIR/bin/steam-wrapper/"
cp -p "$REPO_ROOT/build/tools/steam/port86-wow64-probe32.exe" "$PKG_DIR/bin/steam-wrapper/"
chmod 755 "$PKG_DIR/bin/gptk-x86" "$PKG_DIR/bin/gameportingtoolkit-x86" "$PKG_DIR/bin/gptk-x86-doctor"

for dll in $DLL_LIST; do
  cp -p "$WIN_DIR/$dll" "$PKG_DIR/lib/x86_64-windows/$dll"
done
cp -p "$UNIX_SO" "$PKG_DIR/lib/x86_64-unix/winemetal.so"

cp -p "$MULLION_SRC/mullion.conf" "$PKG_DIR/share/mullion.conf.example"
cp -p "$MULLION_SRC/LICENSE" "$PKG_DIR/share/LICENSE"
cp -p "$DOC_GUIDE" "$PKG_DIR/share/README.md"

PATH="$SYS_PATH" codesign --force -s - "$PKG_DIR/bin/gptk-x86-doctor"
PATH="$SYS_PATH" codesign --force -s - "$PKG_DIR/lib/x86_64-unix/winemetal.so"
PATH="$SYS_PATH" codesign --verify --strict "$PKG_DIR/bin/gptk-x86-doctor"
PATH="$SYS_PATH" codesign --verify --strict "$PKG_DIR/lib/x86_64-unix/winemetal.so"

ln -sfn "$PKG_NAME" "$DIST_ROOT/D3DMetal-x86-latest"

echo "[6/6] Writing SHA256SUMS.txt and creating tarball..."
(
  cd "$PKG_DIR"
  find bin lib share -type f | LC_ALL=C sort | xargs shasum -a 256 > SHA256SUMS.txt
  shasum -a 256 -c SHA256SUMS.txt >/dev/null
)

COPYFILE_DISABLE=1 tar -C "$DIST_ROOT" -czf "$TAR_PATH" "$PKG_NAME"
(
  cd "$DIST_ROOT"
  shasum -a 256 "${PKG_NAME}.tar.gz" > "${PKG_NAME}.tar.gz.sha256"
)

echo "Package Ready:"
echo "  Dir     : $PKG_DIR"
echo "  Symlink : $DIST_ROOT/D3DMetal-x86-latest"
echo "  Tarball : $TAR_PATH"
echo "  SHA256  : $(cat "${TAR_PATH}.sha256")"
