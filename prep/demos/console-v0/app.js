"use strict";
/* The console page. Every result comes from the console server, which runs the existing tools.
   The page never sees a key file's contents: the server never reads it. */
const TOKEN = document.querySelector('meta[name="console-token"]').content;
const T = {
en:{foot:"Prototype. Test keys only.",
 steps:["Your key","Add a machine","Give a job","See the record","Hand it over"],
 stepOf:"Step {n} of 5", planned:"planned, not connected yet", details:"Details", back:"Back", next:"Next",
 shown:"Showing the first {n} of {total} folders.",
 s1h:"Make your key", s1h2:"Your key",
 s1p:"No account and no password. Your key is made and kept on this computer. The console knows your key, not your name. You use it to sign: to say “I approve this”.",
 s1b:"Make my key", s1wait:"Making your key and signing in once with it…", s1checking:"Checking your key: signing in with it once…",
 s1done:"This is your key. It stays on this computer. The console signed in with it once, to check that it works. There is no separate sign-in; to leave, close the page.",
 s1back:"Welcome back. This is the key on this computer. The console just signed in with it, to check that it still works. There is no separate sign-in; to leave, close the page.",
 s1keep:"This file is the key. A copy you keep somewhere safe is the only way back if this computer is lost. A guided backup is planned.",
 s1warn:"Anyone who has a copy of the file can sign as you. Do not send it to anyone.",
 s1save:"Save a backup (planned, not connected yet)", s1saved:"A guided backup is planned, not built yet. Nothing was saved. Today, a copy of the key file that you keep somewhere safe is the only way back.",
 last:"Last time here you checked {what} “{name}”: {verdict}.", lastopen:"Open it again", whats:{record:"the record",handover:"the hand-over folder"},
 lost:"Your key file is not in its place ({file}). If you kept a copy, put it back there, then press Check again. A new key would have a different id.", lostnew:"Make a new key",
 s1q:"Your key stays on this computer. The screen shows only its id.",
 s1d:"Made by the sign-in tool (signin.py key new), which writes the file so that only your user can read it (mode 0600) and never replaces one. The console never opens it; the sign-in tool reads it to sign. File: {file} (mode {mode}). Key id: {id}. The short id is the first 8 hex of that id; the mark is drawn from the same hex, for the eye only. Planned: a guided backup, Check my backup, Retire. Technical: the tool makes two key pairs, Ed25519 and ML-DSA-44; the id shown is the Ed25519 one.",
 s1f:{"cannot-save":["Could not save your key here.","Try again"],"exists":["This computer already has your key.","Use this key"],"mode":["Your key file can be read by other users of this computer. Nothing was changed.","Check again"],
  "link":["Your key file is a link to another place. The console uses only the key file kept here. Nothing was changed.","Check again"],"not-file":["Your key file is not a file. Nothing was changed.","Check again"],
  "signin":["Your key was made, but signing in with it did not work.","Try again"],"use":["Signing in with this key file did not work. Nothing was changed.","Check again"],"lost":null},
 s2p:"Adding a machine to this console by a code on its screen. Today a machine's key reaches you as the .pin file beside its record folder.",
 s3p:"A job that you and your customer both sign. Today the record of a finished job comes from the machine, as a record folder.",
 s4h:"See the record", s4p:"Choose a machine's record folder, then check it.", s4b:"Check this record",
 s4none:"There is no record folder here yet. Put the record folder your machine made, with its .pin file beside it, in {records}. Then press Look again.", look:"Look again",
 s4ok:"Each part is exactly what its key signed: the key in the pin file kept next to this folder. Showing which machine a key belongs to is planned. This does not show that the work was done.",
 s4bad:"This record does not check.", s4again:"Choose another record",
 s4q:"Signed, not encrypted: anyone you give it to can read it.",
 s4d:"The check is notebook.py verify, with the pin file {name}.pin next to the folder. Times are the machine's own clock. A check shows which key signed, not who held it; whoever holds the key could have signed a different version.",
 s4f:{"no-pin":["This folder has no pin file next to it.","Choose another record"],"too-many-records":["This folder holds more records than the console checks at once.","Choose another record"],"path":["This folder's name cannot be checked here.","Choose another record"],"tool":["The check could not run.","Try again"],"unreadable":["This folder cannot be read.","Choose another folder"],"timeout":["The check took longer than five minutes and was stopped. A folder with fewer records checks faster.","Choose another record"],"not-record":["The records in this folder are not in a plain folder.","Choose another record"]},
 s5h:"Hand it over", s5p:"Check the folder you give your customer: the logs of two robots that worked one job, and the one record both of them signed.", s5b:"Check the hand-over folder",
 s5none:"There is no hand-over folder here yet. Put the hand-over folder in {records}. Then press Look again.", s5make:"Making the hand-over folder from your own record",
 s5ok:"The two keys named in this folder signed the same record, and the two copies agree.",
 s5bad:"This hand-over does not check. Fix that before you hand it over.", s5again:"Choose another folder",
 s5q:"Your customer can check its signatures on their own computer, with the console's receiver page. It does not yet show who made the folder.",
 s5d:"The check is encounter.py check over the two logs (the tool names them aircraft-A and aircraft-B). The keys to check against travel inside the folder (registry/), so it does not yet show who made it. To give your customer the receiver's page: python3 console.py --receive <folder>.",
 s5f:{"too-big":["This folder is too large to check here (more than 20000 files or 64 MiB).","Choose another folder"],"too-many-records":["These logs hold more records than the console checks at once.","Choose another folder"],"path":["This folder's name cannot be checked here.","Choose another folder"],"not-handover":["This is not a hand-over folder.","Choose another folder"],"tool":["The check could not run.","Try again"],"unreadable":["This folder cannot be read.","Choose another folder"],"timeout":["The check took longer than five minutes and was stopped. A folder with fewer records checks faster.","Choose another folder"],"not-record":["The records in this folder are not in a plain folder.","Choose another folder"]},
 rh:"Check this folder", rp:"You were given the folder “{name}”. The check runs on this computer and changes nothing.", rb:"Check this folder",
 rok:"The two keys named in this folder signed the same record, and its two copies agree.", rbad:"This folder does not check.",
 rwho:"This folder does not yet show who made it: the keys it is checked against travel inside it.",
 scope:"VALID covers only the signed records in this folder; any other file in it is not checked. It does not show that the job was done.",
 rlists:"What this check shows, and what it does not",
 rj:{"countersigned":"Both keys signed this record: the operator's and the site contact's.","ours-only":"Signed by the operator only. The site's contact has not countersigned it yet.","refused":"This record does not check.","unreadable":"This record could not be read."},
 rjfrom:"Where the keys came from, in the checker's own words:", rjnofrom:"The checker printed no line on where the keys came from.",
 rjpins:"The checker is given pin and chain files only when the console is started with --pin-operator, --pin-contact and --chain.",
 rjscope:"This shows that the two keys signed exactly this record, and that the log in the folder is the one signed. It does not show that the work was done, who holds either key, or when anything was signed: the record holds no date.",
 rjtool:"The checker's own answer (jobrecord.py check)",
 rf:{"not-handover":["This is not a hand-over folder.","Check again"],"too-many-records":["These logs hold more records than the console checks at once.","Check again"],"tool":["The check could not run.","Check again"],"unreadable":["This folder cannot be read.","Check again"],"missing":["The folder is no longer there.","Check again"],"path":["This folder cannot be checked here.","Check again"],"too-big":["This folder is too large to check here (more than 20000 files or 64 MiB).","Check again"],"timeout":["The check took longer than five minutes and was stopped. A folder with fewer records checks faster.","Check again"],"not-record":["The records in this folder are not in a plain folder.","Check again"]},
 pick:"Records folder", up:"Up", kinds:{record:"record",handover:"hand-over",folder:"folder"},
 lists:"What this check shows, and what it does not", shows:"Shows", listsBad:"What a pass would show, and what it would not", showsBad:"A pass would show", noshow:"Does not show", reason:"Reason (the tool's words)",
 busy:"Working…", err:"Something went wrong.", keyword:"Your key", keypage:"Your key: {id}. Kept in {file}. The key itself is never shown."
},
ja:{foot:"試作です。テスト用の鍵だけを使います。",
 steps:["あなたの鍵","機械を追加","仕事を渡す","記録を見る","引き渡す"],
 stepOf:"ステップ {n}/5", planned:"予定で、まだつながっていません", details:"くわしく", back:"戻る", next:"次へ",
 shown:"{total} 個のうち、最初の {n} 個のフォルダを表示しています。",
 s1h:"鍵を作る", s1h2:"あなたの鍵",
 s1p:"アカウントもパスワードもいりません。鍵はこのパソコンで作られ、ここに置かれます。コンソールが知るのは鍵で、名前ではありません。この鍵で署名します。署名は「これを承認します」という印です。",
 s1b:"鍵を作る", s1wait:"鍵を作り、その鍵で一度サインインしています…", s1checking:"鍵を確かめています。この鍵で一度サインインしています…",
 s1done:"これがあなたの鍵です。このパソコンに残ります。使えるか、コンソールがこの鍵で一度サインインして確かめました。別のサインインはありません。終わるときはページを閉じます。",
 s1back:"おかえりなさい。これがこのパソコンにある鍵です。まだ使えるか、コンソールがいまこの鍵でサインインして確かめました。別のサインインはありません。終わるときはページを閉じます。",
 s1keep:"このファイルが鍵そのものです。このパソコンをなくしたとき、元に戻せるのは、安全な場所に置いた写しだけです。案内つきの控えは予定です。",
 s1warn:"ファイルの写しを持つ人は、あなたとして署名できます。だれにも送らないでください。",
 s1save:"控えを保存(予定で、まだつながっていません)", s1saved:"案内つきの控えは予定で、まだできていません。何も保存していません。今は、安全な場所に置いた鍵のファイルの写しだけが、元に戻す方法です。",
 last:"前回ここでは、{what}「{name}」を確かめました: {verdict}。", lastopen:"もう一度開く", whats:{record:"記録",handover:"引き渡しフォルダ"},
 lost:"鍵のファイルが元の場所({file})にありません。写しがあれば、そこに戻してから「もう一度確かめる」を押してください。新しい鍵を作ると、番号が変わります。", lostnew:"新しい鍵を作る",
 s1q:"鍵はこのパソコンに残ります。画面に出るのは番号だけです。",
 s1d:"サインインのツール(signin.py key new)が作ります。ファイルはあなたのユーザーだけが読める形(モード 0600)で書かれ、上書きされません。コンソールはこのファイルを開きません。署名のときはサインインのツールが読みます。ファイル: {file}(モード {mode})。鍵の番号: {id}。短い番号はその番号の最初の16進8桁で、図柄も同じ番号から描きます(目で見るためだけ)。予定: 案内つきの控え、控えの確認、鍵の廃止。技術: ツールは鍵の組を2つ(Ed25519 と ML-DSA-44)作ります。表示している番号は Ed25519 のものです。",
 s1f:{"cannot-save":["ここには鍵を保存できませんでした。","もう一度"],"exists":["このパソコンには、あなたの鍵がもうあります。","この鍵を使う"],"mode":["鍵のファイルを、このパソコンの他の利用者が読めます。何も変えていません。","もう一度確かめる"],
  "link":["鍵のファイルが、別の場所へのリンクになっています。コンソールは、ここに置いた鍵のファイルだけを使います。何も変えていません。","もう一度確かめる"],"not-file":["鍵のファイルが、ファイルではありません。何も変えていません。","もう一度確かめる"],
  "signin":["鍵はできましたが、その鍵でのサインインがうまくいきませんでした。","もう一度"],"use":["この鍵のファイルでのサインインがうまくいきませんでした。何も変えていません。","もう一度確かめる"],"lost":null},
 s2p:"機械の画面のコードで、このコンソールに機械を追加します。今は、機械の鍵は記録のフォルダの隣の .pin ファイルとして届きます。",
 s3p:"あなたとお客さまの両方が署名する仕事です。今は、終わった仕事の記録は、機械から記録のフォルダとして届きます。",
 s4h:"記録を見る", s4p:"機械の記録のフォルダを選んで、確かめます。", s4b:"この記録を確かめる",
 s4none:"ここには、まだ記録のフォルダがありません。機械が作った記録のフォルダを、隣の .pin ファイルといっしょに {records} に置いてください。それから「もう一度見る」を押します。", look:"もう一度見る",
 s4ok:"どの部分も、その鍵が署名したとおりです。鍵は、このフォルダの隣に置いたピンのファイルの鍵です。鍵がどの機械のものかを示すのは予定です。仕事が本当に行われたことまでは示しません。",
 s4bad:"この記録は確認が通りません。", s4again:"別の記録を選ぶ",
 s4q:"署名はしてありますが、暗号化はしていません。渡した相手は読むことができます。",
 s4d:"確認には notebook.py verify を使い、フォルダの隣のピンのファイル {name}.pin と照らします。時刻は機械の時計です。確認で分かるのはどの鍵が署名したかで、誰が持っていたかではありません。鍵を持つ人なら、別の版に署名することもできました。",
 s4f:{"no-pin":["このフォルダの隣にピンのファイルがありません。","別の記録を選ぶ"],"too-many-records":["このフォルダの記録は、コンソールが一度に確かめる数より多いです。","別の記録を選ぶ"],"path":["このフォルダの名前は、ここでは確かめられません。","別の記録を選ぶ"],"tool":["確認を実行できませんでした。","もう一度"],"unreadable":["このフォルダは読めません。","別のフォルダを選ぶ"],"timeout":["確認が5分を超えたので止めました。記録の少ないフォルダなら早く終わります。","別の記録を選ぶ"],"not-record":["このフォルダの記録は、普通のフォルダに入っていません。","別の記録を選ぶ"]},
 s5h:"引き渡す", s5p:"お客さまに渡すフォルダを確かめます。1つの仕事をした2台のロボットのログと、その2台が両方署名した1つの記録です。", s5b:"引き渡しフォルダを確かめる",
 s5none:"ここには、まだ引き渡しフォルダがありません。引き渡しフォルダを {records} に置いてください。それから「もう一度見る」を押します。", s5make:"自分の記録から引き渡しフォルダを作る",
 s5ok:"このフォルダにある2つの鍵が同じ記録に署名し、2つの写しが一致します。",
 s5bad:"この引き渡しは確認が通りません。渡す前に直してください。", s5again:"別のフォルダを選ぶ",
 s5q:"お客さまは自分のパソコンで、コンソールの受け取り用ページを使って署名を確かめられます。誰がフォルダを作ったかは、まだ示せません。",
 s5d:"確認には encounter.py check を2つのログに使います(ツールはそれぞれを aircraft-A、aircraft-B と呼びます)。確認に使う鍵もフォルダの中(registry/)にあるので、誰が作ったかはまだ示せません。お客さまに受け取り用ページを使ってもらうには: python3 console.py --receive <フォルダ>。",
 s5f:{"too-big":["このフォルダは大きすぎて、ここでは確かめられません(20000 個または 64 MiB を超えています)。","別のフォルダを選ぶ"],"too-many-records":["このログの記録は、コンソールが一度に確かめる数より多いです。","別のフォルダを選ぶ"],"path":["このフォルダの名前は、ここでは確かめられません。","別のフォルダを選ぶ"],"not-handover":["これは引き渡しフォルダではありません。","別のフォルダを選ぶ"],"tool":["確認を実行できませんでした。","もう一度"],"unreadable":["このフォルダは読めません。","別のフォルダを選ぶ"],"timeout":["確認が5分を超えたので止めました。記録の少ないフォルダなら早く終わります。","別のフォルダを選ぶ"],"not-record":["このフォルダの記録は、普通のフォルダに入っていません。","別のフォルダを選ぶ"]},
 rh:"このフォルダを確かめる", rp:"あなたが受け取ったフォルダ「{name}」です。確認はこのパソコンで行い、何も変えません。", rb:"このフォルダを確かめる",
 rok:"このフォルダにある2つの鍵が同じ記録に署名し、その2つの写しが一致します。", rbad:"このフォルダは確認が通りません。",
 rwho:"このフォルダは、誰が作ったかをまだ示せません。確認に使う鍵がフォルダの中にあるからです。",
 scope:"VALID が示すのは、このフォルダの中の署名された記録だけです。ほかのファイルは確かめていません。仕事が本当に行われたことまでは示しません。",
 rlists:"この確認で分かること、分からないこと",
 rj:{"countersigned":"この記録には2つの鍵が署名しています。作業した側の鍵と、現場の担当者の鍵です。","ours-only":"作業した側だけが署名しています。現場の担当者はまだ確認の署名をしていません。","refused":"この記録は確認が通りません。","unreadable":"この記録は読めませんでした。"},
 rjfrom:"鍵がどこから来たか(確認ツールの言葉のまま):", rjnofrom:"確認ツールは、鍵がどこから来たかの行を出していません。",
 rjpins:"確認ツールにピンとチェーンのファイルが渡されるのは、コンソールを --pin-operator、--pin-contact、--chain をつけて始めたときだけです。",
 rjscope:"分かるのは、2つの鍵がこの記録そのものに署名したことと、フォルダの中のログが署名されたログであることです。仕事が本当に行われたこと、それぞれの鍵を誰が持っているか、いつ署名したかは分かりません。記録には日付がありません。",
 rjtool:"確認ツールそのものの答え(jobrecord.py check、英語のまま)",
 rf:{"not-handover":["これは引き渡しフォルダではありません。","もう一度確かめる"],"too-many-records":["このログの記録は、コンソールが一度に確かめる数より多いです。","もう一度確かめる"],"tool":["確認を実行できませんでした。","もう一度確かめる"],"unreadable":["このフォルダは読めません。","もう一度確かめる"],"missing":["フォルダがもうありません。","もう一度確かめる"],"path":["このフォルダはここでは確かめられません。","もう一度確かめる"],"too-big":["このフォルダは大きすぎて、ここでは確かめられません(20000 個または 64 MiB を超えています)。","もう一度確かめる"],"timeout":["確認が5分を超えたので止めました。記録の少ないフォルダなら早く終わります。","もう一度確かめる"],"not-record":["このフォルダの記録は、普通のフォルダに入っていません。","もう一度確かめる"]},
 pick:"記録のフォルダ", up:"上へ", kinds:{record:"記録",handover:"引き渡し",folder:"フォルダ"},
 lists:"この確認で分かること、分からないこと(英語のまま)", shows:"分かること", listsBad:"確認が通れば分かること、通っても分からないこと(英語のまま)", showsBad:"通れば分かること", noshow:"分からないこと", reason:"理由(ツールの言葉)",
 busy:"処理中…", err:"うまくいきませんでした。", keyword:"あなたの鍵", keypage:"あなたの鍵: {id}。{file} に保存。鍵そのものは表示しません。"
}};
const S = {lang: localStorage.getItem("lang") === "ja" ? "ja" : "en", mode:"console", step:0, key:null, keyFile:false, start:"new", lost:null, last:null,
  fail:null, detail:"", busy:false, checking:false, backupTried:false, path:[], folders:[], chosen:null, result:null, folder:""};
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

/* where the user is, kept for a reload of this tab (sessionStorage: this tab only, gone when it closes) */
function savePlace(){
  const f = S.chosen !== null ? S.folders[S.chosen] : null;
  try { sessionStorage.setItem("place", JSON.stringify({step:S.step, path:S.path, chosen:f ? f.name : null})); } catch(e) {}
}
function readPlace(){
  try { const p = JSON.parse(sessionStorage.getItem("place") || "null");
    if (p && Number.isInteger(p.step) && p.step>=0 && p.step<=4 && !PLANNED.includes(p.step) && Array.isArray(p.path) && p.path.every(n=>typeof n==="string")) return p; } catch(e) {}
  return null;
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
const quiet = (q, d) => `<div class="quiet"><span class="seal" aria-hidden="true"></span>${esc(q)}
  <details><summary>${esc(t("details"))}</summary><p>${esc(d)}</p></details></div>`;
function failBox(table){
  if (!S.fail) return "";
  const [msg, act] = table[S.fail] || [t("err"), t("back")];
  return `<div class="fail" role="alert"><p>${esc(msg)}</p>${S.detail?`<details><summary>${esc(t("details"))}</summary><p class="tool">${esc(S.detail)}</p></details>`:""}
    <button class="primary" data-a="fail:${esc(S.fail)}">${esc(act)}</button></div>`;
}
const nav = () => `<div class="row">${S.step>0?`<button class="secondary" data-a="back">${esc(t("back"))}</button>`:""}${S.step<4&&S.step>0?`<button class="link" data-a="next">${esc(t("next"))}</button>`:""}</div>`;
const kicker = () => `<p class="kicker stepof">${esc(t("stepOf",{n:S.step+1}))}</p>`;
const PLANNED = [1, 2];  // steps 2 and 3: not built; shown as planned, never offered as a place to go
const step = (from, by) => { let n = from + by; while (PLANNED.includes(n)) n += by; return Math.min(4, Math.max(0, n)); };
const plannedTag = () => `<span class="tag">${esc(t("planned"))}</span>`;

function picker(){
  const crumbs = [`<button class="link" data-a="cd:0">${esc(t("pick"))}</button>`].concat(
    S.path.map((n,i)=>`<span aria-hidden="true">/</span><button class="link" data-a="cd:${i+1}">${esc(n)}</button>`)).join("");
  const items = S.folders.map((f,i)=>{
    const pressed = S.chosen === i ? "true" : "false";
    return `<li><button data-a="pick:${i}" aria-pressed="${pressed}"><span class="mono">${esc(f.name)}</span><span class="kind">${esc(t("kinds")[f.kind]||f.kind)}</span></button></li>`;
  }).join("");
  const cut = S.total > S.folders.length ? `<p class="kicker">${esc(t("shown",{n:S.folders.length,total:S.total}))}</p>` : "";
  return `<div class="crumbs">${crumbs}</div>${cut}${items?`<ul class="pick" aria-label="${esc(t("pick"))}">${items}</ul>`:""}`;
}
/* the tool's own Shows / Does not show lists and its full output: one tap down, closed on first view */
function lists(r, title){
  const li = a => a.map(x=>`<li>${esc(x)}</li>`).join(""), pass = r.verdict === "VALID";  // "shows" only when the checker said so
  return `<details class="lists"><summary>${esc(pass ? title || t("lists") : t("listsBad"))}</summary>
    <h2>${esc(t(pass ? "shows" : "showsBad"))}</h2><ul>${li(r.shows)}</ul><h2>${esc(t("noshow"))}</h2><ul>${li(r.does_not_show)}</ul>
    <p class="tool">${esc(r.lines.join("\n"))}</p></details>`;
}
function result(okKey, badKey, againKey){
  const r = S.result;
  if (!r) return "";
  if (r.verdict === "VALID")
    return `<div class="okbox" role="status"><span class="verdict">VALID</span> — ${esc(t(okKey))}</div>${lists(r)}`;
  return `<div class="fail" role="alert"><p><span class="verdict">INVALID</span> — ${esc(t(badKey))}</p>
    <p>${esc(t("reason"))}: <span class="tool">${esc(r.problems[0] || "")}</span></p>
    <button class="primary" data-a="again">${esc(t(againKey))}</button></div>${lists(r)}`;
}

/* the receiver's page: one folder, one check, nothing else */
function renderReceive(){
  $("#keychip").hidden = true; $("nav").hidden = true; document.body.classList.add("receive");
  let h = `<h1>${esc(t("rh"))}</h1><p>${esc(t("rp",{name:S.folder}))}</p>`;
  if (S.busy) h += `<div class="waitbox" role="status">${esc(t("busy"))}</div>`;
  else if (S.fail) h += failBox(t("rf"));
  else if (!S.result) h += `<button class="primary" data-a="rcheck">${esc(t("rb"))}</button>`;
  else if (S.result.kind === "job") {
    const r = S.result, ok = r.state === "countersigned";
    h += `<div class="${ok ? "okbox" : "fail"}" role="${ok ? "status" : "alert"}" data-state="${esc(r.state)}"><p>${esc((t("rj")[r.state]) || t("rj").unreadable)}</p>`
      + (r.reasons.length ? `<p>${esc(t("reason"))}: <span class="tool">${esc(r.reasons.join("\n"))}</span></p>` : "") + `</div>`;
    h += `<p class="warn" data-from>${esc(t((r.from || []).length ? "rjfrom" : "rjnofrom"))} <span class="tool">${esc((r.from || []).join("\n"))}</span></p>`
      + `<p class="quiet">${esc(t("rjpins"))}</p>`;
    if (ok) h += `<p class="warn" data-scope>${esc(t("rjscope"))}</p>`;  // what the record shows: only when the checker said so
    h += `<details class="lists"><summary>${esc(t("rjtool"))}</summary><p class="tool">${esc((r.lines || []).join("\n"))}</p></details>`;
    $("#card").innerHTML = h; return;
  }
  else {
    const r = S.result;
    h += r.verdict === "VALID"
      ? `<div class="okbox" role="status"><span class="verdict">VALID</span> — ${esc(t("rok"))}</div>`
      : `<div class="fail" role="alert"><p><span class="verdict">INVALID</span> — ${esc(t("rbad"))}</p><p>${esc(t("reason"))}: <span class="tool">${esc(r.problems[0] || "")}</span></p></div>`;
    h += lists(r, t("rlists"));
  }
  h += `<p class="warn" data-who>${esc(t("rwho"))}</p>`;
  if (S.result && S.result.verdict === "VALID") h += `<p class="warn" data-scope>${esc(t("scope"))}</p>`;
  $("#card").innerHTML = h;
}

function render(){
  document.documentElement.lang = S.lang;
  document.querySelectorAll("[data-t]").forEach(e => e.textContent = t(e.dataset.t));
  $("#lang").textContent = S.lang === "en" ? "日本語" : "English";
  if (S.mode === "receive") return renderReceive();
  $("#bar").innerHTML = t("steps").map((s,i)=>`<li class="${PLANNED.includes(i)?"planned":i<=S.step?"on":""}"><span>${esc(s)}</span></li>`).join("");
  $("#side").innerHTML = t("steps").map((s,i)=> PLANNED.includes(i)
    ? `<li class="planned" aria-disabled="true"><span><b>${i+1}</b> ${esc(s)}</span>${plannedTag()}</li>`
    : `<li class="${i===S.step?"on":i<S.step?"done":""}"><button class="link" data-a="go:${i}" ${i===S.step?'aria-current="step"':""}><b>${i+1}</b> ${esc(s)}</button></li>`).join("");
  if (S.key){ $("#keychip").hidden=false; $("#chipmark").innerHTML=mark(S.key.hex,22); $("#chipid").textContent=S.key.short; }
  else $("#keychip").hidden = true;
  let h = "";
  const busy = S.busy ? `<div class="waitbox" role="status">${esc(S.step===0?(S.checking?t("s1checking"):t("s1wait")):t("busy"))}</div>` : "";
  if (S.step===0){
    const day2 = S.start === "existing" || S.start === "lost";
    h = kicker() + `<h1>${esc(t(day2 ? "s1h2" : "s1h"))}</h1>` + (day2 ? "" : `<p>${esc(t("s1p"))}</p>`) + busy;
    if (S.fail === "lost") {
      h += `<div class="fail" role="alert"><p>${esc(t("lost",{file:S.lost||""}))}</p><button class="primary" data-a="recheck">${esc(t("s1f").use[1])}</button>
        <button class="secondary" data-a="makekey">${esc(t("lostnew"))}</button></div>`;
    }
    else if (S.fail) h += failBox(t("s1f"));
    else if (S.busy) {}
    else if (!S.key) h += `<button class="primary" data-a="makekey">${esc(t("s1b"))}</button>`;
    else {
      h += `<div class="idline">${mark(S.key.hex,44)}<span class="mono" data-keyid>${esc(S.key.short)}</span></div><p>${esc(t(day2 ? "s1back" : "s1done"))}</p>`;
      if (day2 && S.last) h += `<p data-last>${esc(t("last",{what:t("whats")[S.last.what], name:S.last.path[S.last.path.length-1], verdict:S.last.verdict}))}</p>`;
      h += `<p class="warn">${esc(t("s1keep"))} ${esc(t("s1warn"))}</p>`;
      if (S.backupTried) h += `<div class="notyet" role="status">${esc(t("s1saved"))}</div>`;
      h += `<div class="notyet" data-planned>${[1,2].map(i=>`<p><b>${esc(t("steps")[i])}</b>${plannedTag()} ${esc(t(i===1?"s2p":"s3p"))}</p>`).join("")}</div>`;
      h += `<button class="primary" data-a="next">${esc(t("next"))}</button>`;
      if (day2 && S.last) h += `<button class="secondary" data-a="openlast">${esc(t("lastopen"))}</button> `;
      if (!S.backupTried) h += `<button class="secondary" data-a="backup">${esc(t("s1save"))}</button>`;
    }
    h += quiet(t("s1q"), t("s1d", S.key ? {id:S.key.id, file:S.key.file, mode:S.key.mode} : {id:"—", file:"—", mode:"—"}));
  } else if (S.step===3 || S.step===4){
    const four = S.step===3, want = four ? "record" : "handover", p = four ? "s4" : "s5";
    h = kicker() + `<h1>${esc(t(p+"h"))}</h1><p>${esc(t(p+"p"))}</p>` + picker() + busy;
    const any = S.folders.some(f=>f.kind===want), chosen = S.chosen!==null ? S.folders[S.chosen] : null;
    if (S.fail) h += failBox(t(p+"f"));
    else if (S.result) h += result(p+"ok", p+"bad", p+"again") + (four || S.result.verdict !== "VALID" ? "" : `<p class="warn" data-scope>${esc(t("scope"))}</p>`);
    else if (S.busy) {}
    else if (chosen && chosen.kind===want) h += `<button class="primary" data-a="check">${esc(t(p+"b"))}</button>`;
    else if (!any) h += `<p data-put>${esc(t(p+"none",{records:S.records}))}</p><button class="primary" data-a="look">${esc(t("look"))}</button>`;
    if (!four) h += `<p class="kicker">${esc(t("s5make"))}${plannedTag()}</p>`;
    h += nav() + quiet(t(p+"q"), t(p+"d", {name: chosen ? chosen.name : "<folder>"}));
  }
  $("#card").innerHTML = h;
}
function focusTop(){ const x=$("#card h1"); if(x){ x.tabIndex=-1; x.focus(); } }
async function go(step, path=[], chosenName=null){
  if (PLANNED.includes(step)) return;  // a planned step is not a place to go, from any caller
  Object.assign(S, {step, fail:null, detail:"", result:null, chosen:null, path});
  if (step>=3){ await list(); if (chosenName!==null){ const i = S.folders.findIndex(f=>f.name===chosenName); if (i>=0) S.chosen = i; } }
  savePlace(); render(); focusTop();
}
async function list(){
  const r = await api("/api/folders", {path:S.path});
  if (!r.ok && S.path.length) { S.path = []; return list(); }  // a place that is gone: start at the top
  S.folders = r.ok ? r.data.folders : []; S.total = r.ok ? r.data.total : 0;
  S.chosen = null; S.result = null;
  const want = S.step===3 ? "record" : "handover";
  const hits = S.folders.map((f,i)=>[f,i]).filter(([f])=>f.kind===want);
  if (hits.length===1) S.chosen = hits[0][1];
}
async function loadState(){
  const r = await api("/api/state");
  if (!r.ok) return;
  S.mode = r.data.mode || "console";
  if (S.mode === "receive") { S.folder = r.data.folder; return; }
  S.records = r.data.records;
  S.key = r.data.key; S.keyFile = r.data.key_file_present; S.start = r.data.start; S.lost = r.data.lost; S.last = r.data.last;
  S.fail = null; S.detail = "";
  if (S.start === "lost") S.fail = "lost";
  else if (r.data.key_problem) { S.fail = r.data.key_problem; S.key = null; }
  else if (!r.data.known && S.keyFile) S.fail = "exists";
}
/* a second start: sign in once with the key that is there (the sign-in tool reads it; nothing is made) */
async function useKey(){
  S.busy = true; S.checking = true; render();
  const r = await api("/api/key/use");
  S.busy = false; S.checking = false;
  if (r.ok) { S.key = r.data.key; S.fail = null; S.detail = ""; }
  else { S.key = null; S.fail = r.data.error === "signin" ? "use" : (r.data.error || "use"); S.detail = r.data.detail || ""; }
}
async function keyCall(path){
  S.busy = true; S.fail = null; render();
  const r = await api(path);
  S.busy = false;
  if (r.ok) { S.key = r.data.key; S.fail = null; S.detail = ""; S.start = path.endsWith("/use") ? "existing" : "made"; S.lost = null; }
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
async function rcheck(){
  S.busy = true; S.fail = null; S.result = null; render();
  const r = await api("/api/receive/check");
  S.busy = false;
  if (r.ok) S.result = r.data; else { S.fail = r.data.error || "tool"; S.detail = r.data.detail || ""; }
  render(); const b = $(".fail button, .okbox, .fail"); if (b) { if (!b.matches("button")) b.tabIndex = -1; b.focus(); }
}
document.addEventListener("click", async e => {
  const b = e.target.closest("[data-a]"); if (!b || S.busy) return;
  const a = b.dataset.a;
  if (a==="rcheck") await rcheck();
  else if (S.mode==="receive") { if (a.startsWith("fail:")) { S.fail=null; S.detail=""; S.result=null; render(); } }
  else if (a==="makekey") await keyCall("/api/key/new");
  else if (a==="fail:exists" || a==="fail:signin" && S.keyFile) await keyCall("/api/key/use");
  else if (a==="recheck" || a==="fail:use" || a==="fail:mode" || a==="fail:link" || a==="fail:not-file") { await loadState(); if (!S.fail && !S.key && S.start==="existing") await useKey(); render(); focusTop(); }
  else if (a==="fail:signin" || a==="fail:cannot-save") { S.fail=null; S.detail=""; await loadState(); render(); }
  else if (a==="backup") { S.backupTried = true; render(); }
  else if (a==="openlast" && S.last) await go(S.last.what==="record" ? 3 : 4, S.last.path.slice(0,-1), S.last.path[S.last.path.length-1]);
  else if (a==="next") await go(step(S.step, 1));
  else if (a==="back") await go(step(S.step, -1));
  else if (a.startsWith("go:")) await go(+a.slice(3));
  else if (a==="look") { S.fail=null; await list(); savePlace(); render(); }
  else if (a.startsWith("cd:")) { S.path = S.path.slice(0, +a.slice(3)); S.fail=null; await list(); savePlace(); render(); }
  else if (a.startsWith("pick:")) {
    const i = +a.slice(5), f = S.folders[i], want = S.step===3 ? "record" : "handover";
    S.fail = null; S.result = null;
    if (f.kind===want) S.chosen = i; else { S.path = S.path.concat([f.name]); await list(); }
    savePlace(); render();
  }
  else if (a==="check") await check();
  else if (a==="again" || a.startsWith("fail:")) { S.fail=null; S.detail=""; S.result=null; S.chosen=null; savePlace(); render(); }
});
$("#lang").addEventListener("click", ()=>{ S.lang = S.lang==="en"?"ja":"en"; localStorage.setItem("lang", S.lang); render(); });
$("#theme").addEventListener("click", ()=>{ const r=document.documentElement, dark = r.dataset.theme ? r.dataset.theme==="dark" : matchMedia("(prefers-color-scheme: dark)").matches; r.dataset.theme = dark?"light":"dark"; });
$("#keychip").addEventListener("click", ()=>{ const c=$("#card"), o=c.querySelector(".keybox"); if(o){o.remove();return;}
  c.insertAdjacentHTML("afterbegin", `<div class="idline keybox" role="status">${mark(S.key.hex,44)}<span>${esc(t("keypage",{id:S.key.short, file:S.key.file}))}</span></div>`); });
(async () => {
  await loadState();
  if (S.mode === "receive") return render();
  // A key that is there is shown as yours only after a sign-in with it worked in this start (the server
  // says so); a reload of this tab keeps its place.
  if (S.start === "existing" && !S.key && !S.fail) await useKey();
  const place = readPlace();
  if (place && S.key && !S.fail && place.step > 0) return go(place.step, place.path, place.chosen);
  render();
})();
