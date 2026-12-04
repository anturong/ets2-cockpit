# -*- coding: utf-8 -*-
"""
Interception 驱动级键盘注入（穿透 DirectInput）
------------------------------------------------------------------
背景：ETS2 用 DirectInput 8 直接读硬件，SendInput 只能送字母键，
      OEM 符号键（[ ] ; '）被过滤。Interception 是内核 filter driver，
      在驱动层注入，游戏无法区分，任何键都能送到。

依赖：Interception 驱动已安装（install-interception.exe /install）+ 重启，
      以及 interception.dll（随包提供）。

用法：
    ict = Interception(dll_path)
    ict.send(scancode, down=True)   # 按下
    ict.send(scancode, down=False)  # 释放
    ict.close()
"""
import ctypes
import os

KEY_DOWN = 0x00
KEY_UP = 0x01
KEY_E0 = 0x02


class KeyStroke(ctypes.Structure):
    _fields_ = [
        ("code", ctypes.c_ushort),          # scancode
        ("state", ctypes.c_ushort),         # KEY_DOWN / KEY_UP / KEY_E0
        ("information", ctypes.c_uint),
    ]


class InterceptionError(RuntimeError):
    pass


class Interception:
    """Interception 驱动封装。构造失败说明驱动未安装或未重启。"""

    def __init__(self, dll_path):
        if not os.path.exists(dll_path):
            raise InterceptionError("interception.dll 不存在: %s" % dll_path)
        try:
            self.dll = ctypes.CDLL(dll_path)
        except OSError as e:
            raise InterceptionError("加载 interception.dll 失败: %s" % e)

        d = self.dll
        d.interception_create_context.restype = ctypes.c_void_p
        d.interception_create_context.argtypes = []
        d.interception_destroy_context.restype = None
        d.interception_destroy_context.argtypes = [ctypes.c_void_p]
        d.interception_send.restype = ctypes.c_int
        d.interception_send.argtypes = [
            ctypes.c_void_p, ctypes.c_int,
            ctypes.POINTER(KeyStroke), ctypes.c_uint,
        ]
        d.interception_is_keyboard.restype = ctypes.c_int
        d.interception_is_keyboard.argtypes = [ctypes.c_int]
        d.interception_is_invalid.restype = ctypes.c_int
        d.interception_is_invalid.argtypes = [ctypes.c_int]

        self.ctx = d.interception_create_context()
        if not self.ctx:
            raise InterceptionError(
                "interception_create_context 返回空 —— 驱动未安装或安装后未重启"
            )

        # 键盘设备 id 为 1..10。取第一个有效键盘。
        self.device = None
        for i in range(1, 11):
            if d.interception_is_keyboard(i) and not d.interception_is_invalid(i):
                self.device = i
                break
        if self.device is None:
            self.close()
            raise InterceptionError("找不到可用键盘设备")

    def send(self, scancode, down=True, extended=False):
        """在驱动层注入一次按键。返回 True 表示成功。"""
        if not self.ctx:
            return False
        state = KEY_DOWN if down else KEY_UP
        if extended:
            state |= KEY_E0
        st = KeyStroke(int(scancode) & 0xFF, state, 0)
        n = self.dll.interception_send(self.ctx, self.device, ctypes.byref(st), 1)
        return n == 1

    def close(self):
        if getattr(self, "ctx", None):
            try:
                self.dll.interception_destroy_context(self.ctx)
            except Exception:
                pass
            self.ctx = None
