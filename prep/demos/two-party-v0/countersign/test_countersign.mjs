// The countersign page's own code, in node (no browser): the page is built, its pqc and logic scripts
// are taken out of the HTML and run, so what is tested is what the contact opens.
//
//   node --test prep/demos/two-party-v0/countersign/test_countersign.mjs
//
// Each must-be-refused case breaks exactly one thing. A half is broken by putting in a VALID signature of
// the same key over other bytes, once per half, so only a check of that half can refuse it.
import { test } from "node:test";
import assert from "node:assert/strict";
import { loadPage } from "./load_page.mjs";

const { html, C, pqc, WORDS } = await loadPage();

const CHAIN = C.parseChain(JSON.stringify({ chain_id: "tet-countersign-tests", genesis_hash: "0x" + "c3".repeat(32) }));
const operatorKey = await C.keyFromPhrase(await C.newPhrase(WORDS), WORDS, pqc);
const contactKey = await C.keyFromPhrase(await C.newPhrase(WORDS), WORDS, pqc);
const otherKey = await C.keyFromPhrase(await C.newPhrase(WORDS), WORDS, pqc);
const LOG = C.utf8("t=0 start job J-7\nt=1 box 7 placed on shelf 3\nt=2 end job J-7\n");

async function recordWith(summary = "box 7 placed on shelf 3") {
  return C.encodeRecord({ "op.ed": operatorKey.pin[0], "op.ml": operatorKey.pin[1], "log.name": "job.log",
                          "log.sha256": await C.sha256hex(LOG), summary });
}

const RECORD = await recordWith();
const opEnv = await C.signEnvelope(operatorKey, C.JOB_TYPE, RECORD, CHAIN, pqc);
const OP_TEXT = JSON.stringify(opEnv);

// The same key's valid signature, of one half, over other bytes put into env.
async function swapHalf(env, key, type, prefix) {
  const other = await C.signEnvelope(key, type, await recordWith("other bytes"), CHAIN, pqc);
  const e = structuredClone(env);
  const i = e.signatures.findIndex((s) => s.keyid.startsWith(prefix));
  e.signatures[i] = other.signatures.find((s) => s.keyid.startsWith(prefix));
  return e;
}

async function refusal(p) {
  try { await p; } catch (e) { assert.ok(e instanceof C.Refused, `not a refusal: ${e && e.stack}`); return e.message; }
  assert.fail("not refused");
}

test("the built page names no network address and loads nothing from outside", () => {
  assert.doesNotMatch(html, /https?:\/\//);
  assert.doesNotMatch(html, /\bfetch\(|XMLHttpRequest|WebSocket|sendBeacon|EventSource|<link\b|\bsrc=|import\(/);
  assert.match(html, /connect-src 'none'/);
  assert.match(html, /this visit only/);
  assert.match(html, /What a signature does not show/);
});

test("an honest hand-over: both operator halves valid, the countersign checks in both halves for both sides", async () => {
  const h = await C.readHandOver(RECORD, OP_TEXT, CHAIN, pqc);
  assert.equal(h.rec.summary, "box 7 placed on shelf 3");
  assert.deepEqual([h.operator.ed.ok, h.operator.ml.ok], [true, true]);
  const out = await C.readCountersigned(await C.countersign(RECORD, OP_TEXT, CHAIN, contactKey, pqc), CHAIN, pqc);
  assert.deepEqual([out.operator.ed.ok, out.operator.ml.ok, out.contact.ed.ok, out.contact.ml.ok], [true, true, true, true]);
  assert.deepEqual([out.contact.ed.keyid, out.contact.ml.keyid], [...contactKey.pin]);
});

for (const [name, prefix, other] of [["Ed25519", "tet-ed25519:", "ml"], ["ML-DSA-44", "tet-mldsa44:", "ed"]]) {
  const which = prefix === "tet-ed25519:" ? "ed" : "ml";
  test(`the operator's ${name} half alone broken: shown not valid, the other half valid, nothing signed`, async () => {
    const text = JSON.stringify(await swapHalf(opEnv, operatorKey, C.JOB_TYPE, prefix));
    const h = await C.readHandOver(RECORD, text, CHAIN, pqc);
    assert.equal(h.operator[which].ok, false);
    assert.equal(h.operator[which].why, `the ${name} signature does not verify`);
    assert.equal(h.operator[other].ok, true);
    assert.equal(await refusal(C.countersign(RECORD, text, CHAIN, contactKey, pqc)),
                 `the operator's ${name} half is not valid (the ${name} signature does not verify); nothing was signed`);
  });

  test(`the contact's ${name} half alone broken in a countersigned file: that half not valid, the rest valid`, async () => {
    const f = JSON.parse(await C.countersign(RECORD, OP_TEXT, CHAIN, contactKey, pqc));
    f.contact = await swapHalf(f.contact, contactKey, C.COUNTER_TYPE, prefix);
    const out = await C.readCountersigned(JSON.stringify(f), CHAIN, pqc);
    assert.equal(out.contact[which].ok, false);
    assert.equal(out.contact[which].why, `the ${name} signature does not verify`);
    assert.deepEqual([out.contact[other].ok, out.operator.ed.ok, out.operator.ml.ok], [true, true, true]);
  });
}

test("a record changed after the operator signed is refused, whether or not the envelope's copy was changed too", async () => {
  const changed = await recordWith("box 8 placed on shelf 3");
  assert.equal(await refusal(C.readHandOver(changed, OP_TEXT, CHAIN, pqc)), "sig-operator.json: is over other bytes than this record");
  const env = structuredClone(opEnv);
  env.payload = C.b64enc(changed);
  const h = await C.readHandOver(changed, JSON.stringify(env), CHAIN, pqc);
  assert.deepEqual([h.operator.ed.ok, h.operator.ml.ok], [false, false]);
  assert.match(await refusal(C.countersign(changed, JSON.stringify(env), CHAIN, contactKey, pqc)), /^the operator's Ed25519 half is not valid/);
});

test("a countersigned file whose record was changed afterwards: no signature in it holds", async () => {
  const f = JSON.parse(await C.countersign(RECORD, OP_TEXT, CHAIN, contactKey, pqc));
  const changed = C.b64enc(await recordWith("box 8 placed on shelf 3"));
  f.record = f.operator.payload = f.contact.payload = changed;
  const out = await C.readCountersigned(JSON.stringify(f), CHAIN, pqc);
  assert.deepEqual([out.operator.ed.ok, out.operator.ml.ok, out.contact.ed.ok, out.contact.ml.ok], [false, false, false, false]);
});

test("a second countersign: the page will not sign a countersigned file, and a file with two contacts is refused", async () => {
  const once = await C.countersign(RECORD, OP_TEXT, CHAIN, contactKey, pqc);
  assert.equal(await refusal(C.countersign(RECORD, once, CHAIN, operatorKey, pqc)),
               `this record is already countersigned by ${contactKey.pin[0]}; it is not signed twice`);
  assert.equal(await refusal(C.countersign(RECORD, OP_TEXT, CHAIN, otherKey, pqc, [once])),
               `this record is already countersigned by ${contactKey.pin[0]}; it is not signed twice`);
  const f = JSON.parse(once);
  f.contact2 = f.contact;
  assert.match(await refusal(C.readCountersigned(JSON.stringify(f), CHAIN, pqc)), /nothing else$/);
  const g = JSON.parse(once);
  g.contact = [g.contact, g.contact];
  assert.equal(await refusal(C.readCountersigned(JSON.stringify(g), CHAIN, pqc)), "contact: is not an envelope");
});

test("an operator envelope made by another key than the record names: each half named, nothing signed", async () => {
  const text = JSON.stringify(await C.signEnvelope(contactKey, C.JOB_TYPE, RECORD, CHAIN, pqc));
  const h = await C.readHandOver(RECORD, text, CHAIN, pqc);
  assert.equal(h.operator.ed.why, `signed by ${contactKey.pin[0]}, not the operator the record names`);
  assert.equal(h.operator.ml.why, `signed by ${contactKey.pin[1]}, not the operator the record names`);
  assert.match(await refusal(C.countersign(RECORD, text, CHAIN, otherKey, pqc)), /^the operator's Ed25519 half is not valid \(signed by /);
});

test("the operator's key cannot countersign its own record", async () => {
  assert.equal(await refusal(C.countersign(RECORD, OP_TEXT, CHAIN, operatorKey, pqc)), "this key is the operator's; a countersign is made with another key");
});

test("an operator envelope passed off as the contact's is refused by its payload type", async () => {
  const f = JSON.parse(await C.countersign(RECORD, OP_TEXT, CHAIN, contactKey, pqc));
  f.contact = f.operator;
  assert.equal(await refusal(C.readCountersigned(JSON.stringify(f), CHAIN, pqc)),
               `contact: payload type is "${C.JOB_TYPE}", not ${C.COUNTER_TYPE}`);
});

test("a key file that is not 12 words of a valid key is refused", async () => {
  // Fixed words: "abandon" x 11 + "about" is the standard valid phrase; "abandon" x 12 fails its checksum.
  const valid = Array(11).fill("abandon").concat("about").join(" ");
  await C.keyFromPhrase(valid, WORDS, pqc);
  for (const bad of [Array(12).fill("abandon").join(" "), Array(11).fill("abandon").join(" "),
                     "zzzz " + Array(10).fill("abandon").join(" ") + " about"])
    assert.equal(await refusal(C.keyFromPhrase(bad, WORDS, pqc)), "the key file does not hold 12 words of a valid key");
});

test("the chain is read with one 0x taken off; other forms refused naming the field", () => {
  const g = "ab".repeat(32);
  for (const x of [g, "0x" + g]) assert.equal(C.parseChain(JSON.stringify({ chain_id: "c", genesis_hash: x })).genesis, g);
  for (const [x, why] of [["0x0x" + g, "starts with 0x twice; one 0x is taken off, no more"], ["0X" + g, "starts with 0X, not 0x"],
                          [g.toUpperCase(), "is written with capital letters"]])
    assert.throws(() => C.parseChain(JSON.stringify({ chain_id: "c", genesis_hash: x })),
                  { message: `chain.json: "genesis_hash" ${why}; this check reads 64 lowercase hex digits, with or without one leading 0x` });
});
