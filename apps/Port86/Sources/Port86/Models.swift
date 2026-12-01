import Foundation

enum PatcherTab: String, CaseIterable, Identifiable {
    case bottles = "Bottles & Patcher"
    case launcher = "Game Launcher"
    case cache = "Shader Cache"
    case doctor = "Hardware Doctor"

    var id: String { rawValue }

    var symbol: String {
        switch self {
        case .bottles: return "wand.and.stars"
        case .launcher: return "play.rectangle.fill"
        case .cache: return "internaldrive.fill"
        case .doctor: return "stethoscope"
        }
    }

    @MainActor
    func title(_ l10n: L10n) -> String {
        switch self {
        case .bottles: return l10n.t("容器与补丁", "Bottles & Patcher")
        case .launcher: return l10n.t("程序启动器", "Game Launcher")
        case .cache: return l10n.t("着色器缓存", "Shader Cache")
        case .doctor: return l10n.t("硬件诊断", "Hardware Doctor")
        }
    }
}

struct BottleOptions: Codable, Equatable {
    var hud: Bool = false
    var extendedHud: Bool = true
    var metalfx: Bool = false
    var metalfxSpatial: Bool = false
    var metalfxSpatialFactor: Double = 2.0
    var msync: Bool = false
    var esync: Bool = false
    var dxrEnabled: Bool = true
    var gpuErrors: Bool = false
    var debugMetal: Bool = false
    var nativeVcruntime: Bool = false
    var cacheDir: String = ""
    var logDir: String = ""

    init() {}

    enum CodingKeys: String, CodingKey {
        case hud
        case extendedHud = "extended_hud"
        case metalfx
        case metalfxSpatial = "metalfx_spatial"
        case metalfxSpatialFactor = "metalfx_spatial_factor"
        case msync
        case esync
        case dxrEnabled = "dxr_enabled"
        case gpuErrors = "gpu_errors"
        case debugMetal = "debug_metal"
        case nativeVcruntime = "native_vcruntime"
        case cacheDir = "cache_dir"
        case logDir = "log_dir"
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        hud = try c.decodeIfPresent(Bool.self, forKey: .hud) ?? false
        extendedHud = try c.decodeIfPresent(Bool.self, forKey: .extendedHud) ?? true
        metalfx = try c.decodeIfPresent(Bool.self, forKey: .metalfx) ?? false
        metalfxSpatial = try c.decodeIfPresent(Bool.self, forKey: .metalfxSpatial) ?? false
        metalfxSpatialFactor = try c.decodeIfPresent(Double.self, forKey: .metalfxSpatialFactor) ?? 2.0
        msync = try c.decodeIfPresent(Bool.self, forKey: .msync) ?? false
        esync = try c.decodeIfPresent(Bool.self, forKey: .esync) ?? false
        dxrEnabled = try c.decodeIfPresent(Bool.self, forKey: .dxrEnabled) ?? true
        gpuErrors = try c.decodeIfPresent(Bool.self, forKey: .gpuErrors) ?? false
        debugMetal = try c.decodeIfPresent(Bool.self, forKey: .debugMetal) ?? false
        nativeVcruntime = try c.decodeIfPresent(Bool.self, forKey: .nativeVcruntime) ?? false
        cacheDir = try c.decodeIfPresent(String.self, forKey: .cacheDir) ?? ""
        logDir = try c.decodeIfPresent(String.self, forKey: .logDir) ?? ""
    }
}

struct BottleInfo: Codable, Identifiable, Equatable {
    let bottle: String
    let bottlePath: String
    let installed: Bool
    let cxRoot: String?
    let cxGraphicsBackend: String?
    let backupPresent: Bool
    let checksumOk: Bool?
    let mismatches: [String]
    let nativeVcruntimeDllsPresent: Bool?
    let options: BottleOptions
    let env: [String: String]

    var id: String { bottlePath }

    enum CodingKeys: String, CodingKey {
        case bottle
        case bottlePath = "bottle_path"
        case installed
        case cxRoot = "cx_root"
        case cxGraphicsBackend = "cx_graphics_backend"
        case backupPresent = "backup_present"
        case checksumOk = "checksum_ok"
        case mismatches
        case nativeVcruntimeDllsPresent = "native_vcruntime_dlls_present"
        case options
        case env
    }
}

struct CrossOverInfo: Codable, Equatable {
    let installed: Bool
    let path: String?
    let version: String?
}

struct RuntimeSummary: Codable, Equatable {
    let ok: Bool
    let runtimeDir: String?
    let error: String?
    let missing: [String]?
    let badArch: [String]?

    enum CodingKeys: String, CodingKey {
        case ok
        case runtimeDir = "runtime_dir"
        case error
        case missing
        case badArch = "bad_arch"
    }
}

struct WineEngineInfo: Codable, Identifiable, Equatable {
    let name: String
    let appPath: String?
    let wineRoot: String
    let runner: String
    let version: String
    let hasWineserver: Bool
    let hasUnixLibs: Bool
    let source: String

    var id: String { wineRoot }

    enum CodingKeys: String, CodingKey {
        case name
        case appPath = "app_path"
        case wineRoot = "wine_root"
        case runner
        case version
        case hasWineserver = "has_wineserver"
        case hasUnixLibs = "has_unix_libs"
        case source
    }
}

struct BottlesResponse: Codable {
    let toolVersion: String
    let airconvVersion: Int
    let bottlesDir: String
    let crossover: CrossOverInfo
    let wineEngines: [WineEngineInfo]
    let runtime: RuntimeSummary
    let bottles: [BottleInfo]

    enum CodingKeys: String, CodingKey {
        case toolVersion = "tool_version"
        case airconvVersion = "airconv_version"
        case bottlesDir = "bottles_dir"
        case crossover
        case wineEngines = "wine_engines"
        case runtime
        case bottles
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        toolVersion = try c.decode(String.self, forKey: .toolVersion)
        airconvVersion = try c.decode(Int.self, forKey: .airconvVersion)
        bottlesDir = try c.decode(String.self, forKey: .bottlesDir)
        crossover = try c.decode(CrossOverInfo.self, forKey: .crossover)
        wineEngines = try c.decodeIfPresent([WineEngineInfo].self, forKey: .wineEngines) ?? []
        runtime = try c.decode(RuntimeSummary.self, forKey: .runtime)
        bottles = try c.decode([BottleInfo].self, forKey: .bottles)
    }
}

struct HostInfo: Codable {
    let arch: String
    let cpuBrand: String
    let osVersion: String
    let osVersionString: String
    let procTranslated: Int

    enum CodingKeys: String, CodingKey {
        case arch
        case cpuBrand = "cpu_brand"
        case osVersion = "os_version"
        case osVersionString = "os_version_string"
        case procTranslated = "proc_translated"
    }
}

struct GPUFamilies: Codable {
    let apple7: Bool
    let apple8: Bool
    let apple9: Bool
    let common3: Bool
    let mac2: Bool
    let metal3: Bool
    let metal4: Bool
}

struct CounterSamplingInfo: Codable {
    let atBlitBoundary: Bool
    let atDispatchBoundary: Bool
    let atDrawBoundary: Bool
    let atStageBoundary: Bool

    enum CodingKeys: String, CodingKey {
        case atBlitBoundary = "at_blit_boundary"
        case atDispatchBoundary = "at_dispatch_boundary"
        case atDrawBoundary = "at_draw_boundary"
        case atStageBoundary = "at_stage_boundary"
    }
}

struct GPUFeatures: Codable {
    let argumentBuffersTier: Int
    let readWriteTextureTier: Int
    let supportsResidencySet: Bool
    let supportsPlacementSparse: Bool
    let supportsRaytracing: Bool
    let supportsRaytracingFromRender: Bool
    let supportsDynamicLibraries: Bool
    let supportsFunctionPointers: Bool
    let supportsBarycentricCoordinates: Bool
    let supportsVrs1x: Bool?
    let residencyNote: String?
    let placementSparseNote: String?
    let counterSampling: CounterSamplingInfo?

    enum CodingKeys: String, CodingKey {
        case argumentBuffersTier = "argument_buffers_tier"
        case readWriteTextureTier = "read_write_texture_tier"
        case supportsResidencySet = "supports_residency_set"
        case supportsPlacementSparse = "supports_placement_sparse"
        case supportsRaytracing = "supports_raytracing"
        case supportsRaytracingFromRender = "supports_raytracing_from_render"
        case supportsDynamicLibraries = "supports_dynamic_libraries"
        case supportsFunctionPointers = "supports_function_pointers"
        case supportsBarycentricCoordinates = "supports_barycentric_coordinates"
        case supportsVrs1x = "supports_vrs_1x"
        case residencyNote = "residency_note"
        case placementSparseNote = "placement_sparse_note"
        case counterSampling = "counter_sampling"
    }
}

struct D3D12Summary: Codable {
    let ready: Bool
    let metalPath: String
    let memoryModel: String
    let residencyStrategy: String
    let dxrTier: String
    let advisories: [String]

    enum CodingKeys: String, CodingKey {
        case ready
        case metalPath = "metal_path"
        case memoryModel = "memory_model"
        case residencyStrategy = "residency_strategy"
        case dxrTier = "dxr_tier"
        case advisories
    }
}

struct MetalFXSupport: Codable {
    let spatialScaler: Bool
    let temporalScaler: Bool

    enum CodingKeys: String, CodingKey {
        case spatialScaler = "spatial_scaler"
        case temporalScaler = "temporal_scaler"
    }
}

struct BinaryArchiveInfo: Codable {
    let supported: Bool
    let error: String
}

struct GPUInfo: Codable, Identifiable {
    let name: String
    let vendorIdHex: String
    let deviceIdHex: String
    let registryId: UInt64
    let isDefault: Int
    let hasUnifiedMemory: Bool
    let recommendedMaxWorkingSetSize: UInt64
    let currentAllocatedSize: UInt64
    let maxBufferLength: UInt64
    let families: GPUFamilies
    let features: GPUFeatures
    let metalfx: MetalFXSupport
    let binaryArchive: BinaryArchiveInfo
    let d3d12Summary: D3D12Summary

    var id: UInt64 { registryId }

    enum CodingKeys: String, CodingKey {
        case name
        case vendorIdHex = "vendor_id_hex"
        case deviceIdHex = "device_id_hex"
        case registryId = "registry_id"
        case isDefault = "is_default"
        case hasUnifiedMemory = "has_unified_memory"
        case recommendedMaxWorkingSetSize = "recommended_max_working_set_size"
        case currentAllocatedSize = "current_allocated_size"
        case maxBufferLength = "max_buffer_length"
        case families
        case features
        case metalfx
        case binaryArchive = "binary_archive"
        case d3d12Summary = "d3d12_summary"
    }
}

struct HardwareInfo: Codable {
    let d3d12Ready: Bool
    let host: HostInfo
    let gpus: [GPUInfo]

    enum CodingKeys: String, CodingKey {
        case d3d12Ready = "d3d12_ready"
        case host
        case gpus
    }
}

struct DoctorShaderCacheSummary: Codable {
    let root: String
    let exeCount: Int
    let totalBytes: UInt64

    enum CodingKeys: String, CodingKey {
        case root
        case exeCount = "exe_count"
        case totalBytes = "total_bytes"
    }
}

struct DoctorResponse: Codable {
    let toolVersion: String
    let airconvVersion: Int
    let hardware: HardwareInfo
    let runtime: RuntimeSummary
    let crossover: CrossOverInfo
    let wineEngines: [WineEngineInfo]
    let shaderCache: DoctorShaderCacheSummary

    enum CodingKeys: String, CodingKey {
        case toolVersion = "tool_version"
        case airconvVersion = "airconv_version"
        case hardware
        case runtime
        case crossover
        case wineEngines = "wine_engines"
        case shaderCache = "shader_cache"
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        toolVersion = try c.decode(String.self, forKey: .toolVersion)
        airconvVersion = try c.decode(Int.self, forKey: .airconvVersion)
        hardware = try c.decode(HardwareInfo.self, forKey: .hardware)
        runtime = try c.decode(RuntimeSummary.self, forKey: .runtime)
        crossover = try c.decode(CrossOverInfo.self, forKey: .crossover)
        wineEngines = try c.decodeIfPresent([WineEngineInfo].self, forKey: .wineEngines) ?? []
        shaderCache = try c.decode(DoctorShaderCacheSummary.self, forKey: .shaderCache)
    }
}

struct CacheFileItem: Codable, Hashable {
    let name: String
    let size: UInt64
}

struct CacheEntry: Codable, Identifiable, Hashable {
    let name: String
    let path: String
    let dbFiles: [CacheFileItem]
    let metallibs: [CacheFileItem]
    let staleFiles: [CacheFileItem]
    let gpuarchiverDirs: [String]
    let comAppleMetalBytes: UInt64
    let totalBytes: UInt64

    var id: String { path }

    enum CodingKeys: String, CodingKey {
        case name
        case path
        case dbFiles = "db_files"
        case metallibs
        case staleFiles = "stale_files"
        case gpuarchiverDirs = "gpuarchiver_dirs"
        case comAppleMetalBytes = "com_apple_metal_bytes"
        case totalBytes = "total_bytes"
    }
}

struct CacheStatusResponse: Codable {
    let cacheRoot: String
    let exists: Bool
    let airconvVersion: Int
    let entries: [CacheEntry]
    let totalBytes: UInt64

    enum CodingKeys: String, CodingKey {
        case cacheRoot = "cache_root"
        case exists
        case airconvVersion = "airconv_version"
        case entries
        case totalBytes = "total_bytes"
    }
}

enum LaunchTargetMode: String, CaseIterable, Identifiable {
    case crossoverBottle = "CrossOver Bottle"
    case customWine = "Custom Wine + Prefix"
    var id: String { rawValue }

    @MainActor
    func title(_ l10n: L10n) -> String {
        switch self {
        case .crossoverBottle: return l10n.t("CrossOver 容器 (隔离覆盖)", "CrossOver Bottle (Overlay)")
        case .customWine: return l10n.t("独立 Wine (Gcenx / 自定义)", "Standalone Wine (Gcenx / Custom)")
        }
    }
}

struct LauncherConfig: Equatable {
    var mode: LaunchTargetMode = .crossoverBottle
    var selectedBottle: String = ""
    var wineRoot: String = ""
    var winePrefix: String = ""
    var exePath: String = ""
    var argumentsText: String = ""
    var options: BottleOptions = BottleOptions()
    var noCache: Bool = false
    var profile: Bool = false
}

func formatByteCount(_ bytes: UInt64) -> String {
    let fmt = ByteCountFormatter()
    fmt.countStyle = .binary
    return fmt.string(fromByteCount: Int64(min(bytes, UInt64(Int64.max))))
}
