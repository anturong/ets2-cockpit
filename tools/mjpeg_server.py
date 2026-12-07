# -*- coding: utf-8 -*-
"""MJPEG HTTP 流服务：抓游戏窗口 -> multipart/x-mixed-replace，供 App <img> 直接显示。

抓取方式：PrintWindow(PW_RENDERFULLCONTENT) 抓 ETS2/ATS 窗口的客户区，
再交给 ffmpeg 编码为 JPEG。相比 gdigrab 整屏抓取，只输出游戏画面，
不会把桌面/任务栏/其他窗口带进来；也不受游戏窗口被遮挡影响。

端口 8896（网关内嵌时由 8890 的 /stream 提供），路径 /stream。
"""
import ctypes
import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.environ.get("ETS2_DATA_DIR") or os.path.dirname(os.path.abspath(__file__))


def _find_ffmpeg():
    """定位 ffmpeg：优先随程序分发的 runtime 目录，其次环境变量/常见安装路径。"""
    candidates = [
        os.path.join(BASE, "runtime", "ffmpeg.exe"),
        os.path.join(BASE, "ffmpeg.exe"),
        r"D:/pyvideotrans/ffmpeg/ffmpeg.exe",
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "ffmpeg", "bin", "ffmpeg.exe"),
    ]
    env = os.environ.get("ETS2_FFMPEG")
    if env:
        candidates.insert(0, env)
    for p in candidates:
        if p and os.path.exists(p):
            return p
    return "ffmpeg"  # 交给 PATH 解析


FFMPEG = _find_ffmpeg()

# ---------------- Win32 ----------------
# 必须先设 DPI 感知：否则 GetWindowRect/GetClientRect 返回缩放后的逻辑坐标，
# 而 PrintWindow 输出的是物理像素，两者不一致会让客户区裁切偏移不准（标题栏残留）。
def _init_dpi_awareness():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # PER_MONITOR_AWARE
        return
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


_init_dpi_awareness()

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


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


# 支持的游戏主窗口标题（ETS2 / ATS）
GAME_TITLES = ("Euro Truck Simulator 2", "American Truck Simulator")


def find_game_window():
    """按标题找游戏主窗口，返回 (hwnd, 窗口宽, 窗口高)；找不到返回 None。"""
    result = []
    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def cb(hwnd, lparam):
        n = user32.GetWindowTextLengthW(hwnd)
        if n > 0:
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            if buf.value in GAME_TITLES and user32.IsWindowVisible(hwnd):
                r = RECT()
                user32.GetWindowRect(hwnd, ctypes.byref(r))
                w, h = r.right - r.left, r.bottom - r.top
                if w > 640 and h > 480:
                    result.append((hwnd, w, h))
        return True

    user32.EnumWindows(WNDENUMPROC(cb), 0)
    return result[0] if result else None


class WindowGrabber:
    """PrintWindow 抓整窗，再 BitBlt 裁出客户区（去掉标题栏与边框），输出 BGRA。"""

    def __init__(self, hwnd, win_w, win_h):
        self.hwnd = hwnd
        self.win_w = win_w
        self.win_h = win_h
        self.wdc = user32.GetWindowDC(hwnd)
        self.full_dc = gdi32.CreateCompatibleDC(self.wdc)
        self.full_bmp = gdi32.CreateCompatibleBitmap(self.wdc, win_w, win_h)
        gdi32.SelectObject(self.full_dc, self.full_bmp)

        # 客户区尺寸 + 相对窗口的偏移（窗口移动不影响该相对偏移）
        wr = RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(wr))
        cr = RECT()
        user32.GetClientRect(hwnd, ctypes.byref(cr))
        pt = POINT(0, 0)
        user32.ClientToScreen(hwnd, ctypes.byref(pt))
        self.cw = max(16, cr.right - cr.left)
        self.ch = max(16, cr.bottom - cr.top)
        self.off_x = max(0, pt.x - wr.left)
        self.off_y = max(0, pt.y - wr.top)

        self.crop_dc = gdi32.CreateCompatibleDC(self.wdc)
        self.crop_bmp = gdi32.CreateCompatibleBitmap(self.wdc, self.cw, self.ch)
        gdi32.SelectObject(self.crop_dc, self.crop_bmp)
        self.buf = (ctypes.c_ubyte * (self.cw * self.ch * 4))()

    def grab(self):
        """抓一帧客户区，返回 bytes(BGRA)；失败返回 None。"""
        if not user32.PrintWindow(self.hwnd, self.full_dc, PW_RENDERFULLCONTENT):
            return None
        gdi32.BitBlt(self.crop_dc, 0, 0, self.cw, self.ch,
                     self.full_dc, self.off_x, self.off_y, SRCCOPY)
        bi = BITMAPINFOHEADER()
        bi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bi.biWidth = self.cw
        bi.biHeight = -self.ch
        bi.biPlanes = 1
        bi.biBitCount = 32
        bi.biCompression = 0
        gdi32.GetDIBits(self.crop_dc, self.crop_bmp, 0, self.ch, self.buf,
                        ctypes.byref(bi), 0)
        return bytes(self.buf)

    def grab_region(self, cx, cy, cw, ch):
        """抓一帧并裁出客户区内指定矩形，返回 bytes(BGRA)；失败返回 None。"""
        if not user32.PrintWindow(self.hwnd, self.full_dc, PW_RENDERFULLCONTENT):
            return None
        cx = max(0, min(cx, self.cw - 16))
        cy = max(0, min(cy, self.ch - 16))
        cw = max(16, min(cw, self.cw - cx))
        ch = max(16, min(ch, self.ch - cy))
        if (cw != getattr(self, "_r_w", 0)) or (ch != getattr(self, "_r_h", 0)):
            self._free_region()
            self._r_dc = gdi32.CreateCompatibleDC(self.wdc)
            self._r_bmp = gdi32.CreateCompatibleBitmap(self.wdc, cw, ch)
            gdi32.SelectObject(self._r_dc, self._r_bmp)
            self._r_w, self._r_h = cw, ch
            self._r_buf = (ctypes.c_ubyte * (cw * ch * 4))()
        gdi32.BitBlt(self._r_dc, 0, 0, cw, ch,
                     self.full_dc, self.off_x + cx, self.off_y + cy, SRCCOPY)
        bi = BITMAPINFOHEADER()
        bi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bi.biWidth = cw
        bi.biHeight = -ch
        bi.biPlanes = 1
        bi.biBitCount = 32
        bi.biCompression = 0
        gdi32.GetDIBits(self._r_dc, self._r_bmp, 0, ch, self._r_buf,
                        ctypes.byref(bi), 0)
        return bytes(self._r_buf)

    def _free_region(self):
        if getattr(self, "_r_bmp", None):
            gdi32.DeleteObject(self._r_bmp)
        if getattr(self, "_r_dc", None):
            gdi32.DeleteDC(self._r_dc)
        self._r_bmp = self._r_dc = None
        self._r_w = self._r_h = 0

    def close(self):
        self._free_region()
        if self.crop_bmp:
            gdi32.DeleteObject(self.crop_bmp)
        if self.crop_dc:
            gdi32.DeleteDC(self.crop_dc)
        if self.full_bmp:
            gdi32.DeleteObject(self.full_bmp)
        if self.full_dc:
            gdi32.DeleteDC(self.full_dc)
        if self.wdc:
            user32.ReleaseDC(self.hwnd, self.wdc)
        self.crop_bmp = self.crop_dc = self.full_bmp = self.full_dc = None


# 输出宽度 / 帧率 / JPEG 质量
OUT_W, FPS, QUALITY = 1280, 15, 6

_latest = {"jpeg": None, "ts": 0}
_lock = threading.Lock()
_proc = None
_proc_gen = 0
_grabber = None
_cap_thread = None

# 主通道最新一帧的原始 BGRA（供导航通道裁切复用，避免两个线程同时 PrintWindow 互相踩黑）
_frame_lock = threading.Lock()
_frame = {"data": None, "w": 0, "h": 0, "ts": 0}

# ---- 导航地图抓取（裁切游戏窗口里的导航区域，独立通道）----
# NAV_CROP 为相对客户区的比例 (x, y, w, h)；可由 /navmap/config 覆盖并落盘。
NAV_CROP = {"x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0}
_nav = {"jpeg": None, "ts": 0}
_nav_lock = threading.Lock()
_nav_thread = None
_nav_grabber = None
_nav_w, _nav_h = 0, 0
_NAV_CFG_PATH = os.path.join(BASE, "navmap_crop.json")


def _load_nav_crop():
    global NAV_CROP
    try:
        if os.path.exists(_NAV_CFG_PATH):
            with open(_NAV_CFG_PATH, "r", encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d, dict):
                NAV_CROP = {k: float(d.get(k, NAV_CROP[k])) for k in ("x", "y", "w", "h")}
    except Exception:
        pass


def save_nav_crop(d):
    global NAV_CROP
    try:
        NAV_CROP = {k: max(0.0, min(1.0, float(d[k]))) for k in ("x", "y", "w", "h")}
        if NAV_CROP["w"] <= 0.02:
            NAV_CROP["w"] = 0.02
        if NAV_CROP["h"] <= 0.02:
            NAV_CROP["h"] = 0.02
        with open(_NAV_CFG_PATH, "w", encoding="utf-8") as f:
            json.dump(NAV_CROP, f, ensure_ascii=False, indent=2)
        return True
    except Exception:
        return False


def _start_encoder(w, h):
    """按客户区尺寸启动 ffmpeg：stdin 读 rawvideo bgra -> stdout 出 mjpeg。"""
    global _proc, _proc_gen
    old = _proc
    _proc = None
    if old:
        try:
            old.stdin.close()
        except Exception:
            pass
        try:
            old.terminate()
        except Exception:
            pass
        try:
            old.wait(timeout=1)
        except Exception:
            try:
                old.kill()
            except Exception:
                pass
    out_h = max(2, int(round(OUT_W * h / float(w))))
    cmd = [
        FFMPEG, "-hide_banner", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "bgra",
        "-s", "%dx%d" % (w, h), "-r", str(FPS), "-i", "-",
        "-vf", "scale=%d:%d" % (OUT_W, out_h),
        "-q:v", str(QUALITY),
        "-f", "mjpeg", "-",
    ]
    _proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, creationflags=0x08000000)
    _proc_gen += 1
    return _proc


def capture_loop():
    """找游戏窗口 -> PrintWindow 抓帧 -> 写 ffmpeg stdin。窗口不存在时静默等待。"""
    global _grabber
    while True:
        try:
            win = find_game_window()
            if not win:
                time.sleep(0.4)
                continue
            hwnd, w, h = win
            need_new = (_grabber is None or _grabber.hwnd != hwnd
                        or _grabber.win_w != w or _grabber.win_h != h)
            if need_new:
                if _grabber:
                    _grabber.close()
                _grabber = WindowGrabber(hwnd, w, h)
            if _proc is None or _proc.poll() is not None or need_new:
                _start_encoder(_grabber.cw, _grabber.ch)
            t0 = time.time()
            data = _grabber.grab()
            if data:
                with _frame_lock:
                    _frame["data"] = data
                    _frame["w"] = _grabber.cw
                    _frame["h"] = _grabber.ch
                    _frame["ts"] = time.time()
            p = _proc
            if data and p and p.poll() is None:
                try:
                    p.stdin.write(data)
                except Exception:
                    pass
            dt = time.time() - t0
            time.sleep(max(0.0, 1.0 / max(1, FPS) - dt))
        except Exception as e:
            print("capture 异常:", e, flush=True)
            time.sleep(0.5)


def start_ffmpeg():
    """启动抓帧+编码线程（幂等）。保留此名以兼容网关调用。"""
    global _cap_thread
    if _cap_thread and _cap_thread.is_alive():
        return _proc
    _cap_thread = threading.Thread(target=capture_loop, name="mjpeg-capture", daemon=True)
    _cap_thread.start()
    return _proc


# ---- 导航地图抓取线程：按 NAV_CROP 比例裁切客户区，直接出 JPEG ----
def nav_mean_luma():
    """当前导航裁切区域的平均亮度（0-255）；无帧返回 None。
    用来判断游戏内导航面板是否可见（全黑 = 面板被隐藏或不在该位置）。"""
    with _frame_lock:
        src = _frame["data"]
        fw, fh = _frame["w"], _frame["h"]
    if not src or fw < 32 or fh < 32:
        return None
    cx = max(0, min(int(NAV_CROP["x"] * fw), fw - 16))
    cy = max(0, min(int(NAV_CROP["y"] * fh), fh - 16))
    cw = max(16, min(int(NAV_CROP["w"] * fw), fw - cx))
    ch = max(16, min(int(NAV_CROP["h"] * fh), fh - cy))
    total = 0
    n = 0
    for y in range(cy, cy + ch, 4):
        base = (y * fw + cx) * 4
        for x in range(0, cw * 4, 16):
            i = base + x
            if i + 2 >= len(src):
                continue
            b, g, r = src[i], src[i + 1], src[i + 2]
            total += (r * 299 + g * 587 + b * 114) // 1000
            n += 1
    return (total / n) if n else None


def nav_loop():
    """从主通道最新帧里裁出导航区域并编码 JPEG。复用同一帧可避免两个线程
    同时 PrintWindow 导致其中一路抓成黑屏（DirectX 窗口已知问题）。"""
    global _nav_w, _nav_h
    _load_nav_crop()
    while True:
        try:
            with _frame_lock:
                src = _frame["data"]
                fw, fh = _frame["w"], _frame["h"]
            if not src or fw < 32 or fh < 32:
                time.sleep(0.2)
                continue
            cx = int(NAV_CROP["x"] * fw)
            cy = int(NAV_CROP["y"] * fh)
            cw = max(16, int(NAV_CROP["w"] * fw))
            ch = max(16, int(NAV_CROP["h"] * fh))
            cx = max(0, min(cx, fw - 16))
            cy = max(0, min(cy, fh - 16))
            cw = max(16, min(cw, fw - cx))
            ch = max(16, min(ch, fh - cy))
            # 从整帧按行切出目标矩形（BGRA 每像素 4 字节）
            row_bytes = fw * 4
            seg = cw * 4
            out = bytearray(cw * ch * 4)
            for y in range(ch):
                s = (cy + y) * row_bytes + cx * 4
                out[y * seg:(y + 1) * seg] = src[s:s + seg]
            _nav_w, _nav_h = cw, ch
            jpeg = _encode_jpeg(bytes(out), cw, ch)
            if jpeg:
                with _nav_lock:
                    _nav["jpeg"] = jpeg
                    _nav["ts"] = time.time()
            time.sleep(1.0 / 10)  # 导航 10fps 足够
        except Exception as e:
            print("nav 异常:", e, flush=True)
            time.sleep(0.5)


def _encode_jpeg(bgra, w, h):
    """把 BGRA 原始像素用 ffmpeg 编码成 JPEG（单帧）。"""
    try:
        cmd = [
            FFMPEG, "-hide_banner", "-loglevel", "error",
            "-f", "rawvideo", "-pix_fmt", "bgra", "-s", "%dx%d" % (w, h), "-i", "-",
            "-frames:v", "1", "-q:v", str(QUALITY), "-f", "mjpeg", "-",
        ]
        p = subprocess.run(cmd, input=bgra, stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, timeout=5,
                           creationflags=0x08000000)
        if p.returncode == 0 and p.stdout:
            return p.stdout
    except Exception:
        pass
    return None


def start_nav():
    """启动导航抓取线程（幂等）。"""
    global _nav_thread
    if _nav_thread and _nav_thread.is_alive():
        return
    _nav_thread = threading.Thread(target=nav_loop, name="nav-capture", daemon=True)
    _nav_thread.start()


def nav_state():
    with _nav_lock:
        return _nav["jpeg"], _nav["ts"]


def reader_loop():
    """从 ffmpeg stdout 解析 JPEG 帧（FFD8 开头，FFD9 结尾）。"""
    buf = b""
    my_gen = -1
    while True:
        p = _proc
        if p is None or p.poll() is not None:
            time.sleep(0.05)
            continue
        if _proc_gen != my_gen:
            my_gen = _proc_gen
            buf = b""
        try:
            chunk = p.stdout.read(65536)
        except Exception:
            time.sleep(0.1)
            continue
        if not chunk:
            time.sleep(0.03)
            continue
        buf += chunk
        while True:
            start = buf.find(b"\xff\xd8")
            if start < 0:
                buf = b""
                break
            end = buf.find(b"\xff\xd9", start + 2)
            if end < 0:
                buf = buf[start:]
                break
            jpeg = buf[start:end + 2]
            buf = buf[end + 2:]
            with _lock:
                _latest["jpeg"] = jpeg
                _latest["ts"] = time.time()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        if self.path.startswith("/stream"):
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
            self.send_header("Pragma", "no-cache")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            last_ts = 0
            try:
                while True:
                    with _lock:
                        jpeg = _latest["jpeg"]
                        ts = _latest["ts"]
                    if jpeg and ts != last_ts:
                        last_ts = ts
                        self.wfile.write(b"--frame\r\n")
                        self.wfile.write(b"Content-Type: image/jpeg\r\n")
                        self.wfile.write(b"Content-Length: " + str(len(jpeg)).encode() + b"\r\n\r\n")
                        self.wfile.write(jpeg)
                        self.wfile.write(b"\r\n")
                        self.wfile.flush()
                    else:
                        time.sleep(1.0 / (FPS * 2))
            except (BrokenPipeError, ConnectionResetError):
                pass
            return
        if self.path.startswith("/status"):
            with _lock:
                alive = _latest["jpeg"] is not None and (time.time() - _latest["ts"]) < 3
            win = find_game_window()
            body = ('{"ok":true,"streaming":%s,"window":%s}' % (
                "true" if alive else "false",
                "true" if win else "false")).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(404)
        self.end_headers()

    def log_message(self, fmt, *args):
        pass


def main():
    port = 8896
    for i, a in enumerate(sys.argv):
        if a == "--port" and i + 1 < len(sys.argv):
            port = int(sys.argv[i + 1])
    start_ffmpeg()
    threading.Thread(target=reader_loop, daemon=True).start()
    srv = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print("MJPEG 服务: http://0.0.0.0:%d/stream  源=游戏窗口(PrintWindow) -> %dw@%dfps" % (
        port, OUT_W, FPS), flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
