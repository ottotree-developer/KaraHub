#!/usr/bin/env python3
"""
SongHub Studio in a browser, for the other computers on the network.

    python app\\web.py [--port 8088] [--home C:\\Users\\<user>]

One address (http://<this PC>:8088/) with a password (app\\web.json, made by app\\install-web.ps1):
  /           the whole app as in the window: 制作, Songs, the subtitle editor, Settings, Help
              (PolyKara's engine on 127.0.0.1:8777, passed through; the same one the desktop window uses)
  /bench/     the listening-model benchmark (bench\\dashboard)
What the window does through Python (window.pywebview.api) goes to /__songhub/api/<name> here, and a small
script put into every page (bridge.js) stands in for the window: files picked or dropped are uploaded into
app\\web-uploads, and "open folder" shows that song's files to download.
--home: the user profile race.py should use (its Desktop holds the team's .kas and the logo) when this runs as
a service. Python standard library only (plus what the app itself imports).
"""
import argparse, hashlib, hmac, http.client, json, mimetypes, os, re, secrets, shutil, socket, sys, threading, time
import importlib.util
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
UPLOADS = HERE / "web-uploads"
CONF = HERE / "web.json"
LOG = HERE / "web.log"
COOKIE = "songhub_web"
BACKEND = ("127.0.0.1", 8777)
# what only the desktop window can do (dialogs, programs on this PC's screen); bridge.js does the browser's part
NOT_OVER_WEB = {"pick", "take_drop", "open_path", "open_sayatoo", "open_sayatoo_song"}
HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailers",
       "transfer-encoding", "upgrade", "content-length", "host"}


def log(msg):
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except OSError:
        pass


def load_conf():
    c = json.loads(CONF.read_text(encoding="utf-8-sig"))
    if not c.get("password"):
        raise SystemExit(f"No password in {CONF} - run app\\install-web.ps1")
    c.setdefault("secret", secrets.token_hex(32))
    return c


class Site:
    def __init__(self, conf):
        self.conf = conf
        self.api = None
        self.api_lock = threading.Lock()
        self.pk_lock = threading.Lock()
        self.bridge = (HERE / "web_bridge.js").read_bytes()
        self.bench = None
        spec = importlib.util.spec_from_file_location("bench_serve", ROOT / "bench" / "dashboard" / "serve.py")
        if spec:
            try:
                self.bench = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(self.bench)
            except Exception as ex:
                log(f"bench: {ex}")
                self.bench = None

    # ---- sign-in: a cookie signed with the secret in web.json
    def token(self):
        t = str(int(time.time()))
        return t + "." + hmac.new(self.conf["secret"].encode(), t.encode(), hashlib.sha256).hexdigest()

    def valid(self, tok):
        try:
            t, sig = tok.split(".", 1)
            good = hmac.new(self.conf["secret"].encode(), t.encode(), hashlib.sha256).hexdigest()
            return hmac.compare_digest(sig, good) and time.time() - int(t) < 30 * 86400
        except Exception:
            return False

    # ---- the app's Python side (studio.Api), made on first use
    def get_api(self):
        with self.api_lock:
            if self.api is None:
                sys.path.insert(0, str(HERE))
                import studio
                self.api = studio.Api()
            return self.api

    def ensure_engine(self):
        """PolyKara's engine on 127.0.0.1:8777 (started here when the desktop window has not started it)."""
        with self.pk_lock:
            sys.path.insert(0, str(HERE))
            import studio
            if studio.listening(BACKEND[1]):
                return
            log("starting the editor engine")
            studio.start_polykara()

    def allowed_file(self, p):
        """Only uploaded files and the folders / check files of songs in the 制作 list can be downloaded."""
        try:
            p = Path(p).resolve()
        except OSError:
            return False
        roots = [UPLOADS.resolve()]
        if self.api is not None:
            for j in list(self.api._jobs.jobs):
                for k in ("out", "check", "kas"):
                    if j.get(k):
                        roots.append(Path(j[k]).resolve())
        return any(p == r or r in p.parents for r in roots)


SITE = None

LOGIN_PAGE = """<!doctype html><html lang="zh"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>SongHub Studio</title>
<link rel="stylesheet" href="/static/web.css"></head><body>
<form class="login" id="form"><h1>SongHub Studio</h1>
<div class="muted">输入密码 / Enter the password</div>
<input type="password" id="password" autocomplete="current-password" autofocus placeholder="Password">
<div class="error" id="error"></div><button class="primary" type="submit">登录 Sign in</button></form>
<script>
document.getElementById("form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const r = await fetch("/__songhub/login", {method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify({password: document.getElementById("password").value})});
  if (r.ok) location.href = new URLSearchParams(location.search).get("next") || "/";
  else document.getElementById("error").textContent = "密码不对 / Wrong password";
});
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    # ---------------------------------------------------------------- small helpers
    def reply(self, code, body=b"", ctype="text/plain; charset=utf-8", headers=None):
        if int(self.headers.get("Content-Length") or 0) and not getattr(self, "_consumed", False):
            self.close_connection = True             # its body was not read: the connection cannot be used again
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def json(self, code, obj):
        self.reply(code, json.dumps(obj, ensure_ascii=False), "application/json; charset=utf-8")

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        self._consumed = True
        return self.rfile.read(n) if n else b""

    def signed_in(self):
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == COOKIE and SITE.valid(v):
                return True
        return False

    # ---------------------------------------------------------------- routing
    def route(self):
        url = urlsplit(self.path)
        path = url.path
        if path == "/__songhub/login" and self.command == "POST":
            try:
                pw = json.loads(self.body() or b"{}").get("password", "")
            except ValueError:
                pw = ""
            if hmac.compare_digest(str(pw).encode(), SITE.conf["password"].encode()):
                self.reply(200, "ok", headers={"Set-Cookie": f"{COOKIE}={SITE.token()}; Path=/; HttpOnly; SameSite=Lax; Max-Age=2592000"})
                log(f"signed in from {self.client_address[0]}")
            else:
                time.sleep(1)
                log(f"wrong password from {self.client_address[0]}")
                self.reply(403, "wrong password")
            return
        if path in ("/__songhub/logout", "/api/logout"):
            self.reply(200, "ok", headers={"Set-Cookie": f"{COOKIE}=; Path=/; Max-Age=0"})
            return
        if path.startswith("/static/") and path.endswith((".css", ".svg", ".ico", ".png", ".woff2")):
            return self.proxy()                      # the sign-in page's look
        if not self.signed_in():
            if self.command == "GET" and "text/html" in (self.headers.get("Accept") or ""):
                return self.reply(200, LOGIN_PAGE, "text/html; charset=utf-8")
            return self.json(401, {"error": "sign in first"})
        if path == "/__songhub/bridge.js":
            return self.reply(200, SITE.bridge, "text/javascript; charset=utf-8")
        if path.startswith("/__songhub/api/") and self.command == "POST":
            return self.call(path.rsplit("/", 1)[1])
        if path == "/__songhub/upload" and self.command in ("PUT", "POST"):
            return self.upload(parse_qs(url.query))
        if path == "/__songhub/files":
            return self.files(parse_qs(url.query).get("path", [""])[0])
        if path == "/bench":
            return self.reply(302, "", headers={"Location": "/bench/"})
        if path.startswith("/bench/"):
            return self.bench(path[len("/bench/"):])
        return self.proxy()

    do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = do_HEAD = lambda self: self.safe(self.route)

    def safe(self, fn):
        self._consumed = False
        try:
            fn()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        except Exception as ex:
            log(f"{self.command} {self.path}: {ex!r}")
            try:
                self.json(500, {"error": str(ex)})
            except Exception:
                pass

    # ---------------------------------------------------------------- the window's Python calls
    def call(self, name):
        if name.startswith("_") or name in NOT_OVER_WEB:
            return self.json(404, {"error": f"{name} is only in the desktop window"})
        api = SITE.get_api()
        fn = getattr(api, name, None)
        if not callable(fn):
            return self.json(404, {"error": f"no {name}"})
        try:
            args = json.loads(self.body() or b"[]")
        except ValueError:
            return self.json(400, {"error": "bad arguments"})
        try:
            res = fn(*args) if isinstance(args, list) else fn(**args)
        except Exception as ex:
            log(f"api {name}: {ex!r}")
            return self.json(500, {"error": str(ex)})
        self.json(200, {"result": res})

    # ---------------------------------------------------------------- files from the browser
    def upload(self, q):
        batch = re.sub(r"[^A-Za-z0-9_-]", "", (q.get("batch") or [""])[0]) or time.strftime("%Y%m%d-%H%M%S")
        rel = unquote((q.get("name") or [""])[0]).replace("\\", "/")
        parts = [p for p in rel.split("/") if p not in ("", ".", "..")]
        parts = [re.sub(r'[<>:"|?*\x00-\x1f]', "_", p).rstrip(". ") or "_" for p in parts]
        if not parts:
            return self.json(400, {"error": "no file name"})
        dst = UPLOADS / batch / Path(*parts)
        dst.parent.mkdir(parents=True, exist_ok=True)
        n = int(self.headers.get("Content-Length") or 0)
        tmp = dst.with_name(dst.name + ".part")
        self._consumed = True
        with open(tmp, "wb") as f:
            left = n
            while left > 0:
                chunk = self.rfile.read(min(1 << 20, left))
                if not chunk:
                    break
                f.write(chunk)
                left -= len(chunk)
        if left:
            tmp.unlink(missing_ok=True)
            return self.json(400, {"error": "upload cut short"})
        os.replace(tmp, dst)
        log(f"upload {dst} ({n} bytes) from {self.client_address[0]}")
        self.json(200, {"path": str(dst), "folder": str(UPLOADS / batch / parts[0]) if len(parts) > 1 else ""})

    def files(self, p):
        if not p or not SITE.allowed_file(p):
            return self.reply(404, "没有这个文件 / not found")
        p = Path(p)
        if p.is_dir():
            rows = []
            for f in sorted(p.iterdir(), key=lambda f: (not f.is_dir(), f.name.lower())):
                size = "" if f.is_dir() else f"{f.stat().st_size / 1048576:.1f} MB"
                rows.append(f'<tr><td><a href="/__songhub/files?path={quote(str(f))}">{html_esc(f.name)}{"/" if f.is_dir() else ""}</a></td><td>{size}</td></tr>')
            page = (f'<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
                    f'<title>{html_esc(p.name)}</title><link rel="stylesheet" href="/static/web.css">'
                    f'<div style="padding:20px;max-width:900px"><h2>{html_esc(p.name)}</h2>'
                    f'<table style="width:100%">{"".join(rows) or "<tr><td>(空)</td></tr>"}</table></div>')
            return self.reply(200, page, "text/html; charset=utf-8")
        if not p.is_file():
            return self.reply(404, "没有这个文件 / not found")
        size = p.stat().st_size
        ctype = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(size))
        self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + quote(p.name))
        self.end_headers()
        if self.command != "HEAD":
            with open(p, "rb") as f:
                shutil.copyfileobj(f, self.wfile, 1 << 20)

    # ---------------------------------------------------------------- the benchmark
    def bench(self, sub):
        if SITE.bench is None:
            return self.reply(404, "no benchmark here")
        if sub in ("", "index.html"):
            return self.reply(200, (ROOT / "bench" / "dashboard" / "index.html").read_bytes(), "text/html; charset=utf-8")
        if sub == "results.json":
            return self.reply(200, json.dumps(SITE.bench.runs(None)), "application/json")
        self.reply(404, "not found")

    # ---------------------------------------------------------------- everything else: the editor engine
    def proxy(self):
        n = int(self.headers.get("Content-Length") or 0)
        headers = {k: v for k, v in self.headers.items() if k.lower() not in HOP and k.lower() != "accept-encoding"}
        headers["Host"] = f"{BACKEND[0]}:{BACKEND[1]}"
        origin = f"http://{BACKEND[0]}:{BACKEND[1]}"
        if "Origin" in headers:
            headers["Origin"] = origin
        if "Referer" in headers:
            headers["Referer"] = origin + urlsplit(headers["Referer"]).path
        if n:
            headers["Content-Length"] = str(n)
        for attempt in (0, 1):
            conn = http.client.HTTPConnection(*BACKEND, timeout=600)
            try:
                conn.putrequest(self.command, self.path, skip_host=True, skip_accept_encoding=True)
                for k, v in headers.items():
                    conn.putheader(k, v)
                conn.endheaders()
                break
            except ConnectionRefusedError:
                conn.close()
                if attempt:
                    return self.json(502, {"error": "the editor engine is not running"})
                SITE.ensure_engine()
        left = n
        self._consumed = True
        while left > 0:                              # uploads to the engine go through in pieces
            chunk = self.rfile.read(min(1 << 20, left))
            if not chunk:
                break
            conn.send(chunk)
            left -= len(chunk)
        resp = conn.getresponse()
        ctype = resp.getheader("Content-Type") or ""
        if "text/html" in ctype and resp.status == 200:
            page = resp.read()
            tag = b'<script src="/__songhub/bridge.js"></script>'
            m = re.search(rb"<head[^>]*>", page, re.I)
            page = page[:m.end()] + tag + page[m.end():] if m else tag + page
            self.send_response(resp.status)
            for k, v in resp.getheaders():
                if k.lower() not in HOP:
                    self.send_header(k, v)
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(page)
            conn.close()
            return
        self.send_response(resp.status)
        length = resp.getheader("Content-Length")
        for k, v in resp.getheaders():
            if k.lower() not in HOP:
                self.send_header(k, v)
        if length is not None:
            self.send_header("Content-Length", length)
        else:
            self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        if self.command == "HEAD" or resp.status in (204, 304):
            conn.close()
            return
        while True:
            chunk = resp.read1(1 << 16) if hasattr(resp, "read1") else resp.read(1 << 16)
            if not chunk:
                break
            if length is None:
                self.wfile.write(b"%x\r\n%s\r\n" % (len(chunk), chunk))
            else:
                self.wfile.write(chunk)
            self.wfile.flush()
        if length is None:
            self.wfile.write(b"0\r\n\r\n")
        conn.close()


def html_esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def main():
    global SITE
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8088)
    ap.add_argument("--home", help="the user profile folder race.py works in (when this runs as a service)")
    a = ap.parse_args()
    if a.home:
        h = Path(a.home)
        os.environ.update(USERPROFILE=str(h), HOME=str(h), HOMEDRIVE=h.drive, HOMEPATH=str(h)[len(h.drive):],
                          APPDATA=str(h / "AppData" / "Roaming"), LOCALAPPDATA=str(h / "AppData" / "Local"))
    os.environ.setdefault("KARAHUB_NO_SETUP", "1")
    conf = load_conf()
    if "secret" not in json.loads(CONF.read_text(encoding="utf-8-sig")):
        CONF.write_text(json.dumps(conf, indent=1), encoding="utf-8")
    UPLOADS.mkdir(parents=True, exist_ok=True)
    SITE = Site(conf)
    try:
        SITE.ensure_engine()
    except Exception as ex:
        log(f"engine: {ex}")
    try:                                          # as the window does before it opens
        api = SITE.get_api()
        api._rj.polykara_link.fix_media()
        pl = api._rj.polykara_link
        for sid, link in pl._links().items():
            pl.make_wave_audio(ROOT / "engine" / "editor", sid, link["video"], link["kas"])
    except Exception as ex:
        log(f"prepare: {ex!r}")
    srv = ThreadingHTTPServer(("0.0.0.0", a.port), Handler)
    srv.daemon_threads = True
    log(f"serving on port {a.port}")
    print(f"SongHub Studio web on http://0.0.0.0:{a.port}/", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
