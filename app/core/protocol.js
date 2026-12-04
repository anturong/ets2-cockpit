/**
 * SimHub WebSocket 协议层（平台无关，可在 WebView / Node / JSBridge 内运行）
 *
 * 实测帧格式（2026-12-04 10:45，对本机 SimHub 9.13.9 抓帧）：
 *   -1|echo                                    ← 回声应答，头部是请求 id
 *   1|{"a":"CU","d":{"RL":0,"C":{"3":{...}}}}  ← 遥测帧，a=动作名，d=数据
 * 之前按 `CU|{...}` 单段格式写的解析不成立，已改为「头部 id | JSON 信封」。
 *
 * 发送格式仍为 `类型|JSON`：componentDatas|{"<uid>":"pressed"}。
 */

export const HANDSHAKE = [
  "echo|",
  "renderArea|1280,720,0",
  "mainTemplateLoading|",
  "registerComponents|/DashTemplates/ETS2Hub/ETS2Hub.djson",
  "mainTemplateLoaded|",
];

/** WebSocket 可能给 string / ArrayBuffer / TypedArray / Blob，统一转文本。 */
export function decodeText(data) {
  if (typeof data === "string") return data;
  if (data instanceof ArrayBuffer) return new TextDecoder("utf-8").decode(new Uint8Array(data));
  if (ArrayBuffer.isView(data)) return new TextDecoder("utf-8").decode(data);
  return String(data);
}

/**
 * 解析一帧。
 * @returns {{id:number|null, type:string, data:object|null, payload:string}}
 *   type 为 "CU" / "echo" / "registerComponents" 等；data 为信封里的 d 字段。
 */
export function parseFrame(raw) {
  const s = decodeText(raw);
  const i = s.indexOf("|");
  if (i < 0) return { id: null, type: s.trim(), data: null, payload: "" };

  const head = s.slice(0, i).trim();
  const body = s.slice(i + 1);
  const id = /^-?\d+$/.test(head) ? Number(head) : null;

  if (body.startsWith("{")) {
    let env = null;
    try { env = JSON.parse(body); } catch (e) { env = null; }
    if (env) {
      if (env.a) return { id, type: String(env.a), data: env.d || null, payload: body };
      // 兼容旧假设：头部即类型、正文即数据
      return { id, type: id === null ? head : String(id), data: env, payload: body };
    }
  }
  return { id, type: body || head, data: null, payload: "" };
}

export function encodeComponent(uid, state) {
  return "componentDatas|" + JSON.stringify({ [String(uid)]: state });
}

export const ACTION_NEXT = "actionTriggered|7";
export const ACTION_PREV = "actionTriggered|6";

/**
 * @param {object} opts
 * @param {{send:(s:string)=>void}} opts.transport
 * @param {(components:object, frame:object|null)=>void} [opts.onTelemetry]
 * @param {(status:string, detail?:any)=>void} [opts.onStatus]
 * @param {(err:Error)=>void} [opts.onError]
 */
export function createLink(opts) {
  const { transport, onTelemetry, onStatus, onError } = opts;
  if (!transport || typeof transport.send !== "function") {
    throw new Error("transport.send required");
  }

  let status = "idle"; // idle | handshaking | ready | closed
  let uids = [];

  function setStatus(next, detail) {
    if (status === next) return;
    status = next;
    if (onStatus) onStatus(next, detail);
  }

  function open() {
    for (const msg of HANDSHAKE) transport.send(msg);
    setStatus("handshaking");
  }

  function feed(raw) {
    const frame = parseFrame(raw);

    if (frame.type === "CU") {
      // 信封 {a:"CU", d:{RL, C, S, T, ...}}；C 是 uid -> 属性字典
      const d = frame.data || {};
      const components = d.C || d;
      if (onTelemetry) onTelemetry(components, d);
      if (status !== "ready") setStatus("ready");
      return;
    }

    if (frame.type === "registerComponents") {
      if (frame.data) {
        uids = Array.isArray(frame.data) ? frame.data : (frame.data.uids || []);
      }
      setStatus("ready", { uids: uids.slice() });
      return;
    }

    if (frame.type === "mainTemplateLoaded") {
      setStatus("ready");
      return;
    }

    if (frame.type === "error") {
      if (onError) onError(new Error(frame.payload || "server error"));
    }
  }

  function press(uid) {
    transport.send(encodeComponent(uid, "pressed"));
  }

  function release(uid) {
    transport.send(encodeComponent(uid, "released"));
  }

  function page(dir) {
    transport.send(dir > 0 ? ACTION_NEXT : ACTION_PREV);
  }

  return {
    open,
    feed,
    press,
    release,
    page,
    get status() {
      return status;
    },
    get uids() {
      return uids.slice();
    },
  };
}

/** 重连退避：1s → 2s → 5s → 10s，封顶 10s。 */
export const BACKOFF_MS = [1000, 2000, 5000, 10000];

export function backoffDelay(attempt) {
  const i = Math.min(Math.max(attempt, 0), BACKOFF_MS.length - 1);
  return BACKOFF_MS[i];
}
