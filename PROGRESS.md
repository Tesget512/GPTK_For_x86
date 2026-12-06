# Project Progress Log

## Phase Status Overview
- [x] Phase 0: Environment, Documentation, Repository & Toolchain Bootstrap
- [x] Phase 1: Baseline x86_64 Build Verification & Complete Source Audit
- [x] Phase 2: `D3DMetal-x86` Core Engine Port
- [x] Phase 3: Real-GPU Verification & Shader/D3D12 Regression Suite
- [ ] Phase 4: GPTK x86_64 Compatibility & Packaging
- [ ] Phase 5: Performance Profiling, Overhead Minimization & Release Verification

---

## Log Entries

### 2026-12-06 P2 严重退化实机二分根因收口与 `10e96f7a` 基线树完整回退（`a9cc9e6b`）
- **故障背景**：前序 P2 将 `engine/mullion` 由健康基线 `10e96f7a` 挑拣至 `2f9258cc` 后，实机手测《黑神话：悟空》性能测试工具（`3132990`, `-dx12`）3D 飞越严重退化（几乎定格在 0 帧），紧急暂停 `v0.2.0-preview` 发版并核实远端无误发 Tag/Release（仅存 `v0.1.0-preview`）。
- **并行静态审计 + 实机二分精确锁死四组致病/退化根因**：
  1. **`7e53e0df` + `2f9258cc`（Non-UMA `ImportedAliases` 永久误锁存 — 最直接 0 帧/CB 爆炸根因）**：`src/d3d12/d3d12_heap.cpp:86` 在 Non-UMA（`!hasUnifiedMemory()`）上将所有 CPU 可见堆（`UPLOAD` / `READBACK` / `GPU_UPLOAD`）走 `VirtualAlloc` 并写入 `pHeap->memory`；`src/d3d12/d3d12_buffer.cpp:132`（`if ((imported_ = pHeap && pHeap->memory)) device_->ImportedBuffer(true);`）误把任意 ≥2 个 Non-UMA CPU 可见 placed buffer 当作导入内存别名，永久锁存 `imported_aliases_=true`（`d3d12_device.cpp:2902`），导致 UE5 每条 RDG Aliasing Barrier 均进入 `EncoderType::Settle` → Metal 3 `OrderAliases()`（`d3d12_command_queue.cpp:1182-1188`）强拆新 `MTLCommandBuffer` + `MTLSharedEvent` 链 + 重发全量 fallback `readonly_resources`（`winemetal_unix.c:1254`），且 `gate_->closed` 时 ≥32 次直接死锁在 `inflight_cmdbuf_count_.wait(32)`。实机 `revert-e6d6d21c-v2` 复现：Present 队列 CB 序号暴增 **5.3 倍**（`CB #40892` vs 基线 `CB #7685`），3D 飞越跌至 **`0.4–0.7 FPS`（`1486–2619 ms`）** 并触发 10 秒 Present 阻塞警告。
  2. **`df55102a` + `ba2aa069`（Non-UMA L1 GPU Upload Heap 帧率腰斩）**：在无 Resizable BAR 的 AMD RX 6750 GRE 上宣称 `GPUUploadHeapSupported=TRUE` + L1（`d3d12_device.cpp:1090,1716`），底层实落 PCIe `MTLStorageModeShared`（无 WriteCombined）与 `Managed` 纹理；实机同机位 3D 溪流飞越下，Apple 原生 Metal HUD 帧率从 `10e96f7a` 的 **`18.28–19.88 FPS`（`50.3–54.7 ms`）** 腰斩至 `ba2aa069` 的 **`10.80–10.96 FPS`（`91.2–92.6 ms`）**（**-44%**）。
  3. **`360b5dd7` + `9502413e` + `b1e9957c`（`CREATE_NOT_ZEROED` 纹理复用池）**：在 AMD 回退驻留下让已释放 RT/UAV 纹理滞留 `pending_writable_` 2 秒并在每次 `ExecuteCommandLists` 调 `AgeTexturePool()`，实测 `9502413e` 触发 2 次 10 秒 CB 超时（`FPS 0.1 / 11240 ms`）。
  4. **`e6d6d21c`（MetalFX layer sizing / display-refresh pacing）**：每帧在 RHI 后台线程无条件调 `_WMTGetDisplayDescription` → `[NSScreen screens]`（无 `@autoreleasepool`，存在 AppKit 主线程锁竞态），且含 `FollowLayerSize` 主线程 `dispatch_sync` 与违反 `AGENTS.md #13` 的 untracked MetalFX fence 隐患。
  5. **收口复测拦截 `54d31d98`（`7290eee7` 树）并全量回退至纯 `10e96f7a` 树（`a9cc9e6b`）**：首轮保留 `fc6396fa`/`770f807a`/`7290eee7` 提交 `54d31d98` 复测时在宿主机高后台 GPU 负载（`66%–77%`）下观测到周期性 `2.0 FPS` 与加载期 `Code=2` 超时，果断执行二次 revert 提交 `a9cc9e6b` 使 `engine/mullion` 代码树与健康基线 `10e96f7a` **逐字节一致**（`git diff 10e96f7a a9cc9e6b` 为空，`AIRCONV_VERSION=137`）。
- **健康树 `10e96f7a` / `a9cc9e6b` 实机客观验收（`DailyApps` + `winecx-26.3-r35`, `3132990 -dx12`, `2048x1152`, `recoveryCount=0`, `RESIDUAL_PROCESSES=NONE`）**：
  - 3D 主菜单 `108–137 FPS`（`VRAM 1776 MB`）；3D 溪流飞越稳态（`PSO >= 1350`）：Apple 原生 Metal HUD **`19.88 FPS (50.30 ms)` / `18.28 FPS (54.70 ms)`**，Custom Metrics **`p50=23.4 FPS / avg=21.3 FPS / max=27.6 FPS`**，10 秒 Present 警告 **0 次**。
  - 客观窗口像素统计（去除右上角 HUD 的左 75% 区域，`4096x2304`）：`t0` `mean_luma=31.77, non_black=0.7899, uniq_sub4=6885`；`t1` `mean_luma=38.91, non_black=0.8877, uniq_sub4=43369`；`t2` `mean_luma=53.07, non_black=0.9129, uniq_sub4=92680`。
  - 连续推进帧间像素差值：`t0→t1 (8.9s)` **`mad=15.06, changed_pixel_frac=0.7294`**；`t1→t2 (9.0s)` **`mad=32.16, changed_pixel_frac=0.8284`**。
  - 1280px 验收缩图：`build/suites/black_myth_3132990/thumbs-1280/p2-fix-a9cc9e6b-wukong-3d-fly-{t1,t2}-1280.jpg`。
  - 注：经 `/Applications/Port86.app` 二次实测时因宿主机 `ZCode Helper` 后台占用 `75%–79% GPU Activity` 导致 UE5 `ComputeParts` 加载期命中 `Code=2`（`recoveryCount` 维持 `0`）；遵循 `AGENTS.md` 安全红线未在 79% 后台 GPU 争抢下强行反复重试，但已校验 `/Applications/Port86.app` 内置运行时与 `build/runtime/` 9/9 SHA-256 逐字节一致且 `a9cc9e6b` 代码树与 `10e96f7a` 零差异。
- **重编打包与 `/Applications/Port86.app` 部署校验（`DEVELOPER_DIR=/Library/Developer/CommandLineTools`，待用户肉眼确认后再发布 `v0.2.0-preview`）**：
  - `build/dist/Port86-v0.2.0-preview-macos-x86_64.zip`（SHA-256 `2255af87b30c7dc5ad41ecfa734547cf2e0d8fe0c75e03eb424241d8c568d19d`）并覆盖部署至 `/Applications/Port86.app`（`codesign --verify --deep --strict` OK、`PYC_COUNT=0`、`AIRCONV_VERSION=137`、`winemetal.so` SHA-256 `6c395411ce20...` 与 8 DLL 9/9 逐字节一致、`/Applications/Port86.app/Contents/Resources/bin/gptk-x86 doctor` `READY`、`/Applications/CrossOver.app` 未改动且验签通过）。
  - `build/dist/D3DMetal-x86-v0.2.0-preview-macos-x86_64.tar.gz`（SHA-256 `bba4201276861113c2a3f85b0db9490e209c35acf9070e362b99b303b0a6bab1`，35/35 `SHA256SUMS.txt` OK，解压后 `./bin/gptk-x86 doctor` 退出 0）。

### 2026-12-06 P2 里程碑（已由上方 `a9cc9e6b` 退化排查与回退条目替代）：Mullion 挑拣（v137 / `2f9258cc`）记录归档
- **P2-A 引擎精准挑拣（`engine/mullion` `x86-d3dmetal`，`10e96f7a` → `2f9258cc`，保留 `AIRCONV_VERSION=137` 且零 `airconv` 激进改动）**：
  - 分三组挑拣 8 项高收益上游改动并做 `Non-UMA`/`v137` 适配：（1）缓存与 Frame 1：`fc6396fa`（`db3b4f47` 二进制归档直写序列化）、`770f807a`（`7a0c78cf` 异步 `CacheWriter` 生命周期加固）；（2）Non-UMA 内存与 CPU 录制：`7290eee7`（`d990ae7a` Bundle 根常量改用分配器内存）、`df55102a` + `ba2aa069` + `b1e9957c`（`37986c1f` + `59da113f` Non-UMA L1 GPU Upload Heaps，`GPUUploadHeapSupported=TRUE`）、`360b5dd7` + `9502413e`（`45d243ca` `CREATE_NOT_ZEROED` 纹理复用池，排除 `!linear_atomic64` 纹理并保留 `placed_on_metal_heap` / 读写分离驻留与显存记账）；（3）同步与帧节拍：`7e53e0df` + `2f9258cc`（`068aab27` 导入/别名缓冲屏障并保留 Split UAV/RO 驻留）、`e6d6d21c`（`e720cc5d` MetalFX 空间缩放跟随视图尺寸与刷新率帧节拍）。
  - **实机 A/B 明确剔除 `d4d4265c`**：在 `DailyApps` 真实开源 `WineCX 26.3`（`winecx-26.3-r35`）+ Steam 下运行《黑神话：悟空》性能测试工具（`3132990`, `-dx12`, `2048x1152`）实测，包含 `d4d4265c` 在切入 3D 飞越时触发 **4 次** 10,000 ms Present 阻塞警告（`command buffer 9944/9964/9980 ... and a present` 与 `38851`），剔除 `d4d4265c` 后降为 **0 次**，`d3d12_queued_present` 耗时同步由 ~13s 降至 `3.25s`。
- **P2-A 全链路实机验证（RX 6750 GRE, macOS 26.7.2，全程 `recoveryCount=0`，`RESIDUAL_PROCESSES=NONE`）**：
  - 单例同步 D3D12 安全回归（默认与 `MTL_DEBUG_LAYER=1`）：`archive_draw`、`draws`（冷 3.22s → 热 2.56s，零归档写入报错）、`placed_rt_rmw`、`heap_pools`（`UMA 0, cache coherent 0, GPU upload heaps 1`）、`root_constants`、`alias_imported`（6/6）、`queued_present`（3.25s）、`metalfx`（`ngx`）、`atomic64`、`atomic64_parts`、`groupsync`、`render_pass`、`resolve`、`barrier`、`indirect` 全部 `RC=0`、`0 wrong results`。`d3d12_target_reuse`（`kind 0 round 2` 读回 `0xff000b05`）经 `MULLION_D3D12_TEXTURE_POOL=0` 对照复现相同结果，证实为 `AMDRadeonX6000MTLDriver` 进程内 `MTLStorageModePrivate` 孤儿显存复用特性而非 `45d243ca` 回归。
  - FSR 2.2.1 5 场景回归（`tools/suites/run_fsr2.py`，零 D3D12 错误）：`AbandonedWarehouse` Perf `p50=190.35 FPS`、Quality `p50=176.65 FPS`（`unique_colors=101420`）、Native `p50=151.4 FPS`；`Sponza-New` Quality `p50=47.15 FPS`、Native `p50=44.0 FPS`。
  - `DailyApps`《黑神话：悟空》性能测试工具（`3132990`, `-dx12`, 终版 `2f9258cc`）：3D 主菜单 `159.4–171.9 FPS`（`VRAM 1745–1759/12272 MB`，`PSO 166H–182H/0M`，`Res: Batched(225W–232W+42R/11H)`）；3D 飞越稳态 `VRAM 4342/12272 MB`、`PSO 1400H/21M`、`Res: Batched(463W–467W+90R/32H)`、10 秒 Present 警告 **0 次**，留存 1280px 缩略图 `p2-dailyapps-wukong-v137-3d-{title,bench}-1280.jpg`。
- **P2-B 文档同步、打包修复与 `v0.2.0-preview` 发行产物**：
  - 修复 `tools/package-release.sh` 遗漏 `port86_core/*.py` 与 `steam-wrapper/` 的打包问题，同步更新 `GPTK_For_x86/README.md`、`README.zh-CN.md` 与 `Port86/README.md`。
  - 全量单测：Python 单测 **105/105 OK (64.146s)**，Swift XCTest **66/66 OK (0.050s)**。
  - 发行产物与部署核验（均待用户确认后再打 `v0.2.0-preview` Tag 与 GitHub Release）：
    - `build/dist/D3DMetal-x86-v0.2.0-preview-macos-x86_64.tar.gz`（SHA-256 `b310b9d22273e6c55ca1f6defb50424f54287446a23c2487985170a1c9f9d9f9`，35/35 `SHA256SUMS.txt` OK，解压后 `./bin/gptk-x86 doctor` 退出 0）。
    - `build/dist/Port86-v0.2.0-preview-macos-x86_64.zip`（All-in-One，SHA-256 `c2154a71f4095ae3a45e6b1d68396f3074be02917bb6c39f1733dc2438383ee9`）并覆盖部署至 `/Applications/Port86.app`（`codesign --verify --deep --strict` 通过、`CrossOver.app` 未改动且验签通过、`PYC_COUNT=0`、`AIRCONV_VERSION=137`、内置 `winemetal.so` `e31b051748a5...` 与 8 DLL 同 `build/runtime/runtime-sha256.txt` 逐字节一致）。
    - `Port86/dist/Port86-v0.2.0-preview-macos-x86_64.zip`（UI-only，SHA-256 `47bfbcc69c55ff7854151627e8949da7903b15f60fa169c7dc23fce17d6deed8`）。

### 2026-12-06 三大实机体验缺陷收口：Steam CEF 应用级 DXVK 隔离、Electron 软件兜底固化与汉化 VN 字库/代理链修复
- **缺陷 1 — Steam 商店顶栏文字截断与蓝色喇叭重影/黑块 (`GPTK_For_x86`)**：
  - 新增 `tools/gptk-x86/port86_core/steam_dxvk.py`（`SteamDxvkIsolation`、`strip_wine_builtin_tag`、`locate_dxvk_and_dxgi_sources`）并接入 `port86_core/steam.py` 与 `tools/gptk-x86/gptk-x86`：将去 `"Wine builtin DLL"` DOS-stub 标记后的应用级 `DXVK-macOS`（`d3d11.dll`、`d3d10core.dll`）+ 原生 Wine `dxgi.dll` 部署至 `Steam/bin/cef/{cef.win64,cef.win7x64}/`，并仅对 `HKCU\Software\Wine\AppDefaults\steamwebhelper.exe\DllOverrides` 写入 `d3d10core/d3d11/dxgi = native,builtin`（同时卸载旧 `winmm` 代理）。
  - `cmd_run` 在检测到 `SteamDxvkIsolation` 生效时从 `WINE_D3DMETAL_OVERRIDES` 省略 `d3d10core,d3d11,dxgi`（保留 `d3d12,d3d12core,nvapi64,nvngx,winemetal=b`），并自动设置 `MVK_CONFIG_USE_METAL_ARGUMENT_BUFFERS=0`；`SteamService.launch_plan` 同步省略 `-cef-disable-gpu` 与 `PORT86_CEF_MODE`。
  - 实机验证：`DailyApps` Steam 商店页与库页（136 款游戏）顶栏 `Steam 查看 好友 游戏 帮助`、蓝色喇叭、地址栏与卡片零截断/零黑块/零重影；同容器经 Steam 启动 `3132990`（`b1-Win64-Shipping.exe`）子进程完整继承 `D3DMetal-x86 v137`（`b1-Win64-Shipping_{d3d11,d3d12,dxgi}.log`），`steamwebhelper.exe` 保持在 `DXVK-macOS v1.10.3 + MoltenVK 1.4.1`。
- **缺陷 2 — Electron 视觉小说加载/切页花屏黑块 (`Port86`)**：
  - `Sources/Port86Kit/Domain/ChromiumCompatibility.swift` 将 `softwareFallback` 参数收口为 `--no-sandbox --disable-gpu --in-process-gpu --disable-gpu-compositing`，并将 `ElectronDetectionResult.recommendedMode` 改为 `.softwareFallback`、新增 `recommendedBackend` 返回 `.wine`（不再对 2D Electron 程序默认强压 `D3DMetal-x86`）；同步更新 `Models.swift` 与 `LibrarySheets.swift` 全部 6 处自动探测入口。
  - 实机 A/B 对比（`sonoyome_more.exe` 全 4 阶段：Loading → 对话 → Config → 返回对话）：`WineD3D`（12.0s 起窗）与 `DXVK-macOS`（13.8s 起窗）均零黑块零残影零卡字，最终固化 `WineD3D + software_fallback` 为默认推荐预设并更新 `library.json`。
- **缺陷 3 — 汉化视觉小说（`ts魔王`）简体变繁体且横向拉伸 (`GPTK_For_x86` + `Port86`)**：
  - 定位四重根因：（1）游戏目录自带 32-bit `winmm.dll`（CialloHook + `uif_config.json` `EnableCnJpMap`）因 Wine 默认 `builtin` 未加载，导致简繁映射未生效；（2）`LXGWNeoXiHeiPlus.ttf` 真实家族名为 `LXGW Neo XiHei Plus`（无空格），且上游字体 `OS/2.ulCodePageRange1` 缺失 JIS 位（bit 17），同时 `OS/2.xAvgCharWidth = 1978` 约为真 Windows CJK 字体（`1024/2048`）的两倍；（3）`winetricks cjkfonts` 遗留 283 个繁/日冲突字体文件；（4）跨区域切换时 Wine 会覆写 `Tahoma` `SystemLink`。
  - 在 `port86_core/fonts.py` 与 `gptk-x86` 新增 `patch_pan_cjk_ttf_for_wine`（补齐 JIS bit 17 并归一化 `xAvgCharWidth = upem // 2`）、`cleanup_conflicting_prefix_fonts`（`prefix fonts --clean-conflicts` 隔离冲突字体并清理过期注册表项）、`tahoma_system_link_needs_heal` 自动自愈，以及 `cmd_run` 通用 `_detect_app_local_proxy_overrides`（为应用目录原生非 builtin 代理 DLL 自动注入 `n,b`）；`Port86` `ContainerService.swift` / `ContainersView.swift` 新增「清理冲突字库」入口。
  - 实机验证：`DailyApps` 隔离 283 个冲突字体（626.7 MB），以 `--locale ja_JP.UTF-8` 进入 `ts魔王` 真实角色对话界面，确认 `WINEDEBUG=+font` 精确命中 `LXGW Neo XiHei Plus`、`gm: 25×22` 方正无拉伸、纯简体中文清晰呈现。
- **全量单测、构建部署与状态**：Python 单测 **105/105 OK (60.988s)**，Swift XCTest **66/66 OK (0.049s)**；重建并覆盖部署 `/Applications/Port86.app`（`Port86-v0.1.0-preview-10e96f7a-macos-x86_64.zip` SHA-256 `7db9a6e1deefc17b934f90ab5c48784355da53b6b3280e6797396d9026b9d956`，`Signature=adhoc`，`codesign --verify --deep --strict` 通过，`PYC_COUNT=0`，`AIRCONV_VERSION=137`，`engine/mullion` 维持 `10e96f7a` 未改动，`RESIDUAL_PROCESSES=NONE`，`recoveryCount=0`）。

### 2026-12-06 P1 收口：全窗口毛玻璃材质统一、Electron/Chromium 兼容开关与 Galgame-CN 字体强覆写
- **全窗口毛玻璃材质统一 (`Port86`)**：在 `Port86App.swift` 添加 `UnifiedWindowMaterialModifier`（`.containerBackground(.thickMaterial, for: .window)`），为 `LibraryView`、`LibraryInspectorView`、`ContainersView`、`ContainerSheets`、`LibrarySheets`、`GeneralSettingsView`、`EngineSettingsView`、`LayerSettingsView`、`DoctorView`、`CacheView`、`OperationCenterView` 的全部 `Form`/`ScrollView`/`List` 添加 `.scrollContentBackground(.hidden)`，并将 `OperationCenterView` 与底部页脚/日志抽屉统一改为 `.background(.bar)` 轻材质，消除左右半透明割裂。
- **Electron / Chromium 一键兼容开关 (`Port86`)**：新增 `Sources/Port86Kit/Domain/ChromiumCompatibility.swift`（`ChromiumCompatMode` 两档：`disable_dcomp` 注入 `--disable-direct-composition --disable-gpu-vsync`；`software_fallback` 注入 `--in-process-gpu --disable-gpu --disable-gpu-compositing`），并在 `InstallExecutableSheet`、`ImportFolderSheet`、`BatchScanSheet` 与 `EditLibraryItemSheet` 集成 `resources/app.asar` / `chrome_elf.dll` 自动探测与一键开启建议，`LaunchService.swift` 去重合并注入启动参数。
- **汉化视觉小说（Galgame-CN）字体强覆写 (`GPTK_For_x86` + `Port86`)**：
  - `tools/gptk-x86/port86_core/fonts.py` 与 `tools/gptk-x86/gptk-x86` 新增 `galgame-cn` 模式：为 `FontSubstitutes` 补齐 `,128`（Shift-JIS）→ `,134`（GB2312）字符集映射并将泛 CJK 静态 TTF（`LXGWNeoXiHeiPlus.ttf`）固定置于 `FontLink\SystemLink` 首位；同时通过 `HKCU\Software\Wine\Fonts\Replacements` 强制将 `MS Gothic`、`MS PGothic`、`MS Mincho`、`Meiryo`、`Yu Gothic`、`ＭＳ ゴシック` 等 16 项日文字体覆写至泛 CJK 字库，解决容器安装 `cjkfonts` 后真实日文字体绕过 `FontSubstitutes` 的根因。
  - `Port86` 容器页 `ContainersView.swift` 与 `ContainerPresentation.swift` 清晰展示当前生效字体模式（标准泛 CJK / Galgame-CN 强覆写 / Windows 原生）并提供下拉一键切换。
- **实机、单测与部署验收**：Python 单测 **96/96 OK (118.823s)**，Swift XCTest **66/66 OK (0.062s)**；覆盖部署 `/Applications/Port86.app`（`build/dist/Port86-v0.1.0-preview-10e96f7a-macos-x86_64.zip` SHA-256 `71b23ae55e30df6e25c20ab42cf833b12de04e7c28fce896bc2296cd6fdc3cfb`，`Signature=adhoc`，`codesign --verify --deep --strict` 通过，`PYC_COUNT=0`，`engine/mullion` 未改动维持 `10e96f7a` / `AIRCONV v137`）。实机 `DailyApps` 验证 `user.reg` 写入全部 16 项 `Software\Wine\Fonts\Replacements` 与 `system.reg` `,128 -> ,134` 映射；`sonoyome_more.exe` 开启 `disable_dcomp` 后 5 个场景切换零局部黑块与残影且中文角色/对白清晰（`build/suites/port86-ui/p1-polish-sonoyome-dialogue-1280.jpg`），`Port86` 统一毛玻璃界面复核通过（`build/suites/port86-ui/p1-polish-library-material-1280.jpg`），`ts魔王`（`tenmao2_Gemini4neon.exe`）启动清晰无乱码（`build/suites/port86-ui/p1-polish-tsmao-galgame-cn-1280.jpg`）；收尾核验 `RESIDUAL_PROCESSES=NONE`、`recoveryCount=0`。

### 2026-12-06 P1：33 项核心系统字体固化与 Port86 macOS 26 原生 SwiftUI 重设计
- **后端防复发补丁 (`GPTK_For_x86`)**：在 `tools/gptk-x86/port86_core/fonts.py` 固化 33 项基础系统字体目录（31 项 macOS `/System/Library/Fonts/Supplemental/*.ttf` 含 `Tahoma`/`Arial`/`Microsoft Sans Serif` + 2 项 Wine `share/wine/fonts/{marlett,symbol}.ttf`，严格拒绝 CrossOver 路径），新增 `base_system_font_entries`、`base_system_font_registry_lines` 与 `missing_base_system_fonts`；接入 `font_registry_lines`、容器初始化流水线（CJK 与非 CJK 路径均生效）、`cmd_run` 跨引擎切换自动补齐（缺失才导入、健康零开销），并将 `TEMPLATE_SCHEMA_VERSION` 升至 `2`。实测 `DailyApps/system.reg` 校验 `Resolved=33, MissingInDailyApps=0`，全量 Python 单测 **94/94 OK (64.217s)**。
- **Port86 前端 macOS 26 原生重设计 (`Port86`)**：
  - 窗口与导航：`Port86App.swift` 切换为原生 `NavigationSplitView` + `.windowToolbarStyle(.unified)` + `MainWindowView`，彻底消除“系统标题栏 + 灰底副顶栏”双层割裂，移除侧边栏重复 `Port86` 大字与左下角常驻语言开关（归位至 `设置 → 通用`），新增 `⌘1/2/3/R/,` 快捷键。
  - 游戏库升级：`LibraryView.swift` 集成原生 `.toolbar` + `.searchable` + 网格/列表视图切换 + 右侧原生 `.inspector`（`LibraryInspectorView.swift`）+ 按需展开底部运行日志抽屉（平时零占用）；`LibraryItemCard.swift` 重做 8pt 材质卡片、柔和悬停与选中态、收敛高饱和胶囊并补齐完整右键 `.contextMenu` 与 `•••` 菜单。
  - 全页视觉统一：`ContainersView.swift`、`ContainerSheets.swift`、`EditLibraryItemSheet`（`LibrarySheets.swift`）、`SettingsView.swift`、`GeneralSettingsView.swift`、`EngineSettingsView.swift`、`LayerSettingsView.swift`、`DoctorView.swift` 与 `CacheView.swift` 统一对齐原生 `.formStyle(.grouped)` 与统一顶栏工具条。
  - 宿主 Python 健壮性修复：`CLIClient.swift`、`ContainerService.swift`、`LaunchService.swift` 优先直连 `/Library/Developer/CommandLineTools/usr/bin/python3` 并设置 `PYTHONDONTWRITEBYTECODE=1`，规避 macOS 26.7.2 `/usr/bin/python3` shim 触发 `xcodebuild` Bus error 并保证 `.app` 运行后仍保持 `PYC_COUNT=0`。
- **测试、签名与 CUA 实拍验收**：Swift XCTest **62/62 OK (0.051s)**；`tools/build-app.sh --runtime-dir build/runtime` 重打并部署 `/Applications/Port86.app`（zip `Port86-v0.1.0-preview-10e96f7a-macos-x86_64.zip` SHA-256 `233e45749598d9fc5a378c878a28141024b4ce4ef58064f0d4a041a081e47e51`，`Signature=adhoc`，`codesign --verify --deep --strict` 通过，`PYC_COUNT=0`，`engine/mullion` 未修改维持 `10e96f7a`）。实机 CUA + `sips -Z 1280` JPEG 逐页验收通过：`build/suites/port86-ui/p1-01-library-1280.jpg`、`p1-02-steam-card-1280.jpg`、`p1-03-edit-sheet-1280.jpg`、`p1-04-containers-1280.jpg`、`p1-05-settings-general-1280.jpg`、`p1-06-settings-diagnostics-1280.jpg`、`p1-07-settings-engines-1280.jpg`；退出后 `RESIDUAL_PROCESSES=NONE`，`recoveryCount=0`。

### 2026-12-06 P0 止损回滚 (v137 `10e96f7a`)、DailyApps Steam 修复与 3132990 实机验收
- **根因止损与引擎回滚**：`e5f103e1`（`AIRCONV v149`）合入的 500 个上游提交触发确定性 `MTLCompilerService` SIGSEGV（`libSC.dylib SC_SCCGCM::RebuildUseVector`）、15 线程 `MTLCompilerScheduler`/`MTLBinaryArchive_Serialize` 死锁与 4x 可写驻留膨胀（`459W -> 1899W`）。已在 `engine/mullion` 创建归档分支 `archive/upstream-v149-e5f103e1` 保留现场，将 `x86-d3dmetal` 干净回滚至 `10e96f7a`（`AIRCONV_VERSION=137`）并通过 `--force-with-lease` 同步到 `fork/x86-d3dmetal`（未触碰上游 `origin`）。
- **运行时、CLI 与应用重打**：将 `tools/gptk-x86/gptk-x86` 的 `AIRCONV_VERSION` 回调至 `137`（commit `68cdce5`），Python 单测 **91/91 OK（68.907 s）**。重编并校验 `build/runtime/`、`build/runner/` 与 `/Applications/Port86.app`（`build/dist/Port86-v0.1.0-preview-macos-x86_64.zip` SHA-256 `ed5e1e0ec34a9d7c3828f752f18511b643eb9dfac26e7c915165a83835dabdbc`），9 个运行时二进制 SHA-256 与 `build/runtime/runtime-sha256.txt` 完全一致（`winemetal.so`: `7aabce09...`, `d3d12core.dll`: `8014f331...`, `d3d11.dll`: `c0230421...`, `dxgi.dll`: `f5e1e905...`），`codesign --verify --deep --strict` 通过，`PYC_COUNT=0`。
- **DailyApps 容器切换到开源 WineCX 26.3 与 Steam 根因修复**：
  - 终止挂起进程并将 `DailyApps/.port86-prefix.json` 与 `library.json` 统一切换至开源 `Engines/winecx-26.3-r35/engine`（`PORT86_CEF_MODE=in-process-gpu`、`msync=true`），同步 v137 Mullion DLL 与 WineCX 兼容 32/64 位 `winmm` 代理，隔离 34 个 Wine 11.21 残留 builtin DLL 与 20 个 Wine 11.21 WinRT `ActivatableClassId` 注册表项。
  - 通过二分定位确诊 `DailyApps` Steam 停在 `CreateResponse: handle:65536` 的根本原因：Wine 11.21 曾把 `system.reg` 的 `[Software\Microsoft\Windows NT\CurrentVersion\Fonts]` 改写为 `Z:\...` 并遗漏了 `Tahoma`/`Arial`/`Microsoft Sans Serif` 等 33 项核心系统字体注册，导致 `steamwebhelper.exe`（CEF）解析系统字体回退时触发 578 层 `uisettings2_get_TextScaleFactor` 递归栈溢出（`EXCEPTION_STACK_OVERFLOW`）。补齐 33 项指向 macOS `/System/Library/Fonts/Supplemental/` 与开源 `winecx-26.3-r35/engine/share/wine/fonts/` 的字体注册（零 CrossOver 路径）后，Steam 在 11 秒完成 `FirstPaint` 且 `stack_overflow=False`，自动登录 `Tesget` 账号，库界面完整非黑屏（证据：`thumbs-1280/p0-dailyapps-steam-lib-1280.jpg`）。
- **3132990（黑神话：悟空 性能测试工具 `-dx12`）实机 3D 验收**：
  - 确认 `DailyApps` 内已完整存在 8.37 GB（`SizeOnDisk=8365222843`, `StateFlags=4`, `buildid=15365379`）安装，无需重复迁移。
  - 在 `DailyApps`（`winecx-26.3-r35` + `v137` `10e96f7a`）下完成首次着色器编译，依次进入 3D 主菜单（`2048x1152`，Metal HUD **93.08-160.55 FPS**，`GPU 5.45-9.83 ms`，`VRAM 1837/12272 MB (Non-UMA)`，`Res Batched(232W+44R/11H)`）与实时 3D 性能测试飞越场景（游戏内 **23 FPS**，Metal HUD **17.31 FPS**，`Metal: 4.66 GB`，`VRAM 4442/12272 MB`，`Res Batched(453W+90R/32H)`，实景溪流/木桥/岩壁/植被渲染清晰）。
  - 全程前后 `recoveryCount=0`，退出后 `RESIDUAL_PROCESSES=NONE`。证据归档于 `build/suites/black_myth_3132990/thumbs-1280/p0-dailyapps-wukong-v137-3d-{title,bench}-1280.jpg`。
- **临时容器清理与宿主完整性**：删除旧临时测试容器 `cxbottle-wukong-v135`（16 GB）、`winecx-prefix`（13 GB）、`winecx-standalone-prefix`（16 GB），释放约 45 GB 磁盘空间（`build/suites/black_myth_3132990/` 降至 3.8 GB）；`/Applications/CrossOver.app` 与 `/Applications/Port86.app` 均通过 `codesign --verify --deep --strict`。

### 2026-12-04 Port86 Stage 2/3：可信开箱、Steam 生命周期与 CUA 发布验收
- **统一任务与状态**：新增 `OperationCenter` 的容器初始化、克隆、Steam 安装/启动/同步、运行库与转译层任务事件，界面持续展示阶段、百分比、详情、取消与失败恢复；`ResourceState` 和 `OnboardingState` 消除首屏“0 项/无引擎”闪烁，干净数据根可完成导入 Wine → 一键标准容器 → 空游戏库。
- **对象模型与减负**：`ProductID`/`ContainerID`/`ContainerRecord` 与兼容的 `LibraryItem` 映射落地；Steam 作为普通库卡片，三页壳保持 Library/Containers/Settings，高级 Win 版本、DPI、字体、盘符、DLL/Winetricks 收进容器折叠区。
- **克隆与日志**：标准容器建立后通过 `/bin/cp -cRP` APFS CoW 克隆，最终 CUA 测得 `273 ms` 并自动聚焦新容器；展示日志按 `65,536` 字符上限保留尾部，nested `tasket/cpuset`、curl/wget 进度噪声被过滤，可操作错误仍保留。
- **Steam 根因/生命周期**：`winmm` inline hook 将组合策略注入真实动态加载的 CEF；`steam launch` 改为独立进程会话并写入 `drive_c/Port86/steam-launch.log`，父 CLI 在确认 launcher 单元启动后立即返回，不再等待 `start.exe` 或后代 Pipe EOF。最终 CUA 显示“Steam 已转入后台运行”后卡片立即恢复可操作。
- **字体与底座**：标准容器一次性完成 `wineboot`、WoW64、`win10`、LXGW CJK 字体/注册表映射与 RGB 平滑、四个已应用运行库、VC++ 检测键；`Microsoft YaHei`、`SimSun`、`SimHei`、`Microsoft JhengHei`、`MS Gothic`、`Meiryo` 等映射到 `LXGW Neo XiHei Plus`，韩文明确由自定义字体或 `winetricks cjkfonts` 覆盖。缓存复用最终初始化耗时 `283.36 s`，首次冷缓存为 `502.11 s`。
- **测试**：`./script/test.sh` 的 XCTest 38/38 通过（0.024 s）；`python3 -m unittest discover -s tools/gptk-x86/tests -v` 66/66 通过（61.54 s）。release app 使用 `DEVELOPER_DIR=/Library/Developer/CommandLineTools` 构建，ad-hoc `codesign --verify --deep --strict` 通过，bundle 无 `.pyc`/`__pycache__`。
- **真实 CUA**：从全新 `PORT86_DATA_DIR` 导入 Wine、创建/克隆容器、安装 Steam、同步隔离 `appmanifest_570.acf`、启动 Steam，并检查三页与高级区。最终 Steam 主窗口 `2560x1600`：mean luma `121.195`、black<8 `1.2185%`、near-black<20 `2.6207%`、bright>60 `59.0239%`、唯一 RGB `213642`；进程证据 `renderer=3`、`gpu-process=0`，`+macdrv` 无 `Cross-process child window Metal swapchains are not implemented`。证据位于 `build/suites/port86-stage23-e2e/`。
- **发布状态**：最终 `/Applications/Port86.app` 与 dist 主二进制 SHA-256 均为 `7cdb7e0ca7df7f9a9ac8b23ff6d309cf962e3c50eea3187917c47a3a9a51e51f`；`doctor --json` rc=0、1.37 s，确认 AIRCONV v135、Metal 3、Mac2、Apple7=false、AMD RX 6750 GRE、runtime OK。临时数据目录已清理，`RESIDUAL_PROCESSES=NONE`，4 个 IOAccelerator 实例的 `recoveryCount` 均为 0。未修改 `engine/mullion/src/`。

### 2026-12-04 Port86 Stage 0/1：工作流升级与真实 Steam GUI 闭环
- **阶段 0**：在 `.references/` 建立 Whisky、Highball、highball-db、Bottles、Sikarugir、Heroic 六个 depth-1 只读参考克隆，并以 `/.references/` 排除提交。安装并启用 `swiftui-expert-skill` 与 `swiftui-skills`，后者已从 Xcode 26.6 提取 20 份 Apple 文档。CUA 桌面访问、现有 REA MCP 与三个只读子 Agent 均完成核验，子 Agent 未改写代码。
- **Steam 根因修复**：REA 确认 Gcenx Wine 11.21 的 64 位 `kernelbase!GetCommandLineW/A` 为 8 字节叶子函数、32 位为 12 字节叶子函数，`kernel32` 仅为 `jmp [IAT]` 转发。`winmm` 代理改为经序言校验后直接 inline hook `kernelbase` 两个入口，不再只修补已加载模块 IAT；后加载、直接导入 `kernelbase` 的 DLL 现在也能取得 `--in-process-gpu`。
- **隔离配置与语言**：新增 `PORT86_DATA_DIR` 贯通 Swift、LibraryStore 与 CLI，可从完全独立的数据根运行。新增 Steam 启动语言契约，简体中文 Port86 会向 `steam.exe` 传入 `-language schinese`。
- **真实 GUI 验收**：从干净隔离数据根通过 CUA 点击「添加 → 安装 Steam」，等待官方安装完成，再从普通 Steam 卡片点击「启动」。WindowServer 先出现 `Sign in to Steam`，中文复测出现 `登录 Steam`。中文登录表单、密码、登录按钮、二维码说明与帮助链接清晰，无方块、非黑屏；截图为 `build/suites/steam-e2e/gui-first-run/Screens/steam-signin-zh.png`。
- **进程与日志证据**：同一时刻 `browser=1`、`renderer=1`、`utility=2`、`type=gpu-process=0`，browser CPU 约 25.3%，hook 日志为 `hooks=installed`、`hook_w=installed`、`hook_a=installed` 且命令线包含 `--in-process-gpu`。证据保存在 `build/suites/steam-e2e/gui-first-run/{process-evidence.json,window-evidence.txt,port86,steam-logs}`。
- **测试与清理**：Python 64/64、Swift 11/11 通过；release app 外层与嵌套 `Wine.app` strict ad-hoc 签名通过，bundle 无 `.pyc`/`__pycache__`。隔离数据从 2.9 GB 清理为 368 KB 证据集，`RESIDUAL_PROCESSES=NONE`、`recoveryCount=0`。未修改 `engine/mullion/src/`，`AIRCONV_VERSION=135`。
- **已验证 UX 缺口（留待阶段 2）**：Steam 安装期间主界面仅禁用 Add，未展示已有阶段/进度；首屏在异步刷新期间仍短暂显示“无引擎/0 项”；Steam 客户端仍使用独立卡片而不是普通产品模型；Doctor/Layer/Container 的加载与失败状态仍未统一。三个只读子 Agent 已给出按 P0/P1/P2 排序的代码锚点和最小改造路径。

### 2026-12-03 Port86 First-Run Steam Proxy, UI Reduction and Font Policy Repair
- **Steam first-run root fix**：新增容器级 32/64 位 `winmm.dll` 代理与 `winmm_orig.dll` 保存策略，AppDefaults 仅对 `steamwebhelper.exe` 设置 `winmm=native,builtin`。代理覆盖 Wine 11.21 全部 189 个导出（ordinal 2–190）；由于 Wine 缓存 `GetCommandLineW` 指针，最终实现改为进程加载期 IAT hook，而不是无效的 PEB 命令行改写。全新 prefix 的真实 `steam install → steam launch` 未调用 wrapper patch、未创建 `Steam.cfg`，Steam 自更新后官方 helper 直接进入无 GPU child、正常 renderer 的登录窗口。
- **UI reduction**：删除 1,640 行 `EnginesAndPrefixesView.swift`、471 行 `BottlesView.swift` 与 105 行 `SteamHeroView.swift`。Library 改为搜索/筛选/单一 `+ 添加`菜单与普通卡片，Steam 作为普通应用卡；Containers 改为 Wine/CrossOver 分组左列表与右详情，高级配置默认折叠；Settings 仅保留 Wine 引擎、转译层、缓存与 Doctor。
- **Font root fix**：`PrefixPipeline` 调整为 `winetricks → fonts → VC runtime`，`corefonts` 后再次应用字体策略；Noto 模式不再删除 CJK `FontSubstitutes`，而是把 YaHei/SimSun/SimHei/JhengHei/MS Gothic/Meiryo 等映射到 `LXGW Neo Xi Hei Plus`，并保留 UI FontLink。Reset/windows-native 模式会清理 LXGW 注册、FontLink 与 owned substitutes。
- **验证**：Python 61/61、Swift 8/8；32/64 位代理导出契约、幂等部署、失败回滚、卸载恢复均通过。标准容器 6/6 运行库完成；实际注册表确认 CJK 映射集合，Win32 中文/繁中/日文/ASCII 对话框约 82% 非黑像素、2,825 色且肉眼无方块，韩文保持不宣称覆盖的边界。
- **边界**：未修改 `engine/mullion/src/`，`AIRCONV_VERSION=135`；未运行 GravityMark DX12 或黑名单 L2，未触碰 CrossOver 本体、正式 Steam 瓶或 `DailyApps`。

### 2026-12-02 Port86 Steam Foundation, CEF Ladder and Three-Page Refactor
- **Python core**：新增 `tools/gptk-x86/port86_core/`，包含受保护路径校验、VDF/ACF 扫描、持久化 Winetricks 缓存、六步标准容器流水线、Steam 生命周期、wrapper 策略、更新暂停状态与 Steam 库候选输出。原有 `doctor`、`cache`、CrossOver 补丁等命令契约保持不变。
- **Steam wrapper**：新增 x86/x64 MinGW `steamwebhelper.exe` wrapper 与 32 位 WoW64 probe。wrapper 保留 argv/env/cwd/句柄/退出码，支持 Steam 更新后的 vendor helper 修复和 manifest 模式切换；build script 可重复构建三个 PE。
- **SwiftUI**：新增 `Port86Kit` 与 Library/Containers/Settings 三页壳，CrossOver 补丁、缓存、诊断、引擎与转译层收进 Settings 分段；旧 Prefix 管理收入 Container Advanced sheet；Library 顶部新增 Steam 安装/启动/同步入口。`Wine.app` AppKit activator 已打包并 ad-hoc 签名。
- **验证**：Python 38/38、Swift Testing 7/7、release app 构建和嵌套/外层 `codesign --verify --deep --strict` 均通过。隔离容器 6/6 步完成：`wineboot --init`、`PORT86_WOW64=1`、win10、LXGW RGB 字体、六个标准运行库与 VC++ 四个检测键；共享 Winetricks 缓存约 142MB。
- **Steam 实测**：Steam 更新完成并生成 `cef.win64` helper；wrapper patch 实际进入运行进程。单独 `--in-process-gpu`、单独 `--disable-gpu --disable-gpu-compositing`、`--disable-gpu --single-process`、WineD3D 与 virtual desktop 均未取得可见非黑窗口。2026-12-03 定向复测确认，主进程 `-cef-disable-gpu -cef-disable-gpu-compositing` 加 WebHelper browser `--in-process-gpu --disable-gpu --disable-gpu-compositing` 可正常显示 Steam 登录页：无 GPU 子进程、renderer 正常、`+macdrv` 不再报告跨进程 Metal swapchain、用户屏幕截图清晰可见。该组合已成为默认策略；Windows `PrintWindow` 仍可能返回全零假阴性，macOS `screencapture` 因无 Screen Recording 权限不可用。
- **根因与停线**：证据汇总于 [STEAM_WEBHELPER_CROSS_PROCESS.md](docs/STEAM_WEBHELPER_CROSS_PROCESS.md)。Gcenx Wine 11.21 明示 `Cross-process child window Metal swapchains are not implemented`，CEF 进程拓扑无法绕过父 HWND 的跨进程归属。修复需要 Wine `winemac.drv` remote-child Metal layer 或等价运行时能力，超出本轮“不改 engine/mullion/src、不改 Wine 运行时”的边界。
- **部署状态**：已完成 `build/dist/Port86.app` 构建和签名验证，但因 Steam 非黑屏验收未通过，没有覆盖 `/Applications/Port86.app`，也没有 push 到远端。`engine/mullion/src/` 未修改，`AIRCONV_VERSION` 保持 135。

### 2026-12-02 离线 REA 引擎审计与真实软件兼容矩阵
- **REA 环境**：完成 `rea-agents 7.0.0` Codex MCP 注册核验，并补齐 Ghidra `12.2` 与 macOS x64 `decompile`。Ghidra provider 的安装、版本、headless、native decompiler 与 JDK 检查全部健康；注册环境记录 `GHIDRA_INSTALL_DIR`、`JAVA_HOME` 和 checkpoint 目录，当前 Harness 需重启一次才能让已运行的 MCP 进程继承这些值，无需重启 macOS。REA 证据保存在 `~/Library/Caches/rea-ghidra/` 与 REA retained-Evidence 缓存，未写入受保护应用。
- **驱动白盒**：经只读 dyld shared cache 提取 `AMDRadeonX6000MTLDriver` 与 `Metal` 分析副本（驱动 SHA-256 `3ce85a36...e4aa`，12,973 个函数）。REA 证实 GFX10 同时暴露 `supportsMeshShaders == true` 和 compute-based mesh emulation 路径；`drawMeshThreadgroups` 可进入 `drawMeshShaderEmulationCommon`，后者使用 mesh intermediate buffer 与多个内部 compute dispatch。0-RTV、D16 fragment-key、discard 链接、archive-miss 重试、residency 注册和 compute barrier 分层均已记录为静态 `observed/inference/unknown`，未作运行时归因。
- **Apple GPTK 对比**：`D3DMetal` 导入 `libmetalirconverter` 的 GS/tessellation/stream-out emulation 入口；`libmetalirconverter` 导出对应 `IRCompiler*` API。D3DMetal 将 indirect 拆成 render/compute setup；mesh archive miss 会清除 `MTLBinaryArchive` fail-on-miss 后重试。该结果只用于通用设计借鉴，不复制专有代码。
- **引擎台账**：确认 `E-01` GS Triangle/LineStrip 在 `maxvertexcount` 边界可向 `air.set_index_mesh` 写入 `256/257` 并由 `i8` 参数截断；`E-02` Metal 3.1 设备仍可被 barycentrics / `GetAttributeAtVertex` 路径强制升级到 `SM50_SHADER_METAL_400`；`E-03` `VertexShaderHasPosition` 把签名解析失败当成“存在 Position”。本轮未改 `engine/mullion/src/`，`AIRCONV_VERSION` 保持 `135`；建议一次打包升至 `136` 并先跑离线 AIR 边界测试。
- **真实软件审计**：Port86/四转译层的 Top-5 缺口为 PE/API/后端预检缺失、D3D11/12 Video Device/Processor 缺失、D3D9/32 位旧应用无统一路径、WebView2/MF/GStreamer 未进入健康检查、Mesh/GS 暴露面大于已验证安全面。审计同时纠正字体文案为中日文 LXGW 字库，韩文仍需自定义字体或 `winetricks cjkfonts`。
- **下一阶段矩阵**：新增 [OFFLINE_REA_ENGINE_AUDIT.md](docs/OFFLINE_REA_ENGINE_AUDIT.md)，给出自然重启后的 R1/R2、去重安全 L2、VSCodium、mpv、UE stock template、Unity HDRP stock template 与 DX12 sample 的有限时验收标准。全程未运行 Metal/Wine/D3D/GPU、GravityMark、黑名单 L2 或 `doctor`；未触碰 CrossOver、正式 Steam 瓶与 `DailyApps`，未修改引擎源码或部署应用。

### 2026-12-02 v135 AIR 控制流安全修复、宿主证据归因与 Port86 收口
- **引擎修复**：`23df801` 将 `AIRCONV_VERSION` 提升至 `135`，`b0d397d` 完成 `SimdgroupImplicitMemBarrierPass` 的保守 CFG 门禁。隐式 `air.simdgroup.barrier` 现在只允许插入 AIR kernel 中无环、且后支配 entry 的 threadgroup store block；自然循环、不可归约循环、非统一分支与 helper 均跳过，显式 workgroup barrier 不变。`host_simdgroup_barrier` 输出 `passed: 0 wrong results`，离线 `uniform.v135.ll` / `divergent.v135.ll` 分别保留 / 移除隐式 SIMD barrier。
- **R1 归因纠正**：已确认实机 divergent 用例加载的是最终 v135 运行时而非 v134；子进程 `rc=0` 且输出 `0x12345678 / 0xb791f3dd`。持久化 ioreg 中 `fLastSubmissionPID=5648` 对应 Microsoft Edge GPU process，证明后续 74% Activity 不能直接归因为 Wine 挂死。全局 GPU 统计没有逐命令 PID 归属，`submitted-completed` 也不能单独证明队列属于探针。
- **取证修复**：新增 [health_evidence.py](tools/suites/health_evidence.py)，三个 P0 runner 共用逐事件 JSONL (`flush` + `fsync`)、原子 `case.json`、baseline/preflight/sample/after/settle 全量保留，以及 `fLastSubmissionPID` 到进程名的解析和 `case/wine/external/unknown` 分类。R1、R2 与安全 L2 runner 的 CPU self-test 全部退出 `0`；外部后台 Activity 不再计入 case-attributed hot 熔断，`recoveryCount` 与 orphaned-VRAM 硬门禁保留。
- **部署**：`build/dist/Port86.app` 的 `AIRCONV_VERSION=135`、`winemetal.so` SHA-256 `ad3312f4...46241a` 与 `build/runtime` 一致。覆盖部署后 `/Applications/Port86.app` 通过 `codesign --verify --deep --strict`，旧 v134 保留于 `build/archive/Port86-v134.app`。本轮未启动 App、未运行 `doctor`、未调用 Metal/Wine/D3D。
- **待验证边界**：v135 的 GPU 安全 L2（divergent barrier、groupsync、void VS UAV、indirect、pipeline statistics）留到下一次自然重启后的健康基线执行；完整 GravityMark DX12 继续封禁。

### 2026-12-02 P0：REA、重启后基线、CJK 缺口与 GravityMark 离线 shader 取证
- **REA MCP**：从项目外目录通过 Clash 代理运行 `npx rea-agents@latest setup --client codex`，安装 `rea-agents 7.0.0`、MCP 注册与 REA skill v63（274 tools）。`rea doctor --client codex --skill --json` 报告 Node、Codex 注册与 skill 均健康；配置备份为 `~/.codex/config.toml.rea.backup`。当前轮次未配置 Hopper/Ghidra/IDA provider。
- **重启后基线**：macOS 于 `18:14:34` 重启；`recoveryCount=0`。静置后 AMD 侧约为 `GPU Activity 25% / 35 W / orphanedReusableVidMemoryBytes 2.9 GB`，活动主要来自 Codex/ChatGPT renderer 与 WindowServer。`gptk-x86 doctor --json` 在 2.23 s 内退出 0，确认 RX 6750 GRE、Metal 3、Mac2、非 UMA、AIRCONV v134。`/Applications/Port86.app` 通过 `codesign --verify --deep --strict`。三仓基线为根 `a1d918e`、Port86 `fb6a657`、Mullion `c7b2f1a`；删除用户确认的生成缓存 `engine/mullion/tests/__pycache__/`。
- **CJK MessageBoxW**：新增 [cjk_messagebox.cpp](tools/probes/cjk_messagebox.cpp)，在 `/tmp/p86_cjk_gui` 隔离前缀中显示并自捕获 Win32 Unicode 对话框。简中、繁中、日文和 ASCII 清晰，Hangul 仍为方块；`MS Shell Dlg` / `MS Shell Dlg 2` 均替换到 `LXGW Neo XiHei Plus`，额外复制并 FontLink 到 `AppleGothic.ttf` 也未消除方块。因此当前字体包不能宣称为完整 CJK；证据在 `build/suites/port86-cjk/`。
- **离线 shader 定位**：REA 读取带 WAL 的 GravityMark v134 缓存快照（DB SHA-256 `d59b21c8...231a`，WAL SHA-256 `0f42990a...c77c`，1,056 行）。精确定位 `ps_mainaab9f0b8` row 695、`ps_main6b0cbf0b` row 701、`ps_main31e3d747` row 691、`cs_1ddb020e_efbdaf8edf9ec78d3d5...` row 997；使用 `airconv -S` 生成 LLVM IR。目标 metallib、IR、崩溃报告和 SHA-256 manifest 归档在 `build/suites/gravitymark/forensics/`。详见 [P0_OFFLINE_SHADER_FORENSICS.md](docs/P0_OFFLINE_SHADER_FORENSICS.md)。
- **最小复现候选**：`SimdgroupImplicitMemBarrierPass` 存在明确的 uniformity FIXME，目标 CS 的 `air.simdgroup.barrier` 位于 `thread_id.x == 0` 的分支内。新增 [divergent_shared_barrier.hlsl](tools/probes/divergent_shared_barrier.hlsl) 对照：uniform 变体把 barrier 放在 entry，divergent 变体把 barrier 放在只由线程 0 到达的 block。该结果证明合法 HLSL 会产生非统一 SIMD barrier，但 AMD 运行时挂起尚未用时限 GPU 探针确认。
- **当前状态**：P0 未完成。GravityMark 实机保持封禁；下一步是先在严格超时与 `recoveryCount` 熔断下运行 `d3d12_divergent_shared_barrier` 最小 L2，再决定通用编译器修复。未运行 GravityMark，未修改 CrossOver、正式 Steam 瓶或 `DailyApps`，未部署或推送。

### 2026-11-28 GravityMark 三端同口径基准与 Ghostrunner Case A/B 最终止损收口（`engine/mullion` @ `2870cfc` / `AIRCONV_VERSION=133`）
- **第一阶段：GravityMark 1.89 三端同口径自动化基准（洁净 `e977d0e` / `AIRCONV_VERSION=133`）**：
  - 统一口径：`1920x1080` 窗口（`sips` 实测原生 Metal 与 D3D12 `shot.png` 均为 `1920x1080` 物理像素）、`-vsync 0 -temporal 1 -raster 0 -meshlet 0 -raytracing 0 -benchmark 1 -count 1`，200,000 小行星纯光栅/计算路径；自动化脚本已沉淀至 [run_gravitymark.py](tools/suites/run_gravitymark.py)（本地提交 `ab4b356`），归档于 `build/suites/gravitymark/`。
  - **macOS 原生 Metal**：`rc=0`，`Score=20728`，`Time=167.0s`，`FPS=124.1`（稳态 `mean=8.041 ms`, `p50=8.095 ms`, `p95=10.238 ms`），`shot.png` 画面完整锐利。
  - **`GPTK_For_x86` D3D12**（`lsof` 实证加载 `d3d12core.dll` + `winemetal.so`）：`rc=0`，`Score=99`，`Time=196.9s`，`FPS=0.5`（转译效率 `0.40%`，稳态 `p50=1014.58 ms`）；日志报 1 条 PSO 创建失败（`c0d733013f...`: `RasterizationEnabled is true but the vertex shader's return type is void`）与 4 次 `10000 ms` 命令缓冲区超时告警；`shot.png` 小行星已绘制但地球/背景缺失且存在白色大三角。25 秒 `MULLION_DIAG=profile`（`mullion-26707.diag`）定位主帧命令缓冲区（`cb=127/134/141/148/155/162`）GPU 耗时达 `735–2830 ms/frame`（`Device Utilization %=99`）；简要验证 4 行 `!ps_func && !dsv_mask` 修复未触发消除 `c0d733013f`，按约束立刻回滚并保留洁净 `e977d0e`。
  - **`GPTK_For_x86` D3D11**（`lsof` 实证加载 `d3d11.dll` + `winemetal.so`）：第 87/88 帧触发 `Code=2`（GPU Timeout）→ `Code=4`（SubmissionsIgnored），于 `420.53s` 超时退出（`rc=-124`），与 D3D12 共享重负载 Compute/Render 帧超时特征。
- **第二阶段：通用 `IndirectMeshDraw` 32B 对齐修复与 Ghostrunner Case A/B 带熔断终审止损**：
  - **通用对齐修复（`engine/mullion` `2870cfc`）**：在 [d3d12_command_allocator.hpp](engine/mullion/src/d3d12/d3d12_command_allocator.hpp) 将 `IndirectMeshDraw` 补齐 32B 对齐并加 `static_assert`（`control_points@32`, `arguments@64`, `threadgroups@84`, `zero@96`, `sizeof=128`），在 [d3d12_command_signature.cpp](engine/mullion/src/d3d12/d3d12_command_signature.cpp) 镜像 `mullion_indirect_mesh_draw`；通过 `d3d12_geometry.exe`（`passed:0 wrong results`）与 `d3d12_gs_cubemap_timeout.exe dxbc s6f`（`hr=0x00000000`, `s6f=PASS`）。
  - **Case B（`b7`）复检**：独立进程运行 `d3d12_gs_discard_link.exe dxbc b7`（`39.45s`，熔断未触发），全部 8 条 `b7_*` 精确格式独立 PSO 均返回 `hr=0x00000000` 并成功提交（`rc=10` 仅来自既有 `b6` 负向拓扑/保守光栅子用例 `0x80070057`）。
  - **Case A 安全隔离与硬熔断止损**：在 [d3d12_gs_cubemap_timeout.cpp](tools/probes/d3d12_gs_cubemap_timeout.cpp) 新增 `s7_iso_{small,rtv_d32,r32,indirect}` 并重新编译；首项极小规模测试 `s7_iso_small`（`draw2_count=300`, `1024x1024x6`, `0 RTV + D16_UNORM`, `R16_UINT`）即在 `45s` 超时触发硬熔断，按规程立刻终止全部后续 GPU 测试并清理 `wineserver`，将 `AMDRadeonX6000MTLDriver` 下 6-slice 立方体贴图 GS 模拟网格管线超时限制正式登记至 `AGENTS.md` 第 20 条结案。

### 2026-11-28 路线 A（迭代 1）：Case A 方案 1/2 实测证伪、Case B `gs_func` 真身实证与 `TD-04` 工具链对齐（保持 `e977d0e` / `AIRCONV_VERSION=133`）
- **严格守约**：全程零修改 `engine/mullion/src/airconv/*`（`AIRCONV_VERSION=133` 不变）、未触碰 TD-05/TD-06、完整保留 `1490626` 已推送的 GPL-3.0 `LICENSE`、双语 `README.md` / `README.zh-CN.md` 与 `docs/EXTERNAL_TECH_BRIEF.md`，未执行 `git push`。
- **Case A（`TD-01` `Code=2` GPU 超时）A/B 实测——方案 1 与方案 2 均被证伪**：
  - **方案 2 对照（`MULLION_MAX_MESH_THREADGROUPS` 调低 `MeshBytesPerDraw` 拆分 `max_object_threadgroups`，零引擎改动）**：在 `d3d12_gs_cubemap_timeout.exe dxbc s7` 上实测，`CAP=64`（`131,072 < 180,224` B/object）触发 `Omitted mesh draw`；`CAP=256`（`max_parts=2`，极端拆至每批仅 2 个 object threadgroups）仍在 `s7_exact_smalltri_a1a2_d16` 触发 `Code=2`（`0x887a0006`）；`CAP=1024`（`max_parts=11`）在 `s7_exact_fulltri_a1a2_d16` 仍触发 `Code=2`。
  - **方案 1 对照（`!WMTGPUFamilyApple7` 跨 Mesh/GS PSO 拆分 `MTLRenderCommandEncoder`）**：
    - L2 `s7` 上，将 `d1cea162`（`pass=2`）与 `5be4b31c`（`pass=3`）拆进独立 RenderEncoder 后仍触发 `Code=2`；即便开启 `MULLION_D3D12_ISOLATE=1` 拆为两个独立且串行 `waitUntilCompleted` 的 `MTLCommandBuffer`（CB 3 `d1cea162` `Completed` -> CB 4 单独 `5be4b31c`），CB 4 依然触发 `Code=2`，而 `s7_a2_only`（`a1=0, full_tri=1`）多次稳定在 `0.05s` 内通过（进程总耗时 `3.22s`）。
    - Ghostrunner `-dx12` 实机（`dx12_scheme1_enter`）中，方案 1 成功将 `d1cea162`（`pass=182902`）与 `5be4b31c`（`pass=182903`）拆分为独立 RenderEncoder（此前 `d1cea162` 已连续成功 7 次），但在关卡内**首次**执行 `5be4b31c`（`count=207618, warps=6921, 1024x1024x6 D16_UNORM`）时仍在 `command buffer 20960` 立即触发 `Code=2` 超时。
  - **回退与探针就绪**：已彻底撤销方案 1 引擎修改，将 `engine/mullion` 恢复至洁净 `x86-d3dmetal`（`e977d0e`）并重新同步 `build/runtime`、`build/runner` 与隔离 CrossOver 覆盖层；已在 [d3d12_gs_cubemap_timeout.cpp](tools/probes/d3d12_gs_cubemap_timeout.cpp) 新增并编译 5 项 L2 消融用例（`s7_ab1`–`s7_ab5`，区分 `full_tri` / `D32_FLOAT` / 独立 DSV / `count=6`）。
- **Case B（`TD-02` `user(reg)` 链接失败）`gs_func` 真身 100% 实证**：
  - 通过临时仅失败路径 `gs_key=` 诊断在 `dx12_scheme1_enter` 捕获全部 8 条失败 `Deferred` 几何管线的 4 个唯一 `cache_133` 键并逐一查库验证：
    - `bf5c577c+1f3d6dbc+{30c415e0, 53417171, fc0d9b94}` -> `gs_key=7e52d49a838afaafa27a8c7e141531d5c87d1abd`（`ROW[1471]`, `5821 B`, `rtai=True`, `nregs=4`, 完整含 `user(reg0_0..0_3)`, `2x RGBA16F (rt0=115 rt1=115)`, `dsv_fmt=0`, `nopersp=0x1`, `strip=0`, `layout_type=0`；同组 `30c415e0` 在 `topo=5` `strip=1` 路径链接成功并正常绘制）。
    - `139d8204/e359ee22+c0ba2dbd+{d22956c3, 0c03fd09, bed00d2e, a0cdd94c}` -> `gs_key=7d68674915d5c30327c8a47c8d48574b42953fd4` / `baa27a75141cf4eaec8e388455d56a52243da077` / `3c6a274c2fe83b9f4e84bbf2fecca2aaecd2b8ad`（`ROW[1579/1580/1582]`, `25965–26061 B`, `rtai=True`, `nregs=20`, 完整含 `user(reg0_0..4_3)`, `0 RTV`, `D16_UNORM (dsv_fmt=250)`, `strip=0`, `layout_type=0`）。
  - 彻底排除了“传入 `regs=[]` 空输出变体”的假说；已在 [d3d12_gs_discard_link.cpp](tools/probes/d3d12_gs_discard_link.cpp) 新增并编译精确格式 `b7` 用例。
- **`TD-04` 工具链漂移清理完成**：
  - [gptk-x86](tools/gptk-x86/gptk-x86) 将 `AIRCONV_VERSION` 更新为 `133`（`/usr/bin/python3 tools/gptk-x86/gptk-x86 doctor --json` 实测输出 `"airconv_version": 133`）。
  - [package-release.sh](tools/package-release.sh) 改为调用 `tools/build-runtime.sh --skip-build --build-dir ... --stage-dir ...` 复用完整 `.postproc` / Mach-O / PE32+ / `"Wine builtin DLL"` / codesign 校验（`sh -n` 通过）。
- **宿主 AMDGPU 间接加速结构驱动阻塞记录（需重启宿主机后执行 `s7_ab1..5` 与 `b7`）**：
  - 连续多次 GPU `Code=2` 超时后，宿主 `AMDRadeonX6000_AMDNavi23GraphicsAccelerator` 空载仍处于 `GPU Activity=72%`、`Total Power=51W`、`orphanedReusableVidMemoryBytes=9.72 GB` 状态，导致全部 D3D12 进程卡死在 `D3D12CreateDevice`（`d3d12_device.cpp:476-496` `null_scene_` 初始化），而 `d3d11_varyings.exe` 在 `3s` 内正常通过。
  - 独立 25 行原生 Metal 探针（零 Wine/Mullion）证实：原生 `blit`/`mesh`/`compute` 与直接 `MTLInstanceAccelerationStructureDescriptor (instanceCount=0)` 均 `<0.2s` 返回 `status=4`，唯独间接 `MTLIndirectInstanceAccelerationStructureDescriptor (maxInstanceCount=0)` 在 `[cb waitUntilCompleted]` 挂死（`TIMEOUT > 8s`）。需重启 macOS 复位驱动后再执行已编译的 `s7_ab1..5` 消融与 `b7` 探针。

### 2026-11-27 工作区规范化整理与迁移前准备
- **统一引擎主源码树 (`engine/mullion`)**：确认原主工作树 `b84266f` 上 10 处未提交改动均为已被 `e333c29`（`v133`）完全覆盖的早期 `v129` 草稿，按规程为旧基线创建不可变备份标签 `archive/pre-stage1-baseline`（`b84266ff`），清理旧脏改动后将 `x86-d3dmetal` 快进合并至 [`e333c29`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion)（`AIRCONV_VERSION=133`），注销并移除 `build/stage1-varying-20261124/source` worktree（`git -C engine/mullion worktree list` 仅剩单一主目录，`git status` 洁净）。
- **迁移工具与脚本并消除硬编码路径**：
  - 将 `cgwin.m`、`send_vk.c`（通用化支持 `--title` / `--pid` 及多游戏默认窗口匹配）、`inspect_dxbc_sigs.py` 迁入 `tools/helpers/`；将 `run_smoldr.py`、`run_fsr2.py`、`run_ghostrunner.py` 迁入 `tools/suites/`，全部改用 `Path(__file__).resolve().parents[2]` 动态解析仓库根目录与 `build/{runtime,runner,suites/*}`。
  - 更新 `tools/gptk-x86/gptk-x86`、`tools/build-app.sh` 与 `apps/GPTK-x86-Patcher/Sources/GPTKx86Patcher/BackendService.swift`，优先探测标准化路径 `build/runtime` 并保留 `build/install-x86` 向后兼容。
- **规整 `build/` 与清理过期产物**：将最新 `dxgi.dll` 同步至运行时并刷新 `runtime-sha256.txt` 后，统一迁移为 `build/runtime/`、`build/runner/`、`build/suites/{smoldr,fsr2,ghostrunner}/` 与 `build/archive/pbz-v133/`；删除 `build/test-cxwine`、`build/test-prefix`、`build/test-logs`、`build/install-x86`、`build/install-baseline` 与 `build/stage1-varying-20261124`（`build/` 逻辑体积由 `27G` 降至 `24G`，根分区可用空间升至 `30Gi`；历史遗留 `build/dxil-mainline-20261123` `1.1G` 因内部子目录属主为 `root:staff` 无法无权限删除，待迁移后手动清理）。
- **固化长期规范与迁前就绪**：在 `AGENTS.md` 新增 `## 工作区目录与分支管理规范` 并同步更新 `## Workspace Layout`；确认隔离运行进程 `RESIDUAL_PROCESSES=NONE`，暂停后续 GS 开发并等待用户手动将根目录迁移至 `/Users/tesget/Documents/GPTK_For_IntelChip`。

### 2026-11-27 第 1 步 D3D11 `!Apple7` Varying 打包修复与第 2 步 `Code=2` / `GeometryVariant` 单轮故障隔离（[`e333c29`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/stage1-varying-20261124/source)，`AIRCONV_VERSION=133`）
- **FSR 2.2.1 帧率口径结论（已在前序对照闭环）**：`v133`（`abfc8c0`）与 `v132`（`f6f0487`）性能完全一致（洁净 HUD `137.5` vs `137.8 FPS`，`.diag` `gpu_union p50=7.085` vs `7.075 ms`），`e760764` 零退化；`122.0 -> 137.5/143.3 FPS` 约 `15-21 FPS` 差额源自 HUD 与 `.diag` 叠加及切档口径，其余 `~1.76 ms` 差额来自 `f6f0487` 禁用非 RT 纹理 DCC（影响 Compute UAV 带宽）。
- **第 1 步完成并提交本地检查点（分支 `fix/d3d11-mac2-varying-packing`，提交 `e333c29`，保持 `AIRCONV_VERSION=133`）**：
  - 抽取 D3D11/D3D12 共享布局模块 [`mullion_varying_layout.hpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/stage1-varying-20261124/source/src/mullion/mullion_varying_layout.hpp) 与 [`mullion_varying_layout.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/stage1-varying-20261124/source/src/mullion/mullion_varying_layout.cpp)（支持 D3D12 语义校验与 D3D11 寄存器链接）。
  - 为 D3D11 普通 VS+PS（`GSPassthrough == ~0u`）在 `!Apple7` 下接入 `!Apple7` varying 向量打包（[`d3d11_pipeline.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/stage1-varying-20261124/source/src/d3d11/d3d11_pipeline.cpp)、[`d3d11_pipeline_cache.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/stage1-varying-20261124/source/src/d3d11/d3d11_pipeline_cache.cpp)、[`d3d11_shader.hpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/stage1-varying-20261124/source/src/d3d11/d3d11_shader.hpp)、[`d3d11_shader.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/stage1-varying-20261124/source/src/d3d11/d3d11_shader.cpp)），变体键与磁盘缓存键均纳入 `varying_layout` 哈希。
  - **L2 实机回归验证**：新增 [`d3d11_varyings.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/stage1-varying-20261124/source/tests/d3d11/d3d11_varyings.cpp) 在默认与 `MTL_DEBUG_LAYER=1` 下均 **5/5 通过**（`many_64`、`renamed_semantic`、`narrow`、`kinds_packed`、`clip_packed`，`passed:0 wrong results`）；[`d3d12_varyings.exe`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/stage1-varying-20261124/runner/tests/d3d12_varyings.exe) `dxbc` 与 `dxil` 均 **11/12 子用例通过**（仅既有 `distances` `mesh_only` 基线失败 `0/80`）；`d3d11_psout.exe` 通过。
  - **Ghostrunner Demo `-dx11` 实测复核（`dx11_v133_packed_warm`）**：在相同过渡阶段此前 4 条 `>32 varyings`（`55/57/65/67`）链接报错已彻底清零（`v32=0`、`CompilerError: NONE`）。
- **第 2 步单轮故障隔离与离线 DXBC/AIR 签名审计（未改动 GS/Mesh 引擎源码）**：
  - **DX12 `Code=2` 孤立定位（`dx12_isolate_probe`，`MULLION_D3D12_ISOLATE=1`）**：逐 Pass 独立提交等待仍稳定触发 `Code=2`（`command buffer 64117`，`in_level_fps p50=9.4 FPS, n=15`），证实为单个确定性编码器挂起而非跨 Pass 竞争。该唯一出错 Render Encoder（与非孤立 `dx12_warm_gpuerr` 第 614 行完全同组）仅包含 2 组 3-Stage `VS+GS+PS` 几何仿真管线：`5918024c...+d1cea162...+f364efa2...` 与 `5f18523f...+5be4b31c...+1bc36127...`；经 [`inspect_dxbc_sigs.py`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/ghostrunner-v133-20261127/inspect_dxbc_sigs.py) 解码其 `SHEX` 均声明 `DCL_STREAM m0`、`DCL_MAX_OUTPUT_VERTEX_COUNT 18` 与 `SV_RenderTargetArrayIndex`（6 面立方体阴影/环境层多顶点展开）。
  - **DX11 冷暖对比结论（`dx11_v133_packed_nocache`）**：禁用缓存（`--no-cache` / `MULLION_SHADER_CACHE=0`）仍在过渡帧 `frame 2616`（cmdbuf `2623`）复现 `Code=2 -> Code=4`，且与暖缓存 `dx11_v133_packed_warm`（`frame 2100`）、`dx11_gameplay_hud`（`frame 4182`）同样落于含 4 个 `(1 geometry)` 绘制（`64x64` x3 + `32x32` x1）的 47-Pass `Render: 35+2` 帧，排除了冷暖着色器缓存差异；早先 `dx11_cold` 未超时系交互等待 68s 后直接跨入 `Render: 65+6` 避开了该过渡帧窗口。
  - **`GeometryVariant user(reg0_0/reg2_0)` 离线审计（[`dumped_shaders/`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/ghostrunner-v133-20261127/dumped_shaders) 418 个 `.dxbc`）**：核对 `1f3d6dbc`（`maxvertexcount=3`）与 `c0ba2dbd`（`maxvertexcount=18`）的 `OSG5`/`SHEX` 及原生 `airconv` 反汇编 `!air.mesh` 元数据，确认 GS 明确输出 `user(reg0_0..0_3)` / `user(reg0_0..4_3)`，且 `GeometryFunction` 不依赖 PS/RTV 状态；同组 `bf5c577c+1f3d6dbc` 搭配无 `discard` 的 PS（`c5f3efa8`、`f63f1f75`）或无 `user(reg)` 的 PS（`8e478d16`、`7cacbeaa`）均正常链接，唯独 7 个同时含 `discard` + `user(reg)` 的 PS（其中 `c0ba2dbd` 组均为点光源深度图 PSO）在 `AMDRadeonX6000MTLDriver` 网格管线链接阶段丢失第一个 `user(reg)`，指向驱动 `MTLMeshRenderPipelineDescriptor` 链接器对特定 `discard`+`user(reg)` 网格输出裁剪缺陷而非 DXBC 签名缺失或 `airconv` 漏生成。
- **收口与建议下一步**：隔离进程 `RESIDUAL_PROCESSES=NONE`、`.diag` 清零、`AIRCONV_VERSION=133`、`git status` 洁净（`e333c29`），根分区剩余 `32Gi`。已设计 2 项最小 L2 复现用例提案（`d3d12_gs_cubemap_timeout` 与 `d3d12_gs_discard_link`），待用户确认后再开展对应修复。

### 2026-11-27 Ghostrunner Demo（AppID `1249200`）DX12 与 DX11 双接口关卡内 3D 实测（洁净 `abfc8c0` / `v133`，不改引擎源码）
- **隔离运行配置**：在 [`build/ghostrunner-v133-20261127/`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/ghostrunner-v133-20261127/run_ghostrunner.py) 从 `Steam-Stage3` 克隆独立瓶并挂载洁净 `abfc8c0`（`build/stage3-pbz-20261124/cxroot`），只读引用 `/Volumes/GM7 1TB/SteamLibrary/steamapps/common/Ghostrunner Demo`，窗口化 `1920x1080`、关闭 VSync / RayTracing / DLSS（`r.RayTracing=0`, `r.NGX.DLSS.Enable=0`），通过 [`send_vk.exe`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/ghostrunner-v133-20261127/send_vk.c) 自动跳过片头并由主界面 `[Play]` 进入真实 3D 关卡。正式 `Steam` 瓶、`Steam-Stage3`、`/Applications/CrossOver.app` 与游戏安装目录均未触碰。
- **DX12（`-dx12`）实机表现（[`summary_ghostrunner.json`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/ghostrunner-v133-20261127/summary_ghostrunner.json)）**:
  - **Title/Menu 阶段**：`dx12_warm_default` / `dx12_warm_gpuerr` 启动日志确认为 `HUD[D3DMetal-x86 | D3D12 FL_12_1 | Metal 3]`；[`dx12_warm_default_menu.png`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/ghostrunner-v133-20261127/shots/dx12_warm_default_menu.png)（`2048x1152`）画面完整清晰，静态菜单 `dx12.warm_hud` 达 `p50=116.6 FPS`，`.diag` `gpu_union p50=1.66 ms`、`execute p50=0.38 ms`，零 `vary32`、零 `XPC`。
  - **真实 3D 关卡阶段（`dx12_warm_default` `--no-gpu-errors` vs `dx12_warm_gpuerr` `--gpu-errors`）**：按 `Enter` 载入关卡后 VRAM 跃升至 `2368–2767 MB`、`Res: Batched(363R–572R / 44H–62H)`、累计 `419` / `420` 条 PSO；淡入初段出现短暂 `p50=31.5 FPS`（`n=9`）/ `29.55 FPS`（`n=12`，`dx12_warm_default_gameplay_early.png` 抓到关卡淡入黑屏 + 右下 `DEMO 0.29104.21`），随后**两组均在关卡内确定性触发 `MTLCommandBufferErrorDomain Code=2 (Caused GPU Timeout Error)`**（`command buffer 21924` / `20383`，触发前 6 组三阶段 `GeometryVariant` `VS+GS+PS` 管线 `bf5c577c...`/`139d8204...`/`e359ee22...` 报 `Link failed: fragment input user(reg0_0/reg2_0) was not found in vertex shader outputs`）。
- **DX11（`-dx11`）实机表现**:
  - `lsof` 验证加载隔离 Mullion `d3d11.dll`、`dxgi.dll`、`winemetal.dll` 与 `winemetal.so`；[`cgwin`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/ghostrunner-v133-20261127/cgwin.m) 探测到 `Ghostrunner-Win64-Shipping.exe` 窗口（`2048x1152`），但受 macOS 屏幕录制 TCC 约束 `screencapture -l <wid> -x` 返回 `rc=1`（`could not create image from window`），未绕过 TCC。
  - **主菜单阶段**：稳定运行于 `Render: 33+2..35+2 Clear: 9+4..9+5`、`p50=165.0 FPS (6.06 ms)`（菜单阶段 `dx11.warm_diag` `fps_from_since_p50=123.61`、`gpu_union p50=0.87 ms`、`execute p50=5.00 ms`），**稳定出现 4 条 `>32 varyings` PSO 链接失败**（`55, 57, 65, 67 > 32`；源码核对确认 [`d3d11_pipeline.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/stage1-varying-20261124/source/src/d3d11/d3d11_pipeline.cpp) 缺少 Stage 1B 的 `!Apple7` varying 打包）。
  - **真实 3D 关卡阶段（`dx11_gameplay_hud` 与 `dx11_gameplay_diag`）**：首次 `dx11_cold` 末尾曾进入 `Render: 64+6..69+9 Clear: 1+19`（`83.6–90.8 FPS`，0 超时）；但随后的 `dx11_gameplay_hud`（`frame 4182`，cmdbuf `4189`）与 `dx11_gameplay_diag`（`frame 5077`，cmdbuf `5084`，`targets_unique=60`）**均在进入 3D 关卡（`Render: 64+6..77+9`）前的过渡帧稳定复现 `Caused GPU Timeout Error`**（出错命令缓冲区中均含 4 个 `64x64` / `32x32` `(1 geometry, 0 tessellation)` 编码器），随后队列被驱动标记为 `Code=4 Ignored (SubmissionsIgnored)` 跌至 `2.0 FPS`（`~500 ms`）。
- **收口与磁盘状态**：已清理全部 `.diag` 文件，验证 `RESIDUAL_PROCESSES=NONE`，引擎 `abfc8c0` 工作区洁净，根分区剩余 `29Gi`。暂停引擎修改，等待用户批准针对性通用修复方案。

### 2026-11-27 第 1 步卫生清理、FSR2 帧率差异归因与 Ghostrunner Demo 下载前探测
- **临时大文件清理**：删除 `smoldr/repo/target`（`255M`）、`FidelityFX-FSR2-v2.2.1-prebuilt-sample.zip`（`916M`）、`fsr2-v133-20261126/runs/**/*.diag`（`~421M`）、`fps_gap_runs`（`162M`）及 `smoke*`/`sponza_diag` 临时目录，共释放约 `1.75 GiB`；保留 `smoldr.exe`、运行脚本、`shots/` 截帧、`summary*.json` 与洁净 `abfc8c0` 运行时，根分区可用空间恢复至 **`39Gi`**。
- **FSR 2.2.1 `AbandonedWarehouse` Performance (2.0x) 帧率差异可控对照（[`check_fps_gap.py`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/fsr2-v133-20261126/check_fps_gap.py) / [`fps_gap_check.json`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/fsr2-v133-20261126/fps_gap_check.json)）**:
  - `v133`（`abfc8c0`）洁净 HUD（无 `.diag`、无 `send_vk`）：`p50=137.5 FPS`（`mean=134.56`）；按 `F11+F12` 隐藏 ImGui 面板后：`p50=138.05 FPS`（仅差 `0.55 FPS`，UI 面板非主因）；关闭 HUD 的纯 `.diag`：`143.27 FPS`，`gpu_union p50=7.085 ms`（主要 FSR2 Compute Pass `ce65611b...` `p50=5.204 ms`），证明昨日 `122.0 FPS / 7.61 ms` 相对 `137.5-143.3 FPS / 7.085 ms` 约 `15-21 FPS` 差额来自 HUD 与 `.diag` 同时开启及切档后测量口径叠加。
  - **直接 A/B 对照已建 `v132`（`f6f0487`）二进制**：在同一主机下测得洁净 HUD `p50=137.8 FPS`（`mean=137.10`）、纯 `.diag` `gpu_union p50=7.0748 ms`（`140.86 FPS`），与 `v133`（`abfc8c0`）完全持平，**证实 `e760764`（`NO_HELPER_QUERY` + 窄向量去折叠）零性能退化**；而相对 Stage 2B（`213ff53` `5.320 ms` / `50b3b65` `5.16 ms`）剩余约 `1.76 ms` GPU 差额发生在 `f6f0487` 引入非 RT 纹理去 `WMTTextureUsageRenderTarget`（禁用 RDNA2 非 RT 纹理 DCC，影响 FSR2 Compute UAV 纹理带宽）的窗口内（按“不改源码”原则暂仅记录定性，未重编 `50b3b65` 对照）。
- **Ghostrunner Demo（AppID `1249200`）下载探测**：只读核查正式 Steam 瓶 `C:`、`D:`（`/Volumes/GM7 1TB/SteamLibrary`）与 `F:`（`/Volumes/Windows/Program Files (x86)/Steam`），均尚未出现 `appmanifest_1249200.acf` 或游戏安装/下载目录；按指令暂停汇报，等待下载完成后进入隔离前缀下的 DX12 + DX11 双接口测试。

### 2026-11-26 方向重置、3DMark 排除及 Smoldr / FSR 2.2.1 多载体基线验证（洁净 `abfc8c0` / `v133`）
- **方向重置与止损约束**:
  - 冻结《影之刃零》（PBZ）路线与重型私有 `MTLBinaryArchive` SQLite/LRU 分叉方案，保持 [`build/stage1-varying-20261124/source`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/stage1-varying-20261124/source) 处于洁净 `abfc8c0`（`AIRCONV_VERSION=133`），恢复“多接口、多载体、分钟级快反馈”主线。
  - **3DMark Demo（标记为无法测试）**：CrossOver 实测启动器界面无法正常渲染（即便附加 `--use-gl=osmesa` 也仅能显示顶部 Logo 与灰色静态背景，菜单卡片与交互入口无法正常呈现），已直接标记为不可测并跳过，不再列为候选验证载体。
- **任务 1：AMD Smoldr（[`GPUOpen-Tools/smoldr`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/smoldr-20261126/repo)，提交 `0c2c8bf`）**:
  - 在 macOS 上通过 Rust `x86_64-pc-windows-gnullvm` + 本地 LLVM-MinGW 交叉编译为 `x86_64` PE32+ [`smoldr.exe`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/smoldr-20261126/bin/smoldr.exe)，并在同目录配齐 `dxil.dll`、`dxcompiler.dll`、`d3dcompiler_47.dll` 与 `libunwind.dll`。
  - 隔离脚本 [`run_smoldr_suite.py`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/smoldr-20261126/run_smoldr_suite.py) 结果（[`summary.json`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/smoldr-20261126/summary.json)，排除 `examples/rt/` 下 4 个光追脚本）：
    - 非光追官方脚本原样通过 **7/8**（`16BitTypes`、`AddTwo`、`AddTwoBindless`、`CompileDefine`、`EpsilonCompare`、`ExecuteIndirect`、`RootConst` 均 `rc=0` 且零 D3D12 报错）；`--window --repeat 10`（`AddTwo` 与 `ExecuteIndirect`）及 4/4 `MTL_DEBUG_LAYER=1` 验证均 `rc=0` 零 Metal 校验错误。
    - 唯一失败项 `RootConstArray.sm` 经 `--ignore-expect` + `DUMP outbuf float` 实测回读 32 个浮点数全部为精确交替序列 `1.5, 5.5, 1.5, 5.5...`（输入 `inbuf` 递增 `0, 1, 2...` 对应 `a[idx%2].y`），证实为**上游脚本第 54-57 行 `EXPECT` 错写为全 `1.5` 的测试自身缺陷**，并非 Mullion 或 `airconv` 问题；GPU 真实计算正确率 **8/8**。
- **任务 2：FidelityFX FSR 2.2.1 多场景多档位扩展基线（`abfc8c0` / `v133`，[`run_fsr2_v133.py`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/fsr2-v133-20261126/run_fsr2_v133.py)）**:
  - 全程于隔离目录 [`build/fsr2-v133-20261126/`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/fsr2-v133-20261126) 通过 `VK_F1`/`VK_F3`/`VK_F5` 实机切换并由 `.diag` `target` 与画面面板双确认内部分辨率；全部 5 组配置 `D3D12_ERRORS=NONE`、`IOReg recoveryCount=0..0`（[`summary_v133.json`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/fsr2-v133-20261126/summary_v133.json)）：
    - `AbandonedWarehouse`（`activeScene: 0`，`1920x1041`，`Res: Batched(149R/0H)`，`2 CmdBuf / 27 R+C`）：
      - `Performance (2.0x)`（`960x520`）：HUD `p50=122.0 FPS (8.20 ms)`，`mean=114.17 FPS`；`.diag` `gpu_union p50=7.61 ms`、`execute p50=1.59 ms`、`EncCreate R+C p50=0.71 ms`。
      - `Quality (1.5x)`（`1280x694`）：HUD `p50=91.9 FPS (10.88 ms)`，`mean=88.29 FPS`；`.diag` `gpu_union p50=10.49 ms`、`execute p50=1.67 ms`、`EncCreate R+C p50=0.76 ms`。
      - `Native (1.0x)`（`1920x1041`）：HUD `p50=57.6 FPS (17.37 ms)`，`mean=53.60 FPS`；`.diag` `gpu_union p50=13.48 ms`、`execute p50=1.87 ms`、`EncCreate R+C p50=0.85 ms`。
    - `Sponza-New`（`activeScene: 1`，`1920x1041`，`Res: Batched(173R/0H)`，`2 CmdBuf / 30 R+C`）：
      - `Quality (1.5x)`（`1280x694`）：HUD `p50=40.7 FPS (24.56 ms)`，`mean=40.75 FPS`；`.diag` `gpu_union p50=25.51 ms`、`execute p50=1.65 ms`、`EncCreate R+C p50=0.80 ms`。
      - `Native (1.0x)`（`1920x1041`）：HUD `p50=33.2 FPS (30.15 ms)`，`mean=30.67 FPS`；`.diag` `gpu_union p50=29.78 ms`、`execute p50=1.58 ms`、`EncCreate R+C p50=0.75 ms`。
    - 画面验收（[`shots/`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/fsr2-v133-20261126/shots)）：`AbandonedWarehouse` Quality/Native 与 `Sponza-New` Quality/Native 共 4 张交换链截帧均清晰锐利，PBR 材质、阴影、透明植被/粒子、FSR2 时域重建及 UI 文字均零损坏；`v133` 全套底座补丁零退化。

### 2026-11-25 阶段 3 全程预编译与主菜单 3D 实机验收（洁净 `f6f0487` / `v132`）
- **隔离边界与运行配置**:
  - 全程仅运行于 [`build/stage3-pbz-20261124/`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/stage3-pbz-20261124/)（`bottles/Steam-Stage3` + `cache-v132` + [`run_stage3_full.py`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/stage3-pbz-20261124/run_stage3_full.py)），零引擎代码修改（worktree 保持 `f6f0487` 洁净，`AIRCONV_VERSION=132`），零触碰 `/Applications/CrossOver.app` 与正式 `Steam` 瓶（`cxbottle.conf` SHA-256 保持 `8e09062e97511a625e612edde5a95c4b5fe55a73aef1acadfa4e678e9fd6770c`）。
  - 隔离瓶 `GameUserSettings.ini` 为窗口模式 `1887x1041`（`FullscreenMode=2`）、`bUseVSync=True`、`FrameRateLimit_InMenu=144.0`、`FrameRateLimit_WhenBackgrounded=30.0`。
- **分段持久化跨过 100% 预编译**:
  - `08b-precache-seg1`（`1214.05s`）：复用 `242` shards 推进至 `20,994` PSO（`3,086` 图形 + `17,908` 计算），DB 增至 `795.9 MiB` / `387` shards（`RESIDUAL_PROCESSES=NONE`）。
  - `08c-precache-seg2`（`1140.09s`）：在 `~946s` 完成 `76,594` 加载期 PSO，于 `1066–1077s` 跨过 100% 脱离 `Batched(146R/26H)` 进入主菜单状态（最终达 `78,254` PSO：`46,777` 图形 + `31,477` 计算，`VRAM=2579 MB`，`Res: Batched(377R/29H)`）。
  - 全部 8 轮验收后最终持久化缓存状态：`shaders_310.v132.db` **`2,045,976,576 B`（`1,951.2 MiB`）**、`cache_132` 共 `141,681` 行（`25,258` 个 1B 归档标记）、`824` 个 `pipelines_310_v132_*.metallib` 分片。
- **全量 PSO 与崩溃日志对照（对比旧版 v128 `76,541` 基线）**:
  - 单轮最高编译（`08c`）：`78,254` PSO（`46,777` 图形 + `31,477` 计算）；跨 `08b`–`13` 全部 8 轮按哈希去重共 `54,537` 个唯一管线（`24,636` 图形 + `29,901` 计算）。
  - **`32-varying` 失败**：全程 **`0`**（旧版 v128 为 `118`）。
  - **GS `user(reg0_0)` 失败**：每轮固定 `12` 条，全属同组 `ff4b4120ddb2c652... + 435212b33bf3c02b...`（旧版 v128 为同组 `10` 条）。
  - **Compute `XPC_ERROR_CONNECTION_INTERRUPTED`**：每轮 `4–10` 条、跨 8 轮合计 `18` 个唯一 Hash（Graphics/Mesh XPC 为 **`0`**）：其中 **`4` 个 8/8 确定性必现**（`0ad5e99958ce`、`5c92ec848e38`、`89e54677bc24`、`9522acb615b2`，全部与旧版 v128 前 4 项一致），其余 `14` 个仅在 `1–6/8` 轮出现属并发抖动；`09-mainmenu-clean` 全程仅报这 `4` 个固定 Hash。
  - **DiagnosticReports**：自 `2026-11-24 22:37` 起 `~/Library/Logs/DiagnosticReports` 与 `/Library/Logs/DiagnosticReports` **新增 `0` 份 `MTLCompilerService*.ips` 崩溃报告**（仅有 4 份 `root:_analyticsusers` 属主的 `.cpu_resource.diag`/`.diag` 采样文件）。
- **主菜单实机画面（`R10G10B10A2_UNORM` 解码）与 3D 黑屏定位**:
  - [`10-mainmenu-shots`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/stage3-pbz-20261124/10-mainmenu-shots/shots/PBZ_swap_1424_1_00000000000000012200.png)（帧 `12200–12203`，警告叠加期）：全篇中文《光敏性癫痫警告》及保存提示文字锐利完整、零错字/零块状损坏。
  - [`12-mainmenu-shots`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/stage3-pbz-20261124/12-mainmenu-shots/shots/PBZ_swap_1428_1_00000000000000013600.png)（帧 `13600–13603`，后警告主菜单）：左上《影之刃零》Logo、左下《继续游戏 / 新游戏 / 载入游戏 / 设置 / 退出游戏》及右下版权标识全部清晰锐利；**但主菜单 UI 背后的 3D 场景背景呈纯黑（`mean=3.42, unique=1100`）**。
  - 输入权限与稳定性边界：只读核查 `System Events` 返回 `-1743`、`CGPreflightPostEventAccess()` 为 `False`，按绝不绕过 macOS TCC 权限红线未注入外部键鼠输入进入关卡；另 `11-title-menu-check` 在 `320.7s`（`124R/26H` 切屏瞬间）发生 1 次偶发退出并生成 `PBZCrashes/reports/a9f185c3-aede-45fb-b186-29798f729cda.dmp`（D3D12 日志无报错，其余 4 轮热启动 `09`/`09b`/`10`/`12`/`13` 均正常通过该切换点）。
- **主菜单真实 3D 负载性能拆解（[`summary_stage3.json`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/stage3-pbz-20261124/summary_stage3.json)）**:
  - **洁净稳态 HUD（`09b-mainmenu-clean`，无 `.diag` 探针）**：主菜单总窗口（`n=70`）`FPS p50=35.7` / `p95=38.2`（`frame_ms p50=27.99 ms` / `p95=36.36 ms`）；后警告阶段（`496R/26-27H`, `n=42`）**`FPS p50=36.15`（`frame_ms p50=27.64 ms` / `p95=31.62 ms`）**，`VRAM=2060/12272 MB`（`IOReg inUseVidMemoryBytes` 峰值 `3087 MB`，`Device Utilization 29–52%`，`recoveryCount=0..0`）。
  - **`.diag` 深度拆解（`13-mainmenu-profile-diag`，剥离加载页后稳态 `2,334` 帧）**：尽管输出视觉背景全黑，GPU 实际每帧仍在内部 `900x496` G-Buffer MRT + Depth32F_S8、`1024x1024`/`1796x992` 超分与 `1887x1041` 输出管线上提交 **`50.7` CmdBuf**、**`88.6` Render/Compute 编码器（`R=23.2, C=65.4`）** + `56.3` Blit、`Res: Batched(497R/27H)`；`GPU union p50=24.46 ms`（`p95=27.96 ms`，`gpu_sum p50=36.53 ms`），CPU `execute p50=29.95 ms`、`pass_enc p50=11.32 ms`（含 `.diag` 采样桥调用 `sampleTimestamps mean=26.16 ms`），**批量驻留 + 编码器创建 `EncCreate R+C p50=8.50 ms`（`p95=11.74 ms`，均值 `95.3` 次/帧）**；IOReg 峰值 `inUseVidMemoryBytes=3480 MB`、`recoveryCount=0..0`、近 90 分钟系统日志 `VCN0EncLLQ`/`GPURestart` 事件 `0` 次。

### 2026-11-24 阶段 3 前置缺陷清障：统一构建脚本、通用字体图集修复与 GS 限时 1 轮排查
- **优先 0（统一构建部署脚本与校验防呆）**:
  - 新增 [`tools/build-runtime.sh`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/tools/build-runtime.sh) 并加固 [`tools/package-release.sh`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/tools/package-release.sh)：统一编译 `winemetal.so` 与全部 8 个 PE DLL 及 8 个 `.postproc` Wine 内建目标，强制校验 Mach-O `x86_64`、ad-hoc 签名与全部 8 个 `"Wine builtin DLL"` 标记后同步 runner 并部署至隔离 CrossOver overlay（绝不触碰 `/Applications/CrossOver.app` 与正式 `Steam` 瓶）。
- **优先 1（通用字体图集错乱/裁切修复）**:
  - **根因定位**：原生 Metal 探针与 PBZ 实时 A/B 实测（`05c-ab-residency`：`id=11` `2048x2048 A8Unorm` `sa_sz=4210688 usage=0x5 reg=1`、`Res: Batched(385R/26H)` 仍裁切 `巴器 9%`；`05c-ab-nort`：`sa_sz=4194304 usage=0x1 reg=0`、`Res: Batched(146R/26H)` 完整清晰 `正在编译着色器 5%`）证明：为 `ResolveSubresource` 投机添加的 `WMTTextureUsageRenderTarget` 在 `AMDRadeonX6000MTLDriver` 上会给非 RT `2048x2048 A8Unorm` 分配 16 KB RDNA2 DCC 元数据尾部并导致 Placed 1-BPP 纹理采样出现 64 行零值带损坏。
  - **通用代码修复**（引擎 worktree [`build/stage1-varying-20261124/source`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/stage1-varying-20261124/source) 基于 `50b3b65`，无任何游戏/哈希特判）：
    - [`d3d12_texture.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/stage1-varying-20261124/source/src/d3d12/d3d12_texture.cpp#L198-L420)：将非 RT 纹理的投机性 `WMTTextureUsageRenderTarget` 门控在 `WMTGPUFamilyApple7`，并让 `needs_placed_residency` 按实际 `texture_info.usage & (WMTTextureUsageRenderTarget | WMTTextureUsageShaderWrite)` 判定。
    - [`d3d12_command_allocator.hpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/stage1-varying-20261124/source/src/d3d12/d3d12_command_allocator.hpp#L272)、[`d3d12_command_allocator.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/stage1-varying-20261124/source/src/d3d12/d3d12_command_allocator.cpp#L280) 与 [`d3d12_command_list.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/stage1-varying-20261124/source/src/d3d12/d3d12_command_list.cpp#L4734-L4828)：在 `ResolveSubresourceRegion` 中为不含 `WMTTextureUsageRenderTarget` 的目标纹理补充 `needs_temp` 临时 RT Resolve + `PreBlit()` + `CopyTexels()` 回写路径，并在分配器 `Retire()`/`Reset()` 间保留临时目标生命周期。
    - [`tests/d3d12/d3d12_font_atlas.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/stage1-varying-20261124/source/tests/d3d12/d3d12_font_atlas.cpp) 与 [`tests/d3d12/meson.build`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/stage1-varying-20261124/source/tests/d3d12/meson.build)：新增通用合成 D3D12 用例（BC3 堆复用、`2048x2048 A8/R8` 256B 对齐子矩形上传、对 `FLAG_NONE` 目标执行 `ResolveSubresource`/`ResolveSubresourceRegion`），默认与 `MTL_DEBUG_LAYER=1` 均 `EXIT=0`（`AllocationInfo 2048x2048 A8_UNORM: size=4194304 align=65536 (UMA=0)`, `passed: 0 wrong results`）。
  - **PBZ 洁净实测（`06-font-verified`，零诊断环境变量）**：`--mode shots-only --dump-frames 3000:2 --timeout 210`，118.6s 正常完成，`pso_ok=7789`, `v32=0`, `reg0=12`, `xpc=4`，HUD `60.2 FPS (16.61 ms)`, `VRAM: 1489/12272 MB (Non-UMA)`, `PSO: 641H/761M`, `Res: Batched(146R/26H)`；截帧 `PBZ_swap_1416_1_00000000000000003000.png` 与 `3001.png` 中文 `正在编译着色器  10%` 笔画完整清晰；`RESIDUAL_PROCESSES=NONE`。
- **优先 2（限时 1 轮 GS `user(reg0_0)` 排查与止损）**:
  - 基线 `d3d12_geometry.exe dxil` `EXIT=0`（`passed: 0 wrong results`）。
  - 在 `07a-gs-diag` 捕获全部 12 条 `[GS-MESH-PSO-FAIL]`（完成后立即回滚临时日志并重编部署纯净 v132 运行时，保持 `AIRCONV_VERSION=132`）：均属 `ff4b4120 + 435212b3` 在 `rs=64` 根签名组，实时参数为 `obj=vsgs_main(8) mesh=gs_main(7) frag=ps_main*(2,inputs=0) payload=16256 samples=1 raster=1 a2c=0 logic=0(0) depth=0 stencil=0 archives=0 opts=0 fmts=[115:f/e,115:e,0:f,...]`，报 `Link failed: fragment input user(reg0_0) was not found in vertex shader outputs`。
  - 对照发现 `cache-v132/shaders_310.v132.db` 中全部 7 组 `gs_main` 均声明 `user(reg0_0)`，且独立原生 Metal 探针将 `(1602, 1603)` (`rs=64`) 及全部 7 组 `gs_main` 与缓存的 12 个失败 PS（按完整 `winemetal` 描述子与 242 份 archive lookup-fallback 序列）链接全部通过（`0` 失败）；而无根签名 `airconv` CLI 编译则触发 AMD SC `Not enough gprs`。严格按限时 1 轮止损规则未做猜测性 GS 修改。
- **全量核心回归与双应用零退化烟测（最终洁净运行时）**:
  - 核心 D3D12 `dxil` 17/17 通过（`EXIT=0`）：`d3d12_font_atlas`、`d3d12_resolve`（`56 resolves`）、`d3d12_placed_rt_rmw` 三项在默认与 `MTL_DEBUG_LAYER=1` 下均通过，其余 `d3d12_placed_heap_released`、`d3d12_alias_enhanced`、`d3d12_copies`、`d3d12_copy_formats`、`d3d12_copy_runs`、`d3d12_clear_folds`、`d3d12_pass_overlap`、`d3d12_sampling`（`25 cases`）、`d3d12_view_formats`、`d3d12_half`、`d3d12_geometry` 均通过。`d3d12_varyings dxil` 11/12 子项通过（含 `kinds`、`narrow`、`pair`、`packed`、`field-fit`、`component-fit`、`clip-packed`、`centroid-packed`、`centroid-sample-mask`、`bad-semantic`、`many expect-metal-budget-rejection`；既有 `distances` 用例失败 `80 wrong pixels`，与本修复无关）。
  - `d3d12_format_msaa.exe dxil` 在 `DXGI_FORMAT_R8G8B8A8_UNORM_SRGB samples 2 quality 0xfffffffe path 0` 失败 1 项（Metal 验证层零报错）：独立原生 Metal 探针证实 RX 6750 GRE 对 `RGBA8Unorm_sRGB` 的 `StoreAndMultisampleResolve` 在 sRGB 编码域求均值（`128` 而非线性域 `188`），与本次改动无关，已在 `AGENTS.md` #19 登记。
  - MiniEngine Sponza 4s 烟测（`07-font-fix-smoke`）：`MINI_CHILD_EXIT 0`、`61.5..67.0 FPS`、`Res: Batched(222R/0H)`、`D3D12` 零报错；FSR 2.2.1 `AbandonedWarehouse` 烟测（`stage2b-font-fix-smoke`）：`EXIT=0`、`Res: Batched(149R/0H)`、`D3D12` 零报错（随后已恢复 `FSR2_Sample.json` 为 `activeScene: 1`）。`RESIDUAL_PROCESSES=NONE`，正式 Steam 瓶 `cxbottle.conf` SHA-256 为 `8e09062e97511a625e612edde5a95c4b5fe55a73aef1acadfa4e678e9fd6770c`。

### 2026-11-24 阶段 2 收口与方案 B：逐编码器批量驻留默认化、Placed 可写资源显式驻留与 L3 正式验收
- **Option 1（逐编码器批量驻留默认落地，引擎 `213ff53` / 根仓库 `436bab3`）**:
  - `src/winemetal/unix/winemetal_unix.c` 中 `apply_fallback_residency` 默认逐 Render/Compute/AccelStruct 编码器发射去重批量 `useHeaps:` / `useResources:`（`MULLION_RESIDENCY_PER_ENCODER=0` 仅保留作调试开关）。
  - 原生探针 [`tools/probes/metal_residency_load_probe.m`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/tools/probes/metal_residency_load_probe.m) 在 RX 6750 GRE 实测确认：`F6A`/`F6B`（仅首编码器注册）在 `MTLLoadActionLoad` + 无绑定 RT 链触发 ~13% 像素陈旧块损坏，`F6C`（逐编码器）`0 / 1,048,576` 通过；`F7A`（Placed `MTLHeap` `RT|ShaderRead` 仅走 `useHeaps:`）失败，而 `F7B`（显式追加 `useResources:`）`0 / 1,048,576` 通过。
- **阶段 2B L3 正式验收（`FSR2_Sample_DX12.exe` / `AbandonedWarehouse`，引擎 `213ff53`）**:
  - **分辨率与档位**：`presentationMode: 1`（无边框）在应用内部 `FSR2_Sample_DX12.exe+0x22ad4` 空指针崩溃（`rc=5`），回退 `presentationMode: 0`（实际交换链输出 `1920x1043`）；内部 HDR/Depth 为 `960x521`（FSR 2.0 `Performance (2x)` 默认档位）。
  - **多视角实机画面**：[`01-visual-multiview`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/stage2-l3-fsr2-20261124/runs/stage2b-final/01-visual-multiview) 采集 3 视角 JPG 与 frame #120 swapchain PNG，PBR、阴影、透明体与 FSR2 时域重建清晰无花屏，`D3D12_ERRORS=NONE`。
  - **1200 帧稳态基准（[`summary_l3.json`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/stage2-l3-fsr2-20261124/runs/stage2b-final/summary_l3.json)）**：`02-clean-default` HUD `29` 个稳态窗口 FPS `mean=187.37` / `p50=192.50` / `p95=198.42`（`frame_ms p50=5.20 ms` / `p95=6.99 ms`，`PSO: 1228H..2337H/0M`，`Res: Batched(149R/0H)`）；`03-profile-default` `.diag` `1347` 帧稳态 Wall `p50=5.878 ms`（`170.12 FPS`）、`gpu_union p50=5.320 ms`（应用 DX12 时间戳 `Total GPU Time p50=5.181 ms`）、CPU `execute p50=1.330 ms`、`pass_enc p50=1.111 ms`、`EncCreate R+C p50=0.486 ms`（`C=2`, `E=27`）、IOReg `DevUtil p50=99%` / `recoveryCount=0..0`，`VCN0EncLLQ`/`GPURestart` 事件 `0` 次，`RESIDUAL_PROCESSES=NONE`。
  - **MiniEngine Sponza 复测（`05-post-perenc-default`，`1920x1080`）**：`MINI_CHILD_EXIT 0`、`D3D12_ERRORS=NONE`、`46` 个稳态 HUD 窗口 FPS `mean=119.75` / `p50=126.75` / `p95=128.30`（`frame_ms p50=7.88 ms`，`gpu_ms p50=0.73 ms`，`Res: Batched(222R/0H)`）。
- **方案 B：Placed 可写纹理与 Placed UAV Buffer 显式驻留补强（进入阶段 3 前置）**:
  - 代码修复：[`d3d12_texture.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/stage1-varying-20261124/source/src/d3d12/d3d12_texture.cpp#L402-L435) 对 `!WMTGPUFamilyApple7` 下带 `ALLOW_RENDER_TARGET | ALLOW_DEPTH_STENCIL | ALLOW_UNORDERED_ACCESS` 的 Placed 纹理启用 `RegisterResidency`（纯只读 Placed 纹理保持仅走 `useHeaps:`）；[`d3d12_buffer.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/stage1-varying-20261124/source/src/d3d12/d3d12_buffer.cpp#L121-L148) 同步对 `!WMTGPUFamilyApple7` 下带 `ALLOW_UNORDERED_ACCESS` 的 Placed Buffer 启用显式 `RegisterResidency`；两者均通过 `residency_registered_` 保证与析构 `EndAfterWorkInFlight` 的严格 1:1 配对解注册。
  - 新增 D3D12 回归用例 [`tests/d3d12/d3d12_placed_rt_rmw.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/stage1-varying-20261124/source/tests/d3d12/d3d12_placed_rt_rmw.cpp)（1024x1024 Placed RT 跨编码器 `LoadActionLoad` 读改写 + Placed DS 深度测试 + Placed RO Texture + Placed UAV Texture/Buffer + 32 轮在途释放 churn）：默认环境与 `MTL_DEBUG_LAYER=1` 均退出 `0`（`passed:0 wrong results`）。
  - 零退化回归：`d3d12_placed_heap_released`（`0 wrong results`）、`d3d12_alias_enhanced`（`0 wrong results`）、`d3d12_varyings dxil packed`（`1 case`）、`d3d12_half dxil`（`0 mismatches`）均通过（`d3d12_alias_chain` 因非 Apple9 缺少 TiledResources 以 `77` 跳过）；MiniEngine `4s` 烟测（`EXIT 0`, 峰值 `122.8 FPS`, `Res: Batched(222R/0H)`）与 FSR 2.2.1 `60` 帧烟测（`194.0 FPS / 5.16 ms`, `Res: Batched(149R/0H)`）均 `D3D12_ERRORS=NONE` 且 `RESIDUAL_PROCESSES=NONE`。

### 2026-11-24 阶段 1C：XPC 白盒定性与半精度 AIR 内建命名修复
- **状态**: 已完成（出口 A：严格 1 轮完成 `.ips` 堆栈定位、原生 Metal AIR 白盒对照、3 个标准 DXC HLSL 最小复现、通用修复、`AIRCONV_VERSION` 升级至 `132` 与 RX 6750 GRE 实机验收）
- **根因定位**:
  - `~/Library/Logs/DiagnosticReports/MTLCompilerService*.ips`（37 份，2026-11-22）中 35/37 份为 `EXC_CRASH / SIGABRT`，崩溃于 `AMDRadeonX6000Shared!AMDMTLRelocInfo::getSymbolIndex(std::__1::basic_string<...>) const` <- `buildAMDMTLRelocInfo` <- `AMDMTLSerializeCompilerOutput::Serialize`（另有 1 份为 `AIRMeshEmulationLowerQualifiedFunctionsPass::run`，1 份为 `PostTessType::PostTessType`）。
  - 使用 `/usr/bin/xcrun -sdk macosx metal -std=metal3.1 -O2 -S -emit-llvm` 对照 22 个单目/双目数学内建函数：`float` 输出 `@air.fast_<op>.f32`，而 `half` / `half4` 始终使用无前缀的 `@air.<op>.f16` / `@air.<op>.v4f16`（从不生成 `@air.fast_*.f16`）。
  - `src/airconv/nt/air_builder.cpp` 中仅 `AIRBuilder::CreateFPUnOp` 与 `AIRBuilder::CreateFPBinOp` 两处拼接 `"fast_"`，且未对 `half` 标量或向量（`OperandType->getScalarType()->isHalfTy()`）做门控，导致发出非法符号 `@air.fast_*.f16` 并触发 RX 6750 GRE `MTLCompilerService` 中止（`XPC_ERROR_CONNECTION_INTERRUPTED`）。
- **最小标准 DXC HLSL 对照（`xpc_half_probe.exe`，v131 修复前 vs v132 修复后）**:
  - `half_fminmax`（10 行 `cs_6_2 -enable-16bit-types`）：v131 `rc=4`，`hr=0x80004005 pso=null` -> v132 `hr=0x00000000 pso=non-null`，`readback=[-1.25, 2.5, 0.5, 4]`（`airconv -S` 改为 `@air.fmin.f16` / `@air.fmax.f16`）。
  - `half_unary`（8 行 `cs_6_2 -enable-16bit-types`）：v131 `rc=4`，`hr=0x80004005 pso=null` -> v132 `hr=0x00000000 pso=non-null`，`readback=[13.2344, -0.461426, 3.62109, 27]`（`airconv -S` 改为 `@air.fabs.f16`、`@air.saturate.f16`、`@air.floor.f16`、`@air.ceil.f16`、`@air.sqrt.f16`、`@air.exp2.f16`）。
  - `f32_f16_legacy`（7 行 `cs_6_0`）：v131 与 v132 均 `rc=0`，`hr=0x00000000 pso=non-null`，`readback=[2.5, -1.25, 0.5, 4]`。
- **核心改动**:
  - `src/airconv/nt/air_builder.cpp`：`AIRBuilder::CreateFPUnOp` 与 `AIRBuilder::CreateFPBinOp` 改为 `if (FastVariant && !OperandType->getScalarType()->isHalfTy()) FnName += "fast_";`。
  - `src/airconv/airconv_public.h` 与 `tools/gptk-x86/gptk-x86`：`AIRCONV_VERSION` 由 `131` 升至 `132`。
  - `tests/d3d12/d3d12_half.cpp`：扩展 `fields = 12`，增加 `min`/`max`/`saturate`/`abs`/`floor`/`ceil`/`exp2` 的 `_Float16` GPU 回读断言。
- **v132 实机与回归验收（AMD Radeon RX 6750 GRE）**:
  - 构建与宿主测试：140 个 Ninja 目标全部通过；`host_geometry_budget`、`host_format`、`host_coherent_version`、`host_pixel_input_declarations`、`host_shader_store`、`host_texel_forms`（6/6）通过。
  - `d3d12_half.exe dxil`：默认 `--no-cache` 与 `--debug-metal --no-cache` 均 `rc=0`（`passed: 0 mismatches`，Metal API Validation zero errors）。
  - `d3d12_minmax.exe dxil --no-cache`：`rc=0`（`passed: 0 wrong results`）。
  - `d3d12_varyings.exe`（`v132` 缓存冷/热 `packed`、`centroid-packed`、`clip-packed`、`component-over`）与 `gptk-x86 cache status --json`：`total_bytes=210976`，`shaders_310.v132.db` + 3 个 `pipelines_310_v132_*.metallib`，无残留 `stale_files`。
  - L1 MiniEngine Sponza WARP 对照（v132）：`pass=true`，`equal_rgb_pixels=177096`，`rgb_mae_10bit=2.306259966563786`，`pixels_over_32_fraction=0.006057098765432099`，`max_tile_rgb_mean_error=1.7228472222222422`，`min_spatial_contrast=644.8440277777778`，`min_non_dark_fraction=0.9955391589506173`。
  - L2 `vkd3d-proton` 5/5 套件（v132）：`test_descriptor_tables` 76/76、`test_copy_descriptors` 161/161、`test_execute_indirect` 102/102、`test_execute_indirect_multi_dispatch` 27/27、`test_null_descriptor_resinfo_dxil` 27/27（均为 0 failures, 0 skipped）。
  - 可选单发对照 `FsrUpscaleShaderRD:0`（`game.dxil` 27564 B + `game.rootsig` 224 B，`--no-cache`，`MULLION_D3D12_DEFER_PIPELINES=0`）：`CreateRootSignature=0x00000000`，`CreateComputePipelineState=0x00000000`，`pso=non-null`，`rc=0`；收尾确认 `RESIDUAL_PROCESSES=NONE`。
- **关键产出 SHA-256 与提交**:
  - 隔离引擎分支 `feat/mac2-varying-default` 提交：`bad7d25f31850610ace10c4ec55d75fb27dca385`（父提交 `8e84d075`）。
  - `winemetal.so`: `e5adf47a7530831d83035b6907b9ece99e67d8066c53e2fc28eb6cb537cf7af9`
  - `winemetal.dll`: `a2dee721bc678e6fec77c95db222af861f12b787582f40c843f7034d080adfa7`
  - `d3d12.dll`: `470ef801ebb61728a4156e431e21735d44c885524f271010291ee5a0f44b928c`
  - `d3d12core.dll`: `17a4a6693e129d9ff7b13eb79f78404d38c6f92718bbe36ef03445995e63fbe8`

### 2026-11-24 阶段 1A–1B：上游同步校验与 Mac2 普通 varying 默认落地

- **上游轻量同步校验（阶段 1A）**：经显式 Clash 代理 `http://127.0.0.1:7890` 拉取 `origin/main` 得 `11e77a859d7c0e11aac75bb798585a1db2e9a96d`；在基线 `3b023c502e5a2cdbe56ff3647f6d0aae4ef99856` 执行 `rev-list --left-right --count` 得 `11 / 0`，上游增量已包含在基线中。保留脏工作区 [`engine/mullion`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion) 与 [`/Applications/CrossOver.app`](file:///Applications/CrossOver.app) 未改动。
- **隔离引擎落地与检查点（阶段 1B）**：从根仓库 `9207f52` 开 [`feat/stage1-mac2-varying-20261124`]，在隔离 worktree [`build/stage1-varying-20261124/source`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/stage1-varying-20261124/source) 的 `feat/mac2-varying-default` 分支提交 `8e84d07524ccc63a982846a9dbac1269186292c2`（6 个文件）：
  - [`airconv_public.h`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/stage1-varying-20261124/source/src/airconv/airconv_public.h) 与 [`gptk-x86`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/tools/gptk-x86/gptk-x86) 将 `AIRCONV_VERSION` 由 `130` 升至 `131`，并向 `MTL_PIXEL_SHADER_REFLECTION` 增加 `CentroidVaryingInputs`。
  - [`dxbc_signature.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/stage1-varying-20261124/source/src/airconv/dxbc_signature.cpp)、[`dxbc_converter.hpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/stage1-varying-20261124/source/src/airconv/dxbc_converter.hpp)、[`dxbc_converter.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/stage1-varying-20261124/source/src/airconv/dxbc_converter.cpp)：仅在不一致插值声明时标为标量，将 `centroid_*` 记录到 `CentroidVaryingInputs`，仅在 `sample_mask != ~0u` 时退回标量提取；`centroid`/`sample` 在全掩码下可向量打包。
  - [`d3d12_pipeline_graphics.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/stage1-varying-20261124/source/src/d3d12/d3d12_pipeline_graphics.cpp)：泛化 `pack_varyings` 至所有非 `Apple7` GPU（移除 RX 6750 GRE 名称硬编码与 `ClipDistances`/`CullDistances` 全局禁用）；修正 `BuildVertexPixelUserLayout` 对仅 VS 使用的 `SV_ClipDistance` 不再虚增 4 个标量，并将字段/分量预算估算接通默认路径；当估算超出 Metal `32` 字段 / `124` 分量预算时，普通管线改为同步链接并使 `CreateGraphicsPipelineState` 直接返回 `E_FAIL`（null PSO），不再于 `DeferredPipeline` 静默丢弃绘制。
  - [`d3d12_varyings.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/stage1-varying-20261124/source/tests/d3d12/d3d12_varyings.cpp)：补充 `centroid-packed`、`clip-packed`、`centroid-sample-mask` 与 `expect-metal-budget-rejection`（`component-over`、`many`）用例。
- **构建与实机核验（RX 6750 GRE, macOS 26.7.2, v131 默认设置，零诊断环境变量）**：
  - 6/6 主机单元测试通过（`host_geometry_budget`, `host_format`, `host_coherent_version`, `host_pixel_input_declarations`, `host_shader_store`, `host_texel_forms`）；全部 8 个 `.postproc` Wine builtin DLL 与 `winemetal.so`（`8a520575...`）部署于隔离 runner [`build/stage1-varying-20261124/runner`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/stage1-varying-20261124/runner)。
  - [`d3d12_varyings.exe`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/stage1-varying-20261124/runner/tests/d3d12_varyings.exe)（`dxil` SM 6.0 与 `dxbc` SM 5.1 + 原生 `d3dcompiler_47.dll`）：**22/22** 普通 VS→PS 正例（`narrow`, `kinds`, `packed`, `pair`, `field-fit`, `field-over`, `field-centroid-over`, `component-fit`, `centroid-packed`, `clip-packed`, `centroid-sample-mask`）100% 像素读回通过并退出 `0`；**6/6** 负例/超限例通过（`bad-semantic` `0x80070057`，`component-over` 与 `many` 在默认 `DeferredPipeline` 下同步返回 `0x80004005` 且 PSO 为 null）。诊断 `MULLION_D3D12_PIXEL_CULL=all distances`（普通 VS→PS 路径）在 `dxil`/`dxbc` 均通过 `80/80`；默认 `distances` 走 GS-less `mesh_only` 路径仍按 [`PBZ_M0_M1_BASELINE.md`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/docs/PBZ_M0_M1_BASELINE.md#L65-L68) 已记录基线失败（`0/80`）。
  - v131 缓存冷（`shaders_310.v131.db` + `pipelines_310_v131_{0..3}.metallib`, `261,296` 字节）、热命中与无缓存三轮 4/4（`component-fit`, `packed`, `centroid-packed`, `clip-packed`）全部 `rc=0`；`gptk-x86 cache status --json` 报告 `airconv_version=131` 且零 `stale_files`。
  - Metal 验证层（`--debug-metal --no-cache`）5/5（`packed`, `component-fit`, `centroid-packed`, `clip-packed`, `centroid-sample-mask`）全部 `rc=0` 且零验证报错。
  - **L1 MiniEngine Sponza**（177 个 SM 6.2 shader）零回归通过（`rc=0`，确认加载 v131 `builtin` DLL 与 `winemetal.so`）：第 32 帧 1080p WARP 对照 [`compare-warp-v131.json`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/stage1-varying-20261124/verify/l1-miniengine/compare-warp-v131.json) 报告 `pass=true`、`rgb_mae_10bit=2.30626`、`pixels_over_32_fraction=0.006057`、`max_tile_rgb_mean_error=1.72285`、`equal_rgb_pixels=177096`。
  - **L2 vkd3d-proton** 5/5 零回归通过（`rc=0`，393 条断言，0 失败/跳过/TODO：`test_descriptor_tables` 76, `test_copy_descriptors` 161, `test_execute_indirect` 102, `test_execute_indirect_multi_dispatch` 27, `test_null_descriptor_resinfo_dxil` 27）。
  - **D3D11/DXGI 烟测**：`d3d11_psout.exe`（`rc=0`, `0 wrong results`）与 `hello_triangle.exe --selftest`（`rc=0`, `154.6 fps`, `selftest PASS`）均通过；`d3d11_raster.exe` 属于上游 `tests/known.txt` 已知失败并在未改动 `3b023c5` 基线同样复现 `rc=1`（`80,515 wrong results`），不计为本次回归。已清理 wineserver，确认零残留 Wine/测试进程。

### 2026-11-24 游戏验收：原生 AIR 单写入对照与停线

- 从 `59dc232` 开 `test/dxil-air-differential-20261124`。复用原始采集库及 RX 6750 GRE 原生探针；两份 AIR 均通过 LLVM 15 通用结构验证。Apple `metallib` 重链接成功，但同 GPU 的 PSO 对照仍是 `0` / `4`，不依赖 Mullion 外层库封装。
- 两个主要控制流分支分开仍各自报 XPC 中断；其中一个不含纹理 Gather。固定该路径并仅保留首个输出：同一个纹理写入、原动态坐标保留，写常量时 PSO 成功，保留原值依赖（252 条 AIR 指令）时仍失败。未发 dispatch；不是 GPU 回读或等价修复。
- [验收与逐轮命令](docs/D3D12_GAMEPLAY_VALIDATION.md#air-差分单个纹理写入的数据路径仍可复现)。两轮后仍无构造级定位，保留原运行时 `3b023c5`，停线等待选择独立 HLSL/MSL 复现与回读，或整理编译器问题报告。未重跑游戏、未建立性能基线、未启动 PBZ/VM，无本轮残留探针或 Wine 进程。

### 2026-11-24 游戏验收：HWND 进入关卡，Metal 计算 PSO 原生复现

- 隔离 HWND 构建在实机 RX 6750 GRE 上通过小场景视口读回；默认 TPS 经原版 Play 进入关卡，但未到移动、相机和图片采集，默认轮记录 3 个 compute、192 个 graphics XPC 失败。同步轮复现 `E_FAIL`，Godot 在入关前异常退出。HWND 是诊断，不是官方 PE 的 Composition 修复；Present 时序不是窗口证据。
- 从同步轮按字节匹配 `FsrUpscaleShaderRD:0` 的 DXIL 和对应根签名。同步、无缓存的同设备 D3D12 探针中，正例 PSO 总是 `S_OK`，游戏输入总是 `E_FAIL`，不受顺序影响。接着独立冷缓存取得两份实际转换 `.metallib`，用 macOS 原生 API 在同卡成功加载库、查找 `cs_main`；只有游戏产物在 PSO 创建时报 XPC 中断，ICB 开关不改变结果。
- [验收文档与复现](docs/D3D12_GAMEPLAY_VALIDATION.md)保存命令、返回码、哈希及原生矩阵。未确认 AIR/驱动深层根因，未建立 TPS 可玩性或代表性性能；PBZ 未启动，未操作虚拟机或正式 Steam/CrossOver。

### 2026-11-24 游戏验收：复现 DXGI Composition 缺口

- 同一 x64 探针：Intel Mac RX 6750 GRE 候选运行时的 HWND 交换链、描述符和 buffer 0 通过，两个 Composition 变体均为 `E_NOTIMPL`；原生 Windows 11 DXGI（Parallels WDDM 与 WARP）两种创建接口均通过。探针不调用 `Present`。
- 官方 Godot 4.5.1 x64 在 Mac 确认 D3D12 Forward+ / SM 6.6，回退已禁用；固定 TPS 的 Play 回调已发出，但没有进入关卡或采到帧。独立记录交换链缺口与 Metal PSO XPC 错误。Windows 默认适配器无法提供游戏所需的 SM 6.0–6.6，不是游戏参考帧。
- 固定输入、接口结果和复现见 [D3D12 游戏验收](docs/D3D12_GAMEPLAY_VALIDATION.md)。隔离 HWND 版只作为后续对照，未计为官方版或游戏通过。

### 2026-11-24 L1 MiniEngine 默认 Sponza 固定帧验收通过

- 从原版检查点 `7797716` 继续，在 `test/dxil-l1-miniengine-readback-20261124` 仅添加隔离观察器。首版两端都拒绝缓冲区尺寸/格式；固定版保留上游的 1920×1080 交换链，不调整桌面或运行时。[构建](build/dxil-mainline-20261123/parallels-system.jgZmKF/miniengine-preflight/guest-observer-fixed-build.log)退出 0，0 警告、0 错误；76 个跨端产物 / 70 个固定资产、177 份与原版相同的着色器头文件均核验通过。
- Windows `-warp 1` 和 Intel Mac RX 6750 GRE 各两次输出第 32 号 SDR RGB10A2 原始帧，同平台两次逐字节相同。WARP 帧跨端哈希核验，四轮均 33 次 `S_OK` 且退出 0。用 [比较器](tools/l1/compare_miniengine_frames.py)对照两组结果：[A](build/dxil-mainline-20261123/parallels-system.jgZmKF/miniengine-preflight/compare-miniengine-warp-a-mac-a.json) / [B](build/dxil-mainline-20261123/parallels-system.jgZmKF/miniengine-preflight/compare-miniengine-warp-b-mac-b.json)，RGB MAE `2.30626 / 1023`，超过 32 的像素占 `0.60571%`，最大块均值误差 `1.72285 / 1023`，均在预设阈值内。
- Windows 默认 Parallels 适配器报告 SM 5.1 / FL 11.1，测试版 `CreateComputePipelineState` 返回 `0x80004005`，无默认适配器参考帧；原版崩溃原因仍未确认。详见 [L1 验收与复现](docs/L1_MICROSOFT_SAMPLES.md#miniengine-固定帧-gpu-回读)。计划所列四个 L1 样例的限定场景已验收；不含 Windows 实卡、可选 PBR、HDR、性能或 L2–L4。

### 2026-11-24 L1 MiniEngine 原版构建与冒烟

- 原版 `Release|Windows` 三项目构建退出 `0`，vcpkg 8 项安装成功；4 条下载重试警告、0 个错误。Windows SDK x86 DXC `1.8.2502.11` 编译 177 个 SM 6.2 / HLSL 2021 入口。76 个导出 SHA-256 跨端一致，70 个资产匹配固定源树。
- 同一 AMD64 原版 EXE 的 Windows `-warp 1` 和 Intel Mac RX 6750 GRE 候选运行时均找到窗口并正常退出；Windows 默认路径在显示窗口前退出 `0xC0000005`，原因未证实。详见 [L1 验收](docs/L1_MICROSOFT_SAMPLES.md)。固定帧 GPU 回读仍未通过验收。

### 2026-11-24 L1 MiniEngine 固定源码与 Sponza 资产校验

- 从 `2a16872` 新开 `test/dxil-l1-miniengine-clash-20261124`。显式 Clash `7890` 后 Mac 和 Windows 来宾访问 GitHub 的 CONNECT / HTTP 均为 `200`。官方全仓归档传至 324,915,205 字节后达到 160 秒限时；Range 探测返回 `200` 而非 `206`，未使用残包。
- 只读使用原 partial clone 的本地对象库，不要求 sparse 工作树完整。逐一重算固定提交 `68a2b1e` 的 **708 个 Git blob**，确认默认 H3D 场景、粒子配置及 IBL 纹理，并核对单独 PBR 输入的 65 个外部资源引用。Windows 在隔离目录内再次比较全部 708 个 Git blob；[源树报告](build/dxil-mainline-20261123/parallels-system.jgZmKF/miniengine-preflight/source-verification.json)与[来宾日志](build/dxil-mainline-20261123/parallels-system.jgZmKF/miniengine-preflight/guest-stage-pristine.log)。
- 纠正上一条的默认场景描述：编译启用了 `LEGACY_RENDERER`，所以无参数走 `Sponza/sponza.h3d`，PBR glTF 需显式 `-model`。此检查点仅表示源码、资产与网络路径已验证，不表示还原、构建或 GPU 回读通过。

### 2026-11-23 L1 MiniEngine ModelViewer 构建预检

- 基于 `78870ea` 新开 `test/dxil-l1-miniengine-preflight-20261123`。固定源提交的 `ModelViewer.slnx` 使用解决方案 `Release|Windows`，映射 Core / Model / ModelViewer 三个 `Release|x64` 工程，默认 Sponza PBR 场景；不改工程或素材。
- 已确认来宾 VS 内置 vcpkg 和 MSBuild 集成，未找到来宾 SYSTEM 的 registry 缓存。通过主机项目代理取得固定 zlib NuGet 包与 vcpkg baseline JSON，但没有还原依赖。
- **阻塞在取得固定源码**：扩展 sparse checkout 超时（95 秒，外层退出 124）；固定提交的官方归档通过同一代理返回 curl 35（TLS `SSL_ERROR_SYSCALL`，0 字节）。未换版本、改网络设置或启动构建。恢复时先校验固定源码及默认资产，再还原固定 registry/依赖、构建并验收。前置条件与证据见 [L1 验收](docs/L1_MICROSOFT_SAMPLES.md)。

### 2026-11-23 L1 ExecuteIndirect 双模式 GPU 回读通过

- 从 `b62f840` 新开 `test/dxil-l1-indirect-animated-20261123`。用原 `OnUpdate` 将初始场景推进到第 190 次更新，正常执行首个绘制帧；记录原 GPU 裁剪计数，不改变着色器、项目、资产或引擎，也不调整比较阈值。Windows `Release|x64` 0 警告/错误，16 个导出哈希一致，DXIL payload 与原版相同。
- [开启裁剪](build/dxil-mainline-20261123/parallels-system.jgZmKF/next-samples/animated/compare-indirect-on.json)：两端 GPU 计数均为 **456 / 1,024**，各 229,255 非清屏像素，中心裁剪窗外完全清屏；RGB MAE 0.01237/255。[关闭裁剪](build/dxil-mainline-20261123/parallels-system.jgZmKF/next-samples/animated/compare-indirect-off.json)：两端均在两侧外带绘制，RGB MAE 0.02834/255，15 像素覆盖掩码差。各轮正常退出并核对模块和帧哈希。
- DynamicIndexing、ExecuteIndirect、Multithreading 均有固定帧参考证据，详见 [L1 验收](docs/L1_MICROSOFT_SAMPLES.md)。参考为 Windows WARP 软件路径；不等于 Windows 实卡对照、长时间稳定性或性能验证，MiniEngine 单独验收。

### 2026-11-23 L1 Multithreading 回读通过；ExecuteIndirect 起始帧不具备验收条件

- 在 `test/dxil-l1-next-readbacks-20261123` 构建两个独立观测版，`Release|x64` 均 0 警告、0 错误。每例 16 个 Windows 导出哈希一致，着色器的 `DXIL` chunk 和 `SquidRoom.bin` 与原构建一致。两端各三轮均完成 1280×720 RGBA8 GPU 回读且正常退出；已核对来宾传输哈希和 Mac 实际模块路径/哈希。
- **Multithreading 通过**：Windows WARP 与 RX 6750 GRE 均启用增强屏障、保持 3 个工作上下文（非单线程）。[JSON](build/dxil-mainline-20261123/parallels-system.jgZmKF/next-samples/fixed/compare-threads.json) 记录 RGB MAE 0.30053/255，alpha 无差异，24 像素的非清屏掩码不一致（共 921,600 像素）。
- **ExecuteIndirect 暂不验收**：默认裁剪两端一致但均为纯清屏；关闭裁剪两端都只在左侧绘制 25,909 像素。对照工具正确拒绝这两种不足以验证路径的输入。原样例初始三角形偏移为 `[-5,-1.5]`，每次更新增加 `[0.01,0.02]`；后续以原动画推进到固定时刻再比较，不放宽像素门槛。

### 2026-11-23 L1 ExecuteIndirect / Multithreading 原版构建与冒烟

- 基于 `68e6761` 新开 `test/dxil-l1-next-samples-20261123`。从微软固定提交分别校验 17 / 23 个源码与资产 blob；用同一 VM 本地工具链及离线依赖构建原版 `Release|x64`（两例均 0 警告、0 错误）。分别对 16 个导出文件核对 SHA-256、x64 PE 与 SM 6.0 DXIL；`SquidRoom.bin` 与固定源一致。
- 两例在 RX 6750 GRE 上确认加载候选 Mullion，窗口可见后正常退出。详见 [L1 证据表](docs/L1_MICROSOFT_SAMPLES.md)。ExecuteIndirect 双模式和 Multithreading 原线程/barrier 路径的 GPU 回读仍待验收。

### 2026-11-23 L1 DynamicIndexing 首帧 GPU 回读（Windows WARP 参考）

- 在 `test/dxil-l1-fixed-frame-20261123` 上从原样例单独构建观测版。未改 `.vcxproj`、着色器、资源、bundle 或候选运行时。Windows 默认 Parallels WDDM 路径可创建设备，加载资源时报 `0x80004005`，未取得该设备的参考帧；微软 WARP 成功。RX 6750 GRE 候选 Mullion 和 Windows WARP 使用同一个测试 EXE，均完成首帧 GPU 回读并正常退出。
- [比较报告](build/dxil-mainline-20261123/parallels-system.jgZmKF/fixed-frame/compare-confirmed.json)通过：921,600 像素中 848,024 完全匹配（92.0165%），非清屏区域掩码完全相同（各 224,033 像素），RGB MAE 为 0.03334（满量程 255）。比较脚本自检拒绝纯清屏和候选漏绘。仅 DynamicIndexing 首帧通过软件参考对照，其余 L1 样例及已知引擎问题独立验收。

### 2026-11-23 L1 DynamicIndexing 原版构建、导出与 Mullion 冒烟

- Windows 11 `SYSTEM` 在 `C:\work\gptk-l1-jgZmKF` 用原 `.vcxproj` 构建 `Release|x64`，VS Build Tools `17.14.42`，MSVC `14.44.35207`，SDK `10.0.26100.0`，项目锁定 DXC `1.8.2505.32` (`b106a961d`)。MSBuild 报 0 警告、0 错误；外层任务退出 1，之后用独立 `export-native.cmd` 退出 0，来宾和 Mac 对 16 个产物逐一做 SHA-256 验证。确认 PE `8664`、两份 SM 6.0 DXIL 和固定 `occcity.bin`。原始导出保留微软 Agility 布局。
- Mac 复制到独立应用目录（不含微软 app-local Agility），运行 `smoke/run-smoke.sh`，缓存关闭、上限 45 s。实际加载隔离候选的 DLL 和 `winemetal.so`，日志报告 AMD Radeon RX 6750 GRE；`SMOKE_WINDOW_FOUND` 后正常关闭，`SMOKE_CHILD_EXIT 0`。这一结果仅为启动冒烟，不是渲染正确性通过。详情和证据见 [L1 验收文档](docs/L1_MICROSOFT_SAMPLES.md)。

### 2026-11-23 L1 Parallels 通道与 Windows 构建工具链已确认

- 从 `dd5fbdc` 新开 `test/dxil-l1-parallels-system-20261123`。工作区 [Parallels CLI skill](.agents/skills/parallels-cli/SKILL.md) 固定上游 `a1434b6`，独立提交 `18cd171`。
- Windows 11 从 `stopped` 正常启动。Tools 从启动时 `possibly_installed` 转为 `installed` (`26.5.0-57613`)。无账号参数的 `prlctl exec 'Windows 11' cmd.exe /d /s /c 'whoami & echo ok'` 返回 `nt authority\system`、`ok`，退出 0。第二次截图确认已到桌面，未发送按键；`--current-user` 同一探测也返回桌面账号和 `ok`，退出 0。既有 `\\Mac\Home` 工作区共享可访问，未修改隔离、共享、安全策略或密码，也未再用显式账号密码。
- `vswhere.exe` 找到 VS 2022 C++ Build Tools 下的 `MSBuild.exe` 和 `vcvars64.bat`；Windows 来宾为 AMD64，已安装 `10.0.26100.0` SDK 的 D3D12 头文件。SYSTEM PATH 无 `nuget.exe`，只用临时目录中的官方 NuGet `6.14.0` 和经配置代理取得的三个锁定版本包，不安装新组件。逐一按 Git 属性验证 DynamicIndexing 的 24 个源文件 blob，再经既有共享传入来宾 `C:\work\gptk-l1-jgZmKF`，来宾 SHA-256 与源文件一致。[探测与传输记录](build/dxil-mainline-20261123/parallels-system.jgZmKF/)。

### 2026-11-23 L1 Parallels 构建前置检查（历史：来宾会话未建立）

- 经用户授权，从根仓库 `ab178a1` 和隔离引擎 `3b023c5` 开 `test/dxil-l1-parallels-20261123`。Parallels `26.5.0 (57613)` 的 `prlctl start 'Windows 11'` 成功，`prlctl list -i 'Windows 11'` 显示 `State: running` 和 `GuestTools: state=possibly_installed version=26.5.0-57613`。只启动 Windows 11，未操作其他 VM。
- 两次 `prlctl exec 'Windows 11' --current-user cmd.exe /d /c 'ver'` 均退出 255：`Unable to open new session in this virtual machine`。该错误同时提示检查来宾启动、Parallels Tools 和隔离设置，不能据此区分具体原因；`running` 也不证明 Windows 桌面已就绪。
- 按用户要求通过 `prlctl stop 'Windows 11' --acpi` 正常关机，确认状态为 `stopped` 后再启动至 `running`，并打开 Parallels 控制台。重启后按最新指示以 `prlctl exec 'Windows 11' --current-user whoami.exe` 验证 Windows 主用户身份，仍退出 255，报同样的会话错误，无 Windows 命令执行结果。未使用访客或系统账号。
- 用户确认 Windows 主账号后，使用 `prlctl exec` 的显式账号认证方式验证 `whoami.exe`，退出 255：`Unable to authenticate the user`。与此前 `--current-user` 的会话错误区分记录；不能据此断言具体 Windows 策略或 Parallels Tools 状态。没有 Windows 命令执行结果，不再重试认证或变更登录策略。
- VM 保持运行；未改隔离/共享/账号设置，未核对 Windows 工具链、安装依赖或构建。若继续使用现有主账号，可在 Windows 桌面终端按 [L1 构建说明](docs/L1_MICROSOFT_SAMPLES.md) 先检查工具链，再构建 DynamicIndexing。引擎和部署均未改变。

### 2026-11-23 L1 官方样例构建交接（待 Windows x64 产物）

- 从根仓库 `357160a`、隔离引擎 `3b023c5` 开 `test/dxil-l1-handoff-20261123`。经配置代理执行 `git fetch --no-tags origin main` 得 `11e77a859d7c0e11aac75bb798585a1db2e9a96d`；`git rev-list --left-right --count HEAD...FETCH_HEAD` 为 `11 / 0`，祖先检查通过，无需新合并或重建候选。
- 本机既无 PATH 上的 MSBuild/NuGet，也未在项目 `toolchains/` 中找到 `MSBuild.exe` 或 `Microsoft.Cpp.targets`。静态核对微软固定提交 `68a2b1e` 的三个 `.vcxproj` 与 `packages.config`：七个 Shader Model 6.0 的 DXC 入口在 `Release|x64` 与此前预检的 `Debug|x64` 命令一致；原项目锁定的工具链版本和资产以 [L1 构建与验收说明](docs/L1_MICROSOFT_SAMPLES.md) 为准。
- 下一步在获授权的 Windows 环境用原工程先生成 DynamicIndexing x64 PE、两份 `.cso` 和 `occcity.bin` 的同批产物，再带回隔离 Mullion 运行，核对加载模块和 GPU 回读。Windows 命令尚未执行，未获得 PE、画面或运行时错误。未改样例、引擎、正式 CrossOver、Steam 或旧缓存。

### 2026-11-23 L2 vkd3d-proton 描述符与 ExecuteIndirect 契约

- 根仓库从 `ab6f301` 开 `test/dxil-l2-vkd3d-20261123`，同名隔离引擎分支回到未插桩的 `3b023c5`。固定 vkd3d-proton `cae8353ed7959c448ac976342052de1ec2b81715` 和其 gitlink Vulkan-Headers `ee2ec5fd83dafce291024683b50dc89219333076`。复用 Mullion `tests/conformance.py` 的 `vkd3d_suite` 和候选 Meson 的 LLVM-MinGW x64 编译器，仅构建 test PE `b8ebed46`，不构建或部署 vkd3d-proton DLL。首次枚举 PE 退出 0、包装脚本因 Windows CRLF 未匹配行尾；以原日志规范化后确认 597 个名称，未重编测试 PE。
- `VKD3D_TEST_MATCH=<完整用例名> VKD3D_TEST_PLATFORM=windows VKD3D_TEST_DEBUG=2 VKD3D_TEST_BUG=0`，`gptk-x86 run --wine <隔离 Wine> --prefix <隔离 prefix> --no-cache --timeout 45 --log-dir <case> -- 'Z:\…\d3d12.exe'`，五例各独立进程。日志确认实际加载 `d3d12.dll` `5495b454`、`d3d12core.dll` `f689f5e7`、`dxgi.dll` `d0fdccd6`、候选 `winemetal.so` `ec25847d`。`test_null_descriptor_resinfo_dxil` 使用测试源码自带的 DXIL 字节码，不依赖运行时 DXC 编译。
- **5/5 通过，393 条断言**，含环境/资源建立检查和下列 GPU 回读；全部退出 0，零失败、跳过、TODO 和已知 bug。逐例核对 begin/end 及对应源码行的 `Test succeeded`，不以退出码代替回读判定。
  - [descriptor_tables](build/dxil-mainline-20261123/l2-vkd3d.8TmfY4/logs/test_descriptor_tables/run.log)：76 条，混合资源/采样器描述符表绘制，渲染目标回读通过。
  - [copy_descriptors](build/dxil-mainline-20261123/l2-vkd3d.8TmfY4/logs/test_copy_descriptors/run.log)：161 条，复制后的 CBV/SRV/UAV 与采样器参与计算，44/44 个结果字正确。
  - [execute_indirect](build/dxil-mainline-20261123/l2-vkd3d.8TmfY4/logs/test_execute_indirect/run.log)：102 条，覆盖 draw、indexed draw、dispatch、参数与计数偏移；像素和 24 个 UAV 值回读通过。
  - [execute_indirect_multi_dispatch](build/dxil-mainline-20261123/l2-vkd3d.8TmfY4/logs/test_execute_indirect_multi_dispatch/run.log)：27 条，覆盖有/无计数缓冲、最大计数限制与零组，8/8 个 UAV 值正确。
  - [null_descriptor_resinfo_dxil](build/dxil-mainline-20261123/l2-vkd3d.8TmfY4/logs/test_null_descriptor_resinfo_dxil/run.log)：27 条，DXIL 针对空 SRV/UAV 的尺寸/步长查询，10/10 个四分量向量正确。
- [汇总](build/dxil-mainline-20261123/l2-vkd3d.8TmfY4/suite-summary.txt) · [固定输入](build/dxil-mainline-20261123/l2-vkd3d.8TmfY4/input-refs.txt) · [构建入口](build/dxil-mainline-20261123/l2-vkd3d.8TmfY4/build-pe.py) · [运行脚本](build/dxil-mainline-20261123/l2-vkd3d.8TmfY4/run-l2.sh)。仅验收所选 L2 子集；L1 官方 x64 样例渲染仍待 Windows 构建环境，Metal 抓帧、像素 helper 和 tiled mapping 仍各自开放。

### 2026-11-23 P0 SM 6.6 Bindless 驻留 CPU 对照

- 根仓库从 `06c197c`、隔离引擎从 `3b023c5` 开同名 `test/dxil-residency-cpu-20261123`。引擎 `c86c49f` 为 `d3d12_heap.exe dxil bench` 加可选基准模式，沿用同一 HLSL、36 种描述符组合和逐字 oracle；`3d4a6cc` 在实验分支加 `CLOCK_THREAD_CPUTIME_ID` 探针，仅测 `apply_fallback_residency` 有队列驻留状态时的路径，日志在采样区间外。不将探针合入生产候选，不改驻留逻辑、显式 fence 或 AIR。
- `ninja -C build/dxil-mainline-20261123/build -j 4 tests/d3d12/d3d12_heap.exe src/winemetal/unix/winemetal.so` 构建成功。用隔离 Wine/prefix 在 RX 6750 GRE 串行运行，每进程 `--no-cache --timeout 45`。原版 Unix 模块 `ec25847d` 用于墙钟计时；探针模块 `7cb34c8c` 只在 Wine 克隆中用于 CPU 计时。PE `8e5f79dd`、core `f689f5e7`、DXC `0689e2fe` 和 3 个 shader dump 在全部组中一致，核对了实际加载路径。普通模式冒烟 9/9、36/36 通过。
- 两套计时各做 4 对独立进程，交替顺序比较默认和 `MULLION_RESIDENCY_PER_ENCODER=1`。每进程 36 次计时提交、各有一次同负载预热；每次在同一列表执行 16 个 compute pass，并独立读回每个 pass 的 725,376 / 16 个字。全部 16 个计时进程退出 0，576 次正式提交共核对 **417,816,576 个 32 位字**，预热同样全部回读通过。采样确认每次 16 个 compute encoder，默认只批量声明 1 次，逐编码器声明 16 次，每次声明 32 个 Metal resources、0 个 heap。
- **驻留 CPU 时间**（每次提交的 16 个采样合计；四进程各取中位数，再取中位数）：默认 **16.038 µs**，逐编码器 **28.158 µs**。四个配对中默认均较低，默认／逐编码器的配对比值中位数 `0.5204`。**端到端墙钟**（生产二进制，提交到 fence，含提交辅助函数开销，不含回读校验）：**3.436 / 3.481 ms**，四对结果方向不全一致，不能据此宣称整帧加速。结论仅适用于这组固定的资源规模、编码器数和设备，不覆盖大型贴图流送或 `useHeaps`。
- [原始运行索引](build/dxil-mainline-20261123/residency-cpu.iqMcvi/paired-runs.log) · [统计与完整 SHA-256](build/dxil-mainline-20261123/residency-cpu.iqMcvi/summary.txt) · [逐提交样本](build/dxil-mainline-20261123/residency-cpu.iqMcvi/samples.tsv) · [运行脚本](build/dxil-mainline-20261123/residency-cpu.iqMcvi/run-bindless-residency.sh) · [校验脚本](build/dxil-mainline-20261123/residency-cpu.iqMcvi/check-bindless-residency.py)。未改正式部署或 Steam 瓶。

### 2026-11-23 P1 ExecuteIndirect 参数复用与列表重录

- 根仓库 `test/dxil-p1-indirect-reuse-20261123` 基于 `e90261e`，同名隔离引擎分支固定于 `3b023c5`。用原 PE `e75be146` 和原 DXC `0689e2fe`，逐例独立运行 `d3d12_indirect_written.exe dxil CASE=<n>`，每例 45 秒上限。六次的候选 core `f689f5e7`、Unix `ec25847d` 和先前检查点一致。
- `CASE=5` 至 `10` 均 `passed: 0 wrong results`，退出 0。覆盖同列表替换参数缓冲、逐命令调用、间接后续直接绘制、顶点和索引视图边界的约定行为，以及同 allocator 上重新录制后两批参数仍各自有效。[CASE=5](build/dxil-mainline-20261123/runner.kqlFd6/logs/indirect_written.default.3WAnVo/run.log)、[6](build/dxil-mainline-20261123/runner.kqlFd6/logs/indirect_written.default.2dRWAh/run.log)、[7](build/dxil-mainline-20261123/runner.kqlFd6/logs/indirect_written.default.Pwy6lF/run.log)、[8](build/dxil-mainline-20261123/runner.kqlFd6/logs/indirect_written.default.ZsptY1/run.log)、[9](build/dxil-mainline-20261123/runner.kqlFd6/logs/indirect_written.default.PdQViU/run.log)、[10](build/dxil-mainline-20261123/runner.kqlFd6/logs/indirect_written.default.n8grvv/run.log)
- 同一引擎与 PE 的 `CASE=0` 至 `4` 已在前序检查点通过。代码审查确认普通 compute dispatch 在无计数缓冲等条件成立时使用原生 Metal 间接 dispatch，进入 compute ICB 的非 Apple7 路径分离 resolver 和执行 encoder。带计数的 GPU 写入参数子项见先前的 `CASE=3` 读回。

### 2026-11-23 P2 DXIL/AIR 导出与 Metal 抓帧对照

- 在根仓库和隔离引擎开 `test/dxil-p2-diagnostics-20261123`，基线分别为 `6062eeb` 和 `3b023c5`。用系统 `PATH`、`xcrun -sdk macosx clang++` 对应的 Ninja 目标 `src/airconv/darwin/airconv` 构建原生 x86_64 转译工具。用 `airconv -metal-version=310 [-S|-A] -o <output> <input.dxbc>` 离线转换 `d3d12_sm66` 转储的像素 DXIL（SHA-256 `cae5cb6d…`），三次退出 0，得到 LLVM 文本、AIR bitcode 和 `.metallib`。LLVM 文本包含 `air.fragment` 和 `air.simd_is_helper_thread()`。这是 CLI 以默认管线参数离线生成的产物。[文本与指纹](build/dxil-mainline-20261123/air-diagnostics.KE5CWy/sm66-ps.ll) · [SHA-256](build/dxil-mainline-20261123/air-diagnostics.KE5CWy/sha256.txt)
- `d3d12_capture.exe`（`63aa1a5e`）使用与 P2 相同的 Wine、prefix 和 45 秒超时，显式传入 `MTL_CAPTURE_ENABLED=1 MULLION_D3D12_PARALLEL_COMMANDS=1`。默认呈现及 `MULLION_CONFIG=dxgi.presentThroughGDI=True` 对照均跑完 4 帧。Metal 报告 trace 文档受支持，但 `startCaptureWithDescriptor` 返回 `Capturing Raytracing is not supported.`；两次均退出 1，未生成 frame-1 trace，两组 debug marker 尚待验收。[默认日志](build/dxil-mainline-20261123/runner.kqlFd6/logs/capture.capture.p2NXQs/run.log) · [GDI 日志](build/dxil-mainline-20261123/runner.kqlFd6/logs/capture.capture-gdi.wSNc9o/run.log)
- [原生抓帧探针](tools/probes/metal_capture_probe.m)用 `xcrun -sdk macosx clang -fobjc-arc -Wall -Wextra -Werror -framework Foundation -framework Metal` 构建。macOS 26.7.2 x86_64 / RX 6750 GRE（`registryID=0x100000748`），`MTL_CAPTURE_ENABLED=1`，设备级与队列级各限 20 秒。各产出一份 `.gputrace`，并核对 256/256 字节的 blit 输出，均退出 0。[设备级日志](build/dxil-mainline-20261123/capture-native.6vncgo/device.log) · [队列级日志](build/dxil-mainline-20261123/capture-native.6vncgo/queue.log)
- 当前证据将抓帧失败定位到 Wine/Mullion 负载启动 Metal capture 的阶段，具体触发条件待确认。基于默认和 GDI 两组失败冻结该路径。若恢复专项诊断，下一项独立实验是缩减到 Wine 中的单队列 blit，再与同一 Metal capture descriptor 的原生结果比对。

### 2026-11-23 P2 并发提交与队列 Signal

- 复用引擎 `3b023c5`、相同隔离运行时和 45 秒超时。`ninja -C build/dxil-mainline-20261123/build -j 4 tests/d3d12/d3d12_submission.exe` 构建成功，测试 PE 指纹 `aac04466`。
- 两线程 `ExecuteCommandLists` 竞争、`ExecuteCommandLists` 与 `Signal` 竞争后经另一队列读回，各执行 2048 轮。两组均 `0 of 2048 rounds observed an invalid pair`，最终内容及 predicated copy 断言均通过，退出 0。`TiledResourcesTier=0` 时 tile-mapping 竞争子项跳过。[提交日志](build/dxil-mainline-20261123/runner.kqlFd6/logs/submission.default.ZZt32f/run.log)

### 2026-11-23 P2 多线程录制与 DXGI 翻转交换链

- 根仓库 `test/dxil-p2-positive-20261123` 基于 `b11c5a6`，同名隔离引擎分支固定于 `3b023c5`。`ninja -C build/dxil-mainline-20261123/build -j 4 tests/d3d12/d3d12_{clear_threads,swapchain_rendering,capture}.exe` 完成。两项实机测试在 RX 6750 GRE 上串行运行，使用 `gptk-x86 run --wine <runner>/wine --prefix <runner>/prefix --no-cache --timeout 45 --log-dir <case> -- 'Z:\…\pe\<fixture>.exe' dxil`。Wine 和 dyld 确认加载隔离 `d3d12core.dll`（`f689f5e7`）、`winemetal.so`（`ec25847d`）及 DXC（`0689e2fe`）。
- `d3d12_clear_threads.exe`（`26b11e97`）由 8 个线程同时录制独立列表，随后提交并逐通道回读 8 张 8×8 的 RGBA8/RGBA16F 目标。2048/2048 通道值正确，退出 0。[录制日志](build/dxil-mainline-20261123/runner.kqlFd6/logs/clear_threads.default.YtjNWW/run.log)
- `d3d12_swapchain_rendering.exe`（`296bca93`）显式设置 `dxgi.presentThroughGDI=True`，覆盖 flip sequential/discard、2 至 16 个背缓冲、直接、bundle、间接和 bundle 间接绘制。共 2280 帧，每帧核对 17×13 的 GPU 读回与 GDI 窗口像素，以及持有的 RTV、`GetBuffer` 身份和当前索引，零错误，退出 0。转储的 VS、PS 容器均含 `DXIL` chunk。[交换链日志](build/dxil-mainline-20261123/runner.kqlFd6/logs/swapchain_rendering.default.eu9k3r/run.log)

### 2026-11-23 L1 微软样例 HLSL 编译预检

- 根仓库 `test/l1-microsoft-shaders-20261123` 基于 `7ae7e2e`。从 DirectX-Graphics-Samples `68a2b1e97f71642924e74c7757ca21756ad221b5` 读取原始 HLSL，按各 `.vcxproj` 的 `Debug|x64` 目标及入口参数运行 `dxc.exe -nologo -T<profile> -E<entry> -Zi -Qembed_debug -Fo<output> <source>`。隔离 Wine 以 `Z:` 路径调用，每次上限 20 秒。实际加载本地 `dxc.exe`（`aa7965b3`）和 `dxcompiler.dll`（`0689e2fe`），版本为 `1.9.2609.5`，工程固定依赖为 `1.8.2505.32`。
- DynamicIndexing 的 VS/PS、ExecuteIndirect 的 VS/PS/CS、Multithreading 的 VS/PS 共 7 个 SM 6.0 入口编译成功。逐份核对 `.cso` 容器大小、DXIL chunk 与 SHA-256。[编译矩阵](build/dxil-mainline-20261123/l1-shaders.oa2oyG/compile-matrix.tsv)和[产物指纹](build/dxil-mainline-20261123/l1-shaders.oa2oyG/objects-sha256.txt)可定位编译日志与输入。该节点完成 HLSL 预检。官方样例的 x64 PE 构建和画面读回仍需要带 `Microsoft.Cpp.targets` 的 Windows MSBuild、Windows SDK 和工程指定的 NuGet 依赖。

### 2026-11-23 P1 GPU 生成的 ExecuteIndirect 参数与计数

- 引擎 `test/dxil-p1-indirect-20261123` 固定于 `3b023c5`。`ninja -C build/dxil-mainline-20261123/build -j 4 tests/d3d12/d3d12_{indirect_draw,indirect_written}.exe` 成功。沿用隔离运行时、`Z:` PE 路径、`dxil`、`--no-cache --timeout 45`，每例独立进程，确认 core `f689f5e7`、Unix `ec25847d`、DXC `0689e2fe`。
- `d3d12_indirect_draw.exe`（`a7d26954`）的直接 draw、间接 draw、间接 indexed draw 各读回 64/64，退出 0。[绘制对照](build/dxil-mainline-20261123/runner.kqlFd6/logs/indirect_draw.default.8RnP0n/run.log)
- `d3d12_indirect_written.exe dxil CASE=<n>`（`e75be146`）选 `0` 至 `4`，均退出 0，`passed: 0 wrong results`。`CASE=0` 检查同一列表内 compute 写入参数和计数后绘制、重写后索引绘制。`1`、`2` 覆盖同一次和两次 `ExecuteCommandLists` 的列表边界。`3` 逐值核对 GPU 写入的间接 dispatch 在带计数、不带计数及逐命令执行三种路径的计算结果。`4` 检查像素着色器写命令后间接绘制。本节点覆盖选定的常用路径，`CASE=5` 及后续用例待验。
- 原始证据：[同列表](build/dxil-mainline-20261123/runner.kqlFd6/logs/indirect_written.default.yDPiM4/run.log)、[同提交](build/dxil-mainline-20261123/runner.kqlFd6/logs/indirect_written.default.2hidi7/run.log)、[跨提交](build/dxil-mainline-20261123/runner.kqlFd6/logs/indirect_written.default.T6aZpC/run.log)、[间接 dispatch](build/dxil-mainline-20261123/runner.kqlFd6/logs/indirect_written.default.oVUIhJ/run.log)、[图形写入](build/dxil-mainline-20261123/runner.kqlFd6/logs/indirect_written.default.AfIXiF/run.log)。各目录保留 PE 指纹、运行时指纹、退出码和 DXIL 转储。

### 2026-11-23 P1 显存别名、UAV barrier 和队列 fence

- 引擎 `test/dxil-p1-sync-20261123` 固定于 `3b023c5`，以 `ninja -C build/dxil-mainline-20261123/build -j 4 tests/d3d12/d3d12_{alias_chain,alias_enhanced,barrier,queue_turns}.exe` 构建四个既有用例。使用隔离候选的 `gptk-x86 run --wine <runner>/wine --prefix <runner>/prefix --no-cache --timeout 45 --log-dir <case> -- <Z: PE> dxil` 串行运行，验层追加 `--debug-metal`。各日志及指纹记录 core `f689f5e7`、Unix `ec25847d` 和 DXC `0689e2fe`。临时启动脚本首轮因 macOS Bash 空数组展开提前退出，下列记录为修正后实际加载 PE 的运行。
- `d3d12_alias_enhanced`（PE `479cec2a`）的两个同址 placed RT 通过增强型 texture barrier 后，16 × 16 像素全部为预期绿色。默认和 Metal API Validation 都退出 0。reserved buffer 子项打印 `no reserved resources`。`d3d12_alias_chain`（`7b90531c`）因 `TiledResourcesTier` 未提供而以 77 跳过，当前能力路径需要 Apple9 placement sparse。原始记录：[同址 RT](build/dxil-mainline-20261123/runner.kqlFd6/logs/alias_enhanced.default.EMLRQn/run.log)、[Metal 验层](build/dxil-mainline-20261123/runner.kqlFd6/logs/alias_enhanced.validation.nOGQk3/run.log)、[tiled 跳过](build/dxil-mainline-20261123/runner.kqlFd6/logs/alias_chain.default.TJXWga/run.log)。
- `d3d12_barrier`（`99da96de`）用两个 draw 检查像素阶段 UAV 写入对后续顶点阶段的可见性，传统与增强型各 16 个像素均正确，退出 0。[UAV barrier](build/dxil-mainline-20261123/runner.kqlFd6/logs/barrier.default.M0XJlu/run.log)
- `d3d12_queue_turns`（`b580f3ff`）在 direct 队列拷入、compute 队列计算和 direct 队列拷出之间交替 `Wait` / `Signal`，CPU 保持两帧滞后。1500 帧逐值核对零错误，测试报告最长单帧 CPU 等待 52 ms，退出 0。[队列 fence](build/dxil-mainline-20261123/runner.kqlFd6/logs/queue_turns.default.MvhgZe/run.log)

### 2026-11-23 P0 DXIL Bindless 描述符

- 引擎验证分支 `test/dxil-bindless-20261123` 固定于 `3b023c5`。构建目标为 `ninja -C build/dxil-mainline-20261123/build -j 4 tests/d3d12/d3d12_heap.exe`。在 RX 6750 GRE 上用隔离 Wine/prefix 执行 `gptk-x86 run --wine <runner>/wine --prefix <runner>/prefix --no-cache --timeout 45 --log-dir <case> -- 'Z:\…\pe\d3d12_heap.exe' dxil`，实际退出 0。
- SM 6.6 统一描述符堆索引 9/9，核对 CBV、typed/structured/raw 缓冲、比较采样和 UAV counter。`NonUniformResourceIndex` 的 36 组变体全部通过，覆盖 3 轮堆切换、两种 UAV 一致性声明、3 种索引旋转、直接和间接 dispatch。逐字核对结果及 UAV 内容，也验证了 command list 关闭后的 volatile 描述符替换。
- Wine 与 dyld 日志确认实际加载候选 `d3d12core.dll`（`f689f5e7`）、`winemetal.so`（`ec25847d`）、测试 PE（`5c7327df`）和 `dxcompiler.dll`（`0689e2fe`）。完整 SHA-256、3 份 shader 转储、退出码和运行日志位于 [p0-bindless.Cl8Uxi](build/dxil-mainline-20261123/runner.kqlFd6/logs/p0-bindless.Cl8Uxi)。本轮验证描述符正确性，驻留 CPU 开销待测。

### 2026-11-23：P0 DXIL 代表性正例

- 基于引擎 `3b023c5` 开 `test/dxil-p0-positive-20261123`，复用原有测试，未改运行时代码。`ninja -C build/dxil-mainline-20261123/build -j 4 tests/d3d12/d3d12_{half,view_threads,atomic64}.exe` 构建成功。实机使用上一节点的隔离候选、DXC、`Z:` 路径，每例 `--no-cache --timeout 45`；`runner.kqlFd6/logs/p0-dxil.I0l4ry/` 保留运行日志、退出码、shader 转储和指纹核验。
- `d3d12_view_threads.exe dxil`：SM 6.0 非一致描述符表索引，纹理/缓冲视图的多线程创建和 StructuredBuffer 写入，零错误。
- `d3d12_half.exe dxil`：SM 6.2 的原生 `float16_t`、`int16_t`、`uint16_t`，覆盖常量、结构化与原始缓冲、纹理及图形输出，零失配。
- `d3d12_atomic64.exe dxil`：SM 6.6 的 16,384 线程争用正例，核对缓冲、纹理和 groupshared 原子操作的返回值及最终值，通过。与 Wave 正例一并构成 P0 代表性证据，不外推为整个 SM 6.6 已通过；像素 helper 失配单列。

### 2026-11-23：DXIL 上游同步与实机对照

- **隔离合并**：引擎 `integrate/dxil-upstream-20261123` 提交 `3b023c5`，父项 `786cd97`、`11e77a8`。Meson/Ninja `debugoptimized` 构建通过；`meson test -C build/dxil-mainline-20261123/build --timeout-multiplier 0.5 --print-errorlogs host_format` 通过 1/1。
- **启动**：旧批次用 POSIX 路径停在 Wine `ShellExecuteEx`，未加载测试 PE；换显式 `Z:` 路径成功。隔离 `HOME`、`TMPDIR`、Wine/prefix，`gptk-x86 run --wine <wine> --prefix <prefix> --no-cache --timeout 45 --log-dir <log> -- <Windows PE 路径> [dxil]`。
- **回读**：`build/dxil-mainline-20261123/runner.kqlFd6/runtime-sha256.txt` 记录 core `f689f5e7`、Unix 模块 `ec25847d`、DXC `0689e2fe`。日志确认加载隔离模块；Wave (`logs/wave-winpath.XCtK1O`) 32 lanes 零失配，Indirect (`logs/indirect-winpath.eQ1icL`) 8 slots 零失配，MetalFX (`logs/metalfx-winpath.nM0yC7`，`--metalfx`) 零错误。MetalFX 不覆盖可选 NGX 或所有非常规输入。
- **SM 6.6 未通过**：候选 `logs/sm66-winpath.XRNTne` 与 `786cd97` 对照 `sm66-baseline.GW02CM` 同一 PE、相同 DXIL 转储（`diff -qr` 无差异），均退出 1。32 lane 计算无失配；像素 `(1,1)` 的 helper mask 为 `0x1`，期望 `0xe`。并非此次合并新增；尚未从本次对照确认驱动或编译器根因。
- **L1 前置**：官方样例固定 `68a2b1e97f71642924e74c7757ca21756ad221b5`，已检出 DynamicIndexing、ExecuteIndirect、Multithreading 和相应资产。三个 x64 工程用 DXC SM 6.0；依赖 Windows SDK、Visual C++ MSBuild targets、Agility `1.618.3`、DXC `1.8.2505.32`、PIX `1.0.240308001`。隔离环境未找到所需 C++ 工具链；未生成官方样例 PE 或验证画面。未改正式安装、Steam 或旧缓存。

### 2026-11-23：M2 止损收口与 DXIL 路线切换

- **稳定基线**：引擎 `close/m2-verified` 固定于 `786cd97`，包含已验证的签名、投影、向量布局及邻接对齐提交。既有真实回读和验层证据见下文对应检查点；M2 止损收口不等于整体验收。
- **未合入**：`fix/m2b-varying-budget-pso` 隔离工作树中的两处未提交改动保留；候选 `budget.CessTC/matrix.log` 只记录 DXBC 19 项和 DXIL 无缓存 4 项。没有把预算候选或缓存行为记为通过，不再扩充 M2 矩阵。
- **版本对齐**：根仓库 `f710375` 跟踪原有启动器；`f23f43f` 只将工具缓存版本从 `129` 改为 `130`，与引擎 `close/m2-verified` 的 `airconv_public.h` 一致。`/usr/bin/python3 tools/gptk-x86/gptk-x86 cache status --cache-dir <隔离目录> --json` 退出 `0` 并报告 `130`。未调用清理、安装或发布操作。
- **上游评估**：经配置代理 fetch `dttdrv/mullion` `main` 到 `upstream/main`，得到 `11e77a8`。`git rev-list --left-right --count 786cd97...upstream/main` 为 `10 / 7`。`git merge-tree --write-tree --name-only 786cd97 upstream/main` 报一处 `tests/d3d12/d3d12_metalfx.cpp` 冲突：本地变量改名被上游等价改名覆盖。隔离分支 `integrate/dxil-upstream-20261123` 使用上游测试文件解决冲突；4 文件暂存差异通过 `git diff --cached --check`。这是合入评估，不表示上游运行时已验收。
- **下一验收**：已建立 L1 微软标准样例到 L4 商业应用的分层。先在隔离候选复用 `d3d12_wave`、`d3d12_sm66`、`d3d12_indirect` 的正例以及 MetalFX 同步回归；微软 DynamicIndexing 原样验证 SM 5.1 的 API 行为，不算 DXIL 验收。未改正式 CrossOver、Steam、旧缓存或原引擎工作树。

### Phase 0 (Started: 2026-11-22)
#### Pre-Bootstrap Environment Probe (Verified)
- **System**: macOS `26.7.2` (`Build 25G332`), Darwin `25.6.0`, `x86_64`, CPU `13th Gen Intel(R) Core(TM) i5-13490F`.
- **GPU**: `AMD Radeon RX 6750 GRE` (Vendor `0x1002`, Device `0x73df`, 12 GB VRAM, `AMDRadeonX6000MTLDriver` / `GFX10_MtlDevice`).
- **Metal Capabilities Verified via Swift/Metal Probe**:
  - Families: `mac2`, `common1`, `common2`, `common3`, `metal3` (`apple*` = false, `metal4` = false).
  - `hasUnifiedMemory` = `false`; `argumentBuffersSupport` = `1` (Tier 2, `2048` samplers); `readWriteTextureSupport` = `2`.
  - Supported: Metal 3.1/3.2 MSL, GPU VA (`gpuAddress`) + `useResource`, ROV (`raster_order_group`), Mesh Shaders, VRS (`supportsRasterizationRateMap`), Render/Compute ICBs, Compute Ray Tracing (`supportsRaytracing=true`, `supportsRaytracingFromRender=false`), Barycentrics, `MTLBinaryArchive`, `MTLFXSpatialScaler`, `MTFXTemporalScaler`, counter sampling at Draw/Dispatch/Blit boundaries.
  - Known AMDGPU Blockers Verified on Live Hardware:
    - `makeResidencySet` returns `nil` (`nilError`).
    - `MTLHeap` placement with `MTLStorageModeShared` aborts (`Heap Descriptor Validation: Shared storage mode disallowed`); `MTLStorageModePrivate` succeeds.
    - `supportsPlacementSparse` responds `YES` via `_MTLDevice` but throws `NSInvalidArgumentException` (`unrecognized selector` on `GFX10_MtlDevice`).
    - 64-bit `atomic_fetch_max_explicit` on `device atomic_ulong*` fails MSL 3.1 compilation.
- **Installed Local Software**: Xcode `26.6` (`17F113`, `MacOSX26.5.sdk`), CMake `4.4.4`, Ninja `1.13.2`, CrossOver `26.3.0`.
- **Network**: Clash HTTP/HTTPS proxy at `http://127.0.0.1:7890` verified (`HTTP/2 200` to `api.github.com`).

#### Phase 0 Completed Deliverables (Verified)
- **Repositories Cloned**:
  - `engine/mullion`: `dttdrv/mullion` (local branch `x86-d3dmetal`, commit `574d397a136fc1ea1257fc2f82d9bb1c1fd9b25c`, submodules initialized; `include/native/directx/d3d11.h` present).
  - Reference repos under `refs/`: `macos-amd-dx12-research`, `m1-gpu-translation-notes`, `d3d12-metal`.
- **Self-Contained `x86_64` Toolchains Built & Verified**:
  - `toolchains/venv/bin/meson`: Meson `1.10.0` (isolated venv used after `brew install meson` failed on `/usr/local/libexec` permissions).
  - Xcode `MetalToolchain 17F109`: `xcrun -sdk macosx metal --version` -> `Apple metal version 32023.883`, `metallib` present.
  - `toolchains/wine/`: `3Shain/wine` `v8.16-3shain` (`bin/winebuild`, `lib/wine/x86_64-unix/{winemac.so,ntdll.so}`, `lib/wine/x86_64-windows/libwinecrt0.a`).
  - `toolchains/llvm-mingw-20260908-ucrt-macos-universal/`: `x86_64-w64-mingw32-g++` Clang `23.1.1`, `dxcapi.h`, `libd3d12.a`.
  - `toolchains/llvm-darwin/`: zero-target `llvmorg-15.0.7` static build (`libLLVMCore.a` verified `Non-fat file ... is architecture: x86_64`, `include/llvm/IR/Module.h` present).

### Phase 1 (Completed: 2026-11-22)
- **Full Technical Audit**: Documented in [`docs/PHASE1_AUDIT.md`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/docs/PHASE1_AUDIT.md) (hardware probes, native Metal probe suite behavior, file-and-line Phase 2 port matrix, baseline build & host test outputs).
- **Unmodified Baseline `x86_64` Build (`engine/mullion/build-x86_64`)**:
  - With `-Denable_tests=true`, `meson setup` configured 544 targets (`exit 0`), and compilation stopped only on upstream test file `tests/d3d12/d3d12_metalfx.cpp:388:13` (`redefinition of 'rejected'`).
  - With `-Denable_tests=false`, full runtime compiled, ran `winebuild --builtin`, and installed cleanly (`exit 0`) to `build/install-baseline/`:
    - `x86_64-windows/{winemetal,dxgi,d3d11,d3d10core,d3d12,d3d12core,nvapi64,nvngx}.dll` (`PE32+ executable (DLL) (GUI) x86-64, for MS Windows`)
    - `x86_64-unix/winemetal.so` (`Mach-O 64-bit dynamically linked shared library x86_64`)
    - `engine/mullion/build-x86_64/src/airconv/darwin/airconv` (`Mach-O 64-bit executable x86_64`)
- **Fast `host` Test Suite Verification (`22` tests, excluding `host_tessellator`)**:
  - Result: **`18 OK`, `1 SKIP` (`host_dxbc_hash`: exit 77, no shader container dir), `3 FAIL` (`host_mutate`, `host_install`, `host_lock`)**.
  - All 14 active C/C++ runtime/airconv/shader-cache unit tests passed (`host_colorspace`, `host_geometry_budget`, `host_format`, `host_rc_self_move`, `host_private_data`, `host_denorm`, `host_readerio_frame`, `host_ray_dispatchers`, `host_parse_shared`, `host_coherent_version`, `host_pixel_input_declarations`, `host_shader_store`, `host_texel_forms`, `host_sha1`).
  - The 3 Python failures were non-runtime test-harness / x86 host assumptions (`mutate.py` CPU brand regex splitting on `Intel(R)`, `install.py` detecting host `/Applications/CrossOver.app`, `lock.py` child `SIGTERM` waiting-mark race).

### Phase 2 (Completed: 2026-11-22)
- **Modified Files in `engine/mullion` (branch `x86-d3dmetal`, `16` tracked files)**:
  - `winemetal` ([`winemetal.h`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/winemetal/winemetal.h), [`Metal.hpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/winemetal/Metal.hpp), [`winemetal_thunks.c`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/winemetal/winemetal_thunks.c), [`winemetal_unix.c`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/winemetal/unix/winemetal_unix.c)):
    - Added MRC `MullionResidencySnapshot` + `MullionFallbackResidencySet` (gated `newResidencySetWithDescriptor:error:` on `MTLGPUFamilyApple7` so `MTLDebugDevice` never asserts under `MTL_DEBUG_LAYER=1`, refreshes dirty snapshots in `copySnapshot`, clears stale snapshots on removal, and binds batched `useHeaps:count:` / `useResources:count:usage:stages:` across all 4 Metal 3 encoder creation sites).
    - Guarded `[device supportsPlacementSparse]` on `MTLGPUFamilyApple9`, zero `placementSparsePageSize` / `maxCompatiblePlacementSparsePageSize`, and `setShouldMaximizeConcurrentCompilation` on non-Apple GPUs (macOS 16–26).
    - Added `gpuCoreCount` IORegistry fallback, `sync_managed_texture_for_readback` (`[blit synchronizeResource:]`) before `getBytes` on `.managed` textures, `Mac2` `probe_sampler_reduction`, `supportsRaytracing` / `supportsRaytracingFromRender` thunks, `.private` enforcement in `_MTLDevice_heapTextureSizeAndAlign` on `!hasUnifiedMemory`, and `(int64_t)size < 0` underflow clamping in `_MTLDevice_currentAllocatedSize`.
  - Non-UMA D3D12 / DXGI ([`d3d12_device.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/d3d12/d3d12_device.cpp), [`d3d12_heap.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/d3d12/d3d12_heap.cpp), [`d3d12_buffer.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/d3d12/d3d12_buffer.cpp), [`d3d12_texture.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/d3d12/d3d12_texture.cpp), [`dxgi_adapter.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/dxgi/dxgi_adapter.cpp), [`mullion_memory.hpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/mullion/mullion_memory.hpp)):
    - Implemented non-UMA adapter reporting (`UMA = FALSE`, `GPUUploadHeapSupported`, L1/L0 memory pools, non-zero `DXGI_MEMORY_SEGMENT_GROUP_NON_LOCAL`), `VirtualAlloc` discrete CPU-visible heaps (`NoCopy` buffers), `.private` discrete placement heaps, rejection of CPU-visible Depth/Stencil & MSAA textures on `!hasUnifiedMemory` (`E_INVALIDARG`), `RaytracingTier` (`TIER_1_0` compute RT), `d3d12.allowFeatureLevel12WithoutSparse`, `SamplerFeedback` format/tier alignment, and overflow-safe `memory::Admit` handling invalid `~(uint64_t)0` allocation queries cleanly.
  - Format, Guard & Portability Fixes ([`mullion_format.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/mullion/mullion_format.cpp), [`mullion_device.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/mullion/mullion_device.cpp), [`mullion_context.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/mullion/mullion_context.cpp), [`d3d11.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/d3d11/d3d11.cpp), [`d3d12_metalfx.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/tests/d3d12/d3d12_metalfx.cpp), [`mutate.py`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/tests/host/mutate.py)):
    - Fixed `Mac2` duplicate `R32Uint` -> `R32Sint`, gated Apple-only 16-bit packed formats (`B5G6R5`/`B5G5R5A1`/`B4G4R4A4`/`A4B4G4R4`), extended `Mac2` 256 KB visibility buffer & D3D11 `FL 11_1`, and fixed Clang 23 & Intel CPU regex test portability.
- **Build, Toolchains & Host Test Verification**:
  - Full `-Denable_tests=true` Ninja build (`1096` targets) + `meson install` to [`build/install-x86/`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/install-x86) exited `0`; `airconv --help` exited `0`.
  - Fast `host` suite (`22` tests excluding `host_tessellator`): `18 OK, 1 SKIP (host_dxbc_hash), 3 FAIL` without `venv` in `PATH`, and `host_mutate` re-verified `1/1 OK` (`19.08s`) with `toolchains/venv/bin` in `PATH` (`host_lock` pre-existing timing race, `host_install` host CrossOver detection).
  - Official Microsoft DXC `v1.9.2609` (`dxcompiler.dll` + `dxil.dll`, PE32+ x86-64) staged in [`toolchains/dxc/`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/toolchains/dxc) for live DXIL shader execution.
- **Live AMD Radeon RX 6750 GRE GPU Verification (`build/test-cxwine`, zero CrossOver symlinks)**:
  - `d3d12_adapters.exe`: `EXIT=0` (`passed: 0 wrong results`)
  - `d3d12_features.exe`: `EXIT=0` (`passed: 0 mismatches over 95 formats`)
  - `d3d12_feature_queries.exe`: `EXIT=0` (`passed: 0 wrong results`)
  - `d3d12_placement.exe`: `EXIT=0` (`passed: 0 wrong results`)
  - `d3d12_compute.exe` (DXIL): `EXIT=0` (`passed: 0 mismatching components of 512`)
  - `d3d12_buffer_stores.exe` (DXIL): `EXIT=0` (`passed: 0 wrong results`)
  - `d3d12_format_values.exe` (DXIL): `EXIT=0` (`passed: 0 wrong results`)
  - **`MTL_DEBUG_LAYER=1`**: `d3d12_features.exe` (`EXIT=0`), `d3d12_compute.exe` (`EXIT=0`), and `d3d12_buffer_stores.exe` (`EXIT=0`) all passed with **zero Metal API Validation errors**.
  - **Host CrossOver Integrity**: `/Applications/CrossOver.app` restored and verified (`codesign --verify --deep --strict /Applications/CrossOver.app` exit `0`).

### Phase 3 (Completed: 2026-11-22)
- **Git Commit (`engine/mullion`, branch `x86-d3dmetal`)**: [`b93366de60d70d54c6e6a161d2b631acd57a7172`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion) (`20 files changed, 341 insertions(+), 72 deletions(-)`).
- **Phase 3B + 3C Implemented Fixes (`AMDRadeonX6000MTLDriver` / `!Apple7`)**:
  - **AIR / Shader & Cache Fixes** ([`airconv_public.h`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/airconv/airconv_public.h), [`dxil_converter.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/airconv/dxil_converter.cpp), [`air_signature.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/airconv/air_signature.cpp), [`mullion_command.metal`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/mullion/mullion_command.metal)):
    - Sanitized `addrspace(2)` and non-alphanumeric DXIL global variable names; routed float `simd_prefix_exclusive_sum` to the wave loop fallback when `!air.HasAtomicMinMax64()`; bumped `AIRCONV_VERSION` `125` -> `126` to invalidate stale `.metallib` caches.
    - Completed `air.patch` 4-element metadata (`"air.patch_control_point", i32 0`); added `unpack_d24_unorm` (`precise::fma` residual) for D24S8 unpack/copy accuracy.
  - **Counter Sampling & Alignment Fixes** ([`winemetal_unix.c`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/winemetal/unix/winemetal_unix.c), [`mullion_diag.hpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/mullion/mullion_diag.hpp), [`d3d12_device.hpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/d3d12/d3d12_device.hpp), [`d3d12_device.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/d3d12/d3d12_device.cpp), [`d3d12_command_allocator.hpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/d3d12/d3d12_command_allocator.hpp), [`d3d12_command_list.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/d3d12/d3d12_command_list.cpp), [`d3d12_root_signature.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/d3d12/d3d12_root_signature.cpp)):
    - Added MRC `MullionPendingCounterSamples` boundary counter sampling fallback (`AtDrawBoundary` / `AtDispatchBoundary` / `AtBlitBoundary` + `endEncoding`) when stage-boundary sampling is unsupported; capped `TimestampSamples::Take` limit probe at `4096` (preventing 4 GB AMD allocations / timeouts).
    - Enforced `min_gpu_buffer_alignment = 32` on `!Apple7` in `AllocateGPUHeap`, `PopulateVertexBufferTable`, and `UploadQwords` (`kMaxUploadQwords = 68`).
  - **AMD Driver Workarounds & Gating** ([`d3d12_command_list.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/d3d12/d3d12_command_list.cpp), [`winemetal_unix.c`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/winemetal/unix/winemetal_unix.c), [`d3d12_command_allocator.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/d3d12/d3d12_command_allocator.cpp), [`d3d12_command_queue.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/d3d12/d3d12_command_queue.cpp), [`mullion_context.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/mullion/mullion_context.cpp), [`d3d12_pipeline_graphics.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/d3d12/d3d12_pipeline_graphics.cpp), [`d3d11_state_object.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/d3d11/d3d11_state_object.cpp), [`d3d11_shader.hpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/d3d11/d3d11_shader.hpp), [`d3d12_texture.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/d3d12/d3d12_texture.cpp), [`mullion_command.hpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/mullion/mullion_command.hpp), [`mullion_format.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/mullion/mullion_format.cpp)):
    - Emitted singular `setViewport:` / `setScissorRect:` when `num_viewports <= 1 && num_scissors <= 1` on `!Apple7` to avoid `AMDRadeonX6000MTLDriver` multi-scissor full-RT shadow cache bug (`d3d12_draws`).
    - Split compute indirect resolver and `executeCommandsInBufferIndirect` across separate `MTLComputeCommandEncoder` passes (`MTLFence`-ordered) on `!Apple7` (`d3d12_indirect`).
    - Replaced MetalFX `MTLFence` sync with `MTLSharedEvent`/`barrierOnQueue` signal+wait barriers in D3D12 `Upscale` and D3D11 `SpatialUpscale`/`TemporalUpscale` (`d3d12_metalfx`, `d3d11_metalfx`), plus `MTLMatrixLayoutColumnMajor` default and `TemporalScaler` scale clamping.
    - Gated hardware `alphaToCoverageEnabled` on `WMTGPUFamilyApple7` so Mullion emits its shader A2C epilogue (`d3d12_sample_mask`), gated `ShaderBlend` / `OutputMergerLogicOp` / `VRS` / discrete DS-MSAA `CpuInvisible` placement cleanly, and enabled FL12 without sparse/LogicOp.
- **63-Test Win32/Wine Sweep Progression (`AMD Radeon RX 6750 GRE`, `build/test-cxwine`)**:
  - Phase 3A Baseline: **`31 PASS, 3 SKIP, 27 FAIL, 0 CRASH, 2 TIMEOUT`**
  - Phase 3B (`phase3b_results.json`): **`35 PASS, 3 SKIP, 23 FAIL, 0 CRASH, 2 TIMEOUT`** (+4 gained: `d3d12_depth_formats`, `d3d12_depth_copy`, `d3d12_mesh`, `d3d12_tessellation`)
  - Phase 3C Sweep (`phase3c_results.json`): **`44 PASS` by exit code (`43` genuine + `dxgi_adapter` 23/24 checks; standalone rerun `dxgi_adapter.exe` returned `rc=1` due to hardcoded `wcsstr(desc.Description, L"Apple")` test check), `3 SKIP`, `16 FAIL`, `0 CRASH`, `0 TIMEOUT`**.
  - Final Staged Build Sanity Verification (`task-2159` & `task-2163`, all **`rc=0`** on clean committed source):
    - `d3d12_draws`, `d3d12_indirect`, `d3d12_metalfx`, `d3d11_metalfx`, `d3d12_queries`, `d3d12_sample_mask`, `d3d12_wave_float`, `d3d12_custom_readback`, `d3d12_heap`, `d3d12_tessellation`, `d3d12_geometry`.
- **`MTL_DEBUG_LAYER=1` Audit**: Verified **zero Metal API validation errors** and **`rc=0`** across `d3d12_draws`, `d3d12_indirect`, `d3d12_metalfx`, `d3d11_metalfx`, `d3d12_queries`, and `d3d12_sample_mask`.
- **Alloy Cross-Checks (`build/alloy-tests`, final build `rc=0`)**:
  - `hello_triangle.exe --selftest`: **`158.7 fps`, `selftest PASS`** (`rc=0`).
  - `hello_samples.exe texture --frames 120`: **`1748 texels checked (874 black, 874 white), 0 wrong`, `PASS (120 frames)`** (`rc=0`).
  - `hello_samples.exe constbuffers --frames 120`: **`offset 0.600, centroid (85,84,86)`, `PASS (120 frames)`** (`rc=0`).
- **Remaining 3 SKIP & Non-Pass Categorization (`AMD Radeon RX 6750 GRE`)**:
  - **`SKIP` (`3`)**: `d3d12_logic` (OutputMergerLogicOp gated on `Apple7`), `d3d12_alias_chain`, `d3d12_alias_submissions` (placed sparse unsupported).
  - **Upstream Test/Apple-GPU Assumptions (`5`)**: `dxgi/dxgi_adapter` (23/24 pass; expects `"Apple"` name), `d3d12_depthbounds` (cases 0–20 pass; case 21 needs `ConservativeRasterizationTier`), `d3d12_vrs` (expects `reportEmulatedFeatures=true`), `d3d12_raytracing` (expects Tier 1.1; GPU supports Tier 1.0 compute RT), `d3d12_archive_memory` (RSS growth heuristic >2x archive size on AMD), plus `d3d11/d3d11_depth_stencil` (Wine `d3dcompiler_47.dll` fails `SV_DepthLessEqual` `E5013`).
  - **Hardware / Driver Numerics & Presentation (`5`)**: `d3d12_blending` (AMD hardware `-0.0` canonicalized to `+0.0`), `d3d12_clear_values` (`224` vs `224.61` sRGB clear truncation), `d3d12_depth_stencil` (`D24_UNORM_S8_UINT` emulated equality boundary on `0x400000`), `d3d12_atomic64_fallback` (`aliased_add` lock contention), `dxgi/dxgi_present` (missing vblank QPC on frame statistics).
  - **AMD Metal Driver / `MTLCompilerService` Mesh & GS Emulation Limits (`6`)**: `d3d12_mesh` (GPU timeout in indirect-mesh sequence without `MULLION_D3D12_GPU_ERRORS=1`, passes 3/3 with `MULLION_D3D12_GPU_ERRORS=1`), `d3d12_mesh_groups`, `d3d12_streamout`, `d3d11/d3d11_formats` (`XPC_ERROR_CONNECTION_INTERRUPTED`), `d3d10/d3d10_draw` (streamout DrawAuto zeros), `d3d12_rayquery` (`supportsRaytracingFromRender == false`).
- **Host CrossOver & Symlink Integrity**: Verified zero symlinks into `/Applications/CrossOver.app` and `codesign --verify --deep --strict /Applications/CrossOver.app` exited `0`.

### Phase 4 (Completed: 2026-11-22)
- **Engine Compatibility Patch (`engine/mullion`, branch `x86-d3dmetal`, commit `0809b6044ead7fbe8a5d74d0b6cd3fd7dc98a03b`)**:
  - [`dxgi.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/dxgi/dxgi.cpp) & [`nvapi.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/nvapi/nvapi.cpp): Added `D3DM_ENABLE_METALFX` fallback when `MULLION_ENABLE_NVEXT` is unset.
  - [`d3d12_device.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/d3d12/d3d12_device.cpp): Added `D3DM_SUPPORT_DXR=0` fallback when `MULLION_D3D12_RAYTRACING` is unset (`D3D12_RAYTRACING_TIER_NOT_SUPPORTED`).
  - Rebuilt with `ninja -C engine/mullion/build-x86_64` and installed cleanly into [`build/install-x86`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/install-x86).
- **CrossOver 26.3 `cxcompatdb.so` Discovery (`set_graphics_backend`)**:
  - Inspected `/Applications/CrossOver.app/Contents/SharedSupport/CrossOver/lib/wine/x86_64-unix/cxcompatdb.so`: `d3dmetal` and `dxmt` reject native Intel `x86_64` (`sysctl.proc_translated == 0`) and fall back to `wined3d`; `dxvk` has no Rosetta check and prepends `$CX_ROOT/lib/dxvk` then `$CX_ROOT/lib/vkd3d-proton`.
- **GPTK-x86 Tooling, Native Probe & Packaging Deliverables**:
  - [`gptk_x86_doctor.m`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/tools/gptk-x86/src/gptk_x86_doctor.m) -> compiled [`gptk-x86-doctor`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/tools/gptk-x86/bin/gptk-x86-doctor) (`-Wall -Wextra -Werror`, native x86_64 ObjC/ARC, guards `newResidencySetWithDescriptor:` on `Apple7` and `supportsPlacementSparse` on `Apple9`).
  - [`gptk-x86`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/tools/gptk-x86/gptk-x86) CLI (`doctor`, `install`, `uninstall`, `status`, `run`, `cache status/clean/export/import`, lossless `cxbottle.conf` editor, CrossOver bundle write guard) + [`gameportingtoolkit-x86`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/tools/gptk-x86/gameportingtoolkit-x86).
  - [`package-release.sh`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/tools/package-release.sh) & [`GPTK_X86_GUIDE.md`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/docs/GPTK_X86_GUIDE.md).
  - Generated release bundle: `build/dist/D3DMetal-x86-v0.5-alpha.4-87-g0809b60-macos-x86_64.tar.gz` (SHA-256: `e28eba0071ca571f3785d0d9fb50b8cb718854bffbc1ccad4e3b7b320d3907bc`).
- **End-to-End Verification (`AMD Radeon RX 6750 GRE`, macOS `26.7.2`)**:
  - `gptk-x86 doctor` & `gptk-x86-doctor --json` & `MTL_DEBUG_LAYER=1 gptk-x86-doctor`: all exited `0` (reported RX 6750 GRE `0x1002:0x73df`, `Mac2`, `Metal3`, non-UMA, `Tier 1.0 (Compute)` DXR, MetalFX Spatial+Temporal, `MTLBinaryArchive` OK).
  - Safety guard: `gptk-x86 install --wine /Applications/CrossOver.app/...` refused with exit `1`.
  - Real CrossOver 26.3 `bin/wine` isolated bottle (`gptk_e2e` + `CX_ROOT` overlay):
    - `d3d12_draws.exe` -> `rc=0` (`passed:0 wrong values over4 views and6 draws`)
    - `d3d12_metalfx.exe` -> `rc=0` (`passed:0 wrong results`, `Vendor extension enabled: NVEXT`)
    - `hello_triangle.exe --selftest` with `MTL_HUD_ENABLED=1` -> `rc=0` (`144.1 fps`, `selftestPASS`, `libMTLHud` active)
    - Verified `shaders_310.v126.db` + `pipelines_310_v126_{0,1,2}.metallib` populated in custom `--cache-dir`, and `uninstall --crossover` restored original `cxbottle.conf` byte-for-byte (SHA-256 `5cfe43a3...`).
  - Standard Wine root/prefix E2E & Apple GPTK fallbacks:
    - `install --wine --prefix`, `status --wine`, `run --wine` (`d3d12_draws.exe` `rc=0`), `D3DM_ENABLE_METALFX=1` (`NVEXT` enabled, `d3d12_metalfx.exe` `rc=0`), `D3DM_SUPPORT_DXR=0` (`d3d12_raytracing.exe` reported `tier0`), `gameportingtoolkit-x86 --dry-run` (`rc=0`), `uninstall --wine` (restored `dxgi.dll` SHA-256 `43adf30f...`).
  - `gptk-x86 cache` round-trip: `status` -> `export` (`16.31 KiB`) -> `clean --all` -> `import` restored `.db` + `.metallib` cleanly.
  - Standalone tarball unpack verification: all 15 files passed `shasum -a 256 -c SHA256SUMS.txt`; unpacked `bin/gptk-x86 doctor` exited `0`.
  - CrossOver integrity after cleanup: `codesign --verify --deep --strict /Applications/CrossOver.app` exited `0`.

### Phase 5 (Completed: 2026-11-22)
- **Residency Optimization & Performance Profiling (`engine/mullion`, branch `x86-d3dmetal`, commit `b84266ff46dfc8cffaf8ee802dde49d37fa2c7b6`)**:
  - [`winemetal_unix.c`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/winemetal/unix/winemetal_unix.c), [`winemetal.h`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/winemetal/winemetal.h), [`winemetal_thunks.h`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/winemetal/winemetal_thunks.h), [`winemetal_thunks.c`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/winemetal/winemetal_thunks.c), [`Metal.hpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/winemetal/Metal.hpp):
    - Implemented `classify_mtl_allocation` class cache, generation-tracked `MullionFallbackResidencySet`, `MullionQueueResidencyState` with 64-slot `(cmdbuf_ptr, applied_gen)` command-buffer residency deduplication + `clear_cmdbuf_fallback_residency` on `commandBuffer` / `commit` (opt-out: `MULLION_RESIDENCY_PER_ENCODER=1`), `WMTGetFallbackResidencyStats`, and atomic `pending_counter_samples_active` fast guard in `_MTLCommandEncoder_endEncoding`.
  - Native AMD RX 6750 GRE Metal probes proved `MTLIOAccelCommandBuffer` pins `useResources:` command-buffer-wide (`8.0×` wall / `10.2×` encode / `13.0×` under `MTL_DEBUG_LAYER=1` for 1,033 resources across 32 encoders), while a `7.86M`-pixel hazard test (`7,864,320` bad pixels without fences) confirmed `MTLFence` cross-encoder barriers are strictly mandatory on untracked AMD RDNA2 resources.
  - Microbenchmarks ([`d3d12_overhead_bench.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/tools/bench/d3d12_overhead_bench.cpp) -> `build/bench/d3d12_overhead_bench.exe`, `build/test-cxwine` + `build/test-prefix`, see [`PHASE5_BENCHMARKS.md`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/docs/PHASE5_BENCHMARKS.md)):
    - `residency_passes` (53 res, 2,560 encoders): BEFORE `122.466 ms` -> AFTER `PER_ENCODER=1` `140.661 ms` -> AFTER once-per-cmdbuf **`121.427 ms`** (`1.16×` vs `PER_ENCODER=1`; Stock CrossOver `vkd3d+MoltenVK` `46.889 ms`).
    - `residency_heavy` (536 res, 2,560 encoders): `PER_ENCODER=1` `276.415 ms` -> once-per-cmdbuf **`148.505 ms`** (**`1.86×`** speedup; 53→536 resource delta reduced `+135.75 ms` -> `+27.08 ms`).
    - `draw_calls` (120,000 draws): BEFORE `55.117 ms` -> AFTER **`46.754 ms`** (`2,566,625.3 draws/s`, `-15.2%`, faster than Stock CrossOver `52.351 ms`).
    - `pso_compile` (16 PSOs): AFTER `NoCache=38.646 ms`, `Populate=19.820 ms`, `Warm1=18.424 ms`, **`Warm2=6.351 ms`** (`0.397 ms/pso`).
    - Alloy: `hello_triangle --selftest` improved **`144.9 fps` -> `148.8 fps`** (Stock CrossOver `149.4 fps`); `hello_samples constbuffers` & `texture` (`1748` texels, `0` wrong) **PASS**.
- **Release Extended Metal Performance HUD**:
  - Updated [`mullion_info.hpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/mullion/mullion_info.hpp), [`mullion_info.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/mullion/mullion_info.cpp), [`mullion_hud_state.hpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/mullion/mullion_hud_state.hpp), [`mullion_hud_state.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/mullion/mullion_hud_state.cpp), [`d3d12_device.hpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/d3d12/d3d12_device.hpp), [`d3d12_command_queue.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/d3d12/d3d12_command_queue.cpp), [`d3d12_swapchain.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/d3d12/d3d12_swapchain.cpp), and [`d3d11_swapchain.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/d3d11/d3d11_swapchain.cpp).
  - Verified live `MTL_HUD_ENABLED=1 MULLION_HUD_LOG=1` output: `HUD[D3DMetal-x86 | D3D12 FL_12_1 | Metal 3]: FPS: 157.2 (6.36 ms) | GPU: 0.02 ms || VRAM: 38/12272 MB (Non-UMA) | PSO: 1H/0M || Res: Batched(7R/0H) | MetalFX: Ready | DXR: T1.0`, `D3DM_SUPPORT_DXR=0` switching to `DXR: Off`, `MULLION_HUD_EXTENDED=0` emitting `0` lines, and `MTL_DEBUG_LAYER=1 MTL_HUD_ENABLED=1` exiting `0` with zero validation errors.
- **`GPTK-x86 Patcher.app` & CLI Enhancements**:
  - Extended [`gptk-x86`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/tools/gptk-x86/gptk-x86) (`bottles [--json]`, `../runtime` auto-discovery, full ON/OFF toggle pairs on `install` and `run`, plus CrossOver `--native-vcruntime`/`--no-native-vcruntime` `HKCU\Software\Wine\DllOverrides` fix for UE5 VC++ 2015–2022 redist checks such as *Phantom Blade Zero*, verified compatible with macOS `/usr/bin/python3` 3.9.6).
  - Built SwiftUI app [`apps/GPTK-x86-Patcher/`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/apps/GPTK-x86-Patcher/Package.swift), icon generator [`make-app-icon.swift`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/tools/make-app-icon.swift), and bundler [`build-app.sh`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/tools/build-app.sh) + [`package-release.sh`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/tools/package-release.sh) with inside-out `adhoc` signing (`codesign -s -` across `gptk-x86-doctor`, `winemetal.so`, and `.app` bundle), adding [`Localization.swift`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/apps/GPTK-x86-Patcher/Sources/GPTKx86Patcher/Localization.swift) for full `简体中文` / `English` dual-language UI and zero-overflow fixed-sidebar / wrapping switch layouts, plus the `Prefer Native VC++ 2015–2022 Runtime` bottle toggle in [`BottlesView.swift`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/apps/GPTK-x86-Patcher/Sources/GPTKx86Patcher/BottlesView.swift).
  - Final Release Bundles (`v0.5-alpha.4-88-gb84266f`):
    - `build/dist/D3DMetal-x86-v0.5-alpha.4-88-gb84266f-macos-x86_64.tar.gz` (SHA-256: `d1bb2a38b72826807c94101e1dc81fd5b3d66602697d1600e12984f86a6f9816`, `Signature=adhoc` on `gptk-x86-doctor` & `winemetal.so`, 15/15 `SHA256SUMS.txt` OK).
    - `build/dist/GPTK-x86 Patcher.app` & `build/dist/GPTK-x86-Patcher-v0.5-alpha.4-88-gb84266f-macos-x86_64.zip` (SHA-256: `a458564509bb7e6295ae648a46a5f807534917fc44084b3b76ebf838b48ef571`, `Signature=adhoc` on outer `.app` + inner `gptk-x86-doctor` & `winemetal.so`, `codesign --verify --deep --strict` `rc=0`, `Mach-O 64-bit executable x86_64`).
  - Final E2E & Regression Verification:
    - Embedded CLI `doctor` & `bottles --json` resolved `Contents/Resources/runtime` with `GPTK_X86_RUNTIME_DIR` unset (`rc=0`); inside-out `codesign -dvv` confirmed `Signature=adhoc` on outer `.app`, `Contents/Resources/bin/gptk-x86-doctor`, `Contents/Resources/runtime/x86_64-unix/winemetal.so`, and tarball Mach-O binaries; live GUI launch smoke tests passed in both `zh-Hans` (`简体中文`) and `en` (`alive=True`); disposable `/tmp` CrossOver bottle round-trip verified stopped & live `--native-vcruntime` / `--no-native-vcruntime` (`reg query` + `user.reg` flush) and clean uninstall; `MTL_DEBUG_LAYER=1` passed (`rc=0`) across D3D12/D3D11/Alloy tests; full regression sweep (`10/10` tests) exited `0`; `/Applications/CrossOver.app` `codesign --verify --deep --strict` exited `0` (user's `Steam` and `通用软件容器` bottles left untouched).


## 2026-11-23 02:09 +0800 · Phase 5 follow-up（《影之刃零》场景黑屏）

- **候选 shader 修复与对照**：在 RX 6750 GRE / `AMDRadeonX6000MTLDriver` 实机上完成已发布 v126 与候选 v128 的对照。独立像素探针确认 16×16 全覆盖像素中 `simd_is_helper_thread()` 错误返回 `true`，旧 DXIL 64 位像素原子锁因此跳过真实像素；候选新增 `SM50_SHADER_FLAG_NO_HELPER_QUERY`，默认仅对设备名精确为 `AMD Radeon RX 6750 GRE` 且无 Apple7 family 的设备启用。活动 lane 的 count、sum/prefix、mask 断言恢复通过；helper 标记和 waterfall 语义仍有剩余诊断失败，不能据此宣称所有 AMD/Intel GPU 已兼容。
- **缓存与构建**：`AIRCONV_VERSION` 已由正式版 `126` 提升到 `128`；执行 `/usr/local/bin/ninja -C engine/mullion/build-x86_64 -j 6`、Meson `install --no-rebuild`，并用 `tools/build-app.sh --runtime-dir "$PWD/build/install-x86" --candidate pbz-air128` 构建独立候选。候选包为 [`GPTK-x86 Patcher (pbz-air128).app`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/dist/GPTK-x86%20Patcher%20%28pbz-air128%29.app) 与 [`GPTK-x86-Patcher-v0.5-alpha.4-88-gb84266f-dirty-pbz-air128-macos-x86_64.zip`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/dist/GPTK-x86-Patcher-v0.5-alpha.4-88-gb84266f-dirty-pbz-air128-macos-x86_64.zip)。ZIP SHA-256：`c1e34f620204fd5fe381471e1729aa45dbd44feebf061a1f845de151f56a655b`。
- **签名与隔离验证**：`.app`、内置 `gptk-x86-doctor` 与 `winemetal.so` 均为 ad-hoc 签名；`codesign --verify --deep --strict` 通过，Mach-O 架构为 `x86_64`。系统 Python 3.9.6 下内置 doctor 自动发现候选运行时，`zh-Hans` 与 `en` GUI 启动烟测均通过。隔离 CrossOver 配置中完成安装、状态校验、卸载和原配置恢复，未修改 `/Applications/CrossOver.app`。
- **GPU 回归**：最终包中的 `d3d12_atomic64_pixels` 默认及 `MULLION_SHADER_CACHE=0 MTL_DEBUG_LAYER=1` 均 `EXIT=0` 且无错误；关闭新 flag 的 A/B 测试按预期重现 80 项错误、`EXIT=1`。`d3d12_ps_writes`、`d3d12_atomic64_parts`、`d3d12_visibility` 均通过；高争用计算原子在默认线程并发度仍不稳定，`MULLION_D3D12_THREADS_AT_ONCE=2048` 的诊断配置可通过，尚未作为默认修复。
- **真实 Steam 容器部署**：停用游戏/Wine 后归档旧 v126 覆盖层及 `cxbottle.conf`，再通过候选 CLI 安装到 `Steam` 容器。当前状态命令为 `/usr/bin/python3 tools/gptk-x86/gptk-x86 status --crossover Steam --json`，结果为 `installed=true`、`airconv_version=128`、`checksum_ok=true`、`CX_GRAPHICS_BACKEND=dxvk`；保留 HUD、DXR 关闭、msync、原生 VC++ 和 GPU 错误诊断，缓存/日志分别位于 `build/pbz-regression/live-pbz-cache` 与 `build/pbz-regression/live-pbz-log`。回滚归档位于 [`live-backup-v126`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/pbz-regression/live-backup-v126)。
- **当前结论/待办**：用户截图已确认游戏可进入画面但 3D 场景主体黑屏；候选已部署但尚未完成从 Steam 进入与原截图相同存档/位置的实机场景复测。因此像素 helper 查询缺陷是已验证的高可信根因线索，尚不能作为最终游戏修复结论。下一步只做同场景复测；若仍黑屏，保留 `live-pbz-log`、`live-pbz-cache`，重点检查 PSO/Metal 编译失败、设备丢失、可见性 pass 与 RenderThread/延迟编译阻塞。


## 2026-11-23 Phase 5 Follow-up：PBZ M0–M1

- **M0 源码与产物**：根仓库 `main` 初始化后无提交/暂存；引擎基于 `b84266ff46dfc8cffaf8ee802dde49d37fa2c7b6`，原有 10 个修改保留。可恢复差异 SHA-256 `640cca0a2aef62ff2bf05fcf70c5d2a408ee2b91c42db968e71ef529e31c65f8`，`git apply --reverse --check` 退出 0（仅检查）。正式 v126 和独立 v128 候选包指纹复核一致；`shasum -a 256 -c` 校验旧 v126 回滚文件，两项 `OK`。
- **M0 Steam 基线**：`/usr/bin/python3 -B tools/gptk-x86/gptk-x86 status --crossover Steam --json` 退出 0，`installed=true`、`airconv_version=128`、`checksum_ok=true`；Steam AppID `4115450`、BuildID `26367565`。源码/CLI v129 和暂存模块不等于该部署，磁盘哈希也不等于进程加载轨迹。原日志和缓存保持原址。
- **M1 实机与历史回读**：`MTL_DEBUG_LAYER=1 gptk-x86-doctor --json` 在标准系统 `PATH` 和 15 秒上限下退出 0，确认 RX 6750 GRE（Mac2、Metal 3、非 UMA）。历史 `task-4928` 的 `dxil narrow` 读取普通与索引邻接共 80/80 正确且退出 0，补正原路线报告的“回读未知”；`task-4935` 的 v128 `dxil distances` 读回 80 项不匹配并退出 1。更早的两个 v129 诊断配置各通过五个正例，默认裁剪配置仍失败。DXBC 与距离负例尚未验证。
- **M1 应用日志**：普通 varying 超限 118 条/33 种 hash 组合；GS 缺字段 10 条/10 种；compute XPC 中断 10 条/10 种。不是唯一 PSO 数，也没有同场景、加载模块与字体管线的闭环证据。
- **交付与门禁**：[PBZ M0–M1 基线与能力矩阵](docs/PBZ_M0_M1_BASELINE.md)包含完整指纹、回读口径、原始证据与验收标准。此次只整理证据与文档，未改业务代码、构建、部署、启动 PBZ 或改 Steam 容器与 CrossOver；下一步等待 M2 单独批准。

## 2026-11-23 通用转译路线修订（仅规划）

- **基线与保全**：根仓库从 `1d45009` 开 `docs/contract-driven-roadmap`；引擎仍为 `x86-d3dmetal` / `b84266ff46dfc8cffaf8ee802dde49d37fa2c7b6`。用 `git --no-optional-locks -C engine/mullion diff HEAD --no-ext-diff --no-textconv --binary --full-index` 与 M0 快照经 `cmp` 比对，退出 0，原有 10 个文件的差异保持不变。
- **复用点核对**：用 `git -C engine/mullion show b84266ff:tests/d3d12/d3d12_varyings.cpp` 核对干净基线，已有普通 `many`、`kinds`、`narrow`、`pair`、`distances`，无单独的索引邻接用例；现有测试前端可以选择 DXBC SM5.1 与 DXIL SM6.0。M2 继续复用 graphics PSO、airconv 签名解析及现有缓存，不新增转译层。
- **交付与审批**：[新版路线图](PLAN.md)将 M2 拆为契约与合成复现、共享阶段接口、缓存与默认路径验收，并明确各自的 Git 检查点和停线条件。距离、GS/mesh、compute、字体分别验证，PBZ 留在应用验收。下一次只请审批 M2A。此轮仅修订文档，未改运行时或测试代码，未构建、运行 GPU 测试、访问 Steam 或改动部署。


## 2026-11-23 M2A：D3D12 普通阶段接口基线（完成）

- **隔离与构建**：根仓库从 `4b38109` 开 `docs/m2a-varying-evidence`；引擎从 `b84266ff46dfc8cffaf8ee802dde49d37fa2c7b6`（v126）开 `test/m2a-varying-contract` 和 worktree，`affb732` 仅提交合成测试。原引擎 10 个差异与 M0 快照经 `cmp` 一致。用 Meson `debugoptimized`、原生 Clang 21 和 PE 交叉 Clang 23.1.1 构建，使用 Ninja 的 `.postproc` 目标得到 Wine builtin DLL。运行时源码未改。
- **命令与环境**：macOS 26.7.2 x86_64、RX 6750 GRE（Mac2 / Metal 3、非 UMA），隔离 CrossOver 26.3 Wine 副本与两个前缀。用 `gptk-x86 run --wine <隔离 runner> --prefix <隔离前缀> --no-cache --timeout 30 -- <测试程序> <dxbc|dxil> <用例>` 在默认 PSO 设置逐例运行。已校验发布包、安装模块指纹与实际 Wine/dyld 加载路径；FXC/DXC 反汇编逐项确认 SM5.1/SM6.0，共 32 个 shader blob。
- **GPU 结果**：发布 v126 上两种格式均为 `narrow` 普通 40/40、索引邻接 40/40，`kinds`、`pair`、`field-fit` 各 80/80，退出 0。`field-over`、`component-fit`、`component-over`、`many` 最早在 Metal 链接失败（33、121、125、125 > 32 字段），0/80，首像素为清屏值，退出 1。重建 v126 复现 `narrow`、`field-fit`、`field-over`、`component-fit`；两种格式在同步 `field-over` 对照均于 `CreateGraphicsPipelineState` 返回 `0x80004005`，不提交 draw。两个分量用例先撞字段限制，未独立复现 D3D12 路径上的分量拒绝。
- **非渲染结果**：未经 `.postproc` 的 PE 初始化报 `c0000142`；旧 SDK CAB 的 DLL 报 `X3506`，改用微软 SDK CPP 10.0.26100.4654 的 x64 DLL 后可生成 SM5.1。旧编译器和一次同步 DXIL 对照的 launcher 退出 0 与测试报错不一致，已单列。最终矩阵未跳过或执行超时。
- **交付与门禁**：[M2A 实机基线](docs/M2A_VARYING_BASELINE.md)含输入、实际模块、RGBA、原始日志及复现命令。仅完成基线，不改引擎运行时、缓存或发布产物，未访问 Steam 或修改 CrossOver。M2B/M2C 等待另行批准。

## 2026-11-23 M2B：普通 VS/PS 用户签名校验（独立检查点）

- **隔离与提交**：引擎从 M2A `affb732` 在 `build/m2b-varying-20261123/source` 建立 `feat/m2b-varying-layout`。`6b19814` 添加 `bad-semantic` 负例，`e1eec17` 在非 GS/HS/DS/MS 的 graphics PSO 路径校验用户签名。该检查区分大小写不敏感的语义名、索引、寄存器、类型和掩码；不重映射不兼容签名，不改系统值路径。
- **对照与实机结果**：隔离 v126 对 `WIDE`→`MISMATCH` 两种格式均错误返回 `S_OK`（测试退出 1）。候选 `dxbc` SM5.1 和 `dxil` SM6.0 均记录 `incompatible VS output for PS input MISMATCH[0]`，在 `CreateGraphicsPipelineState` 返回 `0x80070057`，PSO 为空，未提交 draw。每种格式的 `narrow` 普通、索引邻接各 40/40，`kinds`、`pair`、`field-fit` 各 80/80，全部退出 0。
- **复现与身份**：`gptk-x86 run --wine <candidate-wine> --prefix <candidate-prefix> --no-cache --timeout 30 -- <d3d12_varyings.exe> <dxbc|dxil> <用例>`，默认 PSO 设置。`build/m2b-varying-20261123/{control.*,candidate.*,runtime-sha256.txt}` 保留退出码、Wine/dyld 路径及模块指纹；候选 `d3d12core.dll` SHA-256 为 `03a215a9c9a915dd043462b749719f1666a1ffd58ba23035002536f2efb2e859`。未修改正式 CrossOver/Steam、旧缓存或部署。M2B 共享布局与 M2C 仍未验收。

## 2026-11-23 M2B：标量接口投影（独立检查点）

- **实现**：引擎从 `e1eec17` 建 `feat/m2b-scalar-projection`，提交 `7e3d66c`。根据普通 PS 已验证的声明掩码投影 VS 与无 GS 邻接的用户输出，保留系统值寄存器和原有 PS 字段、插值及路由。没有把 `AlwaysReads_Mask` 当作 may-read 集，也没有删除 VS 内部寄存器写入。编译键散列掩码值，不散列参数链指针。
- **实机**：独立 `build/m2b-varying-20261123/scalar` runner 和前缀，以 `gptk-x86 run --no-cache --timeout 30` 在默认 PSO 配置运行。DXBC / DXIL 各五例退出 0：`narrow` 普通及索引邻接各 40/40；`kinds`、`pair`、`field-fit` 各 80/80；`bad-semantic` 返回 `0x80070057`、不绘制。安装模块逐个 `cmp`，日志确认加载隔离的 `winemetal.so`；`scalar/runtime-sha256.txt` 中 `d3d12core.dll` SHA-256 为 `da96809dbb5a607c54c54a53106c2f1692c5740b362c5d1a3a8a268fbea0b1fb`。
- **剩余约束**：`MULLION_D3D12_DEFER_PIPELINES=0` 下 `field-over` 和 `component-fit` 在两种格式仍分别以 33/121 个字段超出 32 的限制，`CreateGraphicsPipelineState` 返回 `0x80004005`、不绘制，四次退出 1。单纯减少未消费输出不足以解决 PS 字段预算。向量打包、独立负例、Metal 验证层和 M2C 尚未验收。未修改 CrossOver、Steam 或现有发布。

## 2026-11-23 M2B：原生向量链路与预算（独立检查点）

- **隔离与设备**：引擎从 `7e3d66c` 建 `feat/m2b-packed-varyings`；原引擎工作树未动。macOS 26.7.2、x86_64，AMD Radeon RX 6750 GRE / `GFX10_MtlDevice`，验证层包装为 `MTLDebugDevice`，两次使用同一设备 `registryID=0x10000072b`。
- **原生读回**：[向量探针](tools/probes/m2b_varying_vectors.m)以 `xcrun -sdk macosx clang -fobjc-arc -Wall -Wextra -framework Foundation -framework Metal` 构建，默认及 `MTL_DEBUG_LAYER=1` 分别在 20 秒上限内退出 0。普通顶点、mesh-only、object+mesh 三条原生管线各 **64/64**，覆盖 `float2/3/4`、`int3`、`uint2`，非等 `w` 的透视与非透视插值、flat 和位置。使用 private RT 与共享 blit 缓冲读取 RGBA。此结果只证明 Metal 原生向量传递，不替代引擎生成 AIR 的实测。
- **原生界限**：[预算探针](tools/probes/m2b_varying_budget.m)同设备启用验证层运行。普通顶点和 mesh 都在 31 个标量加位置时链接成功，32 个标量加位置以 33 > 32 字段拒绝；30 个 `float4` 加位置时通过，31 个 `float4` 加位置以 128 > 124 分量拒绝。日志位于 `build/m2b-varying-20261123/vector/probe/{default,validation,budget}.log`。只对该设备建立门控，不外推到其他 Mac2 或独立 mesh 限制。

## 2026-11-23 M2B：普通与索引邻接向量传递（独立检查点）

- **实现**：隔离引擎分支 `feat/m2b-packed-varyings` 提交 `8c212a3`，AIR cache 版本 `130`。仅在实测 RX 6750 GRE 的普通 VS/PS 路径，将同一寄存器中同载体、同插值且直接访问的用户分量合并成向量，普通顶点与已有无 GS 索引邻接共用布局。显式求值、逐顶点访问、centroid/sample、系统值寄存器继续走标量；不改路由，也不扩展至真 GS、细分、裁剪或 fused mesh-only。着色器键散列掩码和向量分组的字节，不散列链表指针。
- **实机**：`build/m2b-varying-20261123/vector/run-varying.sh <checked> <dxbc|dxil> <fixture> <uncached|validation|sync>`，每例新进程、超时 30 秒。`vector/checked/runtime-sha256.txt` 中 `d3d12core.dll` 为 `a80045c8c2879036344fd0aba5c713918090dcd54c7aaf80dc3b802fd251cf76`，`winemetal.so` 为 `f6350a01addbb9da553a47fb1d7406cf26892f3903026b9510195f95d1b86075`。候选模块复制后逐份 `cmp`；Wine 日志记录 `d3d12core.dll` 为 system32 builtin，dyld 记录隔离 `winemetal.so` 的实际路径。
- **默认 PSO，无缓存**：DXBC SM5.1 / DXIL SM6.0 各通过七个正例，均退出 0。`narrow`、`packed` 各普通 40/40、索引邻接 40/40，`kinds`、`pair`、`field-fit`、`field-over`、`component-fit` 各 80/80。非等 clip `w` 的 `packed` 同时核对透视、非透视和 flat 有符号/无符号整数；DXIL 首个普通像素 RGBA 为 `(0.0126984, 0.0126984, 0.875, 0.5)`，与公式一致。两种 `bad-semantic` 均返回 `0x80070057`，PSO 为空且未提交 draw。
- **预算诊断**：`MULLION_D3D12_DEFER_PIPELINES=0` 时，两种格式的 `field-centroid-over` 均由 Metal 以 33 > 32 字段拒绝，`component-over`/`many` 均以 128 > 124 分量拒绝，应用报告 `CreateGraphicsPipelineState` 返回 `0x80004005`、未提交 draw。`field-centroid-over` 只证明保留标量的路径超预算，不表示 Metal 不可能承载 centroid。相同六例在默认延迟编译模式返回 PSO 后才失败，均记录提交并回读 0/80；同步拒绝不能替代默认验收。
- **验证层发现**：五个纯普通正例每种格式均通过。`narrow` 索引邻接在 `MTL_DEBUG_LAYER=1` 下以偏移 `65904` 不是 32 的倍数触发 `vsgs_main` 的 `draw_arguments` 断言，退出 16；独立 `vector/alignment-control.2WPtOX` 用 `7e3d66c` 标量运行时、两种前端复现同一偏移与断言。问题来自已有子块上传布局。默认拒绝和缓存检查仍未验收。未改原始工作树、正式安装、Steam 或旧缓存。

## 2026-11-23 M2B：邻接参数对齐（独立检查点）

- **实现**：引擎 `fix/m2b-geometry-argument-alignment` 提交 `786cd97`。以设备上传对齐对 index view 后单独绑定的 `draw_arguments` 子块取整；复制、绑定、predication 和记录使用同一偏移。未改着色器 ABI 或缓存版本。
- **验证**：隔离 `vector/aligned` 候选，`d3d12core.dll` SHA-256 `9ded5c4fbcef258f545053cda58f7ac80c5e2d7343f54f11fcff9d991e6a4687`。`run-varying.sh <aligned> <dxbc|dxil> <narrow|packed> <uncached|validation>` 共八次，普通与索引邻接各 40/40，验证层不再报告该对齐断言。用相同 Wine/prefix 运行 `d3d12_draws.exe dxbc`，`--no-cache --debug-metal --timeout 30`，退出 0，`passed: 0 wrong values over 4 views and 6 draws`。首轮未选 DXBC，因未暂存 DXC 跳过，不计入通过；有效日志 `vector/aligned/draws.dxbc.validation.qsfihq/run.log` 记录了候选模块路径。

## 2026-12-01 GravityMark 瓶颈拆解与 4 项通用修复（v134 检查点，止损收口）

- **已落地并经 L2 契约验证的 4 项通用修复（`AIRCONV_VERSION = 134`）**：
  1. **并行 `sum_pipeline_statistics` + 线程组归约间接解析 + `mullion_draw_statistics` 56 B 步长修复**（`mullion_command.metal`, `d3d12_command_allocator.{hpp,cpp}`, `d3d12_command_signature.cpp`, `d3d12_command_list.cpp`）：将原单线程累加改为 256 线程 tree reduction + resolver 线程组预归约，并把 `mullion_draw_statistics` 从 24 B（3 个 `ulong`）补齐至与 `PipelineStatisticsResult` 对齐的 56 B（7 个 `ulong`）。`sum_pipeline_statistics` 单次耗时从 `v133` 的 `248.89 ms avg / 536.29 ms max`（累计 `4,480.10 ms`）降至 `v134` 的 `0.041 ms avg / 0.11 ms max`（累计 `1.11 ms`，**>4,000× 提速**）。
  2. **DXBC 波级像素统计归约**（`dxbc_converter.cpp`, `airconv_public.h`, `tools/gptk-x86/gptk-x86`）：采用 `air.simd_ballot.i64(true)` + `popcount` + `air.simd_is_first()` 合并有效像素计数（规避 RX 6750 GRE 损坏的 `simd_is_helper_thread()`），稳态 `Render d24ac8c8+aab9f0b8` 从 `v133` 的 `24.76 ms avg / 60.73 ms max` 降至 `0.18 ms avg / 0.59 ms max`。
  3. **无位置输出（`void`）顶点着色器自动关闭光栅化**（`d3d12_pipeline_graphics.cpp` `VertexShaderHasPosition` + 新建 L2 探针 [d3d12_void_vs_uav.cpp](tools/probes/d3d12_void_vs_uav.cpp)）：无 `SV_Position` 输出且非 Mesh/Tessellation 管线在声明了 `DSVFormat` 时仍正确关闭 `rasterization_enabled` 与像素阶段，GravityMark 中的 `c0d733013f` PSO 创建报错 100% 清零。
  4. **Metal 3.1 缓冲区 `globallycoherent` 与 `air.atomic.fence` 启用**（`air_builder.{hpp,cpp}`, `dxbc_converter_base.{hpp,cpp}`）：原生 Metal 探针实测确认 RX 6750 GRE 上 Metal 3.2 `coherent device`（`air.load/store.device_coherent`）会触发 `MTLCompilerService` `XPC_ERROR_CONNECTION_INTERRUPTED` 崩溃，而 3.1 `atomic_load/store_explicit`（32-bit `i32`/`float`）与 `atomic_thread_fence(device)` 可正常编译。因此保持 `SM50_SHADER_METAL_310`，通过 `SupportsBufferCoherency()` 与 `SupportsNonExecutionBarrier()` 启用 32-bit 缓冲区原子一致性读写与 `air.atomic.fence`（非 32-bit 在 AIR < 2.7 安全回退普通访存）。新 `shaders_310.v134.db`（718 项）实测已产出 `air.atomic.fence=4`、`air.atomic.global.load=6`、`air.atomic.global.store=8`。
- **安全 L2 回归实测（全部挂载 2 秒轮询 `recoveryCount` 硬件熔断器，全程 `recoveryCount=0->0`）**：
  - **通过 13/13**（`rc=0`，`0 wrong results`）：`d3d12_groupsync`（`dxil` 6.82 s / `dxbc` 6.80 s）、`d3d12_persistent`（`dxil` 8.71 s / `dxbc` 8.60 s）、`d3d12_buffer_stores`（`dxil` 22.52 s）、`d3d12_void_vs_uav`（`dxil` 6.49 s / `dxbc` 6.43 s，Subtest 2 `IA=3072/1024, VS=3072, C=1024/1024, PS=1024`）、`d3d12_pipeline_statistics`（`dxil` 8.06 s / `dxbc` 7.71 s）、`d3d12_indirect`（`dxil` 6.50 s / `dxbc` 6.46 s）、`d3d12_indirect_draw`（`dxil` 6.45 s / `dxbc` 6.60 s）。
  - `d3d12_together`（`dxil`/`dxbc`）因 RX 6750 GRE 硬件最大并发组数（40 CU）仅保留 30–40/320 组，属硬件并发占用上限而非软件回归。
  - 已知在 RX 6750 GRE 上会引发 AMDGPU 驱动重置 storm 或 `watchdogd` 内核恐慌的高危压力测试已明确排除跳过：`d3d12_raster`、`d3d12_raster_samples`、`d3d12_indirect_extras`、`d3d12_statistics_heap`、`d3d12_indirect_many`。
- **GravityMark 剩余阻塞与安全止损结论**：
  - 上述 4 项修复将正常主帧 GPU 耗时压低至 **`5.50–10.11 ms`**（`100–181 FPS` 量级，对比原生 Metal 基线 `124.1 FPS / 8.058 ms`），但跨接口仍存在随机 `125 ms–20.18 s` AMDGPU `GFX (HW [00])` 挂起与双稳态帧时间振荡（D3D12 `v134` 及无 ICB 的 D3D11 `v133` 均触发 `Code=2` 超时）。
  - `MULLION_D3D12_PASS_OVERLAP=0` 探针在 `cb=129` 同样触发 `10000 ms` 卡死（排除 pass overlap 根因）；`mullion-18637.diag` 记录到 `CB 123/130/137` 中 `Blit` 随机耗时 `415–611 ms`、`CB 171 enc=802 (cebb98c3+bc667857)` 耗时 `1,185.9 ms`、`CB 191 enc=997 (d24ac8c8+aab9f0b8)` 卡死 `20.18 s` 后发生 GPU 重置，且 `AcquireICB` 对 `MaxCount=200,000 × 4` 按 2 次幂分配 21 个 1,048,576 槽位 ICB（~256 MB/个，累计 `~5.37 GB` VRAM/GART 压力，`avg 132.14 ms`）。
  - 三次带限时强杀的 GravityMark D3D12 冒烟均在进程强杀后 17–33 秒引发 `WindowServer` `userspace_watchdog_timeout`（`bug_type 409`）与 `Kernel_...gpuRestart`（`Restart Channel: 34 GFX`）。为确保宿主机桌面稳定，已在 Probe B 与全量 D3D12/D3D11 重测前执行安全止损并保留独立本地提交。

## 2026-12-01 Port86 独立更名与 Gcenx Wine 11.21 脱离 CrossOver 实测

- **`Port86` 更名与可插拔 Gcenx 支持**：将 `apps/GPTK-x86-Patcher/` 更名为 `apps/Port86/`（`com.tesget512.port86`），在 `tools/gptk-x86/gptk-x86` 中新增 Gcenx `/Applications/Wine *.app` 自动探测、`gptk-x86 wines` 及 `--wine` 模式非破坏性隔离覆盖层 `ensure_wine_overlay()`（解决上游 Wine 11.x 将自带 `lib/wine` 固定置为 `WINEDLLDIR0` 抢占 `WINEDLLPATH`、`=n` 跳过 `Wine builtin DLL` 的加载优先级问题，且需将 `x86_64-unix` 与 `winemetal.so` 置于同一叠加目录以保证单一 `ntdll.so` `dladdr` 身份）。
- **Gcenx `wine-staging-11.21-macos-x64`（`wine-11.21 (Staging)`）实机验证（RX 6750 GRE，完全脱离 CrossOver，挂载 `v134` `build/runtime`，全程 `recoveryCount=0`）**：
  - `d3d12_void_vs_uav.exe dxbc`：通过（`0 wrong results`，`gpu_wall=1.32 ms`，`IA=3072/1024, VS=3072, C=1024/1024, PS=1024`）。
  - `d3d12_indirect.exe dxbc`（`0 mismatching slots of 8`）、`d3d12_pipeline_statistics.exe dxbc`（`0 wrong results`）、`d3d12_varyings.exe dxil kinds`（配合 `toolchains/dxc` `dxcompiler.dll`+`dxil.dll`，`80/80 pixels matched`）全部通过（注：Wine 内置 `d3dcompiler_47.dll` 尚不支持运行期编译含 `EvaluateAttributeSnapped`/`sample`/`globallycoherent` 的 HLSL 源码）。
  - `d3d11_varyings.exe`：5/5 全部通过（`0 wrong results`，加载 `D3DMetal-x86` `d3d11.dll` FL `11_0`）。
  - 窗口化冒烟 `hello_triangle.exe --frames 30`：通过（`WINDOW client_screen_rect=4,62,1280,720`，`165.2 fps`），验证 `winemetal.so` 导出的 `___wine_unix_call_funcs`、`@rpath/ntdll.so`（`_NtClose`/`_NtDuplicateObject`/`_NtSetEvent`）及缺失 `macdrv_functions` 时 `_CreateMetalViewFromHWND` 的 `WineWindow` + `MullionMetalHost` 回退链在 `Wine-Staging 11.21` 一次跑通。
- **发版版本号逻辑收口**：修正 `tools/package-release.sh` 与 `tools/build-app.sh`，支持 `RELEASE_VERSION` 显式覆写，默认使用 `git describe --tags --match 'v*' --dirty` 过滤 `archive/*` 内部标签（非精确 tag 时回退为 `v0.1.0-preview-<shortsha>`），并完成 `RELEASE_VERSION=v0.1.0-preview` 全量打包与 SHA-256 校验。

## 2026-12-04 Port86 P0 进程/终端修复与 P1 基础体验重构

- **P0 文件型 stdio**：`gptk-x86 run` 默认改为让 Wine 子进程直接使用普通日志文件，`stdin=DEVNULL`、stdout/stderr 合并到文件并由父进程增量转发，避免 Electron/libuv 在匿名 Unix pipe 上触发 `EBADF`。超时通过独立 `timed_out` 标志与自然退出码 124 区分，超时后杀整个进程组；GUI 工具改为三路 `DEVNULL` 的 detached spawn。
- **P0 真实终端**：Port86 不再把 `cmd.exe` 放入无 TTY 的只读文本框，而是生成临时 `.command` 并打开 `Terminal.app`，通过 `gptk-x86 run --interactive -- cmd` 复用完整的 Wine overlay/runtime 环境。已在正常数据目录的 `P0Test` 容器中实测得到可交互 `C:\>` 提示符。
- **P0 OperationCenter**：新增 operation-owned 日志、终态保护、单调进度和命令归因；CLI 长任务统一生成记录，Winetricks 嵌套流复用外层 operation handle，取消与日志不再依赖旧 `prefixTask*`/`consoleLog` 状态。日志过滤补齐裸 `taskset/cpuset`、curl/wget 分段进度、MoltenVK 扩展清单和普通 fixme 详情噪声。
- **P1 前端收敛**：Library 卡片移除正文内部 `C:\...` 路径和纯图标动作，改为启动主按钮与文字化 `更多` 菜单；编辑程序配置拆为“通用 / 运行器与图形 / 高级”三分页，开发者调试项默认折叠；容器页显示关联应用、真实字体状态、常用运行库清单，并移除常驻黑框；Settings/Doctor 去除重复引擎与转译层卡片，原生 x86_64 文案纠正，驱动细节默认折叠。
- **验证**：Swift XCTest `54/54`、Python unittest `80/80` 全绿。真实正常数据目录中以 `DailyApps` 为只读源做 APFS CoW 克隆得到 `P0Test`，耗时 `1,319 ms`。CUA 验证了容器页、字体状态、三分页配置、真实 `Terminal.app`、现有 Electron 应用导入及启动；进程树存在 browser/renderer/GPU/utility/audio 子进程，日志中无 `EBADF`。应用窗口本身仍为白屏且日志出现 `winemetal: no window to present`，该现象与 P0 stdio 故障已分离，作为待继续定位的渲染边界保留。
- **交付状态**：最终 Release 使用 `DEVELOPER_DIR=/Library/Developer/CommandLineTools` 构建，ad-hoc 签名并覆盖 `/Applications/Port86.app`；bundle 内 `.pyc/__pycache__` 为 0。`engine/mullion/src/` 未修改，保持 `AIRCONV_VERSION=135`；未触碰 `/Applications/CrossOver.app`、正式 Steam 瓶或 `DailyApps` 内容。
- **证据目录**：`build/suites/port86-existing-cua/screens/`；临时 `build/suites/port86-p0p1-cua/data` 已移出工作区，仅保留前一轮截图证据。

## 2026-12-05 Mullion 上游主线同步（`d53aeb31`, AIRCONV v149）与全套安全回归收口

- **引擎合并与推送**：`engine/mullion` 分支 `x86-d3dmetal` 完成上游 `dttdrv/mullion` `main`（`d53aeb31`）大合并，形成合并提交 `e5f103e1`（并已推送至 `fork/x86-d3dmetal`，临时分支 `sync/upstream-main-20261205` 已收口清理）。完整保留非 Apple Silicon / 离散 AMD Metal 3 定制项（含 `10e96f7a` 退化修复与非 Apple7 拆分页驻留回退），并解决 9 处上游同步兼容问题：
  - `src/d3d12/d3d12_device.cpp`：`AddResidency`（318–327 行）在 `readonly_residency_set_` 启用（非 Apple7 回退路径）时立即写入 `residency_set_` 而非延迟至 `CommitResidency`，避免首个 command buffer 缺驻留；恢复 `GPUUploadHeapSupported = TRUE`（1229 行）以匹配 `ValidateHeapProperties`；稀疏缓冲注册/销毁时正确失效 `cached_sparse_mappings_`（3039–3162 行）。
  - `src/d3d12/d3d12_buffer.cpp`：为非 Apple7 保留 placed UAV buffer 的逐编码器驻留注册（139–143 行）。
  - `src/d3d12/d3d12_command_signature.cpp`：对齐 32 字节 `IndirectMeshDraw` 的 `draw.padding1[0]`（340 行）。
  - `src/mullion/mullion_presenter.cpp`（113 行）与 `src/winemetal/unix/winemetal_unix.c`（3267/3310/4332/4623 行）：非 UMA 独显纹理使用 `MTLStorageModeManaged`；硬件 sampler `reductionMode` 保持纯 `Apple10` 门控；补齐 `SM50_SHADER_VARYING_LAYOUT` 32 位 thunk。
- **工具链同步**：`GPTK_For_x86` 提交 `4441a14` 将 `tools/gptk-x86/gptk-x86:60` 的 `AIRCONV_VERSION` 由 `137` 升至 `149`，`/usr/bin/python3 -m unittest discover -s tools/gptk-x86/tests -v` `91/91 OK`（54.72s）。
- **真机与验证层回归（RX 6750 GRE, macOS 26.7.2, `recoveryCount=0`）**：
  - 核心 D3D12 回归：`placed_rt_rmw` 默认（6.13s）与 `MTL_DEBUG_LAYER=1`（6.68s）均为 `0 wrong results`；核心安全单测在 `MTL_DEBUG_LAYER=1` 下 `27/28` 通过（`heap_pools`、`pipeline_statistics_dxbc`、全部 `atomic64_*`/`groupsync_dxil`/`indirect_*`/`render_pass`/`resolve`/`split_barrier`/`parts`/`together` 全绿）；剩余已知非阻塞失败项为 `minmax_filters`（新增上游用例，RX 6750 GRE/当前着色器路径 B/A 通道读回 0）、`wave_helpers`（已知 RX 6750 GRE `simd_is_helper_thread` 约束）、`deferred_pipelines`（已知细分管线 `XPC_ERROR_CONNECTION_INTERRUPTED`）、`dxgi_adapter_identity`（硬编码 Apple GPU 名称）、`indirect_frames` 与 `target_reuse`（待后续单列排查）。
  - FSR 2.2.1 5 场景回归（`tools/suites/run_fsr2.py`，零 D3D12 错误、`recoveryCount=0`、`RESIDUAL_FSR2=NONE`）：`AbandonedWarehouse quality` `p50=257.7 FPS`（`mean=257.70`，`GPU=3.86ms`，较同日 `17:43` 基线 `181.6` 提升 `+41.9%`）；`AbandonedWarehouse native` `p50=217.7`（`mean=217.28`，较 `157.0` 提升 `+38.7%`）；`AbandonedWarehouse performance` `p50=273.65`；`Sponza-New quality` `p50=53.7`（`mean=53.43`，`GPU=18.57ms`）；`Sponza-New native` `p50=50.3`（`mean=49.91`，`GPU=19.83ms`）。
- **产物与收口核验**：`build/runtime`、`build/runner/wine` 与 `build/runner/prefix/drive_c/windows/system32/` 全部核心 DLL 与 `winemetal.so`（`657342329a86...`）SHA-256 完全一致；经 `tools/build-app.sh --runtime-dir build/runtime` 重新构建并覆盖部署 `/Applications/Port86.app`（zip `Port86-v0.1.0-preview-e5f103e1-macos-x86_64.zip`，SHA-256 `a43c7db80fd3...`），`codesign --verify --deep --strict` 通过、`PYC_COUNT=0`、内置 `gptk-x86` 为 `AIRCONV_VERSION = 149`，且内置 `winemetal.so` 与全部 8 个 DLL 和 `build/runtime/` 逐字节一致；`engine/mullion` `__pycache__` 已清空，`RESIDUAL_PROCESSES=NONE`。
