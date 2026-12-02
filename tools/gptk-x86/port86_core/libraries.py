from __future__ import annotations

import dataclasses
import pathlib
from typing import Dict, List, Optional

from .vdf import VDFError, parse_vdf


@dataclasses.dataclass(frozen=True)
class SteamLibrary:
    path: pathlib.Path
    apps: tuple[str, ...] = ()


@dataclasses.dataclass(frozen=True)
class SteamApp:
    appid: str
    name: str
    installdir: str
    library_path: str
    install_path: str
    state_flags: int
    installed: bool
    manifest_path: str


@dataclasses.dataclass(frozen=True)
class SkippedSteamApp:
    appid: str
    reason: str
    manifest_path: str


@dataclasses.dataclass(frozen=True)
class SteamLibraryScan:
    libraries: tuple[SteamLibrary, ...]
    apps: tuple[SteamApp, ...]
    skipped: tuple[SkippedSteamApp, ...]


def _load_vdf(path: pathlib.Path) -> Optional[Dict[str, object]]:
    try:
        return parse_vdf(path.read_text(encoding="utf-8"))
    except (OSError, VDFError):
        return None


def _resolve_library_path(steam_root: pathlib.Path, raw_path: str) -> pathlib.Path:
    raw_path = raw_path.strip()
    is_windows_drive = (
        len(raw_path) >= 2
        and raw_path[1] == ":"
        and raw_path[0].isalpha()
        and (len(raw_path) == 2 or raw_path[2] in "\\/")
    )
    if is_windows_drive:
        drive_c = next(
            (parent for parent in steam_root.parents if parent.name == "drive_c"),
            None,
        )
        if drive_c is not None:
            drive = raw_path[0].lower()
            relative = raw_path[2:].lstrip("\\/").replace("\\", "/")
            candidate = drive_c.parent / "dosdevices" / f"{drive}:" / relative
            if candidate.exists() or drive != "c":
                return candidate.resolve(strict=False)
            return (drive_c / relative).resolve(strict=False)
    return pathlib.Path(raw_path).expanduser().resolve(strict=False)


def _library_paths(steam_root: pathlib.Path) -> List[pathlib.Path]:
    candidates = [
        steam_root / "config/libraryfolders.vdf",
        steam_root / "steamapps/libraryfolders.vdf",
    ]
    paths: List[pathlib.Path] = [steam_root.resolve()]
    for candidate in candidates:
        if not candidate.is_file():
            continue
        parsed = _load_vdf(candidate)
        if not parsed:
            continue
        root = parsed.get("libraryfolders")
        if not isinstance(root, dict):
            continue
        for entry in root.values():
            if not isinstance(entry, dict):
                continue
            raw_path = entry.get("path")
            if isinstance(raw_path, str) and raw_path.strip():
                paths.append(_resolve_library_path(steam_root, raw_path))
        break
    deduped: List[pathlib.Path] = []
    seen = set()
    for path in paths:
        key = str(path)
        if key not in seen:
            seen.add(key)
            deduped.append(path)
    return deduped


def _manifest_app(manifest_path: pathlib.Path, library: pathlib.Path) -> SteamApp | SkippedSteamApp:
    parsed = _load_vdf(manifest_path)
    if not parsed or not isinstance(parsed.get("AppState"), dict):
        appid = manifest_path.stem.removeprefix("appmanifest_")
        return SkippedSteamApp(appid, "manifest_invalid", str(manifest_path))
    app_state = parsed["AppState"]
    assert isinstance(app_state, dict)
    raw_appid = str(app_state.get("appid") or manifest_path.stem.removeprefix("appmanifest_"))
    try:
        state_flags = int(str(app_state.get("StateFlags") or "0"))
    except ValueError:
        state_flags = 0
    installdir = str(app_state.get("installdir") or "")
    install_path = (library / "steamapps" / "common" / installdir).resolve(strict=False)
    installed = bool(state_flags & 4) and bool(installdir) and install_path.is_dir()
    if not installed:
        reason = "install_missing" if state_flags & 4 else "not_fully_installed"
        return SkippedSteamApp(raw_appid, reason, str(manifest_path))
    return SteamApp(
        appid=raw_appid,
        name=str(app_state.get("name") or raw_appid),
        installdir=installdir,
        library_path=str(library),
        install_path=str(install_path),
        state_flags=state_flags,
        installed=True,
        manifest_path=str(manifest_path),
    )


def scan_steam_libraries(steam_root: pathlib.Path | str) -> SteamLibraryScan:
    root = pathlib.Path(steam_root).expanduser().resolve(strict=False)
    libraries = _library_paths(root)
    apps: List[SteamApp] = []
    skipped: List[SkippedSteamApp] = []
    seen_appids = set()
    records: List[SteamLibrary] = []
    for library in libraries:
        manifests = sorted((library / "steamapps").glob("appmanifest_*.acf"))
        appids: List[str] = []
        for manifest in manifests:
            parsed = _load_vdf(manifest)
            app_state = parsed.get("AppState") if parsed else None
            appid = ""
            if isinstance(app_state, dict):
                appid = str(app_state.get("appid") or "")
            if not appid:
                appid = manifest.stem.removeprefix("appmanifest_")
            appids.append(appid)
            if appid in seen_appids:
                continue
            result = _manifest_app(manifest, library)
            if isinstance(result, SteamApp):
                apps.append(result)
                seen_appids.add(result.appid)
            else:
                skipped.append(result)
                seen_appids.add(result.appid)
        records.append(SteamLibrary(path=library, apps=tuple(appids)))
    apps.sort(key=lambda item: (item.name.lower(), item.appid))
    skipped.sort(key=lambda item: item.appid)
    return SteamLibraryScan(
        libraries=tuple(records),
        apps=tuple(apps),
        skipped=tuple(skipped),
    )
