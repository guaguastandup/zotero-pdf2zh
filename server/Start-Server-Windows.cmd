@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul
if not exist "%~dp0Start-Server.cmd" (
    echo 请先完整解压 server.zip。 Extract all of server.zip before starting the Server.
    pause
    exit /b 1
)
rem Chain directly so CALL does not expand percent signs in the path a second time.
"%~dp0Start-Server.cmd" %*
