from __future__ import annotations

import pathlib
import struct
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
    GALGAME_CN_REPLACEMENT_KEYS,
    GB2312_CODEPAGE_BIT,
    JIS_CODEPAGE_BIT,
    PRIMARY_PAN_CJK_FAMILY,
    base_system_font_entries,
    base_system_font_registry_lines,
    cjk_font_substitutes,
    cleanup_conflicting_prefix_fonts,
    font_registry_lines,
    galgame_cn_replacement_lines,
    missing_base_system_fonts,
    patch_pan_cjk_ttf_for_wine,
    stale_font_registry_removal_lines,
    tahoma_system_link_needs_heal,
)


def _decode_multi_sz_entry(lines: list[str], key_name: str) -> list[str]:
    flat_lines = "\n".join(lines).splitlines()
    prefix = f'"{key_name}"=hex(7):'
    for idx, line in enumerate(flat_lines):
        if not line.startswith(prefix):
            continue
        chunks = [line[len(prefix) :]]
        cursor = idx + 1
        while chunks[-1].endswith("\\") and cursor < len(flat_lines):
            chunks[-1] = chunks[-1][:-1]
            chunks.append(flat_lines[cursor].strip())
            cursor += 1
        raw_hex = "".join(chunks)
        raw_bytes = bytes(int(tok, 16) for tok in raw_hex.split(",") if tok)
        decoded = raw_bytes.decode("utf-16-le")
        return [item for item in decoded.split("\0") if item]
    raise AssertionError(f"REG_MULTI_SZ entry for {key_name!r} not found")


class FontPolicyTests(unittest.TestCase):
    PRIMARY = PRIMARY_PAN_CJK_FAMILY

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

    def test_shiftjis_128_charset_substitutes_map_to_gb2312_134(self) -> None:
        mappings = cjk_font_substitutes(self.PRIMARY)
        for family in (
            "MS Gothic",
            "MS PGothic",
            "MS Mincho",
            "Meiryo",
            "Yu Gothic",
            "ＭＳ ゴシック",
            "SimSun",
            "Microsoft YaHei",
        ):
            self.assertEqual(mappings[f"{family},128"], f"{self.PRIMARY},134")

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
        self.assertIn(f'"MS Gothic,128"="{self.PRIMARY},134"', text)
        self.assertIn(f'"SimSun,128"="{self.PRIMARY},134"', text)
        self.assertNotIn("[HKEY_CURRENT_USER\\Software\\Wine\\Fonts\\Replacements]", text)

    def test_system_link_puts_pan_cjk_static_ttf_first(self) -> None:
        lines = font_registry_lines(
            mode="noto",
            primary_family=self.PRIMARY,
            font_file="LXGWNeoXiHeiPlus.ttf",
            smooth="rgb",
            extra_fonts=[("ExtraFallback.ttf", "Extra Fallback")],
        )
        text = "\n".join(lines)
        for target in FONT_LINK_TARGETS:
            self.assertIn(f'"{target}"=hex(7):', text)
            entries = _decode_multi_sz_entry(lines, target)
            self.assertEqual(entries[0], f"LXGWNeoXiHeiPlus.ttf,{self.PRIMARY}")
            self.assertEqual(entries[1], "ExtraFallback.ttf,Extra Fallback")
        for jp_target in ("MS Gothic", "MS PGothic", "MS Mincho", "Meiryo", "Yu Gothic", "ＭＳ ゴシック"):
            self.assertIn(jp_target, FONT_LINK_TARGETS)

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
        self.assertIn('"MS Gothic,128"=-', text)
        self.assertIn('"SimSun,128"=-', text)

    def test_reset_removes_lxgw_font_link_and_registration(self) -> None:
        lines = font_registry_lines(
            mode="reset",
            primary_family=None,
            font_file=None,
            smooth="rgb",
        )
        text = "\n".join(lines)
        self.assertIn('"LXGW Neo XiHei Plus (TrueType)"=-', text)
        self.assertIn('"LXGW Neo Xi Hei Plus (TrueType)"=-', text)
        self.assertIn('"MS Gothic,128"=-', text)
        for target in FONT_LINK_TARGETS:
            self.assertIn(f'"{target}"=-', text)

    def test_galgame_cn_mode_emits_wine_replacements_shiftjis_and_first_system_link(self) -> None:
        lines = font_registry_lines(
            mode="galgame-cn",
            primary_family=self.PRIMARY,
            font_file="LXGWNeoXiHeiPlus.ttf",
            smooth="rgb",
        )
        text = "\n".join(lines)
        self.assertIn("[-HKEY_CURRENT_USER\\Software\\Wine\\Fonts\\Replacements]", text)
        self.assertIn("[HKEY_CURRENT_USER\\Software\\Wine\\Fonts\\Replacements]", text)
        clear_idx = lines.index("[-HKEY_CURRENT_USER\\Software\\Wine\\Fonts\\Replacements]")
        set_idx = lines.index("[HKEY_CURRENT_USER\\Software\\Wine\\Fonts\\Replacements]")
        self.assertLess(clear_idx, set_idx)

        for required in (
            "MS Gothic",
            "MS PGothic",
            "MS Mincho",
            "Meiryo",
            "Yu Gothic",
            "ＭＳ ゴシック",
        ):
            self.assertIn(required, GALGAME_CN_REPLACEMENT_KEYS)
            self.assertIn(f'"{required}"="{self.PRIMARY}"', text)
            self.assertIn(f'"{required},128"="{self.PRIMARY},134"', text)

        self.assertIn(f'"{self.PRIMARY} (TrueType)"="LXGWNeoXiHeiPlus.ttf"', text)
        self.assertEqual(
            _decode_multi_sz_entry(lines, "MS Gothic")[0],
            f"LXGWNeoXiHeiPlus.ttf,{self.PRIMARY}",
        )

        rep_only = "\n".join(galgame_cn_replacement_lines(self.PRIMARY))
        self.assertIn('"MS Gothic"="LXGW Neo XiHei Plus"', rep_only)
        self.assertIn('"NSimSun"="LXGW Neo XiHei Plus"', rep_only)
        self.assertIn('"ＭＳ ゴシック"="LXGW Neo XiHei Plus"', rep_only)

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

    def test_cleanup_conflicting_prefix_fonts_quarantines_clutter_and_finds_stale_reg(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            fonts_dir = root / "drive_c" / "windows" / "Fonts"
            fonts_dir.mkdir(parents=True)
            (fonts_dir / "LXGWNeoXiHeiPlus.ttf").write_bytes(b"\x00\x01\x00\x00" + b"A" * 32)
            (fonts_dir / "mingliub.ttc").write_bytes(b"ttcf" + b"B" * 64)
            (fonts_dir / "simsun.ttc").write_bytes(b"ttcf" + b"C" * 64)
            (fonts_dir / "vgasys.fon").write_bytes(b"MZ" + b"D" * 16)

            system_reg = root / "system.reg"
            system_reg.write_text(
                "WINE REGISTRY Version 2\n\n"
                "[Software\\\\Microsoft\\\\Windows NT\\\\CurrentVersion\\\\Fonts] 1796496778\n"
                '"LXGW Neo XiHei Plus (TrueType)"="LXGWNeoXiHeiPlus.ttf"\n'
                '"MingLiU-ExtB (TrueType)"="mingliub.ttc"\n'
                '"SimSun & NSimSun (TrueType)"="simsun.ttc"\n',
                encoding="utf-8",
            )

            qdir = root / ".port86-quarantined-fonts"
            result = cleanup_conflicting_prefix_fonts(
                fonts_dir,
                quarantine_dir=qdir,
                system_reg_path=system_reg,
            )
            self.assertEqual(result["removed_count"], 2)
            self.assertEqual(sorted(result["removed"]), ["mingliub.ttc", "simsun.ttc"])
            self.assertTrue((fonts_dir / "LXGWNeoXiHeiPlus.ttf").is_file())
            self.assertTrue((fonts_dir / "vgasys.fon").is_file())
            self.assertFalse((fonts_dir / "mingliub.ttc").exists())
            self.assertIsNotNone(result["quarantine_dir"])
            self.assertTrue((pathlib.Path(str(result["quarantine_dir"])) / "mingliub.ttc").is_file())
            self.assertEqual(
                sorted(result["stale_registry_names"]),
                ["MingLiU-ExtB (TrueType)", "SimSun & NSimSun (TrueType)"],
            )
            reg_lines = stale_font_registry_removal_lines(result["stale_registry_names"])
            self.assertIn('"MingLiU-ExtB (TrueType)"=-', "\n".join(reg_lines))

    def test_patch_pan_cjk_ttf_sets_jis_bit_and_normalizes_halfwidth_avg_char_width(self) -> None:
        def build_minimal_ttf(upem: int, xavg: int, ul_cp1: int) -> bytes:
            head = bytearray(54)
            struct.pack_into(">H", head, 18, upem)
            os2 = bytearray(96)
            struct.pack_into(">Hh", os2, 0, 4, xavg)
            struct.pack_into(">I", os2, 78, ul_cp1)
            # SFNT header (12) + 2 table records (32) = 44
            os2_off = 44
            head_off = os2_off + 96
            buf = bytearray(head_off + 56)
            struct.pack_into(">IHHHH", buf, 0, 0x00010000, 2, 32, 1, 0)
            buf[12:16] = b"OS/2"
            struct.pack_into(">III", buf, 16, 0, os2_off, 96)
            buf[28:32] = b"head"
            struct.pack_into(">III", buf, 32, 0, head_off, 54)
            buf[os2_off : os2_off + 96] = os2
            buf[head_off : head_off + 54] = head
            return bytes(buf)

        with tempfile.TemporaryDirectory() as tmp:
            ttf = pathlib.Path(tmp) / "LXGWNeoXiHeiPlus.ttf"
            ttf.write_bytes(build_minimal_ttf(2048, 1978, 0x6014019F))
            res = patch_pan_cjk_ttf_for_wine(ttf)
            self.assertTrue(res["patched"])
            self.assertEqual(res["x_avg_char_width"], 1024)
            self.assertTrue(bool(res["ul_cp1"] & JIS_CODEPAGE_BIT))
            self.assertTrue(bool(res["ul_cp1"] & GB2312_CODEPAGE_BIT))
            # Idempotent second call
            res2 = patch_pan_cjk_ttf_for_wine(ttf)
            self.assertFalse(res2["patched"])

    def test_tahoma_system_link_needs_heal_detects_locale_clobber(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sreg = pathlib.Path(tmp) / "system.reg"
            sreg.write_text(
                "[Software\\\\Microsoft\\\\Windows NT\\\\CurrentVersion\\\\FontLink\\\\SystemLink] 1796527547\n"
                '"Tahoma"=str(7):"MSGOTHIC.TTC,MS UI Gothic\\0SIMSUN.TTC,SimSun\\0"\n',
                encoding="utf-8",
            )
            self.assertTrue(tahoma_system_link_needs_heal(sreg))
            sreg.write_text(
                "[Software\\\\Microsoft\\\\Windows NT\\\\CurrentVersion\\\\FontLink\\\\SystemLink] 1796527547\n"
                '"Tahoma"=str(7):"LXGWNeoXiHeiPlus.ttf,LXGW Neo XiHei Plus\\0"\n',
                encoding="utf-8",
            )
            self.assertFalse(tahoma_system_link_needs_heal(sreg))

if __name__ == "__main__":
    unittest.main()
