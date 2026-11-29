// Browser check for the console v0, run by hand (it needs a Playwright that is already on the computer):
//
//   PLAYWRIGHT_DIR=/path/to/node_modules/playwright TET_CLI=path/to/tet-cli \
//     node prep/demos/console-v0/browser_check.mjs OUT_DIR
//
// It starts console.py on a fresh folder, follows the page from "Make my key" to a checked record and a
// checked hand-over (the machine's folders are made by fixtures.py, with the real tools, where the page
// says to put them), and clicks through the three built steps (steps 2 and 3 are planned: it asserts they
// are tagged so and offer nothing to press) in a real browser at 390 px
// and at 1280 px, light and dark (and Japanese at one of each width), and writes one picture per step and view into OUT_DIR. On every
// view it asserts: no sideways scroll; every visible button, field, list and Details toggle at least
// 44 px high and wide; a visible focus ring on the control the keyboard reaches. Over the whole run it
// asserts that no page source and no response the page received holds the phrase from the key file,
// or three of its words in a row, and that a record changed after it was checked reads INVALID.
// It prints one line per assertion group and exits 1 on any failure. It never prints the phrase.
import { spawn, spawnSync } from "node:child_process";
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
const screens = { 0: "1-key", 3: "4-record", 4: "5-handover" };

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
  for (const i of [0, 3, 4]) {
    await show(page, i);
    if (i === 3 && first) {
      // a fresh folder: the page names where the machine's record goes; put it there, then Look again
      const put = await page.isVisible("[data-put]") ? await page.textContent("[data-put]") : "";
      check(put.includes(path.join(work, "records")), "empty step 4 names the records folder to put the record in");
      const r = spawnSync("python3", [path.join(here, "fixtures.py"), path.join(work, "records")], { env, encoding: "utf8" });
      check(r.status === 0, "the machine's record and a hand-over folder were made by the real tools");
      await page.click('[data-a="look"]');
      await page.waitForSelector('[data-a="check"]', { timeout: 60000 });
    }
    if (i === 3 || i === 4) {
      await page.click('[data-a="check"]');
      await page.waitForSelector(".okbox, .fail", { timeout: 180000 });
      check(await page.$(".okbox .verdict") !== null, `${v.name} ${theme} ${screens[i]}: VALID shown`);
    }
    if (i === 0) check(await page.isVisible('[data-a="next"]'), `${v.name} ${theme} 1-key: a way forward once the key exists`);
    if (i === 0) {
      const pre = await page.isVisible("[data-planned]") ? await page.textContent("[data-planned]") : "";
      check((pre.match(/planned, not connected yet|予定で、まだつながっていません/g) || []).length === 2, `${v.name} ${theme}: steps 2 and 3 are shown as planned`);
      check(await page.$$eval("#side li.planned button, #side li.planned a", e => e.length) === 0, `${v.name} ${theme}: a planned step offers nothing to press`);
      await page.evaluate(() => window.go(1));
      check((await page.textContent("#card h1")) !== "", `${v.name} ${theme}: going to a planned step leaves the page where it was`);
    }
    await page.screenshot({ path: path.join(out, `${v.name}-${theme}-${screens[i]}.png`), fullPage: true });
    bodies.push(await page.content());
    await measure(page, `${v.name} ${theme} ${screens[i]}`);
  }
  if (first) {
    // change one value in a checked record, check again: the page must read INVALID with the tool's reason
    await show(page, 3);
    const rec = path.join(work, "records", "machine-1", "records", "2.json");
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
[srv, url] = await start(["--receive", path.join(work, "records", "handover-1")]);
for (const { v, theme: th, lang } of runs) {
  const theme = lang === "en" ? th : `${th}-ja`;
  const ctx = await browser.newContext({ viewport: { width: v.w, height: v.h }, colorScheme: th });
  const page = await ctx.newPage();
  page.on("response", async r => { try { bodies.push(await r.text()); } catch { /* unreadable body */ } });
  await page.goto(url);
  await page.waitForSelector('[data-a="rcheck"]');
  if (lang === "ja") { await page.click("#lang"); await page.waitForFunction(() => document.documentElement.lang === "ja"); }
  check(await page.isVisible("[data-who]"), `${v.name} ${theme} receive: says it does not yet show who made the folder`);
  check(!(await page.isVisible("[data-scope]")), `${v.name} ${theme} receive: no word VALID on the page before a check`);
  const controls = await page.$$eval("button, input, select, a", els => els.filter(e => e.getBoundingClientRect().width > 0).map(e => e.dataset.a || e.id));
  check(JSON.stringify(controls.sort()) === JSON.stringify(["lang", "rcheck", "theme"]), `${v.name} ${theme} receive: only Check, language and light/dark (${controls})`);
  await page.click('[data-a="rcheck"]');
  await page.waitForSelector(".okbox, .fail", { timeout: 180000 });
  check(await page.$(".okbox .verdict") !== null, `${v.name} ${theme} receive: VALID shown`);
  check(await page.isVisible("[data-scope]"), `${v.name} ${theme} receive: under VALID, it covers only the signed records, not that the job was done`);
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
