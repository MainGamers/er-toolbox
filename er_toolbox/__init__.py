"""Elden Ring Achievement Toolbox.

Unified achievement tracker, equipment/key-item/boss collection guide,
in-game click-through overlay, local save backup manager, and optional
offline drop-rate helper for Elden Ring.
"""

__version__ = "0.0.1"
PACKAGED_EXE_BASENAME = "ERAchievementGuide"


def packaged_exe_stem() -> str:
    """Return the PyInstaller exe name without the .exe suffix."""
    return f"{PACKAGED_EXE_BASENAME}-{__version__}"


def packaged_exe_filename() -> str:
    """Return the packaged Windows exe filename, including the version."""
    return f"{packaged_exe_stem()}.exe"
