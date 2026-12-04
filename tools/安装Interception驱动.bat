@echo off
setlocal
title Interception Driver Install

net session >nul 2>&1
if errorlevel 1 goto needadmin

set "INSTDIR=%~dp0interception\Interception\command line installer"

echo.
echo ============================================================
echo   Installing Interception keyboard driver
echo ============================================================
echo   Installer dir: %INSTDIR%
echo.

if not exist "%INSTDIR%\install-interception.exe" goto nodir

pushd "%INSTDIR%"
echo [1/2] Running installer...
install-interception.exe /install
set RC=%errorlevel%
popd

echo.
echo [2/2] Installer exit code: %RC%
echo.

if exist "%SystemRoot%\System32\drivers\keyboard.sys" (
    echo   OK: keyboard.sys is in place.
) else (
    echo   WARNING: keyboard.sys NOT found.
)

echo.
echo ============================================================
echo   Done. Please RESTART the computer now.
echo   After restart, tell the assistant: installed and restarted
echo ============================================================
echo.
pause
exit /b 0

:needadmin
echo.
echo [ERROR] Administrator rights required.
echo Right-click this file and choose "Run as administrator".
echo.
pause
exit /b 1

:nodir
echo.
echo [ERROR] Installer not found at:
echo %INSTDIR%\install-interception.exe
echo.
pause
exit /b 1
