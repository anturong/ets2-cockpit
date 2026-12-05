# -*- coding: utf-8 -*-
"""逐个测试 ETS2 相机键 cam1-cam8，每切换一次截一张图，用于确认视角映射。"""
import ctypes
import sys
import time

u = ctypes.windll.user32
sys.path.insert(0, "D:/RAID_NAS备份/x/欧卡中控/tools")
import key_server as ks
from PIL import ImageGrab

HWND = 1182134


def main():
    ks.init_backend()
    vks = {1: 0x31, 2: 0x32, 3: 0x33, 4: 0x34, 5: 0x35, 6: 0x36, 7: 0x37, 8: 0x38}
    for n, vk in vks.items():
        ks.KEYS["c%d" % n] = (vk, False)

    u.ShowWindow(HWND, 9)
    u.SetForegroundWindow(HWND)
    time.sleep(0.5)

    for n in range(1, 9):
        u.SetForegroundWindow(HWND)
        ks.press("c%d" % n)
        time.sleep(0.08)
        ks.release("c%d" % n)
        time.sleep(1.2)   # 等画面稳定
        img = ImageGrab.grab()
        img.save("C:/Users/41456/Desktop/cam%d.png" % n)
        print("cam%d saved %s" % (n, img.size), flush=True)


if __name__ == "__main__":
    main()
