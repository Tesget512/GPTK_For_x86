# GPTK_For_x86 External Technical Brief

> **Target Platform**: `x86_64` macOS 26.7.2 (`Darwin 25.6.0`, Build `25G332`) + Discrete AMD Radeon RX 6750 GRE (`0x1002:0x73df`, `AMDRadeonX6000MTLDriver` / `GFX10_MtlDevice`, `MTLGPUFamilyMac2` + `MTLGPUFamilyMetal3`, Non-UMA, no `Apple*` family, no `Metal4`)
>
> **Architecture**: Direct-to-Metal `D3D12` / `D3D11` / `D3D10` / `DXGI` translation (`D3DMetal-x86`, forked from `dttdrv/mullion`) running under CrossOver 26.3 isolated `CX_ROOT` overlay (`CX_GRAPHICS_BACKEND=dxvk` -> `lib/vkd3d-proton`) or pluggable standalone Wine (Gcenx `macOS_Wine_builds` / custom `WINEPREFIX`), managed via `gptk-x86` CLI and **`Port86.app`** (`com.tesget512.port86`).
>
> **AIRCONV_VERSION**: `135` (`engine/mullion/src/airconv/airconv_public.h`, HEAD `b0d397d`)

---

## 1. Repository Topology & Upstream Divergence Inventory

### 1.1 Active Repository State
- **Primary Workspace Repo** (`/Users/tesget/Documents/GPTK_For_x86`, branch `main`):
  - Contains `tools/gptk-x86/`, `tools/probes/`, `tools/suites/`, `AGENTS.md`, `PLAN.md`, `PROGRESS.md`, `docs/UPSTREAM_PR_PLAN.md`; the SwiftUI frontend `Port86` (`com.tesget512.port86`) is split into its own repository (`Tesget512/Port86`, MIT License), and `engine/` is gitignored.
- **Engine Sub-Repo** (`engine/mullion`, forked from `https://github.com/dttdrv/mullion.git`, License: `LGPL-2.1`):
  - Active branch: `x86-d3dmetal` at **`b0d397d`** (`fix(airconv): reject cyclic and helper implicit SIMD barriers`).
  - Upstream baseline (`origin/main`): `11e77a8` (`Merge pull request #336 from cyyever/perf/move-format-stream-result`).
  - Divergence `11e77a8..b0d397d`: **25 commits**, **`70 files changed, 5057 insertions(+), 494 deletions(-)`**.
  - See [docs/UPSTREAM_PR_PLAN.md](UPSTREAM_PR_PLAN.md) for the 5-PR zero-overlap upstream split blueprint (`[A]`) vs downstream `[B]` boundary.
- **Current `v135` AIR Safety Note**:
  - `23df801` raises `AIRCONV_VERSION` to `135` and proves implicit SIMD execution barriers remain on uniform entry paths. `b0d397d` completes the gate: only AIR kernels may receive the implicit barrier, the store block must be acyclic, and it must postdominate entry. Natural loops, irreducible cycles, divergent branches, and helper functions are skipped; explicit `air.wg.barrier` synchronization is preserved.
  - Host CFG coverage reports `0 wrong results`. Offline AIR evidence keeps `air.simdgroup.barrier` in `uniform.v135.ll` and omits it from `divergent.v135.ll`, while retaining the explicit workgroup barrier.
  - The prior v135 divergent live probe returned correct values and process `rc=0`, but global `GPU Activity` and orphaned-VRAM readings later identified an external Microsoft Edge GPU submitter rather than a Wine process. Crash-safe runners now persist every preflight/sample/settle event with `fLastSubmissionPID` process attribution. This is evidence-quality hardening, not a claim that the AMD driver boundary is resolved.
- **Historical `v133 -> v134` Note**:
  - `ca7ae45` (`v134`) added 4 `[A]` spec fixes (parallel 256-thread `sum_pipeline_statistics` + 56 B `mullion_draw_statistics`, wave-reduced DXBC `PSInvocations`, positionless `void` VS `rasterization_enabled = false`, and Metal 3.1 `air.atomic.global` + `air.atomic.fence`).
  - `TD-04` (`gptk-x86` `AIRCONV_VERSION` sync & `package-release.sh` staging) is **resolved** (`AIRCONV_VERSION = 134`, `package-release.sh` delegates staging to `tools/build-runtime.sh --skip-build`).
  - **GravityMark 1.89** (`1920x1080` Rasterization, 200k asteroids): Native Metal `124.1 FPS` (`8.058 ms`); `v134` fixed `c0d733013f` and reduced clean D3D12 main frames to `5.50–10.11 ms`, while an intermittent cross-API AMDGPU `GFX` hang (`Code=2`) and D3D12 `AcquireICB` 5.37 GB VRAM bloat remain under offline stop-loss audit.
  - **Ghostrunner Case A** (`s7` `1024x1024x6 D16_UNORM` GS-emulated cubemap hang): Moved to stop-loss documentation (`AGENTS.md` #20) after `s7_iso_small` (`count=300`) and zero-primitive frustum-culled probes both reproduced the driver hang.

### 1.2 Complete Commit Divergence (`git log --oneline origin/main..HEAD`)
| Commit | Summary | Scope |
| :--- | :--- | :--- |
| `e977d0e` | `fix(d3d12,winemetal): handle mesh binary archive errors and add GS diagnostics (v133)` | 11 files, +221/-35 |
| `e333c29` | `d3d11: enable non-Apple7 varying packing via shared layout helper (v133)` | 10 files, +602/-140 |
| `abfc8c0` | `feat(d3d12): add MULLION_D3D12_DUMP_TRIGGER for on-demand swapchain capture` | 1 file, +31/-20 |
| `e760764` | `fix(airconv,mullion): disable broken RX 6750 GRE helper query and avoid narrowed vector arg bitcasts (v133)` | 9 files, +324/-18 |
| `f6f0487` | `fix(d3d12): avoid speculative RT usage on non-Apple7 textures and resolve via temp RT` | 6 files, +605/-24 |
| `50b3b65` | `fix(d3d12): register placed writable textures and UAV buffers for fallback residency` | 4 files, +519/-6 |
| `213ff53` | `fix(winemetal): emit batched fallback residency per encoder by default` | 1 file, +4/-1 |
| `bad7d25` | `fix(airconv): omit invalid fast_ prefix on half-precision AIR math intrinsics` | 3 files, +16/-4 |
| `8e84d07` | `feat(d3d12): enable Mac2 ordinary varying packing and budget linking by default` | 6 files, +175/-35 |
| `3b023c5` | `Merge upstream Mullion for DXIL mainline validation` | Merge commit |
| `786cd97` | `Align Metal geometry draw argument bindings` | 1 file, +14/-7 |
| `8c212a3` | `feat(d3d12): pack compatible vertex-pixel varyings on RX 6750 GRE` | 8 files, +243/-69 |
| `7e3d66c` | `feat(d3d12): project ordinary vertex outputs to pixel inputs` | 6 files, +55/-10 |
| `e1eec17` | `fix(d3d12): reject incompatible vertex-pixel user signatures` | 1 file, +39 |
| `6b19814` | `test(d3d12): reproduce invalid varying signature acceptance` | 1 file, +11 |
| `affb732` | `test(d3d12): extend varying linkage contract coverage` | 1 file, +123/-32 |
| `b84266f` | `Phase 5: once-per-command-buffer fallback residency, Release Extended HUD, GPU/VRAM/PSO telemetry` | 13 files, +797/-82 |
| `0809b60` | `gptk-compat: support D3DM_ENABLE_METALFX and D3DM_SUPPORT_DXR=0 fallbacks` | 3 files, +6/-1 |
| `b93366d` | `Phase 3B+3C: AMDGPU/non-Apple Metal3 compatibility and correctness fixes` | 20 files, +341/-72 |
| `8b5eb35` | `Phase 2: port D3DMetal-x86 core runtime for x86_64 macOS 26 + AMD Metal 3` | 16 files, +550/-95 |

### 1.3 Upstreamability Classification (`[A]` Spec-Compliant General Fixes vs `[B]` AMD/Mac2 Workarounds)
- **[A] Spec-Compliant General Fixes (Candidates for Upstream PRs)**
  1. **AIR Intrinsic & Type Legalization** (`bad7d25`, `e760764`, `b93366d`):
     - Omit invalid `@air.fast_*.f16` prefix in `AIRBuilder::CreateFPUnOp` / `CreateFPBinOp` when operand scalar type is `half` (`src/airconv/nt/air_builder.cpp:1993,2052`).
     - Avoid narrowed vector argument bitcasts (`e760764`), sanitize `addrspace(2)` and non-alphanumeric global symbol names (`dxil_converter.cpp`), complete 4-element `air.patch` metadata (`air_signature.cpp`), and fix `unpack_d24_unorm` precision (`mullion_command.metal`).
  2. **Non-Apple7 Alignment & Varying Budget Compliance** (`786cd97`, `e1eec17`, `7e3d66c`, `8c212a3`, `8e84d07`, `e333c29`):
     - Enforce `min_gpu_buffer_alignment = 32` for constant bindings on `!WMTGPUFamilyApple7` (`d3d12_device.cpp:342`, geometry/tessellation/upload qwords).
     - Shared D3D11/D3D12 varying layout engine (`src/mullion/mullion_varying_layout.{hpp,cpp}`) enforcing Metal `Mac2`'s 32 stage-in attribute / 124 scalar component limits via deterministic packing, VS->PS semantic projection, centroid/sample-mask handling, and synchronous rejection on overflow.
  3. **Non-Apple7 / Non-UMA / Metal 3 Platform Support** (`8b5eb35`, `b93366d`, `213ff53`, `50b3b65`, `0809b60`, `abfc8c0`, `b84266f`):
     - Batched fallback `WMTResidencySet` via `useHeaps:` / `useResources:` when `MTLResidencySet` is absent, explicit `RegisterResidency` for placed writable resources (`ALLOW_RENDER_TARGET | ALLOW_DEPTH_STENCIL | ALLOW_UNORDERED_ACCESS`), discrete `MTLStorageModePrivate` placement/DS/MSAA heaps, `Apple9` guard on `supportsPlacementSparse`, boundary counter-sampling fallback + 4096 probe cap, `MULLION_D3D12_DUMP_TRIGGER`, Release Extended HUD, and `D3DM_ENABLE_METALFX` / `D3DM_SUPPORT_DXR=0` compatibility env vars.
  4. **`MTLBinaryArchive` Error Handling & Diagnostics** (`e977d0e`):
     - Propagate real `BOOL` return from `_MTLBinaryArchive_add`, skip non-Apple7 mesh archiving, scan archive shards across gaps, prevent `"Nothing to serialize"` empty-shard faults, and gate `setArchived()` strictly on `.add() && serialize()` success.
- **[B] AMD RDNA2 / `AMDRadeonX6000MTLDriver` / `Mac2` Hardware Workarounds & Compromises**
  1. **RX 6750 GRE Helper-Lane Gate** (`e760764`): `SM50_SHADER_FLAG_NO_HELPER_QUERY` (`src/mullion/mullion_info.cpp:94`, `src/airconv/airconv_public.h:600`) keyed strictly to exact device string `"AMD Radeon RX 6750 GRE"` because `simd_is_helper_thread()` returns `true` for all real pixels in full-coverage 16x16 probes.
  2. **Non-RT Texture DCC Avoidance & Temp-RT Resolve** (`f6f0487`): Gates speculative `WMTTextureUsageRenderTarget` behind `WMTGPUFamilyApple7` (`d3d12_texture.cpp:198-201`) to avoid 16 KB RDNA2 DCC tail corruption on placed `A8_UNORM` textures, using temp RT + blit copy in `ResolveSubresourceRegion` (`d3d12_command_list.cpp:4828-4910`). Tradeoff: disables DCC on non-RT UAV textures (`~1.76 ms` GPU overhead in FSR 2.2.1 2.0x).
  3. **AMDGPU Driver Quirk Workarounds** (`b93366d`): Singular `setViewport:`/`setScissorRect:` (`PA_SC_VPORT_SCISSOR_0` shadow cache bug); `MTLFence`-split compute ICB resolver (`d3d12_command_list.cpp:4209`); `MTLSharedEvent` around MetalFX instead of `fence`; gating `alphaToCoverageEnabled`, `OutputMergerLogicOp`, `ShaderBlend`, `setShouldMaximizeConcurrentCompilation`, `currentAllocatedSize` underflow clamping, and `simd_prefix_exclusive_sum` wave-loop fallback.

---

## 2. Structured Technical Debt Ledger

| ID | Category | Exact File & Symbol Anchors | Trigger Condition | Current Workaround / Status | Remediation Cost | Bumps `AIRCONV_VERSION`? |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **TD-01** | Compiler / Render | `src/d3d12/d3d12_command_list.cpp:1945` (`EncodeGeometryDraw`), `src/winemetal/unix/winemetal_unix.c:2005` (`draw_geometry_parts`), `src/mullion/mullion_info.cpp:106` (`MeshBytesPerDraw`) | Same `MTLRenderCommandEncoder` switches between Mesh/GS PSOs followed by large `warps` (`count=207618`, `warps=6921`, `max_parts=0`) on `1024x1024x6 D16_UNORM` 0-RTV cubemap pass (Ghostrunner Case A / `s7`). | Unresolved; `MULLION_D3D12_LOG_GS_DRAWS=1` captures trigger; `s7_a2_only` single-draw passes cleanly. | Low–Med (pass split or `max_object_threadgroups` capping on `!Apple7`, testable in L2 `s7` in seconds) | **No** (if encoder/parts split only) |
| **TD-02** | Compiler / Render | `src/d3d12/d3d12_pipeline_graphics.cpp:896-1035` (`GeometryFunction`, `GeometryVariant`), `src/airconv/dxbc_converter_gs.cpp` | 8 GS+PS PSOs fail Metal link on RX 6750 GRE with `fragment input user(reg0_0/reg2_0) was not found in vertex shader outputs` even on fresh cold cache (`in_archive=0`), all using `discard` + `user(reg)` (Ghostrunner Case B; PBZ has 12 similar failures). | Unresolved; failure-path diag prints exact PSO formats (`rt0=115,rt1=115,dsv=0` & `rtv=0,dsv=250`). | Med (align L2 `b6` to exact `D16_UNORM` / `RGBA16F` descriptors + check cached `gs_main` vs root signature) | **Possible** (if `dxbc_converter_gs.cpp` AIR codegen must change) |
| **TD-03** | Compiler / Tooling | `src/d3d11/d3d11_pipeline_gs.cpp`, `src/d3d11/d3d11_swapchain.cpp` (vs `src/d3d12/d3d12_command_queue.cpp:51-52`) | Ghostrunner `-dx11` reproduces `Code=2 -> Code=4` GPU timeout in transition frame containing 4 `(1 geometry)` encoders even with `MULLION_SHADER_CACHE=0`; DX11 also lacks `MULLION_D3D11_DUMP_TRIGGER` (macOS TCC blocks `screencapture`). | Blocked by TCC for `-dx11` screenshots; GPU timeout unresolved. | Low (port `DUMP_TRIGGER` to DX11, ~1d) + Med (shared GS timeout investigation) | **No** |
| **TD-04** | Tooling / Scripts | `tools/gptk-x86/gptk-x86:27` (`AIRCONV_VERSION = 132`), `tools/helpers/inspect_dxbc_sigs.py:128-135`, `tools/package-release.sh:36` | Running `gptk-x86 cache status/export/import` inspects stale `v132` store while engine builds `v133`; `package-release.sh` stages via `meson install` instead of `build-runtime.sh`'s `.postproc` verification (`build-app.sh` & `BackendService.swift` already prefer `build/runtime`). | Workaround via explicit `--cache-dir` and `tools/build-runtime.sh`. | Very Low (<0.5d) | **No** |
| **TD-05** | Render / Perf | `src/d3d12/d3d12_texture.cpp:197-201`, `src/d3d12/d3d12_command_list.cpp:4828-4910` (`ResolveSubresourceRegion` `needs_temp`) | Non-RT UAV textures on `!Apple7` omit `WMTTextureUsageRenderTarget` (`f6f0487`). | Fixes placed `A8_UNORM` 64-row corruption, but increases FSR 2.2.1 2.0x `gpu_union p50` from `~5.32 ms` to `~7.08 ms` (`+1.76 ms`). | Med (restrict RT usage suppression to placed / 1-BPP / DCC-buggy formats via native probe) | **No** |
| **TD-06** | Runtime / CPU | `src/winemetal/unix/winemetal_unix.c:1197-1210` (`apply_fallback_residency`), `d3d12_texture.cpp:414-417`, `d3d12_buffer.cpp:126` | Non-Apple7 lacks `MTLResidencySet`; per-encoder deduplicated `useHeaps:`/`useResources:` scales with resident heaps + writable placed resources (`497R/27H` on PBZ -> `EncCreate R+C p50 = 8.50 ms` across 88.6 encoders/frame). | `MULLION_RESIDENCY_PER_ENCODER=0` causes ~13% stale-tile corruption (`F6A/F6B`). | High (pass/list active-set tracking without breaking bindless indirect references) | **No** |
| **TD-07** | Runtime / Memory | `src/d3d12/d3d12_device.hpp:774-781` (`Archived`), `src/d3d12/d3d12_device.cpp:308,586-705` (`PipelineArchives`, `WriteArchive`) | `!Apple7` drivers reject mesh binary archives (`e977d0e` skips them cleanly); loaded shards stay resident in `archives_` for device lifetime (PBZ reached `824` shards / `1.95 GiB` shader DB; `d3d12_archive_memory` fails RSS heuristic). | Mesh PSOs recompile from `shaders_310.v133.db` AIR on launch; non-mesh shards load across gaps cleanly. | Med–High (Apple Metal driver limitation for mesh archives; shard LRU needs Metal-safe concurrency analysis) | **No** |
| **TD-08** | Compiler / Gate | `src/mullion/mullion_info.cpp:92-94`, `src/airconv/airconv_public.h:600` (`SM50_SHADER_FLAG_NO_HELPER_QUERY`), `src/airconv/dxil_converter.cpp` | Exact device-name string match `"AMD Radeon RX 6750 GRE"`; other RDNA2/RDNA3/Intel GPUs fall back to unguarded `simd_is_helper_thread()`. | Scoped strictly to verified RX 6750 GRE per `AGENTS.md` #18. | Low (replace name check with micro runtime 16x16 helper probe at device init) | **No** |
| **TD-09** | Compiler / Render | `src/d3d12/d3d12_pipeline_graphics.cpp:1718` (`project_varyings = !mesh && pixel_shader`), `src/d3d11/d3d11_pipeline.cpp:35`, `tests/d3d12/d3d12_varyings.cpp` | `d3d12_varyings` `distances` subtest fails (`0/80`) on default `mesh_only` path (`MULLION_D3D12_PIXEL_CULL=all` plain VS->PS passes `80/80`); varying projection/packing does not cover GS/TS/MS stages. | Plain VS->PS paths covered in D3D12 + D3D11; GS/MS stages unpacked. | Med | **Yes** (`dxbc_converter_gs.cpp`) |
| **TD-10** | Driver / Hardware Boundary | `d3d12_format_msaa`, `d3d12_persistent`, `d3d12_mesh_groups`, `d3d12_streamout`, `d3d11/d3d11_formats`, `d3d10/d3d10_draw`, `d3d12_rayquery`, `d3d12_logic`, `d3d12_alias_chain` | Hardware/driver semantics: AMD `RGBA8Unorm_sRGB` MSAA resolves in sRGB space (`128` vs `188`); `d3d12_persistent` 4096-group inter-WG spin exceeds RDNA2 concurrent WG residency; no `Apple9` placement sparse / render RT / hardware LogicOp gating. | Explicitly documented / skipped or left as known limits; no fake pass. | High or infeasible (requires custom compute/fragment resolve for sRGB MSAA; 4096-group spin is hardware scheduling bound) | **No** (compute MSAA resolve) / N/A |

---

## 3. Multi-API Capability & Verification Carrier Matrix

| Interface / Carrier | Scope / Baseline Tested | Latest Verified Result (`RX 6750 GRE`, macOS 26.7.2) | Key Known Failures / Exclusions |
| :--- | :--- | :--- | :--- |
| **D3D12 (Core & DXIL/DXBC)** | `D3DMetal-x86` primary target (`FL_12_1`, Metal 3, Non-UMA, Tier 2 bindless) | Phase 3C 63-test sweep: `44 PASS` (43 genuine + `dxgi_adapter` 23/24 checks), `3 SKIP`, `16 FAIL`, `0 TIMEOUT`. `v132` 5/5 `vkd3d-proton` suites (`100%`: 76+161+102+27+27). `v132` core `dxil` 17/17 (`font_atlas`, `resolve`, `placed_rt_rmw`, `half`, `geometry`, etc., incl. `MTL_DEBUG_LAYER=1`). `d3d12_varyings` 11/12 (`dxil` & `dxbc`). | `d3d12_varyings distances` (`0/80` default `mesh_only`); `d3d12_format_msaa` sRGB path 0 (`128` vs `188`); `d3d12_persistent` 4096-group limit; `d3d12_mesh_groups` / `d3d12_streamout` (XPC/timeout); `d3d12_rayquery` (`false`); `d3d12_logic` / `d3d12_alias_chain` (`SKIP`). |
| **D3D11** | `d3d11.dll` + `!Apple7` varying packing (`e333c29`, `v133`) | `d3d11_varyings` **5/5 PASS** (default & `MTL_DEBUG_LAYER=1`); `d3d11_metalfx`, `d3d11_psout` PASS; Ghostrunner `-dx11` menu `p50=165.0 FPS`, `v32=0` after `e333c29`. | `d3d11_formats` (`XPC_ERROR_CONNECTION_INTERRUPTED`); `d3d11_depth_stencil` (Wine `d3dcompiler_47` `E5013`); lacks TCC-free swapchain capture; Ghostrunner `-dx11` transition-frame GS `Code=2 -> Code=4`. |
| **D3D10** | `d3d10core.dll` (`d3d11`-backed) | `Build` + builtin DLL verified (`[182/182]`). | `d3d10_draw` streamout `DrawAuto` reads zeros (AMD GS/streamout emulation limit). |
| **DXGI** | `dxgi.dll` + Non-UMA L1/L0 reporting + `D3DM_ENABLE_METALFX` / `D3DM_SUPPORT_DXR=0` | Swapchain composition, `MULLION_D3D12_DUMP_TRIGGER`, HUD telemetry verified across L1–L4. | `dxgi_adapter` expects `"Apple"` in description (23/24 pass); `dxgi_present` missing vblank QPC on frame statistics. |
| **L1: DirectX-Graphics-Samples & MiniEngine Sponza** | `DynamicIndexing`, `ExecuteIndirect`, `Multithreading`, `MiniEngine` (177 SM 6.2 shaders) | All 4 validated against Windows WARP readbacks (`DynamicIndexing` 92.02% exact, MAE `0.033/255`; `MiniEngine` Sponza `v132` MAE `2.306/10-bit`, `v133` `61.5–126.75 FPS`). | None on tested L1 scenes; `RunBounded` / WARP readback only. |
| **L2: AMD Smoldr** | `GPUOpen-Tools/smoldr` (`0c2c8bf`, `8` non-RT scripts) | **7/8 PASS** as-is (`16BitTypes` verified post-migration on `v133`), **8/8 GPU compute correct** (`RootConstArray.sm` has upstream wrong `EXPECT` lines 54–57); `4/4 MTL_DEBUG_LAYER=1` clean. | `examples/rt/` (4 DXR raytracing scripts excluded). |
| **L3: FidelityFX FSR 2.2.1** | `AbandonedWarehouse` & `Sponza-New` (`v133`) | All 5 configs `D3D12_ERRORS=NONE`, `recoveryCount=0..0`; `AbandonedWarehouse` Perf `137.5–143.3 FPS` (`gpu_union p50=7.085 ms`), Quality `91.9 FPS`, Native `57.6 FPS`; `Sponza-New` Quality `40.7 FPS`, Native `33.2 FPS`. | `presentationMode: 1` (borderless) crashes inside app (`+0x22ad4`, `rc=5`); `f6f0487` DCC removal costs `~1.76 ms` in Perf mode. |
| **L4 Active: Ghostrunner Demo (`1249200`)** | Windowed `1920x1080`, DXR off (`-dx12` & `-dx11`, `v133` / `e977d0e`) | **Menu**: DX12 `p50=116.6 FPS`, DX11 `p50=165.0 FPS` (`v32=0`). **In-level**: enters 3D gameplay briefly (`~26.5–32.5 FPS` DX12, `83.6–90.8 FPS` DX11 cold edge) before hitting GS blocker. | **Case A**: DX12 (`s7`) & DX11 transition-frame GS `Code=2` GPU timeout. **Case B**: 8 GS PSO `user(reg0_0/reg2_0)` link failures on cold & warm cache (`Nothing to serialize` now `0`). |
| **Frozen / Excluded** | `PBZ` (Phantom Blade Zero), `3DMark Demo` | **PBZ** frozen at `v132` (`build/archive/pbz-v133` historical): compiled `78,254` PSOs, crisp Chinese UI (`60.2 FPS`), main-menu `36.15 FPS`, 3D background black + 12 GS `user(reg0_0)` + 4 deterministic Compute XPC. **3DMark Demo** excluded: launcher renders broken (`--use-gl=osmesa`). | Neither is on active mainline validation. |

---

## 4. Verified Hardware & Driver Hard Constraints (`RX 6750 GRE` / `AMDRadeonX6000MTLDriver` / macOS 26.7.2)
1. **No `MTLResidencySet`**: `newResidencySetWithDescriptor:` returns `nil` and aborts `MTL_DEBUG_LAYER=1`; must gate behind `MTLGPUFamilyApple7` and use batched `useResources:`/`useHeaps:` **per encoder** (omitting after encoder #1 causes ~13% stale-tile corruption on `MTLLoadActionLoad` + bindless) + explicit `useResources:` on writable placed heap resources.
2. **Non-UMA Discrete Memory (`hasUnifiedMemory == false`)**: `MTLHeap` placement descriptors with `MTLStorageModeShared` abort; Depth/Stencil and MSAA textures require `MTLStorageModePrivate`; `[device currentAllocatedSize]` can underflow `< 0` (`UINT64_MAX` wrap, clamp `(int64_t) < 0` to `0`); GPU-written `.shared` textures read back zeros without `.private`/blit staging.
3. **API / Selector Traps**:
   - `[GFX10_MtlDevice respondsToSelector:@selector(supportsPlacementSparse)]` returns `YES` via `_MTLDevice` but **throws `NSInvalidArgumentException`** if invoked (gate strictly behind `MTLGPUFamilyApple9`).
   - `setShouldMaximizeConcurrentCompilation` crashes AMDGPU on macOS 26.
   - `MTLGPUFamilyMetal4` is `false`; stage/tile counter sampling unsupported (draw/dispatch/blit boundary works; cap probe at `4096` to avoid 4 GB buffer allocation); `render` raytracing/function pointers/dynamic libraries unavailable; `B5G6R5`/`A1BGR5`/`ABGR4`/`BGR5A1`/`XR10`/`R8_sRGB`/`RG8_sRGB` invalid.
4. **Shader & Pipeline Compiler Constraints**:
   - 32 stage-in varying slots / 124 scalar components on `Mac2`; 32-byte constant buffer offset alignment required (`!Apple7`).
   - `simd_is_helper_thread()` returns `true` for all 256 pixels in 16x16 full-coverage probe on RX 6750 GRE (`NO_HELPER_QUERY` needed for 64-bit pixel atomic guards).
   - 64-bit `atomic_fetch_max_explicit` on `device atomic_ulong*` fails MSL 3.1; `@air.fast_*.f16` aborts `MTLCompilerService` (`AMDMTLRelocInfo`).
   - `MTLBinaryArchive` rejects `MTLMeshRenderPipelineDescriptor` archiving and leaves poisoned `supportsFamily(apple7)` `SCRIPT_LIST` entries if mixed into serialized shards.
   - Non-RT speculative `MTLTextureUsageRenderTarget` allocates 16 KB RDNA2 DCC metadata on `2048x2048 A8Unorm` and corrupts 64 scanlines on placed textures; hardware sRGB MSAA resolves in sRGB space (`128` vs linear `188`).
   - Multi-scissor (`count > 1`) with full-RT `rects[0]` hits stale `PA_SC_VPORT_SCISSOR_0` shadow cache bug; Compute ICB indirect-range needs `MTLFence` encoder split; MetalFX ignores `fence` on untracked textures (`MTLSharedEvent` needed).

---

## 5. Active Blockers & Open Hypotheses (Ghostrunner Case A & Case B)

### 5.1 Case A — Geometry/Mesh Cubemap GPU Timeout (`Code=2`)
- **Verified Facts**:
  - `MULLION_D3D12_ISOLATE=1` + `MULLION_D3D12_LOG_GS_DRAWS=1` (`casea_isolate_gslog`) isolated the very first `MTLCommandBufferErrorDomain Code=2` (`command buffer 63777`) to `pass=54128` containing two direct indexed `TRIANGLELIST` (`R16_UINT`) GS draws on a `1024x1024x6 DXGI_FORMAT_D16_UNORM` depth-only (0-RTV) target:
    1. Draw 1: `5918024c + d1cea162 + f364efa2`, `count=6`, `warps=1`, `max_parts=0`, `vtx_regs=2`.
    2. Draw 2: `5f18523f + 5be4b31c + 1bc36127`, `count=207618` (69,206 tris), `warps=6921`, `max_parts=0`, `vtx_regs=6`.
  - L2 probe `d3d12_gs_cubemap_timeout.exe dxbc s7` **deterministically reproduces `Code=2` in seconds** (`hr=0x887a0006` -> `0x887a0005`) with the exact same `MTLCommandEncoderErrorState` label — even with tiny 0.05x0.05 triangles (`full_tri=0`), proving it is **not** fragment fillrate.
  - Conversely, `s7_a2_only` (Draw 2 **alone**, `count=207618`, `warps=6921`, `1024x1024x6 D16_UNORM`) **passes (`hr=0x00000000`)**.
- **Open Hypotheses to Test Next**:
  - Why does Draw 1 (`d1cea162`) followed by Draw 2 (`5be4b31c`, `warps=6921`) inside the **same** `MTLRenderCommandEncoder` hang the AMD Mesh/GS frontend on `1024x1024x6 D16_UNORM`, while Draw 2 alone succeeds and `s6c` (`64x64x6 + RTV + 1024 tris`) succeeds?
  - Candidate fixes testable immediately in L2 `s7` without touching `airconv`: (1) split encoders across incompatible Mesh PSO switches or cap `max_object_threadgroups` per `drawMeshThreadgroups:` batch (`draw_geometry_parts`), (2) flush/split around 6-slice `SV_RenderTargetArrayIndex` cubemap transitions on `!Apple7`.

### 5.2 Case B — `GeometryVariant user(reg0_0 / reg2_0)` Missing Output Link Failure
- **Verified Facts**:
  - `e977d0e` eliminated `"Nothing to serialize"` (0 across all 3 runs) and proved binary archive shard gaps/contamination are **NOT** the sole root cause: even on a completely fresh cold cache (`in_archive=0`), **the exact same 8 `GeometryVariant` PSOs** fail on `path=Deferred`, `strip=0`, `prim=3`, `pass_through=0`, `mesh_only=0`, `layout_type=0`:
    - `bf5c577c + 1f3d6dbc` + 3 `discard` PS (`30c415e0`, `53417171`, `fc0d9b94`) with `rt0=115, rt1=115, dsv_fmt=0` -> `user(reg0_0)`.
    - `139d8204`/`e359ee22 + c0ba2dbd` + 4 `discard` PS (`0c03fd09`, `d22956c3`, `bed00d2e`, `a0cdd94c`) with `rtv_mask=0x0, dsv_fmt=250 (D16_UNORM)` -> `user(reg2_0)`.
  - Every cached PS entry in fresh `shaders_310.v133.db` declares `user(reg0_0/1)` or `user(reg2_0/1)`.
- **Open Hypotheses to Test Next**:
  - Earlier L2 `d3d12_gs_discard_link` `b6` passed because it used `D32_FLOAT` / `RGBA8_UNORM` rather than Ghostrunner's exact `D16_UNORM` (`0 RTV`) and `2x RGBA16F` (`0 DSV`), AND `fresh_cold` `shaders_310.v133.db` still contains `regs=[]` `gs_main` variants (`GS[75]`, `GS[898]`, `GS[1218]`, etc.) — need to verify whether the failing `gs_func` in `Deferred` actually lacked `user(reg)` due to a GS specialization/root-sig mismatch or triggered AMD linker elimination under `D16_UNORM` / `2x RGBA16F`.

---

## 6. Medium/Short-Term Roadmap Proposal (For External Review)

### 6.1 Proposed 3-Iteration Sequence
1. **Iteration 1 — Close Ghostrunner Case A & Tooling Hygiene (`AIRCONV_VERSION` stays `133` if possible)**:
   - Use L2 `s7` to test pass-splitting / `max_object_threadgroups` chunking for `!Apple7` Mesh/GS PSO transitions (`d3d12_command_list.cpp` / `winemetal_unix.c`); once `s7` passes, re-test Ghostrunner DX12 & DX11 transition frames.
   - Sync `tools/gptk-x86/gptk-x86` `AIRCONV_VERSION=133`, unify `package-release.sh` with `build-runtime.sh`, generalize `inspect_dxbc_sigs.py`, and port `MULLION_D3D11_DUMP_TRIGGER` to DX11.
2. **Iteration 2 — Root-Cause & Resolve Case B (`user(reg)`) + Reclaim Non-RT DCC Perf**:
   - Reproduce Case B cleanly in L2 `d3d12_gs_discard_link` using exact `D16_UNORM` / `RGBA16F` descriptors and inspect the exact `gs_func` AIR; apply minimal compiler or descriptor fix (bump `AIRCONV_VERSION` -> `134` only if `airconv` changes).
   - Narrow `f6f0487` non-RT RT-usage suppression strictly to placed/DCC-sensitive formats so FSR 2.2.1 regains the `~1.76 ms` Compute UAV bandwidth.
3. **Iteration 3 — Upstream PR Split (`[A]` cleanly separated from `[B]`) & Non-GS Breadth**:
   - Upstream `[A]` commits (`bad7d25`, narrowed bitcast fix, `mullion_varying_layout`, 32-byte alignment, `_MTLBinaryArchive_add` error check) toward `dttdrv/mullion`.
   - Maintain a clean rebaseable `!Apple7`/`Mac2` driver-quirk patch queue on `fork/x86-d3dmetal`, then expand L3/L4 validation across UE4/UE5 DX12 & DX11 workloads.

### 6.2 Explicit Non-Goals
- No game-title / executable / shader-hash branching in translation semantics.
- No introduction of Vulkan / MoltenVK compatibility layers into the Metal 3 mainline.
- No speculative `Metal 4` or `Apple9` placement-sparse emulation on unsupported drivers.
- No fixes targeting artificial 4096-group persistent spin (`d3d12_persistent`) or hardware `RGBA8_sRGB` MSAA resolve unless observed as a real application blocker.

### 6.3 Key Questions for External Reviewers
1. **Case A Pass-Split vs Batching Bound**: Given `s7_a2_only` (`warps=6921`) passes while `s7` (`d1cea162` -> `5be4b31c`) hangs in the same render encoder on `1024x1024x6 D16_UNORM`, should `!Apple7` end/split the `MTLRenderCommandEncoder` on Geometry/Mesh PSO switches (after a draw), cap `MeshBytesPerDraw` / `max_object_threadgroups` per encoder, or insert an `MTLFence`/state flush?
2. **DCC Suppression Precision vs Temp-RT Resolve**: Is narrowing `f6f0487`'s `WMTTextureUsageRenderTarget` suppression solely to `D3D12_HEAP_FLAG`/Placed or sub-32bpp (`A8`/`R8`/block-compressed) textures safe enough on RDNA2 to recover FSR2's `~1.76 ms` without risking silent DCC corruption on committed `RGBA16F` UAVs?
3. **Per-Encoder Residency Scaling**: On heavy scenes (`>500` resources, `>80` encoders/frame -> `8.5 ms` `EncCreate`), what is the lowest-risk active-set narrowing strategy for `apply_fallback_residency` that stays sound with Tier-2 bindless argument buffers?
