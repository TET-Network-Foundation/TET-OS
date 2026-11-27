"use strict";
/* The console page. Every result comes from the console server, which runs the existing tools.
   The page never sees a key file's contents: the server never reads it. */
const TOKEN = document.querySelector('meta[name="console-token"]').content;
const T = {
en:{foot:"Prototype. Test keys only.",
 steps:["Your key","Add a machine","Give a job","See the record","Hand it over"],
 stepOf:"Step {n} of 5", planned:"planned", details:"Details", back:"Back", next:"Next", skip:"Skip for now",
 notyet:"Not connected yet: this step is being built. Nothing was saved or sent.", off:"Not connected yet: this step is being built.",
 practice:"This is a practice folder. Simulated machines made it here, with throwaway keys. It is not your machine's record.", shown:"Showing the first {n} of {total} folders.",
 s1h:"Make your key", s1p:"Your account is a key on this computer. No name, no password. You use it to sign: to say “I approve this”.",
 s1b:"Make my key", s1wait:"Making your key and signing in once with it…",
 s1done:"This is your key. The console used it once, to check that it works.",
 s1warn:"Anyone who has this file can sign as you. Keep it like a house key.", s1save:"Save a backup",
 s1q:"Kept in one file only you can read. The screen shows only its id.",
 s1d:"Made by the sign-in tool (signin.py key new), which writes the file with mode 0600 and never replaces one. The console never opens it; the sign-in tool reads it to sign. Key id: {id}. File: {file} (mode {mode}). The short id is the first 8 hex of the Ed25519 key id; the mark is drawn from the same hex, for the eye only. The tool makes an ML-DSA-44 half too; its id is not shown here yet. Planned: Save a backup, Check my backup, Retire.",
 s1f:{"cannot-save":["Could not save your key here.","Try again"],"exists":["This computer already has your key.","Use this key"],"mode":["Your key file can be read by other users of this computer.","Check again"],"signin":["Your key was made, but signing in with it did not work.","Try again"]},
 s2h:"Add a machine", s2p:"Turn the machine on. Type the code on its screen.", s2l:"Code", s2b:"Add machine",
 s2q:"The machine makes its own key. A code to check it is the one in front of you is planned.",
 s2d:"Pairing by code is being built as its own tool and is not connected to this console. This button sends nothing and saves nothing.",
 s3h:"Give a job", s3p:"Choose the job and who you agreed it with.", s3job:"Job", s3with:"Agreed with", s3b:"Sign and send",
 jobs:["Unload bay 3","Inspect dock door"], parties:["Harbour Logistics","North Pier Storage"],
 s3q:"You and the other side both sign this job.",
 s3d:"Jobs signed by both sides are being built in the operator kit and are not connected to this console. This button signs nothing, sends nothing and saves nothing.",
 s4h:"See the record", s4p:"Choose a machine's record folder, then check it.", s4b:"Check this record",
 s4none:"There is no record in this folder yet.", s4practice:"Make a practice record",
 s4ok:"Checks: every record is signed by the key in the pin file kept next to this folder.",
 s4bad:"This record does not check.", s4again:"Choose another record",
 s4q:"If anything changes, the check shows it. It cannot stop a change.",
 s4d:"The check is notebook.py verify, with the pin file {name}.pin next to the folder. Times are the machine's own clock. A check shows which key signed, not who held it. A practice record is made by a simulated machine with a throwaway key.",
 s4f:{"no-pin":["This folder has no pin file next to it.","Choose another record"],"tool":["The check could not run.","Try again"],"unreadable":["This folder cannot be read.","Choose another folder"]},
 s5h:"Hand it over", s5p:"Check the folder you give the other side: two logs that both keys signed.", s5b:"Check the hand-over folder",
 s5none:"There is no hand-over folder here yet.", s5practice:"Make a practice hand-over", s5make:"Make the hand-over folder from your record",
 s5ok:"Checks: the two keys named in this folder signed the same record, and the two copies agree.",
 s5bad:"This hand-over does not check. Fix that before you hand it over.", s5again:"Choose another folder",
 s5q:"They can check it offline, on their own computer. Checking it against keys they already have from you is planned.",
 s5d:"The check is encounter.py check over the two logs. The keys to check against travel inside the folder (registry/), so it does not yet show who made it. A practice hand-over is two simulated drones meeting; no flight happened.",
 s5f:{"not-handover":["This is not a hand-over folder.","Choose another folder"],"tool":["The check could not run.","Try again"],"unreadable":["This folder cannot be read.","Choose another folder"]},
 pick:"Records folder", up:"Up", kinds:{record:"record",handover:"hand-over",folder:"folder"},
 lists:"What this check shows, and what it does not (the tool's own words)", shows:"Shows", noshow:"Does not show", reason:"Reason (the tool's words)",
 busy:"Working…", err:"Something went wrong.", keyword:"Your key", keypage:"Your key: {id}. Kept in {file}. The secret is never shown."
},
ja:{foot:"試作です。テスト用の鍵だけを使います。",
 steps:["あなたの鍵","機械を追加","仕事を渡す","記録を見る","引き渡す"],
 stepOf:"ステップ {n}/5", planned:"予定", details:"くわしく", back:"戻る", next:"次へ", skip:"あとで",
 notyet:"まだつながっていません。この手順は作っている途中です。何も保存も送信もしていません。", off:"まだつながっていません。この手順は作っている途中です。",
 practice:"これは練習用のフォルダです。模擬の機械が使い捨ての鍵でここで作りました。あなたの機械の記録ではありません。", shown:"{total} 個のうち、最初の {n} 個のフォルダを表示しています。",
 s1h:"鍵を作る", s1p:"アカウントは、このパソコンにある鍵です。名前もパスワードもいりません。この鍵で署名します。署名は「これを承認します」という印です。",
 s1b:"鍵を作る", s1wait:"鍵を作り、その鍵で一度サインインしています…",
 s1done:"これがあなたの鍵です。使えるか、コンソールが一度確かめました。",
 s1warn:"このファイルを持つ人は、あなたとして署名できます。家の鍵と同じように保管してください。", s1save:"控えを保存",
 s1q:"あなただけが読めるファイルに保存。画面に出るのは番号だけです。",
 s1d:"サインインのツール(signin.py key new)が作ります。ファイルはモード 0600 で書かれ、上書きされません。コンソールはこのファイルを開きません。署名のときはサインインのツールが読みます。鍵の番号: {id}。ファイル: {file}(モード {mode})。短い番号は Ed25519 の鍵の番号の最初の16進8桁で、図柄も同じ番号から描きます(目で見るためだけ)。ツールは ML-DSA-44 の鍵も作りますが、その番号はまだここに出ません。予定: 控えの保存、控えの確認、鍵の廃止。",
 s1f:{"cannot-save":["ここには鍵を保存できませんでした。","もう一度"],"exists":["このパソコンには、あなたの鍵がもうあります。","この鍵を使う"],"mode":["鍵のファイルを、このパソコンの他の利用者が読めます。","もう一度確かめる"],"signin":["鍵はできましたが、その鍵でのサインインがうまくいきませんでした。","もう一度"]},
 s2h:"機械を追加", s2p:"機械の電源を入れ、画面のコードを入力してください。", s2l:"コード", s2b:"機械を追加",
 s2q:"機械は自分で鍵を作ります。目の前の機械だとコードで確かめる形は予定です。",
 s2d:"コードでつなぐ仕組みは別のツールとして作っている途中で、このコンソールにはまだつながっていません。このボタンは何も送らず、何も保存しません。",
 s3h:"仕事を渡す", s3p:"仕事と、取り決めた相手を選んでください。", s3job:"仕事", s3with:"取り決める相手", s3b:"署名して送る",
 jobs:["3番ベイの荷下ろし","ドックの扉の点検"], parties:["ハーバー物流","北桟橋倉庫"],
 s3q:"この仕事には、あなたと相手の両方が署名します。",
 s3d:"両者が署名する仕事は、オペレーターキットで作っている途中で、このコンソールにはまだつながっていません。このボタンは何も署名せず、送らず、保存しません。",
 s4h:"記録を見る", s4p:"機械の記録のフォルダを選んで、確かめます。", s4b:"この記録を確かめる",
 s4none:"このフォルダには、まだ記録がありません。", s4practice:"練習用の記録を作る",
 s4ok:"確認の結果: どの記録も、このフォルダの隣に置いたピンのファイルの鍵で署名されています。",
 s4bad:"この記録は確認が通りません。", s4again:"別の記録を選ぶ",
 s4q:"変更があれば、確認で分かります。変更を止めることはできません。",
 s4d:"確認には notebook.py verify を使い、フォルダの隣のピンのファイル {name}.pin と照らします。時刻は機械の時計です。確認で分かるのはどの鍵が署名したかで、誰が持っていたかではありません。練習用の記録は、使い捨ての鍵を持つ模擬の機械が作ります。",
 s4f:{"no-pin":["このフォルダの隣にピンのファイルがありません。","別の記録を選ぶ"],"tool":["確認を実行できませんでした。","もう一度"],"unreadable":["このフォルダは読めません。","別のフォルダを選ぶ"]},
 s5h:"引き渡す", s5p:"相手に渡すフォルダを確かめます。両方の鍵が署名した2つのログです。", s5b:"引き渡しフォルダを確かめる",
 s5none:"ここには、まだ引き渡しフォルダがありません。", s5practice:"練習用の引き渡しを作る", s5make:"自分の記録から引き渡しフォルダを作る",
 s5ok:"確認の結果: このフォルダにある2つの鍵が同じ記録に署名し、2つの写しが一致します。",
 s5bad:"この引き渡しは確認が通りません。渡す前に直してください。", s5again:"別のフォルダを選ぶ",
 s5q:"相手は自分のパソコンで、オフラインで確認できます。あなたから前もって受け取った鍵で確かめる形は予定です。",
 s5d:"確認には encounter.py check を2つのログに使います。確認に使う鍵もフォルダの中(registry/)にあるので、誰が作ったかはまだ示せません。練習用の引き渡しは、模擬のドローン2機が出会った記録で、実際の飛行はありません。",
 s5f:{"not-handover":["これは引き渡しフォルダではありません。","別のフォルダを選ぶ"],"tool":["確認を実行できませんでした。","もう一度"],"unreadable":["このフォルダは読めません。","別のフォルダを選ぶ"]},
 pick:"記録のフォルダ", up:"上へ", kinds:{record:"記録",handover:"引き渡し",folder:"フォルダ"},
 lists:"この確認で分かること、分からないこと(ツールの言葉、英語のまま)", shows:"分かること", noshow:"分からないこと", reason:"理由(ツールの言葉)",
 busy:"処理中…", err:"うまくいきませんでした。", keyword:"あなたの鍵", keypage:"あなたの鍵: {id}。{file} に保存。秘密の部分は表示しません。"
}};
const S = {lang: localStorage.getItem("lang") === "ja" ? "ja" : "en", step:0, key:null, keyFile:false, mode:null, fail:null, detail:"",
  busy:false, backupTried:false, notYet:false, path:[], folders:[], chosen:null, result:null};
const $ = s => document.querySelector(s);
const t = (k, v={}) => { const x = T[S.lang][k]; return typeof x === "string" ? x.replace(/\{(\w+)\}/g,(_,n)=>v[n]??"") : x; };
const esc = s => String(s).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));

async function api(path, body={}){
  let r;
  try { r = await fetch(path, {method:"POST", headers:{"Content-Type":"application/json","X-Console-Token":TOKEN}, body:JSON.stringify(body)}); }
  catch(e) { return {ok:false, status:0, data:{error:"tool", detail:"the console did not answer"}}; }
  let j = {}; try { j = await r.json(); } catch(e) {}
  return {ok:r.ok, status:r.status, data:j};
}

/* drawn mark: a 5x5 mirrored pattern read straight from the key id's hex (looks only; the id is the check) */
function mark(hex, size=28){
  const hue = parseInt(hex.slice(8,11),16) % 360, bits = parseInt(hex.slice(11,15),16);
  let cells = "";
  for (let y=0;y<5;y++) for (let x=0;x<3;x++) if ((bits >> (y*3+x)) & 1) {
    cells += `<rect x="${x}" y="${y}" width="1" height="1"/>`;
    if (x<2) cells += `<rect x="${4-x}" y="${y}" width="1" height="1"/>`;
  }
  return `<svg class="mark" width="${size}" height="${size}" viewBox="-0.5 -0.5 6 6" aria-hidden="true"><g fill="hsl(${hue} 55% 48%)">${cells}</g></svg>`;
}
const quiet = (q, d) => `<div class="quiet"><span class="lock" aria-hidden="true"></span>${esc(q)}
  <details><summary>${esc(t("details"))}</summary><p>${esc(d)}</p></details></div>`;
function failBox(table){
  if (!S.fail) return "";
  const [msg, act] = table[S.fail] || [t("err"), t("back")];
  return `<div class="fail" role="alert"><p>${esc(msg)}</p>${S.detail?`<details><summary>${esc(t("details"))}</summary><p class="tool">${esc(S.detail)}</p></details>`:""}
    <button class="primary" data-a="fail:${esc(S.fail)}">${esc(act)}</button></div>`;
}
const nav = () => `<div class="row">${S.step>0?`<button class="secondary" data-a="back">${esc(t("back"))}</button>`:""}${S.step<4&&(S.step>0||S.key)?`<button class="link" data-a="next">${esc(t("next"))}</button>`:""}</div>`;
const kicker = planned => `<p class="kicker">${esc(t("stepOf",{n:S.step+1}))}${planned?`<span class="tag">${esc(t("planned"))}</span>`:""}</p>`;

function picker(want){
  const crumbs = [`<button class="link" data-a="cd:0">${esc(t("pick"))}</button>`].concat(
    S.path.map((n,i)=>`<span aria-hidden="true">/</span><button class="link" data-a="cd:${i+1}">${esc(n)}</button>`)).join("");
  const items = S.folders.map((f,i)=>{
    const pressed = S.chosen === i ? "true" : "false";
    return `<li><button data-a="pick:${i}" aria-pressed="${pressed}"><span class="mono">${esc(f.name)}</span><span class="kind">${esc(t("kinds")[f.kind]||f.kind)}</span></button></li>`;
  }).join("");
  const cut = S.total > S.folders.length ? `<p class="kicker">${esc(t("shown",{n:S.folders.length,total:S.total}))}</p>` : "";
  return `<div class="crumbs">${crumbs}</div>${cut}${items?`<ul class="pick" aria-label="${esc(t("pick"))}">${items}</ul>`:""}`;
}
function lists(r){
  const li = a => a.map(x=>`<li>${esc(x)}</li>`).join("");
  return `<details class="lists" open><summary>${esc(t("lists"))}</summary>
    <h2>${esc(t("shows"))}</h2><ul>${li(r.shows)}</ul><h2>${esc(t("noshow"))}</h2><ul>${li(r.does_not_show)}</ul>
    <p class="tool">${esc(r.lines.join("\n"))}</p></details>`;
}
function result(okKey, badKey, againKey){
  const r = S.result;
  if (!r) return "";
  const f = S.chosen !== null ? S.folders[S.chosen] : null;
  const practice = f && f.name.startsWith("practice-") ? `<p class="warn">${esc(t("practice"))}</p>` : "";
  if (r.verdict === "VALID")
    return `<div class="okbox" role="status"><span class="verdict">VALID</span> — ${esc(t(okKey))}</div>${practice}${lists(r)}`;
  return `<div class="fail" role="alert"><p><span class="verdict">INVALID</span> — ${esc(t(badKey))}</p>
    <p>${esc(t("reason"))}: <span class="tool">${esc(r.problems[0] || "")}</span></p>
    <button class="primary" data-a="again">${esc(t(againKey))}</button></div>${practice}${lists(r)}`;
}

function render(){
  document.documentElement.lang = S.lang;
  document.querySelectorAll("[data-t]").forEach(e => e.textContent = t(e.dataset.t));
  $("#lang").textContent = S.lang === "en" ? "日本語" : "English";
  $("#bar").innerHTML = t("steps").map((s,i)=>`<li class="${i<=S.step?"on":""}"><span>${esc(s)}</span></li>`).join("");
  $("#side").innerHTML = t("steps").map((s,i)=>`<li class="${i===S.step?"on":i<S.step?"done":""}"><button class="link" data-a="go:${i}" ${i===S.step?'aria-current="step"':""}><b>${i+1}</b> ${esc(s)}</button></li>`).join("");
  if (S.key){ $("#keychip").hidden=false; $("#chipmark").innerHTML=mark(S.key.hex,22); $("#chipid").textContent=S.key.short; }
  else $("#keychip").hidden = true;
  let h = "";
  const busy = S.busy ? `<div class="waitbox" role="status">${esc(S.step===0?t("s1wait"):t("busy"))}</div>` : "";
  if (S.step===0){
    h = kicker(!!S.key) + `<h1>${esc(t("s1h"))}</h1><p>${esc(t("s1p"))}</p>` + busy;
    if (S.fail) h += failBox(t("s1f"));
    else if (S.busy) {}
    else if (!S.key) h += `<button class="primary" data-a="makekey">${esc(t("s1b"))}</button>`;
    else {
      h += `<div class="idline">${mark(S.key.hex,44)}<span class="mono" data-keyid>${esc(S.key.short)}</span></div><p>${esc(t("s1done"))}</p>`;
      h += `<p class="warn">${esc(t("s1warn"))}</p>`;
      h += S.backupTried ? `<div class="notyet" role="status">${esc(t("notyet"))}</div><button class="primary" data-a="next">${esc(t("next"))}</button>`
                         : `<button class="primary" data-a="backup">${esc(t("s1save"))} <span class="tag">${esc(t("planned"))}</span></button>`;
    }
    h += nav() + quiet(t("s1q"), t("s1d", S.key ? {id:S.key.id, file:S.key.file, mode:S.key.mode} : {id:"—", file:"—", mode:"—"}));
  } else if (S.step===1){
    h = kicker(true) + `<h1>${esc(t("s2h"))}</h1><p>${esc(t("s2p"))}</p>
      <label for="code">${esc(t("s2l"))}</label><input id="code" class="code" type="text" maxlength="6" autocomplete="off" spellcheck="false">`;
    h += S.notYet ? `<div class="notyet" role="status">${esc(t("notyet"))}</div>` : `<div class="notyet">${esc(t("off"))}</div><button class="primary" data-a="off:/api/machine/add">${esc(t("s2b"))}</button>`;
    h += nav() + quiet(t("s2q"), t("s2d"));
  } else if (S.step===2){
    const opt = a => a.map((x,i)=>`<option value="${i}">${esc(x)}</option>`).join("");
    h = kicker(true) + `<h1>${esc(t("s3h"))}</h1><p>${esc(t("s3p"))}</p>
      <label for="job">${esc(t("s3job"))}</label><select id="job">${opt(t("jobs"))}</select>
      <label for="with">${esc(t("s3with"))}</label><select id="with">${opt(t("parties"))}</select>`;
    h += S.notYet ? `<div class="notyet" role="status">${esc(t("notyet"))}</div>` : `<div class="notyet">${esc(t("off"))}</div><button class="primary" data-a="off:/api/job/send">${esc(t("s3b"))}</button>`;
    h += nav() + quiet(t("s3q"), t("s3d"));
  } else if (S.step===3 || S.step===4){
    const four = S.step===3, want = four ? "record" : "handover", p = four ? "s4" : "s5";
    h = kicker(true) + `<h1>${esc(t(p+"h"))}</h1><p>${esc(t(p+"p"))}</p>` + picker(want) + busy;
    const any = S.folders.some(f=>f.kind===want), chosen = S.chosen!==null ? S.folders[S.chosen] : null;
    if (S.fail) h += failBox(t(p+"f"));
    else if (S.result) h += result(p+"ok", p+"bad", p+"again");
    else if (S.busy) {}
    else if (chosen && chosen.kind===want) h += `<button class="primary" data-a="check">${esc(t(p+"b"))}</button>`;
    else if (!any) h += `<p>${esc(t(p+"none"))}</p><button class="primary" data-a="practice">${esc(t(p+"practice"))}</button>`;
    if (!four) h += `<p class="kicker">${esc(t("s5make"))}<span class="tag">${esc(t("planned"))}</span></p>`;
    h += nav() + quiet(t(p+"q"), t(p+"d", {name: chosen ? chosen.name : "<folder>"}));
  }
  $("#card").innerHTML = h;
}
function focusTop(){ const x=$("#card h1"); if(x){ x.tabIndex=-1; x.focus(); } }
async function go(step){
  Object.assign(S, {step, fail:null, detail:"", notYet:false, result:null, chosen:null});
  if (step>=3){ S.path=[]; await list(); }
  render(); focusTop();
}
async function list(){
  const r = await api("/api/folders", {path:S.path});
  S.folders = r.ok ? r.data.folders : []; S.total = r.ok ? r.data.total : 0;
  S.chosen = null; S.result = null;
  const want = S.step===3 ? "record" : "handover";
  const hits = S.folders.map((f,i)=>[f,i]).filter(([f])=>f.kind===want);
  if (hits.length===1) S.chosen = hits[0][1];
}
async function loadState(){
  const r = await api("/api/state");
  if (!r.ok) return;
  S.key = r.data.key; S.keyFile = r.data.key_file_present;
  if (S.key && S.key.mode !== "600") { S.fail = "mode"; }
  else if (!S.key && S.keyFile) { S.fail = "exists"; }
}
async function keyCall(path){
  S.busy = true; S.fail = null; render();
  const r = await api(path);
  S.busy = false;
  if (r.ok) { S.key = r.data.key; S.fail = null; S.detail = ""; }
  else { S.fail = r.data.error || "signin"; S.detail = r.data.detail || "";
    const st = await api("/api/state"); if (st.ok) S.keyFile = st.data.key_file_present; }
  render(); focusTop();
}
async function check(){
  const f = S.folders[S.chosen];
  S.busy = true; S.fail = null; S.result = null; render();
  const r = await api(S.step===3 ? "/api/record/check" : "/api/handover/check", {path:S.path.concat([f.name])});
  S.busy = false;
  if (r.ok) S.result = r.data; else { S.fail = r.data.error || "tool"; S.detail = r.data.detail || ""; }
  render(); const b = $(".fail button, .okbox"); if (b) { if (!b.matches("button")) b.tabIndex = -1; b.focus(); }
}
async function practice(){
  S.busy = true; render();
  const r = await api(S.step===3 ? "/api/practice/record" : "/api/practice/handover");
  S.busy = false;
  if (r.ok) { S.path = []; await list(); const i = S.folders.findIndex(f=>f.name===r.data.path[0]); if (i>=0) S.chosen = i; }
  else { S.fail = r.data.error || "tool"; S.detail = r.data.detail || ""; }
  render();
}

document.addEventListener("click", async e => {
  const b = e.target.closest("[data-a]"); if (!b || S.busy) return;
  const a = b.dataset.a;
  if (a==="makekey") await keyCall("/api/key/new");
  else if (a==="fail:exists" || a==="fail:signin" && S.keyFile) await keyCall("/api/key/use");
  else if (a==="fail:signin" || a==="fail:cannot-save") { S.fail=null; S.detail=""; await loadState(); render(); }
  else if (a==="fail:mode") { S.fail=null; await loadState(); render(); }
  else if (a==="backup") { S.backupTried = true; render(); }
  else if (a==="next") await go(Math.min(4, S.step+1));
  else if (a==="back") await go(Math.max(0, S.step-1));
  else if (a.startsWith("go:")) await go(+a.slice(3));
  else if (a.startsWith("off:")) { await api(a.slice(4)); S.notYet = true; render(); }
  else if (a.startsWith("cd:")) { S.path = S.path.slice(0, +a.slice(3)); S.fail=null; await list(); render(); }
  else if (a.startsWith("pick:")) {
    const i = +a.slice(5), f = S.folders[i], want = S.step===3 ? "record" : "handover";
    S.fail = null; S.result = null;
    if (f.kind===want) S.chosen = i; else { S.path = S.path.concat([f.name]); await list(); }
    render();
  }
  else if (a==="check") await check();
  else if (a==="practice") await practice();
  else if (a==="again" || a.startsWith("fail:")) { S.fail=null; S.detail=""; S.result=null; S.chosen=null; render(); }
});
$("#lang").addEventListener("click", ()=>{ S.lang = S.lang==="en"?"ja":"en"; localStorage.setItem("lang", S.lang); render(); });
$("#theme").addEventListener("click", ()=>{ const r=document.documentElement, dark = r.dataset.theme ? r.dataset.theme==="dark" : matchMedia("(prefers-color-scheme: dark)").matches; r.dataset.theme = dark?"light":"dark"; });
$("#keychip").addEventListener("click", ()=>{ const c=$("#card"), o=c.querySelector(".keybox"); if(o){o.remove();return;}
  c.insertAdjacentHTML("afterbegin", `<div class="idline keybox" role="status">${mark(S.key.hex,44)}<span>${esc(t("keypage",{id:S.key.short, file:S.key.file}))}</span></div>`); });
(async () => { await loadState(); render(); })();
