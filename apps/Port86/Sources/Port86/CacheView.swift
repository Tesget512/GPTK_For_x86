import AppKit
import SwiftUI
import UniformTypeIdentifiers

struct CacheView: View {
    @ObservedObject var service: BackendService
    @EnvironmentObject var l10n: L10n
    @State private var selectedEntryPath: String?
    @State private var confirmCleanAll = false

    private var selectedEntry: CacheEntry? {
        service.cacheResponse?.entries.first(where: { $0.path == selectedEntryPath })
    }

    var body: some View {
        VStack(spacing: 0) {
            headerBar
            Divider()
            HStack(spacing: 0) {
                entryList
                Divider()
                detailPane
            }
            .frame(minWidth: 0, maxWidth: .infinity, maxHeight: .infinity)
        }
        .confirmationDialog(
            l10n.t("清理全部着色器与管线缓存？", "Clean All Shader & Pipeline Caches?"),
            isPresented: $confirmCleanAll,
            titleVisibility: .visible
        ) {
            Button(l10n.t("删除所有缓存着色器与归档", "Delete All Cached Shaders & Archives"), role: .destructive) {
                Task { await service.cleanCache(exe: nil, staleOnly: false, all: true) }
            }
            Button(l10n.t("取消", "Cancel"), role: .cancel) {}
        } message: {
            Text(l10n.t(
                "清理后游戏下次启动将重新编译着色器并生成 MTLBinaryArchive。",
                "Games will recompile shaders and rebuild MTLBinaryArchives on their next launch."
            ))
        }
    }

    private var headerBar: some View {
        HStack(spacing: 10) {
            if let cache = service.cacheResponse {
                VStack(alignment: .leading, spacing: 2) {
                    Text(l10n.t(
                        "缓存总计：\(formatByteCount(cache.totalBytes)) · 共 \(cache.entries.count) 个目标 (AIRCONV v\(cache.airconvVersion) · shaders_310.v\(cache.airconvVersion).db)",
                        "Total Cache: \(formatByteCount(cache.totalBytes)) across \(cache.entries.count) targets (AIRCONV v\(cache.airconvVersion) · shaders_310.v\(cache.airconvVersion).db)"
                    ))
                    .font(.subheadline.bold())
                    .lineLimit(1)
                    Text(cache.cacheRoot)
                        .font(.caption.monospaced())
                        .foregroundStyle(.secondary)
                        .lineLimit(1)
                        .truncationMode(.middle)
                }
                .frame(minWidth: 0, maxWidth: .infinity, alignment: .leading)
            } else {
                Text(l10n.t("着色器与 MTLBinaryArchive 缓存", "Shader & MTLBinaryArchive Cache"))
                    .font(.subheadline.bold())
                Spacer()
            }

            HStack(spacing: 6) {
                Button(l10n.t("导入…", "Import…")) {
                    importArchivePrompt()
                }
                .disabled(service.isBusy)

                Button(l10n.t("清理旧版本", "Clean Stale")) {
                    Task { await service.cleanCache(exe: nil, staleOnly: true, all: false) }
                }
                .disabled(service.isBusy)

                Button(l10n.t("全部清理", "Clean All"), role: .destructive) {
                    confirmCleanAll = true
                }
                .disabled(service.isBusy || (service.cacheResponse?.entries.isEmpty ?? true))

                Button {
                    Task { await service.refreshCache() }
                } label: {
                    Label(l10n.t("刷新", "Refresh"), systemImage: "arrow.clockwise")
                }
                .disabled(service.isBusy)
            }
            .controlSize(.small)
        }
        .padding(.horizontal, 14)
        .padding(.vertical, 9)
        .background(Color(nsColor: .controlBackgroundColor))
    }

    private var entryList: some View {
        VStack(alignment: .leading, spacing: 0) {
            Text(l10n.t("已缓存的可执行程序", "Cached Executables"))
                .font(.caption.bold())
                .foregroundStyle(.secondary)
                .padding(.horizontal, 12)
                .padding(.vertical, 8)
            Divider()

            ScrollView {
                LazyVStack(spacing: 4) {
                    if let entries = service.cacheResponse?.entries, !entries.isEmpty {
                        ForEach(entries) { ent in
                            let isSelected = ent.path == selectedEntryPath
                            Button {
                                selectedEntryPath = ent.path
                            } label: {
                                HStack(spacing: 8) {
                                    VStack(alignment: .leading, spacing: 2) {
                                        Text(ent.name)
                                            .font(.subheadline.weight(.semibold))
                                            .foregroundStyle(.primary)
                                            .lineLimit(1)
                                            .truncationMode(.tail)
                                        Text(l10n.t(
                                            "DB: \(ent.dbFiles.count) · 归档: \(ent.metallibs.count) · Metal: \(formatByteCount(ent.comAppleMetalBytes))",
                                            "DB: \(ent.dbFiles.count) · Archives: \(ent.metallibs.count) · Metal: \(formatByteCount(ent.comAppleMetalBytes))"
                                        ))
                                        .font(.caption2)
                                        .foregroundStyle(.secondary)
                                        .lineLimit(1)
                                    }
                                    Spacer(minLength: 4)
                                    Text(formatByteCount(ent.totalBytes))
                                        .font(.caption2.monospacedDigit())
                                        .foregroundStyle(.secondary)
                                }
                                .padding(.horizontal, 10)
                                .padding(.vertical, 7)
                                .frame(maxWidth: .infinity, alignment: .leading)
                                .background(
                                    RoundedRectangle(cornerRadius: 7, style: .continuous)
                                        .fill(isSelected ? Color.accentColor.opacity(0.18) : Color.clear)
                                )
                                .contentShape(Rectangle())
                            }
                            .buttonStyle(.plain)
                        }
                    } else {
                        Text(l10n.t("暂无缓存目标。", "No cached shader targets yet."))
                            .font(.caption)
                            .foregroundStyle(.secondary)
                            .padding(12)
                    }
                }
                .padding(8)
            }
        }
        .frame(width: 268)
        .frame(maxHeight: .infinity, alignment: .topLeading)
    }

    private var detailPane: some View {
        ScrollView {
            if let ent = selectedEntry {
                VStack(alignment: .leading, spacing: 12) {
                    GroupBox {
                        VStack(alignment: .leading, spacing: 7) {
                            HStack {
                                Text(ent.name)
                                    .font(.title3.bold())
                                    .lineLimit(1)
                                Spacer()
                                Text(formatByteCount(ent.totalBytes))
                                    .font(.headline.monospacedDigit())
                            }
                            CompactInfoRow(label: l10n.t("缓存路径", "Path"), value: ent.path, monospaced: true)
                            CompactInfoRow(label: l10n.t("SQLite 着色器库", "SQLite Shader DB Files"), value: "\(ent.dbFiles.count)")
                            CompactInfoRow(label: l10n.t("MTLBinaryArchive 分片", "MTLBinaryArchive Shards"), value: "\(ent.metallibs.count)")
                            CompactInfoRow(label: "com.apple.metal", value: formatByteCount(ent.comAppleMetalBytes))
                            CompactInfoRow(label: l10n.t("过期文件数", "Stale Items"), value: "\(ent.staleFiles.count + ent.gpuarchiverDirs.count)")
                        }
                        .padding(6)
                        .frame(maxWidth: .infinity, alignment: .leading)
                    }

                    HStack(spacing: 8) {
                        Button(l10n.t("在访达中显示", "Reveal in Finder")) {
                            service.revealInFinder(path: ent.path)
                        }
                        Button(l10n.t("导出缓存归档 (.tar.gz)…", "Export Cache Archive…")) {
                            exportArchivePrompt(exe: ent.name)
                        }
                        .disabled(service.isBusy)
                        Button(l10n.t("清理此程序缓存", "Clean Target"), role: .destructive) {
                            Task { await service.cleanCache(exe: ent.name, staleOnly: false, all: false) }
                        }
                        .disabled(service.isBusy)
                    }
                    .controlSize(.small)

                    if !ent.metallibs.isEmpty {
                        GroupBox(l10n.t("MTLBinaryArchive 管线分片 (.metallib)", "MTLBinaryArchive Shards (.metallib)")) {
                            VStack(alignment: .leading, spacing: 4) {
                                ForEach(ent.metallibs, id: \.name) { item in
                                    HStack {
                                        Text(item.name)
                                            .font(.caption.monospaced())
                                        Spacer()
                                        Text(formatByteCount(item.size))
                                            .font(.caption.monospacedDigit())
                                            .foregroundStyle(.secondary)
                                    }
                                }
                            }
                            .padding(6)
                            .frame(maxWidth: .infinity, alignment: .leading)
                        }
                    }
                }
                .padding(14)
                .frame(maxWidth: .infinity, alignment: .leading)
            } else {
                ContentUnavailableView(
                    l10n.t("选择一个已缓存的可执行程序", "Select a Cached Executable"),
                    systemImage: "internaldrive",
                    description: Text(l10n.t(
                        "查看 DXIL/DXBC SQLite 着色器缓存、MTLBinaryArchive 分片，或导出/导入归档以便跨设备迁移。",
                        "Inspect DXIL/DXBC SQLite caches, MTLBinaryArchive shards, or export/import caches between machines."
                    ))
                )
                .frame(maxWidth: .infinity, minHeight: 360)
            }
        }
        .frame(minWidth: 0, maxWidth: .infinity, maxHeight: .infinity)
    }

    private func exportArchivePrompt(exe: String) {
        let panel = NSSavePanel()
        panel.nameFieldStringValue = "\(exe)-shader-cache.tar.gz"
        panel.allowedContentTypes = [.gzip]
        if panel.runModal() == .OK, let dest = panel.url {
            Task { await service.exportCache(exe: exe, destinationURL: dest) }
        }
    }

    private func importArchivePrompt() {
        let panel = NSOpenPanel()
        panel.canChooseFiles = true
        panel.canChooseDirectories = false
        panel.allowedContentTypes = [.gzip]
        guard panel.runModal() == .OK, let archive = panel.url else { return }

        let alert = NSAlert()
        alert.messageText = l10n.t("目标可执行程序文件名", "Target Executable Name")
        alert.informativeText = l10n.t(
            "输入要导入着色器缓存的 Windows 可执行程序文件名（例如 game.exe）：",
            "Enter the Windows executable name (e.g. game.exe) to import the shader cache for:"
        )
        let field = NSTextField(frame: NSRect(x: 0, y: 0, width: 260, height: 24))
        field.stringValue = selectedEntry?.name ?? "game.exe"
        alert.accessoryView = field
        alert.addButton(withTitle: l10n.t("导入", "Import"))
        alert.addButton(withTitle: l10n.t("取消", "Cancel"))
        if alert.runModal() == .alertFirstButtonReturn {
            let target = field.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)
            if !target.isEmpty {
                Task { await service.importCache(archiveURL: archive, exe: target) }
            }
        }
    }
}
