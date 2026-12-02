from __future__ import annotations

import pathlib
from typing import Iterable, Optional


class PathGuardError(ValueError):
    """Raised when a managed operation targets a protected or escaped path."""


def _default_protected_roots() -> tuple[pathlib.Path, ...]:
    home = pathlib.Path.home()
    return (
        pathlib.Path("/Applications/CrossOver.app"),
        home / "Library/Application Support/CrossOver",
        home / "Library/Application Support/Port86/Prefixes/DailyApps",
    )


def _is_relative_to(path: pathlib.Path, root: pathlib.Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def resolve_managed_path(
    candidate: pathlib.Path | str,
    allowed_root: pathlib.Path | str,
    protected_roots: Optional[Iterable[pathlib.Path | str]] = None,
) -> pathlib.Path:
    """Resolve a path and require it to remain below a managed root.

    Existing symlinks are resolved before the containment check, so a link
    inside a managed tree cannot escape to an external Steam library or the
    user's protected containers.
    """

    target = pathlib.Path(candidate).expanduser().resolve(strict=False)
    root = pathlib.Path(allowed_root).expanduser().resolve(strict=False)
    roots = _default_protected_roots()
    if protected_roots is not None:
        roots += tuple(pathlib.Path(p).expanduser().resolve(strict=False) for p in protected_roots)
    parts = target.parts
    if any(
        parts[index] == "Prefixes" and parts[index + 1] == "DailyApps"
        for index in range(max(0, len(parts) - 1))
    ):
        raise PathGuardError(f"DailyApps container is protected: {target}")
    for protected in roots:
        if _is_relative_to(target, protected) or target == protected:
            raise PathGuardError(f"protected path is not writable: {target}")
    if not _is_relative_to(target, root) and target != root:
        raise PathGuardError(f"path escapes managed root: {target} not below {root}")
    return target
