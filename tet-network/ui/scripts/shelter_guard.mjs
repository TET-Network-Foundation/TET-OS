// Guard: Shelter's board key travels only between the right people (app/lib/shelter.ts).
//
//   node --experimental-strip-types scripts/shelter_guard.mjs
//
// The real shelter.ts runs against a fake node (fetch replaced), with real signatures:
// 1. SECURITY: the board key is never sealed to keys the member's own wallet didn't sign (a node
//    that swaps them, or serves an older unsigned registration, gets nothing).
// 2. SECURITY: a sealed key is opened only if its sender's signature checks out and the sender is
//    allowed (the member, the moderator, or the member who let them in): a forged sender and an
//    outsider are refused.
// 3. The honest path works both ways: sealed by the voucher, opened by the member.
// Negative controls (run by hand, recorded in the commit): sealKeyTo using the raw key lookup →
// 1 FAILED; openSealedKey without the allowed-sender check → 2 FAILED; either half of the hybrid
// checks in key_trust.ts dropped alone → 4 and 5 FAILED.
// 4. SECURITY: a member registration carrying one valid half from another registration gets nothing.
// 5. SECURITY: a sealed key carrying one valid half from another sealed key is never opened.

import { register } from "node:module";
import assert from "node:assert/strict";

register("./lib/ts_hooks.mjs", import.meta.url);
process.env.NEXT_PUBLIC_TET_CHAIN_ID ||= "tet-local-dev";
process.env.NEXT_PUBLIC_TET_TREASURY_ADDRESS ||= "fedcba0987654321fedcba0987654321fedcba0987654321fedcba0987654321";

const sh = await import("../app/lib/shelter.ts");
const { buildTmailKeyRegistrationV1, deriveTmailKeysFromMnemonic } = await import("../app/lib/tmail_keys.ts");
const { activateTryWallet } = await import("../app/lib/try_session.ts");
const { boardKeysFromSeed, boardPublicKeysB64, encodeInvite, newBoardSeed } = await import("../app/lib/board.mjs");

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

// Fake node: key registrations by wallet; the last /shelter/key body.
const keys = new Map();
let sealedPosted = null;
globalThis.fetch = async (input, init = {}) => {
  const u = String(input);
  const json = (o, status = 200) => new Response(JSON.stringify(o), { status, headers: { "content-type": "application/json" } });
  const m = /\/tmail\/keys\/([0-9a-f]{64})/.exec(u);
  if (m) {
    const reg = keys.get(m[1]);
    return reg ? json({ ok: true, registration: reg }) : json({ ok: false }, 404);
  }
  if (u.endsWith("/shelter/key")) {
    sealedPosted = JSON.parse(init.body);
    return json({ ok: true });
  }
  throw new Error(`unexpected request ${u}`);
};
const BASE = "http://fake-node";

const words = {
  voucher: "abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon about",
  member: "legal winner thank year wave sausage worth useful legal winner thank yellow",
  outsider: "letter advice cage absurd amount doctor acoustic avoid letter advice cage above",
};
const ids = {};
for (const [k, w] of Object.entries(words)) {
  ids[k] = await activateTryWallet(w);
  const d = await deriveTmailKeysFromMnemonic(w);
  keys.set(ids[k], await buildTmailKeyRegistrationV1({ x25519_pub: d.x25519_pub, mlkem_pub: d.mlkem_pub, baseUrl: BASE }));
}
// The board: its keys registered (openBoard compares them with the invite).
const seed = newBoardSeed();
const boardKeys = await boardKeysFromSeed(seed);
const pub = boardPublicKeysB64(boardKeys);
const boardId = "b0".repeat(32);
keys.set(boardId, { v: 2, wallet_id: boardId, x25519_pub_b64: pub.x25519_pub_b64, mlkem_pub_b64: pub.mlkem_pub_b64, registered_at_ms: 1, hybrid_sig: {} });
const board = { boardWalletId: boardId, name: "Shelter", invite: encodeInvite({ boardWalletId: boardId, seed, name: "Shelter" }), keys: boardKeys };

await check("the honest path: sealed by the voucher, opened by the member", async () => {
  await activateTryWallet(words.voucher);
  await sh.sealKeyTo(BASE, ids.member, board);
  assert.ok(sealedPosted, "nothing was sealed");
  await activateTryWallet(words.member);
  const r = await sh.openSealedKey(BASE, sealedPosted, boardId, [ids.member, ids.voucher]);
  assert.equal(r.board.boardWalletId, boardId);
  assert.equal(r.from, ids.voucher);
});

await check("SECURITY: the board key is never sealed to keys the member's wallet didn't sign", async () => {
  await activateTryWallet(words.voucher);
  const honest = keys.get(ids.member);
  const swapped = { ...honest, x25519_pub_b64: keys.get(ids.outsider).x25519_pub_b64 };
  for (const [what, reg] of [["swapped keys", swapped], ["an older registration", { ...honest, v: undefined }], ["another wallet's registration", keys.get(ids.outsider)]]) {
    keys.set(ids.member, reg);
    sealedPosted = null;
    await assert.rejects(sh.sealKeyTo(BASE, ids.member, board), undefined, `sealed to ${what}`);
    assert.equal(sealedPosted, null, `${what}: something was sent`);
  }
  keys.set(ids.member, honest);
});

await check("SECURITY: a sealed key from a forged or unallowed sender is never opened", async () => {
  await activateTryWallet(words.outsider);
  await sh.sealKeyTo(BASE, ids.member, board);
  const fromOutsider = sealedPosted;
  await activateTryWallet(words.member);
  await assert.rejects(sh.openSealedKey(BASE, fromOutsider, boardId, [ids.member, ids.voucher]), /didn't let you in/);
  const forged = JSON.parse(JSON.stringify(fromOutsider));
  forged.sender_wallet_id = ids.voucher; // claims to be from the voucher; the outsider signed it
  forged.hybrid_sig.ed25519_pubkey_hex = ids.voucher;
  await assert.rejects(sh.openSealedKey(BASE, forged, boardId, [ids.member, ids.voucher]), /signature isn't its sender's/);
});

// Hybrid check, one half at a time: a VALID half taken from another message by the same signer,
// so exactly one half is wrong and only a check of that half refuses it.
function swappedHalves(good, other) {
  assert.equal(other.hybrid_sig.ed25519_pubkey_hex, good.hybrid_sig.ed25519_pubkey_hex, "fixture: same Ed25519 signer");
  assert.equal(other.hybrid_sig.mldsa_pubkey_b64, good.hybrid_sig.mldsa_pubkey_b64, "fixture: same ML-DSA key");
  assert.notEqual(other.hybrid_sig.ed25519_sig_b64, good.hybrid_sig.ed25519_sig_b64, "fixture: different Ed25519 signature");
  assert.notEqual(other.hybrid_sig.mldsa_sig_b64, good.hybrid_sig.mldsa_sig_b64, "fixture: different ML-DSA signature");
  const edWrong = JSON.parse(JSON.stringify(good));
  edWrong.hybrid_sig.ed25519_sig_b64 = other.hybrid_sig.ed25519_sig_b64;
  const pqWrong = JSON.parse(JSON.stringify(good));
  pqWrong.hybrid_sig.mldsa_sig_b64 = other.hybrid_sig.mldsa_sig_b64;
  return { edWrong, pqWrong };
}

await check("SECURITY: the board key is never sealed to a registration with one half from another registration (each half alone)", async () => {
  const honest = keys.get(ids.member);
  await activateTryWallet(words.member);
  const d = await deriveTmailKeysFromMnemonic(words.outsider);
  const other = await buildTmailKeyRegistrationV1({ x25519_pub: d.x25519_pub, mlkem_pub: d.mlkem_pub, baseUrl: BASE });
  await activateTryWallet(words.voucher);
  keys.set(ids.member, other);
  sealedPosted = null;
  await sh.sealKeyTo(BASE, ids.member, board);
  assert.ok(sealedPosted, "fixture: the other registration is itself valid");
  const { edWrong, pqWrong } = swappedHalves(honest, other);
  for (const [what, reg] of [["a wrong Ed25519 half", edWrong], ["a wrong ML-DSA half", pqWrong]]) {
    keys.set(ids.member, reg);
    sealedPosted = null;
    await assert.rejects(sh.sealKeyTo(BASE, ids.member, board), undefined, `sealed to a registration with ${what}`);
    assert.equal(sealedPosted, null, `${what}: something was sent`);
  }
  keys.set(ids.member, honest);
});

await check("SECURITY: a sealed key with one half from another sealed key is never opened (each half alone)", async () => {
  await activateTryWallet(words.voucher);
  sealedPosted = null;
  await sh.sealKeyTo(BASE, ids.member, board);
  const one = sealedPosted;
  sealedPosted = null;
  await sh.sealKeyTo(BASE, ids.member, board);
  const two = sealedPosted;
  await activateTryWallet(words.member);
  assert.equal((await sh.openSealedKey(BASE, two, boardId, [ids.member, ids.voucher])).from, ids.voucher, "fixture: the other sealed key is itself valid");
  const { edWrong, pqWrong } = swappedHalves(one, two);
  await assert.rejects(sh.openSealedKey(BASE, edWrong, boardId, [ids.member, ids.voucher]), /signature isn't its sender's/, "a wrong Ed25519 half was opened");
  await assert.rejects(sh.openSealedKey(BASE, pqWrong, boardId, [ids.member, ids.voucher]), /signature isn't its sender's/, "a wrong ML-DSA half was opened");
});

console.log(failed ? `\n${failed} FAILED` : "\nall passed");
process.exit(failed ? 1 : 0);
