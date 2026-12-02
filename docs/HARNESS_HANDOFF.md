# GPTK_For_x86 / D3DMetal-x86 / Port86 — Harness Handoff

> **Handoff Date**: `2026-12-02`
> **Target Environment**: `x86_64` macOS `26.7.2` (Build `25G332`, Darwin `25.6.0`), Discrete AMD Radeon RX 6750 GRE (`0x1002:0x73df`, `AMDRadeonX6000MTLDriver`)
> **Critical Hardware Advisory Before Running GPU Tests**: At `2026-12-02 17:43:36`, the bounded GravityMark DX12 validation triggered a kernel `GFX` reset (`Kernel_2026-12-02-174336_TOGENASHI-TOGEARI-RUPA.gpuRestart`) followed by a `WindowServer` watchdog crash. Until macOS is rebooted, `AMDRadeonX6000` remains at elevated idle load (`GPU Activity=71%`, `Total Power=50 W`, `6.26 GB` orphaned VRAM). **Reboot macOS before executing any Metal, Wine, or D3D12 workloads.**

---

## 1. Three-Repository Topology & Verified Baselines

| Component | Local Path | Remote(s) & Branch | Verified Head / Status | Notes |
| :--- | :--- | :--- | :--- | :--- |
| **Workspace & CLI** (`GPTK_For_x86`) | `/Users/tesget/Documents/GPTK_For_x86` | `origin`: `https://github.com/Tesget512/GPTK_For_x86.git` (`main`) | Base `d1039496dbc027e9469ebff33adf7507b97801af` + this handoff commit at `HEAD` | Contains `tools/gptk-x86/gptk-x86`, `tools/build-app.sh`, `tools/package-release.sh`, `docs/`, `engine/` is gitignored |
| **GUI Frontend** (`Port86`, MIT) | `/Users/tesget/Documents/Port86` | `origin`: `https://github.com/Tesget512/Port86.git` (`main`) | `fb6a657c9aa20e0d2f82030a39b6badfddc23522` (`fb6a657`) | Standalone SwiftUI app (`com.tesget512.port86`), updated CJK font UI text to `LXGWNeoXiHeiPlus.ttf` |
| **D3D Translation Engine** (`engine/mullion`, LGPL-2.1) | `/Users/tesget/Documents/GPTK_For_x86/engine/mullion` | `fork`: `https://github.com/Tesget512/mullion.git` (`x86-d3dmetal`)<br>`origin`: `https://github.com/dttdrv/mullion.git` (`main`) | `c7b2f1ae90d84e1426a53ac16d80492bb68d75c3` (`c7b2f1a`) on `fork/x86-d3dmetal` | **`AIRCONV_VERSION = 134`** (`src/airconv/airconv_public.h` untouched by `c7b2f1a`); local runtime synced to `build/runtime/` & `build/runner/` |

- **GitHub Releases vs Local Bundles**:
  - Remote GitHub pre-release tag **`v0.1.0-preview`** exists on both `Tesget512/GPTK_For_x86` (`D3DMetal-x86 & Port86 v0.1.0-preview (AIRCONV v134)`, published `2026-12-01T14:06:32Z`) and `Tesget512/Port86` (`Port86 v0.1.0-preview (All-in-One with D3DMetal-x86 v134)`, published `2026-12-01T14:07:23Z`).
  - Local bundle **`v0.2.0-preview`** has been built from `c7b2f1a` + `fb6a657` + latest `tools/gptk-x86/gptk-x86`:
    - App bundle: `build/dist/Port86.app` (deployed to `/Applications/Port86.app`, strict ad-hoc `codesign` verified)
    - Zip archive: `build/dist/Port86-v0.2.0-preview-macos-x86_64.zip` (`SHA256: f2b0fb08030859eb94e0b330c158289b0e8f51b03c150d6628238e82c70c9e9a`)
    - Not yet uploaded to GitHub Releases.

---

## 2. Verified Host Hardware, Toolchains & Runtime Layout

- **Hardware & Driver (`AGENTS.md` #1–#20)**:
  - Host: `x86_64` macOS `26.7.2` (`25G332`), 13th Gen Intel Core i5-13490F, AMD Radeon RX 6750 GRE (`0x1002:0x73df`, 12 GB VRAM, `AMDRadeonX6000MTLDriver` / `GFX10_MtlDevice`).
  - Metal family: `MTLGPUFamilyMac2` + `MTLGPUFamilyMetal3`, `hasUnifiedMemory == false` (Non-UMA), no `Apple*` family, no `Metal4`.
  - Critical AMDGPU rules live in [`AGENTS.md`](../AGENTS.md) (#1–#20): no `MTLResidencySet` (per-encoder `useHeaps:`/`useResources:` + writable placed resource registration), `MTLStorageModePrivate` for placement heaps & DS/MSAA textures, 32-byte constant buffer alignment, never invoke `supportsPlacementSparse`, guard `setShouldMaximizeConcurrentCompilation`, gate `SM50_SHADER_FLAG_NO_HELPER_QUERY` strictly to `"AMD Radeon RX 6750 GRE"`, avoid speculative `MTLTextureUsageRenderTarget` on non-RT textures (`f6f0487`), singular `setViewport:`/`setScissorRect:`, `MTLFence` compute ICB split, `MTLSharedEvent` around MetalFX.
- **Host Build Traps & Network Policy**:
  - **Xcode `Bus error: 10`**: `/Applications/Xcode.app/Contents/Developer/usr/bin/xcodebuild` crashes on this host. Always build host Swift/ObjC/packaging targets using CommandLineTools with clean Apple `PATH`:
    ```sh
    DEVELOPER_DIR=/Library/Developer/CommandLineTools PATH="/usr/bin:/bin:/usr/sbin:/sbin"
    ```
  - **Toolchain `PATH` Separation**: Never leave `toolchains/llvm-mingw-*/bin` on `PATH` when building macOS host binaries (`Port86.app`, `gptk-x86-doctor`). Keep `gptk-x86` compatible with `/usr/bin/python3` (`3.9.6`).
  - **Engine Meson Setup**: Pass **absolute** paths for `-Dnative_llvm_path` and `-Dwine_install_path`; bump `AIRCONV_VERSION` in `engine/mullion/src/airconv/airconv_public.h` (or test with `MULLION_SHADER_CACHE=0`) whenever `src/airconv/*` changes.
  - **Observed Host Binaries**: `/usr/local/bin/cabextract`, `/usr/local/bin/ninja`, `/usr/local/bin/cmake`, `/usr/bin/swift`, `/usr/bin/clang`; `7z`, `7zz`, and global `meson` are **MISSING** from default `PATH` (use `toolchains/venv/bin/meson` `1.10.0` for Mullion builds).
  - **Proxy-First Networking**: GitHub and release assets frequently fail direct on this host. Use `http_proxy=http://127.0.0.1:7890 https_proxy=http://127.0.0.1:7890` immediately on external curl/git network commands when direct fails or is known unreliable.
- **`~/Library/Application Support/Port86/` Observed Layout**:
  - `Engines/11.21/` (Gcenx `Wine-Staging 11.21` engine)
  - `Layers/dxvk/` & `Layers/dxmt/` (isolated per-layer directories + `port86-layer.json`, never overwriting Wine `system32`)
  - `FontsCache/LXGWNeoXiHeiPlus.ttf` (`9,029,950` B; legacy `NotoSansCJKsc-*.otf` removed)
  - `bin/winetricks`
  - `Prefixes/DailyApps/` (user daily container — **PROTECTED**)
  - `Icons/`, `library.json`

---

## 3. Absolute Redlines, Crash Forensics & Blacklisted Tests

### 3.1 Protected Targets & Git Push Policy
- **NEVER modify** `/Applications/CrossOver.app`, formal `Steam` bottles (`cxbottle.conf` / Steam Library installs), or user container `~/Library/Application Support/Port86/Prefixes/DailyApps`.
- **NEVER push or open PRs to `dttdrv/mullion` (`origin`)** without explicit user authorization. Only push engine changes to `fork` (`Tesget512/mullion` branch `x86-d3dmetal`).
- **Single source tree & standardized `build/` layout**: Do NOT create worktrees inside `build/` or timestamped directories under `build/`. Keep all probes/helpers under `tools/`.

### 3.2 Blacklisted L2 Regression Tests (Do NOT Run)
The following 5 L2 tests deterministically hang/wedge the AMDGPU driver or trigger fatal GPU timeouts on RX 6750 GRE:
1. `d3d12_raster`
2. `d3d12_raster_samples`
3. `d3d12_indirect_extras`
4. `d3d12_statistics_heap`
5. `d3d12_indirect_many`

### 3.3 `2026-12-02` Crash Forensics & GravityMark Stop-Loss
1. **`17:43:36` System Crash Chain**:
   - Trigger: The single rate-limited `20s`-timeout GravityMark 1.89 DX12 verification run (`PID = 57695`, `wine`, `1280x720 -fullscreen 0 -count 1`) reached `Ready in 6.5 s`, timed out at `22.02s` (`rc=124`), and left `AMDRadeonX6000` `Channel 25 GFX` hung (~31s).
   - `Kernel_2026-12-02-174336_TOGENASHI-TOGEARI-RUPA.gpuRestart`: `Restart Channel: 25 GFX`, `FirstPendingCB: PID = 57695, Name = wine`, shaders:
     - `50064268ef9fbaaff579a1975a269710 & 438cfbf1c835b009ab8f1a27c284bbc [vs_main & ps_mainaab9f0b8]`
     - `efb48b5efaf0d868356e1c83c395db9c & ecefa971084620a2a349de362bf08a1 [vs_main & ps_main6b0cbf0b]`
     - `77cc47b12b1965d6fbdfcd03b632d8d5 & 9d42a5ca8765ecdd38ab2de9809704b [vs_main & ps_main31e3d747]`
   - Cascade: `WindowServer-2026-12-02-174346.ips` & `WindowServer_2026-12-02-174350_TOGENASHI-TOGEARI-RUPA.userspace_watchdog_timeout.spin` -> second reset `Kernel_2026-12-02-174427_TOGENASHI-TOGEARI-RUPA.gpuRestart` (`Channel 34 GFX`, `PID = 205 WindowServer`, `Wait for Channel 25, TS 0x1b03`).
   - Note earlier `17:14:05` `ComputeUQ3` reset (`Kernel_2026-12-02-171405_TOGENASHI-TOGEARI-RUPA.gpuRestart`, `PID = 42805 wine`, `cs_1ddb020e_efbdaf8edf9ec78d3d5`).
2. **Stop-Loss Policy**: **Ban live GravityMark DX12 and DX11 runs** on RX 6750 GRE until the hanging shaders/passes (`ps_main{aab9f0b8,6b0cbf0b,31e3d747}`, `cs_1ddb020e_efbdaf8edf9ec78d3d5`) are analyzed offline and reproduced via minimal isolated L2 probes.

---

## 4. Current Capability Matrix & Known Boundaries

### 4.1 `D3DMetal-x86` (`c7b2f1a`, `AIRCONV_VERSION = 134`)
- **Latest `AcquireICB` Pooling Fix (`c7b2f1a`, `src/airconv/` untouched)**:
  - Fixed `AcquireICB` in `d3d12_command_allocator.cpp` (`IndirectCommandBufferCapacity()` aligns sizes `>4096` to 4096 granularity instead of `std::bit_ceil` doubling, reducing `800,000`-slot ICB from `1,048,576` to `802,816` slots) and `d3d12_device.hpp` (raised `IndirectCommandBuffers::kCommands` from `1 << 18` to `1 << 21` with best-fit `[capacity, max_capacity]` pooling so large ICBs are no longer silently dropped on `Give()`). Zero-initialized `WMTIndirectCommandBufferInfo info{}`.
  - Verified on safe L2 suite (**9/10 PASS**, `0 wrong results` / `0 mismatching slots`, `recoveryCount=0`):
    - `d3d12_void_vs_uav.exe` (`dxbc`, `dxil`)
    - `d3d12_indirect.exe` (`dxbc`, `dxil`)
    - `d3d12_indirect_draw.exe` (`dxbc`, `dxil`)
    - `d3d12_pipeline_statistics.exe` (`dxbc`, `dxil`)
    - `d3d12_groupsync.exe` (`dxil` PASS; `dxbc` failed runtime HLSL compilation in Wine builtin `d3dcompiler_47.dll`: `E5017: Structured buffers store is not implemented`).
- **Baseline Multi-API Carrier Record** (`docs/EXTERNAL_TECH_BRIEF.md` & `PROGRESS.md`):
  - **L1 Microsoft Samples & MiniEngine**: `DynamicIndexing`, `ExecuteIndirect`, `Multithreading`, `MiniEngine` (177 SM 6.2 shaders) WARP-verified.
  - **L2 Smoldr**: `7/8` as-is (`8/8` GPU compute verified; `RootConstArray.sm` has upstream `EXPECT` mismatch), `4/4` `MTL_DEBUG_LAYER=1` clean.
  - **L3 FSR 2.2.1**: `AbandonedWarehouse` & `Sponza-New` clean (`D3D12_ERRORS=NONE`); `f6f0487` non-RT DCC omission costs `~1.76 ms` in Perf 2.0x (`TD-05`).
  - **L4 Ghostrunner Demo (`1249200`)**: Title/menu runs cleanly (`~116.6 FPS` DX12, `~165.0 FPS` DX11 `v32=0`); 3D level blocked by **Case A** (`s7` `1024x1024x6 D16_UNORM` GS hang, `TD-01`) & **Case B** (8 `Deferred` `user(reg0_0/reg2_0)` GS+discard-PS link failures, `TD-02`).

### 4.2 `Port86.app` (`fb6a657`) & `gptk-x86`
- **Core Launcher Features**: 4 switchable graphics backends (`d3dmetal`, `dxvk`, `dxmt`, `wine`), multi-process concurrent session table `[UUID: RunningAppSession]` with per-app log tabs, Windows version switching (`prefix winver`), APFS CoW prefix cloning, `Z:` drive sandbox toggle, categorized `winetricks`, unified `doctor --json`, and `.app` export.
- **Task 1 Static TrueType CJK Font Switch (Verified in Isolated Prefix)**:
  - Replaced CFF `.otf` (`NotoSansCJKsc-*.otf`) with static TrueType `LXGWNeoXiHeiPlus.ttf` (`lxgw/LxgwNeoXiHei v1.309`, `9,029,950` B, SFNT magic `b'\x00\x01\x00\x00'`, Win names `LXGW Neo XiHei Plus` / `霞鹜新晰黑＋`).
  - Downloads via proxy-first into `~/Library/Application Support/Port86/FontsCache/LXGWNeoXiHeiPlus.ttf`, removes legacy `NotoSansCJKsc-{Regular,Bold}.otf` from cache & prefix `Fonts/`, writes `"LXGW Neo XiHei Plus (TrueType)"="LXGWNeoXiHeiPlus.ttf"`, preserves minimal `MS Shell Dlg` / `MS Shell Dlg 2` + `FontLink\SystemLink` + `RGB FontSmoothing` (`FontSmoothing=2`, `FontSmoothingType=2`, `FontSmoothingOrientation=1`), and actively clears legacy `Software\Wine\Fonts\Replacements` hijacking.
  - Known remaining gap: Registry/SFNT tables verified in isolated CLI init; post-reboot GUI screenshot of a live Win32 CJK `MessageBox` dialog confirming zero `□□` boxes is still pending.
- **Third-Party Layer Boundaries**: `DXVK-macOS` (`Gcenx`) and `DXMT` (`3Shain`) are D3D10/11 only (`FL_11_1`), failing games that hard-require DX12 or `FL_12_x`.

---

## 5. Prioritized Next-Step Roadmap (3 Items)

### P0 — Post-Reboot GPU Recovery, Win32 CJK Dialog Visual Check & Offline GravityMark Shader Forensics
- **Files**: `tools/gptk-x86/gptk-x86`, offline `shaders_310.v134.db` / crash shader hashes (`ps_main{aab9f0b8,6b0cbf0b,31e3d747}`, `cs_1ddb020e_efbdaf8edf9ec78d3d5`).
- **Actions**:
  1. **Reboot macOS** first, then verify `ioreg` shows `recoveryCount=0`, `GPU Activity(%)` near idle (`<10%`), and run `/Applications/Port86.app/Contents/Resources/bin/gptk-x86 doctor --json`.
  2. Create a disposable prefix (`/tmp/p86_cjk_gui`), run a minimal Win32 Unicode `MessageBoxW` test calling `MS Shell Dlg` / `MS Shell Dlg 2`, and inspect rendered glyph boxes to visually confirm `LXGWNeoXiHeiPlus.ttf` eliminates `□□`.
  3. **Offline only** (do NOT run GravityMark live): disassemble/inspect shaders matching `ps_main{aab9f0b8,6b0cbf0b,31e3d747}` and `cs_1ddb020e_efbdaf8edf9ec78d3d5` in `build/suites/gravitymark/` caches using `engine/mullion` `airconv_cli` and design an isolated minimal L2 reproducer.
- **Acceptance**: Clean `doctor --json` + `0` GPU resets; visual `MessageBoxW` shows crisp CJK text without `□□`; minimal L2 reproducer identified offline.

### P1 — Ghostrunner Case B (`user(reg)` GS Link Failure) & `TD-05` DCC Precision Narrowing
- **Files**:
  - `engine/mullion/src/d3d12/d3d12_pipeline_graphics.cpp` (`GeometryFunction`, `GeometryVariant`)
  - `engine/mullion/src/airconv/dxbc_converter_gs.cpp`
  - `tools/probes/d3d12_gs_discard_link.cpp` (`b7` reproducer using exact `D16_UNORM` / `2x RGBA16F` formats)
  - `engine/mullion/src/d3d12/d3d12_texture.cpp` (`WMTTextureUsageRenderTarget` non-RT gating)
- **Actions**:
  1. Isolate Case B in `d3d12_gs_discard_link.exe` after macOS reboot (`s7` stays stop-loss documented per `AGENTS.md` #20 unless a non-mesh GS path is chosen).
  2. Test narrowing `f6f0487` `WMTTextureUsageRenderTarget` omission strictly to placed / sub-32bpp (`A8`/`R8`) textures and verify `d3d12_placed_rt_rmw.exe` + FSR 2.2.1 Perf (`AbandonedWarehouse`) performance recovery (`~1.76 ms`).
- **Acceptance**: `d3d12_gs_discard_link` `b7` root-caused/passing; `d3d12_placed_rt_rmw` `0` mismatches under `MTL_DEBUG_LAYER=1`; FSR 2.2.1 `gpu_union p50` regression recovered.

### P2 — Non-GS Workload Coverage & `v0.2.0-preview` Release Hygiene
- **Files**: `tools/package-release.sh`, `tools/build-app.sh`, `tools/suites/`, `PLAN.md`, `PROGRESS.md`.
- **Actions**:
  1. Expand safe non-GS UE4/UE5 & indie DX11/DX12 validation on `Port86` across `d3dmetal` / `dxvk` / `dxmt`.
  2. When ready to cut `v0.2.0-preview`, package `D3DMetal-x86` tarball via `tools/package-release.sh`, tag both `GPTK_For_x86` & `Port86`, update `README.md` + `README.zh-CN.md` together in parity, and publish GitHub releases.
- **Acceptance**: Reproducible tarball + `.zip` + parity READMEs + zero leftover temp prefixes/processes.

---

## 6. Startup Self-Check Commands for the Next Harness

Run these **4 read-only checks** first after rebooting macOS:

```sh
# 1. Verify all 3 repositories are clean and on expected commits/branches
for repo in /Users/tesget/Documents/GPTK_For_x86 /Users/tesget/Documents/Port86 /Users/tesget/Documents/GPTK_For_x86/engine/mullion; do
  echo "=== $repo ==="
  git -C "$repo" status --short
  git -C "$repo" log -n 1 --oneline --decorate
done

# 2. Verify deployed /Applications/Port86.app bundle signature (pure CPU)
codesign --verify --deep --strict --verbose=2 /Applications/Port86.app

# 3. Verify GPU driver reset cleared after reboot (expect recoveryCount=0, low GPU Activity % & Total Power)
ioreg -r -c IOAccelerator -k IOPCIMatch | grep -Eo '"(recoveryCount|GPU Activity\(%\)|Total Power\(W\)|inUseVidMemoryBytes)"=[0-9]+'

# 4. Run bundled CLI hardware & runtime probe ONLY AFTER reboot confirms clean GPU state
/Applications/Port86.app/Contents/Resources/bin/gptk-x86 doctor --json
```
