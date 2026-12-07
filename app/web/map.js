/* map.js — ETS2 真实地图实时定位（Leaflet + OSM）
 *
 * 把 ETS2 世界坐标（米）转换为真实经纬度，在真实欧洲地图上定位。
 *
 * 转换依据（社区验证公式）：
 *   游戏原点 (0,0) ≈ 现实 lat 50.746475, lng 10.508655（德国 Erfurt 东南）
 *   主地图比例 1:19（城市/货场 1:3，故货场内会有小幅偏移）
 *   lat = ORIGIN_LAT - (z * SCALE) / 111320
 *   lng = ORIGIN_LNG + (x * SCALE) / (111320 * cos(lat))
 *
 * 数据源：bridge.js 统一轮询的 window.__ets2T（8890 /telemetry），
 * 避免双份请求；若共享数据不新鲜则自行 fetch。
 */
(function () {
  "use strict";

  function apiUrl() {
    // 统一从 config.js 取宿主（契约 v2），bridge.js 的 __ets2ApiBase 也指向它
    if (window.__ets2ApiBase) return window.__ets2ApiBase() + "/telemetry";
    return (window.__ETS2_HOST || "http://127.0.0.1:8890") + "/telemetry";
  }
  var POLL_MS = 500;

  // ETS2 世界坐标 -> 经纬度
  var ORIGIN_LAT = 50.746475;
  var ORIGIN_LNG = 10.508655;
  var SCALE = 19.0;          // 主地图 1:19
  var M_PER_DEG = 111320.0;

  // 瓦片源（契约 v2）：走单端口网关 /tile/{z}/{x}/{y}.png，
  // 宿主地址与遥测同源，不再写死 127.0.0.1:8898。
  function tileUrl() {
    return (window.__ETS2_HOST || "http://127.0.0.1:8890") + "/tile/{z}/{x}/{y}.png";
  }
  var TILE_OSM = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";

  var map = null;
  var marker = null;
  var lastOk = 0;
  var follow = true;         // 是否自动跟随车辆
  var lastLatLng = null;

  function toLatLng(x, z) {
    if (window.__ets2Geo) return window.__ets2Geo.toLatLng(x, z);
    var realX = x * SCALE;
    var realZ = z * SCALE;
    var lat = ORIGIN_LAT - realZ / M_PER_DEG;
    var mPerDegLng = M_PER_DEG * Math.cos(lat * Math.PI / 180);
    var lng = ORIGIN_LNG + realX / mPerDegLng;
    return [lat, lng];
  }

  function initMap() {
    if (map) return true;
    if (typeof L === "undefined") return false;
    var el = document.getElementById("realmap");
    if (!el) return false;

    map = L.map(el, {
      zoomControl: false,
      attributionControl: false,
      preferCanvas: true,
      zoomSnap: 0.5
    }).setView([50.0, 10.0], 6);

    var tileSrc = window.__ETS2_HOST ? tileUrl() : TILE_OSM;
    L.tileLayer(tileSrc, {
      maxZoom: 18,
      minZoom: 4
    }).addTo(map);

    // 深色滤镜，匹配 HUD 风格
    el.style.filter = "brightness(.72) contrast(1.05) saturate(.75)";

    var icon = L.divIcon({
      className: "ets2-truck-marker",
      iconSize: [0, 0],
      html: '<div class="ets2-truck-arrow" id="ets2Arrow"></div>' +
            '<div class="ets2-truck-dot"></div>'
    });
    marker = L.marker([50.0, 10.0], {
      icon: icon, interactive: false, keyboard: false, zIndexOffset: 1000
    }).addTo(map);

    // 暴露给 dashboard / navplan 使用
    window.__ets2Map = map;
    window.__ets2MapSetFollow = function (v) { follow = !!v; };
    return true;
  }

  function apply(t) {
    if (!initMap()) return;
    var x = Number(t.coordinateX), z = Number(t.coordinateZ);
    if (!isFinite(x) || !isFinite(z)) return;
    // 全 0 坐标视为无效（未进游戏/车库未加载）
    if (x === 0 && z === 0) return;

    var ll = toLatLng(x, z);
    marker.setLatLng(ll);

    // 车头朝向：rotationY 弧度，箭头默认朝上(北)
    var rot = Number(t.rotationY);
    if (isFinite(rot)) {
      var deg = rot * 180 / Math.PI;
      var arrow = document.getElementById("ets2Arrow");
      if (arrow) arrow.style.transform = "rotate(" + deg + "deg)";
    }

    if (follow) {
      var zoom = map.getZoom();
      if (zoom < 14) zoom = 15;
      map.setView(ll, zoom, { animate: true, duration: 0.4 });
    }

    lastLatLng = ll;
    lastOk = Date.now();
    if (window.__ets2MapStatus) window.__ets2MapStatus("live", t, ll);
  }

  function offline() {
    if (Date.now() - lastOk > 3000 && window.__ets2MapStatus) {
      window.__ets2MapStatus("offline", null, lastLatLng);
    }
  }

  function poll() {
    var shared = window.__ets2T;
    var sharedAt = window.__ets2TAt || 0;
    if (shared && shared.online && (Date.now() - sharedAt) < 2000) {
      apply(shared);
      return;
    }
    if (shared && shared.online === false && (Date.now() - sharedAt) < 2000) {
      offline();
      return;
    }
    var ctl = new AbortController();
    var to = setTimeout(function () { ctl.abort(); }, 1200);
    fetch(apiUrl(), { signal: ctl.signal, cache: "no-store" })
      .then(function (r) { return r.json(); })
      .then(function (t) { clearTimeout(to); if (t && t.online) apply(t); else offline(); })
      .catch(function () { clearTimeout(to); offline(); });
  }

  function boot() {
    initMap();
    poll();
    setInterval(poll, POLL_MS);
    document.addEventListener("visibilitychange", function () {
      if (!document.hidden) { if (map) map.invalidateSize(); poll(); }
    });
    // 视图切换到导航页时刷新尺寸（隐藏时 Leaflet 尺寸为 0）
    window.__ets2MapResize = function () { if (map) map.invalidateSize(); };
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
