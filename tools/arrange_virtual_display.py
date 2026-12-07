# -*- coding: utf-8 -*-
"""把虚拟显示器摆到主屏正右侧，并设为指定分辨率。

usbmmidd 创建的虚拟屏默认位置由系统决定（实测落到 x=7680，和主屏之间留了空档），
必须紧贴主屏右边界，游戏窗口横跨两块屏时才不会有断裂区。
"""
import ctypes
import sys
from ctypes import wintypes

user32 = ctypes.windll.user32
user32.SetProcessDPIAware()


class POINTL(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class DISPLAY_DEVICE(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("DeviceName", wintypes.WCHAR * 32),
        ("DeviceString", wintypes.WCHAR * 128),
        ("StateFlags", wintypes.DWORD),
        ("DeviceID", wintypes.WCHAR * 128),
        ("DeviceKey", wintypes.WCHAR * 128),
    ]


class DEVMODE(ctypes.Structure):
    _fields_ = [
        ("dmDeviceName", wintypes.WCHAR * 32),
        ("dmSpecVersion", wintypes.WORD),
        ("dmDriverVersion", wintypes.WORD),
        ("dmSize", wintypes.WORD),
        ("dmDriverExtra", wintypes.WORD),
        ("dmFields", wintypes.DWORD),
        ("dmPosition", POINTL),
        ("dmDisplayOrientation", wintypes.DWORD),
        ("dmDisplayFixedOutput", wintypes.DWORD),
        ("dmColor", ctypes.c_short),
        ("dmDuplex", ctypes.c_short),
        ("dmYResolution", ctypes.c_short),
        ("dmTTOption", ctypes.c_short),
        ("dmCollate", ctypes.c_short),
        ("dmFormName", wintypes.WCHAR * 32),
        ("dmLogPixels", wintypes.WORD),
        ("dmBitsPerPel", wintypes.DWORD),
        ("dmPelsWidth", wintypes.DWORD),
        ("dmPelsHeight", wintypes.DWORD),
        ("dmDisplayFlags", wintypes.DWORD),
        ("dmDisplayFrequency", wintypes.DWORD),
        ("dmICMMethod", wintypes.DWORD),
        ("dmICMIntent", wintypes.DWORD),
        ("dmMediaType", wintypes.DWORD),
        ("dmDitherType", wintypes.DWORD),
        ("dmReserved1", wintypes.DWORD),
        ("dmReserved2", wintypes.DWORD),
        ("dmPanningWidth", wintypes.DWORD),
        ("dmPanningHeight", wintypes.DWORD),
    ]


DM_POSITION = 0x00000020
DM_PELSWIDTH = 0x00080000
DM_PELSHEIGHT = 0x00100000
DM_BITSPERPEL = 0x00040000
DM_DISPLAYFREQUENCY = 0x00400000
CDS_UPDATEREGISTRY = 0x00000001
DISP_CHANGE_SUCCESSFUL = 0
ENUM_CURRENT_SETTINGS = -1
DISPLAY_DEVICE_ATTACHED_TO_DESKTOP = 0x00000001
DISPLAY_DEVICE_PRIMARY_DEVICE = 0x00000004


def enum_displays():
    out = []
    i = 0
    while True:
        dd = DISPLAY_DEVICE()
        dd.cb = ctypes.sizeof(DISPLAY_DEVICE)
        if not user32.EnumDisplayDevicesW(None, i, ctypes.byref(dd), 0):
            break
        if dd.StateFlags & DISPLAY_DEVICE_ATTACHED_TO_DESKTOP:
            out.append((dd.DeviceName, dd.DeviceString, dd.StateFlags))
        i += 1
    return out


def current_mode(dev):
    dm = DEVMODE()
    dm.dmSize = ctypes.sizeof(DEVMODE)
    if not user32.EnumDisplaySettingsW(dev, ENUM_CURRENT_SETTINGS, ctypes.byref(dm)):
        return None
    return dm


def main():
    target_w = int(sys.argv[1]) if len(sys.argv) > 1 else 1920
    target_h = int(sys.argv[2]) if len(sys.argv) > 2 else 1080

    disps = enum_displays()
    print("检测到 %d 块显示器：" % len(disps))
    primary = None
    for dev, name, flags in disps:
        dm = current_mode(dev)
        pos = (dm.dmPosition.x, dm.dmPosition.y) if dm else (-1, -1)
        size = (dm.dmPelsWidth, dm.dmPelsHeight) if dm else (0, 0)
        is_primary = bool(flags & DISPLAY_DEVICE_PRIMARY_DEVICE)
        print("  %s  %s  pos=%s  %dx%d  %s"
              % (dev, name, pos, size[0], size[1], "[主]" if is_primary else ""))
        if is_primary:
            primary = (dev, dm)

    if not primary:
        print("找不到主显示器")
        return 1
    pdev, pdm = primary
    right_edge = pdm.dmPosition.x + pdm.dmPelsWidth
    print("主屏右边界 x=%d，虚拟屏应放在 (%d, 0)" % (right_edge, right_edge))

    others = [d for d in disps if d[0] != pdev]
    if not others:
        print("没有第二块显示器可调整")
        return 1

    for dev, name, flags in others:
        dm = current_mode(dev)
        if not dm:
            continue
        print("[调整] %s  原 (%d,%d) %dx%d" % (
            dev, dm.dmPosition.x, dm.dmPosition.y, dm.dmPelsWidth, dm.dmPelsHeight))
        dm.dmPosition.x = right_edge
        dm.dmPosition.y = 0
        dm.dmPelsWidth = target_w
        dm.dmPelsHeight = target_h
        dm.dmFields |= DM_POSITION | DM_PELSWIDTH | DM_PELSHEIGHT | DM_BITSPERPEL
        dm.dmBitsPerPel = 32
        rc = user32.ChangeDisplaySettingsExW(dev, ctypes.byref(dm), None,
                                             CDS_UPDATEREGISTRY, None)
        print("  ChangeDisplaySettingsEx -> %d (%s)"
              % (rc, "成功" if rc == DISP_CHANGE_SUCCESSFUL else "失败"))
        if rc != DISP_CHANGE_SUCCESSFUL:
            # 分辨率不支持时退回只挪位置
            dm.dmPelsWidth = current_mode(dev).dmPelsWidth
            dm.dmPelsHeight = current_mode(dev).dmPelsHeight
            dm.dmFields &= ~(DM_PELSWIDTH | DM_PELSHEIGHT)
            rc2 = user32.ChangeDisplaySettingsExW(dev, ctypes.byref(dm), None,
                                                  CDS_UPDATEREGISTRY, None)
            print("  仅移动位置 -> %d (%s)"
                  % (rc2, "成功" if rc2 == DISP_CHANGE_SUCCESSFUL else "失败"))
        break

    print("--- 调整后 ---")
    for dev, name, flags in enum_displays():
        dm = current_mode(dev)
        print("  %s pos=(%d,%d) %dx%d %s" % (
            dev, dm.dmPosition.x, dm.dmPosition.y, dm.dmPelsWidth, dm.dmPelsHeight,
            "[主]" if flags & DISPLAY_DEVICE_PRIMARY_DEVICE else ""))
    print("虚拟桌面 %dx%d" % (user32.GetSystemMetrics(78), user32.GetSystemMetrics(79)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
