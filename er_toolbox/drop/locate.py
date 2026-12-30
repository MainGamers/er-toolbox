"""Locate a local Elden Ring installation without hard-coding paths."""

from __future__ import annotations

import os
from pathlib import Path
import re
import string
import subprocess
import sys
from typing import List, Optional, Tuple


ER_STEAM_APP_ID = "1245620"
ER_EXE_NAME = "eldenring.exe"
ER_PROTECTED_EXE_NAME = "start_protected_game.exe"
ER_REGULATION_NAME = "regulation.bin"
ER_OODLE_DLL_NAME = "oo2core_6_win64.dll"


def _get_steam_library_roots() -> List[Path]:
    roots: List[Path] = []
    if sys.platform == "win32":
        try:
            import winreg

            for hive, subkey, val in (
                (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath"),
            ):
                try:
                    with winreg.OpenKey(hive, subkey) as k:
                        steam_dir, _ = winreg.QueryValueEx(k, val)
                        if steam_dir:
                            p = Path(steam_dir)
                            if p.is_dir() and p not in roots:
                                roots.append(p)
                except OSError:
                    continue
        except Exception:
            pass

    extra_roots: List[Path] = []
    for steam_root in list(roots):
        vdf = steam_root / "steamapps" / "libraryfolders.vdf"
        if not vdf.is_file():
            continue
        try:
            text = vdf.read_text(encoding="utf-8", errors="ignore")
            for match in re.finditer(r'"path"\s+"([^"]+)"', text):
                lib_path = Path(match.group(1).replace("\\\\", "\\"))
                if lib_path.is_dir() and lib_path not in roots and lib_path not in extra_roots:
                    extra_roots.append(lib_path)
        except OSError:
            continue
    return roots + extra_roots


def find_er_regulation_candidates() -> List[Path]:
    """Search Steam libraryfolders.vdf and common Windows paths for Elden Ring regulation.bin."""
    candidates: List[Path] = []
    seen: set[str] = set()

    def _add(p: Path) -> None:
        if p.is_file():
            key = str(p.resolve()).lower()
            if key not in seen:
                seen.add(key)
                candidates.append(p)

    er_sub = Path("steamapps") / "common" / "ELDEN RING" / "Game" / ER_REGULATION_NAME
    for lib_root in _get_steam_library_roots():
        _add(lib_root / er_sub)

    rel_paths = [
        Path("Program Files (x86)") / "Steam" / er_sub,
        Path("Program Files") / "Steam" / er_sub,
        Path("Steam") / er_sub,
        Path("SteamLibrary") / er_sub,
        Path("Games") / "Steam" / er_sub,
        Path("Games") / "SteamLibrary" / er_sub,
        Path("ELDEN RING") / "Game" / ER_REGULATION_NAME,
    ]
    for drive in string.ascii_uppercase:
        root = Path(f"{drive}:\\")
        if not root.exists():
            continue
        for rel in rel_paths:
            _add(root / rel)
    return candidates


def find_oodle_dll(regulation_path: Optional[Path] = None) -> Optional[Path]:
    if regulation_path is not None:
        p = regulation_path.parent / ER_OODLE_DLL_NAME
        if p.is_file():
            return p
    for cand in find_er_regulation_candidates():
        p = cand.parent / ER_OODLE_DLL_NAME
        if p.is_file():
            return p
    return None


def resolve_er_game_exe(regulation_path: str | Path | None = None) -> Optional[Path]:
    if regulation_path:
        p = Path(regulation_path)
        folder = p if p.is_dir() else p.parent
        for name in (ER_PROTECTED_EXE_NAME, ER_EXE_NAME):
            exe = folder / name
            if exe.is_file():
                return exe
    for cand in find_er_regulation_candidates():
        for name in (ER_PROTECTED_EXE_NAME, ER_EXE_NAME):
            exe = cand.parent / name
            if exe.is_file():
                return exe
    return None


def launch_er_offline(regulation_path: str | Path | None = None) -> Tuple[bool, str]:
    """Start ``eldenring.exe`` directly (offline, without the EAC bootstrapper).

    Steam's normal launch goes through ``start_protected_game.exe`` (EasyAntiCheat),
    whose file-integrity check terminates the game before the logo as soon as
    ``regulation.bin`` differs from the official file. Mod loaders such as Mod Engine 2
    therefore start ``eldenring.exe`` directly; the game then runs offline only.
    ``steam_appid.txt`` / ``SteamAppId`` keep the Steam API from relaunching through Steam.
    """
    exe = resolve_er_game_exe(regulation_path)
    if exe is None:
        return False, ""
    game_exe = exe.parent / ER_EXE_NAME
    if not game_exe.is_file():
        return False, ""
    appid_file = game_exe.parent / "steam_appid.txt"
    try:
        if not appid_file.is_file() or appid_file.read_text(encoding="ascii", errors="ignore").strip() != ER_STEAM_APP_ID:
            appid_file.write_text(ER_STEAM_APP_ID, encoding="ascii")
    except OSError:
        pass  # SteamAppId env var below is usually sufficient
    env = os.environ.copy()
    env["SteamAppId"] = ER_STEAM_APP_ID
    env["SteamGameId"] = ER_STEAM_APP_ID
    try:
        flags = 0
        if os.name == "nt":
            flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        subprocess.Popen([str(game_exe)], cwd=str(game_exe.parent), env=env, creationflags=flags, close_fds=True)
        return True, str(game_exe)
    except OSError as exc:
        return False, str(exc)


def launch_local_er(regulation_path: str | Path | None = None, *, offline: bool = False) -> Tuple[bool, str]:
    """Launch Elden Ring via Steam (vanilla, with EAC) or directly offline when files are modded."""
    if offline:
        return launch_er_offline(regulation_path)
    exe = resolve_er_game_exe(regulation_path)
    if exe is None:
        return False, ""
    try:
        if os.name == "nt":
            os.startfile(f"steam://rungameid/{ER_STEAM_APP_ID}")  # type: ignore[attr-defined]
            return True, str(exe)
        subprocess.Popen([str(exe)], cwd=str(exe.parent))
        return True, str(exe)
    except OSError as exc:
        return False, str(exc)
