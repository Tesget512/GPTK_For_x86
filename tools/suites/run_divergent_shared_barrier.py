#!/usr/bin/env python3
"""Build and run the bounded d3d12_divergent_shared_barrier L2 probe."""

from __future__ import annotations

import argparse
import dataclasses
import datetime
import json
import math
import os
import pathlib
import re
import signal
import subprocess
import sys
import time
from typing import Dict, List, Optional


REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
RUNNER = REPO_ROOT / "build" / "runner"
RUNNER_TESTS = RUNNER / "tests"
SUITE_DIR = REPO_ROOT / "build" / "suites" / "divergent_shared_barrier"
PROBE_SOURCE = REPO_ROOT / "tools" / "probes" / "d3d12_divergent_shared_barrier.cpp"
PROBE_EXE = RUNNER_TESTS / "d3d12_divergent_shared_barrier.exe"
TOOLCHAIN = REPO_ROOT / "toolchains" / "llvm-mingw-20260908-ucrt-macos-universal" / "bin"
CXX = TOOLCHAIN / "x86_64-w64-mingw32-g++"
IOREG = pathlib.Path("/usr/sbin/ioreg")
SYS_PATH = "/usr/bin:/bin:/usr/sbin:/sbin"
MAX_BASELINE_ORPHANED_VRAM = 3 << 30
MAX_ORPHANED_VRAM_GROWTH = 64 << 20


@dataclasses.dataclass
class Health:
    recovery_count: int
    gpu_activity: int
    total_power: int
    in_use_vid_memory: int
    orphaned_vid_memory: int
    sampled_at: str

    def as_dict(self) -> Dict[str, int]:
        return {
            "recovery_count": self.recovery_count,
            "gpu_activity": self.gpu_activity,
            "total_power": self.total_power,
            "in_use_vid_memory": self.in_use_vid_memory,
            "orphaned_vid_memory": self.orphaned_vid_memory,
        }


def parse_health(text: str) -> Health:
    wanted = {
        "recoveryCount",
        "GPU Activity(%)",
        "Total Power(W)",
        "inUseVidMemoryBytes",
        "orphanedReusableVidMemoryBytes",
    }
    values: Dict[str, List[int]] = {key: [] for key in wanted}
    for key, value in re.findall(r'"([^"]+)"=([0-9]+)', text):
        if key in values:
            values[key].append(int(value))
    missing = [key for key, found in values.items() if not found]
    if missing:
        raise RuntimeError("missing IOAccelerator values: " + ", ".join(missing))
    return Health(
        recovery_count=max(values["recoveryCount"]),
        gpu_activity=max(values["GPU Activity(%)"]),
        total_power=max(values["Total Power(W)"]),
        in_use_vid_memory=max(values["inUseVidMemoryBytes"]),
        orphaned_vid_memory=max(values["orphanedReusableVidMemoryBytes"]),
        sampled_at=datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
    )


def sample_health(timeout_s: float = 3.0) -> Health:
    env = os.environ.copy()
    env["PATH"] = SYS_PATH
    proc = subprocess.run(
        [str(IOREG), "-r", "-c", "IOAccelerator", "-k", "IOPCIMatch"],
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout_s,
        check=True,
    )
    return parse_health(proc.stdout)


def residual_wine_processes() -> List[str]:
    env = os.environ.copy()
    env["PATH"] = SYS_PATH
    proc = subprocess.run(
        ["/bin/ps", "ax", "-o", "pid=,command="],
        env=env,
        capture_output=True,
        text=True,
        timeout=10,
        check=True,
    )
    markers = ("wineloader", "wineserver", "wine64-preloader", "gravitymark")
    return [
        line.strip()
        for line in proc.stdout.splitlines()
        if any(marker in line.lower() for marker in markers)
        and "run_divergent_shared_barrier.py" not in line
    ]


def ensure_no_residual_wine(context: str) -> None:
    residual = residual_wine_processes()
    if residual:
        raise RuntimeError(f"{context}: residual Wine processes: " + " | ".join(residual[:3]))


def runner_env() -> Dict[str, str]:
    env = os.environ.copy()
    env.update(
        {
            "PATH": SYS_PATH,
            "WINEPREFIX": str(RUNNER / "prefix"),
            "DYLD_FALLBACK_LIBRARY_PATH": f"{RUNNER}/wine/lib64:{RUNNER}/wine/lib:/usr/lib",
            "HOME": str(RUNNER / "home"),
            "TMPDIR": str(RUNNER / "tmp"),
            "WINEDLLOVERRIDES": (
                "d3d12,d3d12core,dxgi,winemetal,d3d11,d3d10core=b;"
                "dxcompiler,dxil,d3dcompiler_47=n"
            ),
            "MULLION_SHADER_CACHE": "0",
            "MULLION_LOG_LEVEL": "warn",
            "MULLION_HUD_EXTENDED": "0",
        }
    )
    env.pop("MTL_DEBUG_LAYER", None)
    return env


def stop_runner_wineserver() -> None:
    wineserver = RUNNER / "wine" / "bin" / "wineserver"
    if not wineserver.is_file():
        return
    try:
        subprocess.run(
            [str(wineserver), "-k"],
            env=runner_env(),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=10,
            check=False,
        )
    except subprocess.TimeoutExpired:
        pass


def compile_probe() -> None:
    if not CXX.is_file():
        raise RuntimeError(f"missing cross compiler: {CXX}")
    RUNNER_TESTS.mkdir(parents=True, exist_ok=True)
    command = [
        str(CXX),
        "-std=c++20",
        "-O2",
        "-g",
        "-Wall",
        "-Wextra",
        "-Wno-missing-field-initializers",
        "-Wno-unused-parameter",
        "-DNOMINMAX",
        "-D_WIN32_WINNT=0xa00",
        "-I",
        str(REPO_ROOT / "engine" / "mullion" / "tests" / "d3d12"),
        str(PROBE_SOURCE),
        "-o",
        str(PROBE_EXE),
        "-static",
        "-Wl,--file-alignment=4096",
        "-ld3d12",
        "-ldxgi",
        "-ld3dcompiler_47",
        "-lpsapi",
    ]
    env = os.environ.copy()
    env["PATH"] = f"{TOOLCHAIN}:{SYS_PATH}"
    subprocess.run(command, env=env, check=True, timeout=120)


def wait_healthy(timeout_s: float, max_gpu_activity: int) -> Health:
    deadline = time.monotonic() + timeout_s
    history: List[Health] = []
    while time.monotonic() < deadline:
        remaining = max(0.25, min(3.0, deadline - time.monotonic()))
        health = sample_health(remaining)
        history.append(health)
        if (
            health.recovery_count == 0
            and health.gpu_activity <= max_gpu_activity
            and health.orphaned_vid_memory <= MAX_BASELINE_ORPHANED_VRAM
        ):
            return health
        time.sleep(1.0)
    last = history[-1] if history else sample_health()
    raise RuntimeError(
        "GPU baseline is not healthy: "
        f"recoveryCount={last.recovery_count}, GPU Activity={last.gpu_activity}%, "
        f"orphanedReusableVidMemoryBytes={last.orphaned_vid_memory}"
    )


def terminate(process: subprocess.Popen[str]) -> None:
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    stop_runner_wineserver()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        pass


def validate_numeric_options(
    case_timeout_s: float, settle_s: float, wait_ms: int, max_gpu_activity: int
) -> None:
    if not math.isfinite(case_timeout_s) or not 0.1 <= case_timeout_s <= 60.0:
        raise ValueError("case timeout must be finite and between 0.1 and 60 seconds")
    if not math.isfinite(settle_s) or not 0.0 <= settle_s <= 60.0:
        raise ValueError("settle time must be finite and between 0 and 60 seconds")
    if wait_ms < 1 or wait_ms >= int(case_timeout_s * 1000):
        raise ValueError("probe wait must be positive and shorter than the case deadline")
    if not 0 <= max_gpu_activity <= 100:
        raise ValueError("maximum GPU activity must be between 0 and 100")


def validate_post_health(baseline: Health, after: Health, context: str) -> None:
    if after.recovery_count != baseline.recovery_count:
        raise RuntimeError(f"{context}: recoveryCount did not return to baseline")
    if after.orphaned_vid_memory > baseline.orphaned_vid_memory + MAX_ORPHANED_VRAM_GROWTH:
        raise RuntimeError(
            f"{context}: orphaned VRAM grew beyond tolerance: "
            f"{after.orphaned_vid_memory} > {baseline.orphaned_vid_memory} + {MAX_ORPHANED_VRAM_GROWTH}"
        )


def run_case(
    frontend: str,
    variant: str,
    case_timeout_s: float,
    wait_ms: int,
    max_gpu_activity: int,
    settle_s: float,
) -> Dict[str, object]:
    baseline = wait_healthy(10.0, max_gpu_activity)
    if residual_wine_processes():
        raise RuntimeError("refusing to run with residual Wine processes")
    log_path = SUITE_DIR / f"{variant}.log"
    command = [
        str(RUNNER / "wine" / "bin" / "wineloader"),
        str(PROBE_EXE),
        frontend,
        variant,
        str(wait_ms),
    ]
    started = time.monotonic()
    process = subprocess.Popen(
        command,
        cwd=str(RUNNER_TESTS),
        env=runner_env(),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
        start_new_session=True,
    )
    timed_out = False
    recovery_jump = False
    hot_abort = False
    hot_samples = 0
    samples: List[Health] = []
    while process.poll() is None:
        if time.monotonic() - started > case_timeout_s:
            timed_out = True
            terminate(process)
            break
        try:
            remaining = max(0.25, min(3.0, case_timeout_s - (time.monotonic() - started)))
            health = sample_health(remaining)
            samples.append(health)
            if health.recovery_count != baseline.recovery_count:
                recovery_jump = True
                terminate(process)
                break
            hot_samples = hot_samples + 1 if health.gpu_activity >= 90 else 0
            if hot_samples >= 3:
                hot_abort = True
                terminate(process)
                break
        except Exception:
            terminate(process)
            raise
        time.sleep(0.5)
    try:
        output, _ = process.communicate(timeout=10)
    except subprocess.TimeoutExpired:
        terminate(process)
        output, _ = process.communicate(timeout=5)
    stop_runner_wineserver()
    cleanup_error: Optional[str] = None
    try:
        ensure_no_residual_wine(f"after {variant}")
    except RuntimeError as exc:
        cleanup_error = str(exc)
    elapsed = round(time.monotonic() - started, 3)
    try:
        health_after = sample_health()
    except Exception as exc:
        log_path.write_text(
            f"CMD: {' '.join(command)}\nRC: {process.returncode}\nTIMEOUT: {timed_out}\n"
            f"RECOVERY_JUMP: {recovery_jump}\nHOT_ABORT: {hot_abort}\n"
            f"CLEANUP_ERROR: {cleanup_error or 'none'}\n"
            f"POST_HEALTH_ERROR: {exc}\nELAPSED_S: {elapsed}\n\n{output}",
            encoding="utf-8",
        )
        raise
    log_path.write_text(
        f"CMD: {' '.join(command)}\nRC: {process.returncode}\nTIMEOUT: {timed_out}\n"
        f"RECOVERY_JUMP: {recovery_jump}\nHOT_ABORT: {hot_abort}\n"
        f"CLEANUP_ERROR: {cleanup_error or 'none'}\n"
        f"AFTER: {json.dumps(health_after.as_dict(), sort_keys=True)}\n"
        f"ELAPSED_S: {elapsed}\n\n{output}",
        encoding="utf-8",
    )
    if health_after.recovery_count != baseline.recovery_count:
        raise RuntimeError(f"{variant}: recoveryCount did not return to baseline")
    if cleanup_error:
        raise RuntimeError(cleanup_error)
    settle_deadline = time.monotonic() + settle_s
    while time.monotonic() < settle_deadline:
        health_after = sample_health()
        if (
            health_after.recovery_count == baseline.recovery_count
            and health_after.gpu_activity <= max_gpu_activity
            and health_after.orphaned_vid_memory <= baseline.orphaned_vid_memory + MAX_ORPHANED_VRAM_GROWTH
        ):
            break
        time.sleep(1.0)
    else:
        raise RuntimeError(f"GPU did not return to idle after {variant}: {health_after.as_dict()}")
    validate_post_health(baseline, health_after, variant)
    if recovery_jump:
        raise RuntimeError(f"recoveryCount changed during {variant}; all GPU tests stopped")
    if hot_abort:
        raise RuntimeError(f"GPU Activity stayed at or above 90% during {variant}; all GPU tests stopped")
    return {
        "frontend": frontend,
        "variant": variant,
        "rc": 124 if timed_out else process.returncode,
        "timed_out": timed_out,
        "elapsed_s": elapsed,
        "output": output,
        "log": str(log_path),
        "baseline": baseline.as_dict(),
        "after": health_after.as_dict(),
        "samples": [sample.as_dict() for sample in samples],
    }


def self_test() -> int:
    fixture = "\n".join(
        [
            '"recoveryCount"=0',
            '"GPU Activity(%)"=3',
            '"Total Power(W)"=20',
            '"inUseVidMemoryBytes"=100',
            '"orphanedReusableVidMemoryBytes"=0',
            '"recoveryCount"=1',
            '"GPU Activity(%)"=7',
            '"Total Power(W)"=25',
            '"inUseVidMemoryBytes"=200',
            '"orphanedReusableVidMemoryBytes"=4',
        ]
    )
    health = parse_health(fixture)
    assert health.recovery_count == 1
    assert health.gpu_activity == 7
    assert health.total_power == 25
    assert health.in_use_vid_memory == 200
    assert health.orphaned_vid_memory == 4
    try:
        parse_health('"recoveryCount"=0')
    except RuntimeError:
        pass
    else:
        raise AssertionError("missing IOAccelerator fields were accepted")
    for invalid in (
        (float("inf"), 8.0, 1500, 10),
        (float("nan"), 8.0, 1500, 10),
        (8.0, float("inf"), 1500, 10),
        (8.0, 8.0, 8000, 10),
    ):
        try:
            validate_numeric_options(*invalid)
        except ValueError:
            pass
        else:
            raise AssertionError(f"invalid numeric options were accepted: {invalid}")
    validate_numeric_options(8.0, 8.0, 1500, 10)
    baseline = dataclasses.replace(health, recovery_count=0, orphaned_vid_memory=0)
    validate_post_health(baseline, baseline, "self-test")
    post_reboot_baseline = dataclasses.replace(
        baseline, orphaned_vid_memory=2866061312
    )
    validate_post_health(
        post_reboot_baseline,
        dataclasses.replace(
            post_reboot_baseline, orphaned_vid_memory=2866061312 + (32 << 20)
        ),
        "self-test-small-drift",
    )
    try:
        validate_post_health(
            post_reboot_baseline,
            dataclasses.replace(
                post_reboot_baseline, orphaned_vid_memory=2866061312 + (65 << 20)
            ),
            "self-test-growth",
        )
    except RuntimeError:
        pass
    else:
        raise AssertionError("orphaned VRAM growth above tolerance was accepted")
    for changed in (
        dataclasses.replace(baseline, recovery_count=1),
        dataclasses.replace(baseline, orphaned_vid_memory=(65 << 20)),
    ):
        try:
            validate_post_health(baseline, changed, "self-test")
        except RuntimeError:
            pass
        else:
            raise AssertionError("unsafe post-case health was accepted")
    probe_source = PROBE_SOURCE.read_text(encoding="utf-8")
    assert "D3D12CreateDevice(nullptr" not in probe_source
    for token in (
        "EnumAdapters1",
        "desc.DeviceId != 0x73df",
        "desc.DeviceId != 0",
        "matches != 1",
        "AdapterLuid",
    ):
        assert token in probe_source, f"exact-adapter guard is missing: {token}"
    print("passed: parser combines duplicate accelerator records and rejects missing fields")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--frontend", choices=("dxil", "dxbc"), default="dxil")
    parser.add_argument("--variants", choices=("both", "uniform", "divergent"), default="both")
    parser.add_argument("--case-timeout", type=float, default=8.0)
    parser.add_argument("--wait-ms", type=int, default=1500)
    parser.add_argument("--settle-seconds", type=float, default=8.0)
    parser.add_argument("--max-gpu-activity", type=int, default=10)
    parser.add_argument("--compile-only", action="store_true")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        return self_test()
    try:
        validate_numeric_options(
            args.case_timeout, args.settle_seconds, args.wait_ms, args.max_gpu_activity
        )
    except ValueError as exc:
        parser.error(str(exc))

    SUITE_DIR.mkdir(parents=True, exist_ok=True)
    compile_probe()
    if args.compile_only:
        print(f"built: {PROBE_EXE}")
        return 0

    stop_runner_wineserver()
    variants = ("uniform", "divergent") if args.variants == "both" else (args.variants,)
    results: List[Dict[str, object]] = []
    try:
        for variant in variants:
            result = run_case(
                args.frontend,
                variant,
                args.case_timeout,
                args.wait_ms,
                args.max_gpu_activity,
                args.settle_seconds,
            )
            results.append(result)
            status = "TIMEOUT" if result["timed_out"] else ("PASS" if result["rc"] == 0 else "FAIL")
            print(f"[{status}] {variant}: rc={result['rc']} elapsed={result['elapsed_s']}s")
            if result["timed_out"]:
                break
    except Exception as exc:
        results.append({"aborted": str(exc)})
        print(f"ABORT: {exc}", file=sys.stderr)
        return 78
    finally:
        stop_runner_wineserver()
        summary = {
            "probe": str(PROBE_EXE),
            "frontend": args.frontend,
            "max_baseline_orphaned_vram_bytes": MAX_BASELINE_ORPHANED_VRAM,
            "max_orphaned_vram_growth_bytes": MAX_ORPHANED_VRAM_GROWTH,
            "results": results,
        }
        (SUITE_DIR / "summary.json").write_text(
            json.dumps(summary, indent=2), encoding="utf-8"
        )
    return 0 if results and all(result.get("rc") == 0 for result in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
