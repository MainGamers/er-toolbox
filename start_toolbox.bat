@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"

set "APP_VERSION="
for /f "tokens=3" %%A in ('findstr /C:"__version__" "%~dp0er_toolbox\__init__.py"') do set "APP_VERSION=%%~A"

set "EXE="
if defined APP_VERSION if exist "%~dp0dist\ERAchievementGuide-%APP_VERSION%.exe" (
    set "EXE=%~dp0dist\ERAchievementGuide-%APP_VERSION%.exe"
)
if not defined EXE (
    for /f "delims=" %%F in ('dir /b /o-d "%~dp0dist\ERAchievementGuide-*.exe" 2^>nul') do (
        if not defined EXE set "EXE=%~dp0dist\%%F"
    )
)

if defined EXE (
    echo %*| findstr /I /C:"--dump" /C:"--inspect" /C:"--restore" /C:"--help" /C:"-h" /C:"--version" >nul
    if not errorlevel 1 (
        "%EXE%" %*
        exit /b %ERRORLEVEL%
    )
    start "" "%EXE%" %*
    exit /b 0
)

set "PY_CMD="
where python >nul 2>&1
if not errorlevel 1 set "PY_CMD=python"
if not defined PY_CMD (
    where py >nul 2>&1
    if not errorlevel 1 set "PY_CMD=py -3"
)
if not defined PY_CMD (
    echo [ERROR] No desktop exe and no Python 3 found.
    pause
    exit /b 1
)
set PYTHONUTF8=1
%PY_CMD% "%~dp0er_achievement_toolbox.py" %*
if errorlevel 1 pause
endlocal
