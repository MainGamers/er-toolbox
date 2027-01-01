"""Runtime paths for source runs and frozen desktop builds."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import sys
from typing import List, Optional, Set, Tuple


APP_NAMESPACE = "GameMods"
APP_FOLDER_NAME = "ERAchievementGuide"
DATA_DIR_ENV_VAR = "ER_TOOLBOX_DATA_DIR"
SAVE_BACKUP_FOLDER_NAME = "ERAchievementGuide"

_FOLDERID_DOCUMENTS = "FDD39AD0-238F-46AF-ADB4-6C85480369C7"
_FOLDERID_LOCAL_APPDATA = "F1B32785-6FBA-4FCF-9D55-7B8E7F157091"

_MIGRATED_PAIRS: Set[Tuple[str, str]] = set()


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def exe_dir() -> Path:
    """Directory containing the executable (frozen) or project root (source)."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def user_local_data_dir() -> Path:
    """Return the per-user local application data base directory."""
    if os.name == "nt":
        env_local = (os.environ.get("LOCALAPPDATA") or "").strip()
        if env_local:
            return Path(env_local)
        known = _windows_known_folder(_FOLDERID_LOCAL_APPDATA)
        if known is not None:
            return known
        return Path.home() / "AppData" / "Local"
    xdg_data = (os.environ.get("XDG_DATA_HOME") or "").strip()
    if xdg_data:
        return Path(xdg_data).expanduser()
    return Path.home() / ".local" / "share"


def _portable_data_dir() -> Optional[Path]:
    """Optional opt-in portable mode when a `.portable` marker sits beside the exe."""
    if not is_frozen():
        return None
    base = exe_dir()
    exe_stem = Path(sys.executable).stem
    markers = (base / ".portable", base / f"{exe_stem}.portable")
    if any(marker.exists() for marker in markers):
        return base / f"{APP_FOLDER_NAME}_Data"
    return None


def app_root() -> Path:
    """Writable runtime directory for output, backup, preferences, and caches.

    - Environment override (`ER_TOOLBOX_DATA_DIR`) takes top priority.
    - Frozen onefile exe defaults to `%LOCALAPPDATA%\\GameMods\\ERAchievementGuide`
      so running the exe from arbitrary or shared folders never litters or
      conflicts with other executables.
    - Opt-in portable mode (`.portable` file beside the exe) stores data in a
      dedicated `<AppFolderName>_Data` subfolder beside the exe.
    - Source runs stay inside the repository project directory.
    """
    env_override = (os.environ.get(DATA_DIR_ENV_VAR) or "").strip()
    if env_override:
        return Path(env_override).expanduser().resolve()
    if is_frozen():
        portable = _portable_data_dir()
        if portable is not None:
            return portable
        return user_local_data_dir() / APP_NAMESPACE / APP_FOLDER_NAME
    return Path(__file__).resolve().parent.parent


def resource_root() -> Path:
    """Read-only bundled resources such as templates, locales, data, and web UI."""
    if is_frozen() and hasattr(sys, "_MEIPASS"):
        return Path(getattr(sys, "_MEIPASS"))
    return Path(__file__).resolve().parent.parent


def app_icon_path() -> Optional[Path]:
    """Shared workspace logo used by packaged exe and window icons."""
    candidates = [resource_root() / "app.ico"]
    here = Path(__file__).resolve()
    for parent in here.parents:
        candidates.append(parent / "logo" / "app.ico")
    for path in candidates:
        if path.is_file():
            return path
    return None


def output_dir() -> Path:
    return app_root() / "output"


def backup_dir() -> Path:
    return app_root() / "backup"


def webview_data_dir() -> Path:
    """Isolated WebView2 user-data directory for this toolbox."""
    return app_root() / "webview"


def user_documents_dir() -> Path:
    """Return the current user's Documents folder, including redirected locations."""
    if os.name == "nt":
        known = _windows_documents_dir()
        if known is not None:
            return known
    xdg = _xdg_documents_dir()
    if xdg is not None:
        return xdg
    return Path.home() / "Documents"


def save_backup_dir() -> Path:
    """Default local save-backup folder under the user's Documents directory."""
    return user_documents_dir() / SAVE_BACKUP_FOLDER_NAME


def _same_path(left: Path, right: Path) -> bool:
    try:
        return left.resolve() == right.resolve()
    except OSError:
        return str(left) == str(right)


def legacy_save_backup_dirs() -> List[Path]:
    base = exe_dir() if is_frozen() else app_root()
    candidates: List[Path] = [base / "save_backups"]
    if is_frozen():
        parent = base.parent / "save_backups"
        if parent not in candidates:
            candidates.append(parent)
    else:
        dist_legacy = base / "dist" / "save_backups"
        if dist_legacy not in candidates:
            candidates.append(dist_legacy)
    return candidates


def legacy_backup_dirs() -> List[Path]:
    candidates: List[Path] = []
    if is_frozen():
        current = backup_dir()
        for folder in (exe_dir() / "backup", exe_dir().parent / "backup"):
            if folder.is_dir() and not _same_path(folder, current):
                if all(not _same_path(folder, seen) for seen in candidates):
                    candidates.append(folder)
    return candidates


def _is_er_backup_manifest(manifest_file: Path, legacy_backup_root: Path) -> bool:
    try:
        raw = json.loads(manifest_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    if not isinstance(raw, dict):
        return False
    text = json.dumps(raw, ensure_ascii=False).lower()
    if "data0.bdt" in text or "game_bdt_path" in raw:
        return False
    if "regulation.bin" in text or "game_reg_path" in raw:
        return True
    return (legacy_backup_root / "regulation.bin.original").is_file()


def _migrate_legacy_exe_data_from(legacy_root: Path, target_root: Path) -> List[str]:
    """Non-destructively copy legacy exe-adjacent ER files into `target_root`."""
    if _same_path(legacy_root, target_root) or not legacy_root.is_dir():
        return []

    copied: List[str] = []

    legacy_backup = legacy_root / "backup"
    target_backup = target_root / "backup"
    legacy_reg = legacy_backup / "regulation.bin.original"
    target_reg = target_backup / "regulation.bin.original"
    if legacy_reg.is_file() and not target_reg.exists():
        try:
            target_backup.mkdir(parents=True, exist_ok=True)
            shutil.copy2(legacy_reg, target_reg)
            copied.append("backup/regulation.bin.original")
        except OSError:
            pass

    legacy_manifest = legacy_backup / "backup_manifest.json"
    target_manifest = target_backup / "backup_manifest.json"
    if (
        legacy_manifest.is_file()
        and not target_manifest.exists()
        and _is_er_backup_manifest(legacy_manifest, legacy_backup)
    ):
        try:
            target_backup.mkdir(parents=True, exist_ok=True)
            # 迁移后优先使用新目录的备份，旧版目录随时可能被移动。
            record = json.loads(legacy_manifest.read_text(encoding="utf-8"))
            local_backup = target_backup / "regulation.bin.original"
            if local_backup.is_file():
                record["local_backup_path"] = str(local_backup.resolve())
            with target_manifest.open("x", encoding="utf-8") as stream:
                json.dump(record, stream, ensure_ascii=False, indent=2)
            copied.append("backup/backup_manifest.json")
        except (OSError, ValueError, TypeError):
            pass

    legacy_prefs = legacy_root / "output" / "ui_prefs.json"
    target_prefs = target_root / "output" / "ui_prefs.json"
    if legacy_prefs.is_file() and not target_prefs.exists():
        try:
            raw = json.loads(legacy_prefs.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                target_prefs.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(legacy_prefs, target_prefs)
                copied.append("output/ui_prefs.json")
        except (OSError, json.JSONDecodeError):
            pass

    return copied


def migrate_legacy_exe_data(*, force: bool = False) -> List[str]:
    """Migrate legacy exe-adjacent backups/prefs into the isolated app data dir."""
    if not is_frozen():
        return []
    legacy_root = exe_dir()
    target_root = app_root()
    key = (str(legacy_root), str(target_root))
    if not force and key in _MIGRATED_PAIRS:
        return []
    _MIGRATED_PAIRS.add(key)
    return _migrate_legacy_exe_data_from(legacy_root, target_root)


def manifest_path() -> Path:
    return backup_dir() / "backup_manifest.json"


def modengine_template_path() -> Path:
    return resource_root() / "mod_template" / "config_eldenring.toml"


def data_dir() -> Path:
    return resource_root() / "er_toolbox" / "data"


def web_ui_dir() -> Path:
    """Bundled HTML/CSS/JS/assets directory for the WebView2 desktop UI."""
    return resource_root() / "er_toolbox" / "ui" / "web"


def _windows_documents_dir() -> Optional[Path]:
    known = _windows_known_folder(_FOLDERID_DOCUMENTS)
    if known is not None:
        return known
    return _windows_registry_documents()


def _windows_known_folder(folder_guid: str) -> Optional[Path]:
    try:
        import ctypes
        from ctypes import wintypes
        import uuid

        class GUID(ctypes.Structure):
            _fields_ = [
                ("Data1", wintypes.DWORD),
                ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD),
                ("Data4", wintypes.BYTE * 8),
            ]

        folder_uuid = uuid.UUID(folder_guid)
        folder_id = GUID(
            folder_uuid.time_low,
            folder_uuid.time_mid,
            folder_uuid.time_hi_version,
            (wintypes.BYTE * 8).from_buffer_copy(folder_uuid.bytes[8:]),
        )
        path_ptr = ctypes.c_wchar_p()
        get_folder = ctypes.windll.shell32.SHGetKnownFolderPath
        get_folder.argtypes = [
            ctypes.POINTER(GUID),
            wintypes.DWORD,
            wintypes.HANDLE,
            ctypes.POINTER(ctypes.c_wchar_p),
        ]
        get_folder.restype = ctypes.HRESULT
        hr = get_folder(ctypes.byref(folder_id), 0, None, ctypes.byref(path_ptr))
        if hr != 0 or not path_ptr.value:
            return None
        try:
            return Path(path_ptr.value)
        finally:
            ctypes.windll.ole32.CoTaskMemFree(path_ptr)
    except Exception:
        return None


def _windows_registry_documents() -> Optional[Path]:
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders",
        ) as key:
            raw, _ = winreg.QueryValueEx(key, "Personal")
        expanded = os.path.expandvars(str(raw or "")).strip()
        if expanded:
            return Path(expanded)
    except OSError:
        return None
    return None


def _xdg_documents_dir() -> Optional[Path]:
    config = Path.home() / ".config" / "user-dirs.dirs"
    if not config.is_file():
        return None
    try:
        for line in config.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped.startswith("XDG_DOCUMENTS_DIR="):
                continue
            raw = stripped.split("=", 1)[1].strip().strip('"')
            expanded = raw.replace("$HOME", str(Path.home()))
            if expanded:
                return Path(expanded)
    except OSError:
        return None
    return None
