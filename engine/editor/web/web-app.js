// PolyKara web app: the desktop app's Songs, Settings and Help tabs, and the runs
// they start. The subtitle editor is web-editor.js. Everything goes through the
// same engine as PolyKara.exe (/api/engine), so both save the same files.
"use strict";

const $ = (id) => document.getElementById(id);
const LANGUAGES = ["en", "zh", "yue", "nan", "ja", "ko", "ms", "id", "th", "vi", "tl", "hi", "ta", "es", "fr", "de"];
const LANGUAGE_NAMES = { en: "English", zh: "Mandarin", yue: "Cantonese", nan: "Hokkien", ja: "Japanese", ko: "Korean", ms: "Malay", id: "Indonesian", th: "Thai", vi: "Vietnamese", tl: "Filipino", hi: "Hindi", ta: "Tamil", es: "Spanish", fr: "French", de: "German" };
/** A language as the lists show it: "zh (Mandarin)". */
const languageLabel = (code) => (LANGUAGE_NAMES[code] ? `${code} (${LANGUAGE_NAMES[code]})` : code);
const VOICES = ["", "female", "male", "duet"];
const BLUR_CHOICES = ["", "auto", "yes", "no"];
// Settings in the step headings of the Songs table (Lyrics ▾, Transcribed ▾, On-screen text ▾):
// for every song (Settings: [section] key), or the ticked songs only (their own songs.csv
// column, also in Details; "" follows the setting).
const STEP_SETTINGS = {
  "Lyrics": {
    section: "lyrics", key: "mode", column: "lyrics_mode", fallback: "compare", title: "Where the lyrics come from",
    labels: { compare: "Search online and compare with AI", online: "Search online only", ai: "AI only (write down the singing)", manual: "Manual (lyrics file or typed)" },
    when: "the next time their lyrics are made (Run all steps)",
  },
  "Transcribed": {
    section: "alignment", key: "recognizer", column: "recognizer", fallback: "auto", title: "Which AI writes down the singing",
    labels: { auto: "Automatic (the model that suits the language)", "qwen3-asr": "Qwen3-ASR", firered: "FireRedASR2-AED (Hokkien, Mandarin, Cantonese)", whisper: "whisper.cpp" },
    when: "the next time their singing is written down (Run all steps, or Auto lyrics)",
  },
  "On-screen text": {
    section: "text", key: "remove", column: "text_remove", fallback: "blur", title: "What happens to the video's own text",
    labels: { blur: "Blur it (a soft cover while it shows)", ai: "Remove it with AI (graphics card)", off: "Keep it (nothing removed)" },
    when: "the next time their videos are made",
  },
};
/** The choice every song follows unless it has its own. */
const settingOf = (spec) => {
  const set = String(app.config?.[spec.section]?.[spec.key] ?? "").trim().toLowerCase();
  return spec.labels[set] ? set : spec.fallback;
};
/** A song's choice as shown: its own, or the setting it follows. */
const choiceLabel = (spec, choice) => (choice ? spec.labels[choice] || choice : `As in Settings (${spec.labels[settingOf(spec)]})`);
const LYRICS_CHOICES = ["", ...Object.keys(STEP_SETTINGS["Lyrics"].labels)];
const RECOGNIZER_CHOICES = ["", ...Object.keys(STEP_SETTINGS["Transcribed"].labels)];
const TEXT_CHOICES = ["", ...Object.keys(STEP_SETTINGS["On-screen text"].labels)];
/** Details fields that are a step heading's per-song choice. */
const FIELD_SPECS = { lyrics_mode: STEP_SETTINGS["Lyrics"], recognizer: STEP_SETTINGS["Transcribed"], text_remove: STEP_SETTINGS["On-screen text"] };
const DEFAULTS = { template: "solo", prompt_ms: "1000", align_model: "auto" };
// (label, songs.csv column, kind, grey text shown while empty) — as the desktop Details window.
const FIELDS = [
  ["Link or file", "url", "file", "a video link, or Upload a file"],
  ["Title", "title", "text", ""],
  ["Singer", "artist", "text", ""],
  ["Composer", "composer", "text", ""],
  ["Lyricist", "lyricist", "text", ""],
  ["Subtitles by", "producer", "text", ""],
  ["Language", "language", LANGUAGES, ""],
  ["Voice colour", "voice", VOICES, ""],
  ["Sung colours", "colors", "text", "#3060ff, or per singer: G-Dragon=#3060ff; T.O.P=#ff9900"],
  ["Lyrics", "lyrics_mode", LYRICS_CHOICES, ""],
  ["Lyrics file", "lyrics_file", "file", "optional"],
  ["Blur video's lyrics", "blur_lyrics", BLUR_CHOICES, ""],
  ["On-screen text", "text_remove", TEXT_CHOICES, ""],
  ["Transcribed by", "recognizer", RECOGNIZER_CHOICES, ""],
  ["Music-only file", "instrumental_file", "file", "optional: an official 伴奏 for the KTV - 2.mp3"],
  ["Lyrics web pages", "lyric_pages", "text", "optional"],
  ["Logo image", "logo_file", "file", "optional"],
  ["Song id", "id", "text", "made from the title"],
];
const STEP_NAMES = { download: "downloading…", normalize: "preparing audio…", align: "timing words…", lyrics: "making subtitles…", render: "rendering…", verify: "checking lyrics…", generate: "generating lyrics…", passes: "timing other languages…", deliver: "making KTV files…", preview: "previewing…", edit: "editing…" };

// ------------------------------------------------------------------ server

async function api(path, options = {}) {
  const init = { ...options, headers: { "X-PolyKara": "1", ...(options.headers || {}) } };
  const answer = await fetch(path, init);
  if (answer.status === 401) { location.href = "/login"; throw new Error("sign in first"); }
  const value = await answer.json().catch(() => ({}));
  if (!answer.ok) throw new Error(value.error || `${answer.status} ${answer.statusText}`);
  return value;
}

/** One engine command, as the desktop app asks it: the result, or an Error. */
async function engine(cmd, args = {}) {
  const answer = await api("/api/engine", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ cmd, args }) });
  if (!answer.ok) throw new Error(answer.error || "the engine failed");
  return answer.result;
}

/** Upload a file to the PolyKara folder's uploads\; `add` makes it a song. */
async function upload(file, add, onProgress) {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.open("POST", `/api/upload?name=${encodeURIComponent(file.name)}${add ? "&add=1" : ""}`);
    request.setRequestHeader("X-PolyKara", "1");
    request.upload.onprogress = (event) => event.lengthComputable && onProgress && onProgress(event.loaded / event.total);
    request.onload = () => {
      let value = {};
      try { value = JSON.parse(request.responseText); } catch (_) { /* not JSON */ }
      if (request.status === 401) location.href = "/login";
      if (request.status >= 200 && request.status < 300 && value.ok !== false) resolve(value.result || value);
      else reject(new Error(value.error || `upload failed (${request.status})`));
    };
    request.onerror = () => reject(new Error("the upload failed"));
    request.send(file);
  });
}

function pickFile(accept, multiple) {
  return new Promise((resolve) => {
    const picker = $("picker");
    picker.value = "";
    picker.accept = accept || "";
    picker.multiple = !!multiple;
    picker.onchange = () => resolve([...picker.files]);
    picker.click();
  });
}

// ------------------------------------------------------------------ helpers

function escapeHtml(text) {
  return String(text ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}

function setStatus(text) { $("status").textContent = text; }

function info(text) { return dialogMessage("PolyKara", text, ["OK"]); }
function warn(text) { return dialogMessage("PolyKara", text, ["OK"]); }
async function confirmBox(text) { return (await dialogMessage("PolyKara", text, ["Cancel", "OK"])) === "OK"; }

/** A message with buttons; resolves to the button pressed (the last is the default). */
function dialogMessage(title, text, buttons) {
  return new Promise((resolve) => {
    const dialog = $("dialog");
    dialog.innerHTML = `<h3>${escapeHtml(title)}</h3><div style="white-space: pre-wrap">${escapeHtml(text)}</div><div class="buttons">${buttons.map((name, index) => `<button data-b="${escapeHtml(name)}" class="${index === buttons.length - 1 ? "primary" : ""}">${escapeHtml(name)}</button>`).join("")}</div>`;
    dialog.querySelectorAll("button").forEach((button) => button.onclick = () => { dialog.close(); resolve(button.dataset.b); });
    dialog.oncancel = () => resolve(buttons[0]);
    dialog.showModal();
    dialog.querySelector("button.primary").focus();
  });
}

/** A dialog built from HTML; `setup(dialog, close)` wires it. Resolves with what close() is given. */
/** SongHub Studio: a remake needs 作曲 and 作词 on its opening card. `call(credits)` runs the remake; when it answers
 * {need_credits: {song, composer, lyricist}}, the team types them in and it runs again. null when cancelled. */
async function withCredits(call) {
  let result = await call(null);
  while (result && result.need_credits) {
    const need = result.need_credits;
    const credits = await openDialog(`<form method="dialog" style="min-width:380px">
      <h3>先填作曲和作词</h3>
      <p>${escapeHtml(need.song || "")}<br>这首歌还没有作曲 / 作词。填好了才重做（会放在开头的歌名卡上）。</p>
      <label style="display:block;margin:8px 0">作曲 <input name="composer" style="width:100%"></label>
      <label style="display:block;margin:8px 0">作词 <input name="lyricist" style="width:100%"></label>
      <div style="text-align:right;margin-top:12px"><button type="button" value="no">取消</button> <button value="ok" disabled>重做</button></div>
    </form>`, (dialog, close) => {
      const form = dialog.querySelector("form"), ok = dialog.querySelector('button[value="ok"]');
      form.composer.value = need.composer || "";
      form.lyricist.value = need.lyricist || "";
      const check = () => { ok.disabled = !(form.composer.value.trim() && form.lyricist.value.trim()); };
      form.addEventListener("input", check);
      check();
      dialog.querySelector('button[value="no"]').onclick = () => close(null);
      form.onsubmit = (event) => {
        event.preventDefault();
        if (!ok.disabled) close({ composer: form.composer.value.trim(), lyricist: form.lyricist.value.trim() });
      };
      setTimeout(() => (form.composer.value ? form.lyricist : form.composer).focus(), 0);
    });
    if (!credits) return null;
    result = await call(credits);
  }
  return result;
}

function openDialog(html, setup) {
  return new Promise((resolve) => {
    const dialog = $("dialog");
    dialog.innerHTML = html;
    let done = false;
    const close = (value) => { if (!done) { done = true; dialog.close(); resolve(value); } };
    dialog.oncancel = () => close(null);
    setup(dialog, close);
    dialog.showModal();
  });
}

let openMenu = null;
/** A menu under `anchor` (an element) or at {x, y}: items are [label, action, key] or "-" . */
function menu(anchor, items) {
  closeMenu();
  const box = document.createElement("div");
  box.className = "menu";
  for (const item of items) {
    if (item === "-") { box.appendChild(document.createElement("hr")); continue; }
    const [label, action, key, off] = item;
    const row = document.createElement("div");
    row.innerHTML = `<span>${escapeHtml(label)}</span>${key ? `<span class="key">${escapeHtml(key)}</span>` : ""}`;
    if (off) row.className = "off";
    row.onclick = () => { closeMenu(); action(); };
    box.appendChild(row);
  }
  document.body.appendChild(box);
  const place = anchor instanceof Element ? (() => { const rect = anchor.getBoundingClientRect(); return { x: rect.left, y: rect.bottom + 2 }; })() : anchor;
  const width = box.offsetWidth, height = box.offsetHeight;
  box.style.left = `${Math.max(4, Math.min(place.x, innerWidth - width - 4))}px`;
  box.style.top = `${Math.max(4, Math.min(place.y, innerHeight - height - 4))}px`;
  openMenu = box;
  setTimeout(() => document.addEventListener("mousedown", outside), 0);
}
function outside(event) { if (openMenu && !openMenu.contains(event.target)) closeMenu(); }
function closeMenu() { if (openMenu) { openMenu.remove(); openMenu = null; document.removeEventListener("mousedown", outside); } }
document.addEventListener("keydown", (event) => { if (event.key === "Escape") closeMenu(); });

// --------------------------------------------------------------------- tabs

const app = { tab: "songs", songTabs: [], fields: [], songs: [], config: {} };

function showTab(tab) {
  app.tab = tab;
  document.querySelectorAll("#tabs .tab").forEach((element) => element.classList.toggle("on", element.dataset.tab === tab));
  const isSong = tab.startsWith("song:");
  for (const name of ["songs", "settings", "help", "editor"]) $(`page-${name}`)?.classList.toggle("hidden", isSong ? name !== "editor" : name !== tab);
  if (tab === "songs" && window.RaceTab) window.RaceTab.shown();
  if (isSong) window.Editor.show(tab.slice(5));
  else window.Editor.hide();
  if (tab === "settings" && !settings.loaded) settings.load();
  if (tab === "help" && !help.loaded) help.load();
}

$("tabs").addEventListener("click", async (event) => {
  const tab = event.target.closest(".tab");
  if (!tab) return;
  if (event.target.classList.contains("close")) {
    const sid = tab.dataset.tab.slice(5);
    if (await window.Editor.canClose(sid)) closeSongTab(sid);
    return;
  }
  showTab(tab.dataset.tab);
});

/** Open a song in its own tab, as the desktop app does. */
function openSongTab(sid) {
  if (!app.songTabs.includes(sid)) {
    app.songTabs.push(sid);
    const song = app.songs.find((row) => row.id === sid);
    const tab = document.createElement("div");
    tab.className = "tab";
    tab.dataset.tab = `song:${sid}`;
    tab.innerHTML = `<span>${escapeHtml(song?.title || sid)}</span><button class="close" title="Close">×</button>`;
    $("tabs").appendChild(tab);
  }
  showTab(`song:${sid}`);
}

function closeSongTab(sid) {
  app.songTabs = app.songTabs.filter((item) => item !== sid);
  document.querySelector(`#tabs .tab[data-tab="song:${CSS.escape(sid)}"]`)?.remove();
  window.Editor.forget(sid);
  if (app.tab === `song:${sid}`) showTab("songs");
}

// -------------------------------------------------------------------- songs

// QC (SongHub Studio): the team ticks a song once it has been checked. Kept by the app (race\work\qc.json);
// in a plain browser, in this browser only.
// strings of the Studio additions through the EN / 中文 switch (i18n.js), when it is there
const tr = (key, vars) => (window.I18N ? window.I18N.t(key, vars) : key);

const qcStore = {
  map: {},
  studio: () => window.pywebview && window.pywebview.api && window.pywebview.api.qc_all ? window.pywebview.api : null,
  async load() {
    const s = this.studio();
    if (s) { try { this.map = (await s.qc_all()) || {}; } catch (_) { /* keep */ } }
    else { try { this.map = JSON.parse(localStorage.getItem("pk_qc") || "{}"); } catch (_) { this.map = {}; } }
  },
  async set(sid, ok) {
    const s = this.studio();
    if (s) {
      const r = await s.qc_set(sid, ok);
      if (r) this.map[sid] = r; else delete this.map[sid];
    } else {
      const n = new Date(), p = (x) => String(x).padStart(2, "0");
      if (ok) this.map[sid] = { ok: true, at: `${n.getFullYear()}-${p(n.getMonth() + 1)}-${p(n.getDate())} ${p(n.getHours())}:${p(n.getMinutes())}` }; else delete this.map[sid];
      try { localStorage.setItem("pk_qc", JSON.stringify(this.map)); } catch (_) { /* private window */ }
    }
  },
};
window.addEventListener("pywebviewready", () => qcStore.load().then(() => songs.fill()));

/** The song list as it is in songs.csv NOW, to change and save. The page's own copy can be old: a song the
 *  app added while the page was open (a new song, a remake) was wiped out by the next save. */
async function freshRows() {
  const value = await api("/api/songs");
  app.fields = value.fields;
  return value.songs.map(({ _steps, _status, ...row }) => row);
}

const songs = {
  jobs: [],                 // Project Race (race.js): the songs being made / made in this app
  checked: new Set(),
  selected: null,
  shown: [],
  sort: null,
  async load() {
    const value = await api("/api/songs");
    app.fields = value.fields;
    await qcStore.load();
    // One column per step of the pipeline, as the server lists them (the last is the song's state).
    // (+4: the tick box, Title, Singer and QC come first)
    const head = document.querySelector("table.songs thead tr");
    if (value.columns && head.children.length !== value.columns.length + 4) {
      head.querySelectorAll("th.step").forEach((th) => th.remove());
      value.columns.forEach((name, index) => {
        const th = document.createElement("th");
        th.className = "step";
        th.dataset.sort = index === value.columns.length - 1 ? "_status" : `step:${index}`;
        th.dataset.step = name;
        // Lyrics, Transcribed and On-screen text open their settings (STEP_SETTINGS) and sorting.
        th.textContent = STEP_SETTINGS[name] ? `${name} ▾` : name;
        if (STEP_SETTINGS[name]) th.title = `${STEP_SETTINGS[name].title}, and sorting`;
        head.appendChild(th);
      });
    }
    app.songs = value.songs;
    this.fill();
  },
  filtered() {
    const search = $("s-search").value.trim().toLowerCase();
    const language = $("s-lang").value;
    const status = $("s-status").value;
    let rows = app.songs.filter((song) => {
      if (search && !["title", "artist", "id", "composer", "lyricist"].some((key) => (song[key] || "").toLowerCase().includes(search))) return false;
      if (language && (song.language || "").split(/[-_]/)[0].toLowerCase() !== language) return false;
      if (status === "made" && song._status !== "video ready") return false;
      if (status === "todo" && song._status === "video ready") return false;
      if (status === "qc_todo" && qcStore.map[song.id]) return false;
      if (status === "qc_done" && !qcStore.map[song.id]) return false;
      return true;
    });
    if (this.sort) {
      const [key, direction] = this.sort;
      const value = (song) => (key === "_qc" ? (qcStore.map[song.id] || {}).at
        : key.startsWith("step:") ? (song._steps || [])[Number(key.slice(5))] : song[key]) || "";
      rows = [...rows].sort((a, b) => direction * value(a).localeCompare(value(b), undefined, { numeric: true }));
    }
    return rows;
  },
  fill() {
    this.shown = this.filtered();
    const known = new Set(app.songs.map((song) => song.id));
    for (const sid of [...this.checked]) if (!known.has(sid)) this.checked.delete(sid);
    // Project Race: each made song's last 制作 status; songs not made yet (waiting, being made, failed) on top
    const tst = (text) => (window.I18N ? window.I18N.status(text) : text);
    const lastJob = {};
    const byName = {};       // a made song whose job never learnt its id: by singer + song
    for (const j of this.jobs) {
      if (j.sid) lastJob[j.sid] = j;
      else if (/^[✔⚠]/.test(j.status) && j.song) byName[`${j.singer}\n${j.song}`.toLowerCase()] = j;
    }
    for (const song of app.songs) {
      if (!lastJob[song.id] && /^pr-/.test(song.id)) {
        const j = byName[`${song.artist || ""}\n${song.title || ""}`.toLowerCase()];
        if (j) lastJob[song.id] = j;
      }
    }
    const search = $("s-search").value.trim().toLowerCase();
    // (a remake of a song in the list shows in that song's own row)
    const making = this.jobs.filter((j) => !/^[✔⚠]/.test(j.status) && !(j.sid && known.has(j.sid))
      && (!search || j.label.toLowerCase().includes(search)));
    const cols = document.querySelectorAll("table.songs thead th.step").length;
    const jobRows = making.map((j) => {
      const cls = j.tag === "bad" ? "st-bad" : j.status === "制作中…" ? "st-run" : "";
      const mins = j.secs ? ` · ${tr("rc.min", { n: Math.round(j.secs / 60) })}` : "";
      return `<tr class="job" data-job="${j.id}"><td class="check"></td>
        <td title="${escapeHtml(j.label)}">${escapeHtml(j.song || j.label)}</td><td>${escapeHtml(j.singer)}</td><td class="qc"></td>
        <td colspan="${Math.max(1, cols)}" class="jobstat"><span class="${cls}">${escapeHtml(tst(j.status))}${escapeHtml(mins)}</span>
          <span class="act">${j.status.startsWith("✖") || j.status.startsWith("■") ? `<button data-x="folder">${escapeHtml(tr("rc.folder"))}</button>` : ""}${j.check ? `<button data-x="check">${escapeHtml(tr("rc.check"))}</button>` : ""}<button data-x="remove" title="${escapeHtml(tr("rc.del.title"))}">${escapeHtml(tr("rc.del"))}</button></span></td></tr>`;
    }).join("");
    $("s-rows").innerHTML = jobRows + this.shown.map((song) => {
      const working = run.working[song.id];
      const job = lastJob[song.id];
      const status = working || (job ? tst(job.status) : song._status);
      const qc = qcStore.map[song.id];
      return `<tr data-id="${escapeHtml(song.id)}" class="${this.checked.has(song.id) ? "sel" : ""}${qc ? " qcdone" : ""}">
        <td class="check"><input type="checkbox" ${this.checked.has(song.id) ? "checked" : ""}></td>
        <td title="${escapeHtml(song.title)}">${escapeHtml(song.title || song.id)}</td><td>${escapeHtml(song.artist)}</td>
        <td class="qc"><input type="checkbox" class="qc" ${qc ? "checked" : ""} title="${qc ? escapeHtml(tr("qc.doneAt", { at: qc.at || "" })) : escapeHtml(tr("qc.tick"))}"></td>
        ${(song._steps || []).map((cell) => `<td>${escapeHtml(cell)}</td>`).join("")}<td>${escapeHtml(status)}</td></tr>`;
    }).join("");
    $("s-checkall").checked = this.shown.length > 0 && this.shown.every((song) => this.checked.has(song.id));
    setStatus(run.running ? $("status").textContent : `${this.shown.length} of ${app.songs.length} songs${this.checked.size ? ` · ${this.checked.size} ticked` : ""}`);
  },
  ids() { return this.shown.filter((song) => this.checked.has(song.id)).map((song) => song.id); },
  one() {
    const ids = this.ids();
    if (ids.length === 1) return ids[0];
    info(ids.length ? "Select one song." : "Select a song first.");
    return null;
  },
  async runSelected(command, asking, again) {
    let ids = this.ids();
    if (!ids.length) {
      if (!this.shown.length || !(await confirmBox(`No song is selected. ${asking} all ${this.shown.length} songs in the list?`))) return;
      ids = this.shown.map((song) => song.id);
    }
    // Run all steps on finished songs: ask whether to make them again.
    if (command === "all" && !again) {
      const finished = new Set(ids.filter((sid) => app.songs.find((row) => row.id === sid)?._status === "video ready"));
      if (finished.size) {
        const which = finished.size === ids.length ? (ids.length === 1 ? "This song is" : `All ${ids.length} songs are`) : `${finished.size} of the ${ids.length} songs are`;
        const choice = await dialogMessage("Run all steps", `${which} already finished.\n\nRun again: from the start, lyrics, timing and video (timing saved in the editor is kept).\nSkip finished: only songs without a video, or whose subtitles changed since.`, ["Cancel", "Skip finished", "Run again"]);
        if (choice === "Cancel") return;
        again = choice === "Run again";
      }
    }
    const args = [command, ...ids];
    if (again) args.push("--reprocess");
    if (await run.start(args)) { for (const sid of ids) run.working[sid] = "queued"; this.fill(); }
  },
  async details(song) {
    const editing = song ? song.id : null;
    const original = song ? { ...song } : {};
    const taken = new Set(app.songs.map((row) => row.id).filter((sid) => sid !== editing));
    const html = `<h3>${editing ? "Song details" : "Add song"}</h3><div class="form">${FIELDS.map(([label, key, kind, cue], index) => {
      const value = escapeHtml(original[key] || "");
      let control;
      if (Array.isArray(kind)) control = `<select id="f-${index}">${(kind.includes(original[key] || "") ? kind : [original[key], ...kind]).map((choice) => `<option ${choice === (original[key] || "") ? "selected" : ""} value="${escapeHtml(choice)}">${escapeHtml(key === "language" ? languageLabel(choice) || "(automatic)" : FIELD_SPECS[key] ? choiceLabel(FIELD_SPECS[key], choice) : choice || "(automatic)")}</option>`).join("")}</select>`;
      else if (kind === "file") control = `<div class="with-button"><input type="text" id="f-${index}" value="${value}" placeholder="${escapeHtml(cue)}"><button data-up="${index}">Upload…</button></div>`;
      else control = `<input type="text" id="f-${index}" value="${value}" placeholder="${escapeHtml(cue)}">`;
      return `<label for="f-${index}">${escapeHtml(label)}</label>${control}`;
    }).join("")}</div><div class="note" id="f-note"></div><div class="buttons"><button data-x="cancel">Cancel</button><button class="primary" data-x="save">Save</button></div>`;
    const values = await openDialog(html, (dialog, close) => {
      dialog.querySelectorAll("[data-up]").forEach((button) => button.onclick = async () => {
        const [file] = await pickFile("", false);
        if (!file) return;
        const note = dialog.querySelector("#f-note");
        try {
          note.textContent = `Uploading ${file.name}…`;
          const result = await upload(file, false, (part) => note.textContent = `Uploading ${file.name}… ${Math.round(part * 100)}%`);
          dialog.querySelector(`#f-${button.dataset.up}`).value = result.path;
          note.textContent = `${file.name} is on the PolyKara computer.`;
        } catch (error) { note.textContent = error.message; }
      });
      dialog.querySelector("[data-x=cancel]").onclick = () => close(null);
      dialog.querySelector("[data-x=save]").onclick = () => close(Object.fromEntries(FIELDS.map(([, key], index) => [key, dialog.querySelector(`#f-${index}`).value.trim()])));
    });
    if (!values) return;
    if (!values.url && !values.title) return warn("Give the song a link or a file, or at least a title.");
    let sid = values.id;
    if (!sid) sid = (await engine("new_id", { title: values.title || values.url, taken: [...taken] })).id;
    if (!/^[A-Za-z0-9_-]+$/.test(sid)) return warn("A song id has letters, digits, - and _ only.");
    if (taken.has(sid)) return warn(`${sid} is already a song's id.`);
    values.id = sid;
    const rows = await freshRows();
    if (editing) {
      const index = rows.findIndex((row) => row.id === editing);
      if (index < 0) rows.push({ ...DEFAULTS, ...values });
      else rows[index] = { ...rows[index], ...values };
    } else {
      rows.push({ ...DEFAULTS, ...values });
    }
    const fields = [...app.fields];
    for (const key of Object.keys(values)) if (!fields.includes(key)) fields.push(key);
    await engine("save_songs", { fields, songs: rows });
    await this.load();
    setStatus(editing ? `Saved ${sid}` : `Added ${sid}`);
  },
  async addMenu() {
    menu($("s-add"), [
      ["From a video link…", () => this.details(null)],
      ["From files (upload)…", async () => {
        const files = await pickFile("video/*,audio/*,.mkv,.mpg,.mpeg,.vob,.ts,.flac", true);
        let added = 0;
        for (const [index, file] of files.entries()) {
          try {
            const result = await upload(file, true, (part) => setStatus(`Uploading ${file.name} (${index + 1} of ${files.length})… ${Math.round(part * 100)}%`));
            added += (result.added || []).length;
          } catch (error) { await warn(`${file.name}: ${error.message}`); }
        }
        await this.load();
        if (files.length) setStatus(`Added ${added} song(s)${added < files.length ? `; ${files.length - added} already in the list or not media` : ""}`);
      }],
      ["From files on the PolyKara computer…", async () => {
        const text = await openDialog(`<h3>Add songs from the PolyKara computer</h3><div class="note">One full path per line, as on that computer (e.g. E:\\songs\\5739960.mpg).</div><textarea id="paths" rows="6" style="width:100%"></textarea><div class="buttons"><button data-x="c">Cancel</button><button class="primary" data-x="ok">Add</button></div>`, (dialog, close) => {
          dialog.querySelector("[data-x=c]").onclick = () => close(null);
          dialog.querySelector("[data-x=ok]").onclick = () => close(dialog.querySelector("#paths").value);
        });
        const paths = (text || "").split(/\r?\n/).map((line) => line.trim().replace(/^"|"$/g, "")).filter(Boolean);
        if (!paths.length) return;
        try {
          const result = await engine("add_files", { paths });
          await this.load();
          setStatus(`Added ${(result.added || []).length} song(s)${result.skipped ? `; ${result.skipped} already in the list or not found` : ""}`);
        } catch (error) { warn(error.message); }
      }],
    ]);
  },
  /** Set one column of one song and save the list. */
  async setField(sid, key, value) {
    const rows = await freshRows();
    const row = rows.find((item) => item.id === sid);
    if (!row) return;
    row[key] = value;
    const fields = app.fields.includes(key) ? app.fields : [...app.fields, key];
    await engine("save_songs", { fields, songs: rows });
    await this.load();
  },
  async remove() {
    const ids = this.ids();
    if (!ids.length) return info("Select the songs to remove.");
    if (!(await confirmBox(`Remove ${ids.length} song(s) from the list? Their files and videos are kept.`))) return;
    const rows = (await freshRows()).filter((song) => !ids.includes(song.id));
    await engine("save_songs", { fields: app.fields, songs: rows });
    for (const sid of ids) { this.checked.delete(sid); if (app.songTabs.includes(sid)) closeSongTab(sid); }
    await this.load();
  },
  // SAYATOO (SongHub Studio): fix a finished song in 卡拉字幕精灵, also when it is no longer in the 制作 list
  async sayatoo(sid) {
    sid = sid || this.one();
    const s = qcStore.studio();
    if (!sid) return;
    if (!s || !s.open_sayatoo_song) return info(tr("sy.studioOnly"));
    // SAYATOO already open with another song: another SAYATOO window opens (the first need not be closed)
    const r = await s.open_sayatoo_song(sid);
    if (r.error) return info(r.error);
    info(tr("sy.opening", { kas: r.kas }) +
      (r.missing_video ? tr("sy.noVideo", { video: r.missing_video })
        : tr("sy.dragVideo", { video: r.video }) + (r.bad_codec ? tr("sy.badCodec", { codec: r.bad_codec.toUpperCase() }) : "")) +
      tr("sy.howExport") + tr("sy.songsThen"));
  },
  async sayatooRemake(sid) {
    sid = sid || this.one();
    const s = qcStore.studio();
    if (!sid) return;
    if (!s || !s.remake_sayatoo_song) return info(tr("sy.studioOnly"));
    const r = await withCredits((credits) => s.remake_sayatoo_song(sid, credits));
    if (!r) return;
    if (r.error) return info(r.error);
    info(tr("sy.songsRemaking", { kas: r.kas }));
  },
  play(sid) {
    sid = sid || this.one();
    if (!sid) return;
    const song = app.songs.find((row) => row.id === sid);
    if (song?._status !== "video ready") return info("This song has no video yet. Press Run all steps.");
    window.open(`/media/video/${encodeURIComponent(sid)}`, "_blank");
  },
  context(event, sid) {
    event.preventDefault();
    if (!this.checked.has(sid)) { this.checked = new Set([sid]); this.fill(); }
    const one = this.ids().length === 1;
    const items = [];
    if (one) items.push(["Edit subtitles", () => openSongTab(sid)]);
    if (one && qcStore.studio()) items.push([tr("songs.sayatoo"), () => this.sayatoo(sid)], [tr("songs.syRemake"), () => this.sayatooRemake(sid)], "-");
    items.push(["Run all steps", () => this.runSelected("all", "Run all steps for", false)], ["Run all steps again", () => this.runSelected("all", "Run all steps for", true)],
      ["Make KTV files (.kas, 1/2 mp3)", () => this.runSelected("deliver", "Make the KTV files of", false)]);
    if (one) items.push(["Play video", () => this.play(sid)], "-", ["Details…", () => this.details(app.songs.find((row) => row.id === sid))]);
    else items.push("-");
    items.push(["Remove", () => this.remove()]);
    menu({ x: event.clientX, y: event.clientY }, items);
  },
};

$("s-lang").innerHTML = `<option value="">All languages</option>${LANGUAGES.map((code) => `<option value="${code}">${languageLabel(code)}</option>`).join("")}`;
for (const id of ["s-search", "s-lang", "s-status"]) $(id).addEventListener("input", () => songs.fill());
$("s-checkall").addEventListener("change", (event) => { for (const song of songs.shown) event.target.checked ? songs.checked.add(song.id) : songs.checked.delete(song.id); songs.fill(); });
$("s-rows").addEventListener("click", (event) => {
  const row = event.target.closest("tr");
  if (!row) return;
  if (row.dataset.job) {                     // a song being made (Project Race)
    const b = event.target.closest("button");
    if (b && window.RaceTab) window.RaceTab.action(Number(row.dataset.job), b.dataset.x);
    return;
  }
  const sid = row.dataset.id;
  if (event.target.classList.contains("qc")) {
    // the QC tick: saved at once; it does not change which songs are selected
    const ok = event.target.checked;
    qcStore.set(sid, ok).then(() => { songs.fill(); setStatus(ok ? `QC 做好了：${(app.songs.find((x) => x.id === sid) || {}).title || sid}` : "QC 的勾拿掉了"); })
      .catch((error) => { warn(`QC 没有存到：${error.message}`); songs.fill(); });
    return;
  }
  if (event.target.type === "checkbox") { event.target.checked ? songs.checked.add(sid) : songs.checked.delete(sid); }
  else if (event.ctrlKey || event.metaKey) { songs.checked.has(sid) ? songs.checked.delete(sid) : songs.checked.add(sid); }
  else if (event.shiftKey && songs.selected) {
    const ids = songs.shown.map((song) => song.id);
    const [a, b] = [ids.indexOf(songs.selected), ids.indexOf(sid)].sort((x, y) => x - y);
    songs.checked = new Set(ids.slice(a, b + 1));
  } else { songs.checked = new Set([sid]); }
  songs.selected = sid;
  songs.fill();
});
$("s-rows").addEventListener("dblclick", (event) => { const row = event.target.closest("tr"); if (row && row.dataset.id) openSongTab(row.dataset.id); });
$("s-rows").addEventListener("contextmenu", (event) => { const row = event.target.closest("tr"); if (row && row.dataset.id) songs.context(event, row.dataset.id); });
document.querySelector("table.songs thead").addEventListener("click", (event) => {
  const th = event.target.closest("th[data-sort]");
  if (!th) return;
  const key = th.dataset.sort;
  const sortBy = (direction) => { songs.sort = direction ? [key, direction] : null; songs.fill(); };
  // A step's heading holds that step's settings (Lyrics: where the lyrics come from), and sorting.
  if (STEP_SETTINGS[th.dataset.step]) return stepMenu(th, sortBy, th.dataset.step);
  songs.sort = songs.sort && songs.sort[0] === key ? (songs.sort[1] === 1 ? [key, -1] : null) : [key, 1];
  songs.fill();
});

/** A step heading's menu: its choice for every song (Settings), the ticked songs' own
 * choice, what can be done by hand for the selected song, and sorting. */
function stepMenu(th, sortBy, step) {
  const spec = STEP_SETTINGS[step];
  const setting = settingOf(spec);
  const ticked = songs.ids();
  const mark = (on) => (on ? "✓ " : "    ");
  const items = [[`${spec.title}, every song (Settings):`, () => {}, "", true]];
  for (const choice of Object.keys(spec.labels)) {
    items.push([`${mark(choice === setting)}${spec.labels[choice]}`, () => setStepSetting(step, choice)]);
  }
  if (ticked.length) {
    const own = new Set(ticked.map((sid) => (app.songs.find((song) => song.id === sid) || {})[spec.column] || ""));
    const one = own.size === 1 ? [...own][0] : null;
    items.push("-", [`The ${ticked.length} ticked song(s) only:`, () => {}, "", true]);
    for (const choice of Object.keys(spec.labels)) {
      items.push([`${mark(one === choice)}${spec.labels[choice]}`, () => setSongsStep(step, ticked, choice)]);
    }
    items.push([`${mark(one === "")}As in Settings`, () => setSongsStep(step, ticked, "")]);
  }
  const sid = songs.selected || (ticked.length === 1 ? ticked[0] : null);
  const song = sid && app.songs.find((row) => row.id === sid);
  if (song) {
    const name = song.title || sid;
    const byHand = {
      "Lyrics": [[`Give "${name}" a lyrics file… (Details)`, () => songs.details(song)], [`Type or paste the lyrics of "${name}"… (subtitle editor, Lyrics ▾)`, () => openSongTab(sid)]],
      "Transcribed": [[`Write down the singing of "${name}" again… (subtitle editor, Auto lyrics; its Model box)`, () => openSongTab(sid)]],
      "On-screen text": [[`Choose which text of "${name}" goes… (subtitle editor, Text row)`, () => openSongTab(sid)], [`Blur the lyrics of "${name}" always, when found, or never… (Details)`, () => songs.details(song)]],
    }[step] || [];
    if (byHand.length) items.push("-", ...byHand);
  }
  items.push("-", ["Sort A → Z", () => sortBy(1)], ["Sort Z → A", () => sortBy(-1)], ["No sorting", () => sortBy(0)]);
  menu(th, items);
}

/** A step's choice for every song, kept in the settings. */
async function setStepSetting(step, choice) {
  const spec = STEP_SETTINGS[step];
  try {
    const form = await engine("settings_form", {});
    await engine("settings_save", { text: form.text, changes: [[spec.section, spec.key, choice]] });
    await loadConfig();
    songs.fill();
    const hint = step === "Lyrics" && choice === "manual" ? " — give each song a lyrics file (Details) or type them in its subtitle editor" : "";
    setStatus(`${step} for every song: ${spec.labels[choice]}${hint}. Songs with their own choice keep it; it is used ${spec.when}.`);
  } catch (error) { warn(`The setting could not be saved: ${error.message}`); }
}

/** The ticked songs' own choice for a step ("" follows the setting). */
async function setSongsStep(step, ids, choice) {
  const spec = STEP_SETTINGS[step];
  const rows = await freshRows();
  for (const row of rows) if (ids.includes(row.id)) row[spec.column] = choice;
  const fields = app.fields.includes(spec.column) ? app.fields : [...app.fields, spec.column];
  try {
    await engine("save_songs", { fields, songs: rows });
    await songs.load();
    setStatus(`${step} for ${ids.length} song(s): ${choice ? spec.labels[choice] : "as in Settings"}. It is used ${spec.when}.`);
  } catch (error) { warn(`The songs could not be saved: ${error.message}`); }
}
$("s-add").onclick = () => songs.addMenu();
$("s-subtitles").onclick = () => { const sid = songs.one(); if (sid) openSongTab(sid); };
$("s-all").onclick = () => songs.runSelected("all", "Run all steps for", false);
$("s-play").onclick = () => songs.play();
$("s-sayatoo").onclick = () => songs.sayatoo();
$("s-sy-remake").onclick = () => songs.sayatooRemake();
$("s-details").onclick = () => { const sid = songs.one(); if (sid) songs.details(app.songs.find((row) => row.id === sid)); };
$("s-remove").onclick = () => songs.remove();
$("s-showlog").addEventListener("change", (event) => { $("s-log").classList.toggle("hidden", !event.target.checked); try { localStorage.setItem("pk.showlog", event.target.checked ? "1" : ""); } catch (_) { /* no storage */ } });
try { if (localStorage.getItem("pk.showlog")) { $("s-showlog").checked = true; $("s-log").classList.remove("hidden"); } } catch (_) { /* no storage */ }

// --------------------------------------------------------------------- runs

const run = {
  running: false, next: 0, working: {}, owner: null, onFinish: null, timer: null,
  /** Start a polykara-cli run; `owner` (a song id) gets its output in its editor log. */
  async start(args, owner, onFinish) {
    if (this.running) { await info("PolyKara is still working on something. Wait for it to finish, or press Stop."); return false; }
    try {
      const answer = await api("/api/run", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ args }) });
      this.next = answer.from;
      this.running = true;
      this.owner = owner || null;
      this.onFinish = onFinish || null;
      this.poll();
      return true;
    } catch (error) { await warn(error.message); return false; }
  },
  async poll() {
    clearTimeout(this.timer);
    let state;
    try { state = await api(`/api/run?from=${this.next}`); } catch (_) { this.timer = setTimeout(() => this.poll(), 3000); return; }
    this.next = state.next;
    if (state.lines.length) {
      const text = state.lines.join("\n") + "\n";
      const log = $("s-log");
      const atEnd = log.scrollTop + log.clientHeight >= log.scrollHeight - 20;
      log.textContent += text;
      if (log.textContent.length > 400000) log.textContent = log.textContent.slice(-300000);
      if (atEnd) log.scrollTop = log.scrollHeight;
      if (this.owner) window.Editor.runOutput(this.owner, state.lines);
      for (const line of state.lines) {
        const step = /^>> (\S+) (\S+)$/.exec(line);
        if (step) { for (const sid of Object.keys(this.working)) if (this.working[sid] !== "queued" && sid !== step[2]) delete this.working[sid]; this.working[step[2]] = STEP_NAMES[step[1]] || `${step[1]}…`; }
      }
    }
    const wasRunning = this.running;
    this.running = state.running;
    $("stop").classList.toggle("hidden", !state.running);
    $("progress").classList.toggle("hidden", !state.running);
    if (state.running) {
      const doing = state.step ? `${state.song}: ${STEP_NAMES[state.step] || state.step}` : `polykara-cli ${state.args.join(" ")}`;
      let percent = state.percent;
      if (state.all) {
        const whole = Math.min(100, Math.round(((state.done - 1 + (state.percent || 0) / 100) / state.all) * 100));
        setStatus(`All steps ${Math.max(0, whole)}% — ${doing}${state.percent != null ? ` (${state.percent}%)` : ""}`);
        percent = whole;
      } else setStatus(`${doing}${state.percent != null ? ` ${state.percent}%` : ""}`);
      if (percent != null) $("progress").value = percent; else $("progress").removeAttribute("value");
      if (state.song && this.working[state.song] && state.percent != null) this.working[state.song] = `${(STEP_NAMES[state.step] || state.step)} ${state.percent}%`;
    }
    if (wasRunning && !state.running) {
      const ok = state.exit === 0;
      setStatus(ok ? "Finished" : state.exit === "stopped" ? "Stopped" : `Finished with problems (exit code ${state.exit}) — see the log`);
      this.working = {};
      const finish = this.onFinish;
      this.onFinish = null;
      this.owner = null;
      await songs.load().catch(() => {});
      if (finish) finish(ok);
    } else if (state.running) {
      // Songs finish one by one in a run: their Video column follows, not only at the end.
      if (Date.now() - (this.listed || 0) > 8000) {
        this.listed = Date.now();
        await songs.load().catch(() => {});
      } else songs.fill();
    }
    this.timer = setTimeout(() => this.poll(), state.running ? 1000 : 5000);
  },
};
$("stop").onclick = () => api("/api/run/stop", { method: "POST" }).catch((error) => warn(error.message));

// ----------------------------------------------------------------- settings

const settings = {
  loaded: false, text: "", tabs: [], current: 0, changes: new Map(), raw: false,
  async load(text) {
    const value = await engine("settings_form", text == null ? {} : { text });
    this.loaded = true;
    this.text = value.text;
    this.tabs = value.tabs;
    this.changes.clear();
    $("set-error").textContent = value.error || "";
    $("set-text").value = value.text;
    if (value.error) this.showRaw(true);
    this.fill();
  },
  fill() {
    $("set-tabs").innerHTML = this.tabs.map((tab, index) => `<div data-i="${index}" class="${index === this.current ? "on" : ""}">${escapeHtml(tab.name)}</div>`).join("");
    const tab = this.tabs[this.current];
    $("set-fields").innerHTML = tab ? tab.sections.map((section) => this.section(section)).join("") : "";
    $("set-changed").textContent = this.changes.size ? `${this.changes.size} change(s) not saved` : "";
    $("set-fields").querySelectorAll("[data-key]").forEach((control) => {
      const update = () => {
        const [section, key] = control.dataset.key.split("\u0001");
        let value = control.type === "checkbox" ? control.checked : control.value;
        if (control.dataset.kind === "colour-picker") {
          const text = control.parentElement.querySelector("input[type=text]");
          text.value = hexToAss(control.value, text.value);
          value = text.value;
        }
        if (control.dataset.kind === "list") value = String(value).split(",").map((item) => item.trim()).filter(Boolean);
        this.changes.set(`${section}\u0001${key}`, [section, key, value]);
        control.closest(".field").classList.add("changed");
        $("set-changed").textContent = `${this.changes.size} change(s) not saved`;
      };
      control.addEventListener(control.tagName === "SELECT" || control.type === "checkbox" || control.type === "color" ? "change" : "input", update);
    });
    $("set-fields").querySelectorAll("[data-apply]").forEach((button) => button.onclick = () => {
      const [section, key, value] = JSON.parse(button.dataset.apply);
      this.changes.set(`${section}\u0001${key}`, [section, key, value]);
      button.textContent = "Will be set when you save";
      button.disabled = true;
      $("set-changed").textContent = `${this.changes.size} change(s) not saved`;
    });
  },
  section(section) {
    let html = `<section><h4>${escapeHtml(section.title)}</h4>`;
    for (const note of section.notes || []) html += `<div class="note">${escapeHtml(note)}</div>`;
    for (const advice of section.advice || []) {
      html += `<div class="advice"><div><strong>${escapeHtml(advice.what)}</strong>: ${escapeHtml(advice.value)} ${advice.set ? `<span class="muted">(set)</span>` : `<button data-apply='${escapeHtml(JSON.stringify([advice.section, advice.key, advice.value]))}'>Use this</button>`}</div><div class="note">${escapeHtml(advice.why)}${advice.set ? "" : ` Now: ${escapeHtml(advice.current || "(not set)")}.`}</div></div>`;
    }
    for (const field of section.fields || []) {
      const id = `${section.id}\u0001${field.key}`;
      const pending = this.changes.get(id);
      const value = pending ? pending[2] : field.value;
      const key = escapeHtml(id);
      let control;
      switch (field.kind) {
        case "bool": control = `<input type="checkbox" data-key="${key}" ${value ? "checked" : ""}>`; break;
        case "choice": control = `<select data-key="${key}">${(field.choices.includes(String(value)) ? field.choices : [String(value), ...field.choices]).map((choice) => `<option ${String(choice) === String(value) ? "selected" : ""} value="${escapeHtml(choice)}">${escapeHtml(choice === "" ? "(empty)" : choice)}</option>`).join("")}</select>`; break;
        case "number": control = `<input type="text" inputmode="decimal" data-key="${key}" value="${escapeHtml(value)}" style="width: 140px">`; break;
        case "list": control = `<input type="text" data-key="${key}" data-kind="list" value="${escapeHtml(Array.isArray(value) ? value.join(", ") : value)}">`; break;
        case "colour": {
          const hex = assToHex(String(value));
          control = `<span class="colour">${hex ? `<input type="color" data-key="${key}" data-kind="colour-picker" value="${hex}">` : ""}<input type="text" data-key="${key}" value="${escapeHtml(value)}" style="width: 160px">${(field.choices || []).length ? `<span class="muted">or ${field.choices.map(escapeHtml).join(", ")}</span>` : ""}</span>`;
          break;
        }
        default: control = `<input type="text" data-key="${key}" value="${escapeHtml(value)}">`;
      }
      html += `<div class="field ${field.wide ? "wide" : ""} ${pending ? "changed" : ""}"><label title="${escapeHtml(field.help)}">${escapeHtml(field.label)}</label>${control}${field.help ? `<div class="help">${escapeHtml(field.help)}</div>` : ""}</div>`;
    }
    return html + "</section>";
  },
  showRaw(on) {
    this.raw = on;
    $("set-form").classList.toggle("hidden", on);
    $("set-text").classList.toggle("hidden", !on);
    $("set-raw").textContent = on ? "Back to the form" : "Edit the file";
  },
  async save() {
    try {
      const value = this.raw
        ? await engine("settings_save", { text: $("set-text").value, changes: [] })
        : await engine("settings_save", { text: this.text, changes: [...this.changes.values()] });
      this.text = value.text;
      this.tabs = value.tabs;
      this.changes.clear();
      $("set-text").value = value.text;
      $("set-error").textContent = value.error || "";
      this.fill();
      setStatus("Settings saved: they apply to the next video.");
      loadConfig();
    } catch (error) { warn(`The settings could not be saved: ${error.message}`); }
  },
};
$("set-tabs").addEventListener("click", (event) => { const tab = event.target.closest("[data-i]"); if (tab) { settings.current = Number(tab.dataset.i); settings.fill(); } });
$("set-save").onclick = () => settings.save();
$("set-undo").onclick = () => settings.load();
$("set-raw").onclick = async () => {
  if (settings.raw) { await settings.load($("set-text").value); settings.showRaw(false); }
  else { if (settings.changes.size) $("set-text").value = (await engine("settings_apply", { text: settings.text, changes: [...settings.changes.values()] })).text; settings.showRaw(true); }
};

/** "&HAABBGGRR" (ASS) as "#RRGGBB", or "" when it is not a colour. */
function assToHex(value) {
  const match = /^&H([0-9A-Fa-f]{2})?([0-9A-Fa-f]{2})([0-9A-Fa-f]{2})([0-9A-Fa-f]{2})&?$/.exec(value.trim());
  return match ? `#${match[4]}${match[3]}${match[2]}`.toLowerCase() : "";
}
/** "#RRGGBB" as ASS, keeping the alpha of `previous`. */
function hexToAss(hex, previous) {
  const alpha = (/^&H([0-9A-Fa-f]{2})[0-9A-Fa-f]{6}/.exec(previous || "") || [, "00"])[1];
  return `&H${alpha}${hex.slice(5, 7)}${hex.slice(3, 5)}${hex.slice(1, 3)}`.toUpperCase();
}

// --------------------------------------------------------------------- help

const help = {
  loaded: false,
  async load() {
    const value = await api("/api/help");
    this.loaded = true;
    $("h-text").textContent = value.text;
    $("h-version").textContent = `PolyKara ${value.version}`;
    $("h-logout").classList.toggle("hidden", !value.password);
  },
};
$("h-setup").onclick = () => run.start(["setup"]);
$("h-check").onclick = () => run.start(["check"]);
$("h-logout").onclick = async () => { await api("/api/logout", { method: "POST" }); location.href = "/login"; };

// --------------------------------------------------------------------- start

async function loadConfig() {
  try {
    app.config = await api("/api/config");
    const dark = app.config?.app?.dark;
    document.documentElement.dataset.theme = dark === true ? "dark" : dark === false ? "light" : "";
  } catch (_) { /* the defaults */ }
}

window.PK = { languageLabel, $, api, engine, upload, pickFile, menu, info, warn, confirmBox, openDialog, withCredits, dialogMessage, escapeHtml, setStatus, run, songs, app, openSongTab, showTab, LANGUAGES };

(async () => {
  await loadConfig();
  await songs.load().catch((error) => warn(`The song list could not be read: ${error.message}`));
  run.poll();
  // A link may name the tab to open: #settings, #help or #song=<id>.
  const wanted = decodeURIComponent(location.hash.slice(1));
  if (wanted === "settings" || wanted === "help") showTab(wanted);
  else if (wanted === "race") showTab("songs");      // the 制作 tab is now part of Songs
  else if (wanted.startsWith("song=") && app.songs.some((song) => song.id === wanted.slice(5))) openSongTab(wanted.slice(5));
})();
