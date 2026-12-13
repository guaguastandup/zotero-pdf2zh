@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul
pushd "%~dp0" || goto :folder_error
if not exist "server.py" goto :missing_files
if not exist "requirements.txt" goto :missing_files

set "PYTHONUTF8=1"
rem Keep global Python/Conda import paths out of the uv-managed runtime.
set "PYTHONHOME="
set "PYTHONPATH="
set "PYTHONNOUSERSITE=1"
set "PATH=%PATH%;%USERPROFILE%\.local\bin;%CD%\.launcher-tools"
rem Search PATH only. The extracted folder may contain unrelated executables.
for %%I in (uv.exe) do set "launcher_uv=%%~$PATH:I"
if defined launcher_uv goto :start
echo 首次启动：正在从 astral.sh 下载 uv 到本目录的 .launcher-tools。 Downloading uv into .launcher-tools.
set "UV_UNMANAGED_INSTALL=%CD%\.launcher-tools"
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; Invoke-Expression (Invoke-RestMethod 'https://astral.sh/uv/install.ps1')"
if "%errorlevel%"=="0" if exist ".launcher-tools\uv.exe" goto :uv_ready
echo 从 astral.sh 安装 uv 失败，改用国内备用镜像 uv.agentsmirror.com。 uv download failed. Trying a mirror.
set "UV_INSTALLER_GHE_BASE_URL=https://uv.agentsmirror.com/github"
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; Invoke-Expression (Invoke-RestMethod 'https://uv.agentsmirror.com/github/astral-sh/uv/releases/download/latest/uv-installer.ps1')"
if not "%errorlevel%"=="0" goto :install_error
:uv_ready
set "launcher_uv=%CD%\.launcher-tools\uv.exe"
if not exist "%launcher_uv%" goto :install_error

:start
echo 正在准备 Python 3.12 和 Server 依赖。翻译时请保持此终端打开。 Preparing Python 3.12 and dependencies. Keep this window open.
if not defined UV_HTTP_TIMEOUT set "UV_HTTP_TIMEOUT=30"
if not defined UV_HTTP_RETRIES set "UV_HTTP_RETRIES=1"
call :prepare
if "%errorlevel%"=="0" goto :run_server
set "UV_DEFAULT_INDEX=https://pypi.tuna.tsinghua.edu.cn/simple"
echo 环境准备失败，自动尝试清华 PyPI 镜像。 Retrying with the Tsinghua PyPI mirror.
call :prepare
if "%errorlevel%"=="0" goto :run_server
set "UV_DEFAULT_INDEX=https://mirrors.ustc.edu.cn/pypi/simple"
echo 环境准备失败，自动尝试中科大 PyPI 镜像。 Retrying with the USTC PyPI mirror.
call :prepare
if "%errorlevel%"=="0" goto :run_server
set "UV_DEFAULT_INDEX=https://pypi.org/simple"
echo 环境准备失败，自动尝试官方 PyPI 源。 Retrying with PyPI.
call :prepare
if "%errorlevel%"=="0" goto :run_server
echo 自动换源后仍无法准备环境。请查看上方错误：Python 下载、代理或目录权限问题不能通过更换 PyPI 源解决。 Setup failed. Check the Python download, proxy and folder permissions.
set "result=1"
goto :finish

:prepare
"%launcher_uv%" run --isolated --no-project --python 3.12 --with-requirements requirements.txt python -E -s -X utf8 -c "import flask, toml, pypdf, pymupdf, packaging; import sys; print('Server Python: ' + sys.executable)"
exit /b %errorlevel%

:run_server
"%launcher_uv%" run --offline --isolated --no-project --python 3.12 --with-requirements requirements.txt python -E -s -X utf8 server.py --reuse-running --update-mode=notify %*
set "result=%errorlevel%"
:finish
popd
pause
exit /b %result%

:missing_files
popd
:folder_error
echo 请先完整解压 server.zip，启动文件应与 server.py、requirements.txt 位于同一个文件夹。 Extract all of server.zip. Keep the launcher beside server.py and requirements.txt.
pause
exit /b 1

:install_error
echo uv 安装失败。请查看上方错误，检查网络、目录写权限或组织的 PowerShell 策略；也可先按 README 安装 uv 再重试。 Check network access, folder permissions and PowerShell policy, or install uv as described in the README.
popd
pause
exit /b 1
