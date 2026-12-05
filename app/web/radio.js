/**
 * 欧卡中控 · 网络电台播放（App 端直连网络流）
 *
 * 设计：电台源由用户自填并持久化到 localStorage，内置一个已验证的示例源。
 * 不依赖任何搜索 API 或固定列表，换网络/换地区都能用。
 * 支持 MP3/AAC 直链与 m3u8(HLS)，播放由用户点击触发（符合 WebView 自动播放策略）。
 */
(function () {
  "use strict";

  var STORE_KEY = "ets2RadioStations";
  var LAST_KEY = "ets2RadioLast";
  var VOL_KEY = "ets2RadioVolume";

  // 内置示例源：均为国内主流 CDN 的公开直播流，仅作"示例"，不保证任何地区/运营商都可达。
  // 最可靠的方式仍是用户在设置里自填自己能访问的流地址（保存到本机 localStorage）。
  // 说明：不放 m3u8 作为内置源——Android WebView 的 HLS 支持不统一，且 http 源在
  // Android 9+ 默认被cleartext策略拦截；若用户自填 m3u8，下面会给出针对性提示。
  var DEFAULT_STATIONS = [
    { name: "音乐之声", sub: "蜻蜓 FM · 64k MP3", url: "https://lhttp.qingting.fm/live/4804/64k.mp3" },
    { name: "经典音乐", sub: "蜻蜓 FM · 64k MP3", url: "https://lhttp.qingting.fm/live/4915/64k.mp3" },
    { name: "中国之声", sub: "央广网 · 64k MP3", url: "https://lhttp.qtfm.cn/live/15318317/64k.mp3" }
  ];

  var audio = new Audio();
  audio.preload = "none";
  // 不要设置 crossOrigin：普通 <audio> 跨域播放不需要 CORS。
  // 一旦设为 "anonymous"，浏览器会强制要求服务端返回 Access-Control-Allow-Origin，
  // 而国内大量电台流不带该头，会被直接拦截导致无法播放。
  // 只有用 Web Audio API 做频谱分析时才需要 CORS，本项目不需要。

  var stations = [];
  var current = -1;
  var listEl, statusEl, titleEl, subEl, volEl, playBtn;
  var waveTimer = null;
  var loadTimer = null;

  function load() {
    try {
      var raw = localStorage.getItem(STORE_KEY);
      var arr = raw ? JSON.parse(raw) : null;
      if (Array.isArray(arr) && arr.length) return arr;
    } catch (e) {}
    return DEFAULT_STATIONS.slice();
  }

  function save() {
    try { localStorage.setItem(STORE_KEY, JSON.stringify(stations)); } catch (e) {}
  }

  function safeText(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function setStatus(text, kind) {
    if (!statusEl) return;
    statusEl.textContent = text;
    statusEl.style.color = kind === "error" ? "var(--warn)"
      : kind === "ok" ? "var(--ok)" : "";
  }

  function render() {
    if (!listEl) return;
    listEl.innerHTML = stations.map(function (s, i) {
      return '<button class="stitem' + (i === current ? ' on' : '') + '" data-i="' + i + '">' +
        '<b>' + safeText(s.name) + '</b><span>' + safeText(s.sub || s.url) + '</span></button>';
    }).join("");
    Array.prototype.forEach.call(listEl.querySelectorAll(".stitem"), function (b) {
      b.addEventListener("click", function () { select(parseInt(b.dataset.i, 10)); });
    });
  }

  function paintPlayIcon(playing) {
    if (!playBtn) return;
    playBtn.setAttribute("aria-label", playing ? "暂停" : "播放");
    var use = playBtn.querySelector("use");
    if (use) {
      var id = playing ? "#i-pause" : "#i-play";
      use.setAttribute("href", id);
      use.setAttribute("xlink:href", id);
    }
  }

  function updateMeta() {
    if (current < 0 || !stations[current]) {
      if (titleEl) titleEl.textContent = "—";
      if (subEl) subEl.textContent = "选择一个电台开始播放";
      return;
    }
    var s = stations[current];
    if (titleEl) titleEl.textContent = s.name;
    if (subEl) subEl.textContent = s.sub || s.url;
  }

  function select(i) {
    if (i < 0 || i >= stations.length) return;
    current = i;
    try { localStorage.setItem(LAST_KEY, String(i)); } catch (e) {}
    render();
    updateMeta();
    setStatus("连接中…");
    if (loadTimer) clearTimeout(loadTimer);
    loadTimer = setTimeout(function () {
      if (audio.readyState < 2 && !audio.paused) {
        var isHls = /\.m3u8(\?|$)/i.test(stations[i].url);
        setStatus(isHls
          ? "HLS 流无响应 · 当前 WebView 可能不支持，建议换 MP3 直链"
          : "流无响应 · 请换源或检查网络", "error");
      }
    }, 6000);
    audio.src = stations[i].url;
    audio.load();
    var p = audio.play();
    if (p && p.catch) {
      p.catch(function (e) {
        setStatus("播放失败：" + (e && e.message ? e.message : "请检查流地址或网络"), "error");
        paintPlayIcon(false);
      });
    }
  }

  function toggle() {
    if (current < 0) { select(0); return; }
    if (audio.paused) {
      audio.play().catch(function (e) {
        setStatus("播放失败：" + (e && e.message ? e.message : "未知错误"), "error");
      });
    } else {
      audio.pause();
      setStatus("已暂停");
      paintPlayIcon(false);
    }
  }

  function step(delta) {
    if (!stations.length) return;
    var next = current + delta;
    if (next < 0) next = stations.length - 1;
    if (next >= stations.length) next = 0;
    select(next);
  }

  function showAddDialog() {
    if (document.getElementById("radioAddBox")) return;
    var box = document.createElement("div");
    box.id = "radioAddBox";
    box.style.cssText = "position:fixed;inset:0;z-index:99998;background:rgba(6,10,14,.9);display:flex;align-items:center;justify-content:center;color:#E7EDF2;font-family:system-ui,sans-serif";
    var card = document.createElement("div");
    card.style.cssText = "width:min(520px,90vw);background:#121A22;border:1px solid #2a3a48;border-radius:12px;padding:22px";
    card.innerHTML =
      '<h3 style="margin:0 0 12px;font-size:17px">添加网络电台</h3>' +
      '<p style="margin:0 0 12px;color:#8A97A3;font-size:13px;line-height:1.6">填写电台名称与音频流地址（MP3/AAC 直链或 m3u8）。地址会保存在本设备。</p>' +
      '<input id="radName" placeholder="电台名称" style="width:100%;box-sizing:border-box;margin-bottom:10px;padding:11px;border-radius:8px;border:1px solid #36506a;background:#0b1117;color:#fff;font-size:15px">' +
      '<input id="radUrl" placeholder="https://…/stream.mp3" style="width:100%;box-sizing:border-box;padding:11px;border-radius:8px;border:1px solid #36506a;background:#0b1117;color:#fff;font-size:15px">' +
      '<div id="radMsg" style="margin:10px 0;color:#E4705C;font-size:13px;min-height:18px"></div>' +
      '<div style="display:flex;gap:10px;justify-content:flex-end;align-items:center">' +
      '<button id="radDel" style="margin-right:auto;padding:8px 12px;border-radius:7px;border:1px solid #5B6672;background:transparent;color:#8A97A3;cursor:pointer;font-size:13px">删除当前</button>' +
      '<button id="radCancel" style="padding:9px 16px;border-radius:7px;border:1px solid #36506a;background:transparent;color:#8A97A3;cursor:pointer">取消</button>' +
      '<button id="radOk" style="padding:9px 16px;border-radius:7px;border:0;background:#2d8f72;color:#fff;cursor:pointer">保存</button>' +
      '</div>';
    box.appendChild(card);
    document.body.appendChild(box);
    var nameI = card.querySelector("#radName");
    var urlI = card.querySelector("#radUrl");
    var msg = card.querySelector("#radMsg");
    if (current >= 0 && stations[current]) {
      nameI.value = stations[current].name || "";
      urlI.value = stations[current].url || "";
    }
    function close() { if (box.parentNode) box.parentNode.removeChild(box); }
    card.querySelector("#radCancel").onclick = close;
    card.querySelector("#radDel").onclick = function () {
      if (current < 0) { close(); return; }
      stations.splice(current, 1);
      save();
      current = stations.length ? 0 : -1;
      audio.pause();
      render(); updateMeta(); setStatus(""); close();
    };
    card.querySelector("#radOk").onclick = function () {
      var name = nameI.value.trim();
      var url = urlI.value.trim();
      if (!name || !/^https?:\/\//i.test(url)) {
        msg.textContent = "请填写名称和以 http(s):// 开头的流地址";
        return;
      }
      var item = { name: name, sub: "自定义流", url: url };
      if (current >= 0 && stations[current]) stations[current] = item;
      else stations.push(item);
      save();
      render(); updateMeta(); select(stations.indexOf(item)); close();
    };
    nameI.focus();
  }

  function init() {
    listEl = document.getElementById("radioStations");
    statusEl = document.getElementById("radioStatus");
    titleEl = document.getElementById("radioTitle");
    subEl = document.getElementById("radioSub");
    volEl = document.getElementById("radioVol");
    playBtn = document.getElementById("bigPlay");

    stations = load();
    try { current = parseInt(localStorage.getItem(LAST_KEY), 10); } catch (e) {}
    if (!(current >= 0 && current < stations.length)) current = -1;

    // 替换静态列表为动态渲染
    if (listEl) listEl.innerHTML = "";
    render();
    updateMeta();
    setStatus(current >= 0 ? "已就绪 · 点击播放" : "未选择电台");

    if (statusEl) statusEl.className = "amb";
    if (playBtn) playBtn.addEventListener("click", toggle);
    var prev = document.getElementById("radioPrev");
    var next = document.getElementById("radioNext");
    if (prev) prev.addEventListener("click", function () { step(-1); });
    if (next) next.addEventListener("click", function () { step(1); });
    var add = document.getElementById("radioAdd");
    if (add) add.addEventListener("click", showAddDialog);

    if (volEl) {
      try { volEl.value = localStorage.getItem(VOL_KEY) || "70"; } catch (e) {}
      audio.volume = (parseInt(volEl.value, 10) || 70) / 100;
      volEl.addEventListener("input", function () {
        audio.volume = (parseInt(volEl.value, 10) || 0) / 100;
        try { localStorage.setItem(VOL_KEY, volEl.value); } catch (e) {}
      });
    }

    audio.addEventListener("playing", function () {
      if (loadTimer) clearTimeout(loadTimer);
      setStatus("正在播放 · " + (stations[current] ? stations[current].name : ""), "ok");
      paintPlayIcon(true);
    });
    audio.addEventListener("waiting", function () { setStatus("缓冲中…"); });
    audio.addEventListener("pause", function () {
      if (!audio.ended) { setStatus("已暂停"); paintPlayIcon(false); }
    });
    audio.addEventListener("error", function () {
      setStatus("流不可达 · 请检查地址或网络", "error");
      paintPlayIcon(false);
    });
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();

  // 暴露给 CDP/自动化验证
  window.__ETS2_RADIO = {
    stations: function () { return stations.slice(); },
    current: function () { return current; },
    playing: function () { return !audio.paused; },
    status: function () { return statusEl ? statusEl.textContent : ""; },
    debug: function () {
      return {
        paused: audio.paused,
        currentTime: audio.currentTime,
        readyState: audio.readyState,
        networkState: audio.networkState,
        src: audio.src,
        error: audio.error ? audio.error.code : null
      };
    },
    select: select,
    toggle: toggle,
    add: function (name, url) {
      stations.push({ name: name, sub: "自定义流", url: url });
      save(); render(); return stations.length - 1;
    }
  };
})();
