// The live check end to end in a real browser (needs a Playwright already on this computer; installs nothing).
//
//   PLAYWRIGHT_DIR=/path/to/node_modules/playwright TET_CLI=path/to/tet-cli node live_browser_check.mjs
//
// The real path, nothing mocked but the folder dialog: a finished job log is signed by the watcher
// (operator-kit-v0/watch.py, run as a user runs it); its record folder is dropped into the page's inbox
// folder; the page reads it and the console (console.py --notebook) checks it. The row must say "waiting
// for countersign". The site's countersign (countersign_cli.mjs) is then dropped in: the row must say VALID.
// Then one byte of the log changes in the inbox: the row must say refused, with the checker's reason.
// The inbox is a real browser folder handle (the origin's private file system) handed to the page in place
// of the picker dialog, which a test cannot press. Exit 0 when every check holds.
import { spawn, execFileSync } from "node:child_process";
import { createRequire } from "node:module";
import { mkdtempSync, readFileSync, readdirSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
if (!process.env.PLAYWRIGHT_DIR || !process.env.TET_CLI) {
  console.error("usage: PLAYWRIGHT_DIR=... TET_CLI=... node live_browser_check.mjs");
  process.exit(2);
}
const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_DIR);
const t = mkdtempSync(join(tmpdir(), "console-live-"));
const fails = [];
const ok = (cond, what) => { console.log(`${cond ? "ok  " : "FAIL"} ${what}`); if (!cond) fails.push(what); };
const env = { ...process.env, PYTHONDONTWRITEBYTECODE: "1", PYTHONUNBUFFERED: "1" };

execFileSync("python3", ["-c", `
import os, sys
sys.path.insert(0, ${JSON.stringify(HERE)})
import fixtures as f
t = ${JSON.stringify(t)}
f.notebook_for_jobs(os.path.join(t, "firm")); f.notebook_for_jobs(os.path.join(t, "site"))
os.makedirs(os.path.join(t, "logs")); os.makedirs(os.path.join(t, "work", "records"))
open(os.path.join(t, "logs", "tank-3.log"), "wb").write(b"0 job J-3 start: tank 3\\n1000 probe 1: ok\\n2000 job J-3 end\\n")
`], { env, stdio: "inherit" });
const watched = execFileSync("python3", [join(HERE, "..", "operator-kit-v0", "watch.py"), join(t, "logs"), "--notebook", join(t, "firm"),
  "--outbox", join(t, "outbox"), "--every", "0.2", "--passes", "3"], { env }).toString();
const made = readdirSync(join(t, "outbox"));
ok(made.length === 1 && (watched.match(/^signed: /mg) || []).length === 1, "the watcher signed the log once: " + made.join(","));
const rec = join(t, "outbox", made[0]);
const filesOf = () => Object.fromEntries(readdirSync(rec).filter((n) => n !== "countersign.html").map((n) => [n, [...readFileSync(join(rec, n))]]));

const con = spawn("python3", [join(HERE, "console.py"), "--work", join(t, "work"), "--port", "0", "--notebook", join(t, "firm"),
  "--live-pin", `site=${join(t, "site", "device.pin")}`], { env });
let printed = "";
const url = await new Promise((res, rej) => {
  const timer = setTimeout(() => rej(new Error("console did not print its address")), 60000);
  con.stdout.on("data", (b) => {
    printed += b;
    const m = /open (http:\/\/127\.0\.0\.1:\d+)\/\?t=([A-Za-z0-9_-]+)/.exec(printed);
    if (m) { clearTimeout(timer); res({ base: m[1], token: m[2] }); }
  });
});
const browser = await chromium.launch();
try {
  const page = await browser.newPage();
  const external = [];
  page.on("request", (r) => { if (!r.url().startsWith(url.base)) external.push(r.url()); });
  await page.goto(`${url.base}/live?t=${url.token}`);
  const text = (await page.textContent("body")).toLowerCase();
  for (const w of ["safe", "first", "real time proof", "real-time proof", "money", "pay", "price", "token", "coin", "$"])
    ok(!text.includes(w), `the page does not say "${w}"`);
  ok(text.includes("checked as it arrives") || text.includes("checked as they arrive"), 'the page says "checked as it arrives"');
  ok(text.includes("does not reach into a robot"), "the page says it does not reach into a robot");
  const pinHex = readFileSync(join(t, "site", "device.pin"), "utf8").split("\n")[0].split(":")[1];
  await page.waitForSelector('#site option[value="site"]', { state: "attached" });
  ok((await page.textContent("#pins")).includes(`site: ${pinHex.slice(0, 4)} ${pinHex.slice(4, 8)}`), "the pinned key is shown by its short form");
  await page.selectOption("#site", "site");
  await page.evaluate(async () => {
    const root = await navigator.storage.getDirectory();
    await window.__liveWatch(await root.getDirectoryHandle("inbox", { create: true }));
  });
  const drop = (name, files) => page.evaluate(async ([name, files]) => {
    const d = await (await (await navigator.storage.getDirectory()).getDirectoryHandle("inbox")).getDirectoryHandle(name, { create: true });
    for (const [n, bytes] of Object.entries(files)) {
      const w = await (await d.getFileHandle(n, { create: true })).createWritable();
      await w.write(new Uint8Array(bytes)); await w.close();
    }
  }, [name, files]);
  const row = `tr[data-folder="${made[0]}"]`;
  const waitState = async (s) => {
    try { await page.waitForSelector(`${row}[data-state="${s}"]`, { timeout: 60000 }); return true; } catch { return false; }
  };
  await drop(made[0], filesOf());
  ok(await waitState("ours-only"), "the watcher's record arrives: its row is checked");
  ok((await page.textContent(`${row} td:nth-child(2)`)) === "waiting for countersign", "the row says waiting for countersign");
  ok((await page.textContent(`${row} td:nth-child(4)`)) === "waiting for countersign", "the site's side says waiting for countersign");
  ok((await page.textContent(`${row} td:nth-child(3)`)) === "signature holds: Ed25519 and ML-DSA-44: both halves checked",
     "the operator's two halves hold, and a waiting row does not call them VALID");

  execFileSync("node", [join(HERE, "..", "two-party-v0", "countersign", "countersign_cli.mjs"), rec, join(t, "site", "device.key")], { env });
  await drop(made[0], { "countersigned.json": [...readFileSync(join(rec, "countersigned.json"))] });
  ok(await waitState("countersigned"), "the countersign arrives: the row is checked again");
  ok((await page.textContent(`${row} td:nth-child(2)`)) === "VALID", "the row says VALID");
  ok((await page.textContent(`${row} td:nth-child(3)`)).startsWith("VALID: Ed25519 and ML-DSA-44"), "a countersigned row names the operator's halves VALID");

  await page.selectOption("#site", "");
  ok(await waitState("unpinned"), "with no pinned key chosen, the same folder is checked again");
  ok((await page.textContent(`${row} td:nth-child(2)`)) === "signatures match; the site's key is not pinned", "the row says the key is not pinned");
  ok(!(await page.textContent(`${row} td:nth-child(4)`)).includes("VALID"), "and the site's side does not say VALID");
  ok(!(await page.textContent(`${row} td:nth-child(3)`)).includes("VALID"), "nor the operator's side");
  await page.selectOption("#site", "site");
  ok(await waitState("countersigned"), "the pinned key chosen again: VALID again");

  const log = [...readFileSync(join(rec, "tank-3.log"))]; log[5] ^= 1;
  await drop(made[0], { "tank-3.log": log });
  ok(await waitState("refused"), "one byte of the log changed in the inbox: the row is checked again");
  ok((await page.textContent(`${row} td:nth-child(2)`)) === "refused", "the row says refused");
  ok(!(await page.textContent(`${row} td:nth-child(3)`)).includes("VALID") && !(await page.textContent(`${row} td:nth-child(4)`)).includes("VALID"),
     "a refused row calls neither side VALID");
  ok((await page.textContent(`${row} td:nth-child(5)`)) === "log: tank-3.log in the folder is not the one signed: its SHA-256 differs",
     "the row names the checker's reason");
  ok(external.length === 0, "the page asked nothing of any other address: " + external.join(" "));
} finally {
  await browser.close();
  con.kill();
  rmSync(t, { recursive: true, force: true });
}
console.log(fails.length ? `${fails.length} FAILED` : "all checks hold");
process.exit(fails.length ? 1 : 0);
