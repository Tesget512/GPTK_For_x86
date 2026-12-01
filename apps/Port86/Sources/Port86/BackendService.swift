import AppKit
import Foundation

struct CLIResult: Sendable {
    let exitCode: Int32
    let stdout: String
    let stderr: String
}

@MainActor
final class BackendService: ObservableObject {
    @Published var bottlesResponse: BottlesResponse?
    @Published var selectedBottleName: String = ""
    @Published var editedOptions: BottleOptions = BottleOptions()

    @Published var doctorResponse: DoctorResponse?
    @Published var rawDoctorJSON: String = ""
    @Published var cacheResponse: CacheStatusResponse?

    @Published var consoleLog: String = ""
    @Published var launcherLog: String = ""
    @Published var lastError: String?
    @Published var isBusy: Bool = false
    @Published var isGameRunning: Bool = false

    @Published var cliScriptPath: String = ""
    @Published var resolvedRuntimePath: String = ""

    private var runningProcess: Process?

    var detectedWineEngines: [WineEngineInfo] {
        if let engines = bottlesResponse?.wineEngines, !engines.isEmpty {
            return engines
        }
        return doctorResponse?.wineEngines ?? []
    }

    init() {
        discoverPaths()
    }

    private func isValidRuntimeDir(_ path: String) -> Bool {
        let fm = FileManager.default
        let dir = URL(fileURLWithPath: path)
        return fm.fileExists(atPath: dir.appendingPathComponent("x86_64-windows/d3d12.dll").path)
            && fm.fileExists(atPath: dir.appendingPathComponent("x86_64-unix/winemetal.so").path)
    }

    func discoverPaths() {
        let fm = FileManager.default
        let env = ProcessInfo.processInfo.environment
        let appSupport = fm.urls(for: .applicationSupportDirectory, in: .userDomainMask).first
        let home = fm.homeDirectoryForCurrentUser

        var cliCandidates: [String] = []
        var runtimeCandidates: [String] = []

        // 1. Explicit environment overrides (preferred for decoupled / CI runs)
        if let envCLI = env["PORT86_CLI_PATH"] ?? env["GPTK_X86_CLI"], !envCLI.isEmpty {
            cliCandidates.append(envCLI)
        }
        if let envRT = env["PORT86_RUNTIME_DIR"] ?? env["GPTK_X86_RUNTIME_DIR"], !envRT.isEmpty {
            runtimeCandidates.append(envRT)
        }

        // 2. Self-contained App Bundle resources (Contents/Resources/)
        if let resURL = Bundle.main.resourceURL {
            cliCandidates.append(resURL.appendingPathComponent("bin/gptk-x86").path)
            runtimeCandidates.append(resURL.appendingPathComponent("runtime").path)
            runtimeCandidates.append(resURL.appendingPathComponent("lib").path)
        }

        // 3. User Application Support & standard CLI install paths (decoupled from repo tree)
        if let appSupport {
            for folder in ["Port86", "GPTK-x86"] {
                let base = appSupport.appendingPathComponent(folder)
                cliCandidates.append(base.appendingPathComponent("bin/gptk-x86").path)
                runtimeCandidates.append(base.appendingPathComponent("runtime").path)
                runtimeCandidates.append(base.appendingPathComponent("lib").path)
            }
        }
        cliCandidates.append(contentsOf: [
            "/usr/local/bin/gptk-x86",
            "/opt/homebrew/bin/gptk-x86",
            home.appendingPathComponent(".local/bin/gptk-x86").path,
        ])

        // 4. Local development workspace fallback (outside bundled .app only)
        var rootsToWalk = [URL(fileURLWithPath: fm.currentDirectoryPath)]
        let bundleParent = Bundle.main.bundleURL.deletingLastPathComponent()
        if bundleParent.path != fm.currentDirectoryPath {
            rootsToWalk.append(bundleParent)
        }
        for startRoot in rootsToWalk {
            var cursor = startRoot
            for _ in 0..<8 {
                cliCandidates.append(cursor.appendingPathComponent("tools/gptk-x86/gptk-x86").path)
                runtimeCandidates.append(cursor.appendingPathComponent("build/runtime").path)
                runtimeCandidates.append(cursor.appendingPathComponent("build/dist/D3DMetal-x86-latest/lib").path)
                runtimeCandidates.append(cursor.appendingPathComponent("build/install-x86").path)
                cursor.deleteLastPathComponent()
            }
        }

        cliScriptPath = cliCandidates.first(where: { fm.isExecutableFile(atPath: $0) }) ?? ""
        resolvedRuntimePath = runtimeCandidates.first(where: { isValidRuntimeDir($0) }) ?? ""
    }

    private func appendConsole(_ line: String) {
        if !line.isEmpty {
            consoleLog += line + (line.hasSuffix("\n") ? "" : "\n")
        }
    }

    private func appendLauncher(_ text: String) {
        if !text.isEmpty {
            launcherLog += text
        }
    }

    private func buildCLIEnvironment() -> [String: String] {
        var env = ProcessInfo.processInfo.environment
        let basePath = env["PATH"] ?? "/usr/bin:/bin:/usr/sbin:/sbin"
        if !basePath.contains("/usr/bin") {
            env["PATH"] = "/usr/bin:/bin:/usr/sbin:/sbin:" + basePath
        }
        if !resolvedRuntimePath.isEmpty {
            env["GPTK_X86_RUNTIME_DIR"] = resolvedRuntimePath
        }
        return env
    }

    private func runCLI(arguments: [String], extraEnv: [String: String] = [:]) async -> CLIResult {
        guard !cliScriptPath.isEmpty else {
            return CLIResult(exitCode: 127, stdout: "", stderr: "gptk-x86 helper script not found.")
        }

        let script = cliScriptPath
        var env = buildCLIEnvironment()
        for (k, v) in extraEnv { env[k] = v }

        return await withCheckedContinuation { continuation in
            DispatchQueue.global(qos: .userInitiated).async {
                let proc = Process()
                proc.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
                proc.arguments = [script] + arguments
                proc.environment = env

                let outPipe = Pipe()
                let errPipe = Pipe()
                proc.standardOutput = outPipe
                proc.standardError = errPipe

                do {
                    try proc.run()
                } catch {
                    continuation.resume(returning: CLIResult(exitCode: 1, stdout: "", stderr: error.localizedDescription))
                    return
                }

                var outData = Data()
                var errData = Data()
                let group = DispatchGroup()
                group.enter()
                DispatchQueue.global().async {
                    outData = outPipe.fileHandleForReading.readDataToEndOfFile()
                    group.leave()
                }
                group.enter()
                DispatchQueue.global().async {
                    errData = errPipe.fileHandleForReading.readDataToEndOfFile()
                    group.leave()
                }
                proc.waitUntilExit()
                group.wait()

                let outStr = String(data: outData, encoding: .utf8) ?? ""
                let errStr = String(data: errData, encoding: .utf8) ?? ""
                continuation.resume(returning: CLIResult(exitCode: proc.terminationStatus, stdout: outStr, stderr: errStr))
            }
        }
    }

    func refreshAll() async {
        isBusy = true
        lastError = nil
        await refreshBottles()
        await refreshDoctor()
        await refreshCache()
        isBusy = false
    }

    func refreshBottles() async {
        let res = await runCLI(arguments: ["bottles", "--json"])
        if res.exitCode != 0 {
            lastError = res.stderr.isEmpty ? "Failed to query CrossOver bottles." : res.stderr.trimmingCharacters(in: .whitespacesAndNewlines)
            appendConsole("[bottles] ERROR: \(lastError ?? "")")
            return
        }
        guard let data = res.stdout.data(using: .utf8) else { return }
        do {
            let decoded = try JSONDecoder().decode(BottlesResponse.self, from: data)
            bottlesResponse = decoded
            if let dir = decoded.runtime.runtimeDir, !dir.isEmpty {
                resolvedRuntimePath = dir
            }
            if selectedBottleName.isEmpty || !decoded.bottles.contains(where: { $0.bottle == selectedBottleName }) {
                if let first = decoded.bottles.first {
                    selectBottle(first)
                }
            } else if let current = decoded.bottles.first(where: { $0.bottle == selectedBottleName }) {
                editedOptions = current.options
            }
        } catch {
            lastError = "Failed to decode bottles JSON: \(error.localizedDescription)"
            appendConsole("[bottles] decode error: \(error)")
        }
    }

    func selectBottle(_ info: BottleInfo) {
        selectedBottleName = info.bottle
        editedOptions = info.options
    }

    func refreshDoctor() async {
        let res = await runCLI(arguments: ["doctor", "--json"])
        if res.exitCode != 0 && res.exitCode != 2 {
            lastError = res.stderr.trimmingCharacters(in: .whitespacesAndNewlines)
            appendConsole("[doctor] ERROR: \(lastError ?? "")")
            return
        }
        rawDoctorJSON = res.stdout
        guard let data = res.stdout.data(using: .utf8) else { return }
        do {
            let decoded = try JSONDecoder().decode(DoctorResponse.self, from: data)
            doctorResponse = decoded
        } catch {
            lastError = "Failed to decode doctor JSON: \(error.localizedDescription)"
            appendConsole("[doctor] decode error: \(error)")
        }
    }

    func refreshCache() async {
        let res = await runCLI(arguments: ["cache", "status", "--json"])
        if res.exitCode != 0 {
            lastError = res.stderr.trimmingCharacters(in: .whitespacesAndNewlines)
            appendConsole("[cache] ERROR: \(lastError ?? "")")
            return
        }
        guard let data = res.stdout.data(using: .utf8) else { return }
        do {
            cacheResponse = try JSONDecoder().decode(CacheStatusResponse.self, from: data)
        } catch {
            lastError = "Failed to decode cache JSON: \(error.localizedDescription)"
            appendConsole("[cache] decode error: \(error)")
        }
    }

    func optionArguments(from opts: BottleOptions, includeClearDirs: Bool) -> [String] {
        var args: [String] = []
        args.append(opts.hud ? "--hud" : "--no-hud")
        args.append(opts.extendedHud ? "--extended-hud" : "--no-extended-hud")
        args.append(opts.metalfx ? "--metalfx" : "--no-metalfx")
        if opts.metalfxSpatial {
            let clamped = max(1.0, min(4.0, opts.metalfxSpatialFactor))
            args.append("--metalfx-spatial=\(String(format: "%.2f", clamped))")
        } else {
            args.append("--no-metalfx-spatial")
        }
        args.append(opts.msync ? "--msync" : "--no-msync")
        args.append(opts.esync ? "--esync" : "--no-esync")
        args.append(opts.dxrEnabled ? "--dxr" : "--no-dxr")
        args.append(opts.gpuErrors ? "--gpu-errors" : "--no-gpu-errors")
        args.append(opts.debugMetal ? "--debug-metal" : "--no-debug-metal")
        if includeClearDirs {
            args.append(opts.nativeVcruntime ? "--native-vcruntime" : "--no-native-vcruntime")
        }

        let cdir = opts.cacheDir.trimmingCharacters(in: .whitespacesAndNewlines)
        if !cdir.isEmpty {
            args += ["--cache-dir", cdir]
        } else if includeClearDirs {
            args.append("--clear-cache-dir")
        }

        let ldir = opts.logDir.trimmingCharacters(in: .whitespacesAndNewlines)
        if !ldir.isEmpty {
            args += ["--log-dir", ldir]
        } else if includeClearDirs {
            args.append("--clear-log-dir")
        }
        return args
    }

    func applyPatch(bottleName: String, options: BottleOptions) async {
        isBusy = true
        lastError = nil
        var args = ["install", "--crossover", bottleName]
        args.append(contentsOf: optionArguments(from: options, includeClearDirs: true))
        appendConsole("$ gptk-x86 " + args.joined(separator: " "))
        let res = await runCLI(arguments: args)
        if !res.stdout.isEmpty { appendConsole(res.stdout) }
        if !res.stderr.isEmpty { appendConsole(res.stderr) }
        if res.exitCode != 0 {
            lastError = res.stderr.trimmingCharacters(in: .whitespacesAndNewlines)
        }
        await refreshBottles()
        isBusy = false
    }

    func restoreBottle(bottleName: String) async {
        isBusy = true
        lastError = nil
        let args = ["uninstall", "--crossover", bottleName]
        appendConsole("$ gptk-x86 " + args.joined(separator: " "))
        let res = await runCLI(arguments: args)
        if !res.stdout.isEmpty { appendConsole(res.stdout) }
        if !res.stderr.isEmpty { appendConsole(res.stderr) }
        if res.exitCode != 0 {
            lastError = res.stderr.trimmingCharacters(in: .whitespacesAndNewlines)
        }
        await refreshBottles()
        isBusy = false
    }

    func cleanCache(exe: String?, staleOnly: Bool, all: Bool) async {
        isBusy = true
        lastError = nil
        var args = ["cache", "clean"]
        if staleOnly {
            args.append("--stale-only")
        } else if all {
            args.append("--all")
        } else if let exe {
            args += ["--exe", exe]
        }
        appendConsole("$ gptk-x86 " + args.joined(separator: " "))
        let res = await runCLI(arguments: args)
        if !res.stdout.isEmpty { appendConsole(res.stdout) }
        if !res.stderr.isEmpty { appendConsole(res.stderr) }
        if res.exitCode != 0 {
            lastError = res.stderr.trimmingCharacters(in: .whitespacesAndNewlines)
        }
        await refreshCache()
        isBusy = false
    }

    func exportCache(exe: String, destinationURL: URL) async {
        isBusy = true
        lastError = nil
        let args = ["cache", "export", "--exe", exe, "--out", destinationURL.path]
        appendConsole("$ gptk-x86 " + args.joined(separator: " "))
        let res = await runCLI(arguments: args)
        if !res.stdout.isEmpty { appendConsole(res.stdout) }
        if !res.stderr.isEmpty { appendConsole(res.stderr) }
        if res.exitCode != 0 {
            lastError = res.stderr.trimmingCharacters(in: .whitespacesAndNewlines)
        }
        isBusy = false
    }

    func importCache(archiveURL: URL, exe: String) async {
        isBusy = true
        lastError = nil
        let args = ["cache", "import", archiveURL.path, "--exe", exe]
        appendConsole("$ gptk-x86 " + args.joined(separator: " "))
        let res = await runCLI(arguments: args)
        if !res.stdout.isEmpty { appendConsole(res.stdout) }
        if !res.stderr.isEmpty { appendConsole(res.stderr) }
        if res.exitCode != 0 {
            lastError = res.stderr.trimmingCharacters(in: .whitespacesAndNewlines)
        }
        await refreshCache()
        isBusy = false
    }

    private func splitShellArgs(_ raw: String) -> [String] {
        var out: [String] = []
        var cur = ""
        var inQuote: Character? = nil
        var escape = false
        for ch in raw {
            if escape {
                cur.append(ch)
                escape = false
                continue
            }
            if ch == "\\" {
                escape = true
                continue
            }
            if let q = inQuote {
                if ch == q {
                    inQuote = nil
                } else {
                    cur.append(ch)
                }
            } else if ch == "\"" || ch == "'" {
                inQuote = ch
            } else if ch.isWhitespace {
                if !cur.isEmpty {
                    out.append(cur)
                    cur.removeAll()
                }
            } else {
                cur.append(ch)
            }
        }
        if !cur.isEmpty { out.append(cur) }
        return out
    }

    func buildRunArguments(config: LauncherConfig, dryRun: Bool) -> [String]? {
        let exe = config.exePath.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !exe.isEmpty else {
            lastError = "Please select a Windows .exe executable first."
            return nil
        }

        var args = ["run"]
        switch config.mode {
        case .crossoverBottle:
            guard !config.selectedBottle.isEmpty else {
                lastError = "No CrossOver bottle selected."
                return nil
            }
            args += ["--crossover", config.selectedBottle]
        case .customWine:
            guard !config.wineRoot.isEmpty, !config.winePrefix.isEmpty else {
                lastError = "Custom Wine root and WINEPREFIX are both required."
                return nil
            }
            args += ["--wine", config.wineRoot, "--prefix", config.winePrefix]
        }

        if dryRun { args.append("--dry-run") }
        var effectiveOpts = config.options
        if config.noCache { effectiveOpts.cacheDir = "" }
        args.append(contentsOf: optionArguments(from: effectiveOpts, includeClearDirs: false))
        if config.noCache { args.append("--no-cache") }
        if config.profile { args.append("--profile") }
        args.append("--")
        args.append(exe)
        args.append(contentsOf: splitShellArgs(config.argumentsText))
        return args
    }

    func runDryPreview(config: LauncherConfig) async {
        guard let args = buildRunArguments(config: config, dryRun: true) else { return }
        launcherLog += "$ gptk-x86 " + args.joined(separator: " ") + "\n"
        let res = await runCLI(arguments: args)
        appendLauncher(res.stdout)
        appendLauncher(res.stderr)
    }

    func launchExecutable(config: LauncherConfig) {
        guard !isGameRunning else { return }
        guard !cliScriptPath.isEmpty else {
            lastError = "gptk-x86 CLI script not found."
            return
        }
        guard let args = buildRunArguments(config: config, dryRun: false) else { return }

        lastError = nil
        launcherLog = "$ gptk-x86 " + args.joined(separator: " ") + "\n"
        isGameRunning = true

        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
        proc.arguments = [cliScriptPath] + args
        proc.environment = buildCLIEnvironment()

        let outPipe = Pipe()
        let errPipe = Pipe()
        proc.standardOutput = outPipe
        proc.standardError = errPipe

        outPipe.fileHandleForReading.readabilityHandler = { [weak self] handle in
            let data = handle.availableData
            if data.isEmpty {
                handle.readabilityHandler = nil
                return
            }
            if let text = String(data: data, encoding: .utf8) {
                DispatchQueue.main.async {
                    self?.appendLauncher(text)
                }
            }
        }
        errPipe.fileHandleForReading.readabilityHandler = { [weak self] handle in
            let data = handle.availableData
            if data.isEmpty {
                handle.readabilityHandler = nil
                return
            }
            if let text = String(data: data, encoding: .utf8) {
                DispatchQueue.main.async {
                    self?.appendLauncher(text)
                }
            }
        }

        proc.terminationHandler = { [weak self] terminated in
            outPipe.fileHandleForReading.readabilityHandler = nil
            errPipe.fileHandleForReading.readabilityHandler = nil
            DispatchQueue.main.async {
                self?.appendLauncher("\n[process exited with code \(terminated.terminationStatus)]\n")
                self?.isGameRunning = false
                self?.runningProcess = nil
            }
        }

        do {
            try proc.run()
            runningProcess = proc
        } catch {
            outPipe.fileHandleForReading.readabilityHandler = nil
            errPipe.fileHandleForReading.readabilityHandler = nil
            isGameRunning = false
            runningProcess = nil
            lastError = error.localizedDescription
            appendLauncher("Launch error: \(error.localizedDescription)\n")
        }
    }

    func stopRunningGame() {
        runningProcess?.terminate()
    }

    func revealInFinder(path: String) {
        NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: path)])
    }
}
