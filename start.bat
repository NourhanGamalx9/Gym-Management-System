@echo off
rem ====================================================================
rem  Gym Management System - start script for Windows
rem  Double-click this file. It prepares everything and opens the browser.
rem ====================================================================
setlocal EnableExtensions
cd /d "%~dp0"
title Gym Management System
echo.
echo  ==========================================
echo    Gym Management System
echo  ==========================================
echo.

rem ---- 1. Find Python 3.10 or newer ------------------------------------
set "PY="
where py >nul 2>nul
if not errorlevel 1 (
    py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
    if not errorlevel 1 set "PY=py -3"
)
if not defined PY (
    where python >nul 2>nul
    if not errorlevel 1 (
        python -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
        if not errorlevel 1 set "PY=python"
    )
)
if not defined PY goto :no_python
echo [1/4] Python found.

rem ---- 2. Private Python environment (created once, inside this folder) --
set "VENV=%~dp0.venv"
set "VPY=%~dp0.venv\Scripts\python.exe"
if not exist "%VPY%" (
    echo [2/4] Creating the private Python environment - first start only, about one minute ...
    %PY% -m venv "%VENV%"
    if errorlevel 1 goto :venv_failed
) else (
    echo [2/4] Python environment found.
)

rem ---- 3. Required packages (internet is needed only the first time) ------
"%VPY%" -c "import flask, flask_login, werkzeug" >nul 2>nul
if errorlevel 1 (
    echo [3/4] Installing the required packages - needs internet this one time ...
    if exist "%~dp0wheels\*.whl" "%VPY%" -m pip install --no-index --find-links "%~dp0wheels" -r requirements.txt >nul 2>nul
    "%VPY%" -c "import flask, flask_login, werkzeug" >nul 2>nul
    if errorlevel 1 "%VPY%" -m pip install --disable-pip-version-check -r requirements.txt
    "%VPY%" -c "import flask, flask_login, werkzeug" >nul 2>nul
    if errorlevel 1 goto :pip_failed
) else (
    echo [3/4] Packages found.
)

rem ---- 4. Check everything, create the database if needed, then start ----
echo [4/4] Checking the database ...
"%VPY%" run.py --check
if errorlevel 1 goto :check_failed

echo.
echo  The program is starting. Your browser opens automatically.
echo  If it does not, open this address yourself:  http://127.0.0.1:5000
echo.
echo  Keep this window OPEN while you work.
echo  To stop the program, close this window.
echo.
"%VPY%" run.py --open-browser
if errorlevel 1 goto :server_failed
goto :done

:no_python
echo.
echo  [ERROR] Python 3.10 or newer was not found on this computer.
echo.
echo    1. Open  https://www.python.org/downloads/  and download Python for Windows.
echo    2. Run the installer and TICK the box "Add python.exe to PATH".
echo    3. Close this window and double-click start.bat again.
goto :fail

:venv_failed
echo.
echo  [ERROR] The private Python environment could not be created.
echo    Make sure this folder is not read-only and is not inside a protected location,
echo    for example copy it to your Desktop or to C:\GymSystem and try again.
goto :fail

:pip_failed
echo.
echo  [ERROR] The required packages could not be installed.
echo    - Check that this computer is connected to the internet, then double-click start.bat again.
echo    - If the internet is blocked here, see "Offline installation" in README.md.
goto :fail

:check_failed
echo.
echo  [ERROR] The check failed. Read the message above, then try again.
goto :fail

:server_failed
echo.
echo  [ERROR] The program stopped with an error. Read the message above.
echo    If it says that the port is already in use, the program is probably already open in another window.
goto :fail

:fail
echo.
pause
endlocal
exit /b 1

:done
endlocal
exit /b 0
