#!/usr/bin/env python3
"""Three-way GravityMark benchmark harness: Native Metal vs GPTK_For_x86 D3D12 vs D3D11."""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
RUNNER = REPO_ROOT / "build" / "runner"
OUT_ROOT = REPO_ROOT / "build" / "suites" / "gravitymark"
CACHE_DIR = OUT_ROOT / "shader-cache"
PY_IMG = Path("/usr/local/bin/python3")

DEFAULT_NATIVE_CANDIDATES = [
    Path("/Applications/GravityMark_1.89.app/Contents/MacOS/GravityMark"),
    Path("/Applications/GravityMark.app/Contents/MacOS/GravityMark"),
]
DEFAULT_BOTTLES_ROOT = Path.home() / "Library/Application Support/CrossOver/Bottles"

HUD_D12_RE = re.compile(
    r"HUD\[(?P<banner>[^\]]+)\]: FPS:\s*(?P<fps>[0-9.]+)\s*\((?P<frame_ms>[0-9.]+)\s*ms\)\s*\|\s*"
    r"GPU:\s*(?P<gpu>[0-9.]+|--)\s*(?:ms\s*)?\|\|\s*"
    r"VRAM:\s*(?P<vram_used>[0-9.]+)/(?P<vram_budget>[0-9.]+)\s*MB\s*\((?P<uma>[^)]+)\)\s*\|\s*"
    r"PSO:\s*(?P<pso_hits>\d+)H/(?P<pso_misses>\d+)M\s*\|\|\s*"
    r"Res:\s*(?P<res>[^|]+)\|\s*MetalFX:\s*(?P<mfx>[^|]+)\|\s*DXR:\s*(?P<dxr>\S+)"
)
HUD_D11_RE = re.compile(
    r"HUD\[(?P<banner>[^\]]+D3D11[^\]]*)\]: FPS:\s*(?P<fps>[0-9.]+)\s*\((?P<frame_ms>[0-9.]+)\s*ms\)"
    r"(?:\s*\|\|\s*Commit:[^|]+\|\|\s*Sync:[^|]+\|\|\s*Encode:\s*(?P<encode>[^|]+)\|\|\s*Render:\s*(?P<render>\S+)\s+Clear:\s*(?P<clear>\S+))?"
)


def find_native_bin(override: str | None) -> Path:
    if override:
        p = Path(override)
        if p.exists():
            return p
        raise FileNotFoundError(f"Native GravityMark not found: {p}")
    for c in DEFAULT_NATIVE_CANDIDATES:
        if c.exists():
            return c
    matches = sorted(Path("/Applications").glob("GravityMark*.app/Contents/MacOS/GravityMark"))
    if matches:
        return matches[0]
    raise FileNotFoundError("Could not locate macOS GravityMark binary under /Applications")


def find_windows_exe(override: str | None) -> Path:
    if override:
        p = Path(override)
        if p.exists():
            return p
        raise FileNotFoundError(f"Windows GravityMark.exe not found: {p}")
    matches = sorted(DEFAULT_BOTTLES_ROOT.glob("*/drive_c/Program Files/GravityMark/bin/GravityMark.exe"))
    if matches:
        return matches[0]
    raise FileNotFoundError(f"Could not locate GravityMark.exe under {DEFAULT_BOTTLES_ROOT}")


def to_wine_path(p: Path) -> str:
    return "Z:" + str(p.resolve()).replace("/", "\\")


def percentile(vals: list[float], p: float) -> float | None:
    if not vals:
        return None
    s = sorted(vals)
    if len(s) == 1:
        return s[0]
    k = (len(s) - 1) * (p / 100.0)
    lo = int(k)
    hi = min(lo + 1, len(s) - 1)
    frac = k - lo
    return s[lo] * (1.0 - frac) + s[hi] * frac


def summarize(vals: list[float]) -> dict:
    if not vals:
        return {"n": 0}
    return {
        "n": len(vals),
        "mean": round(statistics.mean(vals), 3),
        "p50": round(percentile(vals, 50), 3),
        "p95": round(percentile(vals, 95), 3),
        "min": round(min(vals), 3),
        "max": round(max(vals), 3),
    }


def make_wine_env(log_dir: Path, dump_trigger: Path | None = None) -> dict[str, str]:
    env = os.environ.copy()
    env.update({
        "WINEPREFIX": str(RUNNER / "prefix"),
        "DYLD_FALLBACK_LIBRARY_PATH": f"{RUNNER}/wine/lib64:{RUNNER}/wine/lib:/usr/lib",
        "HOME": str(RUNNER / "home"),
        "TMPDIR": str(RUNNER / "tmp"),
        "WINEDLLOVERRIDES": "d3d12,d3d12core,dxgi,winemetal,d3d11,d3d10core=b;dxcompiler,dxil,d3dcompiler_47=n",
        "MULLION_SHADER_CACHE_PATH": str(CACHE_DIR),
        "MULLION_LOG_PATH": str(log_dir),
        "MULLION_LOG_LEVEL": "warn",
        "MTL_HUD_ENABLED": "1",
        "MULLION_HUD_LOG": "1",
        "MULLION_HUD_INTERVAL_MS": "500",
    })
    if dump_trigger is not None:
        env["MULLION_D3D12_DUMP_TRIGGER"] = str(dump_trigger)
    else:
        env.pop("MULLION_D3D12_DUMP_TRIGGER", None)
    return env


def kill_wineserver() -> None:
    try:
        subprocess.run(
            [str(RUNNER / "wine/bin/wineserver"), "-k"],
            env=make_wine_env(OUT_ROOT / "tmp_logs"),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=15,
        )
    except Exception:
        pass


def get_image_dimensions(png_path: Path) -> dict | None:
    if not png_path.exists():
        return None
    out = subprocess.run(
        ["sips", "-g", "pixelWidth", "-g", "pixelHeight", str(png_path)],
        capture_output=True,
        text=True,
    ).stdout
    mw = re.search(r"pixelWidth:\s*(\d+)", out)
    mh = re.search(r"pixelHeight:\s*(\d+)", out)
    if mw and mh:
        return {"width": int(mw.group(1)), "height": int(mh.group(1)), "path": str(png_path)}
    return {"path": str(png_path)}


def convert_frame_to_png(log_dir: Path, out_png: Path) -> dict:
    frames = sorted(log_dir.glob("*.frame"))
    if not frames:
        return {"captured": False}
    f = frames[-1]
    py_code = """
import json, numpy as np, pathlib, sys
from PIL import Image
f = pathlib.Path(sys.argv[1])
out = pathlib.Path(sys.argv[2])
raw = f.read_bytes()
nl = raw.index(b"\\n")
hdr = raw[:nl].decode("ascii")
_, _, num, w_s, h_s, fmt_s, row_s = hdr.split()
w, h, fmt, row = int(w_s), int(h_s), int(fmt_s), int(row_s)
payload = raw[nl+1:]
if fmt == 24:
    u32 = np.frombuffer(payload, dtype=np.uint32).reshape((h, row // 4))[:, :w]
    r = ((u32 & 0x3FF) * 255 + 511) // 1023
    g = (((u32 >> 10) & 0x3FF) * 255 + 511) // 1023
    b = (((u32 >> 20) & 0x3FF) * 255 + 511) // 1023
    rgb = np.stack([r, g, b], axis=-1).astype(np.uint8)
elif fmt == 10:
    fp16 = np.frombuffer(payload, dtype=np.float16).reshape((h, row // 2))[:, :w*4].reshape((h, w, 4))[:, :, :3]
    rgb = np.clip(np.nan_to_num(fp16.astype(np.float32), nan=0.0, posinf=1.0, neginf=0.0), 0.0, 1.0)
    rgb = np.round(rgb * 255.0).astype(np.uint8)
else:
    buf = np.frombuffer(payload, dtype=np.uint8).reshape((h, row))[:, :w*4].reshape((h, w, 4))
    rgb = buf[:, :, [2,1,0]] if fmt in (87, 88, 91) else buf[:, :, :3]
out.parent.mkdir(parents=True, exist_ok=True)
Image.fromarray(rgb, "RGB").save(out)
uniq = int(np.unique(np.ascontiguousarray(rgb.reshape(-1, 3)).view([("r","u1"),("g","u1"),("b","u1")])).shape[0])
print(json.dumps({"captured": True, "hdr": hdr, "width": w, "height": h, "dxgi_fmt": fmt, "min": int(rgb.min()), "max": int(rgb.max()), "mean": round(float(rgb.mean()), 2), "std": round(float(rgb.std()), 2), "unique_colors": uniq, "png": str(out)}))
"""
    py = str(PY_IMG) if PY_IMG.exists() else sys.executable
    try:
        res = subprocess.run([py, "-c", py_code, str(f), str(out_png)], capture_output=True, text=True, check=True)
        return json.loads(res.stdout.strip())
    except Exception as exc:
        return {"captured": True, "raw_frame": str(f), "convert_error": str(exc)}


def parse_stdout(text: str) -> dict:
    info: dict = {}
    patterns = {
        "api": r":\s*API:\s*(.+)",
        "platform": r":\s*Platform:\s*(.+)",
        "device": r":\s*Device:\s*(.+)",
        "resolution": r":\s*Resolution:\s*(\d+x\d+)",
        "antialiasing": r":\s*Antialiasing:\s*(.+)",
        "asteroids": r":\s*Asteroids:\s*([0-9,]+)",
        "score": r":\s*Score:\s*(\d+)",
        "time_s": r":\s*Time:\s*([0-9.]+)\s*s",
        "fps": r":\s*FPS:\s*([0-9.]+)",
    }
    for k, pat in patterns.items():
        matches = re.findall(pat, text)
        if matches:
            val = matches[-1].strip()
            if k in ("score",):
                info[k] = int(val)
            elif k in ("time_s", "fps"):
                info[k] = float(val)
            else:
                info[k] = val
    info["raster_mode"] = "Rasterization Mode" in text
    info["mesh_mode"] = "Mesh Shader Mode" in text
    info["rt_mode"] = "Raytracing Mode" in text
    return info


def parse_times_file(times_path: Path) -> dict:
    if not times_path.exists():
        return {"present": False}
    dts_all: list[float] = []
    for line in times_path.read_text(errors="replace").splitlines():
        parts = line.strip().split()
        if len(parts) < 4:
            continue
        try:
            dt = float(parts[2])
        except ValueError:
            continue
        if dt > 0.0:
            dts_all.append(dt)
    if not dts_all:
        return {"present": True, "frames": 0}
    # Steady frames skip pass-transition/warmup frames (> 0.25s) only for min/max steady reporting,
    # while keeping raw all-frame summary as well.
    fps_all = [1.0 / d for d in dts_all]
    dt_ms_all = [d * 1000.0 for d in dts_all]
    steady_dts = [d for d in dts_all[5:] if d < 0.25] if len(dts_all) > 10 else dts_all
    fps_steady = [1.0 / d for d in steady_dts] if steady_dts else fps_all
    dt_ms_steady = [d * 1000.0 for d in steady_dts] if steady_dts else dt_ms_all
    return {
        "present": True,
        "frames": len(dts_all),
        "all_fps": summarize(fps_all),
        "all_frame_ms": summarize(dt_ms_all),
        "steady_fps": summarize(fps_steady),
        "steady_frame_ms": summarize(dt_ms_steady),
    }


def parse_mullion_logs(log_dir: Path) -> dict:
    if not log_dir.exists():
        return {}
    d12_huds = []
    d11_huds = []
    errors = []
    for p in sorted(log_dir.glob("*.log")):
        for line in p.read_text(errors="replace").splitlines():
            m12 = HUD_D12_RE.search(line)
            if m12:
                d12_huds.append({
                    "fps": float(m12.group("fps")),
                    "frame_ms": float(m12.group("frame_ms")),
                    "gpu_ms": None if m12.group("gpu") == "--" else float(m12.group("gpu")),
                    "vram_used_mb": float(m12.group("vram_used")),
                    "vram_budget_mb": float(m12.group("vram_budget")),
                    "pso_hits": int(m12.group("pso_hits")),
                    "pso_misses": int(m12.group("pso_misses")),
                })
                continue
            m11 = HUD_D11_RE.search(line)
            if m11:
                d11_huds.append({
                    "fps": float(m11.group("fps")),
                    "frame_ms": float(m11.group("frame_ms")),
                    "encode": m11.group("encode"),
                    "render": m11.group("render"),
                })
                continue
            if any(tok in line for tok in ("err:", "ERR:", "XPC_ERROR", "Validation", "MTLDebug", "Failed")):
                errors.append(f"{p.name}: {line}")
    out: dict = {"error_count": len(errors), "errors_sample": errors[:20]}
    if d12_huds:
        steady = [h for h in d12_huds if h["frame_ms"] < 200.0] or d12_huds
        gpus = [h["gpu_ms"] for h in steady if h["gpu_ms"] is not None]
        out["hud_windows"] = len(d12_huds)
        out["hud_fps"] = summarize([h["fps"] for h in steady])
        out["hud_frame_ms"] = summarize([h["frame_ms"] for h in steady])
        out["hud_gpu_ms"] = summarize(gpus) if gpus else None
        out["vram_used_mb_max"] = max(h["vram_used_mb"] for h in d12_huds)
        out["vram_budget_mb"] = d12_huds[-1]["vram_budget_mb"]
        out["pso_hits_last"] = d12_huds[-1]["pso_hits"]
        out["pso_misses_last"] = d12_huds[-1]["pso_misses"]
    elif d11_huds:
        steady = [h for h in d11_huds if h["frame_ms"] < 200.0] or d11_huds
        out["hud_windows"] = len(d11_huds)
        out["hud_fps"] = summarize([h["fps"] for h in steady])
        out["hud_frame_ms"] = summarize([h["frame_ms"] for h in steady])
    return out


def common_flags(backend_flag: str, times_arg: str, image_arg: str) -> list[str]:
    return [
        backend_flag,
        "-width", "1920",
        "-height", "1080",
        "-fullscreen", "0",
        "-vsync", "0",
        "-temporal", "1",
        "-raster", "0",
        "-meshlet", "0",
        "-raytracing", "0",
        "-fps", "1",
        "-info", "1",
        "-nosensors", "1",
        "-benchmark", "1",
        "-close", "1",
        "-count", "1",
        "-status", "1",
        "-times", times_arg,
        "-image", image_arg,
    ]


def run_native_metal(native_bin: Path, out_dir: Path, timeout_s: int) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    times_path = out_dir / "times.txt"
    image_path = out_dir / "shot.png"
    log_path = out_dir / "stdout.log"
    for p in (times_path, image_path):
        if p.exists():
            p.unlink()
    cmd = [str(native_bin), *common_flags("-metal", str(times_path), str(image_path))]
    t0 = time.monotonic()
    timed_out = False
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(native_bin.parent),
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout_s,
        )
        rc = proc.returncode
        text = proc.stdout + ("\n--- STDERR ---\n" + proc.stderr if proc.stderr else "")
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        rc = -124
        text = (exc.stdout or "") + "\n--- STDERR ---\n" + (exc.stderr or "") + f"\n[TIMEOUT after {timeout_s}s]\n"
    dt = round(time.monotonic() - t0, 2)
    log_path.write_text(text)
    return summarize_backend("metal", rc, timed_out, dt, out_dir)


def run_wine_backend(backend: str, win_exe: Path, out_dir: Path, timeout_s: int, capture_trigger: bool) -> dict:
    assert backend in ("d3d12", "d3d11")
    out_dir.mkdir(parents=True, exist_ok=True)
    mullion_logs = out_dir / "mullion_logs"
    if mullion_logs.exists():
        for f in mullion_logs.iterdir():
            if f.is_file():
                f.unlink()
    mullion_logs.mkdir(parents=True, exist_ok=True)
    times_path = out_dir / "times.txt"
    image_path = out_dir / "shot.png"
    log_path = out_dir / "stdout.log"
    modules_path = out_dir / "loaded_modules.txt"
    trigger_path = out_dir / "dump.trigger"
    for p in (times_path, image_path, trigger_path):
        if p.exists():
            p.unlink()

    use_trigger = capture_trigger and backend == "d3d12"
    env = make_wine_env(mullion_logs, dump_trigger=trigger_path if use_trigger else None)
    flag = "-d3d12" if backend == "d3d12" else "-d3d11"
    cmd = [
        str(RUNNER / "wine/bin/wineloader"),
        str(win_exe),
        *common_flags(flag, to_wine_path(times_path), to_wine_path(image_path)),
    ]

    kill_wineserver()
    stop_evt = threading.Event()
    lsof_done = threading.Event()

    def watcher(pid: int) -> None:
        dumped = False
        lsof_captured = False
        start = time.monotonic()
        while not stop_evt.is_set():
            elapsed = time.monotonic() - start
            if not lsof_captured and elapsed >= 20.0:
                try:
                    lout = subprocess.run(["/usr/sbin/lsof", "-p", str(pid)], capture_output=True, text=True, timeout=10).stdout
                    interesting = [
                        line for line in lout.splitlines()
                        if any(tok in line for tok in ("winemetal", "d3d12", "d3d11", "dxgi", "GravityMark"))
                    ]
                    modules_path.write_text("\n".join(interesting) + "\n")
                    lsof_captured = True
                    lsof_done.set()
                except Exception:
                    pass
            if use_trigger and not dumped and elapsed >= 25.0:
                hud_lines = []
                for lp in mullion_logs.glob("*.log"):
                    for line in lp.read_text(errors="replace").splitlines():
                        if HUD_D12_RE.search(line):
                            hud_lines.append(line)
                if len(hud_lines) >= 10 or elapsed >= 35.0:
                    trigger_path.write_text("1")
                    dumped = True
            stop_evt.wait(1.0)

    t0 = time.monotonic()
    timed_out = False
    stdout_f = open(log_path, "w")
    proc = subprocess.Popen(
        cmd,
        cwd=str(win_exe.parent),
        env=env,
        stdout=stdout_f,
        stderr=subprocess.STDOUT,
    )
    wt = threading.Thread(target=watcher, args=(proc.pid,), daemon=True)
    wt.start()
    try:
        rc = proc.wait(timeout=timeout_s)
    except subprocess.TimeoutExpired:
        timed_out = True
        rc = -124
        proc.kill()
        proc.wait(timeout=10)
    finally:
        stop_evt.set()
        wt.join(timeout=3)
        stdout_f.close()
        kill_wineserver()

    dt = round(time.monotonic() - t0, 2)
    return summarize_backend(backend, rc, timed_out, dt, out_dir)


def summarize_backend(backend: str, rc: int | None = None, timed_out: bool = False, elapsed_s: float | None = None, out_dir: Path | None = None) -> dict:
    bdir = out_dir or (OUT_ROOT / backend)
    stdout_text = (bdir / "stdout.log").read_text(errors="replace") if (bdir / "stdout.log").exists() else ""
    parsed = parse_stdout(stdout_text)
    times = parse_times_file(bdir / "times.txt")
    shot = get_image_dimensions(bdir / "shot.png")
    entry: dict = {
        "backend": backend,
        "rc": rc,
        "timed_out": timed_out,
        "elapsed_s": elapsed_s,
        "stdout": parsed,
        "times": times,
        "shot": shot,
    }
    if backend in ("d3d12", "d3d11"):
        mullion = parse_mullion_logs(bdir / "mullion_logs")
        entry["mullion"] = mullion
        if (bdir / "loaded_modules.txt").exists():
            mods = (bdir / "loaded_modules.txt").read_text(errors="replace")
            entry["loaded_winemetal_so"] = "winemetal.so" in mods
            entry["loaded_d3d12core_dll"] = "d3d12core.dll" in mods
            entry["loaded_d3d11_dll"] = "d3d11.dll" in mods
        if backend == "d3d12":
            entry["d3d12_dump"] = convert_frame_to_png(bdir / "mullion_logs", bdir / "d3d12_dump.png")
    return entry


def build_combined_summary() -> dict:
    backends = {}
    for b in ("metal", "d3d12", "d3d11"):
        bdir = OUT_ROOT / b
        if (bdir / "stdout.log").exists():
            meta_file = bdir / "run_meta.json"
            if meta_file.exists():
                backends[b] = json.loads(meta_file.read_text())
            else:
                backends[b] = summarize_backend(b, rc=0 if parse_stdout((bdir / "stdout.log").read_text(errors="replace")).get("score") else None)
    metal_fps = (backends.get("metal", {}).get("stdout") or {}).get("fps")
    metal_score = (backends.get("metal", {}).get("stdout") or {}).get("score")
    for b in ("metal", "d3d12", "d3d11"):
        if b in backends:
            fps = (backends[b].get("stdout") or {}).get("fps")
            score = (backends[b].get("stdout") or {}).get("score")
            if metal_fps and fps:
                backends[b]["efficiency_fps_pct"] = round(fps / metal_fps * 100.0, 2)
            if metal_score and score:
                backends[b]["efficiency_score_pct"] = round(score / metal_score * 100.0, 2)
    summary = {
        "engine_commit": subprocess.check_output(["git", "-C", str(REPO_ROOT / "engine/mullion"), "rev-parse", "--short", "HEAD"], text=True).strip(),
        "backends": backends,
    }
    (OUT_ROOT / "summary.json").write_text(json.dumps(summary, indent=2))
    return summary


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--backends", default="metal,d3d12,d3d11", help="Comma-separated: metal,d3d12,d3d11")
    ap.add_argument("--native-bin", default=None)
    ap.add_argument("--win-exe", default=None)
    ap.add_argument("--timeout", type=int, default=420)
    ap.add_argument("--no-capture-trigger", action="store_true")
    args = ap.parse_args()

    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    req = [b.strip().lower() for b in args.backends.split(",") if b.strip()]

    native_bin = find_native_bin(args.native_bin) if "metal" in req else None
    win_exe = find_windows_exe(args.win_exe) if any(b in req for b in ("d3d12", "d3d11")) else None

    for b in req:
        bdir = OUT_ROOT / b
        if b == "metal":
            res = run_native_metal(native_bin, bdir, args.timeout)
        elif b in ("d3d12", "d3d11"):
            res = run_wine_backend(b, win_exe, bdir, args.timeout, capture_trigger=not args.no_capture_trigger)
        else:
            raise ValueError(f"Unknown backend: {b}")
        (bdir / "run_meta.json").write_text(json.dumps(res, indent=2))
        s = res.get("stdout", {})
        print(f"[{b}] rc={res['rc']} t={res['elapsed_s']}s score={s.get('score')} fps={s.get('fps')} res={s.get('resolution')}", flush=True)

    summary = build_combined_summary()
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
