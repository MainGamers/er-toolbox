"""Local backup snapshot manager for Elden Ring saves (ER0000.sl2 / ER0000.co2).

Creates independent local copies of the player's save file, and can restore a
chosen snapshot back onto the live save after the caller confirms. Never patches
or modifies save contents.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import uuid
from typing import Dict, List, Optional

from .i18n import t
from .paths import legacy_save_backup_dirs, save_backup_dir


@dataclass
class SaveSnapshot:
    snapshot_id: str
    name: str
    file_path: str
    source_path: str
    created_at: str
    size_bytes: int
    sha256: str
    character_name: str = ""
    character_level: int = 0
    ng_label: str = ""
    unlocked_count: int = 0
    total_count: int = 42
    is_auto: bool = False

    def to_dict(self) -> Dict[str, object]:
        data = asdict(self)
        data["size_mb"] = round(self.size_bytes / (1024 * 1024), 2)
        data["exists"] = Path(self.file_path).is_file()
        return data


@dataclass
class BackupConfig:
    backup_dir: str
    auto_backup_on_startup: bool = False
    lock_while_game_running: bool = True


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def is_elden_ring_running() -> bool:
    """Return True if eldenring.exe appears to be running on Windows."""
    if os.name != "nt":
        return False
    try:
        out = subprocess.check_output(
            ["tasklist", "/FI", "IMAGENAME eq eldenring.exe", "/NH"],
            stderr=subprocess.DEVNULL,
            timeout=2.0,
        )
        return b"eldenring.exe" in out.lower()
    except Exception:
        return False


class SaveBackupManager:
    """Manage local ER0000.sl2 / ER0000.co2 snapshots."""

    def __init__(self, *, state_root: Optional[Path] = None) -> None:
        self._state_root = Path(state_root) if state_root else save_backup_dir()
        self._state_root.mkdir(parents=True, exist_ok=True)
        self._config_file = self._state_root / "config.json"
        self.config = self._load_config()

    def _load_config(self) -> BackupConfig:
        default_dir = str(self._state_root.resolve())
        if self._config_file.is_file():
            try:
                raw = json.loads(self._config_file.read_text(encoding="utf-8"))
                return BackupConfig(
                    backup_dir=str(raw.get("backup_dir") or default_dir),
                    auto_backup_on_startup=bool(raw.get("auto_backup_on_startup", False)),
                    lock_while_game_running=bool(raw.get("lock_while_game_running", True)),
                )
            except (OSError, json.JSONDecodeError):
                pass
        return BackupConfig(backup_dir=default_dir)

    def _save_config(self) -> None:
        self._state_root.mkdir(parents=True, exist_ok=True)
        self._config_file.write_text(
            json.dumps(asdict(self.config), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    @property
    def backup_root(self) -> Path:
        root = Path(self.config.backup_dir)
        root.mkdir(parents=True, exist_ok=True)
        return root

    @property
    def _manifest_path(self) -> Path:
        return self.backup_root / "snapshots.json"

    def list_snapshots(self) -> List[SaveSnapshot]:
        if not self._manifest_path.is_file():
            return []
        try:
            raw = json.loads(self._manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        out: List[SaveSnapshot] = []
        for entry in raw if isinstance(raw, list) else []:
            if not isinstance(entry, dict):
                continue
            try:
                out.append(SaveSnapshot(**entry))
            except TypeError:
                continue
        out.sort(key=lambda s: s.created_at, reverse=True)
        return out

    def _write_snapshots(self, snapshots: List[SaveSnapshot]) -> None:
        self.backup_root.mkdir(parents=True, exist_ok=True)
        self._manifest_path.write_text(
            json.dumps([asdict(s) for s in snapshots], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def update_config(
        self,
        *,
        backup_dir_path: Optional[str] = None,
        auto_backup_on_startup: Optional[bool] = None,
        lock_while_game_running: Optional[bool] = None,
    ) -> BackupConfig:
        if backup_dir_path:
            old_root = self.backup_root.resolve()
            new_root = Path(backup_dir_path).expanduser().resolve()
            if new_root != old_root:
                new_root.mkdir(parents=True, exist_ok=True)
                snapshots = self.list_snapshots()
                for snap in snapshots:
                    src = Path(snap.file_path)
                    if src.is_file():
                        dest_dir = new_root / snap.snapshot_id
                        dest_dir.mkdir(parents=True, exist_ok=True)
                        dest_file = dest_dir / src.name
                        if not dest_file.exists():
                            shutil.copy2(src, dest_file)
                        snap.file_path = str(dest_file.resolve())
                self.config.backup_dir = str(new_root)
                self._write_snapshots(snapshots)
        if auto_backup_on_startup is not None:
            self.config.auto_backup_on_startup = bool(auto_backup_on_startup)
        if lock_while_game_running is not None:
            self.config.lock_while_game_running = bool(lock_while_game_running)
        self._save_config()
        return self.config

    def create_snapshot(
        self,
        source_path: Path,
        *,
        name: str = "",
        character_name: str = "",
        character_level: int = 0,
        ng_label: str = "",
        unlocked_count: int = 0,
        total_count: int = 42,
        is_auto: bool = False,
    ) -> SaveSnapshot:
        if not source_path.is_file():
            raise FileNotFoundError(t("save_mgr.no_source", path=source_path))
        snap_id = datetime.now().strftime("%Y%m%d_%H%M%S_") + uuid.uuid4().hex[:6]
        snap_dir = self.backup_root / snap_id
        snap_dir.mkdir(parents=True, exist_ok=True)
        dest_file = snap_dir / source_path.name
        shutil.copy2(source_path, dest_file)

        display_name = name.strip() or (
            t("save_mgr.auto_name") if is_auto else datetime.now().strftime("%Y-%m-%d %H:%M")
        )
        snap = SaveSnapshot(
            snapshot_id=snap_id,
            name=display_name,
            file_path=str(dest_file.resolve()),
            source_path=str(source_path.resolve()),
            created_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            size_bytes=dest_file.stat().st_size,
            sha256=_sha256_file(dest_file),
            character_name=character_name,
            character_level=character_level,
            ng_label=ng_label,
            unlocked_count=unlocked_count,
            total_count=total_count,
            is_auto=is_auto,
        )
        snapshots = self.list_snapshots()
        snapshots.insert(0, snap)
        self._write_snapshots(snapshots)
        return snap

    def rename_snapshot(self, snapshot_id: str, new_name: str) -> SaveSnapshot:
        cleaned = new_name.strip()
        if not cleaned:
            raise ValueError(t("save_mgr.empty_name"))
        snapshots = self.list_snapshots()
        for snap in snapshots:
            if snap.snapshot_id == snapshot_id:
                snap.name = cleaned
                self._write_snapshots(snapshots)
                return snap
        raise KeyError(t("save_mgr.not_found"))

    def delete_snapshot(self, snapshot_id: str) -> bool:
        snapshots = self.list_snapshots()
        kept: List[SaveSnapshot] = []
        removed = False
        for snap in snapshots:
            if snap.snapshot_id == snapshot_id:
                removed = True
                snap_file = Path(snap.file_path)
                if snap_file.is_file():
                    try:
                        shutil.rmtree(snap_file.parent)
                    except OSError:
                        pass
            else:
                kept.append(snap)
        if removed:
            self._write_snapshots(kept)
        return removed

    def restore_snapshot(
        self,
        snapshot_id: str,
        target_save: Optional[Path] = None,
        *,
        create_safety_backup: bool = True,
        check_game_running: bool = True,
    ) -> Dict[str, object]:
        if check_game_running and self.config.lock_while_game_running and is_elden_ring_running():
            raise RuntimeError(t("save_mgr.game_running"))

        snapshots = self.list_snapshots()
        chosen = next((s for s in snapshots if s.snapshot_id == snapshot_id), None)
        if chosen is None:
            raise KeyError(t("save_mgr.not_found"))
        snap_file = Path(chosen.file_path)
        if not snap_file.is_file():
            raise FileNotFoundError(t("save_mgr.file_missing"))

        dest = target_save or Path(chosen.source_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        safety_snap = None
        if create_safety_backup and dest.is_file():
            safety_snap = self.create_snapshot(
                dest,
                name=t("save_mgr.safety_before_restore"),
                is_auto=True,
            )

        shutil.copy2(snap_file, dest)
        return {
            "ok": True,
            "restored_to": str(dest.resolve()),
            "snapshot": chosen.to_dict(),
            "safety_snapshot": safety_snap.to_dict() if safety_snap else None,
            "sha256": _sha256_file(dest),
        }

    def state_payload(self, live_save: Optional[Path] = None) -> Dict[str, object]:
        return {
            "backup_dir": str(self.backup_root.resolve()),
            "auto_backup_on_startup": self.config.auto_backup_on_startup,
            "lock_while_game_running": self.config.lock_while_game_running,
            "game_running": is_elden_ring_running(),
            "live_save": str(live_save) if live_save else "",
            "snapshots": [s.to_dict() for s in self.list_snapshots()],
        }
