// Guard: keys on the device (docs/THREAT_MODEL.md rule 7).
//
//   node --experimental-strip-types scripts/device_keys_guard.mjs
//
// 1. A weak device password is refused before anything is stored: common ones, one repeated
//    character, runs like "abcdefgh", and short ones without three kinds of character. Reasonable
//    ones (a few words; 12+ characters; mixed short ones) are accepted.
// 2. Auto-lock: only an ID this device remembers, and only after 15 minutes without input.
// 3. The provider wires it: it listens for input and calls forget() when shouldAutoLock says so,
//    checked at least once a minute.
// 4. rememberKey itself refuses a weak passphrase and stores nothing (a strong one is stored).
// Negative controls (run by hand, recorded in the commit): passphraseProblem always null → 1 FAILED;
// shouldAutoLock ignoring `lockable` → 2 FAILED; rememberKey ignoring passphraseProblem → 4 FAILED;
// the tick at 30_000_000_000 ms → 3 FAILED.

import { register } from "node:module";
import { readFileSync } from "node:fs";
import assert from "node:assert/strict";

register("./lib/ts_hooks.mjs", import.meta.url);
const ds = await import("../app/lib/device_store.ts");
const src = readFileSync(new URL("../app/try/wallet.tsx", import.meta.url), "utf8");
// shouldAutoLock is pure: evaluate it from the source, so this guard needn't load React.
const AUTO_LOCK_MS = Number(/AUTO_LOCK_MS = ([\d_ *]+);/.exec(src)[1].replace(/_/g, "").split("*").reduce((a, b) => a * Number(b), 1));
const body = /export function shouldAutoLock\(o: \{ lockable: boolean; idleMs: number \}\): boolean \{\n([\s\S]*?)\n\}/.exec(src)[1];
const shouldAutoLock = new Function("o", "AUTO_LOCK_MS", body);

let failed = 0;
async function checkAsync(name, fn) {
  try {
    await fn();
    console.log(`ok   ${name}`);
  } catch (e) {
    failed++;
    console.log(`FAIL ${name}\n     ${e instanceof Error ? e.message : String(e)}`);
  }
}
function check(name, fn) {
  try {
    fn();
    console.log(`ok   ${name}`);
  } catch (e) {
    failed++;
    console.log(`FAIL ${name}\n     ${e instanceof Error ? e.message : String(e)}`);
  }
}
check("SECURITY: weak device passwords are refused; reasonable ones accepted", () => {
  for (const weak of ["short", "password123", "Password!", "aaaaaaaaaaaa", "abcdefghij", "12345678", "qwertyuiop", "aaaabbbb", "shortone", "tetnetwork2026"]) {
    assert.notEqual(ds.passphraseProblem(weak), null, `accepted: ${weak}`);
  }
  for (const ok of ["correct horse battery", "Tq9!vmZ2", "blue river 47 lantern", "sakura-tsuki-2026"]) {
    assert.equal(ds.passphraseProblem(ok), null, `refused: ${ok}`);
  }
});
// rememberKey itself, on a fake localStorage: the weak-password rule must hold where the key is
// stored, not only in passphraseProblem. A strong passphrase is stored, so the refusal is not the
// store being missing.
const saved = new Map();
globalThis.window = { localStorage: { setItem: (k, v) => saved.set(k, v), getItem: (k) => saved.get(k) ?? null, removeItem: (k) => saved.delete(k) } };
const WORDS = "abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon about";
await checkAsync("SECURITY: rememberKey refuses a weak passphrase and stores nothing", async () => {
  for (const weak of ["password123", "aaaaaaaaaaaa", "tetnetwork2026"]) {
    saved.clear();
    await assert.rejects(ds.rememberKey(WORDS, weak, ds.KDF_ITERATIONS_MIN), /weak passphrase/, `stored under: ${weak}`);
    assert.equal(saved.size, 0, `something was stored under: ${weak}`);
  }
  saved.clear();
  await ds.rememberKey(WORDS, "correct horse battery", ds.KDF_ITERATIONS_MIN);
  assert.ok(saved.get(ds.VAULT_KEY), "a strong passphrase was not stored: the store is not wired");
  saved.clear();
});
check("auto-lock: only a remembered ID, only after 15 minutes idle", () => {
  assert.equal(AUTO_LOCK_MS, 15 * 60_000);
  assert.equal(shouldAutoLock({ lockable: true, idleMs: 15 * 60_000 }, AUTO_LOCK_MS), true);
  assert.equal(shouldAutoLock({ lockable: true, idleMs: 14 * 60_000 }, AUTO_LOCK_MS), false);
  assert.equal(shouldAutoLock({ lockable: false, idleMs: 60 * 60_000 }, AUTO_LOCK_MS), false, "an unsaved ID would be lost");
});
check("the provider listens for input and locks with forget()", () => {
  assert.match(src, /addEventListener\(e, seen/);
  assert.match(src, /if \(shouldAutoLock\(\{ lockable: lockable\.current, idleMs: Date\.now\(\) - last \}\)\) forget\(\);/);
  // The check must run often enough to lock near 15 minutes, not once in days.
  const tick = /if \(shouldAutoLock\(\{ lockable: lockable\.current, idleMs: Date\.now\(\) - last \}\)\) forget\(\);\n\s*\}, ([\d_]+)\);/.exec(src);
  assert.ok(tick, "the auto-lock tick's interval was not found");
  const every = Number(tick[1].replace(/_/g, ""));
  assert.ok(every > 0 && every <= 60_000, `the auto-lock check runs every ${every} ms`);
  const cont = readFileSync(new URL("../app/try/ContinueBlock.tsx", import.meta.url), "utf8");
  assert.equal((cont.match(/noteRemembered\(\);/g) ?? []).length, 2, "noteRemembered after open and after remember");
});
console.log(failed ? `\n${failed} FAILED` : "\nall passed");
process.exit(failed ? 1 : 0);
