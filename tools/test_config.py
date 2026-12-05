# -*- coding: utf-8 -*-
"""验证脚本共享配置：宿主地址从环境变量读取，不写死 IP。

用法：
    set ETS2_HOST=http://192.168.1.5:8890
    python tools/cdp_verify.py
默认 http://127.0.0.1:8890（模拟器/adb reverse 场景）。
"""
import os

DEFAULT_HOST = "http://127.0.0.1:8890"


def host():
    v = os.environ.get("ETS2_HOST", DEFAULT_HOST).strip().rstrip("/")
    if not v:
        v = DEFAULT_HOST
    return v


def telemetry_url():
    return host() + "/telemetry"


def host_port():
    """返回 (host_without_scheme, port)，供 adb reverse / Fetch 拦截用。"""
    v = host()
    if "://" in v:
        v = v.split("://", 1)[1]
    v = v.rstrip("/")
    if ":" in v:
        h, p = v.rsplit(":", 1)
        return h, p
    return v, "8890"


if __name__ == "__main__":
    print("ETS2_HOST =", host())
    print("telemetry =", telemetry_url())
    print("host_port =", host_port())
