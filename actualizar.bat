@echo off
setlocal EnableExtensions
title TeleVault - Actualizador Oficial
color 0b
cd /d "%~dp0"

echo ========================================================
echo   TeleVault - Busqueda y Aplicacion de Actualizaciones
echo ========================================================
echo.

:: Solo se actualiza desde releases firmadas (Fase 2). Este script valida el
:: entorno antes de delegar en backend\updater.py y propaga su codigo de salida.
if not exist "backend\updater.py" goto :no_updater

set "PY=%~dp0.venv\Scripts\python.exe"
call :check_python "%PY%"
if not errorlevel 1 goto :run_updater
call :find_python
if not defined BASE_PY goto :no_python
set "PY=%BASE_PY%"

:run_updater
echo Usando Python: %PY%
%PY% backend\updater.py
set "RC=%ERRORLEVEL%"
echo.
if not "%RC%"=="0" echo [ERROR] El actualizador termino con codigo %RC%.
pause
exit /b %RC%

:no_updater
echo [ERROR] No se encuentra backend\updater.py. Ejecuta este archivo desde la
echo         carpeta de TeleVault o reinstala la aplicacion.
pause
exit /b 1

:no_python
echo [ERROR] No se ha encontrado un Python 3.10-3.13 que funcione.
echo         Ejecuta antes iniciar.bat o instala Python desde python.org.
pause
exit /b 1

:: Comprueba que el Python indicado existe y es 3.10-3.13
:check_python
if not exist %1 exit /b 1
%1 -c "import sys; sys.exit(0 if (3,10) <= sys.version_info[:2] < (3,14) else 1)" >nul 2>&1
exit /b %ERRORLEVEL%

:find_python
set "BASE_PY="
call :try_python "py -3"
call :try_python "python"
call :try_python "python3"
exit /b 0

:try_python
if defined BASE_PY exit /b 0
%~1 -c "import sys; sys.exit(0 if (3,10) <= sys.version_info[:2] < (3,14) else 1)" >nul 2>&1
if not errorlevel 1 set "BASE_PY=%~1"
exit /b 0
