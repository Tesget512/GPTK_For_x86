from __future__ import annotations

import pathlib
import tempfile
import unittest

from port86_core.fonts import KR_FONT_KEYS, font_registry_lines, validate_font_file
from port86_core.prefix_template import (
    TEMPLATE_MARKER,
    clean_templates,
    clone_from_template,
    find_ready_template,
    list_templates,
    save_template_from_prefix,
    template_key,
)
from port86_core.winetricks import EXTENDED_WINETRICKS_PRESETS, read_installed_verbs


class PrefixTemplateAndCatalogTests(unittest.TestCase):
    def test_template_key_changes_with_preset_or_dpi(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            wine = pathlib.Path(tmp) / "wine"
            (wine / "bin").mkdir(parents=True)
            (wine / "bin" / "wine").write_text("#!/bin/sh\n", encoding="utf-8")
            k1 = template_key(
                wine_root=wine,
                preset="standard",
                font_mode="noto",
                font_smooth="rgb",
                cjk_fonts=True,
                dpi=96,
                no_winetricks=False,
            )
            k2 = template_key(
                wine_root=wine,
                preset="game",
                font_mode="noto",
                font_smooth="rgb",
                cjk_fonts=True,
                dpi=96,
                no_winetricks=False,
            )
            k3 = template_key(
                wine_root=wine,
                preset="standard",
                font_mode="noto",
                font_smooth="rgb",
                cjk_fonts=True,
                dpi=144,
                no_winetricks=False,
            )
            self.assertNotEqual(k1, k2)
            self.assertNotEqual(k1, k3)

    def test_save_find_clone_and_clean_apfs_template(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            src = root / "src_prefix"
            (src / "drive_c" / "windows" / "system32").mkdir(parents=True)
            (src / "system.reg").write_text("WINE REGISTRY Version 2\n", encoding="utf-8")
            (src / "user.reg").write_text("WINE REGISTRY Version 2\n", encoding="utf-8")
            templates = root / "Templates"
            key = "tpl-v1-standard-dpi96-abc123-deadbeef01"

            self.assertIsNone(find_ready_template(templates, key))
            saved = save_template_from_prefix(src, templates, key, {"preset": "standard", "dpi": 96})
            self.assertTrue(saved["saved"])
            ready = find_ready_template(templates, key)
            self.assertIsNotNone(ready)
            self.assertEqual(len(list_templates(templates)), 1)

            dest = root / "cloned_prefix"
            cloned = clone_from_template(ready, dest)
            self.assertGreaterEqual(cloned["elapsed_ms"], 0)
            self.assertTrue((dest / "system.reg").is_file())
            self.assertFalse((dest / TEMPLATE_MARKER).exists())

            removed = clean_templates(templates)
            self.assertEqual(removed, 1)
            self.assertEqual(list_templates(templates), [])

    def test_validate_font_file_checks_magic_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            valid_ttf = root / "ok.ttf"
            valid_ttf.write_bytes(b"\x00\x01\x00\x00" + b"\x00" * 32)
            valid_otf = root / "ok.otf"
            valid_otf.write_bytes(b"OTTO" + b"\x00" * 32)
            bad = root / "corrupt.ttf"
            bad.write_bytes(b"<html>not a font</html>")

            self.assertTrue(validate_font_file(valid_ttf)[0])
            self.assertTrue(validate_font_file(valid_otf)[0])
            ok, reason = validate_font_file(bad)
            self.assertFalse(ok)
            self.assertIn("not a valid", reason)

    def test_korean_font_substitutes_and_winetricks_log_merge(self) -> None:
        reg = "\n".join(
            font_registry_lines(
                mode="noto",
                primary_family="LXGW Neo XiHei Plus",
                font_file="LXGWNeoXiHeiPlus.ttf",
                smooth="rgb",
                extra_fonts=(("NotoSansKR-Regular.ttf", "Noto Sans KR"),),
                korean_family="Noto Sans KR",
            )
        )
        for key in ("Malgun Gothic", "Gulim"):
            self.assertIn(f'"{key}"="Noto Sans KR"', reg)
        self.assertGreater(len(KR_FONT_KEYS), 5)
        self.assertIn("galgame", EXTENDED_WINETRICKS_PRESETS)
        self.assertIn("media", EXTENDED_WINETRICKS_PRESETS)

        with tempfile.TemporaryDirectory() as tmp:
            prefix = pathlib.Path(tmp)
            (prefix / "winetricks.log").write_text("# comment\nvcrun2022\nlavfilters\nd3dcompiler_47\n", encoding="utf-8")
            merged = read_installed_verbs(prefix, ["corefonts", "vcrun2022"])
            self.assertEqual(merged, ("corefonts", "vcrun2022", "lavfilters", "d3dcompiler_47"))


if __name__ == "__main__":
    unittest.main()
