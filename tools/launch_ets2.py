# -*- coding: utf-8 -*-
"""激活 Steam 的 ETS2 启动选项对话框并发送回车确认。
游戏启动卡在 ShowLaunchOption，需要人工点一次“启动/Play”。
本脚本用 Win32 API 找到该窗口、置于前台并发送 Enter。
"""
import ctypes
import time
import sys

user32 = ctypes.windll.user32

WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
found = []

def enum_cb(hwnd, lparam):
    length = user32.GetWindowTextLengthW(hwnd)
    if length > 0:
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value
        pid = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        # 精确匹配 Steam 启动选项窗口，排除 "SimHub - Euro Truck Simulator 2"
        if title == "Euro Truck Simulator 2":
            found.append((hwnd, pid.value, title))
    return True

user32.EnumWindows(WNDENUMPROC(enum_cb), 0)
print("匹配窗口:", found)

if not found:
    print("未找到启动选项窗口，可能已经关闭")
    sys.exit(2)

hwnd, pid, title = found[0]
user32.ShowWindow(hwnd, 9)   # SW_RESTORE
user32.SetForegroundWindow(hwnd)
time.sleep(0.8)

# 发送 Enter（启动选项默认按钮）
user32.keybd_event(0x0D, 0, 0, 0)
time.sleep(0.05)
user32.keybd_event(0x0D, 0, 2, 0)
print("已向窗口 hwnd=%s pid=%s 发送 Enter" % (hwnd, pid))
