@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul
pushd "%~dp0" || goto :folder_error
if not exist "server.py" goto :folder_error
if not exist "requirements.txt" goto :folder_error

set "PYTHONUTF8=1"
rem Keep global Python/Conda import paths out of the uv-managed runtime.
set "PYTHONHOME="
set "PYTHONPATH="
set "PYTHONNOUSERSITE=1"
set "PATH=%PATH%;%USERPROFILE%\.local\bin;%CD%\.launcher-tools"
where uv.exe >nul 2>nul
if not errorlevel 1 goto :start
echo 首次启动：正在从 astral.sh 下载 uv 到本目录的 .launcher-tools。
set "UV_UNMANAGED_INSTALL=%CD%\.launcher-tools"
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; Invoke-Expression (Invoke-RestMethod 'https://astral.sh/uv/install.ps1')"
if not errorlevel 1 goto :uv_ready
echo 从 astral.sh 安装 uv 失败，改用国内备用镜像 uv.agentsmirror.com。
set "UV_INSTALLER_GHE_BASE_URL=https://uv.agentsmirror.com/github"
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; Invoke-Expression (Invoke-RestMethod 'https://uv.agentsmirror.com/github/astral-sh/uv/releases/download/latest/uv-installer.ps1')"
if errorlevel 1 goto :install_error
:uv_ready
where uv.exe >nul 2>nul || goto :install_error

:start
echo 正在准备 Python 3.12 和 Server 依赖。翻译时请保持此终端打开。
if not defined UV_HTTP_TIMEOUT set "UV_HTTP_TIMEOUT=30"
if not defined UV_HTTP_RETRIES set "UV_HTTP_RETRIES=1"
call :prepare
if not errorlevel 1 goto :run_server
set "UV_DEFAULT_INDEX=https://pypi.tuna.tsinghua.edu.cn/simple"
echo 环境准备失败，自动尝试清华 PyPI 镜像。
call :prepare
if not errorlevel 1 goto :run_server
set "UV_DEFAULT_INDEX=https://mirrors.ustc.edu.cn/pypi/simple"
echo 环境准备失败，自动尝试中科大 PyPI 镜像。
call :prepare
if not errorlevel 1 goto :run_server
set "UV_DEFAULT_INDEX=https://pypi.org/simple"
echo 环境准备失败，自动尝试官方 PyPI 源。
call :prepare
if not errorlevel 1 goto :run_server
echo 自动换源后仍无法准备环境。请查看上方错误：Python 下载、代理或目录权限问题不能通过更换 PyPI 源解决。
set "result=1"
goto :finish

:prepare
uv.exe run --no-project --python 3.12 --with-requirements requirements.txt python -E -s -X utf8 -c "import flask, toml, pypdf, pymupdf, packaging; import sys; print('Server Python: ' + sys.executable)"
exit /b %errorlevel%

:run_server
uv.exe run --offline --no-project --python 3.12 --with-requirements requirements.txt python -E -s -X utf8 server.py --reuse-running --update-mode=notify %*
set "result=%errorlevel%"
:finish
popd
pause
exit /b %result%

:folder_error
echo 请先完整解压 server.zip，启动文件应与 server.py、requirements.txt 位于同一个文件夹。
pause
exit /b 1

:install_error
echo uv 安装失败。请查看上方错误，检查网络、目录写权限或组织的 PowerShell 策略；也可先按 README 安装 uv 再重试。
popd
pause
exit /b 1
