# Phase 1 Baseline Audit — `D3DMetal-x86` (`engine/mullion`) on `x86_64` macOS 26

- **Date**: 2026-11-22
- **Engine Base**: `dttdrv/mullion` (local branch `x86-d3dmetal`, commit `574d397a136fc1ea1257fc2f82d9bb1c1fd9b25c`, unmodified during Phase 1)
- **Reference Host**: `x86_64` macOS `26.7.2` (`Build 25G332`, Darwin `25.6.0`), `13th Gen Intel(R) Core(TM) i5-13490F`
- **Reference GPU**: `AMD Radeon RX 6750 GRE` (PCI `0x1002:0x73df`, 12 GB VRAM, `AMDRadeonX6000MTLDriver` / `GFX10_MtlDevice`)

---

## 1. Live Hardware & Metal Driver Profile (`AMD Radeon RX 6750 GRE`)

Verified directly via Swift/Objective-C Metal probes on macOS `26.7.2`:

### Supported Capabilities
- **GPU Families**: `MTLGPUFamilyMac2`, `MTLGPUFamilyCommon1`, `MTLGPUFamilyCommon2`, `MTLGPUFamilyCommon3`, `MTLGPUFamilyMetal3` (`Apple*` = false, `Metal4` = false).
- **Shader / Compiler**: Metal 3.1 / 3.2 MSL compilation succeeds cleanly; `threadExecutionWidth = 32`.
- **Argument Buffers & Textures**: `argumentBuffersSupport = 1` (Tier 2, `2048` samplers), `readWriteTextureSupport = 2` (Tier 2), `supports32BitFloatFiltering` / raster order groups (`raster_order_group`), `supportsSamplerReductionMode` (`honoured = true`), `supportsShaderBarycentricCoordinates = true`.
- **Advanced Features**: Mesh Shaders, Variable Rate Shading (`supportsRasterizationRateMap = true`), Render & Compute Indirect Command Buffers (`Private`/`Shared`/`Managed`), Compute Ray Tracing (`supportsRaytracing = true`, empty TLAS build `status = 4`), `supportsFunctionPointers = true`, `supportsDynamicLibraries = true`, `MTLBinaryArchive`, `MTLFXSpatialScaler`, `MTFXTemporalScaler`.
- **Counters & Sync**: `MTLCounterSampleBuffer` (`shared` & `private`) + `computeCommandEncoder(descriptor:)` with stage `sampleBufferAttachments` (`status = 4`), `sampleTimestamps` (~1 GHz), `queryTimestampFrequency` selector, counter sampling at Draw/Dispatch/Blit boundaries; `MTLDeviceSPI newSharedEventWithMachPort:` (`1`), `MTLSharedEventHandle eventPort` (`1`); batched `useHeap` + `useResources` on ComputeEncoder (`status = 4`).
- **Private SPIs**: `LogicOperation` SPI on `MTLRenderPipelineDescriptor` & `MTLMeshRenderPipelineDescriptor` (`respondsTo = 1`, PSO with `logicOp = YES` succeeds). `shouldMaximizeConcurrentCompilation = true` succeeded in isolated 26.7.2 probe (remains a known macOS 26 AMDGPU hazard to guard defensively).

### Verified Blockers, Quirks & Unsupported Features
1. **No `MTLResidencySet`**: `[device newResidencySetWithDescriptor:error:]` returns `nil` (`nilError`) on `AMDRadeonX6000MTLDriver`.
2. **Non-UMA Discrete Memory (`hasUnifiedMemory == false`)**:
   - `MTLHeap` placement descriptors with `MTLStorageModeShared` abort validation with `Shared storage mode disallowed`. `MTLStorageModePrivate` + `MTLHazardTrackingModeUntracked` placement heaps succeed when allocating with `heap.makeBuffer(..., offset:)` (allocating without `offset:` returns `nil`).
   - Render-target `MTLTexture` with `MTLStorageModeShared` (or `MTLStorageModeManaged` without `[blit synchronizeResource:]`) reads back all zeros `[0,0,0,0]` via `getBytes` after GPU writes. CPU upload via `replaceRegion` on `.shared` works, and `.managed` RT + `[blit synchronizeResource:]` or `.private` RT + blit `CopyFromTextureToBuffer` reads back exact pixel values.
3. **`supportsPlacementSparse` Crash**: `[GFX10_MtlDevice respondsToSelector:@selector(supportsPlacementSparse)]` returns `YES` (inherited from `_MTLDevice`), but invoking it throws `NSInvalidArgumentException` (`unrecognized selector`).
4. **Missing IORegistry `gpu-core-count`**: `IOService` entry for RX 6750 GRE does not expose `"gpu-core-count"`.
5. **No Metal 4 & Render-Stage Limits**: `MTLGPUFamilyMetal4`, `supportsFunctionPointersFromRender`, `supportsRaytracingFromRender`, `supportsRenderDynamicLibraries`, and counter sampling at Stage/TileDispatch boundaries are `false`.
6. **64-bit Atomic Compile Failure**: `atomic_fetch_max_explicit` on `device atomic_ulong*` fails MSL 3.1 compilation on `AMDRadeonX6000MTLDriver`.

---

## 2. Upstream Mullion Native Metal Probe Results (`tests/native/*.swift`)

| Probe | Outcome | Observed Behavior / Root Cause |
|---|---|---|
| `completion_signal` | PASS | Command buffer completion handler works on Metal 3 / RX 6750 GRE |
| `fence_order` | PASS | Metal 3 fence ordering behaves as expected |
| `icb_zero_row` | PASS | ICB zero-row test passes |
| `pass_arrays` | PASS | `131072` argument-buffer/set stress passes |
| `visibility` | PASS | `524288+` byte offsets and `20000` segments pass (exceeds `65528`-byte pre-Apple7 assumption) |
| `vertex_value` | FAIL | Uses Metal 4 MSL constructs unsupported on macOS Metal 3 / AMD |
| `alias_order` | FAIL (exit 132) | Triggered trap/abort in unmodified probe on non-UMA / AMD |
| `view_lifetime` | FAIL (exit 132) | Zero readback from `.shared` render-target texture via `getBytes` on discrete AMD |

---

## 3. Complete File-and-Line Phase 2 Port Matrix (`engine/mullion/src/`)

| Component | Exact Location | Current Assumption / Issue | Phase 2 Action Required |
|---|---|---|---|
| **Placement Sparse Crash** | `src/winemetal/unix/winemetal_unix.c:4348-4355`<br>`src/d3d12/d3d12_device.cpp:341-344`<br>`src/mullion/mullion_format.cpp:202` | `winemetal_unix.c` invokes `[device supportsPlacementSparse]` on `macOS 26.4+` without checking `Apple9`, throwing `NSInvalidArgumentException` on `GFX10_MtlDevice` | Gate `supportsPlacementSparse` behind `[device supportsFamily:MTLGPUFamilyApple9]` in `winemetal_unix.c` (and guard callers cleanly) |
| **Feature Level & Tiled Resources** | `src/d3d12/d3d12_device.cpp:965-971` | `max_level` requires `TiledResourcesTier >= D3D12_TILED_RESOURCES_TIER_2` for `FL 12_0+`; without placement sparse, tier drops and caps max FL to `11_1` | Design D3D12 FL `12_0` / `TiledResourcesTier` compatibility strategy for non-Apple9 macOS discrete GPUs |
| **`MTLResidencySet` Absence** | `src/winemetal/unix/winemetal_unix.c:4758-4763`<br>`src/d3d12/d3d12_device.cpp:382-387, 2598-2913`<br>`src/d3d12/d3d12_command_queue.cpp:1289-1302, 2004-2324`<br>`src/mullion/mullion_heartbeat.cpp` | `newResidencySet` returns `nil`; `d3d12_device` aborts `Initialize()` with `E_FAIL`; D3D12 command encoding relies on global queue `ResidencySet` without per-draw `useResource` | Implement emulated `WMTResidencySet` in `winemetal` (versioned allocation/heap list) and bind batched `useHeaps:count:` + `useResources:count:usage:stages:` once per Metal 3 command encoder |
| **Non-UMA Placement Heaps** | `src/d3d12/d3d12_heap.cpp:96-103`<br>`src/d3d12/d3d12_resource_helper.cpp`<br>`src/d3d12/d3d12_device.cpp:873-888, 1648` | `d3d12_heap.cpp:97` leaves `info.options = {}` (`StorageModeShared`) when `!private_storage`, aborting on `hasUnifiedMemory == false` GPUs; `D3D12_FEATURE_ARCHITECTURE{,1}` hardcodes `TileBasedRenderer = TRUE` | Force `MTLStorageModePrivate` (or non-heap `Shared`/`Managed` buffers for CPU-visible UPLOAD/READBACK) on `!hasUnifiedMemory`; report accurate discrete `TileBasedRenderer = FALSE` & `L1/L0` non-UMA properties |
| **Discrete RT Texture Readback** | `src/mullion/mullion_texture.cpp`<br>`src/d3d12/d3d12_texture.cpp`<br>`src/mullion/mullion_buffer.cpp` | `StorageModeShared` GPU-rendered textures yield zeros in `getBytes` on RX 6750 GRE | Avoid `StorageModeShared` for GPU-written discrete textures; use `.private` + blit staging or `.managed` + `[blit synchronizeResource:]` |
| **DXGI Discrete Memory Info** | `src/dxgi/dxgi_adapter.cpp:117-120, 290-306` | Sets `SharedSystemMemory = desc_.DedicatedVideoMemory` and reports `NON_LOCAL = 0` in `QueryVideoMemoryInfo` | Distinguish VRAM vs shared system memory accurately when `!hasUnifiedMemory` |
| **Zero `gpuCoreCount()`** | `src/winemetal/unix/winemetal_unix.c:4592-4598`<br>`src/d3d12/d3d12_device.cpp:438-445` | IORegistry `"gpu-core-count"` missing on RX 6750 GRE -> `gpuCoreCount() == 0` -> `total_lanes_ == 0` (`TotalLaneCount` & `atomic_locks_` sizing) | Provide safe non-zero CU/core estimation fallback for non-Apple GPUs |
| **Mac2 Format Table Typo** | `src/mullion/mullion_format.cpp:247-248` | Duplicate `APPEND_CAP(WMTPixelFormatR32Uint, ...)`; `WMTPixelFormatR32Sint` omitted in `MTLGPUFamilyMac2` branch | Replace second entry at L248 with `WMTPixelFormatR32Sint` |
| **Shader & Metal Version Gates** | `src/mullion/mullion_info.cpp`<br>`src/mullion/mullion_device.cpp`<br>`src/d3d12/d3d12_device.cpp:1066`<br>`src/d3d11/d3d11.cpp`, `d3d11_pipeline_ts.cpp:152`<br>`src/mullion/mullion_context.cpp:46`<br>`src/mullion/mullion_memory.cpp:152` | `ShaderMetalVersion` caps `!Apple7` at Metal 3.1; `BarycentricsSupported` requires `Metal4`; `d3d11` caps `GetMaxFeatureLevel` at `11_1` only on `Apple7`; `setShouldMaximizeConcurrentCompilation` lacks explicit `!AMD` / non-Apple macOS 26 safety guard; `visibility_result_size_` uses 65 KB on `!Apple7`; `sampler_reduction` checks `family_has(10)` in `winemetal_unix.c` | Audit & align capability checks directly with `Mac2` / `Metal3` (`!Metal4`) hardware probes |

---

## 4. Baseline Unmodified `x86_64` Build & Host Test Verification

### Toolchains Built / Used
- **Meson**: `toolchains/venv/bin/meson` (`1.10.0`)
- **MinGW Cross-Toolchain**: `toolchains/llvm-mingw-20260908-ucrt-macos-universal/bin/x86_64-w64-mingw32-g++` (`clang 23.1.1`)
- **Native Compiler & Metal Toolchain**: Apple Clang `21.0.0`, Xcode `MetalToolchain 17F109` (`Apple metal version 32023.883`), `MacOSX26.5.sdk`
- **Wine Dev Bundle**: `toolchains/wine` (`3Shain/wine v8.16-3shain`)
- **LLVM 15 Native Static Libs**: `toolchains/llvm-darwin` (`llvmorg-15.0.7`, zero-target `x86_64` static libs, verified `Non-fat file ... is architecture: x86_64`)
  - *Build note*: `toolchains/llvm-darwin` was built without `-DCMAKE_OSX_DEPLOYMENT_TARGET=15.0`, causing benign `ld: warning: object file (...) was built for newer 'macOS' version (26.0) than being linked (15.0)` when linking against Mullion's `-mmacosx-version-min=15.0`. Can optionally rebuild LLVM 15 with `-DCMAKE_OSX_DEPLOYMENT_TARGET=15.0` later if targeting macOS 15 distribution.

### Baseline Configure & Compile Result
1. Full build with `-Denable_tests=true` (`Build targets in project: 544`) configured cleanly (`exit 0`), then stopped at **one** upstream C++20 variable-shadowing error inside a Windows test file:
   - `tests/d3d12/d3d12_metalfx.cpp:388:13: error: redefinition of 'rejected' with a different type: 'unsigned int *' vs '(lambda at ../tests/d3d12/d3d12_metalfx.cpp:110:19)'`
2. Runtime-only build (`-Denable_tests=false`, `meson compile -C build-x86_64 && meson install -C build-x86_64`) **compiled, post-processed via `winebuild --builtin`, and installed with exit code 0** into `build/install-baseline/`.

### Installed Baseline Binary Verification (`file`)
- **PE32+ x86-64 Windows DLLs** (`build/install-baseline/x86_64-windows/`):
  - `winemetal.dll`, `dxgi.dll`, `d3d11.dll`, `d3d10core.dll`, `d3d12.dll`, `d3d12core.dll`, `nvapi64.dll`, `nvngx.dll` -> all `PE32+ executable (DLL) (GUI) x86-64, for MS Windows`.
- **Native macOS x86_64 Mach-O Binaries**:
  - `build/install-baseline/x86_64-unix/winemetal.so` -> `Mach-O 64-bit dynamically linked shared library x86_64` (links `@rpath/winemac.so`, `@rpath/ntdll.so`, Metal, MetalFX, IOKit, SQLite3).
  - `engine/mullion/build-x86_64/src/airconv/darwin/airconv` -> `Mach-O 64-bit executable x86_64`.

### Fast `host` Test Suite Baseline (22 Tests, Excluding `host_tessellator`)
All 16 host build dependencies were built selectively with `ninja` and executed via `meson test -C build-x86_64 --no-rebuild`:
- **Passed (`18 / 22`)**:
  - All 14 active C/C++ runtime/airconv/cache unit tests passed: `host_colorspace` (`0.14s`), `host_geometry_budget` (`0.13s`), `host_format` (`0.13s`), `host_rc_self_move` (`0.12s`), `host_private_data` (`0.12s`), `host_denorm` (`1.43s`), `host_readerio_frame` (`0.10s`), `host_ray_dispatchers` (`0.10s`), `host_parse_shared` (`0.15s`), `host_coherent_version` (`0.14s`), `host_pixel_input_declarations` (`0.13s`), `host_shader_store` (`1.09s`), `host_texel_forms` (`11.08s`), `host_sha1` (`0.82s`).
  - 4 Python script tests passed: `host_diag_profile` (`0.32s`), `host_admission` (`11.87s`), `host_frames` (`3.46s`), `host_metal_target` (`0.23s`).
- **Skipped (`1 / 22`)**:
  - `host_dxbc_hash` (`exit status 77`, `0.12s`): `skipped: no directories of shader containers named`.
- **Failed (`3 / 22`, test-harness / x86-environment assumptions only)**:
  - `host_mutate` (`exit status 1`, `17.05s`): `tests/host/mutate.py` regex `native\(.*?\) (\S+)` splits prematurely at `(R)` inside `"13th Gen Intel(R) Core(TM) i5-13490F"`, capturing `'Core(TM)'` instead of the test name.
  - `host_install` (`exit status 1`, `5.35s`): `test_names_what_it_does_not_find` (`tests/host/install.py:104`) expects non-zero exit when `[app]` is omitted (`("My Games",)`), but `install.sh` finds the host's real `/Applications/CrossOver.app` (26.3.0, which contains `lib/dxmt`) and exits `0`.
  - `host_lock` (`exit status 1`, `0.68s`): `tests/host/lock.py:112-113` fails (`wrong: a run that ended while it waited for the lock left its mark`) due to child `SIGTERM` cleanup race in `tests/run.py`.
