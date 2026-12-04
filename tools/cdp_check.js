const ws = new WebSocket("ws://127.0.0.1:9222/devtools/page/9DCA0C4E47EAF0293D622C8471656F7D");
let id = 0;
function cmd(method, params) {
  return new Promise((res) => {
    const myId = ++id;
    const h = (e) => {
      const m = JSON.parse(e.data);
      if (m.id === myId) { ws.removeEventListener("message", h); res(m); }
    };
    ws.addEventListener("message", h);
    ws.send(JSON.stringify({ id: myId, method, params }));
  });
}
ws.onopen = async () => {
  const expr = [
    "JSON.stringify({",
    "  marker: !!document.getElementById('ets2LiveMarker'),",
    "  left: document.getElementById('ets2LiveMarker')?.style.left,",
    "  top: document.getElementById('ets2LiveMarker')?.style.top,",
    "  label: document.getElementById('ets2LiveMarker')?.lastChild?.textContent,",
    "  view: [...document.querySelectorAll('.page,.view')].find(v=>getComputedStyle(v).display!=='none')?.id",
    "})"
  ].join("\n");
  const r = await cmd("Runtime.evaluate", { expression: expr, returnByValue: true });
  console.log("标记状态:", r.result?.result?.value);
  ws.close();
};
ws.onerror = () => { console.log("WS错误"); process.exit(1); };
