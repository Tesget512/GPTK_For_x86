# P0 Offline Shader Forensics

Date: 2026-12-02

Status: partial. The GPU baseline and offline shader extraction passed. The CJK dialog
check exposed a Hangul coverage gap, and a minimal compiler-side reproducer was identified
but not yet executed on the GPU.

## Constraints

- No GravityMark DX11 or DX12 workload was run during this investigation.
- `/Applications/CrossOver.app`, formal Steam bottles, and `DailyApps` were not modified.
- The disposable prefix was `/tmp/p86_cjk_gui`.
- The shader database and WAL were copied before querying. The source cache was not modified.

## Baseline

- macOS boot: `2026-12-02 18:14:34 CST`
- AMD recovery count after reboot: `0`
- `/Applications/Port86.app`: valid on disk and satisfies its Designated Requirement
- `gptk-x86 doctor --json`: exit `0` in 2.23 s
- GPU: AMD Radeon RX 6750 GRE, Metal 3, Mac2, non-UMA, no Apple family, no Metal 4
- Runtime: D3DMetal-x86 AIRCONV v134

Repository state before the branch:

| Repository | HEAD | State |
| --- | --- | --- |
| `GPTK_For_x86` | `a1d918e` | clean |
| `Port86` | `fb6a657` | clean |
| `engine/mullion` | `c7b2f1a` | clean after removal of generated `tests/__pycache__` |

## CJK Dialog Check

The probe is [cjk_messagebox.cpp](../tools/probes/cjk_messagebox.cpp). It:

1. Resolves `MS Shell Dlg` and `MS Shell Dlg 2` through a Win32 font DC.
2. Displays one Unicode `MessageBoxW`.
3. Captures its own dialog with Win32 `PrintWindow`, with `BitBlt` as fallback.
4. Saves the bitmap and closes the dialog within a finite interval.

Evidence:

- [default rendering](../build/suites/port86-cjk/cjk-messagebox-default.png)
- [AppleGothic FontLink experiment](../build/suites/port86-cjk/cjk-messagebox-apple-gothic.png)

Observed result:

- Simplified Chinese, Traditional Chinese, Japanese, and ASCII rendered without tofu boxes.
- Korean Hangul rendered as `□□` boxes.
- Both `MS Shell Dlg` and `MS Shell Dlg 2` registry substitutions resolved to
  `LXGW Neo XiHei Plus`.
- Adding a copied `AppleGothic.ttf` and a second FontLink entry did not fix the
  MessageBox fallback.

Conclusion: the current default is a Chinese/Japanese-capable UI-font package, not a
complete Chinese/Japanese/Korean font fallback package. The Korean result is recorded as
a real gap, not treated as a pass.

## Shader Cache Evidence

Source snapshot:

- Database:
  `/private/var/folders/rp/9d4v12wd5yn3c4_rxlbl8bcm0000gn/C/mullion/GravityMark.exe/shaders_310.v134.db`
- Database SHA-256:
  `d59b21c8b308c3190f8cb51bf47db1373d7c9cd7c407b70fe31c193b390b231a`
- WAL SHA-256:
  `0f42990a3053b5b8df20484ae14d4887e0383f559bcbcf76ff06b9944278c77c`
- REA evidence:
  - `ev_fc8ee77a6546c57c8de4598fadc2432f658ebf39091d0576789b4ac697fc4288`
    for the archived Dec 1 database
  - `ev_43a6f35ed766f03f2e0fe9867f6e360e707373ba5723b092b0cd0ce82677e58a`
    for `cache_134(key BLOB PRIMARY KEY, value BLOB NOT NULL)`
  - `ev_888e9788d810d2d02cb378c42f08a003c8512efaa57264b30f080fed1fa696ab`
    for the live database plus WAL snapshot

The live snapshot has 1,056 rows. Exact targets:

| Target | Row | Cache value |
| --- | ---: | --- |
| `ps_mainaab9f0b8` | 695 | 4,453 B |
| `ps_main6b0cbf0b` | 701 | 3,733 B |
| `ps_main31e3d747` | 691 | 76,565 B |
| `cs_1ddb020e_efbdaf8edf9ec78d3d5f5c919768ff68ee05a1bc` | 997 | 13,370 B |

The exact copies, extracted metallibs, LLVM IR, crash reports, and SHA-256 manifest are
under `build/suites/gravitymark/forensics/`.

## Shader Findings

`airconv -S` successfully decoded all four cached metallibs.

| Target | LLVM IR lines | Observed structure |
| --- | ---: | --- |
| `ps_aab9f0b8` | 111 | One cube sample, log2/exp2 tone-map work, no loops or atomics |
| `ps_6b0cbf0b` | 55 | Pass-through float3 to RGBA |
| `ps_31e3d747` | 12,269 | 44 loops, 48 depth samples, 32 compare-depth samples, 16 cube samples, 8 2D-array samples, 10 interpolated inputs, two render targets |
| `cs_1ddb020e_efbdaf8edf9ec78d3d5...` | 1,456 | Max workgroup size 128, five UAV bindings, global atomics, atomic fences, workgroup barriers, and a divergent SIMD-group barrier |

The 17:43:36 GPU report identifies all three pixel shaders in the same Wine
`FirstPendingCB` group. The report also shows pending work from other applications, so it
does not by itself prove that GravityMark was the sole contributor to the background GPU
state. The three target names and hashes are nevertheless explicit.

The 17:14:05 report is more focused:

- Restart channel: `6 ComputeUQ3`
- PID/process: `42805 wine`
- Runtime shader hash: `1d9788b2a3358fb5da4d7cf87ded0e0`
- Function: `cs_1ddb020e_efbdaf8edf9ec78d3d5`
- Exact cache target: row 997

## Compiler Root-Cause Candidate

`SimdgroupImplicitMemBarrierPass` inserts `air.simdgroup.barrier` after a threadgroup store
when a later load is observed by MemorySSA. The implementation itself records that
uniformity is not handled:

- `engine/mullion/src/airconv/transforms/simdgroup_implicit_membarrier.cpp`

In the target compute shader, the inserted barrier occurs inside a block reached only by
the outer `thread_id.x == 0` branch, after stores to threadgroup memory and before related
loads. This is not uniform across a SIMD group.

Minimal HLSL control is [divergent_shared_barrier.hlsl](../tools/probes/divergent_shared_barrier.hlsl).
The variants compile with DXC 1.9.2609.5 and airconv AIRCONV v134:

| Variant | AIR placement |
| --- | --- |
| `DIVERGENT=0` | `air.simdgroup.barrier` in the uniform entry block |
| `DIVERGENT=1` | `air.simdgroup.barrier` in the block reached only when `thread_id.x == 0` |

The divergent AIR is:

```text
%7 = icmp eq i32 %thread_x, 0
br i1 %7, label %8, label %34

8:
  store i32 ..., i32 addrspace(3)* @shared_values[0]
  call void @air.simdgroup.barrier(i32 2, i32 1)
  load i32, i32 addrspace(3)* @shared_values[index]
```

This proves a compiler output defect for legal HLSL. It does not yet prove that the same
barrier is the cause of the observed AMD reset. That remains a hypothesis until the
minimal dispatch is run under a bounded GPU probe.

## Minimal L2 Reproducer Design

### R0: Compile-Only Regression

Input: `tools/probes/divergent_shared_barrier.hlsl`

Steps:

1. Compile with DXC to `cs_6_0` for `DIVERGENT=0` and `DIVERGENT=1`.
2. Convert both DXIL inputs with `airconv -S --metal-version=310`.
3. Assert that the uniform variant has the SIMD barrier in `entry`.
4. Assert that the divergent variant has the SIMD barrier in a block dominated by
   `thread_id.x == 0`.

This stage is complete and requires no GPU dispatch.

### R1: D3D12 Compute Runtime

Proposed name: `d3d12_divergent_shared_barrier`

- One SRV, one UAV, one groupshared 2-DWORD array.
- `[numthreads(128,1,1)]`, `Dispatch(1,1,1)`.
- Variant 0 writes threadgroup memory uniformly.
- Variant 1 writes from `thread_id.x == 0` and reads a potentially aliased element before
  the explicit group barrier.
- Submit one command buffer, wait with a strict finite deadline, read back one DWORD, and
  poll `recoveryCount` before and after.
- Expected result under the hypothesis: variant 0 passes, variant 1 times out or wedges
  the compute channel.
- This test must remain isolated from GravityMark and from all blacklisted stress tests.

### R2: Pixel-Shader Triage

The original DXBC containers are not present in the cache; only compiled metallibs are.
Before attempting a D3D12 reconstruction from HLSL, load the exact metallibs in a native
Metal probe and run:

1. `ps_aab9f0b8` alone.
2. `ps_6b0cbf0b` alone.
3. `ps_31e3d747` alone.
4. All three in one render pass.

Start at a 1x1 target, then 16x16, then 64x64. This distinguishes pipeline/driver failure
from workload exhaustion. A D3D12 L2 reproduction should only be added if the native probe
shows a specific failing shader and a bounded result.

## Stop-Loss State

- GravityMark live DX11/DX12 remains banned.
- The compiler defect is suitable for a generic source fix, but no fix is included in this
  checkpoint.
- The Korean glyph gap needs a deliberate font-policy decision: either narrow the claim to
  Chinese/Japanese or add a maintained Korean fallback and verify it visually.
