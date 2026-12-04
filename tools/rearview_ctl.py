# -*- coding: utf-8 -*-
"""
欧卡中控 · 后视镜多机位裁切推流服务
------------------------------------------------------------------
解决 gdigrab 抓 DirectX 独占全屏黑屏的问题：
  - 用 PrintWindow(PW_RENDERFULLCONTENT) 抓游戏窗口，前台/后台/全屏均可
  - 按当前模式裁切：left（左后视镜）/ right（右后视镜）/ custom（纯自定义后视）
  - 裁切后缩放编码，推 RTSP 到 MediaMTX，平板 WHEP 拉流

HTTP 控制（平板后视页切换按钮调用）：
  GET  /status                  -> 当前模式、裁切、窗口信息
  GET|POST /mode?m=left|right|custom
  GET|POST /crop?m=left&x=..&y=..&w=..&h=..   (设置某模式裁切，坐标相对游戏窗口)
  GET|POST /fps?f=20

裁切坐标相对游戏窗口左上角（像素）。默认值按 3413x1440 驾驶室视角估算，
可用 rearview_calibrator.html 标定后通过 /crop 覆盖。
"""
import ctypes
import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# ---------------- Win32 ----------------
user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32

user32.GetWindowDC.restype = ctypes.c_void_p
user32.GetWindowDC.argtypes = [ctypes.c_void_p]
user32.ReleaseDC.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
user32.PrintWindow.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32]
gdi32.CreateCompatibleDC.restype = ctypes.c_void_p
gdi32.CreateCompatibleDC.argtypes = [ctypes.c_void_p]
gdi32.CreateCompatibleBitmap.restype = ctypes.c_void_p
gdi32.CreateCompatibleBitmap.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
gdi32.SelectObject.restype = ctypes.c_void_p
gdi32.SelectObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
gdi32.BitBlt.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                         ctypes.c_int, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_uint32]
gdi32.DeleteObject.argtypes = [ctypes.c_void_p]
gdi32.DeleteDC.argtypes = [ctypes.c_void_p]
gdi32.GetDIBits.restype = ctypes.c_int
gdi32.GetDIBits.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint,
                            ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint]

SRCCOPY = 0x00CC0020
PW_RENDERFULLCONTENT = 0x00000002


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", ctypes.c_uint32), ("biWidth", ctypes.c_int32),
                ("biHeight", ctypes.c_int32), ("biPlanes", ctypes.c_uint16),
                ("biBitCount", ctypes.c_uint16), ("biCompression", ctypes.c_uint32),
                ("biSizeImage", ctypes.c_uint32), ("biXPelsPerMeter", ctypes.c_int32),
                ("biYPelsPerMeter", ctypes.c_int32), ("biClrUsed", ctypes.c_uint32),
                ("biClrImportant", ctypes.c_uint32)]


class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


def find_game_window():
    """按标题找 ETS2 主窗口（排除 SimHub 等含同名的窗口）。"""
    result = []

    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def cb(hwnd, lparam):
        n = user32.GetWindowTextLengthW(hwnd)
        if n > 0:
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            if buf.value == "Euro Truck Simulator 2":
                r = RECT()
                user32.GetWindowRect(hwnd, ctypes.byref(r))
                w, h = r.right - r.left, r.bottom - r.top
                if w > 640 and h > 480:
                    result.append((hwnd, w, h))
        return True

    user32.EnumWindows(WNDENUMPROC(cb), 0)
    return result[0] if result else None


class Grabber:
    """PrintWindow 抓取 + BitBlt 裁切 + GetDIBits 输出 BGRA。"""

    def __init__(self, hwnd, win_w, win_h):
        self.hwnd = hwnd
        self.win_w = win_w
        self.win_h = win_h
        self.wdc = user32.GetWindowDC(hwnd)
        self.full_dc = gdi32.CreateCompatibleDC(self.wdc)
        self.full_bmp = gdi32.CreateCompatibleBitmap(self.wdc, win_w, win_h)
        gdi32.SelectObject(self.full_dc, self.full_bmp)
        self.crop_dc = None
        self.crop_bmp = None
        self.crop_w = 0
        self.crop_h = 0
        self.buf = None

    def _ensure_crop(self, w, h):
        if w == self.crop_w and h == self.crop_h and self.crop_dc:
            return
        self._free_crop()
        self.crop_dc = gdi32.CreateCompatibleDC(self.wdc)
        self.crop_bmp = gdi32.CreateCompatibleBitmap(self.wdc, w, h)
        gdi32.SelectObject(self.crop_dc, self.crop_bmp)
        self.crop_w, self.crop_h = w, h
        self.buf = (ctypes.c_ubyte * (w * h * 4))()

    def _free_crop(self):
        if self.crop_bmp:
            gdi32.DeleteObject(self.crop_bmp)
        if self.crop_dc:
            gdi32.DeleteDC(self.crop_dc)
        self.crop_bmp = None
        self.crop_dc = None
        self.crop_w = self.crop_h = 0

    def grab(self, cx, cy, cw, ch):
        """抓一帧并裁切，返回 bytes(BGRA)。失败返回 None。"""
        ok = user32.PrintWindow(self.hwnd, self.full_dc, PW_RENDERFULLCONTENT)
        if not ok:
            return None
        cx = max(0, min(cx, self.win_w - 16))
        cy = max(0, min(cy, self.win_h - 16))
        cw = max(16, min(cw, self.win_w - cx))
        ch = max(16, min(ch, self.win_h - cy))
        self._ensure_crop(cw, ch)
        gdi32.BitBlt(self.crop_dc, 0, 0, cw, ch, self.full_dc, cx, cy, SRCCOPY)
        bi = BITMAPINFOHEADER()
        bi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bi.biWidth = cw
        bi.biHeight = -ch
        bi.biPlanes = 1
        bi.biBitCount = 32
        bi.biCompression = 0
        gdi32.GetDIBits(self.crop_dc, self.crop_bmp, 0, ch, self.buf, ctypes.byref(bi), 0)
        return bytes(self.buf)

    def close(self):
        self._free_crop()
        if self.full_bmp:
            gdi32.DeleteObject(self.full_bmp)
        if self.full_dc:
            gdi32.DeleteDC(self.full_dc)
        if self.wdc:
            user32.ReleaseDC(self.hwnd, self.wdc)


class Streamer:
    """管理 ffmpeg 子进程，按裁切尺寸推 RTSP。"""

    def __init__(self, ffmpeg, rtsp, out_w=1280, out_h=720, bitrate="3M", fps=20):
        self.ffmpeg = ffmpeg
        self.rtsp = rtsp
        self.out_w = out_w
        self.out_h = out_h
        self.bitrate = bitrate
        self.fps = fps
        self.proc = None
        self.cur_w = self.cur_h = 0
        self.lock = threading.Lock()

    def ensure(self, cw, ch):
        with self.lock:
            if self.proc and self.cur_w == cw and self.cur_h == ch and self.proc.poll() is None:
                return
            self._stop_locked()
            self._start_locked(cw, ch)

    def _start_locked(self, cw, ch):
        # 保持比例缩放并加黑边到输出尺寸，避免变形
        vf = ("scale=%d:%d:force_original_aspect_ratio=decrease,"
              "pad=%d:%d:(ow-iw)/2:(oh-ih)/2:color=black"
              % (self.out_w, self.out_h, self.out_w, self.out_h))
        args = [
            self.ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "rawvideo", "-pix_fmt", "bgra",
            "-s", "%dx%d" % (cw, ch), "-r", str(self.fps), "-i", "-",
            "-vf", vf,
            "-c:v", "h264_nvenc", "-preset", "p1", "-tune", "ll",
            "-b:v", self.bitrate, "-g", str(self.fps),
            "-f", "rtsp", "-rtsp_transport", "tcp", self.rtsp,
        ]
        self.proc = subprocess.Popen(args, stdin=subprocess.PIPE,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.cur_w, self.cur_h = cw, ch

    def feed(self, data):
        with self.lock:
            if not self.proc or self.proc.poll() is not None:
                return False
            try:
                self.proc.stdin.write(data)
                return True
            except Exception:
                return False

    def _stop_locked(self):
        if self.proc:
            try:
                if self.proc.stdin:
                    self.proc.stdin.close()
            except Exception:
                pass
            try:
                self.proc.terminate()
                self.proc.wait(timeout=3)
            except Exception:
                try:
                    self.proc.kill()
                except Exception:
                    pass
            self.proc = None

    def stop(self):
        with self.lock:
            self._stop_locked()


# ---------------- 状态 ----------------
BASE = r"D:\RAID_NAS备份\x\欧卡中控"
TOOLS = os.path.join(BASE, "tools")
FFMPEG = (r"C:\Users\41456\AppData\Local\Microsoft\WinGet\Packages"
          r"\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe"
          r"\ffmpeg-8.1.1-full_build\bin\ffmpeg.exe")
RTSP = "rtsp://127.0.0.1:8554/rearview"
CFG = os.path.join(TOOLS, "rearview_crops.json")
HTTP_PORT = 8893

# 默认裁切（相对游戏窗口，3413x1440 驾驶室视角估算，可标定覆盖）
DEFAULT_CROPS = {
    "left":   {"x": 0.02, "y": 0.16, "w": 0.21, "h": 0.32},   # 比例，运行时转像素
    "right":  {"x": 0.77, "y": 0.16, "w": 0.21, "h": 0.32},
    "custom": {"x": 0.00, "y": 0.00, "w": 1.00, "h": 1.00},   # 全画面
}

STATE = {
    "mode": "left",
    "crops": {},      # mode -> {x,y,w,h} 像素
    "fps": 20,
    "win_w": 0, "win_h": 0,
}
LOCK = threading.Lock()


def load_crops():
    if os.path.exists(CFG):
        try:
            with open(CFG, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def save_crops():
    try:
        with open(CFG, "w", encoding="utf-8") as f:
            json.dump(STATE["crops"], f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def crops_from_ratio(win_w, win_h):
    out = {}
    saved = load_crops()
    for m, r in DEFAULT_CROPS.items():
        if m in saved:
            out[m] = dict(saved[m])
        else:
            out[m] = {
                "x": int(r["x"] * win_w), "y": int(r["y"] * win_h),
                "w": int(r["w"] * win_w), "h": int(r["h"] * win_h),
            }
    return out


# ---------------- 抓取推流主循环 ----------------
class Pipeline:
    def __init__(self):
        self.stop_flag = False
        self.grabber = None
        self.streamer = None
        self.win = None

    def run(self):
        while not self.stop_flag:
            win = find_game_window()
            if not win:
                if self.grabber:
                    self.grabber.close(); self.grabber = None
                if self.streamer:
                    self.streamer.stop()
                time.sleep(1.5)
                continue
            hwnd, w, h = win
            if not self.grabber or self.grabber.hwnd != hwnd or self.grabber.win_w != w:
                if self.grabber:
                    self.grabber.close()
                self.grabber = Grabber(hwnd, w, h)
                with LOCK:
                    STATE["win_w"], STATE["win_h"] = w, h
                    STATE["crops"] = crops_from_ratio(w, h)
                if not self.streamer:
                    self.streamer = Streamer(FFMPEG, RTSP)
                print("[pipeline] 游戏窗口 %dx%d hwnd=%s" % (w, h, hwnd), flush=True)

            with LOCK:
                mode = STATE["mode"]
                crop = STATE["crops"].get(mode) or STATE["crops"]["custom"]
                fps = STATE["fps"]
            if self.streamer:
                self.streamer.fps = fps

            t0 = time.time()
            data = self.grabber.grab(crop["x"], crop["y"], crop["w"], crop["h"])
            if data:
                self.streamer.ensure(crop["w"], crop["h"])
                self.streamer.feed(data)
            # 控制帧率
            dt = time.time() - t0
            target = 1.0 / max(1, fps)
            if dt < target:
                time.sleep(target - dt)

    def stop(self):
        self.stop_flag = True
        if self.streamer:
            self.streamer.stop()
        if self.grabber:
            self.grabber.close()


PIPE = Pipeline()


# ---------------- HTTP 控制 ----------------
class Handler(BaseHTTPRequestHandler):
    def _send(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _q(self):
        from urllib.parse import urlparse, parse_qs
        u = urlparse(self.path)
        return u.path, {k: v[0] for k, v in parse_qs(u.query).items()}

    def do_GET(self):
        path, q = self._q()
        if path == "/status":
            with LOCK:
                self._send(200, {
                    "mode": STATE["mode"], "fps": STATE["fps"],
                    "win_w": STATE["win_w"], "win_h": STATE["win_h"],
                    "crops": STATE["crops"],
                })
        elif path == "/mode":
            m = q.get("m", "")
            with LOCK:
                if m in STATE["crops"]:
                    STATE["mode"] = m
            self._send(200, {"mode": STATE["mode"]})
        elif path == "/crop":
            m = q.get("m", "")
            with LOCK:
                if m in STATE["crops"]:
                    try:
                        STATE["crops"][m] = {
                            "x": int(q["x"]), "y": int(q["y"]),
                            "w": int(q["w"]), "h": int(q["h"]),
                        }
                        save_crops()
                    except Exception as e:
                        return self._send(400, {"error": str(e)})
            self._send(200, {"crops": STATE["crops"]})
        elif path == "/fps":
            with LOCK:
                try:
                    STATE["fps"] = max(5, min(30, int(q.get("f", "20"))))
                except Exception:
                    pass
            self._send(200, {"fps": STATE["fps"]})
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        self.do_GET()

    def log_message(self, fmt, *args):
        pass


def main():
    th = threading.Thread(target=PIPE.run, daemon=True)
    th.start()
    srv = ThreadingHTTPServer(("0.0.0.0", HTTP_PORT), Handler)
    print("后视多机位裁切服务: http://0.0.0.0:%d/status" % HTTP_PORT, flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        PIPE.stop()
        srv.shutdown()


if __name__ == "__main__":
    main()
