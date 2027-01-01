"""Tests for save parsing, 42 achievements, gear, key items, bosses, drop helper, i18n, and controller."""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import unittest

from er_toolbox import __version__, packaged_exe_filename
from er_toolbox.bosses.tracker import build_boss_report, format_boss_report_text
from er_toolbox.drop.bnd4 import BND4Archive
from er_toolbox.drop.crypto import decrypt_er_regulation
from er_toolbox.drop.dcx import decompress_dcx
from er_toolbox.drop.item_lot import CAT_GOODS, CAT_WEAPON, OFF_LOT_NUMS, inspect_regulation_bytes
from er_toolbox.drop.param import ParamFile
from er_toolbox.drop.service import (
    apply_drop_mod,
    classify_regulation,
    detect_modified_drop_profile,
    restore_original_regulation,
)
from er_toolbox.gear.tracker import build_gear_report, format_gear_report_text
from er_toolbox.guide.catalog import ACHIEVEMENTS, COLLECTIBLES_BY_CATEGORY
from er_toolbox.guide.save import (
    ITEM_TYPE_ACCESSORY,
    ITEM_TYPE_GOODS,
    ITEM_TYPE_PROTECTOR,
    ITEM_TYPE_WEAPON,
    load_save,
)
from er_toolbox.guide.tracker import build_report, format_report_text
from er_toolbox.i18n import SUPPORTED_LOCALES, locales_dir, reset_for_tests, set_preference, t
from er_toolbox.keyitems.tracker import build_key_report, format_key_report_text
from er_toolbox.save_backup import SaveBackupManager, is_elden_ring_running
from er_toolbox.ui.web_bridge import ToolboxController

from tests.helpers import build_synthetic_regulation, build_synthetic_sl2


class TestEldenRingToolbox(unittest.TestCase):
    def setUp(self) -> None:
        reset_for_tests(preference="zh-CN", locale_code="zh-CN")

    def test_version_and_exe_name(self) -> None:
        self.assertEqual(__version__, "0.0.2")
        self.assertEqual(packaged_exe_filename(), "ERAchievementGuide-0.0.2.exe")

    def test_catalog_counts(self) -> None:
        self.assertEqual(len(ACHIEVEMENTS), 42)
        self.assertEqual(len(COLLECTIBLES_BY_CATEGORY["armament"]), 9)
        self.assertEqual(len(COLLECTIBLES_BY_CATEGORY["ash"]), 6)
        self.assertEqual(len(COLLECTIBLES_BY_CATEGORY["spell"]), 7)
        self.assertEqual(len(COLLECTIBLES_BY_CATEGORY["talisman"]), 8)

    def test_locales_parity(self) -> None:
        base_keys = set(json.loads((locales_dir() / "en.json").read_text(encoding="utf-8")).keys())
        for code in SUPPORTED_LOCALES:
            data = json.loads((locales_dir() / f"{code}.json").read_text(encoding="utf-8"))
            self.assertEqual(set(data.keys()), base_keys, f"Locale key mismatch for {code}")
        set_preference("ja", persist=False)
        self.assertIn("エルデンリング", t("app.title"))
        set_preference("en", persist=False)
        self.assertIn("Elden Ring", t("app.title"))

    def test_save_parsing_and_all_reports(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sl2 = build_synthetic_sl2(
                Path(tmp) / "ER0000.sl2",
                char_name="Melina",
                level=175,
                runes=123456,
                owned_encoded_ids=[
                    # Upgraded +10 Sword of Night and Flame (2140000 + 10)
                    ITEM_TYPE_WEAPON | 2140010,
                    # Mimic Tear Ashes
                    ITEM_TYPE_GOODS | 207010,
                    # Comet Azur
                    ITEM_TYPE_GOODS | 4200,
                    # Radagon Icon
                    ITEM_TYPE_ACCESSORY | 3070,
                    # White Mask
                    ITEM_TYPE_PROTECTOR | 680000,
                    # Godrick's Great Rune + Whetstone Knife
                    ITEM_TYPE_GOODS | 191,
                    ITEM_TYPE_GOODS | 8590,
                ],
                event_flags={
                    10000800: True,   # Godrick
                    15000800: True,   # Malenia
                    21010800: True,   # DLC Messmer
                },
            )

            save = load_save(sl2, [ITEM_TYPE_WEAPON | 2140000, ITEM_TYPE_GOODS | 207000])
            self.assertEqual(len(save.occupied_slots), 1)
            self.assertEqual(save.occupied_slots[0].name, "Melina")
            self.assertEqual(save.occupied_slots[0].level, 175)
            self.assertIn(ITEM_TYPE_WEAPON | 2140000, save.occupied_slots[0].owned_ids)

            guide_rep = build_report(save_path=sl2)
            self.assertEqual(guide_rep.total_count, 42)
            arm_ach = next(a for a in guide_rep.achievements if a.definition.ach_id == "ACH14")
            self.assertEqual(arm_ach.owned_count, 1)
            self.assertEqual(arm_ach.total_count, 9)
            self.assertIn("Melina", format_report_text(guide_rep))

            gear_rep = build_gear_report(save_path=sl2)
            self.assertTrue(gear_rep.scan_ok)
            self.assertGreaterEqual(gear_rep.owned_count, 4)
            self.assertIn("Melina", format_gear_report_text(gear_rep))

            key_rep = build_key_report(save_path=sl2)
            self.assertTrue(key_rep.scan_ok)
            self.assertGreaterEqual(key_rep.owned_count, 2)
            self.assertIn("Melina", format_key_report_text(key_rep))

            boss_rep = build_boss_report(save_path=sl2)
            self.assertTrue(boss_rep.scan_ok)
            self.assertEqual(boss_rep.defeated_count, 3)
            self.assertEqual(boss_rep.group_defeated["dlc_sote"], 1)
            self.assertIn("Melina", format_boss_report_text(boss_rep))

    def test_real_layout_boundaries(self) -> None:
        from er_toolbox.guide.save import SaveError, collect_owned_ids, parse_slot
        from er_toolbox.guide.flags import flag_offset, read_event_flag
        from er_toolbox.bosses.catalog import all_bosses
        from er_toolbox.keyitems.catalog import all_key_items

        self.assertEqual(flag_offset(10000800), (11067 * 125 + 100, 7))
        self.assertEqual(flag_offset(1252380800), (13686 * 125 + 100, 7))
        self.assertEqual(flag_offset(2048440800), (1071 * 125 + 100, 7))
        self.assertEqual(len({b.flag_id for b in all_bosses()}), 41)
        for fid in [b.flag_id for b in all_bosses()] + [f for i in all_key_items() for f in i.flags]:
            self.assertIsNotNone(flag_offset(fid))
        with tempfile.TemporaryDirectory() as tmp:
            path = build_synthetic_sl2(
                Path(tmp) / "ER0000.sl2", ng_cycle=4, runes=1234,
                storage_ids=[2140010, ITEM_TYPE_GOODS | 207010],
                event_flags={1252380800: True, 60701: True},
            )
            char = load_save(path).occupied_slots[0]
            self.assertEqual((char.ng_cycle, char.runes), (4, 1234))
            raw = char.raw + b"ER_NG_CYCLE:" + (3090000).to_bytes(4, "little") + b"ERFLAGS1"
            self.assertEqual(collect_owned_ids(raw, [2140000, 3090000, ITEM_TYPE_GOODS | 207000])[0],
                             {2140000, ITEM_TYPE_GOODS | 207000})
            self.assertTrue(read_event_flag(raw, 1252380800))
            self.assertFalse(read_event_flag(raw, 1252520800))
            self.assertIsNone(read_event_flag(raw, 99999999))
            self.assertIsNone(read_event_flag(raw[:50000], 10000800))
            self.assertTrue(next(k.owned for k in build_key_report(path).items if k.item.item_id == 8951))
            with self.assertRaises(SaveError):
                parse_slot(raw.replace(b"FACE", b"----", 1))

    def test_invalid_save_is_not_missing_progress(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = build_synthetic_sl2(Path(tmp) / "ER0000.sl2")
            report = build_boss_report(path, slot_index=8)
            self.assertFalse(report.scan_ok)
            self.assertTrue(all(b.defeated is None for b in report.bosses))
            path.write_bytes(b"BND4")
            self.assertFalse(build_gear_report(path).scan_ok)
            self.assertFalse(build_key_report(path).scan_ok)
            self.assertFalse(any(a.missing for a in build_report(path).achievements))

    @unittest.skipUnless(os.environ.get("ER_TEST_SAVE"), "未指定只读验收存档")
    def test_local_save_cross_checks(self) -> None:
        from er_toolbox.guide.flags import read_event_flag
        from er_toolbox.bosses.catalog import all_bosses

        # 对照各地图 Boss 旗标和独立的全局击败标记，来源见 README。
        global_flags = {
            10000800: 9101, 14000800: 9118, 1252380800: 9130, 12090800: 9133,
            12040800: 9108, 12030850: 9111, 16000800: 9122, 11000800: 9104,
            1252520800: 9131, 12050800: 9112, 13000830: 9115, 13000800: 9116,
            15000800: 9120, 11050800: 9107, 19000800: 9123, 10000850: 9100,
            1043300800: 9180, 14000850: 9117, 1035500800: 9181, 39200800: 9126,
            1039540800: 9182, 16000850: 9121, 11000850: 9105, 35000800: 9125,
            12080800: 9132, 12010800: 9109, 12020850: 9134, 12020800: 9110,
            1051570800: 9184, 15000850: 9119, 13000850: 9114, 20000800: 9140,
            2048440800: 9190, 22000800: 9148, 2049480800: 9164, 2050480800: 9162,
            21010800: 9146, 2044450800: 9160, 28000800: 9156, 25000800: 9155,
            20010800: 9143,
        }
        self.assertEqual(set(global_flags), {b.flag_id for b in all_bosses()})
        slots = load_save(Path(os.environ["ER_TEST_SAVE"])).occupied_slots
        self.assertTrue(slots)
        for slot in slots:
            def read(fid: int):
                return read_event_flag(slot.raw, fid, slot.flag_offset)
            if slot.ng_cycle <= 8:
                self.assertTrue(read(50 + slot.ng_cycle))
            for fid, global_id in global_flags.items():
                with self.subTest(index=slot.index, flag=fid):
                    self.assertIsNotNone(read(fid))
                    self.assertEqual(read(fid), read(global_id))

    def test_drop_mod_patch_and_restore(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            reg_path = build_synthetic_regulation(
                tdir / "regulation.bin",
                enemy_rows=[
                    # Repeatable weapon drop (weight 10 vs empty 990)
                    (100010, [7140000, 0], [CAT_WEAPON, 0], [10, 990], [-1, -1]),
                    # Repeatable Golden Rune [1] (2900) drop
                    (100020, [2900, 0], [CAT_GOODS, 0], [50, 950], [-1, -1]),
                    # One-time drop with positive row-level getItemFlagId -> must NOT be drop-rate patched
                    (100030, [7140000, 0], [CAT_WEAPON, 0], [100, 900], [-1, -1], 50001),
                ],
                map_rows=[
                    # Map pickup: Lord's Rune (2919) -> quantity should become 25
                    (200010, [2919, 0], [CAT_GOODS, 0], [1000, 0], [-1, -1], 60001),
                    # Map pickup: DLC Shadow Realm Rune [1] (2002951) -> quantity should become 25
                    (200020, [2002951, 0], [CAT_GOODS, 0], [1000, 0], [-1, -1], 60002),
                    # Boss Remembrance: Base Godrick (2950) -> quantity should become 5
                    (200030, [2950, 0], [CAT_GOODS, 0], [1000, 0], [-1, -1], 60003),
                    # Boss Remembrance: DLC Dancing Lion (2002900) -> quantity should become 5
                    (200040, [2002900, 0], [CAT_GOODS, 0], [1000, 0], [-1, -1], 60004),
                    # Non-rune pickup: Smithing Stone (10100) -> quantity must stay 1
                    (200050, [10100, 0], [CAT_GOODS, 0], [1000, 0], [-1, -1], 60005),
                ],
                dcx_algo="ZSTD",
            )
            bdir = tdir / "backup"
            self.assertEqual(classify_regulation(reg_path, backup_dir_override=bdir).kind, "original")

            generated, installed = apply_drop_mod(
                reg_path,
                guaranteed_enemy_drop=True,
                rune_multiplier=25,
                boss_remembrance_multiplier=5,
                backup_dir_override=bdir,
            )
            self.assertEqual(generated.summary.dcx_algo, "ZSTD")
            self.assertEqual(generated.summary.enemy_repeatable_rows, 2)
            self.assertEqual(generated.summary.enemy_drop_patched_rows, 2)
            self.assertEqual(generated.summary.rune_patched_rows, 3)
            self.assertEqual(generated.summary.rune_patched_slots, 3)
            self.assertEqual(generated.summary.boss_remembrance_patched_rows, 2)
            self.assertEqual(generated.summary.boss_remembrance_patched_slots, 2)
            self.assertEqual(installed.manifest["installed_mode"], "guaranteed_drop+rune_x25+boss_rem_x5")
            self.assertEqual(classify_regulation(reg_path, backup_dir_override=bdir).kind, "modified")

            # Verify detected profile matches exact applied settings
            profile = detect_modified_drop_profile(reg_path)
            self.assertTrue(profile.enemy_all_drop)
            self.assertEqual(profile.rune_multiplier, 25)
            self.assertEqual(profile.boss_remembrance_multiplier, 5)

            # Verify map rune & remembrance quantities at exact OFF_LOT_NUMS (0x8A) while non-rune stays 1
            _iv, dec, _pad = decrypt_er_regulation(reg_path.read_bytes())
            bnd, algo = decompress_dcx(dec)
            self.assertEqual(algo, "ZSTD")
            arc = BND4Archive.parse(bnd)
            map_param = ParamFile(arc.find_entry("ItemLotParam_map.param").data)
            self.assertEqual(map_param.get_row_bytes(map_param.rows[0])[OFF_LOT_NUMS], 25)
            self.assertEqual(map_param.get_row_bytes(map_param.rows[1])[OFF_LOT_NUMS], 25)
            self.assertEqual(map_param.get_row_bytes(map_param.rows[2])[OFF_LOT_NUMS], 5)
            self.assertEqual(map_param.get_row_bytes(map_param.rows[3])[OFF_LOT_NUMS], 5)
            self.assertEqual(map_param.get_row_bytes(map_param.rows[4])[OFF_LOT_NUMS], 1)

            info = inspect_regulation_bytes(reg_path.read_bytes())
            self.assertEqual(info["rune_lot_rows"], 3)
            self.assertEqual(info["boss_remembrance_lot_rows"], 2)
            self.assertEqual(info["rune_multiplier"], 25)
            self.assertEqual(info["boss_remembrance_multiplier"], 5)

            res = restore_original_regulation(reg_path, backup_dir_override=bdir)
            self.assertTrue(res.ok)
            self.assertEqual(classify_regulation(reg_path, backup_dir_override=bdir).kind, "original")

    def test_bnd4_patch_preserves_game_header_and_hash_table(self) -> None:
        """Regression: rebuilding the BND4 corrupted endian/format bytes and dropped the hash table -> game crash."""
        import struct as _struct

        from tests.helpers import build_synthetic_regulation as _build
        from er_toolbox.drop.item_lot import patch_regulation_bytes

        with tempfile.TemporaryDirectory() as tmp:
            reg_path = _build(
                Path(tmp) / "regulation.bin",
                enemy_rows=[(100010, [7140000, 0], [CAT_WEAPON, 0], [10, 990], [-1, -1])],
                map_rows=[(200010, [2919, 0], [CAT_GOODS, 0], [1000, 0], [-1, -1], 60001)],
                dcx_algo="ZSTD",
            )
            _iv, dec, _pad = decrypt_er_regulation(reg_path.read_bytes())
            bnd, _algo = decompress_dcx(dec)
            # Emulate the real game header: unicode=1, format=0x74, extended=4 with a trailing hash table
            game_like = bytearray(bnd)
            game_like[0x30:0x33] = bytes([1, 0x74, 4])
            hash_off = len(game_like)
            _struct.pack_into("<q", game_like, 0x38, hash_off)
            game_like += b"HASHTABLE-SENTINEL"
            arc = BND4Archive.parse(bytes(game_like))
            enemy = arc.find_entry("ItemLotParam_enemy.param")
            enemy.data = bytes(len(enemy.data))
            out = arc.serialize()
            self.assertEqual(len(out), len(game_like))
            self.assertEqual(out[:0x40], bytes(game_like[:0x40]))
            self.assertTrue(out.endswith(b"HASHTABLE-SENTINEL"))
            self.assertEqual(out[0x09], 0)  # never big-endian

            # Full pipeline keeps the BND4 header byte-identical
            new_raw, _summary = patch_regulation_bytes(reg_path.read_bytes(), rune_multiplier=5)
            _iv2, dec2, _pad2 = decrypt_er_regulation(new_raw)
            bnd2, _ = decompress_dcx(dec2)
            self.assertEqual(len(bnd2), len(bnd))
            self.assertEqual(bnd2[:0x40], bnd[:0x40])
            # ZSTD frame must match Elden Ring's decompressor limits (SoulsFormats profile):
            # no content size / checksum / dict id, and windowLog <= 16 (64 KiB max block size)
            fhd = dec2[0x4C + 4]
            self.assertEqual(dec2[0x4C:0x50], b"\x28\xb5\x2f\xfd")
            self.assertEqual(fhd, 0)
            wd = dec2[0x4C + 5]
            self.assertLessEqual((wd >> 3) + 10, 16)

    def test_save_backup_and_controller(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            sl2 = build_synthetic_sl2(tdir / "ER0000.sl2", char_name="Ranni", level=120)
            mgr = SaveBackupManager(state_root=tdir / "backups")

            snap = mgr.create_snapshot(sl2, name="Before Ending", character_name="Ranni", character_level=120)
            self.assertEqual(len(mgr.list_snapshots()), 1)

            mgr.rename_snapshot(snap.snapshot_id, "Before Age of Stars")
            self.assertEqual(mgr.list_snapshots()[0].name, "Before Age of Stars")

            # Modify live save then restore
            sl2.write_bytes(b"CORRUPTED")
            res = mgr.restore_snapshot(snap.snapshot_id, target_save=sl2, check_game_running=False)
            self.assertTrue(res["ok"])
            self.assertEqual(load_save(sl2).occupied_slots[0].name, "Ranni")

            reg = build_synthetic_regulation(
                tdir / "regulation.bin",
                [(100010, [7140000, 0], [CAT_WEAPON, 0], [10, 990], [-1, -1])],
            )
            ctrl = ToolboxController(prefilled_regulation=reg, backup_root=tdir / "ctrl_backups")
            ctrl.custom_save_path = sl2
            state = ctrl.refresh()
            self.assertEqual(state["version"], "0.0.2")
            self.assertEqual(state["total_count"], 42)
            self.assertTrue(state["save_detected"])
            self.assertIsInstance(is_elden_ring_running(), bool)

    def test_frozen_paths_isolated_and_legacy_migration(self) -> None:
        import json
        import os
        from unittest import mock
        from er_toolbox import paths as er_paths

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shared_exe_dir = root / "SharedTools"
            shared_exe_dir.mkdir()
            fake_exe = shared_exe_dir / "ERAchievementGuide-0.0.2.exe"
            fake_exe.write_bytes(b"")
            fake_local = root / "LocalAppData"

            (shared_exe_dir / "backup").mkdir()
            (shared_exe_dir / "backup" / "regulation.bin.original").write_bytes(b"ER_VANILLA")
            (shared_exe_dir / "backup" / "Data0.bdt.original").write_bytes(b"DS3_VANILLA")
            (shared_exe_dir / "backup" / "backup_manifest.json").write_text(
                json.dumps({"game_reg_path": "C:/ER/regulation.bin"}),
                encoding="utf-8",
            )
            (shared_exe_dir / "output").mkdir()
            (shared_exe_dir / "output" / "ui_prefs.json").write_text(
                json.dumps({"language": "en"}),
                encoding="utf-8",
            )

            with (
                mock.patch.object(er_paths, "is_frozen", return_value=True),
                mock.patch.object(er_paths.sys, "executable", str(fake_exe)),
                mock.patch.dict(os.environ, {"LOCALAPPDATA": str(fake_local)}, clear=False),
            ):
                os.environ.pop(er_paths.DATA_DIR_ENV_VAR, None)
                expected_root = fake_local / "GameMods" / "ERAchievementGuide"
                self.assertEqual(er_paths.app_root(), expected_root)
                self.assertEqual(er_paths.webview_data_dir(), expected_root / "webview")

                copied = er_paths.migrate_legacy_exe_data(force=True)
                self.assertIn("backup/regulation.bin.original", copied)
                self.assertIn("backup/backup_manifest.json", copied)
                self.assertIn("output/ui_prefs.json", copied)
                self.assertTrue((expected_root / "backup" / "regulation.bin.original").is_file())
                self.assertFalse((expected_root / "backup" / "Data0.bdt.original").exists())

                (shared_exe_dir / ".portable").write_text("", encoding="utf-8")
                self.assertEqual(er_paths.app_root(), shared_exe_dir / "ERAchievementGuide_Data")


if __name__ == "__main__":
    unittest.main()
