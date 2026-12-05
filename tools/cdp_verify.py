#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""通过 CDP 验证 Android WebView 中的欧卡中控页面（去 SimHub 链路）。"""
import json
import sys
import urllib.request

import websocket

from test_config import telemetry_url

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

    def evaluate(self, expr):
        self.n += 1
        mid = self.n
        self.ws.send(json.dumps({
            "id": mid,
            "method": "Runtime.evaluate",
            "params": {"expression": expr, "returnByValue": True, "awaitPromise": True},
        }, ensure_ascii=False))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == mid:
                return msg

    def close(self):
        self.ws.close()


STATE_JS = r"""
(function(){
  function q(s){ return document.querySelector(s); }
  function txt(s){ var e=q(s); return e ? (e.textContent||'').trim() : null; }
  var t = window.__ets2T || null;
  var dot = document.getElementById('hubDot');
  var marker = document.getElementById('ets2LiveMarker');
  var vis = [].slice.call(document.querySelectorAll('.page,.view')).filter(function(v){
    return getComputedStyle(v).display !== 'none';
  }).map(function(v){ return v.id || v.className; });
  return JSON.stringify({
    title: document.title,
    shared: !!t,
    sharedAt: window.__ets2TAt || 0,
    ageMs: window.__ets2TAt ? (Date.now()-window.__ets2TAt) : null,
    online: t ? t.online : null,
    stale: t ? !!t.stale : null,
    error: t ? t.error : null,
    fieldCount: t ? Object.keys(t).length : 0,
    sample: t ? {speed:t.speed_kmh,rpm:t.rpm,gear:t.gear,fuel:t.fuel_pct,
                 odo:t.odometer_km,dest:t.destination_city,truck:t.truck_name} : null,
    dot: dot ? {color:dot.style.background, title:dot.title} : null,
    bind: {
      speed: txt('.spd .ring'),
      limit: txt('.spd .txt b'),
      remain: txt('.eta .c:nth-child(1) .v b'),
      eta: txt('.eta .c:nth-child(2) .v b'),
      dest: txt('.rail .jobroute b:last-child'),
      src: txt('.rail .jobroute b:first-child'),
      odo: txt('#v-truck .kv2 .kvrow:nth-child(1) b'),
      fuel: txt('#v-truck .tiles .tile:nth-child(1) .tv b'),
      retarder: txt('#retTxt')
    },
    visibleViews: vis,
    marker: marker ? {left:marker.style.left, top:marker.style.top} : null,
    scripts: [].slice.call(document.scripts).map(function(s){
      return s.getAttribute('src');
    }).filter(Boolean)
  });
})()
"""

FETCH_JS = """
(async function(){
  try{
    var r = await fetch('%s',{cache:'no-store'});
    var t = await r.json();
    return JSON.stringify({ok:true, status:r.status, online:t.online, keys:Object.keys(t).length});
  }catch(e){ return JSON.stringify({ok:false, error:String(e)}); }
})()
""" % telemetry_url()


def show(label, msg):
    res = msg.get("result", {})
    if "exceptionDetails" in res:
        print(label, "EXCEPTION:", json.dumps(res["exceptionDetails"], ensure_ascii=False))
        return
    print(label, res.get("result", {}).get("value"))


def main():
    page = get_page()
    print("PAGE:", page.get("title"), page.get("url"))
    cdp = CDP(page["webSocketDebuggerUrl"])
    try:
        show("STATE:", cdp.evaluate(STATE_JS))
        show("FETCH:", cdp.evaluate(FETCH_JS))
        show("CLICK:", cdp.evaluate(
            "(function(){var e=document.querySelector('#sigL');"
            "if(!e) return 'NO_BTN'; e.click(); return 'CLICKED';})()"
        ))
    finally:
        cdp.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
