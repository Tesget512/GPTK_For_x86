# Intel Mac D3D12 游戏验收：Godot TPS

## 目标与门槛

在 Intel Mac / Radeon RX 6750 GRE 上，经隔离 Mullion 运行同一 Windows 游戏负载。固定 [Godot TPS Demo](https://github.com/godotengine/tps-demo/tree/a3e0b066514833b8b6fc2f056bbc3d10a35019f1) 和 [Godot 4.5.1-stable](https://github.com/godotengine/godot/releases/tag/4.5.1-stable) 官方 Windows x64（引擎提交 `f62fdbde15035c5576dad93e586201f4d41ef0cb`）。后续游戏验收只在 macOS 实机和 RX 6750 GRE 上进行，不使用虚拟机对照；下文 Windows 数据仅是此前的历史诊断。不更改运行时默认行为、正式 CrossOver、Steam、游戏逻辑或资产。HWND 构建是独立诊断，不代表官方二进制通过。

可玩性通过需要实际 `d3d12 / forward_plus`，禁用 Vulkan 和 OpenGL 回退；通过原版 Play 路径进入关卡；原版角色和相机响应输入；运动前后至少两张有实际 3D 场景且不同的图像；以及独立的窗口呈现证据。视口读回、`frame_post_draw` 或 Mullion `PresentTrace` 都不能单独证明已显示：后者记录调用时序，不含 HRESULT。记录关键 PSO/GPU 错误、返回码、加载模块和截图，不将性能或跨平台像素一致性混入本门槛。

## 已验证的接口边界

[探针源](../tools/probes/dxgi_composition_probe.cpp) 创建 D3D12 direct queue，分别创建 HWND 与 Composition 交换链，在创建成功后检查描述符与 buffer 0。它不提交 draw，也不调用 `Present`。

| 环境 | `CreateSwapChainForHwnd` | `CreateSwapChainForComposition`（DISCARD / SEQUENTIAL） |
| --- | --- | --- |
| Intel Mac, RX 6750 GRE, Mullion `3b023c502e5a2cdbe56ff3647f6d0aae4ef99856` 候选 | `S_OK`；描述符与 buffer 0 均通过 | `E_NOTIMPL` / `E_NOTIMPL` |
| Windows 11, Parallels WDDM | `S_OK`；检查通过 | 两种均 `S_OK`；检查通过 |
| Windows 11, WARP | `S_OK`；检查通过 | 两种均 `S_OK`；检查通过 |

同一 x64 PE 的 SHA-256 是 `07c9034896e5a1c9d75475ca2acc2294bf836a83935182360c28030f68652281`，两轮 Windows 均退出 `0`。Mac 启动器记录 `247`，与源中预期的用例状态 `9` 不一致；判定以已打印的调用 HRESULT/检查结果为准，不把 `247` 当成接口错误码。Mullion `src/dxgi/dxgi_factory.cpp` 的 Composition 方法直接返回 `E_NOTIMPL`，因此这里不是 `FLIP_DISCARD` 参数无效所致。

### 复现探针

```bash
CC="$PWD/toolchains/llvm-mingw-20260908-ucrt-macos-universal/bin/x86_64-w64-mingw32-g++"
P="$PWD/build/dxil-gameplay-20261124"
"$CC" -std=c++17 -Wall -Wextra -Werror -O2 -static \
  tools/probes/dxgi_composition_probe.cpp -o "$P/dxgi-probe/dxgi_composition_probe.exe" \
  -ld3d12 -ldxgi -luser32
```

Mac 使用 `gptk-x86 run --wine <isolated-wine> --prefix <fresh-prefix-clone> --no-cache --timeout 25 -- <probe>`。Windows 在独立来宾本地目录通过 `prlctl exec 'Windows 11' --current-user` 运行同一个 PE，无参数和 `--warp` 各一轮；`--warp` 仅为探针自己的参数。证据：[`dxgi-probe`](../build/dxil-gameplay-20261124/dxgi-probe)、[`runtime-sha256.txt`](../build/dxil-gameplay-20261124/runtime-sha256.txt)。

## 官方二进制的游戏结果

- **Mac**：Windows x64 Godot 识别 RX 6750 GRE、D3D12 12_0 / SM 6.6 / Forward+，回退已禁用；日志显示候选 `dxgi.dll`、`d3d12.dll`、`d3d12core.dll` 和 `winemetal.so` 加载。观察器调用了原版 Play 回调，但未记录关卡或游戏帧；205 秒外限退出 `124`。Godot 报 191 次交换链 resize 失败；另一份日志独立记录 96 次 Metal PSO `XPC_ERROR_CONNECTION_INTERRUPTED`（3 compute、93 graphics）。目前不能由该日志判定 XPC 的根因，也不能由交换链缺口推断它导致了全部 PSO 错误。证据：[`tps-official`](../build/dxil-gameplay-20261124/tps-official)。
- **Windows 11 来宾**：同一官方程序在 Parallels 默认适配器上未找到可用 Shader Model `6.0–6.6`，D3D12 初始化失败；由外部超时结束（`124`），未产生可比较的关卡图像。API 探针通过并不证明来宾能跑 Forward+。未改来宾显卡能力、未让 Godot 改走其他后端。证据：[`windows-reference`](../build/dxil-gameplay-20261124/windows-reference)。

TPS 下载 ZIP SHA-256 为 `b3cf52ce1fe510b3b4445c7d52f9680f4bc9acfce56add5312769168de0e0602`。以官方 Windows x64 Godot 运行 `--headless --editor --import --path <test-copy> --quit`，独立导入轮退出 `0`；原始 531 个文件仅 6 个 `.import` sidecar 由导入改写，保留 `doorsimple_d.png` 缺失、`door.dae` 空表面和重复动画等上游导入提示。游戏轮只使用隔离项目和用户目录，图形设置维持游戏默认，仅设置窗口模式和 60 FPS 上限，并请求 `960x540`。观察器独立于游戏脚本。

## HWND 对照路线

使用官方 Godot 源码，Windows x64 `template_debug`；通过 SCons build profile 从 Windows `supported` 列表移除 `dcomp`，保留 `d3d12`、`mono`、`xaudio2`。真实预处理核实目标代码保留 `CreateSwapChainForHwnd`，不含 `CreateSwapChainForComposition` 调用。先验证小型 3D 场景，再运行固定 TPS；相同运行时、独立 prefix、禁用磁盘 shader cache。只在必要时用现有 `MULLION_D3D12_DEFER_PIPELINES=0` 做一次同步编译对照，不改默认配置。

构建证据见 [`hwnd-build`](../build/dxil-gameplay-20261124/hwnd-build)。诊断 EXE 的 SHA-256 为 `8ceefa62442eb802a2f735d549f482127581bd7d454a314522fade22697fc96c`；使用 LLVM-MinGW 20251007 / Clang 21.1.3 构建，13,373 个上游源文件与官方源码包逐字节相同。此路径不是官方二进制修复。

### macOS 真机结果

| 隔离 HWND 轮次 | 实测结果 | Metal PSO XPC 失败 | 证据 |
| --- | --- | --- | --- |
| 640×360 小型场景，默认 PSO | 退出 `0`，有视口 PNG；241 次 DXGI Present 调用及 241 次队列事件。不是 TPS，也不证明窗口实际显示。 | compute 1、graphics 2 | [smoke](../build/dxil-gameplay-20261124/macos-smoke-default.f0ic87/evidence) |
| 固定 TPS，默认 PSO | D3D12 Forward+，两种回退均关闭；原版 Play 回调进入关卡并找到角色，实际视口 1920×1080。无 resize 失败；另有 1 次 Godot 采样器描述符堆不足。到期前共记录 158 次 `frame_post_draw`、159 次 API/159 次队列 Present 事件；未到输入和 PNG 采集阶段。 | compute 3、graphics 192 | [默认 TPS](../build/dxil-gameplay-20261124/macos-tps-default.bgBBcQ/evidence) |
| 固定 TPS，同步 PSO | `MULLION_D3D12_DEFER_PIPELINES=0`。D3D12 Forward+、回退关闭、Play 已调用；Godot 收到 PSO `0x80004005`，后续报 FSR2 后端错误及 Windows 访问异常，启动器退出 `5`，未记录关卡或 PNG。 | compute 2、graphics 12；25 份失败字节码转储 | [同步 TPS](../build/dxil-gameplay-20261124/macos-tps-sync.iKMxAt/evidence) |

默认 TPS 日志的 `TPS_RESULT code=20` 是观察器发出的退出请求，不是已观测到的 PE 退出码；内层启动器还记录 205 秒超时。外层包装因运行中编辑脚本而以 `127` 退出，未产生 `exit.txt`。两轮的隔离 `wineserver -k/-w` 结果均为 `0`；随后未发现本轮游戏或探针残留。正式运行时、Steam 和 CrossOver 未改动；没有运行虚拟机。

复现脚本 [`run-mac.sh`](../build/dxil-gameplay-20261124/run-mac.sh) 需要已构建的 HWND PE、已导入的 `tps-run`、隔离 Wine 与哈希清单。先 `bash -n`；在证据根目录复制一份脚本，运行期间不要编辑。参数 `smoke default`、`tps default` 或 `tps sync`，各轮串行运行。[观察器](../tools/gameplay/tps_observer.gd) 与游戏内脚本分开；它发出原版 Play 信号、使用已有输入动作，不替换关卡、角色、相机或材质。

## 计算 PSO：脱离游戏与 Wine 的最小复现

重复失败的 `e29378ce5129244fa3c3b5055e77c4ab5282843d` 是 `FsrUpscaleShaderRD:0`。同步轮转储包含 `DXIL` chunk；解压同轮 Godot shader cache 的 variant 0 后，27,564 字节与转储逐字节相同。取该 variant 的 224 字节序列化根签名，保留原缓存、输入、逐轮命令及 [SHA-256 清单](../build/dxil-gameplay-20261124/compute-replay.hz1qGH/verified-sha256.txt)。

1. [D3D12 探针](../tools/probes/d3d12_compute_pso_probe.cpp) 不创建窗口、不发 dispatch。与游戏使用同一候选，在 `MULLION_D3D12_DEFER_PIPELINES=0`、`--no-cache` 下，两个样本的根签名均为 `S_OK`。同设备、交换执行顺序，合成 `cs_6_0` UAV 写入对照每次 PSO `S_OK` 且非空；TPS 输入每次 PSO `E_FAIL` 且为空，并带同一 XPC 错误。对照单独运行退出 `0`，两种顺序均为 `5`。早期对照的 DXC `-extractrootsignature` 输出零摘要，返回 `E_INVALIDARG`，不计为有效对照；有效对照由探针调用 `D3D12SerializeRootSignature` 生成。见 [命令与日志](../build/dxil-gameplay-20261124/compute-replay.hz1qGH/checked-v2)。
2. 两个样本分别用全新绝对 `--cache-dir` 冷启动，`MTL_CAPTURE_ENABLED=1` 仅用于禁用 Mullion 的 Metal PSO archive；不触发 GPU capture。仍得 `0` / `5`。各自 `shaders_310.v130.db` 的 `cache_130` 表仅有一个 `MTLB` 值，另一个值是反射记录。该 `MTLB` 是 `CompileFunction` 成功加载库和函数后写入的转换产物，不是另用 CLI 或其他参数生成的文件。见 [命令、库与数据库](../build/dxil-gameplay-20261124/compute-replay.hz1qGH/capture-libraries)。
3. [原生 Metal 探针](../tools/probes/metal_compute_pso_probe.m) 不运行 Wine、Godot 或 D3D12。macOS 26.7.2、RX 6750 GRE（本轮 registry ID `0x100000748`）上，两份库均能加载并取得 `cs_main`；`newComputePipelineStateWithDescriptor` 对照成功退出 `0`，TPS 样本以 `CompilerError Code=1 / XPC_ERROR_CONNECTION_INTERRUPTED` 退出 `4`。`supportIndirectCommandBuffers` 为 `1`、`0` 均得到相同判定。见 [原生矩阵](../build/dxil-gameplay-20261124/compute-replay.hz1qGH/native)。

```bash
O="$PWD/build/dxil-gameplay-20261124/compute-replay.hz1qGH"
CC="$PWD/toolchains/llvm-mingw-20260908-ucrt-macos-universal/bin/x86_64-w64-mingw32-g++"
"$CC" -std=c++17 -Wall -Wextra -Werror -O2 -static -municode \
  tools/probes/d3d12_compute_pso_probe.cpp -o "$O/d3d12_compute_pso_probe.v2.exe" -ld3d12 -ldxgi
/usr/bin/env PATH=/usr/bin:/bin:/usr/sbin:/sbin /usr/bin/xcrun -sdk macosx clang \
  -fobjc-arc -Wall -Wextra -Werror -framework Foundation -framework Metal \
  tools/probes/metal_compute_pso_probe.m -o "$O/metal_compute_pso_probe"
# 每个原生调用 20 秒上限；依次运行 control/game，ICB 0/1。
/usr/bin/python3 -c 'import subprocess, sys; sys.exit(subprocess.run(sys.argv[1:], timeout=20).returncode)' \
  "$O/metal_compute_pso_probe" 'AMD Radeon RX 6750 GRE' \
  "$O/capture-libraries/game.metallib" cs_main game 1
```

**结论**：已把一个游戏失败缩小到实际转换库的 Metal 计算 PSO 创建，排除了必须启动游戏、Wine、DXGI 或启用 ICB 才能触发的假设。仍不能仅据 XPC 中断区分无效/不兼容 AIR 与驱动编译器缺陷，也不能把这一案例外推到 192 次 graphics 失败。原版 TPS 的 Composition 缺口仍在，未取得有效的两帧、移动/相机验证或独立窗口呈现；未建立代表性性能结论。PBZ 准入不成立，本轮未启动。

## AIR 差分：单个纹理写入的数据路径仍可复现

**范围**：只在 macOS 26.7.2（`25G332`）、RX 6750 GRE 上使用已捕获库和原生 PSO 探针。运行时仍是 Mullion `3b023c502e5a2cdbe56ff3647f6d0aae4ef99856`，根仓库上一基线 `59dc232`。本轮只改变独立的诊断副本，不改游戏、根签名、运行时、PSO 默认选项或旧缓存；缩减产物**不发 dispatch**，不作为等价替代着色器。

### 第一轮：确认原始 AIR 与重链接对照

- 重新校验采集哈希，按 `metallib_writer.hpp::MTLBHeader` 的 `BitcodeOffset` / `BitcodeSize` 取出单模块 LLVM wrapper，校验文件边界和 wrapper 内 payload 长度。不从 DXIL 重新转换，不从文件中定位魔数来猜偏移。对照 AIR wrapper 3,136 字节，失败样本 27,136 字节。[区段记录](../build/dxil-gameplay-20261124/compute-replay.hz1qGH/air-round1.vzySM7/sections.txt)
- Mullion 自带 `airconv -S`（LLVM 15.0.7）和 Homebrew `llvm-dis` 23.1.3 都能解读两者。Apple `metal-objdump --metallib --air-version --reflection` 都识别到 `cs_main`、AIR 2.6；两个模块的 AIR 元数据均为 Metal 3.1、`air64-apple-macosx14.0.0`。`opt` 直接读时不认识 `air64`，不是 IR 判错；用 `-mtriple=x86_64-apple-macosx14.0.0 -passes=verify -disable-output` 只做通用 LLVM 结构检查，两例退出 `0`。第二轮用与 airconv 同版 LLVM 15 的 `verifyModule`，保留原 triple 和 typed pointers，对两份原始输入也都通过。**这些检查不是 AIR 专用约束或 AMD 代码生成验证。**
- Apple Metal 工具链 `32023.883` 的 `metallib` 从原始 wrapper 重链接，两例都退出 `0`。再在同一张卡用原探针创建 PSO，仍是对照 `0` / 游戏 `4`（`CompilerError Code=1 / XPC_ERROR_CONNECTION_INTERRUPTED`）；都能加载库和查找函数。因此，不必依赖 Mullion 写出的外层 MTLB 容器就能触发。 [完整命令和日志](../build/dxil-gameplay-20261124/compute-replay.hz1qGH/air-round1.vzySM7)

### 第二轮：分支与输出差分

保留原 `cs_main` 接口、AIR 参数元数据和 ICB=0，LLVM 15 结构验证后重写 bitcode，Apple `metallib` 链接，再用每例独立进程、25 秒上限创建 PSO。未变更控制/游戏 IR 的重写基线仍为 `0` / `4`。在游戏模块中，把同一布尔值控制的四处跳转一起固定到一侧并删除不可达块；两侧各有一个可独立触发的样本，不能推断两侧一定同一原因。

| 诊断变体 | AIR 指令 | 静态 Gather / read / write 调用数 | PSO |
| --- | ---: | --- | --- |
| 原游戏 IR 重写基线 | 3,933 | 48 / 20 / 8 | `4`，XPC 中断 |
| 固定 true | 2,981 | 48 / 0 / 4 | `4`，XPC 中断 |
| 固定 false | 967 | 0 / 20 / 4 | `4`，XPC 中断 |
| 同接口空函数 | 1 | 0 / 0 / 0 | `0` |
| false 分支仅首个写入，坐标和值为常量 | 25 | 0 / 0 / 1 | `0` |
| false 分支仅首个写入，保留动态坐标，值为常量 | 40 | 0 / 0 / 1 | `0` |
| false 分支仅首个写入，保留动态坐标与原值 | 252 | 0 / 5 / 1 | `4`，XPC 中断 |

后三个样本保留写入门控、原纹理目标及调用，与原值无关的 LLVM 死指令被删除。`texture-original` 比 `texture-coords` 多保留了纹理读取、mip 查询、半精度运算和位重解释等原值依赖；还没定位到单个构造。**Gather 不是触发此样本失败的必要条件，单个写入和动态坐标本身也不足以复现。** 常量化改变结果，只是诊断；不能当作修复。所有有效变体的结构校验、Apple 链接、库加载与函数查找均通过，差异出现在原生 PSO 创建。

复现材料：[`branch-commands.json`](../build/dxil-gameplay-20261124/compute-replay.hz1qGH/air-round2.AgoeKW/branch-commands.json)、[`output-v2-commands.json`](../build/dxil-gameplay-20261124/compute-replay.hz1qGH/air-round2.AgoeKW/output-v2-commands.json)、[逐例日志与诊断源码](../build/dxil-gameplay-20261124/compute-replay.hz1qGH/air-round2.AgoeKW)、[SHA-256 清单](../build/dxil-gameplay-20261124/compute-replay.hz1qGH/air-round2.AgoeKW/differential-sha256.txt)。可从 `output-v2-commands.json` 复用 `texture-coords-pso` / `texture-original-pso` 两条命令，分别确认探针退出 `0` / `4`。

### 停线与准入判定

两轮已把单个计算 PSO 故障缩至一个可保存的输入对，但没有足够证据区分 AIR 约束、转换 lowering 或 AMD 后端缺陷，也没找到经独立正例与 GPU 回读验证的等价替代。按照两轮停线规则保留基线，不写猜测性补丁、不关闭 FSR2、不改变 DXGI 契约。下一步待定：**优先用合法 HLSL/MSL 把读取加半精度值计算拆成独立正反例，并验证 dispatch/回读**；或者先整理可公开提交的最小编译器诊断报告。graphics PSO、采样器堆与官方 PE 的 Composition 缺口均未验收；未复跑游戏，未建立代表性性能，仍是分支 B，未启动 PBZ 或虚拟机。本轮原生探针均已退出，进程检查未见本轮 Wine / 游戏残留。
