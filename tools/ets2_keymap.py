# -*- coding: utf-8 -*-
"""
ETS2 / ATS 键位自适应解析（产品化通用方案）
=====================================================
目标：App 按钮不绑死物理键，而是"系统适应用户的游戏键位设置"。

三层来源（优先级从高到低）：
  1. 用户手动覆盖（keymap_user.json）—— 纯手柄绑定等解析不到的兜底
  2. 自动解析 controls.sii —— 用户在游戏内自定义的任意键盘键
  3. ETS2 默认键 / semantical 默认键 —— 未显式绑定的动作

设计要点：
  - 支持 ETS2 与 ATS 双游戏、多 Steam profile，自动定位当前 profile
  - 一个动作同时绑键盘 + 手柄时，取键盘键注入（ETS2 允许并存，键盘注入有效）
  - 纯手柄绑定时标记 warning，提示用户在游戏内保留键盘键或手动指定
  - 找不到配置文件时全量回落默认值，绝不报错导致服务不可用

对外 API：
  find_controls_sii(game, explicit)  -> 定位配置文件
  parse_controls_sii(path)           -> 解析 mix 动作
  build_keymap(...)                  -> (keys, info) 直接喂给 key_server
  load_user_override / save_user_override
  resolve_key_name(name)             -> (vk, extended, display)
"""
import json
import os
import re
from pathlib import Path

# ---------------------------------------------------------------------------
# 1. ETS2 键名 -> (Windows VK, 是否扩展键)
# ---------------------------------------------------------------------------
ETS2_KEY_TO_VK = {}
for _c in "abcdefghijklmnopqrstuvwxyz":
    ETS2_KEY_TO_VK[_c] = (ord(_c.upper()), False)
for _i in range(10):
    ETS2_KEY_TO_VK["key%d" % _i] = (0x30 + _i, False)   # 主键盘数字 1-0
    ETS2_KEY_TO_VK["num%d" % _i] = (0x60 + _i, False)   # 小键盘数字
for _i in range(1, 13):
    ETS2_KEY_TO_VK["f%d" % _i] = (0x70 + _i - 1, False)
ETS2_KEY_TO_VK.update({
    "lbracket": (0xDB, False), "rbracket": (0xDD, False),
    "semicolon": (0xBA, False), "apostrophe": (0xDE, False),
    "grave": (0xC0, False), "equal": (0xBB, False), "minus": (0xBD, False),
    "comma": (0xBC, False), "period": (0xBE, False), "slash": (0xBF, False),
    "backslash": (0xDC, False),
    "space": (0x20, False), "esc": (0x1B, False), "enter": (0x0D, False),
    "tab": (0x09, False), "caps": (0x14, False), "backspace": (0x08, False),
    "uarrow": (0x26, True), "darrow": (0x28, True),
    "larrow": (0x25, True), "rarrow": (0x27, True),
    "lshift": (0xA0, False), "rshift": (0xA1, False),
    "lctrl": (0xA2, False), "rctrl": (0xA3, False),
    "lalt": (0xA4, False), "ralt": (0xA5, False),
    "lcmd": (0x5B, True), "rcmd": (0x5C, True),
    "home": (0x24, True), "end": (0x23, True),
    "pgup": (0x21, True), "pgdn": (0x22, True),
    "ins": (0x2D, True), "del": (0x2E, True),
    "pause": (0x13, False), "scrollock": (0x91, False),
    "numlock": (0x90, False), "numplus": (0x6B, False),
    "numminus": (0x6D, False), "nummultiply": (0x6A, False),
    "numslash": (0x6F, True), "numperiod": (0x6E, False),
    "numenter": (0x6C, True),
})

KEY_DISPLAY = {
    "lbracket": "[", "rbracket": "]", "semicolon": ";", "apostrophe": "'",
    "grave": "`", "equal": "=", "minus": "-", "comma": ",", "period": ".",
    "slash": "/", "backslash": "\\",
    "space": "Space", "esc": "Esc", "enter": "Enter", "tab": "Tab",
    "caps": "Caps", "backspace": "Backspace",
    "uarrow": "↑", "darrow": "↓", "larrow": "←", "rarrow": "→",
    "lshift": "LShift", "rshift": "RShift", "lctrl": "LCtrl", "rctrl": "RCtrl",
    "lalt": "LAlt", "ralt": "RAlt", "lcmd": "Win", "rcmd": "RWin",
    "home": "Home", "end": "End", "pgup": "PgUp", "pgdn": "PgDn",
    "ins": "Ins", "del": "Del", "pause": "Pause", "scrollock": "Scroll",
    "numlock": "NumLock", "numplus": "Num+", "numminus": "Num-",
    "nummultiply": "Num*", "numslash": "Num/", "numperiod": "Num.",
    "numenter": "NumEnter",
}
for _i in range(10):
    KEY_DISPLAY["key%d" % _i] = str(_i)
    KEY_DISPLAY["num%d" % _i] = "Num%d" % _i
for _i in range(1, 13):
    KEY_DISPLAY["f%d" % _i] = "F%d" % _i

# ---------------------------------------------------------------------------
# 2. App 按钮 -> ETS2 动作名（按优先级尝试）
# ---------------------------------------------------------------------------
APP_ACTIONS = {
    "light":       ("light",),
    "highbeam":    ("hblight",),
    "hazard":      ("flasher4way",),
    "left":        ("lblinker",),
    "right":       ("rblinker",),
    "wiper":       ("wipers",),
    "horn":        ("horn",),
    "airhorn":     ("airhorn",),
    "ret_up":      ("retarderup",),
    "ret_down":    ("retarderdown",),
    # 游戏里停车制动的动作名是 parkingbrake（默认 Space）；
    # handbrake 只是手柄语义，键盘侧必须查 parkingbrake 才能跟到用户改过的键
    "handbrake":   ("parkingbrake", "handbrake"),
    "ignition":    ("ignitionstrt", "ignitionon", "ignitionoff"),
    "beacon":      ("beacon",),
    "enginebrake": ("engbraketog", "engbrakeup", "engbrakedwn"),
    "cruise":      ("cruiectrlinc", "cruiseon"),
    "map":         ("navmap",),
    "f2":          ("showmirrors",),
    "attach":      ("attach",),
}
for _i in range(1, 9):
    APP_ACTIONS["cam%d" % _i] = ("cam%d" % _i,)

# UI 导航键：不对应游戏动作，直接用默认键
APP_UI_KEYS = {
    "enter": "enter", "esc": "esc",
    "up": "uarrow", "down": "darrow",
    "leftarrow": "larrow", "rightarrow": "rarrow",
    # 显示/隐藏 Route Advisor（游戏内 F3），副屏抓图需要它可见
    "hud": ("showhud",),
    # 导航面板缩放（游戏内 F5）
    "navzoom": ("advzoomout",),
}

# ---------------------------------------------------------------------------
# 3. semantical-only 动作的默认键盘键（ETS2 语义层默认映射）
# ---------------------------------------------------------------------------
SEMANTICAL_DEFAULT_KEY = {
    "handbrake": "space",
    "ignitionstrt": "e", "ignitionon": "e", "ignitionoff": "e",
    "engbraketog": "b", "engbrakeup": "b", "engbrakedwn": "b",
    "cruiectrlinc": "c", "cruiseon": "c",
    "entrdoors": None,
}

# ---------------------------------------------------------------------------
# 4. App 按钮 -> 默认键名（找不到 controls.sii 时的兜底）
# ---------------------------------------------------------------------------
DEFAULT_KEY_NAME = {
    "light": "l", "highbeam": "k", "hazard": "f",
    "left": "lbracket", "right": "rbracket", "wiper": "p",
    "horn": "h", "airhorn": "n", "ret_up": "semicolon",
    "ret_down": "apostrophe", "handbrake": "space",
    "ignition": "e", "beacon": "o", "enginebrake": "b",
    "cruise": "c", "map": "m", "f2": "f2", "attach": "t",
    "enter": "enter", "esc": "esc", "up": "uarrow", "down": "darrow",
    "leftarrow": "larrow", "rightarrow": "rarrow",
}
for _i in range(1, 9):
    DEFAULT_KEY_NAME["cam%d" % _i] = "key%d" % _i

# ---------------------------------------------------------------------------
# 解析
# ---------------------------------------------------------------------------
MIX_RE = re.compile(r'config_lines\[\d+\]\s*:\s*"\s*mix\s+([a-z0-9_]+)\s+`([^`]*)`\s*"')
KEY_RE = re.compile(r'keyboard\.([a-z0-9]+)\?\d+')
JOY_RE = re.compile(r'\b(?:joy|ui_joy|di8|xinput)\.')
PROFILE_RE = re.compile(r'steam/profiles/([0-9A-Fa-f]+)/')

GAME_DIRS = {
    "ets2": "Euro Truck Simulator 2",
    "ats": "American Truck Simulator",
}


def _game_base(game):
    return Path.home() / "Documents" / GAME_DIRS.get(game, GAME_DIRS["ets2"])


def find_controls_sii(game=None, explicit=None):
    """定位当前生效的 controls.sii。

    顺序：显式路径 > ETS2_CONTROLS_SII 环境变量 > game.log 中的当前 profile
          > steam_profiles 下 mtime 最新的 profile。ETS2/ATS 都试。
    """
    if explicit:
        p = Path(explicit)
        return p if p.exists() else None
    env = os.environ.get("ETS2_CONTROLS_SII")
    if env:
        p = Path(env)
        return p if p.exists() else None

    games = []
    if game in GAME_DIRS:
        games.append(game)
    games += ["ets2", "ats"]
    for g in dict.fromkeys(games):
        base = _game_base(g)
        if not base.exists():
            continue
        log = base / "game.log.txt"
        if log.exists():
            try:
                text = log.read_text(encoding="utf-8", errors="ignore")
                ids = PROFILE_RE.findall(text)
                if ids:
                    p = base / "steam_profiles" / ids[-1] / "controls.sii"
                    if p.exists():
                        return p
            except Exception:
                pass
        candidates = list((base / "steam_profiles").glob("*/controls.sii"))
        if candidates:
            return max(candidates, key=lambda p: p.stat().st_mtime)
    return None


def parse_controls_sii(path):
    """解析 controls.sii -> {动作名: {keys, has_joy, raw}}"""
    result = {}
    if not path or not os.path.exists(path):
        return result
    try:
        text = Path(path).read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return result
    for m in MIX_RE.finditer(text):
        action, raw = m.group(1), m.group(2)
        keys = list(dict.fromkeys(KEY_RE.findall(raw)))  # 去重保序
        result[action] = {
            "keys": keys,
            "has_joy": bool(JOY_RE.search(raw)),
            "raw": raw.strip(),
        }
    return result


def resolve_key_name(name):
    """ETS2 键名 / 十六进制 VK -> (vk, extended, display)；无法识别返回 None"""
    if name is None:
        return None
    n = str(name).strip().lower()
    if n in ETS2_KEY_TO_VK:
        vk, ext = ETS2_KEY_TO_VK[n]
        return vk, ext, KEY_DISPLAY.get(n, n.upper())
    try:
        v = int(n, 0)
        if 1 <= v <= 254:
            return v, False, "VK%d" % v
    except ValueError:
        pass
    return None


def _default_override_path():
    # 打包运行时 __file__ 指向临时解压目录，配置必须落到持久化的 data 目录
    base = os.environ.get("ETS2_DATA_DIR")
    if base:
        return Path(base) / "keymap_user.json"
    return Path(__file__).resolve().parent / "keymap_user.json"


def load_user_override(path=None):
    p = Path(path) if path else _default_override_path()
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data.get("keymap", data)
    except Exception:
        pass
    return {}


def save_user_override(mapping, path=None):
    p = Path(path) if path else _default_override_path()
    payload = {"_note": "手动指定的按键;值为 ETS2 键名如 n/key1/lbracket,或十六进制 VK 如 0x4E", "keymap": mapping}
    p.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return str(p)


def build_keymap(controls_path=None, user_override=None, game=None):
    """构建 (keys, info)。

    keys: {app按钮: (vk, extended)} —— 与 key_server.KEYS 同格式
    info: {app按钮: {source, display, actions, warning}}
    """
    cfg = controls_path if controls_path is not None else find_controls_sii(game)
    parsed = parse_controls_sii(cfg)
    override = user_override if user_override is not None else load_user_override()

    keys, info = {}, {}
    for app_key in list(APP_ACTIONS.keys()) + list(APP_UI_KEYS.keys()):
        actions = APP_ACTIONS.get(app_key) or APP_UI_KEYS.get(app_key) or ()
        entry, source, warning = None, "default", None

        # 1) 用户手动覆盖（最高优先级）
        if app_key in override:
            entry = resolve_key_name(override[app_key])
            if entry:
                source = "user"

        # 2) 自动解析 controls.sii
        if entry is None:
            for action in actions:
                d = parsed.get(action)
                if d and d["keys"]:
                    entry = resolve_key_name(d["keys"][0])
                    if entry:
                        source = "game"
                        if d["has_joy"]:
                            warning = "该动作同时绑定了手柄/方向盘;键盘键仍可正常注入"
                        break
                elif d and d["has_joy"]:
                    # 纯手柄绑定：用 semantical/默认键盘键兜底并告警
                    sk = SEMANTICAL_DEFAULT_KEY.get(action) or DEFAULT_KEY_NAME.get(app_key)
                    if sk:
                        entry = resolve_key_name(sk)
                        if entry:
                            source, warning = "semantical-default", \
                                "该动作仅绑定手柄;请在游戏内保留键盘键,或手动指定"
                            break

        # 3) 默认值兜底
        if entry is None:
            ui = APP_UI_KEYS.get(app_key)
            default_name = (ui[0] if isinstance(ui, (tuple, list)) and ui else ui) \
                or DEFAULT_KEY_NAME.get(app_key)
            entry = resolve_key_name(default_name)
            if entry:
                source = "default"

        if entry is None:
            continue
        keys[app_key] = (entry[0], entry[1])
        info[app_key] = {
            "source": source,
            "display": entry[2],
            "vk": entry[0],
            "actions": list(actions),
            "warning": warning,
        }

    summary = {
        "controls_file": str(cfg) if cfg else None,
        "game": game or ("ats" if cfg and "American" in str(cfg) else "ets2"),
        "actions_parsed": len(parsed),
        "buttons": len(keys),
        "sources": {
            s: sum(1 for v in info.values() if v["source"] == s)
            for s in ("user", "game", "semantical-default", "default")
        },
        "warnings": [k for k, v in info.items() if v["warning"]],
    }
    return keys, {"buttons": info, "summary": summary}


# 便捷入口：返回给 /status 的精简描述
def describe(info):
    return {
        "summary": info.get("summary", {}),
        "buttons": {
            k: {"key": v["display"], "source": v["source"], "warning": v["warning"]}
            for k, v in info.get("buttons", {}).items()
        },
    }
