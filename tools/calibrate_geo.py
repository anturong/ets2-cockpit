# -*- coding: utf-8 -*-
"""ETS2 世界坐标 -> 经纬度 控制点采集与二次拟合（纯标准库，无 numpy 依赖）。

用法：
    python tools/calibrate_geo.py list
    python tools/calibrate_geo.py add Berlin 52.5200 13.4050
    python tools/calibrate_geo.py fit              # 输出 app/web/geo_model.js

说明：
  - add 会从 8890 /telemetry 读当前 coordinateX/Z，和给出的真实经纬度配对存盘
  - fit 用二次多项式最小二乘（u=x/10000, v=z/10000 归一化避免病态）
  - 分区拟合请用 --region：<name>，例如英国单独一组
"""
import json
import os
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONTROLS = os.path.join(ROOT, "tools", "geo_controls.json")
MODEL_OUT = os.path.join(ROOT, "app", "web", "geo_model.js")
API = "http://127.0.0.1:8890/telemetry"


def load():
    if not os.path.exists(CONTROLS):
        return {}
    with open(CONTROLS, "r", encoding="utf-8") as f:
        return json.load(f)


def save(d):
    with open(CONTROLS, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)


def current_pos():
    with urllib.request.urlopen(API, timeout=6) as r:
        t = json.load(r)
    x = float(t.get("coordinateX"))
    z = float(t.get("coordinateZ"))
    if not (x or z):
        raise RuntimeError("坐标为 0，请先进入游戏并坐进驾驶室")
    return x, z, t.get("cityDst") or t.get("destination_city") or ""


def features(x, z):
    u = x / 10000.0
    v = z / 10000.0
    return [1.0, u, v, u * u, u * v, v * v]


def solve(a, b):
    """高斯消元解 n 元线性方程组（带部分主元）。"""
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for col in range(n):
        p = max(range(col, n), key=lambda r: abs(m[r][col]))
        if abs(m[p][col]) < 1e-12:
            raise RuntimeError("矩阵奇异，控制点可能共线或数量不足")
        m[col], m[p] = m[p], m[col]
        pivot = m[col][col]
        for j in range(col, n + 1):
            m[col][j] /= pivot
        for r in range(n):
            if r == col:
                continue
            f = m[r][col]
            if f:
                for j in range(col, n + 1):
                    m[r][j] -= f * m[col][j]
    return [m[i][n] for i in range(n)]


def fit_points(pts):
    rows = [features(float(p["x"]), float(p["z"])) for p in pts]
    k = 6
    a = [[sum(r[i] * r[j] for r in rows) for j in range(k)] for i in range(k)]
    lat_b = [sum(r[i] * float(p["lat"]) for r, p in zip(rows, pts)) for i in range(k)]
    lon_b = [sum(r[i] * float(p["lon"]) for r, p in zip(rows, pts)) for i in range(k)]
    return solve(a, lat_b), solve(a, lon_b)


def fmt(c):
    return "[" + ", ".join("%.12g" % v for v in c) + "]"


def main():
    args = sys.argv[1:]
    if not args or args[0] == "list":
        d = load()
        for region, pts in d.items():
            print("%s: %d 点" % (region, len(pts)))
            for p in pts:
                print("  %-16s x=%12.2f z=%12.2f  lat=%9.5f lon=%10.5f" %
                      (p["name"], p["x"], p["z"], p["lat"], p["lon"]))
        return 0

    if args[0] == "add":
        if len(args) < 4:
            print("用法: add <城市名> <lat> <lon> [--region 名称]")
            return 2
        name, lat, lon = args[1], float(args[2]), float(args[3])
        region = "eu"
        if "--region" in args:
            region = args[args.index("--region") + 1]
        x, z, game_city = current_pos()
        d = load()
        d.setdefault(region, [])
        d[region] = [p for p in d[region] if p["name"].lower() != name.lower()]
        d[region].append({"name": name, "x": x, "z": z,
                          "lat": lat, "lon": lon, "gameCity": game_city})
        save(d)
        print("已记录 [%s] %s: x=%.2f z=%.2f (游戏城市=%s)" %
              (region, name, x, z, game_city))
        return 0

    if args[0] == "fit":
        d = load()
        if not d:
            print("没有控制点，先用 add 采集")
            return 2
        out = ["/* 由 tools/calibrate_geo.py fit 自动生成，请勿手改 */",
               "(function () {", "  \"use strict\";",
               "  var MODELS = {"]
        for region, pts in d.items():
            if len(pts) < 6:
                print("[%s] 只有 %d 点，二次拟合至少需要 6 点，跳过" % (region, len(pts)))
                continue
            lat_c, lon_c = fit_points(pts)
            print("[%s] %d 点拟合完成 lat=%s lon=%s" %
                  (region, len(pts), fmt(lat_c), fmt(lon_c)))
            # 留一交叉验证
            errs = []
            for p in pts:
                sub = [q for q in pts if q is not p]
                if len(sub) < 6:
                    continue
                lc, oc = fit_points(sub)
                f = features(p["x"], p["z"])
                plat = sum(f[i] * lc[i] for i in range(6))
                plon = sum(f[i] * oc[i] for i in range(6))
                # 经纬度差值(度) -> km：1 度约 111.32 km
                errs.append(((plat - p["lat"]) ** 2 + (plon - p["lon"]) ** 2) ** 0.5 * 111.32)
            if errs:
                print("  留一误差: 平均 %.1f km, 最大 %.1f km" %
                      (sum(errs) / len(errs), max(errs)))
            out.append("    %s: {lat: %s, lon: %s}," %
                       (json.dumps(region), fmt(lat_c), fmt(lon_c)))
        out += ["  };",
                "  function evalPoly(c, x, z) {",
                "    var u = x / 10000, v = z / 10000;",
                "    var f = [1, u, v, u*u, u*v, v*v];",
                "    var r = 0; for (var i=0;i<6;i++) r += f[i]*c[i]; return r;",
                "  }",
                "  window.__ets2GeoRegions = MODELS;",
                "})();"]
        with open(MODEL_OUT, "w", encoding="utf-8") as f:
            f.write("\n".join(out) + "\n")
        print("已写出 %s" % MODEL_OUT)
        return 0

    print("未知命令: %s" % args[0])
    return 2


if __name__ == "__main__":
    sys.exit(main())
