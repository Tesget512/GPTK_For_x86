import AppKit
import SwiftUI
import UniformTypeIdentifiers

struct LauncherView: View {
    @ObservedObject var service: BackendService
    @EnvironmentObject var l10n: L10n
    @State private var config = LauncherConfig()
    @State private var didSeedBottle = false
    @State private var selectedWinePreset = "__custom__"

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
            seedWineEngineIfNeeded()
        }
        .onChange(of: config.mode) { _, newMode in
            if newMode == .customWine {
                seedWineEngineIfNeeded()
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

    private func seedWineEngineIfNeeded() {
        if config.wineRoot.isEmpty, let firstWine = service.detectedWineEngines.first {
            config.wineRoot = firstWine.wineRoot
            selectedWinePreset = firstWine.wineRoot
        }
    }

    private func normalizePickedWineRoot(_ rawPath: String) -> String {
        let fm = FileManager.default
        let url = URL(fileURLWithPath: rawPath)
        if url.pathExtension.lowercased() == "app" {
            let embeddedWine = url.appendingPathComponent("Contents/Resources/wine")
            if fm.fileExists(atPath: embeddedWine.path) {
                return embeddedWine.path
            }
        }
        return rawPath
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
                    if !service.detectedWineEngines.isEmpty {
                        HStack(spacing: 8) {
                            Text(l10n.t("已检测 Wine：", "Detected Wine:"))
                                .font(.caption)
                                .frame(width: 90, alignment: .leading)
                            Picker("", selection: $selectedWinePreset) {
                                ForEach(service.detectedWineEngines) { engine in
                                    Text("\(engine.name) (v\(engine.version))")
                                        .tag(engine.wineRoot)
                                }
                                Text(l10n.t("自定义路径…", "Custom Path…"))
                                    .tag("__custom__")
                            }
                            .labelsHidden()
                            .onChange(of: selectedWinePreset) { _, newValue in
                                if newValue != "__custom__" {
                                    config.wineRoot = newValue
                                }
                            }
                        }
                    }
                    wineRootPickerRow(
                        title: l10n.t("Wine 根目录：", "Wine Root:"),
                        placeholder: "/Applications/Wine Staging.app/Contents/Resources/wine",
                        text: $config.wineRoot
                    )
                    pathPickerRow(title: "WINEPREFIX：", placeholder: "/path/to/prefix", text: $config.winePrefix, chooseFile: false)
                    Text(l10n.t(
                        "支持 Gcenx macOS_Wine_builds（/Applications/Wine *.app）或自定义 Wine 根目录；启动时通过 WINEDLLPATH + WINEDLLOVERRIDES 挂载 D3DMetal-x86，不修改 Wine .app 本体。",
                        "Supports Gcenx macOS_Wine_builds (/Applications/Wine *.app) or custom Wine roots; mounts D3DMetal-x86 via WINEDLLPATH + WINEDLLOVERRIDES without modifying the Wine .app bundle."
                    ))
                    .font(.caption2)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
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

    private func wineRootPickerRow(title: String, placeholder: String, text: Binding<String>) -> some View {
        HStack(spacing: 8) {
            Text(title)
                .font(.caption)
                .frame(width: 90, alignment: .leading)
            TextField(placeholder, text: text)
                .textFieldStyle(.roundedBorder)
                .font(.caption.monospaced())
            Button(l10n.t("浏览…", "Browse…")) {
                let panel = NSOpenPanel()
                panel.canChooseFiles = true
                panel.canChooseDirectories = true
                panel.allowsMultipleSelection = false
                panel.allowedContentTypes = [.applicationBundle, .folder]
                if panel.runModal() == .OK, let rawPath = panel.url?.path {
                    let resolved = normalizePickedWineRoot(rawPath)
                    text.wrappedValue = resolved
                    selectedWinePreset = service.detectedWineEngines.contains(where: { $0.wineRoot == resolved }) ? resolved : "__custom__"
                }
            }
            .controlSize(.small)
        }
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
