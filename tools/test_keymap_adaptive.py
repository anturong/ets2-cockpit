# -*- coding: utf-8 -*-
"""键位自适应回归测试：模拟用户改键 / 纯手柄绑定，验证系统能跟随。"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ets2_keymap as km

ORIGINAL = "mix airhorn `keyboard.n?0 | semantical.airhorn?0`"


def run_case(label, text, expect_key=None, expect_source=None, expect_warning=False):
    fd, path = tempfile.mkstemp(suffix=".sii")
    os.close(fd)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    try:
        keys, info = km.build_keymap(controls_path=path)
        a = info["buttons"]["airhorn"]
        ok = True
        if expect_key is not None:
            ok &= a["display"] == expect_key
        if expect_source is not None:
            ok &= a["source"] == expect_source
        if expect_warning:
            ok &= bool(a["warning"])
        mark = "PASS" if ok else "FAIL"
        print("[%s] %-20s 键=%-8s 来源=%-18s 警告=%s" %
              (mark, label, a["display"], a["source"], a["warning"] or "无"))
        if not ok:
            print("       期望: 键=%s 来源=%s 警告=%s" %
                  (expect_key, expect_source, expect_warning))
        return ok
    finally:
        os.unlink(path)


def main():
    cfg = km.find_controls_sii()
    if not cfg:
        print("未找到 controls.sii，跳过真实配置测试")
        return 1
    with open(cfg, encoding="utf-8", errors="ignore") as f:
        text = f.read()
    if ORIGINAL not in text:
        print("当前 controls.sii 中未找到默认 airhorn 绑定，跳过")
        return 1

    results = []
    results.append(run_case("默认 N 键", text, "N", "game"))
    results.append(run_case("改成 J 键",
                            text.replace(ORIGINAL, "mix airhorn `keyboard.j?0 | semantical.airhorn?0`"),
                            "J", "game"))
    results.append(run_case("改成小键盘 5",
                            text.replace(ORIGINAL, "mix airhorn `keyboard.num5?0 | semantical.airhorn?0`"),
                            "Num5", "game"))
    results.append(run_case("改成左方括号",
                            text.replace(ORIGINAL, "mix airhorn `keyboard.lbracket?0 | semantical.airhorn?0`"),
                            "[", "game"))
    results.append(run_case("纯手柄绑定",
                            text.replace(ORIGINAL, "mix airhorn `joy.b5?0 | semantical.airhorn?0`"),
                            "N", "semantical-default", True))
    results.append(run_case("手柄+键盘并存",
                            text.replace(ORIGINAL, "mix airhorn `keyboard.q?0 | joy.b5?0 | semantical.airhorn?0`"),
                            "Q", "game", True))

    # 手动覆盖优先级
    _, info = km.build_keymap(controls_path=cfg, user_override={"airhorn": "0x48"})
    a = info["buttons"]["airhorn"]
    ok = a["display"] == "VK72" and a["source"] == "user"
    print("[%s] %-20s 键=%-8s 来源=%s" % ("PASS" if ok else "FAIL", "手动覆盖优先级", a["display"], a["source"]))
    results.append(ok)

    print("\n%d/%d 通过" % (sum(results), len(results)))
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
