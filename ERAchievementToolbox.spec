# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec: standalone windowed desktop build of Elden Ring Achievement Toolbox."""

from pathlib import Path
import sys

from PyInstaller.utils.hooks import collect_all

ROOT = Path(SPECPATH).resolve()
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from er_toolbox import packaged_exe_stem

WORKSPACE_ICON = next(
    (p for p in (ROOT / "logo" / "app.ico", ROOT.parents[1] / "logo" / "app.ico") if p.is_file()),
    ROOT / "logo" / "app.ico",
)
if not WORKSPACE_ICON.is_file():
    raise SystemExit(f"未找到应用图标：{WORKSPACE_ICON}")

datas = [
    ("mod_template/config_eldenring.toml", "mod_template"),
    ("er_toolbox/ui/web", "er_toolbox/ui/web"),
    ("er_toolbox/locales", "er_toolbox/locales"),
    (str(WORKSPACE_ICON), "."),
]
binaries = []
hiddenimports = [
    "winreg",
    "tkinter",
    "tkinter.ttk",
    "tkinter.filedialog",
    "tkinter.messagebox",
    "bottle",
    "proxy_tools",
    "clr",
    "clr_loader",
    "pythonnet",
    "webview",
    "webview.platforms.edgechromium",
    "webview.platforms.winforms",
]

for pkg in ("tkinter", "webview", "clr_loader", "pythonnet"):
    pkg_datas, pkg_binaries, pkg_hidden = collect_all(pkg)
    datas += pkg_datas
    binaries += pkg_binaries
    hiddenimports += pkg_hidden

a = Analysis(
    ["er_achievement_toolbox.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
# 即使后续新增资源目录，也禁止把游戏文件、存档、备份和本机缓存打入单文件。
for member, source, _ in [*a.datas, *a.binaries]:
    for entry in (Path(member), Path(source)):
        parts = {part.lower() for part in entry.parts}
        name = entry.name.lower()
        if (parts & {"backup", "save_backups", "cache"}
                or name.startswith(("regulation.bin", "data0.bdt"))
                or any(ext in Path(name).suffixes for ext in (".sl2", ".co2", ".pak", ".utoc", ".ucas"))):
            raise SystemExit(f"禁止分发的文件：{member}")

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name=packaged_exe_stem(),
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(WORKSPACE_ICON),
)
