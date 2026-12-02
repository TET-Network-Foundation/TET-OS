"use strict";
/* The job records page. Every state comes from the console server, which runs jobrecord.py check.
   A sentence that is not translated stays English; the checker's own lines are always its own (English). */
const TOKEN = document.querySelector('meta[name="console-token"]').content;
const T = {
en:{brand:"TET · Job records", sheet:"Key sheet", console:"Console", h1:"Job records", look:"Look again", file:"File the countersigned records",
 thState:"State", thDate:"Date", thWhat:"The record's summary", thFolder:"Folder", thWhy:"Why",
 quiet:"Every state is the answer of the record checker (jobrecord.py check), run on this computer now, against your notebook's own two key ids. The console does not read a record itself. The date is the date this computer gives the record file; the record holds no date.",
 filing:"Filing is a convenience of this computer, not part of the record. A record is filed by the site contact's key (or by your own label for that key) and by the month of the date this computer gives its countersigned file. The record holds no place and no date, and a copy or a restore can change a file's date. Records filed before a label was given or changed stay where they are.",
 holderL:"Your firm's name on the key sheet (optional, as you write it; it is printed apart from the key ids and is not signed)",
 agreed:"What was agreed: {s}", claims:"What this file claims: {s}",
 states:{"countersigned":"Countersigned by the site","ours-only":"Signed by us only: waiting for the site","refused":"Refused","unreadable":"Cannot be read"},
 waiting:"Not yet countersigned ({n})", site:"Site key (signed): {key}", label:"Your own label (not signed): {label}", nolabel:"No label of your own",
 name:"Give a label", rename:"Change the label", ask:"Your own label for the site key {key}. It is kept on this computer only, is not signed, and names the folder this site's records are filed in from now on. Leave it empty to remove it.",
 labelBad:"The label was not kept: {why}", labelsBad:"Your labels file cannot be read; labels are not shown and nothing is filed until it is fixed.",
 nonb:"Start the console with --notebook and your notebook folder: records are checked against its key ids.",
 nolist:"The list could not be made: {why}", checking:"Checking every record…", ours:"Our key ids: {pin}.", unread:"not readable",
 none:"There is no job record here yet. Put the folders the kit made in the records folder, then press Look again.",
 oldest:"Showing the oldest {max} of {total} records.", count:"{n} records, oldest first.",
 filing2:"Checking each record again, then filing the countersigned ones…", nofile:"Nothing was filed: {why}",
 moved:"moved {from} -> {to} ({n} files, {same})", same:"every SHA-256 the same", changed:"A FILE CHANGED",
 left:"left {path}: {why}", notReached:"not reached: {n} more records (at most {max} are checked in one press)",
 nothing:"Nothing to file: there is no record outside filed/."},
ja:{brand:"TET · 仕事の記録", sheet:"鍵の紙", console:"コンソール", h1:"仕事の記録", look:"もう一度見る", file:"確認の署名がある記録を整理する",
 thState:"状態", thDate:"日付", thWhat:"記録の要約", thFolder:"フォルダ", thWhy:"理由",
 quiet:"どの状態も、記録の確認ツール(jobrecord.py check)をいまこのパソコンで、あなたのノートの2つの鍵の番号と照らして実行した答えです。コンソール自身は記録を読みません。日付は、このパソコンが記録のファイルにつけている日付です。記録そのものに日付はありません。",
 filing:"整理は、このパソコンでの便宜で、記録の一部ではありません。記録は、現場の担当者の鍵(またはその鍵にあなたがつけた呼び名)と、確認の署名のファイルにこのパソコンがつけている日付の月で分けられます。記録には場所も日付もありません。写しや復元で、ファイルの日付が変わることがあります。呼び名をつける前や変える前に整理した記録は、そのままの場所に残ります。",
 holderL:"鍵の紙に載せる会社名(任意、あなたが書いたとおりに載ります。鍵の番号とは別に印刷され、署名はありません)",
 agreed:"合意した内容: {s}", claims:"このファイルが主張している内容: {s}",
 states:{"countersigned":"現場の確認の署名あり","ours-only":"こちらの署名だけ: 現場の署名待ち","refused":"確認が通りません","unreadable":"読めません"},
 waiting:"まだ確認の署名がない ({n})", site:"現場の鍵(署名されたもの): {key}", label:"あなたがつけた呼び名(署名なし): {label}", nolabel:"呼び名はまだありません",
 name:"呼び名をつける", rename:"呼び名を変える", ask:"現場の鍵 {key} に、あなたがつける呼び名です。このパソコンにだけ保存され、署名はなく、これから先この現場の記録を整理するフォルダの名前になります。空にすると消えます。",
 labelBad:"呼び名は保存されませんでした: {why}", labelsBad:"呼び名のファイルが読めません。直すまで呼び名は表示されず、整理もしません。",
 nonb:"--notebook とあなたのノートのフォルダをつけてコンソールを始めてください。記録はその鍵の番号と照らします。",
 nolist:"一覧を作れませんでした: {why}", checking:"すべての記録を確かめています…", ours:"私たちの鍵の番号: {pin}。", unread:"読めません",
 none:"ここには、まだ仕事の記録がありません。キットが作ったフォルダを記録のフォルダに置いてから、「もう一度見る」を押してください。",
 oldest:"{total} 件のうち、古い順に {max} 件を表示しています。", count:"{n} 件、古い順です。",
 filing2:"記録を一つずつもう一度確かめてから、確認の署名があるものを整理しています…", nofile:"何も整理しませんでした: {why}",
 moved:"移動 {from} -> {to}({n} 個のファイル、{same})", same:"どの SHA-256 も同じ", changed:"変わったファイルがあります",
 left:"残した {path}: {why}", notReached:"届かなかった: ほかに {n} 件(1回で確かめるのは {max} 件まで)",
 nothing:"整理するものはありません。filed/ の外に記録はありません。"}
};
let lang = localStorage.getItem("lang") === "ja" ? "ja" : "en", rows = [], last = null;
const $ = s => document.querySelector(s);
const t = (k, v={}) => { const x = T[lang][k]; return typeof x === "string" ? x.replace(/\{(\w+)\}/g, (_, n) => v[n] ?? "") : x; };
async function api(path, body={}){
  try {
    const r = await fetch(path, {method:"POST", headers:{"Content-Type":"application/json","X-Console-Token":TOKEN}, body:JSON.stringify(body)});
    let j = {}; try { j = await r.json(); } catch(e) {}
    return {ok:r.ok, data:j};
  } catch(e) { return {ok:false, data:{error:"tool", detail:"the console did not answer"}}; }
}
function cell(tr, text, cls){ const td = document.createElement("td"); td.textContent = text; if (cls) td.className = cls; tr.appendChild(td); return td; }
function sheetLink(){
  const name = $("#holder").value.trim();
  $("#sheet").href = `/keysheet?t=${encodeURIComponent(TOKEN)}&lang=${lang}` + (name ? `&name=${encodeURIComponent(name)}` : "");
}
function words(){
  document.documentElement.lang = lang;
  document.querySelectorAll("[data-t]").forEach(e => { if (typeof T[lang][e.dataset.t] === "string") e.textContent = t(e.dataset.t); });
  $("#lang").textContent = lang === "en" ? "日本語" : "English";
  sheetLink();
}
function draw(){
  const only = $("#waiting").checked;
  const body = $("#jobs tbody"); body.textContent = "";
  for (const r of rows) {
    if (only && r.state !== "ours-only") continue;
    const tr = document.createElement("tr"); tr.dataset.state = r.state;
    cell(tr, t("states")[r.state] || t("states").unreadable, "st " + ({"countersigned":"ok","ours-only":"wait"}[r.state] || "bad"));
    cell(tr, r.date || "");
    cell(tr, r.summary ? t(r.state === "countersigned" ? "agreed" : "claims", {s:r.summary}) : "");  // "agreed" only when the checker said so
    cell(tr, r.path.join("/"), "mono");
    const why = cell(tr, r.state === "countersigned" ? "" : r.reasons.join("\n"), "why");
    if (r.state === "countersigned") {
      const k = document.createElement("div"); k.className = "mono"; k.dataset.signed = ""; k.textContent = t("site", {key:r.site[0]}); why.appendChild(k);
      const l = document.createElement("div"); l.className = "ownlabel"; l.dataset.label = r.label || "";
      l.textContent = r.label ? t("label", {label:r.label}) : t("nolabel"); why.appendChild(l);
      const b = document.createElement("button"); b.className = "link"; b.textContent = t(r.label ? "rename" : "name");
      b.addEventListener("click", () => label(r)); why.appendChild(b);
    }
    body.appendChild(tr);
  }
}
async function label(r){
  const v = window.prompt(t("ask", {key:r.site[0]}), r.label || "");
  if (v === null) return;
  const x = await api("/api/labels/set", {key:r.site[0], label:v.trim()});
  if (!x.ok) { $("#msg").textContent = t("labelBad", {why:x.data.detail || x.data.error || ""}); return; }
  await load();
}
function message(){
  if (!last) return;
  if (!last.ok) { $("#msg").textContent = last.data.error === "no-notebook" ? t("nonb") : t("nolist", {why:last.data.detail || last.data.error || "no answer"}); return; }
  const d = last.data;
  $("#waitlabel").textContent = t("waiting", {n:d.waiting});
  $("#where").textContent = t("ours", {pin: d.pin ? d.pin.join("  ") : t("unread")});
  $("#msg").textContent = (d.labels_readable === false ? t("labelsBad") + " " : "") + (rows.length === 0 ? t("none")
    : d.total > d.max ? t("oldest", {max:d.max, total:d.total}) : t("count", {n:rows.length}));
}
async function load(){
  $("#msg").textContent = t("checking");
  last = await api("/api/jobs");
  rows = last.ok ? last.data.rows : [];
  message(); draw();
}
function filingLines(d){  // every record the press saw: moved, left (with why), and how many it did not reach
  const lines = d.moved.map(m => t("moved", {from:m.from.join("/"), to:m.to.join("/"), n:m.files, same:t(m.same ? "same" : "changed")}));
  for (const l of d.left) lines.push(t("left", {path:l.path.join("/"), why:l.why ?? t("states")[l.state] ?? l.state}));
  if (d.not_reached) lines.push(t("notReached", {n:d.not_reached, max:d.max}));
  return lines.length ? lines : [t("nothing")];
}
async function file(){
  $("#file").disabled = true;
  $("#msg").textContent = t("filing2");
  const r = await api("/api/jobs/file");
  $("#file").disabled = false;
  const out = $("#filed"); out.hidden = false;
  if (!r.ok) { out.textContent = t("nofile", {why:r.data.detail || r.data.error || "no answer"}); return; }
  out.textContent = filingLines(r.data).join("\n");
  await load();
}
$("#look").addEventListener("click", load);
$("#waiting").addEventListener("change", draw);
$("#file").addEventListener("click", file);
$("#holder").addEventListener("input", sheetLink);
$("#lang").addEventListener("click", () => { lang = lang === "en" ? "ja" : "en"; localStorage.setItem("lang", lang); words(); message(); draw(); });
words();
load();
