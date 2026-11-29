"use strict";
/* The job records page. Every state comes from the console server, which runs jobrecord.py check. */
const TOKEN = document.querySelector('meta[name="console-token"]').content;
const STATE = {
  "countersigned": ["Countersigned by the site", "ok"],
  "ours-only": ["Signed by us only: waiting for the site", "wait"],
  "refused": ["Refused", "bad"],
  "unreadable": ["Cannot be read", "bad"]
};
let rows = [];
const $ = s => document.querySelector(s);
async function api(path){
  try {
    const r = await fetch(path, {method:"POST", headers:{"Content-Type":"application/json","X-Console-Token":TOKEN}, body:"{}"});
    let j = {}; try { j = await r.json(); } catch(e) {}
    return {ok:r.ok, data:j};
  } catch(e) { return {ok:false, data:{error:"tool", detail:"the console did not answer"}}; }
}
function cell(tr, text, cls){ const td = document.createElement("td"); td.textContent = text; if (cls) td.className = cls; tr.appendChild(td); return td; }
function draw(){
  const only = $("#waiting").checked;
  const body = $("#jobs tbody"); body.textContent = "";
  for (const r of rows) {
    if (only && r.state !== "ours-only") continue;
    const tr = document.createElement("tr"); tr.dataset.state = r.state;
    const [label, cls] = STATE[r.state] || ["Cannot be read", "bad"];
    cell(tr, label, "st " + cls);
    cell(tr, r.date || "");
    cell(tr, r.summary || "");
    cell(tr, r.path.join("/"), "mono");
    cell(tr, r.state === "countersigned" ? "Site key " + r.site[0] : r.reasons.join("\n"), "why");
    body.appendChild(tr);
  }
}
async function load(){
  $("#msg").textContent = "Checking every record…";
  const r = await api("/api/jobs");
  if (!r.ok) {
    $("#msg").textContent = r.data.error === "no-notebook"
      ? "Start the console with --notebook and your notebook folder: records are checked against its key ids."
      : "The list could not be made: " + (r.data.detail || r.data.error || "no answer");
    return;
  }
  rows = r.data.rows;
  $("#waitlabel").textContent = `Not yet countersigned (${r.data.waiting})`;
  $("#where").textContent = `Our key ids: ${r.data.pin ? r.data.pin.join("  ") : "not readable"}.`;
  $("#msg").textContent = rows.length === 0 ? "There is no job record here yet. Put the folders the kit made in the records folder, then press Look again."
    : (r.data.total > r.data.max ? `Showing the oldest ${r.data.max} of ${r.data.total} records.` : `${rows.length} records, oldest first.`);
  draw();
}
async function file(){
  $("#file").disabled = true;
  $("#msg").textContent = "Checking each record again, then filing the countersigned ones…";
  const r = await api("/api/jobs/file");
  $("#file").disabled = false;
  const out = $("#filed"); out.hidden = false;
  if (!r.ok) { out.textContent = "Nothing was filed: " + (r.data.detail || r.data.error || "no answer"); return; }
  const lines = r.data.moved.map(m => `moved ${m.from.join("/")} -> ${m.to.join("/")} (${m.files} files, ${m.same ? "every SHA-256 the same" : "A FILE CHANGED"})`);
  out.textContent = lines.length ? lines.join("\n") : "Nothing to file: no countersigned record outside filed/.";
  await load();
}
$("#look").addEventListener("click", load);
$("#waiting").addEventListener("change", draw);
$("#file").addEventListener("click", file);
load();
