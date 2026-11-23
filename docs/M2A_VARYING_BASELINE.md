# M2A：D3D12 普通 VS→PS 实机基线

日期：2026-11-23（UTC+8）。范围：[M2A](../PLAN.md) 仅增加合成测试和采集证据。Mullion 运行时基线为 `b84266ff46dfc8cffaf8ee802dde49d37fa2c7b6`（`AIRCONV_VERSION=126`）；`test/m2a-varying-contract` 上的 `affb732` 只修改了 [d3d12_varyings.cpp](../build/m2a-varying-20261123/source/tests/d3d12/d3d12_varyings.cpp)。测试和重建均在隔离 worktree 进行，原引擎分支的 10 个未提交修改与 M0 快照逐字节相同。

**结论**：DXBC SM5.1 与 DXIL SM6.0 的八个用例在发布 v126 上表现一致，其中四例在隔离重建的 v126 上复测一致。`narrow` 的普通和索引邻接均通过。四个预算压力用例最早失败在 Metal PSO 链接。交付完成的是可复现基线，不是对超限用例的修复，也不代表游戏渲染通过。

## 契约与输入

- 微软 [D3D11.3 Functional Specification](https://microsoft.github.io/DirectX-Specs/d3d/archive/D3D11_3_FunctionalSpec.htm) 的共享流水线规则：普通 VS 输出与 PS 输入各有 32 个四分量寄存器；不同语义可占用同一寄存器的不同分量。合法消费者可以只读取生产者提供的部分分量。邻接信息只对 GS 可见；本例没有 GS，索引 `{0,3,1,3,2,3}` 的主三角形为槽 0、2、4。不能把 D3D 寄存器数当成 Metal 字段数。[规范快照](../build/m2a-varying-20261123/d3d11_3_spec.htm)
- 两种格式都由同一份 HLSL 和宏生成，使用 [现有编译前端](../build/m2a-varying-20261123/source/tests/d3d12/d3d12_test.hpp)。`narrow` 的 VS 写 `WIDE.xyzw`、PS 只读 `WIDE.xy`，声明的 `BEFORE.xyz` 只消费 `xz`；PS 不读 `SV_Position`，VS 仍提供给光栅化。`kinds` 覆盖不插值的 float、uint、int；`pair` 在两种反汇编中都把 `A.xy` 和 `B.zw` 放在同一寄存器，并用不同 `EvaluateAttributeSnapped` 偏移读取，不能由 DXIL `Used` 空白误判为未使用。
- 独立的 [M1 原生 Metal 探针](../build/pbz-regression/varying-probe/channel_limit.log) 在此 GPU 上观察到普通接口的 32 字段、124 分量界限，含系统值。不外推至其他设备或阶段。预算用例的实际 D3D PS 输入签名如下，分量按声明掩码计数，不是 Metal 链接报告的字段数。

| 用例 | D3D PS 输入（含 `SV_Position`） | 元素 / 分量 / 寄存器 | 意图 |
| --- | --- | --- | --- |
| `field-fit` | 31 个标量 + 位置 | 32 / 35 / 9 | 未压缩字段数贴边的正例 |
| `field-over` | 32 个标量 + 位置 | 33 / 36 / 9 | D3D 寄存器合法，探测未压缩字段超限 |
| `component-fit` | 30 个 `float4` + 位置 | 31 / 124 / 31 | 以原生探针为对照，逻辑上可装入预算的正例 |
| `component-over` | 31 个 `float4` + 位置 | 32 / 128 / 32 | D3D 寄存器合法，逻辑分量数越过原生探针边界 |

[DXBC 的 16 个 SM5.1 输入指纹](../build/m2a-varying-20261123/signatures-dxbc-sdk26100/shader-sha256.txt)与 [DXIL 的 16 个 SM6.0 输入指纹](../build/m2a-varying-20261123/signatures-dxil/shader-sha256.txt)对应各用例的 `shaders/` 中实际送给 D3D12 的 blob；同目录有 FXC `/dumpbin` 和 DXC `-dumpbin` 输出。两种容器在测试保存时都使用 `.dxbc` 扩展名，格式以反汇编为准。

## 环境与加载身份

macOS 26.7.2、原生 `x86_64`、AMD Radeon RX 6750 GRE（`0x1002:0x73df`，`AMDRadeonX6000MTLDriver` / `GFX10_MtlDevice`，Mac2、Metal 3、非 UMA）。使用来自 CrossOver 26.3 的隔离 Wine 副本，不使用真实应用或瓶。清理继承环境，默认 PSO、裁剪和打包设置不变；`--no-cache` 仅关闭磁盘 shader/PSO 缓存。每例新进程、独立日志和缓存目录、30 秒上限。

| 对象 | 身份与实测证据 |
| --- | --- |
| 发布 v126 | `v0.5-alpha.4-88-gb84266f` 包，校验 [SHA256SUMS 结果](../build/m2a-varying-20261123/release-v126-control/package-verify.log)。安装至隔离 `release-wine` / `release-prefix`；[已安装模块 SHA-256](../build/m2a-varying-20261123/release-v126-control/runtime-sha256.txt)在 DXBC 矩阵前后均校验通过。 |
| 重建 v126 | `build-clean` 从未改动的 v126 运行时源码构建。Meson `debugoptimized`，原生 Apple Clang 21.0.0，PE 交叉 Clang 23.1.1；运行使用隔离 `wine` / `prefix`。[构建配置](../build/m2a-varying-20261123/setup-clean.log)、[运行时 SHA-256](../build/m2a-varying-20261123/builtin-runtime-sha256.txt)。 |
| 实际 PE/Unix 加载 | Wine 记录 `C:\windows\system32` 的 `d3d12.dll`、`d3d12core.dll`、`dxgi.dll`、`winemetal.dll` 为 builtin；dyld 记录运行所在 Wine 副本的 `lib/wine/x86_64-unix/winemetal.so`。[发布 DXBC 轨迹](../build/m2a-varying-20261123/default-v126-dxbc-sdk26100/narrow/run.log)、[发布 DXIL 轨迹](../build/m2a-varying-20261123/default-v126/dxil-narrow/run.log)、[重建 DXIL 轨迹](../build/m2a-varying-20261123/rebuilt-v126-dxil/default-narrow/run.log)。CLI 的版本字段不是加载证据。 |
| DXBC 编译器 | [Microsoft.Windows.SDK.CPP 10.0.26100.4654](https://www.nuget.org/packages/Microsoft.Windows.SDK.CPP/10.0.26100.4654)，[包指纹](../build/m2a-varying-20261123/sdk-10.0.26100.4654/cpp-package-sha256.txt)。取 `c/bin/10.0.26100.0/x64/` 中的 `fxc.exe` 与 `d3dcompiler_47.dll`；测试进程实际加载应用目录下的 native DLL，FXC 只用于反汇编。DLL SHA-256：`7d4271d62cb97d5ef99cb8b2218048d8a14e0e0c312fd99ceb505c0c859e7611`。 |
| DXIL 编译器 | DXC 1.9.2609，加载应用目录下的 native `dxcompiler.dll`（SHA-256 `0689e2fee0a1c9df8662a59680469f24e2a3ad7ce6bbbcc9284f7a83172bfc59`）。`dxil.dll` 已暂存，未在此轨迹确认加载。DXIL 进程另因导入而加载旧 `d3dcompiler_47.dll`，不由它编译 DXIL。 |
| 测试程序 | 两个应用目录中的 `d3d12_varyings.exe` 字节相同，SHA-256 `af2a6452a42978623bd1cb5986aa47a8c6437fbda28ab511777367e82a1904ff`。[工具指纹](../build/m2a-varying-20261123/default-v126-dxbc-sdk26100/tool-sha256.txt) |

## 回读矩阵

测试用 `R32G32B32A32_FLOAT`、清屏值 `C = (-100,-100,-100,-100)`，复制渲染目标前将读回缓冲区填为 `0xff`。逐像素检查全部四个分量；下表列每条路径的首个样本，`narrow` 的索引邻接首样本在 `(2,0)`，其余在 `(0,0)`。两种格式的 [DXBC 矩阵与退出状态](../build/m2a-varying-20261123/default-v126-dxbc-sdk26100/results.tsv)、[DXIL 矩阵与退出状态](../build/m2a-varying-20261123/default-v126/results.tsv)一致；DXIL 矩阵文件中的旧 DXBC 行不纳入此表。

| 用例 | 期望首像素 RGBA | 实测首像素（两种格式） | 断言 / launcher 退出 | 最早失败 |
| --- | --- | --- | --- | --- |
| `narrow` | `(1,2,7,9)` | `(1,2,7,9)` | 普通 40/40、索引邻接 40/40；0 | 无 |
| `kinds` | `(1.5,1,1,-2.25)` | `(1.5,1,1,-2.25)` | 80/80；0 | 无 |
| `pair` | `(0.75,0,1,2.5)` | `(0.75,0,1,2.5)` | 80/80；0 | 无 |
| `field-fit` | `(3311,0.5,0.5,1)` | `(3311,0.5,0.5,1)` | 80/80；0 | 无 |
| `field-over` | `(3631,0.5,0.5,1)` | `C` | 0/80；1 | Metal 链接，33 > 32 字段 |
| `component-fit` | `(50450,0.5,0.5,1)` | `C` | 0/80；1 | Metal 链接，121 > 32 字段 |
| `component-over` | `(53631,0.5,0.5,1)` | `C` | 0/80；1 | Metal 链接，125 > 32 字段 |
| `many` | `(45881,0,0,0)` | `C` | 0/80；1 | Metal 链接，125 > 32 字段 |

两种格式在八例均成功生成 VS 和 PS。默认延迟编译可先返回 D3D PSO，随后报告 `CompilerError Code=2`；清屏和复制仍完成，清屏样本不代表 shader 执行。隔离重建的 `narrow`、`field-fit`、`field-over`、`component-fit` 复现同一结果，且各格式相应 blob 用 `diff -rq` 核对完全一致。仅作定位，使用 `MULLION_D3D12_DEFER_PIPELINES=0` 重跑 `field-over`，两种格式均在 `CreateGraphicsPipelineState` 报 `0x80004005`、无 draw、无回读；[DXBC 同步日志](../build/m2a-varying-20261123/rebuilt-v126-dxbc-sdk26100/sync-field-over/run.log)中 launcher 退出 1，[DXIL 同步日志](../build/m2a-varying-20261123/rebuilt-v126-dxil/sync-field-over/run.log)对应 launcher 退出 0，与测试明确报错不一致。不能只用 launcher 退出码判定通过。

`component-fit` 与 `component-over` 都先撞上**字段**限制；没有从 D3D12 路径独立触发 Metal 分量拒绝。`field-over` 只证明未经合法打包的表示超限，不证明输入本身无法表示。同理，`component-fit` 的失败不是 D3D 输入不合法。真正不能合法装入后端预算的拒绝例、签名不兼容负例和默认缓存验收由后续获批阶段处理。

## 非渲染结果

| 情况 | 最早失败与结论 |
| --- | --- |
| 重建时直接使用 PE 链接产物 | [初始失败](../build/m2a-varying-20261123/first-dxil-narrow/run.log)为 Wine `c0000142`、launcher 66，未进测试。改用安装目录或仅重签均未解决；用 Meson 生成的四个 `.postproc` 目标加工 PE 再安装，才得到 Wine builtin 加载。没有改源码。 |
| 旧 SDK CAB 的 native `d3dcompiler_47.dll` | [旧 DXBC 日志](../build/m2a-varying-20261123/default-v126/dxbc-narrow/run.log)明确 `X3506`，不识别 `vs_5_1` / `ps_5_1`，无 shader blob、PSO 或 draw；`narrow`、`kinds` 的 launcher 曾报 0。以新 SDK 的 SM5.1 结果替代，不记为渲染失败。单独的 SDK BuildTools 包不含所需 FXC/DLL。 |
| 跳过或超时 | 最终两种格式矩阵无用例跳过或执行超时。`distances` 属于 M3，本次未运行。SDK 首次下载超时后按 HTTP Range 续传成功，与 GPU 无关。 |

## 复现

从仓库根目录运行。隔离阶段目录为 [m2a-varying-20261123](../build/m2a-varying-20261123)，含生成文件、日志和模块指纹，不纳入 Git。

1. 用 `b84266ff` 的运行时与 `affb732` 的合成测试。配置 Meson `--buildtype debugoptimized -Denable_tests=true -Denable_nvapi=true -Denable_nvngx=true`，使用 [native machine file](../build/m2a-varying-20261123/native-macos.ini) 和 [cross machine file](../build/m2a-varying-20261123/cross-win64.ini)，`-Dnative_llvm_path`、`-Dwine_install_path` 传工作区工具链的绝对路径。构建目标 `tests/d3d12/d3d12_varyings.exe`。重建运行时用 `src/winemetal/unix/winemetal.so`，对四个 Windows DLL 使用相应的 `src/{winemetal,dxgi,d3d12}/<name>.dll.postproc` 目标，保留已加工的 PE；见 [postproc 构建记录](../build/m2a-varying-20261123/postprocess-clean.log)。
2. 对已有隔离 runner/prefix，用 `gptk-x86 install --wine "$E/release-wine" --prefix "$E/release-prefix" --runtime-dir "$pkg/lib"` 安装经过校验的发布包。分别把同一测试程序和对应 native 编译器放在 `tests`（DXIL）与 `tests-fxc-26100`（DXBC），不要在系统或真实瓶中替换 DLL。
3. 将 `front` 改为 `dxil`（同时改 `app` 为 `$E/tests`）或将 `fixture` 改为表中用例。同步定位时只在 `env -i` 中额外加 `MULLION_D3D12_DEFER_PIPELINES=0`。重建对照改用 `$E/wine` 和 `$E/prefix`，省略 `--runtime-dir`。

```sh
export PATH=/usr/bin:/bin:/usr/sbin:/sbin
E="$PWD/build/m2a-varying-20261123"
pkg="$PWD/build/dist/D3DMetal-x86-v0.5-alpha.4-88-gb84266f-macos-x86_64"
front=dxbc
fixture=narrow
app="$E/tests-fxc-26100"
out=$(mktemp -d "$E/replay.$front.$fixture.XXXXXX")
mkdir "$out/cache" "$out/shaders"
shaders="Z:$(printf '%s' "$out/shaders" | tr '/' '\\')"
rc=0
env -i PATH="$PATH" HOME="$E/home" TMPDIR="$E/tmp" \
  XDG_CACHE_HOME="$out/cache" WINEDEBUG='-all,err+all,+loaddll' \
  WINEDLLOVERRIDES='d3dcompiler_47=n;mscoree,mshtml=' MULLION_TEST_SHADERS="$shaders" \
  tools/gptk-x86/gptk-x86 run --wine "$E/release-wine" --prefix "$E/release-prefix" \
  --runtime-dir "$pkg/lib" --no-cache --timeout 30 --log-dir "$out" \
  -- "$app/d3d12_varyings.exe" "$front" "$fixture" > "$out/run.log" 2>&1 || rc=$?
printf '%s\n' "$rc" > "$out/exit.txt"
```

**停止点**：只交付 M2A。未改运行时代码、缓存或发布产物，未访问 Steam 或启动游戏，未改 CrossOver 应用。下一步若获批，沿现有 graphics PSO 和 airconv 签名解析做共享接口布局，先验证合法成对布局与最小预算例，不按游戏或 shader hash 选路。
