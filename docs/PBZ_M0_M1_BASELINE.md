# 《影之刃零》M0–M1 基线与能力矩阵

日期：2026-11-23（UTC+8）。范围：[已批准的技术路线报告](/Users/tesget/.gemini/antigravity/brain/21ffd2d2-7f6b-4a31-abbd-f2bbe2054cad/technical-route-reconstruction-report.md:168)中的 M0–M1。此轮核对源码、磁盘部署和历史测试证据，没有构建、部署、启动游戏或修改业务代码。**矩阵交付完成不等于能力通过；M2 尚未开始。**

## M0：基线冻结

### 源码与版本

| 对象 | 基线 | 可校验证据 |
| --- | --- | --- |
| 本地项目仓库 | `main`，已初始化；无提交、无暂存。引擎是独立仓库。 | 工作区根仓库和引擎仓库的只读状态检查。 |
| 引擎源码 | `x86-d3dmetal`，HEAD `b84266ff46dfc8cffaf8ee802dde49d37fa2c7b6`；原有 10 个修改，`+279/-38`；[引擎](/Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/airconv/airconv_public.h)与 [CLI](/Users/tesget/Downloads/GPTK_For_IntelChip/tools/gptk-x86/gptk-x86:27)的 `AIRCONV_VERSION` 都是 `129`。 | [可恢复差异补丁](/Users/tesget/.gemini/antigravity/brain/21ffd2d2-7f6b-4a31-abbd-f2bbe2054cad/scratch/m0-mullion-b84266f-20261123.patch)：SHA-256 `640cca0a2aef62ff2bf05fcf70c5d2a408ee2b91c42db968e71ef529e31c65f8`；`git apply --reverse --check` 返回 0，仅检查、未应用。 |
| 引擎子模块 | `nvapi`：`d08488fcc82eef313b0464db37d2955709691e94`；`directx`：`9df86f2341616ef1888ae59919feaa6d4fad693d`。 | `git submodule status`。 |
| v126 正式版与回滚 | 发布 tarball SHA-256 `d1bb2a38b72826807c94101e1dc81fd5b3d66602697d1600e12984f86a6f9816`。Steam 旧配置备份与旧覆盖层归档的两项校验均为 `OK`。 | [正式版 tarball](/Users/tesget/Downloads/GPTK_For_IntelChip/build/dist/D3DMetal-x86-v0.5-alpha.4-88-gb84266f-macos-x86_64.tar.gz)、[回滚 SHA256SUMS](/Users/tesget/Downloads/GPTK_For_IntelChip/build/pbz-regression/live-backup-v126/SHA256SUMS.txt)、[校验记录](/Users/tesget/.gemini/antigravity/brain/21ffd2d2-7f6b-4a31-abbd-f2bbe2054cad/.system_generated/logs/transcript.jsonl:5103)。未恢复回滚。 |
| v128 候选与 Steam 部署 | 候选 ZIP SHA-256 `c1e34f620204fd5fe381471e1729aa45dbd44feebf061a1f845de151f56a655b`。Steam 磁盘部署为 v128；两个覆盖层目录中，安装清单记录的 9 个文件均匹配。 | [候选 ZIP](/Users/tesget/Downloads/GPTK_For_IntelChip/build/dist/GPTK-x86-Patcher-v0.5-alpha.4-88-gb84266f-dirty-pbz-air128-macos-x86_64.zip)、[status 退出 0 和校验结果](/Users/tesget/.gemini/antigravity/brain/21ffd2d2-7f6b-4a31-abbd-f2bbe2054cad/.system_generated/logs/transcript.jsonl:5090)。 |
| v129 暂存运行时 | 历史诊断使用 `build/install-x86`，不是 Steam 部署；历史各轮未保存完整加载模块哈希，不能用当前暂存文件反证历史加载。 | 下表给出当前文件指纹。 |

快照命令：`git --no-optional-locks -C engine/mullion diff HEAD --no-ext-diff --no-textconv --binary --full-index`。根仓库无初始提交，不把未跟踪的工具链、构建目录或日志当作已纳入版本控制。

### Steam、模块和证据

- CrossOver `26.3`，瓶 `Steam`。[Steam 清单](</Volumes/GM7 1TB/SteamLibrary/steamapps/appmanifest_4115450.acf:3>)确认 AppID `4115450`、BuildID `26367565`、安装目录 `PBZ`。这些是盘上安装身份，不把截图、旧日志和当前清单视作同一次启动或同存档。
- 只读部署查询：`/usr/bin/python3 -B tools/gptk-x86/gptk-x86 status --crossover Steam --json`。白名单配置：`CX_GRAPHICS_BACKEND=dxvk`、`MTL_HUD_ENABLED=1`、`WINEMSYNC=1`、`MULLION_D3D12_GPU_ERRORS=1`、`D3DM_SUPPORT_DXR=0`、`MULLION_D3D12_RAYTRACING=0`、`D3DM_ENABLE_METALFX=0`、`MULLION_ENABLE_NVEXT=0`，扩展 HUD 和原生 VC++ 启用，Metal API 验证未启用。`dxvk` 是覆盖层选路值，并不证明游戏 D3D12 通过 Vulkan。

| 核心模块 | Steam v128 SHA-256 | 当前暂存 SHA-256 |
| --- | --- | --- |
| `d3d12.dll` | `f58407fd28f14734e893445878107b687407f26af7db75f600abc72a00f77a65` | 相同 |
| `d3d12core.dll` | `29fb95a02920eaffd31aa3a500644061509590f2c0b1a0ff08f6afa48e8628ab` | `75bb810ef44547b2e6144f64a0958f6a4304e35d93a2c9e2b617215d9605594e` |
| `dxgi.dll` | `d64004e4d2e73ab8033c08ba193d3d1528403f14f1bd11f7fd8a8f5f0dcc796e` | `7fbb81ecbf02cb4dc9690373a0ce578f7550998679176261e3338ca28c7a0002` |
| `winemetal.so` | `be733dcbed3e8da2580e61917c58b1852f13f6958e6417229f6e19cc3693c93b` | `a9b5dc3d42346f790e17ab29714cc65bf6400a3da55cecff09c58d97ca78cf2f` |

[部署校验记录](/Users/tesget/.gemini/antigravity/brain/21ffd2d2-7f6b-4a31-abbd-f2bbe2054cad/.system_generated/logs/transcript.jsonl:5090)包含其余 5 个文件的指纹；[暂存样本](/Users/tesget/Downloads/GPTK_For_IntelChip/build/install-x86)不替代该清单。尚无完整进程级加载轨迹来确认 VC++、Steam API、D3D DLL、Unix 模块和实际打开的缓存键。

| 现存证据（未改写） | 身份 |
| --- | --- |
| [PBZ_d3d12.log](/Users/tesget/Downloads/GPTK_For_IntelChip/build/pbz-regression/live-pbz-log/PBZ_d3d12.log) | 79,921 行，12:52 最后修改；SHA-256 `ee7a1bee323de3ff7d10f2e440394eeac7dcc310c408925f2d359c558acd28fd`。 |
| [PBZ_dxgi.log](/Users/tesget/Downloads/GPTK_For_IntelChip/build/pbz-regression/live-pbz-log/PBZ_dxgi.log) | SHA-256 `4e3321da37082c96cb49351135c63cb78ad3845a04c18721794c7a53c3f452b1`。 |
| [live-steam-launch.log](/Users/tesget/Downloads/GPTK_For_IntelChip/build/pbz-regression/live-steam-launch.log) | SHA-256 `38a5731298fd468f80ae4591549921cb3625df26f88c0506097a463b814ba271`。启动记录不是完整的加载轨迹；Metal cache path 回退提示不证明实际读取的 shader cache。 |
| [shaders_310.v128.db](/Users/tesget/Downloads/GPTK_For_IntelChip/build/pbz-regression/live-pbz-cache/shaders_310.v128.db) | 2,057,154,560 字节，12:50:57 +0800。仅记录盘上元数据；未清理、复制活跃数据库或将 DB/WAL 当作一致性快照。 |
| [用户场景截图](/Users/tesget/.gemini/antigravity/brain/21ffd2d2-7f6b-4a31-abbd-f2bbe2054cad/.user_uploaded/media_1795355444137_576ca8fb.jpg) | 有场景画面、部分亮点、交互提示/HUD，主体仍暗。不是同场景前后对照，也不定位字体或 PSO 根因。 |

后续运行必须使用新证据目录，不能覆盖以上日志/缓存。现无 `.gputrace`、`.rdc` 或 System Trace 可将应用日志与具体帧的提交、同步或 GPU 故障绑定。

## M1：硬件查询与真实回读分开记录

本轮现有 `gptk-x86-doctor --json` 在标准系统 `PATH`、`MTL_DEBUG_LAYER=1` 和 15 秒上限下退出 0。[探针记录](/Users/tesget/.gemini/antigravity/brain/21ffd2d2-7f6b-4a31-abbd-f2bbe2054cad/.system_generated/logs/transcript.jsonl:5102)确认原生 `x86_64`、macOS `26.7.2`（`25G332`）、RX 6750 GRE（`0x1002:0x73df`）。驱动为 `AMDRadeonX6000MTLDriver` / `GFX10_MtlDevice`。下表的 D3D12 历史信号只对这台主机、该设备和对应运行时有效。

| 硬件项目 | 实测或查询 | 适用边界 |
| --- | --- | --- |
| Family 与资源 | Mac2、Metal 3、非 UMA；无 Apple7/8/9、无 Metal 4；argument buffers 和 RW textures Tier 2。 | Tier 或 GPU family 不替代 D3D12 回读；不查询 Apple9 专用 sparse selector，不创建 `MTLResidencySet`。 |
| 驻留与同步 | 无 residency set，使用批量 `useResources:`/`useHeaps:`。draw、dispatch、blit 边界可采样，stage 边界不可采样。 | 非 UMA 的 placement、depth/stencil、MSAA 用 Private；CPU buffer 用 Shared。GPU 纹理回读走 Private + blit 或 Managed + 显式同步。命令缓冲区驻留不替代 untracked 跨 encoder 的 `MTLFence`；MetalFX 另走显式事件。constant 绑定按 32 字节对齐。 |
| Metal 普通链接预算 | [原生 Metal 链接探针](/Users/tesget/Downloads/GPTK_For_IntelChip/build/pbz-regression/varying-probe/channel_limit.log:4)：实际限 32 字段、124 分量；系统值也计入。 | 30×4 数据分量加 position 通过；31×4 加 position 因 128 分量拒绝。只证明原生 PSO 链接边界，不证明 D3D12 裁剪、执行或回读。 |
| 像素 helper | [既有独立探针与对照](/Users/tesget/Downloads/GPTK_For_IntelChip/PROGRESS.md:164)记录全覆盖 256 像素被误报为 helper。 | workaround 只适用精确型号 `AMD Radeon RX 6750 GRE` 且无 Apple7；不泛化到其他 AMD/Intel GPU，不解释所有黑屏或字体故障。 |

### 阶段矩阵

`通过` 只用于当前行的样本与配置；`失败` 写在最早已知的失败阶段；`未知` 包含未走到、未记录或无可比证据；`禁用` 指该组合没有对应格式/能力路径。执行通过可仅表示提交、同步和读回完成，并不保证像素正确。转换通过至链接表示已产出供 Metal 链接的阶段，并非 AIR 语义完整验证。测试的[前端选择](/Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/tests/d3d12/d3d12_test.hpp:103)是 `dxbc` → FXC SM5.1，省略格式或 `dxil` → DXC（普通用例默认 SM6.0，原子/mesh 等可显式选版本）。

| GPU / 运行时 | 格式与 D3D12 路径 | 转换 | Metal PSO | 执行 | GPU 回读 | 结果与证据 |
| --- | --- | --- | --- | --- | --- | --- |
| RX 6750 GRE / v128 | DXIL，普通 VS→PS `many` | 通过至链接 | 失败：125 > 32 | 未知 | 未知 | 失败，[Metal 错误](/Users/tesget/Downloads/GPTK_For_IntelChip/build/pbz-regression/packed-varyings/baseline-log/d3d12_varyings_d3d12.log:1)。 |
| RX 6750 GRE / v129 | DXIL，普通 VS→PS `many`，packing 关闭 | 通过至链接 | 失败：121 > 32 | 未知 | 未知 | 失败，[退出 1](/Users/tesget/.gemini/antigravity/brain/21ffd2d2-7f6b-4a31-abbd-f2bbe2054cad/.system_generated/logs/transcript.jsonl:4877)；不是 `narrow` 的同输入 A/B。 |
| RX 6750 GRE / v129 | DXIL，普通 VS→PS `narrow`，packing 开启 | 通过 | 通过 | 通过 | 通过：40/40 | 通过，[stdout](/Users/tesget/.gemini/antigravity/brain/21ffd2d2-7f6b-4a31-abbd-f2bbe2054cad/.system_generated/tasks/task-4928.log:15)及[退出 0](/Users/tesget/.gemini/antigravity/brain/21ffd2d2-7f6b-4a31-abbd-f2bbe2054cad/.system_generated/logs/transcript.jsonl:4943)。 |
| RX 6750 GRE / v129 | DXIL，索引邻接 `narrow`，同一进程 | 通过 | 通过 | 通过 | 通过：40/40 | 通过，[邻接 draw 与断言](/Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/tests/d3d12/d3d12_varyings.cpp:217)。不代表运行了真 GS。 |
| RX 6750 GRE / v128 | DXIL，无 GS 的 `distances` 三角列表，默认裁剪 | 通过 | 未知具体 Metal 分支；D3D12 创建成功 | 通过 | 失败：80/80 不匹配 | 失败，[stdout](/Users/tesget/.gemini/antigravity/brain/21ffd2d2-7f6b-4a31-abbd-f2bbe2054cad/.system_generated/tasks/task-4935.log:11)及[退出 1](/Users/tesget/.gemini/antigravity/brain/21ffd2d2-7f6b-4a31-abbd-f2bbe2054cad/.system_generated/logs/transcript.jsonl:4950)。任务名标注 mesh-only，日志未单独证明 Metal 的子变体。 |
| RX 6750 GRE / v129（较早测试构建） | DXIL，5 个 `varyings` 正例；`distances` 为默认 GS-less mesh 裁剪 | 通过 | 通过 | 通过 | 失败：80 个距离像素不匹配 | 失败，[packing 开启、默认裁剪、退出 1](/Users/tesget/.gemini/antigravity/brain/21ffd2d2-7f6b-4a31-abbd-f2bbe2054cad/.system_generated/logs/transcript.jsonl:4886)。`mesh=1` 是 mesh 路径门控，非独立的 mesh-only trace。 |
| RX 6750 GRE / v129（较早测试构建） | DXIL，5 个 `varyings` 正例；`distances` 在普通 VS→PS 中由 PS 裁剪 | 通过 | 通过 | 通过 | 通过：5 个用例 | 通过一次，[`MULLION_D3D12_PIXEL_CULL=all`、`mesh=0`、退出 0](/Users/tesget/.gemini/antigravity/brain/21ffd2d2-7f6b-4a31-abbd-f2bbe2054cad/.system_generated/logs/transcript.jsonl:4891)。诊断用，非默认设置。 |
| RX 6750 GRE / v129（较早测试构建） | DXIL，5 个 `varyings` 正例；`distances` 经 GS-less object+mesh 模拟 | 通过 | 通过 | 通过 | 通过：5 个用例 | 通过一次，[`MULLION_D3D12_CULL_MESH_ONLY=0`、`mesh=1`、退出 0](/Users/tesget/.gemini/antigravity/brain/21ffd2d2-7f6b-4a31-abbd-f2bbe2054cad/.system_generated/logs/transcript.jsonl:4913)。非真 GS/AS/MS。 |
| RX 6750 GRE / v126（历史） | DXIL，真 GS、细分控例 | 通过 | 通过 | 通过 | 通过：旧合成控例 | 通过，[细分读回](/Users/tesget/.gemini/antigravity/brain/21ffd2d2-7f6b-4a31-abbd-f2bbe2054cad/.system_generated/logs/transcript.jsonl:2160)与 [geometry 回归](/Users/tesget/.gemini/antigravity/brain/21ffd2d2-7f6b-4a31-abbd-f2bbe2054cad/.system_generated/logs/transcript.jsonl:2164)，不覆盖 PBZ 的阶段签名。 |
| RX 6750 GRE / 历史回归 | DXIL，真实 AS/MS、间接 mesh | 未知逐子例 | 未知逐子例 | 失败：`mesh_groups` 和默认间接 mesh GPU timeout | 未知默认 | 失败；`GPU_ERRORS=1` 的 `d3d12_mesh` 单轮 3/3 不能替代默认通过或 `mesh_groups` 复测。[历史限制](/Users/tesget/Downloads/GPTK_For_IntelChip/PROGRESS.md:109)。 |
| RX 6750 GRE / 历史回归 | DXIL，streamout / GS 模拟 | 未知逐 shader | 未知失败调用 | 未知 | 未知 | 失败：XPC 中断，[历史记录](/Users/tesget/Downloads/GPTK_For_IntelChip/PROGRESS.md:109)未区分编译与提交阶段。D3D10 DrawAuto 读零不归入此行。 |
| RX 6750 GRE / v128 | DXIL，普通 VS→PS 像素原子/写入 | 通过 | 通过 | 通过 | 通过：像素原子默认、无缓存、验证层；PS 写入 | 通过，[默认](/Users/tesget/Downloads/GPTK_For_IntelChip/build/pbz-regression/v128-default.SQOCnk/run.log:18)、[无缓存](/Users/tesget/Downloads/GPTK_For_IntelChip/build/pbz-regression/v128-matrix.IOXzSM/pixels-no-cache/run.log:19)、[验证层](/Users/tesget/Downloads/GPTK_For_IntelChip/build/pbz-regression/v128-matrix.IOXzSM/pixels-metal-validation/run.log:20)、[PS 写入](/Users/tesget/Downloads/GPTK_For_IntelChip/build/pbz-regression/v128-matrix.IOXzSM/ps_writes/run.log:12)。 |
| RX 6750 GRE / v128 | DXIL，`NO_HELPER_QUERY` 关闭的像素原子；wave helper 套件 | 通过 | 通过 | 通过 | 失败：分别 80、416 项 | 失败，[关闭 flag](/Users/tesget/Downloads/GPTK_For_IntelChip/build/pbz-regression/v128-matrix.IOXzSM/pixels-flag-off/run.log:99)、[wave helpers](/Users/tesget/Downloads/GPTK_For_IntelChip/build/pbz-regression/v128-matrix.IOXzSM/wave_helpers/run.log:423)。像素 workaround 不等于 wave 语义完整。 |
| RX 6750 GRE / v128 | DXIL，compute 可见性及 `atomic64_parts` | 通过 | 通过 | 通过 | 通过：指定样本 | 通过，[visibility](/Users/tesget/Downloads/GPTK_For_IntelChip/build/pbz-regression/v128-matrix.IOXzSM/visibility/run.log:4)、[atomic64_parts](/Users/tesget/Downloads/GPTK_For_IntelChip/build/pbz-regression/v128-matrix.IOXzSM/atomic64_parts/run.log:1639)。 |
| RX 6750 GRE / v128 | DXIL，compute `atomic64_fallback` 高争用 | 通过 | 通过 | 通过 | 失败：默认矩阵 72 项 | 失败，[默认](/Users/tesget/Downloads/GPTK_For_IntelChip/build/pbz-regression/v128-matrix.IOXzSM/atomic64_fallback/run.log:299)；[2048 线程上限诊断](/Users/tesget/Downloads/GPTK_For_IntelChip/build/pbz-regression/v128-diagnostic.3mR3QD/fallback-cap-2048/run.log:275)曾通过，不能替代默认。 |
| RX 6750 GRE / v128–v129 | DXBC，分别为普通、邻接、mesh-only、object+mesh、真 GS、细分/streamout、compute | 未知 | 未知 | 未知 | 未知 | 当前矩阵没有同版本、同语义的独立 DXBC 回读证据，不能借用 DXIL 结果。 |
| RX 6750 GRE / 全版本 | DXBC，真实 D3D12 AS/MS 与间接 mesh | 禁用 | 禁用 | 禁用 | 禁用 | 该 API 路径要求 DXIL SM6.5；不适用于 GS/mesh 模拟。[测试 profile](/Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/tests/d3d12/d3d12_mesh.cpp:121)。 |
| 其他 AMD、Intel、Apple GPU | DXBC / DXIL，各路径 | 未知 | 未知 | 未知 | 未知 | 本轮矩阵无对应驱动/设备的回读证据，不能推广。 |

### 历史结果勘误与复测边界

- [原报告第 9 节第 4 条](/Users/tesget/.gemini/antigravity/brain/21ffd2d2-7f6b-4a31-abbd-f2bbe2054cad/technical-route-reconstruction-report.md:229)只依据内部日志，本矩阵补上历史任务 stdout 和退出通知。12:58 `dxil narrow` 使用隔离 Wine 前缀，`PACK_VARYINGS=1`、`CULL_MESH_ONLY=0`（两者完整前缀均为 `MULLION_D3D12_`）、`MULLION_D3D12_DEFER_PIPELINES=0`、`MULLION_SHADER_CACHE=0`、`--no-cache`、100 秒上限。[原命令](/Users/tesget/.gemini/antigravity/brain/21ffd2d2-7f6b-4a31-abbd-f2bbe2054cad/.system_generated/logs/transcript.jsonl:4939)和[零错误后才打印的断言](/Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/tests/d3d12/d3d12_varyings.cpp:245)确认期望 `(1,2,7,9)` 的普通和索引邻接各 40 个像素；`120 scalars` 是打印常量，本次未跑 `many`。
- 更早的 5 例诊断与 12:58 `narrow` 使用不同构建的测试程序，不能合并为同轮全套验证。`distances` 的 [shader 与期望](/Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/tests/d3d12/d3d12_varyings.cpp:75)是正距离数据 `(3,8,5,6)`；v128 失败输出中首批样本为零。通过这个正例不证明负 clip/cull 的像素语义、早深度、混合或其他拓扑。`mesh-only` 是无 GS 三角列表裁剪模拟，不是 D3D12 mesh shader。实现上，[PS 路径的限制](/Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/d3d12/d3d12_pipeline_graphics.cpp:1666)与 [object/mesh 分支](/Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/d3d12/d3d12_pipeline_graphics.cpp:2022)分开；不将诊断开关设为默认。
- 日志只有 `packed=1` 或 `mesh=1` 而没有回读时，结果仍未知。旧 `c0000135` 是装载失败，不当作 shader/PSO 失败或特定 DLL 缺失的证明。

### PBZ 应用证据：三类 PSO 失败彼此独立

以下为 12:52 旧日志的计数。按失败行分类，在每类去重 shader hash 组合；组合并不等于唯一 PSO。日志未为每条失败绑定输入字节码格式、运行时模块指纹或特定画面。

| 管线 | 转换 | Metal PSO | 执行 / 回读 | 失败或未知 |
| --- | --- | --- | --- | --- |
| 普通 VS→PS | 通过至链接 | 失败 | 未知 / 未知 | 118 条、33 种 hash 组合，实报 33–44 字段超 32。[例](/Users/tesget/Downloads/GPTK_For_IntelChip/build/pbz-regression/live-pbz-log/PBZ_d3d12.log:2257) |
| 真 GS 转译链 | 通过至链接 | 失败 | 未知 / 未知 | 10 条、10 种组合，缺 `user(reg0_0)`。[例](/Users/tesget/Downloads/GPTK_For_IntelChip/build/pbz-regression/live-pbz-log/PBZ_d3d12.log:1309) |
| compute PSO | 未知独立中间产物 | 失败 | 未知 / 未知 | 10 条、10 种 hash，重试后编译服务 XPC 中断。不能据此定为 GPU hang。[例](/Users/tesget/Downloads/GPTK_For_IntelChip/build/pbz-regression/live-pbz-log/PBZ_d3d12.log:4405) |
| 字体/UI | 未知 | 未知 | 未知 / 未知 | 没有相同文本的 glyph、atlas 与 UI 像素链路。截图的 `E` 不验证字体回退或字形材质。 |

## 历史建议：M2 及后续阶段

> 此节保留 M0–M1 交付时的建议。审批及用例归属以 [新版路线图](../PLAN.md)为准：下一次仅请审批 M2A 的契约和独立合成复现；距离用例归 M3，游戏验收归 M6。

建议先重构普通 VS→PS 的显式接口契约：阶段读写掩码、类型与插值、系统值及字段/分量预算、普通与邻接共享的校验，以及绑定版本和真实 GPU 能力的缓存键。优先以合成管线验证，不把 GS、compute、UI 和 Steam 部署混入同一变更。

M2 需在 RX 6750 GRE 上分别验证 DXBC/DXIL 的普通和索引邻接，`narrow` 各 80/80，字段和分量超限负例正确拒绝，距离正负例正确回读，冷、热缓存各至少三次。目标是同 shader hash 和管线输入的 PBZ 普通链接失败归零；拿不到可复现输入时，该目标继续标未知，留待经批准的 Steam 同场景采集，不以合成通过冒充游戏通过。改动 airconv 代码生成时递增 `AIRCONV_VERSION`；比较编译行为时同时保留无缓存对照。

M3 真 GS/streamout/mesh、M4 compute XPC 与同步、M5 中英文固定字符串及 UI 读回、M6 应用验收、M7 可选 Vulkan 对照仍是独立门。M6 必须通过 `gptk-x86 run --crossover Steam` 以 Steam AppID 启动，不直接从游戏目录启动；固定存档、位置和设置，记录实际模块、缓存使用和三类 PSO，每次限时，至少三次同场景复测。
