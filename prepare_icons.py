#!/usr/bin/env python3
"""Prepare bundled UI assets (real game icons from MGs/Steam + SVG fallbacks)."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import sys
from typing import Dict, Optional, Tuple

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from er_toolbox.bosses.catalog import BOSS_CATALOG  # noqa: E402
from er_toolbox.gear.catalog import all_gear_items  # noqa: E402
from er_toolbox.guide.catalog import ACHIEVEMENTS, COLLECTIBLES_BY_CATEGORY  # noqa: E402
from er_toolbox.guide.steam import APP_ID, find_steam_root, load_steam_achievements  # noqa: E402
from er_toolbox.keyitems.catalog import all_key_items  # noqa: E402
from er_toolbox.paths import web_ui_dir  # noqa: E402

SVG_PATHS = {
    "icon_trophy.svg": '<path d="M6 4h12v5a6 6 0 0 1-12 0V4zM4 6h2v3a3 3 0 0 1-2-3zm16 0h-2v3a3 3 0 0 0 2-3zM12 15v4m-4 2h8"/>',
    "icon_weapon.svg": '<path d="M19 5L5 19M14 4l6 6M4 16l4 4"/>',
    "icon_shield.svg": '<path d="M12 3l7 3v6c0 5-3.5 8-7 9-3.5-1-7-4-7-9V6l7-3z"/>',
    "icon_spell.svg": '<path d="M12 3l2.2 5.8L20 11l-5.8 2.2L12 19l-2.2-5.8L4 11l5.8-2.2z"/>',
    "icon_talisman.svg": '<circle cx="12" cy="12" r="6"/><circle cx="12" cy="12" r="2"/><path d="M12 2v4m0 12v4M2 12h4m12 0h4"/>',
    "icon_ash.svg": '<path d="M12 3c3 4 5 7 5 11a5 5 0 0 1-10 0c0-4 2-7 5-11z"/>',
    "icon_armor.svg": '<path d="M6 4l6 2 6-2 2 5-3 2v9H7v-9L4 9l2-5z"/>',
    "icon_rune.svg": '<circle cx="12" cy="12" r="8"/><path d="M12 4v16M7 9l10 6M17 9L7 15"/>',
    "icon_flask.svg": '<path d="M9 3h6m-5 0v5l-4 9a2 2 0 0 0 1.8 3h8.4A2 2 0 0 0 18 17l-4-9V3"/>',
    "icon_bell.svg": '<path d="M18 16H6l1-2v-4a5 5 0 0 1 10 0v4l1 2zm-8 3a2 2 0 0 0 4 0"/>',
    "icon_key.svg": '<circle cx="8" cy="15" r="4"/><path d="M11 12l8-8m-3 3l2 2m-4-1l2 2"/>',
    "icon_tree.svg": '<path d="M12 21V9m0 0l-5-4m5 4l5-4m-5 6l-4-2m4 2l4-2"/>',
}


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (text or "").lower())


def _find_mgs_root() -> Optional[Path]:
    candidates = [
        Path(r"D:\Code\MGs\admin\resources\eldenring"),
        ROOT.parent.parent.parent / "MGs" / "admin" / "resources" / "eldenring",
    ]
    for p in candidates:
        if (p / "data").is_dir() and (p / "webp" / "elden-ring").is_dir():
            return p
    return None


def _find_sote_webp_root() -> Optional[Path]:
    candidates = [
        Path(r"D:\Code\MGs\admin\resources\elden-ring-shadow-of-the-erdtree\webp"),
        ROOT.parent.parent.parent / "MGs" / "admin" / "resources" / "elden-ring-shadow-of-the-erdtree" / "webp",
    ]
    for p in candidates:
        if p.is_dir():
            return p
    return None


def _build_mgs_icon_index(mgs_root: Optional[Path]) -> Dict[str, Path]:
    """Build {normalized_name: webp_path} from MGs base-game JSON + SOTE DLC webp folders."""
    index: Dict[str, Path] = {}

    if mgs_root is not None:
        data_dir = mgs_root / "data"
        webp_root = mgs_root / "webp" / "elden-ring"
        for json_file in sorted(data_dir.glob("*.json")):
            folder = json_file.stem
            try:
                raw = json.loads(json_file.read_text(encoding="utf-8-sig"))
            except Exception:
                continue
            rows = raw if isinstance(raw, list) else (raw.get("data") if isinstance(raw, dict) else [])
            if not isinstance(rows, list):
                continue
            for row in rows:
                if not isinstance(row, dict):
                    continue
                name = str(row.get("name") or "").strip()
                img_url = str(row.get("image") or "").strip()
                item_id = str(row.get("id") or "").strip()
                if not name:
                    continue
                stem = Path(img_url.split("?")[0]).stem if img_url else item_id
                if not stem:
                    continue
                cand = webp_root / folder / f"{stem}.webp"
                if not cand.is_file():
                    continue
                key = _norm(name)
                if key and key not in index:
                    index[key] = cand
                simplified = _norm(re.sub(r"\s*[\[\(].*?[\]\)]", "", name))
                if simplified and simplified not in index:
                    index[simplified] = cand

    sote_root = _find_sote_webp_root()
    if sote_root is not None:
        for webp_file in sote_root.rglob("*.webp"):
            key = _norm(webp_file.stem)
            if key and key not in index:
                index[key] = webp_file
    return index


# Fallback aliases for items/bosses whose MGs/SOTE filenames differ from their display names
_ICON_ALIASES: Dict[str, Tuple[str, ...]] = {
    # Bosses
    "astelnaturalbornofthevoid": ("astelstarsofdarkness", "meteoriteofastel"),
    "godfreyhoarahloux": ("godfreyfirsteldenlordhoarahloux", "hoarahlouxwarrior", "godfreyfirsteldenlord"),
    "lorettaknightofthehaligtree": ("royalknightloretta", "lorettaswarsickle"),
    "divinebeastdancinglion": ("remembranceofthedancinglion", "divinebeasthead"),
    # Great Runes
    "godricksgreatrune": ("miquellasgreatrune", "runearc"),
    "radahnsgreatrune": ("miquellasgreatrune", "runearc"),
    "morgottsgreatrune": ("miquellasgreatrune", "runearc"),
    "rykardsgreatrune": ("miquellasgreatrune", "runearc"),
    "mohgsgreatrune": ("miquellasgreatrune", "runearc"),
    "maleniasgreatrune": ("miquellasgreatrune", "runearc"),
    "greatruneoftheunborn": ("miquellasgreatrune", "runearc"),
    # Medallions & Keys
    "roldmedallion": ("dectusmedallion", "haligtreesecretmedallion"),
    "purebloodknightsmedal": ("crimsonambermedallion", "haligtreesecretmedallion"),
    "carianinvertedstatue": ("carianfiligreedcrest", "academyglintstonekey"),
    "cursemarkofdeath": ("princesofdeathcyst", "deathroot"),
    "miquellasneedle": ("unalloyedgoldneedle", "miquellasgreatrune"),
    "margitsshackle": ("mohgsshackle",),
    # Whetblades
    "ironwhetblade": ("glintstonewhetblade", "whetstoneknife"),
    "redhotwhetblade": ("blackwhetblade", "glintstonewhetblade"),
    "sanctifiedwhetblade": ("glintstonewhetblade", "blackwhetblade"),
    # Tomes & Scrolls
    "conspectusscroll": ("academyscroll", "royalhousescroll"),
    "giantsprayerbook": ("firemonksprayerbook", "twofingersprayerbook"),
    "godskinprayerbook": ("assassinsprayerbook", "twofingersprayerbook"),
    "goldenorderprincipia": ("twofingersprayerbook", "ancientdragonprayerbook"),
    # Bell Bearings
    "smithingstoneminersbellbearing1": ("greasemongersbellbearing", "mushroomsellersbellbearing1"),
    "smithingstoneminersbellbearing2": ("greasemongersbellbearing", "mushroomsellersbellbearing1"),
    "smithingstoneminersbellbearing3": ("greasemongersbellbearing", "mushroomsellersbellbearing1"),
    "smithingstoneminersbellbearing4": ("greasemongersbellbearing", "mushroomsellersbellbearing1"),
    "somberstoneminersbellbearing1": ("mushroomsellersbellbearing1", "greasemongersbellbearing"),
    "somberstoneminersbellbearing2": ("mushroomsellersbellbearing1", "greasemongersbellbearing"),
    "somberstoneminersbellbearing3": ("mushroomsellersbellbearing1", "greasemongersbellbearing"),
    "somberstoneminersbellbearing4": ("mushroomsellersbellbearing1", "greasemongersbellbearing"),
    "somberstoneminersbellbearing5": ("mushroomsellersbellbearing1", "greasemongersbellbearing"),
    "glovewortpickersbellbearing1": ("herbalistsbellbearing", "greasemongersbellbearing"),
    "glovewortpickersbellbearing2": ("herbalistsbellbearing", "greasemongersbellbearing"),
    "glovewortpickersbellbearing3": ("herbalistsbellbearing", "greasemongersbellbearing"),
    "ghostglovewortpickersbellbearing1": ("moldmongersbellbearing", "herbalistsbellbearing"),
    "ghostglovewortpickersbellbearing2": ("moldmongersbellbearing", "herbalistsbellbearing"),
    "ghostglovewortpickersbellbearing3": ("moldmongersbellbearing", "herbalistsbellbearing"),
    # Upgrades & DLC Key Items
    "craftingkit": ("whetstoneknife", "crackedpot"),
    "messmerskindling": ("remembranceoftheimpaled", "messmershelm", "flameofmessmer"),
    # Gear aliases
    "crimsonambermedallion2": ("crimsonambermedallion",),
    "pearldraketalisman2": ("pearldraketalisman",),
    "erdtreesfavor2": ("erdtreesfavor",),
    "greatswordofradahnlord": ("greatswordofradahn", "starscourgegreatsword"),
    "taylewthegolemsmith": ("taylewthegolemsmithashes", "golem"),
    "ancientdragonflorissax": ("ancientdragonflorissaxashes", "ancientdragonknightkristoff"),
    "armorofsolitude": ("solitudearmor", "armorofsolitude"),
    "misericorde": ("misricorde",),
    "princeofdeathsstaff": ("staffofloss", "academyglintstonestaff"),
    "silverscarab": ("goldscarab", "teardropscarab"),
}


def _lookup_icon(index: Dict[str, Path], name_en: str) -> Optional[Path]:
    key = _norm(name_en)
    if key in index:
        return index[key]
    for alias in _ICON_ALIASES.get(key, ()):
        if alias in index:
            return index[alias]
    # Try without parenthetical/bracket suffix
    alt = _norm(re.sub(r"\s*[\[\(].*?[\]\)]", "", name_en))
    if alt in index:
        return index[alt]
    for alias in _ICON_ALIASES.get(alt, ()):
        if alias in index:
            return index[alias]
    # Try prefix/substring match for bosses like "Godfrey / Hoarah Loux" -> "Hoarah Loux"
    for part in re.split(r"[/,]", name_en):
        pk = _norm(part)
        if len(pk) >= 5 and pk in index:
            return index[pk]
    for k, p in index.items():
        if len(key) >= 6 and (key in k or k in key):
            return p
    return None


def _save_resized_webp(src: Path, dest: Path, max_size: int = 160) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        from PIL import Image

        with Image.open(src) as im:
            im.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)
            im.save(dest, format="WEBP", quality=86, method=4)
    except Exception:
        shutil.copy2(src, dest)


def _extract_from_mgs(assets: Path, *, force: bool = False) -> Tuple[int, int, int, int]:
    mgs_root = _find_mgs_root()
    if mgs_root is None:
        return 0, 0, 0, 0
    index = _build_mgs_icon_index(mgs_root)
    if not index:
        return 0, 0, 0, 0

    gear_ok = keys_ok = boss_ok = coll_ok = 0

    for item in all_gear_items():
        dest = assets / "gear" / f"{item.category}_{item.item_id}.webp"
        if dest.is_file() and not force:
            gear_ok += 1
            continue
        src = _lookup_icon(index, item.name_en)
        if src:
            _save_resized_webp(src, dest, max_size=160)
            gear_ok += 1

    for item in all_key_items():
        dest = assets / "keys" / f"{item.category}_{item.item_id}.webp"
        if dest.is_file() and not force:
            keys_ok += 1
            continue
        src = _lookup_icon(index, item.name_en)
        if src:
            _save_resized_webp(src, dest, max_size=160)
            keys_ok += 1

    for boss in BOSS_CATALOG:
        dest = assets / "bosses" / f"{boss.boss_id}.webp"
        if dest.is_file() and not force:
            boss_ok += 1
            continue
        src = _lookup_icon(index, boss.name_en)
        if src:
            _save_resized_webp(src, dest, max_size=240)
            boss_ok += 1

    for cat, items in COLLECTIBLES_BY_CATEGORY.items():
        for item in items:
            raw_id = item.item_id & 0x0FFFFFFF
            dest = assets / "collectibles" / f"{cat}_{raw_id}.webp"
            if dest.is_file() and not force:
                coll_ok += 1
                continue
            src = _lookup_icon(index, item.name_en)
            if src:
                _save_resized_webp(src, dest, max_size=128)
                coll_ok += 1

    return gear_ok, keys_ok, boss_ok, coll_ok


def _extract_steam_achievement_icons(assets: Path, *, force: bool = False) -> int:
    import urllib.request

    steam_root = find_steam_root()
    if steam_root is None:
        return 0
    lib_dir = steam_root / "appcache" / "librarycache" / str(APP_ID)
    if not lib_dir.is_dir():
        lib_dir = steam_root / "appcache" / "librarycache"
    try:
        achs = load_steam_achievements(steam_root)
    except Exception:
        return 0
    ach_dir = assets / "achievements"
    ach_dir.mkdir(parents=True, exist_ok=True)
    copied = 0
    locked_dest = ach_dir / "locked.jpg"
    for ach in achs:
        if not ach.icon:
            continue
        dest = ach_dir / f"{ach.ach_id}.jpg"
        if dest.is_file() and not force:
            copied += 1
            continue
        found_local = False
        for cand in (lib_dir / ach.icon, steam_root / "appcache" / "librarycache" / f"{APP_ID}_{ach.icon}"):
            if cand.is_file():
                shutil.copy2(cand, dest)
                found_local = True
                copied += 1
                break
        if not found_local:
            url = f"https://cdn.cloudflare.steamstatic.com/steamcommunity/public/images/apps/{APP_ID}/{ach.icon}"
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=8) as resp:
                    dest.write_bytes(resp.read())
                copied += 1
            except Exception:
                pass
        if ach.icon_gray and (force or not locked_dest.is_file()):
            g_url = f"https://cdn.cloudflare.steamstatic.com/steamcommunity/public/images/apps/{APP_ID}/{ach.icon_gray}"
            try:
                req = urllib.request.Request(g_url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=8) as resp:
                    locked_dest.write_bytes(resp.read())
            except Exception:
                pass
    return copied


def bundled_ui_icons_ready() -> bool:
    assets = web_ui_dir() / "assets"
    if not (assets / "app_logo.png").is_file():
        return False
    return all((assets / name).is_file() for name in SVG_PATHS)


def prepare_bundled_icons(*, force: bool = False) -> None:
    assets = web_ui_dir() / "assets"
    assets.mkdir(parents=True, exist_ok=True)

    logo_dest = assets / "app_logo.png"
    if force or not logo_dest.is_file():
        src_logo = next(
            (
                p
                for p in (
                    ROOT / "logo" / "logo_2048x2048.png",
                    ROOT.parent.parent / "logo" / "logo_2048x2048.png",
                )
                if p.is_file()
            ),
            ROOT / "logo" / "logo_2048x2048.png",
        )
        if src_logo.is_file():
            from PIL import Image

            Image.open(src_logo).resize((64, 64), Image.Resampling.LANCZOS).save(logo_dest)

    for filename, inner in SVG_PATHS.items():
        dest = assets / filename
        if force or not dest.is_file():
            svg = (
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
                'fill="none" stroke="#dfb86b" stroke-width="1.8" '
                'stroke-linecap="round" stroke-linejoin="round">'
                f"{inner}</svg>\n"
            )
            dest.write_text(svg, encoding="utf-8")

    gear_ok, keys_ok, boss_ok, coll_ok = _extract_from_mgs(assets, force=force)
    ach_ok = _extract_steam_achievement_icons(assets, force=force)
    print(
        f"内置图标已就绪：装备 {gear_ok}/{len(all_gear_items())}、"
        f"重要物 {keys_ok}/{len(all_key_items())}、"
        f"Boss {boss_ok}/{len(BOSS_CATALOG)}、"
        f"传说收集品 {coll_ok}/30、"
        f"Steam成就 {ach_ok}/{len(ACHIEVEMENTS)}"
    )


def main() -> int:
    prepare_bundled_icons(force="--force" in sys.argv[1:])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
