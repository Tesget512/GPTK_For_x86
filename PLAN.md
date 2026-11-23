# GPTK-x86 & D3DMetal-x86 Engineering Plan

## Mission
Extend the Game Porting Toolkit (GPTK) ecosystem to `x86_64` macOS 26 (Tahoe) with Metal-capable GPUs (AMD/Intel), and build a native `x86_64` Direct-to-Metal D3D12/D3D11/D3D10/DXGI runtime (`D3DMetal-x86`, derived from `dttdrv/mullion` / `3Shain/dxmt`) that runs Windows DX12 games with minimal overhead (no Vulkan/MoltenVK middleman).

## Verified Host & Hardware Baseline
- **OS**: macOS `26.7.2` (Build `25G332`, Darwin `25.6.0` `x86_64`)
- **CPU**: 13th Gen Intel Core i5-13490F
- **GPU**: AMD Radeon RX 6750 GRE (Vendor `0x1002`, Device `0x73df`, 12 GB VRAM, `AMDRadeonX6000MTLDriver` / `GFX10_MtlDevice`)
- **Metal Capabilities**: `MTLGPUFamilyMac2`, `Common1..3`, `Metal3` (no `Apple*` family, no `Metal4`), Metal 3.1/3.2, Tier 2 Argument Buffers (`2048` samplers), Tier 2 RW Textures + ROV, Mesh Shaders, VRS, Render/Compute ICBs, Compute Ray Tracing, Barycentrics, `MTLBinaryArchive`, `MTLFXSpatialScaler` & `MTFXTemporalScaler`.
- **Measured AMDGPU Driver Constraints**:
  1. `newResidencySetWithDescriptor` returns `nil` (`MTLResidencySet` unsupported).
  2. `hasUnifiedMemory == false`; `MTLHeap` with `MTLStorageModeShared` aborts (`Shared storage mode disallowed`).
  3. `[device supportsPlacementSparse]` responds `YES` via `_MTLDevice` but throws `NSInvalidArgumentException` (`unrecognized selector` on `GFX10_MtlDevice`).
  4. `setShouldMaximizeConcurrentCompilation` is unsafe on AMDGPU in macOS 26.
  5. `supportsFunctionPointersFromRender`, `supportsRaytracingFromRender`, `supportsRenderDynamicLibraries`, and `supportsCounterSampling(.atStageBoundary / .atTileDispatchBoundary)` are `false`.
  6. 64-bit `atomic_fetch_max_explicit` on `device atomic_ulong*` fails MSL 3.1 compilation on this driver.

---

## Phased Roadmap

### Phase 0: Environment, Documentation, Repository & Toolchain Bootstrap
- Create governance and tracking files: `PLAN.md`, `PROGRESS.md`, `AGENTS.md`.
- Clone primary engine (`dttdrv/mullion` -> `engine/mullion`, branch `x86-d3dmetal`) and reference repositories (`refs/macos-amd-dx12-research`, `refs/m1-gpu-translation-notes`, `refs/d3d12-metal`) via Clash proxy `http://127.0.0.1:7890`.
- Install/build reproducible x86_64 toolchains in `toolchains/`:
  - `meson` (Homebrew bottle)
  - Xcode `MetalToolchain` (`xcodebuild -downloadComponent MetalToolchain`)
  - Prebuilt Wine x86_64 macOS dev bundle (`v8.16-3shain`)
  - Prebuilt `llvm-mingw` universal (`20260908-ucrt-macos-universal`)
  - LLVM 15 (`llvmorg-15.0.7`) static libraries for `x86_64-apple-darwin`

### Phase 1: Baseline x86_64 Build Verification & Complete Source Audit
- Build unmodified `engine/mullion` for `x86_64` (`build-win64.txt`) into `build/install-baseline`.
- Audit all Apple-Silicon / Metal 4 / UMA / ResidencySet / PlacementSparse / AMDGPU assumptions in `engine/mullion/src/` and document exact file/line findings in `docs/PHASE1_AUDIT.md`.
- Inspect `engine/mullion/tests/` and `airconv_cli` test infrastructure.

### Phase 2: `D3DMetal-x86` Core Engine Port
- Implement emulated `WMTResidencySet` backed by batched `useResources:count:usage:stages:` / `useHeaps:count:stages:` tracking when `newResidencySetWithDescriptor` is unavailable.
- Support discrete GPU (`!hasUnifiedMemory`) memory heaps (`MTLStorageModePrivate` placement heaps, `MTLStorageModeShared` buffers / `StorageModeManaged` staging or textures, non-UMA `D3D12_FEATURE_DATA_ARCHITECTURE1` L1/L0 pools).
- Guard `supportsPlacementSparse` (never invoke on non-`Apple9` GPUs), `setShouldMaximizeConcurrentCompilation` on AMDGPU, and force Metal 3 path when `MTLGPUFamilyMetal4` is absent.
- Dynamic `MTLDevice` capability probing for `MTLGPUFamilyMac2` + `Metal3` (disabling unsupported render-stage raytracing/function pointers/64-bit atomic workarounds cleanly without lying about hardware features).
- Ensure `airconv` DXIL/DXBC -> Metal AIR emission is compatible with `MTLGPUFamilyMac2` + AMD Metal compiler.

### Phase 3: Real-GPU Verification & Regression Suite (`AMD Radeon RX 6750 GRE`) [x]
- [x] Run `airconv` standalone shader conversion tests on macOS.
- [x] Build and run native macOS GPU compute/render/D3D12 tests and Win32 x86_64 D3D12 test binaries under native x86_64 Wine / CrossOver against real hardware.
- [x] Cross-check with portable D3D12 tests from `refs/d3d12-metal` (Alloy).

### Phase 4: GPTK x86_64 Compatibility & Packaging [x]
- [x] Build `gptk-x86` CLI/installer supporting CrossOver 26.3 bottles (isolated `CX_ROOT` overlay + `CX_GRAPHICS_BACKEND=dxvk` -> `lib/vkd3d-proton` for native Intel `x86_64`) and `x86_64` Wine prefixes.
- [x] Implement `gptk-x86 doctor` / native `gptk-x86-doctor` Metal hardware probe, `MTL_HUD_ENABLED=1` integration, `D3DM_ENABLE_METALFX` / `D3DM_SUPPORT_DXR=0` & `MetalFX` Spatial/Temporal support, and `gptk-x86 cache` management for `shaders_310.v126.db` + `MTLBinaryArchive` shards.
- [x] Provide `gameportingtoolkit-x86` wrapper, `docs/GPTK_X86_GUIDE.md`, and reproducible release bundler (`tools/package-release.sh`).

### Phase 5: Performance Profiling, Overhead Minimization & Final Release Verification [x]
- [x] Profile and optimize fallback residency & encoding overhead (`winemetal_unix.c`: `classify_mtl_allocation` class cache, generation-tracked `MullionFallbackResidencySet`, once-per-`(MTLCommandBuffer, merged_gen)` `useHeaps:`/`useResources:` via `MullionQueueResidencyState` 64-slot cache + `pending_counter_samples_active` fast guard), with benchmarks in `docs/PHASE5_BENCHMARKS.md` (`1.86×` speedup on 536-resource `residency_heavy`, `46.754 ms` on 120k `draw_calls`).
- [x] Enable and expand Metal Performance HUD (`MTL_HUD_ENABLED=1`) in Release builds (`D3DMetal-x86` heading + throttled 4 Hz AMD GPU time EMA, clamped Non-UMA VRAM, `MTLBinaryArchive` PSO hits/misses, residency mode, MetalFX, DXR tier + `MULLION_HUD_EXTENDED=0` / `MULLION_HUD_LOG=1` controls).
- [x] Build self-contained native macOS SwiftUI app `build/dist/GPTK-x86 Patcher.app` (`apps/GPTK-x86-Patcher/`, `tools/build-app.sh`, `tools/make-app-icon.swift`) and extend `tools/gptk-x86/gptk-x86` (`bottles [--json]`, `../runtime` auto-discovery, full ON/OFF toggle pairs on `install` and `run`).
- [x] Produce final signed `.app` `.zip` + `.tar.gz` bundles, complete E2E / GUI / `MTL_DEBUG_LAYER=1` / regression verification, and verify `/Applications/CrossOver.app` remains unmodified (`codesign --verify --deep --strict` exits `0`).

### Phase 5 Follow-up · 《影之刃零》场景黑屏

- [x] 在 RX 6750 GRE 上复现并隔离像素着色器的 64 位原子写入失败。
- [x] 对照测试已发布运行时，核对像素 helper、波宽和高争用计算原子操作，确定候选补丁的适用范围；结果记录于 `PROGRESS.md`，候选默认仅门控 RX 6750 GRE。
- [x] 同步缓存版本并构建独立的 ad-hoc 签名测试版，在隔离前缀验证安装、运行和卸载；候选版本为 `AIRCONV_VERSION=128`，使用独立缓存与日志目录。
- [x] **M0 冻结基线**：记录源码快照、正式 v126、已部署 v128 与暂存 v129 的区别、Steam AppID/BuildID、模块哈希以及缓存/日志身份。未构建、部署或启动游戏。
- [x] **M1 能力矩阵**：按设备、DXBC/DXIL 和管线分开记录转换、Metal PSO、提交和 GPU 回读。在 [M0–M1 基线与能力矩阵](docs/PBZ_M0_M1_BASELINE.md)记录历史勘误、未测试格和原始证据；完成矩阵不等于通过回归。
- [ ] **M2 普通 VS→PS 阶段接口**：待单独批准。验证 DXBC/DXIL 的普通、索引邻接、字段/分量预算、距离正负例和冷热缓存，并对齐 PBZ 普通失败的 shader hash。
- [ ] **M3 GS/mesh**：独立验真 GS、streamout、真实 AS/MS 和间接 mesh；单列无 GS 的 mesh-only 与 object+mesh 诊断路径。
- [ ] **M4 compute 与同步**：按 shader hash 跟踪编译服务中断、有限重试和最终状态，独立验证跨 encoder 的显式同步。
- [ ] **M5 字体/UI**：固定中英文字符串，分阶段验证字体回退、glyph、atlas 读回、采样/混合与最终像素。
- [ ] **M6 游戏验收**：使用 `gptk-x86 run --crossover Steam` 以 AppID `4115450` 启动，不直接从游戏目录运行。相同存档、位置和设置至少三次限时复测，记录实际加载的 VC++、Steam API、D3D DLL、Unix 模块、缓存、三类 PSO 和场景/字体结果。
- [ ] **M7 可选 Vulkan 对照**：仅在 provider 和必需能力获证后做独立探针，不接入 D3D12 主线。
