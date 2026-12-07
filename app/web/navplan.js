/* navplan.js — App 端自绘导航（PC 端零改动）
 *
 * 数据只来自 8890 /telemetry（由 bridge.js 统一轮询到 window.__ets2T）。
 * 不抓屏、不注入按键、不依赖 F3，游戏 HUD 开与关都与本模块无关。
 *
 * 链路：ETS2 世界坐标 -> 经纬度（与 map.js 同一套公式）-> OSRM 路线 -> Leaflet 绘制
 * 目的地城市名 -> 经纬度：内置 cities.json，联网失败时退化为直线虚线。
 */
(function () {
  "use strict";

  var POLL_MS = 1000;
  var ROUTE_TTL = 60000;          // 同一目的地最长 60 秒重算一次路线
  var MAX_POINTS = 800;           // 路线抽稀后的点数上限

  // 与 map.js 保持一致：主地图 1:19，原点在 Erfurt 东南
  var ORIGIN_LAT = 50.746475;
  var ORIGIN_LNG = 10.508655;
  var SCALE = 19.0;
  var M_PER_DEG = 111320.0;

  var ROUTERS = [
    "https://router.project-osrm.org/route/v1/driving/",
    "https://routing.openstreetmap.de/routed-car/route/v1/driving/"
  ];

  var cities = null;
  var citiesTried = false;
  var map = null;
  var routeLine = null;
  var fallbackLine = null;
  var destMarker = null;
  var lastDest = "";
  var lastRouteAt = 0;
  var lastFrom = null;
  var routerIdx = 0;
  var routePending = false;
  var routeFitted = false;

  function toLatLng(x, z) {
    if (window.__ets2Geo) return window.__ets2Geo.toLatLng(x, z);
    var lat = ORIGIN_LAT - (z * SCALE) / M_PER_DEG;
    var mPerDegLng = M_PER_DEG * Math.cos(lat * Math.PI / 180);
    var lng = ORIGIN_LNG + (x * SCALE) / mPerDegLng;
    return [lat, lng];
  }

  function apiUrl() {
    if (window.__ets2ApiBase) return window.__ets2ApiBase() + "/telemetry";
    return (window.__ETS2_HOST || "http://127.0.0.1:8890") + "/telemetry";
  }

  function loadCities() {
    if (cities || citiesTried) return;
    citiesTried = true;
    var ctl = new AbortController();
    var to = setTimeout(function () { ctl.abort(); }, 2500);
    fetch("cities.json", { signal: ctl.signal, cache: "force-cache" })
      .then(function (r) { return r.json(); })
      .then(function (d) { clearTimeout(to); cities = d || {}; })
      .catch(function () { clearTimeout(to); cities = {}; });
  }

  function findCity(name) {
    if (!cities || !name) return null;
    var key = String(name).replace(/\s+/g, " ").trim();
    if (cities[key]) return cities[key];
    var lower = key.toLowerCase();
    var k;
    for (k in cities) {
      if (cities.hasOwnProperty(k) && k.toLowerCase() === lower) return cities[k];
    }
    for (k in cities) {
      if (cities.hasOwnProperty(k) && k.toLowerCase().indexOf(lower) === 0) return cities[k];
    }
    // 去掉国家/州名后缀再试一次："Berlin, DE" -> "Berlin"
    var head = lower.split(",")[0].trim();
    for (k in cities) {
      if (cities.hasOwnProperty(k) && k.toLowerCase() === head) return cities[k];
    }
    return null;
  }

  function ensureLayers() {
    map = window.__ets2Map || null;
    if (!map) return false;
    if (!routeLine) {
      routeLine = L.polyline([], {
        color: "#38d9a9", weight: 6, opacity: 0.92,
        lineCap: "round", lineJoin: "round", interactive: false
      }).addTo(map);
      routeLine.bringToBack();
    }
    if (!fallbackLine) {
      fallbackLine = L.polyline([], {
        color: "#f2a854", weight: 4, opacity: 0.75, dashArray: "8 8",
        interactive: false
      }).addTo(map);
      fallbackLine.bringToBack();
    }
    if (!destMarker) {
      destMarker = L.marker([0, 0], {
        interactive: false, keyboard: false, zIndexOffset: 900,
        icon: L.divIcon({
          className: "ets2-dest-marker",
          iconSize: [22, 22],
          html: '<div class="ets2-dest-pin"></div>'
        })
      }).addTo(map);
    }
    return true;
  }

  function thin(points) {
    var n = points.length;
    if (n <= MAX_POINTS) return points;
    var step = Math.ceil(n / MAX_POINTS);
    var out = [];
    for (var i = 0; i < n; i += step) out.push(points[i]);
    out.push(points[n - 1]);
    return out;
  }

  function toLatLngArray(coords) {
    var out = [];
    for (var i = 0; i < coords.length; i++) {
      var p = coords[i];
      if (p && isFinite(p[1]) && isFinite(p[0])) out.push([p[1], p[0]]); // GeoJSON [lng,lat]
    }
    return thin(out);
  }

  function fitRoute(from, to) {
    // 画出整条路线后自动把视野收进路线范围；之后交给用户手动缩放，避免每 500ms 跟随车头
    if (routeFitted || !map) return;
    routeFitted = true;
    if (window.__ets2MapSetFollow) window.__ets2MapSetFollow(false);
    if (routeLine && routeLine.getLatLngs().length > 1) {
      map.fitBounds(routeLine.getBounds(), { padding: [36, 36], maxZoom: 14 });
    } else {
      map.fitBounds(L.latLngBounds(from, to), { padding: [36, 36], maxZoom: 12 });
    }
  }

  function drawFallback(from, to) {
    if (!ensureLayers()) return;
    routeLine.setLatLngs([]);
    fallbackLine.setLatLngs([from, to]);
    if (destMarker) destMarker.setLatLng(to);
    fitRoute(from, to);
  }

  function requestRoute(from, to, attempt) {
    if (routePending) return;
    routePending = true;
    var base = ROUTERS[routerIdx % ROUTERS.length];
    var url = base + from[1].toFixed(6) + "," + from[0].toFixed(6) + ";" +
              to[1].toFixed(6) + "," + to[0].toFixed(6) +
              "?overview=full&geometries=geojson&steps=false";
    var ctl = new AbortController();
    var timer = setTimeout(function () { ctl.abort(); }, 6000);
    fetch(url, { signal: ctl.signal, cache: "no-store" })
      .then(function (r) { return r.ok ? r.json() : Promise.reject(new Error("HTTP " + r.status)); })
      .then(function (d) {
        clearTimeout(timer);
        routePending = false;
        var coords = d && d.routes && d.routes[0] && d.routes[0].geometry && d.routes[0].geometry.coordinates;
        if (!coords || coords.length < 2) throw new Error("no geometry");
        if (!ensureLayers()) return;
        fallbackLine.setLatLngs([]);
        routeLine.setLatLngs(toLatLngArray(coords));
        if (destMarker) destMarker.setLatLng(to);
        fitRoute(from, to);
        lastRouteAt = Date.now();
      })
      .catch(function () {
        clearTimeout(timer);
        routePending = false;
        routerIdx++;
        if ((attempt || 0) < ROUTERS.length - 1) {
          requestRoute(from, to, (attempt || 0) + 1);
        } else {
          drawFallback(from, to);
          lastRouteAt = Date.now();
        }
      });
  }

  function setText(sel, value) {
    var el = document.querySelector(sel);
    if (el && el.textContent !== value) el.textContent = value;
  }

  function updateEta(t) {
    var km = Number(t.nav_remaining_km);
    if (!isFinite(km)) km = Number(t.routeDistance) / 1000;
    if (isFinite(km)) setText("#v-nav .eta .c:nth-child(1) .v b", String(Math.round(km)));

    var min = Number(t.nav_eta_min);
    if (!isFinite(min)) min = Number(t.routeTime) / 60;
    if (isFinite(min)) {
      var h = Math.floor(min / 60);
      var m = Math.round(min % 60);
      setText("#v-nav .eta .c:nth-child(2) .v b", h + ":" + (m < 10 ? "0" : "") + m);
    }

    var limit = Number(t.speed_limit);
    if (isFinite(limit)) {
      var ring = document.querySelector("#v-nav .spd .ring");
      if (ring) ring.textContent = String(Math.round(limit));
    }
  }

  function apply(t) {
    loadCities();
    updateEta(t);

    var x = Number(t.coordinateX), z = Number(t.coordinateZ);
    if (!isFinite(x) || !isFinite(z) || (x === 0 && z === 0)) return;
    var from = toLatLng(x, z);
    lastFrom = from;

    // 稳定 ID 优先：显示名会随游戏语言本地化，ID（slug）不会
    var destId = t.destination_city_id || t.cityDstId || "";
    var destName = t.destination_city || t.cityDst || "";
    if (destName === "—" || destName === "-") destName = "";
    var dest = findCity(destId) || findCity(destName);
    var cacheKey = destId || destName;
    if (!dest) {
      if (routeLine) routeLine.setLatLngs([]);
      if (fallbackLine) fallbackLine.setLatLngs([]);
      if (destMarker) destMarker.setLatLng([0, 0]);
      return;
    }

    if (ensureLayers()) {
      if (destMarker) destMarker.setLatLng(dest);
      var changed = cacheKey !== lastDest;
      var stale = Date.now() - lastRouteAt > ROUTE_TTL;
      if (changed || stale) {
        lastDest = cacheKey;
        routeFitted = false;
        requestRoute(from, dest, 0);
      }
    }
  }

  function poll() {
    var shared = window.__ets2T;
    var at = window.__ets2TAt || 0;
    if (shared && shared.online && (Date.now() - at) < 2000) {
      apply(shared);
      return;
    }
    // bridge 没喂数据时自己拉一次
    var ctl = new AbortController();
    var to = setTimeout(function () { ctl.abort(); }, 1200);
    fetch(apiUrl(), { signal: ctl.signal, cache: "no-store" })
      .then(function (r) { return r.json(); })
      .then(function (t) { clearTimeout(to); if (t && t.online) apply(t); })
      .catch(function () { clearTimeout(to); });
  }

  function boot() {
    poll();
    setInterval(poll, POLL_MS);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }

  // 供 dashboard 手动触发（目的地变化时）
  window.__ets2NavPlanRefresh = function () {
    lastRouteAt = 0;
    poll();
  };
})();
