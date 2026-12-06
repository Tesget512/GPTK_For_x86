# GPTK_For_x86 (`D3DMetal-x86` + `Port86`)

[English](README.md) | **简体中文**

**GPTK_For_x86** 为搭载 Metal 3 独立显卡的 **Intel `x86_64` Mac（macOS 26 Tahoe）** 带来原生的 **Direct-to-Metal（`D3D12` / `D3D11` / `D3D10` / `DXGI` → Metal 3）** Windows 图形转译能力（已在 **AMD Radeon RX 6750 GRE** / `AMDRadeonX6000MTLDriver`、`MTLGPUFamilyMac2` + `MTLGPUFamilyMetal3` 实机验证），全程不经过任何 Vulkan / MoltenVK 中间层。

> **三仓库协作架构**
> - **主仓库与工具链（`GPTK_For_x86`，`GPL-3.0`）**：[github.com/Tesget512/GPTK_For_x86](https://github.com/Tesget512/GPTK_For_x86) —— 包含 `gptk-x86` 命令行工具、`gptk-x86-doctor` 硬件探针、CrossOver `CX_ROOT` 隔离覆盖层安装器、可插拔独立 Wine 启动器、L1/L2 回归探针、套件测试脚本、微基准与技术文档。
> - **独立图形界面前端（`Port86`，`MIT`）**：[github.com/Tesget512/Port86](https://github.com/Tesget512/Port86) —— 原生 `x86_64` SwiftUI 控制中心（`Port86.app`，Bundle ID `com.tesget512.port86`），已通过 `git subtree split` 拆仓独立维护，主仓库不再保留重复代码副本。
> - **转译引擎分支（`engine/mullion`，`LGPL-2.1`）**：[github.com/Tesget512/mullion](https://github.com/Tesget512/mullion)（`x86-d3dmetal` 分支，`a9cc9e6b` / 与 `10e96f7a` 健康基线树逐字节一致，Fork 自 [`dttdrv/mullion`](https://github.com/dttdrv/mullion)）—— 核心 Direct3D-to-Metal 转译 DLLs、`winemetal.so` Unix thunk 以及 `airconv` DXBC/DXIL → AIR 编译器（`AIRCONV_VERSION=137`）。

---

## 为什么需要 `GPTK_For_x86`

在原生 Intel `x86_64` macOS 26 环境下：
1. 苹果官方原版 `D3DMetal` 仅面向 Apple Silicon（`ARM64` / `Apple7+` / `Metal 4`）。
2. CrossOver `26.3` 内置的 `cxcompatdb.so`（`set_graphics_backend`）会在启用 `"d3dmetal"` 或 `"dxmt"` 时检查 `sysctl.proc_translated`，在原生 Intel `x86_64` Mac 上直接拒绝并静默回退到 `wined3d`（`proc_translated == 0`）。
3. 非苹果离散 AMD 显卡（`MTLGPUFamilyMac2` + `MTLGPUFamilyMetal3`）缺少 `MTLResidencySet`、`hasUnifiedMemory`、`Metal 4` 与 `Apple9` Placement Sparse，同时存在 32 个 stage-in 属性 / 124 个标量分量上限、32 字节常量缓冲偏移对齐、逐编码器资源驻留要求及多项 AMDGPU 驱动/编译器限制。

**GPTK_For_x86** 从引擎层与 Wine 宿主层协同解决上述问题：
- **引擎层（`D3DMetal-x86`，`AIRCONV_VERSION=137` / `a9cc9e6b`，纯 `10e96f7a` 树）**：将 `Mullion` 适配至 `!Apple7` / Non-UMA / Metal 3，具备离散内存 `Private` 堆与 DS/MSAA 堆、D3D12+D3D11 `Mac2` Varying 签名投影与向量打包、`airconv` 半精度与 RX 6750 GRE 专项修复、边界计数器采样回退、MetalFX `MTLSharedEvent` 同步、Release 扩展性能 HUD，以及 `v0.2.0-preview` 核心里程碑：
  1. **Nanite 64 位线性纹理原子（`v137`）**：在 Non-UMA Metal 3 独显上启用 `R64_UINT` 缓冲支撑的线性原子纹理路径，打通 UE5 Nanite 渲染同时保持 `AIRCONV_VERSION=137` 二进制缓存稳定。
  2. **读写分离批量驻留（可写驻留降幅 +83.3%）**：逐编码器仅提交 `useHeaps:` 与 `writable_resources`，`readonly_resources` 改为每个命令缓冲区声明一次（开启 `MTL_DEBUG_LAYER=1` 时自动切回严格全量模式）。
  3. **Lazy-ICB Compute PSO 与 `v134`–`v135` 通用修复**：按需延迟编译 ICB Compute 管线；内置 256 线程并行 `sum_pipeline_statistics`（>4,000x 提速）、Wave 归约版 DXBC `PSInvocations`、无位置输出顶点着色器自动关闭光栅化、Metal 3.1 `globallycoherent` 原子与屏障，以及 CFG 安全的隐式 AIR SIMD 屏障。
  4. **P2 退化根因审计与全量回退（`a9cc9e6b` → 纯 `10e96f7a` 基线树）**：经 UE5 实机 `git bisect` 与并行静态审计，确认 `fc6396fa`..`2f9258cc` 上游挑拣集在 AMD Non-UMA Metal 3 上引入多项严重退化（`7e53e0df`+`2f9258cc` 误触 `ImportedAliases()` 永久锁存致 Present 队列 CB 暴增 5.3 倍与 0.4–0.7 FPS 卡顿、`df55102a`+`ba2aa069` Non-UMA L1 GPU Upload Heap 致 Apple Metal HUD 帧率从 18.3–19.9 FPS 腰斩至 10.8–10.9 FPS、`360b5dd7`+`9502413e` 纹理复用池回退驻留滞留与阻塞、`e6d6d21c` 后台线程 `[NSScreen screens]` 竞态与 MetalFX fence 隐患），现已完整回退至 `10e96f7a` 健康树（`a9cc9e6b`）。
- **开源 Wine 与桌面兼容性底座（`gptk-x86` & `Port86.app`）**：
  1. **纯开源 WineCX 26.3 引擎管理**：Port86 内置开源 **WineCX 26.3** 引擎目录、SHA-256 校验安装、默认引擎切换与 APFS 容器模板秒级克隆，彻底摆脱对商业版 CrossOver 的依赖。
  2. **CrossOver 隔离覆盖（`--crossover`）与独立 Wine（`--wine`）**：继续支持零修改 CrossOver `CX_ROOT` 隔离覆盖层（**100% 不触碰 `/Applications/CrossOver.app`**）与 Gcenx `macOS_Wine_builds` 独立 Wine 无损挂载。
  3. **Steam 应用级 DXVK-macOS 隔离（`SteamDxvkIsolation`）**：将剥离 `"Wine builtin DLL"` 标记后的 `DXVK-macOS`（`d3d11.dll`、`d3d10core.dll`）与原生 Wine `dxgi.dll` 部署至 `Steam/bin/cef/` 并仅针对 `steamwebhelper.exe` 生效，彻底消除 Steam 商店/库顶栏文字截断与重影，同时子进程 3D 游戏完整继承 `D3DMetal-x86 v137`。
  4. **Electron / Chromium 软件渲染兜底**：自动探测 `resources/app.asar` / `chrome_elf.dll`，为 Electron 桌面应用默认配置 `WineD3D` + 四参数 `software_fallback`（`--no-sandbox --disable-gpu --in-process-gpu --disable-gpu-compositing`），消除 2D 界面加载与切页黑块。
  5. **汉化视觉小说与 CJK 字库/代理链**：自动为应用目录原生非 builtin 代理 DLL（如 `winmm.dll` / `version.dll`）注入 `n,b` 覆写；对 `LXGWNeoXiHeiPlus.ttf` 补丁 `OS/2`（补齐 JIS bit 17 并归一化 `xAvgCharWidth = upem // 2`）；固化 33 项核心系统字体注册与 `Tahoma` `SystemLink` 自愈，支持 Galgame-CN 替换与 `prefix fonts --clean-conflicts`（及图形界面一键清理冲突字库）。
  6. **macOS 26 原生 `Port86.app` 改版**：统一 `NavigationSplitView` 与全窗口 `.thickMaterial` 毛玻璃材质、右侧检查器、分组表单，以及 6 域服务拆分与并行启动快照架构。

---

## 已验证硬件与当前能力基线

- **验证主机**：`x86_64` macOS `26.7.2`（`Darwin 25.6.0`），13th Gen Intel Core i5-13490F
- **验证显卡**：AMD Radeon RX 6750 GRE（`0x1002:0x73df`，`AMDRadeonX6000MTLDriver`，12 GB 独立显存 / Non-UMA，`Mac2`，`Metal 3`）
- **验证运行环境**：纯开源 `WineCX 26.3`（`winecx-26.3-r35`，零商业版依赖）与 CrossOver `26.3.0`（独立 `CX_ROOT` 覆盖层，`/Applications/CrossOver.app` 零改动）

| 层次 / 验证载体 | 状态 | 实测说明 |
| :--- | :--- | :--- |
| **L1 微软 D3D12 官方样例** | 已验证 | `DynamicIndexing`（与 WARP 对比 `92.02%` 精确像素一致，MAE `0.033/255`）、`ExecuteIndirect`、`Multithreading`、`MiniEngine` Sponza（177 个 SM 6.2 着色器，`61.5–126.75 FPS`） |
| **L2 契约与驱动回归套件** | `v137`（`a9cc9e6b` / `10e96f7a` 树）实机验证 | 5/5 `vkd3d-proton` 契约套件（`100%`）、核心 `dxil` 17/17、`d3d12_varyings` 11/12、`d3d11_varyings` 5/5、AMD `Smoldr` 7/8（`8/8` GPU 计算全部正确），以及 `v137` 核心 D3D12 套件（`atomic64`、`atomic64_parts`、`placed_rt_rmw`、`groupsync`、`render_pass`、`resolve`、`barrier`、`indirect`、`metalfx`、`queued_present`，`recoveryCount=0`）。 |
| **L3 FidelityFX FSR 2.2.1** | `v137` 实机验证 | `AbandonedWarehouse` Perf `p50=190.4 FPS`、Quality `p50=176.7 FPS`、Native `p50=151.4 FPS`；`Sponza-New` Quality `p50=47.2 FPS`、Native `p50=44.0 FPS`（`D3D12_ERRORS=NONE`，`recoveryCount=0`） |
| **L4 UE5《黑神话：悟空》性能测试工具（`3132990`, `-dx12`）** | `v137`（`a9cc9e6b` / `10e96f7a` 树）实机验证 | 开源 `WineCX 26.3` + Steam（`2048x1152`）：3D 主菜单 `108–160 FPS`（`VRAM 1776 MB`），3D 溪流飞越 Apple 原生 Metal HUD **`18.28–19.88 FPS`**（`50.3–54.7 ms`），Custom Metrics **`p50=23.4 / avg=21.3 / max=27.6 FPS`**，9 秒帧间场景像素变化率 `72.94%–82.84%`（`mad=15.06–32.16`），10 秒 Present 阻塞警告 **0 次**（`recoveryCount=0`）。 |
| **L3/L4 `GravityMark 1.89`（`1920x1080` 光栅，20 万小行星）** | 已止损建档 | 原生 Metal 天花板 `124.1 FPS`（`Score=20728`，均值 `8.058 ms`）；`v134`–`v135` 清除了 `c0d733013f` PSO 报错与非统一隐式 AIR SIMD 屏障，正常主帧压降至 `5.50–10.11 ms`；完整 GravityMark DX12 在 RX 6750 GRE 上保持驱动级止损禁用。 |
| **L4 `Ghostrunner Demo`** | 已止损建档 | 菜单 `116.6 FPS`（DX12）/ `165.0 FPS`（DX11）。Case A（`1024x1024x6 D16_UNORM` 6 切片 GS 立方体贴图挂起）已定性为驱动/GS 仿真硬限制并写入 `AGENTS.md` #20；Case B（GS `discard + user(reg)` 链接）待定。 |
| **桌面应用与视觉小说** | 实机验证 | Steam CEF 商店与游戏库（`DXVK-macOS` 应用级隔离，零截断/零重影）、Electron 视觉小说（`sonoyome_more.exe` 采用 `WineD3D` + 四参数软件兜底，零黑块）、汉化视觉小说（`ts魔王` 经 `LXGW Neo XiHei Plus` `OS/2` 补丁 + 自动 `winmm` 代理覆写，纯简体方正无拉伸）。 |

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
RELEASE_VERSION=v0.2.0-preview ./tools/build-app.sh --port86-dir ../Port86
open "build/dist/Port86.app"

# 方式 B：直接在独立 Port86 仓库中配合预编译 D3DMetal-x86 发行包构建一体包
# (cd ../Port86 && RELEASE_VERSION=v0.2.0-preview ./scripts/build-app.sh --d3dmetal-dir /path/to/D3DMetal-x86-v0.2.0-preview-macos-x86_64)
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
