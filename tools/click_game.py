import ctypes
import time

u = ctypes.windll.user32
u.GetForegroundWindow.restype = ctypes.c_void_p
u.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
u.SetForegroundWindow.argtypes = [ctypes.c_void_p]
u.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
u.ClientToScreen.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
u.mouse_event.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32,
                          ctypes.c_uint32, ctypes.c_size_t]


class POINT(ctypes.Structure):
    _fields_ = [('x', ctypes.c_long), ('y', ctypes.c_long)]


def click_client(hwnd, cx, cy):
    """在窗口客户区坐标 (cx, cy) 处点击左键。"""
    pt = POINT(int(cx), int(cy))
    u.ClientToScreen(hwnd, ctypes.byref(pt))
    u.SetCursorPos(pt.x, pt.y)
    time.sleep(0.25)
    u.mouse_event(0x0002, 0, 0, 0, 0)   # LEFTDOWN
    time.sleep(0.08)
    u.mouse_event(0x0004, 0, 0, 0, 0)   # LEFTUP
    time.sleep(0.3)


if __name__ == '__main__':
    import sys
    import mjpeg_server as m
    win = m.find_game_window()
    if not win:
        print('未找到游戏窗口')
        raise SystemExit(1)
    hwnd, w, h = win
    u.ShowWindow(hwnd, 9)
    u.SetForegroundWindow(hwnd)
    time.sleep(0.4)
    # 传入比例坐标（相对画面宽高），换算成客户区像素
    rx, ry = (float(sys.argv[1]), float(sys.argv[2])) if len(sys.argv) > 2 else (0.193, 0.440)
    g = m.WindowGrabber(hwnd, w, h)
    cw, ch = g.cw, g.ch
    g.close()
    click_client(hwnd, rx * cw, ry * ch)
    print('已点击客户区比例 (%.3f, %.3f) => 像素 (%d, %d)，客户区 %dx%d'
          % (rx, ry, int(rx * cw), int(ry * ch), cw, ch))
