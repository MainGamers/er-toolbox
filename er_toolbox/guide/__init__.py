"""Read-only Elden Ring achievement guide, save parser, and Steam tracker."""

from .catalog import ACHIEVEMENTS, COLLECTIBLES_BY_CATEGORY, AchievementDef, Collectible, all_trackable_ids
from .save import CharacterSlot, SaveError, SaveFile, find_save_files, load_save
from .steam import APP_ID, SteamAchievement, SteamError, find_steam_root, load_steam_achievements
from .tracker import AchievementStatus, CollectibleStatus, GuideReport, build_report, format_report_text

__all__ = [
    "ACHIEVEMENTS",
    "APP_ID",
    "AchievementDef",
    "AchievementStatus",
    "COLLECTIBLES_BY_CATEGORY",
    "CharacterSlot",
    "Collectible",
    "CollectibleStatus",
    "GuideReport",
    "SaveError",
    "SaveFile",
    "SteamAchievement",
    "SteamError",
    "all_trackable_ids",
    "build_report",
    "find_save_files",
    "find_steam_root",
    "format_report_text",
    "load_save",
    "load_steam_achievements",
]
