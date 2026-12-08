// PolyKara web app: the subtitle editor, as in PolyKara.exe. Lyrics on the left,
// the video in the middle, the log on the right, the timeline below. Timing by
// hand works as in the desktop editor (hold Space on each word); Auto lyrics,
// Save and Make video run the same engine commands and pipeline steps.
"use strict";
(() => {
const { languageLabel, $, api, engine, upload, pickFile, menu, info, warn, confirmBox, openDialog, escapeHtml, setStatus, run, songs, app } = window.PK;

const MIN_TOKEN_MS = 30, OPEN_TOKEN_MS = 400, HISTORY = 200;
const PASS_MODELS = [["Automatic (by language)", "auto"], ["Qwen3-ASR (most languages)", "qwen3-asr"], ["FireRedASR2-AED (Chinese, Hokkien, English)", "firered"], ["whisper.cpp", "whisper"]];
const PASS_LANGUAGES = ["en", "zh", "yue", "nan", "ja", "ko", "ms", "id", "th", "vi", "tl", "hi", "ta", "es", "fr", "de"];
const LINE_CHOICES = [["latin", "Lines in Latin letters (English, Malay…)"], ["chinese", "Lines in Chinese characters"], ["kana", "Lines with kana (Japanese)"], ["korean", "Lines in Korean"], ["untimed", "Lines not timed yet"], ["from", "From the selected line to the end"], ["current", "The selected line"]];
const EXPORTS = [["kas", "卡拉字幕精灵 / SAYATOO (.kas)"], ["ass", "ASS subtitles (Aegisub)"], ["lrc", "LRC with word times"], ["srt", "SRT subtitles"], ["krc", "KRC (KuGou)"], ["ksc", "KSC (KTV)"]];
// Timeline rows (CSS pixels): ruler, sound wave, then one lane per singer.
// SAYATOO-style timeline (testing): each singer has two rows, the lines take turns on them like the two
// KTV lines on screen. A line is a box: its words are cells, the time between two words is an empty cell
// (empty is allowed, as in SAYATOO), and the dark band under the cells holds the whole line.
const ROW = 34, LANE = ROW * 2, RULER = 22, WAVE = 56, NAMES = 70;
const CELL_TOP = 2, CELL_H = 21, BAND_TOP = 23, BAND_H = 9, EDGE_PX = 5, TOUCH_MS = 60;
const SAYA = { box: "#0b1631", border: "#2f3f63", cell: "#13234a", seam: "#3a4c70", gap: "#2a3c60", text: "#d6deee",
  band: "#060d1f", picked: "#d6c21c", pickedCell: "#2d5bb8" };

const sessions = new Map();
let s = null; // the session shown
const video = $("e-video");

// ------------------------------------------------------------- the session

function newSession(sid) {
  return { sid, row: {}, lines: [], history: [], cursor: null, selected: null, holding: null, dirty: false, version: 0, label: "", sources: [], language: "", sung: "#ff0000",
    log: [], peaks: [], peakRate: 100, viewStart: 0, msPerPx: 20, follow: true, duration: 0, picture: null, run: null, pass: null, loaded: false, keyMode: "hold", delay: 150 };
}

const timed = (token) => token.start != null && token.end != null;
function span(line) {
  let low = null, high = null;
  for (const token of line.tokens) if (timed(token)) { low = low == null ? token.start : Math.min(low, token.start); high = high == null ? token.end : Math.max(high, token.end); }
  if (low != null) return [low, high];
  return line.start != null ? [line.start, line.end ?? line.start + 2000] : null;
}
/** First start and last end of the timed words of a line, or null. */
function timedSpan(line) {
  let low = null, high = null;
  for (const token of line.tokens) if (timed(token)) { low = low == null ? token.start : Math.min(low, token.start); high = high == null ? token.end : Math.max(high, token.end); }
  return low == null ? null : [low, high];
}
const started = (line) => line.tokens.some((token) => token.start != null);
const lineText = (line) => line.tokens.map((token) => token.text).join("");
function firstUntimed(lines) {
  for (let li = 0; li < lines.length; li++) for (let ti = 0; ti < lines[li].tokens.length; ti++) if (!timed(lines[li].tokens[ti])) return [li, ti];
  return lines.length ? [0, 0] : null;
}
function following(lines, [li, ti]) {
  if (ti + 1 < (lines[li]?.tokens.length || 0)) return [li, ti + 1];
  return li + 1 < lines.length ? [li + 1, 0] : null;
}
function previous(lines, place) {
  if (!place) { const last = lines.length - 1; return last >= 0 && lines[last].tokens.length ? [last, lines[last].tokens.length - 1] : null; }
  const [li, ti] = place;
  if (ti > 0) return [li, ti - 1];
  if (li > 0 && lines[li - 1].tokens.length) return [li - 1, lines[li - 1].tokens.length - 1];
  return null;
}
const tokenAt = (place) => place ? s.lines[place[0]]?.tokens[place[1]] : null;
const clone = (lines) => JSON.parse(JSON.stringify(lines));

function remember() {
  s.history.push([clone(s.lines), s.cursor]);
  if (s.history.length > HISTORY) s.history.shift();
  s.dirty = true;
  s.version++;
}
function replaceLines(lines, cursor) {
  remember();
  s.lines = lines;
  s.cursor = cursor && tokenAt(cursor) ? cursor : firstUntimed(lines);
  s.selected = null;
  s.picked = new Set();
  s.holding = null;
  changed(true);
}
function undo() {
  const last = s.history.pop();
  if (!last) return;
  [s.lines, s.cursor] = last;
  s.holding = null;
  s.selected = null;
  s.picked = new Set();
  s.version++;
  changed(true);
}
function closeOpen(lines) {
  for (const line of lines) line.tokens.forEach((token, ti) => {
    if (token.start != null && token.end == null) {
      const after = line.tokens[ti + 1]?.start;
      token.end = after != null && after > token.start ? after : token.start + OPEN_TOKEN_MS;
    }
  });
}

function press(at) {
  const place = s.cursor;
  if (!tokenAt(place)) return;
  remember();
  const [li, ti] = place;
  const line = s.lines[li];
  if (s.keyMode === "tap" && ti > 0) {
    const before = line.tokens[ti - 1];
    if (before.start != null && before.end == null) before.end = Math.max(at, before.start + MIN_TOKEN_MS);
  }
  for (const later of line.tokens.slice(ti + 1)) if (later.start != null && later.start < at) { later.start = null; later.end = null; }
  line.tokens[ti].start = at;
  line.tokens[ti].end = null;
  const last = ti + 1 === line.tokens.length;
  if (s.keyMode === "hold" || last) s.holding = place;
  else s.cursor = following(s.lines, place);
  s.selected = place;
}
function release(at) {
  const place = s.holding;
  if (!place) return;
  s.holding = null;
  const token = tokenAt(place);
  if (token && token.start != null) token.end = Math.max(at, token.start + MIN_TOKEN_MS);
  s.cursor = following(s.lines, place);
}
function stepBack() {
  if (s.holding) return;
  const place = previous(s.lines, s.cursor);
  const token = tokenAt(place);
  if (!token) return;
  remember();
  const start = token.start;
  token.start = token.end = null;
  s.cursor = place;
  changed();
  if (start != null) seek(start - 2000);
}
function moveTokens(tokens, delta) { for (const token of tokens) { if (token.start != null) token.start = Math.max(0, token.start + delta); if (token.end != null) token.end = Math.max(0, token.end + delta); } }
function nudge(delta) {
  const token = tokenAt(s.selected);
  if (!token || !timed(token)) return;
  remember();
  moveTokens([token], delta);
  changed();
}
function nudgeLine(delta) {
  const li = (s.selected || s.cursor || [])[0];
  if (li == null || !s.lines[li].tokens.some(timed)) return;
  remember();
  moveTokens(s.lines[li].tokens, delta);
  changed();
}
function shiftAll(delta) {
  const starts = s.lines.flatMap((line) => line.tokens.filter((token) => token.start != null).map((token) => token.start));
  if (!starts.length) return;
  delta = Math.max(delta, -Math.min(...starts));
  if (!delta) return;
  remember();
  for (const line of s.lines) { moveTokens(line.tokens, delta); if (line.start != null) line.start = Math.max(0, line.start + delta); if (line.end != null) line.end = Math.max(0, line.end + delta); }
  changed();
  setStatus(`All lines ${delta < 0 ? "earlier" : "later"} by ${Math.abs(delta)} ms`);
}
function clearLine() {
  const li = (s.selected || s.cursor || [])[0];
  if (li == null) return;
  remember();
  for (const token of s.lines[li].tokens) token.start = token.end = null;
  s.lines[li].start = s.lines[li].end = null;
  s.cursor = [li, 0];
  changed();
}

/** The script a line is written in (as PolyKara tells it). */
function scriptOf(text) {
  let latin = 0, han = 0, kana = 0, hangul = 0;
  for (const c of text) {
    const code = c.codePointAt(0);
    if ((code >= 0x3040 && code <= 0x30ff) || (code >= 0x31f0 && code <= 0x31ff)) kana++;
    else if ((code >= 0xac00 && code <= 0xd7af) || (code >= 0x1100 && code <= 0x11ff) || (code >= 0x3130 && code <= 0x318f)) hangul++;
    else if ((code >= 0x3400 && code <= 0x4dbf) || (code >= 0x4e00 && code <= 0x9fff) || (code >= 0xf900 && code <= 0xfaff) || code >= 0x20000) han++;
    else if (/\p{L}/u.test(c)) latin++;
  }
  latin = Math.floor((latin + 3) / 4);
  if (kana > 0 && kana * 3 >= han) return "kana";
  const best = [["latin", latin], ["chinese", han], ["korean", hangul]].reduce((a, b) => (b[1] > a[1] ? b : a));
  return best[1] > 0 ? best[0] : null;
}
function chosenLines(choice) {
  const lines = s.lines, cursor = (s.selected || s.cursor || [])[0];
  if (choice === "current") return cursor != null ? [cursor] : [];
  if (choice === "from") return cursor != null ? lines.map((_, li) => li).slice(cursor) : [];
  if (choice === "untimed") return lines.map((line, li) => (started(line) ? -1 : li)).filter((li) => li >= 0);
  return lines.map((line, li) => (scriptOf(lineText(line)) === choice ? li : -1)).filter((li) => li >= 0);
}
function languageFor(choice, song) {
  song = (song || "").trim().toLowerCase();
  if (choice === "latin" && !["ms", "id", "tl", "vi", "es", "fr", "de"].includes(song)) return "en";
  if (choice === "chinese" && !["zh", "yue", "nan"].includes(song)) return "zh";
  if (choice === "kana") return "ja";
  if (choice === "korean") return "ko";
  return song;
}
/** The lines with each run of `chosen` replaced by the heard lines sung between the lines kept around it. */
function replaceWithHeard(lines, chosen, heard) {
  const out = [];
  for (let li = 0; li < lines.length;) {
    if (!chosen.includes(li)) { out.push(lines[li]); li++; continue; }
    const first = li;
    while (li < lines.length && chosen.includes(li)) li++;
    const after = first > 0 ? (span(lines[first - 1]) || [, -Infinity])[1] : -Infinity;
    const before = li < lines.length ? (span(lines[li]) || [Infinity])[0] : Infinity;
    out.push(...heard.filter((line) => { const at = span(line); return at && at[0] >= after && at[0] < before; }));
  }
  return out;
}

// --------------------------------------------------------------- opening

async function open(sid) {
  s = sessions.get(sid);
  if (!s) { s = newSession(sid); sessions.set(sid, s); }
  $("e-log").textContent = s.log.join("\n");
  if (!s.loaded) await load();
  else { drawLines(); showPicture(); }
  fillModels();
  drawAll();
}

async function load(keepLog) {
  const sid = s.sid;
  setStatus(`Opening ${sid}…`);
  let value;
  try { value = await engine("load", { id: sid }); } catch (error) { setStatus(""); return warn(error.message); }
  if (s.sid !== sid) return;
  s.loaded = true;
  s.row = value.row;
  s.lines = value.lines;
  normalizeSingers(s.lines);
  s.history = [];
  // SongHub Studio: the song's title card, singer colours and font, as Project Race will make the video
  s.info = null;
  if (window.pywebview && window.pywebview.api) {
    window.pywebview.api.song_info(sid).then((info) => { if (s.sid === sid && info && info.race) { s.info = info; s.font = info.font || ""; showStudioButtons(); drawAll(); } }).catch(() => {});
  }
  s.dirty = false;
  s.cursor = firstUntimed(s.lines);
  s.selected = s.holding = null;
  s.language = value.language;
  s.sung = value.sung_colour || "#ff0000";
  s.library = value.library;
  s.label = value.label;
  s.sources = value.sources || [];
  // The video's own lyrics, blurred here as in the video made: [x, y, width, height, video height].
  s.cover = Array.isArray(value.cover) && value.cover.length === 5 ? value.cover : null;
  const editor = app.config?.editor || {};
  s.keyMode = editor.keys === "tap" ? "tap" : "hold";
  s.delay = Math.max(0, Math.min(2000, Number(editor.reaction_delay_ms ?? 150)));
  $("e-title").textContent = `${s.row.title || sid}${s.row.artist ? ` — ${s.row.artist}` : ""}`;
  $("e-source").textContent = value.label ? `Lyrics: ${value.label}` : "";
  if (!keepLog) {
    s.log = [];
    if (s.sources.length) logLine("Lyrics sources:");
    for (const source of s.sources) logLine(`  ${source.label || source.name}: ${source.site || source.file}${source.used ? "  ← used" : ""}`);
  }
  if (value.problem) logLine(value.problem);
  setStatus(s.lines.length ? `${s.lines.length} lines` : "No lyrics yet: press Auto lyrics");
  fetchReadings();
  drawLines();
  showPicture();
  api(`/api/peaks/${encodeURIComponent(sid)}`).then((peaks) => { if (s.sid === sid) { s.peaks = peaks.peaks; s.peakRate = peaks.rate; drawTimeline(); } }).catch(() => {});
  loadText(sid);
  fillModels();
}

/** The song's picture: its own file when a browser plays it, else a copy being made (sound meanwhile). */
async function showPicture() {
  const sid = s.sid;
  let state;
  try { state = await api(`/api/picture/${encodeURIComponent(sid)}`); } catch (_) { return; }
  if (s.sid !== sid) return;
  const message = $("e-message");
  const wanted = state.state === "ready" ? state.url : state.state === "making" ? `/media/audio/${encodeURIComponent(sid)}` : "";
  if (wanted && !video.src.endsWith(wanted)) {
    const at = video.src ? video.currentTime : 0;
    video.src = wanted;
    video.addEventListener("loadedmetadata", () => { if (at) video.currentTime = at; }, { once: true });
  }
  message.textContent = state.state === "making" ? `${state.message} The sound plays meanwhile.` : state.state === "ready" ? "" : state.message;
  if (state.state === "making") setTimeout(() => { if (s && s.sid === sid) showPicture(); }, 3000);
}

function logLine(text) {
  s.log.push(text);
  if (s.log.length > 4000) s.log.splice(0, s.log.length - 4000);
  const log = $("e-log");
  const atEnd = log.scrollTop + log.clientHeight >= log.scrollHeight - 20;
  log.textContent = s.log.join("\n");
  if (atEnd) log.scrollTop = log.scrollHeight;
}

async function fillModels() {
  // The AI steps, each with its models and the one suggested for this song's language.
  try {
    s.steps = await engine("ai_steps", { language: s.row.language || s.language || "" });
  } catch (_) {
    return;
  }
  s.choices = s.choices || {};
  const step = $("e-step");
  const kept = step.value || "transcribe";
  step.innerHTML = s.steps.map((item) => `<option value="${item.id}">${escapeHtml(item.name)}</option>`).join("");
  step.value = s.steps.some((item) => item.id === kept) ? kept : s.steps[0].id;
  showStepModels();
}

/** The Model box for the chosen step: its models, the suggested one marked, and why. */
function showStepModels() {
  const item = (s.steps || []).find((step) => step.id === $("e-step").value);
  if (!item) return;
  // The buttons follow the step: Auto lyrics with the steps that make the lyrics,
  // Auto timing with Word timing, Lyrics with Final lyrics.
  $("e-auto").classList.toggle("hidden", !["languages", "vocals", "transcribe", "lyrics"].includes(item.id));
  $("e-autotime").classList.toggle("hidden", item.id !== "timing");
  $("e-lyrics").classList.toggle("hidden", item.id !== "lyrics");
  const name = (value) => (item.models.find(([key]) => key === value) || [, value])[1];
  $("e-model").innerHTML = item.models.map(([value, label]) => `<option value="${value}">${escapeHtml(label)}${value === item.suggested ? " (suggested)" : ""}</option>`).join("");
  $("e-model").value = s.choices[item.id] || "auto";
  const using = s.choices[item.id] && s.choices[item.id] !== "auto" ? `Using ${name(s.choices[item.id])} from here. ` : "";
  $("e-why").textContent = `${using}Suggested: ${name(item.suggested)}: ${item.why}.`;
  $("e-why").title = $("e-why").textContent;
}

/** The models chosen here for this song's runs: --model step=model for each step not left on Automatic. */
function modelArgs(except) {
  return Object.entries(s.choices || {}).filter(([step, model]) => model && model !== "auto" && step !== except).flatMap(([step, model]) => ["--model", `${step}=${model}`]);
}

// ----------------------------------------------------------------- lyrics

function drawLines() {
  const box = $("e-lines");
  if (!s.lines.length) { box.innerHTML = `<div class="note" style="padding: 10px">No lyrics yet. Press Auto lyrics to find them (or to write down what is sung), or Lyrics ▾ to type or paste them.</div>`; return; }
  const [cl, ct] = s.cursor || [-1, -1];
  const [sl, st] = s.selected || [-1, -1];
  box.innerHTML = s.lines.map((line, li) => {
    const spans = line.tokens.map((token, ti) => {
      const kind = timed(token) ? "timed" : token.start != null ? "started" : "";
      const mark = li === cl && ti === ct ? " cursor" : li === sl && ti === st ? " picked" : "";
      return `<span class="w ${kind}${mark}" data-t="${ti}">${escapeHtml(token.text)}</span>`;
    });
    // The readings over their words (Romanization… or R changes them).
    const shown = readingsKnown.get(readingKey(line));
    const words = shown && shown.some((reading) => reading)
      ? readingGroups(line, shown).map(([from, to, , reading]) => (reading ? `<ruby>${spans.slice(from, to).join("")}<rt>${escapeHtml(reading)}</rt></ruby>` : spans.slice(from, to).join(""))).join("")
      : spans.join("");
    return `<div class="ln${li === cl ? " cur" : ""}${s.picked && s.picked.has(li) ? " multi" : ""}" data-l="${li}"><span class="num">${li + 1}</span><span class="words">${line.speaker ? `<span class="who">${escapeHtml(line.speaker)}</span>` : ""}${words}</span></div>`;
  }).join("");
  const current = box.querySelector(".ln.cur");
  if (current && s.scroll !== false) {
    const top = current.offsetTop - box.offsetTop, bottom = top + current.offsetHeight;
    if (top < box.scrollTop || bottom > box.scrollTop + box.clientHeight) box.scrollTop = top - box.clientHeight / 3;
  }
}

function changed(lines) {
  drawLines();
  if (lines) fetchReadings();
  drawTimeline();
  drawOverlay();
  $("e-save").textContent = s.dirty ? "Save •" : "Save";
  if (lines) { $("e-source").textContent = "Lyrics: changed here, not saved yet"; }
}

// Several lines picked at once (SAYATOO): Ctrl+A all, Shift+click a range, Ctrl+click one more / one less.
// The page's own text is never selected (Ctrl+A used to turn the whole page blue).
(() => {
  const css = document.createElement("style");
  css.textContent = "#e-lines { user-select: none; } #e-lines .ln.multi { background: rgba(80, 140, 255, 0.28); }";
  document.head.appendChild(css);
})();
const pickedLines = () => [...(s.picked || [])].filter((li) => li < s.lines.length).sort((a, b) => a - b);
function pickLines(lis, message) {
  s.picked = new Set(lis);
  changed();
  if (message !== false) setStatus(s.picked.size > 1 ? `选中 ${s.picked.size} 行：拖其中一行的深色带 = 一起移动；右键 = 一起删除 / 清除时间 / 改歌手。Esc 取消` : "");
}
/** Shift / Ctrl on a click: change the picked lines; true when the click was used for that. */
function pickByClick(event, li, keepIfPicked) {
  if (!event.shiftKey && !(event.ctrlKey || event.metaKey)) {
    // grabbing one of the picked lines (to drag them all) keeps the others picked
    if (s.picked && s.picked.size && !(keepIfPicked && s.picked.has(li))) s.picked = new Set();
    return false;
  }
  const set = new Set(s.picked || []);
  if (event.shiftKey) {
    const from = s.anchor ?? (s.selected || s.cursor || [li])[0];
    for (let i = Math.min(from, li); i <= Math.max(from, li); i++) set.add(i);
  } else if (set.has(li)) set.delete(li);
  else { set.add(li); if (set.size === 1 && s.selected && s.selected[0] !== li) set.add(s.selected[0]); }
  s.anchor = s.anchor ?? li;
  pickLines([...set]);
  return true;
}
$("e-lines").addEventListener("mousedown", (event) => { if (event.shiftKey) event.preventDefault(); });
$("e-lines").addEventListener("click", (event) => {
  const word = event.target.closest(".w"), line = event.target.closest(".ln");
  if (!line || s.editing != null) return;
  const li = Number(line.dataset.l);
  if (pickByClick(event, li)) return;
  s.anchor = li;
  const ti = word ? Number(word.dataset.t) : 0;
  s.cursor = [li, ti];
  s.selected = [li, ti];
  const token = s.lines[li].tokens[ti];
  const at = token?.start ?? span(s.lines[li])?.[0];
  if (at != null) seek(at - (word ? 0 : 1500));
  s.scroll = false;
  changed();
  s.scroll = true;
});
$("e-lines").addEventListener("dblclick", (event) => { const line = event.target.closest(".ln"); if (line) editLine(Number(line.dataset.l), false); });
$("e-lines").addEventListener("contextmenu", (event) => {
  const line = event.target.closest(".ln");
  if (!line) return;
  event.preventDefault();
  const li = Number(line.dataset.l);
  const word = event.target.closest(".w");
  const ti = word ? Number(word.dataset.t) : -1;
  if (s.picked && s.picked.size > 1 && s.picked.has(li)) return menu({ x: event.clientX, y: event.clientY }, groupMenuItems());
  menu({ x: event.clientX, y: event.clientY }, [
    ...(ti >= 0 ? wordMenuItems(li, ti) : []),
    ["Change this line…", () => editLine(li, false), "F2"],
    ["Insert a line below", () => editLine(li + 1, true), "Insert"],
    ["Delete this line", () => deleteLine(li), "Delete"],
    "-",
    ["Split the line before this word", () => splitLine(li, ti), "", ti <= 0],
    ["Join with the next line", () => joinLine(li), "", li + 1 >= s.lines.length],
    ["Who sings it…", () => singer(li)],
    ["Romanization…", () => editReadings(li), "R"],
  ]);
});

/** Change a line's text (or insert one); words not changed keep their timing (the engine's retext). */
async function editLine(li, insert) {
  const line = $("e-lines").querySelector(`.ln[data-l="${li}"]`) || $("e-lines").lastElementChild;
  if (!line && !insert) return;
  const current = insert ? "" : (s.lines[li].speaker ? `[singer: ${s.lines[li].speaker}] ` : "") + lineText(s.lines[li]);
  const input = document.createElement("input");
  input.className = "edit";
  input.value = current;
  const holder = document.createElement("div");
  holder.className = "ln";
  holder.appendChild(input);
  if (insert) (line ? line.after(holder) : $("e-lines").appendChild(holder)); else line.replaceWith(holder);
  s.editing = li;
  input.focus();
  const finish = async (keep) => {
    if (s.editing == null) return;
    s.editing = null;
    const text = input.value.trim();
    if (!keep || text === current || (insert && !text)) return drawLines();
    const rows = s.lines.map((row) => (row.speaker ? `[singer: ${row.speaker}] ` : "") + lineText(row));
    if (insert) rows.splice(li, 0, text); else if (text) rows[li] = text; else rows.splice(li, 1);
    try {
      const value = await engine("retext", { lines: s.lines, text: rows.join("\n") });
      replaceLines(value.lines, [Math.min(li, value.lines.length - 1), 0]);
    } catch (error) { warn(error.message); drawLines(); }
  };
  input.addEventListener("keydown", (event) => { event.stopPropagation(); if (event.key === "Enter") finish(true); if (event.key === "Escape") finish(false); });
  input.addEventListener("blur", () => finish(true));
}
function deleteLine(li) {
  if (li < 0 || li >= s.lines.length) return;
  const lines = clone(s.lines);
  lines.splice(li, 1);
  replaceLines(lines, [Math.min(li, lines.length - 1), 0]);
}
function splitLine(li, ti) {
  if (ti <= 0) return;
  const lines = clone(s.lines);
  const line = lines[li];
  const second = { ...line, tokens: line.tokens.slice(ti), start: null, end: null };
  line.tokens = line.tokens.slice(0, ti);
  line.end = null;
  lines.splice(li + 1, 0, second);
  replaceLines(lines, [li + 1, 0]);
}
function joinLine(li) {
  if (li + 1 >= s.lines.length) return;
  const lines = clone(s.lines);
  const [a, b] = [lines[li], lines[li + 1]];
  const last = a.tokens[a.tokens.length - 1];
  if (last && !/\s$/.test(last.text) && /^[\p{Script=Latin}]/u.test(b.tokens[0]?.text || "")) last.text += " ";
  a.tokens.push(...b.tokens);
  a.end = b.end ?? a.end;
  lines.splice(li + 1, 1);
  replaceLines(lines, [li, 0]);
}
// ------------------------------------------- SAYATOO-style word editing (testing)

const latinish = (text) => /[\p{Script=Latin}\p{Script=Cyrillic}\p{Script=Greek}\d]/u.test(text || "");
/** A one-line question; resolves to the text, or null when cancelled. */
function askText(title, note, value) {
  return openDialog(`<h3>${escapeHtml(title)}</h3>${note ? `<div class="note">${escapeHtml(note)}</div>` : ""}<input type="text" id="v" style="width:100%; font-size:16px"><div class="buttons"><button data-x="c">取消</button><button class="primary" data-x="ok">OK</button></div>`, (dialog, close) => {
    const input = dialog.querySelector("#v");
    input.value = value || "";
    setTimeout(() => { input.focus(); input.select(); }, 0);
    const ok = () => close(input.value);
    dialog.querySelector("[data-x=c]").onclick = () => close(null);
    dialog.querySelector("[data-x=ok]").onclick = ok;
    input.addEventListener("keydown", (event) => { event.stopPropagation(); if (event.key === "Enter") ok(); if (event.key === "Escape") close(null); });
  });
}
/** New words written in letters get a space after them; the line's last word has none. Only the words
 *  from `from` to `to` (and the one before them) are touched, so pieces of one split word stay joined. */
function fixSpaces(line, from, to, touchPrev) {
  const tokens = line.tokens;
  for (let i = Math.max(0, touchPrev ? from - 1 : from); i <= Math.min(to, tokens.length - 1); i++) {
    const token = tokens[i], next = tokens[i + 1];
    if (!next) token.text = token.text.replace(/\s+$/, "");
    else if (latinish(token.text) || latinish(next.text)) token.text = token.text.replace(/\s*$/, " ");
  }
}
/** Words of a typed text: by spaces for letters, one per character for Chinese / Japanese / Korean. */
function wordsOf(text) {
  text = text.trim();
  if (!text) return [];
  return text.split(/\s+/).flatMap((part) => (latinish(part) ? [part] : [...part]));
}
/** New tokens for these words, sharing [from, to] by length (no time when there is none). */
function spread(words, from, to) {
  const total = words.reduce((sum, word) => sum + Math.max(1, word.length), 0);
  let at = from;
  return words.map((word) => {
    const token = { text: word, start: null, end: null };
    if (from != null && to != null && to > from) {
      const end = Math.round(at + (to - from) * Math.max(1, word.length) / total);
      token.start = Math.round(at);
      token.end = end;
      at = end;
    }
    return token;
  });
}
/** Insert words before / after word ti, or into the empty cell after it ("gap"). */
async function insertWord(li, ti, where) {
  const text = await askText(where === "gap" ? "在空格里插字" : where === "after" ? "在后面插字" : "在前面插字",
    "可以打几个字（英文用空格分开）。时间会从旁边的字分一半，或放进空格里。", "");
  const words = wordsOf(text || "");
  if (!words.length) return;
  const lines = clone(s.lines), line = lines[li], ref = line.tokens[ti];
  let from = null, to = null, at = ti + (where === "before" ? 0 : 1);
  if (where === "gap") {
    const next = line.tokens.slice(ti + 1).find(timed);
    if (timed(ref) && next) { from = ref.end; to = next.start; }
  } else if (timed(ref)) {
    const mid = Math.round((ref.start + ref.end) / 2);
    if (where === "after") { from = mid; to = ref.end; ref.end = mid; } else { from = ref.start; to = mid; ref.start = mid; }
  }
  line.tokens.splice(at, 0, ...spread(words, from, to));
  fixSpaces(line, at, at + words.length - 1, true);
  replaceLines(lines, [li, at]);
  s.selected = [li, at];
  changed();
}
/** Change a word's text; its time stays (several words share it). */
async function editWord(li, ti) {
  const token = s.lines[li].tokens[ti];
  const text = await askText("改这个字", "时间不变。打几个字会把这段时间分给它们。", token.text.trim());
  if (text == null || text.trim() === token.text.trim()) return;
  const words = text.trim() ? text.trim().split(/\s+/) : [];
  if (!words.length) return deleteWord(li, ti);
  const lines = clone(s.lines), line = lines[li], old = line.tokens[ti];
  line.tokens.splice(ti, 1, ...spread(words, old.start, old.end));
  if (words.length === 1 && old.start != null && old.end == null) line.tokens[ti].start = old.start;
  // spaces between the new words; the last one is joined to the next word as the old one was
  fixSpaces(line, ti, ti + words.length - 2, false);
  const lastNew = line.tokens[ti + words.length - 1];
  lastNew.text = lastNew.text.replace(/\s+$/, "") + (old.text.match(/\s+$/) || [""])[0];
  replaceLines(lines, [li, ti]);
}
function deleteWord(li, ti) {
  const lines = clone(s.lines), line = lines[li];
  const [gone] = line.tokens.splice(ti, 1), before = line.tokens[ti - 1];
  if (!line.tokens.length) lines.splice(li, 1);
  else if (before && !line.tokens[ti]) before.text = before.text.replace(/\s+$/, "");      // now the last word
  else if (before && /\s$/.test(gone.text) && !/\s$/.test(before.text) && latinish(before.text)) before.text += " ";
  replaceLines(lines, [Math.min(li, lines.length - 1), Math.max(0, ti - 1)]);
}
/** Word ti and the next one become one word (from the first's start to the second's end). */
function mergeWord(li, ti) {
  const lines = clone(s.lines), line = lines[li], a = line.tokens[ti], b = line.tokens[ti + 1];
  if (!b) return;
  a.text = a.text.replace(/\s+$/, "") + b.text;
  const starts = [a.start, b.start].filter((v) => v != null), ends = [a.end, b.end].filter((v) => v != null);
  a.start = starts.length ? Math.min(...starts) : null;
  a.end = ends.length ? Math.max(...ends) : null;
  line.tokens.splice(ti + 1, 1);
  replaceLines(lines, [li, ti]);
}
/** One word becomes several where the user puts | (yes|terday); the time is shared by length. */
async function splitWord(li, ti) {
  const token = s.lines[li].tokens[ti], plain = token.text.trim();
  const text = await askText("拆开这个字", "在要拆开的地方打 | ，例如 yes|terday", plain.length > 1 ? `${plain.slice(0, Math.ceil(plain.length / 2))}|${plain.slice(Math.ceil(plain.length / 2))}` : plain);
  if (text == null) return;
  const parts = text.split("|").map((part) => part.trim()).filter(Boolean);
  if (parts.length < 2) return;
  const lines = clone(s.lines), line = lines[li], old = line.tokens[ti];
  const pieces = spread(parts, old.start, old.end);
  // the pieces of one word stay joined: no spaces between them
  pieces.forEach((piece, i) => { if (i < pieces.length - 1) piece.text = piece.text.replace(/\s+$/, ""); });
  if (/\s$/.test(old.text)) pieces[pieces.length - 1].text += " ";
  line.tokens.splice(ti, 1, ...pieces);
  replaceLines(lines, [li, ti]);
}
/** The word part of the right-click menus (lyrics list and timeline). */
function wordMenuItems(li, ti) {
  const last = ti + 1 >= s.lines[li].tokens.length;
  return [
    [`改「${s.lines[li].tokens[ti].text.trim()}」…`, () => editWord(li, ti)],
    ["在前面插字…", () => insertWord(li, ti, "before")],
    ["在后面插字…", () => insertWord(li, ti, "after")],
    ["删除这个字", () => deleteWord(li, ti)],
    ["和下一个字合并", () => mergeWord(li, ti), "", last],
    ["拆开这个字…", () => splitWord(li, ti)],
    ["清除这个字的时间", () => clearWordTime(li, ti), "", !timed(s.lines[li].tokens[ti])],
    "-",
  ];
}
/** What can be done with several picked lines at once. */
function groupMenuItems() {
  const lis = pickedLines(), n = lis.length;
  return [
    [`选中了 ${n} 行`, () => {}, "", true],
    "-",
    ["一起提前 0.1 秒", () => shiftPicked(-100), "Ctrl+Shift+←"],
    ["一起延后 0.1 秒", () => shiftPicked(100), "Ctrl+Shift+→"],
    ["一起移动…（毫秒）", async () => { const v = Number(await askText("选中的行一起移动", "毫秒，负数 = 提前，例如 -250", "0")); if (v) shiftPicked(Math.round(v)); }],
    ["谁唱这些行…", () => singerForPicked()],
    ["清除这些行的时间", () => { remember(); for (const li of lis) { for (const token of s.lines[li].tokens) token.start = token.end = null; s.lines[li].start = s.lines[li].end = null; } changed(); }],
    ["删除这些行", () => deletePicked(), "Delete"],
    "-",
    ["取消选择", () => pickLines([]), "Esc"],
  ];
}
function shiftPicked(delta) {
  const lis = pickedLines();
  const starts = lis.flatMap((li) => s.lines[li].tokens.filter((token) => token.start != null).map((token) => token.start));
  if (!starts.length) return;
  delta = Math.max(delta, -Math.min(...starts));
  if (!delta) return;
  remember();
  for (const li of lis) {
    moveTokens(s.lines[li].tokens, delta);
    if (s.lines[li].start != null) s.lines[li].start = Math.max(0, s.lines[li].start + delta);
    if (s.lines[li].end != null) s.lines[li].end = Math.max(0, s.lines[li].end + delta);
  }
  changed();
  setStatus(`${lis.length} 行一起${delta < 0 ? "提前" : "延后"} ${Math.abs(delta)} 毫秒`);
}
function deletePicked() {
  const lis = new Set(pickedLines());
  if (!lis.size) return;
  const lines = clone(s.lines).filter((_, li) => !lis.has(li));
  replaceLines(lines, [Math.min(Math.min(...lis), Math.max(0, lines.length - 1)), 0]);
  setStatus(`删除了 ${lis.size} 行（Ctrl+Z 可以还原）`);
}
async function singerForPicked() {
  const lis = pickedLines();
  const who = await askText("谁唱这些行？", "名字或声部（男、女、合、A、B…）。空的 = 歌曲本来的声音。", s.lines[lis[0]].speaker || "");
  if (who == null) return;
  const lines = clone(s.lines);
  for (const li of lis) lines[li].speaker = who.trim();
  const keep = new Set(lis);
  replaceLines(lines, s.cursor);
  s.picked = keep;
  changed();
}
/** The line part of the timeline's right-click menu. */
function lineMenuItems(li, ti) {
  return [
    ["从这个字开始分成新的一行", () => splitLine(li, ti), "", !(ti > 0)],
    ["和上一行合并", () => joinLine(li - 1), "", li <= 0],
    ["和下一行合并", () => joinLine(li), "", li + 1 >= s.lines.length],
    ["改整行…", () => editLine(li, false)],
    ["在下面加一行…", () => editLine(li + 1, true)],
    ["删除这一行", () => deleteLine(li)],
    ["清除这一行的时间", () => clearLineAt(li), "", !s.lines[li].tokens.some(timed)],
    "-",
    ["谁唱这一行…", () => singer(li)],
    ["播放这一行", () => playLine(li), "", !span(s.lines[li])],
  ];
}
function clearWordTime(li, ti) {
  remember();
  const token = s.lines[li].tokens[ti];
  token.start = token.end = null;
  s.cursor = [li, ti];
  changed();
}
function clearLineAt(li) { s.selected = [li, 0]; clearLine(); }
function playLine(li) {
  const range = span(s.lines[li]);
  if (!range) return;
  seek(range[0] - 300);
  if (video.paused) toggle();
}

// Singer labels at the start of a row, as SAYATOO reads them: 男：…  女: …  (合)…  （A）…  [singer: B] …
// A row without a label is sung by the same singer as the row before.
const SINGER_LABEL = /^\s*(?:\[singer:\s*([^\]]{1,20})\]|([^\s:：()（）\[\]]{1,6})\s*[:：]|[(（]([^()（）]{1,6})[)）])\s*/u;
const NOT_SINGERS = /^(chorus|verse|intro|outro|bridge|hook|pre-?chorus|refrain|rap|repeat|x\d+|副歌|主歌|前奏|间奏|尾奏|桥段|重复|作词|作曲|编曲|词|曲)$/i;
function singerLabels(lines) {
  let current = null, found = 0;
  for (const line of lines) {
    const match = lineText(line).match(SINGER_LABEL);
    const who = match && (match[1] || match[2] || match[3] || "").trim();
    if (who && !NOT_SINGERS.test(who)) {
      found++;
      current = who;
      line.speaker = who;
      // take the label's characters off the front of the row
      let n = match[0].length;
      while (n > 0 && line.tokens.length) {
        const first = line.tokens[0];
        if (first.text.length <= n) { n -= first.text.length; line.tokens.shift(); }
        else { first.text = first.text.slice(n).replace(/^\s+/, ""); n = 0; }
      }
    } else if (current != null) line.speaker = current;
  }
  return { lines: lines.filter((line) => line.tokens.length), found };
}
function applySingerLabels(quiet) {
  const { lines, found } = singerLabels(clone(s.lines));
  if (!found) { if (!quiet) info("没有找到「男：」「女：」「(合)」这类演唱者标记。"); return; }
  replaceLines(lines, s.cursor);
  setStatus(`认出 ${found} 个演唱者标记（男：女：合：…）。没有标记的行跟上一行同一个人唱。Ctrl+Z 可以还原。`);
}

/** The song's own colours (its colors column): [name, "#rrggbb"], name "" for the song's. */
function readColours(text) {
  return (text || "").split(/[;\n]/).map((part) => part.trim()).filter(Boolean).map((part) => {
    const at = part.lastIndexOf("=");
    return at < 0 ? ["", part] : [part.slice(0, at).trim(), part.slice(at + 1).trim()];
  }).filter(([, colour]) => /^#[0-9a-f]{6}$/i.test(colour));
}

/** Who sings a line, and (for that singer, or the song when nobody is named) the sung colour. */
async function singer(li) {
  const song = app.songs.find((row) => row.id === s.sid) || {};
  const colours = readColours(song.colors);
  const own = (who) => (colours.find(([name]) => name.toLowerCase() === who.toLowerCase()) || [])[1] || "";
  const current = s.lines[li].speaker;
  const answer = await openDialog(`<h3>Who sings line ${li + 1}?</h3><div class="note">A name or a part (男, 女, 合, A, B…). Empty: the song's own voice. Each singer gets a row of their own when singers sing at the same time.</div>
    <div class="form"><label>Singer</label><input type="text" id="who" value="${escapeHtml(current)}">
    <label>Sung colour</label><span class="colour"><input type="color" id="colour" value="${own(current) || "#ff0000"}"><label><input type="checkbox" id="use" ${own(current) ? "checked" : ""}> use this colour for this singer</label></span></div>
    <div class="buttons"><button data-x="c">Cancel</button><button class="primary" data-x="ok">OK</button></div>`, (dialog, close) => {
    const who = dialog.querySelector("#who"), colour = dialog.querySelector("#colour"), use = dialog.querySelector("#use");
    who.addEventListener("input", () => { const known = own(who.value.trim()); use.checked = !!known; if (known) colour.value = known; });
    colour.addEventListener("input", () => { use.checked = true; });
    const done = () => close({ name: who.value.trim(), colour: use.checked ? colour.value : "" });
    dialog.querySelector("[data-x=c]").onclick = () => close(null);
    dialog.querySelector("[data-x=ok]").onclick = done;
    who.addEventListener("keydown", (event) => { if (event.key === "Enter") done(); });
  });
  if (answer == null) return;
  if (answer.name !== current) {
    const lines = clone(s.lines);
    lines[li].speaker = answer.name;
    replaceLines(lines, s.cursor);
  }
  // The colour goes into the song's colors column (the song's own when no singer is named).
  const kept = colours.filter(([name]) => name.toLowerCase() !== answer.name.toLowerCase());
  if (answer.colour) kept.push([answer.name, answer.colour]);
  const text = kept.map(([name, colour]) => (name ? `${name}=${colour}` : colour)).join("; ");
  if (text !== (song.colors || "")) {
    await window.PK.songs.setField(s.sid, "colors", text);
    s.row.colors = text;
    setStatus(answer.colour ? `${answer.name || "The song"} is sung in ${answer.colour}; the video shows it when it is made again` : `The colour of ${answer.name || "the song"} is back to the settings' colour`);
  }
}

// --------------------------------------------------------------- playback

const position = () => Math.round(video.currentTime * 1000);
function seek(ms) { if (video.src) video.currentTime = Math.max(0, ms) / 1000; follow(); drawAll(); }
function toggle() {
  if (!video.src) return info("This song has no video or sound yet. Press Auto lyrics: it downloads the song first.");
  if (video.paused) video.play().catch((error) => warn(`The browser could not play it: ${error.message}`)); else video.pause();
}
video.addEventListener("play", () => { $("e-play").textContent = "❚❚ Pause"; tick(); });
video.addEventListener("pause", () => { $("e-play").textContent = "▶ Play"; if (s?.holding) { release(position() - s.delay); changed(); } drawAll(); });
video.addEventListener("loadedmetadata", () => { if (s) s.duration = Math.round(video.duration * 1000); drawAll(); });
/** Draws again once the new picture is really on screen (the blur copies it). */
function drawWhenShown() {
  drawAll();
  if (video.requestVideoFrameCallback) video.requestVideoFrameCallback(() => drawAll());
}
video.addEventListener("seeked", drawWhenShown);
video.addEventListener("loadeddata", drawWhenShown);
$("e-speed").addEventListener("change", (event) => { video.playbackRate = Number(event.target.value); });
function tick() {
  if (!s || video.paused) return;
  follow();
  drawAll();
  requestAnimationFrame(tick);
}
function follow() {
  if (!s) return;
  const width = timelineWidth() * s.msPerPx;
  const at = position();
  if (at < s.viewStart || at > s.viewStart + width * 0.85) s.viewStart = Math.max(0, at - width * 0.15);
}
function drawAll() {
  if (!s) return;
  const at = position();
  $("e-time").textContent = `${clock(at)} / ${clock(s.duration || Math.round((video.duration || 0) * 1000))}`;
  drawTimeline();
  drawOverlay();
}
function clock(ms) {
  ms = Math.max(0, Math.round(ms || 0));
  return `${String(Math.floor(ms / 60000)).padStart(2, "0")}:${String(Math.floor(ms / 1000) % 60).padStart(2, "0")}.${String(ms % 1000).padStart(3, "0")}`;
}

// ------------------------------------------------- the picture's subtitles

/** The lines on screen now, two rows as the KTV layouts show them, the sung part in the sung colour. */
function drawOverlay() {
  const canvas = $("e-overlay");
  const rect = canvas.getBoundingClientRect();
  const ratio = devicePixelRatio || 1;
  if (canvas.width !== Math.round(rect.width * ratio) || canvas.height !== Math.round(rect.height * ratio)) { canvas.width = Math.round(rect.width * ratio); canvas.height = Math.round(rect.height * ratio); }
  const g = canvas.getContext("2d");
  g.setTransform(ratio, 0, 0, ratio, 0, 0);
  g.clearRect(0, 0, rect.width, rect.height);
  if (!s) return;
  // Where the picture is drawn in the stage (the video keeps its shape, with bars around it).
  const box = { x: 0, y: 0, w: rect.width, h: rect.height };
  if (video.videoWidth && video.videoHeight && !video.classList.contains("audio-only")) {
    const scale = Math.min(rect.width / video.videoWidth, rect.height / video.videoHeight);
    box.w = video.videoWidth * scale;
    box.h = video.videoHeight * scale;
    box.x = (rect.width - box.w) / 2;
    box.y = (rect.height - box.h) / 2;
    coverOwnLyrics(g, box);
  }
  const at = position();
  drawCard(g, box, at);
  if (!s.lines.length) return;
  // Which lines are on screen and in which row: Project Race's rules (screen_times / line_slots in race.py):
  // two rows take turns; a sung line stays until the NEXT line reaches its 2nd word (2nd character in
  // Chinese / Japanese / Korean), then the line after that takes its place; a long break clears the screen.
  const plan = screenPlan();
  const shown = [];
  plan.idx.forEach((li, k) => { if (at >= plan.ds[k] * 1000 && at < plan.de[k] * 1000) shown.push([li, plan.slots[k]]); });
  const rowSize = Math.max(14, Math.min(48, box.h * 0.075));
  const room = box.w * 0.86;
  const family = `${s.font ? `"${s.font}", ` : ""}"Microsoft YaHei UI", "Segoe UI", sans-serif`;
  g.textBaseline = "alphabetic";
  shown.forEach(([li, row]) => {
    const line = s.lines[li];
    if (!line) return;
    const label = singerLabel(li);
    const text = lineText(line).trim();
    g.font = `${rowSize}px ${family}`;
    const natural = g.measureText(label + text).width;
    const size = natural > room ? Math.max(8, rowSize * room / natural) : rowSize;
    g.font = `${size}px ${family}`;
    const labelWidth = label ? g.measureText(label).width : 0;
    const width = labelWidth + g.measureText(text).width;
    // row 1 at the left (X100), row 2 at the right (X-100), as the team's .kas
    const x0 = row === 0 ? box.x + box.w * (100 / 1920) : box.x + box.w * (1 - 100 / 1920) - width;
    const y = box.y + box.h * (row === 0 ? 0.80 : 0.93);
    if (label) {
      g.lineWidth = Math.max(3, size / 8);
      g.strokeStyle = "#fff";
      g.strokeText(label, x0, y);
      g.fillStyle = voiceColour(line.speaker);
      g.fillText(label, x0, y);
    }
    const x = x0 + labelWidth;
    let sungWidth = 0, offset = 0;
    const lead = lineText(line).length - lineText(line).trimStart().length;
    let skip = lead;
    const places = []; // each word's [left, width of its letters (no trailing space)]
    for (const token of line.tokens) {
      let piece = token.text;
      if (skip > 0) { const cut = Math.min(skip, piece.length); piece = piece.slice(cut); skip -= cut; }
      const w = g.measureText(piece).width;
      places.push([offset, g.measureText(piece.trimEnd()).width]);
      if (timed(token) && at >= token.end) sungWidth = offset + w;
      else if (timed(token) && at > token.start) sungWidth = offset + w * ((at - token.start) / Math.max(1, token.end - token.start));
      offset += w;
    }
    drawReadings(g, line, places, x, y, size, sungWidth);
    g.lineWidth = Math.max(3, size / 8);
    g.strokeStyle = "#000";
    g.strokeText(text, x, y);
    g.fillStyle = "#fff";
    g.fillText(text, x, y);
    if (sungWidth > 0) {
      g.save();
      g.beginPath();
      g.rect(x, y - size * 1.2, sungWidth, size * 1.6);
      g.clip();
      g.strokeStyle = "#fff";
      g.strokeText(text, x, y);
      g.fillStyle = voiceColour(line.speaker);
      g.fillText(text, x, y);
      g.restore();
    }
  });
}

// ------------------------------------------- SongHub Studio: singers, screen timing, title card

const VOICES = { "合": "duet", "G": "duet", "女": "female", "R": "female", "男": "male", "B": "male", duet: "duet", female: "female", male: "male" };
const VOICE_LABEL = { duet: "合", female: "女", male: "男" };
const VOICE_DEFAULT = { male: "#162D89", female: "#FF0000", duet: "#148919" };
const singerName = (speaker) => (speaker || "").replace(/[\s:：]+$/, "").trim();
const voiceOf = (speaker) => VOICES[singerName(speaker)] || VOICES[singerName(speaker).toLowerCase()] || null;
/** The sung colour of a line: its singer's (男 blue / 女 red / 合 green), else the song's. */
function voiceColour(speaker) {
  const v = voiceOf(speaker);
  if (v) return ((s.info && s.info.colours) || VOICE_DEFAULT)[v] || VOICE_DEFAULT[v];
  return (s.info && s.info.sung) || s.sung;
}
/** SAYATOO's singer marks as the editor shows them: 合 / 女 / 男, the hidden colour marks G / R / B read as
 *  the singer they colour, and a row without a singer sung by the singer before (only in songs with singers). */
function normalizeSingers(lines) {
  if (!lines.some((line) => singerName(line.speaker))) return;
  let current = "";
  for (const line of lines) {
    const name = singerName(line.speaker), v = VOICES[name];
    if (v) current = VOICE_LABEL[v];
    else if (name) current = name;
    line.speaker = current;
  }
}
/** "合 ：" in front of the row where a singer starts (the team's .kas show it there), else "". */
function singerLabel(li) {
  const name = singerName(s.lines[li].speaker);
  if (!name) return "";
  for (let i = li - 1; i >= 0; i--) {
    if (!timedSpan(s.lines[i])) continue;
    return singerName(s.lines[i].speaker) === name ? "" : `${name} ：`;
  }
  return `${name} ：`;
}
let planCache = null;
/** race.py's screen_times + line_slots, for the timed lines: when each appears / goes, and its row. */
function screenPlan() {
  const key = `${s.sid}|${s.version}|${s.lines.length}`;
  if (planCache && planCache.key === key) return planCache;
  const BREAK = 8, DOTS_PAUSE = 15;
  const idx = [], lines = [];
  s.lines.forEach((line, li) => { const sp = timedSpan(line); if (sp) { idx.push(li); lines.push({ start: sp[0] / 1000, end: sp[1] / 1000, line }); } });
  const n = lines.length;
  const starts = lines.map((L, i) => i === 0 || L.start - lines[i - 1].end > BREAK);
  const secondUnit = (L) => {
    const units = [];
    for (const token of L.line.tokens) {
      if (!timed(token)) continue;
      const chars = [...token.text.trim()];
      if (chars.length > 1 && chars.every((c) => /[぀-ヿ㐀-鿿豈-﫿가-힯]/.test(c))) {
        const step = (token.end - token.start) / chars.length;
        chars.forEach((_, k) => units.push(token.start + k * step));
      } else units.push(token.start);
    }
    const first = L.line.tokens.find(timed);
    return units.length > 1 ? units[1] / 1000 : (first ? first.end / 1000 : L.start);
  };
  const de = lines.map((L, i) => {
    if (i + 1 >= n) return L.end + 1;
    const next = lines[i + 1];
    if (next.start - L.end > BREAK) return L.end + 1;
    let e = Math.max(L.end, secondUnit(next));
    if (i + 2 < n) e = Math.min(e, Math.max(L.end, lines[i + 2].start - 0.1));
    return e;
  });
  const ds = [];
  lines.forEach((L, i) => {
    let d;
    if (starts[i]) d = (i === 0 || L.start - lines[i - 1].end >= DOTS_PAUSE) ? Math.max(0, L.start - 5) : Math.max(0, L.start - 2.5);
    else if (starts[i - 1]) d = ds[i - 1];
    else d = de[i - 2] + 0.05;
    ds.push(Math.min(d, Math.max(0, L.start - 0.05)));
  });
  let slot = 1;
  const slots = starts.map((st) => (slot = st ? 0 : 1 - slot));
  planCache = { key, idx, ds, de, slots };
  return planCache;
}
/** Project Race's opening card for the first 5 seconds: the song name, then singer / composer / lyricist /
 *  subtitle maker, sliding up in and out. */
function drawCard(g, box, at) {
  const card = s.info && s.info.card;
  if (!card || at >= 5000) return;
  const t = at / 1000, fade = t < 0.8 ? t / 0.8 : t > 4.2 ? (5 - t) / 0.8 : 1;
  const rise = (t < 0.8 ? (1 - fade) : t > 4.2 ? -(1 - fade) : 0) * box.h * 0.065;
  const family = `${s.font ? `"${s.font}", ` : ""}"Microsoft YaHei UI", "Segoe UI", sans-serif`;
  g.save();
  g.globalAlpha = Math.max(0, Math.min(1, fade));
  g.textBaseline = "middle";
  g.lineWidth = Math.max(2, box.h * 0.004);
  g.strokeStyle = "rgba(0,0,0,0.85)";
  g.fillStyle = "#fff";
  let size = box.h * 0.118;
  g.font = `${size}px ${family}`;
  const tw = g.measureText(card.title).width;
  g.textAlign = "center";
  g.strokeText(card.title, box.x + box.w / 2, box.y + box.h * 0.246 + rise);
  g.fillText(card.title, box.x + box.w / 2, box.y + box.h * 0.246 + rise);
  g.textAlign = "left";
  size = box.h * 0.075;
  g.font = `${size}px ${family}`;
  card.rows.forEach(([label, value], k) => {
    const text = `${label}${card.sep}${value}`, y = box.y + box.h * (0.425 + k * 0.1) + rise;
    g.strokeText(text, box.x + box.w * 0.157, y);
    g.fillText(text, box.x + box.w * 0.157, y);
  });
  g.restore();
  void tw;
}
/** 男 / 女 / 合 for every line: the singers looked up online, a duet split by listening (Studio). */
async function autoVoices() {
  const studio = window.pywebview && window.pywebview.api;
  if (!studio || !s.info) return;
  setStatus("正在网上查歌星…");
  const singers = await studio.singers(s.sid);
  setStatus("");
  const CHOICES = [["male", "男（男歌手 / 男团）"], ["female", "女（女歌手 / 女团）"], ["group", "男女都有（组合）"], ["", "不知道（听声音）"]];
  const ok = await openDialog(`<h3>歌星是男还是女？</h3><div class="note">网上查到的结果，可以改。改了会记住，以后的歌（Project Race 新歌也一样）都用你的答案。</div>
    <div class="form">${singers.map((x, k) => `<label>${escapeHtml(x.name)}</label><select data-k="${k}">${CHOICES.map(([v, t]) => `<option value="${v}"${(x.gender || "") === v ? " selected" : ""}>${t}</option>`).join("")}</select>`).join("") || "<span>找不到歌星的名字</span>"}</div>
    <div class="buttons"><button data-x="c">取消</button><button class="primary" data-x="ok">下一步：分每一行</button></div>`, (dialog, close) => {
    dialog.querySelector("[data-x=c]").onclick = () => close(null);
    dialog.querySelector("[data-x=ok]").onclick = () => close([...dialog.querySelectorAll("select")].map((el) => el.value));
  });
  if (!ok) return;
  for (let k = 0; k < singers.length; k++) if ((singers[k].gender || "") !== ok[k]) await studio.set_singer_gender(singers[k].name, ok[k]);
  setStatus("正在听每一行的声音…");
  const r = await studio.auto_voices(s.sid, s.lines.map((line) => timedSpan(line)));
  setStatus("");
  if (!r || r.error) return warn((r && r.error) || "没有结果");
  const count = { male: 0, female: 0, duet: 0 };
  r.voices.forEach((v) => { if (v) count[v]++; });
  if (!(count.male + count.female + count.duet)) return info(`${r.how}\n\n没有能分的行。`);
  if (!(await confirmBox(`${r.how}\n\n男 ${count.male} 行，女 ${count.female} 行，合 ${count.duet} 行。\n要照这个改吗？（Ctrl+Z 可以还原，之后也可以右键一行自己改）`))) return;
  const lines = clone(s.lines);
  r.voices.forEach((v, li) => { if (v && lines[li]) lines[li].speaker = VOICE_LABEL[v]; });
  replaceLines(lines, s.cursor);
  setStatus(`分好了：男 ${count.male}、女 ${count.female}、合 ${count.duet} 行。按 Make video 后视频会显示 男： 女： 合： 和颜色。`);
}
/** The Studio's buttons in the editor (a Project Race song): the font. */
function showStudioButtons() {
  let button = $("e-font");
  if (!button) {
    button = document.createElement("button");
    button.id = "e-font";
    button.title = "这首歌的字体（预览马上换；按 Make video 后视频也用这个字体）";
    $("e-more").after(button);
    button.addEventListener("click", chooseFont);
  }
  button.textContent = `字体：${s.font || "（默认）"} ▾`;
}
async function chooseFont() {
  const studio = window.pywebview && window.pywebview.api;
  if (!studio || !s.info) return;
  const fonts = await studio.fonts();
  const picked = await openDialog(`<h3>这首歌的字体</h3><div class="note">预览马上换。按 Make video，Project Race 会用这个字体重做视频（写进这首歌的 .kas）。</div>
    <input type="search" id="ff" placeholder="找字体…" style="width:100%; margin-bottom:6px"><select id="fl" size="14" style="width:100%; font-size:15px"></select>
    <div class="note" id="fp" style="font-size:26px; padding:8px 0">把双手举起来呀 Lost in the middle</div>
    <div class="buttons"><button data-x="c">取消</button><button class="primary" data-x="ok">OK</button></div>`, (dialog, close) => {
    const list = dialog.querySelector("#fl"), find = dialog.querySelector("#ff"), preview = dialog.querySelector("#fp");
    const fill = () => {
      const q = find.value.trim().toLowerCase();
      list.innerHTML = fonts.filter((f) => !q || f.toLowerCase().includes(q)).map((f) => `<option${f === s.font ? " selected" : ""}>${escapeHtml(f)}</option>`).join("");
    };
    fill();
    find.addEventListener("input", fill);
    find.addEventListener("keydown", (event) => event.stopPropagation());
    list.addEventListener("change", () => { preview.style.fontFamily = `"${list.value}"`; });
    list.addEventListener("dblclick", () => close(list.value));
    dialog.querySelector("[data-x=c]").onclick = () => close(null);
    dialog.querySelector("[data-x=ok]").onclick = () => close(list.value || null);
  });
  if (!picked || picked === s.font) return;
  const r = await studio.set_font(s.sid, picked);
  if (r && r.error) return warn(r.error);
  s.font = picked;
  showStudioButtons();
  drawAll();
  setStatus(`字体改成 ${picked}。按 Make video，视频就会用这个字体。`);
}

// ------------------------------------------------- readings (romanization)

/** Readings asked of the engine, by language and the line's words: per word a reading,
 * "" when it belongs to the word before's reading, or null for none. */
const readingsKnown = new Map();
const readingsAsked = new Set();
// The song is part of the key: a song can have readings of its own (Romanization…).
const readingKey = (line) => `${s.sid}\u0001${s.language}\u0001${line.tokens.map((token) => token.text).join("\u0002")}`;

/** Asks the engine for the readings of the lines that have none yet (as the desktop editor does). */
async function fetchReadings() {
  if (!s || !s.lines.length) return;
  const sid = s.sid;
  const missing = [];
  const seen = new Set();
  for (const line of s.lines) {
    const key = readingKey(line);
    if (!readingsKnown.has(key) && !readingsAsked.has(key) && !seen.has(key)) { seen.add(key); missing.push(line); }
  }
  if (!missing.length) return;
  missing.forEach((line) => readingsAsked.add(readingKey(line)));
  let value;
  try { value = await engine("readings", { id: sid, language: s.language || s.row?.language || "", lines: missing.map((line) => line.tokens.map((token) => token.text)) }); } catch (_) { return; }
  (value.readings || []).forEach((shown, index) => { if (missing[index]) readingsKnown.set(readingKey(missing[index]), shown); });
  if (s && s.sid === sid) {
    const keep = s.scroll;
    s.scroll = false;
    drawLines();
    s.scroll = keep;
    drawAll();
  }
}

/** A line's words as the readings group them: [first token, past the last, the word, its reading]. */
function readingGroups(line, shown) {
  const groups = [];
  for (let i = 0; i < line.tokens.length; ) {
    let j = i + 1;
    while (j < line.tokens.length && shown && shown[j] === "") j++;
    const word = line.tokens.slice(i, j).map((token) => token.text.trim()).join("");
    groups.push([i, j, word, (shown && shown[i]) || ""]);
    i = j;
  }
  return groups;
}

/** Romanization…: the readings of a line's words, to change for this song. A word's
 * reading counts wherever the word is sung in the song; empty shows none over it;
 * Automatic gives it back to PolyKara's romanizer. */
async function editReadings(li) {
  const line = s.lines[li];
  if (!line) return;
  const sid = s.sid;
  await fetchReadings();
  const shown = readingsKnown.get(readingKey(line)) || [];
  let own = {};
  try { (await engine("song_reading", { id: sid })).words.forEach(([word, reading]) => { own[word] = reading; }); } catch (error) { return warn(`The song's readings could not be read: ${error.message}`); }
  const seen = new Set();
  const groups = readingGroups(line, shown).filter(([, , word]) => word && /\S/.test(word) && !seen.has(word) && seen.add(word));
  if (!groups.length) return;
  const rows = groups.map(([, , word, reading], index) => {
    const mine = Object.prototype.hasOwnProperty.call(own, word);
    return `<tr><td class="rw">${escapeHtml(word)}</td><td><input data-i="${index}" value="${escapeHtml(mine ? own[word] : reading)}" style="width: 100%"></td>`
      + `<td>${mine ? `<button data-auto="${index}" title="Use PolyKara's own reading again">Automatic</button>` : `<span class="note">automatic</span>`}</td></tr>`;
  }).join("");
  const result = await openDialog(`<h3>Romanization — line ${li + 1}</h3><div class="note">The reading over each word in this song's video and KTV files. It counts wherever the word is sung in this song. Leave it empty for no reading over the word.</div>`
    + `<table style="width: 100%; border-spacing: 6px">${rows}</table><div class="buttons"><button data-x="c">Cancel</button><button class="primary" data-x="ok">Save</button></div>`, (dialog, close) => {
    dialog.style.width = "min(640px, 96vw)";
    const automatic = new Set();
    dialog.querySelectorAll("[data-auto]").forEach((button) => {
      button.onclick = () => {
        const index = Number(button.dataset.auto);
        automatic.add(index);
        const input = dialog.querySelector(`input[data-i="${index}"]`);
        input.value = "";
        input.placeholder = "PolyKara's own reading";
        input.disabled = true;
        button.disabled = true;
      };
    });
    dialog.querySelector("[data-x=c]").onclick = () => close(null);
    dialog.querySelector("[data-x=ok]").onclick = () => close({ automatic, values: [...dialog.querySelectorAll("input[data-i]")].map((input) => input.value.trim()) });
    const first = dialog.querySelector("input[data-i]");
    if (first) setTimeout(() => first.focus(), 0);
  });
  if (!result) return;
  let changes = 0;
  try {
    for (const [index, [, , word, reading]] of groups.entries()) {
      const mine = Object.prototype.hasOwnProperty.call(own, word);
      if (result.automatic.has(index)) {
        await engine("song_reading", { id: sid, word, reading: null });
        changes++;
      } else if (result.values[index] !== (mine ? own[word] : reading)) {
        await engine("song_reading", { id: sid, word, reading: result.values[index] });
        changes++;
      }
    }
  } catch (error) { warn(`The reading could not be saved: ${error.message}`); }
  if (!changes || !s || s.sid !== sid) return;
  // A word's reading counts in every line it is in: all are asked again.
  for (const key of [...readingsKnown.keys()]) if (key.startsWith(`${sid}\u0001`)) readingsKnown.delete(key);
  for (const key of [...readingsAsked]) if (key.startsWith(`${sid}\u0001`)) readingsAsked.delete(key);
  logLine(`Romanization: ${changes} word(s) changed for this song; the video shows them when it is made again (Make video).`);
  fetchReadings();
}

/** The readings above a line's words: each centred over its words, smaller, the sung part in the sung colour. */
function drawReadings(g, line, places, x, y, size, sungWidth) {
  const shown = readingsKnown.get(readingKey(line));
  if (!shown || !shown.some((reading) => reading)) return;
  const small = Math.max(9, size * 0.42);
  g.save();
  g.textAlign = "center";
  for (let index = 0; index < line.tokens.length; index++) {
    const reading = shown[index];
    if (!reading) continue;
    // The words the reading covers: this one and the ones after it marked "".
    let last = index;
    while (last + 1 < line.tokens.length && shown[last + 1] === "") last++;
    if (!places[index] || !places[last]) continue;
    const left = places[index][0], right = places[last][0] + places[last][1];
    let fit = small;
    g.font = `${fit}px "Segoe UI", sans-serif`;
    const wanted = g.measureText(reading).width;
    // A reading wider than its words (and the gap after them) is drawn smaller, not over its neighbours.
    const room = Math.max(right - left, 1) * 1.3;
    if (wanted > room) { fit = Math.max(8, small * room / wanted); g.font = `${fit}px "Segoe UI", sans-serif`; }
    const centre = x + (left + right) / 2;
    const top = y - size * 0.98;
    g.lineWidth = Math.max(2, fit / 5);
    g.strokeStyle = "#000";
    g.strokeText(reading, centre, top);
    g.fillStyle = "#fff";
    g.fillText(reading, centre, top);
    // the pinyin / romaji fill with the line's own colour (男 blue / 女 red / 合 green) as its words are sung,
    // sweeping like the video (PyFill in race.py)
    if (sungWidth > left) {
      const w = g.measureText(reading).width;
      const from = centre - w / 2, upto = sungWidth >= right ? from + w + 2 : from + w * Math.min(1, (sungWidth - left) / Math.max(1, right - left));
      g.save();
      g.beginPath();
      g.rect(from - 2, top - fit * 1.5, upto - from + 2, fit * 2);
      g.clip();
      g.fillStyle = voiceColour(line.speaker);
      g.fillText(reading, centre, top);
      g.restore();
    }
  }
  g.restore();
}

/** The video's own lyrics (the area the video made blurs), blurred and darkened over the picture. */
function coverOwnLyrics(g, box) {
  if (!s.cover) return;
  const [x, y, w, h, height] = s.cover;
  // The area is in the source's pixels; the browser may be playing a smaller copy.
  const f = height > 0 ? video.videoHeight / height : 1;
  const sx = x * f, sy = y * f, sw = w * f, sh = h * f;
  const k = box.w / video.videoWidth;
  const dx = box.x + sx * k, dy = box.y + sy * k, dw = sw * k, dh = sh * k;
  if (dw < 2 || dh < 2) return;
  g.save();
  g.beginPath();
  g.rect(dx, dy, dw, dh);
  g.clip();
  if ("filter" in g) {
    // A little more of the picture than the area, so the blur has no clear edge inside it.
    const pad = Math.max(8, dh / 4);
    const px = Math.max(0, sx - pad / k), py = Math.max(0, sy - pad / k);
    const pw = Math.min(video.videoWidth - px, sw + 2 * pad / k), ph = Math.min(video.videoHeight - py, sh + 2 * pad / k);
    g.filter = `blur(${Math.max(6, dh / 8).toFixed(1)}px) brightness(0.6)`;
    try { g.drawImage(video, px, py, pw, ph, box.x + px * k, box.y + py * k, pw * k, ph * k); } catch (_) { /* not drawable yet */ }
    g.filter = "none";
  }
  g.fillStyle = "filter" in g ? "rgba(0,0,0,0.25)" : "rgba(0,0,0,0.8)";
  g.fillRect(dx, dy, dw, dh);
  g.restore();
}

// -------------------------------------------------------------- timeline

const canvas = $("e-canvas");
const timelineWidth = () => Math.max(1, canvas.clientWidth - NAMES);
const xOf = (ms) => NAMES + (ms - s.viewStart) / s.msPerPx;
const msOf = (x) => s.viewStart + (x - NAMES) * s.msPerPx;
// SongHub Studio: ONE lane of two rows, as SAYATOO and the video (singers show by colour and their mark,
// never as extra rows).
function lanes() { return [""]; }
/** Which row each line is on (0 = upper, 1 = lower): they take turns, and after a long break (8 s) the
 *  singing starts again on the upper row — the same rows as the video. */
function lineRows() {
  let slot = 1, prevEnd = null;
  return s.lines.map((line) => {
    const sp = timedSpan(line);
    slot = prevEnd == null || (sp && sp[0] - prevEnd > 8000) ? 0 : 1 - slot;
    if (sp) prevEnd = sp[1];
    return slot;
  });
}
/** Top of a line's row on the canvas. */
const rowTop = (names, rows, li) => RULER + WAVE + rows[li] * ROW;
/** A word cell's colour: darker shades of the singer's colour (男 blue / 女 red / 合 green). */
const CELL_BY_VOICE = { male: "#1d3577", female: "#7a1f2b", duet: "#1d6b2c" };
function drawTimeline() {
  if (!s) return;
  // Room for every singer's row, the new-singer row and the on-screen text row.
  const wanted = Math.max(190, RULER + WAVE + lanes().length * LANE + 2 * ROW + 8);
  if ($("e-timeline").offsetHeight !== wanted) $("e-timeline").style.height = `${wanted}px`;
  const rect = canvas.getBoundingClientRect();
  const ratio = devicePixelRatio || 1;
  if (canvas.width !== Math.round(rect.width * ratio) || canvas.height !== Math.round(rect.height * ratio)) { canvas.width = Math.round(rect.width * ratio); canvas.height = Math.round(rect.height * ratio); }
  const g = canvas.getContext("2d");
  g.setTransform(ratio, 0, 0, ratio, 0, 0);
  const css = getComputedStyle(document.documentElement);
  const colour = (name) => css.getPropertyValue(name).trim();
  g.clearRect(0, 0, rect.width, rect.height);
  const left = s.viewStart, right = msOf(rect.width);
  // Ruler.
  g.fillStyle = colour("--muted");
  g.font = "11px Consolas, monospace";
  const step = [100, 250, 500, 1000, 2000, 5000, 10000, 30000, 60000].find((value) => value / s.msPerPx >= 70) || 60000;
  for (let ms = Math.floor(left / step) * step; ms < right; ms += step) {
    const x = xOf(ms);
    if (x < NAMES) continue;
    g.fillRect(x, RULER - 6, 1, 6);
    g.fillText(clock(ms).replace(/\.000$/, ""), x + 3, 12);
  }
  // Sound wave.
  g.fillStyle = colour("--wave");
  const mid = RULER + WAVE / 2;
  if (s.peaks.length) {
    for (let x = NAMES; x < rect.width; x++) {
      const index = Math.floor((msOf(x) / 1000) * s.peakRate);
      const end = Math.max(index + 1, Math.floor((msOf(x + 1) / 1000) * s.peakRate));
      let peak = 0;
      for (let i = index; i < end && i < s.peaks.length; i++) if (i >= 0) peak = Math.max(peak, s.peaks[i]);
      const h = (peak / 255) * (WAVE / 2 - 2);
      g.fillRect(x, mid - h, 1, h * 2);
    }
  }
  // One lane of words per singer.
  const names = lanes();
  names.forEach((name, index) => {
    const top = RULER + WAVE + index * LANE;
    g.fillStyle = colour("--lane");
    g.fillRect(NAMES, top + 2, rect.width - NAMES, LANE - 4);
    g.fillStyle = colour("--line");
    g.fillRect(NAMES, top + ROW, rect.width - NAMES, 1);
    g.fillStyle = colour("--muted");
    g.fillText("歌词", 6, top + LANE / 2 + 4);
  });
  // (who sings a line: right-click → 谁唱这一行; the row under the lyrics is left empty) then the video's own text
  const newTop = RULER + WAVE + names.length * LANE;
  g.fillStyle = colour("--muted");
  const textTop = newTop + ROW;
  g.fillText("Text", 6, textTop + ROW / 2 + 4);
  const text = s.text;
  if (!text || !text.found) {
    g.fillText("The video's own text is read when the video is made", NAMES + 8, textTop + ROW / 2 + 4);
  } else {
    const { tracks, count } = textTracks(text.segments);
    const band = (ROW - 6) / count;
    text.segments.forEach((piece, index) => {
      if (piece.end < left || piece.start > right) return;
      const x = xOf(piece.start), w = Math.max(3, (piece.end - piece.start) / s.msPerPx);
      const top = textTop + 3 + tracks[index] * band;
      g.fillStyle = piece.remove ? "rgba(220, 60, 50, 0.75)" : colour("--lane");
      g.fillRect(x, top + 1, w, band - 2);
      g.strokeStyle = piece.remove ? "rgba(220, 60, 50, 1)" : colour("--muted");
      g.strokeRect(x + 0.5, top + 1.5, w - 1, band - 3);
      if (w > 40 && band >= 12) {
        g.save();
        g.font = `${Math.min(12, band - 3)}px "Segoe UI", sans-serif`;
        g.fillStyle = piece.remove ? "#fff" : colour("--muted");
        g.fillText(piece.remove ? "remove" : piece.steady ? "keep (logo)" : "keep", x + 4, top + band / 2 + 4);
        g.restore();
      }
    });
  }
  if (drag && drag.li != null && drag.row != null && drag.row !== names.indexOf(s.lines[drag.li].speaker || "") && drag.row <= names.length) {
    g.fillStyle = "rgba(80, 150, 255, 0.18)";
    g.fillRect(NAMES, RULER + WAVE + drag.row * LANE, rect.width - NAMES, LANE);
  }
  g.fillStyle = colour("--muted");
  g.fillText("Time", 6, 14);
  g.fillText("Sound", 6, mid + 4);
  g.font = "13px \"Microsoft YaHei UI\", \"Segoe UI\", sans-serif";
  const rows = lineRows();
  s.lines.forEach((line, li) => {
    const top = rowTop(names, rows, li);
    const picked = (s.selected && s.selected[0] === li) || (s.picked && s.picked.has(li));
    // the line's box: from its first word to its last; the time between words shows as empty cells
    const bar = timedSpan(line);
    if (bar && bar[1] >= left && bar[0] <= right) {
      const bx = xOf(bar[0]), bw = Math.max(4, (bar[1] - bar[0]) / s.msPerPx);
      g.fillStyle = SAYA.gap;
      g.fillRect(bx, top + CELL_TOP, bw, CELL_H);
      g.fillStyle = SAYA.band;
      g.fillRect(bx, top + BAND_TOP, bw, BAND_H);
      // the little corner mark of SAYATOO: grab the band to move the whole line
      g.fillStyle = picked ? SAYA.picked : "#8a96b0";
      g.beginPath();
      g.moveTo(bx + 1, top + BAND_TOP + BAND_H);
      g.lineTo(bx + 1, top + BAND_TOP + 1);
      g.lineTo(bx + BAND_H, top + BAND_TOP + BAND_H);
      g.fill();
      // the singer's mark where that singer starts (合 / 女 / 男), in the singer's colour
      const mark = singerLabel(li);
      if (mark) {
        g.save();
        g.font = "bold 9px \"Microsoft YaHei UI\", sans-serif";
        g.fillStyle = voiceColour(line.speaker) === "#162D89" ? "#7d9cff" : voiceColour(line.speaker);
        g.fillText(singerName(line.speaker), bx + BAND_H + 3, top + BAND_TOP + BAND_H - 1);
        g.restore();
      }
    }
    const cellColour = CELL_BY_VOICE[voiceOf(line.speaker)] || SAYA.cell;
    line.tokens.forEach((token, ti) => {
      if (token.start == null) return;
      const end = token.end ?? Math.max(token.start + MIN_TOKEN_MS, s.holding && s.holding[0] === li && s.holding[1] === ti ? position() - s.delay : token.start + OPEN_TOKEN_MS);
      if (end < left || token.start > right) return;
      const x = xOf(token.start), w = Math.max(2, (end - token.start) / s.msPerPx);
      const word = picked && s.selected[1] === ti;
      g.fillStyle = word ? SAYA.pickedCell : token.end == null ? colour("--started") : cellColour;
      g.fillRect(x, top + CELL_TOP, w, CELL_H);
      // the cell's edges
      g.fillStyle = SAYA.seam;
      g.fillRect(x, top + CELL_TOP, 1, CELL_H);
      g.fillRect(x + w - 1, top + CELL_TOP, 1, CELL_H);
      if (w > 10) {
        g.save();
        g.beginPath();
        g.rect(x + 1, top, w - 2, ROW);
        g.clip();
        g.fillStyle = SAYA.text;
        const label = token.text.trim(), tw = g.measureText(label).width;
        g.fillText(label, x + Math.max(3, (w - tw) / 2), top + CELL_TOP + CELL_H / 2 + 5);
        g.restore();
      }
    });
    if (bar && bar[1] >= left && bar[0] <= right) {
      const bx = xOf(bar[0]), bw = Math.max(4, (bar[1] - bar[0]) / s.msPerPx);
      g.strokeStyle = picked || (drag && drag.line === li) ? SAYA.picked : SAYA.border;
      g.lineWidth = 1;
      g.strokeRect(bx + 0.5, top + CELL_TOP + 0.5, bw - 1, BAND_TOP + BAND_H - CELL_TOP - 1);
    }
  });
  // Where the song is.
  const x = xOf(position());
  if (x >= NAMES) { g.fillStyle = colour("--playhead"); g.fillRect(x, 0, 2, rect.height); }
}

/** What is under a point. A word cell: [li, ti, "start" | "end" | "move"]. An empty cell inside a line:
 *  [li, ti, "gap"] (the gap after word ti). The line's band under the cells: [li, null, "line-start" |
 *  "line-end" | "line-move"]. */
function wordAt(x, y) {
  const names = lanes();
  const lane = Math.floor((y - RULER - WAVE) / LANE);
  if (lane < 0 || lane >= names.length) return null;
  const row = Math.floor((y - RULER - WAVE - lane * LANE) / ROW);
  const inRow = y - RULER - WAVE - lane * LANE - row * ROW;
  const rows = lineRows();
  for (let li = 0; li < s.lines.length; li++) {
    if (rows[li] !== row) continue;
    const bar = timedSpan(s.lines[li]);
    if (!bar) continue;
    const bl = xOf(bar[0]), br = xOf(bar[1]);
    if (x < bl - 3 || x > br + 3) continue;
    if (inRow >= BAND_TOP) return [li, null, x - bl < EDGE_PX + 2 ? "line-start" : br - x < EDGE_PX + 2 ? "line-end" : "line-move"];
    const tokens = s.lines[li].tokens;
    // the cell the pointer is really in wins (at a seam: left of it = the word before, right = the word after);
    // a few pixels outside a cell still catch its edge
    for (const slop of [0, 3]) {
      for (let ti = 0; ti < tokens.length; ti++) {
        const token = tokens[ti];
        if (!timed(token)) continue;
        const left = xOf(token.start), right = xOf(token.end);
        if (slop === 0 ? (x >= left && x < right) : (x >= left - slop && x <= right + slop))
          return [li, ti, x - left < EDGE_PX ? "start" : right - x < EDGE_PX ? "end" : "move"];
      }
    }
    // between two words: the empty cell after the word before it
    let before = -1;
    tokens.forEach((token, ti) => { if (timed(token) && xOf(token.end) <= x) before = ti; });
    return before >= 0 ? [li, before, "gap"] : null;
  }
  return null;
}
/** The timed neighbour word on one side (-1 before, +1 after) in the same line: {ti, start, end} or null. */
function neighbour(li, ti, side) {
  const tokens = s.lines[li].tokens;
  for (let i = ti + side; i >= 0 && i < tokens.length; i += side) if (timed(tokens[i])) return { ti: i, start: tokens[i].start, end: tokens[i].end };
  return null;
}
const fmtMs = (ms) => `${Math.floor(ms / 60000)}:${String(Math.floor(ms / 1000) % 60).padStart(2, "0")}.${String(Math.round(ms) % 1000).padStart(3, "0")}`;
let drag = null;
window.__pkTest = { session: () => s, xOf: (ms) => xOf(ms), rows: () => lineRows(), singerLabels: (lines) => singerLabels(lines),
  edit: { insertWord, editWord, deleteWord, mergeWord, splitWord, clearWordTime, applySingerLabels, pickLines, shiftPicked, deletePicked },
  bandY: (row) => RULER + WAVE + row * ROW + BAND_TOP + BAND_H / 2, cellY: (row) => RULER + WAVE + row * ROW + CELL_TOP + CELL_H / 2 };
canvas.addEventListener("mousedown", (event) => {
  if (!s) return;
  const rect = canvas.getBoundingClientRect();
  const x = event.clientX - rect.left, y = event.clientY - rect.top;
  if (event.button !== 0 || x < NAMES) { drag = { pan: true, x: event.clientX, start: s.viewStart, right: event.button === 2 }; return; }
  if (y < RULER + WAVE) { seek(msOf(x)); drag = { scrub: true }; return; }
  const textTop = RULER + WAVE + lanes().length * LANE + ROW;
  if (y >= textTop && y < textTop + ROW) { toggleText(msOf(x), y); return; }
  const hit = wordAt(x, y);
  if (hit && hit[2] === "gap") {
    // an empty cell: the line is chosen (yellow), the song goes there
    s.selected = [hit[0], hit[1]];
    seek(msOf(x));
    changed();
    drawTimeline();
    return;
  }
  if (hit && hit[1] == null) {
    // the line bar: the whole line moves or stretches, every word keeping its share of the line
    const [li, , part] = hit;
    const line = s.lines[li];
    if (pickByClick(event, li, true)) return;
    remember();
    s.selected = [li, line.tokens.findIndex(timed)];
    // several lines picked: moving one of them moves them all
    const group = part === "line-move" && s.picked && s.picked.size > 1 && s.picked.has(li)
      ? pickedLines().filter((i) => i !== li).map((i) => ({ li: i, times: s.lines[i].tokens.map((token) => [token.start, token.end]), lineTimes: [s.lines[i].start, s.lines[i].end] }))
      : null;
    drag = { li, line: li, part, x: event.clientX, span: timedSpan(line), group,
      times: line.tokens.map((token) => [token.start, token.end]), lineTimes: [line.start, line.end] };
    changed();
  } else if (hit) {
    const [li, ti, part] = hit;
    const token = s.lines[li].tokens[ti];
    remember();
    s.selected = [li, ti];
    const prev = neighbour(li, ti, -1), next = neighbour(li, ti, 1);
    drag = { li, ti, part, x: event.clientX, start: token.start, end: token.end, prev, next,
      // Shift: two words that touch stay joined (their shared edge moves); otherwise empty space is allowed
      joined: event.shiftKey && ((part === "end" && next && next.start - token.end <= TOUCH_MS) || (part === "start" && prev && token.start - prev.end <= TOUCH_MS)) };
    changed();
  } else drag = { pan: true, x: event.clientX, start: s.viewStart, click: msOf(x) };
});
/** Right-click on the timeline (SAYATOO): what can be done with this word / empty cell / line.
 *  A right-drag still scrolls the timeline. */
let rightDragged = false;
canvas.addEventListener("contextmenu", (event) => {
  event.preventDefault();
  if (!s || rightDragged) { rightDragged = false; return; }
  const rect = canvas.getBoundingClientRect();
  const hit = wordAt(event.clientX - rect.left, event.clientY - rect.top);
  if (!hit) return;
  const [li, ti, part] = hit;
  if (s.picked && s.picked.size > 1 && s.picked.has(li)) return menu({ x: event.clientX, y: event.clientY }, groupMenuItems());
  s.selected = [li, ti ?? 0];
  changed();
  const items = [];
  if (part === "gap") items.push(["在这个空格里插字…", () => insertWord(li, ti, "gap")], "-");
  else if (ti != null) items.push(...wordMenuItems(li, ti));
  items.push(...lineMenuItems(li, ti != null && part !== "gap" ? ti : -1));
  menu({ x: event.clientX, y: event.clientY }, items);
});
/** The mouse pointer shows what a drag would do. */
canvas.addEventListener("mousemove", (event) => {
  if (drag || !s) return;
  const rect = canvas.getBoundingClientRect();
  const hit = wordAt(event.clientX - rect.left, event.clientY - rect.top);
  const part = hit ? hit[2] : "";
  canvas.style.cursor = /start|end/.test(part) ? "ew-resize" : /move/.test(part) ? "grab" : "";
  canvas.title = hit && hit[1] == null ? "拖：整行移动 · 拖两头：整行拉长 / 缩短"
    : hit && hit[2] === "gap" ? "空的（这里没有字）"
    : hit && hit[2] !== "move" ? "拖边线：拉开会留空，推过去会把旁边的字缩短（按住 Shift：两个字一起移动）"
    : hit ? "拖：移动这个字（放到别的歌手行 = 换歌手）" : "";
});
function stretchLine(delta) {
  const line = s.lines[drag.li], [a, b] = drag.span, minLen = MIN_TOKEN_MS * Math.max(1, line.tokens.filter(timed).length);
  let map;
  if (drag.part === "line-move") {
    let low = a;
    for (const g of drag.group || []) for (const [st] of g.times) if (st != null) low = Math.min(low, st);
    const shift = Math.max(-low, Math.round(delta));
    for (const g of drag.group || []) {
      const other = s.lines[g.li];
      other.tokens.forEach((token, i) => { const [st, en] = g.times[i]; if (st != null) token.start = st + shift; if (en != null) token.end = en + shift; });
      if (typeof g.lineTimes[0] === "number") other.start = g.lineTimes[0] + shift;
      if (typeof g.lineTimes[1] === "number") other.end = g.lineTimes[1] + shift;
    }
    map = (t) => t + shift;
    drag.at = a + shift;
  } else if (drag.part === "line-start") {
    const na = Math.max(0, Math.min(b - minLen, Math.round(a + delta)));
    map = (t) => Math.round(b - (b - t) * (b - na) / Math.max(1, b - a));
    drag.at = na;
  } else {
    const nb = Math.max(a + minLen, Math.round(b + delta));
    map = (t) => Math.round(a + (t - a) * (nb - a) / Math.max(1, b - a));
    drag.at = nb;
  }
  line.tokens.forEach((token, i) => {
    const [st, en] = drag.times[i];
    if (st != null) token.start = map(st);
    if (en != null) token.end = map(en);
  });
  if (typeof drag.lineTimes[0] === "number") line.start = map(drag.lineTimes[0]);
  if (typeof drag.lineTimes[1] === "number") line.end = map(drag.lineTimes[1]);
}
addEventListener("mousemove", (event) => {
  if (!drag || !s) return;
  const rect = canvas.getBoundingClientRect();
  if (drag.scrub) { seek(msOf(event.clientX - rect.left)); return; }
  const delta = (event.clientX - drag.x) * s.msPerPx;
  if (drag.pan) { if (Math.abs(event.clientX - drag.x) > 3) drag.moved = true; s.viewStart = Math.max(0, drag.start - delta); drawTimeline(); return; }
  if (drag.line != null) {
    stretchLine(delta);
  } else {
    if (drag.part === "move") drag.row = Math.floor((event.clientY - rect.top - RULER - WAVE) / LANE);
    const tokens = s.lines[drag.li].tokens, token = tokens[drag.ti];
    const prev = drag.prev ? tokens[drag.prev.ti] : null, next = drag.next ? tokens[drag.next.ti] : null;
    if (drag.part === "move") { token.start = Math.max(0, Math.round(drag.start + delta)); token.end = Math.round(drag.end + (token.start - drag.start)); drag.at = token.start; }
    else if (drag.part === "start") {
      // pulled later: empty space opens before the word. Pushed earlier into the word before: that word
      // gets shorter (never less than a sliver). Shift: the two stay joined.
      const low = prev ? drag.prev.start + MIN_TOKEN_MS : 0;
      token.start = Math.max(0, low, Math.min(drag.end - MIN_TOKEN_MS, Math.round(drag.start + delta)));
      if (prev) prev.end = drag.joined ? token.start - (drag.start - drag.prev.end) : Math.min(drag.prev.end, token.start);
      drag.at = token.start;
    } else {
      // pulled earlier: empty space opens after the word. Pushed later into the next word: it gets shorter.
      const high = next ? drag.next.end - MIN_TOKEN_MS : Infinity;
      token.end = Math.min(high, Math.max(drag.start + MIN_TOKEN_MS, Math.round(drag.end + delta)));
      if (next) next.start = drag.joined ? token.end + (drag.next.start - drag.end) : Math.max(drag.next.start, token.end);
      drag.at = token.end;
    }
  }
  drag.moved = true;
  drawTimeline();
  drawOverlay();
  // where the edge is now, next to the pointer
  if (drag.at != null) {
    const g = canvas.getContext("2d");
    g.save();
    g.font = "12px \"Segoe UI\", sans-serif";
    const label = fmtMs(drag.at), px = Math.max(NAMES, xOf(drag.at) + 6), py = event.clientY - rect.top - 8;
    g.fillStyle = "rgba(0, 0, 0, 0.75)";
    g.fillRect(px - 3, py - 12, g.measureText(label).width + 6, 16);
    g.fillStyle = "#fff";
    g.fillText(label, px, py);
    g.restore();
  }
});
addEventListener("mouseup", () => {
  if (!drag) return;
  const done = drag;
  drag = null;
  rightDragged = !!(done.right && done.moved);
  if (done.pan && !done.moved && done.click != null) seek(done.click);
  if (done.line != null) {
    if (!done.moved) s.history.pop();
    changed();
    drawTimeline();
    return;
  }
  if (done.li != null) {
    if (!done.moved) s.history.pop();
    changed();
  }
});

/** A word dropped on a singer's row: it joins that singer (asked for, on the new-singer row). */
async function giveWord(li, ti, speaker) {
  if (speaker == null) {
    speaker = await openDialog(`<h3>New singer</h3><div class="note">Who sings this word? (a name or a part: 男, 女, A, B…)</div><input type="text" id="who" style="width:100%"><div class="buttons"><button data-x="c">Cancel</button><button class="primary" data-x="ok">OK</button></div>`, (dialog, close) => {
      const who = dialog.querySelector("#who");
      dialog.querySelector("[data-x=c]").onclick = () => close(null);
      dialog.querySelector("[data-x=ok]").onclick = () => close(who.value.trim());
      who.addEventListener("keydown", (event) => { if (event.key === "Enter") close(who.value.trim()); });
      setTimeout(() => who.focus(), 0);
    });
    if (!speaker) { changed(); return; }
  }
  try {
    const value = await engine("move_word", { lines: s.lines, line: li, word: ti, speaker });
    replaceLines(value.lines, [value.line, value.word]);
    s.selected = [value.line, value.word];
    setStatus(`The word is sung by ${speaker || "the song's voice"} now`);
  } catch (error) { setStatus(error.message); changed(); }
}

/** Pieces shown at the same time go in sub-rows of the text row: the sub-row of each, and how many. */
function textTracks(segments) {
  const ends = [];
  const tracks = segments.map((piece) => {
    let track = ends.findIndex((end) => end <= piece.start);
    if (track < 0) { track = ends.length; ends.push(0); }
    ends[track] = piece.end;
    return track;
  });
  return { tracks, count: Math.max(1, ends.length) };
}

/** The pieces of text found in the song's picture, for the On-screen text row. */
function loadText(sid) {
  engine("text_segments", { id: sid }).then((text) => { const session = sessions.get(sid); if (session) { session.text = text; if (s && s.sid === sid) drawTimeline(); } }).catch(() => {});
}

/** A click on the On-screen text row: that piece of text goes or stays. */
async function toggleText(at, y) {
  const segments = s.text?.segments || [];
  const { tracks, count } = textTracks(segments);
  const textTop = RULER + WAVE + lanes().length * LANE + ROW;
  const track = Math.floor((y - textTop - 3) / ((ROW - 6) / count));
  const piece = segments.find((item, index) => tracks[index] === track && at >= item.start && at <= item.end);
  if (!piece) return;
  try {
    s.text = await engine("set_text_choice", { id: s.sid, key: piece.key, remove: !piece.remove });
    setStatus(`That text will ${piece.remove ? "stay" : "be removed"} when the video is made again`);
    drawTimeline();
  } catch (error) { warn(error.message); }
}
canvas.addEventListener("dblclick", (event) => {
  const rect = canvas.getBoundingClientRect();
  const hit = wordAt(event.clientX - rect.left, event.clientY - rect.top);
  if (hit) { seek(s.lines[hit[0]].tokens[hit[1]].start); if (video.paused) toggle(); }
});
canvas.addEventListener("wheel", (event) => {
  if (!s) return;
  event.preventDefault();
  if (event.ctrlKey) zoom(event.deltaY < 0 ? 1.25 : 0.8, msOf(event.clientX - canvas.getBoundingClientRect().left));
  else { s.viewStart = Math.max(0, s.viewStart + (event.deltaY || event.deltaX) * s.msPerPx); drawTimeline(); }
}, { passive: false });
function zoom(factor, around) {
  around = around ?? position();
  const x = xOf(around);
  s.msPerPx = Math.max(1, Math.min(400, s.msPerPx / factor));
  s.viewStart = Math.max(0, around - (x - NAMES) * s.msPerPx);
  drawTimeline();
}
$("e-zoomin").onclick = () => zoom(1.5);
$("e-zoomout").onclick = () => zoom(1 / 1.5);
new ResizeObserver(() => { if (s && !$("page-editor").classList.contains("hidden")) drawAll(); }).observe($("e-timeline"));

// -------------------------------------------------------------------- keys

document.addEventListener("keydown", (event) => {
  if (!s || $("page-editor").classList.contains("hidden") || $("dialog").open || /INPUT|TEXTAREA|SELECT/.test(event.target.tagName)) return;
  const control = event.ctrlKey || event.metaKey, shift = event.shiftKey;
  if (event.code === "Space") {
    event.preventDefault();
    if (event.repeat || s.holding) return;
    if (video.paused) { toggle(); return; }
    press(position() - s.delay);
    changed();
    return;
  }
  const keys = {
    Enter: () => toggle(),
    Backspace: () => stepBack(),
    ArrowLeft: () => (control && shift ? nudgeLine(-10) : shift ? nudge(-10) : seek(position() - 3000)),
    ArrowRight: () => (control && shift ? nudgeLine(10) : shift ? nudge(10) : seek(position() + 3000)),
    ArrowUp: () => jumpLine(-1),
    ArrowDown: () => jumpLine(1),
    Escape: () => video.pause(),
    BracketLeft: () => shiftAll(shift ? -500 : -50),
    BracketRight: () => shiftAll(shift ? 500 : 50),
    F2: () => { const li = (s.selected || s.cursor || [])[0]; if (li != null) editLine(li, false); },
    KeyR: () => { const li = (s.selected || s.cursor || [])[0]; if (li != null) editReadings(li); },
    Insert: () => editLine(((s.selected || s.cursor || [s.lines.length - 1])[0]) + 1, true),
    Delete: () => { const li = (s.selected || s.cursor || [])[0]; if (li != null) deleteLine(li); },
    Minus: () => zoom(1 / 1.5), NumpadSubtract: () => zoom(1 / 1.5), Equal: () => zoom(1.5), NumpadAdd: () => zoom(1.5),
  };
  if (control && event.code === "KeyA") { event.preventDefault(); return pickLines(s.lines.map((_, li) => li)); }
  const many = s.picked && s.picked.size > 1;
  if (many && event.code === "Escape") { event.preventDefault(); video.pause(); return pickLines([]); }
  if (many && event.code === "Delete") { event.preventDefault(); return deletePicked(); }
  if (many && control && shift && (event.code === "ArrowLeft" || event.code === "ArrowRight")) { event.preventDefault(); return shiftPicked(event.code === "ArrowLeft" ? -10 : 10); }
  if (control && event.code === "KeyZ") { event.preventDefault(); return undo(); }
  if (control && event.code === "KeyS") { event.preventDefault(); return save(); }
  const action = keys[event.code] || keys[event.key];
  if (action && !(control && !["ArrowLeft", "ArrowRight"].includes(event.code))) { event.preventDefault(); action(); }
});
document.addEventListener("keyup", (event) => {
  if (!s || event.code !== "Space" || !s.holding) return;
  event.preventDefault();
  release(position() - s.delay);
  changed();
});
function jumpLine(step) {
  if (!s.lines.length) return;
  const current = s.cursor ? s.cursor[0] : s.lines.length;
  const li = Math.max(0, Math.min(s.lines.length - 1, current + step));
  s.cursor = [li, 0];
  const range = span(s.lines[li]);
  if (range) seek(range[0] - 1500);
  changed();
}

// ----------------------------------------------------------- save and make

async function save(then) {
  closeOpen(s.lines);
  if (!s.lines.some((line) => span(line))) { await info("Nothing is timed yet. Press Auto timing (Word timing step), or hold Space on each word while the song plays."); return false; }
  const version = s.version;
  try {
    const value = await engine("save", { id: s.sid, lines: s.lines });
    if (s.version === version) s.dirty = false;
    $("e-save").textContent = s.dirty ? "Save •" : "Save";
    $("e-source").textContent = `Lyrics: saved (${value.name})`;
    setStatus(`Saved ${value.name}${value.estimated ? ` (${value.estimated} line(s) not timed yet were placed between their neighbours)` : ""}`);
    await songs.load().catch(() => {});
    return true;
  } catch (error) { await warn(`The timing could not be saved: ${error.message}`); return false; }
}

async function makeVideo() {
  if (s.dirty && !(await save())) return;
  const sid = s.sid;
  // SongHub Studio: a song Project Race made is made again by Project Race, from this timing written
  // into its own .kas (same opening card, logo, colours and audio as the first time)
  const studio = window.pywebview && window.pywebview.api;
  if (studio && (await studio.is_race_song(sid))) {
    if (!s.dirty && !(await save())) return;
    logLine("— Project Race 重做视频 —");
    const result = await window.PK.withCredits((credits) => studio.remake(sid, credits));
    if (!result) return logLine("（没有重做：没填作曲 / 作词）");
    if (result.error) return warn(result.error);
    setStatus(`Project Race 正在重做视频（改了 ${result.changed} 行）。进度在「制作」页。`);
    if (window.RaceTab) window.RaceTab.watch(result.job, (line) => logLine(line));
    return;
  }
  const timing = await engine("load", { id: sid }).catch(() => null);
  if (timing && timing.edited_ass && (await api("/api/songs")).songs.find((row) => row.id === sid)?._effects === "✓ edited") {
    if (!(await confirmBox(`${sid}.edited.ass (edited in a subtitle editor) is used for the video instead of this timing. Rename it to ${sid}.edited.ass.bak so this timing is used?`))) return;
    await api(`/api/aside/${encodeURIComponent(sid)}`, { method: "POST" }).catch((error) => warn(error.message));
  }
  logLine("— making the video —");
  await run.start(["process", sid, "--reprocess", ...modelArgs()], sid, async (ok) => {
    loadText(sid);
    if (ok && (await confirmBox("The video is ready. Play it now?"))) window.open(`/media/video/${encodeURIComponent(sid)}`, "_blank");
  });
}

// ------------------------------------------------------- auto subtitles

$("e-step").addEventListener("change", () => showStepModels());
$("e-model").addEventListener("change", (event) => { s.choices[$("e-step").value] = event.target.value; showStepModels(); });
/** A note for the log naming the models chosen here. */
const modelNote = () => { const chosen = modelArgs().filter((_, index) => index % 2 === 1); return chosen.length ? ` (models chosen here: ${chosen.join(", ")})` : ""; };

function autoMenu() {
  menu($("e-auto"), s.lines.length
    ? [["Find the lyrics again (replaces these lyrics and their timing)…", () => auto(true)]]
    : [["Find the lyrics and time every word", () => auto(true)], ["Find the lyrics with a language and model I choose…", () => passDialog()]]);
}

function autoTimeMenu() {
  if (!s.lines.length) return info("There are no lyrics to time yet. Choose a lyrics step (Transcribe or Final lyrics) and press Auto lyrics, or type them with Lyrics.");
  menu($("e-autotime"), [["Time every line again", () => auto(false)], ["Time some lines with another model…", () => passDialog()]]);
}

/** Auto lyrics (`lyrics`): find the lyrics, again with --fresh when there are some, and
 *  time every word. Auto timing: time the words there are on the recording again. */
async function auto(lyrics) {
  const sid = s.sid;
  if (!(s.row.language || "").trim()) return info("Set the language the song is sung in first: on the Songs tab, select the song and press Details.");
  const fresh = lyrics && s.lines.length > 0;
  if (fresh && !(await confirmBox("Find the lyrics again and time every word?\n\nThe lyrics and timing here now are replaced; PolyKara keeps a copy as <song>.timed.before.kas in the lyrics folder."))) return;
  if (fresh && s.dirty && !(await confirmBox("Your changes here are not saved and will be lost. Go on?"))) return;
  video.pause();
  if (lyrics) {
    if (fresh) s.dirty = false;
    const args = ["generate", sid, ...(fresh ? ["--fresh"] : []), ...modelArgs()];
    logLine(`— finding the lyrics${modelNote()} —`);
    await run.start(args, sid, async () => { const session = sessions.get(sid); if (session && !session.dirty) { session.loaded = false; if (s.sid === sid) await load(true); } });
    return;
  }
  if (s.lines.some(started) && !(await confirmBox("Time every word again from the recording?\n\nUndo brings the timing you have now back."))) return;
  const path = (await engine("lyrics_for_timing", { id: sid, lines: s.lines })).path;
  const args = ["retime", sid, "--lyrics", path, ...modelArgs()];
  logLine(`— timing every line again${modelNote()} —`);
  await run.start(args, sid, async (ok) => {
    const session = sessions.get(sid);
    if (!ok || !session) return;
    const shown = s;
    s = session;
    try {
      const value = await engine("autotime", { id: sid, lines: session.lines });
      replaceLines(value.lines);
      $("e-source").textContent = `Lyrics: ${value.label || "timed automatically, not saved yet"}`;
    } catch (error) { warn(`The words could not be timed: ${error.message}`); }
    s = shown;
    if (s) { changed(); if (s.sid === sid) showPicture(); }
  });
}

async function passDialog() {
  if (run.running) return info("PolyKara is still working on something. Wait for it to finish, or press Stop.");
  const empty = !s.lines.length;
  const songLanguage = (s.row.language || "").split(/[-_]/)[0].toLowerCase();
  const first = ["zh", "yue", "nan", "ja", "ko"].includes(songLanguage) ? "latin" : "chinese";
  const html = `<div class="pass"><h3>${empty ? "Find the lyrics with a language and model" : "Time some lines with another model"}</h3>
    <div class="note">For a song in more than one language: time these lines again with another model or language. The other lines keep the timing they have now, and the words heard before are kept.</div>
    <div class="form">
      <label>Lines</label><select id="p-lines" ${empty ? "disabled" : ""}>${LINE_CHOICES.map(([key, name]) => `<option value="${key}" ${key === first ? "selected" : ""}>${escapeHtml(name)}</option>`).join("")}</select>
      <label>Model</label><select id="p-model">${PASS_MODELS.map(([name, key]) => `<option value="${key}">${escapeHtml(name)}</option>`).join("")}</select>
      <label>Hear as</label><select id="p-language">${PASS_LANGUAGES.map((code) => `<option value="${code}">${languageLabel(code)}</option>`).join("")}</select>
    </div>
    <div class="note" id="p-count"></div><div class="note" id="p-why"></div>
    <div class="buttons"><button data-x="c">Cancel</button><button class="primary" data-x="go">${empty ? "Find the lyrics" : "Time these lines"}</button></div></div>`;
  const choice = await openDialog(html, (dialog, close) => {
    const lines = dialog.querySelector("#p-lines"), model = dialog.querySelector("#p-model"), language = dialog.querySelector("#p-language");
    const update = async (linesChanged, languageChanged) => {
      const chosen = chosenLines(lines.value);
      const total = s.lines.length;
      dialog.querySelector("#p-count").textContent = total === 0 ? "No lyrics yet: they are found, or written down as heard, in this language" : chosen.length === 0 ? `None of the ${total} lines is like that: every line is timed` : `${chosen.length} of ${total} lines`;
      if (linesChanged) { const wanted = total === 0 ? songLanguage : languageFor(lines.value, songLanguage); language.value = PASS_LANGUAGES.includes(wanted.split(/[-_]/)[0]) ? wanted.split(/[-_]/)[0] : "en"; }
      try {
        const suited = await engine("suited", { language: language.value });
        [...model.options].forEach((option) => { const base = PASS_MODELS.find(([, key]) => key === option.value)[0]; option.textContent = option.value === suited.model ? `${base} (suggested)` : base; });
        if (linesChanged || languageChanged) model.value = suited.model;
        dialog.querySelector("#p-why").textContent = `${suited.name} suits ${suited.language}: ${suited.why}.`;
      } catch (_) { /* no suggestion */ }
    };
    lines.onchange = () => update(true, true);
    language.onchange = () => update(false, true);
    update(true, true);
    dialog.querySelector("[data-x=c]").onclick = () => close(null);
    dialog.querySelector("[data-x=go]").onclick = () => close({ lines: lines.value, model: model.value, language: language.value });
  });
  if (!choice) return;
  const sid = s.sid;
  const modelName = PASS_MODELS.find(([, key]) => key === choice.model)[0];
  video.pause();
  if (empty) {
    logLine(`— finding the lyrics: ${modelName} hearing ${choice.language} —`);
    const args = ["generate", sid, "--language", choice.language, ...modelArgs("transcribe")];
    if (choice.model !== "auto") args.push("--recognizer", choice.model);
    await run.start(args, sid, async () => { const session = sessions.get(sid); if (session) { session.loaded = false; if (s.sid === sid) await load(true); } });
    return;
  }
  let chosen = chosenLines(choice.lines);
  if (!chosen.length) { logLine("No line is of the kind chosen, so every line is timed."); chosen = s.lines.map((_, li) => li); }
  const take = `${choice.model}-${choice.language}`;
  logLine(`— timing ${chosen.length} line(s) again: ${modelName} hearing ${choice.language} —`);
  const picked = chosen.map((li) => s.lines[li]);
  const path = (await engine("lyrics_for_timing", { id: sid, lines: picked })).path;
  await run.start(["retime", sid, "--lyrics", path, "--recognizer", choice.model, "--language", choice.language, "--take", take, ...modelArgs("transcribe")], sid, async (ok) => {
    const session = sessions.get(sid);
    if (!ok || !session) return;
    const shown = s;
    s = session;
    try {
      const now = chosen.map((li) => s.lines[li]).filter(Boolean);
      const value = await engine("autotime", { id: sid, lines: now, take, language: choice.language });
      if (value.heard) {
        const lines = replaceWithHeard(s.lines, chosen, value.heard);
        const added = lines.length + chosen.length - s.lines.length;
        replaceLines(lines);
        $("e-source").textContent = "Lyrics: written down as heard, not saved yet";
        logLine(`The ${chosen.length} line(s) chosen were not in the language heard, so ${added} line(s) heard replace them. Check the words; Undo brings the old lines back.`);
      } else if (value.lines.length === chosen.length) {
        const lines = clone(s.lines);
        chosen.forEach((li, index) => { lines[li] = value.lines[index]; });
        replaceLines(lines);
        $("e-source").textContent = "Lyrics: some lines timed again, not saved yet";
        logLine(`${chosen.length} line(s) have the new timing; the others kept theirs. Undo brings the old timing back.`);
      } else warn("The lines changed while they were being timed; nothing was changed.");
    } catch (error) { logLine(`These lines could not be timed: ${error.message}`); warn(`These lines could not be timed: ${error.message}`); }
    s = shown;
    if (s) changed();
  });
}

// ---------------------------------------------------------- lyrics menu

function lyricsMenu() {
  const items = [["Type or paste…", () => typeLyrics()], ["Open a file…", () => openLyricsFile()],
    ["认出演唱者标记（男：女：合：）", () => applySingerLabels(false), "", !s.lines.length],
    ["自动分男 / 女 / 合（网上查歌星 + 听声音）", () => autoVoices(), "", !(s.info && s.lines.length)]];
  if (s.library) items.push(["Word readings…", () => readings()]);
  menu($("e-lyrics"), items);
}
async function typeLyrics() {
  const text = (await engine("lines_text", { lines: s.lines })).text;
  const content = await openDialog(`<h3>Lyrics text</h3><div class="note">One sung line per row. Words you did not change keep their timing. Start a row with [singer: A] (or 男：, 女：…) for a singer of its own.</div><textarea id="t" rows="22" style="width:100%; font-size: 16px"></textarea><div class="buttons"><button data-x="c">Cancel</button><button class="primary" data-x="ok">Apply</button></div>`, (dialog, close) => {
    dialog.style.width = "min(760px, 96vw)";
    dialog.querySelector("#t").value = text;
    dialog.querySelector("[data-x=c]").onclick = () => close(null);
    dialog.querySelector("[data-x=ok]").onclick = () => close(dialog.querySelector("#t").value);
  });
  if (content == null || content === text) return;
  try {
    const value = await engine("retext", { lines: s.lines, text: content });
    replaceLines(value.lines);
    applySingerLabels(true);                 // 男：/女： rows: the singer of that row and the rows after it
  } catch (error) { warn(`The lyrics could not be updated: ${error.message}`); }
}
async function openLyricsFile() {
  if (s.lines.some((line) => line.tokens.some(timed)) && !(await confirmBox("Replace the lyrics and their timing with a file's?\n\nUndo brings the current ones back."))) return;
  const [file] = await pickFile(".kas,.lrc,.krc,.ksc,.qrc,.txt,.ass,.srt", false);
  if (!file) return;
  try {
    const { path } = await upload(file, false);
    const value = await engine("import_lyrics", { path });
    // Studio: an LRC with only line times (or lyrics with no times) -> Project Race times every word
    const studio = window.pywebview && window.pywebview.api;
    const wordTimed = value.lines.some((line) => line.tokens.filter(timed).length >= 2);
    if (studio && s.info && !wordTimed && /\.(lrc|txt)$/i.test(file.name) &&
        (await confirmBox(`${file.name} 只有每一行的时间（或没有时间）。\n\n要用 Project Race 逐字对时间吗？\n（LRC 的时间当参考，跟歌声核对过；作词 / 作曲行和翻译行会去掉。用过 AI 的歌大约 20–60 秒。）`))) {
      await wordTimeFile(path, file.name);
      return;
    }
    replaceLines(value.lines);
    applySingerLabels(true);
    $("e-source").textContent = `Lyrics: ${value.label}`;
  } catch (error) { warn(error.message); }
}
/** Project Race times every word of lyrics that have only line times (Studio). */
async function wordTimeFile(path, name) {
  const studio = window.pywebview.api, sid = s.sid;
  setStatus(`Project Race 正在逐字对时间：${name}…`);
  logLine(`— Project Race 逐字对时间：${name} —`);
  const r = await studio.word_time(sid, path);
  setStatus("");
  if (!r || r.error) return warn((r && r.error) || "对时间失败");
  for (const n of r.notes || []) logLine(n);
  const value = await engine("import_lyrics", { path: r.kas });
  if (s.sid !== sid) return;
  normalizeSingers(value.lines);
  replaceLines(value.lines);
  $("e-source").textContent = `Lyrics: ${name}，Project Race 逐字对好（还没存）`;
  const words = value.lines.reduce((n, l) => n + l.tokens.filter(timed).length, 0);
  setStatus(`逐字对好了：${value.lines.length} 行、${words} 个字。看一下，按 Save 存，或 Ctrl+Z 还原。`);
}
async function readings() {
  let value;
  try { value = await engine("library", { language: s.language }); } catch (error) { return info(error.message); }
  const saved = await openDialog(`<h3>Word readings — ${escapeHtml(s.language)}</h3><div class="note">${escapeHtml(value.hint)}</div><div class="note">Your words (${escapeHtml(value.user_file)}):</div><textarea id="r" rows="16" style="width:100%; font-size: 15px"></textarea><div class="note">Built-in list: ${value.builtin_count} words</div><div class="error" id="r-problems"></div><div class="buttons"><button data-x="c">Close</button><button class="primary" data-x="ok">Save</button></div>`, (dialog, close) => {
    dialog.querySelector("#r").value = value.text;
    dialog.querySelector("[data-x=c]").onclick = () => close(null);
    dialog.querySelector("[data-x=ok]").onclick = async () => {
      try {
        const answer = await engine("save_library", { language: s.language, text: dialog.querySelector("#r").value });
        const problems = answer.problems || [];
        dialog.querySelector("#r-problems").textContent = problems.length ? `Not used: ${problems.join("; ")}` : "";
        if (!problems.length) close(true);
      } catch (error) { dialog.querySelector("#r-problems").textContent = error.message; }
    };
  });
  if (saved) setStatus("Word readings saved: they apply to the next video.");
}

// ------------------------------------------------------------ more menu

function moreMenu() {
  // The timing tools with the Word timing step only.
  const timing = $("e-step").value === "timing";
  menu($("e-more"), [
    ["Export (.kas, .ass, .lrc…)…", () => exportLyrics()],
    ...(timing ? ["-", ["Clear this line's timing", () => clearLine()], ["All lines earlier", () => shiftAll(-50), "["], ["All lines later", () => shiftAll(50), "]"]] : []),
  ]);
}
async function exportLyrics() {
  const format = await openDialog(`<h3>Export the lyrics and their timing</h3><div class="form"><label>Format</label><select id="x">${EXPORTS.map(([key, name]) => `<option value="${key}">${escapeHtml(name)}</option>`).join("")}</select></div><div class="buttons"><button data-x="c">Cancel</button><button class="primary" data-x="ok">Export</button></div>`, (dialog, close) => {
    dialog.querySelector("[data-x=c]").onclick = () => close(null);
    dialog.querySelector("[data-x=ok]").onclick = () => close(dialog.querySelector("#x").value);
  });
  if (!format) return;
  const { exports } = await api("/api/help");
  const name = `${s.sid}.${format}`;
  const separator = exports.includes("\\") ? "\\" : "/";
  try {
    const value = await engine("export", { id: s.sid, format, path: `${exports}${separator}${name}`, lines: s.lines });
    const link = document.createElement("a");
    link.href = `/media/export/${encodeURIComponent(name)}`;
    link.download = name;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setStatus(`Exported ${name}${value.estimated ? ` (${value.estimated} line(s) not timed yet were placed between their neighbours)` : ""}`);
  } catch (error) { warn(`The lyrics could not be exported: ${error.message}`); }
}

// ------------------------------------------------------------- buttons

$("e-back").onclick = () => document.querySelector('#tabs .tab[data-tab="songs"]').click();
$("e-save").onclick = () => save();
$("e-make").onclick = () => makeVideo();
$("e-play").onclick = () => toggle();
$("e-auto").onclick = () => autoMenu();
$("e-autotime").onclick = () => autoTimeMenu();
$("e-lyrics").onclick = () => lyricsMenu();
$("e-undo").onclick = () => undo();
$("e-more").onclick = () => moreMenu();
addEventListener("beforeunload", (event) => { if ([...sessions.values()].some((session) => session.dirty)) { event.preventDefault(); event.returnValue = ""; } });

window.Editor = {
  show(sid) { open(sid); },
  hide() { video.pause(); },
  async canClose(sid) {
    const session = sessions.get(sid);
    return !session || !session.dirty || (await confirmBox(`${session.row.title || sid} has changes that are not saved. Close it anyway?`));
  },
  forget(sid) { sessions.delete(sid); if (s && s.sid === sid) { s = null; video.removeAttribute("src"); video.load(); } },
  runOutput(sid, lines) {
    const session = sessions.get(sid);
    if (!session) return;
    if (s && s.sid === sid) for (const line of lines) logLine(line);
    else session.log.push(...lines);
  },
};
})();
