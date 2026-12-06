from __future__ import annotations

import pathlib
import re
import shutil
import struct
import time
from typing import Dict, List, Mapping, Optional, Sequence, Set


DIALOG_FONT_KEYS = ("MS Shell Dlg", "MS Shell Dlg 2")
SYSTEM_UI_FONT_KEYS = ("System", "Fixedsys")
CJK_SANS_KEYS = (
    "Microsoft YaHei",
    "Microsoft YaHei UI",
    "微软雅黑",
    "Microsoft JhengHei",
    "Microsoft JhengHei UI",
    "SimHei",
    "黑体",
)
CJK_SONGTI_KEYS = (
    "SimSun",
    "NSimSun",
    "宋体",
    "新宋体",
    "MingLiU",
    "PMingLiU",
)
CJK_KAITI_KEYS = ("KaiTi", "楷体", "KaiTi_GB2312")
CJK_FANGSONG_KEYS = ("FangSong", "仿宋", "FangSong_GB2312")
JP_SERIF_KEYS = (
    "MS Mincho",
    "MS PMincho",
    "Yu Mincho",
    "ＭＳ 明朝",
    "ＭＳ Ｐ明朝",
)
JP_GOTHIC_KEYS = (
    "MS Gothic",
    "MS PGothic",
    "MS UI Gothic",
    "Meiryo",
    "Meiryo UI",
    "Yu Gothic",
    "Yu Gothic UI",
    "ＭＳ ゴシック",
    "ＭＳ Ｐゴシック",
    "メイリオ",
)
KR_FONT_KEYS = (
    "Gulim",
    "GulimChe",
    "Dotum",
    "DotumChe",
    "Batang",
    "BatangChe",
    "Malgun Gothic",
    "굴림",
    "돋움",
    "바탕",
    "맑은 고딕",
)

MACOS_SUPPLEMENTAL_FONTS_DIR = pathlib.Path("/System/Library/Fonts/Supplemental")

# 31 core Windows TrueType system fonts available in macOS Supplemental Fonts.
# Missing Tahoma/Arial/Microsoft Sans Serif registrations in system.reg cause CEF
# (e.g. steamwebhelper.exe) to recurse infinitely in uisettings2_get_TextScaleFactor.
BASE_SYSTEM_MACOS_FONTS: tuple[tuple[str, str], ...] = (
    ("Arial (TrueType)", "Arial.ttf"),
    ("Arial Black (TrueType)", "Arial Black.ttf"),
    ("Arial Bold (TrueType)", "Arial Bold.ttf"),
    ("Arial Bold Italic (TrueType)", "Arial Bold Italic.ttf"),
    ("Arial Italic (TrueType)", "Arial Italic.ttf"),
    ("Comic Sans MS (TrueType)", "Comic Sans MS.ttf"),
    ("Comic Sans MS Bold (TrueType)", "Comic Sans MS Bold.ttf"),
    ("Courier New (TrueType)", "Courier New.ttf"),
    ("Courier New Bold (TrueType)", "Courier New Bold.ttf"),
    ("Courier New Bold Italic (TrueType)", "Courier New Bold Italic.ttf"),
    ("Courier New Italic (TrueType)", "Courier New Italic.ttf"),
    ("Georgia (TrueType)", "Georgia.ttf"),
    ("Georgia Bold (TrueType)", "Georgia Bold.ttf"),
    ("Georgia Bold Italic (TrueType)", "Georgia Bold Italic.ttf"),
    ("Georgia Italic (TrueType)", "Georgia Italic.ttf"),
    ("Impact (TrueType)", "Impact.ttf"),
    ("Microsoft Sans Serif (TrueType)", "Microsoft Sans Serif.ttf"),
    ("Tahoma (TrueType)", "Tahoma.ttf"),
    ("Tahoma Bold (TrueType)", "Tahoma Bold.ttf"),
    ("Times New Roman (TrueType)", "Times New Roman.ttf"),
    ("Times New Roman Bold (TrueType)", "Times New Roman Bold.ttf"),
    ("Times New Roman Bold Italic (TrueType)", "Times New Roman Bold Italic.ttf"),
    ("Times New Roman Italic (TrueType)", "Times New Roman Italic.ttf"),
    ("Trebuchet MS (TrueType)", "Trebuchet MS.ttf"),
    ("Trebuchet MS Bold (TrueType)", "Trebuchet MS Bold.ttf"),
    ("Trebuchet MS Bold Italic (TrueType)", "Trebuchet MS Bold Italic.ttf"),
    ("Trebuchet MS Italic (TrueType)", "Trebuchet MS Italic.ttf"),
    ("Verdana (TrueType)", "Verdana.ttf"),
    ("Verdana Bold (TrueType)", "Verdana Bold.ttf"),
    ("Verdana Bold Italic (TrueType)", "Verdana Bold Italic.ttf"),
    ("Verdana Italic (TrueType)", "Verdana Italic.ttf"),
)

BASE_SYSTEM_WINE_FONTS: tuple[tuple[str, str], ...] = (
    ("Marlett (TrueType)", "marlett.ttf"),
    ("Symbol (TrueType)", "symbol.ttf"),
)

BASE_SYSTEM_FONT_SPECS: tuple[tuple[str, str], ...] = BASE_SYSTEM_MACOS_FONTS + BASE_SYSTEM_WINE_FONTS

FONT_MAGIC_HEADERS = (
    b"\x00\x01\x00\x00",
    b"OTTO",
    b"ttcf",
    b"true",
)


def validate_font_file(path: pathlib.Path) -> tuple[bool, str]:
    """Verify that a file is a non-empty TrueType/OpenType/TTC font binary."""

    if not path.is_file():
        return False, f"font file '{path}' does not exist"
    try:
        size = path.stat().st_size
        if size < 12:
            return False, f"font file '{path.name}' is too small ({size} bytes)"
        with path.open("rb") as handle:
            magic = handle.read(4)
    except OSError as exc:
        return False, f"failed to read font file '{path.name}': {exc}"
    if magic not in FONT_MAGIC_HEADERS:
        return False, f"'{path.name}' is not a valid TrueType/OpenType/TTC font (header {magic!r})"
    return True, "ok"


def _escape_reg_string(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def unix_path_to_wine_nt_path(path: pathlib.Path) -> str:
    """Convert a POSIX path to Wine's NT unix namespace path (\\??\\unix\\...)."""

    posix = path.expanduser().resolve(strict=False).as_posix()
    if not posix.startswith("/"):
        raise ValueError(f"expected absolute POSIX path, got '{path}'")
    return "\\??\\unix" + posix.replace("/", "\\")


def base_system_font_entries(
    *,
    wine_root: Optional[pathlib.Path] = None,
    macos_fonts_dir: pathlib.Path = MACOS_SUPPLEMENTAL_FONTS_DIR,
) -> List[tuple[str, str]]:
    """Return existing (registry_name, wine_nt_path) pairs for the 33 core system fonts."""

    entries: List[tuple[str, str]] = []
    if macos_fonts_dir.is_dir():
        for reg_name, filename in BASE_SYSTEM_MACOS_FONTS:
            font_path = macos_fonts_dir / filename
            if font_path.is_file():
                entries.append((reg_name, unix_path_to_wine_nt_path(font_path)))

    if wine_root is not None:
        resolved_wine = wine_root.expanduser().resolve(strict=False)
        if "CrossOver.app" not in resolved_wine.as_posix():
            wine_fonts_dir = resolved_wine / "share" / "wine" / "fonts"
            if wine_fonts_dir.is_dir():
                for reg_name, filename in BASE_SYSTEM_WINE_FONTS:
                    font_path = wine_fonts_dir / filename
                    if font_path.is_file():
                        entries.append((reg_name, unix_path_to_wine_nt_path(font_path)))

    entries.sort(key=lambda pair: pair[0].lower())
    return entries


def base_system_font_registry_lines(
    *,
    wine_root: Optional[pathlib.Path] = None,
    macos_fonts_dir: pathlib.Path = MACOS_SUPPLEMENTAL_FONTS_DIR,
) -> List[str]:
    """Return a standalone .reg patch registering all available core system fonts."""

    entries = base_system_font_entries(wine_root=wine_root, macos_fonts_dir=macos_fonts_dir)
    if not entries:
        return []
    lines = [
        "Windows Registry Editor Version 5.00",
        "",
        "[HKEY_LOCAL_MACHINE\\Software\\Microsoft\\Windows NT\\CurrentVersion\\Fonts]",
    ]
    for reg_name, nt_path in entries:
        lines.append(f'"{_escape_reg_string(reg_name)}"="{_escape_reg_string(nt_path)}"')
    return lines


_SYSTEM_REG_FONTS_HEADER = "[Software\\\\Microsoft\\\\Windows NT\\\\CurrentVersion\\\\Fonts]"
_SYSTEM_REG_PAIR_RE = re.compile(r'^"((?:[^"\\]|\\.)*)"="((?:[^"\\]|\\.)*)"\s*$')

CONFLICTING_FONT_EXTENSIONS = (".ttf", ".otf", ".ttc", ".otc")
DEFAULT_MANAGED_PREFIX_FONTS = ("LXGWNeoXiHeiPlus.ttf",)
PRIMARY_PAN_CJK_FAMILY = "LXGW Neo XiHei Plus"
JIS_CODEPAGE_BIT = 1 << 17
GB2312_CODEPAGE_BIT = 1 << 18


def _calc_sfnt_checksum(buf: bytes) -> int:
    pad = (-len(buf)) & 3
    if pad:
        buf = buf + (b"\x00" * pad)
    total = 0
    for (val,) in struct.iter_unpack(">I", buf):
        total = (total + val) & 0xFFFFFFFF
    return total


def patch_pan_cjk_ttf_for_wine(path: pathlib.Path) -> Dict[str, object]:
    """Normalize a pan-CJK static TrueType font's OS/2 table for Wine GDI matching.

    1. Sets JIS/Shift-JIS bit 17 (0x00020000) in OS/2.ulCodePageRange1 so Wine's
       select_font accepts the pan-CJK font for SHIFTJIS_CHARSET (128) requests
       instead of falling back to proportional macOS fonts (e.g. Arial Unicode MS).
    2. Normalizes OS/2.xAvgCharWidth to 0.50 * unitsPerEm (matching Windows CJK
       fonts SimSun/NSimSun/MS Gothic/SimHei) when upstream computed a full-width
       CJK average (> 0.65 * unitsPerEm), preventing horizontal squishing on
       CreateFont(lfHeight=H, lfWidth=H/2) calls.
    """

    raw = path.read_bytes()
    if len(raw) < 12 or raw[:4] != b"\x00\x01\x00\x00":
        return {"patched": False, "reason": "not-single-ttf"}
    data = bytearray(raw)
    ntables = struct.unpack_from(">H", data, 4)[0]
    if 12 + ntables * 16 > len(data):
        return {"patched": False, "reason": "truncated-table-directory"}
    tables: Dict[str, tuple[int, int, int, int]] = {}
    for i in range(ntables):
        off = 12 + i * 16
        tag = bytes(data[off : off + 4]).decode("ascii", errors="replace")
        csum, toff, tlen = struct.unpack_from(">III", data, off + 4)
        tables[tag] = (off, csum, toff, tlen)
    if "OS/2" not in tables or "head" not in tables:
        return {"patched": False, "reason": "missing-os2-or-head"}

    os2_rec, _, os2_off, os2_len = tables["OS/2"]
    head_rec, _, head_off, head_len = tables["head"]
    if os2_len < 86 or os2_off + os2_len > len(data) or head_off + head_len > len(data):
        return {"patched": False, "reason": "short-os2-or-head"}

    upem = struct.unpack_from(">H", data, head_off + 18)[0]
    os2_ver, xavg = struct.unpack_from(">Hh", data, os2_off)
    ul_cp1 = struct.unpack_from(">I", data, os2_off + 78)[0]
    new_cp1 = ul_cp1 | JIS_CODEPAGE_BIT | GB2312_CODEPAGE_BIT
    new_xavg = (upem // 2) if (upem > 0 and xavg > int(upem * 0.65)) else xavg
    if new_cp1 == ul_cp1 and new_xavg == xavg:
        return {"patched": False, "ul_cp1": ul_cp1, "x_avg_char_width": xavg, "os2_version": os2_ver}

    struct.pack_into(">h", data, os2_off + 2, new_xavg)
    struct.pack_into(">I", data, os2_off + 78, new_cp1)
    new_os2_csum = _calc_sfnt_checksum(bytes(data[os2_off : os2_off + os2_len]))
    struct.pack_into(">I", data, os2_rec + 4, new_os2_csum)

    struct.pack_into(">I", data, head_off + 8, 0)
    new_head_csum = _calc_sfnt_checksum(bytes(data[head_off : head_off + head_len]))
    struct.pack_into(">I", data, head_rec + 4, new_head_csum)
    whole_csum = _calc_sfnt_checksum(bytes(data))
    struct.pack_into(">I", data, head_off + 8, (0xB1B0AFBA - whole_csum) & 0xFFFFFFFF)

    path.write_bytes(data)
    return {
        "patched": True,
        "old_ul_cp1": ul_cp1,
        "ul_cp1": new_cp1,
        "old_x_avg_char_width": xavg,
        "x_avg_char_width": new_xavg,
        "units_per_em": upem,
    }


def tahoma_system_link_needs_heal(
    system_reg_path: pathlib.Path,
    *,
    font_file: str = "LXGWNeoXiHeiPlus.ttf",
) -> bool:
    """Detect when Wine locale switching clobbered Tahoma's SystemLink back to SIMSUN/MSGOTHIC."""

    if not system_reg_path.is_file():
        return False
    text = system_reg_path.read_text(encoding="utf-8", errors="replace")
    in_sec = False
    header = "[Software\\\\Microsoft\\\\Windows NT\\\\CurrentVersion\\\\FontLink\\\\SystemLink]"
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("["):
            in_sec = stripped.startswith(header)
            continue
        if in_sec and stripped.startswith('"Tahoma"='):
            return font_file.lower() not in stripped.lower()
    return False


def _parse_system_reg_fonts(system_reg_path: pathlib.Path) -> Dict[str, str]:
    if not system_reg_path.is_file():
        return {}
    text = system_reg_path.read_text(encoding="utf-8", errors="replace")
    in_section = False
    found: Dict[str, str] = {}
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("["):
            in_section = stripped.startswith(_SYSTEM_REG_FONTS_HEADER)
            continue
        if not in_section or not stripped or stripped.startswith("#"):
            continue
        match = _SYSTEM_REG_PAIR_RE.match(stripped)
        if match:
            key = match.group(1).replace("\\\\", "\\").replace('\\"', '"')
            val = match.group(2).replace("\\\\", "\\").replace('\\"', '"')
            found[key.lower()] = val
    return found


def _parse_system_reg_fonts_raw(system_reg_path: pathlib.Path) -> List[tuple[str, str]]:
    if not system_reg_path.is_file():
        return []
    text = system_reg_path.read_text(encoding="utf-8", errors="replace")
    in_section = False
    found: List[tuple[str, str]] = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("["):
            in_section = stripped.startswith(_SYSTEM_REG_FONTS_HEADER)
            continue
        if not in_section or not stripped or stripped.startswith("#"):
            continue
        match = _SYSTEM_REG_PAIR_RE.match(stripped)
        if match:
            key = match.group(1).replace("\\\\", "\\").replace('\\"', '"')
            val = match.group(2).replace("\\\\", "\\").replace('\\"', '"')
            found.append((key, val))
    return found


def cleanup_conflicting_prefix_fonts(
    fonts_dir: pathlib.Path,
    *,
    keep_files: Sequence[str] = DEFAULT_MANAGED_PREFIX_FONTS,
    quarantine_dir: Optional[pathlib.Path] = None,
    system_reg_path: Optional[pathlib.Path] = None,
) -> Dict[str, object]:
    """Isolate or remove stray/conflicting font binaries from drive_c/windows/Fonts.

    Preserves managed pan-CJK font files (e.g. LXGWNeoXiHeiPlus.ttf) and Wine
    bitmap .fon files, while moving or removing legacy winetricks cjkfonts /
    Traditional Chinese / variable-font clutter that breaks GDI font matching.
    """

    keep_lower: Set[str] = {name.lower() for name in keep_files if name}
    removed: List[str] = []
    kept: List[str] = []
    freed_bytes = 0
    actual_quarantine: Optional[pathlib.Path] = None

    if fonts_dir.is_dir():
        entries = sorted(fonts_dir.iterdir(), key=lambda p: p.name.lower())
        for entry in entries:
            if entry.is_dir():
                continue
            suffix = entry.suffix.lower()
            if suffix not in CONFLICTING_FONT_EXTENSIONS:
                kept.append(entry.name)
                continue
            if entry.name.lower() in keep_lower:
                kept.append(entry.name)
                continue
            try:
                if entry.is_file() and not entry.is_symlink():
                    freed_bytes += entry.stat().st_size
            except OSError:
                pass
            if quarantine_dir is not None and not entry.is_symlink():
                if actual_quarantine is None:
                    actual_quarantine = quarantine_dir / f"cleanup-{int(time.time())}"
                    actual_quarantine.mkdir(parents=True, exist_ok=True)
                dest = actual_quarantine / entry.name
                if dest.exists():
                    dest.unlink()
                shutil.move(str(entry), str(dest))
            else:
                entry.unlink(missing_ok=True)
            removed.append(entry.name)

    removed_lower = {name.lower() for name in removed}
    stale_registry_names: List[str] = []
    if system_reg_path is not None and removed_lower:
        for reg_name, reg_val in _parse_system_reg_fonts_raw(system_reg_path):
            normalized = reg_val.replace("\\", "/").rsplit("/", 1)[-1].lower()
            if normalized in removed_lower:
                stale_registry_names.append(reg_name)

    return {
        "removed": removed,
        "removed_count": len(removed),
        "kept": kept,
        "freed_bytes": freed_bytes,
        "quarantine_dir": str(actual_quarantine) if actual_quarantine is not None else None,
        "stale_registry_names": stale_registry_names,
    }


def stale_font_registry_removal_lines(reg_names: Sequence[str]) -> List[str]:
    """Build a .reg patch deleting HKLM\\...\\Fonts entries for removed font files."""

    if not reg_names:
        return []
    lines = [
        "Windows Registry Editor Version 5.00",
        "",
        "[HKEY_LOCAL_MACHINE\\Software\\Microsoft\\Windows NT\\CurrentVersion\\Fonts]",
    ]
    for name in reg_names:
        lines.append(f'"{_escape_reg_string(name)}"=-')
    return lines


def missing_base_system_fonts(
    system_reg_path: pathlib.Path,
    *,
    wine_root: Optional[pathlib.Path] = None,
    macos_fonts_dir: pathlib.Path = MACOS_SUPPLEMENTAL_FONTS_DIR,
) -> List[tuple[str, str]]:
    """Return core system font entries missing or stale in a prefix's system.reg."""

    expected = base_system_font_entries(wine_root=wine_root, macos_fonts_dir=macos_fonts_dir)
    if not expected:
        return []
    existing = _parse_system_reg_fonts(system_reg_path)
    missing: List[tuple[str, str]] = []
    for reg_name, expected_nt_path in expected:
        current = existing.get(reg_name.lower())
        if not current:
            missing.append((reg_name, expected_nt_path))
            continue
        if current.lower().startswith("\\??\\unix\\"):
            unix_target = pathlib.Path("/" + current[len("\\??\\unix\\") :].replace("\\", "/"))
            if not unix_target.is_file() or "CrossOver.app" in unix_target.as_posix():
                missing.append((reg_name, expected_nt_path))
    return missing

MANAGED_FONT_SUBSTITUTES = (
    CJK_SANS_KEYS
    + CJK_SONGTI_KEYS
    + CJK_KAITI_KEYS
    + CJK_FANGSONG_KEYS
    + JP_SERIF_KEYS
    + JP_GOTHIC_KEYS
)

GALGAME_CN_REPLACEMENT_KEYS = (
    "MS Gothic",
    "MS PGothic",
    "MS UI Gothic",
    "MS Mincho",
    "MS PMincho",
    "Meiryo",
    "Meiryo UI",
    "Yu Gothic",
    "Yu Gothic UI",
    "Yu Gothic Medium",
    "Yu Mincho",
    "ＭＳ ゴシック",
    "ＭＳ Ｐゴシック",
    "ＭＳ 明朝",
    "ＭＳ Ｐ明朝",
    "メイリオ",
    "SimSun",
    "NSimSun",
    "宋体",
    "新宋体",
    "MingLiU",
    "PMingLiU",
)

SHIFTJIS_TO_GB2312_KEYS = (
    DIALOG_FONT_KEYS
    + CJK_SANS_KEYS
    + CJK_SONGTI_KEYS
    + CJK_KAITI_KEYS
    + CJK_FANGSONG_KEYS
    + JP_SERIF_KEYS
    + JP_GOTHIC_KEYS
)

FONT_LINK_TARGETS = (
    "Tahoma",
    "Segoe UI",
    "Microsoft Sans Serif",
    "Arial",
    "Lucida Sans Unicode",
    "MS Shell Dlg",
    "MS Shell Dlg 2",
    "System",
    "Fixedsys",
    "SimSun",
    "NSimSun",
    "Microsoft YaHei",
    "Microsoft YaHei UI",
    "Microsoft JhengHei",
    "MingLiU",
    "PMingLiU",
    "SimHei",
    "KaiTi",
    "FangSong",
    "MS Gothic",
    "MS PGothic",
    "MS UI Gothic",
    "MS Mincho",
    "MS PMincho",
    "Meiryo",
    "Meiryo UI",
    "Yu Gothic",
    "Yu Gothic UI",
    "Yu Mincho",
    "ＭＳ ゴシック",
    "ＭＳ Ｐゴシック",
    "ＭＳ 明朝",
    "ＭＳ Ｐ明朝",
    "メイリオ",
)


def cjk_font_substitutes(primary_family: str) -> Dict[str, str]:
    """Map Windows CJK family aliases and Shift-JIS (,128) requests to GB2312 (,134)."""

    mapping = {name: primary_family for name in DIALOG_FONT_KEYS}
    mapping.update({name: primary_family for name in MANAGED_FONT_SUBSTITUTES})
    for name in SHIFTJIS_TO_GB2312_KEYS:
        mapping[f"{name},128"] = f"{primary_family},134"
    return mapping


def _encode_reg_multi_sz(key_name: str, values: Sequence[str]) -> str:
    raw = ("\0".join(values) + "\0\0").encode("utf-16-le")
    hex_bytes = [f"{byte:02x}" for byte in raw]
    lines: List[str] = []
    current = f'"{key_name}"=hex(7):'
    for index, value in enumerate(hex_bytes):
        token = value + ("," if index < len(hex_bytes) - 1 else "")
        if len(current) + len(token) > 76:
            lines.append(current + "\\")
            current = "  " + token
        else:
            current += token
    lines.append(current)
    return "\r\n".join(lines)


def galgame_cn_replacement_lines(primary_family: str) -> List[str]:
    """Force-override installed Japanese font faces via Wine's HKCU Replacements key."""

    lines: List[str] = [
        "[HKEY_CURRENT_USER\\Software\\Wine\\Fonts\\Replacements]"
    ]
    for name in GALGAME_CN_REPLACEMENT_KEYS:
        lines.append(f'"{_escape_reg_string(name)}"="{_escape_reg_string(primary_family)}"')
    return lines


def font_substitute_lines(
    *,
    mode: str,
    primary_family: Optional[str],
    korean_family: Optional[str] = None,
) -> List[str]:
    lines: List[str] = [
        "[HKEY_LOCAL_MACHINE\\Software\\Microsoft\\Windows NT\\CurrentVersion\\FontSubstitutes]"
    ]
    if mode in ("noto", "galgame-cn") and primary_family:
        mapping: Mapping[str, str] = cjk_font_substitutes(primary_family)
        lines.extend(f'"{name}"="{mapping[name]}"' for name in mapping)
        if korean_family:
            lines.extend(f'"{name}"="{korean_family}"' for name in KR_FONT_KEYS)
    else:
        for name in DIALOG_FONT_KEYS + MANAGED_FONT_SUBSTITUTES:
            lines.append(f'"{name}"=-')
        for name in SHIFTJIS_TO_GB2312_KEYS:
            lines.append(f'"{name},128"=-')
        if korean_family is not None:
            for name in KR_FONT_KEYS:
                lines.append(f'"{name}"=-')
    return lines


def font_registry_lines(
    *,
    mode: str,
    primary_family: Optional[str],
    font_file: Optional[str],
    smooth: str,
    extra_fonts: Sequence[tuple[str, str]] = (),
    korean_family: Optional[str] = None,
    base_fonts: Sequence[tuple[str, str]] = (),
) -> List[str]:
    """Return the complete registry patch used by CJK font installation."""

    pan_cjk_active = mode in ("noto", "galgame-cn")
    lines = [
        "Windows Registry Editor Version 5.00",
        "",
        "[-HKEY_CURRENT_USER\\Software\\Wine\\Fonts\\Replacements]",
    ]
    if mode == "galgame-cn" and primary_family:
        lines.append("")
        lines.extend(galgame_cn_replacement_lines(primary_family))
    lines.extend([
        "",
        "[HKEY_LOCAL_MACHINE\\Software\\Microsoft\\Windows NT\\CurrentVersion\\Fonts]",
        '"Noto Sans CJK SC (OpenType)"=-',
        '"Noto Sans CJK SC Regular (OpenType)"=-',
        '"Noto Sans CJK SC Bold (OpenType)"=-',
    ])
    for reg_name, nt_path in base_fonts:
        if reg_name and nt_path:
            lines.append(f'"{_escape_reg_string(reg_name)}"="{_escape_reg_string(nt_path)}"')
    if pan_cjk_active and primary_family and font_file:
        lines.append(f'"{primary_family} (TrueType)"="{font_file}"')
        for extra_file, extra_family in extra_fonts:
            if extra_file and extra_family:
                lines.append(f'"{extra_family} (TrueType)"="{extra_file}"')
    else:
        lines.append(f'"{PRIMARY_PAN_CJK_FAMILY} (TrueType)"=-')
        lines.append('"LXGW Neo Xi Hei Plus (TrueType)"=-')
    lines.append("")
    lines.extend(font_substitute_lines(mode=mode, primary_family=primary_family, korean_family=korean_family))
    if pan_cjk_active and primary_family and font_file:
        lines.extend(
            [
                "",
                "[HKEY_LOCAL_MACHINE\\Software\\Microsoft\\Windows NT\\CurrentVersion\\FontLink\\SystemLink]",
            ]
        )
        # Keep the pan-CJK static TrueType font strictly first in SystemLink.
        fallback = [f"{font_file},{primary_family}"]
        for extra_file, extra_family in extra_fonts:
            if extra_file and extra_family:
                entry = f"{extra_file},{extra_family}"
                if entry not in fallback:
                    fallback.append(entry)
        lines.extend(_encode_reg_multi_sz(target, fallback) for target in FONT_LINK_TARGETS)
        if korean_family:
            lines.extend(_encode_reg_multi_sz(target, fallback) for target in ("Malgun Gothic", "Gulim"))
    else:
        lines.extend(
            [
                "",
                "[HKEY_LOCAL_MACHINE\\Software\\Microsoft\\Windows NT\\CurrentVersion\\FontLink\\SystemLink]",
            ]
        )
        lines.extend(f'"{target}"=-' for target in FONT_LINK_TARGETS)
    font_enable, font_type = {
        "rgb": ("2", 2),
        "gray": ("2", 1),
        "none": ("0", 0),
    }[smooth]
    lines.extend(
        [
            "",
            "[HKEY_CURRENT_USER\\Control Panel\\Desktop]",
            f'"FontSmoothing"="{font_enable}"',
            f'"FontSmoothingType"=dword:{font_type:08x}',
            '"FontSmoothingOrientation"=dword:00000001',
            '"FontSmoothingGamma"=dword:00000578',
        ]
    )
    return lines
