#!/bin/sh
# build-app.sh: Build self-contained Port86.app + zip archive in build/dist/.
set -eu

REPO_ROOT=$(cd "$(dirname "$0")/.." && pwd)
MULLION_SRC="$REPO_ROOT/engine/mullion"
APP_SRC="${PORT86_DIR:-}"
TOOLS_DIR="$REPO_ROOT/tools/gptk-x86"
DIST_ROOT="$REPO_ROOT/build/dist"
DOC_GUIDE="$REPO_ROOT/docs/GPTK_X86_GUIDE.md"

RUNTIME_DIR=""
CANDIDATE=""
while [ $# -gt 0 ]; do
  case "$1" in
    --port86-dir)
      [ $# -ge 2 ] || { echo "build-app: --port86-dir requires a path" >&2; exit 2; }
      APP_SRC="$2"
      shift 2
      ;;
    --runtime-dir)
      [ $# -ge 2 ] || { echo "build-app: --runtime-dir requires a path" >&2; exit 2; }
      RUNTIME_DIR="$2"
      shift 2
      ;;
    --candidate)
      [ $# -ge 2 ] || { echo "build-app: --candidate requires a label" >&2; exit 2; }
      case "$2" in
        ''|[!a-z0-9]*|*[!a-z0-9-]*)
          echo "build-app: invalid candidate label '$2'" >&2
          exit 2
          ;;
      esac
      CANDIDATE="$2"
      shift 2
      ;;
    *)
      echo "build-app: unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

if [ -z "$APP_SRC" ]; then
  for cand in \
    "$REPO_ROOT/../Port86" \
    "$REPO_ROOT/apps/Port86"
  do
    if [ -f "$cand/Package.swift" ]; then
      APP_SRC="$cand"
      break
    fi
  done
fi

if [ -z "$APP_SRC" ] || [ ! -f "$APP_SRC/Package.swift" ]; then
  echo "build-app: could not locate standalone Port86 source (Package.swift)." >&2
  echo "  Clone https://github.com/Tesget512/Port86.git to ../Port86 or pass --port86-dir <path>" >&2
  exit 1
fi
APP_SRC=$(cd "$APP_SRC" && pwd)

if [ -z "$RUNTIME_DIR" ]; then
  if [ -d "$REPO_ROOT/build/runtime/x86_64-windows" ] && [ -f "$REPO_ROOT/build/runtime/x86_64-unix/winemetal.so" ]; then
    RUNTIME_DIR="$REPO_ROOT/build/runtime"
  elif [ -d "$REPO_ROOT/build/install-x86/x86_64-windows" ] && [ -f "$REPO_ROOT/build/install-x86/x86_64-unix/winemetal.so" ]; then
    RUNTIME_DIR="$REPO_ROOT/build/install-x86"
  elif [ -d "$DIST_ROOT/D3DMetal-x86-latest/lib/x86_64-windows" ]; then
    RUNTIME_DIR="$DIST_ROOT/D3DMetal-x86-latest/lib"
  else
    echo "build-app: no D3DMetal-x86 runtime found; build engine/mullion or pass --runtime-dir" >&2
    exit 1
  fi
fi

# Ensure Apple CLT clang/swift are never shadowed by MinGW/Wine toolchains.
SYS_PATH="/usr/bin:/bin:/usr/sbin:/sbin"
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
SHORT_VER=$(printf "%s" "$VER" | sed 's/^v//' | cut -d'-' -f1)
[ -n "$SHORT_VER" ] || SHORT_VER="0.1.0"

APP_NAME="Port86"
APP_DISPLAY_NAME="$APP_NAME"
BUNDLE_ID="com.tesget512.port86"
if [ -n "$CANDIDATE" ]; then
  APP_DISPLAY_NAME="$APP_NAME ($CANDIDATE)"
  BUNDLE_ID="$BUNDLE_ID.candidate.$CANDIDATE"
  VER_SAFE="$VER_SAFE-$CANDIDATE"
fi
APP_BUNDLE="$DIST_ROOT/${APP_DISPLAY_NAME}.app"
ZIP_NAME="Port86-${VER_SAFE}-macos-x86_64.zip"
ZIP_PATH="$DIST_ROOT/$ZIP_NAME"

mkdir -p "$DIST_ROOT" "$TOOLS_DIR/bin"

echo "[1/7] Building Steam wrapper and WoW64 probe..."
"$REPO_ROOT/tools/build-steam-tools.sh" "$REPO_ROOT/build/tools/steam"

echo "[2/7] Compiling gptk-x86-doctor (x86_64)..."
PATH="$SYS_PATH" xcrun -sdk macosx clang -Wall -Wextra -Werror -O2 -arch x86_64 -fobjc-arc \
  -framework Foundation -framework Metal -framework MetalFX -framework IOKit -framework CoreFoundation \
  "$TOOLS_DIR/src/gptk_x86_doctor.m" \
  -o "$TOOLS_DIR/bin/gptk-x86-doctor"
PATH="$SYS_PATH" codesign --force -s - "$TOOLS_DIR/bin/gptk-x86-doctor"

echo "[3/7] Building Port86 SwiftUI release binary (x86_64)..."
(
  cd "$APP_SRC"
  PATH="$SYS_PATH" xcrun -sdk macosx swift build -c release --arch x86_64
)
SWIFT_BIN=$(cd "$APP_SRC" && PATH="$SYS_PATH" xcrun -sdk macosx swift build -c release --arch x86_64 --show-bin-path)/Port86
[ -x "$SWIFT_BIN" ] || { echo "build-app: missing built executable $SWIFT_BIN" >&2; exit 1; }

echo "[4/7] Generating AppIcon.icns..."
TMP_ICON=$(mktemp -d "${TMPDIR:-/tmp}/port86-icon.XXXXXX")
trap 'rm -rf "$TMP_ICON"' EXIT
PATH="$SYS_PATH" xcrun -sdk macosx swift "$REPO_ROOT/tools/make-app-icon.swift" "$TMP_ICON/AppIcon.icns"
PATH="$SYS_PATH" "$APP_SRC/scripts/build-wine-app.sh" "$TMP_ICON/Wine.app"

echo "[5/7] Assembling ${APP_BUNDLE}..."
rm -rf "$APP_BUNDLE"
mkdir -p \
  "$APP_BUNDLE/Contents/MacOS" \
  "$APP_BUNDLE/Contents/Resources/bin" \
  "$APP_BUNDLE/Contents/Resources/bin/steam-wrapper" \
  "$APP_BUNDLE/Contents/Resources/runtime/x86_64-windows" \
  "$APP_BUNDLE/Contents/Resources/runtime/x86_64-unix" \
  "$APP_BUNDLE/Contents/Resources/share"

cp -p "$SWIFT_BIN" "$APP_BUNDLE/Contents/MacOS/$APP_NAME"
chmod 755 "$APP_BUNDLE/Contents/MacOS/$APP_NAME"
cp -p "$TMP_ICON/AppIcon.icns" "$APP_BUNDLE/Contents/Resources/AppIcon.icns"
cp -R "$TMP_ICON/Wine.app" "$APP_BUNDLE/Contents/Resources/Wine.app"

cp -p "$TOOLS_DIR/gptk-x86" "$APP_BUNDLE/Contents/Resources/bin/gptk-x86"
cp -p "$TOOLS_DIR/gameportingtoolkit-x86" "$APP_BUNDLE/Contents/Resources/bin/gameportingtoolkit-x86"
cp -p "$TOOLS_DIR/bin/gptk-x86-doctor" "$APP_BUNDLE/Contents/Resources/bin/gptk-x86-doctor"
rm -rf "$APP_BUNDLE/Contents/Resources/bin/port86_core"
mkdir -p "$APP_BUNDLE/Contents/Resources/bin/port86_core"
find "$TOOLS_DIR/port86_core" -maxdepth 1 -type f -name '*.py' \
  -exec cp -p {} "$APP_BUNDLE/Contents/Resources/bin/port86_core/" \;
cp -p "$REPO_ROOT/build/tools/steam/steamwebhelper-wrapper32.exe" "$APP_BUNDLE/Contents/Resources/bin/steam-wrapper/"
cp -p "$REPO_ROOT/build/tools/steam/steamwebhelper-wrapper64.exe" "$APP_BUNDLE/Contents/Resources/bin/steam-wrapper/"
cp -p "$REPO_ROOT/build/tools/steam/winmm-proxy32.dll" "$APP_BUNDLE/Contents/Resources/bin/steam-wrapper/"
cp -p "$REPO_ROOT/build/tools/steam/winmm-proxy64.dll" "$APP_BUNDLE/Contents/Resources/bin/steam-wrapper/"
cp -p "$REPO_ROOT/build/tools/steam/port86-wow64-probe32.exe" "$APP_BUNDLE/Contents/Resources/bin/steam-wrapper/"
chmod 755 \
  "$APP_BUNDLE/Contents/Resources/bin/gptk-x86" \
  "$APP_BUNDLE/Contents/Resources/bin/gameportingtoolkit-x86" \
  "$APP_BUNDLE/Contents/Resources/bin/gptk-x86-doctor"

DLL_LIST="d3d10core.dll d3d11.dll d3d12.dll d3d12core.dll dxgi.dll nvapi64.dll nvngx.dll winemetal.dll"
for dll in $DLL_LIST; do
  [ -f "$RUNTIME_DIR/x86_64-windows/$dll" ] || { echo "build-app: missing $RUNTIME_DIR/x86_64-windows/$dll" >&2; exit 1; }
  cp -p "$RUNTIME_DIR/x86_64-windows/$dll" "$APP_BUNDLE/Contents/Resources/runtime/x86_64-windows/$dll"
done
[ -f "$RUNTIME_DIR/x86_64-unix/winemetal.so" ] || { echo "build-app: missing $RUNTIME_DIR/x86_64-unix/winemetal.so" >&2; exit 1; }
cp -p "$RUNTIME_DIR/x86_64-unix/winemetal.so" "$APP_BUNDLE/Contents/Resources/runtime/x86_64-unix/winemetal.so"

cp -p "$MULLION_SRC/mullion.conf" "$APP_BUNDLE/Contents/Resources/share/mullion.conf.example"
cp -p "$MULLION_SRC/LICENSE" "$APP_BUNDLE/Contents/Resources/share/LICENSE"
[ -f "$DOC_GUIDE" ] && cp -p "$DOC_GUIDE" "$APP_BUNDLE/Contents/Resources/share/README.md"

cat > "$APP_BUNDLE/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleName</key><string>${APP_DISPLAY_NAME}</string>
    <key>CFBundleDisplayName</key><string>${APP_DISPLAY_NAME}</string>
    <key>CFBundleIdentifier</key><string>${BUNDLE_ID}</string>
    <key>CFBundleExecutable</key><string>${APP_NAME}</string>
    <key>CFBundleIconFile</key><string>AppIcon</string>
    <key>CFBundlePackageType</key><string>APPL</string>
    <key>CFBundleShortVersionString</key><string>${SHORT_VER}</string>
    <key>CFBundleVersion</key><string>${VER_SAFE}</string>
    <key>CFBundleDevelopmentRegion</key><string>zh_CN</string>
    <key>CFBundleLocalizations</key>
    <array>
        <string>zh_CN</string>
        <string>en</string>
    </array>
    <key>LSMinimumSystemVersion</key><string>14.0</string>
    <key>LSApplicationCategoryType</key><string>public.app-category.games</string>
    <key>NSHighResolutionCapable</key><true/>
    <key>NSHumanReadableCopyright</key><string>LGPL-2.1-or-later</string>
    <key>CFBundleDocumentTypes</key>
    <array>
        <dict>
            <key>CFBundleTypeName</key><string>Windows Executable</string>
            <key>CFBundleTypeRole</key><string>Viewer</string>
            <key>LSHandlerRank</key><string>Alternate</string>
            <key>LSItemContentTypes</key>
            <array>
                <string>com.microsoft.windows-executable</string>
            </array>
            <key>CFBundleTypeExtensions</key>
            <array>
                <string>exe</string>
            </array>
        </dict>
        <dict>
            <key>CFBundleTypeName</key><string>Windows Installer Package</string>
            <key>CFBundleTypeRole</key><string>Viewer</string>
            <key>LSHandlerRank</key><string>Alternate</string>
            <key>LSItemContentTypes</key>
            <array>
                <string>com.microsoft.msi-installer</string>
            </array>
            <key>CFBundleTypeExtensions</key>
            <array>
                <string>msi</string>
            </array>
        </dict>
    </array>
    <key>UTImportedTypeDeclarations</key>
    <array>
        <dict>
            <key>UTTypeIdentifier</key><string>com.microsoft.windows-executable</string>
            <key>UTTypeDescription</key><string>Windows Executable</string>
            <key>UTTypeConformsTo</key>
            <array>
                <string>public.data</string>
                <string>public.executable</string>
            </array>
            <key>UTTypeTagSpecification</key>
            <dict>
                <key>public.filename-extension</key>
                <array>
                    <string>exe</string>
                </array>
            </dict>
        </dict>
        <dict>
            <key>UTTypeIdentifier</key><string>com.microsoft.msi-installer</string>
            <key>UTTypeDescription</key><string>Windows Installer Package</string>
            <key>UTTypeConformsTo</key>
            <array>
                <string>public.data</string>
            </array>
            <key>UTTypeTagSpecification</key>
            <dict>
                <key>public.filename-extension</key>
                <array>
                    <string>msi</string>
                </array>
            </dict>
        </dict>
    </array>
</dict>
</plist>
EOF

echo "[6/7] Ad-hoc signing inner Mach-O binaries and app bundle (inside-out)..."
PATH="$SYS_PATH" codesign --force -s - "$APP_BUNDLE/Contents/Resources/Wine.app"
PATH="$SYS_PATH" codesign --force -s - "$APP_BUNDLE/Contents/Resources/bin/gptk-x86-doctor"
PATH="$SYS_PATH" codesign --force -s - "$APP_BUNDLE/Contents/Resources/runtime/x86_64-unix/winemetal.so"
PATH="$SYS_PATH" codesign --force -s - "$APP_BUNDLE"
PATH="$SYS_PATH" codesign --verify --deep --strict "$APP_BUNDLE/Contents/Resources/Wine.app"
PATH="$SYS_PATH" codesign --verify --strict "$APP_BUNDLE/Contents/Resources/bin/gptk-x86-doctor"
PATH="$SYS_PATH" codesign --verify --strict "$APP_BUNDLE/Contents/Resources/runtime/x86_64-unix/winemetal.so"
PATH="$SYS_PATH" codesign --verify --deep --strict "$APP_BUNDLE"

echo "[7/7] Packaging $ZIP_PATH..."
rm -f "$ZIP_PATH" "${ZIP_PATH}.sha256"
ditto -c -k --sequesterRsrc --keepParent "$APP_BUNDLE" "$ZIP_PATH"
(
  cd "$DIST_ROOT"
  shasum -a 256 "$ZIP_NAME" > "${ZIP_NAME}.sha256"
)

echo "App Ready:"
echo "  App    : $APP_BUNDLE"
echo "  Zip    : $ZIP_PATH"
echo "  SHA256 : $(cat "${ZIP_PATH}.sha256")"
