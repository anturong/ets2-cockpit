# -*- coding: utf-8 -*-
"""通过点击标题栏物理激活 Steam 启动选项窗口，再发送回车确认。"""
import ctypes
import time
import sys

user32 = ctypes.windll.user32
hwnd = int(sys.argv[1]) if len(sys.argv) > 1 else 1578236

class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

r = RECT()
user32.GetWindowRect(hwnd, ctypes.byref(r))
print("窗口矩形:", r.left, r.top, r.right, r.bottom)
cx, cy = (r.left + r.right) // 2, r.top + 15
print("点击标题栏:", cx, cy)

# 移动鼠标并点击标题栏激活窗口
user32.SetCursorPos(cx, cy)
user32.mouse_event(0x0002, 0, 0, 0, 0)  # LEFTDOWN
time.sleep(0.1)
user32.mouse_event(0x0004, 0, 0, 0, 0)  # LEFTUP
time.sleep(0.5)
print("激活后前台窗口:", user32.GetForegroundWindow(), "目标:", hwnd)

# 发送 Enter
user32.keybd_event(0x0D, 0, 0, 0)
time.sleep(0.05)
user32.keybd_event(0x0D, 0, 2, 0)
print("已发送 Enter")
