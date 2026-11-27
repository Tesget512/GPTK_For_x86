#!/usr/bin/env python3
"""Run Ghostrunner Demo (AppID 1249200) under isolated CrossOver bottle for DX12 and DX11 on clean v133."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import signal
import statistics
import subprocess
import sys
import threading
import time
from bisect import bisect_left
from collections import Counter, defaultdict
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
ROOT = REPO_ROOT
GR_DIR = REPO_ROOT / "build" / "suites" / "ghostrunner"
BOTTLE = GR_DIR / "bottle"
GPTK = REPO_ROOT / "tools" / "gptk-x86" / "gptk-x86"
CX_WINE = Path("/Applications/CrossOver.app/Contents/SharedSupport/CrossOver/bin/wine")
CX_WINESERVER = Path("/Applications/CrossOver.app/Contents/SharedSupport/CrossOver/bin/wineserver")
SEND_VK = GR_DIR / "send_vk.exe"
PY_IMG = Path("/usr/local/bin/python3")

HUD_D12_RE = re.compile(
    r"HUD\[(?P<banner>[^\]]+)\]: FPS:\s*(?P<fps>[0-9.]+)\s*\((?P<frame_ms>[0-9.]+)\s*ms\)\s*\|\s*"
    r"GPU:\s*(?P<gpu>[0-9.]+|--)\s*(?:ms\s*)?\|\|\s*"
    r"VRAM:\s*(?P<vram_used>[0-9.]+)/(?P<vram_budget>[0-9.]+)\s*MB\s*\((?P<uma>[^)]+)\)\s*\|\s*"
    r"PSO:\s*(?P<pso_hits>\d+)H/(?P<pso_misses>\d+)M\s*\|\|\s*"
    r"Res:\s*(?P<res>[^|]+)\|\s*MetalFX:\s*(?P<mfx>[^|]+)\|\s*DXR:\s*(?P<dxr>\S+)"
)
RES_R_RE = re.compile(r"Batched\((\d+)R/(\d+)H\)")
HUD_D11_RE = re.compile(
    r"HUD\[(?P<banner>[^\]]+D3D11[^\]]*)\]: FPS:\s*(?P<fps>[0-9.]+)\s*\((?P<frame_ms>[0-9.]+)\s*ms\)"
    r"(?:\s*\|\|\s*Commit:[^|]+\|\|\s*Sync:[^|]+\|\|\s*Encode:\s*(?P<encode>[^|]+)\|\|\s*Render:\s*(?P<render>\S+)\s+Clear:\s*(?P<clear>\S+))?"
)
PENDING_ENC_RE = re.compile(r"MTLCommandEncoderErrorStatePending,\s*label:\s*(.+?),\s*debugSignposts")
VARY_NUM_RE = re.compile(r"number of shader varyings \((\d+)\) exceeds limit \((\d+)\)")


def percentile(vals, p):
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


def summarize(vals):
    if not vals:
        return {"n": 0}
    return {
        "n": len(vals),
        "mean": round(statistics.mean(vals), 4),
        "p50": round(percentile(vals, 50), 4),
        "p95": round(percentile(vals, 95), 4),
        "min": round(min(vals), 4),
        "max": round(max(vals), 4),
    }


def union_intervals(intervals):
    total = 0
    end = 0
    for a, b in sorted(intervals):
        if b > a:
            total += max(0, b - max(a, end))
            end = max(end, b)
    return total


def _pid_belongs_to_gr(pid: int, cmd: str) -> bool:
    if pid in (os.getpid(), os.getppid()) or "run_ghostrunner.py" in cmd:
        return False
    if "suites/ghostrunner" in cmd or str(GR_DIR) in cmd or "Ghostrunner" in cmd:
        return True
    if any(k in cmd for k in ("steam.exe", "steamwebhelper", "winedevice.exe", "services.exe", "wineserver", "wineloader", "explorer.exe")):
        try:
            lout = subprocess.run(["/usr/sbin/lsof", "-p", str(pid)], capture_output=True, text=True, timeout=5).stdout
            if "suites/ghostrunner" in lout or str(GR_DIR) in lout or "Ghostrunner" in lout:
                return True
        except Exception:
            pass
    return False


def find_game_pids():
    out = subprocess.run(["ps", "axo", "pid=,pcpu=,command="], capture_output=True, text=True).stdout
    game = []
    steam = []
    for line in out.splitlines():
        parts = line.strip().split(None, 2)
        if len(parts) < 3:
            continue
        pid_s, cpu_s, cmd = parts
        if "run_ghostrunner.py" in cmd:
            continue
        try:
            pid = int(pid_s)
            cpu = float(cpu_s)
        except ValueError:
            continue
        if re.search(r"Ghostrunner-Win64-Shipping\.exe|Ghostrunner\.exe", cmd, re.I):
            game.append((pid, cpu, cmd))
        elif "suites/ghostrunner" in cmd or str(GR_DIR) in cmd or "1249200" in cmd:
            steam.append((pid, cpu, cmd))
    return game, steam


def kill_isolated_tree(graceful_game_pids=None):
    if graceful_game_pids:
        for pid in graceful_game_pids:
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                pass
        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline:
            alive = False
            for pid in graceful_game_pids:
                try:
                    os.kill(pid, 0)
                    alive = True
                except OSError:
                    pass
            if not alive:
                break
            time.sleep(0.5)

    env = dict(os.environ)
    env["WINEPREFIX"] = str(BOTTLE)
    for arg in ("-k", "-w"):
        try:
            subprocess.run([str(CX_WINESERVER), arg], env=env, timeout=10, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            pass

    for _ in range(2):
        out = subprocess.run(["ps", "axo", "pid=,command="], capture_output=True, text=True).stdout
        rem = []
        for line in out.splitlines():
            line = line.strip()
            if not line:
                continue
            pid_s, _, cmd = line.partition(" ")
            if "run_ghostrunner.py" in cmd:
                continue
            try:
                pid = int(pid_s)
            except ValueError:
                continue
            if _pid_belongs_to_gr(pid, cmd):
                rem.append(pid)
        if not rem:
            break
        for pid in rem:
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
        time.sleep(0.8)


def send_vk(*args: str) -> tuple[int, str]:
    env = dict(os.environ)
    env["CX_BOTTLE_PATH"] = str(BOTTLE.parent)
    env["CX_BOTTLE"] = BOTTLE.name
    try:
        r = subprocess.run(
            [str(CX_WINE), "--bottle", BOTTLE.name, "--no-gui", str(SEND_VK), *args],
            env=env, capture_output=True, text=True, timeout=12,
        )
        return r.returncode, (r.stdout + "\n" + r.stderr).strip()
    except Exception as exc:
        return -1, str(exc)


def sample_ioreg_once():
    try:
        out = subprocess.run(["/usr/sbin/ioreg", "-r", "-c", "IOAccelerator", "-d", "3"], capture_output=True, text=True, timeout=4).stdout
        m_stats = re.search(r'"PerformanceStatistics"\s*=\s*\{([^}]*)\}', out, re.S)
        if not m_stats:
            return None
        block = m_stats.group(1)
        data = {}
        for k in ("Device Utilization %", "recoveryCount", "inUseVidMemoryBytes"):
            m = re.search(rf'"{re.escape(k)}"\s*=\s*(-?\d+)', block)
            if m:
                data[k] = int(m.group(1))
        return data
    except Exception:
        return None


def scan_logs(log_dir: Path) -> dict:
    stats = {
        "files": {},
        "pipelines_made": 0,
        "pipelines_gfx": 0,
        "pipelines_comp": 0,
        "pso_fails": 0,
        "vary32": 0,
        "vary_counts": [],
        "reg0": 0,
        "xpc_comp": 0,
        "xpc_gfx": 0,
        "gpu_timeout_count": 0,
        "first_pending_encoder": None,
        "errors": [],
        "warnings": [],
        "huds": [],
        "dumped_frames": 0,
    }
    for p in sorted(log_dir.glob("*.log")):
        txt = p.read_text(errors="replace")
        lines = txt.splitlines()
        stats["files"][p.name] = len(lines)
        for l in lines:
            if "D3D12 pipeline made:" in l:
                stats["pipelines_made"] += 1
                if "graphics" in l:
                    stats["pipelines_gfx"] += 1
                elif "compute" in l:
                    stats["pipelines_comp"] += 1
            elif l.startswith("err:"):
                stats["errors"].append(f"{p.name}: {l}")
                if "Failed to create" in l and "PSO" in l:
                    stats["pso_fails"] += 1
                if "Caused GPU Timeout Error" in l or "kIOAccelCommandBufferCallbackErrorTimeout" in l:
                    stats["gpu_timeout_count"] += 1
                if stats["first_pending_encoder"] is None:
                    mp = PENDING_ENC_RE.search(l)
                    if mp:
                        stats["first_pending_encoder"] = mp.group(1).strip()
            mv = VARY_NUM_RE.search(l)
            if mv:
                stats["vary32"] += 1
                stats["vary_counts"].append(int(mv.group(1)))
            elif "exceeds limit (32)" in l or "more than 32" in l:
                stats["vary32"] += 1
            if "user(reg0_0)" in l:
                stats["reg0"] += 1
            if "XPC_ERROR_CONNECTION_INTERRUPTED" in l:
                if "compute" in l.lower():
                    stats["xpc_comp"] += 1
                else:
                    stats["xpc_gfx"] += 1
            if l.startswith("warn:") and len(stats["warnings"]) < 30:
                stats["warnings"].append(f"{p.name}: {l}")
            m = HUD_D12_RE.search(l)
            if m:
                res_s = m.group("res").strip()
                mr = RES_R_RE.search(res_s)
                res_r = int(mr.group(1)) if mr else 0
                stats["huds"].append({
                    "api": "dx12",
                    "fps": float(m.group("fps")),
                    "frame_ms": float(m.group("frame_ms")),
                    "gpu_ms": None if m.group("gpu") == "--" else float(m.group("gpu")),
                    "vram_used_mb": float(m.group("vram_used")),
                    "vram_budget_mb": float(m.group("vram_budget")),
                    "pso": f"{m.group('pso_hits')}H/{m.group('pso_misses')}M",
                    "res": res_s,
                    "res_r": res_r,
                })
                continue
            m11 = HUD_D11_RE.search(l)
            if m11:
                render_s = (m11.group("render") or "0+0").strip()
                r_main = int(render_s.split("+")[0]) if "+" in render_s else 0
                stats["huds"].append({
                    "api": "dx11",
                    "fps": float(m11.group("fps")),
                    "frame_ms": float(m11.group("frame_ms")),
                    "gpu_ms": None,
                    "vram_used_mb": 0.0,
                    "vram_budget_mb": 0.0,
                    "pso": "N/A",
                    "res": f"Render({render_s})",
                    "render_main": r_main,
                    "encode": (m11.group("encode") or "").strip(),
                    "clear": (m11.group("clear") or "").strip(),
                })
                continue
            if "D3D12 frame written:" in l:
                stats["dumped_frames"] += 1
    return stats


def convert_frame(frame_path: Path, out_png: Path) -> dict:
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
    res = subprocess.run([py, "-c", py_code, str(frame_path), str(out_png)], capture_output=True, text=True, check=True)
    return json.loads(res.stdout.strip())


def parse_diag(diag_dir: Path, final_window_s: float = 15.0, min_rc_passes: int = 10, delete_after: bool = True) -> dict:
    diag_files = sorted(diag_dir.glob("*.diag"))
    if not diag_files:
        return {"error": "no .diag file"}
    diag_path = max(diag_files, key=lambda p: p.stat().st_size)
    calls = {}
    frames = []
    cmdbufs = {}
    passes = []
    spans = []
    gpu_stats = []
    targets = set()

    for line in diag_path.read_text(errors="replace").splitlines():
        cols = line.split("\t")
        k = cols[0]
        if k == "call":
            calls[int(cols[1])] = cols[2].lstrip("_")
        elif k == "frame":
            frames.append(int(cols[3]))
        elif k == "cmdbuf":
            cmdbufs[(cols[1], int(cols[2]))] = tuple(map(int, cols[3:7]))
        elif k == "pass":
            passes.append((cols[1], int(cols[2]), int(cols[3]), cols[4], int(cols[5])))
        elif k == "target":
            targets.add((cols[4], int(cols[5]), int(cols[7]), int(cols[8]), int(cols[9])))
        elif k == "span":
            spans.append((cols[1], cols[2], cols[3], int(cols[4]), int(cols[5])))
        elif k == "gpu":
            gpu_stats.append({k2: int(v2) for k2, v2 in (f.split("=", 1) for f in cols[1:])})

    frames.sort()
    n_frames = len(frames)
    if n_frames < 10:
        if delete_after:
            for df in diag_files:
                df.unlink(missing_ok=True)
        return {"error": f"too few frames ({n_frames})", "targets_unique": sorted(targets)}

    def frame_at(t):
        return bisect_left(frames, t)

    cmdbufs_by_frame = defaultdict(list)
    for (q, seq), tup in cmdbufs.items():
        cmdbufs_by_frame[frame_at(tup[0])].append((q, seq, *tup))
    passes_by_frame = defaultdict(list)
    for p in passes:
        cb = cmdbufs.get((p[0], p[1]))
        if cb:
            passes_by_frame[frame_at(cb[0])].append(p)
    spans_by_frame = defaultdict(list)
    for sp in spans:
        spans_by_frame[frame_at(sp[3])].append(sp)

    t_cutoff = frames[-1] - int(final_window_s * 1e9)
    steady_all = []
    steady_in_level = []
    for fi in range(1, n_frames):
        if frames[fi] < t_cutoff:
            continue
        since_ms = (frames[fi] - frames[fi - 1]) / 1e6
        if since_ms > 200.0:
            continue
        cbs = cmdbufs_by_frame[fi]
        ps = passes_by_frame[fi]
        sps = spans_by_frame[fi]
        gpu_intervals = [(gs, ge) for _, _, _, _, gs, ge in cbs if ge > gs]
        rc_cnt = sum(1 for p in ps if p[3] in ("Render", "Compute", "ComputeParts"))
        rec = {
            "since_ms": since_ms,
            "gpu_union_ms": union_intervals(gpu_intervals) / 1e6,
            "gpu_sum_ms": sum(ge - gs for gs, ge in gpu_intervals) / 1e6,
            "pass_enc_ms": sum(p[4] for p in ps) / 1e6,
            "execute_ms": sum(sp[4] for sp in sps if sp[0] == "execute") / 1e6,
            "cmdbufs": len(cbs),
            "rc_passes": rc_cnt,
        }
        steady_all.append(rec)
        if rc_cnt >= min_rc_passes:
            steady_in_level.append(rec)

    steady = steady_in_level if steady_in_level else steady_all
    recoveries = [g["recoveryCount"] for g in gpu_stats if "recoveryCount" in g]
    gpu_util = [g["Device Utilization %"] for g in gpu_stats if "Device Utilization %" in g]
    out = {
        "diag_file": diag_path.name,
        "diag_bytes": diag_path.stat().st_size,
        "presented_frames": n_frames,
        "final_window_frames": len(steady_all),
        "steady_frames": len(steady),
        "used_min_rc_filter": bool(steady_in_level),
        "since_ms": summarize([r["since_ms"] for r in steady]),
        "fps_from_since_p50": round(1000.0 / percentile([r["since_ms"] for r in steady], 50), 2) if steady else None,
        "gpu_union_ms": summarize([r["gpu_union_ms"] for r in steady]),
        "execute_ms": summarize([r["execute_ms"] for r in steady]),
        "pass_enc_ms": summarize([r["pass_enc_ms"] for r in steady]),
        "cmdbufs": summarize([r["cmdbufs"] for r in steady]),
        "rc_passes": summarize([r["rc_passes"] for r in steady]),
        "targets_unique_count": len(targets),
        "targets_unique": sorted(targets)[:25],
        "ioreg_recovery": (min(recoveries), max(recoveries)) if recoveries else None,
        "ioreg_dev_util_pct": summarize(gpu_util),
    }
    if delete_after:
        for df in diag_files:
            df.unlink(missing_ok=True)
    return out


def find_wine_cgwindow_ids() -> list:
    """Use native cgwin helper to list visible wine/ghostrunner windows."""
    cgwin = GR_DIR / "cgwin"
    if not cgwin.exists():
        return []
    try:
        r = subprocess.run([str(cgwin)], capture_output=True, text=True, timeout=5)
        if r.returncode != 0:
            return []
        wins = json.loads(r.stdout)
        return [
            [w["id"], w["owner"], w["name"], w["w"], w["h"]]
            for w in wins
            if ("wine" in w["owner"].lower() or "crossover" in w["owner"].lower() or "ghostrunner" in (w["owner"] + w["name"]).lower())
            and w["w"] >= 400 and w["h"] >= 300
        ]
    except Exception:
        return []


def capture_dx11_window(out_png: Path) -> dict:
    wins = find_wine_cgwindow_ids()
    if not wins:
        return {"captured": False, "reason": "no_onscreen_window", "wins": wins}
    wid = wins[0][0]
    r = subprocess.run(["/usr/sbin/screencapture", "-l", str(wid), "-x", str(out_png)], capture_output=True, text=True, timeout=10)
    if r.returncode != 0 or not out_png.exists():
        return {"captured": False, "reason": f"screencapture rc={r.returncode}: {r.stderr.strip()}", "wins": wins}
    py_code = """
import json, numpy as np, pathlib, sys
from PIL import Image
img = Image.open(sys.argv[1]).convert("RGB")
arr = np.asarray(img)
uniq = int(np.unique(np.ascontiguousarray(arr.reshape(-1, 3)).view([("r","u1"),("g","u1"),("b","u1")])).shape[0])
print(json.dumps({"captured": True, "width": img.width, "height": img.height, "min": int(arr.min()), "max": int(arr.max()), "mean": round(float(arr.mean()), 2), "std": round(float(arr.std()), 2), "unique_colors": uniq, "png": sys.argv[1]}))
"""
    py = str(PY_IMG) if PY_IMG.exists() else sys.executable
    res = subprocess.run([py, "-c", py_code, str(out_png)], capture_output=True, text=True, check=True)
    d = json.loads(res.stdout.strip())
    d["wins"] = wins
    return d


def trigger_dx12_dump(trigger_path: Path, log_dir: Path, out_png: Path, wait_s: float = 5.0) -> dict:
    before = len(list(log_dir.glob("*.frame")))
    trigger_path.write_text("1")
    deadline = time.monotonic() + wait_s
    while time.monotonic() < deadline:
        frames = sorted(log_dir.glob("*.frame"))
        if len(frames) > before:
            return convert_frame(frames[-1], out_png)
        time.sleep(0.25)
    return {"captured": False, "reason": "no_new_frame_before_timeout"}


def run_pass(
    api: str,
    mode: str,
    pass_name: str,
    timeout_s: int = 180,
    gpu_errors: bool = False,
    isolate: bool = False,
    log_gs_draws: bool = False,
    cache_dir_override: str | None = None,
    dump_shaders_dir: str | None = None,
    no_cache: bool = False,
    splash_delay_s: float = 10.0,
    menu_enter_gap_s: float = 3.0,
    click_play: bool = False,
) -> dict:
    assert api in ("dx12", "dx11")
    assert mode in ("gameplay_hud", "gameplay_diag")
    pass_dir = GR_DIR / "runs" / pass_name
    shutil.rmtree(pass_dir, ignore_errors=True)
    log_dir = pass_dir / "logs"
    diag_dir = pass_dir / "diag"
    log_dir.mkdir(parents=True)
    diag_dir.mkdir(parents=True)
    cache_dir = Path(cache_dir_override).resolve() if cache_dir_override else (GR_DIR / f"cache-{api}")
    cache_dir.mkdir(parents=True, exist_ok=True)
    trigger_path = pass_dir / "dump.trigger"

    kill_isolated_tree()
    env = dict(os.environ)
    env["MULLION_ENABLE_NVEXT"] = "0"
    env["MULLION_LOG_LEVEL"] = "info"
    env["MULLION_HUD_LOG"] = "1"
    env["MULLION_HUD_INTERVAL_MS"] = "250"
    for k in (
        "MULLION_D3D12_DUMP_FRAMES",
        "MULLION_D3D12_DUMP_TRIGGER",
        "MULLION_DIAG",
        "MULLION_DIAG_PATH",
        "MULLION_D3D12_ISOLATE",
        "MULLION_D3D12_LOG_GS_DRAWS",
        "MULLION_SHADER_DUMP_ALL",
        "MULLION_SHADER_DUMP_PATH",
        "MULLION_SHADER_CACHE",
    ):
        env.pop(k, None)
    if api == "dx12" and mode == "gameplay_hud":
        env["MULLION_D3D12_DUMP_TRIGGER"] = str(trigger_path)
    if isolate:
        env["MULLION_D3D12_ISOLATE"] = "1"
    if log_gs_draws:
        env["MULLION_D3D12_LOG_GS_DRAWS"] = "1"
    if dump_shaders_dir:
        dump_p = Path(dump_shaders_dir).resolve()
        dump_p.mkdir(parents=True, exist_ok=True)
        env["MULLION_SHADER_DUMP_ALL"] = "1"
        home_p = Path.home()
        if dump_p == home_p or home_p in dump_p.parents:
            win_dump = "Y:\\" + str(dump_p.relative_to(home_p)).replace("/", "\\")
        else:
            win_dump = "Z:" + str(dump_p).replace("/", "\\")
        env["MULLION_SHADER_DUMP_PATH"] = win_dump
    if no_cache:
        env["MULLION_SHADER_CACHE"] = "0"
    if mode == "gameplay_diag":
        env["MULLION_DIAG"] = "profile"
        env["MULLION_DIAG_PATH"] = str(diag_dir)

    cmd = [
        "/usr/bin/python3", str(GPTK), "run",
        "--crossover", str(BOTTLE),
        "--no-gui",
        "--msync", "--no-dxr", "--no-metalfx",
        "--gpu-errors" if gpu_errors else "--no-gpu-errors",
        "--log-dir", str(log_dir),
        *(["--no-cache"] if no_cache else ["--cache-dir", str(cache_dir)]),
    ]
    if mode == "gameplay_diag":
        cmd.extend(["--no-hud", "--profile"])
    else:
        cmd.extend(["--hud", "--extended-hud"])
    cmd.extend([
        "--", r"C:\Program Files (x86)\Steam\steam.exe",
        "-silent", "-applaunch", "1249200",
        f"-{api}", "-windowed", "-ResX=1920", "-ResY=1080",
    ])

    ioreg_stop = threading.Event()
    ioreg_samples = []
    def _io():
        while not ioreg_stop.is_set():
            s = sample_ioreg_once()
            if s:
                ioreg_samples.append(s)
            ioreg_stop.wait(1.0)
    threading.Thread(target=_io, daemon=True).start()

    console_f = (pass_dir / "console.log").open("w", encoding="utf-8", errors="replace")
    t0 = time.monotonic()
    proc = subprocess.Popen(cmd, env=env, stdout=console_f, stderr=subprocess.STDOUT, start_new_session=True)

    lsof_captured = False
    lsof_lines = []
    game_first_seen = None
    first_hud_ts = None
    splash_skipped_ts = None
    menu_ready_ts = None
    menu_shot_info = None
    entered_play_ts = None
    fallback_enter_done = False
    in_level_ts = None
    in_level_hud_idx = None
    in_level_steady_ts = None
    early_shot_info = None
    gameplay_shot_info = None
    gameplay2_shot_info = None
    gpu_timeout_ts = None
    nav_events = []
    reason = "timeout"

    def record_nav(action: str, rc: int, out: str):
        nav_events.append({
            "t_wall_s": round(time.monotonic() - t0, 2),
            "t_game_s": round(time.monotonic() - game_first_seen, 2) if game_first_seen else None,
            "action": action,
            "rc": rc,
            "out": out[:200],
        })

    try:
        while time.monotonic() - t0 < timeout_s:
            now = time.monotonic()
            game_pids, _ = find_game_pids()
            if game_pids and game_first_seen is None:
                game_first_seen = now
            if game_pids and not lsof_captured:
                for gpid, _, gcmd in game_pids:
                    res = subprocess.run(["/usr/sbin/lsof", "-p", str(gpid)], capture_output=True, text=True, timeout=10)
                    matched = [l for l in res.stdout.splitlines() if any(k in l.lower() for k in ("d3d12", "d3d11", "dxgi", "winemetal", "ghostrunner", "shaders_", "pipelines_", "nvapi", "nvngx"))]
                    if any(("d3d12core.dll" in l.lower() or "d3d11.dll" in l.lower()) for l in matched):
                        lsof_lines = matched
                        (pass_dir / "lsof.txt").write_text(f"# PID {gpid}: {gcmd}\n" + "\n".join(matched) + "\n")
                        lsof_captured = True
                        break

            st = scan_logs(log_dir)
            huds = st["huds"]
            if huds and first_hud_ts is None:
                first_hud_ts = now

            diag_frames = 0
            if mode == "gameplay_diag":
                diag_files = sorted(diag_dir.glob("*.diag"))
                if diag_files:
                    largest_diag = max(diag_files, key=lambda p: p.stat().st_size)
                    diag_frames = sum(1 for l in largest_diag.read_text(errors="replace").splitlines() if l.startswith("frame\t"))

            # Phase 1: Skip splash video (Space x2)
            splash_anchor = first_hud_ts if mode == "gameplay_hud" else game_first_seen
            needed_splash_delay = splash_delay_s if mode == "gameplay_hud" else 22.0
            if splash_anchor is not None and splash_skipped_ts is None and now - splash_anchor >= needed_splash_delay:
                rc1, o1 = send_vk("key", "0x20")
                record_nav("space_1", rc1, o1)
                time.sleep(1.5)
                rc2, o2 = send_vk("key", "0x20")
                record_nav("space_2", rc2, o2)
                splash_skipped_ts = time.monotonic()

            # Phase 2: Wait for Title/Main Menu -> capture menu -> Enter -> Play
            if splash_skipped_ts is not None and entered_play_ts is None:
                menu_loaded = False
                if mode == "gameplay_hud":
                    if api == "dx12":
                        menu_loaded = any(h.get("res_r", 0) >= 100 for h in huds) or (now - splash_skipped_ts >= 30.0)
                    else:
                        # DX11 Title/Main Menu renders Render(33+2..35+2); wait until it appears (or 25s fallback)
                        menu_loaded = any(h.get("render_main", 0) >= 25 for h in huds) or (now - splash_skipped_ts >= 25.0)
                else:
                    menu_loaded = (now - splash_skipped_ts >= 15.0)

                if menu_loaded and menu_ready_ts is None:
                    menu_ready_ts = now
                if menu_ready_ts is not None and now - menu_ready_ts >= 3.5:
                    if mode == "gameplay_hud":
                        if api == "dx12":
                            menu_shot_info = trigger_dx12_dump(trigger_path, log_dir, GR_DIR / f"shots/{pass_name}_menu.png", wait_s=4.0)
                        else:
                            menu_shot_info = capture_dx11_window(GR_DIR / f"shots/{pass_name}_menu.png")
                    rc3, o3 = send_vk("key", "0x0D")
                    record_nav("enter_title", rc3, o3)
                    time.sleep(menu_enter_gap_s)
                    if click_play:
                        rc4, o4 = send_vk("click", "280", "760")
                        record_nav("click_play", rc4, o4)
                    else:
                        rc4, o4 = send_vk("key", "0x0D")
                        record_nav("enter_play", rc4, o4)
                    entered_play_ts = time.monotonic()

            # Fallback single Enter if menu stayed on Title/Menu after 12s
            if entered_play_ts is not None and not fallback_enter_done and now - entered_play_ts >= 12.0:
                if mode == "gameplay_hud":
                    if api == "dx12":
                        max_vram = max((h["vram_used_mb"] for h in huds), default=0.0)
                        max_r = max((h.get("res_r", 0) for h in huds), default=0)
                        if max_vram < 1500.0 and max_r < 300:
                            rc5, o5 = send_vk("key", "0x0D")
                            record_nav("fallback_enter", rc5, o5)
                    else:
                        max_r11 = max((h.get("render_main", 0) for h in huds), default=0)
                        if max_r11 < 50:
                            rc5, o5 = send_vk("key", "0x0D")
                            record_nav("fallback_enter", rc5, o5)
                else:
                    rc5, o5 = send_vk("key", "0x0D")
                    record_nav("fallback_enter", rc5, o5)
                fallback_enter_done = True

            # Phase 3: Detect in-level entry, capture gameplay shots, watch timeout or finish
            if entered_play_ts is not None:
                if mode == "gameplay_hud":
                    if in_level_ts is None:
                        for idx, h in enumerate(huds):
                            if api == "dx12" and (h["vram_used_mb"] >= 1800.0 or h.get("res_r", 0) >= 300):
                                in_level_ts = now
                                in_level_hud_idx = idx
                                break
                            elif api == "dx11" and h.get("render_main", 0) >= 50:
                                in_level_ts = now
                                in_level_hud_idx = idx
                                break
                        if in_level_ts is not None and api == "dx12":
                            # Grab an early in-level frame immediately before any timeout freezes presentation
                            early_shot_info = trigger_dx12_dump(trigger_path, log_dir, GR_DIR / f"shots/{pass_name}_gameplay_early.png", wait_s=4.0)

                    if api == "dx12" and st["gpu_timeout_count"] > 0 and gpu_timeout_ts is None:
                        gpu_timeout_ts = now
                    if gpu_timeout_ts is not None and now - gpu_timeout_ts >= 6.0:
                        reason = "gpu_timeout"
                        break

                    if in_level_ts is not None and in_level_steady_ts is None:
                        post_huds = huds[in_level_hud_idx:]
                        steady_post = [h for h in post_huds if h["frame_ms"] < 150.0]
                        if len(steady_post) >= 4:
                            in_level_steady_ts = now

                    if in_level_steady_ts is not None:
                        if api == "dx12":
                            if gameplay_shot_info is None and now - in_level_steady_ts >= 10.0:
                                gameplay_shot_info = trigger_dx12_dump(trigger_path, log_dir, GR_DIR / f"shots/{pass_name}_gameplay.png", wait_s=5.0)
                            if now - in_level_steady_ts >= 18.0:
                                reason = "completed"
                                break
                        else:
                            if gameplay_shot_info is None and now - in_level_steady_ts >= 3.0:
                                gameplay_shot_info = capture_dx11_window(GR_DIR / f"shots/{pass_name}_gameplay.png")
                            if gameplay2_shot_info is None and now - in_level_steady_ts >= 11.0:
                                gameplay2_shot_info = capture_dx11_window(GR_DIR / f"shots/{pass_name}_gameplay2.png")
                            if now - in_level_steady_ts >= 20.0:
                                reason = "completed"
                                break
                else:
                    # gameplay_diag: wait at least 48s after Play (including fallback_enter + level load), then 18s steady
                    if in_level_steady_ts is None and diag_frames >= 60 and now - entered_play_ts >= 48.0:
                        in_level_steady_ts = now
                    if in_level_steady_ts is not None and now - in_level_steady_ts >= 18.0:
                        reason = "completed"
                        break

            if game_first_seen is not None and not game_pids and now - game_first_seen > 5.0:
                reason = "game_exited_early"
                break
            time.sleep(1.0)
    finally:
        ioreg_stop.set()
        gpids = [pid for pid, _, _ in find_game_pids()[0]]
        kill_isolated_tree(gpids)
        try:
            proc.wait(timeout=5)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
        console_f.close()

    st = scan_logs(log_dir)
    huds = st["huds"]
    steady_all_huds = [h for h in huds if h["frame_ms"] < 150.0]
    if in_level_hud_idx is not None:
        in_level_raw = huds[in_level_hud_idx:]
    else:
        in_level_raw = []
    # Skip initial transition HUDs; take frame_ms < 150 ms in level
    in_level_steady = [h for h in in_level_raw[2:] if h["frame_ms"] < 150.0] if len(in_level_raw) > 2 else [h for h in in_level_raw if h["frame_ms"] < 150.0]

    res = {
        "api": api,
        "mode": mode,
        "pass_name": pass_name,
        "gpu_errors": gpu_errors,
        "isolate": isolate,
        "reason": reason,
        "total_wall_s": round(time.monotonic() - t0, 2),
        "game_launch_s": round(game_first_seen - t0, 2) if game_first_seen else None,
        "to_first_hud_s": round(first_hud_ts - game_first_seen, 2) if (first_hud_ts and game_first_seen) else None,
        "to_in_level_s": round(in_level_ts - game_first_seen, 2) if (in_level_ts and game_first_seen) else None,
        "to_in_level_steady_s": round(in_level_steady_ts - game_first_seen, 2) if (in_level_steady_ts and game_first_seen) else None,
        "nav_events": nav_events,
        "lsof_loaded": [l.split()[-1] for l in lsof_lines],
        "log_files": st["files"],
        "pipelines_made": st["pipelines_made"],
        "pipelines_gfx": st["pipelines_gfx"],
        "pipelines_comp": st["pipelines_comp"],
        "pso_fails": st["pso_fails"],
        "vary32": st["vary32"],
        "vary_counts": st["vary_counts"],
        "reg0": st["reg0"],
        "xpc_comp": st["xpc_comp"],
        "xpc_gfx": st["xpc_gfx"],
        "gpu_timeout_count": st["gpu_timeout_count"],
        "first_pending_encoder": st["first_pending_encoder"],
        "errors_count": len(st["errors"]),
        "errors_sample": st["errors"][:15],
        "warnings_sample": st["warnings"][:15],
        "hud_count": len(huds),
        "steady_hud_count": len(steady_all_huds),
        "all_fps": summarize([h["fps"] for h in steady_all_huds]),
        "in_level_hud_count": len(in_level_raw),
        "in_level_steady_hud_count": len(in_level_steady),
        "in_level_fps": summarize([h["fps"] for h in in_level_steady]),
        "in_level_frame_ms": summarize([h["frame_ms"] for h in in_level_steady]),
        "in_level_gpu_ms": summarize([h["gpu_ms"] for h in in_level_steady if h["gpu_ms"] is not None]),
        "vram_mb": summarize([h["vram_used_mb"] for h in huds]),
        "in_level_vram_mb": summarize([h["vram_used_mb"] for h in in_level_raw]),
        "res_counts": dict(Counter(h["res"] for h in huds).most_common(12)),
        "in_level_res_counts": dict(Counter(h["res"] for h in in_level_raw).most_common(12)),
        "pso_last": huds[-1]["pso"] if huds else None,
        "menu_shot": menu_shot_info,
        "early_shot": early_shot_info,
        "gameplay_shot": gameplay_shot_info,
        "gameplay2_shot": gameplay2_shot_info,
        "ioreg_recovery": (min(s["recoveryCount"] for s in ioreg_samples if "recoveryCount" in s), max(s["recoveryCount"] for s in ioreg_samples if "recoveryCount" in s)) if any("recoveryCount" in s for s in ioreg_samples) else None,
        "ioreg_dev_util_pct": summarize([s["Device Utilization %"] for s in ioreg_samples if "Device Utilization %" in s]),
    }
    if mode == "gameplay_diag":
        res["diag"] = parse_diag(diag_dir, final_window_s=15.0, min_rc_passes=50, delete_after=True)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", choices=["dx12", "dx11"], required=True)
    ap.add_argument("--mode", choices=["gameplay_hud", "gameplay_diag"], required=True)
    ap.add_argument("--pass-name", default=None)
    ap.add_argument("--gpu-errors", action="store_true")
    ap.add_argument("--isolate", action="store_true")
    ap.add_argument("--log-gs-draws", action="store_true")
    ap.add_argument("--cache-dir", default=None)
    ap.add_argument("--dump-shaders", default=None)
    ap.add_argument("--no-cache", action="store_true")
    ap.add_argument("--timeout", type=int, default=180)
    ap.add_argument("--splash-delay-s", type=float, default=10.0)
    ap.add_argument("--menu-enter-gap-s", type=float, default=3.0)
    ap.add_argument("--click-play", action="store_true")
    args = ap.parse_args()

    pass_name = args.pass_name or f"{args.api}_{args.mode}"
    summary_path = GR_DIR / "summary_ghostrunner.json"
    summary = json.loads(summary_path.read_text()) if summary_path.exists() else {}

    print(
        f"=== Running Ghostrunner {pass_name} (api={args.api}, mode={args.mode}, "
        f"gpu_errors={args.gpu_errors}, isolate={args.isolate}, log_gs_draws={args.log_gs_draws}, no_cache={args.no_cache}) ==="
    )
    r = run_pass(
        api=args.api,
        mode=args.mode,
        pass_name=pass_name,
        timeout_s=args.timeout,
        gpu_errors=args.gpu_errors,
        isolate=args.isolate,
        log_gs_draws=args.log_gs_draws,
        cache_dir_override=args.cache_dir,
        dump_shaders_dir=args.dump_shaders,
        no_cache=args.no_cache,
        splash_delay_s=args.splash_delay_s,
        menu_enter_gap_s=args.menu_enter_gap_s,
        click_play=args.click_play,
    )
    summary[pass_name] = r
    summary_path.write_text(json.dumps(summary, indent=2))
    print(f"  reason={r['reason']} pso={r['pipelines_made']} timeout={r['gpu_timeout_count']} errs={r['errors_count']} v32={r['vary32']} vary_counts={r['vary_counts']}")
    print(f"  in_level_fps={r['in_level_fps']} in_level_res={r['in_level_res_counts']}")
    print(f"  first_pending={r['first_pending_encoder']}")
    print(f"  menu_shot={r['menu_shot']}")
    print(f"  early_shot={r['early_shot']}")
    print(f"  gameplay_shot={r['gameplay_shot']}")
    if r.get("diag"):
        print("  diag:", {k: r["diag"].get(k) for k in ("presented_frames", "final_window_frames", "steady_frames", "fps_from_since_p50", "gpu_union_ms", "execute_ms", "pass_enc_ms", "cmdbufs", "rc_passes", "targets_unique_count")})
    print("SAVED", summary_path)


if __name__ == "__main__":
    main()
