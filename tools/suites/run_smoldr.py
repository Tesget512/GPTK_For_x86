#!/usr/bin/env python3
"""Run AMD Smoldr non-raytracing examples + --window --repeat on isolated v133 runtime."""
import json
import os
import pathlib
import subprocess
import time

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
ROOT = REPO_ROOT
SMOLDR_DIR = REPO_ROOT / "build" / "suites" / "smoldr"
REPO_DIR = SMOLDR_DIR / "repo"
EXAMPLES_DIR = REPO_DIR / "examples"
BIN_EXE = SMOLDR_DIR / "bin/smoldr.exe"
CACHE_DIR = SMOLDR_DIR / "shader-cache"
RESULTS_DIR = SMOLDR_DIR / "results"
RUNNER = REPO_ROOT / "build" / "runner"

RESULTS_DIR.mkdir(parents=True, exist_ok=True)
CACHE_DIR.mkdir(parents=True, exist_ok=True)


def make_env(debug_metal: bool = False, extra: dict | None = None) -> dict[str, str]:
    env = os.environ.copy()
    env.update({
        "WINEPREFIX": str(RUNNER / "prefix"),
        "DYLD_FALLBACK_LIBRARY_PATH": f"{RUNNER}/wine/lib64:{RUNNER}/wine/lib:/usr/lib",
        "HOME": str(RUNNER / "home"),
        "TMPDIR": str(RUNNER / "tmp"),
        "WINEDLLOVERRIDES": "d3d12,d3d12core,dxgi,winemetal,d3d11,d3d10core=b;dxcompiler,dxil,d3dcompiler_47=n",
        "MULLION_SHADER_CACHE_PATH": str(CACHE_DIR),
        "MULLION_LOG_LEVEL": "warn",
    })
    if debug_metal:
        env["MTL_DEBUG_LAYER"] = "1"
    else:
        env.pop("MTL_DEBUG_LAYER", None)
    if extra:
        env.update(extra)
    return env


def kill_wineserver():
    subprocess.run(
        [str(RUNNER / "wine/bin/wineserver"), "-k"],
        env=make_env(),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=15,
    )


def run_case(name: str, args: list[str], debug_metal: bool = False, extra_env: dict | None = None, timeout: int = 45) -> dict:
    log_path = RESULTS_DIR / f"{name}.log"
    mullion_log_dir = RESULTS_DIR / f"{name}_mullion_logs"
    mullion_log_dir.mkdir(parents=True, exist_ok=True)
    env = make_env(debug_metal=debug_metal, extra={"MULLION_LOG_PATH": str(mullion_log_dir), **(extra_env or {})})
    cmd = [str(RUNNER / "wine/bin/wineloader"), str(BIN_EXE), *args]
    t0 = time.monotonic()
    timed_out = False
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(SMOLDR_DIR / "bin"),
            env=env,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout,
        )
        rc = proc.returncode
        out = proc.stdout + "\n--- STDERR ---\n" + proc.stderr
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        rc = -124
        out = (exc.stdout or "") + "\n--- STDERR ---\n" + (exc.stderr or "") + f"\n[TIMEOUT after {timeout}s]\n"
    dt = round(time.monotonic() - t0, 3)

    mullion_logs = {}
    for p in sorted(mullion_log_dir.glob("*.log")):
        mullion_logs[p.name] = p.read_text(errors="replace")
    full_text = out + "\n".join(mullion_logs.values())
    log_path.write_text(
        f"CMD: {' '.join(cmd)}\nRC: {rc} TIME_S: {dt} TIMEOUT: {timed_out}\n\n{out}\n"
        + "".join(f"\n=== MULLION {k} ===\n{v}" for k, v in mullion_logs.items())
    )

    d3d12_errs = [
        line for line in full_text.splitlines()
        if any(tok in line for tok in ("err:", "ERR:", "XPC_ERROR", "Validation", "MTLDebug", "expectation", "panicked"))
        and "cxcompatdb:compatdb_init" not in line
        and "ZwLoadDriver" not in line
    ]
    return {
        "name": name,
        "args": args,
        "rc": rc,
        "timed_out": timed_out,
        "elapsed_s": dt,
        "debug_metal": debug_metal,
        "error_lines": d3d12_errs[:20],
        "log": str(log_path),
    }


def main():
    kill_wineserver()
    non_rt = sorted(EXAMPLES_DIR.glob("*.sm"))
    rt = sorted((EXAMPLES_DIR / "rt").glob("*.sm"))

    results = []
    # List devices sanity check
    results.append(run_case("00_list_devices", ["--list-devices"]))

    for sm in non_rt:
        results.append(run_case(f"ex_{sm.stem}", [str(sm)]))

    # Window + repeat path
    results.append(
        run_case(
            "window_repeat_10_AddTwo",
            ["--window", "--repeat", "10", str(EXAMPLES_DIR / "AddTwo.sm")],
            extra_env={"MTL_HUD_ENABLED": "1", "MULLION_HUD_LOG": "1", "MULLION_HUD_INTERVAL_MS": "50"},
            timeout=45,
        )
    )
    results.append(
        run_case(
            "window_repeat_10_ExecuteIndirect",
            ["--window", "--repeat", "10", str(EXAMPLES_DIR / "ExecuteIndirect.sm")],
            timeout=45,
        )
    )

    # Representative MTL_DEBUG_LAYER=1 checks
    for stem in ("16BitTypes", "AddTwoBindless", "ExecuteIndirect", "RootConst"):
        results.append(run_case(f"metal_val_{stem}", [str(EXAMPLES_DIR / f"{stem}.sm")], debug_metal=True, timeout=60))

    kill_wineserver()

    summary = {
        "repo_commit": subprocess.check_output(["git", "-C", str(REPO_DIR), "rev-parse", "HEAD"], text=True).strip(),
        "non_rt_examples": [p.name for p in non_rt],
        "rt_examples_excluded": [str(p.relative_to(EXAMPLES_DIR)) for p in rt],
        "results": results,
    }
    (SMOLDR_DIR / "summary.json").write_text(json.dumps(summary, indent=2))
    for r in results:
        status = "PASS" if (r["rc"] == 0 and not r["timed_out"]) else "FAIL"
        print(f"[{status}] {r['name']}: rc={r['rc']} t={r['elapsed_s']}s errs={len(r['error_lines'])}")
        for e in r["error_lines"][:3]:
            print(f"    {e}")


if __name__ == "__main__":
    main()
