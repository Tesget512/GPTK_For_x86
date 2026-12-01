# Port86

Native macOS (`x86_64`) SwiftUI control center for **`D3DMetal-x86`** (`Direct3D 10/11/12 & DXGI -> Metal 3`).

- **Bundle ID**: `com.tesget512.port86`
- **Minimum macOS**: `macOS 14.0+` (`x86_64`, verified on `macOS 26 Tahoe` + AMD Radeon RX 6750 GRE)
- **Self-Contained Resource Discovery**:
  1. Explicit overrides (`PORT86_CLI_PATH` / `GPTK_X86_CLI`, `PORT86_RUNTIME_DIR` / `GPTK_X86_RUNTIME_DIR`)
  2. Embedded App Bundle resources (`Port86.app/Contents/Resources/bin/gptk-x86` & `runtime/`)
  3. User Application Support / standard CLI paths (`~/Library/Application Support/Port86/`, `~/Library/Application Support/GPTK-x86/`, `/usr/local/bin/gptk-x86`, `/opt/homebrew/bin/gptk-x86`)
  4. Development workspace fallback (`tools/gptk-x86/gptk-x86` & `build/runtime`)
- **Supported Wine Backends**:
  1. **CrossOver Isolated Overlay (`--crossover`)**: Per-bottle `CX_ROOT` overlay keeping `/Applications/CrossOver.app` unmodified.
  2. **Standalone Wine (`--wine`)**: Auto-detects Gcenx `macOS_Wine_builds` (`/Applications/Wine *.app/Contents/Resources/wine`) or user-specified Wine root + `WINEPREFIX`, mounting `D3DMetal-x86` via `WINEDLLPATH`, `WINEDLLOVERRIDES`, and `DYLD_FALLBACK_LIBRARY_PATH`.

## Local Build

```sh
# Clean Apple host toolchain PATH (do not include mingw/wine toolchains on PATH)
PATH="/usr/bin:/bin:/usr/sbin:/sbin" xcrun -sdk macosx swift build -c release --arch x86_64
```

When packaged from `GPTK_For_x86`, run `./tools/build-app.sh` from the monorepo root to assemble `build/dist/Port86.app`.

## Related Repositories

- Main Tooling & Test Suite (`GPL-3.0`): [Tesget512/GPTK_For_x86](https://github.com/Tesget512/GPTK_For_x86)
- `D3DMetal-x86` Translation Engine (`LGPL-2.1`): [Tesget512/mullion](https://github.com/Tesget512/mullion) (`x86-d3dmetal`)
