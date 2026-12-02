# Offline REA and Real-World Compatibility Audit

Date: 2026-12-02

Status: offline research only. No Metal, Wine, D3D, GPU, or live application
workload was executed. No engine source was changed and `AIRCONV_VERSION`
remains `135`.

## 1. Scope, Redlines and Evidence Discipline

This audit covers three independent questions:

1. Hidden `!Apple7` / Metal 3.1 compiler and runtime risks in
   `engine/mullion`.
2. Apple GPTK / D3DMetal and `AMDRadeonX6000MTLDriver` architecture evidence
   recoverable through REA.
3. Real-world compatibility gaps in Port86 and the four graphics backends
   (`d3dmetal`, `dxvk`, `dxmt`, and WineD3D).

The following redlines applied throughout:

- no GravityMark DX11 or DX12 run;
- no blacklisted L2 test;
- no Metal, Wine, D3D, or GPU workload;
- no host reboot;
- no write to `/Applications/CrossOver.app`;
- no access that modifies formal Steam bottles or `DailyApps`;
- no engine source edit and no `AIRCONV_VERSION` change;
- no push to the upstream `dttdrv/mullion` remote;
- subagents were constrained to read-only work.

Evidence is classified as:

- **Observed**: directly present in source, a shipped binary, or a tool result.
- **Inference**: follows from an API contract or observed implementation shape,
  but lacks a live behavioral test.
- **Unknown**: not established by the available artifact or source.

## 2. Repository and Host Baseline

| Repository | Branch | HEAD before this documentation commit | Worktree |
| --- | --- | --- | --- |
| `GPTK_For_x86` | `main` | `85775b52869b4a59cef2b276474babfcb61bce37` | clean before branch |
| `Port86` | `main` | `1d5cdee705b3ff395371ba8cac41bd8692c507cd` | clean |
| `engine/mullion` | `x86-d3dmetal` | `b0d397d141e25c70edd3dd3a66ba0cc197a89a18` | clean |

Host:

- macOS `26.7.2` build `25G332`, Darwin `25.6.0`, `x86_64`
- AMD Radeon RX 6750 GRE
- `AMDRadeonX6000MTLDriver` / `GFX10_MtlDevice`
- `MTLGPUFamilyMac2` and `MTLGPUFamilyMetal3`
- no Apple GPU family, no Metal 4, non-UMA

The current GPU health counters were intentionally not queried in this
CPU-only round. They are not claimed as zero.

## 3. REA Readiness and Artifact Inventory

### 3.1 REA MCP and local provider

Observed:

- `rea-agents` CLI reports version `7.0.0`.
- The installed skill is aligned at version `63` with `274` tools.
- The Codex MCP registration is owned and aligned in
  `/Users/tesget/.codex/config.toml`.
- Ghidra `12.2` was installed at `/Applications/ghidra_12.2_PUBLIC`.
- The official Ghidra archive omits a macOS x64 decompiler. The matching
  native executable was built from the archive's own source with
  `DEVELOPER_DIR=/Library/Developer/CommandLineTools`.
- Ghidra provider checks now pass: installation, version, headless launcher,
  native decompiler, and JDK.

The registration now carries:

```text
GHIDRA_INSTALL_DIR=/Applications/ghidra_12.2_PUBLIC
JAVA_HOME=/Users/tesget/Library/Java/JavaVirtualMachines/temurin-25.jdk/Contents/Home
REA_GHIDRA_CHECKPOINT_DIR=/Users/tesget/Library/Caches/rea-ghidra
```

The running Harness must be restarted once before the current MCP process
inherits those provider environment values. This does not require a macOS
reboot. Deep CLI evidence in this report was obtained without a Harness
restart.

### 3.2 Binary identities

| Artifact | SHA-256 | Evidence boundary |
| --- | --- | --- |
| `D3DMetal` | `05a7beaed4494a4f5f53d3f626a82fffc3b70146436a908b7048a0632a49e1a8` | Mach-O x86_64, version `3.0`, UUID `9EA3950A-A93F-35BD-8B03-2BF9DC7A1FA4` |
| `libd3dshared.dylib` | `5131e631eee8b542eadf48f4df9fd662d9aeeb59139137e0e6e14047dc434995` | Mach-O x86_64 |
| `libmetalirconverter.dylib` | `3ece96e39a4c1566892908562a61775561a5cd708681c58f2ac442dc0dbe2397` | Mach-O x86_64, 28 MB |
| extracted `AMDRadeonX6000MTLDriver` | `3ce85a36d91c087c5c29ebae713bf318c37b46db90c6b063d33bff23a48ae4aa` | analysis copy from dyld shared cache, x86_64h, UUID `F89F483D-39AC-368D-B9D9-FB689179EFD2` |
| extracted `Metal` | `3e725e4144b5d78f2fa3fe651e6e2029f42b80e570beedade191bce38980ab61` | analysis copy from dyld shared cache, x86_64 |

The extracted images are analysis copies. They are not the original system
files and do not establish byte-for-byte runtime mappings after dyld slide and
fixup processing.

The on-disk `AMDRadeonX6000MTLDriver.bundle/Contents/MacOS` directory is empty.
The implementation image is carried by:

```text
/System/Volumes/Preboot/Cryptexes/OS/System/Library/dyld/dyld_shared_cache_x86_64h
```

The shared cache and its map were read directly. `ipsw dyld extract` created
private analysis copies under `~/Library/Caches/rea-ghidra/dsc-extract/`.

### 3.3 REA evidence identifiers

| Evidence | ID |
| --- | --- |
| D3DMetal Mach-O summary | `ev_0a6b94d37e7a2759c5237d208e1a271cdda0aea369a460a03e6a6f92af61f76c` |
| D3DMetal Mach-O detail | `ev_7f3d2405170e4bc0503180b5742b0a0028385e41b4deedf9df3417ab513ecfcf`; parent `ev_b2e3ab0f2d69ac6f0743b261234d92637ed40cd659ba5bdf33e17390c43bf42e` |
| D3DMetal focused strings | `ev_fa154838b27685a40d75a9b14ae4aada8a8e5416071a0dfd100fe926c651e6cc` |
| D3DMetal process search | `ev_d676e3a84b3841177ff48bbe69a2f12c0808bdf16ba33f2c068ec5a291d6a333` |
| `libmetalirconverter` Mach-O | `ev_734d9807b8c206efe3ca35bcb47a8cd93bce232c877a12941f6cae97fafc69e7` |
| AMD driver Ghidra inventory | `ev_87e7800282c36401faebad4b1f869c9b01b7c5ee3317dee4d631e5c0be9de8ac` |
| AMD driver focused strings | `ev_acb83a455934cce13c6213119cb29962fb1e9ca7f5399eb66d4a8ad4aae5d4e0` |
| AMD driver mesh/ICB process inventory | `ev_b0196f486160a67fa7fca190cebf9a33a01b1ccfc0beb1d974e4ecc01d4b4342` |
| `drawMeshShaderEmulationCommon` function dossier | `ev_9d8577aef6be4dfbc85b865237b4f77205e998b41eaca3572b518c68f6afbba8` |
| Metal framework Ghidra inventory | `ev_afb53fa7ea6ee6b090b81624a7a2343346f6c533292edc374dc685c9111ae3d5` |
| AMD GFX10 `supportsMeshShaders` | `ev_c33c9d406418a93491a438ed665e240713bcc2b4a88381766e330ba9e2618d29` |
| AMD drawMeshThreadgroups path | `ev_89c0f9c5f8350ac0962d0d93466ef4498ef2dc6139585878ec039a028cb6ff8f` |
| AMD MeshRenderPipelineDescriptor fields | `ev_67486667de402f4716f35fbff45125116e0d8ffde813a266f5253551ab20304f` |
| AMD 0-RTV validation | `ev_549d116ecb85edfe891a67a9e1f69b0fcb5020bc41f76ff492b12782bf07a518` |
| AMD `supportsRenderPassWithoutRenderTarget` stub | `ev_7ef8f89d4b91770a8cd663b3b5d0c4fc46f29965f74b650a0fd999851f00cfa2` |
| AMD D16 fragment-key branch | `ev_d358b67f2a2a64853b806ceb384b00a7825d425a3dddee31daafbb46e05e1784` |
| Metal mesh archive entry | `ev_2cbe2445665e1e25d77b78fec9f83943200b74865e1dc3e0318d56189c0d5549` |
| D3DMetal archive-miss retry | `ev_8760d0ecf9382f2c96ecbe51d073ce97fdd3674eabcd92dcc926d4d4924895de` |
| D3DMetal residency registration | `ev_fbda2ca0754157e58d9e1355acdb01c9bf6c85c4f2e32da1ef0e7e9bdd94c0a5` |
| D3DMetal MakeResident | `ev_b0d9cfbb2d7e42bc43825cc7267b28789b957a353fda7d6c99ac905a2e161617` |
| D3DMetal EnqueueMakeResident | `ev_f86422904644ce913911da99d94514778ad2857e1b92b5c6dca58cc41356250f` |
| D3DMetal feature-level request/store/read | `ev_c027bb2f15170faf62f85e068036146000d983a934dfafd3d40e58bd16eb95db`, `ev_5cafcba858034f9a509619750f7f3a1b0081314c1a04e8786a25559e3bf191d6`, `ev_be891d8e8259bb958c51e0370fc2e1647c6457d54e30c5ac9b34b82d0136543a` |
| D3DMetal indirect setup | `ev_7fa776b04b8acc2c9b13e2b02994c14e73c24923d5cb9e5d6bbd55056bad8eab` |
| D3DMetal non-RT texture usage | `ev_cd1155b9eb3facc29d1978834d766ce5918e20065090c414b54fb83296711cff` |

Limitations:

- Ghidra inventory completeness is provider-defined, not proof of every
  function or packed string.
- Objective-C selectors and assertion strings establish implementation
  possibilities, not the path taken by a particular shader or application.
- Pseudocode is decompiler output, not original source.

## 4. Engine Audit

Engine paths in this section are relative to `engine/mullion/` unless
prefixed with `Port86/`.

### 4.1 Confirmed static risks

| ID | Severity | Exact anchor | Observed mechanism | Impact boundary | Version action |
| --- | --- | --- | --- | --- | --- |
| `E-01` | P1 | `src/airconv/dxbc_converter_gs.cpp:873-884`, `:938-945`; `src/airconv/nt/air_builder.cpp:1981-1995` | TriangleStrip and LineStrip prewrite a future primitive slot. At the top 8-bit mesh-index boundary, `vertex + 1/2` can become `256/257`; `CreateZExtOrTrunc(..., i8)` then wraps to `0/1`. | Writes to a primitive slot not included in the final primitive count likely hide visible corruption, but the AIR is still invalid and may be rejected or mishandled by validation/driver code. No live consequence was tested. | Yes, as part of a batch; proposed `135 -> 136` |
| `E-02` | P1 | `src/airconv/dxbc_converter.cpp:620-622`; `src/airconv/dxil_converter.cpp:4327-4338`; `src/airconv/nt/air_builder.cpp:1797-1810`; `src/d3d12/d3d12_device.cpp:1088-1092` | Pixel conversion upgrades to `SM50_SHADER_METAL_400` whenever barycentrics or per-vertex input values are present. DXIL can emit `air.get_vertex_value` even when the caller requested AIR 2.6 / Metal 3.1. The device reports `BarycentricsSupported = FALSE` unless Metal 4 is present. | An application that ignores the capability query can drive a Metal4-only path on this Metal 3.1 host. Expected failure is PSO creation/compiler rejection, not a silent correct result. | Recommended batch action |
| `E-03` | P2 | `src/d3d12/d3d12_pipeline_graphics.cpp:213-224`; `libs/DXBCParser/DXBCUtils.cpp:63-90`; `src/mullion/mullion_varying_layout.cpp:205-220` | `VertexShaderHasPosition` treats signature-parser failure as “position exists”; it has no `known / absent / unknown` result. | Normal DXC non-library containers carry `OSG1`, so reachability is limited. Stripped/minimal SHEX or malformed signature containers can be misclassified. | Runtime-only fix may avoid an airconv bump; shared parser changes require one |

`E-01` is not merely an over-declared output count. Both strip paths call
`air.set_index_mesh` during an `Emit`; the last two vertices can produce a
logical vertex index one or two above the declared mesh vertex range. The
current final primitive count excludes unfinished primitives, which lowers
visible impact but does not make the emitted index legal.

### 4.2 Runtime and capability inconsistencies

| ID | Severity | Exact anchor | Finding | Classification |
| --- | --- | --- | --- | --- |
| `E-04` | P1 | `src/d3d11/d3d11_video_context.hpp:8-11`; `src/d3d11/d3d11_context_imm.cpp:140-151` | The immediate context exposes `ID3D11VideoContext`, but its decode and video-processor methods are stubs returning `E_NOTIMPL` or doing nothing. No `ID3D11VideoDevice` implementation exists. The conformance record already observes `Failed to get ID3D11VideoDevice`. | Contract/coverage inconsistency |
| `E-05` | P1 | `src/mullion/mullion_format.cpp:1158-1200` | `AYUV`, `Y410`, `Y416`, `YUY2`, `Y210`, `Y216`, `P010`, `P016`, `NV11`, `P208`, `V208`, and `V408` fail; only `NV12` is represented. | Media/video capability gap |
| `E-06` | P1 | `src/d3d12/d3d12_device.hpp:725`; `src/d3d12/d3d12_device.cpp:1155-1163` | The D3D12 device class reaches `ID3D12Device15` but has no `ID3D12VideoDevice`; `MeshShaderTier` is reported as tier 1 unconditionally. | Interface boundary and hardware-claim risk |
| `E-07` | P1 | `tools/gptk-x86/gptk-x86:2916-2921`; `tools/gptk-x86/gptk-x86:4516-4551`; `Port86/Sources/Port86/LibrarySheets.swift:1493-1507` | Executable discovery checks only the `MZ` prefix, and Port86 hard validation does not check PE machine, imported graphics API, WebView2, Media Foundation, or backend architecture support. | Port86 preflight gap |
| `E-08` | P1 | `tools/gptk-x86/gptk-x86:585-608`; `Port86/scripts/build-app.sh:158-165` | D3DMetal-x86 is x64-only; DXVK/DXMT are D3D10/11 layers; the standalone DXVK layer has no D3D9. The UI nevertheless presents all backends without a single capability matrix. | Backend selection gap |
| `E-09` | P2 | `Port86/Sources/Port86/EnginesAndPrefixesView.swift:67-84`; `Port86/Sources/Port86/BackendService.swift:380-409` | WebView2 and FAudio are offered manually, but the daily-app preset is only `vcrun2022`, `riched20`, `gdiplus`, and `corefonts`; log heuristics do not recognize WebView2Loader, Media Foundation, GStreamer, or missing media plugins. | Dependency-health gap |

`MeshShaderTier = 1` should not be changed solely because one known GS/mesh
shape hangs. It is a capability statement backed by kernel support and many
passing mesh probes. Any gate needs a narrowly reproducible native/runtime
probe and a D3D contract-level fallback, not a game-title rule.

### 4.3 Checked and excluded

The engine audit did not reproduce the following suspected defects:

- 64-bit globally coherent buffer access is split at 32-bit units before the
  ordinary load/store fallback.
- MetalFX operations on non-Apple7 use shared-event barriers around the work
  and pass a nil scaler fence.
- D3D11 staging depth is a CPU buffer, not a managed/shared Metal depth
  texture; default depth and MSAA paths resolve to private storage.

These exclusions are static source conclusions. They do not replace live
validation when a future code change touches those paths.

## 5. REA White-Box Findings

### 5.1 Apple D3DMetal / IR converter

Observed in `D3DMetal` and `libmetalirconverter`:

- `D3DMetal` imports
  `libmetalirconverter.dylib::IRCompilerEnableGeometryAndTessellationEmulation`,
  `IRCompilerSetHasGeometryShader`, and `IRCompilerSetStreamOutEnabled`.
- `libmetalirconverter` exports
  `IRCompilerEnableGeometryAndTessellationEmulation` at `0x9f4060`.
- It exports `IRCompilerSetHasGeometryShader` at `0x9f40a0`,
  `IRCompilerSetStreamOutEnabled` at `0x9f40d0`,
  `IRCreateStreamOutFunction` at `0x9f36c0`,
  `DXIL2AIR::isPassthroughGS` at `0xb0a2c0`, and
  `createStreamOutFunction` at `0xb07320`.
- Its export surface also includes compiler setup for global root signatures,
  compatibility flags, entry-point names, depth feedback, dual-source
  blending, framebuffer fetch, and debug RT arguments.
- `D3DMetal` contains separate `patchExecuteIndirectRender` /
  `patchExecuteIndirectCompute`, `executeIndirectStep1*`,
  `executeIndirectStep2*`, and `convertDrawPrimitivesToDrawMeshes` strings.
- It exposes diagnostics such as `D3DM_IGNORE_D3D11_RENDER_BARRIERS` and
  counters for skipped/global barriers.
- Mesh pipeline archive creation has a distinct
  `addMeshRenderPipelineFunctionsWithDescriptor:options:error:` path in
  `Metal` at `0x7ff80f524840`, internally gated by an archive option bit.
- D3DMetal's mesh PSO wrapper at `0x13be0a` checks an archive-miss error
  containing `"Failed to find"`, clears `MTLPipelineOptionFailOnBinaryArchiveMiss`
  (`1 << 2`), and retries.
- `D3D12Device::MakeResident` at `0x3107e` tracks allocation references;
  `EnqueueMakeResident` at `0x33092` signals a fence and returns success;
  `SetResidencyPriority` at `0x32b56` returns `0`.
- `D3DMDevice::AttachResidencySet` at `0x21bac` registers a queue residency
  set only when `ResidencySetsEnabled` is true.
- `EncodeExecuteIndirectSetup` at `0x124dfb` splits render and compute setup,
  obtains a transient ICB, and inserts scope barriers or internal queue
  barriers at stage transitions.
- Non-RT texture creation starts with `ShaderRead | PixelFormatView` usage
  (`0x11`) and only adds RenderTarget (`0x4`) or ShaderWrite (`0x2`) when the
  D3D resource state requires it.

Interpretation:

Apple separates translation concerns. Geometry/tessellation emulation is a
compiler transformation selected at IR-converter level, while indirect work
has distinct render/compute patch and setup steps. This supports a generic
compiler/API design rather than game-specific draw handling. The strings and
exports do not prove which path a particular application takes.

The residency calls are not evidence that D3D12 residency alone imposes
per-encoder Metal visibility. A logical D3D registration and an encoder-level
`useResources:` / `useHeaps:` declaration remain separate operations.

Feature-level storage is also only a declaration. `D3D11CreateDevice` without
an explicit level list uses `D3D_FEATURE_LEVEL_11_0` (`0xb000`); with a list it
stores the numerically greatest requested value. `GetFeatureLevel` returns
that stored value. This does not prove optional D3D11.1 capabilities.

### 5.2 AMD Metal driver

The extracted `AMDRadeonX6000MTLDriver` is a `7.4 MB` x86_64h image with
Ghidra inventory:

- `12,973` procedures
- `32,000` defined strings
- image base `0x7ffb110d4000`

The extracted `Metal` framework image contains `14,739` procedures and
`47,603` defined strings. It supplies the descriptor-validation and
feature-query evidence below.

Observed symbols, selectors, and strings include:

- `GFXAAMD_MtlDevice supportsMeshShaders` at `0x7ffb110f70a1` and
  `GFX10_MtlDevice supportsMeshShaders` at `0x7ffb111ea5ea` both return `1`.
- `supportsMeshShadersInICB`
- `requiresMeshShaderEmulation`, `setUsesMeshShaderEmulation`
- `emulationMeshShaderPSO`, `emulationMeshPrefixSum{1,2,3}PSO`,
  `emulationMeshShaderIntermediateBufferSlot`
- `drawMeshThreadgroups`, direct and indirect forms
- `PrepareICBsForNextEncoder`
- `newResidencySetWithDescriptor:error:`,
  `addResidencySet:`, `useResidencySet:`
- `memoryBarrierWithResources:count:`,
  `memoryBarrierWithScope:afterStages:beforeStages:`
- explicit ICB errors:
  - `Indexing a compute ICB for a render command.`
  - `Indexing a render ICB for a compute command.`
  - `Index out of range for a compute command.`

`drawMeshShaderEmulationCommon` at `0x7ffb1123292a` has:

- 895 assembly operations
- 69 basic blocks
- 15 resolved callees
- 21 unresolved calls
- 25,553 UTF-16 code units of pseudocode

The summary and first pseudocode page show an intermediate mesh buffer,
emulation-pipeline lookups, and multiple internal compute dispatches. This is
an observed implementation shape, not proof that the same emulation sequence
is selected for every mesh pipeline.

The presence of both native mesh support and emulation selectors is important:
`supportsMeshShaders == true` does not imply every attachment/ICB/indirect
combination follows the direct hardware path.

`-[GFX10_MtlRenderCmdEncoder drawMeshThreadgroups:]` at `0x7ffb11232792`
conditionally binds extra internal compute PSOs before entering
`drawMeshShaderEmulationCommon` at `0x7ffb1123292a`. The latter uses an
intermediate mesh buffer, resource binding, several internal compute
dispatches, and PM4 command writes. This is a static path observation; the
condition selecting it for a specific caller is `UNKNOWN`.

The private `MTLMeshRenderPipelineDescriptor` layout includes:

```text
objectFunction
meshFunction
fragmentFunction
depthAttachmentPixelFormat
stencilAttachmentPixelFormat
rasterizationEnabled
depthStencilWriteDisabled
fragmentUsesDiscard
```

`validateWithDevice:error:` at `0x7ff80f4a2913` validates the three function
stages and calls `validateMeshRenderPipelinePostMeshShader`. A separate
`createMeshStageAndLinkPipelineWithFragment:fragmentVariant:...` selector
confirms that fragment linkage participates in the mesh pipeline. It does not
prove that every `discard + user(reg)` combination links correctly.

For 0-RTV:

- `validateRenderRasterAndLater` at `0x7ff80f63bc78` iterates up to eight color
  attachments.
- It checks a device feature gate before allowing a render pass with no color
  attachment.
- `MTLDeviceFeatureQueries supportsRenderPassWithoutRenderTarget` at
  `0x7ff80f667d6e` is a static stub returning `0`.
- `familySupports...` at `0x7ff80f668584` reads a cached feature boolean.
- The GFX10 selector implementation was not found in the extracted image, so
  the actual GFX10 result remains `UNKNOWN`.

For `D16_UNORM`:

- `MTLPixelFormatDepth16Unorm` is `250`.
- `-[GFX10_MtlDevice getFragmentFunctionId:...]` at `0x7ffb111ed5c7` checks
  `depthStencilWriteDisabled`, then tests only whether a depth/stencil format
  exists.
- The fragment-key branch assigns category `1` for a depth/stencil format and
  `4` when alpha-to-coverage is active.
- No D16-specific split was observed in this fragment-key stage. Whether later
  PSO encoding differentiates D16 from D32 remains `UNKNOWN`.

Compute barriers have distinct layers:

- `-[GFX10_MtlComputeCmdEncoder executeBarrier]` at `0x7ffb111d7677` is a tiny
  no-op-like function in the decompiler view.
- `memoryBarrierWithScope:` at `0x7ffb111d767d` emits PM4 cache-control
  packets according to the scope bits.
- `memoryBarrierWithResources:count:` has a separate implementation.
- The driver contains queue tokenisation and internal shaders with
  `air.wg.barrier`, `air.simdgroup.barrier`, and SIMD reductions.

The static evidence does not show AMD rejecting `air.simdgroup.barrier`.
Uniformity correctness remains a compiler requirement first; runtime sorting
and queue concurrency remain `UNKNOWN`.

### 5.3 Coverage limits

- `libmetalirconverter` Ghidra auto-analysis first exceeded a 330-second
  import budget. A second pass reported analysis after 629 seconds, but the CLI
  session was interrupted before a checkpoint was published. Export and call
  names are observed; internal algorithms are `PARTIAL/UNKNOWN`.
- Strict `dyld_info` validation of the extracted driver reports
  `__DATA_CONST segment missing SG_READ_ONLY flag`. Ghidra still imports the
  image, but this is a real extraction/fixup boundary.
- Objective-C dispatch metadata inspection covered 59 entries and decoded none
  because chained-pointer/fixup state is incomplete in the cache copy.
- The cache map SHA-256 is
  `8140db6975dfec924651f2167c6b9fd5a390efa7d132a90e3161aa981e4cf786`.
- No runtime test establishes which mesh, discard, 0-RTV, D16, ICB, or barrier
  path is selected on RX 6750 GRE.

### 5.4 Transferable design conclusions

1. Put GS/tessellation lowering at an IR/compiler boundary with explicit
   capability inputs; do not scatter fallback decisions through draw code.
2. Treat mesh emission as a resource-production stage with a bounded
   intermediate representation. Validate vertex indices, primitive counts,
   payload size, and ICB command kind before submission.
3. Keep MTLFence/event ordering explicit around split emulation dispatches;
   residency alone is not synchronization.
4. Separate direct mesh capability from emulation capability. Runtime queries
   should describe the path actually selected.
5. Use independent native probes for driver behavior. Objective-C selectors
   and strings are leads, not acceptance evidence.

## 6. Port86 and Real-World Compatibility Gaps

### 6.1 Highest-impact gaps

1. **No PE/API/backend preflight**
   - Current folder scan checks `MZ`, not machine, subsystem, imports, or
     required feature level.
   - A 32-bit D3D11 app, x64 D3D12 app, Electron host, and MF-heavy media app
     look the same to selection logic.
   - Low-cost fix: parse PE machine and imports for `d3d9`, `d3d10`,
     `d3d11`, `d3d12`, `dxgi`, `WebView2Loader`, and `mfplat`; feed a
     generic capability matrix before launch.

2. **Video decode and video processing are absent**
   - `ID3D11VideoContext` is exposed but nonfunctional; there is no
     `ID3D11VideoDevice`.
   - D3D12 has no `ID3D12VideoDevice`.
   - Only `NV12` has storage representation; common 10-bit, 4:2:2, 4:4:4,
     and packed YUV formats fail.
   - Short term, report this honestly and use Wine GStreamer/Media Foundation
     software decode. Do not label a software fallback as D3DMetal video.

3. **No first-class 32-bit/D3D9 matrix**
   - The embedded D3DMetal runtime is x64-only.
   - Standalone DXVK/DXMT packages are D3D10/11 layers and do not provide a
     common D3D9 path.
   - D3D9 and many old 32-bit applications therefore depend on WineD3D while
     the UI can still imply a modern translation path.

4. **Electron/WebView2 dependencies are not health-checked**
   - WebView2 is a manual winetricks entry, not part of the daily preset.
   - The launcher diagnoses VC++/D3D compiler/GDI+ failures but not
     WebView2Loader, Prefix `EBWebView/`, `mfplat.dll`, `winegstreamer.dll`,
     or GStreamer plugin roots.

5. **Mesh/GS support is reported more broadly than the verified safe surface**
   - The engine reports mesh tier 1.
   - The driver has both direct and emulation paths.
   - Known RX 6750 GRE GS/mesh timeout and XPC boundaries remain documented.
   - The correct response is a capability/path probe and fallback, not a
     global “mesh unsupported” fiction.

### 6.2 Font, locale, media, and audio

- The current font asset is accurately described as a Chinese/Japanese
  TrueType font (LXGW Neo XiHei Plus). Simplified Chinese, Traditional Chinese,
  Japanese, and ASCII were visually verified. Korean still needs a custom font
  or `winetricks cjkfonts`.
- Port86's locale option currently changes process environment variables.
  It does not establish Windows ANSI/OEM code pages or user LCID behavior.
  Shift-JIS/GBK use remains pending live validation.
- The Gcenx Wine 11.21 runtime contains software media components, XAudio2,
  and CoreAudio. The gap is detection and honest capability reporting, not a
  claim that every media component is absent.

## 7. Next-Phase Test Matrix

This matrix is a plan. Nothing in the GPU sections was run in this offline
round.

### 7.1 Safe preflight

Run every case only after a natural user-approved reboot:

1. Confirm `recoveryCount=0`.
2. Confirm no Wine, `wineserver`, Port86, GravityMark, or prior test process.
3. Confirm `GPU Activity` has settled below the configured gate and orphaned
   VRAM is below `3 GiB`.
4. Verify the exact runtime and backend module hashes before launch.
5. Use a fresh process and strict subprocess deadline per case.
6. Persist baseline, every sample, exit, settle, and submission PID/process.
7. Stop all GPU work on recovery growth, case-attributed hot timeout,
   command-buffer error, or orphaned-VRAM growth over `64 MiB`.

For normal applications, the in-run circuit breaker must be based on progress
and error state, not a blanket 95% Activity kill: a healthy game can legitimately
saturate the GPU.

### 7.2 Existing safety probes

| Stage | Case | Parameters | Acceptance |
| --- | --- | --- | --- |
| R1 | `d3d12_divergent_shared_barrier` uniform | `Dispatch(1,1,1)`, `128x1x1`, one readback, finite deadline | `rc=0`, expected `0x12345678`, no recovery change |
| R1 | `d3d12_divergent_shared_barrier` divergent | same, only divergence differs | `rc=0`, expected `0xb791f3dd`, no case-attributed persistent hang |
| R2 | `ps_aab9f0b8` | PSO and draw at `1x1`, `16x16`, `64x64` | `PSO_PASS`/`PASS`, command completed, nonzero target |
| R2 | `ps_6b0cbf0b` | same | same |
| R2 | `ps_31e3d747` | same, two color targets | same; all-zero is classified by the probe's declared profile |
| Safe L2 | `d3d12_groupsync` | DXIL | `rc=0`, `0 wrong results` |
| Safe L2 | `d3d12_void_vs_uav` | DXIL and DXBC | `rc=0`, `0 wrong results` |
| Safe L2 | `d3d12_indirect` | DXIL and DXBC | `rc=0`, `0 mismatching slots` |
| Safe L2 | `d3d12_pipeline_statistics` | DXIL and DXBC | `rc=0`, exact counters |

The current safe-L2 default list duplicates the two R1 divergent cases. Before
the next GPU run, either remove them from the default safe-L2 list or require
an explicit opt-in. The capture should show both categories only once.

No `GravityMark`, blacklisted L2, `d3d12_gs_cubemap_timeout`, or other known
hang-reproduction case belongs in this matrix.

### 7.3 Daily applications

| Carrier | Scenario | Why it is representative | Acceptance |
| --- | --- | --- | --- |
| VSCodium x64 | Offline local HTML/text workspace, no extensions, one window, finite close | Electron/Chromium process model, compositor, shared textures, font rendering, GPU-process fallback | Window appears, UI snapshot is nonblank and text-valid, process closes `0`, no driver reset. Record whether GPU acceleration was used or software fallback occurred. |
| mpv x64 | Generated color bars plus short tone, `--vo=gpu-next`, `--hwdec=no`, then `--hwdec=d3d11va` as a separate case | D3D11 video path, YUV, scaling, audio clock, subtitle/UI text | Software-decode case produces moving/nonblack frames and audio progress; hardware-decode refusal must be explicit and must not wedge the GPU. |

MPV using its internal FFmpeg decoder is not evidence that Wine Media
Foundation is complete. A separate minimal WebView2 host using local HTML is a
useful later probe, not a substitute for a real daily app.

### 7.4 Conventional engine carriers

| Carrier | API order | Fixed workload | Acceptance |
| --- | --- | --- | --- |
| Unreal Engine 4/5 stock FirstPerson/ThirdPerson packaged project | DX11, then DX12 | User-owned build from stock template, fixed camera, no online services, finite 30-60 s | Three consecutive runs without recovery/device-loss; screenshot/readback differs from clear color; no known blacklisted GS/mesh shape |
| Unity LTS HDRP stock template | DX11, then DX12 | User-built local scene, fixed camera, no Asset Store content, finite 30-60 s | Same stability and visual nonblank checks; record selected graphics API and feature level |
| AMD FSR2 sample (`AbandonedWarehouse`) or MiniEngine Sponza | DX12 | Existing local deterministic sample, bounded frames | No D3D12 errors, `recoveryCount=0`, stable frame/readback evidence; compare only after correctness passes |

RE Engine can be added only as a conditional fourth carrier when the user has
a legally installed benchmark build and the first three carriers pass. It
should run windowed at a low resolution with a finite built-in benchmark, never
as an exploratory stress test.

### 7.5 Pass levels

Use separate labels rather than one ambiguous “works” result:

| Level | Meaning |
| --- | --- |
| `L0_LAUNCH` | Process stayed alive to the deadline or exited normally |
| `L1_GRAPHICS` | Correct backend/runtime modules loaded and no unsupported-API cascade |
| `L2_RENDER` | Nonblank deterministic output or expected numeric readback |
| `L3_STABLE` | No reset, command-buffer timeout, orphaned-VRAM growth, or residual process |
| `L4_PERF` | Performance comparison is valid after L2 and L3 pass |

A process that falls back to software rendering can pass `L0`/`L1` only when
the fallback is explicitly recorded. It must not be reported as hardware
acceleration.

## 8. Proposed High-ROI Patch Batch

No patch in this section was applied in this round.

### 8.1 One airconv batch

1. Fix TriangleStrip and LineStrip mesh-index writes so no index above the
   declared mesh vertex range is emitted, including `RestartStrip` and
   multi-segment strips.
2. Reject Metal4-only barycentric and per-vertex-input conversion when the
   selected airconv target is Metal 3.1, or stop at the D3D12 PSO boundary with
   a structured invalid-argument result.
3. Add an offline `airconv` assertion test for a `maxvertexcount(256)` strip
   output and Metal 3.1 barycentric rejection.
4. Bump `AIRCONV_VERSION` once, from `135` to `136`, and synchronize
   `tools/gptk-x86/gptk-x86`.

### 8.2 Runtime and tooling batch

1. Make video capability exposure consistent: no nonfunctional
   `ID3D11VideoContext` surface without a corresponding supported video
   device; report `video_decode=false` honestly in diagnostics.
2. Add CPU tests for video-format plane/capability queries, including `NV12`,
   `P010`, `YUY2`, and unsupported formats.
3. Add a PE profile parser and backend capability matrix to `gptk-x86` and
   Port86. Use it to disable impossible combinations before launch.
4. Add `WebView2Loader`, `mfplat`, `winegstreamer`, and GStreamer plugin
   checks to doctor/dependency diagnostics.
5. Generalize crash-safe `CaseEvidence` use across application runners and
   remove duplicated R1 cases from the default safe-L2 list.

### 8.3 Probe-gated, not immediate

Mesh tier, direct-vs-emulated mesh selection, and any hardware-specific
fallback require an independent native/runtime probe. Do not change the global
capability report based only on one known hang shape or one application.

## 9. Verification and Hygiene

This offline round produced no GPU result. Therefore live `GPU Activity`,
`orphanedReusableVidMemoryBytes`, and `recoveryCount` are **not tested**, not
reported as zero. `doctor --json` was not run because it invokes Metal.

CPU-side verification for this document:

| Check | Exit | Elapsed | Result |
| --- | ---: | ---: | --- |
| `py_compile` for shared health evidence and three runners | `0` | `0.18 s` | syntax clean |
| R1 runner `--self-test` | `0` | `0.23 s` | parser, PID attribution, crash-safe evidence pass |
| Safe-L2 runner `--self-test` | `0` | `0.25 s` | shared checks and safe case list pass |
| R2 runner `--self-test` | `0` | `0.29 s` | attributed gates, evidence, ordering, API guards pass |
| REA Ghidra provider doctor | `0` | `4.69 s` | provider scope healthy; unrelated client registrations keep overall environment flag false |
| `/Applications/Port86.app` deep strict signature | `0` | `0.47 s` | `valid on disk`; satisfies its Designated Requirement |
| Installed CLI/runtime identity readback | `0` | `<0.1 s` | `AIRCONV_VERSION=135`; `winemetal.so` `ad3312f4...0461a`; `d3d12.dll` `1f3eb728...afdd1` |
| `git diff --check` | `0` | `<0.1 s` | no whitespace errors |

Ghidra checkpoints were created for D3DMetal and the extracted AMD driver.
Source anchors were re-read after subagent review. Engine and Port86 `src/`
trees remain unchanged. No reusable evidence bundle was written into the
repository except this audit document and the progress-log checkpoint.

`RESIDUAL_PROCESSES` must be rechecked immediately before the documentation
commit. `/Applications/Port86.app` signature verification is static and can be
reported separately; it does not establish a live GPU state.

## 10. Recommendations

1. Approve one CPU-first patch batch for the GS strip index boundary, Metal
   3.1 barycentric rejection, video capability honesty, PE preflight, and
   health-check coverage.
2. Do not run any live GPU material until the next natural reboot and a clean
   preflight. Then run R1 once, R2 once, and only the nonduplicated safe L2
   list.
3. Start real-world validation with VSCodium and mpv, followed by stock
   Unreal/Unity templates and an existing DX12 sample. Leave RE Engine as a
   conditional canary after the first carriers pass.
4. Keep Apple/AMD white-box findings as design evidence only. Do not copy
   proprietary code and do not encode application identities or shader hashes
   into translation semantics.
