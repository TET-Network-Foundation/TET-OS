// The site's contact's own steps in the real countersign page, in a headless browser, with every network
// request refused: make a key and save its two files, or check a finished record. (Countersigning in the
// page is ../../product-folder-v0/countersign_in_page.mjs.) For tests; a contact opens the page by hand.
//
//   PLAYWRIGHT_DIR=... node site_in_page.mjs makekey <page.html> <out folder>
//       saves the page's device.key and device.pin into <out folder>
//   PLAYWRIGHT_DIR=... node site_in_page.mjs check <page.html> <hand-over folder> <operator pin> <chain.json> [<contact pin>]
//       chooses countersigned.json, the log, record.bin and sig-operator.json from the folder, presses
//       Check, prints the page's verdict line, then each line the page lists
//
// Exit 0: key saved, or the page said VALID. 1: the page said NOT VALID or NOT CHECKED, a file was not
// offered, or a request left the page. 2: usage.
import { createRequire } from "node:module";
import { readdirSync, readFileSync, writeFileSync } from "node:fs";
import { join, resolve } from "node:path";

const [mode, page, ...rest] = process.argv.slice(2);
const ok = { makekey: rest.length === 1, check: rest.length === 3 || rest.length === 4 }[mode];
if (!ok || !process.env.PLAYWRIGHT_DIR) {
  console.error("usage: PLAYWRIGHT_DIR=... node site_in_page.mjs makekey <page.html> <out> | check <page.html> <folder> <op pin> <chain> [<contact pin>]");
  process.exit(2);
}
const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_DIR);
const browser = await chromium.launch();
let code = 1;
try {
  const context = await browser.newContext({ acceptDownloads: true });
  const requests = [];
  await context.route("**/*", (route) => {
    const u = route.request().url();
    if (u.startsWith("file:")) return route.continue();
    requests.push(u);
    return route.abort();
  });
  const p = await context.newPage();
  await p.goto("file://" + resolve(page));
  if (mode === "makekey") {
    const out = resolve(rest[0]);
    await p.click("#make-key");
    await p.waitForFunction(() => document.getElementById("key-status").textContent !== "");
    for (const [id, name] of [["#save-key", "device.key"], ["#save-pin", "device.pin"]]) {
      if (await p.locator(id).isHidden()) throw new Error(`the page offers no ${name}: ${await p.locator("#key-status").textContent()}`);
      const [d] = await Promise.all([p.waitForEvent("download"), p.click(id)]);
      if (d.suggestedFilename() !== name) throw new Error(`the page saves ${d.suggestedFilename()}, not ${name}`);
      writeFileSync(join(out, name), readFileSync(await d.path()), { flag: "wx", mode: 0o600 });
    }
    console.log("page: key made, device.key and device.pin saved");
    code = 0;
  } else {
    const [folder, opPin, chain, ctPin] = rest.map((x) => resolve(x));
    const files = readdirSync(folder).filter((n) => !["countersign.html", "operator.pin", "chain.json"].includes(n)).map((n) => join(folder, n));
    await p.setInputFiles("#check-files", files);
    await p.setInputFiles("#check-op-pin", opPin);
    await p.setInputFiles("#check-chain", chain);
    if (ctPin) await p.setInputFiles("#check-ct-pin", ctPin);
    await p.click("#check");
    await p.waitForFunction(() => document.getElementById("check-verdict").textContent !== "");
    const verdict = await p.locator("#check-verdict").textContent();
    console.log(verdict);
    for (const li of await p.locator("#check-lines li").allTextContents()) console.log(li);
    code = verdict.startsWith("VALID:") ? 0 : 1;
  }
  if (requests.length) { console.error(`the page asked for ${requests.length} network address(es): ${requests[0]}`); code = 1; }
} catch (e) {
  console.error(e.message);
  code = 1;
} finally {
  await browser.close();
}
process.exit(code);
