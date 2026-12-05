from __future__ import annotations

import dataclasses
import pathlib
from typing import Callable, Dict, Iterable, List, MutableMapping, Optional, Sequence, Tuple

from .process import run_command


STANDARD_VERBS = (
    "corefonts",
    "vcrun2022",
    "d3dcompiler_47",
    "d3dcompiler_43",
    "d3dx11_43",
    "faudio",
)

EXTENDED_WINETRICKS_PRESETS: Dict[str, Tuple[str, ...]] = {
    "standard": STANDARD_VERBS,
    "game": ("vcrun2022", "d3dcompiler_47", "d3dcompiler_43", "xinput"),
    "galgame": ("vcrun2022", "d3dcompiler_47", "quartz", "lavfilters", "cjkfonts"),
    "app": ("vcrun2022", "riched20", "gdiplus", "corefonts"),
    "media": ("mf", "quartz", "lavfilters", "faudio"),
}


def read_installed_verbs(
    prefix_root: pathlib.Path | str,
    recorded: Iterable[str] = (),
) -> Tuple[str, ...]:
    """Merge metadata-recorded verbs and live prefix winetricks.log entries."""

    seen: set[str] = set()
    merged: List[str] = []
    for verb in recorded:
        clean = verb.strip()
        if clean and clean not in seen:
            seen.add(clean)
            merged.append(clean)
    log_path = pathlib.Path(prefix_root).expanduser() / "winetricks.log"
    if log_path.is_file():
        try:
            for raw_line in log_path.read_text(encoding="utf-8", errors="replace").splitlines():
                clean = raw_line.strip()
                if clean and not clean.startswith("#") and clean not in seen:
                    seen.add(clean)
                    merged.append(clean)
        except OSError:
            pass
    return tuple(merged)
Runner = Callable[[Sequence[str], MutableMapping[str, str], float], Tuple[int, str]]


def winetricks_environment(
    base_env: MutableMapping[str, str],
    cache_root: pathlib.Path | str,
    proxy_url: Optional[str] = None,
) -> Dict[str, str]:
    cache = pathlib.Path(cache_root).expanduser().resolve(strict=False)
    cache.mkdir(parents=True, exist_ok=True)
    env = dict(base_env)
    env["XDG_CACHE_HOME"] = str(cache)
    env["W_CACHE"] = str(cache)
    env["WINETRICKS_CACHE"] = str(cache)
    env.pop("WINETRICKS_DIR", None)
    if proxy_url:
        env["http_proxy"] = proxy_url
        env["https_proxy"] = proxy_url
        env["HTTP_PROXY"] = proxy_url
        env["HTTPS_PROXY"] = proxy_url
    return env


def select_verbs(
    wanted: Iterable[str],
    already_applied: Iterable[str],
    *,
    force: bool = False,
) -> Tuple[str, ...]:
    applied = set(already_applied)
    deduped: List[str] = []
    seen = set()
    for verb in wanted:
        clean = verb.strip()
        if not clean or clean in seen:
            continue
        seen.add(clean)
        if force or clean not in applied:
            deduped.append(clean)
    return tuple(deduped)


@dataclasses.dataclass(frozen=True)
class WinetricksResult:
    ok: bool
    installed: Tuple[str, ...]
    skipped: Tuple[str, ...]
    failures: Tuple[Tuple[str, int, str], ...]


def _default_runner(
    argv: Sequence[str], env: MutableMapping[str, str], timeout: float
) -> Tuple[int, str]:
    result = run_command(argv, env=env, timeout=timeout)
    return result.returncode, result.output


class WinetricksInstaller:
    def __init__(self, runner: Optional[Runner] = None, timeout: float = 600.0) -> None:
        self.runner = runner or _default_runner
        self.timeout = timeout

    def install(
        self,
        *,
        winetricks: pathlib.Path,
        env: MutableMapping[str, str],
        verbs: Iterable[str],
        already_applied: Iterable[str],
        force: bool = False,
        on_progress: Optional[Callable[[int, int, str], None]] = None,
    ) -> WinetricksResult:
        wanted = tuple(verbs)
        applied = set(already_applied)
        selected = select_verbs(wanted, applied, force=force)
        skipped = tuple(verb for verb in wanted if verb not in selected)
        installed: List[str] = []
        failures: List[Tuple[str, int, str]] = []
        total = len(selected)
        for index, verb in enumerate(selected, start=1):
            if on_progress is not None:
                on_progress(index, total, verb)
            rc, output = self.runner(
                [str(winetricks), "-q", verb],
                dict(env),
                self.timeout,
            )
            if rc == 0:
                installed.append(verb)
                applied.add(verb)
            else:
                failures.append((verb, rc, output[-2000:]))
        return WinetricksResult(
            ok=not failures,
            installed=tuple(installed),
            skipped=skipped,
            failures=tuple(failures),
        )
