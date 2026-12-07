import ctypes
import time

u = ctypes.windll.user32
k = ctypes.windll.kernel32

u.GetWindowTextW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
u.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
u.GetForegroundWindow.restype = ctypes.c_void_p
u.AttachThreadInput.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_bool]
u.SetForegroundWindow.argtypes = [ctypes.c_void_p]
u.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
u.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
                           ctypes.c_int, ctypes.c_int, ctypes.c_uint32]
u.BringWindowToTop.argtypes = [ctypes.c_void_p]
u.IsIconic.argtypes = [ctypes.c_void_p]


def title_of(h):
    buf = ctypes.create_unicode_buffer(256)
    u.GetWindowTextW(h, buf, 256)
    return buf.value


def force_foreground(hwnd):
    if u.IsIconic(hwnd):
        u.ShowWindow(hwnd, 9)
    # 先置顶再取消置顶，配合线程输入附加，绕过前台锁定
    u.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002)
    u.SetWindowPos(hwnd, -2, 0, 0, 0, 0, 0x0001 | 0x0002)
    fg = u.GetForegroundWindow()
    if fg and fg != hwnd:
        t_fg = u.GetWindowThreadProcessId(fg, None)
        t_me = k.GetCurrentThreadId()
        u.AttachThreadInput(t_me, t_fg, True)
        u.BringWindowToTop(hwnd)
        u.SetForegroundWindow(hwnd)
        u.AttachThreadInput(t_me, t_fg, False)
    else:
        u.SetForegroundWindow(hwnd)
    time.sleep(0.5)
    return u.GetForegroundWindow()


if __name__ == '__main__':
    import mjpeg_server as m
    win = m.find_game_window()
    if not win:
        print('未找到游戏窗口')
        raise SystemExit(1)
    hwnd = win[0]
    fg_before = u.GetForegroundWindow()
    print('前台(前):', fg_before, repr(title_of(fg_before)))
    fg_after = force_foreground(hwnd)
    print('目标窗口:', hwnd, repr(title_of(hwnd)))
    print('前台(后):', fg_after, '匹配:', fg_after == hwnd)
