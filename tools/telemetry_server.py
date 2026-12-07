# -*- coding: utf-8 -*-
"""ETS2 遥测 HTTP 服务（去 SimHub 后的主数据链路）。

读取 Local\\SCSTelemetry 共享内存，输出 18 个业务遥测字段 + 坐标，供平板 WebView 轮询。
端口 8890（避开 8889 已弃用 / WebRTC 8891 / RTSP 8554 / Resilio 8888）。

端点：
    GET /telemetry  -> 全字段遥测 JSON（业务契约见下）
    GET /health     -> 汇总探测 8890/8893/8894/8554/8891
    GET /ping       -> {"ok": true}

业务字段契约（字段名/类型/单位/fallback）：
  speed_kmh         number  km/h  0    m/s -> km/h（保留符号，倒挡为负）
  rpm               number  rpm   0
  gear              number  —     0    倒挡为负，0=空挡
  fuel_pct          number  %     0    fuel/fuelCapacity*100，除零保护
  fuel_l            number  L     0
  damage_pct        number  %     0    max(wearEngine..wearWheels)*100
  odometer_km       number  km    0
  trip_distance_km  number  km    0    plannedDistanceKm（任务里程，语义待实测）
  nav_remaining_km  number  km    0    routeDistance(m)/1000
  nav_eta_min       number  min   0    routeTime(s)/60
  speed_limit       number  km/h  0    m/s -> km/h
  destination_city  string  —     "—" cityDst（修正偏移 2748）
  current_city      string  —     "—" ⚠SDK 无此字段，暂填 citySrc（任务起点），
                                      语义降级；待产品拍板建城市库反查或改标起点
  truck_name        string  —     "—"
  lights_on         bool    —     false  = beamLow OR beamHigh OR parking
  handbrake         bool    —     false  parkBrake
  retarder_level    number  档    0    retarderBrake（0 基）
  throttle_pct      number  %     0    gameThrottle*100（有效值；userThrottle 另存）

判活：sdkActive=false 或 time 停滞（>3s 未变）或 REVID 不符 -> online:false + error。
句柄：游戏重启后共享内存重建，检测到失效自动重开 MMF。
"""
import json
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from telemetry_reader import (
    open_mmf, close_mmf, read_raw, check_revision,
    MMF_NAME, EXPECTED_REVID,
)

PORT = 8890
STALE_SEC = 3.0
STATE = {
    "h": None, "addr": None, "lock": threading.Lock(),
    "last_time": 0, "last_change": 0.0, "rev_ok": False,
}

# 业务字段 fallback 快照（供 UI 在 online:false 时取用）
FALLBACK = {
    "speed_kmh": 0, "rpm": 0, "gear": 0, "fuel_pct": 0, "fuel_l": 0,
    "damage_pct": 0, "odometer_km": 0, "trip_distance_km": 0,
    "nav_remaining_km": 0, "nav_eta_min": 0, "speed_limit": 0,
    "destination_city": "—", "current_city": "—", "truck_name": "—",
    "lights_on": False, "handbrake": False, "retarder_level": 0,
    "throttle_pct": 0,
}


def _reopen():
    """(重)开共享内存，并校验 REVID。"""
    h, addr = open_mmf()
    STATE["h"], STATE["addr"] = h, addr
    if addr is None:
        STATE["rev_ok"] = False
        return False, "共享内存不可用（游戏未运行或插件未加载）"
    ok, rev = check_revision(addr)
    STATE["rev_ok"] = ok
    if not ok:
        close_mmf(h, addr)
        STATE["h"], STATE["addr"] = None, None
        return False, "插件 REVID=%d 与期望 %d 不符，拒绝读取" % (rev, EXPECTED_REVID)
    STATE["last_time"] = 0
    STATE["last_change"] = time.time()
    return True, None


def _kmh(v):
    """m/s -> km/h，保留符号。"""
    return round(v * 3.6, 1)


def build_business(raw):
    """把原始 SDK 值组装为 18 业务字段 + 兼容字段。"""
    cap = raw.get("fuelCapacity", 0) or 0
    fuel = raw.get("fuel", 0) or 0
    fuel_pct = round(fuel / cap * 100, 1) if cap > 0 else 0
    wears = [raw.get(k, 0) or 0 for k in
             ("wearEngine", "wearTransmission", "wearCabin", "wearChassis", "wearWheels")]
    damage_pct = round(max(wears) * 100, 1)
    nav_km = round((raw.get("routeDistance", 0) or 0) / 1000.0, 1)
    eta_min = round((raw.get("routeTime", 0) or 0) / 60.0, 1)
    throttle = round((raw.get("gameThrottle", 0) or 0) * 100, 1)
    lights = bool(raw.get("lightsBeamLow") or raw.get("lightsBeamHigh") or raw.get("lightsParking"))

    b = {
        "speed_kmh": _kmh(raw.get("speed", 0)),
        "rpm": round(raw.get("rpm", 0)),
        "gear": raw.get("gear", 0),
        "fuel_pct": fuel_pct,
        "fuel_l": round(fuel, 1),
        "damage_pct": damage_pct,
        "odometer_km": round(raw.get("odometer", 0), 1),
        "trip_distance_km": raw.get("plannedDistanceKm", 0),
        "nav_remaining_km": nav_km,
        "nav_eta_min": eta_min,
        "speed_limit": _kmh(raw.get("speedLimit", 0)),
        "destination_city": raw.get("cityDst") or "—",
        "current_city": raw.get("citySrc") or "—",
        # 稳定城市 ID（slug），导航地图按 ID 匹配，避免本地化显示名失效
        "destination_city_id": raw.get("cityDstId") or "",
        "current_city_id": raw.get("citySrcId") or "",
        "truck_name": raw.get("truckName") or "—",
        "cargo_name": raw.get("cargoName") or raw.get("cargoId") or "—",
        "company_dst": raw.get("companyDst") or "—",
        "lights_on": lights,
        "handbrake": bool(raw.get("parkBrake")),
        "retarder_level": raw.get("retarderBrake", 0),
        "throttle_pct": throttle,
    }
    # 兼容字段：保留了 500ms 轮询的原始字段（map.js 用 speed*3.6 与坐标）
    compat = {
        "speed": raw.get("speed", 0), "coordinateX": raw.get("coordinateX", 0),
        "coordinateY": raw.get("coordinateY", 0), "coordinateZ": raw.get("coordinateZ", 0),
        "rotationX": raw.get("rotationX", 0), "rotationY": raw.get("rotationY", 0),
        "rotationZ": raw.get("rotationZ", 0),         "cityDst": raw.get("cityDst", ""),
        "citySrc": raw.get("citySrc", ""),
        "cityDstId": raw.get("cityDstId", ""),
        "citySrcId": raw.get("citySrcId", ""),
        # 细分字段（供 UI 精确显示灯态/油门双源）
        "lightsBeamLow": bool(raw.get("lightsBeamLow")),
        "lightsBeamHigh": bool(raw.get("lightsBeamHigh")),
        "lightsParking": bool(raw.get("lightsParking")),
        "userThrottle_pct": round((raw.get("userThrottle", 0) or 0) * 100, 1),
    }
    b.update(compat)
    return b


def get_state():
    with STATE["lock"]:
        if STATE["addr"] is None:
            _reopen()
        if STATE["addr"] is None:
            out = dict(FALLBACK)
            out.update({"online": False, "error": "共享内存不可用", "source": "sdk"})
            return out
        try:
            raw = read_raw(STATE["addr"])
        except Exception as e:
            # 游戏重启后旧视图失效：关闭并标记，下次轮询重开
            close_mmf(STATE["h"], STATE["addr"])
            STATE["h"] = STATE["addr"] = None
            out = dict(FALLBACK)
            out.update({"online": False, "error": "共享内存读取失败，将在下次轮询重连: %s" % e,
                        "source": "sdk"})
            return out

        now = time.time()
        t = raw.get("time", 0)
        if t != STATE["last_time"]:
            STATE["last_time"] = t
            STATE["last_change"] = now
        paused = bool(raw.get("paused"))
        # 游戏在车库/菜单暂停时 time 本就不推进，属合法状态，
        # 不能按 time 停滞判 stale，否则会把车库误报成"游戏重启或崩溃"。
        # 真崩溃/退出时共享内存句柄失效，会在上面的 except 分支直接判离线。
        stale = False if paused else (now - STATE["last_change"]) > STALE_SEC
        online = bool(raw.get("sdkActive")) and not stale and STATE["rev_ok"]

        out = build_business(raw)
        out.update({
            "online": online,
            "sdkActive": bool(raw.get("sdkActive")),
            "paused": paused,
            "revision": raw.get("revision"),
            "gameMajor": raw.get("gameMajor"),
            "gameMinor": raw.get("gameMinor"),
            "retarderStepCount": raw.get("retarderStepCount"),
            "stale": stale,
            "source": "sdk",
        })
        if not online:
            if not raw.get("sdkActive"):
                out["error"] = "SDK 未激活（游戏未运行或插件未激活）"
            elif stale:
                out["error"] = "数据停滞（游戏重启或崩溃，time 未更新）"
            else:
                out["error"] = "插件版本不符"
        return out


ENDPOINTS = [
    ("telemetry", 8890, "/ping", "遥测服务"),
    ("rearview", 8893, "/status", "后视服务"),
    ("key", 8894, "/status", "按键服务"),
    ("rtsp", 8554, None, "MediaMTX RTSP"),
    ("webrtc", 8891, None, "MediaMTX WebRTC"),
]


def health():
    result = {"ok": True, "checks": {}}
    for name, port, path, label in ENDPOINTS:
        if path is None:
            # TCP 端口连通性探测（RTSP/WebRTC 无 HTTP 健康端点）
            import socket
            s = socket.socket()
            s.settimeout(0.4)
            try:
                s.connect(("127.0.0.1", port))
                result["checks"][name] = {"ok": True, "port": port, "label": label}
            except Exception:
                result["checks"][name] = {"ok": False, "port": port, "label": label}
                result["ok"] = False
            finally:
                s.close()
        else:
            try:
                url = "http://127.0.0.1:%d%s" % (port, path)
                with urllib.request.urlopen(url, timeout=1.0) as r:
                    result["checks"][name] = {"ok": r.status == 200, "port": port, "label": label}
                    if r.status != 200:
                        result["ok"] = False
            except Exception:
                result["checks"][name] = {"ok": False, "port": port, "label": label}
                result["ok"] = False
    return result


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
        elif self.path.startswith("/health"):
            self._send(200, health())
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
    print("ETS2 遥测服务已启动: http://0.0.0.0:%d/telemetry" % PORT, flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.shutdown()
        close_mmf(STATE["h"], STATE["addr"])


if __name__ == "__main__":
    main()
