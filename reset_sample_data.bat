@echo off
rem ====================================================================
rem  Gym Management System - restore the SAMPLE DATA (deletes all data!)
rem ====================================================================
setlocal EnableExtensions
cd /d "%~dp0"
title Restore sample data
echo.
echo  This DELETES every member, subscription and payment in this program
echo  and creates fresh sample data (dates are relative to today).
echo  The test accounts are restored too: admin / staff / sara.staff.
echo.
if not exist "%~dp0.venv\Scripts\python.exe" (
    echo  [ERROR] Please double-click start.bat once first, so the program is installed.
    echo.
    pause
    exit /b 1
)
set /p ANSWER=" Type YES (capital letters) and press Enter to continue, or just press Enter to cancel: "
if not "%ANSWER%"=="YES" (
    echo.
    echo  Cancelled. Nothing was changed.
    echo.
    pause
    exit /b 0
)
echo.
"%~dp0.venv\Scripts\python.exe" scripts\seed_database.py --reset
if errorlevel 1 (
    echo.
    echo  [ERROR] The sample data could not be created. Close the program first if it is running, then try again.
    echo.
    pause
    exit /b 1
)
echo.
echo  Done. Start the program again with start.bat.
echo.
pause
endlocal
exit /b 0
