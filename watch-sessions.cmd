@echo off
REM Keep running in the background: every time Claude Desktop writes a session
REM index file, mirror it into the other account folders a few seconds later.
REM New conversations then show up for both accounts after the next app restart.
setlocal
set SCRIPT=%~dp0claude-session-sync.ps1

powershell -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT%" -Mode Watch
pause
