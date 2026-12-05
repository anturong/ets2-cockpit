@echo off
chcp 65001 >nul
cd /d "%~dp0tools"
"C:\Users\41456\.workbuddy\binaries\python\versions\3.13.12\python.exe" start_all.py %*
echo.
pause
