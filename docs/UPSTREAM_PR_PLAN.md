# Upstream PR Split Blueprint (`dttdrv/mullion`)

> **Engine Baseline**: `11e77a8` (`Merge pull request #336 from cyyever/perf/move-format-stream-result`)
>
> **Fork HEAD (`Tesget512/mullion`, branch `x86-d3dmetal`)**: `b0d397d` (`AIRCONV_VERSION = 135`, `25` commits ahead of `11e77a8`, `70 files changed, 5057 insertions(+), 494 deletions(-)`)
>
> **Scope Rule**: Only `[A]` changes strictly grounded in Metal 3 / Direct3D 11–12 / AIR specifications are proposed as upstream PRs. All `[B]` AMD RDNA2 / `AMDRadeonX6000MTLDriver` workarounds and downstream tooling helpers remain cleanly isolated on `fork/x86-d3dmetal`.

---

## 1. Splitting Principles & Versioning Coordination

1. **Zero Cross-PR Dependency**: Each PR targets a distinct subsystem (`airconv` intrinsic legalization, `d3d12` void-VS + `PIPELINE_STATISTICS`, `airconv` Metal 3.1 `globallycoherent`, `mullion` Mac2 varying packing + 32B constant alignment, `d3d12`/`winemetal` binary archive handling) and can be reviewed, rebased, and CI-tested independently against `dttdrv/mullion/main`.
2. **Coordinate `AIRCONV_VERSION` at Upstream Merge Time**:
   - Our local fork uses `126 -> 133 -> 134 -> 135`.
   - Each upstream PR touching `src/airconv/*` should bump `AIRCONV_VERSION` by `+1` relative to upstream `main` at the time that PR lands (do not hardcode `134` in PR diffs).
3. **Clean Separation at Shared Files**:
   - In `src/d3d12/d3d12_pipeline_graphics.cpp`, `VertexShaderHasPosition` (PR-2), `VaryingLayout` projection/packing (PR-4), and `GeometryVariant` failure diagnostics (PR-5 / `[B]`) touch disjoint functions/hunks.
   - In `src/d3d12/d3d12_command_signature.cpp` and `src/d3d12/d3d12_command_allocator.hpp`, `mullion_draw_statistics` + `kIndirectResolverThreads = 256` (PR-2) and `IndirectMeshDraw` 32B alignment (PR-4) touch disjoint structs/methods.

---

## 2. Five Independent `[A]` Upstream PR Packages

### PR-1 (`airconv`): Fix Half-Precision AIR Intrinsics, Narrowed Vector Argument Bitcasts, and DXIL Legalization

- **Problem Solved**:
  - `AIRBuilder::CreateFPUnOp` / `CreateFPBinOp` emitted invalid `air.fast_<op>.f16` intrinsic names for half-precision operations (`Metal` requires `air.<op>.f16` without `fast_`), aborting `MTLCompilerService`.
  - Compute sysval / narrowed scalar-to-vector helper paths generated mismatched vector bitcasts on narrowed DXIL arguments (`d3d12_compute_sysval_narrow`).
  - DXIL converter left illegal `addrspace(2)` pointers / non-alphanumeric characters in global symbols and incomplete 3-element (instead of 4-tuple) `air.patch` metadata, while `unpack_d24_unorm` in `mullion_command.metal` suffered `fma` rounding precision loss.
- **Source Commits (clean cherry-pick / subset)**:
  - `bad7d25` (full commit)
  - `e760764` (**excluding** `SM50_SHADER_FLAG_NO_HELPER_QUERY` and RX 6750 GRE string gate in `src/mullion/mullion_info.cpp` / `src/airconv/dxbc_converter.cpp`)
  - `b93366d` (**subset only**: `src/airconv/air_signature.cpp`, `src/airconv/dxil_converter.cpp`, `src/mullion/mullion_command.metal`)
  - `23df801` + `b0d397d` (implicit SIMD-group execution-barrier uniformity gate and host CFG coverage)
- **Files Modified**:
  - `src/airconv/nt/air_builder.hpp`, `src/airconv/nt/air_builder.cpp`
  - `src/airconv/airconv_context.cpp`
  - `src/airconv/dxbc_converter_vrs.cpp`
  - `src/airconv/dxil_converter.cpp`
  - `src/airconv/air_signature.cpp`
  - `src/mullion/mullion_command.metal`
  - `src/airconv/airconv_public.h` (`AIRCONV_VERSION` +1 on merge)
  - `tests/d3d12/d3d12_half.cpp`, `tests/d3d12/d3d12_compute_sysval_narrow.cpp`, `tests/d3d12/meson.build`
- **`[B]` Boundary**: `SM50_SHADER_FLAG_NO_HELPER_QUERY` (tied to `"AMD Radeon RX 6750 GRE"`) is **excluded** and kept downstream.
- **Independent L2 Verification**:
  ```sh
  d3d12_half.exe
  d3d12_compute_sysval_narrow.exe
  d3d12_formats.exe
  ```

---

### PR-2 (`d3d12`, `airconv`): Fix Positionless (`void`) VS `rasterization_enabled`, 56 B Statistics Stride, and Parallel Pipeline Statistics Reduction

- **Problem Solved**:
  1. D3D12 pipelines with a vertex shader that omits `SV_Position` (returning `void`) and binds `DSVFormat != DXGI_FORMAT_UNKNOWN` (e.g. UAV-only stream/compute-in-VS passes) failed Metal PSO creation with `"RasterizationEnabled is true but the vertex shader's return type is void"`, because the existing `!dsv_mask` check missed `void` VS with depth formats.
  2. `struct mullion_draw_statistics` in `d3d12_command_signature.cpp` declared `3 × ulong` (24 B) instead of matching `PipelineStatisticsResult`'s `7 × ulong` (56 B), and `sum_pipeline_statistics` summed `draw_statistics_` serially on 1 thread while the indirect resolver serialized extra statistics slots. Switching to `DrawStatisticsSpan` (`{count, length}`), a 256-thread tree reduction (`threadgroup ulong scratch[256]`) in `sum_pipeline_statistics`, and `kIndirectResolverThreads = 256` cuts `sum_pipeline_statistics` on RX 6750 GRE from `248.89 ms avg` (`4,480.10 ms` total) to `0.041 ms avg` (`1.11 ms` total, **>4,000× speedup**).
  3. Wave-reducing DXBC `PSInvocations` via `air.simd_ballot.i64(true)` + `ctpop` + `air.simd_is_first()` avoids per-pixel atomic contention and avoids `simd_is_helper_thread()` (hardware-buggy on RX 6750 GRE) while strictly counting active covered lanes.
- **Source Commits**:
  - `ca7ae45` (**Fixes 1, 2, and 3 only**, plus test addition from `tools/probes/d3d12_void_vs_uav.cpp` -> `tests/d3d12/d3d12_void_vs_uav.cpp`)
- **Files Modified**:
  - `src/d3d12/d3d12_pipeline_graphics.cpp` (`VertexShaderHasPosition`)
  - `src/d3d12/d3d12_command_allocator.hpp`, `src/d3d12/d3d12_command_allocator.cpp` (`kIndirectResolverThreads`, `IndirectResolverThreadgroupSize`)
  - `src/d3d12/d3d12_command_signature.cpp` (56 B `mullion_draw_statistics`, `kIndirectResolverThreads = 256` tree reduction)
  - `src/d3d12/d3d12_command_list.cpp` (`DrawStatisticsSpan` allocation & binding)
  - `src/mullion/mullion_command.metal` (`DrawStatisticsSlot`, parallel `sum_pipeline_statistics`)
  - `src/airconv/dxbc_converter.cpp` (wave-reduced `PSInvocations`)
  - `src/airconv/airconv_public.h` (`AIRCONV_VERSION` +1 on merge)
  - `tests/d3d12/d3d12_void_vs_uav.cpp` (port from `tools/probes/d3d12_void_vs_uav.cpp`)
- **`[B]` Boundary**: None; purely spec-compliant D3D12/Metal behavior, benefiting Apple Silicon as well as Intel/AMD.
- **Independent L2 Verification**:
  ```sh
  d3d12_void_vs_uav.exe        # dxil & dxbc: PASS (IA=3072/1024, VS=3072, C=1024/1024, PS=1024)
  d3d12_pipeline_statistics.exe
  d3d12_indirect.exe
  d3d12_indirect_draw.exe
  ```

---

### PR-3 (`airconv`): Enable Metal 3.1 `globallycoherent` Buffer Ops (`air.atomic.global`) and `air.atomic.fence`

- **Problem Solved**:
  - Upstream disabled `globallycoherent` buffers and device-scope fences below Metal 3.2 (`MTLLanguageVersion3_2`). However, Metal 3.1 (`AIR 2.6`) officially supports `atomic_load_explicit` / `atomic_store_explicit` (`air.atomic.global.load/store.i32`) and `atomic_thread_fence(mem_flags::mem_device, ...)` (`air.atomic.fence`), whereas Metal 3.2's `air.load/store.device_coherent` crashes `MTLCompilerService` (`XPC_ERROR_CONNECTION_INTERRUPTED`) on `AMDRadeonX6000MTLDriver`.
  - Splitting `SupportsBufferCoherency()` (`>= SM50_SHADER_METAL_310`) from texture `SupportsMemoryCoherency()` (`>= SM50_SHADER_METAL_320`), implementing `air.atomic.global.load/store.i32` for 32-bit `i32`/`float` across `air_builder`, and lowering `SupportsNonExecutionBarrier()` to Metal 3.1 enables valid device-coherent UAV buffers and fences across all Metal 3.1 GPUs without hitting `air.*.device_coherent`.
- **Source Commits**:
  - `ca7ae45` (**Fix 4 only**)
- **Files Modified**:
  - `src/airconv/nt/air_builder.hpp`, `src/airconv/nt/air_builder.cpp` (`IsAIR27()`, `CreateDeviceCoherentLoad`, `CreateDeviceCoherentStore`)
  - `src/airconv/nt/dxbc_converter_base.hpp`, `src/airconv/nt/dxbc_converter_base.cpp` (`SupportsBufferCoherency`, `SupportsNonExecutionBarrier`)
  - `src/airconv/airconv_public.h` (`AIRCONV_VERSION` +1 on merge)
- **`[B]` Boundary**: Avoids any GPU-name gate; uses standard Metal 3.1 AIR intrinsics verified cleanly on native Metal (`maxThreads=1024, simd=32`) and RX 6750 GRE.
- **Independent L2 Verification**:
  ```sh
  d3d12_groupsync.exe           # dxil & dxbc (+ MTL_DEBUG_LAYER=1)
  d3d12_buffer_stores.exe       # dxil
  ```

---

### PR-4 (`mullion`, `d3d12`, `d3d11`, `airconv`): Non-Apple7 32-Byte Constant Alignment & Shared `Mac2` Varying Budget Engine

- **Problem Solved**:
  - Non-Apple7 (`!MTLGPUFamilyApple7`) Metal GPUs require 32-byte constant buffer offset alignment (`min_gpu_buffer_alignment = 32`, including geometry/tessellation draw argument bindings and `IndirectMeshDraw`) and enforce `Mac2`'s 32 stage-in attribute / 124 scalar component cap.
  - Introduces shared `src/mullion/mullion_varying_layout.{hpp,cpp}` used by both `d3d12` and `d3d11` pipelines to project vertex outputs onto active pixel inputs, pack compatible scalar/vector varyings deterministically within the 32-slot / 124-scalar budget, preserve `SV_IsFrontFace` / centroid / sample-mask semantics, and fail PSO creation cleanly rather than failing late or corrupting bindings on overflow.
- **Source Commits**:
  - `affb732`, `6b19814`, `e1eec17`, `7e3d66c`, `8c212a3`, `786cd97`, `8e84d07`, `e333c29`, `2870cfc`
  - **Note on `b93366d`**: Include the `min_gpu_buffer_alignment = 32` constant-alignment hunks (`src/d3d12/d3d12_device.cpp`, `d3d12_command_allocator.*`, `d3d12_command_list.cpp`) if not already upstreamed.
- **Files Modified**:
  - `src/mullion/meson.build`, `src/mullion/mullion_varying_layout.hpp`, `src/mullion/mullion_varying_layout.cpp`
  - `src/airconv/airconv_public.h`, `src/airconv/dxbc_converter.{hpp,cpp}`, `src/airconv/dxbc_converter_basicblock.cpp`, `src/airconv/dxbc_converter_gs.cpp`, `src/airconv/dxbc_signature.cpp`
  - `src/d3d12/d3d12_pipeline_graphics.cpp`, `src/d3d12/d3d12_command_list.cpp`, `src/d3d12/d3d12_command_allocator.hpp`, `src/d3d12/d3d12_command_signature.cpp`
  - `src/d3d11/d3d11_pipeline.cpp`, `src/d3d11/d3d11_pipeline_cache.cpp`, `src/d3d11/d3d11_shader.{hpp,cpp}`
  - `tests/d3d12/d3d12_varyings.cpp`, `tests/d3d11/d3d11_varyings.cpp`, `tests/d3d11/meson.build`
- **`[B]` Boundary**: Strictly honors `!WMTGPUFamilyApple7` capability queries and Metal `Mac2` stage-in resource table limits with zero vendor/GPU-string checks.
- **Independent L2 Verification**:
  ```sh
  d3d12_varyings.exe
  d3d11_varyings.exe
  d3d12_geometry.exe
  ```

---

### PR-5 (`d3d12`, `winemetal`): Handle `MTLBinaryArchive` Add Errors & Multi-Shard Scanning Cleanly

- **Problem Solved**:
  - `MTLBinaryArchive_add` previously ignored Apple's `BOOL` return value (`addRenderPipelineFunctionsWithDescriptor:error:` / `addComputePipelineFunctionsWithDescriptor:error:`), silently marking rejected pipelines as archived, triggering `"Nothing to serialize"` errors on empty shards, and leaving unarchived `SCRIPT_LIST` entries when mesh descriptors failed on non-Apple7 GPUs.
  - Returns `BOOL` from `MTLBinaryArchive_add`, skips mesh pipeline archiving on `!WMTGPUFamilyApple7`, scans archive shards across numbering gaps (`next_archive_shard_`), and marks `setArchived()` only after both `.add()` and `serialize()` succeed.
- **Source Commits**:
  - `e977d0e` (**excluding** `MULLION_D3D12_LOG_GS_DRAWS=1` temporary diagnostic fields/logging in `d3d12_command_encoder.hpp`, `d3d12_command_list.cpp`, `d3d12_command_queue.cpp`)
- **Files Modified**:
  - `src/winemetal/Metal.hpp`, `src/winemetal/winemetal.h`, `src/winemetal/winemetal_thunks.h`, `src/winemetal/winemetal_thunks.c`, `src/winemetal/unix/winemetal_unix.c`
  - `src/d3d12/d3d12_device.hpp`, `src/d3d12/d3d12_device.cpp`, `src/d3d12/d3d12_pipeline_graphics.cpp`
- **`[B]` Boundary**: Temporary `MULLION_D3D12_LOG_GS_DRAWS` and diagnostic swapchain hooks (`abfc8c0`) remain downstream.
- **Independent L2 Verification**:
  ```sh
  d3d12_archive.exe
  d3d12_geometry.exe   # verify 0 "Nothing to serialize" logs on cold + warm restart
  ```

---

## 3. `[B]` Downstream-Only Isolation Inventory (`fork/x86-d3dmetal`)

These patches address verified `AMDRadeonX6000MTLDriver` / `Mac2` / macOS 26 driver bugs or provide downstream GPTK/HUD UX and **must NOT be conflated with `[A]` upstream PRs**:

| Category | Commits / Anchors | Technical Reason Kept Downstream |
| :--- | :--- | :--- |
| **RX 6750 GRE Pixel Helper Gate** | `e760764` (`mullion_info.cpp`, `SM50_SHADER_FLAG_NO_HELPER_QUERY`) | Hardware-specific device-name gate for `simd_is_helper_thread() == true` across all 256 pixels in 16x16 probes on RX 6750 GRE (`AGENTS.md` #18). |
| **Non-RT RDNA2 DCC Avoidance & Temp-RT Resolve** | `f6f0487` (`d3d12_texture.cpp`, `d3d12_command_list.cpp`) | Suppresses speculative `WMTTextureUsageRenderTarget` on `!Apple7` to avoid 16 KB RDNA2 DCC metadata corruption on placed `A8_UNORM` textures (`AGENTS.md` #19); trades ~1.76 ms compute UAV bandwidth in FSR2. |
| **Per-Encoder Batched Fallback Residency & Placed Writable Registration** | `8b5eb35`, `b84266f`, `213ff53`, `50b3b65` | Required when `MTLResidencySet` is unavailable; includes writable placed resource tracking and `MULLION_RESIDENCY_PER_ENCODER` toggle (`AGENTS.md` #1, #17). Needs upstream maintainer design agreement before upstreaming. |
| **AMDGPU Driver Quirk Workarounds** | `b93366d` (`winemetal_unix.c`, `d3d12_command_list.cpp`, `d3d12_device.cpp`, `d3d12_texture.cpp`, `d3d12_heap.cpp`, `mullion_context.cpp`, `dxgi_adapter.cpp`) | Singular `setViewport:`/`setScissorRect:` (`PA_SC_VPORT_SCISSOR_0` shadow bug); fenced dual-pass compute ICB resolver; `MTLSharedEvent` around MetalFX; `Apple9` guard on `supportsPlacementSparse`; `currentAllocatedSize` underflow clamp; `setShouldMaximizeConcurrentCompilation` guard; `TimestampSamples::Take` 4096 cap; `alphaToCoverageEnabled`, `LogicOp`, `ShaderBlend`, and Non-UMA L1/L0 pool reporting (`AGENTS.md` #2–#15). |
| **Downstream Compatibility & Telemetry** | `0809b60`, `b84266f`, `abfc8c0`, `e977d0e` (`MULLION_D3D12_LOG_GS_DRAWS`) | Apple GPTK env aliases (`D3DM_ENABLE_METALFX`, `D3DM_SUPPORT_DXR=0`), Release Extended Metal HUD (`mullion_hud_state.*`), `MULLION_D3D12_DUMP_TRIGGER`, and GS draw logger. |

---

## 4. Recommended Submission Order

1. **First Wave (Zero UI/API risk)**: Submit **PR-1** (`airconv` half/bitcast/DXIL fixes) and **PR-5** (`MTLBinaryArchive` error checks) simultaneously — completely disjoint files.
2. **Second Wave**: Submit **PR-2** (`void` VS `rasterization_enabled` + parallel `PIPELINE_STATISTICS` + wave `PSInvocations`) and **PR-3** (Metal 3.1 `globallycoherent` buffer + `air.atomic.fence`) — zero file overlap with each other; coordinate `AIRCONV_VERSION` bump.
3. **Third Wave (Larger architectural review)**: Submit **PR-4** (`mullion_varying_layout` + 32B alignment), splitting 32B alignment (`IndirectMeshDraw` + constant alignment) out as a tiny prerequisite PR if reviewers prefer smaller diffs.
