# Port86 Steam Foundation and UI Refactor Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver a three-page Port86 UX, a reusable Python `port86_core` foundation, an isolated managed Steam container, and an update-safe CEF compatibility ladder verified on the RX 6750 GRE.

**Architecture:** Keep the existing CLI and views operational while extracting new behavior behind typed, testable modules. `gptk-x86` delegates only new responsibilities to `port86_core`; Port86 uses a compatibility `BackendService` while introducing a `Port86Kit` package and three-route shell.

**Tech Stack:** Python 3.9.6 standard library, Swift 5.9/SwiftPM, SwiftUI, AppKit activation bridge, x86_64/i386 MinGW C, Gcenx Wine 11.21, D3DMetal-x86 v135.

**Spec:** User-approved Plan A in the current thread. No separate spec-review turn is required.

## Global Constraints

- Do not modify `engine/mullion/src/`; keep `AIRCONV_VERSION=135`.
- Do not touch `/Applications/CrossOver.app`, formal Steam bottles, `DailyApps`, or external Steam libraries.
- All GPU tests use only a finite timeout, before/after `recoveryCount`, and exact-prefix residual-process checks.
- Do not reintroduce GPU Activity or orphaned-VRAM gates.
- Preserve existing CLI commands, JSON schemas, and exit codes unless a test explicitly covers the change.
- Build macOS host artifacts with `DEVELOPER_DIR=/Library/Developer/CommandLineTools` and `/usr/bin:/bin:/usr/sbin:/sbin`.
- New writes are atomic and fail closed outside Port86-owned roots.

---

### Task 1: Python Test Harness, Path Guard, and VDF/ACF Contracts

**Files:**
- Create: `tools/gptk-x86/port86_core/__init__.py`
- Create: `tools/gptk-x86/port86_core/paths.py`
- Create: `tools/gptk-x86/port86_core/vdf.py`
- Create: `tools/gptk-x86/port86_core/libraries.py`
- Create: `tools/gptk-x86/tests/__init__.py`
- Test: `tools/gptk-x86/tests/test_paths.py`
- Test: `tools/gptk-x86/tests/test_vdf.py`
- Test: `tools/gptk-x86/tests/test_libraries.py`

**Interfaces:**
- Produces: `resolve_managed_root(path, allowed_root) -> Path`
- Produces: `parse_vdf(text) -> dict`
- Produces: `scan_steam_libraries(steam_root) -> SteamLibraryScan`

- [ ] Write failing tests for protected-path rejection, symlink escape, quoted VDF keys, nested objects, duplicate AppIDs, incomplete installs, and missing manifests.
- [ ] Run `/usr/bin/python3 -m unittest discover -s tools/gptk-x86/tests -p 'test_paths.py' -v` and verify RED.
- [ ] Implement the minimal parser, scanner, and path guard.
- [ ] Run the three test modules and verify GREEN.
- [ ] Commit the contracts.

### Task 2: Winetricks Cache and Standard Container Pipeline

**Files:**
- Create: `tools/gptk-x86/port86_core/process.py`
- Create: `tools/gptk-x86/port86_core/winetricks.py`
- Create: `tools/gptk-x86/port86_core/prefix.py`
- Test: `tools/gptk-x86/tests/test_winetricks.py`
- Test: `tools/gptk-x86/tests/test_prefix_pipeline.py`

**Interfaces:**
- Produces: `winetricks_environment(base_env, cache_root) -> dict[str, str]`
- Produces: `standard_verbs() -> tuple[str, ...]`
- Produces: `PrefixPipeline.steps() -> tuple[PrefixStep, ...]`
- Produces: `PrefixPipeline.initialize(...) -> PrefixInitResult`

- [ ] Write failing tests for `W_CACHE`, `WINETRICKS_CACHE`, `XDG_CACHE_HOME`, idempotent verbs, cancellation propagation, proxy selection, WoW64 probe ordering, and VC registry checks.
- [ ] Run focused tests and verify RED.
- [ ] Implement the pipeline with structured progress callbacks and cache reuse.
- [ ] Run the focused tests and verify GREEN.
- [ ] Commit the pipeline.

### Task 3: Steam Wrapper Policy, Steam.cfg State Machine, and PE Build

**Files:**
- Create: `tools/gptk-x86/port86_core/steam_policy.py`
- Create: `tools/gptk-x86/port86_core/steam_state.py`
- Create: `tools/helpers/steamwebhelper-wrapper.c`
- Test: `tools/gptk-x86/tests/test_steam_policy.py`
- Test: `tools/gptk-x86/tests/test_steam_state.py`
- Test: `tools/gptk-x86/tests/test_steam_wrapper_build.py`

**Interfaces:**
- Produces: `CefMode` enum: `in_process_gpu`, `disable_gpu_compositing`, `single_process`
- Produces: `wrapper_arguments(argv, mode) -> list[str]`
- Produces: `SteamCfgState.apply(path, paused) -> SteamCfgResult`
- Produces: x86_64/i386 PE shims at `tools/gptk-x86/bin/`.

- [ ] Write failing tests for browser-only flag insertion, renderer pass-through, duplicate suppression, exact mode ladder, line-preserving Steam.cfg edits, corruption handling, and PE machine/static subsystem checks.
- [ ] Run focused tests and verify RED.
- [ ] Implement argument policy and the C wrapper.
- [ ] Compile both PE architectures and run the wrapper contract tests under isolated Wine where available.
- [ ] Commit the wrapper and state machine.

### Task 4: Steam Lifecycle, VDF Scan, and CLI Delegation

**Files:**
- Create: `tools/gptk-x86/port86_core/steam.py`
- Create: `tools/gptk-x86/port86_core/jsonio.py`
- Create: `tools/gptk-x86/tests/test_steam_service.py`
- Modify: `tools/gptk-x86/gptk-x86`

**Interfaces:**
- Produces: `SteamService.install(container, installer) -> dict`
- Produces: `SteamService.patch_webhelper(container, mode) -> dict`
- Produces: `SteamService.launch(container, appid=None) -> LaunchPlan`
- Produces: `SteamService.scan_games(container) -> dict`
- CLI: `gptk-x86 steam {install,patch-webhelper,launch,scan-games}` with `--json`.

- [ ] Write failing service tests using a synthetic prefix and fake executable trees.
- [ ] Run focused tests and verify RED.
- [ ] Implement the service and thin CLI delegation without changing unrelated commands.
- [ ] Run all Python tests and CLI JSON contract tests.
- [ ] Commit Steam lifecycle support.

### Task 5: Port86Kit Extraction and Three-Page Shell

**Files:**
- Modify: `Sources/Port86/Package.swift` (repository `Port86`)
- Create: `Sources/Port86Kit/Domain/AppRoute.swift`
- Create: `Sources/Port86Kit/Domain/SteamModels.swift`
- Create: `Sources/Port86Kit/Services/SteamService.swift`
- Create: `Tests/Port86KitTests/AppRouteTests.swift`
- Create: `Tests/Port86KitTests/SteamModelsTests.swift`
- Modify: `Sources/Port86/Port86App.swift`
- Modify: `Sources/Port86/Models.swift`
- Modify: `Sources/Port86/LibraryView.swift`
- Modify: `Sources/Port86/EnginesAndPrefixesView.swift`

**Interfaces:**
- Produces: `AppRoute.library/containers/settings`
- Produces: `SettingsSection.patches/cache/diagnostics/engineLayers`
- Produces: Steam state models and JSON decoding for `gptk-x86 steam --json`.

- [ ] Add failing Swift tests for the three-route enum, settings-section mapping, and Steam CLI decoding.
- [ ] Run `DEVELOPER_DIR=/Library/Developer/CommandLineTools PATH=/usr/bin:/bin:/usr/sbin:/sbin swift test` and verify RED.
- [ ] Add `Port86Kit`, then migrate the existing feature views behind the three-route shell.
- [ ] Move low-frequency prefix controls under a persistent Advanced disclosure while preserving all actions.
- [ ] Build and run the Swift tests and release app.
- [ ] Commit the incremental UI refactor.

### Task 6: Steam Home Actions, Sync UI, and Update-Pause Controls

**Files:**
- Create: `Sources/Port86/Views/Library/SteamHeroView.swift`
- Create: `Sources/Port86/Views/Library/SteamSyncSheet.swift`
- Create: `Sources/Port86/Views/Containers/ContainerAdvancedView.swift`
- Create: `Sources/Port86Kit/Services/SteamLibraryMerger.swift`
- Test: `Tests/Port86KitTests/SteamLibraryMergerTests.swift`
- Modify: `Sources/Port86/LibraryView.swift`
- Modify: `Sources/Port86/BackendService.swift`

- [ ] Write failing merge tests for duplicate AppIDs, missing executables, and external read-only roots.
- [ ] Implement prominent Install/Launch Steam and Sync Library actions.
- [ ] Add visible update-pause state and one-click resume/patch repair controls.
- [ ] Verify Swift tests and app build.
- [ ] Commit the Steam UI.

### Task 7: Wine.app Foreground Activator and Packaging

**Files:**
- Create: `Sources/WineActivator/main.swift`
- Modify: `Package.swift` in `Port86`
- Modify: `scripts/build-app.sh`
- Modify: `tools/build-app.sh`
- Test: `Tests/Port86KitTests/WineActivatorContractTests.swift`

- [ ] Write failing tests for environment inheritance, child exit-code relay, and activation-mode selection.
- [ ] Implement the narrow AppKit activation edge.
- [ ] Package `Wine.app`, copy it into Port86 resources, call `NSApplication.activate`, and return the child status unchanged.
- [ ] Ad-hoc sign and verify both `Wine.app` and the outer bundle.
- [ ] Commit packaging support.

### Task 8: Unit, Build, E2E, Deployment, and Push

**Files:**
- Create: `tools/suites/steam/run_steam_e2e.py`
- Create: `tools/suites/steam/test_steam_e2e.py`
- Create: `docs/STEAM_WEBHELPER_CROSS_PROCESS.md`

- [ ] Run all Python and Swift tests.
- [ ] Build with CommandLineTools, with no warnings treated as success only when the compiler emits no warnings.
- [ ] Run one isolated `/tmp/p86_steam_e2e` initialization and Steam lifecycle.
- [ ] Try the CEF ladder in order, stopping at the first visible non-black Steam UI.
- [ ] Capture the Steam window, calculate non-black/unique-color metrics, and visually inspect the image.
- [ ] Verify synthetic `.acf` sync against the isolated container.
- [ ] Verify recoveryCount before/after and only remove processes whose environment references `/tmp/p86_steam_e2e`.
- [ ] Build, sign, and deploy `/Applications/Port86.app`.
- [ ] Merge both feature branches to main, rerun tests, and push to each authorized `origin/main`.
- [ ] Write the review-grade report with exact evidence, hashes, screenshots, and residual-process state.
