from __future__ import annotations

import pathlib
import tempfile
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from port86_core.fonts import (
    BASE_SYSTEM_FONT_SPECS,
    BASE_SYSTEM_MACOS_FONTS,
    BASE_SYSTEM_WINE_FONTS,
    FONT_LINK_TARGETS,
    base_system_font_entries,
    base_system_font_registry_lines,
    cjk_font_substitutes,
    font_registry_lines,
    missing_base_system_fonts,
)


class FontPolicyTests(unittest.TestCase):
    PRIMARY = "LXGW Neo Xi Hei Plus"

    def test_all_managed_cjk_families_map_to_installed_truetype_font(self) -> None:
        expected = {
            "MS Shell Dlg",
            "MS Shell Dlg 2",
            "Microsoft YaHei",
            "微软雅黑",
            "SimSun",
            "宋体",
            "SimHei",
            "黑体",
            "Microsoft JhengHei",
            "MS Gothic",
            "Meiryo",
            "Yu Gothic",
        }
        mappings = cjk_font_substitutes(self.PRIMARY)
        self.assertTrue(expected.issubset(mappings))
        self.assertEqual({mappings[name] for name in expected}, {self.PRIMARY})

    def test_noto_registry_lines_do_not_delete_managed_cjk_mappings(self) -> None:
        lines = font_registry_lines(
            mode="noto",
            primary_family=self.PRIMARY,
            font_file="LXGWNeoXiHeiPlus.ttf",
            smooth="rgb",
        )
        text = "\n".join(lines)
        self.assertNotIn('"Microsoft YaHei"=-', text)
        self.assertNotIn('"SimSun"=-', text)
        self.assertNotIn('"MS Gothic"=-', text)
        self.assertIn(f'"Microsoft YaHei"="{self.PRIMARY}"', text)
        self.assertIn(f'"Meiryo"="{self.PRIMARY}"', text)

    def test_system_link_keeps_ui_font_fallbacks(self) -> None:
        lines = font_registry_lines(
            mode="noto",
            primary_family=self.PRIMARY,
            font_file="LXGWNeoXiHeiPlus.ttf",
            smooth="rgb",
        )
        text = "\n".join(lines)
        for target in FONT_LINK_TARGETS:
            self.assertIn(f'"{target}"=hex(7):', text)

    def test_windows_native_mode_clears_managed_substitutes(self) -> None:
        lines = font_registry_lines(
            mode="windows-native",
            primary_family=None,
            font_file=None,
            smooth="rgb",
        )
        text = "\n".join(lines)
        self.assertIn('"Microsoft YaHei"=-', text)
        self.assertIn('"MS Gothic"=-', text)

    def test_reset_removes_lxgw_font_link_and_registration(self) -> None:
        lines = font_registry_lines(
            mode="reset",
            primary_family=None,
            font_file=None,
            smooth="rgb",
        )
        text = "\n".join(lines)
        self.assertIn('"LXGW Neo Xi Hei Plus (TrueType)"=-', text)
        for target in FONT_LINK_TARGETS:
            self.assertIn(f'"{target}"=-', text)

    def test_base_system_font_catalog_has_exact_33_entries(self) -> None:
        self.assertEqual(len(BASE_SYSTEM_MACOS_FONTS), 31)
        self.assertEqual(len(BASE_SYSTEM_WINE_FONTS), 2)
        self.assertEqual(len(BASE_SYSTEM_FONT_SPECS), 33)
        names = {name for name, _ in BASE_SYSTEM_FONT_SPECS}
        for required in (
            "Tahoma (TrueType)",
            "Tahoma Bold (TrueType)",
            "Arial (TrueType)",
            "Microsoft Sans Serif (TrueType)",
            "Verdana (TrueType)",
            "Marlett (TrueType)",
            "Symbol (TrueType)",
        ):
            self.assertIn(required, names)

    def test_base_system_font_entries_resolve_33_existing_files_and_reject_crossover(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            macos_dir = root / "Supplemental"
            macos_dir.mkdir(parents=True)
            for _, fname in BASE_SYSTEM_MACOS_FONTS:
                (macos_dir / fname).write_bytes(b"\x00\x01\x00\x00" + b"\x00" * 16)

            wine_root = root / "winecx-26.3-r35" / "engine"
            wine_fonts = wine_root / "share" / "wine" / "fonts"
            wine_fonts.mkdir(parents=True)
            for _, fname in BASE_SYSTEM_WINE_FONTS:
                (wine_fonts / fname).write_bytes(b"\x00\x01\x00\x00" + b"\x00" * 16)

            entries = base_system_font_entries(wine_root=wine_root, macos_fonts_dir=macos_dir)
            self.assertEqual(len(entries), 33)
            entry_map = dict(entries)
            self.assertTrue(entry_map["Tahoma (TrueType)"].startswith("\\??\\unix\\"))
            self.assertTrue(entry_map["Tahoma (TrueType)"].endswith("\\Tahoma.ttf"))
            self.assertTrue(entry_map["Marlett (TrueType)"].endswith("\\marlett.ttf"))
            self.assertTrue(entry_map["Symbol (TrueType)"].endswith("\\symbol.ttf"))

            # Ensure CrossOver paths are never emitted for Wine share fonts
            fake_cx = root / "CrossOver.app" / "Contents" / "SharedSupport" / "CrossOver"
            (fake_cx / "share" / "wine" / "fonts").mkdir(parents=True)
            (fake_cx / "share" / "wine" / "fonts" / "marlett.ttf").write_bytes(b"\x00\x01\x00\x00")
            cx_entries = dict(base_system_font_entries(wine_root=fake_cx, macos_fonts_dir=macos_dir))
            self.assertNotIn("Marlett (TrueType)", cx_entries)
            self.assertEqual(len(cx_entries), 31)

            reg_text = "\n".join(base_system_font_registry_lines(wine_root=wine_root, macos_fonts_dir=macos_dir))
            self.assertIn("[HKEY_LOCAL_MACHINE\\Software\\Microsoft\\Windows NT\\CurrentVersion\\Fonts]", reg_text)
            self.assertIn('"Tahoma (TrueType)"="\\\\??\\\\unix\\\\', reg_text)

            merged = "\n".join(
                font_registry_lines(
                    mode="noto",
                    primary_family=self.PRIMARY,
                    font_file="LXGWNeoXiHeiPlus.ttf",
                    smooth="rgb",
                    base_fonts=entries,
                )
            )
            self.assertIn('"Tahoma (TrueType)"="\\\\??\\\\unix\\\\', merged)
            self.assertIn('"Arial (TrueType)"="\\\\??\\\\unix\\\\', merged)
            self.assertIn('"Microsoft Sans Serif (TrueType)"="\\\\??\\\\unix\\\\', merged)

    def test_missing_base_system_fonts_detects_dropped_or_stale_entries(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            macos_dir = root / "Supplemental"
            macos_dir.mkdir(parents=True)
            for _, fname in BASE_SYSTEM_MACOS_FONTS:
                (macos_dir / fname).write_bytes(b"\x00\x01\x00\x00")
            wine_root = root / "winecx" / "engine"
            wine_fonts = wine_root / "share" / "wine" / "fonts"
            wine_fonts.mkdir(parents=True)
            for _, fname in BASE_SYSTEM_WINE_FONTS:
                (wine_fonts / fname).write_bytes(b"\x00\x01\x00\x00")

            system_reg = root / "system.reg"
            entries = base_system_font_entries(wine_root=wine_root, macos_fonts_dir=macos_dir)
            lines = [
                "WINE REGISTRY Version 2",
                "",
                "[Software\\\\Microsoft\\\\Windows NT\\\\CurrentVersion\\\\Fonts] 1796496778",
            ]
            # Omit Tahoma and point Marlett to a dead path
            for reg_name, nt_path in entries:
                if reg_name == "Tahoma (TrueType)":
                    continue
                if reg_name == "Marlett (TrueType)":
                    nt_path = "\\??\\unix\\nonexistent\\marlett.ttf"
                lines.append(f'"{reg_name}"="{nt_path.replace(chr(92), chr(92) * 2)}"')
            system_reg.write_text("\n".join(lines) + "\n", encoding="utf-8")

            missing = dict(missing_base_system_fonts(system_reg, wine_root=wine_root, macos_fonts_dir=macos_dir))
            self.assertEqual(set(missing.keys()), {"Tahoma (TrueType)", "Marlett (TrueType)"})


if __name__ == "__main__":
    unittest.main()
