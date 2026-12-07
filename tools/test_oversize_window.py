# -*- coding: utf-8 -*-
"""验证第二步：把游戏窗口「尺寸」拉到超出屏幕宽度，看是否被系统/游戏限制，
以及 PrintWindow 能否完整抓到整条超宽窗口。

B 方案（multimon 副屏）需要窗口宽度 = 物理屏 5120 + 虚拟屏宽度，
整个窗口只有左半落在物理屏上，右半在屏幕外。
"""
import ctypes
import sys
import time

import mjpeg_server as m

user32 = ctypes.windll.user32


class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010

BASE = "C:/Users/41456/WorkBuddy/2026-12-04-08-10-55/repo/output/"


def rect_of(hwnd):
    rc = RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rc))
    return rc.left, rc.top, rc.right - rc.left, rc.bottom - rc.top


def grab_to(hwnd, win_w, win_h, path, tag):
    from PIL import Image
    g = m.WindowGrabber(hwnd, win_w, win_h)
    buf = g.grab()
    if not buf:
        print("  %s 抓取失败" % tag)
        return None
    im = Image.frombuffer("RGBA", (g.cw, g.ch), buf, "raw", "BGRA", 0, 1)
    rgb = im.convert("RGB")
    rgb.save(path)
    w, h = rgb.size
    # 分三段统计亮度：左(屏内) / 中(跨屏处) / 右(屏外)
    segs = []
    for i in range(3):
        box = (w * i // 3, 0, w * (i + 1) // 3, h)
        seg = rgb.crop(box)
        px = seg.getdata()
        vals = [(r * 299 + gg * 587 + b * 114) // 1000 for r, gg, b in px]
        segs.append((sum(vals) / len(vals), max(vals)))
    print("  %s size=%dx%d  三段亮度(mean/max): %s" % (
        tag, w, h,
        "  ".join("%.1f/%d" % s for s in segs)))
    return w, h, segs


def main():
    found = m.find_game_window()
    if not found:
        print("没找到游戏窗口")
        return 1
    hwnd, win_w, win_h = found
    ox, oy, ow, oh = rect_of(hwnd)
    print("游戏窗口 hwnd=%d 矩形=(%d,%d) %dx%d" % (hwnd, ox, oy, ow, oh))
    sw = user32.GetSystemMetrics(78)
    sh = user32.GetSystemMetrics(79)
    print("虚拟桌面 %dx%d" % (sw, sh))

    # 主屏右边界 + 虚拟屏宽度；GetSystemMetrics 受 DPI 虚拟化影响，直接用参数
    target_w = int(sys.argv[1]) if len(sys.argv) > 1 else 7040
    target_h = int(sys.argv[2]) if len(sys.argv) > 2 else 1080
    print("目标尺寸 %dx%d（超出屏幕 %d px）" % (target_w, target_h, target_w - sw))

    try:
        print("[1] 基准")
        grab_to(hwnd, win_w, win_h, BASE + "wide_base.png", "base")

        print("[2] SetWindowPos 到 (0,0) %dx%d" % (target_w, target_h))
        ok = user32.SetWindowPos(hwnd, 0, 0, 0, target_w, target_h,
                                 SWP_NOZORDER | SWP_NOACTIVATE)
        print("  SetWindowPos 返回", ok)
        time.sleep(3.0)
        cx, cy, cw, ch = rect_of(hwnd)
        print("  实际矩形 (%d,%d) %dx%d" % (cx, cy, cw, ch))
        if cw < target_w - 40:
            print("  !! 尺寸被限制，实际比目标窄 %d px" % (target_w - cw))

        print("[3] 抓取超宽窗口")
        grab_to(hwnd, cw, ch, BASE + "wide_grab.png", "wide")
    finally:
        print("[4] 恢复 (%d,%d) %dx%d" % (ox, oy, ow, oh))
        user32.SetWindowPos(hwnd, 0, ox, oy, ow, oh,
                            SWP_NOZORDER | SWP_NOACTIVATE)
        time.sleep(2.5)
        rx, ry, rw, rh = rect_of(hwnd)
        print("  已恢复 -> (%d,%d) %dx%d" % (rx, ry, rw, rh))
        grab_to(hwnd, rw, rh, BASE + "wide_restored.png", "restored")
    return 0


if __name__ == "__main__":
    sys.exit(main())
