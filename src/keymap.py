"""欧卡中控 · 动作键位映射表（src/keymap.py）

契约见 docs/00-接口契约.md 2.2。KEYMAP 的 key 是动作逻辑名，供 layout_spec.json
的 button.action 引用；vk 是 Windows 虚拟键码（VK_xxx），与 SimHub
SimulatedKeyV2.KeyCode 使用同一个数值。

重要前提（不可忽略）：
1. 这里给出的键码是 ETS2/ATS 常见默认键位或保守占位键位。玩家大量
   自定义键位、使用方向盘/手柄外设、或不同游戏版本（ETS2/ATS）都可能导致
   实际键位不同。所有动作都必须在游戏内确认，建议玩家按自己的键位表调整。
2. SimHub 回注的是 Windows 系统级按键，游戏窗口必须处于焦点状态；若按键
   被系统热键或其他软件占用（例如左 Alt），需要改键或关闭冲突热键。
3. 转向灯为互斥语义：代码层标记为 toggle，但同一时刻只能有一个方向生效；
   回注时由游戏逻辑负责互斥，若发现同时点亮需在游戏内/上层 UI 处理。
"""

from __future__ import annotations

# 常用 Windows 虚拟键码（十进制），集中定义便于审阅与改键。
VK_L = 0x4C            # 76  字母 L
VK_K = 0x4B            # 75  字母 K
VK_W = 0x57            # 87  字母 W
VK_S = 0x53            # 83  字母 S
VK_H = 0x48            # 72  字母 H
VK_F = 0x46            # 70  字母 F
VK_Z = 0x5A            # 90  字母 Z
VK_X = 0x58            # 88  字母 X
VK_MENU = 0x12         # 18  左 Alt（SimHub 不区分左右 Alt）
VK_SPACE = 0x20        # 32  空格
VK_1 = 0x31            # 49  数字 1
VK_2 = 0x32            # 50  数字 2
VK_F2 = 0x71           # 113 F2
VK_F3 = 0x72           # 114 F3


# 14 个动作的键位表。action_type 语义：
#   momentary = 按下即触发一次（喇叭/气喇叭等按住动作）
#   toggle    = 按一次切换状态（大灯/双闪/点火/车门锁/手刹等）
#   step      = 逐级调节（雨刷、缓速器）
KEYMAP: dict[str, dict] = {
    "headlight": {
        "vk": VK_L,
        "label": "大灯",
        "action_type": "toggle",
        "note": "ETS2 常见默认键为 L；需在游戏内确认/建议玩家按自己键位表调整。",
    },
    "high_beam": {
        "vk": VK_K,
        "label": "远光",
        "action_type": "toggle",
        "note": "ETS2 常见默认键为 K（部分版本为 Ctrl+F）；部分设置下按住才亮，需在游戏内确认/建议玩家按自己键位表调整。",
    },
    "hazard": {
        "vk": VK_F,
        "label": "双闪警示灯",
        "action_type": "toggle",
        "note": "ETS2 常见默认键为 F；需在游戏内确认/建议玩家按自己键位表调整。",
    },
    "left_signal": {
        "vk": VK_Z,
        "label": "左转向灯",
        "action_type": "toggle",
        "note": "互斥约束：与 right_signal 不能同时生效。ETS2 默认常见 Q/左方向键，此处 Z 为占位键；需在游戏内确认/建议玩家按自己键位表调整。",
    },
    "right_signal": {
        "vk": VK_X,
        "label": "右转向灯",
        "action_type": "toggle",
        "note": "互斥约束：与 left_signal 不能同时生效。ETS2 默认常见 E/右方向键，此处 X 为占位键；需在游戏内确认/建议玩家按自己键位表调整。",
    },
    "wiper_up": {
        "vk": VK_W,
        "label": "雨刷升档/点刷",
        "action_type": "step",
        "note": "ETS2 雨刷常见默认键为 K（逐级）；此处 W 为占位键，需在游戏内确认/建议玩家按自己键位表调整。",
    },
    "wiper_down": {
        "vk": VK_S,
        "label": "雨刷降档/关闭",
        "action_type": "step",
        "note": "ETS2 雨刷关闭常见为另一键或长按；此处 S 为占位键，需在游戏内确认/建议玩家按自己键位表调整。",
    },
    "horn": {
        "vk": VK_H,
        "label": "喇叭",
        "action_type": "momentary",
        "note": "ETS2 常见默认键为 H；需在游戏内确认/建议玩家按自己键位表调整。短促点按由上层按钮长按策略控制。",
    },
    "air_horn": {
        "vk": VK_MENU,
        "label": "气喇叭",
        "action_type": "momentary",
        "note": "ETS2 常见默认键为左 Alt（VK_MENU=18）；Alt 可能触发系统/浏览器热键，游戏失焦时无效，需在游戏内确认/建议玩家按自己键位表调整。",
    },
    "retarder_up": {
        "vk": VK_1,
        "label": "缓速器升档",
        "action_type": "step",
        "note": "ETS2 默认多为 ,/. 或手柄拨片，数字 1 为占位键；需在游戏内确认/建议玩家按自己键位表调整。",
    },
    "retarder_down": {
        "vk": VK_2,
        "label": "缓速器降档",
        "action_type": "step",
        "note": "ETS2 默认多为 ,/. 或手柄拨片，数字 2 为占位键；需在游戏内确认/建议玩家按自己键位表调整。",
    },
    "handbrake": {
        "vk": VK_SPACE,
        "label": "手刹",
        "action_type": "toggle",
        "note": "ETS2 常见默认键为空格；部分玩家设置为按住式，需在游戏内确认/建议玩家按自己键位表调整。",
    },
    "ignition": {
        "vk": VK_F2,
        "label": "点火/熄火",
        "action_type": "toggle",
        "note": "ETS2 常见为 E 或自定义键；F2 仅为占位键，且可能与软件热键冲突，需在游戏内确认/建议玩家按自己键位表调整。",
    },
    "door_lock": {
        "vk": VK_F3,
        "label": "车门锁",
        "action_type": "toggle",
        "note": "ETS2 无统一默认键，F3 仅为占位键；需在游戏内确认/建议玩家按自己键位表调整。",
    },
}


def build_simulated_key(vk: int, modifiers: dict | None = None) -> dict:
    """按契约构造 SimHub ButtonItem 的 SimulatedKeyV2 结构。

    modifiers 可选键：win/ctrl/alt/shift（大小写不敏感），值需为真值才开启。
    未提供的修饰键一律 False。vk 必须是 1..254 的整数（QA 校验范围）。
    """
    if not isinstance(vk, int) or isinstance(vk, bool) or not 1 <= vk <= 254:
        raise ValueError(f"虚拟键码必须是 1..254 的整数，收到：{vk!r}")

    flags = {"win": False, "ctrl": False, "alt": False, "shift": False}
    if modifiers:
        for name, value in modifiers.items():
            key = str(name).lower()
            if key in flags:
                flags[key] = bool(value)

    return {
        "KeyCode": vk,
        "Win": flags["win"],
        "Ctrl": flags["ctrl"],
        "Alt": flags["alt"],
        "Shift": flags["shift"],
    }
