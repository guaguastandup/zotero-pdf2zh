@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul
pushd "%~dp0.." || exit /b 1
where uv.exe >nul 2>&1
if errorlevel 1 if exist ".launcher-tools\uv.exe" set "PATH=%CD%\.launcher-tools;%PATH%"
uv.exe run --isolated --no-project --python 3.12 --with-requirements requirements.txt python -E -s -X utf8 utils\uv_setup.py %*
set "result=%errorlevel%"
popd
exit /b %result%
