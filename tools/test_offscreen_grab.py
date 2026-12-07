# -*- coding: utf-8 -*-
"""验证 PrintWindow 能否抓到「超出屏幕边界」的窗口区域。

背景：multimon 副屏方案要求游戏窗口横跨到物理屏之外（虚拟显示器区域），
若 PrintWindow 对屏幕外区域返回黑屏，该方案不可行。

做法：把游戏窗口整体平移到屏幕右边缘之外，抓整窗，看屏幕外那部分是否有画面。
测完立即恢复原位置。不修改窗口尺寸、不碰游戏内容。
"""
import ctypes
import sys
import time

import mjpeg_server as m

user32 = ctypes.windll.user32


class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


SWP_NOSIZE = 0x0001
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010


def rect_of(hwnd):
    rc = RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rc))
    return rc.left, rc.top, rc.right - rc.left, rc.bottom - rc.top


def shot(hwnd, win_w, win_h, path):
    g = m.WindowGrabber(hwnd, win_w, win_h)
    buf = g.grab()
    if not buf:
        print("  抓取失败（PrintWindow 返回 0）")
        return None
    from PIL import Image
    im = Image.frombuffer("RGBA", (g.cw, g.ch), buf, "raw", "BGRA", 0, 1)
    im.convert("RGB").save(path)
    # 统计右半区域亮度，判断是否全黑
    rgb = im.convert("RGB")
    w, h = rgb.size
    right = rgb.crop((w // 2, 0, w, h))
    px = list(right.getdata())
    mean = sum((r * 299 + g_ * 587 + b * 114) // 1000 for r, g_, b in px) / len(px)
    mx = max((r * 299 + g_ * 587 + b * 114) // 1000 for r, g_, b in px)
    print("  saved %s  size=%dx%d  右半亮度 mean=%.1f max=%d" % (path, w, h, mean, mx))
    return mean, mx


def main():
    found = m.find_game_window()
    if not found:
        print("没找到游戏窗口")
        return 1
    hwnd, win_w, win_h = found
    ox, oy, ow, oh = rect_of(hwnd)
    print("游戏窗口 hwnd=%d 矩形=(%d,%d) %dx%d" % (hwnd, ox, oy, ow, oh))

    screen_w = user32.GetSystemMetrics(78)  # SM_CXVIRTUALSCREEN
    screen_h = user32.GetSystemMetrics(79)
    print("虚拟桌面 %dx%d" % (screen_w, screen_h))

    base = "C:/Users/41456/WorkBuddy/2026-12-04-08-10-55/repo/output/"
    try:
        print("[1] 基准抓取（窗口在屏幕内）")
        shot(hwnd, win_w, win_h, base + "offscreen_base.png")

        # 平移到屏幕右边缘之外：左边界贴近屏幕右沿，大部分区域落在屏幕外
        new_x = screen_w - 120
        print("[2] 移动窗口到 x=%d（右侧 %d px 落在屏幕外）"
              % (new_x, new_x + ow - screen_w))
        user32.SetWindowPos(hwnd, 0, new_x, oy, 0, 0,
                            SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE)
        time.sleep(2.0)
        cx, cy, cw, ch = rect_of(hwnd)
        print("  实际位置 (%d,%d) %dx%d" % (cx, cy, cw, ch))
        if cx != new_x:
            print("  警告：窗口位置未被接受，游戏可能锁定了窗口")

        print("[3] 抓取屏幕外部分")
        shot(hwnd, win_w, win_h, base + "offscreen_moved.png")
    finally:
        print("[4] 恢复原位置 (%d,%d)" % (ox, oy))
        user32.SetWindowPos(hwnd, 0, ox, oy, 0, 0,
                            SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE)
        time.sleep(1.5)
        rx, ry, rw, rh = rect_of(hwnd)
        print("  已恢复 -> (%d,%d) %dx%d" % (rx, ry, rw, rh))
        shot(hwnd, win_w, win_h, base + "offscreen_restored.png")
    return 0


if __name__ == "__main__":
    sys.exit(main())
