from __future__ import annotations

import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from port86_core.fonts import (
    FONT_LINK_TARGETS,
    cjk_font_substitutes,
    font_registry_lines,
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


if __name__ == "__main__":
    unittest.main()
