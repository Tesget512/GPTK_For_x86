#!/usr/bin/env python3
"""Safe serial runner & cross-builder for vkd3d-proton D3D12 conformance tests on x86_64 macOS Metal 3.

Features:
- Cross-compiles refs/vkd3d-proton/tests/d3d12*.c into build/suites/vkd3d-conformance/d3d12.exe
  using toolchains/llvm-mingw without touching engine/mullion or refs/vkd3d-proton.
- Verifies (and optionally syncs) build/runner DLLs + winemetal.so against build/runtime.
- Executes selected modules or test names strictly single-process serially (1 test per Wine
  process via VKD3D_TEST_MATCH=<name>) with per-test timeout (default 30s) and process-group cleanup.
- Applies a default safety skip list for known high-risk RX 6750 GRE hang/stress categories.
- Passively records GPU Activity(%) / orphanedReusableVidMemoryBytes / Total Power(W) and enforces
  a hardware circuit breaker ONLY on IOAccelerator recoveryCount growth.
- Emits an RX 6750 GRE baseline JSON matching engine/mullion/tests/conformance/vkd3d-proton-d3d12.json
  format and automatically generates a diff against the Apple Silicon baseline.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import health_evidence  # noqa: E402

VKD3D_PROTON_DIR = REPO_ROOT / "refs" / "vkd3d-proton"
TOOLCHAIN_BIN = REPO_ROOT / "toolchains" / "llvm-mingw-20260908-ucrt-macos-universal" / "bin"
RUNTIME_DIR = REPO_ROOT / "build" / "runtime"
RUNNER_DIR = REPO_ROOT / "build" / "runner"
SUITE_DIR = REPO_ROOT / "build" / "suites" / "vkd3d-conformance"
APPLE_BASELINE_JSON = REPO_ROOT / "engine" / "mullion" / "tests" / "conformance" / "vkd3d-proton-d3d12.json"
DEFAULT_BASELINE_OUT = SCRIPT_DIR / "baselines" / "vkd3d-proton-d3d12-rx6750gre.json"

SYS_PATH = "/usr/bin:/bin:/usr/sbin:/sbin"

# Verdict regexes mirrored from engine/mullion/tests/conformance.py & run.py
COUNTS_RE = re.compile(r"(\d+) tests executed \(.*?(\d+) failures?.*?(\d+) skipped")
SKIPPED_RE = re.compile(r"^\S+?:\d+:.*?Tests? skipped: (.*)$", re.M)
FAILED_RE = re.compile(r"^\S+?:\d+:.*?Test failed:.*$", re.M)
ASSERTION_RE = re.compile(r"Assertion failed: (.*)")
FAULT_RE = re.compile(r"unhandled exception \w+ at ([0-9A-Fa-f]+)|Unhandled .* at address ([0-9A-Fa-f]+)")
GPU_FAULTS = (
    "Device error",
    "failed assertion",
    "Invalid Metal usage",
    "message sent to deallocated instance",
)

# High-risk modules and test patterns skipped by default on RX 6750 GRE
HIGH_RISK_MODULES = frozenset({
    "d3d12_mesh_shader.c",
    "d3d12_geometry_shader.c",
    "d3d12_tessellation.c",
    "d3d12_sparse.c",
    "d3d12_raytracing.c",
    "d3d12_workgraphs.c",
    "d3d12_streamout.c",
})

HIGH_RISK_TEST_PATTERNS: Tuple[Tuple[str, str], ...] = (
    ("stress", "heavy stress test"),
    ("multithread", "multi-threaded contention test"),
    ("multi_thread", "multi-threaded contention test"),
    ("mesh_shader", "mesh shader pipeline"),
    ("mesh_group", "mesh group pipeline"),
    ("amplification_shader", "amplification/mesh shader pipeline"),
    ("geometry_shader", "geometry shader emulation"),
    ("tessellat", "tessellation pipeline"),
    ("sparse", "sparse/tiled resource"),
    ("tiled", "sparse/tiled resource"),
    ("copy_block_spam", "heavy copy spam stress"),
)

HIGH_RISK_EXACT_TESTS: Dict[str, str] = {
    "test_large_heap": "6 GiB heap + UpdateTileMappings (sparse/tiled + heavy VRAM)",
    "test_primitive_id_read_tess_geom": "tessellation + geometry shader draw pipeline (abbreviated tess_geom)",
}

RUNTIME_DLL_NAMES = (
    "d3d10core.dll",
    "d3d11.dll",
    "d3d12.dll",
    "d3d12core.dll",
    "dxgi.dll",
    "nvapi64.dll",
    "nvngx.dll",
    "winemetal.dll",
)


def now_iso() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def ensure_runner_runtime_synced(sync_if_mismatch: bool = True) -> Dict[str, str]:
    """Verify build/runner matches build/runtime; sync from build/runtime if requested."""
    src_so = RUNTIME_DIR / "x86_64-unix" / "winemetal.so"
    dst_so = RUNNER_DIR / "wine" / "lib" / "wine" / "x86_64-unix" / "winemetal.so"
    if not src_so.is_file():
        raise FileNotFoundError(f"Missing runtime winemetal.so: {src_so}")

    mismatches: List[str] = []
    hashes: Dict[str, str] = {}

    src_so_hash = sha256_file(src_so)
    hashes["x86_64-unix/winemetal.so"] = src_so_hash
    if not dst_so.is_file() or sha256_file(dst_so) != src_so_hash:
        mismatches.append("winemetal.so")

    for dll in RUNTIME_DLL_NAMES:
        src_dll = RUNTIME_DIR / "x86_64-windows" / dll
        if not src_dll.is_file():
            raise FileNotFoundError(f"Missing runtime DLL: {src_dll}")
        src_hash = sha256_file(src_dll)
        hashes[f"x86_64-windows/{dll}"] = src_hash
        for dst_dll in (
            RUNNER_DIR / "wine" / "lib" / "wine" / "x86_64-windows" / dll,
            RUNNER_DIR / "prefix" / "drive_c" / "windows" / "system32" / dll,
        ):
            if not dst_dll.is_file() or sha256_file(dst_dll) != src_hash:
                mismatches.append(f"{dll} ({dst_dll.parent.name})")

    if mismatches:
        if not sync_if_mismatch:
            raise RuntimeError(
                "build/runner runtime out of sync with build/runtime: " + ", ".join(mismatches)
            )
        print(
            f"[sync] Syncing {len(mismatches)} mismatched runtime file(s) from {RUNTIME_DIR} -> {RUNNER_DIR}",
            flush=True,
        )
        dst_so.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_so, dst_so)
        subprocess.run(
            ["/usr/bin/codesign", "--force", "-s", "-", str(dst_so)],
            env={"PATH": SYS_PATH},
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True,
        )
        for dll in RUNTIME_DLL_NAMES:
            src_dll = RUNTIME_DIR / "x86_64-windows" / dll
            for dst_dll in (
                RUNNER_DIR / "wine" / "lib" / "wine" / "x86_64-windows" / dll,
                RUNNER_DIR / "prefix" / "drive_c" / "windows" / "system32" / dll,
            ):
                dst_dll.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_dll, dst_dll)
        # Re-check DLL hashes (winemetal.so hash may change slightly after codesign if adhoc re-signed)
        for dll in RUNTIME_DLL_NAMES:
            expected = hashes[f"x86_64-windows/{dll}"]
            for dst_dll in (
                RUNNER_DIR / "wine" / "lib" / "wine" / "x86_64-windows" / dll,
                RUNNER_DIR / "prefix" / "drive_c" / "windows" / "system32" / dll,
            ):
                actual = sha256_file(dst_dll)
                if actual != expected:
                    raise RuntimeError(f"Post-sync hash mismatch for {dst_dll}: {actual} != {expected}")
        hashes["runner/winemetal.so"] = sha256_file(dst_so)
    else:
        hashes["runner/winemetal.so"] = sha256_file(dst_so)

    return hashes


def _parse_meson_list(path: Path, var_name: str) -> List[str]:
    m = re.search(rf"{re.escape(var_name)}\s*=\s*\[(.*?)\]", path.read_text(encoding="utf-8"), re.S)
    if not m:
        raise RuntimeError(f"Could not find {var_name} in {path}")
    return re.findall(r"'([^']+)'", m.group(1))


def _run_compile_batch(commands: Sequence[Sequence[str]], env: Dict[str, str], jobs: int = 8) -> None:
    def one(cmd: Sequence[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(cmd, env=env, capture_output=True, text=True)

    with ThreadPoolExecutor(max_workers=jobs) as pool:
        for done in pool.map(one, commands):
            if done.returncode != 0:
                raise RuntimeError(
                    f"Command failed (rc={done.returncode}): {' '.join(map(str, done.args))}\n"
                    f"{done.stdout}\n{done.stderr}"
                )


def build_d3d12_exe(rebuild: bool = False) -> Path:
    """Cross-compile refs/vkd3d-proton/tests/d3d12*.c into build/suites/vkd3d-conformance/d3d12.exe."""
    exe = SUITE_DIR / "d3d12.exe"
    if exe.is_file() and not rebuild:
        return exe

    if not VKD3D_PROTON_DIR.is_dir():
        raise FileNotFoundError(f"Missing vkd3d-proton checkout: {VKD3D_PROTON_DIR}")
    vk_headers = VKD3D_PROTON_DIR / "khronos" / "Vulkan-Headers" / "include"
    if not vk_headers.is_dir():
        raise FileNotFoundError(f"Missing Vulkan-Headers submodule: {vk_headers}")

    cc = TOOLCHAIN_BIN / "x86_64-w64-mingw32-gcc"
    widl = TOOLCHAIN_BIN / "x86_64-w64-mingw32-widl"
    if not cc.is_file() or not widl.is_file():
        raise FileNotFoundError(f"Missing llvm-mingw compiler/widl in {TOOLCHAIN_BIN}")

    inc_out = SUITE_DIR / "include"
    obj_out = SUITE_DIR / "obj"
    if rebuild:
        shutil.rmtree(inc_out, ignore_errors=True)
        shutil.rmtree(obj_out, ignore_errors=True)
        exe.unlink(missing_ok=True)
    inc_out.mkdir(parents=True, exist_ok=True)
    obj_out.mkdir(parents=True, exist_ok=True)

    build_env = os.environ.copy()
    build_env["PATH"] = f"{TOOLCHAIN_BIN}:{SYS_PATH}"

    t0 = time.monotonic()
    idls = _parse_meson_list(VKD3D_PROTON_DIR / "include" / "meson.build", "vkd3d_idl")
    print(f"[build] Generating {len(idls)} IDL headers with widl...", flush=True)
    idl_cmds = [
        [str(widl), "-h", "-o", str(inc_out / f"{Path(idl).stem}.h"), str(VKD3D_PROTON_DIR / "include" / idl)]
        for idl in idls
    ]
    _run_compile_batch(idl_cmds, build_env, jobs=8)

    test_srcs = [
        VKD3D_PROTON_DIR / "tests" / name
        for name in _parse_meson_list(VKD3D_PROTON_DIR / "tests" / "meson.build", "d3d12_test_src")
    ]
    sources = [
        *test_srcs,
        VKD3D_PROTON_DIR / "tests" / "d3d12_test_utils.c",
        *sorted((VKD3D_PROTON_DIR / "libs" / "vkd3d-common").glob("*.c")),
    ]

    ver_m = re.search(r"version\s*:\s*'([\d.]+)'", (VKD3D_PROTON_DIR / "meson.build").read_text(encoding="utf-8"))
    version = ver_m.group(1) if ver_m else "0.0"

    flags = [
        "-D_GNU_SOURCE",
        "-D_WIN32_WINNT=0x600",
        "-DVKD3D_NO_TRACE_MESSAGES",
        f'-DPACKAGE_VERSION="{version}"',
        "-msse2",
        "-O1",
        "-g",
        "-w",
    ]
    includes = [
        inc_out,
        VKD3D_PROTON_DIR / "include",
        VKD3D_PROTON_DIR / "include" / "private",
        VKD3D_PROTON_DIR / "tests",
        vk_headers,
    ]
    inc_flags = [f"-I{p}" for p in includes]

    compiled: List[Path] = []
    compile_cmds: List[List[str]] = []
    for src in sources:
        rel_tag = f"{src.parent.name}_{src.stem}.o"
        obj = obj_out / rel_tag
        compiled.append(obj)
        compile_cmds.append([str(cc), "-c", "-o", str(obj), str(src), *flags, *inc_flags])

    print(f"[build] Cross-compiling {len(compile_cmds)} C translation units...", flush=True)
    _run_compile_batch(compile_cmds, build_env, jobs=8)

    libs = ("d3d12", "dxgi", "version", "pathcch", "psapi", "ntdll")
    link_cmd = [str(cc), "-o", str(exe), *(str(o) for o in compiled), *(f"-l{lib}" for lib in libs), "-static"]
    print(f"[build] Linking {exe}...", flush=True)
    _run_compile_batch([link_cmd], build_env, jobs=1)

    dt = round(time.monotonic() - t0, 2)
    print(f"[build] Built {exe} ({exe.stat().st_size:,} bytes) in {dt}s", flush=True)
    return exe


def make_wine_env(extra: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    cache_dir = SUITE_DIR / "shader-cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env.update({
        "WINEPREFIX": str(RUNNER_DIR / "prefix"),
        "DYLD_FALLBACK_LIBRARY_PATH": f"{RUNNER_DIR}/wine/lib64:{RUNNER_DIR}/wine/lib:/usr/lib",
        "HOME": str(RUNNER_DIR / "home"),
        "TMPDIR": str(RUNNER_DIR / "tmp"),
        "WINEDLLOVERRIDES": "d3d12,d3d12core,dxgi,winemetal,d3d11,d3d10core=b;dxcompiler,dxil,d3dcompiler_47=n",
        "MULLION_SHADER_CACHE_PATH": str(cache_dir),
        "MULLION_LOG_LEVEL": "warn",
        "VKD3D_TEST_PLATFORM": "windows",
        "WINEDEBUG": "-all",
    })
    env.pop("MTL_DEBUG_LAYER", None)
    env.pop("MULLION_LOG_PATH", None)
    if extra:
        env.update(extra)
    return env


def kill_runner_wineserver() -> None:
    """Stop ONLY the isolated build/runner wineserver (never touch external/Port86 wineservers)."""
    ws = RUNNER_DIR / "wine" / "bin" / "wineserver"
    if not ws.is_file():
        return
    try:
        subprocess.run(
            [str(ws), "-k"],
            env=make_wine_env(),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=15,
            check=False,
        )
    except Exception:
        pass


def check_runner_residual_processes() -> List[str]:
    """Return any live processes belonging specifically to build/runner or d3d12.exe."""
    proc = subprocess.run(
        ["/bin/ps", "ax", "-o", "pid=,ppid=,stat=,command="],
        env={"PATH": SYS_PATH},
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )
    runner_str = str(RUNNER_DIR)
    suite_str = str(SUITE_DIR)
    hits: List[str] = []
    for line in proc.stdout.splitlines():
        if runner_str in line or suite_str in line or "d3d12.exe" in line:
            if "run_vkd3d_conformance.py" in line:
                continue
            hits.append(line.strip())
    return hits


def list_exe_tests(exe: Path) -> List[str]:
    wineloader = RUNNER_DIR / "wine" / "bin" / "wineloader"
    proc = subprocess.run(
        [str(wineloader), str(exe), "--list-tests"],
        env=make_wine_env(),
        capture_output=True,
        text=True,
        errors="replace",
        timeout=60,
        check=True,
    )
    return [tok for tok in proc.stdout.split() if tok.startswith("test_")]


def build_module_test_map() -> Tuple[Dict[str, List[str]], Dict[str, str]]:
    """Map each d3d12*.c module to its declared test_* functions (in source order) and reverse map."""
    tests_dir = VKD3D_PROTON_DIR / "tests"
    declared = set(re.findall(r"decl_test\((test_\w+)\)", (tests_dir / "d3d12_tests.h").read_text(encoding="utf-8")))
    srcs = _parse_meson_list(tests_dir / "meson.build", "d3d12_test_src")
    mod_to_tests: Dict[str, List[str]] = {}
    test_to_mod: Dict[str, str] = {}
    for name in srcs:
        path = tests_dir / name
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        defs = [d for d in re.findall(r"^void\s+(test_\w+)\s*\(\s*void\s*\)", text, re.M) if d in declared]
        mod_to_tests[name] = defs
        for d in defs:
            test_to_mod[d] = name
    return mod_to_tests, test_to_mod


def safety_skip_reason(module: str, test_name: str, extra_skips: Sequence[str]) -> Optional[str]:
    if test_name in extra_skips:
        return "explicit --skip"
    if module in HIGH_RISK_MODULES:
        return f"high-risk module ({module})"
    if test_name in HIGH_RISK_EXACT_TESTS:
        return HIGH_RISK_EXACT_TESTS[test_name]
    lower = test_name.lower()
    for pat, reason in HIGH_RISK_TEST_PATTERNS:
        if pat in lower:
            return f"high-risk pattern '{pat}' ({reason})"
    return None


def classify_verdict(status: Optional[int], text: str) -> Dict[str, Any]:
    """Produce a conformance.py-compatible entry dict {verdict, at?, skipped?, failed?, first?}."""
    counts = COUNTS_RE.findall(text)
    gpu_fault_lines = [line.strip() for line in text.splitlines() if any(tok in line for tok in GPU_FAULTS)]

    if status is None:
        word = "timeout"
    elif not counts:
        word = "crashed"
    else:
        executed, failures, skipped_cnt = map(int, counts[-1])
        if failures or status != 0:
            word = "failed" if failures else "crashed"
        elif gpu_fault_lines:
            word = "faulted"
        elif executed == 0:
            word = "skipped"
        elif skipped_cnt > 0:
            word = "partly"
        else:
            word = "passed"

    at = ""
    if word == "timeout":
        at = gpu_fault_lines[0] if gpu_fault_lines else "timeout"
    elif word == "crashed":
        assertion = ASSERTION_RE.search(text)
        fault = FAULT_RE.search(text)
        if assertion:
            at = f"assertion: {assertion.group(1).strip()}"
        elif fault:
            at = f"exception at 0x{fault.group(1) or fault.group(2)}"
        elif gpu_fault_lines:
            at = gpu_fault_lines[0]
        else:
            at = f"exit status {status}"
    elif word == "faulted":
        at = gpu_fault_lines[0]

    failed_lines = FAILED_RE.findall(text)
    skipped_reasons = sorted(set(SKIPPED_RE.findall(text)))

    entry: Dict[str, Any] = {
        "verdict": word,
        "at": at,
        "skipped": skipped_reasons,
        "failed": len(failed_lines),
        "first": failed_lines[0] if failed_lines else "",
    }
    return {k: v for k, v in entry.items() if v}


def run_single_test(exe: Path, test_name: str, timeout_s: float, log_path: Path) -> Tuple[Optional[int], str, float]:
    """Run one test in an isolated process group with strict timeout and cleanup."""
    wineloader = RUNNER_DIR / "wine" / "bin" / "wineloader"
    env = make_wine_env({"VKD3D_TEST_MATCH": test_name})
    log_path.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.monotonic()
    status: Optional[int] = None
    with log_path.open("wb") as out_fh:
        proc = subprocess.Popen(
            [str(wineloader), str(exe)],
            cwd=str(SUITE_DIR),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=out_fh,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        try:
            status = proc.wait(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            status = None
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                proc.wait(timeout=2.0)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                try:
                    proc.wait(timeout=5.0)
                except subprocess.TimeoutExpired:
                    pass
        finally:
            if proc.poll() is None:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                try:
                    proc.wait(timeout=5.0)
                except subprocess.TimeoutExpired:
                    pass

    dt = round(time.monotonic() - t0, 3)
    text = log_path.read_text(encoding="utf-8", errors="replace")
    return status, text, dt


def compute_apple_diff(
    rx_results: Dict[str, Dict[str, Any]],
    apple_baseline: Dict[str, Dict[str, Any]],
    test_to_mod: Dict[str, str],
) -> Dict[str, Any]:
    non_uma_amd_only: List[Dict[str, Any]] = []
    shared_failures: List[Dict[str, Any]] = []
    amd_better: List[Dict[str, Any]] = []
    skip_diffs: List[Dict[str, Any]] = []
    unrecorded_in_apple: List[Dict[str, Any]] = []
    safety_skipped: List[Dict[str, Any]] = []

    bad_verdicts = {"failed", "crashed", "timeout", "faulted"}
    good_verdicts = {"passed", "partly"}

    for name in sorted(rx_results.keys()):
        rx = rx_results[name]
        rx_v = rx.get("verdict", "")
        skips = rx.get("skipped", [])
        mod = test_to_mod.get(name, "unknown")

        if rx_v == "skipped" and any(s.startswith("safety-skip:") for s in skips):
            safety_skipped.append({
                "test": name,
                "module": mod,
                "reason": skips[0],
                "apple_verdict": apple_baseline.get(name, {}).get("verdict", "unrecorded"),
            })
            continue

        if name not in apple_baseline:
            unrecorded_in_apple.append({
                "test": name,
                "module": mod,
                "rx_verdict": rx_v,
                "rx_first": rx.get("first", ""),
                "rx_at": rx.get("at", ""),
            })
            continue

        ap = apple_baseline[name]
        ap_v = ap.get("verdict", "")

        if ap_v in good_verdicts and rx_v in bad_verdicts:
            non_uma_amd_only.append({
                "test": name,
                "module": mod,
                "apple_verdict": ap_v,
                "rx_verdict": rx_v,
                "rx_failed": rx.get("failed", 0),
                "rx_first": rx.get("first", ""),
                "rx_at": rx.get("at", ""),
            })
        elif ap_v in bad_verdicts and rx_v in bad_verdicts:
            shared_failures.append({
                "test": name,
                "module": mod,
                "apple_verdict": ap_v,
                "apple_first": ap.get("first", ""),
                "apple_at": ap.get("at", ""),
                "rx_verdict": rx_v,
                "rx_failed": rx.get("failed", 0),
                "rx_first": rx.get("first", ""),
                "rx_at": rx.get("at", ""),
            })
        elif ap_v in bad_verdicts and rx_v in good_verdicts:
            amd_better.append({
                "test": name,
                "module": mod,
                "apple_verdict": ap_v,
                "rx_verdict": rx_v,
            })
        elif (ap_v, ap.get("skipped", [])) != (rx_v, skips):
            skip_diffs.append({
                "test": name,
                "module": mod,
                "apple_verdict": ap_v,
                "apple_skipped": ap.get("skipped", []),
                "rx_verdict": rx_v,
                "rx_skipped": skips,
            })

    return {
        "counts": {
            "total_in_baseline": len(rx_results),
            "non_uma_amd_only_failures": len(non_uma_amd_only),
            "shared_failures": len(shared_failures),
            "amd_better": len(amd_better),
            "skip_diffs": len(skip_diffs),
            "unrecorded_in_apple": len(unrecorded_in_apple),
            "safety_skipped": len(safety_skipped),
        },
        "non_uma_amd_only_failures": non_uma_amd_only,
        "shared_failures": shared_failures,
        "amd_better": amd_better,
        "skip_diffs": skip_diffs,
        "unrecorded_in_apple": unrecorded_in_apple,
        "safety_skipped": safety_skipped,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-only", action="store_true", help="Only cross-compile d3d12.exe and verify --list-tests")
    parser.add_argument("--rebuild", action="store_true", help="Force clean rebuild of d3d12.exe")
    parser.add_argument("--no-sync-runner", action="store_true", help="Fail instead of auto-syncing build/runner from build/runtime")
    parser.add_argument("--modules", nargs="+", default=[], help="vkd3d-proton test modules to run (e.g. d3d12_sync.c d3d12_copy.c)")
    parser.add_argument("--tests", nargs="+", default=[], help="Explicit test_* names to run")
    parser.add_argument("--skip", nargs="+", default=[], help="Extra test_* names to skip")
    parser.add_argument("--no-safety-skip", action="store_true", help="Disable default high-risk safety skip list (use with caution)")
    parser.add_argument("--timeout", type=float, default=30.0, help="Per-test timeout in seconds (default: 30)")
    parser.add_argument("--health-interval", type=int, default=20, help="Check recoveryCount every N executed tests (default: 20)")
    parser.add_argument("--baseline-out", type=Path, default=DEFAULT_BASELINE_OUT, help="Path for RX 6750 GRE conformance JSON")
    parser.add_argument("--merge", action="store_true", help="Merge results into existing --baseline-out JSON instead of overwriting")
    parser.add_argument("--run-tag", default="default", help="Tag for summary/diff output under build/suites/vkd3d-conformance/results/")
    parser.add_argument("--diff-only", action="store_true", help="Skip execution and regenerate Apple Silicon diff from --baseline-out")
    args = parser.parse_args()

    mod_to_tests, test_to_mod = build_module_test_map()
    apple_baseline = json.loads(APPLE_BASELINE_JSON.read_text(encoding="utf-8")) if APPLE_BASELINE_JSON.is_file() else {}

    if args.diff_only:
        rx_data = json.loads(args.baseline_out.read_text(encoding="utf-8"))
        diff = compute_apple_diff(rx_data, apple_baseline, test_to_mod)
        diff_path = SUITE_DIR / "results" / f"{args.run_tag}_apple_diff.json"
        health_evidence.write_json_atomic(diff_path, diff)
        print(json.dumps(diff["counts"], indent=2))
        print(f"Diff written to {diff_path}")
        return 0

    runtime_hashes = ensure_runner_runtime_synced(sync_if_mismatch=not args.no_sync_runner)
    exe = build_d3d12_exe(rebuild=args.rebuild)

    if args.build_only:
        listed = list_exe_tests(exe)
        kill_runner_wineserver()
        residual = check_runner_residual_processes()
        print(f"[build-only] d3d12.exe --list-tests returned {len(listed)} tests; residual={residual or 'NONE'}")
        return 0

    if not args.modules and not args.tests:
        parser.error("Specify --modules and/or --tests (or --build-only / --diff-only)")

    # Build ordered execution plan: List[(module, test_name)]
    listed_set = set(list_exe_tests(exe))
    plan: List[Tuple[str, str]] = []
    seen = set()

    for mod in args.modules:
        mod_name = mod if mod.endswith(".c") else f"{mod}.c"
        if mod_name not in mod_to_tests:
            raise SystemExit(f"Unknown module: {mod_name}")
        for t in mod_to_tests[mod_name]:
            if t in listed_set and t not in seen:
                plan.append((mod_name, t))
                seen.add(t)

    for t in args.tests:
        if t not in listed_set:
            raise SystemExit(f"Unknown test in d3d12.exe: {t}")
        if t not in seen:
            plan.append((test_to_mod.get(t, "unknown"), t))
            seen.add(t)

    # Load existing baseline if --merge
    baseline_data: Dict[str, Dict[str, Any]] = {}
    if args.merge and args.baseline_out.is_file():
        baseline_data = json.loads(args.baseline_out.read_text(encoding="utf-8"))

    results_dir = SUITE_DIR / "results"
    logs_dir = SUITE_DIR / "logs"
    results_dir.mkdir(parents=True, exist_ok=True)
    logs_dir.mkdir(parents=True, exist_ok=True)

    # Start clean on build/runner wineserver and sample initial GPU health
    kill_runner_wineserver()
    start_health = health_evidence.sample_health()
    initial_recovery = start_health.recovery_count
    print(
        f"[start] tag={args.run_tag} planned={len(plan)} timeout={args.timeout}s "
        f"recoveryCount={start_health.recovery_count} gpuActivity={start_health.gpu_activity}% "
        f"orphanedVRAM={start_health.orphaned_vid_memory}",
        flush=True,
    )

    module_stats: Dict[str, Dict[str, Any]] = {}
    health_samples: List[Dict[str, Any]] = [{"event": "batch_start", **start_health.as_dict()}]
    executed_since_check = 0
    tripped_breaker: Optional[Dict[str, Any]] = None
    dynamic_skip_list: List[Dict[str, str]] = []

    def check_health(event: str, last_test: str = "") -> bool:
        nonlocal tripped_breaker
        h = health_evidence.sample_health()
        rec = {"event": event, "last_test": last_test, **h.as_dict()}
        health_samples.append(rec)
        print(
            f"[health:{event}] recoveryCount={h.recovery_count} (base={initial_recovery}) "
            f"gpuActivity={h.gpu_activity}% orphanedVRAM={h.orphaned_vid_memory}",
            flush=True,
        )
        if h.recovery_count > initial_recovery:
            tripped_breaker = {
                "event": event,
                "trigger_test": last_test,
                "initial_recovery_count": initial_recovery,
                "observed_recovery_count": h.recovery_count,
                "sampled_at": h.sampled_at,
            }
            print(
                f"[CIRCUIT BREAKER TRIPPED] recoveryCount increased {initial_recovery} -> {h.recovery_count} "
                f"after test '{last_test}'! Halting immediately without retry.",
                flush=True,
            )
            return False
        return True

    def ensure_mod_stat(mod: str) -> Dict[str, Any]:
        if mod not in module_stats:
            module_stats[mod] = {
                "module": mod,
                "total": 0,
                "passed": 0,
                "partly": 0,
                "failed": 0,
                "crashed": 0,
                "timeout": 0,
                "faulted": 0,
                "skipped": 0,
                "safety_skipped": 0,
                "elapsed_s": 0.0,
                "pre_health": None,
                "post_health": None,
            }
        return module_stats[mod]

    current_mod: Optional[str] = None
    batch_results: Dict[str, Dict[str, Any]] = {}
    t_batch0 = time.monotonic()

    try:
        for idx, (mod, test_name) in enumerate(plan, start=1):
            if mod != current_mod:
                if current_mod is not None:
                    # End of previous module: sample health and check circuit breaker
                    if not check_health(f"module_end:{current_mod}", last_test=plan[idx - 2][1]):
                        break
                    module_stats[current_mod]["post_health"] = health_samples[-1]
                    executed_since_check = 0
                current_mod = mod
                st_cur = ensure_mod_stat(mod)
                st_cur["pre_health"] = health_samples[-1]
                print(f"\n=== Module: {mod} ===", flush=True)

            st = ensure_mod_stat(mod)
            st["total"] += 1

            skip_reason = None if args.no_safety_skip else safety_skip_reason(mod, test_name, args.skip)
            if skip_reason is None and test_name in args.skip:
                skip_reason = "explicit --skip"

            if skip_reason is not None:
                entry = {"verdict": "skipped", "skipped": [f"safety-skip: {skip_reason}"]}
                batch_results[test_name] = entry
                baseline_data[test_name] = entry
                st["skipped"] += 1
                st["safety_skipped"] += 1
                print(f"  [{idx:3}/{len(plan)}] {test_name:52} SKIPPED ({skip_reason})", flush=True)
                continue

            log_path = logs_dir / mod / f"{test_name}.log"
            status, text, dt = run_single_test(exe, test_name, args.timeout, log_path)
            entry = classify_verdict(status, text)
            verdict = entry["verdict"]

            batch_results[test_name] = entry
            baseline_data[test_name] = entry
            st[verdict] = st.get(verdict, 0) + 1
            st["elapsed_s"] = round(st["elapsed_s"] + dt, 3)

            ap_v = apple_baseline.get(test_name, {}).get("verdict", "-")
            extra_msg = entry.get("first") or entry.get("at") or ""
            if len(extra_msg) > 100:
                extra_msg = extra_msg[:97] + "..."
            print(
                f"  [{idx:3}/{len(plan)}] {test_name:52} {verdict:8} (apple={ap_v:7}) {dt:5.2f}s  {extra_msg}",
                flush=True,
            )

            executed_since_check += 1
            if verdict in ("timeout", "crashed", "faulted"):
                dynamic_skip_list.append({
                    "test": test_name,
                    "module": mod,
                    "verdict": verdict,
                    "detail": entry.get("at", "") or entry.get("first", ""),
                })
                # Kill isolated wineserver after timeout/crash to ensure clean state for next test
                kill_runner_wineserver()
                if not check_health(f"anomaly:{verdict}", last_test=test_name):
                    break
                executed_since_check = 0
            elif args.health_interval > 0 and executed_since_check >= args.health_interval:
                if not check_health(f"interval:{executed_since_check}", last_test=test_name):
                    break
                executed_since_check = 0

        if current_mod is not None and tripped_breaker is None:
            check_health(f"module_end:{current_mod}", last_test=plan[-1][1])
            module_stats[current_mod]["post_health"] = health_samples[-1]
    finally:
        kill_runner_wineserver()

    residual = check_runner_residual_processes()
    end_health = health_evidence.sample_health()
    health_samples.append({"event": "batch_end", **end_health.as_dict()})

    # Atomically persist baseline JSON (exact vkd3d-proton-d3d12.json format)
    sorted_baseline = dict(sorted(baseline_data.items()))
    args.baseline_out.parent.mkdir(parents=True, exist_ok=True)
    tmp_out = args.baseline_out.with_suffix(".json.tmp")
    tmp_out.write_text(json.dumps(sorted_baseline, indent=1) + "\n", encoding="utf-8")
    tmp_out.replace(args.baseline_out)

    diff = compute_apple_diff(sorted_baseline, apple_baseline, test_to_mod)
    batch_diff = compute_apple_diff(batch_results, apple_baseline, test_to_mod)

    summary = {
        "run_tag": args.run_tag,
        "timestamp": now_iso(),
        "elapsed_s": round(time.monotonic() - t_batch0, 2),
        "vkd3d_proton_commit": subprocess.check_output(
            ["git", "-C", str(VKD3D_PROTON_DIR), "rev-parse", "--short", "HEAD"], text=True
        ).strip(),
        "mullion_commit": subprocess.check_output(
            ["git", "-C", str(REPO_ROOT / "engine" / "mullion"), "rev-parse", "--short", "HEAD"], text=True
        ).strip(),
        "runtime_hashes": runtime_hashes,
        "modules_requested": args.modules,
        "tests_planned": len(plan),
        "tripped_circuit_breaker": tripped_breaker,
        "dynamic_skip_list": dynamic_skip_list,
        "start_health": start_health.as_dict(),
        "end_health": end_health.as_dict(),
        "residual_processes": residual if residual else "NONE",
        "module_stats": list(module_stats.values()),
        "batch_diff_counts": batch_diff["counts"],
        "cumulative_diff_counts": diff["counts"],
        "health_samples": health_samples,
    }

    summary_path = results_dir / f"{args.run_tag}_summary.json"
    diff_path = results_dir / f"{args.run_tag}_apple_diff.json"
    cumulative_diff_path = results_dir / "cumulative_apple_diff.json"
    health_evidence.write_json_atomic(summary_path, summary)
    health_evidence.write_json_atomic(diff_path, batch_diff)
    health_evidence.write_json_atomic(cumulative_diff_path, diff)

    print("\n=== Batch Summary ===", flush=True)
    for st in module_stats.values():
        print(
            f"  {st['module']:28} total={st['total']:3} pass={st['passed']:3} partly={st['partly']:2} "
            f"fail={st['failed']:2} crash={st['crashed']:2} to={st['timeout']:2} fault={st['faulted']:2} "
            f"skip={st['skipped']:2} (safety={st['safety_skipped']:2}) t={st['elapsed_s']:.1f}s",
            flush=True,
        )
    print(f"Baseline JSON: {args.baseline_out} ({len(sorted_baseline)} entries)", flush=True)
    print(f"Batch Diff:    {diff_path} -> {batch_diff['counts']}", flush=True)
    print(f"Cumulative:    {cumulative_diff_path} -> {diff['counts']}", flush=True)
    print(
        f"End Health:    recoveryCount={end_health.recovery_count} gpuActivity={end_health.gpu_activity}% "
        f"orphanedVRAM={end_health.orphaned_vid_memory} RESIDUAL_PROCESSES={'NONE' if not residual else residual}",
        flush=True,
    )

    return 2 if tripped_breaker is not None else 0


if __name__ == "__main__":
    raise SystemExit(main())
