// The web bot page (play_bot/) in a headless Edge, driven through the DevTools protocol (Node 22+: its own WebSocket).
// With tests/webbot_serve.py running: loads the page with the served ROM, presses START on controller 1 through the
// menus until play runs, puts controller 2 on the visitors in the emulator's memory (our own copy), then watches the
// bot for SECONDS (real): frames seen and missed, decision time, the buttons it holds, and that its skater moves.
//
// node tests/webbot_check.mjs [SECONDS] [PORT]          (Edge with its own throwaway profile; closed at the end)
import { spawn } from "node:child_process";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const SECONDS = +(process.argv[2] || 60), PORT = +(process.argv[3] || 8094), DEBUG = 9333;
const EDGE = "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
const profile = mkdtempSync(join(tmpdir(), "webbot-edge-"));
const url = `http://localhost:${PORT}/play_bot/?rom=/test_rom.bin`;
const edge = spawn(EDGE, ["--headless=new", `--remote-debugging-port=${DEBUG}`, `--user-data-dir=${profile}`,
  "--autoplay-policy=no-user-gesture-required", "--window-size=1100,1000", "--mute-audio", url], { stdio: "ignore" });
const sleep = ms => new Promise(r => setTimeout(r, ms));

let ws, id = 0;
const pending = new Map();
function send(method, params = {}) {
  return new Promise(ok => { const n = ++id; pending.set(n, ok); ws.send(JSON.stringify({ id: n, method, params })); });
}
async function js(expr) {
  const r = await send("Runtime.evaluate", { expression: expr, returnByValue: true, awaitPromise: true });
  if (r.result?.exceptionDetails) return { error: r.result.exceptionDetails.exception?.description || r.result.exceptionDetails.text };
  return r.result?.result?.value;
}

try {
  let target;
  for (let i = 0; i < 40 && !target; i++) {
    await sleep(500);
    try { target = (await (await fetch(`http://127.0.0.1:${DEBUG}/json`)).json()).find(t => t.type === "page"); } catch (e) {}
  }
  if (!target) throw new Error("Edge's DevTools didn't answer");
  ws = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise(ok => ws.addEventListener("open", ok));
  ws.addEventListener("message", m => { const d = JSON.parse(m.data); if (d.id && pending.has(d.id)) { pending.get(d.id)(d); pending.delete(d.id); } });
  await send("Runtime.enable");

  // 1. the emulator and the RAM search
  const t0 = Date.now();
  let st;
  for (;;) {
    st = await js("JSON.stringify({s: document.getElementById('status').textContent, w: window.webbotStats, g: !!(window.EJS_emulator && EJS_emulator.gameManager)})");
    st = st && !st.error ? JSON.parse(st) : st;
    if (st?.g) await send("Input.dispatchMouseEvent", { type: "mousePressed", x: 500, y: 450, button: "left", clickCount: 1 })
      .then(() => send("Input.dispatchMouseEvent", { type: "mouseReleased", x: 500, y: 450, button: "left", clickCount: 1 }));
    if (st?.s?.startsWith("Bot ") || st?.s?.includes("Couldn't") || Date.now() - t0 > 120000) break;
    await sleep(1000);
  }
  console.log(`page after ${((Date.now() - t0) / 1000).toFixed(1)} s (real): ${st?.s}  (work RAM at ${st?.w?.ram})`);
  if (!st?.s?.startsWith("Bot ")) throw new Error("the page didn't get ready");

  // 2. START on controller 1 until play runs, then controller 2 on the visitors (cont2team $C32A = 2)
  const helpers = `
    const M = EJS_emulator.gameManager.Module, r = window.webbotStats.ram;
    const rb = a => M.HEAPU8[r + (a ^ 1)], rw = a => M.HEAPU8[r + a] | (M.HEAPU8[r + a + 1] << 8);
    const onIce = () => { let h = 0, w = 0; for (let k = 0; k < 12; k++) if (rb(0xB04A + 0x80 * k + 0x66) !== 0xFF) { if (k < 6) h = 1; else w = 1; } return h && w; };`;
  let inPlay = false;
  for (let i = 0; i < 120 && !inPlay; i++) {
    await js(`EJS_emulator.gameManager.simulateInput(0, 3, 1)`); await sleep(120);
    await js(`EJS_emulator.gameManager.simulateInput(0, 3, 0)`); await sleep(500);
    inPlay = await js(`(() => { ${helpers} return rb(0xFFF7) === 0 && onIce() && rw(0xC468) > 0; })()`);
  }
  if (!inPlay) throw new Error("START presses didn't reach play");
  console.log(`in play after ${((Date.now() - t0) / 1000).toFixed(1)} s (real); controller 2 set to the visitors`);
  await js(`(() => { ${helpers} M.HEAPU8[r + 0xC32A] = 2; M.HEAPU8[r + 0xC32B] = 0; return rw(0xC32A); })()`);

  // 2b. the page's keyboard layout reaches controller 1 ($BEEF: A $40, B $10, C $20), and Controls opens the menu
  const KEYS = { a: [65, 0x40, "A"], s: [83, 0x10, "B"], d: [68, 0x20, "C"] };
  const keyRes = [];
  for (const [key, [code, bit, name]] of Object.entries(KEYS)) {
    let seen = false;
    await send("Input.dispatchKeyEvent", { type: "keyDown", key, code: "Key" + key.toUpperCase(), windowsVirtualKeyCode: code, nativeVirtualKeyCode: code });
    for (let i = 0; i < 10 && !seen; i++) { await sleep(30); seen = !!(await js(`(() => { ${helpers} return rb(0xBEEF) & ${bit}; })()`)); }
    await send("Input.dispatchKeyEvent", { type: "keyUp", key, code: "Key" + key.toUpperCase(), windowsVirtualKeyCode: code, nativeVirtualKeyCode: code });
    await sleep(100);
    keyRes.push(`${key.toUpperCase()} -> Genesis ${name} ${seen ? "yes" : "NO"}`);
  }
  const menu = await js(`(() => { document.getElementById('controls').click(); const v = EJS_emulator.controlMenu.style.display !== 'none';
    EJS_emulator.controlMenu.style.display = 'none'; return v; })()`);
  console.log(`keyboard: ${keyRes.join(", ")}; Controls opens the menu: ${menu ? "yes" : "NO"}`);
  const keysOk = keyRes.every(r => r.endsWith("yes")) && menu;

  // 3. watch the bot
  const x0 = await js(`(() => { ${helpers} return JSON.stringify([rw(0xC6DA), rw(0xCA3E), rw(0xC6CE), rw(0xCA32)]); })()`);
  const seen = new Set();
  let moved = 0, last = null;
  for (let s = 0; s < SECONDS; s += 0.25) {
    await sleep(250);
    const v = JSON.parse(await js(`(() => { ${helpers} const ctl = [...Array(6)].map((_, k) => 6 + k).find(k => rb(0xB04A + 0x80 * k + 0x62) & 8);
      return JSON.stringify({ w: window.webbotStats, x: ctl === undefined ? null : (rw(0xB04A + 0x80 * ctl) << 16 >> 16), y: ctl === undefined ? null : (rw(0xB04A + 0x80 * ctl + 0x14) << 16 >> 16) }); })()`));
    if (v.w.error) throw new Error("the bot: " + v.w.error);
    for (const b of (v.w.buttons || "").split(" ")) if (b) seen.add(b);
    if (last && v.x !== null && last.x !== null) moved += Math.hypot(v.x - last.x, v.y - last.y);
    last = v;
  }
  const w = last.w;
  const x1 = await js(`(() => { ${helpers} return JSON.stringify([rw(0xC6DA), rw(0xCA3E), rw(0xC6CE), rw(0xCA32)]); })()`);
  console.log(`watched ${SECONDS} s (real): ${w.frames} frames seen, ${w.missed} missed; ${w.steps} decisions, ` +
    `${(w.stepMs / Math.max(1, w.steps)).toFixed(2)} ms each; buttons used ${[...seen].sort().join(" ") || "none"}; ` +
    `its skater moved ${Math.round(moved)} units; score / shots (home, away) ${x0} -> ${x1}; version ${w.version}`);
  const ok = keysOk && w.steps > 0 && seen.size >= 3 && moved > 100 && w.missed < w.frames * 0.05;
  console.log(ok ? "PASS" : "FAIL");
  process.exitCode = ok ? 0 : 1;
} catch (e) {
  console.log("FAIL:", e.message);
  process.exitCode = 1;
} finally {
  try { ws?.close(); } catch (e) {}
  edge.kill();
}
