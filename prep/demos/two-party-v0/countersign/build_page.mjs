// Builds the countersign page: ONE self-contained HTML file, no network, from files in this repository.
//
//   node build_page.mjs <out.html>
//
// Inlined: page.html (the screen), countersign.js (the logic), the vendored tet-pqc-wasm glue and its
// .wasm (ML-DSA-44; the same copy tet-agent-sdk ships) as base64, and the BIP-39 English word list (from the committed wallet bundle).
// The glue's loaders that fetch a URL are cut out; the module is instantiated from the inlined bytes.
// The output is not committed: the operator's tool writes it into each hand-over folder.
import { readFileSync, realpathSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = join(HERE, "..", "..", "..", "..");
export const GLUE = join(ROOT, "tet-agent-sdk", "vendor", "tet_pqc_wasm.js");
export const WASM = join(ROOT, "tet-agent-sdk", "vendor", "tet_pqc_wasm_bg.wasm");
// The word list inside the committed browser wallet bundle (CI rebuilds that bundle and compares it).
// tet-network/ui/app/lib/bip39_wordlist_en.ts is not used: it holds 2046 words ("ozone" and "ten" are
// missing).
export const WORDS = join(ROOT, "tet-core", "src", "wallet_client_bundled.js");

function cut(s, from, to) {
  const a = s.indexOf(from);
  const b = to === null ? s.length : s.indexOf(to, a);
  if (a < 0 || b < 0) throw new Error(`glue changed: ${from} not found`);
  return s.slice(0, a) + s.slice(b);
}

// The glue as a function makePqc(wasmBase64) -> Promise<{keypair, sign, verify}>.
export function pqcSource() {
  let g = readFileSync(GLUE, "utf8");
  g = cut(g, "async function __wbg_load(", "function initSync(");
  g = cut(g, "async function __wbg_init(", null);
  g = g.replace(/^export function /gm, "function ");
  if (/\bexport\b|\bimport\b|fetch\(|new URL\(/.test(g)) throw new Error("glue changed: an export, import or fetch is left");
  const lists = [...readFileSync(WORDS, "utf8").matchAll(/`(abandon\n[a-z\n]*\nzoo)`/g)];
  if (lists.length !== 1) throw new Error(`the wallet bundle holds ${lists.length} English word lists, not 1`);
  const words = lists[0][1].split("\n");
  if (words.length !== 2048 || new Set(words).size !== 2048 || words.some((w, i) => i && words[i - 1] >= w))
    throw new Error(`the word list is not 2048 distinct words in order`);
  return `const BIP39_WORDS = ${JSON.stringify(words)};
async function makePqc(wasmBase64) {
${g}
  const bin = atob(wasmBase64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  const { instance, module } = await WebAssembly.instantiate(bytes, __wbg_get_imports());
  __wbg_finalize_init(instance, module);
  return {
    keypair: (phrase) => mldsa44_keypair_from_mnemonic_b64(phrase),
    sign: (keypair, msg) => mldsa44_sign_deterministic_b64(keypair, msg),
    verify: (pk, sig, msg) => mldsa44_verify_b64(pk, sig, msg),
  };
}
globalThis.BIP39_WORDS = BIP39_WORDS;
globalThis.makePqc = makePqc;
`;
}

export function buildPage() {
  const page = readFileSync(join(HERE, "page.html"), "utf8");
  const wasm = readFileSync(WASM).toString("base64");
  const parts = {
    "/*PQC*/": pqcSource(),
    "/*WASM*/": JSON.stringify(wasm),
    "/*LOGIC*/": readFileSync(join(HERE, "countersign.js"), "utf8"),
  };
  let out = page;
  for (const [k, v] of Object.entries(parts)) {
    if (out.split(k).length !== 2) throw new Error(`page.html must hold ${k} once`);
    out = out.split(k).join(v);
  }
  if (/<\/script/i.test(Object.values(parts).join(""))) throw new Error("an inlined part holds </script");
  return out;
}

// node gives import.meta.url as the real path; argv[1] may go through a symlink (/tmp on macOS).
if (process.argv[1] && realpathSync(process.argv[1]) === fileURLToPath(import.meta.url)) {
  if (process.argv.length !== 3) {
    console.error("usage: node build_page.mjs <out.html>");
    process.exit(2);
  }
  writeFileSync(process.argv[2], buildPage());
}
