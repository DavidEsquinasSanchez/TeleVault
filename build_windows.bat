@echo off
setlocal EnableExtensions
title TeleVault - Construir paquete Windows autonomo
cd /d "%~dp0"
where py >nul 2>&1
if not errorlevel 1 (
    py -3 tools\build_windows.py
) else (
    python tools\build_windows.py
)
if errorlevel 1 (
    echo [ERROR] La construccion fallo. Revisa el mensaje anterior.
    pause
    exit /b 1
)
echo.
echo Paquete listo en dist\TeleVault\TeleVault.exe
echo Comprime la carpeta dist\TeleVault para distribuirla sin Python ni Git.
pause
exit /b 0
