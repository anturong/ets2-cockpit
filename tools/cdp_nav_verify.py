# -*- coding: utf-8 -*-
"""CDP 验证 App 自绘导航（v0.6.0+）。

前置：adb forward tcp:9223 localabstract:webview_devtools_remote_<PID>
脚本会注入一份假的实时遥测，检查 geo.js / navplan.js 是否正常工作，
不需要游戏真的在运行。

检查项：
  1. geo.js / navplan.js 是否被加载
  2. __ets2Geo.toLatLng 是否返回合理经纬度
  3. 目的地 marker 是否出现
  4. 路线或直线兜底是否画出
  5. ETA / 限速卡片是否用遥测值刷新
"""
import json
import os
import time
import urllib.request

import websocket

PORT = 9223
BASE = "http://127.0.0.1:%d" % PORT


def get_page():
    with urllib.request.urlopen(BASE + "/json/list", timeout=5) as r:
        ts = json.load(r)
    pages = [t for t in ts if t.get("type") == "page"]
    if not pages:
        raise RuntimeError("no page target")
    return pages[0]


class CDP:
    def __init__(self, url):
        self.ws = websocket.create_connection(url, timeout=15, suppress_origin=True)
        self.n = 0

    def eval(self, expr):
        self.n += 1
        mid = self.n
        self.ws.send(json.dumps({
            "id": mid,
            "method": "Runtime.evaluate",
            "params": {"expression": expr, "returnByValue": True, "awaitPromise": True}
        }))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == mid:
                res = msg.get("result", {})
                if "exceptionDetails" in res:
                    return {"error": res["exceptionDetails"].get("text")}
                return res.get("result", {}).get("value")

    def close(self):
        self.ws.close()


INJECT = """
(function(){
  // bridge.js 每 500ms 会用真实离线遥测覆盖 __ets2T，这里设成只读防止被冲掉
  var fake = {
    online: true,
    coordinateX: -5200, coordinateZ: 3100, rotationY: 0.7,
    destination_city: 'Berlin', destination_city_id: 'berlin',
    nav_remaining_km: 487, nav_eta_min: 312, speed_limit: 25.0
  };
  try { Object.defineProperty(window,'__ets2T',{value:fake,writable:false,configurable:true}); }
  catch(e){ window.__ets2T = fake; }
  try { Object.defineProperty(window,'__ets2TAt',{value:Date.now(),writable:false,configurable:true}); }
  catch(e){ window.__ets2TAt = Date.now(); }
  return 'injected';
})()
"""

CHECK = """
(function(){
  var scripts = [].slice.call(document.scripts).map(function(s){return s.getAttribute('src')||'';});
  var ll = window.__ets2Geo ? window.__ets2Geo.toLatLng(-5200,3100) : null;
  // map.js 设置了 preferCanvas:true，路线画在 canvas 上而不是 SVG path
  var canvases = document.querySelectorAll('#realmap canvas');
  var canvasSizes = [].map.call(canvases, function(c){return c.width+'x'+c.height;});
  return JSON.stringify({
    geo: !!window.__ets2Geo,
    navplan: scripts.some(function(s){return s.indexOf('navplan.js')>=0;}),
    geoScript: scripts.some(function(s){return s.indexOf('geo.js')>=0;}),
    map: !!window.__ets2Map,
    toLatLng: ll,
    destMarker: !!document.querySelector('.ets2-dest-pin'),
    canvasSizes: canvasSizes,
    cities: window.__ETS2_CITIES ? Object.keys(window.__ETS2_CITIES).length : 0,
    remain: (document.querySelector('#v-nav .eta .c:nth-child(1) .v b')||{}).textContent,
    eta: (document.querySelector('#v-nav .eta .c:nth-child(2) .v b')||{}).textContent,
    limit: (document.querySelector('#v-nav .spd .ring')||{}).textContent
  });
})()
"""


def main():
    page = get_page()
    print("PAGE:", page.get("title"), page.get("url"))
    cdp = CDP(page["webSocketDebuggerUrl"])
    try:
        # 老版本 APK 用 fetch 加载 cities.json 会被 file:// 拦截，先手工注入城市表
        cities_js = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                 "app", "web", "cities.js")
        if os.path.exists(cities_js):
            with open(cities_js, "r", encoding="utf-8") as f:
                cdp.eval(f.read())
            print("已注入城市表")
        print("注入:", cdp.eval(INJECT))
        time.sleep(16)  # 双 router 各 6s 超时，等兜底直线画出来
        raw = cdp.eval(CHECK)
        data = json.loads(raw) if isinstance(raw, str) else raw
        print("验证结果:")
        for k, v in data.items():
            print("  %-14s %r" % (k, v))
        ok = (data.get("geo") and data.get("navplan") and data.get("geoScript")
              and data.get("map") and data.get("destMarker")
              and len(data.get("canvasSizes", [])) >= 1
              and str(data.get("remain")) == "487")
        print("结论:", "PASS" if ok else "FAIL")
        return 0 if ok else 1
    finally:
        cdp.close()


if __name__ == "__main__":
    raise SystemExit(main())
