# -*- coding: utf-8 -*-
"""单机统一网关（契约 v2）：唯一端口 8890，路径路由全部服务。

路径表见 docs/06-单机网关契约-v2.md。
复用 telemetry_server / key_server / mjpeg_server / tile_proxy 的核心函数，
不再各自监听端口；ffmpeg 单实例，所有 /stream 连接共享 _latest 帧。
"""
import json
import os
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

if getattr(sys, "frozen", False):
    _exe_dir = os.path.dirname(sys.executable)
    os.environ["ETS2_DATA_DIR"] = os.path.join(_exe_dir, "data")
    os.makedirs(os.environ["ETS2_DATA_DIR"], exist_ok=True)

import telemetry_server
import key_server
import mjpeg_server
import tile_proxy

PORT = 8890
VERSION = "1.1.1"
STOP = threading.Event()
MJPEG_ON = True
SERVER = None
STREAM_CLIENTS = 0
STREAM_LOCK = threading.Lock()

# 虚拟网卡过滤：接口名含这些关键字的 IP 不展示给玩家
_VIRTUAL_IF = ("wsl", "vmware", "vethernet", "tun", "wwnet", "蓝牙", "bluetooth", "virtual", "loopback")


def get_lan_ips():
    """返回玩家可用的局域网 IP（过滤虚拟网卡/APIPA，真实网卡优先）。

    不用 socket.connect(8.8.8.8) 取 primary：代理/tun 软件会劫持默认路由，
    返回虚拟网卡 IP（本机实测 singbox_tun 172.18.0.1），玩家根本连不上。
    """
    candidates = []  # (ip, alias)
    try:
        ps = (
            "Get-NetIPAddress -AddressFamily IPv4 | "
            "Where-Object { $_.IPAddress -ne '127.0.0.1' } | "
            "ForEach-Object { \"$($_.IPAddress)|$($_.InterfaceAlias)\" }"
        )
        r = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps],
            capture_output=True, text=True, timeout=5,
            encoding="utf-8", errors="replace",
            creationflags=0x08000000)
        for line in (r.stdout or "").splitlines():
            if "|" not in line:
                continue
            ip, alias = line.split("|", 1)
            candidates.append((ip.strip(), alias.strip()))
    except Exception:
        pass

    def is_real(ip, alias):
        if ip.startswith("169.254.") or ip.startswith("127."):
            return False
        low = alias.lower()
        return not any(k in low for k in _VIRTUAL_IF)

    real = [(ip, alias) for ip, alias in candidates if is_real(ip, alias)]
    # 物理网卡优先级：别名含"以太网/Ethernet"排最前，其余按 IP 排序
    def rank(item):
        ip, alias = item
        physical = 0 if ("以太网" in alias or "ethernet" in alias.lower()) else 1
        return (physical, ip)
    real.sort(key=rank)
    if real:
        return [ip for ip, _ in real]
    # 兜底（评审 q1-5）：虚拟网卡环境下过滤后可能为空，不能返回空列表
    # 让玩家无从选择——退回所有非回环地址，并交前端提示。
    fallback = [ip for ip, _ in candidates
                if not ip.startswith("127.") and not ip.startswith("169.254.")]
    return sorted(set(fallback))


def build_status():
    # 遥测 MMF 是懒加载的：若 /status 先于 /telemetry 被请求，STATE 还是空的。
    # 先触发一次 get_state() 确保已 open，避免把健康服务误报为离线。
    try:
        telemetry_server.get_state()
    except Exception:
        pass
    with _lock_snapshot():
        jpeg = mjpeg_server._latest["jpeg"]
        ts = mjpeg_server._latest["ts"]
    streaming = bool(jpeg) and (time.time() - ts) < 3
    proc = mjpeg_server._proc
    # 遥测判活：以 MMF 已打开且 REVID 校验通过为准（与 get_state 的 online 不同，
    # 游戏在车库 paused 时 online 可能为 false，但服务本身仍是健康的）。
    checks = {
        "telemetry": {"ok": bool(telemetry_server.STATE["rev_ok"] and telemetry_server.STATE["addr"] is not None)},
        "key": {"ok": True, "backend": key_server.BACKEND},
        "mjpeg": {"ok": streaming, "streaming": streaming},
        "tile": {"ok": True},
    }
    return {
        "ok": all(v["ok"] for v in checks.values()),
        "service": "ets2-cockpit-host",
        "version": VERSION,
        "backend": key_server.BACKEND,
        "ffmpeg": {"ok": bool(proc and proc.poll() is None), "pid": proc.pid if proc else None},
        "services": checks,
        "keymap": key_server.KEYMAP_INFO.get("summary", {}),
        "lan_ips": get_lan_ips(),
        "stream_clients": STREAM_CLIENTS,
    }


def _lock_snapshot():
    """返回 mjpeg 锁的上下文管理器，避免重复写 with 语句。"""
    return mjpeg_server._lock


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


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def _send_json(self, code, obj, cors=True):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        if cors:
            self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self):
        try:
            n = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            n = 0
        return self.rfile.read(n) if n > 0 else b""

    def _handle_keymap(self):
        """查看/修改键位自适应映射。POST body: {"keymap":{"airhorn":"j"}}"""
        import ets2_keymap as km
        if self.command == "POST":
            try:
                body = json.loads(self._read_body().decode("utf-8"))
                mapping = body.get("keymap", body)
                if not isinstance(mapping, dict):
                    raise ValueError("keymap 必须是对象")
                saved = km.save_user_override(mapping)
                key_server.rebuild_keymap(user_override=mapping)
                return self._send_json(200, {
                    "ok": True, "saved": saved,
                    "keymap": km.describe(key_server.KEYMAP_INFO)})
            except Exception as e:
                return self._send_json(400, {"ok": False, "error": str(e)})
        return self._send_json(200, {
            "ok": True,
            "keymap": km.describe(key_server.KEYMAP_INFO),
            "available_keys": sorted(km.ETS2_KEY_TO_VK.keys()),
        })

    def _handle_key(self, p, q):
        name = q.get("k", "")
        if p.path == "/release":
            ok, msg = key_server.release(name)
        elif q.get("hold") in ("1", "true"):
            ok, msg = key_server.press(name)
        else:
            try:
                ok, msg = key_server.tap(name, int(q.get("ms", "90")))
            except ValueError:
                ok, msg = False, "invalid ms"
        return self._send_json(200 if ok else 400, {"ok": ok, "msg": msg})

    def _handle_navmap_ensure(self, q):
        """呼出/收起游戏内导航面板（F3）。

        F3 是开关，自动按有"关掉用户正在看的导航"的风险，因此默认不改变游戏状态：
          - 不带 force：只回报当前裁切区亮度，供 App 判断是否需要在界面上提示；
          - 带 force=1：真的按一次 F3（由 App 上的「呼出导航」按钮显式发起）。
        """
        force = str(q.get("force", "")).lower() in ("1", "true", "yes")
        before = mjpeg_server.nav_mean_luma()
        if not force:
            return self._send_json(200, {
                "ok": True, "pressed": False,
                "luma": None if before is None else round(before, 1),
                "crop": mjpeg_server.NAV_CROP,
            })
        key_server.tap("hud", 120)
        after = before
        for _ in range(8):
            time.sleep(0.35)
            after = mjpeg_server.nav_mean_luma()
            if after is not None and after >= 8:
                break
        return self._send_json(200, {
            "ok": True, "pressed": True,
            "before": None if before is None else round(before, 1),
            "after": None if after is None else round(after, 1),
            "crop": mjpeg_server.NAV_CROP,
        })

    def _handle_navmap(self, q):
        """导航地图 MJPEG：抓游戏窗口里的导航区域，单帧源多连接共享。"""
        if q.get("frame") in ("1", "true"):
            jpeg, ts = mjpeg_server.nav_state()
            if not jpeg:
                return self._send_json(503, {"error": "nav not ready"})
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Content-Length", str(len(jpeg)))
            self.end_headers()
            self.wfile.write(jpeg)
            return
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        self.send_header("Pragma", "no-cache")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        last_ts = 0
        try:
            while True:
                jpeg, ts = mjpeg_server.nav_state()
                if jpeg and ts != last_ts:
                    last_ts = ts
                    self.wfile.write(b"--frame\r\n")
                    self.wfile.write(b"Content-Type: image/jpeg\r\n")
                    self.wfile.write(b"Content-Length: " + str(len(jpeg)).encode() + b"\r\n\r\n")
                    self.wfile.write(jpeg)
                    self.wfile.write(b"\r\n")
                    self.wfile.flush()
                else:
                    time.sleep(0.08)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _handle_stream(self):
        """MJPEG 长连接：单 ffmpeg 帧源，多连接共享；带半开连接回收。

        评审 q1-6 / q2-3 要求：ThreadingHTTPServer 每连接一线程，客户端
        拔 WiFi/杀 app 时 TCP 可能半开不抛错，需主动探测并回收线程。
        机制：每次发帧后 select 检测连接可读性——若可读但 recv 返回空，
        说明对端已关闭，立即退出线程。
        """
        global STREAM_CLIENTS
        with STREAM_LOCK:
            STREAM_CLIENTS += 1
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        self.send_header("Pragma", "no-cache")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        last_ts = 0
        last_probe = 0
        try:
            while True:
                with mjpeg_server._lock:
                    jpeg = mjpeg_server._latest["jpeg"]
                    ts = mjpeg_server._latest["ts"]
                if jpeg and ts != last_ts:
                    last_ts = ts
                    self.wfile.write(b"--frame\r\n")
                    self.wfile.write(b"Content-Type: image/jpeg\r\n")
                    self.wfile.write(b"Content-Length: " + str(len(jpeg)).encode() + b"\r\n\r\n")
                    self.wfile.write(jpeg)
                    self.wfile.write(b"\r\n")
                    self.wfile.flush()
                else:
                    time.sleep(1.0 / (mjpeg_server.FPS * 2))
                # 每 3 秒探测一次半开连接（对端关闭时 recv 立刻返回 b""）
                now = time.time()
                if now - last_probe >= 3:
                    last_probe = now
                    try:
                        import select
                        ready, _, _ = select.select([self.connection], [], [], 0)
                        if ready:
                            self.connection.setblocking(False)
                            try:
                                if not self.connection.recv(1, socket.MSG_PEEK):
                                    break
                            finally:
                                self.connection.setblocking(True)
                    except (OSError, ValueError):
                        break
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            with STREAM_LOCK:
                STREAM_CLIENTS = max(0, STREAM_CLIENTS - 1)

    def _handle_tile(self, path):
        parts = path.strip("/").split("/")
        if len(parts) == 4 and parts[0] == "tile" and parts[3].endswith(".png"):
            z, x, y = parts[1], parts[2], parts[3][:-4]
            if z.isdigit() and x.isdigit() and y.isdigit():
                data = tile_proxy.fetch_tile(z, x, y)
                if data:
                    self.send_response(200)
                    self.send_header("Content-Type", "image/png")
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.send_header("Cache-Control", "public, max-age=604800")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
        self.send_response(404)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _dispatch(self):
        p = urlparse(self.path)
        path = p.path
        q = {k: v[0] for k, v in parse_qs(p.query).items()}
        if path in ("/telemetry",):
            return self._send_json(200, telemetry_server.get_state())
        if path == "/ping":
            return self._send_json(200, {"ok": True, "mmf": telemetry_server.MMF_NAME})
        if path in ("/status", "/health"):
            return self._send_json(200, build_status())
        if path in ("/key", "/release"):
            return self._handle_key(p, q)
        if path == "/key/reload":
            ok = key_server.rebuild_keymap()
            return self._send_json(200, {"ok": True, "reloaded": ok, "keymap": key_server.KEYMAP_INFO})
        if path == "/keymap":
            return self._handle_keymap()
        if path == "/stream":
            return self._handle_stream()
        if path == "/navmap":
            return self._handle_navmap(q)
        if path == "/navmap/ensure":
            return self._handle_navmap_ensure(q)
        if path == "/navmap/crop":
            if "x" in q or "w" in q:
                ok = mjpeg_server.save_nav_crop(q)
                return self._send_json(200 if ok else 400, {"ok": ok, "crop": mjpeg_server.NAV_CROP})
            return self._send_json(200, {"crop": mjpeg_server.NAV_CROP})
        if path.startswith("/tile/"):
            return self._handle_tile(path)
        return self._send_json(404, {"error": "not found"})

    def do_GET(self):
        self._dispatch()

    def do_POST(self):
        self._dispatch()

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Content-Length", "0")
        self.end_headers()


def watchdog_loop():
    """检查 ffmpeg 存活（reader_loop 自重启）与遥测 MMF 有效性。"""
    while not STOP.is_set():
        STOP.wait(5)
        if STOP.is_set():
            break
        proc = mjpeg_server._proc
        if MJPEG_ON and proc and proc.poll() is not None:
            print("[看门狗] ffmpeg 退出，reader_loop 将重启", flush=True)
        if telemetry_server.STATE["addr"] is None:
            # 下次 /telemetry 请求会尝试重开；这里只记日志
            pass


def main():
    global MJPEG_ON, SERVER
    MJPEG_ON = "--no-mjpeg" not in sys.argv
    if "--status" in sys.argv:
        try:
            import urllib.request
            with urllib.request.urlopen("http://127.0.0.1:%d/status" % PORT, timeout=2) as r:
                print(json.dumps(json.load(r), ensure_ascii=False, indent=2))
        except Exception as e:
            print("网关未运行: %s" % e)
        return

    if port_open(PORT):
        print("端口 %d 已被占用（可能已有宿主在运行），启动中止。" % PORT, flush=True)
        sys.exit(1)

    backend = key_server.init_backend()
    print("按键后端: %s" % backend, flush=True)

    if MJPEG_ON:
        mjpeg_server.start_ffmpeg()
        threading.Thread(target=mjpeg_server.reader_loop, name="mjpeg-reader", daemon=True).start()
        mjpeg_server.start_nav()

    threading.Thread(target=watchdog_loop, name="watchdog", daemon=True).start()

    SERVER = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    ips = get_lan_ips()
    print("=" * 60, flush=True)
    print("欧卡中控单机网关 v%s（PID=%d）" % (VERSION, os.getpid()), flush=True)
    print("  唯一端口 http://0.0.0.0:%d" % PORT, flush=True)
    print("  平板访问 http://<下方IP>:%d  （设置页手填用）" % PORT, flush=True)
    for ip in ips:
        print("    -> http://%s:%d" % (ip, PORT), flush=True)
    print("  路径 /telemetry /key /stream /tile/{z}/{x}/{y}.png /status", flush=True)
    print("=" * 60, flush=True)

    try:
        SERVER.serve_forever(poll_interval=0.3)
    except KeyboardInterrupt:
        pass
    finally:
        STOP.set()
        if SERVER:
            SERVER.shutdown()
            SERVER.server_close()
        proc = mjpeg_server._proc
        if proc and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass
        print("网关已退出", flush=True)


if __name__ == "__main__":
    main()
