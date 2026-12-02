# GPTK_For_x86 (`D3DMetal-x86` + `Port86`)

[English](README.md) | **简体中文**

**GPTK_For_x86** 为搭载 Metal 3 独立显卡的 **Intel `x86_64` Mac（macOS 26 Tahoe）** 带来原生的 **Direct-to-Metal（`D3D12` / `D3D11` / `D3D10` / `DXGI` → Metal 3）** Windows 图形转译能力（已在 **AMD Radeon RX 6750 GRE** / `AMDRadeonX6000MTLDriver`、`MTLGPUFamilyMac2` + `MTLGPUFamilyMetal3` 实机验证），全程不经过任何 Vulkan / MoltenVK 中间层。

> **三仓库协作架构**
> - **主仓库与工具链（`GPTK_For_x86`，`GPL-3.0`）**：[github.com/Tesget512/GPTK_For_x86](https://github.com/Tesget512/GPTK_For_x86) —— 包含 `gptk-x86` 命令行工具、`gptk-x86-doctor` 硬件探针、CrossOver `CX_ROOT` 隔离覆盖层安装器、可插拔独立 Wine 启动器、L1/L2 回归探针、套件测试脚本、微基准与技术文档。
> - **独立图形界面前端（`Port86`，`MIT`）**：[github.com/Tesget512/Port86](https://github.com/Tesget512/Port86) —— 原生 `x86_64` SwiftUI 控制中心（`Port86.app`，Bundle ID `com.tesget512.port86`），已通过 `git subtree split` 拆仓独立维护，主仓库不再保留重复代码副本。
> - **转译引擎分支（`engine/mullion`，`LGPL-2.1`）**：[github.com/Tesget512/mullion](https://github.com/Tesget512/mullion)（`x86-d3dmetal` 分支，`b0d397d`，Fork 自 [`dttdrv/mullion`](https://github.com/dttdrv/mullion)）—— 核心 Direct3D-to-Metal 转译 DLLs、`winemetal.so` Unix thunk 以及 `airconv` DXBC/DXIL → AIR 编译器（`AIRCONV_VERSION=135`）。

---

## 为什么需要 `GPTK_For_x86`

在原生 Intel `x86_64` macOS 26 环境下：
1. 苹果官方原版 `D3DMetal` 仅面向 Apple Silicon（`ARM64` / `Apple7+` / `Metal 4`）。
2. CrossOver `26.3` 内置的 `cxcompatdb.so`（`set_graphics_backend`）会在启用 `"d3dmetal"` 或 `"dxmt"` 时检查 `sysctl.proc_translated`，在原生 Intel `x86_64` Mac 上直接拒绝并静默回退到 `wined3d`（`proc_translated == 0`）。
3. 非苹果离散 AMD 显卡（`MTLGPUFamilyMac2` + `MTLGPUFamilyMetal3`）缺少 `MTLResidencySet`、`hasUnifiedMemory`、`Metal 4` 与 `Apple9` Placement Sparse，同时存在 32 个 stage-in 属性 / 124 个标量分量上限、32 字节常量缓冲偏移对齐、逐编码器资源驻留要求及多项 AMDGPU 驱动/编译器限制。

**GPTK_For_x86** 从引擎层与 Wine 宿主层协同解决上述问题：
- **引擎层（`D3DMetal-x86`，`AIRCONV_VERSION=135` / `b0d397d`）**：将 `Mullion` 适配至 `!Apple7` / Non-UMA / Metal 3，提供逐编码器去重批量回退驻留、离散内存 `Private` 堆与 DS/MSAA 堆、D3D12+D3D11 `Mac2` Varying 签名投影与向量打包、`airconv` 半精度与 RX 6750 GRE 专项修复、边界计数器采样回退、MetalFX `MTLSharedEvent` 同步、Release 扩展性能 HUD 与清理后的 `MTLBinaryArchive` 错误处理，并合入 **`v134` 四项通用修复**及 **`v135` AIR 控制流安全修复**：
  1. 256 线程并行的 `sum_pipeline_statistics` 与间接统计归约，修复 `mullion_draw_statistics` 56 B 结构体步长错位（RX 6750 GRE 上耗时由 `248.89 ms` 降至 `0.041 ms`，加速 **>4,000×**）。
  2. Wave 归约版 DXBC `PSInvocations`（`air.simd_ballot.i64` + `ctpop` + `air.simd_is_first()`），消除逐像素原子争用并绕过 RX 6750 GRE 上异常的 `simd_is_helper_thread()`。
  3. 对无 `SV_Position` 输出（`void` 返回）的顶点着色器，即使绑定了 `DSVFormat` 也自动关闭 `rasterization_enabled`（`c0d733013f` PSO 报错清零）。
  4. 通过 `air.atomic.global.load/store.i32` + `air.atomic.fence` 启用 Metal 3.1 `globallycoherent` 缓冲区一致读写（替代在 AMDGPU 上触发 `MTLCompilerService` 崩溃的 Metal 3.2 `air.*.device_coherent`）。
  5. 隐式 SIMD-group 执行屏障只在 AIR kernel 中、无环且后支配入口的 block 插入；非统一分支、helper 调用、自然循环与不可归约循环均保守跳过，显式工作组同步保持不变。
- **可插拔 Wine 底座（`gptk-x86` & `Port86.app`）**：
  1. **CrossOver 隔离覆盖模式（`--crossover`）**：在 `~/Library/Application Support/GPTK-x86/` 下为每个容器构建独立 `CX_ROOT` 覆盖层，通过无 Rosetta 检查的 `CX_GRAPHICS_BACKEND=dxvk` 优先加载 `$CX_ROOT/lib/vkd3d-proton`，**100% 不触碰 `/Applications/CrossOver.app`**。
  2. **独立开源 Wine 模式（`--wine`，重点兼容 Gcenx `macOS_Wine_builds`）**：自动探测 `/Applications/Wine *.app/Contents/Resources/wine`（支持 `--wine auto`、`.app` 路径标准化与自定义 Wine 根目录 + `WINEPREFIX`），通过标准 `WINEDLLPATH`、`WINEDLLOVERRIDES=...=b` 与 `DYLD_FALLBACK_LIBRARY_PATH` 无损挂载 `D3DMetal-x86`（保持 `winemetal.so` `@rpath/{ntdll,winemac}.so` 解析与缺失 `macdrv_functions` 时的 `WineWindow` `MullionMetalHost` 呈现回退）。

---

## 已验证硬件与当前能力基线

- **验证主机**：`x86_64` macOS `26.7.2`（`Darwin 25.6.0`），13th Gen Intel Core i5-13490F
- **验证显卡**：AMD Radeon RX 6750 GRE（`0x1002:0x73df`，`AMDRadeonX6000MTLDriver`，12 GB 独立显存 / Non-UMA，`Mac2`，`Metal 3`）
- **验证运行环境**：CrossOver `26.3.0`（独立 `CX_ROOT` 覆盖层，零符号链接写穿 `/Applications/CrossOver.app`）

| 层次 / 验证载体 | 状态 | 实测说明 |
| :--- | :--- | :--- |
| **L1 微软 D3D12 官方样例** | 已验证 | `DynamicIndexing`（与 WARP 对比 `92.02%` 精确像素一致，MAE `0.033/255`）、`ExecuteIndirect`、`Multithreading`、`MiniEngine` Sponza（177 个 SM 6.2 着色器，`61.5–126.75 FPS`） |
| **L2 契约与驱动回归套件** | `v134` 已实机验证；`v135` 已做主机/IR 验证 | 5/5 `vkd3d-proton` 契约套件（`100%`）、核心 `dxil` 17/17、`d3d12_varyings` 11/12、`d3d11_varyings` 5/5、AMD `Smoldr` 7/8（`8/8` GPU 计算全部正确），以及 **`v134` 安全回归 13/13 全绿**。`v135` 新增的 CFG/helper AIR 修复已有主机单测与离线 IR 覆盖；GPU 安全 L2 留待下次自然重启。 |
| **L3 FidelityFX FSR 2.2.1** | 已验证 | `AbandonedWarehouse` Perf `137.5–143.3 FPS`、Quality `91.9 FPS`、Native `57.6 FPS`；`Sponza-New` Quality `40.7 FPS`、Native `33.2 FPS`（`D3D12_ERRORS=NONE`） |
| **L3/L4 `GravityMark 1.89`（`1920x1080` 光栅，20 万小行星）** | 离线止损排障中 | 原生 Metal 天花板 `124.1 FPS`（`Score=20728`，均值 `8.058 ms`）；`v133` D3D12 均值 `0.5 FPS`（`1,988.42 ms`）。`v134` 清除了 `c0d733013f` PSO 报错并将 D3D12 正常主帧压降至 `5.50–10.11 ms`。`v135` 已移除非统一隐式 AIR SIMD 屏障，但合法 divergent 探针仍需后台归因取证与后续安全 L2 确认，完整 GravityMark DX12 仍禁止运行。 |
| **L4 `Ghostrunner Demo`** | 已止损建档 | 菜单 `116.6 FPS`（DX12）/ `165.0 FPS`（DX11）。Case A（`1024x1024x6 D16_UNORM` 6 切片 GS 立方体贴图挂起）已定性为驱动/GS 仿真硬限制并写入 `AGENTS.md` #20；Case B（GS `discard + user(reg)` 链接）待定。 |

完整上游分叉清单、上游 PR 拆分蓝图与技术债台账请见 [docs/EXTERNAL_TECH_BRIEF.md](docs/EXTERNAL_TECH_BRIEF.md) 与 [docs/UPSTREAM_PR_PLAN.md](docs/UPSTREAM_PR_PLAN.md)。

---

## 快速上手

### 1. 克隆仓库

```sh
git clone https://github.com/Tesget512/GPTK_For_x86.git
cd GPTK_For_x86
git clone -b x86-d3dmetal https://github.com/Tesget512/mullion.git engine/mullion
# 可选：在同级目录克隆独立 Port86 SwiftUI 前端仓库
git clone https://github.com/Tesget512/Port86.git ../Port86
```

### 2. 从源码构建 `D3DMetal-x86` 运行时（如直接使用预编译包可跳过）

依赖 `toolchains/` 下的自包含 `x86_64` 工具链（`llvm-darwin`、`llvm-mingw`、`wine` 构建依赖库、含 `meson` + `ninja` 的 `venv`）以及 Xcode `MetalToolchain`。

```sh
# 编译 winemetal.so + 8 个 Wine 内建 DLL（d3d10core, d3d11, d3d12, d3d12core, dxgi, nvapi64, nvngx, winemetal）
# 自动校验 Mach-O x86_64、ad-hoc 签名、PE32+ 与 Wine builtin 标记并输出至 build/runtime/
./tools/build-runtime.sh
```

### 3. 硬件体检、CrossOver 覆盖层与 Gcenx 独立 Wine（CLI）

```sh
# 1. 检测 Metal 3 GPU 能力、CrossOver、本机独立 Wine 与运行时完整性
./tools/gptk-x86/gptk-x86 doctor
./tools/gptk-x86/gptk-x86 wines

# 2A. CrossOver 容器瓶模式：隔离 CX_ROOT 覆盖层（绝不修改 CrossOver.app）
./tools/gptk-x86/gptk-x86 install --crossover "MyGameBottle" --metalfx --msync
./tools/gptk-x86/gptk-x86 status --crossover "MyGameBottle"
./tools/gptk-x86/gptk-x86 run --crossover "MyGameBottle" --hud -- /path/to/game.exe

# 2B. 独立 Wine 模式（支持自动探测 Gcenx /Applications/Wine *.app，或传入 .app / Wine 根目录）
./tools/gptk-x86/gptk-x86 run --wine "/Applications/Wine Staging.app" --prefix ~/Games/pfx --hud -- /path/to/game.exe
# 或自动选用本机探测到的首个独立 Wine：
./tools/gptk-x86/gptk-x86 run --wine auto --prefix ~/Games/pfx --dry-run -- C:\\game.exe

# 3. GPTK 风格兼容包装命令（同时兼容 CrossOver 容器瓶与独立 Wine 前缀）
./tools/gptk-x86/gameportingtoolkit-x86 --hud --metalfx "MyGameBottle" /path/to/game.exe

# 4. 随时无损还原 CrossOver 原生容器配置
./tools/gptk-x86/gptk-x86 uninstall --crossover "MyGameBottle"
```

### 4. 构建并启动原生 SwiftUI 应用（`Port86.app`）

```sh
# 方式 A：在主仓库中自动定位 ../Port86（或通过 --port86-dir 指定独立仓库路径）并捆绑打包
RELEASE_VERSION=v0.1.0-preview ./tools/build-app.sh --port86-dir ../Port86
open "build/dist/Port86.app"

# 方式 B：直接在独立 Port86 仓库中配合预编译 D3DMetal-x86 发行包构建一体包
# (cd ../Port86 && RELEASE_VERSION=v0.1.0-preview ./scripts/build-app.sh --d3dmetal-dir /path/to/D3DMetal-x86-v0.1.0-preview-macos-x86_64)
```

---

## 相关文档索引

- [docs/GPTK_X86_GUIDE.md](docs/GPTK_X86_GUIDE.md) —— 用户与架构指南（`gptk-x86` CLI、`Port86.app`、CrossOver 覆盖层与 Gcenx 独立 Wine 模式、环境变量说明）
- [docs/UPSTREAM_PR_PLAN.md](docs/UPSTREAM_PR_PLAN.md) —— `dttdrv/mullion` 上游 PR 拆分蓝图（5 组零耦合 `[A]` PR 提案包与 `[B]` 硬件绕过隔离边界）
- [docs/EXTERNAL_TECH_BRIEF.md](docs/EXTERNAL_TECH_BRIEF.md) —— 面向外部评审的高密度架构差异清单、技术债台账与 Case A/B 分析
- [docs/PHASE1_AUDIT.md](docs/PHASE1_AUDIT.md) —— 上游 `Mullion` 的 Apple Silicon / Metal 4 / Non-UMA 初始源码审计
- [docs/PHASE5_BENCHMARKS.md](docs/PHASE5_BENCHMARKS.md) —— 回退驻留与命令编码 CPU 微基准分析（`d3d12_overhead_bench`）
- [docs/L1_MICROSOFT_SAMPLES.md](docs/L1_MICROSOFT_SAMPLES.md) —— 固定版本微软 DirectX-Graphics-Samples 与 WARP 像素回读对照
- [PLAN.md](PLAN.md) & [PROGRESS.md](PROGRESS.md) —— 工程路线图与各阶段实机验收记录

---

## 开源协议与归属声明

- **本仓库（`GPTK_For_x86` CLI、`gptk-x86-doctor`、辅助工具、探针与文档）** 采用 **GNU General Public License v3.0（`GPL-3.0`）** 开源 —— 详见 [LICENSE](LICENSE)。
- **独立图形界面前端（[Tesget512/Port86](https://github.com/Tesget512/Port86)）** 单独采用 **MIT License** 开源。
- **引擎分支（`engine/mullion` / [Tesget512/mullion](https://github.com/Tesget512/mullion)）** 衍生自 [`dttdrv/mullion`](https://github.com/dttdrv/mullion)（及 `3Shain/dxmt`），继续沿用上游的 **GNU Lesser General Public License v2.1 or later（`LGPL-2.1-or-later`）**（见 `engine/mullion/LICENSE`）。
- **随附代理技能（`.agents/skills/parallels-cli/`）** 保留其原始 **MIT License**（`.agents/skills/parallels-cli/LICENSE`）。
- **二进制分发提示**：若在预编译一体包（如内嵌 `D3DMetal-x86` 的 `Port86.app` / `Port86-*.zip` 或 `D3DMetal-x86-*.tar.gz`）中随 `GPL-3.0` 工具一同打包分发编译后的 `engine/mullion` 二进制产物，须同时遵循 `GPL-3.0` 与 `LGPL-2.1` 关于提供对应完整源码的义务。

### 免责声明

本项目为独立的开源兼容性与技术研究项目，与 Apple Inc.、Microsoft Corporation、Advanced Micro Devices, Inc. (AMD)、CodeWeavers, Inc. 或 Valve Corporation 无任何关联、认可或赞助关系。
