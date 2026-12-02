# GPTK-x86 & D3DMetal-x86 User & Architecture Guide

`D3DMetal-x86` extends the `Mullion` / `DXMT` Direct3D-to-Metal translation stack to **Intel `x86_64` macOS 26 (Tahoe)** with Metal 3 GPUs (such as AMD Radeon RX 6000 discrete GPUs), executing native Windows Direct3D 12 / 11 / 10 / DXGI applications directly on Metal 3 without a Vulkan/MoltenVK middle layer.

---

## 1. System & Hardware Requirements

- **OS**: `x86_64` macOS 26 (`26.7.2` verified)
- **GPU**: Metal GPU supporting `MTLGPUFamilyMac2` and `MTLGPUFamilyMetal3` (tested on AMD Radeon RX 6750 GRE, `0x1002:0x73df`, `AMDRadeonX6000MTLDriver`)
- **Windows Compatibility Layer**:
  - CrossOver `26.x` (`26.3.0` verified), OR
  - A working `x86_64` macOS Wine runtime matching the installed PE/Unix ABI

Run the native hardware/runtime check first:

```sh
./bin/gptk-x86 doctor
./bin/gptk-x86 doctor --json
```

---

## 2. How CrossOver `26.x` Integration Works on Native Intel `x86_64`

CrossOver `26.3`'s internal `cxcompatdb.so` (`set_graphics_backend`) checks `sysctlbyname("sysctl.proc_translated", ...)` whenever `CX_GRAPHICS_BACKEND` is `"d3dmetal"` or `"dxmt"`, rejecting both on native Intel `x86_64` Macs (`proc_translated == 0`) and silently falling back to `wined3d`.

To activate `D3DMetal-x86` cleanly **without modifying `/Applications/CrossOver.app`**:

1. `gptk-x86 install --crossover <bottle>` creates a per-bottle isolated `CX_ROOT` overlay directory (default `~/Library/Application Support/GPTK-x86/Bottles/<slug>/cxroot`) that symlinks CrossOver read-only everywhere except `lib/`.
2. In that overlay:
   - `lib/vkd3d-proton/{x86_64-windows,x86_64-unix}` receives `D3DMetal-x86` (`d3d10core.dll`, `d3d11.dll`, `d3d12.dll`, `d3d12core.dll`, `dxgi.dll`, `nvapi64.dll`, `nvngx.dll`, `winemetal.dll`, and `winemetal.so`), mirrored in `lib/dxmt/`.
   - `lib/dxvk/` keeps 32-bit `i386-windows` and 64-bit `d3d9.dll` only (omitting DXVK's 64-bit `d3d10*`/`d3d11.dll` / `dxgi.dll`).
3. `<bottle>/cxbottle.conf` is backed up to `<bottle>/cxbottle.conf.before-gptk-x86` and updated with `"CX_ROOT"` pointing to the overlay and `"CX_GRAPHICS_BACKEND" = "dxvk"`, which `cxcompatdb.so` accepts natively on Intel `x86_64` and prepends `lib/vkd3d-proton` at highest DLL priority.

`/Applications/CrossOver.app` remains 100% untouched and preserves its code signature.

---

## 3. Quickstart

### Option A: Native GUI (`Port86.app`)

`Port86.app` (`com.tesget512.port86`) is a self-contained macOS SwiftUI utility (`x86_64`) bundling the complete `D3DMetal-x86` runtime, `gptk-x86` CLI, and `gptk-x86-doctor` hardware probe inside `Contents/Resources/`:

1. Download `Port86-<ver>-macos-x86_64.zip` and extract `Port86.app`, OR build from the standalone [Tesget512/Port86](https://github.com/Tesget512/Port86) repo (`./scripts/build-app.sh --d3dmetal-dir ...`) or from `GPTK_For_x86` (`RELEASE_VERSION=v0.1.0-preview ./tools/build-app.sh --port86-dir ../Port86`).
2. **Bottles & Patcher**: Select any CrossOver bottle, inspect SHA-256 binary integrity, toggle **Metal HUD**, **Extended D3DMetal-x86 HUD**, **MetalFX / DLSS Compat**, **MetalFX Spatial Swapchain Upscaling (`1.0x–3.0x`)**, **DXR**, **AMD GPU Error Reporting**, **WINEMSYNC**, **WINEESYNC**, **MTL_DEBUG_LAYER**, **Prefer Native VC++ 2015–2022 Runtime** (`HKCU\Software\Wine\DllOverrides` `native,builtin` for `msvcp140*`/`vcruntime140*`), and custom **Cache / Log Directories**, then click **Install D3DMetal-x86 Patch** or **Restore Stock CrossOver**.
3. **Game Launcher**: Browse for a Windows `.exe`, choose either a **CrossOver Bottle (Overlay)** or **Standalone Wine (Gcenx / Custom)** (auto-detects `/Applications/Wine *.app/Contents/Resources/wine` or lets you browse for a `.app`/folder + `WINEPREFIX`), override runtime options per launch, preview the exact CLI command (`--dry-run`), or launch/stop with live log streaming.
4. **Shader Cache**: Inspect `shaders_310.v<airconv_version>.db` (currently `v135`) & `pipelines_310_v<airconv_version>_*.metallib` sizes per executable, clean stale or selected caches, and export/import `.tar.gz` archives.
5. **Hardware Doctor**: Inspect `Metal 3` GPU families, discrete Non-UMA VRAM limits, residency strategy, MetalFX, DXR tier, CrossOver / standalone Wine detection, and embedded runtime verification.

### Option B: CLI Workflow (CrossOver Bottle)

```sh
# 1. Inspect GPU, runtime binaries, CrossOver, and existing caches
gptk-x86 doctor

# 2. Install D3DMetal-x86 into a bottle (non-destructive overlay + backup)
gptk-x86 install --crossover "MyGameBottle" --metalfx --msync

# 3. Check installation status and SHA-256 integrity
gptk-x86 status --crossover "MyGameBottle"

# 4. Run a Windows executable with Metal HUD enabled
gptk-x86 run --crossover "MyGameBottle" --hud -- /path/to/game.exe

# Or use the Apple-GPTK-style launcher wrapper:
gameportingtoolkit-x86 --hud --metalfx "MyGameBottle" /path/to/game.exe

# 5. Restore original bottle configuration and delete the overlay
gptk-x86 uninstall --crossover "MyGameBottle"
```

Note: `--crossover` accepts either a CrossOver bottle name under `~/Library/Application Support/CrossOver/Bottles/` or a filesystem path to a bottle directory containing `cxbottle.conf`.

### Pluggable Standalone Wine Workflow (Gcenx `macOS_Wine_builds` / Custom Wine)

```sh
# Detect installed Gcenx /Applications/Wine *.app bundles & verify ABI readiness
gptk-x86 wines --json

# Launch directly without modifying the Wine .app bundle (gptk-x86 creates a cached isolated overlay
# under ~/Library/Application Support/GPTK-x86/WineOverlays/ and sets WINEDLLOVERRIDES=...,b)
gptk-x86 run --wine "/Applications/Wine Staging.app" --prefix /path/to/prefix --hud --metalfx -- /path/to/app.exe
# Or auto-select the first detected standalone Wine bundle:
gptk-x86 run --wine auto --prefix /path/to/prefix --dry-run -- C:\\app.exe

# Optional permanent install into a writable Wine root + prefix system32 (with automatic backups)
gptk-x86 install --wine /path/to/wine --prefix /path/to/prefix
gptk-x86 uninstall --wine /path/to/wine --prefix /path/to/prefix
```

#### `winemetal.so` Unix Thunk ABI & Isolated Overlay Notes (Gcenx `Wine-Staging 11.21` Verified)
- `winemetal.so` (Mach-O `x86_64`, compiled against `toolchains/wine` `wine-8.17`) exports `___wine_unix_call_funcs` and `___wine_unix_call_wow64_funcs`, and links `@rpath/ntdll.so` (`_NtClose`, `_NtDuplicateObject`, `_NtSetEvent`) plus `@rpath/winemac.so`.
- When CrossOver's `macdrv_functions` symbol is absent (verified on Gcenx `wine-11.21 (Staging)` `winemac.so`), `_CreateMetalViewFromHWND` (`winemetal_unix.c`) automatically detects `WineWindow` and creates a `CAMetalLayer` via `MullionMetalHost`.
- **Why `gptk-x86 run --wine` Uses an Isolated Wine Overlay**: Upstream Wine `11.21` places `<wine_root>/lib/wine` at `WINEDLLDIR0` (resolved via `dladdr` on `ntdll.so`) ahead of `WINEDLLPATH` (`WINEDLLDIR1`), and skips PE files carrying `"Wine builtin DLL"` when `WINEDLLOVERRIDES=...=n` is used. `gptk-x86` therefore builds a cached, non-destructive isolated Wine overlay under `~/Library/Application Support/GPTK-x86/WineOverlays/<slug>` (copying `bin/*` and `lib/wine/x86_64-unix/*.so` + `winemetal.so` for single-`ntdll.so` identity, symlinking all other files, and leaving the source `.app` bundle untouched).
- **Verified Standalone Results (`wine-staging-11.21-macos-x64` + AMD RX 6750 GRE)**:
  - `d3d12_void_vs_uav.exe dxbc`: PASS (`0 wrong results`, `IA=3072/1024, VS=3072, C=1024/1024, PS=1024`, `gpu_wall=1.32 ms`).
  - `d3d12_indirect.exe dxbc` (`0/8` mismatches), `d3d12_pipeline_statistics.exe dxbc` (`0 wrong results`), and `d3d12_varyings.exe dxil kinds` (`80/80` pixels matched with `toolchains/dxc`) passed cleanly. (Tests that compile HLSL `sample`/`EvaluateAttributeSnapped`/`globallycoherent` at runtime under `dxbc` require native `d3dcompiler_47.dll`, as Wine's builtin `vkd3d-shader` rejects those tokens.)
  - `d3d11_varyings.exe`: PASS (all 5 subtests `0 wrong results`, FL `11_0` via `D3DMetal-x86` `d3d11.dll`).
  - `hello_triangle.exe --frames 30`: PASS (`WINDOW client_screen_rect=4,62,1280,720`, `165.2 fps`).

---

## 4. `gptk-x86` Command Reference

| Command | Purpose |
|---|---|
| `gptk-x86 doctor [--json]` | Run native Metal hardware/driver probe (`gptk-x86-doctor`), validate runtime binaries, list CrossOver bottles & standalone Wine builds, summarize shader cache. |
| `gptk-x86 wines [--json]` | Detect standalone Wine bundles (`/Applications/Wine *.app`, `$GPTK_X86_WINE`, `PATH`) and report unixlib readiness. |
| `gptk-x86 bottles [--json]` | List all user CrossOver bottles, patch/checksum status, and effective toggle settings (`hud`, `extended_hud`, `metalfx`, `metalfx_spatial`, `msync`, `esync`, `dxr_enabled`, `gpu_errors`, `debug_metal`, `native_vcruntime`, `cache_dir`, `log_dir`). |
| `gptk-x86 install ...` | Deploy `D3DMetal-x86` to a CrossOver bottle overlay or Wine root/prefix. Supports explicit ON/OFF pairs: `--hud`/`--no-hud`, `--extended-hud`/`--no-extended-hud`, `--metalfx`/`--no-metalfx`, `--metalfx-spatial [FACTOR]`/`--no-metalfx-spatial`, `--msync`/`--no-msync`, `--esync`/`--no-esync`, `--dxr`/`--no-dxr`, `--gpu-errors`/`--no-gpu-errors`, `--debug-metal`/`--no-debug-metal`, `--native-vcruntime`/`--no-native-vcruntime` (CrossOver `HKCU\Software\Wine\DllOverrides` fix for UE5 VC++ 2015–2022 checks), `--cache-dir <dir>`/`--clear-cache-dir`, `--log-dir <dir>`/`--clear-log-dir`. |
| `gptk-x86 status ...` | Verify bottle/prefix integration and binary SHA-256 checksums against install manifest. |
| `gptk-x86 run ...` | Launch Windows executable with all install toggles above plus run-only flags: `--no-cache`, `--cache-limit-mb <MB>`, `--config <file>`, `--profile`, `--timeout <sec>`, `--dry-run`. |
| `gptk-x86 uninstall ...` | Restore backed-up `cxbottle.conf` or Wine/system32 binaries cleanly. |
| `gptk-x86 cache status` | Inspect `shaders_310.v<airconv_version>.db`, `pipelines_310_v<airconv_version>_*.metallib`, `com.apple.metal/`, and stale caches. |
| `gptk-x86 cache clean` | Clean caches with `--exe <name>`, `--all`, or `--stale-only` (skips directories locked by live processes). |
| `gptk-x86 cache export` | Snapshot SQLite shader cache (WAL-consistent) and `MTLBinaryArchive` shards into a portable `.tar.gz`. |
| `gptk-x86 cache import` | Restore an exported `.tar.gz` cache safely into a target executable cache or `--cache-dir`. |

---

## 5. Extended Metal Performance HUD & Environment Variables

### Extended Metal Performance HUD (`Release` & `Debug` Builds)
Setting `MTL_HUD_ENABLED=1` activates the Apple Metal Performance HUD with a `D3DMetal-x86` banner (`D3DMetal-x86 | D3D12 FL_12_1 | Metal 3`) plus 3 D3D12 telemetry lines (throttled to `250 ms` / 4 Hz to eliminate per-frame overhead):
- `FPS: <fps> (<frame_ms>) | GPU: <gpu_ms>` (real `MTLCommandBuffer` hardware `GPUStartTime`/`GPUEndTime` EMA sampled at ~200 ms)
- `VRAM: <alloc>/<budget> MB (Non-UMA|UMA) | PSO: <hits>H/<misses>M` (underflow-clamped VRAM + `MTLBinaryArchive` hit/miss counters)
- `Res: Batched(<R>R/<H>H)|Native | MetalFX: ... | DXR: T1.1|T1.0|Off`

HUD & Optimization Controls:
- `MULLION_HUD_EXTENDED=0`: Disables the extra Mullion HUD telemetry lines while keeping Apple's HUD + title banner.
- `MULLION_HUD_INTERVAL_MS=<50..5000>`: Overrides HUD refresh period (default `250` ms).
- `MULLION_HUD_LOG=1`: Emits HUD snapshots to `MULLION_LOG_PATH` logs (helpful for headless/automated verification).
- `MULLION_RESIDENCY_PER_ENCODER=1`: Diagnostic fallback reverting `useHeaps:`/`useResources:` from once-per-`MTLCommandBuffer` back to per-encoder emission.

### Apple GPTK Compatibility Variables
- `MTL_HUD_ENABLED=1`: Enables the Metal Performance HUD.
- `D3DM_ENABLE_METALFX=1|0`: Fallback control for NVEXT / MetalFX temporal upscaling when `MULLION_ENABLE_NVEXT` is not explicitly set.
- `D3DM_SUPPORT_DXR=0`: Fallback control to disable D3D12 raytracing (`D3D12_RAYTRACING_TIER_NOT_SUPPORTED`) when `MULLION_D3D12_RAYTRACING` is not explicitly set.

### Mullion / `D3DMetal-x86` Controls
- `MULLION_ENABLE_NVEXT=1|0`: Enables/disables DLSS -> MetalFX Temporal translation (`nvngx.dll` + `nvapi64.dll`).
- `MULLION_METALFX_SPATIAL_SWAPCHAIN=1`: Enables swapchain-level MetalFX spatial upscaling (configured via `mullion.conf` or `MULLION_CONFIG="d3d12.metalSpatialUpscaleFactor = 1.5;d3d11.metalSpatialUpscaleFactor = 1.5"`).
- `MULLION_SHADER_CACHE=0`: Disables on-disk AIR shader & `MTLBinaryArchive` PSO cache.
- `MULLION_SHADER_CACHE_PATH=/abs/path`: Stores `shaders_310.v<airconv_version>.db` and `pipelines_310_v<airconv_version>_*.metallib` in an explicit directory instead of `$(getconf DARWIN_USER_CACHE_DIR)/mullion/<exe>/`.
- `MULLION_METAL_CACHE_LIMIT=<MB>`: Total cache cap across executables (`8192` default, `0` unlimited).
- `MULLION_D3D12_RAYTRACING=0`: Hides D3D12 DXR support (`D3D12_RAYTRACING_TIER_NOT_SUPPORTED`) for games whose optional raytracing pipelines cause compile overhead or assume Tier 1.1 render RT.
- `MULLION_D3D12_GPU_ERRORS=1`: Enables encoder execution status diagnostics; also acts as a known workaround for indirect mesh-shader timeouts on `AMDRadeonX6000MTLDriver`.
- `MTL_DEBUG_LAYER=1`: Enables Apple's Metal API Validation Layer (only recommended for debugging).
- `MULLION_LOG_PATH=/abs/path`: Writes per-DLL runtime logs (`d3d12.log`, `d3d11.log`, `dxgi.log`, etc.).

---

## 6. Known AMD `x86_64` macOS 26 Driver Boundaries

Tested on AMD Radeon RX 6750 GRE (`AMDRadeonX6000MTLDriver`, macOS `26.7.2`):
- **Non-UMA Discrete Memory**: Placement heaps and depth-stencil / MSAA textures require `MTLStorageModePrivate`; host CPU buffers use `MTLStorageModeShared`.
- **Residency Sets**: `MTLResidencySet` is absent on `Mac2`/AMD GPUs; `D3DMetal-x86` emits batched `useResources:count:usage:stages:` / `useHeaps:count:stages:` once per `(MTLCommandBuffer, merged_gen)` (set `MULLION_RESIDENCY_PER_ENCODER=1` to compare per-encoder emission). See `docs/PHASE5_BENCHMARKS.md` in the source repository for measured performance data.
- **Placed Sparse / Tiled Tier 3**: Not available (`supportsPlacementSparse` is unimplemented on `GFX10_MtlDevice`).
- **Raytracing**: Compute-stage raytracing (`DXR Tier 1.0`) is supported; render-stage raytracing (`supportsRaytracingFromRender`) and Tier 1.1 are unavailable (`use --no-dxr` if a title insists on Tier 1.1).
- **Mesh & Geometry Shaders**: `AMDRadeonX6000MTLDriver` / `MTLCompilerService` can exhibit timeouts on large indirect-mesh workloads (mitigated by `--gpu-errors`) or `XPC_ERROR_CONNECTION_INTERRUPTED` on certain GS/mesh-emulation pipelines.
