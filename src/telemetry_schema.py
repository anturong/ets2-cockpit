"""欧卡中控遥测字段契约（构建期唯一字段来源）。

本模块只定义“逻辑字段名 → SimHub 属性路径”的映射，不负责通信、不负责 UI 渲染。
所有消费方（dash_builder / layout_spec / 测试）都必须引用这里的 FIELDS，禁止另起别名。

路径证据分级：
1. 官方 MobileDash.djson 直接出现：Gas / Brake / Clutch（对应本模块的 throttle_pct）。
2. 本机 ETS2Reader.dll 中出现的属性名：SpeedKmh、RPM、Gear、Fuel、FuelMax、
   Damage、Odometer、Throttle、NavigationDistanceLeft、NavigationTimeLeft、
   SpeedLimit、CityDestination、CitySource、TruckModel、Lights、ParkingBrake、
   RetarderLevel 等；这些路径“名字存在”，但单位/量纲仍需游戏内实测。
3. 未核实字段（verified=False，禁止当作必然存在）：
   - fuel_pct：DLL 中未发现 FuelPercent，需由集成层用 Fuel / FuelMax 换算；
   - trip_distance_km：DistanceKm / PlannedDistanceKm 语义未定，需实测；
   - current_city：CitySource 实为“任务起点城市”，不是“当前所在城市”；
   - lights_on：Lights 的返回类型（布尔 / 位掩码 / 枚举）未定，备选 LightsDashboardOn。

注意：导航距离/时间、油量百分比、损伤百分比的原始量纲（米/秒、0-1/0-100）
属于“路径已确认但单位待实测”，已在架构设计文档未决项列出，不在此处臆断换算。

仅依赖 Python 标准库，兼容 Python 3.10+，全部注释为中文。
"""

from __future__ import annotations

# 逻辑字段名 → 字段契约。
# value 必含：simhub_path / type / unit / fallback / views；
# 额外可选：verified（路径与语义是否已核实）、note（风险说明）。
FIELDS: dict[str, dict] = {
    "speed_kmh": {
        "simhub_path": "DataCorePlugin.GameData.NewData.SpeedKmh",
        "type": "number",
        "unit": "km/h",
        "fallback": 0,
        "views": ["v-nav", "v-truck"],
        "verified": True,
    },
    "rpm": {
        "simhub_path": "DataCorePlugin.GameData.NewData.RPM",
        "type": "number",
        "unit": "rpm",
        "fallback": 0,
        "views": ["v-truck"],
        "verified": True,
    },
    "gear": {
        "simhub_path": "DataCorePlugin.GameData.NewData.Gear",
        "type": "number",
        "unit": "",
        "fallback": 0,
        "views": ["v-nav", "v-truck"],
        "verified": True,
    },
    "fuel_pct": {
        "simhub_path": "DataCorePlugin.GameData.NewData.FuelPercent",
        # QA S1 修复：FuelPercent 在本机 DLL 中未发现，直接用它会永久显示 0。
        # 改用两个已确认存在的属性做换算；isnull 防止 FuelMax=0 时除零。
        "expression": "isnull(truncate([DataCorePlugin.GameData.NewData.Fuel] / [DataCorePlugin.GameData.NewData.FuelMax] * 100), 0)",
        "type": "number",
        "unit": "%",
        "fallback": 0,
        "views": ["v-truck", "v-set"],
        "verified": False,
        "note": "FuelPercent 未在本机发现；已用 Fuel/FuelMax*100 换算（QA S1）。量纲仍需游戏内实测。",
    },
    "fuel_l": {
        "simhub_path": "DataCorePlugin.GameData.NewData.Fuel",
        "type": "number",
        "unit": "L",
        "fallback": 0,
        "views": ["v-truck"],
        "verified": True,
        "note": "ETS2 SDK 语义为升；若 SimHub 返回 0-1 比例需实测后修正。",
    },
    "damage_pct": {
        "simhub_path": "DataCorePlugin.GameData.NewData.Damage",
        "type": "number",
        "unit": "%",
        "fallback": 0,
        "views": ["v-truck"],
        "verified": True,
        "note": "量纲（0-1 或 0-100）待游戏内实测。",
    },
    "odometer_km": {
        "simhub_path": "DataCorePlugin.GameData.NewData.Odometer",
        "type": "number",
        "unit": "km",
        "fallback": 0,
        "views": ["v-truck", "v-set"],
        "verified": True,
    },
    "trip_distance_km": {
        "simhub_path": "DataCorePlugin.GameData.NewData.DistanceKm",
        "type": "number",
        "unit": "km",
        "fallback": 0,
        "views": ["v-truck", "v-nav"],
        "verified": False,
        "note": "候选还有 PlannedDistanceKm；需实测是本次行程还是任务总里程。",
    },
    "nav_remaining_km": {
        "simhub_path": "DataCorePlugin.GameData.NewData.NavigationDistanceLeft",
        "type": "number",
        "unit": "km",
        "fallback": 0,
        "views": ["v-nav"],
        "verified": True,
        "note": "SDK 原始值疑为米；若 SimHub 未换算需集成层除以 1000。",
    },
    "nav_eta_min": {
        "simhub_path": "DataCorePlugin.GameData.NewData.NavigationTimeLeft",
        "type": "number",
        "unit": "min",
        "fallback": 0,
        "views": ["v-nav"],
        "verified": True,
        "note": "SDK 原始值疑为秒；若 SimHub 未换算需集成层除以 60。",
    },
    "speed_limit": {
        "simhub_path": "DataCorePlugin.GameData.NewData.SpeedLimit",
        "type": "number",
        "unit": "km/h",
        "fallback": 0,
        "views": ["v-nav"],
        "verified": True,
        "note": "候选 SpeedLimitKmh / SpeedLimitMph，单位需实测。",
    },
    "destination_city": {
        "simhub_path": "DataCorePlugin.GameData.NewData.CityDestination",
        "type": "string",
        "unit": "",
        "fallback": "—",
        "views": ["v-nav"],
        "verified": True,
    },
    "current_city": {
        "simhub_path": "DataCorePlugin.GameData.NewData.CitySource",
        "type": "string",
        "unit": "",
        "fallback": "—",
        "views": ["v-nav"],
        "verified": False,
        "note": "CitySource 实为任务起点城市；当前所在城市无可靠属性，需实测或路线推算。",
    },
    "truck_name": {
        "simhub_path": "DataCorePlugin.GameData.NewData.TruckModel",
        "type": "string",
        "unit": "",
        "fallback": "—",
        "views": ["v-truck", "v-set"],
        "verified": True,
        "note": "是否包含品牌前缀需游戏内实测。",
    },
    "lights_on": {
        "simhub_path": "DataCorePlugin.GameData.NewData.Lights",
        "type": "bool",
        "unit": "",
        "fallback": False,
        "views": ["v-keys", "v-truck"],
        "verified": False,
        "note": "Lights 返回类型未定；备选 LightsDashboardOn / ParkingLights / LightsBeamLow。",
    },
    "handbrake": {
        "simhub_path": "DataCorePlugin.GameData.NewData.ParkingBrake",
        "type": "bool",
        "unit": "",
        "fallback": False,
        "views": ["v-keys", "v-truck"],
        "verified": True,
        "note": "DLL 中同时存在 GD_Handbrake，需在 Dash Studio 属性树确认最终映射。",
    },
    "retarder_level": {
        "simhub_path": "DataCorePlugin.GameData.NewData.RetarderLevel",
        "type": "number",
        "unit": "档",
        "fallback": 0,
        "views": ["v-keys", "v-truck"],
        "verified": True,
        "note": "档位起点（0 或 1）与 RetarderStepCount 上限需实测。",
    },
    "throttle_pct": {
        "simhub_path": "DataCorePlugin.GameData.NewData.Gas",
        "type": "number",
        "unit": "%",
        "fallback": 0,
        "views": ["v-truck", "v-set"],
        "verified": True,
        "note": "官方 MobileDash.djson 直接证实该路径存在；量纲仍需实测。",
    },
}


def simhub_expression(field: str) -> str:
    """把逻辑字段转换为 SimHub Dash Studio 可用的绑定表达式。

    规则（严格按接口契约 2.1，字段可用 expression 覆盖）：
    - 字段定义了 expression → 原样返回（用于跨属性换算，如 fuel_pct）；
    - number → truncate([<simhub_path>])；
    - string / bool → [<path>]；
    - 未知字段 → 抛 KeyError。

    参数：
        field: FIELDS 中的逻辑字段名（snake_case）。

    返回：
        SimHub Formula.Expression 字符串。
    """
    try:
        spec = FIELDS[field]
    except KeyError as exc:
        raise KeyError(f"未知遥测字段：{field}") from exc

    # 字段级表达式覆盖优先：允许用多个已确认属性组合出换算公式（S1）。
    override = spec.get("expression")
    if isinstance(override, str) and override.strip():
        return override

    path = spec["simhub_path"]
    if spec["type"] == "number":
        return f"truncate([{path}])"
    return f"[{path}]"
