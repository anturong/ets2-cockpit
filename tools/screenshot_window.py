# -*- coding: utf-8 -*-
"""用 Win32 API 截取指定窗口为 BMP，便于查看启动选项对话框内容。"""
import ctypes
import struct
import sys

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32

hwnd = int(sys.argv[1]) if len(sys.argv) > 1 else 1578236
out = sys.argv[2] if len(sys.argv) > 2 else "window.bmp"

class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", ctypes.c_uint32), ("biWidth", ctypes.c_int32),
                ("biHeight", ctypes.c_int32), ("biPlanes", ctypes.c_uint16),
                ("biBitCount", ctypes.c_uint16), ("biCompression", ctypes.c_uint32),
                ("biSizeImage", ctypes.c_uint32), ("biXPelsPerMeter", ctypes.c_int32),
                ("biYPelsPerMeter", ctypes.c_int32), ("biClrUsed", ctypes.c_uint32),
                ("biClrImportant", ctypes.c_uint32)]

r = RECT()
user32.GetWindowRect(hwnd, ctypes.byref(r))
w, h = r.right - r.left, r.bottom - r.top
print("窗口尺寸:", w, h)

hdc = user32.GetWindowDC(hwnd)
memdc = gdi32.CreateCompatibleDC(hdc)
hbmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
gdi32.SelectObject(memdc, hbmp)
ok = user32.PrintWindow(hwnd, memdc, 0)
print("PrintWindow:", ok)

bi = BITMAPINFOHEADER()
bi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
bi.biWidth = w
bi.biHeight = -h
bi.biPlanes = 1
bi.biBitCount = 32
bi.biCompression = 0
buf = (ctypes.c_ubyte * (w * h * 4))()
gdi32.GetDIBits(memdc, hbmp, 0, h, buf, ctypes.byref(bi), 0)

hdr = b"BM" + struct.pack("<IHHI", 54 + len(buf), 0, 0, 54)
hdr += struct.pack("<IiiHHIIiiII", 40, w, h, 1, 32, 0, len(buf), 0, 0, 0, 0)
with open(out, "wb") as f:
    f.write(hdr)
    f.write(buf)
print("已保存:", out)
