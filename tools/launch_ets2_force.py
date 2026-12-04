# -*- coding: utf-8 -*-
"""强激活 Steam 启动选项窗口并发送回车（AttachThreadInput + ALT 技巧）。"""
import ctypes
import time
import sys

u = ctypes.windll.user32
k = ctypes.windll.kernel32
hwnd = int(sys.argv[1]) if len(sys.argv) > 1 else 2560722

target_thread = u.GetWindowThreadProcessId(hwnd, None)
fg = u.GetForegroundWindow()
fg_thread = u.GetWindowThreadProcessId(fg, None) if fg else 0
cur = k.GetCurrentThreadId()
print("target_thread=%s fg=%s fg_thread=%s cur=%s" % (target_thread, fg, fg_thread, cur))

attached = []
if fg_thread and fg_thread != cur:
    u.AttachThreadInput(cur, fg_thread, True); attached.append(fg_thread)
if target_thread and target_thread != cur:
    u.AttachThreadInput(cur, target_thread, True); attached.append(target_thread)

# ALT 键轻敲，解除 Windows 前台锁定
u.keybd_event(0x12, 0, 0, 0)
u.keybd_event(0x12, 0, 2, 0)
time.sleep(0.2)

u.ShowWindow(hwnd, 9)
u.BringWindowToTop(hwnd)
ok = u.SetForegroundWindow(hwnd)
time.sleep(0.5)
print("SetForegroundWindow=%s foreground=%s target=%s" % (ok, u.GetForegroundWindow(), hwnd))

u.keybd_event(0x0D, 0, 0, 0)
time.sleep(0.05)
u.keybd_event(0x0D, 0, 2, 0)
print("已发送 Enter")

for t in attached:
    u.AttachThreadInput(cur, t, False)
