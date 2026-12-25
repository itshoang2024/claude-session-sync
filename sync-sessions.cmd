@echo off
REM Mirror Claude Code session lists across all signed-in accounts, then restart
REM Claude Desktop. Double-click this from Windows -- NOT from inside the app,
REM because the restart closes any session running there.
setlocal
set SCRIPT=%~dp0claude-session-sync.ps1

powershell -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT%" -Mode Sync -RestartApp
echo.
pause
