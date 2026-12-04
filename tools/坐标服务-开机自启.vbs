Set ws = CreateObject("WScript.Shell")
pyw = "C:\Users\41456\.workbuddy\binaries\python\versions\3.13.12\pythonw.exe"
script = "D:\RAID_NAS备份\x\欧卡中控\tools\telemetry_server.py"
ws.Run """" & pyw & """ """ & script & """ --port 8890", 0, False
