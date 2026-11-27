#!/usr/bin/env python3
"""Run multi-scene, multi-tier FidelityFX FSR 2.2.1 verification on clean v133 (abfc8c0)."""
import json
import os
import pathlib
import re
import shutil
import statistics
import subprocess
import sys
import time
from bisect import bisect_left
from collections import Counter, defaultdict

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
ROOT = REPO_ROOT
RUNNER = REPO_ROOT / "build" / "runner"
FSR_DIR = REPO_ROOT / "build" / "suites" / "fsr2"
APP_BIN = FSR_DIR / "app/bin"
CFG_PATH = APP_BIN / "FSR2_Sample.json"
CFG_ORIG = APP_BIN / "FSR2_Sample.json.orig"
CACHE_DIR = FSR_DIR / "shader-cache"
SEND_VK = FSR_DIR / "send_vk.exe"
SHOTS_DIR = FSR_DIR / "shots"
RUNS_DIR = FSR_DIR / "runs"
PY_IMG = pathlib.Path("/usr/local/bin/python3")

HUD_RE = re.compile(
    r"HUD\[(?P<banner>[^\]]+)\]: FPS:\s*(?P<fps>[0-9.]+)\s*\((?P<frame_ms>[0-9.]+)\s*ms\)\s*\|\s*"
    r"GPU:\s*(?P<gpu>[0-9.]+|--)\s*(?:ms\s*)?\|\|\s*"
    r"VRAM:\s*(?P<vram_used>[0-9.]+)/(?P<vram_budget>[0-9.]+)\s*MB\s*\((?P<uma>[^)]+)\)\s*\|\s*"
    r"PSO:\s*(?P<pso_hits>\d+)H/(?P<pso_misses>\d+)M\s*\|\|\s*"
    r"Res:\s*(?P<res>[^|]+)\|\s*MetalFX:\s*(?P<mfx>[^|]+)\|\s*DXR:\s*(?P<dxr>\S+)"
)

TIERS = {
    "native": ("0x70", "Native (1.0x)"),
    "quality": ("0x72", "Quality (1.5x)"),
    "performance": ("0x74", "Performance (2.0x)"),
}

SCENES = {
    0: "AbandonedWarehouse",
    1: "Sponza-New",
}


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


def base_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = os.environ.copy()
    env.update({
        "WINEPREFIX": str(RUNNER / "prefix"),
        "DYLD_FALLBACK_LIBRARY_PATH": f"{RUNNER}/wine/lib64:{RUNNER}/wine/lib:/usr/lib",
        "HOME": str(RUNNER / "home"),
        "TMPDIR": str(RUNNER / "tmp"),
        "WINEDLLOVERRIDES": "d3d12,d3d12core,dxgi,winemetal,d3d11,d3d10core=b;dxcompiler,dxil,d3dcompiler_47=n",
        "MULLION_SHADER_CACHE_PATH": str(CACHE_DIR),
        "MULLION_LOG_LEVEL": "info",
    })
    if extra:
        env.update(extra)
    return env


def kill_wineserver():
    subprocess.run(
        [str(RUNNER / "wine/bin/wineserver"), "-k"],
        env=base_env(),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=15,
    )


def write_scene_config(scene_id: int):
    cfg = json.loads(CFG_ORIG.read_text())
    cfg["globals"]["activeScene"] = scene_id
    cfg["globals"]["presentationMode"] = 0
    cfg["globals"]["benchmark"] = False
    cfg["globals"]["vsync"] = False
    cfg["globals"]["width"] = 1920
    cfg["globals"]["height"] = 1080
    CFG_PATH.write_text(json.dumps(cfg, indent=2))


def read_huds(log_dir: pathlib.Path) -> list[dict]:
    rows = []
    for p in sorted(log_dir.glob("*_d3d12.log")):
        for l in p.read_text(errors="replace").splitlines():
            m = HUD_RE.search(l)
            if not m:
                continue
            rows.append({
                "fps": float(m.group("fps")),
                "frame_ms": float(m.group("frame_ms")),
                "gpu_ms": None if m.group("gpu") == "--" else float(m.group("gpu")),
                "vram_used_mb": float(m.group("vram_used")),
                "vram_budget_mb": float(m.group("vram_budget")),
                "pso": f"{m.group('pso_hits')}H/{m.group('pso_misses')}M",
                "res": m.group("res").strip(),
            })
    return rows


def scan_d3d12_errors(log_dir: pathlib.Path) -> list[str]:
    errs = []
    for p in sorted(log_dir.glob("*.log")):
        for l in p.read_text(errors="replace").splitlines():
            if l.startswith("err:") or "XPC_ERROR" in l or "PSO" in l and "Failed" in l:
                errs.append(f"{p.name}: {l}")
    return errs


def convert_frame_to_png(log_dir: pathlib.Path, out_png: pathlib.Path) -> dict:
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
    res = subprocess.run([py, "-c", py_code, str(f), str(out_png)], capture_output=True, text=True, check=True)
    return json.loads(res.stdout.strip())


def parse_diag(diag_dir: pathlib.Path) -> dict:
    diag_files = sorted(diag_dir.glob("*.diag"))
    if not diag_files:
        return {"error": "no diag file"}
    diag_path = max(diag_files, key=lambda p: p.stat().st_size)

    calls = {}
    frames = []
    cmdbufs = {}
    passes = []
    spans = []
    gpu_stats = []
    unix_rows = []
    targets = set()

    for line in diag_path.read_text(errors="replace").splitlines():
        cols = line.split("\t")
        k = cols[0]
        if k == "call":
            calls[int(cols[1])] = cols[2].lstrip("_")
        elif k == "frame":
            frames.append(int(cols[3]))
        elif k == "cmdbuf":
            queue, seq = cols[1], int(cols[2])
            committed, completed, gs, ge = map(int, cols[3:7])
            cmdbufs[(queue, seq)] = (committed, completed, gs, ge)
        elif k == "pass":
            queue, cseq, pid, pkind, enc_ns = cols[1], int(cols[2]), int(cols[3]), cols[4], int(cols[5])
            passes.append((queue, cseq, pid, pkind, enc_ns))
        elif k == "target":
            targets.add((cols[4], int(cols[5]), int(cols[7]), int(cols[8]), int(cols[9])))
        elif k == "span":
            work, of, thr, began, took = cols[1], cols[2], cols[3], int(cols[4]), int(cols[5])
            spans.append((work, of, thr, began, took))
        elif k == "gpu":
            gpu_stats.append({k2: int(v2) for k2, v2 in (f.split("=", 1) for f in cols[1:])})
        elif k == "unix":
            row = {}
            for item in cols[1:]:
                cid, cnt, ns = item.split(":")
                row[int(cid)] = (int(cnt), int(ns))
            unix_rows.append(row)

    frames.sort()
    n_frames = len(frames)
    if n_frames < 10:
        return {"error": f"too few frames ({n_frames})", "targets": sorted(targets)}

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

    # Strictly analyze post-switch steady tail (last 55% of presented frames)
    cutoff = max(1, int(n_frames * 0.45))
    steady = []
    for fi in range(cutoff, n_frames):
        since_ms = (frames[fi] - frames[fi - 1]) / 1e6
        if since_ms > 150.0:
            continue
        cbs = cmdbufs_by_frame[fi]
        ps = passes_by_frame[fi]
        sps = spans_by_frame[fi]
        u = unix_rows[fi] if fi < len(unix_rows) else {}
        gpu_intervals = [(gs, ge) for _, _, _, _, gs, ge in cbs if ge > gs]
        call_ms = {}
        call_cnt = {}
        for cid, (cnt, ns) in u.items():
            cn = calls.get(cid, str(cid))
            call_ms[cn] = call_ms.get(cn, 0.0) + ns / 1e6
            call_cnt[cn] = call_cnt.get(cn, 0) + cnt
        steady.append({
            "since_ms": since_ms,
            "gpu_union_ms": union_intervals(gpu_intervals) / 1e6,
            "gpu_sum_ms": sum(ge - gs for gs, ge in gpu_intervals) / 1e6,
            "pass_enc_ms": sum(p[4] for p in ps) / 1e6,
            "execute_ms": sum(sp[4] for sp in sps if sp[0] == "execute") / 1e6,
            "present_ms": sum(sp[4] for sp in sps if sp[0] == "present") / 1e6,
            "cmdbufs": len(cbs),
            "rc_passes": sum(1 for p in ps if p[3] in ("Render", "Compute", "ComputeParts")),
            "call_ms": call_ms,
            "call_cnt": call_cnt,
        })

    enc_rc_names = (
        "MTLCommandBuffer_sampledCommandEncoder",
        "MTLCommandBuffer_renderCommandEncoder",
        "MTLCommandBuffer_computeCommandEncoder",
    )
    enc_rc_ms = [sum(r["call_ms"].get(cn, 0.0) for cn in enc_rc_names) for r in steady]
    enc_rc_cnt = [sum(r["call_cnt"].get(cn, 0) for cn in enc_rc_names) for r in steady]
    recoveries = [g["recoveryCount"] for g in gpu_stats if "recoveryCount" in g]
    gpu_util = [g["Device Utilization %"] for g in gpu_stats if "Device Utilization %" in g]

    return {
        "diag_file": str(diag_path),
        "presented_frames": n_frames,
        "steady_frames": len(steady),
        "since_ms": summarize([r["since_ms"] for r in steady]),
        "gpu_union_ms": summarize([r["gpu_union_ms"] for r in steady]),
        "gpu_sum_ms": summarize([r["gpu_sum_ms"] for r in steady]),
        "execute_ms": summarize([r["execute_ms"] for r in steady]),
        "pass_enc_ms": summarize([r["pass_enc_ms"] for r in steady]),
        "enc_create_rc_ms": summarize(enc_rc_ms),
        "enc_create_rc_calls": summarize(enc_rc_cnt),
        "cmdbufs": summarize([r["cmdbufs"] for r in steady]),
        "rc_passes": summarize([r["rc_passes"] for r in steady]),
        "targets_unique": sorted(targets),
        "ioreg_recovery": (min(recoveries), max(recoveries)) if recoveries else None,
        "ioreg_dev_util_pct": summarize(gpu_util),
    }


def close_sample(proc: subprocess.Popen, env: dict[str, str]):
    try:
        subprocess.run(
            [str(RUNNER / "wine/bin/wineloader"), str(SEND_VK), "close"],
            env=env, capture_output=True, text=True, timeout=10,
        )
        proc.wait(timeout=15)
    except Exception:
        try:
            proc.terminate()
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
            proc.wait(timeout=5)


def warmup_scene(scene_id: int, timeout: int = 120):
    scene_name = SCENES[scene_id]
    run_dir = RUNS_DIR / f"warmup_scene{scene_id}_{scene_name}"
    shutil.rmtree(run_dir, ignore_errors=True)
    log_dir = run_dir / "logs"
    log_dir.mkdir(parents=True)
    write_scene_config(scene_id)
    env = base_env({
        "MULLION_LOG_PATH": str(log_dir),
        "MTL_HUD_ENABLED": "1",
        "MULLION_HUD_LOG": "1",
        "MULLION_HUD_INTERVAL_MS": "250",
    })
    kill_wineserver()
    t0 = time.monotonic()
    console_f = open(run_dir / "console.log", "w")
    p = subprocess.Popen(
        [str(RUNNER / "wine/bin/wineloader"), str(APP_BIN / "FSR2_Sample_DX12.exe")],
        cwd=str(APP_BIN), env=env, stdout=console_f, stderr=subprocess.STDOUT,
    )
    try:
        while time.monotonic() - t0 < timeout:
            time.sleep(1.0)
            if p.poll() is not None:
                raise RuntimeError(f"Warmup {scene_name} exited early rc={p.returncode}")
            steady_huds = [h for h in read_huds(log_dir) if h["frame_ms"] < 150.0]
            if len(steady_huds) >= 10:
                print(f"[warmup] {scene_name}: ready in {time.monotonic() - t0:.1f}s ({len(steady_huds)} steady HUDs)")
                break
        close_sample(p, env)
    finally:
        console_f.close()
        kill_wineserver()


def run_pass(scene_id: int, tier: str, mode: str, capture_png: bool = False) -> dict:
    scene_name = SCENES[scene_id]
    vk_hex, tier_label = TIERS[tier]
    run_dir = RUNS_DIR / f"scene{scene_id}_{scene_name}_{tier}_{mode}"
    shutil.rmtree(run_dir, ignore_errors=True)
    log_dir = run_dir / "logs"
    diag_dir = run_dir / "diag"
    log_dir.mkdir(parents=True)
    diag_dir.mkdir(parents=True)
    trigger_path = run_dir / "dump.trigger"
    if trigger_path.exists():
        trigger_path.unlink()

    write_scene_config(scene_id)
    extra = {
        "MULLION_LOG_PATH": str(log_dir),
        "MTL_HUD_ENABLED": "1",
        "MULLION_HUD_LOG": "1",
        "MULLION_HUD_INTERVAL_MS": "250",
    }
    if mode == "hud" and capture_png:
        extra["MULLION_D3D12_DUMP_TRIGGER"] = str(trigger_path)
    if mode == "diag":
        extra["MULLION_DIAG"] = "profile"
        extra["MULLION_DIAG_PATH"] = str(diag_dir)
    env = base_env(extra)

    kill_wineserver()
    t0 = time.monotonic()
    console_f = open(run_dir / "console.log", "w")
    p = subprocess.Popen(
        [str(RUNNER / "wine/bin/wineloader"), str(APP_BIN / "FSR2_Sample_DX12.exe")],
        cwd=str(APP_BIN), env=env, stdout=console_f, stderr=subprocess.STDOUT,
    )
    try:
        # 1. Wait until sample finishes loading and has steady frame pacing before sending VK
        sent = False
        vk_out = ""
        while time.monotonic() - t0 < 90.0:
            time.sleep(0.8)
            if p.poll() is not None:
                raise RuntimeError(f"{scene_name} ({tier}/{mode}) exited early rc={p.returncode}")
            huds = read_huds(log_dir)
            steady_pre = [h for h in huds if h["frame_ms"] < 200.0]
            if len(steady_pre) >= 3:
                r = subprocess.run(
                    [str(RUNNER / "wine/bin/wineloader"), str(SEND_VK), vk_hex],
                    env=env, capture_output=True, text=True, timeout=10,
                )
                if r.returncode == 0:
                    sent = True
                    vk_out = r.stdout.strip()
                    break
        if not sent:
            raise RuntimeError(f"Failed to send {vk_hex} to {scene_name} ({tier}/{mode})")

        # 2. Allow resize + FSR2 temporal history reset to settle
        time.sleep(2.5)
        start_hud_idx = len(read_huds(log_dir))

        # 3. Collect steady window (~9s => >32 HUD windows, >250-1500 frames)
        t_collect = time.monotonic()
        dumped = False
        while time.monotonic() - t_collect < 9.0:
            time.sleep(0.5)
            if mode == "hud" and capture_png and not dumped and time.monotonic() - t_collect >= 4.0:
                trigger_path.write_text("1")
                for _ in range(20):
                    time.sleep(0.25)
                    if list(log_dir.glob("*.frame")):
                        dumped = True
                        break

        close_sample(p, env)
    finally:
        console_f.close()
        kill_wineserver()

    errs = scan_d3d12_errors(log_dir)
    huds_post = read_huds(log_dir)[start_hud_idx:]
    steady_huds = [h for h in huds_post if h["frame_ms"] < 150.0]

    res = {
        "scene_id": scene_id,
        "scene": scene_name,
        "tier": tier,
        "tier_label": tier_label,
        "mode": mode,
        "vk_sent": vk_out,
        "d3d12_errors": errs,
    }
    if mode == "hud":
        res["hud"] = {
            "post_switch_windows": len(huds_post),
            "steady_windows": len(steady_huds),
            "fps": summarize([h["fps"] for h in steady_huds]),
            "frame_ms": summarize([h["frame_ms"] for h in steady_huds]),
            "gpu_ms": summarize([h["gpu_ms"] for h in steady_huds if h["gpu_ms"] is not None]),
            "vram_mb": summarize([h["vram_used_mb"] for h in huds_post]),
            "res_counts": dict(Counter(h["res"] for h in huds_post)),
            "pso_last": huds_post[-1]["pso"] if huds_post else None,
        }
        if capture_png:
            png_path = SHOTS_DIR / f"scene{scene_id}_{scene_name}_{tier}.png"
            res["frame_capture"] = convert_frame_to_png(log_dir, png_path)
    else:
        res["diag"] = parse_diag(diag_dir)
    return res


def main():
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    SHOTS_DIR.mkdir(parents=True, exist_ok=True)
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    if not CFG_ORIG.exists():
        shutil.copy2(CFG_PATH, CFG_ORIG)

    try:
        warmup_scene(1, timeout=120)
        matrix = [
            (0, "quality", True),
            (0, "native", True),
            (0, "performance", False),
            (1, "quality", True),
            (1, "native", True),
        ]
        results = []
        for scene_id, tier, cap in matrix:
            print(f"=== Running scene={SCENES[scene_id]} tier={tier} ===")
            hud_res = run_pass(scene_id, tier, "hud", capture_png=cap)
            diag_res = run_pass(scene_id, tier, "diag", capture_png=False)
            combined = {"scene": SCENES[scene_id], "tier": tier, "hud_pass": hud_res, "diag_pass": diag_res}
            results.append(combined)
            fps_p50 = hud_res["hud"]["fps"].get("p50")
            fms_p50 = hud_res["hud"]["frame_ms"].get("p50")
            gpu_p50 = diag_res["diag"].get("gpu_union_ms", {}).get("p50")
            cpu_p50 = diag_res["diag"].get("execute_ms", {}).get("p50")
            enc_p50 = diag_res["diag"].get("enc_create_rc_ms", {}).get("p50")
            tgts = diag_res["diag"].get("targets_unique")
            print(
                f"  -> FPS p50={fps_p50} ({fms_p50} ms) | gpu_union p50={gpu_p50} ms | "
                f"execute p50={cpu_p50} ms | EncCreate p50={enc_p50} ms | "
                f"errs={len(hud_res['d3d12_errors']) + len(diag_res['d3d12_errors'])}"
            )
            print(f"  -> targets={tgts}")
            if cap:
                print(f"  -> capture={hud_res.get('frame_capture')}")

        (FSR_DIR / "summary_v133.json").write_text(json.dumps(results, indent=2))
        print("SAVED", FSR_DIR / "summary_v133.json")
    finally:
        shutil.copy2(CFG_ORIG, CFG_PATH)
        kill_wineserver()


if __name__ == "__main__":
    main()
