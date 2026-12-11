@echo off
call "%~dp0Start-Server.cmd" %*
exit /b %errorlevel%
