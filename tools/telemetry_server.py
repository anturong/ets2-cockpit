# -*- coding: utf-8 -*-
"""ETS2 坐标 HTTP 服务：读取 Local\\SCSTelemetry 共享内存，以 JSON 输出。
供平板 WebView 轮询。端口 8890（避开 SimHub 8889 / WebRTC 8891 / RTSP 8554 / Resilio 8888）。

用法：
    python telemetry_server.py            # 监听 0.0.0.0:8890
    python telemetry_server.py --port 8890
端点：
    GET /telemetry  -> 遥测 JSON（含坐标）
    GET /ping       -> {"ok": true}
"""
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from telemetry_reader import open_mmf, close_mmf, read_telemetry, MMF_NAME

PORT = 8890
STATE = {"h": None, "addr": None, "lock": threading.Lock()}

def get_state():
    with STATE["lock"]:
        if STATE["addr"] is None:
            h, addr = open_mmf()
            STATE["h"], STATE["addr"] = h, addr
        if STATE["addr"] is None:
            return {"online": False, "error": "共享内存不可用（游戏未运行或插件未加载）"}
        try:
            t = read_telemetry(STATE["addr"])
            t["online"] = bool(t.get("sdkActive"))
            return t
        except Exception as e:
            return {"online": False, "error": str(e)}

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

    def do_GET(self):
        if self.path.startswith("/telemetry"):
            self._send(200, get_state())
        elif self.path.startswith("/ping"):
            self._send(200, {"ok": True, "mmf": MMF_NAME})
        else:
            self._send(404, {"error": "not found"})

    def log_message(self, fmt, *args):
        pass  # 静默

def main():
    global PORT
    if "--port" in sys.argv:
        try:
            PORT = int(sys.argv[sys.argv.index("--port") + 1])
        except Exception:
            pass
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print("ETS2 坐标服务已启动: http://0.0.0.0:%d/telemetry" % PORT)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.shutdown()
        close_mmf(STATE["h"], STATE["addr"])

if __name__ == "__main__":
    main()
