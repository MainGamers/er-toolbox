"""所有清理测试只写临时目录，系统确认由测试替身接管。"""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from er_toolbox import paths, storage


class StorageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.api = storage.StorageSettings()
        root = patch.object(paths, "app_root", return_value=self.root)
        root.start()
        self.addCleanup(root.stop)
        ask = patch.object(storage, "_message", return_value=True)
        self.ask = ask.start()
        self.addCleanup(ask.stop)
        self.extra = self.file("player/keep.txt")
        self.cache = self.file("webview/EBWebView/Default/Cache/entry")
        folder = self.root / "player"
        self.api.save_backups = SimpleNamespace(config=SimpleNamespace(backup_dir=str(folder)))
        docs = patch.object(paths, "save_backup_dir", return_value=self.root / "documents")
        docs.start()
        self.addCleanup(docs.stop)
        self.data = self.file("output/ui_prefs.json")
        self.backup = self.file("player/20270101_120000_abc123/ER0000.sl2")
        self.index = self.file("player/snapshots.json", json.dumps([
            {"snapshot_id": "20270101_120000_abc123", "file_path": str(self.backup)}
        ]).encode())

    def file(self, name, content=b"1234"):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return path

    def test_separate_cache(self):
        info = self.api.storage_info()
        self.assertIn("ask_backup", info["labels"])
        self.assertGreater(info["sizes"]["backup"], 0)
        self.assertEqual(info["sizes"]["cache"], 4)
        self.assertEqual(self.api.storage_schedule("cache", True), "scheduled")
        self.assertTrue(self.cache.exists())
        self.api._finish_cleanup()
        self.assertFalse(self.cache.exists())
        self.assertTrue(self.data.exists() and self.backup.exists() and self.extra.exists())

    def test_cancel_and_keep_backup(self):
        self.assertEqual(self.api.storage_schedule("all"), "scheduled")
        self.assertEqual(self.api.storage_schedule("cancel"), "cancelled")
        self.api._finish_cleanup()
        self.assertTrue(self.data.exists())
        self.assertEqual(self.api.storage_schedule("all"), "scheduled")
        self.api._finish_cleanup()
        self.assertFalse(self.data.exists())
        self.assertTrue(self.backup.exists() and self.extra.exists())

    def test_confirm_twice(self):
        self.ask.side_effect = [True, False, True, True]
        self.assertEqual(self.api.storage_schedule("all", True), "cancelled")
        self.api._finish_cleanup()
        self.assertTrue(self.backup.exists())
        self.assertEqual(self.api.storage_schedule("all", True), "scheduled")
        self.api._finish_cleanup()
        self.assertFalse(self.backup.exists())
        self.assertTrue(self.extra.exists())

    def test_recheck_on_exit(self):
        self.assertFalse(self.api.storage_open(".."))
        self.assertEqual(self.api.storage_schedule("all", True), "scheduled")
        self.data.write_bytes(b"changed")
        self.api._finish_cleanup()
        self.assertTrue(self.backup.exists() and self.data.exists())
        self.ask.assert_called_with("changed")

    def test_unsafe_link(self):
        with patch.object(storage.stat, "S_ISLNK", return_value=True):
            self.assertEqual(self.api.storage_schedule("cache"), "failed")
        self.assertTrue(self.cache.exists())

    def test_unsafe_snapshot(self):
        self.index.write_text(json.dumps([{"snapshot_id": "..", "file_path": str(self.extra)}]))
        self.assertEqual(self.api.storage_schedule("all", True), "failed")
        self.assertTrue(self.extra.exists())

    def test_original_protection(self):
        original = self.file("backup/regulation.bin.original")
        self.assertEqual(self.api.storage_schedule("all", True), "protected")
        self.assertTrue(original.exists())

    def test_migrate_original(self):
        old = self.root / "legacy"
        source = self.file("legacy/backup/regulation.bin.original")
        self.file("legacy/backup/backup_manifest.json", json.dumps({
            "game_reg_path": "C:/Game/regulation.bin", "local_backup_path": str(source)
        }).encode())
        paths._migrate_legacy_exe_data_from(old, self.root)
        manifest = json.loads((self.root / "backup/backup_manifest.json").read_text("utf-8"))
        self.assertEqual(Path(manifest["local_backup_path"]), (self.root / "backup/regulation.bin.original").resolve())
        self.assertTrue(source.exists())
