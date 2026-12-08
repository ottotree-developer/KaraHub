// SongHub Studio: the 制作 page. Project Race 单曲 inside the app: drop the MV and the lyrics, check the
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
let since = 0, timer = null, guessId = 0, watching = null, lastSids = "";

page.innerHTML = `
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
    <label style="margin-left: 20px"><input type="checkbox" id="rc-cover"> <span data-i18n="rc.cover"></span></label>
    <span class="grow"></span>
    <button id="rc-add" data-i18n="rc.addToList"></button>
    <button id="rc-clear" data-i18n="rc.clearForm"></button>
    <button id="rc-stop" disabled data-i18n="rc.stop"></button>
    <button id="rc-start" class="primary rc-big" data-i18n="rc.start"></button>
  </div>
  <div class="rc-box">
    <div class="rc-row"><h4 style="margin:0" data-i18n="rc.listTitle"></h4><span class="grow"></span><button id="rc-clear-done" data-i18n="rc.clearDone"></button></div>
    <table class="rc-list"><thead><tr><th data-i18n="rc.col.song"></th><th data-i18n="rc.col.kind"></th><th data-i18n="rc.col.status"></th><th data-i18n="rc.col.time"></th><th></th></tr></thead><tbody id="rc-rows"></tbody></table>
    <div class="rc-empty" id="rc-empty" data-i18n="rc.empty"></div>
  </div>
  <div class="rc-step" id="rc-step"></div>
  <details open><summary class="rc-step" data-i18n="rc.logTitle"></summary><pre class="rc-log" id="rc-log"></pre></details>`;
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
    const n = await api().add_folders(got.pairs, maker(), $("rc-cover").checked);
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
  const n = await api().add_folders(got.pairs, maker(), $("rc-cover").checked);
  await api().start(maker());
  setStatus(t("rc.batchStarted", { n }));
  refresh();
};
// the drop zone shows itself; the files arrive through Python (with their full paths)
// preventDefault: lets files be dropped here (else the window would open the file itself)
for (const name of ["dragenter", "dragover"]) document.addEventListener(name, (e) => { e.preventDefault(); if (app.tab === "race") $("rc-drop").classList.add("over"); });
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
    lang: v("rc-lang"), composer: v("rc-composer"), lyricist: v("rc-lyricist"), maker: maker(), cover: $("rc-cover").checked });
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
$("rc-clear-done").onclick = async () => { await api().clear_done(); refresh(); };

// ------------------------------------------------------------------ the list
async function openInEditor(sid) {
  await songs.load().catch(() => {});
  if (!app.songs.some((row) => row.id === sid)) return warn(t("rc.notInList"));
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
  if (what === "sayatoo") {
    const st2 = await api().sayatoo_running();
    // SAYATOO puts a * in its title as soon as a .kas is opened, so it can't tell real changes: ask whenever it is open
    if (st2.open && !(await window.PK.confirmBox(t("sy.alreadyOpen", { titles: st2.titles.join("\n") })))) return;
    const r = await api().open_sayatoo(id);
    if (r.error) return warn(r.error);
    info(t("sy.opening", { kas: r.kas }) +
      (r.missing_video ? t("sy.noVideo", { video: r.missing_video })
        : t("sy.dragVideo", { video: r.video }) + (r.bad_codec ? t("sy.badCodec", { codec: r.bad_codec.toUpperCase() }) : "")) +
      t("sy.howExport") + t("sy.ifNotOpen"));
    refresh();
  }
  if (what === "sy_remake") {
    const r = await window.PK.withCredits((credits) => api().remake_sayatoo(id, credits));
    if (!r) return;
    if (r.error) return warn(r.error);
    setStatus(t("sy.remaking", { kas: r.kas }));
    refresh();
  }
  if (what === "folder") {
    // with the song's .kas selected (to drag it into SAYATOO), else just the folder
    if (!(await api().show_kas(id)) && !(await api().open_path(j.out || j.video.replace(/[\\/][^\\/]*$/, "")))) warn(t("rc.noFolder"));
  }
  if (what === "check") { if (!(await api().open_path(j.check))) info(t("rc.noCheck")); }
  if (what === "remove") { if (!(await api().remove(id))) info(t("rc.makingNow")); refresh(); }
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
    return `<tr data-id="${j.id}"><td>${escapeHtml(j.label)}</td><td>${escapeHtml(kindLabel(j.kind))}</td><td class="${cls}">${escapeHtml(tstat(j.status))}</td>
      <td>${j.secs ? t("rc.min", { n: Math.round(j.secs / 60) }) : ""}</td>
      <td class="act">${done && j.sy_saved ? `<button data-x="sy_remake" class="primary" title="${escapeHtml(t("sy.remake.title"))}">${escapeHtml(t("sy.remake"))}</button>` : ""}
        ${done ? `<button data-x="sayatoo" ${j.sy_saved ? "" : 'class="primary"'} title="${escapeHtml(t("sy.open.title"))}">${escapeHtml(t("sy.open"))}</button>` : ""}
        ${done && j.sid ? `<button data-x="edit" title="${escapeHtml(t("rc.edit.title"))}">${escapeHtml(t("rc.edit"))}</button>` : ""}
        <button data-x="folder">${escapeHtml(t("rc.folder"))}</button>${j.check ? `<button data-x="check">${escapeHtml(t("rc.check"))}</button>` : ""}<button data-x="remove" title="${escapeHtml(t("rc.del.title"))}">${escapeHtml(t("rc.del"))}</button></td></tr>`;
  }).join("");
  $("rc-step").textContent = tstat(st.step || "");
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
  refresh().finally(() => { timer = setTimeout(loop, app.tab === "race" || watching ? 1000 : 4000); });
}

// re-label when the language is switched (no re-binding: the DOM structure stays)
window.I18N.onChange(() => { window.I18N.apply(page); relabelKind(); if (api()) refresh(); });

window.RaceTab = {
  shown() { refresh(); },
  dropped(paths) { if (app.tab !== "race") showTab("race"); takePaths(paths); },
  watch(job, log) { watching = { job, log }; },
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
