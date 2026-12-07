# 10 - App 自绘导航方案（PC 端零改动）

> 状态：MVP 已实现，待真机验证
> 日期：2026-12-07
> 取代 `09-副屏独立导航方案.md` 的 B 路线

## 1. 为什么放弃 B 方案

用户对 B 方案（虚拟显示器 + multimon）的核心不满：

- **折腾太多**：装驱动、改 `config.cfg`、调 `multimon_config.sii`
- **没法给别人用**：每台机器都要重来一遍，违背“可部署到他人机器”的初始目标

即使 B 方案技术上已验证打通（详见 `docs/09`），它本质上仍是**把 PC 屏幕搬过来**，不是独立导航。因此改为 App 自绘。

## 2. 自绘方案的前提

**拿得到**：
- `coordinateX/Y/Z`、`rotationY`（车辆位置和朝向）
- `routeDistance` / `routeTime`（剩余里程和 ETA）
- `speedLimit`
- `cityDstId`（目的地城市 ID，slug，如 `reims`）

**拿不到**：
- 路线几何（SDK 无地图接口）
- 精确的真实经纬度（ETS2 用 Lambert Conic 投影 + 局部拉伸，官方参数直算偏差约 250km）

用户接受「大致一致」，所以：**用真实道路网算路线 + 线性坐标近似**，不追求与游戏内蓝线完全重合。

## 3. 两份数据评估结论

### 3.1 坐标拟合（GLM）

- 仿射变换全域误差 **10km+**，不足以精确到街道
- **二次多项式 + 欧陆 15~25 个控制点**可压到 <5km
- TPS 密点才准、外推极差；分片线性需 30~50 点
- **英国 / 北欧 / 爱尔兰必须分区独立拟合**，各 5~8 点，边界留重叠控点
- 官方参数可作基础模型拟合残差，能减半控制点数
- 风险：DLC 衔接区非线性、游戏城市位置与真实地理固有偏移、区域边界跳变

### 3.2 数据链路（DeepSeek）

- **`cityDst@2748` 是显示名，`cityDstId@2684` 才是稳定 ID**；当前代码未读 ID，按名字匹配会被本地化打断
- 现成开源表 `Koenvh1/ETS2-City-Coordinate-Retriever/cities.json` 含游戏 x/y/z，可作控制点来源
- **OSRM demo 限制 ≤1 req/s、无 SLA，国内实测 TLS 握手失败**；公共路由不可依赖
- 底图走 `http://<host>:8890/tile/...`，上游 OSM 国内有超时风险，应预缓存欧洲 z6-z12
- 三大失败点：显示名本地化、1:19/DLC 偏移、外网瓦片与路由失败
- MVP 顺序：ID 映射 → 目的地 marker → 直线/折线 → 复用遥测距离/ETA；真实道路路由后置

附带发现：`OFF_CARGO_NAME=3132` 实为 `compSrc`，货物显示名在 `2620`（待核实，不影响导航）。

## 4. 已实现的架构

```
SCS SDK MMF
  └─ telemetry_reader.py  读 cityDstId@2684 / citySrcId@2940 / 坐标 / 遥测
      └─ telemetry_server.py  /telemetry 输出 destination_city_id + 原始字段
          └─ bridge.js  统一轮询到 window.__ets2T
              ├─ map.js       Leaflet 底图 + 车辆位置/朝向
              └─ navplan.js   目的地 marker + OSRM 路线 + ETA 卡片
                  └─ geo.js   坐标转换单一入口（可热替换模型）
                  └─ cities.json  城市名 + ID 双键 → 经纬度（163 条）
```

**关键设计**：坐标转换集中在 `geo.js`，`map.js` 和 `navplan.js` 都通过 `window.__ets2Geo.toLatLng()` 取坐标。将来注入二次拟合模型只需调 `__ets2Geo.setModel(fn)`，不用改这两个文件。

## 5. 当前行为

| 能力 | 来源 | 状态 |
|---|---|---|
| 车辆位置 / 朝向 | 遥测坐标 + 1:19 线性模型 | ✅ 已通（沿用既有链路） |
| 目的地标记 | `cityDstId` → `cities.json` → 经纬度 | ✅ 已实现 |
| 路线 | OSRM（两个 router 依次尝试） | ⚠️ 国内可能不通 |
| 路线兜底 | 直线虚线（橙色） | ✅ 路由失败自动退化 |
| 剩余距离 / ETA | `nav_remaining_km` / `nav_eta_min` | ✅ 直接显示遥测值 |
| 限速 | `speed_limit` | ✅ |
| 转弯提示 | 无数据源 | ❌ 隐藏，不伪造 |

**与 F3 完全无关**：不抓屏、不注入按键、不读游戏 HUD 像素。

## 6. 已知限制

1. **坐标误差**：当前线性模型在 Strasbourg 实测约 26km；城市级地图可用，街道级不可用
2. **路线不是游戏路线**：OSRM 用真实道路网，与 ETS2 简化路网不完全重合
3. **城市表覆盖**：内置 81 个主要城市（含 ID 别名共 163 键），DLC 小城市可能查不到
4. **外网依赖**：OSRM 与 OSM 瓦片在国内可能超时；瓦片可走 PC 网关缓存代理，路由目前只有直线兜底

## 7. 下一步

- [ ] 真机 CDP 验证：确认 `navplan.js` 加载、目的地 ID 正确、路线/兜底绘制
- [ ] 下载 ETS2 城市坐标开源表，与内置城市真实经纬度配对，跑 `tools/calibrate_geo.py fit` 生成二次模型
- [ ] 注入 `__ets2Geo.setModel` 并测量实际误差
- [ ] 英国 / 北欧分区模型
- [ ] OSRM 国内可用性实测；不通则考虑网关加 `/route` 代理（PC 已有服务，用户无需额外操作）
- [ ] 预缓存欧洲 z6-z12 瓦片

## 8. 真机验证（2026-12-07，平板 v0.6.0）

用 CDP 注入一份假的实时遥测（车在德国中部、目的地 Berlin、剩余 487km / 5h12m），不依赖游戏运行：

| 检查项 | 结果 |
|---|---|
| `geo.js` / `cities.js` / `navplan.js` 加载 | ✅ |
| `__ets2Geo.toLatLng` 坐标换算 | ✅ `[50.2174, 9.1216]` |
| 目的地旗帜标记 | ✅ |
| Leaflet Canvas 图层 | ✅ `2020x1330` |
| 城市表 | ✅ 163 键 |
| ETA / 限速卡片 | ✅ 487 / 5:12 / 25 |
| OSRM 路由 | ✅ **返回 200，画出真实道路折线**（不是直线兜底） |

截图确认：欧洲底图正常，青绿色路线从车辆位置（左下）延伸到柏林（右上旗帜），车辆位置与朝向标记正常，右侧行程卡显示遥测值。

### 验证过程中修掉的两个坑

1. **`fetch("cities.json")` 在 `file:///android_asset/web/` 下被 WebView 拦截**
   → 改为 `cities.js` 用 `<script>` 标签注入 `window.__ETS2_CITIES`
   → 同时修正 `loadCities()`：空对象也要重试，否则第一次失败后永久不加载
2. **`bridge.js` 每 500ms 覆盖 `__ets2T`**，CDP 注入的假数据会被冲掉
   → 验证脚本用 `Object.defineProperty(writable:false)` 注入只读假遥测

### 关于连接对话框

平板上出现过「连接 PC 宿主，连接 3 次失败」的弹窗，但实际 `ping 192.168.3.200` 通、WebView `fetch http://192.168.3.200:8890/ping` 返回 **200**。属于 App 启动早于网关的时序误报，不是真断连。

## 9. 二次拟合实测（2026-12-07，网络恢复后）

从 `Koenvh1/ETS2-City-Coordinate-Retriever`（master 分支）拿到 307 个城市的游戏坐标，
与内置真实经纬度匹配出 **36 个控制点**（欧陆 30、英国 6），跑 `tools/calibrate_geo.py fit`：

| 指标 | 结果 |
|---|---|
| 欧陆二次模型留一误差 | 平均 **20.7 km**，最大 **68.2 km** |
| 当前线性模型（Strasbourg 实测） | 约 26 km |
| GLM 预估 | <5 km（15~25 控点） |

**结论**：二次模型比线性略好，但未达到预估精度。推测是 GLM 提到的风险②——
ETS2 城市位置与真实地理有固有偏移，这类系统误差无法通过拟合消除。
因此**暂不接入运行时链路**，`app/web/geo_model.js` 与 `tools/geo_controls.json` 作为可选资产保留。

> 附注：拟合工具最初把度→km 写成 111320，修正为 111.32 后误差数字从 20658km 归位到 20.7km。

## 10. 新增文件

| 文件 | 作用 |
|---|---|
| `app/web/geo.js` | 坐标转换单一入口，支持热替换模型 |
| `app/web/navplan.js` | 自绘导航主逻辑：目的地、路线、ETA、兜底 |
| `app/web/cities.json` | 城市名 + ID → 经纬度（163 键，数据源） |
| `app/web/cities.js` | 由 cities.json 生成，WebView 用 script 标签加载 |
| `tools/calibrate_geo.py` | 控制点采集与二次最小二乘拟合（纯标准库） |
| `tools/geo_controls.json` | 36 个控制点（开源表 + 真实经纬度匹配生成） |
| `tools/cdp_nav_verify.py` | 注入假遥测验证自绘链路（只读注入，防 bridge 覆盖） |
| `app/web/geo_model.js` | 二次拟合模型（可选资产，未接入运行时） |
