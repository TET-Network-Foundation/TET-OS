// Simulation, design sketch: not a format. The countersign step of a job record (v0.4), in plain
// JavaScript with no dependency, for the countersign page and its node tests.
//
// It runs in a browser opened from a file (no network) and in node 24. It uses only the platform's Web
// Crypto (SHA-256, SHA-512 via PBKDF2, Ed25519) and an ML-DSA-44 signer handed in as `pqc`
// ({keypair(phrase) -> {pubkey_b64, keypair_b64}, sign(keypair_b64, bytes) -> b64, verify(pk_b64, sig_b64, bytes) -> bool}),
// which the page builds from the vendored tet-pqc-wasm.
//
// Every signature here is a tet-cli agent envelope: tet-cli agent verify checks the operator's and the
// contact's alike. The signed bytes are tet-core's agent pre-image:
//   "tet agent payload v1" SP, then <len> SP <field> SP for chain_id, genesis hash, payload type, payload
// with the genesis hash as tet-core binds it, "0x" + 64 lowercase hex.

const DOMAIN = "tet agent payload v1";
const JOB_TAG = "tet-demo/job-record/v0.4";
const JOB_TYPE = "application/vnd.tet.demo-job-record-v0.4";
const COUNTER_TYPE = "application/vnd.tet.demo-job-countersign-v0.4";
const FORMAT = "tet-demo/countersigned/v0.4";
const JOB_FIELDS = ["op.ed", "op.ml", "log.name", "log.sha256", "summary"];
const MAX_RECORD = 4096;
const MAX_ENVELOPE = 64 << 10;
const MAX_FILE = 3 * MAX_ENVELOPE;
const ED_PUB = 32, ED_SIG = 64, ML_PUB = 1312, ML_SIG = 2420;
const subtle = globalThis.crypto.subtle;

class Refused extends Error {}

const utf8 = (s) => new TextEncoder().encode(s);
const ascii = (b) => String.fromCharCode(...b);

function concat(parts) {
  const out = new Uint8Array(parts.reduce((n, p) => n + p.length, 0));
  let at = 0;
  for (const p of parts) { out.set(p, at); at += p.length; }
  return out;
}

function equalBytes(a, b) {
  if (a.length !== b.length) return false;
  for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) return false;
  return true;
}

function hex(b) {
  return Array.from(b, (x) => x.toString(16).padStart(2, "0")).join("");
}

function fromHex(h) {
  return Uint8Array.from(h.match(/../g), (x) => parseInt(x, 16));
}

const B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

function b64enc(b) {
  let s = "";
  for (let i = 0; i < b.length; i += 3) {
    const n = (b[i] << 16) | ((b[i + 1] ?? 0) << 8) | (b[i + 2] ?? 0);
    s += B64[n >> 18] + B64[(n >> 12) & 63] + (i + 1 < b.length ? B64[(n >> 6) & 63] : "=") + (i + 2 < b.length ? B64[n & 63] : "=");
  }
  return s;
}

// Standard base64 with padding, one spelling per byte string: anything else is refused, never guessed.
function b64dec(s, what) {
  if (typeof s !== "string" || s.length % 4 !== 0 || !/^[A-Za-z0-9+/]*={0,2}$/.test(s)) throw new Refused(`${what} is not standard base64`);
  const out = [];
  for (let i = 0; i < s.length; i += 4) {
    const c = [...s.slice(i, i + 4)].map((ch) => (ch === "=" ? 0 : B64.indexOf(ch)));
    const n = (c[0] << 18) | (c[1] << 12) | (c[2] << 6) | c[3];
    out.push(n >> 16, (n >> 8) & 255, n & 255);
  }
  const pad = s.endsWith("==") ? 2 : s.endsWith("=") ? 1 : 0;
  const b = Uint8Array.from(out.slice(0, out.length - pad));
  if (b64enc(b) !== s) throw new Refused(`${what} is not standard base64`);
  return b;
}

async function sha256hex(b) {
  return hex(new Uint8Array(await subtle.digest("SHA-256", b)));
}

// ── the chain ──────────────────────────────────────────────────────────────────────────────────

// The one form a genesis hash has inside: 64 lowercase hex, no 0x. One leading "0x" is taken off where
// the value comes in; any other form is refused naming the field. Same rule and words as twoparty.py.
function genesisProblem(g) {
  if (typeof g !== "string") return "is not a string";
  const h = g.startsWith("0x") ? g.slice(2) : g;
  if (/^[0-9a-f]{64}$/.test(h)) return null;
  if (g !== h && /^0[xX]/.test(h)) return "starts with 0x twice; one 0x is taken off, no more";
  if (h.startsWith("0X")) return "starts with 0X, not 0x";
  if (h.length !== 64) return g !== h ? `is ${h.length} characters long after the 0x is taken off, not 64` : `is ${g.length} characters long, not 64`;
  if (/^[0-9a-fA-F]{64}$/.test(h)) return "is written with capital letters";
  return "holds a character that is not a hex digit";
}

// chain.json text -> {chainId, genesis} (genesis in the inside form), or Refused naming the field.
function parseChain(text) {
  const c = strictJson(text, "chain.json");
  if (!c || typeof c !== "object" || Array.isArray(c) || Object.keys(c).sort().join() !== "chain_id,genesis_hash")
    throw new Refused('chain.json: is not a chain.json: an object with "chain_id" and "genesis_hash" only');
  if (typeof c.chain_id !== "string" || !/^[\x21-\x7e]{1,128}$/.test(c.chain_id))
    throw new Refused('chain.json: "chain_id" is not 1 to 128 printable ASCII characters');
  const why = genesisProblem(c.genesis_hash);
  if (why) throw new Refused(`chain.json: "genesis_hash" ${why}; this check reads 64 lowercase hex digits, with or without one leading 0x`);
  return { chainId: c.chain_id, genesis: c.genesis_hash.startsWith("0x") ? c.genesis_hash.slice(2) : c.genesis_hash };
}

function preimage(chain, payloadType, payload) {
  const fields = [utf8(chain.chainId), utf8("0x" + chain.genesis), utf8(payloadType), payload];
  return concat([utf8(DOMAIN + " "), ...fields.flatMap((f) => [utf8(`${f.length} `), f, utf8(" ")])]);
}

// ── strict JSON: no key twice, nothing JSON.parse would quietly take ───────────────────────────────

function strictJson(text, what) {
  if (typeof text !== "string") throw new Refused(`${what}: is not text`);
  // A key given twice is refused: JSON.parse would keep the last one and hide the first.
  let v;
  try { v = JSON.parse(text); } catch { throw new Refused(`${what}: is not JSON`); }
  const seen = [];
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (c === '"') {
      let j = i + 1;
      while (text[j] !== '"') j += text[j] === "\\" ? 2 : 1;
      const s = JSON.parse(text.slice(i, j + 1));
      let k = j + 1;
      while (" \t\r\n".includes(text[k])) k++;
      if (text[k] === ":") {
        const keys = seen[seen.length - 1];
        if (keys.has(s)) throw new Refused(`${what}: holds a key twice`);
        keys.add(s);
      }
      i = j;
    } else if (c === "{" || c === "[") {
      seen.push(new Set());
      if (seen.length > 16) throw new Refused(`${what}: is nested deeper than 16 levels`);
    } else if (c === "}" || c === "]") seen.pop();
  }
  return v;
}

// ── the job record ─────────────────────────────────────────────────────────────────────────────────

function netstrings(fields) {
  return concat(fields.flatMap((f) => [utf8(`${f.length}:`), f, utf8(",")]));
}

function encodeRecord(rec) {
  return netstrings([utf8(JOB_TAG), ...JOB_FIELDS.map((k) => utf8(rec[k]))]);
}

// The same rule, in the same order and words, as twoparty.summary_problem, and not empty.
function summaryProblem(s) {
  if (s.length > 200) return "summary is longer than 200 bytes";
  for (let i = 0; i < s.length; i++) {
    const c = s.charCodeAt(i);
    if (c < 0x20 || c > 0x7e) return `summary holds the byte 0x${c.toString(16).padStart(2, "0")} at offset ${i}, outside printable ASCII (0x20 to 0x7e)`;
  }
  if (s !== s.trim() || s.includes("  ")) return "summary has a leading, trailing or double space";
  if (!s) return "summary is empty";
  return null;
}

function recordProblem(rec) {
  if (!/^tet-ed25519:[0-9a-f]{64}$/.test(rec["op.ed"])) return "op.ed is not tet-ed25519: and 64 lowercase hex";
  if (!/^tet-mldsa44:[0-9a-f]{64}$/.test(rec["op.ml"])) return "op.ml is not tet-mldsa44: and 64 lowercase hex";
  if (!/^[A-Za-z0-9._-]{1,100}$/.test(rec["log.name"]) || /^\.+$/.test(rec["log.name"])) return "log.name is not a plain file name";
  if (!/^[0-9a-f]{64}$/.test(rec["log.sha256"])) return "log.sha256 is not 64 lowercase hex";
  return summaryProblem(rec.summary);
}

// record bytes -> {op.ed, ...}, or Refused. Read as the netstrings it must be, then encoded back and
// compared, so one record has one spelling.
function decodeRecord(b) {
  if (!ArrayBuffer.isView(b)) throw new Refused("record: is not bytes");
  if (b.length > MAX_RECORD) throw new Refused("record: is not a job record (over 4096 bytes)");
  const out = [];
  let i = 0;
  while (i < b.length) {
    const colon = b.indexOf(0x3a, i);
    if (colon < 0 || colon - i > 4 || !/^(0|[1-9][0-9]*)$/.test(ascii(b.subarray(i, colon)))) throw new Refused("record: is not a job record (netstrings)");
    const n = Number(ascii(b.subarray(i, colon)));
    if (colon + 1 + n >= b.length || b[colon + 1 + n] !== 0x2c) throw new Refused("record: is not a job record (netstrings)");
    out.push(b.subarray(colon + 1, colon + 1 + n));
    i = colon + 2 + n;
  }
  if (out.length !== 1 + JOB_FIELDS.length || ascii(out[0]) !== JOB_TAG) throw new Refused(`record: is not a ${JOB_TAG} record`);
  const rec = {};
  JOB_FIELDS.forEach((k, j) => { rec[k] = ascii(out[j + 1]); });
  const why = recordProblem(rec);
  if (why) throw new Refused(`record: ${why}`);
  if (!equalBytes(encodeRecord(rec), b)) throw new Refused("record: is not in its one spelling");
  return rec;
}

// ── envelopes, one half at a time ─────────────────────────────────────────────────────────────────

function envelopeShape(env, what) {
  if (!env || typeof env !== "object" || Array.isArray(env)) throw new Refused(`${what}: is not an envelope`);
  if (Object.keys(env).sort().join() !== "payload,payloadType,signatures,tet") throw new Refused(`${what}: holds other fields than an envelope does`);
  const t = env.tet;
  if (!t || typeof t !== "object" || t.v !== 1 || t.pae !== DOMAIN || typeof t.agent_ed25519_pubkey_hex !== "string" || typeof t.agent_mldsa44_pubkey_b64 !== "string")
    throw new Refused(`${what}: its "tet" part is not a tet agent envelope v1`);
  if (!Array.isArray(env.signatures) || env.signatures.length !== 2 || !env.signatures.every((s) => s && typeof s.keyid === "string" && typeof s.sig === "string"))
    throw new Refused(`${what}: does not hold exactly two signatures`);
}

// One line per half: {ok, keyid, why}. The halves are judged apart, so a valid half never covers for
// a broken one, and the reason names the half.
async function checkHalves(env, payloadType, record, chain, pqc, what) {
  envelopeShape(env, what);
  if (env.payloadType !== payloadType) throw new Refused(`${what}: payload type is ${JSON.stringify(env.payloadType)}, not ${payloadType}`);
  if (!equalBytes(b64dec(env.payload, `${what}: payload`), record)) throw new Refused(`${what}: is over other bytes than this record`);
  const msg = preimage(chain, payloadType, record);
  const ed = env.signatures.filter((s) => s.keyid.startsWith("tet-ed25519:"));
  const ml = env.signatures.filter((s) => s.keyid.startsWith("tet-mldsa44:"));
  const half = { ed: { ok: false, keyid: ed[0]?.keyid ?? "", why: "" }, ml: { ok: false, keyid: ml[0]?.keyid ?? "", why: "" } };

  const edHex = env.tet.agent_ed25519_pubkey_hex;
  if (ed.length !== 1) half.ed.why = "there is not exactly one Ed25519 signature";
  else if (!/^[0-9a-f]{64}$/.test(edHex) || ed[0].keyid !== "tet-ed25519:" + edHex) half.ed.why = "its key id is not the key it names";
  else {
    try {
      const sig = b64dec(ed[0].sig, "Ed25519 signature");
      if (sig.length !== ED_SIG) throw new Refused("the Ed25519 signature is not 64 bytes");
      const key = await subtle.importKey("raw", fromHex(edHex), { name: "Ed25519" }, false, ["verify"]);
      half.ed.ok = await subtle.verify({ name: "Ed25519" }, key, sig, msg);
      if (!half.ed.ok) half.ed.why = "the Ed25519 signature does not verify";
    } catch (e) { half.ed.why = e instanceof Refused ? e.message : "the Ed25519 signature does not verify"; }
  }

  if (ml.length !== 1) half.ml.why = "there is not exactly one ML-DSA-44 signature";
  else {
    try {
      const pk = b64dec(env.tet.agent_mldsa44_pubkey_b64, "ML-DSA-44 key");
      const sig = b64dec(ml[0].sig, "ML-DSA-44 signature");
      if (pk.length !== ML_PUB || sig.length !== ML_SIG) throw new Refused("the ML-DSA-44 key or signature is not the ML-DSA-44 size");
      if (ml[0].keyid !== "tet-mldsa44:" + (await sha256hex(pk))) throw new Refused("its key id is not the key it names");
      half.ml.ok = pqc.verify(env.tet.agent_mldsa44_pubkey_b64, ml[0].sig, msg) === true;
      if (!half.ml.ok) half.ml.why = "the ML-DSA-44 signature does not verify";
    } catch (e) { half.ml.why = e instanceof Refused ? e.message : "the ML-DSA-44 signature does not verify"; }
  }
  return half;
}

// ── the contact's key: 12 words, as tet-cli and the wallet derive them ───────────────────────────

async function wordsChecksumOk(words, list) {
  const idx = words.map((w) => list.indexOf(w));
  if (idx.some((i) => i < 0)) return false;
  const bits = idx.map((i) => i.toString(2).padStart(11, "0")).join("");
  const entropy = Uint8Array.from(bits.slice(0, 128).match(/.{8}/g), (x) => parseInt(x, 2));
  const h = new Uint8Array(await subtle.digest("SHA-256", entropy));
  return bits.slice(128) === h[0].toString(2).padStart(8, "0").slice(0, 4);
}

function newPhrase(list) {
  const entropy = globalThis.crypto.getRandomValues(new Uint8Array(16));
  return subtle.digest("SHA-256", entropy).then((h) => {
    const bits = Array.from(entropy, (x) => x.toString(2).padStart(8, "0")).join("") + new Uint8Array(h)[0].toString(2).padStart(8, "0").slice(0, 4);
    return bits.match(/.{11}/g).map((x) => list[parseInt(x, 2)]).join(" ");
  });
}

// A key from 12 words, or Refused. Ed25519: the first 32 bytes of the BIP-39 seed (no passphrase), as
// tet-core's signing_key_from_mnemonic. ML-DSA-44: from the same words through tet-pqc-wasm. The words
// are not kept in what is returned.
async function keyFromPhrase(text, list, pqc) {
  const phrase = String(text).trim().toLowerCase().split(/\s+/).join(" ");
  const words = phrase.split(" ");
  if (words.length !== 12 || !(await wordsChecksumOk(words, list))) throw new Refused("the key file does not hold 12 words of a valid key");
  const base = await subtle.importKey("raw", utf8(phrase.normalize("NFKD")), "PBKDF2", false, ["deriveBits"]);
  const seed = new Uint8Array(await subtle.deriveBits({ name: "PBKDF2", hash: "SHA-512", salt: utf8("mnemonic"), iterations: 2048 }, base, 512));
  const pkcs8 = concat([fromHex("302e020100300506032b657004220420"), seed.subarray(0, 32)]);
  const priv = await subtle.importKey("pkcs8", pkcs8, { name: "Ed25519" }, true, ["sign"]);
  const jwk = await subtle.exportKey("jwk", priv);
  const edHex = hex(b64dec(jwk.x.replace(/-/g, "+").replace(/_/g, "/") + "=", "Ed25519 key"));
  const ml = pqc.keypair(phrase);
  const mlId = "tet-mldsa44:" + (await sha256hex(b64dec(ml.pubkey_b64, "ML-DSA-44 key")));
  return { priv, edHex, ml, pin: ["tet-ed25519:" + edHex, mlId] };
}

async function signEnvelope(key, payloadType, record, chain, pqc) {
  const msg = preimage(chain, payloadType, record);
  const edSig = new Uint8Array(await subtle.sign({ name: "Ed25519" }, key.priv, msg));
  return {
    payloadType,
    payload: b64enc(record),
    signatures: [{ keyid: key.pin[0], sig: b64enc(edSig) }, { keyid: key.pin[1], sig: pqc.sign(key.ml.keypair_b64, msg) }],
    tet: { v: 1, pae: DOMAIN, agent_ed25519_pubkey_hex: key.edHex, agent_mldsa44_pubkey_b64: key.ml.pubkey_b64 },
  };
}

// ── what the page does ────────────────────────────────────────────────────────────────────────────

// The operator's record and envelope as handed over: {rec, operator: halves}, or Refused. The page shows
// both halves; it signs only when both are valid and name the record's operator.
async function readHandOver(recordBytes, operatorText, chain, pqc) {
  if (operatorText.length > MAX_ENVELOPE) throw new Refused("sig-operator.json: is over 64 KiB");
  const env = strictJson(operatorText, "sig-operator.json");
  if (env && env.format === FORMAT) throw new Refused(`this record is already countersigned by ${env.contact?.signatures?.[0]?.keyid ?? "someone"}; it is not signed twice`);
  const rec = decodeRecord(recordBytes);
  const operator = await checkHalves(env, JOB_TYPE, recordBytes, chain, pqc, "sig-operator.json");
  if (operator.ed.ok && operator.ed.keyid !== rec["op.ed"]) { operator.ed.ok = false; operator.ed.why = `signed by ${operator.ed.keyid}, not the operator the record names`; }
  if (operator.ml.ok && operator.ml.keyid !== rec["op.ml"]) { operator.ml.ok = false; operator.ml.why = `signed by ${operator.ml.keyid}, not the operator the record names`; }
  return { rec, operator, operatorEnv: env };
}

// The countersigned file, as text, or Refused. Signs only a record whose operator signature is valid in
// both halves, with a key that is not the operator's.
// `already` holds the text of every countersigned file found beside the record: if there is one, the
// record is not signed again (one record has one countersign).
async function countersign(recordBytes, operatorText, chain, key, pqc, already = []) {
  if (already.length) {
    let by = "someone";
    try { by = JSON.parse(already[0]).contact.signatures.find((x) => x.keyid.startsWith("tet-ed25519:")).keyid; } catch { /* named as someone */ }
    throw new Refused(`this record is already countersigned by ${by}; it is not signed twice`);
  }
  const h = await readHandOver(recordBytes, operatorText, chain, pqc);
  for (const [n, x] of [["Ed25519", h.operator.ed], ["ML-DSA-44", h.operator.ml]])
    if (!x.ok) throw new Refused(`the operator's ${n} half is not valid (${x.why}); nothing was signed`);
  if (key.pin[0] === h.rec["op.ed"] || key.pin[1] === h.rec["op.ml"]) throw new Refused("this key is the operator's; a countersign is made with another key");
  const contact = await signEnvelope(key, COUNTER_TYPE, recordBytes, chain, pqc);
  return JSON.stringify({ format: FORMAT, record: b64enc(recordBytes), operator: h.operatorEnv, contact }, null, 1) + "\n";
}

// A countersigned file read back: {rec, operator, contact} with each half judged, or Refused.
async function readCountersigned(text, chain, pqc) {
  if (text.length > MAX_FILE) throw new Refused("countersigned file: is over 192 KiB");
  const f = strictJson(text, "countersigned file");
  if (!f || typeof f !== "object" || Array.isArray(f) || Object.keys(f).sort().join() !== "contact,format,operator,record" || f.format !== FORMAT)
    throw new Refused(`countersigned file: is not a ${FORMAT} file: format, record, operator and one contact, nothing else`);
  const record = b64dec(f.record, "countersigned file: record");
  const rec = decodeRecord(record);
  const operator = await checkHalves(f.operator, JOB_TYPE, record, chain, pqc, "operator");
  const contact = await checkHalves(f.contact, COUNTER_TYPE, record, chain, pqc, "contact");
  return { rec, record, operator, contact };
}

// ── the contact's key files, in the formats notebook.py init writes ───────────────────────────────

// device.key: the 12 words and a newline. device.pin: both key ids, one per line (notebook.py PIN_RE).
const keyFileText = (phrase) => phrase + "\n";
const pinText = (key) => `${key.pin[0]}\n${key.pin[1]}\n`;

function parsePin(text, what) {
  const m = typeof text === "string" && /^(tet-ed25519:[0-9a-f]{64})\n(tet-mldsa44:[0-9a-f]{64})\n?$/.exec(text);
  if (!m) throw new Refused(`${what}: is not a pin file: two lines, tet-ed25519:<64 hex> and tet-mldsa44:<64 hex>`);
  return [m[1], m[2]];
}

// JSON with its keys in one order, so two envelopes compare as values, as jobrecord.py compares them.
const canon = (v) => (Array.isArray(v) ? `[${v.map(canon).join()}]` : v && typeof v === "object"
  ? `{${Object.keys(v).sort().map((k) => JSON.stringify(k) + ":" + canon(v[k])).join()}}` : JSON.stringify(v));

// ── checking a finished record, as jobrecord.py check does ────────────────────────────────────────

// x: {countersigned (text), chain, opPin, ctPin (or null), log (bytes or null), record (bytes or null),
// operatorText (or null)}. Returns {ok, lines, problems}; Refused when the countersigned file cannot be
// read at all. ok only when both keys signed this record with both halves, the operator is the pinned
// one, the contact is the pinned one (when a pin is given) and not the operator, and the log is the one
// signed. record.bin and sig-operator.json, when given, must be the copies the countersigned file holds.
async function checkFinished(x, pqc) {
  const f = await readCountersigned(x.countersigned, x.chain, pqc);
  const rec = f.rec, problems = [];
  const halves = (who, h) => [["Ed25519", h.ed], ["ML-DSA-44", h.ml]].forEach(([n, s]) => { if (!s.ok) problems.push(`${who}: ${n} half: ${s.why}`); });
  if (x.record && !equalBytes(x.record, f.record)) problems.push("record.bin: is not the record the countersigned file holds");
  if (x.operatorText != null) {
    let same = false;
    try { same = canon(strictJson(x.operatorText, "sig-operator.json")) === canon(JSON.parse(x.countersigned).operator); } catch { /* not the same */ }
    if (!same) problems.push("sig-operator.json: is not the operator envelope the countersigned file holds");
  }
  if (rec["op.ed"] !== x.opPin[0] || rec["op.ml"] !== x.opPin[1])
    problems.push(`operator: the record names ${rec["op.ed"]} as its operator; this key is not the one in the operator's pin you chose (${x.opPin[0]}): stop, ask them`);
  halves("operator", f.operator);
  if (f.operator.ed.keyid !== rec["op.ed"] || f.operator.ml.keyid !== rec["op.ml"]) problems.push("operator: signed by another key than the operator the record names");
  halves("contact", f.contact);
  const ct = [f.contact.ed.keyid, f.contact.ml.keyid];
  if (x.ctPin && (ct[0] !== x.ctPin[0] || ct[1] !== x.ctPin[1])) problems.push(`contact: signed by ${ct[0]} ${ct[1]}, not the pin you chose as the contact's`);
  if (ct[0] === rec["op.ed"] || ct[1] === rec["op.ml"]) problems.push("contact: the countersign is made with the operator's key");
  let log;
  if (!x.log) {
    problems.push(`log: ${rec["log.name"]} was not chosen; choose it to check it is the one signed`);
    log = `LOG: not checked; the record names ${rec["log.name"]}, SHA-256 ${rec["log.sha256"]}`;
  } else if ((await sha256hex(x.log)) !== rec["log.sha256"]) {
    problems.push(`log: ${rec["log.name"]} is not the one signed: its SHA-256 differs`);
    log = `LOG: ${rec["log.name"]} differs from the one signed`;
  } else log = `LOG: ${rec["log.name"]} is the one signed (SHA-256 ${rec["log.sha256"]})`;
  const side = (h) => (h.ed.ok && h.ml.ok ? "signed, both halves" : "NOT VALID");
  const lines = [
    `CHAIN: ${x.chain.chainId}, genesis 0x${x.chain.genesis}`,
    `RECORD: ${rec.summary}`,
    `OPERATOR: ${side(f.operator)}: ${f.operator.ed.keyid} ${f.operator.ml.keyid}`,
    `CONTACT: ${side(f.contact)}: ${ct[0]} ${ct[1]}`,
    log,
  ];
  return { ok: problems.length === 0, lines, problems };
}

const api = {
  Refused, JOB_TAG, JOB_TYPE, COUNTER_TYPE, FORMAT, JOB_FIELDS, genesisProblem, parseChain, preimage, decodeRecord, encodeRecord,
  checkHalves, keyFromPhrase, newPhrase, signEnvelope, readHandOver, countersign, readCountersigned, sha256hex, b64enc, b64dec, utf8,
  keyFileText, pinText, parsePin, checkFinished,
};
if (typeof module !== "undefined") module.exports = api;
globalThis.Countersign = api;
