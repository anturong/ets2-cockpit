import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { HANDSHAKE, parseFrame, encodeComponent, createLink, backoffDelay, decodeText } from "../app/core/protocol.js";
import { createController, COOLDOWN_MS, CONFIRM_TIMEOUT_MS, MOMENTARY_WATCHDOG_MS } from "../app/core/state.js";

const here = path.dirname(fileURLToPath(import.meta.url));
const actions = JSON.parse(fs.readFileSync(path.join(here, "../app/core/actions.json"), "utf8")).actions;

function fakeClock() {
  let t = 0;
  return { now: () => t, set: (v) => { t = v; }, add: (d) => { t += d; } };
}

function harness() {
  const clock = fakeClock();
  const events = [];
  const ctrl = createController({
    actions,
    now: clock.now,
    onInject: (name, event) => events.push([clock.now(), name, event]),
  });
  return { clock, events, ctrl };
}

test("动作清单为 14 条且字段完整", () => {
  assert.equal(actions.length, 14);
  for (const a of actions) {
    assert.ok(a.name && a.label);
    assert.ok(["momentary", "toggle", "step"].includes(a.kind), a.name + " kind");
  }
});

test("握手序列固定五步", () => {
  assert.deepEqual(HANDSHAKE, [
    "echo|",
    "renderArea|1280,720,0",
    "mainTemplateLoading|",
    "registerComponents|/DashTemplates/ETS2Hub/ETS2Hub.djson",
    "mainTemplateLoaded|",
  ]);
});

test("parseFrame 兼容实测信封格式", () => {
  const cu = parseFrame('1|{"a":"CU","d":{"RL":0,"C":{"3":{"SpeedKmh":88}}}}');
  assert.equal(cu.id, 1);
  assert.equal(cu.type, "CU");
  assert.deepEqual(cu.data.C, { "3": { SpeedKmh: 88 } });
});

test("parseFrame 解析回声应答", () => {
  const echo = parseFrame("-1|echo");
  assert.equal(echo.id, -1);
  assert.equal(echo.type, "echo");
  assert.equal(echo.data, null);
});

test("parseFrame 兼容无 a 字段的旧式正文", () => {
  const legacy = parseFrame('CU|{"1":{}}');
  assert.equal(legacy.type, "CU");
  assert.deepEqual(legacy.data, { "1": {} });
});

test("decodeText 处理二进制帧", () => {
  const bytes = new TextEncoder().encode("-1|echo");
  assert.equal(decodeText(bytes), "-1|echo");
  assert.equal(decodeText(bytes.buffer), "-1|echo");
});

test("encodeComponent 生成 componentDatas 前缀", () => {
  assert.equal(encodeComponent(1, "pressed"), 'componentDatas|{"1":"pressed"}');
});

test("退避封顶 10s", () => {
  assert.equal(backoffDelay(0), 1000);
  assert.equal(backoffDelay(9), 10000);
});

test("link 打开后按序发送并进入 ready", () => {
  const sent = [];
  let status = "";
  const link = createLink({
    transport: { send: (s) => sent.push(s) },
    onStatus: (s) => { status = s; },
  });
  link.open();
  assert.deepEqual(sent, HANDSHAKE);
  assert.equal(status, "handshaking");
  link.feed("mainTemplateLoaded|");
  assert.equal(status, "ready");
});

test("link 解析 CU 信封并回调组件字典", () => {
  let got = null;
  let frame = null;
  const link = createLink({
    transport: { send() {} },
    onTelemetry: (c, d) => { got = c; frame = d; },
  });
  link.feed('1|{"a":"CU","d":{"RL":0,"C":{"3":{"SpeedKmh":88}}}}');
  assert.deepEqual(got, { "3": { SpeedKmh: 88 } });
  assert.equal(frame.RL, 0);
  assert.equal(link.status, "ready");
});

test("toggle：按下立即发 pressed，60ms 后发 released", () => {
  const h = harness();
  const r = h.ctrl.press("headlight");
  assert.equal(r.ok, true);
  assert.deepEqual(h.events, [[0, "headlight", "pressed"]]);
  h.clock.add(60);
  h.ctrl.tick();
  assert.deepEqual(h.events[1], [60, "headlight", "released"]);
});

test("toggle：回读一致后转 confirmed", () => {
  const h = harness();
  h.ctrl.press("headlight");
  h.ctrl.applyTelemetry({ lights_on: true });
  assert.equal(h.ctrl.snapshot().headlight.status, "confirmed");
});

test("toggle：800ms 无回读判 failed，且不本地翻转", () => {
  const h = harness();
  h.ctrl.press("headlight");
  h.clock.add(CONFIRM_TIMEOUT_MS + 1);
  h.ctrl.tick();
  const s = h.ctrl.snapshot().headlight;
  assert.equal(s.status, "failed");
  assert.equal(s.value, false);
});

test("同按钮 300ms 冷却内不重复注入", () => {
  const h = harness();
  h.ctrl.press("headlight");
  h.clock.add(COOLDOWN_MS - 1);
  const r = h.ctrl.press("headlight");
  assert.equal(r.ok, false);
  assert.equal(r.reason, "cooldown");
});

test("momentary：按住到松开，watchdog 兜底释放", () => {
  const h = harness();
  h.ctrl.press("horn");
  assert.equal(h.events.at(-1)[2], "pressed");
  h.clock.add(MOMENTARY_WATCHDOG_MS + 1);
  h.ctrl.tick();
  assert.equal(h.events.at(-1)[2], "released");
  assert.equal(h.ctrl.snapshot().horn.status, "idle");
});

test("行驶中禁用熄火", () => {
  const h = harness();
  h.ctrl.applyTelemetry({ speed_kmh: 40 });
  const r = h.ctrl.press("ignition", { confirmed: true });
  assert.equal(r.ok, false);
  assert.equal(r.reason, "locked");
});

test("危险动作未确认不发", () => {
  const h = harness();
  const r = h.ctrl.press("handbrake");
  assert.equal(r.ok, false);
  assert.equal(r.reason, "confirm");
});

test("step：缓速器从 1 升到 2 只发一次脉冲", () => {
  const h = harness();
  h.ctrl.applyTelemetry({ retarder_level: 1 });
  const r = h.ctrl.press("retarder_up");
  assert.equal(r.target, 2);
  const pressed = h.events.filter((e) => e[1] === "retarder_up" && e[2] === "pressed");
  assert.equal(pressed.length, 1);
});

test("step：到顶不再注入", () => {
  const h = harness();
  h.ctrl.applyTelemetry({ retarder_level: 8 });
  const r = h.ctrl.press("retarder_up");
  assert.equal(r.ok, false);
  assert.equal(r.reason, "bound");
});

test("互斥：右转亮着时按左转，先关右再开左", () => {
  const h = harness();
  h.ctrl.press("right_signal");
  h.clock.add(COOLDOWN_MS);
  const r = h.ctrl.press("left_signal");
  assert.equal(r.cancelled, "right_signal");
  h.clock.add(80);
  h.ctrl.tick();
  const seq = h.events.map((e) => e[1] + ":" + e[2]);
  const lastRight = seq.lastIndexOf("right_signal:pressed");
  const firstLeft = seq.indexOf("left_signal:pressed");
  assert.ok(lastRight >= 0 && firstLeft > lastRight, "左转必须在关右之后注入");
});
