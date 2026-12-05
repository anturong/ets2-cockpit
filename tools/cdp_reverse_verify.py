#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CDP 真实读数验证：把页面写死的 192.168.3.200:8890 请求改写到
127.0.0.1:8890，经 adb reverse 到达宿主机真实遥测服务，
验证平板端显示真实 SDK 读数（非 mock）。

前置：
  adb reverse tcp:8890 tcp:8890
  adb forward tcp:9223 localabstract:webview_devtools_remote_<PID>

用法：python cdp_reverse_verify.py
依赖：websocket-client
"""
import json
import sys
import time
import urllib.request

import websocket

BASE = "http://127.0.0.1:9223"
ORIGIN = "192.168.3.200:8890"
MIRROR = "http://127.0.0.1:8890/telemetry"

STATE_JS = r"""
(function(){
  function txt(s){var e=document.querySelector(s);return e?(e.textContent||'').trim():null;}
  var m=document.getElementById('ets2LiveMarker');
  var dot=document.getElementById('hubDot');
  var t=window.__ets2T||{};
  return JSON.stringify({
    dot: dot?{color:dot.style.background,title:dot.title}:null,
    shared: {
      online:t.online, sdkActive:t.sdkActive, revision:t.revision,
      speed:t.speed_kmh, rpm:t.rpm, gear:t.gear,
      fuel_pct:t.fuel_pct, odo:t.odometer_km,
      dest:t.destination_city, src:t.current_city, truck:t.truck_name,
      coordX:t.coordinateX, coordZ:t.coordinateZ, limit:t.speed_limit,
      at: window.__ets2TAt
    },
    bind: {
      speed:txt('.spd .ring'), limit:txt('.spd .txt b'),
      remain:txt('.eta .c:nth-child(1) .v b'), eta:txt('.eta .c:nth-child(2) .v b'),
      dest:txt('.rail .jobroute b:last-child'), src:txt('.rail .jobroute b:first-child'),
      odo:txt('#v-truck .kv2 .kvrow:nth-child(1) b'),
      fuel:txt('#v-truck .tiles .tile:nth-child(1) .tv b')
    },
    marker: m?{left:m.style.left,top:m.style.top,opacity:m.style.opacity,
               label:(m.lastChild&&m.lastChild.textContent)||''}:null
  });
})()
"""


def get_page():
    with urllib.request.urlopen(BASE + "/json/list", timeout=5) as r:
        ts = json.load(r)
    pages = [t for t in ts if t.get("type") == "page"]
    if not pages:
        raise RuntimeError("no page target")
    return pages[0]


class CDP:
    def __init__(self, url):
        self.ws = websocket.create_connection(url, timeout=10, suppress_origin=True)
        self.n = 0
        self.events = []

    def send(self, method, params=None):
        self.n += 1
        mid = self.n
        self.ws.send(json.dumps({"id": mid, "method": method,
                                 "params": params or {}}, ensure_ascii=False))
        return mid

    def call(self, method, params=None, timeout=10):
        mid = self.send(method, params)
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                msg = json.loads(self.ws.recv())
            except websocket.WebSocketTimeoutException:
                break
            if msg.get("id") == mid:
                return msg
            self.events.append(msg)
        raise TimeoutError(method)

    def close(self):
        self.ws.close()


def evaluate(cdp, expr):
    msg = cdp.call("Runtime.evaluate", {
        "expression": expr, "returnByValue": True, "awaitPromise": True})
    return msg.get("result", {}).get("result", {}).get("value")


PROBE_JS = (
    "fetch('http://127.0.0.1:8890/telemetry',{cache:'no-store'})"
    ".then(function(r){return r.json()})"
    ".then(function(t){return JSON.stringify({ok:true,online:t.online,"
    "sdkActive:t.sdkActive,revision:t.revision,truck:t.truck_name,"
    "speed:t.speed_kmh,dest:t.destination_city,src:t.current_city,"
    "coordX:t.coordinateX,coordZ:t.coordinateZ,fuel:t.fuel_pct})})"
    ".catch(function(e){return JSON.stringify({ok:false,error:String(e)})})"
)


def main():
    page = get_page()
    print("PAGE:", page.get("title"))
    cdp = CDP(page["webSocketDebuggerUrl"])
    try:
        # ---- 阶段 A：确认 adb reverse 通道把宿主机 8890 映射到 127.0.0.1 ----
        print("REVERSE_PROBE:", evaluate(cdp, PROBE_JS))

        # ---- 阶段 B：改写页面 192.168.3.200:8890 请求 -> 127.0.0.1:8890 ----
        # 拦截页面所有对 192.168.3.200:8890 的请求（telemetry / health）
        cdp.call("Fetch.enable", {"patterns": [
            {"urlPattern": "*%s*" % ORIGIN, "requestStage": "Request"},
        ]})

        rewritten = 0
        deadline = time.time() + 6
        while time.time() < deadline and rewritten < 8:
            try:
                msg = json.loads(cdp.ws.recv())
            except websocket.WebSocketTimeoutException:
                continue
            if msg.get("method") == "Fetch.requestPaused":
                p = msg["params"]
                rid = p["requestId"]
                url = p.get("request", {}).get("url", "")
                new_url = url.replace(ORIGIN, "127.0.0.1:8890")
                cdp.send("Fetch.continueRequest", {
                    "requestId": rid, "url": new_url,
                })
                rewritten += 1
                print("REWROTE:", url, "->", new_url)
        print("REWRITTEN_TOTAL:", rewritten)

        time.sleep(0.6)
        print("LIVE_STATE:", evaluate(cdp, STATE_JS))
        cdp.call("Fetch.disable")
    finally:
        cdp.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
