@echo off
setlocal
chcp 65001 >nul
title VietDub Studio — Local Web UI
cd /d "%~dp0"

set "PYTHON_EXE=%~dp0.venv\Scripts\python.exe"
set "PORT=8765"
set "URL=http://127.0.0.1:%PORT%"

if not exist "%PYTHON_EXE%" (
    echo [LOI] Khong tim thay moi truong ao: %PYTHON_EXE%
    echo Hay tao .venv va cai dat thu vien truoc khi chay.
    pause
    exit /b 1
)

"%PYTHON_EXE%" -c "import socket, sys; s=socket.socket(); s.settimeout(0.4); rc=s.connect_ex(('127.0.0.1', %PORT%)); s.close(); sys.exit(0 if rc==0 else 1)" >nul 2>&1
if %ERRORLEVEL%==0 (
    echo VietDub Studio dang chay san tai %URL% — dang mo trinh duyet...
    start "" "%URL%"
    timeout /t 2 >nul
    exit /b 0
)

echo ==================================================
echo   VietDub Studio — Local AI Dubbing Web UI
echo   Dia chi: %URL%
echo   Nhan Ctrl+C hoac dong cua so nay de dung server.
echo ==================================================
echo.

"%PYTHON_EXE%" -m dub web --host 127.0.0.1 --port %PORT%
if errorlevel 1 (
    echo.
    echo [LOI] VietDub Studio da dung voi ma loi %ERRORLEVEL%.
    pause
)
