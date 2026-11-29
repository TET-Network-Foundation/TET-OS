// Guard for "Mark as genuine" and its plain check (app/try/GenuinePanel.tsx, GenuineCheck.tsx).
//
//   node --experimental-strip-types scripts/try_genuine_guard.mjs
//
// 1. A copy "matches" only if it is byte for byte the marked file or text; one changed byte, one
//    byte more or less, says "doesn't match", and so does a mark that shares only a prefix of the
//    fingerprint. It runs the page's own sameAsMarked (no copy, no fallback), and the copy check
//    decides by it alone. Control: a check by length or by prefix is caught; sameAsMarked with a
//    prefix match, `return true`, or a list check that matches every mark → 1 FAILED.
// 2. No jargon on these pages (en, and the strings they use): no signature, key, wallet, .sig.json,
//    nullifier, payload, hash, Ed25519 or ML-DSA. Control: a jargon string is caught.
// 3. The honest lines stay: what a mark shows and doesn't (not who is behind the ID, not that the
//    content is original or true); one changed byte makes a different fingerprint; exact files only.
//    Control: a page without them is caught.
// 4. Marking sends the fingerprint, never the file: the page hashes and signs in the tab and
//    publishes the record with consent; nothing posts the file's bytes. Control: an upload is caught.

import { register } from "node:module";
import { readdirSync, readFileSync } from "node:fs";
import assert from "node:assert/strict";

register("./lib/ts_hooks.mjs", import.meta.url);
process.env.NEXT_PUBLIC_TET_CHAIN_ID ||= "tet-local-dev";
process.env.NEXT_PUBLIC_TET_TREASURY_ADDRESS ||= "fedcba0987654321fedcba0987654321fedcba0987654321fedcba0987654321";
const { createHash } = await import("node:crypto");
const PANEL = readFileSync(new URL("../app/try/GenuinePanel.tsx", import.meta.url), "utf8");
const CHECK = readFileSync(new URL("../app/try/GenuineCheck.tsx", import.meta.url), "utf8");

let failed = 0;
async function check(name, fn) {
  try {
    await fn();
    console.log(`ok   ${name}`);
  } catch (e) {
    failed++;
    console.log(`FAIL ${name}\n     ${e instanceof Error ? e.message : String(e)}`);
  }
}
function mustThrow(name, fn) {
  return check(`control: ${name}`, async () => {
    let threw = false;
    try {
      await fn();
    } catch {
      threw = true;
    }
    assert.ok(threw, "the check did not catch it");
  });
}

// 1. exact match: the page's own sameAsMarked, taken from GenuineCheck.tsx (a .tsx that this
// runner cannot import) and run with the same sha256 and hex. No fallback: if the function is not
// found or does not run, this guard fails.
const sha = (b) => createHash("sha256").update(b).digest("hex");
const fnSrc = /export function sameAsMarked\((\w+): string, (\w+): Uint8Array\): boolean \{\n([\s\S]*?)\n\}/.exec(CHECK);
assert.ok(fnSrc, "sameAsMarked was not found in GenuineCheck.tsx");
const { sha256: nobleSha256 } = await import("@noble/hashes/sha2");
const pageHex = /^const hex = (\(b: Uint8Array\) => [^\n]+);$/m.exec(CHECK);
assert.ok(pageHex, "the page's hex helper was not found");
const hex = new Function(`return ${pageHex[1].replace("(b: Uint8Array)", "(b)")}`)();
const same = new Function("sha256", "hex", fnSrc[1], fnSrc[2], fnSrc[3]).bind(null, nobleSha256, hex);
// The list's check calls sameAsMarked for each mark and nothing else decides a match.
assert.ok(CHECK.includes("props.marked.filter((m) => sameAsMarked(m.fileSha256, bytes))"), "the copy check doesn't decide by sameAsMarked alone");
assert.ok(CHECK.includes("return hex(sha256(copy)) === markedSha256.toLowerCase();"), "sameAsMarked isn't a full-fingerprint comparison");
const marked = new TextEncoder().encode("The TET sample file.\nChange one letter and it won't match.\n");
const exact = (fn) => {
  assert.equal(fn(sha(marked), marked), true, "the exact file must match");
  const one = new Uint8Array(marked);
  one[3] ^= 0x20;
  assert.equal(fn(sha(marked), one), false, "one changed byte matched");
  assert.equal(fn(sha(marked), marked.slice(0, -1)), false, "one byte less matched");
  assert.equal(fn(sha(marked), new Uint8Array([...marked, 10])), false, "one byte more matched");
  // A mark that agrees with the copy's fingerprint on its first characters but not all of them.
  const near = sha(one).slice(0, 16) + (sha(one)[16] === "0" ? "1" : "0") + sha(one).slice(17);
  assert.equal(fn(near, one), false, "a mark sharing only a prefix of the fingerprint matched");
  assert.equal(fn(sha(one).toUpperCase(), one), true, "the same fingerprint in capitals must match");
};
await check("a copy matches only if it is byte for byte the marked one", () => exact(same));
await mustThrow("a check by length is caught", () => exact((m, c) => c.length === marked.length));
await mustThrow("a check by prefix is caught", () => exact((m, c) => new TextDecoder().decode(c).startsWith("The TET")));

// 2. no jargon
const literals = (src) => [...src.matchAll(/\bt\("((?:[^"\\]|\\.)*)"/g)].map((m) => JSON.parse(`"${m[1]}"`));
const JARGON = /\bsignature|\bsign(?:ed|ing)?\b|\bkeys?\b|\bwallet|\.sig\.json|nullifier|payload|\bhash\b|Ed25519|ML-DSA/i;
const plain = (srcs) => {
  const bad = srcs.flatMap(literals).filter((s) => JARGON.test(s));
  assert.deepEqual(bad, [], `jargon: ${bad.join(" | ")}`);
};
await check("no jargon on the mark and check pages", () => plain([PANEL, CHECK]));
await mustThrow("a jargon string is caught", () => plain([PANEL + '\nt("Download the .sig.json signed with your key")']));

// 3. honest lines
const LINES = [
  [CHECK, "It doesn't show who is behind the ID, or that the content is original or true."],
  [PANEL, "It doesn't show who is behind the ID, or that the content is original or true."],
  [CHECK, "Even one changed byte makes a different fingerprint."],
  [CHECK, "Exact files only: re-compressed or edited copies won't match."],
  [PANEL, "never the content"],
];
const honest = (pairs) => {
  for (const [src, line] of pairs) assert.ok(src.includes(line), `missing: ${line}`);
};
await check("the honest lines stay", () => honest(LINES));
await mustThrow("a page without them is caught", () => honest([[CHECK.replace("Even one changed byte makes a different fingerprint.", ""), "Even one changed byte makes a different fingerprint."]]));

// 4. the fingerprint, never the file
const fingerprintOnly = (src) => {
  assert.ok(/signFileHash\(bytes, chain\)/.test(src), "marking doesn't sign the fingerprint");
  assert.ok(/publishRecord\(BASE, rec\.bytes, chain\)/.test(src), "marking doesn't publish the record (with consent)");
  assert.ok(!/fetch\(|FormData|postFilesUpload|files\/upload/.test(src), "the mark page sends something itself");
  // The optional "Anchor on chain" step (lib/hash_stamp.ts) is handed the signed RECORD, never the
  // file; hash_stamp_guard checks what that step uploads.
  if (/anchorRecord\(/.test(src)) assert.ok(/anchorRecord\(\{[^}]*record: done\.record[,\s}]/.test(src) && !/anchorRecord\(\{[^}]*record: bytes/.test(src), "the anchor step isn't given the record");
};
await check("marking sends the fingerprint, never the file", () => fingerprintOnly(PANEL));
await mustThrow("an upload is caught", () => fingerprintOnly(PANEL.replace("const chain = await", "await fetch('/tet-node-api/files/upload', { method: 'POST', body: bytes });\n      const chain = await")));
await mustThrow("an anchor step handed the file is caught", () => fingerprintOnly(PANEL.replace("record: done.record", "record: bytes")));

// ── Never "proves you made it" ─────────────────────────────────────────────────────────────────
// A mark shows which key, and before which block: not authorship. No page string, and no
// translation, may say it proves you made something; and the home headline carries its limit right
// under it.
const TRY_DIR = new URL("../app/try/", import.meta.url);
const ALL_TRY = readdirSync(TRY_DIR)
  .filter((f) => /\.(tsx|ts)$/.test(f))
  .map((f) => [f, readFileSync(new URL(f, TRY_DIR), "utf8")]);
const AUTHORSHIP = [
  /prove[sd]?\s+(?:that\s+)?you\s+(?:made|created|wrote|authored)/i,
  /proof\s+(?:that\s+)?you\s+(?:made|created|wrote)/i,
  /proves?\s+(?:who\s+)?(?:the\s+)?author(?:ship)?\b(?!\s+is\.)/i,
  /作ったことを証明|作ったことの証明|作者であることを証明|制作者であることを証明|あなたが作ったと証明/,
  /證明(?:是)?你(?:製作|做|創作|寫)|證明你是作者/,
  // Never says who did something either: "proves you scanned …" names a person; a check shows a key.
  /\bprove[sd]?\s+(?:that\s+)?you\s+[a-z]+ed\b/i,
  /證明你\S{0,6}了/,
];
function noAuthorshipClaim(files) {
  const bad = [];
  for (const [f, src] of files) {
    const strings = [...src.matchAll(/"((?:[^"\\]|\\.)*)"/g)].map((m) => m[1]);
    for (const x of strings) if (AUTHORSHIP.some((r) => r.test(x))) bad.push(`${f}: ${x.slice(0, 90)}`);
  }
  assert.deepEqual(bad, [], bad.join("\n     "));
}
await check("no page or translation says a mark proves you made it", () => noAuthorshipClaim(ALL_TRY));
await check("control: \"proves you made it\" and 「作ったことを証明」 are caught", () => {
  assert.throws(() => noAuthorshipClaim([...ALL_TRY, ["x.tsx", 't("This proves you made it.")']]));
  assert.throws(() => noAuthorshipClaim([...ALL_TRY, ["i18n_ja.ts", '"x": "あなたが作ったことを証明します"']]));
  assert.throws(() => noAuthorshipClaim([...ALL_TRY, ["i18n_zh_hk.ts", '"x": "證明是你製作的"']]));
  assert.throws(() => noAuthorshipClaim([...ALL_TRY, ["x.tsx", 't("Proves you scanned the venue QR.")']]));
  assert.throws(() => noAuthorshipClaim([...ALL_TRY, ["i18n_zh_hk.ts", '"x": "證明你掃描了會場的 QR 碼"']]));
});

const HOME = readFileSync(new URL("../app/try/HomePanel.tsx", import.meta.url), "utf8");
function headlineHasItsLimit(src) {
  const i = src.indexOf('t("Mark a file as yours. Check later that it existed before block');
  assert.ok(i >= 0, "the headline is missing");
  const after = src.slice(i, i + 600);
  assert.ok(after.includes('t("It shows which key signed, and before which block. It does not show who you are, or a date.")'), "the limit line isn't right under the headline");
}
await check("the home headline carries its limit right under it", () => headlineHasItsLimit(HOME));
await check("control: a headline without its limit line is caught", () => {
  assert.throws(() => headlineHasItsLimit(HOME.replace('t("It shows which key signed, and before which block. It does not show who you are, or a date.")', 't("Try it.")')));
});

console.log(failed ? `\n${failed} failed` : "\nall passed");
process.exit(failed ? 1 : 0);
