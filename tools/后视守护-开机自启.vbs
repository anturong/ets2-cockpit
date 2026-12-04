' 欧卡中控 · 后视推流守护（无窗口开机自启）
' 放在 Windows 启动文件夹，登录时静默运行 rearview_guard.py
Set ws = CreateObject("WScript.Shell")
pyw = "C:\Users\41456\.workbuddy\binaries\python\versions\3.13.12\pythonw.exe"
script = "D:\RAID_NAS备份\x\欧卡中控\tools\rearview_guard.py"
ws.Run """" & pyw & """ """ & script & """", 0, False
