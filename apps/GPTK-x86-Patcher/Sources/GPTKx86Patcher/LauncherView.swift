import AppKit
import SwiftUI
import UniformTypeIdentifiers

struct LauncherView: View {
    @ObservedObject var service: BackendService
    @EnvironmentObject var l10n: L10n
    @State private var config = LauncherConfig()
    @State private var didSeedBottle = false

    private let overrideColumns = [
        GridItem(.flexible(minimum: 150), spacing: 14, alignment: .leading),
        GridItem(.flexible(minimum: 150), spacing: 14, alignment: .leading),
    ]

    var body: some View {
        VStack(spacing: 0) {
            ScrollView {
                VStack(alignment: .leading, spacing: 12) {
                    targetCard
                    programCard
                    overridesCard
                }
                .padding(14)
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            .frame(minWidth: 0, maxWidth: .infinity, maxHeight: .infinity)

            Divider()
            launchBar
            Divider()
            logPane
                .frame(height: 170)
        }
        .frame(minWidth: 0, maxWidth: .infinity, maxHeight: .infinity)
        .onAppear {
            if !didSeedBottle {
                seedSelectedBottle()
                didSeedBottle = true
            }
        }
        .onChange(of: service.bottlesResponse?.bottles) { _, _ in
            if config.selectedBottle.isEmpty {
                seedSelectedBottle()
            }
        }
    }

    private func seedSelectedBottle() {
        if let first = service.bottlesResponse?.bottles.first {
            config.selectedBottle = service.selectedBottleName.isEmpty ? first.bottle : service.selectedBottleName
            if let matched = service.bottlesResponse?.bottles.first(where: { $0.bottle == config.selectedBottle }) {
                config.options = matched.options
            }
        }
    }

    private var targetCard: some View {
        GroupBox(l10n.t("目标运行环境", "Target Runtime Environment")) {
            VStack(alignment: .leading, spacing: 10) {
                Picker("", selection: $config.mode) {
                    ForEach(LaunchTargetMode.allCases) { m in
                        Text(m.title(l10n)).tag(m)
                    }
                }
                .labelsHidden()
                .pickerStyle(.segmented)

                if config.mode == .crossoverBottle {
                    HStack(spacing: 8) {
                        Text(l10n.t("目标容器：", "Bottle:"))
                            .font(.caption)
                            .frame(width: 90, alignment: .leading)
                        Picker("", selection: $config.selectedBottle) {
                            ForEach(service.bottlesResponse?.bottles ?? []) { b in
                                Text("\(b.bottle) (\(b.installed ? "D3DMetal-x86" : l10n.t("原生", "Stock")))")
                                    .tag(b.bottle)
                            }
                        }
                        .labelsHidden()
                        .onChange(of: config.selectedBottle) { _, newName in
                            if let match = service.bottlesResponse?.bottles.first(where: { $0.bottle == newName }) {
                                config.options = match.options
                            }
                        }
                    }
                } else {
                    pathPickerRow(title: l10n.t("Wine 根目录：", "Wine Root:"), placeholder: "/path/to/wine", text: $config.wineRoot, chooseFile: false)
                    pathPickerRow(title: "WINEPREFIX：", placeholder: "/path/to/prefix", text: $config.winePrefix, chooseFile: false)
                }
            }
            .padding(6)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    private var programCard: some View {
        GroupBox(l10n.t("Windows 可执行程序", "Windows Executable")) {
            VStack(alignment: .leading, spacing: 10) {
                pathPickerRow(
                    title: l10n.t("程序路径：", "Executable:"),
                    placeholder: l10n.t("例如 C:\\game.exe 或 /path/to/app.exe", "C:\\path\\to\\game.exe or /path/to/app.exe"),
                    text: $config.exePath,
                    chooseFile: true
                )
                HStack(spacing: 8) {
                    Text(l10n.t("启动参数：", "Arguments:"))
                        .font(.caption)
                        .frame(width: 90, alignment: .leading)
                    TextField(l10n.t("可选命令行参数（例如 --selftest）", "Optional CLI arguments (e.g. --selftest)"), text: $config.argumentsText)
                        .textFieldStyle(.roundedBorder)
                        .font(.callout.monospaced())
                }
            }
            .padding(6)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    private var overridesCard: some View {
        GroupBox(l10n.t("单次启动覆盖选项", "Per-Launch Overrides")) {
            VStack(alignment: .leading, spacing: 10) {
                LazyVGrid(columns: overrideColumns, alignment: .leading, spacing: 8) {
                    Toggle(l10n.t("Metal 性能监视器 (HUD)", "Metal HUD"), isOn: $config.options.hud)
                    Toggle(l10n.t("扩展 D3DMetal HUD 信息", "Extended HUD"), isOn: $config.options.extendedHud)
                    Toggle(l10n.t("MetalFX / DLSS 兼容", "MetalFX Compat"), isOn: $config.options.metalfx)
                    Toggle(l10n.t("MetalFX 空间超分", "Spatial Upscale"), isOn: $config.options.metalfxSpatial)
                    Toggle(l10n.t("启用 DXR 光线追踪", "DXR Raytracing"), isOn: $config.options.dxrEnabled)
                    Toggle("WINEMSYNC=1", isOn: $config.options.msync)
                    Toggle("WINEESYNC=1", isOn: $config.options.esync)
                    Toggle(l10n.t("AMD GPU 错误报告", "AMD GPU Errors"), isOn: $config.options.gpuErrors)
                    Toggle(l10n.t("Metal 验证层 (DEBUG)", "MTL_DEBUG_LAYER"), isOn: $config.options.debugMetal)
                    Toggle(l10n.t("禁用着色器磁盘缓存", "Disable Shader Cache"), isOn: $config.noCache)
                    Toggle(l10n.t("启用 Mullion 性能剖析", "Mullion Profile"), isOn: $config.profile)
                }

                if config.options.metalfxSpatial {
                    HStack(spacing: 10) {
                        Text(l10n.t("空间放大倍率：", "Spatial Factor:"))
                            .font(.caption)
                            .foregroundStyle(.secondary)
                        Slider(value: $config.options.metalfxSpatialFactor, in: 1.0...3.0, step: 0.25)
                            .frame(maxWidth: 220)
                        Text(String(format: "%.2fx", config.options.metalfxSpatialFactor))
                            .font(.caption.monospacedDigit())
                    }
                }

                pathPickerRow(
                    title: l10n.t("日志目录：", "Log Dir:"),
                    placeholder: l10n.t("可选 MULLION_LOG_PATH", "Optional MULLION_LOG_PATH"),
                    text: $config.options.logDir,
                    chooseFile: false
                )
            }
            .padding(6)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    private var launchBar: some View {
        HStack(spacing: 10) {
            Button {
                service.launchExecutable(config: config)
            } label: {
                Label(l10n.t("启动程序", "Launch Executable"), systemImage: "play.fill")
            }
            .buttonStyle(.borderedProminent)
            .disabled(service.isGameRunning || config.exePath.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)

            Button {
                Task { await service.runDryPreview(config: config) }
            } label: {
                Label(l10n.t("预览命令 (--dry-run)", "Preview Command (--dry-run)"), systemImage: "terminal")
            }
            .disabled(config.exePath.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)

            Button(role: .destructive) {
                service.stopRunningGame()
            } label: {
                Label(l10n.t("终止", "Stop"), systemImage: "stop.fill")
            }
            .disabled(!service.isGameRunning)

            if service.isGameRunning {
                ProgressView()
                    .controlSize(.small)
                Text(l10n.t("运行中…", "Running…"))
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
            Spacer(minLength: 0)
        }
        .padding(.horizontal, 14)
        .padding(.vertical, 9)
        .background(Color(nsColor: .controlBackgroundColor))
    }

    private var logPane: some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack {
                Text(l10n.t("启动输出日志", "Launch Output"))
                    .font(.caption.bold())
                    .foregroundStyle(.secondary)
                Spacer()
                Button(l10n.t("复制日志", "Copy Log")) {
                    NSPasteboard.general.clearContents()
                    NSPasteboard.general.setString(service.launcherLog, forType: .string)
                }
                .buttonStyle(.borderless)
                .font(.caption)
                Button(l10n.t("清空", "Clear")) { service.launcherLog = "" }
                    .buttonStyle(.borderless)
                    .font(.caption)
            }
            .padding(.horizontal, 12)
            .padding(.top, 6)

            ScrollView {
                Text(service.launcherLog.isEmpty ? l10n.t("尚未启动程序。", "No process launched yet.") : service.launcherLog)
                    .font(.system(.caption, design: .monospaced))
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(.horizontal, 12)
                    .padding(.bottom, 8)
                    .textSelection(.enabled)
            }
        }
        .background(Color(nsColor: .textBackgroundColor))
    }

    private func pathPickerRow(title: String, placeholder: String, text: Binding<String>, chooseFile: Bool) -> some View {
        HStack(spacing: 8) {
            Text(title)
                .font(.caption)
                .frame(width: 90, alignment: .leading)
            TextField(placeholder, text: text)
                .textFieldStyle(.roundedBorder)
                .font(.caption.monospaced())
            Button(l10n.t("浏览…", "Browse…")) {
                let panel = NSOpenPanel()
                panel.canChooseFiles = chooseFile
                panel.canChooseDirectories = !chooseFile
                panel.allowsMultipleSelection = false
                if chooseFile, let exeType = UTType(filenameExtension: "exe") {
                    panel.allowedContentTypes = [exeType]
                }
                if panel.runModal() == .OK, let path = panel.url?.path {
                    text.wrappedValue = path
                }
            }
            .controlSize(.small)
        }
    }
}
