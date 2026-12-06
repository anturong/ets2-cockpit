/**
 * 欧卡中控成品桥接层（WebView）—— 去 SimHub 版
 *
 * 原参考页 HTML / CSS / JS 交互全部保留，本脚本只做三件事：
 *   1. 轮询 PC 端遥测服务 8890 /telemetry，把 18 业务字段写到界面对应位置（只读遥测）
 *   2. 把按键页按钮点击转成统一网关 /key?k= 注入（Interception，键位自适应）
 *   3. 把轮询结果暴露到 window.__ets2T，供 map.js 共用（避免双份 500ms 请求）
 *
 * 连接状态以小圆点显示在顶部状态条右侧。
 * 本文件不再依赖 SimHub（无 WS 8889、无 djson、无 CU 帧）。
 */
(function () {
  "use strict";

  // 统一从 config.js 取宿主地址（契约 v2）；单端口，所有路径都在同一 host 下。
  function host() { return window.__ETS2_HOST || "http://127.0.0.1:8890"; }
  function apiUrl(path) { return host() + path; }
  function keyUrl(path) { return host() + path; }
  // 暴露给 map.js 复用同一套地址
  window.__ets2ApiBase = function () { return host(); };

  var POLL_MS = 500;
  var TIMEOUT_MS = 1200;

  // 遥测字段 → 界面元素映射（选择器基于原页面结构，无需改 HTML）
  // fmt: text=原样 / num=取数字 / km=千分位+km / eta=分钟转 H:MM / speed=车速
  var FIELD_BIND = [
    { field: "speed_kmh",       sel: ".spd .ring",                          fmt: "num"  }, // 车速
    { field: "speed_limit",     sel: ".spd .txt b",                         fmt: "limit"}, // 限速
    { field: "nav_remaining_km",sel: ".eta .c:nth-child(1) .v b",            fmt: "num"  }, // 剩余里程
    { field: "nav_eta_min",     sel: ".eta .c:nth-child(2) .v b",            fmt: "eta"  }, // 预计用时
    { field: "destination_city",sel: ".rail .jobroute b:last-child",         fmt: "text" }, // 目的地
    { field: "current_city",    sel: ".rail .jobroute b:first-child",        fmt: "text" }, // 起点（SDK citySrc，语义降级）
    { field: "odometer_km",     sel: "#v-truck .kv2 .kvrow:nth-child(1) b",  fmt: "km"   }, // 总里程
    { field: "fuel_pct",        sel: "#v-truck .tiles .tile:nth-child(1) .tv b", fmt: "num" }, // 柴油%
    { field: "retarder_level",  sel: "#retTxt",                              fmt: "ret"  }, // 缓速器档
  ];

  // 原 HTML 按钮 → 统一网关 /key（键位由 PC 端从 controls.sii 自适应）
  var KEY_BIND = [
    { sel: "#sigL",                  key: "left" },      // 左转向
    { sel: "#sigR",                  key: "right" },     // 右转向
    { sel: "#sigH",                  key: "hazard" },    // 危险报警
    { sel: '[data-light="low"]',    key: "light" },     // 近光/大灯（L 循环灯光模式）
    { sel: '[data-light="high"]',   key: "highbeam" },  // 远光
    { sel: '[data-light="beacon"]', key: "beacon" },    // 信标灯
    { sel: '[data-light="fog"]',    key: "light" },     // 雾灯（原版无独立键，走 L 循环）
    { sel: '[data-light="dim"]',    key: "light" },     // 示廓灯（同上，走 L 循环）
    { sel: '[data-key="brake"]',    key: "handbrake" }, // 手刹
    { sel: '[data-key="exhaust"]',  key: "enginebrake" }, // 排气制动
    { sel: '[data-key="couple"]',   key: "attach" },    // 挂车连接（T）
    { sel: "#retUp",                 key: "ret_up" },    // 缓速器 +
    { sel: "#retDown",               key: "ret_down" },  // 缓速器 -
    // 雨刷：ETS2 是 W 键循环（关→间歇→低速→高速），4 档都发 W
    { sel: "#wiperSeg button:nth-child(1)", key: "wiper" },
    { sel: "#wiperSeg button:nth-child(2)", key: "wiper" },
    { sel: "#wiperSeg button:nth-child(3)", key: "wiper" },
    { sel: "#wiperSeg button:nth-child(4)", key: "wiper" },
    // 车门/车窗：ETS2 原版卡车无开车门功能（Walkaround 等 mod 才有），
    // 且 entrdoors 在 controls.sii 里只有手柄语义绑定、无键盘键，无法注入。
    // 差速锁/挂车制动/室内灯同理（仅手柄语义）。这些按钮保留外观但不注入按键。
  ];

  var dot = null;
  var retry = 0;
  var timer = null;
  var pollBusy = false;
  var lastOnline = false;

  function statusDot(kind, title) {
    if (!dot) {
      var conn = document.querySelector(".conn");
      if (!conn) return;
      dot = document.createElement("span");
      dot.id = "hubDot";
      dot.style.cssText = "width:8px;height:8px;border-radius:50%;background:#5B6672;display:inline-block;margin-left:2px";
      conn.appendChild(dot);
    }
    var colors = { off: "#5B6672", wait: "#F2A854", on: "#5FD0A6", bad: "#E4705C" };
    dot.style.background = colors[kind] || colors.off;
    dot.title = title || kind;
    dot.style.cursor = "pointer";
    if (!dot._bound) {
      dot._bound = true;
      dot.addEventListener("click", function () {
        if (window.__ets2ShowSetup) window.__ets2ShowSetup("当前宿主：" + host());
      });
    }
  }

  function firstNumber(s) {
    var m = String(s).match(/-?[\d,]+(?:\.\d+)?/);
    return m ? m[0].replace(/,/g, "") : null;
  }

  function thousands(n) {
    var s = String(Math.round(n));
    return s.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  }

  function etaFmt(min) {
    var m = Math.max(0, Math.round(Number(min) || 0));
    var h = Math.floor(m / 60);
    var mm = m % 60;
    return h > 0 ? h + ":" + (mm < 10 ? "0" : "") + mm : String(mm);
  }

  function fmtValue(v, fmt) {
    if (v === undefined || v === null || v === "") return null;
    switch (fmt) {
      case "text": return String(v);
      case "num":  return firstNumber(v);
      case "km":   return thousands(Number(v) || 0) + " km";
      case "eta":  return etaFmt(v);
      case "limit": return "限速 " + Math.round(Number(v) || 0) + " km/h";
      case "ret":  return (Number(v) || 0) + " 档 · 缓速器";
      default:     return String(v);
    }
  }

  function applyFields(t) {
    FIELD_BIND.forEach(function (b) {
      var el = document.querySelector(b.sel);
      if (!el) return;
      var out = fmtValue(t[b.field], b.fmt);
      if (out !== null) el.textContent = out;
    });
  }

  function poll() {
    if (pollBusy) return;
    pollBusy = true;
    var ctl = new AbortController();
    var to = setTimeout(function () { ctl.abort(); }, TIMEOUT_MS);
    fetch(apiUrl("/telemetry"), { signal: ctl.signal, cache: "no-store" })
      .then(function (r) { return r.json(); })
      .then(function (t) {
        clearTimeout(to);
        pollBusy = false;
        if (!t) return;
        // 暴露给 map.js 共用（含时间戳，map.js 可判断新鲜度）
        window.__ets2T = t;
        window.__ets2TAt = Date.now();
        if (t.online) {
          retry = 0;
          applyFields(t);
          if (!lastOnline || dot) statusDot("on", "已连接 · SDK 遥测");
        } else {
          // 离线：不写数值（保留最后读数），状态点变红并说明原因
          statusDot(t.stale ? "bad" : "wait", t.error || "遥测离线");
        }
        lastOnline = !!t.online;
      })
      .catch(function () {
        clearTimeout(to);
        pollBusy = false;
        statusDot("bad", (window.__ets2Diagnose ? window.__ets2Diagnose() :
          "连不上 PC（" + host() + "）") + " · 点状态点重设地址");
        lastOnline = false;
        retry++;
        // 单端口无备用 IP：连续失败后显式提示重配，不静默回退掩盖故障。
        if (retry === 3 && window.__ets2ShowSetup) {
          window.__ets2ShowSetup("连续 3 次无法连接 " + host() + "。");
        }
      });
  }

  // 通过 PC 端按键服务注入（SendInput + 扫描码，DirectInput 兼容）
  function tapKey(name) {
    if (!name) return;
    try {
      fetch(keyUrl("/key?k=" + encodeURIComponent(name)), { cache: "no-store" }).catch(function () {});
    } catch (e) {}
  }

  function bindKeys() {
    KEY_BIND.forEach(function (b) {
      var els = document.querySelectorAll(b.sel);
      for (var i = 0; i < els.length; i++) {
        (function (el) {
          el.addEventListener("click", function () { tapKey(b.key); });
        })(els[i]);
      }
    });
  }

  // 等原页面脚本跑完再绑定，避免干扰其 click 状态切换
  function boot() {
    statusDot("wait", "连接中…");
    bindKeys();
    poll();
    timer = setInterval(poll, POLL_MS);
    document.addEventListener("visibilitychange", function () {
      if (!document.hidden) poll();
    });
  }
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
