# -*- coding: utf-8 -*-
"""读取 RenCloud scs-sdk-plugin 写入的 Local\\SCSTelemetry 共享内存。

结构定义来自官方 scs-telemetry/inc/scs-telemetry-common.hpp (PLUGIN_REVID 12)。
所有偏移由头文件逐字段累加计算，并于 2026-12-04 对照原文核验，禁止手改。

关键偏移（字节）：
  0    bool   sdkActive          4    bool   paused
  8    u64    time               40   u32    telemetry_plugin_revision
  56   u32    telemetry_version_game_major
  60   u32    telemetry_version_game_minor
  76   u32    retarderStepCount  100  u32    plannedDistanceKm
  108  u32    retarderBrake      504  int    gear
  700  float  scale             704  float  fuelCapacity (L)
  948  float  speed (m/s)       952  float  engineRpm (rpm)
  960  float  userThrottle      976  float  gameThrottle
  1000 float  fuel (L)          1032 float  lightsDashboard (0-1)
  1036..1052 wear* (0-1)        1056 float  truckOdometer (km)
  1060 float  routeDistance (m) 1064 float  routeTime (s)
  1068 float  speedLimit (m/s)
  1566 bool   parkBrake         1582 bool   lightsParking
  1583 bool   lightsBeamLow     1584 bool   lightsBeamHigh
  2200 double coordinateX       2208 double coordinateY      2216 double coordinateZ
  2224 double rotationX         2232 double rotationY        2240 double rotationZ
  2492 char   truckName[64]     2748 char   cityDst[64]     3004 char   citySrc[64]

⚠ 2026-12-04 修复：旧代码 OFF_CITY_DST=2300+5*64=2620 实为 cargo，
  OFF_CITY_SRC=2748 实为 cityDst；正确为 cityDst@2748、citySrc@3004。

字段单位与口径（供 telemetry_server 组装业务字段）：
  - speed/speedLimit 为 m/s，显示需 ×3.6
  - wear* 与 throttle 为 0-1，显示需 ×100
  - routeDistance 米、routeTime 秒
  - current_city 无 SDK 字段：citySrc@3004 是任务起点，语义降级需标注
"""
import ctypes
import struct
import sys
import time
import json
import math

MMF_NAME = "Local\\SCSTelemetry"
MMF_SIZE = 32 * 1024
EXPECTED_REVID = 12

# ---- 已核验偏移（来自官方头文件，勿手改） ----
OFF_SDK_ACTIVE = 0
OFF_PAUSED = 4
OFF_TIME = 8
OFF_REVISION = 40
OFF_TEL_VER_GAME_MAJ = 56
OFF_TEL_VER_GAME_MIN = 60
OFF_RETARDER_STEPS = 76
OFF_PLANNED_DIST_KM = 100
OFF_RETARDER_BRAKE = 108
OFF_GEAR = 504
OFF_SCALE = 700
OFF_FUEL_CAPACITY = 704
OFF_SPEED = 948
OFF_RPM = 952
OFF_USER_THROTTLE = 960
OFF_GAME_THROTTLE = 976
OFF_FUEL = 1000
OFF_LIGHTS_DASH = 1032
OFF_WEAR_ENGINE = 1036
OFF_WEAR_TRANSMISSION = 1040
OFF_WEAR_CABIN = 1044
OFF_WEAR_CHASSIS = 1048
OFF_WEAR_WHEELS = 1052
OFF_ODOMETER = 1056
OFF_ROUTE_DISTANCE = 1060
OFF_ROUTE_TIME = 1064
OFF_SPEED_LIMIT = 1068
OFF_PARK_BRAKE = 1566
OFF_LIGHTS_PARKING = 1582
OFF_LIGHTS_BEAM_LOW = 1583
OFF_LIGHTS_BEAM_HIGH = 1584
OFF_COORD_X = 2200
OFF_COORD_Y = 2208
OFF_COORD_Z = 2216
OFF_ROT_X = 2224
OFF_ROT_Y = 2232
OFF_ROT_Z = 2240
OFF_TRUCK_NAME = 2492
OFF_CARGO_ID = 2556      # logs
OFF_CITY_DST_ID = 2684   # reims
OFF_CITY_DST = 2748   # 修复：旧值 2620 实为 cargo
OFF_COMPANY_DST_ID = 2812  # euroacres
OFF_COMPANY_DST = 2876     # EuroAcres
OFF_CITY_SRC_ID = 2940     # mannheim
OFF_CITY_SRC = 3004   # 修复：旧值 2748 实为 cityDst
OFF_CARGO_NAME = 3132      # Tree-ET（货物显示名）

k32 = ctypes.windll.kernel32
# 关键：64 位地址/句柄必须用 c_void_p，否则被默认 c_int 截断导致访问非法内存段错误
k32.OpenFileMappingW.restype = ctypes.c_void_p
k32.OpenFileMappingW.argtypes = [ctypes.c_uint32, ctypes.c_bool, ctypes.c_wchar_p]
k32.MapViewOfFile.restype = ctypes.c_void_p
k32.MapViewOfFile.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_size_t]
k32.UnmapViewOfFile.argtypes = [ctypes.c_void_p]
k32.CloseHandle.argtypes = [ctypes.c_void_p]


def open_mmf():
    h = k32.OpenFileMappingW(0x0004, False, MMF_NAME)  # FILE_MAP_READ
    if not h:
        return None, None
    addr = k32.MapViewOfFile(h, 0x0004, 0, 0, MMF_SIZE)
    if not addr:
        k32.CloseHandle(h)
        return None, None
    return h, addr


def close_mmf(h, addr):
    if addr:
        k32.UnmapViewOfFile(addr)
    if h:
        k32.CloseHandle(h)


def read_at(addr, fmt, offset, size):
    buf = (ctypes.c_ubyte * size).from_address(addr + offset)
    return struct.unpack_from(fmt, buf, 0)[0]


def _finite(v, default=0.0):
    """NaN/Inf 兜底，避免把非法值送到 UI。"""
    try:
        f = float(v)
        return f if math.isfinite(f) else default
    except (TypeError, ValueError):
        return default


def check_revision(addr):
    """校验插件版本；REVID 不符则拒绝读取，避免偏移错位导致整包异常。"""
    rev = read_at(addr, "<I", OFF_REVISION, 4)
    return int(rev) == EXPECTED_REVID, int(rev)


def read_raw(addr):
    """读取全部原始 SDK 值（不做单位换算），供 server 组装业务字段。"""
    def f64(o): return _finite(read_at(addr, "<d", o, 8))
    def f32(o): return _finite(read_at(addr, "<f", o, 4))
    def u8(o): return int(read_at(addr, "<B", o, 1))
    def u32(o): return int(read_at(addr, "<I", o, 4))
    def i32(o): return int(read_at(addr, "<i", o, 4))
    def u64(o): return int(read_at(addr, "<Q", o, 8))
    def cstr(o, n=64):
        buf = (ctypes.c_char * n).from_address(addr + o)
        return buf.value.split(b"\x00")[0].decode("utf-8", errors="replace")
    return {
        "sdkActive": bool(u8(OFF_SDK_ACTIVE)),
        "paused": bool(u8(OFF_PAUSED)),
        "time": u64(OFF_TIME),
        "revision": u32(OFF_REVISION),
        "gameMajor": u32(OFF_TEL_VER_GAME_MAJ),
        "gameMinor": u32(OFF_TEL_VER_GAME_MIN),
        "retarderStepCount": u32(OFF_RETARDER_STEPS),
        "plannedDistanceKm": u32(OFF_PLANNED_DIST_KM),
        "retarderBrake": u32(OFF_RETARDER_BRAKE),
        "gear": i32(OFF_GEAR),
        "scale": f32(OFF_SCALE),
        "fuelCapacity": f32(OFF_FUEL_CAPACITY),
        "speed": f32(OFF_SPEED),
        "rpm": f32(OFF_RPM),
        "userThrottle": f32(OFF_USER_THROTTLE),
        "gameThrottle": f32(OFF_GAME_THROTTLE),
        "fuel": f32(OFF_FUEL),
        "lightsDashboard": f32(OFF_LIGHTS_DASH),
        "wearEngine": f32(OFF_WEAR_ENGINE),
        "wearTransmission": f32(OFF_WEAR_TRANSMISSION),
        "wearCabin": f32(OFF_WEAR_CABIN),
        "wearChassis": f32(OFF_WEAR_CHASSIS),
        "wearWheels": f32(OFF_WEAR_WHEELS),
        "odometer": f32(OFF_ODOMETER),
        "routeDistance": f32(OFF_ROUTE_DISTANCE),
        "routeTime": f32(OFF_ROUTE_TIME),
        "speedLimit": f32(OFF_SPEED_LIMIT),
        "parkBrake": bool(u8(OFF_PARK_BRAKE)),
        "lightsParking": bool(u8(OFF_LIGHTS_PARKING)),
        "lightsBeamLow": bool(u8(OFF_LIGHTS_BEAM_LOW)),
        "lightsBeamHigh": bool(u8(OFF_LIGHTS_BEAM_HIGH)),
        "coordinateX": f64(OFF_COORD_X),
        "coordinateY": f64(OFF_COORD_Y),
        "coordinateZ": f64(OFF_COORD_Z),
        "rotationX": f64(OFF_ROT_X),
        "rotationY": f64(OFF_ROT_Y),
        "rotationZ": f64(OFF_ROT_Z),
        "truckName": cstr(OFF_TRUCK_NAME),
        "cityDst": cstr(OFF_CITY_DST),
        "citySrc": cstr(OFF_CITY_SRC),
        # 稳定 ID（小写 slug，如 reims）——显示名会随游戏语言变化，导航必须用 ID
        "cityDstId": cstr(OFF_CITY_DST_ID),
        "citySrcId": cstr(OFF_CITY_SRC_ID),
        "companyDstId": cstr(OFF_COMPANY_DST_ID),
        "cargoName": cstr(OFF_CARGO_NAME),
        "companyDst": cstr(OFF_COMPANY_DST),
        "cargoId": cstr(OFF_CARGO_ID),
    }


def read_telemetry(addr):
    """兼容旧接口：返回原始值（供 map.js 等既有消费方）。"""
    return read_raw(addr)


def main():
    once = "--once" in sys.argv
    h, addr = open_mmf()
    if not addr:
        print("无法打开共享内存 %s（插件未加载或游戏未运行）" % MMF_NAME)
        sys.exit(1)
    ok, rev = check_revision(addr)
    if not ok:
        print("插件版本不符：期望 REVID=%d，实际=%d，拒绝读取" % (EXPECTED_REVID, rev))
        close_mmf(h, addr)
        sys.exit(2)
    print("已连接共享内存 %s，REVID=%d" % (MMF_NAME, rev))
    try:
        while True:
            t = read_raw(addr)
            print(json.dumps(t, ensure_ascii=False))
            if once:
                break
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        close_mmf(h, addr)


if __name__ == "__main__":
    main()
