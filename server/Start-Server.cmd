@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul
pushd "%~dp0" || goto :folder_error
if not exist "server.py" goto :folder_error
if not exist "requirements.txt" goto :folder_error

set "PYTHONUTF8=1"
set "PATH=%PATH%;%USERPROFILE%\.local\bin;%CD%\.launcher-tools"
where uv.exe >nul 2>nul
if not errorlevel 1 goto :start
echo 首次启动：正在从 astral.sh 下载 uv 到本目录的 .launcher-tools。
set "UV_UNMANAGED_INSTALL=%CD%\.launcher-tools"
powershell.exe -NoProfile -Command "$ErrorActionPreference='Stop'; Invoke-Expression (Invoke-RestMethod 'https://astral.sh/uv/install.ps1')"
if errorlevel 1 goto :install_error
where uv.exe >nul 2>nul || goto :install_error

:start
echo 正在准备 Python 3.12 和 Server 依赖。翻译时请保持此终端打开。
uv.exe run --no-project --python 3.12 --with-requirements requirements.txt server.py --reuse-running --update-mode=notify %*
set "result=%errorlevel%"
popd
pause
exit /b %result%

:folder_error
echo 请先完整解压 server.zip，启动文件应与 server.py、requirements.txt 位于同一个文件夹。
pause
exit /b 1

:install_error
echo uv 安装失败。请检查网络和目录写权限，或先按 README 安装 uv 再重试。
popd
pause
exit /b 1
