#!/usr/bin/env python3
"""Run the approved P0 safe L2 set with a strict AMDGPU recovery circuit breaker."""

from __future__ import annotations

import argparse
import math
import os
import pathlib
import signal
import subprocess
import sys
import time
from typing import Dict, List, Optional, Tuple

from health_evidence import (
    CaseEvidence,
    process_failure,
    self_test as health_evidence_self_test,
    submission_class,
    write_json_atomic,
)
from run_divergent_shared_barrier import (
    RUNNER,
    RUNNER_TESTS,
    Health,
    MAX_BASELINE_ORPHANED_VRAM,
    MAX_ORPHANED_VRAM_GROWTH,
    ensure_no_residual_wine,
    residual_wine_processes,
    runner_env,
    sample_health,
    stop_runner_wineserver,
    validate_post_health,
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
    evidence: CaseEvidence,
) -> Dict[str, object]:
    path = RUNNER_TESTS / executable
    if not path.is_file():
        raise RuntimeError(f"missing test executable: {path}")

    log_path = SUITE_DIR / f"{name}.log"
    command = [str(RUNNER / "wine" / "bin" / "wineloader"), str(path), *arguments]
    evidence.command = command
    started = 0.0
    process: subprocess.Popen[str] | None = None
    output = ""
    timed_out = recovery_jump = hot_abort = False
    hot_samples = 0
    external_hot_samples = 0
    elapsed = 0.0
    status = "ABORT"
    error = None
    try:
        baseline: Health = wait_healthy(
            10.0,
            max_gpu_activity,
            on_sample=lambda health: evidence.record("preflight", health),
        )
        evidence.record("baseline", baseline)
        residual = residual_wine_processes()
        if residual:
            raise RuntimeError(
                "refusing to run with residual Wine processes: "
                + " | ".join(residual[:3])
            )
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
        evidence.case_pid = process.pid
        while process.poll() is None:
            if time.monotonic() - started > timeout_s:
                timed_out = True
                terminate(process)
                break
            remaining = max(0.25, min(3.0, timeout_s - (time.monotonic() - started)))
            health = sample_health(remaining)
            evidence.record("sample", health)
            if health.recovery_count != baseline.recovery_count:
                recovery_jump = True
                terminate(process)
                break
            if health.gpu_activity >= 95:
                if submission_class(health, process.pid) == "external":
                    external_hot_samples += 1
                    evidence.record("external_hot", health)
                    hot_samples = 0
                else:
                    hot_samples += 1
                    if hot_samples >= 3:
                        hot_abort = True
                        terminate(process)
                        break
            else:
                hot_samples = 0
            time.sleep(0.5)
        try:
            output, _ = process.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            terminate(process)
            output, _ = process.communicate(timeout=5)
        stop_runner_wineserver()
        ensure_no_residual_wine(f"after {name}")
        elapsed = round(time.monotonic() - started, 3)
        evidence.set_run_meta(
            rc=124 if timed_out else process.returncode,
            elapsed_s=elapsed,
        )

        after = sample_health()
        evidence.record("after", after)
        if after.recovery_count != baseline.recovery_count:
            raise RuntimeError(f"{name}: recoveryCount did not return to baseline")

        deadline = time.monotonic() + settle_s
        while time.monotonic() < deadline:
            activity_ok = (
                after.gpu_activity <= max_gpu_activity
                or submission_class(after, process.pid) == "external"
            )
            if (
                after.recovery_count == baseline.recovery_count
                and activity_ok
                and after.orphaned_vid_memory
                <= baseline.orphaned_vid_memory + MAX_ORPHANED_VRAM_GROWTH
            ):
                break
            time.sleep(1.0)
            after = sample_health()
            evidence.record("settle", after)
        else:
            raise RuntimeError(
                f"GPU did not return to the attributed idle gate after {name}: "
                f"{after.as_dict()}; "
                f"last_submission_class={submission_class(after, process.pid)}"
            )
        validate_post_health(baseline, after, name)
        failure = process_failure(name, timed_out, process.returncode, timeout_s)
        if failure:
            raise RuntimeError(failure)
        if recovery_jump:
            raise RuntimeError(f"recoveryCount changed during {name}")
        if hot_abort:
            raise RuntimeError(
                f"case-attributed GPU Activity stayed at or above 95% during {name}"
            )
        status = "PASS"
        result = {
            "name": name,
            "command": command,
            "rc": 124 if timed_out else process.returncode,
            "timed_out": timed_out,
            "elapsed_s": elapsed,
            "output": output,
            "log": str(log_path),
            "external_hot_samples": external_hot_samples,
        }
        return result
    except Exception as exc:
        error = str(exc)
        if process is not None:
            terminate(process)
        raise
    finally:
        if not elapsed and started:
            elapsed = round(time.monotonic() - started, 3)
        evidence.finish(
            status,
            rc=124 if timed_out else (process.returncode if process else None),
            elapsed_s=elapsed,
            error=error,
            output=output,
            text_log_path=log_path,
        )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--case-timeout", type=float, default=45.0)
    parser.add_argument("--settle-seconds", type=float, default=8.0)
    parser.add_argument("--max-gpu-activity", type=int, default=10)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        health_evidence_self_test()
        blacklisted = {
            "d3d12_raster.exe",
            "d3d12_raster_samples.exe",
            "d3d12_indirect_extras.exe",
            "d3d12_statistics_heap.exe",
            "d3d12_indirect_many.exe",
        }
        assert not any(executable in blacklisted for _, executable, _ in CASES)
        print("passed: shared health evidence and safe L2 case list")
        return 0
    if not math.isfinite(args.case_timeout) or not 0.1 <= args.case_timeout <= 60.0:
        parser.error("--case-timeout must be finite and between 0.1 and 60 seconds")
    if not math.isfinite(args.settle_seconds) or not 0.0 <= args.settle_seconds <= 60.0:
        parser.error("--settle-seconds must be finite and between 0 and 60 seconds")
    if not 0 <= args.max_gpu_activity <= 100:
        parser.error("--max-gpu-activity must be between 0 and 100")
    SUITE_DIR.mkdir(parents=True, exist_ok=True)
    stop_runner_wineserver()

    results: List[Dict[str, object]] = []
    current_evidence: Optional[CaseEvidence] = None
    try:
        for name, executable, arguments in CASES:
            current_evidence = CaseEvidence(
                name,
                (),
                SUITE_DIR / f"{name}.health.jsonl",
                SUITE_DIR / f"{name}.case.json",
            )
            result = run_case(
                name,
                executable,
                arguments,
                args.case_timeout,
                args.max_gpu_activity,
                args.settle_seconds,
                current_evidence,
            )
            result["evidence"] = current_evidence.snapshot()
            results.append(result)
            current_evidence = None
            status = "TIMEOUT" if result["timed_out"] else ("PASS" if result["rc"] == 0 else "FAIL")
            print(f"[{status}] {name}: rc={result['rc']} elapsed={result['elapsed_s']}s")
            if result["timed_out"] or result["rc"] != 0:
                break
    except Exception as exc:
        aborted: Dict[str, object] = {"aborted": str(exc)}
        if current_evidence is not None:
            current_evidence.finish("ABORT", error=str(exc))
            aborted["evidence"] = current_evidence.snapshot()
        results.append(aborted)
        print(f"ABORT: {exc}", file=sys.stderr)
        return 78
    finally:
        stop_runner_wineserver()
        write_json_atomic(
            SUITE_DIR / "summary.json",
            {
                "max_baseline_orphaned_vram_bytes": MAX_BASELINE_ORPHANED_VRAM,
                "max_orphaned_vram_growth_bytes": MAX_ORPHANED_VRAM_GROWTH,
                "cases": results,
            },
        )
    return 0 if len(results) == len(CASES) and all(result.get("rc") == 0 for result in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
