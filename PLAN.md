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

### Phase 5 Follow-up: 已记录的基线

- [x] 在 RX 6750 GRE 上独立复现 DXIL 像素 helper 查询使 64 位原子写入被跳过；v128 候选仅门控该实测设备，波操作和高争用计算另列。
- [x] 构建并隔离验证 v128 候选；保留正式 v126、Steam 磁盘部署 v128、暂存 v129 和未提交实验的区别。
- [x] **M0 冻结基线、M1 能力矩阵**：[基线与能力矩阵](docs/PBZ_M0_M1_BASELINE.md)保留模块指纹、命令、历史回读及未验证项。历史 v129 `narrow` 的普通与索引邻接各 40/40 只覆盖一次 DXIL 诊断配置，不证明默认路径、DXBC、真 GS、compute 或游戏已通过。

## 当前主线：DXIL 与标准 DX12 负载（2026-11-23）

M2 止损收口：保留 `786cd97` 及其前序已验证提交；不合入未完成回归的 PSO 预算候选，不再扩充 M2B 负例和 M2C 缓存矩阵。收口不等于整体验收。启动器和所选引擎基线使用 AIR cache v130，不清理旧部署缓存。

继续以 Mullion 直接转译到 Metal 3，不修改 Apple D3DMetal 黑盒，也不新增 Vulkan 中间层。每个主要里程碑前 fetch `dttdrv/mullion` 的 `main`，在隔离分支评估 merge/rebase；先查上游已有实现、测试及问题记录。硬件适配限于可复现、作用域明确的能力分支。编译超时或 XPC 中断先定位 DXIL、AIR 生成、Metal 链接、GPU 提交各阶段；未经同输入对照，不归因为 AIR 错误或硬件不支持。

| 梯队 | 负载与证据 |
| --- | --- |
| L1 标准样例 | 微软 DirectX-Graphics-Samples：DynamicIndexing、ExecuteIndirect、Multithreading，随后 MiniEngine。固定源提交、编译配置、着色器目标、资源和运行时指纹；有限时运行并核对输出。以固定版本的构建参数和字节码为准：`68a2b1e` 的 DynamicIndexing 用 DXC `vs_6_0` / `ps_6_0`；README 的 SM 5.1 描述不是此版本的编译目标。只编译着色器不算样例通过。 |
| L2 契约对照 | 先复用 Mullion 已有 DXIL、Wave、SM 6.6 和 indirect 正例，再选 vkd3d-proton / DXMT 的高频契约覆盖；按真实加载模块、阶段返回码和读回判定，跳过不计为通过。 |
| L3 轻量引擎 | 选合法可复现、无反作弊的 UE/Unity DX12 Demo，记录固定场景、画面和日志，覆盖 bindless、PSO 编译及帧缓冲切换。候选与可运行产物需先确认。 |
| L4 商业应用 | PBZ 等只做端到端回归；失败尽量提取为独立标准 API 复现。未获对应授权，不改装或启动 Steam 瓶。 |

1. **P0 DXIL**：优先做动态索引、Wave/SIMD、StructuredBuffer、UAV 原子及 16-bit 的 SM 6.0–6.6 正例。先跑已有测试，按阶段保存失败证据；不把单个着色器通过外推为整个 Shader Model 支持。
2. **P0 Bindless / 驻留**：用标准描述符负载验证 Argument Buffer 布局和非 UMA 的批量资源声明，正确性通过后再评估 CPU 开销。
3. **P1 显存与同步**：以 aliasing、graphics/compute 可见性为正例，验证 barrier、fence/event 与资源生命周期，不混同驻留和同步。
4. **P1 Compute / ExecuteIndirect**：验证 GPU 生成参数、计数缓冲与绘制结果，再定位需要的命令池和 compute ICB 边界。
5. **P2 录制、DXGI 与诊断**：验证多线程录制、交换链与资源生命周期，优先复用已有 shader dump 和 capture 路径。

延续分支和逐检查点 Git 提交规则。直接路线需要叠加兼容层、破坏 API 契约，或两轮有限调试仍不收敛时，停止该路线并报告证据、回滚点和备选方案。

## 历史里程碑（保留验收口径）

### 主线与范围

- **目标**：按 Windows、D3D 和 Metal 的接口契约建设通用转译层，优先完善 D3D12，复用 DXGI、Wine 和 Metal 底座，后续按各 API 的独立证据扩展。PBZ 仅在验收阶段提供真实负载。游戏身份、资产、场景和 shader hash 不参与实现选路；hash 只用于证据关联与缓存身份。
- **保留现有边界**：Wine 处理 Win32、PE 装载和系统 API；DXGI/D3D12 与 Mullion 处理设备、资源、PSO 和提交；airconv 负责 DXBC/DXIL 到 AIR；Unix thunk 通向原生 Metal。保留 Metal 3、非 UMA、显式同步和隔离 overlay。先复用现有组件，不重写 Wine、不引入新的转译中间层。
- **以真实能力为准**：复用现有设备查询；只在需要的 PSO 边界使用已验证的能力值。RX 6750 GRE 的 32 字段、124 分量（含系统值）是当前普通链接探针观察到的约束，不是所有 GPU 的统一上限。单独记录原生能力、已验证模拟、未知和不支持；查询到 API/Tier 不能当作回读通过。硬件门控须先有独立原生探针、最小作用范围和回归对照。

### M2：普通阶段接口

- [x] **M2A，先定契约和最小复现（仅基线交付完成）**。从干净 `b84266ff46dfc8cffaf8ee802dde49d37fa2c7b6` 开独立引擎分支和 worktree。复用 [varying 测试](engine/mullion/tests/d3d12/d3d12_varyings.cpp)和 [DXBC/DXIL 前端](engine/mullion/tests/d3d12/d3d12_test.hpp)，只补合成用例和断言，不搬入 v129 运行时代码。[实机基线](docs/M2A_VARYING_BASELINE.md)覆盖两种格式的普通 VS→PS、无 GS 的索引邻接、分量掩码和接口预算，记录输入、实际加载模块、最早失败阶段及预期和实测像素，单列非渲染结果。超预算例仍失败；运行时修复不属于本项。
- [ ] **M2B，统一普通 VS/PS 接口（另行批准）**。在 [现有 graphics PSO 路径](engine/mullion/src/d3d12/d3d12_pipeline_graphics.cpp)复用 airconv 的签名解析和反射，在 VS/PS 编译前形成一份两端共享的接口布局。按语义和索引匹配类型、实际读写分量及插值，区分系统值与用户数据；只删除消费者不需要且不影响固定功能的输出。只有复现确实超预算时，才在合法同类字段内做确定性打包。保持普通与索引邻接同一接口规则；不为解决预算而把普通 draw 改走 GS 或 mesh。覆盖合法贴边正例、不能合法装入 Metal 预算的字段与分量负例，以及不兼容签名；区分 D3D 输入违规与后端能力限制，不擅自填补缺失分量。
- [ ] **M2C，缓存和默认路径验收（逐项提交）**。沿用 [现有 shader/PSO 缓存](engine/mullion/src/mullion/mullion_shader_cache.cpp)，核对键和设备命名空间，只补尚未覆盖、确实影响产物的依赖。改动代码生成时递增 `AIRCONV_VERSION`，同步解析该版本的工具；不覆盖旧 v126/v128/v129 证据。RX 6750 GRE 上 DXBC、DXIL 的 `narrow` 分别要求普通 40/40、索引邻接 40/40；同时覆盖四个颜色分量、类型、插值及普通接口中保留的系统值。默认设置下，每种格式至少做 3 对冷、热缓存运行，分别在新进程填充和读取，实测命中、改变产物身份后不复用旧键，以及无缓存时输出一致。另用 Metal 验证层和既有 D3D12 基础用例复查；若改动共享代码，加入 D3D11/DXGI 冒烟对照。

**M2 验收口径**：正例须有明确的像素断言、GPU 回读和成功退出；预期拒绝的用例须在预定阶段给出正确原因且不提交 draw，无需回读。D3D 合法但后端无法表达的输入记为能力限制，不算支持。历史 `PIXEL_CULL=all`、`CULL_MESH_ONLY=0` 仅供定位，不能替代默认验收；距离正负例归 M3。PBZ 普通 PSO 留到 M6 核对，只有已有合法可复现的同输入材料才额外做离线对照。缺少材料时标“未知”，既不阻塞合成验收，也不算游戏通过。

### 后续独立里程碑

| 阶段 | 首选路径 | 通过标准与边界 |
| --- | --- | --- |
| **M3：几何、裁剪与 mesh** | 先补负裁剪/剔除用例。分别验证普通 VS→PS 的适用裁剪、无 GS 的 mesh-only 与 object+mesh、真 GS/细分/streamout、真实 DXIL AS/MS 和间接 mesh；复用 M2 的数据定义，不强制共用装箱规则。 | 依据 API 验证正例输出、负例应保留及应剔除的像素、streamout 内容/计数、直接与间接子用例。缺失输入追溯合法生产者，不能任意填零。GPU timeout、XPC 和未支持组合单列，不改全局选路掩盖失败。 |
| **M4：编译与同步** | 先利用 [compute PSO](engine/mullion/src/d3d12/d3d12_pipeline_compute.cpp)和 [现有延迟编译](engine/mullion/src/d3d12/d3d12_deferred_pipeline.hpp)打通按 shader/PSO 身份记录的阶段结果；单独对照同步/异步编译与 untracked 跨 encoder 可见性。 | 用有限时合成任务记录转换、Metal 编译、XPC、提交、读回、耗时及最终状态。只考虑有 API 依据的有限重试；不能取消的驱动调用不伪报成功或宣称已解决等待。在对应 encoder 验证显式 fence/事件，不把驻留等同同步，不以降低线程并发掩盖默认原子读回错误。 |
| **M5：字体与 UI** | 用固定且可复现的中英文、字体集和窗口尺寸，复用 Wine 的字体路径，逐层检查字体回退、glyph、CPU 栅格、atlas 上传/回读、采样、混合及最终 UI。 | 三次一致的 glyph/像素结果；独立包含故意缺字和 atlas/渲染对照，定位第一个失败层。单独验证 UI，不等待 3D 主体恢复，不修改游戏字体或资源。 |
| **M6：应用与通用回归** | 先跑现有 D3D12 测试与 Alloy（显式有限帧和超时）。另获授权后，用 `gptk-x86 run` 在 `Steam` 瓶内经 Steam 以 AppID `4115450` 启动；先核验启动参数、超时和进程收尾，不从游戏目录直启。 | 存档、位置和设置固定，限时复测至少 3 次。核对实际加载的 VC++、Steam API、D3D/Unix 模块、缓存与候选指纹；对比同输入普通、GS、compute 的错误及场景、字体结果。`Failed to load SteamAPI` 记为启动阻塞，不能用来判断渲染。未加载候选、缺少同场景基线或只见 HUD，均不能算通过。Steam 改装和回滚需另行授权。 |
| **M7：可选对标，不是主线依赖** | DXVK、DXMT 只作为适用 D3D10/11 的对照；vkd3d-proton/MoltenVK 或 NVK 不引入当前 Metal 3 主线。 | 仅当目标设备有可核实 provider，并验证实际需要的 descriptor、robustness、push descriptor、稀疏/布局和 denorm 语义后，才独立评估 Vulkan。能力或维护成本不成立则停止。 |

非目标 AMD/Intel GPU 没有实测就保留“未知”。新增设备或 D3D10/11、系统 API 能力时，先运行同一通用基准并逐层记录，不因某个游戏可启动而宣称扩大了兼容范围。功能和回读正确后才比较性能；不混入同一个修复提交。

### Git 检查点与停线规则

1. **开工前**：记录 API 契约、最小复现、已有入口、基线 commit、测试目标和超时；在所属仓库从已知基线开分支。引擎实验放独立 worktree、构建目录、Wine 前缀和日志/缓存目录。保留 v129 差异与原文件，不默认应用、提交、回退或 stash；不得写入正式 CrossOver、Steam 或旧证据。若需修改根仓库尚未跟踪的源码，先审查相应文件并建立独立范围的基线，不把整个未跟踪目录入库。
2. **每个独立节点**：先核对差异及验证输出，再 `git add -- <paths>`、`git diff --cached --check`、`git commit`。建议分别交付“最小复现与预期”“阶段接口”“缓存契约与回归”；仅证据验证节点在根仓库提交 [PROGRESS.md](PROGRESS.md) 中的命令、环境、commit、结果与限制，不作空提交。源码、测试和项目文档按所有权入各自仓库，排除构建目录、缓存、游戏资产、工具链、原始日志和敏感信息。未获授权不推送。
3. **遇阻即停**：如果最短路线必须叠加兼容层、引入大范围临时逻辑、借特定游戏数据改默认语义、虚报能力，或在已有探针和有限排查后仍无法稳定复现/规避挂起，停止该路线。报告最小复现、实际失败、原因的证据边界、已提交的回滚点与更简单的可选路线；未获方向不加变通逻辑。

> [!IMPORTANT]
> 计划修订不授权代码实现。首个审批只开放 M2A 的隔离分支、合成测试和实机验证；M2B/M2C 的运行时代码、M3 以后及 Steam 操作不随之获批。
