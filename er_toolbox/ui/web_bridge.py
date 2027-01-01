"""Backend controller and JS-bridge API for the WebView2 Elden Ring Achievement Toolbox."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
from typing import Callable, Dict, List, Optional, Sequence

from ..storage import StorageSettings
from .. import __version__
from ..bosses.tracker import BossReport, build_boss_report
from ..drop.locate import find_er_regulation_candidates, launch_local_er, resolve_er_game_exe
from ..drop.service import (
    DropModError,
    apply_drop_mod as apply_game_drop_mod,
    classify_regulation,
    detect_modified_drop_profile,
    generate_mod,
    get_backup_status,
    inspect_regulation,
    resolve_input_path,
    restore_original_regulation,
)
from ..gear.tags import gear_display_labels
from ..gear.tracker import GearReport, build_gear_report
from ..guide.localize import (
    collectible_how,
    collectible_name,
    ng_short,
    report_ng_label,
    status_desc,
    status_guide,
    status_hint,
    status_name,
)
from ..guide.steam_icons import load_achievement_icon_sources
from ..guide.catalog import all_trackable_ids
from ..guide.save import select_save
from ..guide.tracker import AchievementStatus, GuideReport, build_report
from ..i18n import current_preference, ensure_initialized, i18n_payload, set_preference, t
from ..keyitems.tracker import KeyItemReport, build_key_report
from ..paths import output_dir, web_ui_dir
from ..save_backup import SaveBackupManager, is_elden_ring_running
from .win32_overlay import (
    apply_er_borderless,
    configure_er_borderless_graphics_xml,
    describe_er_overlay_setup,
    restore_er_windowed,
)

WEB_ALPHAS = (1.0, 0.94, 0.86)


def _open_in_explorer(path: Path, *, select_file: bool = False) -> None:
    if os.name != "nt":
        return
    if select_file and path.is_file():
        subprocess.Popen(["explorer", "/select,", str(path)])
    else:
        target = path if path.is_dir() else path.parent
        target.mkdir(parents=True, exist_ok=True)
        os.startfile(str(target))  # type: ignore[attr-defined]


class ToolboxController(StorageSettings):
    """Stateful backend service exposed to WebView2 JS via pywebview.api."""

    def __init__(
        self,
        *,
        initial_tab: str = "overview",
        prefilled_regulation: Optional[Path] = None,
        backup_root: Optional[Path] = None,
        on_report_updated: Optional[Callable[[Optional[GuideReport], Optional[AchievementStatus]], None]] = None,
        on_prefs_changed: Optional[Callable[[], None]] = None,
        on_switch_mini: Optional[Callable[[], None]] = None,
        on_toggle_passthrough: Optional[Callable[[], None]] = None,
        on_reset_mini_pos: Optional[Callable[[], None]] = None,
        on_window_action: Optional[Callable[[str], None]] = None,
        on_browse_regulation: Optional[Callable[[], Optional[str]]] = None,
        on_browse_save: Optional[Callable[[], Optional[str]]] = None,
        on_browse_backup_dir: Optional[Callable[[], Optional[str]]] = None,
    ) -> None:
        ensure_initialized()
        self.initial_tab = initial_tab
        self.report: Optional[GuideReport] = None
        self.gear_report: Optional[GearReport] = None
        self.key_report: Optional[KeyItemReport] = None
        self.boss_report: Optional[BossReport] = None
        self.slot_index: Optional[int] = None
        self.explicit_pinned_id: Optional[str] = None
        self.regulation_path: str = ""
        self.custom_save_path: Optional[Path] = None

        self.save_backups = SaveBackupManager(state_root=backup_root)

        self.topmost: bool = False
        self.alpha_index: int = 0
        self.dock_side: str = "right"
        self.mini_click_through: bool = True

        self._on_report_updated = on_report_updated
        self._on_prefs_changed = on_prefs_changed
        self._on_switch_mini = on_switch_mini
        self._on_toggle_passthrough = on_toggle_passthrough
        self._on_reset_mini_pos = on_reset_mini_pos
        self._on_window_action = on_window_action
        self._on_browse_regulation = on_browse_regulation
        self._on_browse_save = on_browse_save
        self._on_browse_backup_dir = on_browse_backup_dir

        if prefilled_regulation and prefilled_regulation.is_file():
            self.regulation_path = str(prefilled_regulation)
        else:
            candidates = find_er_regulation_candidates()
            if candidates:
                self.regulation_path = str(candidates[0])

        self.refresh(user_initiated=False)
        self._maybe_run_startup_backup()

    def _maybe_run_startup_backup(self) -> None:
        if not self.save_backups.config.auto_backup_on_startup:
            return
        if self.report and self.report.characters and self.report.save_path and self.report.save_path.is_file():
            try:
                char = self.report.character
                self.save_backups.create_snapshot(
                    self.report.save_path,
                    character_name=char.name if char else "",
                    character_level=char.level if char else 0,
                    ng_label=report_ng_label(self.report),
                    unlocked_count=self.report.unlocked_count,
                    total_count=self.report.total_count,
                    is_auto=True,
                )
            except Exception:
                pass

    def pinned_achievement(self) -> Optional[AchievementStatus]:
        if not self.report:
            return None
        if self.explicit_pinned_id:
            chosen = next((a for a in self.report.achievements if a.definition.ach_id == self.explicit_pinned_id), None)
            if chosen is not None:
                return chosen
        # Prefer first locked collection achievement, then any locked achievement
        for ach in self.report.achievements:
            if not ach.unlocked and ach.definition.collect_category:
                return ach
        for ach in self.report.achievements:
            if not ach.unlocked and ach.definition.group != "platinum":
                return ach
        return self.report.achievements[0] if self.report.achievements else None

    def cycle_pinned(self) -> Optional[AchievementStatus]:
        if not self.report:
            return None
        locked = [a for a in self.report.achievements if not a.unlocked and a.definition.group != "platinum"]
        pool = locked or self.report.achievements
        if not pool:
            return None
        cur = self.pinned_achievement()
        if cur is None:
            self.explicit_pinned_id = pool[0].definition.ach_id
        else:
            ids = [a.definition.ach_id for a in pool]
            idx = (ids.index(cur.definition.ach_id) + 1) % len(ids) if cur.definition.ach_id in ids else 0
            self.explicit_pinned_id = ids[idx]
        pinned = self.pinned_achievement()
        if self._on_report_updated:
            self._on_report_updated(self.report, pinned)
        return pinned

    def refresh(self, *, user_initiated: bool = True) -> Dict[str, object]:
        del user_initiated
        selection = select_save(self.custom_save_path, self.slot_index, all_trackable_ids())
        self.report = build_report(selection=selection)
        if self.report.character is not None:
            self.slot_index = self.report.character.index
        self.gear_report = build_gear_report(selection=selection)
        self.key_report = build_key_report(selection=selection)
        self.boss_report = build_boss_report(selection=selection)
        if self._on_report_updated:
            self._on_report_updated(self.report, self.pinned_achievement())
        return self.get_state()

    def _serialize_achievements(self) -> List[Dict[str, object]]:
        if not self.report:
            return []
        icons = load_achievement_icon_sources()
        pinned = self.pinned_achievement()
        pinned_id = pinned.definition.ach_id if pinned else ""
        rows: List[Dict[str, object]] = []
        for st in self.report.achievements:
            aid = st.definition.ach_id
            ic = icons.get(aid, {"unlocked": "assets/icon_trophy.svg", "locked": "assets/icon_trophy.svg"})
            rows.append(
                {
                    "ach_id": aid,
                    "group": st.definition.group,
                    "name": status_name(st),
                    "desc": status_desc(st),
                    "guide": status_guide(st),
                    "hint": status_hint(st),
                    "unlocked": st.unlocked,
                    "pinned": aid == pinned_id,
                    "collect_category": st.definition.collect_category or "",
                    "owned_count": st.owned_count,
                    "total_count": st.total_count,
                    "icon": ic["unlocked"] if st.unlocked else ic["locked"],
                    "missing": [
                        {
                            "item_id": r.item.item_id,
                            "name": collectible_name(r.item),
                            "how": collectible_how(r.item),
                            "missable": r.item.missable,
                            "icon": self._collectible_icon(r.item.category, r.item.item_id),
                        }
                        for r in st.missing
                    ],
                    "owned": [
                        {
                            "item_id": r.item.item_id,
                            "name": collectible_name(r.item),
                            "how": collectible_how(r.item),
                            "missable": r.item.missable,
                            "icon": self._collectible_icon(r.item.category, r.item.item_id),
                        }
                        for r in st.owned
                    ],
                }
            )
        return rows

    def _serialize_gear(self) -> Dict[str, object]:
        rep = self.gear_report
        if not rep:
            return {"owned_count": 0, "total_count": 0, "scan_ok": False, "items": [], "categories": {}}
        return {
            "owned_count": rep.owned_count,
            "total_count": rep.total_count,
            "scan_ok": rep.scan_ok,
            "category_owned": rep.category_owned,
            "category_total": rep.category_total,
            "items": [
                {
                    "item_id": s.item.item_id,
                    "category": s.item.category,
                    "name": s.item.name(),
                    "how": s.item.how(),
                    "owned": s.owned,
                    "icon": s.icon,
                    "tags": gear_display_labels(s.item.tags, s.item.ng_cycle),
                    "dlc": s.item.dlc,
                }
                for s in rep.items
            ],
        }

    def _serialize_keys(self) -> Dict[str, object]:
        rep = self.key_report
        if not rep:
            return {"owned_count": 0, "total_count": 0, "scan_ok": False, "items": []}
        return {
            "owned_count": rep.owned_count,
            "total_count": rep.total_count,
            "scan_ok": rep.scan_ok,
            "category_owned": rep.category_owned,
            "category_total": rep.category_total,
            "items": [
                {
                    "item_id": s.item.item_id,
                    "category": s.item.category,
                    "name": s.item.name(),
                    "how": s.item.how(),
                    "owned": s.owned,
                    "icon": s.icon,
                    "dlc": s.item.dlc,
                }
                for s in rep.items
            ],
        }

    @staticmethod
    def _collectible_icon(category: str, item_id: int) -> str:
        raw_id = item_id & 0x0FFFFFFF
        cand = web_ui_dir() / "assets" / "collectibles" / f"{category}_{raw_id}.webp"
        if cand.is_file():
            return f"assets/collectibles/{category}_{raw_id}.webp"
        fallback = {
            "armament": "assets/icon_weapon.svg",
            "ash": "assets/icon_ash.svg",
            "spell": "assets/icon_spell.svg",
            "talisman": "assets/icon_talisman.svg",
        }
        return fallback.get(category, "assets/icon_trophy.svg")

    @staticmethod
    def _boss_icon(boss_id: str) -> str:
        cand = web_ui_dir() / "assets" / "bosses" / f"{boss_id}.webp"
        if cand.is_file():
            return f"assets/bosses/{boss_id}.webp"
        return "assets/icon_trophy.svg"

    def _serialize_bosses(self) -> Dict[str, object]:
        rep = self.boss_report
        if not rep:
            return {"defeated_count": 0, "total_count": 0, "scan_ok": False, "bosses": []}
        return {
            "defeated_count": rep.defeated_count,
            "total_count": rep.total_count,
            "scan_ok": rep.scan_ok,
            "group_defeated": rep.group_defeated,
            "group_total": rep.group_total,
            "bosses": [
                {
                    "boss_id": s.boss.boss_id,
                    "group": s.boss.group,
                    "name": s.boss.name(),
                    "area": s.boss.area(),
                    "note": s.boss.note(),
                    "ach_id": s.boss.ach_id,
                    "defeated": s.defeated,
                    "icon": self._boss_icon(s.boss.boss_id),
                }
                for s in rep.bosses
            ],
        }

    def _serialize_drop(self) -> Dict[str, object]:
        reg_p = resolve_input_path(self.regulation_path) if self.regulation_path else None
        file_p = reg_p if (reg_p and reg_p.is_file()) else None
        state = classify_regulation(file_p)
        bak = get_backup_status(file_p)
        game_running = is_elden_ring_running()

        enemy_all_drop = False
        rune_mult = 0
        boss_rem_mult = 0
        status_level = "muted"
        status_text = t("drop.file_missing")

        if state.kind in {"modified", "modified_no_backup"} and file_p is not None:
            profile = detect_modified_drop_profile(file_p)
            enemy_all_drop = bool(profile.enemy_all_drop)
            rune_mult = int(profile.rune_multiplier or 0)
            boss_rem_mult = int(profile.boss_remembrance_multiplier or 0)
            parts: List[str] = []
            if enemy_all_drop:
                parts.append(t("drop.badge_enemy"))
            if rune_mult >= 2:
                parts.append(t("drop.badge_rune_mult", mult=rune_mult))
            if boss_rem_mult >= 2:
                parts.append(t("drop.badge_boss_rem_mult", mult=boss_rem_mult))
            status_text = " · ".join(parts) if parts else t("drop.status_modified")
            status_level = "warn"
        elif state.kind == "original":
            status_text = t("drop.status_vanilla")
            status_level = "ok"
        elif state.kind == "unknown":
            status_text = t("drop.status_unknown")
            status_level = "warn"

        return {
            "regulation_path": str(reg_p) if reg_p else self.regulation_path,
            "file_exists": file_p is not None,
            "file_kind": state.kind,
            "status_text": status_text,
            "status_level": status_level,
            "has_backup": bak.has_backup,
            "installed_mode": bak.installed_mode,
            "installed_at": bak.installed_at,
            "game_running": game_running,
            "enemy_all_drop": enemy_all_drop,
            "rune_multiplier": rune_mult,
            "boss_remembrance_multiplier": boss_rem_mult,
        }

    def get_state(self) -> Dict[str, object]:
        rep = self.report
        game_exe = resolve_er_game_exe(self.regulation_path or None)
        chars = [
            {
                "index": c.index,
                "name": c.name or f"Slot {c.index + 1}",
                "level": c.level,
                "runes": c.runes,
                "ng": ng_short(c.ng_cycle),
                "selected": bool(rep and rep.character and c.index == rep.character.index),
            }
            for c in (rep.characters if rep else [])
        ]
        pinned = self.pinned_achievement()
        return {
            "version": __version__,
            "initial_tab": self.initial_tab,
            "i18n": i18n_payload(),
            "game_detected": game_exe is not None,
            "game_exe": str(game_exe) if game_exe else "",
            "save_detected": bool(rep and rep.save_path and rep.save_path.is_file()),
            "save_path": str(rep.save_path) if (rep and rep.save_path) else "",
            "steam_available": bool(rep and rep.steam_available),
            "steam_error": rep.steam_error if rep else "",
            "unlocked_count": rep.unlocked_count if rep else 0,
            "total_count": rep.total_count if rep else 42,
            "characters": chars,
            "active_character": (
                {
                    "index": rep.character.index,
                    "name": rep.character.name,
                    "level": rep.character.level,
                    "runes": rep.character.runes,
                    "ng_label": report_ng_label(rep),
                }
                if (rep and rep.character)
                else None
            ),
            "pinned_id": pinned.definition.ach_id if pinned else "",
            "achievements": self._serialize_achievements(),
            "gear": self._serialize_gear(),
            "keys": self._serialize_keys(),
            "bosses": self._serialize_bosses(),
            "drop": self._serialize_drop(),
            "save_backup": self.save_backups.state_payload(rep.save_path if rep else None),
            "overlay": {
                "topmost": self.topmost,
                "alpha": WEB_ALPHAS[self.alpha_index],
                "dock_side": self.dock_side,
                "mini_click_through": self.mini_click_through,
                "setup": describe_er_overlay_setup(),
            },
        }

    # --- JS-exposed actions ---

    def select_character(self, slot_index: int) -> Dict[str, object]:
        self.slot_index = int(slot_index)
        return self.refresh()

    def pin_achievement(self, ach_id: str) -> Dict[str, object]:
        self.explicit_pinned_id = str(ach_id)
        if self._on_report_updated:
            self._on_report_updated(self.report, self.pinned_achievement())
        return self.get_state()

    def set_language(self, preference: str) -> Dict[str, object]:
        set_preference(preference, persist=True)
        return self.refresh()

    def launch_game(self) -> Dict[str, object]:
        reg = resolve_input_path(self.regulation_path) if self.regulation_path else None
        if reg is None:
            cands = find_er_regulation_candidates()
            reg = cands[0] if cands else None
        modified = False
        if reg is not None and reg.is_file():
            try:
                kind = classify_regulation(reg).kind
                modified = kind in ("modified", "modified_no_backup", "unknown")
            except Exception:
                modified = detect_modified_drop_profile(reg).is_modified
        ok, msg = launch_local_er(str(reg) if reg else (self.regulation_path or None), offline=modified)
        if not ok:
            return {"ok": False, "message": msg or t("ov.launch_game_missing")}
        return {"ok": True, "offline": modified, "message": t("ov.launch_offline_ok" if modified else "ov.launch_steam_ok")}

    def window_action(self, action: str) -> Dict[str, object]:
        if self._on_window_action:
            self._on_window_action(action)
        return {"ok": True}

    def switch_mini(self) -> Dict[str, object]:
        if self._on_switch_mini:
            self._on_switch_mini()
        return {"ok": True}

    def set_overlay_prefs(
        self,
        *,
        topmost: Optional[bool] = None,
        alpha_index: Optional[int] = None,
        dock_side: Optional[str] = None,
        mini_click_through: Optional[bool] = None,
    ) -> Dict[str, object]:
        if topmost is not None:
            self.topmost = bool(topmost)
        if alpha_index is not None:
            self.alpha_index = int(alpha_index) % len(WEB_ALPHAS)
        if dock_side in ("left", "right"):
            self.dock_side = dock_side
        if mini_click_through is not None:
            self.mini_click_through = bool(mini_click_through)
        if self._on_prefs_changed:
            self._on_prefs_changed()
        return self.get_state()

    def apply_borderless(self) -> Dict[str, object]:
        ok, msg = apply_er_borderless()
        return {"ok": ok, "message": msg, "state": self.get_state()}

    def configure_graphics_xml(self) -> Dict[str, object]:
        ok, msg = configure_er_borderless_graphics_xml()
        return {"ok": ok, "message": msg, "state": self.get_state()}

    def restore_windowed(self) -> Dict[str, object]:
        ok, msg = restore_er_windowed()
        return {"ok": ok, "message": msg, "state": self.get_state()}

    def browse_regulation(self) -> Dict[str, object]:
        if self._on_browse_regulation:
            chosen = self._on_browse_regulation()
            if chosen:
                self.regulation_path = chosen
        return self.get_state()

    def set_regulation_path(self, raw_path: str) -> Dict[str, object]:
        resolved = resolve_input_path(raw_path)
        self.regulation_path = str(resolved) if resolved else raw_path
        return self.get_state()

    def refresh_drop_status(self) -> Dict[str, object]:
        return {"drop": self._serialize_drop()}

    def apply_drop_mod(
        self,
        guaranteed_enemy_drop: bool = True,
        rune_multiplier: int = 0,
        boss_remembrance_multiplier: int = 0,
    ) -> Dict[str, object]:
        reg_p = resolve_input_path(self.regulation_path)
        if reg_p is None or not reg_p.is_file():
            return {"ok": False, "message": t("cli.reg_missing", path=self.regulation_path or "regulation.bin")}
        try:
            rm = int(rune_multiplier) if rune_multiplier else 0
            bm = int(boss_remembrance_multiplier) if boss_remembrance_multiplier else 0
            resolved_rune = max(2, min(99, rm)) if rm >= 2 else None
            resolved_boss = max(2, min(99, bm)) if bm >= 2 else None
            if not guaranteed_enemy_drop and resolved_rune is None and resolved_boss is None:
                return {"ok": False, "message": t("drop.need_option")}
            generated, installed = apply_game_drop_mod(
                reg_p,
                guaranteed_enemy_drop=bool(guaranteed_enemy_drop),
                rune_multiplier=resolved_rune,
                boss_remembrance_multiplier=resolved_boss,
            )
            return {
                "ok": True,
                "message": installed.message,
                "report": generated.report_text,
                "state": self.get_state(),
            }
        except (DropModError, ValueError, OSError) as exc:
            return {"ok": False, "message": str(exc), "state": self.get_state()}

    def generate_drop_mod_only(
        self,
        guaranteed_enemy_drop: bool = True,
        rune_multiplier: int = 0,
        boss_remembrance_multiplier: int = 0,
    ) -> Dict[str, object]:
        reg_p = resolve_input_path(self.regulation_path)
        if reg_p is None or not reg_p.is_file():
            return {"ok": False, "message": t("cli.reg_missing", path=self.regulation_path or "regulation.bin")}
        try:
            rm = int(rune_multiplier) if rune_multiplier else 0
            bm = int(boss_remembrance_multiplier) if boss_remembrance_multiplier else 0
            resolved_rune = max(2, min(99, rm)) if rm >= 2 else None
            resolved_boss = max(2, min(99, bm)) if bm >= 2 else None
            if not guaranteed_enemy_drop and resolved_rune is None and resolved_boss is None:
                return {"ok": False, "message": t("drop.need_option")}
            generated = generate_mod(
                reg_p,
                guaranteed_enemy_drop=bool(guaranteed_enemy_drop),
                rune_multiplier=resolved_rune,
                boss_remembrance_multiplier=resolved_boss,
            )
            return {
                "ok": True,
                "message": t("drop.generate_ok", path=generated.output_dir),
                "report": generated.report_text,
                "state": self.get_state(),
            }
        except (DropModError, ValueError, OSError) as exc:
            return {"ok": False, "message": str(exc), "state": self.get_state()}

    def restore_regulation(self) -> Dict[str, object]:
        reg_p = resolve_input_path(self.regulation_path) if self.regulation_path else None
        res = restore_original_regulation(target_path=reg_p, detected_candidates=find_er_regulation_candidates())
        return {"ok": res.ok, "message": res.message, "sha256": res.sha256, "state": self.get_state()}

    def inspect_regulation_file(self) -> Dict[str, object]:
        reg_p = resolve_input_path(self.regulation_path)
        if reg_p is None or not reg_p.is_file():
            return {"ok": False, "message": t("cli.reg_missing", path=self.regulation_path or "regulation.bin")}
        try:
            rep = inspect_regulation(reg_p)
            return {"ok": True, "text": rep.text}
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def create_save_snapshot(self, name: str = "") -> Dict[str, object]:
        if not self.report or not self.report.save_path or not self.report.save_path.is_file():
            return {"ok": False, "message": t("save_mgr.no_live_save")}
        try:
            char = self.report.character
            snap = self.save_backups.create_snapshot(
                self.report.save_path,
                name=name,
                character_name=char.name if char else "",
                character_level=char.level if char else 0,
                ng_label=report_ng_label(self.report),
                unlocked_count=self.report.unlocked_count,
                total_count=self.report.total_count,
            )
            return {"ok": True, "snapshot": snap.to_dict(), "state": self.get_state()}
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def rename_save_snapshot(self, snapshot_id: str, new_name: str) -> Dict[str, object]:
        try:
            snap = self.save_backups.rename_snapshot(snapshot_id, new_name)
            return {"ok": True, "snapshot": snap.to_dict(), "state": self.get_state()}
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def delete_save_snapshot(self, snapshot_id: str) -> Dict[str, object]:
        ok = self.save_backups.delete_snapshot(snapshot_id)
        return {"ok": ok, "state": self.get_state()}

    def restore_save_snapshot(self, snapshot_id: str) -> Dict[str, object]:
        try:
            target = self.report.save_path if (self.report and self.report.save_path) else None
            res = self.save_backups.restore_snapshot(snapshot_id, target_save=target)
            self.refresh()
            res["state"] = self.get_state()
            return res
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def update_save_backup_config(
        self,
        *,
        auto_backup_on_startup: Optional[bool] = None,
        lock_while_game_running: Optional[bool] = None,
    ) -> Dict[str, object]:
        self.save_backups.update_config(
            auto_backup_on_startup=auto_backup_on_startup,
            lock_while_game_running=lock_while_game_running,
        )
        return self.get_state()

    def browse_save_file(self) -> Dict[str, object]:
        if self._on_browse_save:
            chosen = self._on_browse_save()
            if chosen:
                self.custom_save_path = Path(chosen)
                return self.refresh()
        return self.get_state()

    def browse_backup_dir(self) -> Dict[str, object]:
        if self._on_browse_backup_dir:
            chosen = self._on_browse_backup_dir()
            if chosen:
                self.save_backups.update_config(backup_dir_path=chosen)
        return self.get_state()

    def open_output_folder(self) -> Dict[str, object]:
        _open_in_explorer(output_dir())
        return {"ok": True}

    def open_backup_folder(self) -> Dict[str, object]:
        _open_in_explorer(self.save_backups.backup_root)
        return {"ok": True}

    def open_save_folder(self) -> Dict[str, object]:
        if self.report and self.report.save_path and self.report.save_path.is_file():
            _open_in_explorer(self.report.save_path, select_file=True)
            return {"ok": True}
        return {"ok": False, "message": t("save_mgr.no_live_save")}

    def reveal_save_snapshot(self, snapshot_id: str) -> Dict[str, object]:
        snaps = self.save_backups.list_snapshots()
        chosen = next((s for s in snaps if s.snapshot_id == snapshot_id), None)
        if chosen is None:
            return {"ok": False, "message": t("save_mgr.not_found")}
        p = Path(chosen.file_path)
        if p.is_file():
            _open_in_explorer(p, select_file=True)
            return {"ok": True}
        _open_in_explorer(self.save_backups.backup_root)
        return {"ok": True}

    def open_external_url(self, url: str) -> Dict[str, object]:
        import webbrowser

        cleaned = str(url or "").strip()
        if cleaned.startswith(("https://", "http://")):
            webbrowser.open(cleaned)
            return {"ok": True}
        return {"ok": False}
