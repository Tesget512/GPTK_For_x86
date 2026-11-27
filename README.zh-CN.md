# GPTK_For_x86 (`D3DMetal-x86`)

[English](README.md) | **简体中文**

**GPTK_For_x86** 为搭载 Metal 3 独立显卡的 **Intel `x86_64` Mac（macOS 26 Tahoe）** 带来原生的 **Direct-to-Metal（`D3D12` / `D3D11` / `D3D10` / `DXGI` → Metal 3）** Windows 图形转译能力（已在 **AMD Radeon RX 6750 GRE** / `AMDRadeonX6000MTLDriver`、`MTLGPUFamilyMac2` + `MTLGPUFamilyMetal3` 实机验证），全程不经过任何 Vulkan / MoltenVK 中间层。

> **双仓库架构**
> - **主仓库（`GPTK_For_x86`）**：[github.com/Tesget512/GPTK_For_x86](https://github.com/Tesget512/GPTK_For_x86) —— 包含 `gptk-x86` 命令行工具、`GPTK-x86 Patcher.app`（SwiftUI 图形界面）、`gptk-x86-doctor` 硬件探针、CrossOver `CX_ROOT` 隔离覆盖层安装器、L1/L2 回归探针、套件测试脚本、微基准与技术文档。
> - **引擎 Fork（`engine/mullion`）**：[github.com/Tesget512/mullion](https://github.com/Tesget512/mullion)（`x86-d3dmetal` 分支，Fork 自 [`dttdrv/mullion`](https://github.com/dttdrv/mullion)）—— 核心 Direct3D-to-Metal 转译 DLLs、`winemetal.so` Unix thunk 以及 `airconv` DXBC/DXIL → AIR 编译器（`AIRCONV_VERSION=133`）。

---

## 为什么需要 `GPTK_For_x86`

在原生 Intel `x86_64` macOS 26 环境下：
1. 苹果官方原版 `D3DMetal` 仅面向 Apple Silicon（`ARM64` / `Apple7+` / `Metal 4`）。
2. CrossOver `26.3` 内置的 `cxcompatdb.so`（`set_graphics_backend`）会在启用 `"d3dmetal"` 或 `"dxmt"` 时检查 `sysctl.proc_translated`，在原生 Intel `x86_64` Mac 上直接拒绝并静默回退到 `wined3d`（`proc_translated == 0`）。
3. 非苹果离散 AMD 显卡（`MTLGPUFamilyMac2` + `MTLGPUFamilyMetal3`）缺少 `MTLResidencySet`、`hasUnifiedMemory`、`Metal 4` 与 `Apple9` Placement Sparse，同时存在 32 个 stage-in 属性 / 124 个标量分量上限、32 字节常量缓冲偏移对齐、逐编码器资源驻留要求及多项 AMDGPU 驱动/编译器限制。

**GPTK_For_x86** 从引擎层与启动层协同解决上述问题：
- **引擎层（`D3DMetal-x86`）**：将 `Mullion` 适配至 `!Apple7` / Non-UMA / Metal 3，提供逐编码器去重批量回退驻留、离散内存 `Private` 堆与 DS/MSAA 堆、D3D12+D3D11 `Mac2` Varying 签名投影与向量打包、`airconv` 半精度与 RX 6750 GRE 专项修复、边界计数器采样回退、MetalFX `MTLSharedEvent` 同步、Release 扩展性能 HUD 以及清理后的 `MTLBinaryArchive` 错误处理。
- **CrossOver 集成层（`gptk-x86`）**：在 `~/Library/Application Support/GPTK-x86/` 下为每个容器瓶构建**独立隔离的 `CX_ROOT` 覆盖层**，通过无 Rosetta 检查的 `CX_GRAPHICS_BACKEND=dxvk` 引导加载 `$CX_ROOT/lib/vkd3d-proton` 中的 `D3DMetal-x86`，**100% 不触碰 `/Applications/CrossOver.app`**，完整保留原版签名。

---

## 已验证硬件与当前能力基线

- **验证主机**：`x86_64` macOS `26.7.2`（`Darwin 25.6.0`），13th Gen Intel Core i5-13490F
- **验证显卡**：AMD Radeon RX 6750 GRE（`0x1002:0x73df`，`AMDRadeonX6000MTLDriver`，12 GB 独立显存 / Non-UMA，`Mac2`，`Metal 3`）
- **验证运行环境**：CrossOver `26.3.0`（独立 `CX_ROOT` 覆盖层，零符号链接写穿 `/Applications/CrossOver.app`）

| 层次 / 验证载体 | 状态 | 实测说明 |
| :--- | :--- | :--- |
| **L1 微软 D3D12 官方样例** | 已验证 | `DynamicIndexing`（与 WARP 对比 `92.02%` 精确像素一致，MAE `0.033/255`）、`ExecuteIndirect`、`Multithreading`、`MiniEngine` Sponza（177 个 SM 6.2 着色器，`61.5–126.75 FPS`） |
| **L2 契约与驱动回归套件** | 已验证 | 5/5 `vkd3d-proton` 契约套件（`100%`）、核心 `dxil` 17/17（含 `MTL_DEBUG_LAYER=1`）、`d3d12_varyings` 11/12、`d3d11_varyings` 5/5、AMD `Smoldr` 7/8（`8/8` GPU 计算全部正确） |
| **L3 FidelityFX FSR 2.2.1** | 已验证 | `AbandonedWarehouse` Perf `137.5–143.3 FPS`、Quality `91.9 FPS`、Native `57.6 FPS`；`Sponza-New` Quality `40.7 FPS`、Native `33.2 FPS`（`D3D12_ERRORS=NONE`） |
| **L4 活跃验证（`Ghostrunner Demo`）** | 部分通过 / 排查中 | 菜单 `116.6 FPS`（DX12）/ `165.0 FPS`（DX11，`v32=0`）；可短暂进入 3D 关卡（`~26.5–32.5 FPS`）。已知待解卡点：GS 立方体贴图 `Code=2` 超时（Case A，已在 L2 `s7` 秒级复现）与 8 条 GS `discard + user(reg)` 链接失败（Case B） |

完整上游分叉清单、结构化技术债台账与 Case A/B 进展请见 [docs/EXTERNAL_TECH_BRIEF.md](docs/EXTERNAL_TECH_BRIEF.md)。

---

## 快速上手

### 1. 克隆双仓库

```sh
git clone https://github.com/Tesget512/GPTK_For_x86.git
cd GPTK_For_x86
git clone -b x86-d3dmetal https://github.com/Tesget512/mullion.git engine/mullion
```

### 2. 从源码构建 `D3DMetal-x86` 运行时（如直接使用预编译包可跳过）

依赖 `toolchains/` 下的自包含 `x86_64` 工具链（`llvm-darwin`、`llvm-mingw`、`wine` 构建依赖库、含 `meson` + `ninja` 的 `venv`）以及 Xcode `MetalToolchain`。

```sh
# 编译 winemetal.so + 8 个 Wine 内建 DLL（d3d10core, d3d11, d3d12, d3d12core, dxgi, nvapi64, nvngx, winemetal）
# 自动校验 Mach-O x86_64、ad-hoc 签名、PE32+ 与 Wine builtin 标记并输出至 build/runtime/
./tools/build-runtime.sh
```

### 3. 硬件体检与 CrossOver 容器瓶安装（CLI）

```sh
# 1. 检测 Metal 3 GPU 能力、Non-UMA 支持与运行时完整性
./tools/gptk-x86/gptk-x86 doctor

# 2. 通过隔离 CX_ROOT 覆盖层为容器瓶部署补丁（绝不修改 CrossOver.app）
./tools/gptk-x86/gptk-x86 install --crossover "MyGameBottle" --metalfx --msync

# 3. 核验 SHA-256 与当前容器配置
./tools/gptk-x86/gptk-x86 status --crossover "MyGameBottle"

# 4. 启用扩展 Metal HUD 启动 Windows 可执行程序
./tools/gptk-x86/gptk-x86 run --crossover "MyGameBottle" --hud -- /path/to/game.exe
# 或使用 GPTK 风格兼容包装命令：
./tools/gptk-x86/gameportingtoolkit-x86 --hud --metalfx "MyGameBottle" /path/to/game.exe

# 5. 随时无损还原 CrossOver 原生容器配置
./tools/gptk-x86/gptk-x86 uninstall --crossover "MyGameBottle"
```

### 4. 构建并启动原生 SwiftUI 应用（`GPTK-x86 Patcher.app`）

```sh
# 纯净调用 Xcode macOS SDK 工具链（勿将 mingw 加入 PATH）
./tools/build-app.sh
open "build/dist/GPTK-x86 Patcher.app"
```

---

## 相关文档索引

- [docs/GPTK_X86_GUIDE.md](docs/GPTK_X86_GUIDE.md) —— 用户与架构指南（`gptk-x86` CLI、`GPTK-x86 Patcher.app`、CrossOver 覆盖层机制、环境变量说明）
- [docs/EXTERNAL_TECH_BRIEF.md](docs/EXTERNAL_TECH_BRIEF.md) —— 面向外部评审的高密度架构差异清单、技术债台账与 Case A/B 分析
- [docs/PHASE1_AUDIT.md](docs/PHASE1_AUDIT.md) —— 上游 `Mullion` 的 Apple Silicon / Metal 4 / Non-UMA 初始源码审计
- [docs/PHASE5_BENCHMARKS.md](docs/PHASE5_BENCHMARKS.md) —— 回退驻留与命令编码 CPU 微基准分析（`d3d12_overhead_bench`）
- [docs/L1_MICROSOFT_SAMPLES.md](docs/L1_MICROSOFT_SAMPLES.md) —— 固定版本微软 DirectX-Graphics-Samples 与 WARP 像素回读对照
- [PLAN.md](PLAN.md) & [PROGRESS.md](PROGRESS.md) —— 工程路线图与各阶段实机验收记录

---

## 开源协议与归属声明

- **本仓库（`GPTK_For_x86` CLI、`GPTK-x86 Patcher.app`、辅助工具、探针与文档）** 采用 **GNU General Public License v3.0（`GPL-3.0`）** 开源 —— 详见 [LICENSE](LICENSE)。
- **引擎分支（`engine/mullion` / [Tesget512/mullion](https://github.com/Tesget512/mullion)）** 衍生自 [`dttdrv/mullion`](https://github.com/dttdrv/mullion)（及 `3Shain/dxmt`），继续沿用上游的 **GNU Lesser General Public License v2.1 or later（`LGPL-2.1-or-later`）**（见 `engine/mullion/LICENSE`）。
- **随附代理技能（`.agents/skills/parallels-cli/`）** 保留其原始 **MIT License**（`.agents/skills/parallels-cli/LICENSE`）。
- **二进制分发提示**：若在预编译发行包（如 `GPTK-x86 Patcher.app` 或 `D3DMetal-x86-*.tar.gz`）中随 `GPL-3.0` 工具一同打包分发编译后的 `engine/mullion` 二进制产物，须同时遵循 `GPL-3.0` 与 `LGPL-2.1` 关于提供对应完整源码的义务。

### 免责声明

本项目为独立的开源兼容性与技术研究项目，与 Apple Inc.、Microsoft Corporation、Advanced Micro Devices, Inc. (AMD)、CodeWeavers, Inc. 或 Valve Corporation 无任何关联、认可或赞助关系。
