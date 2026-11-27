import SwiftUI

enum AppLanguage: String, CaseIterable, Identifiable {
    case zhHans = "zh-Hans"
    case en = "en"

    var id: String { rawValue }

    var displayName: String {
        switch self {
        case .zhHans: return "简体中文"
        case .en: return "English"
        }
    }
}

@MainActor
final class L10n: ObservableObject {
    private static let defaultsKey = "appLanguage"

    @Published var language: AppLanguage {
        didSet {
            UserDefaults.standard.set(language.rawValue, forKey: Self.defaultsKey)
        }
    }

    init() {
        if let saved = UserDefaults.standard.string(forKey: Self.defaultsKey),
           let parsed = AppLanguage(rawValue: saved) {
            self.language = parsed
        } else if let argLang = Self.commandLineLanguage() {
            self.language = argLang
        } else {
            let preferred = Locale.preferredLanguages.first?.lowercased() ?? ""
            self.language = preferred.hasPrefix("zh") ? .zhHans : .en
        }
    }

    private static func commandLineLanguage() -> AppLanguage? {
        if let saved = UserDefaults.standard.string(forKey: defaultsKey),
           let parsed = AppLanguage(rawValue: saved) {
            return parsed
        }
        return nil
    }

    func t(_ zh: String, _ en: String) -> String {
        language == .zhHans ? zh : en
    }
}

struct SettingToggleRow: View {
    let title: String
    let subtitle: String?
    @Binding var isOn: Bool

    init(title: String, subtitle: String? = nil, isOn: Binding<Bool>) {
        self.title = title
        self.subtitle = subtitle
        self._isOn = isOn
    }

    var body: some View {
        HStack(alignment: .center, spacing: 12) {
            VStack(alignment: .leading, spacing: 2) {
                Text(title)
                    .font(.body)
                    .fixedSize(horizontal: false, vertical: true)
                if let subtitle, !subtitle.isEmpty {
                    Text(subtitle)
                        .font(.caption)
                        .foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)

            Toggle("", isOn: $isOn)
                .labelsHidden()
                .toggleStyle(.switch)
                .controlSize(.small)
        }
        .padding(.vertical, 2)
    }
}

struct CompactInfoRow: View {
    let label: String
    let value: String
    var valueColor: Color = .primary
    var monospaced: Bool = false

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: 10) {
            Text(label)
                .font(.caption)
                .foregroundStyle(.secondary)
                .frame(width: 132, alignment: .leading)
                .fixedSize(horizontal: false, vertical: true)
            Text(value)
                .font(monospaced ? .caption.monospaced() : .caption)
                .foregroundStyle(valueColor)
                .textSelection(.enabled)
                .lineLimit(2)
                .truncationMode(.middle)
                .frame(maxWidth: .infinity, alignment: .leading)
        }
    }
}

struct StatusPill: View {
    let label: String
    let ok: Bool

    var body: some View {
        HStack(spacing: 6) {
            Circle()
                .fill(ok ? Color.green : Color.orange)
                .frame(width: 7, height: 7)
            Text(label)
                .font(.caption.weight(.medium))
                .lineLimit(1)
        }
        .fixedSize(horizontal: true, vertical: false)
        .padding(.horizontal, 10)
        .padding(.vertical, 4)
        .background(Capsule().fill((ok ? Color.green : Color.orange).opacity(0.15)))
    }
}
