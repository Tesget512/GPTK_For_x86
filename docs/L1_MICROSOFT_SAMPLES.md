# L1：微软 D3D12 样例构建与实机验收

**当前状态：计划所列四个 L1 微软样例已完成限定场景验收。** DynamicIndexing、ExecuteIndirect、Multithreading 和 MiniEngine ModelViewer 均有 Windows 原版构建、Intel Mac RX 6750 GRE 启动冒烟，以及对照 Windows WARP 软件参考的固定帧回读。 既有 `SYSTEM` 通道用于在来宾 `C:\work` 下编译，交互会话仅用于运行。记录：[证据目录](../build/dxil-mainline-20261123/parallels-system.jgZmKF/)。

| DynamicIndexing 检查 | 已证实的结果 |
| --- | --- |
| 原项目 `Release\|x64` | VS Build Tools `17.14.42` / MSVC `14.44.35207` / Windows SDK `10.0.26100.0`；DXC `1.8.2505.32` (`b106a961d`, `ce11bb02…`)；MSBuild 0 警告、0 错误，[构建脚本](../build/dxil-mainline-20261123/parallels-system.jgZmKF/build-native.cmd) / [日志](../build/dxil-mainline-20261123/parallels-system.jgZmKF/windows-build-native.log)。外层执行返回 1，故另以导出与本地解析验证产物，不以 `BUILD_OK` 作为唯一依据。 |
| 传输校验 | 来宾与 Mac 的 [16 个输出 SHA-256](../build/dxil-mainline-20261123/parallels-system.jgZmKF/output-sha256.txt) 全部一致，PE `8664`，VS/PS 均含 SM 6.0 DXIL，`occcity.bin` 匹配固定资产，原 Windows Agility `D3D12/` 布局保留。 |
| Mac 冒烟 | [运行记录](../build/dxil-mainline-20261123/parallels-system.jgZmKF/smoke/run.r9RuJv/run.log) 中可见样例窗口、`SMOKE_CHILD_EXIT 0` 和 RX 6750 GRE；候选 `d3d12.dll` / `d3d12core.dll` / `dxgi.dll` / `winemetal.so` 指纹为 `5495b454` / `f689f5e7` / `d0fdccd6` / `ec25847d`。未加载微软 app-local Agility。启动日志非全净：隔离 Wine 中存在 `cxcompatdb` 和 `winebth` 诊断，未阻止此轮运行。 |
| GPU 回读 | 同一测试 EXE 在 RX 6750 GRE 和 Windows WARP 均正常退出。Windows 默认 Parallels WDDM 适配器能创建设备，但加载资源返回 `0x80004005`，未产出硬件参考帧。结果只覆盖该场景首帧，不代表 L1 整体通过。 |

### DynamicIndexing 首帧回读

- [测试版生成脚本](../tools/l1/instrument_dynamic_indexing.py)只改隔离样例副本：固定默认相机、忽略键盘，在原交换链回缓冲 `RENDER_TARGET → COPY_SOURCE → PRESENT` 之间插入回读，等待提交 fence，按 row pitch 输出紧密 RGBA8，再正常结束消息循环。未改 draw/bundle、资产、着色器或翻译运行时。原版和测试版 `.cso` 的 `DXIL` chunk 相同，差异仅在 `ILDB` 调试块。
- [Windows 默认路径](../build/dxil-mainline-20261123/parallels-system.jgZmKF/fixed-frame/reference-default.log)使用 Parallels Display Adapter (`1ab8:4005`)；[WARP 参考](../build/dxil-mainline-20261123/parallels-system.jgZmKF/fixed-frame/reference-warp.log)使用 Microsoft Basic Render Driver (`1414:008c`, `software=1`) 及原 Agility `D3D12Core.dll`。对照 [Radeon 实卡回读](../build/dxil-mainline-20261123/parallels-system.jgZmKF/fixed-frame/mac.vnFZF1/frame-status.txt) 的候选 Mullion（无需、也没有在 Mac 使用 `-warp`）。两端均产出 `1280×720`、row pitch `5120`、`L1_EXIT 0`。
- [比较脚本](../tools/l1/compare_dynamic_frame.py)用总像素误差、非清屏区域掩码、分块 RGB 均值和最低空间对比度一起校验。[实测 JSON](../build/dxil-mainline-20261123/parallels-system.jgZmKF/fixed-frame/compare-confirmed.json)：两端非清屏像素各 **224,033**，掩码无差异；**848,024 / 921,600** 像素完全一致（92.0165%）；RGB 平均绝对误差 **0.03334 / 255**（上限 0.75），35 像素任一 RGB 通道差值超过 2（0.00380%，上限 1%）；22 个场景块最大 RGB 均值误差 0.1992（上限 3）。不是逐字节相同，也不是 Windows 实卡或性能结论。

### ExecuteIndirect / Multithreading 原版构建与冒烟

两例均使用同一固定提交和锁定工具链，原 `.vcxproj` 的 `Release|x64` 均为 0 警告、0 错误。分别校验 16 个来宾输出的 SHA-256、x64 PE、SM 6.0 DXIL 各阶段及所需资产。隔离 Wine 在 RX 6750 GRE 上实际加载相同候选 Mullion；两例检测到样例窗口后均正常关闭，退出 0。下节记录独立的固定帧验收，冒烟本身不证明渲染正确性。

| 样例 | 构建日志 | 产物清单 | 启动冒烟 |
| --- | --- | --- | --- |
| ExecuteIndirect | [Windows](../build/dxil-mainline-20261123/parallels-system.jgZmKF/next-samples/D3D12ExecuteIndirect-build.log) | [SHA-256](../build/dxil-mainline-20261123/parallels-system.jgZmKF/next-samples/D3D12ExecuteIndirect-sha256.txt) | [Mac](../build/dxil-mainline-20261123/parallels-system.jgZmKF/next-samples/smoke/D3D12ExecuteIndirect.run.C95PIX/run.log) |
| Multithreading | [Windows](../build/dxil-mainline-20261123/parallels-system.jgZmKF/next-samples/D3D12Multithreading-build.log) | [SHA-256](../build/dxil-mainline-20261123/parallels-system.jgZmKF/next-samples/D3D12Multithreading-sha256.txt) | [Mac](../build/dxil-mainline-20261123/parallels-system.jgZmKF/next-samples/smoke/D3D12Multithreading.run.L35Z9e/run.log) |

### ExecuteIndirect / Multithreading 固定帧对照（Windows WARP）

- [观测生成器](../tools/l1/instrument_next_samples.py)在样例副本回读原交换链，不替换绘制、着色器或资产。Windows 和 Radeon 使用同一观测 EXE、字节码与资产；参考为 Windows WARP (`1414:008c`，软件适配器)，Mac 为 RX 6750 GRE 加载隔离 Mullion。测试版构建均为 0 警告、0 错误，来宾和 Mac 的导出逐文件核对，`DXIL` chunk 不变。见[构建/导出日志](../build/dxil-mainline-20261123/parallels-system.jgZmKF/next-samples/fixed/rebuild-observers.log)、[运行与哈希校验](../build/dxil-mainline-20261123/parallels-system.jgZmKF/next-samples/fixed/verified-inputs-and-runs.json)。
- **Multithreading 通过**：[WARP](../build/dxil-mainline-20261123/parallels-system.jgZmKF/next-samples/fixed/ref-threads.log)及 [Radeon](../build/dxil-mainline-20261123/parallels-system.jgZmKF/next-samples/fixed/mac-threads/runner.log) 均选择增强屏障（由 `D3D12_OPTIONS12` 决定），原来的 3 个工作上下文、阴影与场景批次不变。
- **ExecuteIndirect 起始帧不足以验收**：[开启裁剪](../build/dxil-mainline-20261123/parallels-system.jgZmKF/next-samples/fixed/compare-indirect-on.json)时两端都只读到清屏；[关闭裁剪](../build/dxil-mainline-20261123/parallels-system.jgZmKF/next-samples/fixed/compare-indirect-off.json)时都只有左侧 25,909 个非清屏像素。两种结果均被比较器拒绝，不能算引擎错误或通过。场景的初始横向偏移为 `[-5,-1.5]`，随样例的 `OnUpdate` 向右推进。
- [成对比较工具](../tools/l1/compare_next_frames.py)要求 1280×720 紧密 RGBA8、足量非清屏像素/颜色/块，比较完整帧 RGB 和 alpha MAE（各 ≤0.75/255）、任一通道误差超过 2 或 8 的比例（≤1% / 0.5%）、非清屏掩码差（≤0.5%）以及 8×6 网格各通道 MAE（≤2/255）。间接绘制路径额外检查中心裁剪 `[320,960)`（开启时两侧必须清屏，关闭时两个外侧带各 ≥1,000 非清屏像素）。Multithreading 使用实际黑色清屏值，直接比较 alpha 而不假定其为 255。[Multithreading JSON](../build/dxil-mainline-20261123/parallels-system.jgZmKF/next-samples/fixed/compare-threads.json)：RGB MAE **0.30053/255**，alpha MAE **0**，24 像素掩码差，最大块误差 **0.77901/255**。

### ExecuteIndirect：推进原动画后双模式通过

首帧纯清屏源自测试选点：三角形从左侧入场。[新版观测生成器](../tools/l1/instrument_next_samples.py)保留 `srand(1)`，用原 `OnUpdate` 在初始化后推进 189 次，再由首个 `WM_PAINT` 正常执行一次更新和原渲染。仅在原 `ExecuteIndirect` 之后、同一 graphics queue 上复制它刚消费的 UAV 计数（保留原 compute → graphics fence），并等待该帧提交 fence 后读取。关闭裁剪仍走原 `OnKeyDown(VK_SPACE)`，使用原始命令缓冲，无计数缓冲。没有替换着色器、draw 或运行时，也没有放宽比较门槛。

| 模式 | 路径验证（WARP / Radeon） | 1280×720 RGBA8 对照 |
| --- | --- | --- |
| 开启 GPU 裁剪 | 两端 `gpu=456 max=1024`、各 229,255 非清屏像素；`[320,960)` 外完全清屏 | [通过](../build/dxil-mainline-20261123/parallels-system.jgZmKF/next-samples/animated/compare-indirect-on.json)：888,775 / 921,600 像素完全一致，RGB MAE 0.01237/255，alpha 无差异，掩码完全一致 |
| 关闭 GPU 裁剪 | 两端 `gpu=unused max=1024`；两外侧带非清屏数 WARP `[98,538, 92,152]` / Radeon `[98,523, 92,152]` | [通过](../build/dxil-mainline-20261123/parallels-system.jgZmKF/next-samples/animated/compare-indirect-off.json)：852,955 / 921,600 像素完全一致，RGB MAE 0.02834/255，alpha 无差异，15 像素掩码差 |

[构建与导出](../build/dxil-mainline-20261123/parallels-system.jgZmKF/next-samples/animated/build-and-export.log)：同一 Windows `Release|x64`、0 警告/错误、16 个跨端 SHA-256 匹配，三份 SM 6.0 `DXIL` chunk 与原版相同。[模块、输入、计数和帧哈希](../build/dxil-mainline-20261123/parallels-system.jgZmKF/next-samples/animated/verified-inputs-and-runs.json)；[Windows 启动脚本](../build/dxil-mainline-20261123/parallels-system.jgZmKF/next-samples/animated/run-warp.cmd)、[Mac 启动脚本](../build/dxil-mainline-20261123/parallels-system.jgZmKF/next-samples/animated/run-mac.sh)。四轮均记录 `updates=190`、`L1_READBACK_OK`、`L1_EXIT 0` 和 `L1_CHILD_EXIT 0`。

**阶段边界：**三个独立桌面样例已通过各自的固定帧软件参考对照。不是逐字节一致、Windows 实卡或性能结论。MiniEngine 的独立结果见下节。

### MiniEngine ModelViewer：旧版 Sponza 固定帧通过

- 同一微软提交的入口是 `MiniEngine/ModelViewer/ModelViewer.slnx`，由 Core / Model / ModelViewer 三个项目组成。解决方案 `Release|Windows` 映射到项目 `Release|x64`；桌面属性启用 SM 6.2，公共属性指定 HLSL 2021。**无参数默认是旧版 Sponza**：`ModelViewer.cpp` 定义 `LEGACY_RENDERER`，`Sponza::Startup` 读取 `Sponza/sponza.h3d` 和 `Sponza/particles.json`。以 `MiniEngine/ModelViewer` 或精确复制的资产布局为工作目录。固定树中的 `Sponza/pbr/sponza2.gltf` 通过 `-model` 显式加载时走另一条路径，不能当作原版默认场景。Windows 软件参考参数为 `-warp 1`，不能只传 `-warp`。
- [固定 manifest](../build/dxil-mainline-20261123/parallels-system.jgZmKF/miniengine-preflight/vcpkg.json)指定 vcpkg baseline `3af1d1e60af2b2abf55760538cd607829029b07a`，仓库 overlay 提供 DirectXTK12 `2025-10-27#1`，另依赖启用 `dx12` 的 DirectXTex / DirectXMesh；上游 props 选 `x64-windows-static-md`。NuGet 继续使用固定 Agility / PIX，并新增 `zlib-msvc-x64` `1.2.11.8900`。
- [来宾探测](../build/dxil-mainline-20261123/parallels-system.jgZmKF/miniengine-preflight/guest-restore-confirmed.log)确认了 VS 内置 vcpkg / MSBuild targets。使用独立目录中的固定仓库工作树和经逐字节比对的 VS 内置 vcpkg 可执行文件；[registry 日志](../build/dxil-mainline-20261123/parallels-system.jgZmKF/miniengine-preflight/guest-stage-resume.log)记录有效提交与 baseline 哈希，[NuGet 日志](../build/dxil-mainline-20261123/parallels-system.jgZmKF/miniengine-preflight/guest-stage-nuget.log)记录三个固定包已安装。构建过程使用命令局部代理，不更改系统网络或执行策略。
- **固定源码已验证（2026-11-24）。** [早期归档](../build/dxil-mainline-20261123/parallels-system.jgZmKF/miniengine-preflight/pinned-source-archive.log)曾出现 TLS 失败；显式 Clash `7890` 后，Mac 与[来宾](../build/dxil-mainline-20261123/parallels-system.jgZmKF/miniengine-preflight/guest-clash-compact.log)均取得 CONNECT / HTTP `200`。全仓归档仍在 160 秒传输上限处中断（324,915,205 字节），Range 请求未获 `206`，未使用残包。改用已有本地 Git 对象库，从固定树提取并逐个验证 [708 个文件](../build/dxil-mainline-20261123/parallels-system.jgZmKF/miniengine-preflight/source-verification.json)，包含旧版 Sponza、IBL 及另一条 PBR 路径的 65 个资源引用；[来宾](../build/dxil-mainline-20261123/parallels-system.jgZmKF/miniengine-preflight/guest-stage-pristine.log)解包后重新核验全部 blob。此处只证明源码和资产完整性，构建和渲染结果分别见下。

- **原版构建通过。** [MSBuild 日志](../build/dxil-mainline-20261123/parallels-system.jgZmKF/miniengine-preflight/guest-pristine-build.log)记录 Core、Model、ModelViewer 均生成，MSBuild 退出 `0`，4 条依赖下载重试警告、0 个错误；vcpkg 8 项安装成功。实际 Windows SDK `10.0.26100.0` **x86** [DXC 1.8.2502.11](../build/dxil-mainline-20261123/parallels-system.jgZmKF/miniengine-preflight/guest-effective-dxc.log) 以 HLSL 2021 编译 177 个 SM 6.2 入口（123 CS / 32 PS / 22 VS）。[导出报告](../build/dxil-mainline-20261123/parallels-system.jgZmKF/miniengine-preflight/pristine-export-verification.json)中 76 个文件跨端 SHA-256 一致，70 个资产也匹配固定源树。EXE 为 AMD64 PE32+，哈希 `a1c620a4074ea8f4047b641e633c4e5f7a0e71603503ae26fa73d86eb7144c1c`；[PE 检查](../build/dxil-mainline-20261123/parallels-system.jgZmKF/miniengine-preflight/pristine-pe.txt)不含 `D3D12SDKVersion` / `D3D12SDKPath` 导出，不能从 `D3D12/` 有文件推断加载了 app-local Agility。
- **原版冒烟：** [Windows 默认](../build/dxil-mainline-20261123/parallels-system.jgZmKF/miniengine-preflight/windows-default-smoke.log)在窗口出现前访问冲突 `0xC0000005`；具体 API 原因未定位，不能从异常类型推断驱动问题。[Windows `-warp 1`](../build/dxil-mainline-20261123/parallels-system.jgZmKF/miniengine-preflight/windows-warp-smoke.log)及 [Intel Mac](../build/dxil-mainline-20261123/parallels-system.jgZmKF/miniengine-preflight/mini-mac-smoke.3Fwly9/run.log)均找到可见窗口、发送 `WM_CLOSE` 后退出 `0`。Mac 实际加载候选 `dxgi.dll` / `d3d12.dll` / `d3d12core.dll` / `winemetal.so`，日志报告 RX 6750 GRE，未带入 Windows app-local Agility。打开窗口和正常退出只证明存活，不作为 GPU 渲染验收。

#### MiniEngine 固定帧 GPU 回读

- [测试版生成器](../tools/l1/instrument_miniengine.py)基于已验证源码生成单独 overlay：五份 C++ 文件和[回读头文件](../tools/l1/miniengine_observer.h)，原版源码树、项目、资产、着色器和 Mullion 均未修改。保留默认相机、时序抗锯齿和粒子更新，固定粒子随机种子，忽略桌面输入并隐藏实时计时叠层。第一版在 [WARP](../build/dxil-mainline-20261123/parallels-system.jgZmKF/miniengine-preflight/prl-observer-warp-a.log) 和 [Mac](../build/dxil-mainline-20261123/parallels-system.jgZmKF/miniengine-preflight/mini-mac-observer.ySqDg2/l1-mini-error.txt) 都未通过缓冲区尺寸/格式检查；该版未记录实际描述符，不能回溯断定具体失败字段。固定版仅在测试夹具中忽略 `WM_SIZE` 导致的交换链 resize，维持上游初始的 1920×1080，未调整桌面设置。
- [固定版构建](../build/dxil-mainline-20261123/parallels-system.jgZmKF/miniengine-preflight/guest-observer-fixed-build.log)退出 `0`，0 警告、0 错误（[binlog](../build/dxil-mainline-20261123/parallels-system.jgZmKF/miniengine-preflight/guest-observer-fixed.binlog)）。来宾侧重新验证 708 个基础文件和 6 个 overlay 文件，导出后 [76 个文件、70 个固定资产](../build/dxil-mainline-20261123/parallels-system.jgZmKF/miniengine-preflight/observer-fixed-export-verification.json)校验通过；[177 份生成着色器头文件](../build/dxil-mainline-20261123/parallels-system.jgZmKF/miniengine-preflight/observer-fixed-shaders-verified.json)与原版逐字节相同。两端使用同一 AMD64 PE32+ EXE，SHA-256 为 `ab2240c315ad077ff63aecc18af42ecc120a3c4ee8e583a1dc2e682b03b15409`。
- [Windows WARP](../build/dxil-mainline-20261123/parallels-system.jgZmKF/miniengine-preflight/observer-fixed-win-warp-a/l1-mini-device.txt)为 `1414:008c`、`software=1`，加载 Windows `System32` 的 `dxgi.dll`、`d3d12.dll`、`D3D12Core.dll`。[Intel Mac](../build/dxil-mainline-20261123/parallels-system.jgZmKF/miniengine-preflight/mini-mac-observer-fixed.VzDhQw/run.log)实际加载隔离候选，模块 SHA-256 前缀依次为 DXGI `d0fdccd6`、D3D12 `5495b454`、D3D12Core `f689f5e7`、winemetal `ec25847d`。DXGI 报 `1002:0000`、`software=0`；运行日志和主机识别为 RX 6750 GRE（PCI `1002:73df`），不将 DXGI 的设备字段当作物理 PCI ID。两端查询均返回 SM 6.2（查询上限 6.2）、FL 12.1。
- [Windows 默认适配器诊断](../build/dxil-mainline-20261123/parallels-system.jgZmKF/miniengine-preflight/prl-observer-default-a.log)与 WARP 分开记录：`1ab8:4005`、SM 5.1、FL 11.1；测试版的首个受检失败为 `CreateComputePipelineState`（`Bitonic Sort: Indirect Args CS`，`0x80004005`）。这表明该次默认运行未能创建所需管线，不足以确认原版访问冲突的具体原因；该路径没有产出参考帧。
- 两端各跑两轮。固定版记录实际回缓冲为 `1920×1080`、DXGI 格式 `24`（`R10G10B10A2_UNORM`）、单采样、单层。在第 32 号（从 0 开始）`Present` 前，用同一图形队列执行 `PRESENT → COPY_SOURCE → PRESENT`，等待 fence 后输出 SDR RGB10A2，row pitch `7680`，每帧 `8,294,400` 字节。四轮均记录 33 次 `S_OK`、子进程退出 `0`、无观察器错误；两轮 WARP 的帧在来宾和 Mac 的 SHA-256 一致。
- Windows 首两轮的 `echo %RC%>exit.txt` 将 `0>` 当作句柄重定向，原始退出文件为空。已保留[两轮原始日志 A](../build/dxil-mainline-20261123/parallels-system.jgZmKF/miniengine-preflight/prl-observer-fixed-warp-a.log) / [B](../build/dxil-mainline-20261123/parallels-system.jgZmKF/miniengine-preflight/prl-observer-fixed-warp-b.log)；根据子进程 `L1_CHILD_EXIT 0` 和外层 `WINDOWS_OBSERVER_RC=0` 生成带来源的独立比较目录（[A](../build/dxil-mainline-20261123/parallels-system.jgZmKF/miniengine-preflight/observer-fixed-win-warp-a-validated/exit-provenance.json) / [B](../build/dxil-mainline-20261123/parallels-system.jgZmKF/miniengine-preflight/observer-fixed-win-warp-b-validated/exit-provenance.json)）。不改原始日志或帧。后续脚本用 `>exit.txt echo(%RC%`，已在来宾验证写出 `0`。

| 检查 | 结果 |
| --- | --- |
| [WARP A ↔ B](../build/dxil-mainline-20261123/parallels-system.jgZmKF/miniengine-preflight/compare-miniengine-warp-a-b.json) | 原始帧逐字节一致，SHA-256 `52778c762dd10f5fdb5fedbc6810deb2d346584a750c3acbe61c00b2af39be21` |
| [RX 6750 GRE A ↔ B](../build/dxil-mainline-20261123/parallels-system.jgZmKF/miniengine-preflight/compare-miniengine-mac-a-b.json) | 原始帧逐字节一致，SHA-256 `9500f2825c726ccc131223e434017aee5dca704ad98eaaf435cbf4e3e50f3cda` |
| WARP ↔ Radeon（[A](../build/dxil-mainline-20261123/parallels-system.jgZmKF/miniengine-preflight/compare-miniengine-warp-a-mac-a.json) / [B](../build/dxil-mainline-20261123/parallels-system.jgZmKF/miniengine-preflight/compare-miniengine-warp-b-mac-b.json)） | 两组同结果并通过：RGB MAE **2.30626 / 1023**（上限 4）；任一通道差值超过 32 的像素 **0.60571%**（上限 2%）；8×6 分块最大通道均值误差 **1.72285 / 1023**（上限 12）；最低空间对比度 **644.844**（下限 48）、非暗像素 **99.5539%**（下限 25%）。177,096 / 2,073,600 像素 RGB 全等，alpha 无差异。 |

**复现：**在 Mac 运行 `python3 tools/l1/instrument_miniengine.py <已验证源码目录> <SHA-256清单> <新overlay目录>`，覆盖独立构建副本的 `MiniEngine/Core/`，不要覆盖原版。参考[构建](../build/dxil-mainline-20261123/parallels-system.jgZmKF/miniengine-preflight/build-observer-fixed.cmd)和[导出](../build/dxil-mainline-20261123/parallels-system.jgZmKF/miniengine-preflight/export-observer-fixed.cmd)脚本，以 SYSTEM 在来宾本地树构建；交互桌面执行 [Windows 脚本](../build/dxil-mainline-20261123/parallels-system.jgZmKF/miniengine-preflight/run-observer-fixed-windows.cmd) `warp a` / `warp b`，另在 Mac 运行 [隔离脚本](../build/dxil-mainline-20261123/parallels-system.jgZmKF/miniengine-preflight/run-observer-fixed-mac.sh) 两次。两者使用[有限时启动器源码](../build/dxil-mainline-20261123/parallels-system.jgZmKF/miniengine-preflight/mini-bounded.cpp)，子进程上限 95 秒。用 `python3 tools/l1/compare_miniengine_frames.py <参考运行目录> <候选运行目录> <新JSON报告>` 比较；阈值未因实测结果调整。

**范围：**仅验证旧版 Sponza 默认相机、单个 SDR 帧及指定运行时；对照端是 WARP 软件渲染。不是逐字节跨端复现、Windows 实卡、HDR、可选 glTF/PBR 场景或性能验收，也不代表 L2–L4 通过。

## 固定输入

- 仓库：[microsoft/DirectX-Graphics-Samples](https://github.com/microsoft/DirectX-Graphics-Samples)，固定提交 `68a2b1e97f71642924e74c7757ca21756ad221b5`，不使用浮动分支产物。
- 三个工程均在 `Samples/Desktop/<样例名>/src`。选 `Release|x64`（不依赖 Debug CRT）；已核对该提交的三份 `.vcxproj`，七个 DXC 入口的 Release/Debug x64 命令与输出相同。先前预检使用较新 DXC `1.9.2609.5`，不替代项目锁定版本。
- 使用 Windows 上已配置的 Visual Studio C++ Build Tools / MSBuild（含 `Microsoft.Cpp.targets`）、项目可用的 Windows 10/11 SDK 与 `nuget.exe`。记录实际 MSBuild、MSVC、Windows SDK 和 DXC 信息。每个项目的 `packages.config` 同样锁定 `Microsoft.Direct3D.D3D12` `1.618.3`、`Microsoft.Direct3D.DXC` `1.8.2505.32`、`WinPixEventRuntime` `1.0.240308001`。

## 在授权 Windows 环境构建

从已检出固定提交的仓库根目录，在 Visual Studio Developer PowerShell 执行。先构建 DynamicIndexing；成功后用表中的工程名重复，不改项目、着色器或链接项。若缺少 C++ targets、锁定包或包源访问，保留错误并停线，不改用不同版本或自行替换编译链。

```powershell
$pin = '68a2b1e97f71642924e74c7757ca21756ad221b5'
if ((git rev-parse HEAD) -ne $pin -or $LASTEXITCODE -ne 0) { throw 'Unexpected samples revision' }
if (git status --porcelain --untracked-files=no) { throw 'Sample source has tracked changes' }
$name = 'D3D12DynamicIndexing'
Push-Location "Samples/Desktop/$name/src"
$oldPath = $env:PATH
try {
    nuget.exe install packages.config -OutputDirectory packages -NonInteractive
    if ($LASTEXITCODE -ne 0) { throw 'Pinned dependency restore failed' }
    # The projects invoke dxc.exe by name. Select the x64 compiler from the restored package.
    $dxcs = @(Get-ChildItem packages/Microsoft.Direct3D.DXC.1.8.2505.32 -Recurse -File -Filter dxc.exe |
        Where-Object { $_.DirectoryName -match '(^|[\\/])x64([\\/]|$)' })
    if ($dxcs.Count -ne 1) { throw 'Could not identify a unique pinned x64 dxc.exe' }
    $env:PATH = "$($dxcs[0].DirectoryName);$oldPath"
    if ((Get-Command dxc.exe -CommandType Application).Source -ne $dxcs[0].FullName) {
        throw 'Unexpected DXC resolution'
    }
    Get-FileHash $dxcs[0].FullName -Algorithm SHA256
    & $dxcs[0].FullName --version
    msbuild.exe "$name.vcxproj" /m /t:Rebuild /p:Configuration=Release /p:Platform=x64 "/bl:$name.binlog"
    if ($LASTEXITCODE -ne 0) { throw 'Sample build failed' }
} finally {
    $env:PATH = $oldPath
    Pop-Location
}
```

保留构建产物目录 `src/bin/x64/Release/` 的结构、必要的运行依赖和构建记录。以 `dumpbin /headers` 确认 PE 为 x64 (`8664`)，给交付文件生成 SHA-256 清单。检查以下文件与 EXE 相邻；原始 `.bin` 若未被 MSBuild 复制，从同一提交的 `src` 补齐（不改资产）：

| 工程名 | `.cso` | 原始资产 |
| --- | --- | --- |
| `D3D12DynamicIndexing` | `shader_mesh_simple_vert.cso` (`vs_6_0`)、`shader_mesh_dynamic_indexing_pixel.cso` (`ps_6_0`) | `occcity.bin` |
| `D3D12ExecuteIndirect` | `shaders_VSMain.cso`、`shaders_PSMain.cso`、`compute.cso`（SM 6.0） | 无独立场景 `.bin` |
| `D3D12Multithreading` | `shaders_VSMain.cso`、`shaders_PSMain.cso`（SM 6.0） | `SquidRoom.bin` |

先带回一个完整的 DynamicIndexing 构建目录、源码提交/工具链记录及哈希清单。`.binlog` 可能含环境变量或私有路径，仅留在构建机；交付前筛除日志中的敏感信息。原生 Windows 基准可保留项目生成的 Agility 布局；Mac 验收须使用单独的测试副本并核对实际加载的是 Mullion 的 `d3d12.dll`、`d3d12core.dll`、`dxgi.dll` 和 `winemetal.so`。三个样例导出 Agility SDK `618`，这不是 Mac 上已使用预期运行时的证据。若实际加载了其他 D3D 后端，先停止，保留模块日志，不把结果算作 Mullion 验收。

## 回到 RX 6750 GRE 验收

1. **先冒烟，再判正确性。** 用隔离 Wine/prefix、明确的 `Z:` EXE 路径、`--no-cache --timeout 45` 和独立日志目录启动，不传 `-warp`。固定窗口大小、场景、输入；记录模块实际路径和 SHA-256。样例的原始消息循环没有有限帧参数，冒烟需在超时前正常关闭窗口。超时是失败，不算正常退出。
2. **取一帧后正常退出。** 如原样运行只能提供窗口画面，则只记冒烟；正式验收在样例测试分支添加最小的固定帧/回读观测（不替换 D3D 调用、着色器或资源），在呈现前复制目标并等待 fence。用 Windows 同配置参考校验有代表性的像素/区域，记录可复现的比较口径；截图、HUD 或退出码不能代替 GPU 回读。
3. **逐项目提交。** DynamicIndexing 核对纹理动态索引及场景非清屏；ExecuteIndirect 先核对默认 GPU 裁剪与间接绘制路径，再与样例自带关闭裁剪路径比较；Multithreading 保持原工作线程模型并记录实际 barrier 路径。三例有针对性的证据后再验 MiniEngine。

当前隔离引擎基线是 `3b023c502e5a2cdbe56ff3647f6d0aae4ef99856`；2026-11-23 新 fetch 的 Mullion `main` `11e77a859d7c0e11aac75bb798585a1db2e9a96d` 已是该提交祖先，无需 rebase/merge。未修改运行时、正式安装、Steam 或生产缓存。
