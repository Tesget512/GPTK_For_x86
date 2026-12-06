from __future__ import annotations

import datetime
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import time
from typing import Any, Dict, List, Optional


TEMPLATE_MARKER = ".port86-template.json"
TEMPLATE_SCHEMA_VERSION = 2


def _wine_fingerprint(wine_root: pathlib.Path) -> str:
    resolved = wine_root.expanduser().resolve(strict=False)
    candidates = (
        resolved / "bin" / "wine",
        resolved / "bin" / "wine64",
        resolved / "bin" / "wineloader",
    )
    stat_sig = ""
    for binary in candidates:
        if binary.is_file():
            try:
                st = binary.stat()
                stat_sig = f"{binary.name}:{st.st_size}:{int(st.st_mtime)}"
                break
            except OSError:
                pass
    payload = f"{resolved}|{stat_sig}".encode("utf-8", errors="replace")
    return hashlib.sha256(payload).hexdigest()[:12]


def template_key(
    *,
    wine_root: pathlib.Path,
    preset: str,
    font_mode: str,
    font_smooth: str,
    cjk_fonts: bool,
    dpi: Optional[int],
    no_winetricks: bool,
) -> str:
    wfp = _wine_fingerprint(wine_root)
    eff_dpi = dpi if dpi is not None else 96
    wt_tag = "nowt" if no_winetricks else (preset or "standard")
    font_tag = f"{font_mode}-{font_smooth}-{'cjk' if cjk_fonts else 'nocjk'}"
    raw = f"v{TEMPLATE_SCHEMA_VERSION}|{wfp}|{wt_tag}|{font_tag}|dpi{eff_dpi}"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:10]
    safe_wt = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in wt_tag)
    return f"tpl-v{TEMPLATE_SCHEMA_VERSION}-{safe_wt}-dpi{eff_dpi}-{wfp[:6]}-{digest}"


def find_ready_template(templates_dir: pathlib.Path, key: str) -> Optional[pathlib.Path]:
    candidate = templates_dir / key
    marker = candidate / TEMPLATE_MARKER
    if not candidate.is_dir() or not marker.is_file():
        return None
    if not (candidate / "system.reg").is_file() or not (candidate / "drive_c" / "windows" / "system32").is_dir():
        return None
    try:
        meta = json.loads(marker.read_text(encoding="utf-8"))
        if meta.get("status") == "ready" and meta.get("schema_version") == TEMPLATE_SCHEMA_VERSION:
            return candidate
    except Exception:
        return None
    return None


def _apfs_clone_tree(src: pathlib.Path, dst: pathlib.Path) -> tuple[bool, int]:
    started = time.perf_counter()
    cow_used = True
    proc = subprocess.run(["/bin/cp", "-cRP", str(src), str(dst)], capture_output=True, text=True, timeout=300)
    if proc.returncode != 0:
        if dst.exists() or dst.is_symlink():
            shutil.rmtree(dst, ignore_errors=True)
        cow_used = False
        fallback = subprocess.run(["/bin/cp", "-RP", str(src), str(dst)], capture_output=True, text=True, timeout=300)
        if fallback.returncode != 0:
            if dst.exists() or dst.is_symlink():
                shutil.rmtree(dst, ignore_errors=True)
            detail = fallback.stderr.strip() or proc.stderr.strip() or f"cp exited {fallback.returncode}"
            raise RuntimeError(f"failed to clone template: {detail}")
    elapsed_ms = int(round((time.perf_counter() - started) * 1000))
    return cow_used, elapsed_ms


def clone_from_template(template_dir: pathlib.Path, dest_prefix: pathlib.Path) -> Dict[str, Any]:
    dest_prefix.parent.mkdir(parents=True, exist_ok=True)
    if dest_prefix.exists():
        if dest_prefix.is_dir() and not any(dest_prefix.iterdir()):
            dest_prefix.rmdir()
        else:
            raise RuntimeError(f"destination prefix is not empty: {dest_prefix}")
    cow_used, elapsed_ms = _apfs_clone_tree(template_dir, dest_prefix)
    marker = dest_prefix / TEMPLATE_MARKER
    if marker.exists():
        try:
            marker.unlink()
        except OSError:
            pass
    return {
        "cow_used": cow_used,
        "elapsed_ms": elapsed_ms,
        "template_dir": str(template_dir),
    }


def save_template_from_prefix(
    src_prefix: pathlib.Path,
    templates_dir: pathlib.Path,
    key: str,
    metadata: Dict[str, Any],
) -> Dict[str, Any]:
    templates_dir.mkdir(parents=True, exist_ok=True)
    target = templates_dir / key
    if find_ready_template(templates_dir, key) is not None:
        return {"saved": False, "already_ready": True, "template_dir": str(target)}
    staging = templates_dir / f".staging-{key}-{os.getpid()}-{int(time.time() * 1000)}"
    try:
        cow_used, elapsed_ms = _apfs_clone_tree(src_prefix, staging)
        marker_data = dict(metadata)
        marker_data.update(
            {
                "schema_version": TEMPLATE_SCHEMA_VERSION,
                "key": key,
                "status": "ready",
                "cow_used": cow_used,
                "saved_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            }
        )
        (staging / TEMPLATE_MARKER).write_text(
            json.dumps(marker_data, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        if target.exists():
            shutil.rmtree(target, ignore_errors=True)
        os.replace(staging, target)
        return {
            "saved": True,
            "cow_used": cow_used,
            "elapsed_ms": elapsed_ms,
            "template_dir": str(target),
        }
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def list_templates(templates_dir: pathlib.Path) -> List[Dict[str, Any]]:
    if not templates_dir.is_dir():
        return []
    items: List[Dict[str, Any]] = []
    for child in sorted(templates_dir.iterdir(), key=lambda p: p.name.lower()):
        if not child.is_dir() or child.name.startswith("."):
            continue
        marker = child / TEMPLATE_MARKER
        meta: Dict[str, Any] = {}
        if marker.is_file():
            try:
                loaded = json.loads(marker.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    meta = loaded
            except Exception:
                meta = {}
        items.append(
            {
                "key": child.name,
                "path": str(child),
                "ready": meta.get("status") == "ready",
                "preset": meta.get("preset"),
                "wine_root": meta.get("wine_root"),
                "font_mode": meta.get("font_mode"),
                "dpi": meta.get("dpi"),
                "saved_at": meta.get("saved_at"),
            }
        )
    return items


def clean_templates(templates_dir: pathlib.Path) -> int:
    if not templates_dir.is_dir():
        return 0
    removed = 0
    for child in list(templates_dir.iterdir()):
        if child.is_dir():
            shutil.rmtree(child, ignore_errors=True)
            removed += 1
        else:
            try:
                child.unlink()
                removed += 1
            except OSError:
                pass
    return removed
