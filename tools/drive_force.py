# -*- coding: utf-8 -*-
"""强力驾驶：每 100ms 强制 SetForegroundWindow + 按键，确保注入生效。
用法: pythonw drive_force.py <key> <seconds>
key: throttle/brake/left/right/throttle_left/throttle_right/brake_left/brake_right
"""
import ctypes
import json
import os
import sys
import time
import urllib.request

from test_config import telemetry_url

u = ctypes.windll.user32
BASE = "D:/RAID_NAS备份/x/欧卡中控/tools"
HWND = 1182134
RESULT = os.path.join(BASE, "_force_result.txt")

KEYS = {
    "throttle": [(0x57, False)],
    "brake":    [(0x53, False)],
    "left":     [(0x41, False)],
    "right":    [(0x44, False)],
    "throttle_left":  [(0x57, False), (0x41, False)],
    "throttle_right": [(0x57, False), (0x44, False)],
    "brake_left":     [(0x53, False), (0x41, False)],
    "brake_right":    [(0x53, False), (0x44, False)],
}


def snap():
    with urllib.request.urlopen(telemetry_url(), timeout=3) as r:
        d = json.load(r)
    return "spd=%7.2f gear=%3s x=%9.2f z=%9.2f rotY=%.4f" % (
        d["speed_kmh"], d["gear"], d["coordinateX"], d["coordinateZ"], d["rotationY"])


def main():
    action = sys.argv[1] if len(sys.argv) > 1 else "throttle"
    seconds = float(sys.argv[2]) if len(sys.argv) > 2 else 5.0
    sys.path.insert(0, BASE)
    import key_server as ks
    backend = ks.init_backend()

    pairs = KEYS.get(action)
    if not pairs:
        open(RESULT, "w").write("unknown action")
        return

    names = []
    for i, (vk, ext) in enumerate(pairs):
        nm = "k%d" % i
        ks.KEYS[nm] = (vk, ext)
        names.append(nm)

    lines = ["后端=%s 动作=%s" % (backend, action), "前: " + snap()]
    u.ShowWindow(HWND, 9)
    u.SetForegroundWindow(HWND)
    time.sleep(0.3)

    for nm in names:
        ks.press(nm)
    try:
        t0 = time.time()
        while time.time() - t0 < seconds:
            # 每 100ms 强制抢焦点
            u.SetForegroundWindow(HWND)
            u.BringWindowToTop(HWND)
            time.sleep(0.1)
        lines.append("后: " + snap())
    finally:
        for nm in names:
            ks.release(nm)

    open(RESULT, "w", encoding="utf-8").write("\n".join(lines))


if __name__ == "__main__":
    main()
