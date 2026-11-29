// The site's contact countersigns in the real countersign.html, in a headless browser, with every network
// request refused. Used by run_e2e.py when a Playwright is on this computer; a firm opens the page by hand.
//
//   PLAYWRIGHT_DIR=/path/to/node_modules/playwright node countersign_in_page.mjs <folder> <key file>
//
// Writes <folder>/countersigned.json from the page's own Save link. Exit 0 when written; 1 when the page
// refused (its message on stderr), when a request left the page, or when no file was saved; 2 on usage.
import { createRequire } from "node:module";
import { readdirSync, writeFileSync } from "node:fs";
import { join, resolve } from "node:path";

const [folder, keyFile] = process.argv.slice(2).map((p) => p && resolve(p));
if (!folder || !keyFile || !process.env.PLAYWRIGHT_DIR) {
  console.error("usage: PLAYWRIGHT_DIR=... node countersign_in_page.mjs <folder> <key file>");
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
  const page = await context.newPage();
  await page.goto("file://" + join(folder, "countersign.html"));
  // what a contact does: choose every file in the folder, load the key file, press Countersign
  const files = readdirSync(folder).filter((n) => n !== "countersign.html").map((n) => join(folder, n));
  await page.setInputFiles("#files", files);
  await page.waitForFunction(() => document.getElementById("files-status").textContent !== "");
  await page.setInputFiles("#key-file", keyFile);
  await page.waitForFunction(() => document.getElementById("key-status").textContent !== "");
  const sign = page.locator("#sign");
  if (await sign.isDisabled()) {
    for (const id of ["files-status", "op-ed-ok", "op-ml-ok", "key-status"])
      console.error(`${id}: ${await page.locator("#" + id).textContent()}`);
    throw new Error("the Countersign button stayed disabled");
  }
  await sign.click();
  await page.waitForFunction(() => document.getElementById("sign-status").textContent !== "");
  if (await page.locator("#save").isHidden()) throw new Error(`refused: ${await page.locator("#sign-status").textContent()}`);
  const [download] = await Promise.all([page.waitForEvent("download"), page.click("#save")]);
  const path = await download.path();
  const { readFileSync } = await import("node:fs");
  writeFileSync(join(folder, "countersigned.json"), readFileSync(path), { flag: "wx" });
  if (requests.length) throw new Error(`the page asked for ${requests.length} network address(es): ${requests[0]}`);
  console.log(`page: ${await page.locator("#sign-status").textContent()} (no network request)`);
  code = 0;
} catch (e) {
  console.error(e.message);
} finally {
  await browser.close();
}
process.exit(code);
