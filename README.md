# 欧卡中控 · ETS2 Cockpit

把 ETS2/ATS 的遥测、地图、后视与按键控制搬到安卓平板副屏的独立中控系统。

> **当前架构：完全脱离 SimHub + 单端口网关（v1.1.0 / APK v0.4.0，2026-12-05）**
> 遥测直读 SCS SDK 共享内存 `Local\SCSTelemetry`（REVID 12），按键走 Interception 驱动级注入，后视走 MJPEG，地图走 Leaflet + OSM 瓦片。**PC 端只有 8890 一个端口**，路径路由全部服务；前端零硬编码 IP，设置页手填 PC 地址即可部署到任何局域网。
> SimHub、MediaMTX、WebRTC、8889/8894/8896/8898/8899 端口均为历史产物，**全部移除**。详见 `docs/06-单机网关契约-v2.md`。

---

## 1. 系统组成

| 部件 | 当前实现 | 路径（均在 8890） |
|---|---|---|
| 遥测 | `telemetry_reader.py` 直读 MMF → `telemetry_server.get_state()`，18 业务字段 + 坐标 | `/telemetry` |
| 按键 | `key_server.py` + Interception，**键位自动适应用户游戏设置**（读 `controls.sii`），支持 `cam1-8`、`f2`、符号键 | `/key?k=`、`/keymap`、`/key/reload` |
| 后视 | `mjpeg_server.py` + ffmpeg 桌面采集 → multipart MJPEG | `/stream` |
| 地图 | `map.js` Leaflet + OSM，SDK 坐标转经纬度，`tile_proxy.py` 本地缓存瓦片 | `/tile/{z}/{x}/{y}.png` |
| 网关 | `gateway.py` 单进程路由全部服务 + 看门狗 + ffmpeg 自动重启 + IP 过滤 | `/status` |

**单端口**：只有 8890。旧端口 8894/8896/8898/8899/8891 全部关闭。

**仓库**：https://github.com/anturong/ets2-cockpit

**平台搭建与端到端验证**：见 [`docs/05-测试平台搭建与验证.md`](docs/05-测试平台搭建与验证.md)。

---

## 2. 快速开始

### PC 端（绿色版，推荐）

```bat
cd "D:\RAID_NAS备份\x\欧卡中控\release\ets2-cockpit"
start "" ets2-cockpit.exe
```

或双击 `启动_欧卡中控.bat`。检查状态：

```bat
curl http://127.0.0.1:8890/status
```

交付包：`release/欧卡中控-PC端-v1.0.0-绿色版.zip`（约 68 MB），解压即可运行。

### PC 端（源码版，调试用）

```bat
cd "D:\RAID_NAS备份\x\欧卡中控"
"一键启动_欧卡中控.bat"
python tools/start_all.py --status
python tools/start_all.py --stop
```

### 平板端

安装 `app/apk/欧卡中控-成品-v0.3.2.apk`（正式签名，覆盖安装勿换 keystore）。

- 真平板：访问 `http://<PC局域网IP>:8890/telemetry`，页面内置双源自动切换。
- 模拟器：`adb reverse tcp:8890 tcp:8890`（只需一个端口），CDP 验证见测试平台文档。

> ⚠️ 绿色版与源码版宿主**不能同时运行**，端口冲突会导致第二个实例退出码 1。

---

## 3. 当前状态

| 项 | 状态 |
|---|---|
| 去 SimHub 运行时依赖 | ✅ 完成，8890 直读 SDK，专家团三轮评审通过 |
| SDK 字段偏移核验 | ✅ 对照官方 `scs-telemetry-common.hpp`（REVID 12）逐项核验；修复 `cityDst@2748`、`citySrc@3004` |
| 真实地图 | ✅ Leaflet + OSM，坐标来自 SDK，本地瓦片代理，真机/模拟器均验证 |
| 后视 / 多机位 | ✅ MJPEG 1280×540，全景 / 左镜 / 右镜 / 自定义 / F2 / 重连 |
| 按键注入 | ✅ Interception 驱动级，`cam1-8` / `f2` / 符号键实测 `tapped` |
| 车库暂停误判 | ✅ 已修复：`paused=true` 时不再误判 stale |
| 单端口网关 + 打包 | ✅ `gateway.py` + 绿色包 v1.1.0，8890/status 全绿，旧端口全关 |
| 平板 APK | ✅ v0.5.1（去硬编码 + 键位自适应 + 网络电台），签名摘要不变 |
| 网络电台 | ✅ App 直连网络流；v0.5.1 移除 `crossOrigin` 以兼容无 CORS 头的国内流，详见 `docs/08` |
| 常见问题验证 | ✅ 抓屏分辨率自动探测、`object-fit:fill`、CDP 按 PID 转发、`suppress_origin=True` |

---

## 4. 目录说明

| 路径 | 内容 |
|---|---|
| `docs/00-接口契约.md` ～ `docs/04-真实地图坐标链路.md` | 架构、接口、按键映射与坐标链路设计 |
| `docs/05-测试平台搭建与验证.md` | **测试平台搭建、端到端验证清单、故障排查** |
| `docs/06-单机网关契约-v2.md` | 单端口接口契约（含键位自适应端点） |
| `docs/07-按键自适应方案.md` | **键位自适应：三层来源、手柄兼容、改键热重载** |
| `docs/08-网络电台与国内网络.md` | **电台实现、国内网络兼容性、换源/加源操作** |
| `src/` | 遥测 schema、键位映射、布局规格与 dash 构建器（历史产物，生成 SimHub djson 用，非运行时依赖） |
| `app/core/` | 平台无关核心：协议、状态机、动作定义 |
| `app/web/` | 成品页面：`dashboard.html`、`bridge.js`、`map.js`、`rearview.js`、`radio.js` |
| `app/apk/` | APK 归档（v0.2.0 ～ v0.5.1），当前为 v0.5.1 |
| `tools/` | `gateway.py` 单端口网关、`ets2_keymap.py` 键位自适应解析、`test_keymap_adaptive.py` 自适应回归测试、`sync_web_assets.py` 单一来源同步、`test_config.py`、`start_all.py`、各服务模块与 CDP 验证脚本 |
| `release/` | PC 宿主绿色包 v1.0.0 与 zip |
| `评测/`、`实测/` | 专家团评审材料与历史回注证据（归档，不参与运行） |
| `tests/` | 24 项 unittest + 20 项核心模块单测 |

---

## 5. 修改指南

- **改遥测字段**：`tools/telemetry_reader.py` 的偏移表 + `tools/telemetry_server.py` 的字段输出。
- **改按键**：无需改代码——PC 端自动从玩家 `controls.sii` 读取真实键位；玩家改键后点设置页「重新读取」或调 `/key/reload`。纯手柄绑定等特殊情况用 `tools/keymap_user.json` 手动指定，详见 `docs/07-按键自适应方案.md`。
- **改地图坐标转换**：`app/web/map.js` 与 `docs/04-真实地图坐标链路.md`。
- **改后视机位**：`app/web/rearview.js` + `tools/rearview_ctl.py`，抓屏裁切用 `tools/rearview_calibrator.html` 标定。
- **改网络电台**：`app/web/radio.js`；内置示例源与国内网络兼容性见 `docs/08-网络电台与国内网络.md`。
- **改 PC 打包**：`tools/build_host.bat` 或直接 PyInstaller onedir；运行资源放在 `data/`。

---

## 6. 历史说明

- `实测/` 保留 SimHub 时代的 F6 回注证据，仅作归档。
- `tools/mediamtx/`、WHEP/WebRTC 回退链已按契约 v2 删除；后视只走 8890 的 MJPEG。
- 早期 README 中提到的 8889 端口、SimHub Dash Studio 部署均为历史描述；以本文档、`docs/05-测试平台搭建与验证.md` 和 `release/` 为准。
- 去 SimHub 技术评审结论见 `评审/轮次3-去SimHub/评审收口报告.md`。
