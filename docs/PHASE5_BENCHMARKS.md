# Phase 5 Benchmarks & Overhead Analysis (`D3DMetal-x86` on macOS 26 / AMD RX 6750 GRE)

## Test Environment
- **Host CPU / OS**: Intel Core i5-13490F (`x86_64` native, `sysctl.proc_translated == 0`), macOS `26.7.2` (Build `25G332`)
- **GPU**: AMD Radeon RX 6750 GRE (`0x1002:0x73df`, `AMDRadeonX6000MTLDriver`, `MTLGPUFamilyMac2` + `MTLGPUFamilyMetal3`, `12,272 MB` Non-UMA Discrete VRAM, no `MTLResidencySet`, no `Metal4`)
- **Wine Staging**: `build/test-cxwine` (isolated APFS CoW staging from CrossOver `26.3.0`) + `build/test-prefix`, `WINEDEBUG=-all`, HUD/Metal Debug disabled during timing runs
- **Benchmark Harness**: [`d3d12_overhead_bench.cpp`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/tools/bench/d3d12_overhead_bench.cpp) (`build/bench/d3d12_overhead_bench.exe`) and [`build/alloy-tests`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/build/alloy-tests)
- **Baseline Engine Commit**: `0809b60` (Phase 4) -> **Phase 5 Commit**: `b84266ff46dfc8cffaf8ee802dde49d37fa2c7b6` (`v0.5-alpha.4-88-gb84266f`)

---

## 1. D3D12 Microbenchmark & Alloy Comparison

All `residency_*` and `draw_calls` numbers are medians of 3 independent process runs.

| Workload | BEFORE (`0809b60`) | AFTER (`MULLION_RESIDENCY_PER_ENCODER=1`) | AFTER Once-Per-CmdBuf (Default) | Stock CrossOver 26.3 (`vkd3d + MoltenVK`) | Delta / Notes |
|---|---:|---:|---:|---:|---|
| **`residency_passes`** (80f, 2,560 encoders, 53 res + 4 heaps) | `122.466 ms` (`[115.930, 122.466, 145.841]`) | `140.661 ms` (`[140.661, 137.626, 145.796]`) | **`121.427 ms`** (`[121.427, 116.101, 143.360]`) | `46.889 ms` | **`1.16×` faster** than `PER_ENCODER=1`; remaining gap vs MoltenVK is `~70–85 ms` fixed `MTLFence` sync floor |
| **`residency_heavy`** (80f, 2,560 encoders, 536 res + 4 heaps) | — | `276.415 ms` (`[276.415, 274.216, 300.580]`) | **`148.505 ms`** (`[123.551, 148.505, 151.720]`) | — | **`1.86×` overall speedup**; 53→536 resource scaling delta dropped **`5.0×`** (`+135.75 ms` → `+27.08 ms`) |
| **`draw_calls`** (80f, 120,000 draws) | `55.117 ms` (`2.18M draws/s`) | — | **`46.754 ms`** (`2.57M draws/s`) | `52.351 ms` (`2.29M draws/s`) | **`-15.2%` faster** than BEFORE; **beats Stock CrossOver** (once-per-cmdbuf residency + `pending_counter_samples_active` fast guard) |
| **`pso_compile` `NoCache`** (16 PSOs) | `25.436 ms` (`1.590 ms/pso`) | — | `38.646 ms` (`2.415 ms/pso`) | `1.442 ms` (`0.090 ms/pso`) | Cold Metal AIR/shader compilation |
| **`pso_compile` `Populate`** (16 PSOs) | `22.259 ms` (`1.391 ms/pso`) | — | **`19.820 ms`** (`1.239 ms/pso`) | — | Warm cache population |
| **`pso_compile` `Warm1` / `Warm2`** (16 PSOs) | `6.620 ms` / `18.343 ms` | — | `18.424 ms` / **`6.351 ms`** (`0.397 ms/pso`) | — | `Warm2` steady-state `MTLBinaryArchive` lookup **`0.397 ms/pso`** |
| **Alloy `hello_triangle --selftest`** | `144.9 fps` | — | **`148.8 fps`** (`0.80 s`, PASS) | `149.4 fps` | Parity with Stock CrossOver (`+3.9 fps` over BEFORE) |
| **Alloy `hello_samples constbuffers`** (120f) | PASS | — | **PASS (120 frames)** | — | Verified |
| **Alloy `hello_samples texture`** (120f) | PASS | — | **PASS (120 frames)** | — | `1748 texels checked, 0 wrong` |

---

## 2. Root-Cause Findings from Native Metal Probes (`AMD Radeon RX 6750 GRE`)

1. **Command-Buffer-Wide Residency vs Per-Encoder `useResources:`**:
   - Native Metal 3 probe (`1,033` untracked resources × 32 encoders/frame × 80 frames):
     - Calling `useResources:` on **every encoder**: `wall = 744.76 ms` (`9.309 ms/f`), `enc = 605.65 ms` (with `MTL_DEBUG_LAYER=1`: `wall = 4,869.37 ms`, `enc = 4,774.06 ms`).
     - Calling `useResources:` **once per `MTLCommandBuffer`**: `wall = 92.91 ms` (`1.161 ms/f`), `enc = 59.50 ms` (**`8.0×` wall speedup**, **`10.2×` encode speedup**; **`13.0×` wall speedup** under `MTL_DEBUG_LAYER=1` at `373.56 ms`).
   - Verified under both `MTL_DEBUG_LAYER=0` and `MTL_DEBUG_LAYER=1` across render-first and compute-first encoder sequences using `gpuAddress` + `gpuResourceID` bindless access (`0xdeadbeef` / `0xcafebabe` readbacks match 100%).
   - Implemented in [`winemetal_unix.c`](file:///Users/tesget/Downloads/GPTK_For_IntelChip/engine/mullion/src/winemetal/unix/winemetal_unix.c) via `MullionQueueResidencyState` 64-slot `(cmdbuf_ptr, applied_gen)` tracking + `clear_cmdbuf_fallback_residency` on command buffer creation & commit (diagnostic opt-out: `MULLION_RESIDENCY_PER_ENCODER=1`).

2. **Mandatory `MTLFence` Cross-Encoder Ordering on Untracked Resources**:
   - A 30-iteration, `512×512` (`7.86M` pixels) cross-encoder stress test (`Render -> Render -> Compute -> Compute -> Render -> Blit`) using `MTLResourceHazardTrackingModeUntracked` **without** `MTLFence` failed `7,864,320 / 7,864,320` pixels (100% stale driver execution overlap).
   - Timing probe (`264` resources × 32 encoders × 80 frames): `A_ONCE_PER_CMDBUF_NO_FENCE` (`48.23 ms`) vs `B_ONCE_PER_CMDBUF_WITH_FENCE` (`114.34 ms`) confirms that D3D12 explicit `MTLFence` barrier semantics introduce a `~66–85 ms` fixed GPU fence floor in synthetic 32-encoder ping-pong microbenchmarks compared to MoltenVK (`46.889 ms` via tracked hazards). Preserving `MTLFence` is strictly required for D3D12 correctness.

3. **Counter-Sample Encoding Fast Guard**:
   - `_MTLCommandEncoder_endEncoding` previously called `objc_getAssociatedObject(encoder, &pending_counter_samples_key)` on every encoder end even when zero timestamp queries were active. An atomic `pending_counter_samples_active` counter now skips the ObjC association lookup whenever `0`.

---

## 3. Extended Metal Performance HUD Verification

Observed `MULLION_LOG_PATH` outputs (`MTL_HUD_ENABLED=1 MULLION_HUD_LOG=1 MULLION_HUD_INTERVAL_MS=100`):

- **Default (`hello_triangle.exe --selftest`, `rc=0`)**:
  ```text
  info:  HUD[D3DMetal-x86 | D3D12 FL_12_1 | Metal 3]: FPS: 157.2 (6.36 ms) | GPU: 0.02 ms || VRAM: 38/12272 MB (Non-UMA) | PSO: 1H/0M || Res: Batched(7R/0H) | MetalFX: Ready | DXR: T1.0
  ```
- **With `D3DM_SUPPORT_DXR=0` (`hello_samples.exe constbuffers`, `rc=0`)**:
  ```text
  info:  HUD[D3DMetal-x86 | D3D12 FL_12_1 | Metal 3]: FPS: 116.6 (8.57 ms) | GPU: 0.02 ms || VRAM: 28/12272 MB (Non-UMA) | PSO: 1H/0M || Res: Batched(9R/0H) | MetalFX: Ready | DXR: Off
  ```
- **With `MULLION_HUD_EXTENDED=0`**: `0` extended HUD lines emitted (preserves only the banner line when `MTL_HUD_ENABLED=1`).
- **`MTL_DEBUG_LAYER=1 MTL_HUD_ENABLED=1`**: `hello_triangle.exe --selftest` exited `0` (`134.2 fps`) with zero Metal validation errors.
