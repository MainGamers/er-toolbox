"""Unified command-line interface and desktop launcher for Elden Ring Achievement Toolbox."""

from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import sys
from typing import Optional, Sequence

from . import __version__
from .drop.locate import find_er_regulation_candidates
from .drop.service import (
    DropModError,
    generate_mod,
    inspect_regulation,
    install_generated_mod,
    resolve_input_path,
    restore_original_regulation,
)
from .guide.tracker import build_report, format_report_text
from .i18n import ensure_initialized, t
from .paths import migrate_legacy_exe_data, output_dir

_CLI_FLAGS = {
    "--dump",
    "--dump-gear",
    "--dump-keys",
    "--dump-bosses",
    "--all",
    "--save",
    "--slot",
    "--help",
    "-h",
    "--version",
    "--inspect",
    "--install",
    "--restore",
    "--no-guaranteed-drop",
    "--rune-x99",
    "--rune-multiplier",
    "--boss-remembrance-multiplier",
    "-i",
    "--input",
    "-o",
    "--output",
}


def _argv_list(argv: Optional[Sequence[str]]) -> list[str]:
    return list(sys.argv[1:] if argv is None else argv)


def _wants_cli(argv: Optional[Sequence[str]]) -> bool:
    args = _argv_list(argv)
    if not args or "--gui" in args:
        return False
    return any(
        item in _CLI_FLAGS
        or item.startswith("--save=")
        or item.startswith("--slot=")
        or item.startswith("--input=")
        or item.startswith("--output=")
        or item.startswith("--mode=")
        or item.startswith("--rune-multiplier=")
        or item.startswith("--boss-remembrance-multiplier=")
        for item in args
    )


def _valid_handle(handle: object) -> bool:
    if handle is None:
        return False
    value = int(handle)
    return value not in (0, -1, 0xFFFFFFFF, 0xFFFFFFFFFFFFFFFF)


def _open_std_handle(handle: int, mode: str):
    import msvcrt

    flags = os.O_RDONLY if "r" in mode else os.O_WRONLY
    fd = msvcrt.open_osfhandle(int(handle), flags)
    if "r" in mode:
        return os.fdopen(fd, mode, encoding="utf-8", errors="replace")
    return os.fdopen(fd, mode, encoding="utf-8", errors="replace", buffering=1)


def _ensure_stdio(*, cli_mode: bool) -> None:
    frozen = bool(getattr(sys, "frozen", False))
    if not frozen and sys.stdout is not None and sys.stderr is not None:
        return
    if not cli_mode:
        if sys.stdout is None:
            sys.stdout = open(os.devnull, "w", encoding="utf-8")
        if sys.stderr is None:
            sys.stderr = open(os.devnull, "w", encoding="utf-8")
        return
    if sys.platform == "win32":
        kernel32 = ctypes.windll.kernel32
        kernel32.GetStdHandle.argtypes = [ctypes.c_int]
        kernel32.GetStdHandle.restype = ctypes.c_void_p
        kernel32.GetFileType.argtypes = [ctypes.c_void_p]
        kernel32.GetFileType.restype = wintypes.DWORD
        stdout_handle = kernel32.GetStdHandle(-11)
        stderr_handle = kernel32.GetStdHandle(-12)
        stdin_handle = kernel32.GetStdHandle(-10)
        stdout_type = int(kernel32.GetFileType(stdout_handle)) if _valid_handle(stdout_handle) else 0
        if stdout_type in (1, 3):
            try:
                sys.stdout = _open_std_handle(int(stdout_handle), "w")
                sys.stderr = _open_std_handle(int(stderr_handle), "w") if _valid_handle(stderr_handle) else sys.stdout
                if _valid_handle(stdin_handle):
                    sys.stdin = _open_std_handle(int(stdin_handle), "r")
                return
            except OSError:
                pass
        if not bool(kernel32.AttachConsole(-1)):
            kernel32.AllocConsole()
        try:
            kernel32.SetConsoleOutputCP(65001)
            kernel32.SetConsoleCP(65001)
            sys.stdout = open("CONOUT$", "w", encoding="utf-8", errors="replace", buffering=1)
            sys.stderr = open("CONOUT$", "w", encoding="utf-8", errors="replace", buffering=1)
            sys.stdin = open("CONIN$", "r", encoding="utf-8", errors="replace")
            return
        except Exception:
            pass
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")


def _run_drop_cli(args: argparse.Namespace) -> int:
    if args.restore:
        target = resolve_input_path(args.input) if args.input else None
        result = restore_original_regulation(
            target_path=target,
            detected_candidates=find_er_regulation_candidates(),
        )
        for line in result.logs:
            print(f"[*] {line}")
        if result.ok:
            print(t("cli.ok", message=result.message))
            if result.sha256:
                print(f"       SHA-256: {result.sha256}")
            return 0
        print(t("cli.err", message=result.message), file=sys.stderr)
        return 1

    input_path = resolve_input_path(args.input)
    if input_path is None or not input_path.is_file():
        if input_path is None:
            detected = find_er_regulation_candidates()
            input_path = detected[0] if detected else None
        if input_path is None or not input_path.is_file():
            print(t("cli.err", message=t("cli.reg_missing", path=args.input or "regulation.bin")), file=sys.stderr)
            return 1

    try:
        if args.inspect:
            report = inspect_regulation(input_path)
            print(report.text, end="")
            return 0

        out = Path(args.output) if args.output else output_dir()
        rune_mult = args.rune_multiplier if args.rune_multiplier and args.rune_multiplier >= 2 else (99 if args.rune_x99 else None)
        boss_mult = args.boss_remembrance_multiplier if args.boss_remembrance_multiplier and args.boss_remembrance_multiplier >= 2 else None
        generated = generate_mod(
            input_path,
            output=out,
            guaranteed_enemy_drop=not args.no_guaranteed_drop,
            rune_multiplier=rune_mult,
            boss_remembrance_multiplier=boss_mult,
            verify_roundtrip=not args.no_verify,
        )
        if generated.used_backup:
            print(t("cli.generated_backup", path=generated.source_path))
        print(generated.report_text)
        print(t("cli.mod_out", path=generated.output_dir.resolve()))
        print(t("cli.param_file", path=generated.patched_reg.resolve()))
        print(t("cli.modengine", path=generated.modengine_toml.resolve()))
        if args.install:
            installed = install_generated_mod(input_path, generated)
            print(installed.message)
        return 0
    except (DropModError, ValueError) as exc:
        print(t("cli.err", message=exc), file=sys.stderr)
        return 1


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="er_achievement_toolbox.py",
        description=t("cli.desc", version=__version__),
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--gui", action="store_true", help=t("cli.help_gui"))
    parser.add_argument("--legacy-tk", action="store_true", help=t("cli.help_legacy"))
    parser.add_argument("--mini", action="store_true", help=t("cli.help_mini"))
    parser.add_argument(
        "--tab",
        choices=("overview", "guide", "gear", "keys", "bosses", "drop", "overlay", "save", "settings", "about"),
        default="overview",
        help=t("cli.help_tab"),
    )
    parser.add_argument("--dump", action="store_true", help=t("cli.help_dump"))
    parser.add_argument("--dump-gear", action="store_true", help=t("cli.help_dump_gear"))
    parser.add_argument("--dump-keys", action="store_true", help=t("cli.help_dump_keys"))
    parser.add_argument("--dump-bosses", action="store_true", help=t("cli.help_dump_bosses"))
    parser.add_argument("--all", action="store_true", help=t("cli.help_all"))
    parser.add_argument("--save", type=str, default="", help=t("cli.help_save"))
    parser.add_argument("--slot", type=int, default=None, help=t("cli.help_slot"))

    parser.add_argument("-i", "--input", help=t("cli.help_input"))
    parser.add_argument("-o", "--output", default=None, help=t("cli.help_output"))
    parser.add_argument("--no-guaranteed-drop", action="store_true", help=t("cli.help_no_drop"))
    parser.add_argument("--rune-x99", action="store_true", help=t("cli.help_rune_x99"))
    parser.add_argument("--rune-multiplier", type=int, default=None, help=t("cli.help_rune_mult"))
    parser.add_argument("--boss-remembrance-multiplier", type=int, default=None, help=t("cli.help_boss_rem_mult"))
    parser.add_argument("--inspect", action="store_true", help=t("cli.help_inspect"))
    parser.add_argument("--install", action="store_true", help=t("cli.help_install"))
    parser.add_argument("--restore", action="store_true", help=t("cli.help_restore"))
    parser.add_argument("--no-verify", action="store_true", help=t("cli.help_no_verify"))
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    raw = _argv_list(argv)
    if raw and raw[0] == "drop":
        raw = raw[1:]
        if not raw:
            raw = ["--tab", "drop", "--gui"]

    wants_cli = _wants_cli(raw)
    _ensure_stdio(cli_mode=wants_cli)
    migrate_legacy_exe_data()
    ensure_initialized()

    parser = build_arg_parser()
    args = parser.parse_args(raw)

    if args.dump:
        save = Path(args.save) if args.save else None
        report = build_report(save_path=save, slot_index=args.slot)
        sys.stdout.write(format_report_text(report, only_missing=not args.all))
        return 0

    if args.dump_gear:
        from .gear.tracker import build_gear_report, format_gear_report_text

        save = Path(args.save) if args.save else None
        report = build_gear_report(save_path=save, slot_index=args.slot)
        sys.stdout.write(format_gear_report_text(report, only_missing=not args.all))
        return 0

    if args.dump_keys:
        from .keyitems.tracker import build_key_report, format_key_report_text

        save = Path(args.save) if args.save else None
        report = build_key_report(save_path=save, slot_index=args.slot)
        sys.stdout.write(format_key_report_text(report, only_missing=not args.all))
        return 0

    if args.dump_bosses:
        from .bosses.tracker import build_boss_report, format_boss_report_text

        save = Path(args.save) if args.save else None
        report = build_boss_report(save_path=save, slot_index=args.slot)
        sys.stdout.write(format_boss_report_text(report, only_remaining=not args.all))
        return 0

    drop_cli_requested = any(
        (
            args.inspect,
            args.install,
            args.restore,
            bool(args.output),
            bool(args.rune_x99),
            args.rune_multiplier is not None,
            args.boss_remembrance_multiplier is not None,
            bool(args.no_guaranteed_drop),
        )
    ) or (bool(args.input) and not args.gui)

    if drop_cli_requested:
        return _run_drop_cli(args)

    from .ui.app import run_toolbox

    prefilled = resolve_input_path(args.input) if args.input else None
    run_toolbox(
        start_mini=args.mini,
        initial_tab=args.tab,
        prefilled_regulation=prefilled,
        legacy_tk=bool(getattr(args, "legacy_tk", False)),
    )
    return 0
