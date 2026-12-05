# -*- coding: utf-8 -*-
"""
欧卡中控 · 按键注入服务（PC 端，DirectInput 兼容）
------------------------------------------------------------------
背景：ETS2 用 DirectInput 8 直接读硬件，keybd_event / PostMessage 无效。
      实测 SendInput + 扫描码(KEYEVENTF_SCANCODE) 对 ETS2 有效。
      本服务把按键注入从 SimHub 剥离，平板直接 HTTP 调用。

HTTP 接口（端口 8894）：
  GET|POST /key?k=light        按一下（按下+释放）
  GET|POST /key?k=light&hold=1 按住不放
  GET|POST /release?k=light    释放
  GET|POST /status             服务状态

按键名 → VK 码映射见 KEYS。扫描码由 MapVirtualKeyW 转换。
注意：游戏需在前台，SendInput 才会送到游戏。
"""
import ctypes
import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

u = ctypes.windll.user32
k = ctypes.windll.kernel32

BASE_DIR = os.environ.get("ETS2_DATA_DIR") or os.path.dirname(os.path.abspath(__file__))
ICT_DLL = os.path.join(BASE_DIR, "interception", "Interception", "library", "x64", "interception.dll")

# 注入后端：优先 Interception（驱动级，能发 OEM 符号键），失败回退 SendInput
_ICT = None
BACKEND = "sendinput"


def init_backend():
    """尝试启用 Interception；不可用时回退 SendInput。"""
    global _ICT, BACKEND
    try:
        from interception_key import Interception
        _ICT = Interception(ICT_DLL)
        BACKEND = "interception"
    except Exception as e:
        _ICT = None
        BACKEND = "sendinput"
        print("Interception 不可用（回退 SendInput）: %s" % e, flush=True)
    return BACKEND

PUL = ctypes.POINTER(ctypes.c_ulong)


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", ctypes.c_ushort), ("wScan", ctypes.c_ushort),
                ("dwFlags", ctypes.c_ulong), ("time", ctypes.c_ulong),
                ("dwExtraInfo", PUL)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long),
                ("mouseData", ctypes.c_ulong), ("dwFlags", ctypes.c_ulong),
                ("time", ctypes.c_ulong), ("dwExtraInfo", PUL)]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", ctypes.c_ulong), ("wParamL", ctypes.c_ushort),
                ("wParamH", ctypes.c_ushort)]


class INPUT(ctypes.Structure):
    class _I(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("hi", HARDWAREINPUT)]
    _anonymous_ = ("i",)
    _fields_ = [("type", ctypes.c_ulong), ("i", _I)]


KEYEVENTF_SCANCODE = 0x0008
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_EXTENDEDKEY = 0x0001

# 按键名 → (VK 码, 是否扩展键)
# 严格按 ETS2 默认键位（官方 controls 表）
KEYS = {
    "light":      (0x4C, False),   # L 灯光模式（大灯）
    "highbeam":   (0x4B, False),   # K 远光
    "hazard":     (0x46, False),   # F 危险报警
    "left":       (0xDB, False),   # [ 左转向（VK_OEM_4）
    "right":      (0xDD, False),   # ] 右转向（VK_OEM_6）
    "wiper":      (0x50, False),   # P 雨刷
    "horn":       (0x48, False),   # H 喇叭
    "airhorn":    (0x4E, False),   # N 气喇叭
    "ret_up":     (0xBA, False),   # ; 缓速器+（VK_OEM_1）
    "ret_down":   (0xDE, False),   # ' 缓速器-（VK_OEM_7）
    "handbrake":  (0x20, False),   # Space 手刹
    "ignition":   (0x45, False),   # E 引擎启停
    "beacon":     (0x4F, False),   # O 警示灯
    "enginebrake":(0x42, False),   # B 发动机制动
    "cruise":     (0x43, False),   # C 定速巡航
    "map":        (0x4D, False),   # M 地图
    "enter":      (0x0D, False),
    "esc":        (0x1B, False),
    "up":         (0x26, True),
    "down":       (0x28, True),
    "leftarrow":  (0x25, True),
    "rightarrow": (0x27, True),
    # 相机视角（数字键 1-8）与后视镜（F2）
    "cam1":       (0x31, False),
    "cam2":       (0x32, False),
    "cam3":       (0x33, False),
    "cam4":       (0x34, False),
    "cam5":       (0x35, False),
    "cam6":       (0x36, False),
    "cam7":       (0x37, False),
    "cam8":       (0x38, False),
    "f2":         (0x71, False),   # F2 后视镜循环
}

HELD = set()


def _scan(vk):
    return u.MapVirtualKeyW(vk, 0)


def _send(vk, extended, keyup):
    scan = _scan(vk)
    # 优先走驱动级注入：OEM 符号键也能穿透 DirectInput
    if _ICT is not None:
        try:
            if _ICT.send(scan, down=not keyup, extended=extended):
                return
        except Exception:
            pass
    flags = KEYEVENTF_SCANCODE
    if extended:
        flags |= KEYEVENTF_EXTENDEDKEY
    if keyup:
        flags |= KEYEVENTF_KEYUP
    inp = INPUT()
    inp.type = 1  # INPUT_KEYBOARD
    inp.ki = KEYBDINPUT(0, scan, flags, 0, None)
    u.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def press(name):
    if name not in KEYS:
        return False, "unknown key"
    vk, ext = KEYS[name]
    _send(vk, ext, False)
    return True, "pressed"


def release(name):
    if name not in KEYS:
        return False, "unknown key"
    vk, ext = KEYS[name]
    _send(vk, ext, True)
    return True, "released"


def tap(name, hold_ms=90):
    ok, msg = press(name)
    if not ok:
        return ok, msg
    time.sleep(hold_ms / 1000.0)
    release(name)
    return True, "tapped"


class Handler(BaseHTTPRequestHandler):
    def _send_json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _handle(self):
        p = urlparse(self.path)
        q = {k2: v[0] for k2, v in parse_qs(p.query).items()}
        if p.path == "/status":
            return self._send_json(200, {"ok": True, "backend": BACKEND, "keys": list(KEYS.keys())})
        if p.path in ("/key", "/release"):
            name = q.get("k", "")
            if p.path == "/release":
                ok, msg = release(name)
                return self._send_json(200 if ok else 400, {"ok": ok, "msg": msg})
            # /key
            if q.get("hold") in ("1", "true"):
                ok, msg = press(name)
                return self._send_json(200 if ok else 400, {"ok": ok, "msg": msg})
            ok, msg = tap(name, int(q.get("ms", "90")))
            return self._send_json(200 if ok else 400, {"ok": ok, "msg": msg})
        self._send_json(404, {"error": "not found"})

    def do_GET(self):
        self._handle()

    def do_POST(self):
        self._handle()

    def log_message(self, fmt, *args):
        pass


def main():
    port = 8894
    if "--port" in sys.argv:
        try:
            port = int(sys.argv[sys.argv.index("--port") + 1])
        except Exception:
            pass
    backend = init_backend()
    srv = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print("按键注入服务: http://0.0.0.0:%d/status  后端=%s" % (port, backend), flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
