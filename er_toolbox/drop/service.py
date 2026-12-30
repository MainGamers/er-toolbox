"""High-level generate / inspect / install / restore operations for Elden Ring drop helper."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import hashlib
import json
from pathlib import Path
import shutil
from typing import Dict, List, Optional, Sequence, Tuple

from ..i18n import t
from ..paths import backup_dir, legacy_backup_dirs, modengine_template_path, output_dir
from .item_lot import (
    PatchSummary,
    format_patch_report,
    inspect_regulation_bytes,
    patch_regulation_bytes,
)
from .locate import find_oodle_dll


class DropModError(RuntimeError):
    """Raised when a generate / install / restore step cannot continue."""


@dataclass
class InspectReport:
    source_path: Path
    entry_name: str
    param_type: str
    row_count: int
    row_size: int
    map_row_count: int
    padding_mode: str
    dcx_algo: str
    repeatable_drop_rows: int
    rune_lot_rows: int
    boss_remembrance_lot_rows: int
    text: str


@dataclass
class GenerateResult:
    source_path: Path
    output_dir: Path
    patched_reg: Path
    modengine_toml: Path
    report_path: Path
    summary: PatchSummary
    report_text: str
    used_backup: bool = False


@dataclass
class InstallResult:
    manifest: dict
    message: str


@dataclass
class RestoreResult:
    ok: bool
    message: str
    sha256: str = ""
    game_reg: Optional[Path] = None
    logs: List[str] = field(default_factory=list)


@dataclass
class BackupStatus:
    has_backup: bool
    backup_path: Optional[Path] = None
    game_reg_path: Optional[Path] = None
    installed_mode: str = ""
    installed_at: str = ""
    original_sha256: str = ""
    installed_sha256: str = ""


@dataclass
class RegulationFileState:
    kind: str  # missing | original | modified | modified_no_backup | unknown
    path: Optional[Path] = None
    current_sha256: str = ""
    original_sha256: str = ""
    installed_sha256: str = ""


@dataclass
class DropProfile:
    enemy_all_drop: bool = False
    rune_multiplier: Optional[int] = None
    boss_remembrance_multiplier: Optional[int] = None

    @property
    def is_modified(self) -> bool:
        return (
            self.enemy_all_drop
            or (self.rune_multiplier is not None)
            or (self.boss_remembrance_multiplier is not None)
        )


def modengine_toml_content() -> str:
    tpl = modengine_template_path()
    if tpl.is_file():
        return tpl.read_text(encoding="utf-8")
    return (
        "# Elden Ring Mod Engine 2 Configuration (Offline Only)\n"
        "[modengine]\n"
        "debug = false\n"
        "external_dlls = []\n\n"
        "[extension.mod_loader]\n"
        "enabled = true\n"
        "loose_params = false\n"
        'mods = [{ enabled = true, name = "er_guaranteed_drop", path = "mod" }]\n'
    )


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def resolve_input_path(raw: Optional[str]) -> Optional[Path]:
    """Accept regulation.bin or the ELDEN RING / Game directory."""
    if not raw:
        return None
    p = Path(raw.strip().strip('"'))
    if p.is_dir():
        for sub in (p / "regulation.bin", p / "Game" / "regulation.bin"):
            if sub.is_file():
                return sub
    return p


_CLASSIFY_CACHE: Dict[Tuple[object, ...], RegulationFileState] = {}
_PROFILE_CACHE: Dict[Tuple[str, int, int], DropProfile] = {}


def _file_stamp(path: Optional[Path]) -> Tuple[str, int, int]:
    if path is None:
        return ("", 0, 0)
    try:
        if not path.is_file():
            return (str(path), 0, 0)
        stat = path.stat()
        return (str(path.resolve()), int(stat.st_mtime_ns), int(stat.st_size))
    except OSError:
        return (str(path), 0, 0)


def clear_regulation_classify_cache() -> None:
    _CLASSIFY_CACHE.clear()
    _PROFILE_CACHE.clear()


def get_backup_status(
    target_path: Optional[Path] = None,
    backup_dir_override: Optional[Path] = None,
) -> BackupStatus:
    bdir = backup_dir_override or backup_dir()
    mf_file = bdir / "backup_manifest.json"
    local_bak = bdir / "regulation.bin.original"

    if mf_file.is_file():
        try:
            manifest = json.loads(mf_file.read_text(encoding="utf-8"))
            bak_p = Path(manifest.get("local_backup_path", "")) if manifest.get("local_backup_path") else local_bak
            if not bak_p.is_file() and local_bak.is_file():
                bak_p = local_bak
            if bak_p.is_file():
                game_reg = Path(manifest["game_reg_path"]) if manifest.get("game_reg_path") else target_path
                return BackupStatus(
                    has_backup=True,
                    backup_path=bak_p,
                    game_reg_path=game_reg,
                    installed_mode=str(manifest.get("installed_mode") or ""),
                    installed_at=str(manifest.get("installed_at") or ""),
                    original_sha256=str(manifest.get("original_sha256") or ""),
                    installed_sha256=str(manifest.get("installed_sha256") or ""),
                )
        except (OSError, json.JSONDecodeError):
            pass

    if local_bak.is_file():
        try:
            sha = sha256_file(local_bak)
        except OSError:
            sha = ""
        return BackupStatus(
            has_backup=True,
            backup_path=local_bak,
            game_reg_path=target_path,
            original_sha256=sha,
        )

    if target_path is not None:
        game_bak = Path(f"{target_path}.bak")
        if game_bak.is_file():
            try:
                sha = sha256_file(game_bak)
            except OSError:
                sha = ""
            return BackupStatus(
                has_backup=True,
                backup_path=game_bak,
                game_reg_path=target_path,
                original_sha256=sha,
            )

    if backup_dir_override is None:
        for fallback_dir in legacy_backup_dirs():
            cand = fallback_dir / "regulation.bin.original"
            if cand.is_file():
                try:
                    sha = sha256_file(cand)
                except OSError:
                    sha = ""
                return BackupStatus(
                    has_backup=True,
                    backup_path=cand,
                    game_reg_path=target_path,
                    original_sha256=sha,
                )
    return BackupStatus(has_backup=False, game_reg_path=target_path)


def detect_modified_drop_profile(
    path: Optional[Path],
    *,
    oodle_dll: Optional[Path] = None,
) -> DropProfile:
    """Inspect regulation.bin and return the exact active drop settings."""
    if path is None or not path.is_file():
        return DropProfile()
    key = _file_stamp(path)
    cached = _PROFILE_CACHE.get(key)
    if cached is not None:
        return cached

    try:
        dll = oodle_dll or find_oodle_dll(path)
        info = inspect_regulation_bytes(path.read_bytes(), oodle_dll=dll)
    except Exception:
        profile = DropProfile()
        _PROFILE_CACHE[key] = profile
        return profile

    raw_rune = info.get("rune_multiplier")
    rune_mult = int(raw_rune) if isinstance(raw_rune, int) and raw_rune >= 2 else None

    raw_boss = info.get("boss_remembrance_multiplier")
    boss_mult = int(raw_boss) if isinstance(raw_boss, int) and raw_boss >= 2 else None

    profile = DropProfile(
        enemy_all_drop=bool(info.get("enemy_all_drop")),
        rune_multiplier=rune_mult,
        boss_remembrance_multiplier=boss_mult,
    )
    _PROFILE_CACHE[key] = profile
    return profile


def looks_like_modified_regulation(path: Path, *, oodle_dll: Optional[Path] = None) -> bool:
    return detect_modified_drop_profile(path, oodle_dll=oodle_dll).is_modified


def classify_regulation(
    target_path: Optional[Path],
    backup_dir_override: Optional[Path] = None,
) -> RegulationFileState:
    if target_path is None or not target_path.is_file():
        return RegulationFileState(kind="missing", path=target_path)

    bak_preview = get_backup_status(target_path, backup_dir_override=backup_dir_override)
    cache_key = (
        _file_stamp(target_path),
        _file_stamp(bak_preview.backup_path),
        str(backup_dir_override.resolve()) if backup_dir_override else "",
        bak_preview.original_sha256,
        bak_preview.installed_sha256,
        bak_preview.installed_at,
    )
    cached = _CLASSIFY_CACHE.get(cache_key)
    if cached is not None:
        return cached

    state = _classify_regulation_uncached(target_path, backup_dir_override=backup_dir_override)
    _CLASSIFY_CACHE[cache_key] = state
    return state


def _classify_regulation_uncached(
    target_path: Path,
    backup_dir_override: Optional[Path] = None,
) -> RegulationFileState:
    try:
        cur_sha = sha256_file(target_path)
    except OSError:
        return RegulationFileState(kind="unknown", path=target_path)

    bak = get_backup_status(target_path, backup_dir_override=backup_dir_override)
    orig_sha = bak.original_sha256

    manifest_path_matches = False
    if bak.original_sha256 or bak.installed_sha256 or bak.installed_at:
        if bak.game_reg_path is None:
            manifest_path_matches = True
        else:
            try:
                manifest_path_matches = bak.game_reg_path.resolve() == target_path.resolve()
            except OSError:
                manifest_path_matches = False

    if bak.has_backup and bak.backup_path and bak.backup_path.is_file():
        orig_sha = orig_sha or sha256_file(bak.backup_path)
        if cur_sha == orig_sha:
            return RegulationFileState(
                kind="original",
                path=target_path,
                current_sha256=cur_sha,
                original_sha256=orig_sha,
                installed_sha256=bak.installed_sha256,
            )
        if manifest_path_matches and bak.installed_sha256 and cur_sha == bak.installed_sha256:
            return RegulationFileState(
                kind="modified",
                path=target_path,
                current_sha256=cur_sha,
                original_sha256=orig_sha,
                installed_sha256=bak.installed_sha256,
            )
        if looks_like_modified_regulation(target_path) and (manifest_path_matches or backup_dir_override is not None):
            return RegulationFileState(
                kind="modified",
                path=target_path,
                current_sha256=cur_sha,
                original_sha256=orig_sha,
                installed_sha256=bak.installed_sha256,
            )
        if manifest_path_matches:
            return RegulationFileState(
                kind="unknown",
                path=target_path,
                current_sha256=cur_sha,
                original_sha256=orig_sha,
                installed_sha256=bak.installed_sha256,
            )

    if looks_like_modified_regulation(target_path):
        return RegulationFileState(kind="modified_no_backup", path=target_path, current_sha256=cur_sha)
    return RegulationFileState(kind="original", path=target_path, current_sha256=cur_sha)


def ensure_original_backup(
    game_reg: Path,
    backup_dir_override: Optional[Path] = None,
) -> Path:
    """Save the unmodified regulation.bin once. Never treat a patched file as original."""
    state = classify_regulation(game_reg, backup_dir_override=backup_dir_override)
    bdir = backup_dir_override or backup_dir()
    bdir.mkdir(parents=True, exist_ok=True)
    local_bak = bdir / "regulation.bin.original"

    if state.kind == "missing":
        raise DropModError(t("cli.reg_missing", path=game_reg))
    if state.kind == "unknown":
        raise DropModError(t("drop.file_unknown"))
    if state.kind == "modified_no_backup":
        raise DropModError(t("drop.modified_no_backup"))
    if state.kind == "modified":
        if local_bak.is_file():
            return local_bak
        bak = get_backup_status(game_reg, backup_dir_override=backup_dir_override)
        if bak.backup_path and bak.backup_path.is_file():
            return bak.backup_path
        raise DropModError(t("drop.modified_no_backup"))

    if not local_bak.is_file():
        shutil.copy2(game_reg, local_bak)
    return local_bak


def inspect_regulation(source_path: Path, *, oodle_dll: Optional[Path] = None) -> InspectReport:
    if not source_path.is_file():
        raise DropModError(t("cli.reg_missing", path=source_path))
    dll = oodle_dll or find_oodle_dll(source_path)
    info = inspect_regulation_bytes(source_path.read_bytes(), oodle_dll=dll)
    lines = [
        f"File: {source_path}",
        f"Entry: {info['entry_name']} ({info['param_type'] or 'ITEMLOT_PARAM_ST'})",
        f"Enemy Rows: {info['row_count']} (row_size={info['row_size']}, repeatable={info['repeatable_drop_rows']}, with_empty={info['repeatable_with_empty_rows']})",
        f"Map Rows: {info['map_row_count']}, Consumable Rune Lots: {info['rune_lot_rows']}, Boss Remembrance Lots: {info['boss_remembrance_lot_rows']}",
        f"Detected: enemy_all_drop={info['enemy_all_drop']}, rune_mult={info['rune_multiplier']}, boss_rem_mult={info['boss_remembrance_multiplier']}",
        f"DCX: {info['dcx_algo']}, Padding: {info['padding_mode']}",
    ]
    return InspectReport(
        source_path=source_path,
        entry_name=str(info["entry_name"]),
        param_type=str(info["param_type"]),
        row_count=int(info["row_count"]),
        row_size=int(info["row_size"]),
        map_row_count=int(info["map_row_count"]),
        padding_mode=str(info["padding_mode"]),
        dcx_algo=str(info["dcx_algo"]),
        repeatable_drop_rows=int(info["repeatable_drop_rows"]),
        rune_lot_rows=int(info["rune_lot_rows"]),
        boss_remembrance_lot_rows=int(info["boss_remembrance_lot_rows"]),
        text="\n".join(lines) + "\n",
    )


def generate_mod(
    input_path: Path,
    *,
    output: Optional[Path] = None,
    guaranteed_enemy_drop: bool = True,
    rune_pickup_x99: bool = False,
    rune_multiplier: Optional[int] = None,
    boss_remembrance_multiplier: Optional[int] = None,
    backup_dir_override: Optional[Path] = None,
    oodle_dll: Optional[Path] = None,
    verify_roundtrip: bool = True,
) -> GenerateResult:
    if not input_path.is_file():
        raise DropModError(t("cli.reg_missing", path=input_path))

    state = classify_regulation(input_path, backup_dir_override=backup_dir_override)
    if state.kind == "unknown":
        raise DropModError(t("drop.file_unknown"))
    if state.kind == "modified_no_backup":
        raise DropModError(t("drop.modified_no_backup"))

    bak = get_backup_status(input_path, backup_dir_override=backup_dir_override)
    source = input_path
    used_backup = False
    if state.kind == "modified" and bak.has_backup and bak.backup_path and bak.backup_path.is_file():
        source = bak.backup_path
        used_backup = True
    elif bak.has_backup and bak.backup_path and bak.backup_path.is_file():
        if sha256_file(input_path) != sha256_file(bak.backup_path):
            source = bak.backup_path
            used_backup = True

    dll = oodle_dll or find_oodle_dll(input_path)
    raw = source.read_bytes()
    patched_bytes, summary = patch_regulation_bytes(
        raw,
        guaranteed_enemy_drop=guaranteed_enemy_drop,
        rune_pickup_x99=rune_pickup_x99,
        rune_multiplier=rune_multiplier,
        boss_remembrance_multiplier=boss_remembrance_multiplier,
        oodle_dll=dll,
    )
    if verify_roundtrip:
        inspect_regulation_bytes(patched_bytes, oodle_dll=dll)

    out_dir = output or output_dir()
    mod_dir = out_dir / "mod"
    mod_dir.mkdir(parents=True, exist_ok=True)
    patched_reg = mod_dir / "regulation.bin"
    patched_reg.write_bytes(patched_bytes)

    me_toml = out_dir / "config_eldenring.toml"
    me_toml.write_text(modengine_toml_content(), encoding="utf-8")

    report_text = format_patch_report(summary)
    report_path = out_dir / "patch_report.txt"
    report_path.write_text(report_text, encoding="utf-8")

    return GenerateResult(
        source_path=source,
        output_dir=out_dir,
        patched_reg=patched_reg,
        modengine_toml=me_toml,
        report_path=report_path,
        summary=summary,
        report_text=report_text,
        used_backup=used_backup,
    )


def _mode_label(summary: PatchSummary) -> str:
    parts = []
    if summary.guaranteed_enemy_drop:
        parts.append("guaranteed_drop")
    if summary.rune_multiplier:
        parts.append(f"rune_x{summary.rune_multiplier}")
    if summary.boss_remembrance_multiplier:
        parts.append(f"boss_rem_x{summary.boss_remembrance_multiplier}")
    return "+".join(parts) or "custom"


def install_generated_mod(
    target_reg: Path,
    generated: GenerateResult,
    *,
    backup_dir_override: Optional[Path] = None,
) -> InstallResult:
    if not target_reg.is_file():
        raise DropModError(t("cli.reg_missing", path=target_reg))
    bdir = backup_dir_override or backup_dir()
    bdir.mkdir(parents=True, exist_ok=True)
    local_bak = bdir / "regulation.bin.original"
    game_bak = Path(f"{target_reg}.bak")
    mf_file = bdir / "backup_manifest.json"

    original_bak = ensure_original_backup(target_reg, backup_dir_override=backup_dir_override)
    if not local_bak.is_file():
        shutil.copy2(original_bak, local_bak)
    if not game_bak.is_file():
        try:
            shutil.copy2(local_bak, game_bak)
        except OSError:
            pass
    orig_sha = sha256_file(local_bak)

    try:
        shutil.copy2(generated.patched_reg, target_reg)
    except PermissionError as exc:
        raise DropModError(t("drop.install_busy")) from exc

    installed_sha = sha256_file(target_reg)
    out_sha = sha256_file(generated.patched_reg)
    if installed_sha != out_sha:
        raise DropModError(t("drop.hash_mismatch"))

    manifest = {
        "game_reg_path": str(target_reg.resolve()),
        "local_backup_path": str(local_bak.resolve()),
        "game_backup_path": str(game_bak.resolve()),
        "original_sha256": orig_sha,
        "installed_sha256": installed_sha,
        "installed_mode": _mode_label(generated.summary),
        "installed_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    mf_file.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    clear_regulation_classify_cache()

    return InstallResult(
        manifest=manifest,
        message=t("drop.apply_ok"),
    )


def apply_drop_mod(
    target_reg: Path,
    *,
    guaranteed_enemy_drop: bool = True,
    rune_pickup_x99: bool = False,
    rune_multiplier: Optional[int] = None,
    boss_remembrance_multiplier: Optional[int] = None,
    backup_dir_override: Optional[Path] = None,
    oodle_dll: Optional[Path] = None,
) -> tuple[GenerateResult, InstallResult]:
    ensure_original_backup(target_reg, backup_dir_override=backup_dir_override)
    generated = generate_mod(
        target_reg,
        guaranteed_enemy_drop=guaranteed_enemy_drop,
        rune_pickup_x99=rune_pickup_x99,
        rune_multiplier=rune_multiplier,
        boss_remembrance_multiplier=boss_remembrance_multiplier,
        backup_dir_override=backup_dir_override,
        oodle_dll=oodle_dll,
    )
    installed = install_generated_mod(target_reg, generated, backup_dir_override=backup_dir_override)
    return generated, installed


def restore_original_regulation(
    target_path: Optional[Path] = None,
    *,
    detected_candidates: Optional[Sequence[Path]] = None,
    backup_dir_override: Optional[Path] = None,
) -> RestoreResult:
    logs: List[str] = []
    bak = get_backup_status(target_path, backup_dir_override=backup_dir_override)
    if not bak.has_backup or not bak.backup_path or not bak.backup_path.is_file():
        return RestoreResult(ok=False, message=t("drop.restore_no_backup"), logs=logs)

    dest = target_path or bak.game_reg_path
    if dest is None and detected_candidates:
        dest = detected_candidates[0]
    if dest is None:
        return RestoreResult(ok=False, message=t("drop.restore_no_target"), logs=logs)

    src_sha = sha256_file(bak.backup_path)
    if dest.is_file() and sha256_file(dest) == src_sha:
        return RestoreResult(
            ok=True,
            message=t("drop.already_vanilla"),
            sha256=src_sha,
            game_reg=dest,
            logs=logs,
        )

    try:
        shutil.copy2(bak.backup_path, dest)
    except PermissionError:
        return RestoreResult(ok=False, message=t("drop.restore_busy"), game_reg=dest, logs=logs)

    restored_sha = sha256_file(dest)
    if restored_sha != src_sha or (bak.original_sha256 and restored_sha != bak.original_sha256):
        return RestoreResult(ok=False, message=t("drop.restore_hash"), sha256=restored_sha, game_reg=dest, logs=logs)

    game_bak = Path(f"{dest}.bak")
    if game_bak.is_file() and game_bak.resolve() != bak.backup_path.resolve():
        try:
            game_bak.unlink()
        except OSError:
            pass

    clear_regulation_classify_cache()
    logs.append(f"Restored {bak.backup_path} -> {dest}")
    return RestoreResult(
        ok=True,
        message=t("drop.restore_ok"),
        sha256=restored_sha,
        game_reg=dest,
        logs=logs,
    )
