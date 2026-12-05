# -*- coding: utf-8 -*-
"""欧卡中控 PC 端一键启动 / 状态 / 停止（单进程 host 版）。

用法：
    python start_all.py            启动 host 单进程并做健康检查
    python start_all.py --status   只查看状态
    python start_all.py --stop     停止本脚本启动的 host

host.py 单进程内含 8890/8894/8896/8898 四个服务 + ffmpeg 子进程 + 看门狗。
本脚本保留旧的多进程启动逻辑作为兼容回退：host.py 不存在时使用。
"""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)
PID_FILE = os.path.join(BASE, ".pids.json")
PYW = sys.executable

SERVICES = [
    ("telemetry", 8890, "telemetry_server.py", ["--port", "8890"], "/ping"),
    ("key",       8894, "key_server.py",       ["--port", "8894"], "/status"),
    ("mjpeg",     8896, "mjpeg_server.py",     ["--port", "8896"], "/status"),
    ("tile",      8898, "tile_proxy.py",       ["--port", "8898"], None),
]

MTX_EXE = os.path.join(BASE, "mediamtx", "mediamtx.exe")
MTX_CFG = os.path.join(BASE, "mediamtx", "mediamtx.yml")
MTX_PORTS = (8554, 8891)
PORT_HOST = 8899


def port_open(port, host="127.0.0.1"):
    s = socket.socket()
    s.settimeout(0.3)
    try:
        s.connect((host, port))
        return True
    except Exception:
        return False
    finally:
        s.close()


def http_ok(port, path, timeout=1.2):
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d%s" % (port, path), timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def load_pids():
    try:
        with open(PID_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_pids(d):
    with open(PID_FILE, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)


def pid_alive(pid):
    try:
        out = subprocess.check_output(
            ["tasklist", "/FI", "PID eq %d" % pid, "/FO", "CSV", "/NH"],
            text=True, encoding="utf-8", errors="ignore", creationflags=0x08000000)
        return str(pid) in out
    except Exception:
        return False


def spawn(name, cmd, cwd, pids):
    try:
        # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP：
        # 脱离父进程组，避免启动脚本退出时（或工具清理进程树时）连带杀掉子服务
        flags = 0x00000008 | 0x00000200
        p = subprocess.Popen(cmd, cwd=cwd, creationflags=flags,
                             stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             close_fds=True)
        pids[name] = p.pid
        return p.pid
    except Exception as e:
        print("  [启动失败] %s: %s" % (name, e))
        return None


def do_start(with_mtx=True):
    pids = load_pids()
    changed = False
    print("=== 欧卡中控 PC 端启动 ===")
    print("Python: %s" % PYW)

    # 优先用单进程 host（含看门狗）
    host_py = os.path.join(BASE, "host.py")
    if os.path.exists(host_py) and not port_open(PORT_HOST):
        pid = spawn("host", [PYW, host_py], BASE, pids)
        print("  host       启动 PID=%s（单进程，含 4 服务 + ffmpeg + 看门狗）" % pid)
        save_pids(pids)
        time.sleep(4)
        do_status()
        return

    for name, port, script, args, path in SERVICES:
        if port_open(port):
            print("  %-10s 端口 %d 已占用 -> 跳过" % (name, port))
            continue
        cmd = [PYW, os.path.join(BASE, script)] + args
        pid = spawn(name, cmd, BASE, pids)
        print("  %-10s 启动 PID=%s -> %s" % (name, pid, script))
        changed = True

    if with_mtx:
        if port_open(MTX_PORTS[0]) or port_open(MTX_PORTS[1]):
            print("  mediamtx   端口已占用 -> 跳过")
        elif os.path.exists(MTX_EXE):
            pid = spawn("mediamtx", [MTX_EXE, MTX_CFG], os.path.dirname(MTX_EXE), pids)
            print("  mediamtx   启动 PID=%s" % pid)
            changed = True
        else:
            print("  mediamtx   未找到程序，跳过（MJPEG 链路不依赖它）")
    else:
        print("  mediamtx   按参数跳过")

    if changed:
        save_pids(pids)
        time.sleep(2.5)

    print("\n=== 健康检查（最多等 12 秒）===")
    for attempt in range(12):
        rows = []
        all_ok = True
        for name, port, script, args, path in SERVICES:
            up = port_open(port)
            if path:
                up = up and http_ok(port, path)
            rows.append((name, port, up))
            all_ok = all_ok and up
        if all_ok:
            break
        time.sleep(1)

    for name, port, up in rows:
        print("  %-10s :%-5d %s" % (name, port, "OK" if up else "未就绪"))
    if with_mtx:
        for port in MTX_PORTS:
            print("  %-10s :%-5d %s" % ("mediamtx", port, "OK" if port_open(port) else "未就绪"))

    lan = get_lan_ip()
    print("\n平板访问地址（局域网）:")
    print("  http://%s:8890/telemetry" % lan)
    print("  注意：真平板用局域网 IP；模拟器验证走 adb reverse 127.0.0.1")
    print("\n全部就绪" if all_ok else "\n有服务未就绪，请检查日志或重跑本脚本")


def do_status():
    print("=== 服务状态 ===")
    if port_open(PORT_HOST):
        try:
            with urllib.request.urlopen("http://127.0.0.1:%d/status" % PORT_HOST, timeout=2) as r:
                d = json.load(r)
            print("  模式: host 单进程  ok=%s" % d.get("ok"))
            for k, v in d.get("checks", {}).items():
                print("    %-14s %s" % (k, v))
            return
        except Exception:
            pass
    for name, port, script, args, path in SERVICES:
        up = port_open(port)
        if path:
            up = up and http_ok(port, path)
        print("  %-10s :%-5d %s" % (name, port, "OK" if up else "停止"))
    for name, ports in [("mediamtx", MTX_PORTS)]:
        print("  %-10s %s" % (name, " / ".join(
            "%d:%s" % (p, "OK" if port_open(p) else "停止") for p in ports)))
    try:
        with urllib.request.urlopen("http://127.0.0.1:8890/health", timeout=2) as r:
            d = json.load(r)
        print("\n遥测 /health: ok=%s" % d.get("ok"))
        for k, v in d.get("checks", {}).items():
            print("  %-10s %s" % (k, "OK" if v.get("ok") else "停止"))
    except Exception as e:
        print("\n遥测 /health 不可用: %s" % e)


def do_stop():
    pids = load_pids()
    if not pids:
        print("没有本脚本记录的子进程")
        return
    print("=== 停止本脚本启动的服务 ===")
    for name, pid in pids.items():
        if pid_alive(pid):
            try:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)],
                               capture_output=True, creationflags=0x08000000)
                print("  %-10s PID=%s 已停止" % (name, pid))
            except Exception as e:
                print("  %-10s PID=%s 停止失败: %s" % (name, pid, e))
        else:
            print("  %-10s PID=%s 已退出" % (name, pid))
    save_pids({})


def get_lan_ip():
    """取真实网卡 IP（契约 v2：不写死 IP，过滤虚拟网卡/代理 tun）。"""
    try:
        from gateway import get_lan_ips
        ips = get_lan_ips()
        if ips:
            return ips[0]
    except Exception:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        if ip and not ip.startswith("169.254."):
            return ip
    except Exception:
        pass
    return "127.0.0.1"


if __name__ == "__main__":
    args = sys.argv[1:]
    if "--stop" in args:
        do_stop()
    elif "--status" in args:
        do_status()
    else:
        do_start(with_mtx="--no-mediamtx" not in args)
