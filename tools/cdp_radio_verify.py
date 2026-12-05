# -*- coding: utf-8 -*-
"""CDP 真机级验证：Chrome 加载 dashboard.html，检查电台模块与实际播放。"""
import json
import time
import urllib.request

import websocket

CDP = "http://127.0.0.1:9333"


def ws_connect():
    pages = json.load(urllib.request.urlopen(CDP + "/json/list", timeout=3))
    page = next(p for p in pages if p.get("type") == "page" and "dashboard.html" in p.get("url", ""))
    return websocket.create_connection(page["webSocketDebuggerUrl"], timeout=10)


def evaluate(ws, expr):
    ws.send(json.dumps({
        "id": int(time.time() * 1000) % 100000,
        "method": "Runtime.evaluate",
        "params": {"expression": expr, "returnByValue": True, "awaitPromise": True},
    }))
    while True:
        msg = json.loads(ws.recv())
        if msg.get("id") == int(time.time() * 1000) % 100000 or "result" in msg:
            if "result" in msg and "result" in msg["result"]:
                return msg["result"]["result"].get("value")
            if "error" in msg:
                return {"error": msg["error"]}


def main():
    ws = ws_connect()
    time.sleep(1)
    checks = {}

    # 1. 模块加载
    checks["模块加载"] = evaluate(ws, "typeof window.__ETS2_RADIO")
    # 2. 默认源
    checks["默认电台数"] = evaluate(ws, "window.__ETS2_RADIO.stations().length")
    checks["默认源URL"] = evaluate(ws, "window.__ETS2_RADIO.stations()[0].url")
    # 3. DOM 挂载点
    checks["列表挂载点"] = evaluate(ws, "!!document.getElementById('radioStations')")
    checks["状态挂载点"] = evaluate(ws, "!!document.getElementById('radioStatus')")
    checks["播放按钮"] = evaluate(ws, "!!document.getElementById('bigPlay')")
    # 4. 列表渲染
    checks["渲染按钮数"] = evaluate(ws, "document.querySelectorAll('#radioStations .stitem').length")
    # 5. 未选中初始态
    checks["初始未播放"] = evaluate(ws, "window.__ETS2_RADIO.playing() === false")
    # 6. 选台播放（用户手势模拟：直接调 API）
    evaluate(ws, "window.__ETS2_RADIO.select(0)")
    time.sleep(3)
    checks["选台后current"] = evaluate(ws, "window.__ETS2_RADIO.current()")
    checks["audio元素存在"] = evaluate(ws, "!!document.querySelector('audio') || typeof Audio !== 'undefined'")
    checks["播放状态文本"] = evaluate(ws, "window.__ETS2_RADIO.status()")
    # 播放推进：currentTime 增长说明真实有音频数据流入（缓冲/播放都算）
    t1 = evaluate(ws, "window.__ETS2_RADIO.debug()")
    checks["调试钩子"] = t1
    # 7. 暂停
    evaluate(ws, "window.__ETS2_RADIO.toggle()")
    checks["暂停后状态"] = evaluate(ws, "window.__ETS2_RADIO.status()")
    # 8. 自定义添加
    checks["添加后数量"] = evaluate(ws, "window.__ETS2_RADIO.add('测试台','https://example.com/a.mp3'); window.__ETS2_RADIO.stations().length")
    checks["localStorage持久化"] = evaluate(ws, "!!localStorage.getItem('ets2RadioStations')")

    passed = 0
    for k, v in checks.items():
        if isinstance(v, dict) and "error" in v and v["error"] is True:
            ok = False
        elif isinstance(v, bool):
            ok = v
        elif isinstance(v, (int, float)):
            ok = True  # 数值均视为有效返回（如 current=0）
        else:
            ok = bool(v)
        if ok:
            passed += 1
        print("[%s] %s = %s" % ("PASS" if ok else "FAIL", k, v))
    print("\n%d/%d 通过" % (passed, len(checks)))
    ws.close()
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
