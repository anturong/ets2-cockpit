# -*- coding: utf-8 -*-
"""OSM 瓦片代理：给模拟器/平板提供地图瓦片，宿主机拉取并本地缓存。

模拟器经 adb reverse tcp:8898 tcp:8898 访问 127.0.0.1:8898。
缓存目录 tools/tilecache/{z}/{x}/{y}.png，命中直接返回。
"""
import os
import sys
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.environ.get("ETS2_DATA_DIR") or os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(BASE, "tilecache")
UPSTREAM = ["https://tile.openstreetmap.org", "https://a.tile.openstreetmap.fr/osmfr"]
UA = "ETS2Cockpit/1.0 (local tile proxy)"
lock = threading.Lock()


def fetch_tile(z, x, y):
    path = os.path.join(CACHE, z, x, y + ".png")
    if os.path.exists(path):
        with open(path, "rb") as f:
            return f.read()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    last = None
    for host in UPSTREAM:
        url = "%s/%s/%s/%s.png" % (host, z, x, y)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=8) as r:
                data = r.read()
            if data:
                with open(path, "wb") as f:
                    f.write(data)
                return data
        except Exception as e:
            last = e
    if last:
        print("fetch fail %s/%s/%s: %s" % (z, x, y, last), flush=True)
    return None


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        # 路径形如 /{z}/{x}/{y}.png
        parts = self.path.strip("/").split("/")
        if len(parts) == 3 and parts[2].endswith(".png"):
            z, x, y = parts[0], parts[1], parts[2][:-4]
            if z.isdigit() and x.isdigit() and y.isdigit():
                data = fetch_tile(z, x, y)
                if data:
                    self.send_response(200)
                    self.send_header("Content-Type", "image/png")
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.send_header("Cache-Control", "public, max-age=604800")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
        if self.path == "/status":
            body = b'{"ok":true}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(404)
        self.end_headers()

    def log_message(self, fmt, *args):
        pass


def main():
    port = 8898
    if "--port" in sys.argv:
        port = int(sys.argv[sys.argv.index("--port") + 1])
    srv = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print("瓦片代理: http://0.0.0.0:%d  缓存=%s" % (port, CACHE), flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
