@echo off
setlocal EnableExtensions DisableDelayedExpansion
if not exist "%~dp0Start-Server.cmd" (
    echo Extract the entire new server.zip before updating.
    pause
    exit /b 1
)
"%~dp0Start-Server.cmd" --upgrade-from-package %*
