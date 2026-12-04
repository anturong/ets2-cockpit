# 欧卡中控 · ETS2Hub

把桌面 HTML 原型（6 视图）移植为对接 SimHub 的安卓平板 ETS2/ATS 中控系统。

**核心结论**：SimHub dashboard 按钮 `SimulatedKey` 回注链路已端到端实测通过（2026-12-04 09:23，捕获 F6）。团队按接口契约并行开发，产物已部署到本机 SimHub 9.13.9 并验证被服务端识别加载。

---

## 1. 目录说明

| 路径 | 内容 |
|---|---|
| `docs/00-接口契约.md` | 并行开发契约：文件归属、字段命名、控件类型、构建接口 |
| `docs/01-架构设计.md` | 分层图、数据流、闭环设计、降级策略、安全边界、15 项未决 |
| `docs/02-按键映射说明.md` | 14 个动作的键位表、改键方法、游戏内验证流程 |
| `docs/审核报告.md` | QA 逐文件审核结论、阻断项/建议项、测试结果 |
| `docs/03-后视-A方案.md` | 后视视频流方案 A：虚拟副屏 + 低延迟串流，含本机参数与实测吞吐 |
| `src/telemetry_schema.py` | 18 个遥测字段契约 + `simhub_expression()` |
| `src/keymap.py` | 14 个动作键位映射 + `build_simulated_key()` |
| `src/web/layout_spec.json` | 6 视图、118 控件的声明式布局 |
| `src/dash_builder.py` | 把上述三者编译为 SimHub `.djson` |
| `build/build_dash.py` | 构建 CLI |
| `tests/` | 24 项 unittest |
| `tools/rearview_calibrator.html` | 后视裁切标定页：载入截图或串流，拖框导出 crop JSON |
| `tools/rearview_stream.ps1` | 后视 A′ 一键推流：拉起 MediaMTX + ffmpeg，断流自动重连 |
| `app/core/` | 平台无关核心：`protocol.js`（SimHub 协议）、`state.js`（三态机）、`actions.json`（14 动作） |
| `tests/test_core.mjs` | 核心模块 20 项单测（`node --test`） |
| `app/web/probe.html` | 链路探针：平板浏览器验证 WS/CU/注入，不渲染中控 UI |
| `app/apk/` | APK 归档：成品 v0.2.0 / v0.2.1 / v0.2.3 / v0.2.4 / **v0.2.5（当前，含真实地图定位）**、探针 v0.1.0/v0.1.1 |
| `app/keystore/签名说明.md` | APK 签名固化说明：**以后编译不得换签** |
| `app/src/main/assets/web/dashboard.html` | 成品界面：原参考页 1297 行原样内置（视觉/交互未改） |
| `D:/ETS2HubBuild/app/src/main/assets/web/bridge.js` | 桥接层：CU 帧遥测写入 + 按键回注，叠加在原页面之上 |
| `tools/serve_app.ps1` | 把 `app/` 起成本机静态服务，供平板浏览器访问 |
| `output/ETS2Hub/` | 最终构建产物 |
| `评审/`、`实测/` | 专家团评审材料、关键事实核实、回注实测记录与脚本 |

## 2. 快速开始

```bash
cd "D:/RAID_NAS备份/x/欧卡中控"

# 重新构建 dash
python build/build_dash.py

# 运行测试
python -m unittest discover -s tests -v
```

构建产物在 `output/ETS2Hub/ETS2Hub.djson` + `.metadata`。

**部署到 SimHub**：把 `output/ETS2Hub/` 整个目录复制到 `C:\Program Files (x86)\SimHub\DashTemplates\ETS2Hub\`，重启 SimHub 或在 Dash Studio 里刷新 dash 列表。

**平板访问**：安卓平板浏览器打开 `http://<PC局域网IP>:8889/Dash#ETS2Hub`。

**平板 APK**：当前成品为 `app/apk/欧卡中控-成品-v0.2.5.apk`（包名 `com.ets2hub.bridge`，versionCode 8，**正式签名**，签名摘要 `835b67ce…de3fe98` 未变），新增真实地图定位（map.js），**已覆盖装到平板并真机验证通过**。编译源码在 `D:/ETS2HubBuild`，重编译务必沿用 `app/keystore/签名说明.md` 的 keystore，换签会导致平板无法覆盖安装。

**后视推流（PC 端，需先启动）**：运行 `tools/rearview_stream.ps1`，它会拉起 MediaMTX（RTSP 8554 / WebRTC 8891）和 ffmpeg 桌面采集；平板后视页会自动通过 WHEP 拉流。播放地址可在 WebView 里用 `localStorage["rearviewWhep"]` 覆盖。

## 3. 当前状态

| 项 | 状态 |
|---|---|
| 6 视图 / 118 控件 | ✅ 已构建（导航 18 / 按键 22 / 后视 16 / 电台 23 / 卡车 19 / 设置 20） |
| 14 个按键回注 | ✅ 已构建，服务端确认键码有效（VK 18/32/49/50/70/72/75/76/83/87/88/90/113/114） |
| 20 个遥测绑定 | ✅ 使用官方 `DataCorePlugin.GameData.NewData.*` 表达式 |
| SimHub 识别与加载 | ✅ `Dashtemplates/List` 与 `Definition/` 接口均验证通过（6 Screen / 118 控件 / 1280×720） |
| 单测 | ✅ 24 项（23 通过 / 1 项建议性跳过） |
| 64 个纯 UI 按钮 | ✅ 不注入按键（服务端空 KeyCode，不会误触发） |
| 游戏内按键生效 | ⏳ ETS2 已安装（`D:/SteamLibrary`，12-04 09:14），待进游戏验证键位与属性 |
| 平板成品 APK v0.2.4 | ✅ 原参考页界面/交互原样内置 + SimHub 桥接 + **后视实时视频**；已装到平板，WS ESTABLISHED、CU 帧到、WHEP 出画面（1280×720@30，readyState=4） |
| 实时地图导航 | ✅ v0.2.5 已接入 map.js（轮询 PC 端 8890 读 `Local\SCSTelemetry` 坐标），真机验证通过：车辆实时标记已在导航页显示，坐标来自 SCS SDK 共享内存，完全脱离 SimHub 属性层 |
| 平板 APK v0.1.1 | ✅ 正式签名版已编译安装；真机验证：握手 ready / CU 帧到 / uid 3·4·5·13·14·15 可见 |
| 后视真实视频流 | ✅ v0.2.4 已接入成品：MediaMTX WHEP → WebRTC → 后视主镜播放；实测 H264 1280×720@30，断流恢复 SVG 示意并显示"后视离线"，WebRTC 不可用自动回退内置播放页 iframe |

## 4. 已知限制

1. **视图切换**：dash 的 6 个 Screen 之间靠 SimHub 运行时翻页（`actionTriggered|7` 下一页 / `|6` 上一页，由滑动手势或方向键触发）。djson 里的 64 个"导航按钮"是视觉占位，点击不会切页——需后续加 SimHub JS 扩展把按钮点击映射到 `actionTriggered`，或改用平板浏览器的滑动手势。
2. **属性未验证**：`fuel_pct`、`trip_distance_km`、`current_city`、`lights_on` 4 个字段的 SimHub 属性路径未在本机确认，已标 `verified: False` 并提供 fallback。详见 `docs/01-架构设计.md` 第 7 节 15 项未决。
3. **键位需按玩家自定义调整**：ETS2 默认键位因版本/玩家配置差异大，14 个动作的 VK 是参考值，需按自己的游戏键位表改 `src/keymap.py` 后重新构建。
4. **热源**：遥测显示依赖 ETS2 运行时 SimHub 插件，游戏未启动所有数值显示 fallback。

## 5. 修改指南

- **改遥测字段**：编辑 `src/telemetry_schema.py` 的 `FIELDS[field]["simhub_path"]`，重新构建。
- **改按键**：编辑 `src/keymap.py` 的 `KEYMAP[action]["vk"]`，重新构建，进游戏验证。
- **改布局**：编辑 `src/web/layout_spec.json`（坐标基于 1280×720），重新构建。
- **改视觉**：同上，改 `theme` 或控件的 `style`。

## 6. 分工记录

| 角色 | 产出 |
|---|---|
| team-lead | 接口契约、整合、构建验证、部署验证、README |
| 架构师 | 架构设计文档、遥测 schema（18 字段） |
| 前端工程师 | 布局规格（6 视图 / 118 控件） |
| SimHub 集成工程师 | 按键映射（14 动作）、djson 构建器、构建 CLI、按键说明 |
| QA 审核工程师 | 24 项单测、逐文件审核报告 |
