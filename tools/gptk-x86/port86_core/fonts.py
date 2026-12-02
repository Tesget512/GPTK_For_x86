from __future__ import annotations

from typing import Dict, List, Mapping, Optional, Sequence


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

MANAGED_FONT_SUBSTITUTES = (
    CJK_SANS_KEYS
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
    "Microsoft YaHei",
    "SimHei",
    "MS Gothic",
    "MS PGothic",
    "MS UI Gothic",
    "Meiryo",
    "Yu Gothic",
)


def cjk_font_substitutes(primary_family: str) -> Dict[str, str]:
    """Map Windows CJK family aliases to the installed TrueType family."""

    mapping = {name: primary_family for name in DIALOG_FONT_KEYS}
    mapping.update({name: primary_family for name in MANAGED_FONT_SUBSTITUTES})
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


def font_substitute_lines(
    *,
    mode: str,
    primary_family: Optional[str],
) -> List[str]:
    lines: List[str] = [
        "[HKEY_LOCAL_MACHINE\\Software\\Microsoft\\Windows NT\\CurrentVersion\\FontSubstitutes]"
    ]
    if mode == "noto" and primary_family:
        mapping: Mapping[str, str] = cjk_font_substitutes(primary_family)
        lines.extend(f'"{name}"="{mapping[name]}"' for name in mapping)
    else:
        for name in DIALOG_FONT_KEYS + MANAGED_FONT_SUBSTITUTES:
            lines.append(f'"{name}"=-')
    return lines


def font_registry_lines(
    *,
    mode: str,
    primary_family: Optional[str],
    font_file: Optional[str],
    smooth: str,
) -> List[str]:
    """Return the complete registry patch used by CJK font installation."""

    lines = [
        "Windows Registry Editor Version 5.00",
        "",
        "[-HKEY_CURRENT_USER\\Software\\Wine\\Fonts\\Replacements]",
        "",
        "[HKEY_LOCAL_MACHINE\\Software\\Microsoft\\Windows NT\\CurrentVersion\\Fonts]",
        '"Noto Sans CJK SC (OpenType)"=-',
        '"Noto Sans CJK SC Regular (OpenType)"=-',
        '"Noto Sans CJK SC Bold (OpenType)"=-',
    ]
    if mode == "noto" and primary_family and font_file:
        lines.append(f'"{primary_family} (TrueType)"="{font_file}"')
    elif mode != "noto":
        lines.append('"LXGW Neo Xi Hei Plus (TrueType)"=-')
    lines.append("")
    lines.extend(font_substitute_lines(mode=mode, primary_family=primary_family))
    if mode == "noto" and primary_family and font_file:
        lines.extend(
            [
                "",
                "[HKEY_LOCAL_MACHINE\\Software\\Microsoft\\Windows NT\\CurrentVersion\\FontLink\\SystemLink]",
            ]
        )
        fallback = [f"{font_file},{primary_family}"]
        lines.extend(_encode_reg_multi_sz(target, fallback) for target in FONT_LINK_TARGETS)
    elif mode != "noto":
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
