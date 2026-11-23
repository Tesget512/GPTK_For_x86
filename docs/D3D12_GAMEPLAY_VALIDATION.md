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

构建证据见 [`hwnd-build`](../build/dxil-gameplay-20261124/hwnd-build)；此接口边界检查点不包含 HWND 版游戏通过结论。
