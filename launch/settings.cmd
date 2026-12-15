@echo off
setlocal
cd /d "%~dp0" || exit /b 1
chcp 65001 >nul
title Qwen4 - settings
if not exist "control\python\python.exe" (
    echo Missing Strata Control. Read SETUP.md in the repository root.
    pause
    exit /b 2
)
"control\python\python.exe" -B -X utf8 -u "tuning256.py"
set "rc=%errorlevel%"
pause
exit /b %rc%
