// The countersign page's own pqc and logic scripts, taken out of the built HTML and run in node, so the
// tests and countersign_cli.mjs run exactly the code the contact opens.
import vm from "node:vm";
import { buildPage } from "./build_page.mjs";

export async function loadPage() {
  const html = buildPage();
  const script = (id) => {
    const m = html.match(new RegExp(`<script id="${id}">([\\s\\S]*?)</script>`));
    if (!m) throw new Error(`the page has no script ${id}`);
    return m[1];
  };
  const ctx = vm.createContext({ crypto: globalThis.crypto, TextEncoder, TextDecoder, WebAssembly, atob, console });
  vm.runInContext(script("pqc"), ctx);
  vm.runInContext(script("logic"), ctx);
  const wasm = JSON.parse(script("ui").match(/const WASM_B64 = ("[^"]*");/)[1]);
  return { html, C: ctx.Countersign, pqc: await ctx.makePqc(wasm), WORDS: ctx.BIP39_WORDS };
}
