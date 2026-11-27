import AppKit
import SwiftUI

struct BottlesView: View {
    @ObservedObject var service: BackendService
    @EnvironmentObject var l10n: L10n
    @State private var showConsole = false
    @State private var confirmRestore = false

    private var selectedBottle: BottleInfo? {
        service.bottlesResponse?.bottles.first(where: { $0.bottle == service.selectedBottleName })
    }

    var body: some View {
        VStack(spacing: 0) {
            topBanner
            Divider()
            HStack(spacing: 0) {
                bottleListPane
                Divider()
                detailColumn
            }
            .frame(minWidth: 0, maxWidth: .infinity, maxHeight: .infinity)
        }
        .confirmationDialog(
            l10n.t("恢复原生 CrossOver 配置？", "Restore Original CrossOver Config?"),
            isPresented: $confirmRestore,
            titleVisibility: .visible
        ) {
            Button(l10n.t("恢复备份配置并删除叠加层", "Restore Stock Config & Remove Overlay"), role: .destructive) {
                if let b = selectedBottle {
                    showConsole = true
                    Task { await service.restoreBottle(bottleName: b.bottle) }
                }
            }
            Button(l10n.t("取消", "Cancel"), role: .cancel) {}
        } message: {
            Text(l10n.t(
                "此操作将从备份还原「\(selectedBottle?.bottle ?? "")」的 cxbottle.conf 并删除其隔离的 D3DMetal-x86 CX_ROOT 叠加层。/Applications/CrossOver.app 本身从未被修改。",
                "This restores cxbottle.conf from backup and deletes the isolated D3DMetal-x86 CX_ROOT overlay for '\(selectedBottle?.bottle ?? "")'. /Applications/CrossOver.app was never modified."
            ))
        }
    }

    private var topBanner: some View {
        HStack(spacing: 8) {
            if let cx = service.bottlesResponse?.crossover {
                StatusPill(
                    label: cx.installed
                        ? l10n.t("CrossOver \(cx.version ?? "")（未修改本体）", "CrossOver \(cx.version ?? "") (Untouched)")
                        : l10n.t("未检测到 CrossOver", "CrossOver Not Found"),
                    ok: cx.installed
                )
            }
            if let rt = service.bottlesResponse?.runtime {
                StatusPill(
                    label: rt.ok
                        ? l10n.t("运行时就绪 (x86_64)", "Runtime Ready (x86_64)")
                        : l10n.t("缺少运行时文件", "Runtime Missing"),
                    ok: rt.ok
                )
            }
            Spacer(minLength: 8)
            Button {
                Task { await service.refreshBottles() }
            } label: {
                Label(l10n.t("刷新容器", "Refresh"), systemImage: "arrow.clockwise")
            }
            .controlSize(.small)
            .disabled(service.isBusy)
        }
        .padding(.horizontal, 14)
        .padding(.vertical, 9)
        .background(Color(nsColor: .controlBackgroundColor))
    }

    private var bottleListPane: some View {
        VStack(alignment: .leading, spacing: 0) {
            Text(l10n.t("CrossOver 容器", "CrossOver Bottles"))
                .font(.caption.bold())
                .foregroundStyle(.secondary)
                .padding(.horizontal, 12)
                .padding(.vertical, 8)

            Divider()

            ScrollView {
                LazyVStack(spacing: 4) {
                    if let bottles = service.bottlesResponse?.bottles, !bottles.isEmpty {
                        ForEach(bottles) { bottle in
                            let isSelected = bottle.bottle == service.selectedBottleName
                            Button {
                                service.selectBottle(bottle)
                            } label: {
                                HStack(spacing: 8) {
                                    Image(systemName: bottle.installed ? "checkmark.seal.fill" : "shippingbox")
                                        .foregroundStyle(bottle.installed ? .green : .secondary)
                                        .frame(width: 18)
                                    VStack(alignment: .leading, spacing: 2) {
                                        Text(bottle.bottle)
                                            .font(.subheadline.weight(.semibold))
                                            .foregroundStyle(.primary)
                                            .lineLimit(1)
                                            .truncationMode(.tail)
                                        HStack(spacing: 6) {
                                            Text(bottle.installed
                                                 ? "D3DMetal-x86"
                                                 : l10n.t("原生 (\(bottle.cxGraphicsBackend ?? "默认"))", "Stock (\(bottle.cxGraphicsBackend ?? "default"))"))
                                                .font(.caption2)
                                                .foregroundStyle(bottle.installed ? .green : .secondary)
                                                .lineLimit(1)
                                            if bottle.checksumOk == false {
                                                Text(l10n.t("校验失败", "Mismatch"))
                                                    .font(.caption2)
                                                    .foregroundStyle(.red)
                                            }
                                        }
                                    }
                                    Spacer(minLength: 0)
                                }
                                .padding(.horizontal, 10)
                                .padding(.vertical, 8)
                                .frame(maxWidth: .infinity, alignment: .leading)
                                .background(
                                    RoundedRectangle(cornerRadius: 7, style: .continuous)
                                        .fill(isSelected ? Color.accentColor.opacity(0.18) : Color.clear)
                                )
                                .overlay(
                                    RoundedRectangle(cornerRadius: 7, style: .continuous)
                                        .stroke(isSelected ? Color.accentColor.opacity(0.45) : Color.clear, lineWidth: 1)
                                )
                                .contentShape(Rectangle())
                            }
                            .buttonStyle(.plain)
                        }
                    } else {
                        Text(l10n.t(
                            "未在 ~/Library/Application Support/CrossOver/Bottles 下找到容器",
                            "No CrossOver bottles found under ~/Library/Application Support/CrossOver/Bottles"
                        ))
                        .font(.caption)
                        .foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                        .padding(12)
                    }
                }
                .padding(8)
            }
        }
        .frame(width: 224)
        .frame(maxHeight: .infinity, alignment: .topLeading)
    }

    private var detailColumn: some View {
        VStack(spacing: 0) {
            if let bottle = selectedBottle {
                ScrollView {
                    VStack(alignment: .leading, spacing: 12) {
                        statusHeaderCard(bottle)
                        optionsGrid
                    }
                    .padding(14)
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
                .frame(minWidth: 0, maxWidth: .infinity, maxHeight: .infinity)

                Divider()
                actionBar(bottle)

                if showConsole {
                    Divider()
                    consolePane
                        .frame(height: 125)
                }
            } else {
                ContentUnavailableView(
                    l10n.t("请选择一个 CrossOver 容器", "Select a CrossOver Bottle"),
                    systemImage: "shippingbox",
                    description: Text(l10n.t(
                        "从左侧选择一个容器以部署隔离版 D3DMetal-x86 补丁，或配置 Metal HUD、MetalFX、DXR 与同步选项。",
                        "Choose a bottle on the left to install isolated D3DMetal-x86 or configure Metal HUD, MetalFX, DXR, and sync options."
                    ))
                )
                .frame(maxWidth: .infinity, maxHeight: .infinity)
            }
        }
        .frame(minWidth: 0, maxWidth: .infinity, maxHeight: .infinity)
    }

    private func statusHeaderCard(_ bottle: BottleInfo) -> some View {
        GroupBox {
            VStack(alignment: .leading, spacing: 7) {
                HStack(spacing: 10) {
                    Text(bottle.bottle)
                        .font(.title3.bold())
                        .lineLimit(1)
                        .truncationMode(.tail)
                    Spacer(minLength: 8)
                    StatusPill(
                        label: bottle.installed
                            ? l10n.t("D3DMetal-x86 已激活", "D3DMetal-x86 Active")
                            : l10n.t("原生容器", "Stock Bottle"),
                        ok: bottle.installed
                    )
                }

                CompactInfoRow(
                    label: l10n.t("容器路径", "Bottle Path"),
                    value: bottle.bottlePath,
                    monospaced: true
                )
                CompactInfoRow(
                    label: "CX_GRAPHICS_BACKEND",
                    value: bottle.cxGraphicsBackend ?? l10n.t("<未设置>", "<unset>"),
                    monospaced: true
                )
                CompactInfoRow(
                    label: l10n.t("CX_ROOT 叠加层", "CX_ROOT Overlay"),
                    value: bottle.cxRoot ?? l10n.t("<原生 CrossOver>", "<stock CrossOver>"),
                    monospaced: true
                )
                CompactInfoRow(
                    label: l10n.t("二进制完整性", "Binary Integrity"),
                    value: bottle.checksumOk.map {
                        $0
                        ? l10n.t("SHA-256 校验通过（8 个 DLL + winemetal.so）", "SHA-256 Verified (8 DLLs + winemetal.so)")
                        : l10n.t("校验不匹配：\(bottle.mismatches.joined(separator: ", "))", "Mismatch: \(bottle.mismatches.joined(separator: ", "))")
                    } ?? l10n.t("尚未安装补丁", "Not installed"),
                    valueColor: bottle.checksumOk == true ? .green : (bottle.checksumOk == false ? .red : .secondary)
                )

                HStack(spacing: 8) {
                    Button(l10n.t("打开容器文件夹", "Open Bottle Folder")) {
                        service.revealInFinder(path: bottle.bottlePath)
                    }
                    .controlSize(.small)
                    if let overlay = bottle.cxRoot {
                        Button(l10n.t("打开叠加层目录", "Open Overlay Folder")) {
                            service.revealInFinder(path: overlay)
                        }
                        .controlSize(.small)
                    }
                }
                .padding(.top, 2)
            }
            .padding(6)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    private var optionsGrid: some View {
        VStack(alignment: .leading, spacing: 12) {
            GroupBox(l10n.t("性能监视器与超分设置", "Performance HUD & Upscaling")) {
                VStack(alignment: .leading, spacing: 6) {
                    SettingToggleRow(
                        title: l10n.t("Metal 性能监视器", "Metal Performance HUD"),
                        subtitle: "MTL_HUD_ENABLED=1",
                        isOn: $service.editedOptions.hud
                    )
                    Divider()
                    SettingToggleRow(
                        title: l10n.t("D3DMetal-x86 扩展 HUD 遥测", "Extended D3DMetal-x86 HUD Telemetry"),
                        subtitle: l10n.t(
                            "在 Release 版本中也显示真实帧率、AMD GPU 耗时、非统一显存 (Non-UMA)、常驻模式、MetalFX、DXR 与 PSO 命中数",
                            "Displays FPS, AMD GPU ms, Non-UMA VRAM, Residency mode, MetalFX, DXR tier & PSO hits in Release builds"
                        ),
                        isOn: $service.editedOptions.extendedHud
                    )
                    Divider()
                    SettingToggleRow(
                        title: l10n.t("MetalFX / DLSS 兼容模式", "MetalFX / DLSS Compatibility"),
                        subtitle: "MULLION_ENABLE_NVEXT=1, D3DM_ENABLE_METALFX=1",
                        isOn: $service.editedOptions.metalfx
                    )
                    Divider()
                    SettingToggleRow(
                        title: l10n.t("MetalFX 空间交换链超分", "MetalFX Spatial Swapchain Upscaling"),
                        subtitle: "MULLION_METALFX_SPATIAL_SWAPCHAIN=1",
                        isOn: $service.editedOptions.metalfxSpatial
                    )
                    if service.editedOptions.metalfxSpatial {
                        HStack(spacing: 10) {
                            Text(l10n.t("空间放大倍率：", "Spatial Upscale Factor:"))
                                .font(.caption)
                                .foregroundStyle(.secondary)
                            Slider(value: $service.editedOptions.metalfxSpatialFactor, in: 1.0...3.0, step: 0.25)
                                .frame(maxWidth: 220)
                            Text(String(format: "%.2fx", service.editedOptions.metalfxSpatialFactor))
                                .font(.caption.monospacedDigit())
                                .frame(width: 48, alignment: .trailing)
                        }
                        .padding(.top, 2)
                    }
                }
                .padding(6)
                .frame(maxWidth: .infinity, alignment: .leading)
            }

            GroupBox(l10n.t("D3D12 引擎、同步与诊断", "D3D12 Engine, Sync & Diagnostics")) {
                VStack(alignment: .leading, spacing: 6) {
                    SettingToggleRow(
                        title: l10n.t("启用 D3D12 光线追踪 (DXR)", "Enable D3D12 Raytracing Tier"),
                        subtitle: l10n.t(
                            "关闭将写入 MULLION_D3D12_RAYTRACING=0 与 D3DM_SUPPORT_DXR=0，可避免部分游戏光追管线编译卡顿",
                            "Unchecking sets MULLION_D3D12_RAYTRACING=0 & D3DM_SUPPORT_DXR=0 to skip optional RT PSO overhead"
                        ),
                        isOn: $service.editedOptions.dxrEnabled
                    )
                    Divider()
                    SettingToggleRow(
                        title: l10n.t("AMD GPU 执行错误诊断", "AMD GPU Execution Error Reporting"),
                        subtitle: l10n.t(
                            "启用 MULLION_D3D12_GPU_ERRORS=1（已知可缓解 AMD 间接 Mesh 着色器超时）",
                            "Sets MULLION_D3D12_GPU_ERRORS=1 (known workaround for AMD indirect-mesh timeouts)"
                        ),
                        isOn: $service.editedOptions.gpuErrors
                    )
                    Divider()
                    SettingToggleRow(
                        title: l10n.t("启用 WINEMSYNC 同步", "Enable WINEMSYNC=1"),
                        subtitle: l10n.t("推荐现代多核游戏使用以降低 Wine 同步开销", "Lower-overhead Mach-semaphore synchronization for modern games"),
                        isOn: $service.editedOptions.msync
                    )
                    Divider()
                    SettingToggleRow(
                        title: l10n.t("启用 WINEESYNC 同步", "Enable WINEESYNC=1"),
                        subtitle: "WINEESYNC=1",
                        isOn: $service.editedOptions.esync
                    )
                    Divider()
                    SettingToggleRow(
                        title: l10n.t("Metal API 验证层", "Metal API Validation Layer"),
                        subtitle: l10n.t("开启 MTL_DEBUG_LAYER=1（仅调试用，会显著降低帧率）", "Sets MTL_DEBUG_LAYER=1 (debugging only; adds runtime overhead)"),
                        isOn: $service.editedOptions.debugMetal
                    )
                    Divider()
                    SettingToggleRow(
                        title: l10n.t("优先加载容器原生 VC++ 2015–2022 运行库", "Prefer Native VC++ 2015–2022 Runtime"),
                        subtitle: l10n.t(
                            "将 msvcp140*/vcruntime140* 设为 native,builtin，修复 UE5 游戏（如《影之刃零》）误报缺少 VC++ 运行库弹窗",
                            "Sets msvcp140*/vcruntime140* to native,builtin in Wine DllOverrides (fixes UE5 VC++ redist check on CrossOver)"
                        ),
                        isOn: $service.editedOptions.nativeVcruntime
                    )
                }
                .padding(6)
                .frame(maxWidth: .infinity, alignment: .leading)
            }

            GroupBox(l10n.t("自定义路径（可选）", "Custom Paths (Optional)")) {
                VStack(alignment: .leading, spacing: 8) {
                    pathField(
                        title: l10n.t("着色器缓存目录", "Shader Cache Dir"),
                        placeholder: l10n.t("默认按可执行文件存放在 Darwin 缓存目录", "Default per-exe Darwin cache"),
                        text: $service.editedOptions.cacheDir
                    )
                    pathField(
                        title: l10n.t("运行日志目录", "Mullion Log Dir"),
                        placeholder: l10n.t("留空则关闭磁盘日志输出", "Disabled (leave blank unless debugging)"),
                        text: $service.editedOptions.logDir
                    )
                }
                .padding(6)
                .frame(maxWidth: .infinity, alignment: .leading)
            }
        }
    }

    private func pathField(title: String, placeholder: String, text: Binding<String>) -> some View {
        HStack(spacing: 8) {
            Text(title)
                .font(.caption)
                .frame(width: 105, alignment: .leading)
            TextField(placeholder, text: text)
                .textFieldStyle(.roundedBorder)
                .font(.caption.monospaced())
            Button(l10n.t("选择…", "Choose…")) {
                if let dir = pickDirectory() {
                    text.wrappedValue = dir
                }
            }
            .controlSize(.small)
            if !text.wrappedValue.isEmpty {
                Button(l10n.t("清除", "Clear")) {
                    text.wrappedValue = ""
                }
                .controlSize(.small)
            }
        }
    }

    private func actionBar(_ bottle: BottleInfo) -> some View {
        HStack(spacing: 10) {
            Button {
                showConsole = true
                Task { await service.applyPatch(bottleName: bottle.bottle, options: service.editedOptions) }
            } label: {
                Label(
                    bottle.installed
                        ? l10n.t("应用补丁与配置", "Apply Updates")
                        : l10n.t("安装 D3DMetal-x86 补丁", "Install Patch"),
                    systemImage: "checkmark.circle.fill"
                )
            }
            .buttonStyle(.borderedProminent)
            .disabled(service.isBusy || !(service.bottlesResponse?.runtime.ok ?? false))

            Button(role: .destructive) {
                confirmRestore = true
            } label: {
                Label(l10n.t("恢复原生容器", "Restore Stock"), systemImage: "arrow.uturn.backward")
            }
            .disabled(service.isBusy || (!bottle.installed && !bottle.backupPresent))

            if service.isBusy {
                ProgressView()
                    .controlSize(.small)
            }

            Spacer(minLength: 8)

            Button {
                showConsole.toggle()
            } label: {
                Label(
                    l10n.t("控制台日志", "Console"),
                    systemImage: showConsole ? "chevron.down" : "chevron.up"
                )
            }
            .controlSize(.small)
        }
        .padding(.horizontal, 14)
        .padding(.vertical, 10)
        .background(Color(nsColor: .controlBackgroundColor))
    }

    private var consolePane: some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack {
                Text(l10n.t("命令输出日志", "Patcher Output"))
                    .font(.caption.bold())
                    .foregroundStyle(.secondary)
                Spacer()
                Button(l10n.t("清空", "Clear")) { service.consoleLog = "" }
                    .buttonStyle(.borderless)
                    .font(.caption)
            }
            .padding(.horizontal, 12)
            .padding(.top, 6)

            ScrollView {
                Text(service.consoleLog.isEmpty ? l10n.t("就绪。", "Ready.") : service.consoleLog)
                    .font(.system(.caption, design: .monospaced))
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(.horizontal, 12)
                    .padding(.bottom, 8)
                    .textSelection(.enabled)
            }
        }
        .background(Color(nsColor: .textBackgroundColor))
    }

    private func pickDirectory() -> String? {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.allowsMultipleSelection = false
        panel.canCreateDirectories = true
        return panel.runModal() == .OK ? panel.url?.path : nil
    }
}
