"""欧卡中控 · layout_spec.json → SimHub .djson 构建器（src/dash_builder.py）

契约见 docs/00-接口契约.md 2.3 / 2.4。所有控件 $type、ButtonItem 回注字段、
TextItem 的 Bindings 结构均取自 SimHub 9.13.9 自带 MobileDash 模板的
真实结构（一手资料：C:\\Program Files (x86)\\SimHub\\DashTemplates\\MobileDash），
并结合实测通过的 实测/F6回注测试.djson。

只允许 Python 标准库；不手搓 SimHub 协议，遥测表达式统一由
schema_module.simhub_expression(field) 提供，绝不自行拼造属性路径。
"""

from __future__ import annotations

import json
import os
import uuid
from typing import Any

# 官方 MobileDash 模板中真实存在的控件 $type（契约 2.4 锁定）
TYPE_MAP: dict[str, str] = {
    "text": "SimHub.Plugins.OutputPlugins.GraphicalDash.Models.TextItem, SimHub.Plugins",
    "button": "SimHub.Plugins.OutputPlugins.GraphicalDash.Models.ButtonItem, SimHub.Plugins",
    "panel": "SimHub.Plugins.OutputPlugins.GraphicalDash.Models.RectangleItem, SimHub.Plugins",
    "gauge": "SimHub.Plugins.OutputPlugins.GraphicalDash.Models.LinearGaugeItem, SimHub.Plugins",
    "image": "SimHub.Plugins.OutputPlugins.GraphicalDash.Models.ImageItem, SimHub.Plugins",
}

# SimHub 绑定模式 2 = Formula（公式绑定），取自官方模板真实取值。
_BIND_MODE = 2
_DASH_NAME = "ETS2Hub"


def _argb(color: Any, default: str) -> str:
    """把 CSS 颜色转成 SimHub 需要的 #AARRGGBB 格式（默认不透明）。

    支持 #RGB / #RRGGBB / #AARRGGBB；非法值退回 default，避免生成无效颜色。
    """
    if not isinstance(color, str) or not color.startswith("#"):
        return default
    raw = color[1:].strip()
    try:
        if len(raw) == 3:
            r, g, b = (int(c * 2, 16) for c in raw)
            a = 255
        elif len(raw) == 6:
            r, g, b = (int(raw[i:i + 2], 16) for i in (0, 2, 4))
            a = 255
        elif len(raw) == 8:
            a, r, g, b = (int(raw[i:i + 2], 16) for i in (0, 2, 4, 6))
        else:
            return default
    except ValueError:
        return default
    return f"#{a:02X}{r:02X}{g:02X}{b:02X}".upper()


def _simhub_font(font: Any) -> str:
    """CSS 通用字体名映射到 SimHub 可用的 Windows 字体名。"""
    table = {
        "sans-serif": "Segoe UI",
        "serif": "Times New Roman",
        "monospace": "Consolas",
    }
    if not isinstance(font, str) or not font.strip():
        return "Segoe UI"
    return table.get(font.strip().lower(), font.strip())


def _horizontal_alignment(align: Any) -> int:
    """CSS 对齐 → SimHub HorizontalAlignment（0=左 1=中 2=右）。"""
    return {"center": 1, "right": 2}.get(str(align).strip().lower(), 0)


def _format_string(template: Any) -> str | None:
    """把布局里的 {v} 模板转成 SimHub 的 .NET 风格 FormatString。

    SimHub FormatString 中 '0' 是数字占位符，其它字符按字面输出，
    因此 "剩余 {v} km" → "剩余 0 km"；中文字符以 UTF-8 原样写入 JSON。
    """
    if not isinstance(template, str) or not template:
        return None
    return template.replace("{v}", "0")


def _fallback_text(control: dict, field: str, schema_module) -> str:
    """无遥测时的静态占位文案：用字段 fallback 填入 {v}，避免空白闪烁。"""
    fields = getattr(schema_module, "FIELDS", {})
    field_spec = fields.get(field, {})
    fallback = field_spec.get("fallback", "")
    # QA S4 修复：bool 的 fallback 直接用 str() 会在中文 UI 里出现 False/True，
    # 这里按字段类型映射成中文「关/开」，无类型信息时兼容旧行为。
    if isinstance(fallback, bool) and field_spec.get("type") == "bool":
        value = "开" if fallback else "关"
    else:
        value = "" if fallback is None else str(fallback)
    template = control.get("format") or control.get("text") or "{v}"
    if isinstance(template, str) and "{v}" in template:
        return template.replace("{v}", value)
    return str(template)


def _geometry(control: dict, view_id: str) -> dict:
    """统一的控件几何字段：spec 使用 x/y/w/h，SimHub 使用 Left/Top/Width/Height。"""
    try:
        return {
            "Left": float(control["x"]),
            "Top": float(control["y"]),
            "Width": float(control["w"]),
            "Height": float(control["h"]),
        }
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"视图 {view_id} 的控件 {control.get('id', '?')} 缺少合法 x/y/w/h：{exc}") from exc


def _bounds(control: dict, sid: int) -> dict:
    """控件通用属性：名称、Sid（占位，服务端会重编号）、可见性。"""
    return {
        "Name": str(control.get("id") or "Control"),
        "Sid": sid,
        "Visible": True,
    }


def _build_text(control: dict, view_id: str, spec: dict, schema_module) -> dict:
    style = control.get("style") if isinstance(control.get("style"), dict) else {}
    theme = spec.get("theme") if isinstance(spec.get("theme"), dict) else {}
    bind = control.get("bind")
    item: dict = {
        "$type": TYPE_MAP["text"],
        "IsTextItem": True,
        "Font": _simhub_font(style.get("font", theme.get("font"))),
        "FontSize": float(style.get("font_size", 28)),
        "TextColor": _argb(style.get("color"), "#FFFFFFFF"),
        "HorizontalAlignment": _horizontal_alignment(style.get("align")),
        "VerticalAlignment": 1,
        "TextMask": "0000000000",
        "Rotation": 0.0,
        "BackgroundColor": _argb(style.get("bg"), "#00FFFFFF"),
    }
    if bind:
        item["Text"] = _fallback_text(control, bind, schema_module)
        binding: dict = {
            "Formula": {"Expression": schema_module.simhub_expression(bind)},
            "Mode": _BIND_MODE,
            "TargetPropertyName": "Text",
        }
        fmt = _format_string(control.get("format"))
        if fmt:
            binding["FormatString"] = fmt
        item["Bindings"] = {"Text": binding}
    else:
        # 无 bind 的纯文本静态显示，不写 Bindings。
        item["Text"] = str(control.get("text", ""))
    return item


def _build_button(control: dict, view_id: str, spec: dict, schema_module,
                  keymap_module) -> dict:
    action = str(control.get("action") or "")
    mapping = getattr(keymap_module, "KEYMAP", {})
    if action and action not in mapping:
        raise ValueError(f"视图 {view_id} 的按钮 {control.get('id', '?')} 引用了未知动作：{action!r}")
    theme = spec.get("theme") if isinstance(spec.get("theme"), dict) else {}
    accent = _argb(theme.get("accent"), "#FFF5A623")
    item: dict = {
        "$type": TYPE_MAP["button"],
        "TriggerSimHubInputName": str(control.get("id") or "Button"),
        "Image": "",
        "PressedImage": "",
        "AutoSize": False,
        "BackgroundColor": accent,
        "Font": _simhub_font(theme.get("font")),
        "FontSize": 24.0,
        "TextColor": "#FFFFFFFF",
        "Text": str(control.get("text", mapping[action].get("label", "") if action else "")),
    }
    if action:
        # 只有映射到 KEYMAP 的动作按钮才回注系统按键；UI 导航按钮
        # （tab/缩放/电台预设等）不写 SimulateKey，避免误触发无关按键。
        modifiers = mapping[action].get("modifiers")
        item["SimulatedKey"] = 0  # 官方/实测模板保留的旧字段，真实键位在 SimulatedKeyV2
        item["SimulatedKeyV2"] = keymap_module.build_simulated_key(
            int(mapping[action]["vk"]), modifiers
        )
        item["SimulateKey"] = True
    return item


def _build_gauge(control: dict, view_id: str, spec: dict, schema_module) -> dict:
    theme = spec.get("theme") if isinstance(spec.get("theme"), dict) else {}
    accent = _argb(theme.get("accent"), "#FFF5A623")
    bind = control.get("bind")
    fields = getattr(schema_module, "FIELDS", {})
    fallback = fields.get(bind, {}).get("fallback", 0) if bind else 0
    try:
        value = float(fallback)
    except (TypeError, ValueError):
        value = 0.0
    item: dict = {
        "$type": TYPE_MAP["gauge"],
        "IsLinearGauge": True,
        "GaugeOrientation": 0,
        "GaugeAlignment": 0,
        "AutoSize": False,
        "GaugeColor": accent,
        "AlternateGaugeColor": "#FF008000",
        "UseAlternateStyle": False,
        "Minimum": 0.0,
        "Maximum": 100.0,
        "Value": value,
        "Steps": 0.0,
        "PAW": 36.0,
        "Rotation": 0.0,
        "BackgroundColor": "#35FFFFFF",
    }
    if bind:
        item["Bindings"] = {
            "Value": {
                "Formula": {"Expression": schema_module.simhub_expression(bind)},
                "Mode": _BIND_MODE,
                "TargetPropertyName": "Value",
            }
        }
    return item


def _build_panel(control: dict, spec: dict) -> dict:
    style = control.get("style") if isinstance(control.get("style"), dict) else {}
    theme = spec.get("theme") if isinstance(spec.get("theme"), dict) else {}
    return {
        "$type": TYPE_MAP["panel"],
        "IsRectangleItem": True,
        "BackgroundColor": _argb(style.get("bg"), _argb(theme.get("bg"), "#FF0B0F14")),
    }


def _build_image(control: dict) -> dict:
    # 图片资源本期只占位：layout_spec 的 image 字段是资源名，不复制二进制资源。
    return {
        "$type": TYPE_MAP["image"],
        "Image": str(control.get("image", "")),
        "AutoSize": False,
        "BackgroundColor": "#00FFFFFF",
    }


def _build_metadata(spec: dict, width: int, height: int, screen_count: int) -> dict:
    """字段结构照抄官方 MobileDash.djson.metadata，仅改作者与尺寸/页数。"""
    return {
        "Category": None,
        "Title": None,
        "Description": None,
        "Author": "ETS2Hub-Team",
        "ScreenCount": float(screen_count),
        "InGameScreensIndexs": list(range(screen_count)),
        "IdleScreensIndexs": [],
        "MainPreviewIndex": 0,
        "IsOverlay": False,
        "Width": float(width),
        "Height": float(height),
        "OverlaySizeWarning": True,
        "MetadataVersion": 2.0,
        "EnableOnDashboardMessaging": True,
        "PitScreensIndexs": [],
    }


def build_dash(spec_path: str, schema_module, keymap_module, out_dir: str) -> str:
    """读取 layout_spec.json，生成 SimHub .djson + .metadata，返回 djson 绝对路径。

    schema_module / keymap_module 以模块对象注入，便于 QA 用替身单测；本函数
    不依赖任何具体 layout_spec 内容，只按契约定义的结构编程。
    """
    with open(spec_path, "r", encoding="utf-8-sig") as fh:
        spec = json.load(fh)
    if not isinstance(spec, dict):
        raise ValueError("layout_spec.json 顶层必须是对象")

    base = spec.get("base") if isinstance(spec.get("base"), dict) else {}
    views = spec.get("views")
    if not isinstance(views, list):
        raise ValueError("layout_spec.json 缺少 views 数组")

    try:
        width, height = int(base.get("width", 1280)), int(base.get("height", 720))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"base.width/base.height 非法：{exc}") from exc

    fields = getattr(schema_module, "FIELDS", {})
    expression = getattr(schema_module, "simhub_expression", None)
    if not callable(expression):
        raise ValueError("schema_module 未提供 simhub_expression(field)")

    sid = 0  # 全局递增的控件 Sid；构建产物里只是占位，SimHub 服务端会重编号。
    screens = []
    for index, view in enumerate(views):
        if not isinstance(view, dict):
            raise ValueError(f"views[{index}] 必须是对象")
        view_id = str(view.get("id", f"view-{index + 1}"))
        controls = view.get("controls")
        if not isinstance(controls, list):
            raise ValueError(f"视图 {view_id} 缺少 controls 数组")

        items = []
        for control in controls:
            if not isinstance(control, dict):
                raise ValueError(f"视图 {view_id} 存在非法控件定义")
            ctype = str(control.get("type", ""))
            if ctype not in TYPE_MAP:
                raise ValueError(f"视图 {view_id} 的控件 {control.get('id', '?')} 类型非法：{ctype!r}")
            # QA S2 修复：按 base 尺寸校验坐标，越界直接构建失败，避免生成不可见控件。
            try:
                x, y = float(control["x"]), float(control["y"])
                w, h = float(control["w"]), float(control["h"])
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(f"视图 {view_id} 的控件 {control.get('id', '?')} x/y/w/h 非法：{exc}") from exc
            if x < 0 or y < 0 or x + w > width or y + h > height:
                raise ValueError(
                    f"视图 {view_id} 的控件 {control.get('id', '?')} 坐标越界："
                    f"({x},{y},{w},{h}) 超出 {width}x{height}"
                )
            bind = control.get("bind")
            if bind and bind not in fields:
                # 契约要求：属性路径无法确认时不得编造，直接报错让上游修正。
                raise ValueError(f"视图 {view_id} 的控件 {control.get('id', '?')} 引用未知字段：{bind!r}")

            sid += 1
            if ctype == "text":
                item = _build_text(control, view_id, spec, schema_module)
            elif ctype == "button":
                item = _build_button(control, view_id, spec, schema_module, keymap_module)
            elif ctype == "gauge":
                item = _build_gauge(control, view_id, spec, schema_module)
            elif ctype == "panel":
                item = _build_panel(control, spec)
            else:
                item = _build_image(control)

            item.update(_geometry(control, view_id))
            item.update(_bounds(control, sid))
            # QA S3 修复：image 占位的 text 若丢弃，导航地图/后视镜区域在
            # Dash Studio 里就是无名空白块。写进 Name 让占位说明可见。
            # 不改控件总数、不新增 SimHub 不认识的字段。
            if ctype == "image" and control.get("text"):
                item["Name"] = str(control["text"])
            items.append(item)

        screens.append({
            "Name": str(view.get("name") or view_id),
            "InGameScreen": True,
            "IdleScreen": False,
            "PitScreen": False,
            "ScreenId": str(uuid.uuid5(uuid.NAMESPACE_URL, f"ETS2Hub/{view_id}")),
            "IsForegroundLayer": False,
            "IsBackgroundLayer": False,
            "BackgroundColor": "#FF000000",
            "Background": "None",
            "Items": items,
        })

    # 结构照抄官方 MobileDash 的顶层字段；Sid 只是占位，SimHub 服务端会重编号。
    dash_name = os.path.basename(os.path.normpath(out_dir)) or _DASH_NAME
    dash: dict = {
        "DashboardDebugManager": {"Maximized": False},
        "Version": 2,
        "Id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"ETS2Hub/dash/{os.path.abspath(spec_path)}")),
        "BaseHeight": height,
        "BaseWidth": width,
        "BackgroundColor": "#FF000000",
        "Screens": screens,
        "SnapToGrid": False,
        "HideLabels": False,
        "ShowForeground": True,
        "ForegroundOpacity": 50.0,
        "ShowBackground": True,
        "BackgroundOpacity": 50.0,
        "ShowBoundingRectangles": False,
        "GridSize": 10,
        "Images": [],
        "Metadata": _build_metadata(spec, width, height, len(screens)),
        "ShowOnScreenControls": True,
        "IsOverlay": False,
        "EnableClickThroughOverlay": True,
        "EnableOnDashboardMessaging": True,
    }

    os.makedirs(out_dir, exist_ok=True)
    djson_path = os.path.abspath(os.path.join(out_dir, f"{dash_name}.djson"))
    metadata_path = os.path.abspath(os.path.join(out_dir, f"{dash_name}.djson.metadata"))
    # ensure_ascii=False：表达式与 format 模板里的中文必须原样写入。
    with open(djson_path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(dash, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    with open(metadata_path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(dash["Metadata"], fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    return djson_path
