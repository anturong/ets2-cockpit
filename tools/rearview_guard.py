# -*- coding: utf-8 -*-
"""
欧卡中控 · 后视推流守护进程
------------------------------------------------------------------
职责：
  1. 常驻循环，检测 mediamtx.exe 与 ffmpeg 推流进程存活
  2. 任一挂掉自动拉起（ffmpeg 带退避，锁屏失败时不疯狂重启）
  3. 写日志到 tools/rearview_guard.log
  4. 单实例：已有守护在跑则直接退出，避免重复拉起

由 Windows 启动文件夹的 VBS 用 pythonw 无窗口拉起，完全脱离 SimHub。
"""
import os
import sys
import time
import subprocess
from datetime import datetime

BASE = r"D:\RAID_NAS备份\x\欧卡中控"
TOOLS = os.path.join(BASE, "tools")
FFMPEG = (r"C:\Users\41456\AppData\Local\Microsoft\WinGet\Packages"
          r"\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe"
          r"\ffmpeg-8.1.1-full_build\bin\ffmpeg.exe")
MEDIAMTX = os.path.join(TOOLS, "mediamtx", "mediamtx.exe")
MTX_DIR = os.path.join(TOOLS, "mediamtx")
LOG = os.path.join(TOOLS, "rearview_guard.log")
LOCK = os.path.join(TOOLS, "rearview_guard.lock")
RTSP = "rtsp://127.0.0.1:8554/rearview"

FF_ARGS = [
    "-hide_banner", "-loglevel", "warning", "-y",
    "-f", "gdigrab", "-framerate", "30", "-draw_mouse", "0",
    "-offset_x", "0", "-offset_y", "0", "-video_size", "1280x720",
    "-i", "desktop",
    "-c:v", "h264_nvenc", "-preset", "p1", "-tune", "ll",
    "-b:v", "3M", "-g", "30",
    "-f", "rtsp", "-rtsp_transport", "tcp", RTSP,
]

CREATE_NO_WINDOW = 0x08000000


def log(msg):
    line = "[%s] %s" % (datetime.now().strftime("%H:%M:%S"), msg)
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass
    print(line, flush=True)


def single_instance():
    """用锁文件 + 端口占用判断，避免多个守护互相打架。"""
    if os.path.exists(LOCK):
        try:
            pid = int(open(LOCK, encoding="utf-8").read().strip())
            # Windows: tasklist 查该 pid 是否还在（中文输出是 GBK，用容错解码）
            out = subprocess.run(
                ["tasklist", "/FI", "PID eq %d" % pid],
                capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=5
            ).stdout or ""
            if str(pid) in out:
                return False
        except Exception:
            pass
    with open(LOCK, "w", encoding="utf-8") as f:
        f.write(str(os.getpid()))
    return True


def start_mediamtx():
    try:
        subprocess.Popen([MEDIAMTX], cwd=MTX_DIR,
                         creationflags=CREATE_NO_WINDOW,
                         stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
        log("mediamtx 已拉起")
    except Exception as e:
        log("mediamtx 拉起失败: %s" % e)


def start_ffmpeg():
    try:
        subprocess.Popen([FFMPEG] + FF_ARGS, cwd=TOOLS,
                         creationflags=CREATE_NO_WINDOW,
                         stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
        log("ffmpeg 推流已拉起 -> %s" % RTSP)
    except Exception as e:
        log("ffmpeg 拉起失败: %s" % e)


def alive(image_name):
    try:
        out = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq %s" % image_name],
            capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=5
        ).stdout or ""
        return image_name.lower() in out.lower()
    except Exception:
        return False


def main():
    if not single_instance():
        log("已有守护实例在运行，退出")
        return
    log("=== 后视推流守护启动 v2（GBK容错检测修复版）===")
    ff_fail = 0
    while True:
        try:
            if not alive("mediamtx.exe"):
                log("mediamtx 不在，重启")
                start_mediamtx()
                time.sleep(2)

            if not alive("ffmpeg.exe"):
                # 锁屏时 gdigrab 会秒退；指数退避，最长 60s，避免刷屏
                delay = min(60, 2 ** ff_fail)
                ff_fail += 1
                log("ffmpeg 不在，%ds 后重试（连续第 %d 次）" % (delay, ff_fail))
                time.sleep(delay)
                start_ffmpeg()
                time.sleep(3)
                if alive("ffmpeg.exe"):
                    log("ffmpeg 恢复推流")
                    ff_fail = 0
            else:
                if ff_fail:
                    ff_fail = 0
                time.sleep(5)
        except KeyboardInterrupt:
            log("守护收到中断，退出")
            break
        except Exception as e:
            log("守护循环异常: %s" % e)
            time.sleep(5)


if __name__ == "__main__":
    main()
