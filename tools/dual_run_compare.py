# -*- coding: utf-8 -*-
"""双跑比对：直读 MMF 原始值 vs 8890 业务字段，核对单位换算与字段口径。"""
import json
import sys
import urllib.request

sys.path.insert(0, "D:/RAID_NAS备份/x/欧卡中控/tools")
import telemetry_reader as tr
from test_config import telemetry_url

# 原始字段 -> 业务字段的预期换算关系
# 每项: (业务字段, 换算函数, 说明)
CHECKS = [
    ("speed",      "speed_kmh",   lambda v: round(v * 3.6, 3),        "m/s -> km/h"),
    ("rpm",        "rpm",         lambda v: round(v),                  "原样"),
    ("gear",       "gear",        lambda v: int(v),                    "原样"),
    ("fuel",       "fuel_l",      lambda v: round(v, 1),               "升, round 1位"),
    ("odometer",   "odometer_km", lambda v: round(v, 3),               "km"),
    ("coordinateX","coordinateX", lambda v: round(v, 3),               "原样"),
    ("coordinateY","coordinateY", lambda v: round(v, 3),               "原样"),
    ("coordinateZ","coordinateZ", lambda v: round(v, 3),               "原样"),
    ("rotationY",  "rotationY",   lambda v: round(v, 6),               "原样"),
    ("speedLimit", "speed_limit", lambda v: round(v * 3.6, 3),        "m/s -> km/h"),
    ("cityDst",    "destination_city", lambda v: v,                    "原样"),
    ("citySrc",    "current_city",     lambda v: v,                    "原样"),
    ("truckName",  "truck_name",       lambda v: v,                    "原样"),
]


def main():
    h, addr = tr.open_mmf()
    if not addr:
        print("无法打开共享内存")
        return 1
    ok, rev = tr.check_revision(addr)
    print("REVID=%s 校验=%s" % (rev, ok))
    raw = tr.read_raw(addr)
    tr.close_mmf(h, addr)

    with urllib.request.urlopen(telemetry_url(), timeout=3) as r:
        biz = json.load(r)

    print("\n%-14s %-18s %-18s %-6s %s" % ("原始字段", "直读值", "8890值", "口径", "结果"))
    print("-" * 78)
    passed = 0
    for raw_k, biz_k, conv, note in CHECKS:
        rv = raw.get(raw_k)
        bv = biz.get(biz_k)
        try:
            expect = conv(rv)
        except Exception:
            expect = rv
        # 数值比较容忍浮点误差
        try:
            match = abs(float(expect) - float(bv)) < 0.01
        except (ValueError, TypeError):
            match = str(expect) == str(bv)
        flag = "OK" if match else "DIFF"
        if match:
            passed += 1
        print("%-14s %-18s %-18s %-6s %s" % (
            raw_k, str(rv)[:18], str(bv)[:18], note, flag))

    print("\n通过 %d/%d" % (passed, len(CHECKS)))
    return 0 if passed == len(CHECKS) else 2


if __name__ == "__main__":
    sys.exit(main())
