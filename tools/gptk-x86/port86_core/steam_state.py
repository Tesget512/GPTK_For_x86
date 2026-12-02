from __future__ import annotations

import dataclasses
import os
import pathlib
import re
import tempfile


_INHIBIT_RE = re.compile(
    r"^\s*BootStrapperInhibitAll\s*=\s*Enable\s*(?:\r?\n)?$",
    re.IGNORECASE,
)


@dataclasses.dataclass(frozen=True)
class SteamCfgState:
    exists: bool
    paused: bool
    path: str

    @classmethod
    def read(cls, path: pathlib.Path | str) -> "SteamCfgState":
        target = pathlib.Path(path)
        if not target.is_file():
            return cls(exists=False, paused=False, path=str(target))
        lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
        paused = any(_INHIBIT_RE.match(line + "\n") for line in lines)
        return cls(exists=True, paused=paused, path=str(target))

    @classmethod
    def apply(cls, path: pathlib.Path | str, paused: bool) -> "SteamCfgResult":
        target = pathlib.Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        original = target.read_text(encoding="utf-8", errors="replace") if target.is_file() else ""
        lines = original.splitlines(keepends=True)
        filtered = [line for line in lines if not _INHIBIT_RE.match(line)]
        if paused:
            if filtered and not filtered[-1].endswith(("\n", "\r")):
                filtered[-1] += "\n"
            filtered.append("BootStrapperInhibitAll=Enable\n")
        updated = "".join(filtered)
        if updated == original:
            return SteamCfgResult(
                changed=False,
                paused=paused,
                path=str(target),
            )
        fd, temp_name = tempfile.mkstemp(prefix=f".{target.name}.", dir=str(target.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as stream:
                stream.write(updated)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp_name, target)
        finally:
            try:
                os.unlink(temp_name)
            except FileNotFoundError:
                pass
        return SteamCfgResult(
            changed=True,
            paused=paused,
            path=str(target),
        )


@dataclasses.dataclass(frozen=True)
class SteamCfgResult:
    changed: bool
    paused: bool
    path: str
