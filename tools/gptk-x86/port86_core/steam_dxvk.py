from __future__ import annotations

import hashlib
import json
import os
import pathlib
import tempfile
from typing import Dict, List, Mapping, Optional, Sequence

from .paths import PathGuardError


STEAM_DXVK_MANIFEST = "drive_c/Port86/steam-dxvk.json"
STEAM_DXVK_REGISTRY_SCRIPT = "drive_c/Port86/steam-dxvk-appdefaults.reg"
STEAM_DXVK_DLLS = ("d3d10core.dll", "d3d11.dll", "dxgi.dll")
STEAM_DXVK_OVERRIDE_STEMS = ("d3d10core", "d3d11", "dxgi")
WINE_BUILTIN_SIGNATURE = b"Wine builtin DLL"


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: pathlib.Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def strip_wine_builtin_tag(data: bytes) -> bytes:
    """Clear Wine's DOS-stub 'Wine builtin DLL' marker so Wine loads the PE as app-local native.

    Gcenx DXVK-macOS *-builtin.tar.gz DLLs and stock Wine dxgi.dll carry the 16-byte
    'Wine builtin DLL' signature at offset 0x40. When copied into an application directory
    (e.g. Steam/bin/cef/cef.win64/), Wine ntdll treats any PE with that marker as a fake
    builtin and redirects the load back to WINEDLLDIR0 (D3DMetal-x86). Zeroing those 16
    DOS-stub bytes turns the copy into a standard native PE without altering code or imports.
    """

    if (
        len(data) >= 0x40 + len(WINE_BUILTIN_SIGNATURE)
        and data[:2] == b"MZ"
        and data[0x40 : 0x40 + len(WINE_BUILTIN_SIGNATURE)] == WINE_BUILTIN_SIGNATURE
    ):
        buf = bytearray(data)
        buf[0x40 : 0x40 + len(WINE_BUILTIN_SIGNATURE)] = b"\x00" * len(WINE_BUILTIN_SIGNATURE)
        return bytes(buf)
    return data


def _atomic_write_bytes(destination: pathlib.Path, data: bytes, *, mode: int = 0o755) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{destination.name}.", dir=str(destination.parent))
    temp_path = pathlib.Path(temporary)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        temp_path.chmod(mode)
        os.replace(temp_path, destination)
    finally:
        try:
            temp_path.unlink()
        except FileNotFoundError:
            pass


def _write_json_atomic(path: pathlib.Path, payload: Mapping[str, object]) -> None:
    raw = (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8")
    _atomic_write_bytes(path, raw, mode=0o644)


def locate_dxvk_and_dxgi_sources(
    *,
    wine_root: Optional[pathlib.Path] = None,
    dxvk_dir: Optional[pathlib.Path] = None,
    layers_dir: Optional[pathlib.Path] = None,
) -> Optional[Dict[str, pathlib.Path]]:
    """Find DXVK-macOS (d3d11.dll, d3d10core.dll) and stock Wine dxgi.dll (x86_64)."""

    dxvk_candidates: List[pathlib.Path] = []
    if dxvk_dir is not None:
        base = pathlib.Path(dxvk_dir).expanduser()
        dxvk_candidates.extend([base / "x86_64-windows", base / "x64", base])
    if layers_dir is not None:
        lbase = pathlib.Path(layers_dir).expanduser() / "dxvk"
        dxvk_candidates.extend([lbase / "x86_64-windows", lbase / "x64"])
    if wine_root is not None:
        wroot = pathlib.Path(wine_root).expanduser().resolve(strict=False)
        # WineCX bundle layout: <bundle>/engine alongside <bundle>/frameworks/renderer/dxvk/wine
        fw_dxvk = wroot.parent / "frameworks" / "renderer" / "dxvk" / "wine" / "x86_64-windows"
        dxvk_candidates.append(fw_dxvk)

    found_d3d11: Optional[pathlib.Path] = None
    found_d3d10core: Optional[pathlib.Path] = None
    for cand in dxvk_candidates:
        d11 = cand / "d3d11.dll"
        d10 = cand / "d3d10core.dll"
        if d11.is_file() and d10.is_file():
            found_d3d11 = d11.resolve()
            found_d3d10core = d10.resolve()
            break
    if found_d3d11 is None or found_d3d10core is None:
        return None

    found_dxgi: Optional[pathlib.Path] = None
    # Prefer DXVK-provided dxgi.dll if present, otherwise use Wine's stock dxgi.dll (NOT D3DMetal overlay).
    sibling_dxgi = found_d3d11.parent / "dxgi.dll"
    if sibling_dxgi.is_file():
        found_dxgi = sibling_dxgi.resolve()
    elif wine_root is not None:
        wroot = pathlib.Path(wine_root).expanduser().resolve(strict=False)
        stock_dxgi = wroot / "lib" / "wine" / "x86_64-windows" / "dxgi.dll"
        if stock_dxgi.is_file():
            found_dxgi = stock_dxgi.resolve()
    if found_dxgi is None:
        return None

    return {
        "d3d11.dll": found_d3d11,
        "d3d10core.dll": found_d3d10core,
        "dxgi.dll": found_dxgi,
    }


def _assert_not_crossover_path(path: pathlib.Path) -> pathlib.Path:
    resolved = path.expanduser().resolve(strict=False)
    protected = (
        pathlib.Path("/Applications/CrossOver.app").resolve(strict=False),
        (pathlib.Path.home() / "Library/Application Support/CrossOver").resolve(strict=False),
    )
    for root in protected:
        if resolved == root or root in resolved.parents:
            raise PathGuardError(f"protected CrossOver path is not writable: {resolved}")
    return resolved


class SteamDxvkIsolation:
    """Isolate steamwebhelper.exe to app-local DXVK-macOS while keeping games on D3DMetal-x86."""

    def __init__(
        self,
        *,
        prefix: pathlib.Path | str,
        steam_root: pathlib.Path | str,
        sources: Mapping[str, pathlib.Path],
    ) -> None:
        self.prefix = _assert_not_crossover_path(pathlib.Path(prefix))
        self.steam_root = _assert_not_crossover_path(pathlib.Path(steam_root))
        self.sources = {k: pathlib.Path(v).expanduser().resolve(strict=False) for k, v in sources.items()}

    @staticmethod
    def manifest_path(prefix: pathlib.Path | str) -> pathlib.Path:
        return pathlib.Path(prefix).expanduser() / STEAM_DXVK_MANIFEST

    @staticmethod
    def is_installed(prefix: pathlib.Path | str) -> bool:
        manifest = SteamDxvkIsolation.manifest_path(prefix)
        if not manifest.is_file():
            return False
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
        except Exception:
            return False
        dirs = data.get("cef_dirs") or []
        if not isinstance(dirs, list) or not dirs:
            return False
        for raw_dir in dirs:
            cdir = pathlib.Path(str(raw_dir))
            if not all((cdir / dll).is_file() for dll in STEAM_DXVK_DLLS):
                return False
        return True

    def _cef_dirs(self) -> List[pathlib.Path]:
        cef_root = self.steam_root / "bin" / "cef"
        if not cef_root.is_dir():
            return []
        dirs: List[pathlib.Path] = []
        for entry in sorted(cef_root.glob("cef.win*")):
            if entry.is_dir() and "64" in entry.name.lower() and (entry / "steamwebhelper.exe").is_file():
                dirs.append(entry.resolve())
        return dirs

    @staticmethod
    def registry_script_content(*, include_winmm: bool = False) -> str:
        lines = [
            "Windows Registry Editor Version 5.00",
            "",
            "[HKEY_CURRENT_USER\\Software\\Wine\\AppDefaults\\steamwebhelper.exe\\DllOverrides]",
            '"d3d10core"="native,builtin"',
            '"d3d11"="native,builtin"',
            '"dxgi"="native,builtin"',
        ]
        if include_winmm:
            lines.append('"winmm"="native,builtin"')
        else:
            lines.append('"winmm"=-')
        lines.append("")
        return "\r\n".join(lines)

    def write_registry_script(self, *, include_winmm: bool = False) -> pathlib.Path:
        script = self.prefix / STEAM_DXVK_REGISTRY_SCRIPT
        script.parent.mkdir(parents=True, exist_ok=True)
        script.write_text(
            self.registry_script_content(include_winmm=include_winmm),
            encoding="utf-16",
        )
        return script

    def install(self, *, include_winmm: bool = False) -> Dict[str, object]:
        cef_dirs = self._cef_dirs()
        if not cef_dirs:
            raise RuntimeError(f"no 64-bit Steam CEF directories found under {self.steam_root / 'bin/cef'}")

        prepared: Dict[str, tuple[bytes, str]] = {}
        for name in STEAM_DXVK_DLLS:
            src = self.sources.get(name)
            if src is None or not src.is_file():
                raise RuntimeError(f"missing required Steam DXVK source DLL: {name}")
            payload = strip_wine_builtin_tag(src.read_bytes())
            prepared[name] = (payload, _sha256_bytes(payload))

        changed = False
        installed_dirs: List[str] = []
        for cdir in cef_dirs:
            installed_dirs.append(str(cdir))
            for name, (payload, expected_hash) in prepared.items():
                dst = cdir / name
                if dst.is_file() and _sha256_file(dst) == expected_hash:
                    continue
                _atomic_write_bytes(dst, payload, mode=0o755)
                changed = True

        manifest_path = self.prefix / STEAM_DXVK_MANIFEST
        expected_manifest = {
            "schema": 1,
            "cef_dirs": installed_dirs,
            "dll_sha256": {name: h for name, (_, h) in prepared.items()},
            "sources": {name: str(self.sources[name]) for name in STEAM_DXVK_DLLS},
            "registry": "HKCU\\Software\\Wine\\AppDefaults\\steamwebhelper.exe\\DllOverrides",
            "overrides": {stem: "native,builtin" for stem in STEAM_DXVK_OVERRIDE_STEMS},
            "include_winmm": include_winmm,
        }
        current = None
        if manifest_path.is_file():
            try:
                current = json.loads(manifest_path.read_text(encoding="utf-8"))
            except Exception:
                current = None
        if current != expected_manifest:
            _write_json_atomic(manifest_path, expected_manifest)
            changed = True

        reg_script = self.write_registry_script(include_winmm=include_winmm)
        return {
            "ok": True,
            "changed": changed,
            "cef_dirs": installed_dirs,
            "manifest": str(manifest_path),
            "registry_script": str(reg_script),
            "include_winmm": include_winmm,
        }

    @staticmethod
    def uninstall(prefix: pathlib.Path | str) -> Dict[str, object]:
        prefix_path = pathlib.Path(prefix).expanduser()
        manifest_path = prefix_path / STEAM_DXVK_MANIFEST
        removed: List[str] = []
        changed = False
        if manifest_path.is_file():
            try:
                data = json.loads(manifest_path.read_text(encoding="utf-8"))
            except Exception:
                data = {}
            for raw_dir in data.get("cef_dirs") or []:
                cdir = pathlib.Path(str(raw_dir))
                for name in STEAM_DXVK_DLLS:
                    target = cdir / name
                    if target.is_file():
                        target.unlink()
                        removed.append(str(target))
                        changed = True
            manifest_path.unlink(missing_ok=True)
            changed = True
        reg_script = prefix_path / STEAM_DXVK_REGISTRY_SCRIPT
        if reg_script.exists():
            reg_script.unlink()
            changed = True
        return {"ok": True, "changed": changed, "removed": removed}
