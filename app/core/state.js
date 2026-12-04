/**
 * 动作状态层（平台无关）
 *
 * 职责：把「按钮被点」翻译成 SimHub 需要的脉冲/长按事件，并维护
 *       待确认 → 已确认 / 失败 三态，避免本地 UI 与游戏真实状态漂移。
 *
 * 依据：docs/01-架构设计.md 第 2.3 节（闭环）与第 5 节（瞬时/切换/步进分类）。
 * 本层不碰 DOM、不碰 WebSocket，注入动作通过 onInject 回调交给宿主。
 */

export const RETARDER_MAX = 8;
export const COOLDOWN_MS = 300;
export const CONFIRM_TIMEOUT_MS = 800;
export const MOMENTARY_WATCHDOG_MS = 1500;
export const PULSE_GAP_MS = 150;
export const PULSE_WIDTH_MS = 60;
export const MOVE_LOCK_KMH = 20;

/** 动作 → 权威回读字段；没有字段的动作只能靠 UI 提示，不做本地翻转。 */
const FIELD_BY_ACTION = {
  headlight: "lights_on",
  high_beam: "lights_on",
  handbrake: "handbrake",
  retarder_up: "retarder_level",
  retarder_down: "retarder_level",
};

function normBool(v) {
  if (typeof v === "boolean") return v;
  if (typeof v === "number") return v !== 0;
  if (typeof v === "string") return v === "true" || v === "1" || v === "on";
  return false;
}

/**
 * @param {object} opts
 * @param {Array} opts.actions  app/core/actions.json 里的 actions 数组
 * @param {(name:string, event:"pressed"|"released")=>void} opts.onInject
 * @param {() => number} [opts.now]
 */
export function createController(opts) {
  const { actions, onInject } = opts;
  const now = opts.now || (() => Date.now());
  if (!Array.isArray(actions) || !actions.length) throw new Error("actions required");
  if (typeof onInject !== "function") throw new Error("onInject required");

  const byName = new Map(actions.map((a) => [a.name, a]));
  const state = new Map(
    actions.map((a) => [a.name, {
      status: "idle",
      value: a.kind === "step" ? 0 : false,
      expect: undefined,
      pendingSince: 0,
      lastSentAt: -Infinity,
      watchdogAt: 0,
    }])
  );
  const telemetry = { speed_kmh: 0, lights_on: false, handbrake: false, retarder_level: 0 };
  const queue = []; // { at, name, event }

  function inject(name, event) {
    onInject(name, event);
  }

  function enqueuePulse(name, at) {
    queue.push({ at, name, event: "pressed" });
    queue.push({ at: at + PULSE_WIDTH_MS, name, event: "released" });
  }

  function drain(t) {
    queue.sort((a, b) => a.at - b.at);
    while (queue.length && queue[0].at <= t) {
      const item = queue.shift();
      inject(item.name, item.event);
    }
  }

  function clampRetarder(v) {
    return Math.max(0, Math.min(RETARDER_MAX, v));
  }

  function blockedReason(action, confirmed) {
    if (action.lockedWhileMoving && telemetry.speed_kmh > MOVE_LOCK_KMH) return "locked";
    if (action.needsConfirm && !confirmed) return "confirm";
    return null;
  }

  function press(name, o) {
    const confirmed = !!(o && o.confirmed);
    const action = byName.get(name);
    if (!action) throw new Error("unknown action: " + name);

    const s = state.get(name);
    const t = now();

    const blocked = blockedReason(action, confirmed);
    if (blocked) return { ok: false, reason: blocked };

    if (t - s.lastSentAt < COOLDOWN_MS) return { ok: false, reason: "cooldown" };

    if (action.kind === "momentary") {
      s.lastSentAt = t;
      s.status = "active";
      s.watchdogAt = t + MOMENTARY_WATCHDOG_MS;
      inject(name, "pressed");
      return { ok: true, kind: "momentary" };
    }

    if (action.kind === "toggle") {
      const field = FIELD_BY_ACTION[name];
      s.lastSentAt = t;
      s.pendingSince = t;
      s.status = "pending";
      s.expect = field ? !normBool(telemetry[field]) : undefined;

      // 无权威字段的动作（转向灯等）只在本地记录「意图」，用于互斥判断；
      // 状态仍是 pending，不当作已确认，回读缺失时由 UI 提示待确认。
      if (!field) s.value = !s.value;

      if (action.group) {
        for (const other of actions) {
          if (other.group === action.group && other.name !== name) {
            const os = state.get(other.name);
            if (os.value) {
              // 互斥组先读后写：先把对面关掉，再开自己
              enqueuePulse(other.name, t);
              os.value = false;
              os.status = "idle";
              enqueuePulse(name, t + 80);
              drain(t);
              return { ok: true, kind: "toggle", cancelled: other.name };
            }
          }
        }
      }
      enqueuePulse(name, t);
      drain(t);
      return { ok: true, kind: "toggle" };
    }

    if (action.kind === "step") {
      const dir = name.endsWith("_up") ? 1 : -1;
      const cur = Number(telemetry.retarder_level) || 0;
      const target = clampRetarder(cur + dir);
      const steps = Math.abs(target - cur);
      if (steps === 0) return { ok: false, reason: "bound" };

      s.lastSentAt = t;
      s.pendingSince = t;
      s.status = "pending";
      s.expect = target;
      for (let i = 0; i < steps; i++) enqueuePulse(name, t + i * PULSE_GAP_MS);
      drain(t);
      return { ok: true, kind: "step", target };
    }

    return { ok: false, reason: "unknown-kind" };
  }

  function release(name) {
    const action = byName.get(name);
    if (!action) throw new Error("unknown action: " + name);
    const s = state.get(name);
    if (action.kind !== "momentary" || s.status !== "active") return { ok: false, reason: "not-active" };
    s.status = "idle";
    s.watchdogAt = 0;
    inject(name, "released");
    return { ok: true };
  }

  function applyTelemetry(fields) {
    Object.assign(telemetry, fields || {});
    for (const [name, s] of state) {
      const field = FIELD_BY_ACTION[name];
      if (!field) continue;
      const raw = telemetry[field];
      if (raw === undefined || raw === null) continue;

      const value = byName.get(name).kind === "step" ? (Number(raw) || 0) : normBool(raw);
      s.value = value;

      if (s.status === "pending" && s.expect !== undefined) {
        if (value === s.expect) {
          s.status = "confirmed";
          s.expect = undefined;
        }
      }
    }
  }

  function tick(t) {
    const ts = t === undefined ? now() : t;
    drain(ts);
    for (const [name, s] of state) {
      if (s.status === "pending" && ts - s.pendingSince > CONFIRM_TIMEOUT_MS) {
        s.status = "failed";
        s.expect = undefined;
      }
      if (s.status === "active" && s.watchdogAt && ts >= s.watchdogAt) {
        s.watchdogAt = 0;
        s.status = "idle";
        // watchdog 强制释放，防止喇叭/喷水卡键
        inject(name, "released");
      }
    }
  }

  function snapshot() {
    const out = {};
    for (const [name, s] of state) {
      out[name] = { status: s.status, value: s.value };
    }
    return out;
  }

  return { press, release, applyTelemetry, tick, snapshot, telemetry };
}
