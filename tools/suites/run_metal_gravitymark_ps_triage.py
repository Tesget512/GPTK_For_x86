#!/usr/bin/env python3
"""Run the bounded native Metal GravityMark pixel-shader triage probe.

This harness never launches Wine. It verifies the archived targets, requires a
clean AMD GPU state, runs one native probe process per shader/operation/size,
and stops at the first failure without retrying or escalating the size.
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import os
import pathlib
import queue
import re
import signal
import subprocess
import sys
import threading
import time
from typing import Callable, Dict, List, Optional, Tuple

from health_evidence import (
    CaseEvidence,
    Health,
    health_payload,
    parse_health,
    sample_health,
    self_test as health_evidence_self_test,
    submission_class,
    write_json_atomic,
)


REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
TARGET_DIR = (
    REPO_ROOT / "build" / "suites" / "gravitymark" / "forensics" / "targets"
)
EVIDENCE_DIR = REPO_ROOT / "build" / "suites" / "gravitymark" / "r2-metal-triage"
LOG_DIR = EVIDENCE_DIR / "logs"
PROBE_SOURCE = REPO_ROOT / "tools" / "probes" / "metal_gravitymark_ps_triage.m"
PROBE_BINARY = EVIDENCE_DIR / "metal_gravitymark_ps_triage"
SUMMARY_PATH = EVIDENCE_DIR / "summary.json"
BUILD_LOG = EVIDENCE_DIR / "build.log"
PS = pathlib.Path("/bin/ps")
SYS_PATH = "/usr/bin:/bin:/usr/sbin:/sbin"
COMMANDLINE_TOOLS = pathlib.Path("/Library/Developer/CommandLineTools")
MAX_BASELINE_ORPHANED_VRAM = 3 << 30
MAX_ORPHANED_VRAM_GROWTH = 64 << 20
SIZES = (1, 16, 64)
WINE_MARKERS = (
    "wineloader",
    "wineserver",
    "wine64-preloader",
    "wine64",
    "winedevice.exe",
    "gravitymark.exe",
)


@dataclasses.dataclass(frozen=True)
class ShaderSpec:
    name: str
    metallib_name: str
    ll_name: str
    metallib_sha256: str
    ll_sha256: str
    color_targets: int
    draw_binding_proven: bool
    binding_summary: str

    @property
    def metallib(self) -> pathlib.Path:
        return TARGET_DIR / self.metallib_name

    @property
    def ll(self) -> pathlib.Path:
        return TARGET_DIR / self.ll_name


SHADERS = (
    ShaderSpec(
        name="ps_mainaab9f0b8",
        metallib_name="ps_aab9f0b8.metallib",
        ll_name="ps_aab9f0b8.ll",
        metallib_sha256="d3cd15a4309a08b82d407999cca56c2a220daf6cf6d2746ca85e8e4c73eb7be3",
        ll_sha256="686be7fbc1207231951566f3c3ec4ba9eae699d34d3f48b0d93c0619080b947a",
        color_targets=1,
        draw_binding_proven=True,
        binding_summary="rootsig[0] size=64, sparse_buffers[28] size=8, table5[5]=sampler, table6[16]=cube",
    ),
    ShaderSpec(
        name="ps_main6b0cbf0b",
        metallib_name="ps_6b0cbf0b.metallib",
        ll_name="ps_6b0cbf0b.ll",
        metallib_sha256="652e16c2652f7a2312acbd6818fc9594f92db8f60ca801ca35bfb9488a4a23d5",
        ll_sha256="25208a18efcb6c8b7b67bda482cec42052081bd666a6005ad69b402393608694",
        color_targets=1,
        draw_binding_proven=True,
        binding_summary="rootsig[0] size=64, sparse_buffers[28] size=8, table5/table6 not dereferenced",
    ),
    ShaderSpec(
        name="ps_main31e3d747",
        metallib_name="ps_31e3d747.metallib",
        ll_name="ps_31e3d747.ll",
        metallib_sha256="0bea8e4d0a8d5587ada368b8356a03c233b6fe3db0495a336d3aa884b27621b9",
        ll_sha256="0e71f5aed68f829a2291015ea93c166be627c886343aa3be70e88e420f606092",
        color_targets=2,
        draw_binding_proven=True,
        binding_summary=(
            "synthetic IR-minimal table5 slots 2..7=sampler; table6 capacity22 "
            "with 2D-array slots 3..12/16/21, cube-array 13..14, depth-array 15, "
            "cube 17..20; original game resource identity unproven"
        ),
    ),
)

EXPECTED_RESULT_BY_PHASE = {
    "pso": "PSO_PASS",
    "draw": "PASS",
}


@dataclasses.dataclass(frozen=True)
class CaseSpec:
    size: int
    shader: ShaderSpec
    phase: str

    @property
    def case_id(self) -> str:
        short = self.shader.name.replace("ps_main", "")
        return f"{self.size:02d}x{self.size:02d}_{short}_{self.phase}"


def health_problems(
    health: Health,
    max_gpu_activity: int,
    max_baseline_orphaned_vid_memory: int = MAX_BASELINE_ORPHANED_VRAM,
    case_pid: Optional[int] = None,
    allow_external_activity: bool = False,
) -> List[str]:
    problems: List[str] = []
    if health.recovery_count != 0:
        problems.append(f"recoveryCount={health.recovery_count}")
    if (
        health.gpu_activity > max_gpu_activity
        and not (
            allow_external_activity
            and submission_class(health, case_pid) == "external"
        )
    ):
        problems.append(
            f"GPU Activity={health.gpu_activity}% > {max_gpu_activity}%"
        )
    if health.orphaned_vid_memory > max_baseline_orphaned_vid_memory:
        problems.append(
            "orphanedReusableVidMemoryBytes="
            f"{health.orphaned_vid_memory}"
        )
    return problems


def residual_wine_processes() -> List[str]:
    proc = subprocess.run(
        [str(PS), "ax", "-o", "pid=,command="],
        env={"PATH": SYS_PATH},
        capture_output=True,
        text=True,
        timeout=5.0,
        check=True,
    )
    residual: List[str] = []
    for line in proc.stdout.splitlines():
        lowered = line.lower()
        if any(marker in lowered for marker in WINE_MARKERS):
            residual.append(line.strip())
    return residual


def require_clean_preconditions(
    sample_count: int,
    sample_interval_s: float,
    max_gpu_activity: int,
    on_sample: Optional[Callable[[Health], None]] = None,
) -> List[Health]:
    history: List[Health] = []
    for index in range(sample_count):
        if index:
            time.sleep(sample_interval_s)
        residual = residual_wine_processes()
        if residual:
            raise RuntimeError(
                "refusing to start with residual Wine processes:\n"
                + "\n".join(residual)
            )
        health = sample_health()
        if on_sample is not None:
            on_sample(health)
        problems = health_problems(health, max_gpu_activity)
        if problems:
            raise RuntimeError("GPU preflight failed: " + ", ".join(problems))
        history.append(health)
    return history


def file_sha256(path: pathlib.Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_targets() -> List[Dict[str, object]]:
    records: List[Dict[str, object]] = []
    for shader in SHADERS:
        for path, expected in (
            (shader.metallib, shader.metallib_sha256),
            (shader.ll, shader.ll_sha256),
        ):
            if not path.is_file():
                raise RuntimeError(f"missing archived target: {path}")
            actual = file_sha256(path)
            if actual != expected:
                raise RuntimeError(
                    f"archived target hash mismatch: {path}: {actual} != {expected}"
                )
            records.append(
                {
                    "path": str(path),
                    "sha256": actual,
                    "size": path.stat().st_size,
                }
            )
    return records


def build_case_plan() -> List[CaseSpec]:
    plan: List[CaseSpec] = []
    for size in SIZES:
        for shader in SHADERS:
            plan.append(CaseSpec(size=size, shader=shader, phase="pso"))
        for shader in SHADERS:
            plan.append(CaseSpec(size=size, shader=shader, phase="draw"))
    return plan


def build_probe() -> None:
    if not PROBE_SOURCE.is_file():
        raise RuntimeError(f"missing probe source: {PROBE_SOURCE}")
    if not COMMANDLINE_TOOLS.is_dir():
        raise RuntimeError(f"missing CommandLineTools: {COMMANDLINE_TOOLS}")
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["PATH"] = SYS_PATH
    env["DEVELOPER_DIR"] = str(COMMANDLINE_TOOLS)
    command = [
        "/usr/bin/xcrun",
        "-sdk",
        "macosx",
        "clang",
        "-fobjc-arc",
        "-O2",
        "-g",
        "-Wall",
        "-Wextra",
        "-Wno-unused-parameter",
        str(PROBE_SOURCE),
        "-framework",
        "Foundation",
        "-framework",
        "Metal",
        "-o",
        str(PROBE_BINARY),
    ]
    with BUILD_LOG.open("w", encoding="utf-8") as log:
        log.write("CMD: " + " ".join(command) + "\n\n")
        log.flush()
        proc = subprocess.run(
            command,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
            timeout=120,
        )
    if proc.returncode != 0:
        tail = BUILD_LOG.read_text(errors="replace")[-4000:]
        raise RuntimeError(f"probe build failed:\n{tail}")


def ensure_probe(explicit_probe: Optional[str], compile_only: bool) -> pathlib.Path:
    if explicit_probe:
        probe = pathlib.Path(explicit_probe).resolve()
        if not probe.is_file():
            raise RuntimeError(f"missing explicit probe: {probe}")
        return probe
    if compile_only:
        build_probe()
        return PROBE_BINARY
    if (
        not PROBE_BINARY.is_file()
        or PROBE_BINARY.stat().st_mtime < PROBE_SOURCE.stat().st_mtime
    ):
        build_probe()
    return PROBE_BINARY


def probe_env() -> Dict[str, str]:
    env = os.environ.copy()
    env.update(
        {
            "PATH": SYS_PATH,
            "MTL_HUD_ENABLED": "0",
            "MULLION_HUD_EXTENDED": "0",
        }
    )
    env.pop("MTL_DEBUG_LAYER", None)
    env.pop("MTL_CAPTURE_ENABLED", None)
    return env


def terminate_process(process: subprocess.Popen) -> None:
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    try:
        process.wait(timeout=5.0)
    except subprocess.TimeoutExpired:
        try:
            process.kill()
        except ProcessLookupError:
            pass
        try:
            process.wait(timeout=2.0)
        except subprocess.TimeoutExpired:
            pass


class HealthMonitor(threading.Thread):
    def __init__(
        self,
        interval_s: float,
        io_timeout_s: float,
        samples: "queue.Queue[Tuple[str, object]]",
    ) -> None:
        super().__init__(name="ioaccelerator-health", daemon=True)
        self.interval_s = interval_s
        self.io_timeout_s = io_timeout_s
        self.samples = samples
        self.stop_event = threading.Event()

    def run(self) -> None:
        next_sample = time.monotonic()
        first_sample = True
        while True:
            if first_sample:
                first_sample = False
            else:
                delay = max(0.0, next_sample - time.monotonic())
                if self.stop_event.wait(delay):
                    return
            try:
                self.samples.put(("ok", sample_health(self.io_timeout_s)))
            except Exception as exc:
                self.samples.put(("error", str(exc)))
                return
            next_sample = time.monotonic() + self.interval_s


def parse_probe_result(output: str) -> str:
    matches = re.findall(r"^RESULT=([A-Z0-9_]+)\s*$", output, re.MULTILINE)
    return matches[-1] if matches else ""


def validate_probe_result(phase: str, returncode: int, result: str) -> None:
    expected = EXPECTED_RESULT_BY_PHASE[phase]
    if returncode != 0:
        raise RuntimeError(
            f"probe failed: rc={returncode}, result={result or 'missing'}"
        )
    if result != expected:
        raise RuntimeError(
            f"probe result mismatch: rc={returncode}, result={result or 'missing'}, "
            f"expected={expected}"
        )


def run_case(
    probe: pathlib.Path,
    case: CaseSpec,
    case_timeout_s: float,
    settle_s: float,
    max_gpu_activity: int,
    hot_gpu_activity: int,
    hot_sample_count: int,
    evidence: CaseEvidence,
) -> Dict[str, object]:
    residual = residual_wine_processes()
    if residual:
        raise RuntimeError(
            "refusing to launch with residual Wine processes:\n"
            + "\n".join(residual)
        )
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_path = LOG_DIR / f"{case.case_id}.log"
    command = [
        str(probe),
        str(case.shader.metallib),
        case.shader.name,
        str(case.size),
        case.phase,
    ]
    evidence.command = command
    before = sample_health()
    evidence.record("baseline", before)
    problems = health_problems(before, max_gpu_activity)
    if problems:
        raise RuntimeError("GPU is not clean before launch: " + ", ".join(problems))

    started = time.monotonic()
    events: "queue.Queue[Tuple[str, object]]" = queue.Queue()
    samples: List[Health] = []
    abort_reason: Optional[str] = None
    timed_out = False
    hot_samples = 0
    external_hot_samples = 0

    with log_path.open("w", encoding="utf-8") as log:
        log.write("CMD: " + " ".join(command) + "\n")
        log.write(f"BEFORE: {json.dumps(before.as_dict(), sort_keys=True)}\n\n")
        log.flush()
        process = subprocess.Popen(
            command,
            cwd=str(EVIDENCE_DIR),
            env=probe_env(),
            stdout=log,
            stderr=subprocess.STDOUT,
            text=True,
            start_new_session=True,
        )
        evidence.case_pid = process.pid

    monitor = HealthMonitor(1.0, 3.0, events)
    monitor.start()
    try:
        while True:
            if process.poll() is not None:
                break
            now = time.monotonic()
            if now - started > case_timeout_s:
                timed_out = True
                abort_reason = f"case deadline exceeded ({case_timeout_s:.3f}s)"
                terminate_process(process)
                break
            while True:
                try:
                    kind, payload = events.get_nowait()
                except queue.Empty:
                    break
                if kind != "ok":
                    abort_reason = f"health sampling failed: {payload}"
                    terminate_process(process)
                    break
                health = payload
                assert isinstance(health, Health)
                samples.append(health)
                evidence.record("sample", health)
                if health.recovery_count != 0:
                    abort_reason = (
                        f"recoveryCount changed to {health.recovery_count}"
                    )
                    terminate_process(process)
                    break
                if health.gpu_activity >= hot_gpu_activity:
                    if submission_class(health, process.pid) == "external":
                        external_hot_samples += 1
                        evidence.record("external_hot", health)
                        hot_samples = 0
                    else:
                        hot_samples += 1
                        if hot_samples >= hot_sample_count:
                            abort_reason = (
                                f"case-attributed GPU Activity stayed at or above "
                                f"{hot_gpu_activity}% for {hot_samples} samples"
                            )
                            terminate_process(process)
                            break
                else:
                    hot_samples = 0
            if abort_reason is not None:
                break
            time.sleep(0.1)
    finally:
        monitor.stop_event.set()
        monitor.join(timeout=4.0)
        if monitor.is_alive() and abort_reason is None:
            abort_reason = "health monitor did not stop after process termination"
        try:
            process.wait(timeout=5.0)
        except subprocess.TimeoutExpired:
            terminate_process(process)

    while True:
        try:
            kind, payload = events.get_nowait()
        except queue.Empty:
            break
        if kind != "ok" and abort_reason is None:
            abort_reason = f"health sampling failed: {payload}"
        elif isinstance(payload, Health):
            samples.append(payload)
            evidence.record("sample", payload)
            if payload.recovery_count != 0 and abort_reason is None:
                abort_reason = (
                    f"recoveryCount changed to {payload.recovery_count}"
                )
            if payload.gpu_activity >= hot_gpu_activity:
                if submission_class(payload, process.pid) == "external":
                    external_hot_samples += 1
                    evidence.record("external_hot", payload)
                    hot_samples = 0
                else:
                    hot_samples += 1
                    if hot_samples >= hot_sample_count and abort_reason is None:
                        abort_reason = (
                            f"case-attributed GPU Activity stayed at or above "
                            f"{hot_gpu_activity}% for {hot_samples} samples"
                        )
            else:
                hot_samples = 0

    elapsed_s = round(time.monotonic() - started, 3)
    evidence.set_run_meta(
        rc=process.returncode,
        elapsed_s=elapsed_s,
    )
    output = log_path.read_text(errors="replace")
    result = parse_probe_result(output)

    try:
        after = sample_health()
    except Exception as exc:
        raise RuntimeError(f"{case.case_id}: post-run health sample failed: {exc}")
    evidence.record("after", after)
    if after.recovery_count != 0:
        raise RuntimeError(
            f"{case.case_id}: recoveryCount={after.recovery_count} after completion"
        )
    settle_deadline = time.monotonic() + settle_s
    settled = after
    while True:
        settled_problems = health_problems(
            settled,
            max_gpu_activity,
            case_pid=process.pid,
            allow_external_activity=True,
        )
        if settled.orphaned_vid_memory > before.orphaned_vid_memory + MAX_ORPHANED_VRAM_GROWTH:
            settled_problems.append(
                "orphanedReusableVidMemoryBytes="
                f"{settled.orphaned_vid_memory}, above baseline "
                f"{before.orphaned_vid_memory} + {MAX_ORPHANED_VRAM_GROWTH}; "
                f"last_submission_class={submission_class(settled, process.pid)}, "
                f"processes={list(settled.last_submission_processes)}"
            )
        if not settled_problems:
            break
        if time.monotonic() >= settle_deadline:
            raise RuntimeError(
                f"{case.case_id}: GPU did not settle: "
                + ", ".join(settled_problems)
            )
        time.sleep(1.0)
        settled = sample_health()
        evidence.record("settle", settled)
        if settled.recovery_count != 0:
            raise RuntimeError(
                f"{case.case_id}: recoveryCount={settled.recovery_count} while settling"
            )
    after = settled

    if timed_out:
        raise RuntimeError(f"{case.case_id}: {abort_reason}; after={after.as_dict()}")
    if abort_reason is not None:
        raise RuntimeError(f"{case.case_id}: {abort_reason}; after={after.as_dict()}")

    try:
        validate_probe_result(case.phase, process.returncode, result)
    except Exception as exc:
        raise RuntimeError(f"{case.case_id}: {exc}")

    return {
        "case": case.case_id,
        "shader": case.shader.name,
        "size": case.size,
        "phase": case.phase,
        "rc": process.returncode,
        "result": result,
        "status": "PASS",
        "elapsed_s": elapsed_s,
        "log": str(log_path),
        "before": before.as_dict(),
        "after": after.as_dict(),
        "sample_count": len(samples),
        "external_hot_samples": external_hot_samples,
        "evidence": evidence.finish(
            "PASS",
            rc=process.returncode,
            elapsed_s=elapsed_s,
            output=output,
        ),
    }


def write_json(path: pathlib.Path, payload: object) -> None:
    write_json_atomic(path, payload)


def self_test() -> int:
    health_evidence_self_test()
    fixture = "\n".join(
        [
            '"recoveryCount"=0',
            '"GPU Activity(%)"=3',
            '"Total Power(W)"=20',
            '"inUseVidMemoryBytes"=100',
            '"orphanedReusableVidMemoryBytes"=0',
            '"recoveryCount"=1',
            '"GPU Activity(%)"=11',
            '"Total Power(W)"=25',
            '"inUseVidMemoryBytes"=200',
            '"orphanedReusableVidMemoryBytes"=4',
        ]
    )
    health = parse_health(fixture)
    assert health.recovery_count == 1
    assert health.gpu_activity == 11
    assert health.orphaned_vid_memory == 4
    assert health_problems(health, 10) == [
        "recoveryCount=1",
        "GPU Activity=11% > 10%",
    ]
    post_reboot = dataclasses.replace(
        health,
        recovery_count=0,
        gpu_activity=6,
        orphaned_vid_memory=2866061312,
    )
    assert health_problems(post_reboot, 10) == []
    assert health_problems(
        dataclasses.replace(
            post_reboot, orphaned_vid_memory=MAX_BASELINE_ORPHANED_VRAM + 1
        ),
        10,
    ) == [
        "orphanedReusableVidMemoryBytes="
        f"{MAX_BASELINE_ORPHANED_VRAM + 1}"
    ]
    external_hot = dataclasses.replace(
        post_reboot,
        gpu_activity=95,
        last_submission_pids=(5648,),
        last_submission_processes=("Microsoft Edge Helper",),
    )
    assert health_problems(external_hot, 10) == [
        "GPU Activity=95% > 10%"
    ]
    assert health_problems(external_hot, 10, allow_external_activity=True) == []
    assert health_problems(external_hot, 10, case_pid=5648) == [
        "GPU Activity=95% > 10%"
    ]

    try:
        parse_health('"recoveryCount"=0')
    except RuntimeError:
        pass
    else:
        raise AssertionError("missing IOAccelerator fields were accepted")

    assert parse_probe_result("DIAG=ok\nRESULT=PSO_PASS\n") == "PSO_PASS"
    validate_probe_result("pso", 0, "PSO_PASS")
    validate_probe_result("draw", 0, "PASS")
    try:
        validate_probe_result("draw", 1, "FAIL_COMMAND")
    except RuntimeError:
        pass
    else:
        raise AssertionError("nonzero probe result was accepted")
    try:
        validate_probe_result("draw", 75, "SKIP_BINDING_UNPROVEN")
    except RuntimeError:
        pass
    else:
        raise AssertionError("binding SKIP was accepted after all draw bindings were proven")

    plan = build_case_plan()
    assert len(plan) == len(SIZES) * len(SHADERS) * 2
    assert [(case.size, case.phase) for case in plan[:6]] == [
        (1, "pso"),
        (1, "pso"),
        (1, "pso"),
        (1, "draw"),
        (1, "draw"),
        (1, "draw"),
    ]
    assert plan[3].size == 1 and plan[6].size == 16
    assert [case.shader.name for case in plan[:3]] == [item.name for item in SHADERS]
    assert {case.size for case in plan} == set(SIZES)
    assert all(case.phase in ("pso", "draw") for case in plan)
    assert all(shader.draw_binding_proven for shader in SHADERS)
    ps31 = next(shader for shader in SHADERS if shader.name == "ps_main31e3d747")
    assert ps31.draw_binding_proven
    assert "capacity22" in ps31.binding_summary
    assert "depth-array 15" in ps31.binding_summary

    artifacts = verify_targets()
    assert len(artifacts) == len(SHADERS) * 2
    assert all(len(str(record["sha256"])) == 64 for record in artifacts)

    source = PROBE_SOURCE.read_text(encoding="utf-8")
    required = (
        "AMD Radeon RX 6750 GRE",
        "MTLGPUFamilyMac2",
        "MTLGPUFamilyMetal3",
        "hasUnifiedMemory",
        "MTLStorageModePrivate",
        "MTLResourceStorageModeShared",
        "useResources:",
        "setViewport:",
        "setScissorRect:",
        "supportIndirectCommandBuffers = NO",
        "WINDOW=0",
        "ps_mainaab9f0b8",
        "ps_main6b0cbf0b",
        "ps_main31e3d747",
        "table5[5]=sampler",
        "table5/table6 not dereferenced",
        "float3 reg0_0 [[user(reg0_0)]]",
        "uint3 reg0_0 [[user(reg0_0)]]",
        "float4 reg1_0 [[user(reg1_0)]]",
        "uint4 reg1_0 [[user(reg1_0)]]",
        "float4 reg10_0 [[user(reg10_0)]]",
        "float3 reg11_0 [[user(reg11_0)]]",
        "AddResourceUnique(readResources, bindings.sampler)",
        "id<MTLBuffer> sampler;",
        "MTLTextureType2DArray",
        "MTLTextureTypeCubeArray",
        "MTLPixelFormatDepth32Float",
        "is31e ? 22 : 17",
        "for (NSUInteger slot = 2; slot <= 7; slot++)",
        "for (NSUInteger slot = 3; slot <= 12; slot++)",
        "for (NSUInteger slot = 17; slot <= 20; slot++)",
        "GAME_RESOURCE_IDENTITY=unproven",
        "BINDING_MODE=synthetic_ir_minimal",
        "SYNTHETIC_NEUTRAL_ZERO_READBACK=1",
        "SYNTHETIC_READBACK_POLICY=command_completed_only",
    )
    missing = [token for token in required if token not in source]
    assert not missing, f"probe source missing safety tokens: {missing}"
    banned = (
        "newResidencySetWithDescriptor",
        "supportsPlacementSparse",
        "setShouldMaximizeConcurrentCompilation",
        "MTLFXTemporalScaler",
        "MTLFXSpatialScaler",
        "executeCommandsInBuffer",
        "supportIndirectCommandBuffers = YES",
        "NSApplication",
        "NSWindow",
        "SKIP_BINDING_UNPROVEN",
    )
    present = [token for token in banned if token in source]
    assert not present, f"probe source contains disabled APIs: {present}"
    expected_user_varyings = (
        ["reg0_0", "reg1_0"]
        + [f"reg{i}_0" for i in range(2, 11)]
        + ["reg11_0"]
    )
    missing_varyings = [
        reg for reg in expected_user_varyings if f"[[user({reg})]]" not in source
    ]
    assert not missing_varyings, (
        f"probe source missing exact user varying attributes: {missing_varyings}"
    )
    expected_float4_varyings = [f"reg{i}_0" for i in range(2, 11)]
    missing_float4_types = [
        reg
        for reg in expected_float4_varyings
        if f"float4 {reg} [[user({reg})]]" not in source
    ]
    assert not missing_float4_types, (
        f"probe source missing float4 user varying types: {missing_float4_types}"
    )
    assert "float4 mtl_position [[position]]" in source
    assert "mtl_position [[user(" not in source
    assert EVIDENCE_DIR == (
        REPO_ROOT / "build" / "suites" / "gravitymark" / "r2-metal-triage"
    )
    print("passed: attributed health gates, crash-safe evidence, case ordering, and probe API guards")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--compile-only", action="store_true")
    parser.add_argument("--probe", default=None)
    parser.add_argument("--case-timeout", type=float, default=15.0)
    parser.add_argument("--settle-seconds", type=float, default=5.0)
    parser.add_argument("--preflight-samples", type=int, default=3)
    parser.add_argument("--preflight-interval", type=float, default=1.0)
    parser.add_argument("--max-gpu-activity", type=int, default=10)
    parser.add_argument("--hot-gpu-activity", type=int, default=90)
    parser.add_argument("--hot-samples", type=int, default=3)
    args = parser.parse_args()

    if args.self_test:
        return self_test()
    if not (0.1 <= args.case_timeout <= 60.0):
        parser.error("--case-timeout must be between 0.1 and 60 seconds")
    if not (0.0 <= args.settle_seconds <= 60.0):
        parser.error("--settle-seconds must be between 0 and 60 seconds")
    if args.preflight_samples < 1:
        parser.error("--preflight-samples must be at least 1")
    if not (0.0 <= args.preflight_interval <= 10.0):
        parser.error("--preflight-interval must be between 0 and 10 seconds")
    if not (0 <= args.max_gpu_activity < args.hot_gpu_activity <= 100):
        parser.error("GPU activity thresholds must satisfy 0 <= max < hot <= 100")
    if args.hot_samples < 1:
        parser.error("--hot-samples must be at least 1")

    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    artifacts: List[Dict[str, object]] = []
    preflight: List[Health] = []
    results: List[Dict[str, object]] = []
    status = "ABORT"
    error: Optional[str] = None
    probe: Optional[pathlib.Path] = None
    current_case: Optional[CaseSpec] = None
    current_evidence: Optional[CaseEvidence] = None

    try:
        artifacts = verify_targets()
        probe = ensure_probe(args.probe, args.compile_only)
        if args.compile_only:
            status = "COMPILE_ONLY"
            print(f"built: {probe}")
            return 0

        preflight = require_clean_preconditions(
            args.preflight_samples,
            args.preflight_interval,
            args.max_gpu_activity,
            on_sample=preflight.append,
        )
        write_json(
            EVIDENCE_DIR / "preflight.json",
            {
                "samples": [health_payload(sample) for sample in preflight],
                "residual_wine": [],
            },
        )

        plan = build_case_plan()
        for index, case in enumerate(plan, start=1):
            current_case = case
            current_evidence = CaseEvidence(
                case.case_id,
                (),
                LOG_DIR / f"{case.case_id}.health.jsonl",
                LOG_DIR / f"{case.case_id}.case.json",
            )
            print(
                f"[{index}/{len(plan)}] size={case.size} "
                f"shader={case.shader.name} phase={case.phase}",
                flush=True,
            )
            result = run_case(
                probe=probe,
                case=case,
                case_timeout_s=args.case_timeout,
                settle_s=args.settle_seconds,
                max_gpu_activity=args.max_gpu_activity,
                hot_gpu_activity=args.hot_gpu_activity,
                hot_sample_count=args.hot_samples,
                evidence=current_evidence,
            )
            results.append(result)
            current_case = None
            current_evidence = None
            print(
                f"[{result['status']}] {case.case_id}: "
                f"rc={result['rc']} result={result['result']} "
                f"elapsed={result['elapsed_s']}s",
                flush=True,
            )
        status = "PASS"
    except Exception as exc:
        error = str(exc)
        if current_case is not None:
            abort_result: Dict[str, object] = {
                "case": current_case.case_id,
                "shader": current_case.shader.name,
                "size": current_case.size,
                "phase": current_case.phase,
                "status": "ABORT",
                "error": error,
            }
            if current_evidence is not None:
                log_path = LOG_DIR / f"{current_case.case_id}.log"
                abort_result["log"] = str(log_path)
                output_tail = (
                    log_path.read_text(errors="replace")
                    if log_path.is_file()
                    else ""
                )
                current_evidence.finish(
                    "ABORT",
                    error=error,
                    output=output_tail,
                )
                abort_result["evidence"] = current_evidence.snapshot()
            results.append(abort_result)
        print(f"ABORT: {error}", file=sys.stderr)
    finally:
        write_json(
            EVIDENCE_DIR / "preflight.json",
            {
                "samples": [health_payload(sample) for sample in preflight],
                "residual_wine": [],
            },
        )
        write_json(
            SUMMARY_PATH,
            {
                "probe": str(probe) if probe else str(PROBE_BINARY),
                "status": status,
                "error": error,
                "constraints": {
                    "native_metal_offscreen": True,
                    "wine_launched": False,
                    "retries": False,
                    "size_escalation_after_failure": False,
                    "sizes": list(SIZES),
                    "max_baseline_orphaned_vram_bytes": MAX_BASELINE_ORPHANED_VRAM,
                    "max_orphaned_vram_growth_bytes": MAX_ORPHANED_VRAM_GROWTH,
                    "per_encoder_use_resources": True,
                    "residency_set": False,
                    "placement_sparse_query": False,
                    "concurrent_compilation": False,
                    "metalfx": False,
                    "indirect_command_buffers": False,
                    "synthetic_ir_minimal": True,
                    "game_resource_identity": "unproven",
                },
                "shader_targets": [
                    {
                        "name": shader.name,
                        "color_targets": shader.color_targets,
                        "draw_binding_proven": shader.draw_binding_proven,
                        "binding_summary": shader.binding_summary,
                    }
                    for shader in SHADERS
                ],
                "artifacts": artifacts,
                "preflight": [health_payload(sample) for sample in preflight],
                "results": results,
            },
        )

    return 0 if status == "PASS" else 78


if __name__ == "__main__":
    raise SystemExit(main())
