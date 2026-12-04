# -*- coding: utf-8 -*-
"""
欧卡中控 · 坐标服务守护进程
------------------------------------------------------------------
职责：
  1. 常驻检测 8890 端口（telemetry_server.py）存活
  2. 挂掉自动拉起
  3. 写日志到 tools/telemetry_guard.log
  4. 单实例锁，避免重复拉起

由 Windows 启动文件夹的 VBS 用 pythonw 无窗口拉起。
"""
import os
import sys
import time
import socket
import subprocess
from datetime import datetime

BASE = r"D:\RAID_NAS备份\x\欧卡中控"
TOOLS = os.path.join(BASE, "tools")
PY = r"C:\Users\41456\.workbuddy\binaries\python\versions\3.13.12\python.exe"
SERVER = os.path.join(TOOLS, "telemetry_server.py")
LOG = os.path.join(TOOLS, "telemetry_guard.log")
LOCK = os.path.join(TOOLS, "telemetry_guard.lock")
PORT = 8890
CHECK_INTERVAL = 5

CREATE_NO_WINDOW = 0x08000000


def log(msg):
    line = "[%s] %s" % (datetime.now().strftime("%H:%M:%S"), msg)
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass
    print(line, flush=True)


def port_open(port):
    s = socket.socket()
    s.settimeout(1)
    try:
        return s.connect_ex(("127.0.0.1", port)) == 0
    finally:
        s.close()


def single_instance():
    if os.path.exists(LOCK):
        try:
            pid = int(open(LOCK, encoding="utf-8").read().strip())
            out = subprocess.run(
                ["tasklist", "/FI", "PID eq %d" % pid],
                capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=5,
            ).stdout or ""
            if str(pid) in out and "python" in out.lower():
                return False
        except Exception:
            pass
    with open(LOCK, "w", encoding="utf-8") as f:
        f.write(str(os.getpid()))
    return True


def start_server():
    try:
        subprocess.Popen(
            [PY, SERVER, "--port", str(PORT)],
            cwd=TOOLS,
            creationflags=CREATE_NO_WINDOW,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return True
    except Exception as e:
        log("拉起坐标服务失败: %s" % e)
        return False


def main():
    if not single_instance():
        log("已有守护实例在运行，退出")
        return
    log("=== 坐标服务守护启动 ===")
    if not port_open(PORT):
        log("8890 未监听，拉起坐标服务")
        start_server()
    else:
        log("8890 已在监听，跳过拉起")
    while True:
        time.sleep(CHECK_INTERVAL)
        if not port_open(PORT):
            log("8890 掉线，重新拉起坐标服务")
            start_server()


if __name__ == "__main__":
    main()
