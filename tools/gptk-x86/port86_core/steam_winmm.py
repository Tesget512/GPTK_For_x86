from __future__ import annotations

import hashlib
import json
import os
import pathlib
import shutil
import tempfile
from typing import Dict, List, Mapping


PROXY_MANIFEST = "drive_c/Port86/steam-winmm-proxy.json"
REGISTRY_SCRIPT = "drive_c/Port86/steam-winmm-overrides.reg"


def _sha256(path: pathlib.Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _looks_like_winmm_proxy(path: pathlib.Path) -> bool:
    try:
        data = path.read_bytes()
    except OSError:
        return False
    return b"winmm_orig.CloseDriver" in data


def _atomic_copy(source: pathlib.Path, destination: pathlib.Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(
        prefix=f".{destination.name}.",
        dir=str(destination.parent),
    )
    os.close(fd)
    temporary_path = pathlib.Path(temporary)
    try:
        shutil.copyfile(source, temporary_path)
        temporary_path.chmod(0o755)
        os.replace(temporary_path, destination)
    finally:
        temporary_path.unlink(missing_ok=True)


def _write_json_atomic(path: pathlib.Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass


class SteamWinMMProxy:
    """Install a container-scoped native winmm proxy without touching Steam."""

    def __init__(
        self,
        *,
        prefix: pathlib.Path | str,
        proxy64: pathlib.Path | str,
        proxy32: pathlib.Path | str,
    ) -> None:
        self.prefix = pathlib.Path(prefix).expanduser().resolve(strict=False)
        self.proxy64 = pathlib.Path(proxy64).expanduser().resolve(strict=False)
        self.proxy32 = pathlib.Path(proxy32).expanduser().resolve(strict=False)

    def _targets(self) -> List[tuple[str, pathlib.Path, pathlib.Path]]:
        windows = self.prefix / "drive_c/windows"
        candidates = (
            ("64", windows / "system32", self.proxy64),
            ("32", windows / "syswow64", self.proxy32),
        )
        return [
            (arch, directory / "winmm.dll", proxy)
            for arch, directory, proxy in candidates
            if directory.is_dir()
        ]

    def registry_script(self) -> str:
        return (
            "Windows Registry Editor Version 5.00\r\n\r\n"
            "[HKEY_CURRENT_USER\\Software\\Wine\\AppDefaults\\steamwebhelper.exe\\DllOverrides]\r\n"
            '"winmm"="native,builtin"\r\n'
        )

    def write_registry_script(self) -> pathlib.Path:
        path = self.prefix / REGISTRY_SCRIPT
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8", newline="") as stream:
            stream.write(self.registry_script())
        return path

    def install(self) -> Dict[str, object]:
        changed = False
        installed: List[str] = []
        hashes: Dict[str, str] = {}
        targets = self._targets()
        if not targets:
            raise RuntimeError(f"no Wine system DLL directories under {self.prefix}")
        planned: List[tuple[str, pathlib.Path, pathlib.Path, str, bool]] = []
        for arch, target, proxy in targets:
            if not target.is_file():
                raise RuntimeError(f"missing Wine original {target}")
            if not proxy.is_file():
                raise RuntimeError(f"missing {arch}-bit winmm proxy: {proxy}")
            original = target.with_name("winmm_orig.dll")
            proxy_hash = _sha256(proxy)
            target_is_current_proxy = _sha256(target) == proxy_hash
            target_is_any_proxy = target_is_current_proxy or _looks_like_winmm_proxy(target)
            if target_is_any_proxy and not original.is_file():
                raise RuntimeError(
                    f"{target} is already a Port86 proxy but {original} is missing"
                )
            if original.is_file() and _looks_like_winmm_proxy(original):
                raise RuntimeError(
                    f"{original} is corrupted (contains winmm_orig forwarder loop); restore genuine Wine winmm.dll"
                )
            planned.append((arch, target, proxy, proxy_hash, target_is_current_proxy, target_is_any_proxy))
        for arch, target, proxy, proxy_hash, target_is_current_proxy, target_is_any_proxy in planned:
            original = target.with_name("winmm_orig.dll")
            hashes[arch] = proxy_hash
            if not target_is_current_proxy or not original.is_file():
                if not target_is_any_proxy:
                    _atomic_copy(target, original)
                _atomic_copy(proxy, target)
                changed = True
            installed.append(arch)
        installed.sort()
        manifest_path = self.prefix / PROXY_MANIFEST
        expected = {
            "schema": 1,
            "architectures": installed,
            "proxy_sha256": hashes,
            "registry": "HKCU\\Software\\Wine\\AppDefaults\\steamwebhelper.exe\\DllOverrides",
            "override": "native,builtin",
        }
        current = None
        if manifest_path.is_file():
            try:
                current = json.loads(manifest_path.read_text(encoding="utf-8"))
            except Exception:
                current = None
        if current != expected:
            _write_json_atomic(manifest_path, expected)
            changed = True
        self.write_registry_script()
        return {
            "ok": True,
            "changed": changed,
            "installed": installed,
            "manifest": str(manifest_path),
            "registry_script": str(self.prefix / REGISTRY_SCRIPT),
        }

    def uninstall(self) -> Dict[str, object]:
        changed = False
        restored: List[str] = []
        for arch, target, _proxy in self._targets():
            original = target.with_name("winmm_orig.dll")
            if not original.is_file():
                continue
            _atomic_copy(original, target)
            original.unlink()
            restored.append(arch)
            changed = True
        manifest = self.prefix / PROXY_MANIFEST
        registry = self.prefix / REGISTRY_SCRIPT
        for path in (manifest, registry):
            if path.exists():
                path.unlink()
                changed = True
        return {
            "ok": True,
            "changed": changed,
            "restored": sorted(restored),
        }
