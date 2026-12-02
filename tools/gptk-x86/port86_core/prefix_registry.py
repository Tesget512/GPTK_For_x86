from __future__ import annotations

import re
from typing import Dict, Iterable, List, Mapping, Sequence


_VALID_MODE = re.compile(
    r"^(?:n|b|n,b|b,n|native|builtin|native,builtin|builtin,native)$",
    re.IGNORECASE,
)


def parse_dll_overrides(specifications: Sequence[str]) -> Dict[str, str]:
    result: Dict[str, str] = {}
    for raw in specifications:
        if "=" not in raw:
            raise ValueError(f"DLL override must be NAME=MODE: {raw!r}")
        name, mode = (part.strip() for part in raw.split("=", 1))
        if not name or not _VALID_MODE.fullmatch(mode):
            raise ValueError(f"invalid DLL override: {raw!r}")
        normalized_name = name[:-4] if name.lower().endswith(".dll") else name
        normalized_mode = mode.lower().replace(" ", "")
        result[normalized_name] = normalized_mode
    return result


def dll_override_registry_lines(
    *,
    overrides: Mapping[str, str],
    delete_names: Iterable[str] = (),
) -> List[str]:
    lines = [
        "Windows Registry Editor Version 5.00",
        "",
        "[HKEY_CURRENT_USER\\Software\\Wine\\DllOverrides]",
    ]
    for name in sorted(delete_names):
        clean = name[:-4] if name.lower().endswith(".dll") else name
        if clean:
            lines.append(f'"{clean}"=-')
    for name in sorted(overrides):
        lines.append(f'"{name}"="{overrides[name]}"')
    return lines
