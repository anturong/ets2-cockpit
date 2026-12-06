/**
 * 欧卡中控 · 后视实时视频（Android WebView）— 契约 v2 MJPEG-only
 *
 * WHEP / WebRTC / iframe 回退链已按评审结论删除：MediaMTX 8891 停用，
 * UDP 在模拟器/adb reverse 环境不通。后视只走单端口 8890 的 MJPEG 流。
 * 地址来自 config.js（window.__ETS2_HOST），不再硬编码 IP 与端口。
 *
 * 保留原页面的机位切换交互；MJPEG 失败时显示"后视离线"+重连按钮。
 */
(function () {
  "use strict";

  function host() { return window.__ETS2_HOST || "http://127.0.0.1:8890"; }
  function streamUrl() { return host() + "/stream"; }

  var RETRY_MAX = 10000;

  var root = null, feed = null, big = null;
  var mjpegImg = null;
  var active = false, gotTrack = false;
  var retry = 0, retryTimer = null, reconnectBtn = null;

  function log(msg) {
    try { console.log("[rearview] " + msg); } catch (e) {}
  }

  function setStatus(tag, hint, kind) {
    if (!root) return;
    var t = root.querySelector("#bigtag");
    var h = root.querySelector("#bighint");
    var led = root.querySelector("#bigmirror .k3-led");
    if (t) t.textContent = tag;
    if (h) h.textContent = hint;
    if (led) {
      var c = { on: "#5FD0A6", wait: "#F2A854", off: "#E4705C" };
      led.style.background = c[kind] || c.off;
    }
  }

  function currentSvg() {
    return feed ? feed.querySelector("svg") : null;
  }

  function showVideo(on) {
    var svg = currentSvg();
    if (svg) svg.style.display = on ? "none" : "";
    if (mjpegImg) mjpegImg.style.display = on && gotTrack ? "block" : "none";
    if (reconnectBtn) reconnectBtn.style.display = on && !gotTrack ? "block" : "none";
  }

  function ensureMjpeg() {
    if (mjpegImg) return mjpegImg;
    mjpegImg = document.createElement("img");
    mjpegImg.id = "rearviewMjpeg";
    mjpegImg.style.cssText = "position:absolute;inset:0;width:100%;height:100%;object-fit:fill;display:none;background:#0B1117";
    feed.appendChild(mjpegImg);
    return mjpegImg;
  }

  function ensureReconnect() {
    if (reconnectBtn) return reconnectBtn;
    reconnectBtn = document.createElement("button");
    reconnectBtn.textContent = "后视重连";
    reconnectBtn.style.cssText = "position:absolute;left:12px;bottom:12px;z-index:20;padding:8px 14px;border-radius:8px;border:1px solid #36506a;background:rgba(11,17,23,.9);color:#e6eef5;cursor:pointer;font-size:13px;display:none";
    reconnectBtn.addEventListener("click", function (e) {
      e.stopPropagation();
      retry = 0;
      gotTrack = false;
      startMjpeg();
    });
    feed.appendChild(reconnectBtn);
    return reconnectBtn;
  }

  function stop(reason) {
    log("stop: " + reason);
    gotTrack = false;
    showVideo(false);
    setStatus("镜像", "后视离线 · " + reason, "off");
    if (!active) return;
    var delay = Math.min(RETRY_MAX, 1500 * Math.pow(2, retry++));
    clearTimeout(retryTimer);
    retryTimer = setTimeout(startMjpeg, delay);
  }

  function startMjpeg() {
    if (!active || !feed) return;
    var img = ensureMjpeg();
    ensureReconnect();
    var url = streamUrl() + "?t=" + Date.now();
    log("mjpeg start " + url);
    setStatus("连接", "后视连接中…", "wait");

    var done = false;
    var to = setTimeout(function () {
      if (done) return;
      done = true;
      stop("连接超时");
    }, 4000);

    img.onload = function () {
      if (done) return;
      done = true;
      clearTimeout(to);
      gotTrack = true;
      retry = 0;
      showVideo(true);
      setStatus("实时", "后视实时 · MJPEG 抓屏", "on");
      log("mjpeg 已出画面");
    };
    img.onerror = function () {
      if (done) return;
      done = true;
      clearTimeout(to);
      stop("无法连接 " + host());
    };
    img.src = url;
  }

  function start() {
    if (!active || !feed) return;
    startMjpeg();
  }

  function sync() {
    if (!root) return;
    var on = root.classList.contains("on");
    if (on === active) return;
    active = on;
    clearTimeout(retryTimer);
    if (active) {
      retry = 0;
      gotTrack = false;
      start();
    } else {
      showVideo(false);
    }
  }

  function boot() {
    root = document.getElementById("v-mirror");
    if (!root) return;
    big = root.querySelector("#bigmirror");
    feed = big && big.querySelector(".k3-feed");
    if (!feed) return;

    if (window.MutationObserver) {
      var obs = new MutationObserver(sync);
      obs.observe(root, { attributes: true, attributeFilter: ["class"] });
    }
    sync();

    if (big) {
      big.addEventListener("click", function () {
        setTimeout(function () { if (active) showVideo(true); }, 0);
      });
    }
    var campage = root.querySelector("#campage");
    if (campage) {
      campage.addEventListener("click", function (e) {
        // 点机位卡只在本机 App 内预览，不重新拉起实时视频、不切 PC 端视角。
        // 实时画面由 dashboard 的 renderBig 统一控制显隐。
        if (e.target.closest(".k3-mirror")) return;
      });
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
