# -*- coding: utf-8 -*-
"""读取 RenCloud scs-sdk-plugin 写入的 Local\\SCSTelemetry 共享内存。
结构定义来自 scs-telemetry/inc/scs-telemetry-common.hpp (PLUGIN_REVID 12)。

关键偏移（字节）：
  0    bool   sdkActive
  4    bool   paused
  8    u64    time
  2200 double coordinateX      (ETS2 世界坐标 X)
  2208 double coordinateY      (ETS2 世界坐标 Y，即高度)
  2216 double coordinateZ      (ETS2 世界坐标 Z)
  2224 double rotationX
  2232 double rotationY
  2240 double rotationZ
  700+  float  speed           (truck_f.speed，见下方精确偏移)
"""
import ctypes
import struct
import sys
import time
import json

MMF_NAME = "Local\\SCSTelemetry"
MMF_SIZE = 32 * 1024

# 字段偏移
OFF_SDK_ACTIVE = 0
OFF_PAUSED = 4
OFF_TIME = 8
OFF_COORD_X = 2200
OFF_COORD_Y = 2208
OFF_COORD_Z = 2216
OFF_ROT_X = 2224
OFF_ROT_Y = 2232
OFF_ROT_Z = 2240
# truck_f.speed 偏移：第4区从700开始
# common_f.scale(1 float) → 700-703
# config_f 从704：61个float(12标量+wheelRadius[16]+fwd[24]+rev[8]+unitMass)=244B → 704-947
# truck_f 从948：第0个字段就是 speed
OFF_SPEED = 948
OFF_GEAR = 500 + 4   # common_i.restStop(4) 后 truck_i.gear
OFF_CITY_DST = 2300 + 5 * 64  # config_s 中 cityDst 偏移 (brandId,brand,truckId,truckName,cargoId,cargo=6*64)
OFF_CITY_SRC = OFF_CITY_DST + 2 * 64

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

def read_telemetry(addr):
    def f64(o): return read_at(addr, "<d", o, 8)
    def f32(o): return read_at(addr, "<f", o, 4)
    def u8(o): return read_at(addr, "<B", o, 1)
    def u64(o): return read_at(addr, "<Q", o, 8)
    def i32(o): return read_at(addr, "<i", o, 4)
    def cstr(o, n=64):
        buf = (ctypes.c_char * n).from_address(addr + o)
        return buf.value.split(b"\x00")[0].decode("utf-8", errors="replace")
    return {
        "sdkActive": bool(u8(OFF_SDK_ACTIVE)),
        "paused": bool(u8(OFF_PAUSED)),
        "time": u64(OFF_TIME),
        "coordinateX": f64(OFF_COORD_X),
        "coordinateY": f64(OFF_COORD_Y),
        "coordinateZ": f64(OFF_COORD_Z),
        "rotationX": f64(OFF_ROT_X),
        "rotationY": f64(OFF_ROT_Y),
        "rotationZ": f64(OFF_ROT_Z),
        "speed": f32(OFF_SPEED),
        "gear": i32(OFF_GEAR),
        "cityDst": cstr(OFF_CITY_DST),
        "citySrc": cstr(OFF_CITY_SRC),
    }

def main():
    once = "--once" in sys.argv
    h, addr = open_mmf()
    if not addr:
        print("无法打开共享内存 %s（插件未加载或游戏未运行）" % MMF_NAME)
        sys.exit(1)
    print("已连接共享内存 %s" % MMF_NAME)
    try:
        while True:
            t = read_telemetry(addr)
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
