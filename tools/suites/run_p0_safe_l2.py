#!/usr/bin/env python3
"""Run the approved P0 safe L2 set with a strict AMDGPU recovery circuit breaker."""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import signal
import subprocess
import sys
import time
from typing import Dict, List, Tuple

from run_divergent_shared_barrier import (
    RUNNER,
    RUNNER_TESTS,
    Health,
    residual_wine_processes,
    runner_env,
    sample_health,
    stop_runner_wineserver,
    wait_healthy,
)


REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
SUITE_DIR = REPO_ROOT / "build" / "suites" / "p0-safe-l2"
CASES: List[Tuple[str, str, List[str]]] = [
    ("divergent_uniform", "d3d12_divergent_shared_barrier.exe", ["dxil", "uniform", "1500"]),
    ("divergent_divergent", "d3d12_divergent_shared_barrier.exe", ["dxil", "divergent", "1500"]),
    ("groupsync_dxil", "d3d12_groupsync.exe", ["dxil"]),
    ("void_vs_uav_dxil", "d3d12_void_vs_uav.exe", ["dxil"]),
    ("void_vs_uav_dxbc", "d3d12_void_vs_uav.exe", ["dxbc"]),
    ("indirect_dxil", "d3d12_indirect.exe", ["dxil"]),
    ("indirect_dxbc", "d3d12_indirect.exe", ["dxbc"]),
    ("pipeline_statistics_dxil", "d3d12_pipeline_statistics.exe", ["dxil"]),
    ("pipeline_statistics_dxbc", "d3d12_pipeline_statistics.exe", ["dxbc"]),
]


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


def run_case(
    name: str,
    executable: str,
    arguments: List[str],
    timeout_s: float,
    max_gpu_activity: int,
    settle_s: float,
) -> Dict[str, object]:
    baseline: Health = wait_healthy(10.0, max_gpu_activity)
    residual = residual_wine_processes()
    if residual:
        raise RuntimeError("refusing to run with residual Wine processes: " + " | ".join(residual[:3]))
    path = RUNNER_TESTS / executable
    if not path.is_file():
        raise RuntimeError(f"missing test executable: {path}")

    log_path = SUITE_DIR / f"{name}.log"
    command = [str(RUNNER / "wine" / "bin" / "wineloader"), str(path), *arguments]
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
    started = time.monotonic()
    timed_out = recovery_jump = hot_abort = False
    hot_samples = 0
    samples: List[Dict[str, int]] = []
    while process.poll() is None:
        if time.monotonic() - started > timeout_s:
            timed_out = True
            terminate(process)
            break
        health = sample_health()
        samples.append(health.as_dict())
        if health.recovery_count != baseline.recovery_count:
            recovery_jump = True
            terminate(process)
            break
        hot_samples = hot_samples + 1 if health.gpu_activity >= 95 else 0
        if hot_samples >= 3:
            hot_abort = True
            terminate(process)
            break
        time.sleep(0.5)
    try:
        output, _ = process.communicate(timeout=10)
    except subprocess.TimeoutExpired:
        terminate(process)
        output, _ = process.communicate(timeout=5)
    elapsed = round(time.monotonic() - started, 3)
    log_path.write_text(
        f"CMD: {' '.join(command)}\nRC: {process.returncode}\nTIMEOUT: {timed_out}\n"
        f"RECOVERY_JUMP: {recovery_jump}\nHOT_ABORT: {hot_abort}\n"
        f"ELAPSED_S: {elapsed}\n\n{output}",
        encoding="utf-8",
    )
    if recovery_jump:
        raise RuntimeError(f"recoveryCount changed during {name}")
    if hot_abort:
        raise RuntimeError(f"GPU Activity stayed at or above 95% during {name}")

    after = sample_health()
    deadline = time.monotonic() + settle_s
    while time.monotonic() < deadline:
        after = sample_health()
        if after.recovery_count == baseline.recovery_count and after.gpu_activity <= max_gpu_activity:
            break
        time.sleep(1.0)
    else:
        raise RuntimeError(f"GPU did not return to idle after {name}: {after.as_dict()}")
    stop_runner_wineserver()
    return {
        "name": name,
        "command": command,
        "rc": 124 if timed_out else process.returncode,
        "timed_out": timed_out,
        "elapsed_s": elapsed,
        "output": output,
        "log": str(log_path),
        "baseline": baseline.as_dict(),
        "after": after.as_dict(),
        "samples": samples,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--case-timeout", type=float, default=45.0)
    parser.add_argument("--settle-seconds", type=float, default=8.0)
    parser.add_argument("--max-gpu-activity", type=int, default=10)
    args = parser.parse_args()
    SUITE_DIR.mkdir(parents=True, exist_ok=True)
    stop_runner_wineserver()

    results: List[Dict[str, object]] = []
    try:
        for name, executable, arguments in CASES:
            result = run_case(
                name,
                executable,
                arguments,
                args.case_timeout,
                args.max_gpu_activity,
                args.settle_seconds,
            )
            results.append(result)
            status = "TIMEOUT" if result["timed_out"] else ("PASS" if result["rc"] == 0 else "FAIL")
            print(f"[{status}] {name}: rc={result['rc']} elapsed={result['elapsed_s']}s")
            if result["timed_out"] or result["rc"] != 0:
                break
    except Exception as exc:
        results.append({"aborted": str(exc)})
        print(f"ABORT: {exc}", file=sys.stderr)
        return 78
    finally:
        stop_runner_wineserver()
        (SUITE_DIR / "summary.json").write_text(
            json.dumps({"cases": results}, indent=2), encoding="utf-8"
        )
    return 0 if len(results) == len(CASES) and all(result.get("rc") == 0 for result in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
