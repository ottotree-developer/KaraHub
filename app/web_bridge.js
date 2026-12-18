// SongHub Studio in a browser (app/web.py): stands in for the desktop window.
// window.pywebview.api.<name>(...) is sent to /__songhub/api/<name>. What only the window could do is done here:
// files picked or dropped are uploaded to the studio PC (their paths there go back to the page), and
// "open folder" shows the song's files to download.
(() => {
  "use strict";
  if (window.pywebview) return;

  const call = async (name, args) => {
    const r = await fetch("/__songhub/api/" + encodeURIComponent(name), {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(args),
    });
    const j = await r.json().catch(() => ({}));
    if (r.status === 401) { location.reload(); throw new Error("sign in again"); }
    if (!r.ok) throw new Error(j.error || "HTTP " + r.status);
    return j.result;
  };

  // ---- uploads, with a small progress box
  let box = null;
  const progress = (text) => {
    if (!box) {
      box = document.createElement("div");
      box.style.cssText = "position:fixed;right:16px;bottom:16px;z-index:99999;padding:10px 14px;border-radius:8px;" +
        "background:#1f2937;color:#fff;font:14px system-ui,sans-serif;box-shadow:0 4px 18px rgba(0,0,0,.3);max-width:80vw";
      document.body.appendChild(box);
    }
    box.textContent = text;
    box.hidden = !text;
  };
  const putFile = (file, batch, name, done, total) => new Promise((resolve, reject) => {
    const x = new XMLHttpRequest();
    x.open("PUT", "/__songhub/upload?batch=" + batch + "&name=" + encodeURIComponent(name));
    x.upload.onprogress = (e) => {
      if (e.lengthComputable) progress(`上传 Uploading ${done + 1}/${total}: ${file.name} ${Math.round(100 * e.loaded / e.total)}%`);
    };
    x.onload = () => {
      let j = {};
      try { j = JSON.parse(x.responseText); } catch (e) { /* keep {} */ }
      if (x.status === 200) resolve(j); else reject(new Error(j.error || "upload failed: HTTP " + x.status));
    };
    x.onerror = () => reject(new Error("upload failed"));
    x.send(file);
  });
  const upload = async (files, asFolder) => {
    files = Array.from(files || []).filter((f) => f.size > 0 || f.type);
    if (!files.length) return [];
    const batch = new Date().toISOString().replace(/[-:T]/g, "").slice(0, 14) + "-" + Math.random().toString(36).slice(2, 7);
    const paths = [], folders = new Set();
    try {
      for (let i = 0; i < files.length; i++) {
        const f = files[i];
        const j = await putFile(f, batch, f.webkitRelativePath || f.name, i, files.length);
        paths.push(j.path);
        if (j.folder) folders.add(j.folder);
      }
    } catch (e) {
      progress("");
      alert(e.message);
      return [];
    }
    progress("");
    return asFolder ? Array.from(folders) : paths;
  };

  const ACCEPT = {
    video: ".mp4,.mov,.mkv,.webm,.m4v,.avi,.ts,.flv,video/*",
    lyrics: ".txt,.kas,.lrc,.ass",
  };
  const choose = (kind) => new Promise((resolve) => {
    const input = document.createElement("input");
    input.type = "file";
    input.multiple = true;
    if (kind === "folder") input.webkitdirectory = true;
    else if (ACCEPT[kind]) input.accept = ACCEPT[kind];
    input.style.display = "none";
    let settled = false;
    const finish = (files) => { if (!settled) { settled = true; input.remove(); resolve(files); } };
    input.addEventListener("change", () => finish(Array.from(input.files || [])));
    input.addEventListener("cancel", () => finish([]));
    document.body.appendChild(input);
    input.click();
  });

  let dropped = [];
  window.addEventListener("drop", (e) => {
    dropped = e.dataTransfer && e.dataTransfer.files ? Array.from(e.dataTransfer.files) : [];
  }, true);

  const local = {
    pick: async (kind) => upload(await choose(kind), kind === "folder"),
    take_drop: async (names) => {
      const files = dropped.filter((f) => names.includes(f.name));
      dropped = [];
      return upload(files, false);
    },
    open_path: async (path) => {
      if (!path) return false;
      window.open("/__songhub/files?path=" + encodeURIComponent(path), "_blank");
      return true;
    },
    open_sayatoo: async () => { alert("SAYATOO 只能在制作电脑上打开。\nSAYATOO opens on the studio PC only."); return false; },
    open_sayatoo_song: async () => { alert("SAYATOO 只能在制作电脑上打开。\nSAYATOO opens on the studio PC only."); return false; },
  };

  window.pywebview = {
    web: true,
    api: new Proxy({}, {
      get: (_, name) => {
        if (typeof name !== "string" || name === "then") return undefined;
        return local[name] || ((...args) => call(name, args));
      },
    }),
  };
  // race.js hands dropped files to the desktop window first; in a browser there is nothing to hand them to
  if (!window.chrome) window.chrome = {};
  if (!window.chrome.webview) {
    window.chrome.webview = { postMessageWithAdditionalObjects() {}, postMessage() {}, addEventListener() {}, removeEventListener() {} };
  }
  const ready = () => setTimeout(() => window.dispatchEvent(new Event("pywebviewready")), 0);
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", ready); else ready();
})();
