# -*- coding: utf-8 -*-
"""
Interception 驱动安装后的完整验证脚本
------------------------------------------------------------------
检查项：
  1. Interception 是否可用（驱动装好 + 已重启）
  2. OEM 符号键是否生效：左转 [ / 右转 ] / 缓速器 ; '

运行：python tools/verify_interception.py
"""
import ctypes
import sys
import time
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

u = ctypes.windll.user32
k = ctypes.windll.kernel32

BASE = 1566  # truck_b 起始偏移


# ---------- 共享内存 ----------
def open_mmf():
    k.OpenFileMappingW.restype = ctypes.c_void_p
    k.OpenFileMappingW.argtypes = [ctypes.c_uint32, ctypes.c_bool, ctypes.c_wchar_p]
    k.MapViewOfFile.restype = ctypes.c_void_p
    k.MapViewOfFile.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32,
                                ctypes.c_uint32, ctypes.c_size_t]
    h = k.OpenFileMappingW(0x0004, False, "Local\\SCSTelemetry")
    if not h:
        return None
    return k.MapViewOfFile(h, 0x0004, 0, 0, 32768)


def make_reader(addr):
    def u8(off):
        return (ctypes.c_ubyte * 1).from_address(addr + off)[0]
    return u8


# ---------- 激活游戏 ----------
def activate_game():
    CB = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    found = [None]

    def cb(h, l):
        n = u.GetWindowTextLengthW(h)
        if n > 0:
            b = ctypes.create_unicode_buffer(n + 1)
            u.GetWindowTextW(h, b, n + 1)
            if b.value == "Euro Truck Simulator 2":
                found[0] = h
        return True

    u.EnumWindows(CB(cb), 0)
    hwnd = found[0]
    if not hwnd:
        return None
    cur = k.GetCurrentThreadId()
    fg = u.GetForegroundWindow()
    fgt = u.GetWindowThreadProcessId(fg, None) if fg else 0
    tgt = u.GetWindowThreadProcessId(hwnd, None)
    if fgt and fgt != cur:
        u.AttachThreadInput(cur, fgt, True)
    if tgt and tgt != cur:
        u.AttachThreadInput(cur, tgt, True)
    u.keybd_event(0x12, 0, 0, 0)
    u.keybd_event(0x12, 0, 2, 0)
    u.ShowWindow(hwnd, 9)
    u.BringWindowToTop(hwnd)
    u.SetForegroundWindow(hwnd)
    time.sleep(0.8)
    if fgt and fgt != cur:
        u.AttachThreadInput(cur, fgt, False)
    if tgt and tgt != cur:
        u.AttachThreadInput(cur, tgt, False)
    return hwnd


def main():
    print("=" * 58)
    # 1. Interception 可用性
    try:
        from interception_key import Interception
        dll = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "interception", "Interception", "library", "x64", "interception.dll")
        ict = Interception(dll)
        print("[1] Interception: 可用，键盘设备 id = %d" % ict.device)
    except Exception as e:
        print("[1] Interception: 不可用 -> %s" % e)
        print("    请先右键运行 tools\\安装Interception驱动.bat 并重启电脑。")
        return 1

    # 2. 游戏窗口
    hwnd = activate_game()
    if not hwnd:
        print("[2] 游戏窗口: 未找到（请先启动 ETS2）")
        ict.close()
        return 1
    print("[2] 游戏窗口: hwnd=%d，已切前台" % hwnd)

    addr = open_mmf()
    if not addr:
        print("[3] 共享内存: 不可用（游戏未进驾驶或插件未加载）")
        ict.close()
        return 1
    u8 = make_reader(addr)
    print("[3] 共享内存: OK  paused=%d" % u8(4))

    def scan(vk):
        return u.MapVirtualKeyW(vk, 0)

    def tap(vk, ms=90):
        s = scan(vk)
        ict.send(s, True)
        time.sleep(ms / 1000.0)
        ict.send(s, False)
        time.sleep(0.6)

    print("-" * 58)
    print("开始验证 OEM 符号键（这是之前 SendInput 发不出去的键）")
    print("-" * 58)

    # 先把转向灯清空
    for _ in range(2):
        tap(0xDD)  # ]
        tap(0xDB)  # [

    # 左转 [
    before = (u8(BASE + 14), u8(BASE + 15))
    tap(0xDB)
    after = (u8(BASE + 14), u8(BASE + 15))
    print("左转 [  : blinkL %d->%d  blinkR %d->%d  %s" % (
        before[0], after[0], before[1], after[1],
        "✓ 生效" if after != before else "✗ 无变化"))
    tap(0xDB)  # 关掉

    # 右转 ]
    before = (u8(BASE + 14), u8(BASE + 15))
    tap(0xDD)
    after = (u8(BASE + 14), u8(BASE + 15))
    print("右转 ]  : blinkL %d->%d  blinkR %d->%d  %s" % (
        before[0], after[0], before[1], after[1],
        "✓ 生效" if after != before else "✗ 无变化"))
    tap(0xDD)  # 关掉

    # 缓速器 ; 与 '
    print("-" * 58)
    r_before = u8(108)
    tap(0xBA)  # ;
    print("缓速器+ ;: retarder %d->%d  %s" % (
        r_before, u8(108), "✓" if u8(108) != r_before else "（需在行驶中才响应）"))
    tap(0xDE)  # '
    print("缓速器- ': retarder ->%d" % u8(108))

    ict.close()
    print("-" * 58)
    print("验证结束。若左转/右转都显示 ✓ 生效，说明驱动级注入成功。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
