# GPTK_For_x86 (`D3DMetal-x86`)

**English** | [简体中文](README.zh-CN.md)

**GPTK_For_x86** brings native **Direct-to-Metal (`D3D12` / `D3D11` / `D3D10` / `DXGI` → Metal 3)** Windows translation to **Intel `x86_64` Macs running macOS 26 (Tahoe)** with Metal 3–capable discrete GPUs (verified on **AMD Radeon RX 6750 GRE**, `AMDRadeonX6000MTLDriver`, `MTLGPUFamilyMac2` + `MTLGPUFamilyMetal3`), without introducing any Vulkan / MoltenVK middle layer.

> **Dual-Repository Layout**
> - **Main Workspace (`GPTK_For_x86`)**: [github.com/Tesget512/GPTK_For_x86](https://github.com/Tesget512/GPTK_For_x86) — `gptk-x86` CLI, `GPTK-x86 Patcher.app` (SwiftUI), `gptk-x86-doctor` hardware probe, CrossOver `CX_ROOT` overlay installer, L1/L2 probes, suite runners, benchmarks, and technical docs.
> - **Engine Fork (`engine/mullion`)**: [github.com/Tesget512/mullion](https://github.com/Tesget512/mullion) (branch `x86-d3dmetal`, forked from [`dttdrv/mullion`](https://github.com/dttdrv/mullion)) — core Direct3D-to-Metal translation DLLs + `winemetal.so` unix thunk + `airconv` DXBC/DXIL-to-AIR compiler (`AIRCONV_VERSION=133`).

---

## Why `GPTK_For_x86` Exists

On native Intel `x86_64` macOS 26:
1. Stock Apple `D3DMetal` targets Apple Silicon (`ARM64` / `Apple7+` / `Metal 4`).
2. CrossOver `26.3`'s `cxcompatdb.so` (`set_graphics_backend`) checks `sysctl.proc_translated` and silently rejects `"d3dmetal"` and `"dxmt"` on native Intel `x86_64` Macs (`proc_translated == 0`), falling back to `wined3d`.
3. Non-Apple discrete AMD GPUs (`MTLGPUFamilyMac2` + `MTLGPUFamilyMetal3`) lack `MTLResidencySet`, `hasUnifiedMemory`, `Metal 4`, and `Apple9` placement sparse, and impose strict 32-attribute / 124-scalar stage-in limits, 32-byte constant buffer alignment, per-encoder residency requirements, and AMDGPU compiler/driver constraints.

**GPTK_For_x86** solves both layers cleanly:
- **Engine (`D3DMetal-x86`)**: Ports `Mullion` to `!Apple7` / Non-UMA / Metal 3 with batched per-encoder fallback residency, discrete placement/DS/MSAA heaps, Mac2 D3D12+D3D11 varying projection & vector packing, `airconv` half-precision & RX 6750 GRE fixes, boundary counter sampling, MetalFX `MTLSharedEvent` sync, Release Extended HUD telemetry, and clean binary-archive error handling.
- **CrossOver Integration (`gptk-x86`)**: Installs an **isolated per-bottle `CX_ROOT` overlay** under `~/Library/Application Support/GPTK-x86/` using `CX_GRAPHICS_BACKEND=dxvk` (which has no Rosetta check and prepends `$CX_ROOT/lib/vkd3d-proton`), leaving `/Applications/CrossOver.app` **100% unmodified** with its original code signature intact.

---

## Verified Hardware & Baseline Capabilities

- **Verified Host**: `x86_64` macOS `26.7.2` (`Darwin 25.6.0`), 13th Gen Intel Core i5-13490F
- **Verified GPU**: AMD Radeon RX 6750 GRE (`0x1002:0x73df`, `AMDRadeonX6000MTLDriver`, 12 GB Non-UMA VRAM, `Mac2`, `Metal 3`)
- **Verified Windows Layer**: CrossOver `26.3.0` (`CX_ROOT` overlay, zero symlinks back into `/Applications/CrossOver.app`)

| Layer / Carrier | Status | Notes |
| :--- | :--- | :--- |
| **L1 Microsoft D3D12 Samples** | Verified | `DynamicIndexing` (92.02% exact vs WARP, MAE `0.033/255`), `ExecuteIndirect`, `Multithreading`, `MiniEngine` Sponza (177 SM 6.2 shaders, `61.5–126.75 FPS`) |
| **L2 Contract & Driver Suites** | Verified | 5/5 `vkd3d-proton` suites (`100%`), core `dxil` 17/17 (incl. `MTL_DEBUG_LAYER=1`), `d3d12_varyings` 11/12, `d3d11_varyings` 5/5, AMD `Smoldr` 7/8 (`8/8` GPU compute correct) |
| **L3 FidelityFX FSR 2.2.1** | Verified | `AbandonedWarehouse` Perf `137.5–143.3 FPS`, Quality `91.9 FPS`, Native `57.6 FPS`; `Sponza-New` Quality `40.7 FPS`, Native `33.2 FPS` (`D3D12_ERRORS=NONE`) |
| **L4 Active (`Ghostrunner Demo`)** | Partial / Active Investigation | Menu `116.6 FPS` (DX12) / `165.0 FPS` (DX11, `v32=0`); brief in-level entry (`~26.5–32.5 FPS`). Known active blockers: GS cubemap `Code=2` timeout (Case A, reproduced in L2 `s7`) & 8 GS `discard + user(reg)` PSO link failures (Case B) |

See [docs/EXTERNAL_TECH_BRIEF.md](docs/EXTERNAL_TECH_BRIEF.md) for the complete technical debt ledger, upstream commit breakdown, and open blockers.

---

## Quickstart

### 1. Clone Both Repositories

```sh
git clone https://github.com/Tesget512/GPTK_For_x86.git
cd GPTK_For_x86
git clone -b x86-d3dmetal https://github.com/Tesget512/mullion.git engine/mullion
```

### 2. Build `D3DMetal-x86` Runtime (Optional if Using Prebuilt Release Archive)

Requires the self-contained `x86_64` toolchains under `toolchains/` (`llvm-darwin`, `llvm-mingw`, `wine` dev bundle, `venv` with `meson` + `ninja`) and Xcode `MetalToolchain`.

```sh
# Build winemetal.so + 8 Wine builtin DLLs (d3d10core, d3d11, d3d12, d3d12core, dxgi, nvapi64, nvngx, winemetal)
# Verified Mach-O x86_64, ad-hoc codesign, PE32+, and Wine builtin markers -> build/runtime/
./tools/build-runtime.sh
```

### 3. Hardware Check & CrossOver Bottle Patching (CLI)

```sh
# 1. Probe Metal 3 GPU capabilities, Non-UMA support, and runtime integrity
./tools/gptk-x86/gptk-x86 doctor

# 2. Patch a CrossOver bottle safely via isolated CX_ROOT overlay (never modifies CrossOver.app)
./tools/gptk-x86/gptk-x86 install --crossover "MyGameBottle" --metalfx --msync

# 3. Verify SHA-256 checksums & bottle config
./tools/gptk-x86/gptk-x86 status --crossover "MyGameBottle"

# 4. Launch a Windows executable with Extended Metal HUD enabled
./tools/gptk-x86/gptk-x86 run --crossover "MyGameBottle" --hud -- /path/to/game.exe
# Or use the GPTK-compatible wrapper:
./tools/gptk-x86/gameportingtoolkit-x86 --hud --metalfx "MyGameBottle" /path/to/game.exe

# 5. Restore stock CrossOver bottle configuration at any time
./tools/gptk-x86/gptk-x86 uninstall --crossover "MyGameBottle"
```

### 4. Build & Launch the Native SwiftUI App (`GPTK-x86 Patcher.app`)

```sh
# Uses Xcode macOS SDK toolchain cleanly (do not add mingw to PATH)
./tools/build-app.sh
open "build/dist/GPTK-x86 Patcher.app"
```

---

## Documentation

- [docs/GPTK_X86_GUIDE.md](docs/GPTK_X86_GUIDE.md) — User & architecture guide (`gptk-x86` CLI, `GPTK-x86 Patcher.app`, CrossOver overlay layout, env vars)
- [docs/EXTERNAL_TECH_BRIEF.md](docs/EXTERNAL_TECH_BRIEF.md) — High-density architecture divergence inventory, technical debt ledger, and Case A/B analysis
- [docs/PHASE1_AUDIT.md](docs/PHASE1_AUDIT.md) — Initial Apple Silicon / Metal 4 / Non-UMA audit of upstream `Mullion`
- [docs/PHASE5_BENCHMARKS.md](docs/PHASE5_BENCHMARKS.md) — Fallback residency & command-encoding CPU microbenchmarks (`d3d12_overhead_bench`)
- [docs/L1_MICROSOFT_SAMPLES.md](docs/L1_MICROSOFT_SAMPLES.md) — Pinned Microsoft DirectX-Graphics-Samples & WARP readback validation
- [PLAN.md](PLAN.md) & [PROGRESS.md](PROGRESS.md) — Engineering roadmap & phase-by-phase verification logs

---

## License & Attribution

- **This repository (`GPTK_For_x86` CLI, `GPTK-x86 Patcher.app`, helpers, probes, and documentation)** is licensed under the **GNU General Public License v3.0 (`GPL-3.0`)** — see [LICENSE](LICENSE).
- **Engine fork (`engine/mullion` / [Tesget512/mullion](https://github.com/Tesget512/mullion))** is derived from [`dttdrv/mullion`](https://github.com/dttdrv/mullion) (and `3Shain/dxmt`) and remains licensed under the **GNU Lesser General Public License v2.1 or later (`LGPL-2.1-or-later`)** (`engine/mullion/LICENSE`).
- **Bundled agent skill (`.agents/skills/parallels-cli/`)** retains its original **MIT License** (`.agents/skills/parallels-cli/LICENSE`).
- **Binary distribution note**: Prebuilt bundles (`GPTK-x86 Patcher.app` or `D3DMetal-x86-*.tar.gz`) that distribute compiled `engine/mullion` binaries alongside `GPL-3.0` tooling must comply with both `GPL-3.0` and `LGPL-2.1` corresponding-source obligations.

### Disclaimer

This project is an independent open-source compatibility and research effort. It is not affiliated with, endorsed by, or sponsored by Apple Inc., Microsoft Corporation, Advanced Micro Devices, Inc. (AMD), CodeWeavers, Inc., or Valve Corporation.
