from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import pathlib
import shutil
import struct
import tempfile
import urllib.request
from typing import Callable, Dict, Mapping, MutableMapping, Optional, Sequence

from .libraries import scan_steam_libraries
from .paths import resolve_managed_path
from .steam_dxvk import SteamDxvkIsolation, locate_dxvk_and_dxgi_sources
from .steam_policy import CefMode, main_process_arguments
from .steam_state import SteamCfgState
from .steam_winmm import PROXY_MANIFEST, SteamWinMMProxy


STEAM_SETUP_URL = "https://cdn.akamai.steamstatic.com/client/installer/SteamSetup.exe"
MANIFEST_NAME = "port86-helper.json"
REAL_HELPER_NAME = "steamwebhelper_real.exe"


class SteamError(RuntimeError):
    pass


@dataclasses.dataclass(frozen=True)
class LaunchPlan:
    argv: tuple[str, ...]
    cwd: str
    env: Dict[str, str]

    def as_dict(self) -> Dict[str, object]:
        return {"argv": list(self.argv), "cwd": self.cwd, "env": dict(self.env)}


def _sha256(path: pathlib.Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _atomic_copy(source: pathlib.Path, destination: pathlib.Path) -> None:
    fd, temporary = tempfile.mkstemp(prefix=f".{destination.name}.", dir=str(destination.parent))
    os.close(fd)
    temp_path = pathlib.Path(temporary)
    try:
        shutil.copyfile(source, temp_path)
        temp_path.chmod(0o755)
        os.replace(temp_path, destination)
    finally:
        try:
            temp_path.unlink()
        except FileNotFoundError:
            pass


def _write_json_atomic(path: pathlib.Path, payload: Mapping[str, object]) -> None:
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


def _pe_machine(path: pathlib.Path) -> Optional[int]:
    try:
        data = path.read_bytes()[:4096]
        if len(data) < 64 or data[:2] != b"MZ":
            return None
        offset = struct.unpack_from("<I", data, 0x3C)[0]
        if offset + 6 > len(data) or data[offset : offset + 4] != b"PE\0\0":
            return None
        return struct.unpack_from("<H", data, offset + 4)[0]
    except (OSError, struct.error):
        return None


class SteamService:
    def __init__(
        self,
        *,
        prefix: pathlib.Path | str,
        wrapper64: pathlib.Path | str,
        wrapper32: pathlib.Path | str,
        proxy64: Optional[pathlib.Path | str] = None,
        proxy32: Optional[pathlib.Path | str] = None,
        wine: Optional[pathlib.Path | str] = None,
        wine_root: Optional[pathlib.Path | str] = None,
        layers_dir: Optional[pathlib.Path | str] = None,
        runner: Optional[Callable[..., object]] = None,
        downloader: Optional[Callable[[str, pathlib.Path, Optional[str]], pathlib.Path]] = None,
        proxy_url: Optional[str] = None,
        base_env: Optional[MutableMapping[str, str]] = None,
        progress: Optional[Callable[[str, float], None]] = None,
    ) -> None:
        prefix_path = pathlib.Path(prefix).expanduser()
        self.prefix = resolve_managed_path(prefix_path, prefix_path.parent)
        self.wrapper64 = pathlib.Path(wrapper64).expanduser().resolve(strict=False)
        self.wrapper32 = pathlib.Path(wrapper32).expanduser().resolve(strict=False)
        self.proxy64 = (
            pathlib.Path(proxy64).expanduser().resolve(strict=False)
            if proxy64
            else None
        )
        self.proxy32 = (
            pathlib.Path(proxy32).expanduser().resolve(strict=False)
            if proxy32
            else None
        )
        self.wine = pathlib.Path(wine).expanduser().resolve(strict=False) if wine else None
        self.wine_root = (
            pathlib.Path(wine_root).expanduser().resolve(strict=False)
            if wine_root
            else (self.wine.parent.parent if self.wine is not None else None)
        )
        self.layers_dir = (
            pathlib.Path(layers_dir).expanduser().resolve(strict=False)
            if layers_dir
            else None
        )
        self.runner = runner
        self.downloader = downloader or self._download
        self.proxy_url = proxy_url
        self.base_env = dict(base_env or {})
        self.progress = progress or (lambda _phase, _value: None)

    def _report(self, phase: str, value: float) -> None:
        self.progress(phase, min(1.0, max(0.0, value)))

    def _run_process(self, argv: Sequence[str], *, timeout: float) -> tuple[int, str]:
        if self.runner is not None:
            return self.runner(list(argv), timeout=timeout)
        from .process import run_command

        env = dict(self.base_env or os.environ)
        env.update({"WINEPREFIX": str(self.prefix), "WINEARCH": "win64"})
        result = run_command(list(argv), env=env, timeout=timeout)
        return result.returncode, result.output

    def _ensure_prefix_layout(self) -> None:
        windows = self.prefix / "drive_c/windows"
        if (windows / "system32").is_dir():
            return
        self.prefix.mkdir(parents=True, exist_ok=True)
        if self.wine is None:
            raise SteamError("Wine executable is required to initialize the Steam prefix")
        rc, output = self._run_process(
            [str(self.wine), "wineboot", "--init"],
            timeout=180,
        )
        if rc != 0 or not (windows / "system32").is_dir():
            raise SteamError(
                f"Steam prefix initialization failed rc={rc}: {str(output)[-2000:]}"
            )

    def install_winmm_proxy(self) -> Dict[str, object]:
        if self.wine is None:
            raise SteamError("Wine executable is required for the Steam winmm proxy")
        if self.proxy64 is None or self.proxy32 is None:
            raise SteamError("Steam winmm proxy binaries are not configured")
        self._ensure_prefix_layout()
        proxy = SteamWinMMProxy(
            prefix=self.prefix,
            proxy64=self.proxy64,
            proxy32=self.proxy32,
        )
        self.remove_legacy_wrapper()
        result = proxy.install()
        rc, output = self._run_process(
            [
                str(self.wine),
                "regedit",
                "/S",
                str(result["registry_script"]),
            ],
            timeout=45,
        )
        if rc != 0:
            proxy.uninstall()
            raise SteamError(
                f"Steam winmm AppDefaults registry import failed rc={rc}: "
                f"{str(output)[-2000:]}"
            )
        root = self.steam_root()
        if root is not None:
            SteamCfgState.apply(root / "Steam.cfg", paused=False)
        return result

    def remove_legacy_wrapper(self) -> Dict[str, object]:
        root = self.steam_root()
        if root is None:
            return {"changed": False, "restored": []}
        changed = False
        restored: list[str] = []
        for directory in sorted((root / "bin/cef").glob("cef.win*")):
            helper = directory / "steamwebhelper.exe"
            real = directory / REAL_HELPER_NAME
            manifest = directory / MANIFEST_NAME
            if not real.is_file() or not manifest.is_file():
                continue
            _atomic_copy(real, helper)
            real.unlink(missing_ok=True)
            manifest.unlink(missing_ok=True)
            changed = True
            restored.append(str(helper))
        if not changed:
            SteamCfgState.apply(root / "Steam.cfg", paused=False)
        return {"changed": changed, "restored": restored}

    def steam_root(self) -> Optional[pathlib.Path]:
        candidates = (
            self.prefix / "drive_c/Program Files (x86)/Steam",
            self.prefix / "drive_c/Program Files/Steam",
        )
        for candidate in candidates:
            if (candidate / "steam.exe").is_file():
                return candidate.resolve()
        return None

    def _require_steam_root(self) -> pathlib.Path:
        root = self.steam_root()
        if root is None:
            raise SteamError("Steam is not installed in the managed container")
        return root

    def _download(self, url: str, destination: pathlib.Path, proxy: Optional[str]) -> pathlib.Path:
        destination.parent.mkdir(parents=True, exist_ok=True)
        handlers = [urllib.request.ProxyHandler({"http": proxy, "https": proxy})] if proxy else []
        opener = urllib.request.build_opener(*handlers)
        request = urllib.request.Request(url, headers={"User-Agent": "Port86-Steam-Fetcher"})
        temporary = destination.with_suffix(destination.suffix + ".tmp")
        try:
            with opener.open(request, timeout=120) as response, temporary.open("wb") as output:
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    output.write(chunk)
            if temporary.stat().st_size < 1_000_000:
                raise SteamError("Steam installer download is unexpectedly small")
            temporary.replace(destination)
        finally:
            temporary.unlink(missing_ok=True)
        return destination

    def install(
        self,
        installer: Optional[pathlib.Path | str] = None,
        *,
        timeout: float = 300.0,
    ) -> Dict[str, object]:
        existing = self.steam_root()
        if existing is not None:
            self._report("校验现有 Steam 容器", 0.15)
            proxy = self.install_winmm_proxy()
            self._report("Steam 容器已就绪", 1.0)
            return {
                "ok": True,
                "installed": True,
                "changed": bool(proxy["changed"]),
                "steam_root": str(existing),
                "proxy_installed": True,
            }
        if self.wine is None:
            raise SteamError("Wine executable is required for Steam installation")
        self._report("准备官方 Steam 安装器", 0.05)
        source = (
            pathlib.Path(installer).expanduser().resolve()
            if installer is not None
            else self.downloader(
                STEAM_SETUP_URL,
                self.prefix / "drive_c/Port86Downloads/SteamSetup.exe",
                self.proxy_url,
            )
        )
        if not pathlib.Path(source).is_file():
            raise SteamError(f"Steam installer not found: {source}")
        self._report("初始化隔离容器", 0.15)
        self._ensure_prefix_layout()
        self._report("部署 CEF 兼容代理", 0.3)
        proxy = self.install_winmm_proxy()
        self._report("安装 Steam 客户端", 0.45)
        rc, output = self._run_process(
            [str(self.wine), str(source), "/S"],
            timeout=timeout,
        )
        root = self.steam_root()
        if rc != 0 or root is None:
            raise SteamError(f"Steam installer failed rc={rc}: {str(output)[-2000:]}")
        self._report("校验首次启动兼容层", 0.9)
        proxy = self.install_winmm_proxy()
        self._report("Steam 安装完成", 1.0)
        return {
            "ok": True,
            "installed": True,
            "changed": True,
            "steam_root": str(root),
            "proxy_installed": True,
            "proxy_changed": bool(proxy["changed"]),
        }

    def _helper_arch(self, directory: pathlib.Path, helper: pathlib.Path) -> int:
        machine = _pe_machine(helper)
        if machine == 0x8664:
            return 64
        if machine == 0x014C:
            return 32
        lowered = directory.name.lower()
        if "64" in lowered:
            return 64
        if "win7" in lowered:
            return 32
        raise SteamError(f"cannot determine Steam WebHelper architecture: {helper}")

    def patch_webhelper(
        self,
        mode: CefMode,
        *,
        pause_updates: bool = True,
    ) -> Dict[str, object]:
        steam_root = self._require_steam_root()
        cef_root = steam_root / "bin/cef"
        directories = sorted(path for path in cef_root.glob("cef.win*") if path.is_dir())
        if not directories:
            raise SteamError(f"no CEF helper directories found under {cef_root}")
        changed = False
        patched = []
        for directory in directories:
            helper = directory / "steamwebhelper.exe"
            if not helper.is_file():
                continue
            arch = self._helper_arch(directory, helper)
            wrapper = self.wrapper64 if arch == 64 else self.wrapper32
            if not wrapper.is_file():
                raise SteamError(f"missing wrapper for {arch}-bit WebHelper: {wrapper}")
            real = directory / REAL_HELPER_NAME
            manifest_path = directory / MANIFEST_NAME
            wrapper_hash = _sha256(wrapper)
            current_hash = _sha256(helper)
            if real.is_file() and manifest_path.is_file() and current_hash == wrapper_hash:
                try:
                    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                except Exception:
                    manifest = {}
                if manifest.get("mode") != mode.value:
                    manifest.update(
                        {
                            "schema": 1,
                            "architecture": arch,
                            "mode": mode.value,
                            "real_helper": real.name,
                            "real_sha256": _sha256(real),
                            "wrapper_sha256": wrapper_hash,
                        }
                    )
                    _write_json_atomic(manifest_path, manifest)
                    changed = True
                patched.append(str(helper))
                continue
            if real.exists() and current_hash != wrapper_hash:
                previous = real.with_suffix(real.suffix + ".previous")
                try:
                    previous.unlink()
                except FileNotFoundError:
                    pass
                os.replace(real, previous)
                os.replace(helper, real)
            elif not real.exists():
                os.replace(helper, real)
            _atomic_copy(wrapper, helper)
            _write_json_atomic(
                manifest_path,
                {
                    "schema": 1,
                    "architecture": arch,
                    "mode": mode.value,
                    "real_helper": real.name,
                    "real_sha256": _sha256(real),
                    "wrapper_sha256": wrapper_hash,
                },
            )
            changed = True
            patched.append(str(helper))
        cfg = SteamCfgState.apply(steam_root / "Steam.cfg", paused=pause_updates)
        return {
            "ok": True,
            "changed": changed or cfg.changed,
            "mode": mode.value,
            "helpers": patched,
            "updates_paused": cfg.paused,
        }

    def set_updates_paused(self, paused: bool) -> Dict[str, object]:
        root = self._require_steam_root()
        result = SteamCfgState.apply(root / "Steam.cfg", paused=paused)
        return dataclasses.asdict(result)

    def prepare_launch(self) -> Dict[str, object]:
        dxvk_result = self.install_dxvk_isolation()
        if dxvk_result is not None:
            return dxvk_result
        return self.install_winmm_proxy()

    def install_dxvk_isolation(
        self,
        *,
        dxvk_dir: Optional[pathlib.Path | str] = None,
        include_winmm: bool = False,
    ) -> Optional[Dict[str, object]]:
        root = self.steam_root()
        if root is None or self.wine is None:
            return None
        sources = locate_dxvk_and_dxgi_sources(
            wine_root=self.wine_root,
            dxvk_dir=pathlib.Path(dxvk_dir) if dxvk_dir else None,
            layers_dir=self.layers_dir,
        )
        if sources is None:
            return None
        self._ensure_prefix_layout()
        self.remove_legacy_wrapper()
        isolation = SteamDxvkIsolation(
            prefix=self.prefix,
            steam_root=root,
            sources=sources,
        )
        result = isolation.install(include_winmm=include_winmm)
        rc, output = self._run_process(
            [
                str(self.wine),
                "regedit",
                "/S",
                str(result["registry_script"]),
            ],
            timeout=45,
        )
        if rc != 0:
            SteamDxvkIsolation.uninstall(self.prefix)
            raise SteamError(
                f"Steam DXVK AppDefaults registry import failed rc={rc}: "
                f"{str(output)[-2000:]}"
            )
        if not include_winmm and self.proxy64 is not None and self.proxy32 is not None:
            SteamWinMMProxy(
                prefix=self.prefix,
                proxy64=self.proxy64,
                proxy32=self.proxy32,
            ).uninstall()
        SteamCfgState.apply(root / "Steam.cfg", paused=False)
        result["dxvk_isolated"] = True
        return result

    def launch_plan(
        self,
        *,
        appid: Optional[str] = None,
        mode: CefMode = CefMode.IN_PROCESS_DISABLE_GPU,
        language: Optional[str] = None,
        base_env: Optional[MutableMapping[str, str]] = None,
    ) -> LaunchPlan:
        root = self._require_steam_root()
        if self.wine is None:
            raise SteamError("Wine executable is required for Steam launch")
        dxvk_isolated = SteamDxvkIsolation.is_installed(self.prefix)
        args = [
            str(self.wine),
            str(root / "steam.exe"),
        ]
        if not dxvk_isolated:
            args.extend(main_process_arguments(mode))
        if language:
            args.extend(["-language", language])
        if appid:
            args.extend(["-silent", "-applaunch", str(appid)])
        env = dict(base_env or os.environ)
        env["WINEPREFIX"] = str(self.prefix)
        if not dxvk_isolated:
            env["PORT86_CEF_MODE"] = mode.value
        else:
            env.pop("PORT86_CEF_MODE", None)
        return LaunchPlan(argv=tuple(args), cwd=str(root), env=env)

    def scan_games(self, *, steam_root: Optional[pathlib.Path | str] = None) -> Dict[str, object]:
        root = (
            pathlib.Path(steam_root).expanduser().resolve(strict=False)
            if steam_root is not None
            else self.steam_root()
        )
        if root is None or not root.is_dir():
            return {"libraries": [], "apps": [], "skipped": []}
        scan = scan_steam_libraries(root)
        return {
            "libraries": [
                {"path": str(library.path), "apps": list(library.apps)}
                for library in scan.libraries
            ],
            "apps": [dataclasses.asdict(app) for app in scan.apps],
            "skipped": [dataclasses.asdict(app) for app in scan.skipped],
        }

    def status(self) -> Dict[str, object]:
        root = self.steam_root()
        if root is None:
            return {
                "installed": False,
                "steam_root": None,
                "updates_paused": False,
                "patched_helpers": 0,
                "proxy_installed": False,
                "dxvk_isolated": False,
                "games": 0,
            }
        helpers = []
        for directory in sorted((root / "bin/cef").glob("cef.win*")):
            manifest = directory / MANIFEST_NAME
            if manifest.is_file():
                helpers.append(str(directory / "steamwebhelper.exe"))
        cfg = SteamCfgState.read(root / "Steam.cfg")
        scan = scan_steam_libraries(root)
        proxy_manifest = self.prefix / PROXY_MANIFEST
        return {
            "installed": True,
            "steam_root": str(root),
            "updates_paused": cfg.paused,
            "patched_helpers": len(helpers),
            "proxy_installed": proxy_manifest.is_file(),
            "dxvk_isolated": SteamDxvkIsolation.is_installed(self.prefix),
            "games": len(scan.apps),
        }
