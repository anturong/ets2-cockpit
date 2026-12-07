/* geo.js — ETS2 世界坐标 -> 真实经纬度（单一来源，可热替换）
 *
 * 当前：社区线性模型（1:19 缩放，原点 Erfurt 东南）
 *   实测 Strasbourg 误差约 26km，满足「大致一致」，但不适合精确到街道。
 *
 * 升级路径：采集控制点后调用 __ets2Geo.setModel(fn) 注入二次/分片拟合模型，
 *   map.js 与 navplan.js 都从本模块取坐标，升级时不用改这两处。
 */
(function () {
  "use strict";

  var ORIGIN_LAT = 50.746475;
  var ORIGIN_LNG = 10.508655;
  var SCALE = 19.0;
  var M_PER_DEG = 111320.0;

  function linear(x, z) {
    var lat = ORIGIN_LAT - (z * SCALE) / M_PER_DEG;
    var mPerDegLng = M_PER_DEG * Math.cos(lat * Math.PI / 180);
    var lng = ORIGIN_LNG + (x * SCALE) / mPerDegLng;
    return [lat, lng];
  }

  var model = null;

  window.__ets2Geo = {
    toLatLng: function (x, z) {
      if (model) {
        try {
          var r = model(x, z);
          if (r && isFinite(r[0]) && isFinite(r[1])) return r;
        } catch (e) { /* 模型异常时退回线性 */ }
      }
      return linear(x, z);
    },
    setModel: function (fn) { model = (typeof fn === "function") ? fn : null; },
    getModel: function () { return model; },
    linear: linear
  };
})();
