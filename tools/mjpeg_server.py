# -*- coding: utf-8 -*-
"""MJPEG HTTP 流服务：ffmpeg 抓屏 -> multipart/x-mixed-replace，供 App <img> 直接显示。

相比 WebRTC 的优势：纯 TCP，可走 adb reverse，无 NAT/ICE 问题。
端口 8896，路径 /stream。

用法：python mjpeg_server.py [--port 8896] [--fps 15] [--width 960] [--height 540]
"""
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.path.dirname(os.path.abspath(__file__))
FFMPEG = r"D:/pyvideotrans/ffmpeg/ffmpeg.exe"

# 抓屏参数（游戏窗口 3413x1440）
SRC_X, SRC_Y, SRC_W, SRC_H = 0, 0, 3413, 1440
OUT_W, OUT_H, FPS, QUALITY = 960, 540, 15, 6

_latest = {"jpeg": None, "ts": 0}
_lock = threading.Lock()
_proc = None


def start_ffmpeg():
    global _proc
    cmd = [
        FFMPEG, "-hide_banner", "-loglevel", "error",
        "-f", "gdigrab", "-framerate", str(FPS),
        "-offset_x", str(SRC_X), "-offset_y", str(SRC_Y),
        "-video_size", "%dx%d" % (SRC_W, SRC_H), "-i", "desktop",
        "-vf", "scale=%d:%d" % (OUT_W, OUT_H),
        "-q:v", str(QUALITY),
        "-f", "mjpeg", "-",
    ]
    _proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             creationflags=0x08000000)
    return _proc


def reader_loop():
    """从 ffmpeg stdout 解析 JPEG 帧（FFD8 开头，FFD9 结尾）。"""
    global _proc
    buf = b""
    while True:
        if _proc is None or _proc.poll() is not None:
            print("ffmpeg 退出，重启中…", flush=True)
            time.sleep(1)
            try:
                start_ffmpeg()
            except Exception as e:
                print("重启失败:", e, flush=True)
                time.sleep(2)
            buf = b""
            continue
        try:
            chunk = _proc.stdout.read(65536)
        except Exception:
            time.sleep(0.2)
            continue
        if not chunk:
            time.sleep(0.05)
            continue
        buf += chunk
        # 解析所有完整帧，保留最后一个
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
            body = ('{"ok":true,"streaming":%s}' % ("true" if alive else "false")).encode()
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
    print("MJPEG 服务: http://0.0.0.0:%d/stream  源=%dx%d -> %dx%d@%dfps" % (
        port, SRC_W, SRC_H, OUT_W, OUT_H, FPS), flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
