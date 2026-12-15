@echo off
setlocal
cd /d "%~dp0" || exit /b 1
chcp 65001 >nul
title Qwen4 - heretic-local
if not exist "control\python\python.exe" (
    echo Missing Strata Control. Read SETUP.md in the repository root.
    pause
    exit /b 2
)
"control\python\python.exe" -B -X utf8 -u "heretic_local.py" --context 262144 --no-browser
set "rc=%errorlevel%"
if not "%rc%"=="0" pause
exit /b %rc%
