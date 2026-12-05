# -*- coding: utf-8 -*-
"""前端资源单一来源同步（契约 v2 §5）。

唯一可编辑源：仓库 app/web/
生成物：APK 构建目录 D:/ETS2HubBuild/app/src/main/assets/web/

用法：
    python tools/sync_web_assets.py            # 同步 + 校验
    python tools/sync_web_assets.py --check    # 只校验，不同步（发版前 CI 用）
"""
import hashlib
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "app", "web")
DST = os.environ.get(
    "ETS2_BUILD_WEB",
    r"D:/ETS2HubBuild/app/src/main/assets/web")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    check_only = "--check" in sys.argv
    if not os.path.isdir(DST):
        print("目标目录不存在: %s" % DST)
        return 2
    files = sorted(
        f for f in os.listdir(SRC)
        if os.path.isfile(os.path.join(SRC, f)) and not f.startswith(".")
    )
    bad = []
    for f in files:
        s = os.path.join(SRC, f)
        d = os.path.join(DST, f)
        if not check_only:
            shutil.copy2(s, d)
        if not os.path.exists(d):
            bad.append((f, "MISSING"))
            continue
        hs, hd = sha256(s), sha256(d)
        if hs != hd:
            bad.append((f, "%s != %s" % (hs[:8], hd[:8])))
        else:
            print("  OK  %-20s %s" % (f, hs[:12]))
    if bad:
        print("\n不一致（发版阻断）:")
        for f, why in bad:
            print("  FAIL %-20s %s" % (f, why))
        return 1
    print("\n%s：%d 个文件全部一致。" % ("校验通过" if check_only else "同步完成", len(files)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
