// Project Race Studio: the 制作 page. Project Race 单曲 inside the app: drop the MV and the lyrics, check the
// opening card, make the songs one by one. A finished song can be opened in the subtitle editor at once;
// Make video there has Project Race make it again (see makeVideo in web-editor.js).
"use strict";
(() => {
const { $, escapeHtml, setStatus, warn, info, songs, openSongTab, showTab, app } = window.PK;
const page = $("page-race");
const MAKERS = [["1", "XIAO QING"], ["2", "XIAO JIN"], ["3", "XIAO TIAN"]];
const api = () => window.pywebview && window.pywebview.api;
let since = 0, timer = null, guessId = 0, watching = null, lastSids = "";

page.innerHTML = `
  <div class="rc-drop" id="rc-drop">把 <b>MV</b> 和 <b>歌词 .txt</b>（或改好的 <b>.kas</b>）拖进这个窗口，也可以拖整个歌曲文件夹（几个文件夹 = 一次加入列表）</div>
  <div class="rc-box">
    <h4>1. 文件</h4>
    <div class="rc-grid">
      <label>MV 影片</label><input type="text" id="rc-video" placeholder="拖进来，或按「选择…」"><button id="rc-pick-video">选择…</button>
      <label>歌词 .txt / .kas</label><input type="text" id="rc-lyrics" placeholder="拖进来，或按「选择…」"><button id="rc-pick-lyrics">选择…</button>
      <span></span><span class="rc-kind" id="rc-kind"></span><span><button id="rc-pick-folder" title="选一个或几个歌曲文件夹（里面有 MV 和歌词）">选文件夹…</button>
        <button id="rc-batch" class="primary" title="选一个大文件夹：里面每首歌一个文件夹（MV + 歌词），全部加入列表，一首接一首做">批量…</button></span>
    </div>
  </div>
  <div class="rc-box">
    <h4>2. 抬头文字（自动填好，可以改；几个人用逗号 , 隔开）</h4>
    <div class="rc-card">
      <label>歌星 Singer</label><input type="text" id="rc-singer">
      <label>歌名 Song</label><input type="text" id="rc-song">
      <label>语言</label><input type="text" id="rc-lang">
      <label>作曲 Composer</label><input type="text" id="rc-composer">
      <label>作词 Lyricist</label><input type="text" id="rc-lyricist" style="grid-column: span 3">
    </div>
    <div class="rc-note" id="rc-note"></div>
  </div>
  <div class="rc-box rc-row">
    <span>谁制作：</span>
    ${MAKERS.map(([k, n]) => `<label><input type="radio" name="rc-maker" value="${k}"> ${n}</label>`).join("")}
    <label style="margin-left: 20px"><input type="checkbox" id="rc-cover"> 原 MV 有自己的歌词字幕（模糊掉）</label>
    <span class="grow"></span>
    <button id="rc-add">＋ 加入列表</button>
    <button id="rc-clear">清空表格</button>
    <button id="rc-stop" disabled>■ 停止</button>
    <button id="rc-start" class="primary rc-big">▶ 开始制作</button>
  </div>
  <div class="rc-box">
    <div class="rc-row"><h4 style="margin:0">歌曲列表</h4><span class="grow"></span><button id="rc-clear-done">清除做好的</button></div>
    <table class="rc-list"><thead><tr><th>歌曲</th><th>类型</th><th>状态</th><th>时间</th><th></th></tr></thead><tbody id="rc-rows"></tbody></table>
    <div class="rc-empty" id="rc-empty">列表是空的。把 MV 和歌词拖进来。</div>
  </div>
  <div class="rc-step" id="rc-step"></div>
  <details open><summary class="rc-step">制作记录</summary><pre class="rc-log" id="rc-log"></pre></details>`;

const v = (id) => $(id).value.trim();

// ------------------------------------------------------------------ files in
async function setFiles(video, lyrics) {
  if (video) $("rc-video").value = video;
  if (lyrics) $("rc-lyrics").value = lyrics;
  filesChanged();
}
async function filesChanged() {
  const t = v("rc-lyrics").toLowerCase();
  $("rc-kind").textContent = !t ? "" : t.endsWith(".kas") ? "重做：照你改好的 .kas timing 制作" : t.endsWith(".ass") ? "用改好的 .ass，不自动对 timing" : "新歌：自动对 timing";
  if (!v("rc-video") || !v("rc-lyrics") || !api()) return;
  const id = ++guessId;
  $("rc-note").textContent = "正在找歌星 / 作曲 / 作词…";
  const g = await api().guess(v("rc-video"), v("rc-lyrics"));
  if (id !== guessId) return;
  for (const k of ["singer", "song", "lang", "composer", "lyricist"]) $(`rc-${k}`).value = g[k] || "";
  $("rc-note").textContent = g.note || "";
}
async function takePaths(paths) {
  if (!api() || !paths || !paths.length) return;
  const got = await api().sort_files(paths);
  for (const p of got.problems) warn(p);
  if (got.pairs.length) {
    const n = await api().add_folders(got.pairs, maker(), $("rc-cover").checked);
    setStatus(`加入列表：${n} 首`);
    refresh();
  }
  if (got.video || got.lyrics) setFiles(got.video, got.lyrics);
}
const maker = () => (page.querySelector("input[name=rc-maker]:checked") || {}).value || "1";
$("rc-video").addEventListener("change", filesChanged);
$("rc-lyrics").addEventListener("change", filesChanged);
$("rc-pick-video").onclick = async () => takePaths(await api().pick("video"));
$("rc-pick-lyrics").onclick = async () => takePaths(await api().pick("lyrics"));
$("rc-pick-folder").onclick = async () => takePaths(await api().pick("folder"));
// Batch: one big folder, a folder per song inside it (MV + lyrics .txt), all made one after another
$("rc-batch").onclick = async () => {
  const [folder] = await api().pick("folder");
  if (!folder) return;
  setStatus("正在找歌曲文件夹…");
  const got = await api().scan_batch(folder);
  setStatus("");
  if (!got.pairs.length) return info(`这个文件夹里找不到要做的歌。${got.done.length ? `\n（${got.done.length} 首已经做过）` : ""}${got.missing.length ? `\n缺 MV 或歌词：${got.missing.slice(0, 8).join("、")}` : ""}`);
  const note = [got.done.length ? `已经做过、跳过：${got.done.length} 首` : "", got.missing.length ? `缺 MV 或歌词、跳过：${got.missing.slice(0, 6).join("、")}${got.missing.length > 6 ? "…" : ""}` : ""].filter(Boolean).join("\n");
  if (!(await window.PK.confirmBox(`找到 ${got.pairs.length} 首要做的歌。\n${note}\n\n全部加入列表，现在开始做？（谁制作：${(MAKERS.find(([k]) => k === maker()) || ["", ""])[1]}；做的时候电脑不会睡眠）`))) return;
  setStatus(`正在加入 ${got.pairs.length} 首（每首会上网找作曲 / 作词）…`);
  const n = await api().add_folders(got.pairs, maker(), $("rc-cover").checked);
  await api().start(maker());
  setStatus(`批量：${n} 首加入列表，开始制作。`);
  refresh();
};
// the drop zone shows itself; the files arrive through Python (with their full paths)
for (const name of ["dragenter", "dragover"]) document.addEventListener(name, () => { if (app.tab === "race") $("rc-drop").classList.add("over"); });
for (const name of ["dragleave", "drop"]) document.addEventListener(name, () => $("rc-drop").classList.remove("over"));

function clearForm() {
  for (const k of ["video", "lyrics", "singer", "song", "lang", "composer", "lyricist"]) $(`rc-${k}`).value = "";
  $("rc-note").textContent = $("rc-kind").textContent = "";
}
async function addFromForm(quiet) {
  if (!v("rc-video") && !v("rc-lyrics")) return quiet ? true : (warn("请先放 MV 影片和歌词。"), false);
  const r = await api().add({ video: v("rc-video"), lyrics: v("rc-lyrics"), singer: v("rc-singer"), song: v("rc-song"),
    lang: v("rc-lang"), composer: v("rc-composer"), lyricist: v("rc-lyricist"), maker: maker(), cover: $("rc-cover").checked });
  if (r.error) { warn(r.error); return false; }
  clearForm();
  refresh();
  return true;
}
$("rc-add").onclick = () => addFromForm(false);
$("rc-clear").onclick = clearForm;
$("rc-start").onclick = async () => {
  if (!(await addFromForm(true))) return;
  if (!(await api().start(maker()))) {
    const st = await api().state(since);
    if (!st.jobs.some((j) => j.status === "等待中")) info("列表里没有要做的歌。先把 MV 和歌词拖进来。");
  }
  refresh();
};
$("rc-stop").onclick = async () => { if (await window.PK.confirmBox("停止正在制作的歌？（这首要重新做）")) { await api().stop(); refresh(); } };
$("rc-clear-done").onclick = async () => { await api().clear_done(); refresh(); };

// ------------------------------------------------------------------ the list
async function openInEditor(sid) {
  await songs.load().catch(() => {});
  if (!app.songs.some((row) => row.id === sid)) return warn("PolyKara 的歌曲列表里还没有这首歌。");
  openSongTab(sid);
}
$("rc-rows").addEventListener("click", async (event) => {
  const b = event.target.closest("button");
  if (!b) return;
  const id = Number(b.closest("tr").dataset.id), what = b.dataset.x;
  const st = await api().state(1e12);
  const j = st.jobs.find((x) => x.id === id);
  if (!j) return;
  if (what === "edit") openInEditor(j.sid);
  if (what === "folder") { if (!(await api().open_path(j.out || j.video.replace(/[\\/][^\\/]*$/, "")))) warn("找不到这个文件夹。"); }
  if (what === "check") { if (!(await api().open_path(j.check))) info("这首歌没有 check 文件（还没做好，或是用 .kas 重做的）。"); }
  if (what === "remove") { if (!(await api().remove(id))) info("这首歌正在制作，先按「停止」。"); refresh(); }
});
$("rc-rows").addEventListener("dblclick", async (event) => {
  const tr = event.target.closest("tr");
  if (!tr || event.target.closest("button")) return;
  const st = await api().state(1e12);
  const j = st.jobs.find((x) => x.id === Number(tr.dataset.id));
  if (j && j.sid) openInEditor(j.sid);
});

function draw(st) {
  const rows = st.jobs.slice().reverse();
  $("rc-empty").style.display = rows.length ? "none" : "";
  $("rc-rows").innerHTML = rows.map((j) => {
    const cls = j.tag === "ok" ? "st-ok" : j.tag === "warn" ? "st-warn" : j.tag === "bad" ? "st-bad" : "";
    const done = j.status.startsWith("✔") || j.status.startsWith("⚠");
    return `<tr data-id="${j.id}"><td>${escapeHtml(j.label)}</td><td>${escapeHtml(j.kind)}</td><td class="${cls}">${escapeHtml(j.status)}</td>
      <td>${j.secs ? `${Math.round(j.secs / 60)} 分钟` : ""}</td>
      <td class="act">${done && j.sid ? `<button data-x="edit" class="primary" title="在字幕编辑器里修改（像 SAYATOO）">✏ 修改</button>` : ""}
        <button data-x="folder">文件夹</button>${j.check ? `<button data-x="check">check</button>` : ""}<button data-x="remove" title="从列表删除">✕</button></td></tr>`;
  }).join("");
  $("rc-step").textContent = st.step || "";
  $("rc-start").disabled = st.running;
  $("rc-stop").disabled = !st.running;
  if (st.log.length) {
    const box = $("rc-log"), atEnd = box.scrollTop + box.clientHeight >= box.scrollHeight - 20;
    box.textContent += (box.textContent ? "\n" : "") + st.log.join("\n");
    if (box.textContent.length > 200000) box.textContent = box.textContent.slice(-150000);
    if (atEnd) box.scrollTop = box.scrollHeight;
    if (watching) for (const line of st.log) watching.log(line);
  }
  since = st.next;
  if (!page.querySelector("input[name=rc-maker]:checked")) {
    const r = page.querySelector(`input[name=rc-maker][value="${st.maker}"]`);
    if (r) r.checked = true;
  }
  // songs finished since the last look appear in the Songs list
  const sids = st.jobs.filter((j) => j.sid).map((j) => j.sid).join(",");
  if (sids !== lastSids) { lastSids = sids; songs.load().catch(() => {}); }
  if (watching) {
    const j = st.jobs.find((x) => x.id === watching.job);
    if (j && !["等待中", "制作中…"].includes(j.status)) { watching.log(`Project Race：${j.status}`); setStatus(`重做好了：${j.label} — ${j.status}`); watching = null; }
  }
}
async function refresh() {
  if (!api()) return;
  try { draw(await api().state(since)); } catch (error) { /* the window is closing */ }
}
function loop() {
  clearTimeout(timer);
  refresh().finally(() => { timer = setTimeout(loop, app.tab === "race" || watching ? 1000 : 4000); });
}

window.RaceTab = {
  shown() { refresh(); },
  dropped(paths) { if (app.tab !== "race") showTab("race"); takePaths(paths); },
  watch(job, log) { watching = { job, log }; },
};
// pywebview's bridge arrives a moment after the page
function ready() {
  if (!api()) {
    $("rc-drop").innerHTML = "这一页要在 <b>Project Race Studio</b> 的窗口里用（双击桌面上的 Project Race Studio）。";
    return;
  }
  loop();
}
if (api()) ready(); else { window.addEventListener("pywebviewready", ready); setTimeout(() => { if (!timer) ready(); }, 3000); }
})();
