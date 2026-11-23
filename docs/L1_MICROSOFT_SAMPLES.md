# L1：微软 D3D12 样例构建与实机验收

**当前状态：原版 DynamicIndexing 已在 Parallels Windows 11 构建，已通过 RX 6750 GRE 上的 Mullion 启动冒烟；GPU 回读未验收。** 既有 `SYSTEM` 通道用于在来宾 `C:\work` 下编译，交互会话仅用于运行。记录：[证据目录](../build/dxil-mainline-20261123/parallels-system.jgZmKF/)。

| DynamicIndexing 检查 | 已证实的结果 |
| --- | --- |
| 原项目 `Release\|x64` | VS Build Tools `17.14.42` / MSVC `14.44.35207` / Windows SDK `10.0.26100.0`；DXC `1.8.2505.32` (`b106a961d`, `ce11bb02…`)；MSBuild 0 警告、0 错误，[构建脚本](../build/dxil-mainline-20261123/parallels-system.jgZmKF/build-native.cmd) / [日志](../build/dxil-mainline-20261123/parallels-system.jgZmKF/windows-build-native.log)。外层执行返回 1，故另以导出与本地解析验证产物，不以 `BUILD_OK` 作为唯一依据。 |
| 传输校验 | 来宾与 Mac 的 [16 个输出 SHA-256](../build/dxil-mainline-20261123/parallels-system.jgZmKF/output-sha256.txt) 全部一致，PE `8664`，VS/PS 均含 SM 6.0 DXIL，`occcity.bin` 匹配固定资产，原 Windows Agility `D3D12/` 布局保留。 |
| Mac 冒烟 | [运行记录](../build/dxil-mainline-20261123/parallels-system.jgZmKF/smoke/run.r9RuJv/run.log) 中可见样例窗口、`SMOKE_CHILD_EXIT 0` 和 RX 6750 GRE；候选 `d3d12.dll` / `d3d12core.dll` / `dxgi.dll` / `winemetal.so` 指纹为 `5495b454` / `f689f5e7` / `d0fdccd6` / `ec25847d`。未加载微软 app-local Agility。启动日志非全净：隔离 Wine 中存在 `cxcompatdb` 和 `winebth` 诊断，未阻止此轮运行。 |
| GPU 回读 | 待固定帧 GPU 数据与 Windows D3D12 参考比较。ExecuteIndirect、Multithreading 尚未进入构建和运行验收。 |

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
