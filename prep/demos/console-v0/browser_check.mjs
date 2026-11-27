// Browser check for the console v0, run by hand (it needs a Playwright that is already on the computer):
//
//   PLAYWRIGHT_DIR=/path/to/node_modules/playwright TET_CLI=path/to/tet-cli \
//     node prep/demos/console-v0/browser_check.mjs OUT_DIR
//
// It starts console.py on a fresh folder, clicks through the five steps in a real browser at 390 px
// and at 1280 px, light and dark (and Japanese at one of each width), and writes one picture per step and view into OUT_DIR. On every
// view it asserts: no sideways scroll; every visible button, field, list and Details toggle at least
// 44 px high and wide; a visible focus ring on the control the keyboard reaches. Over the whole run it
// asserts that no page source and no response the page received holds the phrase from the key file,
// or three of its words in a row, and that a record changed after it was checked reads INVALID.
// It prints one line per assertion group and exits 1 on any failure. It never prints the phrase.
import { spawn } from "node:child_process";
import { createRequire } from "node:module";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import readline from "node:readline";

const here = path.dirname(new URL(import.meta.url).pathname);
const out = process.argv[2];
if (!out || !process.env.PLAYWRIGHT_DIR) { console.error("usage: PLAYWRIGHT_DIR=... node browser_check.mjs OUT_DIR"); process.exit(2); }
fs.mkdirSync(out, { recursive: true });
const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_DIR);
const work = fs.mkdtempSync(path.join(os.tmpdir(), "console-v0-browser-"));
const env = { ...process.env, PYTHONDONTWRITEBYTECODE: "1", PYTHONUNBUFFERED: "1" };
delete env.TET_MNEMONIC;
const printed = [];
async function start(extra = []) {
  const p = spawn("python3", [path.join(here, "console.py"), "--work", work, "--port", "0", ...extra], { env, stdio: ["ignore", "pipe", "pipe"] });
  const u = await new Promise((ok, no) => {
    const rl = readline.createInterface({ input: p.stdout });
    rl.on("line", l => { printed.push(l); const m = l.match(/^open (http:\/\/127\.0\.0\.1:\d+\/\?t=\S+)$/); if (m) ok(m[1]); });
    p.on("exit", () => no(new Error("console exited")));
    setTimeout(() => no(new Error("console did not start")), 60000);
  });
  p.stderr.on("data", d => printed.push(String(d)));
  return [p, u];
}
let [srv, url] = await start();

let failures = 0;
const check = (ok, what) => { console.log(`${ok ? "ok  " : "FAIL"} ${what}`); if (!ok) failures++; };
const bodies = [];
const views = [{ w: 390, h: 844, name: "phone" }, { w: 1280, h: 860, name: "desktop" }];
const themes = ["light", "dark"];
const screens = ["1-key", "2-machine", "3-job", "4-record", "5-handover"];

async function measure(page, label) {
  const r = await page.evaluate(() => {
    const doc = document.documentElement;
    const small = [];
    for (const el of document.querySelectorAll("button, input, select, summary, a")) {
      const b = el.getBoundingClientRect(), cs = getComputedStyle(el);
      if (b.width === 0 || b.height === 0 || cs.visibility === "hidden") continue;
      if (b.height < 44 || b.width < 44) small.push(`${el.tagName.toLowerCase()} "${(el.textContent || el.id || "").trim().slice(0, 30)}" ${Math.round(b.width)}x${Math.round(b.height)}`);
    }
    return { sideways: doc.scrollWidth > doc.clientWidth, small };
  });
  check(!r.sideways, `${label}: no sideways scroll`);
  check(r.small.length === 0, `${label}: every control at least 44 px` + (r.small.length ? ` (${r.small.join("; ")})` : ""));
  await page.keyboard.press("Tab");
  const ring = await page.evaluate(() => {
    const el = document.activeElement; if (!el || el === document.body) return "nothing focused";
    const cs = getComputedStyle(el); return cs.outlineStyle !== "none" && parseFloat(cs.outlineWidth) >= 2 ? "" : `no ring on ${el.tagName}`;
  });
  check(ring === "", `${label}: focus ring visible` + (ring ? ` (${ring})` : ""));
}

async function show(page, i) {
  await page.evaluate(n => window.go(n), i);
  await page.waitForTimeout(150);
}

const browser = await chromium.launch();
let first = true;
const runs = [];
for (const v of views) for (const theme of themes) runs.push({ v, theme, lang: "en" });
runs.push({ v: views[0], theme: "light", lang: "ja" }, { v: views[1], theme: "dark", lang: "ja" });
for (const { v, theme: th, lang } of runs) {
  const theme = lang === "en" ? th : `${th}-ja`;
  const ctx = await browser.newContext({ viewport: { width: v.w, height: v.h }, colorScheme: th });
  const page = await ctx.newPage();
  page.on("response", async r => { try { bodies.push(await r.text()); } catch { /* a body that cannot be read */ } });
  await page.goto(url);
  await page.waitForSelector("#card h1");
  if (lang === "ja") { await page.click("#lang"); await page.waitForFunction(() => document.documentElement.lang === "ja"); }
  if (!first) await page.waitForSelector("[data-keyid]", { timeout: 120000 });  // a key that is there is signed in with once
  if (first) {
    await page.click('[data-a="makekey"]');
    await page.waitForSelector("[data-keyid]", { timeout: 120000 });
    check(fs.statSync(path.join(work, "my.key")).mode % 0o1000 === 0o600, "key file made, mode 0600");
  }
  for (let i = 0; i < screens.length; i++) {
    await show(page, i);
    if (i === 3 || i === 4) {
      if (await page.$('[data-a="practice"]')) { await page.click('[data-a="practice"]'); await page.waitForSelector('[data-a="check"]', { timeout: 180000 }); }
      await page.click('[data-a="check"]');
      await page.waitForSelector(".okbox, .fail", { timeout: 180000 });
      check(await page.$(".okbox .verdict") !== null, `${v.name} ${theme} ${screens[i]}: VALID shown`);
    }
    if (i === 0) check(await page.isVisible('[data-a="next"]'), `${v.name} ${theme} 1-key: a way forward once the key exists`);
    if (i === 3 || i === 4) check(await page.isVisible(".warn"), `${v.name} ${theme} ${screens[i]}: a practice result says it is practice`);
    if (i === 1 || i === 2) {
      const pre = await page.isVisible(".notyet") ? await page.textContent(".notyet") : "";
      check(/planned, not connected yet|予定で、まだつながっていません/.test(pre), `${v.name} ${theme} ${screens[i]}: "planned, not connected yet" shown before any press`);
      await page.click('[data-a^="off:"]');
      await page.waitForSelector(".notyet");
    }
    await page.screenshot({ path: path.join(out, `${v.name}-${theme}-${screens[i]}.png`), fullPage: true });
    bodies.push(await page.content());
    await measure(page, `${v.name} ${theme} ${screens[i]}`);
  }
  if (first) {
    // change one value in a checked record, check again: the page must read INVALID with the tool's reason
    await show(page, 3);
    const rec = path.join(work, "records", "practice-machine", "records", "2.json");
    const original = fs.readFileSync(rec);  // put back byte for byte afterwards (a text replace can hit another "23")
    fs.writeFileSync(rec, original.toString("utf8").replace("22", "23"));
    await page.click('[data-a="check"]');
    await page.waitForSelector(".fail .verdict", { timeout: 180000 });
    const txt = await page.textContent(".fail");
    check(txt.includes("INVALID") && /record \d+: \S/.test(txt), "a changed record reads INVALID with the tool's reason");
    await page.screenshot({ path: path.join(out, `${v.name}-${theme}-4-record-invalid.png`), fullPage: true });
    bodies.push(await page.content());
    await page.click('[data-a="again"]');
    fs.writeFileSync(rec, original);
    first = false;
  }
  await ctx.close();
}
srv.kill("SIGTERM");

// A second start on the same folder: it opens on the key that is there, never on "Make my key", with the
// last check; a reload of the tab returns to the step and folder it was on.
[srv, url] = await start();
{
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 } });
  const page = await ctx.newPage();
  page.on("response", async r => { try { bodies.push(await r.text()); } catch { /* unreadable body */ } });
  await page.goto(url);
  await page.waitForSelector("[data-keyid]", { timeout: 120000 });
  check(await page.$('[data-a="makekey"]') === null, "second start: no Make my key button");
  check((await page.textContent("#card h1")) === "Your key", "second start: the screen is Your key");
  check(await page.isVisible("[data-last]"), "second start: the last check is named");
  await page.screenshot({ path: path.join(out, "phone-light-day2-key.png"), fullPage: true });
  await measure(page, "phone light day2");
  await page.click('[data-a="openlast"]');
  await page.waitForSelector('[data-a="check"]');
  const chosen = await page.textContent('.pick [aria-pressed="true"] .mono'), title = await page.textContent("#card h1");
  check(title !== "Your key", "Open it again goes to the step of the last check");
  await page.reload();
  await page.waitForSelector('.pick [aria-pressed="true"]', { timeout: 60000 });
  check((await page.textContent("#card h1")) === title && (await page.textContent('.pick [aria-pressed="true"] .mono')) === chosen,
        "a reload returns to the same step and folder");
  bodies.push(await page.content());
  await ctx.close();
}
srv.kill("SIGTERM");

// The receiver's page: one folder, one control that runs the check, nothing that writes.
[srv, url] = await start(["--receive", path.join(work, "records", "practice-handover")]);
for (const { v, theme: th, lang } of runs) {
  const theme = lang === "en" ? th : `${th}-ja`;
  const ctx = await browser.newContext({ viewport: { width: v.w, height: v.h }, colorScheme: th });
  const page = await ctx.newPage();
  page.on("response", async r => { try { bodies.push(await r.text()); } catch { /* unreadable body */ } });
  await page.goto(url);
  await page.waitForSelector('[data-a="rcheck"]');
  if (lang === "ja") { await page.click("#lang"); await page.waitForFunction(() => document.documentElement.lang === "ja"); }
  check(await page.isVisible("[data-who]"), `${v.name} ${theme} receive: says it does not yet show who made the folder`);
  check(await page.isVisible("[data-scope]"), `${v.name} ${theme} receive: says VALID covers only the signed records, not that the job was done`);
  const controls = await page.$$eval("button, input, select, a", els => els.filter(e => e.getBoundingClientRect().width > 0).map(e => e.dataset.a || e.id));
  check(JSON.stringify(controls.sort()) === JSON.stringify(["lang", "rcheck", "theme"]), `${v.name} ${theme} receive: only Check, language and light/dark (${controls})`);
  await page.click('[data-a="rcheck"]');
  await page.waitForSelector(".okbox, .fail", { timeout: 180000 });
  check(await page.$(".okbox .verdict") !== null, `${v.name} ${theme} receive: VALID shown`);
  check(!(await page.isVisible(".lists ul")), `${v.name} ${theme} receive: Shows / Does not show one tap down`);
  await page.screenshot({ path: path.join(out, `${v.name}-${theme}-receive.png`), fullPage: true });
  bodies.push(await page.content());
  await measure(page, `${v.name} ${theme} receive`);
  await ctx.close();
}
srv.kill("SIGTERM");
await browser.close();

const words = fs.readFileSync(path.join(work, "my.key"), "utf8").trim().split(/\s+/);
const flat = s => s.replace(/\s+/g, " ");
const esc = w => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const threes = words.slice(0, -2).map((_, i) => new RegExp("\\b" + words.slice(i, i + 3).map(esc).join("\\W+") + "\\b"));
const leaky = s => flat(s).includes(words.join(" ")) || threes.some(re => re.test(flat(s)));
check(bodies.length > 40, `responses and page sources read: ${bodies.length}`);
check(!bodies.some(leaky), "no page source or response holds the phrase or three of its words in a row");
check(!printed.some(leaky), "no line the console printed holds the phrase");
fs.rmSync(work, { recursive: true, force: true });
console.log(failures ? `browser check: ${failures} failed` : "browser check: all passed");
process.exit(failures ? 1 : 0);
