// Opens every page, tab, ⋯ menu and dialog of the interface in a real browser, on the demo's made-up
// data, and fails on anything that goes wrong: an error in the browser, a page that can't be shown,
// a page wider than a phone screen, or the AI switch not hiding what it should.
//
//   node tests/pages_test.mjs            (starts its own demo on port 8199; needs Chromium or Chrome,
//                                         or set CHROME=/path/to/chrome)
//
// Runs on GitHub with every change (.github/workflows/tests.yml).
import { spawn, execFileSync } from "node:child_process";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const PORT = 8199, DEBUG_PORT = 9399;
const APP = `http://127.0.0.1:${PORT}`;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const problems = [];
// On GitHub each problem is also an annotation, so it shows on the run's summary page.
const fail = (where, what) => {
  problems.push(`${where}: ${what}`);
  console.log(`  ✗ ${where}: ${what}`);
  if (process.env.GITHUB_ACTIONS) console.log(`::error title=${where.replace(/[:,\n]/g, " ")}::${String(what).replace(/\n/g, " ").slice(0, 800)}`);
};
process.on("uncaughtException", (e) => { fail("test", e.stack || e.message); process.exit(1); });
process.on("unhandledRejection", (e) => { fail("test", e?.stack || String(e)); process.exit(1); });

function findChrome() {
  if (process.env.CHROME) return process.env.CHROME;
  for (const c of ["chromium", "chromium-browser", "google-chrome", "google-chrome-stable"]) {
    try { execFileSync("which", [c], { stdio: "ignore" }); return c; } catch { /* next */ }
  }
  throw new Error("Chromium or Chrome is needed (or set CHROME=/path/to/chrome).");
}

// The demo: HaRM with made-up data, in a throwaway folder.
const python = process.env.PYTHON ?? (process.platform === "win32" ? "python" : "python3");
const demo = spawn(python, ["scripts/demo.py", "--port", String(PORT)], { cwd: ROOT, stdio: ["ignore", "pipe", "inherit"] });
await new Promise((resolve, reject) => {
  demo.stdout.on("data", (b) => { if (String(b).includes("Demo running")) resolve(); });
  demo.on("exit", (code) => reject(new Error(`The demo stopped (exit ${code}).`)));
  setTimeout(() => reject(new Error("The demo didn't start within 90 seconds.")), 90000);
});

const profile = mkdtempSync(join(tmpdir(), "harm-pages-"));
// CI machines run Chrome without its sandbox (it needs user namespaces they don't allow); it only opens the local demo.
const chrome = spawn(findChrome(), ["--headless=new", `--remote-debugging-port=${DEBUG_PORT}`, `--user-data-dir=${profile}`,
  "--no-first-run", "--no-default-browser-check", ...(process.env.CI ? ["--no-sandbox", "--disable-dev-shm-usage"] : []), "about:blank"],
  { stdio: ["ignore", "ignore", process.env.CI ? "inherit" : "ignore"] });
let target;
for (let i = 0; i < 150 && !target; i++) {
  await sleep(200);
  try { target = (await (await fetch(`http://127.0.0.1:${DEBUG_PORT}/json`)).json()).find((t) => t.type === "page"); } catch { /* not up yet */ }
}
if (!target) throw new Error("Chrome didn't start (no debugging page after 30 seconds).");
const ws = new WebSocket(target.webSocketDebuggerUrl);
await new Promise((r) => (ws.onopen = r));
let n = 0;
const waiting = new Map();
const errors = [];
ws.onmessage = (m) => {
  const d = JSON.parse(m.data);
  if (d.id && waiting.has(d.id)) (waiting.get(d.id)(d), waiting.delete(d.id));
  if (d.method === "Runtime.exceptionThrown") errors.push(d.params.exceptionDetails.exception?.description ?? d.params.exceptionDetails.text);
  if (d.method === "Runtime.consoleAPICalled" && ["error", "warning"].includes(d.params.type))
    errors.push(d.params.args.map((a) => a.value ?? a.description).join(" "));
};
const cdp = (method, params = {}) => new Promise((r) => { const i = ++n; waiting.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
const ev = async (expr) => {
  const r = await cdp("Runtime.evaluate", { expression: `(async () => { ${expr} })()`, awaitPromise: true, returnByValue: true });
  if (r.result?.exceptionDetails) throw new Error(r.result.exceptionDetails.exception?.description ?? r.result.exceptionDetails.text);
  return r.result?.result?.value;
};
// Waits for a selector after a page load (slower machines take a while), retrying while the page is still loading.
async function waitFor(sel, ms = 20000) {
  for (const end = Date.now() + ms; Date.now() < end; await sleep(200)) {
    try { if (await ev(`return !!document.querySelector(${JSON.stringify(sel)})`)) return true; } catch { /* page still loading */ }
  }
  return false;
}
const size = (w, h, mobile) => cdp("Emulation.setDeviceMetricsOverride", { width: w, height: h, deviceScaleFactor: 1, mobile });
// Wait until the page has drawn and stopped changing.
const settle = `const txt = () => document.querySelector('#view')?.innerText || ''; let prev = '', same = 0;
  for (let i = 0; i < 50 && same < 3; i++) { await new Promise((r) => setTimeout(r, 100)); const t = txt(); if (t === prev && t.length) same++; else same = 0; prev = t; }
  return prev;`;
const errorsSince = (i) => errors.slice(i).filter((e) => !/serviceworker|service worker/i.test(e));

try {
  await cdp("Runtime.enable");
  await size(1440, 900, false);
  await cdp("Page.navigate", { url: APP });
  if (!(await waitFor("#app *"))) throw new Error("HaRM's page didn't load.");
  await ev(`await fetch("/api/auth/login", { method: "POST", headers: { "X-HaRM": "1", "Content-Type": "application/json" }, body: JSON.stringify({ password: "demo-password" }) });`);
  await ev(`sessionStorage.setItem("harm-bat", "1");`);  // the Halloween-week bat stays away
  await ev(`localStorage.setItem("harm-demo-start", "explore");`);  // the demo's welcome is tested on its own, below
  await cdp("Page.navigate", { url: APP + "/?pages-test" });
  if (!(await waitFor("#view h1"))) throw new Error(`Home didn't open after signing in: ${await ev("return document.body.innerText.slice(0, 300)")}`);

  const ids = await ev(`const get = (p) => fetch("/api" + p, { headers: { "X-HaRM": "1" } }).then((r) => r.json());
    const out = {}; for (const k of ["devices", "racks", "locations", "networks", "builds", "clusters"]) out[k] = (await get("/" + k)).map((x) => x.id); return out;`);
  const routes = ["/dashboard", "/status", "/actions", "/uptime", "/devices", "/racks", "/components", "/connections", "/locations",
    "/networks", "/discover", "/virtual", "/setup", "/builds", "/library", "/export", "/tasks", "/help", "/vault", "/audit", "/settings", "/run",
    "/search?q=pve", ...Object.entries(ids).flatMap(([k, list]) => list.map((id) => `/${k === "clusters" ? "clusters" : k}/${id}`))];

  console.log(`Pages, tabs and menus (${routes.length} pages)`);
  for (const r of routes) {
    const e0 = errors.length;
    await ev(`Object.keys(localStorage).filter((k) => k.startsWith("harm-tab-")).forEach((k) => localStorage.removeItem(k)); location.hash = ${JSON.stringify("#" + r)};`);
    await sleep(150);
    const text = await ev(settle);
    const bad = await ev(`return [...document.querySelectorAll('#view .form-error')].map((e) => e.innerText).filter(Boolean).join('; ')`);
    if (!text.trim()) fail(r, "the page is empty");
    if (/Page not found|couldn’t be shown/.test(text)) fail(r, text.split("\n")[0]);
    if (bad) fail(r, bad);
    const tabs = await ev(`return [...document.querySelectorAll('#view [role=tab]')].map((b) => b.dataset.tab)`);
    for (const t of tabs) {
      await ev(`document.querySelector('#view [role=tab][data-tab="${t}"]').click()`);
      if (!(await ev(settle)).trim()) fail(`${r} (${t} tab)`, "the tab is empty");
    }
    const menus = await ev(`return [...document.querySelectorAll('#view button')].filter((b) => b.textContent.trim().startsWith('⋯')).length`);
    for (let i = 0; i < menus; i++) {
      const items = await ev(`const b = [...document.querySelectorAll('#view button')].filter((b) => b.textContent.trim().startsWith('⋯'))[${i}]; b.click();
        await new Promise((r) => setTimeout(r, 150)); const m = [...document.querySelectorAll('[role=menu]')].find((m) => !m.hidden && m.getClientRects().length);  // offsetParent is null for a fixed menu (in a table)
        const t = m ? m.innerText : ''; document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })); return t;`);
      if (!items.trim()) fail(r, `⋯ menu ${i + 1} opens empty`);
    }
    for (const e of errorsSince(e0)) fail(r, e);
  }

  console.log("Dialogs");
  const kinds = ["locations", "racks", "devices", "device_slots", "components", "clusters", "networks", "interfaces", "builds", "services", "connections"];
  const dialogs = kinds.map((k) => [`new ${k}`, `harm.editEntity('${k}', {})`]).concat([
    ["new login", "harm.editCredential({})"], ["new action", "harm.editAction({})"], ["alerts", "await harm.editAlerts()"],
    ["new devices on the network", "await harm.editNetwatch()"], ["AI Assist", "await harm.aiAssist()"], ["phone setup", "await harm.phoneAppHelp()"],
    ["scanner", "harm.scanDialog({ title: 'Scan label', targets: [{ k: 'serial', label: 'Serial' }], onPick: () => {} })"]]);
  for (const [name, call] of dialogs) {
    const e0 = errors.length;
    await cdp("Page.navigate", { url: `${APP}/?dialog=${encodeURIComponent(name)}#/devices` });
    await waitFor("#view h1");
    await ev(`Object.keys(localStorage).filter((k) => k.startsWith('harm-draft')).forEach((k) => localStorage.removeItem(k)); ${call};`);
    if (!(await waitFor(".modal", 8000))) fail(name, "the dialog didn't open");
    for (const e of errorsSince(e0)) fail(name, e);
  }

  console.log("Phone width (normal and larger text)");
  await size(375, 812, true);
  for (const r of routes) {
    await ev(`location.hash = ${JSON.stringify("#" + r)};`);
    await sleep(150);
    await ev(settle);
    const tabs = await ev(`return [...document.querySelectorAll('#view [role=tab]')].map((b) => b.dataset.tab)`);
    for (const t of [null, ...tabs]) {
      if (t) { await ev(`document.querySelector('#view [role=tab][data-tab="${t}"]').click()`); await ev(settle); }
      const w = await ev(`return document.documentElement.scrollWidth`);
      if (w > 376) fail(`${r}${t ? ` (${t} tab)` : ""}`, `${w}px wide on a 375px phone`);
    }
  }
  // Larger text (Settings > Appearance) on a phone: the main pages still fit.
  await ev(`localStorage.setItem("harm-look", JSON.stringify({ text: "larger", density: "compact" }));`);
  await cdp("Page.navigate", { url: `${APP}/?larger#/dashboard` });
  await waitFor("#view h1");
  // A wide font too, since fonts differ between machines (GitHub's have no Open Sans).
  await ev(`const st = document.createElement("style"); st.textContent = "* { font-family: 'DejaVu Sans', Verdana, sans-serif !important; letter-spacing: .02em; }"; document.head.append(st);`);
  for (const r of routes.filter((x) => !/\/\d+$/.test(x))) {
    await ev(`location.hash = ${JSON.stringify("#" + r)};`);
    await sleep(150);
    await ev(settle);
    const w = await ev(`return document.documentElement.scrollWidth`);
    if (w > 376) fail(`${r} (larger text)`, `${w}px wide on a 375px phone`);
  }
  await ev(`localStorage.removeItem("harm-look");`);
  await size(1440, 900, false);
  await cdp("Page.navigate", { url: `${APP}/?normal#/dashboard` });
  await waitFor("#view h1");

  console.log("AI switch");
  const aiShown = async () => {
    await ev(`location.hash = '#/dashboard'`);
    await waitFor("#view h1");
    await ev(`location.hash = '#/components'`);
    await waitFor("#view .page-actions button");
    await ev(settle);
    return ev(`const page = [...document.querySelectorAll('#view button')].some((b) => b.textContent.includes('AI Assist'));
      const menu = document.querySelector('.qa-menu')?.innerHTML.includes('AI Assist');
      const server = (await fetch('/api/ai/prompt', { method: 'POST', headers: { 'X-HaRM': '1', 'Content-Type': 'application/json' }, body: '{}' })).status;
      return { page, menu, server };`);
  };
  const setAi = async (on) => {
    await ev(`location.hash = '#/settings'`);
    await waitFor("#view .theme-picks");
    await ev(`const box = [...document.querySelectorAll('#view label.check')].find((l) => l.innerText.includes('Use AI features')).querySelector('input');
      if (box.checked !== ${on}) box.click();`);
    for (let i = 0; i < 50 && (await ev(`return (await fetch('/api/settings/app', { headers: { 'X-HaRM': '1' } }).then((r) => r.json())).ai_enabled`)) !== on; i++) await sleep(200);
  };
  let s = await aiShown();
  if (!s.page || !s.menu || s.server !== 200) fail("AI on", JSON.stringify(s));
  await setAi(false);
  s = await aiShown();
  if (s.page || s.menu || s.server !== 403) fail("AI off", JSON.stringify(s));
  await setAi(true);
  s = await aiShown();
  if (!s.page || !s.menu || s.server !== 200) fail("AI back on", JSON.stringify(s));

  console.log("Demo: welcome, guided tour, a pretend terminal, What to try");
  await ev(`localStorage.removeItem("harm-demo-start"); localStorage.removeItem("harm-demo-tried");`);
  await cdp("Page.navigate", { url: `${APP}/?demo#/dashboard` });
  if (!(await waitFor(".demo-choice.primary"))) fail("demo", "the welcome didn't appear");
  else {
    const before = errors.length;
    await ev(`document.querySelector(".demo-choice.primary").click()`);
    for (let i = 0; i < 13; i++) {
      if (!(await waitFor(".tour h3"))) { fail("tour", `step ${i + 1} didn't show`); break; }
      await sleep(400);
      await ev(settle);
      const t = await ev(`return document.querySelector(".tour h3").textContent + " @ " + location.hash`);
      if (i === 4) {  // the terminal: type into the pretend machine and see its answer
        await waitFor(".xterm-helper-textarea");
        await sleep(800);
        await ev(`document.querySelector(".xterm-helper-textarea").focus()`);
        await cdp("Input.insertText", { text: "hostname" });
        for (const type of ["keyDown", "keyUp"]) await cdp("Input.dispatchKeyEvent", { type, key: "Enter", code: "Enter", windowsVirtualKeyCode: 13, text: type === "keyDown" ? "\r" : undefined });
        await sleep(600);
        const out = await ev(`return (await fetch("/api/run/targets", { headers: { "X-HaRM": "1" } }).then((r) => r.json())).length`);
        if (out < 5) fail("demo", `only ${out} machines to run on`);
      }
      if (errorsSince(before).length) { fail(`tour step ${i + 1} (${t})`, errorsSince(before).join(" | ")); break; }
      if (i < 12) await ev(`[...document.querySelectorAll(".tour button")].find((b) => b.textContent.includes("Next")).click()`);
    }
    await ev(`[...document.querySelectorAll(".tour button")].find((b) => b.textContent.includes("Explore"))?.click()`);
    await waitFor(".demo-try");
    // The tour opens pages but does nothing on them, so only the terminal (typed into above) is ticked.
    const ticked = await ev(`return [...document.querySelectorAll(".demo-try-list li.done")].map((li) => li.textContent)`);
    if (ticked.length !== 1 || !/terminal/.test(ticked[0])) fail("What to try", `after the tour: ${JSON.stringify(ticked)}, expected only the terminal`);
    if (await ev(`return !!document.querySelector(".tour")`)) fail("tour", "still open after Explore on my own");
    // The screen: a picture of a made-up desktop. Discover: a made-up network.
    const t = await ev(`return (await fetch("/api/run/targets", { headers: { "X-HaRM": "1" } }).then((r) => r.json()))[0]`);
    await ev(`location.hash = ${JSON.stringify("#/vnc?d=")} + ${JSON.stringify(String(t.device_id))} + "&h=" + ${JSON.stringify(t.host)} + "&p=5900&s=22&c=" + ${JSON.stringify(String(t.credential_id))}`);
    if (!(await waitFor("#view img.vnc-demo", 8000))) fail("demo screen", "no picture of a desktop");
    const found = await ev(`return (await fetch("/api/discover/scan", { method: "POST", headers: { "X-HaRM": "1", "Content-Type": "application/json" }, body: JSON.stringify({ cidr: "192.168.10.0/24" }) }).then((r) => r.json())).hosts?.length`);
    if (!(found > 3)) fail("demo Discover", `the scan found ${found}`);
  }
} catch (e) {
  fail("test", e.message);
} finally {
  chrome.kill();
  demo.kill("SIGINT");
  await sleep(500);
  rmSync(profile, { recursive: true, force: true });
}

if (problems.length) {
  console.log(`\n${problems.length} problem${problems.length === 1 ? "" : "s"} found.`);
  process.exit(1);
}
console.log("\nEverything opened without problems.");
process.exit(0);
