@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"

set "PY_CMD="
where python >nul 2>&1
if not errorlevel 1 set "PY_CMD=python"
if not defined PY_CMD (
    where py >nul 2>&1
    if not errorlevel 1 set "PY_CMD=py -3"
)
if not defined PY_CMD (
    echo [ERROR] Python 3 not found.
    pause
    exit /b 1
)

set PYTHONUTF8=1
%PY_CMD% "%~dp0build_desktop.py"
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" (
    echo [ERROR] Build failed, exit code %RC%.
    pause
    exit /b %RC%
)
echo Build succeeded. See dist\ for the versioned exe.
pause
endlocal
