import AppKit
import SwiftUI

final class AppDelegate: NSObject, NSApplicationDelegate {
    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApplication.shared.setActivationPolicy(.regular)
        NSApplication.shared.activate(ignoringOtherApps: true)
        DispatchQueue.main.async {
            for window in NSApplication.shared.windows {
                window.minSize = NSSize(width: 940, height: 640)
                let cur = window.frame
                if cur.width < 1060 || cur.height < 720 {
                    let targetW = max(cur.width, 1080)
                    let targetH = max(cur.height, 740)
                    window.setFrame(
                        NSRect(x: cur.origin.x, y: cur.origin.y - (targetH - cur.height), width: targetW, height: targetH),
                        display: true
                    )
                }
            }
        }
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        true
    }
}

@main
struct GPTKx86PatcherApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) var appDelegate
    @StateObject private var service = BackendService()
    @StateObject private var l10n = L10n()
    @State private var selectedTab: PatcherTab = .bottles

    var body: some Scene {
        WindowGroup("GPTK-x86 Patcher") {
            HStack(spacing: 0) {
                sidebar
                Divider()
                detailArea
            }
            .frame(minWidth: 940, minHeight: 640)
            .environmentObject(l10n)
            .task {
                await service.refreshAll()
            }
        }
        .defaultSize(width: 1100, height: 740)
    }

    private var sidebar: some View {
        VStack(alignment: .leading, spacing: 10) {
            VStack(alignment: .leading, spacing: 2) {
                Text("GPTK-x86 Patcher")
                    .font(.headline.bold())
                    .lineLimit(1)
                Text(l10n.t("D3DMetal-x86 控制中心", "D3DMetal-x86 Control"))
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .lineLimit(1)
            }
            .padding(.horizontal, 14)
            .padding(.top, 14)

            Divider()
                .padding(.horizontal, 10)

            VStack(spacing: 4) {
                ForEach(PatcherTab.allCases) { tab in
                    Button {
                        selectedTab = tab
                    } label: {
                        HStack(spacing: 9) {
                            Image(systemName: tab.symbol)
                                .frame(width: 18, alignment: .center)
                            Text(tab.title(l10n))
                                .font(.body.weight(selectedTab == tab ? .semibold : .regular))
                                .lineLimit(1)
                            Spacer(minLength: 0)
                        }
                        .padding(.horizontal, 10)
                        .padding(.vertical, 7)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .background(
                            RoundedRectangle(cornerRadius: 7, style: .continuous)
                                .fill(selectedTab == tab ? Color.accentColor.opacity(0.20) : Color.clear)
                        )
                        .foregroundStyle(selectedTab == tab ? Color.accentColor : Color.primary)
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                }
            }
            .padding(.horizontal, 8)

            Spacer(minLength: 0)

            VStack(alignment: .leading, spacing: 8) {
                Divider()
                VStack(alignment: .leading, spacing: 4) {
                    Text(l10n.t("界面语言 / Language", "Language / 语言"))
                        .font(.caption2)
                        .foregroundStyle(.secondary)
                    Picker("", selection: $l10n.language) {
                        ForEach(AppLanguage.allCases) { lang in
                            Text(lang.displayName).tag(lang)
                        }
                    }
                    .labelsHidden()
                    .pickerStyle(.segmented)
                    .controlSize(.small)
                }
                Text("macOS 26 x86_64 · Metal 3")
                    .font(.caption2)
                    .foregroundStyle(.secondary)
                    .lineLimit(1)
            }
            .padding(12)
        }
        .frame(width: 196)
        .frame(maxHeight: .infinity, alignment: .topLeading)
        .background(Color(nsColor: .controlBackgroundColor))
    }

    private var detailArea: some View {
        VStack(spacing: 0) {
            if let err = service.lastError, !err.isEmpty {
                HStack(spacing: 8) {
                    Image(systemName: "exclamationmark.triangle.fill")
                        .foregroundStyle(.yellow)
                    Text(err)
                        .font(.caption)
                        .lineLimit(2)
                        .frame(maxWidth: .infinity, alignment: .leading)
                    Button(l10n.t("关闭", "Dismiss")) {
                        service.lastError = nil
                    }
                    .buttonStyle(.borderless)
                    .font(.caption)
                }
                .padding(.horizontal, 14)
                .padding(.vertical, 6)
                .background(Color.orange.opacity(0.16))
                Divider()
            }

            switch selectedTab {
            case .bottles:
                BottlesView(service: service)
            case .launcher:
                LauncherView(service: service)
            case .cache:
                CacheView(service: service)
            case .doctor:
                DoctorView(service: service)
            }
        }
        .frame(minWidth: 0, maxWidth: .infinity, maxHeight: .infinity)
        .background(Color(nsColor: .windowBackgroundColor))
    }
}
