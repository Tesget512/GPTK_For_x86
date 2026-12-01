import AppKit
import SwiftUI

struct DoctorView: View {
    @ObservedObject var service: BackendService
    @EnvironmentObject var l10n: L10n

    var body: some View {
        VStack(spacing: 0) {
            headerBar
            Divider()
            ScrollView {
                if let doc = service.doctorResponse {
                    VStack(alignment: .leading, spacing: 12) {
                        hostAndRuntimeCard(doc)
                        ForEach(doc.hardware.gpus) { gpu in
                            gpuCard(gpu)
                        }
                    }
                    .padding(14)
                    .frame(maxWidth: .infinity, alignment: .leading)
                } else {
                    ContentUnavailableView(
                        l10n.t("正在执行硬件探测…", "Running Hardware Probe…"),
                        systemImage: "stethoscope",
                        description: Text(l10n.t(
                            "正在检测 Metal 3 GPU 特性、CrossOver / 独立 Wine 安装及内置 D3DMetal-x86 二进制完整性。",
                            "Querying Metal 3 GPU capabilities, CrossOver / standalone Wine installs, and embedded D3DMetal-x86 binaries."
                        ))
                    )
                    .frame(maxWidth: .infinity, minHeight: 360)
                }
            }
            .frame(minWidth: 0, maxWidth: .infinity, maxHeight: .infinity)
        }
        .frame(minWidth: 0, maxWidth: .infinity, maxHeight: .infinity)
    }

    private var headerBar: some View {
        HStack(spacing: 10) {
            if let doc = service.doctorResponse {
                StatusPill(
                    label: doc.hardware.d3d12Ready
                        ? l10n.t("D3D12 Metal 3 就绪", "D3D12 Metal 3 Ready")
                        : l10n.t("未就绪", "Not Ready"),
                    ok: doc.hardware.d3d12Ready
                )
                Text(l10n.t("工具 \(doc.toolVersion) · AIRCONV v\(doc.airconvVersion)", "Tool \(doc.toolVersion) · AIRCONV v\(doc.airconvVersion)"))
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .lineLimit(1)
            }
            Spacer(minLength: 8)
            Button {
                NSPasteboard.general.clearContents()
                NSPasteboard.general.setString(service.rawDoctorJSON, forType: .string)
            } label: {
                Label(l10n.t("复制 JSON", "Copy JSON"), systemImage: "doc.on.doc")
            }
            .controlSize(.small)
            .disabled(service.rawDoctorJSON.isEmpty)

            Button {
                Task { await service.refreshDoctor() }
            } label: {
                Label(l10n.t("重新探测", "Re-run Probe"), systemImage: "arrow.clockwise")
            }
            .controlSize(.small)
            .disabled(service.isBusy)
        }
        .padding(.horizontal, 14)
        .padding(.vertical, 9)
        .background(Color(nsColor: .controlBackgroundColor))
    }

    private func hostAndRuntimeCard(_ doc: DoctorResponse) -> some View {
        GroupBox(l10n.t("主机平台、Wine 引擎与内置运行时", "Host Platform, Wine Engines & Embedded Runtime")) {
            VStack(alignment: .leading, spacing: 7) {
                CompactInfoRow(
                    label: l10n.t("处理器 / 架构", "CPU / Arch"),
                    value: "\(doc.hardware.host.cpuBrand) (\(doc.hardware.host.arch), Rosetta=\(doc.hardware.host.procTranslated == 1 ? l10n.t("是", "Yes") : l10n.t("原生 x86_64", "Native")))"
                )
                CompactInfoRow(
                    label: l10n.t("macOS 版本", "macOS"),
                    value: doc.hardware.host.osVersionString
                )
                CompactInfoRow(
                    label: "CrossOver",
                    value: doc.crossover.installed
                        ? "\(doc.crossover.path ?? "") (v\(doc.crossover.version ?? "?"), \(l10n.t("本体未修改", "untouched")))"
                        : l10n.t("未检测到", "Not detected")
                )
                CompactInfoRow(
                    label: l10n.t("独立 Wine 引擎", "Standalone Wine"),
                    value: doc.wineEngines.isEmpty
                        ? l10n.t("未检测到（支持 Gcenx /Applications/Wine *.app 或自定义路径）", "None detected (supports Gcenx /Applications/Wine *.app or custom path)")
                        : doc.wineEngines.map { "\($0.name) (v\($0.version), \($0.wineRoot))" }.joined(separator: "; ")
                )
                CompactInfoRow(
                    label: l10n.t("内置运行时", "Embedded Runtime"),
                    value: doc.runtime.ok
                        ? "\(doc.runtime.runtimeDir ?? "") [\(l10n.t("校验通过", "Verified"))]"
                        : (doc.runtime.error ?? l10n.t("无效", "Invalid")),
                    valueColor: doc.runtime.ok ? .primary : .red,
                    monospaced: true
                )
                CompactInfoRow(
                    label: l10n.t("着色器缓存", "Shader Cache"),
                    value: l10n.t(
                        "\(doc.shaderCache.exeCount) 个目标 · 共 \(formatByteCount(doc.shaderCache.totalBytes))",
                        "\(doc.shaderCache.exeCount) targets · \(formatByteCount(doc.shaderCache.totalBytes))"
                    )
                )
            }
            .padding(6)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    private func gpuCard(_ gpu: GPUInfo) -> some View {
        GroupBox {
            VStack(alignment: .leading, spacing: 8) {
                HStack(spacing: 8) {
                    Text(gpu.name)
                        .font(.title3.bold())
                        .lineLimit(1)
                    Text("\(gpu.vendorIdHex):\(gpu.deviceIdHex)")
                        .font(.caption.monospaced())
                        .foregroundStyle(.secondary)
                    Spacer()
                    StatusPill(
                        label: gpu.d3d12Summary.ready ? gpu.d3d12Summary.metalPath : l10n.t("不兼容", "Incompatible"),
                        ok: gpu.d3d12Summary.ready
                    )
                }

                CompactInfoRow(
                    label: l10n.t("显存模型", "Memory Model"),
                    value: "\(gpu.d3d12Summary.memoryModel) · \(l10n.t("工作集", "Working Set")) \(formatByteCount(gpu.recommendedMaxWorkingSetSize)) · \(l10n.t("单缓冲区上限", "Max Buffer")) \(formatByteCount(gpu.maxBufferLength))"
                )
                CompactInfoRow(label: l10n.t("常驻策略", "Residency Strategy"), value: gpu.d3d12Summary.residencyStrategy)
                CompactInfoRow(label: l10n.t("DXR 光追层级", "DXR Tier"), value: gpu.d3d12Summary.dxrTier)
                CompactInfoRow(
                    label: "MetalFX",
                    value: l10n.t(
                        "空间超分 (Spatial): \(yn(gpu.metalfx.spatialScaler)) · 时序超分 (Temporal): \(yn(gpu.metalfx.temporalScaler))",
                        "Spatial: \(yn(gpu.metalfx.spatialScaler)) · Temporal: \(yn(gpu.metalfx.temporalScaler))"
                    )
                )
                CompactInfoRow(
                    label: "MTLBinaryArchive",
                    value: gpu.binaryArchive.supported ? l10n.t("支持", "Supported") : gpu.binaryArchive.error
                )
                CompactInfoRow(
                    label: l10n.t("Metal 家族特性", "Metal Families"),
                    value: "Mac2=\(yn(gpu.families.mac2)) Metal3=\(yn(gpu.families.metal3)) Common3=\(yn(gpu.families.common3)) Apple7=\(yn(gpu.families.apple7)) Metal4=\(yn(gpu.families.metal4))",
                    monospaced: true
                )

                if !gpu.d3d12Summary.advisories.isEmpty {
                    Divider()
                    Text(l10n.t("已验证的驱动约束与适配说明：", "Verified Driver Constraints & Workarounds:"))
                        .font(.caption.bold())
                        .foregroundStyle(.secondary)
                    ForEach(gpu.d3d12Summary.advisories, id: \.self) { note in
                        Text("• \(note)")
                            .font(.caption)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
            }
            .padding(6)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    private func yn(_ b: Bool) -> String {
        b ? l10n.t("是", "Yes") : l10n.t("否", "No")
    }
}
