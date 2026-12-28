@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul 2>&1
pushd "%~dp0" || goto :folder_error

set "OMNI_NONINTERACTIVE="
if defined CI set "OMNI_NONINTERACTIVE=1"
if defined GITHUB_ACTIONS set "OMNI_NONINTERACTIVE=1"
if defined TF_BUILD set "OMNI_NONINTERACTIVE=1"
if defined OMNI_NO_PAUSE set "OMNI_NONINTERACTIVE=1"
:parse_args
if "%~1"=="" goto :args_done
if /i "%~1"=="--no-pause" set "OMNI_NONINTERACTIVE=1"
if /i "%~1"=="--non-interactive" set "OMNI_NONINTERACTIVE=1"
shift
goto :parse_args
:args_done

set "PYTHONUTF8=1"
set "PYTHONHOME="
set "PYTHONPATH="
set "PYTHONNOUSERSITE=1"
set "OMNI_PY="
set "OMNI_UV="
set "PATH=%PATH%;%USERPROFILE%\.local\bin;%CD%\.launcher-tools"

for %%P in ("zotero-pdf2zh-next-venv\Scripts\python.exe" ".venv\Scripts\python.exe" "..\.venv\Scripts\python.exe") do (
    if exist "%%~fP" call :try_system_py "%%~fP"
    if defined OMNI_PY goto :run_py
)
for /f "delims=" %%F in ('where python.exe 2^>nul') do (
    call :try_system_py "%%~F"
    if defined OMNI_PY goto :run_py
)
for %%I in (uv.exe) do set "OMNI_UV=%%~$PATH:I"
if defined OMNI_UV goto :run_uv
goto :fallback_where

:run_py
echo 正在检查 Windows 本机 TeX 环境、补齐中文宏包并预热字体缓存（首次运行可能需要 10-30 秒）...
"%OMNI_PY%" -E -s -X utf8 -c "import os, sys; sys.path.insert(0, os.getcwd()); from omni_paper.runtime import _prepare_windows_cli; raise SystemExit(_prepare_windows_cli())"
set "OMNI_RC=%errorlevel%"
if "%OMNI_RC%"=="0" goto :ready_native
if "%OMNI_RC%"=="2" goto :no_native_tex
goto :failed

:run_uv
echo 正在通过托管 Python 检查 Windows 本机 TeX 环境、补齐中文宏包并预热字体缓存（首次运行可能需要 10-30 秒）...
"%OMNI_UV%" run --offline --isolated --no-project --python 3.12 python -E -s -X utf8 -c "import sys" >nul 2>&1
if "%errorlevel%"=="0" goto :run_uv_offline
"%OMNI_UV%" run --isolated --no-project --python 3.12 python -E -s -X utf8 -c "import os, sys; sys.path.insert(0, os.getcwd()); from omni_paper.runtime import _prepare_windows_cli; raise SystemExit(_prepare_windows_cli())"
set "OMNI_RC=%errorlevel%"
goto :check_uv_rc
:run_uv_offline
"%OMNI_UV%" run --offline --isolated --no-project --python 3.12 python -E -s -X utf8 -c "import os, sys; sys.path.insert(0, os.getcwd()); from omni_paper.runtime import _prepare_windows_cli; raise SystemExit(_prepare_windows_cli())"
set "OMNI_RC=%errorlevel%"
:check_uv_rc
if "%OMNI_RC%"=="0" goto :ready_native
if "%OMNI_RC%"=="2" goto :no_native_tex
goto :failed

:ready_native
echo Native Windows TeX verified and isolated via Job Object. 已验证本机 TeX 环境，可直接返回 Zotero 使用！
goto :succeed

:fallback_where
where xelatex.exe >nul 2>&1 && where xdvipdfmx.exe >nul 2>&1
if "%errorlevel%"=="0" goto :ready_where
goto :no_native_tex
:ready_where
echo Native Windows XeLaTeX detected. 已检测到 Windows 本机 XeLaTeX 环境，可直接返回 Zotero 使用！
goto :succeed

:no_native_tex
echo 未检测到 Windows 本机 TeX Live 或 MiKTeX。
echo 推荐直接安装本机 TeX Live / MiKTeX（无需 Docker 或 WSL），也可复用已有 WSL 或可选 Docker 后备。
where wsl.exe >nul 2>&1
if errorlevel 1 goto :optional
call :check_wsl
if "%errorlevel%"=="0" goto :ready_wsl
if defined OMNI_NONINTERACTIVE goto :failed
wsl.exe --exec /bin/sh -c "command -v apt-get" >nul 2>&1
if errorlevel 1 goto :optional
echo 可在现有 WSL 发行版中安装本地 TeX、中文字体及 bubblewrap（可能需要数 GB）。
choice /C YN /M "Install local TeX in WSL with apt?"
if not "%errorlevel%"=="1" goto :optional
wsl.exe --exec /bin/sh -c "sudo apt-get update && sudo apt-get install --no-install-recommends texlive-xetex texlive-lang-chinese texlive-latex-extra texlive-science texlive-fonts-recommended texlive-bibtex-extra biber ghostscript bubblewrap"
call :check_wsl
if errorlevel 1 goto :failed
:ready_wsl
echo WSL TeX Live + bubblewrap detected. 已找到 WSL 排版工具。
goto :succeed

:optional
if defined OMNI_NONINTERACTIVE goto :failed
choice /C YN /M "Build optional Docker fallback image (several GB)?"
if "%errorlevel%"=="2" goto :exit_cancelled
if not "%errorlevel%"=="1" goto :failed
set "endpoint="
for /f "delims=" %%H in ('docker context inspect --format "{{.Endpoints.docker.Host}}" 2^>nul') do set "endpoint=%%H"
if not defined DOCKER_CONTEXT if defined DOCKER_HOST set "endpoint=%DOCKER_HOST%"
if not defined endpoint goto :missing
if /i not "%endpoint:~0,17%"=="npipe:////./pipe/" goto :missing
set "ostype="
for /f "delims=" %%O in ('docker --host "%endpoint%" info --format "{{.OSType}}" 2^>nul') do set "ostype=%%O"
if /i not "%ostype%"=="linux" goto :missing
echo One-time TeX download, several GB. 首次下载需要数 GB 空间。
docker --host "%endpoint%" build -t omni-paper-tex:1 - < "%~dp0omni_paper\Dockerfile"
if errorlevel 1 goto :failed
echo Omni Paper is ready. 已准备好，可返回 Zotero。
goto :succeed

:missing
echo Start Docker Desktop in Linux containers mode, or install native TeX Live / MiKTeX. 请安装本机 TeX Live / MiKTeX，或启动 Docker Desktop。
:failed
echo Setup failed. Check TeX Live / MiKTeX, network and disk space. 请检查本机 TeX 环境、网络和磁盘空间。
popd
call :maybe_pause
exit /b 1

:folder_error
echo Setup failed: unable to enter script directory. 无法进入脚本所在目录。
call :maybe_pause
exit /b 1

:exit_cancelled
popd
exit /b 0

:succeed
popd
call :maybe_pause
exit /b 0

:maybe_pause
if not defined OMNI_NONINTERACTIVE pause
exit /b 0

:check_wsl
wsl.exe --exec /bin/sh -c "command -v xelatex && command -v xdvipdfmx && command -v bwrap && kpsewhich xeCJK.sty" >nul 2>&1
exit /b %errorlevel%

:try_system_py
set "CAND_PY=%~1"
if not defined CAND_PY exit /b 1
if /i not "%CAND_PY:WindowsApps=%"=="%CAND_PY%" exit /b 1
"%CAND_PY%" -E -s -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
if errorlevel 1 exit /b 1
set "OMNI_PY=%CAND_PY%"
exit /b 0
