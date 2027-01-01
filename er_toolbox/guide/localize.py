"""Localization helpers for achievements, collectibles, and rare drop targets."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..i18n import current_locale, t

if TYPE_CHECKING:
    from .catalog import AchievementDef, Collectible
    from .tracker import AchievementStatus, GuideReport


def pick_lang(zh: str, en: str, ja: str) -> str:
    loc = current_locale()
    if loc == "zh-CN":
        return zh or en
    if loc == "ja":
        return ja or en
    return en or zh


def achievement_name(defn: "AchievementDef") -> str:
    return pick_lang(defn.name_zh, defn.name_en, defn.name_ja)


def achievement_desc(defn: "AchievementDef") -> str:
    return pick_lang(defn.desc_zh, defn.desc_en, defn.desc_ja)


def achievement_guide(defn: "AchievementDef") -> str:
    return pick_lang(defn.guide_zh, defn.guide_en, defn.guide_ja)


def status_name(status: "AchievementStatus") -> str:
    loc = current_locale()
    if status.steam:
        if loc == "zh-CN" and status.steam.name_zh:
            return status.steam.name_zh
        if loc == "ja" and status.steam.name_ja:
            return status.steam.name_ja
        if loc == "en" and status.steam.name_en:
            return status.steam.name_en
    return achievement_name(status.definition)


def status_desc(status: "AchievementStatus") -> str:
    loc = current_locale()
    if status.steam:
        if loc == "zh-CN" and status.steam.desc_zh:
            return status.steam.desc_zh
        if loc == "ja" and status.steam.desc_ja:
            return status.steam.desc_ja
        if loc == "en" and status.steam.desc_en:
            return status.steam.desc_en
    return achievement_desc(status.definition)


def status_guide(status: "AchievementStatus") -> str:
    return achievement_guide(status.definition)


def status_hint(status: "AchievementStatus") -> str:
    if status.definition.collect_category:
        if status.unlocked:
            return t("hint.collect_unlocked")
        if not status.total_count:
            return t("gear.unknown")
        if not status.missing:
            return t("hint.collect_complete_unsynced")
        return t("hint.collect_missing", n=len(status.missing))
    return status_guide(status)


def collectible_name(item: "Collectible") -> str:
    return pick_lang(item.name_zh, item.name_en, item.name_ja)


def collectible_how(item: "Collectible") -> str:
    return pick_lang(item.how_zh, item.how_en, item.how_ja)


def ng_short(ng_cycle: int) -> str:
    if ng_cycle <= 0:
        return t("ng.short_1")
    return t("ng.short_n", n=ng_cycle + 1)


def report_ng_label(report: "GuideReport") -> str:
    if not report.character:
        return ""
    cycle = report.character.ng_cycle
    if report.character.cleared_current_cycle:
        return t("ng.cleared", n=cycle + 1)
    return t("ng.journey", n=cycle + 1)
