/**
 * 欧卡中控 · 后视实时视频桥接（Android WebView）
 *
 * 从 PC 上 MediaMTX 的 WHEP 端点拉取 H264 实时流，叠加到原参考页
 * "后视镜"主视图中。原页面 1297 行界面/交互一行不改，本脚本只做：
 *   1. 进入后视页时通过 WHEP 建立 WebRTC 连接并播放真实视频；
 *   2. 退出后视页时断开以节省带宽；
 *   3. 流不可用时恢复原 SVG 示意并显示"后视离线"，按退避重连；
 *   4. WebRTC 不可用时自动回退到 MediaMTX 内置播放页 iframe。
 *
 * 地址可用 localStorage 覆盖：localStorage["rearviewWhep"] = "http://PC:8891/xxx/whep"
 */
(function () {
  "use strict";

  // 双源：优先本地回环（模拟器/本机 adb reverse），失败切局域网（真实平板）
  var WHEP_HOSTS = [
    "http://127.0.0.1:8891",
    "http://192.168.3.200:8891"
  ];
  var whepIdx = 0;
  var WHEP_URL = WHEP_HOSTS[0] + "/rearview/whep";
  var READER_URL = WHEP_HOSTS[0] + "/rearview/?controls=false&muted=true&autoplay=true&playsinline=true";

  // MJPEG 流（纯 TCP，可走 adb reverse，无 WebRTC NAT 问题）
  var MJPEG_HOSTS = [
    "http://127.0.0.1:8896/stream",
    "http://192.168.3.200:8896/stream"
  ];
  var mjpegIdx = 0;

  var CONNECT_TIMEOUT = 9000;
  var RETRY_MAX = 10000;

  var root = null, feed = null, big = null;
  var video = null, iframe = null, pc = null, mjpegImg = null;
  var active = false, failed = false, gotTrack = false;
  var retry = 0, retryTimer = null, watchTimer = null;

  function log(msg) {
    try { console.log("[rearview] " + msg); } catch (e) {}
  }

  function whepUrl() {
    try {
      var u = localStorage.getItem("rearviewWhep");
      if (u && u.indexOf("http") === 0) return u;
    } catch (e) {}
    return WHEP_HOSTS[whepIdx] + "/rearview/whep";
  }

  function readerUrl() {
    try {
      var u = localStorage.getItem("rearviewWhep");
      if (u && u.indexOf("http") === 0) return u.replace(/\/whep.*$/, "/") + "?controls=false&muted=true&autoplay=true&playsinline=true";
    } catch (e) {}
    return WHEP_HOSTS[whepIdx] + "/rearview/?controls=false&muted=true&autoplay=true&playsinline=true";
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
    if (video) video.style.display = on && !failed && !gotTrack ? "block" : "none";
    if (iframe) iframe.style.display = on && failed ? "block" : "none";
  }

  function teardownPc() {
    clearTimeout(watchTimer);
    if (pc) {
      try { pc.ontrack = null; pc.oniceconnectionstatechange = null; pc.close(); } catch (e) {}
      pc = null;
    }
  }

  function stop(reason) {
    log("stop: " + reason);
    teardownPc();
    gotTrack = false;
    showVideo(false);
    setStatus("镜像", "后视离线 · 显示示意（" + reason + "）", "off");
    if (!active || failed) return;
    var delay = Math.min(RETRY_MAX, 1500 * Math.pow(2, retry++));
    clearTimeout(retryTimer);
    retryTimer = setTimeout(start, delay);
  }

  function fallback() {
    log("WebRTC 不可用，回退内置播放页");
    failed = true;
    retry = 0;
    teardownPc();
    if (!iframe) {
      iframe = document.createElement("iframe");
      iframe.id = "rearviewFrame";
      iframe.setAttribute("allow", "autoplay; fullscreen");
      iframe.setAttribute("scrolling", "no");
      iframe.style.cssText = "position:absolute;inset:0;width:100%;height:100%;border:0;display:none;background:#0B1117";
      feed.appendChild(iframe);
    }
    if (iframe.src !== readerUrl()) iframe.src = readerUrl();
    showVideo(true);
    setStatus("实时", "后视实时 · 内置播放页", "on");
  }

  function ensureVideo() {
    if (video) return video;
    video = document.createElement("video");
    video.id = "rearviewVideo";
    video.autoplay = true;
    video.muted = true;
    video.playsInline = true;
    video.setAttribute("playsinline", "");
    video.setAttribute("muted", "");
    video.style.cssText = "position:absolute;inset:0;width:100%;height:100%;object-fit:cover;display:none;background:#0B1117";
    feed.appendChild(video);
    return video;
  }

  function ensureMjpeg() {
    if (mjpegImg) return mjpegImg;
    mjpegImg = document.createElement("img");
    mjpegImg.id = "rearviewMjpeg";
    mjpegImg.style.cssText = "position:absolute;inset:0;width:100%;height:100%;object-fit:cover;display:none;background:#0B1117";
    feed.appendChild(mjpegImg);
    return mjpegImg;
  }

  // 优先走 MJPEG（低延迟、纯 TCP、无 NAT 问题）
  function startMjpeg() {
    if (!active || !feed) return;
    var img = ensureMjpeg();
    var url = MJPEG_HOSTS[mjpegIdx] + "?t=" + Date.now();
    log("mjpeg start " + url);
    setStatus("连接", "后视连接中…（MJPEG）", "wait");

    var done = false;
    var to = setTimeout(function () {
      if (done) return;
      done = true;
      log("mjpeg 超时，回退 WebRTC");
      startWebrtc();
    }, 4000);

    img.onload = function () {
      if (done) return;
      done = true;
      clearTimeout(to);
      gotTrack = true;
      retry = 0;
      img.style.display = "block";
      var svg = currentSvg();
      if (svg) svg.style.display = "none";
      setStatus("实时", "后视实时 · MJPEG 抓屏", "on");
      log("mjpeg 已出画面");
    };
    img.onerror = function () {
      if (done) return;
      done = true;
      clearTimeout(to);
      // 切换备用源后回退 WebRTC
      if (mjpegIdx < MJPEG_HOSTS.length - 1) mjpegIdx++;
      log("mjpeg 失败，回退 WebRTC");
      startWebrtc();
    };
    img.src = url;
  }

  async function start() {
    if (!active || !feed) return;
    startMjpeg();
  }

  async function startWebrtc() {
    if (!active || !feed) return;
    var url = whepUrl();
    log("webrtc start " + url);
    setStatus("连接", "后视连接中…（WebRTC）", "wait");

    if (typeof RTCPeerConnection === "undefined" || typeof fetch === "undefined") {
      fallback();
      return;
    }

    try {
      pc = new RTCPeerConnection({ iceServers: [] });
      pc.addTransceiver("video", { direction: "recvonly" });

      // 事件处理器必须在 setRemoteDescription 之前挂好：
      // track 事件会在应用 answer 时同步触发，晚挂就永远收不到。
      pc.ontrack = function (e) {
        if (!e.track) return;
        gotTrack = true;
        var v = ensureVideo();
        var stream = (e.streams && e.streams[0]) || new MediaStream([e.track]);
        v.srcObject = stream;
        var p = v.play();
        if (p && p.catch) p.catch(function () {});
        showVideo(true);
        setStatus("实时", "后视实时 · H264 1280×720@30", "on");
        retry = 0;
        log("ontrack 已出画面");
      };

      pc.oniceconnectionstatechange = function () {
        var st = pc ? pc.iceConnectionState : "closed";
        log("ICE " + st);
        if ((st === "failed" || st === "disconnected") && !gotTrack) stop("ICE " + st);
      };

      var offer = await pc.createOffer();
      await pc.setLocalDescription(offer);

      var res = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/sdp" },
        body: pc.localDescription.sdp
      });
      if (!res.ok) throw new Error("WHEP " + res.status);

      var sdp = await res.text();
      await pc.setRemoteDescription({ type: "answer", sdp: sdp });
      log("SDP answer 已接受");

      clearTimeout(watchTimer);
      watchTimer = setTimeout(function () {
        if (!gotTrack) stop("连接超时");
      }, CONNECT_TIMEOUT);
    } catch (e) {
      // 连接失败：切换备用源后重试
      if (whepIdx < WHEP_HOSTS.length - 1) {
        whepIdx++;
        log("切换到备用源 " + WHEP_HOSTS[whepIdx]);
      }
      stop(e && e.message ? e.message : "连接失败");
    }
  }

  function sync() {
    if (!root) return;
    var on = root.classList.contains("on");
    if (on === active) return;
    active = on;
    clearTimeout(retryTimer);
    if (active) {
      retry = 0;
      failed = false;
      start();
    } else {
      teardownPc();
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

    // 原逻辑点大镜回到主镜：恢复视频显示
    if (big) {
      big.addEventListener("click", function () {
        setTimeout(function () { if (active) showVideo(true); }, 0);
      });
    }
    // 选机位卡时：游戏相机已随点击切换，保持真实视频显示（不再回退 SVG 示意）
    var campage = root.querySelector("#campage");
    if (campage) {
      campage.addEventListener("click", function (e) {
        if (e.target.closest(".k3-mirror")) {
          setTimeout(function () { if (active) showVideo(true); }, 0);
        }
      });
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
