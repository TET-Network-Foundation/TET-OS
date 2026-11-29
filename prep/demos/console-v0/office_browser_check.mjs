// The job records page in a real browser (needs a Playwright already on this computer; installs nothing).
//
//   PLAYWRIGHT_DIR=/path/to/node_modules/playwright TET_CLI=path/to/tet-cli node office_browser_check.mjs OUT_DIR
//
// Makes three job records with the real tools (fixtures.py: one countersigned, one signed by us only, one
// whose log changed), starts console.py --notebook on them, and checks in the page: three rows with the
// checker's states, the filter "Not yet countersigned (1)" showing one row, the filing button moving only
// the countersigned record (and saying so), and the key sheet holding the notebook's two pin lines. It
// saves a picture at desktop and phone width. Exit 0 when every check holds.
import { spawn, execFileSync } from "node:child_process";
import { createRequire } from "node:module";
import { mkdtempSync, readFileSync, rmSync, appendFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const out = process.argv[2];
if (!out || !process.env.PLAYWRIGHT_DIR || !process.env.TET_CLI) {
  console.error("usage: PLAYWRIGHT_DIR=... TET_CLI=... node office_browser_check.mjs OUT_DIR");
  process.exit(2);
}
const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_DIR);
const t = mkdtempSync(join(tmpdir(), "console-office-"));
const fails = [];
const ok = (cond, what) => { console.log(`${cond ? "ok  " : "FAIL"} ${what}`); if (!cond) fails.push(what); };

execFileSync("python3", ["-c", `
import os, sys
sys.path.insert(0, ${JSON.stringify(HERE)})
import fixtures as f
t = ${JSON.stringify(t)}
firm = f.notebook_for_jobs(os.path.join(t, "firm")); site = f.notebook_for_jobs(os.path.join(t, "site"))
rec = os.path.join(t, "work", "records"); os.makedirs(rec)
log = b"t=0 start job J-7\\nt=1 box 7 placed on shelf 3\\n"
f.job_record(os.path.join(rec, "job-cs"), firm, log, "box 7 placed on shelf 3", os.path.join(site, "device.key"))
f.job_record(os.path.join(rec, "job-waiting"), firm, log, "box 8 placed on shelf 4")
f.job_record(os.path.join(rec, "job-changed"), firm, log, "box 9 placed on shelf 5", os.path.join(site, "device.key"))
open(os.path.join(rec, "job-changed", "job.log"), "ab").write(b"t=2 added later\\n")
`], { env: { ...process.env, PYTHONDONTWRITEBYTECODE: "1" }, stdio: "inherit" });

const con = spawn("python3", [join(HERE, "console.py"), "--work", join(t, "work"), "--port", "0", "--notebook", join(t, "firm")],
  { env: { ...process.env, PYTHONDONTWRITEBYTECODE: "1", PYTHONUNBUFFERED: "1" } });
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
  for (const [name, vp] of [["desktop", { width: 1200, height: 900 }], ["phone", { width: 390, height: 844 }]]) {
    const page = await browser.newPage({ viewport: vp });
    const external = [];
    page.on("request", (r) => { if (!r.url().startsWith(url.base)) external.push(r.url()); });
    await page.goto(`${url.base}/office?t=${url.token}`);
    await page.waitForSelector("#jobs tbody tr", { timeout: 120000 });
    if (name === "desktop") {
      const states = await page.$$eval("#jobs tbody tr", (rs) => rs.map((r) => r.dataset.state).sort());
      ok(JSON.stringify(states) === JSON.stringify(["countersigned", "ours-only", "refused"]), `three rows, the checker's states: ${states}`);
      ok((await page.textContent("#waitlabel")) === "Not yet countersigned (1)", "the filter names its count");
      await page.check("#waiting");
      const shown = await page.$$eval("#jobs tbody tr", (rs) => rs.map((r) => r.dataset.state));
      ok(JSON.stringify(shown) === JSON.stringify(["ours-only"]), `the filter shows only the record waiting for the site: ${shown}`);
      const why = await page.textContent("#jobs tbody tr td.why");
      ok(why === "", "a record waiting for the site has no refusal reason");
      await page.uncheck("#waiting");
      const refusedWhy = await page.$eval('#jobs tbody tr[data-state="refused"] td.why', (td) => td.textContent);
      ok(refusedWhy.includes("log: job.log in the folder is not the one signed"), "the refused row shows the checker's reason");
      await page.screenshot({ path: join(out, `office-${name}.png`), fullPage: true });
      await page.click("#file");
      await page.waitForFunction(() => !document.querySelector("#filed").hidden && document.querySelector("#filed").textContent.length > 0);
      const filed = await page.textContent("#filed");
      const fl = filed.split("\n");
      ok(/^moved job-cs -> filed\/site-[0-9a-f]{16}\/\d{4}-\d{2}\/job-cs \(7 files, every SHA-256 the same\)$/.test(fl[0]), `the filing says what it moved: ${filed}`);
      ok(fl.length === 3 && fl.includes("left job-waiting: Signed by us only: waiting for the site")
        && fl.some((l) => l.startsWith("left job-changed: ") && l.includes("log: job.log in the folder is not the one signed")),
        `the filing names each record it left, with why: ${filed}`);
      await page.waitForFunction(() => [...document.querySelectorAll("#jobs tbody tr td.mono")].some((td) => td.textContent.startsWith("filed/")));
      await page.screenshot({ path: join(out, `office-${name}-filed.png`), fullPage: true });
      // the firm's own label: asked in the browser's own prompt, shown apart from the signed key
      page.once("dialog", (d) => d.accept("Harbour Bay 3"));
      await page.click('#jobs tbody tr[data-state="countersigned"] td.why button');
      await page.waitForSelector('#jobs tbody tr[data-state="countersigned"] .ownlabel[data-label="Harbour Bay 3"]');
      const signed = await page.textContent('#jobs tbody tr[data-state="countersigned"] [data-signed]');
      const own = await page.textContent('#jobs tbody tr[data-state="countersigned"] .ownlabel');
      ok(/^Site key \(signed\): tet-ed25519:[0-9a-f]{64}$/.test(signed) && own === "Your own label (not signed): Harbour Bay 3",
        `the label is shown apart from the signed key: ${signed} / ${own}`);
      // Japanese
      await page.click("#lang");
      ok((await page.textContent("h1")) === "仕事の記録" && (await page.getAttribute("html", "lang")) === "ja", "the page turns Japanese");
      const st = await page.textContent('#jobs tbody tr[data-state="refused"] td.st');
      ok(st === "確認が通りません", `a state in Japanese: ${st}`);
      const reason = await page.textContent('#jobs tbody tr[data-state="refused"] td.why');
      ok(reason.includes("log: job.log in the folder is not the one signed"), "the checker's own reason stays as the checker wrote it");
      await page.fill("#holder", "加藤工業");
      const href = await page.getAttribute("#sheet", "href");
      await page.screenshot({ path: join(out, `office-${name}-ja.png`), fullPage: true });
      const ja = await browser.newPage({ viewport: vp });
      await ja.goto(url.base + href);
      ok((await ja.textContent("p.sheet-holder")).startsWith("この鍵を持つ者が書いた名前: 加藤工業"), "the Japanese key sheet prints the name as written");
      await ja.screenshot({ path: join(out, "keysheet-ja.png"), fullPage: true });
      await ja.close();
      await page.click("#lang");
      const sheet = await browser.newPage({ viewport: vp });
      await sheet.goto(`${url.base}/keysheet?t=${url.token}`);
      const pin = readFileSync(join(t, "firm", "device.pin"), "utf8").trim();
      ok((await sheet.textContent("pre.sheet-keys")) === pin, "the key sheet shows the notebook's two pin lines");
      await sheet.screenshot({ path: join(out, "keysheet.png"), fullPage: true });
      await sheet.emulateMedia({ media: "print" });
      await sheet.pdf({ path: join(out, "keysheet.pdf") });
      await sheet.close();
    } else {
      await page.screenshot({ path: join(out, `office-${name}.png`), fullPage: true });
    }
    ok(external.length === 0, `${name}: the page asks no other host (${external.length})`);
    await page.close();
  }
} finally {
  await browser.close();
  con.kill("SIGTERM");
  rmSync(t, { recursive: true, force: true });
}
appendFileSync(join(out, "office-check.txt"), fails.length ? `FAILED: ${fails.join("; ")}\n` : "all checks held\n");
process.exit(fails.length ? 1 : 0);
