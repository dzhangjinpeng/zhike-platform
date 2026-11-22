@echo off
title 知课 AI 实训平台（关闭此窗口即停止平台）
cd /d "%~dp0backend"

where python >nul 2>nul
if errorlevel 1 (
  echo.
  echo [!] 这台电脑还没有安装 Python。
  echo     请先安装 Python 3.10 或以上版本，安装时勾选 "Add python.exe to PATH"，然后重新双击本文件。
  echo     下载地址：https://www.python.org/downloads/
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo 第一次启动：正在准备运行环境，大约需要 1-3 分钟……
  python -m venv .venv || goto :fail
  ".venv\Scripts\python" -m pip install -q -r requirements.txt || ".venv\Scripts\python" -m pip install -q -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple || goto :fail
)

set "IP="
for /f "usebackq delims=" %%i in (`powershell -NoProfile -Command "Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notmatch '^(127|169\.254|198\.1[89])\.' -and (Get-NetAdapter -InterfaceIndex $_.InterfaceIndex -ErrorAction SilentlyContinue).InterfaceDescription -notmatch 'Virtual|Hyper-V|Tunnel|TAP|VPN|Wintun|WireGuard|VMware|Loopback' } | Select-Object -First 1 -ExpandProperty IPAddress"`) do set "IP=%%i"

echo.
echo ==============================================================
echo   知课 AI 实训平台已启动
echo   老师（本机）：  http://localhost:8000/
if defined IP echo   学生（机房其他电脑）：http://%IP%:8000/#s-class
echo   下课前请在「学情监控 - 本节课总结」导出成绩单。
echo   关闭此窗口即停止平台。
echo ==============================================================
echo.

start "" "http://localhost:8000/"
".venv\Scripts\python" -m uvicorn app.main:app --host 0.0.0.0 --port 8000
goto :eof

:fail
echo.
echo [!] 运行环境准备失败，请检查网络后重新双击本文件。
pause
exit /b 1
