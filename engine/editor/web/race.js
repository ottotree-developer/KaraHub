// SongHub Studio: making songs, at the top of the Songs page (it was a 制作 tab of its own). Songs being made
// are rows of the song list itself (web-app.js songs.fill draws them from songs.jobs). Project Race 单曲 inside the app: drop the MV and the lyrics, check the
// opening card, make the songs one by one. A finished song can be opened in the subtitle editor at once;
// Make video there has Project Race make it again (see makeVideo in web-editor.js).
// Strings go through window.I18N (i18n.js) so this page follows the EN / 中文 switch.
"use strict";
(() => {
const { $, escapeHtml, setStatus, warn, info, songs, openSongTab, showTab, app } = window.PK;
const t = (key, vars) => window.I18N.t(key, vars);
const tstat = (text) => window.I18N.status(text);
const page = $("page-race");
const MAKERS = [["1", "XIAO QING"], ["2", "XIAO JIN"], ["3", "XIAO TIAN"]];
const api = () => window.pywebview && window.pywebview.api;
let since = 0, timer = null, guessId = 0, watching = null, lastSids = "", lastJobs = "";

page.innerHTML = `
  <div class="rc-make" id="rc-make" hidden><div class="rc-make-body">
  <div class="rc-drop" id="rc-drop" data-i18n-html="rc.drop"></div>
  <div class="rc-box">
    <h4 data-i18n="rc.sec1"></h4>
    <div class="rc-grid">
      <label data-i18n="rc.mv"></label><input type="text" id="rc-video" data-i18n-ph="rc.ph"><button id="rc-pick-video" data-i18n="rc.pick"></button>
      <label data-i18n="rc.lyrics"></label><input type="text" id="rc-lyrics" data-i18n-ph="rc.ph"><button id="rc-pick-lyrics" data-i18n="rc.pick"></button>
      <span></span><span class="rc-kind" id="rc-kind"></span><span><button id="rc-pick-folder" data-i18n="rc.pickFolder" data-i18n-title="rc.pickFolder.title"></button>
        <button id="rc-batch" class="primary" data-i18n="rc.batch" data-i18n-title="rc.batch.title"></button></span>
    </div>
  </div>
  <div class="rc-box">
    <h4 data-i18n="rc.sec2"></h4>
    <div class="rc-card">
      <label data-i18n="rc.singer"></label><input type="text" id="rc-singer">
      <label data-i18n="rc.song"></label><input type="text" id="rc-song">
      <label data-i18n="rc.lang"></label><input type="text" id="rc-lang">
      <label data-i18n="rc.composer"></label><input type="text" id="rc-composer">
      <label data-i18n="rc.lyricist"></label><input type="text" id="rc-lyricist" style="grid-column: span 3">
    </div>
    <div class="rc-note" id="rc-note"></div>
  </div>
  <div class="rc-box rc-row">
    <span data-i18n="rc.who"></span>
    ${MAKERS.map(([k, n]) => `<label><input type="radio" name="rc-maker" value="${k}"> ${n}</label>`).join("")}
    <label style="margin-left: 20px"><span data-i18n="rc.vtext"></span>
      <select id="rc-cover">
        <option value="blur" data-i18n="rc.vtextBlur"></option>
        <option value="keep" data-i18n="rc.vtextKeep"></option>
        <option value="remove" data-i18n="rc.vtextRemove"></option>
      </select></label>
    <span class="grow"></span>
    <button id="rc-add" data-i18n="rc.addToList"></button>
    <button id="rc-clear" data-i18n="rc.clearForm"></button>
    <button id="rc-stop" disabled data-i18n="rc.stop"></button>
    <button id="rc-start" class="primary rc-big" data-i18n="rc.start"></button>
  </div>
    <details><summary class="rc-step" data-i18n="rc.logTitle"></summary><pre class="rc-log" id="rc-log"></pre></details>
  </div></div>`;
// the making form stays open or closed as it was left (open the first time)
// The form opens from a button at the start of the Songs toolbar (closed, the list gets the whole page);
// what is being made shows in the status bar.
const MAKE_OPEN = "songhub.makeOpen";
const toggle = document.createElement("button");
toggle.id = "rc-toggle";
toggle.dataset.i18n = "rc.makeBtn";
toggle.dataset.i18nTitle = "rc.makeTitle";
document.querySelector("#page-songs .toolbar").prepend(toggle);
const step = document.createElement("span");
step.id = "rc-step";
step.className = "rc-step";
document.querySelector(".statusbar").insertBefore(step, $("progress"));
window.I18N.apply(toggle);
function showMake(open) {
  $("rc-make").hidden = !open;
  page.hidden = !open;                                  // no empty gap above the list
  toggle.classList.toggle("on", open);
  try { localStorage.setItem(MAKE_OPEN, open ? "1" : "0"); } catch (_) { /* fine */ }
}
let makeOpen = false;
try { makeOpen = localStorage.getItem(MAKE_OPEN) === "1"; } catch (_) { /* closed */ }
showMake(makeOpen);
toggle.onclick = () => showMake($("rc-make").hidden);
window.I18N.apply(page);

const v = (id) => $(id).value.trim();
const kindKey = () => { const s = v("rc-lyrics").toLowerCase(); return !s ? "" : s.endsWith(".kas") ? "rc.hint.remake" : s.endsWith(".ass") ? "rc.hint.ass" : s.endsWith(".lrc") ? "rc.hint.lrc" : "rc.hint.new"; };
const relabelKind = () => { const k = kindKey(); $("rc-kind").textContent = k ? t(k) : ""; };
const kindLabel = (kind) => kind === "新歌" ? t("rc.kind.new") : kind === "重做" ? t("rc.kind.remake") : kind;

// ------------------------------------------------------------------ files in
async function setFiles(video, lyrics) {
  if (video) $("rc-video").value = video;
  if (lyrics) $("rc-lyrics").value = lyrics;
  filesChanged();
}
async function filesChanged() {
  // a pasted path ("复制文件地址") comes in quotes: take them off
  for (const id of ["rc-video", "rc-lyrics"]) $(id).value = $(id).value.trim().replace(/^["'“”‘’]+|["'“”‘’]+$/g, "").trim();
  relabelKind();
  if (!v("rc-video") || !v("rc-lyrics") || !api()) return;
  const id = ++guessId;
  $("rc-note").textContent = t("rc.finding");
  const g = await api().guess(v("rc-video"), v("rc-lyrics"));
  if (id !== guessId) return;
  for (const k of ["singer", "song", "lang", "composer", "lyricist"]) $(`rc-${k}`).value = g[k] || "";
  $("rc-note").textContent = tstat(g.note || "");
}
async function takePaths(paths) {
  if (!api() || !paths || !paths.length) return;
  const got = await api().sort_files(paths);
  for (const p of got.problems) warn(tstat(p));
  if (got.pairs.length) {
    const n = await api().add_folders(got.pairs, maker(), $("rc-cover").value);
    setStatus(t("rc.added", { n }));
    refresh();
  }
  if (got.video || got.lyrics) setFiles(got.video, got.lyrics);
}
const maker = () => (page.querySelector("input[name=rc-maker]:checked") || {}).value || "1";
const makerName = () => (MAKERS.find(([k]) => k === maker()) || ["", ""])[1];
$("rc-video").addEventListener("change", filesChanged);
$("rc-lyrics").addEventListener("change", filesChanged);
$("rc-pick-video").onclick = async () => takePaths(await api().pick("video"));
$("rc-pick-lyrics").onclick = async () => takePaths(await api().pick("lyrics"));
$("rc-pick-folder").onclick = async () => takePaths(await api().pick("folder"));
// Batch: one big folder, a folder per song inside it (MV + lyrics .txt), all made one after another
$("rc-batch").onclick = async () => {
  const [folder] = await api().pick("folder");
  if (!folder) return;
  setStatus(t("rc.scanning"));
  const got = await api().scan_batch(folder);
  setStatus("");
  if (!got.pairs.length) {
    const extra = [got.done.length ? "\n（" + t("rc.batchDone", { n: got.done.length }) + "）" : "",
      got.missing.length ? "\n" + t("rc.batchMissing", { names: got.missing.slice(0, 8).join("、") }) : ""].join("");
    return info(t("rc.batchNone") + extra);
  }
  const note = [got.done.length ? t("rc.batchSkipDone", { n: got.done.length }) : "",
    got.missing.length ? t("rc.batchSkipMissing", { names: got.missing.slice(0, 6).join("、") + (got.missing.length > 6 ? "…" : "") }) : ""].filter(Boolean).join("\n");
  if (!(await window.PK.confirmBox(t("rc.batchConfirm", { n: got.pairs.length, note, maker: makerName() })))) return;
  setStatus(t("rc.batchAdding", { n: got.pairs.length }));
  const n = await api().add_folders(got.pairs, maker(), $("rc-cover").value);
  await api().start(maker());
  setStatus(t("rc.batchStarted", { n }));
  refresh();
};
// the drop zone shows itself; the files arrive through Python (with their full paths)
// preventDefault: lets files be dropped here (else the window would open the file itself)
for (const name of ["dragenter", "dragover"]) document.addEventListener(name, (e) => { e.preventDefault(); if (app.tab === "songs") { showMake(true); $("rc-drop").classList.add("over"); } });
for (const name of ["dragleave", "drop"]) document.addEventListener(name, () => $("rc-drop").classList.remove("over"));
// dropped files: handed to the window (which learns their full paths), then asked back from Python by name
document.addEventListener("drop", async (e) => {
  e.preventDefault();
  const files = e.dataTransfer && e.dataTransfer.files;
  const wv = window.chrome && window.chrome.webview;
  if (!files || !files.length || !wv || !wv.postMessageWithAdditionalObjects || !api()) return;
  wv.postMessageWithAdditionalObjects("FilesDropped", files);
  const names = Array.from(files).map((f) => f.name);
  const paths = await api().take_drop(names);
  if (paths && paths.length) window.RaceTab.dropped(paths);
  if (!paths || paths.length < names.length) warn(t("rc.dropMissed", { names: names.join("、") }));
});

function clearForm() {
  for (const k of ["video", "lyrics", "singer", "song", "lang", "composer", "lyricist"]) $(`rc-${k}`).value = "";
  $("rc-note").textContent = $("rc-kind").textContent = "";
}
async function addFromForm(quiet) {
  if (!v("rc-video") && !v("rc-lyrics")) return quiet ? true : (warn(t("rc.needFiles")), false);
  const r = await api().add({ video: v("rc-video"), lyrics: v("rc-lyrics"), singer: v("rc-singer"), song: v("rc-song"),
    lang: v("rc-lang"), composer: v("rc-composer"), lyricist: v("rc-lyricist"), maker: maker(), cover: $("rc-cover").value });
  if (r.error) { warn(tstat(r.error)); return false; }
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
    if (!st.jobs.some((j) => j.status === "等待中")) info(t("rc.noneToMake"));
  }
  refresh();
};
$("rc-stop").onclick = async () => { if (await window.PK.confirmBox(t("rc.stopConfirm"))) { await api().stop(); refresh(); } };

// ------------------------------------------------------------------ the list
async function openInEditor(sid) {
  await songs.load().catch(() => {});
  if (!app.songs.some((row) => row.id === sid)) return warn(t("rc.notInList"));
  openSongTab(sid);
}
// a button on a song being made (a row of the song list)
async function jobAction(id, what) {
  const st = await api().state(1e12);
  const j = st.jobs.find((x) => x.id === id);
  if (!j) return;
  if (what === "folder") {
    // with the song's .kas selected (to drag it into SAYATOO), else just the folder
    if (!(await api().show_kas(id)) && !(await api().open_path(j.out || j.video.replace(/[\\/][^\\/]*$/, "")))) warn(t("rc.noFolder"));
  }
  if (what === "check") { if (!(await api().open_path(j.check))) info(t("rc.noCheck")); }
  if (what === "remove") { if (!(await api().remove(id))) info(t("rc.makingNow")); refresh(); }
}

function draw(st) {
  $("rc-step").textContent = tstat(st.step || "");
  // the song list shows the songs being made (and each made song's 制作 status)
  const sig = st.jobs.map((j) => `${j.id}:${j.status}:${j.sid}:${Math.round(j.secs / 60)}`).join("|");
  if (sig !== lastJobs) { lastJobs = sig; songs.jobs = st.jobs; songs.fill(); }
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
    if (j && !["等待中", "制作中…"].includes(j.status)) { watching.log(`Project Race：${j.status}`); setStatus(t("rc.remade", { label: j.label, status: tstat(j.status) })); watching = null; }
  }
}
async function refresh() {
  if (!api()) return;
  try { draw(await api().state(since)); } catch (error) { /* the window is closing */ }
}
function loop() {
  clearTimeout(timer);
  refresh().finally(() => { timer = setTimeout(loop, app.tab === "songs" || watching ? 1500 : 4000); });
}

// re-label when the language is switched (no re-binding: the DOM structure stays)
window.I18N.onChange(() => { window.I18N.apply(page); window.I18N.apply(toggle); relabelKind(); if (api()) refresh(); });

window.RaceTab = {
  shown() { refresh(); },
  dropped(paths) { if (app.tab !== "songs") showTab("songs"); showMake(true); takePaths(paths); },
  watch(job, log) { watching = { job, log }; },
  action: jobAction,
};
// pywebview's bridge arrives a moment after the page
function ready() {
  if (!api()) {
    $("rc-drop").dataset.i18nHtml = "rc.needWindow";
    window.I18N.apply(page);
    return;
  }
  loop();
}
if (api()) ready(); else { window.addEventListener("pywebviewready", ready); setTimeout(() => { if (!timer) ready(); }, 3000); }
})();
