// Opens page.html headless and prints what it saw, as one line of JSON. Simulation: no robot moved.
//
//   PLAYWRIGHT_CORE=/path/to/node_modules/playwright-core [SHOTS=DIR] node page_check.mjs DOOR3_JSON [HTML]
//
// It installs nothing: it uses a playwright-core already on the machine and that one's cached full
// Chromium (three.js needs WebGL2; the full Chromium draws it with SwiftShader). It serves the demos
// folder itself on 127.0.0.1, answers out/door3.json from DOOR3_JSON, and refuses every request whose
// host is not 127.0.0.1, recording each one. HTML (default page.html) lets a test open a changed copy
// placed beside page.html. With SHOTS, a picture of each camera view is saved there (for looking; the
// test does not set it). test_simworlds.py reads the line and makes the assertions.
import { createRequire } from "node:module";
import fs from "node:fs";
import http from "node:http";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const demos = path.dirname(here);
const pwPath = process.env.PLAYWRIGHT_CORE;
if (!pwPath) throw new Error("set PLAYWRIGHT_CORE to a playwright-core folder");
const { chromium } = createRequire(import.meta.url)(pwPath);
const json = path.resolve(process.argv[2] || "");
if (!process.argv[2] || !fs.existsSync(json)) throw new Error("give the path of a built door3.json");
const htmlName = process.argv[3] || "page.html";
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".json": "application/json" };

const server = http.createServer((req, res) => {
  const u = decodeURIComponent(new URL(req.url, "http://127.0.0.1").pathname);
  const file = u === "/sim-worlds/out/door3.json" ? json : path.join(demos, path.normalize(u));
  if (!file.startsWith(demos + path.sep) && file !== json) { res.writeHead(403); return res.end(); }
  fs.readFile(file, (err, buf) => {
    if (err) { res.writeHead(404); return res.end(); }
    res.writeHead(200, { "content-type": TYPES[path.extname(file)] || "application/octet-stream" });
    res.end(buf);
  });
});
await new Promise((ok) => server.listen(0, "127.0.0.1", ok));
const port = server.address().port;

const run = fs.mkdtempSync(path.join(os.tmpdir(), "sim-worlds-page-"));
const result = { page_errors: [], console_errors: [], outside_requests: [], panel_rows: 0, permit_rows: 0, views: {} };
let ctx;
try {
  ctx = await chromium.launchPersistentContext(path.join(run, "profile"), {
    headless: true, channel: "chromium", viewport: { width: 1280, height: 900 },
    args: ["--enable-unsafe-swiftshader", "--use-angle=swiftshader", "--ignore-gpu-blocklist"],
  });
  await ctx.route("**/*", (r) => {
    const u = new URL(r.request().url());
    if (u.hostname === "127.0.0.1") return r.continue();
    result.outside_requests.push(u.href);
    return r.abort();
  });
  const page = ctx.pages()[0] || (await ctx.newPage());
  page.on("pageerror", (e) => result.page_errors.push(String(e.message || e)));
  page.on("console", (m) => { if (m.type() === "error") result.console_errors.push(m.text()); });
  await page.goto(`http://127.0.0.1:${port}/sim-worlds/${htmlName}?t=20`, { waitUntil: "load" });
  await page.waitForTimeout(1500);
  const count = (sel) => page.evaluate((s) => document.querySelectorAll(s).length, sel);
  result.panel_rows = await count("#panel tbody tr");
  result.permit_rows = await count("#permit tbody tr");
  // Share of the view's opaque pixels that differ from its background colour (0xece9e2).
  const drawn = () => page.evaluate(() => {
    const c = document.getElementById("view");
    if (!c.width || !c.height) return 0;
    const t = document.createElement("canvas");
    t.width = c.width; t.height = c.height;
    const g = t.getContext("2d");
    g.drawImage(c, 0, 0);
    const d = g.getImageData(0, 0, t.width, t.height).data;
    // An unrendered WebGL canvas reads as transparent black, so only opaque pixels count, and the
    // count of distinct colours (to 1/16) tells a drawn scene from a flat fill.
    let n = 0;
    const colours = new Set();
    // A coarse picture of the view: mean brightness of each cell of an 8 x 8 grid, so the test can
    // tell whether two camera views show different things.
    const grid = new Array(64).fill(0), cells = new Array(64).fill(0);
    for (let i = 0; i < d.length; i += 4) {
      if (d[i + 3] !== 255) continue;
      colours.add((d[i] >> 4) * 256 + (d[i + 1] >> 4) * 16 + (d[i + 2] >> 4));
      const px = (i / 4) % t.width, py = Math.floor(i / 4 / t.width);
      const cell = Math.floor((py * 8) / t.height) * 8 + Math.floor((px * 8) / t.width);
      grid[cell] += (d[i] + d[i + 1] + d[i + 2]) / 3;
      cells[cell]++;
      if (Math.abs(d[i] - 0xec) + Math.abs(d[i + 1] - 0xe9) + Math.abs(d[i + 2] - 0xe2) > 24) n++;
    }
    return { share: n / (d.length / 4), colours: colours.size,
             grid: grid.map((v, k) => (cells[k] ? Math.round(v / cells[k]) : 0)) };
  });
  result.views.start = await drawn();
  for (const b of await page.$$("button[data-view]")) {
    const name = await b.getAttribute("data-view");
    await b.focus();
    await page.keyboard.press("Enter");
    await page.waitForTimeout(400);
    result.views[name] = { drawn: await drawn(), pressed: await b.getAttribute("aria-pressed") };
    if (process.env.SHOTS) await page.locator("#view").screenshot({ path: path.join(process.env.SHOTS, `view-${name}.png`) });
  }
  result.event_shown = await page.evaluate(() => {
    const tr = [...document.querySelectorAll("#panel tbody tr")].find((r) => r.cells[0].textContent === "last event");
    return tr ? tr.cells[1].textContent : null;
  });
  result.permit_table = await page.evaluate(() => [...document.querySelectorAll("#permit tbody tr")].map((r) => [r.cells[0].textContent, r.cells[1].textContent]));
  result.judged_record = await page.evaluate(() => !!document.getElementById("judged-record"));
  // everything shown inside the record check's box, and what is shown outside it
  result.record_box = await page.evaluate(() => {
    const box = document.getElementById("record-box");
    return box ? { scope: box.querySelector("#record-scope").textContent, text: box.textContent,
      cells: [...box.querySelectorAll("td")].map((c) => c.textContent) } : null;
  });
  result.permit_outside = await page.evaluate(() => [...document.querySelectorAll("#permit-outside tbody tr")].map((r) => [r.cells[0].textContent, r.cells[1].textContent]));
  result.judged_record_text = await page.evaluate(() => (document.getElementById("judged-record") || {}).textContent || null);
  result.pins_line = await page.evaluate(() => (document.getElementById("pins-self-supplied") || {}).textContent || null);
  result.verdict_honest = await page.evaluate(() => document.getElementById("verdict").textContent);
  // Each damaged case, opened at a row inside the chunk its damage touches: what the page shows there.
  const data = JSON.parse(fs.readFileSync(json, "utf-8"));
  result.damaged = {};
  for (const name of ["change", "drop", "swap"]) {
    const res = data.cases[name];
    const row = res.rows.find((r) => r.chunk === res.damaged_chunk && r.row && typeof r.row.t === "number");
    if (!row) { result.damaged[name] = { error: "no row in the damaged chunk" }; continue; }
    await page.goto(`http://127.0.0.1:${port}/sim-worlds/${htmlName}?case=${name}&t=${row.row.t}`, { waitUntil: "load" });
    await page.waitForTimeout(300);
    result.damaged[name] = await page.evaluate(() => {
      const tr = [...document.querySelectorAll("#panel tbody tr")].find((r) => r.cells[0].textContent === "state");
      return { verdict: document.getElementById("verdict").textContent, state: tr ? tr.cells[1].textContent : null,
               hidden: document.getElementById("hidden").textContent };
    });
    result.damaged[name].chunk = row.chunk;
  }
  await page.goto(`http://127.0.0.1:${port}/sim-worlds/${htmlName}?t=20`, { waitUntil: "load" });
  await page.waitForTimeout(300);
  result.banner = await page.evaluate(() => {
    const b = document.getElementById("banner");
    const r = b.getBoundingClientRect();
    return r.top >= 0 && r.height > 0 ? b.textContent : null;
  });
} finally {
  if (ctx) await ctx.close();
  server.close();
  fs.rmSync(run, { recursive: true, force: true });
}
console.log(JSON.stringify(result));
