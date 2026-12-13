@echo off
setlocal EnableExtensions
set "TELEVAULT_MANAGED_BY_BAT=1"
title TeleVault - Telegram Uploader
color 0a
cd /d "%~dp0"

echo ========================================================
echo   TeleVault - Telegram Uploader
echo ========================================================

set "PY=%~dp0.venv\Scripts\python.exe"

:: 1) Entorno virtual. Se comprueba que FUNCIONA de verdad: si apunta a un Python que ya
::    no existe (se desinstalo, se movio o se actualizo) se borra y se vuelve a crear.
::    (Se usan etiquetas y no bloques con parentesis: dentro de un bloque, las variables
::    se sustituyen antes de ejecutarlo y quedarian vacias.)
if not exist "%PY%" goto :make_venv
"%PY%" -c "import sys" >nul 2>&1
if errorlevel 1 goto :make_venv
goto :venv_ready

:make_venv
if exist ".venv" echo El entorno virtual esta danado o apunta a un Python que ya no existe. Se recreara...
if exist ".venv" rmdir /s /q ".venv"
call :find_python
if not defined BASE_PY goto :no_python
echo Creando entorno virtual con: %BASE_PY%
%BASE_PY% -m venv .venv
"%PY%" -c "import sys" >nul 2>&1
if errorlevel 1 goto :venv_failed
goto :venv_ready

:no_python
echo [ERROR] No se ha encontrado un Python 3.10 o superior que funcione.
echo         Instala Python desde https://www.python.org/downloads/ y vuelve a abrir este archivo.
pause
exit /b 1

:venv_failed
echo [ERROR] No se pudo crear un entorno virtual que funcione.
echo         Prueba a reinstalar Python y vuelve a abrir este archivo.
pause
exit /b 1

:venv_ready
"%PY%" --version
echo.

:: 2) Dependencias: requirements.lock esta VERSIONADO con versiones exactas y
::    hashes. tools\check_lock.py verifica que el lock corresponde al
::    requirements.txt actual (hash en su cabecera):
::      0 = al dia  -> instalar desde el lock con --require-hashes
::      1 = sin lock / 2 = desactualizado -> instalar requirements.txt y avisar
::    Nunca se genera ni se sobrescribe el lock en local: regenerarlo es tarea
::    de desarrollo (ver docs\DESARROLLO.md), para que todos instalen lo mismo.
"%PY%" tools\check_lock.py >nul 2>&1
if errorlevel 2 goto :lock_stale
if errorlevel 1 goto :lock_missing
goto :install_lock

:install_lock
"%PY%" -m pip install --require-hashes -r requirements.lock --disable-pip-version-check -q
if errorlevel 1 goto :deps_failed
goto :deps_done

:lock_stale
echo [AVISO] requirements.lock esta desactualizado respecto a requirements.txt.
echo         Se instalan los rangos de requirements.txt. Regenera el lock
echo         siguiendo docs\DESARROLLO.md antes de publicar una release.
goto :install_requirements

:lock_missing
echo [AVISO] No existe requirements.lock. Se instalan los rangos de requirements.txt.
goto :install_requirements

:install_requirements
"%PY%" -m pip install -r requirements.txt --disable-pip-version-check -q
if errorlevel 1 goto :deps_failed
goto :deps_done

:deps_failed
echo [ERROR] No se pudieron instalar las dependencias.
echo         Causas posibles: sin conexion, version de Python no soportada
echo         (se necesita 3.10-3.13), lock desactualizado o disco lleno.
echo         Revisa el mensaje de pip ejecutando:  "%PY%" -m pip install -r requirements.lock
pause
exit /b 1

:deps_done

:: 3) cryptg (opcional): acelera el cifrado. Si falla, se recuerda para no reintentarlo cada vez
if exist ".venv\cryptg_failed" goto :start_server
"%PY%" -c "import cryptg" >nul 2>&1
if not errorlevel 1 goto :start_server
echo Instalando cryptg (acelera el cifrado)...
"%PY%" -m pip install -r requirements-optional.txt --disable-pip-version-check -q
if not errorlevel 1 goto :start_server
echo [AVISO] cryptg no esta disponible para esta version de Python. Se continua sin el.
echo fallo> ".venv\cryptg_failed"

:: 4) Arranque (un solo servidor: interfaz + API, solo accesible desde este equipo)
:start_server
echo.
echo Abre en tu navegador:  http://127.0.0.1:3000
echo Cierra esta ventana o pulsa Ctrl+C para detener.
echo.

:run_loop
"%PY%" backend\main.py

if exist ".restart_televault" (
    del /f /q ".restart_televault" >nul 2>&1
    echo.
    echo ========================================================
    echo   Reiniciando TeleVault tras actualizacion...
    echo ========================================================
    echo.
    timeout /t 2 >nul
    goto :run_loop
)

pause
exit /b 0

:: ---------------------------------------------------------------------------
:: Busca un Python que funcione de verdad (no basta con que el comando exista)
:: ---------------------------------------------------------------------------
:find_python
set "BASE_PY="
call :try_python "py -3"
call :try_python "python"
call :try_python "python3"
exit /b 0

:try_python
if defined BASE_PY exit /b 0
%~1 -c "import sys; sys.exit(0 if sys.version_info[:2] >= (3, 10) else 1)" >nul 2>&1
if not errorlevel 1 set "BASE_PY=%~1"
exit /b 0