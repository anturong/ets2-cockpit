#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CDP 深度验证：按键注入到 8894 + 在线态渲染与地图 marker。

用法：python cdp_verify_full.py
依赖：websocket-client
"""
import base64
import json
import sys
import time
import urllib.request

import websocket

from test_config import telemetry_url

BASE = "http://127.0.0.1:9223"

MOCK_ONLINE = {
    "speed_kmh": 88.5, "rpm": 1450, "gear": 12,
    "fuel_pct": 42.5, "fuel_l": 315.2, "damage_pct": 3.1,
    "odometer_km": 184320.5, "trip_distance_km": 620,
    "nav_remaining_km": 128.4, "nav_eta_min": 102.5,
    "speed_limit": 90, "destination_city": "汉诺威",
    "current_city": "卡塞尔", "truck_name": "Scania R730",
    "lights_on": True, "handbrake": False, "retarder_level": 2,
    "throttle_pct": 34.0,
    "speed": 24.58, "coordinateX": 12000, "coordinateZ": -8500,
    "rotationY": 1.57, "cityDst": "汉诺威", "citySrc": "卡塞尔",
    "online": True, "sdkActive": True, "revision": 12,
    "stale": False, "source": "cdp-mock",
}

STATE_JS = r"""
(function(){
  function txt(s){var e=document.querySelector(s);return e?(e.textContent||'').trim():null;}
  var m=document.getElementById('ets2LiveMarker');
  var dot=document.getElementById('hubDot');
  var t=window.__ets2T||{};
  return JSON.stringify({
    dot: dot?{color:dot.style.background,title:dot.title}:null,
    shared: {online:t.online, speed:t.speed_kmh, dest:t.destination_city,
             coordX:t.coordinateX, coordZ:t.coordinateZ},
    bind: {
      speed:txt('.spd .ring'), limit:txt('.spd .txt b'),
      remain:txt('.eta .c:nth-child(1) .v b'), eta:txt('.eta .c:nth-child(2) .v b'),
      dest:txt('.rail .jobroute b:last-child'), src:txt('.rail .jobroute b:first-child'),
      odo:txt('#v-truck .kv2 .kvrow:nth-child(1) b'),
      fuel:txt('#v-truck .tiles .tile:nth-child(1) .tv b'),
      retarder:txt('#retTxt')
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

    def pump(self, seconds):
        deadline = time.time() + seconds
        while time.time() < deadline:
            try:
                self.events.append(json.loads(self.ws.recv()))
            except websocket.WebSocketTimeoutException:
                break

    def close(self):
        self.ws.close()


def evaluate(cdp, expr):
    msg = cdp.call("Runtime.evaluate", {
        "expression": expr, "returnByValue": True, "awaitPromise": True})
    return msg.get("result", {}).get("result", {}).get("value")


def main():
    page = get_page()
    print("PAGE:", page.get("title"))
    cdp = CDP(page["webSocketDebuggerUrl"])
    try:
        # ---- 阶段 A：按键注入验证 ----
        cdp.call("Network.enable")
        cdp.events.clear()
        evaluate(cdp, "(function(){var e=document.querySelector('#sigL');if(e)e.click();})()")
        cdp.pump(1.5)
        hits = [e for e in cdp.events
                if e.get("method") == "Network.requestWillBeSent"
                and "8894" in e.get("params", {}).get("request", {}).get("url", "")]
        print("KEY_8894_REQUESTS:", len(hits))
        for h in hits[:3]:
            print("  ", h["params"]["request"]["url"])
        cdp.call("Network.disable")

        # ---- 阶段 B：Fetch 拦截注入在线数据，验证渲染 ----
        body = json.dumps(MOCK_ONLINE, ensure_ascii=False)
        cdp.call("Fetch.enable", {"patterns": [
            {"urlPattern": "*8890/telemetry*", "requestStage": "Request"}]})
        cdp.events.clear()
        # 触发一次页面内主动 fetch，让拦截进入（非阻塞，避免 awaitPromise 卡死）
        cdp.send("Runtime.evaluate", {
            "expression": "fetch('%s',{cache:'no-store'}).then(function(r){return r.json()}).catch(function(){})" % telemetry_url(),
            "returnByValue": False,
        })
        fulfilled = 0
        deadline = time.time() + 5
        while time.time() < deadline:
            try:
                msg = json.loads(cdp.ws.recv())
            except websocket.WebSocketTimeoutException:
                break
            if msg.get("method") == "Fetch.requestPaused":
                rid = msg["params"]["requestId"]
                cdp.send("Fetch.fulfillRequest", {
                    "requestId": rid, "responseCode": 200,
                    "responseHeaders": [
                        {"name": "Content-Type", "value": "application/json"},
                        {"name": "Access-Control-Allow-Origin", "value": "*"},
                    ],
                    "body": base64.b64encode(body.encode("utf-8")).decode("ascii"),
                })
                fulfilled += 1
                if fulfilled >= 6:
                    break
        print("FETCH_FULFILLED:", fulfilled)
        # 保持拦截生效，立即读取在线态（bridge.js 已应用在线数据）
        time.sleep(0.3)
        print("ONLINE_STATE:", evaluate(cdp, STATE_JS))
        cdp.call("Fetch.disable")
    finally:
        cdp.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
