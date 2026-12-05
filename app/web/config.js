/**
 * 欧卡中控 · 统一连接配置（契约 v2）
 *
 * 唯一可编辑源：仓库 app/web/config.js。APK assets 为构建拷贝产物。
 * 对外暴露：
 *   window.__ETS2_HOST        形如 "http://<PC_IP>:8890"（无尾斜杠）
 *   window.__ETS2_HOST_RAW    用户填写的原始 host（IP 或 URL）
 *   window.__ets2SetHost(v)   设置并持久化，返回规范化后的 base
 *   window.__ets2Probe()      Promise<boolean>，校验 /telemetry 业务字段
 *   window.__ets2ShowSetup()  弹出设置浮层
 *
 * 优先级：?host= > localStorage["ets2Host"] > http://127.0.0.1:8890
 * 连通判定必须校验 /telemetry 返回含 online/revision 字段，不能只看 200。
 */
(function () {
  "use strict";

  var DEFAULT = "http://127.0.0.1:8890";
  var PORT = 8890;
  var KEY = "ets2Host";

  function normalize(raw) {
    if (!raw) return DEFAULT;
    var s = String(raw).trim();
    if (!/^https?:\/\//i.test(s)) s = "http://" + s;
    s = s.replace(/\/+$/, "");
    // 补默认端口：http://192.168.1.5 -> http://192.168.1.5:8890
    var m = s.match(/^(https?:\/\/[^/:]+)(:\d+)?$/i);
    if (m && !m[2]) s = m[1] + ":" + PORT;
    return s;
  }

  function readQuery() {
    try {
      var q = new URLSearchParams(location.search).get("host");
      return q || null;
    } catch (e) {
      return null;
    }
  }

  function readStored() {
    try {
      return localStorage.getItem(KEY);
    } catch (e) {
      return null;
    }
  }

  function writeStored(raw) {
    try {
      localStorage.setItem(KEY, raw);
    } catch (e) {}
  }

  // 优先级（补跑评审 q1-3）：URL ?host= > localStorage 手填 > 默认 127.0.0.1。
  // 显式 intent 由 MainActivity 读 Extra 后写成 ?host= 注入，故 URL 通道即最高优先级。
  var raw = readQuery() || readStored() || DEFAULT;
  window.__ETS2_HOST_RAW = raw;
  window.__ETS2_HOST = normalize(raw);
  window.__ETS2_HOST_SOURCE = readQuery() ? "url" : (readStored() ? "stored" : "default");

  window.__ets2SetHost = function (v) {
    raw = String(v || "").trim();
    writeStored(raw);
    window.__ETS2_HOST_RAW = raw;
    window.__ETS2_HOST = normalize(raw);
    return window.__ETS2_HOST;
  };

  window.__ets2Probe = function () {
    var ctl = typeof AbortController !== "undefined" ? new AbortController() : null;
    var to = ctl ? setTimeout(function () { ctl.abort(); }, 1200) : null;
    var opt = { cache: "no-store" };
    if (ctl) opt.signal = ctl.signal;
    return fetch(window.__ETS2_HOST + "/telemetry", opt)
      .then(function (r) {
        if (!r.ok) throw new Error("HTTP " + r.status);
        return r.json();
      })
      .then(function (t) {
        // 业务字段校验：只看 200 会把任意服务器误判为 PC 宿主
        if (!t || typeof t.online !== "boolean" || t.revision === undefined) {
          throw new Error("不是欧卡中控宿主");
        }
        return true;
      })
      .catch(function (e) {
        window.__ETS2_LAST_ERROR = String(e && e.message || e || "未知错误");
        return false;
      })
      .then(function (ok) {
        if (to) clearTimeout(to);
        return ok;
      });
  };

  // 失败语义区分（评审 q1-1）：连接被拒=宿主没起/防火墙；超时=IP 错/网络不通
  window.__ets2Diagnose = function () {
    var e = window.__ETS2_LAST_ERROR || "";
    if (/Failed to fetch|NetworkError|TypeError/i.test(e)) {
      return "连接失败：检查 PC 宿主是否启动、防火墙是否放行 8890，或平板是否与 PC 同网";
    }
    if (/abort|timeout/i.test(e)) {
      return "连接超时：检查填写的 IP 是否正确、平板与 PC 是否在同一网络";
    }
    if (/不是欧卡中控宿主/.test(e)) {
      return "该地址有服务但不是欧卡中控宿主，请检查端口 8890";
    }
    return "无法连接 " + window.__ETS2_HOST + "：" + e;
  };

  window.__ets2ShowSetup = function (reason) {
    if (document.getElementById("ets2Setup")) return;
    var box = document.createElement("div");
    box.id = "ets2Setup";
    box.style.cssText = "position:fixed;inset:0;z-index:99999;background:rgba(6,10,14,.92);display:flex;align-items:center;justify-content:center;font-family:system-ui,sans-serif;color:#e6eef5";
    var card = document.createElement("div");
    card.style.cssText = "width:min(560px,90vw);background:#121b24;border:1px solid #2a3a48;border-radius:12px;padding:24px;box-shadow:0 12px 40px rgba(0,0,0,.6)";
    card.innerHTML =
      '<h2 style="margin:0 0 8px;font-size:20px">连接 PC 宿主</h2>' +
      '<p style="margin:0 0 16px;color:#94a6b5;font-size:14px;line-height:1.6">' +
      (reason ? escapeHtml(reason) + '<br>' : '') +
      '在 PC 上启动「欧卡中控」，启动窗口会显示本机地址。<br>填到这里（示例 192.168.1.5 或 http://192.168.1.5:8890）</p>' +
      '<input id="ets2HostInput" value="' + escapeHtml(window.__ETS2_HOST_RAW) + '" ' +
      'style="width:100%;box-sizing:border-box;padding:12px;border-radius:8px;border:1px solid #36506a;background:#0b1117;color:#fff;font-size:16px" ' +
      'placeholder="192.168.1.5:8890">' +
      '<div id="ets2HostMsg" style="margin:10px 0;color:#f2a854;font-size:13px;min-height:18px"></div>' +
      '<div style="display:flex;gap:10px;justify-content:flex-end">' +
      '<button id="ets2HostCancel" style="padding:10px 18px;border-radius:8px;border:1px solid #36506a;background:transparent;color:#94a6b5;cursor:pointer">取消</button>' +
      '<button id="ets2HostOk" style="padding:10px 18px;border-radius:8px;border:0;background:#2d8f72;color:#fff;cursor:pointer">连接</button>' +
      '</div>' +
      '<div style="margin-top:16px;border-top:1px solid #2a3a48;padding-top:12px">' +
      '<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px">' +
      '<span style="font-size:14px">游戏键位映射</span>' +
      '<button id="ets2KeyReload" style="padding:6px 12px;border-radius:6px;border:1px solid #36506a;background:transparent;color:#94a6b5;cursor:pointer;font-size:12px">重新读取</button>' +
      '</div>' +
      '<div id="ets2KeyMap" style="font-size:12px;line-height:1.7;color:#94a6b5;max-height:180px;overflow:auto">读取中…</div>' +
      '</div>';
    box.appendChild(card);
    document.body.appendChild(box);
    var input = card.querySelector("#ets2HostInput");
    var msg = card.querySelector("#ets2HostMsg");
    function close() { if (box.parentNode) box.parentNode.removeChild(box); }
    card.querySelector("#ets2HostCancel").onclick = close;
    card.querySelector("#ets2HostOk").onclick = function () {
      var v = input.value.trim();
      if (!v) { msg.textContent = "请输入地址"; return; }
      window.__ets2SetHost(v);
      msg.textContent = "正在验证…";
      window.__ets2Probe().then(function (ok) {
        if (ok) { location.reload(); }
        else { msg.textContent = window.__ets2Diagnose(); }
      });
    };
    var KEY_LABELS = {
      light:"灯光", highbeam:"远光", hazard:"双闪", left:"左转向", right:"右转向",
      wiper:"雨刷", horn:"喇叭", airhorn:"气喇叭", ret_up:"缓速器+", ret_down:"缓速器-",
      handbrake:"手刹", ignition:"点火", beacon:"警示灯", enginebrake:"排气制动",
      cruise:"巡航", map:"地图", f2:"后视镜", enter:"确认", esc:"返回",
      up:"上", down:"下", leftarrow:"左", rightarrow:"右"
    };
    for (var ki = 1; ki <= 8; ki++) KEY_LABELS["cam" + ki] = "机位" + ki;
    var SOURCE_LABELS = {
      game:"自动读取", default:"游戏默认", user:"手动指定", "semantical-default":"语义默认"
    };
    function loadKeymap(reload) {
      var box = card.querySelector("#ets2KeyMap");
      var url = window.__ETS2_HOST + (reload ? "/key/reload" : "/keymap");
      fetch(url, {cache:"no-store"}).then(function (r) { return r.json(); })
        .then(function (j) {
          var km = j.keymap || j;
          var buttons = km.buttons || {};
          var rows = [];
          Object.keys(buttons).forEach(function (k) {
            var v = buttons[k];
            var src = SOURCE_LABELS[v.source] || v.source;
            rows.push((KEY_LABELS[k] || k) + " → " + v.key +
              " <span style='color:#6b7f8f'>(" + src + ")</span>" +
              (v.warning ? " <span style='color:#f2a854'>(需注意)</span>" : ""));
          });
          box.innerHTML = rows.join("<br>") || "暂无映射";
        })
        .catch(function (e) { box.textContent = "读取失败：" + (e.message || e); });
    }
    card.querySelector("#ets2KeyReload").onclick = function () { loadKeymap(true); };
    loadKeymap(false);
    input.focus();
  };

  function escapeHtml(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  // 全局失败时提供重配入口（状态点点击也能触发）
  window.__ets2OpenSetup = window.__ets2ShowSetup;
})();
