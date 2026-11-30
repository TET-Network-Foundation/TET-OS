"use strict";
/* The live check. Every state on a row is the console server's answer for that folder's bytes as they were
   read in this pass: a row is set to "checking" the moment its bytes differ from the ones last checked, and
   an answer is shown only if the folder still holds the bytes it was asked about. */
const TOKEN = document.querySelector('meta[name="console-token"]').content;
const EVERY_MS = 2000, MAX_FOLDERS = 50, MAX_FILES = 16, MAX_BYTES = 6 << 20, SKIP = "countersign.html";
const rows = new Map();  // folder name -> {tr, fp (bytes now), checked (bytes of the answer shown)}
let inbox = null, busy = false, gen = 0;
const $ = (id) => document.getElementById(id);

function hex(buf) { return [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join(""); }
function b64(u8) { let s = ""; for (let i = 0; i < u8.length; i += 0x8000) s += String.fromCharCode(...u8.subarray(i, i + 0x8000)); return btoa(s); }

async function readFolder(dir) {
  const files = {}; let n = 0, size = 0; const parts = [];
  const names = [];
  for await (const [name, h] of dir.entries()) if (h.kind === "file" && name !== SKIP) names.push([name, h]);
  names.sort((a, b) => (a[0] < b[0] ? -1 : 1));
  if (names.length > MAX_FILES) return { too: `the folder holds ${names.length} files; at most ${MAX_FILES} are read` };
  for (const [name, h] of names) {
    const u8 = new Uint8Array(await (await h.getFile()).arrayBuffer());
    size += u8.length; n += 1;
    if (size > MAX_BYTES) return { too: `the folder is over ${MAX_BYTES >> 20} MiB` };
    files[name] = b64(u8);
    parts.push(name, "\0", files[name], "\0");
  }
  const fp = hex(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(parts.join(""))));
  return { files, fp };
}

function cell(tr, i, text, cls) { const td = tr.children[i]; td.textContent = text; td.className = cls || ""; }

function row(name) {
  if (!rows.has(name)) {
    const tr = document.createElement("tr");
    for (let i = 0; i < 5; i++) tr.appendChild(document.createElement("td"));
    tr.children[0].textContent = name; tr.dataset.folder = name;
    $("rows").tBodies[0].appendChild(tr);
    rows.set(name, { tr, fp: null, checked: null });
  }
  return rows.get(name);
}

// a side's halves can hold on a row that is waiting, refused or unpinned: only a countersigned row says VALID
function side(s, row) { return s.state === "valid" ? (row === "countersigned" ? "VALID: " : "signature holds: ") + s.why.join("; ") : s.state === "unpinned" ? "signed, key not pinned: " + s.why.join("; ") : s.state === "waiting" ? "waiting for countersign" : s.state === "refused" ? "refused: " + s.why.join("; ") : "not checked"; }
const STATE = { countersigned: "VALID", unpinned: "signatures match; the site's key is not pinned", "ours-only": "waiting for countersign", refused: "refused", unreadable: "cannot be read" };

async function check(name, r, read) {
  cell(r.tr, 1, "checking…"); cell(r.tr, 2, ""); cell(r.tr, 3, ""); cell(r.tr, 4, "");
  r.tr.dataset.state = "checking";
  let ans;
  try {
    const res = await fetch("/api/live/check", { method: "POST", headers: { "Content-Type": "application/json", "X-Console-Token": TOKEN },
      body: JSON.stringify({ files: read.files, label: $("site").value || null }) });
    ans = await res.json();
    if (!res.ok) ans = { state: "unreadable", reasons: [ans.detail || ans.error] };
  } catch (e) { ans = { state: "unreadable", reasons: [String(e)] }; }
  if (r.fp !== read.fp) return;  // the folder changed while it was being checked: the next pass checks the new bytes
  r.checked = read.fp;
  r.tr.dataset.state = ans.state;
  cell(r.tr, 1, STATE[ans.state] || "cannot be read", "state-" + ans.state);
  if (ans.sides) { cell(r.tr, 2, side(ans.sides.operator, ans.state)); cell(r.tr, 3, side(ans.sides.contact, ans.state)); }
  cell(r.tr, 4, (ans.reasons || []).join("\n"));
}

async function pass() {
  if (!inbox || busy) return;
  busy = true;
  const mine = gen;
  try {
    const dirs = [];
    for await (const [name, h] of inbox.entries()) if (h.kind === "directory" && !name.startsWith(".")) dirs.push([name, h]);
    dirs.sort((a, b) => (a[0] < b[0] ? -1 : 1));
    $("msg").textContent = dirs.length > MAX_FOLDERS ? `${MAX_FOLDERS} of ${dirs.length} record folders are checked (at most ${MAX_FOLDERS}).` :
      `${dirs.length} record folders, checked as they arrive.`;
    const seen = new Set();
    for (const [name, h] of dirs.slice(0, MAX_FOLDERS)) {
      if (mine !== gen) return;  // another inbox was chosen during this pass
      seen.add(name);
      const r = row(name);
      let read;
      try { read = await readFolder(h); } catch (e) { read = { too: "the folder could not be read: " + e.name }; }
      if (read.too) { r.fp = r.checked = null; r.tr.dataset.state = "unreadable"; cell(r.tr, 1, "not checked"); cell(r.tr, 2, ""); cell(r.tr, 3, ""); cell(r.tr, 4, read.too); continue; }
      r.fp = read.fp;
      if (r.checked !== read.fp) await check(name, r, read);
    }
    for (const [name, r] of rows) if (!seen.has(name)) { r.tr.remove(); rows.delete(name); }
  } finally { busy = false; }
}

async function watch(handle) {
  gen += 1;
  while (busy) await new Promise((r) => setTimeout(r, 50));
  inbox = handle; $("inbox").textContent = handle.name;
  for (const r of rows.values()) r.tr.remove();
  rows.clear();
  await pass();
}

// the pins the console read when it started; choosing another site checks every folder again under its pin
fetch("/api/live/pins", { method: "POST", headers: { "Content-Type": "application/json", "X-Console-Token": TOKEN }, body: "{}" })
  .then((r) => r.json()).then((j) => {
    for (const p of j.pins || []) {
      const o = document.createElement("option"); o.value = p.label; o.textContent = `${p.label} (key ${p.short})`; $("site").appendChild(o);
      const li = document.createElement("li"); li.textContent = `${p.label}: ${p.short} (the key id's 8 leading characters of 64; whole: ${p.ed})`; $("pins").appendChild(li);
    }
    if (!(j.pins || []).length) $("pins").textContent = "No site key was pinned when the console started: no row can say VALID.";
  });
$("site").addEventListener("change", () => { if (inbox) watch(inbox); });
$("pick").addEventListener("click", async () => {
  if (!window.showDirectoryPicker) { $("msg").textContent = "This browser has no folder picker that can watch a folder. Open the page in a Chromium-based browser."; return; }
  try { await watch(await window.showDirectoryPicker({ mode: "read" })); } catch (e) { if (e.name !== "AbortError") $("msg").textContent = "No folder: " + e.message; }
});
setInterval(pass, EVERY_MS);
window.__liveWatch = watch;  // the page test hands in a real directory handle in place of the picker dialog
