@echo off
chcp 65001 >nul
setlocal

set "PROJ=D:\RAID_NAS备份\x\欧卡中控"
set "TOOLS=%PROJ%\tools"
set "PY=C:\Users\41456\.workbuddy\binaries\python\versions\3.13.12\python.exe"
set "OUT=%PROJ%\release\ets2-cockpit"

echo ============================================================
echo  欧卡中控 PC 宿主打包（PyInstaller onedir）
echo ============================================================

if exist "%OUT%" rd /s /q "%OUT%"
if exist "%TOOLS%\build" rd /s /q "%TOOLS%\build"
if exist "%TOOLS%\gateway.spec" del /q "%TOOLS%\gateway.spec"

echo [1/4] PyInstaller 打包...
cd /d "%TOOLS%"
"%PY%" -m PyInstaller --noconfirm --onedir --windowed --name ets2-cockpit ^
  --hidden-import interception_key ^
  --hidden-import ets2_keymap ^
  --collect-all interception_key ^
  --distpath "%PROJ%\release\_dist" ^
  --workpath "%TOOLS%\build" ^
  gateway.py
if errorlevel 1 goto :err

echo [2/4] 整理目录...
mkdir "%OUT%\data" 2>nul
mkdir "%OUT%\data\runtime" 2>nul
xcopy /E /I /Y "%PROJ%\release\_dist\ets2-cockpit\*" "%OUT%\" >nul

echo [3/4] 复制运行时资源...
xcopy /E /I /Y "%TOOLS%\interception" "%OUT%\data\interception\" >nul
if exist "D:\pyvideotrans\ffmpeg\ffmpeg.exe" copy /Y "D:\pyvideotrans\ffmpeg\ffmpeg.exe" "%OUT%\data\runtime\ffmpeg.exe" >nul
if exist "%TOOLS%\tilecache" xcopy /E /I /Y "%TOOLS%\tilecache" "%OUT%\data\tilecache\" >nul

echo [4/4] 写启动说明...
> "%OUT%\启动_欧卡中控.bat" echo @echo off
>> "%OUT%\启动_欧卡中控.bat" echo chcp 65001 ^>nul
>> "%OUT%\启动_欧卡中控.bat" echo cd /d "%%~dp0"
>> "%OUT%\启动_欧卡中控.bat" echo start "" "%%~dp0ets2-cockpit.exe"
>> "%OUT%\启动_欧卡中控.bat" echo echo 欧卡中控已启动，状态端点 http://127.0.0.1:8890/status
>> "%OUT%\启动_欧卡中控.bat" echo timeout /t 3 ^>nul

echo.
echo 完成：%OUT%
echo.
dir "%OUT%" /B
goto :end

:err
echo 打包失败
exit /b 1

:end
