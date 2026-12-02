# GPTK_For_x86 (`D3DMetal-x86` + `Port86`)

**English** | [简体中文](README.zh-CN.md)

**GPTK_For_x86** brings native **Direct-to-Metal (`D3D12` / `D3D11` / `D3D10` / `DXGI` → Metal 3)** Windows translation to **Intel `x86_64` Macs running macOS 26 (Tahoe)** with Metal 3–capable discrete GPUs (verified on **AMD Radeon RX 6750 GRE**, `AMDRadeonX6000MTLDriver`, `MTLGPUFamilyMac2` + `MTLGPUFamilyMetal3`), without introducing any Vulkan / MoltenVK middle layer.

> **Three-Repository Architecture**
> - **Main Workspace & Tooling (`GPTK_For_x86`, `GPL-3.0`)**: [github.com/Tesget512/GPTK_For_x86](https://github.com/Tesget512/GPTK_For_x86) — `gptk-x86` CLI, `gptk-x86-doctor` hardware probe, CrossOver `CX_ROOT` overlay installer, pluggable standalone Wine launcher, L1/L2 probes, suite runners, benchmarks, and technical docs.
> - **GUI Frontend (`Port86`, `MIT`)**: [github.com/Tesget512/Port86](https://github.com/Tesget512/Port86) — standalone native `x86_64` SwiftUI control center (`Port86.app`, Bundle ID `com.tesget512.port86`), cleanly split out via `git subtree split` so there is no duplicate copy in `GPTK_For_x86`.
> - **Translation Engine (`engine/mullion`, `LGPL-2.1`)**: [github.com/Tesget512/mullion](https://github.com/Tesget512/mullion) (branch `x86-d3dmetal`, `b0d397d`, forked from [`dttdrv/mullion`](https://github.com/dttdrv/mullion)) — core Direct3D-to-Metal translation DLLs + `winemetal.so` Unix thunk + `airconv` DXBC/DXIL-to-AIR compiler (`AIRCONV_VERSION=135`).

---

## Why `GPTK_For_x86` Exists

On native Intel `x86_64` macOS 26:
1. Stock Apple `D3DMetal` targets Apple Silicon (`ARM64` / `Apple7+` / `Metal 4`).
2. CrossOver `26.3`'s `cxcompatdb.so` (`set_graphics_backend`) checks `sysctl.proc_translated` and silently rejects `"d3dmetal"` and `"dxmt"` on native Intel `x86_64` Macs (`proc_translated == 0`), falling back to `wined3d`.
3. Non-Apple discrete AMD GPUs (`MTLGPUFamilyMac2` + `MTLGPUFamilyMetal3`) lack `MTLResidencySet`, `hasUnifiedMemory`, `Metal 4`, and `Apple9` placement sparse, and impose strict 32-attribute / 124-scalar stage-in limits, 32-byte constant buffer alignment, per-encoder residency requirements, and AMDGPU compiler/driver constraints.

**GPTK_For_x86** solves both engine and Wine hosting cleanly:
- **Engine (`D3DMetal-x86`, `AIRCONV_VERSION=135` / `b0d397d`)**: Ports `Mullion` to `!Apple7` / Non-UMA / Metal 3 with batched per-encoder fallback residency, discrete placement/DS/MSAA heaps, Mac2 D3D12+D3D11 varying projection & vector packing, `airconv` half-precision & RX 6750 GRE fixes, boundary counter sampling, MetalFX `MTLSharedEvent` sync, Release Extended HUD telemetry, clean `MTLBinaryArchive` error handling, the **`v134` general fixes**, and the **`v135` AIR control-flow safety fix**:
  1. Parallel 256-thread `sum_pipeline_statistics` & indirect resolver reduction + 56 B `mullion_draw_statistics` stride fix (`248.89 ms -> 0.041 ms` on RX 6750 GRE, >4,000× speedup).
  2. Wave-reduced DXBC `PSInvocations` (`air.simd_ballot.i64` + `ctpop` + `air.simd_is_first()`) avoiding per-pixel atomic contention and broken RX 6750 GRE `simd_is_helper_thread()`.
  3. Automatic `rasterization_enabled = false` for positionless (`void`) vertex shaders even when `DSVFormat` is set (`c0d733013f` PSO error eliminated).
  4. Metal 3.1 `globallycoherent` buffers via `air.atomic.global.load/store.i32` + `air.atomic.fence` (replacing crashing Metal 3.2 `air.*.device_coherent` on AMDGPU).
  5. Implicit SIMD-group execution barriers are now inserted only in AIR kernels at acyclic blocks that postdominate entry; divergent branches, helper calls, natural loops, and irreducible cycles are conservatively skipped, while explicit workgroup synchronization is preserved.
- **Pluggable Wine Layer (`gptk-x86` & `Port86.app`)**:
  1. **CrossOver Isolated Overlay (`--crossover`)**: Builds a per-bottle `CX_ROOT` overlay under `~/Library/Application Support/GPTK-x86/` using `CX_GRAPHICS_BACKEND=dxvk` (prepending `$CX_ROOT/lib/vkd3d-proton`), keeping `/Applications/CrossOver.app` **100% unmodified**.
  2. **Standalone Open-Source Wine (`--wine`, incl. Gcenx `macOS_Wine_builds`)**: Auto-detects `/Applications/Wine *.app/Contents/Resources/wine` (or `--wine auto` / custom Wine root + `WINEPREFIX`) and mounts `D3DMetal-x86` non-destructively via `WINEDLLPATH`, `WINEDLLOVERRIDES=...=b`, and `DYLD_FALLBACK_LIBRARY_PATH` (preserving `winemetal.so` Unix thunk `@rpath/{ntdll,winemac}.so` resolution and `WineWindow` `MullionMetalHost` presentation fallback).

---

## Verified Hardware & Baseline Capabilities

- **Verified Host**: `x86_64` macOS `26.7.2` (`Darwin 25.6.0`), 13th Gen Intel Core i5-13490F
- **Verified GPU**: AMD Radeon RX 6750 GRE (`0x1002:0x73df`, `AMDRadeonX6000MTLDriver`, 12 GB Non-UMA VRAM, `Mac2`, `Metal 3`)
- **Verified Windows Layer**: CrossOver `26.3.0` (`CX_ROOT` overlay, zero symlinks back into `/Applications/CrossOver.app`)

| Layer / Carrier | Status | Notes |
| :--- | :--- | :--- |
| **L1 Microsoft D3D12 Samples** | Verified | `DynamicIndexing` (92.02% exact vs WARP, MAE `0.033/255`), `ExecuteIndirect`, `Multithreading`, `MiniEngine` Sponza (177 SM 6.2 shaders, `61.5–126.75 FPS`) |
| **L2 Contract & Driver Suites** | `v134` GPU-verified; `v135` host/IR-verified | 5/5 `vkd3d-proton` suites (`100%`), core `dxil` 17/17, `d3d12_varyings` 11/12, `d3d11_varyings` 5/5, AMD `Smoldr` 7/8 (`8/8` GPU compute correct), and **13/13** post-`v134` safe sync/indirect/void-VS regression runs. `v135` adds the CFG/helper AIR fix with host and offline IR coverage; GPU safe-L2 remains scheduled for the next natural reboot. |
| **L3 FidelityFX FSR 2.2.1** | Verified | `AbandonedWarehouse` Perf `137.5–143.3 FPS`, Quality `91.9 FPS`, Native `57.6 FPS`; `Sponza-New` Quality `40.7 FPS`, Native `33.2 FPS` (`D3D12_ERRORS=NONE`) |
| **L3/L4 `GravityMark 1.89` (`1920x1080` Raster, 200k)** | Active Diagnosis (Stop-Loss) | Native Metal ceiling: `124.1 FPS` (`Score=20728`, `8.058 ms` avg). `v133` D3D12 averaged `0.5 FPS` (`1,988.42 ms`). `v134` eliminated `c0d733013f` PSO errors and brought clean D3D12 main frames to `5.50–10.11 ms`. `v135` removes the invalid non-uniform implicit AIR SIMD barrier, but a valid divergent probe still requires background-attributed telemetry and future safe-L2 confirmation; full GravityMark DX12 remains banned. |
| **L4 `Ghostrunner Demo`** | Stop-Loss Documented | Menu `116.6 FPS` (DX12) / `165.0 FPS` (DX11). Case A 6-slice `1024x1024x6 D16_UNORM` GS-emulated cubemap hang confirmed as driver/GS-emulation boundary (`AGENTS.md` #20); Case B (`user(reg)` on `discard` GS) open. |

See [docs/EXTERNAL_TECH_BRIEF.md](docs/EXTERNAL_TECH_BRIEF.md) and [docs/UPSTREAM_PR_PLAN.md](docs/UPSTREAM_PR_PLAN.md) for the complete technical debt ledger, upstream PR split blueprint, and open blockers.

---

## Quickstart

### 1. Clone Repositories

```sh
git clone https://github.com/Tesget512/GPTK_For_x86.git
cd GPTK_For_x86
git clone -b x86-d3dmetal https://github.com/Tesget512/mullion.git engine/mullion
# Optional: clone the standalone Port86 SwiftUI frontend alongside GPTK_For_x86
git clone https://github.com/Tesget512/Port86.git ../Port86
```

### 2. Build `D3DMetal-x86` Runtime (Optional if Using Prebuilt Release Archive)

Requires the self-contained `x86_64` toolchains under `toolchains/` (`llvm-darwin`, `llvm-mingw`, `wine` dev bundle, `venv` with `meson` + `ninja`) and Xcode `MetalToolchain`.

```sh
# Build winemetal.so + 8 Wine builtin DLLs (d3d10core, d3d11, d3d12, d3d12core, dxgi, nvapi64, nvngx, winemetal)
# Verified Mach-O x86_64, ad-hoc codesign, PE32+, and Wine builtin markers -> build/runtime/
./tools/build-runtime.sh
```

### 3. Hardware Check, CrossOver Overlay, or Standalone Gcenx Wine (CLI)

```sh
# 1. Probe Metal 3 GPU capabilities, CrossOver, standalone Wine builds, and runtime integrity
./tools/gptk-x86/gptk-x86 doctor
./tools/gptk-x86/gptk-x86 wines

# 2A. CrossOver Bottle mode: isolated CX_ROOT overlay (never modifies CrossOver.app)
./tools/gptk-x86/gptk-x86 install --crossover "MyGameBottle" --metalfx --msync
./tools/gptk-x86/gptk-x86 status --crossover "MyGameBottle"
./tools/gptk-x86/gptk-x86 run --crossover "MyGameBottle" --hud -- /path/to/game.exe

# 2B. Standalone Wine mode (auto-detects Gcenx /Applications/Wine *.app, or pass .app/root)
./tools/gptk-x86/gptk-x86 run --wine "/Applications/Wine Staging.app" --prefix ~/Games/pfx --hud -- /path/to/game.exe
# Or auto-select the first detected standalone Wine installation:
./tools/gptk-x86/gptk-x86 run --wine auto --prefix ~/Games/pfx --dry-run -- C:\\game.exe

# 3. Apple-GPTK-compatible launcher wrapper (supports both CrossOver bottles and Wine prefixes)
./tools/gptk-x86/gameportingtoolkit-x86 --hud --metalfx "MyGameBottle" /path/to/game.exe

# 4. Restore stock CrossOver bottle configuration at any time
./tools/gptk-x86/gptk-x86 uninstall --crossover "MyGameBottle"
```

### 4. Build & Launch the Native SwiftUI App (`Port86.app`)

```sh
# Option A: Build inside GPTK_For_x86 pointing at standalone Port86 checkout (../Port86 or --port86-dir)
RELEASE_VERSION=v0.1.0-preview ./tools/build-app.sh --port86-dir ../Port86
open "build/dist/Port86.app"

# Option B: Build directly inside the standalone Port86 repository with an extracted D3DMetal-x86 archive
# (cd ../Port86 && RELEASE_VERSION=v0.1.0-preview ./scripts/build-app.sh --d3dmetal-dir /path/to/D3DMetal-x86-v0.1.0-preview-macos-x86_64)
```

---

## Documentation

- [docs/GPTK_X86_GUIDE.md](docs/GPTK_X86_GUIDE.md) — User & architecture guide (`gptk-x86` CLI, `Port86.app`, CrossOver overlay & Gcenx standalone Wine modes, env vars)
- [docs/UPSTREAM_PR_PLAN.md](docs/UPSTREAM_PR_PLAN.md) — Upstream PR split blueprint for `dttdrv/mullion` (5 independent `[A]` PRs vs `[B]` AMD/Mac2 isolation boundaries)
- [docs/EXTERNAL_TECH_BRIEF.md](docs/EXTERNAL_TECH_BRIEF.md) — High-density architecture divergence inventory, technical debt ledger, and Case A/B analysis
- [docs/PHASE1_AUDIT.md](docs/PHASE1_AUDIT.md) — Initial Apple Silicon / Metal 4 / Non-UMA audit of upstream `Mullion`
- [docs/PHASE5_BENCHMARKS.md](docs/PHASE5_BENCHMARKS.md) — Fallback residency & command-encoding CPU microbenchmarks (`d3d12_overhead_bench`)
- [docs/L1_MICROSOFT_SAMPLES.md](docs/L1_MICROSOFT_SAMPLES.md) — Pinned Microsoft DirectX-Graphics-Samples & WARP readback validation
- [PLAN.md](PLAN.md) & [PROGRESS.md](PROGRESS.md) — Engineering roadmap & phase-by-phase verification logs

---

## License & Attribution

- **This repository (`GPTK_For_x86` CLI, `gptk-x86-doctor`, helpers, probes, and documentation)** is licensed under the **GNU General Public License v3.0 (`GPL-3.0`)** — see [LICENSE](LICENSE).
- **Standalone GUI frontend ([Tesget512/Port86](https://github.com/Tesget512/Port86))** is licensed separately under the **MIT License**.
- **Engine fork (`engine/mullion` / [Tesget512/mullion](https://github.com/Tesget512/mullion))** is derived from [`dttdrv/mullion`](https://github.com/dttdrv/mullion) (and `3Shain/dxmt`) and remains licensed under the **GNU Lesser General Public License v2.1 or later (`LGPL-2.1-or-later`)** (`engine/mullion/LICENSE`).
- **Bundled agent skill (`.agents/skills/parallels-cli/`)** retains its original **MIT License** (`.agents/skills/parallels-cli/LICENSE`).
- **Binary distribution note**: Prebuilt all-in-one bundles (`Port86.app` / `Port86-*.zip` containing `D3DMetal-x86` or `D3DMetal-x86-*.tar.gz`) that distribute compiled `engine/mullion` binaries alongside `GPL-3.0` tooling must comply with both `GPL-3.0` and `LGPL-2.1` corresponding-source obligations.

### Disclaimer

This project is an independent open-source compatibility and research effort. It is not affiliated with, endorsed by, or sponsored by Apple Inc., Microsoft Corporation, Advanced Micro Devices, Inc. (AMD), CodeWeavers, Inc., or Valve Corporation.
