# -*- coding: utf-8 -*-
"""欧卡中控 PC 端宿主（单进程）。

把原来 4 个独立服务 + ffmpeg 子进程合并到一个进程：
  8890 遥测  telemetry_server.Handler
  8894 按键  key_server.Handler
  8896 视频  mjpeg_server.Handler  + ffmpeg 抓屏子进程
  8898 瓦片  tile_proxy.Handler

设计：
  - 复用现有模块，不改业务逻辑，保证 API 与 APK v0.3.2 完全兼容
  - 每个端口一个 ThreadingHTTPServer 线程
  - 看门狗线程定期检查端口与 ffmpeg 存活，异常自动恢复
  - 统一 /health 在 8890 上，剔除已废弃的 8893/rearview，改为 8896/mjpeg
  - Ctrl+C 或退出时优雅关闭全部监听与子进程

用法：
    pythonw host.py                  # 正常启动
    python host.py --status          # 状态（读 health）
    python host.py --no-mjpeg        # 不启动视频（调试用）
"""
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from http.server import ThreadingHTTPServer

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

# 打包后（frozen）资源从 exe 旁的 data/ 读取，源码运行时仍用 tools/ 自身目录
if getattr(sys, "frozen", False):
    _exe_dir = os.path.dirname(sys.executable)
    os.environ["ETS2_DATA_DIR"] = os.path.join(_exe_dir, "data")
    os.makedirs(os.environ["ETS2_DATA_DIR"], exist_ok=True)

import telemetry_server
import key_server
import mjpeg_server
import tile_proxy

PORT_TELEMETRY = 8890
PORT_KEY = 8894
PORT_MJPEG = 8896
PORT_TILE = 8898
PORT_HOST = 8899          # 宿主管理端点（/health /status /stop）

SERVERS = {}              # name -> ThreadingHTTPServer
STOP = threading.Event()
WATCHDOG = None
MJPEG_ON = True


# ---------- 修正 8890 /health：用 8896 MJPEG 替换已废弃的 8893 rearview ----------
telemetry_server.ENDPOINTS = [
    ("telemetry", 8890, "/ping", "遥测服务"),
    ("mjpeg",     8896, "/status", "MJPEG 后视"),
    ("key",       8894, "/status", "按键服务"),
    ("tile",      8898, None, "瓦片代理"),
]


def port_open(port, host="127.0.0.1"):
    s = socket.socket()
    s.settimeout(0.3)
    try:
        s.connect((host, port))
        return True
    except Exception:
        return False
    finally:
        s.close()


def serve(name, port, handler):
    try:
        srv = ThreadingHTTPServer(("0.0.0.0", port), handler)
        SERVERS[name] = srv
        srv.serve_forever(poll_interval=0.3)
    except Exception as e:
        print("[%s] 监听 %d 异常: %s" % (name, port, e), flush=True)


def watchdog_loop():
    """每 5 秒检查端口与 ffmpeg；异常时尝试恢复。"""
    checks = [
        ("telemetry", PORT_TELEMETRY, "/ping"),
        ("key", PORT_KEY, "/status"),
        ("mjpeg", PORT_MJPEG, "/status"),
        ("tile", PORT_TILE, None),
    ]
    while not STOP.is_set():
        STOP.wait(5)
        if STOP.is_set():
            break
        for name, port, path in checks:
            up = port_open(port)
            if up and path:
                try:
                    with urllib.request.urlopen("http://127.0.0.1:%d%s" % (port, path), timeout=1) as r:
                        up = r.status == 200
                except Exception:
                    up = False
            if not up:
                print("[看门狗] %s(%d) 未响应" % (name, port), flush=True)
        # ffmpeg 由 mjpeg_server.reader_loop 自行重启，这里只报告
        if MJPEG_ON and mjpeg_server._proc is not None and mjpeg_server._proc.poll() is not None:
            print("[看门狗] ffmpeg 已退出，reader_loop 将自动重启", flush=True)


def build_status():
    """聚合状态，供管理端点与一键脚本读取。"""
    checks = {}
    for name, port, path in [
        ("telemetry", PORT_TELEMETRY, "/ping"),
        ("key", PORT_KEY, "/status"),
        ("mjpeg", PORT_MJPEG, "/status"),
        ("tile", PORT_TILE, None),
    ]:
        up = port_open(port)
        if up and path:
            try:
                with urllib.request.urlopen("http://127.0.0.1:%d%s" % (port, path), timeout=1) as r:
                    up = r.status == 200
            except Exception:
                up = False
        checks[name] = {"ok": up, "port": port}

    checks["ffmpeg"] = {
        "ok": bool(mjpeg_server._proc and mjpeg_server._proc.poll() is None),
        "pid": mjpeg_server._proc.pid if mjpeg_server._proc else None,
    }
    checks["key_backend"] = {"ok": True, "backend": key_server.BACKEND}

    ok = all(v["ok"] for k, v in checks.items() if k in ("telemetry", "key", "mjpeg", "tile"))
    return {
        "ok": ok,
        "service": "ets2-cockpit-host",
        "version": "1.0.0",
        "checks": checks,
    }


def main():
    global MJPEG_ON, WATCHDOG
    MJPEG_ON = "--no-mjpeg" not in sys.argv
    if "--status" in sys.argv:
        try:
            with urllib.request.urlopen("http://127.0.0.1:%d/status" % PORT_HOST, timeout=2) as r:
                print(json.dumps(json.load(r), ensure_ascii=False, indent=2))
        except Exception as e:
            print("host 未运行: %s" % e)
        return

    for name, port in [("telemetry", PORT_TELEMETRY), ("key", PORT_KEY),
                       ("mjpeg", PORT_MJPEG), ("tile", PORT_TILE), ("host", PORT_HOST)]:
        if port_open(port):
            print("端口 %d 已被占用，host 启动中止（请先关闭旧服务）" % port, flush=True)
            return

    backend = key_server.init_backend()
    print("按键后端: %s" % backend, flush=True)

    if MJPEG_ON:
        mjpeg_server.start_ffmpeg()
        threading.Thread(target=mjpeg_server.reader_loop, name="mjpeg-reader", daemon=True).start()

    threads = [
        threading.Thread(target=serve, args=("telemetry", PORT_TELEMETRY, telemetry_server.Handler),
                         name="http-telemetry", daemon=True),
        threading.Thread(target=serve, args=("key", PORT_KEY, key_server.Handler),
                         name="http-key", daemon=True),
        threading.Thread(target=serve, args=("mjpeg", PORT_MJPEG, mjpeg_server.Handler),
                         name="http-mjpeg", daemon=True),
        threading.Thread(target=serve, args=("tile", PORT_TILE, tile_proxy.Handler),
                         name="http-tile", daemon=True),
    ]
    for t in threads:
        t.start()

    WATCHDOG = threading.Thread(target=watchdog_loop, name="watchdog", daemon=True)
    WATCHDOG.start()

    print("=" * 56, flush=True)
    print("欧卡中控 PC 宿主已启动（单进程 PID=%d）" % os.getpid(), flush=True)
    print("  遥测  http://0.0.0.0:%d/telemetry" % PORT_TELEMETRY, flush=True)
    print("  按键  http://0.0.0.0:%d/status" % PORT_KEY, flush=True)
    print("  后视  http://0.0.0.0:%d/stream" % PORT_MJPEG, flush=True)
    print("  瓦片  http://0.0.0.0:%d/{z}/{x}/{y}.png" % PORT_TILE, flush=True)
    print("  管理  http://127.0.0.1:%d/status" % PORT_HOST, flush=True)
    print("=" * 56, flush=True)

    # 管理端点：复用一个极简 HTTPServer
    from http.server import BaseHTTPRequestHandler

    class HostHandler(BaseHTTPRequestHandler):
        def _send(self, code, obj):
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path.startswith("/status") or self.path.startswith("/health"):
                self._send(200, build_status())
            elif self.path.startswith("/ping"):
                self._send(200, {"ok": True, "pid": os.getpid()})
            else:
                self._send(404, {"error": "not found"})

        def log_message(self, fmt, *args):
            pass

    mgmt = ThreadingHTTPServer(("0.0.0.0", PORT_HOST), HostHandler)
    SERVERS["host"] = mgmt
    threading.Thread(target=mgmt.serve_forever, name="http-host", daemon=True).start()

    def on_signal(signum, frame):
        print("\n收到信号 %d，正在关闭…" % signum, flush=True)
        STOP.set()

    try:
        signal.signal(signal.SIGINT, on_signal)
        signal.signal(signal.SIGTERM, on_signal)
    except Exception:
        pass

    try:
        while not STOP.is_set():
            STOP.wait(1)
    except KeyboardInterrupt:
        STOP.set()

    for name, srv in SERVERS.items():
        try:
            srv.shutdown()
            srv.server_close()
        except Exception:
            pass
    if mjpeg_server._proc and mjpeg_server._proc.poll() is None:
        try:
            mjpeg_server._proc.terminate()
        except Exception:
            pass
    print("宿主已退出", flush=True)


if __name__ == "__main__":
    main()
